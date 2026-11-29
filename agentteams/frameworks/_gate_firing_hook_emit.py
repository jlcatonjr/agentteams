"""Emission of the optional gate firing counter for Claude teams.

Two files, for a team that has a ``devops-bloat`` agent (the reader of the counts):

* ``.claude/hooks/gate-firing-counter.py`` — a ``PreToolUse`` hook on the Agent tool that appends one
  row per agent call (time, agent slug, session hash) to a file outside the project.
* ``.claude/settings.gatefirings.example.json`` — the block an operator may merge to switch it on.

It is inert until an operator merges the example (agentteams never writes ``settings.json``), and the
example is a separate file, so wiring the constitutional gate cannot switch it on. The script records
and does nothing else: it never blocks a call and starts no process. Once wired it runs on every agent
call outside the OS sandbox, so its template and this module are pinned in the integrity manifest.
"""

from __future__ import annotations

import hashlib
from typing import Any

READER_SLUG = "devops-bloat"
COUNTER_REL = "../hooks/gate-firing-counter.py"
EXAMPLE_REL = "../settings.gatefirings.example.json"
#: Placeholder in the example's command, replaced by the SHA-256 of the counter as emitted.
DIGEST_PLACEHOLDER = "__COUNTER_SHA256__"


def gate_firing_hook_files(manifest: dict[str, Any]) -> list[tuple[str, str]]:
    """Return the counter and its settings example for a team with a ``devops-bloat`` agent.

    Args:
        manifest: The team manifest; ``agent_slug_list`` decides whether anything is emitted.

    Returns:
        ``(relative_path, content)`` tuples, relative to the agents directory. Empty when the team
        has no ``devops-bloat`` agent or either shipped asset is missing (both or neither, so an
        example never points at a script that was not emitted). The example's command carries the
        script's SHA-256 and runs the installed script only when it still matches.
    """
    slugs = manifest.get("agent_slug_list") or []
    if not any(slug == READER_SLUG for slug in slugs if isinstance(slug, str)):
        return []
    from agentteams.frameworks.claude import _read_template_asset  # lazy: claude.py imports this module

    counter = _read_template_asset("hooks/gate-firing-counter.py")
    example = _read_template_asset("hooks/settings.gatefirings.example.json")
    if not counter or not example or DIGEST_PLACEHOLDER not in example:
        return []
    example = example.replace(DIGEST_PLACEHOLDER, hashlib.sha256(counter.encode("utf-8")).hexdigest())
    return [(COUNTER_REL, counter), (EXAMPLE_REL, example)]


__all__ = ["COUNTER_REL", "DIGEST_PLACEHOLDER", "EXAMPLE_REL", "READER_SLUG", "gate_firing_hook_files"]
