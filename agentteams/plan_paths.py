"""plan_paths.py — where a team's plans live, for every module that reads them.

A generated team saves each plan and its steps CSV under the tracked folder ``plans/YYYY-Www/``,
so they are committed with the work they describe. ``tmp/by-week/YYYY-Www/`` is the earlier
location, which most repositories ignore. It is still read, so a team that has not moved its
plans keeps working and the history it holds stays visible.

Readers that list plan files call :func:`plan_files`, so a plan present in both places is counted
once, from ``plans/``.
"""

from __future__ import annotations

import re
from pathlib import Path, PurePath

#: The tracked plan folder, relative to the repository root.
PLAN_DIR = "plans"
#: The earlier, usually gitignored plan folder, still read for teams that have not moved.
LEGACY_PLAN_DIR = "tmp/by-week"
#: File-name endings of the plan artifacts a session must commit.
PLAN_SUFFIXES: tuple[str, ...] = (".plan.md", ".steps.csv")
#: Folder names whose ``YYYY-Www`` child is a plan week folder.
_WEEK_PARENTS = frozenset({"plans", "by-week"})
_WEEK_RE = re.compile(r"\d{4}-W(0[1-9]|[1-4]\d|5[0-3])")


def is_week(name: str) -> bool:
    """Is *name* an ISO week folder name (``YYYY-Www``, weeks 01 to 53)?

    Args:
        name: A folder name.

    Returns:
        True for a week folder name.
    """
    return _WEEK_RE.fullmatch(name) is not None


def week_folder(path: Path | str) -> str | None:
    """The ``YYYY-Www`` folder a plan sits in, under ``plans/`` or ``by-week/``.

    Args:
        path: A plan or report path.

    Returns:
        The week, or None when the path has no such folder.
    """
    parts = PurePath(path).parts
    for number, part in enumerate(parts[:-1]):
        if part in _WEEK_PARENTS and is_week(parts[number + 1]):
            return parts[number + 1]
    return None


def plan_files(root: Path, pattern: str) -> list[Path]:
    """The plan files matching *pattern* under ``plans/``, then ``tmp/by-week/``.

    A path whose part below its folder is already listed from ``plans/`` is left out of the
    ``tmp/by-week/`` list: the tracked copy is the plan, the other a stale working copy. Matches are
    not checked to be regular files; a reader reports one it cannot read.

    Args:
        root: The repository root.
        pattern: A glob relative to each plan folder, such as ``"*/*.steps.csv"``.

    Returns:
        The files, ``plans/`` first, each folder's files sorted.
    """
    seen: set[PurePath] = set()
    found: list[Path] = []
    for base in (root / PLAN_DIR, root / LEGACY_PLAN_DIR):
        for path in sorted(base.glob(pattern)):
            below = path.relative_to(base)
            if below in seen:
                continue
            seen.add(below)
            found.append(path)
    return found


__all__ = ["LEGACY_PLAN_DIR", "PLAN_DIR", "PLAN_SUFFIXES", "is_week", "plan_files", "week_folder"]
