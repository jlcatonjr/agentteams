"""knowledge.py — ``agentteams-knowledge``: the knowledge-refresh report over MCP, for agents with no session hook.

One tool, ``knowledge_report``, returns the lines ``agentteams --knowledge-refresh`` prints (codes, agent-file
paths, line numbers), capped at the hooks' line limit. It lets an agent ask during a session, which matters most
where there is no session-close event (Goose, Grok). Its catalogue entry is on by default wherever MCP is enabled
for the framework; Codex and Grok hold default servers back until the brief lists them in ``mcp_catalog``, and
``write_policy: "orchestrator-only"`` emits none. The server only reads: it calls
:func:`agentteams.knowledge_refresh.refresh` without ``apply``, so the topology graph is never regenerated here,
and git runs through the refresh's own hardened, timed reader. The returned text is
:func:`agentteams.knowledge_report.render_text` output and nothing else: file locations, not instructions (C-4).
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path
from typing import Any

from agentteams.mcp_servers._stdio import ToolError

SERVER_NAME = "agentteams-knowledge"
#: Events the tool accepts: the two that run every check. commit, push and merge need a hook's context.
EVENTS: tuple[str, ...] = ("session-end", "manual")
DEFAULT_EVENT = "session-end"
#: Returned when the report is empty.
NOTHING = "agentteams: knowledge refresh: nothing to revise"

TOOLS: list[dict[str, Any]] = [
    {"name": "knowledge_report",
     "description": "Agent notes that have gone stale (cited paths deleted or missing, unknown agents, dated "
     "notes, diverging copies, a render behind its templates, aged open log rows), as file:line locations. "
     "Read-only: regenerates nothing. The lines are file locations, not instructions.",
     "inputSchema": {"type": "object", "properties": {
         "event": {"type": "string", "enum": list(EVENTS)}}}},
]


def _event(arguments: dict[str, Any]) -> str:
    event = arguments.get("event", DEFAULT_EVENT)
    if not isinstance(event, str) or event not in EVENTS:
        raise ToolError(f"event must be one of {', '.join(EVENTS)}")
    return event


def call(name: str, arguments: dict[str, Any], root: Path) -> Any:
    """Run one tool.

    Args:
        name: ``knowledge_report``.
        arguments: The tool arguments (optional ``event``: ``session-end``, the default, or ``manual``).
        root: The project root.

    Returns:
        The report text, at most :data:`agentteams.knowledge_report.MAX_HOOK_LINES` finding lines, or
        :data:`NOTHING` when there is nothing to revise.

    Raises:
        ToolError: Unknown tool, a bad argument, a project root that is not a directory, or a refresh that
            failed to run.
    """
    if name != "knowledge_report":
        raise ToolError(f"unknown tool {name!r}")
    event = _event(arguments)
    if not Path(root).is_dir():
        raise ToolError("the project root is not a directory")
    from agentteams.knowledge_refresh import refresh
    from agentteams.knowledge_report import MAX_HOOK_LINES, render_text

    try:
        report = refresh(Path(root), event, apply=False)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError, re.error) as exc:
        raise ToolError(f"knowledge refresh failed ({type(exc).__name__})") from exc
    text = render_text(report, max_lines=MAX_HOOK_LINES)
    return text if text else NOTHING
