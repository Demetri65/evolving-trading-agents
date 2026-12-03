# Evolving Trading Agents in Real Crypto Markets

ECE-GY 6263 Game Theory · Fall 2026
Demetri Lopez & Anshul Mangalapalli

## Status

The shared environment, data pipeline, three seed policies and shared paper account are implemented. Instructor feedback adds **proportional versus uniform allocation experiments, empirical payoff/deviation analysis, replicator population dynamics and a prospective fixed-pair shadow pilot**. Forward shadow trading is the primary evaluation; all money remains simulated. **The four-condition scheduler, evaluated parameter mutation and forward study adapter are implemented. The primary forward study has not been started.** The Mac mini collector and shadow pilot have not been activated there. This repository follows the supplied proposal and preserves teammates' responsibilities. See [the revised research protocol](docs/RESEARCH_PROTOCOL.md) and [how the references inform the code](docs/RESEARCH_REFERENCES.md).

## Run it on your computer

Install [Git](https://git-scm.com/downloads) and **uv 0.13.10** once. uv manages Python and the project's packages for you; you do not need to install Python separately or activate an environment.

On **macOS or Linux**, open a terminal and run:

```sh
curl -LsSf https://astral.sh/uv/0.13.10/install.sh | sh
```

On **Windows**, open PowerShell and run:

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/0.13.10/install.ps1 | iex"
```

These commands use uv's [official installer](https://docs.astral.sh/uv/getting-started/installation/). Close and reopen the terminal afterward, then check `git --version` and `uv --version`. The uv version should be `0.13.10`.

Run these commands on either computer:

```sh
git clone https://github.com/Demetri65/evolving-trading-agents.git
cd evolving-trading-agents
uv sync --locked
uv run --locked trading-game check-setup
```

If you already cloned this GitHub repository, open that folder and run `git pull --ff-only` before the two uv commands. The earlier `crowd_trading` simulator is a different project; start from this repository when setting up the submitted crypto project.

The first sync downloads the pinned Python **3.12.16** if needed and creates a private `.venv` inside the project. It installs the package and development tools from `uv.lock`. Expected output from the last command:

```text
Setup OK
Python: 3.12.16
Project: evolving-trading-agents 0.1.0
Stage: four-condition paper experiments and evaluated parameter mutation.
```

This checks installation. It does not download market data, run a trading experiment, or place orders. No API keys, exchange account, GPU, or paid service are needed for this step.

## Prepare Bitcoin data

```sh
uv run --locked trading-game data-plan
uv run --locked trading-game fetch-data
uv run --locked trading-game verify-data --reference docs/DATA_SNAPSHOT.json
```

This downloads hourly **BTC-USD** candles from Coinbase Advanced Trade's public market-data endpoint. Development uses **2022–2024**, validation uses **2025**, and **January–October 2026** is reserved for final historical testing. All periods use UTC and remain in time order. The proposal's forward live-feed test is a separate later step.

Read the [data protocol](docs/DATA_PROTOCOL.md) for the exact boundaries, source records, quality checks, and rules for keeping future information out of decisions. The downloader retains original responses and checksums, does not overwrite existing snapshots, and marks missing hours as breaks between continuous segments instead of filling them. Use `load_segments` for later strategy inputs. A verified dataset is not evidence that a trading strategy is profitable.

The [verified snapshot receipt](docs/DATA_SNAPSHOT.json) records **42,347 actual hourly candles** and **13 missing hours** across the planned periods. Each split has two continuous segments. The reference check compares your plan and normalized CSV fingerprints with that snapshot. If they differ, retain the new files and investigate the difference before combining results. The receipt contains quality counts and fingerprints, not trading results or the raw market dataset.

## Keep collecting new Bitcoin history

```sh
uv run --locked trading-game collect-data
uv run --locked trading-game collection-status
```

`collect-data` catches up once, then exits. Repeating it appends newly completed hours without duplicating them. The growing history starts on **1 November 2026**, immediately after the fixed research snapshot ends. It is stored separately in `data/btc-usd-continuous/history.sqlite3`; the research splits and their fingerprints stay unchanged. Missing hours remain gaps, and interrupted downloads resume automatically.

For automatic collection every five minutes on the Mac mini, follow [Mac mini collection setup](docs/MAC_MINI_COLLECTOR.md). The installer runs on the mini itself, so the repository can be moved there later without copying this MacBook's Python environment or needing SSH now. Downloaded data is local to the collecting machine and is not synchronized through GitHub. Collection alone does not run a trading strategy or count as a forward experiment.

## Run the three starting strategies

```sh
uv run --locked trading-game strategy-plan
uv run --locked trading-game strategy-preview
```

Run the preview after preparing the historical dataset. It writes exposure requests for **the training period only** under `results/baseline-preview-v1/`. It refuses to overwrite a previous preview; choose a new `--output` directory for another run. Each CSV records when a decision is made, its continuous segment, whether enough data is available, and the requested exposure. Saved configurations and fingerprints make the trace reproducible.

The proposal starts the population with these three families:

| Family | Starting rule |
| --- | --- |
| Trend-following | Request BTC exposure when the last day's average price exceeds the last week's average. |
| Mean-reversion | Request BTC after an unusually large dip relative to the preceding day's prices; stop requesting it after recovery to that average. |
| Breakout | Request BTC when a completed close exceeds the previous week's high; stop requesting it when the close falls below the previous day's low. |

These are **untuned starting policies**, recorded in [baseline settings](configs/baseline_policies.toml). Autonomous agents can use these rules to decide without human intervention. The four-condition experiment now updates population shares and evaluates bounded parameter mutations before admission. The proposal leaves the mutation mechanism open; this implementation uses versioned parameter variants, with no code-writing model or paid API. See [the evolution protocol](docs/EVOLUTION_PROTOCOL.md).

Read [the strategy protocol](docs/STRATEGY_PROTOCOL.md) for exact rules, research context, timing, gap handling, and the distinction between a request and a filled trade. The preview computes no profits and does not run policies on validation or test data.

## Run the shared paper account

```sh
uv run --locked trading-game paper-plan
uv run --locked trading-game paper-run
```

The default [paper settings](configs/paper_account.toml) use **$10,000 simulated capital**, an $8,000 shared BTC exposure cap, a $6,000 cap per agent, and a $2,000 cash reserve. If both agents request their full limit, each receives a $4,000 allocation before execution costs. All purchases are jointly scaled if needed to preserve the cash reserve after fees. Capital limits are fixed dollar limits, not optimized strategy parameters or authorization to trade real money.

The default run pairs trend-following with mean-reversion on training data only. It assumes a **0.60% fee and 0.05% adverse slippage per fill**, not a verified Coinbase fee tier. Signals wait a full hour after their decision before execution at a later bar's modeled opening price. Outputs include `fills.csv`, `allocations.csv`, `equity.csv`, and a fingerprinted manifest under `results/paper-training-v1/`. Existing outputs are never overwritten. Use a new `--output` directory when rerunning.

The initial untuned training run **lost $7,991.52**, ending at **$2,008.48**, with **$7,053.51 in fees** and **$587.79 in modeled slippage**. These costs are already included in the loss. This is a recorded implementation run, not a validation result, strategy ranking or evidence of profitability. See the [paper protocol](docs/PAPER_PROTOCOL.md) and [verification receipt](docs/PAPER_SMOKE.json) for the assumptions, gap handling and independent reconciliation.

## Compare allocation rules and population dynamics

```sh
uv run --locked trading-game allocation-sweep
uv run --locked trading-game game-experiment
```

The first command shows how the rules split limited capital. The second evaluates the same six policy/request variants under both rules over 12 training quarters, saving 864 paper episodes, payoff tables, uncertainty estimates, benefits of switching strategies, equilibrium checks and population-share trajectories in `results/allocation-games-v1/`. Each quarter has equal fresh funding; these are separate development experiments, not replacements for the original continuous losing run. Validation and test periods remain reserved. Choose a new `--output` directory for another run.

Population shares measure how common a strategy is, not its dollar allocation. The analysis checks whether a strategy mixture is locally stable and whether simulated population trajectories settle or show repeated oscillations. Findings apply to the evaluated library and frozen payoff table, not to all possible strategies or future markets. See [the research protocol and initial findings](docs/RESEARCH_PROTOCOL.md) and [the reproducibility receipt](docs/RESEARCH_SMOKE.json). The first comparison found changing yearly preferences and uncertainty spanning losses and gains; it does not establish profitability.

## Prepare the forward paper pilot

```sh
uv run --locked trading-game collect-data
uv run --locked trading-game shadow-init --days 28
uv run --locked trading-game shadow-step
```

Initialize only when ready to start a new prospective window. Each step records the actual observation time and public quote; decisions execute later with modeled costs. Missed hours never receive backdated trades. Configuration/code changes require a fresh pilot, and the SQLite journal preserves restart state and simulated fills. These commands do not install a background service. The existing Mac mini installer schedules collection only.

This is a **fixed-pair infrastructure pilot**, not the completed four-condition experiment. It contains no exchange account or real-order path. Read [the forward protocol](docs/FORWARD_PROTOCOL.md) before activation. The full four-condition adapter is now available below; its primary observation window has not been started.

## Run the four-condition experiment

```sh
uv run --locked trading-game experiment-plan
uv run --locked trading-game experiment-run --max-rounds 4 --output results/four-condition-check
uv run --locked python scripts/audit_experiment.py results/four-condition-check
```

This compares fixed agents, a fixed mixture, selection only, and selection plus evaluated parameter mutation. The default is 24 paper accounts: four conditions, two allocation rules and three paired random seeds. Each starts with its own simulated $10,000 shared pool and keeps its wealth across weekly population updates. All conditions see the same prices and costs. New variants must pass past-only screening and a later admission window before entering the population. Changing a seat's policy incurs modeled exit and entry costs.

Outputs include `report.md`, `comparison.csv`, all trades/account valuations and a log of population shares, payoff tables and admitted/rejected candidates. The four-round command is a bounded development check; omit `--max-rounds` for all training history. Validation and final historical testing remain reserved. See [the full evolution protocol](docs/EVOLUTION_PROTOCOL.md).

The [recorded development check](docs/EVOLUTION_RESULTS.md) ran four weekly rounds and 24 paper accounts. Two of 24 candidate evaluations led to admission, representing the same distinct variant under the two allocators. All four conditions had negative average returns in this window; mutation did not improve on selection alone. The [verification receipt](docs/EVOLUTION_SMOKE.json) preserves the settings, audit and reproducibility evidence.

### Let Codex invent new trading rules

The AI mode creates new combinations of trading conditions and continues proposing
when the active library is full. Accepted replacements keep the same paper account
and pay all switching costs. It uses your ChatGPT-authenticated Codex CLI, with
GPT-6 Luna at Standard speed by default, and one shared proposal per simulated week.

```sh
codex login status
uv run --locked trading-game experiment-run --experiment configs/experiment-codex.toml --output results/ai-training-v1
```

This runs through training history only, starting with the same three proposal
families. Invalid or rejected proposals leave the existing strategies trading.
Generation consumes your Codex allowance; it never switches to API-key billing.
Read [the AI strategy protocol](docs/AI_STRATEGY_PROTOCOL.md) for limits, saved
proposal replay, and the distinction between historical development and forward evidence.

The [completed 2022–2024 AI training replay](docs/AI_TRAINING_RESULTS.md) generated
144 valid proposals from 147 Codex calls and admitted seven distinct rules. The AI condition lost
45.89–48.05% on average, depending on allocation, versus a 33.95% loss for selection
alone. The capability works; this run did not demonstrate a profitable strategy.
The full ledger audit and saved-proposal replay are recorded with the results.

A separate [GPT-6.2 Sol experiment](docs/AI_SOL_PROTOCOL.md) gives the generator
feedback on costs, turnover and unsuccessful ideas, and requires candidates to
cover an outgoing position's liquidation cost with consistent screening gains.
The original configuration and evidence remain available. To run the Sol protocol
through your existing Codex sign-in:

```sh
uv run --locked trading-game experiment-run --experiment configs/experiment-codex-sol.toml --output results/ai-sol-training-v2
```

It uses medium reasoning and a maximum of 160 proposals. Neither configuration
accesses real trading funds. The model, prompt and admission gate change together;
their combined result does not identify a model-only effect.

The [completed Sol comparison](docs/AI_SOL_RESULTS.md) reduced the AI condition's
training loss to **37.99%**, from 45.89–48.05%, but still trailed selection alone's
33.95% loss in every seed. It produced 136 valid proposals and one admitted rule
that made simulated trades. The independent audit verified all balances, costs
and admissions; all three control conditions reproduced their original trading
paths exactly. Provider failures and the separate admission-only comparison are
included in the report. This does not establish a profitable trading system.

## Compare cost-aware starting strategies

The original selection-only loss also reflects frequent entries and exits. The
[cost-filter protocol](docs/BASELINE_COST_PROTOCOL.md) adds a fixed 1.31% signal
buffer to the same three families. That threshold comes from the existing paper
fees and slippage. It leaves windows, capital limits, selection and allocation
rules unchanged. Parameter mutations inherit the buffer.

Run the matched four-condition comparison without any model calls:

```sh
uv run --locked trading-game experiment-run --policies configs/baseline_policies.toml --output results/baseline-original-training-2022-2024-v2
uv run --locked trading-game experiment-run --policies configs/cost_aware_policies.toml --output results/baseline-filtered-training-2022-2024-v2
uv run --locked python scripts/audit_experiment.py results/baseline-original-training-2022-2024-v2
uv run --locked python scripts/audit_experiment.py results/baseline-filtered-training-2022-2024-v2
uv run --locked python scripts/compare_policy_runs.py results/baseline-original-training-2022-2024-v2 results/baseline-filtered-training-2022-2024-v2 --output results/baseline-cost-comparison.json
```

These commands use training data only and refuse to overwrite old runs. The
original profile stays available for reproduction; pass `--policies` explicitly
to select the revised profile. [Results and diagnosis](docs/BASELINE_COST_RESULTS.md)
separate saved-trade cost attribution from a zero-cost counterfactual. The fixed
buffer is a research refinement, not a promise that future trades will pay for
themselves. The earlier AI results use the original starting profile; this
comparison does not re-evaluate AI generation against the revised strategies.

To run GPT-6.2 Sol with the improved starting strategies, use the
[filtered-AI protocol](docs/AI_FILTERED_PROTOCOL.md):

```sh
uv run --locked trading-game experiment-run --experiment configs/experiment-codex-sol.toml --policies configs/cost_aware_policies.toml --output results/codex-sol-filtered-training-2022-2024-v3
uv run --locked trading-game experiment-run --experiment configs/experiment-cost-aware-parameters.toml --policies configs/cost_aware_policies.toml --output results/parameter-filtered-cost-gate-training-2022-2024-v3
uv run --locked python scripts/audit_experiment.py results/codex-sol-filtered-training-2022-2024-v3
uv run --locked python scripts/audit_experiment.py results/parameter-filtered-cost-gate-training-2022-2024-v3
```

The first command uses the existing Codex sign-in, medium reasoning and a maximum
of 160 generation attempts. The second makes no model calls and uses the same
cost-aware admission formula. The modes retain different mutation procedures;
their comparison does not isolate model generation alone. Both run all four
conditions and preserve the original prices, costs and capital limits. Use new
output directories for fresh runs; saved results cannot be overwritten.

The [completed Sol comparison](docs/AI_FILTERED_RESULTS.md) returned −1.89% under proportional allocation and −1.96% under uniform allocation. Selection alone returned +1.25% under both. Extra trading costs accounted for most of the difference.

The [rule-generation study](docs/AI_RULE_GENERATION.md) traces all 120 original proposals through admission and tests a revised Sol generator on matched training weeks.

The [market-direction pilot](docs/AI_REGIME_EXAMPLES.md) compares both generators with Sol after giving it older examples of the same rule in rising, falling, and sideways Bitcoin markets.

The [full 2022–2024 market-direction comparison](docs/AI_REGIMES_FULL.md) reports after-cost returns, all six paired accounts, trading costs and the independent audit.

## Start the primary forward study

The new primary forward adapter freezes and runs all four conditions together:

```sh
uv run --locked trading-game experiment-forward-init --days 28
uv run --locked trading-game experiment-forward-step
uv run --locked trading-game experiment-forward-report
```

To include AI-generated rules in a **new** forward study, pass
`--experiment configs/experiment-codex.toml` to `experiment-forward-init`.

Initialize only when ready to collect a new common forward window. Collection must supply enough past context first; repeat collection and the observation step on the same machine. No background service, Mac mini trial or real-money trading is activated by this code change. The older `shadow-*` commands remain available for the simpler fixed-pair infrastructure pilot.

## Check your work

Run from the repository folder:

```sh
uv run --locked pytest
uv run --locked ruff check .
uv run --locked ruff format --check .
```

GitHub runs the same setup and checks on macOS, Windows, and Linux for pull requests and updates to `main`. The installation test runs the package from outside the checkout to catch missing packaging or working-directory assumptions.

See [Contributing](CONTRIBUTING.md) for the shared Git workflow and dependency updates. If `uv` is not found, reopen the terminal or follow the PATH instruction printed by its installer. If uv reports that the lockfile is out of date, pull the latest changes first; intentional package changes must update `pyproject.toml` and `uv.lock` together.

On macOS, if installation succeeds but the command reports `No module named 'trading_game'`, inspect the editable-install link:

```sh
ls -lO .venv/lib/python3.12/site-packages/_editable_impl_evolving_trading_agents.pth
```

If its flags include `hidden`, Python skips that file. Clear the flag on that specific link and retry:

```sh
chflags nohidden .venv/lib/python3.12/site-packages/_editable_impl_evolving_trading_agents.pth
uv run --locked trading-game check-setup
```

This fixes a local macOS file attribute; it is not a required step on Windows or Linux.

If another local process keeps restoring that flag, install without an editable link and use the same option when running commands:

```sh
uv sync --locked --no-editable
uv run --locked --no-editable trading-game check-setup
```

For this fallback, include `--no-editable` on subsequent `uv run` commands too. After editing package code, refresh the installed copy with `uv sync --locked --no-editable --reinstall-package evolving-trading-agents`. The standard editable setup remains covered by the GitHub checks.

## Research question

Does evolutionary selection improve net trading performance after costs, and does the best strategy change as rival policies evolve?

## Proposed scope

- BTC-USD spot historical data and forward observation.
- Trend-following, mean-reversion and breakout policy families.
- Two active agents competing for a shared finite capital pool.
- Compare fixed agents, fixed policy mixture, selection only, and selection plus mutation.
- Measure pairwise payoffs, unilateral deviation gains, population dynamics, net return, drawdown, turnover and simulated-versus-actual fill gaps where actual fills exist.
- Cash and buy-and-hold BTC benchmarks.
- Versioned code/configuration, payoff tables and evolution curves, a 6+ page IEEE double-column report, and a short demo.

Following instructor feedback, forward shadow trading is the primary evaluation. A real-money pilot is optional, disabled and unnecessary for completing the project. No private exchange access or real-order execution is configured here.

## Structure

- `trading_game/`: data collection, policies, allocation/accounting, historical empirical games, replicator analysis and the fixed-pair forward paper adapter.
- `scripts/`: Mac mini background-job installer, preview and removal.
- `configs/`: versioned historical-data plan, untuned seed-policy settings and paper-account assumptions; weekly selection, bounded mutation and admission settings.
- `data/`: placeholder for data; generated/downloaded files ignored.
- `results/`: generated signal traces and paper runs, ignored by Git.
- `tests/`: installation, data-integrity, split-boundary, and information-timing tests.
- `pyproject.toml`, `uv.lock`, `.python-version`: shared package, tool, and Python versions.
- `.github/workflows/checks.yml`: automatic setup and code checks on three operating systems.
- `docs/TODO.md`: proposal-derived checklist.

No license has been selected.
