"""Host-wide Antigravity runtime endpoint and team project anchoring for ``agentteams-coord``.

Provides atomic ``0o600`` ``O_NOFOLLOW`` persistence and resolution for:
- ``<bus_dir>/.agy-runtime.json``: host-wide Antigravity Language Server address and CSRF token.
- ``<bus_dir>/team-projects.json``: durable mapping from canonical team slug to ``project_id``.
"""

from __future__ import annotations

import json
import logging
import os
import re
import socket
import sys
import time
from pathlib import Path
from typing import Any, Callable

from agentteams._coord_team_discovery import default_teams_file

_LOG = logging.getLogger(__name__)

AGY_RUNTIME_FILENAME = ".agy-runtime.json"
TEAM_PROJECTS_FILENAME = "team-projects.json"
DEFAULT_RUNTIME_MAX_AGE_SECONDS = 86400.0
DEFAULT_RUNTIME_REFRESH_INTERVAL_SECONDS = 300.0
_MAX_JSON_BYTES = 64 * 1024

__all__ = [
    "AGY_RUNTIME_FILENAME",
    "TEAM_PROJECTS_FILENAME",
    "DEFAULT_RUNTIME_MAX_AGE_SECONDS",
    "DEFAULT_RUNTIME_REFRESH_INTERVAL_SECONDS",
    "publish_agy_runtime",
    "maybe_refresh_agy_runtime",
    "read_agy_runtime",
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


def publish_agy_runtime(
    bus_dir: Path,
    *,
    ls_address: str | None = None,
    csrf_token: str | None = None,
    source: str = "",
    now: float | None = None,
) -> Path | None:
    """Publish host-wide Antigravity LS runtime endpoint to ``<bus_dir>/.agy-runtime.json``.

    Preserves a previously stored ``csrf_token`` only when the existing ``ls_address``
    matches the new one and no new ``csrf_token`` is provided.
    """
    ls_addr = (
        ls_address if ls_address is not None else os.environ.get("ANTIGRAVITY_LS_ADDRESS", "")
    ).strip()
    csrf = (
        csrf_token if csrf_token is not None else os.environ.get("ANTIGRAVITY_CSRF_TOKEN", "")
    ).strip()
    if not ls_addr:
        return None

    target = bus_dir / AGY_RUNTIME_FILENAME
    _assert_no_symlinks(bus_dir, target)

    if not csrf:
        prev = _read_json_nofollow(bus_dir, target)
        if isinstance(prev, dict) and str(prev.get("ls_address") or "").strip() == ls_addr:
            csrf = str(prev.get("csrf_token") or "").strip()

    current_ts = time.time() if now is None else float(now)
    payload = {
        "ls_address": ls_addr,
        "csrf_token": csrf,
        "source": str(source).strip(),
        "updated_at": current_ts,
    }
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

    return {
        "ls_address": ls_addr,
        "csrf_token": str(data.get("csrf_token") or "").strip(),
        "source": str(data.get("source") or "").strip(),
        "updated_at": float(raw_ts) if valid_ts else 0.0,
    }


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
    """Parse ``host:port`` or ``[ipv6]:port`` into ``(host, port)``."""
    raw = ls_address.strip()
    if "://" in raw:
        raw = raw.split("://", 1)[1]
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


def _is_tcp_endpoint_reachable(ls_address: str, *, timeout: float = 0.25) -> bool:
    """Return True if *ls_address* accepts a short loopback TCP connection."""
    parsed = _parse_host_port(ls_address)
    if parsed is None:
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
) -> list[tuple[str, str]]:
    """Return deduplicated ``(ls_address, csrf_token)`` candidates sorted by freshness descending.

    Collects explicit overrides, ``ANTIGRAVITY_LS_ADDRESS``, ``.agy-runtime.json``, and all
    ``<bus_dir>/*/active-session.json`` files (sorted by mtime / ``registered_at`` descending).
    """
    current_ts = time.time() if now is None else float(now)
    runtime = read_agy_runtime(bus_dir, max_age_seconds=max_age_seconds, now=current_ts)
    env_ls = os.environ.get("ANTIGRAVITY_LS_ADDRESS", "").strip()
    env_csrf = os.environ.get("ANTIGRAVITY_CSRF_TOKEN", "").strip()
    explicit_csrf = (csrf_token or "").strip()

    def _csrf_for(addr: str) -> str:
        if explicit_csrf and (not ls_address or addr == (ls_address or "").strip()):
            return explicit_csrf
        if runtime is not None and addr == runtime["ls_address"] and runtime.get("csrf_token"):
            return str(runtime["csrf_token"])
        if env_ls and addr == env_ls and env_csrf:
            return env_csrf
        return env_csrf

    raw_candidates: list[tuple[float, str, str]] = []
    if ls_address and ls_address.strip():
        addr = ls_address.strip()
        raw_candidates.append((float("inf"), addr, _csrf_for(addr)))
    if runtime is not None and runtime.get("ls_address"):
        r_addr = str(runtime["ls_address"]).strip()
        r_ts = float(runtime.get("updated_at") or 0.0)
        raw_candidates.append((r_ts, r_addr, str(runtime.get("csrf_token") or "") or _csrf_for(r_addr)))
    if env_ls:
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
            if not s_addr:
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
    if sess_ls:
        reg_raw = sess.get("registered_at")
        reg_ts = float(reg_raw) if isinstance(reg_raw, (int, float)) and not isinstance(reg_raw, bool) else -2.0
        raw_candidates.append((reg_ts, sess_ls, _csrf_for(sess_ls)))

    raw_candidates.sort(key=lambda item: item[0], reverse=True)
    deduped: list[tuple[str, str]] = []
    seen: set[str] = set()
    for _, addr, tok in raw_candidates:
        if addr in seen:
            continue
        seen.add(addr)
        deduped.append((addr, tok))
    return deduped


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
    """Resolve ``(ls_address, csrf_token, project_id)`` preferring the freshest reachable endpoint."""
    sess = session if isinstance(session, dict) else {}
    candidates = list_wakeup_endpoint_candidates(
        bus_dir,
        team=team,
        session=sess,
        ls_address=ls_address,
        csrf_token=csrf_token,
        max_age_seconds=max_age_seconds,
        now=now,
    )

    resolved_ls = ""
    resolved_csrf = (csrf_token or "").strip()
    if candidates:
        checker = probe_fn or _is_tcp_endpoint_reachable
        for cand_ls, cand_csrf in candidates:
            if checker(cand_ls):
                resolved_ls, resolved_csrf = cand_ls, (resolved_csrf or cand_csrf)
                break
        if not resolved_ls:
            # Fall back to freshest candidate when no port is TCP-listening (e.g., mocked HTTP tests).
            resolved_ls, cand_csrf = candidates[0]
            resolved_csrf = resolved_csrf or cand_csrf

    resolved_project_id = str(sess.get("project_id") or "").strip()
    if not resolved_project_id:
        resolved_project_id = read_team_project(bus_dir, team=team)

    return resolved_ls, resolved_csrf, resolved_project_id


_CLI_FLAG_RE = re.compile(r"--[a-z][a-z0-9-]*")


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
    supported = probe_daemon_supported_flags(py, timeout=timeout, run_fn=run_fn)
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


_UNHARDENED_LAUNCHD_FLAGS: frozenset[str] = frozenset({
    "--idle-wakeup",
    "--stale-watchdog",
    "--stale-triage",
    "--runner",
})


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


def drain_workspace_outbox(
    bus_dir: Path,
    *,
    team: str,
    workspace_root: Path,
    dry_run: bool = False,
    encryption_mode: str | None = None,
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
        eff_enc_mode = _coord_crypto.resolve_encryption_mode(encryption_mode, default="off")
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
    receiver_mode: str = "readonly-only",
    receiver_grace_seconds: float | None = None,
    worker_provider: str | None = None,
    encryption_mode: str | None = None,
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
    if receiver_mode and receiver_mode != "readonly-only":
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
