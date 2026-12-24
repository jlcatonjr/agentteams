# Placeholder Conventions

All templates in this directory use two placeholder syntaxes:

## Auto-Resolved Placeholders

```
{PLACEHOLDER_NAME}
```

These are filled automatically by the rendering engine from the project description and analysis manifest. Examples:

- `{PROJECT_NAME}` — The project name
- `{PROJECT_GOAL}` — One-sentence project goal
- `{PRIMARY_OUTPUT_DIR}` — Path to the primary output directory. It is a directory (or literal glob text) inside the project; the repository itself is `{PROJECT_NAME}`.
- `{AGENT_SLUG_LIST}` — Multi-line YAML list of all agent slugs
- `{S10_TOOLCHAIN_GROUP}` — Rule S-10's first-party toolchain group as inline code, comma-separated: the repositories `cli/s10_exempt_gate` authorized (the operator-signed `.agentteams/toolchain-group.json`, the constitution's "First-party toolchain group", plus any legacy signed per-repository row; the brief's `s10_cooldown_exempt_repos` only in an ungoverned workspace); when none are authorized, a phrase saying the cooldown applies to every release. Only plain repository identifiers are rendered (`manifest_format.format_s10_exempt_repos`)
- `{S10_COOLDOWN_MOOT}` — `""` by default. When `cli/s10_deprecation_gate` authorized `s10_cooldown_deprecated` (agentteams#592), a fixed note from `manifest_format.s10_cooldown_placeholders` that the cooldown clause it ends is moot while the deprecation holds. It ends each remaining cooldown clause: S-9's install line, the latest-stable rule, the remediation and toolchain-group carve-outs, the review-table rows, the supply-chain bullet, Rule S-VM, the instructions file's toolchain-group section and the orchestrator's vulnscan PR step. The cooldown bullet itself stays literal in `security.template.md`; `manifest_format.apply_s10_cooldown_deprecation` swaps it for fixed deprecated wording at render time, on the same authorization.
- `{PLAN_DIR}`, `{PLAN_COMMIT_CLAUSE}`, `{PLAN_EARLIER_READ}` — The plan rule's folder and wording, from `plan_paths.placeholders`: `plans`, a clause to commit both files, and a clause to read earlier plans from `tmp/by-week/`; with the brief's `legacy_plan_folder: true`, `tmp/by-week`, `""` and the earlier wording, and `render` also leaves the `session_work_rule` section out of the instruction file (the only template that carries it). The orchestrator uses `{PLAN_DIR}` in its plan rule and the other two in that rule's procedure detail in `orchestrator-workflows.reference.template.md`.
- `{ADOPTED_AGENT_ROUTING_ROWS}` — Orchestrator routing-table rows for `--adopt-orphans` agents, one `\n`-prefixed row each, sorted by slug; `""` when nothing is adopted. Sits at the end of the last fixed row (not on its own line) so a team without adopted agents renders byte-identically
- `{WASM_ROUTING_ROWS}` — Orchestrator routing-table rows for the WASM sandbox (run code through the requesting agent's `run_wasm`; grant changes to `@security`), `\n`-prefixed; `""` unless WASM is on. Sits right after `{ADOPTED_AGENT_ROUTING_ROWS}` at the end of the last fixed row. Set by `agentteams/wasm_policy.populate_placeholders` once the switch is resolved (default `""` in `analyze`)
- `{UX_AUDITOR_ROUTING_ROWS}`, `{UX_BRIEF_MANIFEST_ROW}`, `{UX_BRIEF_SECTION}`, `{UX_AUDIT_WF1_NOTE}`, `{UX_AUDIT_GATE_SECTION}`, `{UX_AUDITOR_TERSE_ROLE}` — Conditional `ux-auditor` hooks for `orchestrator.template.md` (routing row), `workstream-expert.template.md` (`ux_brief` manifest row and fence), `orchestrator-workflows.reference.template.md` (Workflow 1 UX audit note and UX audit gate), and `copilot-instructions.template.md` (terse-mode role list). All six render to `""` when `ux-auditor` is not selected, keeping non-UX teams byte-identical. Set by `agentteams/_ux_auditor.placeholders` (re-exported as `agentteams/analyze._ux_auditor_placeholders`)
- `{APPLICATION_TESTER_ROUTING_ROWS}`, `{APPLICATION_TESTER_TERSE_ROLE}`, `{APP_TESTER_BASE_URL}`, `{APP_TESTER_MANIFEST_PATH}`, `{APP_TESTER_AUTH_PROBE_URL}`, `{APP_TESTER_IDP_ORIGINS}`, `{APP_TESTER_API_ORIGINS}`, `{APP_TESTER_IGNORE_PATHS}`, `{APP_TESTER_MIN_DATA_CALLS}`, `{APP_TESTER_SILENT_204_PREFIXES}`, `{APP_TESTER_GET_DENYLIST}`, `{APP_TESTER_MAX_STEPS}`, `{APP_TESTER_MAX_DEPTH}`, `{APP_TESTER_MAX_DURATION_S}`, `{APP_TESTER_RETENTION_DAYS}`, `{APP_TESTER_MATRIX_SUMMARY}`, `{APP_TESTER_IDENTITIES_COUNT}`, `{APP_TESTER_MONITOR_SECTION}` — Conditional opt-in `application-tester` hooks and G1-G12 configuration slots (`brief.json` `application_tester`, default `false`). Routing/terse hooks and `{APP_TESTER_MONITOR_SECTION}` render to `""` when disabled, keeping non-opt-in teams byte-identical. Set by `agentteams/_application_tester.placeholders`
- `{WASM_SECURITY_TRIGGER_ROWS}` — `@security` *Mandatory Review Triggers* rows for the WASM sandbox (grant widening, `native_exec`/`native_exec_keep`, WASM off, `sandbox: wasm` to `os`, the server bundle, laundering), `\n`-prefixed; `""` unless WASM is on. Sits at the end of the table's last fixed row, so a WASM-off team renders byte-identically. Set as `{WASM_ROUTING_ROWS}` is
- `{BRANCH_MODEL_MERGE_ROWS}`, `{BRANCH_MODEL_GITOPS_REFS}`, `{BRANCH_MODEL_GITOPS_CONTRACT}`, `{BRANCH_MODEL_PR_REFS}`, `{BRANCH_MODEL_DISPOSITION_ROWS}`, `{BRANCH_MODEL_LIFECYCLE_ROWS}` — Integration-branch-model rows and list items (brief `git_workflow.branch_model: "integration"`) for the merge-strategy matrix, `@git-operations`' ground-truth list and output contract, `@pr-manager`'s ground-truth list and disposition table, and the branch-lifecycle state table. Each is `\n`-prefixed, sits at the end of an existing line, and is `""` for a trunk team (byte-identical render). Set by `agentteams/branch_model.populate_placeholders` (default `""` in `analyze`)
- `{GITHUB_MGMT_PR_CLEARANCE}`, `{GITHUB_MGMT_SECURITY_ROWS}`, `{GITHUB_MGMT_RELEASE_STEP}` — the approval rules of the GitHub management section (brief `github_management`, **on by default**) carried into `@pr-manager` rule 2, a `@security` trigger row (`release_required_checks --apply` and branch-protection writes) and the integration-branch reference's required-check step (§3). Each is `\n`-prefixed, sits at the end of an existing line inside a fence, and is `""` when `github_management` is `false`. Set by `agentteams/github_management.placeholders` in `analyze`
- `{INTEGRATION_BRANCH}`, `{RELEASE_CADENCE}` — `git_workflow.integration_branch` and `.release_cadence`, used only by `integration-branch.reference.template.md` (emitted for integration-model teams only); `""` for a trunk team
- `{DOMAIN_AGENT_SLUGS}` — Comma-separated list of domain agent slugs
- `{WORKSTREAM_EXPERT_SLUGS}` — Comma-separated list of workstream expert slugs
- `{AUTHORITY_HIERARCHY}` — Formatted authority hierarchy
- `{DELIVERABLE_TYPE}` — Primary deliverable type (e.g., "code", "documents", "data")
- `{STYLE_REFERENCE_PATH}` — Path to the style guide or voice samples file (null if not provided)
- `{DIAGRAM_TOOLS}` — Diagram tool(s) detected from the project description (e.g., "Mermaid or Graphviz/DOT")
- `{DIAGRAM_EXTENSION}` — Default file extension for diagram source files (e.g., "mmd")
- `{COMPONENT_SLUG}` — Generic `<component-slug>` pattern used in file naming conventions
- `{TEAM_INSTRUCTIONS_FILE}`, `{TEAM_AGENTS_DIR}`, `{AGENT_FILE_SUFFIX}` — the team's instructions file and agents directory (project-relative) and its agent file suffix, for the framework being rendered: `.github/copilot-instructions.md`, `.github/agents`, `.agent.md` on Copilot; `.claude/CLAUDE.md`, `.claude/agents`, `.md` on Claude; `AGENTS.md`, `.codex/agents`, `.toml` on Codex. Use them wherever prose names a team file, so a non-Copilot team is not sent to Copilot paths. Read from the adapter by `agentteams/frameworks/canonical_paths.canonical_path_placeholders`, which `analyze` also uses for `{CONFLICT_LOG_PATH}`
- `{TOOL_DOCS_URL}` — Official documentation URL for the tool
- `{TOOL_VERSION_RESOLUTION}` — Empty unless the tool entry declares `version_source`; then a
  "Version resolution" block telling the agent to read the version from the target project's pin
  file (`file` + `pattern`), run `resolver` when given, and consult `docs_url` with the resolved
  version substituted. Placed directly after `{TOOL_DOCS_URL}` on the same line, so a tool without
  `version_source` renders byte-identically. With `version_source`, `{TOOL_VERSION}` renders as
  "(version pinned in <file>; generation-time default <version>)" rather than a fixed version.
  `docs_url` may carry lower-case `{version}` / `{major_minor}`: expanded from `version` when there
  is no `version_source`, left for the agent to substitute when there is. See
  `agentteams/tool_version_source.py`.
- `{TOOL_API_SURFACE}` — Key classes, functions, and APIs the agent must understand
- `{TOOL_COMMON_PATTERNS}` — Common usage patterns, anti-patterns, and version-specific gotchas
- `{UNRESOLVED_TOOL_LIST}` — Markdown bullet list of tools missing `docs_url`, `api_surface`, or `common_patterns` after resolution (used in `tool-doc-researcher.template.md`)

**Resolution order for the three `TOOL_*` fields above** (each tried in turn; first
non-empty value wins), unconditionally on every generation run — no flag required for
the first two tiers:

1. **Brief-provided** — `tools[].docs_url` / `.api_surface` / `.common_patterns` in the
   project description, when the brief author supplied them directly.
2. **Unified static catalog** (`agentteams/tool_metadata_catalog.py`, zero network) —
   known-package metadata for common tools (numpy, pandas, boto3, requests,
   sqlalchemy, pytest, and others). Consulted via `analyze._merge_known_tool_metadata`.
   For tools a brief names, `WELL_KNOWN_TOOL_DOCS` in the same module also supplies the
   official `docs_url` of git, gh, PostgreSQL, Python, Docker, Terraform and GNU make. It is
   not looked up by Python import name: `import git` is GitPython, not git.
3. **Network fetch** (`agentteams/enrich/_tools.py::build_tool_catalog`, PyPI then npm)
   — opt-in via `--enrich` (or `--post-audit`, which implies it). Not run by default,
   since it makes outbound network calls.
4. **AI fill** (`enrich.ai_enrich`, via the standalone `copilot` CLI) — opt-in via
   `--post-audit`, only for whatever tiers 1-3 left unresolved.
5. **`{MANUAL:TOOL_DOCS_URL}` / `{MANUAL:TOOL_API_SURFACE}` / `{MANUAL:TOOL_COMMON_PATTERNS}`**
   — the tool is in none of the above; genuinely requires human or `@tool-doc-researcher`
   research. Surfaced in `SETUP-REQUIRED.md` and the `references/defaults-audit.csv`
   findings CSV (`--enrich`).

See `tmp/by-week/2026-W30/tool-doc-catalog-remediation.plan.md` for why this resolution
order exists — prior to it, only part of tier 2 was reachable unconditionally (a smaller,
separate catalog covering 13 packages); the rest of tier 2 and all of tier 3 were gated
behind `--enrich`. A package with zero-network, already-known metadata but absent from
that smaller catalog (e.g. `boto3`) still rendered `{MANUAL:TOOL_DOCS_URL}` by default.

## Manual-Required Placeholders

```
{MANUAL:PLACEHOLDER_NAME}
```

These cannot be inferred from the project description and require human completion. They are collected into `SETUP-REQUIRED.md` when the team is generated. Examples:

- `{MANUAL:SPECIFIC_FILE_PATHS}` — Exact paths within the project codebase
- `{MANUAL:API_ENDPOINT_NAMES}` — Proprietary API endpoints
- `{MANUAL:EXTERNAL_REPO_PATHS}` — Exact paths to external read-only repositories
- `{MANUAL:TOOL_DOCS_URL}` — Documentation URL when none of the resolution tiers above found one
- `{MANUAL:TOOL_API_SURFACE}` — Key API surface when none of the resolution tiers above found one
- `{MANUAL:TOOL_COMMON_PATTERNS}` — Common patterns when none of the resolution tiers above found one

**How the checklist is built (IM item 13b).** `SETUP-REQUIRED.md` lists the brief-derived items from `analyze` *and* every `{MANUAL:X}` left in the emitted text (`agentteams/placeholder_scan.py`), so a token written literally in a template is listed too. A token the operator has filled in leaves the list on the next `--update`. Inline code is not a hiding place: `` `{MANUAL:X}` `` in a table is still a placeholder. The names left off the list are the instructional ones in `placeholder_scan.INSTRUCTIONAL_TOKENS` (`TOKEN`, `UPPER_SNAKE_CASE`, `PLACEHOLDER_NAME`), which this guide and the content-enricher use to *explain* placeholders. When a template writes a new `{MANUAL:X}` name, list it here, or add it to `INSTRUCTIONAL_TOKENS` if it only explains; `tests/test_placeholder_completeness.py` fails until one of the two is done.

### Post-Production-Auditor, Red-Team, & Coordination Placeholders (Auto-Resolved with Brief Defaults)

The following placeholders auto-resolve from optional `brief.json` sections (`post_production_audit`, `redteam_notes`, `coordination_protocol`) with safe defaults when omitted:

- `{TRIGGER_CONTRACT_VERSION}` — Trigger contract version (default: `v1`).
- `{BULK_MUTATION_THRESHOLD}` — Integer scope threshold triggering audit (default: `10`).
- `{SOURCE_OF_TRUTH_SPEC}` — Source-of-truth specification (defaults to a summary derived from `authority_sources`).
- `{DUPLICATE_CLUSTER_CAP}` — Identity-collision cluster sample cap (default: `20`).
- `{AUDIT_SLUG}` — Artifact directory slug under `tmp/by-week/YYYY-Www/` (default: `post-production-audit`).
- `{PROJECT_REDTEAM_NOTES}` — Project-specific red-team notes (`redteam_notes`, defaulting to an HTML comment).
- `{COORDINATION_DIR}`, `{COORDINATION_BUS_DIR}`, `{COORDINATION_QUEUE_MODE}`, `{COORDINATION_EVENT_FORMAT}`, `{COORDINATION_POLL_SECONDS}`, `{COORDINATION_MAX_POLLS}` — Cross-agent coordination settings (`coordination_protocol`).

## Section Fencing

Templates may demarcate generated sections using fence markers so that `--merge` can update them without touching user-authored content. See [`FENCE-CONVENTIONS.md`](FENCE-CONVENTIONS.md) for the complete specification.

### Retrofit fence-id naming (Plan 4 of W21 --update improvements)

When the `agentteams --add-fence-markers PATH` helper retrofits a legacy
(unfenced) file with canonical fence markers, the injected single-region
fence id follows this rule:

- **Default base id:** `content` — matches the fence id `emit._normalize_generated_content` uses for its default whole-body wrap. A subsequent `--update --merge` against a team that *does* emit this file will then replace the fenced body in-place instead of leaving a stale `legacy_body` block and appending a duplicate `content` block (a real bug observed in the 2026-05-20 example-collector cross-repo update).
- **Collision rule:** if `content` is already present in the target file
  (idempotent re-run, or hand-authored fences) the helper picks the smallest
  available `content_<n>` for integer `n >= 1`.
- **Id charset:** must match `^[a-z][a-z0-9_]*$` (same as every other fence id).
- **Migration note:** files retrofitted by an older agentteams (`legacy_body` default) should be re-fenced — sed `s/AGENTTEAMS:BEGIN legacy_body /AGENTTEAMS:BEGIN content /` + matching END — before the next `--update --merge` to avoid the duplication mode.

This convention is enforced by `agentteams/fence_inject.py::_unique_fence_id`
and pinned by `tests/test_fence_inject.py`.

Every template section must be designated either **FENCED** (module-owned, updated on re-generation) or **USER-EDITABLE** (team-owned, never modified by `--merge`). This designation is recorded in a section manifest comment block at the top of each instrumented template.

## Rules

1. Placeholder names are UPPER_SNAKE_CASE
2. Every placeholder must appear in at least one template
3. Auto-resolved placeholders must be emitted by one of the placeholder-map builders — `analyze._build_placeholder_map` (in `agentteams/analyze.py`), `render._component_placeholder_map`/`render._tool_placeholder_map`, `ai_bad_habits.build_catalog_placeholders`, `framework_research.build_framework_placeholders`, `security_refs.build_security_placeholders`, or `enrich._tools.build_tool_catalog` (the opt-in `--enrich` network-fetch tier for the `TOOL_*` fields — see the resolution order above). Note: `team-manifest.schema.json`'s `auto_resolved_placeholders` is a free-form object with **no enumerated properties**, so it does not constrain placeholder names — the builders above are the source of truth.
4. Manual placeholders must have a description in `SETUP-REQUIRED.md` generation logic
5. Nested placeholders are not supported — `{FOO_{BAR}}` is invalid
