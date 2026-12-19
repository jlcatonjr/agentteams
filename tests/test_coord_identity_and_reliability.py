"""Tests for message bus reliability remediation (P0) and two-level agent identity / lease ownership (P1)."""

from __future__ import annotations

import datetime as _dt
import json
from pathlib import Path
from typing import Any

import pytest

from agentteams import _coord_bus, _coord_dispatch, _coord_identity, _coord_stale_watchdog, coord_agy_hook, coord_daemon
from agentteams.mcp_servers import coord as mcp_coord
from agentteams.mcp_servers._stdio import ToolError


def test_non_routable_coord_watchdog_never_receives_ack_reply_or_dlq_bounce(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    # 1) Acking a coord-watchdog reminder must not enqueue a reply into coord-watchdog/new/
    _coord_bus.enqueue_message(
        bus_dir, recipient="team-a", sender="coord-watchdog", subject="Stale check", body="Check inbox"
    )
    claimed = _coord_bus.claim_message(bus_dir, team="team-a")
    assert claimed is not None
    ack_res = _coord_bus.ack_message(bus_dir, team="team-a", msg_id=claimed["id"], outcome="closed")
    assert ack_res["reply"]["notified"] is False
    assert "non-routable" in ack_res["reply"]["reason"]
    assert not (bus_dir / "coord-watchdog" / "new").exists()

    # 2) Permanent NACK / DLQ of a coord-watchdog reminder must not emit a dlq-bounce to coord-watchdog/new/
    _coord_bus.enqueue_message(
        bus_dir, recipient="team-a", sender="coord-watchdog", subject="Stale check 2", body="Check inbox"
    )
    claimed2 = _coord_bus.claim_message(bus_dir, team="team-a")
    assert claimed2 is not None
    nack_res = _coord_bus.nack_message(
        bus_dir, team="team-a", msg_id=claimed2["id"], reason="expired", permanent=True
    )
    assert nack_res["bounced_to"] is None
    assert not (bus_dir / "coord-watchdog" / "new").exists()


def test_reclaim_expired_records_dlq_reason(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    _coord_bus.enqueue_message(bus_dir, recipient="team-a", sender="team-b", subject="Task", body="Do work")
    claimed = _coord_bus.claim_message(bus_dir, team="team-a", lease_seconds=30)
    assert claimed is not None
    future = _dt.datetime.now(_dt.timezone.utc) + _dt.timedelta(seconds=600)
    res = _coord_bus.reclaim_expired(bus_dir, team="team-a", max_attempts=1, now=future)
    assert claimed["id"] in res["dead_lettered"]
    dlq_env = json.loads((bus_dir / "team-a" / "dlq" / f"{claimed['id']}.json").read_text(encoding="utf-8"))
    assert dlq_env["dlq_reason"] == "max-attempts-exceeded (1)"


def test_stale_watchdog_deduplicates_unclaimed_bus_reminders(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    team_root = tmp_path / "repo-b"
    team_root.mkdir()
    team_dir = bus_dir / "team-b"
    team_dir.mkdir(parents=True)
    (team_dir / "active-sessions.json").write_text(
        json.dumps({"sessions": [{"provider": "claude", "session_id": "s1", "last_activity_ts": 1_000.0}]}),
        encoding="utf-8",
    )

    t1 = 1_000.0 + 10_800.0
    res1 = _coord_stale_watchdog.sweep_stale_sessions(bus_dir, {"team-b": team_root}, dry_run=False, now=t1)
    assert len(res1) == 1
    assert res1[0]["pinged"] is True
    assert len(list((team_dir / "new").glob("*.json"))) == 1

    # Another 3h later with the reminder still unclaimed -> deduplicated, still only 1 message in new/
    t2 = t1 + 10_800.0
    res2 = _coord_stale_watchdog.sweep_stale_sessions(bus_dir, {"team-b": team_root}, dry_run=False, now=t2)
    assert len(res2) == 1
    assert res2[0]["action"] == "stale-ping-dedup"
    assert res2[0]["pinged"] is False
    assert res2[0]["deduped"] is True
    assert len(list((team_dir / "new").glob("*.json"))) == 1


def test_idle_wakeup_refuses_unanchored_session_and_supports_bounded_retry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bus_dir = tmp_path / "bus"
    ws = tmp_path / "repo"
    ws.mkdir()
    monkeypatch.setenv("ANTIGRAVITY_LS_ADDRESS", "127.0.0.1:41234")

    calls: list[str] = []

    def fake_post(url: str, headers: dict[str, str], payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        calls.append(url)
        if url.endswith("/GetConversation"):
            return 200, {"conversation": {"state": {"runState": "RUN_STATE_IDLE"}}}
        return 200, {"conversation": {"id": "conv-woken"}}

    # Without active-session.json (and no explicit ls_address arg): refuse unanchored wakeup
    res_no_sess = coord_daemon.dispatch_idle_session_wakeup(
        bus_dir, team="team-x", msg_id="m1", dry_run=False, http_post=fake_post, now=1_000.0
    )
    assert res_no_sess["action"] == "idle-wakeup-no-session"
    assert res_no_sess["woken"] is False
    assert calls == []

    # Register active-session.json, then test bounded retry (max_wakeup_attempts=2)
    coord_agy_hook.register_active_session(
        bus_dir, team="team-x", workspace_root=ws, conversation_id="conv-1", ls_address="127.0.0.1:41234", project_id="p1"
    )
    r1 = coord_daemon.dispatch_idle_session_wakeup(
        bus_dir, team="team-x", msg_id="m1", dry_run=False, wakeup_retry_seconds=300.0,
        max_wakeup_attempts=2, http_post=fake_post, now=1_000.0,
    )
    assert r1["woken"] is True

    # Within retry window -> suppressed
    r2 = coord_daemon.dispatch_idle_session_wakeup(
        bus_dir, team="team-x", msg_id="m1", dry_run=False, wakeup_retry_seconds=300.0,
        max_wakeup_attempts=2, http_post=fake_post, now=1_100.0,
    )
    assert r2["action"] == "wakeup-dedup"

    # Past retry window -> 2nd attempt fires
    r3 = coord_daemon.dispatch_idle_session_wakeup(
        bus_dir, team="team-x", msg_id="m1", dry_run=False, wakeup_retry_seconds=300.0,
        max_wakeup_attempts=2, http_post=fake_post, now=1_400.0,
    )
    assert r3["woken"] is True

    # Attempts exhausted (2/2) -> suppressed even past retry window
    r4 = coord_daemon.dispatch_idle_session_wakeup(
        bus_dir, team="team-x", msg_id="m1", dry_run=False, wakeup_retry_seconds=300.0,
        max_wakeup_attempts=2, http_post=fake_post, now=2_000.0,
    )
    assert r4["action"] == "wakeup-dedup"


def test_mcp_two_level_agent_identity_claim_ownership_and_ack_swap(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    root_a = tmp_path / "repo-a"
    root_b = tmp_path / "repo-b"
    root_a.mkdir()
    root_b.mkdir()

    cfg_sender = mcp_coord.CoordServerConfig(
        bus_dir=bus_dir, pinned_team="team-a", pinned_agent="repo-liaison", instance_id="inst-sender-1"
    )
    cfg_owner = mcp_coord.CoordServerConfig(
        bus_dir=bus_dir, pinned_team="team-b", pinned_agent="orchestrator", instance_id="inst-owner-1"
    )
    cfg_other = mcp_coord.CoordServerConfig(
        bus_dir=bus_dir, pinned_team="team-b", pinned_agent="orchestrator", instance_id="inst-other-2"
    )

    # Enqueue auto-populates from_agent and from_instance from pinned identity
    enq = mcp_coord.dispatch_tool(
        "coord_enqueue",
        {"recipient": "team-b", "to_agent": "orchestrator", "subject": "Sync", "body": "Please review"},
        root_a,
        cfg_sender,
    )
    assert enq["from_agent"] == "repo-liaison"
    assert enq["from_instance"] == "inst-sender-1"

    # Inbox surfaces resolved agent + instance_id
    inbox = mcp_coord.dispatch_tool("coord_inbox", {}, root_b, cfg_owner)
    assert inbox["agent"] == "orchestrator"
    assert inbox["instance_id"] == "inst-owner-1"
    assert inbox["count"] == 1

    # Claim stamps claimed_by
    claimed = mcp_coord.dispatch_tool("coord_claim", {}, root_b, cfg_owner)
    assert claimed["claimed"] is True
    msg = claimed["message"]
    assert msg["claimed_by"] == {"agent": "orchestrator", "instance_id": "inst-owner-1"}

    # Different instance cannot renew, nack, or ack without force=True
    with pytest.raises(ToolError, match="Lease ownership mismatch"):
        mcp_coord.dispatch_tool("coord_renew_lease", {"msg_id": msg["id"]}, root_b, cfg_other)
    with pytest.raises(ToolError, match="Lease ownership mismatch"):
        mcp_coord.dispatch_tool("coord_nack", {"msg_id": msg["id"], "reason": "steal"}, root_b, cfg_other)
    with pytest.raises(ToolError, match="Lease ownership mismatch"):
        mcp_coord.dispatch_tool("coord_ack", {"msg_id": msg["id"], "outcome": "closed"}, root_b, cfg_other)

    # Owner succeeds on renew and ack, and completion reply swaps agent + instance identity
    renewed = mcp_coord.dispatch_tool("coord_renew_lease", {"msg_id": msg["id"], "extend_seconds": 120}, root_b, cfg_owner)
    assert renewed["lease_renewals"] == 1

    acked = mcp_coord.dispatch_tool(
        "coord_ack", {"msg_id": msg["id"], "outcome": "closed", "reply_body": "Reviewed"}, root_b, cfg_owner
    )
    assert acked["reply"]["notified"] is True
    reply_path = bus_dir / "team-a" / "new" / f"{acked['reply_msg_id']}.json"
    reply_env = json.loads(reply_path.read_text(encoding="utf-8"))
    assert reply_env["from_agent"] == "orchestrator"
    assert reply_env["to_agent"] == "repo-liaison"
    assert reply_env["from_instance"] == "inst-owner-1"
    assert reply_env["to_instance"] == "inst-sender-1"


def test_hook_check_agent_filtering_and_cross_provider_heartbeat(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    ws = tmp_path / "repo"
    ws.mkdir()

    _coord_bus.enqueue_message(
        bus_dir, recipient="team-a", sender="team-b", to_agent="security", subject="Sec", body="Sec task"
    )
    _coord_bus.enqueue_message(
        bus_dir, recipient="team-a", sender="team-b", to_agent="orchestrator", subject="Orch", body="Orch task"
    )
    _coord_bus.enqueue_message(
        bus_dir, recipient="team-a", sender="team-b", subject="Broadcast", body="Team broadcast"
    )

    res = _coord_dispatch.hook_check(
        None, team="team-a", bus_dir=bus_dir, workspace_root=ws, agent="orchestrator", provider="claude"
    )
    # Sees orchestrator + broadcast, excludes security-targeted message
    assert res["count"] == 2
    subjects = {it["subject"] for it in res["items"]}
    assert subjects == {"Orch", "Broadcast"}

    # Cross-provider active-sessions.json heartbeat recorded
    sessions_file = bus_dir / "team-a" / _coord_identity.ACTIVE_SESSIONS_FILENAME
    assert sessions_file.is_file()
    data = json.loads(sessions_file.read_text(encoding="utf-8"))
    assert data["sessions"][0]["provider"] == "claude"
    assert data["sessions"][0]["agent"] == "orchestrator"


def test_standard_workflow_templates_integrate_bus_checking_and_agent_ids() -> None:
    root = Path(__file__).resolve().parents[1]
    wf_ref = (root / "agentteams/templates/universal/orchestrator-workflows.reference.template.md").read_text(encoding="utf-8")
    liaison = (root / "agentteams/templates/universal/repo-liaison.template.md").read_text(encoding="utf-8")
    coord_ref = (root / "agentteams/templates/universal/cross-agent-coordination.reference.template.md").read_text(encoding="utf-8")

    assert "Coordination bus intake check" in wf_ref
    assert "7d. **Coordination bus closeout" in wf_ref
    assert 'from_agent="repo-liaison"' in liaison
    assert 'to_agent="orchestrator"' in liaison
    assert "Two-level agent identity & lease ownership" in coord_ref


def test_unpinned_mcp_server_guarantees_default_from_agent_and_instance_id(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    root_a = tmp_path / "repo-a"
    root_b = tmp_path / "repo-b"
    root_a.mkdir()
    root_b.mkdir()

    # Neither server pins --agent; both still guarantee from_agent="orchestrator" and a minted instance_id
    cfg_a = mcp_coord.CoordServerConfig(bus_dir=bus_dir, pinned_team="team-a")
    cfg_b = mcp_coord.CoordServerConfig(bus_dir=bus_dir, pinned_team="team-b")

    enq = mcp_coord.dispatch_tool(
        "coord_enqueue",
        {"recipient": "team-b", "subject": "Ping", "body": "Guaranteed identity"},
        root_a,
        cfg_a,
    )
    assert enq["from_agent"] == "orchestrator"
    assert enq["from_instance"] == cfg_a.instance_id

    inbox = mcp_coord.dispatch_tool("coord_inbox", {}, root_b, cfg_b)
    assert inbox["agent"] == "orchestrator"
    assert inbox["instance_id"] == cfg_b.instance_id

    claimed = mcp_coord.dispatch_tool("coord_claim", {}, root_b, cfg_b)
    assert claimed["claimed"] is True
    assert claimed["agent"] == "orchestrator"
    assert claimed["instance_id"] == cfg_b.instance_id
    assert claimed["message"]["claimed_by"] == {"agent": "orchestrator", "instance_id": cfg_b.instance_id}

    # Owner can ack cleanly without force
    acked = mcp_coord.dispatch_tool("coord_ack", {"msg_id": claimed["message"]["id"], "outcome": "closed"}, root_b, cfg_b)
    assert acked["status"] == "closed"


@pytest.mark.parametrize("op", ["coord_renew_lease", "coord_nack", "coord_ack"])
@pytest.mark.parametrize("pinned", ["", "author"])
def test_claim_for_a_named_agent_is_owned_by_the_claiming_instance(tmp_path: Path, op: str, pinned: str) -> None:
    """The server that claimed for ``agent="reviewer"`` can finish the message; another instance still cannot."""
    bus = tmp_path / "bus"
    owner, other = (
        mcp_coord.CoordServerConfig(bus_dir=bus, pinned_team="beta", instance_id=inst,
                                    **({"pinned_agent": pinned} if pinned else {}))
        for inst in ("inst-1", "inst-2")
    )
    _coord_bus.enqueue_message(bus, sender="alpha", recipient="beta", subject="s", body="b", to_agent="reviewer")
    claimed = mcp_coord.dispatch_tool("coord_claim", {"agent": "reviewer"}, tmp_path, owner)["message"]
    assert claimed["claimed_by"] == {"agent": "reviewer", "instance_id": "inst-1"}
    args = {"msg_id": claimed["id"], **({"reason": "r"} if op == "coord_nack" else {})}
    with pytest.raises(ToolError, match="claimed by instance"):
        mcp_coord.dispatch_tool(op, args, tmp_path, other)
    mcp_coord.dispatch_tool(op, args, tmp_path, owner)


def test_agents_are_compared_only_when_an_instance_id_is_missing() -> None:
    owned = {"claimed_by": {"agent": "reviewer", "instance_id": "inst-1"}}
    _coord_identity.check_claim_owner(owned, agent="orchestrator", instance_id="inst-1")
    with pytest.raises(ValueError, match="claimed by agent"):
        _coord_identity.check_claim_owner(owned, agent="orchestrator")
    with pytest.raises(ValueError, match="claimed by agent"):
        _coord_identity.check_claim_owner(
            {"claimed_by": {"agent": "reviewer"}}, agent="orchestrator", instance_id="inst-1")
