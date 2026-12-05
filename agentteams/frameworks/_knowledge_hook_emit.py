"""Emission of the optional knowledge-refresh session hooks.

Two files, for every Claude team (:func:`knowledge_hook_files`):

* ``.claude/hooks/knowledge-refresh-stop.py`` — the launcher. On a Stop event it runs
  ``python -m agentteams.knowledge_refresh --stop-hook`` and relays the answer.
* ``.claude/settings.knowledge.example.json`` — the ``Stop`` block an operator may merge.

It follows the conventions of :mod:`agentteams.frameworks._work_summary_hook_emit`: inert until an
operator merges the example (agentteams never writes ``settings.json``); its own example file, so
wiring the constitutional gate cannot switch it on; and the example's command carries the
launcher's SHA-256 and runs the installed script only when it still matches.

Unlike the work-summary hook it starts no model run. What the agent is asked, and the rule that it
is shown only finding codes, agent-file paths and line numbers, live in
:mod:`agentteams.knowledge_report` (the finding logic is in :mod:`agentteams.knowledge_refresh`).

**Where it does not run.** The launcher refuses an interpreter inside the project and an
``agentteams`` installed from inside the project, because a Stop hook is outside the sandbox. So a
project that is itself an editable install of agentteams gets no Stop-hook refresh unless
``AGENTTEAMS_PYTHON`` names an interpreter with a separate installation.

**Copilot and Codex** (:func:`session_hook_files`, called from
:meth:`agentteams.frameworks.base.FrameworkAdapter.extra_output_files`) get a kit beside the agents,
in ``references/knowledge-hooks/``: the same launcher, as ``knowledge-refresh-session.py``, and one
example for the vendor. Nothing is written where the vendor loads hooks (``.github/hooks/``,
``.codex/hooks.json``): the operator copies the example there. Every other framework gets nothing.

**Not yet pinned.** The launcher and this module belong in the integrity manifest with the other
hook emitters. Recording them there re-records a trust root, which is an operator action.
"""

from __future__ import annotations

import hashlib
from typing import Any

LAUNCHER_REL = "../hooks/knowledge-refresh-stop.py"
EXAMPLE_REL = "../settings.knowledge.example.json"
#: Placeholder in the example's command, replaced by the SHA-256 of the launcher as emitted.
DIGEST_PLACEHOLDER = "__LAUNCHER_SHA256__"


def knowledge_hook_files(manifest: dict[str, Any]) -> list[tuple[str, str]]:
    """Return the knowledge-refresh launcher and its settings example.

    Args:
        manifest: The team manifest (unused today; every Claude team gets the pair).

    Returns:
        ``(relative_path, content)`` tuples, relative to the agents directory. Empty when either
        shipped asset is missing (both or neither, so an example never points at a launcher that
        was not emitted).

    Raises:
        Nothing.
    """
    del manifest
    from agentteams.frameworks.claude import _read_template_asset  # lazy: claude.py imports this module

    launcher = _read_template_asset("hooks/knowledge-refresh-stop.py")
    example = _read_template_asset("hooks/settings.knowledge.example.json")
    if not launcher or not example or DIGEST_PLACEHOLDER not in example:
        return []
    example = example.replace(DIGEST_PLACEHOLDER, hashlib.sha256(launcher.encode("utf-8")).hexdigest())
    return [(LAUNCHER_REL, launcher), (EXAMPLE_REL, example)]


def optional_hook_files(manifest: dict[str, Any]) -> list[tuple[str, str]]:
    """Return every optional hook pair a Claude team gets besides the work-summary hook.

    One call for the Claude adapter, which has no line budget left for one call per hook: the gate
    firing counter (:mod:`agentteams.frameworks._gate_firing_hook_emit`, for a team with
    ``devops-bloat``) and the knowledge-refresh Stop hook. Each keeps its own example file.

    Args:
        manifest: The team manifest.

    Returns:
        ``(relative_path, content)`` tuples, relative to the agents directory.

    Raises:
        Nothing.
    """
    from agentteams.frameworks._coord_hook_emit import coord_hook_files
    from agentteams.frameworks._gate_firing_hook_emit import gate_firing_hook_files

    return list(gate_firing_hook_files(manifest)) + knowledge_hook_files(manifest) + coord_hook_files(manifest)


#: The Copilot/Codex kit, relative to the agents directory (inert: an operator copies the example).
KIT_DIR_REL = "references/knowledge-hooks"
SESSION_LAUNCHER_REL = f"{KIT_DIR_REL}/knowledge-refresh-session.py"
#: Framework id -> (shipped example asset, emitted example path). Each example names the launcher by
#: its path inside the project, which follows from that framework's agents directory.
SESSION_KITS: dict[str, tuple[str, str]] = {
    "copilot-vscode": ("hooks/copilot-knowledge-hooks.example.json", f"{KIT_DIR_REL}/copilot-hooks.example.json"),
    "copilot-cli": ("hooks/copilot-knowledge-hooks.example.json", f"{KIT_DIR_REL}/copilot-hooks.example.json"),
    "codex": ("hooks/codex-knowledge-hooks.example.json", f"{KIT_DIR_REL}/codex-hooks.example.json"),
}


def session_hook_files(framework_id: str, manifest: dict[str, Any]) -> list[tuple[str, str]]:
    """Return the knowledge-refresh session-hook kit for a Copilot or Codex team.

    The kit is the launcher and one example for the vendor, both under :data:`KIT_DIR_REL` beside
    the agents. Nothing is emitted where the vendor loads hooks; the example says where to copy it.

    Args:
        framework_id: The adapter's framework id.
        manifest: The team manifest (unused today; every team of a listed framework gets the kit).

    Returns:
        ``(relative_path, content)`` tuples, relative to the agents directory: two for
        ``copilot-vscode``, ``copilot-cli`` and ``codex``, none for any other framework (Claude has
        :func:`knowledge_hook_files`). Empty when a shipped asset is missing.

    Raises:
        Nothing.
    """
    del manifest
    kit = SESSION_KITS.get(framework_id)
    if kit is None:
        return []
    from agentteams.frameworks.claude import _read_template_asset  # lazy: claude.py imports base.py

    asset, example_rel = kit
    launcher = _read_template_asset("hooks/knowledge-refresh-stop.py")
    example = _read_template_asset(asset)
    if not launcher or not example or DIGEST_PLACEHOLDER not in example:
        return []
    example = example.replace(DIGEST_PLACEHOLDER, hashlib.sha256(launcher.encode("utf-8")).hexdigest())
    return [(SESSION_LAUNCHER_REL, launcher), (example_rel, example)]


__all__ = [
    "DIGEST_PLACEHOLDER", "EXAMPLE_REL", "KIT_DIR_REL", "LAUNCHER_REL", "SESSION_KITS", "SESSION_LAUNCHER_REL",
    "knowledge_hook_files", "optional_hook_files", "session_hook_files",
]
