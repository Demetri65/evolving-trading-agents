"""Compare original and cost-filtered policies under matched four-condition settings.

This intentionally allows all four conditions to change. It rejects any change
other than the predeclared signal filter in the policy configurations.
"""

import argparse
import hashlib
import json
import tomllib
from pathlib import Path
from statistics import mean

from compare_ai_runs import METRICS, summarize
from diagnose_baseline import diagnose


def selection_games(run, condition="selection_only"):
    """Describe saved local games; no global equilibrium claim across changing weeks."""
    manifest = json.loads((run / "manifest.json").read_text())
    representative_seed = manifest["config"]["seeds"][0]
    groups = {rule: [] for rule in manifest["config"]["allocation_rules"]}
    for line in (run / "rounds.jsonl").open():
        update = json.loads(line)
        for arm in update["arms"]:
            for rule in groups:
                if arm["arm"] == f"{rule}/{representative_seed}/{condition}":
                    if "distribution_deviations" in arm:
                        groups[rule].append(arm)
    result = []
    for rule, games in groups.items():
        last = games[-1]
        result.append(
            {
                "rule": rule,
                "representative_seed": representative_seed,
                "evaluated_rounds": len(games),
                "all_incumbents_negative_rounds": sum(
                    max(g["distribution_deviations"]["strategy_payoffs_against_fixed_population"])
                    < 0
                    for g in games
                ),
                "mean_restricted_population_regret": mean(
                    g["distribution_deviations"]["population_regret"] for g in games
                ),
                "rounds_with_locally_stable_mixed_equilibrium": sum(
                    any(
                        e["mixed"]
                        and e["local_replicator_stability"]["classification"]
                        == "locally_asymptotically_stable"
                        for e in g["equilibria"]["equilibria"]
                    )
                    for g in games
                ),
                "last_population_shares": dict(
                    zip(last["members"], last["shares_after"], strict=True)
                ),
            }
        )
    return result


def compare_profiles(old_path, new_path):
    old, new = summarize(old_path), summarize(new_path)
    for key in (
        "account",
        "config",
        "source_sha256",
        "package_versions",
        "train_csv_sha256",
        "first_scored_decision",
        "final_timestamp",
        "scored_observations",
        "rounds",
        "benchmarks",
    ):
        if old[key] != new[key]:
            raise ValueError(f"Runs are not matched on {key}.")
    if old["config"]["mutation_mode"] != "parameters":
        raise ValueError("This comparison requires parameter mutation, with no AI calls.")
    for summary, path in ((old, old_path), (new, new_path)):
        for name, expected in summary["config_sha256"].items():
            if hashlib.sha256((path / name).read_bytes()).hexdigest() != expected:
                raise ValueError("A saved configuration was changed.")
    before = tomllib.loads((old_path / "policies.toml").read_text())
    after = tomllib.loads((new_path / "policies.toml").read_text())
    for family in ("trend_following", "mean_reversion", "breakout"):
        if before[family].get("filter_bps", 0) != 0 or after[family].pop("filter_bps") != 131:
            raise ValueError("Unexpected signal-filter comparison.")
        before[family].pop("filter_bps", None)
    if before != after:
        raise ValueError("A policy setting other than the fixed cost filter changed.")
    changes = []
    for row in new["groups"]:
        prior = next(
            r
            for r in old["groups"]
            if (r["rule"], r["condition"]) == (row["rule"], row["condition"])
        )
        changes.append(
            {
                "rule": row["rule"],
                "condition": row["condition"],
                "new_minus_old": {k: row[k] - prior[k] for k in METRICS},
                "paired_seed_return_change_pp": {
                    seed: 100 * (value - prior["seed_net_returns"][seed])
                    for seed, value in row["seed_net_returns"].items()
                },
            }
        )
    diagnoses = {}
    for label, path in (("old", old_path), ("new", new_path)):
        diagnosis = diagnose(path)
        diagnoses[label] = {k: v for k, v in diagnosis.items() if k != "closed_cycles"}
    return {
        "protocol": "matched-cost-filter-profile-v1",
        "only_policy_filter_changed": True,
        "old": old,
        "new": new,
        "changes": changes,
        "selection_only_diagnosis": diagnoses,
        "selection_games": {"old": selection_games(old_path), "new": selection_games(new_path)},
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("old", type=Path)
    parser.add_argument("new", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = compare_profiles(args.old, args.new)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result["changes"], indent=2))
