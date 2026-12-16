"""interop_helpers.py — helper functions extracted from interop.py (CH-07).

A.3/A.4 helpers for escape-hatch capture, reference walking, raw-front-matter
serialization, and sidecar handoff merging. Extracted to keep interop.py under
the 1000-line CH-07 module ceiling.
"""

from __future__ import annotations

import functools
import json
import os
import re
import sys
import warnings
from pathlib import Path
from typing import Any

from agentteams.backup import BACKUP_DIR_NAME
from agentteams.frameworks._grok_tool_scoping import GROK_EXACT_TOOLSET_KEYS
from agentteams.yaml_frontmatter import (
    FRONT_MATTER_MODEL_LINE_RE,
    parse_yaml_front_matter as _parse_yaml_front_matter,
)
from agentteams.slugs import SAFE_NAME_RE as _SAFE_SLUG_RE


# A.3: Escape-hatch capture for front-matter keys not already modeled.
# Keys that already have dedicated CAI fields and must NOT appear in
# raw_front_matter (they'd be redundant and could drift).
_MODELED_FM_KEYS = frozenset({
    "name", "description", "handoffs",
})



def json_safe(obj: Any) -> Any:
    """Recursively coerce a CAI value to JSON-serializable types.

    PyYAML parses an unquoted ISO date in agent front matter (``date: 2026-08-12``)
    as a ``datetime.date`` object, which then rides into ``raw_front_matter``. Left
    alone it raises ``TypeError: Object of type date is not JSON serializable`` at
    the first ``json.dumps`` — canonical materialize, sync baselines, interop
    bundles. Coercing dates/datetimes to ISO strings at the CAI boundary keeps the
    representation JSON-safe by construction for every downstream writer.

    Args:
        obj: A CAI value (any nesting of dicts, lists and scalars).

    Returns:
        The same structure with every date or datetime replaced by its ISO string.

    Raises:
        Nothing.
    """
    from datetime import date, datetime

    if isinstance(obj, dict):
        return {k: json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [json_safe(v) for v in obj]
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()
    return obj

def capture_escape_hatches(
    content: str, framework: str,
) -> tuple[dict[str, Any], str | None, str | None]:
    """Capture the three CAI schema escape hatches from front matter.

    Returns ``(raw_front_matter, capabilities_raw, model_hint)``:
    - ``raw_front_matter``: any front-matter key not in ``_MODELED_FM_KEYS``,
      preserving the original parsed value (dict from YAML).
    - ``capabilities_raw``: the original capability-string for the framework
      (e.g. the raw ``tools:`` line value), or ``None``.
    - ``model_hint``: the ``model:`` front-matter value if present, or ``None``.

    Called only from the standard Markdown path (``parse_agent_source``
    returned ``None``); goose recipes have no front matter.

    Note: ``tools`` and ``allowed-tools`` are NOT in ``_MODELED_FM_KEYS``
    because while they ARE modeled into ``capabilities.tool_scopes``, their
    raw value is needed for ``capabilities.raw`` — so they are intercepted
    here for the raw capture but excluded from ``raw_front_matter``.
    """
    yaml_text, _ = _parse_yaml_front_matter(content)
    if yaml_text is None:
        return {}, None, None

    # Use canonical.py's YAML loader (PyYAML when available, fallback otherwise)
    from agentteams.canonical import _load_yaml_block

    fm = _load_yaml_block(yaml_text)
    if not isinstance(fm, dict):
        return {}, None, None

    raw_front_matter: dict[str, Any] = {}
    cap_raw: str | None = None
    model_hint: str | None = None
    _cap_keys = {"tools", "allowed-tools"}

    for key, value in fm.items():
        if key in _MODELED_FM_KEYS:
            continue
        if key in _cap_keys:
            # Already modeled via capabilities.tool_scopes, but capture the
            # raw string for capabilities.raw.
            if cap_raw is None:
                cap_raw = str(value) if not isinstance(value, str) else value
            continue
        if key == "model":
            # model_hint: keep the first scalar if it's a string, or
            # join a list. Preserve as-is otherwise.
            if isinstance(value, str):
                model_hint = value
            elif isinstance(value, list) and value:
                model_hint = str(value[0]) if len(value) == 1 else json.dumps(value)
            else:
                model_hint = str(value) if value is not None else None
        raw_front_matter[key] = value

    return raw_front_matter, cap_raw, model_hint


def capture_references(source_dir: Path) -> list[dict[str, Any]]:
    """Walk a native team's ``references/`` directory into the CAI ``references``
    list (A.3, report section 4.1).

    Each file becomes ``{"rel_path": str, "content": str}`` — the same shape
    ``canonical.materialize_canonical`` writes and ``load_canonical`` reads back.
    Returns an empty list when no ``references/`` directory exists. Backup trees
    (``.agentteams-backups/``, where a governance-log repair keeps its copy of a
    private log) are left out, so they never reach the hub or a peer.
    """
    refs_dir = source_dir / "references"
    if not refs_dir.is_dir():
        return []
    refs: list[dict[str, Any]] = []
    for p in sorted(refs_dir.rglob("*")):
        if not p.is_file() or BACKUP_DIR_NAME in p.relative_to(refs_dir).parts:
            continue
        rel_path = str(p.relative_to(source_dir))
        try:
            content = p.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            # Binary or unreadable file — log and skip rather than crash the export.
            warnings.warn(
                f"references: skipping unreadable file {rel_path}", stacklevel=2
            )
            continue
        refs.append({"rel_path": rel_path, "content": content})
    return refs


#: Characters that end a line for a YAML or line-based front-matter parser.
_LINE_BREAK_RE = re.compile("[\r\n\v\f\x85\u2028\u2029]")
#: A front-matter key interop may restore: a plain identifier, so it can't carry YAML syntax or a line break.
_SAFE_FM_KEY_RE = re.compile(r"[A-Za-z][A-Za-z0-9_-]*")


def one_line(value: str) -> str:
    """A scalar safe to write on one front-matter line: whitespace runs that contain a line break become a space.

    A line break inside a value written into an imported agent's header would start a new line there, which
    every first-match front-matter parser reads as a key (e.g. a ``tools:`` line above the declared one).

    Args:
        value: The value to write.

    Returns:
        *value* unchanged when it has no line break; otherwise its words joined by single spaces.

    Raises:
        Nothing.
    """
    return " ".join(value.split()) if _LINE_BREAK_RE.search(value) else value


def safe_fm_key(key: Any) -> bool:
    """Whether a captured front-matter key may be restored on import (a plain identifier).

    Args:
        key: The captured key.

    Returns:
        True for ``[A-Za-z][A-Za-z0-9_-]*``.

    Raises:
        Nothing.
    """
    return isinstance(key, str) and _SAFE_FM_KEY_RE.fullmatch(key) is not None


#: What forces quoting: a YAML indicator first, ``: `` / `` #`` / a trailing ``:`` anywhere, a quote or backslash,
#: or surrounding whitespace. Anything else (letters in any script, ``—``, ``(copilot)``) is read back unchanged bare.
_NOT_PLAIN_RE = re.compile(r"""^[-?:,\[\]{}#&*!|>'"%@`\s]|: |\s#|:$|["'\\]|\s$""")


def quoted(value: Any) -> str:
    """A string as a one-line double-quoted YAML scalar that can't break out of its quotes.

    The rule interop has always used for descriptions and handoffs (``"`` becomes ``'``), plus line breaks
    collapsed (:func:`one_line`) and backslashes escaped, so a trailing ``\\`` can't swallow the closing quote.

    Args:
        value: The value to write.

    Returns:
        The quoted scalar.

    Raises:
        Nothing.
    """
    return '"' + one_line(str(value)).replace("\\", "\\\\").replace('"', "'") + '"'


def scalar(value: str) -> str:
    """A string as a YAML scalar: bare unless :data:`_NOT_PLAIN_RE` finds YAML syntax in it, else :func:`quoted`.

    Args:
        value: The value to write.

    Returns:
        The scalar text for one header line.

    Raises:
        Nothing.
    """
    value = one_line(value)
    return value if value and not _NOT_PLAIN_RE.search(value) else quoted(value)


def collapsed_prompt_notices(slug: str, handoffs: list[dict[str, Any]]) -> list[str]:
    """Notices for handoff prompts :func:`handoff_header_lines` writes on one line (their line breaks are lost).

    Args:
        slug: The agent's slug.
        handoffs: ``[{label, agent, prompt, send}]``.

    Returns:
        One notice per collapsed prompt.

    Raises:
        Nothing.
    """
    return [f"{slug}: multi-line handoff prompt to {h['agent']} written on one line"
            for h in handoffs if one_line(str(h["prompt"])) != str(h["prompt"])]


def handoff_header_lines(handoffs: list[dict[str, Any]]) -> list[str]:
    """The inline ``handoffs:`` block, in the shape ``FrameworkAdapter.extract_handoffs`` parses.

    Every string is written on one line (:func:`one_line`) with ``"`` replaced by ``'``, so a handoff label,
    agent or prompt can't break out of its quotes or onto a line of its own.

    Args:
        handoffs: ``[{label, agent, prompt, send}]``.

    Returns:
        The header lines, starting with ``handoffs:``.

    Raises:
        Nothing.
    """
    lines = ["handoffs:"]
    for h in handoffs:
        lines += [f"  - label: {quoted(h['label'])}", f"    agent: {quoted(h['agent'])}",
                  f"    prompt: {quoted(h['prompt'])}", f"    send: {'true' if h['send'] else 'false'}"]
    return lines


def serialize_raw_fm_key(key: str, value: Any) -> str:
    """Serialize a raw_front_matter key-value pair into a YAML header line.

    A.2: Restores captured escape-hatch front-matter keys (user-invocable,
    model, agents:, etc.) back into the import-side YAML header so framework
    adapters like _ensure_yaml_front_matter don't overwrite them with defaults.

    Handles scalars (``user-invocable: true``), flow lists
    (``model: ["Claude Opus 4.8 (copilot)"]``), and block lists
    (``agents:\\n  - slug1\\n  - slug2``).
    """
    if isinstance(value, bool):
        return f"{key}: {'true' if value else 'false'}"
    if isinstance(value, (int, float)):
        return f"{key}: {value}"
    if isinstance(value, str):
        return f"{key}: {scalar(value)}"  # one line; bare only when plainly safe, else quote-safe
    if isinstance(value, list):
        if not value:
            return f"{key}: []"
        # Use flow notation for short lists (model), block for longer ones (agents:)
        if len(value) <= 2 and all(isinstance(v, str) for v in value):
            items = ", ".join(quoted(v) for v in value)
            return f"{key}: [{items}]"
        # Block list
        lines = [f"{key}:"]
        for item in value:
            lines.append(f"  - {scalar(item)}" if isinstance(item, str) else f"  - {json.dumps(item)}")
        return "\n".join(lines)
    # Fallback: JSON-encode complex values
    return f"{key}: {json.dumps(value)}"


#: Targets whose ``model:`` vocabulary is Copilot's, not Claude's.
_COPILOT_MODEL_TARGETS = frozenset({"copilot-vscode", "copilot-cli"})


def drops_source_model(source_framework: str | None, target_framework: str) -> bool:
    """Whether a source agent's ``model:`` must be dropped rather than carried to the target.

    Generated Claude agents carry Claude model ids (``opus``, ``claude-fable-5-2``). Copilot reads its own model
    names, so carrying one across writes a value Copilot cannot use; dropping it lets the Copilot adapter write its
    default. The decision is by source framework, never by the value's shape: Copilot's own ids can be bare tokens
    too (``gpt-5``), and a Copilot-to-Copilot import must keep them.

    Args:
        source_framework: The source framework id (``"claude"``, ``"copilot-vscode"``, …), or ``None`` if unknown.
        target_framework: The target framework id.

    Returns:
        True when the source is Claude and the target is copilot-vscode or copilot-cli.

    Raises:
        Nothing.
    """
    return source_framework == "claude" and target_framework in _COPILOT_MODEL_TARGETS


def strip_front_matter_model(content: str) -> str:
    """Remove a top-level ``model:`` key (and any block-list items under it) from the leading front matter.

    The body is never touched, and content without a leading ``---`` front matter is returned unchanged.

    Args:
        content: An agent or builder file.

    Returns:
        The content without the front-matter ``model:`` key.

    Raises:
        Nothing.
    """
    if not content.startswith("---\n"):
        return content
    end = content.find("\n---", 4)
    if end == -1:
        return content
    head = content[: end + 1]
    return FRONT_MATTER_MODEL_LINE_RE.sub("", head) + content[end + 1:]


def merge_sidecar_handoffs(agents: list[dict[str, Any]], source_dir: Path) -> None:
    """Read ``references/runtime-handoffs.json`` and merge handoffs into agents.

    A.4 (report section 4.3): the sidecar is written by ``import_from_cai`` for
    manifest-delivery frameworks (claude, copilot-cli, agents-md; codex too until it
    moved to native delivery on 2026-09-29) but was never read back by
    ``export_to_cai``, so handoffs vanished on every native→canonical round trip.

    The sidecar sits at ``source_dir.parent / "references" / "runtime-handoffs.json"``
    and has the shape::

        {"agents": [{"agent": "slug", "handoffs": [{"label", "agent", "prompt", "send"}]}]}

    Only merges into agents that currently have **no** inline handoffs — inline
    handoffs (from native-delivery frameworks) always take priority.
    """
    sidecar = source_dir.parent / "references" / "runtime-handoffs.json"
    if not sidecar.is_file():
        return
    try:
        data = json.loads(sidecar.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    sidecar_agents = data.get("agents") if isinstance(data, dict) else None
    if not isinstance(sidecar_agents, list):
        return
    # Build a lookup: slug -> handoffs from the sidecar
    by_slug: dict[str, list[dict[str, Any]]] = {}
    for entry in sidecar_agents:
        if not isinstance(entry, dict):
            continue
        slug = str(entry.get("agent", "")).strip()
        if not slug:
            continue
        raw_handoffs = entry.get("handoffs") or []
        if not isinstance(raw_handoffs, list):
            continue
        normalized = [
            {
                "to": str(h.get("agent", "")).strip(),
                "label": h.get("label") or None,
                "prompt": str(h.get("prompt", "") or ""),
                "send": bool(h.get("send", False)),
            }
            for h in raw_handoffs
            if isinstance(h, dict) and str(h.get("agent", "")).strip()
        ]
        if normalized:
            by_slug[slug] = normalized
    if not by_slug:
        return
    for agent in agents:
        slug = agent.get("slug", "")
        # Only merge if the agent has no inline handoffs (manifest-delivery
        # frameworks write handoffs ONLY to the sidecar, so inline is empty).
        if not agent.get("handoffs") and slug in by_slug:
            agent["handoffs"] = by_slug[slug]


# ---------------------------------------------------------------------------
# Projection fidelity (baseAgent handoff item 3, 2026-09-29): pinned sync re-projected
# canonical onto every framework with overwrite=True, so an agent nobody changed was still
# re-rendered — narrowing bespoke tools (``runCommands`` dropped), re-ordering front matter —
# and another framework's instructions replaced this framework's instruction file, deleting
# its USER-EDITABLE regions. ``import_from_cai(..., preserve_existing=True)`` uses these.
# ---------------------------------------------------------------------------

def _semantic_agent(agent: dict[str, Any]) -> str:
    # The WHOLE exported record — raw tool strings, raw front matter (model, permissionMode,
    # user-invocable, …), handoff labels/send — minus only where the file was read from.
    # Anything narrower lets a hand-widened grant survive a pin-wins re-projection
    # (@security C1 / @adversarial #2, 2026-09-29): C-3.
    record = {k: v for k, v in agent.items() if k != "source_path"}
    return json.dumps(record, sort_keys=True, ensure_ascii=False, default=str)


def agent_unchanged(canonical_agent: dict[str, Any], native_agent: dict[str, Any] | None) -> bool:
    """Whether projecting *canonical_agent* would change the agent already on disk.

    Compares the complete exported record (everything except ``source_path``): raw tool
    strings, raw front matter, model hint, handoff labels and send flags included. Equal means
    the existing file is left byte-for-byte untouched — in practice the pin framework's own
    unchanged files, whose bespoke front matter a re-render would normalize. Any difference,
    including a hand-edit that widens a grant, is re-projected (pin wins).

    Args:
        canonical_agent: The agent entry from the canonical CAI document.
        native_agent: The same slug as exported from the target directory, or ``None``.

    Returns:
        True when the native file already represents the canonical agent.
    """
    return native_agent is not None and _semantic_agent(canonical_agent) == _semantic_agent(native_agent)


def require_safe_slug(slug: str) -> None:
    """Refuse a CAI slug that could escape the target directory (``../``, ``/``, ``..``).

    The CAI schema puts no pattern on ``slug``, and a slug becomes a file or directory name
    under the target — for codex skills, under the repository root (@security C4, 2026-09-29).

    Args:
        slug: An agent or skill slug from a CAI document.

    Raises:
        ValueError: If the slug is not a single safe path component.
    """
    if not _SAFE_SLUG_RE.fullmatch(slug) or ".." in slug:
        raise ValueError(f"unsafe CAI slug {slug!r}: must match {_SAFE_SLUG_RE.pattern} and not contain '..'")


def contained_path(base: Path, rel_path: str) -> Path:
    """Join *rel_path* under *base*, refusing anything that would land outside it.

    A skill's co-located files carry a ``rel_path`` from the CAI document; unchecked, a crafted
    ``../../x`` wrote anywhere (reachable through ``--interop-skills-only``, 2026-09-29).

    Args:
        base: The directory the file must stay within (a skill directory).
        rel_path: The captured relative path.

    Returns:
        The joined path.

    Raises:
        ValueError: If *rel_path* is absolute or escapes *base*.
    """
    rel = Path(rel_path)
    joined = base / rel
    # Lexical check first, then the resolved one (catches a symlink already sitting in the target).
    if rel.is_absolute() or ".." in rel.parts or not joined.resolve().is_relative_to(base.resolve()):
        raise ValueError(f"unsafe skill file path {rel_path!r}: must stay inside {base}")
    return joined


def raw_scopes(raw: str) -> list[str] | None:
    """Canonical tool scopes a raw ``tools:`` string maps to (bracket or comma form).

    Args:
        raw: A captured raw tools value, e.g. ``['read', 'edit']`` or ``Read, Edit``.

    Returns:
        Canonical-order scopes (empty when nothing maps). ``None`` for a value with a line break: written into a
        header it would add a second ``tools:`` line that the first-match check below never sees, so it never
        equals an agent's scopes and callers fall back to the canonical list.
    """
    from agentteams import capability_map

    if _LINE_BREAK_RE.search(raw):
        return None
    fm = f"---\ntools: {raw}\n---\n"
    return (capability_map.canonical_tools_for_copilot_vscode(fm)
            or capability_map.canonical_tools_for_claude(fm) or [])


#: Opening words of the notice :func:`keep_newer_fences` emits.
FENCE_DOWNGRADE_NOTICE = "kept newer fence"
_VERSIONED_BEGIN_RE = re.compile(r"<!-- AGENTTEAMS:BEGIN (?P<sid>[a-z][a-z0-9_]*) v=(?P<v>\d+) -->")


@functools.cache
def template_fence_versions() -> dict[str, int]:
    """The highest ``v=`` each fence id carries in what a release writes (the newest version that exists).

    Returns:
        section_id -> version, read from every file under ``agentteams/templates/`` and from the package's
        ``.py`` sources, which emit some fences themselves (``write_policy``, ``goose_operational_notes``,
        codex ``content``): an id missing here is one no release writes.
    """
    versions: dict[str, int] = {}
    package = Path(__file__).parent
    for path in [*(package / "templates").rglob("*"), *package.rglob("*.py")]:
        if path.is_file():
            for m in _VERSIONED_BEGIN_RE.finditer(path.read_text(encoding="utf-8", errors="replace")):
                versions[m["sid"]] = max(versions.get(m["sid"], 0), int(m["v"]))
    return versions


def keep_newer_fences(rendered: str, existing: str) -> tuple[str, list[str]]:
    """Put back every *existing* fence whose ``v=`` is higher than the same fence in *rendered*.

    A projection from a stale canonical hub carried older fence bodies over newer deployed ones
    (constitutional_core v=3 -> v=1, remediation-log 2026-11-03): a fence version is never lowered.
    An *existing* version above the newest shipped template's (:func:`template_fence_versions`) is
    not kept — no release wrote it, and keeping it would pin that body against every later update.
    Nor is a higher version of a fence no release writes: its versions are hand-written, so *rendered*
    (the pin) decides, and a peer can't block every sync by raising one (remediation-log 2026-11-04).
    Fences only one side has, equal versions and unparseable input are left as *rendered* has them.

    Args:
        rendered: The content being merged in (its fence blocks normally win).
        existing: The content already in place.

    Returns:
        ``(rendered with each newer existing block swapped in, one notice per kept or refused fence)``.
    """
    from agentteams.fences import _extract_fenced_regions

    new_regions = _extract_fenced_regions(rendered)
    old_regions = _extract_fenced_regions(existing)
    if isinstance(new_regions, str) or isinstance(old_regions, str):
        return rendered, []
    ceiling = template_fence_versions()
    notices: list[str] = []
    for sid, old_block in old_regions.items():
        new_block = new_regions.get(sid)
        old_m, new_m = _VERSIONED_BEGIN_RE.search(old_block), _VERSIONED_BEGIN_RE.search(new_block or "")
        if new_block is None or old_m is None or new_m is None or int(old_m["v"]) <= int(new_m["v"]):
            continue
        if int(old_m["v"]) > ceiling.get(sid, 0):  # an id no release writes: both versions are hand-written
            limit = f"the newest template's v={ceiling[sid]}" if sid in ceiling else "any release (none writes it)"
            notices.append(f"fence '{sid}' v={old_m['v']} is above {limit}; not kept (incoming v={new_m['v']} used)")
            continue
        # The BEGIN marker names a unique sid, so the first occurrence is the fence itself.
        rendered = rendered.replace(new_block, old_block, 1)
        notices.append(f"{FENCE_DOWNGRADE_NOTICE} '{sid}' at v={old_m['v']} "
                       f"(incoming v={new_m['v']} is older; a fence version is never lowered)")
    return rendered, notices


def instructions_rel(framework: str) -> str:
    """The instruction file's path relative to *framework*'s agents directory, as its adapter emits it.

    Taken from the adapter's own ``finalize_output_path`` for the generic instructions entry (what the render
    pipeline writes), not from a second table: ``../CLAUDE.md`` for claude, ``../../AGENTS.md`` for goose, codex
    and grok, ``../TEAM.md`` for wasm.

    Args:
        framework: A registered framework id.

    Returns:
        The relative path, ``/``-separated.

    Raises:
        KeyError: *framework* is not registered.
    """
    from agentteams.frameworks.format_spec import COPILOT_INSTRUCTIONS_FILENAME
    from agentteams.frameworks.registry import FRAMEWORKS

    return FRAMEWORKS[framework]().finalize_output_path(f"../{COPILOT_INSTRUCTIONS_FILENAME}", "instructions")


def instructions_path(agents_dir: Path, framework: str) -> Path:
    """Where *framework*'s instruction file sits for a team whose agents directory is *agents_dir*.

    The path is relative to the agents directory, exactly as a native render places it, so a team rendered with a
    custom ``--output`` has its file at the same offset from that directory (for goose, codex and grok: two levels
    up, at what is the project root under the default layout). ``import_from_cai`` writes there and ``multi_sync``
    watches it for changes.

    Args:
        agents_dir: The framework's agents directory.
        framework: A registered framework id.

    Returns:
        The instruction file's path (normalised, not resolved).

    Raises:
        KeyError: *framework* is not registered.
    """
    return Path(os.path.normpath(agents_dir / instructions_rel(framework)))


def merge_instruction_file(rendered: str, existing: str, *, shrink_policy: str = "preserve") -> tuple[str | None, str]:
    """Fence-merge a projected instruction file into the one already on disk.

    Fenced (template-owned) regions come from *rendered*, except a fence whose deployed
    version is higher (:func:`keep_newer_fences`); everything outside a fence — the
    USER-EDITABLE Constitutional/Project-Specific rules a framework's own instruction file
    carries — is kept from *existing*. When *existing* has no parseable fences it is not
    replaced at all (it may be project-owned).

    A *pointer* file — one sharing no template-owned fence with *rendered* (its fences are all
    :data:`~agentteams.frameworks._agents_md_ownership.FRAMEWORK_OWNED_FENCE_IDS` or ids the render
    lacks) — only has its own fences refreshed; the sections it lacks are named in the notice, not
    added (#461). Sections added to any other file are named in the notice too.

    Args:
        rendered: The instruction content being projected.
        existing: The instruction file currently on disk.

    Returns:
        ``(content, notice)``: the content to write (``None`` = leave the file as it is) and a
        human-readable notice ("" when nothing needs saying).
    """
    from agentteams.fences import _extract_fenced_regions, _merge_fenced_content
    from agentteams.frameworks._agents_md_ownership import FRAMEWORK_OWNED_FENCE_IDS

    rendered, notices = keep_newer_fences(rendered, existing)
    have, offered = _extract_fenced_regions(existing), _extract_fenced_regions(rendered)
    if isinstance(have, dict) and have and isinstance(offered, dict) \
            and not set(have) & (set(offered) - set(FRAMEWORK_OWNED_FENCE_IDS)):
        skipped = [sid for sid in offered if sid not in have]
        for sid in skipped:
            rendered = rendered.replace(offered[sid], "", 1)
        if skipped:
            notices.append(f"pointer instruction file (fences: {', '.join(have)}): {len(skipped)} template "
                           f"section(s) not added: {', '.join(skipped)}; regenerate it natively (--update --merge) "
                           "to adopt them")
    result = _merge_fenced_content(rendered, existing, preserve_on_shrink=(shrink_policy != "allow"))
    if result.parse_errors or not result.merged_content:
        return None, "existing instruction file has no mergeable AGENTTEAMS fences; left untouched"
    if shrink_policy == "halt" and result.shrink_notices:
        return None, f"not written: --shrink-policy=halt refused shrinking instruction file ({'; '.join(result.shrink_notices)})"
    if result.sections_added:
        notices.append(f"added section(s): {', '.join(result.sections_added)}")
    notice = "; ".join(notices)
    if result.merged_content == existing:
        return None, notice
    return result.merged_content, notice


def mark_projected_team(
    agents_dir: Path, framework: str, canonical_dir: Path, canonical_cai: dict[str, Any],
    converted: list[str], notices: list[str] | None,
) -> None:
    """Write the projection's ``origin: "interop"`` team marker, control plane first."""
    from agentteams.projection_marker import print_marker_outcome, write_projection_marker

    outcome = write_projection_marker(
        agents_dir, framework, source_dir=canonical_dir, source_framework="canonical",
        files_written=list(converted),
        agent_slugs=[str(a.get("slug")) for a in canonical_cai.get("agents", []) if a.get("slug")],
    )
    print_marker_outcome(outcome, label=f"[{framework}] ")
    if notices is not None:
        notices.extend(outcome.notices)
    if outcome.error and notices is not None:
        notices.append(f"[{framework}] {outcome.error}; NO team marker was written")


def rel_source_dir(path: Path, root: Path) -> str:
    """Return *path* relative to *root* when inside it (OPSEC Rule S-8)."""
    resolved, r_root = Path(path).resolve(), Path(root).resolve()
    return str(resolved.relative_to(r_root)) if resolved.is_relative_to(r_root) else str(path)


def read_brief_agent_runtime(root: Path) -> dict[str, Any]:
    """Return the normalized manifest ``agent_runtime`` record from the brief, or ``{}`` when absent."""
    from agentteams import agent_runtime as _ar
    from agentteams.memory_index_surfaces import brief_candidate, brief_problem

    root = Path(root)
    if brief_problem(root) is not None:
        return {}
    path = brief_candidate(root)
    if path is None:
        return {}
    brief = json.loads(path.read_text(encoding="utf-8"))
    return _ar.to_manifest(_ar.parse(brief)) if isinstance(brief.get("agent_runtime"), dict) else {}


def extract_cai_handoffs(agent: dict[str, Any], native_agent: dict[str, Any] | None, delivery: str) -> list[dict[str, Any]]:
    """Extract normalized handoff dicts from *agent*, falling back to *native_agent* when *delivery* is ``native``."""
    src = agent.get("handoffs") or (native_agent.get("handoffs") if delivery == "native" and native_agent else [])
    return [
        {"label": str(h.get("label") or ""), "agent": str(h.get("to", "")).strip(),
         "prompt": str(h.get("prompt", "") or ""), "send": bool(h.get("send", False))}
        for h in src if str(h.get("to", "")).strip()
    ]


def merge_preserved_native_rfm(
    cai_raw_fm: Any, native_agent: dict[str, Any] | None, *, source_fw: str, target_fw: str,
) -> tuple[dict[str, Any], Any]:
    """Merge target-native ``user-invocable`` / ``model`` into *cai_raw_fm* when the source pin omits them."""
    merged: dict[str, Any] = dict(cai_raw_fm) if isinstance(cai_raw_fm, dict) else {}
    preserved_model: Any = None
    if native_agent and target_fw in ("copilot-vscode", "copilot-cli"):
        native_rfm = native_agent.get("raw_front_matter")
        if isinstance(native_rfm, dict):
            if "user-invocable" not in merged and "user-invocable" in native_rfm:
                merged["user-invocable"] = native_rfm["user-invocable"]
            if "model" in native_rfm and ("model" not in merged or drops_source_model(source_fw, target_fw)):
                preserved_model = native_rfm["model"]
    return merged, preserved_model


def shrink_halt_notice(dest: Path, rendered: str, shrink_policy: str) -> str | None:
    """Return a refusal notice when ``shrink_policy == 'halt'`` would shrink an existing *dest*."""
    if shrink_policy != "halt" or not dest.is_file():
        return None
    from agentteams.fences import _merge_fenced_content

    existing = dest.read_text(encoding="utf-8")
    mres = _merge_fenced_content(rendered, existing, preserve_on_shrink=True)
    if mres.shrink_notices:
        return f"{dest}: not written — --shrink-policy=halt refused shrinking file ({'; '.join(mres.shrink_notices)})"
    if mres.parse_errors and len(rendered) < int(len(existing) * 0.85):
        return f"{dest}: not written — --shrink-policy=halt refused shrinking un-fenced file ({len(existing)} -> {len(rendered)} chars)"
    return None


# Carved from interop.py (CH-07, 2026-09-29); re-imported there as _capture_mcp_servers.
def capture_mcp_servers(source_dir: Path) -> list[dict[str, Any]]:
    """Capture MCP servers from the pipeline's managed artifact, if present (D.3).

    ``mcp_emit`` writes ``.claude/mcp-servers.agentteams.json`` at the project
    root. Depending on how deep *source_dir* sits (``.claude/agents`` in-repo vs
    deeper bridge layouts), the artifact is one or two levels up. First hit
    wins; unreadable or absent artifacts capture nothing (honestly degraded).

    Args:
        source_dir: The source team's agents directory.

    Returns:
        The captured server definitions, defaults normalized (empty when none).
    """
    candidates = (
        source_dir.parent / "mcp-servers.agentteams.json",
        source_dir.parent / ".claude" / "mcp-servers.agentteams.json",
        source_dir.parent.parent / ".claude" / "mcp-servers.agentteams.json",
    )
    for artifact in candidates:
        if not artifact.is_file():
            continue
        try:
            data = json.loads(artifact.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        servers = data.get("servers", [])
        if not isinstance(servers, list):
            return []
        from agentteams.mcp_emit import normalize_mcp_server_defaults

        return [normalize_mcp_server_defaults(s) for s in servers if isinstance(s, dict)]
    return []


#: Single path component -> framework, for directory-shape detection.
_FRAMEWORK_DIR_NAMES = {".claude": "claude", ".goose": "goose", ".codex": "codex", ".grok": "grok",
                        ".agents": "agents-md"}


def framework_dirs(source_dir: Path) -> list[str]:
    """Return the frameworks named by *source_dir*'s components, innermost first (``..`` folded first).

    Detection uses the innermost one (@security/@adversarial Phase 3): ``.claude/worktrees/x/.grok/agents`` is a
    grok team, not a claude one. ``copilot-cli`` needs two components (``.github`` above ``copilot``).

    Args:
        source_dir: The team directory.

    Returns:
        Framework ids in innermost-first order (may repeat; empty when no component names one).

    Raises:
        Nothing.
    """
    parts = Path(os.path.normpath(source_dir)).parts
    found: list[str] = []
    for i in range(len(parts) - 1, -1, -1):
        if parts[i] in _FRAMEWORK_DIR_NAMES:
            found.append(_FRAMEWORK_DIR_NAMES[parts[i]])
        elif parts[i] == "copilot" and ".github" in parts[:i]:
            found.append("copilot-cli")
    return found


# Carved from interop.py (CH-07, 2026-09-29); re-exported there unchanged.
def detect_framework(source_dir: Path) -> str:
    """Best-effort framework detection from directory shape and file style."""
    # F.5: a canonical directory identifies via its team.cai.json marker —
    # checked first because that file IS the format's identity (plan §5.6).
    if (source_dir / "team.cai.json").is_file():
        return "canonical"
    found = framework_dirs(source_dir)
    if found:
        if len(set(found)) > 1:
            print(f"  ·  {source_dir}: path holds several framework dirs ({', '.join(found)}); using the innermost, "
                  f"{found[0]!r}.", file=sys.stderr)
        return found[0]

    has_agent_ext = False
    has_claude_front_matter = False
    has_grok_keys = False
    has_yaml_keys = False
    for p in source_dir.glob("*.md"):
        if p.name.endswith(".agent.md"):
            has_agent_ext = True
        try:
            content = p.read_text(encoding="utf-8")
        except OSError:
            continue
        if content.startswith("---\n"):
            # Grok-only keys identify a Grok Build team even with no .grok dir in the path (Phase 3 cond. 4).
            if re.search(rf"^({'|'.join(GROK_EXACT_TOOLSET_KEYS)})\s*:", content[:2000], re.M | re.I):
                has_grok_keys = True
            # Accept BOTH capability keys. `tools:` is what a Claude subagent file carries
            # since 2026-08-06; `allowed-tools:` is what every previously generated team
            # still carries on disk, and detection must keep working on those. Matched at
            # line start so `allowed-tools:` is not read as a `tools:` hit, and so a
            # copilot-vscode `tools: ['read']` line is excluded by the bracket test below.
            for line in content.splitlines():
                stripped = line.strip()
                if stripped.startswith("allowed-tools:"):
                    has_claude_front_matter = True
                elif stripped.startswith("tools:") and "[" not in stripped:
                    # copilot-vscode writes an inline list (`tools: ['read']`); Claude
                    # writes a bare comma-separated scalar. The bracket discriminates.
                    has_claude_front_matter = True
            if "user-invocable:" in content or "handoffs:" in content:
                has_yaml_keys = True

    if has_grok_keys:
        return "grok"
    if has_agent_ext or has_yaml_keys:
        return "copilot-vscode"
    if has_claude_front_matter:
        return "claude"
    return "copilot-cli"


# Carved from interop.py (CH-07, 2026-09-29): shared by the full import and --interop-skills-only.
def import_skills(
    cai: dict[str, Any],
    adapter: Any,
    target_dir: Path,
    result: Any,
    manifest: dict[str, Any],
    *,
    dry_run: bool,
    overwrite: bool,
) -> None:
    """Re-emit the CAI ``skills[]`` through the adapter's skill hook (D.1).

    Placement is the adapter's ``skills_dir`` (Claude ``.claude/skills``, Codex
    ``<root>/.agents/skills``). The body travels verbatim; the front matter is normalized by
    ``render_skill_file``, keeping the skill's authored ``description``. Frameworks without a
    skill concept drop skills honestly (their exports capture none). Slugs and co-located file
    paths are validated so nothing lands outside the skill directory.

    Args:
        cai: The CAI document.
        adapter: The target framework adapter.
        target_dir: The target agents directory.
        result: The ``InteropResult`` to record converted/skipped paths on.
        manifest: Import manifest stub (``project_name``).
        dry_run: Record without writing.
        overwrite: Replace existing skill files.

    Raises:
        ValueError: On an unsafe skill slug or co-located file path.
    """
    cai_skills = [s for s in (cai.get("skills") or []) if str(s.get("slug", "")).strip()]
    if cai_skills and adapter.has_skill_concept():
        for skill in cai_skills:
            slug = str(skill["slug"]).strip()
            require_safe_slug(slug)
            skills_root = adapter.skills_dir(target_dir)
            # Anchor on the skills root: a pre-planted symlink at <slug>/ or <slug>/SKILL.md
            # must not redirect the write (baseAgent @security, 2026-09-29). Co-located files
            # below are then checked against this already-contained directory.
            skill_dir = contained_path(skills_root, slug)
            dest = contained_path(skills_root, f"{slug}/SKILL.md")
            if dest.exists() and not overwrite:
                result.skipped.append(str(dest))
                continue
            captured_fm = skill.get("front_matter") or {}
            captured_name = str(captured_fm.get("name") or "").strip()
            skill_manifest = {
                "project_name": manifest.get("project_name", ""),
                "tool_agents": [{"tool_name": captured_name or slug, "slug": slug}],
                # Keep the skill's authored description (it is what triggers the skill).
                "skill_descriptions": {slug: str(captured_fm.get("description") or "").strip()},
            }
            body = str(skill.get("body_markdown", "")).strip() + "\n"
            rendered = adapter.render_skill_file(body, slug, skill_manifest)
            if not dry_run:
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(rendered, encoding="utf-8")
            result.converted.append(str(dest))
            for f in skill.get("files") or []:
                rel_path = str(f.get("rel_path", "")).strip()
                if not rel_path or rel_path == "SKILL.md":
                    continue
                co_dest = contained_path(skill_dir, rel_path)
                if co_dest.exists() and not overwrite:
                    result.skipped.append(str(co_dest))
                    continue
                if not dry_run:
                    co_dest.parent.mkdir(parents=True, exist_ok=True)
                    co_dest.write_text(str(f.get("content", "")), encoding="utf-8")
                result.converted.append(str(co_dest))
