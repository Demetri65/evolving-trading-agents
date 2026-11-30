import json
import sqlite3
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from trading_game.collector import connect, initialize
from trading_game.data_plan import HOUR, DataError
from trading_game.shadow import initialize_shadow, quote_midpoint, shadow_step

ROOT = Path(__file__).resolve().parents[1]
START = 1704067200
NOW = START + 170 * HOUR + 120


def at(value):
    return lambda: datetime.fromtimestamp(value, UTC)


def setup(tmp_path, *, receipt_offset=0):
    output, database = tmp_path / "pilot", tmp_path / "history.sqlite3"
    initialize_shadow(
        output,
        ROOT / "configs/baseline_policies.toml",
        ROOT / "configs/paper_account.toml",
        now=at(NOW),
    )
    with connect(database) as db:
        initialize(db, START)
        db.execute(
            "INSERT INTO requests VALUES (1, 'fixture', ?, 'fixture', ?)",
            (at(NOW + receipt_offset)().isoformat(), b"fixture"),
        )
        for i in range(170):
            db.execute(
                "INSERT INTO candles VALUES (?, ?, ?, ?, ?, '1', 1)",
                (START + i * HOUR, str(100 + i), str(101 + i), str(99 + i), str(100 + i)),
            )
    return output, database


def quote(when=NOW, *, bid="150", ask="150"):
    return json.dumps(
        {
            "pricebook": {
                "product_id": "BTC-USD",
                "time": at(when)().isoformat(),
                "bids": [{"price": bid}],
                "asks": [{"price": ask}],
            }
        }
    ).encode()


def rows(output):
    with sqlite3.connect(output / "journal.sqlite3") as db:
        return db.execute("SELECT COUNT(*) FROM events").fetchone()[0]


def test_forward_decision_receipt_time_delay_and_restart(tmp_path):
    output, database = setup(tmp_path)
    first = shadow_step(output, database, fetch=lambda: quote(), now=at(NOW))
    assert first["decision"]["decision_at"] == NOW
    assert first["decision"]["bar"] + HOUR == NOW - 120
    assert first["fills"] == []
    # Repeated runs are idempotent and do not even fetch again.
    repeated = shadow_step(
        output, database, fetch=lambda: pytest.fail("duplicate fetch"), now=at(NOW)
    )
    assert repeated["status"] == "already_observed_recently"
    early = shadow_step(output, database, fetch=lambda: quote(NOW + 3300), now=at(NOW + 3300))
    assert early["fills"] == []
    later = shadow_step(output, database, fetch=lambda: quote(NOW + HOUR), now=at(NOW + HOUR))
    assert later["fills"]
    assert all(f["timestamp"] == NOW + HOUR for f in later["fills"])
    assert all(f["decision_at"] == NOW for f in later["fills"])
    assert all(Decimal(f["reference_price"]) == 150 for f in later["fills"])
    assert Decimal(later["mark"]["net_pnl_usd"]) < 0  # Costs, not a historical fill.
    assert rows(output) == 3


def test_downtime_cancels_orders_and_never_replays_missed_trades(tmp_path):
    output, database = setup(tmp_path)
    shadow_step(output, database, fetch=lambda: quote(), now=at(NOW))
    later = shadow_step(
        output, database, fetch=lambda: quote(NOW + 4 * HOUR), now=at(NOW + 4 * HOUR)
    )
    assert later["cancelled_decisions"] == 1
    assert later["gap_or_downtime"]
    assert later["fills"] == [] and later["decision"] is None


def test_future_receipts_cannot_inform_a_forward_decision(tmp_path):
    output, database = setup(tmp_path, receipt_offset=1)
    result = shadow_step(output, database, fetch=lambda: quote(), now=at(NOW))
    assert result["history"] == [] and result["decision"] is None


@pytest.mark.parametrize(
    "body",
    [
        quote(NOW - 31),
        quote(NOW + 1),
        quote(bid="NaN"),
        quote(bid="160", ask="150"),
        quote(bid="garbage"),
    ],
)
def test_bad_quotes_cannot_write_a_fill_or_journal_entry(tmp_path, body):
    output, database = setup(tmp_path)
    with pytest.raises(DataError):
        shadow_step(output, database, fetch=lambda: body, now=at(NOW))
    assert rows(output) == 0


def test_spread_is_an_execution_cost_floor():
    midpoint, half_spread = quote_midpoint(quote(bid="149", ask="151"), NOW)
    assert midpoint == 150
    assert half_spread == Decimal(10000) / 150


def test_frozen_config_and_manifest_cannot_be_changed(tmp_path):
    output, database = setup(tmp_path)
    path = output / "account.toml"
    original = path.read_bytes()
    path.write_bytes(original + b"\n# changed\n")
    with pytest.raises(DataError, match="configuration changed"):
        shadow_step(output, database, fetch=lambda: quote(), now=at(NOW))
    path.write_bytes(original)
    manifest = output / "manifest.json"
    manifest.write_text(manifest.read_text() + "\n")
    with pytest.raises(DataError, match="manifest changed"):
        shadow_step(output, database, fetch=lambda: quote(), now=at(NOW))
    assert rows(output) == 0


def test_expired_forward_window_rejects_new_observations(tmp_path):
    output, database = setup(tmp_path)
    with pytest.raises(DataError, match="window"):
        shadow_step(output, database, fetch=lambda: quote(), now=at(NOW + 28 * 86400))
