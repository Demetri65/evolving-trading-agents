# Cost-aware baseline refinement

ECE-GY 6263 Game Theory. Paper trading only. This protocol was written before running the revised full training comparison. It refines the submitted three strategy families, rather than changing the research question or adding a new experimental condition.

## Diagnosis and hypothesis

The original selection-only accounts lost 33.9534% on average across seeds 17, 29 and 43 in the 2022–2024 training replay. Saved fills reconcile to $2,900.68 of marked price P&L before $6,296.03 in fees and slippage per initial $10,000. This is an accounting decomposition of the actual trades, not a simulated zero-cost strategy. Fees change subsequent wealth and allocation.

Signal entries and exits account for $5,823.16 (92.5%) of costs, resizing $285.92, and ownership changes $186.95. The average account closed 169 position cycles; seed-specific median holding times were 54–57 hours. Only 54 cycles per account were profitable after costs. The weakness is frequent signals without an economic cost hurdle, not predominantly hourly dollar resizing or strategy ownership transfers. Initial one-day/one-week lookbacks were simple untuned implementation choices, not parameters demonstrated profitable by research.

## Research basis and limits

- Novy-Marx and Velikov, *A Taxonomy of Anomalies and Their Trading Costs*, RFS (2016), section 5: more demanding entry than maintenance criteria can reduce turnover and improve returns after costs. This is equity evidence; it does not validate our BTC parameters. [Author manuscript](https://mysimon.rochester.edu/novy-marx/research/ToAatTC.pdf).
- Deprez and Frömmel, *Are simple technical trading rules profitable in bitcoin markets?*, IREF (2024), appendix B and sections 5–6: tests price-band filters, costs, multiple-testing controls and out-of-sample performance. Higher turnover is more vulnerable to costs; results do not imply every technical rule is profitable. [University manuscript](https://backoffice.biblio.ugent.be/download/01HY3C3S169G1N6QNYR55NZMFB/01HY60XZGZYHNQ6188MSVJT0SG).

Our inference from these studies is to test a cost-scaled band around existing signals. The studies do not prescribe 131 basis points, and a signal band does not guarantee that a future trade will cover its costs.

## Frozen implementation

With fee fraction f = 0.006 and adverse slippage fraction s = 0.0005 on each side, reference-price growth needed to break even on one purchase and sale is `(1+s)*(1+f)/((1-s)*(1-f)) - 1`, or 1.3085013%. Round upward to **131 basis points (1.31%)**. These are the existing paper scenario assumptions, not a verified personal Coinbase fee tier. Changing an account cost model requires explicitly revisiting the profile; the config is not silently recalibrated.

Use `configs/cost_aware_policies.toml` with all original windows and z-score settings:

- Trend: enter above slow average × 1.0131; exit when fast average is at or below slow average × 0.9869; retain previous intent inside the band.
- Mean reversion: retain the original two-standard-deviation entry and recovery exit; also require distance from current close back to prior mean to be at least 1.31% before increasing intent. If this hurdle fails, retain prior intent. This does not assume the mean will be reached.
- Breakout: enter above the prior entry channel high × 1.0131; exit below the prior exit channel low × 0.9869; retain prior intent otherwise.

The filter is fixed, not another searched mutation parameter. Parameter mutations inherit it. Zero-filter policies retain their original specifications, identifiers, decisions and replay compatibility. Nonzero policies use implementation tag `baseline-cost-filter-v2`.

## Matched comparison

Run the original and refined profiles with the same `configs/experiment.toml`, `configs/paper_account.toml` and `data/btc-usd-hourly-v2`. This comparison uses **parameter mutation**, without model calls; the existing AI experiments remain separate. Both profiles get all four conditions, two allocation rules, three paired seeds, the same 337-hour common warmup, 168-hour rounds, admission rule, chronological windows, one-hour execution delay, gap handling and capital constraints. No costs, allocator grants or ownership accounting are relaxed.

Only 2022–2024 training data are used. The previously specified 2025 validation and 2026 test sets remain unopened for evaluation. Do not search additional bands after seeing these results or call training gains independent confirmation. Persist both full runs and audit their outputs independently.

Report return, costs, turnover, drawdown, holding times and gross price P&L, plus paired seed differences for every condition and both allocators. Report losses and missed upside as well as improvements. Seeds share one market path and are not independent market samples.

The professor's empirical-game analysis, unilateral deviations, proportional/uniform rationing, replicator shares and forward shadow-trading emphasis remain in place. [Research protocol](RESEARCH_PROTOCOL.md) and [evolution protocol](EVOLUTION_PROTOCOL.md) define them. The revision remains a training-stage hypothesis until a frozen forward shadow study is completed; no live-money deployment is part of this change.
