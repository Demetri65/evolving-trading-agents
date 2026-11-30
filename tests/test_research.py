from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import pytest

from trading_game.accounting import SEATS, PaperConfig, allocate
from trading_game.data_plan import HOUR, DataError
from trading_game.market_data import Candle
from trading_game.research import allocation_sweep, benchmark, episode, prepare_signals
from trading_game.strategies import load_policies

ROOT = Path(__file__).resolve().parents[1]
D = Decimal


def config(**changes):
    return replace(PaperConfig.read(ROOT / "configs/paper_account.toml"), **changes)


def candles(count=200):
    return [
        Candle(i * HOUR, D(100 + i), D(101 + i), D(99 + i), D(100 + i), D(1)) for i in range(count)
    ]


def test_uniform_rationing_redistributes_small_demands():
    requests = dict(zip(SEATS, (D("0.5"), D(1)), strict=True))
    current = dict.fromkeys(SEATS, D(0))
    uniform = allocate(requests, D(10000), current, config(allocation_rule="uniform"))
    proportional = allocate(requests, D(10000), current, config())
    assert list(uniform.granted_usd.values()) == [D(3000), D(5000)]
    assert proportional.granted_usd["agent_a"] == pytest.approx(D(8000) / 3)
    poor = allocate(requests, D(1000), current, config(allocation_rule="uniform"))
    assert list(poor.granted_usd.values()) == [0, 0]
    with pytest.raises(DataError):
        config(allocation_rule="invalid")


def test_both_allocation_grids_respect_demand_budget_and_seat_symmetry():
    cases = allocation_sweep(config())["cases"]
    assert len(cases) == 50
    for case in cases:
        granted = {s: D(v) for s, v in case["granted_usd"].items()}
        desired = {s: D(v) for s, v in case["requested_usd"].items()}
        assert all(0 <= granted[s] <= desired[s] for s in SEATS)
        assert sum(granted.values()) == pytest.approx(min(sum(desired.values()), D(8000)))
        reverse = next(
            c
            for c in cases
            if c["rule"] == case["rule"] and c["requests"] == list(reversed(case["requests"]))
        )
        assert granted["agent_a"] == D(reverse["granted_usd"]["agent_b"])


def test_half_request_does_not_decay_policy_state_or_use_future_bars():
    bars = candles()
    policies = load_policies(ROOT / "configs/baseline_policies.toml")
    signals = prepare_signals(bars, policies, 169)
    changed = bars[:180] + candles(400)[380:]
    again = prepare_signals(changed, policies, 169)
    assert signals["trend_following"][:180] == again["trend_following"][:180]
    assert signals["trend_following"][168:] == [D(1)] * 32
    variants = (("trend_following", D("0.5")), ("mean_reversion", D(1)))
    result = episode(bars, signals, variants, config())
    assert D(result["mean_requested_usd"][0]) <= 3000
    assert D(result["account_return"]) == pytest.approx(sum(D(p) for p in result["payoffs"]) / 2)


def test_benchmark_cancels_pending_entry_over_a_gap():
    bars = candles(3) + candles(10)[8:]
    signals = {"policy": [None, D(1), D(1), None, None]}
    result = benchmark(bars, signals, config(), use_initial_cap=False)
    assert result["status"] == "no_eligible_entry"
