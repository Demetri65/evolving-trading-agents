# Can older examples help Sol write better Bitcoin rules?

ECE-GY 6263 Game Theory. This is a development pilot using simulated money and 2022 training prices. Forward shadow trading is the primary evaluation.

## Comparison fixed before generation

Run the first 12 consecutive rounds on the previous pilot's schedule. Compare the new GPT-6.2 Sol generator against both the current cost-aware default and the previous behavioral-feedback pilot. The comparison with behavioral feedback isolates the addition of older examples and the instructions for reading them, subject to model sampling variation. Use one fresh Sol request per eligible round. Count failures and keep every result. Judge performance by the difference in after-cost account return for each allocation rule. Report weekly coverage of the examples, valid proposals, screening successes, admissions and actual generated-rule fills. Accounts share one historical price sequence.

Before the two screening weeks, take up to 12 completed, non-overlapping seven-day periods from the training history available at that point. Above +2% from the first open to the final close counts as up, below −2% counts as down, and the rest count as sideways. This band is an experimental choice. Take the two most recent qualifying periods per category, independently of strategy performance. Skip a period if any scored or warmup hour is missing. Begin on the original schedule even when examples are scarce. The model receives only aggregate outcomes. The direction label describes a completed week and is unavailable to a trading rule.

For every selected week, replay the same three founding rules and, when available, the most recent valid generated rule. Test each against the same equally weighted three founding opponents, under both allocations and both seat orders, with the original costs, limits, and execution delay. Include the equal mixture's payoff for the same week as a point of comparison. These examples supplement the ordinary two-week screening feedback. The hidden third week and the actual population-based admission test keep their original roles. Keep fixed agents, fixed mixture, selection only, and selection plus mutation, along with the professor's payoff, deviation and population-share analysis. Validation and final test prices are reserved.

Ang and Timmermann document that financial returns and their variability can differ across market conditions. This motivates looking at a rule under several conditions. The ±2% grouping is our own descriptive choice. Wellman, Tuyls and Greenwald describe estimating game payoffs through simulation, which motivates holding the opponents fixed for each example. [Ang and Timmermann](https://www.nber.org/papers/w17182) · [Wellman, Tuyls and Greenwald](https://arxiv.org/abs/2403.04018)

## Results on February 5 through April 30, 2022

| Generator | Valid rules | Cleared both screening weeks and the average switching-cost hurdle | Admitted | Fills by new rules | Mean account return after costs |
| --- | ---: | ---: | ---: | ---: | ---: |
| Current cost-aware default | 12 | 2 | 0 | 0 | −26.87% |
| Previous behavioral-feedback pilot | 12 | 1 | 0 | 0 | −26.87% |
| Behavioral feedback plus older market examples | 12 | 2 | 0 | 0 | −26.87% |

The return was identical under proportional and uniform allocation, averaging the three seeds for each. All three versions continued trading the founding strategies. Each of the 12 new Sol requests returned a valid rule. Eleven prompts had at least one older example, eight had all three market directions, and the final six had two examples in each direction.

“One-Day Dip Recovery” passed both screening weeks. In the hidden week it lost 1.54% of initial seat funding under proportional allocation and 1.61% under uniform allocation. The comparison strategy lost 8.61%, while the existing population mixture lost 1.70%. The new rule reduced the loss relative to the comparison strategy, but its edge over the population was too small to pay for switching, and cash did better. No new rule qualified for trading.

The non-mutation control conditions matched in decisions, executions and hourly balances against both previous runs. An independent ledger audit verified all 24 paper accounts. A replay using the saved proposals reproduced all six output files byte for byte with zero new model calls. The examples gave Sol a way to spot weaknesses in a rule. This short, previously examined slice of one market history supplies no evidence of a portfolio return improvement. The current generator remains the default. [Pilot receipt](AI_REGIME_EXAMPLES_RECEIPT.json)

## One rule across four older weeks

The fifth prompt included the following outcomes for the founding dip-buying rule. Payoff is net profit or loss as a percentage of the rule's initial seat funding, averaged across its three fixed opponents and both seat orders under proportional allocation.

| Completed market week | Bitcoin move | Dip-buying rule payoff |
| --- | ---: | ---: |
| Up | +3.58% | +3.63% |
| Up | +9.81% | −3.57% |
| Down | −15.34% | −11.79% |
| Sideways | +1.91% | −0.14% |

Even two rising weeks gave this rule opposite outcomes. The strategy's entry timing, exit timing, available capital and trading costs all affect its payoff.

## Reproduction

The first command requests new proposals through the Codex login. Use an empty output path. To reproduce a saved run with no new model calls, add `--replay-proposals PATH_TO_SAVED_PROPOSALS` and use a different output directory.

```sh
uv run --locked trading-game experiment-run --experiment configs/experiment-sol-regimes.toml --policies configs/cost_aware_policies.toml --max-rounds 12 --output results/sol-regimes-pilot
uv run --locked python scripts/audit_experiment.py results/sol-regimes-pilot
```
