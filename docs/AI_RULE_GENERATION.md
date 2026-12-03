# Improving Sol's rule proposals

ECE-GY 6263 Game Theory. Pilot specified before generation. Compare the first 12 consecutive weekly rounds of the 2022–2024 training replay using identical filtered policies, paired seeds, both allocation rules, all four conditions and the existing Sol cost-aware admission formula. Use the earlier run's recorded proposals for the original generator and request one fresh GPT-6.2 Sol proposal per eligible week with the revised generator. Keep all attempts. Compare activity in both screening weeks, admissions, and subsequent after-cost account results. This small pilot tests the generation mechanism. Forward shadow trading remains the primary evaluation.

The revision draws on [FunSearch](https://www.nature.com/articles/s41586-023-06924-6), which uses evaluated examples and diversity in program search, and [AlphaAgent](https://arxiv.org/abs/2502.16789), which addresses redundant financial expressions and complexity. Our adaptation measures agreement in actual hourly BTC/cash decisions between recent proposals and active incumbents. Sol also receives per-week percentiles of historically observed returns at four horizons to calibrate entry thresholds. Percentiles describe marginal past values and do not establish predictive power. The proposal's [opponent-mixture evaluation](https://arxiv.org/abs/1711.00832) still determines payoffs and admission. Only the first two screening windows contribute market observations to each prompt. The professor's suggested [survey by Wellman, Tuyls and Greenwald](https://doi.org/10.1613/jair.1.16146) motivates comparing strategies against the same opponent population. Each round records payoffs against other strategies, the gain from switching strategy, and how strategy shares evolve.

## What happened to the original 120 rules

Each proposal faced six simulated accounts on the same Bitcoin prices (three seeds and two ways of allocating scarce capital). Count each rule once. To reach the next row, the rule must satisfy every preceding test in at least one *same* account.

| Test | Distinct rules remaining |
| --- | ---: |
| Valid proposal | 120 |
| Beat that account's comparison strategy in each of the two screening weeks | 10 |
| Average screening advantage also cleared the switching-cost hurdle | 9 |
| Beat that comparison strategy by the required margin again in the hidden third week | 1 |
| Passed all admission checks | 1 |

The comparison strategy is the active incumbent with the highest mean screening payoff against that account's opponent mix. The required advantage after modeled trading costs is about 0.83 percentage points of initial seat funding, including a reserve for switching. “Rebound after a multiday decline” passed in all six accounts and subsequently received 390 simulated fills. In the first account listed for that rule, its screening advantage averaged 1.80 points and its hidden-week advantage was 2.55 points. Across the full historical replay, the AI condition returned −1.89% under proportional allocation and −1.96% under uniform allocation. Selection among the original three strategies returned +1.25% under each. Passing a three-week screen did not ensure better later performance. [Original experiment](AI_FILTERED_RESULTS.md)

Replaying every proposal's hourly decisions showed that 111 of 120 requested Bitcoin in both screening weeks. All 120 requested it at least once, and only one exactly matched a comparison strategy's long/cash decisions across both weeks. Those decisions describe intended exposure, even when the shared pool limited a fill. Eighty-five of the 120 failed to show even a positive *average* screening advantage in any account. The main problems were weak performance against the existing strategy and failure to repeat a promising result in the hidden week. Inactivity and exact copies explain little of the rejection count.

## Matched 12-week pilot

The paper accounts ran from February 5 through April 30, 2022 UTC. The earlier generator used its 12 recorded requests. The revised generator used 12 fresh GPT-6.2 Sol requests through Codex. Each account started with $10,000. Returns include fees and slippage and average the three seeds on the same Bitcoin price history.

| Measure | Earlier Sol | Revised Sol |
| --- | ---: | ---: |
| Valid rules | 12 | 12 |
| Rules requesting Bitcoin in both screening weeks | 12 | 11 |
| Beat the comparison strategy in both screening weeks | 2 | 1 |
| Also cleared the average switching-cost hurdle | 2 | 1 |
| Passed every admission check | 0 | 0 |
| Fills from an admitted AI rule | 0 | 0 |
| After-cost account return, proportional allocation | -26.87% | -26.87% |
| After-cost account return, uniform allocation | -26.87% | -26.87% |

The three control conditions produced identical decisions, fills, and hourly balances in both runs. Both ledgers passed independent reconciliation. Replaying the revised requests made zero model calls and reproduced all six output files byte for byte. The recorded counts and run fingerprints are in the [pilot receipt](AI_RULE_GENERATION_RECEIPT.json).

The extra feedback changed what Sol proposed. For example, it noticed that an earlier rule had stayed in cash during the second screening week and proposed buying a short rebound during a larger selloff. The 12-week results give no evidence that this change helped accounts earn more. Both generators admitted zero rules, so the accounts continued trading the three starting strategies.

Keep the earlier generator as the default. The next research question is whether showing the model how the *same idea* fared across several older rising, falling and sideways periods helps it propose rules that hold up in the hidden week. Define the periods using data available at each decision and set the comparison before generating proposals. The primary evaluation remains forward shadow trading on incoming prices with simulated money.

## Reproduction

Use the setup in the project README. To rerun the revised pilot, use a fresh output directory. The first command requests fresh proposals through the signed-in Codex CLI. The second reconstructs hourly signals from saved proposals and the verified training data.

```sh
python -m trading_game experiment-run --experiment configs/experiment-sol-behavioral.toml --policies configs/cost_aware_policies.toml --max-rounds 12 --output results/sol-behavioral-pilot
PYTHONPATH=. python scripts/diagnose_proposals.py results/sol-behavioral-pilot --output results/sol-behavioral-diagnosis.json
```
