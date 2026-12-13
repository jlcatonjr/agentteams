"""trust_root_base.py — a signed authorization and its verify key count only as merged on the default branch.

**The defect (infrastructure-management Q7, 2026-12-12; confirmed at dev 81f32b22).** The signed authorizations
(:mod:`agentteams.cli.dev_merge`, :mod:`agentteams.cli.managed_merge`, :mod:`agentteams.cli.toolchain_group`) and
the Ed25519 verify key each one names were read from the working copy. An uncommitted local file therefore counted:
whoever could write the checkout could drop in a verify key of their own and an authorization signed with it, and
``--merge-pr`` (or the S-10 cooldown lift) would accept it. The signature proved only that the file matched a key
in the same working copy.

**Fix (operator ruling 2026-12-12: these paths only; the remote default branch as reference).** Before a signed
authorization or its verify key is used, :func:`assert_on_default_branch` requires the working-copy bytes to be
identical to the same path on the repository's default branch (:func:`agentteams.ref_branch.default_ref`:
``origin/HEAD``, else ``origin/main``/``origin/master``, else a local ``main``/``master``). A trust root thus takes
effect only after an operator-merged change reaches the default branch. Read with ``git cat-file blob`` under the
hardened, read-only git of :mod:`agentteams.git_exec`; no filter or textconv runs.

**What this exclusion newly permits, and what it does not (Rule 12).**

- *Outside a git work tree the check is skipped.* There is no default branch to compare against, and every gated
  action these files lift (``--merge-pr``, a pin move in a repository's dependency gate) acts on a git repository.
  A git repository with no resolvable default branch, a git that cannot run, or a timeout refuses (fail closed).
- *A local ``main`` stands in when no remote-tracking ref exists.* Someone who can commit to that local branch can
  satisfy the check. That needs a commit, not just a dropped-in file, and the fleet's checkouts all have ``origin``;
  :func:`agentteams.ref_branch.default_ref` prefers the remote-tracking ref whenever it exists.
- *A stale fetch.* The comparison uses the local remote-tracking ref, which can lag the remote. A key retired on
  the remote but not yet fetched still matches; key retirement keeps its own snapshot check
  (:mod:`agentteams.cli.key_retirement`) for that.
- *Other Ed25519 verify paths* (decision-log rows, grants, carve-outs, key retirement, operator signing) are not
  changed here; that wider scope is a recorded follow-up.

Stdlib only. Integrity-pinned, on the ``--merge-pr`` route.
"""

from __future__ import annotations

from pathlib import Path

from agentteams import ref_branch


class TrustRootBaseError(RuntimeError):
    """A trust-root file differs from, or is absent on, the default branch (or git cannot say)."""


def _work_tree_root(path: Path) -> Path | None:
    """The top of the git work tree holding *path*, or None when *path* is not inside one."""
    probe = path.parent
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    try:
        code, out = ref_branch._git(probe, "rev-parse", "--show-toplevel")
    except ref_branch.RefBranchError as exc:
        raise TrustRootBaseError(str(exc)) from exc
    top = out.strip()
    return Path(top).resolve() if code == 0 and top else None


def assert_on_default_branch(path: Path, *, what: str) -> None:
    """Refuse unless *path*'s working-copy bytes equal the same path on the default branch.

    Args:
        path: The trust-root file (a signed authorization or a verify key), as the caller is about to read it.
        what: A short name for it in the refusal message.

    Raises:
        TrustRootBaseError: The default branch cannot be resolved, git cannot run, the file is absent there, or its
            content differs from the working copy. Nothing is raised outside a git work tree.
    """
    root = _work_tree_root(path)
    if root is None:
        return
    try:
        rel = Path(path).resolve().relative_to(root).as_posix()
    except ValueError as exc:
        raise TrustRootBaseError(f"{what} ({path}) resolves outside its git work tree") from exc
    try:
        ref = ref_branch.default_ref(root)
        committed = ref_branch.show(root, rel, ref=ref)
    except ref_branch.RefBranchError as exc:
        raise TrustRootBaseError(f"{what}: cannot compare with the default branch ({exc}); refused (fail closed)"
                                 ) from exc
    if committed is None:
        raise TrustRootBaseError(
            f"{what} ({rel}) is not on the default branch {ref}; a trust root takes effect only once an "
            "operator-merged change puts it there")
    try:
        local = Path(path).read_bytes().decode("utf-8", errors="replace")
    except OSError as exc:
        raise TrustRootBaseError(f"{what} ({rel}) cannot be read: {exc}") from exc
    if local != committed:
        raise TrustRootBaseError(
            f"{what} ({rel}) differs from the default branch {ref}; the working copy is not trusted for it. Merge "
            "the change to the default branch through the operator, or restore the file")
