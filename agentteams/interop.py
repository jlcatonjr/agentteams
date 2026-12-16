"""interop.py - Cross-framework agent infrastructure interop pipeline.

This module provides a canonical intermediate representation (CAI) for agent
teams and utilities to convert between supported frameworks through that
representation.
"""

from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Single source of truth for the framework-id -> adapter map (CH-05).
from agentteams import capability_map as _capability_map
from agentteams import interop_grant_check as _igc
from agentteams import interop_write_policy as _iwp
from agentteams import wasm_enforcement as _wasm_enforcement
from agentteams import write_policy as _write_policy
from agentteams.frameworks._agents_md_slim import expand_dev_merge_stub, slim_rendered_agents_md
from agentteams.frameworks.base import FrameworkAdapter as _FrameworkAdapter
from agentteams.frameworks.registry import FRAMEWORKS as _ADAPTERS
from agentteams.projection_marker import mark_interop_projection, write_projection_marker  # noqa: F401
from agentteams.yaml_frontmatter import (
    parse_yaml_front_matter as _parse_yaml_front_matter,
    unquote_yaml_scalar,
)

_INSTRUCTIONS_NAMES = {"copilot-instructions.md", "CLAUDE.md", "AGENTS.md"}
# Subdirectories under (or beside) an agents dir whose .md files are NOT agents:
# reference docs, Claude skills (a sibling dir), and backup copies of agents.
# Mirror of convert._PASSTHROUGH_DIRS (kept in sync deliberately — see convert.py).
from agentteams.backup import BACKUP_DIR_NAME as _BACKUP_DIR_NAME

# Own set, shared name (CH-05): this filters agent discovery, not scratch pruning.
_NON_AGENT_DIRS = {"references", "skills", _BACKUP_DIR_NAME}


@dataclass
class InteropResult:
    """Summary of an interop run."""

    converted: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    bundle_files: list[str] = field(default_factory=list)
    notices: list[str] = field(default_factory=list)
    dry_run: bool = False
    #: The ``origin: "interop"`` team marker and the control-plane files written before it.
    marker_files: list[str] = field(default_factory=list)

    @property
    def success(self) -> bool:
        return len(self.errors) == 0


def export_to_cai(source_dir: Path, source_framework: str | None = None) -> dict[str, Any]:
    """Export a source team into canonical agent interface format."""
    if not source_dir.is_dir():
        raise FileNotFoundError(f"Source directory not found: {source_dir}")

    framework = source_framework or detect_framework(source_dir)
    # F.5 guard (plan §5.6): canonical is a deliberate, NAMED exception to
    # registry.py's single-source-of-truth pattern — it is not a rendering
    # adapter, so it dispatches to canonical.py (load) instead of one.
    if framework == "canonical" or framework in _ADAPTERS:
        pass
    else:
        raise ValueError(f"Unknown source framework {framework!r}")
    if framework == "canonical":
        from agentteams.canonical import load_canonical

        return load_canonical(source_dir)

    adapter = _ADAPTERS[framework]()

    agents: list[dict[str, Any]] = []
    instructions_content = ""
    instructions_name = ""
    # F.3: framework-native parse results, handed to the adapter after
    # discovery so it can aggregate project-level framework_extensions.
    parsed_sources: list[dict[str, Any]] = []

    # F.1: agent-file extension is framework-owned — Markdown for every
    # framework except goose (recipe YAML, ".yaml") and codex (custom-agent
    # TOML, ".toml").
    agent_ext = adapter.get_file_extension("agent")

    for entry in sorted(source_dir.rglob("*")):
        if entry.is_dir():
            continue
        rel = entry.relative_to(source_dir)
        if rel.parts and rel.parts[0] in _NON_AGENT_DIRS:
            # reference docs / skills / backup copies — never agents (rglob recurses,
            # so without this every references/*.md became a bogus CAI agent)
            continue
        name = entry.name
        if name in _INSTRUCTIONS_NAMES:
            instructions_name = name
            instructions_content = entry.read_text(encoding="utf-8")
            continue
        if name.endswith(agent_ext):
            if name == "SETUP-REQUIRED.md":
                continue
            content = entry.read_text(encoding="utf-8")
            slug = _slug_from_filename(name)
            parsed = adapter.parse_agent_source(content)
            if parsed is not None:
                parsed_sources.append(parsed)  # F.3: aggregate after discovery
                # F.1: framework-native parse (goose recipe YAML, codex TOML) arrives
                # pre-shaped — name/description/body/capabilities/handoffs all
                # extracted by the adapter, which owns the file format.
                body = str(parsed.get("body", ""))
                invariant_core, body = _capture_invariant_core(body)
                capabilities = parsed.get("capabilities") or {}
                raw_handoffs = parsed.get("handoffs") or []
                agent_name = str(parsed.get("name") or "").strip() or slug
                description = str(parsed.get("description") or "")
                # A.3: goose recipes have no YAML front matter, so no
                # raw_front_matter; capabilities.raw is handled below via
                # _capture_escape_hatches for the standard path only.
                raw_front_matter = {}
                cap_raw = None
                model_hint = None
            else:
                body = _strip_framework_wrappers(content)
                # D.4: capture the fenced invariant_core span verbatim as its own
                # field and lift it out of body_markdown so import can re-emit it
                # as a properly fenced section without duplication.
                invariant_core, body = _capture_invariant_core(body)
                # C.2: real capability capture. copilot-vscode's tools list already
                # uses the canonical 7-token vocabulary; claude files carry Claude
                # tool names reverse-mapped via capability_map (with claude.py's
                # execute-subsumes-retrieval dedup rule reproduced). copilot-cli
                # shares copilot-vscode's tools: shape byte-for-byte since the P1
                # convergence (2026-08-15) — same extraction applies. agents-md
                # has no capability channel (plan §5.2); goose's coarse
                # recipe-extension mapping lands with its discovery fix (Phase F).
                if framework in ("copilot-vscode", "copilot-cli"):
                    capabilities = _capability_map.capabilities_from_tokens(
                        _capability_map.canonical_tools_for_copilot_vscode(content), framework
                    )
                elif framework == "claude":
                    capabilities = _capability_map.capabilities_from_tokens(
                        _capability_map.canonical_tools_for_claude(content), framework
                    )
                elif framework == "grok":
                    capabilities = _grok_capabilities(content, slug)
                else:
                    capabilities = {}
                raw_handoffs = adapter.extract_handoffs(content)
                agent_name = _frontmatter_value(content, "name") or _first_heading_or_title(content, slug)
                description = _frontmatter_value(content, "description")
                # A.3: Wire the three CAI schema escape hatches into the
                # standard Markdown capture path (report sections 4.1, 6).
                # 1) raw_front_matter — any front-matter key not already
                #    modeled (name, description, tools, allowed-tools, handoffs).
                # 2) capabilities.raw — per-framework original capability strings.
                # 3) capabilities.model_hint — advisory model string.
                raw_front_matter, cap_raw, model_hint = _capture_escape_hatches(
                    content, framework
                )
                if framework == "grok":  # allow-list: Grok-only keys never reach another target
                    raw_front_matter, model_hint = _grok_carried_front_matter(raw_front_matter), None
                if cap_raw is not None:
                    capabilities = dict(capabilities)
                    capabilities["raw"] = {framework: cap_raw}
                if model_hint is not None:
                    capabilities = dict(capabilities)
                    capabilities["model_hint"] = model_hint
            # C.3: real handoff capture via the shared adapter parser (was
            # hardcoded [] for every framework). Normalized to CAI v2 shape:
            # `to` (required by schema) carries the target slug; label/prompt/
            # send travel as additional properties.
            handoffs = [
                {
                    "to": str(h.get("agent", "")).strip(),
                    "label": h.get("label") or None,
                    "prompt": h.get("prompt", "") or "",
                    "send": bool(h.get("send", False)),
                }
                for h in raw_handoffs
                if str(h.get("agent", "")).strip()
            ]
            agents.append(
                {
                    "slug": slug,
                    "name": agent_name,
                    "description": description,
                    "body_markdown": body.strip() + "\n",
                    "capabilities": capabilities,
                    "handoffs": handoffs,
                    "invariant_core_markdown": invariant_core or None,
                    "source_path": str(rel),
                    # A.3: raw_front_matter escape hatch (None for the
                    # goose parsed path, which has no front matter).
                    **(
                        {"raw_front_matter": raw_front_matter}
                        if raw_front_matter
                        else {}
                    ),
                }
            )

    if not instructions_content:
        # F.1: a goose source dir is .goose/recipes (codex: .codex/agents) — its
        # AGENTS.md sits at the project root, TWO levels up; every other
        # framework keeps the single-parent lookup.
        parents = [source_dir.parent]
        if framework in ("goose", "codex", "grok", "antigravity"):
            parents.append(source_dir.parent.parent)
        # grok and antigravity co-own repo-root AGENTS.md; never pick up a sibling CLAUDE.md.
        names = ["AGENTS.md"] if framework in ("grok", "antigravity") else sorted(_INSTRUCTIONS_NAMES)
        for parent in parents:
            found = False
            for candidate_name in names:
                candidate = parent / candidate_name
                if candidate.exists():
                    instructions_name = candidate_name
                    instructions_content = candidate.read_text(encoding="utf-8")
                    found = True
                    break
            if found:
                break

    if framework == "grok" and instructions_content:  # Grok's notice and block are wrapping, not the brief
        instructions_content = _strip_fence(_strip_all_ownership_notices(instructions_content), _GROK_FENCE_ID)
    elif framework == "antigravity" and instructions_content:
        instructions_content = _strip_fence(_strip_all_ownership_notices(instructions_content), _ANTIGRAVITY_FENCE_ID)

    instructions_content = expand_dev_merge_stub(instructions_content)  # AGENTS.md's short notice stays there
    # A.4: Read the runtime-handoffs.json sidecar back for manifest-delivery
    # frameworks (claude, copilot-cli, agents-md) so handoffs survive
    # a native→canonical round trip. The sidecar is written by import_from_cai
    # at source_dir.parent / "references" / "runtime-handoffs.json" (report
    # section 4.3, confirmed 4 of 6 frameworks affected).
    if adapter.handoff_delivery_mode() == "manifest":
        _merge_sidecar_handoffs(agents, source_dir)

    cai_doc: dict[str, Any] = {
        "schema_version": "2.0",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source_framework": framework,
        "source_dir": str(source_dir),
        "instructions_binding": {
            "source_name": instructions_name or "",
            "content": instructions_content,
        },
        "agents": sorted(agents, key=lambda a: a["slug"]),
        # D.1: first-class skills survive the round trip (plan §5.4). Only
        # frameworks with a skill concept capture anything here; the apply
        # side in import_from_cai is gated the same way.
        "skills": _capture_skills(source_dir, adapter),
        # D.3: framework-neutral MCP server definitions (plan §5.4). Captured
        # from the pipeline's managed artifact when present; import_from_cai
        # re-validates them against mcp-server.schema.json (allOf security
        # gates included) before applying.
        "mcp_servers": _capture_mcp_servers(source_dir),
        # A.3: references escape hatch — walk the source team's references/
        # directory into the CAI references[] list so non-agent reference
        # content survives the round trip (report section 4.1).
    }
    # A.3: Only add references when non-empty so load_canonical's absence
    # of the key (no references/ dir in canonical) matches exactly.
    captured_refs = _capture_references(source_dir)
    if captured_refs:
        cai_doc["references"] = captured_refs
    # F.3: project-level framework-owned configuration (plan §5.6). goose
    # aggregates recipe parameters/response/retry + non-MCP extension names
    # into framework_extensions.goose; frameworks without project-level
    # config contribute nothing (key absent = honestly none).
    framework_extensions = adapter.framework_extensions_from_sources(parsed_sources)
    if framework_extensions:
        cai_doc["framework_extensions"] = framework_extensions
    return _json_safe(cai_doc)


_INVARIANT_CORE_SPAN_RE = re.compile(
    r"<!--\s*AGENTTEAMS:BEGIN\s+invariant_core\s+v=\d+\s*-->.*?<!--\s*AGENTTEAMS:END\s+invariant_core\s*-->",
    re.DOTALL,
)


def _capture_invariant_core(content: str) -> tuple[str, str]:
    """Capture the fenced invariant_core span verbatim. Returns (span, rest) (D.4).

    Detection goes through ``fences.py::_extract_fenced_regions`` — the
    authoritative fence scanner; when the region is present the full
    BEGIN..END span is extracted (markers included, so the ``v=N`` version
    marker travels verbatim) and removed from the body so import can re-emit
    it as a properly fenced section without duplication. Honest degradation:
    a scan error (returned as a message string) or an absent region leaves
    the content untouched.
    """
    from agentteams.fences import _extract_fenced_regions

    regions = _extract_fenced_regions(content)
    if isinstance(regions, str) or "invariant_core" not in regions:
        return "", content
    m = _INVARIANT_CORE_SPAN_RE.search(content)
    if not m:
        return "", content
    rest = content[: m.start()] + content[m.end():]
    rest = re.sub(r"\n{3,}", "\n\n", rest)
    return m.group(0).strip(), rest


def _capture_skills(source_dir: Path, adapter: Any) -> list[dict[str, Any]]:
    """Capture first-class skills for frameworks that have them (D.1).

    Skill roots checked in order: a ``skills/`` subdirectory of the agents
    dir, then the sibling ``skills/`` directory (Claude's layout puts
    ``.claude/skills/`` beside ``.claude/agents/``). Each skill is a
    directory containing ``SKILL.md``; the directory name is the slug and
    the invocable command name. Capture records the front matter, the body
    with front matter stripped, and every co-located file verbatim so
    ``import_from_cai`` can re-emit the skill faithfully.
    """
    if not adapter.has_skill_concept():
        return []
    skills: list[dict[str, Any]] = []
    seen: set[str] = set()
    for root in (source_dir / "skills", adapter.skills_dir(source_dir)):
        if not root.is_dir():
            continue
        for skill_md in sorted(root.rglob("SKILL.md")):
            skill_dir = skill_md.parent
            slug = skill_dir.name
            if slug in seen:
                continue
            seen.add(slug)
            content = skill_md.read_text(encoding="utf-8")
            _, body = _parse_yaml_front_matter(content)
            files = [
                {
                    "rel_path": str(p.relative_to(skill_dir)),
                    "content": p.read_text(encoding="utf-8"),
                }
                for p in sorted(skill_dir.rglob("*"))
                if p.is_file()
            ]
            skills.append(
                {
                    "slug": slug,
                    "front_matter": {
                        "name": _frontmatter_value(content, "name"),
                        "description": _frontmatter_value(content, "description"),
                    },
                    "body_markdown": body.strip() + "\n",
                    "files": files,
                }
            )
    return sorted(skills, key=lambda s: s["slug"])


def import_from_cai(
    cai: dict[str, Any],
    target_framework: str,
    target_dir: Path,
    *,
    dry_run: bool = False,
    overwrite: bool = False,
    preserve_existing: bool = False,
    skills_only: bool = False,
    write_policy_fields: dict[str, Any] | None = None,
    projection: _igc.ProjectionPolicy | None = None,
    agent_runtime: dict[str, Any] | None = None,
    shrink_policy: str = "allow",
) -> InteropResult:
    """Import a CAI document into a target framework directory.

    Args:
        cai: The CAI document to import.
        target_framework: A registry framework id, or ``canonical``.
        target_dir: The target agents directory.
        dry_run: Report what would be written without writing.
        overwrite: Replace existing agent files (otherwise they are skipped).
        skills_only: Import only the CAI ``skills[]`` (e.g. Claude skills into Codex
            ``.agents/skills``) — no agent files, instructions file, MCP artifact or handoff
            sidecar. The target must have a skill concept.
        preserve_existing: Pinned-sync fidelity: an agent whose on-disk file already exports to
            the canonical entry is left byte-for-byte untouched, and an existing instruction
            file is fence-merged instead of replaced (``interop_helpers.agent_unchanged`` /
            ``merge_instruction_file``).
        write_policy_fields: ``interop_write_policy.manifest_fields`` of the target brief (``--description``):
            under the switch every non-orchestrator agent is narrowed and given its write-policy section once,
            granted agents get the agentteams_runner block, and the pinned server is installed.
        projection: The projection checks (:mod:`interop_grant_check`; ``run_interop`` strict, ``multi_sync`` not):
            goose renders grant-scoped and every agent is checked before any is written. ``None`` skips them.

    Returns:
        An :class:`InteropResult` listing converted, skipped and notice entries.

    Raises:
        ValueError: For an unknown target framework, an MCP server failing re-validation, an
            unsafe agent/skill slug or skill file path, ``skills_only`` with a target that
            has no skill concept (including ``canonical``), or a projection check refusing.
    """
    # F.5 guard (plan §5.6): same named exception as export_to_cai — the
    # canonical target dispatches to canonical.py (materialize) instead of a
    # registry adapter.
    if target_framework == "canonical" or target_framework in _ADAPTERS:
        pass
    else:
        raise ValueError(f"Unknown target framework {target_framework!r}")
    if skills_only and target_framework == "canonical":
        raise ValueError("--interop-skills-only: the canonical target has no skill concept")
    if target_framework == "canonical":
        from agentteams.canonical import materialize_canonical

        # Note: materialize overwrites atomically by design (the canonical
        # dir is a derived artifact); the `overwrite` flag's skip-on-exist
        # semantics apply to framework agent files, not to it.
        result = InteropResult(dry_run=dry_run)
        mat = materialize_canonical(cai, target_dir, dry_run=dry_run)
        result.converted.extend(mat.written)
        return result

    adapter = _ADAPTERS[target_framework]()
    result = InteropResult(dry_run=dry_run)
    if target_framework == "grok" and _grok_symlink_refusal(adapter, target_dir, result, cai):
        return result
    if skills_only:
        # Early return: no agent, instructions, MCP, sidecar or bundle path can run (Rule 12).
        if not adapter.has_skill_concept():
            raise ValueError(f"--interop-skills-only: {target_framework!r} has no skill concept")
        _import_skills(cai, adapter, target_dir, result, {"project_name": "InteropProject"},
                       dry_run=dry_run, overwrite=overwrite)
        return result
    # Populate output_files with the roster being imported: render-time team-ref
    # filters (copilot-vscode strips handoff/agents targets outside the team)
    # must recognize the imported team as its own roster, or every cross-agent
    # handoff except ones targeting orchestrator gets silently deleted.
    manifest = {
        "project_name": "InteropProject",
        # Lets an adapter tell an interop import from native generation (codex keeps
        # source-tree paths such as .github/agents/references/ un-rewritten, because
        # interop does not copy references into the target tree).
        "interop_source_framework": str(cai.get("source_framework") or "unknown"),
        "output_files": [
            {"path": f"{str(a.get('slug', '')).strip()}.agent.md"}
            for a in cai.get("agents", [])
            if str(a.get("slug", "")).strip()
        ],
    }
    if isinstance(agent_runtime, dict) and agent_runtime:
        manifest["agent_runtime"] = agent_runtime
    # F.3: restore project-level framework-owned config (goose recipe
    # parameters/response/retry + extension scoping) into the import
    # manifest stub so render-time re-emits it instead of dropping it.
    adapter.apply_framework_extensions(manifest, cai)
    # M6: the target brief's write_policy/mcp_grants, set last so no captured extension overrides them.
    _iwp.prepare(manifest, write_policy_fields, target_framework, target_dir, preserve_existing=preserve_existing)
    # goose renders grant-scoped (its readers need agentteams_readfs installed); every agent is checked below
    run = _igc.prepare(manifest, cai, target_framework, target_dir, projection) if projection is not None else None
    pending: list[tuple[Path, str]] = []  # agent files are written only once every agent has passed
    # C.3: apply captured handoffs per the adapter's delivery mode. `native`
    # frameworks (copilot-vscode, goose) keep handoffs inline in the agent
    # file's front matter (goose encodes them into sub_recipes at recipe render
    # time); `manifest` frameworks (claude, copilot-cli, agents-md) receive the
    # references/runtime-handoffs.json sidecar — the same shape
    # cli/render_pipeline.py emits; `none` gets nothing (honestly degraded).
    delivery = adapter.handoff_delivery_mode()
    runtime_handoff_agents: list[dict[str, Any]] = []
    native_agents: dict[str, dict[str, Any]] = {}
    # Only frameworks whose export captures EVERY key (the Markdown front-matter path) may keep
    # an unchanged file: a native parser (codex TOML, goose YAML) exports a subset, so a
    # hand-added `sandbox_mode`/`approval_policy`/`model` would compare equal and survive (C-3).
    lossless_export = type(adapter).parse_agent_source is _FrameworkAdapter.parse_agent_source
    if preserve_existing and lossless_export and target_dir.is_dir():
        native_agents = {a["slug"]: a for a in export_to_cai(target_dir, target_framework)["agents"]}

    for agent in cai.get("agents", []):
        slug = str(agent.get("slug", "")).strip()
        if not slug:
            continue
        _require_safe_slug(slug)
        rel_name = slug + adapter.get_file_extension("agent")
        dest = target_dir / rel_name
        if dest.exists() and preserve_existing and _agent_unchanged(agent, native_agents.get(slug)):
            result.skipped.append(str(dest))
            if delivery == "manifest" and agent.get("handoffs"):
                # Still part of the team's routing: the sidecar is rewritten whole below.
                runtime_handoff_agents.append({"agent": slug, "handoffs": [
                    {"label": str(h.get("label") or ""), "agent": str(h.get("to", "")).strip(),
                     "prompt": str(h.get("prompt", "") or ""), "send": bool(h.get("send", False))}
                    for h in agent["handoffs"] if str(h.get("to", "")).strip()]})
            continue
        native = _iwp.native_agent(slug, dest, manifest)
        if native:
            result.errors.extend(native)
            continue
        if dest.exists() and not overwrite:
            result.skipped.append(str(dest))
            result.errors.extend(_iwp.left_in_place(dest, manifest))
            continue

        body = str(agent.get("body_markdown", "")).strip() + "\n"
        # D.4: re-emit the captured invariant_core as a properly fenced
        # section (the span already carries its BEGIN/END markers verbatim,
        # including the version marker). Appended before framework rendering
        # so every adapter sees it as ordinary fenced body content.
        invariant_core = str(agent.get("invariant_core_markdown") or "").strip()
        if invariant_core:
            body = body.rstrip("\n") + "\n\n" + invariant_core + "\n"
        # Re-attach the CAI name/description as front matter so adapters that
        # derive them from front matter (claude / copilot-vscode / copilot-cli /
        # goose) preserve the metadata instead of falling back to a slug-derived
        # name. Since the P1 convergence (2026-08-15) copilot-cli shares
        # copilot-vscode's front-matter channel; it no longer strips it.
        # One line each: a line break would let the value inject a front-matter key (e.g. an earlier `tools:`).
        cai_name = " ".join(str(agent.get("name", "")).split())
        cai_desc = " ".join(str(agent.get("description", "")).split())
        native_agent = native_agents.get(slug) if preserve_existing else None
        cai_handoffs = _extract_cai_handoffs(agent, native_agent, delivery)
        # Thread capabilities.tool_scopes through to the frameworks with a
        # native per-agent tool-scope channel (2026-08-11 finding: this was
        # captured on export but never applied on import, so every target
        # silently fell back to its own default tool grant regardless of what
        # the CAI actually specified — a least-privilege-relevant gap when the
        # source restricts an agent's tools deliberately). copilot-cli joined
        # this set at the P1 convergence (2026-08-15) — omitting it here would
        # silently re-default every copilot-cli import's tools/user-invocable/
        # model to _YAML_DEFAULTS regardless of what the CAI specified, the
        # exact gap this comment describes, just for a framework added later.
        # goose takes the same header line; grant mode maps it to scoped extensions, never a whole `developer`.
        cai_tool_scopes = [
            str(t) for t in (agent.get("capabilities") or {}).get("tool_scopes") or []
        ]
        narrowed = _iwp.restricted(slug, manifest, target_framework)
        if narrowed:
            cai_tool_scopes = _write_policy.narrow_scopes(cai_tool_scopes)
        body = _write_policy.ensure_section(body, slug, manifest, writer=not narrowed)  # unchanged without the switch
        cai_raw_caps = (agent.get("capabilities") or {}).get("raw") or {}
        source_scopes = cai_tool_scopes if (cai_tool_scopes or cai_raw_caps) else None  # None: no grant declared
        if run is not None:
            body = run.annotate(body, slug, source_scopes)
        # Raw tools only where they stay within the canonical scopes (C-3); see interop_grant_check.tools_line.
        cai_tools_line = _igc.tools_line(target_framework, cai_tool_scopes, cai_raw_caps, _raw_scopes)
        if cai_name or cai_desc or cai_tools_line or (delivery == "native" and cai_handoffs):
            header = ["---"]
            if cai_name:
                header.append(f"name: {_scalar(cai_name)}")  # quoted when it holds YAML syntax
            if cai_desc:
                header.append(f"description: {_quoted(cai_desc)}")
            if cai_tools_line:
                header.append(cai_tools_line)
            if delivery == "native" and cai_handoffs:
                # Inline handoff block in the exact shape
                # FrameworkAdapter.extract_handoffs parses, so the imported
                # file round-trips through the same parser.
                header.extend(_handoff_header_lines(cai_handoffs))  # one line per value, quotes neutralised
                result.notices += _collapsed_prompt_notices(slug, cai_handoffs)
            # A.2: Restore raw_front_matter escape-hatch keys into the header
            # for frameworks with a front-matter channel (copilot-vscode,
            # copilot-cli since the P1 convergence, claude). This closes the
            # user-invocable/model/agents:roster gaps by writing the captured
            # values back so _ensure_yaml_front_matter doesn't overwrite them
            # with hardcoded defaults — the same defaulting CopilotCLIAdapter
            # would otherwise silently apply on every cross-framework import,
            # since its render_agent_file delegates straight to
            # CopilotVSCodeAdapter's _ensure_yaml_front_matter.
            merged_rfm, preserved_model = _merge_preserved_native_rfm(
                agent.get("raw_front_matter"), native_agent,
                source_fw=manifest["interop_source_framework"], target_fw=target_framework,
            )
            if (merged_rfm or preserved_model is not None) and target_framework in ("copilot-vscode", "copilot-cli", "claude"):
                for rfm_key in sorted(merged_rfm):
                    rfm_val = merged_rfm[rfm_key]
                    if rfm_key in ("name", "description", "tools", "allowed-tools", "handoffs"):
                        continue
                    if not _safe_fm_key(rfm_key):
                        result.notices.append(f"{slug}: source front-matter key {rfm_key!r} skipped (not a plain name)")
                        continue
                    if narrowed and _iwp.withheld(rfm_key, rfm_val):
                        result.notices.append(f"{slug}: source `{rfm_key}` withheld (write_policy orchestrator-only)")
                        continue
                    if rfm_key == "model" and _drops_source_model(manifest["interop_source_framework"], target_framework):
                        if preserved_model is not None:
                            header.append(_serialize_raw_fm_key("model", preserved_model))
                            preserved_model = None
                        else:
                            result.notices.append(f"{slug}: source model {rfm_val!r} is a Claude model; the "
                                                  f"{target_framework} default model applies")
                        continue
                    header.append(_serialize_raw_fm_key(rfm_key, rfm_val))
                if preserved_model is not None and "model" not in merged_rfm:
                    header.append(_serialize_raw_fm_key("model", preserved_model))
            header.append("---")
            body = "\n".join(header) + "\n\n" + body
        if delivery == "manifest" and cai_handoffs:
            runtime_handoff_agents.append({"agent": slug, "handoffs": cai_handoffs})
        rendered = adapter.render_agent_file(body, slug, manifest)
        if narrowed:  # backstop: the rendered file must pass AR_WRITE_POLICY exactly as a native render does
            _iwp.check_rendered(slug, rel_name, rendered, target_framework, manifest)
        if run is not None:  # re-read as the surface reads it: no widening, enforcement class, size
            run.check(slug, source_scopes, rendered, cai_raw_caps)
        if halt_msg := _shrink_halt_notice(dest, rendered, shrink_policy):
            result.skipped.append(str(dest))
            result.notices.append(halt_msg)
            continue
        pending.append((dest, rendered))
        result.converted.append(str(dest))

    if target_framework == "grok":  # scoped entries the grok render dropped or widened (GROK-FU-R8-SCOPE)
        from agentteams.frameworks.grok import GROK_TOOL_NOTICES_KEY

        result.notices.extend(f"[GROK-SCOPE] {n}" for n in manifest.get(GROK_TOOL_NOTICES_KEY, []))
    if run is not None:  # refuses (nothing written) or records each cooperative opt-in in the decision log
        result.notices += run.conclude(dry_run=dry_run)
    for dest, rendered in () if dry_run else pending:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(rendered, encoding="utf-8")
    if target_framework == "grok":
        result.notices += _grok_import_parity(pending, target_dir)
    result.converted.extend(_iwp.install_server(manifest, target_framework, target_dir, dry_run=dry_run))
    _wasm_enforcement.add_projection_notice(result.notices, target_framework, (target_dir, cai.get("source_dir")))
    result.notices += _iwp.codex_import_notices(manifest, [Path(d).stem for d, _ in pending])
    instructions_content = str(cai.get("instructions_binding", {}).get("content", ""))
    if instructions_content:
        inst_dest = _instructions_path(target_dir, target_framework)  # F.2: name and placement are framework-owned
        # A CAI is data: crafted ownership notices (spoofing) and other frameworks' owned fences never reach a target.
        instructions_content = _strip_foreign_fences(_strip_all_ownership_notices(instructions_content),
                                                     target_framework)
    if instructions_content and _iwp.keeps_native_instructions(target_framework, manifest, inst_dest):
        result.skipped.append(str(inst_dest))
        result.notices.append(f"{inst_dest}: not written (the native Codex team's; a codex import under "
                              "write_policy \"orchestrator-only\" never writes it)")
    elif instructions_content and target_framework == "grok":
        _import_grok_instructions(adapter, instructions_content, inst_dest, target_dir, manifest, result,
                                  dry_run=dry_run, overwrite=overwrite, preserve_existing=preserve_existing)
    elif instructions_content:
        # The adapter's own shared-file guard (the same hook native generation runs): codex and goose
        # never overwrite an AGENTS.md they did not generate — not even with --overwrite. Every other
        # adapter keeps the file (default no-op). Codex and goose render first, so the file carries
        # their ownership notice and a later run recognises it; the guard may rewrite the content
        # (goose carries an existing grok_runtime fence over), so its output is what is written.
        if target_framework in ("codex", "goose"):
            instructions_content = adapter.render_instructions_file(instructions_content, manifest)
        inst_rel = os.path.relpath(inst_dest, target_dir)
        _kept, _guard_notices = adapter.guard_rendered_files(
            slim_rendered_agents_md([(inst_rel, instructions_content)], target_dir), target_dir)
        result.notices.extend(_guard_notices)
        guarded = next((c for r, c in _kept if r == inst_rel), None)
        if guarded is None:
            result.skipped.append(str(inst_dest))
        elif inst_dest.exists() and preserve_existing:
            merged, notice = _merge_instruction_file(
                guarded, inst_dest.read_text(encoding="utf-8"), shrink_policy=shrink_policy
            )
            if notice:
                result.notices.append(f"{inst_dest}: {notice}")
            if merged is None:
                result.skipped.append(str(inst_dest))
            else:
                if not dry_run:
                    inst_dest.write_text(merged, encoding="utf-8")
                result.converted.append(str(inst_dest))
        elif inst_dest.exists() and not overwrite:
            result.skipped.append(str(inst_dest))
        else:
            if not dry_run:
                inst_dest.parent.mkdir(parents=True, exist_ok=True)
                inst_dest.write_text(guarded, encoding="utf-8")
            result.converted.append(str(inst_dest))

    # D.1: re-emit captured skills through the adapter's skill hook.
    # Placement mirrors the render pipeline (`../skills/<slug>/SKILL.md`
    # relative to the agents dir — Claude: `.claude/skills/<slug>/`). The
    # body travels verbatim; the front matter is normalized by
    # render_skill_file exactly as the render pipeline does, with the
    # captured name driving the description label. Frameworks without a
    # skill concept drop skills honestly (their exports capture none).
    _import_skills(cai, adapter, target_dir, result, manifest, dry_run=dry_run, overwrite=overwrite)

    # D.3: MCP servers re-validation and apply (plan §5.4/§8). Every server in
    # the CAI must re-validate against mcp-server.schema.json at IMPORT time —
    # including the allOf hard gates forcing security_review.required=true for
    # third-party or destructive-tool servers. A hand-edited canonical
    # team.cai.json that weakens a security-review flag must fail re-import,
    # not silently round-trip. _inert_problems runs full Draft7 validation
    # (allOf included) when jsonschema is available.
    cai_mcp = [s for s in (cai.get("mcp_servers") or []) if isinstance(s, dict)]
    if cai_mcp:
        from agentteams.mcp_emit import _inert_problems, emit_mcp_artifact

        for server in cai_mcp:
            problems = _inert_problems(server)
            if problems:
                sid = server.get("server_id", "<unknown>")
                raise ValueError(
                    f"MCP server {sid!r} fails mcp-server.schema.json re-validation "
                    f"on import (security_review hard gates included): "
                    + "; ".join(problems)
                )
        if target_framework == "claude":
            # claude's agents dir is .claude/agents -> project root two levels up;
            # emit_mcp_artifact writes .claude/mcp-servers.agentteams.json there,
            # preserving authorization records via its own skip/atomic semantics.
            mcp_res = emit_mcp_artifact(
                servers=cai_mcp,
                features=["claude:mcp"],
                output_root=target_dir.parent.parent,
                dry_run=dry_run,
                overwrite=overwrite,
            )
            result.converted.extend(mcp_res.written)
            result.skipped.extend(mcp_res.skipped)
            result.errors.extend(mcp_res.errors)
        # Other targets: servers persist in the CAI document itself (Phase E
        # canonical keeps them); goose render-time wiring needs the goose:mcp
        # opt-in token and stays a manifest-path concern.

    if runtime_handoff_agents:
        # Manifest-delivery sidecar — identical shape to the one
        # cli/render_pipeline.py emits for the same frameworks.
        sidecar = target_dir.parent / "references" / "runtime-handoffs.json"
        if sidecar.exists() and not overwrite:
            result.skipped.append(str(sidecar))
        else:
            payload = json.dumps(
                {
                    "schema_version": "1.0",
                    "framework": target_framework,
                    "project_name": "InteropProject",
                    "agents": runtime_handoff_agents,
                },
                indent=2,
            ) + "\n"
            if not dry_run:
                sidecar.parent.mkdir(parents=True, exist_ok=True)
                sidecar.write_text(payload, encoding="utf-8")
            result.converted.append(str(sidecar))

    return result


def run_interop(
    source_dir: Path,
    target_framework: str,
    target_dir: Path,
    *,
    source_framework: str | None = None,
    mode: str = "direct",
    dry_run: bool = False,
    overwrite: bool = False,
    skills_only: bool = False,
    write_policy_fields: dict[str, Any] | None = None,
    allow_cooperative: str | list[str] | None = None,
) -> InteropResult:
    """Run interop conversion with optional bundle artifact generation.

    Args:
        source_dir: The source team's agents directory (or canonical dir).
        target_framework: A registry framework id, or ``canonical``.
        target_dir: The target agents directory.
        source_framework: Source framework id; detected when ``None``.
        mode: ``direct`` or ``bundle`` (bundle also writes interop artifacts).
        dry_run: Report without writing.
        overwrite: Replace existing target files.
        skills_only: Import only the source team's skills (see :func:`import_from_cai`).
        write_policy_fields: The target brief's write-policy fields (see :func:`import_from_cai`).
        allow_cooperative: ``--interop-allow-cooperative`` slugs (``SLUG[,SLUG...]``; :mod:`interop_grant_check`).

    A real, error-free, non-skills-only run then writes the team marker, control plane first
    (``projection_marker.mark_interop_projection``); a refused marker is an error.

    Returns:
        The :class:`InteropResult` (``marker_files`` lists the marker and the files before it).

    Raises:
        ValueError: For an invalid mode, ``skills_only`` with ``bundle`` mode, a malformed
            ``allow_cooperative``, or any :func:`import_from_cai` refusal (projection checks included).
    """
    if mode not in {"direct", "bundle"}:
        raise ValueError("interop mode must be 'direct' or 'bundle'")
    if skills_only and mode == "bundle":
        raise ValueError("--interop-skills-only does not support --interop-mode bundle")
    projection = _igc.ProjectionPolicy(_igc.parse_slug_list(allow_cooperative))

    cai = export_to_cai(source_dir, source_framework=source_framework)
    result = import_from_cai(
        cai,
        target_framework,
        target_dir,
        dry_run=dry_run,
        overwrite=overwrite,
        skills_only=skills_only,
        write_policy_fields=write_policy_fields,
        projection=projection,
    )

    if mode == "bundle":
        # F.5: bundle artifacts land under target_dir/references/ — inside a
        # canonical directory they would be re-read as captured references on
        # load_canonical, silently corrupting the round trip. Refuse clearly
        # rather than invent a placement convention the plan doesn't define.
        if target_framework == "canonical":
            raise ValueError(
                "bundle mode is not supported for the canonical target: bundle "
                "artifacts would land inside the canonical directory and corrupt "
                "its references/ tree on load. Use --interop-mode direct."
            )
        _write_bundle_artifacts(
            cai=cai,
            target_framework=target_framework,
            target_dir=target_dir,
            dry_run=dry_run,
            result=result,
        )

    if not (dry_run or skills_only) and result.success:  # the team marker, control plane first
        mark_interop_projection(result, cai, source_dir, target_framework, target_dir)
    return result


def _write_bundle_artifacts(
    *,
    cai: dict[str, Any],
    target_framework: str,
    target_dir: Path,
    dry_run: bool,
    result: InteropResult,
) -> None:
    source_framework = str(cai.get("source_framework", "unknown"))
    bundle_dir = target_dir / "references" / "interop" / f"{source_framework}-to-{target_framework}"

    routing_map = {
        "source_framework": source_framework,
        "target_framework": target_framework,
        "agents": [
            {"slug": a.get("slug", ""), "source_path": a.get("source_path", "")}
            for a in cai.get("agents", [])
        ],
    }
    instructions_map = {
        "source_name": cai.get("instructions_binding", {}).get("source_name", ""),
        "target_name": Path(_instructions_rel(target_framework)).name,
    }
    interop_manifest = {
        "schema_version": "1.0",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "source_framework": source_framework,
        "target_framework": target_framework,
        "agent_count": len(cai.get("agents", [])),
    }
    compatibility_report = (
        "# Compatibility Report\n\n"
        "- Body prose is preserved.\n"
        "- Framework wrappers/front matter are translated to target conventions.\n"
        "- Handoff metadata may be reduced for non-handoff targets.\n"
    )

    bundle_files = {
        "team-manifest.cai.json": json.dumps(cai, indent=2),
        "interop-manifest.json": json.dumps(interop_manifest, indent=2),
        "routing-map.json": json.dumps(routing_map, indent=2),
        "instructions-map.json": json.dumps(instructions_map, indent=2),
        "compatibility-report.md": compatibility_report,
    }

    for name, content in bundle_files.items():
        p = bundle_dir / name
        if not dry_run:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content + ("\n" if not content.endswith("\n") else ""), encoding="utf-8")
        result.bundle_files.append(str(p))


def _slug_from_filename(name: str) -> str:
    if name.endswith(".agent.md"):
        return name[: -len(".agent.md")]
    if name.endswith(".md"):
        return name[: -len(".md")]
    if name.endswith(".yaml"):  # goose recipes (F.1)
        return name[: -len(".yaml")]
    if name.endswith(".toml"):  # codex custom agents
        return name[: -len(".toml")]
    return name


def _strip_framework_wrappers(content: str) -> str:
    _, body = _parse_yaml_front_matter(content)
    body = _strip_handoffs_section(body)
    return body


def _strip_handoffs_section(content: str) -> str:
    """Strip a literal ``## Handoffs``-style section from *content*.

    Reuses ``FrameworkAdapter._strip_handoffs_section`` (``agentteams/frameworks/
    base.py``) rather than a locally re-derived regex. That shared implementation
    was hardened (see its ``_HANDOFFS_HEADING_RE`` docstring) after its own naive
    predecessor over-matched any heading merely starting with the word "Handoff"
    -- e.g. `conflict-auditor.template.md`'s `## Handoff Payload Conflict Codes` --
    and, lacking a fence-marker stop condition, ran past the intended heading and
    consumed an entire adjacent fenced section. This module had re-introduced
    exactly that same naive pattern independently; delegating to the shared,
    already-fixed helper closes the regression and prevents the two copies from
    drifting apart again.
    """
    return _FrameworkAdapter._strip_handoffs_section(content)


def _first_heading_or_title(content: str, slug: str) -> str:
    for line in content.splitlines():
        line = line.strip()
        if line.startswith("#"):
            return line.lstrip("#").strip()
    return slug.replace("-", " ").title()


def _frontmatter_value(content: str, key: str) -> str:
    """Extract a single-line scalar value for *key* from the YAML front matter.

    Returns "" when there is no front matter or no such key. Surrounding quotes
    are stripped. Used so CAI export captures the agent's real name/description
    (not just the first heading) for round-trip fidelity.
    """
    yaml_text, _ = _parse_yaml_front_matter(content)
    if yaml_text is None:
        return ""
    m = re.search(rf"^{re.escape(key)}:[ \t]*(.+?)[ \t]*$", yaml_text, re.MULTILINE)
    if not m:
        return ""
    return unquote_yaml_scalar(m.group(1))


# A.3/A.4 helpers extracted to interop_helpers.py (CH-07 module-size compliance)
from agentteams.frameworks._agents_md_ownership import (  # noqa: E402
    ANTIGRAVITY_FENCE_ID as _ANTIGRAVITY_FENCE_ID,
    GROK_FENCE_ID as _GROK_FENCE_ID,
    strip_fence as _strip_fence,
    strip_foreign_fences as _strip_foreign_fences,
    strip_all_ownership_notices as _strip_all_ownership_notices,
)
from agentteams._interop_grok import (  # noqa: E402
    grok_capabilities as _grok_capabilities,
    grok_carried_front_matter as _grok_carried_front_matter,
    grok_import_parity as _grok_import_parity,
    grok_symlink_refusal as _grok_symlink_refusal,
    import_grok_instructions as _import_grok_instructions,
)
from agentteams.interop_helpers import (
    agent_unchanged as _agent_unchanged,
    detect_framework,
    drops_source_model as _drops_source_model,
    raw_scopes as _raw_scopes,
    import_skills as _import_skills,
    require_safe_slug as _require_safe_slug,
    capture_mcp_servers as _capture_mcp_servers,
    extract_cai_handoffs as _extract_cai_handoffs,
    merge_instruction_file as _merge_instruction_file,
    merge_preserved_native_rfm as _merge_preserved_native_rfm,
    shrink_halt_notice as _shrink_halt_notice,
    instructions_path as _instructions_path,
    instructions_rel as _instructions_rel,
    capture_escape_hatches as _capture_escape_hatches,
    capture_references as _capture_references,
    handoff_header_lines as _handoff_header_lines,
    collapsed_prompt_notices as _collapsed_prompt_notices,
    quoted as _quoted,
    scalar as _scalar,
    safe_fm_key as _safe_fm_key,
    serialize_raw_fm_key as _serialize_raw_fm_key,
    merge_sidecar_handoffs as _merge_sidecar_handoffs,
    json_safe as _json_safe,
)
