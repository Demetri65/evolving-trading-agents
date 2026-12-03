"""Render the numerical results of the completed filtered-Sol comparison."""

import argparse
import json
from pathlib import Path


def report(receipt, output):
    result = json.loads(receipt.read_text())
    runs = result["runs"]
    benchmarks = runs["ai"]["benchmarks"]

    def row(name, rule, condition="selection_mutation"):
        return next(
            r for r in runs[name]["groups"] if r["rule"] == rule and r["condition"] == condition
        )

    lines = [
        "# GPT-6.2 Sol with cost-filtered strategies: training results",
        "",
        "ECE-GY 6263 Game Theory. **All money is simulated. These are 2022–2024 "
        "development results, not the primary forward evaluation.**",
        "",
        "The [predeclared protocol](AI_FILTERED_PROTOCOL.md) uses the improved three starting "
        "strategies with the existing Sol model, prompt, cost feedback and admission checks. "
        "It also runs parameter mutation with the same cost-aware admission formula. "
        "Dates, data, fees, slippage, capital constraints, seeds and the proposal's four "
        "conditions remain fixed.",
        "",
        "## Complete after-cost returns",
        "",
        "Each figure is the mean of three initially $10,000 accounts. The seeds share one "
        "market path and are not independent market samples.",
        "",
        "| Condition / comparison | Proportional | Uniform |",
        "| --- | ---: | ---: |",
    ]
    for label, name, condition in (
        ("Fixed agents, filtered", "ai", "fixed_agents"),
        ("Fixed mixture, filtered", "ai", "fixed_mixture"),
        ("Selection only, filtered", "ai", "selection_only"),
        ("Parameter mutation, filtered, original gate", "baseline", "selection_mutation"),
        (
            "Parameter mutation, filtered, same cost gate",
            "parameter_same_gate",
            "selection_mutation",
        ),
        ("Sol, filtered, cost gate", "ai", "selection_mutation"),
        ("Earlier Sol, unfiltered, cost gate", "earlier_ai", "selection_mutation"),
    ):
        values = [row(name, rule, condition)["net_return"] for rule in ("proportional", "uniform")]
        lines.append(f"| {label} | {100 * values[0]:+.2f}% | {100 * values[1]:+.2f}% |")
    lines += [
        "",
        "## Costs, drawdown and paired outcomes",
        "",
        "| Sol allocation | Ending balance | Fees + slippage | Mean max drawdown | Turnover |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for rule in ("proportional", "uniform"):
        r = row("ai", rule)
        lines.append(
            f"| {rule} | ${r['equity_usd']:,.2f} | "
            f"${r['fees_usd'] + r['slippage_usd']:,.2f} | "
            f"{100 * r['max_drawdown']:.2f}% | {r['turnover_both_sides']:.2f}× |"
        )
    lines += [
        "",
        "Turnover is both-sided notional divided by initial cash. Drawdown averages "
        "the individual accounts' maximum close-sampled declines, not the mean curve.",
        "",
    ]
    for rule in ("proportional", "uniform"):
        ai, selection, parameter = (
            row("ai", rule),
            row("ai", rule, "selection_only"),
            row("parameter_same_gate", rule),
        )
        seeds = ", ".join(f"{s}: {v * 100:+.2f}%" for s, v in ai["seed_net_returns"].items())
        delta = ai["net_return"] - selection["net_return"]
        lines.append(
            f"- **{rule}**: Sol minus selection only {delta * 100:+.2f} percentage points; "
            f"Sol minus the same-gate parameter control "
            f"{100 * (ai['net_return'] - parameter['net_return']):+.2f} points. "
            f"Sol seed returns: {seeds}."
        )
        extra_cost = (
            ai["fees_usd"] + ai["slippage_usd"] - selection["fees_usd"] - selection["slippage_usd"]
        )
        extra_price = ai["gross_price_pnl_usd"] - selection["gross_price_pnl_usd"]
        lines.append(
            f"  Saved-trade decomposition versus selection alone: "
            f"marked price P&L difference ${extra_price:+,.2f}; "
            f"cost difference ${extra_cost:+,.2f}."
        )
    lines += [
        "",
        "These decompose the actual saved paths; they are not zero-cost "
        "counterfactuals or proof of forecasting skill.",
        "",
        "![Filtered AI comparison](AI_FILTERED_EQUITY.png)",
        "",
        f"Cash returned {100 * float(benchmarks['cash']['net_return']):.2f}%; "
        f"full BTC buy-and-hold {100 * float(benchmarks['buy_hold_full']['net_return']):+.2f}%; "
        "initial-cap buy-and-hold "
        f"{100 * float(benchmarks['buy_hold_initial_cap']['net_return']):+.2f}%. "
        "Buy-and-hold pays entry costs but does not maintain the agents' "
        "ongoing exposure caps, so it is not risk-identical. Terminal BTC is marked, "
        "not assumed to sell for free.",
        "",
        "## Generation and admission",
        "",
    ]
    ai = runs["ai"]
    gen = ai["generation"]
    details = result["generation_details"]
    lines.append(
        f"{gen['recorded_calls_attempted']} CLI attempts requested GPT-6.2 Sol and produced "
        f"{gen['successful_proposals']} valid proposals "
        f"({gen['unique_proposals']} distinct rules). "
        f"There were {ai['evaluations']} per-account candidate evaluations, "
        f"{ai['admissions']} account-level admissions, {len(ai['unique_admitted'])} distinct "
        f"admitted rules and {len(ai['unique_traded'])} generated rules with fills. "
        f"Generated rules accounted for {ai['generated_rule_fills']:,} fills; "
        f"{ai['replacements']} admissions replaced a member at capacity."
    )
    lines += [
        "",
        "Call outcomes: "
        + ", ".join(f"{k}={v}" for k, v in sorted(details["outcomes"].items()))
        + ".",
        "",
    ]
    for candidate in details["admitted_rules"]:
        activity = candidate["activity"]
        lines.append(
            f"- {candidate['name']} (`{candidate['id']}`): "
            f"{'had fills' if candidate['had_fills'] else 'no fills'}, "
            f"{activity.get('active_seat_observations', 0):,} active seat-observations, "
            f"{activity.get('positive_request_decisions', 0):,} positive exposure requests."
        )
    lines += [
        "",
        "Names are model-provided hypothesis labels. Seat-observations sum across "
        "accounts and seats, not unique clock hours. Valid, admitted and actually traded "
        "rules are different counts. Recorded usage can omit failed invocations and "
        "is not a complete billing statement; trading returns exclude model usage costs.",
        "",
        "## Verification and limits",
        "",
        "The three non-mutation control conditions' complete decision, execution and "
        "equity paths match the earlier filtered baseline exactly. The same-gate "
        "parameter configuration differs only in mutation mode. That mode retains "
        "different parent-selection and capacity behavior, so this compares complete "
        "mutation procedures rather than isolating AI generation alone.",
        "",
        "The earlier Sol comparison uses unfiltered starting policies and a different "
        "adaptive proposal sequence. It is not a fixed-candidate causal experiment.",
        "",
        "See [verification receipt](AI_FILTERED_RECEIPT.json) for settings, fingerprints, "
        "per-seed results, costs, generation records and independent audits. Full "
        "trades and proposals remain in ignored local result folders.",
        "",
        "The professor's paired payoffs, fixed-opponent deviations, replicator shares "
        "and restricted equilibrium diagnostics remain recorded each eligible round. "
        "A local weekly equilibrium is not a global equilibrium of a changing market.",
        "",
        "This uses already-seen training history; model pretraining can overlap it. "
        "The 2025 validation and 2026 final test remain reserved. Forward shadow "
        "trading is still primary and has not started. No real orders, private "
        "Coinbase credentials or Mac mini service were activated.",
        "",
    ]
    if recovery := result.get("recovery"):
        lines.extend(
            [
                "## Recovery and audit",
                "",
                f"The original process stopped after 122 complete weekly rounds. The continuation "
                f"reused {recovery['reused_receipts']} receipts, including one interrupted request "
                f"with no usable proposal, then made {recovery['new_attempts']} fresh attempts. "
                "Every saved byte of the original round, trade and equity logs matched the "
                "reconstructed prefix. Attempt totals cover both processes.",
                "",
            ]
        )
    for name, audit in result.get("audits", {}).items():
        label = "Sol" if name == "ai" else "Parameter control"
        lines.append(
            f"{label} ledger reconciliation covered {audit['fills']:,} fills "
            f"and {audit['account_marks']:,} valuations.\n"
        )
    lines.extend(
        [
            "## Population and deviation results",
            "",
            "Each row uses seed 17 and the weekly payoff tables. The deviation gain "
            "measures the estimated advantage of the best available strategy over "
            "the current mix against the same opponents, as a percentage of initial "
            "seat funding. A stable mix in one weekly table concerns that week's "
            "estimated payoffs.",
            "",
            "| Condition | Allocation | Weekly tables | Stable mixed equilibria "
            "(weeks) | Mean deviation gain | Largest final population share |",
            "| --- | --- | ---: | ---: | ---: | --- |",
        ]
    )
    for condition, games in result["local_game_diagnostics"].items():
        for game in games:
            shares = game["last_population_shares"]
            leader = max(shares, key=shares.get)
            lines.append(
                f"| {condition.replace('_', ' ')} | {game['rule']} | "
                f"{game['evaluated_rounds']} | "
                f"{game['rounds_with_locally_stable_mixed_equilibrium']} | "
                f"{100 * game['mean_restricted_population_regret']:.2f}% | "
                f"{leader.split('-')[0]} ({shares[leader] * 100:.2f}%) |"
            )
    output.write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report(args.receipt, args.output)
