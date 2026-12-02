"""knowledge_session.py — ``agentteams --knowledge-session "<command>"``: an agent session with a knowledge check
on each side.

The session-close substitute that needs no vendor hook. The operator starts an agent CLI through it (for example
``goose session``, ``codex`` or ``copilot``): it prints the current knowledge-refresh report, runs the command
with the terminal attached, then runs the session-end refresh with the topology-graph update
(:func:`agentteams.knowledge_refresh.refresh` with ``apply=True``) and prints that report. The exit code is the
command's. The closing report reaches the operator, not the agent: the session is over by then.

Conditions (from the F3 plan's security review):

* The command is split with :func:`shlex.split` and started without a shell; an empty command is refused.
* It is refused when an agent-session marker (:data:`agentteams.update_lock.INVOKER_ENV_MARKERS`) is set or
  standard input is not a terminal: an agent's shell, or any headless run, calls ``--knowledge-refresh``.
* An interrupt goes to the command (it shares the terminal's process group); the wrapper waits for it to end
  and still runs the closing refresh.
* A command that cannot be started returns 127 with one line on stderr.

Everything printed, besides a fixed one-line refusal, start failure or skipped-refresh notice, is
:func:`agentteams.knowledge_report.render_text` output, on stderr.
"""

from __future__ import annotations

import os
import re
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Callable, Mapping, TextIO

#: Exit codes: a refused invocation, a project that is not a directory, a command that could not start.
EXIT_REFUSED = 2
EXIT_NOT_A_DIRECTORY = 1
EXIT_NOT_STARTED = 127
#: Finding lines printed per report (the operator is at a terminal: the CLI's terminal cap).
MAX_LINES = 500
_ALTERNATIVE = "use agentteams --knowledge-refresh instead"


def _refusal(command: str, env: Mapping[str, str], is_terminal: Callable[[], bool]) -> tuple[list[str], str]:
    """The argv to run and an empty reason, or an empty argv and the one-line reason for refusing."""
    from agentteams.update_lock import INVOKER_ENV_MARKERS

    for var, name in INVOKER_ENV_MARKERS:
        if env.get(var):
            return [], f"refused inside an agent session ({name}); {_ALTERNATIVE}"
    if not is_terminal():
        return [], f"refused: standard input is not a terminal; {_ALTERNATIVE}"
    if not isinstance(command, str):
        raise TypeError("the session command must be a string")
    try:
        argv = shlex.split(command)
    except ValueError as exc:
        return [], f"refused: the command cannot be split ({exc})"
    if not argv:
        return [], "refused: the command is empty"
    return argv, ""


def _report(root: Path, event: str, *, apply: bool, err: TextIO) -> None:
    """Run one refresh and print its report; a failure prints one line and never stops the session."""
    from agentteams.knowledge_refresh import refresh
    from agentteams.knowledge_report import render_text

    try:
        text = render_text(refresh(root, event, apply=apply), max_lines=MAX_LINES)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, re.error) as exc:
        text = f"agentteams: knowledge refresh skipped ({type(exc).__name__})"
    print(text if text else "agentteams: knowledge refresh: nothing to revise", file=err)
    err.flush()


def _wait(proc: subprocess.Popen[bytes]) -> int:
    """Wait for the command, letting it decide what an interrupt means; a signal death maps to 128 + signal."""
    code: int | None = None
    while code is None:
        try:
            code = proc.wait()
        except KeyboardInterrupt:  # the terminal sent SIGINT to the command too: it decides, the wrapper waits
            code = proc.poll()
    return 128 - code if code < 0 else code


def run_session(command: str, root: Path, *, env: Mapping[str, str] | None = None,
                is_terminal: Callable[[], bool] | None = None, err: TextIO | None = None,
                popen: Callable[..., subprocess.Popen[bytes]] | None = None) -> int:
    """Print the knowledge report, run *command* attached to the terminal, then refresh and report again.

    Args:
        command: The agent command line, split with :func:`shlex.split` and run without a shell.
        root: The project whose agent files are checked.
        env: The environment read for agent-session markers (default ``os.environ``). The command itself
            inherits the process environment.
        is_terminal: Whether standard input is a terminal (default ``sys.stdin.isatty``); injectable for tests.
        err: Where reports and refusals go (default ``sys.stderr``).
        popen: The process starter (default :class:`subprocess.Popen`); injectable for tests.

    Returns:
        The command's exit code (128 + N when signal N ended it); 2 when refused, 1 when *root* is not a
        directory, 127 when the command cannot be started (the closing refresh still runs).

    Raises:
        TypeError: *command* is not a string.
        KeyboardInterrupt: Only from an interrupt during a report, never from one during the command.
    """
    err = err or sys.stderr
    env = os.environ if env is None else env
    if is_terminal is None:
        def is_terminal() -> bool:
            return sys.stdin is not None and sys.stdin.isatty()
    argv, reason = _refusal(command, env, is_terminal)
    if reason:
        print(f"agentteams: knowledge session {reason}", file=err)
        return EXIT_REFUSED
    root = Path(root).resolve()
    if not root.is_dir():
        print(f"agentteams: knowledge session refused: the project is not a directory: {root}", file=err)
        return EXIT_NOT_A_DIRECTORY
    _report(root, "manual", apply=False, err=err)
    start = popen or subprocess.Popen
    try:
        proc = start(argv, shell=False)  # stdin, stdout and stderr inherited: the terminal stays attached
    except OSError as exc:
        print(f"agentteams: knowledge session: cannot start {argv[0]!r} ({type(exc).__name__})", file=err)
        code = EXIT_NOT_STARTED
    else:
        code = _wait(proc)
    _report(root, "session-end", apply=True, err=err)
    return code


__all__ = ["EXIT_NOT_A_DIRECTORY", "EXIT_NOT_STARTED", "EXIT_REFUSED", "MAX_LINES", "run_session"]
