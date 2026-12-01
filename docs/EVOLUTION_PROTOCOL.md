# Four conditions and evaluated strategy mutation

**ECE-GY 6263 Game Theory · Demetri Lopez & Anshul Mangalapalli**

This implements the four conditions in section 3 of the submitted 17 October proposal. It preserves BTC-USD spot, two active seats, the three initial policy families, one finite shared capital pool per experimental account, costs, no leverage and empirical game analysis. Instructor feedback makes forward shadow trading the primary evaluation. All accounts here are simulated; there is no real-order or private-account connection.

The proposal does not fix a mutation generator, update cadence, population capacity or admission threshold. The versioned choices below make those open details testable. They are initial implementation choices, not values selected to maximize the observed result.

This document describes the original `configs/experiment.toml` parameter-mutation
condition, retained for reproducibility. The additional
[`configs/experiment-codex.toml` mode](AI_STRATEGY_PROTOCOL.md) generates new rule
combinations through Codex, uses the best screened incumbent as its comparator,
and keeps generating with evaluated replacement at capacity. Its other three
conditions, accounting, timing and admission thresholds remain the same.

## What the four conditions do

| Condition | Population and active seats |
| --- | --- |
| Fixed agents | Keep the configured trend-following/mean-reversion pair throughout. |
| Fixed mixture | Keep a uniform mixture of the three original policies; resample two seats weekly. |
| Selection only | Keep the same three policies, update their population shares using estimated payoffs and replicator dynamics, then resample two seats weekly. |
| Selection plus mutation | Use the same selection update; propose one bounded variant per week and admit it only if it passes the later-window checks, then resample two seats. |

Sampling is independent **with replacement**. Both seats may use the same policy. Population share is the probability of drawing a policy for a seat, not its fraction of the cash pool or share of the crypto market. The allocation rule determines dollar grants after policies request exposure. The fixed-agent condition uses two permanently assigned policies rather than drawing from its displayed population counts.

Default settings run all four conditions under both allocation rules and random seeds 17, 29 and 43: **24 separate paper accounts**, each starting with $10,000. They receive identical timestamps, prices, costs and coverage. Capital is shared within an account, not between experimental conditions. A single trade does not use $240,000; these are independent simulated counterfactuals.

At each round, fixed-mixture and evolving accounts use the same underlying random seat draws for a given seed. Different weights can map the same draw to different policies. Mutation uses a separate deterministic random stream, so generating a candidate cannot shift the seat-assignment randomness. A cache reuses identical past payoff calculations; no condition receives extra future information.

Each account keeps its own policy memory. All admitted members continue observing while they are off-seat. A newly admitted variant warms up from that account's available history; activity in a different condition cannot initialize or alter its remembered intent. Shared computation caches only identical calculations with the same inputs and prior intent.

## Chronology: selection, admission, then subsequent trading

The default round lasts 168 hours. Before a round, use three consecutive **already observed** one-week windows, each evaluated with a common 337-bar context. This requires 841 hours of past data initially. All policies, including shorter-lookback seeds, use the same warmup budget so future variants cannot receive extra tradable bars.

1. Estimate pairwise payoffs with both seat orderings, fresh equal funding and identical costs for each past window.
2. Use only the **first two** windows for the replicator selection update and for choosing a mutation parent. Construct the candidate without using the third window's returns.
3. Evaluate the predetermined candidate against the same fixed opponent distribution on the first two windows and the **later third window**. This local admission window is separate from the repository's reserved 2025 validation split.
4. Admit or reject the candidate, draw the next two active policies, observe available market history, and queue delayed requests. Only subsequent observations can produce their scored fills.

The round interval must be at least as long as the admission window, preventing overlap between successive admission windows. A previously admitted population therefore cannot already contain information from the current later admission window. Every round stores its information cutoff, exact windows, candidate specification, parent, changed parameter, fixed opponent weights and admission checks. Rejected candidates remain in the audit registry but never enter the population or active seats.

Past replay accounts reset to equal funding for fair fitness estimation. **The scored trading accounts never reset cash, holdings or losses at a population update.** Fitness is standardized on fixed initial funding, not inferred from how much capital a policy happened to receive in the scored account. This controls allocation bias; it does not guarantee a historical payoff estimate predicts performance at the account's current wealth.

The historical adapter reads only the `train` split. It is a development replay with chronological information controls, not previously unseen forward evidence. Parameters and methods were designed while developing on this training period. The primary study must use a new frozen forward window.

## Selection and population diagnostics

For the mean payoff table A from the two screening windows, integrate the continuous replicator equation `dx_i/dt = x_i * ((A*x)_i - x' * A * x)`. Both evolutionary conditions use the same solver and time parameter, initially 10. These are raw normalized net-return payoffs; numerical time is not calendar time. Negative payoffs work normally: less-negative performance can gain population share without becoming profitable.

The library starts with one full-request member from each submitted family and equal shares. Selection alone never changes a policy definition. No artificial exploration floor resurrects a zero share. The mutation condition can introduce a new variant with a 5% share, scaling incumbent shares by 95%. Population capacity is six; once full, selection continues but proposals stop. Incumbents are retained, not silently replaced or erased from records.

Each round saves the selection table, all three underlying window tables, population shares, best-response/deviation checks and equilibrium/local-stability diagnostics for the screening game. The later admission window has separate deviation diagnostics. Fixed agents additionally report each seat's benefit from switching against its actual fixed opponent. A stable restricted equilibrium or a favorable local deviation is not evidence of profit or an equilibrium against all trading algorithms. The fitted game changes between rounds; weekly population changes are not proof of cycles in a single stationary game.

## What a mutation can change

A candidate changes **one parameter by one adjacent grid step** while staying in its parent's family:

| Family or setting | Allowed values |
| --- | --- |
| Trend fast lookback | 6, 12, 24, 48, 72 hours |
| Trend slow lookback | 72, 168, 336 hours; fast must remain smaller |
| Mean-reversion lookback | 12, 24, 48, 72 hours |
| Mean-reversion entry threshold | 1, 1.5, 2, 2.5, 3 standard deviations |
| Mean-reversion exit threshold | 0, 0.5, 1; below entry threshold |
| Breakout entry lookback | 24, 72, 168, 336 hours |
| Breakout exit lookback | 6, 12, 24, 48, 72 hours; no longer than entry |
| Exposure-request fraction | 0.5, 0.75, 1 of the fixed per-seat cap |

For example, a trend-following parent may change its slow average from 168 to 336 hours. The system creates a versioned candidate, rather than editing the parent in place. Parameter identities use canonical decimal representations so `2.0` and `2` cannot masquerade as different strategies. Parent selection follows current population shares. Existing identical members are excluded; valid neighbors are selected reproducibly. There is one evaluated candidate per mutation account per round, not an unreported search over many candidates.

Admission requires all of these defaults:

- Mean payoff improvement over the parent on the first two windows exceeds 0.0005, or 0.05 percentage points of fixed seat funding.
- On the later admission window, expected payoff beats both the parent and the incumbent population by that margin, under unchanged opponent weights.
- Expected admission-window payoff is nonnegative after modeled costs, compared with zero-return cash.
- The maximum paired-account drawdown across the three candidate-versus-incumbent windows is at most 15%. This conservative limit includes the opponent's effects on their shared account.

These are screening rules, not statistical significance tests. The local window is short, prices are noisy, repeated trials can still overfit, and an admitted variant can subsequently lose. We do not lower thresholds or replace a losing run after inspecting its results. Changing the declared design requires a new version and output directory.

This implementation mutates parameters, not arbitrary executable code. It needs no LLM subscription or API key. The proposal cites LLM-agent work as design background but does not require a code-writing model. Adding a different candidate generator later would be a separately evaluated experimental change.

## Strategy switches, costs and attribution

Selecting a different policy for a seat does not transfer old inventory for free. At the new policy's delayed execution time, liquidate the outgoing seat's owned BTC with modeled costs, then fund the incoming policy's request subject to the existing shared budget, reserve and caps. Both legs belong to one reconciled batch. If the same policy remains in a seat, trade only the target change.

Outgoing sell costs are attributed to the outgoing strategy; incoming buy costs to the incoming strategy. The journal records policy identity on every fill and reconciles lifetime policy cash flows and holdings back to the shared account. Seat ledgers remain continuous across identities. Neither mutation nor resampling deposits new cash. Cash-reserve rules constrain purchases; they are not insurance against losses or liquidation costs.

Data gaps cancel pending requests, retain cash/BTC, restart signal warmup and apply risk limits at the next observed price. A scheduled round with insufficient continuous fitness data records a skipped fitness update and retains population weights; scheduled seat sampling still uses those weights. All accounts receive the same gap treatment. Final BTC is marked at the last observed price without a free terminal sale.

## Run and audit historical development

```sh
uv run --locked trading-game experiment-plan
uv run --locked trading-game experiment-run --max-rounds 4 --output results/four-condition-check
uv run --locked python scripts/audit_experiment.py results/four-condition-check
```

Omit `--max-rounds` to process all available training history after initial fitness warmup. A bound is labeled in the manifest and produces a development integration check, not a completed full-period study. Existing directories cannot be overwritten. Configurations and source/data/dependency fingerprints accompany outputs:

- `report.md` and `comparison.csv`: readable returns, drawdown, turnover and paired-seed comparisons.
- `equity.csv`: every scored account valuation on the common timeline.
- `events.jsonl`: decisions, allocations, strategy identities, delayed fills and benchmark entries.
- `rounds.jsonl`: population shares, payoff tables, deviations, equilibria, proposed variants and admission outcomes.
- `final_state.json`: all account/population state for inspection; rejected candidates are distinct from admitted members.

The standalone auditor imports no trading-engine code. It reconstructs fills from original training prices, verifies cost arithmetic, timing, caps, cash and BTC, checks identity changes and rejected-candidate exclusion, and reconciles cumulative fees and lifetime strategy P&L. Cash and two buy-and-hold controls share the initial decision delay; buy-and-hold pays entry costs but does not enforce ongoing exposure caps. Seed averages describe random assignment variation on one shared market path, not independent market trials or a confidence interval for future performance.

## Run the primary forward study when the Mac mini is ready

```sh
uv run --locked trading-game collect-data
uv run --locked trading-game experiment-forward-init --days 28
uv run --locked trading-game experiment-forward-step
uv run --locked trading-game experiment-forward-report
```

Initialization freezes settings, code hashes, numerical dependency versions and a prospective end time. It does not install a service. Repeat collection followed by `experiment-forward-step` approximately every five minutes on the collecting machine. The existing launchd installer still schedules collection only. Transfer and activation on the Mac mini remain deferred; no study was started as part of implementation.

All conditions see one shared history snapshot and current public quote. Learning can take time: inputs are frozen before calculation, then the quote is fetched and decisions timestamped **after** computation. Requests must still wait a full hour before a later quote can fill them. Stale quotes, late arrivals and expired decisions cannot create retrospective trades. An interruption longer than an hour cancels pending requests without resetting wealth. Quote receipt and candle-age limits follow the [forward protocol](FORWARD_PROTOCOL.md).

A SQLite transaction commits every account, population update, quote, decision, fill and restart state together. A failure rolls back all conditions, preventing unequal progress. Reports identify the last observed valuation and coverage; reaching the calendar end does not prove complete observations. Historical catch-up may supply past-only context, but never scored historical fills. The default growing collector needs 841 hours of continuous history before initial fitness is ready; the study reports a waiting phase until then. Initial funding remains cash while waiting.

The 28-day default is a configurable study window, not a power calculation. Freeze a feasible common duration before collecting primary results, report outages and retain all outcomes. No actual-versus-simulated fill comparison is available because no real orders are placed.

## Research alignment

The [first development results](EVOLUTION_RESULTS.md) and [verification receipt](EVOLUTION_SMOKE.json) record the completed four-round check, including unfavorable outcomes. The full training-period experiment and the primary forward observations remain separate work.

[Lanctot et al. (2017)](https://arxiv.org/abs/1711.00832) motivates policy-mixture evaluation and avoiding overfitting to a single opponent. Our bounded neighbor generator is not an approximate-best-response oracle, so this is not labeled PSRO. [FinEvo (2026)](https://arxiv.org/abs/2602.00948) supplies the ecological framing of selection and innovation; we do not reproduce its environment or claim our agents move Bitcoin prices. The instructor's [EGTA survey](https://www.jair.org/index.php/jair/article/download/16146/27139) informs restricted payoff/deviation analysis. See the [reference mapping](RESEARCH_REFERENCES.md) for the allocation and replicator sources and their limits.
