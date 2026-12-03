# AI-generated trading rules

ECE-GY 6263 Game Theory. All money is simulated. This extends the proposal's
selection-plus-mutation condition; the other three conditions are unchanged.
It starts with the submitted trend-following, mean-reversion and breakout policies.

This page preserves the original Luna protocol. The separately declared
[GPT-6.2 Sol revision](AI_SOL_PROTOCOL.md) adds cost and failure feedback and a
stricter admission gate; use `configs/experiment-codex-sol.toml` for that experiment.

## What happens each week

1. Replay the same three past weekly windows used by the existing evaluator.
2. Ask Codex for **one new strategy**, shared across the six mutation accounts.
   The prompt contains normalized daily summaries and current strategy scores
   from the first two windows, plus recent proposed definitions. It excludes the
   third admission window, absolute prices, dates and the asset name.
3. Validate the generated rule and evaluate it under each account's own capital
   allocation rule and fixed opponent mixture. A proposal is not a trade.
4. Compare it with the best incumbent on the screening windows, rather than a
   randomly selected parent. Require the existing improvement, later-window
   nonnegative net payoff and drawdown checks. No thresholds were relaxed.
5. Admit qualifying rules with a 5% population share. At the six-member limit,
   retire the weakest incumbent by screening payoff, renormalize the remaining
   shares to 95%, and keep proposing in later weeks. Ties use policy ID.
6. Continue hourly paper trading with delayed execution, fees, slippage, shared
   capital limits and the same account balances. A retired owner's existing
   position is liquidated only when its seat actually changes, with costs.

One common proposal per round keeps generation costs bounded and provides the
same candidate to both allocation rules. Admission and selection remain separate
for each account. Random seeds describe seat-sampling variation on one price path;
they are not independent AI searches or independent market samples.

## What the AI can invent

The model writes a small JSON rule definition, not unrestricted Python. It can
combine momentum, moving-average comparisons, price deviations, prior trading
ranges, volatility and volume into new entry and exit logic. Each side permits
up to three alternative groups, with up to three required conditions per group.
Lookbacks are 2–336 hours; requests are half, three quarters or all of a capped
seat request. Exit takes priority and otherwise the rule preserves prior intent.
Indicator formulas, zero-denominator behavior and threshold bounds are specified
in `trading_game/rule_policy.py` and the saved generation prompt.

This supports new combinations and decision rules beyond the original parameter
grids. It does not invent new mathematical indicators, read news, change execution
code or submit exchange orders. The interpreter validates every rule and uses only
closed, continuous historical candles. Reordered conditions, duplicate predicates
and renamed rules are not new policy identities.

## Codex usage

Use `configs/experiment-codex.toml`. The initial choice is **GPT-6 Luna**, low
reasoning, default Standard speed, through the installed `codex exec` CLI and
the user's ChatGPT sign-in. There is no OpenAI Platform key or API billing fallback.
The model can be changed to `gpt-6.1-sol` or `gpt-6.2-sol` in a new configuration
and run. Never change a frozen forward study's configuration in place.

As checked on December 1, 2026, official Codex credit rates list both Sol models
at 50 input / 2.5 cached input / 250 output credits per million tokens, and Luna
at 2.5 / 0.25 / 12.5. Included subscription usage is task-dependent; these rates
do not predict the exact number of included calls. Existing plan limits and
account credit settings still apply. Trading PnL does not subtract a dollar value
for Codex usage; token usage is recorded separately.

The CLI runs in an empty temporary working directory with read-only sandboxing,
user configuration ignored, shell/apps/plugins/web/memory disabled and a JSON
output schema. Unexpected tool use invalidates the proposal. The program does
not read, copy or commit sign-in tokens. Each collaborator signs in separately
on their own machine; installing or transferring this repository does not share
the owner's subscription credentials.

The default cap is **160 attempted calls per run**, at most one per weekly round,
with a 120-second call timeout and no automatic retries. A full 2022–2024 run
fits within this cap. Failed calls, exhausted allowance, invalid rules, duplicates
and budget exhaustion leave existing strategies trading. The model is never
silently switched to a more expensive one. Authentication or model availability
failures are recorded rather than fixed by spending through another route.

## Run and reproduce

Check `codex login status` on the machine that will generate proposals. It should
say that it is logged in using ChatGPT. Then, from the repository:

```sh
uv run --locked trading-game experiment-plan --experiment configs/experiment-codex.toml
uv run --locked trading-game experiment-run --experiment configs/experiment-codex.toml --output results/ai-training-v1
uv run --locked python scripts/audit_experiment.py results/ai-training-v1
```

Add `--max-rounds 4` for a short development check. The run processes **training
data only**. Each account stays funded continuously through the replay, including
data gaps. The original parameter-only generator remains available through
`configs/experiment.toml` for comparison with earlier results.

Every attempted generation has a receipt under `proposals/`: exact prompt,
schema, model/settings, screening cutoff, actual request time, response, hashes,
usage and status. Save these together with the run; model output itself is not
guaranteed deterministic. Reproduce an experiment without new Codex calls:

```sh
uv run --locked trading-game experiment-run --experiment configs/experiment-codex.toml --replay-proposals results/ai-training-v1/proposals --output results/ai-replay-v1
```

The replay fails if an exact matching recorded request is missing. It never
falls back to live generation. Match any original `--max-rounds` bound as well.
An interrupted generation receipt is not automatically retried. Don't delete
unsuccessful proposals or change thresholds to make the record look better.

The same generator is connected to `experiment-forward-init` and
`experiment-forward-step` when initialized with the Codex configuration. Forward
decisions are timed after computation, and missed observations do not get
backdated trades. The Mac mini transfer and scheduled study activation remain
separate unfinished deployment work; the existing installer schedules collection
only. No background trading study is activated by running historical experiments.

## Research basis and limits

- [AlgoEvolve (2026)](https://arxiv.org/abs/2606.26173) studies LLM-generated,
  evaluated and iteratively improved trading programs. It motivates a continuing
  propose/evaluate loop; we do not reproduce its unrestricted Python generator or
  prompt meta-evolution, and its reported results are not evidence for this system.
- [AlphaForgeBench (2026)](https://arxiv.org/abs/2602.18481) motivates separating
  model-authored strategy definitions from deterministic execution, rather than
  asking a language model for every trading action.
- The existing empirical-game, replicator, allocator and matched-cost methods in
  [the evolution protocol](EVOLUTION_PROTOCOL.md) remain in place.
- [Codex non-interactive mode](https://developers.openai.com/codex/noninteractive),
  [authentication](https://developers.openai.com/codex/auth) and
  [pricing](https://learn.chatgpt.com/docs/pricing) document the local integration.

These are initial implementation choices, not tuned parameters or proof of profit.
Repeated historical screening can overfit. Modern models may have learned about
2022–2024 prices during pretraining; hiding dates and asset names cannot prove
that the history is unseen. Historical results are therefore development evidence.
The primary performance evaluation remains a new, frozen forward shadow-trading
window, with all four conditions observed together. Validation and final test
periods stay reserved.
