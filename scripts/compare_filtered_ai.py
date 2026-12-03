"""Audit matching and summarize Sol with cost-filtered initial strategies.

Reads completed saved experiments only. Comparisons describe complete mutation
procedures, not an isolated causal effect of AI generation.
"""

import argparse
import hashlib
import json
from collections import Counter
from datetime import datetime
from pathlib import Path

from compare_ai_runs import compare, summarize
from compare_policy_runs import selection_games


def matched(left, right, keys):
    for key in keys:
        if left[key] != right[key]:
            raise ValueError(f"Unmatched comparison: {key}.")


def generation_details(run, summary):
    outcomes, usage, events = Counter(), Counter(), Counter()
    proposals = {}
    durations = []
    for name, fingerprint in summary["generation"]["receipt_sha256"].items():
        path = run / "proposals" / name
        if hashlib.sha256(path.read_bytes()).hexdigest() != fingerprint:
            raise ValueError("Generation receipt changed.")
        receipt = json.loads(path.read_text())
        if receipt["request"]["model"] != "gpt-6.2-sol":
            raise ValueError("A different model was requested.")
        outcomes[receipt["status"]] += 1
        for turn in receipt.get("usage", []):
            usage.update(turn)
        events.update(receipt.get("event_summary", {}))
        if receipt.get("finished_at"):
            durations.append(
                (
                    datetime.fromisoformat(receipt["finished_at"])
                    - datetime.fromisoformat(receipt["recorded_at"])
                ).total_seconds()
            )
        if receipt["status"] == "proposed":
            proposals[receipt["member_id"]] = {
                "name": receipt["response"]["name"],
                "rationale": receipt["response"]["rationale"],
            }
    manifest = json.loads((run / "manifest.json").read_text())
    admitted = []
    for identity in summary["unique_admitted"]:
        admitted.append(
            {
                "id": identity,
                **proposals[identity],
                "specification": manifest["strategy_registry"][identity],
                "had_fills": identity in summary["unique_traded"],
                "activity": summary["generated_activity"].get(identity, {}),
                "attributed_net_pnl_by_account": {
                    a["arm"]: a["strategy_pnl_usd"].get(identity, "0")
                    for a in manifest["summary"]["accounts"]
                    if a["condition"] == "selection_mutation"
                },
            }
        )
    return {
        "outcomes": dict(outcomes),
        "recorded_usage": dict(usage),
        "event_counts": dict(events),
        "recorded_invocation_seconds": sum(durations),
        "admitted_rules": admitted,
        "usage_limit": "Recorded usage is not necessarily complete for failed invocations.",
    }


def compare_runs(baseline, parameter, ai, earlier_ai):
    paths = {
        "baseline": baseline,
        "parameter_same_gate": parameter,
        "ai": ai,
        "earlier_ai": earlier_ai,
    }
    summaries = {name: summarize(path) for name, path in paths.items()}
    common = (
        "account",
        "train_csv_sha256",
        "first_scored_decision",
        "final_timestamp",
        "scored_observations",
        "rounds",
        "package_versions",
        "benchmarks",
    )
    for name, summary in summaries.items():
        matched(summary, summaries["ai"], common)
        if name != "earlier_ai":
            matched(summary, summaries["ai"], ("source_sha256",))
            if (
                summary["config_sha256"]["policies.toml"]
                != summaries["ai"]["config_sha256"]["policies.toml"]
            ):
                raise ValueError("Filtered starting policies differ.")
        for filename, fingerprint in summary["config_sha256"].items():
            if hashlib.sha256((paths[name] / filename).read_bytes()).hexdigest() != fingerprint:
                raise ValueError("Saved configuration changed.")
    if summaries["ai"]["config"]["mutation_mode"] != "codex":
        raise ValueError("Expected an AI mutation run.")
    config = summaries["ai"]["config"].copy()
    config["mutation_mode"] = "parameters"
    if config != summaries["parameter_same_gate"]["config"]:
        raise ValueError("Parameter control does not use the same settings and admission gate.")
    matched(summaries["earlier_ai"], summaries["ai"], ("config",))
    comparisons = {}
    for name in ("baseline", "parameter_same_gate"):
        comparisons[name] = compare(summaries[name], summaries["ai"])["changes"]
    return {
        "protocol": "cost-filtered-sol-comparison-v1",
        "controls_match_exactly": True,
        "same_gate_configuration_verified": True,
        "runs": summaries,
        "ai_comparisons": comparisons,
        "generation_details": generation_details(ai, summaries["ai"]),
        "local_game_diagnostics": {
            condition: selection_games(ai, condition)
            for condition in ("selection_only", "selection_mutation")
        },
        "limits": [
            "Training only; one historical market path, not independent market samples.",
            "The mutation modes retain different parent-selection and capacity behavior.",
            "Earlier AI used unfiltered seeds and a different adaptive proposal sequence.",
            "No real orders or primary forward evaluation; model usage costs excluded from PnL.",
        ],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("baseline", "parameter", "ai", "earlier_ai"):
        parser.add_argument(argument, type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = compare_runs(args.baseline, args.parameter, args.ai, args.earlier_ai)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result["ai_comparisons"], indent=2))
