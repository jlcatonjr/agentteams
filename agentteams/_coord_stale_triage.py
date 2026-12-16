"""_coord_stale_triage.py — Stage 1 zero-token deterministic stale-session triage.

Pure-Python inspection across registered teams without LLM tokens:
- Auto-retires stale active threads whose bus queues have no pending messages.
- Optionally archives retired Antigravity conversations via ConversationService.
- Collects aging bus messages, dirty git worktrees, and conflicting open PRs.
- Emits a sorted ``0o600`` ``.stale-digest.json`` for Stage 2/3 escalation.
"""

from __future__ import annotations

import datetime as _dt
import json
import logging
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any, Callable

from agentteams import _coord_bus, _coord_runtime, _coord_threads
from agentteams.atomicio import replace_no_follow

_LOG = logging.getLogger(__name__)

STALE_DIGEST_FILENAME = ".stale-digest.json"
SEVERITY_RANK: dict[str, int] = {"high": 3, "medium": 2, "low": 1}

__all__ = [
    "STALE_DIGEST_FILENAME",
    "SEVERITY_RANK",
    "inspect_repo_git_state",
    "inspect_open_prs",
    "thread_has_pending_bus_messages",
    "archive_antigravity_conversation",
    "run_deterministic_triage",
]


def _parse_ts_epoch(value: Any, fallback: float = 0.0) -> float:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    if isinstance(value, str) and value.strip():
        try:
            dt = _dt.datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
            return (dt if dt.tzinfo else dt.replace(tzinfo=_dt.timezone.utc)).timestamp()
        except ValueError as exc:
            _LOG.debug("unparseable timestamp %r: %s", value, exc)
            return fallback
    return fallback


def _normalize_home_path(path: Path) -> str:
    """Normalize *path* to ``~/...`` when it lives under the user's home directory."""
    home = Path.home()
    try:
        rel = path.relative_to(home)
        return f"~/{rel.as_posix()}" if str(rel) != "." else "~"
    except ValueError as exc:
        _LOG.debug("path %s not directly under home: %s", path, exc)
    try:
        rel = path.resolve().relative_to(home.resolve())
        return f"~/{rel.as_posix()}" if str(rel) != "." else "~"
    except (OSError, ValueError) as exc:
        _LOG.debug("path %s could not be normalized to ~/: %s", path, exc)
        return path.as_posix()


def inspect_repo_git_state(workspace_root: Path, *, timeout: float = 5.0) -> dict[str, Any]:
    """Inspect branch and dirty count of a non-symlink git repository."""
    if workspace_root.is_symlink() or not workspace_root.is_dir():
        return {"is_git": False, "branch": "", "dirty_count": 0, "clean": True, "error": "not a real directory"}
    git_marker = workspace_root / ".git"
    if git_marker.is_symlink() or not git_marker.exists():
        return {"is_git": False, "branch": "", "dirty_count": 0, "clean": True, "error": "not a git repository"}

    root_str = str(workspace_root)
    try:
        rev = subprocess.run(
            ["git", "-C", root_str, "rev-parse", "--abbrev-ref", "HEAD"],
            capture_output=True, text=True, check=False, timeout=timeout,
        )
        status = subprocess.run(
            ["git", "-C", root_str, "status", "--porcelain"],
            capture_output=True, text=True, check=False, timeout=timeout,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        _LOG.debug("git inspection failed for %s: %s", workspace_root, exc)
        return {"is_git": True, "branch": "", "dirty_count": 0, "clean": True, "error": str(exc)}

    errors: list[str] = []
    branch = rev.stdout.strip() if rev.returncode == 0 else ""
    if rev.returncode != 0:
        errors.append(rev.stderr.strip() or f"rev-parse exited {rev.returncode}")
    if status.returncode == 0:
        dirty_count = sum(1 for ln in status.stdout.splitlines() if ln.strip())
    else:
        dirty_count = 0
        errors.append(status.stderr.strip() or f"status exited {status.returncode}")
    return {"is_git": True, "branch": branch, "dirty_count": dirty_count, "clean": dirty_count == 0, "error": "; ".join(errors)}


def inspect_open_prs(workspace_root: Path, *, timeout: float = 8.0) -> list[dict[str, Any]]:
    """Fail-open listing of open GitHub PRs for *workspace_root* via ``gh`` CLI."""
    if workspace_root.is_symlink() or not workspace_root.is_dir() or not shutil.which("gh"):
        return []
    cmd = [
        "gh", "pr", "list", "--state", "open",
        "--json", "number,title,headRefName,mergeable,updatedAt,url", "--limit", "10",
    ]
    try:
        proc = subprocess.run(
            cmd, cwd=str(workspace_root), capture_output=True, text=True, check=False, timeout=timeout,
        )
        if proc.returncode != 0:
            _LOG.debug("gh pr list failed in %s (rc=%d): %s", workspace_root, proc.returncode, proc.stderr.strip())
            return []
        parsed = json.loads(proc.stdout or "[]")
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        _LOG.debug("gh pr list error in %s: %s", workspace_root, exc)
        return []
    return [item for item in parsed if isinstance(item, dict)] if isinstance(parsed, list) else []


def _iter_maildir_bucket(bus_dir: Path, team: str, bucket: str) -> list[tuple[Path, dict[str, Any]]]:
    """Read non-symlink ``*.json`` envelopes from ``<bus_dir>/<team>/<bucket>/``."""
    bdir = bus_dir / team / bucket
    if not bdir.is_dir() or bdir.is_symlink():
        return []
    items: list[tuple[Path, dict[str, Any]]] = []
    for mpath in sorted(bdir.glob("*.json")):
        if mpath.is_symlink():
            continue
        try:
            env = _coord_bus._read_bus_json(mpath)
        except (OSError, ValueError) as exc:
            _LOG.debug("skipping unreadable envelope during stale triage %s: %s", mpath, exc)
            continue
        items.append((mpath, env))
    return items


def thread_has_pending_bus_messages(bus_dir: Path, team: str, thread_key: str) -> bool:
    """Return True if *team* has any non-watchdog envelope in ``new`` or ``cur`` for *thread_key*."""
    clean_key = thread_key.strip()
    if not clean_key:
        return False
    for bucket in ("new", "cur"):
        for _path, env in _iter_maildir_bucket(bus_dir, team, bucket):
            if str(env.get("from") or "") == "coord-watchdog":
                continue
            if _coord_threads.resolve_thread_key(env) == clean_key:
                return True
    return False


def archive_antigravity_conversation(
    bus_dir: Path,
    *,
    team: str,
    conversation_id: str,
    dry_run: bool = True,
    http_post: Callable[..., tuple[int, dict[str, Any]]] | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """Archive an Antigravity conversation via ``ConversationService/UpdateConversation``."""
    if dry_run:
        return {"team": team, "conversation_id": conversation_id, "archived": False, "dry_run": True}

    from agentteams import coord_daemon

    session = coord_daemon.read_active_session(bus_dir, team)
    resolved_ls, resolved_csrf, _proj = _coord_runtime.resolve_wakeup_endpoint(
        bus_dir, team=team, session=session, now=now
    )
    if not resolved_ls:
        return {"team": team, "conversation_id": conversation_id, "archived": False, "reason": "missing ANTIGRAVITY_LS_ADDRESS"}

    headers = {"Content-Type": "application/json", "Connect-Protocol-Version": "1"}
    if resolved_csrf:
        headers["x-antigravity-csrf-token"] = resolved_csrf
    poster = http_post or coord_daemon._default_http_post
    url = f"http://{resolved_ls}/product.v1.ConversationService/UpdateConversation"
    status, _resp = poster(url, headers, {"conversationId": conversation_id, "annotations": {"archived": True}})
    return {"team": team, "conversation_id": conversation_id, "archived": 200 <= int(status) < 300, "http_status": int(status)}


def run_deterministic_triage(
    bus_dir: Path,
    team_roots: dict[str, Path],
    *,
    stale_after_seconds: float = 10800.0,
    auto_retire: bool = True,
    archive_conversations: bool = False,
    check_prs: bool = False,
    dry_run: bool = True,
    write_digest: bool = False,
    http_post: Callable[..., tuple[int, dict[str, Any]]] | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """Run Stage 1 zero-token deterministic triage across *team_roots* and return the digest."""
    current_ts = time.time() if now is None else float(now)
    retired_threads: list[dict[str, Any]] = []
    archived_convs: list[dict[str, Any]] = []
    stalled_items: list[dict[str, Any]] = []

    for team, root in sorted(team_roots.items()):
        workspace_rel = _normalize_home_path(root)
        git_state = inspect_repo_git_state(root)
        branch = str(git_state.get("branch") or "")

        # 1. Stale active threads
        for tkey, entry in sorted(_coord_threads._read_registry(bus_dir, team).items()):
            if entry.get("status") != "active":
                continue
            last_act = max(float(entry.get("last_heartbeat") or 0.0), float(entry.get("created_at") or 0.0))
            if last_act <= 0.0 or (current_ts - last_act) < stale_after_seconds:
                continue
            age_seconds = round(current_ts - last_act, 1)
            conv_id = str(entry.get("conversation_id") or "").strip()
            has_pending = thread_has_pending_bus_messages(bus_dir, team, tkey)
            if not has_pending and auto_retire:
                if not dry_run:
                    _coord_threads.retire_thread_session(
                        bus_dir, team=team, thread_key=tkey, outcome="auto-retired-stale", now=current_ts
                    )
                if archive_conversations and conv_id:
                    archived_convs.append(
                        archive_antigravity_conversation(
                            bus_dir, team=team, conversation_id=conv_id,
                            dry_run=dry_run, http_post=http_post, now=current_ts,
                        )
                    )
                retired_threads.append({
                    "team": team, "thread_key": tkey, "conversation_id": conv_id,
                    "age_seconds": age_seconds, "dry_run": dry_run,
                })
            elif has_pending:
                stalled_items.append({
                    "kind": "active_thread_with_pending", "severity": "medium", "team": team,
                    "thread_key": tkey, "conversation_id": conv_id,
                    "age_seconds": age_seconds, "branch": branch, "workspace_rel": workspace_rel,
                })

        # 2. Aging bus messages in new/ and cur/
        for bucket in ("new", "cur"):
            for path, env in _iter_maildir_bucket(bus_dir, team, bucket):
                if str(env.get("from") or "") == "coord-watchdog":
                    continue
                last_act = max(
                    _parse_ts_epoch(env.get("claimed_at")),
                    _parse_ts_epoch(env.get("last_nack_at")),
                    _parse_ts_epoch(env.get("ts")),
                )
                if last_act <= 0.0 or (current_ts - last_act) < stale_after_seconds:
                    continue
                priority = str(env.get("priority") or "").strip().lower()
                stalled_items.append({
                    "kind": "aging_bus_message",
                    "severity": "high" if priority in ("high", "urgent") else "medium",
                    "team": team,
                    "msg_id": str(env.get("id") or path.stem),
                    "bucket": bucket,
                    "thread_key": _coord_threads.resolve_thread_key(env),
                    "to_agent": str(env.get("to_agent") or "").strip(),
                    "age_seconds": round(current_ts - last_act, 1),
                    "branch": branch,
                    "workspace_rel": workspace_rel,
                })

        # 3. Dirty git worktree
        if int(git_state.get("dirty_count") or 0) > 0:
            stalled_items.append({
                "kind": "dirty_worktree", "severity": "medium", "team": team,
                "branch": branch, "dirty_count": int(git_state["dirty_count"]),
                "age_seconds": 0.0, "workspace_rel": workspace_rel,
            })

        # 4. Conflicting open PRs (opt-in)
        if check_prs:
            for pr in inspect_open_prs(root):
                if str(pr.get("mergeable") or "").upper() != "CONFLICTING":
                    continue
                pr_ts = _parse_ts_epoch(pr.get("updatedAt"))
                pr_age = round(max(0.0, current_ts - pr_ts), 1) if pr_ts > 0.0 else 0.0
                stalled_items.append({
                    "kind": "conflicting_pr", "severity": "high", "team": team,
                    "pr_number": pr.get("number"), "pr_url": str(pr.get("url") or ""),
                    "branch": str(pr.get("headRefName") or branch),
                    "age_seconds": pr_age, "workspace_rel": workspace_rel,
                })

    stalled_items.sort(key=lambda item: (-SEVERITY_RANK[item["severity"]], -item["age_seconds"], item["team"]))
    digest: dict[str, Any] = {
        "generated_at": current_ts,
        "stale_after_seconds": stale_after_seconds,
        "teams_scanned": len(team_roots),
        "retired_threads": retired_threads,
        "retired_count": len(retired_threads),
        "archived_conversations": archived_convs,
        "stalled_count": len(stalled_items),
        "stalled_items": stalled_items,
    }
    if not dry_run or write_digest:
        replace_no_follow(
            bus_dir / STALE_DIGEST_FILENAME,
            json.dumps(digest, indent=2, sort_keys=True) + "\n",
            mode=0o600,
        )
    return digest
