"""_agent_stub_check.py — detect broken bridge stubs and guard sync against hub-stub overwrites.

A bridge stub (Claude subagent stub or Goose stub recipe) delegates to a canonical
agent file by naming its repository-relative path. A stub is valid only when the
target file exists inside the project root and holds real instructions (not itself
a stub, and never the stub file itself).

The canonical hub (``.agentteams/canonical/agents/``) must hold real instructions,
never a stub — otherwise pinned sync would project that stub over every surface.

Stdlib only.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from agentteams.frameworks.registry import FRAMEWORK_IDS, FRAMEWORKS, agents_dir_for
from agentteams.sync_pin import DEFAULT_CANONICAL_REL, read_pin

__all__ = [
    "STUB_TARGET_RE",
    "doctor_agent_stub_lines",
    "is_stub_text",
    "refuse_hub_stub_overwrites",
    "stub_target_from_text",
]

#: Matches Claude subagent stubs and Goose bridged stub recipes.
STUB_TARGET_RE = re.compile(
    r"stub(?:\s+recipe)?\.\s+The canonical agent definition lives\s+"
    r"(?:in\s+the\s+source\s+framework\s+)?at:\s+(\S+)"
)

_AGENT_SUFFIXES = frozenset({".md", ".toml", ".yaml"})


def stub_target_from_text(text: str) -> str | None:
    """Return the canonical path named by a bridge stub, or ``None`` if not a stub."""
    m = STUB_TARGET_RE.search(text)
    if not m:
        return None
    cleaned = m.group(1).strip("`\"'")
    return cleaned or None


def is_stub_text(text: str) -> bool:
    """Return True when *text* is a bridge stub delegating to another agent file."""
    return stub_target_from_text(text) is not None


def _surface_dirs(root: Path, root_resolved: Path) -> list[Path]:
    """Return existing, deduplicated framework agent directories contained in *root*."""
    seen: set[Path] = set()
    dirs: list[Path] = []
    for fw in FRAMEWORK_IDS:
        d = agents_dir_for(fw, root)
        if d.is_symlink() or not d.is_dir():
            continue
        resolved = d.resolve()
        if not resolved.is_relative_to(root_resolved) or resolved in seen:
            continue
        seen.add(resolved)
        dirs.append(d)
    return dirs


def _hub_agent_dirs(root: Path, root_resolved: Path) -> list[Path]:
    """Return existing canonical hub ``agents/`` directories contained in *root*."""
    candidates = [root / DEFAULT_CANONICAL_REL / "agents"]
    pin_doc = read_pin(root)
    if isinstance(pin_doc, dict) and pin_doc.get("canonical_dir"):
        candidates.append(root / str(pin_doc["canonical_dir"]) / "agents")
    seen: set[Path] = set()
    dirs: list[Path] = []
    for d in candidates:
        if d.is_symlink() or not d.is_dir():
            continue
        resolved = d.resolve()
        if not resolved.is_relative_to(root_resolved) or resolved in seen:
            continue
        seen.add(resolved)
        dirs.append(d)
    return dirs


def _check_surface_stub(path: Path, target_rel: str, root: Path, root_resolved: Path) -> str | None:
    """Validate one surface stub; return a FAIL reason string or ``None`` if valid."""
    if Path(target_rel).is_absolute():
        return f"stub points to absolute path {target_rel!r}"
    raw_target = root / target_rel
    target_resolved = raw_target.resolve()
    if not target_resolved.is_relative_to(root_resolved):
        return f"stub points outside project root ({target_rel})"
    if target_resolved == path.resolve():
        return f"stub points to itself ({target_rel})"
    if not target_resolved.is_file():
        return f"stub points to missing file {target_rel}"
    target_text = target_resolved.read_text(encoding="utf-8", errors="replace")
    if stub_target_from_text(target_text) is not None:
        return f"stub points to another stub ({target_rel})"
    return None


def doctor_agent_stub_lines(root: Path) -> tuple[list[str], int]:
    """Check all framework agent files and the canonical hub for broken stubs.

    Fails when:
    - Any framework agent file is a stub pointing to itself, a missing file,
      a path outside the project root, or another stub.
    - Any canonical hub file under ``.agentteams/canonical/agents/`` is a stub.

    Returns:
        ``(lines, failure_count)`` for ``agentteams --doctor``.
    """
    root = Path(root)
    root_resolved = root.resolve()
    lines: list[str] = []

    for d in _surface_dirs(root, root_resolved):
        for entry in sorted(d.iterdir()):
            if entry.is_symlink() or not entry.is_file() or entry.suffix not in _AGENT_SUFFIXES:
                continue
            if not entry.resolve().is_relative_to(root_resolved):
                continue
            text = entry.read_text(encoding="utf-8", errors="replace")
            target_rel = stub_target_from_text(text)
            if target_rel is None:
                continue
            reason = _check_surface_stub(entry, target_rel, root, root_resolved)
            if reason is not None:
                rel = entry.relative_to(root).as_posix()
                lines.append(f"  ✗  FAIL {rel}: {reason}")

    for hub_dir in _hub_agent_dirs(root, root_resolved):
        for entry in sorted(hub_dir.glob("*.md")):
            if entry.is_symlink() or not entry.is_file():
                continue
            if not entry.resolve().is_relative_to(root_resolved):
                continue
            text = entry.read_text(encoding="utf-8", errors="replace")
            target_rel = stub_target_from_text(text)
            if target_rel is not None:
                rel = entry.relative_to(root).as_posix()
                lines.append(
                    f"  ✗  FAIL {rel}: canonical hub agent is a stub pointing to {target_rel} "
                    "(hub must hold real instructions)"
                )

    return lines, len(lines)


def refuse_hub_stub_overwrites(
    root: Path,
    canonical_cai: dict[str, Any],
    frameworks: list[str],
) -> None:
    """Refuse to project a canonical hub stub over any existing real agent body.

    Raises:
        ValueError: If any agent in *canonical_cai* has a stub body that would
            overwrite a non-empty, non-stub agent file on any target framework.
    """
    agents = canonical_cai.get("agents") if isinstance(canonical_cai, dict) else None
    if not agents:
        return
    stub_agents: list[tuple[str, str]] = []
    for agent in agents:
        if not isinstance(agent, dict) or not agent.get("slug"):
            continue
        target_rel = stub_target_from_text(str(agent.get("body_markdown") or ""))
        if target_rel is not None:
            stub_agents.append((str(agent["slug"]), target_rel))
    if not stub_agents:
        return

    root = Path(root)
    root_resolved = root.resolve()
    blocked: list[str] = []
    for fw in frameworks:
        agents_dir = agents_dir_for(fw, root)
        if agents_dir.is_symlink() or not agents_dir.is_dir():
            continue
        if not agents_dir.resolve().is_relative_to(root_resolved):
            continue
        ext = FRAMEWORKS[fw]().get_file_extension("agent")
        for slug, target_rel in stub_agents:
            dest = agents_dir / f"{slug}{ext}"
            if dest.is_symlink() or not dest.is_file():
                continue
            if not dest.resolve().is_relative_to(root_resolved):
                continue
            existing = dest.read_text(encoding="utf-8", errors="replace")
            if existing.strip() and stub_target_from_text(existing) is None:
                blocked.append(f"{fw}/{dest.name} (hub stub points to {target_rel})")

    if blocked:
        raise ValueError(
            "refusing to sync, nothing was written: canonical hub holds stub(s) that would overwrite "
            f"real agent body file(s) ({', '.join(blocked)}). Restore real instructions in the "
            "canonical hub or pin before syncing."
        )
