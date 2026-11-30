"""Prospective fixed-pair paper pilot. Public reads only; no order API or credentials.

This is infrastructure validation, not the unfinished four-condition study.
"""

import json
import sqlite3
from dataclasses import asdict, replace
from datetime import UTC, datetime
from decimal import Decimal, DecimalException
from pathlib import Path
from urllib.request import Request, urlopen

from trading_game import accounting, data_plan, market_data, strategies
from trading_game.accounting import SEATS, PaperAccount, PaperConfig
from trading_game.data_plan import HOUR, DataError
from trading_game.market_data import Candle, contiguous_segments, digest, save_json
from trading_game.paper_replay import plain
from trading_game.strategies import load_policies

QUOTE_URL = (
    "https://api.coinbase.com/api/v3/brokerage/market/product_book?product_id=BTC-USD&limit=1"
)
MAX_CANDLE_AGE = 900
MAX_QUOTE_AGE = 30
EXPIRY_GRACE = 600
MIN_STEP_SECONDS = 300


def clock():
    return datetime.now(UTC)


def timestamp(value):
    if value.tzinfo is None or value.utcoffset() is None:
        raise DataError("Shadow observations require timezone-aware receipt times.")
    return int(value.timestamp())


def sources():
    return {
        name: digest(Path(path).read_bytes())
        for name, path in {
            "shadow": __file__,
            "accounting": accounting.__file__,
            "strategies": strategies.__file__,
            "market_data": market_data.__file__,
            "data_plan": data_plan.__file__,
        }.items()
    }


def initialize_shadow(output, policies_path, account_path, *, days=28, now=clock):
    if type(days) is not int or not 1 <= days <= 365:
        raise DataError("Freeze a prospective observation window of 1 to 365 days.")
    load_policies(policies_path)
    config = PaperConfig.read(account_path)
    start = timestamp(now())
    output.mkdir(parents=True, exist_ok=False)
    for name, source in (("policies.toml", policies_path), ("account.toml", account_path)):
        (output / name).write_bytes(source.read_bytes())
    manifest = {
        "schema_version": 1,
        "course": "ECE-GY 6263 Game Theory",
        "mode": "forward_shadow_fixed_pair_pilot",
        "real_orders_enabled": False,
        "primary_study_evaluation": "forward_shadow_trading",
        "four_condition_study_ready": False,
        "start": start,
        "end_exclusive": start + days * 86400,
        "source_sha256": sources(),
        "config_sha256": {
            name: digest((output / name).read_bytes()) for name in ("policies.toml", "account.toml")
        },
        "account": plain(asdict(config)),
        "max_candle_age_seconds": MAX_CANDLE_AGE,
        "max_quote_age_seconds": MAX_QUOTE_AGE,
        "expired_decision_grace_seconds": EXPIRY_GRACE,
        "minimum_step_seconds": MIN_STEP_SECONDS,
        "execution": (
            "Observed quote midpoint with adverse max(assumed slip, half spread) and fees."
        ),
        "scope": "Fixed-pair infrastructure pilot; no selection, mutation or study conclusions.",
    }
    save_json(output / "manifest.json", manifest)
    with sqlite3.connect(output / "journal.sqlite3") as db:
        db.execute("CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        db.execute(
            "INSERT INTO metadata VALUES ('manifest_sha256', ?)",
            (digest((output / "manifest.json").read_bytes()),),
        )
        db.execute("CREATE TABLE events (observed_at INTEGER PRIMARY KEY, body TEXT NOT NULL)")
    return manifest


def public_quote():
    request = Request(QUOTE_URL, headers={"User-Agent": "evolving-trading-agents/0.1"})
    with urlopen(request, timeout=20) as response:
        return response.read()


def quote_midpoint(body, received_at):
    try:
        book = json.loads(body)["pricebook"]
        if book["product_id"] != "BTC-USD":
            raise DataError("Shadow quote is for the wrong product.")
        quote_at = timestamp(datetime.fromisoformat(book["time"].replace("Z", "+00:00")))
        if not 0 <= received_at - quote_at <= MAX_QUOTE_AGE:
            raise DataError("Shadow quote is stale or future-dated.")
        bid, ask = Decimal(book["bids"][0]["price"]), Decimal(book["asks"][0]["price"])
        if not bid.is_finite() or not ask.is_finite() or not 0 < bid <= ask:
            raise DataError("Invalid or crossed public quote.")
        midpoint = (bid + ask) / 2
        half_spread_bps = (ask - bid) / 2 / midpoint * 10000
        if half_spread_bps > 500:
            raise DataError("Public spread exceeds the paper account's supported limit.")
        return midpoint, half_spread_bps
    except (KeyError, IndexError, TypeError, ValueError, DecimalException) as error:
        raise DataError(f"Invalid public quote: {error}") from error


def observed_history(database, observed_at, warmup):
    # Read-only SQLite prevents accidentally creating a replacement collection.
    with sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True) as db:
        rows = db.execute(
            "SELECT c.timestamp,c.open,c.high,c.low,c.close,c.volume,r.received_at "
            "FROM candles c JOIN requests r ON c.first_request=r.id "
            "WHERE c.timestamp + ? <= ? ORDER BY c.timestamp DESC LIMIT ?",
            (HOUR, observed_at, warmup),
        ).fetchall()
    candles, receipts = [], []
    for row in reversed(rows):
        received = timestamp(datetime.fromisoformat(row[6]))
        if received > observed_at:
            continue
        candles.append(Candle(row[0], *(Decimal(v) for v in row[1:6])))
        receipts.append({"candle_timestamp": row[0], "first_received_at": received})
    if not candles:
        return [], receipts
    return contiguous_segments(candles)[-1], receipts


def shadow_step(output, database, *, fetch=public_quote, now=clock):
    manifest_path = output / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    if manifest["source_sha256"] != sources():
        raise DataError("Frozen shadow code changed. Start a new pilot; preserve this journal.")
    for name, expected in manifest["config_sha256"].items():
        if digest((output / name).read_bytes()) != expected:
            raise DataError("Frozen shadow configuration changed.")
    config = PaperConfig.read(output / "account.toml")
    policies = {p.family: p for p in load_policies(output / "policies.toml")}
    warmup = max(p.required_history for p in policies.values())
    with sqlite3.connect(output.resolve().as_uri() + "/journal.sqlite3?mode=rw", uri=True) as db:
        db.execute("BEGIN IMMEDIATE")
        expected = db.execute("SELECT value FROM metadata WHERE key='manifest_sha256'").fetchone()
        if not expected or expected[0] != digest(manifest_path.read_bytes()):
            raise DataError("Frozen shadow manifest changed.")
        previous_row = db.execute(
            "SELECT body FROM events ORDER BY observed_at DESC LIMIT 1"
        ).fetchone()
        previous = json.loads(previous_row[0]) if previous_row else None
        before = timestamp(now())
        if not manifest["start"] <= before < manifest["end_exclusive"]:
            raise DataError("Outside the frozen forward observation window.")
        if previous and before - previous["observed_at"] < MIN_STEP_SECONDS:
            return {"status": "already_observed_recently", "observed_at": previous["observed_at"]}
        body = fetch()
        observed_at = timestamp(now())
        if observed_at < before or observed_at >= manifest["end_exclusive"]:
            raise DataError("Receipt time moved backwards or outside the observation window.")
        price, spread = quote_midpoint(body, observed_at)
        history, receipts = observed_history(database, observed_at, warmup)
        account = PaperAccount(replace(config, slippage_bps=max(config.slippage_bps, spread)))
        pending, prior_targets, last_bar = [], dict.fromkeys(SEATS, Decimal(0)), None
        if previous:
            state = previous["state"]
            account.cash = Decimal(state["cash"])
            for key in ("btc", "net_cash_flow", "fees", "slippage"):
                setattr(account, key, {s: Decimal(v) for s, v in state[key].items()})
            account._last_event = account._last_rebalance = previous["observed_at"]
            pending, last_bar = state["pending"], state["last_bar"]
            prior_targets = {s: Decimal(v) for s, v in state["prior_targets"].items()}
        latest = history[-1].timestamp if history else None
        gap = previous is not None and (
            observed_at - previous["observed_at"] > HOUR
            or (latest is not None and last_bar is not None and latest > last_bar + HOUR)
        )
        cancelled = len(pending) if gap else 0
        if gap:
            pending, prior_targets = [], dict.fromkeys(SEATS, Decimal(0))
        eligible, retained = None, []
        for item in pending:
            due = item["decision_at"] + config.execution_delay_hours * HOUR
            if observed_at > due + EXPIRY_GRACE:
                cancelled += 1
            elif observed_at >= due:
                eligible = item
            else:
                retained.append(item)
        pending = retained
        requests = (
            {s: Decimal(v) for s, v in eligible["requests"].items()}
            if eligible
            else dict.fromkeys(SEATS)
        )
        allocation, fills = account.rebalance(
            observed_at,
            price,
            requests,
            decision_at=eligible["decision_at"] if eligible else None,
        )
        decision = None
        if (
            history
            and latest != last_bar
            and len(history) >= warmup
            and 0 <= observed_at - history[-1].available_at <= MAX_CANDLE_AGE
        ):
            targets = {}
            for seat in SEATS:
                policy = policies[getattr(config, seat)]
                target = policy.decide(history, observed_at, prior_targets[seat]).target_fraction
                if target is None:
                    raise DataError("Fresh, warmed shadow policy unexpectedly unavailable.")
                targets[seat] = prior_targets[seat] = target
            decision = {"decision_at": observed_at, "requests": plain(targets), "bar": latest}
            pending.append(decision)
            last_bar = latest
        record = plain(
            {
                "status": "paper_observation",
                "observed_at": observed_at,
                "gap_or_downtime": gap,
                "cancelled_decisions": cancelled,
                "quote_url": QUOTE_URL,
                "quote_sha256": digest(body),
                "raw_quote": body.decode("utf-8"),
                "effective_slippage_bps": account.config.slippage_bps,
                "history": [asdict(c) for c in history],
                "history_receipts": receipts,
                "decision": decision,
                "allocation": asdict(allocation),
                "fills": [asdict(f) for f in fills],
                "mark": account.mark(observed_at, price),
                "state": {
                    "cash": account.cash,
                    "btc": account.btc,
                    "net_cash_flow": account.net_cash_flow,
                    "fees": account.fees,
                    "slippage": account.slippage,
                    "pending": pending,
                    "prior_targets": prior_targets,
                    "last_bar": last_bar,
                },
            }
        )
        db.execute("INSERT INTO events VALUES (?, ?)", (observed_at, json.dumps(record)))
    return record
