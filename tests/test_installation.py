"""Exercise the installed package without relying on the checkout's working directory."""

import subprocess
import sys
from importlib.metadata import version


def test_installed_package_runs_outside_checkout(tmp_path):
    result = subprocess.run(
        [sys.executable, "-I", "-m", "trading_game", "check-setup"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "Setup OK" in result.stdout
    assert f"evolving-trading-agents {version('evolving-trading-agents')}" in result.stdout
