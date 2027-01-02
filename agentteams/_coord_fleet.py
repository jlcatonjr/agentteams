"""_coord_fleet.py — Tier A ``watch_inbox`` (R4) and ``fleet_status`` dashboard (R5)."""

from __future__ import annotations

import argparse
import datetime as _dt
import logging
import time
from pathlib import Path
from typing import Any

from agentteams import _bus_db_transfer, _coord_crypto
from agentteams._coord_team_discovery import (
    default_teams_file,
    discover_team_id,
    load_team_roots_file,
    validate_team_slug,
)
from agentteams._coord_backend import MaildirBackend, bus_db_primary_selected, get_backend, pending_pairs
from agentteams._coord_fallback_runner import FALLBACK_RUNNERS
from agentteams.coord_daemon import read_heartbeat

_LOG = logging.getLogger(__name__)


def watch_inbox(
    bus_dir: Path,
    *,
    team: str,
    once: bool = True,
    timeout_seconds: float = 300.0,
    poll_interval: float = 0.5,
) -> dict[str, Any]:
    """Tier A 0-token Maildir watcher (R4).

    Polls ``<bus_dir>/<team>/new/`` in Python with zero LLM tokens and returns as
    soon as ``new/`` is non-empty (or on timeout).
    """
    clean_team = validate_team_slug(team, "team")
    new_dir = MaildirBackend.bucket_dir(bus_dir, clean_team, "new")
    deadline = None if timeout_seconds <= 0 else (time.monotonic() + float(timeout_seconds))
    sleep_s = max(0.05, float(poll_interval))

    while True:
        if bus_db_primary_selected():
            pending = [p for p, _ in pending_pairs(bus_dir, clean_team)]
        else:
            pending = MaildirBackend.list_envelope_paths(new_dir)
        if pending:
            return {
                "changed": True,
                "team": clean_team,
                "count": len(pending),
                "oldest_id": pending[0].stem,
                "content_authority": "tier-6-inert",
            }
        if deadline is not None and time.monotonic() >= deadline:
            return {"changed": False, "timeout": True, "team": clean_team, "count": 0}
        if once and deadline is not None and deadline <= time.monotonic():
            return {"changed": False, "timeout": True, "team": clean_team, "count": 0}
        remaining = sleep_s if deadline is None else min(sleep_s, max(0.01, deadline - time.monotonic()))
        time.sleep(remaining)


def _format_age(seconds: float | None) -> str:
    if seconds is None:
        return "-"
    s = int(max(0.0, seconds))
    if s < 60:
        return f"{s}s"
    if s < 3600:
        return f"{s // 60}m{s % 60}s"
    return f"{s // 3600}h{(s % 3600) // 60}m"


def fleet_status(
    bus_dir: Path,
    *,
    team_roots_file: Path | None = None,
    plist_path: Path | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """Build single-table fleet dashboard data across ``~/.agentteams/bus/*/`` (R5)."""
    current_ts = time.time() if now is None else now
    tf = (team_roots_file or default_teams_file()).expanduser()
    team_roots: dict[str, Path] = {}
    if tf.is_file():
        try:
            team_roots = load_team_roots_file(tf, require_mode_0600=True)
        except ValueError:
            team_roots = {}

    use_bus_db = bus_db_primary_selected()
    bus_teams: set[str] = set()
    if bus_dir.is_dir() and not bus_dir.is_symlink():
        for entry in sorted(bus_dir.iterdir()):
            if entry.is_dir() and not entry.is_symlink() and not entry.name.startswith("."):
                bus_teams.add(entry.name)
    if use_bus_db:
        from agentteams._bus_db_ops import list_bus_db_teams

        bus_teams |= list_bus_db_teams(bus_dir)

    all_teams = sorted(bus_teams | set(team_roots.keys()))
    rows: list[dict[str, Any]] = []
    for team in all_teams:
        oldest_age: float | None = None
        if use_bus_db:
            backend = get_backend(bus_dir, team)
            new_pairs = pending_pairs(bus_dir, team)
            new_count = len(new_pairs)
            cur_count = len(backend.read_bucket("cur"))
            dlq_count = len(backend.read_bucket("dlq"))
            quar_count = len(MaildirBackend.list_envelope_paths(MaildirBackend.bucket_dir(bus_dir, team, "quarantine")))
            arrivals: list[float] = []
            for p, env in new_pairs:
                try:
                    if p.exists():
                        arrivals.append(p.stat().st_mtime)
                    else:
                        arrivals.append(_dt.datetime.fromisoformat(str(env.get("ts") or "")).timestamp())
                except (OSError, ValueError) as exc:
                    _LOG.debug("fleet_status: skipping unreadable timestamp for %s: %s", p.name, exc)
            if arrivals:
                oldest_age = max(0.0, current_ts - min(arrivals))
        else:
            new_files = MaildirBackend.list_envelope_paths(MaildirBackend.bucket_dir(bus_dir, team, "new"))
            cur_files = MaildirBackend.list_envelope_paths(MaildirBackend.bucket_dir(bus_dir, team, "cur"))
            dlq_files = MaildirBackend.list_envelope_paths(MaildirBackend.bucket_dir(bus_dir, team, "dlq"))
            quar_files = MaildirBackend.list_envelope_paths(MaildirBackend.bucket_dir(bus_dir, team, "quarantine"))
            new_count, cur_count, dlq_count, quar_count = len(new_files), len(cur_files), len(dlq_files), len(quar_files)
            if new_files:
                mtimes = [p.stat().st_mtime for p in new_files if p.exists()]
                if mtimes:
                    oldest_age = max(0.0, current_ts - min(mtimes))

        root = team_roots.get(team)
        if root is None:
            health = "unmapped"
        elif not root.is_dir():
            health = "missing-root"
        else:
            disc = discover_team_id(root)
            if disc.team_id == team:
                health = "ok"
            elif disc.team_id is not None:
                health = f"mismatch({disc.team_id})"
            elif disc.source_path is not None:
                health = "missing-team-id"
            else:
                health = "no-descriptor"

        rows.append({
            "team": team,
            "new_count": new_count,
            "oldest_age_seconds": round(oldest_age, 1) if oldest_age is not None else None,
            "cur_count": cur_count,
            "dlq_count": dlq_count,
            "quarantine_count": quar_count,
            "descriptor_health": health,
        })

    alerts = [
        f"{r['team']}: dlq={r['dlq_count']} quarantine={r['quarantine_count']}"
        for r in rows
        if r["dlq_count"] > 0 or r["quarantine_count"] > 0
    ]
    daemon = read_heartbeat(bus_dir)
    if daemon.get("status") != "running":
        alerts.insert(
            0,
            f"coord-daemon: {daemon.get('status', 'stopped')} (heartbeat age: {_format_age(daemon.get('age_seconds'))})",
        )
    if plist_path is not None:
        from agentteams._coord_runtime import inspect_launchd_plist

        plist_health = inspect_launchd_plist(plist_path)
        daemon = {**daemon, "plist_health": plist_health}
        if plist_health.get("present") and not plist_health.get("ok"):
            alerts.insert(0, f"coord-daemon plist: {plist_health.get('reason', 'invalid')}")
    return {
        "bus_dir": str(bus_dir),
        "teams_file": str(tf),
        "daemon": daemon,
        "alerts": alerts,
        "teams": rows,
    }


def format_fleet_status_table(report: dict[str, Any]) -> str:
    """Render *report* from :func:`fleet_status` as a compact single-table CLI view."""
    daemon = report.get("daemon") or {}
    d_status = daemon.get("status", "stopped")
    d_age = _format_age(daemon.get("age_seconds"))
    header_line = f"coord-daemon: {d_status} (heartbeat age: {d_age}, pid: {daemon.get('pid') or '-'})"

    cols = ("TEAM", "NEW", "OLDEST", "CUR", "DLQ", "QUAR", "DESCRIPTOR")
    rows = report.get("teams") or []
    str_rows = [
        (
            str(r["team"]),
            str(r["new_count"]),
            _format_age(r.get("oldest_age_seconds")),
            str(r["cur_count"]),
            str(r["dlq_count"]),
            str(r.get("quarantine_count", 0)),
            str(r["descriptor_health"]),
        )
        for r in rows
    ]
    widths = [
        max(len(cols[i]), *(len(r[i]) for r in str_rows)) if str_rows else len(cols[i])
        for i in range(len(cols))
    ]
    fmt = "  ".join(f"{{:<{w}}}" for w in widths)
    lines = [header_line]
    alerts = report.get("alerts") or []
    if alerts:
        lines.append(f"ALERTS: {'; '.join(alerts)}")
    lines.extend(["", fmt.format(*cols), fmt.format(*("-" * w for w in widths))])
    if not str_rows:
        lines.append("(no teams registered or present in bus)")
    else:
        for r in str_rows:
            lines.append(fmt.format(*r))
    return "\n".join(lines)


def register_fleet_subparsers(sub: Any, default_bus_dir: Path) -> None:
    """Register ``watch`` and ``fleet-status`` CLI subparsers on *sub*."""
    p_watch = sub.add_parser("watch", help="Tier A 0-token Maildir watcher (exits 0 when new/ is non-empty)")
    p_watch.add_argument("--team", required=True, help="Recipient team_id")
    p_watch.add_argument("--bus-dir", type=Path, default=default_bus_dir, help="Maildir bus directory")
    p_watch.add_argument("--once", action="store_true", help="Exit 0 immediately when new/ is non-empty")
    p_watch.add_argument("--timeout", type=float, default=300.0, help="Max wait seconds (0 = wait indefinitely)")
    p_watch.add_argument("--poll-interval", type=float, default=0.5, help="Poll interval in seconds")

    p_fstat = sub.add_parser("fleet-status", help="Single-table fleet dashboard across ~/.agentteams/bus/*/")
    p_fstat.add_argument("--bus-dir", type=Path, default=default_bus_dir, help="Maildir bus directory")
    p_fstat.add_argument("--team-roots-file", type=Path, default=None, help="Path to 0o600 teams.json")
    p_fstat.add_argument("--json", dest="as_json", action="store_true", help="Emit JSON output")


def dispatch_fleet_command(args: Any) -> int | None:
    """Handle ``watch`` and ``fleet-status`` CLI subcommands; return ``None`` if unhandled."""
    import json

    if args.command == "watch":
        res = watch_inbox(
            args.bus_dir,
            team=args.team,
            once=args.once,
            timeout_seconds=args.timeout,
            poll_interval=args.poll_interval,
        )
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0 if res.get("changed") else 124
    if args.command == "fleet-status":
        default_plist = Path.home() / "Library" / "LaunchAgents" / "com.agentteams.coord-daemon.plist"
        report = fleet_status(
            args.bus_dir,
            team_roots_file=args.team_roots_file,
            plist_path=default_plist if default_plist.is_file() else None,
        )
        print(json.dumps(report, indent=2, ensure_ascii=False) if args.as_json else format_fleet_status_table(report))
        return 0
    return None


def build_coord_parser(default_bus_dir: Path, statuses: tuple[str, ...]) -> argparse.ArgumentParser:
    """Build the ``python -m agentteams.coord`` CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="python -m agentteams.coord",
        description="Structured file-backed cross-agent & cross-repository coordination CLI.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_open = sub.add_parser("open", help="Create a new structured handoff in <dir>/active/")
    p_open.add_argument("--dir", required=True, type=Path, help="Coordination root directory")
    p_open.add_argument("--slug", required=True, help="Short lowercase hyphenated slug")
    p_open.add_argument("--from", dest="sender", required=True, help="Sender team_id")
    p_open.add_argument("--to", dest="recipient", required=True, help="Recipient team_id")
    p_open.add_argument("--title", required=True, help="Request title")
    p_open.add_argument("--branch", default="", help="Target branch or worktree")
    p_open.add_argument("--context", default="", help="Context text")
    p_open.add_argument("--plan", default="", help="Requested changes text")
    p_open.add_argument("--acceptance", default="", help="Acceptance criteria text")
    p_open.add_argument("--date", default=None, help="Override YYYY-MM-DD date")
    p_open.add_argument("--log-csv", type=Path, default=None, help="Optional adjacent-repos-coordination-log.csv")
    p_open.add_argument("--directive-id", default="", help="Optional signed management directive ID")

    p_reply = sub.add_parser("reply", help="Append an event to a handoff and update status")
    p_reply.add_argument("path", type=Path, help="Path to handoff Markdown file")
    p_reply.add_argument("--from", dest="sender", required=True, help="Sender team_id")
    p_reply.add_argument("--summary", required=True, help="Update summary")
    p_reply.add_argument("--status", default=None, choices=statuses, help="New status")
    p_reply.add_argument("--branch", default="", help="Branch name")
    p_reply.add_argument("--commit", default="", help="Commit SHA")
    p_reply.add_argument("--artifact", dest="artifacts", action="append", default=[], help="Referenced artifact path")
    p_reply.add_argument("--auto-archive", action="store_true", help="Archive automatically on terminal status")
    p_reply.add_argument("--log-csv", type=Path, default=None, help="Optional adjacent-repos-coordination-log.csv")

    p_inbox = sub.add_parser("inbox", help="List open handoffs and Maildir messages for a team")
    p_inbox.add_argument("--dir", type=Path, default=None, help="Coordination root directory")
    p_inbox.add_argument("--bus-dir", type=Path, default=None, help="Optional neutral Maildir bus directory")
    p_inbox.add_argument("--team", default=None, help="Filter to recipient team_id")
    p_inbox.add_argument("--agent", default=None, help="Filter to target agent_id (plus team broadcasts)")
    p_inbox.add_argument("--include-terminal", action="store_true", help="Include closed/blocked/resolved items")
    p_inbox.add_argument("--active-only", action="store_true", help="Scan only <dir>/active/ (skip flat legacy files)")

    p_status = sub.add_parser("status", help="Inspect current handoff status and latest event")
    p_status.add_argument("path", type=Path, help="Path to handoff Markdown file")

    p_archive = sub.add_parser("archive", help="Archive a terminal handoff into <dir>/archive/<week>/")
    p_archive.add_argument("path", type=Path, help="Path to handoff Markdown file")
    p_archive.add_argument("--dir", type=Path, default=None, help="Coordination root directory")

    p_wait = sub.add_parser("wait", help="Wait reactively (0 LLM tokens) for a handoff update or new inbox item")
    p_wait.add_argument("--path", type=Path, default=None, help="Specific handoff file to watch")
    p_wait.add_argument("--dir", type=Path, default=None, help="Coordination root directory")
    p_wait.add_argument("--bus-dir", type=Path, default=None, help="Optional Maildir bus directory")
    p_wait.add_argument("--team", default=None, help="Filter inbox watch to team_id")
    p_wait.add_argument("--since-seq", type=int, default=None, help="Wake when event seq exceeds this number")
    p_wait.add_argument("--since-sha256", default=None, help="Wake when file digest differs from this hash")
    p_wait.add_argument("--timeout", type=float, default=120.0, help="Max wait duration in seconds")
    p_wait.add_argument("--poll-interval", type=float, default=0.25, help="Local sleep interval in seconds")
    p_wait.add_argument(
        "--ignore-existing",
        action="store_true",
        help="Ignore messages already in new/ when wait starts; wake only on newly arriving messages",
    )
    p_wait.add_argument(
        "--after-ts",
        default=None,
        help="Ignore bus messages whose ts is <= this ISO-8601 UTC timestamp",
    )
    p_wait.add_argument("--agent", default="", help="Optional agent slug for per-(team, agent, correlation_id) wait lock")
    p_wait.add_argument("--correlation-id", default="", help="Optional correlation_id/handoff_id filter")

    p_enq = sub.add_parser("enqueue", help="Atomically enqueue a message onto a Maildir bus")
    p_enq.add_argument("--bus-dir", type=Path, default=default_bus_dir, help="Bus root directory")
    p_enq.add_argument("--from", dest="sender", required=True, help="Sender team_id")
    p_enq.add_argument("--to", dest="recipient", required=True, help="Recipient team_id")
    p_enq.add_argument("--to-agent", default="", help="Optional target agent_id within recipient team")
    p_enq.add_argument("--from-agent", default="", help="Optional sender agent_id")
    p_enq.add_argument("--subject", required=True, help="Message subject")
    p_enq.add_argument("--body", required=True, help="Message body")
    p_enq.add_argument("--handoff-id", default="", help="Optional linked handoff ID")
    p_enq.add_argument("--status", default="open", choices=statuses)
    p_enq.add_argument("--directive-id", default="", help="Optional signed management directive ID")
    p_enq.add_argument("--idempotency-key", default="", help="Optional deduplication key")

    p_claim = sub.add_parser("claim", help="Atomically claim the next queued message for a team")
    p_claim.add_argument("--bus-dir", type=Path, default=default_bus_dir, help="Bus root directory")
    p_claim.add_argument("--team", required=True, help="Consumer team_id")
    p_claim.add_argument("--agent", default=None, help="Optional consumer agent_id filter")
    p_claim.add_argument("--lease-seconds", type=int, default=300, help="Lease TTL in seconds")

    p_rec = sub.add_parser("reclaim", help="Reclaim expired cur/ leases to new/ or dlq/")
    p_rec.add_argument("--bus-dir", type=Path, default=default_bus_dir, help="Bus root directory")
    p_rec.add_argument("--team", required=True, help="Consumer team_id")
    p_rec.add_argument("--max-attempts", type=int, default=3, help="Dead-letter after this many attempts")

    p_rep = sub.add_parser("repair", help="Reconcile stale .md projections and split archives from WAL")
    p_rep.add_argument("--dir", required=True, type=Path, help="Coordination root directory")
    p_rep.add_argument("--log-csv", type=Path, default=None, help="Optional adjacent-repos-coordination-log.csv")

    p_ack = sub.add_parser("ack", help="Acknowledge a claimed message and optionally emit a durable receipt")
    p_ack.add_argument("--bus-dir", type=Path, default=default_bus_dir, help="Bus root directory")
    p_ack.add_argument("--team", required=True, help="Consumer team_id")
    p_ack.add_argument("--id", dest="msg_id", required=True, help="Message ID")
    p_ack.add_argument("--receipt-dir", type=Path, default=None, help="Coordination dir for durable receipt")
    p_ack.add_argument("--outcome", default="closed", choices=statuses)
    p_ack.add_argument("--notify-sender", action=argparse.BooleanOptionalAction, default=None,
                       help="Reply to the sender (default: on for resolved-pending-merge, closed, blocked)")
    p_ack.add_argument("--reply-body", default="", help="Completion summary for the reply (commit, PR, result)")

    p_va = sub.add_parser("verify-authority", help="Verify whether a handoff carries a signed management directive")
    p_va.add_argument("path", type=Path, help="Path to handoff Markdown or Maildir JSON file")
    p_va.add_argument("--workspace", required=True, type=Path, help="Managed workspace root")
    p_va.add_argument("--team", default=None,
                      help="Team reading the handoff (auto-discovered from --workspace if omitted); the directive must "
                           "name it as managed and come from its manager. Unchecked when no team is found")

    p_hc = sub.add_parser("hook-check", help="Passive turn-boundary inbox check (0 output when empty)")
    p_hc.add_argument("--team", default=None, help="Recipient team_id (auto-discovered from --workspace if omitted)")
    p_hc.add_argument("--dir", type=Path, default=None, help="Coordination root directory")
    p_hc.add_argument("--bus-dir", type=Path, default=default_bus_dir, help="Maildir bus directory")
    p_hc.add_argument("--workspace", type=Path, default=None, help="Optional workspace root for directive verification")
    p_hc.add_argument("--agent", default=None, help="Optional agent role slug filter (or AGENTTEAMS_AGENT_ID)")
    p_hc.add_argument("--provider", default="", help="Optional provider name for active-sessions.json heartbeat")
    p_hc.add_argument("--json", dest="as_json", action="store_true", help="Emit JSON output")
    p_hc.add_argument("--format", dest="output_format", choices=("text", "json", "antigravity"), default="text",
                      help="Output format (text, json, or antigravity protojson injectSteps)")

    register_fleet_subparsers(sub, default_bus_dir)

    p_bd = sub.add_parser("backend-diff", help="Compare Maildir with bus.db (dual mode); exit 1 on a difference")
    p_bd.add_argument("--bus-dir", type=Path, default=default_bus_dir, help="Maildir bus directory")
    p_bd.add_argument("--team", default=None, help="Compare only this team_id")
    p_bd.add_argument("--json", dest="as_json", action="store_true", help="Emit JSON output")
    _bus_db_transfer.register_export_subparser(sub, default_bus_dir)

    p_disp = sub.add_parser("dispatch", help="Opt-in Maildir dispatcher for sleeping repos (fail-closed)")
    p_disp.add_argument("--team", required=True, help="Recipient team_id")
    p_disp.add_argument("--workspace", required=True, type=Path, help="Target workspace root")
    p_disp.add_argument("--bus-dir", type=Path, default=default_bus_dir, help="Maildir bus directory")
    p_disp.add_argument("--runner-cmd", nargs=1, choices=FALLBACK_RUNNERS, default=None,
                        help="Worker preset (a name, not a command); starts one supervised, read-only worker")
    p_disp.add_argument("--execute", action="store_true", help="Claim and execute (default is dry-run)")
    p_disp.add_argument("--allow-unverified", action="store_true", help="Allow dispatch without signed directive (a runner still needs one)")

    p_keygen = sub.add_parser("keygen", help="Provision or inspect PQ-HPKE + ML-DSA-87 team keys")
    p_keygen.add_argument("--team", default=None, help="Single team_id to provision/inspect")
    p_keygen.add_argument("--teams-file", type=Path, default=None,
                          help="0o600 teams.json mapping team_id -> root (default ~/.agentteams/teams.json)")
    p_keygen.add_argument("--keyring-dir", type=Path, default=None,
                          help="Keyring root directory (default AGENTTEAMS_COORD_KEYRING_DIR or ~/.config/agentteams/keys)")
    p_keygen.add_argument("--kem", default="x25519-mlkem768", choices=_coord_crypto.KEM_ALGS,
                          help="PQ-HPKE KEM algorithm (default x25519-mlkem768)")
    p_keygen.add_argument("--overwrite", action="store_true", help="Replace existing keys (default skips existing)")
    p_keygen.add_argument("--status", action="store_true", help="Inspect key status without generating keys")

    for _p in (p_open, p_reply, p_enq, p_claim, p_ack, p_rec, p_va, p_disp):
        _p.add_argument("--encryption-mode", default=None,
                        help="Encryption mode (off|optional|required; default AGENTTEAMS_COORD_ENCRYPTION, or optional when sender ML-DSA-87 key exists)")
    for _p in (p_open, p_reply, p_enq, p_ack, p_rec):
        _p.add_argument("--allow-unsigned-insecure", action="store_true",
                        help="Debug flag: allow unsigned outbound envelopes even when sender ML-DSA-87 key exists")
    return parser


__all__ = [
    "build_coord_parser",
    "dispatch_fleet_command",
    "fleet_status",
    "format_fleet_status_table",
    "register_fleet_subparsers",
    "watch_inbox",
]
