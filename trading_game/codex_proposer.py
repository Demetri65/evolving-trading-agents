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
from trading_game.evolution import Member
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


def screening_context(evaluator, registry, arms):
    """Never expose window 3 or its scores, dates, absolute prices or asset name."""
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
    def __init__(self, directory, config, *, replay=False, runner=subprocess.run):
        self.directory, self.config = Path(directory), config
        self.replay, self.runner = replay, runner
        if replay and not self.directory.is_dir():
            raise DataError("Proposal replay directory does not exist.")
        if not replay:
            self.directory.mkdir(parents=True, exist_ok=True)

    def propose(self, context, *, round_index, screening_cutoff):
        prompt = INSTRUCTIONS + "\nResearch context:\n" + json.dumps(context, sort_keys=True)
        request = {
            "protocol": PROTOCOL,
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
        if path.exists():
            receipt = json.loads(path.read_text())
            if receipt["request"] != request or receipt["request_sha256"] != fingerprint:
                raise DataError("Proposal receipt does not match its request.")
            response = receipt.get("response")
            if response is not None and digest(json.dumps(response, sort_keys=True).encode()) != (
                receipt.get("response_sha256")
            ):
                raise DataError("Proposal response fingerprint changed.")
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
            if forbidden or any(e.get("type") in ("error", "turn.failed") for e in events):
                receipt["status"] = "unexpected_tools_or_error"
                return
            receipt["usage"] = [e["usage"] for e in events if "usage" in e]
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
