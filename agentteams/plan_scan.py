"""plan_scan.py — scan the plans a commit stages for secrets and machine paths, before the commit.

A team commits its plans and steps CSVs to the tracked ``plans/`` folder (:mod:`agentteams.plan_paths`), so
whatever a session wrote into one is published with it. The pre-commit hook :mod:`agentteams.git_hooks` installs
runs ``python -m agentteams.plan_scan`` when a commit stages anything under ``plans/`` (matched without regard to
case, so ``Plans/`` on a case-insensitive disk counts). It reads every staged file there from the index (what will
be committed, not the working tree; ``git cat-file blob``, so no textconv driver changes it) and scans it with
:func:`agentteams.scan.scan_content`: a credential, an absolute path with a user name, or any other high-severity
finding refuses the commit.

It fails closed: a staged file it cannot read, that holds a NUL byte (binary, or UTF-16 without a BOM, whose
NULs would hide its text from the scan) or that is not UTF-8 text, or a git query that fails, refuses the commit
too. Messages name the file, never the matched text. Bypass: ``git commit --no-verify``.

    python -m agentteams.plan_scan [--repo PATH]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from agentteams.git_exec import run_git
from agentteams.plan_paths import PLAN_DIR
from agentteams.scan import ScanFinding, scan_content


class PlanScanError(RuntimeError):
    """Git could not list or read the staged plan files."""


def staged_plan_paths(repo_root: Path) -> list[str]:
    """Every path under ``plans/`` (any case) that the index adds, copies, modifies, renames or changes in type.

    The process environment is inherited on purpose: in a hook, ``GIT_INDEX_FILE`` names the index the commit
    is built from (a ``git commit <path>`` uses a temporary one).

    Args:
        repo_root: The repository root.

    Returns:
        Repository-relative paths, sorted.

    Raises:
        PlanScanError: When git fails.
    """
    done = run_git(repo_root, "diff", "--cached", "--name-only", "-z", "--diff-filter=ACMRT", "--",
                   f":(top,icase){PLAN_DIR}/", text=False)
    if done.returncode != 0:
        raise PlanScanError(f"git diff --cached failed: {done.stderr.decode('utf-8', 'replace').strip()}")
    names = [raw.decode("utf-8", "surrogateescape") for raw in done.stdout.split(b"\0") if raw]
    return sorted(names)


def scan_staged_plans(repo_root: Path) -> list[ScanFinding]:
    """Scan the staged content of every staged file under ``plans/``.

    Args:
        repo_root: The repository root.

    Returns:
        The findings, every severity.

    Raises:
        PlanScanError: When git fails, or a staged file cannot be read, holds a NUL byte or is not UTF-8.
    """
    findings: list[ScanFinding] = []
    for rel in staged_plan_paths(repo_root):
        blob = run_git(repo_root, "cat-file", "blob", f":{rel}", text=False)
        if blob.returncode != 0:
            raise PlanScanError(f"cannot read the staged {rel}")
        if b"\0" in blob.stdout:  # UTF-16 without a BOM decodes as UTF-8 with NULs that hide text from the scan
            raise PlanScanError(f"{rel} holds a NUL byte (binary or UTF-16 text)")
        try:
            text = blob.stdout.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise PlanScanError(f"{rel} is not UTF-8 text") from exc
        findings.extend(scan_content(text, rel))
    return findings


def main(argv: list[str] | None = None) -> int:
    """``python -m agentteams.plan_scan``: exit 1 on a high-severity finding or a git failure, else 0.

    Args:
        argv: Command-line arguments (default: ``sys.argv[1:]``).

    Returns:
        The exit status.

    Raises:
        Nothing.
    """
    parser = argparse.ArgumentParser(prog="python -m agentteams.plan_scan")
    parser.add_argument("--repo", default=".", help="Repository root (default: .)")
    args = parser.parse_args(argv)
    try:
        findings = scan_staged_plans(Path(args.repo))
    except (PlanScanError, OSError) as exc:
        print(f"agentteams: plans/ not scanned, commit refused: {exc} (bypass: git commit --no-verify)",
              file=sys.stderr)
        return 1
    high = [f for f in findings if f.severity == "high"]
    for f in high:
        print(f"agentteams: {f.file}:{f.line} [{f.category}] {f.message}", file=sys.stderr)
    if high:
        print("agentteams: commit refused: remove secrets and machine-specific details (Rules S-1, S-8) from the "
              "staged plans/ files, restage them, and commit again", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


__all__ = ["PlanScanError", "main", "scan_staged_plans", "staged_plan_paths"]
