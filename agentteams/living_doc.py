"""living_doc.py — living-document policy conformance over emitted agent files.

The policy is constitutional in every generated team: no dated audit snapshots,
no resolved-issue archaeology, no dated fix logs, and no hardcoded volatile
state in agent prose. Until now the module emitted the rule and shipped no
instrument for it.

Scope was set by measurement, not assumption. Over the module's own emitted
teams a date scan returns 65 signals across all files and one true violation;
restricted to unfenced ``.agent.md`` prose it returns exactly that violation and
nothing else. Reference files and fenced regions carry legitimate dated data —
CVE feeds, generation stamps — and fenced content is re-rendered on every
update, so it cannot go stale in the way the policy forbids.

The policy's fourth prohibition is deliberately not checked here. Whether a
value is *volatile* is a claim about the future, and no scan of a snapshot
settles it; that one stays with the agent's judgment.

Carved out of ``audit.py`` to keep that module under the CH-07 line ceiling.
"""

from __future__ import annotations

import re

__all__ = ["unfenced_spans", "find_dated_prose", "DATE_RE"]

FENCE_RE = re.compile(r"<!-- AGENTTEAMS:(BEGIN|END)[^>]*-->")
DATE_RE = re.compile(r"\b20\d{2}-\d{2}-\d{2}\b")


def unfenced_spans(text: str) -> list[tuple[int, int]]:
    """Return (start, end) spans of *text* lying outside AGENTTEAMS fences.

    Args:
        text: Full file content.

    Returns:
        Spans outside any fence, in document order.
    """
    spans: list[tuple[int, int]] = []
    cursor = 0
    for m in FENCE_RE.finditer(text):
        if m.group(1) == "BEGIN":
            spans.append((cursor, m.start()))
        else:
            cursor = m.end()
    spans.append((cursor, len(text)))
    return spans


def _is_agent_file(path: str, agent_ext: str) -> bool:
    """Whether *path* (relative to the agents directory) is an agent file with extension *agent_ext*."""
    if path.endswith(".agent.md"):
        return True
    # The names that sit beside agents and are not agents (matters for Claude, whose agent files are
    # plain ``.md``): one list, owned by learned_blocks, which is a pinned file and so is not edited.
    from agentteams.learned_blocks import _NOT_AGENT_FILES

    return (agent_ext != ".agent.md" and path.endswith(agent_ext) and "/" not in path
            and path not in _NOT_AGENT_FILES and not path.startswith("."))


def _prose_spans(text: str) -> list[tuple[int, int]]:
    """Spans of agent-written and project-written prose in a recipe or TOML agent."""
    from agentteams import knowledge_refs as kr

    spans: list[tuple[int, int]] = []
    offset = 0
    regions = kr.classify_lines(text, markdown=False)
    for i, line in enumerate(text.splitlines(keepends=True)):
        if i < len(regions) and regions[i] in (kr.LEARNED, kr.PROJECT):
            spans.append((offset, offset + len(line)))
        offset += len(line)
    return spans


def find_dated_prose(file_map: dict[str, str], agent_ext: str = ".agent.md") -> list[tuple[str, str, str]]:
    """Find dated content in unfenced agent prose.

    Until 1.4 only ``*.agent.md`` was read, so the check never ran for a Claude, Goose or Codex
    team (2026-12-02 investigation: 15 dated passages in one Claude team, none reported). Pass the
    framework's agent-file extension to cover it. In a recipe or TOML agent only the learned-notes
    block and the Project-Specific regions are prose; the rest of the file is structure.

    Args:
        file_map: Rendered file content keyed by path relative to the agents directory.
        agent_ext: The framework's agent-file extension (``.agent.md``, ``.md``, ``.yaml``, ``.toml``).

    Returns:
        Tuples of (path, date, containing line), at most one per date per file.
    """
    hits: list[tuple[str, str, str]] = []
    for path, content in sorted(file_map.items()):
        if not _is_agent_file(path, agent_ext):
            continue
        if "references/" in path or ".reference." in path:
            continue
        spans = unfenced_spans(content) if path.endswith(".md") else _prose_spans(content)
        seen: set[str] = set()
        for m in DATE_RE.finditer(content):
            if not any(a <= m.start() < b for a, b in spans):
                continue
            stamp = m.group(0)
            if stamp in seen:
                continue
            seen.add(stamp)
            start = content.rfind("\n", 0, m.start()) + 1
            end = content.find("\n", m.end())
            line = content[start : end if end > 0 else len(content)]
            hits.append((path, stamp, line.strip()))
    return hits
