# Step 3: starting strategies and their later evolution

## What the submitted proposal says

Section 3 of the 17 October 2026 proposal states: “The population starts with trend-following, mean-reversion, and breakout policies.” It then compares “fixed agents, a fixed policy mixture, selection-only evolution, and selection with evaluated strategy mutation.” Week 1 includes the exchange feed and policy baselines; selection and mutation appear in weeks 3–4.

The three initial policy families are therefore specified before evolution begins. A policy is the rule an agent uses to request exposure. Autonomous execution of that rule does not mean it writes its own source code. Later, selection changes which existing policies are used, while mutation proposes changed policies that must be evaluated before admission. The proposal cites LLM-agent research as design context but does not require an LLM to invent the starting strategies, and it does not settle the mutation mechanism.

This step implements reproducible seed policies and their common decision interface. Their immutable parameter records and content-based identifiers support later candidate versions. Training, tuning, selection, mutation, opponent-conditioned adaptation and admission are still separate work. A candidate version is not admitted merely because its parameters are syntactically valid.

## Starting settings and research basis

[Deprez and Frömmel (2024)](https://biblio.ugent.be/publication/01HY3C3S169G1N6QNYR55NZMFB) study Bitcoin technical rules across daily and intraday data, incorporating transaction costs, selection bias controls and out-of-sample evaluation. Their selected rule portfolios show promise, especially on risk-adjusted measures. That supports evaluating simple rules carefully; it does not establish profitability for these particular seeds. [Brock, Lakonishok and LeBaron (1992)](https://onlinelibrary.wiley.com/doi/10.1111/j.1540-6261.1992.tb04681.x) provide established moving-average and trading-range-break precedents in historical equity data, not a validation of hourly Bitcoin settings.

Mean-reversion is included because the submitted proposal commits to that family. The standardized-deviation rule below is an explicit implementation choice, not a claimed best performer or a reproduction of either paper. [FinEvo](https://arxiv.org/abs/2602.00948) motivates population-level selection and innovation; this project does not reproduce its simulated market or claim that it requires self-writing agents.

All numerical settings are **untuned seeds**, fixed before inspecting strategy profitability. One day (24 hours) and one week (168 hours) provide interpretable starting lookbacks on our hourly dataset. The two-standard-deviation entry is a simple definition of a large dip, not a normality assumption, probability estimate, or empirically optimized threshold. Cost-aware training and validation must determine whether any versions are useful. No result in this step demonstrates profit.

## Exact rules

All rules use completed hourly BTC-USD candles and emit desired long-or-cash exposure. `previous_target` is the preceding policy request, not a fill or a portfolio balance. Defaults are in `configs/baseline_policies.toml`; constructors and the config loader reject invalid combinations. Lookbacks are bounded at 8,760 hours as an implementation limit, not a research finding.

| Policy | Entry or exposure rule | Exit or persistence rule | First decision after a fresh segment |
| --- | --- | --- | --- |
| Trend-following | Mean of the latest 24 closes is strictly greater than the mean of the latest 168 closes, including the completed current candle. | Otherwise request zero BTC exposure, including an exact tie. | 168 bars |
| Mean-reversion | Current close is at least 2 population standard deviations below the mean of the **previous** 24 closes. The current candle is excluded from the reference. | Request zero once the close reaches that reference mean; between thresholds retain the previous request. With zero reference variance retain the previous request without dividing. | 25 bars |
| Breakout | Current close is strictly above the maximum high of the **previous** 168 bars. | Exit when the close is strictly below the minimum low of the previous 24 bars; otherwise retain the previous request. Equality does not trigger entry or exit. | 169 bars |

For mean-reversion, `z = (current_close - prior_mean) / prior_population_standard_deviation`. Entry uses `z <= -entry_z`; exit uses `z >= exit_z`. Defaults are `entry_z = 2.0`, `exit_z = 0.0`. The variance denominator is the lookback length, not length minus one. For breakout, both channel boundaries exclude the current candle, avoiding the impossible condition of a close exceeding its own high.

## Exposure requests, timing, and gaps

- `target_fraction = 0` requests no BTC exposure. `1` requests the maximum normalized BTC exposure; the shared allocator will determine the permitted monetary amount. These are desired totals, not “buy another amount” instructions. Intermediate prior requests can be retained.
- The two agents may both request exposure. These seed policies do not grant capital, reserve money, enforce account-level limits, submit orders or promise fills. Denominators, dollar limits, conflict resolution, portfolio accounting and fee/slippage assumptions belong to the allocator/execution step.
- `target_fraction = None` means no decision because data is missing, stale or still warming up. It is different from an exit request. The execution engine must explicitly handle existing positions during such intervals; this preview neither liquidates them nor resets account wealth.
- Policies reject unfinished/future bars, non-hourly timestamps, duplicate or reversed timestamps, noncontiguous history and invalid prices. History is stale when a full hour has passed since its latest candle became complete.
- The offline preview decides at `bar_start + 3600`. That is an information boundary, not an executable fill price. A later simulator must trade after the information becomes observable and charge costs; it cannot earn the just-completed candle's return using that candle's signal.
- For live/shadow use, a feed adapter must also enforce actual receipt times from the collector. Merely having a historical closing timestamp does not prove the candle was available then. The live adapter is not implemented here.
- Each continuous segment starts with empty lookback history and zero prior *intent*. All policy warmups restart. No rolling calculation or state crosses a missing hour. This does not imply a free portfolio reset or an executable exit at a known future gap.
- The seeds have different warmup lengths. Before comparing profits, the evaluation engine must choose a common eligible observation period, at least the maximum required warmup for the compared policies, and treat boundaries consistently for all conditions and benchmarks.

## Run and inspect

```sh
uv run --locked trading-game strategy-plan
uv run --locked trading-game strategy-preview
```

The preview always uses `train`, with no validation/test option. Its dataset loader checks snapshot integrity across all files, but policy evaluation receives training candles only. It writes one CSV per family and a manifest in `results/baseline-preview-v1/`, which is ignored by Git. Repeating a run requires a new `--output` directory. The saved manifest includes the policy definitions/identifiers, copied config fingerprint, code fingerprints, training-data fingerprint, row counts and output fingerprints. A partial failure is marked `failed`.

Each row includes segment ID, source candle start, decision time, readiness, target fraction and a reason. An empty target is no decision, not cash. Request-change counts are a debugging check, not executed trade counts, turnover, wins or returns. The command neither optimizes parameters nor calculates strategy performance.

While the data PR remains open, this work uses `strategies/initial-policy-families` on top of `data/btc-usd-history-splits`; review and merge the data work first. Teammates can check out the strategy branch to try these commands before merge. The Mac mini collector remains deferred and is independent of these offline previews.

## Verification on 30 November 2026

All 76 tests pass locally, including hand-calculated signals, entry/exit boundary behavior, immutable definitions, invalid parameters, warmup versus exit, stale/future data, gaps, reproducibility, and future-price perturbation checks. A preview on the verified training split processed all 26,301 actual candles across its two continuous segments:

| Policy | Ready rows | Warmup rows | Request changes, not trades |
| --- | ---: | ---: | ---: |
| Trend-following | 25,967 | 334 | 236 |
| Mean-reversion | 26,253 | 48 | 976 |
| Breakout | 25,965 | 336 | 158 |

These are implementation checks only. No policies were scored on validation/test data, no parameters were fitted, and no portfolio returns or evolutionary results were produced.
