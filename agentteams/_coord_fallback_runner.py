"""_coord_fallback_runner.py — Provider-agnostic headless fallback runner for coord wakeup."""

from __future__ import annotations

import errno
import json
import os
import shutil
import stat
import subprocess
import time
from pathlib import Path
from typing import Any, Callable

from agentteams._coord_team_discovery import validate_team_slug
from agentteams.atomicio import replace_no_follow

DEFAULT_FALLBACK_MAX_CONCURRENT = 2
FALLBACK_LOCK_FILENAME = ".fallback-worker.lock"
FALLBACK_ACTIVE_FILENAME = ".fallback-active.json"
FALLBACK_LOG_FILENAME = "fallback-runner.log"
_EXTRA_BIN_DIRS: tuple[str, ...] = ("~/.local/bin", "/opt/homebrew/bin", "/usr/local/bin")
_FORBIDDEN_FLAGS: tuple[str, ...] = (
    "--dangerously-skip-permissions",
    "--allow-dangerously-skip-permissions",
)
CLAUDE_COORD_ALLOWED_TOOLS = ",".join(
    (
        "mcp__agentteams-coord__coord_inbox",
        "mcp__agentteams-coord__coord_claim",
        "mcp__agentteams-coord__coord_read_pointer",
        "mcp__agentteams-coord__coord_verify_authority",
        "mcp__agentteams-coord__coord_renew_lease",
        "mcp__agentteams-coord__coord_enqueue",
        "mcp__agentteams-coord__coord_ack",
        "mcp__agentteams-coord__coord_nack",
        "mcp__agentteams-coord__coord_wait",
        "Read",
        "Glob",
        "Grep",
    )
)
_MAX_STATE_BYTES = 128 * 1024

__all__ = [
    "CLAUDE_COORD_ALLOWED_TOOLS",
    "DEFAULT_FALLBACK_MAX_CONCURRENT",
    "FALLBACK_LOCK_FILENAME",
    "FALLBACK_ACTIVE_FILENAME",
    "FALLBACK_LOG_FILENAME",
    "resolve_fallback_runner",
    "_pid_is_alive",
    "spawn_headless_fallback",
]


def _expanded_bin_dirs(extra_bin_dirs: tuple[str, ...]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for raw in extra_bin_dirs:
        expanded = os.path.expanduser(raw)
        if expanded and expanded not in seen:
            seen.add(expanded)
            out.append(expanded)
    return out


def _reject_forbidden_flags(argv: list[str]) -> None:
    for token in argv:
        for flag in _FORBIDDEN_FLAGS:
            if token == flag or token.startswith(f"{flag}="):
                raise ValueError(f"forbidden fallback runner flag: {flag}")


def resolve_fallback_runner(
    configured: list[str] | None = None,
    *,
    extra_bin_dirs: tuple[str, ...] = _EXTRA_BIN_DIRS,
) -> list[str] | None:
    """Resolve a headless fallback runner command list, or None if unavailable."""
    if not configured:
        return None
    _reject_forbidden_flags(configured)

    current = [p for p in os.environ.get("PATH", "").split(os.pathsep) if p]
    extra = [d for d in _expanded_bin_dirs(extra_bin_dirs) if d not in current]
    search_path = os.pathsep.join([*current, *extra])

    if len(configured) == 1 and configured[0].strip().lower() == "auto":
        claude_bin = shutil.which("claude", path=search_path)
        if claude_bin:
            return [claude_bin, "-p", "--allowedTools", CLAUDE_COORD_ALLOWED_TOOLS, "--"]
        codex_bin = shutil.which("codex", path=search_path)
        return [codex_bin, "exec"] if codex_bin else None

    exe = configured[0].strip()
    if not exe:
        return None
    if os.path.isabs(exe):
        resolved = exe if (os.path.isfile(exe) and os.access(exe, os.X_OK)) else None
    else:
        resolved = shutil.which(exe, path=search_path)
    return [resolved, *configured[1:]] if resolved else None


def _pid_is_alive(pid: int) -> bool:
    """Return True if *pid* is a positive live process ID."""
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _ensure_non_symlink_dir(path: Path, label: str, *, must_exist: bool = False) -> None:
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        if must_exist:
            raise ValueError(f"{label} does not exist: {path}") from None
        return
    if stat.S_ISLNK(st.st_mode):
        raise OSError(errno.ELOOP, f"{label} must not be a symlink", str(path))
    if not stat.S_ISDIR(st.st_mode):
        raise ValueError(f"{label} is not a directory: {path}")


def _read_json_nofollow(path: Path) -> dict[str, Any] | None:
    """Read a JSON object from *path* without following symlinks; None if missing/malformed."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(str(path), flags)
    except FileNotFoundError:
        return None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError(errno.EINVAL, "state file is not a regular file", str(path))
        raw = os.read(fd, _MAX_STATE_BYTES + 1)
    finally:
        os.close(fd)
    if len(raw) > _MAX_STATE_BYTES:
        return None
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _build_child_env(team: str, to_agent: str, msg_id: str) -> dict[str, str]:
    env = os.environ.copy()
    existing = [p for p in env.get("PATH", "").split(os.pathsep) if p]
    prepend = [d for d in _expanded_bin_dirs(_EXTRA_BIN_DIRS) if d not in existing]
    env["PATH"] = os.pathsep.join([*prepend, *existing])
    env["AGENTTEAMS_TEAM"] = team
    env["AGENTTEAMS_AGENT_ID"] = to_agent.strip() or "orchestrator"
    env["AGENTTEAMS_FALLBACK_MSG_ID"] = msg_id
    return env


def spawn_headless_fallback(
    bus_dir: Path,
    *,
    team: str,
    workspace_root: Path,
    msg_id: str,
    prompt: str,
    runner_cmd: list[str],
    to_agent: str = "",
    dry_run: bool = True,
    max_concurrent: int = DEFAULT_FALLBACK_MAX_CONCURRENT,
    popen_fn: Callable[..., Any] | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """Spawn a bounded, single-flight headless fallback worker for *team*."""
    team_slug = validate_team_slug(team, "team")
    _ensure_non_symlink_dir(bus_dir, "bus_dir")
    team_dir = bus_dir / team_slug
    _ensure_non_symlink_dir(team_dir, "team_dir")
    _ensure_non_symlink_dir(workspace_root, "workspace_root", must_exist=True)

    if not runner_cmd or not all(isinstance(tok, str) for tok in runner_cmd) or not runner_cmd[0].strip():
        raise ValueError("runner_cmd must be a non-empty list of strings")
    _reject_forbidden_flags(runner_cmd)
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("prompt must be a non-empty string")
    if isinstance(max_concurrent, bool) or not isinstance(max_concurrent, int) or max_concurrent < 1:
        raise ValueError("max_concurrent must be an integer >= 1")

    lock_path = team_dir / FALLBACK_LOCK_FILENAME
    active_path = bus_dir / FALLBACK_ACTIVE_FILENAME
    log_path = team_dir / FALLBACK_LOG_FILENAME
    if log_path.is_symlink():
        raise OSError(errno.ELOOP, "fallback log file must not be a symlink", str(log_path))

    lock_data = _read_json_nofollow(lock_path)
    if lock_data is not None:
        existing_pid = lock_data.get("pid")
        if not isinstance(existing_pid, bool) and isinstance(existing_pid, int) and _pid_is_alive(existing_pid):
            return {
                "team": team_slug, "action": "fallback-worker-busy",
                "message_id": msg_id, "woken": False, "pid": existing_pid,
            }

    raw_active = _read_json_nofollow(active_path) or {}
    alive_workers: dict[str, dict[str, Any]] = {
        str(k): v for k, v in raw_active.items()
        if isinstance(v, dict)
        and not isinstance(v.get("pid"), bool)
        and isinstance(v.get("pid"), int)
        and _pid_is_alive(v["pid"])
    }
    if len(alive_workers) >= max_concurrent:
        return {
            "team": team_slug, "action": "fallback-concurrency-cap", "message_id": msg_id,
            "woken": False, "active_count": len(alive_workers), "max_concurrent": max_concurrent,
        }

    argv = [*runner_cmd, prompt]
    if dry_run:
        return {
            "team": team_slug, "action": "fallback-wakeup", "message_id": msg_id,
            "woken": False, "dry_run": True, "runner": runner_cmd[0],
            "cwd": str(workspace_root), "prompt": prompt,
        }

    team_dir.mkdir(parents=True, exist_ok=True)
    _ensure_non_symlink_dir(bus_dir, "bus_dir", must_exist=True)
    _ensure_non_symlink_dir(team_dir, "team_dir", must_exist=True)

    ts = time.time() if now is None else float(now)
    env = _build_child_env(team_slug, to_agent, msg_id)
    log_flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0)
    log_fd = os.open(str(log_path), log_flags, 0o600)
    try:
        if not stat.S_ISREG(os.fstat(log_fd).st_mode):
            raise OSError(errno.EINVAL, "fallback log file is not a regular file", str(log_path))
        os.fchmod(log_fd, 0o600)
    except OSError:
        os.close(log_fd)
        raise

    spawn = popen_fn or subprocess.Popen
    with os.fdopen(log_fd, "a", encoding="utf-8") as log_file:
        log_file.write(f"[{ts:.3f}] fallback-wakeup msg_id={msg_id} runner={runner_cmd[0]}\n")
        log_file.flush()
        proc = spawn(
            argv, cwd=str(workspace_root), env=env, stdin=subprocess.DEVNULL,
            stdout=log_file, stderr=subprocess.STDOUT, start_new_session=True,
        )

    record = {"pid": proc.pid, "team": team_slug, "msg_id": msg_id, "started_at": ts}
    replace_no_follow(lock_path, json.dumps(record, sort_keys=True) + "\n", mode=0o600)
    alive_workers[team_slug] = record
    replace_no_follow(active_path, json.dumps(alive_workers, sort_keys=True) + "\n", mode=0o600)

    return {
        "team": team_slug, "action": "fallback-wakeup", "message_id": msg_id,
        "woken": True, "pid": proc.pid, "runner": runner_cmd[0],
        "cwd": str(workspace_root), "log_path": str(log_path), "prompt": prompt,
    }
