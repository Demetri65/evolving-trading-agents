# Evolving Trading Agents in Real Crypto Markets

Learning in Games · Fall 2026
Demetri Lopez & Anshul Mangalapalli

## Status

The shared Python environment, historical BTC-USD downloader, chronological data splits, data-quality checks, incremental collector, and three seed trading policies are implemented. A macOS background-job installer is ready for the designated Mac mini; it has not been activated there. **The capital-allocation game, execution/cost accounting, strategy training and mutation, evolutionary experiments, and forward/live execution are still to be built.** This repository follows the supplied proposal and does not change teammates' responsibilities.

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
Stage: data and seed policies. Trading experiments are not implemented yet.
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

These are **untuned starting policies**, recorded in [baseline settings](configs/baseline_policies.toml). Autonomous agents can use these rules to decide without human intervention. Selection and evaluated mutation will later determine which policies persist and which changed versions enter the population. The proposal leaves the mutation mechanism open, including whether it uses parameters or generated code. No strategy-writing AI or evolution engine is implemented in this step.

Read [the strategy protocol](docs/STRATEGY_PROTOCOL.md) for exact rules, research context, timing, gap handling, and the distinction between a request and a filled trade. The preview computes no profits and does not run policies on validation or test data.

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

The proposal allows forward shadow trading when a capped spot pilot is unavailable. No exchange access or order execution is configured here.

## Structure

- `trading_game/`: setup CLI, public candle downloader, incremental collector, quality checks, chronological split loader, seed policies and training-only signal preview.
- `scripts/`: Mac mini background-job installer, preview and removal.
- `configs/`: versioned historical-data plan and untuned seed-policy settings; capital, execution and evolution settings remain undecided.
- `data/`: placeholder for data; generated/downloaded files ignored.
- `results/`: placeholder for measured outputs; no results yet.
- `tests/`: installation, data-integrity, split-boundary, and information-timing tests.
- `pyproject.toml`, `uv.lock`, `.python-version`: shared package, tool, and Python versions.
- `.github/workflows/checks.yml`: automatic setup and code checks on three operating systems.
- `docs/TODO.md`: proposal-derived checklist.

No license has been selected.
