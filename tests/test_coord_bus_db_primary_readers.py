"""Phase 2 PR-5c: all six coordination readers in ``bus-db`` mode, rollback CLI, mixed-peer watermarks & Maildir parity."""

from __future__ import annotations

import datetime as _dt
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

import pytest

from agentteams import (
    _bus_db,
    _bus_db_transfer,
    _coord_backend,
    _coord_bus,
    _coord_dispatch,
    _coord_dual,
    _coord_fleet,
    _coord_notify,
    _coord_stale_watchdog,
    coord,
    coord_daemon,
    coord_dashboard,
)
from agentteams.cli import management_directives as md
from agentteams.cli.app import main as agentteams_main

_SIGNING_KEY = "test-secret-key-for-pr5c-readers-suite-01"


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AGENTTEAMS_COORD_EXCLUSIVE", raising=False)
    monkeypatch.delenv("AGENTTEAMS_COORD_BACKEND", raising=False)


@pytest.fixture
def store(tmp_path: Path) -> Path:
    path = tmp_path / "store"
    path.mkdir(mode=0o700)
    return path


def _setup_workspace_directive(store: Path, monkeypatch: pytest.MonkeyPatch, *, team: str = "alpha",
                               directive_id: str = "dir-pr5c-1", max_uses: int = 5) -> tuple[Path, Path]:
    bus, ws = store / "bus", store / "ws"
    ws.mkdir(exist_ok=True)
    (ws / "references").mkdir(exist_ok=True)
    (ws / "references" / "authorized-managers.txt").write_text("manager-team\n", encoding="utf-8")
    monkeypatch.setenv("AGENTTEAMS_MANAGEMENT_SIGNING_KEY", _SIGNING_KEY)
    md.issue_directive(
        ws, manager_team="manager-team", managed_team=team, task_scope="draft-weekly-report",
        expires_at="2099-01-01T00:00:00Z", max_uses=max_uses, approver="operator",
        directive_id=directive_id, timestamp="2026-12-05T12:00:00Z",
    )
    return bus, ws


# ---------------------------------------------------------------------------
# Reader 1: --runner dispatch (dispatch_next + coord_daemon.poll_once)
# ---------------------------------------------------------------------------


def test_reader1_dispatch_next_bus_db_signed_ack_reply_and_quarantine(
    store: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AGENTTEAMS_COORD_BACKEND", "bus-db")
    bus, ws = _setup_workspace_directive(store, monkeypatch)
    out_file = store / "runner-out.json"
    runner_cmd = [
        sys.executable, "-c",
        (
            "import json, os, sys; "
            "open(sys.argv[1], 'w').write(json.dumps({"
            "'id': os.environ['AGENTTEAMS_COORD_MSG_ID'], "
            "'dir': os.environ['AGENTTEAMS_COORD_DIRECTIVE_ID'], "
            "'from': os.environ['AGENTTEAMS_COORD_SENDER']}))"
        ),
        str(out_file),
    ]

    bin_dir = store / "bin"
    bin_dir.mkdir(exist_ok=True)
    fake_claude = bin_dir / "claude"
    fake_claude.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    fake_claude.chmod(0o755)
    monkeypatch.setenv("PATH", str(bin_dir) + os.pathsep + os.environ.get("PATH", ""))
    runner_cmd = ["claude"]

    # 1. Unsigned ack reply is skipped and does not block the queue
    mgr = _coord_backend.get_backend(bus, "manager-team")
    ack_rep = mgr.enqueue(recipient="alpha", subject="Re: [closed] prev", body="done", is_ack_reply=True)
    res_ack = _coord_dispatch.dispatch_next(bus, team="alpha", workspace_root=ws, runner_cmd=runner_cmd, dry_run=False)
    assert res_ack["dispatched"] is False and res_ack["reason"] == "ack-reply"
    assert res_ack["message_id"] == ack_rep["id"]

    # 2. Signed directive is dispatched past the ack reply, claimed from bus.db, and runs in OS sandbox
    signed = mgr.enqueue(recipient="alpha", subject="Run task", body="go", directive_id="dir-pr5c-1")
    res_run = _coord_dispatch.dispatch_next(bus, team="alpha", workspace_root=ws, runner_cmd=runner_cmd, dry_run=False)
    assert res_run["dispatched"] is True and res_run["returncode"] == 0 and res_run["message_id"] == signed["id"]
    alpha = _coord_backend.get_backend(bus, "alpha")
    assert alpha.get(signed["id"], "cur") is not None
    assert alpha.get(signed["id"], "new") is None

    # 3. Unverified directive targeted via virtual bus.db msg_path is quarantined to Maildir and removed from bus.db
    bad = mgr.enqueue(recipient="alpha", subject="Bad dir", body="nope", directive_id="dir-unknown")
    virtual_path = bus / "alpha" / "new" / f"{bad['id']}.json"
    assert not virtual_path.exists()
    res_q = _coord_dispatch.dispatch_next(
        bus, team="alpha", workspace_root=ws, runner_cmd=runner_cmd, dry_run=False, msg_path=virtual_path
    )
    assert res_q["dispatched"] is False and res_q["reason"] == "unverified-directive"
    assert Path(res_q["quarantined_path"]).is_file()
    assert alpha.get(bad["id"], "new") is None


def test_reader1_poll_once_runner_respects_grace_and_increments_turns(
    store: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AGENTTEAMS_COORD_BACKEND", "bus-db")
    bus, ws = _setup_workspace_directive(store, monkeypatch)
    mgr = _coord_backend.get_backend(bus, "manager-team")
    msg = mgr.enqueue(recipient="alpha", subject="Scheduled", body="run", directive_id="dir-pr5c-1")
    enq_ts = _dt.datetime.fromisoformat(msg["ts"]).timestamp()
    bin_dir = store / "bin"
    bin_dir.mkdir(exist_ok=True)
    fake_claude = bin_dir / "claude"
    fake_claude.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    fake_claude.chmod(0o755)
    monkeypatch.setenv("PATH", str(bin_dir) + os.pathsep + os.environ.get("PATH", ""))
    runner_cmd = ["claude"]

    # Within grace window -> grace-wait
    r_wait = coord_daemon.poll_once(
        bus, {"alpha": ws}, grace_seconds=60.0, runner_cmd=runner_cmd, dry_run=False, now=enq_ts + 5.0
    )
    assert any(r.get("action") == "grace-wait" and r.get("message_id") == msg["id"] for r in r_wait)

    # Past grace window -> dispatched and turn count incremented
    r_run = coord_daemon.poll_once(
        bus, {"alpha": ws}, grace_seconds=60.0, runner_cmd=runner_cmd, dry_run=False, now=enq_ts + 120.0
    )
    assert any(r.get("action") == "dispatch" and r.get("dispatched") is True and r.get("message_id") == msg["id"] for r in r_run)
    assert coord_daemon._read_turn_state(bus).get(f"alpha:{msg['id']}") == 1


# ---------------------------------------------------------------------------
# Reader 2: idle wake-ups (with head-of-line dedup in bus-db mode)
# ---------------------------------------------------------------------------


def test_reader2_idle_wakeup_bus_db_and_hol_dedup(store: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENTTEAMS_COORD_BACKEND", "bus-db")
    bus, ws = store / "bus", store / "ws"
    ws.mkdir()
    beta = _coord_backend.get_backend(bus, "beta")
    m1 = beta.enqueue(recipient="alpha", subject="First", body="b1")
    m2 = beta.enqueue(recipient="alpha", subject="Second", body="b2")
    assert not (bus / "alpha" / "new" / f"{m1['id']}.json").exists()
    base_ts = _dt.datetime.fromisoformat(m2["ts"]).timestamp() + 120.0

    # First sweep wakes m1 (records wakeup attempt even without live Antigravity LS)
    woken_ids: list[str] = []

    def fake_wakeup(bus_dir: Path, **kw: Any) -> dict[str, Any]:
        woken_ids.append(kw["msg_id"])
        st = coord_daemon._read_wakeup_state(bus_dir)
        st["msg_ids"][kw["msg_id"]] = {"attempts": 1, "last_ts": kw["now"]}
        coord_daemon._write_json_0600(coord_daemon._wakeup_state_path(bus_dir), st)
        return {"action": "idle-wakeup", "team": kw["team"], "message_id": kw["msg_id"], "woken": True}

    monkeypatch.setattr(coord_daemon, "dispatch_idle_session_wakeup", fake_wakeup)

    first_id, second_id = sorted([m1["id"], m2["id"]])
    r1 = coord_daemon.poll_once(bus, {"alpha": ws}, grace_seconds=30.0, idle_wakeup=True, dry_run=False, now=base_ts)
    assert any(r.get("action") == "idle-wakeup" and r.get("message_id") == first_id for r in r1)

    # Second sweep skips already-woken head and wakes second via bus.db env_by_path without disk reads
    r2 = coord_daemon.poll_once(bus, {"alpha": ws}, grace_seconds=30.0, idle_wakeup=True, dry_run=False, now=base_ts + 5.0)
    assert any(r.get("action") == "idle-wakeup" and r.get("message_id") == second_id for r in r2)
    assert woken_ids == [first_id, second_id]


# ---------------------------------------------------------------------------
# Reader 3: turn-count dead-letter (BusDbBackend + DualBackend)
# ---------------------------------------------------------------------------


def test_reader3_turn_count_dead_letter_bus_db_and_bounce(store: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENTTEAMS_COORD_BACKEND", "bus-db")
    bus, ws = _setup_workspace_directive(store, monkeypatch)
    mgr = _coord_backend.get_backend(bus, "manager-team")
    msg = mgr.enqueue(recipient="alpha", subject="Looping task", body="again", directive_id="dir-pr5c-1",
                      correlation_id="corr-loop-1")
    enq_ts = _dt.datetime.fromisoformat(msg["ts"]).timestamp()
    # Pre-seed turn count at max_auto_turns=1
    coord_daemon._write_json_0600(coord_daemon._turn_state_path(bus), {"alpha:corr-loop-1": 1})

    res = coord_daemon.poll_once(
        bus, {"alpha": ws}, grace_seconds=10.0, max_auto_turns=1, dry_run=False, now=enq_ts + 60.0
    )
    dlq_events = [r for r in res if r.get("action") == "dlq-max-auto-turns"]
    assert len(dlq_events) == 1
    assert dlq_events[0]["message_id"] == msg["id"]
    assert dlq_events[0]["bounced_to"] == "manager-team"

    alpha = _coord_backend.get_backend(bus, "alpha")
    assert alpha.get(msg["id"], "new") is None
    assert alpha.get(msg["id"], "dlq") is not None
    # Bounce delivered into bus.db for manager-team and watermarks refreshed
    mgr_inbox = mgr.inbox()
    assert len(mgr_inbox) == 1 and mgr_inbox[0]["message_type"] == "dlq-bounce"
    assert _coord_notify.read_watermark(bus, "alpha")["pending"] == 0
    assert _coord_notify.read_watermark(bus, "manager-team")["pending"] == 1


def test_reader3_dual_backend_dead_letter_zero_diff(store: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENTTEAMS_COORD_BACKEND", "dual")
    bus = store / "bus"
    beta = _coord_backend.get_backend(bus, "beta")
    alpha = _coord_backend.get_backend(bus, "alpha")
    msg = beta.enqueue(recipient="alpha", subject="Dual DLQ", body="body")
    bounce = alpha.dead_letter(Path(msg["path"]), reason="max-auto-turns-exceeded (3)")
    assert bounce is not None and bounce["bounced_to"] == "beta"
    diff = _coord_dual.backend_diff(bus)
    assert diff["match"] is True, diff["differences"]


# ---------------------------------------------------------------------------
# Reader 4: fleet_status + watch_inbox
# ---------------------------------------------------------------------------


def test_reader4_fleet_status_and_watch_inbox_bus_db(store: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENTTEAMS_COORD_BACKEND", "bus-db")
    bus = store / "bus"
    beta = _coord_backend.get_backend(bus, "beta")
    # bus.db-only team ("gamma") with no Maildir directory and not in teams.json
    m_new = beta.enqueue(recipient="gamma", subject="Pending", body="b")
    m_cur = beta.enqueue(recipient="gamma", subject="Claimed", body="b")
    m_dlq = beta.enqueue(recipient="gamma", subject="Dead", body="b")
    gamma = _coord_backend.get_backend(bus, "gamma")
    gamma.claim_specific(bus / "gamma" / "new" / f"{m_cur['id']}.json")
    gamma.dead_letter(bus / "gamma" / "new" / f"{m_dlq['id']}.json", reason="test-dlq")
    # Quarantine stays in Maildir
    m_q = beta.enqueue(recipient="gamma", subject="Bad", body="b")
    gamma.quarantine(bus / "gamma" / "new" / f"{m_q['id']}.json")
    # Undrained peer Maildir message (not in bus.db yet) should be counted without double-counting
    _coord_bus.enqueue_message(bus, recipient="gamma", sender="peer", subject="Undrained", body="b")

    now_ts = _dt.datetime.fromisoformat(m_new["ts"]).timestamp() + 45.0
    rep = _coord_fleet.fleet_status(bus, team_roots_file=store / "no-teams.json", now=now_ts)
    by_team = {r["team"]: r for r in rep["teams"]}
    assert "gamma" in by_team
    g = by_team["gamma"]
    assert g["new_count"] == 2  # m_new (bus.db) + 1 undrained Maildir peer file
    assert g["cur_count"] == 1
    assert g["dlq_count"] == 1
    assert g["quarantine_count"] == 1
    assert g["oldest_age_seconds"] is not None and g["oldest_age_seconds"] >= 0.0

    # watch_inbox sees pending bus.db message immediately
    w = _coord_fleet.watch_inbox(bus, team="gamma", once=True, timeout_seconds=1.0)
    assert w["changed"] is True and w["count"] == 2 and w["oldest_id"] == m_new["id"]


# ---------------------------------------------------------------------------
# Reader 5: coord_dashboard.collect_snapshot
# ---------------------------------------------------------------------------


def test_reader5_dashboard_collect_snapshot_bus_db_and_readonly(store: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENTTEAMS_COORD_BACKEND", "bus-db")
    bus = store / "bus"

    # Read-only when bus.db does not exist: must NOT create bus.db
    snap_empty = coord_dashboard.collect_snapshot(bus, store / "missing-teams.json", now=time.time())
    assert snap_empty["totals"]["teams"] == 0
    assert not (store / "bus.db").exists()

    beta = _coord_backend.get_backend(bus, "beta")
    alpha = _coord_backend.get_backend(bus, "alpha")
    task = beta.enqueue(recipient="alpha", subject="Overdue", body="do it")
    # Ack reply (non-blocked) and future not_before should not mark team stale on their own
    beta.enqueue(recipient="alpha", subject="Re: [closed] ok", body="done", is_ack_reply=True)
    cur_msg = beta.enqueue(recipient="alpha", subject="In progress", body="wip")
    alpha.claim_specific(bus / "alpha" / "new" / f"{cur_msg['id']}.json")
    done_msg = beta.enqueue(recipient="alpha", subject="Done", body="ok")
    alpha.claim_specific(bus / "alpha" / "new" / f"{done_msg['id']}.json")
    alpha.ack(msg_id=done_msg["id"], notify_sender=False)
    dlq_msg = beta.enqueue(recipient="alpha", subject="DLQ", body="fail")
    alpha.dead_letter(bus / "alpha" / "new" / f"{dlq_msg['id']}.json", reason="test")
    q_msg = beta.enqueue(recipient="alpha", subject="Quar", body="bad")
    alpha.quarantine(bus / "alpha" / "new" / f"{q_msg['id']}.json")

    future_ts = _dt.datetime.fromisoformat(task["ts"]).timestamp() + 4000.0
    snap = coord_dashboard.collect_snapshot(bus, store / "missing-teams.json", stale_after_seconds=600.0, now=future_ts)
    by_team = {r["team"]: r for r in snap["teams"]}
    a = by_team["alpha"]
    assert a["new"] == 2  # task + ack reply
    assert a["cur"] == 1
    assert a["done"] == 1
    assert a["dlq"] == 1
    assert a["quarantine"] == 1
    assert a["oldest_new_seconds"] is not None and a["oldest_new_seconds"] >= 3900
    assert a["oldest_task_seconds"] is not None and a["oldest_task_seconds"] >= 3900
    assert a["stale"] is True


# ---------------------------------------------------------------------------
# Reader 6: stale watchdog
# ---------------------------------------------------------------------------


def test_reader6_stale_watchdog_bus_db_detects_and_dedups(store: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENTTEAMS_COORD_BACKEND", "bus-db")
    bus, ws = store / "bus", store / "ws"
    ws.mkdir()
    beta = _coord_backend.get_backend(bus, "beta")
    alpha = _coord_backend.get_backend(bus, "alpha")
    m_new = beta.enqueue(recipient="alpha", subject="Stale new", body="b")
    m_cur = beta.enqueue(recipient="alpha", subject="Stale cur", body="b")
    alpha.claim_specific(bus / "alpha" / "new" / f"{m_cur['id']}.json")
    stale_now = _dt.datetime.fromisoformat(m_cur["ts"]).timestamp() + 4 * 3600.0

    # First sweep detects both stale bus.db messages and enqueues watchdog reminders into bus.db
    r1 = _coord_stale_watchdog.sweep_stale_sessions(
        bus, {"alpha": ws}, stale_after_seconds=3600.0, dry_run=False, now=stale_now
    )
    pinged_targets = {r["target_id"] for r in r1 if r.get("pinged")}
    assert f"msg:{m_new['id']}" in pinged_targets
    assert f"msg:{m_cur['id']}" in pinged_targets
    reminders = [e for e in alpha.inbox() if e.get("from") == "coord-watchdog"]
    assert len(reminders) == 2

    # Second sweep (even past another stale window) deduplicates via _has_open_watchdog_reminder against bus.db
    r2 = _coord_stale_watchdog.sweep_stale_sessions(
        bus, {"alpha": ws}, stale_after_seconds=3600.0, dry_run=False, now=stale_now + 4 * 3600.0
    )
    assert all(r.get("deduped") for r in r2 if r.get("target_id") in pinged_targets)
    assert len([e for e in alpha.inbox() if e.get("from") == "coord-watchdog"]) == 2


# ---------------------------------------------------------------------------
# Mixed-peer watermark & drain
# ---------------------------------------------------------------------------


def test_mixed_peer_maildir_writer_hook_check_and_drain_restores_watermark(
    store: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bus, ws = store / "bus", store / "ws"
    ws.mkdir()

    # 1. bus-db sender writes row to bus.db -> combined pending = 1
    monkeypatch.setenv("AGENTTEAMS_COORD_BACKEND", "bus-db")
    m_db = _coord_backend.get_backend(bus, "beta").enqueue(recipient="alpha", subject="From bus-db", body="b1")
    wm1 = _coord_notify.read_watermark(bus, "alpha")
    assert wm1["pending"] == 1

    # 2. Maildir-only peer enqueues to Maildir new/ -> Maildir-only pending = 1, seq increments
    monkeypatch.setenv("AGENTTEAMS_COORD_BACKEND", "maildir")
    m_md = _coord_backend.get_backend(bus, "peer").enqueue(recipient="alpha", subject="From maildir", body="b2")
    wm2 = _coord_notify.read_watermark(bus, "alpha")
    assert wm2["seq"] > wm1["seq"]
    assert wm2["pending"] == 1  # Maildir peer does not open bus.db

    # 3. bus-db hook_check still sees BOTH messages
    monkeypatch.setenv("AGENTTEAMS_COORD_BACKEND", "bus-db")
    hc = coord.hook_check(None, team="alpha", bus_dir=bus, workspace_root=ws, record_seen=True)
    seen_ids = {item["id"] for item in hc["items"]}
    assert {m_db["id"], m_md["id"]} <= seen_ids

    # 4. drain_tick drains the Maildir peer file into bus.db and restores combined watermark pending = 2
    drained = _bus_db_transfer.drain_tick(bus, ["alpha"])
    assert drained and drained[0]["drained"] == 1
    wm3 = _coord_notify.read_watermark(bus, "alpha")
    assert wm3["pending"] == 2


# ---------------------------------------------------------------------------
# Rollback CLI: export-maildir / --coord-export-maildir (exit 0, 1, 2)
# ---------------------------------------------------------------------------


def test_export_maildir_cli_exit_codes(
    store: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    monkeypatch.setenv("AGENTTEAMS_COORD_BACKEND", "bus-db")
    bus = store / "bus"
    msg = _coord_backend.get_backend(bus, "beta").enqueue(recipient="alpha", subject="Export me", body="b")

    # Exit 0 on clean export
    assert coord.main(["export-maildir", "--bus-dir", str(bus), "--team", "alpha", "--json"]) == 0
    rep = json.loads(capsys.readouterr().out)
    assert rep["written"] == 1 and rep["conflicts"] == []

    # Exit 1 on live-bucket conflict (same id already in Maildir cur/)
    (bus / "alpha" / "cur").mkdir(parents=True, exist_ok=True)
    (bus / "alpha" / "cur" / f"{msg['id']}.json").write_text("{}", encoding="utf-8")
    assert coord.main(["export-maildir", "--bus-dir", str(bus), "--team", "alpha", "--json"]) == 1
    rep_c = json.loads(capsys.readouterr().out)
    assert f"alpha/{msg['id']}" in rep_c["conflicts"]

    # Exit 2 under exclusive profile (C8)
    monkeypatch.setattr(coord, "DEFAULT_BUS_DIR", bus)
    monkeypatch.setenv("AGENTTEAMS_COORD_EXCLUSIVE", "1")
    assert agentteams_main(["--coord-export-maildir", "--json"]) == 2
    assert "ExclusiveProfileError" in capsys.readouterr().err


# ---------------------------------------------------------------------------
# Maildir mode regression: zero bus.db opens across all 6 readers
# ---------------------------------------------------------------------------


def test_maildir_mode_never_opens_bus_db_across_all_readers(store: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENTTEAMS_COORD_BACKEND", "maildir")
    bus, ws = store / "bus", store / "ws"
    ws.mkdir()
    _coord_bus.enqueue_message(bus, recipient="alpha", sender="beta", subject="Plain", body="b")

    def _forbid(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("bus.db must never be opened in maildir mode")

    monkeypatch.setattr(_bus_db, "open_bus_db", _forbid)
    monkeypatch.setattr(_bus_db, "open_bus_db_readonly", _forbid)

    _coord_dispatch.dispatch_next(bus, team="alpha", workspace_root=ws, dry_run=True)
    coord_daemon.poll_once(bus, {"alpha": ws}, dry_run=True, idle_wakeup=True)
    _coord_fleet.fleet_status(bus, team_roots_file=store / "none.json")
    _coord_fleet.watch_inbox(bus, team="alpha", once=True, timeout_seconds=0.1)
    coord_dashboard.collect_snapshot(bus, store / "none.json")
    _coord_stale_watchdog.sweep_stale_sessions(bus, {"alpha": ws}, dry_run=True)
    assert not (store / "bus.db").exists()
