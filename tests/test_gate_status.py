"""Whether the project's Claude settings wire the gate is visible: ``gate_status``, the ``--doctor`` line, the NOTE.

The gate checks content-bearing writes only once its ``hooks.PreToolUse`` entry is merged into the live Claude
settings, with no ``disableAllHooks``. Before, only ``--check-wiring`` said so. ``gate_status`` reads files only:
it starts no process (the interpreter check runs Python in the hooks dir, which an agent can write), and it says
what it does not check rather than claiming the gate runs.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from agentteams import doctor
from agentteams.frameworks import _claude_wiring_check as wc

_EXAMPLE = Path(__file__).resolve().parents[1] / "agentteams/templates/universal/hooks/settings.hooks.example.json"
_SECRET = "sk-live-do-not-echo"


@pytest.fixture
def team(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A Claude project with the gate emitted (hook script and example), nothing merged."""
    hooks = tmp_path / ".claude" / "hooks"
    hooks.mkdir(parents=True)
    (hooks / wc.GATE_SCRIPT).write_text("# gate\n", encoding="utf-8")
    (tmp_path / ".claude" / "settings.hooks.example.json").write_text(_EXAMPLE.read_text(encoding="utf-8"))
    return tmp_path


def _live(root: Path, data: dict, name: str = "settings.json") -> None:
    (root / ".claude" / name).write_text(json.dumps({**data, "env": {"KEY": _SECRET}}), encoding="utf-8")


def _merged() -> dict:
    return {"hooks": json.loads(_EXAMPLE.read_text(encoding="utf-8"))["hooks"]}


def test_gate_status_is_wired_with_the_example_entry_merged(team: Path) -> None:
    """Negative control: the exact example entry and a hook script read as wired in project settings, no more."""
    _live(team, _merged())
    assert wc.gate_status(team) == ("wired in project settings", [])


def test_gate_status_starts_no_process(team: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """An agent can plant .claude/hooks/agentteams.py; gate_status must never run Python (or anything) there."""
    started: list[object] = []

    def _refuse(*args, **kwargs):
        started.append(args)
        raise AssertionError("gate_status started a process")

    monkeypatch.setattr(subprocess, "Popen", _refuse)
    (team / ".claude" / "hooks" / "agentteams.py").write_text("raise SystemExit('planted')\n", encoding="utf-8")
    for live in ({}, _merged()):
        _live(team, live)
        assert wc.gate_status(team) is not None
    assert started == []
    # Negative control: the patch does catch a process start.
    with pytest.raises(AssertionError, match="started a process"):
        subprocess.run(["true"], check=False)


def test_gate_status_reports_not_wired_without_the_hook_entry(team: Path) -> None:
    _live(team, {"permissions": {"deny": ["Read(./.env)"]}})
    status, reasons = wc.gate_status(team)
    assert status == "NOT WIRED" and reasons == [
        "no hooks.PreToolUse entry in .claude/settings.json or settings.local.json runs the gate"]
    assert not any(_SECRET in r for r in reasons)


def test_gate_status_reports_not_wired_with_a_narrower_matcher(team: Path) -> None:
    entry = _merged()
    entry["hooks"]["PreToolUse"][0]["matcher"] = "Write"
    _live(team, entry)
    assert wc.gate_status(team)[0] == "NOT WIRED"


@pytest.mark.parametrize("where", ["settings.json", "settings.local.json"])
def test_gate_status_reports_not_wired_with_disable_all_hooks(team: Path, where: str) -> None:
    _live(team, _merged())
    if where == "settings.json":
        _live(team, {**_merged(), "disableAllHooks": True})
    else:
        _live(team, {"disableAllHooks": True}, name=where)
    assert wc.gate_status(team) == ("NOT WIRED", ["disableAllHooks is true in the project settings"])


def test_gate_status_reports_not_wired_when_the_hook_script_is_missing(team: Path) -> None:
    _live(team, _merged())
    (team / ".claude" / "hooks" / wc.GATE_SCRIPT).unlink()
    assert wc.gate_status(team) == ("NOT WIRED", [f"the hook script .claude/hooks/{wc.GATE_SCRIPT} is missing"])


def test_gate_status_is_unknown_when_settings_are_unreadable(team: Path) -> None:
    (team / ".claude" / "settings.json").write_text("{not json", encoding="utf-8")
    assert wc.gate_status(team)[0] == "UNKNOWN"


def test_gate_status_is_none_where_no_gate_was_emitted(tmp_path: Path) -> None:
    assert wc.gate_status(tmp_path) is None


def test_doctor_prints_the_gate_line(team: Path, capsys) -> None:
    """Both states; a WARN line never changes the exit code."""
    assert doctor.run_doctor(str(team)) == 0
    out = capsys.readouterr().out
    assert "Constitutional gate\n  !  WARN constitutional gate: NOT WIRED (no hooks.PreToolUse entry" in out
    _live(team, _merged())
    assert doctor.run_doctor(str(team)) == 0
    out = capsys.readouterr().out
    assert f"Constitutional gate\n  ℹ  constitutional gate: wired in project settings ({wc.GATE_NOT_CHECKED})" in out
    assert "ACTIVE" not in out and "user-level and managed Claude settings" in out


def test_doctor_has_no_gate_section_without_a_gate(tmp_path: Path, capsys) -> None:
    doctor.run_doctor(str(tmp_path))
    assert "Constitutional gate" not in capsys.readouterr().out


def test_update_notes_gate_not_active_once(team: Path, capsys) -> None:
    """The render/update advisory path prints one NOTE for an inactive gate, and none once it is active."""
    from agentteams.cli.generate_helpers import _apply_sibling_team_denies

    agents = team / ".claude" / "agents"
    agents.mkdir()
    _apply_sibling_team_denies({"framework": "claude"}, team, agents)
    err = capsys.readouterr().err
    assert err.count("NOTE: constitutional gate: NOT WIRED") == 1 and "--check-wiring" in err
    _live(team, _merged())
    _apply_sibling_team_denies({"framework": "claude"}, team, agents)
    assert "constitutional gate" not in capsys.readouterr().err


def test_the_note_is_for_claude_teams_only(team: Path, capsys) -> None:
    assert wc.print_gate_inactive_note({"framework": "copilot-vscode"}, team) is False
    assert capsys.readouterr().err == ""
