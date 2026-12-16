"""Commit a test project's trust roots to its default branch (``main``), as an operator-merged checkout has them.

Signed authorizations and their verify keys count only when byte-identical on the default branch
(:mod:`agentteams.cli.trust_root_base`). Fixtures that build a project with ``git init`` call :func:`commit_main`
after writing those files; a test that then edits a file in place exercises the working-copy refusal.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

_ID = ["-c", "user.name=test", "-c", "user.email=test@example.invalid", "-c", "commit.gpgsign=false"]


def commit_main(root: Path) -> None:
    """Commit everything under *root* onto branch ``main`` (created on first use)."""
    git = ["git", "-C", str(root), *_ID]
    subprocess.run([*git, "symbolic-ref", "HEAD", "refs/heads/main"], check=True)
    subprocess.run([*git, "add", "-A", "-f", "."], check=True)
    subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "trust roots"], check=True)
