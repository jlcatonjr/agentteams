"""Compatibility tests: the 1.6.0 result keys (``notified_sender``, ``reply_msg_id``, ``stale_new``) keep working."""

from __future__ import annotations

import json
import time
from pathlib import Path

from agentteams import _coord_bus, coord, coord_dashboard
from agentteams.mcp_servers import coord as coord_mcp


def _enqueue_and_claim(
    bus_dir: Path,
    *,
    sender: str = "infrastructure-management",
    recipient: str = "agentteams",
    subject: str = "Fix bug",
    body: str = "Please fix",
    handoff_id: str = "IM-2026-12-14-test",
    is_ack_reply: bool = False,
) -> dict:
    _coord_bus.enqueue_message(
        bus_dir,
        sender=sender,
        recipient=recipient,
        subject=subject,
        body=body,
        handoff_id=handoff_id,
        is_ack_reply=is_ack_reply,
    )
    claimed = _coord_bus.claim_message(bus_dir, team=recipient, lease_seconds=120)
    assert claimed is not None
    return claimed


def test_ack_auto_notifies_sender_on_terminal_and_blocked_outcomes(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    for outcome in ("resolved-pending-merge", "closed", "blocked"):
        claimed = _enqueue_and_claim(bus_dir, handoff_id=f"HO-{outcome}")
        res = coord.ack_message(
            bus_dir,
            team="agentteams",
            msg_id=claimed["id"],
            outcome=outcome,
            reply_body=f"Completed with {outcome}",
        )
        assert res["notified_sender"] == "infrastructure-management"
        assert res["reply_msg_id"]

        reply_path = bus_dir / "infrastructure-management" / "new" / f"{res['reply_msg_id']}.json"
        assert reply_path.is_file()
        assert (reply_path.stat().st_mode & 0o777) == 0o600
        env = json.loads(reply_path.read_text(encoding="utf-8"))
        assert env["from"] == "agentteams"
        assert env["to"] == "infrastructure-management"
        assert env["handoff_id"] == f"HO-{outcome}"
        assert env["in_reply_to"] == claimed["id"]
        assert env["is_ack_reply"] is True
        assert env["status"] == outcome
        assert f"Completed with {outcome}" in env["body"]


def test_ack_loop_prevention_never_auto_replies_to_ack_reply(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    claimed = _enqueue_and_claim(bus_dir, is_ack_reply=True)
    res = coord.ack_message(
        bus_dir,
        team="agentteams",
        msg_id=claimed["id"],
        outcome="closed",
    )
    assert res["notified_sender"] is None
    assert res["reply_msg_id"] is None
    sender_new = bus_dir / "infrastructure-management" / "new"
    assert not sender_new.exists() or list(sender_new.iterdir()) == []


def test_ack_opt_out_suppresses_notification(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    claimed = _enqueue_and_claim(bus_dir)
    res = coord.ack_message(
        bus_dir,
        team="agentteams",
        msg_id=claimed["id"],
        outcome="closed",
        notify_sender=False,
    )
    assert res["notified_sender"] is None
    assert res["reply_msg_id"] is None
    sender_new = bus_dir / "infrastructure-management" / "new"
    assert not sender_new.exists() or list(sender_new.iterdir()) == []


def test_ack_non_terminal_in_progress_does_not_auto_notify(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    claimed = _enqueue_and_claim(bus_dir)
    res = coord.ack_message(
        bus_dir,
        team="agentteams",
        msg_id=claimed["id"],
        outcome="in-progress",
    )
    assert res["notified_sender"] is None
    assert res["reply_msg_id"] is None


def test_ack_self_sender_does_not_self_notify(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    claimed = _enqueue_and_claim(bus_dir, sender="agentteams", recipient="agentteams")
    res = coord.ack_message(
        bus_dir,
        team="agentteams",
        msg_id=claimed["id"],
        outcome="closed",
    )
    assert res["notified_sender"] is None
    assert res["reply_msg_id"] is None


def test_mcp_coord_ack_passes_notify_sender_and_reply_body(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    claimed = _enqueue_and_claim(bus_dir, handoff_id="HO-MCP")
    cfg = coord_mcp.CoordServerConfig(
        bus_dir=bus_dir,
        pinned_team="agentteams",
        multi_team=False,
        allowed_teams=frozenset({"agentteams", "infrastructure-management"}),
        read_only=False,
        allow_peer_pointers=False,
        peer_base_dir=tmp_path,
        team_roots={},
    )
    out = coord_mcp.dispatch_tool(
        "coord_ack",
        {
            "msg_id": claimed["id"],
            "outcome": "resolved-pending-merge",
            "reply_body": "Fixed and tested.",
        },
        tmp_path,
        cfg=cfg,
    )
    assert out["notified_sender"] == "infrastructure-management"
    assert out["reply_msg_id"]


def test_dashboard_marks_unclaimed_new_queue_over_15m_as_stale(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    _coord_bus.enqueue_message(
        bus_dir,
        sender="infrastructure-management",
        recipient="stale-team",
        subject="Old item",
        body="Waiting too long",
    )
    now = time.time()

    fresh = coord_dashboard.collect_snapshot(bus_dir, now=now + 60)
    assert {r["team"]: r for r in fresh["teams"]}["stale-team"]["stale_new"] is False

    snap = coord_dashboard.collect_snapshot(bus_dir, now=now + 16 * 60)
    assert {r["team"]: r for r in snap["teams"]}["stale-team"]["stale_new"] is True
    assert coord_dashboard.STALE_NEW_THRESHOLD_SECONDS == coord_dashboard.DEFAULT_STALE_SECONDS

    html_doc = coord_dashboard.render_html(snap)
    assert "STALE</span>" in html_doc
