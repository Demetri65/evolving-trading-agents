"""Command-line entry points for data and simulated research experiments."""

import argparse
import json
import platform
import sqlite3
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from trading_game.accounting import PaperConfig
from trading_game.collector import collection_logger, collection_status, sync_history
from trading_game.data_plan import HOUR, DataError, DataPlan, parse_utc, utc_text
from trading_game.market_data import fetch_dataset, verify_dataset
from trading_game.paper_replay import plain, replay_training
from trading_game.strategies import load_policies
from trading_game.strategy_preview import preview_strategies

DEFAULT_CONFIG = Path("configs/btc_usd_hourly.toml")
DEFAULT_DATASET = Path("data/btc-usd-hourly-v2")
DEFAULT_COLLECTION = Path("data/btc-usd-continuous/history.sqlite3")
DEFAULT_POLICIES = Path("configs/baseline_policies.toml")
DEFAULT_ACCOUNT = Path("configs/paper_account.toml")
DEFAULT_EXPERIMENT = Path("configs/experiment.toml")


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
    collect_command = commands.add_parser(
        "collect-data",
        help="Catch up the growing BTC-USD history once; safe to schedule repeatedly",
    )
    collect_command.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    collect_command.add_argument(
        "--start", help="Initial UTC hour; defaults to the fixed plan's end"
    )
    collect_command.add_argument("--database", type=Path, default=DEFAULT_COLLECTION)
    collect_command.add_argument("--log-file", type=Path, help="Write rotating background-job logs")
    status_command = commands.add_parser(
        "collection-status", help="Inspect growing history offline"
    )
    status_command.add_argument("--database", type=Path, default=DEFAULT_COLLECTION)
    strategy_plan_command = commands.add_parser(
        "strategy-plan", help="Show the three initial policy definitions without using market data"
    )
    strategy_plan_command.add_argument("--policies", type=Path, default=DEFAULT_POLICIES)
    preview_command = commands.add_parser(
        "strategy-preview", help="Write training-only exposure requests; no trades or returns"
    )
    preview_command.add_argument("--policies", type=Path, default=DEFAULT_POLICIES)
    preview_command.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    preview_command.add_argument("--output", type=Path, default=Path("results/baseline-preview-v1"))
    paper_plan = commands.add_parser(
        "paper-plan", help="Show simulated capital limits and assumed costs"
    )
    paper_plan.add_argument("--account", type=Path, default=DEFAULT_ACCOUNT)
    paper_run = commands.add_parser(
        "paper-run", help="Replay two agents on training data with paper money"
    )
    paper_run.add_argument("--account", type=Path, default=DEFAULT_ACCOUNT)
    paper_run.add_argument("--policies", type=Path, default=DEFAULT_POLICIES)
    paper_run.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    paper_run.add_argument("--output", type=Path, default=Path("results/paper-training-v1"))
    sweep = commands.add_parser("allocation-sweep", help="Compare proportional and uniform grants")
    sweep.add_argument("--account", type=Path, default=DEFAULT_ACCOUNT)
    game = commands.add_parser("game-experiment", help="Estimate both games on training quarters")
    game.add_argument("--account", type=Path, default=DEFAULT_ACCOUNT)
    game.add_argument("--policies", type=Path, default=DEFAULT_POLICIES)
    game.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    game.add_argument("--output", type=Path, default=Path("results/allocation-games-v1"))
    analyze = commands.add_parser("game-analyze", help="Analyze a saved finite payoff matrix")
    analyze.add_argument("--input", type=Path, required=True, help="JSON square matrix")
    analyze.add_argument("--output", type=Path, required=True)
    shadow_init = commands.add_parser("shadow-init", help="Freeze a fixed-pair forward paper pilot")
    shadow_init.add_argument("--account", type=Path, default=DEFAULT_ACCOUNT)
    shadow_init.add_argument("--policies", type=Path, default=DEFAULT_POLICIES)
    shadow_init.add_argument("--output", type=Path, default=Path("results/forward-pilot-v1"))
    shadow_init.add_argument("--days", type=int, default=28)
    shadow_tick = commands.add_parser(
        "shadow-step", help="Observe once; paper fills at current quotes"
    )
    shadow_tick.add_argument("--output", type=Path, default=Path("results/forward-pilot-v1"))
    shadow_tick.add_argument("--database", type=Path, default=DEFAULT_COLLECTION)
    for name, help_text in (
        ("experiment-plan", "Show frozen four-condition and mutation settings"),
        ("experiment-run", "Run four conditions with past-only mutation on training history"),
        ("experiment-forward-init", "Freeze all four conditions for a forward paper study"),
    ):
        command = commands.add_parser(name, help=help_text)
        command.add_argument("--experiment", type=Path, default=DEFAULT_EXPERIMENT)
        command.add_argument("--account", type=Path, default=DEFAULT_ACCOUNT)
        command.add_argument("--policies", type=Path, default=DEFAULT_POLICIES)
        if name == "experiment-run":
            proposals = command.add_mutually_exclusive_group()
            proposals.add_argument(
                "--replay-proposals",
                type=Path,
                help="Replay exact saved AI proposals without model calls",
            )
            proposals.add_argument(
                "--seed-proposals",
                type=Path,
                help="Reuse matching saved rounds, then request new proposals",
            )
            command.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
            command.add_argument("--output", type=Path, default=Path("results/four-conditions-v1"))
            command.add_argument(
                "--max-rounds", type=int, help="Bound an explicitly labeled development smoke run"
            )
        if name == "experiment-forward-init":
            command.add_argument("--output", type=Path, default=Path("results/forward-study-v1"))
            command.add_argument("--days", type=int, default=28)
    forward_step = commands.add_parser(
        "experiment-forward-step", help="Observe all conditions once with paper money"
    )
    forward_step.add_argument("--output", type=Path, default=Path("results/forward-study-v1"))
    forward_step.add_argument("--database", type=Path, default=DEFAULT_COLLECTION)
    forward_report = commands.add_parser(
        "experiment-forward-report", help="Read the latest forward comparison"
    )
    forward_report.add_argument("--output", type=Path, default=Path("results/forward-study-v1"))
    args = parser.parse_args()
    logger = collection_logger(args.log_file) if getattr(args, "log_file", None) else None

    if sys.version_info[:2] != (3, 12):
        print("Setup failed: this project uses Python 3.12. Run uv sync --locked.", file=sys.stderr)
        return 1

    try:
        if args.command == "experiment-plan":
            from dataclasses import asdict

            from trading_game.evolution import (
                COMMON_WARMUP,
                CONDITIONS,
                GRIDS,
                ExperimentConfig,
                Member,
            )

            config = ExperimentConfig.read(args.experiment)
            print(f"Paper money only. Mutation mode: {config.mutation_mode}.")
            print(
                json.dumps(
                    plain(
                        {
                            "conditions": CONDITIONS,
                            "settings": asdict(config),
                            "initial_members": [
                                Member(p).spec() for p in load_policies(args.policies)
                            ],
                            "mutation_grids": GRIDS
                            if config.mutation_mode == "parameters"
                            else None,
                            "common_warmup": COMMON_WARMUP,
                            "required_past_hours": config.history_hours,
                            "account": asdict(PaperConfig.read(args.account)),
                        }
                    ),
                    indent=2,
                )
            )
            return 0
        if args.command == "experiment-run":
            from trading_game.experiment import run_experiment

            report = run_experiment(
                args.dataset,
                args.policies,
                args.account,
                args.experiment,
                args.output,
                max_rounds=args.max_rounds,
                replay_proposals=args.replay_proposals,
                seed_proposals=args.seed_proposals,
            )
            print(
                f"Completed {report['rounds']} rounds across {report['accounts']} paper accounts."
            )
            print(
                f"Admitted {report['mutations_admitted']} of "
                f"{report['mutation_evaluations']} evaluated candidates."
            )
            print("Historical development only. This is not the primary forward evaluation.")
            print(f"Saved to {args.output}")
            return 0
        if args.command in (
            "experiment-forward-init",
            "experiment-forward-step",
            "experiment-forward-report",
        ):
            from trading_game.forward_experiment import (
                forward_report,
                forward_step,
                initialize_forward,
            )

            if args.command == "experiment-forward-init":
                report = initialize_forward(
                    args.output, args.policies, args.account, args.experiment, days=args.days
                )
            elif args.command == "experiment-forward-step":
                event = forward_step(args.output, args.database)
                report = {k: event[k] for k in ("status", "phase", "observed_at") if k in event}
                if event.get("round"):
                    report["round"] = event["round"]["round"]
            else:
                report = forward_report(args.output)
            print("All conditions use paper money. No real orders.")
            print(json.dumps(report, indent=2))
            return 0
        project_version = version("evolving-trading-agents")
    except PackageNotFoundError:
        print("Setup failed: install the project with uv sync --locked.", file=sys.stderr)
        return 1

    try:
        if args.command == "allocation-sweep":
            from trading_game.research import allocation_sweep

            print(json.dumps(allocation_sweep(PaperConfig.read(args.account)), indent=2))
            return 0
        if args.command == "game-experiment":
            from trading_game.research import run_research

            report = run_research(args.dataset, args.policies, args.account, args.output)
            print(f"Completed {len(report['windows'])} training windows. Saved to {args.output}")
            print("Development evidence only. Primary evaluation requires forward shadow trading.")
            return 0
        if args.command == "game-analyze":
            from trading_game.game_analysis import analyze_game
            from trading_game.market_data import save_json

            report = analyze_game(json.loads(args.input.read_text()))
            args.output.mkdir(parents=True, exist_ok=False)
            save_json(args.output / "analysis.json", report)
            print(f"Restricted-game analysis saved to {args.output}")
            return 0
        if args.command in ("shadow-init", "shadow-step"):
            from trading_game.shadow import initialize_shadow, shadow_step

            if args.command == "shadow-init":
                report = initialize_shadow(args.output, args.policies, args.account, days=args.days)
            else:
                report = shadow_step(args.output, args.database)
                report = {k: report[k] for k in ("status", "observed_at", "mark") if k in report}
            print("Paper money only. Fixed-pair pilot, not the full four-condition study.")
            print(json.dumps(report, indent=2))
            return 0
        if args.command == "paper-plan":
            from dataclasses import asdict

            print("Paper money only. Fee and slippage rates are simulation assumptions.")
            print(json.dumps(plain(asdict(PaperConfig.read(args.account))), indent=2))
            return 0
        if args.command == "paper-run":
            report = replay_training(args.dataset, args.policies, args.account, args.output)
            print("Training-only paper accounting run. No real orders or strategy selection.")
            print(
                f"Rows: {report['rows']}; segments: {report['segments']}; "
                f"simulated fills: {report['fills']}"
            )
            print("Final account is marked to market and may include unsold Bitcoin:")
            print(json.dumps(report["final_account"], indent=2))
            print(f"Saved to {args.output}")
            return 0
        if args.command == "strategy-plan":
            print(
                json.dumps(
                    [
                        {
                            "policy_id": p.policy_id,
                            "warmup_bars": p.required_history,
                            **p.specification(),
                        }
                        for p in load_policies(args.policies)
                    ],
                    indent=2,
                )
            )
            return 0
        if args.command == "strategy-preview":
            report = preview_strategies(args.dataset, args.policies, args.output)
            print("Training-only policy preview. No trades, allocations, returns, or fitting.")
            for policy in report["policies"]:
                print(
                    f"{policy['family']}: {policy['ready_rows']} ready rows; "
                    f"{policy['warmup_rows']} warmup rows; "
                    f"{policy['request_changes']} request changes (not trades)"
                )
            print(f"Saved to {args.output}")
            return 0
        if args.command in ("collect-data", "collection-status"):
            if args.command == "collect-data":
                start = parse_utc(args.start) if args.start else DataPlan.read(args.config).end
                report = sync_history(args.database, start)
            else:
                report = collection_status(args.database)
            print(json.dumps(report, indent=2))
            if logger:
                logger.info(json.dumps(report, separators=(",", ":")))
            return 0
        if args.command == "check-setup":
            print("Setup OK")
            print(f"Python: {platform.python_version()}")
            print(f"Project: evolving-trading-agents {project_version}")
            print("Stage: four-condition paper experiments and evaluated strategy generation.")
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
            "Output already exists. Keep the existing files and choose a new --output directory.",
            file=sys.stderr,
        )
        return 2
    except (DataError, OSError, ValueError, KeyError, sqlite3.Error) as error:
        if logger:
            logger.exception("Collection failed; the next scheduled run will retry")
        print(f"Data error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
