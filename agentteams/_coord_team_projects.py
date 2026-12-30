"""_coord_team_projects.py — Canonical ``~/.agentteams/team-projects.json`` & provisional discovery (v1.7.14 G2)."""

from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import tempfile
import time
import urllib.parse
from pathlib import Path
from typing import Any, Iterator

try:
    import fcntl as _fcntl
except ImportError:
    _fcntl = None  # type: ignore[assignment]

_LOG = logging.getLogger(__name__)

TEAM_PROJECTS_FILENAME = "team-projects.json"
PROJECT_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}\Z")
PROVISIONAL_SOURCE = "workspace-storage-provisional"
VERIFIED_SOURCE = "hook-verified"


@contextlib.contextmanager
def _lock_path(target: Path) -> Iterator[None]:
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock_file = target.with_name(f".{target.name}.lock")
    if lock_file.is_symlink():
        raise ValueError(f"refusing symlinked lockfile: {lock_file}")
    if _fcntl is None:
        yield
        return
    flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(str(lock_file), flags, 0o600)
    try:
        _fcntl.flock(fd, _fcntl.LOCK_EX)
        try:
            yield
        finally:
            _fcntl.flock(fd, _fcntl.LOCK_UN)
    finally:
        os.close(fd)


def _assert_no_symlinks(base_dir: Path, target: Path) -> None:
    cur = base_dir
    if cur.is_symlink():
        raise ValueError(f"refusing symlinked directory: {cur}")
    if target.is_symlink():
        raise ValueError(f"refusing symlink target: {target}")


def _read_json_nofollow(path: Path) -> dict[str, Any] | None:
    if path.is_symlink() or not path.is_file():
        return None
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(str(path), flags)
    except OSError:
        return None
    try:
        raw = os.read(fd, 512 * 1024)
    finally:
        os.close(fd)
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _write_json_atomic_0600(target: Path, payload: dict[str, Any]) -> Path:
    if target.is_symlink():
        raise ValueError(f"refusing symlink target: {target}")
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{target.name}.", suffix=".tmp", dir=str(target.parent))
    tmp_path = Path(tmp_name)
    try:
        if os.name == "posix":
            os.fchmod(fd, 0o600)
        raw = (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8")
        view = memoryview(raw)
        written = 0
        while written < len(view):
            written += os.write(fd, view[written:])
        os.fsync(fd)
    except (OSError, ValueError, TypeError):
        os.close(fd)
        with contextlib.suppress(OSError):
            tmp_path.unlink()
        raise
    os.close(fd)
    os.replace(tmp_path, target)
    return target


def canonical_team_projects_path(bus_dir: Path, team_projects_file: Path | None = None) -> Path:
    """Return canonical ``~/.agentteams/team-projects.json`` (parent of *bus_dir* by default)."""
    if team_projects_file is not None:
        return team_projects_file.expanduser()
    return bus_dir.parent / TEAM_PROJECTS_FILENAME


def _legacy_projects_map(bus_dir: Path) -> dict[str, dict[str, Any]]:
    legacy = bus_dir / TEAM_PROJECTS_FILENAME
    data = _read_json_nofollow(legacy)
    if not isinstance(data, dict):
        return {}
    projects = data.get("projects")
    if not isinstance(projects, dict):
        return {}
    out: dict[str, dict[str, Any]] = {}
    for k, v in projects.items():
        if isinstance(k, str) and isinstance(v, dict):
            pid = str(v.get("project_id") or "").strip()
            if pid and PROJECT_ID_RE.fullmatch(pid):
                out[k.strip()] = dict(v)
    return out


def _load_canonical_with_migration(
    bus_dir: Path,
    *,
    teams_file: Path | None = None,
    team_projects_file: Path | None = None,
) -> tuple[Path, dict[str, Any], bool]:
    """Load canonical ``team-projects.json``, migrating valid legacy ``<bus_dir>/team-projects.json`` once."""
    from agentteams._coord_team_discovery import default_teams_file, load_team_roots_file

    target = canonical_team_projects_path(bus_dir, team_projects_file)
    if bus_dir.is_symlink():
        raise ValueError(f"refusing symlinked bus_dir: {bus_dir}")
    _assert_no_symlinks(target.parent, target)
    existing = _read_json_nofollow(target)
    data: dict[str, Any] = dict(existing) if isinstance(existing, dict) else {}
    migrated = False

    legacy = _legacy_projects_map(bus_dir)
    if legacy:
        team_roots: dict[str, Path] = {}
        tf = (teams_file or default_teams_file()).expanduser()
        if tf.is_file() and not tf.is_symlink():
            with contextlib.suppress(OSError, ValueError):
                team_roots = load_team_roots_file(tf, require_mode_0600=False)
        known_pids = {
            str(v.get("project_id") or "").strip(): k
            for k, v in data.items()
            if isinstance(v, dict) and str(v.get("project_id") or "").strip()
        }
        for team_key, leg_entry in legacy.items():
            if team_key in data:
                continue
            pid = str(leg_entry.get("project_id") or "").strip()
            if not pid or not PROJECT_ID_RE.fullmatch(pid):
                continue
            if pid in known_pids and known_pids[pid] != team_key:
                continue
            row: dict[str, Any] = {"project_id": pid}
            ws_root = team_roots.get(team_key)
            if ws_root is not None:
                with contextlib.suppress(OSError):
                    row["workspace_root"] = str(ws_root.expanduser().resolve())
            if "updated_at" in leg_entry:
                row["updated_at"] = leg_entry["updated_at"]
            data[team_key] = row
            known_pids[pid] = team_key
            migrated = True
    return target, data, migrated


def record_team_project(
    bus_dir: Path,
    *,
    team: str,
    project_id: str,
    workspace_root: Path | None = None,
    teams_file: Path | None = None,
    team_projects_file: Path | None = None,
    source: str = "",
    now: float | None = None,
) -> Path | None:
    """Persist *project_id* for *team* in canonical ``0o600`` ``~/.agentteams/team-projects.json``."""
    from agentteams._coord_team_discovery import default_teams_file, load_team_roots_file

    team_key = team.strip()
    proj_id = project_id.strip()
    if not team_key or not proj_id or proj_id.lower() == "outside-of-project":
        return None
    if not PROJECT_ID_RE.fullmatch(proj_id):
        return None

    target = canonical_team_projects_path(bus_dir, team_projects_file)
    if bus_dir.is_symlink():
        raise ValueError(f"refusing symlinked bus_dir: {bus_dir}")
    _assert_no_symlinks(target.parent, target)
    with _lock_path(target):
        _, data, _ = _load_canonical_with_migration(
            bus_dir, teams_file=teams_file, team_projects_file=target
        )
        for other_team, other_entry in data.items():
            if other_team != team_key and isinstance(other_entry, dict):
                if str(other_entry.get("project_id") or "").strip() == proj_id:
                    return None
        prev_entry = data.get(team_key) if isinstance(data.get(team_key), dict) else {}
        ws_str = ""
        if workspace_root is not None:
            with contextlib.suppress(OSError):
                ws_str = str(workspace_root.expanduser().resolve())
        elif isinstance(prev_entry, dict) and prev_entry.get("workspace_root"):
            ws_str = str(prev_entry["workspace_root"])
        else:
            tf = (teams_file or default_teams_file()).expanduser()
            if tf.is_file() and not tf.is_symlink():
                with contextlib.suppress(OSError, ValueError):
                    roots = load_team_roots_file(tf, require_mode_0600=False)
                    if team_key in roots:
                        ws_str = str(roots[team_key].expanduser().resolve())

        entry: dict[str, Any] = {
            "project_id": proj_id,
            "updated_at": time.time() if now is None else float(now),
        }
        if ws_str:
            entry["workspace_root"] = ws_str
        if source:
            entry["source"] = source
        data[team_key] = entry
        return _write_json_atomic_0600(target, data)


def read_team_project(
    bus_dir: Path,
    *,
    team: str,
    team_projects_file: Path | None = None,
) -> str:
    """Safely read ``project_id`` for *team* from canonical ``team-projects.json`` (with legacy fallback)."""
    team_key = team.strip()
    if not team_key or bus_dir.is_symlink():
        return ""
    target = canonical_team_projects_path(bus_dir, team_projects_file)
    data = _read_json_nofollow(target)
    if isinstance(data, dict):
        entry = data.get(team_key)
        if isinstance(entry, dict):
            pid = str(entry.get("project_id") or "").strip()
            if pid and PROJECT_ID_RE.fullmatch(pid):
                return pid
        projects = data.get("projects")
        if isinstance(projects, dict):
            entry = projects.get(team_key)
            if isinstance(entry, dict):
                pid = str(entry.get("project_id") or "").strip()
                if pid and PROJECT_ID_RE.fullmatch(pid):
                    return pid
    legacy_entry = _legacy_projects_map(bus_dir).get(team_key)
    if isinstance(legacy_entry, dict):
        return str(legacy_entry.get("project_id") or "").strip()
    return ""


def upsert_verified_team_project(
    bus_dir: Path,
    *,
    team: str,
    workspace_root: Path,
    project_id: str | None = None,
    teams_file: Path | None = None,
    team_projects_file: Path | None = None,
) -> Path | None:
    """Auto-upsert verified ``(team -> {project_id, workspace_root})`` into ``~/.agentteams/team-projects.json``."""
    from agentteams._coord_team_discovery import default_teams_file, load_team_roots_file

    team_key = team.strip()
    proj_id = (project_id if project_id is not None else os.environ.get("ANTIGRAVITY_PROJECT_ID", "")).strip()
    if not team_key or not proj_id or proj_id.lower() == "outside-of-project":
        return None
    if not PROJECT_ID_RE.fullmatch(proj_id):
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

    target = canonical_team_projects_path(bus_dir, team_projects_file)
    if bus_dir.is_symlink():
        raise ValueError(f"refusing symlinked bus_dir: {bus_dir}")
    _assert_no_symlinks(target.parent, target)
    with _lock_path(target):
        _, data, migrated = _load_canonical_with_migration(
            bus_dir, teams_file=tf, team_projects_file=target
        )
        for other_team, other_entry in data.items():
            if other_team == team_key or not isinstance(other_entry, dict):
                continue
            if str(other_entry.get("project_id") or "").strip() == proj_id:
                _LOG.warning(
                    "upsert_verified_team_project: refusing duplicate project_id %r for %s (already owned by %s)",
                    proj_id, team_key, other_team,
                )
                return None
        desired = {"project_id": proj_id, "workspace_root": str(resolved_ws), "source": VERIFIED_SOURCE}
        existing_entry = data.get(team_key)
        if (
            isinstance(existing_entry, dict)
            and existing_entry.get("project_id") == proj_id
            and existing_entry.get("workspace_root") == str(resolved_ws)
            and existing_entry.get("source") != PROVISIONAL_SOURCE
            and not migrated
        ):
            return target
        data[team_key] = desired
        return _write_json_atomic_0600(target, data)


def _default_workspace_storage_dirs(home_dir: Path) -> tuple[Path, ...]:
    return (
        home_dir / "Library" / "Application Support" / "Antigravity" / "User" / "workspaceStorage",
        home_dir / "Library" / "Application Support" / "antigravity" / "User" / "workspaceStorage",
        home_dir / ".config" / "Antigravity" / "User" / "workspaceStorage",
        home_dir / ".config" / "antigravity" / "User" / "workspaceStorage",
    )


def _is_linked_worktree(ws_path: Path) -> bool:
    dot_git = ws_path / ".git"
    return dot_git.is_symlink() or dot_git.is_file()


def _parse_file_uri_path(folder_uri: str) -> Path | None:
    if not folder_uri.startswith("file://"):
        return None
    parsed = urllib.parse.urlsplit(folder_uri)
    if parsed.scheme != "file" or parsed.netloc not in ("", "localhost"):
        return None
    raw_path = urllib.parse.unquote(parsed.path)
    if not raw_path or raw_path.endswith(".code-workspace"):
        return None
    return Path(raw_path)


def discover_provisional_team_projects(
    bus_dir: Path,
    *,
    home_dir: Path | None = None,
    teams_file: Path | None = None,
    team_projects_file: Path | None = None,
    workspace_storage_dirs: tuple[Path, ...] | list[Path] | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Read-only Antigravity workspace-storage discovery enforcing strict I2 1:1 exact guards."""
    from agentteams._coord_team_discovery import default_teams_file, load_team_roots_file

    base_home = (home_dir or Path.home()).expanduser()
    tf = (teams_file or default_teams_file()).expanduser()
    if tf.is_symlink() or not tf.is_file():
        return {"discovered": {}, "skipped": [], "written": False}
    try:
        team_roots = load_team_roots_file(tf, require_mode_0600=False)
    except (OSError, ValueError):
        return {"discovered": {}, "skipped": [], "written": False}

    roots_by_realpath: dict[str, list[str]] = {}
    for t_slug, r_path in team_roots.items():
        if r_path.is_symlink():
            continue
        try:
            real_r = os.path.realpath(r_path)
        except OSError as exc:
            _LOG.debug("skipping unresolvable team root %s: %s", t_slug, exc)
            continue
        roots_by_realpath.setdefault(real_r, []).append(t_slug)

    storage_dirs = tuple(workspace_storage_dirs) if workspace_storage_dirs is not None else _default_workspace_storage_dirs(base_home)
    candidates_by_team: dict[str, set[str]] = {}
    candidates_by_pid: dict[str, set[str]] = {}
    skipped: list[dict[str, str]] = []

    for sdir in storage_dirs:
        if sdir.is_symlink() or not sdir.is_dir():
            continue
        for entry_dir in sorted(sdir.iterdir()):
            if entry_dir.is_symlink() or not entry_dir.is_dir():
                continue
            wj = entry_dir / "workspace.json"
            wdata = _read_json_nofollow(wj)
            if not isinstance(wdata, dict):
                continue
            if "configuration" in wdata:
                skipped.append({"entry": entry_dir.name, "reason": "multi-root-workspace-refused"})
                continue
            folder = wdata.get("folder")
            if not isinstance(folder, str):
                continue
            folder_path = _parse_file_uri_path(folder)
            if folder_path is None or folder_path.is_symlink() or not folder_path.is_dir():
                continue
            if _is_linked_worktree(folder_path):
                skipped.append({"entry": entry_dir.name, "reason": "linked-worktree-refused"})
                continue
            try:
                real_ws = os.path.realpath(folder_path)
            except OSError as exc:
                _LOG.debug("skipping unresolvable workspace folder %s: %s", entry_dir.name, exc)
                continue
            matched_teams = roots_by_realpath.get(real_ws)
            if not matched_teams or len(matched_teams) != 1:
                if matched_teams and len(matched_teams) > 1:
                    skipped.append({"entry": entry_dir.name, "reason": "ambiguous-team-root"})
                continue
            team_slug = matched_teams[0]
            raw_pid = str(wdata.get("project_id") or wdata.get("projectId") or entry_dir.name).strip()
            if not raw_pid or raw_pid.lower() == "outside-of-project" or not PROJECT_ID_RE.fullmatch(raw_pid):
                skipped.append({"entry": entry_dir.name, "reason": "invalid-project-id"})
                continue
            candidates_by_team.setdefault(team_slug, set()).add(raw_pid)
            candidates_by_pid.setdefault(raw_pid, set()).add(team_slug)

    target = canonical_team_projects_path(bus_dir, team_projects_file)
    if bus_dir.is_symlink():
        raise ValueError(f"refusing symlinked bus_dir: {bus_dir}")
    _assert_no_symlinks(target.parent, target)
    discovered: dict[str, str] = {}
    written = False
    with _lock_path(target):
        _, data, migrated = _load_canonical_with_migration(
            bus_dir, teams_file=tf, team_projects_file=target
        )
        existing_pids = {
            str(v.get("project_id") or "").strip(): k
            for k, v in data.items()
            if isinstance(v, dict) and str(v.get("project_id") or "").strip()
        }
        changed = migrated
        for team_slug, pids in sorted(candidates_by_team.items()):
            if len(pids) != 1:
                skipped.append({"team": team_slug, "reason": "ambiguous-multiple-project-ids"})
                continue
            pid = next(iter(pids))
            if len(candidates_by_pid.get(pid, set())) != 1:
                skipped.append({"team": team_slug, "reason": "duplicate-project-id-across-teams"})
                continue
            if pid in existing_pids and existing_pids[pid] != team_slug:
                skipped.append({"team": team_slug, "reason": "project-id-owned-by-other-team"})
                continue
            cur = data.get(team_slug)
            if isinstance(cur, dict) and cur.get("project_id") and cur.get("source") != PROVISIONAL_SOURCE:
                continue
            real_ws = os.path.realpath(team_roots[team_slug])
            desired = {"project_id": pid, "workspace_root": real_ws, "source": PROVISIONAL_SOURCE}
            if data.get(team_slug) != desired:
                data[team_slug] = desired
                changed = True
            discovered[team_slug] = pid
        if changed and not dry_run:
            _write_json_atomic_0600(target, data)
            written = True

    return {"discovered": discovered, "skipped": skipped, "written": written}


__all__ = [
    "PROJECT_ID_RE",
    "PROVISIONAL_SOURCE",
    "TEAM_PROJECTS_FILENAME",
    "VERIFIED_SOURCE",
    "canonical_team_projects_path",
    "discover_provisional_team_projects",
    "read_team_project",
    "record_team_project",
    "upsert_verified_team_project",
]
