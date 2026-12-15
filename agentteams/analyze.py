"""
analyze.py — Analyze a project description to produce a team manifest.

Takes the normalized description dict from ingest.py and produces a
team manifest dict conforming to schemas/team-manifest.schema.json.
"""

from __future__ import annotations

import sys
import re
from pathlib import Path

from agentteams.frameworks.canonical_paths import canonical_path_placeholders
from agentteams.frameworks.registry import FRAMEWORKS, agents_dir_for
from typing import Any

# _plan_output_files extracted to agentteams/output_plan.py (CH-07);
# re-exported so analyze._plan_output_files resolves unchanged.
from agentteams.write_policy import manifest_fields as _wp_manifest_fields
from agentteams.write_policy import resolve as _wp_resolve
from agentteams.control_plane_field import manifest_fields as _cpp_manifest_fields
from agentteams.frameworks._goose_egress import checked_goose_egress  # SEC-2026-11-24 C7
from agentteams import agent_refactor_codes as _agent_refactor_codes, branch_model as _branch_model, coord as _coord
from agentteams import github_management as _github_management, plan_paths as _plan_paths
from agentteams.output_plan import _plan_output_files  # noqa: F401,E402

from agentteams import tool_metadata_catalog
from agentteams._utils import _slugify, _slugify_tool_name
from agentteams.adopted_agents import format_adopted_routing_rows
from agentteams.analyze_tools import (  # CH-07 carve; re-exported
    classify_tool_importance,
    _classify_without_override,
    _merge_known_tool_metadata,
    detect_tool_agents,
    detect_reference_tools, _dedupe_preserve_order,
    _SPECIALIST_CATEGORIES,
    _SPECIALIST_TOOLS,
    _REFERENCE_CATEGORIES,
    _REFERENCE_TOOLS,
)
from agentteams.mcp_detect import detect_mcp_candidates
from agentteams.wasm_policy import ROUTING_ROWS_PLACEHOLDER, SECURITY_ROWS_PLACEHOLDER

from agentteams.recipe_fields import (  # noqa: E402,F401 (carved CH-07; re-exported)
    _normalize_recipe_parameters,
    _normalize_recipe_response,
    _normalize_recipe_retry,
)
from agentteams.manifest_format import (  # noqa: E402,F401 (carved CH-07; re-exported)
    _MANUAL_TOKEN_FULLMATCH_RE,
    _build_placeholder_map,
    _wasm_sandbox_record,
    _collect_component_manual_required,
    _collect_manual_required,
    _collect_tool_metadata_manual_required,
    _dedupe_keep_order,
    _default_output_format,
    _default_primary_output_dir,
    _default_reference_db_path,
    _default_style_reference_path,
    _derive_diagram_tools,
    _description_text,
    _post_production_placeholders,
    _format_agent_list,
    _format_authority_hierarchy,
    _format_authority_sources_list,
    _format_deliverable_type,
    _format_domain_agent_list,
    _format_string_list,
    _format_style_rules,
    _format_unresolved_tool_list,
    _format_workstream_expert_list,
    _format_workstream_source_map,
    _has_unknown_tool_metadata,
    _normalize_retrieval_integration,
)


# ---------------------------------------------------------------------------
# Archetype selection rules
# ---------------------------------------------------------------------------

#: (keywords in project description → archetype slug)
#: First match wins for each archetype; all applicable archetypes are included.
_ARCHETYPE_TRIGGERS: list[tuple[list[str], str]] = [
    # primary-producer is always included
    (["*"], "primary-producer"),
    # quality-auditor: always
    (["*"], "quality-auditor"),
    # cohesion-repairer: writing or documentation projects
    (["chapter", "essay", "paper", "book", "documentation", "doc", "report", "writing"], "cohesion-repairer"),
    # style-guardian: any project with a style reference or writing output
    (["style", "voice", "tone", "brand", "editorial", "chapter", "essay", "paper"], "style-guardian"),
    # technical-validator: code/data/technical projects AND academic/research work, whose
    # deliverables make verifiable claims against authority sources (its core job).
    (["python", "javascript", "rust", "go", "java", "code", "api", "function", "module", "script",
      "pipeline", "data", "sql", "database", "csv", "json", "yaml", "academic", "thesis"], "technical-validator"),
    # format-converter: any project producing a compiled output
    (["latex", "pdf", "pandoc", "html", "markdown", "compile", "build", "convert", "manuscript"], "format-converter"),
    # reference-manager: any project with citations or bibliography
    (["citation", "bibliography", "reference", "bib", "cite", "academic", "paper", "research"], "reference-manager"),
    # output-compiler: multi-component projects that need assembly
    (["chapter", "module", "component", "part", "section", "assemble", "compile", "build", "bundle"], "output-compiler"),
    # visual-designer: projects with figures, diagrams, or visual output
    (["figure", "diagram", "chart", "graph", "visualization", "image", "illustration", "dot", "graphviz"], "visual-designer"),
    # NOTE: module-doc-author/module-doc-validator are NOT keyword-triggered here.
    # They are gated behind _should_select_module_doc() (a tight, package-exclusive
    # decisive set) and added as a guaranteed pair in select_archetypes(), so a single
    # weak word like "package"/"distribution"/"install" can no longer force the pip-doc
    # agents onto API-consuming or report-generating projects.
]

_POST_PRODUCTION_OPERATION_KEYWORDS: tuple[str, ...] = (
    "mutation", "migrate", "migration", "backfill", "sync", "reconcile", "cleanup",
    "deploy", "release", "cutover", "remediation", "upgrade", "downgrade", "reindex",
    "rewrite", "delete", "state change",
)

_POST_PRODUCTION_VERIFICATION_KEYWORDS: tuple[str, ...] = (
    "verify", "verification", "validate", "validation", "post-production", "post production",
    "proof-of-completion", "proof of completion", "outcome", "final state", "correctness",
    "closure", "replay", "source-of-truth", "source of truth",
)

_POST_PRODUCTION_LEGACY_KEYWORDS: tuple[str, ...] = (
    "pipeline", "etl", "collector",
)

#: UX-auditor surface cues — tight UI/application phrases requiring co-occurrence
#: with an interaction/user cue. Deliberately excludes bare "ui", "ux", "html",
#: "report", and "cli" so CLI-only and report-only projects stay opt-in via the
#: schema-backed ``user_facing_surfaces`` field.
_UX_SURFACE_KEYWORDS: tuple[str, ...] = (
    "web app", "web application", "web interface", "desktop app", "desktop application",
    "mobile app", "mobile application", "frontend", "front-end", "user interface",
    "graphical interface", "gui", "dashboard", "browser extension", "screen reader", "wcag",
)

_UX_INTERACTION_KEYWORDS: tuple[str, ...] = (
    "user", "screen", "dialog", "form", "navigation", "layout", "button", "widget",
    "interactive", "accessibility", "usability", "onboarding", "visitor",
    "student", "learner", "child", "children", "patient", "customer",
)



#: Module-doc archetype selection — a tight, package-exclusive decisive set.
#: Any single occurrence is decisive; these tokens are uttered essentially only by
#: projects that publish a distributable package or produce API documentation, which
#: is exactly module-doc-author's charter. Deliberately excludes the weak words that
#: caused false positives (bare "pip"/"package"/"distribution"/"install"/"api
#: reference"/"changelog"/"wheel" — e.g. "knowledge distribution", a consumed API's
#: "api reference", or "reinventing the wheel").
_MODULE_DOC_KEYWORDS: tuple[str, ...] = (
    "pypi", "mkdocs", "sphinx", "readthedocs", "sdist",
)

#: module-doc-author and module-doc-validator are always selected as a pair (the
#: validator has no purpose without the author). Kept as a tuple so select_archetypes
#: can add both from a single code path — a structural guarantee against half-pairs.
_MODULE_DOC_ARCHETYPES: tuple[str, ...] = (
    "module-doc-author", "module-doc-validator",
)


def _should_select_module_doc(text: str) -> bool:
    """Return True when project text indicates a distributable-package or API-docs surface.

    A single occurrence of any token in :data:`_MODULE_DOC_KEYWORDS` is decisive. Unlike
    the previous single-keyword trigger list, bare ``package`` / ``distribution`` /
    ``install`` / ``api reference`` / ``changelog`` no longer select the pip-doc agents,
    so projects that merely consume an API, ship reports, or mention "knowledge
    distribution" are not forced to carry (and manually deactivate) module-doc agents.
    """
    if not isinstance(text, str):
        raise TypeError("text must be str")
    return any(_contains_keyword(text, kw) for kw in _MODULE_DOC_KEYWORDS)


def _should_select_post_production_auditor(text: str) -> bool:
    """Return True when project text indicates outcome-verification needs.

    To reduce noisy auto-selection, require contextual co-occurrence:
    - at least one operation/change cue, and
    - at least one verification/proof cue.
    """
    if not isinstance(text, str):
        raise TypeError("text must be str")

    has_operation = any(_contains_keyword(text, kw) for kw in _POST_PRODUCTION_OPERATION_KEYWORDS)
    has_verification = any(_contains_keyword(text, kw) for kw in _POST_PRODUCTION_VERIFICATION_KEYWORDS)
    has_legacy = any(_contains_keyword(text, kw) for kw in _POST_PRODUCTION_LEGACY_KEYWORDS)

    return (has_operation and has_verification) or (has_legacy and has_verification)


def _has_user_facing_surfaces_opt_in(description: dict[str, Any]) -> bool | None:
    """Return True if brief opts in via ``user_facing_surfaces``, False if explicitly disabled, None if absent."""
    if "user_facing_surfaces" not in description:
        return None
    val = description.get("user_facing_surfaces")
    if isinstance(val, bool):
        return val
    if isinstance(val, list):
        return any(isinstance(item, str) and item.strip() for item in val)
    return False


def _should_select_ux_auditor(description: dict[str, Any], text: str) -> bool:
    """Return True when the brief declares ``user_facing_surfaces`` or matches guarded UI cues."""
    if not isinstance(text, str):
        raise TypeError("text must be str")
    opt_in = _has_user_facing_surfaces_opt_in(description)
    if opt_in is not None:
        return opt_in
    has_surface = any(_contains_keyword(text, kw) for kw in _UX_SURFACE_KEYWORDS)
    has_interaction = any(_contains_keyword(text, kw) for kw in _UX_INTERACTION_KEYWORDS)
    return has_surface and has_interaction


def _ux_auditor_placeholders(archetypes: list[str]) -> dict[str, str]:
    """Return conditional ux-auditor placeholders (all empty when ``ux-auditor`` is not selected)."""
    if "ux-auditor" not in archetypes:
        return {
            "UX_AUDITOR_ROUTING_ROWS": "",
            "UX_BRIEF_SECTION": "",
            "UX_AUDIT_GATE_SECTION": "",
            "UX_AUDITOR_TERSE_ROLE": "",
        }
    return {
        "UX_AUDITOR_ROUTING_ROWS": (
            "\n| User experience and accessibility audit | `@ux-auditor` "
            "| User-facing surfaces, feature inventory, experiential-UX catalogue "
            "(`references/experiential-ux.reference.md`) |"
        ),
        "UX_BRIEF_SECTION": (
            "\n\n<!-- AGENTTEAMS:BEGIN ux_brief v=1 -->\n"
            "### User-facing components\n\n"
            "When the component is something a person reads or operates (a screen, a generated report, a\n"
            "command-line prompt, an error message, a notification), the Component Brief also states:\n\n"
            "1. **Users:** who, how often, how skilled in the task; whether children are likely users; whether use\n"
            "   is joint or mandated.\n"
            "2. **Context profile** from `references/experiential-ux.reference.md` §4, with the reason.\n"
            "3. **Signal budget** for the surface: how many attention-demanding signals it may emit.\n"
            "4. **Patterns in scope:** the catalogue IDs that apply, taken from the build checklist (reference §6)\n"
            "   for the phases this component covers. Always include `XA-01`, `XA-02`, `XS-04` and `XS-09`.\n"
            "5. **Shared vocabulary:** the labels, severity scheme and section order this component must reuse\n"
            "   from existing surfaces, so that one idea has one name and one rendering.\n"
            "6. **Delivery note:** the producer lists each pattern ID in scope and where it is met. An ID that\n"
            "   could not be met is reported, not dropped.\n\n"
            "The brief asks for no decoration, sound, motion or game element beyond what the chosen context\n"
            "profile and the catalogue allow. Where the profile allows one (for example matched sound in a\n"
            "children's learning product, or a quiet informative sound a user has switched on), the brief names\n"
            "the pattern that permits it (`XS-01`, `XS-11`, `XS-12`, `XM-03`, `XM-04`).\n"
            "<!-- AGENTTEAMS:END ux_brief -->"
        ),
        "UX_AUDIT_GATE_SECTION": (
            "\n\n**UX audit.** When a plan creates or changes a user-facing surface, add a step for `@ux-auditor`\n"
            "after the producer's step and before the closing consistency check.\n\n"
            "- A fail in an `XA` pattern that rests on a WCAG 2.2 Level A or AA criterion is severity S1 and is\n"
            "  reported to the operator before the plan closes.\n"
            "- An `XE` finding, or any finding that involves personal data, goes to `@security`. A `@security`\n"
            "  HALT on it stops the plan (C-2). An unresolved CONDITIONAL PASS on it blocks plan closeout. Either\n"
            "  is recorded in `references/security-decisions.log.csv`.\n"
            "- **Interim cap.** Until a person has verified the quoted codes behind `XE-01` to `XE-05` (the\n"
            "  reference's provenance note says whether that has happened), a fail in those patterns is rated at\n"
            "  most S2. The routing to `@security` above does not depend on the severity.\n"
            "- An unresolved finding at S2 under the reference's rule 6 (`XS-09` in a report or view about\n"
            "  people or risk) is also reported to the operator before the plan closes.\n"
            "- Every other finding is advisory.\n\n"
            "The UX auditor is not run on plans that touch no user-facing surface, and is never a per-change gate.\n"
            "The first audit of a product starts with the full feature inventory; later audits may reuse it and\n"
            "re-inventory only what the plan touches."
        ),
        "UX_AUDITOR_TERSE_ROLE": ", `@ux-auditor`",
    }


def _contains_keyword(text: str, keyword: str) -> bool:
    """Return True if keyword appears as a standalone word (or its plural).

    Word-boundary matching avoids substring collisions such as matching "sync"
    inside "async", "doc" inside "docker", or "pip" inside "pipeline". A trailing
    English plural (-s/-es) is tolerated so "chapter" still matches "chapters" and
    "module" matches "modules" — a plural is the same word, whereas "docker" is
    not an inflection of "doc".
    """
    if not isinstance(text, str):
        raise TypeError("text must be str")
    if not isinstance(keyword, str):
        raise TypeError("keyword must be str")

    if not keyword:
        return False
    # Accept optional hyphen/space variants for phrase matching.
    normalized = re.escape(keyword).replace(r"\ ", r"[-\s]+")
    pattern = rf"(?<![a-z0-9]){normalized}(?:es|s)?(?![a-z0-9])"
    return re.search(pattern, text) is not None

#: Always-included governance agent slugs (tier 2)
GOVERNANCE_AGENTS = [
    "navigator",
    "security",
    "code-hygiene",
    "adversarial",
    "conflict-auditor",
    "conflict-resolution",
    "cleanup",
    "agent-updater",
    "agent-refactor",
    "repo-liaison",
    "git-operations",
]

#: Always-included operational domain agents (generated for every project)
ALWAYS_INCLUDED_DOMAIN_AGENTS = [
    "work-summarizer",
]


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

#: Brief lists copied into the manifest as given, so later steps see them without the description re-attached:
#: memory-index extra dirs/globs (W22) and named files (P7), exclusions (content moved to a private repo), extra
#: code-index dirs, and the frozen surfaces a cross-surface write (--refresh-index of every copy) leaves alone.
_LIST_PASSTHROUGH_KEYS = ("memory_index_extra_dirs", "memory_index_extra_files", "memory_index_exclude",
                          "code_index_extra_dirs", "frozen_surfaces", "s10_cooldown_exempt_repos")


def build_manifest(description: dict[str, Any], *, framework: str = "copilot-vscode") -> dict[str, Any]:
    """Build and return a team manifest from a normalized project description.

    Args:
        description: Normalized project description from ingest.load().
        framework:   Target agent framework ('copilot-vscode', 'copilot-cli', 'claude').

    Returns:
        Team manifest dict conforming to schemas/team-manifest.schema.json.
    """
    project_name = _resolve_project_name(description)
    project_goal = description["project_goal"]
    project_type = classify_project_type(description)
    # F8/F-2: propagate the operator's canonical project root (when given) so
    # downstream artifact emitters (e.g. memory-index) do not have to guess
    # from output_dir layout.
    existing_project_path = description.get("existing_project_path")

    # Core path fields
    primary_output_dir = description.get("primary_output_dir") or _default_primary_output_dir(project_type)
    build_output_dir = description.get("build_output_dir") or "build/"
    figures_dir = description.get("figures_dir") or "figures/"
    reference_db_path = description.get("reference_db_path") or _default_reference_db_path(description)
    style_reference_path = description.get("style_reference") or _default_style_reference_path(description)
    deliverable_type = _format_deliverable_type(description.get("deliverables", []), project_type)
    output_format = description.get("output_format") or _default_output_format(project_type)
    conversion_pipeline = description.get("conversion_pipeline")
    pip_package_name = description.get("pip_package_name")
    doc_site_config_file = description.get("doc_site_config_file")
    retrieval_integration = _normalize_retrieval_integration(description.get("retrieval_integration"))
    retrieval_enabled = retrieval_integration.get("mode", "none") != "none"

    # Workspace privilege profile (write-confinement posture). Default is "confined" as of
    # 2026-W39 (was "cooperative"): sandbox is ENABLED BY DEFAULT for every qualifying
    # provider. A missing field normalizes to host_features.DEFAULT_PRIVILEGE_PROFILE via
    # validate_privilege_profile below. confined/exclusive expand to the sandbox host
    # feature in the CLI layer (host_features.expand_privilege_profile) — Claude Code's
    # native OS sandbox block, Goose's Seatbelt example, or the neutral launcher — inert
    # until the operator merges the emitted example. Opt out with "cooperative". Carried
    # onto the manifest so the emitter and the expansion read a single source of truth.
    from agentteams import host_features

    # Whether the operator EXPLICITLY chose a profile, recorded BEFORE the default is
    # applied. The 2026-W39 default flip (cooperative→confined) makes a missing field
    # resolve to "confined" so write-confinement is emitted by default — but that emission
    # is an INERT example (never live settings/config). The one NON-inert artifact keyed on
    # the profile is the Claude constitutional-gate.py fail-closed flip
    # (claude._apply_fail_closed_policy), which rewrites a wired live hook. To keep the
    # default flip genuinely inert-until-merged, that disruptive flip is gated on EXPLICIT
    # opt-in (see the emitter), not on the defaulted profile — so an existing team's live
    # hook behavior never changes on a routine --update it did not ask for.
    privilege_profile_explicit = description.get("privilege_profile") is not None
    privilege_profile = host_features.validate_privilege_profile(
        description.get("privilege_profile")
    )
    # P00: the dedicated OS-sandbox switch, independent of the profile. Carried only when the
    # brief sets it (so a team without it keeps a byte-identical manifest); a typo fails closed.
    from agentteams.sandbox_state import validate_os_sandbox

    os_sandbox = validate_os_sandbox(description.get("os_sandbox"))
    workspace_write_roots = description.get("workspace_write_roots")
    # Sanctioned loopback egress proxy for an EXCLUSIVE goose team (network-isolated). Wired
    # here so it is reachable (audit 2026-W39, C1): the goose Seatbelt emitter re-allows this
    # ONE loopback endpoint. Seatbelt accepts only localhost/* as the host.
    goose_egress_proxy = checked_goose_egress(description.get("goose_egress_proxy"), framework, privilege_profile)
    coordination_write_roots = description.get("coordination_write_roots")
    goose_tool_scoping = description.get("goose_tool_scoping")
    # Orchestrator-only-writes pilot (opt-in): only the non-default value reaches the manifest, so a team
    # without the switch keeps a byte-identical manifest. The audit's AR_WRITE_POLICY check keys on it.
    write_policy = _wp_resolve(description, framework)
    if write_policy == "orchestrator-only":
        # Only grant-mode recipes derive their extensions from declared tools (see write_policy.resolve).
        goose_tool_scoping = "grant"

    # Strict agent-privilege switch (enforce decision signing). Defaults ON: an absent field
    # means the team gets the enforcement when it is (re)generated/updated (the emitted
    # references/agent-privilege.json is what the gate reads; an absent file is treated as
    # OFF at read time, so a not-yet-updated workspace never breaks by surprise). Set false
    # in the brief to keep the legacy behavior.
    enforce_decision_signing = description.get("enforce_decision_signing")
    if enforce_decision_signing is None:
        enforce_decision_signing = True
    enforce_decision_signing = bool(enforce_decision_signing)

    # Management-repository endowment (default OFF / empty; fully backward-compatible). A manager
    # team may issue signed management directives; a managed team lists the managers whose signed,
    # exact-scope, non-destructive directives it will honour without re-asking the operator. See
    # schemas/project-description.schema.json and references/instruction-authority.reference.md.
    is_management_repo = bool(description.get("is_management_repo") or False)
    authorized_managers = [
        str(m).strip() for m in (description.get("authorized_managers") or []) if str(m).strip()
    ]

    # Stable team identity for cross-workspace capability grants (P2; see schema). Slug
    # default made pattern-safe (_slugify can leave a leading hyphen or empty for non-ASCII).
    team_id = description.get("team_id") or _slugify(project_name).lstrip("-") or "team"

    # Archetype selection
    if "selected_archetypes" in description:
        archetypes = description["selected_archetypes"]
    else:
        archetypes = select_archetypes(description)

    if retrieval_enabled and "retrieval-integrator" not in archetypes:
        archetypes = list(archetypes) + ["retrieval-integrator"]

    # research-analyst: gated on an EXPLICIT opt-in capability flag, never inferred from project
    # type/tools — unlike other archetypes, selecting this recommends a real runtime dependency
    # (agentteams[research]) the generated project's own code would import, not just a rendered
    # instruction file. Force-appended after both the auto-select and selected_archetypes-override
    # paths (mirroring retrieval-integrator above), so an unrelated selected_archetypes override
    # never silently drops it.
    research_capability_enabled = "research_verification" in description.get("capabilities", [])
    if research_capability_enabled and "research-analyst" not in archetypes:
        archetypes = list(archetypes) + ["research-analyst"]

    # agentteams-updater: gated on an EXPLICIT opt-in and deliberately NEVER inferred. It proposes
    # updates to *other* repositories' deployed agentteams instances, so it belongs to the team
    # doing the maintaining — in practice agentteams itself — not to every team that happens to
    # mention updates. Generating it into a consumer would hand each team an agent whose whole
    # subject is editing that team's own instruction files, which is the footgun the 2026-07-31
    # design audit ruled out. Force-appended like research-analyst above so an unrelated
    # selected_archetypes override cannot silently drop it.
    if (
        "instance_maintenance" in description.get("capabilities", [])
        and "agentteams-updater" not in archetypes
    ):
        archetypes = list(archetypes) + ["agentteams-updater"]

    # vulnerability_remediation (2026-10-22): the agent that triages the daily `agentteams.vulnscan`
    # scan and queues remediation requests for the host-side executor. Explicit opt-in only (it is
    # meaningful only where the operator runs the scanner and signs standing grants), force-appended
    # like the archetypes above so a selected_archetypes override cannot silently drop it.
    if (
        "vulnerability_remediation" in description.get("capabilities", [])
        and "vuln-remediation" not in archetypes
    ):
        archetypes = list(archetypes) + ["vuln-remediation"]

    # MCP catalogue (2026-10-07): validate the brief's opt-ins/exclusions up front (an unknown id is an error
    # here, not a silent skip at emission), and bring in the PR agents when the brief opts into a GitHub server
    # or sets pr_management. Explicit opt-in only, force-appended like the two above.
    from agentteams import mcp_catalog

    mcp_catalog_opt_ins, mcp_catalog_excludes = mcp_catalog.selection(description)
    if mcp_catalog.wants_pr_agents(description):
        archetypes = [*archetypes, *(a for a in ("pr-manager", "pr-notifier", "devops-bloat") if a not in archetypes)]

    if _has_user_facing_surfaces_opt_in(description) is True and "ux-auditor" not in archetypes:
        archetypes = [*archetypes, "ux-auditor"]

    # A research-type project with no research capability declared is the single most common way
    # this framework ships a literature-review team that cannot look anything up: measured
    # 2026-07-30, neither of the two downstream research teams had the flag set, so the
    # external-retrieval quality gate governed a path no agent could take.
    #
    # This records an ADVISORY and deliberately does not auto-enable. Selecting research-analyst
    # pulls a real runtime dependency (agentteams[research]) into the generated project, which is
    # exactly why the flag above is explicit opt-in; silently flipping it here would override a
    # documented decision rather than surface it. The advisory lands on the manifest — an
    # advisory nobody can read is decoration.
    research_advisory = (
        project_type == "research" and not research_capability_enabled
    )

    # Tool agents
    tool_agents = detect_tool_agents(description.get("tools", []))

    # Reference-tier tools
    reference_tools = detect_reference_tools(description.get("tools", []))

    # Auto-include tool-doc-researcher when any tool has missing metadata
    if _has_unknown_tool_metadata(tool_agents, reference_tools):
        if "tool-doc-researcher" not in archetypes:
            archetypes = list(archetypes) + ["tool-doc-researcher"]

    # Archetype-implied agents: certain archetypes depend on specific domain agents
    # that may not be independently triggered by keyword matching.
    _ARCHETYPE_IMPLIES: dict[str, list[str]] = {
        "post-production-auditor": ["technical-validator"],
        "ux-auditor": ["technical-validator"],
    }
    archetypes = list(archetypes)
    for archetype, implied in _ARCHETYPE_IMPLIES.items():
        if archetype in archetypes:
            for dep in implied:
                if dep not in archetypes:
                    archetypes.append(dep)

    # Components
    components = _normalize_components(description.get("components", []))

    # Authority hierarchy
    authority_hierarchy = build_authority_hierarchy(description)
    components = _enrich_component_sources(components, authority_hierarchy)

    # Workstream expert slugs
    workstream_expert_slugs = [f"{c['slug']}-expert" for c in components]

    # Tool docs are reference/skill documents, NOT agents — they are never
    # added to the orchestrator's `agents:` handoff roster. Including their
    # slugs here would make the orchestrator advertise handoffs to `@tool-*`
    # targets that no `.agent.md` backs, tripping audit AR_DANGLING_AGENT_SLUG.

    # All domain agent slugs (always-included + archetypes only)
    domain_agent_slugs = _dedupe_keep_order(
        ALWAYS_INCLUDED_DOMAIN_AGENTS + list(archetypes)
    )

    # Full slug list for orchestrator
    all_slugs = (
        ["orchestrator"]
        + GOVERNANCE_AGENTS
        + domain_agent_slugs
        + workstream_expert_slugs
    )

    # Auto-resolved placeholder map
    diagram_tools, diagram_extension = _derive_diagram_tools(description.get("tools", []))
    auto_resolved = _build_placeholder_map(
        project_name=project_name,
        project_goal=project_goal,
        primary_output_dir=primary_output_dir,
        build_output_dir=build_output_dir,
        figures_dir=figures_dir,
        reference_db_path=reference_db_path or "{MANUAL:REFERENCE_DB_PATH}",
        style_reference_path=style_reference_path or "{MANUAL:STYLE_REFERENCE_PATH}",
        deliverable_type=deliverable_type,
        output_format=output_format,
        conversion_pipeline=conversion_pipeline or "{MANUAL:CONVERSION_PIPELINE}",
        pip_package_name=pip_package_name or ("{MANUAL:PIP_PACKAGE_NAME}" if "module-doc-author" in archetypes else ""),
        doc_site_config_file=doc_site_config_file or ("{MANUAL:DOC_SITE_CONFIG_FILE}" if "module-doc-author" in archetypes else ""),
        project_redteam_notes=description.get("redteam_notes") or "<!-- Add project-specific redteam probes and notes here. -->",
        authority_hierarchy=_format_authority_hierarchy(authority_hierarchy),
        authority_sources_list=_format_authority_sources_list(authority_hierarchy),
        reference_key_convention=description.get("reference_key_convention", "AuthorYear"),
        agent_slug_list=_format_agent_list(all_slugs),
        domain_agent_slugs=_format_agent_list(domain_agent_slugs),
        workstream_expert_slugs=_format_agent_list(workstream_expert_slugs),
        **canonical_path_placeholders(framework),  # TEAM_INSTRUCTIONS_FILE, TEAM_AGENTS_DIR, CONFLICT_LOG_PATH, ...
        workstream_source_map=_format_workstream_source_map(components),
        style_rules_summary=_format_style_rules(description.get("style_rules", [])),
        domain_agent_list=_format_domain_agent_list(ALWAYS_INCLUDED_DOMAIN_AGENTS + list(archetypes)),
        workstream_expert_list=_format_workstream_expert_list(components),
        diagram_tools=diagram_tools,
        diagram_extension=diagram_extension,
        component_slug="<component-slug>",
        unresolved_tool_list=_format_unresolved_tool_list(tool_agents, reference_tools, framework),
        retrieval_mode=retrieval_integration.get("mode", "none"),
        retrieval_query_entrypoints=_format_string_list(
            retrieval_integration.get("query_entrypoints", []),
            default="No retrieval query entrypoints declared."
        ),
        retrieval_maintenance_entrypoints=_format_string_list(
            retrieval_integration.get("maintenance_entrypoints", []),
            default="No retrieval maintenance entrypoints declared."
        ),
        retrieval_trigger_sources=_format_string_list(
            retrieval_integration.get("trigger_sources", []),
            default="manual"
        ),
        retrieval_source_of_truth=_format_string_list(
            retrieval_integration.get("source_of_truth", []),
            default="No retrieval source-of-truth declared."
        ),
        retrieval_staleness_slo_minutes=str(retrieval_integration.get("staleness_slo_minutes", 60)),
        retrieval_trigger_contract_version=retrieval_integration.get("trigger_contract_version", "v1"),
        security_data_generated_at="Not yet generated",
        security_source_registry=(
            "- CISA KEV (https://www.cisa.gov/known-exploited-vulnerabilities-catalog)\\n"
            "- MITRE CVE (https://cve.org/)\\n"
            "- FIRST EPSS (https://www.first.org/epss/)"
        ),
        security_current_threats_summary=(
            "- Live vulnerability snapshot will be generated during team initialization/update."
        ),
        security_prevention_playbook=(
            "- Patch KEV-listed CVEs first based on active exploitation evidence.\\n"
            "- Prioritize high EPSS vulnerabilities for rapid mitigation.\\n"
            "- Validate compensating controls when patching is delayed."
        ),
        security_vulnerability_watch_json=(
            '{"generated_at":"","sources":[],"vulnerabilities":[],"notes":"Generated during initialization/update."}'
        ),
        security_llm_threats_summary=(
            "- LLM threat intelligence will be generated during team initialization/update.\n"
            "  Reference: https://owasp.org/www-project-top-10-for-large-language-model-applications/"
        ),
        security_osv_packages_summary=(
            "- Package-level vulnerability data will be generated during team initialization/update."
        ),
    )
    auto_resolved.update(_coord.coordination_placeholders(description))

    if "post-production-auditor" in archetypes:
        auto_resolved.update(_post_production_placeholders(description, authority_hierarchy))

    # Adopted-agent routing rows: empty until adopt_orphan_agents fills them, so a team
    # with no adopted agents renders its orchestrator routing table byte-identically.
    auto_resolved["ADOPTED_AGENT_ROUTING_ROWS"] = ""
    # WASM plan P14: wasm_policy.populate_placeholders fills these once the switch is resolved ("" while off).
    auto_resolved[SECURITY_ROWS_PLACEHOLDER] = auto_resolved[ROUTING_ROWS_PLACEHOLDER] = ""
    auto_resolved.update(_branch_model.default_placeholders())  # filled by branch_model at render time
    # #453 opt-in: "" unless the brief sets agent_refactor.violation_codes, so the default render is byte-identical.
    auto_resolved[_agent_refactor_codes.PLACEHOLDER] = _agent_refactor_codes.section(description)
    auto_resolved.update(_github_management.placeholders(description, archetypes)  # names only rostered PR roles
                         | _plan_paths.placeholders(description))  # plans/ unless legacy_plan_folder opts out
    auto_resolved.update(_ux_auditor_placeholders(archetypes))

    # Manual-required placeholders (unfilled MANUAL tokens)
    manual_required = _collect_manual_required(auto_resolved)

    # Also flag MANUAL tokens embedded in structured authority source paths
    # (these won't be in auto_resolved as top-level keys, so fullmatch won't catch them)
    _seen_manual = {item["placeholder"] for item in manual_required}
    for src in authority_hierarchy:
        path = src.get("path", "")
        m = _MANUAL_TOKEN_FULLMATCH_RE.fullmatch(path.strip())
        if m:
            token = m.group(1)
            if token not in _seen_manual:
                _seen_manual.add(token)
                manual_required.append({
                    "placeholder": token,
                    "agent_file": "multiple",
                    "context": (
                        f"Authority source '{src['name']}' has an unresolved path. "
                        f"Replace {{{{MANUAL:{token}}}}} with the actual path."
                    ),
                    "suggestion": f"Provide the path to '{src['name']}'.",
                })

    tool_out_dir = agents_dir_for(framework, Path(existing_project_path)) if existing_project_path and framework in FRAMEWORKS else None
    manual_required.extend(_collect_tool_metadata_manual_required(tool_agents, reference_tools, framework, output_dir=tool_out_dir))
    manual_required.extend(_collect_component_manual_required(components))

    # Output file plan
    output_files = _plan_output_files(archetypes, tool_agents, reference_tools, components, framework)
    git_workflow = _branch_model.plan_files(description, output_files)  # integration only; trunk: None

    manifest = {
        "schema_version": "1.0",
        "project_name": project_name,
        "project_goal": project_goal,
        "project_type": project_type,
        "framework": framework,
        "existing_project_path": existing_project_path,
        "primary_output_dir": primary_output_dir,
        "build_output_dir": build_output_dir,
        "figures_dir": figures_dir,
        "reference_db_path": reference_db_path,
        "style_reference_path": style_reference_path,
        "deliverable_type": deliverable_type,
        "output_format": output_format,
        "conversion_pipeline": conversion_pipeline,
        "team_id": team_id,
        "privilege_profile": privilege_profile,
        "privilege_profile_explicit": privilege_profile_explicit,
        **({"os_sandbox": os_sandbox} if os_sandbox is not None else {}),
        "enforce_decision_signing": enforce_decision_signing,
        **({"is_management_repo": True} if is_management_repo else {}),
        **({"authorized_managers": authorized_managers} if authorized_managers else {}),
        **({"workspace_write_roots": list(workspace_write_roots)} if workspace_write_roots else {}),
        **({"goose_egress_proxy": goose_egress_proxy} if goose_egress_proxy else {}),
        **({"coordination_write_roots": list(coordination_write_roots)} if coordination_write_roots else {}),
        **({"goose_tool_scoping": goose_tool_scoping} if goose_tool_scoping else {}),
        **_wp_manifest_fields(description, write_policy),  # write_policy (and R6 mcp_grants) under the switch
        **_cpp_manifest_fields(description),  # control_plane_protect only when the brief's value is True
        **({"mcp_catalog": mcp_catalog_opt_ins} if mcp_catalog_opt_ins else {}),
        **({"mcp_catalog_exclude": mcp_catalog_excludes} if mcp_catalog_excludes else {}),
        **({"protected_read_paths": list(description["protected_read_paths"])} if description.get("protected_read_paths") else {}),
        # P3-3 opt-in: emit only when true (keeps the default block byte-identical); resolves
        # denyRead `~/` paths to abspaths in the emitter so enforcement does not depend on `~`.
        **({"resolve_deny_read_abspath": True} if description.get("resolve_deny_read_abspath") else {}),
        **({"memory_index_include_ignored": True} if description.get("memory_index_include_ignored") is True else {}),
        # Follow-up #8 phase 2 opt-in, only a JSON true: off keeps the manifest and every emitted sandbox byte-identical.
        **({"protect_prompt_roots": True} if description.get("protect_prompt_roots") is True else {}),
        # Opt-in override for the framework-watch ≤24h standard-conformance-check section. Emitted
        # only when the brief sets an explicit bool; otherwise absent, and cli/generate.py defaults
        # it on for teams that maintain framework adapters (a "framework-adapters" component).
        **(
            {"framework_conformance_check": description["framework_conformance_check"]}
            if isinstance(description.get("framework_conformance_check"), bool)
            else {}
        ),
        **_agent_refactor_codes.manifest_fields(description),  # #453 opt-in; absent unless turned on
        "retrieval_trigger_contract_version": retrieval_integration.get("trigger_contract_version", "v1"),
        "retrieval_integration": retrieval_integration,
        **(
            {
                "advisories": [
                    {
                        "code": "research-capability-unset",
                        "message": (
                            "project_type is 'research' but capabilities does not include "
                            "'research_verification', so no research-analyst is generated and "
                            "the team has no external-retrieval path. Add "
                            "\"research_verification\" to capabilities in the project "
                            "description to enable it (this also adds the agentteams[research] "
                            "runtime dependency)."
                        ),
                    }
                ]
            }
            if research_advisory
            else {}
        ),
        "selected_archetypes": archetypes,
        "tool_agents": tool_agents,
        "reference_tools": reference_tools,
        "components": components,
        "authority_hierarchy": authority_hierarchy,
        "agent_slug_list": all_slugs,
        "domain_agent_slugs": domain_agent_slugs,
        "workstream_expert_slugs": workstream_expert_slugs,
        "governance_agents": GOVERNANCE_AGENTS,
        "auto_resolved_placeholders": auto_resolved,
        "manual_required_placeholders": manual_required,
        "output_files": output_files,
        **{key: description.get(key) or [] for key in _LIST_PASSTHROUGH_KEYS},  # read directly, as given
        "project_rules_source": description.get("project_rules_source") or "",  # rules_projection's source
        # Rule S-10 cooldown deprecation request (agentteams#592): strictly the boolean True, anything else is False.
        # Only cli/s10_deprecation_gate turns it into s10_cooldown_deprecated_authorized, which the render reads.
        "s10_cooldown_deprecated": description.get("s10_cooldown_deprecated") is True,
        "memory_index_query_log": description.get("memory_index_query_log") is True,  # R7, opt-in, local only
    }
    # MCP-suitability detection (report §5): advisory, populated only when the brief declares mcp_hints; never provisions.
    mcp_candidates = detect_mcp_candidates(
        description, write_policy=write_policy == "orchestrator-only", roster=all_slugs,
        components=[c["slug"] for c in components])
    if mcp_candidates:
        manifest["mcp_candidates"] = [c.to_manifest_entry() for c in mcp_candidates]
    if git_workflow:
        manifest["git_workflow"] = git_workflow
    if "wasm_sandbox" in description:  # P01: carried only when the brief has the block (else byte-identical)
        manifest["wasm_sandbox"] = _wasm_sandbox_record(description, all_slugs)
    if "agent_runtime" in description:  # model and effort per role; carried only when present
        from agentteams import agent_runtime as _agent_runtime
        manifest["agent_runtime"] = _agent_runtime.to_manifest(_agent_runtime.parse(description))
    if "wasm_runtime" in description:  # P08 (--framework wasm runtime.json): carried only when present
        from agentteams.wasm_agent.team import normalize_wasm_runtime
        manifest["wasm_runtime"] = normalize_wasm_runtime(description["wasm_runtime"])
    # Specified-server automation (report §5.4/§6): copy operator-DECLARED server definitions through to the
    # manifest verbatim, only when the description declares mcp_servers (else unchanged). Each entry is validated
    # against mcp-server.schema.json at emission (mcp_emit._inert_problems); inert here — nothing is provisioned.
    declared_servers = description.get("mcp_servers")
    if isinstance(declared_servers, list) and declared_servers:
        # D.3 bug fix: mcp-server.schema.json requires mcp_server_schema_version
        # but no production code wrote it — fill the current default at adoption
        # so operator-declared servers satisfy the schema even when they omit it.
        from agentteams.mcp_emit import normalize_mcp_server_defaults

        manifest["mcp_servers"] = [normalize_mcp_server_defaults(s) for s in declared_servers]
    # Phase-4a goose-native (opt-in): copy operator-DECLARED Goose recipe parameters
    # through to the manifest. Added only when non-empty, so manifests for briefs
    # that declare none are byte-identical (mirrors the mcp_servers pattern above).
    raw_params = list(description.get("recipe_parameters") or [])
    if "vulnerability_remediation" in description.get("capabilities", []) and not any(
            isinstance(p, dict) and p.get("key") == "task" for p in raw_params):
        # `vulnscan agent-run` starts the orchestrator with `--params task=...`; goose rejects an undeclared param.
        raw_params.append({"key": "task", "input_type": "string", "requirement": "optional", "default": "",
                           "description": "Task for an unattended run (set by `vulnscan agent-run`)."})
    recipe_parameters = _normalize_recipe_parameters(raw_params)
    if recipe_parameters:
        manifest["recipe_parameters"] = recipe_parameters
    # Phase-4b goose-native (opt-in): copy a declared Goose recipe response schema
    # through to the manifest. Added only when valid, so manifests without one are
    # byte-identical.
    recipe_response = _normalize_recipe_response(description.get("recipe_response"))
    if recipe_response:
        manifest["recipe_response"] = recipe_response
    # Phase-4c goose-native (opt-in): copy a declared Goose recipe retry config
    # through to the manifest. Added only when it has ≥1 valid check, so manifests
    # without one are byte-identical.
    recipe_retry = _normalize_recipe_retry(description.get("recipe_retry"))
    if recipe_retry:
        manifest["recipe_retry"] = recipe_retry
    # A1 (2026-08-15, scoped): raw style_rules, alongside the existing formatted
    # style_rules_summary string. agents_md.py's code-style section needs to tell
    # "no rules declared" apart from "rules declared" to omit cleanly when absent —
    # style_rules_summary's placeholder text ("No project-specific style rules
    # defined.") is not a safe presence signal to branch on. Added only when
    # non-empty, so manifests for briefs that declare none are byte-identical
    # (mirrors the mcp_servers/recipe_* pattern above).
    style_rules = description.get("style_rules")
    if isinstance(style_rules, list) and style_rules:
        manifest["style_rules"] = list(style_rules)
    return manifest


# ---------------------------------------------------------------------------
# Classification
# ---------------------------------------------------------------------------

def classify_project_type(description: dict[str, Any]) -> str:
    """Return a project type string based on keyword analysis."""
    text = _description_text(description).lower()

    writing_kw = {"chapter", "essay", "paper", "book", "manuscript", "article", "thesis", "report"}
    software_kw = {"module", "function", "api", "class", "python", "javascript", "rust", "go", "java", "code"}
    data_kw = {"pipeline", "dataset", "csv", "etl", "dataframe", "sql", "database", "transform"}
    research_kw = {"research", "hypothesis", "experiment", "citation", "bibliography", "academic", "study"}
    doc_kw = {"documentation", "docs", "readme", "wiki", "manual", "guide"}

    # Word-boundary matching (not bare substring `in`) so short keywords like
    # "go"/"api" don't spuriously match inside "mango"/"rapid" and misclassify.
    scores = {
        "writing": sum(1 for kw in writing_kw if _contains_keyword(text, kw)),
        "software": sum(1 for kw in software_kw if _contains_keyword(text, kw)),
        "data-pipeline": sum(1 for kw in data_kw if _contains_keyword(text, kw)),
        "research": sum(1 for kw in research_kw if _contains_keyword(text, kw)),
        "documentation": sum(1 for kw in doc_kw if _contains_keyword(text, kw)),
    }

    if all(v == 0 for v in scores.values()):
        return "unknown"

    top = max(scores, key=lambda k: scores[k])

    # Mixed: if two types both score >= 2
    sorted_scores = sorted(scores.values(), reverse=True)
    if sorted_scores[0] >= 2 and sorted_scores[1] >= 2:
        return "mixed"

    return top


# ---------------------------------------------------------------------------
# Archetype selection
# ---------------------------------------------------------------------------

def select_archetypes(description: dict[str, Any]) -> list[str]:
    """Auto-select domain archetypes from the project description."""
    text = _description_text(description).lower()
    selected: list[str] = []
    seen: set[str] = set()

    for keywords, archetype in _ARCHETYPE_TRIGGERS:
        if archetype in seen:
            continue
        # Word-boundary matching to honor the documented "boundary-aware" contract
        # (e.g. trigger "doc" must not match inside "docker", "pip" inside "pipeline").
        if keywords == ["*"] or any(_contains_keyword(text, kw) for kw in keywords):
            selected.append(archetype)
            seen.add(archetype)

    # module-doc-author + module-doc-validator: gated behind a tight package-exclusive
    # decisive set (not the weak keyword list that caused false positives). Added as a
    # guaranteed pair from this single code path so a half-pair cannot occur.
    if _MODULE_DOC_ARCHETYPES[0] not in seen and _should_select_module_doc(text):
        for slug in _MODULE_DOC_ARCHETYPES:
            selected.append(slug)
            seen.add(slug)

    # post-production-auditor: outcome-verification trigger for any domain,
    # guarded by contextual co-occurrence to avoid broad false positives.
    if "post-production-auditor" not in seen and _should_select_post_production_auditor(text):
        selected.append("post-production-auditor")
        seen.add("post-production-auditor")

    # ux-auditor: opt-in via user_facing_surfaces or guarded UI keyword co-occurrence.
    if "ux-auditor" not in seen and _should_select_ux_auditor(description, text):
        selected.append("ux-auditor")
        seen.add("ux-auditor")

    # Always include primary-producer and quality-auditor
    for required in ("primary-producer", "quality-auditor"):
        if required not in seen:
            selected.append(required)

    return selected


# Tool classification + tool/reference detection carved to analyze_tools.py (CH-07);
# re-imported below so call sites (and analyze._SPECIALIST_CATEGORIES) keep working.

# ---------------------------------------------------------------------------
# Authority hierarchy
# ---------------------------------------------------------------------------

def build_authority_hierarchy(description: dict[str, Any]) -> list[dict[str, Any]]:
    """Build an ordered authority hierarchy from description."""
    sources = description.get("authority_sources", [])

    # Normalize ranks
    hierarchy: list[dict[str, Any]] = []
    for i, src in enumerate(sources, start=1):
        # Accept both plain strings and dicts
        if isinstance(src, str):
            src = {"path": src, "name": src}
        hierarchy.append({
            "rank": src.get("rank", i),
            "name": src.get("name", f"Source {i}"),
            "path": src.get("path", ""),
            "scope": src.get("scope", "general"),
        })

    hierarchy.sort(key=lambda x: x["rank"])
    return hierarchy


# ---------------------------------------------------------------------------
# Normalization helpers
# ---------------------------------------------------------------------------

def _normalize_components(components: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Ensure each component has all required fields."""
    normalized = []
    for i, comp in enumerate(components, start=1):
        normalized.append({
            "slug": comp.get("slug", f"component-{i:02d}"),
            "name": comp.get("name", f"Component {i}"),
            "number": comp.get("number", i),
            "output_file": comp.get("output_file", ""),
            "description": comp.get("description", ""),
            "sections": comp.get("sections", []),
            "sources": comp.get("sources", []),
            "cross_refs": comp.get("cross_refs", []),
            "quality_criteria": comp.get("quality_criteria", []),
            "tools": comp.get("tools", []),
        })
    return normalized


def _enrich_component_sources(
    components: list[dict[str, Any]],
    authority_hierarchy: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Backfill component source lists from component outputs and authority paths."""
    enriched: list[dict[str, Any]] = []
    for component in components:
        updated = dict(component)
        if not updated.get("sources"):
            updated["sources"] = _infer_component_sources(updated, authority_hierarchy)
        enriched.append(updated)
    return enriched


def _infer_component_sources(
    component: dict[str, Any],
    authority_hierarchy: list[dict[str, Any]],
) -> list[str]:
    """Infer a reasonable source list for a component when the brief omits one."""
    sources: list[str] = []
    output_file = (component.get("output_file") or "").strip()
    if output_file:
        sources.append(output_file)

    component_keys = {
        _normalize_match_key(component.get("slug", "")),
        _normalize_match_key(component.get("name", "")),
        _normalize_match_key(output_file),
        _normalize_match_key(output_file.split("/", 1)[0] if output_file else ""),
    }
    component_keys.discard("")

    for source in authority_hierarchy:
        path = (source.get("path") or "").strip()
        if not path:
            continue
        path_root = path.split("/", 1)[0]
        path_keys = {
            _normalize_match_key(path),
            _normalize_match_key(path_root),
            _normalize_match_key(source.get("name", "")),
        }
        path_keys.discard("")
        if output_file and (path == output_file or path.startswith(output_file.rstrip("/") + "/")):
            sources.append(path)
            continue
        if path_root and output_file.startswith(path_root):
            sources.append(path)
            continue
        if component_keys and any(
            comp_key in path_key or path_key in comp_key
            for comp_key in component_keys
            for path_key in path_keys
        ):
            sources.append(path)

    return _dedupe_preserve_order(sources)


def _normalize_match_key(text: str) -> str:
    """Normalize text for loose path/name matching."""
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def _resolve_project_name(description: dict[str, Any]) -> str:
    name = description.get("project_name", "")
    if not name and description.get("existing_project_path"):
        name = Path(description["existing_project_path"]).name
    return name or "MyProject"


def adopt_orphan_agents(
    manifest: dict[str, Any],
    orphan_slugs: list[str],
    metadata: dict[str, dict[str, str]] | None = None,
    *,
    agent_dir: str = "",
    agent_ext: str = "",
) -> list[str]:
    """Register pre-existing ("orphan") agent files into the team roster.

    Adds each orphan slug to ``agent_slug_list`` (so the orchestrator declares
    them as handoff targets), records them under ``adopted_agents``, and renders
    ``{ADOPTED_AGENT_ROUTING_ROWS}`` so every framework's orchestrator body routes
    to them — not only Copilot's front matter, which the Claude adapter strips.
    Deliberately does NOT touch ``output_files`` — the adopted agents' own files
    are never generated or overwritten, preserving their bespoke content.

    Args:
        manifest: The team manifest, mutated in place.
        orphan_slugs: Slugs of agent files found on disk with no template.
        metadata: Per-slug ``adopted_agents.read_adopted_agent_metadata`` output;
            absent slugs render a "no description" row.
        agent_dir: Repository-relative agent directory, cited as each row's canonical file.
        agent_ext: The framework's agent file extension.

    Returns:
        The slugs newly adopted (those not already in the roster).
    """
    existing = set(manifest.get("agent_slug_list", []))
    newly = [s for s in orphan_slugs if s and s not in existing]
    if not newly:
        return []
    # Add to the handoff roster only. Deliberately NOT added to
    # domain_agent_slugs: bespoke adopted agents are not standard domain
    # archetypes and carry no auto-generated routing/trigger metadata, so
    # folding them into the domain-routing placeholder would mislabel them.
    # _get_team_slugs unions adopted_agents so the adapter keeps them in the
    # orchestrator's agents:/handoffs: lists regardless.
    manifest["agent_slug_list"] = _dedupe_keep_order(
        list(manifest.get("agent_slug_list", [])) + newly
    )
    manifest["adopted_agents"] = _dedupe_keep_order(
        list(manifest.get("adopted_agents", [])) + newly
    )
    placeholders = manifest.setdefault("auto_resolved_placeholders", {})
    # Placeholder key is UPPERCASE (resolve_placeholders matches {AGENT_SLUG_LIST}).
    placeholders["AGENT_SLUG_LIST"] = _format_agent_list(manifest["agent_slug_list"])
    placeholders["ADOPTED_AGENT_ROUTING_ROWS"] = format_adopted_routing_rows(
        manifest["adopted_agents"], metadata, agent_dir=agent_dir, agent_ext=agent_ext
    )
    return newly
