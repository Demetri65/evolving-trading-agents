# GPT-6.2 Sol and cost-aware mutation: training results

**All money is simulated. These are 2022–2024 development results, not live profits or the primary forward evaluation.**

The revision reduced the AI condition's loss by 7.90–10.06 percentage points,
but its **37.99% loss still exceeded selection alone's 33.95% loss**. It trailed
selection alone in all three paired seeds. The evidence supports better filtering
of weak candidates; it does not establish an advantage for AI-generated trading.

## Why the original AI condition did worse

The original AI population added $1,391–$1,536 in fees and slippage per $10,000 account compared with selection alone. Its realized price P&L before those costs improved by only $126–$197. Roughly $929–$960 of the extra costs occurred when changing strategy owners, which liquidates the outgoing position and funds the incoming rule. The rest occurred with the same owner, including entries/exits and dollar rebalancing. This is an accounting decomposition of realized trades, not a hypothetical zero-cost backtest.

Fresh weekly screening accounts did not charge the continuing account's outgoing inventory liquidation. A 0.05 percentage-point admission margin was small relative to that cost, and the average of two screening weeks could hide a weak week. The model also lacked detailed cost, turnover and failed-rule feedback. These observations motivate the declared changes; they do not prove every individual loss had the same cause.

## What changed

The [frozen research protocol](AI_SOL_PROTOCOL.md) specifies GPT-6.2 Sol with medium reasoning through Codex/ChatGPT authentication, detailed first-two-window feedback, guidance on distinct entry/exit thresholds, and an admission reserve for one capped outgoing sale. Candidates must improve in both screening windows and clear the higher mean and later-window hurdle. Fees, execution, starting strategies, two-seat capital game, four conditions, allocation rules, dates and seeds stayed fixed.

## Matched after-cost returns

Each result averages three $10,000 accounts with paired seat-sampling seeds on one historical market path. The comparison script verified all decisions, fills and equity marks of the three control conditions matched the original run exactly.

| Condition / diagnostic | Proportional | Uniform |
| --- | ---: | ---: |
| Fixed agents | -79.91% | -79.91% |
| Fixed mixture | -79.51% | -79.51% |
| Selection only | -33.95% | -33.95% |
| Original Luna + original admission | -48.05% | -45.89% |
| Frozen Luna proposals + stricter admission (diagnostic) | -42.54% | -41.62% |
| Sol + new feedback and stricter admission | -37.99% | -37.99% |

The frozen-Luna diagnostic makes no model calls and reuses the exact historical candidate schedule at the same availability dates. It tests admission changes conditional on those proposals; it does not simulate a fresh Luna search adapting to the changed population. It reduced losses by 5.51 / 4.27 percentage points and costs by $1,066 / $990, but still underperformed selection alone.

| Sol allocation | Ending balance | Fees + slippage | Mean maximum drawdown | Turnover |
| --- | ---: | ---: | ---: | ---: |
| proportional | $6,201.08 | $6,618.69 | 49.47% | 101.83x |
| uniform | $6,201.08 | $6,618.69 | 49.47% | 101.83x |

The improvement over original Luna came from lower trading costs, not increased
price gains: fees plus slippage fell by $1,213 / $1,068, while pre-cost marked
price P&L fell by about $207 / $278. Compared with selection alone, Sol paid about
$323 more in trading costs and earned about $81 less in marked price P&L per
account, explaining the remaining $404 ending-balance gap. These are realized-path
accounting decompositions, not zero-cost reruns or measures of forecasting skill.

Relative net returns (percentage points):

- **proportional**: Sol minus original Luna +10.06; Sol minus selection alone -4.04. Paired seeds: 17: -6.07, 29: -1.02, 43: -5.02.
- **uniform**: Sol minus original Luna +7.90; Sol minus selection alone -4.04. Paired seeds: 17: -6.07, 29: -1.02, 43: -5.02.

![Cost-aware AI comparison](AI_SOL_EQUITY.png)

Benchmarks over the same scored interval: cash 0%; full Bitcoin buy-and-hold +124.59%; initial-cap buy-and-hold +99.67%. Buy-and-hold pays entry costs but does not maintain the agents' ongoing exposure caps, so it is not risk-identical. Terminal BTC is marked rather than assumed to exit for free.

## Did Sol produce strategies that traded?

147 Codex CLI attempts requested Sol and produced 136 valid proposals with 136 distinct definitions. There were 816 per-account evaluations and 6 account-level admissions of one distinct rule. That rule produced 408 fills. There were no library-capacity replacements.

Call outcomes: codex_failed=2, proposed=136, timeout=1, unexpected_tools_or_error=8. The experiment did not resubmit failed proposals. Codex can reconnect internally within a CLI invocation. No other model or API key was used.

Two separate provider diagnostics were excluded from strategy admission and performance. One reproduced 'workspace routing discovery failed' through WebSocket/HTTPS fallback; another showed error events followed by a completed turn. The strict experiment rejected error-bearing calls, including potentially recovered responses. Original receipts do not distinguish every provider failure from other errors. This is a generation-availability limitation, not evidence that each failed attempt contained a bad trading rule. Total CLI invocations including the two diagnostics remained below 160. Recorded token usage omits failed calls without usage receipts; trading returns exclude subscription/model usage costs.

- Three-day pullback rebound (`generated_rule-b92da2c3992b9f8c`), had fills. Active in 6,384 seat-observations; 1,268 positive-exposure requests.

Names are model-provided hypothesis labels, not demonstrated causal explanations or profit claims. The common weekly proposal is evaluated separately under each account's allocation rule and opponent mixture.

Seat-observations sum across accounts and seats, not unique clock hours. A generated rule that requests cash can still affect liquidation and the other seat's capital grant even without a fill attributed to its own identity.

## Verification and limits

The run scored 25,460 hourly observations across 152 weekly rounds and 24 accounts, from 2022-02-05T01:00:00+00:00 through 2025-01-01T00:00:00+00:00. Missing data remained segment breaks. The independent ledger audit verified 48,860 fills, 611,040 marks, 1,406 owner changes and all 6 admissions.

A four-week replay using only the first four retained Sol receipts reproduced all round records, equity values and executions without model calls. Its exclusive end intentionally omits decisions beyond the bounded run. The original Luna four-week replay still reproduces every saved output hash. New feedback excludes the third window, and tests cover the cost formula, consistency rejection, failure handling and forward restart/timing.

Both full revised runs use the source fingerprint of commit `cbe8112`. Exact settings, source/data/output fingerprints, token usage, costs, per-seed results and audit counts are in [AI_SOL_RECEIPT.json](AI_SOL_RECEIPT.json). Detailed trades and model receipts remain in ignored local result folders. The original [Luna report](AI_TRAINING_RESULTS.md) is preserved.

Subsequent maintenance retains safe usage/error-event counts for rejected
completions and handles zero eligible observations with a 24-hour execution delay.
The 1-hour experiment settings and admission decisions are unchanged.
All 182 tests, lint, formatting and installed-package checks pass. On the final
code, both the Luna and Sol four-week replays reproduce every saved output hash
exactly, without additional model calls.

This is one research revision on already-used training data. Model, feedback and admission changed together, so it does not isolate a Sol-only effect. Three seeds on one price path are not independent market samples, and modern model pretraining can overlap the history. Neither profit nor generalization is established by a favorable training result. The 2025 validation and 2026 final test remain reserved; the professor's primary forward shadow-trading study has not been started. No real orders, Mac mini service or exchange credentials were activated.
