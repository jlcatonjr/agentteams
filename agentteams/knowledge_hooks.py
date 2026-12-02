"""knowledge_hooks.py — the git hook blocks that run the knowledge refresh at commit, push and merge.

:mod:`agentteams.knowledge_refresh` says which agent files cite a path the commit, push or merge
just deleted or renamed. This module renders the sentinel-delimited shell blocks that call it, and
:func:`agentteams.git_hooks.install_pre_commit_hook` installs them with the hooks it already owns:

* ``pre-commit`` and ``pre-push`` — a block placed **before** the existing agentteams block of that
  hook. Those blocks end in ``exit``, so anything after them would never run.
* ``post-merge`` (``git merge``, ``git pull``) and ``post-rewrite`` (``git pull --rebase``) — hooks
  agentteams did not install before. They also regenerate the team topology graph.

A squash merge moves no commit, so its changes are seen at the commit that follows. A merge made on
the hosting service is seen at the next local pull.

Every block keeps the exit status it was entered with (the env-file guard's ``(exit $rc)`` pattern),
so it can never mask a failing hook body above it. A block changes that status in one case only:
``git config agentteams.knowledgeStrict true`` and the refresh exits 3, on ``pre-commit`` or
``pre-push``. A missing interpreter, a crash or a timeout is silent and never fails anything.

Unlike the map refresh in ``pre-commit``, these blocks run inside agent sessions too: an agent that
has just committed is the reader the output is for. They stage nothing.
"""

from __future__ import annotations

import sys
from pathlib import Path

__all__ = ["BEGIN", "END", "EVENT_HOOKS", "install_event_hooks", "render_block"]

BEGIN = "# >>> AGENTTEAMS:knowledge-refresh >>>"
END = "# <<< AGENTTEAMS:knowledge-refresh <<<"
#: Hooks this module owns outright (no other agentteams block lives in them).
EVENT_HOOKS = ("post-merge", "post-rewrite")

_HEADER = (
    "# Auto-installed by `agentteams --install-git-hooks`. Lists agent files that cite a path this\n"
    "# {what} deletes or renames (agentteams.knowledge_refresh). Advisory: it fails the {what} only\n"
    "# with git config agentteams.knowledgeStrict true. Remove this block to disable.\n"
)


def _open(what: str) -> str:
    return f"{BEGIN}\n_at_kn_rc=$?\n" + _HEADER.format(what=what)


def _resolver(checkout: str, recorded: str, from_git_config: bool) -> str:
    from agentteams._hook_python import render_resolver

    return render_resolver(recorded, checkout, from_git_config=from_git_config)


def render_block(hook: str, checkout: str = "", *, recorded_python: str = "", from_git_config: bool = False) -> str:
    """Render the knowledge-refresh block for one git hook.

    Args:
        hook: ``pre-commit``, ``pre-push``, ``post-merge`` or ``post-rewrite``.
        checkout: Directory put on ``PYTHONPATH`` outside a release-locked repository.
        recorded_python: The interpreter recorded at install time (may be ``""``).
        from_git_config: Read both from local git config at run time (a hooks dir inside the working tree).

    Returns:
        The block text, ending with the END sentinel and a newline.

    Raises:
        ValueError: *hook* is not one of the four hooks.
    """
    resolver = _resolver(checkout, recorded_python, from_git_config)
    head = ('if command -v git >/dev/null 2>&1; then\n'
            '    _at_root="$(git rev-parse --show-toplevel 2>/dev/null)"\n'
            '    if [ -n "$_at_root" ]; then\n')
    tail = "    fi\nfi\n(exit $_at_kn_rc)\n" + f"{END}\n"
    strict = ('            if [ "$_at_kn" -eq 3 ]; then _at_kn_rc=1; fi\n')
    if hook == "pre-commit":
        return (
            _open("commit") + head + resolver +
            '        if [ -n "$_at_py" ] && ! git -C "$_at_root" diff --cached --quiet --diff-filter=DR 2>/dev/null; then\n'
            "            _at_kn=0\n"
            '            _at_run -m agentteams.knowledge_refresh --event commit --repo "$_at_root" || _at_kn=$?\n'
            + strict + "        fi\n" + tail
        )
    if hook == "pre-push":
        # git passes the ref updates on standard input, which can be read once. Save it, hand the copy
        # to the refresh, then re-open it as this script's standard input for the API review block below.
        return (
            _open("push") + head +
            '        _at_kn_in="$(mktemp "${TMPDIR:-/tmp}/agentteams-push.XXXXXX" 2>/dev/null)"\n'
            '        if [ -n "$_at_kn_in" ]; then\n'
            '            cat > "$_at_kn_in"\n'
            + resolver +
            '            if [ -n "$_at_py" ]; then\n'
            "                _at_kn=0\n"
            '                _at_run -m agentteams.knowledge_refresh --event push --remote "$1" '
            '--push-input "$_at_kn_in" --repo "$_at_root" </dev/null || _at_kn=$?\n'
            '                if [ "$_at_kn" -eq 3 ]; then _at_kn_rc=1; fi\n'
            "            fi\n"
            '            exec < "$_at_kn_in"\n'
            '            rm -f "$_at_kn_in"\n'
            "        fi\n" + tail
        )
    if hook == "post-merge":
        # $1 is 1 for a squash merge: no commit moved, so the commit that follows is where it is seen.
        return (
            _open("merge") + head + resolver +
            '        if [ -n "$_at_py" ] && [ "${1:-0}" != 1 ]; then\n'
            '            _at_run -m agentteams.knowledge_refresh --event merge --apply --repo "$_at_root" || true\n'
            "        fi\n" + tail
        )
    if hook == "post-rewrite":
        return (
            _open("rebase") + head + resolver +
            '        if [ -n "$_at_py" ] && [ "${1:-}" = rebase ]; then\n'
            '            _at_run -m agentteams.knowledge_refresh --event merge --apply --repo "$_at_root" </dev/null || true\n'
            "        fi\n" + tail
        )
    raise ValueError(f"no knowledge-refresh block for hook {hook!r}")


def _is_shell_script(text: str) -> bool:
    """Whether a hook file is a shell script (no shebang counts: git runs it with ``sh``)."""
    first = text.split("\n", 1)[0].strip()
    if not first.startswith("#!"):
        return True
    return first.rsplit("/", 1)[-1].split()[-1] in ("sh", "bash", "dash", "zsh", "ksh", "ash")


def install_event_hooks(hooks_dir: Path, checkout: str = "", *, recorded_python: str = "",
                        from_git_config: bool = False) -> list[Path]:
    """Install (or refresh) the ``post-merge`` and ``post-rewrite`` knowledge-refresh hooks.

    A hook body the project already has is kept; the agentteams block is replaced in place, as
    :func:`agentteams.git_hooks._merge_hook_content` does for every agentteams block.

    Args:
        hooks_dir: The repository's hooks directory (already resolved by the caller, which applies
            the global ``core.hooksPath`` guard and the in-tree handling).
        checkout: As :func:`render_block`.
        recorded_python: As :func:`render_block`.
        from_git_config: As :func:`render_block`.

    Returns:
        The hook files written this call (empty when both were already current). A hook the
        project wrote in a language other than shell is left alone, with a note on stderr.

    Raises:
        OSError: A hook file could not be read or written.
    """
    from agentteams.git_hooks import _merge_hook_content

    written: list[Path] = []
    for hook in EVENT_HOOKS:
        path = hooks_dir / hook
        existing = path.read_text(encoding="utf-8") if path.is_file() else None
        if existing and BEGIN not in existing and not _is_shell_script(existing):
            # A hook the project wrote in another language: a shell block appended to it would break it.
            print(f"  ℹ  {hook}: existing hook is not a shell script; knowledge-refresh block not added",
                  file=sys.stderr)
            continue
        merged = _merge_hook_content(existing, render_block(
            hook, checkout, recorded_python=recorded_python, from_git_config=from_git_config))
        if existing != merged:
            hooks_dir.mkdir(parents=True, exist_ok=True)
            path.write_text(merged, encoding="utf-8")
            path.chmod(0o755)
            written.append(path)
    return written
