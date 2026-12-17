"""orphan_fences.py — find and prune orphaned co-owner fences in the shared repo-root ``AGENTS.md``.

Grok, Antigravity and Codex each keep one fenced block (``grok_runtime``, ``antigravity_runtime``,
``codex_write_policy``) in an ``AGENTS.md`` another target owns, and the owner's re-render carries every such block
over. When the framework that wrote one is no longer rendered in the project, nothing refreshes or removes it.

* :func:`rendered_frameworks` gathers the facts (sync pin, build logs, agents and top-level dirs) and the pinned
  ``rendered_from_evidence`` decides, fail-closed: any trace makes a framework rendered.
* :func:`doctor_lines` is the ``--doctor`` "Shared AGENTS.md" WARN.
* :func:`run_prune_orphan_fences` is ``--prune-orphan-fences FENCE_ID ...``: it removes only named, orphaned,
  well-formed fences, backs the file up first (``backup.backup_output_dir``), prints a unified diff, and honours
  ``--dry-run``. Anything unexpected is refused with exit 1 and nothing written.

Every decision (orphan status, the rendered-evidence rule, whether a removal is allowed, the ``codex_write_policy``
hand-removal-only rule) lives in the integrity-pinned ``frameworks/_agents_md_ownership.py``; this module only does I/O.
"""

from __future__ import annotations

import difflib
import os
import stat
import sys
from pathlib import Path

from agentteams.frameworks._agents_md_ownership import (
    FRAMEWORK_TRACE_PATHS,
    HAND_REMOVAL_ONLY_FENCE_IDS,
    orphaned_co_owner_fences,
    remove_co_owner_fence,
    rendered_from_evidence,
)

from agentteams.atomicio import read_regular_nofollow, replace_no_follow

PRUNE_FLAG = "--prune-orphan-fences"
_MAX_BYTES = 4 * 1024 * 1024  # an AGENTS.md larger than this is not one agentteams wrote fences into


def _pin_frameworks(root: Path) -> frozenset[str] | None:
    """The pin's frameworks, or None when the pin is absent, not a regular file, or unreadable."""
    from agentteams.sync_pin import pin_path, read_pin

    try:
        if not stat.S_ISREG(pin_path(root).lstat().st_mode):
            return None
        pin = read_pin(root)
    except (OSError, ValueError):
        return None
    if not pin:
        return None
    return frozenset({str(pin.get("pinned_framework"))} | {str(fw) for fw in pin.get("frameworks") or []})


def _manifest_frameworks(root: Path) -> frozenset[str]:
    """Framework ids recorded by any registered framework's ``references/build-log.json`` (unreadable ones skipped
    as evidence of nothing; their dir is already a path trace)."""
    import json

    from agentteams.frameworks.registry import FRAMEWORK_IDS
    from agentteams.multi_sync import framework_agents_dir

    found: set[str] = set()
    for fw in FRAMEWORK_IDS:
        log = framework_agents_dir(root, fw) / "references" / "build-log.json"
        try:
            doc = json.loads(read_regular_nofollow(log, _MAX_BYTES).decode("utf-8"))
        except (OSError, ValueError):
            doc = None
        if isinstance(doc, dict) and isinstance(doc.get("framework"), str):
            found.add(doc["framework"])
    return frozenset(found)


def rendered_frameworks(root: Path) -> frozenset[str]:
    """Return the framework ids the project at *root* renders, fail-closed.

    Gathers the facts (sync pin, build logs, which ``FRAMEWORK_TRACE_PATHS`` exist) and lets the pinned
    :func:`rendered_from_evidence` decide.

    Args:
        root: The project root.

    Returns:
        The rendered framework ids.

    Raises:
        Nothing.
    """
    present = frozenset(rel for rels in FRAMEWORK_TRACE_PATHS.values() for rel in rels
                        if os.path.lexists(root / rel))
    return rendered_from_evidence(pin_frameworks=_pin_frameworks(root), present_paths=present,
                                  manifest_frameworks=_manifest_frameworks(root))


def read_agents_md(path: Path) -> str:
    """Read *path* as a regular, non-symlinked UTF-8 file (also used by ``agents_md_order``).

    Args:
        path: The ``AGENTS.md`` path.

    Returns:
        The text, line endings untouched.

    Raises:
        ValueError: The file is missing, a symlink, not a regular file, unreadable or not UTF-8.
    """
    try:
        st = path.lstat()
    except FileNotFoundError as exc:
        raise ValueError(f"{path} does not exist") from exc
    except OSError as exc:
        raise ValueError(f"{path} cannot be inspected ({exc})") from exc
    if stat.S_ISLNK(st.st_mode):
        raise ValueError(f"{path} is a symlink; refusing to edit it")
    if not stat.S_ISREG(st.st_mode):
        raise ValueError(f"{path} is not a regular file; refusing to edit it")
    try:
        data = read_regular_nofollow(path, _MAX_BYTES)
    except OSError as exc:
        raise ValueError(f"{path} cannot be read ({exc})") from exc
    except ValueError as exc:
        raise ValueError(f"{path}: {exc}; refusing to edit it") from exc
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"{path} is not UTF-8 ({exc.reason}); refusing to edit it") from exc


def doctor_lines(root: Path) -> list[str]:
    """Return the ``--doctor`` WARN lines for orphaned co-owner fences in *root*'s ``AGENTS.md``.

    Args:
        root: The project root.

    Returns:
        One WARN line naming the orphaned fence ids and the cleanup flag; a WARN when the file or the pin cannot be
        read; else nothing. Never a FAIL.

    Raises:
        Nothing.
    """
    path = root / "AGENTS.md"
    if not os.path.lexists(path):
        return []
    try:
        text = read_agents_md(path)
        rendered = rendered_frameworks(root)
    except ValueError as exc:
        return [f"  !  WARN orphaned co-owner fences not checked: {exc}"]
    orphans = orphaned_co_owner_fences(text, rendered)
    prunable = [fid for fid in orphans if fid not in HAND_REMOVAL_ONLY_FENCE_IDS]
    by_hand = [fid for fid in orphans if fid in HAND_REMOVAL_ONLY_FENCE_IDS]
    lines = []
    if prunable:
        lines.append(f"  !  WARN AGENTS.md carries orphaned co-owner fence(s) {', '.join(prunable)}: their framework "
                     f"is no longer rendered here, so they are carried over unrefreshed. Remove them with "
                     f"`agentteams {PRUNE_FLAG} {' '.join(prunable)}` (try --dry-run first).")
    if by_hand:
        lines.append(f"  !  WARN AGENTS.md carries orphaned co-owner fence(s) {', '.join(by_hand)}: no Codex trace is "
                     "left here. If Codex is truly gone, back AGENTS.md up and remove the block by hand.")
    return lines


def _plan(text: str, fence_ids: list[str], rendered: frozenset[str]) -> tuple[str, list[str]]:
    """Return (new text, ids removed). Every refusal is the pinned ``remove_co_owner_fence``'s ValueError."""
    removed: list[str] = []
    new = text
    for fid in dict.fromkeys(fence_ids):
        updated = remove_co_owner_fence(new, fid, rendered)
        if updated != new:
            removed.append(fid)
        new = updated
    return new, removed


def backup_and_replace(root: Path, path: Path, old: str, new: str, *, reason: str) -> Path:
    """Back *path* up, confirm it still holds *old*, then replace it with *new* without following a link.

    Shared by ``--prune-orphan-fences`` and ``--reorder-agents-md``. The file keeps its permission bits, which are
    set on the temp file before the rename.

    Args:
        root: The project root.
        path: The root ``AGENTS.md``.
        old: The text the new one was computed from.
        new: The text to write.
        reason: Recorded with the backup.

    Returns:
        The backup directory.

    Raises:
        ValueError: No backup could be taken, the file changed meanwhile, or the write failed; *path* is untouched.
    """
    from agentteams.backup import backup_output_dir

    try:
        result = backup_output_dir(root, files_to_backup=["AGENTS.md"], reason=reason)
    except OSError as exc:
        raise ValueError(f"backup failed ({exc})") from exc
    if result.backup_path is None or result.files_backed_up < 1:
        raise ValueError("no backup was taken")
    if read_agents_md(path) != old:
        raise ValueError(f"{path} changed while running")
    try:
        replace_no_follow(path, new, mode=stat.S_IMODE(path.lstat().st_mode))
    except OSError as exc:
        raise ValueError(str(exc)) from exc
    return Path(result.backup_path)


def run_prune_orphan_fences(project: str | None, fence_ids: list[str], *, dry_run: bool = False) -> int:
    """``--prune-orphan-fences``: remove the named orphaned co-owner fences from the project's ``AGENTS.md``.

    Args:
        project: The ``--project`` value (else the working directory).
        fence_ids: The fence ids to remove.
        dry_run: Print the diff and write nothing.

    Returns:
        0 on success or when there is nothing to do; 1 on any refusal (nothing written).

    Raises:
        Nothing. A refusal is printed to stderr.
    """
    root = Path(project or ".").resolve()
    path = root / "AGENTS.md"
    try:
        text = read_agents_md(path)
        new, removed = _plan(text, list(fence_ids), rendered_frameworks(root))
    except ValueError as exc:
        print(f"{PRUNE_FLAG}: refused: {exc}", file=sys.stderr)
        return 1
    if not removed:
        print(f"{PRUNE_FLAG}: nothing to do: none of {', '.join(fence_ids)} is in {path}.")
        return 0
    sys.stdout.writelines(difflib.unified_diff(text.splitlines(keepends=True), new.splitlines(keepends=True),
                                               fromfile="a/AGENTS.md", tofile="b/AGENTS.md"))
    if dry_run:
        print(f"{PRUNE_FLAG}: dry run; would remove {', '.join(removed)}; nothing written.")
        return 0
    try:
        backup = backup_and_replace(root, path, text, new, reason="prune-orphan-fences")
    except ValueError as exc:
        print(f"{PRUNE_FLAG}: refused: {exc}; nothing written.", file=sys.stderr)
        return 1
    print(f"{PRUNE_FLAG}: removed {', '.join(removed)} from {path} (backup: {backup}).")
    return 0


__all__ = [
    "PRUNE_FLAG",
    "backup_and_replace",
    "doctor_lines",
    "read_agents_md",
    "rendered_frameworks",
    "run_prune_orphan_fences",
]
