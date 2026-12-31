"""Tests for #897: guarded --prune for retired archetypes (backup, prunable, markers, hand-edit preview)."""

from __future__ import annotations

from pathlib import Path

import pytest

import build_team
from agentteams import _prune_guard as pg
from agentteams import backup
from agentteams.cli import frozen_render, security_gate


def _generated_agent(extra_hand_edit: str = "") -> str:
    body = (
        "---\nname: retired-helper\ndescription: test\n---\n\n"
        "<!-- AGENTTEAMS:BEGIN role_body v=1 -->\nGenerated role text.\n<!-- AGENTTEAMS:END role_body -->\n"
    )
    if extra_hand_edit:
        body += f"\n## Project Notes\n\n{extra_hand_edit}\n"
    return body


def test_generation_marker_skips_hand_authored_files(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / ".github" / "agents"
    out.mkdir(parents=True)
    gen = out / "retired.agent.md"
    gen.write_text(_generated_agent(), encoding="utf-8")
    bespoke = out / "bespoke.agent.md"
    bespoke.write_text("# Hand-authored bespoke agent\nDo not delete.\n", encoding="utf-8")

    plan = pg.plan_guarded_prune([{"path": "retired.agent.md"}, {"path": "bespoke.agent.md"}], out)
    assert plan.eligible == (gen,)
    assert plan.skipped_no_marker == (bespoke,)

    rc = build_team._prune_removed_files(
        [{"path": "retired.agent.md"}, {"path": "bespoke.agent.md"}], out, yes=True, dry_run=True
    )
    assert rc == 0
    captured = capsys.readouterr().out
    assert "[skip: no generation marker] bespoke.agent.md" in captured
    assert "retired.agent.md" in captured
    assert gen.exists() and bespoke.exists()


def test_hand_edited_region_preview_in_dry_run(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / ".github" / "agents"
    out.mkdir(parents=True)
    gen = out / "retired.agent.md"
    gen.write_text(_generated_agent("Custom domain rule added by operator."), encoding="utf-8")

    rc = pg.execute_guarded_prune([{"path": "retired.agent.md"}], out, yes=True, dry_run=True)
    assert rc == 0
    captured = capsys.readouterr().out
    assert "1 hand-edited line(s) outside fences" in captured
    assert "Custom domain rule added by operator." in captured
    assert gen.exists()


def test_live_prune_creates_pre_delete_backup_and_fails_closed_if_backup_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = tmp_path / ".github" / "agents"
    out.mkdir(parents=True)
    gen = out / "retired.agent.md"
    gen.write_text(_generated_agent(), encoding="utf-8")
    monkeypatch.setattr(security_gate, "_assert_destructive_action_allowed", lambda *a, **kw: None)

    # 1. Fail closed when backup fails: file must NOT be deleted.
    monkeypatch.setattr(backup, "backup_output_dir", lambda *a, **kw: backup.BackupResult())
    rc_fail = pg.execute_guarded_prune([{"path": "retired.agent.md"}], out, yes=True, dry_run=False)
    assert rc_fail == 1
    assert gen.exists()

    # 2. Succeed with real backup: backup created before deletion, file removed.
    monkeypatch.undo()
    monkeypatch.setattr(security_gate, "_assert_destructive_action_allowed", lambda *a, **kw: None)
    rc_ok = pg.execute_guarded_prune([{"path": "retired.agent.md"}], out, yes=True, dry_run=False)
    assert rc_ok == 0
    assert not gen.exists()
    backups = backup.list_backups(out)
    assert len(backups) == 1
    assert backups[0][2] >= 1


def test_prunable_and_guard_exclude_adopted_agents(tmp_path: Path) -> None:
    import json

    out = tmp_path / ".github" / "agents"
    (out / "references").mkdir(parents=True)
    adopted = out / "adopted.agent.md"
    retired = out / "retired.agent.md"
    adopted.write_text(_generated_agent(), encoding="utf-8")
    retired.write_text(_generated_agent(), encoding="utf-8")
    (out / "references" / "build-log.json").write_text(
        json.dumps({"adopted_agents": [{"path": "adopted.agent.md", "id": "adopted"}]}), encoding="utf-8"
    )
    removed = [{"path": "adopted.agent.md"}, {"path": "retired.agent.md"}]
    kept = frozen_render.prunable({}, removed, out)
    plan = pg.plan_guarded_prune(kept, out)
    assert plan.eligible == (retired,)
    assert plan.skipped_no_marker == (adopted,)
