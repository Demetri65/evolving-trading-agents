"""Count distinct proposed rules, screening activity and overlapping failure reasons."""

import argparse
import hashlib
import json
from bisect import bisect_right
from collections import Counter
from pathlib import Path

from trading_game.evolution import COMMON_WARMUP, ExperimentConfig, Member, PastEvaluator
from trading_game.market_data import load_segments


def trace(evaluator, policy, window, delay):
    signals = evaluator.signal(policy, window)[COMMON_WARMUP - 1 : -1 - delay]
    return tuple(x > 0 for x in signals)


def diagnose(run, dataset):
    manifest = json.loads((run / "manifest.json").read_text())
    if manifest["status"] != "complete":
        raise ValueError("Expected a complete experiment")
    config = ExperimentConfig.read(run / "experiment.toml")
    delay = manifest["account"]["execution_delay_hours"]
    train_hash = hashlib.sha256((dataset / "splits/train.csv").read_bytes()).hexdigest()
    if train_hash != manifest["train_csv_sha256"]:
        raise ValueError("Training prices differ from the recorded run")
    bars = [bar for segment in load_segments(dataset, "train") for bar in segment]
    times = [bar.available_at for bar in bars]
    results = {}
    stages = (
        "screening_consistent",
        "screening_covers_transition",
        "admission_parent_covers_transition",
    )
    survivors = dict.fromkeys(stages, 0)
    for line in (run / "rounds.jsonl").open():
        row = json.loads(line)
        arms = [
            arm for arm in row["arms"] if (arm.get("mutation") or {}).get("status") == "evaluated"
        ]
        if not arms:
            continue
        cutoff = row["information_cutoff"]
        end = bisect_right(times, cutoff)
        evaluator = PastEvaluator(bars[end - config.history_hours : end], cutoff, config)
        mutation = arms[0]["mutation"]
        member = Member.restore(mutation["child_spec"])
        if member.id in results:
            raise ValueError("Repeated candidate requires grouping across weeks")
        parents = {arm["mutation"]["parent_id"] for arm in arms}

        traces = [trace(evaluator, member, w, delay) for w in (0, 1)]
        same_parent = False
        for parent in parents:
            incumbent = Member.restore(manifest["strategy_registry"][parent])
            if [trace(evaluator, incumbent, w, delay) for w in (0, 1)] == traces:
                same_parent = True
                break
        remaining = arms
        for stage in stages:
            remaining = [arm for arm in remaining if arm["mutation"]["checks"][stage]]
            survivors[stage] += int(bool(remaining))
        results[member.id] = {
            "round": row["round"],
            "long_hours": [sum(t) for t in traces],
            "matches_a_parent_both_weeks": same_parent,
            "accepted": any(a["mutation"]["accepted"] for a in arms),
            "failed_every_account": [
                k for k in mutation["checks"] if all(not a["mutation"]["checks"][k] for a in arms)
            ],
        }
    reasons = Counter(k for r in results.values() for k in r["failed_every_account"])
    return {
        "rules": len(results),
        "admitted": sum(r["accepted"] for r in results.values()),
        "inactive_one_or_both": sum(min(r["long_hours"]) == 0 for r in results.values()),
        "inactive_both": sum(max(r["long_hours"]) == 0 for r in results.values()),
        "matches_parent_both_weeks": sum(
            r["matches_a_parent_both_weeks"] for r in results.values()
        ),
        "still_eligible_after_each_stage": survivors,
        "failed_every_account": dict(reasons),
        "candidates": results,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--dataset", type=Path, default=Path("data/btc-usd-hourly-v2"))
    args = parser.parse_args()
    result = diagnose(args.run, args.dataset)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print({k: v for k, v in result.items() if k != "candidates"})
