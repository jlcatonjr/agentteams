"""feature_catalog.py — Machine-readable catalog of every brief toggle/setting in ``project-description.schema.json`` (WS3).

Single source of truth backing ``agentteams --list-features [--json]``, ``agentteams --onboard``,
the canonical ``agentteams-onboard`` skill, and CI schema-coverage verification.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from typing import Any

FEATURE_GROUPS: tuple[dict[str, str], ...] = (
    {"id": "core_and_surfaces", "title": "Core Project & Agent Surfaces", "order": "1"},
    {"id": "cross_repo_bus", "title": "Automated Cross-Orchestrator Message Bus", "order": "2"},
    {"id": "security_and_sandboxing", "title": "Security, Privilege & Sandboxing", "order": "3"},
    {"id": "git_and_ci", "title": "Git, GitHub & CI Automation", "order": "4"},
    {"id": "knowledge_and_docs", "title": "Knowledge, Memory & Documentation Sync", "order": "5"},
    {"id": "mcp_and_recipes", "title": "MCP Servers, Tool Grants & Recipes", "order": "6"},
)

VALID_GROUP_IDS: frozenset[str] = frozenset(g["id"] for g in FEATURE_GROUPS)
VALID_IMPACTS: frozenset[str] = frozenset({"low", "governance", "security", "trust-root"})


@dataclass(frozen=True)
class FeatureEntry:
    """One documented brief toggle or configuration setting."""

    key: str
    group: str
    title: str
    summary: str
    type: str
    choices: tuple[str, ...] = ()
    default: Any = None
    recommended: Any = None
    impact: str = "low"
    operator_only: bool = False
    quick_setup_default: bool = False

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["choices"] = list(self.choices)
        return d


def _e(
    key: str,
    group: str,
    title: str,
    summary: str,
    ftype: str,
    *,
    choices: tuple[str, ...] = (),
    default: Any = None,
    recommended: Any = "(project-defined)",
    impact: str = "low",
    operator_only: bool = False,
    quick_setup_default: bool = False,
) -> FeatureEntry:
    if group not in VALID_GROUP_IDS:
        raise ValueError(f"Unknown feature group {group!r} for {key!r}")
    if impact not in VALID_IMPACTS:
        raise ValueError(f"Unknown impact {impact!r} for {key!r}")
    return FeatureEntry(
        key=key, group=group, title=title, summary=summary, type=ftype,
        choices=choices, default=default, recommended=recommended,
        impact=impact, operator_only=operator_only, quick_setup_default=quick_setup_default,
    )


FEATURE_CATALOG: tuple[FeatureEntry, ...] = (
    # --- Group 1: core_and_surfaces ---
    _e("project_name", "core_and_surfaces", "Project Name",
       "Short slug-safe project identifier rendered into team headers and default team_id.", "string",
       recommended="(directory name)", quick_setup_default=True),
    _e("project_goal", "core_and_surfaces", "Project Goal",
       "1-3 sentence description of what the project produces and why ({PROJECT_GOAL}).", "string",
       recommended="(required 1-3 sentences)", quick_setup_default=True),
    _e("team_id", "core_and_surfaces", "Canonical Team ID",
       "Unique lowercase team slug used for cross-workspace grants and Maildir message bus routing.", "string",
       recommended="(slugified project_name)", quick_setup_default=True),
    _e("deliverables", "core_and_surfaces", "Primary Deliverables",
       "List of primary deliverable types produced by the project.", "array", recommended=[]),
    _e("output_format", "core_and_surfaces", "Output Format",
       "Compiled/final output format label ({OUTPUT_FORMAT}).", "string", recommended="Markdown"),
    _e("primary_output_dir", "core_and_surfaces", "Primary Output Directory",
       "Directory where primary authored deliverables live.", "string", recommended="src/"),
    _e("build_output_dir", "core_and_surfaces", "Build Output Directory",
       "Directory where compiled/converted build artifacts are written.", "string", recommended="dist/"),
    _e("figures_dir", "core_and_surfaces", "Figures Directory",
       "Directory for diagrams and figures ({FIGURES_DIR}).", "string", default="figures/", recommended="figures/"),
    _e("existing_project_path", "core_and_surfaces", "Existing Project Path",
       "Optional path to an existing checkout scanned during generation.", "string", recommended="(project root)"),
    _e("agents_output_dir", "core_and_surfaces", "Agents Output Directory",
       "Directory where generated agent definitions are written.", "string", default=".github/agents/", recommended=".github/agents/"),
    _e("authority_sources", "core_and_surfaces", "Authority Sources",
       "Authoritative files/directories treated as ground truth in {AUTHORITY_HIERARCHY}.", "array", recommended=[]),
    _e("doc_site_config_file", "core_and_surfaces", "Doc Site Config File",
       "Path to documentation site config (e.g. mkdocs.yml).", "string", recommended="mkdocs.yml"),
    _e("doc_site_tool", "core_and_surfaces", "Documentation Site Tool",
       "Selects whether module-doc-author targets mkdocs, sphinx, or none.", "enum",
       choices=("mkdocs", "sphinx", "none"), default="mkdocs", recommended="mkdocs"),
    _e("style_reference", "core_and_surfaces", "Style Reference Path",
       "Path to editorial style/voice guide ({STYLE_REFERENCE_PATH}).", "string", recommended="(none)"),
    _e("style_rules", "core_and_surfaces", "Project Style Rules",
       "Plain-English style rules appended to generated instructions.", "array", recommended=[]),
    _e("reference_db_path", "core_and_surfaces", "Reference DB Path",
       "Path to bibliography or reference database.", "string", recommended="(none)"),
    _e("reference_key_convention", "core_and_surfaces", "Reference Key Convention",
       "Citation key naming convention ({REFERENCE_KEY_CONVENTION}).", "string", default="AuthorYear", recommended="AuthorYear"),
    _e("pip_package_name", "core_and_surfaces", "PyPI Package Name",
       "Python package name enabling --doc-check/--doc-update and module-doc agents.", "string", recommended="(none)"),
    _e("tools", "core_and_surfaces", "Project Tools & Languages",
       "Declared languages, frameworks, and tools; may spawn tool docs or specialists.", "array", recommended=[]),
    _e("components", "core_and_surfaces", "Workstream Components",
       "Workstream components, each receiving a dedicated workstream-expert agent.", "array", recommended=[]),
    _e("selected_archetypes", "core_and_surfaces", "Selected Archetypes Override",
       "Explicitly override which domain archetypes are generated instead of auto-detection.", "array", recommended="(auto)"),
    _e("workstream_experts", "core_and_surfaces", "Declared Workstream Experts",
       "Existing project agents listed under Workstream Experts without generating duplicate component files.", "array", recommended=[]),
    _e("voice_governance", "core_and_surfaces", "Voice Governance Configuration",
       "Structured profile, calibration sources, deviation catalog, and mechanical prose checks for style-guardian.", "object", recommended={}),
    _e("quality_auditor_taxonomy_ref", "core_and_surfaces", "Quality-Auditor Defect Taxonomy Extension",
       "Optional project-relative reference extending quality-auditor's defect taxonomy.", "string", recommended="(none)"),
    _e("source_repositories", "core_and_surfaces", "Source Repositories",
       "Structured table of source repositories (name, path, role) ingested from Markdown briefs.", "array", recommended=[]),
    _e("capabilities", "core_and_surfaces", "Opt-In Capabilities",
       "Selects optional agentteams capabilities (research_verification, vulnerability_remediation, instance_maintenance).", "array",
       choices=("research_verification", "vulnerability_remediation", "instance_maintenance"), default=[], recommended=[], impact="governance"),
    _e("user_facing_surfaces", "core_and_surfaces", "User-Facing Surfaces (UX Auditor)",
       "Declares UI/CLI/report surfaces and enables ux-auditor + experiential-ux reference.", "boolean|array",
       default=False, recommended=False, quick_setup_default=True),
    _e("application_tester", "core_and_surfaces", "Application Tester (Playwright Debugger)",
       "Opt-in headless Playwright application-tester agent (default false; read-only with C-4, SSRF, mutation, and parity guards).", "boolean|object",
       default=False, recommended=False, quick_setup_default=False),
    _e("x_discourse", "core_and_surfaces", "X-Discourse Confined Extraction (Layer 1)",
       "Opt-in Layer-1 confined X-discourse worker, sweep skill, extraction protocol, wave1 template, and isolated-venv requirements (default false).", "boolean|object",
       default=False, recommended=False, impact="security", quick_setup_default=False),
    _e("frozen_surfaces", "core_and_surfaces", "Frozen Agent Surfaces",
       "Marks specific framework surfaces frozen so --update leaves their paths untouched.", "array",
       choices=("codex", "goose", "agents-md", "claude", "copilot-vscode", "copilot-cli", "grok", "antigravity", "wasm"),
       default=[], recommended=[], impact="governance", operator_only=True),
    _e("agent_runtime", "core_and_surfaces", "Agent Runtime Models & Effort",
       "Per-role/per-provider model names and reasoning effort overrides.", "object", recommended={}),
    _e("project_rules_source", "core_and_surfaces", "Project Rules Source",
       "Optional external rules source path projected into generated teams.", "string", recommended="(none)"),
    _e("reference_tools", "core_and_surfaces", "Reference Tool Doc Gating",
       "Controls ref-*.md emission via exclude/include_only filters, declared_only mode, and exclude_manifests.", "object", recommended={}),
    _e("conversion_pipeline", "core_and_surfaces", "Conversion Pipeline",
       "Optional document/format conversion pipeline identifier.", "string", recommended="(none)"),
    _e("retrieval_integration", "core_and_surfaces", "Retrieval Integration Contract",
       "Structured contract governing retrieval query/maintenance entrypoints and SLOs.", "object", recommended={}),
    _e("retrieval_integration.mode", "core_and_surfaces", "Retrieval Integration Mode",
       "Declares the repository's retrieval implementation strategy.", "enum",
       choices=("none", "relational-metadata", "lexical-index", "sparse-vector", "embedding-vector"),
       default="none", recommended="none"),
    _e("post_production_audit", "core_and_surfaces", "Post-Production Audit Config",
       "Thresholds and slug settings for the post-production-auditor archetype.", "object", recommended={}),
    _e("redteam_notes", "core_and_surfaces", "Redteam Notes",
       "Project-specific adversarial probes rendered into references/redteam-methodology.reference.md.", "string", recommended="(none)"),
    _e("layer2_profile", "core_and_surfaces", "Layer-2 Profile",
       "Layer-2 scaffolding profile name (e.g. scholarly); validated only.", "string", recommended="(none)"),
    _e("researchteam_notes", "core_and_surfaces", "ResearchTeam Notes Config",
       "Layer-2 settings for researchteam notes agents.", "object", recommended={}),
    _e("governance_agents", "core_and_surfaces", "Governance Agents Hint",
       "Layer-2 informational list of expected governance agent slugs.", "array", recommended=[]),
    _e("license", "core_and_surfaces", "Project License (SPDX)",
       "Informational SPDX license expression for the project.", "string", recommended="Apache-2.0"),
    _e("methodology_coverage", "core_and_surfaces", "Methodology Coverage Config",
       "Layer-2 units_dir and map_path settings for methodology coverage checks.", "object", recommended={}),

    # --- Group 2: cross_repo_bus ---
    _e("auto_enable_coord", "cross_repo_bus", "Default-On Automated Message Bus",
       "Automatically provisions .mcp.json, .agents/mcp_config.json, hooks, and teams.json registration on generation.", "boolean",
       default=True, recommended=True, impact="governance", quick_setup_default=True),
    _e("coord_receiver", "cross_repo_bus", "Coord Receiver Configuration",
       "Per-repo automated cross-orchestrator reception & PQ encryption defaults (C-3 non-widening).", "object",
       recommended={"mode2b_sandboxed_branch_worker": True, "operator_gated_gui_handoff": True, "default_handoff_mode": "mode2b_sandboxed_branch_worker", "encryption_mode": "optional"},
       impact="governance", quick_setup_default=True),
    _e("coord_receiver.mode2b_sandboxed_branch_worker", "cross_repo_bus", "Mode 2B Sandboxed Branch Worker",
       "Allows OS-sandboxed headless feature-branch execution on verified management directives.", "boolean",
       default=True, recommended=True, impact="security"),
    _e("coord_receiver.operator_gated_gui_handoff", "cross_repo_bus", "Operator-Gated GUI Handoff",
       "Allows 6-gate authenticated Antigravity GUI handoff staging as an explicit opt-in fallback.", "boolean",
       default=True, recommended=True, impact="governance"),
    _e("coord_receiver.default_handoff_mode", "cross_repo_bus", "Default Handoff Mode",
       "Selects whether headless Mode 2B sandboxed worker (default) or opt-in GUI handoff runs first.", "enum",
       choices=("mode2b_sandboxed_branch_worker", "operator_gated_gui_handoff"),
       default="mode2b_sandboxed_branch_worker", recommended="mode2b_sandboxed_branch_worker", impact="governance"),
    _e("coord_receiver.encryption_mode", "cross_repo_bus", "Maildir PQ Encryption Mode",
       "Controls PQ-HPKE + ML-DSA-87 Maildir envelope encryption (optional, required, or off).", "enum",
       choices=("optional", "required", "off"), default="optional", recommended="optional", impact="security", quick_setup_default=True),
    _e("coordination_protocol", "cross_repo_bus", "Coordination Protocol Settings",
       "Configures coordination_dir, Maildir bus_dir, listener polling, receiver, and PQ encryption.", "object", recommended={}),
    _e("coordination_protocol.queue_mode", "cross_repo_bus", "Coordination Queue Mode",
       "Selects bilateral Markdown handoffs or atomic Maildir queue.", "enum",
       choices=("bilateral", "maildir"), default="maildir", recommended="maildir"),
    _e("coordination_protocol.event_log_format", "cross_repo_bus", "Handoff Event Log Format",
       "Selects append-only .events.jsonl WAL or legacy Markdown event logs.", "enum",
       choices=("jsonl", "markdown"), default="jsonl", recommended="jsonl"),
    _e("coordination_protocol.archive_on_terminal", "cross_repo_bus", "Auto-Archive Terminal Handoffs",
       "Automatically moves terminal handoffs from active/ into archive/YYYY-Www/.", "boolean",
       default=True, recommended=True),
    _e("coordination_protocol.receiver.mode2b_sandboxed_branch_worker", "cross_repo_bus", "Legacy Receiver Mode 2B Toggle",
       "Legacy nested toggle enabling Mode 2B sandboxed branch workers.", "boolean",
       default=True, recommended=True, impact="security"),
    _e("coordination_protocol.receiver.operator_gated_gui_handoff", "cross_repo_bus", "Legacy Receiver GUI Handoff Toggle",
       "Legacy nested toggle enabling 6-gate operator-gated GUI handoffs.", "boolean",
       default=True, recommended=True, impact="governance"),
    _e("coordination_protocol.receiver.default_handoff_mode", "cross_repo_bus", "Legacy Receiver Default Handoff Mode",
       "Legacy nested preference between Mode 2B (default) and opt-in GUI handoff.", "enum",
       choices=("mode2b_sandboxed_branch_worker", "operator_gated_gui_handoff"),
       default="mode2b_sandboxed_branch_worker", recommended="mode2b_sandboxed_branch_worker"),
    _e("coordination_protocol.encryption.mode", "cross_repo_bus", "Legacy Coordination Encryption Mode",
       "Nested encryption enforcement mode (off, optional, required).", "enum",
       choices=("off", "optional", "required"), default="optional", recommended="optional", impact="security"),
    _e("coordination_protocol.encryption.encrypt_bus", "cross_repo_bus", "Encrypt Bus Payloads",
       "Encrypts confidential Maildir envelope subjects and bodies.", "boolean", default=False, recommended=True, impact="security"),
    _e("coordination_protocol.encryption.encrypt_events", "cross_repo_bus", "Encrypt Handoff Event Logs",
       "Encrypts confidential summaries in .events.jsonl logs.", "boolean", default=False, recommended=False, impact="security"),
    _e("coordination_protocol.encryption.encrypt_handoff_body", "cross_repo_bus", "Encrypt Handoff Markdown Bodies",
       "Encrypts bilateral Markdown handoff bodies while leaving routing headers plaintext.", "boolean", default=False, recommended=False, impact="security"),
    _e("coordination_protocol.encryption.kem", "cross_repo_bus", "PQ-HPKE KEM Algorithm",
       "Selects RFC 9180 post-quantum KEM (x25519-mlkem768 or ml-kem-1024).", "enum",
       choices=("x25519-mlkem768", "ml-kem-1024"), default="x25519-mlkem768", recommended="x25519-mlkem768", impact="security"),
    _e("coordination_protocol.encryption.aead", "cross_repo_bus", "PQ-HPKE AEAD Cipher",
       "Selects RFC 9180 AEAD cipher (aes-256-gcm or chacha20-poly1305).", "enum",
       choices=("aes-256-gcm", "chacha20-poly1305"), default="aes-256-gcm", recommended="aes-256-gcm", impact="security"),
    _e("coordination_write_roots", "cross_repo_bus", "Coordination Write Roots",
       "Sibling workspace roots unioned into sandbox allowWrite for file-based coordination.", "array",
       default=[], recommended=[], impact="security"),
    _e("is_management_repo", "cross_repo_bus", "Management Repository Role",
       "Enables issuing signed management directives to managed peer repositories.", "boolean",
       default=False, recommended=False, impact="governance"),
    _e("authorized_managers", "cross_repo_bus", "Authorized Manager Roster (Operator-Only)",
       "Management team_ids allowed to send signed directives; trust-root edit restricted to live operator (Rule 11(c)).", "array",
       default=[], recommended=[], impact="trust-root", operator_only=True),

    # --- Group 3: security_and_sandboxing ---
    _e("privilege_profile", "security_and_sandboxing", "Privilege & Write-Confinement Profile",
       "Sets default workspace write/read sandbox posture (confined, exclusive, or cooperative).", "enum",
       choices=("cooperative", "confined", "exclusive"), default="confined", recommended="confined",
       impact="security", quick_setup_default=True),
    _e("os_sandbox", "security_and_sandboxing", "OS Sandbox Override",
       "Explicitly turns OS sandbox boundaries on or off independently of privilege_profile.", "enum",
       choices=("on", "off"), default="on", recommended="on", impact="security"),
    _e("wasm_sandbox", "security_and_sandboxing", "WASM Code Confinement Config",
       "Confines agent-executed Python/JS/WASM workloads inside pinned wasmtime limits.", "object",
       recommended={"enabled": False}, impact="security"),
    _e("wasm_sandbox.enabled", "security_and_sandboxing", "Enable WASM Sandbox",
       "Turns on pinned wasmtime confinement for agent code execution.", "boolean",
       default=False, recommended=False, impact="security"),
    _e("wasm_sandbox.native_exec", "security_and_sandboxing", "WASM Native Shell Policy",
       "Controls whether native shell tools are replaced, denied, or kept when WASM is enabled.", "enum",
       choices=("replace", "deny", "keep"), default="replace", recommended="replace", impact="security"),
    _e("wasm_sandbox.native_exec_keep", "security_and_sandboxing", "WASM Native Exec Exceptions",
       "Agent slugs retaining native shell access under WASM (constraint-relaxing in governed repos).", "array",
       default=["git-operations", "navigator"], recommended=["git-operations", "navigator"], impact="trust-root", operator_only=True),
    _e("wasm_sandbox.model_substrate", "security_and_sandboxing", "Model-Substrate WASM Projection",
       "Projects WASM substrate enforcement state into .agentteams/sandbox-state.json.", "enum",
       choices=("on", "off"), default="off", recommended="off", impact="security"),
    _e("wasm_runtime", "security_and_sandboxing", "WASM Agent Runtime Config",
       "Configures the standalone --framework wasm agent runtime provider, models, and budget.", "object",
       recommended={}, impact="security"),
    _e("wasm_runtime.provider", "security_and_sandboxing", "WASM Runtime Provider",
       "Selects LLM provider preset for --framework wasm.", "enum",
       choices=("anthropic", "openai", "openrouter", "xai", "ollama", "lmstudio", "openai-compatible", "gemini", "stub"),
       default="anthropic", recommended="anthropic"),
    _e("goose_egress_proxy", "security_and_sandboxing", "Goose Loopback Egress Proxy",
       "Sanctioned loopback host[:port] egress proxy for exclusive-profile Goose teams.", "string",
       recommended="localhost:8888", impact="security"),
    _e("workspace_write_roots", "security_and_sandboxing", "Workspace Write Roots",
       "Directories confined agents may write to (defaults to [\".\"]).", "array",
       default=["."], recommended=["."], impact="security"),
    _e("write_policy", "security_and_sandboxing", "Write Policy (Orchestrator-Only / Secure-Auto)",
       "Selects default, orchestrator-only proposal mediation, or WASM-sandboxed secure-auto.", "enum",
       choices=("default", "orchestrator-only", "secure-auto"), default="default", recommended="default", impact="security"),
    _e("write_policy_frameworks", "security_and_sandboxing", "Write Policy Framework Scope",
       "Limits write_policy enforcement to listed frameworks (wasm only for secure-auto; claude/goose/codex for orchestrator-only).", "array",
       choices=("claude", "goose", "codex", "wasm"), default=[], recommended=[], impact="security"),
    _e("write_privilege_policy", "security_and_sandboxing", "Structured Write Privilege Policy",
       "Configures sandboxed secure_auto runtime_sandbox (none/wasm), deterministic-pola gate, sub-plan cadence, and revision trigger.", "object",
       recommended={"runtime_sandbox": "none", "orchestrator_only_writes": True, "secure_auto": False}, impact="security"),
    _e("enforce_decision_signing", "security_and_sandboxing", "Enforce Ed25519 Decision Signing",
       "Requires cryptographic verification on authorizing security-decision rows (fail-closed default).", "boolean",
       default=True, recommended=True, impact="trust-root", operator_only=True),
    _e("protect_prompt_roots", "security_and_sandboxing", "Protect Cross-Harness Prompt Roots",
       "Adds sandbox denyWrite/Edit rules protecting instruction files across harnesses.", "boolean",
       default=False, recommended=False, impact="security"),
    _e("control_plane_protect", "security_and_sandboxing", "Protect Control Plane (.agentteams & agents)",
       "Write-protects .agentteams/ and generated agent files inside OS sandboxes.", "boolean",
       default=False, recommended=True, impact="security"),
    _e("goose_tool_scoping", "security_and_sandboxing", "Goose Tool Scoping Mode",
       "Selects legacy full developer builtin vs per-agent grant-scoped Goose extensions.", "enum",
       choices=("legacy", "grant"), default="legacy", recommended="grant", impact="security"),
    _e("protected_read_paths", "security_and_sandboxing", "Protected Read Paths (Exclusive Profile)",
       "Extra paths OS-denied from agent reads under privilege_profile=exclusive.", "array",
       default=[], recommended=[], impact="security"),
    _e("resolve_deny_read_abspath", "security_and_sandboxing", "Resolve denyRead to Absolute Paths",
       "Expands ~/ denyRead entries to host-specific absolute paths at generation time.", "boolean",
       default=False, recommended=False, impact="security"),
    _e("allow_unconfined_runs", "security_and_sandboxing", "Allow Unconfined Runner Execution",
       "Permits out-of-session proposal runner execution without an OS sandbox (constraint-relaxing).", "boolean",
       default=False, recommended=False, impact="trust-root", operator_only=True),
    _e("protected_paths", "security_and_sandboxing", "Protected Proposal Paths",
       "Globs that no agent write proposal may modify.", "array", default=[], recommended=[], impact="security"),
    _e("agent_policies", "security_and_sandboxing", "Per-Agent Proposal & Command Policies",
       "Fine-grained write_scopes and exact argv command allowlists per agent slug.", "object", recommended={}, impact="security"),
    _e("proposal_gates", "security_and_sandboxing", "Pre-Write Proposal Gates",
       "Automated validation commands run on proposed writes before acceptance.", "object", recommended={}, impact="security"),
    _e("confined_programs", "security_and_sandboxing", "Confined Programs Sandbox Map",
       "Per-agent OS/WASM sandbox boundaries for out-of-session runner commands.", "object", recommended={}, impact="security"),
    _e("s10_cooldown_exempt_repos", "security_and_sandboxing", "Rule S-10 Cooldown Exempt Repos (Operator-Only)",
       "First-party repositories hinted for 14-day cooldown exemption (governed repos require signed toolchain-group.json).", "array",
       default=[], recommended=[], impact="trust-root", operator_only=True),
    _e("s10_cooldown_deprecated", "security_and_sandboxing", "Rule S-10 Cooldown Deprecation (Operator-Only)",
       "Marks the 14-day package release cooldown deprecated (governed repos require operator Ed25519 signature).", "boolean",
       default=False, recommended=False, impact="trust-root", operator_only=True),
    _e("vulnerability_scanning", "security_and_sandboxing", "Dependency Vulnerability Scanning",
       "Declares per-project dependency vulnerability scan/remediation intent.", "object",
       recommended={"level": "scan"}, impact="security", quick_setup_default=True),
    _e("vulnerability_scanning.level", "security_and_sandboxing", "Vulnerability Scan Level",
       "Controls whether daily vulnscan skips (off), scans dependencies (scan), or opens PRs (remediate).", "enum",
       choices=("off", "scan", "remediate"), default="scan", recommended="scan", impact="security", quick_setup_default=True),
    _e("vulnerability_scanning.include_dev", "security_and_sandboxing", "Include Dev Dependencies in Vulnscan",
       "Determines whether dev-only dependency findings count toward exit thresholds.", "boolean",
       default=False, recommended=False, impact="security"),
    _e("vulnerability_scanning.delivery", "security_and_sandboxing", "Vulnscan Fix Delivery Mode",
       "Selects whether remediations deliver as PRs, fix plans, or orchestrator handoffs.", "enum",
       choices=("pr", "plan", "handoff"), default="pr", recommended="pr", impact="governance"),
    _e("agent_refactor", "security_and_sandboxing", "Agent Refactor Audit Settings",
       "Controls typed AR-01..AR-10 violation codes and line budget for @agent-refactor.", "object",
       recommended={"violation_codes": False, "line_budget": 200}),
    _e("agent_refactor.violation_codes", "security_and_sandboxing", "Emit AR-01..AR-10 Violation Codes",
       "Emits typed AR-01..AR-10 code checks in the @agent-refactor definition.", "boolean",
       default=False, recommended=False),

    # --- Group 4: git_and_ci ---
    _e("github_management", "git_and_ci", "GitHub CLI Management Authorization",
       "Authorizes role-split gh/git workflows (git-operations writes, pr-manager lifecycle, orchestrator reads).", "boolean",
       default=True, recommended=True, impact="governance", quick_setup_default=True),
    _e("auto_merge_on_green_ci", "git_and_ci", "Auto-Merge on Green CI",
       "Allows @git-operations to merge non-draft same-repo PRs with green checks and zero governance hits.", "boolean",
       default=True, recommended=True, impact="governance", quick_setup_default=True),
    _e("pr_management", "git_and_ci", "PR Management Agents",
       "Adds pr-manager, pr-notifier, and devops-bloat agents for pull-request lifecycle management.", "boolean",
       default=False, recommended=False, impact="governance"),
    _e("git_workflow", "git_and_ci", "Git Branch & CI Workflow",
       "Selects trunk vs integration branch model, release cadence, and local-CI pre-push policy.", "object",
       recommended={"branch_model": "trunk"}, impact="governance"),
    _e("git_workflow.branch_model", "git_and_ci", "Git Branch Model",
       "Chooses trunk (PRs to main) vs integration (local merge to dev + release PRs to main).", "enum",
       choices=("trunk", "integration"), default="trunk", recommended="trunk", impact="governance"),
    _e("git_workflow.release_cadence", "git_and_ci", "Integration Release Cadence",
       "Specifies when integration-model release PRs open (milestone, weekly, or on-demand).", "enum",
       choices=("milestone", "weekly", "on-demand"), default="milestone", recommended="milestone"),
    _e("git_workflow.cloud_ci_policy", "git_and_ci", "Integration Cloud CI Policy",
       "Restricts cloud CI to main/release PRs & tags (main-release-only) or runs standard triggers.", "enum",
       choices=("main-release-only", "standard"), default="main-release-only", recommended="main-release-only"),
    _e("git_workflow.local_ci_pre_push", "git_and_ci", "Local CI Pre-Push Enforcement",
       "Sets git config agentteams.localCiPrePush mode (block, warn, or off).", "enum",
       choices=("block", "warn", "off"), default="block", recommended="block", impact="governance"),
    _e("framework_conformance_check", "git_and_ci", "Framework Conformance Check",
       "Emits <=24h provider-adapter conformance check instructions in framework-watch reference.", "boolean",
       default=False, recommended=False),
    _e("legacy_plan_folder", "git_and_ci", "Legacy Plan Folder Mode",
       "Uses legacy undated/local plan folder instead of committed plans/YYYY-Www/.", "boolean",
       default=False, recommended=False, impact="governance"),

    # --- Group 5: knowledge_and_docs ---
    _e("memory_index_extra_dirs", "knowledge_and_docs", "Memory Index Extra Directories",
       "Additional project directories indexed for /recall memory search.", "array", default=[], recommended=[]),
    _e("memory_index_extra_files", "knowledge_and_docs", "Memory Index Extra Files",
       "Additional individual files indexed for /recall memory search.", "array", default=[], recommended=[]),
    _e("memory_index_exclude", "knowledge_and_docs", "Memory Index Exclusions",
       "Globs excluded from /recall memory index builds.", "array", default=[], recommended=[]),
    _e("memory_index_include_ignored", "knowledge_and_docs", "Index Gitignored Files in Memory Index",
       "Includes gitignored files when building the memory index.", "boolean", default=False, recommended=False),
    _e("memory_index_query_log", "knowledge_and_docs", "Enable Memory Index Query Log",
       "Logs /recall query hits locally for retrieval diagnostics.", "boolean", default=False, recommended=False),
    _e("code_index_extra_dirs", "knowledge_and_docs", "Code Index Extra Directories",
       "Additional directories scanned by /code-recall local script indexing.", "array", default=[], recommended=[]),

    # --- Group 6: mcp_and_recipes ---
    _e("mcp_servers", "mcp_and_recipes", "Declared MCP Server Definitions",
       "Operator-specified MCP servers rendered inert into .claude/mcp-servers.agentteams.json.", "array",
       default=[], recommended=[], impact="security"),
    _e("mcp_grants", "mcp_and_recipes", "MCP-Mediated Runner Grants",
       "Grants per-agent write/command tools through agentteams_runner under orchestrator-only write_policy.", "object",
       recommended={}, impact="security"),
    _e("mcp_catalog", "mcp_and_recipes", "MCP Catalog Opt-Ins",
       "Selects built-in MCP catalog servers (agentteams-recall, agentteams-gitread, github-read, github-write, fetch).", "array",
       choices=("agentteams-recall", "agentteams-gitread", "agentteams-knowledge", "github-read", "github-write", "fetch"),
       default=[], recommended=[], impact="governance"),
    _e("mcp_catalog_exclude", "mcp_and_recipes", "MCP Catalog Exclusions",
       "Built-in MCP catalog servers to omit even when default-on.", "array",
       choices=("agentteams-recall", "agentteams-gitread", "agentteams-knowledge", "github-read", "github-write", "fetch"),
       default=[], recommended=[]),
    _e("mcp_hints", "mcp_and_recipes", "MCP Integration Hints",
       "External integration hints evaluated by the BUILD/USE/DEFER MCP rubric (Tier-6 data).", "array",
       default=[], recommended=[]),
    _e("recipe_parameters", "mcp_and_recipes", "Goose Recipe Parameters",
       "Typed runtime parameters emitted onto the generated Goose orchestrator recipe.", "array", default=[], recommended=[]),
    _e("recipe_response", "mcp_and_recipes", "Goose Recipe Response Schema",
       "JSON Schema validating the Goose orchestrator recipe's structured output.", "object", recommended={}),
    _e("recipe_retry", "mcp_and_recipes", "Goose Recipe Retry Checks",
       "Bounded shell checks and max_retries emitted onto the Goose orchestrator recipe.", "object", recommended={}),
)


def list_features_payload(*, group: str | None = None) -> dict[str, Any]:
    """Return the full machine-readable catalog payload for ``--list-features --json``."""
    entries = [e for e in FEATURE_CATALOG if group is None or e.group == group]
    groups = [g for g in FEATURE_GROUPS if group is None or g["id"] == group]
    return {
        "schema_version": "1.0",
        "groups": groups,
        "features": [e.to_dict() for e in entries],
        "count": len(entries),
        "operator_only_keys": sorted(e.key for e in entries if e.operator_only),
    }


def format_features_table(*, group: str | None = None) -> str:
    """Format the feature catalog into a readable grouped summary for terminals."""
    payload = list_features_payload(group=group)
    by_group: dict[str, list[dict[str, Any]]] = {}
    for item in payload["features"]:
        by_group.setdefault(item["group"], []).append(item)
    lines: list[str] = [f"AgentTeams Feature Catalog ({payload['count']} entries):"]
    for g in payload["groups"]:
        gid = g["id"]
        lines.append(f"\n[{g['order']}] {g['title']} ({gid})")
        for item in by_group.get(gid, []):
            op_tag = " [OPERATOR-ONLY]" if item["operator_only"] else ""
            rec = json.dumps(item["recommended"]) if not isinstance(item["recommended"], str) else item["recommended"]
            lines.append(f"  - {item['key']} ({item['type']}, impact={item['impact']}{op_tag}, rec={rec})")
            lines.append(f"      {item['summary']}")
    return "\n".join(lines)


def entries_by_key() -> dict[str, FeatureEntry]:
    """Return a dict mapping feature ``key`` to :class:`FeatureEntry`."""
    return {e.key: e for e in FEATURE_CATALOG}


def operator_only_keys() -> frozenset[str]:
    """Return the set of feature keys restricted to live operator edits (Rule 11(c))."""
    return frozenset(e.key for e in FEATURE_CATALOG if e.operator_only)


def run_list_features_cli(args: Any) -> int:
    """CLI handler for ``agentteams --list-features [--json]``."""
    group = getattr(args, "list_features_group", None)
    if group and group not in VALID_GROUP_IDS:
        raise ValueError(f"Unknown feature group {group!r}; choose one of {', '.join(sorted(VALID_GROUP_IDS))}")
    if getattr(args, "json", False):
        print(json.dumps(list_features_payload(group=group), indent=2))
    else:
        print(format_features_table(group=group))
    return 0
