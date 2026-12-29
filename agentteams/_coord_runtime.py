"""Host-wide Antigravity runtime endpoint and team project anchoring for ``agentteams-coord``.

Provides atomic ``0o600`` ``O_NOFOLLOW`` persistence and resolution for:
- ``<bus_dir>/.agy-runtime.json``: host-wide Antigravity Language Server address and CSRF token.
- ``<bus_dir>/team-projects.json``: durable mapping from canonical team slug to ``project_id``.
"""

from __future__ import annotations

import contextlib
import http.client
import json
import logging
import os
import re
import socket
import sys
import time
from pathlib import Path
from typing import Any, Callable, Iterator

try:
    import fcntl as _fcntl
except ImportError:  # Windows
    _fcntl = None  # type: ignore[assignment]

from agentteams._coord_team_discovery import default_teams_file

_LOG = logging.getLogger(__name__)

AGY_RUNTIME_FILENAME = ".agy-runtime.json"
ACTIVE_SESSION_FILENAME = "active-session.json"
TEAM_PROJECTS_FILENAME = "team-projects.json"
DEFAULT_RUNTIME_MAX_AGE_SECONDS = 86400.0
DEFAULT_RUNTIME_REFRESH_INTERVAL_SECONDS = 300.0
_LOOPBACK_HOSTS: frozenset[str] = frozenset({"127.0.0.1", "::1", "localhost"})
_MAX_JSON_BYTES = 64 * 1024
_MAX_RUNTIME_TOKENS = 32

__all__ = [
    "AGY_RUNTIME_FILENAME",
    "ACTIVE_SESSION_FILENAME",
    "TEAM_PROJECTS_FILENAME",
    "DEFAULT_RUNTIME_MAX_AGE_SECONDS",
    "DEFAULT_RUNTIME_REFRESH_INTERVAL_SECONDS",
    "is_loopback_ls_address",
    "validate_loopback_ls_address",
    "probe_antigravity_ls_health",
    "publish_agy_runtime",
    "maybe_refresh_agy_runtime",
    "read_agy_runtime",
    "record_active_session",
    "record_team_project",
    "read_team_project",
    "upsert_verified_team_project",
    "list_wakeup_endpoint_candidates",
    "resolve_wakeup_endpoint",
    "drain_workspace_outbox",
]


def _read_json_nofollow(bus_dir: Path, target: Path) -> dict[str, Any] | None:
    """Safely read a bounded (<= 64 KiB) JSON object without following symlinks."""
    if bus_dir.is_symlink() or target.is_symlink() or not target.is_file():
        return None
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(str(target), flags)
        try:
            raw = os.read(fd, _MAX_JSON_BYTES + 1)
        finally:
            os.close(fd)
    except OSError:
        return None
    if len(raw) > _MAX_JSON_BYTES:
        return None
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _assert_no_symlinks(bus_dir: Path, target: Path) -> None:
    if bus_dir.is_symlink():
        raise ValueError(f"refusing symlink: {bus_dir}")
    if target.is_symlink():
        raise ValueError(f"refusing symlink: {target}")


def _write_json_atomic_0600(bus_dir: Path, target: Path, payload: dict[str, Any]) -> Path:
    """Atomically write *payload* as ``0o600`` JSON, rejecting symlinks on *bus_dir* and *target*."""
    _assert_no_symlinks(bus_dir, target)
    bus_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    if target.is_symlink():
        raise ValueError(f"refusing symlink: {target}")

    tmp = target.with_name(f".{target.name}.tmp.{os.getpid()}.{time.time_ns()}")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    encoded = (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8")
    fd = os.open(str(tmp), flags, 0o600)
    try:
        try:
            view = memoryview(encoded)
            written = 0
            while written < len(encoded):
                written += os.write(fd, view[written:])
        finally:
            os.close(fd)
        if os.name == "posix":
            os.chmod(tmp, 0o600)
        os.replace(str(tmp), str(target))
    except OSError:
        try:
            os.unlink(str(tmp))
        except OSError as exc:
            _LOG.debug("cleanup temp runtime file failed for %s: %s", tmp.name, exc)
        raise
    return target


@contextlib.contextmanager
def _file_lock(target: Path) -> Iterator[None]:
    """Acquire a non-symlink advisory lock next to *target* for atomic read-modify-write."""
    lock_path = target.with_name(f".{target.name}.lock")
    if lock_path.is_symlink() or _fcntl is None:
        yield
        return
    lock_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        _fcntl.flock(fd, _fcntl.LOCK_EX)
        try:
            yield
        finally:
            _fcntl.flock(fd, _fcntl.LOCK_UN)
    finally:
        os.close(fd)


def _process_started_at(pid: int | None = None) -> float | None:
    """Return best-effort process start epoch or None (portable across macOS/Linux)."""
    if pid is None or pid <= 0:
        return None
    proc_stat = Path(f"/proc/{pid}/stat")
    if proc_stat.is_file():
        try:
            return float(proc_stat.stat().st_ctime)
        except OSError:
            return None
    return None


def _extract_runtime_tokens(data: dict[str, Any] | None) -> dict[str, str]:
    """Return validated loopback ``{ls_address: csrf_token}`` map from a ``.agy-runtime.json`` object."""
    tokens: dict[str, str] = {}
    if not isinstance(data, dict):
        return tokens
    raw_tokens = data.get("tokens")
    if isinstance(raw_tokens, dict):
        for k, v in raw_tokens.items():
            if isinstance(k, str) and isinstance(v, str):
                addr = k.strip()
                tok = v.strip()
                if addr and tok and is_loopback_ls_address(addr):
                    tokens[addr] = tok
    primary_addr = str(data.get("ls_address") or "").strip()
    primary_tok = str(data.get("csrf_token") or "").strip()
    if primary_addr and primary_tok and is_loopback_ls_address(primary_addr) and primary_addr not in tokens:
        tokens[primary_addr] = primary_tok
    return tokens


def _should_keep_existing_endpoint(
    prev: dict[str, Any] | None,
    *,
    new_addr: str,
    new_csrf: str = "",
    new_pid: int | None = None,
    new_started_at: float | None = None,
    probe_fn: Callable[[str], bool] | None = None,
) -> bool:
    """Return True when *prev* holds a reachable/newer Antigravity endpoint that *new_addr* must not overwrite."""
    if not isinstance(prev, dict):
        return False
    prev_addr = str(prev.get("ls_address") or "").strip()
    if not prev_addr or not is_loopback_ls_address(prev_addr):
        return False
    if prev_addr == new_addr:
        return False
    prev_tokens = _extract_runtime_tokens(prev)
    prev_csrf = prev_tokens.get(prev_addr, str(prev.get("csrf_token") or "").strip())
    if probe_fn is not None:
        prev_alive = bool(probe_fn(prev_addr))
    else:
        prev_alive = probe_antigravity_ls_health(prev_addr, csrf_token=prev_csrf)
    if not prev_alive:
        return False
    if probe_fn is not None:
        new_alive = bool(probe_fn(new_addr))
    else:
        new_alive = probe_antigravity_ls_health(new_addr, csrf_token=new_csrf)
    if not new_alive:
        return True
    prev_started = prev.get("process_started_at")
    if (
        isinstance(prev_started, (int, float))
        and not isinstance(prev_started, bool)
        and new_started_at is not None
        and float(new_started_at) < float(prev_started)
    ):
        return True
    return False


def publish_agy_runtime(
    bus_dir: Path,
    *,
    ls_address: str | None = None,
    csrf_token: str | None = None,
    source: str = "",
    now: float | None = None,
    pid: int | None = None,
    process_started_at: float | None = None,
    probe_fn: Callable[[str], bool] | None = None,
) -> Path | None:
    """Publish host-wide Antigravity LS runtime endpoint to ``<bus_dir>/.agy-runtime.json``.

    Validates loopback-only ``ls_address`` (CWE-918), pairs per-port ``{ls_address: csrf_token}``
    exclusively in ``0o600`` ``O_NOFOLLOW`` ``.agy-runtime.json``, never overwrites a reachable
    primary Antigravity endpoint with an unreachable one, and preserves a previously stored
    ``csrf_token`` only when the existing ``ls_address`` matches.
    """
    ls_addr = (
        ls_address if ls_address is not None else os.environ.get("ANTIGRAVITY_LS_ADDRESS", "")
    ).strip()
    csrf = (
        csrf_token if csrf_token is not None else os.environ.get("ANTIGRAVITY_CSRF_TOKEN", "")
    ).strip()
    if not ls_addr:
        return None
    ls_addr = validate_loopback_ls_address(ls_addr)

    target = bus_dir / AGY_RUNTIME_FILENAME
    _assert_no_symlinks(bus_dir, target)
    bus_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    eff_pid = pid if pid is not None else os.getppid()
    eff_started = process_started_at if process_started_at is not None else _process_started_at(eff_pid)

    with _file_lock(target):
        prev = _read_json_nofollow(bus_dir, target)
        tokens = _extract_runtime_tokens(prev)
        if _should_keep_existing_endpoint(
            prev,
            new_addr=ls_addr,
            new_csrf=csrf,
            new_pid=eff_pid,
            new_started_at=eff_started,
            probe_fn=probe_fn,
        ):
            if csrf and isinstance(prev, dict) and tokens.get(ls_addr) != csrf:
                tokens[ls_addr] = csrf
                if len(tokens) > _MAX_RUNTIME_TOKENS:
                    keep_keys = list(tokens.keys())[-_MAX_RUNTIME_TOKENS:]
                    prev_primary = str(prev.get("ls_address") or "").strip()
                    if prev_primary and prev_primary in tokens and prev_primary not in keep_keys:
                        keep_keys[0] = prev_primary
                    tokens = {k: tokens[k] for k in keep_keys}
                updated_prev = dict(prev)
                updated_prev["tokens"] = tokens
                _write_json_atomic_0600(bus_dir, target, updated_prev)
            _LOG.debug("publish_agy_runtime: keeping reachable %s over %s", prev.get("ls_address"), ls_addr)  # type: ignore[union-attr]
            return None

        if not csrf and ls_addr in tokens:
            csrf = tokens[ls_addr]
        elif not csrf and isinstance(prev, dict) and str(prev.get("ls_address") or "").strip() == ls_addr:
            csrf = str(prev.get("csrf_token") or "").strip()
        if csrf:
            tokens[ls_addr] = csrf
        if len(tokens) > _MAX_RUNTIME_TOKENS:
            keep_keys = list(tokens.keys())[-_MAX_RUNTIME_TOKENS:]
            if ls_addr in tokens and ls_addr not in keep_keys:
                keep_keys[0] = ls_addr
            tokens = {k: tokens[k] for k in keep_keys}

        current_ts = time.time() if now is None else float(now)
        payload: dict[str, Any] = {
            "ls_address": ls_addr,
            "csrf_token": csrf,
            "tokens": tokens,
            "source": str(source).strip(),
            "updated_at": current_ts,
            "pid": eff_pid,
        }
        if eff_started is not None:
            payload["process_started_at"] = float(eff_started)
        return _write_json_atomic_0600(bus_dir, target, payload)


def maybe_refresh_agy_runtime(
    bus_dir: Path,
    *,
    ls_address: str | None = None,
    csrf_token: str | None = None,
    source: str = "",
    min_interval_seconds: float = DEFAULT_RUNTIME_REFRESH_INTERVAL_SECONDS,
    now: float | None = None,
) -> Path | None:
    """Refresh ``.agy-runtime.json`` if missing, stale beyond *min_interval_seconds*, or port changed."""
    ls_addr = (
        ls_address if ls_address is not None else os.environ.get("ANTIGRAVITY_LS_ADDRESS", "")
    ).strip()
    if not ls_addr:
        return None
    current_ts = time.time() if now is None else float(now)
    existing = read_agy_runtime(bus_dir, max_age_seconds=0, now=current_ts)
    if (
        existing is not None
        and existing["ls_address"] == ls_addr
        and min_interval_seconds > 0
        and (current_ts - float(existing.get("updated_at") or 0.0)) < min_interval_seconds
    ):
        return None
    return publish_agy_runtime(
        bus_dir,
        ls_address=ls_addr,
        csrf_token=csrf_token,
        source=source,
        now=current_ts,
    )


def read_agy_runtime(
    bus_dir: Path,
    *,
    max_age_seconds: float = DEFAULT_RUNTIME_MAX_AGE_SECONDS,
    now: float | None = None,
) -> dict[str, Any] | None:
    """Safely read ``<bus_dir>/.agy-runtime.json``; return ``None`` if absent, invalid, or stale."""
    target = bus_dir / AGY_RUNTIME_FILENAME
    data = _read_json_nofollow(bus_dir, target)
    if data is None:
        return None

    ls_addr = str(data.get("ls_address") or "").strip()
    if not ls_addr:
        return None

    raw_ts = data.get("updated_at")
    valid_ts = isinstance(raw_ts, (int, float)) and not isinstance(raw_ts, bool)
    if max_age_seconds > 0:
        if not valid_ts:
            return None
        current_ts = time.time() if now is None else float(now)
        if (current_ts - float(raw_ts)) > max_age_seconds:
            return None

    tokens = _extract_runtime_tokens(data)
    return {
        "ls_address": ls_addr,
        "csrf_token": str(data.get("csrf_token") or "").strip(),
        "tokens": tokens,
        "source": str(data.get("source") or "").strip(),
        "updated_at": float(raw_ts) if valid_ts else 0.0,
    }


def record_active_session(
    bus_dir: Path,
    *,
    team: str,
    workspace_root: Path,
    conversation_id: str | None = None,
    ls_address: str | None = None,
    csrf_token: str | None = None,
    project_id: str | None = None,
    source: str = "",
    probe_fn: Callable[[str], bool] | None = None,
    now: float | None = None,
) -> Path | None:
    """Atomically write ``0o600`` ``O_NOFOLLOW`` ``<bus_dir>/<team>/active-session.json`` (no secrets).

    Validates loopback-only ``ls_address``, runs the fast Antigravity health probe before
    overwriting an existing reachable endpoint, and publishes ``.agy-runtime.json`` with
    the paired ``csrf_token`` when ``ls_address`` is supplied.
    """
    conv_id = (conversation_id if conversation_id is not None else os.environ.get("ANTIGRAVITY_CONVERSATION_ID", "")).strip()
    raw_ls = (ls_address if ls_address is not None else os.environ.get("ANTIGRAVITY_LS_ADDRESS", "")).strip()
    proj_id = (project_id if project_id is not None else os.environ.get("ANTIGRAVITY_PROJECT_ID", "")).strip()
    fresh_ls_addr = validate_loopback_ls_address(raw_ls) if raw_ls else ""
    ls_addr = fresh_ls_addr
    if not conv_id and not ls_addr:
        return None

    team_dir = bus_dir / team
    if bus_dir.is_symlink() or team_dir.is_symlink():
        raise ValueError(f"refusing symlink: {team_dir}")
    team_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = team_dir / ACTIVE_SESSION_FILENAME
    if target.is_symlink():
        raise ValueError(f"refusing symlink: {target}")

    current_ts = time.time() if now is None else float(now)
    with _file_lock(target):
        prev = _read_json_nofollow(team_dir, target)
        if isinstance(prev, dict) and str(prev.get("workspace_root") or "") == str(workspace_root):
            if not conv_id:
                conv_id = str(prev.get("conversation_id") or "").strip()
            if not proj_id:
                proj_id = str(prev.get("project_id") or "").strip()
            prev_ls = str(prev.get("ls_address") or "").strip()
            if not ls_addr:
                ls_addr = prev_ls
            elif _should_keep_existing_endpoint(prev, new_addr=ls_addr, probe_fn=probe_fn):
                ls_addr = prev_ls
                fresh_ls_addr = ""

        if not fresh_ls_addr and not ls_addr:
            runtime = read_agy_runtime(bus_dir, now=current_ts)
            if runtime is not None and runtime.get("ls_address") and is_loopback_ls_address(str(runtime["ls_address"])):
                ls_addr = str(runtime["ls_address"]).strip()

        if not proj_id:
            proj_id = read_team_project(bus_dir, team=team)
        else:
            record_team_project(bus_dir, team=team, project_id=proj_id, now=current_ts)
            upsert_verified_team_project(bus_dir, team=team, workspace_root=workspace_root, project_id=proj_id)

        if fresh_ls_addr:
            publish_agy_runtime(
                bus_dir,
                ls_address=fresh_ls_addr,
                csrf_token=csrf_token,
                source=source or f"agy-hook:{team}",
                now=current_ts,
                probe_fn=probe_fn,
            )

        payload = {
            "conversation_id": conv_id,
            "ls_address": ls_addr,
            "project_id": proj_id,
            "workspace_root": str(workspace_root),
            "registered_at": current_ts,
        }
        written = _write_json_atomic_0600(team_dir, target, payload)
        try:
            from agentteams import _coord_identity

            _coord_identity.upsert_active_session(
                bus_dir,
                team=team,
                provider="antigravity",
                instance_id=conv_id or f"antigravity-{team}",
                conversation_id=conv_id,
                agent=_coord_identity.DEFAULT_AGENT_ROLE,
                role=_coord_identity.DEFAULT_AGENT_ROLE,
                run_state="active",
                routable_gui=bool(conv_id),
                now=current_ts,
            )
        except (OSError, ValueError) as exc:
            _LOG.debug("active-sessions.json sync skipped for %s: %s", team, exc)
        return written


def record_team_project(
    bus_dir: Path,
    *,
    team: str,
    project_id: str,
    now: float | None = None,
) -> Path | None:
    """Persist ``project_id`` for *team* in ``<bus_dir>/team-projects.json`` (mode ``0o600``)."""
    team_key = team.strip()
    proj_id = project_id.strip()
    if not team_key or not proj_id:
        return None

    target = bus_dir / TEAM_PROJECTS_FILENAME
    _assert_no_symlinks(bus_dir, target)

    existing = _read_json_nofollow(bus_dir, target)
    projects: dict[str, Any] = {}
    if isinstance(existing, dict) and isinstance(existing.get("projects"), dict):
        for k, v in existing["projects"].items():
            if isinstance(k, str) and isinstance(v, dict):
                projects[k] = dict(v)

    current_ts = time.time() if now is None else float(now)
    projects[team_key] = {
        "project_id": proj_id,
        "updated_at": current_ts,
    }
    return _write_json_atomic_0600(bus_dir, target, {"projects": projects})


def read_team_project(bus_dir: Path, *, team: str) -> str:
    """Safely read ``project_id`` for *team* from ``<bus_dir>/team-projects.json``."""
    team_key = team.strip()
    if not team_key:
        return ""
    target = bus_dir / TEAM_PROJECTS_FILENAME
    data = _read_json_nofollow(bus_dir, target)
    if not isinstance(data, dict):
        return ""
    projects = data.get("projects")
    if not isinstance(projects, dict):
        return ""
    entry = projects.get(team_key)
    if not isinstance(entry, dict):
        return ""
    proj_id = entry.get("project_id")
    return proj_id.strip() if isinstance(proj_id, str) else ""


def upsert_verified_team_project(
    bus_dir: Path,
    *,
    team: str,
    workspace_root: Path,
    project_id: str | None = None,
    teams_file: Path | None = None,
    team_projects_file: Path | None = None,
) -> Path | None:
    """Auto-upsert verified ``(team -> {project_id, workspace_root})`` into ``~/.agentteams/team-projects.json``.

    Writes atomically (mode ``0o600``) ONLY when *project_id* is non-empty and not
    ``"outside-of-project"``, ``teams.json[team]`` matches *workspace_root*,
    ``Path.cwd().resolve()`` is equal to or inside ``teams.json[team].resolve()``,
    and *project_id* is not already owned by another team.
    """
    from agentteams._coord_team_discovery import load_team_roots_file

    team_key = team.strip()
    proj_id = (project_id if project_id is not None else os.environ.get("ANTIGRAVITY_PROJECT_ID", "")).strip()
    if not team_key or not proj_id or proj_id.lower() == "outside-of-project":
        return None
    try:
        resolved_ws = workspace_root.expanduser().resolve()
    except OSError:
        return None

    tf = (teams_file or default_teams_file()).expanduser()
    if not tf.is_file() or tf.is_symlink():
        return None
    try:
        team_roots = load_team_roots_file(tf, require_mode_0600=False)
    except (OSError, ValueError) as exc:
        _LOG.debug("upsert_verified_team_project: unreadable teams.json %s: %s", tf, exc)
        return None
    registered = team_roots.get(team_key)
    if registered is None:
        return None
    try:
        registered_root = registered.expanduser().resolve()
        cwd_resolved = Path.cwd().resolve()
    except OSError:
        return None
    if registered_root != resolved_ws:
        return None
    if not cwd_resolved.is_relative_to(registered_root):
        _LOG.debug(
            "upsert_verified_team_project: refusing write for %s from outside cwd %s (expected inside %s)",
            team_key, cwd_resolved, registered_root,
        )
        return None

    target = (team_projects_file or (bus_dir.parent / TEAM_PROJECTS_FILENAME)).expanduser()
    parent_dir = target.parent
    _assert_no_symlinks(parent_dir, target)
    existing = _read_json_nofollow(parent_dir, target)
    data: dict[str, Any] = dict(existing) if isinstance(existing, dict) else {}
    for other_team, other_entry in data.items():
        if other_team == team_key or not isinstance(other_entry, dict):
            continue
        if str(other_entry.get("project_id") or "").strip() == proj_id:
            _LOG.warning(
                "upsert_verified_team_project: refusing duplicate project_id %r for %s (already owned by %s)",
                proj_id, team_key, other_team,
            )
            return None
    desired = {"project_id": proj_id, "workspace_root": str(resolved_ws)}
    if data.get(team_key) == desired:
        return target
    data[team_key] = desired
    return _write_json_atomic_0600(parent_dir, target, data)


def _parse_host_port(ls_address: str) -> tuple[str, int] | None:
    """Parse ``host:port`` or ``[ipv6]:port`` into ``(host, port)`` (rejecting non-HTTP schemes)."""
    raw = ls_address.strip()
    if "://" in raw:
        scheme, rest = raw.split("://", 1)
        if scheme.lower() != "http":
            return None
        raw = rest
    raw = raw.split("/", 1)[0].strip()
    if not raw:
        return None
    if raw.startswith("["):
        if "]:" not in raw:
            return None
        host, port_s = raw[1:].split("]:", 1)
    else:
        if ":" not in raw:
            return None
        host, port_s = raw.rsplit(":", 1)
    try:
        port = int(port_s)
    except ValueError:
        return None
    if not host or not (1 <= port <= 65535):
        return None
    return host, port


def is_loopback_ls_address(ls_address: str) -> bool:
    """Return True iff *ls_address* parses to a strict loopback host (``127.0.0.1``, ``::1``, or ``localhost``)."""
    parsed = _parse_host_port(ls_address)
    if parsed is None:
        return False
    host, _ = parsed
    return host.strip().lower() in _LOOPBACK_HOSTS


def validate_loopback_ls_address(ls_address: str) -> str:
    """Validate that *ls_address* targets loopback (CWE-918 SSRF defense); raise ``ValueError`` otherwise."""
    cleaned = ls_address.strip()
    if not cleaned:
        return ""
    if not is_loopback_ls_address(cleaned):
        raise ValueError(f"refusing non-loopback ANTIGRAVITY_LS_ADDRESS: {ls_address!r}")
    return cleaned


def probe_antigravity_ls_health(
    ls_address: str,
    *,
    csrf_token: str = "",
    timeout: float = 0.2,
) -> bool:
    """Fast loopback health/identity probe confirming an Antigravity ConnectRPC LS endpoint."""
    parsed = _parse_host_port(ls_address)
    if parsed is None or not is_loopback_ls_address(ls_address):
        return False
    host, port = parsed
    headers = {"Content-Type": "application/json", "Connect-Protocol-Version": "1"}
    if csrf_token.strip():
        headers["x-antigravity-csrf-token"] = csrf_token.strip()
    conn: http.client.HTTPConnection | None = None
    try:
        conn = http.client.HTTPConnection(host, port, timeout=timeout)
        conn.request("POST", "/product.v1.ConversationService/GetConversation", body=b"{}", headers=headers)
        resp = conn.getresponse()
        ctype = str(resp.getheader("Content-Type") or "").lower()
        body = resp.read(2048)
        if resp.status in (200, 400, 401, 403, 404, 415):
            return ("json" in ctype or "proto" in ctype or "connect" in ctype or body.lstrip().startswith(b"{"))
        return False
    except (OSError, http.client.HTTPException, ValueError):
        return False
    finally:
        if conn is not None:
            try:
                conn.close()
            except OSError as exc:
                _LOG.debug("probe_antigravity_ls_health close failed: %s", exc)


def _is_tcp_endpoint_reachable(ls_address: str, *, timeout: float = 0.25) -> bool:
    """Return True if *ls_address* is loopback and accepts a short TCP connection."""
    parsed = _parse_host_port(ls_address)
    if parsed is None or not is_loopback_ls_address(ls_address):
        return False
    host, port = parsed
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def list_wakeup_endpoint_candidates(
    bus_dir: Path,
    *,
    team: str = "",
    session: dict[str, Any] | None = None,
    ls_address: str | None = None,
    csrf_token: str | None = None,
    max_age_seconds: float = DEFAULT_RUNTIME_MAX_AGE_SECONDS,
    now: float | None = None,
    probe_fn: Callable[[str], bool] | None = None,
) -> list[tuple[str, str]]:
    """Return deduplicated loopback ``(ls_address, csrf_token)`` candidates.

    Sorts reachable loopback endpoints strictly ahead of unreachable ones and prunes
    dead ports whenever a newer reachable endpoint is present.
    """
    current_ts = time.time() if now is None else float(now)
    runtime = read_agy_runtime(bus_dir, max_age_seconds=max_age_seconds, now=current_ts)
    env_ls = os.environ.get("ANTIGRAVITY_LS_ADDRESS", "").strip()
    env_csrf = os.environ.get("ANTIGRAVITY_CSRF_TOKEN", "").strip()
    explicit_csrf = (csrf_token or "").strip()

    runtime_tokens = runtime.get("tokens") if (runtime is not None and isinstance(runtime.get("tokens"), dict)) else {}

    def _csrf_for(addr: str) -> str:
        if explicit_csrf and (not ls_address or addr == (ls_address or "").strip()):
            return explicit_csrf
        if runtime is not None:
            paired = str(runtime_tokens.get(addr) or "").strip()
            if paired:
                return paired
            if addr == runtime["ls_address"] and runtime.get("csrf_token"):
                return str(runtime["csrf_token"])
        if env_ls and addr == env_ls and env_csrf:
            return env_csrf
        return ""

    raw_candidates: list[tuple[float, str, str]] = []
    if ls_address and ls_address.strip() and is_loopback_ls_address(ls_address):
        addr = ls_address.strip()
        raw_candidates.append((float("inf"), addr, _csrf_for(addr)))
    if runtime is not None and runtime.get("ls_address") and is_loopback_ls_address(str(runtime["ls_address"])):
        r_addr = str(runtime["ls_address"]).strip()
        r_ts = float(runtime.get("updated_at") or 0.0)
        raw_candidates.append((r_ts, r_addr, str(runtime.get("csrf_token") or "") or _csrf_for(r_addr)))
    if env_ls and is_loopback_ls_address(env_ls):
        raw_candidates.append((-1.0, env_ls, _csrf_for(env_ls)))

    # Scan <bus_dir>/*/active-session.json sorted by mtime/registered_at descending.
    if bus_dir.is_dir() and not bus_dir.is_symlink():
        try:
            entries = list(bus_dir.iterdir())
        except OSError:
            entries = []
        for child in entries:
            if child.is_symlink() or not child.is_dir():
                continue
            sess_path = child / "active-session.json"
            data = _read_json_nofollow(bus_dir, sess_path)
            if not isinstance(data, dict):
                continue
            s_addr = str(data.get("ls_address") or "").strip()
            if not s_addr or not is_loopback_ls_address(s_addr):
                continue
            try:
                mtime = float(sess_path.stat().st_mtime)
            except OSError:
                mtime = 0.0
            reg_raw = data.get("registered_at")
            reg_ts = float(reg_raw) if isinstance(reg_raw, (int, float)) and not isinstance(reg_raw, bool) else 0.0
            freshness = max(mtime, reg_ts)
            if max_age_seconds > 0 and freshness > 0.0 and (current_ts - freshness) > max_age_seconds:
                continue
            raw_candidates.append((freshness, s_addr, _csrf_for(s_addr)))

    sess = session if isinstance(session, dict) else {}
    sess_ls = str(sess.get("ls_address") or "").strip()
    if sess_ls and is_loopback_ls_address(sess_ls):
        reg_raw = sess.get("registered_at")
        reg_ts = float(reg_raw) if isinstance(reg_raw, (int, float)) and not isinstance(reg_raw, bool) else -2.0
        raw_candidates.append((reg_ts, sess_ls, _csrf_for(sess_ls)))

    raw_candidates.sort(key=lambda item: item[0], reverse=True)
    unique: list[tuple[float, str, str]] = []
    seen: set[str] = set()
    for ts_val, addr, tok in raw_candidates:
        if addr in seen:
            continue
        seen.add(addr)
        unique.append((ts_val, addr, tok))

    def _probe(addr: str, tok: str) -> bool:
        if probe_fn is not None:
            return bool(probe_fn(addr))
        return probe_antigravity_ls_health(addr, csrf_token=tok)

    evaluated = [(ts_val, addr, tok, _probe(addr, tok)) for ts_val, addr, tok in unique]
    reachable = [item for item in evaluated if item[3]]
    if reachable:
        newest_live_ts = max(item[0] for item in reachable)
        kept = [item for item in evaluated if item[3] or item[0] >= newest_live_ts]
        kept.sort(key=lambda item: (1 if item[3] else 0, item[0]), reverse=True)
        return [(addr, tok) for _, addr, tok, _ in kept]
    return [(addr, tok) for _, addr, tok, _ in evaluated]


def resolve_wakeup_endpoint(
    bus_dir: Path,
    *,
    team: str,
    session: dict[str, Any] | None = None,
    ls_address: str | None = None,
    csrf_token: str | None = None,
    max_age_seconds: float = DEFAULT_RUNTIME_MAX_AGE_SECONDS,
    now: float | None = None,
    probe_fn: Callable[[str], bool] | None = None,
) -> tuple[str, str, str]:
    """Resolve ``(ls_address, csrf_token, project_id)`` preferring the freshest reachable Connect-RPC endpoint."""
    sess = session if isinstance(session, dict) else {}
    candidates = list_wakeup_endpoint_candidates(
        bus_dir,
        team=team,
        session=sess,
        ls_address=ls_address,
        csrf_token=csrf_token,
        max_age_seconds=max_age_seconds,
        now=now,
        probe_fn=probe_fn,
    )

    def _probe(addr: str, tok: str) -> bool:
        if probe_fn is not None:
            return bool(probe_fn(addr))
        return probe_antigravity_ls_health(addr, csrf_token=tok)

    resolved_ls = ""
    resolved_csrf = (csrf_token or "").strip()
    if candidates:
        for cand_ls, cand_csrf in candidates:
            eff_tok = resolved_csrf or cand_csrf
            if _probe(cand_ls, eff_tok):
                resolved_ls, resolved_csrf = cand_ls, eff_tok
                break
        if not resolved_ls:
            resolved_ls, cand_csrf = candidates[0]
            resolved_csrf = resolved_csrf or cand_csrf

    resolved_project_id = str(sess.get("project_id") or "").strip()
    if not resolved_project_id:
        resolved_project_id = read_team_project(bus_dir, team=team)

    return resolved_ls, resolved_csrf, resolved_project_id


from agentteams._coord_launchd import (  # noqa: E402, F401
    _UNHARDENED_LAUNCHD_FLAGS,
    _check_launchd_hardening,
    generate_launchd_plist,
    inspect_launchd_plist,
    probe_daemon_supported_flags,
    validate_daemon_program_args,
)


def drain_workspace_outbox(
    bus_dir: Path,
    *,
    team: str,
    workspace_root: Path,
    dry_run: bool = False,
    encryption_mode: str | None = None,
    allow_unsigned_insecure: bool = False,
) -> list[dict[str, Any]]:
    """Rule S-2 safe workspace-local ``<repo>/.agentteams/outbox/`` drain (SH-4)."""
    from agentteams import _coord_backend, _coord_bus, _coord_crypto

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
        key = str(payload.get("idempotency_key") or "")
        if key.strip().startswith(_coord_bus.ACK_REPLY_KEY_PREFIX):
            key = f"outbox:{key.strip()}"
        eff_enc_mode = _coord_crypto.resolve_outbound_encryption_mode(
            encryption_mode,
            sender=team,
            allow_unsigned_insecure=allow_unsigned_insecure,
        )
        enq = _coord_backend.get_backend(bus_dir, team).enqueue(
            recipient=recipient,
            subject=subject,
            body=body,
            handoff_id=str(payload.get("handoff_id") or ""),
            status=str(payload.get("status") or "open"),
            directive_id=str(payload.get("directive_id") or ""),
            idempotency_key=key,
            to_agent=str(payload.get("to_agent") or ""),
            from_agent=str(payload.get("from_agent") or ""),
            encryption=_coord_crypto.encryption_config_for_mode(eff_enc_mode, encrypt_bus=True),
        )
        sent_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.replace(str(item), str(sent_dir / item.name))
        drained.append({"file": item.name, "sender": team, "to": recipient, "enqueued": str(enq["path"])})
    return drained
