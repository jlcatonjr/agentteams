"""_coord_auto_spawn.py — Fail-closed management-to-subordinate automatic agent spawn.

When a coordination message arrives for a target repository that has no registered
or workspace-anchored agent session, ``coord_daemon`` may spawn a new least-privilege
agent process in the target repository ONLY when BOTH sides of the hierarchy verify:

1. The sender repository explicitly declares ``is_management_repo: true`` in its
   ``references/management-authority.json`` or team brief descriptor.
2. The receiver repository explicitly lists the sender in its
   ``references/authorized-managers.txt``, ``references/management-authority.json``,
   or team brief descriptor (``authorized_managers``).

All reads reject symlinks (``O_NOFOLLOW`` + component checks), all state/log files are
``0o600``, forbidden permission-bypass flags are rejected, and prompts stay strictly
C-4-safe (never inlining message subject or body).
"""

from __future__ import annotations

import errno
import json
import logging
import os
import re
import shutil
import stat
import subprocess
import time
from pathlib import Path
from typing import Any, Callable

_LOG = logging.getLogger(__name__)

from agentteams import _coord_identity
from agentteams._coord_team_discovery import (
    TEAM_DESCRIPTOR_CANDIDATES,
    validate_team_slug,
)
from agentteams.atomicio import replace_no_follow
from agentteams.cli.artifacts import MANAGEMENT_AUTHORITY_REL_PATH
from agentteams.cli.management_directives import AUTHORIZED_MANAGERS_REL

DEFAULT_AUTO_SPAWN_MAX_CONCURRENT = 2
DEFAULT_RUNNER_COOLDOWN_SECONDS = 1800.0
AUTO_SPAWN_LOCK_FILENAME = ".auto-spawn-worker.lock"
AUTO_SPAWN_ACTIVE_FILENAME = ".auto-spawn-active.json"
AUTO_SPAWN_LOG_FILENAME = "auto-spawn.log"
RUNNER_COOLDOWN_FILENAME = ".auto-spawn-runner-cooldown.json"
_QUOTA_LIMIT_RE = re.compile(
    r"(hit your [^\n]{0,40}limit|rate[- ]?limit|quota exceeded|credit balance is too low|usage limit)",
    re.IGNORECASE,
)
_LOG_RUNNER_RE = re.compile(r"runner=(\S+)")
_EXTRA_BIN_DIRS: tuple[str, ...] = ("~/.local/bin", "/opt/homebrew/bin", "/usr/local/bin")
_FORBIDDEN_FLAGS: tuple[str, ...] = (
    "--dangerously-skip-permissions",
    "--allow-dangerously-skip-permissions",
)
COORD_MCP_TOOLS: tuple[str, ...] = (
    "coord_inbox",
    "coord_claim",
    "coord_read_pointer",
    "coord_verify_authority",
    "coord_renew_lease",
    "coord_enqueue",
    "coord_ack",
    "coord_nack",
    "coord_wait",
)
CLAUDE_COORD_ALLOWED_TOOLS = ",".join(
    (
        *(f"mcp__agentteams-coord__{tool}" for tool in COORD_MCP_TOOLS),
        "Read",
        "Glob",
        "Grep",
    )
)
_MAX_DESCRIPTOR_BYTES = 256 * 1024
_MAX_STATE_BYTES = 128 * 1024

__all__ = [
    "AUTO_SPAWN_ACTIVE_FILENAME",
    "AUTO_SPAWN_LOCK_FILENAME",
    "AUTO_SPAWN_LOG_FILENAME",
    "CLAUDE_COORD_ALLOWED_TOOLS",
    "DEFAULT_AUTO_SPAWN_MAX_CONCURRENT",
    "DEFAULT_RUNNER_COOLDOWN_SECONDS",
    "RUNNER_COOLDOWN_FILENAME",
    "detect_cooled_down_runners",
    "resolve_auto_spawn_runner",
    "spawn_subordinate_agent",
    "verify_management_subordinate",
]


def _has_symlink_component(root: Path, rel_path: str) -> bool:
    if root.is_symlink():
        return True
    cursor = root
    for part in Path(rel_path).parts:
        cursor = cursor / part
        if cursor.is_symlink():
            return True
    return False


def _read_regular_nofollow(path: Path, *, max_bytes: int) -> bytes | None:
    if path.is_symlink() or not path.is_file():
        return None
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(str(path), flags)
    except OSError:
        return None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_size > max_bytes:
            return None
        chunks: list[bytes] = []
        total = 0
        while True:
            chunk = os.read(fd, 16384)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                return None
            chunks.append(chunk)
        return b"".join(chunks)
    except OSError:
        return None
    finally:
        os.close(fd)


def _read_json_rel_nofollow(root: Path, rel_path: str) -> dict[str, Any] | None:
    if _has_symlink_component(root, rel_path):
        return None
    raw = _read_regular_nofollow(root / rel_path, max_bytes=_MAX_DESCRIPTOR_BYTES)
    if raw is None:
        return None
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _normalize_manager_slug(raw: Any) -> str:
    if not isinstance(raw, str):
        return ""
    return raw.strip().lstrip("@").lower()


def _check_sender_is_management_repo(sender_root: Path) -> tuple[bool, str]:
    """Return ``(True, rel_source)`` iff *sender_root* explicitly declares ``is_management_repo: true``."""
    candidates = (MANAGEMENT_AUTHORITY_REL_PATH, *TEAM_DESCRIPTOR_CANDIDATES)
    for rel in candidates:
        data = _read_json_rel_nofollow(sender_root, rel)
        if data is None:
            continue
        val = data.get("is_management_repo")
        if val is True:
            return True, rel
    return False, ""


def _read_receiver_authorized_managers(receiver_root: Path) -> tuple[set[str], str]:
    """Return ``(authorized_manager_slugs, rel_source)`` for *receiver_root* (fail-closed)."""
    # 1. Explicit authorized-managers.txt takes precedence when present.
    if not _has_symlink_component(receiver_root, AUTHORIZED_MANAGERS_REL):
        roster_path = receiver_root / AUTHORIZED_MANAGERS_REL
        if roster_path.is_file():
            raw = _read_regular_nofollow(roster_path, max_bytes=_MAX_DESCRIPTOR_BYTES)
            if raw is None:
                return set(), AUTHORIZED_MANAGERS_REL
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError:
                return set(), AUTHORIZED_MANAGERS_REL
            managers = {
                _normalize_manager_slug(line)
                for line in text.splitlines()
                if line.strip() and not line.strip().startswith("#")
            }
            managers.discard("")
            return managers, AUTHORIZED_MANAGERS_REL

    # 2. Fall back to management-authority.json, then brief descriptors.
    candidates = (MANAGEMENT_AUTHORITY_REL_PATH, *TEAM_DESCRIPTOR_CANDIDATES)
    for rel in candidates:
        data = _read_json_rel_nofollow(receiver_root, rel)
        if data is None:
            continue
        raw_list = data.get("authorized_managers")
        if isinstance(raw_list, list):
            managers = {_normalize_manager_slug(item) for item in raw_list}
            managers.discard("")
            if managers:
                return managers, rel
    return set(), ""


def verify_management_subordinate(
    sender: str,
    receiver: str,
    team_roots: dict[str, Path] | None,
) -> dict[str, Any]:
    """Fail-closed check: is *sender* a management repo authorized over subordinate *receiver*?"""
    if not team_roots:
        return {
            "authorized": False,
            "sender": sender,
            "receiver": receiver,
            "reason": "team_roots unavailable for management-subordinate verification",
        }
    try:
        clean_sender = validate_team_slug(sender, "sender")
        clean_receiver = validate_team_slug(receiver, "receiver")
    except ValueError as exc:
        return {
            "authorized": False,
            "sender": sender,
            "receiver": receiver,
            "reason": str(exc),
        }

    if not _coord_identity.is_routable_sender(clean_sender):
        return {
            "authorized": False,
            "sender": clean_sender,
            "receiver": clean_receiver,
            "reason": f"sender {clean_sender!r} is a non-routable system sender",
        }
    if clean_sender == clean_receiver:
        return {
            "authorized": False,
            "sender": clean_sender,
            "receiver": clean_receiver,
            "reason": "sender and receiver are the same repository; self-spawn refused",
        }

    sender_root = team_roots.get(clean_sender)
    receiver_root = team_roots.get(clean_receiver)
    if sender_root is None or sender_root.is_symlink() or not sender_root.is_dir():
        return {
            "authorized": False,
            "sender": clean_sender,
            "receiver": clean_receiver,
            "reason": f"sender {clean_sender!r} has no valid registered workspace root",
        }
    if receiver_root is None or receiver_root.is_symlink() or not receiver_root.is_dir():
        return {
            "authorized": False,
            "sender": clean_sender,
            "receiver": clean_receiver,
            "reason": f"receiver {clean_receiver!r} has no valid registered workspace root",
        }

    is_mgmt, sender_source = _check_sender_is_management_repo(sender_root)
    if not is_mgmt:
        return {
            "authorized": False,
            "sender": clean_sender,
            "receiver": clean_receiver,
            "reason": f"sender {clean_sender!r} is not declared as a management repository (is_management_repo != true)",
        }

    managers, receiver_source = _read_receiver_authorized_managers(receiver_root)
    if not managers or clean_sender.lower() not in managers:
        return {
            "authorized": False,
            "sender": clean_sender,
            "receiver": clean_receiver,
            "sender_source": sender_source,
            "receiver_source": receiver_source,
            "reason": (
                f"receiver {clean_receiver!r} does not list {clean_sender!r} in authorized_managers"
            ),
        }

    return {
        "authorized": True,
        "sender": clean_sender,
        "receiver": clean_receiver,
        "sender_source": sender_source,
        "receiver_source": receiver_source,
        "reason": "ok",
    }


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
                raise ValueError(f"forbidden auto-spawn runner flag: {flag}")


def detect_cooled_down_runners(
    bus_dir: Path,
    *,
    now: float | None = None,
    cooldown_seconds: float = DEFAULT_RUNNER_COOLDOWN_SECONDS,
    log_lookback_seconds: float = 300.0,
) -> set[str]:
    """Return runner basenames (e.g. ``'claude'``) recently observed hitting a quota/rate limit."""
    ts = time.time() if now is None else float(now)
    if bus_dir.is_symlink() or not bus_dir.is_dir():
        return set()
    cooldown_path = bus_dir / RUNNER_COOLDOWN_FILENAME
    raw_cd = _read_json_nofollow(cooldown_path) or {}
    active: dict[str, float] = {
        str(k): float(v)
        for k, v in raw_cd.items()
        if isinstance(v, (int, float)) and not isinstance(v, bool) and float(v) > ts
    }
    changed = len(active) != len(raw_cd)

    try:
        entries = sorted(bus_dir.iterdir())
    except OSError:
        entries = []
    for entry in entries:
        if not entry.is_dir() or entry.is_symlink() or entry.name.startswith("."):
            continue
        log_path = entry / AUTO_SPAWN_LOG_FILENAME
        if log_path.is_symlink() or not log_path.is_file():
            continue
        try:
            st = log_path.stat()
        except OSError as exc:
            _LOG.debug("skipping unreadable auto-spawn log %s: %s", log_path, exc)
            continue
        if (ts - st.st_mtime) > log_lookback_seconds:
            continue
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
        try:
            fd = os.open(str(log_path), flags)
            try:
                size = os.fstat(fd).st_size
                if size > 4096:
                    os.lseek(fd, size - 4096, os.SEEK_SET)
                tail = os.read(fd, 4096).decode("utf-8", errors="replace")
            finally:
                os.close(fd)
        except OSError as exc:
            _LOG.debug("skipping unreadable auto-spawn log tail %s: %s", log_path, exc)
            continue
        marker = "auto-spawn-wakeup "
        last_idx = tail.rfind(marker)
        block = tail[last_idx:] if last_idx >= 0 else tail
        if not _QUOTA_LIMIT_RE.search(block):
            continue
        m_run = _LOG_RUNNER_RE.search(block)
        if not m_run:
            continue
        runner_name = Path(m_run.group(1)).name.lower()
        if runner_name and active.get(runner_name, 0.0) <= ts:
            active[runner_name] = ts + cooldown_seconds
            changed = True

    if changed and not cooldown_path.is_symlink():
        try:
            replace_no_follow(cooldown_path, json.dumps(active, sort_keys=True) + "\n", mode=0o600)
        except OSError as exc:
            _LOG.debug("failed to persist auto-spawn cooldown state %s: %s", cooldown_path, exc)
    return set(active.keys())


def resolve_auto_spawn_runner(
    configured: list[str] | None = None,
    *,
    extra_bin_dirs: tuple[str, ...] = _EXTRA_BIN_DIRS,
    skip_runners: set[str] | None = None,
) -> list[str] | None:
    """Resolve a least-privilege headless runner command list, or ``None`` if unavailable."""
    if not configured:
        return None
    _reject_forbidden_flags(configured)

    current = [p for p in os.environ.get("PATH", "").split(os.pathsep) if p]
    extra = [d for d in _expanded_bin_dirs(extra_bin_dirs) if d not in current]
    search_path = os.pathsep.join([*current, *extra])
    skipped = {s.strip().lower() for s in (skip_runners or set()) if s.strip()}

    if len(configured) == 1 and configured[0].strip().lower() == "auto":
        candidates: list[tuple[str, list[str]]] = []
        claude_bin = shutil.which("claude", path=search_path)
        if claude_bin:
            candidates.append(("claude", [claude_bin, "-p", "--allowedTools", CLAUDE_COORD_ALLOWED_TOOLS, "--"]))
        codex_bin = shutil.which("codex", path=search_path)
        if codex_bin:
            codex_cmd = [codex_bin, "exec", "--sandbox", "read-only"]
            for tool in COORD_MCP_TOOLS:
                codex_cmd.extend(["-c", f'mcp_servers.agentteams-coord.tools.{tool}.approval_mode="approve"'])
            candidates.append(("codex", codex_cmd))
        for name, cmd in candidates:
            if name not in skipped:
                return cmd
        return candidates[0][1] if candidates else None

    exe = configured[0].strip()
    if not exe:
        return None
    resolved_exe = exe if os.path.isabs(exe) and os.path.isfile(exe) else shutil.which(exe, path=search_path)
    if not resolved_exe:
        return None
    return [resolved_exe, *configured[1:]]


def _pid_is_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def _ensure_non_symlink_dir(path: Path, label: str, *, must_exist: bool = False) -> None:
    if path.is_symlink():
        raise OSError(errno.ELOOP, f"{label} must not be a symlink", str(path))
    if must_exist and not path.is_dir():
        raise FileNotFoundError(f"{label} does not exist: {path}")


def _read_json_nofollow(path: Path) -> dict[str, Any] | None:
    raw = _read_regular_nofollow(path, max_bytes=_MAX_STATE_BYTES)
    if raw is None:
        return None
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _build_child_env(team: str, sender: str, to_agent: str, msg_id: str) -> dict[str, str]:
    env = {
        k: v
        for k, v in os.environ.items()
        if k != "CLAUDECODE" and not k.startswith("ANTIGRAVITY_")
    }
    current_path = [p for p in env.get("PATH", "").split(os.pathsep) if p]
    for d in _expanded_bin_dirs(_EXTRA_BIN_DIRS):
        if d not in current_path:
            current_path.append(d)
    env["PATH"] = os.pathsep.join(current_path)
    env["AGENTTEAMS_COORD_TEAM"] = team
    env["AGENTTEAMS_COORD_SENDER"] = sender
    env["AGENTTEAMS_COORD_MSG_ID"] = msg_id
    env["AGENTTEAMS_COORD_AUTO_SPAWN"] = "1"
    if to_agent.strip():
        env["AGENTTEAMS_COORD_TO_AGENT"] = to_agent.strip()
        env["AGENTTEAMS_AGENT_ID"] = to_agent.strip()
    return env


def spawn_subordinate_agent(
    bus_dir: Path,
    *,
    team: str,
    sender: str,
    workspace_root: Path,
    msg_id: str,
    prompt: str,
    runner_cmd: list[str],
    to_agent: str = "",
    dry_run: bool = False,
    max_concurrent: int = DEFAULT_AUTO_SPAWN_MAX_CONCURRENT,
    popen_fn: Callable[..., Any] | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """Spawn a detached, least-privilege subordinate agent in *workspace_root*."""
    team_slug = validate_team_slug(team, "team")
    sender_slug = validate_team_slug(sender, "sender")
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

    lock_path = team_dir / AUTO_SPAWN_LOCK_FILENAME
    active_path = bus_dir / AUTO_SPAWN_ACTIVE_FILENAME
    log_path = team_dir / AUTO_SPAWN_LOG_FILENAME
    if log_path.is_symlink():
        raise OSError(errno.ELOOP, "auto-spawn log file must not be a symlink", str(log_path))

    lock_data = _read_json_nofollow(lock_path)
    if lock_data is not None:
        existing_pid = lock_data.get("pid")
        if not isinstance(existing_pid, bool) and isinstance(existing_pid, int) and _pid_is_alive(existing_pid):
            return {
                "team": team_slug,
                "sender": sender_slug,
                "action": "auto-spawn-worker-busy",
                "message_id": msg_id,
                "woken": False,
                "pid": existing_pid,
            }

    raw_active = _read_json_nofollow(active_path) or {}
    alive_workers: dict[str, dict[str, Any]] = {
        str(k): v
        for k, v in raw_active.items()
        if isinstance(v, dict)
        and not isinstance(v.get("pid"), bool)
        and isinstance(v.get("pid"), int)
        and _pid_is_alive(v["pid"])
    }
    if len(alive_workers) >= max_concurrent:
        return {
            "team": team_slug,
            "sender": sender_slug,
            "action": "auto-spawn-concurrency-cap",
            "message_id": msg_id,
            "woken": False,
            "active_count": len(alive_workers),
            "max_concurrent": max_concurrent,
        }

    argv = [*runner_cmd, prompt]
    if dry_run:
        return {
            "team": team_slug,
            "sender": sender_slug,
            "action": "auto-spawn-wakeup",
            "message_id": msg_id,
            "woken": False,
            "dry_run": True,
            "runner": runner_cmd[0],
            "cwd": str(workspace_root),
            "prompt": prompt,
        }

    team_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    _ensure_non_symlink_dir(bus_dir, "bus_dir", must_exist=True)
    _ensure_non_symlink_dir(team_dir, "team_dir", must_exist=True)

    ts = time.time() if now is None else float(now)
    env = _build_child_env(team_slug, sender_slug, to_agent, msg_id)
    log_flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0)
    log_fd = os.open(str(log_path), log_flags, 0o600)
    try:
        if not stat.S_ISREG(os.fstat(log_fd).st_mode):
            raise OSError(errno.EINVAL, "auto-spawn log file is not a regular file", str(log_path))
        if os.name == "posix":
            os.fchmod(log_fd, 0o600)
    except OSError:
        os.close(log_fd)
        raise

    spawn = popen_fn or subprocess.Popen
    with os.fdopen(log_fd, "a", encoding="utf-8") as log_file:
        log_file.write(
            f"[{ts:.3f}] auto-spawn-wakeup sender={sender_slug} team={team_slug} "
            f"msg_id={msg_id} runner={runner_cmd[0]}\n"
        )
        log_file.flush()
        proc = spawn(
            argv,
            cwd=str(workspace_root),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=log_file,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )

    record = {
        "pid": proc.pid,
        "team": team_slug,
        "sender": sender_slug,
        "msg_id": msg_id,
        "started_at": ts,
    }
    replace_no_follow(lock_path, json.dumps(record, sort_keys=True) + "\n", mode=0o600)
    alive_workers[team_slug] = record
    replace_no_follow(active_path, json.dumps(alive_workers, sort_keys=True) + "\n", mode=0o600)

    return {
        "team": team_slug,
        "sender": sender_slug,
        "action": "auto-spawn-wakeup",
        "message_id": msg_id,
        "woken": True,
        "pid": proc.pid,
        "runner": runner_cmd[0],
        "cwd": str(workspace_root),
        "log_path": str(log_path),
        "prompt": prompt,
    }


def try_auto_spawn(
    bus_dir: Path,
    *,
    team: str,
    sender: str,
    team_roots: dict[str, Path] | None,
    workspace_root: Path | None,
    msg_id: str,
    to_agent: str,
    prompt: str,
    dry_run: bool,
    auto_spawn_runner: list[str] | None,
    auto_spawn_max_concurrent: int,
    auto_spawn_popen: Callable[..., Any] | None,
    reason: str,
    http_status: int = 0,
    now: float,
    on_woken: Callable[[], None] | None = None,
) -> dict[str, Any] | None:
    """Attempt fail-closed management-to-subordinate auto-spawn; return None when not configured."""
    if not auto_spawn_runner or workspace_root is None:
        return None
    auth = verify_management_subordinate(sender, team, team_roots)
    if not auth["authorized"]:
        return {
            "team": team,
            "sender": sender,
            "action": "auto-spawn-denied",
            "message_id": msg_id,
            "woken": False,
            "reason": auth["reason"],
            "spawn_trigger": reason,
            **({"http_status": http_status} if http_status else {}),
        }
    cooled = detect_cooled_down_runners(bus_dir, now=now)
    resolved_cmd = resolve_auto_spawn_runner(auto_spawn_runner, skip_runners=cooled)
    if not resolved_cmd:
        return {
            "team": team,
            "sender": sender,
            "action": "auto-spawn-error",
            "message_id": msg_id,
            "woken": False,
            "reason": "no auto-spawn runner executable found",
            "spawn_trigger": reason,
            **({"http_status": http_status} if http_status else {}),
        }
    sp = spawn_subordinate_agent(
        bus_dir,
        team=team,
        sender=auth["sender"],
        workspace_root=workspace_root,
        msg_id=msg_id,
        prompt=prompt,
        runner_cmd=resolved_cmd,
        to_agent=to_agent,
        dry_run=dry_run,
        max_concurrent=auto_spawn_max_concurrent,
        popen_fn=auto_spawn_popen,
        now=now,
    )
    if sp.get("woken") and on_woken is not None:
        on_woken()
    return {
        **sp,
        "spawn_trigger": reason,
        "sender_source": auth.get("sender_source", ""),
        "receiver_source": auth.get("receiver_source", ""),
        **({"http_status": http_status} if http_status else {}),
    }
