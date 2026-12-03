# AI-generated strategy training results

**Paper money only. This is a 2022–2024 training replay, not a live or forward profit result.**

This original Luna result is preserved. See the separately declared
[Sol and cost-aware admission comparison](AI_SOL_RESULTS.md) for the later revision.

The run scored 2022-02-05T01:00:00+00:00 through 2025-01-01T00:00:00+00:00 after initial warmup: 25,460 hourly observations, 152 weekly population rounds and 24 accounts. The 3 missing training hours remained gaps.

## Did the agents create new strategies?

Yes. 147 Codex calls using GPT-6 Luna produced 144 valid proposals with 144 distinct rule definitions. These received 864 per-account admission evaluations. 7 distinct AI rules were admitted (42 account-level admissions), and 6 generated rules actually traded, producing 12,352 modeled fills.

Three model responses failed rule validation and were rejected. Existing agents
kept trading; no automatic retry or more expensive model was used.

There were 24 account-level replacements after the six-member library filled. Account cash, holdings and lifetime strategy attribution stayed continuous; switching paid exit and entry costs. Rules kept being proposed after capacity was reached. A shared weekly proposal was evaluated separately under each allocator and seed.

Admitted model-provided names (labels describe hypotheses, not demonstrated effects):

- Quiet Pullback Recovery (`generated_rule-454562b7b196963e`).
- Quiet Pullback Reset (`generated_rule-6a43b63c4f8eca07`).
- Volume-confirmed pullback (`generated_rule-6b1cd994f18bc4b4`).
- Quiet Pullback Reclaim (`generated_rule-9f197b77230eb3f0`).
- Quiet trend pullback (`generated_rule-a9ef574ea747fd1a`).
- Quiet breakout retest (`generated_rule-bd690d4ae555d651`).
- Pullback stabilization (`generated_rule-e76c609decdef71c`).

## Returns after trading costs

Each row is the mean of three independently funded $10,000 paper accounts with paired random seeds on the same market path. Seeds are not independent market samples.

| Allocation | Condition | Net return | Ending balance | Fees | Max drawdown |
| --- | --- | ---: | ---: | ---: | ---: |
| proportional | Fixed agents | -79.91% | $2,008.63 | $6,910.67 | 80.75% |
| proportional | Fixed mixture | -79.51% | $2,048.57 | $6,613.12 | 80.17% |
| proportional | Selection only | -33.95% | $6,604.66 | $5,811.72 | 46.77% |
| proportional | Selection + AI rules | -48.05% | $5,195.00 | $7,229.31 | 55.36% |
| uniform | Fixed agents | -79.91% | $2,008.63 | $6,910.67 | 80.75% |
| uniform | Fixed mixture | -79.51% | $2,048.57 | $6,613.12 | 80.17% |
| uniform | Selection only | -33.95% | $6,604.66 | $5,811.72 | 46.77% |
| uniform | Selection + AI rules | -45.89% | $5,411.25 | $7,095.48 | 54.81% |

| Benchmark | Net return |
| --- | ---: |
| cash | 0.00% |
| buy_hold_full | 124.59% |
| buy_hold_initial_cap | 99.67% |

Buy-and-hold pays modeled entry costs and then holds; it does not apply ongoing exposure caps. Cash earns no interest. Terminal BTC is marked, not sold for free.

![Daily mean paper-account balances](AI_TRAINING_EQUITY.png)

The net-return difference between AI mutation and selection alone is:

- proportional: -14.10 percentage points on average; paired-seed differences -1.74, -18.80, -21.75 points.
- uniform: -11.93 percentage points on average; paired-seed differences +2.53, -18.79, -19.54 points.

These are descriptive results from one historical path, not a significance test or evidence that professor feedback caused a gain. The generator, best-incumbent comparison and replacement behavior are a declared new experimental mode. Modern model pretraining may overlap these dates; anonymized prompts do not establish unseen performance. Forward shadow trading remains primary, and validation/test data stay reserved.

## Verification and reproduction

The independent ledger audit verified 61,018 fills, 611,040 account marks, 1,911 policy switches and all 42 admissions. It checked balances, fees, slippage, capital limits, fill timing, ownership and proposal cutoffs.

The four-week live-generation check replayed every output hash exactly using saved proposals and no model calls. The prior parameter-only check reproduced its account summaries and trading ledgers; minor diagnostic floating-point differences did not affect trades.

Full settings, source/data fingerprints, model usage and audit counts are saved in [AI_TRAINING_RECEIPT.json](AI_TRAINING_RECEIPT.json). Detailed receipts, trades and equity remain in the ignored local run directory. See [the AI protocol](AI_STRATEGY_PROTOCOL.md) for assumptions, research references and commands.

The full simulation's source hashes match implementation commit `e40971e`.
Subsequent changes add an explicit ChatGPT login check, canonicalize negative-zero
thresholds and clarify the CLI plan output; they do not change these trading
results. The final code passes 173 tests and reproduces the four-week proposal
replay's output hashes exactly.

No real money, private exchange connection, Mac mini service or primary forward study was activated.
