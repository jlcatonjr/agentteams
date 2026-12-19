"""_coord_fleet.py — Tier A ``watch_inbox`` (R4) and ``fleet_status`` dashboard (R5)."""

from __future__ import annotations

import datetime as _dt
import logging
import time
from pathlib import Path
from typing import Any

from agentteams._coord_team_discovery import (
    default_teams_file,
    discover_team_id,
    load_team_roots_file,
    validate_team_slug,
)
from agentteams._coord_backend import MaildirBackend, bus_db_primary_selected, get_backend, pending_pairs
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


__all__ = [
    "dispatch_fleet_command",
    "fleet_status",
    "format_fleet_status_table",
    "register_fleet_subparsers",
    "watch_inbox",
]
