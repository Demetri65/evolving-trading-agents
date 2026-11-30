import json
import sqlite3
from datetime import UTC, datetime

import pytest
from test_evolution import ROOT, START, bars
from test_experiment import configuration, fake_evaluator

from trading_game.collector import connect, initialize
from trading_game.data_plan import HOUR, DataError
from trading_game.experiment import Cohort
from trading_game.forward_experiment import forward_report, forward_step, initialize_forward


def at(value):
    return lambda: datetime.fromtimestamp(value, UTC)


def quote(when, price="150"):
    return json.dumps(
        {
            "pricebook": {
                "product_id": "BTC-USD",
                "time": at(when)().isoformat(),
                "bids": [{"price": price}],
                "asks": [{"price": price}],
            }
        }
    ).encode()


def setup(tmp_path, monkeypatch):
    config = configuration()
    settings = tmp_path / "experiment.toml"
    settings.write_text(
        'schema_version=1\nseeds=[17]\nallocation_rules=["proportional"]\n'
        "round_hours=24\nevaluation_block_hours=24\n"
    )
    history = bars(config.history_hours)
    now = history[-1].available_at + 120
    output, database = tmp_path / "forward", tmp_path / "history.sqlite3"
    initialize_forward(
        output,
        ROOT / "configs/baseline_policies.toml",
        ROOT / "configs/paper_account.toml",
        settings,
        now=at(now),
    )
    with connect(database) as db:
        initialize(db, START)
        db.execute(
            "INSERT INTO requests VALUES (1,'fixture',?,'fixture',?)",
            (at(now)().isoformat(), b"fixture"),
        )
        for c in history:
            db.execute(
                "INSERT INTO candles VALUES (?,?,?,?,?,?,1)",
                (c.timestamp, str(c.open), str(c.high), str(c.low), str(c.close), str(c.volume)),
            )
    original = Cohort.learn

    def learn(self, history, cutoff):
        return original(self, history, cutoff, evaluator_factory=fake_evaluator())

    monkeypatch.setattr(Cohort, "learn", learn)
    return output, database, now


def journal(output):
    with sqlite3.connect(output / "journal.sqlite3") as db:
        state = db.execute("SELECT value FROM metadata WHERE key='state'").fetchone()[0]
        events = db.execute("SELECT body FROM events ORDER BY observed_at").fetchall()
    return state, events


def test_forward_decisions_are_timed_after_learning_and_resume_with_equal_observations(
    tmp_path, monkeypatch
):
    output, database, now = setup(tmp_path, monkeypatch)
    clock = iter((at(now)(), at(now + 7)()))
    first = forward_step(output, database, fetch=lambda: quote(now + 7), now=lambda: next(clock))
    assert first["information_cutoff"] == now and first["observed_at"] == now + 7
    assert first["round"]["computed_by"] == now + 7
    assert len(first["decisions"]) == len(first["accounts"]) == 4
    assert all(d["decision_at"] == now + 7 for d in first["decisions"])
    assert not any(e["fills"] for e in first["executions"])
    duplicate = forward_step(
        output, database, fetch=lambda: pytest.fail("duplicate request"), now=at(now + 7)
    )
    assert duplicate["status"] == "already_observed_recently"
    later = forward_step(
        output, database, fetch=lambda: quote(now + 7 + HOUR), now=at(now + 7 + HOUR)
    )
    trades = [f for e in later["executions"] for f in e["fills"]]
    assert trades and all(f["timestamp"] == now + 7 + HOUR for f in trades)
    assert all(f["decision_at"] == now + 7 for f in trades)
    report = forward_report(output)
    assert report["observations"] == 2 and report["rounds"] == 1
    assert len(report["summary"]["accounts"]) == 4
    assert all(m["timestamp"] == now + 7 + HOUR for m in report["summary"]["accounts"])


def test_forward_downtime_cannot_backfill_trades_in_any_condition(tmp_path, monkeypatch):
    output, database, now = setup(tmp_path, monkeypatch)
    forward_step(output, database, fetch=lambda: quote(now), now=at(now))
    resumed = forward_step(
        output, database, fetch=lambda: quote(now + 4 * HOUR), now=at(now + 4 * HOUR)
    )
    assert resumed["gap_or_downtime"] and not resumed["decisions"]
    assert not any(e["fills"] for e in resumed["executions"])
    assert all(m["cancelled_decisions"] == 1 for m in resumed["accounts"])


def test_failed_multi_account_step_rolls_back_every_arm_and_population(tmp_path, monkeypatch):
    output, database, now = setup(tmp_path, monkeypatch)
    before = journal(output)
    original = Cohort.mark

    def fail(self, when, price):
        original(self, when, price)
        raise DataError("Injected failure after all account marks")

    monkeypatch.setattr(Cohort, "mark", fail)
    with pytest.raises(DataError, match="Injected"):
        forward_step(output, database, fetch=lambda: quote(now), now=at(now))
    assert journal(output) == before
    monkeypatch.setattr(Cohort, "mark", original)
    completed = forward_step(output, database, fetch=lambda: quote(now), now=at(now))
    assert completed["round"]["round"] == 0
    assert len(journal(output)[1]) == 1


def test_forward_rejects_stale_quotes_config_changes_and_expired_window(tmp_path, monkeypatch):
    output, database, now = setup(tmp_path, monkeypatch)
    before = journal(output)
    with pytest.raises(DataError, match="stale"):
        forward_step(output, database, fetch=lambda: quote(now - 60), now=at(now))
    assert journal(output) == before
    with pytest.raises(DataError, match="window"):
        forward_step(output, database, fetch=lambda: quote(now), now=at(now + 28 * 86400))
    settings = output / "experiment.toml"
    settings.write_text(settings.read_text() + "\n# changed\n")
    with pytest.raises(DataError, match="configuration changed"):
        forward_step(output, database, fetch=lambda: quote(now), now=at(now))


def test_late_received_history_does_not_create_forward_decisions(tmp_path, monkeypatch):
    output, database, now = setup(tmp_path, monkeypatch)
    with connect(database) as db:
        db.execute("UPDATE requests SET received_at=?", (at(now + 1)().isoformat(),))
    event = forward_step(output, database, fetch=lambda: quote(now), now=at(now))
    assert event["phase"] == "waiting_for_fitness_history"
    assert event["decisions"] == [] and event["round"] is None
