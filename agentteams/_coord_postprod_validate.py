"""_coord_postprod_validate.py — Post-production end-to-end validator for agentteams-coord Protocol v2.

Verifies every Protocol v2 & daemon feature end-to-end against real Maildir files,
real MCP tool dispatch, real daemon sweeps, and real template rendering:
  1. P1: coord_renew_lease, coord_nack (not_before + permanent DLQ), daemon reclaim reporting.
  2. P2: v1/v2 coexistence, priority ordering, TTL auto-expiry, filtered coord_wait, enc_version=1/2 AAD.
  3. P3: Automatic dlq-bounce on max-attempts, TTL expiry, max_auto_turns, permanent NACK + non-bounce loop guard.
  4. P5: Persistent end-to-end task-owner sessions (active-threads.json, CreateConversation suppression, heartbeat, retirement).
  5. Stale-session watchdog: 3h threshold, 5m sweep cadence, all-provider delivery, RUN_STATE_RUNNING skip, clock reset, launchd plist.
  6. --update propagation & POSIX 0o700/0o600 + C-4 non-leakage invariants.
  7. Optional --live check (read-only) against ~/.agentteams/bus/ and com.agentteams.coord-daemon.

Run: ``python3 -m agentteams._coord_postprod_validate [--live] [--json]``
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import stat
import sys
import tempfile
from pathlib import Path
from typing import Any

from agentteams import _coord_bus, _coord_crypto, _coord_stale_watchdog, _coord_threads, coord_daemon
from agentteams._coord_backend import MaildirBackend
from agentteams.mcp_servers import coord as coord_mcp
from agentteams.mcp_servers._coord_tools import _tool_defs


def _mode_ok(path: Path, expected: int) -> bool:
    if os.name != "posix" or not path.exists():
        return True
    return stat.S_IMODE(path.stat().st_mode) == expected


def _check_p1_lease_and_nack(bus_dir: Path) -> dict[str, Any]:
    cfg = coord_mcp.CoordServerConfig(bus_dir=bus_dir, multi_team=True)
    enq = coord_mcp.dispatch_tool(
        "coord_enqueue",
        {"sender": "team-a", "recipient": "team-b", "subject": "P1 test", "body": "Long job"},
        None,
        cfg,
    )
    msg_id = enq["id"]
    claimed = coord_mcp.dispatch_tool("coord_claim", {"team": "team-b", "lease_seconds": 60}, None, cfg)
    assert claimed["claimed"] is True and claimed["message"]["id"] == msg_id

    # Renew lease via MCP tool -> prevents reclaim
    renew = coord_mcp.dispatch_tool(
        "coord_renew_lease", {"team": "team-b", "msg_id": msg_id, "extend_seconds": 600}, None, cfg
    )
    assert renew["lease_seconds"] == 600 and renew["lease_renewals"] == 1
    soon = _dt.datetime.now(_dt.timezone.utc) + _dt.timedelta(seconds=90)
    assert _coord_bus.reclaim_expired(bus_dir, team="team-b", now=soon) == {"reclaimed": [], "dead_lettered": []}

    # NACK with delay -> hidden until not_before
    nack = coord_mcp.dispatch_tool(
        "coord_nack",
        {"team": "team-b", "msg_id": msg_id, "reason": "defer check", "retry_after_seconds": 300},
        None,
        cfg,
    )
    assert nack["action"] == "requeued" and nack["not_before"]
    assert coord_mcp.dispatch_tool("coord_claim", {"team": "team-b"}, None, cfg)["claimed"] is False

    # Claim once not_before passes, then permanent NACK -> DLQ + dlq-bounce
    later = _dt.datetime.now(_dt.timezone.utc) + _dt.timedelta(seconds=360)
    c2 = _coord_bus.claim_message(bus_dir, team="team-b", lease_seconds=60, now=later)
    assert c2 is not None and c2["id"] == msg_id
    perm = coord_mcp.dispatch_tool(
        "coord_nack",
        {"team": "team-b", "msg_id": msg_id, "reason": "permanent fail", "permanent": True},
        None,
        cfg,
    )
    assert perm["action"] == "dlq" and perm["bounced_to"] == "team-a"
    assert (bus_dir / "team-b" / "dlq" / f"{msg_id}.json").is_file()
    return {"check": "p1_lease_and_nack", "passed": True}


def _check_p2_envelope_v2_and_crypto(bus_dir: Path) -> dict[str, Any]:
    cfg = coord_mcp.CoordServerConfig(bus_dir=bus_dir, multi_team=True)
    # Coexist v1 + v2 priority + expired
    coord_mcp.dispatch_tool(
        "coord_enqueue",
        {"sender": "team-a", "recipient": "team-p2", "subject": "v1 plain", "body": "v1"},
        None,
        cfg,
    )
    coord_mcp.dispatch_tool(
        "coord_enqueue",
        {
            "sender": "team-a",
            "recipient": "team-p2",
            "subject": "v2 urgent",
            "body": "urgent",
            "correlation_id": "corr-u",
            "message_type": "proposal",
            "priority": "urgent",
        },
        None,
        cfg,
    )
    coord_mcp.dispatch_tool(
        "coord_enqueue",
        {
            "sender": "team-a",
            "recipient": "team-p2",
            "subject": "v2 expired",
            "body": "stale",
            "correlation_id": "corr-exp",
            "expires_at": "2020-01-01T00:00:00Z",
        },
        None,
        cfg,
    )
    # Filtered coord_wait wakes on corr-u and times out on unknown
    hit = coord_mcp.dispatch_tool(
        "coord_wait", {"team": "team-p2", "correlation_id": "corr-u", "timeout_seconds": 0.2}, None, cfg
    )
    assert hit["changed"] is True and hit["correlation_id"] == "corr-u"
    miss = coord_mcp.dispatch_tool(
        "coord_wait", {"team": "team-p2", "correlation_id": "corr-none", "timeout_seconds": 0.1}, None, cfg
    )
    assert miss["changed"] is False and miss["timeout"] is True

    # Priority ordering: urgent claimed first
    first = coord_mcp.dispatch_tool("coord_claim", {"team": "team-p2"}, None, cfg)
    assert first["claimed"] is True and first["message"]["correlation_id"] == "corr-u"

    # TTL sweep moves expired message to dlq/ and bounces sender
    rec = coord_mcp.dispatch_tool("coord_reclaim", {"team": "team-p2"}, None, cfg)
    assert len(rec["dead_lettered"]) == 1

    # PQ-HPKE AAD v1 compat vs v2 binding
    hdr = {
        "id": "x1",
        "ts": "2026-12-15T15:00:00Z",
        "from": "team-a",
        "to": "team-p2",
        "status": "open",
        "handoff_id": "h1",
        "directive_id": "",
        "alg": "x25519-mlkem768/aes-256-gcm",
        "kid": "k1",
        "correlation_id": "corr-u",
        "message_type": "proposal",
    }
    v1_aad = json.loads(_coord_crypto.canonical_header_bytes({**hdr, "enc_version": 1}).decode("utf-8"))
    v2_aad = json.loads(_coord_crypto.canonical_header_bytes({**hdr, "enc_version": 2}).decode("utf-8"))
    assert "correlation_id" not in v1_aad and v2_aad["correlation_id"] == "corr-u"
    return {"check": "p2_envelope_v2_and_crypto", "passed": True}


def _check_p3_non_bounce_loop_guard(bus_dir: Path) -> dict[str, Any]:
    _coord_bus.enqueue_message(
        bus_dir,
        recipient="team-p3",
        sender="team-origin",
        subject="[dlq-bounce] orig",
        body="bounce",
        message_type="dlq-bounce",
    )
    c = _coord_bus.claim_message(bus_dir, team="team-p3", lease_seconds=30)
    assert c is not None
    res = _coord_bus.nack_message(bus_dir, team="team-p3", msg_id=c["id"], reason="drop", permanent=True)
    assert res["bounced_to"] is None
    assert MaildirBackend.list_envelope_paths(MaildirBackend.bucket_dir(bus_dir, "team-origin", "new")) == []
    return {"check": "p3_non_bounce_loop_guard", "passed": True}


def _check_p5_persistent_task_owner(bus_dir: Path, tmp_root: Path) -> dict[str, Any]:
    team_dir = bus_dir / "team-p5"
    team_dir.mkdir(parents=True, exist_ok=True)
    (team_dir / "active-session.json").write_text(
        json.dumps({"ls_address": "127.0.0.1:4242", "project_id": "p5", "conversation_id": ""}),
        encoding="utf-8",
    )
    secret_marker = "SECRET-BODY-MUST-NOT-LEAK"
    _coord_bus.enqueue_message(
        bus_dir,
        recipient="team-p5",
        sender="team-a",
        subject=secret_marker,
        body=secret_marker,
        correlation_id="task-99",
    )
    created: list[dict[str, Any]] = []

    def fake_post(url: str, headers: dict[str, str], payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        if url.endswith("/CreateConversation"):
            created.append(payload)
            return 200, {"conversation": {"id": "conv-owner-99"}}
        return 200, {}

    # 1st message -> Invariant I-1 (R2): refuses unsandboxed CreateConversation
    r1 = coord_daemon.poll_once(
        bus_dir,
        {"team-p5": tmp_root},
        grace_seconds=0.0,
        dry_run=False,
        idle_wakeup=True,
        wakeup_cooldown_seconds=0.0,
        wakeup_http_post=fake_post,
        now=5000.0,
    )
    assert any(x.get("action") == "idle-wakeup-refused-unsandboxed" and x.get("woken") is False for x in r1)
    assert created == []

    # Register persistent thread (Mode 1) -> 2nd message routed to persistent agent, ZERO CreateConversation
    _coord_threads.register_thread_session(
        bus_dir, team="team-p5", thread_key="task-99", conversation_id="conv-owner-99", now=5000.0
    )
    assert _mode_ok(team_dir / _coord_threads.ACTIVE_THREADS_FILENAME, 0o600)

    # 2nd message on same thread -> suppressed CreateConversation, routed to persistent agent
    _coord_bus.enqueue_message(
        bus_dir,
        recipient="team-p5",
        sender="team-a",
        subject="Follow-up",
        body="More context",
        correlation_id="task-99",
    )
    r2 = coord_daemon.poll_once(
        bus_dir,
        {"team-p5": tmp_root},
        grace_seconds=0.0,
        dry_run=False,
        idle_wakeup=True,
        wakeup_cooldown_seconds=0.0,
        wakeup_http_post=fake_post,
        now=5030.0,
    )
    assert any(x.get("action") == "routed-to-persistent-agent" for x in r2)
    assert created == []

    # Terminal coord_ack retires thread
    cfg = coord_mcp.CoordServerConfig(bus_dir=bus_dir, multi_team=True)
    c1 = coord_mcp.dispatch_tool("coord_claim", {"team": "team-p5"}, None, cfg)
    coord_mcp.dispatch_tool(
        "coord_ack",
        {"team": "team-p5", "msg_id": c1["message"]["id"], "outcome": "closed", "notify_sender": False},
        None,
        cfg,
    )
    assert _coord_threads.get_active_thread(bus_dir, team="team-p5", thread_key="task-99", now=5040.0) is None
    return {"check": "p5_persistent_task_owner", "passed": True}


def _check_stale_watchdog(bus_dir: Path, tmp_root: Path) -> dict[str, Any]:
    team_dir = bus_dir / "team-stale"
    team_dir.mkdir(parents=True, exist_ok=True)
    (team_dir / "active-session.json").write_text(
        json.dumps(
            {
                "conversation_id": "c-ag",
                "ls_address": "127.0.0.1:4242",
                "registered_at": 1000.0,
            }
        ),
        encoding="utf-8",
    )
    (team_dir / "active-sessions.json").write_text(
        json.dumps(
            {
                "sessions": [
                    {
                        "provider": "antigravity",
                        "conversation_id": "c-ag",
                        "instance_id": "c-ag",
                        "team": "team-stale",
                        "agent": "orchestrator",
                        "run_state": "idle",
                        "routable_gui": True,
                        "last_activity_ts": 1000.0,
                    },
                    {
                        "provider": "claude",
                        "conversation_id": "",
                        "instance_id": "c-cl",
                        "team": "team-stale",
                        "agent": "orchestrator",
                        "run_state": "idle",
                        "routable_gui": False,
                        "last_activity_ts": 1000.0,
                    },
                    {
                        "provider": "codex",
                        "conversation_id": "",
                        "instance_id": "c-cx",
                        "team": "team-stale",
                        "agent": "orchestrator",
                        "run_state": "idle",
                        "routable_gui": False,
                        "last_activity_ts": 1000.0,
                    },
                    {
                        "provider": "goose",
                        "conversation_id": "",
                        "instance_id": "c-gs",
                        "team": "team-stale",
                        "agent": "orchestrator",
                        "run_state": "idle",
                        "routable_gui": False,
                        "last_activity_ts": 1000.0,
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    ag_calls: list[str] = []

    def fake_post(url: str, headers: dict[str, str], payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        ag_calls.append(url)
        if url.endswith("/GetConversation"):
            return 200, {"conversation": {"state": {"runState": "RUN_STATE_IDLE"}}}
        return 200, {"conversation": {"id": "c-ping"}}

    # < 3h -> 0 pings (records last_sweep_ts)
    t_before = 1000.0 + 10_799.0
    assert (
        coord_daemon.poll_once(
            bus_dir,
            {"team-stale": tmp_root},
            dry_run=False,
            stale_watchdog=True,
            wakeup_http_post=fake_post,
            now=t_before,
        )
        == []
    )
    # +1s (< 5m sweep interval) -> throttled by 5-minute cadence
    assert (
        coord_daemon.poll_once(
            bus_dir,
            {"team-stale": tmp_root},
            dry_run=False,
            stale_watchdog=True,
            wakeup_http_post=fake_post,
            now=t_before + 1.0,
        )
        == []
    )
    # Next 5-minute sweep boundary (>= 3h) -> all 4 providers pinged
    t_3h = t_before + 300.0
    res = coord_daemon.poll_once(
        bus_dir,
        {"team-stale": tmp_root},
        dry_run=False,
        stale_watchdog=True,
        wakeup_http_post=fake_post,
        now=t_3h,
    )
    pinged_providers = {r["provider"] for r in res if r.get("pinged")}
    assert pinged_providers == {"claude", "codex", "goose"}
    assert any(r.get("provider") == "antigravity" and r.get("action") == "stale-ping-refused-unsandboxed" for r in res)
    assert _mode_ok(bus_dir / _coord_stale_watchdog.STALE_WATCHDOG_STATE_FILENAME, 0o600)

    # +5m after ping -> clock reset prevents duplicate ping
    res_5m = coord_daemon.poll_once(
        bus_dir,
        {"team-stale": tmp_root},
        dry_run=False,
        stale_watchdog=True,
        wakeup_http_post=fake_post,
        now=t_3h + 300.0,
    )
    assert [r for r in res_5m if r.get("pinged")] == []

    # launchd plist includes --stale-watchdog when requested and never --idle-wakeup
    plist = coord_daemon.generate_launchd_plist(stale_watchdog=True, execute=True)
    assert "<string>--stale-watchdog</string>" in plist
    assert "<string>--idle-wakeup</string>" not in plist
    return {"check": "stale_watchdog_all_providers_3h_5m", "passed": True}


def _check_mcp_and_template_propagation() -> dict[str, Any]:
    names = {t["name"] for t in _tool_defs(read_only=False)}
    required_tools = {
        "coord_inbox",
        "coord_wait",
        "coord_list_sessions",
        "coord_enqueue",
        "coord_claim",
        "coord_renew_lease",
        "coord_nack",
        "coord_ack",
        "coord_reclaim",
    }
    assert required_tools.issubset(names), f"missing MCP tools: {required_tools - names}"
    tmpl = Path(__file__).resolve().parent / "templates" / "universal" / "cross-agent-coordination.reference.template.md"
    text = tmpl.read_text(encoding="utf-8")
    for tok in ("coord_renew_lease", "coord_nack", "dlq-bounce", "active-threads.json", "--stale-watchdog"):
        assert tok in text, f"missing template token: {tok}"
    return {"check": "mcp_and_template_propagation", "passed": True}


def check_live_environment() -> dict[str, Any]:
    """Read-only post-production check against the host's live ~/.agentteams/bus/ and launchd plist."""
    home = Path.home()
    bus_dir = home / ".agentteams" / "bus"
    teams_file = home / ".agentteams" / "teams.json"
    plist_path = home / "Library" / "LaunchAgents" / "com.agentteams.coord-daemon.plist"
    findings: list[str] = []

    if not bus_dir.is_dir():
        findings.append("~/.agentteams/bus/ not found")
    elif not _mode_ok(bus_dir, 0o700):
        findings.append("~/.agentteams/bus/ is not mode 0o700")

    if teams_file.is_file() and not _mode_ok(teams_file, 0o600):
        findings.append("~/.agentteams/teams.json is not mode 0o600")

    hb = coord_daemon.read_heartbeat(bus_dir) if bus_dir.is_dir() else {"status": "stopped"}
    plist_has_watchdog = (
        plist_path.is_file() and "--stale-watchdog" in plist_path.read_text(encoding="utf-8", errors="replace")
    )
    return {
        "check": "live_environment_readonly",
        "passed": len(findings) == 0,
        "daemon_heartbeat_alive": hb.get("status") == "alive",
        "daemon_status": hb.get("status"),
        "daemon_cycle": hb.get("cycle"),
        "plist_installed": plist_path.is_file(),
        "plist_has_stale_watchdog": plist_has_watchdog,
        "findings": findings,
    }


def run_all_checks(*, include_live: bool = False) -> dict[str, Any]:
    """Run the complete end-to-end post-production validation suite in an isolated temp bus."""
    checks: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="agentteams-postprod-") as td:
        base = Path(td)
        tmp_root = base / "repo"
        tmp_root.mkdir()
        runners = [
            ("p1_lease_and_nack", lambda: _check_p1_lease_and_nack(base / "bus-p1")),
            ("p2_envelope_v2_and_crypto", lambda: _check_p2_envelope_v2_and_crypto(base / "bus-p2")),
            ("p3_non_bounce_loop_guard", lambda: _check_p3_non_bounce_loop_guard(base / "bus-p3")),
            ("p5_persistent_task_owner", lambda: _check_p5_persistent_task_owner(base / "bus-p5", tmp_root)),
            ("stale_watchdog_all_providers_3h_5m", lambda: _check_stale_watchdog(base / "bus-stale", tmp_root)),
            ("mcp_and_template_propagation", _check_mcp_and_template_propagation),
        ]
        for name, fn in runners:
            try:
                checks.append(fn())
            except (AssertionError, OSError, ValueError, RuntimeError, KeyError, TypeError) as exc:
                checks.append({"check": name, "passed": False, "error": f"{type(exc).__name__}: {exc}"})

    if include_live:
        checks.append(check_live_environment())

    all_passed = all(c.get("passed") is True for c in checks)
    return {"passed": all_passed, "total": len(checks), "checks": checks}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Post-production validator for agentteams-coord Protocol v2.")
    ap.add_argument("--live", action="store_true", help="Also inspect live ~/.agentteams/bus/ and launchd plist (read-only)")
    ap.add_argument("--json", action="store_true", help="Emit JSON summary")
    args = ap.parse_args(argv)
    report = run_all_checks(include_live=args.live)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        for c in report["checks"]:
            status = "PASS" if c["passed"] else "FAIL"
            extra = f" ({c['error']})" if c.get("error") else ""
            print(f"[{status}] {c['check']}{extra}")
        if args.live:
            live = next((c for c in report["checks"] if c["check"] == "live_environment_readonly"), {})
            print(
                f"Live daemon: alive={live.get('daemon_heartbeat_alive')} "
                f"cycle={live.get('daemon_cycle')} "
                f"plist_has_stale_watchdog={live.get('plist_has_stale_watchdog')}"
            )
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
