# API Reference — AgentTeamsModule

Public API for the `agentteams` package. Each module corresponds to a stage in the pipeline or a support capability.

This reference defines the **supported public API surface** (documented modules and symbols). Modules and symbols not documented here are considered internal and may change without notice. Behavioral details may evolve between releases; check `CHANGELOG.md` for compatibility notes.

---

## Pipeline modules

| Module | Role |
|--------|------|
| [`ingest`](ingest.md) | Load and normalize project description files |
| [`brief_schema`](brief-schema.md) | The project-description schema, checked on load (warn only); the archetypes agentteams renders |
| [`analyze`](analyze.md) | Classify project type, select archetypes (including contextual post-production selection), build team manifest |
| [`analyze_tools`](analyze-tools.md) | Tool importance classification + tool/reference-doc detection (carved from analyze) |
| [`tool_version_source`](tool-version-source.md) | Tool versions read from the target project's pin file (`tools[].version_source`) |
| [`manifest_format`](manifest-format.md) | Manifest field derivation/formatting helpers (_format_*/_default_*/_collect_*) — carved from analyze |
| [`render`](render.md) | Resolve templates and produce rendered agent file content |
| [`placeholder_scan`](placeholder-scan.md) | `SETUP-REQUIRED.md` lists every `{MANUAL:}` token in the emitted text; one rule for every scanner |
| [`emit`](emit.md) | Write rendered agent files to disk safely |
| [`emit_report`](emit-report.md) | The run's printed reports: the dry-run report and the generation summary (carved from emit) |
| [`fences`](fences.md) | Section-fencing internals (regexes, MergeResult, fenced merge, shrink detection) — carved from emit |
| [`fence_baseline`](fence-baseline.md) | Per-fence digests of what agentteams authored, so a fence unedited since generation takes a shrinking template update instead of being preserved |
| [`project_text_carry`](project-text-carry.md) | Carries a team's hand-written paragraphs out of a template-owned fence (the orchestrator's old workflow section, the hygiene reference's project rules) instead of leaving them only in the `.lost` side file |
| [`fence_twins`](fence-twins.md) | Drops an unfenced pre-fencing copy of a fenced section only on proof (git-derived lineage corpus or the fenced copy); keeps and flags the rest |
| [`fence_twin_acks`](fence-twin-acks.md) | Operator ledger that acknowledges a kept twin: it turns that twin's fleet REVIEW into a notice, is bound to the twin's exact text and never drops anything |
| [`whole_body_migration`](whole-body-migration.md) | Retires a legacy whole-body `content` fence beside the fences the render still has, keeping or flagging non-template text; reports a section present twice |

## Core support modules

| Module | Role |
|--------|------|
| [`convert`](convert.md) | Direct format migration between framework outputs |
| [`interop`](interop.md) | Canonical Agent Interface (CAI) interop pipeline |
| [`bridge`](bridge.md) | Lightweight runtime compatibility bridge artifacts |
| [`team_package`](team-package.md) | Portable team package: a durable canonical directory plus its generic bridge, zipped for a repo with zero `agentteams` integration |
| [`cli`](cli.md) | CLI package decomposition — which module owns which stage (flags live in [the CLI Reference](../cli-reference.md)) |
| [`output-plan`](output-plan.md) | Plans which files a manifest produces, before anything renders |
| [`update-report`](update-report.md) | `update.report.md` — durable record of an `--update` run's decisions |
| [`gitdirs`](gitdirs.md) | Find a checkout's per-checkout and common git directories from its files (no git spawn; symlinks and borrowed worktree dirs refused) |
| [`update-lock`](update-lock.md) | Per-checkout update lock (`<git-dir>/agentteams-update.lock`) and run record (`agentteams-update-runs.log.csv`): a concurrent writer refuses and names the holder |
| [`fleet`](fleet.md) | Multi-workspace `--update --merge` (`--fleet DIR`) with git snapshot + diff audit |
| [`descriptor_union`](descriptor-union.md) | A description with no roster takes the stub's `selected_archetypes` on `--update`/`--check`; the roster-shrink guard and `--allow-roster-shrink` |
| [`drift`](drift.md) | Detect template-to-instance drift for incremental updates |
| [`behavioral-drift`](behavioral-drift.md) | Detect behavioral divergence in agent runs vs. specification |

## Audit & security support

| Module | Role |
|--------|------|
| [`scan`](scan.md) | Proactive security scan for generated agent files |
| [`vulnscan`](vulnscan.md) | Daily vulnerability scanning and agent-driven remediation under operator-signed grants: architecture, CLI, MCP tools, files, ledger, Python API (setup: [walkthrough](../vulnscan-automation-walkthrough.md)) |
| [`app_tester_runner`](app-tester-runner.md) | Lazy-Playwright G1–G12 application-tester runtime harness (bounded IdP auth, matrix/env/persona preflight, explore/monitor CLI) |
| [`scan-operational`](scan-operational.md) | Which pipeline-written JSON (incl. listed memory-index shards) the scanner exempts; integrity-pinned |
| [`launcher_lineage`](launcher-lineage.md) | Which released version a derived `sandbox/confine-run.sh` is: current, older (security fix missed?), modified or missing |
| [`env_hygiene`](env-hygiene.md) | `.env` files are gitignored and kept out of Docker build contexts (audit + append-only `--fix`) |
| [`keystore`](keystore.md) | Generalized OS keystore (`macOS` `/usr/bin/security` & `Linux` `secret-tool`) with Condition-6 refusal, TTY-only writes, and scrubbed `--run-with-key` execution |
| [`prose_metrics`](prose-metrics.md) | Bounded-pattern Markdown/HTML prose metrics CLI (`python -m agentteams.prose_metrics --glob ... --json`) |
| [`redteam`](redteam.md) | The `agentteams/redteam/` package — audit internals + corpus coverage/density (F2). The model-scoring + attack-generation *scripts* are in the [Red-Team Model Scoring & Attack Generation](../redteam-model-scoring-guide.md) guide |
| [`session_scan`](session_scan.md) | Repo at-large issue scan (CHANGELOG Known Issues, plan-steps pending/blocked, git status) for orchestrator closeout |
| [`gate_catch_ledger`](gate-catch-ledger.md) | Counts-only catch ledger per process gate, derived from a team's existing governance logs (beta) |
| [`audit`](audit.md) | Post-generation static and AI-powered audit |
| [`integrity`](integrity.md) | Hash manifest over the modules that enforce the constitution itself |
| [`gate_policy`](gate-policy.md) | Project verdict policy for the constitutional gate: ask→deny classes, pinned at render, fail-closed when tampered (#456) |
| [`feature_audit`](feature-audit.md) | Verifies features documented in Feature Inventory still function, via the machine-readable feature registry |
| [`living-doc`](living-doc.md) | Living-document conformance (Rule 7) over unfenced agent prose |
| [`remediate`](remediate.md) | Auto-correct audit findings via standalone Copilot CLI |
| [`security-refs`](security-refs.md) | Build live security intelligence placeholders for templates |
| [`security-refs-data`](security-refs-data.md) | Static OWASP / LLM-reference / control-evidence tables for `security_refs` |
| [`auto_governance`](auto-governance.md) | Zero-token `DeterministicSecurityGate`, 1-pass revision state machine, C-4 peer-inbox framing, and tick draining for `secure-auto` teams |
| [`frozen_team_spec`](frozen-team-spec.md) | Offline frozen team-spec compiler (`brief_schema` + hub-and-spoke topology) and canonical SHA-256 `spec_digest` verifier |
| [`framework-research`](framework-research.md) | Detect upstream framework drift; transmit via `--update --merge`; supervised-PR auto-update path |
| [`framework-conformance`](framework-conformance.md) | Standard ≤24h agent-infra conformance check — route `@framework-adapters-expert` on real drift (`agentteams --agent-check`) |
| [`framework-freshness`](framework-freshness.md) | Cross-framework render-staleness scan — report which provider renders lag the current templates (`--framework-freshness`) |

## Enhancement & enrichment

| Module | Role |
|--------|------|
| [`enrich`](enrich.md) | Default-value audit and context-aware placeholder enrichment |
| [`memory-index`](memory-index.md) | Lexical (BM25) search index for work summaries and documentation |
| [`memory_index_query_log`](memory-index-query-log.md) | Opt-in, local log of real `--query-index` calls (brief key `memory_index_query_log`); never committed |
| [`memory-index-incremental`](memory-index-incremental.md) | In-place single-document index patching; declines conservatively to a full rebuild |
| [`memory-index-store`](memory-index-store.md) | On-disk layout of the committed index: compact lines, size-capped native shards read without reassembly |
| [`memory-index-surfaces`](memory-index-surfaces.md) | The index across a project's surfaces: all-surface refresh, query fallback, finding the brief, coverage report |
| [`rules-projection`](rules-projection.md) | One project's Project-Specific Rules in every provider's entry file, and a pointer in the key agents' notes |
| [`carveout-checks`](carveout-checks.md) | The carve-out registry's team-directory, rule-number, rollback, HALT, lineage, clearance and cap checks |
| [`carveouts`](carveouts.md) | Operator-signed, workspace-scoped carve-outs: one signed, committed registry, machine-checked bounds, rendered into every entry file |
| [`surface-matrix`](surface-matrix.md) | Which agents exist on which provider, their declared tools, notes and skills parity |
| [`doctor`](doctor.md) | `--doctor`: one read-only report on whether the project's providers agree |
| [`orphan_fences`](orphan-fences.md) | `--prune-orphan-fences` and the `--doctor` warning for co-owner fences in `AGENTS.md` whose surface is gone |
| [`agents_md_order`](agents-md-order.md) | `--reorder-agents-md`: the governance sections of an existing `AGENTS.md` first, within Antigravity's read limit |
| [`ide_android_studio`](ide-android-studio.md) | `--ide android-studio`: inert Android Studio IDE overlay emitter (MCP, `.aiexclude`, and B3 fallback docs) |
| [`ide_overlays`](ide-overlays.md) | `--ide <target>`: generalized inert multi-IDE overlay registry (`android-studio`, `positron`, `codex`, `claude`, `goose`, `grok`) |
| [`hygiene_rules`](hygiene-rules.md) | Project code-hygiene rules in the `CH-P` namespace: merge migration and the `--doctor` id checks |
| [`fence-inject`](fence-inject.md) | Inject and extract fenced-region content from agent files |
| [`code-index`](code-index.md) | Code & API index over repository scripts and the external APIs they use (gitignored local cache) |
| [`code-sources`](code-sources.md) | Source resolution and partitioning for the code & API index |

## Agent & team analysis

| Module | Role |
|--------|------|
| [`graph`](graph.md) | Directed graph inference for agent team topology |
| [`architecture`](architecture.md) | Module-dependency map of a repository's own Python package, built from its imports |
| [`git-hooks`](git-hooks.md) | Commit-triggered refresh of the topology and architecture maps (`--install-git-hooks`); blocking env-file guard |
| [`api-impact`](api-impact.md) | Detects commits that change the API or structure; review state from a patch-id ledger (API Impact Review) |
| [`model-routing`](model-routing.md) | Framework-neutral model-routing contracts for cost/capability tiering |
| [`eval_suite`](eval-suite.md) | Build behavioral evaluation specs for agent team runs |
| [`eval-adapters`](eval-adapters.md) | Convert neutral eval-suite contracts into Inspect AI and OpenAI Evals artifacts |

## Manifest & documentation

| Module | Role |
|--------|------|
| [`frameworks`](frameworks.md) | Per-framework adapter classes |
| [`man`](man.md) | Generate and validate the project man-page source |
| [`handoff_sidecar`](handoff-sidecar.md) | `references/runtime-handoffs.json`: who emits it, interop read-back, and the notices when typed handoffs cannot be carried |
| [`handoff_payloads`](handoff_payloads.md) | Typed handoff payload substrate for plan `.steps.csv` artifacts |
| [`plan_steps`](plan_steps.md) | Tolerant reader for plan `.steps.csv` artifacts |
| [`plan_header`](plan-header.md) | A short header for plans and reports (type, date, week, topic, state, outcome), written and checked by the tool |
| [`plan_paths`](plan-paths.md) | Where plans live: the tracked `plans/` folder, then the earlier plan folder, a plan in both read once |
| [`plan_scan`](plan-scan.md) | Pre-commit scan of staged `plans/` files; a secret or a home-directory path refuses the commit |
| [`plan_steps_todo`](plan-steps-todo.md) | TodoWrite projection of plan `.steps.csv` (CSV is canonical; TodoWrite is the projection) |
| [`liaison_logs`](liaison-logs.md) | Cross-repository coordination logs and artifacts |
| [`coord`](coord.md) | Structured file-backed cross-agent & cross-repo handoffs, Maildir bus, and zero-token reactive watcher |
| [`coord_agy_hook`](coord-agy-hook.md) | First-party Antigravity turn-boundary hook with multi-path `team_id` discovery and advisory warnings |
| [`coord_daemon`](coord-daemon.md) | Tier B unattended Maildir wakeup daemon with grace window, loop guard, heartbeat, and `launchd` plist |
| [`coord_dashboard`](coord-dashboard.md) | `--coord-dashboard`: loopback-only Fleet Queue Dashboard HTTP server with workflow conversations overlay and hardened active/last-used IDE launcher |
| [`comm_graph`](comm-graph.md) | Layer 1 standard `agent-comm-graph/v1` offline HTML communications graph template engine and validator |
| [`message_bus`](message-bus.md) | The coordination bus as a library: every optional feature is one boolean, agentic development by default |
| [`hook_guard`](hook-guard.md) | Fail-closed Antigravity `PreToolUse` / `PostToolUse` constitutional guard shim (`R1`) |
| [`mcp_need`](mcp-need.md) | Agent MCP-need protocol under the orchestrator-only switch: the procedure reference and the need register |
| [`mcp_catalog`](mcp-catalog.md) | The catalogue of foundational MCP servers (`agentteams/templates/mcp/`) and its expansion into `mcp_servers` |
| [`governance_logs`](governance-logs.md) | Well-formedness check (`--verify-integrity`) and the validated, append-only `append_row` for the governance CSV logs |
| [`governance_log_repair`](governance-log-repair.md) | Operator-approved, backed-up repair of malformed governance-log rows (`governance_logs repair`) |
| [`mcp_servers`](mcp-servers.md) | `--serve-mcp`: the first-party read-only servers `recall` and `gitread` |
| [`mcp_need_report`](mcp-need-report.md) | `--mcp-need-report`: read-only per-agent summary of the runner ledger and the need register (protocol phase N3) |
| [`control_plane_io`](control-plane-io.md) | Write-if-absent sandbox roster stubs and the in-sandbox write preflight |
| [`control_plane_field`](control-plane-field.md) | The opt-in brief field `control_plane_protect`: validation, manifest entry and `--doctor` notices |
| [`signing_switch`](signing-switch.md) | The one writer of `references/agent-privilege.json`: an owned switch tracks the description, an unclear one is kept, a relax is a fleet REVIEW |
| [`projection_marker`](projection-marker.md) | The `origin: "interop"` team marker an interop / multi_sync projection writes, control plane first |
| [`team_dir_advisories`](team-dir-advisories.md) | Generation-time advisories for planted team markers and planted Codex config keys (detection only) |
| [`prompt_roots`](prompt-roots.md) | Prompt-root change detection: per-fence hashes in the build-log, `PROMPT-ROOT CHANGED` warning, `--strict-prompt-roots` (detection only) |
| [`parallel_plan`](parallel-plan.md) | Parallelisation analysis over a plan's `depends_on` column |
| [`plan_priority`](plan-priority.md) | Expected-net-benefit ordering of plan items (severity, breadth, cost, confidence) |
| [`ref_branch`](ref-branch.md) | The default-branch ref: read files from it, and report how far behind and how recently fetched a checkout is |
| [`script_census`](script-census.md) | Scripts under one or more folders: an inventory with every omission counted, and which files are copies |
| [`script_census_check`](script-census-check.md) | Which script families and fragments recur, with declared exceptions and a content-keyed baseline; exits 1 on a new one |
| [`script_census_rules`](script-census-rules.md) | Families and repeated fragments among inventoried scripts, by rules the repository writes; slow patterns are stopped |
| [`doc_overlap`](doc-overlap.md) | Repeated passages across Markdown files: detect, move to a docs-site snippet, and hold a baseline |
| [`sandbox_handoff`](sandbox-handoff.md) | Operator handoff scripts: the reviewable `.sh` plus hash-checked command a sandboxed agent gives the operator for work the sandbox refuses |
| [`operator_script_check`](operator-script-check.md) | Static checker for operator shell scripts: verifies single upfront approval (`PROMPTS`), non-interactive pager/editor exports (`PAGER`, `EDITOR`), and absence of interactive viewers (`VIEWER`) |
| [`feature_inventory`](feature-inventory.md) | Generated inventory of the shipped feature surface |
| [`front_matter_reconcile`](front-matter-reconcile.md) | Report (and optionally apply) template-vs-deployed YAML front-matter divergence |
| [`front_matter_widening`](front-matter-widening.md) | Whether a reconcile change widens a capability grant, read strictly |
| [`front_matter_baseline`](front-matter-baseline.md) | The three-way front-matter merge's baseline (what agentteams authored, version 2) and the guard that restores dropped hand-written handoffs |
| [`template_pins`](template-pins.md) | Trust root for installed template digests (`--pin-templates`) |

## Host features & bridge emission

| Module | Role |
|--------|------|
| [`host_features`](host-features.md) | Parse / validate `<ns>:<feature>` opt-in subselector tokens for emission gating |
| [`sandbox_state`](sandbox-state.md) | Effective OS/WASM sandbox state (`os_sandbox` switch precedence), its build-log record, the previous state |
| [`sandbox_tokens`](sandbox-tokens.md) | The WASM grant-token spelling and read-path grammar (stdlib-only leaf; re-exported by `cli/sandbox_effects`) |
| [`slugs`](slugs.md) | The shared agent-slug and safe-name checks, applied with `fullmatch` so a trailing newline is refused |
| [Workspace Privilege Scoping](workspace-privilege-scoping.md) | Opt-in `privilege_profile` / `claude:sandbox` — emit Claude Code's OS-level write-confinement sandbox (feature page) |
| [`rank_conformance`](rank-conformance.md) | AP-2 rank-conformance validator — an agent's declared `tools:` must not exceed what its taxonomy rank (orchestrator / governance / domain / expert) permits (C-3) |
| [`baseline`](baseline.md) | Deterministic SHA-256 emission baselines (capture / diff) used by regression tests |
| [`bridge_subagents`](bridge-subagents.md) | Per-agent Claude subagent stub emitter (bridge:copilot-vscode-to-claude:subagents) |
| [`proposals`](proposals.md) | Orchestrator-only-writes pilot (P1): apply typed change proposals and run typed command requests under per-agent policy; hash-chained ledger |
| [`confinement`](confinement.md) | Orchestrator-only-writes pilot (P4b): run the runner's commands and gates in a Seatbelt/bwrap sandbox built from `confined_programs` |
| [`wasm_runtime`](wasm-runtime.md) | WASM sandbox: pinned download, safe extraction and verify-on-use for wasmtime and the guest interpreters (`--wasm-install`) |
| [`wasm_exec`](wasm-exec.md) | The wasmtime executor: pinned compute-only grant, exact-shape argv check, OS nesting, capability probe (WASM P02) |
| [`wasm_session`](wasm-session.md) | Streaming session mode: one long-lived guest, stdio relayed frame by frame, host status records on a separate fd (beta, #567) |
| [`wasm_pins`](wasm-pins.md) | Pure re-hash of an installed WASM runtime against its pins; `TODO-PIN` fails closed |
| [`wasm_guests`](wasm-guests.md) | Python / JavaScript / core-module guests on the pinned grant, with per-language deny probes (WASM P04) |
| [`sandbox_projection`](sandbox-projection.md) | The model-substrate WASM switch projected to `.agentteams/sandbox-state.json` for consumers that run model code (WASM P20) |
| [`wasm_config`](wasm-config.md) | The brief's `wasm_sandbox` block, `--wasm-sandbox`, per-agent grants as `Grant(mounts, limits)`, and `wasm_eligible` (WASM P01) |
| [`wasm_agent`](wasm-agent.md) | The WASM agent host: step-mode protocol, Stage 0/1 split, budgets, DLP, key custody, hash-chained transcript (WASM P05) |
| [`model_providers`](model-providers.md) | One stdlib-only client for the model APIs the WASM agent host calls: Anthropic, OpenAI-compatible, Gemini and an offline stub; key custody and egress rules (WASM P06) |
| [`wasm_mcp`](wasm-mcp.md) | The `agentteams_wasm` MCP server: `run_wasm` for vendor-CLI agents, its hash-checked bundle and the per-agent launch flags that carry each grant (WASM P10) |
| [`wasm_enforcement`](wasm-enforcement.md) | Per-provider native-exec denial for WASM-eligible agents (`native_exec`), the Codex WASM-mode gate, and the honest `wasm_enforcement` verdict (WASM P13) |
| [`wasm_policy`](wasm-policy.md) | Render-time WASM sandbox text for generated agents: `run_wasm` usage, grants, native-exec status, `@security` and routing rows (WASM P14) |
| [`proposal_policy`](proposal-policy.md) | Orchestrator-only-writes pilot: the registered policy (brief validation and lint), re-exported by `proposals` |
| [`mcp_direct_grants`](mcp-direct-grants.md) | Operator-signed direct-write grants: the only way an agent's MCP writes skip the orchestrator's approval (R5) |
| [`user_verify_keys`](user-verify-keys.md) | The one loader of user-store verify keys: custody, and key retirement by key bytes |
| [`interop_write_policy`](interop-write-policy.md) | `--interop-from --description`: an import carries the brief's `write_policy` and `mcp_grants`, so adopted bespoke agents get the runner (M6) |
| [`interop_grant_check`](interop-grant-check.md) | `--interop-from` per-agent checks: a projection never widens a source grant, refuses a narrow grant on a surface that can't enforce it (unless `--interop-allow-cooperative`), and refuses an oversized Copilot body |
| [`runner_mcp`](runner-mcp.md) | The `agentteams_runner` MCP server: how granted agents write and execute through the runner (R4) |
| [`proposal_staging`](proposal-staging.md) | Staged and direct agent writes through the runner, and the orchestrator's approvals (R3) |
| [`proposal_run`](proposal-run.md) | The command-request half of `proposals`: validates, runs and checks one allowlisted, agent-requested command (carved out at R2) |
| [`proposal_runner`](proposal-runner.md) | Orchestrator-only-writes pilot (P4a): the out-of-session runner that alone holds the ledger key and serves the orchestrator's queue |
| [`runner_wasm`](runner-wasm.md) | The runner's `sandbox: wasm` jails: `wasm:<lang> <path>` commands run as the pinned wasmtime in a fresh OS wrap, and the `wasm-to-os-switch` gate (WASM P12) |
| [`sealed_result`](sealed-result.md) | Seals the orchestrator's runner results (in the session-readable `.agentteams-status/` tree) to the process that queued each request |
| [`ollama_filter`](ollama-filter.md) | The loopback filter in front of Ollama: the only route a Goose `exclusive` egress may give an agent to Ollama (inference routes, one pinned model) |
| [`collab_watch`](collab-watch.md) | A GitHub collaboration monitor the operator runs: GET-only reads on an exact allowlist, blockers and coauthor activity in a local inbox, a counts-only notification, and an optional tracking issue in the team's own repository |
| [`git_exec`](git-exec.md) | The one git core: argv, run, and the read-only hardening against repo-planted config |
| [`source_provenance`](source-provenance.md) | Which agentteams code is running (kind, commit, branch, dirty, on_remote), recorded in build-log.json and printed by `--version` |
| [`user_regions`](user-regions.md) | The user-editable Notes/Rules regions of generated files, carried across `--overwrite` (P5a) |
| [`write_policy`](write-policy.md) | Orchestrator-only-writes pilot (P3): narrow generated non-orchestrator agents to read-only tools and add the proposal sections |
| [`adopted_agents`](adopted-agents.md) | `--adopt-orphans` routing rows: adopted agents reach every orchestrator body (Claude included) |
| [`orphan_advisory`](orphan-advisory.md) | `--update` orphan-agent-file advisory: orphaned / bespoke-keep / bridge-managed-keep buckets |
| [`bridge_subagents_goose`](bridge-subagents-goose.md) | Per-agent Goose stub-recipe emitter (bridge:`<src>`-to-goose:subagents) |
| [`bridge_sources`](bridge-sources.md) | Source-team inventory, file collection, hashing + bridge-freshness check (framework-aware) |
| [`term_index`](term-index.md) | **Beta.** Term register, occurrence index and checks (`--term-check`; researchteam-compatible) |
| [`term_governance`](term-governance.md) | **Beta.** The governance term register and its two checks over the shipped templates |
| [`security_gate`](security-gate.md) | The gate's read-only lookups for an embedding project: `check_clearance`, `latest_security_decision`, `latest_security_waiver` |
| [`hooks_emit`](hooks-emit.md) | Claude hooks settings + recursion-bounded guard emitter (bridge:copilot-vscode-to-claude:hooks) |
| [`instructions_split`](instructions-split.md) | Cache-aware CLAUDE.md layout: preamble + boundary + dynamic stanza (bridge:copilot-vscode-to-claude:cache-split) |
| [`schedule_emit`](schedule-emit.md) | `/schedule` routine spec emitter (bridge:copilot-vscode-to-claude:schedule) |
| [`goose_config`](goose-config.md) | Locate + safely mutate Goose's `config.yaml` for source/model switching (no key handling) |
| [`mcp_detect`](mcp-detect.md) | Detect MCP server configuration available to the target host |
| [`mcp_emit`](mcp-emit.md) | Emit MCP server wiring into generated teams |
| [`codex_mcp_emit`](codex-mcp-emit.md) | MCP server emission into Codex's `.codex/config.toml` |
| [`grok_config_emit`](grok-config-emit.md) | The agentteams-managed block in Grok Build's `.grok/config.toml` (`[mcp_servers]`, control-plane `[permission]`) |
| [`toml_write`](toml-write.md) | Minimal hand-rolled TOML serializer bounded to what Codex's MCP config tables need |
| [`bridge_pair_docs`](bridge-pair-docs.md) | Prose renderers for the bridge's framework-agnostic pair-dir artifacts (carved out of `bridge`) |
| [`bridge_skills`](bridge-skills.md) | Claude skill bodies emitted by the bridge (carved out of `bridge`) |

## Multi-framework pinned sync

| Module | Role |
|--------|------|
| [`multi_sync`](multi-sync.md) | Pinned-sync orchestrator: keeps every agentic interface in sync through the canonical hub, pin authoritative on conflict |
| [`sync_hub_refresh`](sync-hub-refresh.md) | `--sync-refresh-instructions`: refresh the hub's instruction fences from the pin's deployed file, never lowering a fence version |
| [`sync_roster`](sync-roster.md) | Carries the pin's added and removed agents through a pinned sync; a peer's roster change is only proposed |
| [`sync_pin`](sync-pin.md) | The pinned-source contract for multi-framework sync |
| [`sync_baseline`](sync-baseline.md) | Real-content baseline snapshot writer for native ↔ canonical synchronization |
| [`sync_classifier`](sync-classifier.md) | Generalized three-way classifier for native ↔ canonical synchronization |
| [`canonical`](canonical.md) | Durable exploded on-disk canonical agent format — the hub `multi_sync` reconciles through |
| [`capability_map`](capability-map.md) | Canonical tool-scope vocabulary and framework ↔ canonical capability mapping, shared by `interop` and this family |
| [`agent_doc_sync`](agent-doc-sync.md) | `--sync-agent-docs`: propagates each agent's `AGENTTEAMS-LEARNED` block across its `.github`/`.claude`/`.goose` copies (three-way baseline outside the project, content gates, no file creation) |
| [`knowledge_refresh`](knowledge-refresh.md) | `--knowledge-refresh`: lists where agent files went stale, at commit, push, merge and session close |
| [`knowledge_refs`](knowledge-refs.md) | The paths an agent file cites (backticked or Markdown links) and who owns each line: template, learned block, Project-Specific Notes, other unfenced prose |
| [`knowledge_hooks`](knowledge-hooks.md) | The knowledge-refresh blocks for `pre-commit`, `pre-push`, `post-merge` and `post-rewrite` |
| [`knowledge_report`](knowledge-report.md) | The text and JSON forms of a knowledge-refresh report, and what a `Stop` hook asks |
| [`knowledge_session`](knowledge-session.md) | `--knowledge-session`: an agent CLI with the knowledge check before and after |
| [`learned_blocks`](learned-blocks.md) | Pure-text parse/compose/verify of the learned block in markdown agent files and goose recipes |
| [`branch_inventory`](branch-inventory.md) | `--branch-inventory`: read-only branch classification (ancestry, Merged-by-PR via the GitHub API, holds) and a leased deletion plan |
| [`branch_model`](branch-model.md) | Brief `git_workflow`: trunk or integration-branch model; the integration rows and reference; the integration branch the branch tools keep |
| [`local_ci`](local-ci.md) | Clean-room local CI runner, C-4 config trust anchoring, SHA-bound attestation receipts, and unprivileged Linux container leg |
| [`explorer_sync`](explorer-sync.md) | `--check-docs-sync`: fail-closed Obsidian explorer tab registry (`docs_src/explorer-features.json`), index freshness, API parity, and exposure gate |
| [`feature_catalog`](feature-catalog.md) | `--list-features`: machine-readable brief feature catalog, 6 onboarding groups, defaults, and `operator_only` trust-root markers |
| [`onboard`](onboard.md) | `--onboard`: guided Quick Setup and 6-group onboarding wizard plus multi-surface `agentteams-onboard` skill renderer |
| [`agent_runtime`](agent-runtime.md) | Brief `agent_runtime`: model and reasoning effort per role (orchestrator, subagents, per agent) on every provider; default effort medium |
| [`github_management`](github-management.md) | Brief `github_management`: the constitution's GitHub management section (gh/git by role; never consent to a gate prompt) |
| [`release_required_checks`](release-required-checks.md) | `python -m agentteams.release_required_checks`: switch the default branch's required checks when a release renames a CI job (fingerprint-approved `--apply`, backup and `--restore`) |
| [`agent_refactor_codes`](agent-refactor-codes.md) | Brief `agent_refactor`: the opt-in AR-01..AR-10 violation-code section for `@agent-refactor`, with the AR-05 line budget |
| [`project_notes`](project-notes.md) | The USER-EDITABLE Project-Specific Notes section of agent personas (carved from `emit`) |
| [`copilot_body_limit`](copilot-body-limit.md) | `--check`'s guard for operator notes past Copilot's 30,000-character agent-body limit |
| [`bridge_refresh`](bridge-refresh.md) | What `--bridge-refresh` writes for `.goosehints`: the bridge fence, keeping project text around it |
| [`shrink_allow`](shrink-allow.md) | `--shrink-allow`: operator-reviewed per-section overrides of the shrink guard (template retirements vs enrichment) |
| [`stale_surface_paths`](stale-surface-paths.md) | `--update --merge` notice: unfenced lines left by an older render that name another surface's agents directory (advisory; F10) |
| [`branch_cleanup`](branch-cleanup.md) | `--branch-cleanup` / `--branch-post-merge`: guarded deletion under a plan-bound `@security` clearance or an operator Ed25519 `branch-delete` grant; hash-chained deletion ledger |

## Standalone modules

| Module | Role |
|--------|------|
| [`pr_management`](pr-management.md) | Recipient registry, gh-CLI wrappers, stale-PR scan, end-of-task three-way disposition prompt |
| [`research`](research.md) | Optional `agentteams[research]` extra: search, reputability scoring, claim verification |

---

## Typical pipeline usage

```python
from pathlib import Path
from agentteams import ingest, analyze, render, emit
from agentteams.frameworks.copilot_vscode import CopilotVSCodeAdapter

description = ingest.load("brief.json")
manifest = analyze.build_manifest(description, framework="copilot-vscode")
rendered = render.render_all(manifest, templates_dir=Path("templates"))

# render_all() returns framework-agnostic content; adapters add framework-specific
# wrappers and metadata before emit.
adapter = CopilotVSCodeAdapter()
final = [(p, adapter.render_agent_file(c, Path(p).stem, manifest))
         for p, c in rendered]

result = emit.emit_all(final, output_dir=Path(".github/agents"), dry_run=False)
emit.print_summary(result, manifest)
```

`render.render_all()` does not apply framework-specific post-processing on its own. Use the appropriate adapter from `agentteams.frameworks` to convert rendered content into the final framework format before passing it to `emit.emit_all()`.

---

## Interoperability API family

The interoperability feature family has four approaches, each a dedicated module or module
group:

1. [`convert`](convert.md) for format migration.
2. [`interop`](interop.md) for CAI normalization and transfer.
3. [`bridge`](bridge.md) for lightweight, one-directional source-canonical runtime bridging.
4. [Multi-Framework Pinned Sync](#multi-framework-pinned-sync) (`multi_sync` and peers) for
   continuous, bidirectional multi-framework consistency through a canonical hub, rather than a
   one-directional mirror of a single source.

Bridge and pinned-sync solve related but different problems and are not layered on each other —
pick bridge for a lightweight, one-directional mirror of one canonical source into another
framework's directory (re-running to pick up source changes is a normal, supported workflow —
see `bridge.md`'s own Mode Selection Guidance); pick pinned-sync when every framework is a peer
that needs to stay reconciled as any of them changes. For bridge's own workflow-level usage and
mode selection, see the [Interoperability](../interoperability.md) page (which does not yet
cover pinned-sync).

---

## Coverage gaps

This index does not cover every module. **22 top-level public modules have no API
page**, listed here rather than left to be discovered:

`advisory`, `ai_bad_habits`, `atomicio`, `audit_agent_contract`, `audit_types`,
`backup`, `budget`, `capability_hints`, `errors`, `front_matter_merge`,
`graph_inputs`, `interop_helpers`, `provenance`, `recipe_fields`,
`security_feed_render`, `stale_detector`, `stale_remediate`, `svg_render`,
`tool_metadata_catalog`, `unfenced`, `vscode_tasks`, `yaml_frontmatter`.

The count is a **ratchet, not a target**: `tests/test_module_doc_ratchet.py` fails if a
new module arrives without a page, and fails equally if a listed module gains one and is
not removed from the baseline. It has ratcheted 22 → 20 → 22 — the drop as pages landed,
the return as the `interop_helpers` and `provenance` carve-outs were baselined with a
recorded reason (a documented deferral, never a silent one — `provenance` is a small
stdlib stamp helper documented at each consumer's sidecar, not yet warranting its own page).
Most of the growth came from CH-07 carves splitting documented modules — `unfenced` out of
`fences`, `audit_types` out of `audit`, `graph_inputs` out of `graph`.

Four exceed 400 lines (`stale_detector` 739, `vscode_tasks` 854, `backup` 486,
`svg_render` 470) and are the highest-value additions. `backup`'s public API is
partially documented inside [`emit`](emit.md), which re-exports it.

They are listed rather than written because a thin page that misdescribes a module is
worse than a missing one — a reader trusts what is written. The pages added on
2026-07-29 (`living-doc`, `update-report`, `output-plan`,
`memory-index-incremental`, `cli`) were scoped to modules whose behaviour was
established first-hand rather than inferred.

**What *is* mechanically guaranteed:** every documented signature matches the code, and
the feature summary's total equals its addends —
`tests/test_api_doc_signatures.py`. Coverage is a known gap; accuracy is enforced.
