"""Summarize completed AI runs and verify unchanged control trading paths.

Reads saved artifacts only; does not import the trading engine or call a model.
Cost attribution describes realized trades, not a cost-free counterfactual.
"""

import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path
from statistics import mean

D = Decimal
METRICS = (
    "net_return",
    "equity_usd",
    "fees_usd",
    "slippage_usd",
    "max_drawdown",
    "turnover_both_sides",
)


def summarize(run):
    manifest = json.loads((run / "manifest.json").read_text())
    if manifest["status"] != "complete":
        raise ValueError("Only completed runs can be compared.")
    for name, expected in manifest["output_sha256"].items():
        hasher = hashlib.sha256()
        with (run / name).open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                hasher.update(block)
        if hasher.hexdigest() != expected:
            raise ValueError(f"Changed output: {run / name}")
    accounts = {a["arm"]: a for a in manifest["summary"]["accounts"]}
    costs = {i: defaultdict(D) for i in accounts}
    control_events = {i: hashlib.sha256() for i in accounts if not i.endswith("selection_mutation")}
    control_equity = {i: hashlib.sha256() for i in control_events}
    traded, generated_fills, switches = set(), 0, Counter()
    generated_activity = defaultdict(Counter)
    with (run / "events.jsonl").open() as stream:
        for line in stream:
            event = json.loads(line)
            for execution in (event["executions"] or {}).get("executions", []):
                arm = execution["arm"]
                if arm in control_events:
                    control_events[arm].update(json.dumps(execution, sort_keys=True).encode())
                switches[arm] += len(execution["transitioned_seats"])
                for owner in execution["owners"].values():
                    if owner.startswith("generated_rule-"):
                        generated_activity[owner]["active_seat_observations"] += 1
                for fill in execution["fills"]:
                    category = (
                        "switch"
                        if fill["seat"] in execution["transitioned_seats"]
                        else "same_policy"
                    )
                    costs[arm][category] += D(fill["fee_usd"]) + D(fill["slippage_usd"])
                    if fill["strategy_id"].startswith("generated_rule-"):
                        traded.add(fill["strategy_id"])
                        generated_fills += 1
            for decision in event["decisions"]:
                for seat, owner in decision["owners"].items():
                    if owner.startswith("generated_rule-"):
                        generated_activity[owner]["seat_decisions"] += 1
                        generated_activity[owner]["positive_request_decisions"] += int(
                            D(decision["requests"][seat]) > 0
                        )
                if decision["arm"] in control_events:
                    control_events[decision["arm"]].update(
                        json.dumps(decision, sort_keys=True).encode()
                    )
    with (run / "equity.csv").open() as stream:
        for row in csv.DictReader(stream):
            if row["arm"] in control_equity:
                control_equity[row["arm"]].update(json.dumps(row, sort_keys=True).encode())
    grouped = defaultdict(list)
    for arm, account in accounts.items():
        if abs(sum(costs[arm].values()) - D(account["fees_usd"]) - D(account["slippage_usd"])) > D(
            "1e-15"
        ):
            raise ValueError("Cost attribution does not reconcile.")
        grouped[(account["rule"], account["condition"])].append(account)
    groups = []
    for (rule, condition), rows in grouped.items():
        groups.append(
            {
                "rule": rule,
                "condition": condition,
                **{k: mean(float(a[k]) for a in rows) for k in METRICS},
                "switch_cost_usd": mean(float(costs[a["arm"]]["switch"]) for a in rows),
                "same_policy_cost_usd": mean(float(costs[a["arm"]]["same_policy"]) for a in rows),
                "gross_price_pnl_usd": mean(
                    float(D(a["net_pnl_usd"]) + D(a["fees_usd"]) + D(a["slippage_usd"]))
                    for a in rows
                ),
                "policy_switches": mean(switches[a["arm"]] for a in rows),
                "seed_net_returns": {a["seed"]: float(a["net_return"]) for a in rows},
            }
        )
    admitted, replacements, failures = set(), 0, Counter()
    rounds = [json.loads(line) for line in (run / "rounds.jsonl").read_text().splitlines()]
    for update in rounds:
        for arm in update["arms"]:
            mutation = arm.get("mutation")
            if mutation and mutation.get("status") == "evaluated":
                if mutation["accepted"]:
                    admitted.add(mutation["child_id"])
                    replacements += int("retired_id" in mutation)
                else:
                    failures.update(k for k, passed in mutation["checks"].items() if not passed)
    return {
        "run": str(run),
        "manifest_sha256": hashlib.sha256((run / "manifest.json").read_bytes()).hexdigest(),
        "config": manifest["config"],
        "account": manifest["account"],
        "source_sha256": manifest["source_sha256"],
        "package_versions": manifest["package_versions"],
        "config_sha256": manifest["config_sha256"],
        "train_csv_sha256": manifest["train_csv_sha256"],
        "first_scored_decision": manifest["first_scored_decision"],
        "final_timestamp": manifest["final_timestamp"],
        "scored_observations": manifest["scored_observations"],
        "rounds": manifest["rounds"],
        "evaluations": manifest["mutation_evaluations"],
        "admissions": manifest["mutations_admitted"],
        "unique_admitted": sorted(admitted),
        "unique_traded": sorted(traded),
        "generated_rule_fills": generated_fills,
        "generated_activity": {i: dict(values) for i, values in generated_activity.items()},
        "replacements": replacements,
        "failed_checks": dict(failures),
        "generation": manifest.get("generation", {}),
        "benchmarks": manifest["summary"]["benchmarks"],
        "groups": groups,
        "control_event_sha256": {i: h.hexdigest() for i, h in control_events.items()},
        "control_equity_sha256": {i: h.hexdigest() for i, h in control_equity.items()},
    }


def compare(old, new):
    for key in ("account", "train_csv_sha256", "first_scored_decision", "final_timestamp"):
        if old[key] != new[key]:
            raise ValueError(f"Runs are not matched on {key}.")
    controls_match = all(
        old[key] == new[key] for key in ("control_event_sha256", "control_equity_sha256")
    )
    if not controls_match:
        raise ValueError("Control trading paths changed.")
    changes = []
    for row in new["groups"]:
        if row["condition"] != "selection_mutation":
            continue
        prior = next(
            r
            for r in old["groups"]
            if (r["rule"], r["condition"]) == (row["rule"], row["condition"])
        )
        selection = next(
            r
            for r in new["groups"]
            if r["rule"] == row["rule"] and r["condition"] == "selection_only"
        )
        changes.append(
            {
                "rule": row["rule"],
                "new_minus_old_return_pp": 100 * (row["net_return"] - prior["net_return"]),
                "new_minus_selection_return_pp": 100
                * (row["net_return"] - selection["net_return"]),
                "new_minus_old_cost_usd": row["fees_usd"]
                + row["slippage_usd"]
                - prior["fees_usd"]
                - prior["slippage_usd"],
                "paired_seed_new_minus_selection_pp": {
                    seed: 100 * (value - selection["seed_net_returns"][seed])
                    for seed, value in row["seed_net_returns"].items()
                },
            }
        )
    return {"controls_match_exactly": controls_match, "old": old, "new": new, "changes": changes}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("old", type=Path)
    parser.add_argument("new", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = compare(summarize(args.old), summarize(args.new))
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({"controls_match_exactly": True, "changes": result["changes"]}, indent=2))
