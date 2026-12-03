# GPT-6.2 Sol with cost-filtered initial strategies

ECE-GY 6263 Game Theory. Declared before running this experiment. All trading money is simulated.

## Question and frozen design

Does AI-generated strategy mutation add value after the initial population's trading-cost problem is reduced? Run the existing Sol protocol with `configs/cost_aware_policies.toml`, preserving all three submitted families, two active seats, shared capped BTC-USD spot capital, four conditions, both allocation mechanisms, and the professor's payoff, deviation and replicator diagnostics. Forward shadow trading remains the primary evaluation and is not activated by this historical run.

Use `configs/experiment-codex-sol.toml` unchanged: GPT-6.2 Sol, medium reasoning, standard default speed, existing ChatGPT-authenticated Codex, at most 160 CLI attempts, one common proposal per eligible week, 180-second timeout, no automatic outer retries or alternate-model/API-key fallback. Preserve the current prompt, bounded rule language, cost-aware feedback and admission checks. Do not add tools or arbitrary code execution to rule generation.

The initial trend, mean-reversion and breakout rules use the previously declared 131-basis-point cost filter. Sol sees their specifications and first-two-window net payoff, costs, turnover and activity. It can invent combinations in the existing bounded feature language; a universal 1.31% filter is **not** silently imposed on every generated feature, since features have different units. Existing cost guidance and the admission hurdle apply to every proposed rule. The later third window remains hidden from generation. Failed/rejected proposals leave the admitted population trading.

All runs use the same training snapshot, 2022–2024 chronology, 337-hour common warmup, three past weekly evaluation windows, 168-hour rounds, seeds 17/29/43, costs, execution delay, capital constraints and gap segmentation. The 2025 validation and 2026 test remain reserved. Do not tune rules, prompts, thresholds or the filter after observing this run's results.

## Comparisons declared in advance

1. **Primary historical comparison:** new Sol selection-plus-mutation versus the selection-only condition in the same run. All four conditions run together in 24 separate, equally funded paper accounts. Exact control-path agreement with the completed cost-filtered parameter run is required.
2. **Parameter control with the same cost-aware admission formula:** run `configs/experiment-cost-aware-parameters.toml` with the same filtered policies. It differs from the Sol configuration only in `mutation_mode`, with no model calls. Existing parameter mode retains its parent-selection and population-cap behavior; AI mode compares against the best incumbent and can replace a weak member at capacity. Thus this compares complete mutation procedures, not an isolated causal effect of model generation alone.
3. **Previously completed parameter control:** retain the original-admission filtered result (+1.25% selection only, +2.28% selection plus parameter mutation) and identify its admission difference explicitly.
4. **Earlier Sol run:** compare with `results/codex-sol-training-2022-2024-v2`, which uses the original unfiltered starting policies. This is a fresh adaptive Sol run with different historical feedback and stochastic proposals, not a fixed-candidate causal ablation of the filter.

Report every condition and both allocators, per-seed net returns, fees/slippage, turnover, drawdown, cash/BTC benchmarks, proposal failures, unique admitted and actually traded rules, replacement counts and observed generation usage. Do not count shared-market seeds as independent market samples. Include unsuccessful outcomes and distinguish better net returns from better empirical-game diagnostics.

## Execution and verification

```sh
uv run --locked trading-game experiment-run --experiment configs/experiment-codex-sol.toml --policies configs/cost_aware_policies.toml --output results/codex-sol-filtered-training-2022-2024-v3
uv run --locked trading-game experiment-run --experiment configs/experiment-cost-aware-parameters.toml --policies configs/cost_aware_policies.toml --output results/parameter-filtered-cost-gate-training-2022-2024-v3
```

Keep original runs and every new proposal receipt. Independently audit both completed ledgers and admission decisions. Verify exact decision/execution/equity paths for the three non-mutation controls against the prior filtered baseline. Replay the first four new Sol receipts in a frozen directory with no additional model calls and compare its saved outputs with the corresponding full-run prefix. Report the bounded replay's intentionally omitted terminal decisions.

The [baseline cost protocol](BASELINE_COST_PROTOCOL.md) gives the research basis for the initial filters; the [Sol protocol](AI_SOL_PROTOCOL.md) gives the research basis for feedback and admission. [Research protocol](RESEARCH_PROTOCOL.md) defines proportional/uniform rationing, fixed-opponent deviations and stability limits. Official [Codex model documentation](https://learn.chatgpt.com/docs/models) documents the explicit `gpt-6.2-sol` noninteractive model selection; account availability is verified by the actual run.

Historical results remain development evidence on already-used training data. Model pretraining may overlap the historical market period, despite anonymized context. Trading P&L excludes Codex usage costs, and incomplete usage receipts are not a complete billing estimate. No private Coinbase connection, real orders or Mac mini service will be enabled.
