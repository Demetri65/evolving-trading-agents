# Four-condition development experiment

ECE-GY 6263 Game Theory. Paper money only; training history, not forward evidence.

Scored from 2022-02-05T01:00:00Z to 2022-03-05T01:00:00Z. 4 population rounds.
Evaluated 24 candidates; admitted 2.

Each row averages equally funded accounts across random seeds on the same price path.

| Allocation | Condition | Mean net return | Mean max drawdown | Mean turnover |
| --- | --- | ---: | ---: | ---: |
| proportional | fixed_agents | -15.90% | 19.40% | 24.74x |
| proportional | fixed_mixture | -9.90% | 14.70% | 15.47x |
| proportional | selection_only | -8.21% | 14.15% | 13.77x |
| proportional | selection_mutation | -8.55% | 14.18% | 13.64x |
| uniform | fixed_agents | -15.90% | 19.40% | 24.74x |
| uniform | fixed_mixture | -9.90% | 14.70% | 15.47x |
| uniform | selection_only | -8.21% | 14.15% | 13.77x |
| uniform | selection_mutation | -8.55% | 14.18% | 13.64x |

| Benchmark | Net return |
| --- | ---: |
| cash | 0.00% |
| buy_hold_full | -6.75% |
| buy_hold_initial_cap | -5.40% |

Buy-and-hold pays entry costs but does not enforce ongoing exposure caps.
Cash earns no interest. Terminal BTC is marked, not sold for free.

These seed repetitions are not independent market histories. Mutation admission is historical screening, not proof of future profit.
Do not choose a winner from this development run or expose the reserved test data.

The independent audit reconstructed 10,468 fills, 16,128 account marks and 84 seat changes. Separate-process runs produced identical saved outputs. The two admissions were the same distinct variant under the two allocation rules: a trend slow lookback changed from 168 to 336 hours. All traded requests remained zero/full, so the two allocation rules produced identical results in this check. This does not establish their equivalence for fractional demand.

See [verification receipt](EVOLUTION_SMOKE.json) for settings, fingerprints, admission evidence and paired-seed comparisons. The full training period and the primary forward study have not been completed by this bounded check.
