"""coord_daemon.py — Tier B unattended Maildir wakeup daemon (R4).

Polls teams registered in ``~/.agentteams/teams.json`` (or explicit ``--teams``),
respects a configurable grace window (default 15s) so open Tier A sessions claim
first, enforces a ``max_auto_turns = 3`` loop guard with ``dlq/`` backoff, writes
a ``0o600`` heartbeat file for ``agentteams coord-status`` (R5), and dispatches
verified work via :func:`agentteams._coord_dispatch.dispatch_next`.

Also emits a macOS user-level ``launchd`` plist via ``--emit-launchd-plist``.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

from agentteams import _coord_bus, _coord_dispatch
from agentteams._coord_team_discovery import default_teams_file, load_team_roots_file

DEFAULT_GRACE_SECONDS = 15.0
DEFAULT_POLL_INTERVAL = 5.0
DEFAULT_MAX_AUTO_TURNS = 3
HEARTBEAT_FILENAME = ".daemon-heartbeat.json"
TURN_STATE_FILENAME = ".daemon-turns.json"


def _heartbeat_path(bus_dir: Path) -> Path:
    return bus_dir / HEARTBEAT_FILENAME


def _turn_state_path(bus_dir: Path) -> Path:
    return bus_dir / TURN_STATE_FILENAME


def _write_json_0600(path: Path, data: dict[str, Any]) -> None:
    if path.is_symlink():
        raise ValueError(f"refusing symlink: {path}")
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if os.name == "posix":
        os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def _read_turn_state(bus_dir: Path) -> dict[str, int]:
    path = _turn_state_path(bus_dir)
    if not path.is_file() or path.is_symlink():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return {str(k): int(v) for k, v in raw.items() if isinstance(v, int)}
    except (OSError, ValueError):
        return {}
    return {}


def write_heartbeat(bus_dir: Path, *, teams: list[str], cycle: int) -> Path:
    """Write ``0o600`` daemon heartbeat for ``coord-status`` (R5)."""
    hb = {
        "pid": os.getpid(),
        "ts": time.time(),
        "teams": sorted(teams),
        "cycle": cycle,
    }
    path = _heartbeat_path(bus_dir)
    _write_json_0600(path, hb)
    return path


def read_heartbeat(bus_dir: Path, *, stale_after_seconds: float = 60.0) -> dict[str, Any]:
    """Read daemon heartbeat and report ``status`` (``alive``, ``stale``, or ``stopped``)."""
    path = _heartbeat_path(bus_dir)
    if not path.is_file() or path.is_symlink():
        return {"status": "stopped", "pid": None, "age_seconds": None}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        ts = float(raw.get("ts", 0.0))
        age = max(0.0, time.time() - ts)
        status = "alive" if age <= stale_after_seconds else "stale"
        return {
            "status": status,
            "pid": raw.get("pid"),
            "age_seconds": round(age, 1),
            "cycle": raw.get("cycle"),
        }
    except (OSError, ValueError, TypeError):
        return {"status": "stopped", "pid": None, "age_seconds": None}


def drain_workspace_outbox(
    bus_dir: Path,
    *,
    team: str,
    workspace_root: Path,
    dry_run: bool = False,
) -> list[dict[str, Any]]:
    """Rule S-2 safe workspace-local ``<repo>/.agentteams/outbox/`` drain (SH-4).

    Reads regular non-symlink ``*.json`` files with ``O_NOFOLLOW``, pins ``sender``
    to *team* (from ``teams.json``, ignoring any caller-supplied ``from``), enqueues
    to *bus_dir*, and moves drained files to ``outbox/sent/``.
    """
    at_dir = workspace_root / ".agentteams"
    outbox_dir = at_dir / "outbox"
    if at_dir.is_symlink() or outbox_dir.is_symlink() or not outbox_dir.is_dir():
        return []

    sent_dir = outbox_dir / "sent"
    drained: list[dict[str, Any]] = []
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    for item in sorted(outbox_dir.glob("*.json")):
        if item.is_symlink() or not item.is_file():
            continue
        try:
            fd = os.open(str(item), flags)
        except OSError:
            fd = -1
        if fd < 0:
            continue
        try:
            raw = os.read(fd, 256 * 1024)
        finally:
            os.close(fd)
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            payload = None
        if not isinstance(payload, dict):
            continue
        recipient = str(payload.get("to") or payload.get("recipient") or "").strip()
        subject = str(payload.get("subject") or "").strip()
        body = str(payload.get("body") or "").strip()
        if not recipient or not subject or not body:
            continue
        if dry_run:
            drained.append({"file": item.name, "sender": team, "to": recipient, "dry_run": True})
            continue
        enq_path = _coord_bus.enqueue_message(
            bus_dir,
            recipient=recipient,
            sender=team,
            subject=subject,
            body=body,
            handoff_id=str(payload.get("handoff_id") or ""),
            status=str(payload.get("status") or "open"),
            directive_id=str(payload.get("directive_id") or ""),
            idempotency_key=str(payload.get("idempotency_key") or ""),
        )
        sent_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.replace(str(item), str(sent_dir / item.name))
        drained.append({"file": item.name, "sender": team, "to": recipient, "enqueued": str(enq_path)})
    return drained


def poll_once(
    bus_dir: Path,
    team_roots: dict[str, Path],
    *,
    grace_seconds: float = DEFAULT_GRACE_SECONDS,
    max_auto_turns: int = DEFAULT_MAX_AUTO_TURNS,
    runner_cmd: list[str] | None = None,
    dry_run: bool = True,
    require_directive: bool = True,
    quarantine_unsigned: bool = False,
    now: float | None = None,
) -> list[dict[str, Any]]:
    """Run one non-blocking daemon sweep across *team_roots* (with SH-2 reclaim & SH-4 outbox drain)."""
    current_ts = time.time() if now is None else now
    turn_counts = _read_turn_state(bus_dir)
    results: list[dict[str, Any]] = []

    for team, root in sorted(team_roots.items()):
        # SH-2: periodic expired lease reclaim
        if not dry_run and (bus_dir / team / "cur").is_dir():
            reclaimed = _coord_bus.reclaim_expired(bus_dir, team=team, max_attempts=max_auto_turns)
            if reclaimed.get("requeued") or reclaimed.get("dead_lettered"):
                results.append({"team": team, "action": "reclaim", **reclaimed})

        # SH-4: Rule S-2 workspace-local outbox drain
        if root.is_dir() and not root.is_symlink():
            outbox_res = drain_workspace_outbox(bus_dir, team=team, workspace_root=root, dry_run=dry_run)
            if outbox_res:
                results.append({"team": team, "action": "outbox-drain", "items": outbox_res})

        new_dir = bus_dir / team / "new"
        if not new_dir.is_dir() or new_dir.is_symlink():
            continue
        candidates = sorted(p for p in new_dir.glob("*.json") if not p.is_symlink())
        if not candidates:
            continue

        # Prefer the oldest directive-bearing envelope so unsigned Tier-6 peer envelopes
        # (left in new/ for Tier-A interactive sessions) never head-of-line block Tier-B directives.
        head = candidates[0]
        envelope = _coord_bus._read_bus_json(head) if head.exists() else {}
        if require_directive and not quarantine_unsigned and not str(envelope.get("directive_id") or "").strip():
            for cand in candidates[1:]:
                if not cand.exists():
                    continue
                cand_env = _coord_bus._read_bus_json(cand)
                if str(cand_env.get("directive_id") or "").strip():
                    head = cand
                    envelope = cand_env
                    break
        if not head.exists():
            continue
        age = max(0.0, current_ts - head.stat().st_mtime)
        if age < grace_seconds:
            results.append({
                "team": team,
                "action": "grace-wait",
                "message_id": head.stem,
                "age_seconds": round(age, 2),
                "grace_seconds": grace_seconds,
            })
            continue

        thread_key = f"{team}:{envelope.get('handoff_id') or envelope.get('id') or head.stem}"
        turns_used = turn_counts.get(thread_key, 0)
        if turns_used >= max_auto_turns:
            if not dry_run:
                dlq_dir = bus_dir / team / "dlq"
                dlq_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
                os.replace(str(head), str(dlq_dir / head.name))
            results.append({
                "team": team,
                "action": "dlq-max-auto-turns",
                "message_id": head.stem,
                "turns_used": turns_used,
                "max_auto_turns": max_auto_turns,
                "dry_run": dry_run,
            })
            continue

        res = _coord_dispatch.dispatch_next(
            bus_dir,
            team=team,
            workspace_root=root,
            runner_cmd=runner_cmd,
            dry_run=dry_run,
            require_directive=require_directive,
            quarantine_unsigned=quarantine_unsigned,
            msg_path=head,
        )
        if res.get("dispatched"):
            turn_counts[thread_key] = turns_used + 1
            _write_json_0600(_turn_state_path(bus_dir), turn_counts)
        results.append({"team": team, "action": "dispatch", **res})

    return results


def generate_launchd_plist(
    *,
    label: str = "com.agentteams.coord-daemon",
    python_executable: str | None = None,
    teams_file: Path | None = None,
    bus_dir: Path | None = None,
    grace_seconds: float = DEFAULT_GRACE_SECONDS,
    poll_interval: float = DEFAULT_POLL_INTERVAL,
) -> str:
    """Return a user-level macOS ``launchd`` plist XML for ``agentteams.coord_daemon``."""
    py = python_executable or sys.executable
    tf = str((teams_file or default_teams_file()).expanduser())
    bd = str((bus_dir or (Path.home() / ".agentteams" / "bus")).expanduser())
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>{label}</string>
  <key>ProgramArguments</key>
  <array>
    <string>{py}</string>
    <string>-m</string>
    <string>agentteams.coord_daemon</string>
    <string>--team-roots-file</string>
    <string>{tf}</string>
    <string>--bus-dir</string>
    <string>{bd}</string>
    <string>--grace-seconds</string>
    <string>{grace_seconds}</string>
    <string>--poll-interval</string>
    <string>{poll_interval}</string>
  </array>
  <key>RunAtLoad</key>
  <true/>
  <key>KeepAlive</key>
  <true/>
  <key>StandardOutPath</key>
  <string>{bd}/coord-daemon.out.log</string>
  <key>StandardErrorPath</key>
  <string>{bd}/coord-daemon.err.log</string>
</dict>
</plist>
"""


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="python3 -m agentteams.coord_daemon",
        description="Tier B unattended Maildir wakeup daemon (R4).",
    )
    ap.add_argument("--bus-dir", type=Path, default=None, help="Maildir bus dir (default ~/.agentteams/bus)")
    ap.add_argument("--team-roots-file", type=Path, default=None, help="0o600 teams.json path")
    ap.add_argument("--grace-seconds", type=float, default=DEFAULT_GRACE_SECONDS)
    ap.add_argument("--poll-interval", type=float, default=DEFAULT_POLL_INTERVAL)
    ap.add_argument("--max-auto-turns", type=int, default=DEFAULT_MAX_AUTO_TURNS)
    ap.add_argument("--once", action="store_true", help="Run a single sweep and exit")
    ap.add_argument("--execute", action="store_true", help="Execute runner instead of dry-run")
    ap.add_argument(
        "--quarantine-unsigned",
        action="store_true",
        help="Quarantine unsigned Tier-6 peer envelopes without directive_id (default: leave in new/ for Tier-A)",
    )
    ap.add_argument("--runner", nargs="+", default=None, help="Headless runner command (e.g. claude -p)")
    ap.add_argument("--emit-launchd-plist", action="store_true", help="Print user-level launchd plist and exit")
    args = ap.parse_args(argv)

    bus_dir = (args.bus_dir or (Path.home() / ".agentteams" / "bus")).expanduser()
    tf = (args.team_roots_file or default_teams_file()).expanduser()

    if args.emit_launchd_plist:
        sys.stdout.write(
            generate_launchd_plist(
                teams_file=tf,
                bus_dir=bus_dir,
                grace_seconds=args.grace_seconds,
                poll_interval=args.poll_interval,
            )
        )
        return 0

    team_roots = load_team_roots_file(tf, require_mode_0600=True) if tf.is_file() else {}
    cycle = 0
    while True:
        cycle += 1
        write_heartbeat(bus_dir, teams=list(team_roots.keys()), cycle=cycle)
        res = poll_once(
            bus_dir,
            team_roots,
            grace_seconds=args.grace_seconds,
            max_auto_turns=args.max_auto_turns,
            runner_cmd=args.runner,
            dry_run=not args.execute,
            quarantine_unsigned=args.quarantine_unsigned,
        )
        if args.once:
            print(json.dumps({"cycle": cycle, "results": res}, indent=2))
            return 0
        time.sleep(max(0.5, args.poll_interval))


if __name__ == "__main__":
    raise SystemExit(main())
