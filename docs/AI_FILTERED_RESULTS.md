# GPT-6.2 Sol with cost-filtered strategies: training results

ECE-GY 6263 Game Theory. **All money is simulated. These are 2022–2024 development results, not the primary forward evaluation.**

The [predeclared protocol](AI_FILTERED_PROTOCOL.md) uses the improved three starting strategies with the existing Sol model, prompt, cost feedback and admission checks. It also runs parameter mutation with the same cost-aware admission formula. Dates, data, fees, slippage, capital constraints, seeds and the proposal's four conditions remain fixed.

## Complete after-cost returns

Each figure is the mean of three initially $10,000 accounts. The seeds share one market path and are not independent market samples.

| Condition / comparison | Proportional | Uniform |
| --- | ---: | ---: |
| Fixed agents, filtered | -78.58% | -78.58% |
| Fixed mixture, filtered | -77.46% | -77.46% |
| Selection only, filtered | +1.25% | +1.25% |
| Parameter mutation, filtered, original gate | +2.28% | +2.28% |
| Parameter mutation, filtered, same cost gate | +1.25% | +1.25% |
| Sol, filtered, cost gate | -1.89% | -1.96% |
| Earlier Sol, unfiltered, cost gate | -37.99% | -37.99% |

## Costs, drawdown and paired outcomes

| Sol allocation | Ending balance | Fees + slippage | Mean max drawdown | Turnover |
| --- | ---: | ---: | ---: | ---: |
| proportional | $9,810.68 | $3,393.94 | 41.49% | 52.21× |
| uniform | $9,803.94 | $3,398.32 | 41.49% | 52.28× |

Turnover is both-sided notional divided by initial cash. Drawdown averages the individual accounts' maximum close-sampled declines, not the mean curve.

- **proportional**: Sol minus selection only -3.14 percentage points; Sol minus the same-gate parameter control -3.14 points. Sol seed returns: 17: +0.27%, 29: +2.65%, 43: -8.60%.
  Saved-trade decomposition versus selection alone: marked price P&L difference $-39.79; cost difference $+274.29.
- **uniform**: Sol minus selection only -3.21 percentage points; Sol minus the same-gate parameter control -3.21 points. Sol seed returns: 17: +0.20%, 29: +2.65%, 43: -8.73%.
  Saved-trade decomposition versus selection alone: marked price P&L difference $-42.16; cost difference $+278.67.

These decompose the actual saved paths; they are not zero-cost counterfactuals or proof of forecasting skill.

![Filtered AI comparison](AI_FILTERED_EQUITY.png)

Cash returned 0.00%; full BTC buy-and-hold +124.59%; initial-cap buy-and-hold +99.67%. Buy-and-hold pays entry costs but does not maintain the agents' ongoing exposure caps, so it is not risk-identical. Terminal BTC is marked, not assumed to sell for free.

## Generation and admission

147 CLI attempts requested GPT-6.2 Sol and produced 120 valid proposals (120 distinct rules). There were 720 per-account candidate evaluations, 6 account-level admissions, 1 distinct admitted rules and 1 generated rules with fills. Generated rules accounted for 390 fills; 0 admissions replaced a member at capacity.

Call outcomes: codex_failed=16, proposed=120, started=1, timeout=8, unexpected_tools_or_error=2.

- Rebound after a multiday decline (`generated_rule-06bcf6bf92ae3987`): had fills, 4,704 active seat-observations, 524 positive exposure requests.

Names are model-provided hypothesis labels. Seat-observations sum across accounts and seats, not unique clock hours. Valid, admitted and actually traded rules are different counts. Recorded usage can omit failed invocations and is not a complete billing statement; trading returns exclude model usage costs.

## Verification and limits

The three non-mutation control conditions' complete decision, execution and equity paths match the earlier filtered baseline exactly. The same-gate parameter configuration differs only in mutation mode. That mode retains different parent-selection and capacity behavior, so this compares complete mutation procedures rather than isolating AI generation alone.

The earlier Sol comparison uses unfiltered starting policies and a different adaptive proposal sequence. It is not a fixed-candidate causal experiment.

See [verification receipt](AI_FILTERED_RECEIPT.json) for settings, fingerprints, per-seed results, costs, generation records and independent audits. Full trades and proposals remain in ignored local result folders.

The professor's paired payoffs, fixed-opponent deviations, replicator shares and restricted equilibrium diagnostics remain recorded each eligible round. A local weekly equilibrium is not a global equilibrium of a changing market.

This uses already-seen training history; model pretraining can overlap it. The 2025 validation and 2026 final test remain reserved. Forward shadow trading is still primary and has not started. No real orders, private Coinbase credentials or Mac mini service were activated.

## Recovery and audit

The original process stopped after 122 complete weekly rounds. The continuation reused 118 receipts, including one interrupted request with no usable proposal, then made 29 fresh attempts. Every saved byte of the original round, trade and equity logs matched the reconstructed prefix. Attempt totals cover both processes.

Sol ledger reconciliation covered 47,833 fills and 611,040 valuations.

Parameter control ledger reconciliation covered 48,938 fills and 611,040 valuations.

## Population and deviation results

Each row uses seed 17 and the weekly payoff tables. The deviation gain measures the estimated advantage of the best available strategy over the current mix against the same opponents, as a percentage of initial seat funding. A stable mix in one weekly table concerns that week's estimated payoffs.

| Condition | Allocation | Weekly tables | Stable mixed equilibria (weeks) | Mean deviation gain | Largest final population share |
| --- | --- | ---: | ---: | ---: | --- |
| selection only | proportional | 147 | 1 | 0.98% | breakout (100.00%) |
| selection only | uniform | 147 | 1 | 0.98% | breakout (100.00%) |
| selection mutation | proportional | 147 | 1 | 1.20% | breakout (99.94%) |
| selection mutation | uniform | 147 | 1 | 1.20% | breakout (99.94%) |
