"""terminal.py — the one operator-only check shared by ``send`` and ``install``: no agent session, and a terminal.

The agent-session markers are ``agentteams.update_lock.INVOKER_ENV_MARKERS``, read through ``detect_invoker``;
``send.sh.template`` lists the same names (a test keeps them equal). Integrity-pinned. Stdlib only.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Mapping


class OperatorRefused(RuntimeError):
    """A run refused because it isn't the operator at their own terminal."""


def session_from(env: Mapping[str, str]) -> str | None:
    """The agent host *env* belongs to, or None for a terminal.

    Args:
        env: The environment.

    Returns:
        ``claude-code``, ``goose`` or ``codex``, or None.

    Raises:
        Nothing.
    """
    from agentteams.update_lock import detect_invoker

    who = detect_invoker(env)
    return None if who == "terminal" else who


def check_operator_terminal(session: Callable[[], str | None] | None = None,
                            isatty: Callable[[], bool] | None = None) -> None:
    """Refuse an agent session, then a missing terminal.

    Args:
        session: The agent-session detector (default: :func:`session_from` on ``os.environ``).
        isatty: Whether stdin and stdout are terminals (default: asks ``sys``).

    Raises:
        OperatorRefused: An agent-session marker is set, or stdin or stdout isn't a terminal.
    """
    if session is None:
        import os

        host = session_from(os.environ)
    else:
        host = session()
    if host:
        raise OperatorRefused(f"this is an agent session ({host}); the operator runs this from their own terminal")
    if not (isatty() if isatty is not None else sys.stdin.isatty() and sys.stdout.isatty()):
        raise OperatorRefused("stdin and stdout must be a terminal")
