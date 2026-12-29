"""_coord_launchd.py — LaunchAgent plist generation/inspection & Rule S-1 daemon log sanitization."""

from __future__ import annotations

import logging
import os
import re
import stat
import sys
from pathlib import Path
from typing import Any

from agentteams._coord_team_discovery import default_teams_file

_LOG = logging.getLogger(__name__)
_CLI_FLAG_RE = re.compile(r"--[a-z][a-z0-9-]*")

_UNHARDENED_LAUNCHD_FLAGS: frozenset[str] = frozenset({
    "--idle-wakeup",
    "--stale-watchdog",
    "--stale-triage",
    "--runner",
})

#: Strict Rule S-1 allowlist of safe fields emitted to ``coord-daemon.err.log``.
ALLOWED_DAEMON_LOG_FIELDS: frozenset[str] = frozenset({
    "ts",
    "cycle",
    "team",
    "action",
    "decision",
    "gate",
    "message_id",
    "http_status",
    "ls_address",
    "rc",
    "reason",
    "error",
    "provider",
    "thread_key",
    "conversation_id",
    "woken",
    "dispatched",
    "spawned",
    "coalesced_msg_ids",
})

_SECRET_REDACT_RE = re.compile(
    r"(?:(?:x-antigravity-csrf-token|csrf[_-]?token|authorization)(?:['\"]?\s*[:=]\s*(?:'[^']*'|\"[^\"]*\"|[^\s,;'\"]+))?"
    r"|bearer\s+[A-Za-z0-9._-]+"
    r"|sk-ant-[A-Za-z0-9_-]{8,}|sk-[A-Za-z0-9]{16,}|gh[pousr]_[A-Za-z0-9_]{16,}|github_pat_[A-Za-z0-9_]{16,}"
    r"|AKIA[0-9A-Z]{16})",
    re.IGNORECASE,
)


def sanitize_daemon_log_item(item: dict[str, Any]) -> dict[str, Any]:
    """Return a Rule S-1 allowlisted copy of a daemon log event (never logs secrets or bodies)."""
    clean: dict[str, Any] = {}
    for key in ALLOWED_DAEMON_LOG_FIELDS:
        if key not in item:
            continue
        val = item[key]
        if key in ("reason", "error") and isinstance(val, str):
            sanitized = _SECRET_REDACT_RE.sub("[REDACTED]", val.strip())
            clean[key] = sanitized[:240]
        elif key == "coalesced_msg_ids" and isinstance(val, (list, tuple)):
            clean[key] = [str(v)[:120] for v in val[:20]]
        elif isinstance(val, (str, int, float, bool)) or val is None:
            clean[key] = val
    return clean


def _dir_fingerprint(path: Path) -> tuple[int, tuple[tuple[str, int], ...]] | None:
    """Cheap symlink-safe directory snapshot ``(dir_mtime_ns, ((name, mtime_ns), ...))`` for triage gating."""
    try:
        st = os.lstat(path)
        if not stat.S_ISDIR(st.st_mode):
            return None
        with os.scandir(path) as it:
            entries = sorted(
                (e.name, e.stat(follow_symlinks=False).st_mtime_ns) for e in it if e.name.endswith(".json")
            )
        return (st.st_mtime_ns, tuple(entries))
    except OSError:
        return None


def _team_triage_snapshot(bus_dir: Path, team: str, root: Path) -> tuple[Any, ...]:
    team_dir = bus_dir / team
    at_dir = root / ".agentteams"
    outbox_fp = None if (root.is_symlink() or at_dir.is_symlink()) else _dir_fingerprint(at_dir / "outbox")
    return (_dir_fingerprint(team_dir / "new"), _dir_fingerprint(team_dir / "cur"), outbox_fp)


def _record_team_triage(
    triage_state: dict[str, dict[str, Any]], bus_dir: Path, team: str, root: Path, *,
    team_results: list[dict[str, Any]], current_ts: float, last_reclaim_ts: float,
    triage_interval_seconds: float, reclaim_interval_seconds: float,
) -> None:
    next_due = current_ts + max(0.0, triage_interval_seconds)
    if last_reclaim_ts > 0.0:
        next_due = min(next_due, last_reclaim_ts + max(0.0, reclaim_interval_seconds))
    for item in team_results:
        action = str(item.get("action") or "")
        if item.get("woken") or item.get("dispatched") or action in ("reclaim", "outbox-drain"):
            next_due = current_ts
            break
        if action == "grace-wait":
            next_due = min(next_due, current_ts + max(0.0, float(item.get("grace_seconds", 0.0)) - float(item.get("age_seconds", 0.0))))
        elif action == "wakeup-cooldown":
            next_due = min(next_due, current_ts + max(0.0, float(item.get("cooldown_remaining", 0.0))))
        elif action == "wakeup-error-backoff":
            next_due = min(next_due, current_ts + max(0.0, float(item.get("retry_in_seconds", 0.0))))
    triage_state[team] = {
        "snapshot": _team_triage_snapshot(bus_dir, team, root),
        "last_ts": current_ts,
        "last_reclaim_ts": last_reclaim_ts,
        "next_due_ts": next_due,
    }


def _should_log_daemon_item(item: dict[str, Any]) -> bool:
    action = str(item.get("action") or "")
    decision = str(item.get("decision") or "")
    return bool(
        decision in ("gate_failed", "mode2b_spawned", "handoff_spawned", "skipped_policy")
        or action.endswith(("-error", "-refused"))
        or action in ("fallback-worker-busy", "fallback-concurrency-cap")
        or item.get("woken")
        or item.get("dispatched")
    )


def _gate_log_backoff_key(team: str, msg_id: str, gate: int) -> str:
    return f"gate_log:{team}:{msg_id}:{gate}"


def _is_gate12_failure(entry: dict[str, Any]) -> bool:
    gate = entry.get("gate")
    if gate not in (1, 2):
        return False
    return bool(
        entry.get("decision") == "gate_failed"
        or entry.get("action") == "receiver-gate-failed"
    )


def _filter_loggable_daemon_items(
    bus_dir: Path,
    items: list[dict[str, Any]],
    *,
    read_state: Any,
    write_state: Any,
    should_log: Any,
    backoff_remaining: Any,
    now: float | None = None,
    gate_backoff_seconds: float = 3600.0,
) -> list[dict[str, Any]]:
    """Return daemon items that should be emitted to stderr, applying hourly backoff to Gate-1/Gate-2 failures."""
    import time

    current_ts = time.time() if now is None else float(now)
    state: dict[str, Any] | None = None
    dirty = False
    emit: list[dict[str, Any]] = []

    def _gate_log_allowed(entry: dict[str, Any], default_team: str) -> bool:
        nonlocal state, dirty
        if not _is_gate12_failure(entry):
            return True
        if state is None:
            state = read_state(bus_dir)
        team_val = str(entry.get("team") or default_team or "")
        mid_val = str(entry.get("message_id") or "")
        gate_val = int(entry["gate"])
        bkey = _gate_log_backoff_key(team_val, mid_val, gate_val)
        if backoff_remaining(state, bkey, now=current_ts) > 0.0:
            return False
        err_map = state.setdefault("error_backoff", {})
        prev = err_map.get(bkey)
        count = int(prev.get("count", 0)) if isinstance(prev, dict) else 0
        err_map[bkey] = {
            "count": count + 1,
            "last_ts": current_ts,
            "next_ts": current_ts + max(0.0, float(gate_backoff_seconds)),
        }
        dirty = True
        return True

    for item in items:
        if not should_log(item):
            continue
        team_val = str(item.get("team") or "")
        if _gate_log_allowed(item, team_val):
            emit.append(item)
        for detail in item.get("failure_details") or ():
            if isinstance(detail, dict) and _gate_log_allowed(detail, team_val):
                emit.append(detail)

    if dirty and state is not None:
        try:
            write_state(bus_dir, state)
        except OSError as exc:
            _LOG.debug("failed to persist gate log backoff state: %s", exc)
    return emit


def select_receiver_fallback(failures: list[dict[str, Any]]) -> dict[str, Any] | None:
    """H2: Return the highest-severity receiver failure, surfacing handoff/mode2b errors over earlier gate_failed."""
    if not failures:
        return None

    def _severity(item: dict[str, Any]) -> int:
        action = str(item.get("action") or "")
        decision = str(item.get("decision") or "")
        if action in ("handoff-error", "mode2b-error"):
            return 3
        if decision == "gate_failed" or action == "receiver-gate-failed":
            return 2
        if action != "grace-wait":
            return 1
        return 0

    best = max(failures, key=_severity)
    others: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, Any, str]] = {(
        str(best.get("action") or ""),
        best.get("gate"),
        str(best.get("message_id") or ""),
    )}
    for item in failures:
        if item is best:
            continue
        fkey = (str(item.get("action") or ""), item.get("gate"), str(item.get("message_id") or ""))
        if fkey in seen_keys:
            continue
        seen_keys.add(fkey)
        others.append(sanitize_daemon_log_item(item))
    if others:
        return {**best, "failure_details": others}
    return best


def probe_daemon_supported_flags(
    python_executable: str,
    *,
    timeout: float = 10.0,
    run_fn: Any = None,
) -> set[str] | None:
    """Probe ``python_executable -I -m agentteams.coord_daemon --help`` from ``/`` so CWD never masks the wheel."""
    import subprocess

    runner = run_fn or subprocess.run
    cwd = "/" if os.name == "posix" else str(Path.home())
    try:
        proc = runner(
            [python_executable, "-I", "-m", "agentteams.coord_daemon", "--help"],
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        _LOG.debug("probe_daemon_supported_flags failed for %s: %s", python_executable, exc)
        return None
    if getattr(proc, "returncode", 1) != 0:
        return None
    return set(_CLI_FLAG_RE.findall(str(getattr(proc, "stdout", "") or "")))


def validate_daemon_program_args(
    program_args: list[str],
    *,
    timeout: float = 10.0,
    run_fn: Any = None,
) -> dict[str, Any]:
    """Verify every ``--flag`` in a LaunchAgent ``ProgramArguments`` list is supported by its target interpreter."""
    if not program_args:
        return {"ok": False, "python": "", "unsupported_flags": [], "reason": "empty ProgramArguments"}
    py = str(program_args[0]).strip()
    try:
        mod_idx = program_args.index("agentteams.coord_daemon")
    except ValueError:
        return {"ok": False, "python": py, "unsupported_flags": [], "reason": "missing agentteams.coord_daemon module"}
    requested = sorted({arg.split("=", 1)[0] for arg in program_args[mod_idx + 1 :] if str(arg).startswith("--")})
    rt_mod = sys.modules.get("agentteams._coord_runtime")
    probe_fn = getattr(rt_mod, "probe_daemon_supported_flags", probe_daemon_supported_flags) if rt_mod is not None else probe_daemon_supported_flags
    supported = probe_fn(py, timeout=timeout, run_fn=run_fn)
    if supported is None:
        return {
            "ok": False,
            "python": py,
            "unsupported_flags": requested,
            "reason": f"target interpreter cannot run agentteams.coord_daemon in isolated mode (-I): {py}",
        }
    unsupported = [flag for flag in requested if flag not in supported]
    if unsupported:
        return {
            "ok": False,
            "python": py,
            "unsupported_flags": unsupported,
            "reason": f"unsupported coord_daemon flag(s) for installed wheel: {', '.join(unsupported)}",
        }
    return {"ok": True, "python": py, "unsupported_flags": [], "reason": ""}


def _check_launchd_hardening(program_args: list[str]) -> list[str]:
    """Return hardening warnings for legacy unsandboxed flags in a launchd plist."""
    from agentteams._coord_worker_sandbox import ALLOWED_RUNNER_PRESETS

    warnings: list[str] = []
    for idx, tok in enumerate(program_args):
        flag = tok.split("=", 1)[0]
        if flag in _UNHARDENED_LAUNCHD_FLAGS:
            warnings.append(
                f"unhardened flag {flag} violates Invariant I-1 (re-generate via `agentteams.coord_daemon --emit-launchd-plist`)"
            )
        elif flag == "--auto-spawn-runner":
            val = tok.split("=", 1)[1] if "=" in tok else (program_args[idx + 1] if idx + 1 < len(program_args) else "")
            if val.strip().lower() not in ALLOWED_RUNNER_PRESETS:
                warnings.append(
                    f"arbitrary --auto-spawn-runner value {val!r} violates Invariant I-2 (must be one of {', '.join(ALLOWED_RUNNER_PRESETS)})"
                )
    return warnings


def inspect_launchd_plist(
    plist_path: Path,
    *,
    timeout: float = 10.0,
    run_fn: Any = None,
) -> dict[str, Any]:
    """Read a macOS LaunchAgent plist with ``O_NOFOLLOW`` and validate its ``ProgramArguments`` against its Python."""
    import plistlib

    if plist_path.is_symlink():
        return {"present": True, "ok": False, "unsupported_flags": [], "hardening_warnings": [], "reason": "refusing symlinked plist"}
    if not plist_path.is_file():
        return {"present": False, "ok": True, "unsupported_flags": [], "hardening_warnings": [], "reason": ""}
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(str(plist_path), flags)
    except OSError as exc:
        return {"present": True, "ok": False, "unsupported_flags": [], "hardening_warnings": [], "reason": f"unreadable plist: {exc}"}
    try:
        raw = os.read(fd, 64 * 1024)
    finally:
        os.close(fd)
    try:
        parsed = plistlib.loads(raw)
    except (ValueError, plistlib.InvalidFileException) as exc:
        return {"present": True, "ok": False, "unsupported_flags": [], "hardening_warnings": [], "reason": f"invalid plist XML: {exc}"}
    prog_args = parsed.get("ProgramArguments") if isinstance(parsed, dict) else None
    if not isinstance(prog_args, list) or not all(isinstance(x, str) for x in prog_args):
        return {"present": True, "ok": False, "unsupported_flags": [], "hardening_warnings": [], "reason": "missing ProgramArguments array"}
    res = validate_daemon_program_args(prog_args, timeout=timeout, run_fn=run_fn)
    hardening_warnings = _check_launchd_hardening(prog_args)
    if hardening_warnings and res.get("ok"):
        res = {
            **res,
            "ok": False,
            "reason": "; ".join(hardening_warnings),
        }
    return {"present": True, "hardening_warnings": hardening_warnings, **res}


def generate_launchd_plist(
    *,
    label: str = "com.agentteams.coord-daemon",
    python_executable: str | None = None,
    teams_file: Path | None = None,
    bus_dir: Path | None = None,
    grace_seconds: float = 30.0,
    poll_interval: float = 5.0,
    idle_wakeup: bool = False,
    fallback_runner: str | None = "claude",
    auto_spawn_runner: list[str] | None = None,
    stale_watchdog: bool = False,
    stale_triage: bool = False,
    receiver_mode: str = "operator-gated-handoff",
    receiver_grace_seconds: float | None = 10.0,
    worker_provider: str | None = "auto",
    encryption_mode: str | None = "optional",
    execute: bool = True,
    validate_interpreter: bool = False,
) -> str:
    """Return a hardened user-level macOS ``launchd`` plist XML for ``agentteams.coord_daemon``.

    Refuses ``idle_wakeup=True`` (Invariant I-1) and arbitrary ``auto_spawn_runner`` commands (Invariant I-2).
    """
    from agentteams._coord_crypto import ENCRYPTION_MODES
    from agentteams._coord_mode2b import WORKER_PROVIDERS
    from agentteams._coord_receiver import RECEIVER_MODES
    from agentteams._coord_worker_sandbox import ALLOWED_RUNNER_PRESETS

    if receiver_mode not in RECEIVER_MODES:
        raise ValueError(f"receiver_mode must be one of {', '.join(RECEIVER_MODES)}, got {receiver_mode!r}")
    if worker_provider is not None and worker_provider not in WORKER_PROVIDERS:
        raise ValueError(f"worker_provider must be one of {', '.join(WORKER_PROVIDERS)}, got {worker_provider!r}")
    if encryption_mode is not None and str(encryption_mode).strip():
        clean_enc = str(encryption_mode).strip().lower()
        if clean_enc not in ENCRYPTION_MODES:
            raise ValueError(f"encryption_mode must be one of {', '.join(ENCRYPTION_MODES)}, got {encryption_mode!r}")
        encryption_mode = clean_enc
    else:
        encryption_mode = None

    if idle_wakeup:
        raise ValueError(
            "Refusing to emit unhardened launchd plist with --idle-wakeup (Invariant I-1); "
            "use hardened --fallback-runner claude or passive Mode 1 hooks"
        )
    if auto_spawn_runner:
        norm = [str(tok).strip().lower() for tok in auto_spawn_runner if str(tok).strip()]
        if len(norm) != 1 or norm[0] not in ALLOWED_RUNNER_PRESETS:
            raise ValueError(
                f"Refusing to emit launchd plist with arbitrary --auto-spawn-runner {auto_spawn_runner!r} "
                f"(must be one of {', '.join(ALLOWED_RUNNER_PRESETS)})"
            )
    py = python_executable or sys.executable
    tf = str((teams_file or default_teams_file()).expanduser())
    bd = str((bus_dir or (Path.home() / ".agentteams" / "bus")).expanduser())
    prog_args = [
        py, "-m", "agentteams.coord_daemon",
        "--team-roots-file", tf, "--bus-dir", bd,
        "--grace-seconds", str(grace_seconds), "--poll-interval", str(poll_interval),
    ]
    if fallback_runner:
        prog_args.extend(["--fallback-runner", str(fallback_runner)])
    if auto_spawn_runner:
        prog_args.append("--auto-spawn-runner")
        prog_args.extend(str(tok) for tok in auto_spawn_runner)
    if stale_watchdog:
        prog_args.append("--stale-watchdog")
    if stale_triage:
        prog_args.append("--stale-triage")
    if receiver_mode and receiver_mode != "off":
        prog_args.extend(["--receiver-mode", str(receiver_mode)])
    if receiver_grace_seconds is not None:
        prog_args.extend(["--receiver-grace-seconds", str(receiver_grace_seconds)])
    if worker_provider:
        prog_args.extend(["--worker-provider", str(worker_provider)])
    if encryption_mode:
        prog_args.extend(["--encryption-mode", str(encryption_mode)])
    if execute:
        prog_args.append("--execute")
    if validate_interpreter:
        check = validate_daemon_program_args(prog_args)
        if not check["ok"]:
            raise ValueError(f"Refusing to emit broken launchd plist: {check['reason']}")
    from xml.sax.saxutils import escape as _xml_escape

    args_xml = "\n".join(f"    <string>{_xml_escape(str(a))}</string>" for a in prog_args)
    safe_label = _xml_escape(str(label))
    safe_bd = _xml_escape(str(bd))
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>{safe_label}</string>
  <key>ProgramArguments</key>
  <array>
{args_xml}
  </array>
  <key>WorkingDirectory</key>
  <string>/tmp</string>
  <key>RunAtLoad</key>
  <true/>
  <key>KeepAlive</key>
  <true/>
  <key>StandardOutPath</key>
  <string>{safe_bd}/coord-daemon.out.log</string>
  <key>StandardErrorPath</key>
  <string>{safe_bd}/coord-daemon.err.log</string>
</dict>
</plist>
"""
