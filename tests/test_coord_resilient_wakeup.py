"""Integration tests for resilient Layer 1 + Layer 2 coord_daemon wakeups."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from agentteams import _coord_bus, _coord_runtime, coord_daemon


class _FakeProc:
    def __init__(self, pid: int = 424242) -> None:
        self.pid = pid


def test_host_wide_agy_runtime_overrides_stale_team_port_and_sends_csrf(tmp_path: Path) -> None:
    bus = tmp_path / "bus"
    team_dir = bus / "baseagent"
    team_dir.mkdir(parents=True)
    # Stale pre-reboot per-team port, no project_id in active-session.json
    (team_dir / "active-session.json").write_text(
        json.dumps(
            {
                "conversation_id": "conv-old",
                "ls_address": "localhost:53664",
                "project_id": "",
                "workspace_root": str(tmp_path / "baseAgent"),
            }
        ),
        encoding="utf-8",
    )
    # Fresh host-wide runtime + persisted team project_id
    _coord_runtime.publish_agy_runtime(bus, ls_address="localhost:55364", csrf_token="tok-live-123", source="test", now=1000.0)
    _coord_runtime.record_team_project(bus, team="baseagent", project_id="proj-baseagent-uuid", now=1000.0)

    calls: list[tuple[str, dict[str, str], dict[str, Any]]] = []

    def fake_post(url: str, headers: dict[str, str], payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        calls.append((url, headers, payload))
        if url.endswith("/GetConversation"):
            return 200, {"conversation": {"state": {"runState": "RUN_STATE_IDLE"}}}
        return 200, {"conversation": {"id": "conv-new-1"}}

    res = coord_daemon.dispatch_idle_session_wakeup(
        bus,
        team="baseagent",
        msg_id="msg-1",
        to_agent="orchestrator",
        dry_run=False,
        http_post=fake_post,
        now=1005.0,
    )
    assert res["woken"] is True
    assert res["action"] == "idle-wakeup"
    assert res["conversation_id"] == "conv-new-1"
    create_url, create_headers, create_payload = calls[-1]
    assert create_url == "http://localhost:55364/product.v1.ConversationService/CreateConversation"
    assert create_headers["x-antigravity-csrf-token"] == "tok-live-123"
    assert create_payload["projectId"] == "proj-baseagent-uuid"


def test_error_backoff_suppresses_repeated_http_zero_storms(tmp_path: Path) -> None:
    bus = tmp_path / "bus"
    team_dir = bus / "baseagent"
    team_dir.mkdir(parents=True)
    (team_dir / "active-session.json").write_text(
        json.dumps({"conversation_id": "conv-1", "ls_address": "localhost:53664", "project_id": "proj-1"}),
        encoding="utf-8",
    )

    post_count = 0

    def dead_post(url: str, headers: dict[str, str], payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        nonlocal post_count
        post_count += 1
        return 0, {"error": "connection refused"}

    r1 = coord_daemon.dispatch_idle_session_wakeup(
        bus, team="baseagent", msg_id="msg-err", dry_run=False, http_post=dead_post, now=1000.0
    )
    assert r1["action"] == "idle-wakeup-error"
    assert r1["woken"] is False
    first_count = post_count

    # 5 seconds later: must be in backoff without issuing any HTTP call
    r2 = coord_daemon.dispatch_idle_session_wakeup(
        bus, team="baseagent", msg_id="msg-err", dry_run=False, http_post=dead_post, now=1005.0
    )
    assert r2["action"] == "wakeup-error-backoff"
    assert r2["woken"] is False
    assert r2["retry_in_seconds"] > 0
    assert post_count == first_count


def test_missing_project_id_triggers_layer2_headless_fallback(tmp_path: Path) -> None:
    bus = tmp_path / "bus"
    ws = tmp_path / "baseAgent"
    ws.mkdir()
    (bus / "baseagent").mkdir(parents=True)
    (bus / "baseagent" / "active-session.json").write_text(
        json.dumps({"conversation_id": "conv-1", "ls_address": "localhost:55364", "project_id": ""}),
        encoding="utf-8",
    )
    fake_cli = tmp_path / "fake-claude"
    fake_cli.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    fake_cli.chmod(0o755)

    spawned: list[dict[str, Any]] = []

    def fake_popen(argv: list[str], **kwargs: Any) -> _FakeProc:
        spawned.append({"argv": argv, "cwd": kwargs.get("cwd"), "env": kwargs.get("env")})
        return _FakeProc(pid=999991)

    res = coord_daemon.dispatch_idle_session_wakeup(
        bus,
        team="baseagent",
        msg_id="msg-unanchored",
        to_agent="orchestrator",
        dry_run=False,
        workspace_root=ws,
        fallback_runner=[str(fake_cli), "-p"],
        fallback_popen=fake_popen,
        now=2000.0,
    )
    assert res["woken"] is True
    assert res["action"] == "fallback-wakeup"
    assert "project_id" in res["fallback_reason"]
    assert len(spawned) == 1
    assert spawned[0]["cwd"] == str(ws)
    assert spawned[0]["env"]["AGENTTEAMS_TEAM"] == "baseagent"
    assert spawned[0]["env"]["AGENTTEAMS_AGENT_ID"] == "orchestrator"


def test_http_zero_triggers_layer2_fallback_in_poll_once(tmp_path: Path) -> None:
    bus = tmp_path / "bus"
    ws = tmp_path / "baseAgent"
    ws.mkdir()
    _coord_bus.enqueue_message(
        bus,
        sender="agentteams",
        recipient="baseagent",
        subject="Evaluate Exp 3 and 4",
        body="Please check Experiment 3 and 4 state.",
        to_agent="orchestrator",
    )
    (bus / "baseagent" / "active-session.json").write_text(
        json.dumps({"conversation_id": "conv-1", "ls_address": "localhost:53664", "project_id": "proj-1"}),
        encoding="utf-8",
    )
    fake_cli = tmp_path / "fake-claude"
    fake_cli.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    fake_cli.chmod(0o755)

    def dead_post(url: str, headers: dict[str, str], payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        return 0, {"error": "refused"}

    def fake_popen(argv: list[str], **kwargs: Any) -> _FakeProc:
        return _FakeProc(pid=999992)

    results = coord_daemon.poll_once(
        bus,
        {"baseagent": ws},
        grace_seconds=0.0,
        dry_run=False,
        idle_wakeup=True,
        wakeup_http_post=dead_post,
        fallback_runner=[str(fake_cli), "-p"],
        fallback_popen=fake_popen,
        now=3000.0,
    )
    fb = [r for r in results if r.get("action") == "fallback-wakeup"]
    assert len(fb) == 1
    assert fb[0]["woken"] is True
    assert fb[0]["team"] == "baseagent"
    assert fb[0]["fallback_reason"] == "antigravity http_status=0"


def test_generate_launchd_plist_emits_fallback_runner_tokens(tmp_path: Path) -> None:
    xml = coord_daemon.generate_launchd_plist(
        teams_file=tmp_path / "teams.json",
        bus_dir=tmp_path / "bus",
        idle_wakeup=True,
        fallback_runner=["auto"],
        execute=True,
    )
    assert "<string>--idle-wakeup</string>" in xml
    assert "<string>--fallback-runner</string>" in xml
    assert "<string>auto</string>" in xml
    assert "<string>--execute</string>" in xml
