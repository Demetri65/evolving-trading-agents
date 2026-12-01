"""Reconstruct a historical experiment from saved fills, using no trading-engine code."""

import argparse
import csv
import json
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

D = Decimal
SEATS = ("agent_a", "agent_b")


def check(condition, message):
    if not condition:
        raise ValueError(message)


def close(a, b):
    return abs(a - b) <= D("1e-16")


def audit(run, dataset):
    report = json.loads((run / "manifest.json").read_text())
    check(report["status"] == "complete", "Only completed historical runs can be audited.")
    for name, expected in report["output_sha256"].items():
        check(sha256((run / name).read_bytes()).hexdigest() == expected, f"Output changed: {name}")
    path = dataset / "splits/train.csv"
    check(
        sha256(path.read_bytes()).hexdigest() == report["train_csv_sha256"],
        "Training data changed.",
    )
    with path.open() as stream:
        candles = {
            int(datetime.fromisoformat(row["timestamp"]).timestamp()): row
            for row in csv.DictReader(stream)
        }
    with (run / "equity.csv").open() as stream:
        equity = {(int(row["timestamp"]), row["arm"]): row for row in csv.DictReader(stream)}
    settings = report["account"]
    initial, reserve = D(settings["initial_cash_usd"]), D(settings["cash_reserve_usd"])
    fee_rate, slip_rate = D(settings["fee_bps"]) / 10000, D(settings["slippage_bps"]) / 10000
    ids = [a["arm"] for a in report["summary"]["accounts"]]
    rounds = [json.loads(line) for line in (run / "rounds.jsonl").read_text().splitlines()]
    if report.get("generation"):
        directory = (
            Path(report["proposal_replay"])
            if report.get("proposal_replay")
            else (run / "proposals")
        )
        receipts = {}
        for name, expected in report["generation"]["receipt_sha256"].items():
            path = directory / name
            check(sha256(path.read_bytes()).hexdigest() == expected, "AI receipt changed.")
            receipt = json.loads(path.read_text())
            fingerprint = sha256(
                json.dumps(receipt["request"], sort_keys=True).encode()
            ).hexdigest()
            check(fingerprint == receipt["request_sha256"], "AI request fingerprint mismatch.")
            receipts[fingerprint] = receipt
        for update in rounds:
            generation = update.get("generation")
            if generation:
                receipt = receipts[generation["request_sha256"]]
                check(
                    receipt["request"]["screening_cutoff"] == update["windows"][1]["end_exclusive"],
                    "AI prompt cutoff includes the admission window.",
                )
    initial_members = rounds[0]["arms"][0]["members_before"]
    families = {report["strategy_registry"][i]["family"]: i for i in initial_members}
    fixed = {s: families[settings[s]] for s in SEATS}
    cash = dict.fromkeys(ids, initial)
    fees, slips = dict.fromkeys(ids, D(0)), dict.fromkeys(ids, D(0))
    cash_flows, strategy_positions = {i: {} for i in ids}, {i: {} for i in ids}
    positions = {i: dict.fromkeys(SEATS, D(0)) for i in ids}
    owners = {i: fixed.copy() for i in ids}
    allowed = {i: dict.fromkeys(initial_members, report["first_scored_decision"]) for i in ids}
    admissions = 0
    for update in rounds:
        for arm in update["arms"]:
            check(abs(sum(arm["shares_after"]) - 1) <= 1e-12, "Invalid population mass.")
            mutation = arm["mutation"]
            if (
                report["config"].get("cost_aware_admission")
                and mutation
                and mutation.get("status") == "evaluated"
            ):
                reserve_cost = (
                    D(settings["per_agent_exposure_cap_usd"])
                    * (slip_rate + fee_rate * (1 - slip_rate))
                    / (initial / 2)
                )
                hurdle = float(reserve_cost) + report["config"]["minimum_admission_gain"]
                check(
                    abs(mutation["transition_cost_reserve"] - float(reserve_cost)) < 1e-14,
                    "Wrong outgoing-sale reserve.",
                )
                check(
                    abs(mutation["required_gain_with_transition"] - hurdle) < 1e-14,
                    "Wrong cost-aware admission hurdle.",
                )
                child, parent = (
                    mutation["child_expected_payoffs"],
                    mutation["parent_expected_payoffs"],
                )
                expected_checks = {
                    "screening_covers_transition": mutation["screening_gain"] > hurdle,
                    "admission_parent_covers_transition": mutation["admission_parent_gain"]
                    > hurdle,
                    "admission_population_covers_transition": mutation["admission_population_gain"]
                    > hurdle,
                    "screening_consistent": all(child[i] > parent[i] for i in (0, 1)),
                    "admission_covers_cash_and_transition": child[2] >= float(reserve_cost),
                }
                check(
                    all(mutation["checks"].get(k) == v for k, v in expected_checks.items()),
                    "Cost-aware admission decision does not match its evidence.",
                )
                check(
                    mutation["accepted"] == all(mutation["checks"].values()),
                    "Candidate accepted/rejected contrary to its recorded checks.",
                )
            if mutation and mutation.get("accepted"):
                check(all(mutation["checks"].values()), "Admitted candidate failed a check.")
                check(
                    update["windows"][-1]["end_exclusive"] <= update["information_cutoff"],
                    "Admission used future prices.",
                )
                allowed[arm["arm"]][mutation["child_id"]] = update["information_cutoff"]
                admissions += 1
    counts = {"fills": 0, "account_marks": 0, "policy_switches": 0, "admissions": admissions}
    with (run / "events.jsonl").open() as stream:
        for line in stream:
            event = json.loads(line)
            for decision in event["decisions"]:
                for member_id in decision["owners"].values():
                    check(
                        member_id in allowed[decision["arm"]], "Rejected strategy reached a seat."
                    )
                    check(
                        allowed[decision["arm"]][member_id] <= decision["decision_at"],
                        "Candidate traded before admission.",
                    )
            executions = event["executions"]
            if executions is None:
                continue
            check(
                {e["arm"] for e in executions["executions"]} == set(ids),
                "Unequal account coverage.",
            )
            candle = candles[event["bar"]]
            opening, closing = D(candle["open"]), D(candle["close"])
            for batch in executions["executions"]:
                arm = batch["arm"]
                changed = {s for s in SEATS if owners[arm][s] != batch["owners"][s]}
                check(changed == set(batch["transitioned_seats"]), "Unrecorded seat transition.")
                old_positions = positions[arm].copy()
                for fill in batch["fills"]:
                    side, seat, quantity = fill["side"], fill["seat"], D(fill["btc"])
                    sign = D(1) if side == "buy" else D(-1)
                    price = opening * (1 + sign * slip_rate)
                    fee = quantity * price * fee_rate
                    change = -sign * quantity * price - fee
                    check(fill["timestamp"] == event["bar"], "Historical fill backdated.")
                    if fill["decision_at"] is not None:
                        check(
                            fill["decision_at"] + settings["execution_delay_hours"] * 3600
                            <= fill["timestamp"],
                            "Policy delay violated.",
                        )
                    expected_owner = owners[arm][seat] if side == "sell" else batch["owners"][seat]
                    check(fill["strategy_id"] == expected_owner, "Wrong strategy pays for a fill.")
                    check(close(D(fill["reference_price"]), opening), "Wrong execution reference.")
                    check(close(D(fill["fill_price"]), price), "Slippage price mismatch.")
                    check(close(D(fill["fee_usd"]), fee), "Fee mismatch.")
                    check(close(D(fill["cash_change_usd"]), change), "Cash flow mismatch.")
                    check(quantity % D(settings["btc_step"]) == 0, "Quantity rounding violated.")
                    if side == "sell" and seat in changed:
                        check(
                            quantity == old_positions[seat],
                            "Seat switch did not close old inventory.",
                        )
                    positions[arm][seat] += sign * quantity
                    cash[arm] += change
                    fees[arm] += fee
                    slips[arm] += quantity * abs(price - opening)
                    cash_flows[arm][expected_owner] = (
                        cash_flows[arm].get(expected_owner, D(0)) + change
                    )
                    strategy_positions[arm][expected_owner] = (
                        strategy_positions[arm].get(expected_owner, D(0)) + sign * quantity
                    )
                    check(positions[arm][seat] >= 0 and cash[arm] >= 0, "Borrowing or shorting.")
                    counts["fills"] += 1
                counts["policy_switches"] += len(changed)
                owners[arm] = batch["owners"].copy()
                if any(f["side"] == "buy" for f in batch["fills"]):
                    check(cash[arm] >= reserve, "Purchase consumed the cash reserve.")
                check(
                    sum(positions[arm].values()) * opening
                    <= D(settings["shared_exposure_cap_usd"]),
                    "Shared exposure cap breached.",
                )
                check(
                    all(
                        q * opening <= D(settings["per_agent_exposure_cap_usd"])
                        for q in positions[arm].values()
                    ),
                    "Seat exposure cap breached.",
                )
                mark = equity[event["bar"] + 3600, arm]
                value = cash[arm] + sum(positions[arm].values()) * closing
                check(close(D(mark["cash_usd"]), cash[arm]), "Saved cash does not reconcile.")
                check(close(D(mark["equity_usd"]), value), "Saved equity does not reconcile.")
                check(
                    close(D(mark["net_pnl_usd"]), value - initial), "Saved P&L does not reconcile."
                )
                check(close(D(mark["fees_usd"]), fees[arm]), "Cumulative fees do not reconcile.")
                check(
                    close(D(mark["slippage_usd"]), slips[arm]),
                    "Cumulative slippage does not reconcile.",
                )
                counts["account_marks"] += 1
    check(counts["account_marks"] == len(equity), "Saved equity rows lack trade reconstruction.")
    closing = D(candles[report["final_timestamp"] - 3600]["close"])
    for final in report["summary"]["accounts"]:
        arm = final["arm"]
        for member_id, flow in cash_flows[arm].items():
            expected = flow + strategy_positions[arm][member_id] * closing
            check(
                close(D(final["strategy_pnl_usd"][member_id]), expected),
                "Lifetime strategy P&L does not reconcile across seat switches.",
            )
    return {"status": "verified", "accounts": len(ids), "rounds": len(rounds), **counts}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--dataset", type=Path, default=Path("data/btc-usd-hourly-v2"))
    args = parser.parse_args()
    print(json.dumps(audit(args.run, args.dataset), indent=2))
