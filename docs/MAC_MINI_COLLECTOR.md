# Continuous Coinbase history on the Mac mini

The intended host is the Mac mini. Development and a one-time live check were performed on the MacBook Pro. **The background job has not been installed on either machine.** SSH access to the mini will be set up later; these instructions can also be run directly in its Terminal.

The collector checks every five minutes and saves completed hourly BTC-USD candles using [Coinbase's public candle endpoint](https://docs.cdp.coinbase.com/api-reference/advanced-trade-api/rest-api/public/get-public-product-candles). It uses no trading credentials and places no orders. The fixed 2022–October 2026 research snapshot stays unchanged. The growing database covers November 2026 onward and catches up when restarted.

## Install on the mini when it is ready

Install Git and the pinned uv version using the [README](../README.md#run-it-on-your-computer). Clone into `~/Developer`, which avoids macOS's special Documents/Desktop access restrictions for background programs:

```sh
mkdir -p ~/Developer
cd ~/Developer
git clone https://github.com/Demetri65/evolving-trading-agents.git
cd evolving-trading-agents
```

While PR #1 is still open, select its branch before continuing:

```sh
git switch data/btc-usd-history-splits
```

Once the PR is merged, use `main` instead. Install a fresh environment on the mini; do not copy the MacBook's `.venv`:

```sh
uv sync --locked
uv run --locked trading-game check-setup
uv run --locked trading-game collect-data --database "$HOME/Library/Application Support/EvolvingTradingAgents/history.sqlite3"
uv run --locked python scripts/install_macos_collector.py
```

The one-time download checks access before installing the job. It fetches the continuation directly from Coinbase, so transferring the MacBook's test database is unnecessary. Existing collection data is retained when rerunning the installer. Preview its configuration without installing using `--print-only`.

The job uses macOS's [launchd scheduler](https://developer.apple.com/library/archive/documentation/MacOSX/Conceptual/BPSystemStartup/Chapters/CreatingLaunchdJobs.html). It runs after login and every 300 seconds, using absolute paths to this checkout and its Python environment. Terminal and Codex can be closed. Keep the repository in the same location; rerun the installer if its location or Python environment changes.

This is a **per-user job**: keep that user logged in. Locking the screen is fine; logging out stops the job. After a restart, log in to resume it. For continuous observation, keep the mini powered, connected to the internet, and prevent system sleep in its energy settings. The display can sleep. No power, login or network settings are changed by the installer. An outage or sleep delays collection until a later run, which then backfills the missing interval when Coinbase has records. It cannot recreate trading decisions that were never made during downtime.

## Check that it is actually working

```sh
uv run --locked trading-game collection-status --database "$HOME/Library/Application Support/EvolvingTradingAgents/history.sqlite3"
launchctl print "gui/$(id -u)/com.evolving-trading-agents.coinbase-history"
tail -n 5 "$HOME/Library/Logs/EvolvingTradingAgents/collector.log"
```

`last_success_at` should advance after a scheduled run. Because each invocation finishes and exits, a launchd state of `not running` between checks is normal; check its last exit code, run count, and the collection log. `latest_candle_start` advances only when another whole hour is available, normally within several minutes of its close. Check `missing_hours`, `missing_ranges` and `source_revisions` as well as the row count. Repeat the checks after five minutes, then after the next completed hour, and once after restarting and logging in. Those checks on the mini are still pending.

Application logs rotate at about 1 MB each with three backups. `launcher-error.log` captures startup errors and is not rotated; inspect it if the application log is absent. Collection failures are logged, and the next scheduled invocation retries. A database/configuration mismatch requires fixing that configuration rather than waiting. The database and raw response history grow over time; monitor available disk space.

## Update or stop it

Pull the reviewed branch and refresh the environment before reinstalling the job:

```sh
git pull --ff-only
uv sync --locked
uv run --locked python scripts/install_macos_collector.py
```

Stop and remove the scheduled job while retaining its data and logs:

```sh
uv run --locked python scripts/install_macos_collector.py --uninstall
```

The database lives at `~/Library/Application Support/EvolvingTradingAgents/history.sqlite3`, outside the checkout, and is not uploaded to GitHub. The two teammates can run the code independently; automatic sharing of the mini's growing database is a later step. For a backup of an active database, use SQLite's backup facility rather than copying a database while a write is in progress.

## Validation before transfer

The development check on 29 November 2026 collected 693 actual hourly records for 1 November 00:00 UTC through 29 November 21:00 UTC (exclusive), with no missing hours, in two public API requests. This was a one-time data check, not background collection or strategy evaluation. Tests cover catch-up after interruption, page limits, deduplication, exclusion of unfinished hours, recent and older gap recovery, revision records, receipt times, and read-only status. The launchd configuration was previewed locally; successful installation and scheduled execution on the mini remain to be verified.
