# Full training comparison with older market examples

ECE-GY 6263 Game Theory. On the full 2022–2024 training history, Sol with older examples improved on the current Sol by 1.02 percentage points under proportional allocation and 0.93 under uniform allocation. It still lost simulated money under both. Selection among the three starting strategies earned 1.25%.

## Comparison fixed before reviewing the full results

Compare the [market-example generator](AI_REGIME_EXAMPLES.md) with the [current cost-aware Sol generator](AI_FILTERED_RESULTS.md) on the entire 2022–2024 training history. Compare mean after-cost return separately under proportional and uniform allocation and show all three paired seed results. Report selection alone, costs, drawdowns and whether generated policies actually traded. Record failed proposal attempts alongside successes. An improvement on these already explored prices is historical development evidence. Forward shadow trading remains the primary evaluation.

Use the same three starting policies, the four experimental conditions, both capital-allocation rules, the population update and admission tests, and the limits on spot exposure. Use GPT-6.2 Sol through the Codex login. Generate one fresh proposal for each eligible round, including the first 12. The pilot receipts in iCloud could not be retrieved at launch, so this is an independent full run. The restored training CSV matched the current generator's archived SHA-256 before launch. Fresh proposals depend on the previous rounds. The two generators have different prompts and independently sampled proposal sequences. Seeds share the same Bitcoin price history.

```sh
uv run --locked trading-game experiment-run --experiment configs/experiment-sol-regimes.toml --policies configs/cost_aware_policies.toml --output results/sol-regimes-full-2022-2024-v1
```

## After-cost results

Returns average three $10,000 paper accounts for each allocation rule. Both versions faced the same hours and the same costs. All three control conditions had identical order decisions, executions and hourly balances across versions.

| Condition | Proportional | Uniform |
| --- | ---: | ---: |
| Fixed agents | -78.58% | -78.58% |
| Fixed mixture | -77.46% | -77.46% |
| Selection only | +1.25% | +1.25% |
| Current cost-aware Sol | -1.89% | -1.96% |
| Sol with older examples | -0.87% | -1.03% |

| Allocation | New minus current return | New minus selection only | Current → new fees and slippage | Current → new maximum drawdown |
| --- | ---: | ---: | ---: | ---: |
| Proportional | +1.02 points | -2.12 points | $3,393.94 → $3,206.73 | 41.49% → 42.60% |
| Uniform | +0.93 points | -2.27 points | $3,398.32 → $3,212.41 | 41.49% → 42.69% |

| Allocation and seed | Current Sol | Older examples | Difference |
| --- | ---: | ---: | ---: |
| Proportional · 17 | +0.27% | +2.94% | +2.67 points |
| Proportional · 29 | +2.65% | +2.98% | +0.33 points |
| Proportional · 43 | -8.60% | -8.53% | +0.08 points |
| Uniform · 17 | +0.20% | +2.73% | +2.54 points |
| Uniform · 29 | +2.65% | +2.84% | +0.19 points |
| Uniform · 43 | -8.73% | -8.66% | +0.08 points |

On an initial $10,000, the new version saved $187.21 in fees and slippage under proportional allocation and $185.90 under uniform allocation. Before those costs, its price gains were lower by $84.94 and $92.53, respectively. The lower costs explain the net improvement on the recorded trades. Account returns improved in all six paired comparisons, while the average maximum peak-to-trough loss increased to about 43%.

## Rules and verification

Across 152 scheduled rounds, 147 model calls were attempted and 147 proposals were valid (146 distinct rules). One rule qualified in all six mutation accounts and received 65 simulated fills. Sol received examples from all three market directions in 138 requests. The dates and direction of every example were checked against the training candles. The current version produced 120 valid proposals from 147 attempts, admitted one distinct rule and gave it 390 fills. The versions therefore had different numbers of valid proposals as well as different prompt feedback.

- **Daily rebound with a slower exit**. 910 positive requests across seats and accounts.

A separate replay of the first 12 rounds reproduced 48,384 recorded balances and the corresponding decisions and executions using zero new model calls. The independent audit reconciled 47,863 fills and 611,040 hourly account valuations. Cash returned +0.00%, and full BTC buy-and-hold returned +124.59%. Buy-and-hold carried different exposure. Portfolio returns include trading fees and slippage and exclude model usage.

For seed 17, the final population assigned over 99.99% to the founding breakout strategy under both allocation rules. The weekly payoff tables showed a locally stable mixed equilibrium in three of 147 evaluated weeks under proportional allocation and two under uniform allocation. These counts concern each week's estimated game. The market and population changed over time.

The [verification receipt](AI_REGIMES_FULL_RECEIPT.json) includes the paired seed results, generation records, allocation outcomes, population shares, and local game diagnostics. Historical gains or losses here describe one already studied market path. They do not establish performance on incoming prices.
