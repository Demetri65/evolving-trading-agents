# ECE-GY 6263 Game Theory: instructor-feedback implementation

Demetri Lopez & Anshul Mangalapalli · Fall 2026

This protocol incorporates the instructor's feedback into the submitted project. The original submitted PDF remains the submission record. The three policy families, two active seats, shared pool, four experimental conditions and spot-only/no-leverage constraints are preserved. **Forward shadow trading is now the primary evaluation.** Historical experiments support development and secondary evaluation. Real-money trading is optional, disabled and unnecessary for completing the study.

## The allocation game

At an observed execution time, let account equity be E, cash reserve R, shared exposure cap C and each seat's exposure cap L. Our default simulated values are $10,000 initial equity, R=$2,000, C=$8,000 and L=$6,000. The allocation budget is B=min(C,max(0,E−R)). Each policy uses only its own state and completed, available BTC-USD history to simultaneously request q_i in [0,1], or no new decision. Dollar demand is d_i=L*q_i. Neither policy observes the other seat's contemporaneous request before choosing its own.

If total demand is at most B, both rules grant demand. Otherwise:

- **Proportional:** g_i=B*d_i/sum(d). A larger request changes one's fraction of the pool.
- **Uniform:** g_i=min(d_i,lambda), choosing the common water level lambda so sum(g)=B. Smaller requests are met first and unused capacity is redistributed. This is not an unconditional equal split.

With requests of $3,000 and $6,000 against an $8,000 budget, proportional grants approximately $2,666.67/$5,333.33; uniform grants $3,000/$5,000. With two $6,000 requests both grant $4,000/$4,000. Raising a request can help under either rule depending on the requests and budget. Received capital is not profit, and this model has no independently observed private "true demand."

Grants determine target exposure; fee-aware execution can reduce achieved positions further. No-decision demand preserves current marked holdings subject to caps. Both rules use the same sell-before-buy execution, per-seat gross fills, fees, slippage, rounding and cash reserve. See [paper accounting](PAPER_PROTOCOL.md). Policies influence one another through scarce capital, not by moving the historical Coinbase price.

The repeated game is defined by the information history, policy pair, allocation rule and evolving shared account. A policy's episode utility is its attributed net P&L, including costs and marked unsold BTC, divided by half the common initial account cash. This denominator is fixed, not the variable grant. Account return is the average of the two normalized utilities. This is a capital-competition objective, not a claim of equal allocated risk or a pure measure of forecasting skill. Report grants, turnover and drawdown alongside utility.

## Matched empirical games

```sh
uv run --locked trading-game allocation-sweep
uv run --locked trading-game game-experiment
```

The experiment uses training data only, with no validation/test option. Each of the three submitted families has 50% and 100% request variants, giving six strategies. These variants change request size without changing the underlying signal or recursively shrinking its remembered position. They provide a minimal test of incentives to request more; they do not exhaust possible deviations.

For every calendar quarter in 2022–2024, run all 36 ordered pairs under both rules. Each quarter starts with fresh $10,000 simulated funding, common 169-bar warmup and identical costs. There are 12 windows and 864 paired-account episodes. Carry positions across missing-data gaps within an episode, cancel pending decisions and restart signal warmup. Do not bridge missing bars. A quarter reset is a deliberate independent episode design, not a free liquidation inside an account. These returns cannot be directly substituted for the original continuous three-year run.

For each window define A[i,j] as the mean of strategy i's utility in seat A against j and its utility in seat B against j in the swapped run. This removes seat-order artifacts. The pooled table equally weights windows; yearly tables expose changes across regimes. Compute half-to-full request deviations against the **same opponent**. No future price, validation return or test return enters a decision.

Record net account return, close-sampled maximum drawdown, both-sided traded notional divided by initial cash, fees, slippage and requested/granted exposure. Cash and BTC buy-and-hold start on the same eligible observation schedule. Report both full-investment buy-and-hold and a version limited at entry by the shared budget. Both buy-and-hold benchmarks then hold without ongoing cap enforcement, pay entry costs, and are marked at the end without a synthetic sale. Their risk constraints therefore differ explicitly from the rebalanced strategies.

Uncertainty uses 500 seeded, paired circular block-bootstrap draws, resampling two-quarter blocks across the complete payoff table. Whole-window resampling preserves the common market shock across cells. It measures sensitivity to observed historical windows; twelve quarters are few, regimes are nonstationary and circular blocks may join unlike years. It is not a guarantee about future returns. Bootstrap equilibrium regret evaluates the same candidate population on each resampled table; it does not quietly select a different candidate on each resample.

The manifest includes policy definitions, source/configuration/data hashes, all window payoff tables, uncertainty bands, deviations and dynamics. `episodes.json` contains each run's metrics. Existing output directories are never overwritten; failed runs are labeled failed.

## Population dynamics and equilibrium

For a population distribution x and fixed estimated payoff table A, use the continuous replicator equation:

```text
dx_i/dt = x_i * ((A*x)_i - x' * A * x)
```

A strategy's population share grows when its estimated payoff exceeds the population average. Shares describe how frequently policies are represented or sampled in a population; they are **not** the allocator's dollar grants and are not fractional extra active agents. The proposal still has two active trading seats. The implemented trajectories analyze the empirical game; the implemented weekly scheduler connects these probabilities to the two trading seats; see [Evolution protocol](EVOLUTION_PROTOCOL.md).

We enumerate supports for symmetric equilibria of the supplied finite game, check that no evaluated strategy can profitably deviate, and inspect the replicator Jacobian on the population simplex plus absent-strategy invasion rates. Degenerate games may contain continua; the solver reports representatives and a warning, not a complete list of every equilibrium. Negative payoffs are supported without adding artificial profits.

Run five initial populations: one uniform and four reproducible random starts. The solver scales the table by a positive constant to improve numerical integration. Time is therefore a **dimensionless evolutionary clock**, not hours of trading. Check local stability separately from trajectory convergence. A uniform start at the center of rock-paper-scissors stays still even though nearby paths cycle. Repeated finite-time oscillations are labeled candidates, not proofs of cycles. A nonconverged trajectory may simply need more time.

"Unilateral-deviation gain" means the benefit from switching one's policy while leaving the opponent distribution unchanged. "Restricted regret" is the best evaluated policy's payoff minus the current population's mean payoff. Small regret applies only to the supplied library and estimated table. It says nothing about untested strategies, future regimes or whether any payoff is positive.

```sh
# input.json is a square JSON payoff matrix, with row-player payoffs.
uv run --locked trading-game game-analyze --input input.json --output results/custom-game-v1
```

## Initial development results, 30 November 2026

The [saved verification receipt](RESEARCH_SMOKE.json) records 864 episodes over all 12 training quarters. A second run produced byte-identical episode results. An independent reconstruction checked payoff attribution and rebuilt every window/pooled matrix from the swapped-seat records. All 125 tests and formatting/lint checks passed locally. The public quote reader accepted one fresh BTC-USD response; no forward pilot was initialized and no real order was placed.

Both pooled six-strategy games have one detected symmetric equilibrium: full-request breakout against itself, locally asymptotically stable on the estimated table. Neither has a mixed equilibrium. All five trajectories per rule remain classified as not converged within the 200-unit numerical horizon; no cycle was established. A mathematically stable equilibrium can attract extremely slowly and does not imply profit.

For this self-pairing the equal-weight quarterly account return averages approximately **+0.093%**, with an exploratory bootstrap interval of **−5.95% to +6.57%**. That interval spans losses and gains. The yearly equilibrium changes from half-request breakout in 2022 to full-request trend-following in 2023 and 2024, under both rules. Increasing a family's request from half to full improves its pooled estimated payoff in only 3 of 18 family/opponent comparisons for each allocator. Requesting more money is therefore not automatically better in these costed episodes.

These observations support retaining both allocator conditions and checking regimes and costs. They do not justify deploying a winner, tuning on the reserved test period or claiming a profitable system. The original continuous training loss remains in [PAPER_SMOKE.json](PAPER_SMOKE.json); the quarterly-reset experiment is a different design and does not replace it.

## Primary forward evaluation and remaining study work

The [forward protocol](FORWARD_PROTOCOL.md) defines receipt-time controls and the implemented fixed-pair paper pilot. Historical catch-up is never scored as forward trading. For the full study, freeze all four conditions and their settings before starting a new common forward window:

| Condition | What changes during the scored window |
| --- | --- |
| Fixed agents | Neither active policy identity changes. |
| Fixed mixture | Two seats are sampled from a preregistered, unchanging policy distribution. |
| Selection only | Population shares change using a declared selection rule; policy definitions stay fixed. |
| Selection plus evaluated mutation | The same selection rule, with candidates evaluated on past-only development observations before admission. |

Each condition receives its own equally funded simulated shared account and the same market observations, cost model, allocator and evaluation interval. Compare both allocators with paired schedules/random seeds where applicable. Predeclare population initialization, selection cadence/strength, mutation budget/admission rule, seat-change accounting, update windows and common outage handling. Do not replace a losing run or change these settings during the scored window. Report cumulative after-cost return, drawdown, turnover, benchmark differences, deviations, population shares and data/uptime coverage. Reserve the final historical test until choices are frozen. Forward evidence takes priority over a favorable retrospective result.

The four-condition scheduler, evaluated parameter mutation and full forward adapter are now implemented in the [evolution protocol](EVOLUTION_PROTOCOL.md). The primary forward observation window has **not been started**. The original fixed-pair pilot remains an infrastructure check. A future real-money pilot would require separate explicit authorization, a very small separately chosen cap and actual execution checks; no exchange account or order endpoint is connected.
