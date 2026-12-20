"""Tests for return addressing, pinned coord_ack replies, coord_thread_status, and targeted wakeups."""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from typing import Any

import pytest

from agentteams import _coord_threads, coord_daemon
from agentteams.mcp_servers import coord as mcp_coord
from agentteams.mcp_servers._stdio import ToolError
from agentteams.message_bus import SIMULATION, FeatureDisabledError, MessageBus


def _write_active_session(bus_dir: Path, team: str, conversation_id: str, ls_address: str = "localhost:53664") -> None:
    team_dir = bus_dir / team
    team_dir.mkdir(parents=True, exist_ok=True)
    (team_dir / "active-session.json").write_text(
        json.dumps({"conversation_id": conversation_id, "ls_address": ls_address}),
        encoding="utf-8",
    )


def test_coord_enqueue_stamps_session_conv_id_registers_thread_and_accepts_to_instance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for var in ("ANTIGRAVITY_CONVERSATION_ID", "AGENTTEAMS_INSTANCE_ID", "CLAUDE_SESSION_ID", "CODEX_SESSION_ID"):
        monkeypatch.delenv(var, raising=False)
    bus_dir = tmp_path / "bus"
    _write_active_session(bus_dir, "baseagent", "conv-base-1234")
    _write_active_session(bus_dir, "agentteams", "conv-at-5678")

    sender_cfg = mcp_coord.CoordServerConfig(bus_dir=bus_dir, pinned_team="baseagent", pinned_agent="orchestrator")
    enq = mcp_coord.dispatch_tool(
        "coord_enqueue",
        {
            "recipient": "agentteams",
            "to_agent": "orchestrator",
            "subject": "Status query",
            "body": "Please share message_bus status.",
            "correlation_id": "thread-msgbus-01",
            "message_type": "query",
        },
        None,
        sender_cfg,
    )
    assert enq["from_instance"] == "conv-base-1234"
    # Sender thread ownership is registered immediately in baseagent/active-threads.json
    assert _coord_threads.get_thread_conversation_id(bus_dir, team="baseagent", thread_key="thread-msgbus-01") == "conv-base-1234"

    # Peer replies explicitly targeting the originating conversation via to_instance
    peer_cfg = mcp_coord.CoordServerConfig(bus_dir=bus_dir, pinned_team="agentteams", pinned_agent="orchestrator")
    rep = mcp_coord.dispatch_tool(
        "coord_enqueue",
        {
            "recipient": "baseagent",
            "to_agent": "orchestrator",
            "to_instance": enq["from_instance"],
            "subject": "Re: Status query",
            "body": "Merged in PR #829.",
            "in_reply_to": enq["id"],
            "correlation_id": "thread-msgbus-01",
            "message_type": "reply",
        },
        None,
        peer_cfg,
    )
    assert rep["to_instance"] == "conv-base-1234"
    assert rep["from_instance"] == "conv-at-5678"

    # Invalid to_instance is rejected
    with pytest.raises(ToolError):
        mcp_coord.dispatch_tool(
            "coord_enqueue",
            {"recipient": "baseagent", "to_instance": "../bad/id", "subject": "x", "body": "y"},
            None,
            peer_cfg,
        )


def test_coord_ack_attaches_pinned_reply_artifact_and_swaps_instance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for var in ("ANTIGRAVITY_CONVERSATION_ID", "AGENTTEAMS_INSTANCE_ID", "CLAUDE_SESSION_ID", "CODEX_SESSION_ID"):
        monkeypatch.delenv(var, raising=False)
    bus_dir = tmp_path / "bus"
    _write_active_session(bus_dir, "baseagent", "conv-origin-999")
    sender_cfg = mcp_coord.CoordServerConfig(bus_dir=bus_dir, pinned_team="baseagent", pinned_agent="orchestrator")
    peer_cfg = mcp_coord.CoordServerConfig(
        bus_dir=bus_dir, pinned_team="agentteams", pinned_agent="orchestrator", instance_id="conv-peer-777"
    )

    enq = mcp_coord.dispatch_tool(
        "coord_enqueue",
        {
            "recipient": "agentteams",
            "to_agent": "orchestrator",
            "subject": "Need contract",
            "body": "Send pinned contract.",
            "correlation_id": "thread-ack-art-01",
            "message_type": "query",
        },
        None,
        sender_cfg,
    )
    claimed = mcp_coord.dispatch_tool("coord_claim", {"agent": "orchestrator"}, None, peer_cfg)
    assert claimed["claimed"] is True

    sha = "a" * 64
    rel_path = "~/githubrepositories/agentteams/references/cross-orchestrator-requests/reply.md"
    acked = mcp_coord.dispatch_tool(
        "coord_ack",
        {
            "msg_id": enq["id"],
            "outcome": "closed",
            "reply_body": "Contract attached.",
            "artifact_path": rel_path,
            "artifact_sha256": sha,
        },
        None,
        peer_cfg,
    )
    assert acked["reply"]["notified"] is True
    reply_msg_id = acked["reply_msg_id"]
    assert reply_msg_id

    # Verify the reply envelope in baseagent/new/ carries the artifact and swapped to_instance
    reply_claim = mcp_coord.dispatch_tool("coord_claim", {"agent": "orchestrator"}, None, sender_cfg)
    assert reply_claim["claimed"] is True
    msg = reply_claim["message"]
    assert msg["id"] == reply_msg_id
    assert msg["to_instance"] == "conv-origin-999"
    assert msg["from_instance"] == "conv-peer-777"
    assert msg["artifacts"] == [{"path": rel_path, "sha256": sha}]


def test_message_bus_ack_reply_artifacts_gated_by_features() -> None:
    sha = "b" * 64
    art = [{"path": "~/a.md", "sha256": sha}]

    # SIMULATION disables both ack_replies and artifacts
    sim = MessageBus(features=SIMULATION)
    sim.endpoint("beta").enqueue(recipient="alpha", subject="s", body="b")
    alpha = sim.endpoint("alpha")
    msg = alpha.claim()
    assert msg is not None
    with pytest.raises(FeatureDisabledError, match="artifacts"):
        alpha.ack(msg_id=msg["id"], reply_artifacts=art)

    # With both enabled, reply carries artifacts
    bus = MessageBus(features=dataclasses.replace(SIMULATION, ack_replies=True, artifacts=True))
    bus.endpoint("beta").enqueue(recipient="alpha", subject="s", body="b")
    a2 = bus.endpoint("alpha")
    m2 = a2.claim()
    assert m2 is not None
    res = a2.ack(msg_id=m2["id"], reply_body="done", reply_artifacts=art)
    assert res["reply"]["notified"] is True
    beta_inbox = bus.endpoint("beta").inbox()
    assert len(beta_inbox) == 1
    assert beta_inbox[0]["artifacts"] == art


def test_coord_thread_status_reports_buckets_reply_and_sanitizes_body(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    _write_active_session(bus_dir, "baseagent", "conv-base-42")
    cfg_rw = mcp_coord.CoordServerConfig(bus_dir=bus_dir, multi_team=True)
    cfg_ro = mcp_coord.CoordServerConfig(bus_dir=bus_dir, multi_team=True, read_only=True)

    enq = mcp_coord.dispatch_tool(
        "coord_enqueue",
        {
            "sender": "baseagent",
            "recipient": "agentteams",
            "subject": "Secret subject",
            "body": "UNTRUSTED_BODY_MUST_NOT_APPEAR",
            "correlation_id": "thread-status-01",
            "message_type": "query",
        },
        None,
        cfg_rw,
    )
    status_before = mcp_coord.dispatch_tool(
        "coord_thread_status",
        {"team": "agentteams", "correlation_id": "thread-status-01"},
        None,
        cfg_ro,
    )
    assert status_before["counts"] == {"new": 1, "cur": 0, "done": 0, "dlq": 0}
    assert status_before["has_reply"] is False
    assert status_before["content_authority"] == "tier-6-inert"
    assert "UNTRUSTED_BODY_MUST_NOT_APPEAR" not in json.dumps(status_before)

    # Claim and ack on agentteams -> reply arrives in baseagent/new/
    mcp_coord.dispatch_tool("coord_claim", {"team": "agentteams"}, None, cfg_rw)
    mcp_coord.dispatch_tool(
        "coord_ack",
        {"team": "agentteams", "msg_id": enq["id"], "outcome": "closed", "reply_body": "All set."},
        None,
        cfg_rw,
    )
    status_sender = mcp_coord.dispatch_tool(
        "coord_thread_status",
        {"team": "baseagent", "correlation_id": "thread-status-01"},
        None,
        cfg_ro,
    )
    assert status_sender["counts"]["new"] == 1
    assert status_sender["has_reply"] is True
    assert status_sender["thread_conversation_id"] == "conv-base-42"


def test_daemon_wakeup_prefers_to_instance_and_emits_reply_timeout_notice(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    _write_active_session(bus_dir, "baseagent", "conv-generic-tab", ls_address="localhost:54321")
    _coord_threads.register_thread_session(
        bus_dir,
        team="baseagent",
        thread_key="thread-route-01",
        conversation_id="conv-thread-owner",
        now=1000.0,
    )

    seen_conv_ids: list[str] = []

    def fake_post(url: str, headers: dict[str, str], payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        if url.endswith("/GetConversation"):
            seen_conv_ids.append(str(payload.get("conversationId") or ""))
            return 200, {"conversation": {"state": {"runState": "RUN_STATE_IDLE"}}}
        return 200, {"conversation": {"id": "conv-created-1"}}

    # 1. Explicit non-ephemeral to_instance wins over active-threads and active-session for GetConversation check
    res1 = coord_daemon.dispatch_idle_session_wakeup(
        bus_dir,
        team="baseagent",
        msg_id="m-1",
        to_instance="conv-explicit-target",
        thread_key="thread-route-01",
        dry_run=False,
        http_post=fake_post,
        now=2000.0,  # past 300s active-thread heartbeat so GetConversation probe runs
    )
    assert res1["action"] == "idle-wakeup-refused-unsandboxed"
    assert res1["woken"] is False
    assert seen_conv_ids[-1] == "conv-explicit-target"

    # 2. Ephemeral inst-* falls back to active-threads conversation_id before active-session.json
    _coord_threads.register_thread_session(
        bus_dir,
        team="baseagent",
        thread_key="thread-route-02",
        conversation_id="conv-thread-owner-2",
        now=1000.0,
    )
    res2 = coord_daemon.dispatch_idle_session_wakeup(
        bus_dir,
        team="baseagent",
        msg_id="m-2",
        to_instance="inst-ephemeral",
        thread_key="thread-route-02",
        dry_run=False,
        http_post=fake_post,
        now=3000.0,
    )
    assert res2["action"] == "idle-wakeup-refused-unsandboxed"
    assert res2["woken"] is False
    assert seen_conv_ids[-1] == "conv-thread-owner-2"

    # 3. Exhausted wakeup retries on a query emit a single idempotent timeout error to sender
    state = coord_daemon._read_wakeup_state(bus_dir)
    state["msg_ids"]["m-stuck"] = {"last_ts": 4000.0, "attempts": coord_daemon.DEFAULT_MAX_WAKEUP_ATTEMPTS}
    coord_daemon._write_json_0600(coord_daemon._wakeup_state_path(bus_dir), state)

    res3 = coord_daemon.dispatch_idle_session_wakeup(
        bus_dir,
        team="agentteams",
        msg_id="m-stuck",
        to_agent="orchestrator",
        thread_key="thread-stuck-01",
        sender="baseagent",
        from_agent="orchestrator",
        from_instance="conv-base-origin",
        message_type="query",
        dry_run=False,
        now=4050.0,
    )
    assert res3["action"] == "wakeup-dedup"
    assert res3["notified_sender"] == "baseagent"
    assert res3["timeout_msg_id"]
    # Second call is idempotent (same single error envelope in baseagent/new/)
    res4 = coord_daemon.dispatch_idle_session_wakeup(
        bus_dir,
        team="agentteams",
        msg_id="m-stuck",
        to_agent="orchestrator",
        thread_key="thread-stuck-01",
        sender="baseagent",
        from_agent="orchestrator",
        from_instance="conv-base-origin",
        message_type="query",
        dry_run=False,
        now=4060.0,
    )
    assert res4["timeout_msg_id"] == res3["timeout_msg_id"]
    new_files = list((bus_dir / "baseagent" / "new").glob("*.json"))
    assert len(new_files) == 1
    env = json.loads(new_files[0].read_text(encoding="utf-8"))
    assert env["message_type"] == "error"
    assert env["to_instance"] == "conv-base-origin"
    assert env["in_reply_to"] == "m-stuck"


def test_launchd_plist_flag_validation_and_fleet_status_alerts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import types
    from agentteams import _coord_fleet, _coord_runtime

    fake_help = (
        "usage: python3 -m agentteams.coord_daemon [--bus-dir BUS_DIR] [--team-roots-file F] "
        "[--grace-seconds S] [--poll-interval S] [--idle-wakeup] [--stale-watchdog] [--execute]"
    )

    def fake_run(cmd: list[str], **_kw: Any) -> Any:
        assert "-I" in cmd
        return types.SimpleNamespace(returncode=0, stdout=fake_help, stderr="")

    # Unsupported flag (--auto-spawn-runner) is caught
    bad = _coord_runtime.validate_daemon_program_args(
        ["/fake/py", "-m", "agentteams.coord_daemon", "--idle-wakeup", "--auto-spawn-runner", "auto"],
        run_fn=fake_run,
    )
    assert bad["ok"] is False
    assert bad["unsupported_flags"] == ["--auto-spawn-runner"]

    # Supported flags pass
    good = _coord_runtime.validate_daemon_program_args(
        ["/fake/py", "-m", "agentteams.coord_daemon", "--idle-wakeup", "--stale-watchdog", "--execute"],
        run_fn=fake_run,
    )
    assert good["ok"] is True
    assert good["unsupported_flags"] == []

    # generate_launchd_plist(validate_interpreter=True) refuses broken flags
    monkeypatch.setattr(_coord_runtime, "probe_daemon_supported_flags", lambda *_a, **_kw: {"--bus-dir", "--team-roots-file", "--grace-seconds", "--poll-interval", "--stale-watchdog"})
    with pytest.raises(ValueError, match="--stale-triage"):
        coord_daemon.generate_launchd_plist(
            python_executable="/fake/py",
            bus_dir=tmp_path / "bus",
            teams_file=tmp_path / "teams.json",
            stale_triage=True,
            validate_interpreter=True,
        )

    # inspect_launchd_plist + fleet_status surface both stopped daemon and broken plist in alerts
    plist = tmp_path / "com.agentteams.coord-daemon.plist"
    plist.write_text(
        coord_daemon.generate_launchd_plist(
            python_executable="/fake/py",
            bus_dir=tmp_path / "bus",
            teams_file=tmp_path / "teams.json",
            stale_triage=True,
            validate_interpreter=False,
        ),
        encoding="utf-8",
    )
    report = _coord_fleet.fleet_status(tmp_path / "bus", team_roots_file=tmp_path / "teams.json", plist_path=plist)
    assert report["daemon"]["plist_health"]["ok"] is False
    assert any("coord-daemon plist:" in a and "--stale-triage" in a for a in report["alerts"])
    assert any("coord-daemon:" in a for a in report["alerts"])

