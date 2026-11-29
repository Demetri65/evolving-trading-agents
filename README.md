# Evolving Trading Agents in Real Crypto Markets

Learning in Games · Fall 2026
Demetri Lopez & Anshul Mangalapalli

## Status

The shared Python environment and setup check are implemented. **Research experiments, trading logic, market data, and live execution are still to be built.** This repository follows the supplied proposal and does not change teammates' responsibilities.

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
Stage: environment setup. Trading experiments are not implemented yet.
```

This checks installation. It does not download market data, run a trading experiment, or place orders. No API keys, exchange account, GPU, or paid service are needed for this step.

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

- `trading_game/`: installed Python package and setup-check command; research implementation comes next.
- `configs/`: placeholder for team-agreed experiment configurations.
- `data/`: placeholder for data; generated/downloaded files ignored.
- `results/`: placeholder for measured outputs; no results yet.
- `tests/`: installation smoke test; trading tests will arrive with their implementations.
- `pyproject.toml`, `uv.lock`, `.python-version`: shared package, tool, and Python versions.
- `.github/workflows/checks.yml`: automatic setup and code checks on three operating systems.
- `docs/TODO.md`: proposal-derived checklist.

No license has been selected.
