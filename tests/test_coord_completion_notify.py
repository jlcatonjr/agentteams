"""Mandatory completion notification on ``coord_ack`` and the dashboard ``STALE`` badge.

Covers the remediation for a silent ack: acking an assigned bus message with a
completion outcome must tell the assigning team, without two teams ever
answering each other's automatic replies.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import stat
from pathlib import Path
from typing import Any

import pytest

from agentteams import _coord_bus, _coord_dispatch, _coord_stale_watchdog, coord, coord_daemon, coord_dashboard
from agentteams.mcp_servers import coord as coord_mcp
from agentteams.mcp_servers._stdio import ToolError

SENDER = "infra-team"
WORKER = "worker-team"


def _assign(bus: Path, *, handoff_id: str = "IM-2026-12-14-demo", subject: str = "Do the thing") -> str:
    """Enqueue a task from SENDER to WORKER, claim it as WORKER, and return its id."""
    coord.enqueue_message(
        bus, recipient=WORKER, sender=SENDER, subject=subject, body="Please do it.", handoff_id=handoff_id
    )
    claimed = coord.claim_message(bus, team=WORKER)
    assert claimed is not None
    return str(claimed["id"])


def _inbox(bus: Path, team: str) -> list[dict[str, Any]]:
    new_dir = bus / team / "new"
    if not new_dir.is_dir():
        return []
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(new_dir.glob("*.json"))]


def test_closed_ack_enqueues_0600_reply_preserving_handoff_and_reply_markers(tmp_path: Path) -> None:
    bus = tmp_path / "bus"
    msg_id = _assign(bus)

    res = coord.ack_message(bus, team=WORKER, msg_id=msg_id, outcome="closed", notify_sender=True, reply_body="Done in abc1234.")

    assert (bus / WORKER / "done" / f"{msg_id}.json").is_file()
    assert res["reply"]["notified"] is True and res["reply"]["to"] == SENDER
    replies = _inbox(bus, SENDER)
    assert len(replies) == 1
    reply = replies[0]
    assert reply["id"] == res["reply"]["id"]
    assert reply["from"] == WORKER and reply["to"] == SENDER
    assert reply["handoff_id"] == "IM-2026-12-14-demo"
    assert reply["in_reply_to"] == msg_id
    assert reply["is_ack_reply"] is True
    assert reply["status"] == "closed"
    assert reply["idempotency_key"] == f"ack-reply:{msg_id}:closed"
    assert reply["subject"] == "Re: [closed] Do the thing"
    assert reply["body"] == "Done in abc1234."
    reply_file = bus / SENDER / "new" / f"{reply['id']}.json"
    assert stat.S_IMODE(os.stat(reply_file).st_mode) == 0o600


@pytest.mark.parametrize("outcome", ["resolved-pending-merge", "closed", "blocked"])
def test_completion_outcomes_notify_by_default_with_structured_body(tmp_path: Path, outcome: str) -> None:
    bus = tmp_path / "bus"
    msg_id = _assign(bus, subject="S" * 400)

    res = coord.ack_message(bus, team=WORKER, msg_id=msg_id, outcome=outcome)

    assert res["reply"]["notified"] is True
    (reply,) = _inbox(bus, SENDER)
    assert reply["status"] == outcome
    assert reply["body"] == f"Task {msg_id} acknowledged with outcome={outcome} by {WORKER}."
    assert len(reply["subject"]) == 300 and reply["subject"].startswith(f"Re: [{outcome}] S")


def test_ack_of_an_ack_reply_never_enqueues_a_second_reply(tmp_path: Path) -> None:
    bus = tmp_path / "bus"
    msg_id = _assign(bus)
    coord.ack_message(bus, team=WORKER, msg_id=msg_id, outcome="closed")

    # The assigning team now claims and acks the automatic reply, even asking for a reply.
    claimed = coord.claim_message(bus, team=SENDER)
    assert claimed is not None and claimed["is_ack_reply"] is True
    res = coord.ack_message(bus, team=SENDER, msg_id=claimed["id"], outcome="closed", notify_sender=True)

    assert res["reply"]["notified"] is False
    assert "ack reply" in res["reply"]["reason"]
    assert _inbox(bus, WORKER) == []
    assert _inbox(bus, SENDER) == []


def test_ack_reply_is_recognised_by_idempotency_key_alone(tmp_path: Path) -> None:
    bus = tmp_path / "bus"
    coord.enqueue_message(
        bus, recipient=SENDER, sender=WORKER, subject="Re: old", body="b", idempotency_key="ack-reply:some-id:closed"
    )
    claimed = coord.claim_message(bus, team=SENDER)
    assert claimed is not None and "is_ack_reply" not in claimed

    res = coord.ack_message(bus, team=SENDER, msg_id=claimed["id"], outcome="closed")

    assert res["reply"]["notified"] is False
    assert _inbox(bus, WORKER) == []


def test_notify_sender_false_suppresses_reply(tmp_path: Path) -> None:
    bus = tmp_path / "bus"
    msg_id = _assign(bus)

    res = coord.ack_message(bus, team=WORKER, msg_id=msg_id, outcome="closed", notify_sender=False)

    assert res["status"] == "closed"
    assert res["reply"] == {"notified": False, "to": "", "id": "", "reason": "notify_sender is off"}
    assert (bus / WORKER / "done" / f"{msg_id}.json").is_file()
    assert _inbox(bus, SENDER) == []


@pytest.mark.parametrize("outcome", ["open", "in-progress"])
def test_non_terminal_outcome_does_not_notify_unless_requested(tmp_path: Path, outcome: str) -> None:
    bus = tmp_path / "bus"
    quiet_id = _assign(bus)
    res = coord.ack_message(bus, team=WORKER, msg_id=quiet_id, outcome=outcome)
    assert res["reply"]["notified"] is False
    assert _inbox(bus, SENDER) == []

    asked_id = _assign(bus)
    res = coord.ack_message(bus, team=WORKER, msg_id=asked_id, outcome=outcome, notify_sender=True)
    assert res["reply"]["notified"] is True
    (reply,) = _inbox(bus, SENDER)
    assert reply["status"] == outcome and reply["in_reply_to"] == asked_id


def test_self_addressed_message_is_not_answered(tmp_path: Path) -> None:
    bus = tmp_path / "bus"
    coord.enqueue_message(bus, recipient=WORKER, sender=WORKER, subject="note to self", body="b")
    claimed = coord.claim_message(bus, team=WORKER)
    assert claimed is not None

    res = coord.ack_message(bus, team=WORKER, msg_id=claimed["id"], outcome="closed")

    assert res["reply"]["notified"] is False
    assert _inbox(bus, WORKER) == []


def test_invalid_outcome_refuses_before_anything_moves_or_is_sent(tmp_path: Path) -> None:
    bus = tmp_path / "bus"
    msg_id = _assign(bus)

    with pytest.raises(ValueError, match="Invalid status"):
        coord.ack_message(bus, team=WORKER, msg_id=msg_id, outcome="finished", reply_body="done")

    assert (bus / WORKER / "cur" / f"{msg_id}.json").is_file()
    assert not (bus / WORKER / "done" / f"{msg_id}.json").exists()
    assert _inbox(bus, SENDER) == []


def test_home_path_in_reply_body_refuses_before_anything_moves_or_is_sent(tmp_path: Path) -> None:
    # Built at run time from the real home directory, so this file holds no home-path literal.
    leaky = f"see {Path.home() / 'secret.txt'}"
    if not coord.validate_opsec_text(leaky):
        pytest.skip("home directory is not under /Users or /home, so the OPSEC guard does not apply")
    bus = tmp_path / "bus"
    msg_id = _assign(bus)

    with pytest.raises(ValueError, match="OPSEC"):
        coord.ack_message(bus, team=WORKER, msg_id=msg_id, outcome="closed", reply_body=leaky)

    assert (bus / WORKER / "cur" / f"{msg_id}.json").is_file()
    assert not (bus / WORKER / "done" / f"{msg_id}.json").exists()
    assert _inbox(bus, SENDER) == []


def test_mcp_coord_ack_refuses_home_path_in_reply_body(tmp_path: Path) -> None:
    leaky = f"see {Path.home() / 'secret.txt'}"
    if not coord.validate_opsec_text(leaky):
        pytest.skip("home directory is not under /Users or /home, so the OPSEC guard does not apply")
    bus = tmp_path / "bus"
    cfg = coord_mcp.CoordServerConfig(bus_dir=bus, pinned_team=WORKER)
    msg_id = _assign(bus)

    with pytest.raises(ToolError, match="OPSEC"):
        coord_mcp.dispatch_tool("coord_ack", {"msg_id": msg_id, "outcome": "closed", "reply_body": leaky}, tmp_path, cfg)

    assert (bus / WORKER / "cur" / f"{msg_id}.json").is_file()
    assert _inbox(bus, SENDER) == []


def test_retry_after_failed_move_does_not_duplicate_the_reply(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bus = tmp_path / "bus"
    msg_id = _assign(bus)
    real_replace = os.replace

    def failing_replace(src: Any, dst: Any) -> None:
        if Path(dst).parent.name == "done":
            raise OSError("disk full")
        real_replace(src, dst)

    monkeypatch.setattr(_coord_bus.os, "replace", failing_replace)
    with pytest.raises(OSError, match="disk full"):
        coord.ack_message(bus, team=WORKER, msg_id=msg_id, outcome="closed")
    monkeypatch.setattr(_coord_bus.os, "replace", real_replace)

    # The reply went out first, so the sender was told even though the ack failed...
    assert len(_inbox(bus, SENDER)) == 1
    # ...and the retry completes the ack without a second reply.
    res = coord.ack_message(bus, team=WORKER, msg_id=msg_id, outcome="closed")
    assert res["reply"]["notified"] is True
    assert len(_inbox(bus, SENDER)) == 1
    assert (bus / WORKER / "done" / f"{msg_id}.json").is_file()


def test_cli_ack_flags_default_notify_and_opt_out(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    bus = tmp_path / "bus"
    first = _assign(bus)
    rc = coord.main(["ack", "--bus-dir", str(bus), "--team", WORKER, "--id", first, "--reply-body", "PR 12 open",
                     "--outcome", "resolved-pending-merge"])
    assert rc == 0
    assert json.loads(capsys.readouterr().out)["reply"]["notified"] is True
    (reply,) = _inbox(bus, SENDER)
    assert reply["body"] == "PR 12 open" and reply["status"] == "resolved-pending-merge"

    second = _assign(bus)
    rc = coord.main(["ack", "--bus-dir", str(bus), "--team", WORKER, "--id", second, "--no-notify-sender"])
    assert rc == 0
    assert json.loads(capsys.readouterr().out)["reply"]["notified"] is False
    assert len(_inbox(bus, SENDER)) == 1


def test_mcp_coord_ack_notifies_and_respects_allowed_teams(tmp_path: Path) -> None:
    bus = tmp_path / "bus"
    cfg = coord_mcp.CoordServerConfig(bus_dir=bus, pinned_team=WORKER)
    schema = next(t for t in coord_mcp._tool_defs() if t["name"] == "coord_ack")["inputSchema"]["properties"]
    assert schema["notify_sender"] == {"type": "boolean"} and "reply_body" in schema

    msg_id = _assign(bus)
    acked = coord_mcp.dispatch_tool(
        "coord_ack", {"msg_id": msg_id, "outcome": "blocked", "reply_body": "Blocked on review."}, tmp_path, cfg
    )
    assert acked["status"] == "blocked" and acked["reply"]["notified"] is True
    (reply,) = _inbox(bus, SENDER)
    assert reply["body"] == "Blocked on review." and reply["is_ack_reply"] is True

    stuck = _assign(bus)
    with pytest.raises(ToolError, match="notify_sender must be a boolean"):
        coord_mcp.dispatch_tool("coord_ack", {"msg_id": stuck, "notify_sender": "yes"}, tmp_path, cfg)
    assert (bus / WORKER / "cur" / f"{stuck}.json").is_file()

    # A server confined to an allowlist never writes into a Maildir outside it, replies included.
    fenced = coord_mcp.CoordServerConfig(bus_dir=bus, pinned_team=WORKER, allowed_teams=frozenset({WORKER, "other-team"}))
    acked = coord_mcp.dispatch_tool("coord_ack", {"msg_id": stuck, "outcome": "closed"}, tmp_path, fenced)
    assert acked["reply"]["notified"] is False
    assert "allowed-teams" in acked["reply"]["reason"]
    assert len(_inbox(bus, SENDER)) == 1


def test_templates_carry_the_mandatory_completion_notification_rule() -> None:
    templates = Path(coord.__file__).parent / "templates" / "universal"
    reference = (templates / "cross-agent-coordination.reference.template.md").read_text(encoding="utf-8")
    orchestrator = (templates / "orchestrator.template.md").read_text(encoding="utf-8")

    assert "### Mandatory Completion Notification" in reference
    for needle in ("coord_ack(", "reply_body", "resolved-pending-merge", "coord_enqueue", "handoff_id", "is_ack_reply"):
        assert needle in reference
    assert "before closing the turn" in reference
    # The orchestrator body is size-budgeted: it carries the rule as one line and points at the reference.
    (line,) = [ln for ln in orchestrator.splitlines() if ln.startswith("**Mandatory:** report an `agentteams-coord` task")]
    for needle in ("coord_ack", "reply_body", "assigner", "coordination reference"):
        assert needle in line


def _drop_envelope(bus: Path, team: str, age: dt.timedelta) -> Path:
    stamp = (dt.datetime.now(dt.timezone.utc) - age).strftime("%Y%m%dT%H%M%SZ")
    new_dir = bus / team / "new"
    new_dir.mkdir(parents=True, exist_ok=True)
    path = new_dir / f"{stamp}-0a1b2c3d.json"
    path.write_text("{}", encoding="utf-8")
    return path


def test_dashboard_flags_stale_unclaimed_queue(tmp_path: Path) -> None:
    bus = tmp_path / "bus"
    teams_file = tmp_path / "teams.json"
    # Enqueued 4 hours ago; the file itself was just rewritten (as a reclaimed lease is),
    # so only the id's timestamp shows how long it has really waited.
    _drop_envelope(bus, "slow-team", dt.timedelta(hours=4))
    _drop_envelope(bus, "fresh-team", dt.timedelta(minutes=2))
    (bus / "idle-team" / "new").mkdir(parents=True)

    snap = coord_dashboard.collect_snapshot(bus, teams_file)
    rows = {r["team"]: r for r in snap["teams"]}

    assert snap["stale_after_seconds"] == 900.0
    assert rows["slow-team"]["stale"] is True and rows["slow-team"]["oldest_new_seconds"] >= 4 * 3600 - 5
    assert rows["fresh-team"]["stale"] is False
    assert rows["idle-team"]["stale"] is False and rows["idle-team"]["oldest_new_seconds"] is None
    assert snap["totals"]["stale"] == 1

    page = coord_dashboard.render_html(snap)
    assert page.count(">STALE</span>") == 1
    assert "STALE: 1" in page
    assert 'title="Unclaimed task for more than 15m00s"' in page

    # The threshold is configurable, and 0 turns the check off.
    assert coord_dashboard.collect_snapshot(bus, teams_file, stale_after_seconds=60)["totals"]["stale"] == 2
    off = coord_dashboard.collect_snapshot(bus, teams_file, stale_after_seconds=0)
    assert off["totals"]["stale"] == 0
    assert "STALE" not in coord_dashboard.render_html(off)


def test_dashboard_age_falls_back_to_mtime_for_unstamped_names(tmp_path: Path) -> None:
    bus = tmp_path / "bus"
    new_dir = bus / "odd-team" / "new"
    new_dir.mkdir(parents=True)
    odd = new_dir / "legacy-name.json"
    odd.write_text("{}", encoding="utf-8")
    old = odd.stat().st_mtime - 3600
    os.utime(odd, (old, old))

    (row,) = coord_dashboard.collect_snapshot(bus, tmp_path / "teams.json")["teams"]
    assert row["stale"] is True and 3590 <= row["oldest_new_seconds"] <= 3700


def test_dashboard_unclaimed_ack_replies_do_not_make_a_team_stale(tmp_path: Path) -> None:
    bus = tmp_path / "bus"
    teams_file = tmp_path / "teams.json"
    reply = _drop_envelope(bus, "assigner-team", dt.timedelta(hours=3))
    reply.write_text(json.dumps({"is_ack_reply": True}), encoding="utf-8")

    (row,) = coord_dashboard.collect_snapshot(bus, teams_file)["teams"]
    assert row["new"] == 1 and row["oldest_new_seconds"] >= 3 * 3600 - 5
    assert row["stale"] is False and row["oldest_task_seconds"] is None

    # A reply recognised only by its idempotency key, then a real task beside both.
    keyed = reply.with_name(reply.name.replace("0a1b2c3d", "1b2c3d4e"))
    keyed.write_text(json.dumps({"idempotency_key": "ack-reply:x:closed"}), encoding="utf-8")
    assert coord_dashboard.collect_snapshot(bus, teams_file)["teams"][0]["stale"] is False

    task = reply.with_name(reply.name.replace("0a1b2c3d", "2c3d4e5f"))
    task.write_text(json.dumps({"subject": "real work"}), encoding="utf-8")
    (row,) = coord_dashboard.collect_snapshot(bus, teams_file)["teams"]
    assert row["stale"] is True and row["new"] == 3

    # An unreadable envelope still counts as a task, so a broken file surfaces.
    task.write_text("not json", encoding="utf-8")
    assert coord_dashboard.collect_snapshot(bus, teams_file)["teams"][0]["stale"] is True


def test_reply_that_cannot_be_sent_does_not_fail_the_ack(tmp_path: Path) -> None:
    bus = tmp_path / "bus"
    msg_id = _coord_bus.enqueue_message(bus, recipient="worker-team", sender="lost-team", subject="s", body="b").stem
    assert _coord_bus.claim_message(bus, team="worker-team") is not None
    (bus / "lost-team").write_text("not a folder", encoding="utf-8")

    res = _coord_bus.ack_message(bus, team="worker-team", msg_id=msg_id, outcome="closed")

    assert (bus / "worker-team" / "done" / f"{msg_id}.json").is_file()
    assert res["reply"]["notified"] is False and res["notified_sender"] is None and res["reply_msg_id"] is None
    assert "could not be sent" in res["reply"]["reason"] and str(tmp_path) not in res["reply"]["reason"]


def _reply_waiting_for_assigner(bus: Path) -> None:
    msg_id = _coord_bus.enqueue_message(
        bus, recipient="worker-team", sender="assigner-team", subject="s", body="b", from_agent="planner"
    ).stem
    _coord_bus.claim_message(bus, team="worker-team")
    _coord_bus.ack_message(bus, team="worker-team", msg_id=msg_id, outcome="closed")


def test_dispatcher_leaves_ack_replies_in_new_and_moves_on(tmp_path: Path) -> None:
    bus = tmp_path / "bus"
    _reply_waiting_for_assigner(bus)
    (reply,) = _inbox(bus, "assigner-team")
    assert reply["to_agent"] == "planner"

    res = _coord_dispatch.dispatch_next(bus, team="assigner-team", workspace_root=tmp_path, dry_run=False)
    assert res["reason"] == "ack-reply" and len(_inbox(bus, "assigner-team")) == 1

    # Unsigned work behind the reply is still quarantined, and an ack reply naming a directive is not exempt.
    _coord_bus.enqueue_message(bus, recipient="assigner-team", sender="worker-team", subject="unsigned", body="b")
    _coord_bus.enqueue_message(
        bus, recipient="assigner-team", sender="worker-team", subject="forged", body="b", is_ack_reply=True, directive_id="D-1"
    )
    for _ in range(2):
        res = _coord_dispatch.dispatch_next(bus, team="assigner-team", workspace_root=tmp_path, dry_run=False)
        assert res["reason"] == "unverified-directive" and "quarantined_path" in res
    assert [m["subject"] for m in _inbox(bus, "assigner-team")] == [reply["subject"]]


def test_daemon_with_quarantine_leaves_ack_replies_in_new(tmp_path: Path) -> None:
    bus = tmp_path / "bus"
    _reply_waiting_for_assigner(bus)
    coord_daemon.poll_once(
        bus, {"assigner-team": tmp_path}, dry_run=False, quarantine_unsigned=True, grace_seconds=0
    )
    assert len(_inbox(bus, "assigner-team")) == 1


def test_template_does_not_call_every_threaded_message_a_status_report() -> None:
    text = (Path(coord.__file__).parent / "templates/universal/cross-agent-coordination.reference.template.md").read_text(encoding="utf-8")
    assert "`in_reply_to` alone does not make an envelope a status report" in text


@pytest.mark.parametrize("via_daemon", [False, True])
def test_a_forged_ack_reply_key_is_still_quarantined(tmp_path: Path, via_daemon: bool) -> None:
    bus = tmp_path / "bus"
    _coord_bus.enqueue_message(
        bus, recipient="assigner-team", sender="worker-team", subject="do this", body="b",
        idempotency_key="ack-reply:x:closed",
    )
    if via_daemon:
        coord_daemon.poll_once(
            bus, {"assigner-team": tmp_path}, dry_run=False, quarantine_unsigned=True, grace_seconds=0
        )
    else:
        _coord_dispatch.dispatch_next(bus, team="assigner-team", workspace_root=tmp_path, dry_run=False)
    assert _inbox(bus, "assigner-team") == []
    assert len(list((bus / "assigner-team" / "quarantine").glob("*.json"))) == 1


def test_mcp_coord_ack_completes_when_the_senders_mailbox_is_unusable(tmp_path: Path) -> None:
    bus = tmp_path / "bus"
    msg_id = _coord_bus.enqueue_message(bus, recipient=WORKER, sender="lost-team", subject="s", body="b").stem
    _coord_bus.claim_message(bus, team=WORKER)
    (bus / "lost-team").write_text("not a folder", encoding="utf-8")
    cfg = coord_mcp.CoordServerConfig(bus_dir=bus, pinned_team=WORKER, allowed_teams=frozenset({WORKER, "lost-team"}))

    res = coord_mcp.dispatch_tool("coord_ack", {"msg_id": msg_id, "outcome": "closed"}, tmp_path, cfg)

    assert (bus / WORKER / "done" / f"{msg_id}.json").is_file()
    assert res["reply"]["notified"] is False and "could not be sent" in res["reply"]["reason"]
    assert str(tmp_path) not in json.dumps(res)


def test_daemon_looks_past_an_ack_reply_and_never_dead_letters_it(tmp_path: Path) -> None:
    bus = tmp_path / "bus"
    _reply_waiting_for_assigner(bus)
    (reply,) = _inbox(bus, "assigner-team")
    args: dict[str, Any] = {"dry_run": False, "grace_seconds": 0, "max_auto_turns": 0}
    assert coord_daemon.poll_once(bus, {"assigner-team": tmp_path}, **args) == []
    _coord_bus.enqueue_message(
        bus, recipient="assigner-team", sender="worker-team", subject="signed", body="b", directive_id="D-1"
    )
    coord_daemon.poll_once(
        bus, {"assigner-team": tmp_path}, dry_run=False, grace_seconds=0, quarantine_unsigned=True
    )
    assert [m["id"] for m in _inbox(bus, "assigner-team")] == [reply["id"]]


def test_mcp_coord_ack_writes_nothing_through_a_symlinked_mailbox(tmp_path: Path) -> None:
    bus = tmp_path / "bus"
    msg_id = _coord_bus.enqueue_message(bus, recipient=WORKER, sender="lost-team", subject="s", body="b").stem
    _coord_bus.claim_message(bus, team=WORKER)
    target = tmp_path / "elsewhere"
    target.mkdir()
    (bus / "lost-team").symlink_to(target)
    cfg = coord_mcp.CoordServerConfig(bus_dir=bus, pinned_team=WORKER, allowed_teams=frozenset({WORKER, "lost-team"}))

    res = coord_mcp.dispatch_tool("coord_ack", {"msg_id": msg_id, "outcome": "closed"}, tmp_path, cfg)

    assert res["reply"]["notified"] is False and list(target.iterdir()) == []


@pytest.mark.parametrize(("status", "pings"), [("closed", 0), ("blocked", 1)])
def test_stale_watchdog_pings_only_for_blocked_ack_replies(tmp_path: Path, status: str, pings: int) -> None:
    bus = tmp_path / "bus"
    _coord_bus.enqueue_message(
        bus, recipient="assigner-team", sender="worker-team", subject="r", body="b", status=status, is_ack_reply=True
    )
    later = dt.datetime.now(dt.UTC).timestamp() + 4 * 3600
    res = _coord_stale_watchdog.sweep_stale_sessions(bus, {"assigner-team": tmp_path}, dry_run=False, now=later)
    assert len(res) == pings


def test_senders_cannot_use_the_reserved_ack_reply_key(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    bus = tmp_path / "bus"
    cfg = coord_mcp.CoordServerConfig(bus_dir=bus, pinned_team=WORKER, allowed_teams=frozenset({WORKER, SENDER}))
    with pytest.raises(ToolError, match="reserved"):
        coord_mcp.dispatch_tool(
            "coord_enqueue", {"recipient": SENDER, "subject": "s", "body": "b", "idempotency_key": "ack-reply:x"}, tmp_path, cfg
        )
    rc = coord.main(["enqueue", "--bus-dir", str(bus), "--to", SENDER, "--from", WORKER,
                     "--subject", "s", "--body", "b", "--idempotency-key", "ack-reply:x"])
    assert rc != 0 and "reserved" in capsys.readouterr().err
    assert not (bus / SENDER / "new").exists() or _inbox(bus, SENDER) == []


def test_outbox_delivers_a_reserved_key_message_as_an_ordinary_task(tmp_path: Path) -> None:
    bus, outbox = tmp_path / "bus", tmp_path / "repo" / ".agentteams" / "outbox"
    outbox.mkdir(parents=True)
    (outbox / "m.json").write_text(
        json.dumps({"to": SENDER, "subject": "s", "body": "b", "idempotency_key": "ack-reply:x"}), encoding="utf-8"
    )
    raw = (outbox / "m.json").read_text(encoding="utf-8")
    for _ in range(2):  # a file drained twice is still delivered once
        (outbox / "m.json").write_text(raw, encoding="utf-8")
        coord_daemon.drain_workspace_outbox(bus, team=WORKER, workspace_root=tmp_path / "repo")
    (env,) = _inbox(bus, SENDER)
    assert not _coord_bus.is_ack_reply_envelope(env)


def test_dashboard_blocked_ack_reply_can_make_a_team_stale(tmp_path: Path) -> None:
    bus = tmp_path / "bus"
    reply = _drop_envelope(bus, "assigner-team", dt.timedelta(hours=3))
    reply.write_text(json.dumps({"is_ack_reply": True, "status": "blocked"}), encoding="utf-8")
    assert coord_dashboard.collect_snapshot(bus, tmp_path / "teams.json")["teams"][0]["stale"] is True
    reply.write_text(json.dumps({"is_ack_reply": True, "status": "closed"}), encoding="utf-8")
    assert coord_dashboard.collect_snapshot(bus, tmp_path / "teams.json")["teams"][0]["stale"] is False


def test_dashboard_ages_a_deferred_message_from_its_due_time(tmp_path: Path) -> None:
    bus = tmp_path / "bus"
    task = _drop_envelope(bus, "busy-team", dt.timedelta(hours=3))

    def row(not_before: str) -> dict:
        task.write_text(json.dumps({"subject": "later", "not_before": not_before}), encoding="utf-8")
        return coord_dashboard.collect_snapshot(bus, tmp_path / "teams.json")["teams"][0]

    def stamp(minutes: int) -> str:
        return (dt.datetime.now(dt.UTC) + dt.timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")

    deferred = row(stamp(30))
    assert deferred["stale"] is False and deferred["oldest_task_seconds"] is None and deferred["new"] == 1
    assert row(stamp(-5))["stale"] is False
    assert row(stamp(-20))["stale"] is True
    assert row("not a time")["stale"] is True
    assert row("0001-01-01T00:00:00+23:59")["stale"] is True


def test_dashboard_flags_a_task_that_keeps_being_deferred(tmp_path: Path) -> None:
    bus = tmp_path / "bus"
    task = _drop_envelope(bus, "busy-team", dt.timedelta(hours=25))
    later = (dt.datetime.now(dt.UTC) + dt.timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M:%SZ")
    task.write_text(json.dumps({"subject": "later", "not_before": later}), encoding="utf-8")
    assert coord_dashboard.collect_snapshot(bus, tmp_path / "teams.json")["teams"][0]["stale"] is True
