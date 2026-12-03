"""Subscription-authenticated Codex rule proposals with retained, replayable receipts."""

import json
import os
import shutil
import subprocess
import tempfile
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from trading_game.data_plan import DataError
from trading_game.evolution import COMMON_WARMUP, Member, transition_cost_reserve
from trading_game.market_data import digest, save_json
from trading_game.rule_policy import RulePolicy, proposal_schema

PROTOCOL = "codex-rule-proposal-v1"
SYSTEM = (
    "You propose bounded trading-rule JSON for a paper research simulation. "
    "Use only the supplied past-data context. Never call tools or act on the "
    "computer. Follow the supplied rule language and output schema exactly."
)
INSTRUCTIONS = """You are designing a new long-only spot trading rule for a research simulation.
Return only the JSON object required by the schema. Do not use tools, files, network,
external market knowledge, dates or asset-specific events. The supplied anonymized
past summaries and screening results are your only market evidence. No future prices
or final admission period are supplied. Invent a different combination of rules, not
just a renamed prior rule. New logic must fit this fixed language:
entry and exit are arrays of 1-3 OR groups, each {all: [1-3 predicates]}.
Every predicate has feature, window, slow_window, operator (gt/lt), threshold (decimal string).
window and slow_window are whole hours 2..336. Only sma_ratio uses slow_window > window;
all other features MUST set slow_window = window. Threshold range is [-10,10].
Features at the latest CLOSED hourly bar, with n=window:
return = close / close_n_hours_ago - 1;
sma_ratio = mean(last n closes) / mean(last slow_window closes) - 1;
zscore = (current close - mean(previous n closes)) / population std(previous n closes),
  with zero variance returning 0;
range_position = (current close - min(previous n lows)) / (max(previous n highs)-min),
  with zero range returning 0.5; breakout can exceed 1 or be below 0;
volatility = population std of last n hourly simple returns (NOT annualized);
volume_ratio = current volume / mean(previous n volumes), zero denominator returns 0.
Exit takes precedence. Entry requests exposure; otherwise keep the previous request.
request_fraction is 0.5, 0.75 or 1 of a capped seat request, NOT leverage.
The account pays fees and slippage on every buy and sell and competes for shared
capital. Reduce unproductive switching with distinct entry/exit thresholds. Name and
rationale must be short, plain English; describe a testable hypothesis, not profit claims.
Use screening feedback to improve prior ideas or explore a different combination.
"""

COST_INSTRUCTIONS = """
Cost-aware research protocol v2:
Study the two screening windows separately, including weak and recent proposals.
Net payoff already subtracts actual trading costs. The separate cost and turnover
fields explain failures; do not subtract them a second time. Entries/exits count
intent changes, not tiny dollar rebalances. No entries means no evidence of a
profitable trading rule, even if sitting in cash beat a losing strategy.
At these costs a buy and sell need about 2*(fee_bps+slippage_bps)/10000 in price
movement just to break even. A new owner also incurs an outgoing liquidation.
Look for persistent signals whose plausible holding horizon can absorb that cost.
Use distinct entry and exit conditions (a buy/hold spread), not a hair-trigger
reversal of the same threshold. Longer lookbacks or confirmation may help, but
do not assume that longer is always better or that past momentum must continue.
Choose one simple, testable change in logic supported by the supplied feedback.
Avoid adding many gates that never fire. Rationale: briefly identify the observed
failure, the proposed change, and how it could still fail. Do not promise profit.
The gate also requires improvement in BOTH screening windows and, when enabled,
an advantage exceeding the supplied transition-cost hurdle on their mean and on
the later admission window. You cannot see that later window. All thresholds are
decimal fractions in the feature's units, not percentages. Respect every bound.
"""


def proposal_member(response):
    if not isinstance(response, dict) or set(response) != {
        "name",
        "rationale",
        "entry",
        "exit",
        "request_fraction",
    }:
        raise DataError("Proposal must contain only the six declared fields.")
    for key, maximum in (("name", 100), ("rationale", 1200)):
        if not isinstance(response[key], str) or not 1 <= len(response[key]) <= maximum:
            raise DataError(f"Invalid proposal {key}.")
    if response["request_fraction"] not in ("0.5", "0.75", "1"):
        raise DataError("Invalid proposal exposure fraction.")
    return Member(
        RulePolicy.restore({k: response[k] for k in ("entry", "exit")}),
        Decimal(response["request_fraction"]),
    )


def screening_context(evaluator, registry, arms, *, cost_aware=False):
    """Never expose window 3 or its scores, dates, absolute prices or asset name."""
    if cost_aware:
        context = cost_screening_context(evaluator, registry, arms)
        if evaluator.config.codex_feedback in ("behavioral", "regime_examples"):
            context.update(behavioral_feedback(evaluator, registry, arms, context))
        if evaluator.config.codex_feedback == "regime_examples":
            context["older_market_examples"] = regime_feedback(evaluator, registry, arms, context)
        return context
    bars = evaluator.windows[1]
    # At most 28 normalized daily blocks including warmup; no raw price identity.
    daily = []
    for index in range(0, len(bars), 24):
        block = bars[index : index + 24]
        daily.append(
            {
                "hours": len(block),
                "return": round(float(block[-1].close / block[0].open - 1), 6),
                "range": round(
                    float(max(c.high for c in block) / min(c.low for c in block) - 1), 6
                ),
            }
        )
    scored = {}
    for arm in arms:
        if arm.condition != "selection_mutation":
            continue
        table, _ = evaluator.table([registry[i] for i in arm.members], arm.account.config)
        values = table[:2].mean(axis=0) @ arm.shares
        for member_id, value in zip(arm.members, values, strict=True):
            scored.setdefault(member_id, []).append(float(value))
    scores = {i: sum(v) / len(v) for i, v in scored.items()}
    # Bound prompt size: six active rules, ranked on screening results only.
    selected = sorted(scores, key=lambda i: (-scores[i], i))[:6]
    return {
        "daily_past_summaries": daily[-28:],
        "screened_strategies": [
            {"spec": registry[i].spec(), "screening_net_payoff": round(scores[i], 6)}
            for i in selected
        ],
        "recent_generated_rules": [
            m.spec() for m in registry.values() if isinstance(m.policy, RulePolicy)
        ][-3:],
        "fees_bps_per_fill": str(arms[0].account.config.fee_bps),
        "slippage_bps_per_fill": str(arms[0].account.config.slippage_bps),
        "meaning": "Payoffs are net seat PnL divided by fixed initial seat funding.",
    }


def cost_screening_context(evaluator, registry, arms):
    """Score strengths and failures on windows 0 and 1 only, including rejected ideas.

    Re-evaluate recent definitions on the two current screening windows instead of
    mixing in prior admission labels from different windows and opponent mixtures.
    Valid round spacing already prevents successive admission windows overlapping.
    """
    mutation_arms = [a for a in arms if a.condition == "selection_mutation"]
    active = sorted({i for a in mutation_arms for i in a.members})
    recent = [m.id for m in registry.values() if isinstance(m.policy, RulePolicy)][-3:]
    feedback = {}
    for member_id in dict.fromkeys(active + recent):
        member = registry[member_id]
        windows = []
        for window in (0, 1):
            totals = dict.fromkeys(("net_payoff", "cost_payoff", "turnover"), 0.0)
            for arm in mutation_arms:
                denominator = float(arm.account.config.initial_cash_usd / 2)
                for other_id, weight in zip(arm.members, arm.shares, strict=True):
                    other = registry[other_id]
                    for seat, left, right in ((0, member, other), (1, other, member)):
                        result = evaluator.pair(left, right, window, arm.account.config)
                        scale = float(weight) / (2 * len(mutation_arms))
                        totals["net_payoff"] += scale * float(result["payoffs"][seat])
                        totals["cost_payoff"] += (
                            scale
                            * (
                                float(result["seat_fees_usd"][seat])
                                + float(result["seat_slippage_usd"][seat])
                            )
                            / denominator
                        )
                        totals["turnover"] += scale * float(result["seat_turnover"][seat])
            # Match the delayed fills scored inside this episode, excluding the
            # last decisions which cannot execute before its end.
            delay = mutation_arms[0].account.config.execution_delay_hours
            signals = evaluator.signal(member, window)[COMMON_WARMUP - 1 : -1 - delay]
            previous, entries, exits = 0, 0, 0
            for target in signals:
                entries += int(target > 0 and previous == 0)
                exits += int(target == 0 and previous > 0)
                previous = target
            windows.append(
                {
                    **{k: round(v, 6) for k, v in totals.items()},
                    "entries": entries,
                    "exits": exits,
                    "long_intent_fraction": (
                        round(sum(t > 0 for t in signals) / len(signals), 6) if signals else 0.0
                    ),
                }
            )
        feedback[member_id] = {"id": member_id, "spec": member.spec(), "windows": windows}
    ranking = sorted(
        active,
        key=lambda i: (-sum(w["net_payoff"] for w in feedback[i]["windows"]), i),
    )
    selected = list(dict.fromkeys(ranking[:3] + ranking[-3:]))
    bars, daily = evaluator.windows[1], []
    for start in range(0, len(bars), 24):
        block = bars[start : start + 24]
        daily.append(
            {
                "hours": len(block),
                "return": round(float(block[-1].close / block[0].open - 1), 6),
                "range": round(
                    float(max(c.high for c in block) / min(c.low for c in block) - 1), 6
                ),
            }
        )
    account = mutation_arms[0].account.config
    reserve = transition_cost_reserve(account) if evaluator.config.cost_aware_admission else 0
    return {
        "daily_past_summaries": daily[-28:],
        "active_best_and_worst": [feedback[i] for i in selected],
        "recent_generated_rules_rescreened": [feedback[i] for i in recent],
        "fees_bps_per_fill": str(account.fee_bps),
        "slippage_bps_per_fill": str(account.slippage_bps),
        "transition_cost_reserve": reserve,
        "required_admission_gain": evaluator.config.minimum_admission_gain + reserve,
        "screening_consistency_required": evaluator.config.cost_aware_admission,
        "meaning": (
            "Two screening windows, oldest first. Net and cost payoffs use initial seat "
            "funding; turnover is both buy and sell notional divided by that funding. "
            "Averages use each mutation account's incumbent opponent shares and both "
            "seat orders. Initial warmup is excluded from activity. Recent ideas are "
            "retested here, not labeled by hidden admission outcomes."
        ),
    }


BEHAVIOR_INSTRUCTIONS = """
Use the two screening weeks to propose one simple, testable rule. For each recent
rule, inspect how often its BTC/cash intent actually differed from the closest
incumbent. A different formula can make the same decisions. Look at the recent
return distributions in both weeks to check that an entry is plausible; marginal
quantiles do not establish that two conditions occur together or predict profit.
If recent ideas seldom enter or copy an incumbent, change the economic hypothesis
or simplify a trigger. If they trade frequently and lose to costs, change the
holding/exit logic. Explain which observation motivated the change and the
opponent or market behavior where it may fail. Do not optimize for novelty alone.
"""


def behavioral_feedback(evaluator, registry, arms, context):
    """Calibrate triggers and compare long/cash decisions on executable screening hours."""
    active = sorted(
        {i for arm in arms if arm.condition == "selection_mutation" for i in arm.members}
    )
    recent = context["recent_generated_rules_rescreened"]
    delay = arms[0].account.config.execution_delay_hours
    feedback = []
    for window in (0, 1):
        bars = evaluator.windows[window]
        indices = range(COMMON_WARMUP - 1, len(bars) - 1 - delay)
        quantiles = {}
        for hours in (6, 24, 72, 168):
            values = sorted(float(bars[i].close / bars[i - hours].close - 1) for i in indices)
            quantiles[str(hours)] = (
                [
                    round(values[(len(values) - 1) * percentile // 100], 5)
                    for percentile in (10, 50, 90)
                ]
                if values
                else []
            )

        identities = set(active) | {rule["id"] for rule in recent}
        traces = {}
        for identity in identities:
            signal = evaluator.signal(registry[identity], window)
            traces[identity] = tuple(signal[i] > 0 for i in indices)
        incumbents = {identity: traces[identity] for identity in active}
        comparisons = []
        for rule in recent:
            identity = rule["id"]
            series = traces[identity]
            alternatives = [
                (sum(a != b for a, b in zip(series, other, strict=True)), peer)
                for peer, other in incumbents.items()
                if peer != identity
            ]
            if alternatives and series:
                count, peer = min(alternatives)
                comparisons.append(
                    {
                        "rule": identity,
                        "closest_incumbent": peer,
                        "different_long_cash_hours": count,
                    }
                )
        feedback.append(
            {
                "eligible_hours": len(indices),
                "return_quantiles_p10_p50_p90": quantiles,
                "recent_rule_behavior": comparisons,
            }
        )
    return {"behavior_by_screening_week": feedback}


REGIME_INSTRUCTIONS = """
Compare the SAME rule across completed older up, down and sideways market periods.
Labels describe what already happened and are unavailable when trading. Use only
observable rule features. Each example tests the same starting opponents at equal
weights, both seat positions and each capital allocation rule. Net payoff is after
costs as a fraction of initial seat funding. Compare a rule with the baseline mix
in the same example. A zero payoff can mean staying in cash. Missing categories
mean insufficient history. Cite a tradeoff in the older examples when available
and propose one change that could survive a different market direction.
"""


def regime_feedback(evaluator, registry, arms, context):
    fixed = [arm for arm in arms if arm.condition == "fixed_mixture"]
    opponents = fixed[0].members
    accounts = {arm.rule: arm.account.config for arm in fixed}
    recent = [r["id"] for r in context["recent_generated_rules_rescreened"][-1:]]
    examples = []
    for direction, age, move, window in evaluator.regime_examples:
        payoffs = {}
        for identity in dict.fromkeys([*opponents, *recent]):
            member = registry[identity]
            by_allocation = {}
            for rule, account in accounts.items():
                values = []
                for other_id in opponents:
                    other = registry[other_id]
                    values.append(
                        float(evaluator.pair(member, other, window, account)["payoffs"][0])
                    )
                    values.append(
                        float(evaluator.pair(other, member, window, account)["payoffs"][1])
                    )
                by_allocation[rule] = round(sum(values) / len(values), 6)
            payoffs[identity] = by_allocation
        examples.append(
            {
                "direction": direction,
                "blocks_before_screen": age,
                "market_return": round(float(move), 6),
                "rule_net_payoffs": payoffs,
                "equal_mix_net_payoffs": {
                    rule: round(sum(payoffs[i][rule] for i in opponents) / len(opponents), 6)
                    for rule in accounts
                },
            }
        )
    return {
        "block_hours": evaluator.config.evaluation_block_hours,
        "sideways_band": 0.02,
        "opponent_ids": opponents,
        "examples": examples,
    }


def codex_command(executable, config, schema, output, instructions):
    command = [
        executable,
        "exec",
        "--ignore-user-config",
        "--ephemeral",
        "--skip-git-repo-check",
        "--sandbox",
        "read-only",
        "--model",
        config.codex_model,
        "--output-schema",
        str(schema),
        "--output-last-message",
        str(output),
        "--json",
        "--color",
        "never",
    ]
    overrides = {
        "forced_login_method": "chatgpt",
        "model_instructions_file": str(instructions),
        "model_reasoning_effort": config.codex_reasoning,
        "web_search": "disabled",
        "project_doc_max_bytes": 0,
        "skills.include_instructions": False,
        "features.shell_tool": False,
        "features.apps": False,
        "features.remote_plugin": False,
        "features.plugins": False,
        "features.hooks": False,
        "features.memories": False,
        "features.multi_agent": False,
        "features.view_image": False,
        "features.shell_snapshot": False,
    }
    for key, value in overrides.items():
        command += ["-c", f"{key}={json.dumps(value)}"]
    return command + ["-"]


class CodexProposer:
    def __init__(self, directory, config, *, replay=False, seed=None, runner=subprocess.run):
        self.directory, self.config = Path(directory), config
        self.replay, self.runner = replay, runner
        self.live_attempts = 0
        self.seed = Path(seed) if seed is not None else None
        if self.seed is not None and not self.seed.is_dir():
            raise DataError("Seed proposal directory does not exist.")
        if replay and not self.directory.is_dir():
            raise DataError("Proposal replay directory does not exist.")
        if not replay:
            self.directory.mkdir(parents=True, exist_ok=True)

    def propose(self, context, *, round_index, screening_cutoff):
        cost_aware = self.config.codex_feedback in ("behavioral", "cost_aware", "regime_examples")
        instructions = INSTRUCTIONS + (COST_INSTRUCTIONS if cost_aware else "")
        if self.config.codex_feedback in ("behavioral", "regime_examples"):
            instructions += BEHAVIOR_INSTRUCTIONS
        if self.config.codex_feedback == "regime_examples":
            instructions += REGIME_INSTRUCTIONS
        prompt = instructions + "\nResearch context:\n" + json.dumps(context, sort_keys=True)
        request = {
            "protocol": {
                "regime_examples": "codex-regime-examples-v4",
                "behavioral": "codex-behavioral-v3",
                "cost_aware": "codex-rule-proposal-v2",
                "basic": PROTOCOL,
            }[self.config.codex_feedback],
            "round": round_index,
            "screening_cutoff": screening_cutoff,
            "model": self.config.codex_model,
            "reasoning": self.config.codex_reasoning,
            "speed": "standard_default",
            "prompt": prompt,
            "system": SYSTEM,
            "schema": proposal_schema(),
        }
        fingerprint = digest(json.dumps(request, sort_keys=True).encode())
        path = self.directory / f"{round_index:04d}-{fingerprint[:16]}.json"
        source = path
        if self.seed is not None and not path.exists():
            saved = list(self.seed.glob(f"{round_index:04d}-*.json"))
            if saved and (len(saved) != 1 or saved[0].name != path.name):
                raise DataError("Seed round differs from the current proposal request.")
            if saved:
                source = saved[0]
        if source.exists():
            receipt = json.loads(source.read_text())
            if receipt["request"] != request or receipt["request_sha256"] != fingerprint:
                raise DataError("Proposal receipt does not match its request.")
            response = receipt.get("response")
            if response is not None and digest(json.dumps(response, sort_keys=True).encode()) != (
                receipt.get("response_sha256")
            ):
                raise DataError("Proposal response fingerprint changed.")
            if source != path:
                shutil.copyfile(source, path)
            return self._result(receipt)
        if self.replay:
            raise DataError("No exact recorded proposal for this replay; live calls are disabled.")
        receipt = {
            "request": request,
            "request_sha256": fingerprint,
            "status": "started",
            "call_attempted": False,
            "recorded_at": datetime.now(UTC).isoformat(),
        }
        # Receipts are written before invocation. Interrupted attempts consume budget
        # and are not automatically retried after restart.
        attempts = sum(
            json.loads(p.read_text()).get("call_attempted", False)
            for p in self.directory.glob("*.json")
        )
        executable = shutil.which("codex")
        if attempts >= self.config.codex_max_calls:
            receipt["status"] = "budget_exhausted"
        elif executable is None:
            receipt["status"] = "codex_unavailable"
        else:
            self.live_attempts += 1
            receipt["call_attempted"] = True
            save_json(path, receipt)
            try:
                self._invoke(executable, prompt, receipt)
            except subprocess.TimeoutExpired:
                receipt["status"] = "timeout"
            except (OSError, ValueError, TypeError) as error:
                receipt["status"] = "invalid_or_failed"
                receipt["error_type"] = type(error).__name__
        receipt["finished_at"] = datetime.now(UTC).isoformat()
        save_json(path, receipt)
        return self._result(receipt)

    def _invoke(self, executable, prompt, receipt):
        # Codex owns its login. Do not read/copy tokens or silently switch to API billing.
        environment = {
            k: v
            for k, v in os.environ.items()
            if k not in {"OPENAI_API_KEY", "CODEX_API_KEY", "OPENAI_BASE_URL", "CODEX_ACCESS_TOKEN"}
        }
        with tempfile.TemporaryDirectory(prefix="trading-rule-") as temporary:
            directory = Path(temporary)
            auth = self.runner(
                [executable, "login", "status"],
                text=True,
                capture_output=True,
                cwd=directory,
                env=environment,
                timeout=10,
                check=False,
            )
            if (
                auth.returncode
                or "logged in using chatgpt" not in (auth.stdout + auth.stderr).lower()
            ):
                # Reject before enforcing a different login method: do not clear a
                # teammate's existing API-key session or accidentally bill that key.
                receipt["status"] = "chatgpt_login_required"
                return
            schema, output = directory / "schema.json", directory / "response.json"
            instructions = directory / "instructions.txt"
            instructions.write_text(SYSTEM)
            save_json(schema, proposal_schema())
            command = codex_command(executable, self.config, schema, output, instructions)
            result = self.runner(
                command,
                input=prompt,
                text=True,
                capture_output=True,
                cwd=directory,
                env=environment,
                timeout=self.config.codex_timeout_seconds,
                check=False,
            )
            receipt["returncode"] = result.returncode
            if result.returncode:
                receipt["status"] = "codex_failed"
                return
            # Any unexpected tool use invalidates the candidate even if JSON is valid.
            events = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
            forbidden = [
                e
                for e in events
                if e.get("item", {}).get("type")
                not in (None, "agent_message", "reasoning", "plan_update")
            ]
            # Keep available usage and safe event counts even when a response is
            # rejected after provider errors. Never retain raw error messages.
            receipt["usage"] = [e["usage"] for e in events if "usage" in e]
            receipt["event_summary"] = {
                "error_events": sum(e.get("type") == "error" for e in events),
                "failed_turns": sum(e.get("type") == "turn.failed" for e in events),
                "completed_turns": sum(e.get("type") == "turn.completed" for e in events),
                "unexpected_items": len(forbidden),
            }
            if forbidden or any(e.get("type") in ("error", "turn.failed") for e in events):
                receipt["status"] = "unexpected_tools_or_error"
                return
            if not output.exists() or output.stat().st_size > 20_000:
                raise DataError("Missing or oversized structured response.")
            response = json.loads(output.read_text())
            receipt["response"] = response
            receipt["response_sha256"] = digest(json.dumps(response, sort_keys=True).encode())
            member = proposal_member(response)
            receipt.update(status="proposed", member_id=member.id)

    @staticmethod
    def _result(receipt):
        member = proposal_member(receipt["response"]) if receipt["status"] == "proposed" else None
        return member, {k: v for k, v in receipt.items() if k not in ("request", "response")}
