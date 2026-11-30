"""``--check-wiring`` on a Claude team names live session model/effort drift from the brief's ``agent_runtime``.

The lines are advisory: they never change the exit status. Only a recognised effort level is echoed from the live
file; a live model never is.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from agentteams.frameworks import _claude_wiring_check as wc

REPO = Path(__file__).resolve().parents[1]
_MATCHING = {"model": "claude-fable-5-2", "effortLevel": "medium", "env": {"CLAUDE_CODE_SUBAGENT_MODEL": "opus"}}


def _live(root: Path, settings: dict) -> Path:
    claude = root / ".claude"
    claude.mkdir(parents=True, exist_ok=True)
    (claude / "settings.json").write_text(json.dumps(settings), encoding="utf-8")
    return root


def _manifest(runtime: dict | None = None) -> dict:
    from agentteams import agent_runtime as ar

    return {"agent_runtime": ar.to_manifest(ar.parse({"agent_runtime": runtime or {}}))}


def test_matching_values_print_no_warning(tmp_path: Path) -> None:
    assert wc.runtime_drift(_live(tmp_path, _MATCHING), _manifest()) == []


def test_an_effort_drift_is_one_warning_naming_both_levels(tmp_path: Path) -> None:
    lines = wc.runtime_drift(_live(tmp_path, {**_MATCHING, "effortLevel": "high"}), _manifest())
    assert lines == ["warning: .claude/settings.json effortLevel is 'high'; the brief sets orchestrator effort "
                     "'medium' (merge it from .claude/settings.hooks.example.json)"]


def test_a_configured_model_and_missing_keys_are_reported(tmp_path: Path) -> None:
    lines = wc.runtime_drift(_live(tmp_path, {"model": "claude-fable-5-2"}),
                             _manifest({"subagents": {"model": "sonnet"}}))
    assert len(lines) == 2
    assert "sets no env.CLAUDE_CODE_SUBAGENT_MODEL; the brief sets subagent model 'sonnet'" in lines[0]
    assert "sets no effortLevel" in lines[1]


def test_orchestrator_max_is_not_compared(tmp_path: Path) -> None:
    live = _live(tmp_path, {**_MATCHING, "effortLevel": "high"})
    assert wc.runtime_drift(live, _manifest({"orchestrator": {"effort": "max"}})) == []


@pytest.mark.parametrize("value", ["x" * 200 + "\nINJECTED", {"nested": "obj"}, "ULTRA level", 3, "sk-live-secret"])
def test_a_live_model_or_unrecognised_level_is_never_echoed(tmp_path: Path, value: object) -> None:
    lines = wc.runtime_drift(_live(tmp_path, {**_MATCHING, "effortLevel": value, "model": value}), _manifest())
    assert len(lines) == 2 and all("is set to another value" in line for line in lines)
    assert not any(s in line for line in lines for s in ("INJECTED", "ULTRA", "nested", "sk-live", "xxxx"))


def test_absent_unreadable_or_symlinked_settings_report_nothing(tmp_path: Path) -> None:
    assert wc.runtime_drift(tmp_path, _manifest()) == []
    (tmp_path / ".claude").mkdir()
    (tmp_path / ".claude" / "settings.json").write_text("{not json", encoding="utf-8")
    assert wc.runtime_drift(tmp_path, _manifest()) == []
    real = tmp_path / "elsewhere.json"
    real.write_text(json.dumps({**_MATCHING, "effortLevel": "high"}), encoding="utf-8")
    (tmp_path / ".claude" / "settings.json").unlink()
    (tmp_path / ".claude" / "settings.json").symlink_to(real)
    assert wc.runtime_drift(tmp_path, _manifest()) == []


def _check_wiring(project: Path, home: Path) -> subprocess.CompletedProcess[str]:
    out = project / ".claude" / "agents"
    out.mkdir(parents=True, exist_ok=True)
    brief = project.parent / "brief.json"
    brief.write_text((REPO / "examples/software-project/brief.json").read_text(encoding="utf-8"), encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if not k.startswith("CLAUDE")}
    env.update({"HOME": str(home), "USERPROFILE": str(home), "PYTHONPATH": str(REPO)})
    return subprocess.run([sys.executable, str(REPO / "build_team.py"), "--description", str(brief),
                           "--framework", "claude", "--output", str(out), "--check-wiring"],
                          capture_output=True, text=True, timeout=120, cwd=str(REPO), env=env)


def test_check_wiring_reports_effort_drift(tmp_path: Path) -> None:
    """Live ``effortLevel: high`` against the default ``medium``: one warning, and the exit code is unchanged."""
    home = tmp_path / "home"
    home.mkdir()
    drift = _check_wiring(_live(tmp_path / "drift", {**_MATCHING, "effortLevel": "high"}), home)
    same = _check_wiring(_live(tmp_path / "same", _MATCHING), home)
    assert drift.stdout.count("effortLevel is 'high'; the brief sets orchestrator effort 'medium'") == 1, \
        drift.stdout[-3000:] + drift.stderr[-2000:]
    assert "effortLevel is" not in same.stdout and "the brief sets orchestrator" not in same.stdout
    assert drift.returncode == same.returncode


def test_a_live_max_effort_level_is_not_echoed_because_effortlevel_cannot_take_it(tmp_path: Path) -> None:
    lines = wc.runtime_drift(_live(tmp_path, {**_MATCHING, "effortLevel": "max"}), _manifest())
    assert lines and "effortLevel is set to another value" in lines[0] and "'max'" not in lines[0]
