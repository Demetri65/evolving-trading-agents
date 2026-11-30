import csv
import json
import random
from dataclasses import replace
from decimal import ROUND_DOWN, Decimal
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest

from trading_game.accounting import SEATS, PaperAccount, PaperConfig, allocate
from trading_game.data_plan import HOUR, DataError, parse_utc, utc_text
from trading_game.market_data import fetch_dataset
from trading_game.paper_replay import replay_training

D = Decimal
ROOT = Path(__file__).resolve().parents[1]
START = parse_utc("2024-01-01T00:00:00Z")


def config(**updates):
    return replace(PaperConfig.read(ROOT / "configs/paper_account.toml"), **updates)


def requests(a=None, b=None):
    return {"agent_a": None if a is None else D(a), "agent_b": None if b is None else D(b)}


def trade(account, hour, a=None, b=None, price="100"):
    return account.rebalance(
        START + hour * HOUR,
        D(price),
        requests(a, b),
        decision_at=None if a is None and b is None else START + (hour - 1) * HOUR,
    )


def test_allocation_competition_and_symmetry():
    settings = config()
    current = dict.fromkeys(SEATS, D(0))
    alone = allocate(requests("1", "0"), D(10000), current, settings)
    both = allocate(requests("1", "1"), D(10000), current, settings)
    assert alone.granted_usd == {"agent_a": D(6000), "agent_b": D(0)}
    assert both.granted_usd == dict.fromkeys(SEATS, D(4000))
    uneven = allocate(requests("0.5", "1"), D(10000), current, settings)
    reversed_seats = allocate(requests("1", "0.5"), D(10000), current, settings)
    assert uneven.granted_usd["agent_a"] == reversed_seats.granted_usd["agent_b"]
    assert sum(uneven.granted_usd.values()) <= D(8000)
    poor = allocate(requests("1", "1"), D(1000), current, settings)
    assert poor.shared_budget_usd == 0


def test_costed_round_trip_reconciles_exactly():
    account = PaperAccount(config())
    _, fills = trade(account, 1, "1", "0")
    assert len(fills) == 1
    assert fills[0].btc == 60
    assert fills[0].fill_price == D("100.05")
    assert fills[0].fee_usd == D("36.018")
    assert account.cash == D("3960.982")
    mark = account.mark(START + HOUR, D(100))
    assert mark["net_pnl_usd"] == -D("39.018")
    trade(account, 2, "0", "0")
    final = account.mark(START + 2 * HOUR, D(100))
    assert final["cash_usd"] == D(9922)
    assert final["fees_usd"] == D(72)
    assert final["slippage_usd"] == D(6)
    assert final["agent_a_pnl_usd"] == -D(78)
    assert final["agent_b_pnl_usd"] == 0


def test_fee_aware_buy_scaling_has_no_first_seat_advantage():
    account = PaperAccount(config())
    allocation, fills = trade(account, 1, "1", "1")
    expected = (D(4000) / D("100.6503") / D("0.00000001")).to_integral_value(
        rounding=ROUND_DOWN
    ) * D("0.00000001")
    assert account.btc == dict.fromkeys(SEATS, expected)
    assert account.cash >= 2000
    assert sum(account.btc.values()) * 100 < sum(allocation.granted_usd.values())
    assert fills[0].btc == fills[1].btc


def test_hold_request_does_not_buy_again_and_none_is_not_exit():
    account = PaperAccount(config(fee_bps=D(0), slippage_bps=D(0)))
    trade(account, 1, "1", "0")
    original = account.btc.copy()
    assert trade(account, 2, "1", "0")[1] == []
    assert trade(account, 3)[1] == []
    assert account.btc == original
    assert trade(account, 4, "0", "0")[1][0].side == "sell"
    assert sum(account.btc.values()) == 0


def test_sells_fund_other_seat_and_ownership_changes_pay_costs():
    account = PaperAccount(config())
    trade(account, 1, "1", "0")
    _, fills = trade(account, 2, "0", "1")
    assert [f.side for f in fills] == ["sell", "buy"]
    assert [f.seat for f in fills] == ["agent_a", "agent_b"]
    assert account.btc["agent_a"] == 0 and account.btc["agent_b"] == 60
    assert all(fill.fee_usd > 0 for fill in fills)


def test_observed_price_jump_trims_exposure_without_new_policy_decision():
    account = PaperAccount(config(fee_bps=D(0), slippage_bps=D(0)))
    trade(account, 1, "1", "0")
    _, fills = trade(account, 2, price="200")
    assert account.btc["agent_a"] == 30
    assert fills[0].side == "sell" and fills[0].decision_at is None
    assert account.mark(START + 2 * HOUR, D(200))["net_pnl_usd"] == D(6000)


@pytest.mark.parametrize(
    "bad", [requests("-0.1", "0"), requests("1.1", "0"), requests("NaN", "0"), {"agent_a": D(1)}]
)
def test_bad_requests_do_not_change_account(bad):
    account = PaperAccount(config())
    with pytest.raises(DataError):
        account.rebalance(START + HOUR, D(100), bad, decision_at=START)
    assert account.cash == 10000 and not account.fills and sum(account.btc.values()) == 0


def test_delay_duplicate_and_out_of_order_execution_are_rejected():
    account = PaperAccount(config())
    with pytest.raises(DataError, match="delay"):
        account.rebalance(START, D(100), requests("1", "0"), decision_at=START)
    trade(account, 1, "1", "0")
    with pytest.raises(DataError, match="once"):
        trade(account, 1, "1", "0")
    account.mark(START + 2 * HOUR, D(100))
    with pytest.raises(DataError, match="chronological"):
        trade(account, 1, "0", "0")
    with pytest.raises(DataError, match="decision timestamp"):
        account.rebalance(START + 3 * HOUR, D(100), requests("1", "0"))


@pytest.mark.parametrize(
    "updates",
    [
        {"initial_cash_usd": D(-1)},
        {"fee_bps": D("NaN")},
        {"fee_bps": D(1001)},
        {"slippage_bps": D(501)},
        {"shared_exposure_cap_usd": D(10001)},
        {"per_agent_exposure_cap_usd": D(9000)},
        {"cash_reserve_usd": D(10000)},
        {"btc_step": D(0)},
        {"execution_delay_hours": 0},
        {"execution_delay_hours": True},
        {"agent_a": "unknown"},
    ],
)
def test_invalid_paper_configuration_is_rejected(updates):
    with pytest.raises(DataError):
        config(**updates)


def test_many_price_paths_preserve_shared_cash_and_attribution():
    generator = random.Random(12)
    account = PaperAccount(config(fee_bps=D(1000), slippage_bps=D(500)))
    for hour in range(1, 201):
        price = D(generator.randrange(10, 1000))
        a, b = (str(generator.randrange(0, 11) / 10) for _ in SEATS)
        trade(account, hour, a, b, str(price))
        snapshot = account.mark(START + hour * HOUR, price)
        assert account.cash >= account.config.cash_reserve_usd
        assert all(q >= 0 and q % account.config.btc_step == 0 for q in account.btc.values())
        assert sum(account.btc.values()) * price <= account.config.shared_exposure_cap_usd
        assert abs(
            snapshot["net_pnl_usd"] - sum(snapshot[f"{seat}_pnl_usd"] for seat in SEATS)
        ) < D("1e-18")


def fixture(tmp_path, *, future_price=None):
    data_config = tmp_path / "data.toml"
    data_config.write_text(
        'source = "coinbase_advanced_trade_public"\nproduct = "BTC-USD"\n'
        'granularity = "ONE_HOUR"\ngap_policy = "segment"\n'
        + "\n".join(
            f'[{name}]\nstart = "{utc_text(START + a * HOUR)}"\n'
            f'end = "{utc_text(START + b * HOUR)}"'
            for name, a, b in [("train", 0, 40), ("validation", 40, 44), ("test", 44, 48)]
        )
    )

    def fetch(url):
        query = parse_qs(urlparse(url).query)
        start, end = int(query["start"][0]), int(query["end"][0])
        rows = []
        for timestamp in range(start, end + 1, HOUR):
            hour = (timestamp - START) // HOUR
            if hour == 20:
                continue
            price = future_price if future_price is not None and hour >= 32 else 100 + 2 * hour
            rows.append(
                {
                    "start": str(timestamp),
                    "open": str(price),
                    "close": str(price),
                    "low": str(price - 1),
                    "high": str(price + 1),
                    "volume": "100",
                }
            )
        return json.dumps({"candles": rows}).encode()

    dataset = tmp_path / "dataset"
    fetch_dataset(data_config, dataset, fetch=fetch, pause=lambda _: None)
    policies = tmp_path / "policies.toml"
    policies.write_text(
        "schema_version = 1\n[trend_following]\nfast_hours = 2\nslow_hours = 3\n"
        "[mean_reversion]\nlookback_hours = 3\nentry_z = 2.0\nexit_z = 0.0\n"
        "[breakout]\nentry_hours = 3\nexit_hours = 2\n"
    )
    account = tmp_path / "account.toml"
    account.write_text(
        (ROOT / "configs/paper_account.toml")
        .read_text()
        .replace('agent_b = "mean_reversion"', 'agent_b = "breakout"')
    )
    return dataset, policies, account


def rows(path):
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


def test_replay_carries_wealth_across_gaps_cancels_stale_orders_and_uses_training_only(tmp_path):
    inputs = fixture(tmp_path)
    output = tmp_path / "run"
    report = replay_training(*inputs, output)
    assert report["rows"] == 39 and report["segments"] == 2
    assert report["gap_hours"] == 1 and report["warmup_rows"] == 6
    assert report["canceled_pending_decisions"] > 0
    marks = rows(output / "equity.csv")
    first_after_gap = next(row for row in marks if row["segment_id"] == "1")
    assert first_after_gap["elapsed_hours"] == "2"
    assert D(first_after_gap["agent_a_btc"]) > 0  # No free liquidation/reset at the gap.
    assert D(first_after_gap["equity_usd"]) != D(10000)
    fills = rows(output / "fills.csv")
    assert parse_utc(fills[0]["timestamp"]) == START + 5 * HOUR
    for fill in fills:
        assert parse_utc(fill["timestamp"]) < START + 40 * HOUR
        if fill["decision_at"]:
            assert parse_utc(fill["timestamp"]) >= parse_utc(fill["decision_at"]) + HOUR
    assert report == replay_training(*inputs, tmp_path / "repeat")
    with pytest.raises(FileExistsError):
        replay_training(*inputs, output)


def test_future_prices_cannot_change_earlier_allocations_or_fills(tmp_path):
    outputs = []
    for name, price in [("rise", 300), ("fall", 10)]:
        directory = tmp_path / name
        directory.mkdir()
        inputs = fixture(directory, future_price=price)
        output = directory / "run"
        replay_training(*inputs, output)
        outputs.append(output)
    for name in ("allocations.csv", "fills.csv"):
        before = [
            [row for row in rows(output / name) if parse_utc(row["timestamp"]) < START + 32 * HOUR]
            for output in outputs
        ]
        assert before[0] == before[1]
