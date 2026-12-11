"""Regression tests for 2026-W50-agentteams-vulnscan-venv-isolation."""

from __future__ import annotations

import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts" / "vulnscan-remediation"


def test_no_vulnscan_script_targets_shared_agentteams_pipx_venv() -> None:
    """Every vulnscan script must target the isolated agentteams-vulnscan venv, never the shared one."""
    for script in sorted(SCRIPTS_DIR.glob("*.sh")):
        text = script.read_text(encoding="utf-8")
        assert ".local/pipx/venvs/agentteams/" not in text, (
            f"{script.name} still references the shared ~/.local/pipx/venvs/agentteams/ venv"
        )


def test_vulnscan_deploy_uses_pipx_suffix_vulnscan() -> None:
    deploy = (SCRIPTS_DIR / "vulnscan-deploy.sh").read_text(encoding="utf-8")
    assert "pipx install --force --suffix=-vulnscan" in deploy
    assert "AGENTTEAMS_VULNSCAN_VENV" in deploy


def test_vulnscan_scripts_pass_bash_syntax_check() -> None:
    for script in sorted(SCRIPTS_DIR.glob("*.sh")):
        res = subprocess.run(["bash", "-n", str(script)], capture_output=True, text=True, check=False)
        assert res.returncode == 0, f"bash -n failed for {script.name}: {res.stderr}"
