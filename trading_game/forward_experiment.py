"""Atomic, prospective four-condition observations; no real-money execution path."""

import json
import sqlite3
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path

from trading_game import shadow
from trading_game.accounting import PaperConfig
from trading_game.data_plan import HOUR, DataError
from trading_game.evolution import ExperimentConfig
from trading_game.experiment import Cohort, source_hashes, summarize
from trading_game.market_data import digest, save_json
from trading_game.paper_replay import plain
from trading_game.shadow import (
    EXPIRY_GRACE,
    MAX_CANDLE_AGE,
    MIN_STEP_SECONDS,
    QUOTE_URL,
    clock,
    observed_history,
    public_quote,
    quote_midpoint,
    timestamp,
)
from trading_game.strategies import load_policies


def forward_sources():
    return {
        **source_hashes(),
        "forward_experiment": digest(Path(__file__).read_bytes()),
        "shadow_adapter": digest(Path(shadow.__file__).read_bytes()),
    }


def initialize_forward(output, policies_path, account_path, experiment_path, *, days=28, now=clock):
    if type(days) is not int or not 1 <= days <= 365:
        raise DataError("Freeze a forward window of 1 to 365 days.")
    config = ExperimentConfig.read(experiment_path)
    account = PaperConfig.read(account_path)
    cohort = Cohort(config, account, load_policies(policies_path))
    start = timestamp(now())
    output.mkdir(parents=True, exist_ok=False)
    for name, source in (
        ("policies.toml", policies_path),
        ("account.toml", account_path),
        ("experiment.toml", experiment_path),
    ):
        (output / name).write_bytes(source.read_bytes())
    manifest = {
        "schema_version": 1,
        "course": "ECE-GY 6263 Game Theory",
        "mode": "forward_shadow_four_conditions",
        "real_orders_enabled": False,
        "start": start,
        "end_exclusive": start + days * 86400,
        "source_sha256": forward_sources(),
        "config_sha256": {
            name: digest((output / name).read_bytes())
            for name in ("policies.toml", "account.toml", "experiment.toml")
        },
        "package_versions": {n: version(n) for n in ("numpy", "scipy")},
        "experiment": asdict(config),
        "account": plain(asdict(account)),
        "accounts": len(cohort.arms),
        "required_past_hours": config.history_hours,
        "maximum_candle_age_seconds": MAX_CANDLE_AGE,
        "minimum_observation_seconds": MIN_STEP_SECONDS,
        "expired_decision_grace_seconds": EXPIRY_GRACE,
        "clock": "Information snapshotted before fitness work; decisions timed after computation.",
        "evaluation": (
            "Primary prospective paper comparison; historical admission replays are auxiliary."
        ),
    }
    save_json(output / "manifest.json", manifest)
    with sqlite3.connect(output / "journal.sqlite3") as db:
        db.execute("CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        db.execute("CREATE TABLE events (observed_at INTEGER PRIMARY KEY, body TEXT NOT NULL)")
        db.executemany(
            "INSERT INTO metadata VALUES (?, ?)",
            [
                ("manifest_sha256", digest((output / "manifest.json").read_bytes())),
                ("state", json.dumps(cohort.snapshot())),
            ],
        )
    return manifest


def load_frozen(output):
    path = output / "manifest.json"
    manifest = json.loads(path.read_text())
    if manifest["source_sha256"] != forward_sources():
        raise DataError("Frozen experiment code changed; start a new run and retain this one.")
    for name, expected in manifest["config_sha256"].items():
        if digest((output / name).read_bytes()) != expected:
            raise DataError("Frozen experiment configuration changed.")
    if manifest["package_versions"] != {n: version(n) for n in ("numpy", "scipy")}:
        raise DataError("Frozen numerical dependency versions changed.")
    cohort = Cohort(
        ExperimentConfig.read(output / "experiment.toml"),
        PaperConfig.read(output / "account.toml"),
        load_policies(output / "policies.toml"),
    )
    if cohort.config.mutation_mode == "codex":
        from trading_game.codex_proposer import CodexProposer

        cohort.proposer = CodexProposer(output / "proposals", cohort.config)
    return manifest, cohort


def forward_step(output, database, *, fetch=public_quote, now=clock):
    manifest, cohort = load_frozen(output)
    path = output / "journal.sqlite3"
    with sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True, timeout=10) as db:
        db.execute("BEGIN IMMEDIATE")
        metadata = dict(db.execute("SELECT key, value FROM metadata"))
        if metadata["manifest_sha256"] != digest((output / "manifest.json").read_bytes()):
            raise DataError("Frozen experiment manifest changed.")
        cohort.restore(json.loads(metadata["state"]))
        cutoff = timestamp(now())
        if not manifest["start"] <= cutoff < manifest["end_exclusive"]:
            raise DataError("Outside the frozen forward evaluation window.")
        if cohort.last_observation is not None:
            if cutoff < cohort.last_observation:
                raise DataError("The observation clock moved backwards.")
            if cutoff - cohort.last_observation < MIN_STEP_SECONDS:
                return {
                    "status": "already_observed_recently",
                    "observed_at": cohort.last_observation,
                }
        # Snapshot inputs before any possibly slow fitness work. Late arrivals cannot
        # enter this round retroactively. Fills and decisions use a later receipt time.
        due = cohort.next_update is None or cutoff >= cohort.next_update
        limit = cohort.config.retained_hours if due else cohort.config.history_hours
        history, receipts = observed_history(database, cutoff, limit)
        fresh = bool(history and 0 <= cutoff - history[-1].available_at <= MAX_CANDLE_AGE)
        update = None
        if fresh and (len(history) >= cohort.config.history_hours or cohort.start is not None):
            update = cohort.learn(history, cutoff)
        body = fetch()
        observed_at = timestamp(now())
        if observed_at < cutoff or observed_at >= manifest["end_exclusive"]:
            raise DataError("Receipt time moved backwards or outside the frozen window.")
        price, spread = quote_midpoint(body, observed_at)
        gap = cohort.last_observation is not None and observed_at - cohort.last_observation > HOUR
        if history and cohort.last_decision_bar is not None:
            gap = gap or history[-1].timestamp > cohort.last_decision_bar + HOUR
        executions = cohort.advance(observed_at, price, gap=gap, expiry=EXPIRY_GRACE, spread=spread)
        decisions = []
        if history and 0 <= observed_at - history[-1].available_at <= MAX_CANDLE_AGE:
            decisions = cohort.observe(history, observed_at)
        # Selection computed now cannot pretend it completed at the input cutoff.
        if update:
            update["computed_by"] = observed_at
            cohort.next_update = observed_at + cohort.config.round_hours * HOUR
        marks = cohort.mark(observed_at, price)
        event = plain(
            {
                "status": "observed",
                "phase": "four_condition_paper"
                if cohort.start is not None
                else "waiting_for_fitness_history",
                "observed_at": observed_at,
                "information_cutoff": cutoff,
                "gap_or_downtime": gap,
                "quote_url": QUOTE_URL,
                "quote_sha256": digest(body),
                "raw_quote": body.decode(),
                "history": [asdict(c) for c in history],
                "history_receipts": receipts,
                "round": update,
                "decisions": decisions,
                **executions,
                **marks,
            }
        )
        db.execute("INSERT INTO events VALUES (?, ?)", (observed_at, json.dumps(event)))
        db.execute(
            "UPDATE metadata SET value=? WHERE key='state'", (json.dumps(cohort.snapshot()),)
        )
    return event


def forward_report(output):
    # Reporting remains possible after code changes; never execute from changed sources.
    manifest = json.loads((output / "manifest.json").read_text())
    with sqlite3.connect(
        (output / "journal.sqlite3").resolve().as_uri() + "?mode=ro", uri=True
    ) as db:
        expected = db.execute("SELECT value FROM metadata WHERE key='manifest_sha256'").fetchone()[
            0
        ]
        if expected != digest((output / "manifest.json").read_bytes()):
            raise DataError("Frozen experiment manifest changed.")
        for name, expected in manifest["config_sha256"].items():
            if digest((output / name).read_bytes()) != expected:
                raise DataError("Frozen experiment configuration changed.")
        state = json.loads(db.execute("SELECT value FROM metadata WHERE key='state'").fetchone()[0])
        row = db.execute("SELECT body FROM events ORDER BY observed_at DESC LIMIT 1").fetchone()
        count = db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    if not row:
        return {"status": "no_observations", "observations": 0}
    event = json.loads(row[0])
    config = ExperimentConfig(
        **{
            **manifest["experiment"],
            "seeds": tuple(manifest["experiment"]["seeds"]),
            "allocation_rules": tuple(manifest["experiment"]["allocation_rules"]),
        }
    )
    cohort = Cohort(
        config, PaperConfig.read(output / "account.toml"), load_policies(output / "policies.toml")
    )
    cohort.restore(state)
    return {
        "status": "observed",
        "observations": count,
        "rounds": cohort.round_index + 1,
        "last_valuation_at": event["observed_at"],
        "window_end": manifest["end_exclusive"],
        "summary": summarize(cohort, event),
        "caveat": (
            "Last observed quote only; elapsed wall time is not evidence of complete coverage."
        ),
    }
