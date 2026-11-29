"""Local setup check. Research experiments will be added in later milestones."""

import argparse
import platform
import sys
from importlib.metadata import PackageNotFoundError, version


def main() -> int:
    parser = argparse.ArgumentParser(description="Evolving Trading Agents in Real Crypto Markets")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("check-setup", help="Check Python and the installed project package")
    parser.parse_args()

    if sys.version_info[:2] != (3, 12):
        print("Setup failed: this project uses Python 3.12. Run uv sync --locked.", file=sys.stderr)
        return 1

    try:
        project_version = version("evolving-trading-agents")
    except PackageNotFoundError:
        print("Setup failed: install the project with uv sync --locked.", file=sys.stderr)
        return 1

    print("Setup OK")
    print(f"Python: {platform.python_version()}")
    print(f"Project: evolving-trading-agents {project_version}")
    print("Stage: environment setup. Trading experiments are not implemented yet.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
