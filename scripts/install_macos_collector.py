"""Install a per-user launchd job on the Mac that should collect market history."""

import argparse
import os
import platform
import plistlib
import subprocess
import sys
from pathlib import Path

LABEL = "com.evolving-trading-agents.coinbase-history"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--print-only", action="store_true", help="Preview without installing")
    mode.add_argument("--uninstall", action="store_true", help="Stop the job; retain its data/logs")
    args = parser.parse_args()
    if platform.system() != "Darwin":
        parser.error(
            "This installer is for macOS. collect-data itself works on all supported OSes."
        )
    if sys.version_info[:2] != (3, 12):
        parser.error("Use: uv run --locked python scripts/install_macos_collector.py")
    root = Path(__file__).resolve().parents[1]
    log_dir = Path.home() / "Library/Logs/EvolvingTradingAgents"
    database = Path.home() / "Library/Application Support/EvolvingTradingAgents/history.sqlite3"
    plist_path = Path.home() / "Library/LaunchAgents" / f"{LABEL}.plist"
    domain = f"gui/{os.getuid()}"
    job = f"{domain}/{LABEL}"
    configuration = {
        "Label": LABEL,
        "ProgramArguments": [
            sys.executable,
            "-m",
            "trading_game",
            "collect-data",
            "--config",
            str(root / "configs/btc_usd_hourly.toml"),
            "--database",
            str(database),
            "--log-file",
            str(log_dir / "collector.log"),
        ],
        "WorkingDirectory": str(root),
        "RunAtLoad": True,
        "StartInterval": 300,
        "ProcessType": "Background",
        "StandardOutPath": "/dev/null",
        "StandardErrorPath": str(log_dir / "launcher-error.log"),
    }
    encoded = plistlib.dumps(configuration)
    if args.print_only:
        print(encoded.decode(), end="")
        return 0
    existing = subprocess.run(["launchctl", "print", job], capture_output=True).returncode == 0
    if existing:
        subprocess.run(["launchctl", "bootout", job], check=True)
    if args.uninstall:
        plist_path.unlink(missing_ok=True)
        print("Collector stopped and uninstalled. Downloaded data and logs were retained.")
        return 0
    log_dir.mkdir(parents=True, exist_ok=True)
    database.parent.mkdir(parents=True, exist_ok=True)
    plist_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = plist_path.with_suffix(".tmp")
    temporary.write_bytes(encoded)
    temporary.replace(plist_path)
    subprocess.run(["launchctl", "bootstrap", domain, str(plist_path)], check=True)
    print(f"Installed {LABEL}: checks every five minutes while this user is logged in.")
    print(f"Database: {database}")
    print(f"Log: {log_dir / 'collector.log'}")
    print("Allow the first download to finish, then check collection-status and the log.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
