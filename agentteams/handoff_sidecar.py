"""handoff_sidecar.py: ``references/runtime-handoffs.json``, the typed handoff edges kept beside an agents dir.

An adapter's ``handoff_delivery_mode()`` says what happens to a team's typed handoff edges:

* ``native``: they stay in the agent files (copilot-vscode, goose, codex);
* ``manifest``: they go to this sidecar (agents-md, grok, wasm);
* ``none``: they are not written anywhere (claude, copilot-cli, antigravity; operator decision, 2026-12-15). No
  runtime ever read the file those three used to get.

The sidecar has two homes. Native generation writes ``<agents dir>/references/``; interop and pinned sync write
``<agents dir>/../references/``, and interop reads back only the second. Interop still reads an existing sidecar of a
``none`` source, so a team projected by an older version keeps its edges. Where there is none, the edges are gone from
that surface: they are not rebuilt from body text, whose ``@slug`` mentions carry no label, prompt or ``send`` flag.
The notice functions here say so instead of dropping them silently.

The deletion of a retired sidecar on ``--update`` is in :mod:`agentteams.cli.retire_handoff_sidecar`.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from agentteams.frameworks.base import FrameworkAdapter
from agentteams.frameworks.registry import FRAMEWORKS, agents_dir_for

#: The sidecar's path relative to the directory that holds it (an agents dir, or its parent for interop).
SIDECAR_REL = "references/runtime-handoffs.json"


def delivery_mode(framework: str) -> str:
    """Return a framework's handoff delivery mode.

    Args:
        framework: A framework id (any string; ``canonical`` and unknown ids have no adapter).

    Returns:
        ``native``, ``manifest`` or ``none``; ``""`` for an id with no adapter.

    Raises:
        Nothing.
    """
    adapter_cls = FRAMEWORKS.get(framework)
    return adapter_cls().handoff_delivery_mode() if adapter_cls else ""


def refresh_paths(adapter: FrameworkAdapter) -> set[str]:
    """Return the sidecar path when *adapter* emits it, for the files ``--update`` and ``--check`` treat as live.

    Args:
        adapter: The framework adapter being rendered.

    Returns:
        ``{SIDECAR_REL}`` for a ``manifest`` adapter, else an empty set.

    Raises:
        Nothing.
    """
    return {SIDECAR_REL} if adapter.handoff_delivery_mode() == "manifest" else set()


def interop_sidecar(agents_dir: Path) -> Path:
    """Return the sidecar path interop reads and writes for *agents_dir*.

    Args:
        agents_dir: A team's agents directory.

    Returns:
        ``<agents_dir>/../references/runtime-handoffs.json``.

    Raises:
        Nothing.
    """
    return agents_dir.parent / SIDECAR_REL


def read_interop_sidecar(agents_dir: Path) -> dict[str, list[dict[str, Any]]]:
    """Read the interop sidecar of *agents_dir* as CAI handoffs.

    The file has the shape
    ``{"agents": [{"agent": "slug", "handoffs": [{"label", "agent", "prompt", "send"}]}]}``.

    Args:
        agents_dir: A team's agents directory.

    Returns:
        ``{slug: [{"to", "label", "prompt", "send"}]}``, empty when the file is absent, unreadable or not that shape.

    Raises:
        Nothing.
    """
    sidecar = interop_sidecar(agents_dir)
    if not sidecar.is_file():
        return {}
    try:
        data = json.loads(sidecar.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    entries = data.get("agents") if isinstance(data, dict) else None
    by_slug: dict[str, list[dict[str, Any]]] = {}
    for entry in entries if isinstance(entries, list) else []:
        if not isinstance(entry, dict):
            continue
        slug, raw = str(entry.get("agent", "")).strip(), entry.get("handoffs")
        normalized = [
            {
                "to": str(h.get("agent", "")).strip(),
                "label": h.get("label") or None,
                "prompt": str(h.get("prompt", "") or ""),
                "send": bool(h.get("send", False)),
            }
            for h in (raw if isinstance(raw, list) else [])
            if isinstance(h, dict) and str(h.get("agent", "")).strip()
        ]
        if slug and normalized:
            by_slug[slug] = normalized
    return by_slug


def merge_sidecar_handoffs(agents: list[dict[str, Any]], agents_dir: Path) -> None:
    """Merge the interop sidecar's handoffs into exported agents, in place.

    Only an agent with no inline handoffs takes the sidecar's: inline edges always win.

    Args:
        agents: CAI agent entries exported from *agents_dir*.
        agents_dir: The agents directory they were exported from.

    Returns:
        None.

    Raises:
        Nothing.
    """
    by_slug = read_interop_sidecar(agents_dir)
    for agent in agents:
        if not agent.get("handoffs") and agent.get("slug", "") in by_slug:
            agent["handoffs"] = by_slug[agent["slug"]]


def write_interop_sidecar(
    target_dir: Path, framework: str, entries: list[dict[str, Any]], *, dry_run: bool, overwrite: bool,
) -> tuple[Path, bool]:
    """Write the sidecar a ``manifest`` interop target receives (the shape native generation emits).

    Args:
        target_dir: The target agents directory.
        framework: The target framework id.
        entries: ``[{"agent": slug, "handoffs": [{"label", "agent", "prompt", "send"}]}]``.
        dry_run: Report without writing.
        overwrite: Replace an existing sidecar.

    Returns:
        ``(path, written)``; ``written`` is False when an existing file was kept.

    Raises:
        OSError: The file cannot be written.
    """
    sidecar = interop_sidecar(target_dir)
    if sidecar.exists() and not overwrite:
        return sidecar, False
    if not dry_run:
        payload = {"schema_version": "1.0", "framework": framework, "project_name": "InteropProject",
                   "agents": entries}
        sidecar.parent.mkdir(parents=True, exist_ok=True)
        sidecar.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return sidecar, True


def align_undelivered(native_agents: dict[str, dict[str, Any]], cai: dict[str, Any], target_dir: Path) -> None:
    """Leave handoffs out of the "is this agent file unchanged" comparison for a ``none`` target, in place.

    A ``none`` target's files never carry handoffs, so a difference there is not a difference in the file. Without
    this, every agent with a handoff would be re-rendered on each sync and lose its project-specific front matter.
    Handoffs written into the agent file itself still count as a difference.

    Args:
        native_agents: ``{slug: CAI agent}`` exported from *target_dir*; aligned entries take the canonical edges.
        cai: The canonical document about to be projected.
        target_dir: The target agents directory.

    Returns:
        None.

    Raises:
        Nothing.
    """
    from_sidecar = read_interop_sidecar(target_dir)
    for agent in cai.get("agents", []):
        slug = str(agent.get("slug", "")).strip()
        native = native_agents.get(slug)
        if native is not None and (not native.get("handoffs") or native["handoffs"] == from_sidecar.get(slug)):
            native["handoffs"] = agent.get("handoffs")


def keep_undelivered(
    native_cai: dict[str, Any], baseline: dict[str, Any] | None, framework: str, agents_dir: Path,
) -> None:
    """Stop a missing sidecar from reading as "the team deleted its handoffs" in pinned sync, in place.

    For a ``none`` framework with no interop sidecar, an agent without handoffs takes the ones in its sync baseline.
    The classifier then sees no change there. Without this, a pin whose old sidecar was removed would empty the hub's
    edges, and the next projection would remove them from every framework that keeps them inline.

    Args:
        native_cai: The framework's exported CAI document.
        baseline: The framework's sync baseline (``None`` when there is none).
        framework: The framework id.
        agents_dir: The framework's agents directory.

    Returns:
        None.

    Raises:
        Nothing.
    """
    if baseline is None or delivery_mode(framework) != "none" or interop_sidecar(agents_dir).is_file():
        return
    recorded = {a.get("slug"): a.get("handoffs") for a in baseline.get("agents") or [] if isinstance(a, dict)}
    for agent in native_cai.get("agents") or []:
        if not agent.get("handoffs") and recorded.get(agent.get("slug")):
            agent["handoffs"] = recorded[agent.get("slug")]


def _source_framework(detected: str, source_dir: Path) -> str:
    """*detected*, corrected to the ``none`` framework the team's build log names.

    Path detection takes a copilot-cli team (``.github/agents``) for copilot-vscode and an antigravity team
    (``.agents/agents``) for agents-md. The log only words a notice here; it decides nothing else.
    """
    try:
        log = json.loads((source_dir / "references" / "build-log.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return detected
    recorded = log.get("framework") if isinstance(log, dict) else None
    return recorded if isinstance(recorded, str) and delivery_mode(recorded) == "none" else detected


def source_loss_notices(cai: dict[str, Any], source_dir: Path) -> list[str]:
    """Say when a ``none`` source gave no typed handoff edges, so a flat result is never silent.

    Args:
        cai: The exported CAI document.
        source_dir: The directory it was exported from.

    Returns:
        One notice, or none when the source delivers handoffs, has fewer than two agents, or gave some edges.

    Raises:
        Nothing.
    """
    detected, agents = str(cai.get("source_framework") or ""), cai.get("agents") or []
    framework = _source_framework(detected, source_dir)
    if delivery_mode(framework) != "none" or len(agents) < 2 or any(a.get("handoffs") for a in agents):
        return []
    sidecar = interop_sidecar(source_dir)
    unread = delivery_mode(detected) == "native" and sidecar.is_file()
    state = (f"was not read (the source was taken for {detected}; pass --interop-source-framework {framework})"
             if unread else "is absent or has none")
    notice = (f"[HANDOFFS] no typed handoff edges were recovered from this {framework} team: its agent files do not "
              f"carry them and {sidecar} {state}. @mentions in the agent text are "
              "kept as text, but nothing is wired from them. To keep the edges, generate the target from the brief "
              "or use a copilot-vscode, goose or codex team as the source.")
    if (source_dir / SIDECAR_REL).is_file():
        notice += f" {source_dir / SIDECAR_REL} (written by native generation) has never been read by this command."
    return [notice]


def convert_loss_notices(source_dir: Path, agent_count: int, target_framework: str) -> list[str]:
    """Say when ``--convert-from`` reads a ``none`` source into a target that keeps handoffs in its agent files.

    Conversion has never read a sidecar, so the target is always flat.

    Args:
        source_dir: The source agents directory.
        agent_count: How many agents the source has.
        target_framework: The target framework id.

    Returns:
        One notice, or none.

    Raises:
        Nothing.
    """
    from agentteams.interop_helpers import detect_framework

    source = _source_framework(detect_framework(source_dir), source_dir)
    if agent_count < 2 or delivery_mode(source) != "none" or delivery_mode(target_framework) != "native":
        return []
    return [f"[HANDOFFS] a {source} team's files carry no typed handoff edges, so the {target_framework} team is flat "
            "(no handoffs or delegation). Generate it from the brief, or convert a copilot-vscode team, to have them."]


def target_loss_notices(cai: dict[str, Any], framework: str, target_dir: Path) -> list[str]:
    """Say when a ``none`` target leaves out the source's typed handoff edges.

    Args:
        cai: The CAI document imported into the target.
        framework: The target framework id.
        target_dir: The target agents directory.

    Returns:
        One notice, or none when the target delivers handoffs or the source has none.

    Raises:
        Nothing.
    """
    edges = sum(len(a.get("handoffs") or []) for a in cai.get("agents") or [])
    if not edges or delivery_mode(framework) != "none":
        return []
    notice = (f"[HANDOFFS] {edges} typed handoff edge(s) are not carried to {framework}, which has no place for them; "
              "keep the source team (or its canonical copy) if you will convert again.")
    if os.path.lexists(interop_sidecar(target_dir)):
        notice += (f" {interop_sidecar(target_dir)} was left as it is and is no longer updated; a later export from "
                   "this team still reads it, so delete it if its edges are out of date.")
    return [notice]


def other_surface_using(path: Path, project_root: Path, agents_dir: Path) -> str | None:
    """Return another installed surface that writes or reads the sidecar at *path*.

    A surface counts as installed when its default agents directory holds a build log or an agent file. Each
    ``manifest`` surface writes ``<its agents dir>/references/``; every ``manifest`` or ``none`` surface is read (and
    ``manifest`` ones are written) by interop at ``<its agents dir>/../references/``.

    Args:
        path: The sidecar path.
        project_root: The project root.
        agents_dir: The agents directory the caller is updating (a different directory of the same framework counts).

    Returns:
        The framework id, or ``None``.

    Raises:
        Nothing.
    """
    def real(p: Path) -> str:
        return os.path.realpath(p)

    for framework, adapter_cls in FRAMEWORKS.items():
        adapter = adapter_cls()
        mode, other = adapter.handoff_delivery_mode(), agents_dir_for(framework, project_root)
        if mode == "native" or not other.is_dir():
            continue
        writes = mode == "manifest" and real(other / SIDECAR_REL) == real(path)
        reads = real(other) != real(agents_dir) and real(interop_sidecar(other)) == real(path)
        installed = (other / "references" / "build-log.json").is_file() or any(
            other.glob(f"*{adapter.get_file_extension('agent')}"))
        if installed and (writes or reads):
            return framework
    return None
