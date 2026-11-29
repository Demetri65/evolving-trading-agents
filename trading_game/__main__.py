"""Local setup check. Research experiments will be added in later milestones."""

import argparse
import platform
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from trading_game.data_plan import HOUR, DataError, DataPlan, utc_text
from trading_game.market_data import fetch_dataset, verify_dataset

DEFAULT_CONFIG = Path("configs/btc_usd_hourly.toml")
DEFAULT_DATASET = Path("data/btc-usd-hourly-v2")


def main() -> int:
    parser = argparse.ArgumentParser(description="Evolving Trading Agents in Real Crypto Markets")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check-setup", help="Check Python and the installed project package")
    plan_command = commands.add_parser(
        "data-plan", help="Show the chronological periods without downloading"
    )
    plan_command.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    fetch_command = commands.add_parser(
        "fetch-data", help="Download and validate public BTC-USD history"
    )
    fetch_command.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    fetch_command.add_argument("--output", type=Path, default=DEFAULT_DATASET)
    verify_command = commands.add_parser("verify-data", help="Verify a saved snapshot offline")
    verify_command.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    verify_command.add_argument(
        "--reference", type=Path, help="Compare with a teammate's snapshot fingerprints"
    )
    args = parser.parse_args()

    if sys.version_info[:2] != (3, 12):
        print("Setup failed: this project uses Python 3.12. Run uv sync --locked.", file=sys.stderr)
        return 1

    try:
        project_version = version("evolving-trading-agents")
    except PackageNotFoundError:
        print("Setup failed: install the project with uv sync --locked.", file=sys.stderr)
        return 1

    try:
        if args.command == "check-setup":
            print("Setup OK")
            print(f"Python: {platform.python_version()}")
            print(f"Project: evolving-trading-agents {project_version}")
            print("Stage: setup and historical data. Trading experiments are not implemented yet.")
            return 0
        if args.command == "data-plan":
            plan = DataPlan.read(args.config)
            for period in plan.periods:
                print(
                    f"{period.name}: {utc_text(period.start)} to {utc_text(period.end)} "
                    f"(exclusive); {(period.end - period.start) // HOUR} hourly bars"
                )
            print("Test data is reserved. Forward live-feed testing is a separate later stage.")
            print(f"Gap policy: {plan.gap_policy}")
            return 0
        if args.command == "fetch-data":
            manifest = fetch_dataset(args.config, args.output)
        else:
            manifest = verify_dataset(args.dataset, args.reference)
        print(f"Dataset: {manifest['status']}")
        for name, split in manifest["splits"].items():
            print(
                f"{name}: {split['rows']}/{split['expected_rows']} bars; "
                f"{split['missing_hours']} missing hours; {len(split['segments'])} segments"
            )
        if manifest["status"] not in ("complete", "complete_with_gaps"):
            print(
                "Do not use this snapshot for experiments. Inspect manifest.json for gaps.",
                file=sys.stderr,
            )
            return 2
        if manifest["status"] == "complete_with_gaps":
            print("Gaps are preserved. Use load_segments; do not bridge missing hours.")
        return 0
    except FileExistsError:
        print(
            "Output already exists. Use verify-data, or choose a new --output directory.",
            file=sys.stderr,
        )
        return 2
    except (DataError, OSError, ValueError, KeyError) as error:
        print(f"Data error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
