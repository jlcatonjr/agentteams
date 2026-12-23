"""
manifest_format.py — manifest field derivation/formatting helpers (the _format_*/_default_*/
_collect_*/_derive_* cluster) carved from analyze.py (CH-07). analyze.build_manifest imports
these back; re-exported from analyze so external importers resolve them from agentteams.analyze.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any


def _adapter_for_framework(framework: str):
    """Resolve the adapter instance for a framework id, or None if unknown.

    D.1: replaces hardcoded ``framework == "claude"`` tool-doc placement
    branches with the adapter's ``has_skill_concept()`` /
    ``tool_doc_rel_path()`` / ``framework_root_prefix()`` hooks.
    """
    from agentteams.frameworks.registry import FRAMEWORKS

    adapter_cls = FRAMEWORKS.get(framework)
    return adapter_cls() if adapter_cls is not None else None

_RETRIEVAL_MODES: set[str] = {
    "none",
    "relational-metadata",
    "lexical-index",
    "sparse-vector",
    "embedding-vector",
}


def _default_reference_db_path(description: dict) -> str | None:
    """Infer a sensible `reference_db_path` for projects with a doc site.

    Triggers only when the descriptor declares a `doc_site_config_file`
    AND a `docs/` directory exists on disk at the project root. Returns
    None otherwise so the manual-placeholder fallback is preserved.
    Plan: references/plans/F1-self-team-manual-placeholders-2026-05-25.md
    """
    if not description.get("doc_site_config_file"):
        return None
    project_path = description.get("existing_project_path")
    if not project_path:
        return None
    from pathlib import Path as _Path

    if (_Path(project_path) / "docs").is_dir():
        return "docs/"
    return None


def _default_style_reference_path(description: dict) -> str | None:
    """Infer a sensible `style_reference_path` for doc-site projects.

    Prefers `docs_src/` (the mkdocs convention used in agentteams),
    falls back to `docs/` if `docs_src/` is absent. None otherwise.
    """
    if not description.get("doc_site_config_file"):
        return None
    project_path = description.get("existing_project_path")
    if not project_path:
        return None
    from pathlib import Path as _Path

    root = _Path(project_path)
    if (root / "docs_src").is_dir():
        return "docs_src/"
    if (root / "docs").is_dir():
        return "docs/"
    return None


def _default_primary_output_dir(project_type: str) -> str:
    return {
        "writing": "docs/",
        "software": "src/",
        "data-pipeline": "src/",
        "research": "docs/",
        "documentation": "docs/",
        "mixed": "src/",
        "unknown": "src/",
    }.get(project_type, "src/")


def _default_output_format(project_type: str) -> str:
    return {
        "writing": "PDF",
        "software": "Python modules",
        "data-pipeline": "CSV",
        "research": "PDF",
        "documentation": "HTML",
        "mixed": "HTML",
        "unknown": "plain text",
    }.get(project_type, "plain text")


def _format_deliverable_type(deliverables: list[str], project_type: str) -> str:
    if not deliverables:
        return _default_output_format(project_type)
    if len(deliverables) == 1:
        return deliverables[0]
    return ", ".join(deliverables[:-1]) + " and " + deliverables[-1]


# ---------------------------------------------------------------------------
# Placeholder builders
# ---------------------------------------------------------------------------

def _build_placeholder_map(**kwargs: str) -> dict[str, str]:
    """Build the auto_resolved_placeholders dict from keyword arguments."""
    mapping: dict[str, str] = {}
    for key, val in kwargs.items():
        placeholder = key.upper()
        mapping[placeholder] = val
    return mapping


#: A repository identifier ``s10_cooldown_exempt_repos`` may hold: ``owner/name`` only — a bare name could read as a
#: whole org or a squattable registry package — and nothing that could carry prose into the rule (C-4).
_REPO_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}/[A-Za-z0-9][A-Za-z0-9._-]{0,99}")


def format_s10_exempt_repos(repos: object) -> str:
    """Render the brief's ``s10_cooldown_exempt_repos`` for Rule S-10's local-repository carve-out.

    Args:
        repos: The brief value: a list of ``owner/name`` repository identifiers.

    Returns:
        The identifiers as inline code, comma-separated, or a sentence saying none are listed, so the carve-out exempts
        nothing. A value that isn't a list, or an entry that isn't a plain identifier, is left out.

    Raises:
        Nothing.
    """
    valid = [r for r in repos if isinstance(r, str) and _REPO_ID_RE.fullmatch(r)] if isinstance(repos, list) else []
    if not valid:
        return "none for this project, so the cooldown applies to every release"
    return ", ".join(f"`{r}`" for r in dict.fromkeys(valid))


#: Where Rule S-10's package-release cooldown bullet starts and ends in the security template. The template stays the
#: authority for the in-force wording; :func:`apply_s10_cooldown_deprecation` swaps the whole bullet when authorized.
S10_COOLDOWN_RULE_START = "- ✅ **Package-release cooldown — default 14 days"
S10_COOLDOWN_RULE_END = "\n- ✅ **Latest stable release only:**"

#: How the authorized deprecation is described, by where it came from (``cli/s10_deprecation_gate``).
_S10_DEPRECATION_AUTHORITY = {
    "signed": "The operator's Ed25519-signed decision `s10-cooldown-deprecated` authorizes this deprecation for\n  "
              "this workspace, and the operator re-signs it before its sunset",
    "brief": "This workspace does not sign its decisions, so the project brief's `s10_cooldown_deprecated`\n  "
             "sets this deprecation",
}

#: The note appended to each remaining cooldown clause while the deprecation is authorized.
_S10_COOLDOWN_MOOT_NOTE = (" *(Rule S-10's package-release cooldown is deprecated in this workspace, so any cooldown "
                           "clause here is moot; it applies again if that deprecation lapses or a HALT removes it.)*")


def s10_cooldown_deprecation_authorized(authorized: object) -> bool:
    """Whether *authorized* is a value ``cli/s10_deprecation_gate`` stores for an authorized deprecation.

    Args:
        authorized: The manifest's ``s10_cooldown_deprecated_authorized`` value.

    Returns:
        True only for ``"signed"`` or ``"brief"``.

    Raises:
        Nothing.
    """
    return isinstance(authorized, str) and authorized in _S10_DEPRECATION_AUTHORITY


def _s10_deprecated_rule(authorized: str) -> str:
    """The fixed deprecated wording of Rule S-10's cooldown bullet for an authorized *authorized* source."""
    return (
        "- ⚠️ **Package-release cooldown — deprecated in this workspace.** There is no release-age waiting\n"
        "  period in any ecosystem: a release that passes the known-vulnerability search above (no known\n"
        "  vulnerability, no OSV `MAL-*` entry), Rule S-9's identity check and the latest-stable rule may be\n"
        "  adopted on the day it is published, and no cooldown exception or exemption is needed.\n"
        "  " + _S10_DEPRECATION_AUTHORITY[authorized]
        + ". Every other\n"
        "  Rule S-10 check stays in force: the vulnerability search, Rule S-9's identity check, and the\n"
        "  latest-stable rule below. The cooldown clauses elsewhere in this file are moot while the deprecation\n"
        "  holds; if it lapses, or an unretracted HALT on an `s10-cooldown` or `s10-toolchain-group` action\n"
        "  removes it, the next render restores the 14-day cooldown. agentteams' own pin tools (the wasm\n"
        "  runtime pins, `--wasm-pin-update`, and vulnscan's tool pins) keep their built-in 14-day checks; this\n"
        "  deprecation does not change them.\n"
        "  Upgrading an already-installed package through its distribution's own curated security channel\n"
        "  (apt/dnf/apk with a DSA/USN/RHSA-backed update) is remediation, not adoption — the latest-stable\n"
        "  rule does not apply there (third-party repositories, PPAs, and vendor-added apt/dnf sources are not\n"
        "  that channel)"
    )


def apply_s10_cooldown_deprecation(template_text: str, authorized: object) -> str:
    """Swap Rule S-10's cooldown bullet in *template_text* for the deprecated wording, when authorized.

    Only a value ``cli/s10_deprecation_gate`` stored (``"signed"`` or ``"brief"``) swaps it; anything else, a missing
    key on a path that skips the gate, or a template without both anchors returns *template_text* unchanged, so the
    cooldown renders in force (fail-closed). The deprecated wording is fixed text: nothing from the brief reaches it
    (C-4).

    Args:
        template_text: A template's text, before placeholder resolution.
        authorized: The manifest's ``s10_cooldown_deprecated_authorized`` value.

    Returns:
        The text with the bullet swapped, or *template_text* as given.

    Raises:
        Nothing.
    """
    if not s10_cooldown_deprecation_authorized(authorized):
        return template_text
    start = template_text.find(S10_COOLDOWN_RULE_START)
    end = template_text.find(S10_COOLDOWN_RULE_END, start) if start >= 0 else -1
    if end < 0:
        return template_text
    return template_text[:start] + _s10_deprecated_rule(authorized) + template_text[end:]


def s10_cooldown_placeholders(authorized: object) -> dict[str, str]:
    """The ``{S10_COOLDOWN_MOOT}`` value: a note on each remaining cooldown clause while the deprecation holds.

    Args:
        authorized: The manifest's ``s10_cooldown_deprecated_authorized`` value.

    Returns:
        ``{"S10_COOLDOWN_MOOT": ...}``: the fixed note when authorized, otherwise ``""``.

    Raises:
        Nothing.
    """
    moot = _S10_COOLDOWN_MOOT_NOTE if s10_cooldown_deprecation_authorized(authorized) else ""
    return {"S10_COOLDOWN_MOOT": moot}


def _format_authority_hierarchy(hierarchy: list[dict[str, Any]]) -> str:
    if not hierarchy:
        return "1. **Project source files** — ground truth for all technical claims"
    lines = []
    for src in hierarchy:
        scope = f" — {src['scope']}" if src.get("scope") else ""
        lines.append(f"{src['rank']}. **{src['name']}** (`{src['path']}`){scope}")
    return "\n".join(lines)


def _format_authority_sources_list(hierarchy: list[dict[str, Any]]) -> str:
    if not hierarchy:
        return "- Project source files (read-only)"
    return "\n".join(f"- `{src['path']}` — {src.get('scope', 'general')}" for src in hierarchy)


def _derive_source_of_truth(hierarchy: list[dict[str, Any]]) -> str:
    """Derive a concise source-of-truth summary from authority_hierarchy."""
    parts: list[str] = []
    for src in hierarchy[:5]:
        name = str(src.get("name") or "").strip()
        path = str(src.get("path") or "").strip()
        if path and _MANUAL_TOKEN_FULLMATCH_RE.search(path):
            path = ""
        if name and path:
            parts.append(f"{name} ({path})")
        elif name or path:
            parts.append(name or path)
    return "; ".join(parts) if parts else "Project authority hierarchy"


def _post_production_placeholders(
    description: dict[str, Any],
    authority_hierarchy: list[dict[str, Any]],
) -> dict[str, str]:
    """Return auto-resolved placeholders for the ``post-production-auditor`` archetype."""
    ppa = description.get("post_production_audit") or {}
    bmt = ppa.get("bulk_mutation_threshold")
    dcc = ppa.get("duplicate_cluster_cap")
    return _build_placeholder_map(
        trigger_contract_version=str(ppa.get("trigger_contract_version") or "v1"),
        bulk_mutation_threshold=str(bmt if bmt is not None else "10"),
        source_of_truth_spec=str(ppa.get("source_of_truth_spec") or _derive_source_of_truth(authority_hierarchy)),
        duplicate_cluster_cap=str(dcc if dcc is not None else "20"),
        audit_slug=str(ppa.get("audit_slug") or "post-production-audit"),
    )


def _format_agent_list(slugs: list[str]) -> str:
    if not slugs:
        return "[]"
    formatted = ["  - " + s for s in slugs]
    return "\n" + "\n".join(formatted)


def _format_workstream_source_map(components: list[dict[str, Any]]) -> str:
    if not components:
        return "No components defined."
    lines = []
    for comp in components:
        output = comp.get("output_file") or "TBD"
        lines.append(f"- `{comp['slug']}` → `{output}`")
    return "\n".join(lines)


def _format_style_rules(rules: list[str]) -> str:
    if not rules:
        return "No project-specific style rules defined."
    return "\n".join(f"- {r}" for r in rules)


def _format_string_list(values: list[str], *, default: str) -> str:
    """Format a plain Markdown bullet list or return a default string."""
    cleaned = [v for v in values if v]
    if not cleaned:
        return default
    return "\n".join(f"- {v}" for v in cleaned)


_DIAGRAM_TOOL_MAP: dict[str, tuple[str, str]] = {
    # tool-name-lower → (display-name, file-extension)
    "mermaid": ("Mermaid", "mmd"),
    "graphviz": ("Graphviz/DOT", "dot"),
    "dot": ("Graphviz/DOT", "dot"),
    "plantuml": ("PlantUML", "puml"),
    "d2": ("D2", "d2"),
    "drawio": ("Draw.io", "drawio"),
}


def _derive_diagram_tools(tools: list[dict[str, Any]]) -> tuple[str, str]:
    """Return (diagram_tools_display, diagram_extension) from the tools list.

    Args:
        tools: List of tool dicts from the project description.

    Returns:
        Tuple of (display name string, file extension string).
    """
    for tool in tools:
        name_lower = tool.get("name", "").lower()
        if name_lower in _DIAGRAM_TOOL_MAP:
            display, ext = _DIAGRAM_TOOL_MAP[name_lower]
            return display, ext
    # Default when no diagram tool is explicitly listed
    return "Mermaid or Graphviz/DOT", "mmd"


def _format_domain_agent_list(agent_slugs: list[str]) -> str:
    lines = []
    descriptions = {
        "work-summarizer": "synthesizes daily/weekly/monthly work summaries from plan artifacts and git history",
        "primary-producer": "drafts and revises primary deliverables",
        "quality-auditor": "read-only structural and prose quality audit",
        "cohesion-repairer": "repairs within-section cohesion failures",
        "style-guardian": "enforces voice and style fidelity",
        "technical-validator": "verifies technical accuracy against authority sources",
        "retrieval-integrator": "validates retrieval query, maintenance, and trigger contracts",
        "format-converter": "converts deliverables to final output format",
        "reference-manager": "manages the reference/bibliography database",
        "output-compiler": "assembles components into the final deliverable package",
        "visual-designer": "creates and revises diagrams and figures",
        "ux-auditor": "read-only user experience and accessibility auditor against the experiential-UX catalogue",
        "application-tester": "read-only headless Playwright application tester and debugger with auth-degradation, parity, SSRF, and mutation guards",
    }
    for slug in _dedupe_keep_order(agent_slugs):
        desc = descriptions.get(slug, "specialized domain agent")
        lines.append(f"- `@{slug}` — {desc}")
    return "\n".join(lines) if lines else "No domain agents selected."


def _dedupe_keep_order(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item in seen:
            continue
        seen.add(item)
        out.append(item)
    return out


def _format_workstream_expert_list(components: list[dict[str, Any]]) -> str:
    lines = []
    for comp in components:
        lines.append(f"- `@{comp['slug']}-expert` — {comp['name']}")
    return "\n".join(lines) if lines else "No workstream experts defined."


_MANUAL_TOKEN_FULLMATCH_RE = re.compile(r"\{MANUAL:([A-Z][A-Z0-9_]*)\}")


def _collect_manual_required(placeholder_map: dict[str, str]) -> list[dict[str, str]]:
    """Identify placeholders whose resolved value is itself a {MANUAL:...} token.

    Uses fullmatch to avoid false positives from composed values (e.g.
    authority hierarchy entries) whose text happens to contain MANUAL tokens
    as embedded documentation or path references.
    """
    manual = []
    for placeholder, value in placeholder_map.items():
        if value is None:
            continue
        if _MANUAL_TOKEN_FULLMATCH_RE.fullmatch(value.strip()):
            manual.append({
                "placeholder": placeholder,
                "agent_file": "multiple",
                "context": f"The placeholder {{{placeholder}}} could not be auto-resolved.",
                "suggestion": "",
            })
    return manual


def _read_existing_tool_doc(output_dir: Path | None, rel_path: str) -> str | None:
    """Return the existing on-disk content for *rel_path* under *output_dir*, or None if absent/unreadable."""
    if output_dir is None:
        return None
    try:
        target = (output_dir / rel_path).resolve()
        if target.is_file():
            return target.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    return None


def _collect_tool_metadata_manual_required(
    tool_agents: list[dict[str, Any]],
    reference_tools: list[dict[str, Any]],
    framework: str = "copilot-vscode",
    *,
    output_dir: Path | None = None,
) -> list[dict[str, str]]:
    """Return setup items for tool metadata fields still missing after enrichment."""
    manual: list[dict[str, str]] = []
    adapter = _adapter_for_framework(framework)
    seen: set[tuple[str, str]] = set()
    field_specs = (
        ("docs_url", "TOOL_DOCS_URL", "official documentation URL"),
        ("api_surface", "TOOL_API_SURFACE", "project-relevant API surface summary"),
        ("common_patterns", "TOOL_COMMON_PATTERNS", "tool-specific usage patterns and pitfalls"),
    )

    def add_items(specs: list[dict[str, Any]], *, reference: bool) -> None:
        for spec in specs:
            if reference:
                rel_path = f"references/{spec['slug']}-reference.md"
                doc_label = "reference file"
            else:
                # Operational tool doc — a skill (Claude) or reference doc (Copilot),
                # never an agent. Point setup items at the actual emitted path.
                # D.1: placement comes from the adapter hooks, not a hardcoded
                # framework string comparison.
                slug = spec["slug"]
                if adapter is not None and adapter.has_skill_concept():
                    # Directory-per-skill: Claude Code loads only `<name>/SKILL.md`.
                    # Setup docs sit one level below the framework root.
                    rel_path = adapter.skill_output_rel_path(slug)
                    doc_label = "skill document"
                else:
                    rel_path = (
                        adapter.tool_doc_rel_path(slug)
                        if adapter is not None
                        else f"references/ref-{slug[len('tool-'):] if slug.startswith('tool-') else slug}-reference.md"
                    )
                    doc_label = "reference document"

            existing_text = _read_existing_tool_doc(output_dir, rel_path)
            if existing_text is None and not reference and output_dir is not None and adapter is not None and adapter.has_skill_concept():
                # Antigravity/Codex adapters also resolve skills via project-root-relative tool_doc_rel_path.
                # Check skills_dir(<agents_dir>)/<slug>/SKILL.md as well so already-populated shared skills
                # (e.g. .agents/skills/<slug>/SKILL.md) are detected accurately.
                try:
                    skill_file = adapter.skills_dir(output_dir) / spec["slug"] / "SKILL.md"
                    if skill_file.is_file():
                        existing_text = skill_file.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    existing_text = None

            for field_name, placeholder, description in field_specs:
                if spec.get(field_name):
                    continue
                if existing_text is not None and f"{{MANUAL:{placeholder}}}" not in existing_text:
                    continue
                dedupe_key = (rel_path, placeholder)
                if dedupe_key in seen:
                    continue
                seen.add(dedupe_key)
                manual.append({
                    "placeholder": placeholder,
                    "agent_file": rel_path,
                    "context": (
                        f"The {doc_label} for '{spec['tool_name']}' is missing a {description}. "
                        "Add it to the tools[] entry in the project brief or extend the built-in tool metadata catalog."
                    ),
                    "suggestion": "",
                })

    add_items(tool_agents, reference=False)
    add_items(reference_tools, reference=True)
    return manual


def _collect_component_manual_required(components: list[dict[str, Any]]) -> list[dict[str, str]]:
    """Return setup items for unresolved per-component placeholders."""
    manual: list[dict[str, str]] = []
    for component in components:
        rel_path = f"{component['slug']}-expert.agent.md"
        field_specs = (
            ("description", "COMPONENT_SPEC", "component specification"),
            ("sections", "COMPONENT_SECTIONS", "section outline"),
            ("sources", "COMPONENT_SOURCES", "source list"),
            ("quality_criteria", "COMPONENT_QUALITY_CRITERIA", "quality criteria list"),
        )
        for field_name, placeholder, label in field_specs:
            value = component.get(field_name)
            if value:
                continue
            manual.append({
                "placeholder": placeholder,
                "agent_file": rel_path,
                "context": (
                    f"Component '{component['name']}' is missing its {label}. "
                    "Add the field to the component entry in the project brief so the expert brief renders completely."
                ),
                "suggestion": "",
            })
    return manual


def _description_text(description: dict[str, Any]) -> str:
    """Return a single string for keyword analysis."""
    parts = [
        description.get("project_goal", ""),
        description.get("project_name", ""),
        description.get("output_format", ""),
        " ".join(description.get("deliverables", [])),
        " ".join(c.get("description", "") for c in description.get("components", [])),
    ]
    # Include tool names, categories, and versions for richer keyword matching
    for t in description.get("tools", []):
        parts.append(t.get("name", ""))
        parts.append(t.get("category", ""))
        parts.append(t.get("version", ""))
    retrieval = description.get("retrieval_integration", {})
    if isinstance(retrieval, dict):
        parts.append(retrieval.get("mode", ""))
        parts.extend(retrieval.get("query_entrypoints", []))
        parts.extend(retrieval.get("maintenance_entrypoints", []))
        parts.extend(retrieval.get("trigger_sources", []))
    return " ".join(parts)


def _normalize_retrieval_integration(raw: Any) -> dict[str, Any]:
    """Normalize retrieval integration contract to a stable shape."""
    if not isinstance(raw, dict):
        return {
            "mode": "none",
            "query_entrypoints": [],
            "maintenance_entrypoints": [],
            "trigger_sources": ["manual"],
            "source_of_truth": [],
            "staleness_slo_minutes": 60,
            "trigger_contract_version": "v1",
        }

    mode = str(raw.get("mode", "none")).strip().lower()
    if mode not in _RETRIEVAL_MODES:
        mode = "none"

    def _list(name: str) -> list[str]:
        values = raw.get(name, [])
        if not isinstance(values, list):
            return []
        return [str(v) for v in values if str(v).strip()]

    trigger_sources = _list("trigger_sources")
    if not trigger_sources:
        trigger_sources = ["manual"]

    try:
        staleness = int(raw.get("staleness_slo_minutes", 60) or 60)
    except (TypeError, ValueError):
        staleness = 60

    return {
        "mode": mode,
        "query_entrypoints": _list("query_entrypoints"),
        "maintenance_entrypoints": _list("maintenance_entrypoints"),
        "trigger_sources": trigger_sources,
        "source_of_truth": _list("source_of_truth"),
        "staleness_slo_minutes": staleness,
        "trigger_contract_version": str(raw.get("trigger_contract_version", "v1") or "v1"),
    }


def _has_unknown_tool_metadata(
    tool_agents: list[dict[str, Any]],
    reference_tools: list[dict[str, Any]],
) -> bool:
    """Return True if any tool is missing docs_url, api_surface, or common_patterns.

    Args:
        tool_agents:    Specialist-tier tool agent specs from detect_tool_agents().
        reference_tools: Reference-tier tool specs from detect_reference_tools().

    Returns:
        True when at least one tool has an incomplete metadata set.
    """
    fields = ("docs_url", "api_surface", "common_patterns")
    for spec in list(tool_agents) + list(reference_tools):
        if any(not spec.get(f) for f in fields):
            return True
    return False


def _format_unresolved_tool_list(
    tool_agents: list[dict[str, Any]],
    reference_tools: list[dict[str, Any]],
    framework: str = "copilot-vscode",
) -> str:
    """Format a Markdown bullet list of tools with missing documentation metadata.

    Args:
        tool_agents:    Operational tool-doc specs from detect_tool_agents().
        reference_tools: Reference-tier tool specs from detect_reference_tools().
        framework:      Target framework — determines the doc path shown.

    Returns:
        Markdown string listing each tool with its missing fields, or a 'none'
        message when all tools are fully resolved.
    """
    fields_checked = (("docs_url", "docs URL"), ("api_surface", "API surface"), ("common_patterns", "usage patterns"))
    lines: list[str] = []
    adapter = _adapter_for_framework(framework)

    for spec in tool_agents:
        gaps = [label for field, label in fields_checked if not spec.get(field)]
        if gaps:
            slug = spec["slug"]
            if adapter is not None and adapter.has_skill_concept():
                prefix = adapter.framework_root_prefix()
                ref = adapter.tool_doc_rel_path(slug)
                doc_ref = f"skill `{prefix + '/' + ref if prefix else ref}`"
            else:
                base = slug[len("tool-"):] if slug.startswith("tool-") else slug
                ref = (
                    adapter.tool_doc_rel_path(slug)
                    if adapter is not None
                    else f"references/ref-{base}-reference.md"
                )
                doc_ref = f"reference doc `{ref}`"
            lines.append(
                f"- **{spec['tool_name']}** ({doc_ref}) "
                f"— missing: {', '.join(gaps)}"
            )

    for spec in reference_tools:
        gaps = [label for field, label in fields_checked if not spec.get(field)]
        if gaps:
            ref_path = f"references/{spec['slug']}-reference.md"
            lines.append(
                f"- **{spec['tool_name']}** (reference file `{ref_path}`) "
                f"— missing: {', '.join(gaps)}"
            )

    return "\n".join(lines) if lines else "No tools with missing metadata."


def _wasm_sandbox_record(description: dict[str, Any], agent_slugs: list[str]) -> dict[str, Any]:
    """Return the normalised ``wasm_sandbox`` record for the manifest (P01; fail closed).

    The symlink check runs against ``existing_project_path`` when it names a directory (brief data: it can only
    refuse more); the effective state repeats it under the CLI's real project root.

    Raises:
        ValueError: A malformed block (``wasm_config.normalize_wasm_sandbox``), naming the key path.
    """
    from agentteams.wasm_config import normalize_wasm_sandbox

    raw = description["wasm_sandbox"]
    if not isinstance(raw, dict):
        raise ValueError(f"wasm_sandbox must be an object (got {type(raw).__name__})")
    existing = description.get("existing_project_path")
    root = Path(existing) if isinstance(existing, str) and existing and Path(existing).is_dir() else None
    return normalize_wasm_sandbox(raw, agent_slugs=agent_slugs, project_root=root).to_record()
