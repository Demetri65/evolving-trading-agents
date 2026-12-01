# Why selection alone lost money, and what the cost filter changed

ECE-GY 6263 Game Theory. **Simulated money; 2022–2024 training only.**

The revised selection-only condition returned **+1.25%**, compared with **−33.95%** for the original. Selection plus parameter mutation improved from **−34.76% to +2.28%**. The improvement is real within this matched historical replay, but it does not establish a useful live trading system: drawdowns remained around 41%, one seed still lost money, and the fixed conditions remained deeply unprofitable.

## What was going wrong

The original signal settings were untuned one-day/one-week examples. A small moving-average crossing or channel break could trigger a trade without requiring enough price movement to justify the modeled 0.6% fee and 0.05% slippage on each side. A statistically unusual dip could also be economically too small to cover costs.

For the original selection-only accounts, per initial $10,000 and averaged over three paired seeds:

| Saved-trade accounting | Amount |
| --- | ---: |
| Marked price P&L before trading costs | +$2,900.68 |
| Fees | −$5,811.72 |
| Slippage | −$484.31 |
| Net P&L | **−$3,395.34** |

About **92.5% of costs** came from signal entries/exits ($5,823.16); resizing cost $285.92 and policy ownership changes $186.95. Small hourly position adjustments were not the dominant problem. The average account completed 169 position cycles, with median holding times of 54–57 hours across seeds. Only 54 completed cycles per account earned a net profit. A position cycle can include multiple partial fills and is counted separately for each seat.

Selection increasingly favored breakout and ended with virtually all population weight there. Selection rewards relative performance among available strategies; it does not ensure any strategy beats cash. In 61 of the 147 eligible selection games, all three incumbents had negative estimated payoffs against the current opponent mix. The short, cash-starting fitness episodes also differ from a continuing trading account; their rankings are estimates, not return promises.

Independent reconstruction found no discrepancy in cash, BTC positions, fee charging, ownership attribution, delayed execution or reported returns for these saved runs. This does not prove every possible implementation path is bug-free. The identified loss mechanism is excessive trading costs relative to the signals' gains, alongside weak starting policies.

These dollar figures attribute **actual saved trades**. Adding costs back is not a zero-cost counterfactual, because removing fees would change future wealth, positions and selection outcomes.

## What changed, and why

The [protocol committed before the runs](BASELINE_COST_PROTOCOL.md) applies one cost-derived filter to all four conditions, while keeping the submitted trend-following, mean-reversion and breakout families. It uses stronger entry thresholds and retains prior exposure intent inside a band; mean reversion additionally requires enough distance back to the historical mean to cover the cost hurdle. The filter is **1.31%**, calculated from the existing modeled purchase-and-sale costs. No grid search selected that value.

This adapts the trade-cost mitigation principle in [Novy-Marx and Velikov (2016)](https://mysimon.rochester.edu/novy-marx/research/ToAatTC.pdf) and the signal-band, trading-cost and out-of-sample methodology examined for Bitcoin by [Deprez and Frömmel (2024)](https://backoffice.biblio.ugent.be/download/01HY3C3S169G1N6QNYR55NZMFB/01HY60XZGZYHNQ6188MSVJT0SG). Neither paper validates this exact configuration or guarantees profit. Wider bands can delay exits and miss useful moves.

Windows, z-score settings, fees, slippage, timing, allocator definitions, capital caps, weekly selection, admission requirements and the bounded mutation grid stayed fixed. Mutations inherit the filter. The original zero-filter implementation remains reproducible. This comparison uses **programmatic parameter mutation, not AI-generated rules**, and made no model calls.

## Complete matched results

Each profile ran all four conditions, both allocation rules and seeds 17, 29 and 43: 24 separate $10,000 accounts per profile, 152 rounds and 25,460 scored hourly observations. The scored interval starts 5 February 2022 at 01:00 UTC and ends when the final 2024 candle closes at 1 January 2025, 00:00 UTC. It contains no 2025 validation candle. Missing hours remain segment breaks; five rounds skip fitness evaluation.

**Proportional and uniform allocation produced the same account metrics here.** Both were run and are recorded separately in the receipt. This observed equality does not make the allocation mechanisms equivalent for unequal requests.

| Condition | Original return | Revised return | Change |
| --- | ---: | ---: | ---: |
| Fixed agents | −79.91% | −78.58% | +1.33 pp |
| Fixed mixture | −79.51% | −77.46% | +2.06 pp |
| Selection only | −33.95% | **+1.25%** | +35.20 pp |
| Selection + parameter mutation | −34.76% | **+2.28%** | +37.04 pp |

| Condition | Original costs | Revised costs | Original max drawdown | Revised max drawdown |
| --- | ---: | ---: | ---: | ---: |
| Fixed agents | $7,486.56 | $7,495.44 | 80.75% | 79.64% |
| Fixed mixture | $7,164.21 | $6,465.42 | 80.17% | 78.48% |
| Selection only | $6,296.03 | $3,119.65 | 46.77% | 41.49% |
| Selection + parameter mutation | $6,223.89 | $3,147.97 | 47.32% | 40.97% |

Costs include fees and slippage. Drawdown is the mean of each account's maximum close-sampled decline, not the drawdown of the mean curve. Costs did not fall in every condition: the fixed pair's total increased slightly. Its trend and mean-reversion agents still contributed approximately −$3,152 and −$4,706 net P&L, respectively, in the revised account. The filter does not rescue these fixed starting policies.

![Matched training equity curves](BASELINE_COST_EQUITY.png)

For selection only, completed position cycles fell from 169 to 59.67 per account, and seed-specific median holding times increased to 93–132 hours. Both-sided turnover fell from 96.86× to 47.99× initial cash. Costs fell **50.45%**, while marked price P&L rose from $2,900.68 to $3,244.41. Of the $3,520.11 improvement in ending balance, $3,176.38 came from lower costs and $343.73 from higher marked price P&L. This explains the saved paths; it is not a causal decomposition holding all trades constant.

The revised selection-only seed returns were **+5.71%, +4.81% and −6.78%**, versus approximately −25.08%, −38.88% and −37.90% originally. Every paired seed improved, but not every seed became profitable. Revised parameter mutation returned **+9.80%, +3.81% and −6.78%**: its average advantage over revised selection alone was only 1.03 percentage points, with one seed better, one worse and one unchanged. It admitted two distinct variants in four accounts, versus four distinct variants in twelve accounts originally. Evaluation counts differ (882 vs 708) because the unchanged population-cap rule binds at different times.

Cash returned 0%; full BTC buy-and-hold returned +124.59%; initial-cap buy-and-hold returned +99.67%. Buy-and-hold pays entry costs but does not maintain the agents' ongoing exposure caps, so it is not risk-identical. Its drawdowns were 67.44% and 55.44%, respectively. Terminal BTC is marked, not assumed to sell for free.

## Professor feedback remains part of the experiment

Every eligible round still records paired payoff tables, unilateral-deviation gains against a fixed opponent mix, replicator shares and restricted equilibrium diagnostics. The revised selection games had 18 rounds with all incumbent estimated payoffs negative, down from 61. The representative seed's mean restricted deviation gain rose slightly from 0.00924 to 0.00984 in fixed-seat-funding units; better account returns did not improve every game metric.

One revised weekly game had a locally stable mixed equilibrium; none of the original weekly games did. Both evolving populations nevertheless ended almost entirely in breakout. A weekly table's local stability does not establish a stable mixed equilibrium or absence of cycles in the changing market. The receipt records the representative seed and both allocators; these repeated seeds are not independent market samples.

## Verification and remaining limits

- All source fingerprints match frozen commit `585568993cde91eb6e126854dcd286359bb49c63`. The comparison enforces identical data, dates, costs, dependencies and experiment settings, permitting only the declared policy filter change.
- The original run's fixed-agent, fixed-mixture and selection-only decisions, executions and equity paths match the earlier AI experiment exactly.
- Independent audits reconstructed **48,032 original fills** and **50,750 revised fills**, with **611,040 account marks per run**, all ownership changes and all admissions. Fewer selection-only position cycles do not imply fewer total fills across all conditions; partial adjustments and the fixed conditions are also counted.
- All 206 tests, lint, formatting and installed-package tests passed. The saved four-week Sol replay reproduces every output hash without a model call. The revised full-run population, positions, pending actions and policy memories restore exactly from the final checkpoint.
- [Verification receipt](BASELINE_COST_RECEIPT.json) contains per-seed results, cost categories, source/data/output hashes, local game summaries and audit counts. Full event files remain in the ignored local result directories. [README reproduction commands](../README.md#compare-cost-aware-starting-strategies) rerun the comparison.

This is one predeclared revision on already-used training data, not independent evidence of future profit. The modest positive averages, severe drawdowns, losing seed and weak fixed policies do not justify real-money trading. The AI results have not been rerun with this starting profile. The 2025 validation and 2026 final test remain reserved, and the professor's primary forward shadow study has not started. No exchange credentials, real orders or Mac mini service were activated.
