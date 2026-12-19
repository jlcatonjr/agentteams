"""_local_ci_pre_push.py — Pre-push hook verifier for clean-room local CI receipts (Option A, Phase 2).

Invoked by the unified ``pre-push`` hook installed by ``agentteams --install-git-hooks`` when
``git config agentteams.localCiPrePush`` is ``warn`` or ``block``:

    python -m agentteams._local_ci_pre_push <remote> --repo <root>

Reads git's ``pre-push`` stdin ref-update lines (``<local_ref> <local_oid> <remote_ref> <remote_oid>``),
skips zero-OID deletions, and verifies a valid, clean-tree, trusted-config passing receipt for each
pushed ``<local_oid>`` (not ``HEAD``) via :func:`agentteams.local_ci.verify_local_ci`.

Exit codes:
* ``0`` — all pushed commits passed (or mode is ``warn``, or mode is unset).
* ``3`` — mode is ``block`` and at least one pushed commit failed receipt verification (the hook maps 3 → 1).
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from agentteams import git_exec
from agentteams.local_ci import verify_local_ci

_LOG = logging.getLogger(__name__)
_ZERO_OID = "0" * 40


def configure_default_local_ci_pre_push(repo_root: Path) -> str | None:
    """Enable ``git config agentteams.localCiPrePush block`` by default on integration-model repos.

    Leaves any explicit operator setting (``block``/``warn``/``off``) untouched and does nothing on trunk repos.
    """
    if _read_mode(repo_root):
        return None
    from agentteams import branch_model as bm

    try:
        if bm.integration_branch_from_project(repo_root) is None:
            return None
    except (OSError, ValueError) as exc:
        _LOG.debug("skipping default localCiPrePush config for %s: %s", repo_root, exc)
        return None
    cp = git_exec.run_git(
        repo_root, "config", "agentteams.localCiPrePush", bm.DEFAULT_LOCAL_CI_PRE_PUSH,
        hardened=True, env=git_exec.scrubbed_env(), devnull_stdin=True,
    )
    return bm.DEFAULT_LOCAL_CI_PRE_PUSH if cp.returncode == 0 else None


def _read_mode(repo: Path) -> str:
    cp = git_exec.run_git(repo, "config", "--get", "agentteams.localCiPrePush",
                          hardened=True, env=git_exec.scrubbed_env(), devnull_stdin=True)
    return cp.stdout.strip().lower() if cp.returncode == 0 else ""


def parse_pushed_oids(stdin_text: str) -> list[tuple[str, str]]:
    """Parse ``pre-push`` ref-update lines into ``[(remote_ref, local_oid), ...]``, skipping deletions."""
    pushed: list[tuple[str, str]] = []
    for raw_line in stdin_text.splitlines():
        parts = raw_line.strip().split()
        if len(parts) < 4:
            continue
        _local_ref, local_oid, remote_ref, _remote_oid = parts[:4]
        if local_oid == _ZERO_OID:
            continue
        pushed.append((remote_ref, local_oid))
    return pushed


def check_pre_push(
    repo: Path,
    stdin_text: str,
    *,
    mode: str | None = None,
    receipt_dir: Path | None = None,
    real_home: Path | None = None,
) -> int:
    """Verify receipts for every non-deletion commit in *stdin_text*; return 0 or 3."""
    eff_mode = (mode if mode is not None else _read_mode(repo)).strip().lower()
    if eff_mode not in ("warn", "block"):
        return 0
    pushed = parse_pushed_oids(stdin_text)
    if not pushed:
        return 0

    failures: list[tuple[str, str, tuple[str, ...]]] = []
    seen_oids: set[str] = set()
    for remote_ref, local_oid in pushed:
        if local_oid in seen_oids:
            continue
        seen_oids.add(local_oid)
        res = verify_local_ci(repo, ref=local_oid, receipt_dir=receipt_dir, real_home=real_home)
        if not res.ok:
            failures.append((remote_ref, local_oid, res.reasons))

    if not failures:
        return 0

    label = "BLOCKED" if eff_mode == "block" else "WARNING"
    for remote_ref, local_oid, reasons in failures:
        print(f"agentteams: local-ci pre-push {label} for {remote_ref} ({local_oid[:12]}):", file=sys.stderr)
        for reason in reasons:
            print(f"  - {reason}", file=sys.stderr)
    return 3 if eff_mode == "block" else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m agentteams._local_ci_pre_push")
    parser.add_argument("remote", nargs="?", default="origin")
    parser.add_argument("--repo", default=".")
    parser.add_argument("--receipt-dir", default=None)
    args = parser.parse_args(argv)
    stdin_text = sys.stdin.read()
    rdir = Path(args.receipt_dir) if args.receipt_dir else None
    return check_pre_push(Path(args.repo).resolve(), stdin_text, receipt_dir=rdir)


if __name__ == "__main__":
    raise SystemExit(main())
