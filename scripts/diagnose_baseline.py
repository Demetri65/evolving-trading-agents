"""Attribute saved paper-account costs and closed position cycles without engine imports."""

import argparse
import json
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path
from statistics import mean, median

D = Decimal


def diagnose(run, condition="selection_only"):
    manifest = json.loads((run / "manifest.json").read_text())
    if manifest["status"] != "complete":
        raise ValueError("Diagnosis needs a completed run.")
    accounts = {a["arm"]: a for a in manifest["summary"]["accounts"] if a["condition"] == condition}
    positions = defaultdict(D)
    costs, counts, cycles = defaultdict(lambda: defaultdict(D)), defaultdict(Counter), []
    opened = {}
    for line in (run / "events.jsonl").open():
        event = json.loads(line)
        for batch in (event["executions"] or {}).get("executions", []):
            arm = batch["arm"]
            if arm not in accounts:
                continue
            for fill in batch["fills"]:
                key = (arm, fill["seat"])
                old, quantity = positions[key], D(fill["btc"])
                side = fill["side"]
                if fill["seat"] in batch["transitioned_seats"]:
                    category = "owner_change"
                elif side == "buy" and not old:
                    category = "signal_entry"
                elif side == "sell" and quantity == old:
                    category = "signal_exit"
                else:
                    category = "resize"
                cost = D(fill["fee_usd"]) + D(fill["slippage_usd"])
                costs[arm][category] += cost
                counts[arm][category] += 1
                if side == "buy" and not old:
                    opened[key] = {
                        "arm": arm,
                        "strategy_id": fill["strategy_id"],
                        "entry": fill["timestamp"],
                        "cash_flow": D(0),
                        "cost": D(0),
                        "entry_notional": quantity * D(fill["reference_price"]),
                    }
                cycle = opened[key]
                if cycle["strategy_id"] != fill["strategy_id"]:
                    raise ValueError("Position ownership did not reconcile.")
                cycle["cash_flow"] += D(fill["cash_change_usd"])
                cycle["cost"] += cost
                positions[key] += quantity if side == "buy" else -quantity
                if not positions[key]:
                    cycles.append(
                        {
                            "arm": arm,
                            "family": cycle["strategy_id"].split("-")[0],
                            "hours": (fill["timestamp"] - cycle["entry"]) / 3600,
                            "net_pnl": float(cycle["cash_flow"]),
                            "marked_price_pnl_before_costs": float(
                                cycle["cash_flow"] + cycle["cost"]
                            ),
                            "cost": float(cycle["cost"]),
                            "entry_notional": float(cycle["entry_notional"]),
                        }
                    )
                    del opened[key]
    rows = []
    for arm, account in accounts.items():
        total_cost = D(account["fees_usd"]) + D(account["slippage_usd"])
        assert abs(sum(costs[arm].values()) - total_cost) < D("1e-15")
        closed = [c for c in cycles if c["arm"] == arm]
        rows.append(
            {
                "arm": arm,
                "net_pnl": float(account["net_pnl_usd"]),
                "cost": float(total_cost),
                "marked_price_pnl_before_costs": float(D(account["net_pnl_usd"]) + total_cost),
                "cost_by_category": {k: float(v) for k, v in costs[arm].items()},
                "fill_counts": dict(counts[arm]),
                "closed_cycles": len(closed),
                "median_holding_hours": median(c["hours"] for c in closed) if closed else None,
                "net_profitable_cycles": sum(c["net_pnl"] > 0 for c in closed),
                "positive_price_pnl_cycles": sum(
                    c["marked_price_pnl_before_costs"] > 0 for c in closed
                ),
                "open_positions": sum(k[0] == arm for k in opened),
                "strategy_pnl": account["strategy_pnl_usd"],
            }
        )
    means = []
    for rule in sorted({a["rule"] for a in accounts.values()}):
        group = [r for r in rows if r["arm"].startswith(rule + "/")]
        means.append(
            {
                "rule": rule,
                **{
                    k: mean(r[k] for r in group)
                    for k in (
                        "net_pnl",
                        "cost",
                        "marked_price_pnl_before_costs",
                        "closed_cycles",
                        "net_profitable_cycles",
                        "positive_price_pnl_cycles",
                    )
                },
                "cost_by_category": {
                    k: mean(r["cost_by_category"].get(k, 0) for r in group)
                    for k in ("owner_change", "signal_entry", "signal_exit", "resize")
                },
                "median_holding_hours_by_seed": [r["median_holding_hours"] for r in group],
            }
        )
    return {
        "run": str(run),
        "condition": condition,
        "accounts": rows,
        "means": means,
        "closed_cycles": cycles,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = diagnose(args.run)
    args.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result["means"], indent=2))
