"""The constitutional gate's live state is visible: ``gate_status``, the ``--doctor`` line and the render NOTE.

The gate checks content-bearing writes only once its ``hooks.PreToolUse`` entry is merged into the live Claude
settings, with no ``disableAllHooks``, and with an interpreter that imports agentteams. Before, only
``--check-wiring`` said so; a team whose gate never ran looked the same as one whose gate did.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from agentteams import doctor
from agentteams.frameworks import _claude_wiring_check as wc
from agentteams.frameworks import claude

_EXAMPLE = Path(__file__).resolve().parents[1] / "agentteams/templates/universal/hooks/settings.hooks.example.json"
_SECRET = "sk-live-do-not-echo"


@pytest.fixture
def team(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A Claude project with the gate emitted (hook script and example), nothing merged, a working interpreter."""
    hooks = tmp_path / ".claude" / "hooks"
    hooks.mkdir(parents=True)
    (hooks / wc.GATE_SCRIPT).write_text("# gate\n", encoding="utf-8")
    (tmp_path / ".claude" / "settings.hooks.example.json").write_text(_EXAMPLE.read_text(encoding="utf-8"))
    monkeypatch.setattr(claude, "verify_gate_interpreter", lambda root, framework="claude": (True, []))
    return tmp_path


def _live(root: Path, data: dict, name: str = "settings.json") -> None:
    (root / ".claude" / name).write_text(json.dumps({**data, "env": {"KEY": _SECRET}}), encoding="utf-8")


def _merged() -> dict:
    return {"hooks": json.loads(_EXAMPLE.read_text(encoding="utf-8"))["hooks"]}


def test_gate_status_is_active_with_the_example_entry_merged(team: Path) -> None:
    """Negative control: the exact example entry, a hook script and an interpreter make the gate ACTIVE."""
    _live(team, _merged())
    assert wc.gate_status(team) == ("ACTIVE", [])


def test_gate_status_reports_not_active_without_the_hook_entry(team: Path) -> None:
    _live(team, {"permissions": {"deny": ["Read(./.env)"]}})
    status, reasons = wc.gate_status(team)
    assert status == "NOT ACTIVE" and reasons == ["no hooks.PreToolUse entry in .claude/settings.json runs the gate"]
    assert not any(_SECRET in r for r in reasons)


def test_gate_status_reports_not_active_with_a_narrower_matcher(team: Path) -> None:
    entry = _merged()
    entry["hooks"]["PreToolUse"][0]["matcher"] = "Write"
    _live(team, entry)
    assert wc.gate_status(team)[0] == "NOT ACTIVE"


@pytest.mark.parametrize("where", ["settings.json", "settings.local.json"])
def test_gate_status_reports_not_active_with_disable_all_hooks(team: Path, where: str) -> None:
    _live(team, _merged())
    if where == "settings.json":
        _live(team, {**_merged(), "disableAllHooks": True})
    else:
        _live(team, {"disableAllHooks": True}, name=where)
    assert wc.gate_status(team) == ("NOT ACTIVE", ["disableAllHooks is true"])


def test_gate_status_reports_not_active_without_a_usable_interpreter(team: Path, monkeypatch) -> None:
    _live(team, _merged())
    monkeypatch.setattr(claude, "verify_gate_interpreter", lambda root, framework="claude": (False, [_SECRET]))
    assert wc.gate_status(team) == ("NOT ACTIVE", ["no interpreter the gate tries can import agentteams"])


def test_gate_status_reports_not_active_when_the_hook_script_is_missing(team: Path) -> None:
    _live(team, _merged())
    (team / ".claude" / "hooks" / wc.GATE_SCRIPT).unlink()
    assert wc.gate_status(team) == ("NOT ACTIVE", [f"the hook script .claude/hooks/{wc.GATE_SCRIPT} is missing"])


def test_gate_status_is_unknown_when_settings_are_unreadable(team: Path) -> None:
    (team / ".claude" / "settings.json").write_text("{not json", encoding="utf-8")
    assert wc.gate_status(team)[0] == "UNKNOWN"


def test_gate_status_is_none_where_no_gate_was_emitted(tmp_path: Path) -> None:
    assert wc.gate_status(tmp_path) is None


def test_doctor_prints_the_gate_line(team: Path, capsys) -> None:
    """Both states; a WARN line never changes the exit code."""
    assert doctor.run_doctor(str(team)) == 0
    out = capsys.readouterr().out
    assert "Constitutional gate\n  !  WARN constitutional gate: NOT ACTIVE (no hooks.PreToolUse entry" in out
    _live(team, _merged())
    assert doctor.run_doctor(str(team)) == 0
    assert "Constitutional gate\n  ✓  constitutional gate: ACTIVE" in capsys.readouterr().out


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
    assert err.count("NOTE: constitutional gate: NOT ACTIVE") == 1 and "--check-wiring" in err
    _live(team, _merged())
    _apply_sibling_team_denies({"framework": "claude"}, team, agents)
    assert "constitutional gate" not in capsys.readouterr().err


def test_the_note_is_for_claude_teams_only(team: Path, capsys) -> None:
    assert wc.print_gate_inactive_note({"framework": "copilot-vscode"}, team) is False
    assert capsys.readouterr().err == ""
