"""session_scan.py — deterministic repo at-large issue scan (orchestrator Workflow 11 Part B).

Consolidates the still-manual issue sources Part B step 1 describes in prose — CHANGELOG.md
"Known Issues", open rows in the plan-steps files (tracked ``plans/`` and the earlier ``tmp/by-week/``),
git status --short anomalies, and plans left off the tracked plan folder — into one function
returning structured findings, instead of independently hand-run greps. The conflict log,
{CONFLICT_LOG_PATH}, is intentionally NOT covered here: orchestrator.template.md step 2 already
routes it through @conflict-resolution's ACCEPT/REJECT/REVISE decision, a judgment call this module
doesn't attempt to replace.

RSR1 note: every path below under the plan-steps trees is read via ``glob()``/``status``,
which return empty on a fresh clone rather than raising — no durable code here depends on the
directory existing.

Also exposes ``python -m agentteams.session_scan [repo_root]`` for a shell-only runtime.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import warnings
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Callable

from agentteams.plan_paths import (LEGACY_PLAN_DIR, PLAN_DIR, PLAN_SUFFIXES, differing_copies, is_week,
                                   misnamed_week_folders, plan_files)
from agentteams.plan_steps import DONE_STATUSES, STATUSES, read_steps

_KNOWN_ISSUES_HEADING_RE = re.compile(r"^#{1,6}\s*.*Known Issues.*$", re.IGNORECASE)
_HEADING_RE = re.compile(r"^#{1,6}\s")
_STRUCK_BULLET_RE = re.compile(r"^-\s*~~")

_OPEN_STATUSES = STATUSES - DONE_STATUSES


@dataclass
class RepoIssue:
    """One repo at-large issue surfaced by :func:`scan_repo_issues`."""

    source: str  # "changelog" | "steps_csv" | "git_status" | "plan_location"
    path: str
    detail: str


def _scan_changelog_known_issues(repo_root: Path) -> list[RepoIssue]:
    """Return live (non-struck-through) bullets under a CHANGELOG.md "Known Issues" heading."""
    changelog = repo_root / "CHANGELOG.md"
    if not changelog.exists():
        return []
    lines = changelog.read_text(encoding="utf-8").splitlines()

    issues: list[RepoIssue] = []
    in_section = False
    for line in lines:
        if _KNOWN_ISSUES_HEADING_RE.match(line):
            in_section = True
            continue
        if in_section and _HEADING_RE.match(line):
            break
        if not in_section:
            continue
        stripped = line.strip()
        if not stripped.startswith("- "):
            continue
        if _STRUCK_BULLET_RE.match(stripped):
            continue
        issues.append(RepoIssue(source="changelog", path="CHANGELOG.md", detail=stripped[2:].strip()))
    return issues


def _scan_pending_blocked_steps(
    repo_root: Path, *, exclude_paths: set[Path] | None = None
) -> list[RepoIssue]:
    """Return open rows from the plan-steps files: ``plans/``, then ``tmp/by-week/`` and legacy ``tmp/``.

    Open is every status but ``done`` (or the legacy ``completed``): ``pending``, ``in_progress``, ``blocked``,
    and any value outside that vocabulary, which is flagged ``not a plan-rule status`` rather than dropped. The
    name is kept for callers. A steps file in ``tmp/by-week/`` with a copy at the same place under ``plans/`` is
    read once, from ``plans/``.
    """
    exclude = {p.resolve() for p in (exclude_paths or set())}
    # glob() returns empty on a fresh clone rather than raising, since the tmp/ paths are gitignored.
    csv_paths = [*plan_files(repo_root, "**/*.steps.csv"), *sorted(repo_root.glob("tmp/*.steps.csv"))]

    issues: list[RepoIssue] = []
    for csv_path in csv_paths:
        if csv_path.resolve() in exclude:
            continue
        try:
            rows = read_steps(csv_path)
        except (OSError, UnicodeDecodeError) as exc:
            warnings.warn(f"session_scan: skipping unreadable {csv_path}: {exc}", stacklevel=2)
            continue
        rel = str(csv_path.relative_to(repo_root))
        for row in rows:
            status = row.get("status", "").strip().lower()
            # Every status but `done` is open: `in_progress` and an unknown value (`todo`, `in-progress`) used to
            # vanish from Final Check Part B (IM item 09, G-05-1). An unknown value is flagged, not dropped.
            if status in DONE_STATUSES:
                continue
            agent = row.get("agent", "")
            action = row.get("action", "")
            issues.append(RepoIssue(
                source="steps_csv", path=rel,
                detail=f"{agent}: {action} (status={status}"
                       + ("" if status in _OPEN_STATUSES else "; not a plan-rule status") + ")",
            ))
    return issues


GitRunner = Callable[[list[str]], subprocess.CompletedProcess]


def _run_git(argv: list[str]) -> subprocess.CompletedProcess:
    """Default runner: shell out to `git`. Tests replace this."""
    return subprocess.run(["git", *argv], capture_output=True, text=True, check=False)


def _scan_git_status(
    repo_root: Path, *, known_output_paths: set[str] | None = None, runner: GitRunner = _run_git
) -> list[RepoIssue]:
    """Return git-status anomalies: untracked gitignored-tmp/ files, or modified files outside known outputs."""
    known = known_output_paths or set()
    result = runner(["-C", str(repo_root), "status", "--short"])
    if result.returncode != 0:
        return []

    issues: list[RepoIssue] = []
    for line in result.stdout.splitlines():
        if len(line) < 4:
            continue
        code = line[:2]
        path = line[3:].strip().strip('"')
        untracked = code.strip() == "??"
        if untracked and path.startswith("tmp/"):  # tmp/ is gitignored, so untracked here is expected
            issues.append(RepoIssue(source="git_status", path=path, detail=f"untracked ({code.strip()})"))
        elif not untracked and path not in known:
            issues.append(RepoIssue(source="git_status", path=path, detail=f"modified outside known outputs ({code.strip()})"))
    return issues


def _scan_plan_locations(repo_root: Path, *, runner: GitRunner = _run_git) -> list[RepoIssue]:
    """Return plans the session left off the tracked plan folder.

    Applies once the repository has a ``plans/`` folder, the sign that its team saves plans there. Reports each
    plan or steps file under ``plans/`` that git does not track (never added, or gitignored), and each one under
    ``tmp/by-week/<week>/`` whose ``plans/<week>/`` copy is not tracked, for weeks from the first week folder under
    ``plans/`` on. Earlier weeks are the history from before the move and are not reported. A ``tmp/by-week/`` file
    whose ``plans/`` copy has other bytes is reported too: readers take the ``plans/`` copy and would hide the edit.
    So are folders under either plan folder named like a week but not one, whatever the gate says: readers skip them.
    """
    # Reported before the gate below: every reader skips such a folder, so its plans would vanish silently.
    issues = [RepoIssue(source="plan_location", path=folder,
                        detail="named like a week but not one (weeks 01-53, upper-case W): its plans are skipped")
              for folder in misnamed_week_folders(repo_root)]
    plans = repo_root / PLAN_DIR
    weeks = sorted(p.name for p in plans.iterdir() if p.is_dir() and is_week(p.name)) if plans.is_dir() else []
    # No week folder under plans/ yet: the team has not moved, and its tmp/by-week/ plans are not findings.
    if not weeks:
        return issues
    result = runner(["-C", str(repo_root), "ls-files", "-z", "--", PLAN_DIR])
    if result.returncode != 0:
        return issues
    tracked = set(result.stdout.split("\0"))
    for path in sorted(plans.rglob("*")):
        rel = path.relative_to(repo_root).as_posix()
        if path.name.lower().endswith(PLAN_SUFFIXES) and path.is_file() and rel not in tracked:
            issues.append(RepoIssue(source="plan_location", path=rel, detail="plan not committed: add it to git"))
    for path in sorted((repo_root / LEGACY_PLAN_DIR).glob("*/*")):
        week, rel = path.parent.name, path.relative_to(repo_root).as_posix()
        copy = f"{PLAN_DIR}/{week}/{path.name}"
        if (path.name.lower().endswith(PLAN_SUFFIXES) and is_week(week) and week >= weeks[0] and path.is_file()
                and copy not in tracked):
            issues.append(RepoIssue(source="plan_location", path=rel,
                                    detail=f"plan not on a tracked path: move it to {copy}"))
    for tracked_copy, earlier in differing_copies(repo_root):
        copy = tracked_copy.relative_to(repo_root).as_posix()
        issues.append(RepoIssue(source="plan_location", path=earlier.relative_to(repo_root).as_posix(),
                                detail=f"differs from {copy}, which is the copy read; reconcile them"))
    return issues


def scan_repo_issues(
    repo_root: Path,
    *,
    exclude_steps_paths: set[Path] | None = None,
    known_output_paths: set[str] | None = None,
    runner: GitRunner = _run_git,
) -> list[RepoIssue]:
    """Return the repo at-large issues from the still-manual sources, in source order."""
    return [
        *_scan_changelog_known_issues(repo_root),
        *_scan_pending_blocked_steps(repo_root, exclude_paths=exclude_steps_paths),
        *_scan_git_status(repo_root, known_output_paths=known_output_paths, runner=runner),
        *_scan_plan_locations(repo_root, runner=runner),
    ]


def main(argv: list[str] | None = None) -> int:
    """``python -m agentteams.session_scan [repo_root]`` — print RepoIssue list as JSON."""
    parser = argparse.ArgumentParser(prog="python -m agentteams.session_scan")
    parser.add_argument("repo_root", nargs="?", default=".", help="Repository root (default: .)")
    args = parser.parse_args(argv)

    issues = scan_repo_issues(Path(args.repo_root))
    json.dump([asdict(i) for i in issues], sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["RepoIssue", "scan_repo_issues", "GitRunner", "main"]
