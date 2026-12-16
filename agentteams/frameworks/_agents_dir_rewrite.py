"""Rewrite ``.github/agents`` to an adapter's own agents directory, line by line.

Templates are authored with Copilot's layout (``.github/agents``). Non-Copilot adapters used to run a
blanket ``replace`` that also hit lines listing *several* surfaces' agents directories (for example
the security agent's list of agent-file globs, or the governed-workspace definition), turning the
Copilot entry into the adapter's own directory and dropping Copilot from the list. A line that names
another surface's agents directory is a cross-surface list and is left alone; every other line is
rewritten exactly as before.
"""

from __future__ import annotations

import re

__all__ = ["COPILOT_AGENTS_DIR", "is_cross_surface_line", "rewrite_agents_dir"]

COPILOT_AGENTS_DIR = ".github/agents"

_OTHER_SURFACE_RE = re.compile(
    r"\.claude/agents|\.goose/recipes|\.codex/agents|\.grok/agents|\.agentteams-wasm/agents"
    r"|(?<![\w.-])\.agents/"
    r"|\.github/agents/\*\.agent\.md"
)


def is_cross_surface_line(line: str) -> bool:
    """Whether *line* names an agents directory of a surface other than Copilot.

    Args:
        line: One line of text.

    Returns:
        True when the line mentions ``.claude/agents``, ``.goose/recipes``, ``.codex/agents``,
        ``.grok/agents``, ``.agentteams-wasm/agents`` or ``.agents/`` as a path component.

    Raises:
        Nothing.
    """
    return _OTHER_SURFACE_RE.search(line) is not None


def rewrite_agents_dir(text: str, target: str) -> str:
    """Replace ``.github/agents`` with *target* on every line that is not a cross-surface list.

    Args:
        text: The rendered body.
        target: The adapter's own agents directory (for example ``.codex/agents``).

    Returns:
        *text* with own-team ``.github/agents`` references rewritten; line endings are kept.

    Raises:
        Nothing.
    """
    if COPILOT_AGENTS_DIR not in text:
        return text
    return "".join(
        line if is_cross_surface_line(line) else line.replace(COPILOT_AGENTS_DIR, target)
        for line in text.splitlines(keepends=True)
    )
