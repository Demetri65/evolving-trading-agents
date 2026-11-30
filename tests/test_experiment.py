import json
from dataclasses import replace
from decimal import Decimal

import numpy as np
import pytest
from test_evolution import ROOT, START, bars, policies

from trading_game.accounting import PaperConfig
from trading_game.data_plan import HOUR, DataError
from trading_game.evolution import CONDITIONS, ExperimentConfig, Member
from trading_game.experiment import Cohort, run_experiment
from trading_game.market_data import Candle

D = Decimal


def configuration():
    return ExperimentConfig(
        seeds=(17,), allocation_rules=("proportional",), evaluation_block_hours=24, round_hours=24
    )


def fake_evaluator(*, candidate_last=0.1):
    base = {Member(p).id: (i + 1) * 0.01 for i, p in enumerate(policies())}

    class Evaluator:
        def __init__(self, history, cutoff, config):
            self.cutoff = cutoff

        def window_description(self):
            return [{"end_exclusive": self.cutoff - i * 24 * HOUR} for i in (2, 1, 0)]

        def table(self, members, account):
            table = np.zeros((3, len(members), len(members)))
            for i, member in enumerate(members):
                table[:, i, :] = base.get(member.id, 0.1)
                if member.id not in base:
                    table[-1, i, :] = candidate_last
            return table, np.zeros_like(table)

    return Evaluator


def cohort(config=None):
    return Cohort(
        config or configuration(), PaperConfig.read(ROOT / "configs/paper_account.toml"), policies()
    )


def test_four_conditions_change_only_their_allowed_population_components():
    c = cohort()
    history = bars(c.config.history_hours)
    initial = c.arms[0].members.copy()
    update = c.learn(history, history[-1].available_at, evaluator_factory=fake_evaluator())
    arms = {a.condition: a for a in c.arms}
    assert set(arms) == set(CONDITIONS)
    assert arms["fixed_agents"].desired == arms["fixed_agents"].owners
    assert arms["fixed_mixture"].shares == [1 / 3] * 3
    assert arms["selection_only"].members == initial
    assert arms["selection_only"].shares != [1 / 3] * 3
    assert len(arms["selection_mutation"].members) == 4
    assert update["arms"][-1]["mutation"]["accepted"]
    for arm in c.arms:
        assert len(arm.owners) == 2 and sum(arm.shares) == pytest.approx(1)
        assert arm.account.cash == 10000 and not arm.account.fills


def test_candidate_construction_cannot_see_its_later_admission_window():
    a, b = cohort(), cohort()
    history = bars(a.config.history_hours)
    good = a.learn(history, history[-1].available_at, evaluator_factory=fake_evaluator())
    bad = b.learn(
        history, history[-1].available_at, evaluator_factory=fake_evaluator(candidate_last=-1)
    )
    left, right = good["arms"][-1]["mutation"], bad["arms"][-1]["mutation"]
    assert left["parent_id"] == right["parent_id"] and left["child_id"] == right["child_id"]
    assert left["opponent_shares"] == right["opponent_shares"]
    assert left["accepted"] and not right["accepted"]


def test_common_random_seats_match_when_population_weights_match():
    c = cohort(replace(configuration(), max_population=3))

    class Neutral(fake_evaluator()):
        def table(self, members, account):
            return np.zeros((3, len(members), len(members))), np.zeros(
                (3, len(members), len(members))
            )

    history = bars(c.config.history_hours)
    c.learn(history, history[-1].available_at, evaluator_factory=Neutral)
    assert c.arms[1].desired == c.arms[2].desired == c.arms[3].desired


def test_identity_switch_liquidates_with_costs_and_never_resets_wealth():
    c = cohort()
    arm = c.arms[0]
    old = arm.owners["agent_a"]
    new = arm.members[-1]
    arm.pending.append(
        {
            "decision_at": START,
            "owners": arm.owners.copy(),
            "requests": {"agent_a": "1", "agent_b": "0"},
        }
    )
    arm.advance(START + HOUR, D(100))
    previous_cash = arm.account.cash
    arm.pending.append(
        {
            "decision_at": START + HOUR,
            "owners": {**arm.owners, "agent_a": new},
            "requests": {"agent_a": "1", "agent_b": "0"},
        }
    )
    result = arm.advance(START + 2 * HOUR, D(100))
    assert [f["side"] for f in result["fills"]] == ["sell", "buy"]
    assert [f["strategy_id"] for f in result["fills"]] == [old, new]
    assert arm.positions[old] == 0 and arm.positions[new] > 0
    assert arm.account.cash < previous_cash
    mark = arm.mark(START + 2 * HOUR, D(100))
    assert D(mark["strategy_pnl_usd"][old]) < 0 and D(mark["strategy_pnl_usd"][new]) < 0
    assert sum(D(v) for v in mark["strategy_pnl_usd"].values()) == D(mark["net_pnl_usd"])


def test_restart_preserves_all_conditions_pending_decisions_and_costs():
    c = cohort()
    history = bars(c.config.history_hours)
    now = history[-1].available_at
    c.learn(history, now, evaluator_factory=fake_evaluator())
    c.observe(history, now)
    restored = cohort()
    restored.restore(json.loads(json.dumps(c.snapshot())))
    left, right = c.advance(now + HOUR, D(110)), restored.advance(now + HOUR, D(110))
    assert left == right
    assert c.mark(now + HOUR, D(110)) == restored.mark(now + HOUR, D(110))
    assert c.snapshot() == restored.snapshot()


def test_policy_memory_is_isolated_and_off_seat_members_keep_observing():
    c = cohort()
    c.start = START
    history = [
        Candle(t.timestamp, D(100), D(100), D(100), D(100), D(1))
        for t in bars(c.config.history_hours)
    ]
    latest = history[-1].timestamp
    member_id = next(i for i, m in c.registry.items() if m.policy.family == "mean_reversion")
    for index, arm in enumerate(c.arms):
        c.signal_states[f"{arm.id}:{member_id}"] = {
            "bar": latest - HOUR,
            "target": "1" if index != 1 else "0",
        }
        if index < 2:
            arm.desired = dict.fromkeys(arm.desired, member_id)
        else:
            arm.desired = dict.fromkeys(arm.desired, arm.members[0])
    c.signal_states[f"{c.arms[0].id}:{member_id}"]["bar"] = latest
    del c.signal_states[f"{c.arms[1].id}:{member_id}"]
    decisions = c.observe(history, history[-1].available_at)
    # Zero-variance prices preserve each account's own prior mean-reversion intent.
    assert set(decisions[0]["requests"].values()) == {"1"}
    assert set(decisions[1]["requests"].values()) == {"0"}
    # These members were not in a seat, yet their local memories advanced.
    for arm in c.arms[2:]:
        assert c.signal_states[f"{arm.id}:{member_id}"] == {"bar": latest, "target": "1"}


def test_gap_cancels_pending_without_discarding_holdings():
    c = cohort()
    history = bars(c.config.history_hours)
    now = history[-1].available_at
    c.learn(history, now, evaluator_factory=fake_evaluator())
    c.observe(history, now)
    c.advance(now + HOUR, D(110))
    positions = [a.account.btc.copy() for a in c.arms]
    for arm in c.arms:
        arm.pending.append(
            {
                "decision_at": now + HOUR,
                "owners": arm.owners.copy(),
                "requests": dict.fromkeys(arm.owners, "0"),
            }
        )
    c.advance(now + 4 * HOUR, D(110), gap=True)
    assert [a.account.btc for a in c.arms] == positions
    assert all(a.cancelled == 1 for a in c.arms)
    with pytest.raises(DataError, match="future"):
        c.learn(history, now - 1)


def test_real_four_condition_training_run_is_repeatable_and_train_only(tmp_path, monkeypatch):
    config = configuration()
    history = bars(config.history_hours + 2 * config.round_hours + 1)
    requests = []

    def load(dataset, split):
        requests.append(split)
        return [history]

    monkeypatch.setattr("trading_game.experiment.load_segments", load)
    (tmp_path / "manifest.json").write_text(
        json.dumps({"splits": {"train": {"sha256": "fixture"}}})
    )
    settings = tmp_path / "experiment.toml"
    settings.write_text(
        'schema_version=1\nseeds=[17]\nallocation_rules=["proportional"]\n'
        "round_hours=24\nevaluation_block_hours=24\n"
    )
    args = (
        tmp_path,
        ROOT / "configs/baseline_policies.toml",
        ROOT / "configs/paper_account.toml",
        settings,
    )
    first = run_experiment(*args, tmp_path / "one", max_rounds=2)
    second = run_experiment(*args, tmp_path / "two", max_rounds=2)
    assert first["rounds"] == second["rounds"] == 2
    assert first["accounts"] == 4 and first["mutation_evaluations"] == 2
    assert first["output_sha256"] == second["output_sha256"]
    assert requests == ["train", "train"]
    assert len(first["summary"]["comparisons"]) == 3
    assert (tmp_path / "one/final_state.json").read_bytes() == (
        tmp_path / "two/final_state.json"
    ).read_bytes()
    with pytest.raises(FileExistsError):
        run_experiment(*args, tmp_path / "one", max_rounds=2)
