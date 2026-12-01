import math
from dataclasses import replace
from decimal import Decimal
from pathlib import Path

import numpy as np
import pytest

from trading_game.accounting import PaperConfig
from trading_game.data_plan import HOUR, DataError
from trading_game.evolution import (
    COMMON_WARMUP,
    ExperimentConfig,
    Member,
    PastEvaluator,
    generator,
    mutation_admission,
    propose_mutation,
    select_shares,
    transition_cost_reserve,
)
from trading_game.market_data import Candle
from trading_game.strategies import MeanReversion, load_policies

ROOT = Path(__file__).resolve().parents[1]
D = Decimal
START = 1704067200


def bars(count, *, start=START):
    result = []
    for i in range(count):
        price = D(100) + D(i) / 100
        result.append(
            Candle(start + i * HOUR, price, price + D("0.005"), price - D("0.005"), price, D(1))
        )
    return result


def policies():
    return load_policies(ROOT / "configs/baseline_policies.toml")


def test_mutations_change_one_bounded_parameter_and_preserve_family():
    for policy in policies():
        parent = Member(policy)
        for seed in range(30):
            child, change = propose_mutation(parent, [parent.id], generator(seed, 0, "test"))
            assert child.id != parent.id and child.policy.family == parent.policy.family
            assert child.policy.required_history <= COMMON_WARMUP
            assert D("0.5") <= child.request_fraction <= 1
            before = {
                **parent.spec()["parameters"],
                "request_fraction": str(parent.request_fraction),
            }
            after = {**child.spec()["parameters"], "request_fraction": str(child.request_fraction)}
            assert sum(before[k] != after[k] for k in before) == 1
            assert change["parameter"] in before
            assert Member.restore(child.spec()).id == child.id
            repeated, _ = propose_mutation(parent, [parent.id], generator(seed, 0, "test"))
            assert repeated == child


def test_equivalent_decimals_do_not_create_fake_new_strategies():
    a = Member(MeanReversion(24, D("2.0"), D("0.0")))
    b = Member(MeanReversion(24, D("2"), D("0")))
    assert a.id == b.id


def test_legacy_ids_and_restore_stay_compatible_with_saved_experiments():
    expected = (
        ("trend_following-31fff91003a7", "trend_following-2cb613ce2e6d87fa"),
        ("mean_reversion-9241d5418f74", "mean_reversion-4dc3971ff81d9aea"),
        ("breakout-77775cd5af01", "breakout-7c4b787dfa5df2bc"),
    )
    for policy, (policy_id, member_id) in zip(policies(), expected, strict=True):
        member = Member(policy)
        assert policy.policy_id == policy_id and member.id == member_id
        assert "filter_bps" not in member.spec()["parameters"]
        assert Member.restore(member.spec()) == member
        assert replace(policy, filter_bps=0).policy_id == policy_id


def test_cost_filter_is_preserved_through_mutation_and_state_restore():
    from trading_game.experiment import Cohort

    revised = load_policies(ROOT / "configs/cost_aware_policies.toml")
    for policy in revised:
        parent = Member(policy)
        for seed in range(10):
            child, change = propose_mutation(parent, [parent.id], generator(seed, 0, "test"))
            assert change["parameter"] != "filter_bps"
            assert child.policy.filter_bps == 131
            assert Member.restore(child.spec()) == child
    cohort = Cohort(
        ExperimentConfig(), PaperConfig.read(ROOT / "configs/paper_account.toml"), revised
    )
    saved = cohort.snapshot()
    cohort.restore(saved)
    assert cohort.snapshot() == saved


def test_replicator_selection_matches_analytic_logistic_solution():
    result = select_shares([[0.1, 0.1], [-0.1, -0.1]], [0.5, 0.5], 10)
    assert result[0] == pytest.approx(1 / (1 + math.exp(-2)), abs=1e-9)
    assert sum(result) == pytest.approx(1)
    assert select_shares([[-1, -1], [-1, -1]], [0.2, 0.8], 10) == pytest.approx([0.2, 0.8])
    assert select_shares([[1, 1], [0, 0]], [0, 1], 10) == pytest.approx([0, 1])


def test_admission_requires_later_window_gain_and_absolute_net_profit():
    config = ExperimentConfig()
    tables = np.zeros((3, 3, 3))
    child = np.full((3, 3), 0.02)
    good = mutation_admission(child, tables, [1 / 3] * 3, 0, np.zeros((3, 3)), config)
    assert good["accepted"]
    child[-1] = -0.01
    bad = mutation_admission(child, tables, [1 / 3] * 3, 0, np.zeros((3, 3)), config)
    assert bad["checks"]["screening_beats_parent"]
    assert not bad["checks"]["admission_beats_parent"] and not bad["accepted"]
    # A candidate can beat a losing parent and still be rejected for losing to cash.
    tables[:] = -0.02
    child[:] = -0.01
    assert not mutation_admission(child, tables, [1 / 3] * 3, 0, np.zeros((3, 3)), config)[
        "accepted"
    ]
    assert not mutation_admission(
        np.full((3, 3), 0.1), np.zeros((3, 3, 3)), [1 / 3] * 3, 0, np.full((3, 3), 0.16), config
    )["accepted"]


def test_fitness_uses_three_chronological_windows_and_rejects_future_or_missing_bars():
    config = ExperimentConfig(evaluation_block_hours=24)
    history = bars(config.history_hours)
    cutoff = history[-1].available_at
    evaluator = PastEvaluator(history, cutoff, config)
    windows = evaluator.window_description()
    assert windows[0]["end_exclusive"] == windows[1]["score_start"]
    assert windows[1]["end_exclusive"] == windows[2]["score_start"]
    assert windows[-1]["end_exclusive"] == cutoff
    with pytest.raises(DataError, match="completed"):
        PastEvaluator(history, cutoff - 1, config)
    with pytest.raises(DataError, match="continuous"):
        PastEvaluator(history[:100] + history[101:], cutoff, config)
    members = [Member(p) for p in policies()]
    account = PaperConfig.read(ROOT / "configs/paper_account.toml")
    table, _ = evaluator.table(members, account)
    reverse, _ = evaluator.table(list(reversed(members)), account)
    assert np.allclose(reverse, table[:, ::-1, ::-1])
    assert np.isfinite(table).all()


def test_cost_aware_gate_prices_outgoing_sale_and_rejects_inconsistent_gains():
    account = PaperConfig.read(ROOT / "configs/paper_account.toml")
    config = ExperimentConfig(cost_aware_admission=True)
    reserve = transition_cost_reserve(account)
    # $6000 sold at 5 bps below mark, plus 60 bps fee on that fill / $5000 funding.
    assert reserve == pytest.approx((3 + 5997 * 0.006) / 5000)
    tables, dd, shares = np.zeros((3, 3, 3)), np.zeros((3, 3)), [1 / 3] * 3

    def check(payoffs, settings=config):
        return mutation_admission(np.asarray(payoffs), tables, shares, 0, dd, settings, account)

    small = np.full((3, 3), 0.005)
    assert check(small, ExperimentConfig())["accepted"]
    rejected = check(small)
    assert not rejected["accepted"]
    assert not rejected["checks"]["admission_parent_covers_transition"]
    assert rejected["required_gain_with_transition"] == pytest.approx(reserve + 0.0005)
    inconsistent = np.array([[-0.001] * 3, [0.04] * 3, [0.02] * 3])
    assert check(inconsistent)["checks"]["screening_covers_transition"]
    assert not check(inconsistent)["checks"]["screening_consistent"]
    assert check(np.full((3, 3), 0.02))["accepted"]
    with pytest.raises(DataError, match="actual paper cost"):
        mutation_admission(small, tables, shares, 0, dd, config)


@pytest.mark.parametrize(
    "update",
    [
        {"seeds": ()},
        {"seeds": (17, 17)},
        {"seeds": (True,)},
        {"round_hours": 0},
        {"round_hours": 24, "evaluation_block_hours": 168},
        {"evaluation_block_hours": 1},
        {"allocation_rules": ("unknown",)},
        {"selection_time": float("nan")},
        {"mutation_share": 1},
        {"max_population": 2},
        {"codex_feedback": "unbounded"},
        {"cost_aware_admission": 1},
    ],
)
def test_invalid_experiment_controls_rejected(update):
    with pytest.raises(DataError):
        replace(ExperimentConfig(), **update)
