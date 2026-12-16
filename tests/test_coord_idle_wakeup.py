"""Tests for native idle-session wakeup in coord_daemon and coord_agy_hook."""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path
from typing import Any

import pytest

from agentteams import _coord_bus, coord_agy_hook, coord_daemon


def test_default_grace_seconds_is_30() -> None:
    assert coord_daemon.DEFAULT_GRACE_SECONDS == 30.0


def test_register_active_session_0600_no_secrets(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bus_dir = tmp_path / "bus"
    ws = tmp_path / "repo"
    ws.mkdir()
    monkeypatch.setenv("ANTIGRAVITY_CONVERSATION_ID", "conv-123")
    monkeypatch.setenv("ANTIGRAVITY_LS_ADDRESS", "127.0.0.1:41234")
    monkeypatch.setenv("ANTIGRAVITY_PROJECT_ID", "proj-abc")
    monkeypatch.setenv("ANTIGRAVITY_CSRF_TOKEN", "super-secret-token")

    out = coord_agy_hook.register_active_session(bus_dir, team="agentteams", workspace_root=ws)
    assert out is not None
    assert out == bus_dir / "agentteams" / "active-session.json"
    if os.name == "posix":
        assert stat.S_IMODE(out.stat().st_mode) == 0o600
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["conversation_id"] == "conv-123"
    assert data["ls_address"] == "127.0.0.1:41234"
    assert data["project_id"] == "proj-abc"
    assert "super-secret-token" not in out.read_text(encoding="utf-8")


def test_c4_prompt_never_inlines_subject_or_body() -> None:
    prompt = coord_daemon.build_c4_wakeup_prompt("20261210T154619Z-870883e9", "agentteams")
    assert prompt == (
        "Pending unclaimed agentteams-coord message 20261210T154619Z-870883e9 "
        "for agentteams. Inspect via coord_inbox / coord_claim."
    )


def test_idle_wakeup_grace_dedup_and_cooldown(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    ws = tmp_path / "repo"
    ws.mkdir()

    coord_agy_hook.register_active_session(
        bus_dir,
        team="agentteams",
        workspace_root=ws,
        conversation_id="conv-idle-1",
        ls_address="127.0.0.1:41234",
        project_id="proj-1",
    )

    msg1_path = _coord_bus.enqueue_message(
        bus_dir,
        recipient="agentteams",
        sender="infrastructure-management",
        subject="SECRET SUBJECT DO NOT INLINE",
        body="SECRET BODY DO NOT INLINE",
    )
    msg1_id = msg1_path.stem
    mtime = msg1_path.stat().st_mtime

    calls: list[tuple[str, dict[str, Any]]] = []

    def fake_post(url: str, headers: dict[str, str], payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        calls.append((url, payload))
        if url.endswith("/GetConversation"):
            return 200, {"conversation": {"state": {"runState": "RUN_STATE_IDLE"}}}
        return 200, {"conversation": {"id": "conv-new-1"}}

    # Before 30s grace window: grace-wait
    res_wait = coord_daemon.poll_once(
        bus_dir,
        {"agentteams": ws},
        dry_run=False,
        idle_wakeup=True,
        wakeup_http_post=fake_post,
        now=mtime + 10.0,
    )
    assert res_wait[0]["action"] == "grace-wait"
    assert calls == []

    # Past 30s grace window: triggers wakeup with C-4 prompt
    res_wake = coord_daemon.poll_once(
        bus_dir,
        {"agentteams": ws},
        dry_run=False,
        idle_wakeup=True,
        wakeup_http_post=fake_post,
        now=mtime + 35.0,
    )
    assert res_wake[0]["action"] == "idle-wakeup"
    assert res_wake[0]["woken"] is True
    assert "SECRET SUBJECT" not in res_wake[0]["prompt"]
    assert "SECRET BODY" not in res_wake[0]["prompt"]
    assert len(calls) == 2
    assert calls[1][0].endswith("/CreateConversation")

    # Same msg_id again: deduplicated
    res_dedup = coord_daemon.poll_once(
        bus_dir,
        {"agentteams": ws},
        dry_run=False,
        idle_wakeup=True,
        wakeup_http_post=fake_post,
        now=mtime + 120.0,
    )
    assert res_dedup[0]["action"] == "wakeup-dedup"
    assert len(calls) == 2

    # Different msg_id within 60s cooldown: blocked by cooldown
    res_cd = coord_daemon.dispatch_idle_session_wakeup(
        bus_dir,
        team="agentteams",
        msg_id="20261210T160000Z-other",
        dry_run=False,
        http_post=fake_post,
        now=mtime + 50.0,
    )
    assert res_cd["action"] == "wakeup-cooldown"
    assert res_cd["woken"] is False


def test_idle_wakeup_skips_running_session(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    ws = tmp_path / "repo"
    ws.mkdir()
    coord_agy_hook.register_active_session(
        bus_dir,
        team="agentteams",
        workspace_root=ws,
        conversation_id="conv-busy-1",
        ls_address="127.0.0.1:41234",
    )

    def fake_post(url: str, headers: dict[str, str], payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        assert url.endswith("/GetConversation")
        return 200, {"conversation": {"state": {"runState": "RUN_STATE_RUNNING"}}}

    res = coord_daemon.dispatch_idle_session_wakeup(
        bus_dir,
        team="agentteams",
        msg_id="20261210T160000Z-busy",
        dry_run=False,
        http_post=fake_post,
        now=1000.0,
    )
    assert res["action"] == "wakeup-session-busy"
    assert res["woken"] is False


def test_run_hook_falls_back_to_teams_json_reverse_lookup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bus_dir = tmp_path / "bus"
    ws = tmp_path / "repo"
    ws.mkdir()
    teams_file = tmp_path / "teams.json"
    teams_file.write_text(json.dumps({"teams": {"agentteams": str(ws)}}) + "\n", encoding="utf-8")
    if os.name == "posix":
        os.chmod(teams_file, 0o600)

    monkeypatch.setenv("ANTIGRAVITY_CONVERSATION_ID", "conv-fallback-1")
    monkeypatch.setenv("ANTIGRAVITY_LS_ADDRESS", "127.0.0.1:41234")

    coord_agy_hook.run_hook(ws, bus_dir=bus_dir, teams_file=teams_file)
    sess = bus_dir / "agentteams" / "active-session.json"
    assert sess.is_file()
    data = json.loads(sess.read_text(encoding="utf-8"))
    assert data["conversation_id"] == "conv-fallback-1"
