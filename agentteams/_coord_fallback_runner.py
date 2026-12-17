"""_coord_fallback_runner.py — disabled in 1.6.3: no headless worker is ever started.

The 1.6.2 runner started an unattended ``claude`` or ``codex`` for unsigned bus messages. A version limited to messages
with a verified directive is planned for 1.7.0. The names below stay so that callers keep working.
"""

from __future__ import annotations

from typing import Any

DEFAULT_FALLBACK_MAX_CONCURRENT = 2
DISABLED_NOTICE = ("--fallback-runner is ignored: agentteams 1.6.3 disabled it because it started unattended workers for "
                   "unsigned messages. Remove it from the daemon's command or launchd job.")

__all__ = ["DEFAULT_FALLBACK_MAX_CONCURRENT", "DISABLED_NOTICE", "resolve_fallback_runner", "spawn_headless_fallback"]


def resolve_fallback_runner(configured: list[str] | None = None, **_options: Any) -> list[str] | None:
    """Return None whatever is *configured*, so every caller takes its no-runner path.

    Args:
        configured: Ignored.

    Returns:
        None.
    """
    return None


def spawn_headless_fallback(*_args: Any, **_options: Any) -> dict[str, Any]:
    """Refuse to start a worker.

    Raises:
        RuntimeError: Always.
    """
    raise RuntimeError(DISABLED_NOTICE)
