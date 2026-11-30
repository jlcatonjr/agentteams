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
#: Brief key that opts a team out: true keeps its plans in ``tmp/by-week/`` and leaves the session-work section out.
LEGACY_PLAN_FOLDER_KEY = "legacy_plan_folder"
#: File-name endings of the plan artifacts a session must commit.
PLAN_SUFFIXES: tuple[str, ...] = (".plan.md", ".steps.csv")
#: Folder names whose ``YYYY-Www`` child is a plan week folder.
_WEEK_PARENTS = frozenset({"plans", "by-week"})
#: An ISO week folder name, ``YYYY-Www`` with week 01 to 53, as a regular-expression fragment (no anchors).
WEEK_PATTERN = r"\d{4}-W(?:0[1-9]|[1-4]\d|5[0-3])"
_WEEK_RE = re.compile(WEEK_PATTERN)


_SESSION_WORK_FENCE_RE = re.compile(
    r"<!-- AGENTTEAMS:BEGIN session_work_rule v=\d+ -->\n.*?<!-- AGENTTEAMS:END session_work_rule -->\n\n?", re.DOTALL)
_SESSION_WORK_ROW_RE = re.compile(r"^\| session_work_rule\s*\|.*\n", re.MULTILINE)


def placeholders(description: dict) -> dict[str, str]:
    """The plan rule's placeholders: the tracked folder by default, the earlier wording when the brief opts out.

    Args:
        description: The project brief; only ``legacy_plan_folder: true`` (the boolean) opts out.

    Returns:
        ``PLAN_DIR``, ``PLAN_COMMIT_CLAUSE`` and ``PLAN_EARLIER_READ``.
    """
    if description.get(LEGACY_PLAN_FOLDER_KEY) is True:
        return {"PLAN_DIR": LEGACY_PLAN_DIR, "PLAN_COMMIT_CLAUSE": "",
                "PLAN_EARLIER_READ": "legacy undated plans from `tmp/` when canonical week-organized storage is absent"}
    return {"PLAN_DIR": PLAN_DIR, "PLAN_COMMIT_CLAUSE": " and commit both files before the session closes",
            "PLAN_EARLIER_READ": "earlier plans from `tmp/by-week/` and legacy undated plans from `tmp/`"}


def apply_plan_folder(template_text: str, plan_dir: str | None) -> str:
    """Leave the ``session_work_rule`` section and its manifest row out of a template for an opted-out team.

    Args:
        template_text: A template's text, before placeholder resolution.
        plan_dir: The resolved ``PLAN_DIR`` placeholder; only the earlier folder removes the section.

    Returns:
        The text, with the section removed when *plan_dir* is ``tmp/by-week``, else unchanged.
    """
    if plan_dir != LEGACY_PLAN_DIR:
        return template_text
    return _SESSION_WORK_ROW_RE.sub("", _SESSION_WORK_FENCE_RE.sub("", template_text))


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
    ``tmp/by-week/`` list: the tracked copy is the plan. When the two copies differ,
    :func:`differing_copies` names them, and ``session_scan`` reports each pair. Matches are not
    checked to be regular files; a reader reports one it cannot read.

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


def differing_copies(root: Path) -> list[tuple[Path, Path]]:
    """The plan files in ``tmp/by-week/`` that :func:`plan_files` leaves out for a ``plans/`` copy with other bytes.

    Identical copies are not listed. A copy that cannot be read counts as differing.

    Args:
        root: The repository root.

    Returns:
        ``(tracked copy, earlier copy)`` pairs, sorted by the earlier copy.
    """
    pairs: list[tuple[Path, Path]] = []
    legacy = root / LEGACY_PLAN_DIR
    for path in sorted(legacy.rglob("*")):
        tracked = root / PLAN_DIR / path.relative_to(legacy)
        if not (path.name.endswith(PLAN_SUFFIXES) and path.is_file() and tracked.is_file()):
            continue
        try:
            same = path.read_bytes() == tracked.read_bytes()
        except OSError:
            same = False
        if not same:
            pairs.append((tracked, path))
    return pairs


__all__ = ["LEGACY_PLAN_DIR", "LEGACY_PLAN_FOLDER_KEY", "PLAN_DIR", "PLAN_SUFFIXES", "WEEK_PATTERN",
           "apply_plan_folder", "differing_copies", "is_week", "plan_files", "placeholders", "week_folder"]
