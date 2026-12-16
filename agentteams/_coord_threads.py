"""_coord_threads.py — Persistent end-to-end task-owner session registry for ``agentteams-coord`` (P5).

Tracks ``(team, thread_key) -> conversation_id / runner_session_id`` in ``0o600``
``<bus_dir>/<team>/active-threads.json`` so ``coord_daemon`` creates ONE persistent
conversation per cross-repo task/thread and routes subsequent messages on that thread
to the existing persistent agent (via ``coord_wait(correlation_id=...)`` heartbeat)
instead of spawning a new session for every message.
"""

from __future__ import annotations

import datetime as _dt
import json
import logging
import os
import re
import time
from pathlib import Path
from typing import Any, Callable

_LOG = logging.getLogger(__name__)
ACTIVE_THREADS_FILENAME = "active-threads.json"
DEFAULT_THREAD_STALE_SECONDS = 300.0
_SAFE_KEY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,160}$")
_AGENT_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,60}$")


def resolve_thread_key(envelope: dict[str, Any]) -> str:
    """Return the canonical thread key for *envelope* (``correlation_id`` > ``handoff_id`` > ``""``)."""
    for field in ("correlation_id", "handoff_id"):
        raw = str(envelope.get(field) or "").strip()
        if raw and ".." not in raw and "/" not in raw and "\\" not in raw and _SAFE_KEY_RE.fullmatch(raw):
            return raw
    return ""


def _threads_path(bus_dir: Path, team: str) -> Path:
    return bus_dir / team / ACTIVE_THREADS_FILENAME


def _read_registry(bus_dir: Path, team: str) -> dict[str, dict[str, Any]]:
    path = _threads_path(bus_dir, team)
    if not path.is_file() or path.is_symlink():
        return {}
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(str(path), flags)
    except OSError:
        return {}
    try:
        raw = os.read(fd, 256 * 1024)
    finally:
        os.close(fd)
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return {}
    threads = data.get("threads") if isinstance(data, dict) else None
    if not isinstance(threads, dict):
        return {}
    return {str(k): dict(v) for k, v in threads.items() if isinstance(v, dict)}


def _write_registry(bus_dir: Path, team: str, threads: dict[str, dict[str, Any]]) -> Path:
    path = _threads_path(bus_dir, team)
    if path.is_symlink():
        raise ValueError(f"refusing symlink: {path}")
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    payload = {"threads": threads}
    tmp.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if os.name == "posix":
        os.chmod(tmp, 0o600)
    os.replace(tmp, path)
    return path


def register_thread_session(
    bus_dir: Path,
    *,
    team: str,
    thread_key: str,
    conversation_id: str = "",
    runner_session_id: str = "",
    to_agent: str = "",
    initial_msg_id: str = "",
    now: float | None = None,
) -> dict[str, Any] | None:
    """Register or refresh the persistent task-owner session for *(team, thread_key)*."""
    clean_key = thread_key.strip()
    if not clean_key or not _SAFE_KEY_RE.fullmatch(clean_key):
        return None
    ts = time.time() if now is None else float(now)
    threads = _read_registry(bus_dir, team)
    entry: dict[str, Any] = {
        "thread_key": clean_key,
        "conversation_id": conversation_id.strip(),
        "runner_session_id": runner_session_id.strip(),
        "to_agent": to_agent.strip(),
        "status": "active",
        "created_at": ts,
        "last_heartbeat": ts,
        "initial_msg_id": initial_msg_id.strip(),
    }
    threads[clean_key] = entry
    _write_registry(bus_dir, team, threads)
    return entry


def touch_thread_heartbeat(
    bus_dir: Path,
    *,
    team: str,
    thread_key: str,
    conversation_id: str = "",
    now: float | None = None,
) -> dict[str, Any] | None:
    """Refresh ``last_heartbeat`` while a persistent agent is actively listening in ``coord_wait``."""
    clean_key = thread_key.strip()
    if not clean_key or not _SAFE_KEY_RE.fullmatch(clean_key):
        return None
    ts = time.time() if now is None else float(now)
    threads = _read_registry(bus_dir, team)
    entry = threads.get(clean_key)
    if entry is None:
        entry = {
            "thread_key": clean_key,
            "conversation_id": conversation_id.strip(),
            "runner_session_id": "",
            "to_agent": "",
            "status": "active",
            "created_at": ts,
            "last_heartbeat": ts,
            "initial_msg_id": "",
        }
    else:
        entry["status"] = "active"
        entry["last_heartbeat"] = ts
        if conversation_id.strip():
            entry["conversation_id"] = conversation_id.strip()
    threads[clean_key] = entry
    _write_registry(bus_dir, team, threads)
    return entry


def get_active_thread(
    bus_dir: Path,
    *,
    team: str,
    thread_key: str,
    stale_after_seconds: float = DEFAULT_THREAD_STALE_SECONDS,
    now: float | None = None,
) -> dict[str, Any] | None:
    """Return the active persistent session record for *(team, thread_key)* if fresh, else None."""
    clean_key = thread_key.strip()
    if not clean_key:
        return None
    threads = _read_registry(bus_dir, team)
    entry = threads.get(clean_key)
    if not entry or entry.get("status") != "active":
        return None
    ts = time.time() if now is None else float(now)
    last_hb = float(entry.get("last_heartbeat") or entry.get("created_at") or 0.0)
    if last_hb <= 0.0 or (ts - last_hb) > stale_after_seconds:
        return None
    return entry


def retire_thread_session(
    bus_dir: Path,
    *,
    team: str,
    thread_key: str,
    outcome: str = "closed",
    now: float | None = None,
) -> bool:
    """Mark a persistent thread session retired on terminal ``coord_ack`` outcome."""
    clean_key = thread_key.strip()
    if not clean_key:
        return False
    threads = _read_registry(bus_dir, team)
    entry = threads.get(clean_key)
    if not entry:
        return False
    entry["status"] = f"retired:{outcome}"
    entry["retired_at"] = time.time() if now is None else float(now)
    threads[clean_key] = entry
    _write_registry(bus_dir, team, threads)
    return True


def build_persistent_wakeup_prompt(
    msg_id: str,
    team: str,
    *,
    to_agent: str = "",
    thread_key: str = "",
) -> str:
    """Return a C-4-safe static wakeup prompt establishing a persistent end-to-end task-owner session.

    Never inlines untrusted message subject or body.
    """
    clean_agent = to_agent.strip()
    agent_clause = (
        f" (target agent: {clean_agent})"
        if clean_agent and ".." not in clean_agent and _AGENT_SLUG_RE.fullmatch(clean_agent)
        else ""
    )
    agent_hint = f" (pass agent='{clean_agent}' / from_agent='{clean_agent}')" if agent_clause else ""
    clean_thread = thread_key.strip()
    if clean_thread and _SAFE_KEY_RE.fullmatch(clean_thread):
        return (
            f"Pending unclaimed agentteams-coord message {msg_id} for {team}{agent_clause} "
            f"(thread: {clean_thread}). Inspect via coord_inbox / coord_claim{agent_hint}. "
            f"Act as the persistent end-to-end handler for thread {clean_thread}: renew leases via "
            f"coord_renew_lease during long work, and between turns stay active via "
            f"coord_wait(team='{team}', correlation_id='{clean_thread}') so follow-up messages "
            f"route to this session until terminal close."
        )
    return (
        f"Pending unclaimed agentteams-coord message {msg_id} for {team}{agent_clause}. "
        f"Inspect via coord_inbox / coord_claim{agent_hint}."
    )


def find_eligible_new_messages(
    new_dir: Path,
    read_envelope: Callable[[Path], dict[str, Any]],
    *,
    correlation_id: str = "",
    now: _dt.datetime | None = None,
    error_types: tuple[type[BaseException], ...] = (OSError, ValueError),
) -> list[Path]:
    """Return eligible ``new/`` envelopes (skipping future ``not_before`` and expired TTL, optionally filtered by ``correlation_id``)."""
    from agentteams import _coord_bus

    if not new_dir.is_dir():
        return []
    ref_now = now if now is not None else _dt.datetime.now(_dt.timezone.utc)
    matching: list[tuple[tuple[int, str, str], Path]] = []
    for p in sorted(new_dir.glob("*.json")):
        if p.is_symlink():
            continue
        try:
            env = read_envelope(p)
        except error_types as exc:
            _LOG.debug("skipping unreadable envelope %s: %s", p, exc)
            continue
        if _coord_bus.is_not_before_future(env, ref_now) or _coord_bus.is_expired(env, ref_now):
            continue
        if correlation_id:
            c_id = str(env.get("correlation_id") or "").strip()
            h_id = str(env.get("handoff_id") or "").strip()
            if correlation_id not in (c_id, h_id):
                continue
        matching.append((_coord_bus.priority_sort_key(p, env), p))
    matching.sort(key=lambda item: item[0])
    return [p for _, p in matching]
