"""Tests for agentteams.coord (structured handoffs, Maildir bus, reactive watcher, OPSEC)."""

from __future__ import annotations

import csv
import json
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

    # Execute runs runner_cmd with safe env and zero shell=True
    env_out = tmp_path / "env.json"
    cmd_env = [
        "python3", "-c",
        (
            "import json, os; from pathlib import Path; "
            f"Path({str(env_out)!r}).write_text(json.dumps({{'msg': os.environ['AGENTTEAMS_COORD_MSG_ID'], 'dir': os.environ['AGENTTEAMS_COORD_DIRECTIVE_ID']}}))"
        ),
    ]
    executed = coord.dispatch_next(bus_dir, team="managed-team", workspace_root=ws, runner_cmd=cmd_env, dry_run=False)
    assert executed["dispatched"] is True
    assert executed["returncode"] == 0
    captured = json.loads(env_out.read_text(encoding="utf-8"))
    assert captured["dir"] == "dir-2026-w49-001"
    assert captured["msg"] == executed["message_id"]

