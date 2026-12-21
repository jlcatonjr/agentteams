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
import datetime as _dt
import json
import logging
import os
import re
import stat
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable

from agentteams import (
    _coord_auto_spawn,
    _coord_backend,
    _coord_dispatch,
    _coord_fallback_runner,
    _coord_mode2b,
    _coord_receiver,
    _coord_router,
    _coord_runtime,
    _coord_stale_watchdog,
    _coord_threads,
)
from agentteams._coord_backend import MaildirBackend
from agentteams._coord_team_discovery import default_teams_file, load_team_roots_file

_LOG = logging.getLogger(__name__)

DEFAULT_GRACE_SECONDS = 30.0
DEFAULT_POLL_INTERVAL = 5.0
DEFAULT_MAX_AUTO_TURNS = 3
DEFAULT_WAKEUP_COOLDOWN_SECONDS = 60.0
DEFAULT_WAKEUP_RETRY_SECONDS = 900.0
DEFAULT_MAX_WAKEUP_ATTEMPTS = 3
DEFAULT_ERROR_BACKOFF_BASE_SECONDS = 30.0
DEFAULT_ERROR_BACKOFF_MAX_SECONDS = 900.0
DEFAULT_TRIAGE_INTERVAL_SECONDS = 30.0
DEFAULT_RECLAIM_INTERVAL_SECONDS = 60.0
HEARTBEAT_FILENAME = ".daemon-heartbeat.json"
TURN_STATE_FILENAME = ".daemon-turns.json"
WAKEUP_STATE_FILENAME = "wakeups.json"
ACTIVE_SESSION_FILENAME = "active-session.json"


def _heartbeat_path(bus_dir: Path) -> Path:
    return bus_dir / HEARTBEAT_FILENAME


def _turn_state_path(bus_dir: Path) -> Path:
    return bus_dir / TURN_STATE_FILENAME


def _wakeup_state_path(bus_dir: Path) -> Path:
    return bus_dir / WAKEUP_STATE_FILENAME


_AGENT_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,120}$")


def build_c4_wakeup_prompt(msg_id: str, team: str, *, to_agent: str = "") -> str:
    """Return a strictly C-4-safe static wakeup prompt (never inlines subject/body)."""
    clean_agent = to_agent.strip()
    if clean_agent and ".." not in clean_agent and _AGENT_SLUG_RE.fullmatch(clean_agent):
        return (
            f"Pending unclaimed agentteams-coord message {msg_id} for {team} "
            f"(target agent: {clean_agent}). Inspect via coord_inbox / coord_claim."
        )
    return f"Pending unclaimed agentteams-coord message {msg_id} for {team}. Inspect via coord_inbox / coord_claim."


def read_active_session(bus_dir: Path, team: str) -> dict[str, Any] | None:
    """Read ``<bus_dir>/<team>/active-session.json`` with ``O_NOFOLLOW``."""
    path = bus_dir / team / ACTIVE_SESSION_FILENAME
    if not path.is_file() or path.is_symlink():
        return None
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(str(path), flags)
    except OSError:
        return None
    try:
        raw = os.read(fd, 64 * 1024)
    finally:
        os.close(fd)
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _read_wakeup_state(bus_dir: Path) -> dict[str, Any]:
    path = _wakeup_state_path(bus_dir)
    if not path.is_file() or path.is_symlink():
        return {"msg_ids": {}, "team_last_ts": {}, "error_backoff": {}}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            msg_ids = raw.get("msg_ids")
            team_last_ts = raw.get("team_last_ts")
            err_backoff = raw.get("error_backoff")
            return {
                "msg_ids": msg_ids if isinstance(msg_ids, dict) else {},
                "team_last_ts": team_last_ts if isinstance(team_last_ts, dict) else {},
                "error_backoff": err_backoff if isinstance(err_backoff, dict) else {},
            }
    except (OSError, ValueError) as exc:
        _LOG.debug("unreadable wakeup state %s: %s", path, exc)
    return {"msg_ids": {}, "team_last_ts": {}, "error_backoff": {}}


def _error_backoff_remaining(state: dict[str, Any], msg_id: str, *, now: float) -> float:
    entry = (state.get("error_backoff") or {}).get(msg_id)
    if not isinstance(entry, dict):
        return 0.0
    next_ts = float(entry.get("next_ts") or 0.0)
    return max(0.0, next_ts - now)


def _record_error_backoff(
    bus_dir: Path,
    state: dict[str, Any],
    msg_id: str,
    *,
    now: float,
    base_seconds: float = DEFAULT_ERROR_BACKOFF_BASE_SECONDS,
    max_seconds: float = DEFAULT_ERROR_BACKOFF_MAX_SECONDS,
) -> float:
    err_map = state.setdefault("error_backoff", {})
    prev = err_map.get(msg_id)
    count = int(prev.get("count", 0)) if isinstance(prev, dict) else 0
    delay = min(max_seconds, base_seconds * (2 ** min(count, 5)))
    err_map[msg_id] = {"count": count + 1, "last_ts": now, "next_ts": now + delay}
    _write_json_0600(_wakeup_state_path(bus_dir), state)
    return delay


def _default_http_post(url: str, headers: dict[str, str], payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=10.0) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            parsed = json.loads(body) if body.strip() else {}
            return int(resp.status), parsed if isinstance(parsed, dict) else {}
    except urllib.error.HTTPError as exc:
        return int(exc.code), {"error": str(exc)}
    except (urllib.error.URLError, OSError, ValueError) as exc:
        return 0, {"error": str(exc)}


def _wakeup_entry_meta(raw: Any) -> tuple[float, int]:
    """Normalize a ``wakeups.json['msg_ids'][msg_id]`` entry (legacy float or dict) to ``(last_ts, attempts)``."""
    if isinstance(raw, dict):
        return float(raw.get("last_ts") or 0.0), int(raw.get("attempts") or 1)
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return float(raw), 1
    return 0.0, 0


def _is_wakeup_suppressed(
    raw: Any,
    *,
    now: float,
    retry_seconds: float,
    max_attempts: int,
) -> bool:
    """Return True when *msg_id* should stay suppressed (either within retry window or attempts exhausted)."""
    last_ts, attempts = _wakeup_entry_meta(raw)
    if attempts <= 0:
        return False
    if attempts >= max_attempts:
        return True
    return (now - last_ts) < retry_seconds


def dispatch_idle_session_wakeup(
    bus_dir: Path,
    *,
    team: str,
    msg_id: str,
    to_agent: str = "",
    to_instance: str = "",
    thread_key: str = "",
    sender: str = "",
    from_agent: str = "",
    from_instance: str = "",
    message_type: str = "",
    dry_run: bool = True,
    cooldown_seconds: float = DEFAULT_WAKEUP_COOLDOWN_SECONDS,
    wakeup_retry_seconds: float = DEFAULT_WAKEUP_RETRY_SECONDS,
    max_wakeup_attempts: int = DEFAULT_MAX_WAKEUP_ATTEMPTS,
    ls_address: str | None = None,
    csrf_token: str | None = None,
    http_post: Callable[[str, dict[str, str], dict[str, Any]], tuple[int, dict[str, Any]]] | None = None,
    workspace_root: Path | None = None,
    team_roots: dict[str, Path] | None = None,
    auto_spawn_runner: list[str] | None = None,
    auto_spawn_max_concurrent: int = _coord_auto_spawn.DEFAULT_AUTO_SPAWN_MAX_CONCURRENT,
    auto_spawn_popen: Callable[..., Any] | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """Trigger a C-4-safe idle-session wakeup via Antigravity ``ConversationService``.

    Enforces 1-wakeup-per-``msg_id`` deduplication, per-team cooldown and error backoff in
    ``0o600`` ``wakeups.json``, host-wide runtime endpoint resolution via ``.agy-runtime.json``,
    and persistent task-owner routing via ``active-threads.json`` (P5). Never inlines message
    subject or body.
    """
    current_ts = time.time() if now is None else now
    state = _read_wakeup_state(bus_dir)
    prev_entry = state["msg_ids"].get(msg_id)
    if prev_entry is not None and _is_wakeup_suppressed(
        prev_entry,
        now=current_ts,
        retry_seconds=wakeup_retry_seconds,
        max_attempts=max_wakeup_attempts,
    ):
        _, prev_attempts = _wakeup_entry_meta(prev_entry)
        timeout_notice = None
        if not dry_run and prev_attempts >= max_wakeup_attempts:
            timeout_notice = _coord_threads.maybe_notify_reply_timeout(
                bus_dir, team=team, msg_id=msg_id, sender=sender, thread_key=thread_key.strip(),
                from_agent=from_agent, to_agent=to_agent, from_instance=from_instance,
                message_type=message_type, attempts=prev_attempts,
            )
        return {
            "team": team,
            "action": "wakeup-dedup",
            "message_id": msg_id,
            "woken": False,
            **(timeout_notice or {}),
        }
    backoff_rem = _error_backoff_remaining(state, msg_id, now=current_ts)
    if backoff_rem > 0.0:
        return {
            "team": team,
            "action": "wakeup-error-backoff",
            "message_id": msg_id,
            "woken": False,
            "retry_in_seconds": round(backoff_rem, 2),
        }
    clean_thread = thread_key.strip()
    if clean_thread:
        active_thread = _coord_threads.get_active_thread(
            bus_dir, team=team, thread_key=clean_thread, now=current_ts
        )
        if active_thread is not None:
            return {
                "team": team,
                "action": "routed-to-persistent-agent",
                "message_id": msg_id,
                "thread_key": clean_thread,
                "conversation_id": str(active_thread.get("conversation_id") or ""),
                "woken": False,
            }
    last_ts = float(state["team_last_ts"].get(team, 0.0) or 0.0)
    if last_ts > 0.0 and (current_ts - last_ts) < cooldown_seconds:
        return {
            "team": team,
            "action": "wakeup-cooldown",
            "message_id": msg_id,
            "woken": False,
            "cooldown_remaining": round(cooldown_seconds - (current_ts - last_ts), 2),
        }

    session = read_active_session(bus_dir, team) or {}
    resolved_ls, resolved_csrf, project_id = _coord_runtime.resolve_wakeup_endpoint(
        bus_dir,
        team=team,
        session=session,
        ls_address=ls_address,
        csrf_token=csrf_token,
        now=current_ts,
    )
    clean_to_inst = to_instance.strip()
    if clean_to_inst.startswith("inst-"):
        clean_to_inst = ""
    thread_conv = _coord_threads.get_thread_conversation_id(bus_dir, team=team, thread_key=clean_thread) if clean_thread else ""
    conv_id = clean_to_inst or thread_conv or str(session.get("conversation_id") or "").strip()
    prompt = (
        _coord_threads.build_persistent_wakeup_prompt(msg_id, team, to_agent=to_agent, thread_key=clean_thread)
        if clean_thread
        else build_c4_wakeup_prompt(msg_id, team, to_agent=to_agent)
    )

    if dry_run:
        return {
            "team": team,
            "action": "idle-wakeup-refused-unsandboxed" if not auto_spawn_runner else "idle-wakeup",
            "message_id": msg_id,
            "woken": False,
            "dry_run": True,
            "conversation_id": conv_id,
            "ls_address": resolved_ls,
            "project_id": project_id,
            "prompt": prompt,
            **({} if auto_spawn_runner else {
                "reason": (
                    "refusing unsandboxed Antigravity CreateConversation wakeup (Invariant I-1); "
                    "use passive Mode 1 hooks/coord_wait or Mode 2 OS-sandboxed --fallback-runner / --auto-spawn-runner"
                )
            }),
        }

    def _record_auto_spawn_woken() -> None:
        _, prev_attempts = _wakeup_entry_meta(prev_entry)
        state["msg_ids"][msg_id] = {"last_ts": current_ts, "attempts": prev_attempts + 1}
        state["team_last_ts"][team] = current_ts
        state.get("error_backoff", {}).pop(msg_id, None)
        _write_json_0600(_wakeup_state_path(bus_dir), state)

    def _try_spawn(reason: str, *, http_status: int = 0) -> dict[str, Any] | None:
        return _coord_auto_spawn.try_auto_spawn(
            bus_dir, team=team, sender=sender, team_roots=team_roots, workspace_root=workspace_root,
            msg_id=msg_id, to_agent=to_agent, prompt=prompt, dry_run=dry_run,
            auto_spawn_runner=auto_spawn_runner, auto_spawn_max_concurrent=auto_spawn_max_concurrent,
            auto_spawn_popen=auto_spawn_popen, reason=reason, http_status=http_status,
            now=current_ts, on_woken=_record_auto_spawn_woken,
        )

    if not resolved_ls:
        sp_res = _try_spawn("missing ANTIGRAVITY_LS_ADDRESS")
        if sp_res is not None:
            return sp_res
        _record_error_backoff(bus_dir, state, msg_id, now=current_ts)
        return {
            "team": team,
            "action": "idle-wakeup-error",
            "message_id": msg_id,
            "woken": False,
            "reason": "missing ANTIGRAVITY_LS_ADDRESS",
        }
    if not session and ls_address is None and not project_id:
        sp_res = _try_spawn("no active-session.json registered for team")
        if sp_res is not None:
            return sp_res
        return {
            "team": team,
            "action": "idle-wakeup-no-session",
            "message_id": msg_id,
            "woken": False,
            "reason": "no active-session.json registered for team; refusing unanchored wakeup",
        }

    poster = http_post or _default_http_post
    headers = {
        "Content-Type": "application/json",
        "Connect-Protocol-Version": "1",
    }
    if resolved_csrf:
        headers["x-antigravity-csrf-token"] = resolved_csrf

    # Check if the registered conversation is currently running; if already running, skip duplicate wakeup (Mode 1).
    if conv_id and resolved_ls:
        get_url = f"http://{resolved_ls}/product.v1.ConversationService/GetConversation"
        status, resp = poster(get_url, headers, {"conversationId": conv_id})
        run_state = str(((resp.get("conversation") or resp).get("state") or {}).get("runState") or "")
        if status == 200 and run_state == "RUN_STATE_RUNNING":
            return {
                "team": team,
                "action": "wakeup-session-busy",
                "message_id": msg_id,
                "woken": False,
                "conversation_id": conv_id,
            }

    # Invariant I-1 (R2): NEVER call unsandboxed Antigravity ConversationService/CreateConversation.
    # Delegate to Mode 2 (OS-sandboxed headless message agent) when configured; otherwise fail closed.
    if auto_spawn_runner and workspace_root is not None:
        sp_res = _try_spawn("unsandboxed CreateConversation disabled (Invariant I-1); delegating to Mode 2 runner")
        if sp_res is not None:
            return sp_res

    return {
        "team": team,
        "action": "idle-wakeup-refused-unsandboxed",
        "message_id": msg_id,
        **({"thread_key": clean_thread} if clean_thread else {}),
        "woken": False,
        "conversation_id": conv_id,
        "reason": (
            "refusing unsandboxed Antigravity CreateConversation wakeup (Invariant I-1); "
            "use passive Mode 1 hooks/coord_wait or Mode 2 OS-sandboxed --fallback-runner / --auto-spawn-runner"
        ),
    }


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
    stopped = {"status": "stopped", "pid": None, "age_seconds": None}
    path = _heartbeat_path(bus_dir)
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:   # no symlink, a regular file only, at most 64 KiB: never stalls or follows a swapped-in link
        fd = os.open(str(path), flags)
    except OSError:
        return stopped
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return stopped
        data = os.read(fd, 64 * 1024 + 1)
    except OSError:
        return stopped
    finally:
        os.close(fd)
    if len(data) > 64 * 1024:
        return stopped
    try:
        raw = json.loads(data.decode("utf-8"))
        if not isinstance(raw, dict):
            return stopped
        ts = float(raw.get("ts", 0.0))
        age = max(0.0, time.time() - ts)
        status = "alive" if age <= stale_after_seconds else "stale"
        return {
            "status": status,
            "pid": raw.get("pid"),
            "age_seconds": round(age, 1),
            "cycle": raw.get("cycle"),
        }
    except (OSError, ValueError, TypeError, AttributeError):
        return stopped


drain_workspace_outbox = _coord_runtime.drain_workspace_outbox


def _arrival_ts(path: Path, envelope: dict[str, Any]) -> float:
    """When a message arrived: its file's mtime, or for a ``bus.db`` row (PR-5b: no file at its path) its ``ts``."""
    if not _coord_backend.bus_db_primary_selected() or path.exists():
        return path.stat().st_mtime
    return _dt.datetime.fromisoformat(str(envelope.get("ts") or "")).timestamp()


def _poll_worker(bus_dir: Path, *, team: str, root: Path, candidates: list[tuple[Path, dict[str, Any]]], runner: str,
                 grace_seconds: float, max_concurrent: int, popen_fn: Callable[..., Any] | None, dry_run: bool,
                 now: float, encryption_mode: str = "off") -> dict[str, Any] | None:
    """Start a worker for the first directive message that is due, or say why not; None when none is due.

    Every attempt that starts nothing records a backoff and leaves the message in ``new/``, where a live session can
    take it. A message in backoff is passed over, so one that keeps being refused does not block the next.
    """
    state = _read_wakeup_state(bus_dir)
    for path, envelope in candidates:
        msg_id = str(envelope.get("id") or path.stem)
        if _error_backoff_remaining(state, msg_id, now=now) > 0.0:
            continue
        res: dict[str, Any]
        try:
            if now - _arrival_ts(path, envelope) < grace_seconds:
                continue
            program = _coord_fallback_runner.resolve_fallback_runner(runner)
            if program is None:
                res = {"action": "fallback-error", "reason": "the claude program was not found"}
            else:
                auth_kwargs: dict[str, Any] = {"encryption_mode": encryption_mode} if encryption_mode != "off" else {}
                res = _coord_fallback_runner.spawn_headless_fallback(
                    bus_dir, team=team, workspace_root=root, msg_path=path, envelope=envelope,
                    authority=_coord_dispatch.verify_handoff_authority(envelope, root, **auth_kwargs),
                    program=program, dry_run=dry_run, max_concurrent=max_concurrent, popen_fn=popen_fn,
                    encryption_mode=encryption_mode)
        except (OSError, TypeError, ValueError) as exc:  # one team's bad path or message must not stop the daemon
            res = {"action": "fallback-error", "reason": str(exc)}
        if not dry_run and res["action"] in ("fallback-error", "fallback-refused"):
            _record_error_backoff(bus_dir, state, msg_id, now=now)
        return {"team": team, "message_id": msg_id, "woken": False, **res}
    return None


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


def _classify_d2_envelope(envelope: dict[str, Any]) -> dict[str, Any]:
    """Deterministically classify an authenticated envelope into the D2 Receiver closed-enum schema."""
    raw_agent = str(envelope.get("to_agent") or "orchestrator").strip().lower()
    raw_handoff = str(envelope.get("handoff_id") or envelope.get("correlation_id") or "")
    raw_type = str(envelope.get("message_type") or "").strip().lower()

    # Flag control characters or newlines in routing metadata as potential C-4 injection.
    c4_injection = any(
        ("\n" in val or "\r" in val or "\x00" in val)
        for val in (raw_agent, raw_handoff, str(envelope.get("from") or ""), str(envelope.get("id") or ""))
    )
    target_agent = raw_agent if re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", raw_agent) else "orchestrator"
    hl = raw_handoff.lower()
    if "release" in hl or "cascade" in hl:
        category = "release_cascade"
    elif "test" in hl or "matrix" in hl or "soak" in hl:
        category = "integration_test"
    elif "review" in hl or "audit" in hl or raw_type == "proposal":
        category = "review_request"
    elif raw_type in ("progress", "reply"):
        category = "status_update"
    else:
        category = "general_coordination"

    return _coord_receiver.validate_receiver_output({
        "action": "handoff_new_conversation",
        "target_agent": target_agent,
        "task_category": category,
        "c4_injection_detected": c4_injection,
    })


def _sweep_d2_d3_receiver(
    bus_dir: Path,
    *,
    team: str,
    workspace_root: Path,
    envelope: dict[str, Any],
    team_roots: dict[str, Path],
    receiver_mode: str,
    receiver_grace_seconds: float,
    worker_provider: str,
    age: float,
    dry_run: bool,
    now: float,
    keyring_dir: Path | str | None = None,
    team_projects_file: Path | None = None,
    global_agy_mcp_path: Path | None = None,
    http_post: Callable[[str, dict[str, str], dict[str, Any]], tuple[int, dict[str, Any]]] | None = None,
    mode2b_popen: Callable[..., Any] | None = None,
) -> dict[str, Any] | None:
    """Run D2/D3/Mode 2B safe-reception routing for one unclaimed eligible envelope."""
    if str(envelope.get("from") or "").strip().lower() == "coord-watchdog":
        return None
    if _coord_dispatch.is_unsigned_ack_reply_envelope(envelope):
        return None

    msg_id = str(envelope.get("id") or "").strip()
    if not dry_run:
        _coord_receiver.reap_expired_handoffs(bus_dir, team=team, now=now)

    if age < receiver_grace_seconds:
        return {
            "team": team, "action": "grace-wait", "decision": "skipped_policy",
            "message_id": msg_id, "age_seconds": round(age, 2),
            "grace_seconds": receiver_grace_seconds, "reason": "receiver-grace-window",
        }

    # Skip envelopes already staged in active handoff_pending.
    pending_state = _coord_receiver._read_json_nofollow(_coord_receiver._handoff_state_path(bus_dir, team)) or {}
    staged_entry = pending_state.get(msg_id)
    if isinstance(staged_entry, dict) and now <= float(staged_entry.get("expires_at") or 0.0):
        return {
            "team": team, "action": "skipped_policy", "decision": "skipped_policy",
            "message_id": msg_id, "reason": "already-staged-in-handoff-pending",
        }

    post_fn = http_post or _default_http_post
    corr_id = str(envelope.get("correlation_id") or envelope.get("handoff_id") or "").strip()
    resolved_ls, resolved_csrf, _ = _coord_runtime.resolve_wakeup_endpoint(bus_dir, team=team, now=now)
    project_id = _coord_receiver._lookup_verified_project_id(
        bus_dir, team, workspace_root, team_projects_file=team_projects_file
    )

    # D1: Active coord_wait / active-threads.json listener owns this thread.
    ranked = _coord_router.rank_conversation_candidates(
        bus_dir, team, correlation_id=corr_id, to_agent=str(envelope.get("to_agent") or ""),
        project_id=project_id, ls_address=resolved_ls, csrf_token=resolved_csrf,
        http_post=post_fn, now=now,
    )
    if ranked["score"] == 1:
        return {
            "team": team, "action": "skipped_policy", "decision": "skipped_policy",
            "message_id": msg_id, "reason": ranked["reason"],
            "conversation_id": ranked.get("conversation_id", ""),
        }

    # Gate 1: Unconditional fail-closed cryptographic authentication.
    g1 = _coord_router.verify_gate1_crypto_auth(
        envelope, team_roots=team_roots, workspace_root=workspace_root, keyring_dir=keyring_dir,
    )
    if not g1["authorized"]:
        return {
            "team": team, "action": "receiver-gate-failed", "decision": "gate_failed",
            "gate": 1, "message_id": msg_id, "sender": g1.get("sender", ""),
            "reason": g1["reason"],
        }

    # D2: Closed-enum classification & C-4 injection filter.
    try:
        receiver_out = _classify_d2_envelope(envelope)
    except ValueError as exc:
        return {
            "team": team, "action": "receiver-gate-failed", "decision": "gate_failed",
            "gate": 2, "message_id": msg_id, "reason": f"Gate 2 refused: {exc}",
        }

    # D3C: Resolve dual-option policy (C-3 non-widening + write_policy == "orchestrator-only" guard).
    host_gui_handoff = receiver_mode == "operator-gated-handoff"
    host_mode2b = receiver_mode in ("readonly-only", "operator-gated-handoff")
    host_default = "operator_gated_gui_handoff" if host_gui_handoff else "mode2b_sandboxed_branch_worker"
    policy = _coord_router.resolve_receiver_policy(
        workspace_root,
        host_mode2b=host_mode2b,
        host_gui_handoff=host_gui_handoff,
        host_default=host_default,
    )
    if policy["selected_mode"] == "passive":
        return {
            "team": team, "action": "skipped_policy", "decision": "skipped_policy",
            "message_id": msg_id, "reason": "receiver policy resolved to passive",
            "policy": policy,
        }

    # Option 1 (Mode 2B): OS-sandboxed feature-branch worker.
    if policy["selected_mode"] == "mode2b_sandboxed_branch_worker" and policy["mode2b_sandboxed_branch_worker"]:
        m2b = _coord_mode2b.check_mode2b_eligibility(
            workspace_root, envelope, team_roots=team_roots,
            host_mode2b=host_mode2b, host_gui_handoff=host_gui_handoff,
            keyring_dir=keyring_dir,
        )
        if m2b["eligible"]:
            try:
                prompt = _coord_receiver.build_handoff_static_prompt(
                    msg_id=msg_id, sender=str(envelope.get("from") or ""), team=team,
                    correlation_id=corr_id, to_agent=receiver_out["target_agent"],
                    task_category=receiver_out["task_category"],
                )
            except ValueError as exc:
                return {
                    "team": team, "action": "receiver-gate-failed", "decision": "gate_failed",
                    "gate": 5, "message_id": msg_id, "reason": str(exc), "policy": policy,
                }
            resolved = _coord_mode2b.resolve_mode2b_provider(worker_provider, prompt=prompt)
            if resolved is not None:
                prov_name, inner_argv = resolved
                if dry_run:
                    return {
                        "team": team, "action": "mode2b-dry-run", "decision": "mode2b_spawned",
                        "spawned": False, "dry_run": True, "provider": prov_name,
                        "message_id": msg_id, "policy": policy,
                    }
                safe_id = re.sub(r"[^A-Za-z0-9._-]+", "-", msg_id)[:64] or "msg"
                wt_dir = workspace_root / ".agentteams" / "worktrees" / f"coord-{safe_id}"
                wt_dir.parent.mkdir(parents=True, exist_ok=True)
                if not wt_dir.exists():
                    wt_res = subprocess.run(
                        ["git", "-C", str(workspace_root), "worktree", "add", "-b", f"coord/{safe_id}", str(wt_dir)],
                        capture_output=True, text=True, check=False, timeout=30,
                    )
                    if wt_res.returncode != 0:
                        return {
                            "team": team, "action": "mode2b-error", "decision": "gate_failed",
                            "message_id": msg_id, "reason": f"git worktree add failed: {wt_res.stderr.strip()[:200]}",
                            "policy": policy,
                        }
                tmp_dir = Path(tempfile.mkdtemp(prefix=f"coord-m2b-{safe_id}-"))
                sandbox_argv = _coord_mode2b.build_mode2b_sandbox_argv(
                    inner_argv, workspace_root=workspace_root, worktree_dir=wt_dir,
                    tmp_dir=tmp_dir, bus_dir=bus_dir,
                    keyring_dir=Path(keyring_dir) if keyring_dir is not None else None,
                )
                popen_fn = mode2b_popen or subprocess.Popen
                proc = popen_fn(sandbox_argv, cwd=str(wt_dir), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                return {
                    "team": team, "action": "mode2b-spawned", "decision": "mode2b_spawned",
                    "spawned": True, "pid": getattr(proc, "pid", None), "provider": prov_name,
                    "worktree": str(wt_dir), "message_id": msg_id, "policy": policy,
                }
            if not policy["operator_gated_gui_handoff"]:
                return {
                    "team": team, "action": "skipped_policy", "decision": "skipped_policy",
                    "message_id": msg_id, "reason": f"mode2b provider {worker_provider!r} unavailable",
                    "policy": policy,
                }
        elif not policy["operator_gated_gui_handoff"]:
            return {
                "team": team, "action": "skipped_policy", "decision": "skipped_policy",
                "message_id": msg_id, "reason": m2b.get("reason", "mode2b ineligible"),
                "policy": policy,
            }

    # Option 2 (operator-gated-handoff): 6 deterministic supervisor gates + ConversationService spawn.
    if receiver_mode == "operator-gated-handoff" and policy["operator_gated_gui_handoff"]:
        gate_res = _coord_receiver.evaluate_d3_gates(
            bus_dir, team=team, workspace_root=workspace_root, envelope=envelope,
            receiver_output=receiver_out, team_roots=team_roots, receiver_mode=receiver_mode,
            runtime="antigravity", keyring_dir=keyring_dir,
            team_projects_file=team_projects_file, global_agy_mcp_path=global_agy_mcp_path,
            now=now,
        )
        if not gate_res["allowed"]:
            return {
                "team": team, "action": "receiver-gate-failed", "decision": "gate_failed",
                "gate": gate_res.get("gate", 0), "message_id": msg_id,
                "reason": gate_res.get("reason", ""), "policy": policy,
            }
        if dry_run:
            return {
                "team": team, "action": "operator-gated-handoff-dry-run", "decision": "handoff_spawned",
                "spawned": False, "dry_run": True, "message_id": msg_id,
                "project_id": gate_res["project_id"], "policy": policy,
            }
        ho = _coord_receiver.execute_operator_gated_handoff(
            bus_dir, team=team, workspace_root=workspace_root, envelope=envelope,
            receiver_output=receiver_out, team_roots=team_roots,
            ls_address=resolved_ls, csrf_token=resolved_csrf,
            receiver_mode=receiver_mode, http_post=post_fn,
            keyring_dir=keyring_dir, team_projects_file=team_projects_file,
            global_agy_mcp_path=global_agy_mcp_path, now=now,
        )
        decision = "handoff_spawned" if ho.get("spawned") else "gate_failed"
        return {"team": team, "decision": decision, "message_id": msg_id, "policy": policy, **ho}

    return {
        "team": team, "action": "skipped_policy", "decision": "skipped_policy",
        "message_id": msg_id, "reason": f"receiver_mode={receiver_mode!r} skipped",
        "policy": policy,
    }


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
    idle_wakeup: bool = False,
    wakeup_cooldown_seconds: float = DEFAULT_WAKEUP_COOLDOWN_SECONDS,
    wakeup_http_post: Callable[[str, dict[str, str], dict[str, Any]], tuple[int, dict[str, Any]]] | None = None,
    fallback_runner: str | None = None,
    fallback_max_concurrent: int = _coord_fallback_runner.DEFAULT_FALLBACK_MAX_CONCURRENT,
    fallback_popen: Callable[..., Any] | None = None,
    auto_spawn_runner: list[str] | None = None,
    auto_spawn_max_concurrent: int = _coord_auto_spawn.DEFAULT_AUTO_SPAWN_MAX_CONCURRENT,
    auto_spawn_popen: Callable[..., Any] | None = None,
    stale_watchdog: bool = False,
    stale_triage: bool = False,
    stale_session_seconds: float = _coord_stale_watchdog.DEFAULT_STALE_SESSION_SECONDS,
    stale_sweep_interval_seconds: float = _coord_stale_watchdog.DEFAULT_STALE_SWEEP_INTERVAL_SECONDS,
    triage_state: dict[str, dict[str, Any]] | None = None,
    triage_interval_seconds: float = DEFAULT_TRIAGE_INTERVAL_SECONDS,
    reclaim_interval_seconds: float = DEFAULT_RECLAIM_INTERVAL_SECONDS,
    now: float | None = None,
    encryption_mode: str | None = None,
    receiver_mode: str = "off",
    receiver_grace_seconds: float = 10.0,
    worker_provider: str = "auto",
    keyring_dir: Path | str | None = None,
    team_projects_file: Path | None = None,
    global_agy_mcp_path: Path | None = None,
    mode2b_popen: Callable[..., Any] | None = None,
) -> list[dict[str, Any]]:
    """Run one non-blocking daemon sweep across *team_roots* (with SH-2 reclaim, SH-4 outbox drain, and *encryption_mode*)."""
    from agentteams import _coord_crypto

    eff_enc_mode = _coord_crypto.resolve_encryption_mode(encryption_mode, default="off")
    current_ts = time.time() if now is None else now
    turn_counts = _read_turn_state(bus_dir)
    results: list[dict[str, Any]] = []
    if not dry_run:  # PR-3: in dual mode the reclaim tick also purges old done rows from bus.db
        from agentteams._coord_dual import purge_tick

        purged = purge_tick(bus_dir, now=current_ts)
        if purged:
            results.append({"team": "", "action": "purge-done-bus-db", "purged": purged})
        from agentteams._bus_db_transfer import drain_tick

        results.extend(drain_tick(bus_dir, sorted(team_roots)))  # PR-5b, bus-db only: the first tick is startup

    use_bus_db = _coord_backend.bus_db_primary_selected()
    for team, root in sorted(team_roots.items()):
        gate_triage = triage_state is not None and not use_bus_db
        team_prev = triage_state.get(team) if gate_triage else None
        pre_snap = _team_triage_snapshot(bus_dir, team, root) if gate_triage else None
        if team_prev is not None and pre_snap == team_prev.get("snapshot") and current_ts < float(team_prev.get("next_due_ts", 0.0)):
            continue
        team_start = len(results)
        prev_reclaim_ts = float(team_prev.get("last_reclaim_ts", 0.0)) if team_prev is not None else 0.0
        cur_changed = team_prev is None or (pre_snap is not None and pre_snap[1] != team_prev.get("snapshot", (None, None, None))[1])
        reclaim_due = not gate_triage or cur_changed or (current_ts - prev_reclaim_ts) >= reclaim_interval_seconds
        last_reclaim_ts = prev_reclaim_ts
        try:
            # SH-2: periodic expired lease reclaim + TTL expiry (P2/P3)
            backend = _coord_backend.get_backend(bus_dir, team)
            if not dry_run and reclaim_due and (use_bus_db or any(MaildirBackend.bucket_dir(bus_dir, team, b).is_dir() for b in ("cur", "new"))):
                reclaimed = backend.reclaim(
                    max_attempts=max_auto_turns,
                    encryption=_coord_crypto.encryption_config_for_mode(eff_enc_mode, encrypt_bus=True),
                )
                last_reclaim_ts = current_ts
                if reclaimed.get("reclaimed") or reclaimed.get("dead_lettered"):
                    results.append({"team": team, "action": "reclaim", **reclaimed})

            # SH-4: Rule S-2 workspace-local outbox drain
            if root.is_dir() and not root.is_symlink():
                outbox_res = drain_workspace_outbox(
                    bus_dir, team=team, workspace_root=root, dry_run=dry_run, encryption_mode=eff_enc_mode,
                )
                if outbox_res:
                    results.append({"team": team, "action": "outbox-drain", "items": outbox_res})

            ref_now_dt = _dt.datetime.fromtimestamp(current_ts, tz=_dt.timezone.utc)
            eligible_pairs = backend.eligible_paths(now=ref_now_dt)
            if fallback_runner and not runner_cmd:
                directives = [(p, e) for p, e in eligible_pairs if str(e.get("directive_id") or "").strip()]
                eligible_pairs = [pair for pair in eligible_pairs if pair not in directives]
                worker_res = _poll_worker(
                    bus_dir, team=team, root=root, candidates=directives, runner=fallback_runner,
                    grace_seconds=grace_seconds, max_concurrent=fallback_max_concurrent, popen_fn=fallback_popen,
                    dry_run=dry_run, now=current_ts, encryption_mode=eff_enc_mode)
                if worker_res is not None:
                    results.append(worker_res)
            if require_directive and (quarantine_unsigned or not idle_wakeup):
                # Completion replies stay in new/ for the team's agents: never quarantined or dead-lettered here.
                eligible_pairs = [(p, e) for p, e in eligible_pairs if not _coord_dispatch.is_unsigned_ack_reply_envelope(e)]
            if not eligible_pairs:
                continue
            candidates = [p for p, _ in eligible_pairs]
            env_by_path = {p: e for p, e in eligible_pairs}

            # Prefer the highest-priority directive-bearing envelope so unsigned Tier-6 peer envelopes
            # (left in new/ for Tier-A interactive sessions) never head-of-line block Tier-B directives.
            head = candidates[0]
            envelope = env_by_path[head]
            if require_directive and not quarantine_unsigned and not str(envelope.get("directive_id") or "").strip():
                for cand in candidates[1:]:
                    cand_env = env_by_path[cand]
                    if str(cand_env.get("directive_id") or "").strip():
                        head = cand
                        envelope = cand_env
                        break
            if not use_bus_db and not head.exists():
                continue
            try:
                age = max(0.0, current_ts - _arrival_ts(head, envelope))
            except (OSError, ValueError) as exc:
                _LOG.debug("skipping envelope with unreadable arrival time %s: %s", head.name, exc)
                continue

            # D2/D3/Mode 2B safe-reception routing (wired into the runtime poll loop).
            if receiver_mode != "off" and not idle_wakeup and not runner_cmd:
                rec_res = _sweep_d2_d3_receiver(
                    bus_dir, team=team, workspace_root=root, envelope=envelope,
                    team_roots=team_roots, receiver_mode=receiver_mode,
                    receiver_grace_seconds=receiver_grace_seconds,
                    worker_provider=worker_provider, age=age, dry_run=dry_run, now=current_ts,
                    keyring_dir=keyring_dir, team_projects_file=team_projects_file,
                    global_agy_mcp_path=global_agy_mcp_path,
                    http_post=wakeup_http_post, mode2b_popen=mode2b_popen,
                )
                if rec_res is not None:
                    results.append(rec_res)
                continue

            if age < grace_seconds:
                results.append({"team": team, "action": "grace-wait", "message_id": head.stem, "age_seconds": round(age, 2), "grace_seconds": grace_seconds})
                continue

            if idle_wakeup and require_directive and not quarantine_unsigned and not str(envelope.get("directive_id") or "").strip():
                # Invariant I-1 (R2): passive coord-watchdog reminders never re-trigger daemon wakeups.
                if str(envelope.get("from") or "").strip().lower() == "coord-watchdog":
                    continue
                # Avoid head-of-line blocking: if candidates[0] was already woken, pick the oldest
                # unwoken unsigned candidate that has passed the grace window.
                w_state = _read_wakeup_state(bus_dir)
                woken_ids = w_state["msg_ids"]
                selected_head, selected_env = head, envelope
                selected_id = str(selected_env.get("id") or selected_head.stem)
                if selected_id in woken_ids and _is_wakeup_suppressed(
                    woken_ids[selected_id], now=current_ts, retry_seconds=DEFAULT_WAKEUP_RETRY_SECONDS, max_attempts=DEFAULT_MAX_WAKEUP_ATTEMPTS,
                ):
                    for cand in candidates[1:]:
                        if not use_bus_db and not cand.exists():
                            continue
                        cand_env = env_by_path[cand]
                        if str(cand_env.get("directive_id") or "").strip():
                            continue
                        if str(cand_env.get("from") or "").strip().lower() == "coord-watchdog":
                            continue
                        cand_id = str(cand_env.get("id") or cand.stem)
                        if cand_id in woken_ids and _is_wakeup_suppressed(
                            woken_ids[cand_id], now=current_ts, retry_seconds=DEFAULT_WAKEUP_RETRY_SECONDS, max_attempts=DEFAULT_MAX_WAKEUP_ATTEMPTS,
                        ):
                            continue
                        try:
                            cand_age = max(0.0, current_ts - _arrival_ts(cand, cand_env))
                        except (OSError, ValueError) as exc:
                            _LOG.debug("skipping wakeup candidate with unreadable arrival time %s: %s", cand.name, exc)
                            continue
                        if cand_age < grace_seconds:
                            continue
                        selected_head, selected_env, selected_id = cand, cand_env, cand_id
                        break
                results.append(dispatch_idle_session_wakeup(
                    bus_dir, team=team, msg_id=selected_id, to_agent=str(selected_env.get("to_agent") or ""),
                    to_instance=str(selected_env.get("to_instance") or ""),
                    thread_key=_coord_threads.resolve_thread_key(selected_env),
                    sender=str(selected_env.get("from") or ""), from_agent=str(selected_env.get("from_agent") or ""),
                    from_instance=str(selected_env.get("from_instance") or ""),
                    message_type=str(selected_env.get("message_type") or ""), dry_run=dry_run,
                    cooldown_seconds=wakeup_cooldown_seconds, http_post=wakeup_http_post,
                    workspace_root=root, team_roots=team_roots,
                    auto_spawn_runner=auto_spawn_runner, auto_spawn_max_concurrent=auto_spawn_max_concurrent,
                    auto_spawn_popen=auto_spawn_popen, now=current_ts,
                ))
                continue

            thread_key = f"{team}:{envelope.get('correlation_id') or envelope.get('handoff_id') or envelope.get('id') or head.stem}"
            turns_used = turn_counts.get(thread_key, 0)
            if turns_used >= max_auto_turns:
                bounce = None if dry_run else backend.dead_letter(
                    head,
                    reason=f"max-auto-turns-exceeded ({turns_used})",
                    encryption=_coord_crypto.encryption_config_for_mode(eff_enc_mode, encrypt_bus=True),
                )
                results.append({
                    "team": team, "action": "dlq-max-auto-turns", "message_id": head.stem,
                    "turns_used": turns_used, "max_auto_turns": max_auto_turns,
                    "bounced_to": bounce["bounced_to"] if bounce else None, "dry_run": dry_run,
                })
                continue

            res = _coord_dispatch.dispatch_next(
                bus_dir, team=team, workspace_root=root, runner_cmd=runner_cmd, dry_run=dry_run,
                require_directive=require_directive, quarantine_unsigned=quarantine_unsigned, msg_path=head,
                encryption_mode=eff_enc_mode,
            )
            if res.get("dispatched"):
                turn_counts[thread_key] = turns_used + 1
                _write_json_0600(_turn_state_path(bus_dir), turn_counts)
            results.append({"team": team, "action": "dispatch", **res})
        finally:
            if gate_triage:
                _record_team_triage(
                    triage_state, bus_dir, team, root, team_results=results[team_start:],
                    current_ts=current_ts, last_reclaim_ts=last_reclaim_ts,
                    triage_interval_seconds=triage_interval_seconds,
                    reclaim_interval_seconds=reclaim_interval_seconds,
                )

    if stale_watchdog:
        stale_res = _coord_stale_watchdog.maybe_run_stale_sweep(
            bus_dir,
            team_roots,
            stale_after_seconds=stale_session_seconds,
            sweep_interval_seconds=stale_sweep_interval_seconds,
            dry_run=dry_run,
            triage_mode=stale_triage,
            http_post=wakeup_http_post,
            now=current_ts,
        )
        results.extend(stale_res)

    return results


generate_launchd_plist = _coord_runtime.generate_launchd_plist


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
    ap.add_argument("--quarantine-unsigned", action="store_true",
                    help="Quarantine unsigned Tier-6 peer envelopes without directive_id (default: leave in new/ for Tier-A)")
    ap.add_argument("--runner", nargs="+", default=None, help="Headless runner command (e.g. claude -p)")
    ap.add_argument("--idle-wakeup", action="store_true",
                    help="Wake idle Antigravity sessions via ConversationService when unsigned peer messages exceed --grace-seconds")
    ap.add_argument("--fallback-runner", choices=_coord_fallback_runner.FALLBACK_RUNNERS, default=None,
                    help="With --execute and no --runner: start a restricted, time-limited Claude worker for a message whose "
                         "management directive verifies. Unsigned messages never start one")
    ap.add_argument("--auto-spawn-runner", nargs="+", default=None,
                    help="Least-privilege headless runner ('auto' or explicit command) to auto-spawn a subordinate agent when "
                         "no anchored session exists and bilateral management-subordinate authority verifies")
    ap.add_argument("--auto-spawn-max-concurrent", type=int, default=_coord_auto_spawn.DEFAULT_AUTO_SPAWN_MAX_CONCURRENT,
                    help="Global concurrency cap for auto-spawned subordinate agents (default 2)")
    ap.add_argument("--wakeup-cooldown", type=float, default=DEFAULT_WAKEUP_COOLDOWN_SECONDS,
                    help="Per-team idle-session wakeup cooldown in seconds (default 60s)")
    ap.add_argument("--stale-watchdog", action="store_true",
                    help="Run the 5-minute stale-session watchdog across all providers (pings sessions inactive >= --stale-hours)")
    ap.add_argument("--stale-triage", action="store_true",
                    help="Use 3-stage deterministic stale-work triage (auto-retire zombie threads, write .stale-digest.json, context-anchored wakeup)")
    ap.add_argument("--stale-hours", type=float, default=3.0,
                    help="Inactivity threshold in hours before a session/message is considered stale (default 3.0)")
    ap.add_argument("--stale-check-interval", type=float, default=_coord_stale_watchdog.DEFAULT_STALE_SWEEP_INTERVAL_SECONDS,
                    help="Interval in seconds between stale-session sweeps (default 300s / 5 minutes)")
    ap.add_argument("--emit-launchd-plist", action="store_true", help="Print user-level launchd plist and exit")
    ap.add_argument("--receiver-mode", choices=("off", "readonly-only", "operator-gated-handoff"), default="readonly-only",
                    help="D2/D3 safe-reception mode (default: readonly-only; operator-gated-handoff requires all 6 deterministic gates)")
    ap.add_argument("--receiver-grace-seconds", type=float, default=10.0,
                    help="Grace window in seconds before D2 receiver intake runs when no active listener claims a message (default: 10.0)")
    ap.add_argument("--worker-provider", choices=("auto", "claude", "codex", "goose", "grok", "copilot", "wasm"), default="auto",
                    help="D3B framework-agnostic OS-sandboxed Mode 2B worker provider (default: auto)")
    ap.add_argument("--encryption-mode", default=None, help="Encryption mode (off|optional|required; default AGENTTEAMS_COORD_ENCRYPTION or off)")
    args = ap.parse_args(argv)

    bus_dir = (args.bus_dir or (Path.home() / ".agentteams" / "bus")).expanduser()
    tf = (args.team_roots_file or default_teams_file()).expanduser()

    if args.emit_launchd_plist:
        sys.stdout.write(
            generate_launchd_plist(
                teams_file=tf, bus_dir=bus_dir, grace_seconds=args.grace_seconds, poll_interval=args.poll_interval,
                idle_wakeup=args.idle_wakeup, fallback_runner=args.fallback_runner or "claude",
                auto_spawn_runner=args.auto_spawn_runner,
                stale_watchdog=args.stale_watchdog, stale_triage=args.stale_triage,
                receiver_mode=args.receiver_mode,
                receiver_grace_seconds=args.receiver_grace_seconds,
                worker_provider=args.worker_provider,
                encryption_mode=args.encryption_mode,
                execute=args.execute or True, validate_interpreter=True,
            )
        )
        return 0

    team_roots = load_team_roots_file(tf, require_mode_0600=True) if tf.is_file() else {}
    triage_state: dict[str, dict[str, Any]] = {}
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
            idle_wakeup=args.idle_wakeup,
            wakeup_cooldown_seconds=args.wakeup_cooldown,
            fallback_runner=args.fallback_runner,
            auto_spawn_runner=args.auto_spawn_runner,
            auto_spawn_max_concurrent=args.auto_spawn_max_concurrent,
            stale_watchdog=args.stale_watchdog,
            stale_triage=args.stale_triage,
            stale_session_seconds=max(60.0, args.stale_hours * 3600.0),
            stale_sweep_interval_seconds=max(10.0, args.stale_check_interval),
            triage_state=triage_state,
            encryption_mode=args.encryption_mode,
            receiver_mode=args.receiver_mode,
            receiver_grace_seconds=args.receiver_grace_seconds,
            worker_provider=args.worker_provider,
        )
        if args.once:
            print(json.dumps({"cycle": cycle, "results": res}, indent=2))
            return 0
        for item in res:
            if _should_log_daemon_item(item):
                sys.stderr.write(json.dumps({"cycle": cycle, **item}) + "\n")
                sys.stderr.flush()
        time.sleep(max(0.5, args.poll_interval))


if __name__ == "__main__":
    raise SystemExit(main())
