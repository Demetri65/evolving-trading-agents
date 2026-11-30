# Step 4: shared capital, paper execution and accounting

## Scope and evidence

The submitted proposal requires two active agents to request capped exposure from a shared finite capital pool, spot trading without leverage, transaction costs and reconciled accounting. It does not specify the allocator formula, capital amounts, fee tier or order timing. This implementation makes those choices explicit for an offline paper account. It does not place real orders, access private Coinbase endpoints or activate the Mac mini collector.

[Jiang, Xu and Liang (2017)](https://arxiv.org/abs/1706.10059) provide cryptocurrency portfolio research precedent for target allocations and explicit transaction-cost modeling. [Deprez and Frömmel (2024)](https://biblio.ugent.be/publication/01HY3C3S169G1N6QNYR55NZMFB) motivate cost-aware selection and out-of-sample checks. Neither paper establishes an optimal shared allocator or validates these dollar limits and execution settings. Proportional allocation is a transparent, symmetric experimental starting rule, not a proven profit-maximizing rule.

[Coinbase's fee documentation](https://help.coinbase.com/en/coinbase/trading-and-funding/advanced-trade/advanced-trade-fees) says fees depend on product, account tier and maker/taker treatment, and directs users to their account for current rates. Therefore the configured rate is an **assumed scenario**, not a claimed exchange quote. Actual fees, spread and fill behavior must be measured or separately justified before an execution-accuracy or live-profit claim.

## Explicit initial paper configuration

| Setting | Default | Meaning |
| --- | ---: | --- |
| Initial capital | $10,000 | Fictional starting cash, not a deposit or real-money budget. |
| Shared BTC limit | $8,000 | Maximum reference-price BTC value after each rebalance. |
| Per-agent BTC limit | $6,000 | Maximum reference-price BTC value attributed to either seat. |
| Cash reserve | $2,000 | Purchases cannot consume this cash, including their costs. |
| Fee | 60 basis points = 0.60% | Applied to each modeled fill's executed notional. |
| Adverse slippage | 5 basis points = 0.05% | Buys above the reference price; sells below it. |
| Quantity increment | 0.00000001 BTC | Simulation rounding rule, not a verified current exchange product filter. |
| Execution delay | 1 hour | Minimum elapsed time after a completed-bar decision. |
| Initial seats | Trend-following; mean-reversion | One fixed pairing for integration verification, not a selected winner. |

These defaults are versioned in `configs/paper_account.toml` and have not been optimized on results. There are no fees for merely requesting capital; costs occur only for nonzero simulated fills. Cash earns no interest. Taxes, maker rebates, liquidity queues, partial exchange fills, volume-dependent impact and order-size filters are not modeled.

## Shared allocator

Both seats use one cash balance and one account equity: `cash + (agent_a_btc + agent_b_btc) * reference_price`. No second $10,000 account is created.

Each ready policy's normalized request is multiplied by the $6,000 per-agent cap. The shared available budget is `min($8,000, max(0, equity - $2,000))`. With `allocation_rule = "proportional"`, oversubscribed requests are multiplied by `budget / total_requested`. With `allocation_rule = "uniform"`, cap each demand at a common water level chosen to exhaust the budget while meeting smaller demands first. When total demand fits, grant it. No strategy name, past score or seat priority influences either rule. See [the precise game and matched comparison](RESEARCH_PROTOCOL.md).

For example, two full requests ask for $12,000 together and receive $4,000 each before costs. One full request against a zero request receives $6,000. This creates dependence on the other agent's demand while preserving symmetric treatment. Final achieved exposure may be lower than the grant because costs require additional cash and quantities round down.

A `None` request means no fresh policy decision. Its desired amount is the current attributed BTC value, capped by the same limits. A zero request asks to exit that seat's BTC exposure. Thus missing signals do not automatically liquidate holdings, but the allocator can reduce exposure when shared limits require it.

## Execution and limits

The engine sells excess owned BTC first, then computes all required purchases together. If cash above the reserve cannot cover every purchase and its fee, all buy quantities shrink by a common factor before rounding down. It never lends cash, sells unowned BTC, or favors the first seat by exhausting cash sequentially. A repeated target at an unchanged price does not buy the full amount again; only the change from current holdings is traded.

Caps apply at each rebalance's reference price. Price moves can subsequently put marked holdings above a cap; the next observed open applies the limits again, even during signal warmup. They are not a promise of continuously bounded mark-to-market exposure between observations. Fixed dollar caps do not automatically compound with profits.

Each seat's change executes separately. Moving BTC exposure from one seat to the other incurs a modeled sell and buy, even if total account BTC would be unchanged. This **gross-order execution assumption** is explicit and conservative: the model does not give agents free internal transfers. An alternative that nets orders at account level must specify attribution and be evaluated as a separate, consistently applied execution model. These modeled fills are not evidence of actual exchange fills.

For reference price `p`, buy price is `p * (1 + slippage_bps/10000)` and sell price is `p * (1 - slippage_bps/10000)`. Fee is `BTC_quantity * fill_price * fee_bps/10000`. Slippage is already embedded in the fill price; the reported slippage cost must not be subtracted from P&L again. Fees are paid on buys and sells. No lookahead clipping to that hour's eventual high/low is performed.

## Time and missing data

The training replay waits until both policies have enough history in the current segment. They receive the same completed hourly observations. If a candle starts at 10:00 and ends at 11:00, its decision is timestamped 11:00. With the one-hour delay, its earliest fill is the 12:00 bar's modeled open, plus adverse slippage. It cannot earn the 10:00–11:00 return based on that hour's completed information. The delay is an explicit coarse-data assumption, not an optimized cadence or a verified live latency.

During a gap, there are no fabricated prices, fills or decisions. When data resumes, the account retains all cash, BTC and accumulated P&L. Pending pre-gap decisions are canceled; both policies restart common warmup with fresh intent. Existing holdings may be trimmed at the first observed open to comply with limits, but there is no anticipatory exit before the gap and no reset to $10,000.

The first valuation after a three-hour gap has `elapsed_hours = 4`, rather than being mislabeled a one-hour return. The end-to-end account still includes the price change of any BTC held across that interval. Later hourly statistics must use the elapsed-time/gap metadata and a common evaluation mask. Short segments without enough warmup make no policy decisions. Terminal pending signals are not executed, and remaining BTC is marked at the final observed close without an invented terminal liquidation.

## Reconciled accounting and attribution

The ledger records each seat's BTC, fees, slippage and net cash flow. At every account mark:

```text
cash = initial_cash + sum(agent_net_cash_flows)
agent_contribution = agent_net_cash_flow + agent_BTC * mark_price
account_equity - initial_cash = sum(agent_contributions)
```

An agent contribution includes its paid costs and marked value of unsold BTC. It is not a fair skill ranking by itself: an agent receiving more capital can contribute more dollars. The implemented matched payoff experiments use fixed initial funding, identical costs/coverage and controlled opponent populations, while reporting requested and received capital. Seat-to-policy identity is fixed in this replay; changing identities and transferring attribution during evolution require explicit rules in that later milestone.

## Run, inspect and reproduce

```sh
uv run --locked trading-game paper-plan
uv run --locked trading-game paper-run
```

`paper-run` accepts `--account`, `--policies`, `--dataset` and a new `--output` directory. It deliberately exposes no validation/test split flag. The snapshot loader checks integrity, but policies only receive training rows. The run records configuration, policy identities, input/code fingerprints, allocation requests/grants/achieved exposure, simulated fills, and all account marks. Failed runs are marked `failed`; outputs are never overwritten. Generated files remain outside Git.

The Mac mini data collector remains a separate read-only market-data task. This replay is not a live/shadow feed adapter, automated order system, pairwise payoff experiment or evolutionary comparison.

## Initial verification, 30 November 2026

All **101 tests** passed locally. They cover proportional competition, seat symmetry, exact fee/slippage arithmetic, cost-aware funding, no borrowing/shorting, repeated targets, no-decision versus exit, delayed execution, risk trims, randomized account reconciliation, gap carryover, deterministic replay and unchanged earlier decisions after future-price perturbations.

The real training integration run processed **26,301 candles**, **2 continuous segments**, **3 missing hours**, **334 common-warmup rows**, **3,308 simulated fills** and **52,602 allocation rows**. An independent reconstruction from saved fills and original candles verified every cash/BTC balance, fee, slippage charge, decision delay and allocation cap. The original data still matches its frozen receipt.

The untuned trend/mean-reversion pairing ended with **$2,008.48**, a loss of **$7,991.52**, with **$7,053.51 in fees** and **$587.79 in modeled slippage**. Final BTC was zero in this particular run. Both cost totals are already included in that loss. The result is retained in [PAPER_SMOKE.json](PAPER_SMOKE.json); settings were not changed in response to it. No validation/test strategy evaluation, benchmark comparison or search for better parameters was performed. The loss is evidence that these seeds under these assumptions are not yet a profitable system.
