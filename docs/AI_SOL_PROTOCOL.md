# Cost-aware AI mutation with GPT-6.2 Sol

ECE-GY 6263 Game Theory. Declared December 1, 2026, before the revised run.
All money is simulated. This is a training experiment, not the primary forward study.

## Why revise the original experiment?

The preserved Luna training run lost 48.05% under proportional allocation and
45.89% under uniform allocation, versus 33.95% for selection alone. Per $10,000
account, AI mutation added $1,536 / $1,391 in fees plus slippage. Its realized
price P&L before those explicit costs increased by only $126 / $197. This is an
accounting decomposition of actual trades, not a zero-cost counterfactual.

About $929 / $960 of those extra costs occurred on fills at policy-owner changes.
The remainder occurred while the owner stayed the same, including normal policy
entries/exits and exposure rebalancing. Tiny rebalances are not the sole cause.
Weekly evaluation accounts start in cash, whereas the continuing experiment must
liquidate outgoing inventory when a seat changes. The old admission threshold
required only 0.05 percentage points of advantage, and a strong screening week
could offset a weak one. The model saw net scores but little failure detail.

## Frozen changes

Use `configs/experiment-codex-sol.toml`:

- **GPT-6.2 Sol, medium reasoning**, Standard default speed, existing ChatGPT/Codex
  sign-in. At most 160 calls, one common proposal per eligible weekly round,
  180-second call timeout, no automatic retries or other-model/API fallback.
  The cap counts CLI invocations; Codex may reconnect internally within one call.
- **Feedback version 2:** first-two-window net payoff, explicit costs, turnover,
  entries, exits and long-intent fraction. Show the best three and worst three
  active rules, and re-screen the three most recent proposed definitions,
  including rejected ideas. Average against the current mutation accounts'
  incumbent mixtures, with both seat orders. The prompt never evaluates or shows
  the third window, prior admission outcomes, timestamps, absolute prices or asset
  identity. No source-code execution is delegated to the model.
- **Cost-aware instructions:** distinct entry/exit thresholds, persistent signals,
  simple changes tied to observed failures, and explicit attention to round-trip
  costs and inactive rules. No new indicators or larger rule-language limits.
- **Cost-aware admission:** retain every old check, require positive child-minus-
  comparator payoff in each screening week, and require mean screening advantage
  and later admission advantage over both comparator and population to exceed
  the old margin plus one capped outgoing-sale cost. Also require later net payoff
  to cover that cost above cash. A zero-trade cash rule cannot pass this last gate
  at the configured nonzero costs. No fixed minimum trade count forces activity.

For seat cap L, fee fraction f, slippage fraction s and initial account funding E,
the outgoing-sale reserve is `L * (s + f*(1-s)) / (E/2)`. With the unchanged
$6,000 seat cap, 60 bps fee and 5 bps slippage it is **0.0077964**, or 0.77964
percentage points of normalized seat payoff. Adding the existing 0.0005 margin
gives a **0.0082964** advantage hurdle. These are payoff units, not a forecast of
the BTC price move. Evaluation already charges incoming fills; the reserve prices
one additional outgoing sale and is not charged again to the actual ledger.
It is conservative when the outgoing seat holds little BTC, and does not cover
every future switch, price drift or prove statistical significance.

## Proposal and instructor alignment

The submitted proposal begins with trend following, mean reversion and breakout.
They remain the initial population. The two seats, shared capped pool, spot-only
execution, no leverage, delayed fills, 60/5 bps cost assumptions, 5% admission
share and six-member library are unchanged. The four conditions and both
proportional and uniform allocation remain paired on the same three seeds and
2022–2024 observations. No account balance is reset by learning. These cost
assumptions are a declared scenario, not a verified personal Coinbase fee tier.
Returns include modeled trading fees and slippage. Codex subscription usage is
recorded separately and is not deducted from the paper account balances.

Replicator selection, empirical payoff tables, equilibrium diagnostics and
unilateral deviations remain as defined in [the instructor-feedback protocol](RESEARCH_PROTOCOL.md).
No allocator, base policy or execution change is bundled into this revision.
Unchanged control accounts must reproduce their prior balances and trading path.

The old Luna configuration, prompt version and receipts remain reproducible.
The model, prompt and admission rule change together, so an improved result
cannot be attributed to the model alone. Report every run, every failed proposal,
admitted versus actually traded rules, turnover, costs, drawdown and seed-level
differences. This is one predeclared revision, not a search for the best full-period
backtest. Both losing and winning runs are retained.

2025 validation and the 2026 final test remain reserved. Modern model pretraining
can overlap historical data, even with anonymized prompts. Forward shadow trading
on newly received prices remains the primary evaluation and has not been started.
There is no real-money trading, Mac mini deployment or cloud service activation.

## Research basis and limits

- [Novy-Marx and Velikov, A Taxonomy of Anomalies and Their Trading Costs](https://mysimon.rochester.edu/novy-marx/research/ToAatTC.pdf): their equity study finds that stricter entry than holding thresholds can reduce turnover and improve after-cost results. We use that principle in bounded rule generation, without transferring their stock thresholds or claiming BTC profitability.
- [Gârleanu and Pedersen, Dynamic Trading with Predictable Returns and Transaction Costs](https://w4.stern.nyu.edu/facdir/lpederse/papers/DynamicTrading.pdf): adjustment costs and signal persistence belong in trading decisions. Our reserve is a transparent engineering approximation, not their optimal-control solution.
- [Sharma and Shroff, AlgoEvolve](https://arxiv.org/html/2606.26173v1): a 2026 preprint studies strategy generation with feedback from stronger and weaker candidates and highlights inactive-rule failure. We adopt bounded diagnostic feedback; we do not reproduce its program synthesis or prompt meta-evolution, and its equity results are not evidence for this BTC system.
- [Wellman, Tuyls and Greenwald, EGTA survey](https://www.jair.org/index.php/jair/article/download/16146/27139), plus Farmer, Hofbauer–Sigmund and Cachon–Lariviere as mapped in [RESEARCH_PROTOCOL.md](RESEARCH_PROTOCOL.md): retain the shared-capital game, empirical payoff evaluation, population dynamics and allocation comparison. These methods clarify strategic behavior; none promises profit.

## Reproduction

```sh
uv sync --locked --no-editable --reinstall-package evolving-trading-agents
uv run --locked trading-game experiment-run --experiment configs/experiment-codex-sol.toml --output results/codex-sol-training-2022-2024-v2
uv run --locked python scripts/audit_experiment.py results/codex-sol-training-2022-2024-v2
```

Each run saves the exact prompt, model, reasoning, response, source/config/data
hashes and call outcomes. Exact proposal replay makes no model calls. The new
protocol gets separate output directories and never overwrites the Luna evidence.

### Secondary admission-only diagnostic

`scripts/replay_candidate_schedule.py` can re-evaluate the original Luna candidate
schedule with `cost_aware_admission = true` and the original `basic` feedback mode.
It makes no model calls, verifies the source receipts and information cutoffs,
and labels the output as a frozen-candidate ablation. Holding proposals fixed
isolates the gate's effect conditional on those historical proposals. It does
not represent what Luna would propose after seeing a different population and is
not exact prompt replay. This diagnostic is not used to retune the declared gate.

`scripts/compare_ai_runs.py OLD NEW --output PATH` verifies both completed runs'
output hashes, reconstructs costs from individual fills, and requires the three
control conditions' entire decision, execution and equity paths to match exactly.
It reports per-seed returns and separate costs at owner changes and while owners
stay the same. The ledger audit additionally checks every cost-aware admission.

The [completed comparison](AI_SOL_RESULTS.md) retains the original Luna run, the
admission-only diagnostic and the Sol run, including losses and provider failures.
