"""Tests for agentteams-coord Protocol v2 (Phase A: P1-P3 + P5 persistent task-owner routing)."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Any

import pytest

from agentteams import _coord_bus, _coord_crypto, _coord_threads, coord_daemon
from agentteams.mcp_servers import coord as coord_mcp
from agentteams.mcp_servers._coord_tools import _tool_defs


def _make_cfg(bus_dir: Path) -> coord_mcp.CoordServerConfig:
    return coord_mcp.CoordServerConfig(
        bus_dir=bus_dir,
        read_only=False,
        allow_peer_pointers=False,
        multi_team=True,
    )


def test_p1_renew_lease_prevents_reclaim(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    _coord_bus.enqueue_message(
        bus_dir, recipient="team-b", sender="team-a", subject="Long task", body="Still running"
    )
    claimed = _coord_bus.claim_message(bus_dir, team="team-b", lease_seconds=60)
    assert claimed is not None
    msg_id = claimed["id"]

    t_renew = dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=50)
    res = _coord_bus.renew_lease(bus_dir, team="team-b", msg_id=msg_id, extend_seconds=600, now=t_renew)
    assert res["lease_seconds"] == 600
    assert res["lease_renewals"] == 1

    # 100s after original claim (only 50s after renewal) -> must NOT be reclaimed
    t_check = t_renew + dt.timedelta(seconds=50)
    rec = _coord_bus.reclaim_expired(bus_dir, team="team-b", max_attempts=3, now=t_check)
    assert rec == {"reclaimed": [], "dead_lettered": []}
    assert (bus_dir / "team-b" / "cur" / f"{msg_id}.json").is_file()

    # Bounds check
    with pytest.raises(ValueError):
        _coord_bus.renew_lease(bus_dir, team="team-b", msg_id=msg_id, extend_seconds=10)


def test_p1_nack_with_not_before_and_permanent_dlq(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    _coord_bus.enqueue_message(
        bus_dir, recipient="team-b", sender="team-a", subject="Deferrable", body="Try later"
    )
    claimed = _coord_bus.claim_message(bus_dir, team="team-b", lease_seconds=60)
    assert claimed is not None
    msg_id = claimed["id"]

    t0 = dt.datetime(2026, 12, 15, 15, 0, 0, tzinfo=dt.timezone.utc)
    nack = _coord_bus.nack_message(
        bus_dir, team="team-b", msg_id=msg_id, reason="waiting on CI", retry_after_seconds=120, now=t0
    )
    assert nack["action"] == "requeued"
    assert nack["not_before"] == "2026-12-15T15:02:00Z"

    # Before not_before -> claim_message skips it
    assert _coord_bus.claim_message(bus_dir, team="team-b", now=t0 + dt.timedelta(seconds=60)) is None

    # After not_before -> claimable again
    claimed2 = _coord_bus.claim_message(bus_dir, team="team-b", now=t0 + dt.timedelta(seconds=125))
    assert claimed2 is not None and claimed2["id"] == msg_id

    # Permanent NACK -> moves directly to dlq/ and emits dlq-bounce to team-a
    perm = _coord_bus.nack_message(
        bus_dir, team="team-b", msg_id=msg_id, reason="unsupported schema", permanent=True, now=t0
    )
    assert perm["action"] == "dlq"
    assert perm["bounced_to"] == "team-a"
    assert (bus_dir / "team-b" / "dlq" / f"{msg_id}.json").is_file()
    bounces = list((bus_dir / "team-a" / "new").glob("*.json"))
    assert len(bounces) == 1
    b_env = json.loads(bounces[0].read_text(encoding="utf-8"))
    assert b_env["message_type"] == "dlq-bounce"
    assert b_env["in_reply_to"] == msg_id


def test_p2_priority_ordering_ttl_expiry_and_filtered_wait(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    t0 = dt.datetime(2026, 12, 15, 15, 0, 0, tzinfo=dt.timezone.utc)

    _coord_bus.enqueue_message(
        bus_dir,
        recipient="team-b",
        sender="team-a",
        subject="Low prio",
        body="Low",
        priority="low",
        correlation_id="corr-low",
        message_type="query",
    )
    _coord_bus.enqueue_message(
        bus_dir,
        recipient="team-b",
        sender="team-a",
        subject="Urgent prio",
        body="Urgent",
        priority="urgent",
        correlation_id="corr-urgent",
        message_type="proposal",
    )
    _coord_bus.enqueue_message(
        bus_dir,
        recipient="team-b",
        sender="team-a",
        subject="Expired item",
        body="Too old",
        expires_at="2026-12-15T14:59:00Z",
        correlation_id="corr-expired",
    )

    # coord_wait filtered by correlation_id wakes on matching thread only
    cfg = _make_cfg(bus_dir)
    w_hit = coord_mcp.dispatch_tool(
        "coord_wait",
        {"team": "team-b", "correlation_id": "corr-low", "timeout_seconds": 0.2, "poll_interval": 0.25},
        None,
        cfg,
    )
    assert w_hit["changed"] is True
    assert w_hit["correlation_id"] == "corr-low"

    w_miss = coord_mcp.dispatch_tool(
        "coord_wait",
        {"team": "team-b", "correlation_id": "corr-nonexistent", "timeout_seconds": 0.1, "poll_interval": 0.25},
        None,
        cfg,
    )
    assert w_miss["changed"] is False and w_miss["timeout"] is True

    # claim_message picks urgent before low and skips expired
    first = _coord_bus.claim_message(bus_dir, team="team-b", now=t0)
    assert first is not None and first["correlation_id"] == "corr-urgent"

    # reclaim_expired sweeps past-TTL new/ item into dlq/ with bounce
    rec = _coord_bus.reclaim_expired(bus_dir, team="team-b", now=t0)
    assert len(rec["dead_lettered"]) == 1
    bounces = list((bus_dir / "team-a" / "new").glob("*.json"))
    assert len(bounces) == 1
    assert "ttl-expired" in json.loads(bounces[0].read_text(encoding="utf-8"))["body"]


def test_p2_crypto_aad_v1_compat_and_v2_binding() -> None:
    base = {
        "id": "m1",
        "ts": "2026-12-15T15:00:00Z",
        "from": "team-a",
        "to": "team-b",
        "status": "open",
        "handoff_id": "h1",
        "directive_id": "",
        "alg": "x25519-mlkem768/aes-256-gcm",
        "kid": "k1",
        "correlation_id": "corr-1",
        "message_type": "query",
    }
    aad_v1 = json.loads(_coord_crypto.canonical_header_bytes({**base, "enc_version": 1}).decode("utf-8"))
    assert "correlation_id" not in aad_v1
    assert "message_type" not in aad_v1

    aad_v2 = json.loads(_coord_crypto.canonical_header_bytes({**base, "enc_version": 2}).decode("utf-8"))
    assert aad_v2["enc_version"] == 2
    assert aad_v2["correlation_id"] == "corr-1"
    assert aad_v2["message_type"] == "query"


def test_p3_dlq_bounce_never_loops(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    _coord_bus.enqueue_message(
        bus_dir,
        recipient="team-b",
        sender="team-a",
        subject="[dlq-bounce] orig",
        body="Original bounced",
        message_type="dlq-bounce",
    )
    claimed = _coord_bus.claim_message(bus_dir, team="team-b", lease_seconds=30)
    assert claimed is not None
    res = _coord_bus.nack_message(
        bus_dir, team="team-b", msg_id=claimed["id"], reason="cannot process bounce", permanent=True
    )
    assert res["action"] == "dlq"
    assert res["bounced_to"] is None
    assert list((bus_dir / "team-a" / "new").glob("*.json")) == []


def test_p5_persistent_task_owner_suppresses_duplicate_conversations(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    team_dir = bus_dir / "team-b"
    team_dir.mkdir(parents=True, exist_ok=True)
    (team_dir / "active-session.json").write_text(
        json.dumps({"ls_address": "127.0.0.1:4242", "project_id": "proj-1", "conversation_id": ""}),
        encoding="utf-8",
    )

    calls: list[tuple[str, dict[str, Any]]] = []

    def fake_post(url: str, headers: dict[str, str], payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        calls.append((url, payload))
        return 200, {"conversation": {"id": "conv-persistent-1"}}

    # First message on thread-42 -> refuses unsandboxed CreateConversation (Invariant I-1 / R2)
    r1 = coord_daemon.dispatch_idle_session_wakeup(
        bus_dir,
        team="team-b",
        msg_id="msg-1",
        to_agent="orchestrator",
        thread_key="thread-42",
        dry_run=False,
        cooldown_seconds=0.0,
        http_post=fake_post,
        now=1000.0,
    )
    assert r1["action"] == "idle-wakeup-refused-unsandboxed"
    assert r1["woken"] is False
    assert calls == []

    # Register an active thread (Mode 1) -> subsequent message routes to persistent agent, ZERO CreateConversation
    _coord_threads.register_thread_session(
        bus_dir, team="team-b", thread_key="thread-42", conversation_id="conv-persistent-1", now=1000.0
    )
    r2 = coord_daemon.dispatch_idle_session_wakeup(
        bus_dir,
        team="team-b",
        msg_id="msg-2",
        to_agent="orchestrator",
        thread_key="thread-42",
        dry_run=False,
        cooldown_seconds=0.0,
        http_post=fake_post,
        now=1050.0,
    )
    assert r2["action"] == "routed-to-persistent-agent"
    assert r2["woken"] is False
    assert r2["conversation_id"] == "conv-persistent-1"
    assert calls == []

    # Retire thread on terminal close -> next message on thread can spawn fresh session
    assert _coord_threads.retire_thread_session(bus_dir, team="team-b", thread_key="thread-42", outcome="closed")
    assert _coord_threads.get_active_thread(bus_dir, team="team-b", thread_key="thread-42", now=1060.0) is None


def test_mcp_tool_schemas_and_template_propagation() -> None:
    tool_names = {t["name"] for t in _tool_defs(read_only=False)}
    assert {"coord_renew_lease", "coord_nack", "coord_wait", "coord_enqueue"}.issubset(tool_names)

    tmpl = Path("agentteams/templates/universal/cross-agent-coordination.reference.template.md").read_text(
        encoding="utf-8"
    )
    for token in ("coord_renew_lease", "coord_nack", "dlq-bounce", "active-threads.json"):
        assert token in tmpl
