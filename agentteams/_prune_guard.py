"""_prune_guard.py — guarded ``--prune`` for retired archetype files (#897, split from #392 Item 16).

Hardens ``--prune`` deletion with four safety controls:
1. Generation-marker verification (files lacking an agentteams marker are skipped, never deleted).
2. ``prunable()`` compatibility (bespoke/adopted agents remain excluded upstream).
3. Hand-edited-region detection and preview outside ``AGENTTEAMS:BEGIN..END`` fences (reported on ``--dry-run``
   and before confirmation).
4. Fail-closed pre-delete backup via :func:`agentteams.backup.backup_output_dir` after ``@security`` C-5 clearance.
"""

from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from agentteams import backup, emit
from agentteams.cli import security_gate
from agentteams.unfenced import validate_fences

_GEN_MARKER_RE = re.compile(
    r"<!--\s*AGENTTEAMS:BEGIN\s+[A-Za-z0-9_]+\s+v=\d+\s*-->|generated\s+by\s+agentteams",
    re.IGNORECASE,
)
_BOILERPLATE_RE = re.compile(
    r"^(?:#{1,6}\s+.*|---+|<!--.*-->|>\s*⚙️.*USER-EDITABLE.*|\s*)$"
)
_MAX_PREVIEW_LINES = 8


@dataclass(frozen=True)
class PrunePlan:
    """Classified candidate files for a guarded ``--prune`` run."""

    eligible: tuple[Path, ...]
    skipped_no_marker: tuple[Path, ...]
    hand_edited: dict[Path, tuple[str, ...]]


def has_generation_marker(text: str) -> bool:
    """Return True iff *text* carries an agentteams generation marker or fence.

    Args:
        text: File contents.

    Returns:
        True when a recognized agentteams marker is present.
    """
    return bool(_GEN_MARKER_RE.search(text))


def detect_hand_edited_regions(text: str) -> tuple[str, ...]:
    """Return non-boilerplate lines outside ``AGENTTEAMS:BEGIN..END`` fences.

    Args:
        text: File contents.

    Returns:
        Tuple of trimmed non-boilerplate lines found outside generator fences.
    """
    spans = validate_fences(text)
    if isinstance(spans, str):
        outside = text
    else:
        parts: list[str] = []
        cursor = 0
        for span in sorted(spans, key=lambda s: s.start):
            parts.append(text[cursor:span.start])
            cursor = span.end
        parts.append(text[cursor:])
        outside = "\n".join(parts)
    # Strip YAML front matter if present at the top of the file.
    if outside.startswith("---\n"):
        end_fm = outside.find("\n---\n", 4)
        if end_fm != -1:
            outside = outside[end_fm + 5:]
    edited: list[str] = []
    for raw in outside.splitlines():
        line = raw.strip()
        if not line or _BOILERPLATE_RE.match(line):
            continue
        edited.append(line)
    return tuple(edited)


def _adopted_rel_paths(output_dir: Path) -> set[str]:
    """Return project-relative paths of adopted agents recorded in ``references/build-log.json``."""
    log = output_dir / "references" / "build-log.json"
    if not log.is_file():
        return set()
    try:
        data = json.loads(log.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return set()
    out: set[str] = set()
    for row in data.get("adopted_agents") or ():
        if isinstance(row, dict) and isinstance(row.get("path"), str):
            out.add(row["path"])
    return out


def plan_guarded_prune(removed_files: list[dict], output_dir: Path) -> PrunePlan:
    """Inspect candidate removed files, verifying generation markers, adopted-agent exclusion, and hand-edited regions.

    Args:
        removed_files: File-entry dicts from ``StructuralDiffReport.removed_files`` (already ``prunable()``-filtered).
        output_dir: Root agents directory.

    Returns:
        A :class:`PrunePlan`.
    """
    adopted = _adopted_rel_paths(output_dir)
    eligible: list[Path] = []
    skipped: list[Path] = []
    hand_edited: dict[Path, tuple[str, ...]] = {}
    for entry in removed_files:
        rel = entry.get("path", "")
        p = emit._resolve_path(output_dir, rel)
        if not p.exists() or p.is_symlink() or not p.is_file():
            continue
        if rel in adopted or p.name in adopted:
            skipped.append(p)
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            skipped.append(p)
            continue
        if not has_generation_marker(text):
            skipped.append(p)
            continue
        eligible.append(p)
        edits = detect_hand_edited_regions(text)
        if edits:
            hand_edited[p] = edits
    return PrunePlan(eligible=tuple(eligible), skipped_no_marker=tuple(skipped), hand_edited=hand_edited)


def _print_plan(plan: PrunePlan) -> None:
    if plan.skipped_no_marker:
        print(f"\n  --prune: skipped {len(plan.skipped_no_marker)} file(s) without an agentteams generation marker:")
        for p in plan.skipped_no_marker:
            print(f"    [skip: no generation marker] {p.name}")
    if plan.eligible:
        print(f"\n  --prune: {len(plan.eligible)} generated file(s) eligible to remove:")
        for p in plan.eligible:
            edits = plan.hand_edited.get(p, ())
            suffix = f" ({len(edits)} hand-edited line(s) outside fences)" if edits else ""
            print(f"    {p.name}{suffix}")
            for line in edits[:_MAX_PREVIEW_LINES]:
                print(f"      - {line[:100]}")
            if len(edits) > _MAX_PREVIEW_LINES:
                print(f"      ... (+{len(edits) - _MAX_PREVIEW_LINES} more hand-edited line(s))")


def execute_guarded_prune(
    removed_files: list[dict],
    output_dir: Path,
    *,
    yes: bool,
    dry_run: bool,
) -> int:
    """Execute guarded ``--prune`` with marker checks, hand-edit preview, C-5 gate, and pre-delete backup.

    Args:
        removed_files: List of file-entry dicts from ``StructuralDiffReport.removed_files``.
        output_dir: Root agents directory.
        yes: If True, skip interactive confirmation.
        dry_run: If True, report and preview without deleting.

    Returns:
        0 on success, 1 on refusal, cancellation, backup failure, or I/O error.
    """
    plan = plan_guarded_prune(removed_files, output_dir)
    if not plan.eligible and not plan.skipped_no_marker:
        return 0
    _print_plan(plan)
    if not plan.eligible:
        return 0
    if dry_run:
        print("  (dry-run: no files deleted)")
        return 0

    try:
        security_gate._assert_destructive_action_allowed(output_dir, action="prune")
    except RuntimeError as exc:
        print(f"  Security gate blocked prune: {exc}", file=sys.stderr)
        return 1

    if not yes:
        try:
            answer = input("\n  Delete these files (a pre-delete backup will be created first)? [y/N] ").strip().lower()
        except EOFError:
            answer = "n"
        if answer != "y":
            print("  Prune cancelled.")
            return 1

    rel_paths = [p.relative_to(output_dir).as_posix() for p in plan.eligible]
    try:
        bresult = backup.backup_output_dir(output_dir, files_to_backup=rel_paths, dry_run=False, reason="prune")
    except OSError as exc:
        print(f"  Pre-delete backup failed; refusing to delete any files: {exc}", file=sys.stderr)
        return 1
    if bresult.backup_path is None or bresult.files_backed_up < len(plan.eligible):
        print("  Pre-delete backup incomplete; refusing to delete any files.", file=sys.stderr)
        return 1
    print(f"  Pre-delete backup created: {bresult.backup_path} ({bresult.files_backed_up} file(s))")

    for p in plan.eligible:
        try:
            p.unlink()
            print(f"  Deleted: {p.name}")
        except OSError as exc:
            print(f"  Error deleting {p.name}: {exc}", file=sys.stderr)
            return 1
    return 0


__all__ = [
    "PrunePlan",
    "detect_hand_edited_regions",
    "execute_guarded_prune",
    "has_generation_marker",
    "plan_guarded_prune",
]
