"""trust_root_base.py — a signed authorization and its verify key count only as merged on the default branch.

**The defect (infrastructure-management Q7, 2026-12-12; confirmed at dev 81f32b22).** The signed authorizations
(:mod:`agentteams.cli.dev_merge`, :mod:`agentteams.cli.managed_merge`, :mod:`agentteams.cli.toolchain_group`) and
the Ed25519 verify key each one names were read from the working copy. An uncommitted local file therefore counted:
whoever could write the checkout could drop in a verify key of their own and an authorization signed with it, and
``--merge-pr`` (or the S-10 cooldown lift) would accept it.

**Fix (operator ruling 2026-12-12: these paths only; the remote default branch as reference).**
:func:`read_committed` returns a trust-root file's bytes only when they are identical to the same path on the
repository's default branch (:func:`agentteams.ref_branch.default_ref`: ``origin/HEAD``, else
``origin/main``/``origin/master``, else a local ``main``/``master``). Callers parse the bytes it returns, never a
second read, so the file cannot be swapped between the check and its use. Content is read with ``git cat-file blob``
under the hardened, read-only git of :mod:`agentteams.git_exec`, inherited ``GIT_*`` variables removed.

**Refusals, each closing a bypass an adversarial review found in the first version (2026-12-13).**

- *A symlink anywhere from the repository top to the file* is refused. The key loader follows a symlink whose
  target stays inside the store, so a symlinked key could stand for an uncommitted file.
- *A second repository along the file's ancestors* (``git init`` inside ``.agentteams/`` or the key store, or a
  directory symlinked in from elsewhere) is refused: the file must belong to exactly one work tree, so a nested
  repository with its own ``main`` cannot vouch for it. Submodules, and a git worktree placed inside another
  checkout (``.claude/worktrees/...``), are refused by the same rule (fail closed): run the gated verbs from a
  checkout that is not nested in another, as ``--merge-pr`` already is (``references/git-procedures.md`` §J).
- *A ``.git`` that git cannot read* (a broken ``gitdir:``, a dubious-ownership refusal, a timeout) refuses. Only a
  file with no ``.git`` anywhere above it is outside a work tree, and only then is the check skipped.

**What remains (Rule 12).**

- *Outside any git work tree the check is skipped*: there is no default branch to compare with, and every action
  these files lift acts on a git repository, which then fails here or in its own repository checks.
- *Who can write ``.git`` defeats it.* ``update-ref refs/remotes/origin/main`` or ``remote set-head`` rewrites the
  reference this compares with. The guard binds an attacker who can write the working tree but not the git
  directory; the sandbox's ``.git`` write protection is what keeps that line. The local ``main`` fallback (no
  remote-tracking ref at all) is the same class.
- *A stale fetch*: the remote-tracking ref can lag the remote, so a key retired on the remote but not fetched still
  matches; :mod:`agentteams.cli.key_retirement` keeps its own snapshot check.
- *Other Ed25519 verify paths* (decision-log rows, grants, carve-outs, key retirement, operator signing) are out of
  this fix's scope by the operator's ruling; they are a recorded follow-up.

Stdlib only. Integrity-pinned, on the ``--merge-pr`` route.
"""

from __future__ import annotations

import os
import stat
import subprocess
from pathlib import Path

from agentteams import ref_branch
from agentteams.git_exec import run_git


class TrustRootBaseError(RuntimeError):
    """A trust-root file is not on the default branch exactly as on disk, or that cannot be established."""


def _git_entries_above(path: Path) -> list[Path]:
    """Every directory from *path*'s parent up to ``/`` that holds a ``.git`` entry (file or directory)."""
    found = []
    for directory in Path(os.path.abspath(path)).parents:
        if os.path.lexists(directory / ".git"):
            found.append(directory)
    return found


def _no_symlink_between(top: Path, path: Path, what: str) -> None:
    """Refuse when *path*, or any directory from *top* down to it, is a symlink."""
    absolute = Path(os.path.abspath(path))
    try:
        rel = absolute.relative_to(top)
    except ValueError as exc:
        raise TrustRootBaseError(f"{what} ({path}) is not inside its repository {top}") from exc
    probe = top
    for part in rel.parts:
        probe = probe / part
        try:
            mode = os.lstat(probe).st_mode
        except OSError as exc:
            raise TrustRootBaseError(f"{what}: cannot stat {probe}: {exc}") from exc
        if stat.S_ISLNK(mode):
            raise TrustRootBaseError(f"{what}: {probe} is a symlink; a trust root must be a plain committed file")


def read_committed(path: Path, *, what: str) -> bytes:
    """The bytes of trust-root *path*, refused unless they equal the same path on the default branch.

    Args:
        path: The trust-root file (a signed authorization or a verify key).
        what: A short name for it in a refusal.

    Returns:
        The file's bytes, from the single read that was compared (parse these; do not read the file again).

    Raises:
        TrustRootBaseError: A symlink on the path, a nested repository, an unreadable git directory, no resolvable
            default branch, the file absent there, or content that differs from the working copy.
    """
    path = Path(path)
    repos = _git_entries_above(path)
    if not repos:
        try:
            return path.read_bytes()  # outside any work tree: nothing to compare with (module docstring)
        except OSError as exc:
            raise TrustRootBaseError(f"{what} ({path}) cannot be read: {exc}") from exc
    if len(repos) > 1:
        raise TrustRootBaseError(
            f"{what} ({path}) lies in a nested repository ({repos[0]} inside {repos[-1]}); a trust root must belong "
            "to exactly one work tree (refused, fail closed)")
    top = repos[0]
    _no_symlink_between(top, path, what)
    try:
        code, out = ref_branch._git(top, "rev-parse", "--show-toplevel")
    except ref_branch.RefBranchError as exc:
        raise TrustRootBaseError(f"{what}: git cannot run in {top} ({exc}); refused (fail closed)") from exc
    if code != 0 or Path(out.strip()).resolve() != top.resolve():
        raise TrustRootBaseError(f"{what}: git cannot read the repository at {top}; refused (fail closed)")
    rel = Path(os.path.abspath(path)).relative_to(top).as_posix()
    try:
        ref = ref_branch.default_ref(top)
        proc = run_git(top, "cat-file", "blob", f"{ref}:{rel}", hardened=True, env=ref_branch._env(),
                       timeout=ref_branch.GIT_TIMEOUT, text=False, devnull_stdin=True)
    except (ref_branch.RefBranchError, OSError, subprocess.TimeoutExpired) as exc:
        raise TrustRootBaseError(f"{what}: cannot compare with the default branch ({exc}); refused (fail closed)"
                                 ) from exc
    if proc.returncode != 0:
        raise TrustRootBaseError(
            f"{what} ({rel}) is not on the default branch {ref}; a trust root takes effect only once an "
            "operator-merged change puts it there")
    try:
        local = path.read_bytes()
    except OSError as exc:
        raise TrustRootBaseError(f"{what} ({rel}) cannot be read: {exc}") from exc
    if local != proc.stdout:
        raise TrustRootBaseError(
            f"{what} ({rel}) differs from the default branch {ref}; the working copy is not trusted for it. Merge "
            "the change to the default branch through the operator, or restore the file")
    return local


def assert_on_default_branch(path: Path, *, what: str) -> None:
    """:func:`read_committed`, discarding the bytes (for callers that only need the check).

    Args:
        path: The trust-root file.
        what: A short name for it in a refusal.

    Raises:
        TrustRootBaseError: As :func:`read_committed`.
    """
    read_committed(path, what=what)
