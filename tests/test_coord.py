"""Tests for agentteams.coord (structured handoffs, Maildir bus, reactive watcher, OPSEC)."""

from __future__ import annotations

import csv
import json
import os
import threading
import time
from pathlib import Path

import pytest

from agentteams import coord


def test_open_reply_status_and_events_roundtrip(tmp_path: Path) -> None:
    coord_dir = tmp_path / "coord"
    log_csv = tmp_path / "adjacent-repos-coordination-log.csv"

    opened = coord.open_handoff(
        coord_dir,
        slug="sample-task",
        sender="infrastructure-management",
        recipient="agentteamsmodule",
        title="Sample handoff",
        target_branch="feat/sample",
        context="Context in ~/githubrepositories/agentteams",
        plan="1. Do work",
        acceptance="- pytest passes",
        date="2026-12-05",
        log_csv=log_csv,
    )
    handoff_path = Path(opened["path"])
    assert handoff_path.parent == coord_dir / "active"
    assert opened["status"] == "open"
    assert opened["seq"] == 1

    # Reply updates .events.jsonl, front matter, and coordination CSV
    r1 = coord.reply_handoff(
        handoff_path,
        sender="agentteamsmodule",
        summary="Acknowledged and starting work.",
        status="in-progress",
        log_csv=log_csv,
    )
    assert r1["seq"] == 2
    assert r1["status"] == "in-progress"
    assert r1["terminal"] is False

    r2 = coord.reply_handoff(
        handoff_path,
        sender="agentteamsmodule",
        summary="Implemented and tested.",
        status="resolved-pending-merge",
        branch="feat/sample",
        commit="deadbeef",
        artifacts=["tests/test_coord.py"],
        log_csv=log_csv,
    )
    assert r2["seq"] == 3
    assert r2["status"] == "resolved-pending-merge"
    assert r2["terminal"] is True

    events = coord.read_events(handoff_path)
    assert [e["seq"] for e in events] == [1, 2, 3]
    assert events[-1]["commit"] == "deadbeef"
    assert events[-1]["artifacts"] == ["tests/test_coord.py"]

    state = coord.handoff_status(handoff_path)
    assert state["status"] == "resolved-pending-merge"
    assert state["terminal"] is True
    assert state["last_seq"] == 3

    with log_csv.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert [r["outcome"] for r in rows] == ["awaiting", "in-progress", "resolved-pending-merge"]


def test_opsec_rejects_absolute_home_paths(tmp_path: Path) -> None:
    coord_dir = tmp_path / "coord"
    with pytest.raises(ValueError, match="OPSEC violation"):
        coord.open_handoff(
            coord_dir,
            slug="bad-opsec",
            sender="team-a",
            recipient="team-b",
            title="Leak test",
            context="Located at /Users/alice/githubrepositories/secret",
        )
    with pytest.raises(ValueError, match="OPSEC violation"):
        coord.enqueue_message(
            tmp_path / "bus",
            recipient="team-b",
            sender="team-a",
            subject="Bad path",
            body="See /home/bob/private/file.txt",
        )


def test_inbox_filters_by_team_and_legacy_markdown(tmp_path: Path) -> None:
    coord_dir = tmp_path / "coord"
    coord_dir.mkdir()
    # Legacy flat Markdown file addressed to agentteamsmodule (open)
    legacy_open = coord_dir / "2026-W49-legacy-open.md"
    legacy_open.write_text(
        "# Request\n\n- **From:** `infra`\n- **To:** `agentteamsmodule`\n- **Date:** 2026-12-05\n- **Status:** `open`\n",
        encoding="utf-8",
    )
    # Legacy flat Markdown file already closed (must be hidden by default)
    legacy_closed = coord_dir / "2026-W49-legacy-closed.md"
    legacy_closed.write_text(
        "# Old\n\n- **From:** `infra`\n- **To:** `agentteamsmodule`\n- **Status:** `closed`\n",
        encoding="utf-8",
    )
    # Structured active file for another team
    coord.open_handoff(
        coord_dir,
        slug="other-team",
        sender="infra",
        recipient="researchteam",
        title="Other",
        date="2026-12-05",
    )
    # Structured active file for agentteamsmodule
    coord.open_handoff(
        coord_dir,
        slug="active-one",
        sender="infra",
        recipient="agentteamsmodule",
        title="Active",
        date="2026-12-05",
    )

    inbox = coord.list_inbox(coord_dir, team="agentteamsmodule")
    ids = [item["id"] for item in inbox]
    assert "2026-W49-active-one" in ids
    assert "2026-W49-legacy-open" in ids
    assert "2026-W49-legacy-closed" not in ids
    assert "2026-W49-other-team" not in ids

    all_items = coord.list_inbox(coord_dir, team="agentteamsmodule", include_terminal=True)
    assert any(item["id"] == "2026-W49-legacy-closed" for item in all_items)


def test_archive_requires_terminal_and_moves_both_files(tmp_path: Path) -> None:
    coord_dir = tmp_path / "coord"
    opened = coord.open_handoff(
        coord_dir,
        slug="arch-test",
        sender="team-a",
        recipient="team-b",
        title="Archive test",
        date="2026-12-05",
    )
    handoff_path = Path(opened["path"])

    with pytest.raises(ValueError, match="Cannot archive non-terminal"):
        coord.archive_handoff(handoff_path)

    res = coord.reply_handoff(
        handoff_path,
        sender="team-b",
        summary="Done",
        status="closed",
        auto_archive=True,
    )
    archived_md = Path(res["path"])
    archived_ev = Path(res["events_path"])
    assert archived_md.parent == coord_dir / "archive" / "2026-W49"
    assert archived_md.is_file()
    assert archived_ev.is_file()
    assert not handoff_path.exists()


def test_maildir_bus_enqueue_claim_ack_and_receipt(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    receipt_dir = tmp_path / "receipts"

    new_path = coord.enqueue_message(
        bus_dir,
        recipient="agentteamsmodule",
        sender="infrastructure-management",
        subject="Verify release",
        body="Please verify ~/githubrepositories/agentteams",
        handoff_id="2026-W49-rel",
    )
    assert new_path.parent.name == "new"

    inbox = coord.list_inbox(None, team="agentteamsmodule", bus_dir=bus_dir)
    assert len(inbox) == 1
    assert inbox[0]["source"] == "bus"

    claimed = coord.claim_message(bus_dir, team="agentteamsmodule")
    assert claimed is not None
    assert Path(claimed["claimed_path"]).parent.name == "cur"
    # Second claim on empty queue returns None
    assert coord.claim_message(bus_dir, team="agentteamsmodule") is None

    acked = coord.ack_message(
        bus_dir,
        team="agentteamsmodule",
        msg_id=claimed["id"],
        receipt_dir=receipt_dir,
        outcome="closed",
    )
    assert Path(acked["done_path"]).parent.name == "done"
    receipt_path = Path(acked["receipt_path"])
    assert receipt_path.is_file()
    assert "Verify release" in receipt_path.read_text(encoding="utf-8")


def test_wait_for_change_detects_reply_and_timeout(tmp_path: Path) -> None:
    coord_dir = tmp_path / "coord"
    opened = coord.open_handoff(
        coord_dir,
        slug="wait-test",
        sender="team-a",
        recipient="team-b",
        title="Wait test",
        date="2026-12-05",
    )
    handoff_path = Path(opened["path"])

    # Timeout when nothing changes
    timed_out = coord.wait_for_change(
        handoff_path=handoff_path,
        since_seq=1,
        timeout_seconds=0.15,
        poll_interval=0.05,
    )
    assert timed_out == {"changed": False, "timeout": True}

    # Background reply triggers immediate wakeup
    def _delayed_reply() -> None:
        time.sleep(0.1)
        coord.reply_handoff(
            handoff_path,
            sender="team-b",
            summary="Peer reply arrived",
            status="in-progress",
        )

    thread = threading.Thread(target=_delayed_reply, daemon=True)
    thread.start()
    woke = coord.wait_for_change(
        handoff_path=handoff_path,
        since_seq=1,
        timeout_seconds=3.0,
        poll_interval=0.05,
    )
    thread.join(timeout=2.0)
    assert woke["changed"] is True
    assert woke["last_seq"] == 2
    assert woke["status"] == "in-progress"


def test_cli_main_roundtrip(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    coord_dir = tmp_path / "coord"
    bus_dir = tmp_path / "bus"

    rc = coord.main([
        "open",
        "--dir", str(coord_dir),
        "--slug", "cli-test",
        "--from", "team-a",
        "--to", "team-b",
        "--title", "CLI test",
        "--date", "2026-12-05",
    ])
    assert rc == 0
    opened = json.loads(capsys.readouterr().out)
    handoff_path = opened["path"]

    assert coord.main(["inbox", "--dir", str(coord_dir), "--team", "team-b"]) == 0
    inbox_out = json.loads(capsys.readouterr().out)
    assert len(inbox_out) == 1

    assert coord.main([
        "reply", handoff_path,
        "--from", "team-b",
        "--summary", "Done",
        "--status", "closed",
        "--auto-archive",
    ]) == 0
    replied = json.loads(capsys.readouterr().out)
    assert replied["terminal"] is True

    # Invalid OPSEC path fails closed with exit 1
    assert coord.main([
        "enqueue",
        "--bus-dir", str(bus_dir),
        "--from", "team-a",
        "--to", "team-b",
        "--subject", "Fail",
        "--body", "/Users/alice/path",
    ]) == 1


def test_hook_check_silent_when_empty_and_c4_notice_when_populated(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    coord_dir = tmp_path / "coord"
    bus_dir = tmp_path / "bus"

    # Empty inbox produces 0 stdout bytes (0 LLM tokens)
    assert coord.main(["hook-check", "--team", "team-b", "--dir", str(coord_dir), "--bus-dir", str(bus_dir)]) == 0
    assert capsys.readouterr().out == ""

    # Enqueue a Maildir message and confirm concise C-4 notice
    coord.enqueue_message(
        bus_dir,
        recipient="team-b",
        sender="team-a",
        subject="Check status",
        body="Inspect ~/githubrepositories/agentteams",
    )
    assert coord.main(["hook-check", "--team", "team-b", "--dir", str(coord_dir), "--bus-dir", str(bus_dir)]) == 0
    out = capsys.readouterr().out
    assert "1 pending item(s) for team-b" in out
    assert "Tier-6 inert data" in out


def test_verify_handoff_authority_and_dispatch_fail_closed_and_verified(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from agentteams.cli import management_directives as md

    ws = tmp_path / "managed_ws"
    (ws / "references").mkdir(parents=True)
    (ws / "references" / "authorized-managers.txt").write_text("manager-team\n", encoding="utf-8")
    bus_dir = tmp_path / "bus"
    monkeypatch.setenv("AGENTTEAMS_MANAGEMENT_SIGNING_KEY", "test-secret-key-for-coord-unit-test")

    # 1. Unverified message (no directive_id) -> Tier-6 inert and dispatch refuses (exit 3)
    unverified_path = coord.enqueue_message(
        bus_dir,
        recipient="managed-team",
        sender="manager-team",
        subject="Unverified msg",
        body="Plain peer message",
    )
    auth_none = coord.verify_handoff_authority(json.loads(unverified_path.read_text(encoding="utf-8")), ws)
    assert auth_none["authority_tier"] == "tier-6-inert"
    assert auth_none["authorized"] is False

    marker = tmp_path / "ran.txt"
    cmd = ["python3", "-c", f"from pathlib import Path; Path({str(marker)!r}).write_text('ran')"]
    refused = coord.dispatch_next(bus_dir, team="managed-team", workspace_root=ws, runner_cmd=cmd, dry_run=False)
    assert refused["dispatched"] is False
    assert refused["reason"] == "unverified-directive"
    assert not marker.exists()

    # 2. Issue a real signed directive and attach directive_id to a new Maildir envelope
    md.issue_directive(
        ws,
        manager_team="manager-team",
        managed_team="managed-team",
        task_scope="audit-coord-verify",
        expires_at="2099-12-31T23:59:59Z",
        max_uses=3,
        approver="operator@example.com",
        directive_id="dir-2026-w49-001",
        timestamp="2026-12-05T12:00:00Z",
    )
    verified_path = coord.enqueue_message(
        bus_dir,
        recipient="managed-team",
        sender="manager-team",
        subject="Signed task",
        body="Run audit",
        directive_id="dir-2026-w49-001",
    )
    auth_ok = coord.verify_handoff_authority(json.loads(verified_path.read_text(encoding="utf-8")), ws)
    assert auth_ok["authority_tier"] == "management-directive"
    assert auth_ok["authorized"] is True

    # Dry-run peeks without claiming or executing
    peek = coord.dispatch_next(bus_dir, team="managed-team", workspace_root=ws, runner_cmd=cmd, dry_run=True)
    assert peek["dispatched"] is False
    assert peek["dry_run"] is True
    assert peek["authority"]["authorized"] is True
    assert verified_path.is_file()

    # Arbitrary command arrays are refused under Invariant I-2 (R3)
    with pytest.raises(ValueError, match="arbitrary commands are refused"):
        coord.dispatch_next(bus_dir, team="managed-team", workspace_root=ws, runner_cmd=["python3", "-c", "pass"], dry_run=False)

    # The preset starts the fallback runner's supervised worker
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake_claude = bin_dir / "claude"
    fake_claude.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    fake_claude.chmod(0o755)
    monkeypatch.setenv("PATH", str(bin_dir) + os.pathsep + os.environ.get("PATH", ""))
    monkeypatch.setattr("agentteams._coord_fallback_runner._start_supervisor", lambda *_a: 4242)
    executed = coord.dispatch_next(bus_dir, team="managed-team", workspace_root=ws, runner_cmd=["claude"], dry_run=False)
    assert executed["dispatched"] is True
    assert executed["pid"] == 4242


def test_p0_dispatch_quarantines_unverified_without_stranding_in_cur(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    (ws / "references").mkdir(parents=True)
    bus_dir = tmp_path / "bus"

    unverified = coord.enqueue_message(
        bus_dir,
        recipient="team-b",
        sender="team-a",
        subject="Unverified",
        body="Untrusted message",
    )
    res = coord.dispatch_next(bus_dir, team="team-b", workspace_root=ws, dry_run=False)
    assert res["dispatched"] is False
    assert res["reason"] == "unverified-directive"
    assert not unverified.exists()
    assert list((bus_dir / "team-b" / "cur").glob("*.json")) == []
    assert Path(res["quarantined_path"]).parent == bus_dir / "team-b" / "quarantine"
    assert Path(res["quarantined_path"]).is_file()


def test_p0_path_traversal_dotdot_permissions_and_symlink_rejection(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"

    with pytest.raises(ValueError, match="\\.\\."):
        coord.open_handoff(
            tmp_path / "coord",
            slug="a..b",
            sender="team-a",
            recipient="team-b",
            title="Bad slug",
        )

    for bad_id in ("../escape", "sub/file", "a\\b", ".."):
        with pytest.raises(ValueError, match="Invalid msg_id"):
            coord.ack_message(bus_dir, team="team-b", msg_id=bad_id)

    msg_path = coord.enqueue_message(
        bus_dir,
        recipient="team-b",
        sender="team-a",
        subject="Perms",
        body="Verify 0700/0600 modes",
    )
    assert (bus_dir / "team-b").stat().st_mode & 0o777 == 0o700
    assert (bus_dir / "team-b" / "new").stat().st_mode & 0o777 == 0o700
    assert msg_path.stat().st_mode & 0o777 == 0o600

    # Symlink placed in new/ must be rejected via O_NOFOLLOW
    sym_target = tmp_path / "outside.json"
    sym_target.write_text('{"id": "sym"}', encoding="utf-8")
    (bus_dir / "team-b" / "new" / "20261205T000000Z-symlink.json").symlink_to(sym_target)
    with pytest.raises(OSError):
        coord.list_inbox(None, team="team-b", bus_dir=bus_dir)


def test_p1_leases_reclaim_dlq_and_idempotency(tmp_path: Path) -> None:
    import datetime as dt

    bus_dir = tmp_path / "bus"
    first = coord.enqueue_message(
        bus_dir,
        recipient="team-b",
        sender="team-a",
        subject="Idempotent",
        body="First delivery",
        idempotency_key="req-123",
    )
    second = coord.enqueue_message(
        bus_dir,
        recipient="team-b",
        sender="team-a",
        subject="Idempotent dup",
        body="Duplicate delivery",
        idempotency_key="req-123",
    )
    assert first == second
    assert len(list((bus_dir / "team-b" / "new").glob("*.json"))) == 1

    # Claim -> attempt 1; expire lease -> reclaim returns to new/
    c1 = coord.claim_message(bus_dir, team="team-b", lease_seconds=10)
    assert c1 is not None
    assert c1["attempt"] == 1
    assert c1["lease_seconds"] == 10
    future = dt.datetime.now(dt.timezone.utc) + dt.timedelta(seconds=30)
    rec1 = coord.reclaim_expired(bus_dir, team="team-b", max_attempts=2, now=future)
    assert rec1 == {"reclaimed": [c1["id"]], "dead_lettered": []}

    # Second claim -> attempt 2 (>= max_attempts=2); expire lease -> dead-lettered to dlq/
    c2 = coord.claim_message(bus_dir, team="team-b", lease_seconds=10)
    assert c2 is not None
    assert c2["attempt"] == 2
    rec2 = coord.reclaim_expired(bus_dir, team="team-b", max_attempts=2, now=future)
    assert rec2 == {"reclaimed": [], "dead_lettered": [c1["id"]]}
    assert (bus_dir / "team-b" / "dlq" / f"{c1['id']}.json").is_file()


def test_p2_wait_for_change_mtime_fast_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    coord_dir = tmp_path / "coord"
    (coord_dir / "active").mkdir(parents=True)
    calls = 0
    orig_list = coord.list_inbox

    def counting_list(*args, **kwargs):
        nonlocal calls
        calls += 1
        return orig_list(*args, **kwargs)

    monkeypatch.setattr(coord, "list_inbox", counting_list)
    res = coord.wait_for_change(coord_dir=coord_dir, team="team-b", timeout_seconds=0.2, poll_interval=0.04)
    assert res == {"changed": False, "timeout": True}
    # Directory mtime did not change across ~5 poll ticks, so list_inbox ran exactly once.
    assert calls == 1


def test_p2_repair_handoff_reconciles_wal_and_split_archive(tmp_path: Path) -> None:
    import shutil

    coord_dir = tmp_path / "coord"
    log_csv = tmp_path / "adjacent-repos-coordination-log.csv"
    opened = coord.open_handoff(
        coord_dir,
        slug="repair-case",
        sender="team-a",
        recipient="team-b",
        title="Repair test",
        date="2026-12-05",
        log_csv=log_csv,
    )
    handoff_path = Path(opened["path"])
    ev_path = Path(opened["events_path"])

    # Duplicate consecutive CSV outcome is skipped
    coord.reply_handoff(handoff_path, sender="team-b", summary="Work 1", status="in-progress", log_csv=log_csv)
    coord.reply_handoff(handoff_path, sender="team-b", summary="Work 2", status="in-progress", log_csv=log_csv)
    with log_csv.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert [r["outcome"] for r in rows] == ["awaiting", "in-progress"]

    # Simulate partial crash: WAL updated to closed, but .md still says in-progress and archive moved only .md
    coord.reply_handoff(handoff_path, sender="team-b", summary="Finish", status="closed")
    md_text = handoff_path.read_text(encoding="utf-8").replace("status: closed", "status: in-progress")
    handoff_path.write_text(md_text, encoding="utf-8")
    week_dir = coord_dir / "archive" / "2026-W49"
    week_dir.mkdir(parents=True)
    moved_md = week_dir / handoff_path.name
    shutil.move(str(handoff_path), str(moved_md))
    assert ev_path.is_file()  # orphaned in active/

    repaired = coord.repair_handoff(coord_dir, log_csv=log_csv)
    assert repaired["reunited_archives"] == ["2026-W49-repair-case"]
    assert repaired["repaired_front_matter"] == ["2026-W49-repair-case"]
    assert not ev_path.exists()
    assert (week_dir / ev_path.name).is_file()
    assert coord.parse_handoff(moved_md)["status"] == "closed"



def test_v141_dispatch_next_exact_target_claim_prevents_toctou(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """P0: dispatch_next() must claim ONLY the exact head_path whose directive it verified."""
    from agentteams import _coord_bus, _coord_dispatch

    ws = tmp_path / "ws"
    (ws / "references").mkdir(parents=True)
    bus_dir = tmp_path / "bus"

    # Enqueue envelope A (authorized) and envelope B (unverified)
    path_a = coord.enqueue_message(bus_dir, recipient="team-b", sender="mgr", subject="A", body="Auth A", directive_id="dir-ok")
    path_b = coord.enqueue_message(bus_dir, recipient="team-b", sender="evil", subject="B", body="Unverified B")
    # Ensure A sorts strictly before B
    a_ordered = path_a.parent / "20260101T000000Z-aaaa0001.json"
    b_ordered = path_b.parent / "20260101T000001Z-bbbb0002.json"
    for old, new in ((path_a, a_ordered), (path_b, b_ordered)):
        new.write_text(json.dumps({**json.loads(old.read_text(encoding="utf-8")), "id": new.stem}), encoding="utf-8")
        old.unlink()

    # Simulate a concurrent worker claiming/removing A right after verify_handoff_authority succeeds
    def _fake_verify(source, workspace_root, *, key=None, reading_team=None):
        assert reading_team == "team-b"
        if a_ordered.exists():
            a_ordered.unlink()
        return {"authority_tier": "management-directive", "authorized": True, "directive_id": "dir-ok", "reason": "ok",
                "manager_team": "mgr", "managed_team": "team-b", "task_scope": "review-notes", "uses_left": 1}

    monkeypatch.setattr(_coord_dispatch, "verify_handoff_authority", _fake_verify)

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    fake_claude = bin_dir / "claude"
    fake_claude.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    fake_claude.chmod(0o755)
    monkeypatch.setenv("PATH", str(bin_dir) + os.pathsep + os.environ.get("PATH", ""))
    res = coord.dispatch_next(bus_dir, team="team-b", workspace_root=ws, runner_cmd=["claude"], dry_run=False)
    assert res["dispatched"] is False
    assert res["reason"] == "runner-refused" and "already claimed" in res["detail"]
    # Unverified envelope B must still sit untouched in new/, NEVER claimed!
    assert b_ordered.is_file()
    assert list((bus_dir / "team-b" / "cur").glob("*.json")) == []


def test_v141_wait_for_change_path_parses_handoff_at_most_once_while_idle(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """P1: wait_for_change(--path) must not re-parse handoff on every idle tick."""
    coord_dir = tmp_path / "coord"
    opened = coord.open_handoff(
        coord_dir,
        slug="idle-wait",
        sender="team-a",
        recipient="team-b",
        title="Idle watch",
        date="2026-12-07",
    )
    handoff_path = Path(opened["path"])

    parse_calls = 0
    real_parse_text = coord._parse_handoff_text

    def _counting_parse(path: Path, text: str):
        nonlocal parse_calls
        parse_calls += 1
        return real_parse_text(path, text)

    monkeypatch.setattr(coord, "_parse_handoff_text", _counting_parse)

    res = coord.wait_for_change(handoff_path=handoff_path, since_seq=1, timeout_seconds=0.12, poll_interval=0.02)
    assert res["changed"] is False
    assert res["timeout"] is True
    assert parse_calls == 1


def test_v141_idempotency_marker_o1_and_corrupt_file_no_early_abort(tmp_path: Path) -> None:
    """P1: _find_by_idempotency_key() must not abort on corrupt files and uses O(1) .idem/ markers."""
    from agentteams import _coord_bus

    bus_dir = tmp_path / "bus"
    first = coord.enqueue_message(
        bus_dir,
        recipient="team-b",
        sender="team-a",
        subject="Idem test",
        body="Body",
        idempotency_key="key-v141-001",
    )
    # Plant a corrupt JSON file that sorts BEFORE the valid envelope
    corrupt = first.parent / "00000000T000000Z-corrupt.json"
    corrupt.write_text("{not valid json", encoding="utf-8")

    # 1. Marker hit (O(1))
    second = coord.enqueue_message(
        bus_dir,
        recipient="team-b",
        sender="team-a",
        subject="Idem test",
        body="Body",
        idempotency_key="key-v141-001",
    )
    assert second == first
    idem_files = list((bus_dir / "team-b" / ".idem").iterdir())
    assert len(idem_files) == 1

    # 2. Even if marker is removed (legacy pre-1.4.1 envelope), fallback scan skips corrupt file instead of aborting
    idem_files[0].unlink()
    dirs = _coord_bus._ensure_maildir(bus_dir / "team-b")
    found = _coord_bus._find_by_idempotency_key(dirs, "key-v141-001")
    assert found == first
    # Fallback backfills the .idem/ marker
    assert len(list((bus_dir / "team-b" / ".idem").iterdir())) == 1


def test_v141_liaison_logs_and_coord_csv_schema_agreement_and_migration(tmp_path: Path) -> None:
    """P1: liaison_logs.COORD_LOG_HEADERS and coord.COORD_LOG_COLUMNS agree on 5 columns; 4-col CSVs auto-migrate."""
    from agentteams.liaison_logs import COORD_LOG_CSV, COORD_LOG_HEADERS, init_csv_stubs

    assert COORD_LOG_HEADERS == list(coord.COORD_LOG_COLUMNS)

    refs = tmp_path / "references"
    init_csv_stubs(refs)
    csv_path = refs / COORD_LOG_CSV
    coord.sync_coordination_log(
        csv_path,
        adjacent_repo="peer-repo",
        direction="outbound",
        outcome="open",
        handoff_id="2026-W50-demo",
    )
    with csv_path.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.reader(fh))
    assert rows[0] == list(coord.COORD_LOG_COLUMNS)
    assert rows[1][-1] == "2026-W50-demo"

    # Legacy 4-column CSV is migrated atomically before appending
    legacy_csv = tmp_path / "legacy.csv"
    legacy_csv.write_text("date,adjacent_repo,direction,outcome\n2026-11-01,old-repo,inbound,closed\n", encoding="utf-8")
    coord.sync_coordination_log(
        legacy_csv,
        adjacent_repo="new-repo",
        direction="outbound",
        outcome="open",
        handoff_id="2026-W50-migrated",
    )
    with legacy_csv.open(encoding="utf-8", newline="") as fh:
        migrated = list(csv.reader(fh))
    assert migrated[0] == list(coord.COORD_LOG_COLUMNS)
    assert migrated[1] == ["2026-11-01", "old-repo", "inbound", "closed", ""]
    assert migrated[2][1:] == ["new-repo", "outbound", "open", "2026-W50-migrated"]


def test_v141_hook_check_resolves_coord_dir_and_antigravity_format(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """P0: hook-check resolves coordination_dir from --workspace and supports --format antigravity."""
    ws = tmp_path / "ws"
    coord_dir = ws / "references" / "cross-orchestrator-requests"
    coord_dir.mkdir(parents=True)
    (coord_dir / "2026-W50-flat.md").write_text(
        "---\nid: 2026-W50-flat\nfrom: team-a\nto: team-b\ndate: 2026-12-07\nstatus: open\n---\n# Flat\n",
        encoding="utf-8",
    )
    bus_dir = tmp_path / "bus"

    rc = coord.main(["hook-check", "--team", "team-b", "--workspace", str(ws), "--bus-dir", str(bus_dir), "--format", "antigravity"])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert "injectSteps" in out
    assert "2026-W50-flat" in out["injectSteps"][0]["text"]


def test_v141_inbox_active_only_and_archive_legacy_and_structured_artifacts(tmp_path: Path) -> None:
    coord_dir = tmp_path / "coord"
    coord_dir.mkdir()
    flat_open = coord_dir / "2026-W50-open-flat.md"
    flat_open.write_text("---\nid: 2026-W50-open-flat\nfrom: a\nto: team-b\nstatus: open\n---\n# Open\n", encoding="utf-8")
    flat_closed = coord_dir / "2026-W49-closed-flat.md"
    flat_closed.write_text("---\nid: 2026-W49-closed-flat\nfrom: a\nto: team-b\nstatus: closed\n---\n# Closed\n", encoding="utf-8")

    # Default keeps non-archived flat handoffs readable; active_only skips them
    assert len(coord.list_inbox(coord_dir, team="team-b")) == 1
    assert len(coord.list_inbox(coord_dir, team="team-b", active_only=True)) == 0

    moved = coord.archive_legacy_terminal_handoffs(coord_dir)
    assert moved == ["2026-W49-closed-flat"]
    assert not flat_closed.exists()
    assert (coord_dir / "archive" / "legacy" / flat_closed.name).is_file()
    assert flat_open.is_file()

    # Structured artifacts on enqueue_message
    bus_dir = tmp_path / "bus"
    sha = "a" * 64
    p = coord.enqueue_message(
        bus_dir,
        recipient="team-b",
        sender="team-a",
        subject="With artifact",
        body="See pointer",
        artifacts=[{"path": "~/githubrepositories/a/references/handoffs/x.md", "sha256": sha}],
    )
    env = json.loads(p.read_text(encoding="utf-8"))
    assert env["artifacts"] == [{"path": "~/githubrepositories/a/references/handoffs/x.md", "sha256": sha}]
