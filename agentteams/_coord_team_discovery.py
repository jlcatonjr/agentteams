"""_coord_team_discovery.py — Unified multi-path ``team_id`` discovery and ``teams.json`` I/O.

Implements R1 (POLA boundary, ADV-2026-12-08-04) and shared ``0o600`` ``O_NOFOLLOW``
``~/.agentteams/teams.json`` helpers for R2/R3/R4/R5:

- Searches descriptor paths in canonical order:
  1. ``<root>/.agentteams/brief.json``
  2. ``<root>/brief.json``
  3. ``<root>/.github/agents/_build-description.json``
- Never infers ``team_id`` from mutable ``.git/config`` remote URLs or directory names.
- Rejects symlinks on every path component and opens files with ``O_NOFOLLOW``.
- Emits a structured ``advisory`` when a descriptor exists without a valid ``team_id``
  so read-only hooks can surface a visible warning instead of silently returning ``{}``.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import stat
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

TEAM_DESCRIPTOR_CANDIDATES: tuple[str, ...] = (
    ".agentteams/brief.json",
    "brief.json",
    ".github/agents/_build-description.json",
)

DEFAULT_TEAMS_FILE_REL = Path(".agentteams") / "teams.json"
_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,120}$")
_MAX_DESCRIPTOR_BYTES = 256 * 1024
_MAX_TEAMS_FILE_BYTES = 512 * 1024


@dataclass(frozen=True)
class TeamDiscoveryResult:
    """Result of multi-path ``team_id`` discovery for a workspace root."""

    team_id: str | None
    source_path: Path | None
    advisory: str | None = None


def validate_team_slug(value: Any, label: str = "team_id") -> str:
    """Validate *value* as a canonical agentteams team slug."""
    if not isinstance(value, str):
        raise ValueError(f"{label} must be a string")
    cleaned = value.strip()
    if not cleaned or ".." in cleaned or not _SLUG_RE.fullmatch(cleaned):
        raise ValueError(
            f"invalid {label} {value!r}: must match ^[a-z0-9][a-z0-9._-]{{0,120}}$ without '..'"
        )
    return cleaned


def _read_regular_nofollow(path: Path, *, max_bytes: int) -> bytes:
    """Read a regular non-symlink file bounded to *max_bytes* using ``O_NOFOLLOW``."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(str(path), flags)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise ValueError(f"{path.name} is not a regular file")
        if st.st_size > max_bytes:
            raise ValueError(f"{path.name} exceeds {max_bytes} byte limit")
        chunks: list[bytes] = []
        total = 0
        while True:
            chunk = os.read(fd, 16384)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise ValueError(f"{path.name} exceeds {max_bytes} byte limit")
            chunks.append(chunk)
        return b"".join(chunks)
    finally:
        os.close(fd)


def _candidate_has_symlink_component(root: Path, rel_path: str) -> bool:
    cursor = root
    for part in Path(rel_path).parts:
        cursor = cursor / part
        if cursor.is_symlink():
            return True
    return False


def discover_team_id(root: Path | None) -> TeamDiscoveryResult:
    """Discover an explicit schema-validated ``team_id`` under *root*.

    Checks ``.agentteams/brief.json`` -> ``brief.json`` ->
    ``.github/agents/_build-description.json``. Never reads ``.git/config``.
    """
    if root is None:
        return TeamDiscoveryResult(team_id=None, source_path=None, advisory=None)

    first_missing: tuple[str, Path, str] | None = None

    for rel in TEAM_DESCRIPTOR_CANDIDATES:
        if _candidate_has_symlink_component(root, rel):
            continue
        candidate = root / rel
        if not candidate.is_file():
            continue
        try:
            raw = _read_regular_nofollow(candidate, max_bytes=_MAX_DESCRIPTOR_BYTES)
            data = json.loads(raw.decode("utf-8"))
        except (OSError, ValueError, UnicodeDecodeError):
            if first_missing is None:
                first_missing = (rel, candidate, "unreadable or invalid JSON")
            continue
        if not isinstance(data, dict):
            if first_missing is None:
                first_missing = (rel, candidate, "not a JSON object")
            continue
        raw_id = data.get("team_id")
        if isinstance(raw_id, str) and raw_id.strip():
            try:
                slug = validate_team_slug(raw_id, "team_id")
                return TeamDiscoveryResult(team_id=slug, source_path=candidate, advisory=None)
            except ValueError:
                if first_missing is None:
                    first_missing = (rel, candidate, f"invalid team_id {raw_id!r}")
                continue
        if first_missing is None:
            first_missing = (rel, candidate, "missing 'team_id' field")

    if first_missing is not None:
        rel, path, reason = first_missing
        advisory = (
            f"[agentteams.coord] Advisory: descriptor {rel} ({reason}); "
            "run `agentteams --enable-coord` or add an explicit 'team_id' field."
        )
        return TeamDiscoveryResult(team_id=None, source_path=path, advisory=advisory)

    return TeamDiscoveryResult(team_id=None, source_path=None, advisory=None)


def find_brief_dict(root: Path | None) -> tuple[Path | None, dict[str, Any] | None]:
    """Return the first readable descriptor ``(path, dict)`` under *root*."""
    if root is None:
        return None, None
    for rel in TEAM_DESCRIPTOR_CANDIDATES:
        if _candidate_has_symlink_component(root, rel):
            continue
        candidate = root / rel
        if not candidate.is_file():
            continue
        try:
            raw = _read_regular_nofollow(candidate, max_bytes=_MAX_DESCRIPTOR_BYTES)
            data = json.loads(raw.decode("utf-8"))
        except (OSError, ValueError, UnicodeDecodeError):
            data = None
        if isinstance(data, dict):
            return candidate, data
    return None, None


def default_teams_file(home_dir: Path | None = None) -> Path:
    """Return ``~/.agentteams/teams.json`` (or under *home_dir*)."""
    base = (home_dir or Path.home()).expanduser()
    return base / DEFAULT_TEAMS_FILE_REL


def load_team_roots_file(
    path: Path,
    *,
    require_mode_0600: bool = True,
) -> dict[str, Path]:
    """Load and validate a ``0o600`` ``O_NOFOLLOW`` ``teams.json`` mapping ``team_id -> Path``."""
    if path.is_symlink():
        raise ValueError(f"refusing symlink for teams_file: {path.name}")
    if path.parent.is_symlink():
        raise ValueError(f"refusing symlink parent directory for teams_file: {path.parent.name}")

    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(str(path), flags)
    except OSError as exc:
        raise ValueError(f"cannot open teams_file {path.name}: {type(exc).__name__}") from None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise ValueError(f"teams_file {path.name} is not a regular file")
        if require_mode_0600 and os.name == "posix":
            perms = stat.S_IMODE(st.st_mode)
            if perms & 0o077:
                raise ValueError(
                    f"teams_file {path.name} has insecure permissions {oct(perms)}; expected 0o600"
                )
        if st.st_size > _MAX_TEAMS_FILE_BYTES:
            raise ValueError(f"teams_file {path.name} exceeds {_MAX_TEAMS_FILE_BYTES} byte limit")
        chunks: list[bytes] = []
        total = 0
        while True:
            chunk = os.read(fd, 16384)
            if not chunk:
                break
            total += len(chunk)
            if total > _MAX_TEAMS_FILE_BYTES:
                raise ValueError(f"teams_file {path.name} exceeds {_MAX_TEAMS_FILE_BYTES} byte limit")
            chunks.append(chunk)
        raw = b"".join(chunks)
    finally:
        os.close(fd)

    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise ValueError(f"teams_file {path.name} is not valid JSON") from None

    # Support either flat {"team": "/path"} or wrapped {"teams": {"team": "/path"}}
    if isinstance(data, dict) and isinstance(data.get("teams"), dict):
        entries = data["teams"]
    elif isinstance(data, dict):
        entries = {k: v for k, v in data.items() if not k.startswith("_")}
    else:
        raise ValueError("teams_file must be a JSON object mapping team_id -> canonical_root_path")

    result: dict[str, Path] = {}
    for raw_team, raw_root in entries.items():
        team = validate_team_slug(raw_team, "team_id")
        if not isinstance(raw_root, str) or not raw_root.strip():
            raise ValueError(f"teams_file entry for {team!r} must be a non-empty path string")
        root_path = Path(raw_root).expanduser()
        if not root_path.is_absolute():
            raise ValueError(f"teams_file entry for {team!r} must be an absolute path")
        result[team] = root_path
    return result


def save_team_roots_file(path: Path, mapping: dict[str, str | Path]) -> Path:
    """Atomically write ``teams.json`` with ``0o600`` permissions and ``O_NOFOLLOW`` checks."""
    if path.parent.is_symlink():
        raise ValueError(f"refusing symlink parent directory: {path.parent}")
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.parent.is_symlink():
        raise ValueError(f"refusing symlink parent directory: {path.parent}")
    if os.name == "posix":
        os.chmod(path.parent, 0o700)
    if path.is_symlink():
        raise ValueError(f"refusing symlink target: {path}")

    normalized: dict[str, str] = {}
    for raw_team, raw_root in sorted(mapping.items()):
        team = validate_team_slug(raw_team, "team_id")
        resolved = Path(raw_root).expanduser().resolve()
        normalized[team] = str(resolved)

    payload = json.dumps({"version": 1, "teams": normalized}, indent=2, sort_keys=True) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=".teams.", suffix=".tmp", dir=str(path.parent))
    try:
        if os.name == "posix":
            os.fchmod(fd, 0o600)
        os.write(fd, payload.encode("utf-8"))
        os.fsync(fd)
    except (OSError, ValueError):
        os.close(fd)
        with contextlib.suppress(OSError):
            os.unlink(tmp_name)
        raise
    os.close(fd)
    if path.is_symlink():
        with contextlib.suppress(OSError):
            os.unlink(tmp_name)
        raise ValueError(f"refusing symlink target: {path}")
    os.replace(tmp_name, str(path))
    if os.name == "posix":
        os.chmod(path, 0o600)
    return path


__all__ = [
    "DEFAULT_TEAMS_FILE_REL",
    "TEAM_DESCRIPTOR_CANDIDATES",
    "TeamDiscoveryResult",
    "default_teams_file",
    "discover_team_id",
    "find_brief_dict",
    "load_team_roots_file",
    "save_team_roots_file",
    "validate_team_slug",
]
