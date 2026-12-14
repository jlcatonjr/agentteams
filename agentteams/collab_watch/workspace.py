"""workspace.py — the responder's workspace: its git runner, its checks and its private directories.

A leaf module shared by :mod:`agentteams.collab_watch.respond` (which starts the agent there) and
:mod:`agentteams.collab_watch.publish` (which reads what the agent left), so neither imports the other.

* :data:`WS_HARDEN` and :func:`run_git`: every git command in the workspace runs with no system or global config,
  no fsmonitor, no hooks, no optional locks and no prompt.
* :func:`check_workspace` and :func:`check_git_config`: the ``.gitignore`` must cover :data:`WORKSPACE_SUBDIR`, and the
  workspace's own config may not add a credential helper, a URL rewrite, an ssh command, an askpass, hooks, a filter
  or diff driver, an fsmonitor, a gpg program or an editor (SEC-2026-12-12-collab-watch-respond-impl C2, C6).
* :func:`checked_git`: a runner that re-runs :func:`check_git_config` before each call (autosend review S1).
* :func:`private_dir` and :func:`workspace_dir`: a 0700 directory the user owns, never a symlink.

Integrity-pinned. Stdlib only.
"""

from __future__ import annotations

import contextlib
import os
import re
import stat
from collections.abc import Callable
from pathlib import Path

from agentteams.collab_watch.budget import FetchError

#: Where in the workspace the batch file and replies go; the workspace's ``.gitignore`` must cover it.
WORKSPACE_SUBDIR = ".agentteams/collab-watch"
#: The ``-c`` flags every workspace git command carries.
WS_HARDEN = ("-c", "core.fsmonitor=", "-c", "core.hooksPath=/dev/null")
#: The environment every workspace git command runs with.
GIT_ENV = {"PATH": "/usr/bin:/bin", "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null",
           "GIT_OPTIONAL_LOCKS": "0", "GIT_TERMINAL_PROMPT": "0"}
GIT_LOCAL_REFUSED = (r"^(credential\..*|url\..*|core\.sshcommand|core\.askpass|core\.hookspath|include\..*|"
                     r"includeif\..*|http\..*extraheader|filter\..*|diff\..*|core\.fsmonitor|gpg\..*|"
                     r"core\.editor)$")
URL_USERINFO_RE = re.compile(r"://[^/@\s]+@")

GitRunner = Callable[[list[str], Path], tuple[int, str]]


class RespondError(RuntimeError):
    """The responder refuses to start the agent; the message says why."""


def private_dir(path: Path, error: type[Exception] = RespondError) -> Path:
    """Create *path* 0700 when absent, then require a real directory the user owns (never a symlink).

    Args:
        path: The directory.
        error: The exception raised on a refusal.

    Returns:
        *path*.

    Raises:
        Exception: *error*, when it is a symlink, not a directory or someone else's.
        OSError: It can't be created or inspected.
    """
    with contextlib.suppress(FileExistsError):
        os.mkdir(path, 0o700)
    st = os.lstat(path)
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.geteuid():
        raise error(f"{path} is a symlink, not a directory, or not the user's own")
    return path


def run_git(args: list[str], cwd: Path) -> tuple[int, str]:
    """Run git (custody-checked lookup) in *cwd* with :data:`WS_HARDEN` and :data:`GIT_ENV`.

    Args:
        args: The arguments after ``git``.
        cwd: The directory to run in.

    Returns:
        ``(returncode, stdout)``.

    Raises:
        RespondError: git isn't installed.
        FetchError: git is unsafely owned, or can't start or times out.
    """
    from agentteams.collab_watch.pins import find_tool
    from agentteams.collab_watch.proc import run_bounded

    exe = find_tool("git")
    if exe is None:
        raise RespondError("git was not found")
    rc, out, _err = run_bounded([exe, *WS_HARDEN, "-C", str(cwd), *args], dict(GIT_ENV), timeout=30,
                                stdout_cap=1 << 20)
    return rc, out.decode("utf-8", "replace")


def check_git_config(workspace: Path, git: GitRunner | None = None) -> None:
    """Refuse a workspace whose own git config (local and worktree, includes followed) sets a refused key, or whose
    remote URL carries a credential.

    Args:
        workspace: The workspace.
        git: The git runner (default :func:`run_git`).

    Raises:
        RespondError: A refused key is set, or a remote URL holds a credential.
        FetchError: git can't run.
    """
    git = git or run_git
    for scope in ("--local", "--worktree"):
        rc, out = git(["config", scope, "--includes", "--name-only", "--get-regexp", GIT_LOCAL_REFUSED], workspace)
        if rc == 0 and out.strip():
            raise RespondError("the workspace's git config sets " + ", ".join(sorted(set(out.split())))[:200]
                               + "; the agent must not reach a credential or a hook through it")
    rc, out = git(["config", "--local", "--includes", "--get-regexp", r"^remote\..*\.(url|pushurl)$"], workspace)
    if rc == 0 and URL_USERINFO_RE.search(out):
        raise RespondError("a remote URL in the workspace carries a credential")


def check_workspace(workspace: Path, git: GitRunner | None = None) -> None:
    """Refuse a workspace whose ``.gitignore`` doesn't cover the batch dir, or whose git config is refused.

    Args:
        workspace: The workspace.
        git: The git runner (default :func:`run_git`).

    Raises:
        RespondError: The batch dir isn't ignored, or :func:`check_git_config` refuses.
        FetchError: git can't run.
    """
    git = git or run_git
    rc, _ = git(["check-ignore", "-q", f"{WORKSPACE_SUBDIR}/batch-check.json"], workspace)
    if rc != 0:
        raise RespondError(f"the workspace's .gitignore does not cover {WORKSPACE_SUBDIR}/")
    check_git_config(workspace, git)


def checked_git(workspace: Path, git: GitRunner | None = None) -> GitRunner:
    """A runner that re-checks the workspace's git config before every call it makes in *workspace*.

    Args:
        workspace: The workspace.
        git: The underlying runner (default :func:`run_git`).

    Returns:
        The checking runner.

    Raises:
        Nothing itself; each call raises as :func:`check_git_config` and the runner do.
    """
    inner = git or run_git

    def run(args: list[str], cwd: Path) -> tuple[int, str]:
        check_git_config(workspace, inner)
        return inner(args, cwd)
    return run


def workspace_dir(workspace: Path) -> Path:
    """Create and vet ``<workspace>/.agentteams/collab-watch`` and its ``replies`` (each via :func:`private_dir`).

    Args:
        workspace: The workspace.

    Returns:
        The batch directory.

    Raises:
        RespondError: A part is a symlink, not a directory, or someone else's.
        OSError: A part can't be created.
    """
    path = workspace
    for part in (*Path(WORKSPACE_SUBDIR).parts, "replies"):
        path = private_dir(path / part)
    return path.parent


__all__ = ["GIT_ENV", "GIT_LOCAL_REFUSED", "WORKSPACE_SUBDIR", "WS_HARDEN", "FetchError", "RespondError",
           "check_git_config", "check_workspace", "checked_git", "private_dir", "run_git", "workspace_dir"]
