"""retire_handoff_sidecar.py: ``--update`` removes the ``runtime-handoffs.json`` an adapter no longer emits.

claude, copilot-cli and antigravity stopped emitting ``references/runtime-handoffs.json`` (delivery mode ``none``, see
:mod:`agentteams.handoff_sidecar`). The copy an earlier version wrote is deleted only when it is provably the generated
one: the previous build log belongs to the same framework and records the file, the bytes still match the recorded
hash, the file names that framework, it is a plain file opened without following a link, no folder from ``references/``
up to the agents dir's parent is a symlink (higher folders are not checked, and ``--output`` was resolved before), no
frozen surface owns it, and no other installed surface writes or reads the same path. It must also have a byte-identical copy in the backup this very
run made, so ``--no-backup`` keeps it. Every other file is kept, with a notice.

A build log records a sidecar only when that run wrote it or found it byte-identical to its own render, so a matching
hash means generated content, never an operator's edit.
"""

from __future__ import annotations

import hashlib
import json
import os
import stat
import sys
from pathlib import Path
from typing import Any

from agentteams.backup import _backup_rel
from agentteams.cli.frozen_render import drop_frozen
from agentteams.cli.post_build import project_root_of
from agentteams.frameworks._agents_md_ownership import symlink_on_path
from agentteams.frameworks.base import FrameworkAdapter
from agentteams.handoff_sidecar import SIDECAR_REL, other_surface_using

_NAME = Path(SIDECAR_REL).name


def _read_plain(dir_fd: int, name: str = _NAME) -> tuple[bytes, os.stat_result]:
    """Read *name* (the sidecar, or its backup copy) inside an opened directory without following a link.

    Raises:
        OSError: It is a symlink, not a regular file, or unreadable.
    """
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dir_fd)
    with os.fdopen(fd, "rb") as fh:
        info = os.fstat(fh.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise OSError("not a regular file")
        return fh.read(), info


def _names_framework(data: bytes, framework: str) -> bool:
    """True when the sidecar's JSON says *framework* wrote it."""
    try:
        payload = json.loads(data)
    except ValueError:
        return False
    return isinstance(payload, dict) and payload.get("framework") == framework


def _unsafe_path(manifest: dict[str, Any], output_dir: Path) -> str:
    """Why the sidecar's location rules out a deletion, or ``""``."""
    path = output_dir / SIDECAR_REL
    linked = symlink_on_path(path, output_dir.parent.parent)
    if linked is not None:
        return f"{linked} is a symlink"
    if not drop_frozen(manifest, [(SIDECAR_REL, "")], output_dir, quiet=True):
        return "a frozen surface owns it"
    root = project_root_of(manifest, output_dir) or output_dir.parent.parent
    other = other_surface_using(path, root, output_dir)
    return f"the installed {other} team uses the same path" if other else ""


def _unverified_copy(
    data: bytes, source: os.stat_result, output_dir: Path, backup_path: Path | None,
) -> str:
    """Why this run's backup does not hold a separate, byte-identical copy of the sidecar, or ``""``."""
    if backup_path is None:
        return "this run made no backup of it"
    root = output_dir.resolve()
    copy = backup_path / _backup_rel(root / SIDECAR_REL, root)
    linked = symlink_on_path(copy, root)
    if linked is not None:
        return f"its backup copy is not a plain file ({linked} is a symlink)"
    try:
        dir_fd = os.open(copy.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            saved, info = _read_plain(dir_fd, copy.name)
        finally:
            os.close(dir_fd)
    except OSError as exc:
        return f"its copy in this run's backup is missing or unreadable ({exc.strerror or exc})"
    if (info.st_dev, info.st_ino) == (source.st_dev, source.st_ino):
        return "its copy in this run's backup is the same file, not a copy"
    return "" if saved == data else "its copy in this run's backup differs from it"


def _retire(
    framework: str, manifest: dict[str, Any], output_dir: Path, old_log: dict[str, Any], *,
    delete: bool, backup_path: Path | None = None,
) -> str:
    """Check every condition and, with *delete*, verify the copy in *backup_path* and remove the file.

    Returns:
        ``""`` when the file may be (or was) deleted, else why it is kept.

    Raises:
        OSError: The file or its directory cannot be opened safely, or the unlink failed.
    """
    reason = _unsafe_path(manifest, output_dir)
    if reason:
        return reason
    hashes = old_log.get("file_hashes")
    recorded = hashes.get(SIDECAR_REL) if isinstance(hashes, dict) else None
    if old_log.get("framework") != framework or not isinstance(recorded, str) or not recorded:
        return f"the previous build log does not record it as a {framework} output"
    if os.unlink not in os.supports_dir_fd:  # Windows
        return "this platform cannot check it safely"
    dir_fd = os.open((output_dir / SIDECAR_REL).parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        data, info = _read_plain(dir_fd)
        if hashlib.sha256(data).hexdigest()[:16] != recorded:
            return "it was modified after agentteams wrote it"
        if not _names_framework(data, framework):
            return f"it does not say that {framework} generated it"
        if delete:
            reason = _unverified_copy(data, info, output_dir, backup_path)
            if reason:
                return reason
            now = os.stat(_NAME, dir_fd=dir_fd, follow_symlinks=False)
            if any(getattr(now, f) != getattr(info, f) for f in ("st_dev", "st_ino", "st_size", "st_mtime_ns")):
                return "it changed while it was being checked"
            os.unlink(_NAME, dir_fd=dir_fd)
    finally:
        os.close(dir_fd)
    return ""


def _applies(adapter: FrameworkAdapter, output_dir: Path) -> bool:
    """True when the adapter delivers no handoffs and something exists at its old sidecar path."""
    return adapter.handoff_delivery_mode() == "none" and os.path.lexists(output_dir / SIDECAR_REL)


def backup_paths(
    adapter: FrameworkAdapter, manifest: dict[str, Any], output_dir: Path, old_log: dict[str, Any],
) -> list[str]:
    """Return the sidecar path when this ``--update`` will delete it, so the pre-update backup keeps a copy.

    Args:
        adapter: The framework adapter being updated.
        manifest: The team manifest.
        output_dir: The agents directory.
        old_log: The previous build log (``{}`` when there is none).

    Returns:
        ``[SIDECAR_REL]`` or ``[]``.

    Raises:
        Nothing.
    """
    if not _applies(adapter, output_dir):
        return []
    try:
        return [] if _retire(adapter.framework_id, manifest, output_dir, old_log, delete=False) else [SIDECAR_REL]
    except OSError:
        return []


def retire_handoff_sidecar(
    adapter: FrameworkAdapter, manifest: dict[str, Any], output_dir: Path, old_log: dict[str, Any], result: Any,
    *, backup_path: Path | None, no_backup: bool = False,
) -> bool:
    """Delete the retired ``references/runtime-handoffs.json`` on ``--update`` if it is unmodified and backed up, else say why not.

    Args:
        adapter: The framework adapter being updated; nothing happens unless its delivery mode is ``none``.
        manifest: The team manifest (``frozen_surfaces``, ``existing_project_path``).
        output_dir: The agents directory.
        old_log: The build log read before this update wrote anything (``{}`` when there is none).
        result: The update's ``EmitResult``; a dry run only reports, and a failed update changes nothing.
        backup_path: The backup this run made, or ``None``; without a verified copy in it the file is kept.
        no_backup: ``--no-backup`` was given: the file is kept, and a dry run says so.

    Returns:
        True when the file was deleted, or would be in a dry run.

    Raises:
        Nothing.
    """
    if not _applies(adapter, output_dir) or not (result.dry_run or result.success):
        return False
    path = output_dir / SIDECAR_REL
    try:
        kept = _retire(adapter.framework_id, manifest, output_dir, old_log,
                       delete=not result.dry_run and not no_backup, backup_path=backup_path)
        if not kept and no_backup:
            kept = ("--no-backup was given, and it is deleted only when this run's backup holds a copy. This run's "
                    "build log no longer records it, so later updates keep it too")
    except OSError as exc:
        kept = f"it could not be checked or removed safely ({exc.strerror or exc})"
    if kept:
        print(f"  ⚠  {path} kept: {kept}. {adapter.framework_id} teams no longer emit or read this file; delete it "
              "by hand if you do not need it.", file=sys.stderr)
        return False
    if result.dry_run:
        print(f"[DRY RUN] REMOVE (retired handoff sidecar, unmodified) {path}")
    else:
        print(f"  ✓  Removed {path}: {adapter.framework_id} teams no longer emit it, and it was unmodified. "
              f"A verified copy is in {backup_path}.")
    return True
