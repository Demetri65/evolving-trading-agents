import copy
import json
import subprocess
from dataclasses import replace
from decimal import Decimal as D
from pathlib import Path

import numpy as np
import pytest
from test_evolution import ROOT, bars, policies
from test_experiment import configuration, fake_evaluator

from trading_game.accounting import PaperConfig
from trading_game.codex_proposer import CodexProposer, proposal_member, screening_context
from trading_game.data_plan import HOUR, DataError
from trading_game.evolution import COMMON_WARMUP, ExperimentConfig, Member, PastEvaluator
from trading_game.experiment import Cohort
from trading_game.market_data import Candle
from trading_game.rule_policy import Predicate


def proposal(threshold="0.01"):
    def pred(operator, value):
        return {
            "feature": "return",
            "window": 2,
            "slow_window": 2,
            "operator": operator,
            "threshold": value,
        }

    return {
        "name": "Return with exit band",
        "rationale": "Test separate entry and exit bands.",
        "entry": [{"all": [pred("gt", threshold)]}],
        "exit": [{"all": [pred("lt", "-0.02")]}],
        "request_fraction": "0.75",
    }


def prices(values):
    return [Candle(i * HOUR, D(v), D(v), D(v), D(v), D(10)) for i, v in enumerate(values)]


def test_generated_rule_enters_holds_exits_and_rejects_future_data():
    m = proposal_member(proposal())
    history = prices([100, 100, 102, 102, 101, 98])
    intent, decisions = D(0), []
    for i in range(2, len(history)):
        intent = m.policy.decide(history[: i + 1], history[i].available_at, intent).target_fraction
        decisions.append(intent)
    assert decisions == [1, 1, 1, 0]
    assert Member.restore(m.spec()).id == m.id
    with pytest.raises(DataError, match="completed"):
        m.policy.decide(history, history[-1].timestamp)
    with pytest.raises(DataError, match="continuous"):
        m.policy.decide(history[:2] + history[3:], history[-1].available_at)


def test_feature_values_match_hand_calculations_and_flat_prices_are_finite():
    history = prices([100, 110, 120])
    expected = {"return": D("0.2"), "zscore": D(3), "range_position": D(2), "volume_ratio": D(1)}
    for feature, value in expected.items():
        assert Predicate(feature, 2, 2, "gt", D(0)).value(history) == value
    sma = Predicate("sma_ratio", 2, 3, "gt", D(0))
    assert float(sma.value(history)) == pytest.approx(115 / 110 - 1)
    vol = Predicate("volatility", 2, 2, "gt", D(0))
    assert float(vol.value(history)) == pytest.approx((0.1 - (120 / 110 - 1)) / 2)
    for feature in ("zscore", "volatility", "range_position", "volume_ratio"):
        assert Predicate(feature, 2, 2, "gt", D(0)).value(prices([100] * 3)).is_finite()


def test_exit_has_priority_and_reordering_or_renaming_is_not_novelty():
    a = proposal()
    a["entry"][0]["all"].append(copy.deepcopy(a["entry"][0]["all"][0]))
    a["name"] = "Renamed"
    a["entry"][0]["all"][0]["threshold"] = "0.010"
    assert proposal_member(a).id == proposal_member(proposal()).id
    both = proposal()
    both["exit"] = copy.deepcopy(both["entry"])
    history = prices([100, 100, 102])
    assert proposal_member(both).policy.decide(history, 3 * HOUR).target_fraction == 0


@pytest.mark.parametrize(
    "change",
    [
        {"feature": "__import__('os').system('rm -rf /')"},
        {"window": -1},
        {"window": True},
        {"threshold": "NaN"},
        {"threshold": "Infinity"},
        {"threshold": 0.1},
        {"slow_window": 400},
        {"operator": "eval"},
    ],
)
def test_invalid_model_rules_are_rejected(change):
    p = proposal()
    p["entry"][0]["all"][0].update(change)
    with pytest.raises(DataError):
        proposal_member(p)


def fake_runner(calls, *, extra_event=None):
    def run(command, **kw):
        if command[1:] == ["login", "status"]:
            return subprocess.CompletedProcess(command, 0, "", "Logged in using ChatGPT")
        calls.append((command, kw))
        Path(command[command.index("--output-last-message") + 1]).write_text(json.dumps(proposal()))
        events = [{"type": "turn.completed", "usage": {"input_tokens": 100, "output_tokens": 50}}]
        if extra_event:
            events.append(extra_event)
        return subprocess.CompletedProcess(command, 0, "\n".join(json.dumps(e) for e in events), "")

    return run


def test_subscription_call_is_bounded_recorded_and_replayed_without_spending(tmp_path, monkeypatch):
    monkeypatch.setattr("trading_game.codex_proposer.shutil.which", lambda _: "/codex")
    monkeypatch.setenv("OPENAI_API_KEY", "test-secret-do-not-send")
    calls = []
    p = CodexProposer(tmp_path, ExperimentConfig(codex_max_calls=1), runner=fake_runner(calls))
    args = {"round_index": 0, "screening_cutoff": 123}
    member, receipt = p.propose({"past": [1, 2, 3]}, **args)
    assert receipt["status"] == "proposed" and member is not None
    command, kw = calls[0]
    assert 'forced_login_method="chatgpt"' in command
    assert "features.shell_tool=false" in command and 'web_search="disabled"' in command
    assert (
        "--ignore-user-config" in command and command[command.index("--sandbox") + 1] == "read-only"
    )
    assert "OPENAI_API_KEY" not in kw["env"] and kw["timeout"] == 120
    assert not Path(kw["cwd"]).exists()
    replay = CodexProposer(
        tmp_path,
        ExperimentConfig(),
        replay=True,
        runner=lambda *a, **k: pytest.fail("Replay called a model"),
    )
    assert replay.propose({"past": [1, 2, 3]}, **args) == (member, receipt)
    _, exhausted = p.propose({"past": [4]}, round_index=1, screening_cutoff=456)
    assert exhausted["status"] == "budget_exhausted" and len(calls) == 1
    with pytest.raises(DataError, match="No exact recorded"):
        replay.propose({"past": [999]}, **args)


def test_seeded_rounds_match_exactly_and_only_fresh_requests_count(tmp_path, monkeypatch):
    monkeypatch.setattr("trading_game.codex_proposer.shutil.which", lambda _: "/codex")
    seed = tmp_path / "pilot"
    calls = []
    config = ExperimentConfig(codex_max_calls=2)
    pilot = CodexProposer(seed, config, runner=fake_runner(calls))
    original = pilot.propose({"past": 1}, round_index=0, screening_cutoff=123)
    continuation = CodexProposer(tmp_path / "full", config, seed=seed, runner=fake_runner(calls))
    with pytest.raises(DataError, match="Seed round differs"):
        continuation.propose({"past": 2}, round_index=0, screening_cutoff=123)
    assert continuation.propose({"past": 1}, round_index=0, screening_cutoff=123) == original
    assert continuation.live_attempts == 0
    receipt = next(seed.glob("*.json"))
    assert (continuation.directory / receipt.name).read_bytes() == receipt.read_bytes()
    continuation.propose({"past": 2}, round_index=1, screening_cutoff=456)
    assert len(calls) == 2 and continuation.live_attempts == 1
    _, exhausted = continuation.propose({"past": 3}, round_index=2, screening_cutoff=789)
    assert exhausted["status"] == "budget_exhausted"


def test_timeout_and_tool_use_are_not_trading_candidates_or_auto_retried(tmp_path, monkeypatch):
    monkeypatch.setattr("trading_game.codex_proposer.shutil.which", lambda _: "/codex")
    calls = []
    tool = {"type": "item.completed", "item": {"type": "command_execution"}}
    p = CodexProposer(tmp_path, ExperimentConfig(), runner=fake_runner(calls, extra_event=tool))
    assert (
        p.propose({}, round_index=0, screening_cutoff=0)[1]["status"] == "unexpected_tools_or_error"
    )
    assert p.propose({}, round_index=0, screening_cutoff=0)[0] is None
    assert len(calls) == 1

    def timeout(*a, **k):
        raise subprocess.TimeoutExpired("codex", 120)

    p.runner = timeout
    assert p.propose({}, round_index=1, screening_cutoff=1)[1]["status"] == "timeout"


@pytest.mark.parametrize("feedback", ["basic", "cost_aware", "behavioral", "regime_examples"])
def test_prompt_excludes_later_admission_prices_and_payoffs(feedback):
    cost_aware = feedback != "basic"
    config = replace(configuration(), codex_feedback=feedback)
    c = Cohort(config, PaperConfig.read(ROOT / "configs/paper_account.toml"), policies())
    history = bars(config.retained_hours)
    changed = history[:-24] + [
        replace(b, open=b.open * 2, high=b.high * 2, low=b.low * 2, close=b.close * 2)
        for b in history[-24:]
    ]
    a = PastEvaluator(history, history[-1].available_at, config)
    b = PastEvaluator(changed, changed[-1].available_at, config)
    assert screening_context(a, c.registry, c.arms, cost_aware=cost_aware) == screening_context(
        b, c.registry, c.arms, cost_aware=cost_aware
    )
    context = json.dumps(screening_context(a, c.registry, c.arms, cost_aware=cost_aware))
    assert str(history[-1].timestamp) not in context
    assert "BTC" not in context


def test_regime_examples_use_same_rules_and_only_completed_older_blocks():
    config = replace(
        configuration(),
        codex_feedback="regime_examples",
        allocation_rules=("proportional", "uniform"),
    )
    block = config.evaluation_block_hours
    history = prices([100] * config.retained_hours)
    # Most recent older block first. Both exact boundaries count as sideways.
    closes = [104, 98, 95, 102, 105, 99, 104, 96]
    for age, close in enumerate(closes, start=1):
        last = len(history) - (3 + age - 1) * block - 1
        history[last] = replace(
            history[last], close=D(close), high=D(max(100, close)), low=D(min(100, close))
        )
    evaluator = PastEvaluator(history, history[-1].available_at, config)
    assert len(evaluator.windows) == 3
    assert [(label, age) for label, age, _, _ in evaluator.regime_examples] == [
        ("up", 1),
        ("sideways", 2),
        ("down", 3),
        ("sideways", 4),
        ("up", 5),
        ("down", 8),
    ]
    for _, age, _, index in evaluator.regime_examples:
        sample = evaluator.episode_windows[index]
        assert len(sample) == COMMON_WARMUP + block
        assert (
            sample[-1].available_at
            == evaluator.windows[0][COMMON_WARMUP].timestamp - (age - 1) * block * HOUR
        )
    cohort = Cohort(config, PaperConfig.read(ROOT / "configs/paper_account.toml"), policies())
    candidate = proposal_member(proposal())
    cohort.registry[candidate.id] = candidate
    ctx = screening_context(evaluator, cohort.registry, cohort.arms, cost_aware=True)
    archive = ctx["older_market_examples"]
    opponents = archive["opponent_ids"]
    for item in archive["examples"]:
        assert set(item["rule_net_payoffs"]) == {*opponents, candidate.id}
        for rule in config.allocation_rules:
            assert item["equal_mix_net_payoffs"][rule] == pytest.approx(
                np.mean([item["rule_net_payoffs"][i][rule] for i in opponents]), abs=1e-6
            )
    assert len(evaluator.table([candidate], cohort.account_config)[0]) == 3


def test_older_example_requires_continuous_warmup_and_does_not_delay_start():
    config = replace(configuration(), codex_feedback="regime_examples")
    history = bars(config.history_hours + config.evaluation_block_hours)

    def examples(candles):
        return PastEvaluator(candles, candles[-1].available_at, config).regime_examples

    assert len(examples(history)) == 1
    assert not examples(history[:3] + history[4:])
    assert not examples(history[-config.history_hours :])


def test_cost_feedback_rescreens_rejected_rules_without_reading_hidden_window():
    config = replace(configuration(), cost_aware_admission=True)
    c = Cohort(config, PaperConfig.read(ROOT / "configs/paper_account.toml"), policies())
    rejected = proposal_member(proposal())
    c.registry[rejected.id] = rejected  # archived, but never admitted to any account
    history = bars(config.history_hours)

    class ScreeningOnly(PastEvaluator):
        def pair(self, left, right, window, account):
            assert window in (0, 1), "Prompt evaluated the hidden admission window"
            return super().pair(left, right, window, account)

    context = screening_context(
        ScreeningOnly(history, history[-1].available_at, config),
        c.registry,
        c.arms,
        cost_aware=True,
    )
    feedback = context["recent_generated_rules_rescreened"][0]
    assert feedback["id"] == rejected.id
    assert len(feedback["windows"]) == 2
    for window in feedback["windows"]:
        assert window["cost_payoff"] >= 0 and window["turnover"] >= 0
        assert 0 <= window["long_intent_fraction"] <= 1
    assert context["required_admission_gain"] == pytest.approx(0.0082964)


def test_behavioral_feedback_counts_executable_hours_and_calibrates_return_bands():
    config = replace(configuration(), codex_feedback="behavioral")
    account = PaperConfig.read(ROOT / "configs/paper_account.toml")
    cohort = Cohort(config, account, policies())
    # A high entry threshold keeps this proposal in cash on the gently rising fixture.
    candidate = proposal_member(proposal("0.10"))
    cohort.registry[candidate.id] = candidate
    history = bars(config.history_hours)
    evaluator = PastEvaluator(history, history[-1].available_at, config)
    context = screening_context(evaluator, cohort.registry, cohort.arms, cost_aware=True)
    weeks = context["behavior_by_screening_week"]
    assert len(weeks) == 2
    for window, feedback in enumerate(weeks):
        length = config.evaluation_block_hours - account.execution_delay_hours
        assert feedback["eligible_hours"] == length
        bars_in_window = evaluator.windows[window]
        end = len(bars_in_window) - 1 - account.execution_delay_hours
        decisions = range(end - length, end)
        observed = sorted(
            float(bars_in_window[i].close / bars_in_window[i - 6].close - 1) for i in decisions
        )
        expected = np.quantile(observed, [0.1, 0.5, 0.9], method="lower")
        assert feedback["return_quantiles_p10_p50_p90"]["6"] == pytest.approx(
            expected, abs=0.000005
        )
        peers = cohort.arms[-1].members
        long_counts = {
            peer: sum(evaluator.signal(cohort.registry[peer], window)[i] > 0 for i in decisions)
            for peer in peers
        }
        (comparison,) = feedback["recent_rule_behavior"]
        assert comparison["rule"] == candidate.id
        assert comparison["different_long_cash_hours"] == min(long_counts.values())
        assert long_counts[comparison["closest_incumbent"]] == min(long_counts.values())


def test_cost_feedback_handles_a_window_shorter_than_first_eligible_fill():
    config = configuration()  # 24-hour evaluation blocks
    account = replace(
        PaperConfig.read(ROOT / "configs/paper_account.toml"), execution_delay_hours=24
    )
    c = Cohort(config, account, policies())
    history = bars(config.history_hours)
    context = screening_context(
        PastEvaluator(history, history[-1].available_at, config),
        c.registry,
        c.arms,
        cost_aware=True,
    )
    for strategy in context["active_best_and_worst"]:
        for window in strategy["windows"]:
            assert window["entries"] == window["exits"] == 0
            assert window["long_intent_fraction"] == window["turnover"] == 0


def test_error_bearing_completion_remains_rejected_but_retains_safe_usage(tmp_path, monkeypatch):
    monkeypatch.setattr("trading_game.codex_proposer.shutil.which", lambda _: "/codex")
    error = {"type": "error", "message": "private diagnostic text must not be retained"}
    proposer = CodexProposer(
        tmp_path, ExperimentConfig(), runner=fake_runner([], extra_event=error)
    )
    member, receipt = proposer.propose({}, round_index=0, screening_cutoff=1)
    assert member is None and receipt["status"] == "unexpected_tools_or_error"
    assert receipt["usage"][0]["input_tokens"] == 100
    assert receipt["event_summary"]["error_events"] == 1
    assert receipt["event_summary"]["completed_turns"] == 1
    assert "private diagnostic text" not in next(tmp_path.glob("*.json")).read_text()


def test_sol_cost_prompt_is_versioned_and_cannot_reuse_basic_receipt(tmp_path, monkeypatch):
    monkeypatch.setattr("trading_game.codex_proposer.shutil.which", lambda _: "/codex")
    calls = []
    config = ExperimentConfig(
        codex_model="gpt-6.2-sol", codex_reasoning="medium", codex_feedback="cost_aware"
    )
    proposer = CodexProposer(tmp_path, config, runner=fake_runner(calls))
    proposer.propose({}, round_index=0, screening_cutoff=1)
    command, kwargs = calls[0]
    assert command[command.index("--model") + 1] == "gpt-6.2-sol"
    assert 'model_reasoning_effort="medium"' in command
    assert "buy/hold spread" in kwargs["input"]
    receipt = json.loads(next(tmp_path.glob("*.json")).read_text())
    assert receipt["request"]["protocol"] == "codex-rule-proposal-v2"
    with pytest.raises(DataError, match="No exact recorded"):
        CodexProposer(tmp_path, replace(config, codex_feedback="basic"), replay=True).propose(
            {}, round_index=0, screening_cutoff=1
        )


def test_generation_continues_at_capacity_and_failure_keeps_existing_traders():
    class Proposer:
        def __init__(self):
            self.calls = 0

        def propose(self, context, **kwargs):
            self.calls += 1
            if self.calls == 3:
                return None, {"status": "timeout"}
            return proposal_member(proposal(str(self.calls / 100))), {
                "status": "proposed",
                "request_sha256": str(self.calls),
            }

    class Evaluator(fake_evaluator()):
        def __init__(self, history, cutoff, config):
            super().__init__(history, cutoff, config)
            self.windows = PastEvaluator(history, cutoff, config).windows

        def table(self, members, account):
            table, dd = super().table(members, account)
            for i, member in enumerate(members):
                if member.policy.family == "generated_rule":
                    table[:, i, :] = float(member.policy.entry[0][0].threshold) * 10
            return table, dd

    p = Proposer()
    config = replace(configuration(), mutation_mode="codex", max_population=3)
    c = Cohort(
        config, PaperConfig.read(ROOT / "configs/paper_account.toml"), policies(), proposer=p
    )
    original_members = c.arms[0].members.copy()
    history = bars(config.history_hours + 3 * 24)
    for index in range(3):
        current = history[index * 24 : index * 24 + config.history_hours]
        now = current[-1].available_at
        report = c.learn(current, now, evaluator_factory=Evaluator)
        if index < 2:
            assert report["arms"][-1]["mutation"]["accepted"]
            assert report["arms"][-1]["mutation"]["retired_id"] in original_members
        else:
            assert report["arms"][-1]["mutation"]["status"] == "timeout"
        assert all(a.members == original_members for a in c.arms[:-1])
        assert len(c.arms[-1].members) == 3
        assert sum(c.arms[-1].shares) == pytest.approx(1)
        c.observe(current, now)
        c.advance(now + HOUR, D(110))
        c.mark(now + HOUR, D(110))
    assert p.calls == 3
    assert c.arms[-1].account.cash != D(10000)
    restored = Cohort(config, c.account_config, policies(), proposer=p)
    restored.restore(json.loads(json.dumps(c.snapshot())))
    assert restored.snapshot() == c.snapshot()


def test_generated_policy_can_be_evaluated_under_both_allocation_rules():
    config = configuration()
    history = bars(config.history_hours)
    evaluator = PastEvaluator(history, history[-1].available_at, config)
    members = [Member(p) for p in policies()] + [proposal_member(proposal("0.0001"))]
    account = PaperConfig.read(ROOT / "configs/paper_account.toml")
    for rule in ("proportional", "uniform"):
        payoff, drawdown = evaluator.table(members, replace(account, allocation_rule=rule))
        assert payoff.shape == (3, 4, 4) and np.isfinite(payoff).all()
        assert np.isfinite(drawdown).all()


@pytest.mark.parametrize("feedback", ["basic", "cost_aware", "behavioral", "regime_examples"])
def test_forward_codex_generation_survives_restart_and_uses_receipt_time(
    tmp_path, monkeypatch, feedback
):
    from test_forward_experiment import at, quote

    from trading_game.forward_experiment import forward_step, initialize_forward

    settings = tmp_path / "experiment.toml"
    settings.write_text(
        'schema_version=1\nseeds=[17]\nallocation_rules=["proportional"]\n'
        'round_hours=24\nevaluation_block_hours=24\nmutation_mode="codex"\n'
        f'codex_feedback="{feedback}"\ncost_aware_admission=true\n'
    )
    config = ExperimentConfig.read(settings)
    history = bars(config.history_hours)
    now = history[-1].available_at + 120
    output = tmp_path / "forward"
    initialize_forward(
        output,
        ROOT / "configs/baseline_policies.toml",
        ROOT / "configs/paper_account.toml",
        settings,
        now=at(now),
    )
    monkeypatch.setattr(
        "trading_game.forward_experiment.observed_history", lambda *a: (history, [])
    )
    calls = []

    def generate(self, context, **kw):
        calls.append(kw)
        return proposal_member(proposal()), {"status": "proposed", "request_sha256": "fixture"}

    monkeypatch.setattr(CodexProposer, "propose", generate)
    clock = iter((at(now)(), at(now + 8)()))
    first = forward_step(
        output, tmp_path / "unused", fetch=lambda: quote(now + 8), now=lambda: next(clock)
    )
    assert first["round"]["computed_by"] == now + 8
    assert all(d["decision_at"] == now + 8 for d in first["decisions"])
    second = forward_step(
        output, tmp_path / "unused", fetch=lambda: quote(now + 360), now=at(now + 360)
    )
    assert second["round"] is None and len(calls) == 1
    assert calls[0]["screening_cutoff"] == history[-25].available_at


def test_corrupted_saved_response_cannot_be_replayed(tmp_path, monkeypatch):
    monkeypatch.setattr("trading_game.codex_proposer.shutil.which", lambda _: "/codex")
    p = CodexProposer(tmp_path, ExperimentConfig(), runner=fake_runner([]))
    p.propose({}, round_index=0, screening_cutoff=0)
    file = next(tmp_path.glob("*.json"))
    saved = json.loads(file.read_text())
    saved["response"]["request_fraction"] = "1"
    file.write_text(json.dumps(saved))
    with pytest.raises(DataError, match="fingerprint changed"):
        p.propose({}, round_index=0, screening_cutoff=0)


def test_api_login_is_rejected_before_exec_without_changing_authentication(tmp_path, monkeypatch):
    monkeypatch.setattr("trading_game.codex_proposer.shutil.which", lambda _: "/codex")
    calls = []

    def api_login(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, "Logged in using an API key", "")

    p = CodexProposer(tmp_path, ExperimentConfig(), runner=api_login)
    member, receipt = p.propose({}, round_index=0, screening_cutoff=0)
    assert member is None and receipt["status"] == "chatgpt_login_required"
    assert calls == [["/codex", "login", "status"]]


def test_negative_zero_threshold_does_not_create_a_new_rule():
    assert proposal_member(proposal("0")).id == proposal_member(proposal("-0.0")).id
