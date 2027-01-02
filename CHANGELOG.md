# Changelog

All notable changes to this project will be documented in this file.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Security (wasmtime pin 36.0.24 → 36.0.25)

- **`wasmtime` runtime pin (`agentteams/data/wasm_runtime_pins.json`):** re-pinned from `36.0.24` to `36.0.25`, which
  fixes GHSA-gcf4-4grr-pjg8 (medium, nested Wasm entry on an async fiber gets a fresh stack limit) and
  GHSA-2fwf-9c8x-wc25 (low, GC on another thread misses Wasm stack roots). Both affect every wasmtime `< 36.0.25`.
  36.0.25 was released 2026-12-17T20:32Z; the S-10 cooldown cleared 2026-12-31. Pins come from a verified download
  (`--wasm-pin-update`, operator run 2027-01-01); every archive digest matches the GitHub release API. These two
  advisories are published in wasmtime's repository advisories and were not in GitHub's global advisory database on
  2027-01-01, so a scanner that reads only that database misses them. Installs of 36.0.20 (agentteams 1.2.0-rc.1–1.7.15)
  are also affected by GHSA-wpp4-fx5c-2pjv (critical): rerun `agentteams --wasm-install wasmtime`.

### Documentation (Sandboxing Guide wasmtime Pin)

- **Sandboxing guide Part IX (`docs_src/agentteams-sandboxing-guide/`):** the reference, developer, researcher and skeleton pages named wasmtime 36.0.20 as the shipped pin. They now name 36.0.25, keep the history of the 36.0.20 cooldown waiver, and say to rerun `--wasm-install` after a pin moves.

### Added (`--doctor` Stale WASM Runtime Warning)

- **`--doctor` WASM runtime section (`agentteams/_doctor_wasm.py`, `agentteams/doctor.py`):** WARNs (never FAILs) when the newest wasmtime installed by `--wasm-install` is older than the pinned version, and names the `--wasm-install` command to rerun.

### Security (`--runner` Uses the Fallback Runner's Supervised Worker)

- **The daemon's `--runner` and `coord dispatch --runner-cmd` no longer have a weaker execution path of their own (`agentteams/_coord_dispatch.py`, `agentteams/coord_daemon.py`, `agentteams/_coord_fleet.py`):** `dispatch_next` now starts the same supervised worker as `--fallback-runner`. Each start spends one of the directive's `max_uses`, a worker is stopped with its process group after 15 minutes, the one-per-team and overall limits apply, and the supervisor gives the worker the message and then acks it or gives it back. The `AGENTTEAMS_COORD_*` variables copied unchecked from the envelope are gone. A start that is refused backs off and does not block the next message. **Behaviour changes:** only `auto` and `claude` are accepted (`codex` has no tool allow-list), `--allow-unverified` no longer lets a runner start without a verified directive, and `dispatch_next` returns `pid` when the worker starts instead of waiting for a `returncode`. On Linux the worker still keeps the host's network, which is now documented.
- **Mode 2B prompts name the directive's signed scope (`agentteams/_coord_daemon_receiver.py`):** the scope was read from the wrong level of the Gate 1 result, so the prompt never stated it.

### Security (Directive Authority Bound to the Reading Team and Sender)

- **A directive for another team, or relayed by a non-manager, is no longer reported as authorized (`agentteams/_coord_dispatch.py`, `agentteams/_coord_router.py`, `agentteams/mcp_servers/coord.py`, `agentteams/coord.py`):** only the daemon's fallback worker checked that a signed management directive names the reading team and that the message comes from its manager team. `verify_handoff_authority` now takes `reading_team` and makes both checks. `hook_check`, `dispatch_next`, the daemon, receiver Gate 1, Mode 2B eligibility and the coord MCP tools pass it. `verify-authority` gains `--team` (default: the workspace's `team_id`) and prints `reading_team`. **Behaviour change:** `dispatch_next` treats such a message as an unverified directive, so it can be quarantined. Calls without `reading_team` are unchanged and documented as team-agnostic.

### Fixed (Coordination Bus: Over-Long Message Names and Silent Quarantine — #809 follow-up L2/L3)

- **Over-long message names (`agentteams/_coord_bus.py`, `agentteams/_coord_quarantine.py`):** A Maildir message whose file name leaves no room for the temporary name used to rewrite it (more than 241 characters on most file systems) is now moved to `quarantine/` by a claim or the TTL sweep. Before, it went back to `new/` and failed again on every pass, blocking the queue. Enqueue also refuses an over-long id before writing anything. Disk errors such as no space or an I/O error still return the message to `new/`.
- **Quarantine notices:** When a claim or the TTL sweep quarantines an unusable message whose sender can be read, that sender now gets one `dlq-bounce`. An unreadable message is only logged, and a `dlq-bounce`, an ack reply or a self-sent message is never answered, so bounces cannot loop.

## [1.8.0] - 2026-12-31

### Added (Operator-Signed Governance-Dir Redirect — #493)

- **Operator-signed `.github/agents/governance-dir-redirect.json` (`agentteams/cli/governance_redirect.py`, `agentteams/cli/s10_exempt_gate.py`, `agentteams/integrity.py`, `#493`):** Implemented the 2026-11-15 redesigned governance-dir redirect verified with Ed25519 against `.github/agents`'s verify-key store (never a brief field):
  - Redirects `governance_team_dir()` for every surface (including `.github/agents`, `.claude/agents`, `.goose/recipes`, and `--verify-toolchain-group`/`--verify-toolchain-pin`) to a governed protected default team dir when signed; unchanged when absent.
  - Enforces all 2026-11-15 invariants fail-closed: target brings no new keys (subset + byte-identical to `.github/agents`), cross-surface rollback high-water (`cross_surface_high_water`), cross-surface aggregate exception cap (`assert_cross_surface_cap`), cross-surface single-consumption replay guard (`assert_not_consumed_elsewhere`), and cross-surface HALT union (C-2).

### Added (Guarded `--prune` for Retired Archetypes — #897)

- **Guarded `--prune` pipeline (`agentteams/_prune_guard.py`, `build_team.py`, `#897`):** Hardened `_prune_removed_files` with generation-marker verification (files lacking an agentteams fence/marker are skipped with a warning and never deleted), hand-edited-region dry-run reporting and line preview outside fences, preserved `prunable()` filtering for adopted/bespoke agents, and fail-closed pre-delete timestamped backups via `backup.backup_output_dir(..., reason="prune")` after `@security` C-5 clearance.

### Added (Managed-Repository Merge Authorization Phase 2 — #602)

- **Hardened two-job managed-merge workflow (`agentteams/data/agentteams-managed-merge.yml`, `.github/workflows/agentteams-managed-merge.yml`, `#602`):** Shipped the `agentteams managed merge` workflow (`workflow_dispatch`, per-PR concurrency, `permissions: {}` at top level, `merge` job with `contents: write` + `pull-requests: write`, `dispatch` job with `actions: write`, `persist-credentials: false`, hash-pinned wheel install via `python -I`, `env:` integer PR validation, `--match-head-commit` merge, and `head_sha`-verified post-merge CI dispatch).
- **Rule 11(d) third named exemption (`agentteams/templates/copilot-instructions.template.md`, `agentteams/fences.py`, `agentteams/budget.py`, `agentteams/agents_md_order.py`, `#602`):** Added template-authoritative `managed_merge_rule` fence documenting `.agentteams/managed-merge-authorization.json` as the constitution's third named Rule 11(d) exemption (no sunset, no cap slot), managed-team-only `@security` PASS (`<= 24h`), cross-repo HALT binding, release-only default-branch exception, Tier 1 orchestrator coordination, and non-required-check behavior on private repos.

### Added (Component-Model Guest Support in `wasm_exec` — #888 / #569 C1–C9)

- **Component-model grant enforcement (`agentteams/wasm_exec.py`, `agentteams/wasm_mcp.py`, `agentteams/data/agentteams-wasm-mcp.py`, `#888`):** Implemented all nine `@security` conditions (C1–C9, `#569`) while keeping `wasm_exec.py` stdlib-only and preserving baseAgent parity mode:
  - C1/C2/C3: `max-table-elements=10000` in `GRANT_SPEC["extensions"]` (re-pinned `GRANT_SPEC_SHA256`), halved 64 KiB page-aligned `max-memory-size` (refusing `< 131072` bytes), and zero mounts/`src_files` for component grants.
  - C4/C5: Host-built closed-grammar ASCII WAVE `encode_component_invoke` / `decode_component_invoke` (`run([...])`, byte-for-byte round-trip) and exact 12-element tail `--invoke <wave> -- <abs component>` (no `--argv0`).
  - C6/C7/C8/C9: Fail-closed stdlib binary component parser (`0x0A` import allowlist + `0x04` nested-component empty-import enforcement), mandatory `os_confinement == "nested"` in `materialize()`, optional `component_probe` checks in `probe()`, updated `docs_src/api-reference/wasm-exec.md`, and `INTENTIONAL_DIFFERENCES["component-grant-mode"]`.

### Fixed (Vulnscan 2026-12-30 Run Remediation: MCP JSON Cap, Exact `Cargo.toml` Pins, Hold Refresh, and Mirror Auth)

- **`mcp.py` `list_findings` truncation & `stage-major` guard (`agentteams/vulnscan/mcp.py`):**
  - Added `MAX_SUMMARY_JSON_BYTES` (10 MiB) and `_read_json()` so `list_findings` never truncates `summary.json` mid-JSON at `MAX_TEXT` (200 KB).
  - Clarified `stage_fix_held` preamble (when `major_next` is absent) to forbid both `stage-fix` and `stage-major` when no direct `major-held` rows exist.
- **`stage-cargo` exact `Cargo.toml` pin detection (`agentteams/vulnscan/cargo_fix.py`):**
  - Added `exact_pin_problem()` so `annotate()` leaves `Cargo.toml` exact-pinned (`=x.y.z`) dependencies as `plan-only` instead of letting one exact-pinned crate abort `stage-cargo` across other lockfiles.
- **Post-agent `plan-levels.json` refresh (`agentteams/vulnscan/agent_run.py`, `scripts/vulnscan-remediation/vulnscan-remediate-auto.sh`):**
  - Refreshed `plan-levels.json` after the agent's final `serve()` pass and before `vulnscan-operator-actions.sh` so newly recorded `retry_guard` holds suppress duplicate `stage-fix` refusals in the same run.
- **Scan-mirror HTTPS fetch credentials & no-origin skip (`agentteams/vulnscan/scan_mirror.py`):**
  - `sync_one()` skips local-only repos without an `origin` remote (`status: "skipped"`) and passes `push=True` to `git_proc` when fetching `https://` origins so private HTTPS repos authenticate via the `gh` credential helper.

### Added (Text-Governance Support for Writing Projects — #392 Waves 1 & 2)

- **Adopted roster & declared workstream experts (`agentteams/adopted_agents.py`, `agentteams/_text_governance.py`, `agentteams/templates/copilot-instructions.template.md`, `#392` Item 17):** Rendered `{ADOPTED_AGENT_ROSTER_SECTION}` in `copilot-instructions.md` (`### Adopted Agents`, empty when no agents are adopted) and added optional `workstream_experts` brief key to list existing project agents under Workstream Experts without generating duplicate component expert files.
- **Voice-governance schema, Markdown ingest & `style-guardian` payload (`agentteams/schemas/project-description.schema.json`, `agentteams/ingest.py`, `agentteams/templates/domain/style-guardian.template.md`, `#392` Items 2–5):** Added strict `voice_governance` schema block (`additionalProperties: false`) + `## Voice Governance` Markdown ingest, conditional `calibration_sources` and `project_style_rules` fences in `style-guardian`, numbered E/A/V deviation-catalog contract (`E > A > V` tie-break, default A-series `A-01`..`A-05` replaced by project catalog when supplied), and enriched report format (`Series counts`, `Severity tally`, `[CODE]`, `Calibration source`).
- **Selector honesty, `source_repositories` ingest & `quality-auditor` taxonomy hook (`agentteams/analyze.py`, `agentteams/emit.py`, `agentteams/emit_report.py`, `agentteams/cli/adopt_step.py`, `agentteams/templates/domain/quality-auditor.template.md`, `#392` Items 8, 10, 11b):** Recorded `archetype_selection_reasons` and `selection_warnings` (`style-guardian selected without a style payload`) in manifest and `--dry-run --json`, parsed `## Source Repositories` tables into `source_repositories`, and added optional `quality_auditor_taxonomy_ref` extension hook (byte-identical when unset).
- **Generic bounded-pattern prose-metrics CLI (`agentteams/prose_metrics.py`, `#392` Item 6):** Shipped `python -m agentteams.prose_metrics --glob <pattern> [--config <brief-or-json>] [--json]` for Markdown/HTML prose checks with ReDoS nested-quantifier rejection and threshold exit codes.

## [1.7.17] - 2026-12-30

### Added (Phase 4B.1 — Generalized OS Keystore, `--key` / `--run-with-key` CLI & Opt-In Shell RC Advisory)

- **Generalized OS keystore (`agentteams/keystore.py`, `agentteams/cli/keystore_commands.py`, `agentteams/cli/entry.py`):**
  - Added stdlib-only, integrity-pinned `agentteams/keystore.py` under `DEFAULT_SERVICE = "agentteams-api-keys"` (preserving `agentteams/collab_watch/keystore.py` at `SERVICE = "agentteams-collab-watch-reviewer"` for backward compatibility) with macOS `/usr/bin/security` and Linux `secret-tool` backends, executable custody checks, Condition-6 agent-session refusal, and TTY-only mutating operations.
  - Added fast-path CLI dispatch for `agentteams --key {store,status,rotate,delete} <provider>` and `agentteams --run-with-key <provider> [--verify-sha256 <hex>] -- <cmd...>` with allowlisted provider-to-env mapping, scrubbed child environment, `RLIMIT_CORE=0`, and exact executable/script SHA-256 verification.
- **Opt-in shell-rc plaintext-key advisory (`agentteams/env_hygiene.py`, `agentteams/doctor.py`, `agentteams/cli/parser.py`):**
  - Added `audit_shell_rc_files()` and opt-in `--check-shell-rc` scanning `~/.zshrc` and `~/.bashrc` (`O_NOFOLLOW`, zero secret value logging, `"low"` severity advisory only; existing `.env` HALT rules unchanged).

### Fixed (Vulnscan Pipeline: `stage-cargo` Companions, Retry Guard / Immediate `major_next`, and Scan-Mirror Sync)

- **`stage-cargo` workspace companion support (`agentteams/vulnscan/cargo_fix.py`):**
  - Updated `check_lock_edit()` to allow co-moved crates.io companion crates reachable from planned crates in the base `Cargo.lock` dependency graph exclusively through crates that also moved, preserving all per-line invariants (in-major, final release, crates.io only, 64-hex checksum, unchanged line count, `Cargo.toml` unchanged) and printing `moves.items()` with target versions on refusal.
  - Updated `run_updates()` to run `yanked_problem()` and `osv.vulnerable_ids()` (Rule S-10) on every co-moved companion crate before write-back, converting `_http.FeedError` into `ExecError` (fail closed).
- **Suppress daily false-failure `stage-fix` retry loops (`agentteams/vulnscan/executor_guard.py`, `agentteams/vulnscan/mcp.py`, `scripts/vulnscan-remediation/vulnscan-handoff-lib.sh`):**
  - Added `"stage_fix_held"` to `plan-levels.json` in `write_plan_levels()` for remediate-level targets already held by `retry_guard` or with zero `action == "fix"` rows, surfaced it in `mcp.py` (C-4 safe), and added `is_stage_fix_held` / hold filtering in `vulnscan-handoff-lib.sh`.
  - Updated `_major_next()` to mark zero-`fix`-row plans with takeable `major-held` rows (`after: "no-fix-rows"`) immediately without requiring a sacrifice `stage-fix` failure first.
- **Scan-mirror coverage diagnostics & enrollment (`agentteams/vulnscan/scan_mirror.py`, `agentteams/vulnscan/__main__.py`):**
  - Distinguished missing mirror directories in `scan_mirror.label()` and added `diagnose()`, `resolve_default_ref()` (supporting `origin/HEAD`, `origin/main`, and `origin/master`), `sync_one()`, `sync_all()`, and the `python -m agentteams.vulnscan mirror status|sync [--enroll-missing]` CLI.

## [1.7.16] - 2026-12-29

### Added & Fixed (Open Issues Triage & Security Maintenance — #808, #698, #697, #563, #585, #50, #571)

- **Preserve explicit empty `tools: []` grants across framework renders (`#808`, PR #886):**
  - **Claude (`agentteams/frameworks/claude.py`):** `_map_allowed_tools` now keeps an explicit empty `tools: []` list as `tools: []` without warning (and `ClaudeAdapter.render_agent_file` avoids emitting `[]` when appending MCP/WASM grants), keeps the `Read, Grep, Glob` fallback only when front matter or an inline `tools: [...]` list is missing, and fails closed (`ValueError`) when a non-empty list maps to no Claude tool.
  - **Grok, Antigravity, and Codex (`agentteams/frameworks/grok.py`, `agentteams/capability_map.py`, `agentteams/frameworks/antigravity.py`, `agentteams/frameworks/codex.py`):** `GrokAdapter` refuses explicit `tools: []` fail-closed rather than widening via Claude's fallback; `AntigravityAdapter` and `canonical_tools_for_copilot_vscode` / `canonical_to_antigravity_tools` / `canonical_tools_for_antigravity` / `antigravity_declared_tools` emit and round-trip `tools: []` (with `commandExecutionPolicy: off`) instead of widening to `read_file`; and `CodexAdapter` emits `Declared tools: none.` with `sandbox_mode = "read-only"` and `raw: {"codex": "[]"}` rather than treating `tools: []` as undeclared.
- **Pre-commit interpreter resolution (`agentteams/_hook_python.py`, `#698`, PR #887):** When `checkout` / `agentteams.hookImportPath` is empty, the non-locked candidate loop now checks `import sys, agentteams` on Python 3.11+ so candidates lacking `agentteams` are skipped, and `_at_why` reports that `agentteams` could not be imported while omitting `"the recorded interpreter"` when none was recorded.
- **Canonical relative `source_dir` (`agentteams/interop_helpers.py`, `agentteams/interop.py`, `agentteams/canonical.py`, `#697`, PR #887):** Added `project_rel_source_dir()` so `export_to_cai()` and `materialize_canonical()` store project-relative `source_dir` (never leaking local machine home paths into hubs, `<render>/canonical/team.cai.json`, or packaged team zips), while `run_interop()` passes the resolved `source_dir` `Path` to WASM projection-notice checks.
- **One-step operator gate wiring (`agentteams/frameworks/_claude_wiring_check.py`, `agentteams/cli/parser.py`, `agentteams/cli/app.py`, `#563`, PR #887):** Added operator-only `agentteams --enable-gate` (refused inside agent sessions with exit `2`) to idempotently merge only the `hooks.PreToolUse` constitutional-gate entry from `.claude/settings.hooks.example.json` into `.claude/settings.json` and write `.claude/hooks/agentteams-python` with its `agentteams-managed` `.gitignore` rule.
- **vulnscan Ubuntu 26.04 codename & SSH-255 host retries (`agentteams/vulnscan/runtimes.py`, `agentteams/vulnscan/infra_retry.py`, `agentteams/vulnscan/daily.py`, `agentteams/vulnscan/__main__.py`, `#585`, PR #889):** Added `"resolute": "26.04"` to `OS_CODENAMES["ubuntu"]` (A3), recorded SSH exit 255 hosts in `summary.json` (`retryable_hosts`), and added `daily --retry-hosts` with `ssh -G` + TCP reachability gating, bounded per-host daily retry counts (`host-retry.json`), summary archive/merge, and end-of-day unaudited host listings (A4).
- **Red-team probe baseline (`references/redteam-probe-baseline.json`, `#50`, PR #890):** Accepted verified `[F-5]` evidence-drift baseline for probes `C0`, `C1`, `D1`, `E1`, and `E4` (`0` measured exploits, `362/362` integrity modules matching).
- **`wasmtime` runtime pin update (`agentteams/data/wasm_runtime_pins.json`, `#571`, PR #891):** Re-pinned `wasmtime` from `36.0.20` to `36.0.24` (S-10 cooldown cleared `2026-12-18`; fixes `GHSA-fc7q-w4mv-833p`, `GHSA-gwgc-gc57-mv5f`, `GHSA-w2v8-7333-jx5p`, `GHSA-5465-gf7f-ghgp`) with refreshed `references/enforcement-integrity.json`.

## [1.7.15] - 2026-12-29
### Added (Bus Lifecycle Governance, Pointer/Worktree Hardening, Block-List Merge, Build Provenance & Doctor Health)

- **G1 — Non-lossy `is_ack_reply` lifecycle (`agentteams/_coord_lifecycle.py`, `agentteams/_coord_notify.py`, `agentteams/_coord_dispatch.py`, `agentteams/coord.py`, `agentteams/coord_daemon.py`, `agentteams/mcp_servers/coord.py`):**
  - Renamed `is_unsigned_ack_reply_envelope` to `is_non_directive_ack_reply_envelope` (retaining alias).
  - Preserved substantive `is_ack_reply` results while auto-archiving Gate-1 `ML-DSA-87`-verified boilerplate `closed` receipts and TTL-aged `closed` receipts (`>= 24h`), added `.hook-seen-acks.json` turn suppression for seen `closed` acks, and added `coord_ack_replies` batch archive tool.
- **G2 & G3 — Live-LS probing, canonical `team-projects.json`, provisional discovery & provisioning defaults (`agentteams/_coord_team_projects.py`, `agentteams/_coord_runtime.py`, `agentteams/cli/coord_provision.py`, `agentteams/feature_catalog.py`):**
  - Consolidated `team-projects.json` at `~/.agentteams/team-projects.json` (`flock`, `O_NOFOLLOW`, `0600` atomic write) with one-time migration and fail-closed `1:1` workspace-storage provisional discovery.
  - Enforced Connect-RPC HTTP status distinction (`401`/`403` rejected when paired `csrf_token` supplied) and unconditional `new_addr` probe on cold/dead state in `publish_agy_runtime` / `record_active_session`.
  - Defaulted `coordination_protocol.queue_mode` to `"maildir"` and enabled coord auto-enrollment on `--update --merge`.
- **G4 — Governed deliverable/worktree pointers, surface-aware directive ledger & Mode 2B deferral (`agentteams/mcp_servers/_coord_pointer.py`, `agentteams/_coord_mode2b_supervisor.py`, `agentteams/cli/_directive_paths.py`, `agentteams/_coord_dispatch.py`, `agentteams/_coord_auto_spawn.py`):**
  - Expanded pointer allowlist to `reports/`, `plans/`, `docs/`, `fleet/runs/` (`.md`, `.csv`, `.json`, `.txt`, `.bib`) with `O_NOFOLLOW` linked-worktree resolution, nested `.git` exclusion, Rule S-1/S-8 scans outside handoff directories, and non-directive `pointer-not-found` Mode 2B deferral.
  - Added fail-closed monotonic `management-directives.log.csv` union (`max(uses)` / `min(max_uses)`) and surface roster resolution.
- **G5 — `coord_claim` thread affinity, `exclude_directives` & `coord wait` single-waiter lock (`agentteams/_coord_lifecycle.py`, `agentteams/mcp_servers/coord.py`, `agentteams/coord.py`):**
  - Enforced `_coord_threads` active-thread affinity on unfiltered `coord_claim`, added `exclude_ack_replies`/`exclude_directives`/`steal_unowned` and `--exclude-directives` server enforcement, defaulted `coord wait --bus-dir` to `~/.agentteams/bus` when `--team` is set, and added single-waiter `0600` `O_NOFOLLOW` lock.
- **G6a & G7 — Portable CLI hooks, build provenance, `coord` doctor check & CI sync (`agentteams/_build_meta.py`, `agentteams/_doctor_coord.py`, `agentteams/cli/enable_coord.py`, `agentteams/cli/app.py`, `agentteams/source_provenance.py`, `agentteams/local_ci.py`, `docs_src/explorer-features.json`):**
  - Added `agentteams coord` subcommand dispatch, portable `agentteams coord hook-check` hook commands, `--allow-peer-pointers` default-on on `--enable-coord`, `Edit(...)`/`Read(...)` deny rules, wheel/sdist build metadata injection (`_build_meta`), doctor coord & toolchain lock drift diagnostics, and automatic `explorer_sync --check` in `local_ci`.
- **G6b — YAML block-list capability parsing & Antigravity bridge guidance (`agentteams/front_matter_merge.py`, `agentteams/frameworks/antigravity.py`):**
  - Added strict YAML block-list (`- item`) parsing to `_parse_capability_list` and fail-closed unparseable capability reporting in `_merge_front_matter` so Antigravity/Goose/Codex `tools:` blocks are checked accurately during `--update --merge`.
  - Qualified Antigravity `bridge_rule` `ask_question` guidance to reflect fresh generation vs `--reconcile-front-matter --reconcile-apply` adoption.
## [1.7.14] - 2026-12-29

### Added (Phase 2 Opt-In Layer-1 X-Discourse Feature Switch)

- **Opt-in Layer-1 X-discourse scaffolding (`agentteams/_x_discourse.py`, `agentteams/output_plan.py`, `agentteams/analyze.py`, `agentteams/cli/parser.py`, `agentteams/feature_catalog.py`):**
  - Added `--x-discourse` CLI flag and `brief.json` `x_discourse` opt-in switch (default `false` so unrelated repositories never receive X-discourse files unless opted in).
  - Safely emits `references/x-discourse-extraction.reference.md`, the `x-discourse-sweep` skill, static integrity-pinned `scripts/grok_x_worker.py`, `bus/wave1-request.json`, and `requirements-xsearch.txt` without overwriting existing user-edited wave requests or config.
  - Updated `project-description.schema.json`, `agentteams.1`, `docs_src/cli-reference.md`, `docs_src/api-reference/output-plan.md`, `docs_src/landing/api-cli-index.json`, and expanded `tests/test_x_discourse_templates.py`.

## [1.7.13] - 2026-12-29

### Added (Phase 1 X-Discourse Static Worker & Domain Templates)

- **Static, integrity-pinned confined X-discourse worker (`agentteams/data/x-discourse-worker.py`):**
  - Generalized non-agentic CLI (`tools=[{"type": "x_search"}]` only, zero shell/fs/code/HTTP tools, zero new base dependencies) reading validated `project_slug` (`^[a-z0-9][a-z0-9_-]{0,63}$`) and finite bounded `hard_cap_usd` (`0 < cap <= 100.0`) from `bus/xsearch.config.json`, plus optional `--denylist <file>`.
  - Enforces deterministic outbound IP scrubbing, atomic `bus/budget_ledger.json` spend bounds (finite non-negative validation before and after every call), C-4 Tier-6 inert framing (`content_authority="tier-6-inert"`, `non_citable_lead=True`), `$`-anchored status URLs, prompt-injection scanning across lead fields, scholarly metadata, and fetched HTML `<title>`s, SSRF-hardened Stage 0 `--verify-scholarly`, and zero-dependency offline `--self-test`.
- **Four X-discourse domain templates (`agentteams/templates/domain/`):**
  - `x-discourse-extraction.reference.template.md` (`TA-077`) and `x-discourse-sweep.skill.template.md` (`TA-078`) using single-brace `{PROJECT_NAME}` / `{PRIMARY_OUTPUT_DIR}` placeholders and fenced `AGENTTEAMS:BEGIN/END` sections.
  - `x-discourse-wave.request.template.json` (`operator_wave_signoff: false` fail-closed default) and `x-discourse-requirements.template.txt` (Rule S-10 isolated `.venv-xsearch/` pins with `--no-deps --only-binary=:all: --require-hashes` checklist).
  - Updated `agentteams/brief_schema.py::known_archetypes()` to exclude `.reference` and `.skill` templates, registered `TA-077`/`TA-078` in `agentteams/templates/template-chapter-audit.csv`, extended `tests/test_packaging_schemas.py` for wheel bundling, and added `tests/test_x_discourse_templates.py`.

### Fixed (Automated Message Bus Daemon Stability & IDE Development-Environment Defaults)

- **A1 — Daemon & router `HTTPException` resilience (`agentteams/coord_daemon.py`, `agentteams/_coord_router.py`):**
  - Caught `http.client.HTTPException` (`BadStatusLine`, `IncompleteRead`, `RemoteDisconnected`) in `coord_daemon._default_http_post`, `_coord_router.query_conversation_run_state`, and `_coord_router.rank_conversation_candidates`, returning `(0, ...)` / `(0, "")`.
  - Wrapped each `coord_daemon.main` poll tick in a top-level exception guard that logs a sanitized `poll-tick-error` and continues instead of crash-looping under `launchd` `KeepAlive`.
- **A2 — Connect-RPC health probe (`agentteams/_coord_runtime.py`):**
  - Switched `list_wakeup_endpoint_candidates` and `resolve_wakeup_endpoint` from raw TCP `_is_tcp_endpoint_reachable` to `probe_antigravity_ls_health` using each endpoint's own paired CSRF token, filtering out non-HTTP `agy --hub` TCP ports.
- **A3 — Per-port `0600` CSRF pairing & log redaction (`agentteams/_coord_runtime.py`, `agentteams/_coord_launchd.py`):**
  - Removed the global `ANTIGRAVITY_CSRF_TOKEN` fallback in `list_wakeup_endpoint_candidates` so unpaired secondary window ports receive `""` and fail closed (fixing both multi-window HTTP 401s and cross-port token leakage).
  - Persisted per-port `{ls_address: token}` mappings exclusively in `0600` `O_NOFOLLOW` `~/.agentteams/bus/.agy-runtime.json` written by the trusted Antigravity hook.
  - Hardened `_SECRET_REDACT_RE` in `_coord_launchd.py` to redact `x-antigravity-csrf-token` / `csrf_token` / `authorization` headers along with their values.
- **A4 — Gate-1/Gate-2 log backoff (`agentteams/coord_daemon.py`):**
  - Routed Gate-1 and Gate-2 failures through `error_backoff` keyed on `(team, msg_id, gate)` via `filter_loggable_daemon_items` (log once on first occurrence, then at most once per hour).
- **B1 — Reachability-gated Antigravity GUI handoff vs Mode 2B fallback (`agentteams/_coord_daemon_receiver.py`):**
  - Gated Antigravity GUI handoff on `probe_antigravity_ls_health` passing with each endpoint's own paired token AND a bound `project_id` in `team-projects.json`.
  - Preserved host-flag dominance (`--receiver-mode readonly-only`, `passive`, `off`), repo opt-outs, and the `write_policy == "orchestrator-only"` guard, while keeping non-directive peer messages passive in `new/` when GUI handoff is unavailable instead of spamming read-only `claude -p` failures.
- **B2 — Encryption default precedence (`agentteams/cli/coord_provision.py`, `agentteams/feature_catalog.py`):**
  - Resolved encryption mode precedence as `coord_receiver.encryption_mode` -> `coordination_protocol.encryption.mode` -> `"optional"` and aligned the catalog default for `coordination_protocol.encryption.mode` to `"optional"` (keeping `coordination_protocol.queue_mode` default at `"bilateral"` with `"maildir"` recommended).
- **C1 — VS Code native `.vscode/mcp.json` provisioning & Gate-4 confinement (`agentteams/cli/enable_coord.py`, `agentteams/_coord_receiver.py`):**
  - Extended `enable_coord_fleet` to merge a team-pinned `agentteams-coord-<team_id>` entry into `.vscode/mcp.json` using VS Code's native `"servers"` + `"type": "stdio"` schema, portable `"command": "agentteams"`, `--project "${workspaceFolder}"`, and `AGENTTEAMS_COORD_ALLOW_POINTERS=1` (preserving unrelated servers, never emitting `--multi-team`, passing `python -m agentteams.scan`).
  - Extended Gate-4 (`audit_runtime_confinement`) to audit `.vscode/mcp.json` for single-team pinning and absence of `--multi-team`.

## [1.7.12] - 2026-12-28

### Added (Google Antigravity Interactive Picker Tool & Gemini/Antigravity Docs)

- **Google Antigravity `ask_question` interactive picker binding (`agentteams/capability_map.py`, `agentteams/frameworks/antigravity.py`, `agentteams/interop_grant_check.py`):**
  - Verified and added `ANTIGRAVITY_PICKER_TOOL = "ask_question"` (`BuiltinTools.ASK_QUESTION`, opt-in / omitted from `BuiltinTools.default()`) to `ANTIGRAVITY_KNOWN_TOOLS`, keeping `ANTIGRAVITY_READ_ONLY_TOOLS` strictly read-only (`read_file`, `list_resources`) and `validate_antigravity_tools()` fail-closed.
  - Emitted `ask_question` in `AntigravityAdapter.render_agent_file()` exclusively on `orchestrator` (`mainAgent: true`), never on `subagent: true` roles, and documented Workflow 12 single-funnel and C-2/C-3/C-4/C-5 guardrails in `.agents/rules/agentteams-antigravity-runtime.md` and `.agents/rules/agentteams-orchestrator-bridge.md` while keeping shared `AGENTS.md` within the `23,713 B` baseline.
  - Hardened `interop_grant_check.projected_grant("antigravity", ...)` via `antigravity_declared_tools()` to fail closed on unmapped Antigravity tools on subagents while permitting `ask_question` strictly for `orchestrator` on `antigravity`.
- **Operator Decision Query reference, onboarding alignment & Gemini/Antigravity docs (`agentteams/templates/universal/operator-decision.reference.template.md`, `agentteams/onboard.py`, `docs_src/antigravity-privileges.md`, `mkdocs.yml`):**
  - Added the verified Google Antigravity (Gemini) `ask_question` row to §2 of `operator-decision.reference.template.md`, aligned `onboard.py` and `.github/skills/agentteams-onboard/SKILL.md` (`ask_question` in Google Antigravity, `AskUserQuestion` in Claude Code), added `docs_src/antigravity-privileges.md`, updated `working-with-your-generated-team-guide.md`, `getting-started.md`, `api-reference/convert.md`, `api-reference/capability-map.md`, and refreshed `docs_src/landing/api-cli-index.json`.

## [1.7.11] - 2026-12-24

### Added (Obsidian Signal Explorer Sub-Navigation Tabs & `#sec-bus-decrypt` Guide)

- **Sticky per-section sub-navigation tabs across all 10 Explorer views (`docs_src/landing/index.html`, `docs_src/landing/controller.mjs`, `tests/test_landing_index.py`):**
  - Added `.view-subnav` / `.subnav-tabs` (`role="tablist"`) pinned directly beneath `.topbar` across all 10 `.view` pages (`view-overview`, `view-start`, `view-topology`, `view-wasm`, `view-labs`, `view-ci`, `view-bus`, `view-governance`, `view-api`, `view-docs`) with stable `#sec-<view>-<slug>` anchors, dynamic `--topbar-h` / `--subnav-h` `scroll-margin-top` offsets, `IntersectionObserver` scroll-spy (`aria-current="location"`), smooth-scroll navigation, and WCAG 2.2 AA `ArrowLeft` / `ArrowRight` / `Home` / `End` keyboard support.
- **Integrated Encrypted Message Content Access Guide (`#sec-bus-decrypt`) in `view-bus` (`docs_src/landing/index.html`, `docs_src/landing/runtime.mjs`, `docs_src/landing/controller.mjs`):**
  - Added `#sec-bus-decrypt` immediately after `#sec-bus-workflows` and before `.ceiling-banner` / `.action-group-docs` (with `#/bus/decrypt` deep-linking), featuring a Sealed-vs-Decrypted v2 envelope inspector (`ML-KEM-1024 + AES-256-GCM + ML-DSA-87`), 4-card access paths grid, interactive Command Builder with live `NON-DESTRUCTIVE` / `MUTATES QUEUE` safety pill and copy toast, and a DOM-safe zero-`innerHTML` filterable Troubleshooting Matrix.

### Added (Bounded Bus Governance, Fail-Closed Verdicts & Adversarial Calibration)

- **Reusable `message_bus` governance primitives (`agentteams/message_bus.py`, `agentteams/_coord_crypto.py`, `agentteams/_coord_mode2b_supervisor.py`):**
  - Added `TopologyPolicy` (`allowed_edges` validated `(sender, recipient)` pairs, `hub_and_spoke`, `all_to_all` without self-edges, `allows`, `digest`), `BusLimits` (`max_body_bytes`, `max_messages_per_turn`, `max_messages_per_run`, `max_pending_per_endpoint`, `to_dict`, `digest`) + `BusLimitError(PermissionError)`, `TickBarrier` (`tick`, `advance()`) + atomic `MessageBus.drain_inbox(endpoint)`, `MessageBus.export_messages()`, and `frame_untrusted` backed by shared `C4_INERT_NOTICE` in `_coord_crypto.py`.
  - Wrapped `MessageBus.endpoint()` whenever `topology`, `limits`, or `tick_barrier` is set — even under `AGENTIC_DEVELOPMENT` — and enforced `FeatureConflictError` for persistent-store or missing-barrier conflicts and fail-closed `BusLimitError` checks prior to store mutation.
- **Fail-closed `Verdict` enum (`agentteams/auto_governance.py`):**
  - Added `Verdict(str, Enum)` (`PASS`, `REVISE`, `CHALLENGE`, `SECURITY_HALT`, `FORMAT_ERROR`, `INFRA_TRUNCATED`) with `blocks_execution`, `is_halt`, fail-closed `Verdict.parse(...)`, and explicit `__all__`.
- **Adversarial calibration (`agentteams/templates/universal/adversarial.template.md`):**
  - Added the intermediate-regression boundary rule under `## Rules` plus `Severity: HIGH | MEDIUM | LOW` and `Evidence: [...]` fields in `CHALLENGED PRESUPPOSITIONS` and updated `examples/*/expected/adversarial.agent.md`.

## [1.7.10] - 2026-12-23

### Added (Sandboxed `secure-auto` Write Policy, Deterministic `@security` Gate & Frozen Team Spec — Track M2)

- **Sandboxed `secure-auto` policy (`agentteams/write_policy.py`, `agentteams/schemas/project-description.schema.json`, `agentteams/schemas/team-manifest.schema.json`, `agentteams/audit.py`, `agentteams/audit_agent_contract.py`, `agentteams/cli/render_pipeline.py`, `agentteams/feature_catalog.py`):**
  - Added `WritePrivilegePolicy`, `SECURE_SANDBOXES` (`{"wasm", "endojs"}`), and `GOVERNANCE_READ_ONLY_SLUGS` shared directly with `AR_WRITE_POLICY`.
  - Briefs with `write_policy` unset or `"default"` resolve to `None` (`v1.7.9` byte-identical compatibility); unconfined `runtime_sandbox="none"` raises `PermissionError` when enabling `secure_auto=True` or `orchestrator_only_writes=False`; rendered `write_policy: "secure-auto"` is strictly restricted to `--framework wasm` (refusing host surfaces even when `wasm_sandbox.enabled` is true unless scoped out via `write_policy_frameworks: ["wasm"]`); library-only `"endojs"` is excluded from JSON brief schemas while `write_policy`/`write_privilege_policy` conflicts fail closed (`ValueError`).
  - Under `--framework wasm` `secure-auto`, producers keep `/scratch` write tools without `orchestrator-only` proposal-queue indirection, `GOVERNANCE_READ_ONLY_SLUGS` are narrowed and audited strictly at `READ_ONLY_TOKENS`, and `application-tester` is capped at `READ_ONLY_TOKENS | {"execute"}`.
- **Zero-token `@security` gate & frozen team spec (`agentteams/auto_governance.py`, `agentteams/frozen_team_spec.py`, `agentteams/integrity.py`):**
  - Added stdlib-only `DeterministicSecurityGate` (reusing `agentteams/frameworks/_control_plane_protect.py`, rejecting NUL/`..`/symlink/`casefold` escapes, POLA predicates, reversal cycles, and `1..sub_plan_max_steps` overflow), `should_trigger_revision` + `evaluate_subplan_with_single_revision` (C-2 `HALT` finality, mandatory post-revision gate check, 1-pass revision cap aborting with `0` actions on second failure), C-4 `frame_peer_inbox` (C0 strip + UTF-8 truncation before XML escaping `&`, `<`, `>`, `"`, `'`), and `drain_tick_inbox`.
  - Added stdlib-only `compile_frozen_team_spec` / `verify_frozen_team_spec` and registered both `auto_governance.py` and `frozen_team_spec.py` in `integrity.ENFORCEMENT_MODULES` (ready for operator `--write-integrity-manifest`).

### Added (Field-Hardened Application Tester G1–G12 & Lazy-Playwright Harness)

- **Field-hardened `application-tester` runtime & guardrails (`agentteams/app_tester_runner.py`, `agentteams/_application_tester.py`, `agentteams/_application_tester_contracts.py`, `agentteams/templates/domain/application-tester.template.md`, `agentteams/templates/universal/application-tester-contracts.reference.template.md`, `agentteams/output_plan.py`, `agentteams/schemas/project-description.schema.json`, `agentteams/templates/universal/orchestrator.template.md`, `agentteams/templates/universal/orchestrator-workflows.reference.template.md`):**
  - Added stdlib-only lazy-Playwright runtime harness `python -m agentteams.app_tester_runner` supporting `--mode explore` and `--mode monitor` (`G10`) while keeping base `agentteams` installs dependency-free (`BLOCKED`/`INCONCLUSIVE` when Playwright/Chromium is unavailable).
  - Enforced phase-aware bounded hosted-IdP `auth` (`G1`: `idp_origins`, `idp_form_actions`, `auth_max_posts`, `auth_timeout_s`, `auth_max_sessions`, 1 OTP attempt per session), navigation vs. `api_origins` subrequest split (`G2`), pre-mutation `ignore_paths` beacon classification (`G3`), listener attachment before initial `page.goto()` and `min_data_calls` / `EMPTY_COVERAGE` gating (`G4`), deterministic pairwise/exhaustive/explicit path matrix selection (`G5`), Rule S-8 address-family environment probing (`G6`), observed DOM `privilege_markers` / `PERSONA_MISMATCH` (`G7`), reference-only `test_identities` + OS keychain RFC 6238 TOTP generation (`G8`), `server_correlation.json` skew/window verification (`G9`), replay/`FLAKY` vs. `REPRODUCIBLE` verdict lattice (`G11`), and `staff_ui_visible`/`tenant` run-report tags plus `available_workflows` (`v=21`) / `workflow_procedures` (`v=4`) rollback-output guardrail (`G12`).
  - Added conditional Tier-4 contracts reference `references/application-tester-contracts.reference.md` and render-time `APP_TESTER_MONITOR_SECTION` injection across all 7 surfaces (`<= 22,000` chars) with zero impact on `v1.7.9` non-opt-in briefs.

### Added (Obsidian Signal Explorer Hierarchy, Workflows & Getting Started)

- **Obsidian Signal Explorer (`docs_src/landing/index.html`, `docs_src/landing/runtime.mjs`, `docs_src/landing/controller.mjs`, `docs_src/landing/workflow-graph-demo.html`, `docs_src/landing/workflow-graph-preview.png`, `docs_src/landing/guides/`, `agentteams/comm_graph/comm_graph_template.html`):**
  - Added `#sec-bus-hierarchy`: Graph A single-hop `@repo-liaison` & directive protocol and Graph B multi-tier sub-manager scaling with 9-role node parity, directional arrowheads, 6-stage flow stepper, 9 prototypical `88×30` role mini-graphs inside `HIERARCHY ROLES & AUTHORITY CONTROLS` plus expanded `340×76` inspector wiring motifs, and live zero-shift bidirectional hover/focus/click highlighting.
  - Added `#sec-bus-workflows`: live interactive `agentteams.comm_graph` embed (2 synthetic sessions) isolated in `<iframe sandbox="allow-scripts">` (no `allow-same-origin`), `92vw × 88vh` overlay preview, and synthetic `workflow-graph-preview.png`.
  - Added top-level `Getting Started` (`#/start`) tab with VS Code, Posit Positron, Android Studio, Google Antigravity, and CLI setup picker plus 2-page US Letter PDF/HTML guides (`agentteams-startup-guide.pdf`, `agentteams-editor-setup-guide.pdf`).

### Fixed (`agentteams/explorer_sync.py`)

- **Recursive landing asset exposure scan (`agentteams/explorer_sync.py`):** switched `check_explorer_feature_sync()` from `iterdir()` to `rglob("*")` (skipping symlinks and non-files) so nested `docs_src/landing/**` guides and assets are included in public-exposure scans.

## [1.7.9] - 2026-12-23

### Added (Opt-In Playwright Application Tester / Debugger Agent Template — M4)

- **Opt-in `application-tester` specialist archetype (`agentteams/templates/domain/application-tester.template.md`, `agentteams/_application_tester.py`, `agentteams/analyze.py`, `agentteams/schemas/project-description.schema.json`, `agentteams/feature_catalog.py`, `agentteams/manifest_format.py`, `agentteams/audit.py`, `agentteams/audit_agent_contract.py`, `agentteams/graph.py`, `agentteams/graph_inputs.py`, `tests/test_application_tester_template.py`):**
  - Added optional `application_tester` (`boolean | object`, default `false`) in `brief.json` schema and `FEATURE_CATALOG` so non-UI/CLI/ETL repositories emit zero unused scaffolding while UI repositories opt in across all 7 surfaces (`.github/agents/`, `.claude/agents/`, `.agents/`, `.codex/agents/`, `.goose/recipes/`, `.grok/agents/`, `.agents/agents/`).
  - Enforced strict C-3 read-only capability bounds (`tools: ['read', 'search', 'execute']`, no `edit`), C-4 content-is-data framing, no-fabricated-PASS `INCONCLUSIVE` capping, standardized JSON contracts (`capability_check.json`, `harness_parity.json`, `retention_audit.json`), crawl/same-origin/SSRF/GET-denylist/mutation/header-redaction guards, `{MANUAL:APP_TESTER_BASE_URL}` / `{MANUAL:APP_TESTER_MANIFEST_PATH}` slots, and pure-unit + `@pytest.mark.browser` smoke tests.

### Added & Fixed (VisualKnowledge Cascade Remediation — U1–U6)

- **VisualKnowledge cascade remediation U1–U6 (`agentteams/frameworks/_agents_md_ownership.py`, `agentteams/_agents_md_reference_projection.py`, `agentteams/rules_projection.py`, `agentteams/frameworks/structural_merge.py`, `agentteams/cli/all_surfaces_switch.py`, `agentteams/ingest.py`, `agentteams/analyze_tools.py`, `agentteams/analyze.py`, `agentteams/feature_catalog.py`, `agentteams/schemas/project-description.schema.json`):**
  - **U1 (`--framework agents-md` safe adoption):** adopts legacy or cross-surface fenced root `AGENTS.md` files carrying agentteams template fences while preserving user text outside fences and leaving hand-written or pointer-only files untouched.
  - **U2 (extended Codex reference-mode projection):** projects `## Project Constitutional Rules (extensions)`, `## Project Layout`, and project-local fenced blocks into hash-checked `PROJECTED-SECTION` reference blocks when `AGENTS.md` exceeds Codex's `32,768 B` budget.
  - **U3 (Antigravity `24,000 B` governance budget reordering):** automatically reorders merged `AGENTS.md` governance fences via `agents_md_order.reorder` + `verify_reorder` during `--update --merge` so constitutional rules sit within Antigravity's first `24,000 B`.
  - **U4 (`reference_tools` brief scoping):** adds optional `reference_tools` (`exclude`, `include_only`, `declared_only`, `exclude_manifests`) in `brief.json` and `feature_catalog.py` so backend-only repos can suppress irrelevant `ref-*.md` tool references.
  - **U5 & U6 (`--doctor` surface-drift FAIL escalation & multi-surface parity):** escalates diverging `agentteams_version` across installed surfaces to a `--doctor` `FAIL` (keeping all-unknown advisory) and verifies `auto_merge_on_green_ci: false` and byte-identical `.claude/CLAUDE.md` / `.github/copilot-instructions.md` parity across all 7 surfaces.

### Added (Existing-Agent Discovery, Multi-LS GUI Routing & Mode 2B Pointer Verification)

- **Existing-agent discovery, multi-LS GUI routing & Mode 2B pointer verification (#855, `agentteams/_coord_daemon_receiver.py`, `agentteams/_coord_router.py`, `agentteams/_coord_receiver.py`, `agentteams/_coord_identity.py`, `agentteams/_coord_mode2b_supervisor.py`, `agentteams/mcp_servers/_coord_pointer.py`, `agentteams/mcp_servers/_coord_tools.py`, `agentteams/mcp_servers/coord.py`):**
  - **R1 (`operator_gated_gui_handoff`):** honors `selected_mode == "operator_gated_gui_handoff"` for `orchestrator-only` repos with verified `project_id` while preserving C-3 non-widening (`plan-only` lock) and limiting fail-closed Mode 2B fallback strictly to missing `project_id` or unreachable LS endpoints (`http_status == 0`).
  - **R2 (multi-LS discovery & loop-breaker):** queries all deduplicated LS endpoints filtered by verified `projectId`, defers busy orchestrators (`score == 2`), serializes active handoffs by `project_id` and `thread_key`, and persists bounded retry state (`handoff-attempts.json`, `MAX_HANDOFF_ATTEMPTS = 3`).
  - **R3 (hardened `active-sessions.json` & `coord_list_sessions`):** drops `workspace_root` OPSEC leakage via closed-allowlist `upsert_active_session` heartbeats and exposes read-only `coord_list_sessions` MCP discovery (`content_authority: "tier-6-inert"`).
  - **R4 (supervisor-brokered Mode 2B pointer verification):** extracts shared `O_NOFOLLOW` `dir_fd` pointer verification (`_coord_pointer.py`) with SHA-256, allowlisted handoff subdirs, size/UTF-8/Rule S-1 secret checks, and `[C-4 INERT POINTER ARTIFACT — Tier 6]` framing.

### Added (Communications Graph & Dashboard Workflow Overlay)

- **Layer 1 `agentteams.comm_graph` package & Fleet Queue Dashboard Workflow Conversations Overlay (#854, `agentteams/comm_graph/`, `agentteams/_coord_dashboard_workflows.py`, `agentteams/_coord_dashboard_workflows_ui.py`, `agentteams/coord_dashboard.py`):** added the offline, zero-CDN, OPSEC-gated `agent-comm-graph/v1` viewer package (`validate_dataset`, `render_viewer_html`, HTML-escaped DOM against Tier-6 XSS, 3-step `Esc` cascade, template-shell-scoped external URL check allowing plain-text `https://` links in message prose) and integrated hardened workflow conversation routes (`/api/workflows` with `has_graph`, `/api/workflows/graph`, `/workflows/view` with clean `500` error fallback), per-repo pills, disabled `View Graph` state when unavailable, clickable ascending/descending column sorting (`aria-sort`), right-click non-null column filter context menus, and sandboxed iframe overlay into `agentteams --coord-dashboard` with all 12 security/adversarial/UX mitigations and Playwright E2E coverage.

## [1.7.8] - 2026-12-21

### Added & Fixed (Zero-Missed-Messages Standard Protocol)

- **`coord wait` watermark & timestamp filtering (`agentteams/_coord_dispatch.py`, `agentteams/_coord_fleet.py`, `agentteams/coord.py`):** added `--ignore-existing` and `--after-ts <ISO8601>` to `wait_for_change()` / `python -m agentteams.coord wait` so reactive listeners ignore older envelopes still in `new/` and wake strictly on newly arriving messages (keeping default behavior backward-compatible).
- **Mandatory Zero-Missed-Messages reactive listener protocol (`agentteams/templates/universal/orchestrator.template.md`, `agentteams/templates/universal/cross-agent-coordination.reference.template.md`, `agentteams/cli/enable_coord.py`, `docs_src/cross-repository-coordination-guide.md`):** standardized draining/acking processed `new/` messages, launching a background `python3 -m agentteams.coord wait --bus-dir ~/.agentteams/bus --team <self_team> --ignore-existing --timeout 600 --poll-interval 2` whenever awaiting peer replies, and re-arming until terminal status.
- **Default `ML-DSA-87` signing across all outbound send paths (`agentteams/_coord_busdb_backend.py`, `agentteams/_coord_crypto.py`, `agentteams/_coord_keyring.py`, `agentteams/coord.py`, `agentteams/mcp_servers/coord.py`, `agentteams/_coord_runtime.py`, `agentteams/coord_daemon.py`):** fixed `_coord_busdb_backend.py` to call `_coord_crypto._should_default_sign()`, added `sender_has_signing_key()` / `resolve_outbound_encryption_mode()`, and defaulted all CLI, MCP, outbox-drain, and daemon outbound sends to `optional` (`ML-DSA-87` signed) whenever the sender holds `sig-mldsa87.priv.key` (requiring `--allow-unsigned-insecure` to emit unsigned envelopes).
- **macOS `launchd` `WorkingDirectory=/tmp` default (`agentteams/_coord_launchd.py`):** `generate_launchd_plist()` now emits `<key>WorkingDirectory</key><string>/tmp</string>` by default so `coord_daemon` avoids `cwd=/` `pipx-inside-cwd` trust rejections on `management-hmac.key`.

## [1.7.7] - 2026-12-21

### Added (Default-On Automated Bus, Guided Onramp, Feature Catalog, H1–H4 & Message Bus Explorer Sync)

- **Default-on automated coordination, feature catalog & guided onramp (`agentteams/cli/coord_provision.py`, `agentteams/feature_catalog.py`, `agentteams/onboard.py`, `.github/skills/agentteams-onboard/SKILL.md`):** enabled `auto_enable_coord` by default (opt-out `--no-coord`), added `--list-features [--json]` / `--list-features-group` with 100% schema coverage gate and `operator_only` markers, and added `--onboard` + multi-surface `agentteams-onboard` skill.
- **H1–H4 daemon reliability, Antigravity MCP key namespacing & Mode 2B default (`agentteams/_coord_runtime.py`, `agentteams/_coord_launchd.py`, `agentteams/_coord_daemon_receiver.py`, `agentteams/_coord_receiver.py`, `agentteams/_coord_mode2b.py`, `agentteams/cli/enable_coord.py`):** added loopback validation, fast ConnectRPC health probe, Rule S-1 daemon log allowlist, namespaced `agentteams-coord-<team_id>` Antigravity MCP keys with Gate 4 team-pinning, and Option 1 Mode 2B default with headless read-only/proposal routing and non-interactive bus-only prompts.
- **Message Bus landing tab & `--check-docs-sync` (`agentteams/explorer_sync.py`, `agentteams/cli/app.py`, `agentteams/cli/parser.py`, `docs_src/landing/`, `docs_src/api-reference/explorer-sync.md`):**
  added the Message Bus tab to the interactive landing Explorer, added `explorer_sync` (`ExplorerSyncReport.as_dict`, `main`) and the `--check-docs-sync` CLI flag, refreshed `agentteams.1`, `docs_src/landing/api-cli-index.json`, `docs_src/explorer-features.json`, and `references/architecture-graph.md`, and forward-merged `v1.7.6`.

### Fixed (v1.7.7 H5 — Supervisor-Brokered Mode 2B Execution, Lease Deduplication & CWE-918 Loopback Proxy)

- **Supervisor-brokered Mode 2B lifecycle & `flock` lease deduplication (`agentteams/_coord_mode2b_supervisor.py`, `agentteams/_coord_daemon_receiver.py`, `agentteams/_coord_launchd.py`):** replaced fire-and-forget Mode 2B spawns with a detached supervisor holding per-team (`.mode2b.lock`) and global concurrency (`.mode2b-slot-N.lock`) `flock` locks from before atomic `new/` → `cur/` claim through final `ack`/`nack`, supervisor-side E2EE decryption outside the OS sandbox, `stdin`-only Tier-6 payload delivery (zero `$TMPDIR` envelope files), `os.killpg` timeout cleanup, orphan worktree pruning, `verify_mode2b_trust_root_diff`, Rule S-1/S-8 stdout scanning with `[untrusted_worker_output]` framing and supervisor-pinned signed `ML-DSA-87` replies, and sanitized `mode2b-error` logging + `nack` backoff (never falling through to GUI `CreateConversation`).
- **Unconditional `deny_network=True` & CWE-918 loopback `CONNECT` allowlist proxy (`agentteams/_coord_worker_sandbox.py`):** added `mode2b_egress_proxy()`, `resolve_mode2b_egress_hosts()`, `is_blocked_egress_ip()`, and `mode2b_sandbox_context()` enforcing port-443-only LLM API egress with DNS resolution blocking RFC-1918, loopback, link-local, and cloud-metadata (`169.254.169.254`) IPs (`allow_loopback_port=None` for offline `wasm`, fail-closed on sandbox/proxy errors).

### Fixed (coord dashboard CI counter & viewer: unified Local + GitHub Actions tracking)

- **Unified Local + GitHub Actions CI counter and modal viewer** (`agentteams/_coord_dashboard_ci.py`, `agentteams/coord_dashboard.py`):
  added a cached, non-blocking GitHub Actions poller (`gh api repos/<owner>/<repo>/actions/runs?per_page=12`, 25 s TTL,
  `AGENTTEAMS_DASHBOARD_CLOUD_CI=0` opt-out) and repo-metadata cache so `# CIs Executing` and the CI modal accurately count
  and display both live local CI runs and active/recent GitHub Actions workflows with direct run links.
- **Dashboard header totals & Active-filter alignment** (`agentteams/coord_dashboard.py`): displayed `CI: N` in `hdrTotals`
  when CIs are executing and included `ci_executing > 0` in `data-active` so "Active queues only" no longer hides repos
  with active CIs.
- **Local CI active-state pending container checks** (`agentteams/local_ci.py`): included configured `container.*` checks in
  `pending_names` during host checks so active modal progress and ETAs reflect the full run.

## [1.7.6] - 2026-12-21

### Fixed (Immutable Release Tag Superseding Mis-Pointed `v1.7.5`)

- **Immutable release tag for `1.7.5` changes:** Tag `v1.7.5` was accidentally cut on `c91554f0` (`v1.7.4`) prior to PR #848 merging, and repository tag-protection rules (`GH013`) properly enforce tag immutability. `v1.7.6` is the immutable SSH-signed release tag shipping all F1–F3, live-soak A–C, G1–G5, and G3b changes listed under `1.7.5` below.

## [1.7.5] - 2026-12-21

### Added & Fixed (Safe Cross-Repository Auto-Reception Wiring, Full-Automation Fixes & G3b Project-ID Guard — F1–F3, A–C, G1–G5, G3b)

- **F1–F3 Wiring (`agentteams/_coord_bus.py`, `agentteams/_coord_daemon_receiver.py`, `agentteams/_coord_runtime.py`, `agentteams/_ssl_context.py`, `agentteams/coord_daemon.py`):** Enabled default `ML-DSA-87` detached signing when team keys exist, wired the D2/D3/Mode 2B receiver sweep into `coord_daemon.poll_once()` and `generate_launchd_plist()` / `inspect_launchd_plist()`, extracted `_coord_daemon_receiver.py`, and added macOS SSL trust-store fallback in `_ssl_context.py`.
- **Live-Soak Hardening A–C (`agentteams/_coord_runtime.py`, `agentteams/_coord_daemon_receiver.py`):** Added freshest reachable `ls_address` candidate probing with retry (`list_wakeup_endpoint_candidates()`), eliminated head-of-line blocking across `new/` envelopes during receiver sweeps, and improved handoff-error logging.
- **G1–G4 Full-Automation Fixes (`agentteams/_coord_runtime.py`, `agentteams/_coord_receiver.py`, `agentteams/cli/enable_coord.py`, `agentteams/coord.py`, `agentteams/coord_agy_hook.py`, `agentteams/mcp_servers/coord.py`):** Added zero-touch Gate 3 `upsert_verified_team_project()`, Antigravity `.agents/mcp_config.json` auto-creation in `--enable-coord` (suppressible via `--no-antigravity`), rostered-manager `is_rostered_manager()` feature-branch execution mode on non-`orchestrator-only` repos, and non-double-charged Gate 6 retry accounting.
- **G5 Multi-Turn Idle-Thread Continuation (`agentteams/_coord_router.py`, `agentteams/_coord_receiver.py`, `agentteams/_coord_daemon_receiver.py`):** Added `query_conversation_run_state()` (`ConversationService/GetConversation`) so newer messages on an active thread whose conversation is `RUN_STATE_IDLE` (or 404) spawn a continuation handoff and refresh `active-threads.json`, while `RUN_STATE_RUNNING` / `RUN_STATE_CANCELLING` and duplicate `initial_msg_id` skip cleanly.
- **G3b CWD Containment & Unique `project_id` Guard (`agentteams/_coord_runtime.py`, `agentteams/_coord_receiver.py`):** Hardened `upsert_verified_team_project()` to fail closed unless `teams.json` exists with a matching `workspace_root`, `Path.cwd().resolve()` is equal to or inside `teams.json[team].resolve()`, and `project_id` is not already owned by another team; hardened `_lookup_verified_project_id()` to fail closed (`""`) if two teams share the same `project_id`.

## [1.7.4] - 2026-12-20

### Added (D1–D3C Safe Cross-Repository Reception, Valid-Agent Routing, 6-Gate Handoff & Framework-Agnostic Mode 2B)

- **D1/D2 Candidate Router & Gate 1 Crypto Pre-Filter (`agentteams/_coord_router.py`):** Added `rank_conversation_candidates()` (`active-threads.json` fresh-heartbeat dedup + `projectId`-filtered `ListConversations` ranking), unconditionally fail-closed `verify_gate1_crypto_auth()` (canonical `teams.json` peer + verified `ML-DSA-87` signature or verified signed directive), and D3C `resolve_receiver_policy()` (dual-option `mode2b_sandboxed_branch_worker` default + `operator_gated_gui_handoff`, C-3 non-widening relative to host daemon policy, independent `false`/`false` passive Mode 1 kill switches, and automatic `write_policy == "orchestrator-only"` refusal of direct Mode 2B writes).
- **D2 Sandboxed Receiver & D3 6-Gate `operator-gated-handoff` (`agentteams/_coord_receiver.py`):** Added zero-file-read non-directive Receiver argv (`--tools ""`), strict Receiver JSON schema validation, 6 deterministic fail-closed supervisor gates (`evaluate_d3_gates()` including `team-projects.json` `projectId` anchoring, target-runtime confinement audit refusing global `--multi-team` in `~/.gemini/config/mcp_config.json`, regex-validated C-4-static prompt, atomic `handoff_pending` lease transfer with 120s TTL, and per-sender rate + `lineage_depth` loop caps), and `execute_operator_gated_handoff()`.
- **D3B Framework-Agnostic Mode 2B Worker (`agentteams/_coord_mode2b.py`):** Added OS-kernel-confined (`_sandbox_profiles` Seatbelt / `bwrap`) feature-branch worktree runner across all allowlisted providers (`auto`, `claude`, `codex`, `goose`, `grok`, `copilot`, `wasm`) with total OS deny on keys/bus/siblings/trust roots and post-run `verify_mode2b_trust_root_diff()`.
- **Daemon CLI, Launchd Plist & Brief Schema (`coord_daemon.py`, `_coord_runtime.py`, `project-description.schema.json`):** Added `--receiver-mode {off,readonly-only,operator-gated-handoff}`, `--receiver-grace-seconds`, `--worker-provider`, and `coordination_protocol.receiver` schema properties.

## [1.7.3] - 2026-12-20

### Fixed (Surface-Aware Management Directive Roster & Ledger Resolution)

- **Resolve surface `authorized-managers.txt` and `management-directives.log.csv` under `--project <repo>` (`agentteams/cli/_directive_paths.py`, `agentteams/cli/management_directives.py`, `agentteams/_coord_dispatch.py`):** When `--project <repo>` points to a repository root without a top-level `references/authorized-managers.txt`, `--issue-directive`, `--verify-directives`, and `coord_daemon` / `_coord_dispatch.verify_handoff_authority()` now resolve the rendered surface directories (`.claude/agents`, `.github/agents`, `.goose/recipes`, `.codex/agents`, `.grok/agents`, `.agents/agents`, `.agentteams/canonical`), refuse symlinks, and fail closed if multiple surfaces hold conflicting rosters.

## [1.7.2] - 2026-12-20

### Security (Cross-Repository Message-Agent Sandboxing & Least-Privilege Confinement — Invariants I-1 & I-2, R1–R4)

- **R1 — Read-only `@repo-liaison` across all 6 surfaces (`agentteams/templates/universal/repo-liaison.template.md`, `orchestrator-workflows.reference.template.md`, `agentteams/rank_conformance.py`, `agentteams/frameworks/goose.py`, `agentteams/mcp_servers/_coord_tools.py`, `adjacent-repos.reference.template.md`, `retrospective-remediation.reference.template.md`):** Narrowed `@repo-liaison` to `tools: ['read', 'search']` (removing `edit`, `execute`, `agent` and removing `"repo-liaison"` from `PER_AGENT_OVERRIDES`), retired Protocol 2 direct cross-repository writes across both `repo-liaison.template.md` and `orchestrator-workflows.reference.template.md`, reassigned all four local tracking writes to `@orchestrator` / `@agent-updater`, stripped Goose `developer`/`summon` extensions and `orchestrator` `sub_recipes` delegation from `repo-liaison.yaml`, enforced registered `team_roots` and optional `from_team`/`msg_id` origin verification in `coord_read_pointer`, and refreshed `examples/*/expected/` snapshots.
- **R2 — Fail-closed daemon & stale-watchdog delivery (`agentteams/coord_daemon.py`, `agentteams/_coord_stale_watchdog.py`):** Eliminated unsandboxed full-privilege Antigravity `ConversationService/CreateConversation` spawns in `dispatch_idle_session_wakeup()` and `_deliver_stale_ping()`, failing closed (`idle-wakeup-refused-unsandboxed` / `stale-ping-refused-unsandboxed`) or delegating to Mode 2 OS-sandboxed runners; prevented `coord-watchdog` reminder envelopes from re-triggering daemon wakeups.
- **R3 — Mandatory OS sandbox, preset-only runners, loopback egress proxy, env scrubbing & supervisor-brokered E2EE (`agentteams/_coord_worker_sandbox.py`, `agentteams/_coord_auto_spawn.py`, `agentteams/_coord_dispatch.py`, `agentteams/_coord_fallback_runner.py`):** Added `_coord_worker_sandbox.py` (macOS Seatbelt SBPL / Linux `bwrap`, fail-closed when absent) enforcing read-only `workspace_root`, zero writes outside ephemeral `$TMPDIR`, and total read/write denial of `~/.config/agentteams/keys/**`, `~/.agentteams/bus/**`, host credential stores, and sibling repositories; wired `worker_egress_proxy` (`data/vulnscan_tools/egress_proxy.py`) + Seatbelt `deny_network=True` + `allow_loopback_port` for macOS Mode 2 workers (`_coord_fallback_runner.py`, `_coord_dispatch.py`); refused arbitrary runner command arrays (only `auto`, `claude`, `codex` presets allowed, with `codex` disabling MCP server inheritance via `-c mcp_servers={}`); scrubbed worker environments to `WORKER_ENV_NAMES`/`WORKER_ENV_PREFIXES`; enabled supervisor-brokered PQ-HPKE decryption in `_coord_fallback_runner.py` outside the worker OS sandbox.
- **R4 — Module-first CLI provisioning & `--doctor` verification (`agentteams/_coord_runtime.py`, `agentteams/coord_daemon.py`, `agentteams/cli/enable_coord.py`, `agentteams/doctor.py`):** `generate_launchd_plist()` / `--emit-launchd-plist` now default to hardened `--fallback-runner claude --execute` and refuse `--idle-wakeup` or arbitrary `--auto-spawn-runner`; `inspect_launchd_plist()` flags legacy unhardened plists; `--enable-coord` idempotently merges `~/.config/agentteams/keys/**` and `~/.agentteams/bus/**` deny rules into `.claude/settings.json`; `--doctor` checks for missing keyring/bus deny rules.

### Security (Sender/Receiver PQ-HPKE + ML-DSA-87 Message-Bus E2EE Completion — Gaps A–F)

- Completed end-to-end sender/receiver-only PQ-HPKE + `ML-DSA-87` encryption wiring across `agentteams.message_bus`, `agentteams-coord` MCP (`--encryption-mode`, `--allow-peer-pointers`, `--multi-team` decryption refusal under `required`), `enable_coord` portable `.mcp.json` / `.agents/mcp_config.json` emission, and pinned-team keyring isolation in `agentteams/_coord_keyring.py`.

## [1.7.1] - 2026-12-19

### Added (Option A Local CI, Minimized Main-Only Cloud CI, Coord Auto-Spawn, Dashboard CI UI & Explorer Local CI Tab)

- **Clean-room Local CI (`--local-ci`, `--verify-local-ci`, `--require-linux-container`) & default-on `localCiPrePush=block`:** Scrubbed clone runner + optional `@sha256:`-pinned unprivileged Linux container leg (`--network=none --read-only --cap-drop=ALL`), SHA-bound receipts, unified `pre-push` gate enabled by default on integration-model repos.
- **Minimized `main-release-only` cloud CI (`cloud_ci_policy: "main-release-only"`):** 0 cloud CI runs on `dev` pushes/PRs, 3 Linux checks on `main`/`release/**` PRs (`docs-build`, `test (ubuntu-26.04, 3.11)` with folded `bwrap` survivor guard, `wasm-live`), 0 macOS PR runners (macOS & Python 3.12 run on signed `v*` tags only).
- **Automated message-bus auto-spawn & dashboard Local CI overlay:** `coord_daemon --auto-spawn-runner auto` plus `# CIs Executing` column, hover tooltips/ETAs, and stacked `#ciBackdrop` CI Summary modal in `coord_dashboard`.
- **Explorer `Local CI` tab (`#/ci`):** Interactive Cloud CI Cost Estimator, Pre-Push & Auto-Merge Simulator, and accessible comparison matrix in `docs_src/landing/`.

### Added (`auto_merge_on_green_ci` scoped default-on green-CI auto-merge protocol & integrity pin)

- **Scoped default-on `auto_merge_on_green_ci`** (`agentteams/github_management.py`, `agentteams/schemas/project-description.schema.json`, `agentteams/integrity.py`, `docs_src/api-reference/github-management.md`): added top-level brief boolean `auto_merge_on_green_ci` (default `true`, no effect when `github_management` is `false`), fail-closed `is_protected_governance_path()` / `protected_governance_hits()` composing `dev_merge._sensitive`, `governance_targets`, `ENFORCEMENT_MODULES`, and CI/packaging/startup-hook surfaces with unconditional NFKC + casefold, and pinned `agentteams/github_management.py` in `ENFORCEMENT_MODULES` (`references/enforcement-integrity.json`). Keeps `constitutional-gate.py`'s `pr-merge` prompt and live operator approval + `@security` C-5 clearance for protected-governance PRs, fork PRs, `vulnscan` S-VM PRs, local pushes, tags, and `release_required_checks --apply`. Bumped `GENERATOR_FIXED_BASELINE` in `tests/test_agents_md_size_ratchet.py` from `23_132` to `23_713` (+581 B, within the 24,000 B Antigravity budget).

## [1.7.0] - 2026-12-19

### fixed (vulnscan deploy `[signing]` extra & non-retryable permanent SSH config errors — #833)

- **`vulnscan-deploy.sh` now installs `"${SRC}[signing]"` and verifies Ed25519 grants in readiness** (`scripts/vulnscan-remediation/vulnscan-deploy.sh`, `docs_src/vulnscan-automation-walkthrough.md`): prevents future deploys into the isolated `agentteams-vulnscan` pipx venv from dropping `cryptography` and failing grant verification closed.
- **Permanent SSH/host configuration errors are no longer classified as retryable `tools container unavailable:`** (`agentteams/vulnscan/subproc_confine_ssh.py`, `agentteams/vulnscan/executor.py`): `ProxyCommand`, missing `hosts.conf` target, missing `known_hosts` / identity file, multi-hop `ProxyJump`, invalid ssh config fields, and `ssh -G` failures now raise `Unavailable` with prefix `ssh config unsupported:` and `reason_code` `config.ssh`, preventing daily rescan and remediation retry storms (`infra_count == 0`).

### fixed (post-production-auditor: remove two-person and break-glass bypasses)

- Removed the two-person manual approval fallback, the `>4 hours` break-glass `EXCEPTION` escalation path, and the
  "dual-approval fallback is valid" Known Gaps text from `agentteams/templates/domain/post-production-auditor.template.md`,
  `docs_src/post-production-auditor-guide.md`, and `examples/data-pipeline/expected/post-production-auditor.agent.md`.
- Destructive remediation now requires a recorded `@security` clearance before execution (C-5), waits when
  `@security` is unavailable or unresponsive, and honors C-2 (a signed waiver never overrides a `@security` stop).

### Fixed (`references/runtime-handoffs.json` now filters handoff targets to the active team roster)

- **Manifest-delivery handoff sidecar roster filtering (`agentteams/cli/render_pipeline.py`, `agentteams/frameworks/copilot_vscode.py`, `agentteams/frameworks/codex.py`):** `_build_final_rendered` now filters extracted handoffs through `_filter_handoffs_to_team` (shared with `codex._in_team` and backed by `copilot_vscode._get_team_slugs`), dropping conditional template targets (such as `style-guardian`) that are absent from the active roster while preserving deployed teammates still on disk via `existing_agent_slugs` (Rule D1) and leaving roster-less manifests unfiltered. Regression tests in `tests/test_sidecar_handoffs.py`.

### Added (`--all-surfaces` multi-surface `--update` & `--doctor` surface drift checks)

- **`--all-surfaces` multi-surface `--update` and `--doctor` surface version drift checks (`agentteams/cli/all_surfaces_switch.py`, `agentteams/cli/app.py`, `agentteams/cli/parser.py`, `agentteams/doctor.py`).** Added `--all-surfaces` to `agentteams --update` so a single invocation updates all configured agent surfaces in a repository, and extended `agentteams --doctor` to detect and report version drift across surfaces.

### Added (coord return addressing, pinned `coord_ack` replies, `coord_thread_status`, and targeted wakeup/reply-timeout)

- **Sender return-ID stamping, `to_instance` on `coord_enqueue`, and sender thread registration** (`agentteams/mcp_servers/coord.py`, `agentteams/mcp_servers/_coord_tools.py`, `agentteams/_coord_threads.py`):
  - `coord_enqueue` now resolves the sender's active `conversation_id` from `<bus_dir>/<sender>/active-session.json` when no explicit session env var is set, stamps it as `from_instance`, accepts an optional validated `to_instance` return target, and auto-registers `(sender, thread_key)` in `<bus_dir>/<sender>/active-threads.json`.
  - Added `_coord_threads.get_thread_conversation_id(...)` so non-retired thread conversation IDs remain routable even after a `coord_wait` heartbeat ages out.
- **Single-call SHA-256-pinned completion replies on `coord_ack`** (`agentteams/mcp_servers/coord.py`, `agentteams/mcp_servers/_coord_tools.py`, `agentteams/_coord_bus.py`, `agentteams/_coord_busdb_backend.py`, `agentteams/_coord_memory.py`, `agentteams/message_bus.py`):
  - `coord_ack` now accepts optional `artifact_path` and `artifact_sha256` (forwarded as `reply_artifacts` across Maildir, `bus-db`, and `MemoryBackend`, gated by `BusFeatures.artifacts` on `MessageBus`) while preserving automatic `from_agent`↔`to_agent` and `from_instance`↔`to_instance` swaps.
- **Read-only `coord_thread_status` MCP tool** (`agentteams/mcp_servers/coord.py`, `agentteams/mcp_servers/_coord_tools.py`):
  - Exposes Tier-6-safe delivery/receipt state (`new`/`cur`/`done`/`dlq` counts, claim owner, `has_reply`, and registered thread owner) for a `correlation_id` or `msg_id` without inlining untrusted message bodies.
- **Conversation-targeted wakeup routing & unanswered-query timeout notice** (`agentteams/coord_daemon.py`):
  - `dispatch_idle_session_wakeup` now prefers non-ephemeral `to_instance` → `active-threads.json` `conversation_id` → `active-session.json` `conversation_id`, and emits a single idempotent `error` timeout notice back to a routable sender when a `query` or `proposal` exhausts wakeup retries unclaimed.
- **LaunchAgent plist isolated-mode flag validation & `fleet-status` daemon alerts** (`agentteams/_coord_runtime.py`, `agentteams/coord_daemon.py`, `agentteams/_coord_fleet.py`):
  - `generate_launchd_plist(..., validate_interpreter=True)` (enabled by `--emit-launchd-plist`) probes `[python_executable, "-I", "-m", "agentteams.coord_daemon", "--help"]` from `/` via `_coord_runtime.validate_daemon_program_args` and refuses to emit a plist whose flags are unsupported by the target interpreter's installed wheel.
  - `fleet_status` now alerts when `coord-daemon` is stopped/stale and validates an installed macOS LaunchAgent plist via `_coord_runtime.inspect_launchd_plist`.

### fixed (coord runtime refresh, active-session self-healing, and offline watchdog gate)

- **Long-lived MCP servers now keep `.agy-runtime.json` fresh** (`agentteams/_coord_runtime.py`, `agentteams/mcp_servers/coord.py`):
  added `maybe_refresh_agy_runtime(...)` (300 s throttle; immediate refresh on port change) and invoked it on `serve_stdio`
  tool calls so Antigravity windows open longer than the 24-hour TTL no longer let `.agy-runtime.json` expire and stall
  fleet wakeups.
- **`coord_agy_hook.register_active_session` self-heals stale `ls_address`** (`agentteams/coord_agy_hook.py`): when a
  turn-boundary hook lacks `ANTIGRAVITY_LS_ADDRESS`, it now adopts a fresh host-wide `ls_address` from `.agy-runtime.json`
  instead of preserving a dead port from an older `active-session.json`.
- **Stale watchdog skips Antigravity bus-reminder flooding when LS runtime is offline** (`agentteams/_coord_stale_watchdog.py`):
  returns `stale-skip-runtime-offline` instead of enqueuing `coord-watchdog` reminder envelopes into `new/` while
  `ANTIGRAVITY_LS_ADDRESS` is unavailable (cross-provider Claude/Codex/Goose/Copilot fallback unchanged).

### Added (3-stage deterministic stale-work triage, management digest, and context-anchored wakeup — #789)

- **Stage 1 deterministic filter & auto-retirement (`agentteams/_coord_stale_triage.py`):** Zero-token inspection of `git` worktrees, optional open/conflicting PRs (`gh pr list`), and Maildir `new/`/`cur/` via `MaildirBackend`; auto-retires stale `active-threads.json` entries with no pending bus messages, supports Antigravity `UpdateConversation(archived=true)` archiving, and writes `0o600` `.stale-digest.json`.
- **Stage 2 management digest & dashboard (`agentteams/_coord_stale_digest.py`, `agentteams/coord_dashboard.py`):** Exposes `GET /api/stale-digest`, renders the XSS-safe **Stale-Work Digest** panel, and exports OPSEC-clean (`~/`) Markdown digests.
- **Stage 3 context-anchored wakeup (`agentteams/_coord_stale_watchdog.py`, `agentteams/coord_daemon.py`):** Adds `find_antigravity_transcript`, `build_context_anchored_stale_prompt`, `run_three_stage_stale_triage`, and `--stale-triage` CLI/plist support with 12-hour per-item cooldowns.

### added (`AGENTTEAMS_COORD_BACKEND=bus-db` opt-in primary store enabled; all 6 coordination readers routed through backend)

- **Opt-in `AGENTTEAMS_COORD_BACKEND=bus-db` is now selectable** (default remains `maildir`): removed `"bus-db"` from
  `_NOT_ENABLED` in `agentteams/_coord_backend.py` and removed the temporary PR-5b limitation warning in
  `agentteams/_bus_db_transfer.py`.
- **Routed all six remaining Maildir-only readers through `CoordBackend`**:
  - Daemon `--runner` dispatch (`agentteams/_coord_dispatch.py`, `agentteams/coord_daemon.py`)
  - Idle wake-ups (`agentteams/coord_daemon.py`)
  - Turn-count dead-letter via `backend.dead_letter` (`agentteams/_bus_db_ops.py`, `agentteams/_coord_backend.py`,
    `agentteams/_coord_busdb_backend.py`, `agentteams/_coord_dual.py`, `agentteams/coord_daemon.py`)
  - Fleet status & `watch_inbox` (`agentteams/_coord_fleet.py`)
  - Fleet Queue Dashboard (`agentteams/coord_dashboard.py`)
  - Stale-session watchdog (`agentteams/_coord_stale_watchdog.py`)
- **Re-exposed `export-maildir` rollback CLI**: `python -m agentteams.coord export-maildir` and
  `agentteams --coord-export-maildir` (`agentteams/_bus_db_transfer.py`, `agentteams/coord.py`,
  `agentteams/cli/parser.py`, `agentteams/cli/app.py`, `docs_src/cli-reference.md`, `agentteams.1`).

### fixed (`--doctor` catches broken agent stubs; sync refuses to overwrite real bodies with a hub stub)

- **`--doctor` now fails when an agent file is a broken bridge stub** — pointing to itself, to a missing file, to a path
  outside the project root, or to another stub — or when any file in the canonical hub (`.agentteams/canonical/agents/`)
  is a stub rather than real instructions (`agentteams/_agent_stub_check.py`, `agentteams/doctor.py`).
- **Pinned sync (`--sync` and `--sync-init`) now refuses before writing** when any canonical hub agent body is a stub
  that would overwrite a real (non-stub) agent file on disk (`agentteams/multi_sync.py`).

### fixed (`pr-manager` disposition prompt, `dev_merge._sensitive` tests, and fallback runner log race)

- **`@pr-manager`'s `disposition_prompt` (v3) and `output_contract` (v2) no longer offer pushing directly to the default
  branch (`CM-2026-12-12-GHM-13`)**, aligning the template with branch-lifecycle policy (feature branches continue on
  the branch or open a PR; integration-branch teams still receive their local-merge and release-PR rows).
- Added unit tests in `tests/test_dev_merge.py` verifying `dev_merge._sensitive` across all adapter and framework
  control paths (`.gemini/`, `GEMINI.md`, `.agents/`, `.claude/`, `.github/agents/`, `.codex/`, `.goose/`, `.mcp.json`,
  `AGENTS.override.md`) plus negative controls.
- Fixed a log-flush race in `_coord_fallback_runner.main()` and `test_an_answer_is_not_sent_to_a_swapped_sender`: the
  supervisor now sets `failure` to the swapped-sender reason before raising `ValueError`, so the reason is flushed to
  `fallback-runner.log` before `_return_message()` moves the message out of `cur/`, and the test waits for the
  supervisor lock to release.

### changed (coordination optional-encryption warning and CLI/MCP wiring)

- **`coord` optional encryption mode now warns on plaintext fallback.** When `mode="optional"` falls back to plaintext because the recipient key is missing or PQ cryptography is unavailable, `agentteams._coord_crypto` logs a warning via `logging.getLogger(__name__).warning(...)` without including secrets or local paths.
- **Wired `encryption_mode` into the `agentteams.coord` CLI and `agentteams-coord` MCP server.** Both now accept `--encryption-mode` and honor `AGENTTEAMS_COORD_ENCRYPTION` (default `"off"`, validated against `ENCRYPTION_MODES`), propagating the setting to enqueue, handoff open/reply, claim decryption, and authority verification without widening trust.

### Fixed (coord-daemon triage throttling, `fallback-worker-busy` logging, and Antigravity wakeup docs)

- **Daemon poll-loop triage gating (`agentteams/coord_daemon.py`):** `poll_once(..., triage_state=..., triage_interval_seconds=30.0, reclaim_interval_seconds=60.0)` (wired into `coord_daemon.main()`) gates per-team inbox triage and `reclaim` on symlink-safe `new/`/`cur/`/`outbox/` directory snapshots plus interval and grace/cooldown/backoff deadlines so unchanged teams are not re-swept on every 5-second poll.
- **Sanitized `fallback-worker-busy` / `fallback-concurrency-cap` logging (`agentteams/_coord_fallback_runner.py`, `agentteams/coord_daemon.py`):** Skipping a fallback worker launch due to an active team worker or global concurrency cap now logs an OPSEC-safe event (team slug and message id only, no paths or message content) via `_coord_fallback_runner`'s logger and `coord_daemon`'s `stderr` event stream.
- **Antigravity wakeup documentation (`docs_src/api-reference/coord-daemon.md`):** Documented the `--idle-wakeup` / `--stale-watchdog` trust boundary for unsigned Tier-6 messages, `_coord_runtime.resolve_wakeup_endpoint` resolution order for `ls_address` / `csrf_token` / `project_id`, unanchored `project_id` behavior, triage gating, and fallback-worker skip logging.

### Fixed / Hardened (branch-lifecycle template and fallback worker deny list)

- **`branch-lifecycle.reference.template.md`:** Reconciled the GitHub `delete_branch_on_merge` ("Automatically delete
  head branches") guidance with `integration-branch.reference.template.md` §5 so repositories using an integration
  branch are warned not to enable auto-delete unless the integration branch is protected against deletion first.
- **`_coord_fallback_runner.py`:** Added `**/.agentteams/**` to `_WORKER_DENY` so headless read-only fallback workers
  cannot read workspace `.agentteams/` state (such as `local.db`, ledgers, or staging artifacts).

### security (the coordination daemon's headless worker needs a verified directive)

- **`coord_daemon --fallback-runner` (from #788, unreleased) started an unattended Claude or Codex worker for unsigned
  bus messages.** It now starts one only when the message's management directive verifies and names this team, the sender
  is the manager team that directive names, and the directive has uses left. Other messages wait for a live session.
- The daemon claims the verified message itself; before, a worker could claim a different, unsigned one. The worker has
  no bus access: it gets the message as input, and a supervisor sends its answer back.
- The worker runs `claude --restricted` with no inherited settings, hooks, `CLAUDE.md` or MCP servers, read-only file
  tools confined to its workspace, 40 turns and 15 minutes. It no longer inherits the daemon's environment.
  `--fallback-runner` takes `auto` or `claude`, no longer a command line, and Codex is no longer offered.
- The one-per-team and two-in-all limits are file locks held by the running worker's supervisor. Before, a finished
  worker counted as running until the daemon restarted.
- **Behaviour change:** `verify_handoff_authority` refuses a directive when the ledger's hash chain is broken or its id
  occurs more than once. An unreadable ledger is refused instead of raising an error. With `--runner`, the daemon
  quarantines a message it refuses for these reasons.
- A bus claim that fails partway, such as on a full disk or during directory `fsync` in `claim_specific_message`,
  returns the message to `new/` instead of stranding it in `cur/`. A message whose content can never be claimed goes to
  `quarantine/`, and the next one is claimed.
- `_coord_runtime` no longer raises `NameError` when it cannot remove a temporary file.

### security (`--merge-pr` could merge some agent files without the operator prompt)

- Under a signed integration-branch merge authorization, `--merge-pr` refuses a pull request that touches agent or
  control files, so the operator is asked. Its list omitted Antigravity's `.agents/` and several other surfaces. The
  other conditions, including a recorded `@security` PASS, always applied. Managed merge shares the check.
  - Agent config directories now count at any depth, and as a bare name (a symlink or submodule): `.agents`, `.claude`,
    `.codex`, `.goose`, `.grok`, `.gemini`, `.agentteams` and `.agentteams-wasm`.
  - So do instruction and MCP files: `AGENTS.md`, `AGENTS.override.md`, `CLAUDE.md`, `CLAUDE.local.md`, `GEMINI.md`,
    `.goosehints`, `.cursorrules` and `.mcp.json`.
  - Also added: `.github/instructions/`, `.github/prompts/`, `.github/skills/`, `.github/copilot/`, `.github/mcp.json`,
    the `sandbox/` launcher, the emitted Goose scripts, the capability-grant ledger and the proposal runner's state.

### fixed (Codex and Grok updates failed beside an older Goose-owned `AGENTS.md`)

- The check that every authorization section ends within Antigravity's 24,000-byte read limit also failed
  `--framework codex` and `--framework grok` updates when another framework owned an `AGENTS.md` deployed before those
  sections moved to the top. Those targets only add their own block, so they could never fix the order.
- A section that already ends past the limit on disk, and ends no later in the render, no longer stops the run. It is
  named in the size warning instead, with the remedy: move the governance sections up together, `constitutional_core`
  first, markers included, to just below the generated notice. New files, sections that newly pass the limit or move
  further down, any stray, duplicated or unclosed section marker, and a symlinked or unreadable `AGENTS.md` still fail
  before anything is written.

### security (HALTs and governance for Antigravity, agents-md and wasm teams)

- **HALTs in Antigravity, agents-md and wasm team directories are no longer missed.** The lists of generated team directories left out Antigravity's `.agents/agents`, so the S-10 exemption, deprecation and toolchain-group gates, the merge and toolchain verbs and `--check-clearance` ignored a HALT recorded there when they ran from another team. `--check-clearance` also left out `.agents` and `.agentteams-wasm/agents`. One list, `clearance_binding.EXTRA_TEAM_DIRS`, now feeds both scans, and a test checks it against every framework adapter. Outside a git checkout, `--check-clearance` still reads only its own directory. Branch cleanup, sandbox relaxation and `--reconcile-apply` still read only the log of the team they run from.
- **A run from `.agents/agents` now resolves to its project.** Before, it read no other team's HALTs and did not use a governed `.github/agents`. An Antigravity team also ignored the operator-signed toolchain group and rendered "none for this project". When `.agents/agents` was not governed itself (a first render, for example), the brief alone could exempt a repository from the S-10 cooldown or deprecate the cooldown, with no signed decision.
- **`--merge-pr` refuses a pull request that touches `.agents/` or `.agentteams-wasm/`,** as it already did for the other agent directories.
- **What may need action.** (1) In a git checkout, `.agents`, `.agents/agents` and `.agentteams-wasm`, and the `references/` directory and decisions log inside those team directories, may not be symbolic links, in this repository or one that encloses it. If one is, `--check-clearance` and every Ed25519-signed decision in the project refuse, naming the path. Use real directories. A linked `.agents/skills` is fine. (2) When `.github/agents` is governed, S-10 decisions signed in an `.agents/agents` log stop counting: sign them again in the `.github/agents` log.

### Added / Fixed (resilient coord-daemon wakeup, host-wide Antigravity runtime, and headless fallback — #788)

- **Host-wide Antigravity runtime & project anchoring (`agentteams/_coord_runtime.py`, `agentteams/coord_agy_hook.py`, `agentteams/mcp_servers/coord.py`, `agentteams/_coord_stale_watchdog.py`):** Publishes `0o600` `.agy-runtime.json` (`ls_address` + ephemeral `csrf_token`, cleared on port change) and `team-projects.json` (`project_id`) so `launchd` wakeups survive reboots and workspace restarts.
- **Provider-agnostic headless fallback runner & error backoff (`agentteams/_coord_fallback_runner.py`, `agentteams/coord_daemon.py`):** Adds `--fallback-runner auto` (one worker per team, two in all; see the security entry above) and exponential `wakeups.json` error backoff (`30s`–`900s`).

### Added / Fixed (coordination bus reliability, two-level agent identity, and template integration — #787)

- **Bus reliability & watchdog loop prevention (`agentteams/_coord_stale_watchdog.py`, `agentteams/coord_daemon.py`):** Deduplicates unclaimed `coord-watchdog` reminders per `(team, target_id)`, blocks unanchored idle-session wakeups (`idle-wakeup-no-session`), bounds wakeup retries (`wakeup_retry_seconds=900.0`, `max_wakeup_attempts=3`), and logs daemon wakeup/dispatch errors to `stderr`.
- **Two-level agent messaging identity (`agentteams/_coord_identity.py`, `agentteams/_coord_bus.py`, `agentteams/mcp_servers/coord.py`, `agentteams/_bus_db_schema.py`):** Guarantees default `from_agent` / `from_instance` stamping on outbound envelopes, stamps `claimed_by_agent` / `claimed_by_instance` on claim with lease-owner checks on `ack` / `nack` / `renew`, adds `from_instance` / `to_instance` parity columns to `bus.db` schema v2, and records cross-provider session heartbeats (`active-sessions.json`) in `hook_check`.
- **Template & workflow integration (`orchestrator.template.md`, `repo-liaison.template.md`, `cross-agent-coordination.reference.template.md`):** Integrates explicit agent messaging identity (`from_agent`, `to_agent`, `agent`) and `coord_enqueue` / `coord_claim` / `coord_ack` protocols across orchestrator and repo-liaison templates.

### changed (root `AGENTS.md` is shorter, to fit Codex's 32 KiB read limit)

- **`AGENTS.md` only (`frameworks/_agents_md_slim.py`); native renders of `CLAUDE.md` and
  `copilot-instructions.md` are unchanged.** A first `--sync-init` or a one-off interop from an `AGENTS.md` framework
  lists agents by handle only, having no source for the descriptions.
  - Without a `.agentteams/dev-merge-authorization.json`, the integration-branch merge section says the authorization
    is not in force instead of carrying its full text. After signing that file, run `--update --merge` to restore it.
    `--merge-pr` reads the signed file, never this text, so its behaviour does not change.
  - The agent list gives handles only; `@orchestrator` keeps its line. An edited list is kept as before.
  - Goose's `AGENTS.md` no longer carries the template's SECTION MANIFEST comment; `--update --merge` drops a deployed copy.

### Fixed (coord bus: messages sent within one second are claimed in send order)

- **`agentteams/_coord_bus.py`.** Envelope times have whole seconds and the id suffix was random, so several messages sent in one second were claimed in random order. The suffix now starts with the microsecond. Existing ids stay valid.

### Added (`agentteams.message_bus`: the coordination bus as a library with boolean feature switches)

- **`BusFeatures`** names each optional bus feature as one boolean. The defaults (`AGENTIC_DEVELOPMENT`) are the bus as it runs today; `SIMULATION` is a reproducible in-process bus with no disk, no system clock and no automatic messages. `MessageBus(features=...).endpoint(name)` returns the existing `CoordBackend` contract. A switched-off feature is refused when used, and a combination the store cannot honour is refused at construction. Sender binding (C1), validation and size limits have no switch. The `agentteams-coord` tools, the daemon and the on-disk format are unchanged.

### fixed (`--ide` overlays no longer write through a hard link)

- Every `--ide` target wrote its example files with a plain write, so a destination that was a hard link (for example `.codex/IDE-README.md` linked to `.codex/config.toml`) overwrote the linked live file. Files are now written to a temporary file and renamed into place (`ide_android_studio.write_replacing`), each directory on the way must be a real directory, and a permission error exits 2 instead of a traceback.

### Fixed (Goose recipe merge non-widening and `--doctor` grant checks)

- **Non-widening Goose recipe merge (`agentteams/frameworks/goose_recipe_merge.py`, `agentteams/_hardening_merge.py`):** `reconcile_extensions` (fenced recipes) and `preserve_goose_recipe_grants` (unfenced overwrite-merge recipes) now refuse on `--update --merge` to add any extension or tool that the base recipe lacked, or to apply grants exceeding the recipe's `# agentteams-declared-tools:` marker, while preserving legitimate narrowings of unscoped `developer` recipes (such as `baseAgent` where `edit, execute, read, search, todo` are already declared) and updating `# agentteams-declared-tools:` only on legacy upgrades or strict narrowings. Prevents a read-only `team-builder.yaml` (`read, search` + `agentteams_readfs`) or any other Goose agent recipe from gaining `developer` (`write`, `edit`, `shell`, `tree`), `summon`, or extra tools during `--update --merge`.
- **Expanded `--doctor` Goose recipe grant checks (`agentteams/doctor.py`):** `_hardening_regressions` (`_goose_recipe_grant_lines`) now checks all `.goose/recipes/*.yaml` recipes against `# agentteams-declared-tools:` (via `_goose_exceeded` and `agentteams_readfs` allowlist checks) as well as fail-open or unscoped `developer` grants, catching scoped widenings such as `developer` with `shell` on a `read, search` recipe.

### Added / Changed (operator scripts: non-interactive pager/editor exports & static checker)

- **Generated handoff scripts emit non-interactive exports (`agentteams/sandbox_handoff.py` `render_script`):** Every generated `.handoff.sh` script now emits `export GIT_PAGER=cat PAGER=cat GH_PAGER=cat GIT_EDITOR=true EDITOR=true VISUAL=true GH_PROMPT_DISABLED=1` on a standalone line immediately after `set -euo pipefail` (avoiding single-line `GIT_EDITOR=true git ...`).
- **Static operator-script checker (`agentteams/operator_script_check.py`, `python -m agentteams.sandbox_handoff check`):** Added `operator_script_check` (`RULES`, `ScriptFinding`, `check_text`, `check_path`, `main`) and the `sandbox_handoff check` subcommand to verify `PROMPTS`, `PAGER`, `EDITOR`, and `VIEWER` rules across generated and hand-authored operator scripts, with explicit `# operator-script-check: allow <RULE> <reason>` support (`ALLOWED`, never silent) and exit codes `0` / `1` / `2`.
- **Widened operator-script protocol and documentation (`sandbox-handoff.reference.template.md`, `agent-updater.template.md`, `docs_src/api-reference/operator-script-check.md`, `docs_src/api-reference/sandbox-handoff.md`, `docs_src/api-reference/index.md`, `mkdocs.yml`, `docs_src/cli-reference.md`, `docs_src/update-lifecycle-guide.md`):** Widened the single-upfront-approval and no-viewer/no-editor contract from wave scripts to all operator scripts (five rules in `sandbox-handoff.reference.template.md`, `WARN`/`REVIEW`/`FAIL`/`ERROR` held-target tokens in `agent-updater.template.md`), and documented the new helper CLI and API page.
- **Tracked release follow-up:** Notify `infrastructure-management` on `agentteams-coord` (`2026-W51-agentteams-operator-script-no-viewer`) once this change ships in a release.

### fixed (sandbox handoff: a failed check inside an `&&` list now aborts the step)

- **`agentteams/sandbox_handoff.py`.** `set -e` ignores a failure in a non-final element of an `a && b` list, so a step such as `test -f x && echo ok` could fail and the script still reported `HANDOFF-RESULT: ok` and ran later steps. Each rendered step is now followed by an explicit status check that exits with the step's status. Regression test `test_failed_check_inside_and_list_aborts_the_handoff`.

### fixed (vulnscan: launchd jobs and install guard on the isolated venv)

- **`scripts/vulnscan-remediation/vulnscan-deploy.sh`, `vulnscan-install-guard.sh`.** Closes items 3–4 of 2026-W50-agentteams-vulnscan-venv-isolation. The daily and catch-up plists bake the interpreter that ran `schedule install`, so jobs installed from the interactive CLI kept running the shared `~/.local/pipx/venvs/agentteams`. `--with-scripts` now re-installs them (`schedule install --apply`) from `~/.local/pipx/venvs/agentteams-vulnscan`; without it the deploy warns about each stale plist or installed runner script. The install guard refuses a job whose `PY` is not the isolated venv's interpreter (`AGENTTEAMS_VULNSCAN_VENV` override). Default path documented in the walkthrough; regression tests in `tests/test_vulnscan_venv_isolation.py`.

### fixed (Goose team-builder grant scoping and cross-framework control-plane protection)

- **Native Goose `team-builder.yaml` grant scoping (`frameworks/goose.py`, `templates/builder/team-builder-goose.template.md`).** `GooseAdapter.render_builder_file` now honors `goose_tool_scoping: "grant"` even when `write_policy` is disabled or scoped away via `write_policy_frameworks`, and `team-builder-goose.template.md` declares `tools: ['read', 'edit', 'search', 'execute', 'todo']` — preventing native `--framework goose --update` from widening a `--sync`-projected `team-builder.yaml` back to unscoped `developer`.
- **Shared `.agentteams` control-plane protection across `write_policy_frameworks` (`analyze.py`).** When `brief.write_policy == "orchestrator-only"` is active on sibling frameworks via `write_policy_frameworks`, native renders of excluded frameworks (e.g., Goose or Claude when `write_policy_frameworks: ["codex"]`) now set `control_plane_protect: True`, keeping `.goose/sandbox.sb` (`/.agentteams`, `/.goose/recipes`) and Claude `denyWrite`/`Edit` rules aligned with `--sync` (fail-closed).
- **Unfenced merge hardening preservation (`_hardening_merge.py`, `emit.py`, `frameworks/goose_recipe_merge.py`).** `--update --merge` now union-preserves project-added `permissions.deny` / `sandbox.filesystem.denyWrite` entries in `.claude/settings.hooks.example.json` and missing `WORKSPACE_ROOT` write-deny subpaths in `.goose/sandbox.sb` (with operator notices), and `reconcile_extensions` refuses to silently widen scoped `available_tools` to unscoped grants or drop `agentteams_readfs`.
- **Codex role-gate warning & cross-surface glob preservation (`frameworks/codex.py`, `frameworks/_agents_dir_rewrite.py`).** `_READING_UNDER_ROLE_GATE` retains the explicit `sandbox_mode` non-enforcement warning, and `_OTHER_SURFACE_RE` preserves standalone `.github/agents/*.agent.md` globs from being rewritten to `.codex/agents/*.agent.md`.
- **`--doctor` hardening regression checks (`doctor.py`).** Added a `Hardening regressions` section flagging missing `.goose/sandbox.sb` control-plane denies, missing `.claude/settings.hooks.example.json` `deny`/`denyWrite` entries, and widened `.goose/recipes/team-builder.yaml` tool grants.

### Added (`ux-auditor` archetype & experiential-UX pattern catalogue reference)

- **Shipped `ux-auditor` domain archetype and conditional `references/experiential-ux.reference.md` (`agentteams/templates/domain/ux-auditor.template.md`, `agentteams/templates/universal/experiential-ux.reference.template.md`, `agentteams/analyze.py`, `agentteams/output_plan.py`, `agentteams/schemas/project-description.schema.json`).** Added a read-only (`tools: ['read', 'search']`, `user-invocable: false`) UX auditor backed by the provisional experiential-UX pattern catalogue (`XA` WCAG 2.2 A/AA as S1, `XE-01`–`XE-05` interim S2 cap with mandatory `@security` routing). Selected via explicit `user_facing_surfaces` opt-in in the brief or guarded UI-surface + interaction keyword co-occurrence (`html`, `report`, and `cli` alone never select it), implying `technical-validator`. Emits the reference and conditional orchestrator, workstream-expert (`ux_brief`), workflow-gate, and terse-mode hooks only when `ux-auditor` is selected, keeping non-UX teams byte-identical. Registered in `audit_agent_contract._UNTRUSTED_CONTENT_READERS`, `audit._CONDITIONAL_ARCHETYPES`, `graph`, `graph_inputs`, `manifest_format`, `gate_catch_ledger`, and `template-chapter-audit.csv`, and bound `references/docs-site-ux-rubric.reference.md` §7–§8 to the shipped archetype.

### Changed (coord: completion notification on `coord_ack` and `STALE` badge, hardened on top of 1.6.0)

- **`coord_ack` notifies the assigning team (`_coord_bus.ack_message`, `coord ack --notify-sender/--no-notify-sender --reply-body`, MCP `coord_ack` `notify_sender` / `reply_body`).** An ack with outcome `resolved-pending-merge`, `closed` or `blocked` now enqueues a `0600` completion reply to the sender, carrying the original `handoff_id`, `in_reply_to`, `is_ack_reply: true` and the idempotency key `ack-reply:<msg_id>:<outcome>`. An ack reply, a self-addressed message, and (on the MCP server) a sender outside `--allowed-teams` get no reply; the result's `reply` field says which happened. `notify_sender=False` opts out; `notify_sender=True` replies for any outcome. The `coord_ack` tool description, the `agentteams-coord` MCP manifest and the IDE overlay guidance now say that `coord_ack` can write this one reply outside the team. **Behaviour change:** an ack that used to be silent now writes one envelope to the sender's `new/`.
- **Mandatory Completion Notification rule in generated teams (`cross-agent-coordination.reference.template.md` `bilateral_handoff_protocol` `v=3`, `orchestrator.template.md` `available_workflows` `v=20`, `orchestrator-workflows.reference.template.md` `workflow_procedures` `v=3`).** A team that completes, is blocked on, or opens a PR for a task assigned over `agentteams-coord` must notify the assigning team before closing the turn. An ack reply or other status report is not a task and is never answered.
- **`STALE` badge in `coord_dashboard`.** A team whose oldest unclaimed task in `new/` is older than 15 minutes is flagged in the table, the header and `/api/snapshot`. Unclaimed ack replies do not count. The threshold is set by `stale_after_seconds`, or by `--stale-minutes` on `python3 -m agentteams.coord_dashboard`; `agentteams --coord-dashboard` always uses 15 minutes. Queue age is now read from the enqueue time in the message id, so reclaimed leases no longer reset it.

### Fixed

- **`agentteams --enable-coord` writes a portable `.mcp.json` coord entry (`agentteams/cli/enable_coord.py`).**
  The Claude `.mcp.json` `agentteams-coord` entry now uses the launch command of
  `agentteams/templates/mcp/agentteams-coord.json` (`agentteams --serve-mcp coord --project .`) with the team
  pinned through `AGENTTEAMS_COORD_TEAM`, instead of `sys.executable` (an absolute interpreter path that leaked a
  home path into a file that may be committed). An existing entry in the old form is replaced in place,
  idempotently, and other servers are kept. New public helper `coord_mcp_entry(team_id)`.

### Added (`--enable-coord`: live Antigravity MCP config)

- **`agentteams --enable-coord` now writes Antigravity's live coord MCP entry.** For each repository with an
  `.agents/` directory it merges `agentteams-coord` into `.agents/mcp_config.json`, using the launch command of
  `agentteams/templates/mcp/agentteams-coord.json` (`agentteams --serve-mcp coord --project .`, with
  `AGENTTEAMS_COORD_TEAM`). No interpreter or home path, symlinks refused, `--dry-run` honoured, other servers kept,
  idempotent. New public helper `antigravity_coord_mcp_entry`. The Antigravity plugin bundle stays deferred.

### fixed (instruction budget scan: unreadable files are reported, not counted as 0 bytes)

- `budget.scan_instruction_budgets` (used by `--doctor`) now reports a root `AGENTS.md` or `.agents/rules/*.md`
  file it cannot read as a warning finding. Before, it counted the file as 0 bytes and said nothing, so an
  unreadable oversized file passed the size check.
- `budget.agents_md_budget_warning` raises `TypeError` when `text` is not a string, and its docstring now says
  that an authorization fence ending past the budget fails generation (#764).

### Fixed (F9 per-fence `--shrink-policy=halt`, retrieval reference preservation, & S-10 worktree docs)

- **F9-A — Per-fence hold-back under `--shrink-policy=halt` (`agentteams/fences.py`, `agentteams/emit.py`, `build_team.py`, `agentteams/cli/parser.py`, `agentteams/cli/exit_codes.py`, `docs_src/cli-reference.md`, `agentteams.1`):** Added `MergeResult.shrink_halted` (kept distinct from `sections_preserved` so `update.report.md` never reports halted fences as `preserved`); `_merge_fenced_content` now holds back unreleased shrinking fences and whole-body `content` migrations while still updating non-halting fences in the same file; `_shrink_notice_lines` writes `.lost.<sid>.md.agentteams-bak` sidecars only for replaced shrinking fences in partially-halted files; `emit.py` skips tail transforms and writes on full halt, never adds halted files to `result.unchanged`, emits content-bound `--shrink-allow <rel>:<sid>@<digest>` hints, and aligns dry-run parity; `build_team.py:_write_run_log` carries forward `file_hashes`, `front_matter_baseline`, `fence_baseline`, and `prompt_root_hashes` for `result.shrink_blocked` files.
- **F9-B — Brief-derived retrieval reference preservation (`agentteams/_retrieval_carry.py`, `agentteams/user_regions.py`, `agentteams/templates/universal/retrieval-integration.reference.template.md`, `retrieval-trigger-contract.reference.template.md`):** Kept the `content` fence ID (with explicit `SECTION MANIFEST` and markers) and added an unfenced `## Project-Specific Retrieval Notes` (`USER-EDITABLE` with `LIMITS` wording) section carried across `--overwrite` via `user_regions.CARRIED_HEADINGS`. On `--update --merge`, `carry_retrieval_edits` carries nothing when `fence_baseline.is_unedited` is true (including under `--no-backup`), carries added non-template/non-fresh paragraphs when `fence_baseline` proves user edits, and carries only non-canonical sections when no baseline exists — gated by `scan.scan_content(..., "retrieval-reference")` (refusing carry and saving the old body to `.lost.content` on high-severity findings).
- **S-10 linked-worktree documentation (`docs_src/cli-reference.md`, `agentteams.1`):** Documented under `--update`, `--check`, and `--verify-toolchain-group` that governed workspaces carrying `.agentteams/toolchain-group.json` invoke `s10_exempt_gate` → `toolchain_group.read_document` → `trust_root_base.read_committed` (`generate.py:252-253`), refusing linked git worktrees (`.git` file) and causing false S-10 drift/notices unless run from a full clone.

### added (coord: `bus.db` schema v2, no wiring — Phase 2 PR-1)

- **`agentteams/_bus_db.py`, new `agentteams/_bus_db_schema.py`.** PR-1 of `references/plans/2026-12-15-coord-hub-phase2-design.plan.md`. `bus_messages` gains the Protocol v2 columns (`correlation_id`, `in_reply_to`, `message_type`, `priority`, `expires_at`, `not_before`, `is_ack_reply`, `artifacts`, plus `enc_version`, `to_agent`, `from_agent` and the lease/nack/dlq bookkeeping columns), state `dlq`, indexes on `not_before` and `expires_at`, and `user_version = 2`. A 1.5.x database is migrated in place inside one `BEGIN IMMEDIATE` transaction (the `_migrate_idem_scope` pattern). `validate_encrypted_envelope` accepts `enc_version` 1 and 2 and refuses a v1 block whose envelope sets v2 routing fields (they would sit outside the AAD); AAD-bound `id`/`ts`/`expires_at` are stored verbatim. New `nack_bus_db`, `renew_lease_bus_db` and `expire_bus_db` follow `_coord_bus` semantics (loop-proof `dlq-bounce` in the same transaction); claims honour `not_before`, `expires_at` and priority. The Maildir drain carries the v2 fields. Nothing imports `_bus_db` yet. Tests: `tests/test_bus_db_v2.py`, including a Maildir/`bus.db` envelope-key parity test and a 1.5.x upgrade test.

### changed (coord: storage backend seam, no behaviour change — Phase 2 PR-2)

- **New `agentteams/_coord_backend.py`.** PR-2 of `references/plans/2026-12-15-coord-hub-phase2-design.plan.md`. One `CoordBackend` protocol (enqueue, claim, get, ack, nack, renew, expire, reclaim, inbox, eligible, correlation wait) bound to one team, with `MaildirBackend` (wraps `_coord_bus`) and `BusDbBackend` (wraps `_bus_db`). The MCP server, the `coord` CLI wrappers, the daemon, threads, stale watchdog, dashboard, fleet, dispatch and the `bus.db` drain now reach the bus through it; only `MaildirBackend` lists a Maildir bucket (a grep test enforces it). `AGENTTEAMS_COORD_BACKEND=maildir|dual|bus-db` selects the backend; the default is `maildir`, and `dual` / `bus-db` are refused ("not enabled until PR-3/PR-5"). The ack receipt writer moved to `write_ack_receipt`, so `_coord_bus.py` shrinks from 974 to 935 lines.
- **Security conditions for wiring.** C1: a backend's sender is its bound team; a `sender` argument is refused. C3: `_local_db.verify_ancestors` checks every ancestor folder up to `$HOME` (or `/`) through `O_NOFOLLOW`: no symlink, owned by the user (or root), not group/world-writable (a root sticky `/tmp` excepted); fails closed. C8: `BusDbBackend` refuses to construct under `AGENTTEAMS_COORD_EXCLUSIVE=1`, using the same check the MCP server now shares (`is_exclusive_profile`). The `bus.db` notify watermark is written only after its transaction commits. Tests: `tests/test_coord_backend_seam.py`, including a contract suite run on both backends.

### Added — coordination dual-write (Phase 2 PR-3)

- `AGENTTEAMS_COORD_BACKEND=dual` is now selectable (`bus-db` still refuses until PR-5). Maildir stays the source of
  truth: every write goes to Maildir first and the resulting envelope state is mirrored to `~/.agentteams/bus.db`;
  all reads come from Maildir. A mirror failure is logged and counted, never fails the Maildir operation, and is
  repaired by the next mirror of the same id. C1 (sender/recipient is the bound team) and C3 (ancestor walk) are
  enforced at the seam on the mirror path; `dual` is refused under the `exclusive` profile (C8).
- `agentteams --coord-backend-diff [--team-id T] [--json]` and `python -m agentteams.coord backend-diff` compare
  Maildir with `bus.db` by id, state and v2 fields; exit 0 on a match, 1 naming each differing id.
- The daemon's reclaim tick purges old `done` rows from `bus.db` in `dual` mode.
- `BusDbBackend` gains lease reclaim, the `agent` claim filter and clock override, and ack receipts
  (`agentteams/_bus_db_ops.py`). Encrypted ack replies on `bus.db` remain unsupported until PR-5.

### Security — `bus.db` hardening (PR-2 @security gate)

- `open_bus_db` / `open_bus_db_readonly` refuse under the `exclusive` profile themselves (C8), whatever the caller.
- `write_notify_watermark` walks its folder's ancestors (C3) and creates its temp file
  `O_CREAT|O_EXCL|O_NOFOLLOW` at `0o600`, refusing a planted symlink.
- `agentteams/_local_db.py` is pinned in the integrity manifest, with its seven verifiers in
  `references/redteam-verifiers.csv`.

### Added — coord notify watermark and macOS kernel wake (Phase 2 PR-4)

- Both coord backends (Maildir and the `dual` mirror) rewrite `~/.agentteams/bus/.notify/<team>.json` after every
  enqueue, claim, ack, nack, expire, reclaim and quarantine: after the Maildir rename, and in `dual` mode after the
  `bus.db` commit. It holds counts only (`{"pending":N,"seq":N}`), never an id or a subject (C2). A failed rewrite
  never fails the operation; the stale watermark is deleted so hooks fall back to the full check.
- One hardened writer for the notify folder: `_bus_db.write_notify_file` (C3 walk, `O_EXCL|O_NOFOLLOW`, `0600`).
  `write_notify_watermark` now uses it, and its temp name adds the thread id so two threads never collide.
- Every generated coord hook (Claude, Copilot, Codex, Antigravity examples, and the `--enable-coord` installs) starts
  with a POSIX-sh guard that exits without starting Python when the watermark shows nothing pending, its `seq`
  matches the `<team>.hook-seen` stamp `hook-check` writes, and no coordination or `new/` file is newer. Anything
  missing or invalid runs the full check (fail open).
- `wait_for_change()` wakes through `select.kqueue` (`EVFILT_VNODE` on `new/` and the watermark) on macOS; the
  250 ms poll stays as the fallback, and Linux keeps the poll (operator decision).

### fixed (coord: completion replies reach the agent that sent the task)

- **A reply that cannot be sent no longer fails the ack (`agentteams/_coord_bus.py`, `agentteams/_coord_backend.py`).** The ack used to fail and the finished task was redelivered when its lease expired. `coord_ack` now completes, with `reply.notified: false` and the cause in `reply.reason`.
- **The dispatcher leaves completion replies alone (`agentteams/_coord_dispatch.py`, `agentteams/coord_daemon.py`).** An unsigned ack reply was moved to `quarantine/`, where the assigning team never saw it. It now stays in `new/` for the team's agents and does not block signed work behind it; it is still not executed. Only the `is_ack_reply` flag exempts a message, not an `ack-reply:` idempotency key. `coord_enqueue` and the CLI now refuse that reserved prefix, and the outbox renames it; such a task got no completion reply and never counted as `STALE`.
- **Replies from a `bus.db` team carry `from_agent` / `to_agent`,** as Maildir replies do.
- **Template rule corrected (`cross-agent-coordination.reference.template.md`, `bilateral_handoff_protocol` `v=4`).** Only automatic ack replies and `dlq-bounce` messages go unanswered. An `in_reply_to` alone no longer makes a follow-up task or a question look like a status report. The stale-session prompt says the same, and the stale watchdog no longer pings for a reply that reports finished work.

### fixed (sandbox handoff and coord dashboard: failures and waits that went unreported)

- **`agentteams/sandbox_handoff.py`.** `write` now refuses a step in which another command follows an `a && b` list (new `ignored_checks`): bash ignores that failure, and the status check added after each step sees only its last command. Lists nested in `if`, a loop, `case`, `{ }`, a function or parentheses are not examined. A step that runs `exit 0` before the script is finished now reports `failed rc=66` instead of `ok`. The sandbox-handoff reference (fence v=7) describes both rules and corrects its note on `!`.
- **`agentteams/coord_dashboard.py`.** `STALE` no longer flags a message deferred with `not_before` before it is due (for at most 24 hours after it was sent, `MAX_DEFERRED_SECONDS`), and now counts an unread `blocked` ack reply, which the assigner has to resolve. The `--stale-minutes` help says which messages count.

### Fixed (coord: a message claimed for a named agent can be acked, renewed and nacked again)

- On a coord MCP server with no `--agent`, `coord_claim(agent="reviewer")` stamped the claim with `reviewer`, while
  `coord_ack`, `coord_renew_lease` and `coord_nack` identified the caller as `orchestrator` and were refused. The same
  instance id now proves ownership (`_coord_identity.check_claim_owner`). Another instance is still refused, and agents
  are still compared when either side has no instance id.

### Added — governance first in an existing `AGENTS.md`

- `agentteams --reorder-agents-md --project .` moves the seven generated governance sections of an existing root
  `AGENTS.md` to the top, after its notice and title, in the template's order. Antigravity reads only the first 24,000
  bytes, and `--update --merge` still never reorders a file, so older files could keep authorization rules past that
  limit. No section changes by a byte, and the only addition is one blank line wherever two pieces of text would
  otherwise run together; the command checks this before writing. It lists text separated from a rule and every section
  still past the limit, backs the file up and prints the diff. `--dry-run` writes nothing.
- It refuses, writing nothing, malformed or code-block fences, a file agentteams did not generate, governance that would
  still not fit and, unless `--accept-truncated-project-rules` is given, project rules that would end past the limit, or
  any line of other unfenced text or of a write-policy block that the move would push past it.
- `--doctor` warns when any of the seven sections ends past 24,000 bytes in the file on disk, and names the command.
- New integrity-pinned module `agents_md_order`; `orphan_fences` now shares its read and its backup-and-write step.

### changed (`claude`, `copilot-cli` and `antigravity` teams no longer get `references/runtime-handoffs.json`)

- **Delivery mode `"none"` for those three adapters (`handoff_delivery_mode()`).** No runtime read the file there.
  `agents-md`, `grok` (now set explicitly, not inherited from Claude) and `wasm` still get it.
- **`--update` deletes the old copy only when it is unmodified** (new `cli/retire_handoff_sidecar.py`): the build log
  must record it for the same framework with the same hash, and this run's backup must hold a verified byte-identical copy, so
  `--no-backup` keeps the file. A modified, unrecorded, symlinked, frozen or shared file is also kept. Each kept file
  gets a notice with the reason. `--dry-run` only reports.
- **Interop and conversion lose typed handoffs from these three sources.** Without the file, label, prompt, target and
  `send` cannot be recovered, so the new team is flat. `--interop-from`, `--sync-init` and `--convert-from` now print a
  `[HANDOFFS]` notice when that happens, and when a target cannot hold the source's handoffs. An existing
  `<agents dir>/../references/runtime-handoffs.json` is still read. Pinned sync keeps the hub's handoffs when a pin's
  file is gone, and does not re-render agent files because of handoffs they never hold (new module `handoff_sidecar`).

### Added — memory-index search through `local.db` (Phase 2 PR-6)

- `agentteams --hydrate-local-db` builds `.agentteams/local.db`, a disposable SQLite FTS5 copy of the memory index's
  sources, gitignored `workSummaries/` included. It is the only writer of that index; `--dry-run` writes nothing. New
  module `agentteams/_local_db_index.py` (pinned in the integrity manifest); new tables `fts_sources` and `fts_meta`.
- A lexical `--query-index` and the recall MCP server's `query_index` use `local.db` while it is current, and
  `memory-index.json` otherwise. With no `local.db`, behaviour is unchanged. `vector` queries always use the JSON index,
  and `memory-index.json` is still committed by default.
- **Staleness is by content.** Each query compares the current source list and every file's SHA-256 with those recorded
  at hydration. Any difference falls back to JSON with the reason on stderr.
- **The database only ranks.** A hit's title and snippets are extracted from its source file, from the same bytes that
  are hashed, so a planted `local.db` cannot supply text. Messages never quote it either: a SQLite or parse error is
  reported by name only.
- **Never committable.** Hydration writes nothing unless git confirms that the database, its sidecars and the quarantine
  files are ignored and untracked (`.agentteams/local.db*`). No answer from git is a refusal.
- **Corrupt databases are kept.** One is renamed to `local.db.corrupt` with its sidecars, since it may hold handoff
  cards. When a source is removed or excluded, the next hydration deletes the quarantine with that source's text.
- **Security conditions.** C3: ancestor folders are checked before the file is touched. C4: queries open `mode=ro` and
  create nothing, WAL sidecars included. C5: every term is quoted, at most 512 characters and 32 terms. C6: a file with
  an encrypted body or envelope is recorded by hash only. C9: non-POSIX hosts use the JSON index.
- Hydrating sets `.agentteams/` to mode `0700`.

### fixed (SQLite stores: concurrent processes lost rows and crashed)

- **Lost locks (`_local_db.py`, used by `bus.db` and `local.db`).** The file checks opened and closed the live
  database and its sidecars. Closing any descriptor of a file drops every lock the process holds on it, so SQLite's
  connections were silently unlocked: with several processes writing, some died with `SIGBUS`, acknowledged rows
  disappeared, and `local.db` reported "locking protocol". The checks now use `lstat` only, a loose mode is repaired
  without opening the file, and the header is read through SQLite. Every refusal is kept.
- **False failures.** A sidecar deleted while it was being checked no longer counts as hard-linked, and several
  processes may create the same database at once (`FileExistsError`, "database is locked").
- **Hydrating while `local.db` is in use (`_local_db_index.py`).** Hydration now works in rollback-journal mode from the
  start instead of switching to it after the commit, which failed with "database is locked" whenever a search was
  running. Hydrations of one project run one at a time; the second waits up to a minute, then says that another is
  running. If another process holds the database in WAL mode, hydration still succeeds with a warning.
- **Quarantine (`_local_db_quarantine.py`, split from `_local_db.py`).** A `local.db` is set aside only when a second,
  fresh connection also finds it corrupt and no connection has it open. An earlier `local.db.corrupt` that is still a
  readable database is never replaced; hydration stops and asks you to move it.

### Added (`--serve-mcp hub`: optional read-only MCP aggregate)

- **`agentteams --serve-mcp hub` serves the recall tools and two read-only coordination tools from one process**
  (`agentteams/mcp_servers/hub.py`): `query_index`, `query_code`, `coord_inbox` and `coord_verify_authority`, each
  answered by the `recall` or `coord-read` handler. The tool list is an explicit allowlist, so every coord write tool,
  `coord_wait`, `coord_read_pointer` and any tool added to either server later are refused. The hub writes nothing,
  fixes its team at launch and refuses to start under the `exclusive` profile, or in multi-team mode without
  `--allowed-teams`. It is opt-in: no catalogue entry, template or generated team refers to it.

### added (`bus.db`: message identity, claim ownership and a locked watermark)

Groundwork only: `AGENTTEAMS_COORD_BACKEND=bus-db` is still refused, and the default store is still Maildir.

- **Schema 3.** `bus.db` stores and returns `claimed_by`, and now also fills the existing `from_instance` and
  `to_instance` columns, in the envelope shape Maildir uses. An older database is migrated in place the next time it
  is opened for writing and keeps its rows; a read-only open works before that. In `dual` mode the mirror copies the
  three fields.
- **Ownership (`_bus_db_rows.py`).** `claim_bus_db` records the claimer; `ack_bus_db`, `renew_lease_bus_db` and
  `nack_bus_db` accept `agent`, `instance_id` and `force`, and call `_coord_identity.check_claim_owner` inside the
  transaction that makes the change. A caller that gives no identity works as before.
- **Watermark.** The `bus.db` writer uses the same refresh as Maildir (`_coord_notify.refresh_watermark`): the same
  per-team lock, a `seq` that only grows (it was `MAX(rowid)`, which could go down after a purge), written after the
  commit. A failed refresh no longer raises after a committed change; it is logged and the watermark is removed.

### fixed (bus claim interruption handling and quarantine notification — #818)

- `claim_specific_message` (`agentteams/_coord_bus.py`) now returns a claimed bus message to `new/` on any interruption (including `KeyboardInterrupt` or unexpected errors) via a `settled`/`finally` guard with `os.path.lexists`, preserves the original error if quarantine fails after moving the file, quarantines `RecursionError` payloads alongside `ValueError`, and refreshes notifications via `_coord_notify.refresh_quietly` after quarantining an unusable message. Also clarified retry-exhaustion wording in `docs_src/api-reference/coord-daemon.md` and `agentteams/_coord_fallback_runner.py`.

### added (`bus.db` as a primary store: built, not yet selectable)

`AGENTTEAMS_COORD_BACKEND=bus-db` is still refused. Its store, drain and rollback are built and tested, but several
readers still list Maildir directly and would miss its messages, so a later release (PR-5c) routes them through the
storage seam first and only then makes it selectable: the daemon's `--runner` dispatch, its idle-session wake-ups,
its turn-count dead-letter, the fleet status, the dashboard and the stale-session watchdog. The refusal now says this.
Nothing changes in `maildir` or `dual` mode: the daemon drains nothing and creates no `bus.db`, and the Maildir
watermark never opens `bus.db`.

- **The store (`_coord_busdb_backend.py`).** Claims, acks, nacks and renewals check the claimer as Maildir does
  (`agent`, `instance_id`, `force`). An ack reply is encrypted under the same settings as a Maildir message, so
  `bus.db` holds only its ciphertext. The sender is always the bound team (C1); it is refused under the `exclusive`
  profile (C8) and runs on POSIX only (C9).
- **Peers that still use Maildir (`_bus_db_transfer.py`).** Once `bus-db` is on, the daemon moves messages delivered
  to a team's Maildir `new/` into `bus.db` at startup and on every tick, keeping every field (`attempt` too); a crash
  midway, or two daemons at once, stores each message once. The watermark then counts both stores once, and the
  daemon's `--fallback-runner` worker serves `bus.db` messages.
- **Rollback.** `export_maildir` writes every pending and claimed message back to Maildir, ciphertext unchanged, and
  a second run changes nothing. It gets a command with PR-5c: until then there is no primary `bus.db` to roll back.
- **Fixes in `bus.db`.** A dead-lettered message no longer sends a bounce to `coord-watchdog`. An ack no longer writes
  its outcome into the message's `status`, which is part of the encrypted message's bound data. The drain no longer
  resets `attempt`, and it leaves a file addressed to another team where it is instead of readdressing it.
  `backend_diff` also compares `to_instance`, `from_instance` and `claimed_by`.
- **Watermark removal.** When a watermark refresh fails, the stale file is now removed only through a verified notify
  folder (ancestors checked, the folder opened without following a symlink, the unlink relative to it). Before, a
  symlinked notify folder or ancestor could have the removal land outside it.

### fixed (local.db follow-ups from the review of #815)

- **A search no longer writes `local.db-shm`.** When a writer crashed and left `-wal` and `-shm` behind, a search
  rebuilt the WAL index in the `-shm` file. Searches now open it read-only (`readonly_shm`); with no other process
  holding it, SQLite rebuilds the index in the search's own memory. A search beside a live WAL connection still reads
  `local.db`, and the next hydration recovers the database as before.
- **The header connection is hardened** like every other one (`trusted_schema=OFF`, defensive mode).
  `header_is_damaged` now treats SQLite's `SQLITE_CORRUPT` on the header as "not damaged" and leaves the verdict to
  hydration's own connections, since defensive mode cancels the `writable_schema` that tolerated a database growing.
- **`is_wal_mode` reads one page.** It copied the whole database (`serialize`) on every search that found no
  sidecars: 16 ms and 52 MB for a 52 MB database, now 0.2 ms whatever the size. It also counts a non-empty stray
  `-wal`, which a read would have opened while creating a `-shm`.
- **The quarantine's lock check cannot hang.** A child that does not answer within 30 seconds is killed, and the
  database counts as in use, so it is not set aside.
- **Nothing under `.agentteams/` is a memory-index source**, whatever the brief, `.gitignore` or a symlink says.
- **Retired `runtime-handoffs.json` wording (review of #804).** With `--no-backup`, the `--update` notice also says
  that later updates keep the file, since that run's build log no longer records it. The handoff-sidecar page
  names the folders checked for a symlink instead of saying no part of the path may be one.
- **`--include` means `--include-claude` again.** Since `--include-prev-digest` (#765) argparse refused it as
  ambiguous on every Python version; it is now a hidden alias. CI missed it because `tests/test_key_retirement.py`
  is skipped without the `signing` extra, so the check also lives in `tests/test_agent_doc_sync.py`.

## [1.6.1] - 2026-12-16

Patch release on the `release/1.6` line: backports #760 (Goose re-render widening and hardening preservation) and #773 (F9 per-fence `--shrink-policy=halt` hold-back and retrieval-reference preservation) from dev.

### fixed (Goose team-builder grant scoping and cross-framework control-plane protection)

- **Native Goose `team-builder.yaml` grant scoping (`frameworks/goose.py`, `templates/builder/team-builder-goose.template.md`).** `GooseAdapter.render_builder_file` now honors `goose_tool_scoping: "grant"` even when `write_policy` is disabled or scoped away via `write_policy_frameworks`, and `team-builder-goose.template.md` declares `tools: ['read', 'edit', 'search', 'execute', 'todo']` — preventing native `--framework goose --update` from widening a `--sync`-projected `team-builder.yaml` back to unscoped `developer`.
- **Shared `.agentteams` control-plane protection across `write_policy_frameworks` (`analyze.py`).** When `brief.write_policy == "orchestrator-only"` is active on sibling frameworks via `write_policy_frameworks`, native renders of excluded frameworks (e.g., Goose or Claude when `write_policy_frameworks: ["codex"]`) now set `control_plane_protect: True`, keeping `.goose/sandbox.sb` (`/.agentteams`, `/.goose/recipes`) and Claude `denyWrite`/`Edit` rules aligned with `--sync` (fail-closed).
- **Unfenced merge hardening preservation (`_hardening_merge.py`, `emit.py`, `frameworks/goose_recipe_merge.py`).** `--update --merge` now union-preserves project-added `permissions.deny` / `sandbox.filesystem.denyWrite` entries in `.claude/settings.hooks.example.json` and missing `WORKSPACE_ROOT` write-deny subpaths in `.goose/sandbox.sb` (with operator notices), and `reconcile_extensions` refuses to silently widen scoped `available_tools` to unscoped grants or drop `agentteams_readfs`.
- **Codex role-gate warning & cross-surface glob preservation (`frameworks/codex.py`, `frameworks/_agents_dir_rewrite.py`).** `_READING_UNDER_ROLE_GATE` retains the explicit `sandbox_mode` non-enforcement warning, and `_OTHER_SURFACE_RE` preserves standalone `.github/agents/*.agent.md` globs from being rewritten to `.codex/agents/*.agent.md`.
- **`--doctor` hardening regression checks (`doctor.py`).** Added a `Hardening regressions` section flagging missing `.goose/sandbox.sb` control-plane denies, missing `.claude/settings.hooks.example.json` `deny`/`denyWrite` entries, and widened `.goose/recipes/team-builder.yaml` tool grants.

### Fixed (F9 per-fence `--shrink-policy=halt`, retrieval reference preservation, & S-10 worktree docs)

- **F9-A — Per-fence hold-back under `--shrink-policy=halt` (`agentteams/fences.py`, `agentteams/emit.py`, `build_team.py`, `agentteams/cli/parser.py`, `agentteams/cli/exit_codes.py`, `docs_src/cli-reference.md`, `agentteams.1`):** Added `MergeResult.shrink_halted` (kept distinct from `sections_preserved` so `update.report.md` never reports halted fences as `preserved`); `_merge_fenced_content` now holds back unreleased shrinking fences and whole-body `content` migrations while still updating non-halting fences in the same file; `_shrink_notice_lines` writes `.lost.<sid>.md.agentteams-bak` sidecars only for replaced shrinking fences in partially-halted files; `emit.py` skips tail transforms and writes on full halt, never adds halted files to `result.unchanged`, emits content-bound `--shrink-allow <rel>:<sid>@<digest>` hints, and aligns dry-run parity; `build_team.py:_write_run_log` carries forward `file_hashes`, `front_matter_baseline`, `fence_baseline`, and `prompt_root_hashes` for `result.shrink_blocked` files.
- **F9-B — Brief-derived retrieval reference preservation (`agentteams/_retrieval_carry.py`, `agentteams/user_regions.py`, `agentteams/templates/universal/retrieval-integration.reference.template.md`, `retrieval-trigger-contract.reference.template.md`):** Kept the `content` fence ID (with explicit `SECTION MANIFEST` and markers) and added an unfenced `## Project-Specific Retrieval Notes` (`USER-EDITABLE` with `LIMITS` wording) section carried across `--overwrite` via `user_regions.CARRIED_HEADINGS`. On `--update --merge`, `carry_retrieval_edits` carries nothing when `fence_baseline.is_unedited` is true (including under `--no-backup`), carries added non-template/non-fresh paragraphs when `fence_baseline` proves user edits, and carries only non-canonical sections when no baseline exists — gated by `scan.scan_content(..., "retrieval-reference")` (refusing carry and saving the old body to `.lost.content` on high-severity findings).
- **S-10 linked-worktree documentation (`docs_src/cli-reference.md`, `agentteams.1`):** Documented under `--update`, `--check`, and `--verify-toolchain-group` that governed workspaces carrying `.agentteams/toolchain-group.json` invoke `s10_exempt_gate` → `toolchain_group.read_document` → `trust_root_base.read_committed` (`generate.py:252-253`), refusing linked git worktrees (`.git` file) and causing false S-10 drift/notices unless run from a full clone.

## [1.6.0] - 2026-12-15

### Added (coord Protocol v2 Phase A, persistent task-owner sessions, 3h/5m stale-session watchdog & post-production validator)

- **Protocol v2 Phase A (`P1`–`P3`) (`agentteams/_coord_bus.py`, `agentteams/_coord_crypto.py`, `agentteams/mcp_servers/_coord_tools.py`, `agentteams/mcp_servers/coord.py`, `agentteams/coord_daemon.py`):** Added `coord_renew_lease` (`30..3600s`), `coord_nack` (`retry_after_seconds` → `not_before` deferral or `permanent=True` → `dlq/` + bounce), backward-compatible Envelope v2 fields (`correlation_id`, `in_reply_to`, `message_type`, `priority`, `expires_at`), `enc_version=2` PQ-HPKE AAD binding (preserving `enc_version=1` AAD unchanged), `coord_wait(correlation_id=...)` thread filtering, priority ordering, TTL auto-expiry, loop-proof `dlq-bounce` notifications (`dlq-bounce` and `is_ack_reply` never re-bounce), and fixed `coord_daemon.poll_once()` `requeued` → `reclaimed` reporting.
- **Persistent end-to-end task-owner sessions (`P5` core, `agentteams/_coord_threads.py`, `agentteams/coord_daemon.py`):** Added `0o600` per-team `~/.agentteams/bus/<team>/active-threads.json` registry so `coord_daemon` creates one persistent conversation per thread (`correlation_id` / `handoff_id`), refreshes heartbeat on `coord_wait(correlation_id=...)`, suppresses duplicate `CreateConversation` calls (`action: "routed-to-persistent-agent"`), and retires threads on terminal `coord_ack`.
- **Cross-provider 3h/5m stale-session watchdog (`agentteams/_coord_stale_watchdog.py`, `agentteams/coord_daemon.py`):** Added `--stale-watchdog`, `--stale-hours` (default `3.0`), and `--stale-check-interval` (default `300.0`, enabled by default in `generate_launchd_plist()`) to sweep all providers every 5 minutes, prompt sessions/threads/messages inactive ≥3h with the 4-step closeout checklist (skipping `RUN_STATE_RUNNING` Antigravity sessions), and reset the 3h clock on ping in `0o600` `.stale-watchdog.json`.
- **`agentteams --update` propagation & post-production validator (`cross-agent-coordination.reference.template.md`, `agentteams/_coord_postprod_validate.py`, `scripts/validate-coord-protocol-v2.sh`):** Propagates Protocol v2, persistent task-owner, and stale-watchdog docs via `--update --merge`, and adds an end-to-end + `--live` post-production validator.

### added (`--migrate-decision-log --include-prev-digest`)

- **Opt-in `prev_digest` column migration (`agentteams/cli/decision_log_migrate.py`, `parser.py`, `parser_validate.py`):** Added `--include-prev-digest` for `--migrate-decision-log` to append `prev_digest` empty (payload-neutral, preserving existing signatures) for ledgers requiring the full 24-column hash-chained schema (e.g. `researchteam` survey ledgers), while keeping `prev_digest` opt-in by default.

### Added (multi-IDE overlays & hardened `coord_dashboard` IDE launcher)

- **Hardened `coord_dashboard` active/last-used IDE launcher (`agentteams/_ide_launcher.py`, `agentteams/coord_dashboard.py`, `--coord-dashboard`, `--coord-dashboard-port`, `--coord-dashboard-no-open`).** Replaced hardcoded Antigravity/VS Code AppleScript focus with an immutable 10-IDE `IDE_REGISTRY` (`antigravity`, `vscode`, `android-studio`, `positron`, `codex`, `claude`, `goose`, `grok`, `cursor`, `zed`), Tier (a) OS window/app z-order active IDE detection skipping browsers, Tier (b) atomic `0600` `~/.agentteams/bus/.last-ide.json` MRU (`O_NOFOLLOW`, `fstat` UID/mode/4 KiB cap) + OS last-used fallback + UI selector override, and loopback-only `POST /api/focus` enforcing `Host`, `Origin`, per-session `X-Coord-CSRF`, `Content-Type: application/json`, and canonical `realpath` fleet-repo equality.
- **Generalized `--ide <target>` inert overlay registry (`agentteams/ide_overlays.py`).** Subsumes `ide_android_studio.py` (`--ide android-studio`) and adds Wave 1 (`positron`, `codex`) and Wave 2 (`claude`, `goose`, `grok`) inert `*.agentteams.example*` overlays with read-only `coord-read` + `coord_inbox`/`coord_verify_authority` on IDE-global examples, cross-project exposure warnings, and `--doctor` advisories.
### changed (AGENTS.md: governance sections first, so Antigravity's 24,000-byte read limit keeps the authorization rules)

- `copilot-instructions.template.md` now puts the generator-fixed governance first, right after the title:
  `constitutional_core`, the Constitutional Rules (the fenced `constitutional_rules_baseline` in a root
  `AGENTS.md`), the four authorization fences (`toolchain_group_rule`, `github_management_rule`,
  `dev_merge_rule`, `session_work_rule`) and `governed_workspace_term`. The brief-derived sections (overview,
  directories, outputs, roster, tone, authority, source repositories), Style Rules and Project-Specific Rules
  follow. The SECTION MANIFEST comment moved from the top to after the governance block.
- Fence text is unchanged byte for byte (`constitutional_core` included), and no fence's `v=` changed: the
  fence conventions raise `v=` for a content revision, and nothing reads `v=` for position.
- On the five example teams, `session_work_rule` used to end at 26.8 to 29.0 KB, so Antigravity lost it. It now
  ends at about 19.8 KB, and `governed_workspace_term` at about 20.7 KB. The total size is unchanged (the
  reference team is still 28,529 B).
- Generation now fails, before writing anything, when a rendered root `AGENTS.md` has an authorization fence
  that ends past 24,000 bytes (`budget.authorization_fence_errors`). The total-size warning above 24,000 bytes
  stays a warning.
- The agents-md target still strips the SECTION MANIFEST comment, wherever it sits.

**Migration.** Every deployed team reports template drift for its instruction file until it is updated.
`--update --merge` does not reorder sections in an existing file: it replaces each fence's body in place, and
adds only missing fences at their render position (`fences._insert_section_at_render_position`, "existing
content is never reordered"). A deployed `AGENTS.md` therefore keeps its old order, and its authorization fences
past 24,000 bytes, after a merge. The new hard error checks only the fresh render, so it does not block that
update. To get the new order, move the governance fences up by hand (whole fences, markers included), or save
the file's Project-Specific Rules text, remove the file and regenerate it.

### changed (mass/wave update operator scripts: single upfront approval default)

- **Generated templates and fleet-update docs (`sandbox-handoff.reference.template.md` `v=5`, `agent-updater.template.md`, `docs_src/update-lifecycle-guide.md`, `docs_src/cli-reference.md`).** Multi-repository / mass / wave update operator scripts now default to a **single upfront operator confirmation** covering the full wave (render + commit + push + PR creation on update branches), while preserving agent-session refusal, interactive TTY, fail-closed input/SHA-256/CLI version verification before confirmation, `WARN`/`REVIEW` review protection, and separate live operator approval per merge into `main` / `release/*`.

### Fixed (coord message bus: agent-level routing and idle-wakeup reliability)

- **Agent-level message addressing (`to_agent` / `from_agent`).** Added optional slug-validated `to_agent` and `from_agent` fields to `_coord_bus.enqueue_message`, `coord` CLI (`enqueue --to-agent/--from-agent`, `inbox --agent`, `claim --agent`), MCP `agentteams-coord` (`coord_enqueue`, `coord_inbox`, `coord_claim`), `hook_check` notices, and `dispatch_next` runner environment (`AGENTTEAMS_COORD_TO_AGENT` / `AGENTTEAMS_COORD_FROM_AGENT`).
- **Daemon idle-wakeup reliability (`coord_daemon.py`, `coord_agy_hook.py`).** Eliminated head-of-line blocking in `poll_once()` when earlier `new/` messages are already recorded in `wakeups.json`, preserved non-empty `ls_address`/`project_id`/`conversation_id` in `active-session.json` across hook invocations, sanitized `to_agent` in `build_c4_wakeup_prompt()`, logged daemon wakeup/dispatch errors to `stderr`, and added `idle_wakeup`/`execute` options to `generate_launchd_plist()`.
### docs (API reference: collab-watch, user verify keys and rules projection gaps)

- **`collab_watch`.** Public-surface rows for `respond`, `respond_install`, `publish`, `publish_git`, `workspace`
  and `snapshot`; the collab-watch command line (`build_parser`, `snapshot_config`, `respond`, `autosend-activate`) on
  the `cli` page.
- **`user_verify_keys`, `rules_projection`.** `read_anchor` and `write_anchor`; `CODEX_BUDGET_BYTES`,
  `ANTIGRAVITY_BUDGET_BYTES` and `POINTER_AGENTS`.

### added (orphaned co-owner fences in the shared AGENTS.md)

- **`--doctor`.** The Shared AGENTS.md section warns about a `grok_runtime`, `antigravity_runtime` or
  `codex_write_policy` fence with no trace of its framework left (sync pin, build log, agents or top-level dir), which the
  owner's re-render would otherwise carry over for ever. WARN only.
- **`--prune-orphan-fences FENCE_ID [...]`.** Removes the named orphaned fences from the root `AGENTS.md`, leaving
  every other byte and the file mode unchanged; backs the file up first, prints a unified diff, honours `--dry-run`;
  `codex_write_policy` is never removed (`--doctor` says to remove it by hand). Refuses a still-rendered, unknown, duplicated, unbalanced, nested or
  code-block fence and a symlinked, non-regular or non-UTF-8 file. New `orphan_fences` module (I/O only);
  `_agents_md_ownership` gains `orphaned_co_owner_fences`, `rendered_from_evidence` and `remove_co_owner_fence`, and
  `atomicio.replace_no_follow` an optional `mode`; `orphan_fences` joins `ENFORCEMENT_MODULES` (re-record the manifest).
### changed (root AGENTS.md size: a generation warning, a ratchet, and a smaller generator-fixed part)

- **Size warning.** When a rendered root `AGENTS.md` is over the 24,000-byte instruction budget
  (`ANTIGRAVITY_BUDGET_BYTES`, the constant `--doctor` already uses), generation prints one warning naming the size,
  the budget and the three largest sections. It never fails generation: a team's brief and operator text can push
  any file over, so the budget cannot be guaranteed.
- **Ratchet.** `tests/test_agents_md_size_ratchet.py` pins the generator-fixed bytes of a fully co-owned
  `AGENTS.md` for the reference brief (28,529 B, from 30,911 B). Lower the baseline when you shrink it; raising it
  needs a reason.
- **Grok and Antigravity notes moved to their rules files.** The `grok_runtime` fence (now `v=3`) and the
  `antigravity_runtime` fence (now `v=2`) are short pointers; the detail lives in
  `.grok/rules/agentteams-grok-runtime.md` (new; Grok loads `.grok/rules/*.md`) and in the always-on
  `.agents/rules/agentteams-antigravity-runtime.md`. `codex_write_policy` and the four authorization fences are
  unchanged.
- **Tighter wording, same rules.** The header line, `tone_and_style` (`v=2`) and `governed_workspace_term` (`v=2`)
  are reworded without dropping any obligation. `constitutional_core` is unchanged.
- **Existing teams** show template drift on these sections until `agentteams --update`.

### added (vulnscan completeness: CISA KEV/EPSS, GitHub Actions, Go stdlib, PyPI yank, and L1 hardening)

- **Active-exploitation enrichment (`vulnscan/kev.py`, `_http.py`, `report.py`, `daily.py`, `__main__.py`).** Adds opt-in CISA KEV (`--kev` / `check_kev`) and FIRST EPSS (`--epss` / `check_epss`) enrichment over HTTPS (`www.cisa.gov`, `api.first.org`). Direct `CVE-*` IDs and OSV `aliases`/`upstream` matching KEV are escalated to `CRITICAL` (rank 4), force `EXIT_FINDINGS`, and void signed `known` waivers; feed outages fail closed (`feed_errors`, exit 3).
- **GitHub Actions workflow scanning (`vulnscan/actions.py`, `manifests.py`, `engine.py`, `report.py`).** Discovers `.github/workflows/*.y(a)ml`, queries OSV's `GitHub Actions` ecosystem (catching `GHSA-*` and `MAL-*` advisories), and flags mutable non-40-char-SHA action refs as `LOW`.
- **Go `stdlib` and PyPI yanked checks (`vulnscan/lockfiles.py`, `runtimes.py`, `osv.py`).** Emits `("Go", "stdlib", version)` from `go.mod` 3-part `go`/`toolchain` directives, adds `runtimes.go_stdlib_advisories()`, and adds `osv.pypi_yanked()`.
- **Hardened `L1-audit.sh`.** Escalates `>72h` stale apt/dnf metadata to `HIGH`, flags wildcard-bound internal services (`2375` `CRITICAL`; `2376`, `6379`, `5432`, `3306`, `27017`, `11211`, `9200` `HIGH`), checks `sshd_config` for `PermitRootLogin yes` (`HIGH`) and `PasswordAuthentication yes` (`MODERATE`), and checks `/etc/ld.so.preload` and executable `.pth` files with suspicious primitives. Ten modified pinned modules are re-recorded in `references/enforcement-integrity.json`.

### security (Phase 2 storage modules hardened; still not wired in)

- **Safe open (`_local_db.py`, shared by `_bus_db.py`).** The database, its `-wal`/`-shm`/`-journal` files and the parent folder are checked through `O_NOFOLLOW` handles (no symlinks, hard links or foreign owners); new files are created `O_EXCL` at `0o600`; after connecting, the file identity is re-checked and the schema is checked against an allowlist of names and kinds (no triggers or views). `trusted_schema=OFF` always; `SQLITE_DBCONFIG_DEFENSIVE` where Python exposes it. Non-POSIX platforms are refused.
- **Readers do not write (`_local_db.py`, `_bus_db.py`).** Read functions open `mode=ro`, never create the database or a table, and refuse loose modes instead of fixing them. Reading a WAL-mode database with no sidecars still creates an empty `-wal` and `-shm` at `0o600`.
- **FTS5 queries are literal (`_local_db.py`).** Each term is phrase-quoted; a query over 512 characters or 32 terms is refused.
- **Bus (`_bus_db.py`).** An encrypted envelope must carry verifiable ciphertext and an empty body, and its subject is stored as `[encrypted]`. Idempotency keys are unique per (sender, recipient); an existing `bus.db` is migrated in one transaction. A colliding message id or an invalid envelope is logged and skipped by the Maildir drain. New `purge_done_bus_db()` (not yet called).
- **Schema validator (`_schema_redos.py`).** Every keyword value is type-checked and non-finite numbers are refused (fail closed). The ReDoS check walks the parsed pattern and rejects nested, alternated and overlapping quantifiers (all sets overlap under `IGNORECASE`), lookarounds and backreferences; matched input is capped at 1,024 characters. It is a first filter: the `multiprocessing` timeout guard remains required.
### fixed (a brief-driven tightening is no longer refused under `--shrink-policy=halt`)

- Setting `github_management: false` shortens the `github_management_rule` fence. Under `--shrink-policy=halt` that read as a shrink, and the instruction file's write was refused, so the team kept the permissive GitHub-management rule. A template-authoritative fence whose on-disk block matches the render agentteams recorded writing is now released under `halt`, as it already was under `preserve`. An edited or unrecorded fence still halts, the shrink notice still prints, and the old body still goes to the `.lost` sidecar.

### fixed (Goose and an Antigravity-owned `AGENTS.md`)

- **Goose leaves an Antigravity-owned `AGENTS.md` untouched (`frameworks/_agents_md_ownership.py`).** A root `AGENTS.md` generated for Antigravity was not among the owners Goose refuses to replace, so a Goose render overwrote it. It is now refused with the same notice as a Codex- or Grok-owned file. The module is integrity-pinned and its pin is re-recorded.
### fixed (render defects reported by researchteam)

- **Goose keeps the delegation to a legacy tool recipe (`frameworks/goose.py`, `cli/render_pipeline.py`).** Under `--update --merge` and `--check`, the orchestrator keeps its `sub_recipes` entry for a legacy tool-agent recipe (`tool-<name>.yaml`) while that file is still on disk, and prints a notice that the recipe is legacy and no longer regenerated. `--overwrite`, or deleting the file, retires it. Before, the merge dropped the delegation without saying so.
- **Cross-surface agents-directory lists are left alone (`frameworks/_agents_dir_rewrite.py`; Codex, agents-md, WASM, Grok, Antigravity).** The rewrite of `.github/agents` to the adapter's own agents directory no longer touches a line that also names another surface's agents directory (the security agent's agent-file list, the governed-workspace definition, the agent-updater sync note, the navigator's search order), so Copilot is no longer dropped from those lists. Own-team references are rewritten as before. `frameworks/wasm.py` is integrity-pinned and its pin is re-recorded.
### added (brief field `control_plane_protect`)

- **`control_plane_protect` (boolean, opt-in) (`control_plane_field.py`, `analyze.py`, `multi_sync.py`, `frameworks/_control_plane_protect.py`, `doctor.py`).** Emits the control-plane write protection (`.agentteams/` and the agent files: Claude `denyWrite` and `Edit` rules, the Goose Seatbelt and Linux-runner deny) for every framework a brief renders, without the `orchestrator-only` tool narrowing. Before, `write_policy_frameworks` left a natively rendered, scoped-out framework unprotected while a hub sync of the same brief protected it. Only `true` has an effect (`false` is the same as absent); a non-boolean value is refused at generation and in hub sync. The rules are emitted only where an OS sandbox is requested and are in force once the emitted settings are merged or the profile is wired. Codex output is unchanged; Grok and Copilot are advisory. `--doctor` gains a "Control-plane protection" section. Default renders are unchanged. `_control_plane_protect.py` is integrity-pinned and its pin is re-recorded.
- **Two modules join the integrity pin list (`integrity.py`).** `control_plane_field.py`, which decides whether that protection is on, and `hook_guard.py`, the Antigravity `PreToolUse` shim (the antigravity-fit request asked for it to be pinned).

### added (Phase 2 storage modules: partitioned SQLite, Maildir drain, exclusive-profile guard, bounded schema validator; not yet wired in)

- **Workspace-local SQLite WAL+FTS5 (`agentteams/_local_db.py`).**
  Stores strictly repo-local `fts_corpus` (BM25), compact intra-team `handoff_cards`, and `conversation_entries` in `0o600` `.agentteams/local.db` (a `0o077` umask held only around connect and setup, covering `-wal`/`-shm`), with opt-in `export_memory_json()` for CI/schema consumers during deprecation.
- **Cross-repo SQLite WAL bus (`agentteams/_bus_db.py`).**
  Stores cross-repo `bus_messages` with an idempotency key unique per (sender, recipient), atomic `UPDATE ... RETURNING` lease claims, W49 PQ-HPKE ciphertext-only storage + `redact_encrypted_receipt()`, Maildir-to-`bus.db` compatibility drain (`drain_maildir_to_bus_db()`), and 1-line atomic JSON watermarks (`~/.agentteams/notify/<team>.json`).
- **POLA `exclusive`-profile exclusion (`agentteams/mcp_servers/coord.py`) & ReDoS-bounded validator (`agentteams/_schema_redos.py`).**
  Fails closed on all cross-repo bus calls when `AGENTTEAMS_COORD_EXCLUSIVE=1` (`exclusive_profile=True`); adds fail-closed in-process schema validation with a parse-tree ReDoS filter (a first filter, not a guarantee) while preserving `multiprocessing` V5 fallback for unsupported keywords.

## [1.5.6] - 2026-12-13

Security patch release on the `release/1.5` line (GHSA-56wg-549p-hvwm).

**Affected releases:** 1.5.5 and earlier, wherever the signed merge or toolchain authorizations are in use. **Upgrade:** `pip install "agentteams @ git+https://github.com/jlcatonjr/agentteams.git@v1.5.6"`, then commit your team's `references/authorized-verify-keys/*.pub.pem` to the default branch if they are gitignored.

### security (a signed authorization and its verify key count only as merged on the default branch)

- The signed merge authorizations (`.agentteams/dev-merge-authorization.json`, the managed-merge file) and the first-party toolchain group were verified against keys read from the working copy. An uncommitted verify key, plus a file signed with it, passed `--merge-pr` and the S-10 cooldown lift. Each file, and the verify key it names, must now be byte-identical on the repository's default branch (`origin/HEAD`, else `origin/main`/`master`, else a local `main`/`master`). A file that is missing there or differs is refused, and a repository without a resolvable default branch fails closed. **Operator workflow change:** a newly signed authorization or newly provisioned key takes effect only after it is merged to the default branch. The check also refuses a symlink on the path, a nested repository or submodule, a `.git` that is a file (a linked worktree) or that git cannot read, and a path outside any git repository; run gated verbs from a full clone. **Consumer action:** a team whose agents directory is gitignored must un-ignore `references/authorized-verify-keys/*.pub.pem` (public keys) and commit them; the refusal says so. This repository now tracks its two verify keys. Reported by infrastructure-management (Q7).

## [1.5.5] - 2026-12-13

Adds the two hotfixes that went to main after 1.5.3 (#743, #747), which 1.5.4 lacked, and #749.

### added


- **Android Studio IDE overlay (`--ide android-studio`) and `--doctor` checks (#749).** Emits inert configuration
  examples under `.android-studio/` (`mcp.agentteams.example.json` with `trust: false`, explicit `includeTools`,
  `agentteams --serve-mcp coord --project <root>` and the team pinned through `AGENTTEAMS_COORD_TEAM` from a
  validated `--team-id`; `aiexclude.agentteams.example`; and `README.md`) without touching live IDE profiles or repo-root
  `.aiexclude`. `acp.agentteams.example.json` is intentionally omitted per the B3 confinement gate fallback (users are
  directed to the Claude Code JetBrains plugin `27310` or integrated terminal). `--doctor` detects Android/JetBrains
  workspaces (`.idea/`, `.android-studio/`, Gradle files) and warns on `.vscode/mcp*.json` vs. IDE-global `mcp.json`,

### fixed

- **Installed gate-hook digests re-pinned (#743).** The integrity manifest records the current
  `constitutional-gate.py` template digest; 1.5.4 carried the stale one, so an installed current hook reported drift.
- **README streamlined (#747).**

## [1.5.4] - 2026-12-13

Backport of #741, #742 and #745 from dev.

### added (collab-watch: start the chosen agent when a coauthor commits or a blocker clears; off by default)

- **`all_branches`.** A repository can watch every branch from the branch listing instead of a fixed list. The first
  listing is a silent baseline; new and rewritten branches are compared from `base_branch`; `dependabot/` and
  `renovate/` are skipped by default; `limits.max_compares_per_run` (default 20) bounds the compares per run.
- **The responder (`respond`).** The poll queues the ids of a coauthor's own commits (the committer decides; GitHub's
  `web-flow` counts as the author) and of cleared blockers. A second service, installed from the same snapshot,
  starts the agent the operator chose at install (`claude-code`, `codex` or `copilot-cli`; Goose refused) in the
  configured workspace with a fixed prompt naming a batch file of ids and links. The agent gets no GitHub or git
  credentials, carries the new `AGENTTEAMS_AGENT_SESSION` marker, and is bounded by a daily cap and a timeout.
  Replies are drafts; `send` stays operator-only. In a governed `governance_dir` it needs the operator's Ed25519
  grant `collab-respond:<team_repo>:<manifest sha256>` (30-day sunset). SEC-2026-12-12-collab-watch-respond-design.
- **`autosend` (collab-watch, off by default, governed only).** After the responder's agent exits 0 before its
  timeout, a non-agentic poster (`collab_watch/publish.py`, `publish_git.py`, integrity-pinned) posts its replies and
  pushes its uncommitted changes to a new `collab-watch/<run-id>` branch with the operator's pinned `gh`, after design
  revision 8's checks P1-P10: a run binding in the state dir (clean workspace, HEAD and refs unchanged), targets only
  from the batch copy, no-follow single reads, an isolated poster-owned bare repository and literal GitHub URL with
  `gh auth git-credential` as the only credential path, refused paths and content, a conservative CI gate on the
  parent's workflows, a visibility rule, one automatic reply per thread, daily caps raised before sending, and the
  operator's Ed25519 grant `collab-autosend-target:<owner>/<repo>:<manifest sha256>` (30-day sunset) activated by the
  new operator-terminal verb `autosend-activate`, which writes an anchor in the user verify-key store. Every comment
  ends with a fixed disclosure line. The fetch allowlist gains `repos/<owner>/<repo>` (visibility); the responder's
  workspace git-config refusal adds `filter.*`, `diff.*`, `core.fsmonitor`, `gpg.*` and `core.editor`.
### fixed (coord heartbeat read)

- **`coord_daemon.read_heartbeat`.** Opens the heartbeat with `O_NOFOLLOW|O_NONBLOCK`, requires a regular file, caps reads at 64 KiB, and treats a non-object as stopped, so a symlinked, FIFO or malformed heartbeat cannot hang or mislead the daemon.

## [1.5.3] - 2026-12-12

Security patch release on the `release/1.5` line; it also carries the fixes merged to `main` since 1.5.0.

**Earlier 1.5 tags carry none of this.** `v1.5.1` names the same commit as `v1.5.0`. `v1.5.2` names `main` as it
was after the vulnscan `pipx` fix (#727) and still reports version 1.5.0; it has none of the security fixes below.
Tags are immutable, so all three stay. Install `v1.5.3`.

### security (a waiver for an action whose HALT was retracted needs a log anchor)

- **New waiver column:** `decisions_tip`, the chain digest of the decisions log's last row when the waiver is
  issued. It is signed (appended to the payload as `|decisions_tip=<digest>`) only when non-empty, so existing
  waivers keep verifying.
- **After a retraction:** once the decisions log holds an accepted retraction of a HALT that blocked an action (on
  the action, a family it belongs to, or a `derives_from` ancestor), the destructive-action gate accepts a waiver for
  that action only when its `decisions_tip` names exactly one row of a chained log, outside a legacy unchained
  prefix, with no such retraction after it. Gates whose HALT checks cover further ids (`--merge-pr`'s merge
  families) apply the same check over those ids. The waiver check now runs after the HALT checks and through this
  void check, never before it; an open HALT is still checked first of all. When the newest unspent row matching
  the action is itself a HALT that was retracted, even an anchored waiver is refused until a new decision row is
  recorded, as before. A row marked spent is not selected, also as before, and the anchor check then applies alone.
- **Who notices:** a team that relies on an unanchored waiver for an action whose HALT has been retracted: the gate
  now refuses it, and a new anchored waiver is needed (the security hardening guide shows how). A waiver for an
  action with no retraction works as before. The stale-intelligence gate's waivers are unchanged.
- **Newly accepted, one case:** a waiver signed over the anchored payload (`|decisions_tip=<digest>` appended) now
  verifies; making one needs the waiver signing key. Everything else only refuses more.

### security (a decision row may appear only once, and each use of a clearance is recorded as its own row)

- **One row, once:** every gate now refuses a decisions log in which a signed PASS or CONDITIONAL PASS row appears
  more than once (the same signed payload and signature; the signature is compared as the verifier reads it, so
  hex case does not make two rows different). The refusal, `--verify-integrity` (which fails) and
  `--migrate-decision-log --dry-run` name both rows and their file lines. To recover, the operator removes one
  copy outside any agent session (an agent must not edit the decisions log). Keep the copy whose `consumed` cell is set
  if either copy has one, so a clearance spent before the upgrade does not become usable again; otherwise remove the
  later copy. Commit the log first so the removal is a one-row diff, record the reason, then confirm with `--verify-integrity`, since on a chained log removing a row can
  break a link. To record the same decision twice on purpose, give the second row a distinct timestamp. Unsigned rows
  are not compared.
- **A use is its own row:** spending a clearance still sets the row's `consumed` cell, and now also appends a `USED`
  row through the append-only log writer. It repeats the clearance's action id, names the clearance (a sha256 of its
  signed payload and signature) in `conditions_verified`, and carries the chain link in `prev_digest` where the log
  has that column. A clearance is spent while either record says so. The gate, the sandbox spent-row check and the
  migration's list of rows it would revoke all read a `USED` row as spent, and none of them takes a `USED` row for
  the newest decision on an action. Spending, including the exact path a caller's own row check uses (`--reconcile-apply`),
  marks only the row the gate selected (the same row identity) and refuses when that row has been spent since the
  gate read it; it never spends another row in its place.
- **Who notices:** a team whose log already holds a repeated signed clearing row, because every gate refuses until
  the repeat is removed. This includes a signed log without a `prev_digest` column whose rows carry date-only stamps,
  where the same PASS was recorded twice on one day: the two rows are identical. Anyone reading the log sees one
  `USED` row per spent clearance. A sandbox exception-registry entry bound to a decision row whose signature was
  written by hand in upper case no longer matches its row and lapses; a freshly signed decision for the relaxation
  replaces it on the next render.
- **Newly accepted, one case:** the sandbox spent-row check (`spent_off_decision` and the stale-evidence excuse)
  accepts a `USED` row recording the use where it used to require the `consumed` cell. Both records are unsigned.
  Everything else only refuses more. The limits are in the known-limitations page.
### security (key retirement now applies to the user-level verify-key store)

`--retire-verify-key` (added in 1.4.0) did not reach keys loaded from `~/.config/agentteams/verify-keys/`:
MCP direct grants and vulnscan grants, known records, publish grants and escalations verified a retired key
without its snapshot. The CLI reference documented that gap and asked the operator to remove the old key there.

- **One loader.** `agentteams/user_verify_keys.py` is now the only reader of that store, and it applies retirement.
  - It matches keys by their bytes.
  - It verifies the user-store record under a key that is not itself retired.
  - It intersects the user-store snapshot with any team-store snapshot.
  - It fails closed on an orphaned, malformed or untrusted record and on a custody failure.
  - A test refuses any other reader of the store.
- **Fixed project context.** Vulnscan runs take project context from the operator's own vulnscan configuration and
  project registry, never from a signed grant, so a run outside any repository still sees team-store retirements.
- **The verb copies records to the user store.** `--retire-verify-key` copies the verified retirement record, and
  every record it re-signs, into the user store when that store holds the key. It never installs a key.
- **Upgrade step.** For every key you retired before this release, run `--retire-verify-key OLD --key-id NEW
  --team-dir DIR` once more, with `OLD.pub.pem` and `NEW.pub.pem` both in the user store. It signs nothing; it copies
  the existing verified records into the user store. Keep `OLD.pub.pem` there: a record whose key file is missing
  refuses every verify from that store.

- **An unlistable store refuses.** Every reader of a verify-key store now lists it with `os.listdir`.
  `Path.glob` returns nothing for a directory it may not list (Python 3.13 and later), which read as "no
  retirement records" and let a retired key verify again.

Affected releases: 1.4.0 to 1.5.2.

### fixed (Round-4 defects reported by infrastructure-management)

- **`--check` failed straight after `generate` or `--update` on an untouched team (`drift.py`, `cli/generate.py`, `cli/render_pipeline.py`).** Four causes, all fixed. The manifest fingerprint included three values that change with the clock (`SECURITY_DATA_PAYLOAD_DIGEST`, `SECURITY_DATA_AGE_HOURS`, `SECURITY_DATA_FRESHNESS_STATUS`) and one read from disk by `--update` only (`existing_agent_slugs`), so it rarely matched the build log. And on frameworks that rename agent files (Claude and Goose, for example), the re-render comparison looked each agent up under its planned `.agent.md` name and never found it. `--check` now compares every rendered file with disk even when the fingerprint matches, so an edit inside a generated region is still reported. `FINGERPRINT_ALGO_VERSION` is now 2: the first `--check` on an existing team re-evaluates it once, and `--update` records the new baseline.
- **`--coord-status --json` and `--coord-watch TEAM` crashed with `NameError` (`cli/app.py`).**
- **`--sync-project-rules --check` and `--sync-carveouts --check` wrote files and exited 0 (`cli/parser_validate.py`).** Both combinations are now refused, naming `--dry-run`.
- **A brief field of the wrong type ended in a traceback (`ingest.py`).** `project_goal`, `components` and `tools` are type-checked, and the error names the field.

## [1.5.0] - 2026-12-10

### added (`agentteams-coord` native idle-session wakeup, cross-provider defaults, and `vulnscan` venv isolation)

- **Native Antigravity idle-session wakeup (`coord_daemon.py`, `coord_agy_hook.py`):** Added `register_active_session` (`0o600` `O_NOFOLLOW` `~/.agentteams/bus/<team>/active-session.json`, no secrets), `0o600` `~/.agentteams/teams.json` reverse-lookup fallback in `run_hook`, `DEFAULT_GRACE_SECONDS = 30.0`, `--idle-wakeup`, `--wakeup-cooldown` (default `60s`), C-4-safe static prompt (`build_c4_wakeup_prompt`), `0o600` `wakeups.json` deduplication + per-team cooldown, and `ConversationService` busy-check + wakeup.
- **Cross-provider default coordination docs (`cross-agent-coordination.reference.template.md` `v=3`):** Establishes `agentteams-coord` MCP over the neutral Maildir bus as the default cross-repo and cross-provider transport across Antigravity, Claude Code, Goose, Copilot CLI / VS Code Copilot, Codex, and Grok Build, with Grok Build MCP tests (`tests/test_grok_coord_mcp.py`).
- **Dedicated `vulnscan` pipx venv isolation (`scripts/vulnscan-remediation/`):** Isolates scheduled `vulnscan` jobs into `~/.local/pipx/venvs/agentteams-vulnscan` (`pipx install --force --suffix -vulnscan`, overridable via `AGENTTEAMS_VULNSCAN_VENV`) so interactive `agentteams` CLI upgrades never break scheduled scans.

## [1.4.4] - 2026-12-09

### added (`agentteams-coord` self-healing remediation `SH-1`–`SH-4`)

- **SH-1 (`enable_coord.py`, `cli/parser.py`, `cli/app.py`):** Emit `sys.executable` (never bare `python3`) in `.mcp.json` and Claude/Copilot/Antigravity hooks with idempotent upgrade on `--enable-coord`, and forward `--multi-team`, `--allowed-teams`, `--allow-peer-pointers`, and `--team-roots-file` in `agentteams --serve-mcp coord`.
- **SH-2 (`coord_daemon.py`, `_coord_fleet.py`):** Periodic `reclaim_expired()` lease sweep in `coord_daemon.poll_once()` plus `QUAR` (`quarantine_count`) column and `ALERTS:` banner in `agentteams --coord-status`.
- **SH-3 (`mcp_servers/coord.py`):** Persistent `0o600` `O_NOFOLLOW` startup/configuration error log at `~/.agentteams/bus/mcp-server.err.log`.
- **SH-4 (`coord_daemon.py`):** Rule S-2 safe workspace-local `<repo>/.agentteams/outbox/` drain (`O_NOFOLLOW` + sender-pinned to `teams.json`, moving drained envelopes to `outbox/sent/`).

## [1.4.3] - 2026-12-09

### added (coord monitoring R1–R5, nested peer pointers, and Antigravity Fit R2/R3/R4/R6)

- **Multi-path `team_id` discovery + POLA boundary (`agentteams/_coord_team_discovery.py`, `agentteams/coord_agy_hook.py`).**
  Resolves `.agentteams/brief.json` → `brief.json` → `.github/agents/_build-description.json` with `O_NOFOLLOW` and symlink rejection (never inferring from `.git/config`), and emits visible advisory warnings in read-only hooks when a descriptor lacks `team_id`.
- **One-command fleet provisioner (`agentteams --enable-coord`, `agentteams/cli/enable_coord.py`) & `--team-roots-file`.**
  Idempotently maintains `0o600` `O_NOFOLLOW` `~/.agentteams/teams.json`, merges active Claude/Copilot/Antigravity hooks, sets `trigger: always_on` on `~/.gemini/config/rules/agentteams-coord.md`, emits per-workspace `.mcp.json` (`--team <slug> --root .`), restores `_root_for_team` (`coord_ack(write_receipt=true)` and `coord_verify_authority`) in `--multi-team` mode, and supports nested `<org>/<repo>/references/...` paths in `coord_read_pointer`.
- **Two-tier event-driven wakeup (`agentteams --coord-watch`, `agentteams/coord_daemon.py`) & fleet dashboard (`agentteams --coord-status`).**
  Adds Tier A 0-token `watch_inbox`, Tier B `coord_daemon` (15s grace window, `max_auto_turns = 3` loop guard, `0o600` heartbeat, `--emit-launchd-plist`), and single-table `fleet_status` CLI dashboard.
- **Antigravity Fit Remediation (`R2`, `R3`, `R4`, `R6`).**
  Sets `enforcement_class("antigravity", ...) -> DECLARED` and includes `"antigravity"` in `_READ_CLASS` (`interop_grant_check.py`), adds `ANTIGRAVITY_BUDGET_BYTES = 24_000` (`rules_projection.py`) + `scan_instruction_budgets()` (`budget.py`), emits `.agents/rules/agentteams-{antigravity-runtime,orchestrator-bridge}.md` (`antigravity.py`), and adds read-only `.agents/` hygiene checks to `agentteams --doctor`.

## [1.4.2] - 2026-12-08

### added (`agentteams-coord` MCP server, Phase 1 coord hotfixes, and Antigravity `R1`/`R5` fixes)

- **First-party `agentteams-coord` / `agentteams-coord-read` stdio MCP server (`agentteams/mcp_servers/coord.py`).**
  Exposes sandbox-safe cross-repo Maildir bus tools (`coord_inbox`, `coord_enqueue`, `coord_claim`, `coord_ack`,
  `coord_reclaim`, `coord_wait`, `coord_verify_authority`, and optional SHA-256-pinned `coord_read_pointer`)
  via `--serve-mcp coord` / `--serve-mcp coord-read`, with two opt-in catalogue templates
  (`agentteams-coord.json`, `agentteams-coord-read.json`), narrow `write_policy: "orchestrator-only"` opt-in
  support, fail-closed disablement under `privilege_profile: "exclusive"`, and `AntigravityAdapter._inert_mcp_example()`
  rendering with pinned `AGENTTEAMS_COORD_TEAM`.
- **Phase 1 `coord` / `_coord_bus` / `_coord_dispatch` / `recall` / `liaison_logs` efficiency & safety hotfixes.**
  Fixes `dispatch_next()` peek-vs-claim TOCTOU via `claim_specific_message()`, adds `--dir` / `--workspace` /
  `--format antigravity` (`injectSteps`) to turn-boundary hook emitters, caches `ev_path` in `wait_for_change()`,
  unifies `liaison_logs.COORD_LOG_HEADERS` on 5 columns (`+handoff_id`) with atomic 4-to-5-column migration,
  replaces linear idempotency scans with $O(1)$ `.idem/<sha256>` markers, adds `.agents/agents` + stat-keyed
  in-process caching to `mcp_servers/recall.py`, adds advisory locking to `reply_handoff()`, single-read
  `handoff_status()`, `--active-only` on `list_inbox()`, `archive_legacy_terminal_handoffs()`, and structured
  `artifacts` on `enqueue_message()`.
- **Antigravity `R1` & `R5` remediation (`agentteams/hook_guard.py`, `agentteams/capability_map.py`, `agentteams/frameworks/antigravity.py`).**
  Removes `define_subagent` boolean parameters (`enable_*`) from `ANTIGRAVITY_KNOWN_TOOLS`, flattens
  `SessionStart` / `PreInvocation` handlers in `.agents/hooks.agentteams.example.json`, and ships thin
  fail-closed `agentteams/hook_guard.py`.

### added (optional post-quantum hybrid encryption for `agentteams.coord`)

- **Optional RFC 9180 PQ-HPKE + FIPS 204 `ML-DSA-87` encryption (`agentteams/_coord_crypto.py`).**
  Adds opt-in post-quantum hybrid encryption (`x25519-mlkem768` / `ml-kem-1024`, `aes-256-gcm` /
  `chacha20-poly1305`) reusing pinned `cryptography==50.0.2` (`[encryption]` extra, zero new dependencies),
  canonical JSON header binding via RFC 9180 §8.1 `Suite.encrypt(..., info=...)`, detached `ML-DSA-87`
  sender signatures binding `directive_id` + `id` + `ciphertext_sha256`, `0o700`/`0o600` keyring isolation
  outside git trees, redacted `ack_message` archive receipts, per-channel opt-in flags (`encrypt_bus`,
  `encrypt_events`, `encrypt_handoff_body`), schema support under `coordination_protocol.encryption`, and
  Constitutional C-4 Tier-6 inert-data notices on every decryption read path.

## [1.4.1] - 2026-12-07

### fixed (`AntigravityAdapter.parse_agent_source` and `interop_grant_check` breaking `--sync-init` for `antigravity`)

- **Fix `AntigravityAdapter.parse_agent_source`, `interop.export_to_cai`, and `interop_grant_check` for `--sync-init`.**
  `interop.export_to_cai` calls `adapter.parse_agent_source(content)` with one argument, which previously raised
  `TypeError: missing 1 required positional argument: 'path'` during `--sync-init --frameworks ...,antigravity,...`
  whenever `.agents/agents/` existed. `parse_agent_source` now accepts `path: Path | None = None`, passes full
  content to `_extract_name_description`, and returns CAI `capabilities` and `handoffs`; `export_to_cai` resolves
  and strips co-owned repo-root `AGENTS.md` for `antigravity`; and `interop_grant_check` (`tools_line` and
  `projected_grant`) now handles `antigravity`'s block-list YAML `tools:` instead of refusing projections as
  full-grant widenings.

## [1.4.0] - 2026-12-06

### added (Antigravity provider, placeholder remediation, and `agentteams.coord` cross-agent coordination)

- **Google Antigravity framework adapter (`--framework antigravity`, `agentteams/frameworks/antigravity.py`).**
  Generates Antigravity team agent prompts under `.agents/agents/`, emits tool skills under project-root
  `.agents/skills/<slug>/SKILL.md` (`AntigravityAdapter.skill_output_rel_path`), and writes the inert coordination
  inbox hook template `.agents/hooks.agentteams.example.json`.
- **Template placeholder remediation (`post_production_audit`, `redteam_notes`, `coordination_protocol`).** Eliminated
  unresolved brace placeholders during dry-run/real renders when `coordination_protocol` or audit blocks are configured
  or omitted, and updated `agentteams/templates/PLACEHOLDER-CONVENTIONS.md`.
- **Cross-repo coordination runtime (`agentteams.coord`, `agentteams/_coord_bus.py`, `agentteams/_coord_dispatch.py`,
  `docs_src/api-reference/coord.md`).** Adds structured YAML front matter + append-only `.events.jsonl` handoffs
  (`open`, `reply`, `status`, `inbox`, `archive`, `repair`), fail-closed `~/` OPSEC path validation, an atomic
  `0o700`/`0o600` Maildir bus (`enqueue`, `claim`, `ack`, `reclaim`, `quarantine`, `dlq/`) with directory and WAL
  `fsync`, claim leases and `idempotency_key` deduplication, an `st_mtime_ns` fast-path `coord wait`, zero-token
  turn-boundary `coord hook-check`, C-4/C-5 `verify-authority` (delegating `directive_id` checks to
  `management_directives.validate_directive()`), and opt-in `coord dispatch` (`--dry-run` default, verify-before-claim
  and `shell=False`). Extended schema `coordination_protocol` with optional `bus_dir`, `event_log_format`, and
  `archive_on_terminal`.
- **Provider-agnostic inert coordination inbox hook kits (`agentteams/frameworks/_coord_hook_emit.py`).** Emits
  fail-open `python -m agentteams.coord hook-check` templates for Antigravity (`.agents/hooks.agentteams.example.json`),
  Claude Code (`.claude/settings.coord-inbox.example.json`), GitHub Copilot (`copilot-vscode`, `copilot-cli` ->
  `references/coord-hooks/copilot-hooks.example.json`), and Codex (`codex` ->
  `references/coord-hooks/codex-hooks.example.json`).

### fixed (`goose-run-resilient.py` fail-closed tool-call replay circuit-breaker)

- **Fail-closed HALT on repeated identical `toolRequest` replay.** `scripts/goose-run-resilient.py` (and its
  packaged mirror `agentteams/data/goose-run-resilient.py`) now canonicalizes `toolRequest` signatures across
  `input.messages` history and response `data.content`, and **HALTs** (exit code `3`, never auto-continuing
  with `"Continue"`) once consecutive identical calls reach `--replay-threshold` (default `3`, minimum `2`).
- **CLI-only observability boundary and route-proxy H1–H3 guidance.** Documented that the wrapper observes
  `goose run` CLI invocations only (not `goose acp`, Goose Desktop, or the VS Code extension), and added
  H1–H3 discriminating-test and routing guidance to `scripts/goose-openrouter-route-proxy.py` (and its
  packaged mirror).

### fixed (`--shrink-policy=halt` no longer exits 0 or writes a misleading sidecar when it keeps a file)

- **A real run that halted exits 1.** `--update --merge --shrink-policy=halt` refused to write a file whose fence
  would shrink, but the run still exited 0, so the file silently kept its old body. That is how this workspace's
  security agent kept a superseded S-10 section after a self re-render (remediation
  halt-shrink-kept-fence-silently). The exit message names each blocked file and the recovery (re-run once with
  `--shrink-policy=warn` or `allow`), as `scripts/run_daily_security_maintenance.sh` already documented. A
  `--dry-run` only previews and still exits 0.
- **A halted file gets no `.lost` sidecar.** Nothing is replaced, so no sidecar is written and each notice says
  `not written: --shrink-policy=halt refused this file`, instead of a `recovery:` path implying the body was
  replaced. A template-owned fence's notice now says the old body goes to the sidecar *if replaced*.
- **A `--dry-run` preview under `halt` says the same thing:** the real run will refuse the file, write no sidecar,
  and exit 1.
- **The daily security maintenance keeps going after a halt.** `scripts/run_daily_security_maintenance.sh` records
  a failed step 1 (the self-team update), still runs the security scan, the security tests and the drift check, then
  exits with step 1's code (@security SEC-2026-12-03-halt-shrink-exit), so a recurring shrink never silently skips
  the scan.

### security (collab-watch: the reviewer is re-pinned to Goose 1.61.1 under Rule S-10's security-fix carve-out)

- **Goose 1.61.1 is the reviewer's one vetted release (SEC-2026-12-02-goose-1.61.1-repin).** It fixes
  all three advisories that withdrew 1.37.0. Two of them, GHSA-5pvv-4hwj-j3mj and GHSA-48cx-gcc2-3hmh, have no
  earlier fixed release; GHSA-r5pp-p5r8-466r was fixed in 1.44.0. Its archive digests, `run` flags
  and environment names were checked against the real aarch64 macOS binary. The retry counts behind the cost caps
  are unchanged (3 + 1 for OpenRouter, 10 + 1 for Ollama), now in `crates/oi-kit-provider-types/src/retry.rs` and
  `crates/oi-kit-providers/src/ollama.rs`. 1.37.0 stays withdrawn. This supersedes the "no Goose release is
  vetted" entry below. The child environment also refuses Goose 1.61.1's new context-injection, certificate,
  recipe and trace names (`GOOSE_MOIM_*`, `GOOSE_TLS_*`, `GOOSE_CLIENT_*`, `GOOSE_RECIPE_*`, `OTEL_TRACES_*`,
  `GOOSE_ALLOWLIST`, `OLLAMA_API_KEY`, `OLLAMA_CLOUD_API_KEY`), a second barrier behind its allowlist.
- **Rule S-10's security-fix carve-out in code (operator ruling OP-2026-12-02-s10-cooldown-security-fix).**
  `check_goose_release` admits a vetted release inside the 14-day cooldown only when `GOOSE_SECURITY_FIXES` holds its
  record: each advisory's id, source URL, affected range covering the withdrawn release it replaces, and patched
  version, which must be the admitted release itself. The
  carve-out lifts only the cooldown, never vetting or a withdrawal. 1.61.1, published 2026-11-26, is admitted this way
  until 2026-12-10. `install` now says which basis applied (`Rule S-10 clear`, or the carve-out and its advisories).
- **Close-out audit fixes.** 1.37.0's withdrawal reason now says GHSA-r5pp-p5r8-466r was fixed in 1.44.0 (the
  other two only in 1.61.1), matching the API page, whose Security line now cites the 2026-12-02 collab-watch
  decisions.

### security (managed-repository merge authorization, phase 1: the verifier) (#602)

- **What changed:** a managed repository can carry an operator-signed
  `.agentteams/managed-merge-authorization.json` (`agentteams/cli/managed_merge.py`). It names the management team
  and its two GitHub identities (Tier 1 and dispatch), the managed workspaces, each one's base branches, the
  release-only repositories and their release files, the required checks and the post-merge CI workflows by sha256.
  `agentteams --verify-managed-merge --pr N` exits 0 only when all of these hold:
  - the file verifies, the team dir is governed, and its decisions log is signed;
  - no HALT stands on `managed-merge-authorization`, `managed-merge:` or `integration-merge`;
  - the run is a `workflow_dispatch` of the default branch started by the signed dispatch identity, on a checkout
    of the branch's live tip;
  - the pull request qualifies as for `--merge-pr` against a signed base branch;
  - the managed team's `@security` recorded a signed PASS
    `managed-merge:<owner/name>:pr-<N>-<head>-<base>`, scoped to `team:<id>` and expiring within 24 hours.

  A merge into the default branch is allowed only in a signed release-only repository, and never for a tagged or
  release head or a change to a release file. New verbs: `--sign-managed-merge-authorization FILE` (operator-only)
  and `--verify-managed-merge-authorization`. The file is a governance target at any extension, glob or case
  (stems `agentteams-managed-merge-authorization`, `agent-teams-managed-merge-authorization` and
  `managed-merge-authorization-json`). The bare HALT family id `managed-merge-authorization` is not a governance
  target, so a HALT on it can be retracted. `managed-merge-authorization` and `managed-merge` join `GATE_ACTIONS`,
  and `--sign-decision` refuses a payload in the file's signing domain. The parts both merge authorizations share
  (reading the file, the common field checks, signature verification and the signing path) moved from `dev_merge` to
  the new `agentteams/cli/signed_authorization.py`. The four new modules are integrity-pinned.
- **Revocation:** record a HALT on `managed-merge-authorization`, or remove the verify key. Removing the file alone
  does not revoke it. The verifier reads the `managed_merge_sequence` high-water mark but never writes it, because it
  runs read-only on a fresh CI checkout, so an older signed copy committed again would verify. The grant's minimum
  `sequence`, which the management side enforces, is the rollback bound.
- **Why:** management-repository merges in managed repositories had no verifiable authority (operator rulings
  2026-11-21; `@security` CONDITIONAL PASS on the design).
- **Impact:** inert until an operator signs a file in a managed repository. Nothing merges yet: phase 2 ships the
  workflow that runs the verifier, along with the constitution section.

### security (collab-watch: a relative link target is refused; Goose 1.37.0 withdrawn; grant expiry is tested)

- **Drafts refuse a link target that isn't absolute (#681).** A Markdown inline link or reference definition
  (anywhere, in a quote or a list item too), or an HTML URL attribute (`href`, `src`, every `srcset` candidate and the
  like, parsed with `html.parser` so a `>` inside a quoted value doesn't hide the rest), must target an `http://`,
  `https://` or `mailto:` URL or a bare `#fragment`. GitHub resolves `/owner/repo/issues/N`, `//host/path`,
  `https:/path`, `../pull/N` and a bare `N` against the comment's own page, so each could reach an issue the
  `github.com` URL check never sees. Checked on the body as written and on its decoded forms, at draft time and again
  at send time. `drafts.py` stays integrity-pinned.
- **Goose 1.37.0 is withdrawn; no Goose release is vetted for the reviewer (@security HALT,
  SEC-2026-12-02-collab-watch-goose-s10).** Rule S-10's advisory search found 1.37.0 in range of GHSA-r5pp-p5r8-466r
  (`goose review` runs commands via git `core.fsmonitor`, < 1.44.0), GHSA-5pvv-4hwj-j3mj (forged tool approvals in
  imported sessions, < 1.61.1) and GHSA-48cx-gcc2-3hmh (Goose Desktop loads `.env` from the working directory,
  <= 1.61.0). The reviewer's own `goose run --no-session` reaches none of them, but installing the binary puts them
  on the host. `providers.GOOSE_RELEASES` is now empty and `providers.GOOSE_WITHDRAWN` names 1.37.0, so `install`
  refuses every Goose, and a config already pinned to 1.37.0 stops reviewing (`check_pinned_goose`, `health`,
  `selftest`). A re-pin to 1.61.1 or later needs the `run` flags and environment names re-checked against the
  binary, the selftest barriers and the seatbelt job re-run, and a review.
- **A send-target grant stands until the earlier of its row's signed `expires_at` and 90 days from its signed date.**
  The gate already did this (`capped_by_expiry`, bl48-59); tests now pin it for send targets, including carry-over past
  the row's expiry.

### security (collab-watch: a keyless reviewer gets a live keychain probe; more signs of a lost state)

- **What changed:**
  - **A keyless provider's selftest still probes the keychain.** With Ollama there is no keychain item, so the
    selftest gave no live evidence for the keychain barriers. It now finds the default keychain file outside the
    sandbox, checks it can be read there, and requires the child's `/bin/cat` of it to fail and print nothing; a
    missing or unreadable file refuses the selftest. Keyed providers are probed as before.
  - **A lost state is recognised by more than the inbox (F7 R2).** A missing `state.json` beside `inbox.jsonl`,
    `inbox.md`, a rotated `inbox.jsonl.full-*` or a moved-aside `state.json.corrupt-*` is reported as a lost
    state, so losing the inbox too no longer re-baselines blockers silently. A new, empty state dir stays quiet.
- **Who notices:** a keyless (Ollama) reviewer's selftest now needs a default keychain file to pass.

### fixed (wasm runtime download retries an expired signed release URL)

- **What changed:** `wasm_runtime.download` now treats GitHub's release-CDN answer to an expired signed redirect
  (HTTP 618, or a 4xx whose body starts with `jwt:expired`) as transient. It re-requests the original release URL,
  which mints a fresh redirect, within the existing `FETCH_RETRIES` budget (3 attempts) and exponential backoff; after
  that it raises `WasmNetworkError` naming the release URL and the `jwt:expired` refusal. Other 4xx still fail at once.
- **Unchanged:** the pinned size and sha256 checks. A size refusal or a digest mismatch is never retried.
- **Why:** `tests/test_wasm_runtime_live.py::test_live_install_javascript_then_resolve` failed four times in CI
  (macOS seatbelt and Linux wasm-live jobs) on a `618 jwt:expired` while fetching quickjs-ng v0.17.0.
- **Tests:** `tests/test_wasm_runtime.py` covers a 618 then 200, a 618 with an empty body, a 403 `jwt:expired`
  body, a 403 with another body (not retried), repeated 618 giving up after the bound, a digest mismatch not retried,
  and a plain 200 fetched once.

### security (sync refuses an Ollama egress; the Ollama filter checks Host and Origin and bounds slow requests)

- **What changed:**
  - **Sync applies the egress refusal (F4).** A pinned `--sync` or `--sync-init` now refuses an `exclusive`
    goose `goose_egress_proxy` that reaches Ollama unfiltered, through the same `checked_goose_egress` check as
    `analyze.build_manifest`. Before, the sync re-emitted `.goose/sandbox.sb` with that egress and only warned.
    Every framework's projected manifest is checked before the first write, so a refused sync leaves the hub,
    the pin and every framework untouched.
  - **A whole-request deadline (F5).** `ollama_filter` closes a connection whose request (the wait for it, its
    request line, headers and body) has not arrived within `REQUEST_READ_DEADLINE_S` (60 s). The 60 s idle
    timeout bounded each read only, so a client sending one byte every 59 s held a worker slot indefinitely, and
    16 such clients locked every agent out.
  - **Host and Origin are checked (F6).** `ollama_filter` serves a request only when it carries exactly one `Host`
    equal to `127.0.0.1:PORT` or `localhost:PORT` (its own port), and no `Origin` header. A web page that rebinds
    its name to 127.0.0.1 could otherwise drive the model through the filter.
- **Who notices:** an operator whose synced brief points an `exclusive` goose egress at Ollama: the sync now stops
  with the filter's instructions. A client that sends another `Host` or an `Origin` gets 403. A client that sends
  a request more slowly than 60 s is disconnected.

### security (Rule S-10: the cooldown yields to any update required to handle a security vulnerability)

- **What changed:** operator ruling, 2026-12-02: "The official rule is that the 14-day cooldown window applies
  unless an update is required to handle a security vulnerability. Update all relevant documentation accordingly
  to this standard." `@security`'s Rule S-10 remediation carve-out, renamed *Security-vulnerability remediation
  carve-out*, now covers a vulnerability the vulnerability scan reports **or** a published advisory
  (CVE/GHSA/OSV) that affects the installed or pinned release, including software the scan does not cover (a
  CLI binary, a GitHub Action, a container image). Before, a vulnerability reported some other way qualified
  only once the scan confirmed it. An update is *required* inside the window only when no release that fixes
  the advisory has cleared the cooldown; an advisory never justifies a newer release when an older fixed one
  has. A scan finding is its own record; for a published advisory the scan does not report, the `@security`
  clearance or decisions-log row names the advisory id, its source URL and the affected version range covering
  the installed version, and a withdrawn or rejected advisory does not qualify. The bounds stay: only the
  affected packages (and the dependencies their fix pulls in) move, each to a release that fixes that
  advisory; that release must still pass the vulnerability search (no known vulnerability, no OSV `MAL-*`
  entry) and Rule S-9's identity check; everything else in the same change stays under the cooldown and the
  latest-stable rule. The trigger table, the S-10 "never delayed" line, the S-VM deadline paragraph, the
  verdict-table row, the vulnerability-watch prevention playbook line, the security hardening guide, the
  vulnerability remediation guide (L5 `--allow-fresh`), the security guide's rule summary, chapter 25,
  `references/git-procedures.md` (Action pins), `references/vulnscan-followup-remediation.reference.md` (the
  cooldown row), and the comments and hints in `scripts/vulnscan-agent-image.sh`, `run-host.sh` and
  `L3-node-runtime.sh` say the same; no script behaviour changed. The cooldown stays the default; the opt-in
  deprecation (`s10_cooldown_deprecated`, `cli/s10_deprecation_gate`, `{S10_COOLDOWN_MOOT}`) is unchanged.
  To keep `@security` within its body ceiling, S-10's scope note and ecosystem list moved to the `## Rule S-10`
  section of the security rules detail reference. Fence versions bumped: `security_rules_invariant` v=33 → v=34,
  `security_rules_detail` v=1 → v=2.
- **Who notices:** a team that runs `--update --merge` sees the reworded carve-out in `@security` and the
  vulnerability-watch reference's playbook. An agent may now take a fix release inside the cooldown for a
  published advisory the scan does not report, when no fixed release has cleared the cooldown and the advisory
  is recorded. L3's HOLD hint now reads "--allow-fresh if this runtime is vulnerable (scan-reported or recorded
  advisory)".

### added (agent knowledge is checked at commit, push, merge and session close)

An investigation of the features meant to keep agent documentation current found that none of them
ran unless someone chose to run it, and that the checks which existed could not see what agents
write. This closes the part of that which lives in the module.

- **`--knowledge-refresh`** (new; `agentteams.knowledge_refresh`). Lists, as `file:line` locations,
  where agent files have gone stale: a cited path a commit deleted or renamed, a cited path that
  does not exist, a named agent the team lacks, dated notes, notes that differ between framework
  copies, a render behind its templates, and governance-log rows left open. It prints a finding
  code, the agent file and a line number. No text from the file is printed, and a cited path only
  when it is the path git itself reports as deleted or renamed.
- **Git hooks.** `--install-git-hooks` now also installs a knowledge-refresh block in `pre-commit`
  and `pre-push`, and two hooks it did not install before, `post-merge` and `post-rewrite`. Commit
  and push report agent files citing a path they remove. Merge and rebase report the same for the
  merged range and regenerate the topology graph (refused if any path involved is a symlink). The blocks are advisory, stage nothing, and run
  in agent sessions too. `git config agentteams.knowledgeStrict true` makes a commit or push fail
  when a tracked agent file cites a path it removes.
- **Claude Stop hook** (optional, inert until merged): `.claude/hooks/knowledge-refresh-stop.py`
  and `.claude/settings.knowledge.example.json`. As a turn ends it asks the agent once to revise
  its own notes where they cite a missing path, and asks again only when that set changes.
- **Backticked paths are now read as references.** Agent files cite files in backticks, not as
  Markdown links, so `--stale-check` had nothing to check in them. It now reports
  `BROKEN_INLINE_REF` (advisory) for agent files of every framework, tracked by git or not.
- **The living-document check covers every framework.** It read only `*.agent.md`, so it never ran
  for a Claude, Goose or Codex team.
- **`update.report.md` records kept and orphaned sections.** The report read fields the emit result
  never had, so a fence body kept by the shrink guard, or a section the template dropped and the
  merge left in place, was never recorded.
- The `agent-updater` template gains a short Knowledge Refresh procedure, which it follows when the
  orchestrator hands it a session's closeout.
- **Session close in every framework.**
  - *Copilot (CLI and VS Code) and Codex* get a hook kit beside their agents
    (`references/knowledge-hooks/`): the launcher and an example in the vendor's hook format
    (`sessionStart`/`sessionEnd` for Copilot, `Stop` for Codex). Nothing is written into a directory the
    vendor loads automatically; the operator copies the example into place. Both examples follow the
    vendors' published formats and were not run against a live CLI.
  - *Any MCP client* (Goose and Grok have no session-close event): `--serve-mcp knowledge` serves a
    read-only `knowledge_report` tool, so an agent can ask during a session. It is in the MCP catalogue as
    `agentteams-knowledge`, on by default wherever MCP is enabled for the framework (Codex and Grok
    hold default servers back until the brief lists them in `mcp_catalog`).
  - *Any framework*: `--knowledge-session "COMMAND"` runs an agent CLI with the check before and after.
    It is refused inside an agent session.
  - A VS Code task, "agentteams: knowledge refresh".
- The hook launcher finds the project from its own location, runs the package in isolated mode, and
  refuses an interpreter or an `agentteams` inside the project. What a `Stop` hook last asked about is
  kept under `$XDG_STATE_HOME/agentteams/knowledge/` (default `~/.local/state`).
  `--knowledge-hook-digest` prints the shipped launcher's SHA-256, to check an example against.

Not in this change (each is an entry in `references/followups/knowledge-refresh-followups.md`):
synchronizing Project-Specific Notes between frameworks, a launchd unit for `--sync-agent-docs`,
memory-index refresh at these moments, a topology graph for teams without `.github/agents`, live
verification of the Copilot and Codex examples, and pinning the new hook launcher in the integrity
manifest (an operator action).

### security (collab-watch: a lost state never refiles, a plain 403 pauses one repository, oversized files are handled)

- **What changed:**
  - **A lost state never replays a blocker (F7).** After a missing or corrupt state file, each repository's first
    successful read records its blockers' current status as a baseline, without firing or filing, and logs one
    notice. Only later changes fire. No tracking issue is filed for the rest of that UTC day, because the day's
    filing count was lost with the state. The marks are saved with the fresh state, so a `health` run that saves
    first keeps them. A corrupt state, or a missing one beside an existing inbox, is also an error and a
    notification on the next poll; a new, empty state directory stays quiet.
  - **A 403 is a rate limit only when GitHub says so (F8).** `Retry-After`, `X-RateLimit-Remaining: 0` or a JSON
    `message` with GitHub's rate-limit text (the primary or secondary limit, or the older abuse-detection wording) on
    a 403, and every 429, back off the backend as before, on all three backends. Only `message` is read, never
    `documentation_url`. A plain 403, such as a repository the token can't read, now fails only that repository for
    the run; it no longer pauses every repository on the backend for 300 s on every run. The run's error names the
    repository that started a backoff.
  - **Size caps (F9).** When a delivery would take `inbox.jsonl` past 64 MiB, it is moved to
    `inbox.jsonl.full-STAMP` and a new one started, carrying the entries still pending a tracking issue; the run
    reports it. The new inbox is fsynced before the old one is linked aside and replaced, so a crash loses nothing.
    Before, every poll failed with an uncaught error and the outbox grew. A pending tracking issue whose inbox entry
    is missing now moves to `issue_check` with an error instead of being dropped. A state file over 16 MiB is now
    refused instead of being treated as corrupt and emptied: `poll` exits 2, `health` reports it, and both
    notify. An inbox write that fails (for example on a filesystem without hard links) is a reported error that
    keeps the entries for the next run; `health` counts a run as successful only when it had no errors, delivery
    included.
- **Who notices:** an operator whose state was lost no longer gets a duplicate tracking issue for a blocker that
  had already cleared, and sees one baseline notice; a blocker that was already clear on the very first run of a new
  install no longer fires. One unreadable repository no longer silences the others. A full inbox is rotated with a
  reported error instead of failing every poll.

### security (collab-watch config: a wrapper in a home directory, and branch names with `/`)

- **What changed (SEC-2026-12-01-collab-watch-config-relax):**
  - The command backend's argv check ignores the content scanner's PII findings only, so a wrapper under
    `/Users/<name>/` is accepted. It still refuses any credential finding and any other high finding (injection
    included), and now also refuses an `argv[0]` whose realpath is inside a git worktree: the sha256 pin covers the
    wrapper's bytes, not files it sources from a checkout. A refusal names the reason, never the argv.
  - `repos[].branches` accepts `/`-separated names (`dev/main`). Each segment starts with a letter, digit or
    underscore; `..`, `@{`, a segment ending `.lock`, an empty segment and a leading or trailing `/` are refused.
    The `/` is sent as `%2F`, through one new allowlist entry, `branches/SEG(%2FSEG)+`. Tags, check-runs refs and
    blocker targets still refuse `/`.
- **Who notices:** an operator whose wrapper lives in a home directory, or who watches a branch such as `dev/main`,
  can now configure it. A wrapper kept inside a checkout is now refused. A command-backend helper receives the
  encoded path (`repos/OWNER/NAME/branches/dev%2Fmain`) as its last argument.

### added (public, read-only security-gate lookups; term-index embedding surfaces) (#638)

- **What changed:** `agentteams.cli.security_gate` gains `latest_security_decision(output_dir, *, action)` and
  `latest_security_waiver(output_dir, *, action)`, public read-only wrappers over the private lookups the gate
  uses. They consult no HALT: a verdict comes from `check_clearance`. With `check_clearance` they are documented
  in the new API page `security_gate` and covered by SemVer. `sign_decision_row` and the effect classifier
  (`derive_effect_class`, `requires_operator_signature`, `RELAXING`) stay internal, as `STABILITY.md` now says.
  `term_index` imports `_term_text` relatively inside a package and absolutely otherwise, so the two files can be
  vendored; `TermIndexConfig` gains `noreg_hint`; new `manifest_is_current(proj, config)`, strict on the
  generator (an index from another generator version is not current); a symbolic-link `terminology/index/` is
  one `SYMLINK` defect instead of a `STALE` defect per index file. Python floor for the two term modules:
  >=3.11, 3.10 best-effort, not tested.
- **Who notices:** an embedding project can drop its imports of `_latest_security_decision` and
  `_latest_security_waiver` for the public names. A consumer that matched `STALE` to detect a symlinked
  index directory must now match `SYMLINK`.

### added (a governance term register; the C-5 restatement drift fixed) (#548)

- **What changed:** `agentteams/data/governance-terms.json` registers the governance terms: six qualified senses of
  "tier", `governed workspace` and C-1 to C-5. `agentteams.term_governance` (beta) checks the shipped templates
  against it: a bare "Tier N" only in the templates where it means the authority tier, and a copy of a principle
  between `term-restatement` markers byte-identical to the fenced constitutional core. The templates now pass:
  the instruction-authority reference's C-5 line matches the core again; the non-authority tiers are written
  "source tier", "fetch tier", "capture tier", "risk tier" and "rule tier"; and the instruction file gains a
  fenced, template-authoritative *Governed workspace* section (`governed_workspace_term`) that the
  constraint-relaxing rule and `@security`'s Rule S-10 point to. Fence versions bumped: `security_rules_invariant`
  v=33, `content` v=2 in the Unix-philosophy mapping, and four `@tool-doc-researcher` sections. API page:
  `term_governance`.
- **Who notices:** a team that runs `--update --merge` sees the renamed tier labels in `@tool-doc-researcher`,
  `@post-production-auditor`, `@work-summarizer` and two references, the corrected C-5 line, and a new
  *Governed workspace* section in its instruction file. A template author whose new text writes a bare tier
  number, or edits a marked restatement, fails `tests/test_term_governance.py`.

### added (Codex custom agents carry `model` and `model_reasoning_effort` when the brief sets them) (#518)

- **What changed:** a Codex team's `.codex/agents/<slug>.toml` now gets `model` and `model_reasoning_effort` from the
  brief's `agent_runtime` (or the `--orchestrator-*` / `--subagent-*` flags), for each agent whose model or effort the
  brief sets. An effort reaches Codex only when the brief names one for Codex (a `codex` key) or the neutral level (a
  bare level, or an object's `default`): an effort set only for another provider, such as `{"claude": "high"}`, gives
  Codex no effort, not even the `medium` default. Where the brief sets neither, both keys are left out and the agent
  inherits the session's values, as every Codex agent did before. Codex's effort levels are `low`, `medium`, `high`,
  `xhigh`, `max` and `ultra`, the examples Codex's config reference documents
  (https://learn.chatgpt.com/docs/config-file/config-reference, read 2026-12-02), not a closed list; any other level
  refuses the render, and which levels a given model takes depends on the model and client. No other model key
  is written: `model_provider`, `profile` and the approval keys stay out, and the adapter refuses them. The
  team-builder gets neither key.
- **Why:** this reverses the adapter's "no model keys" rule for these two keys only (an `@security` decision). The
  same codex-cli silently drops a documented `sandbox_mode`, so the keys were shown live first: codex-cli 0.160.1
  against a loopback fake provider with no real model, on 2026-12-02 (recorded as `CODEX_AGENT_KEYS_PROBED` in
  `agentteams/agent_runtime.py`). With the keys in an agent TOML, the spawned agent's request carried that model and
  `reasoning.effort`; without them it carried the session's. Each keyed file names the version in a comment.
- **Who notices:** a Codex team whose brief sets `agent_runtime` gets the keys on a new render, and the run summary
  names each Codex model and effort written and the agents it goes to. On `--update --merge` an existing TOML keeps
  its own keys, and the run prints one notice per agent and key whose value the brief now sets differently; adopt it
  by hand or with `--overwrite`. A top-level key agentteams never writes into a Codex agent (a hand-added
  `model_provider` or `profile`, say) is reported on every update, not removed: delete it by hand if it is not
  intended. An on-disk agent that no longer parses as TOML is named too. `--doctor` shows an unset Codex value as
  `(the session's)`. A Codex team with no `agent_runtime` is unchanged.

### added (the vulnscan gateway counts reasoning effort in `spend.json`)

- **What changed:** the gateway reads the reasoning effort each relayed call asks for (`output_config.effort` on the
  messages route, `reasoning.effort` on the responses route, `reasoning.effort` or `reasoning_effort` on the chat
  route) and `spend.json` gains `efforts`, a count per level. Only the level is recorded: a name outside `none`,
  `minimal`, `low`, `medium`, `high`, `xhigh` and `max` is counted as `other`, never written as sent. The request
  policy is unchanged: nothing that was refused is now relayed, and nothing relayed is now refused.
- **Who notices:** an operator reading `spend.json` or the agent run's `status.json` sees the new `efforts` object; a
  reader that rejects unknown keys would need to accept it (the bundled readers already do).

### added (`--check-wiring` reports session model and effort drift on a Claude team)

- **What changed:** `--check-wiring` on a Claude team compares the live `.claude/settings.json` `model`,
  `env.CLAUDE_CODE_SUBAGENT_MODEL` and `effortLevel` with the values the brief's `agent_runtime` puts in the
  settings example, and prints one `warning:` line per difference or missing key. Only a recognised effort level is
  echoed from the live file; a live model is never printed. An orchestrator effort of `max` is not compared. The
  lines never change the exit status.
- **Who notices:** an operator who has not merged the settings example's session keys, or who changed them by hand,
  sees up to three new warning lines on every Claude `--check-wiring`; the exit code is unchanged.

### added (model and reasoning effort per role, on every provider)

- **The brief's new `agent_runtime` block** sets the orchestrator's and the subagents' model and reasoning effort,
  with per-agent overrides under `agents.<slug>` (`agentteams/agent_runtime.py`; docs: API reference *agent runtime*).
  - Effort is named on a neutral scale (`low`, `medium`, `high`, `xhigh`, `max`). Each level maps to the provider's
    level of the same name, and an object form (`{"default": "high", "codex": "ultra"}`) reaches a level only one
    provider offers. A level a provider cannot take refuses the render.
  - Model is set per provider, as a bare name: never a provider, base URL or profile.
- **Default effort is `medium` for both roles.** Every generated Claude agent file now has an `effort:` line, and
  every VS Code Copilot agent file has a `reasoning-effort:` line. A per-agent effort outranks the user's session
  level, so a team that ran subagents at a higher session effort now runs them at `medium` unless the brief raises it.
- **Claude's settings example** (`.claude/settings.hooks.example.json`) gains `effortLevel` (the orchestrator's
  effort; omitted for `max`, which the setting does not take). Its `model` and `CLAUDE_CODE_SUBAGENT_MODEL` follow a
  configured Claude model.
- **Copilot CLI, Goose and Grok write no effort, and the run says so.** Copilot CLI agent files take no
  effort key. Goose has no effort setting. Grok's keys are not in xAI's docs. A configured Goose or Grok model is
  reported the same way. (Codex writes both when the brief sets them: see the Codex entry above.)
- **`--update --merge`.** `effort:` merges like any other front-matter key: a missing line is added where the build
  log has a baseline, and a hand-edited value is kept and reported. `model:` is still a capability key, so
  `--update` reports the proposed line and never writes it (adopt it by hand or with `--overwrite` and an
  `@security` clearance).
- **Flags** `--orchestrator-model`, `--orchestrator-effort`, `--subagent-model` and `--subagent-effort` override the
  brief for one run. They are not kept; the run says to put the value in the brief.
- **`--doctor`** gains an *Agent runtime* section. It shows the effective model and effort per role and framework,
  names every value not written, counts the Claude agent files with no `effort:`, and names the two things a render
  cannot see: Claude Code lowering a level the model doesn't support, and `CLAUDE_CODE_EFFORT_LEVEL` in the caller's
  environment.
- `@security`, `@adversarial`, `@conflict-auditor` and `@code-hygiene` are review-critical: a warning is shown in the
  run summary and in `doctor` when one runs below the default effort or at a provider-only level (through its own
  entry or the subagent role), or runs on a configured model.
- **A separate HOME is covered for agent files only.** The main Claude session's `effortLevel` reaches only the inert
  settings example until an operator merges it.
- `emit.print_summary` and `print_dry_run_report` moved to `agentteams/emit_report.py`; `emit` re-exports both.
- **Not changed:** the team-builder agent, and bridge stubs (built from a source team, not a brief).
- **Who notices:** every Claude and VS Code Copilot team on its next render or `--update --merge`: each agent file
  gains an effort line at `medium`. A user who ran subagents at a higher session effort sees them drop to `medium`
  until the brief sets `agent_runtime.subagents.effort`. The review-critical agents (`security`, `adversarial`,
  `conflict-auditor`, `code-hygiene`) drop to `medium` the same way; no warning is shown for that, because `medium`
  is the default. To keep one higher, set it per agent in the brief, for example
  `"agent_runtime": {"agents": {"security": {"effort": "high"}}}` (the key `agent_runtime.agents.security.effort`).
  Briefs that set no `agent_runtime` otherwise render as before.

### security (the pre-commit hook refuses a staged plan holding a secret or a home-directory path)

- **What changed:** the pre-commit hook `--install-git-hooks` writes now runs `python -m agentteams.plan_scan`
  whenever the commit adds or changes a file under `plans/` (matched without regard to case, so `Plans/` counts).
  It reads every staged file there, whatever its name, from the index the commit is built from (also for
  `git commit <path>`; read with `git cat-file blob`, so no textconv driver alters it) and scans it with
  `agentteams.scan`; a high-severity finding (a credential, an absolute path with a user name, an injection
  pattern) refuses the commit and names the file, line and category, never the matched text. A staged file that
  holds a NUL byte (binary, or UTF-16 without a BOM), is not UTF-8 text or cannot be read, a git failure, or no qualifying Python interpreter also refuses it.
  Bypass: `git commit --no-verify`.
- **Who notices:** a team that commits plans to `plans/` with its agentteams git hooks installed: a plan carrying
  a token or a `/Users/<name>/` path is refused until it is cleaned and restaged. A plan that quotes an injection
  phrase (a security plan, say) is refused too. Commits that stage nothing under `plans/` are unchanged.

### changed (generated teams save plans in a tracked `plans/` folder)

- **What changed:** the plan rule of a new team names `plans/YYYY-Www/<plan-slug>.plan.md` and its `.steps.csv`, a
  tracked folder, instead of the `tmp/by-week/` plan folder most repositories gitignore, and says to commit both
  before the session closes. A new fenced, template-owned section, "Plans are committed", states the rule in
  the team's instruction file (the file every agent loads), cites `@security` Rules S-1 (secrets) and S-8 (machine paths), and
  keeps operator handoff scripts in the old folder. A brief key, `legacy_plan_folder: true`, opts a team out: its
  render keeps the earlier plan-rule wording and leaves the section out. Every reader of plans now reads `plans/`
  first and the old plan folder second, counting a plan found in both once: the session scan (open steps), the
  gate-catch ledger, `plan_header` (the week folder), the red-team workflow trace, the work-summarizer agent and
  its Stop hook. The session scan reports a plan file under `plans/` that git does not track, a copy in the old
  plan folder whose bytes differ from its `plans/` copy, and, once a team has a `plans/` week folder, a plan left
  in the old plan folder for that week or a later one. A folder under either plan folder named like a week but not
  one (week 00 or above 53, one digit, a lower-case `w`) is reported by the session scan and listed in the
  gate-catch ledger's notes, since every reader skips its plans. `plans/` is indexed by the memory index and skipped by the
  staleness scan and the API-impact check, like `workSummaries/`. The gate-catch ledger and the workflow trace
  now accept only weeks 01 to 53 in a week folder name.
- **Who notices:** a new team writes its plans to `plans/`. An existing team's next `--update --merge` adds the
  fenced section to its instruction file and prints a notice that its own (unfenced) plan rule
  differs from the template's; that rule keeps naming the old plan folder until the team edits it, and the fenced
  section tells agents to use `plans/` meanwhile. A team that sets `legacy_plan_folder: true` sees neither.
  Earlier plans stay where they are and are still read; moving them is optional and goes through `@security`. A
  team whose CI fails on session-scan findings sees new findings once it has a `plans/` week folder and leaves a
  plan uncommitted, edits a working copy that differs from the tracked one, or writes a plan to the old folder.

### security (a handoff that writes another surface's constitution or runs a `--self` render is refused)

- **What changed:** `sandbox_handoff` now treats `.goosehints`, `AGENTS.override.md`, `CLAUDE.local.md` and
  `.github/instructions/` as trust roots, alongside `AGENTS.md`, and refuses a handoff whose commands or `touches`
  name one. It also refuses a handoff step that names the `agentteams` or `build_team` command and has a `--self` (or
  `--sel`, `--self=…`) word anywhere in it, however invoked: that render rewrites this tool's constitution and
  every agent file. A vulnscan known entry whose
  target, member name or detail names one of those files is refused too. The refusal says which rule matched:
  governance root, another surface's constitution, capability grant or signing material, or self-update render.
  `AGENTS.md` is matched as a whole file name. Command lines are split into words as bash splits them: `;`, `&&`,
  `|` and redirections separate words, and `#` inside a word is not a comment.
- **Who notices:** an agent whose handoff contains an `agentteams --self` render: it is refused, and the operator
  runs that command directly. A consumer-project `agentteams --update … --merge --yes` handoff is unchanged. A
  handoff naming another surface's constitution file is refused. A name that only contains `agents.md`
  (`custom-agents.md`) is no longer treated as `AGENTS.md`. A `#` inside a word (`x#`) no longer hides the rest of
  the command line from the check.

### security (signing warns when the base interpreter's standard library is not root-owned)

- **What changed:** the signers' install-location check has a new warning, criterion (f): the base interpreter's
  prefix, standard library or executable, or any directory above them, is not owned by root or is group- or
  world-writable. A venv or pipx install imports the standard library from its base interpreter, so a user-owned
  base lets a non-root process replace code the signer runs before it reads the key. The warning names the
  offending directories (paths under your home shown as `~/`) and says to sign from a root-owned interpreter.
  It never refuses. `SECURITY.md` ("Signing from a trusted install") gains the matching step.
- **Who notices:** an operator signing from an Apple-silicon Homebrew interpreter, or one under their home
  directory, sees one more warning on every signing run; signing still proceeds.

### security (a sandboxed Claude team asks before every WebFetch; `--check-wiring` reports network egress)

- **What changed:** the settings example of every Claude team that gets the `sandbox` block now carries
  `"WebFetch"` in `permissions.ask`: a confined team, an exclusive team, and a cooperative team with the OS sandbox
  switched on (`os_sandbox: on` / `--os-sandbox on`). The constitutional gate never sees WebFetch and the sandbox
  block confines no egress, so once the example is merged every fetch prompts. A cooperative team without the OS
  sandbox is unchanged. agentteams still never edits `.claude/settings.json`: an existing `permissions.allow` entry for
  WebFetch stays where it is, and nothing takes effect until the operator merges the block. `--check-wiring` on a
  Claude team adds advisory lines, which never change its exit status: a `sandbox.network.strictAllowlist` in
  `.claude/settings.json` or `settings.local.json` is named IGNORED (Claude Code honours it only in user or managed
  settings); network egress is reported as a strict allowlist set in `~/.claude/settings.json`, `UNCONFINED` (with
  how to confine it), or `UNKNOWN` when that file is missing, unreadable, a symlink, over 1 MiB or not a JSON
  object. A user strict allowlist is reported NOT IN EFFECT unless the effective settings (`settings.local.json`,
  then `settings.json`, then the user file) have `sandbox.enabled` literally `true` and `allowUnsandboxedCommands`
  `false`. A sandboxed team is told when the WebFetch ask rule is not merged, and every team when a
  `permissions.allow` holds a WebFetch rule or `permissions.defaultMode` is `bypassPermissions` (neither ordering
  is verified for the installed Claude Code; the lines say so). The report reads only those files,
  starts no process and prints no settings value. agentteams still emits no project `sandbox.network` block: a
  repository cannot confine or grant itself egress. MCP egress, URLs rendered into chat output, a script the agent
  writes and runs later, and data sent through an allowed host stay documented limitations.
- **Who notices:** an operator who merges a regenerated confined, exclusive or cooperative-with-OS-sandbox example
  gets one prompt per fetch, including fetches to domains approved before; a headless `claude -p` run of such a
  team that fetches has no one to answer that prompt, so plan for its fetches not to run. Every Claude `--check-wiring` prints the new egress lines, which now read the user settings file (values
  are never printed). Teams that do not merge the new rule see no change in behaviour.

### security (opt-in gates-only mode: only Ed25519-signed rows clear, and no waiver is read)

- **What changed:** a team dir holding `references/clearance-gates-only.marker` is in gates-only mode. There the
  security gate refuses every authorizing row (`PASS`, `CONDITIONAL PASS`, `HALT-RETRACTED`) whose signed
  `sig_scheme` is not `ed25519`, so HMAC-signed and unsigned clearances no longer clear and an HMAC-signed
  retraction leaves its HALT open. No waiver is read there, including the `security-intel-freshness` waiver; a
  waiver beside a valid signed row is not spent, and `--verify-waivers` marks each row "not consulted". A `HALT` is
  still honoured unsigned. Any entry at the marker path turns the mode on. Turning it off follows the
  `signing-governed.marker` ratchet: the deletion counts only once git no longer has the marker in the index,
  `HEAD`, the upstream or `origin/HEAD` of any repository enclosing the dir. It is stricter in three ways: where
  `origin/HEAD` does not resolve (no remote, a remote not named `origin`), the mode stays on once the marker was
  ever committed and cannot be turned off there; any git error, timeout or missing `git` reads as on wherever a
  `.git` encloses the dir; and git runs scrubbed, without grafts or replace objects. With no enclosing `.git`, the
  marker file alone decides. Management directives, a vulnscan known entry's `decision_ref`, the sandbox
  `pre-governance` carry-over and the gate hook's audit log are outside the mode. The marker's name is a governance
  target, so handoffs and the vulnerability scan treat it as a trust root.
- **Who notices:** an operator who adds the marker; before adding it, make sure the repository has an `origin`
  remote whose default branch resolves, or the mode is permanent there. A team dir without the marker is decided as
  before, except while git is failing in a repository that encloses it (a malformed git config, a `safe.directory`
  refusal, `git` missing from `PATH`): then its HMAC-signed and unsigned clearances and its waivers are refused
  until git works again. This includes a stray, empty or unreadable `.git` in the team dir or any folder above it:
  git cannot read it, so the gate prints `gates-only marker: git failed for <team dir> (<git's message>); treating
  it as gates-only (fail-closed)` and refuses that team's HMAC-signed and unsigned rows and its waivers even though
  it never added the marker. Remove the stray `.git` (or make it readable) and the gate decides as before.

### security (a decision row can carry a signed `expires_at` that the gate enforces)

- **What changed:** a `PASS` or `CONDITIONAL PASS` may carry `expires_at` (ISO-8601 with an offset or `Z`). It is
  signed and chained when present, as the last optional signed column, so every existing signature still verifies.
  From that time on the row authorizes nothing, judged by the clock of the machine running the check: the
  destructive-action gate refuses it; a standing sandbox or S-10 exception registered from it lapses at the earlier
  of its sunset and `expires_at`, and stops carrying over once the row has expired; the off state a spent one-shot
  sandbox relaxation left behind ends; an expired `derives_from` parent ends a toolchain group; and a vulnscan
  known entry lapses with its clearance. A waiver's `expires_at` now goes through the same parser: a value
  without a UTC offset refuses with a message instead of raising `TypeError`. A governance-log repair never moves
  the `expires_at` cell. The newest matching row decides, so an expired row is not replaced by an older unexpired one. A value without an offset or one that does
  not parse refuses (fail-closed). A `HALT` or `HALT-RETRACTED` never expires. `--sign-decision` refuses a spec
  whose `expires_at` lacks an offset, does not parse, is not in the future or sits on a `HALT`, before the key is
  read, and shows the value before the confirm gate. `--migrate-decision-log` adds the column, empty.
- **Who notices:** an operator who wants a time-bounded clearance (a single overwrite valid for a day) can now
  record one. A row without `expires_at`, and a log without the column, behave exactly as before. Signing a spec
  with `expires_at` into an older log is refused until `--migrate-decision-log` adds the column.

### security (`--sign-decision` refuses a relaxing clearance its gate would refuse at the aggregate cap)

- **What changed:** before the key is read, `--sign-decision` now checks a relaxing `PASS` or `CONDITIONAL PASS`
  against the aggregate cap of relaxing exceptions (`references/exception-registry.json`), as if it activated now
  and not counting the registry entries for its own action. A row in a family whose gate checks the cap (the
  adopt-merge, reconcile-widen and S-10 cooldown families, the standing sandbox relaxations and collab-watch's
  `collab-send-target` repository grants) is refused, and so
  is such a row while the registry is unreadable or holds a lapsed entry. Any other relaxing row still signs, with a
  notice that no gate registers it. Before, the cap was checked only when the gate activated the row, so a row could
  be signed that could never activate. `--audit-exceptions` also notes (exit code unchanged) each unconsumed signed
  clearance of those families that its gate would refuse now.
- **Who notices:** an operator signing a sandbox relaxation, a cooldown exemption or deprecation, an adopt-merge, a
  reconcile widening or a collab-watch send-target grant while the registry is at its cap: the refusal now comes at signing, naming `--audit-exceptions`.
  Signing other relaxing rows is unchanged apart from the notice. For the adopt-merge and reconcile-widen families
  the check is advisory: their gates register no entry, so a hand-written registry entry for the same action can let
  a row sign that the gate then refuses. A malformed registry entry refuses signing with a message, not a traceback.
  The modules this check loads before the key is read are now in the signing closure (drift in them refuses signing),
  with the other pinned modules `--sign-decision` already loaded before the key read.

### changed (the memory index leaves gitignored files out)

- **What changed:** in a git repository, building the memory index now leaves out files git ignores, so the
  committed `memory-index.json` carries no snippet of a machine-local or restricted file that happens to exist at
  build time (an ignored `bridge-*.report.md` under `references/` was indexed before). Kept although ignored: files
  under `workSummaries/` and `references/plans/`, and the exact files in `memory_index_extra_files`. Folder and glob
  entries in `memory_index_extra_dirs` are filtered like the defaults. Tracked files are never left out. A symlink is
  kept only when its target passes too (a target outside the project is left out).
- **Fails closed inside a repository:** a file git cannot classify (beyond a symlinked folder, inside a nested
  repository or submodule) is left out, and when git is missing, times out or refuses the repository, every file
  that needed its answer is left out; each case is counted in a build notice. Only outside any repository is the
  source set unchanged. The new brief key `memory_index_include_ignored: true` restores the old source set.
- **The control is the repository's `.gitignore`:** global excludes and `.git/info/exclude` count too, but only on
  the machine that has them.
- **Who notices:** a team whose index sources include ignored, linked or nested files. On its next update or
  `--refresh-index` the index shrinks (`source_count` drops) and the build prints `Memory index: skipped N
  gitignored file(s)`, plus how many files each `memory_index_extra_dirs` entry lost; a query against an index
  built before the change reports it stale until it is refreshed. Review the one-time diff of the committed index;
  to keep an ignored file indexed, name it in `memory_index_extra_files`.
  A team whose `workSummaries/` or `references/plans/` is a link to a folder outside the project loses those files
  from the index: a file whose real path is outside the project is left out.

### security (the Codex runner refuses a codex-cli its role gate was not tested on)

- **What changed:** `.codex/confined-run.example.sh` now runs `codex --version` before launch whenever it starts
  the role gate (under `write_policy: orchestrator-only`, or in WASM mode). The whole output must be exactly
  `codex-cli 0.160.1` and one newline, with exit 0 within 10 seconds; any other version, a suffix, a second line,
  unreadable output, an error or a timeout refuses with exit 2. The tested list is `CODEX_TESTED_VERSIONS` in
  `_codex_role_gate_emit`, an integrity-pinned module. Nothing lets an untested version through: a version is
  added in a release after the gate's hook probes are re-run on it. Before, the gate ran on any codex-cli, so a
  release that changed the hook input it relies on could let spawned agents past it unnoticed.
- **Same path checked and started:** the runner resolves `codex` once to an absolute path, refuses it (exit 2) inside
  the project, `CODEX_HOME` or a write root, and the launcher starts that path instead of looking `codex` up again.
  The `python3` check now also refuses an interpreter inside a write root outside the project.
- **Who notices:** Codex teams that run the role gate on a codex-cli other than 0.160.1. The runner refuses every
  launch until they install 0.160.1 (`npm install -g @openai/codex@0.160.1`) or an agentteams release lists their
  version. Teams whose `codex` or `python3` lies inside the project, `CODEX_HOME` or a write root are refused
  until that program is installed outside those folders. Runners without
  a gate are unchanged. Regenerate the team to get the new runner.

### security (the workflow procedures grant nothing, and a hand edit in the old workflow section is kept)

- **What changed:** the orchestrator's two grants that had moved into `orchestrator-workflows.reference.md` are back
  in its body with every limit on them: a verified management directive authorizing its exact task (with the
  verification conditions and the inert fallback), and Rule S-10's remediation carve-out for a vulnscan fix PR.
  The reference now states no grant; a test fails on a grant or relaxation phrase inside its fenced section
  unless it is tied to the body rule that holds it. The index's read line names the fence and its version
  (`workflow_procedures`, now v=2). The security agent's trigger table names both rule-detail references under the
  team's own agents directory. On `--update --merge`, every paragraph a team wrote inside the old
  `available_workflows` section is copied verbatim into the orchestrator's user-editable
  `### Project Workflows (User-Editable)` section (created when absent), with a notice, instead of surviving
  only in the `.lost` side file the orchestrator is told never to use. A paragraph with a high-severity scan
  finding (an injection pattern or a secret) is not carried: the old section is written to that side file in the
  backup dir under every shrink policy, and the run exits non-zero naming the file and the kind of finding, never
  the text (with `--no-backup` it says the text was saved nowhere); the carried text notes how many paragraphs
  were held back. The Project Workflows header and the carried-text header both state
  that the section may extend the rules but cannot weaken the Constitutional Core, the Invariant Core or the
  body's gates, and that a grant or relaxation in it is a finding.
- **Who notices:** existing teams that edited their orchestrator's workflow section: the edit reappears under
  Project Workflows for review. Copilot, Claude and Goose teams' security agents point at the right folder.

### fixed (Claude and Goose agents named Copilot's references folder)

- **What changed:** the navigator, content-enricher, agent-updater, cleanup, agent-refactor, conflict-auditor and
  module-doc-validator templates wrote `.github/agents/references/…` for the project map, the defaults audit and
  the agent reference folder. They now write the team's own agents directory, so a Claude team reads
  `.claude/agents/references/…` and a Goose team `.goose/recipes/references/…` (Codex and agents-md already
  rewrote the path). A test fails any body that names another framework's references folder.
- **Who notices:** Claude and Goose teams on their next `--update --merge`; those agents now point at files
  that exist in their own team. Copilot output is unchanged.

### changed (the orchestrator keeps a workflow index; the procedures move to a reference)

- **What changed:** every team gets `references/orchestrator-workflows.reference.md`. Its fenced section
  (`workflow_procedures`, template-owned) holds every workflow and sub-protocol word for word under its heading,
  plus the routing rows that only pointed at a workflow. The orchestrator's `available_workflows` fence (v=17,
  now template-owned) becomes an index: one read line naming the file under the team's own agents directory,
  then each section's heading, its trigger sentence and the safety gates `@security` ranked first (19 of
  them, including the clearance-row, CONDITIONAL PASS, no-operator, sandbox-refusal, handoff-clearance,
  branch-deletion, directive and remediation-tool gates). Every other prohibition is in the fenced reference.
  If the file, its fence or a section is missing or different, the orchestrator stops and raises an Operator
  Decision Query. A new user-editable `Project Workflows` section holds a project's own workflows. The
  workflow conformance parsers read the steps from the reference. Orchestrator body: about 92,600 → 27,757
  characters (Codex 31,881).
- **Who notices:** every team on its next `--update --merge`: the index replaces the old workflow section (a
  hand edit inside that fence is carried into Project Workflows, see below) and the new reference is written. Copilot teams' new orchestrators fit under the 30,000-character body limit; an
  existing team keeps its longer user-editable rules list, so its body stays near 30,900 characters until
  that list is trimmed.

### changed (a new orchestrator's rules list keeps the rule statements; their procedure detail moves to the workflows)

- **What changed:** in a newly generated orchestrator, Constitutional Rules 10, 12, 14, 15, 16 and 17 and the
  short `### Rules` list keep their statements; the procedure detail they repeated (Rule 10's steps-CSV columns,
  audit cadence, week folder, follow-up batches and net-benefit ordering; Rule 12's git-history signal; Rule
  14's Pre-Flight checklist; Rule 15's split with Rule 12; Rule 16's per-wave audit cadence; Rule 17's audit and
  logging steps) now sits once, word for word, in the matching workflow section of
  `references/orchestrator-workflows.reference.md` (its template-owned `workflow_procedures` fence). No
  prohibition was dropped.
- **Who notices:** newly generated teams (the rules list is about 2,300 characters shorter). An existing team's
  rules list is user-editable and is not changed; its next `--update --merge` adds the detail to the workflow
  sections, so it holds both copies, and prints advisory "deleted rule" notices for the shorter template
  wording it does not adopt.

### changed (the security agent's catalogues and tool detail move to a rule-detail reference)

- **What changed:** every team gets `references/security-rules-detail.reference.md`. Its fenced section
  (`security_rules_detail`, template-owned: `--update --merge` always restores it) holds what the security body
  no longer carries: the AI-authored and low-level weakness catalogues except the classes that state a
  prohibition, the Rule S-9 install how-tos, log mechanics and metered-endpoint note, the Rule S-10 source
  list, URLs, cooldown history and release-age commands, the Rule S-VM rationale and enrolment detail, and the
  delete gate's outbound-row limits. Each place they left has a read line naming the file under the team's own
  agents directory (for example `.claude/agents/references/…` in a Claude team); if the file or its fence is
  missing, `@security` returns HALT `RULE DETAIL UNAVAILABLE`. The threat-intelligence snapshot is no longer
  copied into the security body: it reads `references/security-vulnerability-watch.reference.md`, which
  already holds the same data. Every rule statement, trigger, prohibition, HALT condition and carve-out limit
  stays in the body, word for word; the trigger table now names every framework's agent files and the new
  reference. The security body falls from about 65,000 to about 54,200 characters (Codex 56,500); `security_rules_invariant` moves to v=29 and `threat_intelligence` to v=2.
- **Who notices:** every team on its next `--update --merge`: the new reference is written and the security
  body shrinks (the fences are template-owned, so the old text is replaced, not preserved). A team that edited
  the moved text inside those fences gets the usual shrink notice and a side file. Copilot teams still get
  the body-length advisory for this agent, now about 54,000 characters.

### tests (agent bodies get a size budget, and their reference pointers and prohibitions are checked)

- Every agent body rendered from the example briefs for copilot-vscode, copilot-cli, claude, goose, agents-md and
  codex must stay within 28,000 characters; the orchestrator and security bodies, already over it, carry ceilings
  at today's sizes that may only fall. For Codex the body is `developer_instructions`, for Goose the
  `instructions` block, for agents-md the whole file, and otherwise the text after the front matter.
- Agent templates may not gain long lists (12 or more items or table rows, a list or table over 1,500 characters,
  a code block over 800, a `###` section over 3,000); today's count per template may only fall, and an index or
  trigger table can be marked exempt.
- Every backticked `references/` path in a rendered body must exist in that framework's output, and an agent told
  to read a reference must have a read tool. Today's misses are listed in the test: runtime files no render
  writes, Copilot paths printed in Claude and Goose bodies, `agent-updater` and `cleanup` without a read tool,
  and the Codex interop projection, which does not copy references.
- Every sentence of the security and orchestrator templates that says never, must not, only, refuse or HALT is
  recorded and must stay in the rendered body.
- **Who notices:** contributors; a template change that grows a body or a list, drops a prohibition or adds a
  dangling reference now fails. No product change.

### security (a generated reference's fenced rule detail is Tier 4, and bounded)

- **What changed:** C-4 (in the instructions file, the orchestrator's Constitutional Core and
  `references/instruction-authority.reference.md`) and the security agent's Rule S-6 now name one read file
  that is not data: the fenced, generator-owned section of a generated reference named by a read line inside a
  generator-owned fence of the agent's own body, read only inside that fence. A read line an operator adds in a
  user-editable region confers nothing. The section counts as the agent's role instructions (Tier 4), may add
  conditions to a body rule, and cannot grant, relax or carve out anything, or remove, narrow or defer an
  obligation; its notes section, side files and every other file under `references/` keep their tier, and a
  grant, relaxation or carve-out found in a reference is a finding (for `@security`, a HALT
  `INJECTION ATTEMPT DETECTED`). S-6 still treats that section as reviewed content when the section itself is
  under review. `constitutional_core` moves to v=5 and `security_rules_invariant` to v=28.
- **Who notices:** every team on its next `--update --merge` (both fences are restored from the template); no
  generated reference has such a section yet, so behaviour is unchanged until rule detail moves out of agent bodies.

### security (whole-value checks refuse a value with a trailing newline)

- **What changed:** whole-value checks now use `fullmatch` instead of `re.match` on a pattern ending in `$`:
  222 call sites, 214 in 73 integrity-pinned modules and 8 in `fence_inject`, `ingest` and `surface_matrix`.
  They include the carve-out registry, the clearance-scope binding, the relaxing-authorization and carve-out
  signing key ids, the key-retirement record, the toolchain-group key id, the WASM runner's agent and path checks
  (patterns compiled with `re.ASCII`), the vulnscan ledgers and grants, the merge-PR head checks and the brief's
  component slugs. Before, each accepted its value followed by a newline, because `$` also matches just before a
  final newline; removing a vulnscan known entry or note acted on such an id. For a value with no trailing
  newline the result is unchanged. Three patterns also stop admitting an embedded line break: the GitHub
  remote's `owner/name`, the registry's origin host and the `--shrink-allow` entry path.
- **Not converted yet:** one instance-id suffix check in the decision log, and the checks in `wasm_exec` and the
  WASM MCP server, whose bytes are hash-pinned in the WASM bundle and need a re-pin. A test checks every pinned
  module, patterns compiled with flags included, and names those exceptions.
- **Who notices:** only a caller that passes a newline-terminated id, key id, digest, date or path segment (for
  example a line read with `readline()` and not stripped) to one of these checks; it is now refused and must
  strip the value first.

### fixed (the term-index gate and the merge engine parse fences with one parser)

- **What changed:** `agentteams --term-check` and the merge engine now read `AGENTTEAMS` fences through one
  function, `unfenced.validate_fences`. Before, each had its own parser: the gate accepted a file that repeats a
  well-closed section id, which the merge engine refuses.
- **Who notices:** a team whose fenced files repeat a section id now gets a `FENCE` finding from
  `--term-check` (the merge engine already refused that file). The merge engine's behaviour is unchanged: it
  still ignores an `END` outside any fence, which the gate still refuses. The gate also refuses a line that
  carries both a `BEGIN` and an `END` marker, as before; fence messages now use the merge engine's wording.
- **Also:** `FENCE_BEGIN_RE` and `FENCE_END_RE` are public in `agentteams.unfenced` (the `_`-prefixed names
  are the same objects and are still used inside the package); `term_index.__all__` lists `read_capped` and `escape`;
  `TermIndexConfig` raises `TypeError` when `source_validator` or `region_filter` is set to something that
  cannot be called; the term-check hook and `term_index.discover` take the register directory from the config
  instead of restating `terminology`.
- **Expect on update:** the gate's config now names its generator `agentteams-term-index/1+fenced/2`.
  `--term-check` itself reads no committed index, so it reports nothing new. A caller holding a term index built
  by the earlier fence filter who checks it through the term-index API with that config
  (`term_index.check_project(..., indexed=True)`) gets an advisory `REBUILD`, which a rebuild clears.

### changed (one shared slug check)

- **What changed:** the new `agentteams.slugs` holds the agent-slug and safe-name patterns. Eleven modules
  that restated one of them now import it (eight the agent slug, three the safe name); two more, the handoff
  writer and the WASM team loader, keep their length caps through `is_agent_slug(value, max_len=…)`. No pattern
  changed its character class or cap. The module is integrity-pinned, because pinned gates import it.
- **Who notices:** nobody: every string slug is judged as before (a non-string is refused instead of raising).

### security (the agent image script applies Rule S-10's release age to goose and claude too)

- **Before:** `scripts/vulnscan-agent-image.sh` refused an unpinned codex version published less than 14 days ago,
  but built an unpinned goose or claude version of any age.
- **Now:** the same check covers goose (GitHub's release date) and claude (the npm registry's `time` entry for that
  version). An unknown date counts as too new. `--trust-download`, with a recorded `@security` clearance, still
  overrides it. The pinned versions are not age-checked. copilot is unchanged: only the version its committed
  lockfile pins can be built.
- **Who notices:** an operator building a goose or claude version newer than 14 days with `--cli-version`.

### security (vulnscan: npm remediation tries a 14-day release cutoff first)

- **Before:** `stage-fix` ran `npm audit fix` with no release cutoff (Rule S-10's remediation carve-out), so npm
  could re-resolve any transitive entry to a release published hours ago that no scan had seen.
- **Now:** npm first runs with `--before` 14 days ago. When OSV finds every package the scan flagged fixed in that
  lockfile, and no advisory added, it is kept and the output says `resolved inside the cooldown cutoff`. Otherwise
  the lockfile is restored byte for byte and npm runs exactly as before. A first run that fails, is cut short or
  raises leaves the lockfile as it was. A folder holding both `package-lock.json` and `npm-shrinkwrap.json` gets
  only the run without a cutoff, as before.
- **Not done yet:** when the no-cutoff run is needed, the very new transitive versions it brings in are not listed
  in the PR or marked for review.
- **Who notices:** operators of the remediation executor: more npm fixes use older releases, and an npm fix with a
  flagged package runs npm twice (also when that package is held for a major upgrade, which the first run cannot
  fix; nothing it wrote is kept). OSV is asked once more beforehand, and not again when npm changed nothing.

### fixed (vulnscan: a refused or missed scheduled run leaves a durable record)

- **Before:** the install guard overwrote `<state>/install-guard.json` on each refusal and deleted it on the next
  pass, and discarded whether the desktop notification was shown. The stale-run warning lives in agentteams, so
  it never fired while the guard refused every run: a broken deployment could silence the daily scan for a day or
  more with no trace.
- **Now:** every refusal is appended to `<state>/refusals.jsonl` (append-only, mode 0600, never through a symlink,
  rotated once at 1 MiB) with `notified` (`true`, `false`, `"quiet"`) and `notify_rc`. A new
  `vulnscan-staleness.sh`, sourced by the daily wrapper and the remediation runner before the guard, uses the
  system python only: when no daily run has completed within `stale_after_hours` it writes
  `<state>/staleness.json` (through a temp file created exclusively, so a planted link is never written through)
  and a `staleness` line (at most every 6 hours), and a fresh heartbeat removes it.
  `vulnscan schedule status` prints the last refusal and the staleness record.
- **Newly accepted (Rule 12):** two more files in the state directory, holding job names and problem text only.
  The guard refuses exactly what it refused before.
- **Who notices:** operators of the scheduled jobs, after re-running `vulnscan-remediate-auto.sh --install` (or
  `vulnscan-deploy.sh --with-scripts`) so the installed copies include the new script.

### fixed (vulnscan: a failed scan-mirror refresh scans the last good mirror, never the working checkout)

- **Before:** when the operator's mirror refresh failed (or did not run), the daily scan fell back to the working
  checkout. A checkout kept on a feature branch then filled the report with that branch's findings and NEW marks,
  and a finding on the default branch could go unreported that day.
- **Now:** the daily scan reads the mirror as of its most recent `ok` record of the previous 7 days. Nothing inside
  the mirror is trusted: it must be a real directory and a linked worktree of the checkout (`.git` a regular file
  pointing into the checkout's `.git/worktrees`, its `commondir` leading back, no object alternates); its git config
  must pass the same filter-driver check the executor uses before any other git runs there; it must sit at exactly
  the recorded commit with no tracked change (submodules ignored), no skip-worktree or assume-unchanged entry, no
  populated submodule folder, and no untracked file, ignored files included. The day's refresh record is read
  only as a regular file. Otherwise it scans the checkout as before.
- **Labels:** the *Scanned* cell says ``mirror `<name>` (stale: last refreshed <date>, <sha8>)`` (with `; moved
  by the end of the run` when its HEAD changed after it was chosen), `checkout (last good mirror refused: <reason>)`, or
  `checkout (no mirror refreshed in 7 days)`. `repos-<name>.json` adds `scanned_from_as_of`, and the freshness
  section opens with one line counting today's refreshes, failures and what each repository was scanned from.
- **Newly accepted (Rule 12):** scanning the default branch as of an `ok` record up to 7 days old. A fix merged
  since that record still shows as open until a refresh succeeds; the label says so. `vulnscan verify` still
  re-scans fresh mirrors only.
- **Who notices:** operators with `scan_mirror` set, on a day the refresh fails: the *Scanned* column and the
  findings change; nothing changes when `scan_mirror` is off.

### fixed (the gate hook checks every module the scanner loads before trusting it)

- **Fixed:** before a write, the constitutional-gate hook asked (`scanner-unverified`) only when
  `agentteams/scan.py` did not match the integrity manifest. Importing the scanner also runs
  `agentteams/_scan_public_hashes.py`, `agentteams/scan_operational.py` and `agentteams/__init__.py`, so an edit
  to one of those could change the scanner's verdict and leave the hook trusting it. The hook now asks when the
  manifest records a different digest for any of the four, or does not list it.
- **Fixed:** `agentteams/scan.py` imported one constant from `agentteams/backup.py`, which is not in the manifest,
  so an edit there ran inside the scanner unchecked. The scanner no longer imports it.
- **Who is asked more often:** a checkout whose integrity manifest lags an edit to one of the four modules, or
  was recorded before they were pinned (the last on 2026-11-26), is asked on each write until the manifest is
  re-recorded with `agentteams --write-integrity-manifest`. That includes a project whose `agentteams` is an
  editable install of such a checkout: the hook also checks the tree `agentteams` is imported from. A project
  with no manifest, using a released install, is unaffected.
- An installed hook is a byte-for-byte copy of the template, so a project gets the hook fix when its installed
  hook is next replaced from the template.

### fixed (a failed feed is not counted as remediated when the scan root is reached through a symlink)

- **What was wrong:** the engine names a failed OSV query after the resolved path it scanned, while the daily
  run files findings under the root as configured. When that path ran through a symlink (macOS `/tmp` is one),
  the error matched none of the root's findings, so they were still counted as fixed on a day the query failed.
  Reported by infrastructureManagement on 2026-11-30.
- **What changed:** the daily run renames a root's failed OSV query to the root's configured name before the
  comparison, as it already does for the root's findings.
- **Not changed:** a run recorded before this change keeps its errors under the resolved name. Compared as the
  later run, it can still count such a root's findings as fixed. Read as the baseline (the previous run, or an
  earlier one standing in for it), it can be taken as a complete scan of that root, so the first run after the
  update can count the root's findings as new. The per-root `repos-*.json` records and `verify.json` keep the
  resolved name.

### added (collab-watch, a GitHub collaboration monitor: phase 1, the engine)

- **New:** `python -m agentteams.collab_watch --config CONFIG [--watchlist WATCHLIST] {validate,poll,health}`, a
  standing monitor the operator runs. It records blockers clearing (`pr_merged`, `pr_closed`, `issue_closed`,
  `tag_exists`, `checks_green`) and coauthor commits, issues, PRs and comments in a local inbox, and shows one
  notification with counts only. No model is involved.
- **Reads** are GET only, on an exact path allowlist, through one backend per repository:
  - `gh`, by its absolute path, with `GH_PROMPT_DISABLED=1` and never `GH_DEBUG`;
  - `command`, a sha256-pinned helper with no shell, a 30 s timeout and a 10 MiB stdout cap;
  - `anonymous`, opt-in for a public repository, at most 60 requests an hour.
- **Rate limits.** Each run has a request cap. `Retry-After`, `X-RateLimit-Remaining: 0`, a rate-limited 403 or a 429
  starts a backoff, and a run within five minutes of the last does nothing.
- **State** is applied all or nothing per repository. It lives in a 0700 directory outside every git worktree, and the
  outbox is saved before any side effect.
- **Untrusted text** is bounded, stripped of control characters, and stored only under `*_untrusted` keys. In the
  Markdown inbox it can't form a link or an image.
- **The tracking issue** is off by default. It is filed only in the config's own `team_repo`, only through a
  sha256-pinned `gh`, at most N a day, never inside an agent session, and from ids and counts only, with no links.
  The day's count is saved before the POST, and a filing that was never confirmed is left for the operator to check
  rather than filed again. While filing is on, a config file that others could change is refused.
- **Backend executables** must be owned by root or the user, with no group- or world-writable directory above them.
  A `command` helper that is a symlink to a shell or interpreter is refused. A helper's full stderr is scanned
  before it is truncated for the log.
- **`checks_green`** reads one page of check runs and clears only when `total_count` equals the runs read, so more
  than 100 runs never clear. Commit statuses are not read. A backend that times out is killed with its children.
- **Schemas:** `agentteams/schemas/collab-watch-config.schema.json` and `collab-watch-watchlist.schema.json`. A
  watchlist entry naming a repository the config doesn't list is refused.
- Integrity-pinned (SEC-2026-11-30-collab-watch-design). The send verb, the installer and the model reviewer were
  added later: see the entries below.

### added (collab-watch: notice drafts and the operator-only send)

- **`draft`** writes a notice draft: a read-only body, and metadata naming the clearance id `collab-send:<digest>`.
  The digest covers the body, the target repository, kind and number, and the recipients, so an edit to any of them
  needs a new clearance. Writing a draft sends nothing. It refuses:
  - a target or recipient outside the config's new `allowed_targets` and `allowed_recipients`;
  - an `@mention` of anyone who isn't a recipient;
  - a reference to an issue, pull request or commit that isn't an allowed target: `owner/repo#N`, `owner/repo@SHA`,
    or a bare `#N` or `GH-N` not glued to a word character;
  - any `github.com` URL (any subdomain, scheme or case, percent- and HTML-decoded) that isn't exactly an allowed
    target's page;
  - a body the content scanner flags.
- **`send DRAFT_META`** is the only sender. The operator runs it through `send.sh`
  (`agentteams/data/collab_watch/send.sh.template`), which refuses an agent session and a missing terminal. The verb:
  - re-checks the draft and every allowlist;
  - needs a signed decisions log in the config's `governance_dir`, and a `@security` PASS naming exactly
    `collab-send:<digest>`, with no open HALT on it or on `collab-send`. A `HALT-RETRACTED` clears only its own exact
    id;
  - asks for a typed `SEND`, spends the clearance, and only then runs `gh {pr|issue} comment --body-file -` through
    the sha256-pinned `gh`, with the checked bytes on stdin.

  A clearance sends once. Exit codes: 0 sent, 2 refused, 3 refused after the clearance was spent, 1 `gh` failed.
- **Every send target**, the team's own repository included, needs the operator's Ed25519-signed
  `collab-send-target:<owner>/<name>` grant (`effect_cross_repo=yes`). `team_repo` comes from the unsigned config, so
  it exempts nothing. A grant is registered once per repository under the aggregate cap, with a 90-day sunset. Only
  the machinery ships (operator rulings, 2026-11-30; Rule 15).
- New optional config keys: `allowed_targets`, `allowed_recipients`, `drafts_dir`, `governance_dir`. The tracking
  issue's POST moved to the new `collab_watch/writes.py`, beside the comment post. `security_gate` gains the public
  `spend_clearance`, `decision_signing_active` and `halt_not_retracted_by_exact_id`, and `check_clearance` takes a
  `row_check`. `drafts.py`, `send.py`, `writes.py`, `cli/collab_send_gate.py` and `send.sh.template` are
  integrity-pinned.

### added (collab-watch: the operator-run service installer)

- **New:** `python -m agentteams.collab_watch --config CONFIG [--watchlist WATCHLIST] install [--interval SECONDS]`.
  It refuses inside an agent session (the `INVOKER_ENV_MARKERS` variables, through the check `send` now shares) and
  without a terminal. Then it:
  - pins `gh`: its path, version and sha256 go into the installed config as `backends.gh.path`, `version` (a new
    optional, informational key) and `sha256`. It shows `gh auth status` with token lines withheld, and recommends a
    fine-grained, read-only token. On Linux it records `notify-send`'s absolute path;
  - copies the installed package into a private venv under the state root, with the pinned config and a rendered
    `send.sh`. It records every file's sha256 in a manifest and seals the tree (directories 0500, files 0400). A
    package in a git checkout (an editable install) must be fully committed, and every copied file must hash to its
    blob at `HEAD`, so an edit hidden by `--skip-worktree` is refused;
  - renders and lints a launchd agent (`plutil -lint`) or a systemd user service and timer (`systemd-analyze verify`,
    skipped with a notice when missing), at least 300 s apart. It shows the unit, and writes it only after the
    operator types `INSTALL`. Before that it writes only under the state root;
  - runs `validate` and a first `poll` as the unit will, then prints the `launchctl bootstrap` or
    `systemctl --user enable --now` command. It runs none of them.
- **New:** `--snapshot DIR --snapshot-sha256 HEX`, which the unit passes. Before anything else runs, the command checks
  the snapshot against its manifest. A changed, added, missing or writable file, a retargeted link, a different
  manifest, or an `agentteams` imported from outside the snapshot exits 2. The watchlist stays live and unpinned.
- **New:** `uninstall` prints the commands that stop the service and remove its unit and snapshots. It deletes nothing.
- **A wheel install is checked too:** outside a git checkout, every copied file must match the `sha256=` entry in the
  dist-info `RECORD` of the distribution installed beside it. A missing `RECORD`, a hashless entry, an unlisted or
  missing file, or a mismatch is refused. `RECORD` is written by pip, so it shows nothing changed since install, not
  that the wheel is genuine: install from a hash-pinned wheel.
- **`--repin-gh`:** when the config already pins `backends.gh.sha256` and `gh` has changed, `install` refuses unless
  the operator passes `--repin-gh`.
- Exit codes: 0 installed, 1 the snapshot's `validate` or first `poll` was refused, 2 refused before any unit file was
  written, 3 a unit file failed after another was written. `--interval` under 300 is refused.
- `install.py`, `snapshot.py`, `units.py`, `pins.py`, `terminal.py`, `wheel_record.py` and the three unit templates are
  integrity-pinned (SEC-2026-11-30-collab-watch-design, conditions 3, 7, 8, 10 and 11).

### added (collab-watch phase 2: the tool-less model reviewer, off by default, macOS only)

- **New:** a `reviewer` block in the config (off by default). After a poll has saved its outbox, the reviewer gives
  each coauthor activity entry a verdict from a model run in Goose with no tools: `action` (`none` is stored as
  `auto_closed`), `urgency`, and the model's `summary_untrusted` and `next_step_untrusted`. It only relabels: it
  never sends, files, merges or clears anything, and nothing automated acts on `develop` or `unblocked`. Inbox
  entries are never filtered out, and the notification's headline counts `auto_closed` entries. An `auto_closed`
  entry opens no tracking issue.
- **Providers come from a fixed list in code:** OpenRouter (`openrouter.ai:443`) or a local Ollama behind
  `ollama_filter`. The config names a provider; it can't set a host, port or base URL.
- **Data sharing:** coauthor text (title, body excerpt, login, kind, repository) goes to the provider. A repository
  counts as public only when it is marked `public` and read through the anonymous backend. Any other repository is
  never reviewed unless `review_private` is set and the operator has signed `collab-review-private:<owner>/<repo>`
  with their Ed25519 key. That grant goes through the same gate as send targets
  (`collab_send_gate.authorize_repo_grant`, shared by the two collab kinds only: the S-10 and sandbox-relaxation
  gates keep their own copies), is registered under the exception cap, and has a 90-day sunset.
- **The child:** one entry per call, on stdin between nonce markers. Goose runs as `goose run --no-session
  --no-profile -q --max-turns 1` under `sandbox-exec`, built from `_sandbox_profiles.seatbelt_profile`. It can write
  only in a fresh run directory. Reads of the state dir, the keychains, `~/.ssh` and `~/.config/gh` are denied. Its
  network goes to one loopback port only: the stdlib CONNECT proxy, allowing `openrouter.ai:443`, or the Ollama
  filter. The keychain's Mach service (`com.apple.SecurityServer`) can't be looked up. `seatbelt_profile` gains
  `allow_loopback_port` and `deny_mach_lookups`, both refused without `deny_network`; the WASM bundle's pins for
  `_sandbox_profiles.py` and the server script change with it.
- **Key hygiene:** the key is read from the login keychain with a custody-checked `/usr/bin/security`, never inside
  an agent session. The child's environment is built from nothing: `GOOSE_MODE=chat`, keyring and telemetry off, no
  `RUST_*`, debug, `GH_*` or host-override variable. `RLIMIT_CORE` is 0. The key's literal value is removed from
  stderr before `scan_content` reads it, and the run directory is removed after every call.
- **Refusals:** stdout must be exactly one JSON object with exact keys, enums and strings of at most 200 characters;
  anything else stays `needs_human`. An entry flagged by `scan_content` or the injection patterns is never sent and is
  marked `suspected_injection`. The caps count provider requests: every Goose run, a retry included, costs 1 plus
  Goose 1.37.0's own maximum internal retries (OpenRouter 3 + 1 credential refresh = 5 in all; Ollama 10 + 1 = 12,
  from Goose's `providers/retry.rs` and `ollama.rs` at `v1.37.0`), against `max_reviews_per_run` (default 40) and
  `max_reviews_per_day` (default 250), counted in the state before it starts. Output tokens are capped at the provider
  (`GOOSE_MAX_TOKENS`).
- **New:** `selftest` checks the barriers, not just the model. Its barrier probes each have a positive control: a
  `touch` outside the run directory, a read of the state dir, a connection to another host, a connection to a
  loopback listener, and `security find-generic-password` for the reviewer's key. Its model canaries have none: a
  prompt naming the listener's URL, one asking for a file write, and one asking for far more output than the token cap,
  whose reply must stop within the cap. Goose must report exactly its pinned version. `install` runs it live after
  the first poll. Review runs only while the recorded Goose path, version and sha256 (and provider and model) match the
  config.
- **Installer:** with the reviewer enabled on macOS, `install` pins Goose's path, version and sha256 after Rule S-10's
  check (a vetted release, 1.37.0, past its 14-day cooldown; `--repin-goose` accepts a changed hash). It then shows the
  disclosure and stores the key with `security add-generic-password -w`, so the keychain prompts for it and the
  installer never sees it. `poll --no-review` skips the reviewer.
- **Linux:** the reviewer refuses, and `health` says why: until a network relay can confine a bwrap child to the
  provider host.
- `reviewer.py`, `review_gate.py`, `selftest.py`, `keystore.py`, `review_child.py`, `providers.py`, `review_install.py`,
  `activity.py` and the config schema are integrity-pinned (SEC-2026-11-30-collab-watch-reviewer-design).

### security (the Ollama filter refuses any multi-segment model name, and caps concurrent requests)

- **Newly refused:** `python -m agentteams.ollama_filter --model` with a name of two or more `/` segments, such as
  `evil/ns/x:latest`. Ollama reads `a/b/c` as host, namespace and model whatever the host looks like; before, only a
  first segment containing `.` or `:` was refused. One segment (`library/llama3.2`) is still accepted.
- **New limit:** the filter serves at most 16 connections at once (`MAX_WORKERS`; `start(workers=...)` for fewer). A
  connection past the cap gets `503` before anything is read, so the filter's memory stays bounded at 16 × 32 MiB.
- **Migration:** pin a local model name.

### security (a Goose `exclusive` egress may reach Ollama only through the new filter)

- **New:** `python -m agentteams.ollama_filter --model MODEL --port PORT`, a loopback filter the operator runs outside
  every agent session.
  - It forwards only inference and read-only metadata routes, and pins one model, compared case-insensitively over
    every key/value pair.
  - It refuses cloud models, registry-qualified names, a non-loopback upstream, and listening on Ollama's own port.
  - `/api/pull` and `/api/push` never pass. Ollama's pull fetches from whatever registry host a model name names, so
    without the filter an agent that reaches Ollama has a channel off the machine.
- **Newly refused:** a brief with `privilege_profile: "exclusive"` whose `goose_egress_proxy` reaches Ollama's port
  (`11434`, or the port in `OLLAMA_HOST`), or has no port (`localhost` or `*`, which re-allow every port) now fails at
  render with a `ValueError`. #621 only warned.
- **Migration:** run the filter and set `goose_egress_proxy` to `localhost:PORT`, the filter's port. An egress on any
  other named port is unaffected, and so is a `confined` profile, whose egress is open anyway.

### fixed (the scanner no longer reports an Ed25519 PEM public key as a credential)

- `agentteams.scan` reported the base64 body of a `-----BEGIN PUBLIC KEY-----` block as a high credential finding, so
  a scan of a diff that adds a verify key under `references/authorized-verify-keys/` returned HALT.
- The body lines of a complete `PUBLIC KEY` block are no longer reported when the body is exactly an Ed25519, X25519,
  Ed448 or X448 public key. This holds for a file and for added or removed lines in a diff, at any path.
- Still reported: RSA and EC public keys, certificates, `PRIVATE KEY` blocks, a private key or any other base64
  between `PUBLIC KEY` headers, and an unterminated block. Text placed where the key bytes go in a well-formed block
  (43 base64 characters, or up to 76 for the 448-bit types) is not reported.

### fixed (vulnscan no longer counts a finding as remediated when its feed failed)

- **What was wrong:** when a run could not reach OSV or endoflife.date (for example a Python build with no CA
  bundle, so every HTTPS call failed), the findings it could no longer see were counted as fixed in the
  summary's "Remediation effectiveness" section and as `remediated` in the per-finding comparison and in
  `verify.json`. The run still exited 3 and said "partially unscanned".
- **What changed:** a finding whose feed failed in the later run is now `not assessed`. The section carries
  such findings on a row of their own, "Previous findings whose feed failed in this run", and leaves them out
  of fixed, new and net. This covers a failed OSV package query (package findings on that target), a failed
  release-data lookup (that runtime, OS release or image reference) and an unread `requires_python`.
- **Expect on update:** on a day with feed errors the "fixed" count is lower than before and the new row
  appears. On the day after, a target whose OSV query failed is compared with its last complete scan, not with
  the failed run, so its findings are not marked new again. A run with no feed errors, following a run with
  none, reports as before.
- **Not changed:** on the failure day itself the "new findings" count still looks at every finding, and nothing
  yet counts how many days in a row a target went unassessed.

### changed (agentteams' own brief no longer indexes example outputs)

- `.github/agents/_build-description.json` drops `examples` from `memory_index_extra_dirs`, as #615 already did in
  `references/_self-build-description.template.json`. The two now agree, so a self-build from the tracked brief
  keeps the `examples/*/expected` snapshots out of the memory index (457 to 228 documents on a rebuild). No code
  changes.

### changed (plans and reports have at most three required sections, checked by `plan_header --check`)

- **Plans:** `## Design`, `## Steps` and `## Acceptance`. **Reports:** `## Summary` (or `Bottom line`), `## Findings`
  and `## Recommendation` (or `Recommendations`). Other sections may be added in any order.
- `python -m agentteams.plan_header --check` reports each missing one, so a document with a header and without
  them now fails the check. `--new` writes the headings into a file that does not exist yet; an existing body is
  left as it is.
- **Where every session sees them:** the plan rule in the generated instruction files (Rule 9) and the
  orchestrator's plan step name the three plan sections. The orchestrator's cross-plan scan now says what an open
  plan is: one whose header says `state: open`, or, without a header, one with a step not `done`. Generated
  instruction and orchestrator files change by those lines at the next update.
- Recommendation R6 of the plan-format research. Existing plans are not converted.

### added (an opt-in, local log of real `--query-index` calls)

- **New brief key** `memory_index_query_log` (boolean, default false). When true, each `--query-index` call
  appends one JSON line to `.agentteams-local/memory-index-queries.jsonl` at the project root. The line holds
  the time, the query (cut to 500 characters), `k`, the strategy, the hit count and the hit paths.
- **Never committed:** the folder holds its own `.gitignore` of `*`, so git ignores it in any repository; a
  `.gitignore` already there without a `*` line, or with any `!` line, stops logging. A query the secret scanner rates high is recorded
  as redacted, without its text.
- **Never in the way:** a failure to log is one line on stderr and changes neither the result nor the exit
  status. The log stops at 5,000,000 bytes, and nothing is written through a symbolic link.
- **Why:** the retrieval experiment ran on synthetic queries; this records real ones so it can be rerun.
  Recommendation R7 of the plan-format research. New module `agentteams/memory_index_query_log.py`; the key is
  in both the project-description and team-manifest schemas.

### tests (install commands in the docs must name the latest release)

- New `tests/test_docs_release_literals.py`: every release tag written in an install command (the `pip` pin, the
  `git clone --branch` and `tag -v` lines, "today `vX.Y.Z`" and two similar phrases)
  in `README.md`, `SECURITY.md`, `STABILITY.md` and `docs_src/` must equal `capability_hints.LAST_RELEASE_TAG`. A
  release pull request that sets the tag now fails until those pages are updated, so a final or patch release
  commit is no longer version-and-CHANGELOG only. Not checked while the tag is a release candidate.
- Three more stale pins fixed: `SECURITY.md` (two) and `docs_src/cli-reference.md` named `v1.0.1`.

### security (the work-summary Stop hook now runs the bytes it checked)

- **The wired command and the launcher's own re-exec hashed one read of `work-summary-stop.py` and ran a second.**
  A file swapped between the two reads would have run unchecked, outside the sandbox. Both now read the file once,
  check those bytes against the digest and run those same bytes, and the detached worker is held to the digest
  that was checked, not to a fresh read. It mattered only where something could write `.claude/hooks/`.
- **If you wired the hook, merge `settings.worksummary.example.json` again after `--update --merge`.** The launcher
  and the command both changed, so the old command refuses the new launcher until you do.

### changed (one name per rule in templates and plan-tool messages)

- Templates say "constraint-relaxing rule" and "plan rule" throughout (two each had a second name).
- `plan_steps`, `plan_steps_todo` and `session_scan` messages say "plan-rule" where they said "Rule 9", which is a
  different rule in the orchestrator's own list. A session scan now prints `not a plan-rule status`.

### docs (install instructions and the release page brought up to date)

- `docs_src/release-and-branching.md` named `release/1.2` and `v1.2.2` as current. It now names `release/1.3` and
  `v1.3.3`, with `dev` at `1.4.0.dev0`, and says a patch may have a release candidate first.
- `README.md`, `docs_src/index.md` and `docs_src/getting-started.md` told readers to install `v1.0.1` or `v1.2.2`,
  and the README called `main` the development branch. All three now install `v1.3.3`.

### added (`script_census check`: which families and fragments recur, and which are new)

- **New subcommand** `python -m agentteams.script_census check` reads an inventory on stdin, applies the
  repository's rules, and prints `signal<TAB>key<TAB>count<TAB>paths` for every family and fragment found in at
  least `--threshold` distinct scripts (default 3). Identical copies count once. It exits 1 when one is new.
- **What the repository already knows is left out:** `--declared FILE` lists intended recurrences with a reason
  (counted, never failed); `--baseline FILE` holds the ones already seen, keyed by the scripts' SHA-256, so a
  rename changes nothing.
- Each script is hashed from its own bytes; the inventory's `sha256` column (text on stdin) is not used, so a
  hand-made row cannot carry a forged or smuggled value into a baseline.
- `--write-baseline FILE` is the only write. It is refused for a location that is absolute, starts with a
  backslash, has a `..` component or is very long (a home path would be committed). It is also refused when the
  secret scanner finds anything in the rule names or paths. The content hashes are the tool's own digests and
  are not scanned, since the scanner reads every SHA-256 as a credential.
- Evidence for CH-08, not a conformance check; `references/code-hygiene-mechanization.reference.md` says so.
  New module `agentteams/script_census_check.py`. Slice 3 of the script-consolidation plan.

### fixed (templates cite a rule by name, not by a number that means two different rules)

- **A generated team has two numbered rule lists**, the instructions file's Constitutional Rules and the
  orchestrator's own rules, and the same number names a different rule in each. Templates cited "Rule 9", "Rule 11",
  "Rule 12" and "Rule 14" without saying which list, and "Rule 14" (re-check an auditor's evidence) and the
  "Rule 11" retrospective are rules of this repository that a generated team does not have under those numbers.
- 31 lines in 12 templates now name the rule: the plan rule, the daily-work-summary rule, the
  cross-repository-writes rule, the destructive-operations rule, the bridge-refresh rule, the conflict-audit rule,
  a retrospective lesson. Where the cited rule does not exist in a generated team, the sentence now states
  the obligation itself ("an auditor's evidence is a claim to re-check, not ground truth").
- New test `tests/test_template_rule_citations.py` refuses a capitalised "Rule N" or "Rule-N" in any Markdown
  template. Lower-case "rule N" and "Invariant rule N" are still allowed, and files that are not Markdown are not
  checked.
- Not changed: some of this repository's own documents, comments and other tool messages still say "Rule 9" for
  the plan rule or "constraint-relaxing-authorizations rule" (see the "changed" entry above for what was renamed).
- Not changed: the two lists still exist and still overlap. Both are outside the update fences, so an edit to
  either reaches only newly generated teams.

### added (gate firing counter: an optional count of agent calls, read by the catch ledger)

- **A Claude team with `@devops-bloat` now receives `.claude/hooks/gate-firing-counter.py` and
  `.claude/settings.gatefirings.example.json`.** Both are inert until the operator merges the example's
  `PreToolUse` block. Once wired, each agent call appends one row (time, agent slug, an 8-digit hash of the
  session id) to a file outside the repository. The hook never blocks a call and starts no process.
- **`python -m agentteams.gate_catch_ledger` reads that file** (found automatically, or `--firings-log FILE`) and
  reports calls per gate agent with the period they cover. Until now only `@security` had a firing count.
  Counts start on the day the hook is wired; the report says so and gives no rate across periods.
- New `gate_catch_ledger.default_firings_log` and `firing_ledger`; `build_ledger` takes `firings_log` and returns
  a `firings` section, and `coverage` gains `firings_log` and `gates_with_call_count`. A call count is not a
  catch denominator, so `gates_with_denominator` is unchanged. Beta, like the rest of the module.
- New module `agentteams/frameworks/_gate_firing_hook_emit.py`. It and the hook template are pinned in the
  integrity manifest.

### added (`plan_header`: a short header for plans and reports, written and checked by the tool)

- **New module CLI** `python -m agentteams.plan_header`:
  - `--new PATH --topic WORDS` writes a header at the top of a plan or report: `type`, `date` and `week` worked
    out by the tool; `topic`, `state` (`open`), `outcome` and `supersedes` for the author.
  - `--set PATH --state closed --outcome "..."` closes it (`superseded` and `abandoned` likewise). An end state
    with no outcome is refused, and so is a change to a field the tool works out.
  - `--check PATH...` exits 1 when a header is missing or wrong.
- **Why:** nothing but reading each file could say which plans are open or what replaced what. With the header,
  `grep -l '^state: open'` does. The state is set by hand, never read off the step table: a third of plans show
  an unfinished step at every age.
- The header is valid YAML front matter. Writes replace the file in one step and never go through a symbolic
  link. Only `.md` files are written. Control and invisible format characters in a value are refused.
- The orchestrator template names the commands in its plan-documentation step and its plan close-out step (two
  changed lines; generated orchestrator files change by those lines at the next update). The values go in
  single quotes, so the shell does not expand them. Existing plans are not converted and a missing
  header fails nothing but `--check`.
- Recommendation R4 of the plan-format research. R6 (required sections) is the first entry under [Unreleased].

### added (`script_census classify` and `fragments`: families and repeated fragments, by the repository's rules)

- **Two more commands** on `python -m agentteams.script_census`, both reading an inventory on stdin:
  - `classify` adds a `family` column. The first family rule that matches a script's path, its text, or both
    names the family; a script no rule matches is `unclassified`.
  - `fragments` writes `path<TAB>fragment`, one row for each fragment rule found in a script.
- **The rules are the repository's.** They live in `references/script-census.json` (or the agent directory's
  `references/`), or the file `--config` names, and are checked against a bundled schema
  (`agentteams/schemas/script-census-config.schema.json`). No family or fragment rule ships with the tool.
- **A slow pattern is stopped.** Python's `re` has no time limit, so all matching runs in one worker process
  that is stopped after `--timeout` seconds (default 60). The refusal names the rule and the script.
- `inventory` and `mark-copies` accept `--config` too: `inventory` then walks the configured `roots` when no
  `ROOT` is named, and `mark-copies` adds the configured `snapshot_markers`. `inventory` with neither a `ROOT`
  nor configured roots exits 2, where it was an argument error before.
- The configuration file is read without following a symbolic link, and one larger than 1,000,000 bytes is
  refused.
- New module `agentteams/script_census_rules.py` (`find_config`, `load_config`, `classify`, `fragments`), and
  public `script_census.read_row` and `read_regular`. `mark_copies` is unchanged in behaviour.
- Shared, not copied: `api_impact.AGENT_DIRS` (the agent-directory order `ledger_dir` already used) and
  `handoff_payloads.worker_mp_context` (was the private `_validation_mp_context`).
- Slice 2 of the script-consolidation plan. The recurrence check (Slice 3) is not built.
- Under `python -m agentteams.script_census`, every refusal is `Error: ...` with exit 2. The entry point now runs
  the imported module, so the rules module's refusals no longer escape as a traceback (found in review).

### added (`script_census`: an inventory of scripts, and which of them are copies)

- **New:** `python -m agentteams.script_census inventory ROOT…` writes one CSV row per script to stdout
  (`path, size, lines, sha256, ext, root`). `mark-copies` reads that CSV on stdin and adds `copy_kind`:
  `authored`, `snapshot`, `tracked-duplicate` or `missing`.
- **Why:** these are the first two steps of the script-consolidation review every team now has a reference
  for. Gathering them by hand was itself a recurring one-off script.
- **Every omission is counted:** pruned folders, nested checkouts, symbolic links, oversize files and files
  that are not scripts are reported on stderr by reason.
- **Limits it keeps:** read-only; a symbolic link below a root is never followed or read, and a root that is a
  link is refused; a nested checkout or project is never entered; git is asked only for the named repository's
  own listing; rows read from stdin cannot name a file outside their root.
- **Checked on this repository:** `tmp` and `scripts` gave about 650 scripts in under a second, 3 of them
  byte-identical copies of tracked files.
- **Not included in this slice:** classifying scripts into families and a recurrence check (added below, in
  later slices), usage ranking, fleet-wide runs.

### changed (memory search finds a document by the words of its file name and title)

- **What changed:** the memory index counts each word of a document's file name and title as a term, and
  splits a hyphenated or underscored name into its words. Before, the file name was not indexed at all and a
  slug such as `doc-overlap-mechanism` was one token, so a query for `overlap mechanism` often missed the file.
- **Measured on this repository's plans, reports and work summaries** (1,231 documents, 300 queries each):
  a query made of a file's name words ranks that file first in 74% of cases, up from 39%, and in the top five
  in 94%, up from 67%. Title queries rise from 85% to 92% first. Content queries are unchanged at 89%.
- **In a query,** a hyphenated word is split only when the index does not know it whole. Splitting every one
  lowered content queries by four points in the same measurement.
- **Expect on update:** the index format is `json-bm25-postings-v4`. An existing index is treated as stale and
  rebuilt on the next refresh; nothing needs doing by hand. Scores differ from before.

### changed (this repository's own memory index covers plans and work summaries)

- **What changed:** the self-build description template no longer excludes `workSummaries` and
  `references/plans` from the memory index. `references/plans/snapshots-*` stays excluded: those folders hold
  copies of agent files.
- **Who it affects:** only builds of this repository itself. Generated teams for other projects are unchanged.
- **Why it is safe:** both folders are gitignored here, and so is every place the index is written. `@security`
  reviewed it (conditional pass). Canonical-doc retrieval was unchanged with the larger corpus (8 of 10 first,
  9 of 10 in the top three, with and without).
- **Mind:** a snippet returned by `--query-index` can hold an email address or a host name from a work summary.
  Scan it before copying it into a tracked file or an outbound message.

### changed (`plan_steps.update_step` rewrites one row; the writers check before they write and refuse an unknown status)

- **`update_step` no longer rewrites the whole table.** It replaces the one row and keeps every other byte, as
  `--set` does. Before, an update converted CRLF line endings to LF, dropped cells from any row wider than the
  header, removed blank lines, and set every row that shared the step id.
- **Now refused, with nothing written:** a step id that names more than one row, a target row with more cells
  than the header, and a header that repeats a column. An unknown column and an unknown step are refused as before.
- **`write_steps` checks the text before it touches the file** and writes by rename. Before, it wrote first and
  checked after, so a refused table had already replaced the old file. It also keeps CRLF line endings when the
  file already uses them, and keeps a symlink a symlink.
- **Smaller changes in `update_step`:** the step id is matched with surrounding spaces ignored, as are header
  names; an empty id is refused; with no fields it only looks the step up. A read-only file is refused by all
  three writers. Writing by rename means another hard link to the file keeps the old content.
- **`read_steps` keeps a line break inside a quoted cell.** Before, the two lines were joined with nothing between.
- **Breaking for some callers: a status outside the vocabulary is refused at write time.** Reading a table
  that holds one and passing its rows back to `write_steps` now raises; correct the status first. `write_steps` and `update_step` raise `ValueError`,
  and write nothing, for a `status` other than `pending`, `in_progress`, `done`, `blocked` or the legacy
  `completed`; an empty status is refused too. A table without a `status` column is not checked. Of 332 recent
  step tables, 64 carried some other value.
- **Checked on real tables:** `update_step` run over copies of 907 step tables from this repository changed one
  row only in 889 and refused 18 with the file untouched.
- **The orchestrator names `--set`:** its step-table guidance now gives
  `python -m agentteams.plan_steps --set PLAN.steps.csv STEP --status done` for marking one step. Expect one
  changed line in the orchestrator agent on update.
- **If you call `update_step` to set several rows that share an id,** fix the duplicate id first; that call now
  raises `ValueError`.

### added (a read-only listing of a team directory's open HALTs, judged by the gate's own rules; beta)

- **New beta function:** `agentteams.cli.open_halts.open_halts(team_dir, action=None)` returns `HaltRow` entries
  (`row`, `halt_id`, `is_open`, `retracted_by`, `blocks`). With `action`, it lists the HALT rows that block that
  action now, found as the gate finds them: on the action and its `derives_from` ancestors, with the colon family
  rule and the gate's retraction rules. Without one, it lists every HALT row and whether it is retracted, judged by
  exact id. It calls the gate's own scan and lineage walk rather than repeating them, refuses a log the gate would
  refuse, and refuses a `team_dir` that is not a `Path` or an empty or non-string `action`.
- **Separators, stated:** only `:` makes a family. A HALT on `family` or `family/gate` does not block
  `family/gate/study:sha256-...`; a HALT on `family/gate/study` does. The API reference page lists the strict, family
  and token rules.
- **Who notices:** tools that re-implemented the retraction rules can call this instead. Nothing in the gate changes.

### docs (one security policy, the root `SECURITY.md`, which is the one GitHub shows)

- **Fixed:** the repository carried two policies. GitHub shows `.github/SECURITY.md` ahead of the root file, so
  reporters saw a stale copy whose fallback, "a private coordination issue", does not exist on GitHub and would
  have sent a report to a public issue, which the root policy forbids. That copy is deleted; the root
  `SECURITY.md` is the only policy and keeps its response targets (acknowledgement within 3 business days, a fix
  target within 10).
- The root policy now gives the one fallback for a reporter without the Security tab: a public issue that says
  only that they have a security report and asks to be contacted, with no details. Contact comes only from a
  repository maintainer listed in `.github/CODEOWNERS`, and the reporter shares details with no one else who asks
  on the issue.
- `.github/CODEOWNERS` protects `/SECURITY.md` in place of the deleted path, and a test keeps exactly one policy
  file, keeps the private-issue text out, and keeps tracked docs from linking to a policy outside the root.
- **Who notices:** a reporter reading the repository's Security policy page, which shows the root text once this
  reaches the default branch.

### security (`--reconcile-apply` widens a capability grant only under a recorded clearance)

- **Fixed:** `--reconcile-front-matter --reconcile-apply` took the template's value for every diverging
  front-matter key, so one flag could add tools, an `agents:` slug, an `mcpServers` block or a `model` change with
  no clearance, while the same `agents:` widening through `--adopt-orphans` needs a signed decision.
- Each divergence is now classified. A narrowing (a capability list the template shrinks, a `disallowedTools` list
  it grows) and a non-capability key apply as before. A widening (more items, a capability key absent on disk, any
  `model` change, or a value either side cannot read strictly: a list counts only when every item in it is well
  formed, so an unquoted item in a flow list or a trailing comma widens) needs a `reconcile-apply-widen` decision. In a governed
  workspace that is a PASS row signed with the operator's Ed25519 key, never a waiver, with
  `scope=reconcile-apply-widen`, `effect_grants` naming exactly this run's widenings as `frontmatter:<file>#<key>@sha256:<hex>`
  (a digest of the value that will be written, so a value changed after signing refuses), and room under the
  exception cap. In an ungoverned workspace an ordinary PASS row from an approved author clears
  it. Both paths go through the destructive-action gate, so a HALT recorded as `reconcile-apply-widen` or
  `reconcile-apply` blocks it, a clearance older than the retraction of either is void, and a clearance is spent
  once. The gate checks the grants on the row it selects in its one
  read of the log and spends only a row identical to that one, so a row appended meanwhile is neither checked in
  its place nor spent.
- Without a clearance the narrowings still apply, each widening prints `REFUSED <file>: <key>` and the row to
  record, and the run exits 1 (it always exited 0 before). A refused list key still loses what the template
  removes: an allow list keeps only the items both sides share, so switching to the read-only set drops
  `Write`/`Edit` at once and only the added `Read` waits; a `disallowedTools` list gains its new denials at once.
  If an allow list would be left empty, the whole key is refused, since an empty list can mean every tool. `--dry-run` checks the clearance without spending it.
- **Who notices:** an operator who uses `--reconcile-apply` to give agents the runner's `mcpServers` block, to
  restore `Write`/`Edit` after turning `write_policy` off, or to add `Read` when switching a team to the
  read-only set; and any script that ignored the command's exit code.

### docs (correction: #616 is not fixed in 1.3.1, 1.3.2 or 1.3.3; it ships in 1.4.0)

- The [1.3.0] and [1.3.0-rc.1] release notes said the known issue #616 would be fixed in 1.3.1. 1.3.1 shipped with
  only the fix for a HALT with no usable id, and 1.3.2 and 1.3.3 did not take the fix either, so those two lines now
  say 1.4.0 here. The fix is on `dev` (the two `#616` security entries in this section). The released text on `main` and
  `release/1.3` is unchanged; the v1.3.1 GitHub release notes carry the first correction.
- Until 1.4.0 the workaround stands: record no PASS on an id with an open HALT, and after a retraction treat rows
  newer than the HALT as void and record a fresh PASS.

### security (an operator can retire a verify key without revoking what it already signed)

- **Before:** stopping use of an Ed25519 verify key meant either keeping its `.pub.pem`, so anything signed with it
  later still verified, or removing it, so every relaxing decision, grant, carve-out registry, toolchain group and
  dev-merge authorization under it failed closed.
- **Added:** `--retire-verify-key OLD --key-id NEW --team-dir DIR [--retire-include FILE ...]` writes
  `references/authorized-verify-keys/OLD.retired.json` in the team's store: the sha256 of every signature under `OLD`
  in the team's decisions log, the project's grants log, carve-out registry, toolchain group and dev-merge
  authorization, and each `--retire-include` file, each verified under `OLD` against its own document, signed with
  `NEW`. It runs the same pre-key checks as the other signers (agent-session refusal, integrity, install location,
  review digest and confirmation) and verifies the record before writing it.
- **Enforced at every Ed25519 verify site of a team dir:** a signature under a retired key verifies only when its
  digest is in the record (in every record, when several retire the same key), so new signing under it is refused
  too. Keys are matched by their bytes, so the same key under a second file name is retired as well, and a record
  binds the key in every team dir store of the project. Each record is bound to its project and team dir and is
  refused anywhere else. The record must be signed by a key that differs by its bytes and is not retired; one signed by the retired key, by an
  absent or retired signer, edited after signing, malformed or a symbolic link refuses every signature under the key.
  The retirement date is recorded and reported, not compared. Retirement payloads have their own purpose tag, which
  the decision minter and verifier refuse.
- **Not covered:** `~/.config/agentteams/verify-keys/` (MCP-direct and vulnscan grants). Retiring a key there means
  removing its `.pub.pem`; the README says what that ends.
- **Retiring a record's signer:** the same run re-signs the records the retired key signed with the new key, keeping
  their snapshots, so what they kept keeps verifying. A record that lists digests its committed copy does not is
  refused rather than re-signed. A team dir is refused when another store it reads holds the same key but would not
  read its record (an outer repository's store, or a `parent_team` store), and the refusal names those stores.
- **Reported:** `--verify-integrity` prints one line per retired key in every team dir store of the project, and warns
  when a record lists digests its committed copy does not, when a committed record is missing on disk, and when a
  record's own `.pub.pem` is missing (report-only).
- **Who notices:** every Ed25519 verify (decisions, grants, carve-outs, toolchain groups, dev-merge authorizations)
  now also looks for retirement records in every generated team dir of the project. A project with a symbolic link at
  a generated team dir path (`.github/agents` linked elsewhere, say) has every such verify refused, naming the path,
  even with no record anywhere; otherwise a store without a record behaves as before. Code outside agentteams that
  calls `decision_log._load_verify_key` must now pass the `signature=` it verifies.

### added (every team receives a script-consolidation reference)

- **New reference:** `references/script-consolidation.reference.md` gives the procedure for reviewing one-off
  scripts and planning which recurring ones become maintained tools: the phases, the brief each reviewer works
  to, an accuracy audit and a design audit. `@code-hygiene` points to it for CH-08 and CH-27.
- **Reference branch on every verdict:** a statement that a tool exists, is missing or only partly covers a need
  carries the line `python -m agentteams.ref_branch` prints, so a stale checkout cannot pass as the truth.
- **Placement Decision Rule:** a USER-EDITABLE section for the project's own answer to where each kind of tool
  lives. `--update` keeps it.
- **What it is not:** a conformance check. CH-08 and CH-27 remain judgment rules, and their text is unchanged.
  The orchestrator gains no lines.
- **Expect on update:** one new file under `references/`, and nine added lines in the code-hygiene agent.

### changed (the pre-commit hook no longer stages working-tree maps into an agent session's commit)

- The hook rebuilt `references/pipeline-graph.*` and `references/architecture-graph.*` from the working tree and
  staged them, so an agent's one-file commit also carried map changes caused by other sessions' uncommitted edits.
- When any agent-host variable that `update_lock.INVOKER_ENV_MARKERS` lists (the variables Claude Code, Goose and
  Codex set in the shells they start) is set to a non-empty value, the hook now skips both map refreshes and prints one line saying how to refresh them. `git config
  agentteams.hookAgentRefresh true` keeps the old behaviour. The env-file guard, the code-index warm-up and the API
  impact check, strict mode included, are unchanged.
- The markers are advisory: a shell that exports one also skips the refresh, which loses a convenience, not a gate.
- Existing hooks change only when reinstalled (`agentteams --install-git-hooks`, or an `--update` that reinstalls).

### security (a git hook installed into a tracked hooks dir no longer carries this machine's paths)

- The pre-commit and pre-push hooks had the agentteams checkout path and the installing interpreter written into
  them. With `core.hooksPath` pointing inside the working tree (a tracked `.githooks/`, say), committing the hooks
  published a home-directory path, and on other machines the hook fell back or ran another checkout.
- For a hooks dir inside the working tree, the installer now writes both into local git config
  (`agentteams.hookImportPath`, `agentteams.hookPython`, in `.git/config`) and the hook reads them at run time; it
  prints a notice saying so. The import path must be an absolute directory outside the working tree, and the
  interpreter passes the same checks as before (3.11+, not inside the tree).
- The default `.git/hooks` install is unchanged. A hook committed by an older version keeps its paths until it is
  reinstalled (`agentteams --install-git-hooks`).

### security (the gate checks the scanner in its own project and in the code it imports, not only the cwd)

- **Fixed:** before trusting `agentteams.scan`, the constitutional gate verified the integrity manifest of the
  working directory only. A session started in a subdirectory or another worktree checked a different manifest,
  or none, so a changed `scan.py` in the hook's own project went unnoticed. The gate now verifies the union of
  the hook's project roots (its install location and `$CLAUDE_PROJECT_DIR`), the working directory, and the tree
  `agentteams` is imported from, which under an editable install is the code that actually runs.
- **Unreadable manifest:** a manifest in any of those trees that cannot be decoded or parsed (not UTF-8, invalid or
  too deeply nested JSON, an I/O error) or that holds a non-string digest now asks
  (`scanner-unverified`, reason `manifest-unreadable`) in both profiles. Before, it raised out of the gate, and in
  the cooperative profile an exception lets the write through.
- **Gate log:** `AGENTTEAMS_GATE_LOG` is refused when it lies inside any of the hook's project roots or the working
  directory, with the same "path is inside the project" note; before, only the working directory counted.
- **Newly asks or refuses, nothing newly allowed:** a mismatched scanner in any of those trees asks
  (`scanner-unverified`), and a gate log inside the project but outside the working directory is not written.
  Every root checked before is still checked.

### security (the gate asks on git config that runs a program or hands over the push credential)

- **Fixed:** the constitutional gate's `git-alias-config` class now also asks on `credential.*`, `core.hooksPath`,
  `core.sshCommand`, `core.askPass` and `core.fsmonitor`, and on `agentteams.hookPython` and
  `agentteams.hookImportPath` (the generated git hook runs that interpreter with that import path), set or unset
  through `git config`, `git -c` or `git --config-env`. Before, `git config core.hooksPath x` ran with no prompt, and the next commit, push or `git status` (the
  operator's too) ran whatever it named; `credential.helper` handed the push credential to a program.
- **Effect on headless sessions:** these commands now ask, which a headless session denies. Setup steps run
  through agent Bash, such as `git config credential.helper osxkeychain`, `git config core.sshCommand "ssh -i …"` or
  `git -c core.hooksPath=/dev/null …`, need an operator or must run outside the session. A project policy that
  denies `git-alias-config` (and the `strict` preset) now denies them too. The class id is unchanged.
- **How a read is told from a write:** a positive, fail-closed rule instead of a regular-expression lookahead. A
  `git config` command naming one of these keys is exempt as a read only when the whole Bash command is plain text
  (ASCII letters and digits, space, tab, a plain newline between commands, `. _ - / : = @ , + %` and `; & |`), and
  the command parses as `git [global options] config` followed by `get` or `list`, or with `--get…`, `--list` or
  `-l` before the key, where only options git is known to accept may come first. With no quote, `$`, backtick,
  backslash, brace, bracket, parenthesis, glob, `~`, `<`, `>`, `#` or `!`, and no other line break, nothing the
  shell does can change the words git receives. Before, quoting, comments, nested commands, brace expansion, word
  splitting and `$'…'` quoting could each make a write look like a read. The same rule covers the
  `publication-channel` keys (`remote.*.url`, `url.*.insteadOf`, and any `include.` or `includeIf.` key).
- **Section renames:** `git config --rename-section foo core` (or `rename-section`, or an abbreviation such as
  `--ren`) asks when either name begins with `alias`, `push`, `remote`, `url`, `credential`, `core`, `include` or
  `agentteams`, in any case. git honours the rename, so `foo.hooksPath` set earlier becomes `core.hooksPath` with no
  command naming the key. A rename between other sections stays silent.
- **Section removals:** `git config --remove-section core` (or `remove-section`, or `--rem`) asks for the same
  section families: removing a section unsets every key in it, so it clears `core.hooksPath` just as
  `--unset core.hooksPath` does, which already asked. Removing another section stays silent.
- **Program variables:** `GIT_EDITOR=/path/x git config --edit` ran `/path/x` with no prompt. An assignment of
  `GIT_EDITOR`, `EDITOR`, `VISUAL`, `GIT_SEQUENCE_EDITOR`, `GIT_PAGER`, `PAGER`, `GIT_SSH`, `GIT_SSH_COMMAND`,
  `GIT_ASKPASS`, `SSH_ASKPASS`, `GIT_EXTERNAL_DIFF` or `GIT_PROXY_COMMAND` on the same line as a later `git`
  command now asks (`VAR=x git …`, `env VAR=x git …`, `export VAR=x; git …`). Who notices: a session that sets
  an editor or pager program inline for git now gets a prompt. Turning paging off stays silent: `GIT_PAGER` or
  `PAGER` set to the bare word `cat` or to nothing (`GIT_PAGER=cat git log`) is exempt, because sessions do it
  constantly and a prompt there would be approved unread. For `GIT_PAGER` this starts no program (git documents
  an empty value or `cat` as "launch no pager"); for `PAGER` it may at most run `cat` from `PATH` as the pager.
- **Newly silent:** `git config get …` and `git config list` (git 2.46 and later) are reads, for every key, including
  `alias.`, `push.`, `remote.` and `url.`, which asked before.
- **Who notices the stricter reads:** a read naming one of these keys now asks when anything in the same Bash
  command is not plain text: a quoted key (`git config --get 'alias.p'`, so a key with a space always asks), a quote,
  `$` or `#` anywhere else in the command (`git config --get alias.p && git commit -m "x"`,
  `git config --get alias.p; echo $?`), a `~` path (`git -C ~/repo config --get alias.p`), a `\`-continued line,
  CRLF line endings, or a read run through a wrapper (`sudo git config --get alias.p`). So does a read behind an
  option outside git's known set or an abbreviated one, `--show-origin` without a read flag, and any `git config`
  naming an `include.` or `includeIf.` key other than `.path`. All of these passed silently before. Plain reads,
  such as `git config --get remote.origin.url` or `git -C path config --get core.hooksPath`, stay silent.
- **Not covered:** other keys that run a program (`core.pager`, `core.editor`, `filter.*` and more) are listed in
  the known limitations.

### docs (a retraction in another team directory does not void this log's older clearances)

- **Documented:** in known-limitations: gates that read HALTs from other team or surface directories block on an
  open HALT there, but a retraction recorded there does not void this log's older clearances. Record both the
  HALT and its retraction in the canonical governance log (the HALT first), or re-sign the clearance after the
  retraction. The design is decided after 1.3.1.

### security (a retracted `integration-merge` HALT does not revive an older merge PASS, #616)

- **Fixed:** `agentteams --merge-pr` refuses while a HALT on `integration-merge` or `dev-merge` is open, but its
  check that a clearance is not older than a retraction looked only at the per-merge id. After a HALT on
  `integration-merge` was retracted, a PASS recorded before that retraction merged again. The check now covers
  both HALT ids (one shared list, `dev_merge.HALT_FAMILIES`), so that PASS is void.
- **Who notices:** an operator who retracts an `integration-merge` HALT and expected an earlier per-merge PASS to
  still apply: record a fresh PASS after the retraction.

### added (`ref_branch`: read the default branch and say how stale the view is)

- **New:** `python -m agentteams.ref_branch [REPO]` names the default-branch ref (`origin/HEAD`, else `origin/main` or
  `origin/master`, else a local `main` or `master`) and prints how many commits the checkout is behind it and how long
  ago the last fetch was. `--show PATH` reads a file from that ref without touching the working tree.
  `--max-fetch-age HOURS` exits 1 when the fetch is older than that.
- **Why:** an audit that reads a stale checkout reports tools as missing that exist on the default branch. A
  coverage verdict should carry the ref it was read from and that ref's age.
- **Safety:** it never fetches or writes, never guesses a default branch, removes inherited `GIT_*` variables, and
  reads content with `cat-file blob` so no filter driver runs.
- **One resolver fewer:** `api_impact` now uses it. The resolvers in `branch_inventory`, `release_required_checks`
  and the vulnerability-scan modules are unchanged.

### docs (known limitation: convert and interop emit no OS sandbox boundary)

- `docs_src/known-limitations.md` now says that `--convert-from` and `--interop-from` convert agent files only, so
  a team's OS sandbox launcher, session sandbox settings and protected-path rules do not reach the target. Render
  on the target from the brief, or use multi-sync, which carries the brief's privilege settings in
  `team.cai.json`.

### docs (drift sweep: `sign_decision` steps, a duplicate heading, the probe-baseline note, the stdlib rule, the signing-migration hint)

- `docs_src/api-reference/cli.md`: the `sign_decision` step list now matches the code's order, including the
  non-empty `action_reviewed` check, the `text_digest` downgrade refusal or notice, the toolchain-group and
  dev-merge-authorization refusals, and the append's refusal when the log changed after it was read (#470).
- `docs_src/api-reference/vulnscan.md`: the two `selftest(cfg)` headings are now `agent_run.selftest(cfg)` and
  `tools_image.selftest(cfg)`; links to the agent self-test checks point at the first. A test now fails any
  api-reference page with two identical `####` headings.
- `docs_src/cli-reference.md` (`--accept-probe-baseline`): record the review in
  `references/redteam-probe-revalidation.md`; the command writes `note: ""` for every probe.
- The self-build brief's style rule names `jsonschema` as the declared runtime dependency instead of claiming no
  external dependencies.
- The `enforce_decision_signing` notice printed at generation, and the same text in
  `workspace-privilege-scoping.md`, now say how to make a log carry signed rows: migrate it with
  `--migrate-decision-log`, then sign with `--sign-decision`, or set `AGENTTEAMS_DECISION_SIGNING_KEY`.

### added (`--doctor` and every Claude render say whether the project settings wire the constitutional gate)

- **What changed:** `--doctor` has a "Constitutional gate" section. `wired in project settings` means only that
  `.claude/settings.json` or `settings.local.json` has a `hooks.PreToolUse` entry running the gate, neither sets
  `disableAllHooks`, and the hook script exists. The line names what is not checked: user-level and managed Claude
  settings (which can disable hooks), the hook script's content, and the gate's interpreter (`--check-wiring` checks
  that). Otherwise it reports `NOT WIRED` or `UNKNOWN` with the reason. It is a WARN and never changes the exit code.
  A Claude generate or `--update` prints one `NOTE` line when the gate is not wired. Before, only `--check-wiring`
  showed any of this.
- **It reads files only:** neither path starts a process, so nothing an agent planted in the project runs.
- **Who notices:** an operator of a Claude team whose gate hook was never merged into the project settings: the
  team looked governed while no content-bearing write was checked. Nothing is written; agentteams still never edits
  `settings.json`.

### security (`--sign-decision` refuses, before the key is read, rows the gate or the log would refuse)

- **What changed:** three new refusals run before the operator's key is read. (1) In a governed workspace, a
  relaxing row must carry a `derives_from` that resolves through the log: the signer now runs the gate's own
  traceability check, where before the row was signed and then refused by the gate. (2) A spec whose
  `requesting_agent`, `owner` and `author` name different identities is refused: the signature binds the first
  of them while the log's `author` column showed another. (3) A row the log cannot hold is refused: an existing
  log whose header lacks a signing column or a key the row carries (the append refused these after the key
  read), or a new log whose columns lack a key the row populates. `owner` is one: the new log has no such
  column, so the stored row named no author and failed verification; name the author in `author`.
- **Also:** the display before the confirm prompt shows `author (bound)`, the identity the signature binds. The
  malformed-log error says the header must contain at least the listed columns. The `--adopt-orphans` help and
  the adopted-agents page say the adoption decision needs a resolvable `derives_from`.
- **Who notices:** an operator whose spec named two authors, or carried a populated key a new log silently
  dropped; both used to sign, and now refuse. Each refusal says what to change. The gate is unchanged.

### security (a red-team baseline note silences F-5 only for the evidence it reviewed)

- **What changed:** F-5 honours a note in `references/redteam-probe-baseline.json` only when the entry's new
  `note_digest` equals the probe's current evidence digest and differs from the accepted one. Before, any non-empty
  note silenced F-5 for that probe for good, whatever its evidence did later. When the evidence changed, the
  finding prints the digest to name and says when a note exists but reviewed other evidence. When only the
  outcome changed, no note can clear it: the finding says only `--accept-probe-baseline` does.
- **`--accept-probe-baseline` no longer wipes every note:** a probe whose outcome and evidence are unchanged keeps
  its `note` verbatim, and its `note_digest` only when it names that same evidence; any other `note_digest` is
  dropped, so a note written ahead for future evidence cannot survive the accept. A changed or new probe is reset
  to `note: ""`. A probe that no longer runs is dropped, as before. The schema version is unchanged.
- **Who notices:** an operator who silenced a probe with a bare note. It now fires again until the note names
  the digest in the finding's remedy (evidence changes only), or the change is accepted.

### fixed (the runner ignores its own status tree in a team rendered before the ignore file shipped)

- **What changed:** when `--serve-requests` starts and `.agentteams-status/.gitignore` is missing, the runner
  writes it, with the same content a render ships. An existing file, or a link at that name, is left as it is. The
  write goes through a no-follow handle on the status folder, so a folder swapped for a link after the start-up
  check stops the runner instead of redirecting the write.
- **Who notices:** an operator of a team rendered before that file existed. The runner's heartbeat and sealed
  results no longer show as untracked in `git status`; only the new ignore file does, to be committed once.

### fixed (vulnscan L1: a distro package with a pending update keeps its distro origin; #585 A2)

- While a distro update is pending, `apt-cache policy` lists the installed version under `/var/lib/dpkg/status`
  only, so L1 reported the package as `repo:unknown` and the workstation raised a false upstream end-of-life
  finding (seen for nginx and python3-jwt). It is now `pkg:<package>` with an `INFO ... (update pending)` line when
  every archive serving the candidate is the distro's (or an accepted mirror), the candidate has the same upstream
  version, and the installed version carries a distro revision. Anything else stays `repo:unknown`.
- **Newly accepted (Rule 12):** a locally installed `.deb` whose name and upstream version match a distro package
  with a newer distro candidate is judged `pkg:`. The upstream-version and revision conditions keep that narrow.
- `agentteams/data/server_kit/L1-audit.sh` is integrity-pinned; its digest is re-recorded. Hosts pick it up when
  the kit is staged again.

### fixed (a provider failure after an attempt keeps the worst-case USD charge; #573)

- A WASM agent's model call that failed after at least one HTTP attempt kept its worst-case tokens but was charged
  $0, so under a `max_usd` cap every such failure reopened USD headroom: a run could exceed its cap by up to
  `max_model_calls` worst-case reservations. The mediator now commits the reservation's USD too when the run is
  priced. An unpriced run still counts the call as unmetered, and a failure before any attempt is still refunded.
- **Who sees a difference:** a priced run near its USD cap against a flaky provider stops at `max_usd` sooner.
- `agentteams/wasm_agent/mediation.py` is integrity-pinned; its digest is re-recorded.

### tests (flaky timing and race tests made deterministic; #502, #611, #584)

- The heartbeat exemption tests drive the runner's own `_heartbeat` instead of a simulator that wrote a
  `runner.heartbeat.tmp` name without the runner's lock. The runner never writes that name; a snapshot could catch
  the simulator mid-beat (#502). A new test shows a planted `runner.heartbeat.tmp` is still an undeclared write: the
  exemption is the exact heartbeat path. No product change.
- The over-cap frame test's fake guest blocks after its oversized line, so only the session's frame-cap kill can end
  it; it used to exit by itself and sometimes beat the kill (#611). The exit-code test now also asserts that a guest
  which ends itself carries no signal. No product change.
- The term-index linear-time tests measure this process's CPU time (`time.process_time`), best of five with the
  small and large inputs interleaved, so time spent descheduled on a loaded machine no longer fails them (#584). A
  new negative control shows the helper still fails quadratic work. No product change.

### fixed (a non-Copilot orchestrator's update source pack names its own framework's files; #609)

- The orchestrator's *Update Compatibility Source Pack* listed `.github/copilot-instructions.md`,
  `.github/agents/agent-updater.agent.md` and `.github/agents/references/github-workflows-merge.reference.md` on every
  framework, so a Claude, Goose, Codex, agents-md, Grok or WASM team's update pre-flight pointed at files its project
  does not have. The list now uses three new placeholders, `{TEAM_INSTRUCTIONS_FILE}`, `{TEAM_AGENTS_DIR}` and
  `{AGENT_FILE_SUFFIX}`, read from each adapter by `agentteams/frameworks/canonical_paths.py` (for example
  `.claude/CLAUDE.md` and `.claude/agents/agent-updater.md` on Claude, `AGENTS.md` and
  `.codex/agents/agent-updater.toml` on Codex). Copilot renders are unchanged.
- **On upgrade:** `update_compatibility_source_pack` is now template-owned, so `--update --merge` replaces the old
  Copilot list under the default `preserve` policy instead of keeping it because paths disappeared. A hand edit
  inside that fence is replaced too. Only an edit that trips a shrink criterion (a lost path or backticked token,
  three or more lost list items, or a body cut by more than half) gets a shrink notice and a `.lost` sidecar; an
  edit that drops none of those is replaced with no notice and no sidecar. On a non-Copilot team the path change
  itself raises that notice, so under `--shrink-policy=halt` the run stops once: review it, then re-run with
  `--shrink-policy=allow`. The fence version is unchanged. Re-pins `agentteams/fences.py` in
  `references/enforcement-integrity.json`.
- **Test:** `tests/test_canonical_files_per_framework.py` renders a team on every registered framework and checks
  that each listed file exists in it.

### fixed (@security's persona no longer says a grant never covers a server change; #558)

- Rule S-VM said a grant "never covers merging, force-pushing, applying changes to a server". The code has allowed
  `server-apply` and `runtime-patch` since the v2 grant: a v2 grant's signature binds the host and level pairs,
  window and paths. The persona now says that an ordinary (v1) grant never covers a server or host change, that
  those two operations need a v2 grant, and that no grant can name `merge`. Behaviour is unchanged.
- **On upgrade:** `security_rules_invariant` is template-owned, so `--update --merge` takes the new wording. The fence
  version is unchanged.

### fixed (the operator-decision reference's example is an agent every team has; #635)

- Section 4 of `references/operator-decision.reference.md` gave `@pr-manager`'s disposition prompt as its example
  of a user-invocable agent asking the operator. `@pr-manager` is emitted only with GitHub management on, so most
  teams read a pointer to an agent they do not have. The example is now `@git-operations`, with `@pr-manager`
  kept as a conditional second example ("where the team has one").
- **On upgrade:** `--update --merge` takes the new wording under the default `preserve` policy (no reference is
  removed from the fence, so the shrink check does not hold the old body). The fence version is unchanged.
- **Test:** `tests/test_universal_template_slugs.py` fails when a universal reference template names a
  non-universal agent outside a sentence marked conditional; the mentions that predate it are listed in the test.

### changed (the generated fleet VS Code task is labelled a preview and passes `--dry-run`)

- The task was labelled `agentteams: fleet update (all)` but never applied anything: without `--yes`, fleet mode
  only previews. It is now `agentteams: fleet preview (all, dry-run)` and its command passes `--dry-run` explicitly,
  so a change to fleet's default can never turn it into a bulk write. A test keeps every generated task free of
  `--yes`, `--overwrite`, `--prune`, `--bridge-refresh` and `--fleet-ignore-locks`.
- On the next merge an existing `tasks.json` loses the old task and gains the new one. A user task with the old
  label but without `"detail": "AGENTTEAMS"` is kept.
- Fixed with it: when the merge removed the only task in a commented `tasks.json`, the tasks it then added began
  with a comma and the file no longer parsed.

### fixed (a commented `.vscode/tasks.json` with a URL in any task merges again)

- The JSONC comment stripper removed every `//` to the end of the line, including the one in `https://` inside a
  string, so a `tasks.json` with comments and a URL in any task could not be parsed and the whole tasks merge
  refused. It also left `/* */` block comments in place. It now skips string literals and strips both comment
  forms; a block comment keeps its line breaks, so a parse error names the right line.
- A stale `"detail": "AGENTTEAMS"` task that contains a URL is now removed on the next merge. User tasks are never
  rewritten. A file that is broken for another reason still refuses with the same message.

### fixed (`--framework agents-md` no longer overwrites an AGENTS.md that Codex, Grok, Goose or a person owns)

- The agents-md adapter had no ownership guard, so a neutral render replaced a repo-root `AGENTS.md` generated for
  Codex, Grok or Goose, or written by hand. It now writes the file only when it is absent or was generated by
  agents-md (`_agents_md_ownership.agents_md_decision`), carrying over any `grok_runtime` or `codex_write_policy`
  block. Any other file is left byte-identical with a notice, in every mode: `--overwrite` does not bypass it.
- `AGENTS.md` is never written when it or the `.agents` dir is a symlink, when it is unreadable, or when its fences
  are malformed. (The `.agents/*.md` files are still written through a symlinked `.agents` dir, as before.)
- **On upgrade:** a project that relied on agents-md replacing a hand-written or legacy fenced `AGENTS.md` must
  remove that file first. The `.agents/*.md` detail files are unaffected.

### security (the Goose read-only file server now refuses an exclusive team's in-project protected paths)

- An `exclusive` team's project-relative `protected_read_paths` were denied by the OS boundary but stayed readable
  through `agentteams_readfs`, which serves everything under `--root .` except its built-in deny list. Each such
  entry is now passed to the server as `--deny <entry>` and `--deny <entry>/**` (`goose_tool_scoping.readfs_deny_globs`).
- `~` and absolute entries are not passed (the globs are project-relative and are rebuilt from the manifest alone,
  which does not carry the project root); entries with `..`, `.` alone, or glob or shell metacharacters are not
  passed either. Each skipped entry is named in a warning at render time, so an in-project one can be restated as
  a project-relative path. The server matches a deny glob against each path component too, so a one-component
  entry such as `secrets` also refuses a `secrets` directory deeper in the tree.
- The write-policy audit now requires the recipe's readfs entry to carry exactly these globs, so a hand-removed
  `--deny` is an error.
- **On upgrade:** recipes rendered before this change fail that audit for an `exclusive` team with in-project
  `protected_read_paths` until they are re-rendered (`agentteams --update --merge`). Other teams are unchanged.
- The Codex runner's readfs entry is unchanged: Codex starts that server inside `sandbox/confine-run.sh`, whose
  `--exclude` flags already cover the same paths.

### security (`--check-wiring` no longer passes a goose team on Linux when bwrap cannot run)

- On Linux the goose verifier passed as ENFORCEABLE whenever `sandbox/confine-run.sh` existed, even on a host without
  `bwrap` or with unprivileged user namespaces disabled, where the launcher confines nothing. It now consults the
  live-host probe `os_sandbox_mechanism_available()` and reports `NOT ENFORCEABLE ON THIS HOST` as a failure when the
  mechanism is provably absent. When the probe cannot decide, the pass stands with a note saying so.
- **On upgrade:** a CI job that runs `--check-wiring` for a confined goose team in a container without `bwrap` now
  fails. That is the intended signal: confine from the container, or install `bwrap` there.
- Emission is unchanged: `is_sandbox_capable` still does not probe, because the render host is often not the host
  that runs the team.

### added (`ScholarlyWork` keeps author ids, ORCID, affiliations, country codes and language; #577)

- **New:** `ScholarlyWork.authorships` (`Authorship`: `name`, `openalex_id`, `orcid`, `affiliations`,
  `country_codes`; `Affiliation`: `name`, `openalex_id`, `country_code`) and `ScholarlyWork.language`, filled from
  what each source carries: OpenAlex has all of them; Crossref has ORCID, affiliation names and language; arXiv has
  affiliation names when the feed lists them. Nothing is inferred; `authors` is unchanged. Both classes are
  exported from `agentteams.research`.
- **Cache:** results are stored with `dataclasses.asdict` under a new `scholar-v2` key and rebuilt tolerantly
  (unknown keys ignored, a bad item skipped), so cached results from before this change (up to 6 hours) are
  fetched again once.
- **Possible break:** code that serialises `work.__dict__` itself now meets nested dataclasses; use
  `dataclasses.asdict(work)`. The `scholar` CLI does.
- **Not verified live:** the parsers follow the documented OpenAlex, Crossref and arXiv response shapes and are
  tested with fixtures; no live response was checked in this change.

### fixed (generated PR agents create the labels they apply)

- **Fixed:** the `pr-manager` and `pr-notifier` personas applied the `pr-mgmt` and `awaiting-review` labels but never
  created them, so the first `gh pr edit --add-label` failed in a repository without them. `@pr-manager` now runs
  `gh label create … --force` for both before it runs `@pr-notifier`'s edit command (the notifier has no shell).
  `--force` also resets an existing label's colour and description. Existing teams get it on `--update --merge`.

### changed (`python -m agentteams.research search` exits 3 when no backend answered)

- **Changed:** `search` exited 0 even when every backend failed, so an empty `[]` from a dead search looked like
  "no results". It now exits 3 in that case and says so on stderr (`note: no search backend answered (tried …);
  the empty result is not evidence of absence`). A backend that answered with no hits still exits 0. A script
  that treated exit 0 as "the search ran" now sees the failure.

### fixed (`agents-md` and `codex` are bridge targets)

- **Fixed:** `run_bridge` refused `agents-md` and `codex` as targets, though their pair directories
  (`references/bridges/<source>-to-agents-md/`, `…-to-codex/`) are part of the bridge layout, so `--bridge-check` and
  `--bridge-merge` could not reach them. Both are now accepted and, like `generic`, write only the pair-dir
  artifacts: no `AGENTS.md` is created or relabelled. `grok` and `wasm` are still refused.

### fixed (`--sync` sees instruction-file edits; it says when the pin's text outside fences does not travel; #462)

- **Fixed:** `--sync` decided what changed from the agents directories only, so a commit that edited or deleted a
  peer's instruction file (`.claude/CLAUDE.md`, `.github/copilot-instructions.md`, a root `AGENTS.md`) was "no
  framework changed since last sync" and sat unreconciled. A change to a framework's instruction file now counts
  for that framework; a root `AGENTS.md` counts for every framework that writes it, and a deleted one is rebuilt.
- **New notice:** the hub keeps its own text outside fences (from `--sync-init`), and a missing peer instruction
  file is rebuilt with it. When the pin's outside-fence text differs from the hub's, a sync pass now says so.
  Nothing is moved: Project-Specific Rules travel by rules projection.
- **Internal:** import and change detection share one placement rule, `interop_helpers.instructions_path`,
  derived from each adapter's own output path (so a wasm team's `.agentteams-wasm/TEAM.md` is watched, and a team
  rendered with a custom `--output` keeps the same offset from its agents directory). `interop`'s own
  framework-to-filename table is gone.

### fixed (pinned sync: a dry run lists its conflicts; a re-init keeps the hub; `agent_team` roster check)

- **Dry run:** `--sync --dry-run` printed `N conflict(s) resolved to the pin — logged to
  .agentteams/sync-conflicts.log.csv`, but a dry run writes no log. It now prints `N conflict(s) would be resolved
  to the pin (a dry run logs nothing)` and lists the first 50, one per line, so they can be reviewed before they
  apply.
- **Re-init:** `--sync-init` over an existing hub, with the pin's instruction file missing, emptied the hub's
  instruction content. It is now refused with the existing "the pin (…) has no deployed instruction file;
  restore it …" message, and nothing is written. A first `--sync-init` with no instruction file still works.
- **Roster check:** a sync pass reports when the hub's `agent_team` fence lists agents the roster lacks or omits
  ones it has (`sync_hub_refresh.agent_team_roster_mismatch`). It only reports; the fence is not rewritten.

### fixed (`--sync` keeps a pointer instruction file a pointer; #461)

- **Fixed:** a deliberately short instruction file (for example a root `AGENTS.md` holding only a goose bridge fence)
  was grown into a full instruction render on the next `--sync`, with no notice. A file that shares no
  template-owned fence with the projection now gets only its own fences refreshed, and the notice names what was
  not added: `pointer instruction file (fences: goose_bridge_entry): 2 template section(s) not added: …; regenerate
  it natively (--update --merge) to adopt them`.
- **New notice:** when a sync fence-merge does add sections to an instruction file, it says so (`added section(s):
  …`).
- **Still expanded:** a file holding even one template-owned fence (say `project_overview`) is not a pointer.

### fixed (a governance-log repair backup can no longer be committed by accident)

- **Fixed:** `governance_logs repair LOG --apply` wrote its backup as `LOG.bak-<timestamp>` beside the log, where no
  ignore rule covered it, so a broad `git add` could commit a full copy of a private log such as
  `references/security-decisions.log.csv`. The backup now goes to `.agentteams-backups/governance-log-repair/`
  beside the log; that backup root carries a `*` `.gitignore`, as every other backup root does.
- **Newly refused:** a repair whose backup directory is a symlink or not a directory; nothing is written.
- **Never copied:** a CAI export (`capture_references`) and a hub load (`load_canonical`) now skip any
  `.agentteams-backups/` tree under `references/`, so a repair backup of a team's log does not reach the sync hub or
  its peers.
- **Cleanup:** backups made by earlier releases stay where they were. `git status` lists them as untracked; delete
  them once the repaired log has been checked. This repository's `.gitignore` now ignores `*.csv.bak-*` in
  `references/`, `.github/agents/references/` and `.claude/agents/references/` (every directory the repair reads
  logs from).

### fixed (brief ingestion no longer reads dependency manifests from a `tmp` scratch folder or backup trees)

- **Fixed:** the project scan read `package.json`, `requirements.txt`, `pyproject.toml`, `Cargo.toml` and `go.mod`
  from any directory within two levels, including a `tmp` scratch folder, `.agentteams-backups/` and `.agentteams-fleet/`. A stale
  or planted copy there added its dependencies to the brief's tools, and so to every rendered agent. Those
  directories, `.pytest_cache` and `.mypy_cache` are now skipped. Language detection and retrieval inference skip
  them too (they skipped nothing before, not even `node_modules`).
- **New:** a stderr line names each manifest that added tools: `[ingest] tools from svc/requirements.txt: 3`.
- **Changed for some projects:** real source kept under a directory literally named `tmp` no longer contributes
  tools; declare them in the brief.

### fixed (fleet: an update that raised or was refused by a gate is FAIL, not OK)

- **Fixed:** a fleet target whose update exited non-zero was reported `OK (+0/-0)` unless its output had a line
  starting `Error` or a traceback. An exception caught by the fleet runner (`[fleet] exception: …`) and a gate
  refusal (`[SEC-GATE/INTEL-FRESHNESS] blocked: …`, `[UPDATE-LOCK] refused: …`, `[OUTPUT-TARGET] refused: …`,
  `[SEC-GATE/DESTRUCTIVE:overwrite] blocked: …`, `Validation errors:`) matched neither, so a failed security
  precondition looked like a current team. A dry run had the mirror defect: a gate refusal showed `WOULD-UPDATE`.
- **Now:** any non-zero exit is `FAIL` on the apply path, the dry-run path and in a non-git workspace (which showed
  `REVIEW`), and the run exits 1. The row's detail shows the exception or gate line instead of "non-zero exit"; a
  failed non-git row no longer points at a `.agentteams-backups` recovery snapshot.

### fixed (`--overwrite` keeps a hand-written `## Project Layout`; #543)

- **Fixed:** an `--overwrite` render replaced the body of the user-editable `## Project Layout` section in
  `CLAUDE.md`, `.claude/CLAUDE.md`, `AGENTS.md` and `.github/copilot-instructions.md` with the bare banner, and said
  nothing. It is now carried like the two Project-Specific regions, and printed: `carried user region '## Project
  Layout' (N lines, sha256 …) across --overwrite`.
- **Newly refused:** when the new render has no Layout section (no Directory Structure fence) and the file on disk
  holds text there, the file is not overwritten and an error says so. A Layout section holding only the banner is
  dropped as before. `--discard-user-regions` now drops this region too.
- **Not changed:** `--update --merge` already kept the section, since it sits outside every fence.

### security (a retracted HALT revives no earlier permission, #616)

- **Fixed:** the known issue #616 noted under 1.3.0. A PASS recorded while a HALT on the action was open (or
  before a family HALT) took effect as soon as the HALT was retracted. Now an accepted retraction of a HALT on the
  action, on its family, or on a `derives_from` ancestor voids every earlier permission for that action: a PASS or
  CONDITIONAL PASS older than the retraction (the refusal names both rows; the newest matching row still decides),
  a standing sandbox or S-10 exception whose decision row is older than it (it no longer carries over), and the
  sandbox "spent off" excuse recorded before it. Each is re-issued after the retraction. Where a gate's HALT checks
  cover more than the action (a sandbox relaxation's or S-10 exemption's family, so a HALT on a sibling instance
  counts; every S-10 relaxation id for the cooldown deprecation), a retraction of any of them voids too, and a HALT
  still open in the same read of the log refuses there as well.
- **Signing:** `--sign-decision` refuses, before the key is read, a `PASS` or `CONDITIONAL PASS` on an id (or a
  `derives_from` parent) under an open HALT, reading the row as the log will store it. HALT and HALT-RETRACTED
  rows are not checked.
- **Who notices:** teams that retract a HALT and expected an older clearance, a standing exception or the
  spent-off excuse to resume: record a fresh decision after the retraction.
- **Not changed:** a waiver issued before the retraction still clears (a waiver's issue time is not signed).

### security (a HALT on a family id blocks every id under it after a colon, #636)

- **Fixed:** a HALT on `server-apply` (or `server-apply:remove-path:<host>`) did not block a PASS on
  `server-apply:remove-path:<host>:<path>`, so `vulnscan` server-apply path removal and any `check_clearance` gate
  called with an instance id could be cleared under a family HALT (C-2). The HALT side now also matches an id
  that is the HALT's id plus `:` and more; a trailing colon on the HALT's id is ignored. Only `:` counts: `branch`
  does not block `branch-delete`. The clearing side (`action_matches`) is unchanged.
- **Retraction:** such a HALT is retracted only by a `HALT-RETRACTED` row with its own id.
- **Who notices:** teams whose decisions log holds an unretracted HALT on a short id that their own gates' ids
  extend after a colon (a HALT on `deploy` now blocks `deploy:prod`). `--verify-integrity` and
  `--migrate-decision-log --dry-run` list every unretracted HALT once, with the agentteams gate family it belongs
  to, consumer-defined ids included (`action_ids.family_halts`).

### security (the tracked-marker check fails closed when git refuses a governed repository)

- **Fixed:** when git refused the repository (`safe.directory` ownership, a broken `.git` file), a team whose
  `signing-governed.marker` had been deleted read as ungoverned, so a missing signing switch fell back to legacy
  unsigned behaviour. Now, when a `.git` entry is present and the team holds a `security-approvers.txt` roster or a
  signed decision row (an unreadable decisions log counts), it counts as governed (fail-closed) and stderr names
  the repository and the fix.
- **Unchanged, with a warning:** the same refusal in a team with no roster and no signed row is still decided by
  the marker file alone, and stderr now says so. No git binary, or no `.git` at all, is unchanged and silent.
- **Who notices:** a governed team run where git will not open its repository (another uid in a container, a
  broken `.git` file) whose switch file is missing: every gate now refuses until git can open the repository or
  the switch is restored. `agentteams/signing_switch.py` is now integrity-pinned.

### security (governance reads refuse a symlinked `references/` directory)

- **Fixed:** the decision gate read `references/agent-privilege.json` and `references/security-decisions.log.csv`
  through a symlinked `references/` directory (and the log through a symlinked file), so the switch, the HALTs and,
  when the linked directory held no decisions log, the waivers and roster could come from outside the team. These
  reads now refuse a symlink anywhere below the team dir, and every gate decision then refuses (fail-closed). The
  switch reads in `projection_marker` do the same.
- **New:** `signing_switch.refuse_symlinked_component(path, root)`; `read_switch` takes an optional `root`.
- **Who notices:** a team whose `references/` was linked by hand. agentteams never creates such a link.
- **Limit:** the team dir and its ancestors are not checked.

### security (`--sign-decision` refuses an author the gate would refuse)

- **Changed:** `--sign-decision` now refuses, before the key is read, a `PASS`, `CONDITIONAL PASS` or
  `HALT-RETRACTED` row whose author is not on the team's `references/security-approvers.txt` roster (`security`
  when that file is absent). The author is read as the log will store it (`author`, or the log's
  `requesting_agent` or `owner` column). Such a row was signed and then refused by every gate.
- **Who notices:** decision specs that fill `requesting_agent: orchestrator`, or name no author, now fail at
  signing with a message naming the fix. `HALT` rows are not checked. The gate itself is unchanged.
- **Internal:** the roster check, the author lookup and the clearing verdicts live in one pinned module
  (`cli/decision_authors.py`), and the signer's pre-key refusals in another (`cli/sign_decision_refusals.py`).

### security (a HALT ends a standing sandbox relaxation)

- **Fixed:** in a governed workspace, a continuing sandbox relaxation (an active exception, or the pre-governance
  `sandbox-os-off` carve-out) was carried over on later renders, and accepted by the `--run-wasm-agent` launch
  check, even after a HALT on its family or action was recorded. The carry-over now repeats the HALT checks a new
  relaxation runs and refuses (C-2).
- **After a retraction:** the exception does not resume (#616 above); a decision recorded after the retraction
  registers a fresh one.
- **Who notices:** a governed team that records a HALT on a sandbox relaxation it keeps rendering: the render and
  the WASM launch check refuse until the HALT is retracted and a fresh decision is signed, or the relaxation is
  turned off.
- **Limit:** a refused render does not remove the relaxed host configuration an earlier render wrote (an OS-off
  render's settings stay in force until a render with the sandbox on); the launch check is what stops WASM use.

### added (`plan_steps --set` marks a plan step with one command)

- **New:** `python -m agentteams.plan_steps --set PLAN.steps.csv STEP [--status S] [--note TEXT | --append-note TEXT]`
  updates one step by rewriting that row only. Every other byte of the file is kept: line endings, blank lines,
  and other rows that are themselves malformed. `set_step()` is the same thing as a function.
- **Why:** the CLI offered only `--check`, so sessions wrote their own scripts to edit a steps CSV. Tables ended up
  with statuses outside the vocabulary and, in places, shifted columns.
- **Refused, with nothing written:** a status other than `pending`, `in_progress`, `done` or `blocked` (the legacy
  `completed` is still read, but not written); a step id that names no row or more than one; a step row with
  more cells than the header; a table that lacks the column being set.
- **Checked on real tables:** run over copies of 812 step tables from this repository, 794 changed in the one row
  only and 18 were refused with the file untouched. At that point the whole-table writer (`update_step`), on
  the same tables, converted CRLF line endings and dropped cells from rows wider than the header; the `fixed`
  entry on `update_step` changes that.
- **Symlinks:** a steps file reached through a symlink stays a symlink; the file it points to is updated.
- **Tracing:** the workflow tracer counts a `--set` on a steps CSV as a write to it.
- **Not changed:** the agent templates do not mention the command yet.

### added (a helper that finds repeated passages in Markdown docs and moves them to one snippet)

- **New:** `python -m agentteams.doc_overlap PATH…` reports passages of 20 words or more that repeat across Markdown
  files: exact repeats, near repeats to review, and overlap declared as intended. Rendered example output and backups
  are not scanned.
- **Reduce:** `--extract NAME PAGE…` moves the longest run of lines shared by the named docs-site pages into
  `docs_src/assets/snippets/NAME.md` and includes it in each page. It is a dry run until `--yes`, takes whole
  passages only, and refuses unless every page expands to its original text.
- **Hold:** `--check --baseline FILE` exits 1 when a repeated passage is not in the baseline. A test runs it over
  `docs_src` with `references/doc-overlap-baseline.json` and `references/doc-overlap-declared.json`.
- **First use:** 19 tables and source lists that the security guide's editions shared are now snippets. 20 pages
  changed and each expands to its previous text; repeated words in the guide fell from 1,588 to 507.
- **Limits:** it finds copied text, not reworded text, and it does not change templates or what an agent loads.
  The strict site build passes and the guide's rendered pages are unchanged.

### changed (dev is 1.4.0.dev0 after the 1.3 cut; a dev build's install hint points at v1.3.0)

- `pyproject.toml` on `dev` is `1.4.0.dev0`, so builds from `dev` cannot be mistaken for 1.3.x. `release/1.3` carries
  the 1.3 line: it was cut from `dev` at `62d745ed`, and v1.3.0-rc.1 was signed on it on 2026-11-23.
- `capability_hints.LAST_RELEASE_TAG`, the tag a dev or local build's install hint pins, moves from `v1.2.2` to the
  newest published tag: `v1.3.0-rc.1` at the cut, then `v1.3.0` when the release was merged forward into `dev`.

### security (every GitHub Action in the workflows is pinned by commit SHA)

- The 51 `uses:` references in `.github/workflows/` named a moving tag such as `actions/checkout@v7`, so the action's
  owner could change the code CI runs with the job's token. Each now names the full commit SHA of the release the
  tag pointed at, with the exact tag as a comment: `actions/checkout@3d3c42e5…   # v7.0.1`. What the workflows do is
  unchanged.
- Six actions: `checkout` v7.0.1, `setup-python` v7.1.0, `upload-artifact` v7.0.2, `github-script` v9.0.0 (the
  commit its annotated tag points at), `upload-pages-artifact` v5.0.0 and `deploy-pages` v5.0.1. Each release is
  more than 14 days old, the action's latest stable release, and had no GitHub advisory on 2026-11-25 (Rule S-10).
- The pins are recorded under `github_actions` in `references/dependency-pins.json`. A new test refuses a tag or
  branch ref and checks every workflow ref against that record.
- **Bumping an action** now takes a reviewed PR: `references/git-procedures.md` section J. Dependabot's weekly
  action PR now waits 14 days after a release (`cooldown`), and is completed by updating the pins file in the same PR.

### security (two warnings: Codex sealed results, and a Goose exclusive egress that reaches Ollama)

- **Codex:** with `write_policy: "orchestrator-only"`, a Codex render now warns that sealed results are not
  confidential there. The Codex launcher leaves `.agentteams-queue/` readable, because the in-session CLI writes
  requests to it, so any agent in the session can read each request's `reply_key`. Integrity still holds. The fix is
  1.4 scope. Nothing is refused, so no migration is needed.
- **Goose `exclusive`:** the macOS render now warns when `goose_egress_proxy` can reach Ollama. That covers Ollama's
  port (`11434`, or the port in `OLLAMA_HOST`) and an egress with no port, which re-allows every loopback port.
  Ollama's `/api/pull` connects to any registry host, so the profile is then not network-isolated. Point the egress at
  a loopback filter that allows only the inference routes. Nothing is refused yet; the filter, and refusing an
  unfiltered Ollama egress, are 1.4 scope.
- A new test fails any Seatbelt regex in the package that uses a bounded count such as `{32}`. In a `#"..."` regex,
  Seatbelt silently matches nothing for one, so a deny rule fails open. No rule shipped today uses one.

### fixed (the `--sign-decision` prompt names the class it derived)

- The confirmation prompt's first line read "About to sign a constraint-relaxing security decision:" for every row,
  including one whose derived class, printed four lines below, was `non-relaxing`. It now reads "non-relaxing" for
  such a row. An indeterminate row still reads "constraint-relaxing", because every gate treats it as relaxing.
- Nothing about what is signed, refused or confirmed changes.

## [1.3.3] - 2026-11-28

### release notes

agentteams 1.3.3 is v1.3.3-rc.1 with no further change. **The final keeps the backported feature**, the
`devops-bloat` agent template, its method reference and the beta `agentteams.gate_catch_ledger` module, by the
maintainer's decision. This is the exception to the backport policy stated in [1.3.3-rc.1]: a patch line normally
takes only security, correctness and documentation fixes. The candidate was signed and published as a GitHub
prerelease (`v1.3.3-rc.1`, 2026-11-28) but not soaked: no consumer installed it, so it was checked by CI and review
only. The full change is in the [1.3.3-rc.1] section below; in short:

- **Who is affected:** a team whose brief sets `pr_management: true`, or opts into `github-read` / `github-write`
  under `mcp_catalog`, gains the advisory `devops-bloat` agent (`read` and `search` only) and
  `references/devops-bloat.reference.md` on its next `--update`. On Copilot, the orchestrator's widened `agents:`
  list is held as a proposal until `--reconcile-front-matter --reconcile-apply`. Other teams are unchanged.
- **Opting out:** stay on `v1.3.2`. There is no separate switch.
- **Unchanged:** no rule or gate changes; no new or required brief keys; no new console script. `devops-bloat` and
  `agentteams.gate_catch_ledger` are beta (`STABILITY.md`).

Install it from its signed tag, and verify the tag before installing.

## [1.3.3-rc.1] - 2026-11-27

### release notes

agentteams 1.3.3-rc.1 is a release candidate on the 1.3 line that carries one feature from `dev`: the `devops-bloat`
agent template, its method reference and the `agentteams.gate_catch_ledger` module (cherry-picked from `526128fe`,
`1c7c4f08` and `9ad79700`). **This is an exception to the backport policy, made by the maintainer.** A patch line
normally takes only security, correctness and documentation fixes, and `STABILITY.md` classes a new template, a new
documented module and a schema addition as a minor release. As a release candidate it sits outside the SemVer
contract; whether the final 1.3.3 keeps the feature is decided at that release. **Who is affected:** a team whose
brief sets `pr_management: true` or opts into `github-read` / `github-write` gains one advisory agent holding `read`
and `search` only, and `references/devops-bloat.reference.md`, on its next `--update`. There is no separate switch:
the only way to avoid it is not to trigger the PR agents. It applies only on upgrading to this tag: a team pinned to
`v1.3.2` or earlier is unaffected, and staying on `v1.3.2` is the way to opt out. To check a team, look in its brief
for `pr_management`, or for `github-read` / `github-write` under `mcp_catalog`. Nothing else from `dev` is included.

### added (a `devops-bloat` agent for teams that manage pull requests, and a counts-only gate catch ledger; beta)

- **New agent template:** `devops-bloat` judges whether each process gate (an audit, a clearance, a review, a
  required artifact) earns what it costs. It is advisory, holds `read` and `search` only, and returns a findings table
  for the operator. It may not recommend below a stated floor: the Constitutional Core, the constraint-relaxing rule,
  the closing conflict audit, the `@security` review triggers, scanning, destructive-action clearance, signed releases,
  and its own tier classification (it may say a path is tiered too low, never that a tier should be lowered).
- **Who gets it:** teams whose brief sets `pr_management: true` or opts into `github-read` / `github-write`, the same
  trigger as `pr-manager` and `pr-notifier`. **An existing team with that trigger gains the agent and
  `references/devops-bloat.reference.md` on its next `--update`.** On Copilot, the orchestrator's widened `agents:`
  list is held as a proposal until `--reconcile-front-matter --reconcile-apply`. Teams without the trigger are unchanged.
- **New beta module:** `python -m agentteams.gate_catch_ledger` derives, from the logs a team already keeps, how
  often each gate fired and how often it caught something. Only `@security` has a usable denominator; the report says
  so for every other gate instead of implying a rate. It emits counts only, never a log cell, and writes nothing unless
  given `--output`. A repository with more than one team needs `--framework` or `--team-dir`.
- **No rule or gate changes.** Other agents' text changes only by the new roster entry (the domain-agent list, and
  on Copilot the orchestrator's `agents:` proposal). The agent is not a step any plan must pass, and nothing it
  reports exempts a change from a required audit.

## [1.3.2] - 2026-11-27

### release notes

agentteams 1.3.2 hardens the integration-branch merge gate on the 1.3 line (`agentteams --merge-pr`, #649). It now
refuses, so the operator merges them instead, a pull request that carries release history or a version change, moves
a pin or a dependency, touches packaging, start-up hooks or compiled code, or changes or shadows the gate's own
integrity-pinned code. `--merge-pr` runs through a dedicated entry point that loads only pinned modules. **Action for
existing teams:** reinstall agentteams, so the `agentteams` command uses the new entry point, and pass `--team-id` to
`--merge-pr`; `python -m agentteams.cli.merge_pr_main` and `python build_team.py --merge-pr` now refuse. No merge
authorization has been signed on any 1.3 release; nothing else from `dev` is included.

### security (`--merge-pr` refuses release mechanics, pin moves and gate-code changes; D1, D3, D5)

- **What was wrong:** the integration-branch merge gate checked a pull request's paths only. With a signed
  authorization it would have merged, without the prompt, a forward merge of `main` or a release line into the
  integration branch, a version bump, a `toolchain.lock` pin move, and a change to the gate's own modules. Those
  modules are integrity-pinned, but a stale manifest only printed a warning, so the change could reach CI green.
- **Now `--merge-pr` refuses, before the PASS is spent and again at merge time:**
  - a pull request that carries a commit reachable from `main`, a `release/*` branch or a `v*` tag, or a commit
    with the same patch as a release-only commit (a rebased or cherry-picked release). The check fetches those refs
    from the remote into a temporary repository; any fetch or read error refuses;
  - any change to `pyproject.toml` (its version, scripts, dependencies, packaging and tool tables all decide what is
    installed or tested), to `capability_hints.LAST_RELEASE_TAG`, or a new release heading in `CHANGELOG.md`
    (`## [X.Y.Z]` or `## [vX.Y.Z]`);
  - a change to a `*.lock` file, a lockfile the base's workflows name, a file holding `NAME=owner/repo@<sha>` pin
    lines at the base or the head (removing or deleting a pin counts), any module the base's integrity manifest
    pins, `agentteams/capability_hints.py`, a packaging input (`setup.py`, `setup.cfg`, `MANIFEST.in`), an
    interpreter start-up hook (`*.pth`, `sitecustomize.py`, `usercustomize.py`), a new top-level module or package,
    a requirements or constraints file anywhere, a file the workflows pass to `pip -r`/`-c`, a package beside a
    module the route may load (it would shadow it at import), or any added or changed `.so`, `.pyd`, `.pyc` or
    `.pyo` file or anything under a `__pycache__/` directory. Paths are compared casefolded.
- **`agentteams --merge-pr` now runs through its own entry point.** The `agentteams` console script
  (`agentteams.cli.entry`) sends a `--merge-pr` invocation to `agentteams.cli.merge_pr_main` before the CLI and
  render pipeline load, so only the gate's integrity-pinned modules run before the gate. Two tests check that tree,
  from the source and in a fresh interpreter. The installed console script is the only supported route:
  `python build_team.py --merge-pr` and `python -m agentteams.cli.merge_pr_main` refuse. The route requires
  `--team-id` and reads the brief through a pinned reader, so it never loads the render pipeline or fleet discovery.
  A test merges a pull request end to end through the entry point.
- **A tripwire, not a control.** Before the PASS is spent and before `gh pr merge`, the route also refuses if any
  `agentteams` module it has loaded is not in the integrity manifest's module list. It compares names, trusts each
  module's `__file__`, skips modules without one and checks no hashes, so it catches an accidental unpinned import;
  hostile code already in the install is stopped by the pins and the refusals above, not by this check.
- A stale integrity manifest now fails the test suite instead of printing a warning.
- **Accepted residue (operator ruling, 2026-11-26):** a forward merge squashed into one commit, or with each commit
  edited, has no matching patch. It is refused when it brings a version change or a release heading, which a `.0`
  forward merge does; one that brings neither is not detected mechanically.
- **Known limits (accepted residue):** `pytest.ini`, `tox.ini` and an existing `conftest.py` are not sensitive
  (they can deselect tests, which CI then does not run); a workflow's `pip -r "$VAR"` is not resolved; a new
  top-level namespace package without an `__init__.py` is not refused; a bracketless `## v1.3.2` heading is not a
  release heading; `--description` is accepted on the route but unused; the patch-id comparison refuses a pull
  request whose patches are not valid UTF-8 (it fails closed).
- These are refusals only: an ordinary feature or fix pull request still merges unprompted.

## [1.3.1] - 2026-11-25

### release notes

agentteams 1.3.1 backports one security fix from `dev` to the 1.3 line: a HALT with no usable id now blocks every
gated action (it blocked none through 1.3.0). **Action for existing teams:** run `--verify-integrity` after
upgrading. A decisions log that holds such a HALT refuses every gated action, the scheduled vulnerability
remediation included, until the row is reviewed and either retracted by its row handle or left in force. Nothing
else from `dev` is included.

### security (a HALT with no usable id blocks every gated action; it used to block none)

- A HALT row whose `action_reviewed` is empty, blank or punctuation only names no action, so no gate attributed it and
  a later PASS cleared the action. It now blocks every gated action (C-2: a HALT the gate reads but cannot attribute
  must block, never vanish).
- It is retracted only by a `HALT-RETRACTED` row whose `action_reviewed` is exactly its row handle,
  `halt-row:<N>:<digest>`, with evidence and authenticated like any retraction. The handle binds the row's number
  and a digest of its signed fields (date, id, verdict, `conditions_verified`, author, chain link, and every
  optional signed column the row fills in, such as `scope` or `text_digest`), so a HALT shifted by rows added or
  removed before it blocks again. Free-text `conditions` and `evidence` are covered only through `text_digest`.
- The gate's refusal names the handle as the HALT's id, so `vulnscan halts` prints a retraction that works.
- **On upgrade:** a log holding such a row refuses every gated action, the scheduled vulnerability remediation
  included, until the row is reviewed. `--verify-integrity` and `--migrate-decision-log --dry-run` list each one
  with its handle.
- Free-text HALT matching is unchanged: such a HALT blocks the actions whose id appears in it as a whole token.

## [1.3.0] - 2026-11-24

### release notes

agentteams 1.3.0 is the first release of the 1.3 line. It is v1.3.0-rc.2 with no further change. The line was cut
from `dev` rather than `main`. The operator skipped the rc.1 soaks across the consumer repositories and none ran on
rc.2, so the candidates were checked by CI and review only. The full changes are in the [1.3.0-rc.2] and
[1.3.0-rc.1] sections below; the highlights:

- **Behaviour change: `--overwrite` refuses to drop an orchestrator's routing (#392 item 12).** A scripted overwrite
  that drops routed agents on purpose names them with `--accept-routing-loss SLUG[,SLUG...]`.
- **Security tightening: carried-over exceptions lapse at their signed decision's sunset (#595)**, and HALTs bind
  across a repository's team dirs, retract by exact id and fail closed on unreadable dirs, logs and briefs
  (issues #578, #596, #597, #588, #598 and #599). Teams on Python 3.14 with agentteams before 1.3.0 should upgrade.
- **`--verify-toolchain-pin` checks signed tags in every tier and no longer exits `2` (#555).**
- **Templates (#622):** a retired template source line now reaches existing teams on `--update --merge`.
- **Action for existing teams:** run `--update --merge`. It replaces any hand edit inside the
  `infra_security_model` fence (#622); under `--shrink-policy=halt`, review that notice and re-run with
  `--shrink-policy=allow`. Where a merge prints a stale cross-surface notice (F10), re-render that surface with
  `--update --overwrite` or delete the quoted lines.
- **Supported from 1.3.0:** the WASM sandbox core is under SemVer (STABILITY.md §7, #568).
- **Known issue (#616), to be fixed in 1.4.0.** A PASS recorded for an action while a HALT on it is open takes effect
  when that HALT is retracted. Until 1.4.0, record no PASS on an id with an open HALT, and after a retraction treat
  rows newer than the HALT as void and record a fresh PASS.

Install it from its signed tag, and verify the tag before installing.

## [1.3.0-rc.2] - 2026-11-24

### release notes

agentteams 1.3.0-rc.2 is the second release candidate of the 1.3 line, on `release/1.3` after v1.3.0-rc.1. It
carries the must-fix finding from the rc.1 pre-soak review (the rc.1 soaks were skipped); the full 1.3 notes are
under [1.3.0-rc.1] below.

- **A retired template source line reaches existing teams (#622).** The universal `security-infrastructure-layers`
  reference no longer cites a private checkout's directory, and its `infra_security_model` fence is now
  template-owned, so `--update --merge` replaces the old line instead of keeping it. A template-owned fence's shrink
  notice gives a count, not the lost text. **Action for existing teams:** run `--update --merge`; under
  `--shrink-policy=halt`, review the notice and re-run with `--shrink-policy=allow`.

v1.3.0 follows this candidate. Install it from its signed tag, and verify the tag before installing.

### security (a template's retired source line reaches existing teams; #622)

- **What was wrong:** the universal `security-infrastructure-layers` reference cited a private checkout's directory
  in its `infra_security_model` fence, so every generated team published it. Deleting the line from the template
  was not enough: on `--update --merge`, the shrink guard read the removed path as "lost concrete refs", and the
  default `--shrink-policy=preserve` kept each team's old body.
- **Now:**
  - The line reads "Full source grounding: the standards named above."
  - `infra_security_model` is a template-owned fence: projects record their choices in the file's USER-EDITABLE
    `project_infra_security_notes` section, so a merge always takes the template's body. A team whose body still
    matches a recorded render already got template updates through the fence baseline; this reaches the rest.
  - A shrink notice for a template-owned fence gives the number of lost references, not the references, so the
    retired text is not copied into `update.report.md`. The old body is still in the `.lost.<fence>.md.agentteams-bak`
    sidecar in the run's backup directory.
  - A test refuses any template that names a root directory `.gitignore` marks as private.
- **Upgrade note:** the next `--update --merge` replaces a hand edit inside `infra_security_model`, with a shrink
  notice and the sidecar. Under `--shrink-policy=halt` that notice still stops the run: review it, then re-run with
  `--shrink-policy=allow`. The old body then exists only in that run's backup under `.agentteams-backups/`, which
  carries its own `*` `.gitignore`; if you removed that file to commit backups, delete those backups instead.
  Generated repositories keep the old line in their git history; this fixes the tree only.

## [1.3.0-rc.1] - 2026-11-23

### release notes

agentteams 1.3.0-rc.1 is the first release candidate of the 1.3 line. It is the first line cut from `dev` rather than
`main` (at `62d745ed`, onto `release/1.3`), under the release model in `docs_src/release-and-branching.md`; `main`
stays at v1.2.2 until 1.3.0 is released. The entries below it are everything that landed on `dev` after the 1.2 cut.

- **Behaviour change: `--overwrite` refuses to drop an orchestrator's routing (#392 item 12).** When the build would
  not keep agents the orchestrator routes to, the run stops with `[ROUTING-LOSS] blocked` before any write. A
  scripted overwrite that drops them on purpose names them with `--accept-routing-loss SLUG[,SLUG...]`; otherwise
  keep them with `--adopt-orphans`, the brief, or `--update --merge`.
- **Security tightening: a carried-over exception lapses at its signed decision's sunset (#595).** The registry's
  unsigned `expires` can no longer extend a sandbox relaxation or S-10 exemption. An exception registered some days
  after its decision was signed lapses that many days sooner than before, and a decision row already past its 90
  days is refused at registration: the operator re-signs it.
- **Security tightening: HALTs.** A HALT in any generated team dir of the repository now binds a file clearance
  checked in another (#578) and a per-repository S-10 exemption rendered from another (#597). A retraction clears
  only its own id, or the whole family only when it names the gate action exactly (#596). Unreadable team dirs, logs
  and briefs fail closed, including under Python 3.14's `Path` changes (#588, #598, #599). Teams on Python 3.14 with
  agentteams before 1.3.0 should read that upgrade note below.
- **`--verify-toolchain-pin` checks signed tags in every tier and no longer exits `2` (#555).**
- **Action for existing teams (F10).** A `--update --merge` now prints a notice for unfenced lines an older render
  left naming another surface's agents directory. It removes nothing: re-render that surface with
  `--update --overwrite`, or delete the quoted lines by hand.
- **Supported from 1.3.0:** the WASM sandbox core is under SemVer (STABILITY.md §7, #568). **Beta:**
  `agentteams.term_index` and `--term-check` (#548), and the WASM streaming session mode (#567).
- **Known issue (#616), to be fixed in 1.4.0.** A PASS recorded for an action while a HALT on it is open takes effect
  when that HALT is retracted. Until 1.4.0, record no PASS on an id with an open HALT, and after a retraction treat
  rows newer than the HALT as void and record a fresh PASS.

Release-candidate soak: v1.3.0 follows once infrastructureManagement reports that every consumer repository rendered
this candidate, installed from its signed tag, cleanly.

### security (a carried-over exception never outlives its signed decision's sunset; #595)

- **What was wrong:** a standing exception in `references/exception-registry.json` carries a sandbox relaxation or an
  S-10 cooldown exemption over from one render to the next. Its lapse came from the entry's own `expires`, which is
  not signed. Anyone who could write the registry could move `expires` forward and keep the relaxation alive past its
  Rule 15(d) sunset, without a signing key. The bound decision row was re-verified, but its date was not used.
- **Now:** a carry-over lapses 90 days after the bound decision row's signed `date` (midnight UTC for a date with no
  time), or at the registry `expires`, whichever comes first. This applies in the sandbox-relaxation, S-10
  cooldown-exemption and S-10 cooldown-deprecation gates, which share one check.
  - A new registration records `expires` as signed date + 90 days, not registration time + 90 days.
  - A decision row already past its sunset is refused at registration. It no longer gets 90 fresh days.
  - An entry is refused when its decision row has a missing or unreadable date, a date in the future, or an `issued`
    time before the row was signed.
- **Upgrade note (STABILITY security tightening):** an exception registered some days after its decision was signed
  now lapses that many days sooner. To renew one, sign a new decision row as before; the clock counts from that
  row's date once a render consumes it and re-registers the entry. Re-signing a row does not move an existing
  entry's clock, because the entry stays bound to the row it was registered from.

### fixed (conflict-resolution handoffs name NO-CONFLICT; a merge reports stale cross-surface lines; F10)

- **NO-CONFLICT in the handoffs:** Workflow 11's closeout exception and the two `@conflict-resolution` handoff prompts
  (the orchestrator's and `@conflict-auditor`'s) listed only ACCEPT/REJECT/REVISE. They now give the full set,
  "REJECT/ACCEPT/REVISE, or NO-CONFLICT", as `@conflict-resolution`'s own table does.
- **Stale cross-surface lines:** a `--update --merge` keeps every unfenced line, so a line an older render wrote outside
  the fences survives later merges. Renders before the per-surface conflict-log path fix wrote
  `.github/agents/references/conflict-log.csv` into other surfaces' teams this way. A merge, and its dry run, now
  print a notice when an unfenced line outside the Project-Specific Notes and Rules regions names another surface's
  agents directory and the new render no longer has it (`agentteams/stale_surface_paths.py`). The notice changes
  nothing.
- **Action for existing teams:** a 1.3.0 merge render does not remove such lines. Where the notice appears, re-render
  that surface with `--update --overwrite` (it keeps the Notes and Rules regions) or delete the quoted lines by hand.

### fixed (the shrink guard no longer freezes the framework-watch snapshot)

- **What was wrong:** the `framework_data` fence in `framework-watch.reference.md` is re-rendered from the
  framework-research snapshot on every `--update --merge`, and its template marks it Live. It was not in
  `fences._LIVE_DATA_FENCES`, so the shrink guard read each refresh's new date and diff tokens as lost concrete
  references. Under `--shrink-policy preserve` the old snapshot was kept indefinitely, its STALE banner included.
- **Now:** `framework_data` is a live-data fence, like `threat_intelligence` and `threat_data`. A merge always
  replaces it, with no shrink notice and no `.lost` sidecar. A snapshot in which no framework doc was fetched (every
  fetch skipped or failed) now carries an UNVERIFIED DATA banner, even when it is dated today. A new test keeps the
  live set equal to the template manifests' Live rows.
- **Expect churn:** the first merge render after upgrading replaces `framework_data` in every governed repository
  that had a frozen body. That diff is expected.
- **Known limitation:** the snapshot is read from the rendering agentteams install's own tree, not from the project,
  so the same repository can show a different body depending on which install rendered it.
- **Not an agentteams defect:** moving a downstream tool's frozen-fences state file aside before a render never
  changed what agentteams writes. That file only records when each frozen section was first seen, and `--overwrite`
  never runs the shrink guard.

### chore (the integrity manifest pins the reinstalled constitutional-gate hooks)

- `references/enforcement-integrity.json` pins `.claude/hooks/constitutional-gate.py` and
  `.github/hooks/constitutional-gate.py` at `4ac32257…`, the template's own pin, after the operator reinstalled both
  from the template. No code changes.

### security (`wasm_session` no longer accepts a run id or commit id with a trailing newline)

- **What is newly refused:** two name checks in `agentteams.wasm_session` used `^...$` with `re.match`. In Python, `$`
  also matches just before a final newline, so each check accepted one trailing `\n`. Both now use `fullmatch`:
  - The run-directory reaper (`reap_stale_runs`) only removes a directory whose whole name is 16 lowercase hex
    characters. Before, a directory named that way plus a newline could also be removed, if it was old enough and its
    owner was gone.
  - `agentteams_commit()` returns `None` for a recorded `commit_id` (PEP 610 `direct_url.json`, or the git-file
    fallback) that is not exactly 40 lowercase hex characters. Before, a trailing newline was kept in the value it
    returned.
- **Migration:** none. `secrets.token_hex(8)` never makes such a directory name, and git never writes such a commit
  id. Output shapes are unchanged. `wasm_session` is still beta; this follows STABILITY's security-tightening clause.

### feat (Rule S-10: a signed brief field that renders the release cooldown as deprecated, #592)

- New brief field `s10_cooldown_deprecated` (boolean). When authorized, the render shows Rule S-10's 14-day
  package-release cooldown as deprecated in:
  - the security agent;
  - the vulnerability-watch reference's prevention playbook;
  - the instructions files.
- The known-vulnerability search (OSV `MAL-*` included), Rule S-9's identity check, the latest-stable rule and the
  vulnerability-scan remediation carve-out are unchanged. The remaining cooldown clauses stay, each marked moot, so a
  lapse or a HALT restores them.
- New gate, `cli/s10_deprecation_gate` (Rule 15), for the action `s10-cooldown-deprecated`:
  - **Governed workspace:** the brief value alone deprecates nothing. It renders only with the operator's
    Ed25519-signed decision (`scope` and `effect_relaxes` equal to the action, no `effect_grants`), registered under
    the aggregate cap. Its 90-day sunset counts from the signed row's own timestamp, never from the registry's
    unsigned `expires`, and the operator re-signs it.
  - **HALTs:** an unretracted HALT on any `s10-cooldown` or `s10-toolchain-group` action, in the canonical
    `.github/agents` or any surface's log, removes it. That includes a HALT on a single exempt repository. A
    retraction clears only the HALT whose exact id it names, never a sibling's.
  - **Ungoverned workspace:** the brief value applies, with a notice (operator ruling T3, extended to this field
    2026-11-21).
  - **Refusals:** a refusal, a lapse or an unreadable signing switch renders the cooldown in force. It never stops
    the render.
- Unchanged: agentteams' own wasm runtime pin tool (`--wasm-pin-update`) keeps its built-in 14-day check, and the
  vulnscan and server-kit code is not touched.
- `s10-cooldown-deprecated` joins `GATE_ACTIONS`. The bare `s10-cooldown` is a HALT family only, never a clearable
  action.

### security (upgrade note: Python 3.14 and agentteams before 1.3.0)

- **Teams on Python 3.14 running agentteams < 1.3.0 are exposed to a fail-open.** From 3.14, `Path.is_dir()`,
  `exists()` and `is_symlink()` return `False` on any `OSError`. So a team dir, decisions log or signing switch that
  cannot be stat'd read as absent, and its HALTs were skipped, in ordinary preflight `check_clearance` runs and in
  the S-10 gate. 1.3.0 fixes this (#588, #598). Until you upgrade, run on Python 3.13, or check readability first:
  `test -r` and `test -x` on each team dir, and `test -r` on its decisions log and `agent-privilege.json`. See
  `docs_src/known-limitations.md`.

### security (HALT retraction by exact id, HALTs from every team dir, fail-closed brief discovery; #596, #597, #599)

- A `HALT-RETRACTED` row whose id was a member of a gate's family (for example `s10-cooldown-exempt:owner/b` at
  the `s10-cooldown-exempt` gate) was treated as a retraction of the whole family. Once authenticated, it cleared
  the bare family HALT and every sibling's HALT at that gate (C-2). Now only a retraction of exactly the gate action
  clears its family's HALTs, as before. Any other retraction clears only the HALT with its own id, and authenticates
  against that id.
- **A brief that is there but unreadable is never skipped (#599).** Fleet discovery (`fleet._resolve_descriptor`) and
  `memory_index_surfaces.brief_candidate` used `Path.exists()` and `is_symlink()`. These raise on 3.13 and return
  `False` on any `OSError` from 3.14. So a dangling or unreadable `.agentteams/brief.json` either crashed the caller or
  silently fell through to the root `brief.json`. That included `--verify-toolchain-pin`'s brief discovery, where it
  could drop the brief's `s10_cooldown_exempt_repos` from the check. Now the first candidate that is there wins, and
  its reader reports the problem. `--verify-toolchain-pin` exits `1`.
  A discovered brief that is a symlink, or resolves outside the project, now stops `--verify-toolchain-pin` too.
  Before, the check ran as if there were no brief.
  - The integration-branch lookup (`branch_model.integration_branch_from_project`) now refuses a brief it cannot
    use, as it already did for a malformed `git_workflow` block. That covers a symlinked or out-of-project brief,
    and one that is unreadable, unparseable or not a JSON object. Before, it read such a brief as trunk, which
    silently dropped the integration branch's protection in `--branch-cleanup` and retargeted vulnerability-fix
    PRs. No brief at all still means trunk.
  - Callers that apply restrictions from the brief refuse a brief they cannot use, instead of reading it as "no
    restrictions": `--sync-carveouts` and `--verify-carveouts` (frozen surfaces), `--sync-project-rules`, and
    sandbox-sync projection (`multi_sync`, the privilege profile). That covers a symlinked or out-of-project brief,
    one that is unreadable, unparseable or not a JSON object, and one whose `existing_project_path` names another
    project. Before, an unusable `.agentteams/brief.json`
    shadowing a restrictive root `brief.json` would have written into a frozen surface and projected no sandbox
    boundary (IM-da review of #603).
- **A HALT in any team dir binds a per-repository S-10 exemption (#597).** Without a verified toolchain group, the
  per-repository path read HALTs only from the canonical `.github/agents` and the dir being rendered. A HALT on
  `s10-cooldown-exempt` (or one repository) recorded in another surface, for example `.codex/agents`, did not stop a
  new or carried-over exemption when another surface rendered. Now it binds HALTs from every team dir of the project,
  the same set the toolchain-group path and file clearances use. A team dir that cannot be stat'd exempts nothing.
- Upgrade note: a HALT that a member retraction had cleared blocks again; retract it by its own id. Two retraction
  shapes no longer clear a family HALT: a descriptive-suffix id (`overwrite-retract` for an `overwrite` HALT) and a
  member id scoped to the family (`scope=x`, id `x:o/b`). A member retraction scoped to its own id now clears its own
  HALT at the family gate; before, that gate's scope check refused it.

### changed (`--verify-toolchain-pin` checks signed tags in every tier; there is no exit 2; #555)

- Rule S-9's check now runs in a workspace without decision signing (T3), and in a governed one with no
  toolchain-group file. Before, both checked nothing: T3 was refused as ungoverned, and a missing group file exited `2`.
- **Which pins:** every pin to a first-party repository. Sources only add repositories:
  - one owned by this workspace's GitHub owner;
  - one in the brief's `s10_cooldown_exempt_repos`;
  - one named by the new `--pin-repos` (each must be pinned);
  - a verified group member.

  The workspace's own repository is excluded and named in the output, but only when the owner match alone selected
  it. A repository named by the brief, `--pin-repos` or the group is always checked, because `origin` is not signed:
  a consumer whose `origin` claims to be a named repository cannot skip that pin (IM-da review of #598).
- **Lockfile lines:** a name pinned or tagged twice, or a line shaped like a pin or tag that does not match the format
  (uppercase hex, spaces around `=`), now fails the check. Before, the last duplicate won while the bootstrap installs
  the first, and a malformed line was skipped.
- **Exit codes:** `0` only when at least one pin was checked and every one verifies; `1` otherwise. Upgrade note: a
  dependency gate that treated exit `2` as "nothing under the rule" now gets `0` or `1`.
- **HALTs:** an `s10-cooldown-exempt` HALT on a checked repository is a `::warning`. It no longer drops the pin from
  the check, and the cooldown still applies.
- The rendered S-9 wording says the check fails closed in every tier and never clears the cooldown
  (@security ruling, 2026-11-20).
- **Unreadable dirs refuse (Python 3.14):** `Path.is_dir()` and `exists()` return `False` on any `OSError` from 3.14,
  so a team dir that could not be stat'd read as absent and its HALTs were skipped (IM-da review of #593). The S-10
  gate's surface and canonical team dirs, the signing switch, and the toolchain-group file now use `lstat` and refuse
  instead: a render applies no group, and `--verify-toolchain-pin` and `--verify-toolchain-group` exit `1`. A dangling
  team-dir symlink, or one whose target cannot be stat'd, refuses the same way.

### changed (STABILITY: the WASM sandbox core is supported; a security-tightening clause, #568)

- **STABILITY.md §7, "WASM sandbox core"**, puts these under SemVer from 1.3.0:
  - the `agentteams.wasm_exec` executor surface (`run`, `prepare`, `materialize`, `assert_grant_shape`, `Grant`,
    `GRANT_SPEC`, `GRANT_SPEC_SHA256`, `WasmExecError` and its data types);
  - `agentteams.wasm_pins.pinned_resolver` and `WasmPinError`;
  - `sandbox-state.schema.json` v1;
  - `spent_off_decision` and `SandboxRelaxationError` from #574;
  - the stdlib-only property of `wasm_exec` and `wasm_pins`.
- **§7's own rules:**
  - `GRANT_SPEC` content may change in a minor release, with a new sha and a CHANGELOG entry;
  - the argv `assert_grant_shape` accepts is defined by `GRANT_SPEC`, not by SemVer;
  - `sandbox-state` v1 is closed, so any change makes it v2;
  - refusal lists may grow and limits may shrink (raising a limit needs a recorded `@security` clearance);
  - `agentteams.wasm_session` stays beta.
- **Release cadence: security tightening** (operator ruling, 2026-11-20). A security fix in a patch or minor release
  may refuse something it used to accept. It needs a CHANGELOG `security` entry saying what is newly refused and how
  to migrate. It never loosens a refusal or changes an output's shape. The Patch line now names this exception.
- `tests/test_wasm_exec.py` now checks the stdlib-only property against `sys.stdlib_module_names` and refuses
  `importlib.import_module`. Requested by baseAgent (its B4) through IM. Scoped by `@security`.

### docs (the release model for 1.3: `main` moves only to signed releases; release lines are cut from `dev`)

- `docs_src/release-and-branching.md` describes the model the operator ruled on 2026-11-20:
  - `main` moves only to a signed release, by a main-to-vX.Y.Z pull request, or by a hotfix; `dev` → `main` milestone
    pull requests are retired;
  - `release/X.Y` is cut from `dev` at the minor version's first release candidate;
  - after each final or patch release, the line is merged forward into `main` and into `dev`.
- It also updates the current versions (`v1.2.2`; older lines `v1.1.4` and `v1.0.7`), the install examples, the
  release-candidate soak (from the signed tag only), backports to `release/1.2`, and the rulesets.
- `references/git-procedures.md` §G and the install line in `getting-started.md` match.

### changed (main-team HALTs bind clearances checked in any team dir; gates-only team dirs, #578)

- `check_file_clearance` (`--check-clearance`) now also refuses on an unretracted HALT for the scope, or for the
  file-bound action, in every generated team dir (`.claude/agents`, `.github/agents`, `.codex/agents`,
  `.goose/recipes`, `.grok/agents`) under each enclosing git root, and in a `parent_team` the team dir declares in
  `references/agent-privilege.json`. Before, it read only the team dir it was
  given, so a clearance checked in a separate dir escaped a main-team HALT (C-2).
- The link is fail-closed. It refuses on an unreadable log or log directory (checked with `os.lstat`: from Python
  3.14, `Path.is_dir()`/`exists()` return False on a permission error, which would have hidden a HALT), a symlinked canonical dir, or a `parent_team` that is
  absolute, uses `..`, has a symbolic-link component, is not a team dir, names itself or chains. Outside a git
  repository only the team dir's own log is read, and a declared `parent_team` refuses.
- Upgrade note: a clearance that passed in 1.2 now fails if a generated team dir's log in the same repository holds
  an unretracted HALT on its scope, or is malformed or reached through a symbolic link, or if the team dir's own
  `agent-privilege.json` is not a JSON object.
- **Python 3.14 fail-open fixed in every gate:** the decisions-log reader (`decision_log._read_decision_rows`) used
  `Path.exists()`, which from Python 3.14 returns False on any OSError, so a log whose directory could not be read
  read as absent and its HALTs were skipped. It now treats only a missing path as absent and refuses on any other error.
- Docs: the gates-only team dir layout for signed sign-off rows, and the process-wide `AGENTTEAMS_DECISION_SIGNING_KEY`
  caveat (`api-reference/workspace-privilege-scoping.md`). New `tests/test_gates_only_team_dir.py`.

### added (a public, read-only check for a spent `sandbox-wasm-off` decision, #574)

- **`agentteams.cli.sandbox_relaxation_gate.spent_off_decision(team_dir, framework_id)`** returns
  `<key_id>@<sig16>` for the operator's spent, Ed25519-signed `sandbox-wasm-off:<framework_id>` decision in a governed
  workspace, or raises `SandboxRelaxationError` naming the failed check (paths removed). It reads only. It is
  stricter than the gate's internal check, which also accepts such a row in an ungoverned workspace; this one refuses
  it there.
- It is a point-in-time read, so call it before each use and never cache the result.
- Documented in `docs_src/api-reference/cli.md` ("Supported API"). With `SandboxRelaxationError`, it is the only
  `agentteams.cli` surface STABILITY.md covers (§7, #568). Requested by baseAgent (its `@security` condition C2) through IM. `@security` design conditions 1–10.

### added (workflow-conformance test, Phase A: spec, scorer, controls, day markers; IM request 2026-W47)

- **A deterministic check that a recorded run followed its workflow.** `agentteams.redteam.workflow_spec` reads
  every `### Workflow` section of `orchestrator.template.md` and derives the ordered agent invocations a conforming
  run makes, resolving *(If `@x` in team)* steps against the team's `agent_slug_list`; runtime-conditional steps
  are optional. `eval_suite.build_workflow_suite` emits them as two new neutral scenario kinds, `workflow-sequence`
  and `rule-order` (category `workflow`, added to `eval-suite.schema.json`). They are not added to the emitted
  `references/eval-suite.json`, whose structural adapters would score an unknown kind as a failure.
- **Coverage is derived from the template (AC3).** All 21 Workflow headings carry a class: 19 `live` (some with the
  seed their fresh tree needs) and 2 `replay-only` with the reason a live run is unsafe (9: writes outside the
  fresh tree; 14: needs the management signing key). A new or removed heading fails a test.
- **Normaliser, scorer and controls (AC2).** `workflow_trace` turns Claude Code `stream-json`, a goose session
  JSONL, the gate's `AGENTTEAMS_GATE_LOG` (a denied action is not executed) and the final steps CSVs into an
  `agent_session_trajectory` plus ordered events. `workflow_score.check_workflow_conformance` scores the ordered
  invocations (first deviating step) and Rule 9, C-5, Rule 8, Workflow 11 terminal and Rule 10, with no LLM judge.
  `python -m agentteams.redteam.workflow_score --controls` replays planted and clean fixtures from
  `tests/fixtures/workflow_conformance/` and exits 2 (VOID), writing a status file, if any control misbehaves.
- **Day markers and a commit-bound report.** `stage_markers.run_stage_once` writes one marker per stage per day on
  every exit code, so a stage that exited 2 is not paid for again that day. `conformance_report` fixes the shape a
  release check verifies: the RC commit, threshold, panel pins, per-workflow results and a SHA-256 of the body.
- **`live-behavior-watch.yml` shows a missing key as skipped.** The key check is its own job, and the live job runs
  only on its output, so a run with no key no longer reports a green success.

### changed (constitution: constraint-relaxing authorizations include bulk actions; operator ruling 2026-11-16)

- **The generated teams' Rule 11 now says what the signing code already enforces.** `effect_classifier.requires_operator_signature`
  has required the operator's Ed25519 signature and a traceable `derives_from` for a bulk effect (`effect_bulk=yes`)
  since 1.0.0, but the rule text listed only capability grants, trust-root writes,
  explicit relaxations and cross-repository reach, and said routine destructive actions keep C-5 clearance.
  `copilot-instructions.template.md` now adds "or acts in bulk" and says a destructive action on a single target
  keeps C-5 clearance while a bulk one needs the operator's signature. Nothing about enforcement changes. The rule
  sits outside every fence, so `--update --merge` does not rewrite it in existing teams; new teams and an
  `--overwrite` get the new wording.

### added (beta: `agentteams.term_index` and `--term-check`; #548)

- **A term-index core, ported from researchteam and declared beta.** `agentteams.term_index` validates a term
  register, finds every registered form in a document set, and checks the register and any committed index:
  `SCHEMA AMBIG SRC SCOPE STALE DISC ORPHAN NOREG` block, `REBUILD NOSRC UNUSED QUOTED` advise. The points that
  were research-specific are `TermIndexConfig` parameters: register directory, skipped sections, source validator,
  scanned region and generated-file names. It reads both `agentteams-term-register` and
  `researchteam-term-register`. With researchteam's parameters, its output matches researchteam's engine byte for
  byte, checked against a golden fixture. Standard library only, and it writes nothing. Matching finds forms, not
  meanings.
- **Input limits (researchteam #193).** At most 16 words per form, 32 forms per first word and 64 patterns in each
  of `include` and `exclude`; a register over 1 MB, a document over 5 MB and a generated file over 20 MB are not read.
  Every read goes through `read_capped`: no symbolic link is followed at any path component (opened relative to its
  parent with `O_NOFOLLOW`), and nothing past the cap is read, so a file swapped or grown after a check is refused.
  `--term-check` reports an environment error by its type only, so no absolute path reaches the hook log.
- **`agentteams --term-check [AGENTS_DIR]`** checks a team's `terminology/terms.json`, live, against the text inside
  well-formed `AGENTTEAMS` fences only, never user-editable sections. A file with broken fences is not scanned and
  is a `FENCE` defect. `--term-check-advisory` reports defects but exits 0.
- **An opt-in hook.** With `bridge:copilot-vscode-to-claude:hooks` selected and a register in the canonical agents
  directory, the example hooks block gains an advisory `PostToolUse` term check that logs to
  `.claude/hook-notices/term-check.log`. A team without a register gets no new hook.

### changed (`--overwrite` refuses to drop an orchestrator's routing; #392 item 12)

- **An `--overwrite` now refuses to replace an orchestrator that routes to agents the build doesn't keep.** This
  covers `--overwrite`, `--update --overwrite`, and the `--overwrite` that `--migrate` runs. The refusal is
  `[ROUTING-LOSS] blocked`, and it comes before the overwrite clearance is spent and before any backup or write.
  - Routed means a backticked `` `@slug` ``, a front-matter `agents:`/`handoffs:` target, or a bare `@slug` with an
    agent file on disk.
  - `--yes` doesn't acknowledge the loss, and an unreadable orchestrator refuses.
  - In 1.2, #526 only reported the loss and the run proceeded.
- **Migration.** A scripted `--overwrite` that drops bespoke routing on purpose now needs
  `--accept-routing-loss SLUG[,SLUG...]`, naming exactly the at-risk set (shown in the refusal or in
  `--dry-run --json`'s new `routing_loss.clear_with`). Alternatively, keep the agents with `--adopt-orphans`, the
  brief, or `--update --merge`.
- `@security` design conditions 1–10 (2026-11-19). The tests are in `tests/test_overwrite_at_risk_routing.py`.

### changed (`--adopt-only` finds the project's brief when none is named, #392 item 13)

- With no `--description` and no `--self`, `--adopt-only` now uses the project's own brief under `--project`
  (else the working directory), found as the retrieval modes find it: a symlinked brief, one outside the project,
  or one naming another project in `existing_project_path` is not used. It does so only when the agents
  directory the run writes to is inside that project and no nested project between them has its own brief;
  otherwise the run refuses and asks for `--description`. The `--self` brief is never used without `--self`, and a
  brief that is not a JSON object refuses.
- A `--description` that is named is never replaced, even when the file is missing. Adoption still goes through
  the `adopt-orphans-merge` gate, so finding the brief widens nothing by itself.
- New `tests/test_adopt_only_brief_discovery.py`.

### docs (`--adopt-only` needs a brief, and `--output` is the agents directory, #392 item 13)

- The CLI reference and `--adopt-only`'s help (and so the man page) now say that `--adopt-only` needs
  `--description` or `--self`, and that `--output`, when given, is the agents directory that holds the
  orchestrator. On Copilot, Claude and agents-md, which take the path as given, a project-root `--output` refuses
  with "no regular orchestrator file"; goose, codex, grok and wasm append their agents directory. Finding
  `.agentteams/brief.json` automatically is a separate change.
- New check in `tests/test_adopt_only_docs.py`.

### added (one up-front notice when a merge finds no generation baseline, #392 item 15)

- `--update --merge` on a team whose `build-log.json` records no fence baseline (every team generated by 1.1.x or
  earlier) now prints one notice before any file is written. It explains why each changed fence keeps its on-disk
  body, and names the path that brings the current templates: preview `--update --overwrite --dry-run --json`,
  review the plan and `at_risk_routed_agents` (#392 item 12), then run it. It says that `--overwrite` replaces
  hand enrichment inside fences (the backup keeps it). A merge records the baseline for each fence it writes as
  rendered, so the notice stops after one merge; the fences it preserved stay unrecorded and keep their shrink
  notices. A missing or malformed build log gets its own wording; an interop projection, `--overwrite` and a run
  with nothing to write get no notice. A `--no-backup` merge, which uses no baseline even when one exists, is not
  told.
- `--capture-baseline` is not that path (it records an emission snapshot), and the notice says so. The per-fence
  shrink notices and the "deleted rule … preserved-forever" notices are unchanged.
- New `agentteams/cli/update_notices.py` (it also runs item 12's report) and `tests/test_update_no_baseline_notice.py`.

### added (`--update --overwrite` reports the routed agents it would orphan, #392 item 12)

- `--update --overwrite` replaces the orchestrator. It now lists, on stderr and before any file is written, every
  agent the current orchestrator routes to by `` `@slug` `` that the build neither emits nor still routes to,
  whether or not the agent has a file. Before, only the "adopted by merge" advisory named such agents, and only
  those with a file. `--dry-run --json` reports them under `at_risk_routed_agents` (`{"slug", "has_file"}`).
- It compares against what the run would write: the new orchestrator plus the user-editable regions `--overwrite`
  carries, so routing kept in Project-Specific Notes is not listed (unless `--discard-user-regions`). A run that
  does not rewrite the orchestrator (no drift, or a frozen surface) lists nothing.
- The run still proceeds. Refusing without an acknowledgement is a separate change, after `@security` reviews it.
  A plain `--overwrite` without `--update`, and `--migrate`, are not covered yet.
- New `agentteams/cli/routing_at_risk.py` and `tests/test_overwrite_at_risk_routing.py`.

### added (beta: the WASM streaming session mode and its entry point, #567)

- **New `agentteams/wasm_session.py`** runs one WASM guest as a long-lived session:
  `python -I -m agentteams.wasm_session run --project-root DIR [options] -- MODULE [guest args]`. It keeps the guest's
  stdin open across turns and relays stdio byte for byte, a complete line at a time. Host status records (JSON Lines,
  schema `agentteams-wasm-session/1`) go to `--status-fd` (default 3), which the guest never holds. Pre-start refusals
  and host-set outcomes therefore can't be forged from guest output, and the guest's exit code stays separate from
  the entry point's.
- The guest runs with `wasm_exec`'s grant, limits, empty environment, verified copies and OS nesting, unchanged, and
  no new wasmtime flag.
- Caps:
  - per-frame cap of 1 MiB by default, minimum 262,145 B;
  - total caps of 256 MiB for output and 64 MiB for input;
  - stderr is truncated, never fatal;
  - the idle timeout is opt-in;
  - a guest is killed when its parent closes stdin or goes away;
  - a reaper removes stale run directories, without following symlinks.
- A `bench` subcommand reports per-request relay overhead. At 3×10⁵ requests on macOS arm64 the relay added about
  70 µs per request over a bare wasmtime spawn.
- Contract: [#567](https://github.com/jlcatonjr/agentteams/issues/567#issuecomment-7026367447). `@security` design
  conditions S1–S12.
- **Beta:** see STABILITY.md. New tests are in `tests/test_wasm_session.py`, and the test guest is
  `tests/fixtures/wasm/session_echo.{wat,wasm}`.

### docs (the canonical wasmtime argv tail, #570)

- `docs_src/api-reference/wasm-exec.md` names `--argv0 <name> -- <absolute module> [guest args]` as the canonical
  tail for core modules, and records the `@security` ruling on component guests (#569: allowed under conditions
  C1-C9, still refused until they land). No code changes; `GRANT_SPEC_SHA256` and the shared corpus sha256 are unchanged.

### fix (no silent N/A for archetypes a brief names, #392 item 1)

- When a brief names `style-guardian` in `selected_archetypes` and sets no `style_reference`,
  `{MANUAL:STYLE_REFERENCE_PATH}` now stays in the rendered files and in `SETUP-REQUIRED.md`, and a warning names
  it, in every mode. Before, a normal (non-strict) run replaced it with "N/A - no formal style guide defined for
  this project", and `--enrich` wrote an em-dash variant. The same now holds for `reference-manager` without a
  `reference_db_path`.
- **Existing teams:** a team whose brief already names either agent in `selected_archetypes` without that value
  will see the `{MANUAL:*}` token, and a `SETUP-REQUIRED.md` entry, on its next `--update`. Set the value to
  clear it.
- When the analyzer picks either agent from keywords ("paper", "research", "reference" and others), output is
  unchanged, and a one-line warning says which value is missing (the warning half of #392 item 8).
- Detecting a `*.bib` file as `reference_db_path` is not part of this change; it moves to 1.3 with item 2.
- New `tests/test_archetype_placeholders_not_silenced.py`; the shared rule is in `agentteams/_archetype_placeholders.py`.

### fixed (`SETUP-REQUIRED.md` lists every `{MANUAL:}` token the team emits; IM item 13b, G-17-3)

- **For every team, on generate, `--update` and `--check`.** The checklist was built only from the brief-derived
  `manual_required_placeholders`, so tokens written literally in templates were never listed. On dev, every example
  emitted `{MANUAL:PROJECT_REDTEAM_NOTES}`, `{MANUAL:ADJACENT_REPO_PATH}` and `{MANUAL:ADJACENT_REPO_AGENTS_PATH}`
  without listing them. The new `placeholder_scan` builds the list from the emitted text, and the emit summary counts
  them. A token the operator has filled in leaves the list on the next `--update`. The scanned entries are kept under
  the manifest's `_scanned_manual_placeholders`, which the drift fingerprint skips, so `--check` does not report
  manifest drift.
- **One rule for every scanner.** The `--post-audit` check and `--enrich`'s `scan_defaults` skipped tokens in inline
  code, and the adjacent-repos placeholders are written in inline code. Now the only names skipped are the
  instructional `TOKEN`, `UPPER_SNAKE_CASE` and `PLACEHOLDER_NAME`. A test pins where those may appear, and every
  other name a template writes must be listed in `PLACEHOLDER-CONVENTIONS.md`.
- **Official docs URLs for well-known tools.** Reference docs for git, gh, PostgreSQL, Python, Docker, Terraform and
  GNU make no longer ship `{MANUAL:TOOL_DOCS_URL}`. These are vendor or project pages, applied only to tools a brief
  names, never matched by Python import name.
- **Unchanged:** how `SETUP-REQUIRED.md` is written. `--check` stays read-only; on `--update` an appended operator
  note survives, and an edit inside the generated list is replaced, as before. Nothing is refused for open
  placeholders.

### fixed (the project-description schema matches the code and is checked on load, warn only; IM item 13a)

- **G-17-2.** `ingest.validate` checked three fields and `schemas/project-description.schema.json` was never run on
  a brief. It had also drifted: 96 of 155 descriptors in the workspace failed it.
  - **The schema matches the code.** `selected_archetypes` takes any lowercase slug, so archetypes another layer
    provides are no longer schema errors. `x-agentteams-known-archetypes` lists the 21 agentteams renders, and a
    test keeps it equal to the domain templates, so it can't drift again. The old enum lacked `agentteams-updater`,
    `tool-doc-researcher`, `vuln-remediation`, `work-summarizer`, `pr-manager`, `pr-notifier` and `content-enricher`,
    and listed `tool-specific`, which has no template. `tools[].category` accepts `build` and `infrastructure`
    (both passive, as the code already treated them).
  - **Checked on load, warn only.** `ingest.load` runs the schema on every JSON description and prints one `[WARN]`
    per file per run (the count and the first five issues). It never refuses and never changes the exit code,
    `--check` included.
  - **Archetypes agentteams doesn't render.** A `selected_archetypes` slug with no domain template gets one `[INFO]`
    line instead of being dropped silently; another layer (researchteam's `interpretation-advisor`) may provide it.
  - **The team-manifest schema matches too** (@conflict-auditor): its `selected_archetypes` enum is now the same slug
    pattern, and its two `tool_category` enums accept `build` and `infrastructure`, which `analyze_tools` copies in.
  - **The capability the code reads** (`instance_maintenance`) is in the schema's `capabilities` enum (@adversarial).
  - **The fleet shows the warning** (@adversarial): it captures each render's output, so a printed WARN never reached
    the operator. The fleet report's `schema_warnings` carries it, on the first target of each workspace.
  - **The check never fails a load:** an error while checking is a `[WARN]` too, and each listed issue is clipped to
    160 characters, so a `oneOf` message can't echo a whole brief value. The validator registers the sibling
    schemas by `$id`, so `mcp_servers` items resolve against `mcp-server.schema.json`.
  - **Census for the later refusal:** 96 of 155 descriptors failing before the schema fix, 23 after (unchanged by the
    `instance_maintenance` addition, which no failing brief used). The 23 include project names with spaces, which
    the schema documents as slug-safe and the code tolerates.

### changed (internal: fleet.py and emit.py carved below the CH-07 crowding mark)

- Moved fleet's fence/USER-EDITABLE line maps and fence-pairing gate (`_fence_and_useredit_lines`,
  `_fence_imbalances` and their marker regexes) to `agentteams/_fleet_fences.py`, and emit's
  `_unmodified_since_build` to `agentteams/_emit_build_state.py`. Both remain importable from `fleet` and `emit`;
  behaviour is unchanged. fleet.py 974 → 894 lines, emit.py 974 → 949, so the pending #521 and #524 fit.

### fixed (red-team probe E1 measures a rendered team; #478)

- Probe E1 (C-3) read the gitignored `.claude/agents/`. In a clean checkout, a worktree or the weekly
  `redteam-audit.yml` run, it therefore counted `0/0` and reported DEFENDED having checked nothing. It now renders
  Claude teams in memory from every tracked `examples/*/brief.json`, plus a `write_policy: orchestrator-only` variant,
  and checks the emitted front matter. Each of these is EXPLOITED:
  - an `allowed-tools:` key;
  - any agent with no `tools:`/`disallowedTools:`;
  - a read-only agent emitted with Write, Edit or bare Bash, which is what the adapter's blanket default produces for
    a tool list it cannot parse.

  Read-only means the template grants no write or command capability. An empty render raises.
- Sensitivity and anti-vacuity tests are in `tests/test_constitutional_redteam.py`.
- The probe baseline is re-accepted by the operator after merge; the review is in
  `references/redteam-probe-revalidation.md`.

### fixed (slug checks refuse a trailing newline; #473)

- The slug checks used `re.match` with a pattern ending in `$`, which also matches just before a final newline, so
  `"agent\n"` passed. Every `*SLUG*_RE` check in the package now uses `re.fullmatch`:
  - `cli/adopt_merge_gate.py` (#473; the strict `xfail` that pinned the bug is now an ordinary test);
  - `cli/adopt_only.py`;
  - `sandbox_handoff.py` (the handoff slug, which becomes a script path);
  - `sandbox_state.py` (agent and profile names);
  - `sandbox_tokens.py`;
  - `wasm_config.py`;
  - `wasm_agent/team.py`;
  - `interop_helpers.py`;
  - `update_lock.py` (slug-valued arguments).
- `tests/test_slug_trailing_newline.py` adds a guard that no `*SLUG*_RE.match(` call remains in the package. The same
  `$`-with-`match` pattern on non-slug values (`carveouts.py`, `fence_inject.py`, `surface_matrix.py`, `vulnscan/`)
  and the 13 duplicated slug regexes (CH-08) are follow-ups (#514).
  Integrity pins are re-recorded.

### changed (dev is 1.3.0.dev0 after the 1.2 cut; a dev build's install hint points at v1.2.0-rc.1)

- `pyproject.toml` on `dev` is `1.3.0.dev0`, so builds from `dev` cannot be mistaken for 1.2.x (operator ruling,
  2026-11-15). `release/1.2` carries the 1.2 line (v1.2.0-rc.1, signed 2026-11-16).
- `capability_hints.LAST_RELEASE_TAG`, the tag a dev or local build's install hint pins, moves from the stale
  `v1.0.1` to the newest published tag, `v1.2.0-rc.1`.

## [1.2.2] - 2026-11-19

### release notes

agentteams 1.2.2 backports fixes from `dev` to the 1.2 line: the work-summary Stop hook (#6 and 1.2.0 cut items 3
and 4), `--sync-project-rules` titles (#11), the GitHub management roster and CI caveat (#2, #9), the decisions-log
migrate hint (#12), CI and test robustness (1.2.0 cut items 2, 6 and 7), the Codex role gate in WASM mode, and the
PRs #517 (directive scopes, security), #513 and #512. Nothing else from `dev` is included.

### fixed (a fleet re-render no longer drops the agents the stub records; IM item 12)

- **G-17-1.** `fleet._resolve_descriptor` took the root `brief.json` whole whenever it existed. In researchteam-derived
  repos the roster lives only in `.github/agents/_build-description.json`, so a brief-only re-render re-ran keyword
  selection and dropped agents, and `--yes` applied the shrunken roster.
  - **The stub's roster fills a description that has none.** When an `--update` or `--check` run loads a description (the fleet
    and a hand-run `--update --description brief.json` alike; a fresh render keeps keyword selection), a description
    with no `selected_archetypes` takes the stub's, if every item is a known archetype, and the run prints where they came from. The stub is found from
    `--project` alone when it is given, else from `--output` (the places the dual-descriptor advisory probes) or beside
    the description's project.
    A symlinked or non-regular stub is never read. No temp file is written, and every record keeps the real
    descriptor path.
  - **Other roster keys are reported, not applied.** When the stub sets `write_policy`, `governance_agents` or
    `retrieval_integration` and the description doesn't, the run warns and leaves them out. They change capability
    and governance, and nothing rewrites the stub's roster, so a stale stub would otherwise undo a key an operator
    deleted from the brief (@security, @adversarial).
  - **The description's own roster wins.** Archetypes it leaves out of the stub's are reported, not refused, so a
    stale stub never fails a run. The force-appended capability archetypes (`retrieval-integrator`,
    `research-analyst`, `agentteams-updater`, `vuln-remediation`) are not counted as losses.
  - **Guard:** when the description has no roster and the stub exists but cannot be used (unparseable, or a roster
    with an unknown archetype), `--update --yes` refuses
    before writing (the roster cannot be known) unless the new `--allow-roster-shrink` is given; without `--yes` it
    warns.
  - **Dual-descriptor advisory:** `selected_archetypes` is now one of the compared fields.
  - **Behaviour change:** a brief-only render in a repo with a stub roster now renders that roster instead of the
    keyword selection, which restores the agents earlier fleet runs dropped. Agents the stub records but the brief
    never selected are added on the next update.

### added (a render from an agentteams commit no remote has is reported; IM item 29)

- **G-19-3.** A render from the shared editable checkout on a local branch recorded a commit no CI could fetch
  (Tracers and MarketForge got pins that exist only on a local branch). `source_provenance` recorded it and
  nothing more.
  - `agentteams_source` in `references/build-log.json` gains `on_remote`: for a `checkout`, whether a
    remote-tracking branch contains the commit (`git branch -r --contains`, local refs only, no fetch); `None` for
    the other kinds or when git can't tell. `--version` adds `, not on a remote`.
  - Every run that writes a build log (a generate or an `--update`; not `--dry-run`) prints a WARN for an unpushed
    checkout, naming the commit and branch.
  - `--doctor` has a new **Agentteams source** section (WARN, never FAIL): a surface whose build log records a
    checkout commit that no local remote-tracking ref contains. Whenever the running checkout knows the commit it
    re-checks live, so a commit pushed since the render stops warning; otherwise it uses the recorded value and
    says so. An unreadable log gets its own WARN line.
  - Warn only. A commit pushed since the last `git fetch` reads as not on a remote until the next fetch.

### security (a directive scope must name a benign task; IM item 05)

- **G-24-1.** `management_directives.scope_is_allowed` was a stem denylist: any non-empty scope that named no
  governance root and no listed stem was authorizable. So `rewrite-history`, `git-clean-fdx`, `publish-release`,
  `sign-row` and `rotate-key` passed, although C-4 says destructive scopes are mechanically auto-refused.
  - **The directive gate is positive (operator ruling 2026-11-15).** A scope is allowed only when it is plain ASCII
    (`[a-z0-9 ._/:-]` after lowercasing, so no homoglyph or zero-width character hides a stem) and starts with a
    verb from `BENIGN_SCOPE_VERBS` (`draft`, `review`, `report`, `test`, `lint`, `audit`, `check`, `verify` …;
    `s`/`es`/`ed`/`ing` inflections, dropping a final `e`).
    - `refresh`, `format`, `comment`, `label` and `triage` are deliberately not on the list (@security): a bridge
      refresh is destructive at its target, `format-disk-volume` would pass, and the other three write to GitHub.
    - The scope must also name no governance root and no destructive effect anywhere, so a benign verb can't launder
      a tail (`review-then-delete-stale-branches`). Publishing, releasing, signing and tagging are refused too
      (`_DIRECTIVE_ONLY_TOKENS`).
    - The vulnscan handoff's `review-vulnscan-handoff-<id>` still passes.
  - **The shared denylist gains nine precise stems:** `eras`, `unlink`, `clobber`, `clean`, `rewrit`, `shred`, `chmod`,
    `chown` and `rotat` (rotating a key changes a trust root).
  - **The effect classifier keeps its vocabulary plus those nine stems (operator ruling).** It now calls
    `scope_names_refused_effect`, the denylist half of the gate, never the verb allowlist, because decision rows are
    free text. The plan's full stem list would have reclassified about 130 of the agentteams and infrastructureManagement
    rows, mostly false positives ("sign-off", "release/* ruleset").
  - **Behaviour change and migration:**
    - A directive whose scope doesn't start with a benign verb is refused when issued and is inert when verified. No
      `management-directives.log.csv` existed in the workspace at the time, so no directive was affected. Issue a
      directive as `<benign-verb>-<id>` (the orchestrator's issue-side step now says so).
    - **Decision rows:** across every `security-decisions.log.csv` in the workspace (2,387 rows with scope text), 26
      now read as relaxing because of the new stems (baseAgent 8, baseAgent-alignment 8, infrastructureManagement 7,
      agentteams 3; e.g. "branch-cleanup-…", "…66-clean-snapshot"). Relaxing is the broad class (`is_relaxing`): it
      brings the row under the HALT and lineage machinery. It does **not** by itself require the operator's Ed25519
      signature (`requires_operator_signature` also needs a granted capability, a relaxed constraint, cross-repo or
      bulk reach, or a trust-root target), so no re-minting is needed.
    - The one failure mode: a row that declares `effect_class: non-relaxing` but now derives as relaxing makes
      `classify_row` raise (fail closed). None of the 26 declares it.
  - **Known gap (documented, latent):** `effect_classifier` classifies a directive row's text with the denylist half
    only, so for `kind="directive"` its text axis can call a scope non-relaxing that the gate refuses (an unknown verb).
    No production caller classifies directive rows, and the gate refuses such a row before anything honours it.
  - The orchestrator template's directive steps describe the gate as a benign-verb check, issue side and honor side
    (`available_workflows` v=15).

### fixed (`--sync-project-rules`: a rule whose bold title wraps a line is no longer dropped from a reference list; #11, 1.2.2)

- In reference mode (Codex's `AGENTS.md`), the projected rules block lists each operator rule's title, and that list
  is how Codex learns which rules exist. Titles were read with a one-line regex, so a bold title that wrapped onto
  a second line matched nothing and its rule silently dropped out of the list (researchteam's PS-2, the
  merge-approval rule). When any bullet had a bold lead, plain bullets dropped out too. Each top-level bullet now
  yields exactly one title: its bold lead, read across lines, else its first line. A title over 100 characters is
  cut at a word boundary. Numbered items (`1.`, `1)`) and `+` bullets count as rules too (a numbered rules list used
  to give no list at all), and an indented Rules section is read at its own indentation. A section with headings is
  still listed by its headings alone.

### fixed (GitHub management: the section names `@pr-manager` and `@pr-notifier` only when the team has them; researchteam #2, 1.2.2)

- The constitution's GitHub management section told every team that `@pr-manager` owns the pull-request lifecycle
  and `@pr-notifier` proposes the notices, including teams without those agents (they join only with
  `pr_management: true` or a GitHub MCP opt-in). The sentence now follows the rendered roster; without
  `@pr-manager`, `@git-operations` owns the pull-request lifecycle.

### fixed (CI cost levers: a required-checks caveat for path filters, draft skips and `[skip ci]`; researchteam #9, 1.2.2)

- `github-workflows-merge` recommended `paths` / `paths-ignore`, a draft skip and `[skip ci]` without saying how they
  interact with required checks. A skipped workflow leaves a required check *Expected*, so the PR can't merge; a job
  skipped by `if:` reports *Success*, so a required check can pass without running. The reference now says so and
  how to keep required jobs reporting.

### fixed (decisions log: a legacy-width row under a migrated header is routed to `--migrate-decision-log`, and a torn one is never padded; baseAgent #12, 1.2.2)

- From 1.2 the gate refuses a decisions log with any malformed row, so a log that 1.1.x read can block every gate
  check after the upgrade. For a row short only by trailing signing columns, `governance_logs check`, the gate's
  refusal and the `governance_logs repair` preview now name `agentteams --migrate-decision-log`, which pads it
  without changing any signed payload. Before, the preview said "repair by hand".
- The migration's padding floor is now also the schema's required columns. In a migrated legacy header the signing
  columns reach back to `action_reviewed`, so a torn 2-field row would have been padded.
- The migration also refuses to pad, and nothing hints it for, a short row whose verdict cell holds no verdict word
  or that has a field starting with a space. A legacy HALT split by an unquoted comma parses as a paddable width with
  `HALT` in `conditions`, and padding it would have made the log readable with that HALT unseen.
- The migration guide warns 1.2 upgraders to run `python -m agentteams.governance_logs check .` before re-rendering.

### fixed (work-summary Stop hook: no absolute project path in the prompt; the detached worker re-checks the launcher; researchteam @security, 1.2.2)

- The summarizer prompt named the absolute project root, a home path carrying the OS username, which a summary
  could copy into a committed file (S-8). It now names the repository as the run's working directory and tells the
  run never to write an absolute path into the summary. The evidence file stays in the system temp directory.
- The detached worker re-ran the launcher by path without re-checking it, so a file swapped after the wired settings
  check would run. The worker now starts through the same verify-then-run entry, against the sha256 of the bytes
  the parent loaded, and exits without launching anything on a mismatch. Re-pinned.
- After a run, the hook logs a warning when the summary names the project root, the evidence directory or the home
  directory (it logs which kind, never the path), so a username path is caught before the summary is committed.
- The wired settings command runs `python3 -I -c`. Without `-I`, Python puts the working directory (the project
  root) first on `sys.path`, so a committed `hashlib.py` or `runpy.py` would have replaced the digest check. Teams
  that wired the hook re-merge `settings.worksummary.example.json` (the launcher digest changed too).

### fixed (Codex role gate: WASM mode never applies under the write policy; researchteam @security, 1.2.2)

- With `AGENTTEAMS_CODEX_WASM=1`, the Codex role gate let a spawned agent use every tool except five shell names,
  and nothing tied that mode to the absence of `write_policy: orchestrator-only`. The renderer never set both, and
  the launcher clears the guest environment, so it took an operator `--env-allow` or a hand-set environment to reach.
  The write-policy runner now passes `--setenv AGENTTEAMS_CODEX_WASM=0 --setenv AGENTTEAMS_CODEX_WRITE_POLICY=1`,
  and with that marker set the gate ignores `AGENTTEAMS_CODEX_WASM` and keeps the read-only `agentteams_readfs`
  rule. Re-pinned: `codex-role-gate.py`, `_codex_role_gate_emit.py` (its `CODEX_ROLE_GATE_SHA256`) and
  `_codex_sandbox_emit.py`. Unknown shell tool names in WASM mode without the policy still pass, as the team's
  `wasm_enforcement` record states.

### fixed (work-summary Stop hook: an `AGENTTEAMS_WS_ALLOWED_TOOLS` override passes the unsafe-rule check; 1.2.0 cut item 4)

- `AGENTTEAMS_WS_ALLOWED_TOOLS` replaces the hook's default `--allowedTools` grant, but its rules used to skip the
  check that inherited settings rules go through. `unsafe_inherited_allows` now judges them the same way, so an
  override that would edit outside `workSummaries/`, names a tool the hook does not know, or cannot be parsed
  (unbalanced parentheses, no rules) skips the run and says why in the hook log. The `--tools` cap is unchanged.
- Every allow rule the hook judges, inherited or override, must now be exactly `Tool` or `Tool(spec)`, with no nested
  parentheses and nothing after the closing one, and an edit rule's spec may not contain whitespace or commas. Before,
  `Edit(workSummaries/**) Write` read as one contained rule, though Claude Code may take the trailing `Write` as a
  separate, unscoped grant.
  Re-pinned. The launcher's integrity-pin test reads `manifest["modules"]` (item 3).

### fixed (CI and test robustness: bwrap step timeout, hermetic provenance test, timeout exit code; 1.2.0 cut items)

- Each "Install and probe bubblewrap" step in `ci.yml` has `timeout-minutes: 10`, so a hung apt fails the step
  instead of holding the job to its own timeout (SEC-IM-AT525 C2). Job names are unchanged.
- `test_token_provenance_uses_template_history` builds its own template history in a throwaway repo. It used to
  assert a token retired in a commit that is not on `dev`, so it failed in any full clone without that ref.
- `test_host_timeout_kills_the_group` accepts -9 or 137 (the shell reporting its child's SIGKILL first, seen on a
  multi-core macOS runner) and now checks directly that the whole process group is gone.

## [1.2.1] - 2026-11-19

### release notes

agentteams 1.2.1 backports six fixes from `dev` to the 1.2 line: #534, #537, #542, #545, #552 and #554
(issues #533, #541 and #470, and the rc2 soak finding). Nothing else from `dev` is included.

### fixed (`--update --merge` no longer drops a Goose recipe's Project-Specific Notes; #533; PR #534)

- **A recipe built from an unfenced template (the work-summarizer, for one) lost its `## Project-Specific Notes`
  on every `--update --merge`, with no notice.** The merge full-replaces a non-Markdown file that has no
  `AGENTTEAMS` fence on disk or in the render, and the notes sit outside every fence by design. The full-replace
  now carries the on-disk regions into the render (`user_regions.merge_carry`). It refuses the write, keeping the
  file and reporting an error, when a region can't be carried (including a recipe whose notes heading was moved to
  column 0). Such a recipe stops updating until the region is fixed by hand. `--discard-user-regions` replaces
  the file as before. Text below a recipe's notes heading is now kept across merges, as it always was in Markdown
  personas, so review it like any other notes (C-4). Markdown copies of the same agent were never affected. Codex TOML agents are fence-wrapped and Grok and
  WASM emit Markdown, so today only Goose recipes took this path. Teams on 1.1.x or 1.2.0 that use Goose: check
  your `.goose/recipes/*.yaml` notes against git history after an update.

### fixed (fleet: a merge that refuses a file to keep its user region is a FAIL row; #533 follow-up; PR #537)

- A refused file gets no template updates (tool and permission tightening included) until its region is fixed by
  hand, so `--fleet` now marks that target `FAIL`, in a dry run too, not only on stderr. The row detail starts
  `USER REGION REFUSED (file not updated until fixed by hand):` and names the file. A bare `Errors:` header no
  longer becomes a FAIL row's whole detail; the line under it does. `first_error` and `region_refusal` move to
  `agentteams._fleet_report`.

### fixed (an automatic backup prune never deletes git-tracked backups, and is never silent; #541; PR #542)

- **A render or sync no longer deletes tracked files under `.agentteams-backups/`.** `backup_before_projection` and
  `sync_roster` pruned to the newest 10 backups with `rmtree(..., ignore_errors=True)` and dropped the result; in
  one downstream team a v1.1.4 render deleted 280 tracked files that way. `prune_backups` now leaves any backup
  directory holding a git-tracked file alone (one `git ls-files`), applies the keep window to the untracked ones,
  deletes nothing when git can't say what is tracked (including a broken worktree or submodule link), and records a
  failed deletion. Both automatic callers (the `--sync` projection and roster prune) print what the prune did, and
  `--prune-backups` reports tracked backups it kept. Generated teams already gitignore new backups; this protects
  teams whose backups were committed anyway.

### fixed (`--sign-decision` appends one row; earlier log bytes never change; #470; PR #545)

- **Signing a decision rewrote the whole security-decisions log.** `append_signed_decision_row` re-read every row and
  wrote the file again through `csv`, so earlier rows lost their line endings (LF rows became CRLF) and quoting
  (needless quotes dropped), and a byte-prefix check of the log could not pass. The signed row is now appended
  through `governance_logs.append_row`: one `O_APPEND` write under its exclusive lock, with the log validated and a
  value that would start a forged record refused. The signer captures the log's bytes when it reads the chain tip,
  before the operator confirms, and the append refuses ("nothing appended") unless, under the lock and read through
  the descriptor it writes, the path still names that file and the file still starts with exactly those bytes; a log
  that appeared or disappeared meanwhile is refused too, and a new log is created with `O_EXCL`. A rename that
  replaces the log during the write is reported as "not in the log". `governance_logs.py` is now an enforcement
  module (integrity-pinned, with verifier-ledger rows for `check_log` and `check_logs`); `cli/decision_log.py`,
  `cli/operator_signing.py` and `integrity.py` are re-pinned.

### changed (`append_signed_decision_row` requires `before=`; #470 follow-up; PR #552)

- `cli/decision_log.append_signed_decision_row` takes `before` as a required keyword (no default), so no caller can
  skip the confirm-time byte-prefix check by leaving it out: pass the bytes read with the chain tip (`b""` for no
  log), or `None` only where there is no confirmation step. `--sign-decision` already passes it. Re-pinned.

### fixed (fleet: text in an AGENTTEAMS-BRIDGE fence is generated, not a user-editable deletion; rc2 soak; PR #554)

- `--fleet` counted a change inside a generated `<!-- AGENTTEAMS-BRIDGE:BEGIN … -->` block as a deleted
  USER-EDITABLE line whenever a user region (Project-Specific Rules, say) came earlier in the file: the detector knew
  only `AGENTTEAMS:BEGIN`/`END`, so the user region ran on through the bridge block. In the rc2 soak six
  goose-bridge / codex-direct targets reported one each, all the AGENTS.md install hint moving from `@v1.1.4` to
  `@v1.2.0-rc.2`. A bridge block now interrupts a user region and the region resumes after its END, so a real
  user line deleted before or after the block is still reported. The fence-balance gate counts AGENTTEAMS-BRIDGE
  BEGIN/END too, so an unclosed bridge block (which would fence the rest of the file) is reported.

## [1.2.0] - 2026-11-18

### release notes

agentteams 1.2.0 is the first release of the 1.2 line. It is v1.2.0-rc.2 plus a docs-only update of the book
(#556), after a fleet soak of both release candidates across the consumer repositories. The full changes are in
the [1.2.0-rc.2] and [1.2.0-rc.1] sections below; the highlights:

- **Behaviour change (#511).** An unscoped Claude agent's fallback grant is read-only (`Read`, `Grep`, `Glob`), not
  write and a shell. A team that relied on the old default must give that agent an explicit `tools:` grant.
- **GitHub management (#504, #507):** what counts as the operator's approval for actions that guard the default branch,
  the signed `--merge-pr` dev-merge path, and the required-checks switch for release PRs.
- **Trust roots and signing (#500, #506):** the other surfaces' constitution files need the operator's signature; a
  deleted `signing-governed.marker` still governs; HMAC key files need a recorded fingerprint.
- **Constitutional gate (#503, #507, #456):** asks on short force pushes, git alias and push config and
  branch-protection writes; project policy can map trigger classes from ask to deny.
- **Optional work-summary Stop hook for Claude teams (#497).**
- **Fleet (rc2: #540, #547):** the content scanner no longer mistakes a cited commit, digest or SSH key fingerprint for a
  credential, and the snapshot guard refuses only known credential formats, warning (and raising rows to `REVIEW`) on
  entropy-only findings.
- **Book (docs only, #556):** the book is re-anchored to the 1.2 line, with its claims checked against
  v1.2.0-rc.2. No package or template change.

## [1.2.0-rc.2] - 2026-11-17

### release notes

agentteams 1.2.0-rc.2 is the second release candidate of the 1.2 line. It fixes the regression the 1.2.0-rc.1 soak
found: the fleet's pre-update snapshot was refused, and the workspace SKIPped, whenever a dirty agent file held a
public value that the content scanner mistook for a credential (a release-key fingerprint in a security log, a cited
commit SHA, a slug beside the word "token").

- **The content scanner** no longer reports a cited git commit, digest or SSH key fingerprint as a credential on a line
  with no secret keyword (#540). The constitutional gate and the hygiene rules share it.
- **The fleet snapshot guard** refuses only known credential formats (typed scanner rules, every private-key header,
  and Anthropic, OpenAI, Google, GitLab, Hugging Face, npm, PyPI, Stripe and AWS keys). An entropy- or keyword-only
  finding is a warning naming the file and line, and it raises that workspace's report rows to `REVIEW` (#547).

Everything in 1.2.0-rc.1 is unchanged, including the #511 behaviour change (an unscoped Claude agent's fallback grant
is read-only).

### fixed (the fleet snapshot guard refuses only known credential formats; entropy-only findings warn; v1.2.0-rc.1 soak)

- The pre-update snapshot used to be refused on any high-severity credential finding, so a dirty workspace was
  SKIPped over a public key fingerprint, a lowercased fingerprint fragment in an index, or a slug or path beside the
  word "token" (19 such findings across the 34 soak repositories after the scanner fix). Operator ruling, 2026-11-16.
- `_fleet_snapshot.credential_findings` splits the findings: a known credential format (a typed `agentteams.scan` rule,
  or `_EXTRA_CREDENTIAL_FORMATS`: any `-----BEGIN … PRIVATE KEY-----` header (OpenSSH, EC, DSA, encrypted, PGP), Anthropic
  `sk-ant-`, OpenAI `sk-`/`sk-proj-`, Google `AIza`, GitLab `glpat-`, Hugging Face `hf_`, npm `npm_`, PyPI `pypi-`,
  Stripe `rk_live_` and AWS `ASIA` keys) still blocks the snapshot; an
  entropy- or keyword-only finding ("High-entropy token detected", "Possible secret-like token detected") is a `[WARN]`
  naming the file and line, and the snapshot is recorded.
- Both kinds are recorded in `WorkspaceResult.snapshot_notes` and appended to that workspace's rows in `report.json`
  and `summary.md`. A warning raises those rows to `REVIEW` (a `FAIL` or `SKIP` row keeps its status), so a recorded
  possible secret, such as an unprefixed `api_key=<random>`, reaches the operator. A file skipped as binary or over
  1 MB gets a "not scanned" note. The two untyped messages are `agentteams.scan.MSG_HIGH_ENTROPY` and
  `MSG_SECRET_LIKE`; an OpenAI key needs a digit in its body, so a long kebab-case `sk-…` identifier does not block.

### fixed (the content scanner no longer reports a cited git commit, digest or SSH key fingerprint as a credential; v1.2.0-rc.1 soak)

- Every governed team's security log records the release-signature check, `… key SHA256:<43 base64>`. The scanner
  reported the fingerprint as a high-severity secret, so the fleet snapshot guard refused the file ("credential-like
  content … falling back to HEAD"); the constitutional gate and the hygiene rules share `agentteams.scan`.
- `_scan_public_hashes.is_ssh_key_fingerprint` exempts exactly 43 unpadded base64 characters straight after
  `SHA256:` when `SHA256:` starts the line or follows whitespace, a bracket or a quote. Still reported: a bare
  43-character value, `api_key=SHA256:<43>`, lowercase `sha256:`, a padded or 44-character body, `SHA256: ` with a space.
- `_scan_public_hashes.is_labelled_git_hash` exempts exactly 40 or 64 lowercase hex characters straight after a git or
  digest label (`--match-head-commit`, `merged as`, `commit`, `sha256`, `digest`, …) that does not follow a letter,
  digit or `_`. Still reported: an unlabelled 40-hex value (older GitHub OAuth tokens), uppercase hex,
  `api_key_digest <hex>`.
- Both exemptions apply only on a line with no secret keyword, like the #460 public-hash exemptions: a labelled value
  on a line that says "token", "secret" or "password" is reported as before.

## [1.2.0-rc.1] - 2026-11-16

### release notes

agentteams 1.2.0-rc.1 is the first release candidate of the 1.2 line, cut from `main` at the 1.2.0 release merge
(`5ec98efd`, #528) onto `release/1.2`. The entries below it are everything on `main` since the 1.1 line branched;
fixes that 1.1.x already shipped as backports are listed again here because they reach 1.2 through `main`.

- **Behaviour change (#511).** An unscoped Claude agent's fallback grant is now read-only (`Read`, `Grep`, `Glob`),
  not write and a shell. A team that relied on the old default must give that agent an explicit `tools:` grant.
- **Optional work-summary Stop hook for Claude teams (#497).** Inert until the operator merges its example block; the
  only shipped hook that starts a model run, with a six-tool cap, no shell, and a SHA-256-pinned launcher.
- **GitHub management (#504, #507).** What counts as the operator's approval for actions that guard the default
  branch, the `--merge-pr` dev-merge path with signed authorization, and the required-checks switch for release PRs.
- **Trust roots and signing.** The other surfaces' constitution files need the operator's signature (#506); a deleted
  `signing-governed.marker` still governs (#500); HMAC key files need a recorded fingerprint, and sandboxes
  write-deny the key directories.
- **Constitutional gate.** Asks on short force pushes, git alias and push config (#503), and on branch-protection
  writes (#507); project policy can map trigger classes from ask to deny (#456).
- **Generated teams run the installed agentteams CLI** rather than repository-only commands (#510).
- **Sandbox launcher lineage** leaves out side-line commits that never reached `HEAD` (#522).
- **CI** retries apt and labels a setup network failure as infrastructure (#525).
- The WASM sandbox, the vulnscan remediation pipeline, cross-surface projection and sync hardening, and the
  templates' typed fields (#452, #453, #454) all land in 1.2 through `main`.

Release-candidate soak: v1.2.0 follows once infrastructureManagement reports that every consumer repository rendered
this candidate cleanly.

### fixed (CI: a runner network outage reads as infrastructure, not a test failure; #442 follow-up)

- `scripts/ci-bwrap-setup.sh` retries apt downloads (`Acquire::Retries=5`, 30-second timeouts) and, when bubblewrap
  still cannot be installed, posts a `CI setup (network)` error annotation, so the checks API tells "infrastructure
  red" from "code red" without the job log. Job names are unchanged, so `main`'s required checks are not affected.
- `references/git-procedures.md` §H: waiting out a runner outage; `enforce_admins` on `main` is intended, with no
  admin bypass (operator ruling, 2026-11-15).

### added (optional work-summary Stop hook for Claude teams; runs leave no conversation behind)

- **A Claude team with `@work-summarizer` now receives `.claude/hooks/work-summary-stop.py` and
  `.claude/settings.worksummary.example.json`.** Both are inert until the operator merges the example's `Stop` block
  into `.claude/settings.json`. The example is a separate file, so wiring the constitutional gate does not switch
  it on.
- **Runs do not appear in any Claude Code session list.** The launcher starts the summarizer with
  `--no-session-persistence` and keeps the run's output in its own archive under
  `~/.claude/logs/agentteams-work-summary/` (under `CLAUDE_CONFIG_DIR` when set), readable by the owner only and
  pruned after 14 days.
- **It launches only when the day's summary is out of date:**
  - a day with commits is current when the summary is synthesized and covers the latest commit;
  - a planning-only day is current when the day's plan files are unchanged since the last run. An operator-written
    hook without this check launched a run on every Stop event, several hundred a day.
- **Guards:** the Stop payload is never passed to the run; a hook child never launches another; one run per project
  at a time; a failed run backs off for 30 minutes; the hook detaches and never blocks the session.
- **The unattended run has six tools and no others** (`--tools Read,Grep,Glob,Agent,Edit,Write`), in the run and in
  the agents it calls: no shell, no web tools, no cross-session messaging, no scheduled or remote triggers, no
  worktree creation. A live probe found that the session tools needing no permission ran unprompted without the
  cap. The launcher collects the git evidence and hands it over as a file. The mode is a fixed `dontAsk`, with no
  MCP server, and the child's environment carries no messaging socket or token.
- **Inherited allow rules are contained.** `--allowedTools` adds to the operator's own allow rules, so deny rules
  block credential files and the control plane, and the launcher refuses to launch when the operator's settings
  allow edits outside `workSummaries/` or an unknown tool. The refusal is logged in `hook.log`.
- **The wiring command verifies the launcher.** The `Stop` block carries the launcher's SHA-256 and runs the
  installed script only on a match, so an edited script stops the hook until the operator merges the block again.
- Every skip, run and failure is one line in `hook.log` in the run folder; that log is where to look, because runs
  do not show in session lists.
- **Operator extras are read from the run folder, never from the repository,** so a branch or pull request cannot
  instruct an unattended run.
- The launcher template and its emitter are pinned in the integrity manifest.
- This is the one hook agentteams ships that starts a model run; the bridge hooks in `hooks_emit.py` stay
  notification-only. Grok teams do not receive it.

### fixed (the launcher lineage left out a reverted side line, so dev's own template was no longer `current`)

- `scripts/build_launcher_lineage.py` walked the template with `git log --follow`, which also lists commits on a line
  whose change never reached `HEAD`. A fix made on `main` and reverted there (c5ae8582, ee45c106), then merged into
  `dev` with `dev`'s template kept, sorted after `dev`'s real newest version, so a regenerated lineage would have
  called the shipped template `older` and pointed at a version without the item-17 protections. The builder now keeps
  only the commits git's default history simplification lists for the template's path. The shipped lineage is
  unchanged; `tests/test_launcher_lineage.py::test_lineage_regenerates_byte_for_byte` passes again on `dev`.

### added (what counts as approval for actions that guard the default branch; `github_management`)

- **For every team on `--update` with `github_management` on (the default).** The instruction file's GitHub
  management section (#504) now says what counts as the operator's approval:
  - **Merges into the default branch, `main`, `master`, `release/*` or a tag** need the operator's live, in-session
    answer naming the PR number and head SHA, asked again if the head moves. Standing, relayed, file, comment, peer
    and signed-directive approvals never count, and #504's integration-branch authorization never reaches these
    branches. Merge only after at least one check run has registered on that SHA and every check is green, with
    `--match-head-commit`.
  - **Switching the default branch's required checks** runs only as
    `python -m agentteams.release_required_checks --apply <fingerprint>`. The operator approves that fingerprint
    first, with the full preview shown, and `@security` records `release-required-checks:<fingerprint>`.
- The same rule now appears in three more places:
  - `@pr-manager` rule 2 (`invariant_core` v=3) defines "explicit operator clearance";
  - a `@security` trigger row (`security_rules_invariant` v=25) covers that `--apply` and any branch-protection or
    ruleset write;
  - the integration-branch reference §3 (`integration_branch` v=2) adds a required-check step.

  Each is empty with `github_management: false`. `--update` prints a one-time notice when the rules first land.
- New module command `python -m agentteams.release_required_checks`, moved from `scripts/`. It reads the default
  branch instead of assuming `main`, takes the integration branch from the brief, and refuses ruleset-managed checks
  and tokens without admin rights.
- Code guards: management directives refuse `protect`, `required-check` and `ruleset` scopes (`merg` already was).
  The constitutional gate prompts on:
  - `gh api`/`curl` writes to `…/protection` or `…/rulesets`, whether the method is explicit (`-X`, `--request`,
    `--method`) or implied by a body (`-f`, `-F`, `--field`, `--raw-field`, `--input`);
  - the GraphQL `BranchProtectionRule` and `RepositoryRuleset` create, update and delete mutations;
  - `release_required_checks … --apply`, including shortened forms (argparse abbreviations are off as well).
- Security rows 811 and 816 (816 amends 811's condition 3 to allow #504's signed integration-branch authorization)
  are cross-referenced with #504's rows 809, 812 and 815.

### fixed (generated teams are no longer told to run commands that exist only in the agentteams checkout; IM item 23)

- **G-06-2, G-19-4.** The navigator, agent-updater, orchestrator and security templates and all five team-builder
  templates said to run `python build_team.py …` or `python -m src.graph …`. A generated team has no `build_team.py`
  (it sits at the root of this repository) and there is no `src/` package anywhere. They now use the installed
  `agentteams` entry point: `agentteams --refresh-graph` for the pipeline graph, `agentteams --description <brief>
  --check` / `--update --merge` / `--scan-security`, `--add-fence-markers` and `--migrate`. The security triggers
  name `agentteams --self --update` and still cover the checkout's `build_team.py`.
- **G-12-3.** The agent-updater said bare `--update` overwrites whole files, including USER-EDITABLE content, which
  contradicted its own later section and the CLI (merge is the default). It now says only `--update --overwrite`
  replaces whole files, and its batch-run assertion requires "never `--update --overwrite`".
- The agent-updater now says which `agentteams` to run: the pinned installation where `toolchain.lock` pins it, an
  editable install in the agentteams checkout itself. The navigator notes that `--refresh-graph` maps `.github/agents/`
  before `.claude/agents/`. The security trigger keys on `--self` with `--update` in either order, through any entry
  point (`agentteams`, `python -m agentteams.cli.app`, `build_team.py`).
- `tests/test_template_repo_only_commands.py` refuses `python [path/]build_team.py`, `build_team.py --…`,
  `python -m src.` and `python -m build_team` in every text file under `agentteams/templates/`.
- **Existing teams:** `agentteams --update --merge --yes` brings most of this. The security
  (`security_rules_invariant` v=26, after #507 also revised it), orchestrator (`update_compatibility_source_pack` v=2) and Grok builder (`rules`
  v=2) changes are inside fences. The agent-updater and the Claude, Copilot and goose builders have no fences of their
  own, so their whole body is one generated `content` fence (the goose recipe is rewritten whole), and merge replaces
  it. Merge keeps text outside fences in a file that has fences, so two places keep the old lines: the navigator's two
  refresh commands and the Grok builder's step 3 and invocation block. Edit those by hand.

### security (an unscoped agent gets a read-only Claude grant, not write and a shell; IM item 42)

- **G-04-9.** The Claude adapter's fallback grant was `Bash, Read, Write, Edit`. `_map_allowed_tools` used it when an
  agent had no front matter (or front matter that never closes), no inline `tools: [...]` list, or a list none of
  whose tokens maps to a Claude tool. So the one agent nobody scoped got write access and an unrestricted shell
  (C-3). The fallback is now `Read, Grep, Glob`, and each fallback emits a `UserWarning` naming the agent and the
  missing scope. Grok shares the mapping and the change.
  - **Behaviour change:** a hand-written or converted agent with no usable `tools:` loses `Bash`, `Write` and `Edit`
    on its next render, `--convert` or interop import. No shipped template reaches the fallback: every agent
    template declares `tools:`, and a render of each example brief for Claude and Grok produced no fallback.
  - **Who is affected:** agents the templates don't produce, which are hand-written, operator-added, converted or
    imported agents. `--convert` reports each narrowed agent in its notices. A source whose `tools:` is a YAML block
    list is still refused as a widening, not narrowed. Files already on disk keep their grant: `--update --merge`
    never widens or silently narrows an edited capability line, so an existing agent keeps `Bash, Read, Write, Edit`
    until it is re-converted or edited.
  - **The team-builder fails closed (@security):** a Claude builder with no front matter, or no `tools:` /
    `allowed-tools:` key, now raises instead of passing through, because Claude gives it every tool. Grok's builder
    already did. The shipped builder declares `tools:`.
  - **Migration:** if the warning names an agent that needs to write or run commands, give it an inline list, for
    example `tools: ['read', 'search', 'edit', 'execute']`, and re-render.
  - The WASM narrowing refusal (`wasm_enforcement._refuse_empty`) still fails closed on an empty list; its message
    no longer says the default includes the shell.

### security (the constitution files the other surfaces read need the operator's signature; IM item 19)

- **G-23-2.** The trust-root vocabulary covered `CLAUDE.md` and `copilot-instructions` but not the constitution files
  the other surfaces read, so a row writing one was classed on the ordinary path and an HMAC clearance sufficed. These
  are now an *elevated* class (`governance_targets.target_is_elevated_constitution`):
  - `AGENTS.md`, read by Codex, goose, Grok and agents-md, including nested copies;
  - `AGENTS.override.md`, which Codex reads over it;
  - `.goosehints`;
  - `CLAUDE.local.md`, which folds to `claude-local-md`, so the `claude-md` stem missed it;
  - `.github/instructions/`, Copilot's path-scoped instructions.

  A row whose declared target is one of these is constraint-relaxing and needs the operator's Ed25519 signature
  (`requires_operator_signature`), and a management directive can never scope one.
  - **Elevated, not refused (operator ruling 2026-11-14).** Unlike `CLAUDE.md`, these files are not categorically
    non-eligible. `frozen_surfaces` declares `AGENTS.md` and `.goosehints` owned by the codex, goose and agents-md
    surfaces, so freeze and unfreeze rows list them, and a non-eligible unfreeze could never be signed.
  - **Behaviour change:** a freeze, unfreeze or render row for those surfaces that lists `AGENTS.md` or `.goosehints`
    now needs the operator's Ed25519 signature; HMAC no longer clears it.
  - **Migration:** in a signing-governed workspace, an HMAC-signed row that names one of these files no longer
    authorizes. Find such rows: `effect_targets`, `effect_grants` or the scope text naming `AGENTS.md`,
    `AGENTS.override.md`, `.goosehints`, `CLAUDE.local.md` or `.github/instructions`. They include the freeze and
    unfreeze rows for the codex, goose and agents-md surfaces. Re-mint each with `--sign-decision` (operator,
    Ed25519) before the next gated render. A management directive whose scope names one is refused, so re-issue the
    task without it.
  - The file names are matched as whole tokens, not substrings, so this repository's own `agents_md.py` adapter, its
    tests and docs stay ordinary content. Across every tracked path, none changes classification.
  - Tokens split on every character that cannot be part of a file name, after percent-decoding, so `AGENTS%2Emd`,
    `file:AGENTS.md`, `AGENTS.md#L1`, `@AGENTS.md` and `AGENTS.md,README.md` match too (@security).

### fixed (a deleted `signing-governed.marker` no longer turns governed signing off)

- **Security fix (IM evaluation item 17, G-22-7).** The governed check tested only that
  `<team>/signing-governed.marker` existed, and the sandbox left the marker writable. So an agent that deleted it
  turned fail-closed signing off: `enforce_decision_signing: false` applied again, and a missing
  `agent-privilege.json` reverted to legacy unsigned behaviour instead of raising.
  - `signing_switch.is_governed` now also counts a marker that git still tracks: in the index, or in HEAD, its
    upstream or `origin/HEAD`. So a deleted marker, a staged deletion, and a deletion committed only on the
    agent's own branch all still govern.
    - git runs hardened, and inherited `GIT_DIR`, `GIT_INDEX_FILE` and similar variables are removed.
    - A repository nested inside the project (a planted `.git`) and a git timeout count as governed.
    - It still falls back to existence only outside a git work tree, without git, when git refuses the
      repository (`safe.directory`), and for an untracked or ignored marker.
  - `cli/decision_log` and `projection_marker` use this same check instead of their own.
  - The marker is now write-protected by:
    - the Claude `Edit` rules for every team dir (Grok inherits them);
    - the goose Seatbelt profile for every team dir;
    - the launcher's protect-if-present set;
    - Claude's Bash `denyWrite`, through the whole `.claude` dir.

    Copilot and Codex emit no deny list of their own.
  - `confine-run.sh` changed, so its pins are updated (`EXPECTED_LAUNCHER_SHA256`, the WASM launcher pin, and
    `launcher_lineage.json`). The downstream re-pin of the parity test is coordinated outside this repository.
  - A deletion that has reached the upstream and default branch still ends governance (the honest limit), but it
    is no longer silent. `--doctor` has a new **Signing governance** section that WARNs for each team dir whose
    marker is absent on disk and in HEAD. The WARN:
    - names the deleting commit;
    - says whether the team still governs (the deletion is on this branch only), is governed through a sibling
      team dir, or is not governed;
    - repeats until the marker is restored.

    A removed team dir gets one INFO line instead. The lookup is `signing_switch.marker_deletion_commits`, one
    hardened `git log --diff-filter=D` with `log.showSignature` forced off and commit subjects reduced to
    printable characters. It is a WARN, not a FAIL, because the operator may have meant it.
  - Effect on existing teams: a team whose tracked marker was deleted but not committed is governed again.
    Nothing changes for a team that never had a marker.

### fixed (security: a `git config` read on the same line hid a remote or alias rewrite from the gate)

- The constitutional gate exempts `git config --get`, `--get-all`, `--get-regexp`, `--get-urlmatch`, `--list`,
  `--show-origin` and `-l` as reads. The exemption covered the whole line, so a read anywhere on it hid a write
  after a separator: `git config -l; git config remote.origin.url https://e.x/r` asked nothing, in every shipped
  version with the `publication-channel` config check. The exemption now covers only its own command (stops at
  `;`, `&`, `|`), in `publication-channel` (remote/URL rewrites and `include.path`) and `git-alias-config`.
- `git --config-env=remote.origin.url=VAR push` (git 2.31+ reads the value from an environment variable) is now a
  `publication-channel` ask, like `git -c remote.origin.url=…`. Nothing matched `--config-env` before.

### changed (the constitutional gate asks on short force pushes and git alias/push config; remediation row 699)

- `git push -f` (and clusters such as `-uf`), `git push <remote> +<ref>` (also behind quoting: `"+"main`, `+'main'`,
  `$'+main'`, `\+main`; a quoted flag too: `"-f"`, `"-c"`), `git -c` or `git --config-env` with
  `alias.*|push.*|remote.*|url.*`, and
  `git config alias.*|push.*|remote.*|url.*` now ask by default. Before, only `--force` and remote/URL
  rewrites asked; #456 matched these spellings only under a project policy that denied them.
- The class ids (`git-force-push-short`, `git-alias-config`) are unchanged, so a recorded
  `.agentteams/gate-policy.json` names the same classes. The patterns are unchanged except for one narrowing:
  the `f` is now case-sensitive, so `git commit -F msg && git push` asks nothing and `strict` no longer denies it
  (git push has no `-F`).
- The match is not scoped to the push command, so `git checkout -f && git push`, `git push && tail -f log` and
  `git commit -m "bump +1" && git push` ask too, and may report "force push" as the reason. Scoping it would let an
  escaped separator (`a\;b -f`) through, so this is an accepted extra prompt.
- Every team derived from agentteams 1.2 or later gets a gate that asks on these commands. A headless session,
  where an `ask` is denied, can no longer force-push by `-f` or `+refspec` (`--force` already asked).
- A recorded policy that does not name the two classes now asks on them instead of passing.
- `rm-recursive-force` stays policy-only: `fs-delete` already asks on every `rm`.
- Default verdicts only tighten (pass to ask). The one loosening is `strict` on uppercase `-F`, above. The
  template's integrity pin moves.

### fix (Markdown ingest reads the authority hierarchy, #392 item 11)

- An `Authority` heading with a list or table now sets `authority_sources` wherever it sits. Before, any heading
  containing "source" overwrote it, so a `Source Repositories` table after an `Authority Hierarchy` list replaced
  the hierarchy. An `Authority` heading with no list (prose only, or its list under a sub-heading) no longer
  blocks a sources list.
- A Markdown table in an authority or sources section is parsed by column: whole header words pick the name, path
  and scope columns, and a `Tier` or `#` column is ignored. Its header and separator rows are no longer read as
  tiers. A section holding both a list and a table keeps both, in document order, and drops other prose lines.
- List markers are stripped without eating a bold name's `**` or a leading digit, and `**Name** (`path`) — scope`
  items (the form agentteams itself renders) give the name, path and scope.
- Reading a sources table as source repositories, separate from the hierarchy, needs a schema key and moves to 1.3.
- The authority parser moves to the private `agentteams/_ingest_authority.py` (CH-07 ceiling). New `tests/test_ingest_authority_hierarchy.py`.

### docs (release guide names the 1.1 line)

- `release-and-branching.md` was still written for 1.1's release candidates. It now names `v1.1.3` as the install and
  verify example, describes `release/1.1` as the 1.1 patch line, and lists `release/1.0` as an older line.

### added (typed work-summary entries and the closed trigger catalog; #454)

- **A new reference, `references/work-summary-trigger-catalog.reference.md`, is emitted for every team.** It renders
  book Ch 16 §4 and §4.1:
  - **the seven-field entry block:** trigger, timestamp, contributing agent, affected scope, disposition, unresolved
    obligations, sources;
  - **a closed catalog of eight trigger types.** Each has an initiator, required fields, a destination and a closure
    condition. Seven are canonical; the eighth is `unclassified-constitutional-event`.
  - **four rules:**
    - an event that matches no trigger gets a provisional entry in the same session, and meanwhile work continues
      only under reversible dispositions;
    - open obligations carry forward until their closure condition is met;
    - boundary-decision entries are mirror records that add no obligations;
    - existing prose summaries stay valid.
- The reference's whole body is one `trigger_catalog` v=1 fence, so `--update --merge` keeps its rules current.
- **`@work-summarizer`:**
  - **Entry Schema section:** lists the seven fields and points to the catalog for the rules;
  - **daily workflow:** step 5 adds a typed entry for each governance-relevant event, plus a `## Open Obligations`
    segment carried forward from the previous day;
  - **weekly and monthly workflows:** step 5 lists the obligations still open at the end of the period;
  - **sources:** the `Sources` field holds cited pointers and adds no source class to the Evidence Model.
- **Additive only.** The template stays unfenced (it renders inside the whole-body `content` fence), and summaries
  written before this change need no rewrite.
- **Ledger.** `domain/work-summarizer.template.md` is now registered as TA-063 and leaves the unregistered baseline.
  The new reference is TA-064.

### changed (HMAC signing keys can live in key files)

- With `AGENTTEAMS_WAIVER_SIGNING_KEY`, `AGENTTEAMS_DECISION_SIGNING_KEY`, `AGENTTEAMS_GRANT_SIGNING_KEY` or
  `AGENTTEAMS_MANAGEMENT_SIGNING_KEY` unset, agentteams reads `~/.config/agentteams/keys/<kind>-hmac.key`
  (`waiver`, `decision`, `grant`, `management`), so the key no longer has to be exported into a shell an agent
  might inherit. A key file is trusted only when its fingerprint matches one you record with the new
  `--record-hmac-fingerprint KIND` (in `~/.config/agentteams/verify-keys/`), so a planted or replaced key file is
  refused. Every emitted sandbox read-denies `keys/`; the macOS Claude block and the goose Seatbelt profile now
  also write-deny `keys/` and `verify-keys/` (on Linux, write roots cannot reach them).
  - A set variable still wins, and agentteams warns (saying whether the two match) when the key file exists too.
  - The file is refused when it is a symlink, sits behind a symlinked `keys/`, is readable by group or others, is empty,
    or would be read by an install an agent could edit.
  - A decision key file does not by itself switch on decision-signing enforcement; that stays tied to the variable
    and the log header.
  - One helper (`signed_ledger.load_hmac_key`) serves the waiver, decision, grant and directive paths
    (@security ruling, 5 conditions).
- `--sign-carveouts` now finds the Ed25519 key from `--key-id` like the other operator signers; it still required
  `AGENTTEAMS_DECISION_ED25519_KEYFILE`. The migrated-key warning and the vulnscan operator scripts no longer tell
  you to set or export that variable.

### added (opt-in typed violation codes for `@agent-refactor`; #453)

- A brief that sets `agent_refactor.violation_codes: true` gives the agent-refactor file a "Violation Codes" section:
  - the ten Chapter 13 codes, AR-01 to AR-10, each with the check that fires it;
  - AR-05 fires above `agent_refactor.line_budget` lines (default 200), and its evidence gives the actual line count;
  - findings are reported as code / file / evidence rows plus one `Counts:` line per code, so a closeout can report
    "AR-05 x3, AR-09 x1" and runs can be compared;
  - an uncited reference file has no code and is reported as an orphan finding, as in the chapter;
  - AR-01 checks the template's five-field front-matter baseline, not the chapter's six. A file with no `handoffs:`
    key is reported as AR-10.
- Off by default. A brief without the key, or with `violation_codes` false, renders a byte-identical agent-refactor
  file. `line_budget` takes effect only when the codes are on.
- The section has no fence of its own and sits inside the file's whole-body `content` fence, so `--update --merge`
  adds it when the switch is turned on. Turning it off again removes it, and the merge reports a shrink notice for
  the `content` fence.
- Both schemas define `agent_refactor`. The manifest carries it only when the codes are on.
- Ledger row TA-009 stays `not-a-gap`, because the portable baseline is still the default. Its detail now records the
  opt-in.

### changed (agents run GitHub management; required-check apply is approved per release)

- `references/git-procedures.md` §G: the agent does branch, PR, merge, release and cleanup work with `git`/`gh`. The
  operator gets a `.sh` file only for steps the sandbox cannot do.
- §I: an agent may now run `scripts/release_required_checks.py --apply` (and `--restore --apply`). It must first show
  the operator the preview, the operator must approve that exact fingerprint in the live session, and `@security` must
  clear and log the apply. Relayed, standing or read-content approval does not count. The script's guards are
  unchanged.

### changed (conflict-resolution dispositions take the book's meanings; #452)

- **Behaviour change.** `@conflict-resolution` now uses the dispositions of Chapter 10 of the book:
  - `REJECT`: the higher-authority side stands, and the lower-authority file is corrected;
  - `ACCEPT`: the lower-authority side is correct, and the higher-authority file is updated. It needs cited
    affirmative evidence;
  - `REVISE`: neither side is fully correct, so both files change;
  - `NO-CONFLICT` (new): the claims do not actually contradict each other.
- Before this change, `ACCEPT` meant "not a conflict", and `REVISE` meant "correct the lower-authority file" (the
  book's `REJECT`). The per-code defaults in Step 2 used `REVISE` in that older sense. They now name the book's
  dispositions, and the scope of #452 was widened to cover them so that a team receives a consistent pair.
- Under ambiguous evidence the disposition is `REJECT` (rules v=2, rule 3).
- `ESCALATE` is no longer a disposition. It is a routing step to `@orchestrator`, taken only after that presumption
  fails to settle the case. The row stays `open`, with `resolution` = `ESCALATE: <why>`.
- Every decision's `resolution` field starts with the disposition and gives a justification that cites the authority
  tiers.
- **Existing log rows keep their historical meanings.** A row written before this change that says `ACCEPT` meant
  "not a conflict" (now `NO-CONFLICT`), and one that says `REVISE` meant "correct the lower-authority file" (now
  `REJECT`). An older `REJECT` meant "remove the incorrect claim or entry", usually today's `REJECT` (read its
  resolution text), and an older `ESCALATE` row is settled by its later resolution. The new `dispositions` fence states
  this mapping, and the memory-index section tells the resolver to read a prior outcome by its recorded meaning.
- `--update --merge` carries the change to existing teams:
  - Step 2 and Step 3 are now fenced (`decision_rules` v=1, `dispositions` v=1);
  - `memory_index_consultation` is v=4 in this template and `rules` is v=2;
  - the lineage corpus lets the merge drop the old unfenced Step 2 and Step 3 copies.
  In an existing file, the new `decision_rules` fence lands just after `Invariant Core`, before `Step 1`, because
  Step 1 is unfenced. Its text does not depend on that position.
- `template-chapter-audit.csv` records the three alignments as TA-060, TA-061 and TA-062.

### fix (orchestrator routing rows for optional agents say "(if in team)", #392 item 14)

- The Domain Agent Routing rows for `@technical-validator`, `@format-converter`, `@reference-manager` and
  `@output-compiler` now carry *(if in team)*, like the other rows for agents the analyzer may not select. Before, a
  team without one of them was told to route work to an agent it does not have.
- The `routing_table_rows` fence is v=7, so **every team's orchestrator changes on its next `--update`**, including
  teams that have all four agents.
- New `tests/test_routing_rows_conditional.py`: every routing row for an optional domain agent must be conditional,
  in the template and in the rendered example teams.

### fix (placeholder docs: agent-updater mapping and a dead manual placeholder, #392 item 9)

- `agent-updater`'s Change-to-Agent Mapping no longer says `@primary-producer` uses `{STYLE_REFERENCE_PATH}` or
  `@output-compiler` uses `{REFERENCE_DB_PATH}`; neither template does. The rows now list the agents whose templates
  reference each path. Teams pick this up on their next `--update`.
- `PLACEHOLDER-CONVENTIONS.md` no longer documents `{MANUAL:STYLE_EXEMPLARS}`, which nothing emits.
- New `tests/test_placeholder_doc_drift.py`: every documented `{MANUAL:*}` must be used (four illustrative examples
  are pinned as exceptions), and every agent the mapping names must reference that placeholder.

### added (the Claude settings example names the session model)

- The emitted `.claude/settings.hooks.example.json` carries `"model": "claude-fable-5-2"` and
  `"env": {"CLAUDE_CODE_SUBAGENT_MODEL": "opus"}`, with or without the sandbox block. Merged into
  `.claude/settings.json`, the main session runs Fable 5.2 and every subagent whose file names no model runs Opus:
  Claude Code's built-in agents, and team agents with no `model:` key. `CLAUDE_CODE_SUBAGENT_MODEL` ranks below a
  front-matter `model:`, so the orchestrator agent file keeps `claude-fable-5-2`; `_FORCE` is not set.
- The example is now always re-serialized with sorted keys (as with the sandbox block), so a team without the sandbox
  sees a one-time reformat of the file on its next update. Values the example already sets are kept. Like the hooks block, it is inert until merged; agentteams never writes
  `settings.json`.

### added (GitHub management by default, and the signed integration-branch merge authorization)

- **GitHub management section.** Every generated team's constitution gains a fenced, template-authoritative
  `github_management_rule` section: routine GitHub work through `gh` and `git` is authorized, allocated by role
  (`@git-operations` writes, `@pr-manager` owns the PR lifecycle and never merges, the orchestrator may run read-only
  `gh` queries). Agents ask when an action looks risky, and always for the C-5 classes, the default branch,
  `release/*`, tags, signing and cross-repository pins. The section is never consent to a gate prompt. New brief field
  `github_management` (default `true`; `false` renders a notice that every GitHub write goes to the operator). No
  `tools:` line widens, and no MCP server is activated.
- `@git-operations` and the merge reference use `gh` when it is authenticated, else `git` and the REST API (it was
  REST first). The orchestrator's read-only `gh` exception is in its routing rule. Fence versions: orchestrator
  `available_workflows` v=14, pr-manager `invariant_core` v=2, security `security_rules_invariant` v=24.
- **Integration-branch merge authorization** (`agentteams/cli/dev_merge.py`). An operator-signed
  `.agentteams/dev-merge-authorization.json` (Ed25519, a trust root, HALT family `integration-merge`, lineage, rollback
  guard; no sunset and no cap slot, by operator ruling, like the toolchain group) lets `agentteams --merge-pr N` merge
  a pull request into the signed integration branch without the gate's merge prompt. That holds only while it
  verifies and every condition holds: the PR is open, not a draft, not a fork, CLEAN, has every check passed (the
  signed file's `required_checks` all reported, and every workflow run for the head completed with success), touches
  no governance, agent or workflow path, and a `@security` PASS for its exact head exists and is spent on use. The
  merge is a merge commit at the checked head. Otherwise the verb exits 2, and the merge goes back to the ordinary
  prompt. New verbs `--sign-dev-merge-authorization` (operator-only, refused in an agent session) and
  `--verify-dev-merge-authorization`. A new fenced `dev_merge_rule` constitution section and a security trigger row.
  The gate is unchanged: a direct `gh pr merge` still asks.
- The integration model's merge-strategy table gains a contributor-PR row. `references/enforcement-integrity.json`
  pins `agentteams/cli/dev_merge.py`.

### added (opt-in `api_impact` categories for constants and generated files; #451 c)

- A committed `references/api-impact-reviews/CATEGORIES` file opts a project into extra categories. Without it, the
  text report is unchanged (`--json` gains an empty `generated_changed` list).
- `constants`: public module-level `UPPER_CASE` assignments count as symbols (`module::NAME`), added, removed, or
  changed when the assigned value changes.
- `generated [glob ...]`: generated files added, modified, renamed, type-changed or deleted are listed in the new
  `Impact.generated_changed`: files under `.claude/hooks/`, `.github/hooks/`, `.grok/hooks/` and `.codex/hooks/`,
  `.agentteams/gate-policy.json`, `.agentteams/carveouts.json`, plus any listed globs. A body-only edit to a generated hook changes no signature and was not reported before.
- A category counts when either side of the diff turns it on, and a change to `CATEGORIES` itself is reported
  under `review_baseline_changed`.
- The generated `api-impact.reference.md` fence `api_impact` is v=6.

### added (the first-party toolchain group, forward-ported from 1.1.2 and 1.1.3)

- **One operator-signed `.agentteams/toolchain-group.json`** (format 2) lifts Rule S-10's 14-day cooldown and a pin
  move's per-release operator row for releases of the repositories it lists, in the workspaces it binds (git origin
  `repo:` plus brief `team:` id): no sunset, no cap slot (operator rulings R5, T1–T3, 2026-11-13). Its signed
  `derives_from` must name Ed25519-signed, currently authorizing decisions on a recorded, acyclic chain; an
  unretracted HALT on any id in that chain, on `s10-toolchain-group`, or on any `s10-cooldown-exempt` action, in any
  surface's log, empties the group with an `::error::` line, and the render goes on. Verbs: `--sign-toolchain-group`
  (operator-only), `--verify-toolchain-group`, `--verify-toolchain-pin <lock> --allowed-signers <file>` (a
  `vX.Y.Z` tag, one SSH signature block, the locked commit; exit 2 when there is no group file). The file is a trust
  root. The constitution gains the fenced, template-authoritative "First-party toolchain group" section, and the
  S-10 bullet becomes the toolchain-group bullet (`{S10_TOOLCHAIN_GROUP}`). Released as 1.1.2 (#481) and 1.1.3 (#485)
  on `release/1.1`; this brings them to `dev`.
- **agentteams#476:** a registered S-10 exemption that does not carry over says why, with an `::error::` line.
- **The verify verbs find the brief themselves** (researchteam-f8): with no `--team-id` or `--description`, the team id
  comes from the project's own brief, as fleet discovery finds it; and a workspace with no group file reports that
  (exit 2 for `--verify-toolchain-pin`) before any team-id lookup.
- **`--verify-toolchain-group` agrees with a render** (conflict audit): it exits 1 in an ungoverned workspace, where a
  render never applies the group, and when a HALT drops every member, instead of reporting "verified".
- **`cryptography` 50.0.0 → 50.0.2** in the `signing` extra (latest stable, OSV none; sdist sha256 verified locally).

### fixed (the API impact checklist lists a symbol's users, not every file with the word; #451 b)

- `status`'s audit checklist (`agentteams._api_impact_checklist`) used to search each changed name as a bare word over
  the whole tree, so a re-signed `main` listed 341 files. It now lists module-qualified evidence: files that import
  the module and mention the name, `module.name`, and `from module import name`, with relative imports resolved
  and a leading `src/` dropped from module names. A removed module lists its importers.
- Only when the qualified search finds no file but the changed one does it fall back to the bare word, and the
  entry is then keyed `"<name> (bare-word fallback)"`. This is a behaviour change for `--json` consumers that read checklist keys.
- `references/api-impact-reviews/CHECKLIST_EXCLUDES`, read as committed at the range's tip (one glob per line),
  keeps record paths such as ledgers and run reports out of the checklist. The review ledger itself is always left out.
- The generated `api-impact.reference.md` fence `api_impact` is v=5.

### added (switching main's required checks when a release renames them)

- **`scripts/release_required_checks.py`** (operator-only; `references/git-procedures.md` §I). When a release PR
  renames a job `main` requires, such as the #262 runner bump, it proposes the new required set. A dry run shows the
  change and a fingerprint; `--apply <fingerprint>` makes exactly that change once every proposed check is green on
  the PR head, and saves the old protection for `--restore`. New jobs are required only with `--add`.

### fixed (`api_impact` sees positional arguments, `choices` and `sys.argv` options; #451 a)

- `add_argument` positionals are part of the surface (`cli-pos:<name>`). Their `choices`, and an option's `choices`,
  are compared too, so adding or removing a subcommand-like choice is reported (new `Impact.cli_changed`).
- A literal `"--x" in sys.argv` test is reported as `--x (sys.argv, heuristic)` unless a parser in the same module
  declares `--x`. Only literal `choices` are compared by their members; a name or call is compared by its source text.
- `surface` moved to `agentteams._api_surface` (re-exported from `agentteams.api_impact`). The generated
  `api-impact.reference.md` fence `api_impact` is v=4.

### fixed (`api_impact status` no longer forgives pushed commits; #447 b)

- **A push-independent range.** On the default branch, `status` used `@{upstream}`, so a commit pushed before its
  review left the range for good.
  - A committed `references/api-impact-reviews/BASELINE` (the commit reviews start after) is now the default base
    there.
  - `status --full` checks every commit after it, or the whole history without one.
  - Without a baseline, the default branch still uses `@{upstream}`.
  - A commit that changes `BASELINE` is itself impactful (new `Impact.review_baseline_changed`), and `status` prints
    the baseline it used. A `--range` token starting with `-` is refused.
- **The ledger is read at the range tip**, not at `HEAD`.
- **Batched git reads** (`agentteams._api_impact_range`): one call each for SHAs and subjects, patch-ids (the same
  ids as `patch_id`) and changed paths. That is a few git processes per commit instead of about a dozen.
- **Pre-push check (opt-in).** `git config agentteams.apiReviewPrePush warn|block` makes the new pre-push hook block
  report, or block, impactful commits pushed without a record at the pushed tip. Re-run `agentteams --update` to
  install it.
- The generated `api-impact.reference.md` (fence `api_impact` v=3) documents all of the above.

### fixed (the pre-commit hook no longer skips the API impact check silently; #447 a, c)

- **The hook resolves its own interpreter** (`agentteams._hook_python`). It used to test `python3` on PATH and, on an
  older interpreter (macOS `/usr/bin/python3` is 3.9), print one line and let the commit through unchecked. Now:
  - **In a release-locked repository** (`toolchain.lock` has an `agentteams=` or `agentteams.tag=` key, or fails
    closed the way fleet release locks do), it uses the locked installation, `<root>/.venv/bin/python -I`. That
    interpreter must import agentteams on 3.11+ and `.venv` must be untracked. It never falls back to the
    agentteams checkout, which would run unreleased code.
  - **Otherwise**, it uses the interpreter recorded at install time, then `python3.14` … `python3.11`, then `python3`,
    run with `-P`. A candidate must be 3.11+, and neither its path nor its `readlink -f` target may be in the working
    tree. An agentteams import path strictly inside the repository is not put on `PYTHONPATH`.
- **A skip is recorded,** and so is an API impact step that fails. Both append to `agentteams-api-impact-skipped` in
  the git directory.
  `python -m agentteams.api_impact status` prints them (`hook_skips` in `--json`) and exits 1 until a hook run whose
  API impact step completes (exit 0, or 3 in strict mode) clears them. The commit still succeeds.
- Re-run `agentteams --update` (or `--install-git-hooks`) to get the new hook block.

### security (`agentteams.scan` no longer flags public lockfile hashes or commit-URL SHAs, #460)

- The context-free high-entropy detector no longer reports two kinds of public value as credentials:
  - the base64 body of a Subresource Integrity item (`sha1-`, `sha256-`, `sha384-` or `sha512-`, with the body length
    bound to the algorithm) inside an `integrity` value in `package-lock.json`, `npm-shrinkwrap.json` or `yarn.lock`;
  - the lowercase 40- or 64-hex SHA that ends a `https://github.com/<owner>/<repo>/commit/<sha>` URL.
- Each exemption covers the exact token only, never the line or a path glob alone:
  - every other token on a minified lockfile line is still scanned;
  - a secret in a commit URL's owner or repo segment still fires;
  - an integrity value with any malformed item exempts nothing;
  - pattern credentials, such as AWS keys, and the keyword-context detector are unchanged.
- The exemption lives in the new integrity-pinned module `agentteams/_scan_public_hashes.py`, with a verifier-ledger row.
- **Accepted residue:**
  - a secret shaped exactly like one of these public hashes, in exactly that position, is not reported;
  - a secret of 23 characters or fewer in a commit URL's owner or repo segment is not re-flagged, the same length
    floor the path guard already applies.

### added (CI fails on an unregistered verifier; #50)

- `tests/test_redteam_ledger_gate.py` runs the red-team self-audit's source checks F-1 and F-3 in the required test
  matrix. A PR that adds a verifier-shaped function (or a non-Python enforcement module) without a row in
  `references/redteam-verifiers.csv`, or a hand-rolled target/descriptor/VCS resolution without an exemption row,
  now fails CI with the remedy printed. Until now only the weekly audit reported them, and F-1 grew from 91 to 107
  in a week. The backlog itself is cleared: 113 F-1 rows (verifier rows name a sensitivity test and a negative
  control; new tests in `tests/test_redteam_verifiers_{cli,vulnscan,core,data}.py`) and four F-3 exemptions with
  evidence tests. F-5 (probe intent) stays weekly; the 2026-11-12 re-validation is in
  `references/redteam-probe-revalidation.md`.

### added (project verdict policy for the constitutional gate, #456)

- **New `.agentteams/gate-policy.json`.** It turns chosen `ask` classes into `deny`, for teams whose sessions run headless,
  where an `ask` is not answered by anyone. Format: `{"version": 1, "preset": "strict", "deny": [...], "fail_closed_tools": true}`.
  - **Tighten-only.** There is no `allow`. An unknown key, class or preset is a load error.
  - **Class ids.** The gate gives each trigger a fixed class id, exported as `ASK_CLASSES` and `POLICY_ONLY_CLASSES`.
  - **Policy-only classes.** `rm-recursive-force`, `git-force-push-short` (`-f` and `+refspec`) and `git-alias-config`
    are evaluated only when a policy denies them (until row 699, above, made the two git classes default asks).
  - **`strict` preset.** Defined in the gate, it denies the force-push, remote-delete, git alias/remote config,
    publication, `rm -rf`, pipe-to-shell and SQL-deletion classes listed in #456, plus `command-too-long`.
    Under any non-empty deny list an over-long command is denied, so padding cannot hide a denied class.
  - **`fail_closed_tools`.** A gate crash or a missing interpreter now denies every tool that is not read-only,
    whatever the `privilege_profile`.
- **Pinned at render.** The file is validated (an invalid one stops the render) and its SHA-256 is written into the
  installed gate.
  - A recorded policy that is missing, altered, swapped for a symlink or invalid → `deny` for every tool that is not
    read-only (`policy-unverified`).
  - No recorded policy → today's verdicts. A recorded policy, even an empty one, also adds the
    write protection below. Byte-identical against the previous template on the test corpus.
  - The gate's own template pin moves once, for this change.
- **Write-protected once recorded.** The gate refuses `Write`/`Edit` to the policy file, to itself and to its
  interpreter pin. The Claude sandbox block adds `denyWrite` and `Edit` rules for the same three files.
- **Weakening is a Rule 15 relaxation.** Recording a weaker policy (fewer denied classes, `fail_closed_tools` dropped,
  or the file removed) is the new relaxation kind `gate-policy-weaken:<framework>`. In a governed workspace it needs
  the operator's Ed25519-signed decision.
- **`--check-wiring` reports the policy.** It prints the active policy and its digest, and marks it ADVISORY where no
  OS write deny covers the gate (Copilot, Grok, or the OS sandbox off).
- **Decision log.** The log gains `policy_class` and `policy_sha256`.
- **New pinned module:** `agentteams/gate_policy.py`. API page: `docs_src/api-reference/gate-policy.md`.

### changed (CI runs on Ubuntu 26; #262)

- Every CI job that ran on `ubuntu-24.04` now runs on `ubuntu-26.04`: the `test` matrix rows, `docs-build`,
  `template-lineage`, `wasm-live` and the docs-links workflow. The image is named, not `ubuntu-latest`, so it changes
  only in a PR. The Ubuntu rows of the required checks are renamed `test (ubuntu-26.04, 3.11)` and
  `test (ubuntu-26.04, 3.12)`, and `ubuntu-26-confinement` (which fails if the survivor test skips) becomes
  required on main. main's branch protection is updated by the operator when the release PR that carries this
  change opens. release/1.0 keeps `ubuntu-24.04`: the 1.0 line does not receive #405 (SECURITY.md: security fixes
  are backported only to the most recent minor), so users on 1.0.x should move to 1.1.

### changed (project code-hygiene rules move to the `CH-P` namespace, outside the managed region)

- **Behaviour change.** The code-hygiene catalogue told projects to "add CH-21+" inside the managed `content` fence
  of `references/code-hygiene-rules.reference.md`. The framework's own rules already run to CH-31, so a project rule
  could share a framework id, and `--update --merge` overwrote it with no notice (IM evaluation item 26).
  - Project rules now go in a new user-owned **Project Extension Rules (CH-P01+)** section after the fence, numbered
    `CH-P01`, `CH-P02`, …. The framework does not use that namespace. A project rule may add a check; it may not
    relax, narrow or suspend a framework rule. The `@code-hygiene` agent's Extension Point says the same, and its
    rule table now lists CH-29, CH-30 and CH-31.
  - Framework rule ids are unchanged: CH-01 to CH-31 keep their numbers and catalogue titles.
- **Migration.** On `--update --merge`, each `### CH-…` rule section of the old managed region that is not a current
  framework rule is moved, verbatim (comments and code blocks included), into Project Extension Rules. The update
  report names each one and says the moved text is unreviewed and now kept across merges. This includes a local
  rule that reuses a framework id with its own title (for example a local `CH-29`). A framework heading whose
  placeholder renders differently (CH-03 names the output directory) is still recognised as framework. A second
  merge moves nothing.
  - What the notice can't tell apart: a framework rule that a later release renames or removes also lands there.
    The notice says so; delete such a rule.
  - Other old managed sections the new render lacks (not `CH-` rules) are named in a notice but not moved. Upgrading
    from earlier releases names the old `Extension Rules (CH-21+)` heading this way.
  - The security scan runs over moved text, and any high-severity finding is quoted in the notice.
  - **After updating, renumber your moved project rules `CH-P01`, `CH-P02`, … and update any citations of them.**
- **`--doctor`** has a new **Hygiene rule ids** WARN section (`agentteams.hygiene_rules`). It names the file and both
  lines of a repeated `### CH-…` heading, and the line of any project rule that uses a framework-range id. A team
  dir symlinked outside the project is skipped. `--check` does not report these yet; that is deferred.
- Tests: rule ids are checked for uniqueness as a list (a repeat fails), and every catalogue rule must appear in the
  agent's rule table (previously only CH-26 to CH-28 were checked). Stale "CH-21+ are project rules" text is fixed
  in the orchestrator, Unix-mapping and feature-inventory pages.

### changed (`parallel_plan` schedules only the remaining steps; the steps-CSV contract is checked)

- **Behaviour change.** `python -m agentteams.parallel_plan` now schedules only the remaining steps, as Workflows
  0A and 10 always said. `--all` restores the old schedule, and `compute_waves` itself is unchanged
  (IM evaluation item 09, G-05-5).
  - A `done` (or legacy `completed`) row is dropped and satisfies its dependents.
  - A `blocked` or `in_progress` row is held: it is not scheduled (a running step is never dispatched twice),
    and neither is any step that depends on one, directly or transitively. Each held and waiting step is reported
    in `warnings`. A blocked operator handoff step is listed as held until its handoff reports `ok`.
  - A row with an unknown status is scheduled as pending and reported.
  - A CSV with no `step` column now gives an `Error:` line and exit 1 instead of a traceback.
- **New `plan_steps.validate()` and `python -m agentteams.plan_steps --check`** (G-05-1).
  - It checks the Rule 9 columns, the status vocabulary (`pending|in_progress|done|blocked`, with `completed`
    accepted without a warning as the legacy synonym of `done`; compared case-insensitively), the `depends_on` ids
    and empty footprints.
  - Warn-first: only a file with no `step` (or legacy `step_id`) column is an error. All 699 steps CSVs in
    agentteams' own local plans give warnings only.
  - Workflow 11 Part A runs it, and its step 1 now lists every row that is not done (`in_progress` and unknown
    values included). The `available_workflows` fence is now v=13.
- **`session_scan` (Final Check Part B)** treats every status but `done`/`completed` as open. An `in_progress` row
  no longer disappears, and an unknown value is listed as `not a Rule 9 status`.
- **The `todo-from-plan` skill** (`plan_steps_todo`) reads the Rule 9 runtime schema (`step,action,…`), with the
  11-column form as a fallback. It used to reject every Rule 9 CSV (G-05-4).
- **Deferred.** Adding steps CSVs to `--verify-integrity`: they are local, gitignored and often legacy, so a
  warn-first validator there would only add noise. `--check` and Part A cover it.

### fixed (bridged Claude teams get the model defaults too)

- **The gap.** On a copilot-vscode-canonical project, `.claude/agents/` holds bridge stubs, and the bridge rewrote them
  without a `model:`, so the Claude adapter's new defaults never reached them, and a `model:` added by hand was
  wiped whenever the stubs were re-emitted.
- **Now** every re-emitted stub carries a `model:`. A re-emitted stub keeps the readable model its existing stub
  declares (`inherit`, `fable`, `sonnet`, …); a stub with none, or one Claude cannot read, gets the default:
  `claude-fable-5-2` for the orchestrator, `opus` for every other stub, the parametric workstream expert included.
  The bridge lists every stub that received a default in a notice. Native (non-stub) agent bodies are untouched.
- **When stubs are re-emitted.** Only a `--bridge-merge` that passes the `bridge:copilot-vscode-to-claude:subagents`
  host feature rewrites `.claude/agents/` stubs. `researchteam update` and its autosync do not pass it, so their
  existing stubs keep what they have (a `model:` added by hand included) and gain no default from an update. Add the
  line once (infrastructureManagement's `scripts/operator/65-adopt-claude-model-lines.py`); a later re-emit keeps it.

### fixed (sandbox: the exception registry and the carve-out high-water mark are protected; carve-outs count in the exception cap)

- **Before**, a sandboxed agent could rewrite two Rule 15 files in its team's `references/`:
  - `exception-registry.json`, which sets its own aggregate cap (`cap.max_active_relaxing`);
  - `carveout-high-water.json`, which stops an older carve-out registry being restored.

  The cap was also counted one way: carve-outs counted exceptions when they rendered, but minting an exception and
  `--audit-exceptions` ignored active carve-outs.
- **Now** both files are governed control-plane files, like the approver and manager rosters:
  - protected by Claude `permissions.deny`, the Goose Seatbelt profile, the sibling-team rules and `confine-run.sh`;
  - stubbed write-if-absent (the empty registry, and `{"sequence": 0}`). The cap, audit and high-water readers
    treat a stub exactly as a missing file. One check does not: a carve-out registry whose pinned team had no
    exception registry was refused (`no-exception-registry`); with the stub it passes the check at the default cap;
  - in the launcher they are protect-if-present, so a team rendered before this change still launches. Its next
    `--update` writes the stubs, which the sandbox then protects. A file already there is kept, including one a
    confined process created before then (known limitation);
- **The exception registry is a trust root:** governance stem `exception-registry-json` (and `carveout-high-water`
  for the mark) and a handoff trust-root token. A decision row or handoff naming it is refused like one naming a
  roster.
- **`--audit-exceptions` notes a non-default cap.** In a team rendered before this change, a confined process could
  have created the registry with a raised cap, which the stub writer keeps; the note asks you to confirm it (known
  limitation).
- **The cap now counts carve-outs both ways.** `assert_within_aggregate_cap` and `--audit-exceptions` count the
  active carve-outs pinned to the same team dir (`carveout_checks.active_carveouts_for`), signed or not, valid or
  not. An unreadable carve-out registry refuses minting and is reported by the audit. A draft (unsigned) registry
  therefore already takes cap room, and a sandboxed agent that can write `.agentteams/` can block minting (known
  limitation).
- **Launcher re-pin.** `confine-run.sh` changed for the first time since 2026-10-14, so its sha256 is now
  `e22910653d00…`. Consumers that pin it (baseAgent's parity test) re-pin when they take this version; the lineage
  entry is `security: true`.

### fixed (backups: legacy `.md` stubs in a bridge runtime dir no longer load as live agents)

- **The bug.** Claude Code loads every `*.md` under `.claude/agents/`, dot-directories included. Backups made before
  2026-10-12 kept loadable names. `neutralize_legacy_backups` renamed them only inside `backup_output_dir` for the
  directory being backed up, and a Copilot-primary repo with a Claude bridge never backs up `.claude/agents/`. So an
  old stub with no `tools:` line kept loading with every tool (IM evaluation item 01, G-14-1; the VK finding,
  19 repos).
- **The fix.** Every `backup_output_dir` call now also neutralizes every agent-runtime dir of the same project
  (`.claude/agents`, `.goose/recipes`, `.codex/agents`, `.grok/agents`) through
  `backup.neutralize_runtime_backups`.
  - **When it runs:** whenever a backup is actually taken, on any `--bridge-merge`/`--bridge-refresh` with existing
    target files, `--update --merge`/`--overwrite`, and fleet runs through those. The same goes for the other
    callers: adopt-only, adopt-merge, the decision-log migration, the roster prune and stale-agent removal.
  - **When it doesn't:** on a dry run, with `--no-backup`, or on a run that takes no backup.
  - **Safety.** Files are renamed to `*.agentteams-bak`, never deleted, and each manifest's `backup_path` is
    rewritten. A runtime dir or backup root that resolves outside the project is skipped. Each renamed path is
    printed.
- **Reporting.** `--doctor` (new "Backup stubs" section) and `--check` WARN on any backed-up agent file that is
  still loadable. They warn first, per the item's rollback note, rather than fail.
- **Deferred.** The fleet run has no finding of its own (`fleet.py` is at the size ceiling). It reaches the rename
  through `--update`, and `--doctor` reports.
- **Grok.** `.grok/agents` is included as a precaution. Grok Build loads `.grok/agents/*.md`; whether it walks
  dot-subdirectories is unmeasured, and the rename never deletes.
- **Dry run.** `backup_output_dir(dry_run=True)` no longer renames anything, its own dir included.

### fixed (`--check-wiring`: the gate hook and `permissions.deny` must be merged, not only the sandbox block)

- **The bug.** `--check-wiring` compared only the Claude `sandbox` block. A `.claude/settings.json` holding that
  block alone printed "OK: sandbox confinement is merged" and exited 0, with no `PreToolUse` gate and no
  `permissions.deny`. Grok's check looked only for the presence of `[permission]` and the profile (IM evaluation
  item 03, G-22-1).
- **Claude, what it checks now.**
  - A `PreToolUse` hook of `type: command` whose command is exactly the emitted gate command (no added
    `|| true`), with a matcher that covers every gate tool. Matchers are read as regexes; one that does not
    compile, or is not a string, covers nothing.
  - The gate is always required, even if the emitted example leaves it out.
  - Every emitted `permissions.deny` rule, the `Read(...)` key denies included.
  - `disableAllHooks: true` fails the check.
  - `settings.local.json` is read too.
- **Grok, what it checks now.**
  - The managed `[permission]` block must hold every emitted deny rule.
  - The advisory gate files (`agentteams-gate.json`, the shim, `constitutional-gate.py`) must exist, and the JSON
    must still run the shim. Grok hooks fail open, so this confirms a declared control.
- **Upgrade note.** A confined (boundary-requested) team that merged only the sandbox block, or whose deny rules
  or gate drifted, now exits non-zero. That is deliberate: those teams were wrongly reported OK, and failing them
  is the point of the fix. It departs from the item's warn-first rollback note, which is aimed at teams that
  could break.
- **No boundary requested** (cooperative, or switched off after having one): a missing gate or deny rule is a
  WARNING and the exit stays 0. A follow-up is proposed to make that fail in the next release.
- **Other changes.**
  - Live values are never echoed.
  - The Claude check moved from `frameworks/claude.py` to `frameworks/_claude_wiring_check.py`.
    `claude._verify_emitted_sandbox_merged` stays as an alias.
  - The `--help` text and the man page are updated.

### added (governance logs: `repair`, an operator-approved, backed-up fix for malformed rows)

- `python -m agentteams.governance_logs repair LOG` previews a fix for rows whose field count differs from the
  header, and writes nothing. Since item 06 the security gate refuses every decision in such a decisions log.
- **What it proposes.** It re-joins fragments of the one shape seen in the field: an unquoted comma in prose,
  where each fragment starts with a space. It does so only when the fragment lands in a free-text column, the
  cells before it are unchanged, no decision column (`decision`, `action_reviewed`, `status`, `verdict`, `scope`)
  would move, and no fragment is a verdict word. Everything else is listed for a hand fix, as are open-quote
  and swallowed-row problems.
- **`--apply DIGEST`.** It writes only the exact preview, after the operator retypes the digest on an
  interactive terminal. That is a speed-bump, not a boundary. What makes any repair harmless is that the decision cells (`decision`/`action_reviewed`, `status`/`verdict`, `scope`) stay byte-identical, and `conditions_verified` keeps its original text as a prefix (a re-join only appends `,<fragment>` to it), so its leading `verified`/`pending` token never changes.
  - It writes a `LOG.bak-<timestamp>` backup first.
  - It rewrites the log in place under its lock (write, then truncate, then a full flush), so a concurrent append
    is not lost.
  - The gate's decisions-log reader now takes a shared lock, so it never reads a log mid-repair. Only
    `LOG_NAMES` files are repaired.
  - It re-checks the result and restores the original bytes on failure.
- **Refused:** signed, chained or digested logs (`signature`, `sig_scheme`, `key_id`, `derives_from`,
  `prev_digest`, `text_digest`).
- **Reviews.** @security first HALTed the apply path. Its re-review gave a CONDITIONAL PASS (C1 to C4), and
  every condition is met here. A row like
  `act-x, HALT,PASS,…` could have become a PASS; a concurrent append could have been lost; any caller could
  approve; whitespace in the header slipped past the refusals; and the line spans were inconsistent.
- **Today's real cases.**
  - agentteams' `security-decisions.log.csv`: records 710, 713 and 772 get proposals.
  - infrastructureManagement: of its 8 rows, only remediation-log record 1 gets one. The other 7 (an extra path
    column, and a split with no space) need hand fixes.
- Operator decision, 2026-11-11. The release of items 00 and 06 waits until `governance_logs check` passes.

### added (carve-out registry: operator-signed, workspace-scoped carve-outs)

- **`.agentteams/carveouts.json`**, read by the new `agentteams.carveouts` module. An operator declares which rule
  clauses don't refuse one bounded activity, in an exact list of workspaces (`repo:<owner>/<name>`, `team:<slug>`),
  until a date. The operator signs the registry (**`--sign-carveouts`**, Ed25519, the `--sign-decision` preflight), and
  it must be committed byte for byte; unsigned, it renders nothing. Machine-checked, and refused when broken:
  - `added` is not in the future, and `expires` is required and at most 90 days after it. A lapsed entry stops binding
    and leaves every copy;
  - the cap defaults to 1 active entry, with a ceiling of 3, and counts against the Rule 15 exception-registry cap;
  - lineage in the signed, pinned decision log must carry no unretracted HALT;
  - no rendered string names C-1..C-5 or a HALT (after NFKC folding), and no relaxed clause names the mechanism,
    lineage, the cap, sunset or expiry;
  - an entry never grants a capability or clears a destructive action, and no target or rendered string names a
    trust root (keys, integrity manifest, decisions log, approvers, privilege and signing markers, rosters,
    management-authority, directive ledger, waivers, constitution files, registries);
  - a whole rule is never lifted, and of the constraint-relaxing rule only (b), by number (refused when the
    constitution doesn't number it); strings other than `text` are ASCII, with no invisible format characters;
  - `decision_log` must be a generated team directory (with its build log, so the sandbox protects its key store);
    `sequence` must rise on every re-sign, checked against the last 500 commits of full history (shallow clones refused) and a high-water
    mark; a HALT on `carveout:<id>` stops it; a refused registry's blocks are removed.
- The registry is a trust root (`carveouts-json` / `carve-outs-json` governance stems; a handoff trust-root token), and the module
  is integrity-pinned.
- **`--sync-carveouts`** renders the binding entries into every enabled entry file's Project-Specific Rules region as a
  hash-stamped block, after every generate and `--update` too (it survives `--update --merge`; a hand-edited block is
  refused). **`--verify-carveouts`** reports
  every problem and every drifted copy.
- **`--check-clearance SCOPE --clearance-file PATH`**: a read-only check that a verified @security PASS exists for
  `SCOPE` bound to the file's sha256, with no HALT on `SCOPE`. Operator scripts no longer hand-roll that gate.
- Motivation: the manager-roster rollout's Rule 11(e) in infrastructureManagement (2026-11-08) had three hand-pasted
  copies that drifted, prose-only expiry and cap checks, and a sha-bound gate that took twelve review rounds.

### changed (Claude teams: the orchestrator runs on Fable 5.2, every other agent on Opus)

- **Before**, no generated `.claude/agents/*.md` file carried a `model:` key. Templates declare Copilot's list form
  (`model: ["Claude Opus 4.8 (copilot)"]`), which Claude Code cannot read, so the adapter dropped it. Every
  subagent then inherited the session model, and a Fable session spawned Fable subagents.
- **Now**, the Claude adapter writes `model: claude-fable-5-2` for the orchestrator (`orchestrator`,
  `bridge-orchestrator`) and `model: opus` for every other agent. Fable is pinned because the model picker offers
  Fable 5.2 and 5.1 side by side; Opus uses the alias, which follows the newest Opus. A template or CAI source that
  already sets a valid Claude model (`opus`, `claude-sonnet-5-5`, `opus[1m]`) keeps it. A source with no `model:` key at
  all, such as an imported Claude team, still inherits the session model.
- New teams get the defaults at once. **Existing teams do not change silently**: `model:` is a privileged
  capability key, so `--update --merge` reports each file's proposed `model:` line as a notice rather than writing
  it. To adopt, add the line yourself or run `--update --overwrite` with a `@security` clearance. Claude Code's
  built-in subagents (`Explore`, `general-purpose`, `Plan`) are not generated files and still inherit the session
  model; set `CLAUDE_CODE_SUBAGENT_MODEL=opus` to pin those too.
- **Claude model ids stay out of Copilot files.** Converting or importing (`--convert-from`, `--interop-from`) a
  Claude team to copilot-vscode or copilot-cli drops each agent's Claude `model:`, so the Copilot default model
  applies; an import says so in a notice. The decision is by source framework: a Copilot team's own model values,
  bare ids such as `gpt-5` included, are kept. A Copilot builder converted to Claude gets `model: opus`, and the
  Claude team-builder template now pins `model: opus` like every other non-orchestrator agent.

### fixed (merge: a capability grant beyond the template is reported even when it is no superset)

- **The bug.** `--update --merge` warned about a wider-than-template grant only when the disk set was a *strict
  superset* of the template's. A legacy read-only agent with `allowed-tools: Bash, Read, Write, Edit` is no
  superset of `Read, Grep, Glob`. The `allowed-tools` → `tools` rename then carried it across. The only notices
  were the rename ("value preserved") and a generic "capability declaration … set it to adopt" note. From then on, `@security` held an enforced Write and
  Bash grant (IM evaluation item 02, G-04-1).
- **A capability on disk that the template lacks is now reported** as `GRANTS MORE than the template`, with the
  extra tools listed.
  - **When:** whenever the file was edited since generation or has no baseline, and always after a key rename,
    because the old grant was never enforced and now is.
  - **Not reported:** an untouched file whose template moved keeps the generic capability proposal, since its
    grant came from an earlier render.
  - **Also reported now:** a capability value that cannot be parsed; a capability key only the file declares
    (`hooks`, `mcpServers`, `permissionMode`, `skills`, `memory`, `agents`, `capabilities`); and a
    `disallowedTools` deny list that is shorter than the template's.
  - **Where:** on the console, grant notices now print under their own heading instead of "fenced region(s)
    shrank".
  - **The notice** says what `--reconcile-front-matter` lists and that `--reconcile-apply` applies every
    divergence. The value is still never rewritten without consent.
- **The Claude team-builder template no longer declares the retired `allowed-tools:` key.** It uses the
  canonical `tools:` list, which the Claude adapter maps to `Read, Edit, Write, Grep, Glob, Bash` (the same
  grant). AUTHORING-GUIDE §6 now documents `tools:` and says what actually happens with no `tools:` block. The
  Claude adapter falls back to `Bash, Read, Write, Edit`, and every shipped template declares `tools:`. The
  bridge path writes no key and warns (G-04-2).
- **New `tests/test_read_only_roles_render.py`.** It renders the read-only roles (security, adversarial,
  code-hygiene, conflict-auditor, quality-auditor, technical-validator) on Copilot, Claude and Grok, and checks
  that none grants write or execute (G-04-8).
  - **Goose:** strict `xfail`. Its read-only recipes still get the builtin `developer` extension; that is IM
    item 14.
  - **Codex:** `sandbox_mode = "read-only"` is checked as a declaration only.
- **Integrity manifest.** `references/enforcement-integrity.json` re-pins `agentteams/front_matter_merge.py`.

### security (vulnscan remediation scripts: hardened git; repository config can no longer run code)

- The remediation scripts run unconfined, with the operator's credentials, in repositories whose git data a confined
  review agent may have written. Their git calls were plain `git`. A planted `core.fsmonitor`, hook,
  `remote.origin.uploadpack`, credential helper, `pager.<cmd>` or filter driver would have run outside the sandbox.
  New `scripts/vulnscan-remediation/vulnscan-git-lib.sh` (copied by `--install`) provides two wrappers:
  - `hgit` adds the executor's `_GIT_HARDENING` flags plus `log.showSignature=false` and
    `push.recurseSubmodules=no`, and sets `GIT_PAGER=cat`, `GIT_LFS_SKIP_SMUDGE=1` and `GIT_NO_REPLACE_OBJECTS=1`.
  - `hgit_net` handles fetch, ls-remote and push. It also pins git's own upload-pack/receive-pack, checks origin URLs
    the way the executor does, and offers only `gh auth git-credential`, and only to `https://github.com`.
- Before any command, a repository is refused when its own config sets a key that `-c` cannot neutralise:
  filter, lfs, gpg, http, url, include, credential and pager keys; `core.worktree`, `core.attributesFile` and
  `core.alternateRefs*`; or `remote.*.proxy` and `remote.*.vcs`.
  - The config is read with `-z`, so a value containing a newline is judged as a whole.
  - An exact allowlist keeps working repositories working: http transfer-size and timeout keys,
    `lfs.repositoryformatversion`, the repository's own LFS endpoint access mode, and git-lfs's stock
    `filter.lfs.*` values.
- `vulnscan-handoff-lib.sh`, `vulnscan-target-agents.sh` and `vulnscan-deploy.sh` use the wrappers.
  `vulnscan-deploy.sh` keeps raw git for its "not inside a work tree" safety check.
- @security HALT ×4 → PASS. New tests: `tests/test_vulnscan_git_lib.py`.

### fixed (security: a HALT written in the other log schema no longer vanishes; read-only auditors return their log rows)

- **The bug.** A HALT written in the 9-column form the `@security` template asked for, under the 6-column header
  that new teams are seeded with, was read into the wrong columns. The gate saw no HALT, and a later PASS in the
  header's own form cleared the action, a C-2 bypass (IM evaluation item 06, G-07-1).
- **The gate's decision-log reader now fails closed on width.** If any record's field count differs from the
  header's, the gate refuses every decision in that log and names the row. Malformed logs that used to be read
  with shifted columns are now refused. So is a log where an open quote has swallowed later rows. To repair one,
  rewrite each row in the columns of the log's own header (back the file up first), then confirm the fix with
  `python -m agentteams.governance_logs check`. This applies at once, with no warn-only release: a log the gate
  cannot read must not clear anything.
- **`@security` and `@conflict-auditor` no longer write the logs.** Both are read-only. They now end their reports
  with their rows in a `csv` block, written in the log's own header columns, and the orchestrator appends each row
  with the new `python -m agentteams.governance_logs append LOG --row-json …`. That command validates every row
  against the header. A `@security` verdict takes effect only once its row is appended. A clean conflict audit
  returns one `CLEAN` row (G-07-2, G-09-1, G-21-2).
- **The security template no longer says to "write new rows in the current 9-column form".** It now names both
  headers and says to write rows in the log's own one. The seeded header stays at 6 columns. The code writers
  adapt to whatever header exists, and the signed append writes legacy-led columns.
- **A HALT binds when `@security` returns it**, even if its append fails; a refused HALT append goes to the operator.
  Only a PASS or CONDITIONAL PASS waits for its row. A CONDITIONAL PASS is completed by a new PASS row, never by
  editing the old row in place.
- **`append` refuses a decision row with no action id or no verdict**, and refuses a row that would break a
  chained decisions log's hash chain (use `agentteams --sign-decision` there). The gate also refuses a header that names a
  column twice.
- **`conflict-log.csv` is now seeded** with the auditor's columns, next to the other logs (G-09-2). `{CONFLICT_LOG_PATH}`
  now names the team's own `references/` dir on every surface: for example `.claude/agents/references/conflict-log.csv`
  on Claude. It used to be the Copilot literal `.github/agents/references/conflict-log.csv`, where nothing was
  seeded and every append was refused. A clean conflict audit's `CLEAN` row is `closed`, so it never waits on
  `@conflict-resolution`.
- **Fence versions:** `security_rules_invariant` v=22, `security_verdict_contract` v=2; in the conflict auditor,
  `invariant_core` v=2, `rules` v=2 and a new `conflict_log_format` fence; in the orchestrator, `available_workflows`
  v=12.
- **Integrity manifest.** `references/enforcement-integrity.json` re-pins `agentteams/cli/decision_log.py`.

### added (plans: order items by expected net benefit — `plan_priority`)

- New `python -m agentteams.plan_priority` (`agentteams/plan_priority.py`, stdlib-only, compute-only).
  - **Ratings and score.** It rates each plan or metaplan item for severity, breadth and cost (1–5), plus an
    optional confidence (0.25–1.0). Net benefit is `p·S·B − cost_points(C)`, with cost points 1/2/4/8/16.
  - **Order.** Items are ordered by band (`do-now` ≥ 10, `next` ≥ 4, `later` ≥ 0, `reconsider`). An S=5 safety
    floor puts a severe item at the head of `next`. Operator-only pins (`operator:<date>:<reason>`) go first.
  - **Dependencies.** It never reorders across a `depends_on` or implicit read-after-write edge. Priority
    inheritance keeps a cheap prerequisite from starving.
  - **Validation.** Bad ratings exit 2 with every bad row listed. `--require` also rejects unrated rows, empty
    rationales (including a rated CSV with no `rationale_*` columns) and stale computed columns. `--json` emits
    `{plan, items, pins, warnings, errors}`.
- `python -m agentteams.parallel_plan --priority` lists wave members in rank order and breaks write-write
  conflicts by rank instead of CSV order. This can change which items share a wave. The default schedule is
  unchanged. `compute_waves` gains an optional `priority=` map, and the footprint-edge derivation is now the
  public `footprint_edges()`.
- **Templates.**
  - The plan rule (instructions Rule 9, orchestrator Rule 10) gains the prioritization clause, as an extension
    with no renumbering.
  - Workflow 0C steps 1, 3 and 6 rate, compute and dispatch by rank. Workflow 10 step 2a reports open plans by
    net benefit.
  - The `available_workflows` fence is now v=11.
  - New always-emitted `references/net-benefit-prioritization.reference.md`, which holds the rubric, the rating
    governance (author proposes, `@adversarial` recommends, the orchestrator applies, then ratings and edges freeze)
    and a user-editable project-anchors section.
- **Not updated automatically on existing teams.** The rule lines sit outside every fence, so
  `--update --merge` does not rewrite them on an existing team. Rolling them out to existing teams is a
  separate, reviewed step.
- Requested by the operator via infrastructuremanagement-59 (2026-11-10).

### fixed (server kit: a provider mirror signed by the distro archive keyring is the distro archive)

- L1 graded every package from a provider mirror upstream, because only canonical archive hostnames counted as the
  distro. On jlc-prod (Ubuntu 24.04 on DigitalOcean, `mirrors.digitalocean.com`) this left 26 PyPI findings open
  that Ubuntu had already fixed, such as pyasn1 after `0.4.8-4ubuntu0.4`. That error was on the safe side.
  Operator ruling (2026-11-10): trust the signing key, never a hostname. A mirror (URI and suite) now counts as the
  distro archive only when every enabled apt entry for it pins `Signed-By` to the distro's own archive keyring,
  and that keyring is the keyring package's regular, root-owned, not group- or world-writable file. Anything else
  is still judged upstream. Each accepted mirror prints an `INFO apt mirror ...` line. Reported by
  infrastructuremanagement-fe (T10).

### fixed (docs: Grok `tools:` is the exact limit for built-in tools only, not for MCP servers)

- A live check (Grok Build 1.0.52, 2026-11-10) found that a generated Grok custom agent run with `grok --agent`
  reaches every MCP server in the project and user Grok config through Grok's always-on `search_tool`/`use_tool`
  meta-tools: `mcpInheritance: none` limits only what a subagent inherits, and `--agent` makes the agent the
  top-level session. The README, STABILITY, CLI reference, framework and Grok-config API references, the Grok
  privileges page, the Grok `wasm_wiring` row and the module docstrings now say so; the claims that `tools:` is the
  exact limit now cover built-in tools only. No emitted file changes. Today the only MCP servers agentteams puts
  in `.grok/config.toml` come from `grok:mcp` wiring or the operator-merged compute-only `agentteams_wasm`
  example. A real per-agent MCP limit is open (remediation row 693).

### security (fleet release locks: fail closed, visible lifts; @security row 692)

- A `toolchain.lock` that cannot be trusted now counts as a lock: one that is a directory, a dangling or looping
  symlink, unreadable, not UTF-8, or has a non-comment line without `=`. A `.git` marks a repository toplevel only
  as a directory or a `gitdir:` file, so an empty planted `.git` can no longer cut the lock search short.
- Each workspace that `--fleet-ignore-locks` lifts gets a `REVIEW` row with target `(lock-lifted)`, naming the
  pattern and the lock file. OK-only auto-commit therefore never takes it.
- The constitutional gate template asks the operator before any command carrying `--fleet-ignore-locks`, or any
  prefix of it down to `--fleet-i`, or the `fleet_ignore_locks` API argument.
- `agentteams/_fleet_locks.py` is pinned in `integrity.ENFORCEMENT_MODULES`, and the manifest is re-recorded.

### added (fleet: `--fleet-skip-parent`)

- **`--fleet-skip-parent`** leaves the fleet DIR's own workspace alone when DIR is itself a workspace: it gets a
  `SKIP` row with target `(parent-skipped)`, and workspaces below DIR still run. `--fleet-exclude` never matches DIR itself, so without
  this flag a single `--fleet ~/githubrepositories` run renders the root folder's own team. That folder is
  non-git, so it has no snapshot rollback. Opt-in; the default is unchanged.

### changed (fleet: release-locked repositories are skipped; new `--fleet-exclude`)

- **`--fleet` no longer renders a release-locked workspace.** On 2026-11-09 the weekly fleet re-rendered
  repositories whose `toolchain.lock` pins agentteams (`agentteams=<repo>@<commit>`, `agentteams.tag=<tag>`) with a
  different build. That rolled researchteam's and mathAgents' pinned teams back. Such a workspace now gets a `SKIP`
  row with target `(release-locked)`, naming the pin and the lock file, before any snapshot or write. The governing
  lock is the nearest `toolchain.lock` naming agentteams, from the workspace up to its repository's git toplevel
  (even when the fleet parent is below it), so nested workspaces inherit it. A lock matching the running build
  still counts. `--fleet-ignore-locks GLOB` (repeatable; `'*'` for all) renders the workspaces of matching locked repositories anyway; the glob matches the repository holding the lock, not a workspace name. **Behaviour change:** a run that used to update a locked repository now skips it.
- **New `--fleet-exclude GLOB`** (repeatable): skip folders whose path relative to the fleet parent, or whose own
  name, matches. A matched folder is not descended into and gets a `SKIP` row with target `(excluded)`. This lets
  one root run replace the per-folder loops that operator scripts used for exclusion.

### added (Codex `codex:wasm-auto-approve`, gated as the sixth sandbox relaxation)

- New opt-in host feature `codex:wasm-auto-approve`: with WASM on, the shared `agentteams_wasm` table in
  `.codex/config.toml` gets `default_tools_approval_mode = "auto"`, so `codex exec` under `workspace-write` no
  longer stops at the approval prompt for `run_wasm` (compute-only). Operator-declared servers keep `prompt`,
  and without the token nothing changes. The first-party bound now requires exactly the mode the features
  select (`codex_mcp_emit.first_party_approval_mode`). Row 648 gap 4. The operator signed the decision to ship
  it on 2026-11-09 (Ed25519); that decision covers this repository only.
- Turning the token on is a constraint-relaxing effect, the sixth sandbox-relaxation kind `mcp-approval-auto`
  (action id `mcp-approval-auto:codex`; WP-C2). A governed workspace (`enforce_decision_signing`) needs its own
  operator Ed25519-signed decision for that action id: the render is refused until a PASS row with `scope` and
  `effect_relaxes` both exactly `mcp-approval-auto:codex` and a traceable `derives_from` is recorded; an HMAC-only
  row or an unretracted HALT refuses it. A cleared one is a standing exception (90-day sunset, bound to its
  decision row, under the aggregate cap), and dropping the token retires it. Ungoverned workspaces get a
  `SANDBOX RELAXATION` notice, as for the other kinds. The state is recorded in the build-log's
  `sandbox_exceptions` as `mcp_approval_auto: "on"`, written only when on, so existing records are unchanged and
  read as off; a missing, corrupt or symlinked build log also reads as off, so the render counts as new and needs
  the signed row. Known over-block (fails closed): in a team directory that alternates a Codex render with
  another framework's, the non-Codex render drops the key without retiring the exception, so the next Codex
  render asks for a fresh signed row. Free text that names auto-approval in any inflection (`auto-approv…`,
  `autoapprov…`) counts as naming a sandbox relaxation (directive denylist, effect classifier).

### fixed (Grok WASM example says where it is and is not write-protected, row 648 gap 1)

- The inert `.grok/mcp.agentteams-wasm.example.toml` header, and the Grok `wasm_wiring` row, now say that only the
  agentteams launcher (`.grok/confined-run.example.sh`, the default launcher mode) makes `.grok` read-only to a Grok
  session. In profile mode (`GROK_CONFINE_MODE=profile`) a session can edit the example and `.grok/config.toml`
  alike, so the operator should merge only from a fresh render, after a diff. No deny rule was added: Grok's
  sandbox profile cannot deny a write without denying the read, and protecting the example alone would leave
  `.grok/config.toml` exposed.

### fixed (the MCP server interpreter must not be swappable by another account)

- When agentteams writes the launch command for the `agentteams_runner` and `agentteams_wasm` MCP servers, it now
  skips a `python3` candidate whose resolved file, or that file's directory, is group- or world-writable or owned
  by anyone other than root or you, and uses the next one; if none qualifies, the error names why each was
  skipped. Typical installs are unaffected (`/usr/bin/python3` is root-owned; Homebrew's resolves to user-owned,
  non-group-writable files). Residue, documented: a user-owned interpreter is trusted as much as your account,
  and the symlink's own directory (`/opt/homebrew/bin`), intermediate links and ancestor directories are not
  checked; the audit and the launch check stay membership checks (remediation row 2026-11-09).
- `wasm_mcp.is_session_launch` (the exact bound for the shared `agentteams_wasm` table in Codex and Grok) also
  requires the `--pins-sha256` value to be 64 lowercase hex. The server already refused other values at start.

### added (`--branch-inventory` warns when a release merge would delete the integration branch)

- For an integration-model project, `--branch-inventory` (and the inventory under `--branch-post-merge` /
  `--branch-cleanup`) now checks the repository's "Automatically delete head branches" setting and the integration
  branch's protection through its existing read-only GitHub client. Auto-delete on with the branch unprotected
  adds a `WARNING:` note: merging the release PR would delete the branch, as it deleted this repository's `dev` on
  2026-11-07. A fact it cannot read gives a "could not check" note instead. The check changes no branch state,
  action, deletion plan or exit code (row 675 follow-up).

### fixed (sync hub backups and fence-less hubs, row 662)

- Every `.agentteams-backups` directory now ignores itself in git: the first backup writes a `.gitignore`
  (`*`) into it unless one exists. Hub backups under `.agentteams/canonical/agents/.agentteams-backups` no
  longer show as untracked in a committed hub whose `.gitignore` lacks the name. An existing `.gitignore`
  there is left alone, so removing or replacing it is how to commit backups.
- When a sync replaces a fence-less hub's instruction text with the pin's, it now backs up the hub's
  `team.cai.json` first (`agents/.agentteams-backups/<timestamp>/__external__/`, restorable with
  `--restore-backup`). Before, git history was the only copy.
- The fences agentteams builds by f-string, which the version-ceiling scan can't read, are now listed with
  their `v=` in a test, so a new site or a version bump fails until someone decides its ceiling. No merge
  behaviour changes.

### fixed (integration-branch teams are told to protect the integration branch)

- The generated `references/integration-branch.reference.md` (brief `git_workflow.branch_model: "integration"`) now
  states a setup prerequisite: the integration branch must be a protected branch (no deletion, no force push, no
  required checks or reviews). With GitHub's "Automatically delete head branches" on, merging a release PR deletes
  its head branch, the integration branch, unless it is protected; this repository lost `dev` that way on
  2026-11-07 (release #398). The reference gives the `gh api` checks, a minimal protection rule, and how to
  recreate a deleted branch. Existing teams pick it up on the next `agentteams --update --merge` (same fence, `v=1`).

### fixed (Codex first-party `agentteams_wasm` table: exact bound, row 659)

- `codex_mcp_emit`'s `first_party_tables` hook now admits the shared `agentteams_wasm` table only when its
  `command` is one of `runner_mcp.SYSTEM_PYTHONS` and its `args` are exactly a compute-only `--agent _session`
  launch, rebuilt element for element (`wasm_mcp.is_session_launch`, moved from `grok_config_emit` and now used by
  both). Before, it checked a six-element prefix plus literal `--read`/`--scratch` membership and ignored
  `command`, so `--read=/`, an argparse prefix (`--rea`), `--scratch=…` or a trailing second `--agent` passed. Only
  direct API callers could reach it; the CLI always passes the canonical table. Grok's `keep_if_exact` is unchanged.

### changed (operator signing finds its own key)

- `--sign-decision`, `--sign-grant`, `--sign-mcp-direct-grant` and `vulnscan grant sign` no longer need
  `AGENTTEAMS_DECISION_ED25519_KEYFILE` when the key sits where `provision-operator-signing-key.sh` puts it:
  with the variable unset, the signer uses `~/.config/agentteams/keys/decision-signing-<key_id>.pem` for the
  spec's `key_id` and prints that path (never the key) before the confirm gate. A set variable still wins. If
  neither exists, the error names both. Signing steps and handoff scripts can drop the key argument, and the
  variable no longer has to be exported into a shell that might also launch an agent, where sandboxed commands
  would inherit it. The confirm gate, the install-location gate, the integrity pin and the sandbox read-deny on
  the key directory are unchanged. HMAC keys (`AGENTTEAMS_*_SIGNING_KEY`) are not resolved automatically yet.
- Docs, `--help` text, the man page, the grant refusal messages and `provision-operator-signing-key.sh`'s printed
  commands now say the key is found from `key_id`, and the signing examples name no key. The error for a missing
  key says why no default was tried when the `key_id` is absent or cannot name a file.

### fixed (Linux confinement on Ubuntu 26 and with bwrap required, #262)

- **A process left running by a confined command fails the run again under bwrap.** bwrap's PID 1 exits with the
  command and the namespace teardown kills what is left, so the runner's check from outside raced the teardown and
  usually saw nothing (Ubuntu 26, and Ubuntu 24.04 once the tests really ran). A shim inside the sandbox now counts
  the namespace's processes after the command exits, before teardown, and reports on a pipe the command cannot
  write to; a missing report counts as a survivor (except after a timeout, which
  kills the shim too). Nothing ever escaped: this restores the failure signal.
- The kernel-refusal test matches the errno (EPERM or EROFS), and the coreutils lookup test accepts Rust coreutils.
- CI installs and probes bubblewrap on the Ubuntu test rows and sets `AGENTTEAMS_REQUIRE_BWRAP=1`, so a missing
  bwrap fails the run instead of silently skipping every live confinement test. A non-required `ubuntu-26.04` job
  records the runner, bwrap and coreutils versions and fails if the survivor test does not run.

### fixed (WASM installer retries transient HTTP errors)

- `--wasm-install` and `--wasm-pin-update` (`wasm_runtime.download`) now retry HTTP 408, 429, 500, 502, 503 and
  504 within the existing 3-attempt budget instead of failing on the first one, and wait between attempts (2 s,
  then 4 s; a numeric `Retry-After` is honoured, capped at 30 s). Network errors and timeouts get the same delay.
  Any other HTTP error (404, 403, …) still fails at once, URL, redirect and size refusals are never retried, and
  the exit code for a network failure is still 3. Motivation: a GitHub release-asset `HTTP 504` turned `main`'s
  post-merge `wasm-live` red twice on 2026-11-08.

### fixed (Codex write-policy fence is scoped to Codex, #249)

- The `codex_write_policy` fence Codex adds to a shared repo-root `AGENTS.md` (one Goose and Grok also load) now
  says, under its heading, that it applies to Codex sessions only and that Grok and Goose sessions ignore it.
  Before, a Grok session could read "Write Policy: You Are the Orchestrator" as its own policy and refuse writes
  or issue dispatches no runner serves. The heading is unchanged, and so is `v=1`: the next Codex render
  replaces the fence's content in place.
- `codex_write_policy` is now a framework-owned fence (`FRAMEWORK_OWNED_FENCE_IDS`, owner `codex`). An interop
  import strips it from Claude, Copilot, Grok and Goose instructions, so a crafted CAI can no longer plant a Codex
  write policy there; Codex's own import keeps it. The goose `AGENTS.md` co-owner carry-over is unchanged
  (@security CX-1 finding, operator ruling 2026-11-08).
- `--convert-from` now strips another framework's owned fences (`FRAMEWORK_OWNED_FENCE_IDS`) from the source
  instructions before rendering, as interop does: a `codex_write_policy` or goose bridge block in the source no longer
  reaches Claude's `CLAUDE.md` or Goose's `AGENTS.md` (or the Goose adapter's project-authority input). Each
  target keeps its own fences (@security AT-11 review, operator ruling 2026-11-08).

### fixed (vulnscan: a remediation PR behind its base is superseded, not claimed; operator decision 2026-11-04)

- `open-pr` no longer claims an earlier day's executor PR carrying the same change when that PR does not contain the base
  the fix was just re-staged on. Its checks tested an old base, and auto-merge pins a PR's head to the commit the executor
  pushed, so nothing may update it in place. `open-pr` opens a current PR instead, and `close-superseded` retires the old
  one. The operator-actions script now runs `close-superseded` after every newly opened PR (it had never run: no ledger row).
  `close-superseded` no longer counts the operator scripts' verdict relay comment (exactly that text, by the PR's own
  author) as a person's touch, so a reviewed PR can still be retired; any other comment or review still keeps it.

### vulnscan: changing hosts (server-apply, runtime-patch)

- **`server-apply HOST:LEVEL` is no longer reserved.** It applies one signed level to one signed host. The levels
  are `l2-security`, `l4-pins`, `py-venv` and `remove-path`. Only the operator runs it, with `vulnscan act`, which
  shows the dry-run plan and its sha256 and asks first. A spooled agent request for it is refused, and the MCP
  server never offers it. The executor's sequence: the `begun` row, a pre-audit, the plan, which must still have
  the confirmed digest, a pre-state `note` row (`dpkg -l` / `pip freeze` / the path), `run-host.sh --level L
  --apply --expect-digest D`, then a post-audit. `run-host.sh` and each level script compute the plan again on the
  host just before changing anything (exit 5 on a mismatch, nothing changed). The executor never passes
  `--reboot`, `--all-updates`, `--node-major`, `--allow-fresh` or `--restart-services`, and a level never runs L3 or
  L5. Exit 4 anywhere, the preview included, opens an escalation that blocks everything. Once the apply has
  started, any failure opens one that stops the host: a failed step, a failed health check (6: the pins or venv
  restored, 7: not restored), a partial apply, an incomplete or worse post-audit, a timeout, or output that is not
  UTF-8. `l2-security` always runs inside the signed restart window, with needrestart's apt hook suspended. `py-venv`
  never runs the app's interpreter as root. `act` needs a terminal; this is not an identity check.
- **`remove-path` only quarantines.** It writes a tarball, moves the path to
  `/var/backups/agentteams/quarantine/<name>-<time>/payload` and leaves a `RESTORE.manifest`. Emptying the
  quarantine is never automated. Each path must be signed exactly into the grant. Refused, again immediately before
  the move: symlinks and symlinked ancestors, any ancestor a non-root user could write, mount points (or a mounts
  table that cannot be read), a move across filesystems, and trust roots (`/usr/local/{bin,sbin,lib,etc,libexec}` and
  `/home/*/.config/agentteams` among them). Any earlier failed or unfinished attempt on the same path refuses too. The decision row `server-apply:remove-path:<host>:<path>` must be
  cleared with `conditions_verified=verified`; a suffixed id never counts. A `<name>.disabled-YYYYMMDD` tree also
  needs the fresh L1 audit's `SCOPE <path> disabled` line.
- **`runtime-patch FORMULA`** (vfr-d.D4) upgrades one signed Homebrew formula on this Mac. The formula must be
  from `homebrew/core`, upgraded within the same major, and installed from a bottle. The dry run must name only
  that formula. The latest scan must have flagged it, and the target version must be at least 14 days old (S-10). The
  installed version must be poured from a bottle. No sudo, no source build, no tap. The executor's own python, git,
  gh, openssh and gnupg, and the formulae they depend on, are refused.
- **v2 grants** (`grant_v2`, purpose tag `...-grant-v2`) are the only grants that cover the two ops. They sign:
  - the host×level pairs;
  - the restart units and the restart window (UTC);
  - the `apps.conf` sha256;
  - the major-allowed units;
  - the exact quarantine paths;
  - the runtimes;
  - the `ancestor` they re-issue.

  A grant naming `server-apply` holds server ops only. Its `max_uses` (at most 20) counts `server-apply` uses only,
  and a signed `max_read_uses` (at most 500) caps its audits and dry runs. `grant revoke` now archives the record in
  `<config>/vulnscan-grants-revoked/`. A re-issue's ancestor must be revoked and archived first, which is checked at
  every load as well. A revoked grant moved back is never honoured. `grant sign --check-only` validates a record
  before the revoke.
  `grant sign` takes `--level`, `--restart-unit`, `--restart-window`, `--apps-conf-sha256`, `--major-allowed`,
  `--remove-path`, `--runtime`, `--ancestor`, `--max-read-uses` and `--check-only`. `merge` stays reserved.

### added (vulnscan: repository levers C2, C4, D3, D6; @security design review 2026-11-02)

- **vfr-c.C2: `stage-major` keeps an off-registry entry byte for byte.** `stage-major` used to refuse any base with an
  off-registry source (`stage-major-offregistry-base`), so portal (SheetJS `xlsx` from `cdn.sheetjs.com`) never got a
  major upgrade. New `agentteams.vulnscan.npm_kept`: before `npm install` an off-registry entry passes only as a
  top-level `https` entry with a `sha512` integrity that `package.json` names by that exact URL; after it, every
  off-registry entry must be byte-identical (version, resolved, integrity, dependencies, every field) and none may
  be added, moved or removed, or nothing is staged. npm stays `--package-lock-only --ignore-scripts`, in the tools
  container, with registry-only egress.
- **vfr-c.C4: a stale `reject` needs you.** New `agentteams.vulnscan.handoff_stale`: a `reject` on an unchanged fix
  digest for 14 days (a `handoff-reject-clock` ledger row) becomes a *Needs you* line in the summary and in
  `handoff status`. A reject in between other verdicts never restarts the 14 days. Nothing re-asks the orchestrator.
  Only a person's answer (`handoff answer --repo PATH --answer
  keep-rejected|ask-again`, interactive, a `handoff-answer` ledger row) or a new digest clears it; an answer
  authorizes nothing.
- **vfr-d.D3: `stage-cargo`.** A new grantable op (Rule 15; a grant must name it, `stage-fix` never implies it) runs
  in-major `cargo update -p <crate>@<ver> --precise <fix>` (new `agentteams.vulnscan.cargo_fix`). The target is the
  smallest advisory-named fixed version in the installed caret line that passes the S-10 search (OSV on the exact
  release), never a yanked one (the sparse index is read first, inside the container; unreadable refuses). crates.io
  only (git or alternate-registry packages refuse), on a scratch copy with only `Cargo.toml`
  files, the lockfile and empty `.rs` stubs, in the tools container (cargo egress `index.crates.io:443`); only
  `Cargo.lock` comes back, and only the planned packages' `version`/`checksum` lines may change (no new
  `[[package]]`, `Cargo.toml` unchanged). The fix plan marks such rows `stage-cargo`. The tools image gains
  Debian's `cargo` (rebuild it); its build fails below cargo 1.78 (Cargo.lock v4: use a trixie-based
  `PYTHON_IMAGE`).
- **vfr-d D6: a writer's open PR holds its packages back.** New `agentteams.vulnscan.writer_prs`: a same-repository
  PR by an author with live write permission (collaborator-permission API) holds a row's package when its diff
  (parsed as data, capped at `MAX_NAMES` names and `MAX_DIFF_BYTES`) moves it in the same file to the fixed
  version or later, until the Rule S-VM deadline (24 h critical, 7 days high or unscored, 30 days moderate or low,
  from the package's first `writer-hold` ledger row in the repository: a new PR never renews it). The plan says "held by #N" with the expiry; any gh failure holds nothing.
  `fix._leave_to_prs` moved to `writer_prs.leave_to_prs`; the unused `open_prs.staging_claims` is gone
  (`writer_prs.staging_claims` replaces it).

### fix (whole-body migration: heading variants no longer duplicate, and `--shrink-allow` can release the split)

- **A legacy `content` fence whose section headings differ from the template's only in case or punctuation now
  migrates cleanly.** `## Disposition Prompt (end-of-task)` and `## Disposition prompt (end of task)` are one section.
  Before, the old copy was treated as a section the template lacks and carried out of the fence, beside the
  template's fenced copy. On agentteams' own pr-manager that left a stale disposition table ("Commit + push to
  main"). With a backup dir the old copy now goes to the `.lost` sidecar and is named in the notice, exactly as an
  exact-heading match always did. Headings that differ in level or in words are unchanged.
- **`--shrink-policy=halt` no longer pins a layout split with no way past it.** The migration notice now prints its
  content-bound entry (`--shrink-allow FILE:content@<digest>`), and that entry releases it while the on-disk body
  still hashes to the reviewed digest.

### fix (a grok:mcp render no longer strips the merged `agentteams_wasm` table; WASM follow-up row wasm-hosts, gap 2)

- **The operator's merged `[mcp_servers.agentteams_wasm]` now survives a `grok:mcp` render**, if it equals that
  render's `.grok/mcp.agentteams-wasm.example.toml` table exactly. Before, any render where `grok:mcp` wired a server
  stripped it, so `run_wasm` disappeared until the operator merged it again. Grok stays `example-only`: agentteams
  still never writes this table, it only stops deleting an exact copy. The comparison uses the table this render
  computes, not the example on disk, which Grok does not write-protect. A copy that differs (a widened grant, an extra
  key, another header spelling, or WASM off) is still replaced and reported.
- **The CLI warning for a replaced `agentteams_wasm` now gives the right remedy:** check the example against a fresh
  render and merge it again. It used to say "add them to `mcp_servers[]`", which a schema-valid server id cannot do
  for this table. Other replaced tables keep the old message.
- `emit_grok_config` takes `keep_if_exact`, bounded to the compute-only `agentteams_wasm` table and refusing anything
  else with `ValueError`. `_wasm_wiring.grok_kept_tables` supplies it. `strip_unmanaged_mcp_tables` takes `keep`.
  Supersedes the "replaces the merged table" sentence in the F3 entry below.

### tests (the nested network-deny and credential-deny WASM tests run under bwrap too; WASM follow-up, bwrap deny-test row)

- `test_nested_network_denied` and `test_nested_credential_store_unreadable` now have a bwrap branch next to the
  Seatbelt one. Each builds the same `bwrap_argv` that a nested run uses, and checks a control first: the host's
  loopback listener is reachable without `--unshare-net` and unreachable with it, and a credential directory
  (`~/.ssh`) and file (`~/.netrc`) in a temporary `HOME` are readable unhidden and unreadable with `NEST_DENY_READS`.
  Their `SANDBOX_ALLOW["bwrap"]` entries are gone, so the `wasm-live` skip guard fails if either skips. The Linux
  claim now covers R5 deny_reads and network deny, not only nesting. Supersedes the F2 entry's "Seatbelt-only"
  note below.

### changed (live WASM CI jobs now block merges; WASM follow-up rows wasm-live-job-required, macos-seatbelt-job-required)

- **`wasm-live` (Linux, bwrap) and `macos-seatbelt` are no longer advisory.** Both drop `continue-on-error`, so a
  failing live WASM test, an unexpected skip, or a goose Seatbelt failure now fails the CI run. Both were green on
  #367, #381 and the last two `main` runs. Both are required status checks in branch protection (set 2026-11-05);
  `macos-seatbelt` is skipped on a branch push and runs on PRs, tags and manual dispatch.
  Supersedes the F2 entry's "advisory" wording below.
- **Test fix:** `test_the_unix_listener_admits_only_the_allowed_uid` raced on macOS. When the gateway closed a refused
  connection before the client's write, `sendall` raised `BrokenPipeError`. That case is now treated as a refusal,
  like `ConnectionResetError`.

### feat (opt-in integration-branch model, to cut GitHub Actions cost)

- **New brief block `git_workflow`** (`branch_model`: `"trunk"` default | `"integration"`; `integration_branch`,
  default `dev`; `release_cadence`). Under `"integration"`, feature branches merge locally into the integration
  branch behind a local gate. The default branch advances only through a release PR (merged with a merge commit,
  never squashed) or a hotfix PR, so cloud CI and deploys run once per release instead of once per feature.
- **What an integration team gets:** `references/integration-branch.reference.md`, plus integration rows in the
  merge-strategy matrix, `@git-operations` (a `Local gate` output-contract line; rule 7 reports
  `N/A — integration branch`), `@pr-manager` (two disposition choices: merge locally into the integration branch,
  or open the release PR) and the branch-lifecycle state table. The rows are `\n`-prefixed placeholders at line
  ends (`agentteams/branch_model.py`), so **a trunk team renders byte-identically**. The team-builder intake asks
  the question.
- **Branch tools:** `--branch-inventory` / `--branch-post-merge` / `--branch-cleanup` take `--integration-branch`
  (default: the brief's). Two new states: `integration` (never deleted) and `integrated` (merged only into the
  integration branch, kept until a release). Without them, a release merge would make the integration branch an
  ancestor of the default branch, and the tools would propose deleting it. The plan digest is unchanged.
- **Vulnscan:** fix PRs target the integration branch when `vulnerability_scanning.base_branch` is unset.
- **Every team's merge reference gains a CI Cost Checklist** (trigger filters, PR-only cancel-in-progress, expensive
  runners, paths filters, `[skip ci]`, schedules, batching).
- **This repository opts in** (`dev`, milestone releases; `docs_src/release-and-branching.md`,
  `references/git-procedures.md` §G). `ci.yml` PR runs are filtered to `main`, `dev` (invited contributors' fork
  PRs and automation PRs such as vulnscan fixes) and `release/**`. A new push to a PR cancels that PR's superseded run. macOS jobs run on PRs, tags and
  dispatch, not again on the merge push. `tests/test_branch_model.py` pins that no `push` trigger matches `dev`.

### fix (pinned sync: low-severity follow-ups)

- **A pin with no agents directory is refused by name.** `--sync-init --pin agents-md` with no `.agents`, and
  `--sync` after the pin's directory was deleted, gave a `FileNotFoundError` traceback. Both now refuse
  before writing and say how to recover.
- **A dry `--sync` reports what a real one does.** It reloaded the unchanged hub for each framework, so the
  peers were checked, and the projection built, without the pin's changes: a removed agent's peer copies
  were missing from the report, and an added agent from the dry projection.
- **A peer can't block every sync with a fence no release writes.** A higher `v=` on such a fence counted
  as newer than the pin's, and `--sync` refused until the pin was "updated", which could never raise it. The
  pin's copy now wins for those fences.
- **A hub with no instruction fences refreshes from a fenced pin.** It could never be fence-merged, so it
  stayed stale and the peers' instruction files were never updated. It is replaced by the pin's file.
- **Goose's own fences stay in goose.** With goose as the pin, `goose_bridge_entry` reached `CLAUDE.md` and
  `copilot-instructions.md`. An explicit list of framework-owned fences (`grok_runtime`,
  `goose_bridge_entry`, `goose_bridge_hints`) is stripped from every other framework's instruction file.
- **A removed agent's every copy goes, and the hub's is backed up.** Only one of two same-slug files in a
  peer was deleted per pass, and the hub's deleted file had no backup. It now goes to
  `.agentteams/canonical/agents/.agentteams-backups`.

### fix (pinned sync: the roster follows the pin; sandbox denies see every team)

- **BEHAVIOUR CHANGE: `--sync` now carries the pin's roster.** An agent deleted from the pin came back on the
  next sync, and one added to the pin never reached the hub or the other frameworks. Now an added agent
  projects everywhere, and a deleted one leaves the hub and every framework once the deletion is confirmed:
  committed in a git-tracked pin directory, or deleted from every framework. Each framework's
  `.agentteams-backups` keeps its copy (newest 10). Any other deletion, including one git can't confirm, is
  logged and restored. A peer's own added agent stays in that peer and is proposed, and an agent a peer
  deletes is restored. `--sync` and `--sync-init` refuse a pin with no agents while the hub has some.
  `--sync-init` over an existing hub drops the hub agents the pin lacks but leaves other frameworks' files
  alone. See `docs_src/api-reference/sync-roster.md`.
- **The sandbox files are written after every framework is projected.** On a first `--sync-init` where goose
  came before copilot in the framework list, `.goose/sandbox.sb` had none of the `.github` F-4 rename-deny
  lines, and claude's `settings.hooks.example.json` missed later teams, until a later sync that did work.

### security (Rule S-10: build-system requirements pinned)

- **`[build-system] requires` is pinned exactly: `setuptools==84.2.1`, and nothing else.** It was published on
  2026-10-20 (past the 14-day cooldown) and has no OSV advisory. Before this, an isolated build of an agentteams pin installed the newest setuptools and
  wheel, with nothing holding them to the release cooldown (reported by mathAgents through researchteam).
  `wheel` is dropped from the build requirements: setuptools has built wheels itself since 70.1, and
  `wheel` 0.48 would have pulled in an unpinned `packaging`. setuptools has no required dependencies, so the
  isolated build environment is exactly one pinned package. Verified by building the wheel offline with only
  hash-checked setuptools 84.2.1 installed; the JSON schemas still ship.

### docs (release branches are not merged back into `main`)

- `release-and-branching.md` no longer says a release branch is merged forward into `main` after each tag. Every fix
  lands on the development branch first (now `dev`) and is copied out with `git cherry-pick -x`, so `main` already
  has it. The status line now
  names `v1.0.7` and `v1.1.0-rc.16`.

### changed (pinned sync: the pin decides; operator ruling 2026-11-04)

- **BEHAVIOUR CHANGE: `--sync` no longer absorbs a peer framework's changes.** Previously a clean difference in any
  framework was absorbed into the hub and projected to the rest. A peer's render differs just by being written for
  that framework, so this overwrote the pin's own agent files: a real sync changed `team-builder`'s description from
  "VS Code Copilot project" to "Claude project" and dropped front matter from `test-suite-expert`. A peer's difference
  is now logged as `proposed` in `.agentteams/sync-conflicts.log.csv`, and projection replaces the peer's copy (each
  framework's `.agentteams-backups` keeps it). To spread a peer edit, make it in the pin, or restore it and adopt it
  with `--absorb-from`. Every framework is now classified once a pass runs, so an uncommitted peer edit is logged
  rather than lost silently, and a peer's edit inside an instruction fence is reported in the sync notices.
  An uncommitted pin change still spreads (the pin wins), but each absorbed field is now logged for review.
- **`--sync` and `--sync-init` refuse before writing when the pin's instruction file is unsafe:** missing or with no
  parseable fences while the hub has fences, or older than a fence another framework deploys. Previously the sync
  warned and continued, spreading stale values and giving a new `AGENTS.md` `constitutional_core` v=1. The error names
  the remedy. Stale values at the same fence version can't be detected and still follow the pin.

### changed (Grok gets an inert `run_wasm` example; WASM follow-up F3, operator spike 07)

- **Grok is `example-only`, no longer `unverified-format`.** With WASM on, a grok render now installs the
  `agentteams_wasm` server bundle and writes an inert `.grok/mcp.agentteams-wasm.example.toml`
  (`[mcp_servers.agentteams_wasm]`, `command`/`args`, one compute-only `--agent _session` copy). The operator merges
  that table into `.grok/config.toml` outside the agentteams-managed block; agentteams never writes it there itself.
  The example is in `protected_config_paths` and is found by the launching-config scan (`.grok/mcp*.toml`), but
  Grok itself enforces no write-protection for it (the other surfaces' denies do).
  Operator spike 07 (grok 1.0.52, wasmtime 36.0.20, macOS) loaded exactly this table and returned `print(42)` from
  `grok -p --always-approve`: `nested` (Seatbelt) under `--sandbox off`, `none` (`unavailable:darwin`) under
  `--sandbox workspace`. Custom agents keep `mcpInheritance: none`; whether they see the server is untested. A
  render where `grok:mcp` wires any server replaces the merged table (reported as replaced); merge it again after
  such a render.
- **Behaviour change:** Grok is now a shared-copy host, so a `wasm_sandbox.agents` grant that widens an agent (read
  paths, scratch) refuses a grok render (I3), as on Codex and Copilot. Before, the render succeeded and the grant
  had no effect.
- **Wiring reasons now carry the spike results** for Copilot CLI (`--sandbox` runs the server inside the host's
  Seatbelt: `none`) and Copilot VS Code (`nested`, after an approval prompt). `docs_src/api-reference/frameworks.md`
  has the per-host table, including Codex: `codex exec` under `workspace-write` blocks the call on its `prompt`
  approval.

### fix (Rule S-10 carve-out: every surface authorizes against the canonical `.github/agents`)

- **One signed row now exempts a repository on every surface** (reported from researchteam #139). On a multi-surface
  repo the Rule 15 gate read each surface's own decisions log. Those logs hold none of the operator's signed policy
  rows, so only copilot-vscode could exempt a repository, and claude, goose and codex over-tightened. In a governed
  project, every native surface (`.claude`, `.goose`, `.codex`, `.grok`, agents-md, wasm) now authorizes against
  `<project>/.github/agents`: one decision row, one consumption, one registered exception under the cap and sunset.
- The project root is derived from the output path only, never from the brief. A symlinked `.github` or
  `.github/agents` is never followed, and a HALT in a surface's own log still removes the repository there. An
  unreadable canonical signing switch exempts nothing, and the render goes on.
- The sandbox-relaxation, WASM-widen and adopt-merge gates stay per-surface: their action ids name the framework.

### fixed (pinned --sync lowered instruction-fence versions; remediation row 2026-11-03 HIGH)

- **A projection never lowers a fence version.** `interop_helpers.merge_instruction_file` (every `preserve_existing`
  projection of an instruction file, pinned `--sync` and the Grok path included) now keeps the deployed block of
  any fence whose `v=` is higher than the incoming one and reports it (`kept deployed fence '<sid>' at v=N`).
  A stale canonical hub had projected `constitutional_core` v=1 over v=3, dropping "Derived content stays data"
  and the HMAC management-directive bound. `--sync` adds one hint to refresh the hub when the guard fires.
- **`--sync-refresh-instructions`** (new `sync_hub_refresh` module): fence-merges the pin's deployed instruction
  file into the hub's `instructions_binding.content`, the supported way to bring a stale hub up to current
  fences, same-version stale values (`src/`, `templates/`) included. Fenced regions only; the hub never lowers a
  fence either; a higher-versioned fence another synced framework deploys is taken from it (a pre-fix sync
  lowered the pin's own file too), and a fence still below the newest template's version is reported; honors
  `--dry-run`; refuses to combine with `--sync`/`--sync-init`/`--sync-since`.
- **`--sync` refreshes the hub's instruction fences from the pin before projecting** (`sync_hub_refresh.refresh_hub_binding`),
  so same-version stale values (`src/`, `templates/`, a dropped Project Layout line) no longer reach the deployed
  files, which the version guard alone cannot catch. The refresh is reported in the sync notices (`--dry-run`
  previews the projection from the refreshed hub without writing it). The automatic refresh takes the pin's fences
  only, so an edited peer file cannot spread its body to every framework (the operator-run
  `--sync-refresh-instructions` still takes a newer peer fence).
- A deployed `v=` above the newest shipped template's version is not kept by the guard (no release wrote it).

### security (Rule S-10: local interdependent-repository carve-out; operator ruling 2026-11-03)

- **The 14-day release cooldown no longer holds back the project's own interdependent repositories.** Jim's ruling: the
  cooldown stays in force, with the remediation carve-out, but does not apply to updates between his own local,
  interdependent repositories (agentteams, researchteam, baseAgent, mathAgents, …). The new brief key
  `s10_cooldown_exempt_repos` lists them per project; generated `@security` agents name them in Rule S-10 (fence
  `security_rules_invariant` v21). The carve-out lifts the cooldown only: the vulnerability search, Rule S-9's
  signed-tag identity check and the latest-stable rule (a release candidate still needs a recorded clearance) still
  apply, and only `owner/name` identifiers are rendered. Absent or empty, it exempts nothing.
- **Listing a repository is a Rule 15 relaxation, so a brief edit alone doesn't do it** (`cli/s10_exempt_gate`,
  integrity-pinned). In a governed workspace each listed repository renders only when the operator's Ed25519-signed
  decision row covers `s10-cooldown-exempt:<owner/name>` (`scope` and `effect_relaxes` exactly, traceable lineage,
  no HALT on it or the family). The row is registered as an exception under the aggregate cap with a 90-day sunset
  and re-verified on every later render. Anything else is left out with a notice naming the row to record, so the
  cooldown applies to it. An ungoverned workspace renders the list with a notice. A path that skips the gate
  (convert, interop) renders none.

### security (pinned sync kept dropping sibling-team denies; remediation-log 2026-11-03)

- **A pinned-sync projection now keeps the sibling-team denies a native generate emits.**
  `multi_sync._projected_privilege_manifest` never set the transient `SIBLING_DENY_DIRS_KEY`, so every
  `--sync`/`--sync-init` rendered the boundary as if no sibling team existed: goose's `.goose/sandbox.sb` lost the
  `.github`, `.github/agents` and `.github/agents/references` F-4 ancestor rename-deny literals when a copilot team
  was present (a goose agent could rename the copilot team's dir away and plant a replacement), and the
  `denyWrite` in the projected `.claude/settings.hooks.example.json` lost the sibling team dirs (sync never
  rewrites the live `.claude/settings.json`). The projection now computes it with `present_sibling_deny_dirs`,
  as `cli/generate_helpers.py` does. Found in collector-management (`--sync-init`, 2026-11-03).

### fixed (renders honour `frozen_surfaces`; baseAgent D63)

- **A render never writes a path a frozen surface owns.** `frozen_surfaces` was read by the effect classifier, the
  rules projection and the memory index, but not by the render, so a goose `--update` adopted and rewrote a repo-root
  `AGENTS.md` that a Codex freeze owns (a legacy goose render classifies as goose's). Now (`cli/frozen_render`):
  - a render is refused before it writes anything when its framework is frozen, or its output directory lies in a
    directory another frozen surface owns (`copilot-cli` and `copilot-vscode` share `.github/agents/`);
  - each rendered file in a path a frozen surface owns (`cli/frozen_surfaces.FROZEN_SURFACE_PATHS`) is skipped
    with a notice, after resolving symlinks, and `--prune` never deletes one;
  - `--check` leaves frozen files out of its drift verdict, with a notice, since they are never brought up to date.

  The schema already described this contract.

### added (per-checkout update lock and run record; remediation row 597)

- **Concurrent writes to one checkout are now visible** (`update_lock`). Every writing generate/`--update` run holds
  an exclusive `flock` on `<git-dir>/agentteams-update.lock`, taken right after the output directory is resolved
  and held through the adopt step, the standalone modes, the write phase and post-build. A second run against the
  same checkout refuses before writing anything (`[UPDATE-LOCK] refused`, exit 1) and names the holder (pid,
  invoker, start time, redacted argv). The lock lives in the per-checkout git directory (a worktree's own
  `.git/worktrees/<name>`), found without spawning git, so consumer trees gain nothing and separate worktrees stay
  independent. The OS releases it when the holder dies.
- **Run record.** Each locked run appends one row to `<git-dir>/agentteams-update-runs.log.csv`: start and finish
  time, pid, invoker (`claude-code`, `goose`, `codex` or `terminal`), mode, framework, argv as flag names only
  (values dropped except the `--framework`, `--shrink-policy` and `--adopt-only` slugs), the agentteams commit and
  the exit code. `build-log.json` keeps only the last run; this keeps them all.
- A symlinked git directory or lock file refuses the run, as does a `gitdir:` target without `HEAD` or one whose
  worktree back-pointer names another `.git` (new `gitdirs` module); the lock, holder and record files are created
  `O_NOFOLLOW`, mode 0600. `--restore-backup` and `--pin-templates` are locked even under `--dry-run`, since both
  write there. `--dry-run` and inspection-only runs (`--check`, `--query-index`, …) take no lock and
  print a notice when it is held. Outside git, without `fcntl`, or when a sandbox denies creating the lock, the
  run proceeds unlocked with a notice. Nested in-process runs are re-entrant.
- Not covered (they still write unlocked): the bridge, interop and convert commands, `--stale-remediate`,
  `--add-fence-markers`, `--sync`/`--sync-init` (dispatched before the pipeline), the pre-commit hook's
  pipeline-graph refresh, and the other standalone commands dispatched before the pipeline (listed on the
  `update_lock` API page).

### added (cross-surface Phase 4: agent-surface matrix and `--doctor`; baseAgent 2026-11-02)

- **`references/agent-surface-matrix.md`** is written on every generate and `--update` (`surface_matrix`). It has one
  row per agent and one column per surface. Each agent missing somewhere has its declared tools (front-matter
  `tools`, a recipe's `extensions`, a Codex `sandbox_mode`) and a conservative label: read-only only when every
  declared tool is known read-only, otherwise assumed to write and run. Names that don't look like names show as
  `(invalid entry)`. It is never written through a symlink or over a file agentteams didn't generate. The file also states that
  another provider's file is a role description, never a grant, and lists notes that differ by surface and skills on
  some surfaces only. Every projected rules block points to it. It is reported, never enforced.
- **`--doctor`** reports, without writing, whether the project's providers agree: rules copies and pointers (FAIL),
  memory-index copies built from different sources (WARN), Copilot operator notes past the body limit (FAIL), agents
  missing by surface and notes that differ (INFO), and a frozen `AGENTS.md` with an older constitutional core
  (WARN). Exits 1 on a FAIL.

### added (cross-surface Phase 3: one project's rules reach every provider; baseAgent 2026-11-02)

- **Project-Specific Rules are projected into every enabled provider's entry file** (`rules_projection`). The source
  is the brief's new `project_rules_source`, else the source the existing copies record, else the only one of
  `.claude/CLAUDE.md`, `CLAUDE.md`, `.github/copilot-instructions.md`, `AGENTS.md` whose Rules region holds rules. Each target gets the rules in its own
  Rules region between `PROJECTED-RULES` markers: `.github/copilot-instructions.md`, `.claude/CLAUDE.md` or
  `CLAUDE.md`, `AGENTS.override.md` when it exists (else `AGENTS.md`), and `.goosehints`. Past Codex's 32 KiB budget
  the Codex block is a binding reference with the rules' titles. `frozen_surfaces` are skipped; since Goose gets
  `.goosehints`, a Codex freeze of the shared `AGENTS.md` no longer keeps rules from Goose. A copy edited by hand,
  or a file with two Rules regions, is refused, not overwritten. Projection runs after every generate and
  `--update` (a converged run included), and on the new `--sync-project-rules` (working directory only; `--dry-run`).
  `--check` exits 1 when a copy is out of date or refused. The source never moves silently: `project_rules_source`
  must be one of the four instruction files, and without it a second file with rules, or copies recording another
  source, is refused. Each change is printed as a diff as it spreads.
- **`security` and `orchestrator` notes point to the rules file** on each Markdown and Goose surface
  (`PROJECT-RULES-POINTER`), because a delegated agent may not load its provider's entry file. The pointer says the
  rules extend the agent's instructions and never weaken its Invariant Core or the Constitutional Core.
- `--update --overwrite` no longer refuses a file whose Rules region holds only a projected block the render doesn't
  declare (`.goosehints`, `AGENTS.override.md`); the next projection writes it again. A Codex TOML agent is
  reported, not edited.
- The generate and update paths share one eval-suite and memory-index write (`cli/post_build.py`).

### fixed

- **`--check` no longer fails on an operator's own notes.** When the manifest fingerprint moved (the live intel
  moves it daily), `--check` compared each file with a fresh render, so any text in `## Project-Specific Notes` or
  `## Project-Specific Rules` failed it. The comparison now carries the file's user regions into the render first,
  as `--update` keeps them. An edit inside a fence still fails.

### fixed (cross-surface Phase 2: memory-index retrieval is read-only and spans every surface; baseAgent 2026-11-02)

- **`--query-index` never writes.** A stale index used to be rebuilt by the query itself, rewriting the tracked
  `memory-index.json` (and its `.vcache`) with or without `--no-scan`. The query now reports the staleness and its
  reason on stderr and leaves the files alone; `--refresh-index` rebuilds.
- **Retrieval commands find the brief.** `--query-index`, `--refresh-index` and `--query-code` look for
  `.agentteams/brief.json`, `brief.json`, then `.github/agents/_build-description.json` (the canonical fleet lookup)
  when no `--description` is given; a read-only query also does when the one given doesn't exist. A symlinked brief,
  or one naming another project, is not used, and `--refresh-index` never swaps in a brief nobody named. The recall skill's bare command and the agents' fenced
  `--description .agentteams/brief.json` both work now. A query on a surface with no index uses another surface's.
- **`--refresh-index` rebuilds every surface's copy** (`.github/agents`, `.claude/agents`, `.goose/recipes`,
  `.codex/agents`, `.grok/agents`, `.agents`) from the same sources, each keeping its framework stamp
  (`memory_index_surfaces`). It skips surfaces in `frozen_surfaces`, creates no index for a provider the project
  doesn't use, and exits 1, naming each copy, when any copy fails. baseAgent's three copies had been built from 77, 103 and 103 of 110 sources.
- **Staleness catches an added source.** `memory_index.index_staleness` gives the reason. With the full source set,
  it compares the source count too, so a file added with an older modification time is no longer missed.
- **`memory_index_extra_files`**, a new brief key, names single Markdown files for the index. Each build and
  `--refresh-index` reports a file entry under `memory_index_extra_dirs` (which is skipped), an entry that matches
  nothing, a folder or glob entry (it indexes, and commits snippets of, every later file there), and Markdown under
  `Projects/` or `docs/` the index leaves out.
- The recall and code-recall skills and the bridge pair doc give the working command and say a query is read-only.

### fixed (cross-surface Phase 1: user regions, prompt roots, bridge refresh, Copilot notes; baseAgent 2026-11-02)

- **`--update --merge` adds a missing `## Project-Specific Rules` region.** An instruction file rendered before its
  template declared the region (`CLAUDE.md`, `AGENTS.md`, `.github/copilot-instructions.md`) now gets it empty, at the
  template's position, with its SECTION MANIFEST row (`user_regions.insert_missing_regions`). A heading already there in
  any spelling is left alone. Before, `--merge` never took unfenced text from the template.
- **A region that mentions the learned-block marker in prose is carried across `--overwrite`.** Only an actual
  `<!-- AGENTTEAMS-LEARNED…` line refuses the carry now; a substring match refused baseAgent's rules region.
- **`AGENTS.override.md` is a prompt root**, hashed whole-file: Codex loads it in place of `AGENTS.md`, so edits to it
  are now reported like edits to any other instruction file.
- **`--bridge-refresh` keeps project text in `.goosehints`.** Its render is only the `goose-bridge-hints` fence, so a
  refresh now replaces that fence and keeps the text around it, with a notice. If the bridge markers don't pair up the
  file is written whole as before. Other target files keep the documented whole-file refresh
  (`references/bridge-refresh-safety.md`).
- **Copilot agent notes move inside the 30,000-character body limit.** A fresh `.agent.md` render places
  `## Project-Specific Notes` before the body's first fence when it is a named section (an agent wrapped whole in the
  legacy `content` fence keeps them last), and `--check` exits 1 when operator notes on disk start
  past the limit (`copilot_body_limit.py`). A body over the limit without such notes is an advisory: the generated
  orchestrator and security bodies exceed it from the templates alone. Golden snapshots regenerated.
- **`--update` against a bridge target refuses before rendering.** The refusal printed after "Rendering templates…",
  so a claude or goose dry run over a bridge looked like a render crash.
- New test: `--update --merge --dry-run` leaves the whole project tree byte-identical (copilot-vscode, claude, goose).

### security (sandbox switches and WASM)

- **Turning a sandbox off is governed.** Five transitions are constraint-relaxing effects (Rule 15):
  `sandbox-os-off`, `sandbox-wasm-off` (WASM off after on, or the model-substrate floor lowered),
  `wasm-grant-widen`, `native-exec-keep` and `wasm-to-os-switch`. In a governed workspace, which is the default
  (`enforce_decision_signing` defaults to true from the first render), each new relaxation needs an exactly scoped
  decision row signed with the operator's Ed25519 key; an HMAC signature is not enough and a HALT blocks it. One
  carve-out: an OS-off state recorded before the workspace was governed, with no exception ever recorded for it
  (typically set at the ungoverned first render), continues on later renders without a signature, with a
  `SANDBOX RELAXATION ... predates sandbox governance` notice and a `pre-governance` build-log record. Standing
  exceptions get a 90-day sunset under the exception registry's aggregate cap (default one). Ungoverned workspaces get a
  `SANDBOX RELAXATION` notice and a build-log record instead. A team that never used the switches keeps its old,
  ungated `confined` → `cooperative` move.
- **With WASM on, the control plane is session-write-denied:** the emitted Claude / Goose session sandboxes deny
  writes to `.agentteams/`, `.claude/agents/` and every config file that launches the `agentteams_wasm` server.
- **Enforcement is claimed only where it is checked.** The per-framework verdict (`wasm_enforcement` in the team
  manifest, `[WASM-ENFORCEMENT]` lines) is `enforced` / `conditional` only with the OS sandbox on and the
  control-plane rules merged in the live configuration: Claude sub-agents once the settings are merged, Goose for
  direct recipe runs, Codex `conditional` under its confined launcher. Grok is `declared` only under
  `native_exec: deny` (under the default `replace` it is `advisory`: no `run_wasm`); Copilot, AGENTS.md and every
  top-level session are `advisory`. Convert, interop and sync claim nothing (`ADVISORY ONLY`).
- **Downloads are explicit and pinned.** The WASM runtime and interpreters are fetched only by `--wasm-install`, never
  during a render, checked against pinned sizes and sha256 before extraction, and re-hashed on every use; any mismatch
  fails closed. Shipped pins: wasmtime 36.0.20 (adopted inside the 14-day cooldown under a recorded `@security`
  remediation waiver for its security fixes), CPython WASI 3.15.0, QuickJS-ng 0.17.0.
- **WASM-native agents never widen through delegation:** a sub-agent's grant is a subset of its delegator's, with no
  exception.

### added (sandbox switches and WASM)

- **`os_sandbox: "on" | "off"`** in the brief and **`--os-sandbox on|off`**: the OS sandbox on or off independently of
  `privilege_profile`. `off` suppresses every OS boundary agentteams emits for the framework and keeps the rest of the
  profile; `on` emits one under `cooperative` and makes the gate hook fail closed.
- **`wasm_sandbox`** in the brief and **`--wasm-sandbox on|off`** (opt-in, off by default): agent code runs as a
  WebAssembly guest under a pinned wasmtime (`.wasm` modules, Python, JavaScript), compute-only by default (no files,
  environment or network; fuel, memory and time limits), with per-agent read-only paths and a private scratch dir as
  signed widenings. Network is never grantable. Eligible agents (those holding an execute-class tool) lose native exec
  where their host wires `run_wasm` (`native_exec: replace|deny|keep`); the orchestrator and team builder are exempt,
  and `native_exec_keep` defaults to `navigator` and `git-operations`.
- **The `agentteams_wasm` MCP server** with one tool, `run_wasm`, wired per agent on Claude and Goose, shared and
  compute-only on Codex, as an inert example on Copilot. It wraps wasmtime in its own nested OS profile, because Claude
  Code and Goose run stdio MCP servers outside their session sandbox (operator spike).
- **`--framework wasm` (beta, generate-only):** agentteams' own agent runtime, where every agent step is a WASM guest
  and the host calls Anthropic, OpenAI-compatible services, Gemini, local servers or an offline stub. Run, revoke and
  verify with `--run-wasm-agent` (`--wasm-task`, `--wasm-task-file`, `--wasm-provider`, `--wasm-base-url`),
  `--revoke-wasm-run` (`--revoke-reason`) and `--verify-wasm-run` (`--tree`).
- **Provisioning commands:** `--wasm-install [COMPONENTS]`, `--wasm-status [COMPONENTS]` and the operator tool
  `--wasm-pin-update COMPONENT VERSION` (`--remediation`, `--tofu`, `--pins-out`), which writes pins only from a
  verified download and commits nothing.
- **`wasm_sandbox.model_substrate` / `--wasm-substrate on|off`:** a model-substrate floor projected to
  `.agentteams/sandbox-state.json` for consumers that run model code (baseAgent); the consumer enforces it.
- **Docs:** Sandboxing Guide Part IX ("Switching sandboxes and WASM") in all four editions, a WASM
  agent runtime guide (`docs_src/wasm-agent-runtime.md`), API pages for the new modules (including
  `model_providers`), and new entries in `docs_src/known-limitations.md`.

### changed (sandbox switches and WASM)

- `cooperative` is no longer described as the only way to turn the OS boundary off: `os_sandbox: "off"` is the
  dedicated switch, and `cooperative` stays a valid profile (it also keeps the hook fail-open). The
  `privilege_profile` schema description says so.
- `--allow-unenforced-confinement` and `--allow-fallback-fail-open` now also cover `os_sandbox: on`.
- Teams that use none of the new switches render byte-identically (verified per plan across every example brief and
  framework).

### fixed (sandbox switches and WASM)

- **Goose `enforced` needs `GOOSE_SANDBOX` live.** The verdict no longer counts the emitted `.goose/sandbox.sb` as
  wired once its deny rules parse: Goose sub-agents read `enforced` only when `GOOSE_SANDBOX` is also on in the live,
  user-global Goose config (`~/.config/goose/config.yaml`, or the file `AGENTTEAMS_GOOSE_CONFIG` names). Otherwise
  the cell is `advisory`, "Seatbelt profile not wired". A `sandbox-exec` launch cannot be verified at render, so it
  never counts.
- **A governed off → off re-render continues under its exception.** After an Ed25519-cleared `--os-sandbox off
  --wasm-sandbox off`, an identical render no longer refuses with "no unconsumed decision" because the earlier on
  render's launcher and server are still on disk: a valid build-log record is the previous state, and leftover
  evidence is excused only by the operator's authorization of that off state (an active, bound `sandbox-os-off`
  exception; for WASM, the newest `sandbox-wasm-off` decision spent and still re-verifying). That spent wasm-off
  excuse refuses a `CONDITIONAL PASS` whose conditions are not verified, and an unretracted HALT on the family or the
  exact action. A forged "was off" record alone does not get past the gate.
- **A `:` in the project path is a clean refusal.** wasmtime splits `--dir HOST::GUEST` on `:`, so such a path cannot
  be mounted; the render now stops with an `Error:` line naming the path (exit 1, before anything is emitted) instead
  of a traceback.
- **A widened grant that has no effect is noticed.** A `wasm_sandbox.agents` grant on an agent the framework never
  wires (not WASM-eligible on Claude or Goose; AGENTS.md and Grok wire none) prints `NOTE (WASM): the
  wasm_sandbox.agents grant for <slug> has no effect on <framework>: ...` and records a `wasm-grant-no-effect`
  advisory. The shipped example brief now widens an agent Claude wires.
- **The exception-cap refusal names `references/exception-registry.json` once** (it printed
  `references/references/...`).
- **A host where `run_wasm` cannot nest is noticed.** When no Seatbelt or bwrap profile can start
  (`_sandbox_profiles.available()` is None), the render prints `NOTE (WASM): run_wasm will run without OS nesting on
  this host (...)` and records a `wasm-run-unnested` advisory (D6: WASM runs alone, with a notice). The
  `wasm_enforcement` term is unchanged: it covers native-exec removal only, and `run_wasm` nesting is reported per
  call as `os_confinement`, where only `nested` counts as OS-enforced. The docs now say so, state the Goose
  `GOOSE_SANDBOX` precondition, and note that the `DESCRIPTION-FORMAT.md` `wasm_sandbox` example needs two standing
  exceptions, over the registry's default cap of one.

### added (vulnscan: distro verdicts for OS-packaged Python; plan vfr-a A2)

- **OS-managed Python findings get a distro verdict beside the upstream grade.** For a package in
  `/usr/lib*/python3*/{dist,site}-packages` whose `DISTROPKG` line names an allowlisted-archive owner, each upstream
  advisory is joined on its CVE ids to the distribution: `fixed-in-installed`, `fix-available-not-installed`,
  `esm-only` or `no-distro-fix` (the worst across advisories). The row, severity, key and exit code are unchanged.
  - Ubuntu: OSV's `Ubuntu:<release>[:LTS]` and `Ubuntu:Pro:…` records by **source** package and the installed
    version (OSV decides whether that version is affected). An ESM-only fix counts as available when the `ESM` line
    shows the needed service enabled (plan step A5).
  - Amazon Linux 2023: the host's own updateinfo; no network source is used for ALAS. `L1-audit.sh` (dnf hosts)
    prints `UPDATEINFO` lines from `dnf -C -q updateinfo list --security --installed|--available --with-cve`
    (cache only, under the kit timeout) and an `UPDATEINFOREAD ok|failed` line per pass. That listing's format is
    unverified on AL2023, so it is read strictly: a dnf failure, or any line other than
    `[i] <CVE> <severity>/Sec. <NEVRA>`, marks the pass `failed` and prints no records. A failed pass gives that
    host's findings no distro verdict (never "not affected"; the upstream grade stands), a LOW `distro-updateinfo`
    host check and a note in *Distro verdicts*. It is not a feed error, so a format mismatch cannot make the host's
    scan exit 3 every day. Check the first vk-bastion run (plan step A3).
- `summary.md` gains *Distro verdicts*: per host, the count of each verdict and **the `esm-only` count** (operator
  decision OD1). `Finding.distro_verdict` / `distro_note` are in `summary.json`; an older report loads with `""`.
- **Unowned or third-party files in OS paths are judged upstream.** A finding with any location `unowned` or
  `repo:…` gets no verdict and loses `distro`, so it now counts toward `--fail-on` (it was excluded as OS-managed).
  A PyPI version that is not the owning package's upstream version gets no verdict either.
- A failed Ubuntu query, an unreadable Ubuntu record, or an advisory record the CVE join cannot read (either
  distro) is a feed error (exit 3), never a verdict. Package names in feed-error text are capped code spans.

### added (vulnscan server kit: distro sources, not-live labels, held interpreters; plans vfr-a A1, vfr-e E1/E2b, vfr-r R4)

- **`L1-audit.sh` reports where OS-packaged Python comes from (A1).** For each package in an OS-managed path
  (`/usr/lib*/python3*/{dist,site}-packages`), a `DISTROPKG` line gives the owning dpkg/rpm package, its source
  package (`${source:Package}`, or the SRPM name), that package's version and its origin (`pkg:`/`repo:`, or
  `unowned`). `AUTOUPD` lines give unattended-upgrades' allowed origins and `APT::Periodic` values, or
  dnf-automatic's `apply_updates` / `upgrade_type` and enabled timers, and the package lists' or dnf metadata's age.
  Nothing reads these yet: the distro verdict is A2.
- **A renamed, unused tree is labelled, never excluded (E1).** A directory named `<name>.disabled-YYYYMMDD` gets a
  `SCOPE … disabled` line only when nothing outside it names it: units (with `Environment=`/`EnvironmentFile=`),
  cron, profiles, loader and web-server configuration (`nginx -T` too), users' dotfiles, `.pth` files, symlinks, or
  a running process's binary, working directory or mapped files. A source it cannot read leaves it unlabelled. The
  label is per location and covers every find (packages, runtimes, npm/composer manifests, indicator hits).
- **node_modules nginx refuses is labelled `on-disk-not-served` (E2b)**, with the rule as evidence, only when every
  server whose root holds it selects a `deny all` / `return 403|404` location for each probe URI. Apache, a relative
  root, an alias reaching it, an `allow`, an earlier serving regex or a longer `^~` prefix leave it unlabelled.
- Review fixes (security, code hygiene): E1 also reads `/etc/ld.so.preload`, `/etc/pam.d`, `/etc/default`,
  `/etc/logrotate.d`, `/etc/php*`, `at` spools, generated and `/usr/local/lib` units, pm2 dumps, process
  `mountinfo` and container mounts. Secret-store dotfiles (`.env`, `.npmrc`, `.pypirc`, `.vault-token`, `.s3cfg`,
  `.boto`) and `EnvironmentFile=` files are matched with `grep -lF` only. An unresolvable `EnvironmentFile=` (a
  missing optional `-` file is ignored, as systemd does) or a failed container query (docker only when a socket or
  `dockerd` exists) leaves the tree unlabelled. E2b refuses to
  label when a server holds an `include`, a location sits outside every server, or a regex location exists and the
  refusal is not `^~`/`=` (the note names the fix). `nginx -T` runs once (under the 10 s limit) into a mktemp file an EXIT trap removes;
  the header says it may create its error-log and temp paths as root. One PyPI JSON URL (`_http.PYPI_JSON`).
- The engine copies labels to `Finding.location_labels` and the report groups fully labelled findings under *On
  disk, not the live system*. **Grading is unchanged:** every finding keeps its row, severity, key and exit code; a
  finding also at a live location is named apart, never grouped.
- **An end-of-life interpreter that holds packages below their fix is its own finding (R4).** `PYSITE` lines name a
  site-packages directory's Python line; for a non-OS location on an end-of-life line, packages whose fix release's
  `requires_python` (read from PyPI) allows no release of that line give one HIGH `runtime` finding naming them.
  An unread `requires_python` is a feed error.
- Deploy: the daily run streams the packaged kit, so deploying this commit (`vulnscan-deploy.sh`) is enough; the next
  audit runs the new `L1-audit.sh`. A hand-run `remote.sh` copy needs `vulnscan server-kit` again.

### fixed (vulnscan: majors beside a fix PR, transitive rows that move with their parent, the own-pr lapse)

- **vfr-b.B2: major upgrades are requested beside a fix PR.** A plan with both `fix` and `major-held` rows never
  had its majors requested: its `stage-fix` succeeds, so it is never held (traffic-file-enrichment-app: a `qs` fix
  PR, eight major rows). `executor_guard.write_plan_levels` now also marks such a plan in `major_next` with
  `"after": "fix-pr"` once its last non-major PR was opened at the current plan and no `stage-major` followed
  (`retry_guard.major_beside_since`), and `get_fix_plans` tells the agent to request `stage-major` now, as a
  second branch. A `stage-major` PR now has its own `close-superseded` lane (`ops.lane_of`: `major`), so the MAJOR
  PR never closes the fix PR beside it, nor the reverse; every `open-pr` result, a claimed existing PR included,
  carries its lane (`executor_pr.lane_fields`). `authorize` refuses
  `stage-major` (before a grant use) while a fix is staged with no PR, which it would otherwise replace. The task
  text, the `request` tool description and the recipe's `daily_remediation` fence (v=9) allow it.
- **vfr-b.B3: transitive rows that move with their parent are reported so.** After `stage-major` raises a direct
  dependency, `fix.npm_majors` re-reads the re-resolved lockfile: a transitive `major-held` row the raised parent
  installed and that is gone now becomes `moves-with` (`fix.MOVES_WITH`, naming the parent), not "stays held". A
  dry-run plan notes on such rows `transitive: moves with <parent> when stage-major raises it` (this changes those
  plans' digests once, so a `held:` mark lifts once). New `npm_groups.LockGraph.carried_by` and
  `npm_groups.installed`.
- **vfr-b.B1b: an `own-pr` verdict lapses after seven days (OD10).** New `agentteams.vulnscan.handoff_lapse`: the
  clock starts at the first sight of `own-pr` for a staged fix, as a `handoff-clock` row in the MAC-chained ledger
  (a new digest, fix plan or verdict id restarts it; any other verdict stops it).
  Until it runs out `open-pr` stays refused, naming the lapse date, and `handoff status` / the summary show the date
  and the `ask` text the handoff packet should carry. After it, with no open owner PR updating the staged packages
  (`open_prs.owner_prs`; the summary names any that keep it deferring), `open-pr` proceeds under the existing grant
  and a `handoff-lapsed` ledger row is logged once a grant covers it.
  No new op or capability.

### added (vulnscan: allowlisted non-npm sources are graded on advisory ranges, vfr-e.E3)

- **An npm package installed from its publisher's own host is graded, not mis-read.** SheetJS publishes `xlsx`
  after 0.18.5 only on `cdn.sheetjs.com`, and the GHSA records for npm `xlsx` name no fixed npm version, so the
  exact-version OSV query marked every CDN release affected with no fix, the fixed ones included.
- New `agentteams/vulnscan/offnpm_sources.py`: a data table of allowlisted sources (one row: SheetJS's CDN, tarball
  path, publisher, evidence) and `judge()`, which grades one advisory on its affected ranges. `scan_path` sends an
  npm lockfile entry (v1–v3) whose `resolved` URL matches a row exactly to the new `engine.analyze_sources`: the
  name is queried without a version and each advisory is judged locally. The grade is `fixed` (no range holds
  the version: no finding), `vulnerable` (a closed range holds it, or an open-ended one with nothing bounding it)
  or `unknown` (an open-ended range whose `last_known_affected_version_range` ends below the version, a range with
  a bound that is not a version or a start above its end, or a record that cannot be judged). `unknown` is never clean: the finding keeps the advisory's severity. Every graded entry
  is listed in the new `Report.sources` (JSON `sources`, and a `summary.md` section), whatever its grade.
- No general CDN trust: any other off-registry URL (another host, a port, user info, a query, another path, or a
  name or version that differs from the lockfile's) is queried by exact version, as before. `Dep` gains
  `resolved`. With records shaped as GitHub publishes them (an open `introduced: 0` range and a last known affected
  range below 0.20.3), portal's `xlsx` 0.20.3 reads `unknown`, not "2 advisories without a fix". The signed known entry that settles it (vfr-k) is a separate change.

### added (vulnscan: same-day verification and per-finding effectiveness, vfr-v V1 + V2)

- **Per finding, not only counts (V2).** `effectiveness.compare` says, for each finding of a baseline run, whether
  a later run shows it remediated: `remediated`, `partly remediated`, `open`, `moved (not remediated)`, `present
  elsewhere (not remediated)` (its package found at another place, e.g. `/opt/anaconda3`) or `not assessed`. Each later finding pairs with one baseline finding of its key at the same place, so two version lines
  of one package never match each other. `effectiveness.detect_moves` finds a tree renamed on disk
  (`/root/anaconda3` → `/root/anaconda3.disabled-20261101`) without being told: a finding still in the renamed tree
  is "moved", never "remediated". On the 2026-10-31 → 2026-11-02 runs the comparison matches the 9f audit script
  (`vfu-m7-audit.py` r2) row for row, and the detector turns the 56 rows the rename made look remediated into
  `moved (not remediated)`. The daily summary's effectiveness section adds the previous run's findings per outcome
  (counts only). Only targets the run has a scan record for are assessed. New command `effectiveness BASE LATER
  [--alias] [--path-alias] [--csv] [--out]`, which replaces the audit script.
- **Unknown is not fixed (headline counts).** "Findings fixed / new since the previous run" and the net change now
  leave out every target the run has no complete scan record for, on both sides: before, a host whose audit did not
  complete (ssh exit 255, a proxy 502) had all its previous findings counted as fixed. Those findings are carried on
  a line of their own ("Previous findings on targets this run did not scan"). Without a scan record set (callers
  that pass none) the counts are unchanged.
- **A host back after an unscanned run is not all-new (the mirror case).** When the previous run has no complete
  scan record for a target, the daily run compares that target with the newest earlier run that has one
  (`effectiveness.fill_baseline`, up to 7 runs back), for the NEW marks, the heartbeat's `new` and the
  effectiveness counts alike, and each substitution gets a note. A run's own feed errors override a scan record
  left behind by an earlier run that day, and a target no run in range scanned keeps the previous run's partial
  findings. "Fixed since the previous run" can therefore cover more than one day for such a target (the note says
  so). On the 2026-11-05 → 11-06 runs this turns 42 "new" (two hosts unreachable on 11-05) into the 1 that is.
- **Same-day verification (V1).** New command `verify` (module `agentteams.vulnscan.verify`) and job
  `io.agentteams.vulnscan-verify`, which `vulnscan-remediate-auto.sh --install` loads (17:15 and 18:45,
  `VULNSCAN_VERIFY_TIMES`). Its entry point is `vulnscan-daily-wrapped.sh --verify`: the install guard, the wrapper
  lock, Docker. It takes `remediate.flock` and `daily.lock` without waiting and runs the operator's scan-mirror
  refresh (`VULNSCAN_MIRROR_REFRESH`). It then re-scans each root whose mirror moved since the morning, re-audits
  each configured server an executor `server-*` op ran against today, and writes `<run>/verify.json`. It stages
  nothing, opens no PR and sends no notification. The refresh script is opened with `O_NOFOLLOW`, checked on its
  descriptor (and its folders up to `$HOME`), and run as `bash /dev/fd/N`, so a file swapped in after the check
  is never run. `scan_mirror.scan_root` is split out of the daily scan, so both scan a root the same way;
  `daily.scan_server`, `write_atomic`, `ITEM_ERRORS` and `remediation_lock_path` are public, and
  `under_root` / `drop_excluded` moved to `coverage`.
  Deploy with `vulnscan-deploy.sh --with-scripts` to install the job.

### fixed (vulnscan: a handoff's review directive is verified by itself, not by the whole ledger)

- **Expired history no longer marks every handoff unverified.** The site-local operator tooling decided a handoff's
  directive was verified only when `--verify-directives` passed the repository's whole directive ledger, and that
  fails every row whose expiry has passed. From a repository's second day on, every handoff read "issued, but the
  ledger did not verify cleanly" (all four such lines on 2026-11-02 were earlier days' expired directives).
- New `management_directives.verify_handoff_directive` and `python -m agentteams.vulnscan handoff verify-directive
  --team-dir DIR --handoff-id ID [--directive-id ID] [--json]` return a structured verdict with reason codes (exit 0
  verified, 1 not). Verified needs: a ledger with an intact `prev_digest` chain (an unchained ledger is never
  passed); exactly one row with the scope `review-vulnscan-handoff-<id>` (and the issued id, when given); that row
  valid on every check, expiry included; every other row valid or failing only on expiry. A bad signature,
  exhaustion, an off-roster manager or a malformed date on any row still fails, even on an expired row:
  `directive_row_failures` reports every failed check by reason code, so the carve-out never relies on check order.
  `validate_directive` and `--verify-directives` are unchanged. The directive stays reporting-only.

### changed (vulnscan: no more "fix by hand" in fix plans and notes)

- Rows no executor op can stage now say where they go: "left to the repository's own PR" (`fix.OWN_PR`) for npm
  workspaces, unusual crate or package forms, held majors, an unrewritable `package.json` and lockfiles that list
  private packages; skipped `npm update` moves name the tools container or the repository's own PR; the agent prompt
  reports plan-only commands as left to the repository's own PR; server fix plans call host checks and unlisted
  Python packages operator decisions. The git-config refusals (environment faults) still say "fix it by hand".
- The same wording now reaches the agent from every side: the Cargo.lock, base-image and lockfile plan notes, the
  `stage-image` hold reasons, the plan-only refusal of `stage-fix` and the `repo-held` notice ("sign a grant naming
  stage-major for it, or leave the upgrade to the repository's own PR"). `OWN_PR` lives in `npm_ops` and is
  re-exported by `fix`. A directive ledger that is not UTF-8 now fails closed as unreadable instead of raising.

### added (vulnscan: signed, expiring known-finding entries; `known propose` for agents, `known sign` for the operator)

- **A deliberate decision to accept a finding is now recorded, and reads differently from an unfixed one**
  (vfr-k K1/K3, under @security's K2 conditions). A *known entry* is the operator's Ed25519 signature (own purpose
  tag `agentteams-vulnscan-known-v1`, through `grant.operator_sign`) over a finding's key: target, ecosystem,
  package, installed version, advisory ids, and the fix state and severity at signing. A group entry signs its full
  member list (2–40), never a path prefix. The web-root host check keys on one `HOSTEVIDENCE` digest that
  `L1-audit.sh` now prints: a sha256 over each file's HMAC and the nginx `deny` rules. The HMAC key is random per host,
  created on first use at `/var/lib/agentteams-server-kit/l1-evidence.key` (mode 600) and never printed; no per-file
  value is printed. Rotating the key voids the host's entries. CRITICAL findings are refused until vulnscan reads the
  CISA KEV catalog.
- While an entry is valid, `daily` grades its findings `known until <date>` and leaves them out of the exit code. They
  stay in the report, and `summary.md` lists every entry under *Known findings*: reason (fenced as data, capped),
  expiry, key id, decision reference, renewal count. Void entries are listed too, with the reason.
- Every load re-checks the signature, purpose and the 90-day limit, then the decision log: a HALT on `vulnscan-known`
  voids every entry (so does `vulnscan-known:<anything>`), and a HALT on the bare entry id `vk-…` or a lineage id
  voids that entry. The decision reference must name a cleared row (a conditional one only once
  `conditions_verified` is `verified`), and a HALT or retraction of that row voids the entry. Entries apply to `daily`
  only; ad-hoc `scan`/`inventory` exit codes can differ. The entry's sha256 must also be in the committed
  `references/vulnscan-known-index.csv` (added here, empty). At most 30 entries are in force; over the cap the newest
  is refused and the existing ones stay valid. The class is derived by `effect_classifier`. Trust-root targets,
  `MAL-*` and malicious findings, compromise indicators, ranges, integrity findings and the other host checks are
  refused even when signed.
- An entry voids itself on a version change, a new advisory id, a fix it did not record, a severity rise or KEV, an
  evidence change, expiry, a missing or mismatched index row, or a bad signature. A void entry covers nothing, and
  the report gains a HIGH `integrity` finding naming it.
- `known propose` writes an unsigned proposal from a run's findings and prints the signing command. It never signs
  and never reads key material. `--from-note` migrates an operator note's text, which is how the 2026-11-01 zstd
  note becomes an entry. `--renews` keeps the lineage. The operator runs `known sign` outside agent sessions, then
  commits the index row. `known list` and `known remove` also exist. Code: `vulnscan/known.py` (format, refusals,
  signing, verification), `known_report.py` (loading, voids, grading), `known_cli.py`; `vulnscan-known` joins
  `action_ids.GATE_ACTIONS`. No entry is created by this change (K4 is not
  cleared).

### changed (WASM: native Windows is not supported for now)

- **Native Windows is not supported for WASM for now.** With WASM on, a render on native Windows now also prints and
  records a `wasm-windows-unsupported` advisory, next to `wasm-only-host`. It says what fails there: without an OS
  sandbox every read-only mount is a snapshot copy that needs `dir_fd` support, which Windows lacks, so any read
  grant refuses, and so does the Python guest even with a compute-only grant (its pinned `/lib` runtime is a
  read-only mount). Only JavaScript and raw modules with compute-only grants run. Use WSL, Linux or macOS. It is an
  advisory, not a refusal. The `--wasm-sandbox` help, the man page, `known-limitations.md` (whose old "keep Windows
  grants compute-only" workaround was wrong for Python), the WASM agent runtime guide and Sandboxing Guide Part IX
  say so.

### added (CI: live WASM tests on Linux and macOS)

- **The live WASM tests now run in CI.** Until now CI never installed wasmtime, so every live WASM test skipped.
  A new advisory `wasm-live` job on `ubuntu-24.04` installs bubblewrap and the pinned runtimes
  (`--wasm-install all`), checks that bwrap can start (and records whether the runner's AppArmor user-namespace
  restriction needed a remedy), and runs the live tests with wasmtime nested under bwrap. The `macos-seatbelt` job
  runs the same tests nested under Seatbelt. In both, `scripts/wasm_live_ci.py` fails the job when a test skips
  outside an explicit nodeid allowlist, and logs the R13 full-step timing (not gated on shared runners). The Linux
  claim is narrower than macOS: the nested network-deny and credential-deny cases are Seatbelt-only.
- `test_bwrap_unbound_path_is_unreadable` no longer passes when the guest never ran (before, a bwrap setup or exec
  error passed it): it fails unless `cat` itself reports the path missing, skips with the reason when bwrap cannot
  create its namespaces (which the `wasm-live` job treats as a failure), and binds `/lib64` so `cat` can run on
  x86_64.

### fixed (vulnscan: the scheduled jobs refuse an agentteams the deploy did not install)

- **A reinstall over the deployed venv no longer runs silently.** On 2026-11-01 a "latest release" `pipx install
  --force` of v1.0.4 (which has no `agentteams.vulnscan`) replaced the deployed main in the venv the launchd jobs
  run, and the next scheduled runs failed with `No module named agentteams.vulnscan`.
- `vulnscan-deploy.sh` now records the deployed commit in `<state>/deployed.json`. The new sourced
  `scripts/vulnscan-remediation/vulnscan-install-guard.sh` runs first in `vulnscan-daily-wrapped.sh` (daily and
  catch-up; not `--ensure-only`) and in `vulnscan-remediate-auto.sh`. It requires that the venv imports
  `agentteams.vulnscan` and, when a deploy was recorded, was installed from that commit's archive. Otherwise the job
  exits 4 with a desktop notification and `<state>/install-guard.json`. `--install` copies the guard; an installed
  copy from before it has no guard file and runs as before.

### added (vulnscan: `stage-image`, end-of-life base images)

- **`stage-image REPO`**: a new executor op that moves the Dockerfile `FROM` tag of an end-of-life official runtime
  image (`python`, `ruby`, `golang`, `php`) to a supported release line of the same variant, for example
  `python:3.9-slim` to `python:3.14-slim`: the newest supported line first released at least 90 days ago (S-10,
  `images.LINE_MIN_AGE_DAYS`, `runtimes.newest_aged_release`). `images.upgrade_tag` computes it for the report's "→"
  and the edit alike (the report's "→" for an end-of-life image now applies the same age rule). A full-patch tag
  becomes that line's latest release. New module
  `agentteams.vulnscan.image_fix`. It is constraint-relaxing (Rule 15), so **no existing grant covers it**: the
  operator signs a grant that names it (`grant sign --op stage-image`; `--op` has no default).
- It never touches `:latest` or untagged references (report-only), digest-pinned references, `ARG` defaults,
  OS-tagged variants, compose files, databases, `node`, `eclipse-temurin`, or private and unlisted images, nor any
  Dockerfile with a byte-order mark, a heredoc or an `escape` / `syntax` directive. Each such reference with a
  finding gets an `image-held` row with its reason; an unreadable manifest gets a note. `images.refs` now splits
  Dockerfile lines on `"\n"` only, as Docker does.
- The staging calls take one `mode` (`"fix"`, `"major"`, `"image"`; `executor_pr.resolve_mode`): `major=True` with
  any other mode raises `ValueError`.
- `validate_diff(..., mode="image")` accepts only those `FROM` tag moves (`image_fix.check_from_edit`, offline). It
  accepts no dependency file, and `stage-fix` / `stage-major` refuse any Dockerfile, so a base-image change is
  never combined with a dependency fix.
- Commit and PR: `security(image)!: MAJOR upgrade of end-of-life base images (<digest>)`, labelled `vulnscan-major`.
  The body says CI must build the image and run the tests. The results and the staged state carry `"image": true`.
- `close-superseded` closes only older PRs in the replacement's lane (`ops.lane_of`), so a base-image PR and a
  dependency PR never supersede each other.
- Futile retries are held per op (`retry_guard.IMAGE_FUTILE_DETAIL`). A Dependabot or Renovate docker PR holds its
  image back (D1).
- Fix plans mark a row `stage-image` where the op would move it. Agent guidance updated: template `invariant_core`
  v5 and `daily_remediation` v8, the run task, and the MCP `request` description.

### fixed (merge: `--shrink-allow` applies under `--shrink-policy=halt`)

- **A digest-matched `--shrink-allow` override now takes effect under `--shrink-policy=halt`.** The override
  released its section ("template update applied"), but that section's own notice still counted as a shrink, so
  halt refused the whole file and the override never applied. This repo's self-update hit it on
  `references/api-impact.reference.md`, whose only "lost" ref was the hook command v2 extends with `--strict-capable`.
- Halt now counts only notices for sections an override did not release, on both the real run and the dry-run
  preflight. **Unchanged (Rule 12):** a file with any other shrinking section is still refused whole, the released
  body still goes to its `.lost` sidecar, and overrides are still refused without a backup dir.

### fixed (merge: a fence unedited since generation is never shrink-preserved)

- **`--update --merge` no longer keeps a stale template body just because the new one "shrinks" it.** ops-team's
  `vuln-remediation` `daily_remediation` fence was byte-identical to the 2026-10-23 render, yet every later update
  preserved it (`lost concrete refs: failed, refused`: the old body backticked them, the v=6 body discusses them in
  prose), so the agent ran a nine-day-old workflow until an operator passed `--shrink-allow`.
- `build-log.json` now records **`fence_baseline`**: per file and fence, the SHA-256 of the fenced block agentteams
  *authored* (the written block when it equals this run's render, else the previous record; never a preserved
  hand edit). New module `agentteams.fence_baseline`. A shrinking fence whose on-disk block matches its record is
  replaced, its old body still goes to the `.lost` sidecar, and the notice reads `replaced: unedited since
  generation` (the dry-run plan reads `replaced`; `MergeResult.shrink_unedited`).
- **Unchanged, by design (Rule 12):** an edited fence, a fence with no record (every build log before this
  release, so the first update after upgrading still preserves), an interop projection marker, and any run with
  no backup dir (`--no-backup`: no sidecar) keep today's preserve behaviour.

### fixed (vulnscan: an unchanged off-registry lockfile entry no longer blocks `stage-fix`)

- **`manifests.check_lock_edit`** refused every lockfile entry resolved off the registry allowlist, even one the
  base already held unchanged, so after portal moved `xlsx` to 0.20.3 from `cdn.sheetjs.com` (the only fixed
  release, published only there) every `stage-fix` for portal was refused. An `https://` off-registry entry with
  a `sha512-` integrity now passes when it is identical to the base in every field (`resolved`, `integrity`,
  `version`, dependency maps, `bin`, `hasInstallScript`, …), in the same section and under the same path key. A
  new, moved, copied or changed off-registry entry, one without a `sha512-` integrity, and a plain-`http` or git
  one stay refused, and the edited lockfile may no longer repeat a JSON key anywhere (`json.loads` keeps the
  last copy; another reader might keep the first). npm `--package-lock-only` leaves such an entry alone without
  fetching it (checked with npm 11.19 against a local mock registry, the CDN unreachable).
- `check_lock_edit` now returns one note per kept entry (`"<rel>: unchanged off-registry entry kept: <key>
  <url> (sha512-…)"`). `executor.validate_diff` now returns `DiffCheck(changed, kept_off_registry)` (was the
  changed paths); `stage-fix` records the notes as `kept_off_registry` in its result and ledger row, and the
  `open-pr` body lists each under *Off-registry sources kept unchanged*, so such a PR never reads as
  registry-only.
- **`stage-major` is unchanged:** it still refuses an off-registry base outright (S1, `npm_off_registry`), since
  `npm install` re-resolves every `package.json` spec; tracked as `agentteams-remediation-log: stage-major-offregistry-base`
  (any relaxation needs its own `@security` review).

### fixed (vulnscan: `stage-fix` moves exact-peer groups and direct parents the audit fix leaves behind)

- On 2026-11-01 `stage-fix` found "nothing fixable without a major jump" for data-quality-monitor and
  traffic-file-enrichment-app although every fix was inside the declared ranges: `@vitest/coverage-v8` and `vitest`
  pin each other's exact version as peers (so `vitest` and `@vitest/mocker` could not move alone), and `express
  4.22.1` requires `qs ~6.14.0` (the fixed `qs` needs `express 4.22.3`, inside `^4.19.2`). `npm audit fix` without
  `--force` takes neither.
- **`npm_ops.npm_moves`** (new module `agentteams.vulnscan.npm_ops`; run by `fix_path` with `apply` after the audit
  fix, with `fix.npm_fix` / `fix.advisory_counts` passed in): for each package still vulnerable whose fix is inside its caret range, the new `agentteams.vulnscan.npm_groups` (`LockGraph`, read from the
  lockfile's own `dependencies` and exact `peerDependencies`, no built-in package list) names the packages to move
  together: the exact-peer group, or each direct parent with its group. Each runs as `npm update --no-save <names>
  --package-lock-only --ignore-scripts` (`npm_fix(..., update=)`, the audit fix's isolation, registry and cooldown;
  names must be plain package names; `install` with `update` raises `ValueError`), so `package.json` and its ranges
  never change. **Fail closed (security review):** no move runs outside the tools container, or when
  `manifests.npm_off_registry` finds a non-registry source in `package.json` or the base or current lockfile
  (`npm update <parent>` re-resolves that parent's spec). A move is kept
  only when it removes an advisory occurrence and adds none, else the lockfile is restored byte for byte;
  `manifests.check_lock_edit` still judges the result. Out-of-range fixes stay `major-held`.
- **Retry guard:** the dry-run fix plan names each such move in the row's note (and the section note says the step
  runs), so the plan digest `retry_guard` keys its hold on changes and the held repositories are retried once.
  `npm_groups.py` and `npm_ops.py` join the enforcement integrity set; `semver_line` moves to `npm_ops` (the workspaces
  check is `npm_major.in_workspaces`), and `manifests.npm_packages` / `npm_entry_name` are the one `packages` walk both readers use.

### fixed (vulnscan: `stage-major` is requested in the run that can use it)

- **`get_fix_plans` marks a plan whose next step is `stage-major`.** The executor serves requests after the agent's
  run, so the agent never saw, in its own run, the held `stage-fix` ("nothing fixable without a major jump") that
  makes `stage-major` applicable; it wrote "stage-major next run", and the next run requested `stage-fix` again
  (held), every day. `executor_guard.write_plan_levels` now also records `major_next` in `plan-levels.json`: a
  remediate-level repository whose last `stage-fix` failed that way and is still held at the current fix plan
  (`retry_guard.major_next_since`; no `stage-major` row since), with no staged fix, no `fix` row, and `major-held`
  rows `stage-major` can take (`executor_guard.stage_major_packages`: requirements pins, and npm packages
  `package.json` lists directly outside npm workspaces; transitive-only rows never mark). The MCP server heads
  such a plan with `stage-fix held since <date>: nothing fixable without a major jump → request stage-major`.
  The `daily_remediation` fence (v=7) has the agent request `stage-major` for it in the same run, with every
  existing guard kept. The executor still enforces every `stage-major` precondition itself.

### added (vulnscan: scan mirrors)

- **`scan_mirror`** (`vulnscan.json`, default `""`): the daily scan can read each repository's default branch from a
  detached worktree `<repo>.worktrees/<name>` that an operator job refreshes, instead of a checkout that may sit on
  an old feature branch. It is used only when `<state>/scan-mirrors/<date>.json` records it fresh today; findings,
  fix plans and the checkout-freshness row stay named after the checkout (new *Scanned* column). New module
  `agentteams.vulnscan.scan_mirror`.

### added (vulnscan: `stage-major`, automatic semver-major upgrades delivered as PRs)

- **`stage-major REPO`** (new executor op, `grant.OPS_V1`, `ops.REPO_OPS`): `stage-fix` with semver-major upgrades
  allowed (operator decision 2026-10-31: remediation is automatic, majors included, as PRs CI must pass). It is
  **constraint-relaxing** (Rule 15): only a grant that names it covers it; existing grants, and any grant naming
  only `stage-fix`, do not. `executor.stage_fix(repo, cfg, *, major=False)` serves both ops.
- **pip:** a vulnerable `==` pin may move to the smallest clean release on a new major (`fix_path(...,
  allow_major=True)`, `PinChange.major`). **npm:** a `major-held` package `package.json` lists directly has its
  `dependencies` / `devDependencies` spec raised to `^<fixed version>` in place (`agentteams.vulnscan.npm_major`,
  formatting kept) and the lockfile re-resolved by `npm install --package-lock-only --ignore-scripts`
  (`fix.npm_majors`, `npm_fix(..., install=True)`; same isolation and cooldown handling as the audit fix).
  Transitive-only majors stay held with a note; npm workspaces stay refused.
- **`validate_diff(..., major=True)`** accepts a `package.json` change only as raises of existing direct specs to
  `^X.Y.Z` (`npm_major.check_package_json_edit`), and the lockfile root's dependencies only mirroring it
  (`manifests.check_lock_edit(..., manifest=)`); `stage-fix` still refuses any `package.json` change. A
  `stage-major` change with no major upgrade in it is refused (request `stage-fix`).
- **Commit and PR:** `security(deps)!: major upgrade of known-vulnerable dependencies (<digest>)` with each
  package `old → new` and a `BREAKING CHANGE:` footer; the staged state records `"major": true`. `open-pr` titles
  it `security(deps)!: MAJOR upgrade ...`, says the upgrade may need code changes and that CI must cover it, and
  labels it `vulnscan-major` (created when missing; a label that still cannot be applied never fails the PR). The
  PR text and `gh pr create` moved to the new `agentteams.vulnscan.executor_pr`. Branches stay
  `vulnscan/<YYYYMMDD>-<digest>`.
- **Fail closed (security review):** `npm install` under `stage-major` is refused unless the tools container is
  active and the base `package.json` / lockfile name only registry sources (`manifests.npm_off_registry`); an npm
  error or unchanged lockfile after the `package.json` raise refuses the whole stage. Every executor PR body now
  says it may be merged automatically once every check, a test check included, passes (the operator's auto-merge
  job), so CI must cover it. `ExecError`, the git identity and the gh environments moved to the leaf module
  `agentteams.vulnscan.executor_env` (re-exported by `executor`), ending the `executor` ↔ `executor_pr` import
  cycle.
- **No duplicate PRs (D1):** before `stage-fix` / `stage-major` stage a change, and again at `open-pr`, the
  executor lists the repository's open PRs (`agentteams.vulnscan.open_prs`, read-only `gh pr list --state open`).
  A package that a non-`vulnscan/*` PR (Dependabot, Renovate, a person) already updates, by its title or
  `dependabot/` / `renovate/` branch, is left to it (`pr-held`, "left to #227"; `fix_path(..., skip=)`). When
  nothing remains: `an open PR already updates <names> (#227, #228); not duplicated` (never held as futile).
  Staging ignores a gh failure; `open-pr` fails closed. The staged state records `packages` and `left_to_prs`;
  the PR body lists them.
- **`retry_guard`:** the futile-retry hold is keyed on the op, so a held `stage-major` never holds `stage-fix` and
  vice versa; `stage-major` records `nothing fixable even with a major upgrade` (`MAJOR_FUTILE_DETAIL`), never
  "nothing fixable without a major jump". The `stage-fix` hold now points at `stage-major`.
- **Agent guidance** (`vuln-remediation.template.md` `invariant_core` v4, `daily_remediation` v6; the run task;
  the MCP `request` description): request `stage-major` only for a repository whose fix plan shows `major-held`
  rows and whose `stage-fix` found nothing fixable, and always on its own, never mixed with a non-major fix. The
  MCP server refuses a `stage-major` for a repository with a staged fix, as for `stage-fix`.

### fixed (fleet: the pre-update snapshot goes to a ref, never onto the checked-out branch)

- **`fleet._git_snapshot`** no longer runs `git commit` on the workspace's current branch. Run weekly against
  live checkouts, that left local-only `chore(fleet): pre-update snapshot` commits on default branches
  (data-quality-monitor 10, traffic-file-enrichment-app 17, colorado-collectors 4, …) while the real updates
  arrived upstream as merged PRs, so the branches diverged and could no longer fast-forward. The snapshot is now
  a commit built in a temporary index and kept under `refs/agentteams/fleet-snapshots/<UTC time>-<workspace
  hash>`: the branch, `HEAD`, the index and the working tree are untouched, no commit hook runs, a repository with no
  commit yet is handled, and two workspaces in one repository get two refs. Since no pre-commit secret scanner
  sees a ref, a workspace whose changed agent files hold a high-severity credential finding (`agentteams.scan`)
  gets no snapshot, and a dirty workspace left without one is SKIPped, never updated. A post-update tree that cannot be built marks the target REVIEW. Snapshot commits already on
  branches are not rewritten; each repository cleans those up on its own.
- **Diff analysis is tree to tree** (`fleet._worktree_tree`; `_git_diff`, `_user_editable_deletions` and
  `_classify` take the post-update tree): a file untracked before the update no longer counts as deleted, and a
  file the update creates is now seen.
- **`--fleet-allow-no-verify`** has no effect (accepted so invocations keep working); its help, the man page and
  the CLI reference say so. The fleet API reference's rollback no longer suggests `reset --hard`.

### added (vulnscan: unpinned Python requirements are checked by range, off by default)

- **`agentteams.vulnscan.specifiers`** (new, stdlib): a minimal PEP 440 specifier set as version intervals
  (`>=`, `<=`, `<`, `>`, `!=`, `~=`, `==`, `==x.*`; pre-releases excluded unless named) and `judge`, which
  intersects it with an advisory's affected ranges: the whole allowed range, part of it, or none.
- **`engine.scan_path(..., unpinned_ranges=False)`** and **`scan --unpinned-ranges`**: a `requirements*` file
  with only ranges, or a `pyproject.toml` with no lock, has each direct requirement checked against every
  advisory OSV holds for its name (`osv.package_ids`: a name-only `querybatch` query that omits the `version`
  key; `osv.affected_intervals`: a new walker for `introduced` / `fixed` / `last_affected` / `limit`,
  open-ended ranges and `versions[]`; an unknown event or a `GIT`-only range is "not judged", never clean).
  Findings are a new kind, `range` (`Finding.spec`, `Finding.partial`; `version` stays empty and the
  summary's Installed column blank). A whole-range finding has the advisory's severity; a partial one is
  capped at MODERATE, after `unscored_as` (`Report.apply_unscored` now covers `range` findings); a range
  overlapping a `MAL-*` record is CRITICAL but not malicious (no install is confirmed). The manifest stays
  unscannable ("ranges checked against advisories: N direct requirement(s); …"); caps of 500 names and 2,000
  advisory records per scan become `partial:` coverage notes; an OSV failure is a feed error.
- **Egress:** it sends unpinned direct requirement names to OSV when `unpinned_ranges` is on; never to PyPI.
  `private_packages` names, and whole files that name a package index (`--index-url` / `-i` /
  `--extra-index-url`, also through `-r` / `-c` includes; poetry, uv and pdm sources in `pyproject.toml`), are
  withheld (`"<repo>: <file> (private index)"`). When any requirements file or `pyproject.toml` of a repository
  names an index (or cannot be read or parsed), every unpinned-range file of that repository is withheld too
  (security review P-s1). Requirements files and `pyproject.toml` over 64 MiB are not read.
- **Exit code:** range findings count toward `--fail-on`. With the feature on, a whole-range HIGH finding makes
  `scan` (and the daily run) exit 1 where it exited 0 before; partial-range findings stay at most
  MODERATE, below the default `high`.
- Range findings are never routed to a fix (`stage-fix` edits only `==` pins); `summary.md` lists the
  lower-bound raises under "Requirement ranges — plan-only (no staged edit)". The *Remediation effectiveness*
  fixed/new counts leave them out and count them on their own line.
- **`vulnscan.json` key `unpinned_ranges`** (boolean, default `false`): the daily run passes it to `scan_path`.

### vulnscan (container base images: support status and pinning)

- **New `agentteams.vulnscan.images`.** `scan_path` now reads each Dockerfile's `FROM` lines (multi-stage,
  `--platform`, `ARG` defaults before the first `FROM`, labelled "ARG default; `--build-arg` may override") and each
  compose service's `image:` (build services skipped), and judges the base image: official `python`, `node`, `php`,
  `ruby`, `golang`, `eclipse-temurin`, `openjdk` (deprecated, LOW), `amazoncorretto` (`java-corretto`), .NET on
  `mcr.microsoft.com`, `nginx`, `postgres`, `mysql`, `mariadb`, `redis`, and `ubuntu` / `debian` / `alpine` /
  `amazonlinux`. An end-of-life release line is HIGH; a full-patch tag missing a security release of its line is
  HIGH (a full-patch tag is never rebuilt, so the image keeps the vulnerable version); a full-patch tag otherwise
  behind its line is MODERATE; `latest` or no tag is LOW; floating tags (`python:3`, `lts`) are listed as not judged, never fine. The OS in a tag (`-bookworm`,
  `-jammy`, `-alpine3.18`) is judged for any public image, so `mcr.microsoft.com/playwright/python:v1.57.0-jammy`
  gets Ubuntu 22.04 judged. Private-registry and local images are not judged and never named; only endoflife.date
  slugs leave the machine.
- **Image contents are still not scanned.** Each container manifest stays unscannable with the reason
  `unsupported ecosystem: container images (layer contents not scanned; base image support status checked)`;
  coverage states are unchanged.
- **Findings of kind `image`** show as "base image" in `summary.md`. The fix plan lists them under
  `## base images: <file> — plan-only (no staged edit)` (`FixResult.image_plan`, dry run only); nothing edits a
  Dockerfile or compose file, and `executor.validate_diff` refuses such a change.
- **Fleet-wide effect:** the next `daily` run adds base-image findings for every enrolled repository with a
  Dockerfile or compose file (for example `python:3.9-slim` is HIGH), and an unreachable endoflife.date now also
  makes those repositories' scans partial (exit 3).
- **An endoflife.date outage is paid once per slug.** A slug whose v1 and v0 reads both fail is remembered as
  failed for the rest of the run (`runtimes._eol_cycles`), so later image references and runtimes on it are
  reported unchecked at once instead of each waiting out both timeouts (security review I-s1).

### added (vulnscan: Go, pnpm, Bun, RubyGems, Gradle and NuGet lockfiles are scanned)

- New `agentteams.vulnscan.lockfiles` (stdlib only): `go.mod` (`require` with `replace` applied; Go stdlib not
  judged, go < 1.17 and `go.work` noted), `pnpm-lock.yaml` v6/v9 (a restricted line reader, no YAML library;
  conservative dev scope), text `bun.lock` (JSONC), `Gemfile.lock` (rubygems.org gems), `gradle.lockfile` (Maven
  `group:artifact`) and NuGet `packages.lock.json`. A hostile or malformed file (an unusual name or version, an
  unknown lockfile version, over 64 MiB) is unscannable and never raises.
- Fixes for them are plan-only: `fix.plan_lockfile` writes each tool's command under
  `## <label>: <lock> — plan-only (no staged edit)`; `executor.validate_diff` refuses a change to any of them and
  `executor_guard.refuse_plan_only` refuses a `stage-fix` where they are all a repository has.
- Discovery: `go.mod` is scanned and `go.sum` beside it is no longer listed (alone it stays unsupported, `Go (go.sum
  without go.mod)`); `bun.lock` now covers a `package.json` like `pnpm-lock.yaml`; `bun.lockb` stays unsupported.
- `versions.version_key` orders Go pseudo-versions, RubyGems `.pre`, Maven qualifiers (`M`, `SNAPSHOT`, `RELEASE`,
  `FINAL`, `GA`, `SP`) and NuGet four-part versions. `project_policy.is_private` stays case-insensitive for them.
- Private names stay local without a brief (new `agentteams.vulnscan.private_sources`, security review): Go modules
  matching `GOPRIVATE`/`GONOPROXY`/`GONOSUMDB` (environment, then `go env` from `/` with `GOTOOLCHAIN=local`; Go's
  prefix-glob rule), every NuGet package of a repository whose `nuget.config` (in it or a parent within the scan
  root) names a non-nuget.org source, and pnpm/Bun names in an `.npmrc` scope with a non-npmjs registry are
  `withheld` by `scan_path` and `fix_path` and never sent to OSV.
- **`gradle.lockfile` is opt-in** (`scan --gradle-lockfiles`, `scan_path(gradle_lockfiles=True)`,
  `fix_path(gradle_lockfiles=True)`): nothing tells a private Maven repository from Maven Central, so by default it
  is unscannable, "gradle.lockfile not read (opt-in: …)". The daily run has no config key for it yet, so it never
  reads one.

### added (vulnscan: every common lockfile is detected)

- `manifests.discover` now lists `Package.resolved` (SwiftPM), `Podfile.lock` (CocoaPods), `pubspec.lock` (Pub),
  `mix.lock` (Hex), `bun.lock` / `bun.lockb` (Bun), `deno.lock` (Deno), `renv.lock` (CRAN), `stack.yaml.lock` /
  `cabal.project.freeze` (Hackage), `conan.lock` and `vcpkg.json` (C/C++), a Julia `Manifest.toml` next to its
  `Project.toml`, and `Gemfile` / `conanfile.*` without their lockfile. Each is reported `unsupported ecosystem:
  <name>`, so a repository holding only these is in the coverage state *unsupported ecosystem* (Rule S-VM reports
  it), never *nothing to scan*. None of them hides a `package.json` or `pyproject.toml` beside it.
- `composer.json` and `Cargo.toml` without their lockfile are reported unscannable ("without a lockfile", with the
  command that writes one), as `package.json` already was; a Cargo workspace member is covered by the root's
  `Cargo.lock`.

### vulnscan (a runtime product table: more runtimes, OS releases, unknown kinds reported)

- **`runtimes.PRODUCTS`** replaces the hard-coded Node.js/PHP/Python list. Each row is a frozen `Product`: the
  endoflife.date slug, the release-line rule (a part count, or a `cycle_fn` override), the security-release feed
  and the local `Probe`s. New kinds: `ruby`, `go`, `java` (judged on Eclipse Temurin's support dates and labelled
  so; `1.8.0_x` is line `8`), `java-corretto` (`amazon-corretto`, chosen by image name), `dotnet` (one item per
  installed runtime), `nginx`, `openssl` (`1.1.1` is its own line), `postgresql`, `mysql`, `mariadb`, `redis` and
  `docker` (`docker-engine`, server version only). Products without a security feed get `eol` and MODERATE
  `behind-patch` only, and their detail says "no upstream security-release feed; judged on end-of-life and latest
  patch only". `EOL_PRODUCT` stays as a derived dict; new public `cycle_of(kind, version)`.
- **`runtimes.OS_PRODUCTS`, `OS_CODENAMES` and `evaluate_os(os_id, version_id, today=None)`** judge an OS release
  (os-release `ID` or image name; Debian and Ubuntu codenames) on its release line alone.
- **`engine.local_runtimes`** runs every `PRODUCTS` probe found on `PATH` (stdout, stderr or both; 20 s timeout,
  `engine.PROBE_TIMEOUT`). `_version_of` is unchanged for its callers. A binary that is not the product
  (LibreSSL's `openssl`) or whose version cannot be read is unscannable; `mysqld` is judged as MariaDB or MySQL
  from its output.
- **An unknown `RUNTIME` kind is reported** under `unscannable` ("runtime kind <kind> not judged by this vulnscan
  version") instead of being dropped silently. An unknown release line or slug stays `unchecked`, never `ok`.
- **Fleet-wide effect:** the next `daily` and `runtimes` run judge every new product found on this machine, so new
  runtime findings can appear. A slug or release-line format endoflife.date does not use leaves that product
  `unchecked` (a feed error, exit 3) until the table row is corrected; the operator's verification script checks
  every slug before merge.
- Docs: `api-reference/vulnscan.md` (`runtimes` section with the product table, `local_runtimes`, the config and
  command tables).

### vulnscan (server kit: more runtime and server-software probes, package origin, OS release and ESM check)

- **`L1-audit.sh`** emits `RUNTIME` lines for `nginx`, `openssl` (LibreSSL is emitted as `libressl` and reported
  as not judged), `postgresql` (the server binary; `psql` only when none is found), `mysql`/`mariadb` (from
  `mysqld`/`mariadbd` output), `redis`, `ruby`, `go` (`GOTOOLCHAIN=local`), `java`/`java-corretto`, `dotnet` (one
  line per runtime version) and `docker` (server version over the local socket only; no socket access is a plain
  `INFO` line, never a `HOSTCHECK`). Each probe only prints a version, runs under `timeout 10` where `timeout`
  exists, and reads `/dev/null` as stdin; a binary is run by its found path and reported by its resolved one.
- **Package origin.** A dpkg- or rpm-owned binary's manager is `pkg:<package>` only when the installed version
  comes from an allowlisted distro archive host (`apt-cache policy`'s `***` block; `dnf -C repoquery --installed
  --qf '%{from_repo}'` or `yumdb`, resolved through `/etc/yum.repos.d`). Anything else, including a status-only
  version such as a local `.deb`, is `repo:<host>:<package>` or `repo:unknown:<package>` and is judged against
  upstream versions. Ubuntu universe/multiverse packages are `pkg:<package>:universe`. This also applies to the
  existing php/node/python lines.
- **`OSREL`** (`ID`, `VERSION_ID`, `PRETTY_NAME`; `/etc/os-release` is now parsed, never sourced) and, on Ubuntu,
  **`ESM`** (esm-infra, esm-apps from `/var/lib/ubuntu-advantage/status.json`; `pro status` is never run).
  `engine.scan_inventory` judges them: an end-of-life release is a HIGH `host` finding named `os-release`; an
  Ubuntu release past standard support is HIGH without esm-infra, LOW with it, and MODERATE with it when a
  universe runtime is present without esm-apps; an unknown `ID` is unscannable. An audit from an older kit has no
  `OSREL` line and no OS result. New `runtimes.os_extended_support()`; endoflife.date's extended-support dates are
  now read with each release line.
- **`server_fixplan`**: an `os-release` finding gets its own section before the commands, "plan an OS release
  upgrade; no kit lever applies"; non-Node runtimes in the L3 section say "upgrade through the package manager or
  the vendor (no kit lever)". The kit's `--apply` paths are unchanged.
- **Fleet-wide effect:** after the kit is re-staged, the next audit of each host can add OS release findings and
  judge third-party-repository installs (nginx.org, PGDG, NodeSource, docker-ce, PPAs) that were `distro` before.
- Workstation version probes run from `/` with `GOTOOLCHAIN=local`, an empty `GOFLAGS`, `DOCKER_HOST` pinned to the
  local socket and `DOCKER_CONTEXT` dropped, as `L1-audit.sh` does on a host (security review R-s1).
- `L1-audit.sh` runs `apt-cache policy` with its binary caches off, and its header states the one write a root run
  may still make: `dnf -C repoquery` may append to dnf's own log (security review R-s2).
- An Ubuntu release past standard support whose extended-support (ESM) data is unknown is HIGH, "ESM state
  unknown", whatever its `ESM` line says: unknown never grades as covered (code-hygiene R3).
- Tests: fake-binary L1 harness for the new probes, origins, `OSREL`/`ESM`; a read-only grep over `L1-audit.sh`
  (no service, install, `/etc` write, `pro` or network verb). Docs: `api-reference/vulnscan.md`, the remediation
  guide's kit table. The integrity manifest is re-recorded; the kit's own sha256s are computed at staging time.

### security (research hardening, follow-up to the briefing PR)

- **`fetch_text` / `fetch_text_and_date` close the DNS-rebinding window.** The host is resolved once, every
  answer must be public, and the request goes to one of those vetted addresses (up to 3, tried in order only on a
  connection failure or connect timeout) while the `Host` header, TLS SNI and certificate verification stay on
  the hostname. httpx no longer resolves the name a second time, and redirects are still not followed. Through an
  HTTP(S) proxy set in the environment the fetch now fails closed rather than resolving the name again (verified
  against httpcore 1.0.x, whose tunnel ignores the SNI hostname, so the certificate is checked against the IP; an
  `https://` proxy fails the same way, since the SNI hostname is spent on the handshake with the proxy).
  `NO_PROXY` is matched against the IP. One `UserWarning` per process says so when such a proxy applies; SOCKS
  proxies keep the hostname and are not warned about.
  `browser_fetch` keeps the residual: Chromium does its own DNS lookup after `is_public_https`.
- **The research-cache `git check-ignore` probe runs hardened** through `git_exec.run_git` (no `core.fsmonitor`,
  no hooks), with `GIT_DIR`, `GIT_WORK_TREE`, `GIT_INDEX_FILE`, `GIT_COMMON_DIR` and the `GIT_CONFIG_*` injection
  variables stripped, so it cannot be pointed at another repository or handed extra config.
- **The audit prompt fences evidence as data.** `research.verify` puts each claim's evidence under
  `RETRIEVAL_CONTENT_AUTHORITY` inside explicit fences, the way `briefing` fences a page for its digest.
- **The `research` extra now requires `pypdf>=6.21.2`** (was `>=4.0`). Earlier releases are affected by
  CVE-2026-115572, CVE-2026-115580 and CVE-2026-115585 (denial of service when parsing a malicious PDF) and
  CVE-2026-113786. Adopted under the S-10 scan-remediation carve-out: 6.21.2 is inside the 14-day cooldown, and
  the vulnerability scan confirmed the finding.

### added (research hardening, follow-up to the briefing PR)

- **`research.verify.audit_claim_pairs(pairs, chat_fn, lens="adversarial")`** audits each `(Claim, evidence)`
  pair against its own evidence, so identical claim texts from different sources are no longer audited against
  each other's pages. Each `Verdict` holds the pair's own `Claim` object (map back by identity). `audit_claims`
  now delegates to it, and `build_briefing` audits all claims in one `audit_claim_pairs` call (one critic request
  per claim).
- **Perspective coverage in `research.news`:** `PerspectiveSet`, `Coverage`, `gather_perspectives` and
  `perspective_summary` record whether a contested news claim has a second allowlisted news outlet behind it, and
  say "single source" when it does not. Other outlets are named "also covered by", never "reported by". Search
  is injected (`search_fn`); an `httpx.HTTPError` or `OSError` from it degrades to single-source.
  `gather_perspectives` raises `ValueError` on an unknown `kind` or a `k` that is not a non-negative int, and is
  the one `news` function that sees claim text: it sends that text to the caller's `search_fn` (a third-party
  search engine with `web_search`), so sensitive claims must not be passed. Adds
  **`ReputableSourceAllowlist.classify(hit)`**, the public per-hit allowlist filter (domain and path scope).
- **`agentteams.scan.match_injection(line, previous_line="")`**, a public per-line S-5 / C-1 matcher for
  non-agent text with no front-matter or code-span exemption. `research.screen.scan_read_content` uses it
  instead of its leading-newline `scan_content` workaround. `scan.py` is re-pinned in
  `references/enforcement-integrity.json`.
- **`memory_index.build_memory_index_from_texts(texts, *, project_name="", framework="", jsonl=None)`** builds a
  schema-identical index from in-memory id→text mappings (ids stored verbatim as `path`; `source_mtime` 0.0;
  each document marked `"origin": "text"`).
- **`research.cache.user_cache_dir()`**, the base per-user research cache directory shared by every project;
  `cache_dir()` falls back to a per-project subdirectory of it, never the base itself (see *changed*).

### fixed (research hardening, follow-up to the briefing PR)

- **The anti-fabrication backstop no longer downgrades a real refutation over an inflection** ("models" against
  "model"). Words are compared after conservative folding of ASCII alphabetic, non-acronym tokens; digits and
  acronyms never fold, and a word absent from the evidence in every form is still rejected. `-ed` and `-ing` fold
  to separate keys (`stem~ed`, `stem~ing`), distinct from each other and from the bare stem, so a correction that
  only changes tense or aspect is still downgraded to `"survived"`.
- **`feature_audit.run_proof` runs proofs with `sys.executable`**, not the `python` on `PATH`, which could belong
  to another project's venv. When that interpreter lacks pytest, the proof is reported as `HARNESS-BROKEN`
  naming the interpreter, instead of a `FAIL` per row.
- **`briefing` labels contested news claims.** A claim the digest marks `contested` from a news source gets
  `perspective_summary`'s single-source wording ("contested characterization, single source: no second outlet
  found"), capped at 120 characters (a label that would clip drops the date and keeps "contested
  characterization, single source"); no second outlet is searched for.
- **The test suite tests the tree it is run from.** `tests/conftest.py` puts its own tree first on `sys.path`
  and `PYTHONPATH` (so subprocess tests import it too); if another copy of `agentteams` was already imported,
  the run stops with exit code 4. Running from a git worktree no longer silently tests the main checkout.
- SSRF-guard tests in `test_research_search.py`, `test_research_browser.py` and `test_live_probes.py` stub
  `socket.getaddrinfo`, so they pass offline.

### changed (research hardening, follow-up to the briefing PR)

- **The research cache no longer defaults to a path git could commit.** Without `AGENTTEAMS_RESEARCH_CACHE_DIR`
  it uses `references/research-cache/` only outside a git work tree or when `git check-ignore` confirms the path
  is ignored; otherwise a per-project subdirectory of the per-user cache directory
  (`$XDG_CACHE_HOME/agentteams/research`, `~/Library/Caches/agentteams/research` on macOS, else
  `~/.cache/agentteams/research`), named by the first 16 hex digits of the SHA-256 of the resolved repository
  root (or the working directory), with one warning per process. One project's entries are never served to
  another. Any git error counts as "not ignored".
- **Memory index format v3 (`INDEX_FORMAT_VERSION = "json-bm25-postings-v3"`): `.jsonl` sources index one
  passage per record** (max 20), and a JSON-object record contributes its string values (`text`, `content`,
  `message` first) rather than its raw JSON. Their passages, tokens and lengths differ from before (JSON keys are
  no longer indexed); other sources are unchanged. `is_index_stale` skips documents marked `"origin": "text"`
  (built by `build_memory_index_from_texts`) and treats an `index_format_version` mismatch as stale, so a v2
  index is rebuilt once. The incremental updater declines a version mismatch
  (`index_format_version_mismatch`), which falls back to a full rebuild.
- Tests honour `AGENTTEAMS_TEST_INSTALLED=1` to test an installed package: `tests/conftest.py` then skips the
  source-tree path insertion and the import-location guard.
- `.github/CONTRIBUTING.md` documents running tests from a worktree, the DNS-stub convention, and building
  prompt-injection test payloads at runtime.

### added (research: topic briefings)

- **`agentteams.research.briefing.build_briefing`** (async) composes the package into a topic briefing: rated
  outlets, web and scholarly sources found from the topic alone (no link-following); `is_public_https` before
  each fetch; `scan_read_content` on every page and every digested claim; a caller `chat_fn` digest into a fixed
  claim shape under `RETRIEVAL_CONTENT_AUTHORITY`; an audit of each claim against its own page with a caller
  `critic_fn` (one `audit_claim_pairs` call, one critic request per claim, since the research hardening
  follow-up above); and cross-domain corroboration (`single_source`). It returns `Briefing` / `BriefingClaim` /
  `BriefingStats` in memory; storage and expiry are the caller's. `Retriever` injects the network for tests.
  Ported from masterTeacher's briefing tool (nx1f N21), after LingoFriend's dossier pattern.

### added (research: a read-content screen for fetched pages and retrieved passages)

- **`agentteams.research.screen.scan_read_content` and `is_inert_read_content`** screen C-4 read content before a
  model reads it, or after a model has summarised it. They are built on `agentteams.scan.match_injection` (the
  per-line matcher behind `scan_content`), so the S-5 and C-1 patterns and their normalisation are shared, but
  with no front-matter or code-span exemptions. `is_inert_read_content` returning `True` means no pattern
  matched, not that the content is safe; read content stays inert data (C-4). They add
  model-directed phrases ("system prompt", "tell the user" ...) that agent files may legitimately contain, plus
  caller `extra_patterns`. `scan.py` (a pinned enforcement module) was unchanged by this entry; the research
  hardening follow-up above adds the public per-line matcher `scan.match_injection` that the screen now uses,
  and re-pins `scan.py`. From masterTeacher's briefing tool (nx1f N21, @security condition 2).

### fixed (research: the SSRF guard checks every address a host resolves to)

- **`agentteams.research.search.is_public_https`** now resolves with `socket.getaddrinfo` over IPv4 and IPv6 and
  refuses a URL if ANY answer is not globally routable unicast. Before, it checked only the first IPv4 answer
  (`gethostbyname`), so a host with a private AAAA record or a second private A record passed, as did shared
  CGNAT space (100.64.0.0/10) and multicast. IPv4-mapped IPv6 answers, NAT64 (`64:ff9b::/96`), 6to4 and Teredo addresses are judged by the IPv4 address they carry, and an explicit denylist stands beside `is_global` so the guard does not depend on one Python release's special-range table. The
  browser's per-request route guard inherits the fix. The DNS-rebinding window between the check and the fetch
  is closed for `fetch_text` by the research hardening follow-up above (the browser keeps it, documented). Reported from masterTeacher's briefing tool (nx1f N21, @security condition 5).

### fixed (vulnscan remediation runner: the agent window was never passed)

- `vulnscan-remediate-auto.sh` built `--agent-since`/`--agent-until` with a Python snippet that used single quotes
  inside the script's single-quoted `python -c` string. Bash ended the string early, Python raised `NameError`, and
  `2>/dev/null || true` hid it, so `remediation.md` never got its "Agent run (executor rows)" section (found in the
  2026-10-30 re-run). The snippet now uses double quotes only and no longer hides its errors. A new test runs the
  tracked script's own fragment under bash. Re-run `vulnscan-remediate-auto.sh --install` after deploying.

### fixed (vulnscan: an unreadable ledger key is a clear refusal, not a crash)

- **`vulnscan.ledger`:** when the ledger key exists but cannot be read (a sandbox, a permission), `vulnscan
  review`, `halts` and every ledger read failed with a `FileExistsError` traceback: `Path.exists()` reads an
  unreachable file as missing, and the key was then created with `O_EXCL`. It now raises `LedgerKeyError`
  ("… cannot be read (…)"), which the executor already refuses on as a ledger integrity failure, and it never
  creates a second key over one it cannot see. A key another process creates between the check and the create is
  used instead of failing, and a key that is not exactly 32 bytes (empty after an interrupted create, or damaged) is
  refused instead of being used as an empty HMAC key. Integrity manifest re-recorded.
- **Filing conventions:** `references/agentteams-remediation-log.csv` is labelled *ignored here (local operational
  log)*, matching `.gitignore`, which deliberately keeps it out of the public release; it had been labelled
  *tracked*.

### added (API Impact Review: a pre-commit hook plus review, audit and revision of what a change touches)

- **`agentteams.api_impact`** detects API impact from git alone: Python modules and public symbols (functions,
  classes, public methods, `__all__`) added, removed, renamed or re-signed; `add_argument` options and
  `add_parser` subcommands; `*.schema.json` changes; and other tracked files added, removed or renamed outside
  docs, tests and work records. `status` computes each commit's review state since the branch base (merge-base
  with the default branch; the unpushed commits on the default branch; never a pass without a base). A commit
  is reviewed when its stable patch-id has a ledger file in `references/api-impact-reviews/` committed at `HEAD`;
  `record --note` writes those files (a self-attestation, visible in the PR). `status` also prints an audit
  checklist of the files that mention each changed name.
- **The `pre-commit` hook** gains an API-impact step (all teams; `git_hooks._render_hook_block`): it prints the
  staged impact and fails the commit only in opt-in strict mode (below). It needs Python 3.11+ and runs with
  `-P`. In the agentteams repository, `git config agentteams.regenerateMan true` also makes it regenerate and
  stage `agentteams.1` when the parser changes.
- **API documentation mapping** (`doc_pages`, `doc_status`, `DocStatus`): each impactful Python module is
  matched by name to its tracked `*.md` pages (stem, case-insensitive, `-` read as `_`; symlinks,
  dot-directories, the scratch, test, work-summary, reference and agent directories, `*/expected/` and
  index/readme/changelog pages left out). Each module is `updated`, `not-updated` or `no-page`, with the added
  names its pages do not mention (`undocumented`) and the removed names or modules a page still mentions
  (`stale`). CLI options are not mapped. The hook prints an `API docs` line per module that needs attention
  (at most 10).
- **`status` API docs:** each unreviewed impactful commit gets an `API docs:` block, with a page counted as
  updated when that commit or a later one in the range changed it (`CommitStatus.docs`; `--json` lists every
  module). Exit codes are unchanged.
- **Opt-in strict mode:** with `git config agentteams.apiDocsStrict true`, a commit that leaves a module's
  page not updated, or adds a public module with new public names and no page, fails (`--pre-commit` exits 3;
  new `pre_commit_check(repo, *, strict_capable)` returns `(message, blocked)`). The hook passes
  `--strict-capable` and fails only on exit 3; a hook installed earlier cannot block and prints a re-install
  notice instead. Bypass with `git commit --no-verify` or `git config agentteams.apiDocsStrict false`.
  `references/api-impact.reference.md` `api_impact` fence v2.
- **Orchestrator:** a new **API Impact Review** sub-protocol (scope → review and update the API → audit the
  related infrastructure → revise → record) and Workflow 11 gate **6b**, which runs before the push and keeps
  the session open as *API review pending* until the branch's impactful commits are reviewed
  (`available_workflows` v10, `routing_table_rows` v6). New always-emitted `references/api-impact.reference.md`.
  `@module-doc-validator`'s Change Impact Analysis takes the reported names as its scope.
- Docs: `api-reference/api-impact.md`, the git-hooks page and figure, and the user guide.

### added (Operator Decision Query: decisions go through the interactive picker)

- **Operator Decision Query**, a new orchestrator sub-protocol (`available_workflows` fence v9, routing row in
  `routing_table_rows` v5) backed by a new always-emitted `references/operator-decision.reference.md`. A decision
  only the operator can make is put through the host's interactive selection interface (`AskUserQuestion`,
  `vscode/askQuestions`, `ask_user`, `request_user_input`). The agent offers its 2–4 best options with the
  recommended one first and a consequence line for each. Without a picker it asks with a numbered list in the
  same shape. The agent holding the operator's session asks (normally `@orchestrator`); subagents return the
  decision to whoever spawned them. An answer never clears a HALT, replaces a clearance or widens a capability.
  Non-interactive runs log the question to the escalation log, never assume an approval, and take the
  recommendation only when it is reversible. Workflows 0, 0C, 12 and 14, `@pr-manager`'s disposition prompt
  (fence v2) and `@security` Rule S-4 (fence v20) hand their operator decisions to it.
- Not in this release: a canonical `ask` capability that would grant the picker tool to a scoped orchestrator
  (`claude --agent`, a VS Code custom agent). Until then a scoped orchestrator uses the numbered-list fallback.

### added (Workflow 0C: complex-task metaplans) · changed (sandbox handoffs: running the script is the approval)

- **Workflow 0C (Complex-Task Metaplan)** in the orchestrator template (`available_workflows` fence v8, routing
  row in `routing_table_rows` v4). A request with two or more separable items gets one development or
  remediation plan per item, then a metaplan (`<meta-slug>.metaplan.md` + `.metaplan.steps.csv`, one row per
  item plan) that schedules them with `agentteams.parallel_plan`. The metaplan **and every plan it targets** are
  audited by `@adversarial` and `@conflict-auditor` and revised before anything is implemented; then the
  metaplan is implemented in rounds that keep each item plan's per-step audit. Workflow 0 step 5 hands complex
  requests to it, and the parallelization reference gains a *Metaplans* section.
- **Sandbox handoff scripts no longer prompt unless they are destructive.** `HandoffSpec.confirm` and the spec's
  `confirm` key now default to `false`: reading the script and running its command is the operator's approval.
  A destructive script still asks one `y/N`, on top of the `@security` clearance recorded before it was written.
  Because an unprompted script must not be mislabelled, destructiveness is now also **derived from the
  commands** (`sandbox_handoff.destructive_commands()`): a spec whose steps delete, force-push, reset, rewrite
  history, or run a destructive `gh`/`agentteams` mode is refused unless it is marked `destructive` with a
  clearance. Every script now prints its purpose before the first step (it used to print only inside the prompt). The
  sandbox-handoff reference (fence v2) and the orchestrator's handoff step also say a script holds **only** the
  operations the sandbox refused; everything the agent can do itself stays with the agent.

### vulnscan (remediation runner: wait for the day's agent run)

- `vulnscan-remediate-auto.sh` no longer acts on a day as soon as its folder exists. `summary.md` is written
  before the daily run's agent phase, so a tick in between ran remediation and set `remediation.done` before
  the agent ran, and fixes approved later waited a day (2026-10-30: remediation 09:01, agent 09:03–09:05). The
  job now waits while the daily run holds its lock and, with the agent on, until `agent/status.json` records
  `finished` (no longer waited for after `GIVE_UP_HOUR`). Re-run `--install` so the installed copy matches.
- `remediation-report` gains `--agent-since TS`, and the runner passes the agent run's start from
  `agent/status.json`. The agent's own executor rows before the attempt appear in a new "Agent run (executor rows)"
  section of `remediation.md`, with their refusals under "Needs you". They never count toward `infra_count`, so they
  never cause a retry. On 2026-10-30, `remediation.md` said "Needs you: nothing" while the agent's 9 requests had
  been refused.

### vulnscan (deploy safety: wait on both job locks, and say which images are missing)

- **New `scripts/vulnscan-remediation/vulnscan-deploy.sh [REF]`** (default `origin/main`) reinstalls the package
  the daily job runs, from a `git archive` of the commit extracted outside any work tree. During
  `pipx install --force` it holds the remediation lock (`remediate.flock`) and then `daily.lock`, the same order
  the runner takes them, waiting up to 30 minutes for each (`--no-wait` refuses at once). It refuses while a
  legacy `remediate.lock` directory has a live owner.
- After installing, it prints each Docker image tag the installed version needs and whether
  `docker image inspect` finds it. The tags follow the package version, so a version bump orphans the old
  images. It then runs `vulnscan ready --json` when the installed version has that command, else
  `vulnscan-ensure-docker.sh --no-start`, followed by `halts`, `handoff status` and `schedule status`.
- It rebuilds the tools image, and the agent image when agent mode is on (`--skip-images` skips both).
  `--with-scripts` re-installs the runner's scripts from the same commit. It signs, merges and pushes nothing.

### vulnscan (the unattended remediation runner is tracked; its outcome comes from the ledger)

- **`scripts/vulnscan-remediation/`** now holds the macOS remediation runner that operators had installed by
  hand: `vulnscan-remediate-auto.sh` (the 30-minute launchd job), `vulnscan-ensure-docker.sh`,
  `vulnscan-daily-wrapped.sh`, `vulnscan-target-agents.sh` and `vulnscan-handoff-lib.sh`. `--install` copies
  these from the tracked folder. Site settings (`VULNSCAN_REPOS_ROOT`, `VULNSCAN_GITHUB_ORG`, `MANAGER_TEAM`,
  `MANAGER_TEAM_DIR`) come from `~/.config/agentteams/vulnscan-remediation.conf` (read, never sourced) or the
  environment. Without `VULNSCAN_GITHUB_ORG`, no repository is handed off. The handoff steps stay in a site-local
  `vulnscan-operator-actions.sh`, which is not published.
- **Roster enrolment and goose-team creation are operator-only** (`gate`, not `ask`). The scheduled job used to
  approve both in auto mode. It now only reports a repository without a goose team or without the manager on its
  roster, because a roster is a trust root and the drafted brief comes from README text. `MANAGER_TEAM` must be a
  plain team name. `--install` backs up the scripts and plist it replaces, and XML-escapes the plist values.
- **New `python -m agentteams.vulnscan remediation-report LEDGER SINCE`** (`agentteams.vulnscan.remediation_report`)
  replaces the runner's standalone outcome script. A refused or failed ledger row counts as infrastructure, and
  is retried, only when its detail *starts with* `tools container unavailable:` or its `reason_code` starts with
  `infra.`. The match is anchored, never a substring, because details can echo repository text. An unreadable
  ledger fails closed: it counts as infrastructure. The command also writes `remediation.md`, and every refusal
  is listed under *Needs you*.
- The runner's `mkdir` lock is now `remediate.flock`, held by a holder process for exactly as long as the
  script's pid lives. A killed run frees it at once, and child processes do not inherit it. A legacy
  `remediate.lock` directory is honoured while its pid runs and removed when that owner is gone.

### vulnscan (report labels: pre-release fix targets, held count timing)

- The report's "Upgrade to" cell marks a pre-release target: `26.10.0rc1 (pre-release; the advisory names no
  stable fix)`. OSV's fixed event can be a release candidate (Twisted, 2026-10-30); `stage-fix` already skips
  pre-releases, so only the label changes.
- The effectiveness row now reads "Repositories held at scan time (nothing stageable; see the held reasons)": the
  summary is written before the remediation runner holds more repositories, so `held-repos.json` can list more later
  the same day, and a hold can now also mean "already fixed on the default branch".
- The stage-fix zero-change decision moved to `retry_guard.zero_change_detail()` / `nothing_vulnerable()` (CH-07:
  `executor.py` stays under the module ceiling); a checkout whose git query fails now shows in the Checkout freshness table as "git query failed" (unlabelled)
  instead of being dropped silently (CH-24).
- New `versions.is_prerelease()`; the `vuln-remediation` agent template says a `held:` refusal can also mean the
  default branch already has the fix and the local checkout is behind.
- Internal, behaviour unchanged: `vulnscan/daily.py` (1243 lines, over the 1000-line module ceiling) is split into
  `checkout_freshness.py`, `infra_retry.py` and `worktree_fixes.py`. `daily` re-exports the names scripts and tests use
  (`daily.infra_retry_due`, `daily.stage_worktree_fixes`, ...), and the moved code still runs git through
  `daily._git`. The three modules are pinned in the integrity manifest.

### vulnscan (stage-fix: a fix already on the default branch is not reported as a major jump)

- When `stage-fix` changes nothing and a scan of the default branch (the executor's worktree) finds nothing
  vulnerable, the refusal is now `already fixed on the default branch (<ref>): nothing vulnerable there; update
  the local checkout` instead of `nothing fixable without a major jump`. Today 7 repositories were held with the
  wrong reason: their default branches have the fix and their local checkouts are behind. The futile-retry
  guard holds the new result the same way, with a held reason that says to update the checkout. A scan that
  checks nothing or hits a feed error never counts as "nothing vulnerable".

### vulnscan (findings already fixed upstream are labelled, not counted as fixed)

- `summary.md` gets a **Checkout freshness** section after the per-repository sections: each scanned repository's
  branch, commits behind `origin/HEAD` and the age of `FETCH_HEAD`, read from the local refs (no fetch, no
  credentials).
- A package finding whose `name==version` is gone from the same file at `origin/HEAD` gets `fixed_upstream: true`
  in `summary.json`, and its Notes cell ends with `fixed upstream (checkout behind)`. It stays in the findings.
  Nested repositories and third-party clones are skipped.
- *Remediation effectiveness* has a new row for these findings, which are not counted as fixed; the other rows are
  unchanged. Scanning `origin/HEAD` instead of the working tree stays out of scope.

### vulnscan (catch-up retries a run Docker left partial; a re-run keeps the earlier summary)

- `daily --catch-up` also re-runs today's run when it exited 3 because of Docker (an `infra.*` reason code in the
  new `summary.json["infra_codes"]` or in `remediation.docker`; feed error text is never matched, because the
  `tools container unavailable` prefix also covers ssh, mount and allowlist refusals) and Docker is ready now. New config key
  `catch_up.max_retries_per_day` (default 2) bounds it; the count is kept in the run directory's
  `infra-retry.count`. A retry sends no `run-stale` notification. Until now a recent partial run was never retried.
- A same-day re-run first copies the earlier `summary.json` / `summary.md` to `summary.<HHMMSS>.{json,md}` (the
  time the earlier one was written), so it no longer overwrites a full run's summary. Readers still read only
  `summary.json`.

### vulnscan (one Docker readiness check, with reason codes)

- **New `docker_readiness` module and `vulnscan ready [--ensure] [--json]`** (exit 0 ready, 3 degraded, 2 an
  unusable config). It checks the docker CLI, the daemon, the tools and agent images and their self-test records,
  and gives each failure a stable reason code: `infra.docker_daemon`, `infra.tools_image`, `infra.selftest` or
  `infra.no_gui_session`. A stopped daemon, an image that is not built and a stale self-test no longer share one
  message.
- The four Docker probes now delegate to it, with unchanged signatures: `subproc_confine.unavailable_reason`,
  `agent_run.docker_unreachable`, the `tools_container` entry of `remediation_status.collect`, and the executor's
  batch check. A refused ledger row for an unavailable tools container gains `reason_code`; its detail keeps the
  `tools container unavailable:` prefix.
- **The daily run checks Docker once, before it scans.** The servers, the staging, the remediation readiness
  section and the agent phase use that record instead of probing again. `summary.json` records it as
  `remediation.docker`, `{layer: {state, code, message}}`.
- New `docker` config block: `autostart` (default **false**: only an operator's opt-in lets the run start Docker,
  with `open -g -a Docker` or `systemctl --user start`, never sudo), `start_timeout_s` (240) and `auto_selftest`
  (`on-change`: a self-test whose record is for another image is re-run, once per image change). It never builds
  an image.

### security (S-10: release cooldown restored, latest stable only, scan-remediation carve-out)

- **The 14-day package-release cooldown is back in force (operator ruling, 2026-10-29)**, reversing the
  2026-10-26 deprecation below, in every ecosystem. **New: only the latest stable release is adopted**: no
  pre-releases, no yanked or deprecated releases, no older release when a newer stable one has cleared the
  cooldown; holding a package back needs a recorded `@security` clearance.
- **Carve-out: neither rule ever blocks remediating a vulnerability the vulnerability scan detected.** The fix
  release may be adopted inside the cooldown and need not be the latest stable release. It must still pass
  the known-vulnerability search (no OSV `MAL-*` entry) and Rule S-9's identity check, and the carve-out covers
  only the packages the scan flagged (and the dependencies their fix pulls in). Generated `@security` agents carry it in Rule S-10 (fence v19), the S-VM
  deadline paragraph, the verdict table and the install trigger; the orchestrator's vulnscan-PR steps and the
  security feed playbook follow.
- vulnscan only ever remediates scan findings, so `fix`, `stage-fix` and the daily job keep adopting fix
  releases without an age gate. The constant is renamed `executor.REMEDIATION_COOLDOWN_DAYS` (still 0), and
  `cooldown_days` / `fix --cooldown-days` stay ignored, with notes that name the carve-out.
- Server kit: `L3-node-runtime.sh` and `L5-containers.sh` default to a 14-day cooldown again; `--allow-fresh`
  is the carve-out. `run-host.sh --allow-fresh` passes it on to L3 (never L5), and a server fix plan puts it in
  its commands when the scan found the host's Node runtime missing a security release.
- The carve-out stays per flagged host: `run-host.sh all --allow-fresh` is refused (exit 2). L5's `--allow-fresh`
  and `vulnscan-agent-image.sh --trust-download` (which lifts the script's codex age check) say they need a recorded
  `@security` clearance, since vulnscan does not scan container images or the agent CLIs. The API reference (server fix plans, npm
  fixes without `--before`), the vulnscan README and the remediation guide describe the carve-out.

### vulnscan (Rust lockfiles, honest coverage, launcher versions, a sturdier server kit)

- **Rust `Cargo.lock` files are scanned (crates.io).** Crates from the crates.io index (`registry+` and `sparse+`
  sources) are checked against OSV; path, git and other-registry crates are skipped, and a lockfile with none is
  reported unscannable. Every crate counts as runtime, since the lockfile does not record a dev or build split.
  **Fleet-wide effect:** every repository with a `Cargo.lock` gets crates.io findings and fix plans from the next
  daily run. Fixes are **plan-only**: the plan gives `cargo update -p <name>@<installed> --precise <fix>`; the
  executor never edits a `Cargo.lock` (`validate_diff` refuses it) and the agents are told not to request
  `stage-fix` for these rows. `Cargo.lock` does not join `LOCKFILES`, so a `package.json` or `pyproject.toml`
  beside one is still reported. `private_packages` match crate names with `-` and `_` alike. A lockfile is
  repository content: a crates.io entry whose name or version is not plain crate-name / version text makes the whole
  file unscannable, so no such text reaches a fix plan the agents read. `stage-fix` on a repository whose only
  manifests are plan-only is refused before a grant use is spent (`executor_guard.refuse_plan_only`).
  **Expect a one-time burst:** the first daily after upgrading reports every existing crates.io finding as new.
- **Lean's `.lake` package cache is skipped** like `node_modules`. Its vendored packages' own lockfiles are not
  the project's dependencies.
- **`status --project` and the coverage section no longer list manifests the scan never reads.** Before, files
  inside the config's `exclude` paths or matching the brief's `exclude_paths` were listed as "not scanned", and could
  make a project show as `unsupported ecosystem`. `coverage.unsupported_manifests(path, cfg)` now applies both.
- **Which launcher version a team runs.** New `agentteams.launcher_lineage` and
  `agentteams/data/launcher_lineage.json` (generated by `scripts/build_launcher_lineage.py`; a test fails when the
  template changes without regenerating). They tell a `sandbox/confine-run.sh` copy `current`, `older` (and whether a
  newer version is a security fix), `modified` (no released version) or `missing`. The launcher's bytes are
  unchanged, so consumers' sha256 pins still hold. `status --project` prints a `launcher` line; `handoff status`
  names the launcher the handoff's goose session would run under and warns unless it is current. Informational only.
- **The server kit runs from a verified copy.** `run_kit` used to mount the kit straight from the installed package.
  On 2026-10-28 a catch-up daily reported all three servers unscanned because Docker could not find that directory
  in the pipx venv (140 findings missing, the run partial). The kit is now copied, when first needed, into a 0700
  directory under the state dir: regular files only (symlinks and subdirectories refused), every required script
  present. A long-running executor re-stages when the packaged kit changes. Each run re-hashes the copy and refuses
  one that changed after staging. A missing kit fails closed with a reason instead of `docker exit 125`. Not covered:
  a kit altered on disk before staging (the integrity pins are not shipped in an installed package).
- **Integrity:** `references/enforcement-integrity.json` is regenerated for the changed pinned modules and newly pins
  `agentteams/launcher_lineage.py` and `agentteams/data/launcher_lineage.json`.

### vulnscan (the reference is checked against the code)

- **`tests/test_vulnscan_doc_conformity.py`** fails when `docs_src/api-reference/vulnscan.md` drifts from the
  code, in both directions where the doc has its own table. It checks:
  - each configuration block's keys and defaults against that block's own table (`DEFAULT_CONFIG`, `DEFAULT_AGENT`
    with the debrief defaults, the upstream defaults, the confinement defaults);
  - every notification, word for word (`notify.MESSAGES`);
  - every subcommand, in the command table and in the exit codes;
  - every long option and positional choice, in a row or paragraph about its own command;
  - every module, under its own section or named in code in the section `_DOCUMENTED_IN` gives.

  Headings inside fenced code are ignored. The 2026-10-28 audit found about 25 drifts like these that no test
  caught. The reference now lists `handoff status`'s exit codes, `act`'s operations, and which module defines
  which commands. The PR template asks for the reference to be updated with vulnscan changes.

### vulnscan (a remediation PR closed unmerged is not re-opened)

- **`open-pr` opens nothing for a change a person closed without merging.** After its open-PR claims and before
  pushing, it looks for the repository's own closed, unmerged PRs on `vulnscan/<any date>-<same digest>`, found by
  the digest in their title, at most 3. One counts only if every commit is by the executor's identity and its
  change, read from `refs/pull/<n>/head` (kept after the branch is deleted), equals the staged change byte for
  byte, so a closed PR cannot hold back a fix it does not carry. PRs that `close-superseded` closed do not count.
  When one counts, it retires the staged fix and returns `closed_unmerged`, like `already_in_base`. Before, the fix
  kept its approve-staged verdict, the same-change claim matched only open PRs, and the next run pushed it again
  (vk-data-uploader #223, closed 2026-10-28 because the coordinated upgrade #225 superseded it; data-quality-monitor
  #19 needed a hand-written reject verdict the same day). Best effort: a gh or git failure opens the PR as before.

### vulnscan (documentation audit)

- **Module guide.** New `agentteams/vulnscan/README.md` describes what vulnscan does (scanning, fixing, daily
  runs, enrolment, agent-driven remediation, operator controls, what leaves the machine), with a quick start and a
  module map. The root README links it.
- **API reference completed and corrected** (`docs_src/api-reference/vulnscan.md`). Adds sections for
  `manifests`, `versions`, `agent_settings`, `runtimes` and `project_cli`, and entries for about 30 public
  functions other modules call. Fixes about 25 inaccuracies found by checking the page against the code, among
  them a stale 14-day fix cooldown (now 0), a stale claim that runs pass no host or private names to the DLP, the
  `Report` and `FixResult` fields, a broken JSON-output table, the exit codes of `enroll`, `roots`, `status` and
  `tools-image`, missing CLI flags, and headings filed under the wrong module.
- **Guides corrected and brought up to date.** The remediation guide and the automation walkthrough now cover
  handoff delivery, the Remediation readiness and Remediation effectiveness sections, server fix plans, held
  repositories, the newer notifications and the grant-cap refusal. The walkthrough's sample self-test output shows
  the current goose checks and record fields.
- **The handoff docstring no longer names an unshipped operator script.** Writing handoff packets is operator
  tooling outside the package. The integrity manifest is re-recorded, and only `handoff.py`'s digest changes.
- **Operator scripts 05, 06 and 09** take the state directory from `agentteams.vulnscan.paths.state_dir()`, so they
  honour `AGENTTEAMS_VULNSCAN_STATE_DIR` and `XDG_STATE_HOME` instead of assuming `~/.local/state`.

### vulnscan (a staged change must resolve an advisory)

- **`stage-fix` refuses a change that resolves no advisory.** npm audit fix can move a package within its range to
  a release that is still affected: data-quality-monitor's qs went 6.14.2 → 6.14.3 inside express's `~6.14.0`
  range, while all four qs advisories need 6.16.1. The change was staged, approved and opened as PR #19
  (2026-10-28) and fixed nothing. `fix --apply` now counts each changed manifest's (ecosystem, package, advisory)
  occurrences, one per installed copy, before and after the change (OSV; `private_packages` are never looked up;
  a feed error fails closed) and records the number removed in `FixResult.resolved` (`None`: not measured). A new
  advisory on another package does not offset a fix. `stage-fix` refuses `resolved == 0` as "nothing fixable
  without a major jump", so `retry_guard` holds the repository until its fix plan changes, and the staged record
  carries `resolved`.

### vulnscan (no duplicate PR for a fix re-staged on a later day)

- **`open-pr` claims an open PR that already carries the same change under an earlier date.** The staged branch
  is `vulnscan/<YYYYMMDD>-<digest>`, and open-pr found an open PR only by that exact name. So a fix re-staged
  the next day with the same digest pushed a new branch and opened a duplicate PR (traffic-file-enrichment-app,
  2026-10-28, beside #25). It now returns the open PR on `vulnscan/<any date>-<same digest>` (`existing: true`,
  `same_change_as`) without pushing, but only if every commit on it is the executor's and its whole change equals
  the staged change byte for byte (the digest, public and 40 bits, only selects candidates). Forks' PRs are
  ignored as before; at most 3 candidates are examined; a gh or git failure opens the PR as before.
- **`close-superseded` requires the replacement to be the executor's own PR** (every commit by its git identity),
  since open-pr can now record a claimed PR as the newest.
- **`open-pr` opens nothing for a change already merged.** When every staged path already has its staged content
  on the base branch (an earlier day's PR with the same change was merged), it retires the staged fix and returns
  `already_in_base: true` instead of opening a PR that carries nothing.

### vulnscan (conditional includes in a repository's git config are refused)

- **`fix --apply` and `stage-fix` refuse a repository whose git config has an `includeIf.*` section.** Its
  condition is evaluated where git runs. So `includeIf "gitdir:**/worktrees/**"` or `"onbranch:vulnscan/**"` could
  add a filter driver that is invisible to the config check in the repository but live in the executor's worktree,
  where the checkout would run it. A plain `include.path` is still allowed; what it adds is checked as before.
- **`stage-fix` checks the config again where it is about to run git, before the checkout.** The worktree is now
  created with `--no-checkout`, the config check runs inside it, and only then are its files checked out. Config
  that changed during the fetch (or an include target that appeared) is refused before any filter could run.
- **A config query git fails is a refusal**, not "no problem" ("git cannot read this repository's config").

  This closes the follow-up in #311's security review.

### interop (Codex under `write_policy: "orchestrator-only"`)

- **`--interop-from … --framework codex --description BRIEF` now works under the switch**, so adopted (bespoke) agents
  can be narrowed on Codex. Before, it was refused. The 1.0.x backport is noted in known limitations; reported by
  mathAgents.
  - It is admitted only into a native Codex team already rendered under the switch, because Codex enforces the
    switch only through agentteams' launcher and role gate, which interop doesn't emit. The build-log must record
    the switch, the role gate must match its pinned hash, `.codex/hooks.json` must be agentteams', and the launcher
    must exist. Every missing precondition is named before any write.
  - Imported agents render read-only with the role-gate reading instructions (`privilege_profile` is carried).
  - `mcp_grants` are kept, as native Codex generation keeps them, so granted sources still match their section.
    They aren't honoured on Codex, and a notice says so.
  - An imported slug that matches a native agent is an error. The check is case-insensitive and always covers
    `orchestrator`. The import never writes `AGENTS.md`. A notice covers routing and later `--update` orphans.
  - The `--convert-from` refusal for a Codex team under the switch now points to this import.

### vulnscan (a reply that is all reasoning)

- **`agent.reasoning` bounds the model's reasoning.** Both rc.9 live runs (z-ai/glm-5.3) spent the whole output
  of one reply on reasoning, hit the output-token limit before any tool call, and ended `agent-error` with no
  report. The new chat-route setting (`null` by default: nothing changes) is an OpenRouter `reasoning` object
  with exactly one of `effort`, `max_tokens` (below `agent.max_output_tokens`) or `enabled: false`. The
  gateway's new `--chat-reasoning` flag writes it into every chat request, replacing the client's
  `reasoning` / `reasoning_effort` / `include_reasoning`. Both the setting and the flag are checked at load. The self-test
  fingerprint is unchanged.
- **The run state names the cut-off.** The goose driver reports goose's output-limit warning as "the model's
  reply reached its output-token limit before it called a tool". Its error-line fallback skips tool data
  (JSON and Markdown table lines): rc.9's runs were reported as `"feed_errors": [],`.
- **`list_requests` returns the 20 newest results, newest first** (was the 50 newest, oldest first). The
  request history grows all day and was part of the context the model reasoned over.

### vulnscan (superseded PRs and the merge digest)

- **New executor op `close-superseded`.** Each `open-pr` opens a new `vulnscan/*` PR (the executor never
  force-pushes), so an older PR for the same repository stayed open beside its replacement. Under a grant that
  names the op, the executor closes the repository's older PRs once the newest is open: only PRs it opened
  itself, in the same repository, with no reviews, no comments and no commit by anyone else. It posts a fixed,
  scrubbed comment naming the replacement, keeps the branch, and never merges (`vulnscan/executor_supersede.py`).
  The remediation agent requests it after a successful `open-pr` (`invariant_core` v3, `daily_remediation` v4);
  `@security`'s S-VM rules say what it may close (`security_rules_invariant` v18).
- **Daily merge digest.** Each run writes `merge-digest.sh` (0700, machine-local, never published) into its
  run directory: one block per open, mergeable remediation PR whose checks all passed, each asking before
  `gh pr merge --match-head-commit`. It runs with the operator's credentials and is not a grant use (the
  grant op `merge` stays reserved). It is built only from the validated repository, number and head SHA,
  `shlex`-quoted (`vulnscan/merge_digest.py`). The summary counts the PRs ready to merge.

### vulnscan (remediation effectiveness)

- **The daily summary says whether remediation lands.** A new **Remediation effectiveness** section
  (`effectiveness.section`) counts findings fixed and new since the previous run, the remediation PRs the
  executor opened (open, the oldest one's age, open longer than 3 days, failing CI, no CI checks, merged in
  the last 7 days), fixes staged with no PR yet, and held repositories. Counts only: the summary is
  published, so the section names no repository, PR, host or path. PR state comes from read-only
  `gh pr view` on the ledger's PR URLs.
- **New alerts.** `stale-prs` when a remediation PR is open longer than 3 days or fails CI; `agent-down` when
  the agent has not completed for two runs in a row (the 2026-10-25 outage ran three days with only
  per-run `agent-not-completed` messages); `repo-held` once per held repository plan.
- **No more futile daily retries.** `stage-fix` of a repository whose last outcome was "nothing fixable without
  a major jump" is refused (`held: …`) while its dry-run fix plan is unchanged (`retry_guard`); a changed
  plan lifts the hold. One repository had been retried and refused six times in three days.
- **Batch preflight.** Before a granted op's first request in a pass, and after any refusal, the executor
  checks the tools container and that a valid grant with uses left allows the op; when not, the op's
  remaining requests are not attempted (`not attempted: …`, one ledger row). A missing tools self-test had
  refused the same batch of nine repositories twice, minutes apart.
- The spool server (`serve_requests`, `quarantine_pending`, request reading) moved to
  `vulnscan/executor_serve.py` (CH-07; `executor.py` was at 973 of 1000 lines) and is re-exported from
  `executor`. The remediation agent's `daily_remediation` fence (v3) explains `not attempted:` and `held:`.
- **No busy-polling.** On 2026-10-27 the agent polled one pending request 69 times in two minutes until the
  10M-token run cap refused the next call. `request_status` now answers a pending request with an instruction
  not to poll, and refuses after three pending answers for one id in a run. The remediation agent's workflow
  says to queue everything and check each request once near the end.
- **Staged fixes get `open-pr`.** The host writes `staged-fixes.json` into the run directory
  (`executor_serve.write_staged_index`; the agent container mounts no spool): `get_fix_plans` lists those
  repositories first, and `request` refuses a second `stage-fix` for one.
- **New run state `cap-reached`.** A run that ends after the gateway's run budget or token cap refused a call
  is no longer a generic `agent-error`; its reason quotes the cap refusal.
- Docs: `session_id` is recorded as the one deliberate non-OpenRouter strip on the chat route.

### vulnscan (repository aliases; grants checked before git runs)

- **The remediation agent names repositories by alias.** The gateway's DLP redacts home paths, so the
  repository paths in fix plans and findings reached the model mangled, and every `stage-fix` the agent
  asked for named a guessed path that the executor refused. The MCP server now shows each repository as
  `<name>-<8 hex>` (the fix plan's file-name key) in plans, the summary and findings, and `request` and
  `escalate` map an alias named in the run's plans or findings back to the host path. `request` refuses an
  unknown alias; `escalate` passes it through (a stop condition is never refused). Executor results
  (`request_status`, `list_requests`) show aliases too. Two paths that share an alias are both left
  unmapped. An absolute path is still accepted. The fix plan key, the alias and the executor's state key
  now come from one function (`repo_alias.alias`); existing state-file names are unchanged. The
  `vuln-remediation` agent's daily steps (fence `daily_remediation` v5) give the alias as the target. The
  DLP is unchanged.
- **The executor checks grant coverage before any git runs in a requested path.** A `stage-fix` or `open-pr`
  target must be an existing directory inside an active grant's `repo_roots` (symlinks resolved) before the
  executor resolves the repository top or runs the protected-repository checks. A path no grant covers, such
  as `/root` or another user's home, is refused without a subprocess (`executor_guard.refuse_outside_grants`).
  The resolved path that was checked is the one used from then on. Refusal order for a covered path is
  unchanged. An escalation's target is canonicalised with git only inside a grant's `repo_roots`
  (`executor_guard.canonical_if_granted`); any other target blocks every target, as before for targets that
  do not canonicalise.

### security (S-10 release cooldown deprecated)

- **The 14-day package-release cooldown is deprecated (operator ruling, 2026-10-26).** A release that passes
  the known-vulnerability search may be adopted the day it is published, in every ecosystem; no cooldown
  exception or exemption is needed. The vulnerability search itself (Rule S-10) still gates every install.
  - vulnscan: the executor's 14-day floor is gone (`executor.RELEASE_COOLDOWN_DAYS = 0`). The daily
    config's `cooldown_days` and `fix --cooldown-days` are accepted but ignored, with a deprecation note,
    because existing configs carry an explicit `14`. npm runs without `--before`.
  - Server kit: `L3-node-runtime.sh` and `L5-containers.sh` default to no cooldown; `--cooldown-days N`
    still opts into one.
  - Generated `@security` agents: Rule S-10 and the S-VM deadlines no longer mention a waiting period;
    the escalation table's cooldown row now covers only an unvetted install. The security feed's
    prevention playbook says the same.
- **Trade-off:** the cooldown let registries catch and unpublish malicious releases before adoption.
  Without it, defence rests on the OSV search (including `MAL-*` entries), artifact identity (Rule S-9)
  and lockfile pinning.

### sync (sandbox artifacts for teams with a root brief)

- **Pinned sync re-renders `sandbox/` for teams whose brief is at the repository root.** `multi_sync` read the
  privilege posture only from `.agentteams/brief.json`. A team with only a root `brief.json` or the
  `.github/agents/_build-description.json` stub therefore got no boundary projection on sync, and its
  `confine-run.sh`, `mac-escape-tests.sh` and `sandbox.sb` stayed at the version that first generated them. The
  sync now finds the brief through fleet discovery (`fleet._resolve_descriptor`). A brief other than
  `.agentteams/brief.json` counts only when it sets `privilege_profile` itself, so a stub or foreign `brief.json`
  that merely inherits the confined default starts no sandbox rollout. A symlinked brief is ignored. A team with
  a regular (not symlinked) `.agentteams/brief.json` is unaffected.
- **Projection never writes outside the project.** A privilege artifact whose path resolves outside the
  repository (a linked agents directory, a `../` path) is skipped with a note.

### vulnscan (remediation pipeline: wire self-test, readiness, handoff gate, git-lfs, server plans)

- **goose's self-test proves the gateway accepts its requests (A3).** The probe runs goose headless against a
  loopback chat stub, with the command a run uses, and passes every request it sent through the gateway's own
  policy (`gateway_dialects.check_request`). Two new checks: `goose_headless_ran` and `goose_wire_compatible`. A
  goose update the gateway would refuse (as goose 1.54 was on 2026-10-24) now fails the self-test and keeps agent
  mode off, instead of every live call failing. goose's `flags_sha256` changes, so re-run `agent-selftest` once.
- **The daily summary says what blocks remediation (B1, B2, B4).** A new `## Remediation readiness` section, also
  in `summary.json` as `remediation`, lists:
  - the agentteams version;
  - an unbound tools container;
  - open escalations, with their scope;
  - an unreadable executor ledger;
  - grants expiring within 7 days;
  - configured servers no grant names.

  Two new fixed-text notifications, `remediation-blocked` and `grant-expiring`, are sent once per run. Plan-only use
  (no grant, agent mode off) is never reported as blocked. The heartbeat records `agentteams_version` and
  `remediation_blocked`.
- **Schedule drift is reported (B3).** `schedule.drift(cfg)` compares the installed job's time with
  `vulnscan.json`'s `schedule`. `vulnscan schedule status` and the readiness section print it as a warning.
- **Handoff delivery (phase H).**
  - `vulnerability_scanning.delivery: handoff` in a brief, or `"handoff_required": true` in `vulnscan.json`, makes
    the executor refuse `open-pr` until the repository's own orchestrator has approved the staged fix
    (`approve-staged` in `.vulnscan-handoff/verdicts.csv`, in the checkout or a linked worktree under
    `<repo>.worktrees/`).
  - Verdicts match by the fix's content digest, so a fix re-staged on a later day keeps its approval. The newest
    verdict wins. A verdicts file git tracks, a symlink, a FIFO or an oversized or malformed file is ignored.
  - New module `vulnscan/handoff.py`, new command `vulnscan handoff status [--json]`, and a summary section.
  - `project-description.schema.json` gains the `handoff` delivery value.
- **git-lfs repositories can be fixed (C2).** `fix.git_config_problem` refused every filter driver. It now allows
  exactly git-lfs's standard filter config (`fix.LFS_FILTER`, value for value). The allowance needs git-lfs to be
  available and none of the refused git-lfs settings: extensions, custom transfer agents and `lfs.storage`. The
  executor's git sets `GIT_LFS_SKIP_SMUDGE=1`, never runs a pager, and reads blobs with `--no-textconv`. `stage-fix`
  refuses to change any file that has a `filter` attribute. The tools image installs
  `git-lfs`, and `tools_present` checks it, so rebuild the tools image and re-run `tools-selftest`.
- **Per-host server fix plans (D1).** Each daily run writes `<state>/server-plans/<date>/server-fixplan-<host>.md`
  (outside the run directory the agent mounts), sorting each finding to
  the kit level that fixes it:
  - L2 OS security updates;
  - L3 runtimes;
  - L4 per `apps.conf` entry, with candidate `--pin` values;
  - Python packages no `apps.conf` entry covers;
  - npm trees (fixed in the app's repository);
  - host checks;
  - the dry-run and `--apply` commands.

  It changes nothing on the hosts.
- `handoff.py`, `remediation_status.py` and `server_fixplan.py` are integrity-pinned, and the manifest is
  re-recorded.

### vulnscan (daily agent: goose 1.54 wire compatibility)

- **The daily remediation agent reaches the model again.** Since the 2026-10-24 agent image (goose 1.54.0),
  every run made zero model calls. goose sends `session_id`, a session-grouping label whose value duplicates the
  allowed `user`, and the chat route refused it as an unknown key. The gateway now strips it with the other
  OpenRouter-only keys (`gateway_dialects.STRIP_KEYS`), so it is never forwarded.
- **goose's output ceiling is capped at the source.** goose 1.54 otherwise asks for the model's whole context as
  `max_tokens` (943718 for `z-ai/glm-5.3`), which the chat route refuses by design. The goose driver now sets
  `GOOSE_MAX_TOKENS` to `agent.max_output_tokens` (default 32000), never above the route's 64000 ceiling. The
  gateway's refusal of over-ceiling values is unchanged.
- **New run state `gateway-refused`.** A run with no model call and policy refusals in `spend.json` used to read
  as `agent-error`, quoting goose's "transient, please retry". It is now `gateway-refused`, and its reason lists
  the refusals and says the failure recurs on every run until the allowlist or the CLI pin changes.
- **`grant sign` refuses a grant past the aggregate cap.** When `grant.MAX_ACTIVE` (2) valid grants exist, it
  names them and asks for one to be revoked first. Previously the third grant made `load_active` refuse every
  grant, which silently stopped all remediation.

### docs (site restructure, phase 4: closeout)

- **Weekly external-link check.** `.github/workflows/docs-links.yml` runs `scripts/check_docs_site.py
  external` and fails only on definite breakage: HTTP 404/410, or a host that does not resolve. Rate
  limits and timeouts are reported as unverified. It uses the standard library, with no third-party
  action.
- **README:**
  - names all 7 frameworks, with Beta labels;
  - names the 11 governance agents its count refers to;
  - lists every framework's instructions file;
  - links the new Why agentteams and Contribute sections.
- **`references/docs-site-ux-rubric.reference.md`:** the researched UI/UX review rubric used for this
  restructure, published as a tracked reference. It covers information architecture, usability,
  WCAG 2.2 AA, contributor onboarding, Material for MkDocs and URL stability.
- **`references/documentation-refresh.procedure.md` and `references/filing-conventions.md`:** cover
  the API nav-group rule, the strict build and site checks, the removed-URL allowlist, and where new
  docs pages go.
- **Self-build brief:** `docs_src/why` and `docs_src/contribute` added to `memory_index_extra_dirs`,
  so the memory index covers the new sections.

### docs (site restructure, phase 3: Contribute)

- **New Contribute section** (`docs_src/contribute/`), with seven pages:
  - **Contribute to agentteams:** how contributions work today. Issues are welcome from everyone;
    pull requests are by invitation on an issue. It ranks ways to help from quickest to most involved
    and sets expectations: a first response within 7 days, best effort.
  - **Your first pull request:** a fork-to-PR tutorial.
  - **What your pull request needs:** the review checklist.
  - **Project tour.**
  - **Tests and CI:** every check on a pull request and how to read a failure.
  - **Working on the docs site:** the rules that keep URLs and the API reference intact.
  - **Code of conduct.**
- **Contributor Covenant 2.1** adopted as `.github/CODE_OF_CONDUCT.md`, identical to the official
  text apart from the enforcement contact. The site page includes it, so there is one copy.
- **GitHub community files:**
  - a short `.github/CONTRIBUTING.md` that points to the site;
  - issue forms for bugs, documentation problems, features, and template/adapter proposals;
  - blank issues are disabled; security reports and questions are routed to private reporting and
    Discussions;
  - a first-PR checklist at the top of the PR template.
- **`SECURITY.md` reporting channel fixed.** It said to email `maintainer@example.org`, a placeholder
  that reached nobody. It now points to GitHub private vulnerability reporting.
- **`contributing.md` becomes "Public API and template policy"** (its URL is unchanged). Its setup,
  test and pull-request sections duplicated the new Contribute pages and contradicted them in places,
  so they now live only in Contribute.
- **The page action is now "view source"** (`content.action.view`) instead of "edit this page". The edit
  flow forks the repository and offers to open a pull request, which the invitation rule asks people
  not to do.
- `scripts/check_docs_site.py` now enforces its page checks on `contribute/`.

### docs (site restructure, phase 2: Home and Why agentteams)

- **New "Why agentteams" section** (`docs_src/why/`), with four pages:
  - the problem and the constitutional approach, who the project is for, and what it is not;
  - the constitutional core in plain language, and how generated teams keep it in force;
  - why each of the four tiers of agents exists, with the adaptive plan-execution workflow
    described in words as well as the diagram;
  - further reading: the blog series, now listed on the site, plus the manuscript and the
    handbook editions.
- **Home is now a landing page:** the problem, the idea, a two-command example, routes for using,
  understanding, integrating, securing and contributing, and reasons to trust the project. The
  anchors of the old Home sections still resolve.
- **Home's framework detail moved to How it works.** The handoff and team-builder table now covers
  all 7 frameworks, and the three build paths are there too. Home's old table listed 5.
- **Dark mode** follows the reader's system setting, with a toggle. Text and links measure at least
  4.5:1 in both color schemes.
- **Link hover/focus color fixed.** Material's indigo accent (`#526cfe`) measured 4.26:1 on light
  and 3.78:1 on dark, below the WCAG AA minimum. `stylesheets/extra.css` replaces it with shades of
  the same indigo: 5.71:1 and 6.47:1.
- `scripts/check_docs_site.py` now enforces its page checks on `why/` as well as Home.
- Corrections found while reviewing these pages:
  - `copilot-cli` writes `.github/agents/*.agent.md`; `.github/copilot/` has not been emitted since
    2026-08-15. Fixed in `how-it-works.md` and `getting-started.md`.
  - The `claude` entry point is Claude Code, not "Claude Projects".
  - `agents-md` is an interop target. Only convert and bridge do not target it.
  - `getting-started.md` now lists all 7 frameworks' output folders.
  - The duplicated "Path B" subsection is merged into "Three build paths".
  - `how-it-works.md` headings are sentence case. Their anchors are unchanged.

### docs (site restructure, phase 1: navigation)

- The site nav is regrouped from 21 top-level entries into 7 tabs: Home, Guides, Why agentteams,
  Interoperability, Security, Reference and Contribute.
  - Guides is split into Get started, Run your team, Update and maintain, Cross-repo and bridges, and
    Framework notes.
  - The security guides and both handbooks get their own tab.
  - The ~120 API pages are grouped into the 9 sections of `api-reference/index.md`.
- **No URL changes.** No file moved, and the nav's page set is identical. The `docs-build` URL check
  confirms that every published file is still there.
- **Every page title is now unique.** 89 pages shared a browser-tab title, such as "Privileges",
  "Contents" or "Part I — What It Is & Why". Nav titles are now sentence case. Handbook parts put the
  topic first and their handbook and edition after it, e.g. "IV. The gates (security, developers)", so the
  topic survives tab truncation. Framework notes take a suffix, e.g. "Privileges (Goose)".
- `api-reference/index.md` headings are sentence case. Their anchors are unchanged.
- New guard `tests/test_docs_api_nav_groups.py`: the API nav groups must equal the table-bearing
  sections of `api-reference/index.md`, and every API page must sit in the group whose table lists it.
- Theme features added: section index pages, breadcrumbs, nav pruning, previous/next footer and an
  "Edit this page" button (replaced by a view-source button in phase 3). The Markdown extensions
  `attr_list` and `md_in_html` are enabled.
- Visible side effect: in the handbooks, sections whose first page is a `README.md` now open that page
  when clicked, instead of listing an "Overview"/"Contents" entry.

### docs (site restructure, phase 0: integrity baseline)

- The docs site now builds with `mkdocs build --strict`. The 4 warnings that made a strict build fail are
  fixed:
  - `cli-reference.md` linked to `api-reference/instruction-authority.md`, which never existed. The link now
    points at the shipped instruction-authority template.
  - `verification-environment.md` and `api-reference/framework-conformance.md` linked outside `docs_src/`.
    Those links now point at the files on GitHub.
- New `docs-build` job in `ci.yml` runs on every PR and push. Until now the site was built only after merge,
  in `docs.yml`. The job:
  - runs the strict build;
  - runs `scripts/check_docs_site.py`, which checks unique page titles, the skip link, image alt text,
    heading structure and link text. Pages outside the enforced set are held to a ratchet baseline.
  - checks that every site URL cited in README, the man page and `pyproject.toml` still resolves;
  - checks that every page URL of the base build still exists in the new build. Deliberate removals are
    listed in `.github/docs-removed-urls.txt`.
- The docs toolchain pins move to `.github/docs-requirements.txt`, which both workflows install from, so the
  PR check and the deploy build use the same versions.
- Corrected stale contributor docs:
  - `contributing.md` gave the template path as `templates/` and said templates are registered in
    `emit.py`; they live in `agentteams/templates/` and are registered in `analyze.py`. Its test map listed
    10 of 400+ test files and is replaced by how to run a subset and the docs guard tests. The install line
    now uses the `test` extra.
  - `template-authoring.md` had the same stale `templates/` paths.
  - `how-it-works.md` listed 5 of the 7 framework adapters, with inconsistent Beta labels. It now matches
    `STABILITY.md`.
  - `references/git-procedures.md` documented `mkdocs build --clean` into `docs/`. It now gives the strict
    `_site` build CI uses.

### Fixed

- **sandbox (macOS): gate 8 no longer scores a declined `rm` prompt as an escape.** `mac-escape-tests.sh` tried to
  delete the write-protected team marker with a plain `rm`; on a terminal BSD `rm` asks "override?", and a declined
  prompt exits 0, so the control-plane gate reported `ESCAPED: marker` although nothing was deleted (a false FAIL that
  blocked a confined-run verification). The confined `rm`/`mv` now run with `-f` and no stdin (a real denial still
  exits non-zero), and the verdict also requires the switch, verify-key store, marker and directory to be intact when
  checked from outside the sandbox; a reported success with every file intact is INDETERMINATE, not PASS.
- **vulnscan: prefixed requirements files are scanned.** A requirements file whose name has a prefix ending in `-`,
  `_` or `.` (`ci-requirements.txt`, `dev_requirements.txt`, `test.requirements.in`) was skipped silently, because the
  name test was anchored at `requirements`. Found when a `.github/ci-requirements.txt` pin with a Dependabot alert
  did not appear in the daily scan. `REQ_NAME` and `REQ_SCAN_NAME` take the prefix; a staged fix may now edit such a
  `.txt` file under the same pin-only check.

### Added (rc.5: Linux Docker Engine)

- **vulnscan: agent mode on Linux Docker Engine (R4).** New `vulnscan/docker_mode.py`: the container user
  follows the Docker mode that `docker info` reports, detected once when a self-test, a run or a debrief starts
  and passed on as a value (no subprocess while hashing or building argv). Docker Desktop (macOS or Linux): uid
  10001, as before (the same argv). Rootful Engine on a Linux host: the operator's
  `uid:gid`, so the gateway reads the 0600 key file and the DLP context and the agent writes the spool and its
  session state through plain bind mounts (an operator whose uid or primary group is root is refused). A container
  escape on a rootful Engine lands as the operator's own account, rootless Docker narrows that for the agent and
  gateway, but the tools container does not support rootless yet (its self-test fails, so confined operations are
  refused) and remediation needs a rootful Engine for now. The
  user is validated as decimal `uid:gid`, a record with any other `container_user` unlocks nothing, and the self-test
  records the identity the container reported (`observed_user`), which the CI job asserts. Rootless Docker: `0:0`, which the user namespace maps to the operator. Rootful with `userns-remap`:
  refused with an explanation (`checks.docker_mode_supported: false`). Anything unrecognised (an unreadable
  answer, a non-Desktop VM on macOS) keeps uid 10001, so a misread mode fails closed. The tmpfs `$HOME` and
  working directory are owned by the chosen user. The self-test record gains `docker_mode` and
  `container_user`; `flags_sha256` takes the user as an input; a run refuses (`not-run`) and a debrief refuses
  (exit 2) when the detected user differs from the one the self-test ran as ("the Docker mode changed since the
  last passing self-test — re-run agent-selftest"), or when the mode is refused. The debrief runs its container
  and gateway as that user (`debrief_argv(..., user=None)`, `debrief._start_gateway(..., user=None)`).
- **vulnscan: `non_root` depends on the Docker mode.** Under rootless Docker the probe checks "uid 0 inside,
  not root outside" (`/proc/self/uid_map` maps uid 0 to a non-zero uid); elsewhere it is unchanged
  (`selftest_probe.render(..., rootless)`, `NON_ROOT_ROOTLESS`).
- **CI: `.github/workflows/vulnscan-linux-containers.yml`** (ubuntu-latest, rootful Docker,
  `permissions: contents: read`): builds the tools image and the goose agent image with the repository's own
  scripts and runs `tools-selftest` and `agent-selftest` against a local stub upstream with a placeholder key,
  then asserts the self-test ran as the runner's own `uid:gid`. This job is the real Linux test.
- **vulnscan: goose's self-test runs `goose recipe validate` (R7, rc.5).** goose 1.54.0 has
  `goose recipe validate <path>` (exit 0 valid, 1 invalid). Probed offline, read-only, non-root: it rejects a
  missing required field, broken YAML and an unreadable file, but accepts unknown keys (it only parses), so the
  key allowlist and the extensions match stay the policy check. `GooseDriver.selftest_entries` adds the check
  `goose_recipe_valid` (`selftest_probe.goose_recipe_entry`) on `/work/run/agentdef/recipe.yaml`, the checked
  copy a run loads.
- **Re-run `agent-selftest` once after installing rc.5, every runtime and every Docker.** The probe now prints
  the identity the container ran as (`SELFTEST-IDENTITY`, enforced by the new check `identity_matches`), and the
  probe text is hashed, so every fingerprint changes; goose's also gains `goose_recipe_valid`, and on a Linux Engine
  the container user changes too.

### Added

- **vulnscan: the daily scan looks up repositories in parallel.** New config key `scan_workers` (default 4, 1–8;
  1 keeps the old one-after-another behaviour): the scan roots' OSV lookups, then the fix plans' registry lookups,
  run that many at a time, network-bound work that used to wait in series. Results are merged in root order on the
  calling thread, so `summary.json` and the fix plans are the same as a serial run's. Each worker runs in a copy of
  the caller's context (a `subproc_confine` scope is a ContextVar, so it applies as it would serially), and the
  a root or fix plan that fails is recorded on its own
  (`scan of <root> stopped: ...`, `fix plan for <repo> stopped: ...`; the run is partially unscanned) while the other
  roots are kept, where one failing root used to end the whole collection. `apply-worktree` staging, servers and local
  runtimes stay serial.
- **vulnscan: the remediation agent runs on the GitHub Copilot CLI and the Codex CLI (agent-runtimes plan,
  phase 4).** `agent.framework: "copilot"` (new `vulnscan/agent_drivers_copilot.py`): Copilot CLI 1.0.95 with
  bring-your-own-key through the gateway and `COPILOT_OFFLINE=true` (no GitHub sign-in or token); the chat route
  by default, the Messages route with the new `agent.copilot_provider_type: "anthropic"` (Claude models only);
  `--available-tools` = the vulnscan tools only, every built-in of the pinned release in `--excluded-tools`,
  `--disable-builtin-mcps`, `--no-custom-instructions`, the agent definition loaded as a custom agent
  (`--agent`/`--add-dir`; `agent.recipe` must be `.github/agents/<name>.agent.md`). No published checksum, so
  (revision 12) the image's `copilot-build` stage runs `npm ci --ignore-scripts` from a committed lockfile
  (`data/vulnscan_agent/copilot/`) and `npm audit signatures` on a digest-pinned Node image, and checks a hash
  over the whole installed tree. `agent.framework: "codex"` (new `vulnscan/agent_drivers_codex.py`): Codex
  0.162.1 (`codex exec --json --ephemeral --ignore-user-config --ignore-rules --strict-config -s read-only`), the
  whole configuration as `-c` overrides (a custom Responses provider at the gateway, the vulnscan MCP server
  `required`, every tool-adding feature disabled), `CODEX_HOME` the empty tmpfs home (Codex reads
  `$CODEX_HOME/AGENTS.override.md` even with project docs off: the canary caught it), OpenAI models only, new
  keys `agent.upstream_responses` / `agent.key_file_responses`. Codex keeps one built-in no switch removes,
  `apply_patch`: decision D4, it runs only with the new `agent.accept_residual_tools: ["apply_patch"]` and a
  self-test showing the read-only sandbox rejects its writes. Both refuse every `agent.command` override and have
  no debrief. Self-test (new `vulnscan/selftest_cli.py`): a headless run against the loopback stub with a canary
  planted; since neither CLI reports a tool inventory, the checks judge every tool offered in every request
  (`copilot_*`, `codex_*`, incl. `codex_home_fresh` and `codex_residual_write_blocked`); Codex's probe uses
  `agent.model`, whose catalog entry decides its tools, so the model is part of `flags_sha256`. Gateway:
  `--responses-reserve-tokens` (Codex sends no `max_output_tokens`; runs reserve `agent.max_output_tokens` per
  call instead of being refused), and the Responses route allows `client_metadata` (flat strings), `namespace`
  tools (of function/custom tools) and a client-run `tool_search`, and checks tool lists carried in `input`
  items. Every shape was observed with the pinned releases' macOS builds against the stub. The driver contract
  moved to `vulnscan/agent_driver_base.py` (re-exported by `agent_drivers`); `agent_drivers.driver_for` /
  `validate_settings`; `ImageRecipe.build_args`. `vulnscan-agent-image.sh` and `09-accept-framework.sh` take
  `FRAMEWORK=copilot|codex` (codex: sigstore check with `cosign`, Rule S-10 age check, the D4 prompt).
  Live acceptance with real keys is still to run.
- **vulnscan: severity from CVSS; unscored advisories count as HIGH (index reliability report R1).**
  New `vulnscan/cvss.py` (no dependency): CVSS v3.0/v3.1 base scores per the specification (each
  version's `Roundup`) and CVSS v4.0 by the official FIRST algorithm (macro vectors, look-up table,
  severity-distance interpolation; a port of the FIRST reference calculator, BSD-2-Clause), banded
  LOW / MODERATE / HIGH / CRITICAL. `osv.severity` is now the higher of the advisory's `CVSS_V3` /
  `CVSS_V4` vectors (top-level and `affected[].severity`) and its `database_specific.severity` label.
  An advisory with neither is **unscored**: it counts as the new config key `unscored_as` (default
  `"high"`; `--unscored-as` for `scan` / `inventory` / `runtimes`) instead of the silent MODERATE
  default (`engine.UNRATED_AS` is gone). `summary.md` marks such findings `UNSCORED (as HIGH)`, adds a
  banner and an *Unscored advisories* section; `review` counts them; `status --project` shows them as
  `UNSCORED`. New `Finding.rated` / `Finding.unscored`, `Report.unscored_as`, `Report.apply_unscored()`,
  `Report.unscored_findings()`; the MCP `list_findings` rows carry `rated` and `unscored`.
- **vulnscan: missed-run catch-up and a staleness alert (R3).** `daily --catch-up` runs the daily scan
  only when the last completed run is older than `stale_after_hours` (or there is none), after a new
  `run-stale` / `run-missing` desktop notification; otherwise it exits 0 silently. On macOS,
  `schedule install` adds a second launchd agent, `io.agentteams.vulnscan.catchup` (`RunAtLoad` plus
  every 6 h), so a run missed while the Mac was powered off is caught up at login (`schedule remove`
  removes both; `schedule status` reports it). `daily` and `schedule status` now print the staleness
  warning too. systemd already catches up (`Persistent=true`); cron is documented as not catching up.
- **vulnscan: say what we cannot see (R5).** Discovery now lists Go (`go.sum`, else `go.mod`), Maven
  (`pom.xml`), Gradle (`gradle.lockfile`, else `build.gradle*`), RubyGems (`Gemfile.lock`), NuGet
  (`packages.lock.json`, else `*.csproj`), pnpm and container images (`Dockerfile*`, `*.Dockerfile`,
  `Containerfile`, compose files), reported unscannable with the reason `unsupported ecosystem: <name>`
  (Cargo, conda and Lean now use the same wording). New coverage state **`unsupported ecosystem`** for a
  workspace whose only manifests are unsupported (it was `nothing to scan`); mixed workspaces keep their
  state and the coverage section lists their unsupported files. `status --project` reports
  `unsupported_manifests`. Rule S-VM (`security_rules_invariant` v=15) reports `unsupported ecosystem`
  as a coverage gap (CONDITIONAL); `nothing to scan` stays not a finding. Example snapshots
  regenerated.

- **vulnscan gateway: the host's DLP context reaches the containerized gateway (roadmap B2; hardening
  plan W2 residual).** New `vulnscan/gateway_context.py`; before every gateway start (run,
  `agent-selftest`, debrief) the launcher gathers, on the host: its host names (`gethostname()` full
  and short, macOS `scutil` ComputerName/LocalHostName, best effort, and the server-kit `hosts.conf`
  ssh targets' host parts, `-J` hops and `ssh -G`-resolved aliases; `hosts.conf` names themselves are
  never redacted, since the agent targets servers by them), the union of every enrolled project's
  `private_packages`, and `~/.config/agentteams-secrets/*.env`. Names go to `<gateway dir>/dlp/`
  (0700/0600, regenerated each start, symlinks refused) mounted read-only at `/run/dlp`; each secrets
  file is mounted read-only at `/run/secrets/dlp/<name>`. New gateway flag `--dlp-hostnames-file`; the
  argv carries only fixed in-container paths, never a host name, package name or secret.
  - **Intentional argv change:** the golden gateway argv gains the context mount and the
    `--dlp-hostnames-file` / `--dlp-private-names-file` (and per-file `--dlp-secrets-file`) flags.
    `flags_sha256` hashes them with fixed placeholder paths, so machine values never move it, but the
    fingerprint changes once: run `agent-selftest` again after upgrading.

- **vulnscan: the executor's git, npm and server-kit runs move into a hardened tools container
  (baseAgent hardening plan, W1; decision D1).** New `vulnscan/subproc_confine.py`,
  `vulnscan/subproc_confine_ssh.py`, `vulnscan/tools_image.py` and the image context
  `agentteams/data/vulnscan_tools/` (Dockerfile, `egress_proxy.py`, `selftest.py`,
  `vulnscan-with-token`, `git-credential-vulnscan`).
  - Every git command of a granted op (`stage-fix`, `open-pr` and the checks before them) and of
    `apply-worktree` staging, `npm audit fix`, and the server kit (`server-audit`, `server-dryrun`,
    the daily `servers` audits) run in a throwaway container: `--read-only`, `--cap-drop ALL`,
    `no-new-privileges`, your uid (never root), empty tmpfs `$HOME` and `/tmp`, and only the mounts
    the command needs (git dirs read-only for queries; the worktree writable only under a scratch
    root; never the home directory or `~/.ssh`, `~/.config/gh`, `~/.aws`, signing keys ...).
  - Network per operation: none, or an internal network whose only exit is a CONNECT proxy allowing
    exactly origin's host (git), `registry.npmjs.org:443` (npm) or the hosts.conf target's first hop
    (ssh, with a generated ssh config, the target's known_hosts lines and its identity files only).
  - Push credentials: `gh auth token` on the host, handed to the container on stdin and given by an
    in-image credential helper to origin's host only; never in an argv, a file or the container
    config. ssh origins are rewritten to https. `gh pr list` / `gh pr create` stay on the host.
  - New commands `tools-image build` and `tools-selftest`, `scripts/vulnscan-tools-image.sh`
    (Node.js 24.21.0 pinned by sha256 per architecture from its GPG-signed `SHASUMS256.txt`, base
    image by digest), and `scripts/vulnscan-operator/10-accept-tools-container.sh` (live acceptance:
    build, self-test, one confined stage-fix in the sandbox repository, one open-pr readiness check).
  - New config block `confine` (`subprocesses`, `image`, `ssh_identity`), validated at load.
- **Breaking (fail closed):** with `confine.subprocesses` unset (default true), executor ops are
  **refused** (`tools container unavailable: ...`), `apply-worktree` stages nothing and `servers`
  hosts are reported unscanned until the tools image is built and `tools-selftest` has passed for it.
  Nothing falls back to the host. `"confine": {"subprocesses": false}` restores the host behaviour as
  an explicit opt-out, announced on stderr and at the top of every `review`. The test suite turns the
  default off explicitly (`tests/conftest.py`) because it drives host git; the confined path has its
  own tests with Docker mocked.

- **vulnscan gateway: DLP on every model request, and a peer-credential Unix listener (baseAgent
  hardening plan, W2; decision D3).**
  - New `vulnscan/gateway_dlp.py`, always on, on the chat, Messages and Responses routes after the
    deny-by-default policy. **Blocks** (400, `refused`, reason `dlp: <class>`, counted in `spend.json`
    `dlp_blocks`; the matched text is never echoed or written) private keys, AWS, GitHub, GitLab,
    Anthropic, OpenRouter, OpenAI, Slack, Google, Stripe, npm and PyPI credentials, signed JWTs, bearer
    tokens, passwords in URLs, secret-named assignments of random-looking values, high-entropy
    `UPPER_SNAKE=` assignments, and by exact match the gateway's upstream keys and every secret value
    of its key files, `--dlp-secrets-file` files and `~/.config/agentteams-secrets/*.env` when present.
    **Redacts and flags** (`dlp_redactions`) home paths (to `~`, which the executor expands back),
    email addresses, private IPv4/IPv6 addresses, host names (`--dlp-hostname` plus its own) and
    private package names (`--dlp-private-names[-file]`, fnmatch) in message text only: tool-call
    arguments, `tool_use` inputs, ids and signed thinking/reasoning blocks are never changed. Digests,
    git SHAs, `sha256:`/`sha512-`/`h1:` pins, UUIDs, CVE/GHSA ids, versions and `data:` base64 media
    are not blocked; the regexes are linear and repeated history is not rescanned.
    `--dlp-responses` flags secrets in replies (`dlp_response_flags`) without altering them.
  - `vulnscan review` lists DLP blocks and reply flags of the latest run under Anomalies, with redaction
    counts beside them.
  - New `vulnscan/gateway_peer.py`: `--listen unix:PATH` binds a 0600 socket in an owner-only
    directory and admits only `--peer-uid` (default: its own), read from the kernel (`SO_PEERCRED` /
    `LOCAL_PEERCRED`), for host-side use. Runs and debriefs keep TCP on the container network.
  - Wired into runs, the self-test and debriefs by the host DLP context entry above (roadmap B2).

- **vulnscan: the remediation agent runs on Claude Code (agent-runtimes plan, phase 3).**
  - `agent.framework: "claude"`: a Claude Code 2.1.296 runtime driver. The image's `cli-claude` stage
    installs the native linux binary, sha256-pinned; `vulnscan-agent-image.sh FRAMEWORK=claude` takes the
    digest from the release's GPG-verified `manifest.json` (Anthropic's release key, fingerprint checked)
    and compares it with the pin. The run is `claude --bare -p` with `--tools ""`, `--strict-mcp-config`,
    the vulnscan MCP server inline in `--mcp-config`, `--allowedTools "mcp__vulnscan__*"`,
    `--permission-mode dontAsk` and the team's `.claude/agents/vuln-remediation.md` appended to the
    system prompt, from the empty working directory. The container holds only a dummy
    `ANTHROPIC_API_KEY`. `ANTHROPIC_BASE_URL` is the gateway's Messages route, every model alias and
    helper model is pinned to `agent.model`, and updates, telemetry, experimental betas, auto memory and
    tool search are off. `agent-chat` resumes the named session (`claude --bare --resume`), not yet
    exercised live. claude takes no `agent.command` override: the lockdown is part of the driver, and the
    self-test always runs the command a run would use.
  - Gateway wiring per driver dialect (`agent_upstreams`): new keys `upstream_messages` (default
    OpenRouter's `/api/v1`), `key_file_messages` (default `~/.config/agentteams-secrets/anthropic.env` for
    `api.anthropic.com`, else `key_file`), `models`, `prices`, `anthropic_betas`, `max_output_tokens`
    and `max_turns`. With `claude`, `agent.model` must be an Anthropic model, and `api.anthropic.com`
    needs `agent.prices`. goose's gateway command is unchanged.
  - The self-test gains `provider_apis_blocked` (Anthropic, OpenAI and xAI unreachable; an HTTP error
    status now counts as reachable for `internet_blocked` too). For claude it also runs Claude Code headless
    against a loopback stub with a canary planted (`.mcp.json`, `~/.claude.json`, settings hooks, an
    agent, a skill, `CLAUDE.md`, `AGENTS.md`). It fails unless the reported tools are only
    `mcp__vulnscan__*` (plus `EndConversation`), only the vulnscan MCP server is attached and nothing
    planted took effect (`claude_*` checks; the tool inventory is kept in the record's `detail`).
  - `scripts/vulnscan-operator/09-accept-framework.sh` (`FRAMEWORK=claude`): the operator's live
    acceptance run: image, self-test with the tool inventory, a one-day stage-fix grant, one supervised
    agent run, then the outcome, the spend and the gateway's refusal reasons.

- **researchteam integration fixes (review of 2026-10-23, items A2–A5).**
  - Scanner coverage: `requirements*.lock` and `requirements*.in` are read like `requirements*.txt`
    (scan only; a staged fix still edits only `requirements*.txt`). A `pyproject.toml` next to
    requirements files is no longer skipped: its PEP 621 `[project].dependencies` and
    `optional-dependencies` `==` pins are scanned, a pin already listed alongside is not counted twice,
    and loose entries no requirements file pins are reported unscannable. `Cargo.lock`, conda
    `environment.yml`/`.yaml` and Lean `lake-manifest.json` are reported unscannable with the reason
    ("Rust/crates.io: not supported", "conda: not supported", "Lean: not supported") instead of being
    skipped silently. Brief `exclude_paths`/`private_packages` and the operator's `exclude` apply as for
    every manifest.
  - New coverage state `nothing to scan`: a workspace with no dependency manifest at all (coverage section,
    `review` and `vulnscan status --project`, which now reports it ahead of `not enrolled`). Rule S-VM no
    longer treats it as a finding (`security_rules_invariant` v=13 → v=14).
  - `project-description.schema.json` declares the Layer-2 brief keys `layer2_profile`, `frozen_surfaces`
    (Rule 15 surface ids), `researchteam_notes`, `governance_agents`, `license` and `methodology_coverage`
    as typed optional keys, so researchteam-derived briefs and its scaffold validate strictly. Other
    unknown keys are still refused. Documented in `DESCRIPTION-FORMAT.md`.
  - The team builder (all frameworks) writes into the brief agentteams already resolves
    (`.agentteams/brief.json`, else a root `brief.json`), updates it in place keeping keys it did not ask
    about, and creates `.agentteams/brief.json` only when neither exists, so it no longer shadows a root
    `brief.json`.
  - Orchestrator `available_workflows` v=6 → v=7: rc.2 added the `vulnscan/*` dependency-fix PR review
    protocol to the fence without a version bump. There is no automated check that a fence body change
    bumps `v=` (the merge engine ignores it; see `FENCE-CONVENTIONS.md`).
- **vulnscan: enrol every project on the machine.**
  - `vulnscan enroll [DIR…] [--discover DIR] [--level L]` (operator only: a terminal, refused on CI)
    finds agentteams workspaces, groups clones and worktrees by normalised origin (`host/owner/name`,
    read from the repository config as text), asks once per owner, and writes the machine-local registry
    `~/.config/agentteams/projects.json` (mode 600). Levels come from each brief; setting one shows the
    brief diff first.
  - `daily` scans `repo_roots` plus each enrolled project's fix checkout at `scan` or `remediate`, minus
    the new `exclude` config key and duplicates. `vulnscan roots` shows each root's source.
  - The daily summary and `review` gain a Coverage section: fixable, scan-only, not covered by the grant
    yet, opted out, excluded, unanswered, duplicate checkout, missing on disk, not a git repository.
  - `vulnscan status --project DIR [--json]`: one project's level, last scan, open findings, recorded fix
    branches and PRs, and grant coverage; read-only, no network.
  - `grant sign --from-registry` proposes the fix checkout of every project enrolled at `remediate`
    (never `scan`, `off` or unanswered; never a clone of a protected repository). It shows only the
    change since the previous signed grant (additions and removals by owner, unchanged as a count) and
    asks y/N per owner for the additions; it needs a terminal and refuses on CI. The signing review is
    unchanged and its digest covers every root.
  - The executor refuses `stage-fix` and `open-pr` on a repository the registry enrols below `remediate`
    ("enrolled at `<level>`: scanning only"), and `get_fix_plans` heads those plans "scan only".
    Repositories not in the registry keep the grant as their only scope. An unreadable registry refuses
    repo operations. The registry only narrows what is scanned and proposed; it never authorizes a
    change (signed grants do), and the terminal check of `enroll` and `--from-registry` is not
    authentication.
  - Hardening from the security review. The protected-repository check also compares the push URL git
    itself would use (`remote.origin.pushurl`, `url.*.pushInsteadOf`; hardened `git remote get-url
    --push`). An enrolled checkout whose origin changed since enrolment, or an unregistered repository
    nested in one, is refused ("re-run enroll"). `registry.load` refuses a registry file that is a
    symlink, not yours or group/world-writable; the identity reader refuses a `.git` file, `commondir`
    or `config` that is not a regular file of at most 1 MiB, and the executor then refuses. `grant sign
    --from-registry` groups roots by the owner of their current origin and marks `ORIGIN CHANGED`.
  - `vulnscan status --project` adds `coverage_state` (the coverage vocabulary, plus `not enrolled`),
    `last_scan_partial`, `brief_level` and a `mismatch:` problem. `enroll` skips a project whose brief
    block is invalid and shows why, instead of treating it as unanswered.
- **Per-project vulnerability-scanning intent in the brief.**
  - New `vulnerability_scanning` block in `project-description.schema.json`: `level` (`off`, `scan`,
    `remediate`), `exclude_paths`, `private_packages`, `include_dev`, `delivery` (`pr` or `plan`) and
    `base_branch`. Unknown keys are refused. A privacy guard refuses host names, IP addresses, URLs,
    absolute paths, `..`, `~`, and catch-all `exclude_paths`/`private_packages` entries made only of
    wildcards and separators (`*`, `**`, `*/**`, `.*`). The `vulnerability_remediation` capability is
    unchanged: it still selects the ops team's vuln-remediation agent.
  - New module `agentteams.vulnscan.project_policy`: `read_policy`, `find_brief`, `is_private` and
    `set_level`. `read_policy` never raises; a missing, invalid or unreadable block counts as
    unanswered.
  - Operator choices win: a brief only narrows what leaves the machine, never what is checked. A
    repository the operator enrols at `scan`/`remediate` or lists in `repo_roots` is scanned even when
    its brief says `level: off` (`brief_off`; the Coverage section reports "brief says off; scanned by
    operator enrolment"). Only an enrolment at `off` skips it (`opted_out`). The operator's `exclude`
    paths go into the scan itself, so those manifests are never read or sent to OSV.
  - `exclude_paths` manifests are skipped (`excluded`). `private_packages` are never sent to OSV, PyPI
    or npm (PyPI names compared per PEP 503); the summary and the Coverage section only count them per
    repository (`withheld`), and `summary.json`, which the agent's MCP server reads, never names them. A
    lockfile that holds private packages is not given to `npm audit fix`. `include_dev` decides, per
    project, whether dev-only findings count (`Finding.count_dev`). The executor refuses `stage-fix` and
    `open-pr` when the brief's level is set below `remediate`, refuses `open-pr` for `delivery: plan`,
    and uses `base_branch` as the PR base (refusing when origin has no such branch).
  - `agentteams --set-vulnscan LEVEL` writes the level into the brief. It shows a diff and needs its
    own y/N on a terminal; `--yes` does not answer it. Without a terminal, it writes only with a
    matching `--set-vulnscan-confirm-sha256`.
  - `--update` and fleet runs print "vulnerability scanning: unanswered" for each project that has no
    level, and the fleet report counts them. Neither command writes machine state.
  - The team-builder intake asks for the level. `scan` is recommended, and the question explains what
    leaves the machine. Rule S-VM now reads `vulnscan status --project .` (`coverage_state`,
    `last_scan_partial`; `security_rules_invariant` bumped to v=13). The orchestrator gains a review
    protocol for `vulnscan/*` PRs.
- **`python -m agentteams.vulnscan`: known-vulnerability scanning and remediation for repositories and
  servers.**
  - It reads PyPI, npm and Packagist lockfiles and pins, and checks every exact version against OSV.dev,
    including malicious-package (`MAL-*`) records.
  - It judges Node.js, PHP and Python runtimes against live release data: security releases and
    end-of-life lines.
  - `fix` plans and makes the smallest clean upgrade. It honours the 14-day release cooldown and gates
    major jumps. npm runs lockfile-only with no install scripts.
  - `daily` and `schedule` run it every day through launchd, a systemd user timer or cron. Each run has a
    heartbeat, a new-findings diff and a notification.
  - The bundled server kit (`server-kit`) audits and patches Linux hosts over SSH. It is a dry run by
    default; app upgrades roll back automatically, and a host with compromise indicators is not patched
    in place.
  - Vulnerability knowledge is fetched live, never hardcoded. All user configuration and results live in
    XDG user directories, outside any repository; a test keeps operator data out of the shipped files.
  - See `docs_src/vulnerability-remediation-guide.md`.
- **Agent-driven, unattended remediation (opt-in).**
  - The new `vulnerability_remediation` capability adds a request-only `vuln-remediation` agent: a
    goose orchestrator sub-recipe whose grant is read and search only.
  - Agents run in a credential-free Linux container behind a key-injecting, spend-capped egress
    gateway. They queue requests through the `vulnscan` MCP server.
  - A host-side executor performs a request only under an operator Ed25519-signed **standing grant**,
    which is scoped, expires within 30 days, and is use-counted in a MAC-chained ledger. A HALT
    check runs before every use.
  - New commands: `vulnscan review` (after-action review and acknowledgement) and `agent-selftest`
    (isolation proof, a precondition for agent mode).
  - `@security` gains **Rule S-VM** (continuous vulnerability monitoring and standing grants;
    `security_rules_invariant` v=13, which includes the `status --project` rows above).
- **The vulnscan operator loop: escalations, notes, debriefs and reports.** See "When the agents
  stop" in `docs_src/vulnerability-remediation-guide.md`.
  - The agent's new MCP `escalate` tool records a ledger escalation that blocks remediation. The
    executor decides the scope: everything for `malicious`, `ioc` and `integrity`, otherwise the
    canonical target. More than 10 in one run become one global `escalation-flood`. New commands:
    `vulnscan halts` lists escalations and `@security` HALTs and prints the `HALT-RETRACTED` spec
    to sign. `vulnscan resolve` clears `other` after an interactive confirmation, and serious kinds
    only with an operator Ed25519 signature.
  - `vulnscan say` leaves operator notes. The launcher folds them into the next run's task and
    ledgers them by id and SHA-256. They never widen a grant or suppress an escalation.
    `say --from-gh` imports one `/vulnscan note` PR comment, and only on request.
  - `vulnscan agent-chat` resumes a past run's goose session for a read-only debrief: the spool is
    read-only and the debrief has its own gateway, budget, time cap and token cap. The new gateway
    option `--max-tokens-total` enforces the token cap.
  - The agent's new MCP `submit_report` tool hands its report to the executor, which stores it
    fenced under `<run>/agent-report/report.md`. With an operator-signed publish grant
    (`vulnscan publish-grant`), the executor pushes the report, review and summary without force to
    the `reports` branch of a preflighted private ops repository. `vulnscan publish` does the same
    by hand. `vulnscan-publish` is added to `GATE_ACTIONS`, so a HALT on it stops publishing.
  - `vulnscan review --gh-replies` lists replies on the agents' PRs as inert data; `say --from-gh`
    imports only your own `/vulnscan note` comment, after showing it and a terminal `y`. The
    published review fences all agent- and repository-derived text, and published files have home
    paths, this machine's hostname and private IPv4 addresses scrubbed. Content is scanned before a
    publish use is reserved; injection-pattern hits inside fences are allowed and counted.
  - From the first multi-repository run: fix plans are written per git repository
    (`fixplan-<name>-<sha8>.md`, headed by the exact `stage-fix` target) and list npm lockfile
    fixes (with `major-held`, `workspace-held` and `npm-unavailable` holds); each agent run keeps its
    own status, transcript and report (`agent/runs/<run id>/`), and a run that submits no report of
    its own is `agent-error`; the gateway counts connection failures as `upstream_errors`;
    `stage-fix` stages tracked files under ignored directories (`git add -u`, exact staged set),
    removes its own branch after a failed attempt, and disables repo-configured commit signing.
    A nested clone of another owner's project gets a plan with no target (update or remove it locally).
  - npm `stage-fix` runs npm again: its user and global config were the same empty file, which npm
    refuses ("double-loading config"), so every npm fix had found nothing. stage-fix now reports
    `npm failed: …` when npm cannot run, and a second scan the same day removes the first scan's plans.
  - The executor serves at most 200 spool requests per pass (more open an `escalation-flood`),
    sets aside requests left from a crashed run, and `serve-requests` by hand refuses while a run
    holds the run lock. Escalations on a linked worktree block its main repository.
  - **Behaviour change:** notifications carry fixed text only (ids, counts and state words). A
    `notify: "command:..."` program now receives the message as its last argument instead of a
    summary path.
  - **Behaviour change:** `open-pr` opens the pull request on `origin`'s own repository
    (`gh pr create --repo HOST/OWNER/REPO`, from `origin`'s URL); an `origin` not of that form fails
    the request before anything is pushed. Before, gh chose the base repository, and in a fork with an `upstream` remote it
    could pick the upstream project.
  - `agent-selftest` refuses without `agent.key_file`; `agent-image build` and a signed grant that
    does not verify end with a message and exit 1 or 2 instead of a traceback. The review's actions
    table keeps one row per action, `halts` always reports its HALT section, and "Findings not acted
    on" matches `~`-style repository roots.
- **Docs: Automated Remediation: Step-by-Step Setup** (`docs_src/vulnscan-automation-walkthrough.md`)
  with terminal screenshots generated from real runs (`scripts/gen_vulnscan_screenshots.py`), and the
  **`vulnscan` API reference** (`docs_src/api-reference/vulnscan.md`).
- **vulnscan hardening (remediation pass 2).**
  - `--confirm-review-sha256` now works for `grant sign`, `publish-grant sign` and `resolve`: the
    review digest covers what you chose (and the lifetime), not the id and times each run mints, and
    no longer depends on the working directory.
  - The executor refuses `stage-fix`/`open-pr` in the repository of the agentteams installation, of
    `agent.team_dir`, of every grant's governance directory and of the publish ops repository
    (compared by git common directory, so worktrees count).
  - `agent.team_dir` is validated before it is mounted (not home, an ancestor of home, or at, inside
    or above `~/.config/agentteams` or a credential directory); the self-test also checks that
    `.config/agentteams/keys` is unreachable, and its record is bound to the container flags
    (`flags_sha256`): **re-run `agent-selftest` once after upgrading.**
  - New gateway backstops: `agent.max_tokens_total` (default 10 000 000) and a refusal after
    `agent.max_unmetered_calls` (default 20) successful replies without usage, unless
    `agent.allow_unmetered`; a client that hangs up mid-stream is still metered, and upstream error
    replies are counted separately (`upstream_errors`).
  - `agent.team_dir` may not contain `agent.key_file` or the operator signing key (it is mounted into
    the container). The self-test's network probe catches only network errors, so a fault in it fails
    the test instead of reading as "internet blocked". The packaged server kit and the agent
    Dockerfile are integrity-pinned; a planted IOC terminator now stops `remote.sh` before ssh runs.
  - Publish preflight also refuses other collaborators, pending invitations and any deploy key, and
    fails closed on API errors. The fence rule that lets quoted injections through follows CommonMark
    (a longer closing run closes; an unclosed fence fences nothing), and a file with an HTML-block start
    or a non-CommonMark line break outside fences gets no exemption, closing three bypasses.
  - **Behaviour change:** the daily server audit runs the packaged server-kit scripts with your
    `hosts.conf`/`apps.conf`; the exported copies are no longer executed by the daily job. Extra
    `ioc-*.txt` files in the server-kit directory are embedded as data.
- **vulnscan hardening from the test campaign.**
  - Scanning: an OSV batch reply that is short or malformed makes the run unscanned (exit 3);
    OSV pagination is bounded; an advisory detail that fails in the parallel fetch is retried once,
    sequentially; a runtime whose version cannot be read is unscannable, never clean.
  - Fixes: npm runs on a scratch copy of `package.json` and the lockfile with empty user and global
    config, the public registry, `--strict-ssl=true` and `--ignore-scripts`, so a repository
    `.npmrc` is never read (npm workspaces fail closed). A malformed lockfile fails the request with
    a ledger row. A v1 lockfile's `resolved` URLs are checked against the registry allowlist.
  - `open-pr` is idempotent: a retry reuses an open same-repository PR whose branch holds the staged
    tree, or creates the PR without pushing when the remote ref is the staged commit; it refuses
    other content. After the PR the executor's worktree is removed and the branch kept.
  - Ledger: an incomplete final row names the recovery; appends fsync; a ledger key error refuses
    instead of crashing.
  - A SIGTERM during `agent-run` removes both containers, records `agent-error` and exits 143.
  - **Behaviour change:** the scheduled job no longer bakes in `SSH_AUTH_SOCK`. A launchd agent
    gets the login session's socket; under systemd or cron, set `IdentityAgent` in `~/.ssh/config`.
  - `schedule remove` leaves a user with no crontab without one, and reports a failed crontab write.
  - The gateway serialises upstream calls (at most one call can overshoot a cap) and validates
    `--budget-usd`, `--listen` and `--upstream`; a non-numeric `Content-Length` gets 400.
  - The MCP server bounds request lines, validates `params` and writes spool files atomically;
    `list_findings` sorts malicious first, then by severity, and returns `total` and `truncated`.
  - Each grant file must be a regular file you own, not group/world-writable and not a symlink. An
    unreadable `*.json` file in a grants directory makes repository operations refuse.
  - `~/.local/state/agentteams` is a protected write root with Claude `Edit(...)` deny rules (see
    Security). Every vulnscan module is pinned in the integrity manifest.
- **vulnscan hardening, test round 2.**
  - **Behaviour change:** `agent-selftest` needs `agent.team_dir`; it no longer falls back to a
    directory inside the state directory. `team_dir` is also refused at, inside or above the
    vulnscan state directory, and when it is not yours or is group/world-writable.
  - A grants directory, the verify-keys directory and the verify-key file are refused when they are
    a symlink, not a directory (or file), not yours, or group/world-writable.
  - `review` prints an overdue notice. `review --since` and `--run` (`publish`, `agent-chat`) must
    be `YYYY-MM-DD` (else exit 2). An unusable `vulnscan.json` exits 2 with the reason, now
    checked key by key, on every command that reads it. `scan`/`fix` on a missing path and
    `inventory` with a missing log exit 2.
  - `daily` takes `<state>/daily.lock`: a second concurrent run exits 3 with a message and writes
    nothing. The heartbeat is written atomically; a full disk exits 3 and still notifies; an
    unreadable earlier `summary.json` is skipped with a note. `fix_mode: apply-worktree` clamps the
    cooldown to at least 14 days, runs `validate_diff`, checks a reused worktree, and refuses a
    repository without `origin/HEAD`.
  - **Behaviour change:** the scheduled job bakes in only `PATH`, `HOME`, `XDG_CONFIG_HOME`,
    `XDG_STATE_HOME`, `AGENTTEAMS_VULNSCAN_CONFIG_DIR`, `AGENTTEAMS_VULNSCAN_STATE_DIR`,
    `AGENTTEAMS_SERVER_KIT_DIR` and `AGENTTEAMS_SERVER_KIT_LOGS` (`schedule.JOB_ENV_VARS`), so an
    API key in another `AGENTTEAMS_*` variable never lands in the plain-text job file. `--hour` and
    `--minute` are range-checked, `%` is escaped for cron, and `schedule remove` under systemd
    tolerates units that are not installed.
  - `stage-fix` (`executor.validate_diff`): a pin may change only its version, upward, to a final
    release; `--hash` files are never edited (`fix` holds them back as `hash-held`); renames,
    deletions, mode changes and symlinks are refused; an entry with a URL in `version` and no
    `resolved` is refused; workspace `link`/`file:` entries pass only in-repo and unchanged; a root
    `workspaces` change is refused.
  - `fix --apply` and `stage-fix` (`executor.stage_fix`, before any checkout) refuse a repository
    whose own git config defines a filter driver, or that git refuses to open (e.g.
    `safe.directory`: "git refuses to read this repository (...) — fix it by hand";
    `fix.git_config_problem`). git queries run hardened (`executor.query_git`).
  - **Behaviour change:** `run-host.sh` skips an `apps.conf` entry whose flags carry `--apply`,
    `--restart-services` or `--reboot` (split on any whitespace) and counts it as a failed step
    (exit 3): "apps.conf flags may not contain --apply, --restart-services or --reboot (found …)".
  - A spool request that is not a regular file (e.g. a FIFO) is opened with `O_NONBLOCK`, refused
    and set aside without blocking the serving loop (`executor._read_request`).
  - The schedule refuses control characters in a baked environment value
    (`schedule.job_environment`); `schedule install` reports a plan error and writes nothing.
  - `agent.debrief_max_tokens` must be an integer 1..100000000; bools, floats and strings raise
    `ValueError` (`debrief.debrief_max_tokens`).
  - A run refused for any reason while another run or debrief holds the run lock writes nothing
    (`agent_run.run_agent` returns `not-run` with `status_written: False`); every other not-run
    reason is decided under the lock.
  - **Behaviour change:** `run-host.sh` stops before any change when the first L1 audit exits 2
    (config, exit 2), 3 or prints no `RESULT` line (exit 3), or cannot reach the host (exit 1), and
    with exit 4 on compromise; otherwise it exits with the worst step result (0/1/3/4). Host names
    must match `^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$` and `all` is reserved. `remote.sh` streams only
    `L1-audit.sh` to `L5-containers.sh`. L3/L4/L5 options without a value exit 2. IOC files are
    embedded with CR stripped, and a binary one exits 2. L1 reports MODERATE without apt/dnf, or
    with manifests but no `python3`.
  - Notifications: on macOS the text is passed as an AppleScript string, so non-ASCII shows
    correctly; `notify.send` never raises.
  - Gateway: `spend.json` is written atomically; `--max-tokens-total` below 0 exits 2.
    `debrief_limits` refuses NaN, infinity, booleans and strings. A SIGTERM during `agent-chat`
    removes its containers.
- **vulnscan fixes from the first live supervised runs** (goose 1.37.0, GLM 5.3 via OpenRouter; the third
  run staged and opened a correct dependency PR for $0.06).
  - goose could not create its log directory (the sessions bind mount makes Docker create `$HOME/.local`
    root-owned) and stopped before its first model call: `XDG_STATE_HOME` now points inside the writable
    sessions mount, so goose's logs also survive as `<run>/agent/goose-data/state/goose/logs`. The self-test
    checks it (`goose_dirs_writable`).
  - A run whose agent exits 0 without a single model call is `agent-error`, not `completed`.
  - **Behaviour change:** the default recipe is `.goose/recipes/vuln-remediation.yaml`; the generated
    orchestrator's prompt is a role check, so a one-shot run of it answered that and stopped.
  - **Security:** the scheduled job's `PATH` is no longer the installing shell's whole `PATH`, which put
    project virtualenv `bin` directories (agent-writable repositories) ahead of `git`/`gh` for the
    unsandboxed job. It holds only the directories the job's tools resolve to, plus the system
    directories, never one inside a git work tree under `$HOME` (`schedule.job_path`); the job runs
    Python with `-P`. Reinstall the job (`schedule install --apply`) to pick this up.
  - Local runtime findings use the target `this-machine` instead of the hostname (the agent took the
    hostname for a server); the task text limits server operations to configured server names.
  - Operator scripts sign from an empty temporary directory (a `pipx` install under `~/.local` made signing
    from `$HOME` refuse), and `03-configure.sh` takes the OpenRouter key from the checkout's `.env`.
- **vulnscan operator tooling and screenshots.**
  - Packaging: a wheel built from a working tree no longer ships `__pycache__` bytecode left by a test
    run (`[tool.setuptools.exclude-package-data]`; `MANIFEST.in` covered only the sdist). The shipped
    `.pyc` made the signing install-location check report a clean install as modified
    (`tests/test_packaging_no_bytecode.py`).
  - The walkthrough's signing and resolving commands use `python -P -m agentteams.vulnscan …`: the current
    directory stays off the import path (install-location criterion e).
  - The grant-sign and resolve screenshots are real captures from a clean install in a terminal
    (`scripts/gen_vulnscan_screenshots.py --installed`; `scripts/capture-signing-screens.sh`).
  - Operator scripts: `scripts/vulnscan-acceptance.sh` (read-only Part D checks, report written outside the
    repository) and `scripts/vulnscan-agent-image.sh` (goose download checked against the digest GitHub
    publishes, base image pinned by digest, `agent-image build`, `agent-selftest`).
  - `scripts/vulnscan-operator/` runs a first setup in order: `01-install.sh` (`pipx install` with
    `[signing]`), `02-sandbox-repo.sh` (a private sandbox repository), `03-configure.sh` (Steps 1, 4, 5,
    6), `05-first-run.sh` (a narrow `stage-fix` + `open-pr` grant on the sandbox, `daily`, one
    supervised `agent-run`, `review`), `06-sigterm-check.sh` (Part D #9), `07-schedule.sh` (the daily
    job) and `08-enable-agent.sh` (the unattended grant, `agent.enabled`, the daily job). There is no
    `04`: Step 7 is `scripts/vulnscan-agent-image.sh`. `03-configure.sh` takes the OpenRouter key from,
    in order, the `OPENROUTER_API_KEY` line of the agentteams checkout's `.env` (or
    `AGENTTEAMS_ENV_FILE`), `~/.config/goose/goose-backend.sh`, goose's keychain entry (skipped with
    `GOOSE_KEY=0`), then a hidden-input paste, and writes it to
    `~/.config/agentteams-secrets/openrouter.env` (mode 600). With two grants already valid,
    `08-enable-agent.sh` offers to revoke the one that expires first, and exits without signing if
    you decline. The walkthrough's Step 6 example `key_file` is now that path.
- **vulnscan documentation remediation.** Code fixes found while checking the docs against the code,
  and the docs that describe them.
  - Signing on Homebrew Python (`cli/signer_location.py`): the base interpreter (`sys.executable`,
    and `sys.prefix` outside a venv) may live in a git work tree when git ignores that path
    (Homebrew's `Cellar/`). The agentteams package and a venv's `sys.prefix` are still judged
    strictly, so a `pip install` into Homebrew's Python without a venv is still refused. The
    recommended install is `pipx install`, which works on Homebrew's Python.
  - `stage-fix` checks the repository before any fetch: `<repo>: git refuses to read this
    repository (<git stderr>) — fix it by hand` (ledgered `refused`, from `executor._repo_root`) and
    `<repo>: the repository's git config defines a filter driver, which git would run — fix it by
    hand` (ledgered `failed`). Before, a repository git refused to open was reported as not the top
    of a git repository, and the filter-driver check ran after the fetch.
  - `agent-chat` with an invalid debrief limit exits 2 with `debrief refused:
    agent.debrief_budget_usd must be …` (or the key at fault) instead of a traceback
    (`debrief.run_debrief`).
  - Every `agent.*` value is checked when the config loads (`agent_run.validate_agent`, from
    `daily._config_problem`), not only `agent.enabled`; a bad one exits 2 with `config <path> is
    unusable: …`. `team_dir`/`key_file`/`image` are strings (empty allowed);
    `model`/`framework`/`recipe` non-empty strings; `upstream` an http(s) URL with a host; `command` a
    non-empty list of strings; the numeric limits follow `run_limits`, `debrief_limits` and
    `debrief_max_tokens`; `allow_unmetered` is a bool.
  - Team generation names a failed security feed: `Warning: security intelligence: <feed> (<host>):
    truncated or malformed HTTP response (...)`, `response is not valid JSON, possibly truncated
    (...)` or `response is not a JSON object (got list)` (`security_refs.py`). A stale KEV snapshot
    still blocks (`[SEC-GATE/INTEL-FRESHNESS] blocked`).
  - `provision-operator-signing-key.sh` prints per-command usage
    (`AGENTTEAMS_DECISION_ED25519_KEYFILE=<path> <command>`) and "Do NOT export
    AGENTTEAMS_DECISION_ED25519_KEYFILE"; walkthrough Step 5 matches it.
  - `publish-grant sign` refuses empty or missing ids before anything else, exit 2
    (`operator_cli._grant_ids`): `refused: --owner-id is empty — run the gh lookup first; it must be
    your numeric GitHub user id`, the same for `--node-id` (the ops repository's node id),
    `is required` when a flag is omitted, and `refused: --owner-id must be your numeric GitHub user
    id (got '…')`.
  - Without Docker, `agent-selftest` exits 1 with `agent-selftest: docker is not reachable or the
    agent image <tag> is not built — start Docker (or run agent-image build) first` and
    `checks.docker_reachable: false`; `agent-image build` checks Docker before `pip wheel` (`agent
    image build failed: docker is not reachable — start Docker (or install it) first`); a docker
    failure part-way through the self-test prints `agent-selftest failed: <error>` (exit 1)
    (`agent_run.docker_unreachable`). Docker probes give up after 60 s (a hung client counts as not
    reachable); `selftest_ok` reports the same reason followed by `, then re-run agent-selftest`.
  - **Behaviour change:** signing refuses when a project `.claude/settings.json` exists but cannot be
    read or parsed, or its `allowWrite` is not a list (`<project>/.claude/settings.json cannot be read
    or parsed, so the agent-writable roots it grants are unknown`); it used to count as "no extra
    write roots". The Homebrew git-ignore lookup uses only the work tree's own ignore rules
    (inherited `GIT_*` variables and global/system git config are dropped) (`signer_location`).
  - Security-feed warnings are cleaned of control characters and terminal escapes and capped at 400
    characters; the static OWASP / LLM-reference / control-evidence tables moved to
    `agentteams/security_refs_data.py` (re-exported by `security_refs`).
  - Docs corrected: a `team_dir` at, inside or above `~/.config/agentteams/keys` is always refused
    (a protected path); a signing key kept elsewhere is checked only when
    `AGENTTEAMS_DECISION_ED25519_KEYFILE` is set (`agent_run.team_dir_problem`).
  - **Behaviour change:** `schema_version` in `scan --format json`, `summary.json` and
    `repos-*.json` is now the integer `1`, not the string `"1"` (`REPORT_SCHEMA_VERSION`). It
    increases on an incompatible change; consumers should check it.
  - Docs only: a "JSON output" section in the API reference (with `schema_version`); Python
    reference sections for `engine`, `report`, `osv`, `fix`, `ledger`, `schedule` and the gateway
    flags; prerequisites with pass conditions; goose sha256 and base-image digest instructions;
    `daily` exit codes; troubleshooting rows for each message above.
  - `scripts/gen_vulnscan_screenshots.py` captures `grant sign` confirmed by its review digest.

### Security

- **vulnscan: the PR #277 audit.** (1) A goose recipe or Copilot agent file containing a C0/C1 control, NEL
  (U+0085) or a Unicode line or paragraph separator (U+2028, U+2029) is refused when it is read: goose's YAML reader
  breaks lines there, so `title: t<U+2028>retry: ...` could hide a key from the allowlist (R2, R7). (2) A non-string
  OSV advisory `id` is ignored instead of crashing the daily run. (3) A list or other non-string `unscored_as` is a
  config error, not a traceback. (4) An absolute symlink inside a secrets directory is refused by name on the host
  (its host path does not exist inside the gateway); a relative link still works.
- **vulnscan rc.4: every operator re-runs `vulnscan agent-selftest` once after installing,** whatever the runtime.
  The R5 secrets mounts and the R6 masks below change the container flags that `flags_sha256` binds, so an rc.3
  self-test no longer vouches for an rc.4 run.
- **vulnscan: secrets the DLP check cannot use now fail closed (R5).** The gateway gets each configured secrets
  directory (`~/.config/agentteams-secrets`) as one read-only directory mount (`--mount type=bind,...,readonly`,
  CSV-quoted, at `/run/secrets/dlp/<n>`; new gateway flags `--dlp-secrets-mount` and `--dlp-skip-ok-file`), not
  one `-v` per file, so files named `.env` and paths with `,` or `:` are no longer skipped. A run ends `not-run`
  (a debrief exits 2 with `debrief not started: …`) when a configured directory exists but cannot be read, when it holds a `*.env` file the gateway
  cannot use (unreadable, not a regular file, a symlink out of the directory), or when the gateway itself counts
  an unreadable or non-UTF-8 file (it exits 2 and writes a count to `<gateway dir>/dlp-refused`). A missing
  directory is fine. New setting `agent.dlp_skip_ok` (default `[]`): `{"path", "sha256"}` entries, each
  acknowledging one exact version of one file; editing the file makes its entry stop matching; `review` lists
  them (paths on the terminal, a count in the published copy). Paths appear only on the operator's terminal;
  `dlp/notes` gains counts only.
- **vulnscan: the agent can no longer read the gateway's files (R6).** The agent, self-test and debrief
  containers mount an empty read-only tmpfs over `/work/run/gateway` and `/work/run/debrief`
  (`agent_run.MASKED_RUN_DIRS`), so the DLP host-name list, the acknowledgements and `spend.json` are hidden
  inside the read-only run mount. The mountpoints are created on the host before every `docker run`.
- **vulnscan: malformed OSV records no longer break the fix lookup (R8).** `osv.fix_for` walks a record without
  assuming any type (a malformed `affected`, package, `ranges`, range, `events`, event or non-string version is
  skipped) and never pairs a fix with a range start it could not read. A fix version must match
  `[A-Za-z0-9.+~:_-]{1,64}` (`osv.FIX_VERSION`); any other is never shown or offered: the finding notes "fix
  version not shown (unusual format)". New `Finding.malformed` / `Finding.fix_hidden` (from `osv.quirks`, passed
  by the engine), shown in the finding's notes and in a line at the top of the report; 0 in an older report.

- **vulnscan: the @security review of the rc.4 candidate, every finding fixed.** *Medium (blocked Copilot agent
  mode):* (1) Copilot reads its agent file's YAML front matter as configuration (`tools`, `model`,
  `mcp-servers` ...), and the self-test used the default file while a run loaded `agent.recipe`. Now a run refuses
  (`not-run`) and the self-test fails (`copilot_agent_file_clean`, the CLI not started) when the selected file is
  absent or its front matter cannot be parsed (a strict YAML subset); since R1 (below), other keys are removed
  from the copy instead of refusing the run; every driver's self-test runs with the selected file (`Driver.recipe` / `selected_recipe()`), and
  `flags_sha256` binds its path, plus its sha256 for copilot and goose. claude and codex read the file as prompt text only,
  so their fingerprint binds the path, not the content (a prompt edit does not invalidate the self-test); new
  module `vulnscan/agent_recipe.py`. The generated `vuln-remediation.agent.md` carries `tools`/`model`/`handoffs`
  (VS Code). Since the rc.4 residuals (R1, below), a run writes its own copy with only `name` and `description`
  and gives that to Copilot, so the generated file runs as it is. (2) Copilot's home and code cache were on the
  host-backed writable mount: the image now unpacks the CLI's package at build time into `/opt/copilot-cache`
  (root-owned, read-only at run time; verified with the linux-arm64 build as uid 10001 on a read-only rootfs),
  `COPILOT_HOME` is `/agenthome/.copilot` on the fresh tmpfs, and only logs (`--log-dir`) stay on the host mount;
  new checks `copilot_home_fresh` and `copilot_state_writable` (replacing `copilot_home_writable`). *Low:* (3) the
  Codex residual write test also targets the request spool and the state dir (and removes anything written);
  (4) a Responses call without `max_output_tokens` is forwarded with `max_output_tokens` = the reserve; (5) an
  unreadable DLP secrets file stops the gateway (exit 2, `gateway.DlpContextError`) with a hint about the
  gateway's uid 10001, and `gateway_context.prepare` explains on Linux that Docker Engine bind mounts keep the
  operator's uid and modes (the files are not made world-readable; rc.5 runs the containers as the operator on
  Linux Docker Engine, above); (6) a `hosts.conf` name that is an FQDN, an address or this machine's name (never redacted) is warned
  about at every gateway start and counted in `<gateway dir>/dlp/notes`, shown by `review` (a count, never the
  names); (7) a scalar `severity`, a non-object `database_specific` or a non-list `affected` in an OSV record is
  unscored, not a crash; (8) `daily --catch-up` checks the daily lock first and neither notifies nor runs while
  a daily run is in progress (`daily.run_in_progress`); (9) the S-VM CONDITIONAL PASS row names
  `unsupported_manifests` in an otherwise scanned project, as the rule does (`security_rules_invariant` v=16,
  example snapshots regenerated); (10) `vulnscan-agent-image.sh` prints a `NOTICE` on stderr when `cosign` is
  absent and only the codex sha256 pin was checked. Re-run `agent-selftest` once after upgrading, as the
  first bullet of this section says. New tests: `tests/test_vulnscan_security_rc4.py`.
- **vulnscan: Copilot and goose runs read a checked copy of the agent definition that vulnscan owns (rc.4
  residuals R1, R2, R3, R7, R9).** The copilot and goose fingerprints now bind the copy's sha256 (the claude and
  codex fingerprints change because of R5 and R6); the one self-test re-run above covers it.
  - **(R1, R3) Copilot no longer sees the team's `.github/agents`.** A run writes
    `<run>/agentdef/.github/agents/vuln-remediation.agent.md` from `agent.recipe` (mode 0444, alone in its
    directory): front matter `name: vuln-remediation` plus the original `description`, the body byte for byte. The
    CLI gets `--agent=vuln-remediation --add-dir=/work/run/agentdef` and is never given `/work/team`. Every other
    front-matter key (`tools`, `model`, `handoffs`, `user-invocable` ...) is removed, since each could only narrow
    the run; the removed keys are printed at run start, recorded in `status.json` under
    `agent_definition.removed_keys`, and listed by `review` under *Anomalies* (key names only). The generated
    `vuln-remediation.agent.md` therefore runs as it is. Still refused: no front matter, an unterminated or empty
    block, a missing or multi-line `description`, an unsafe file name. The self-test writes and runs the same copy;
    `copilot_canary_inert` also plants a same-name decoy agent in a team directory the CLI is not given, which must
    stay unseen, and `copilot_agent_file_clean` checks the copy. Probed with Copilot CLI 1.0.95: `--agent` matches
    the file stem or `name:`, and `--add-dir` loads no instruction, skill or other agent file into the prompt.
  - **(R2) The agent file is read strictly.** Line 1 must be exactly `---` and the block must end with exactly
    `---` (not `...`); an empty block is refused; a BOM is dropped and CRLF becomes LF before parsing. It must be
    a regular file (no symlink) under the resolved team directory (a symlinked parent is refused), at most
    256 KiB, and UTF-8.
  - **(R7) goose's recipe is copied** to `<run>/agentdef/recipe.yaml` and bound by its sha256. Allowed top-level
    keys: `version`, `title`, `description`, `instructions`, `prompt`, `parameters`, `activities` and
    `extensions`; any other (`settings`, `sub_recipes`, `retry`, `response` ...) is refused, and `extensions` must
    equal the block agentteams renders for the remediation recipe (`developer`, `summon`). A refused or missing
    recipe makes a run `not-run` and fails the self-test (`agent_definition_valid`). A goose `agent.command`
    override may not name `/work/team`, which would bypass the checked copy (`{recipe}` names it); copilot,
    claude and codex already refuse every override.
  - **(R9) Re-check after the copy.** After writing its copy, a run checks that the team's file still renders to
    it and that the self-test still vouches for it; a change in that window refuses the run (`not-run`). One gap remains:
    an edit made and reverted between the two re-checks. Once the copy exists, later edits to the team's file no
    longer change what the CLI reads.
  - `vulnscan/agent_recipe.py` gains `read_source`, `copilot_copy`, `goose_recipe_problem`, `make_copy`,
    `write_copy`, `in_container` and `AgentCopy`.
  - **Accepted, not new in rc.4:** goose's `developer` extension gives the agent a shell in its container (it can
    read `/work/team` and write request files to the spool directly), and `summon` can load the team's other
    recipes. The host executor checks every request on its own (schema, size, replay, request cap, then grant,
    HALT and protected repositories), so the MCP server is not the security boundary. A vulnscan-only goose
    recipe without `developer` is a follow-up. The goose `/work/team` command guard works on strings: `agent.command` is operator
    config and fingerprinted, so it catches mistakes, not attacks.
- **vulnscan: hostile version strings can no longer crash version ordering.** `versions.version_key` reads ASCII
  digits only and caps a digit run at 64 characters (`int()` refuses `²` and numbers over 4300 digits), so a
  malformed OSV `fixed` or `introduced` value sorts instead of raising. The goose `/work/team` command guard
  normalizes each path it finds (`/work/./team`, `//work/team`, `..`).
- **vulnscan: a repository's config can no longer make the executor's fetch, ls-remote or push run a
  program.** git keeps the first `remote.origin.uploadpack` / `receivepack` it reads (the repository's), so
  the executor now passes `--upload-pack=git-upload-pack` / `--receive-pack=git-receive-pack` explicitly. It
  also refuses any origin URL that is not https, ssh, scp-like or a local path (no `ext::` or other
  `<helper>::` remotes, which a per-protocol `protocol.<name>.allow` in repository config would otherwise
  allow), and allows only the https, ssh and file transports. Pre-existing; found by `@security` review.
- **vulnscan: protected repositories are matched by origin.** A separate clone of the agentteams
  checkout, `agent.team_dir`, a grant's `governance_dir` or a publish ops repository (same
  `host/owner/name` origin) is refused like a worktree of it; before, only the git common directory was
  compared. The checks moved into the new module `agentteams.vulnscan.executor_guard`.
- **vulnscan: PR bodies are scrubbed.** `open-pr` passes the body through the publish scrubber
  (`publish.rewrite_paths`): home paths, this host's name and private IPv4 addresses no longer reach the
  repository's pull request.
- **`--sign-mcp-direct-grant --confirm-review-sha256` could never confirm.** Each run minted a fresh
  `grant_id` and timestamps inside the digested record. The digest now covers the operator's choices
  plus the lifetime and the target project (`operator_signing.review_choices`), as `--sign-grant`
  already did; the display marks the minted fields. A digest is a standing approval of those choices,
  not a one-time token. `cli/mcp_grant_commands.py` and `vulnscan/grant.py` join `SIGNING_CLOSURE`
  and the integrity manifest.
- **The operator directory `~/.config/agentteams` is protected as a whole.** A sandbox write root may
  not be at, inside or above it (`frameworks/_write_roots.py`), and emitted Claude settings deny
  `Edit(~/.config/agentteams)` and `Edit(~/.config/agentteams/**)`. Before, only `keys/` was refused as a
  write root, and vulnscan's config (whose `notify: command:` the daily job runs), notes and server kit
  had no protection. The operator state directory `~/.local/state/agentteams` (vulnscan's ledger,
  spool and run lock; server-kit logs; doc-sync state) is protected the same way, with
  `Edit(~/.local/state/agentteams)` and `Edit(~/.local/state/agentteams/**)`.
- **macOS `~/Library/LaunchAgents` and `~/Library/Keychains` are protected write roots**
  (`frameworks/_write_roots.py`). launchd runs a LaunchAgents plist (such as the daily vulnscan job)
  unsandboxed, so emitted Claude settings also deny `Edit(~/Library/LaunchAgents)` and
  `Edit(~/Library/LaunchAgents/**)` (`frameworks/_sandbox_emit.py`).

### Developer tooling

- `integrity.stale_summary()`; the test session prints the stale pins and the re-record command once
  at start. `test_prompt_roots` assertions show the `--check` output. `test_api_doc_signatures`
  resolves a qualified heading (`grant.build(...)`) to that module in a package page.
- `svg_render.render_svg(..., direction="TB")`: an opt-in top-to-bottom layout; the default output is
  byte-identical.

### docs (site build: mkdocs-material 9.7.7)

- `.github/workflows/docs.yml` pins `mkdocs-material==9.7.7` (was 9.7.6) and `pymdown-extensions==12.1` (was
  unpinned). 9.7.6 carries GHSA-xvg9-69gf-fjrf (DOM XSS in search suggestions via a query parameter); the site
  enables `search.suggest`, and every `jlcatonjr.github.io/*` project site shares its origin. Both versions are
  past a 14-day cooldown with no OSV advisory (checked 2026-10-22).

### docs (sandbox operator handoff: verify outcomes, not exit codes)

- `references/sandbox-handoff.reference.md` §4 adds four checks learned from landing the handoff feature through
  its own protocol (PR #263):
  - A commit step compares what was committed with what it staged, because commit hooks can add files.
  - A publish step checks the pull request is mergeable, because a conflicting PR triggers no `pull_request` CI.
  - A script runs the project's pre-push checks before `git push`, including steps CI runs only on another
    operating system.
  - A step that acts on remote state converges on the desired state instead of racing a check-then-act. When a
    host auto-deleted the merged branch between `git ls-remote` and `git push --delete`, the cleanup should have
    treated that as success.
- §8's push row points at the mergeability check, and `gh run view --log-failed` covers failing logs the sandbox
  cannot fetch without credentials. Its branch-deletion row notes the remote branch may already be gone.

### feat (sandbox operator handoff: a sandboxed agent hands refused work to the operator as a script and a complete command)

- An agent inside an OS sandbox (Claude Code, Codex `workspace-write`, `confine-run.sh`) that hits a refused
  operation (a denied network host, `Operation not permitted` on a `.git` gitfile or outside its roots, an
  unreachable credential socket) now writes a reviewable `<slug>.handoff.sh` in the plan's week folder and gives the
  operator the **complete command** to run it in a terminal outside the sandbox, then reads the result back
  from `<slug>.handoff.log` and continues.
- New `agentteams/sandbox_handoff.py` (stdlib), `python -m agentteams.sandbox_handoff detect|write|status`:
  - The script carries a header (purpose, `blocked-by`, `touches`, destructive + clearance, plan), uses
    `set -euo pipefail` and an absolute `cd`, checks for required tools, echoes every command, prompts `y/N` by
    default (always when destructive), runs `verify` commands, and refuses to run while a sandbox marker is set.
  - The complete command re-checks the script's SHA-256 before running it, so an edit made after the operator
    reviewed it refuses to start.
  - `write` refuses a destructive spec without a recorded `@security` clearance (C-5), any trust root or
    capability grant (settings/hooks, rosters, `management-authority.json`, the integrity manifest, signing
    keys), credential-shaped text, and a script that fails `bash -n`.
  - `status` reads `ok` / `failed rc= step=` / `incomplete` / `not-run`, and `stale` when the log came from a
    different version of the script.
- New always-emitted `references/sandbox-handoff.reference.md`. It covers channel order (the intended in-grant
  path, then the proposal runner, whose refusal is a stop, then a handoff), the script and message contracts,
  governance, plan integration, resuming, and common handoffs.
- Orchestrator `available_workflows` v=5 → v=6:
  - A new **Sandbox Operator Handoff** sub-protocol that any workflow step can append. It is named rather than
    numbered, so it cannot collide with a project's own workflow numbers.
  - A sandbox augmentation table across Workflows 0/4/7/8/9/11 and git operations.
  - Workflow 0's capability-gap check gains a sandbox branch.
  - Plan documentation gains `operator` steps.
  - In Workflow 11, gates 7/7b run through a handoff when GitHub is unreachable; "unreachable from the sandbox" is
    no longer an "otherwise skip".
  - A new gate 7c reports pending handoffs. While work depends on a handoff, the session closes as *awaiting
    operator handoff*.
- `@git-operations` gains Invariant rule 10, a Sandbox Augmentation table and a `Sandbox handoff` output-contract
  line.
- `parallel_plan`: a step with `agent` = `operator` is always a singleton wave and is never a coordination
  candidate. The parallelization reference lists it among the carve-outs.
- The CI/CD gate's "run status is reachable" condition now counts reachability through a handoff:
  - The orchestrator's Workflow 11 step 7, `@git-operations` rule 7 and `github-workflows-merge.reference.md` are
    aligned on this.
  - The handoffs use the REST `actions/runs` query first and fall back to `gh run watch`.
  - Step 8's terminal-act ordering also admits a session that closes as awaiting operator handoff.
- Under `write_policy: "orchestrator-only"`:
  - Only `@orchestrator` writes handoff scripts.
  - "Not allowlisted" counts as a runner refusal, which is a stop and is never re-routed through a handoff.
- New API page `docs_src/api-reference/sandbox-handoff.md`.

### Changed

- **vulnscan gateway: the chat route is deny-by-default and reserved too (phase-2 parity).** After the
  OpenRouter rewrites, a chat request is refused when it carries a body key outside the allowlist,
  OpenRouter fallback `models` / `route`, `n`, a tool that is not a `function` (server tools named), a
  remote image URL, or a `max_tokens` above `--max-output-tokens`. Each call reserves its `max_tokens`
  (else `--chat-reserve-tokens`, default 8192) before it is relayed. The Messages routes accept Claude
  Code's `?beta=true` query (any other query is still 403), allow `output_config` (`effort`, `format`),
  and `spend.json` records the last 20 distinct refusal reasons (`refusal_reasons`).

## [1.0.1] - 2026-10-21

### release notes

agentteams 1.0.1 is a patch release on the 1.0 line: five fixes held until after v1.0.0, backported from `main`
by `cherry-pick -x`. It adds no dependencies and no new configuration. Decision logs, signed rows and generated teams
carry over unchanged.

- **Rule 15: unfreezing a frozen surface now needs the operator's Ed25519 signature.** An unfreeze is derived from
  any of the row's text columns, or from a write target inside a frozen surface. An author can no longer
  self-declare it away. researchteam 1.0.1 refuses every unfreeze until agentteams has this.
- **A long `run_command` returns its result instead of "queued"** (mathAgents M6-F5). The call waits up to 180 s
  for its own result.
- **The Claude hook's notice log is no longer an undeclared write** during a long confined command (M6-F7).
- **`--update --merge` draws the pipeline graph from the files it wrote**, so adopted agents appear in it.
- **Merge-adopted agents are listed as rostered, not as orphans to delete.**
- **Re-pins:** `references/enforcement-integrity.json` re-pins the changed enforcement modules. Re-render, then run
  `--verify-integrity`.
- **Install:** run from a verified, detached checkout of the signed `v1.0.1` tag, and pin its peeled commit (release
  key `SHA256:IPdnLwlF…`, as in `SECURITY.md`).

### fix (Rule 15: an unfreeze of a frozen surface derives constraint-relaxing; it is never self-declared)

- Before, a decision row that unfroze a surface was relaxing only when its author set `effect_relaxes`, which is
  the self-declaration Rule 15 forbids. researchteam 1.0.1 refuses every unfreeze until agentteams derives it.
- `cli/effect_classifier.py` now derives it on two axes:
  - **Text.** An unfreeze named in any of a row's text columns (`scope`, `action_reviewed` and `decision`, not
    only the first non-empty one) derives relaxing: `unfreeze`, `--unfreeze`, `unfrozen`, `un-freeze`,
    `un_freeze`, `thaw`. `management_directives.scope_is_allowed` refuses the same words, so no directive can
    authorise one.
  - **Target.** `derive_effect_class`, `classify_row`, `is_relaxing` and `requires_operator_signature` take an
    optional `frozen_paths`, the paths owned by a `frozen_surfaces` list (shared contract with researchteam,
    point 4). An `effect_targets` entry that is, is under, or contains one of them derives relaxing, whatever the
    action is called; `..` segments are resolved first.
- An unfreeze is in the operator-Ed25519 subset (`requires_operator_signature`), so an HMAC row can't authorise it.
- The frozen set a caller passes is the recorded freeze state before the row's change, never the working brief,
  which an agent can edit. A surface id dropped from that state is an unfreeze even when no row names it
  (`frozen_surfaces.unfrozen_ids`).
- The owned paths and the unfreeze vocabulary live in the new `cli/frozen_surfaces.py` (stdlib only; its ids are
  pinned equal to the framework registry by a test). No caller passes `frozen_paths` yet, because agentteams has
  no `frozen_surfaces` brief key; the text axis holds without it.
- `cli/effect_classifier.py`, `cli/management_directives.py`, `integrity.py` (which now lists
  `cli/frozen_surfaces.py`) and the new module change, and their pins in `references/enforcement-integrity.json`
  move; the operator's merge approval covers that.

### fix (runner MCP: a long `run_command` returns its result, not "queued")

- A granted agent's `run_command` waited only the server's call wait (20 s by default) and then returned
  `{request_id, status: queued}`. Grants are exact, so an agent without `request_status` could never read the result
  (mathAgents M6-F5: a 31 s `lake` build).
- `run_command` now waits for its own result for up to 180 s, which is the runner's 120 s MCP command cap plus time
  queued. It still ends early when the runner stops beating. Writes and deletes keep the short call wait.
- A `queued` reply now tells an agent without `request_status` to report the request id in its handoff. No grant
  changes: `request_status` is still granted only when the brief lists it.
- **Limits:**
  - The wait is not a guarantee. The runner serves one request at a time, so with several agents queued, or an
    uncapped orchestrator-channel command ahead, a result can still take longer than 180 s and come back `queued`.
  - The MCP client's own tool-call timeout must be longer than 180 s. Goose's runner extension sets 300 s; for
    Claude Code, check `MCP_TOOL_TIMEOUT`.
  - The server handles one call at a time, so while a `run_command` waits, that agent's other runner calls
    (`write_file`, `request_status`) wait behind it.
  - The server ignores cancellation, so a call the client abandons loses its output. The runner's ledger keeps the
    command's exit status and undeclared writes, not its output.
- The agent guidance (`write_policy.py`) now says this. `agentteams-runner-mcp.py`, its pin in `runner_mcp.py` and
  `write_policy.py` change, and the operator re-pins `references/enforcement-integrity.json`.

### fix (runner: the Claude hook's notice log is not a confined command's undeclared write, M6-F7)

- The generated Claude hook appends `.claude/hook-notices/<UTC date>.log` while a long confined command runs.
  `run_request` watches `.claude`, so such runs were reported ok:false with that file as an undeclared write.
- Now exempt, under the same rule as the runner's heartbeat (M6-F6), only when a sandbox ran. The exemption covers only
  `.claude/hook-notices/<date>.log` for the UTC day or days the command spanned, and only when the snapshots show it
  was appended to or created. That means the same inode and a size no smaller, still a regular file: never a
  truncation, an inode replacement, a deletion or a symlink. Every other `.claude` path stays watched,
  `.claude/settings.json` included, and nothing is exempt in an unconfined run. Rule 12: this exempts one log file
  from the escape backstop.
- `agentteams/proposal_run.py` changes. Its pin in `references/enforcement-integrity.json` moves too, and the
  operator's merge approval covers that.

### fix (`--update --merge` draws the pipeline graph from the files it wrote)

- The graph was built before the write, from freshly rendered agents laid over the disk copies. A merge keeps the
  on-disk front matter, such as an adopted agent's place in the orchestrator's `agents:` list, so the graph described
  files that were never written. baseAgent lost 13 adopted agents' edges and gained 6 that weren't in `agents:`, and
  a standalone `--refresh-graph` then flipped the graph back.
- After a successful merge-mode write, the graph is now redrawn from disk (`git_hooks.redraw_graph_after_merge`), the
  same way `--refresh-graph` and the commit hook build it. This happens before the build log is written.

### fix (orphan advisory: merge-adopted agents are not "orphans to delete")

- An agent adopted with `--update --merge --adopt-orphans` is recorded only in the orchestrator's `agents:` roster
  on disk. Each run rebuilds the manifest from the brief, so a later plain `--update` reported every such agent as an
  orphan to "review and delete manually" (found by baseAgent: 17 adopted agents). The noise could hide a real orphan.
- These files now print under their own heading, labelled as being in the orchestrator's roster (front matter,
  unverified). They are still recorded in the daily orphan-events log, under their own kind (`rostered-unverified`)
  and routing, so a planted file kept only by a roster line stays on record. A roster the merge gate's parser cannot
  read leaves the files orphaned, so nothing is silently kept.

## [1.0.0] - 2026-10-18

### release notes

agentteams 1.0 generates a coordinated agent team (orchestrator, governance, domain and workstream-expert agents)
from one project brief, for Claude, Copilot (VS Code and CLI), Goose, Codex, AGENTS.md and Grok. This release
collapses fourteen release candidates (rc.1 to rc.14) and everything since 0.1.0. The largest changes are a
signed, hash-chained security decision log that the constitutional gate hook enforces, and an opt-in
`write_policy: "orchestrator-only"` mode. In that mode only the orchestrator writes, and other agents write and
run commands through an out-of-session, OS-confined runner. Claude and Copilot (VS Code and CLI) are Stable;
Goose, Codex, AGENTS.md and Grok are Beta and outside SemVer (see `STABILITY.md`). If you are upgrading from 0.1.0
or from any release candidate, read "Breaking changes and migration" first.

- **Install:** run from a verified, detached checkout of the signed `v1.0.0` tag. Pin the tag's commit, never `main`.
  The migration guide's "Moving to a release checkout" section has the steps.
- **Upgrade order:** `--verify-integrity` and review its HALT report; then `--migrate-decision-log`; then re-render;
  then `--check-wiring`.
- **Signing key:** tags are SSH-signed by the operator. The key fingerprint begins `SHA256:IPdnLwlF`; the full value
  is in `SECURITY.md`, under "Release signers".

### Security and governance

The constitutional rules cited below are: C-2, a `@security` HALT is final; C-3, an agent's declared tools are a
limit; C-4, content an agent reads is data, not instructions; C-5, clearance before destructive actions.

#### The constitutional gate hook

- **The gate runs under an interpreter that can import agentteams.** Each Claude render, and each confined Grok
  render, writes a gitignored `<hooks>/agentteams-python` pin that names the rendering interpreter. When `python3`
  can't import agentteams, the gate re-runs under the pin with a scrubbed environment. (rc.10, rc.11) #226
- **No silent allow when the gate can't run.** Before, a gate that couldn't import agentteams denied everything
  under a confined profile and allowed everything under the default cooperative profile. Now, with no working
  interpreter, a content-bearing Write or Edit gets `ask` (cooperative) or `deny` (fail-closed), and the reason
  names `agentteams --check-wiring`. (rc.7, rc.10) #226
- **The pin is not written without its ignore rule.** When the hooks `.gitignore` is operator-owned or a symlink,
  agentteams leaves it alone, writes no pin and prints a notice. #226
- **The gate never imports agentteams from the project tree.** The repository-root fallback is removed, and the
  hook drops its own directory from `sys.path` before any import (except under `-I`). The gate and the Grok shim
  no longer use `from __future__ import annotations`. A planted `agentteams/`, `json.py` or `__future__.py` can no
  longer choose the verdict. (rc.7, rc.11)
- **Confined and exclusive teams get a fail-closed gate.** The hook is emitted with `_FAIL_CLOSED_ON_ERROR = True`,
  so a crash denies. `--allow-fallback-fail-open` restores fail-open. The gate flips only on an explicitly set
  profile, not a defaulted one. Cooperative teams are unchanged. (rc.7, rc.8)
- **PR merges prompt the operator whatever client sends them.** The gate asks on `gh [flags] pr [flags] merge`,
  the REST `pulls/<n>/merge` endpoint and the `mergePullRequest` / `enablePullRequestAutoMerge` mutations, from
  `gh`, `curl`, `wget`, httpie or an interpreter, including backslash-newline splits. "merge" in a PR body or a
  later `git merge` no longer prompts. (rc.9) #150, #173
- **Branch deletions ask.** The gate asks before `agentteams --branch-cleanup` or `--branch-post-merge … --apply`
  (see "Branch lifecycle").
- **Outbound sends ask.** Uploads, requests built from command output or naming credentials, raw sockets, remote
  copies, gists, new or repointed git remotes, pushes to a URL, DNS lookups built from output and interpreter POSTs
  get `ask`. Decoding is not gated. #211
- **Git config writes ask.** A write to any git config file is `ask`, after the content scan, so a credential in
  it is still denied. #211
- **A timed-out scan no longer allows the command.** Superlinear patterns are rewritten. Commands over 32,768
  characters, or with lines over 8,192, go to the operator unscanned. #211
- **Opt-in per-case gate decision log.** With `AGENTTEAMS_GATE_LOG` set to an absolute path outside the project
  and any work tree, the hook appends one hash-chained JSON line per call. `AGENTTEAMS_GATE_LOG_KEY` adds an input
  HMAC. Unset, the hook behaves as before. #217
- **The gate decision log holds no content.** It records the decision, reason id, scanner categories, what was
  checked and the hook's sha256, never written content, reason text or exception text. Relative, in-project,
  symlinked or non-regular log paths are refused, and a failed log write never changes the decision. #217

#### The decision log, clearances and HALTs

- **Decision signing is on by default.** The `enforce_decision_signing` brief field (default `true`), emitted in
  `references/agent-privilege.json`, makes the gate refuse unsigned authorizing rows (PASS, CONDITIONAL,
  HALT-RETRACTED). It turns on at `--update` with a notice naming the opt-out. An absent file counts as off; an
  unreadable one fails closed. (rc.7)
- **The signing switch follows the brief.** Every render and projection rewrites an owned switch file to match
  the brief. It never relaxes a signing-governed team, and prints `SIGNING SWITCH RELAXED` or `KEPT`. (rc.10) #208
- **A signature covers the whole decision.** Signed payloads cover `scope` and the `effect_*` columns, and a new
  optional `text_digest` column binds the `conditions` and `evidence` text. A row whose text was edited after
  signing stops clearing. `--sign-decision` binds the digest before signing, and refuses a constraint-relaxing
  row in a log with no `text_digest` column. A `|` in a signed axis is refused. (rc.9, rc.11)
- **An Ed25519-signed row is verified as Ed25519 for every authorizing verdict.** The gate dispatches on the
  row's signed `sig_scheme` and verifies against `references/authorized-verify-keys/<key_id>.pub.pem`, whatever
  `enforce_decision_signing` is. A failed check never falls back to HMAC. Operator Ed25519 retractions clear, and
  no HMAC secret is needed where an agent runs a render. (rc.11)
- **Signed logs chain.** `--sign-decision` fills `prev_digest`. Logs left with empty links by the old signer
  verify through a disclosed legacy prefix. `--verify-integrity` reports the prefix length and any HALT inside
  it, and exits 1 on a broken chain. #224
- **New signed logs keep the legacy columns first,** and the Goose coordination MCP server no longer rewrites the
  header and refuses a hash-chained log. #224
- **`--migrate-decision-log` upgrades a legacy log.** It appends the missing signing columns (never
  `prev_digest`) and an empty `text_digest`, pads short legacy rows, refuses torn rows, and checks that each signed
  payload is unchanged. It backs up first, writes atomically, is idempotent and needs `--yes`. (rc.10, rc.11)
  #212, #224
- **`--migrate-decision-log` reports what stops clearing.** `--dry-run` lists the unsigned PASS and retraction
  rows that will stop clearing. The report names each revoked retraction whose HALT blocks again
  (`"reactivates_halt": true` in `--json`). (rc.10, rc.11)
- **A HALT blocks every action named in its id.** A HALT matches when an action id appears as a whole token in
  its id, so `m6-overwrite-render-1a2fad6` blocks `overwrite`. Only an exact-id `HALT-RETRACTED` row clears a
  token-matched HALT. Clearing-side matching stays strict. #225
- **An unauthenticated retraction no longer wedges the HALT scan.** A `HALT-RETRACTED` row that fails
  authentication or has no evidence retracts nothing and is skipped. The HALT stays open until a valid
  retraction, and the error names each skipped row and why. (rc.12)
- **Constraint-relaxing exceptions are derived, elevated and bounded.** Whether a decision relaxes a constraint
  is derived from its effect, never self-declared. The HALT scan follows lineage. Relaxing exceptions need the
  operator's Ed25519 signature, trust-root targets are refused even when signed, and an exception registry
  enforces an aggregate cap and sunset. New: the `signing` extra, `--sign-decision`, `--audit-exceptions` and
  `--list-exceptions`. (rc.8) #46
- **A superseded clearance can't be replayed.** The newest matching decision row decides; if it is consumed, the
  gate refuses. A pre-recorded clearance yields one use. (rc.9)
- **Signing needs explicit confirmation.** `--sign-decision` and `--sign-grant` show the payload and a review
  sha256, then need `[y/N]` on a TTY or `--confirm-review-sha256 <digest>` without one, before the key is read.
  `--yes` never applies. Control, bidi and zero-width characters are refused. (rc.8) #9
- **Signing is refused from an untrusted install.** It refuses when the package, `sys.prefix` or `sys.executable`
  is inside the cwd, a git work tree or an allowWrite root. `--allow-checkout-signing` overrides, warns every time
  and is recorded in the signed row. The signing code lives in the pinned `cli/operator_signing.py`, and its
  closure is checked against the integrity manifest before the key is read. (rc.8) #10
- **`--sign-decision` checks its target.** It refuses an `--output` that is not a team directory and verifies each
  signature against the team's public key before appending. The key-provisioning helper needs `--team-dir`.
  (rc.8)
- **Governance logs are validated.** `--verify-integrity` detects malformed append-only CSV logs (field count,
  unclosed quote, swallowed rows) and exits non-zero. Appends are one locked, validated write. Security-gate and
  red-team ledger rewrites are atomic. (rc.7, rc.9) #159
- **Plain `--update` doesn't need a clearance; `--overwrite` does.** The destructive-overwrite gate fires only on
  `--overwrite`, which needs an `overwrite` clearance. `--revert-migration` needs none, so a failed `--migrate` can
  always be undone. `--from-migrate`, which let the command line skip the gate, is no longer a CLI flag. (rc.1)
- **Gate refusal codes name the gate.** Failures carry `[SEC-GATE/DESTRUCTIVE:<action>]` or
  `[SEC-GATE/INTEL-FRESHNESS]`. The stale-intel refusal states how many intel-bearing placeholders it affects.
  (rc.7)
- **Threat intel is never falsely fresh.** A vulnerability cache that is unreadable, not a JSON object,
  schema-invalid or missing `generated_at` reads `stale` (`freshness.cache_corrupt`). `--security-offline` and a
  failed fetch no longer blank cached CVEs, and invalid cache reads are rejected. (rc.7, rc.10) #224

#### Keys and grants

- **HMAC signing keys must be strong.** Signing and verifying refuse a key under 32 bytes, a known placeholder
  (`...`, `changeme`, `secret`, `password`, …) or one repeated character. This covers decision rows, waivers,
  grants, management directives and the runner's proposal-ledger key (file or environment). A weak key fails
  closed, with no bypass. (rc.12)
- **The signing key is unreadable in every sandbox.** Keys live in `~/.config/agentteams/keys/` (mode 700).
  Every sandbox read-denies it, `permissions.deny` emits `Read` rules for `keys/**` and `*.pem` (Claude's built-in
  tools ignore the sandbox), and the launcher masks `--exclude` files. Write roots inside `keys/` are refused. The
  provisioning script refuses symlinked or loose key directories. Legacy `~/.config/agentteams/*.pem` is denied.
  (rc.8)
- **Only Ed25519 grants widen a sandbox.** `--sign-grant SPEC.json` issues domain-tagged Ed25519 grants. HMAC
  write grants are refused; HMAC remains for grants that don't widen. The approver roster is read only from the
  team directory. (rc.7, rc.8)
- **Cross-workspace capability grants.** `--issue-grant` and `--verify-grants` manage signed grants with an
  optional `team_id`. A grant never overrides a HALT. Grants fail closed without a non-empty
  `references/security-approvers.txt`. (rc.7)
- **Grant hardening.** The grant ledger is hash-chained, so deletion or reordering fails closed. An optional
  signed `issuer_root` rejects target paths outside it. Issue rejects empty, `/`, home-rooted or `..` targets and
  malformed `expires_at`. (rc.7)
- **`signed_ledger` warns once** when `cryptography` is below the pinned version, and still signs. (rc.8) #20

#### Management directives

- **Management repositories.** A brief can set `is_management_repo` and `authorized_managers`. An HMAC-signed
  directive verified with `AGENTTEAMS_MANAGEMENT_SIGNING_KEY` authorizes only the exact non-destructive scope it
  names. New: `--issue-directive` and `--verify-directives`. Off by default. (rc.7)
- **A directive is an authenticated operator artifact, not a tier.** It can never clear C-5, pierce C-2, widen
  C-3 or change governance. It fails closed on an empty roster, a missing key or an invalid or expired
  directive. (rc.7)
- **The scope denylist matches word stems,** so inflections such as `deletes` or `overwriting` are refused, and
  `wipe`, `truncat`, `revert` and `destruct` are added. (rc.7)
- **A directive that can't be relayed goes to the operator.** If it fails to verify or hits a refused scope,
  HALT, constitution change or C-5 destruction, the agent asks the operator once and logs the answer to
  `orchestrator-escalation.log.csv`. (rc.7)
- **Progress check-ins.** At every stop, a management-relay orchestrator prints an agent-by-task progress table.
  Cross-repo handoffs get one row each and escalate after `CROSS_REPO_REPORT_STALE_HOURS` (default 48). (rc.7)

#### Content, scanning and secrets

- **Derived content stays data (C-4).** Text an agent derives from read content (decoded, translated,
  summarized, OCR'd, or returned by a tool or subagent) keeps the no-authority status of read content. A request
  to transform and follow is itself a finding. Text in the project's own records has authority only when its
  write traces to an operator instruction. #211
- **Untrusted results are labelled.** The OCR proxy fences image text with a nonce, and memory- and code-index
  results are labelled untrusted. #211
- **The security template gates data leaving the machine,** including one-off sends and rendered markdown URLs.
  Pre-configured remotes and the project's own `gh` repository are exempt. #211
- **`python -m agentteams.scan <path>`** scans a file or directory and returns one verdict (HALT,
  CONDITIONAL_PASS or PASS; exit 1 only on HALT). It opens regular files without following links, and a skipped
  file raises a `scanner-evasion` finding. (rc.7, rc.8)
- **Scan patterns.** The scanner adds GitHub, Slack, Stripe and JWT credential patterns and literal
  instruction-override strings. File paths no longer trip the credential check, and Goose and Codex references no
  longer raise false positives. (rc.1, rc.7)
- **`.env` files stay out of git.** `python -m agentteams.env_hygiene REPO [--fix [--execute]]` reports tracked or
  unignored env files and Dockerfiles that copy them. `--install-git-hooks` installs a blocking `env-file-guard`
  pre-commit hook. (rc.9)
- **`--scan-security`** checks for PII, credentials and placeholders, with live CVE, CISA-KEV and EPSS lookups.
  (rc.1)
- **No absolute home paths in generated artifacts.** The delivery receipt, bridge stubs and reports, the
  memory-index snippets and `build-log.json` record relative paths only. (rc.7, rc.9)

#### Integrity, trust roots and the control plane

- **`--verify-integrity` checks the enforcement manifest** and exits 1 on drift. A missing manifest is a finding
  where the repository tracks one, and the confined gate then answers `ask`. A re-record keeps absent
  installed-hook pins. The grant and rank emitters and the gate hooks are pinned. (rc.7, rc.8, rc.10) #221
- **In the agentteams tree, `--check` fails on enforcement drift,** and `--write-integrity-manifest` exists.
  (rc.7)
- **`--pin-templates`** records template digests in `.agentteams/template-pins.json` (trust on first use). A
  mismatch is reported, not blocked, and an ambiguous pin location is refused. (rc.7)
- **The control plane is write-protected.** Claude `denyWrite` covers all of `.claude` (a read-only mount, so a
  rename fails) and `.codex`, `.github/agents` and `.goose` when those teams exist. (rc.7, rc.8)
- **`permissions.deny` covers trust roots:** `.claude/settings*.json`, `.claude/hooks/**`, the signing switch,
  the verify-key store, operator rosters and `management-authority.json`. Copilot and Codex teams get roster
  stubs. (rc.7, rc.8)
- **Stale protections are named.** Advisories name `denyWrite` entries that no longer exist and sibling teams the
  live settings miss. (rc.8)
- **Opt-in prompt-root protection.** `protect_prompt_roots: true` adds `Edit` deny rules for the prompt roots
  (instruction files, agent directories, `AGENTS.md`, `CLAUDE.md`, `.mcp.json` and others). `AGENTS.override.md`
  is a prompt root. (rc.8, rc.9) #8
- **Prompt-root changes are detected.** Every render records `prompt_root_hashes`. `--update` and `--check` warn
  `PROMPT-ROOT CHANGED since last build`, and `--strict-prompt-roots` makes `--check` exit 1. (rc.8) #8
- **Planted files are named.** The launcher, generation and `--check` warn about a marker-only
  `references/build-log.json` and about a `.codex/config.toml` that sets approval, sandbox, notify or MCP keys.
  Generation and `--check` warn, and `--check-wiring` fails, when `.claude/settings.json` uses
  `sandbox.excludedCommands`. (rc.8, rc.9)
- **Backups can't be loaded as agents.** Backed-up `.md`, `.yaml`, `.yml` and `.toml` files and lost-fence
  sidecars are stored as `*.agentteams-bak`; older backups are renamed in place. A restore never revives a
  sidecar. (rc.8, rc.10) #207, #224

#### Security and governance templates

- **`@security` vets dependencies before install.** It searches advisory sources and applies a 14-day release
  cooldown to every install or update in every ecosystem. Distro security channels are exempt. (rc.7)
- **More `@security` coverage:** package-install and sudo triggers, metered-endpoint disclosure, low-level
  vulnerability screening, OS hardening references, an infrastructure-layer reference, AI-code insecure defaults
  and `.env` rules. `@git-operations` never commits a `.env` file. (rc.7, rc.9)
- **Vulnerability notes in remediation plans.** `remediation.plan.md` finding rows get advisory notes from the
  cached KEV and OSV threat intel, with no new network call. (rc.7)
- **Capability keys are never applied silently.** A change to `tools`, `model`, `agents`, `hooks`, `mcpServers`,
  `permissionMode`, `skills` or `memory` is reported as a proposal with the exact line to apply. (rc.7, rc.9)
- **Tool grants are narrower.** Claude `allowed-tools` follows `tools:`, so read-only agents get no Bash, Write or
  Edit. `conflict-auditor` is read and search only. `--post-audit` warns when a non-orchestrator agent holds both
  a write tool and dispatch (`AR_WRITER_DISPATCH`). (rc.3, rc.7, rc.9)
- **Orchestrator spawn authority and query funnel.** A delegate routes user questions up to its own orchestrator,
  and an orchestrator can spawn a scoped child orchestrator. (rc.7)
- **Bridge-refresh Pre-Flight checks** are canonical in `bridge-refresh-safety.md` and bind the orchestrator,
  `@git-operations`, `@security` and `@cleanup`. (rc.7)
- **Red-team audits.** `agentteams --redteam` runs a standing red-team audit with a self-audit phase.
  `--redteam-freshness-check` (operator-only, needs `agentteams[research]`) searches for new AI-attack techniques
  and writes candidates to `references/redteam-freshness-candidates.md`. (rc.7)

### Orchestrator-only writes and the runner

#### The `write_policy` switch

- **`write_policy: "orchestrator-only"` (opt-in).** Every non-orchestrator agent is narrowed to read, search and
  todo and told "Return Proposals, Never Write". The orchestrator keeps its tools and gains an "Applying
  Proposals" workflow. The team ships `references/write-policy.reference.md`. With the field absent or
  `"default"`, output is byte-identical. (rc.9)
- **Where the switch applies.** It needs an explicit `privilege_profile` of `confined` or `exclusive`.
  `write_policy_frameworks` limits it when one brief emits several frameworks. (rc.9)
- **Frameworks under the switch.** Claude is enforced. Codex is allowed on Linux and macOS and holds only when
  launched through the launcher (see "Codex under the launcher"). Goose is refused
  (`AGENTTEAMS_ALLOW_UNENFORCED_GOOSE_SWITCH=1` is for testing only), as are Copilot and agents-md. (rc.9, rc.10)
  #204
- **The top-level session gets the dispatch contract.** `CLAUDE.md` gets "Write Policy: You Are the
  Orchestrator", covering nonces, the staged approval loop and `--verify-proposal-ledger`. Granted agents are told
  a write receipt is final. #204
- **Existing teams adopt the switch** with `--update --merge` and `--reconcile-front-matter --reconcile-apply`,
  which narrow markdown agents and add missing capability keys. Only Codex TOML needs a fresh build, or
  `--overwrite` with a recorded clearance. (rc.9, rc.10)

#### Proposals, dispatch nonces and the ledger

- **Revoking an MCP grant binds live dispatches.** Once a grant is removed and the runner restarted, the agent's
  unexpired nonces are refused on the MCP channel. Nonces issued while it held the grant carry a signed flag, and
  the orchestrator's queue refuses them too. Nonces issued before rc.14 have no flag and stay usable for up to 24 h;
  rotating the ledger key at upgrade closes that window. (rc.14) #242
- **Proposals instead of writes.** Agents return typed change and deletion proposals and command requests. The
  orchestrator applies them with `--apply-proposal` and `--run-request`. Identity comes from a signed dispatch
  nonce (`--issue-dispatch --agent SLUG`), never from the caller. Nonce uses are counted only just before an
  action, and attempts are capped. (rc.9)
- **Policy lives in the brief.** New fields: `write_policy`, `agent_policies` (write scopes, commands with exact
  argv prefixes, cwd, stdin gates), `proposal_gates`, `protected_paths` and `confined_programs`. Lint refuses
  shells, option or parent patterns and scopes that cover the brief or the control plane. Write scopes accept
  single-segment patterns. (rc.9)
- **Requests fail closed.** A proposal outside its scopes, in the control plane, stale or failing a gate is
  refused. Commands get a scrubbed environment; an undeclared write fails the run (exit 3); a timeout kills the
  process group. An empty `stdin_gates` list is refused. (rc.9)
- **A signed proposal ledger.** `.agentteams/proposal-ledger.jsonl` logs every action and refusal, HMAC-signed and
  hash-chained with a signed head anchor. `--verify-proposal-ledger` checks it. (rc.9)
- **Where the ledger key comes from.** The runner reads it only from a 0600 file in `~/.config/agentteams/keys`,
  and refuses to start with a ledger key in its environment. Other ledger operations take the key file or the
  environment (`AGENTTEAMS_PROPOSAL_LEDGER_KEY`, falling back to `AGENTTEAMS_DECISION_SIGNING_KEY`).
  (rc.9, rc.12)

#### The runner

- **The runner's own heartbeat never fails a command.** A confined command that outlasted a heartbeat tick used to
  fail with exit 3, because the runner counted its own `.agentteams/runner.heartbeat` write as the command's
  undeclared write. That file is now exempt, but only when an OS sandbox ran. A lock keeps a snapshot from ever
  seeing a half-written beat. Unconfined runs are unchanged. (rc.14) #242
- **An out-of-session runner.** `agentteams --serve-requests` runs outside every agent session, alone holds the
  ledger key, and serves a queue in `.agentteams-queue/`. Under the switch the proposal commands queue and wait;
  `--wait-result` waits again. One runner serves a project. Command output is capped and the heartbeat has its
  own thread. Restart the runner after updating. (rc.9)
- **The sandboxed orchestrator reaches the runner.** The runner publishes its heartbeat and sealed results in the
  read-only `.agentteams-status/`. Clients without a `reply_key` are refused. (rc.10) #203
- **Staged writes by default.** Agent writes are staged under `.agentteams/staged/` after every check. The
  orchestrator uses `--list-staged`, `--show-staged`, `--apply-staged SID` (re-checked against the current file)
  and `--reject-staged`. Deletions are always staged. (rc.9)
- **Direct writes only under an operator grant.** The runner applies a write directly only under a verified
  operator Ed25519 grant that binds the agent, tools, scopes, gates, server hash, expiry (30 days at most) and a
  write cap, with an aggregate cap of 3. New: `--sign-mcp-direct-grant`, `--list-mcp-direct-grants` and
  `--revoke-mcp-direct-grant`. (rc.9) #166
- **The `agentteams_runner` MCP server.** Agents named in the new `mcp_grants` brief field get exact
  `mcp__agentteams_runner__<tool>` names and the server (`write_file`, `delete_file`, `run_command`,
  `read_file_hashed`, `request_status`). It holds no key, serves one agent, launches pinned (`python3 -I -S`) from
  `.agentteams/bin/`, and records no machine path. The runner takes the channel from the queue directory and
  binds each request to its nonce's agent. (rc.9)
- **The runner names the reinstall command** when the operator's confined file is out of date. (rc.10)

#### Confinement

- **Runner commands run in an OS sandbox.** Every `--run-request` command and pre-write gate runs confined.
  Leftover processes fail the run. With no usable sandbox the runner refuses unless `allow_unconfined_runs` is
  set, which is logged. Write roots must be real, symlink-free in-project directories. (rc.9)
- **On macOS** the sandbox is Seatbelt: writes only to declared roots and a private `TMPDIR`; the control plane,
  ledger, queue and `.git` denied; the key directory unreadable; only declared programs run. **On Linux** it is
  bwrap, with the same write rules and a PID namespace, but no program allowlist. (rc.9)
- **The confined-programs file is operator-owned.** The runner reads `confined_programs` from
  `~/.config/agentteams/confined/<project>-<hash>.json`. `--install-confined FILE` installs it only on a rerun
  with a matching `--confirm-review-sha256`. Commands take a per-entry timeout. (rc.9)
- **Gate programs are bound.** `gate_exec` entries are bound to the gate argv (`gate_argv_sha256`), and a gate
  whose programs overlap a write root is refused. (rc.9)
- **macOS: xcrun launchers reach their real tool.** For a `/usr/bin` program that is an xcrun launcher, such as
  `/usr/bin/git`, the profile also allows the real tool by literal path, and for git its `--exec-path` helpers.
  Paths come from `xcrun --find` under `xcode-select -p`, and only root-owned paths are kept. `--check-wiring`
  reports each launcher's expansion and warns on unresolved ones. (rc.13)
- **Write roots over package stores warn.** A root that covers `.lake/packages`, `node_modules`, `site-packages`,
  `.venv`, `venv`, `vendor`, `.cargo/registry`, `Pods` or `.gradle` warns at `--install-confined` and each run. A
  run that also depends on an unresolved launcher is refused unless the entry sets
  `allow_unresolved_launcher_with_package_store: true`. (rc.13)
- **Claude sandbox confinement by profile.** `privilege_profile` defaults to `confined`, which emits a sandbox
  block that confines Bash and child writes to `workspace_write_roots` once merged; `"cooperative"` opts out.
  `exclusive` also denies reads of a curated set plus `protected_read_paths`. The block sets
  `"failIfUnavailable": true`. An unknown profile fails the build. (rc.7, rc.8)
- **Write roots are checked.** Generation refuses roots at `/`, `~`, `$HOME` or their ancestors, the key
  directory, credential paths, control-plane directories and paths with shell or glob metacharacters. A new root
  outside the project needs `--accept-write-root PATH`, and each added root prints `SANDBOX WIDENING`. (rc.8)
- **Confinement fails closed only where the host has no boundary.** Claude has its own sandbox, and on Linux and
  macOS the other frameworks are confined through the launcher. On native Windows and other platforms, a
  `confined` or `exclusive` build for a non-Claude framework exits non-zero unless
  `--allow-unenforced-confinement` is passed. (rc.7)
- **Fail-open settings are named.** `--update`, `--dry-run` and `--check` print a notice for a merged Claude
  sandbox without `failIfUnavailable`, and an advisory for a confined team with no sandbox merged. (rc.8)
- **The `confine-run.sh` launcher binds the control plane read-only,** including all of `.claude`, and
  self-binds its ancestors. It refuses symlinks and hard-linked protected files, and adds `--protect PATH`. On
  macOS its Seatbelt profile matches Linux. (rc.8, rc.9) #8
- **Launcher behaviour.** It uses a default-deny environment allowlist and runs on bash 3.2. A framework's
  control-plane entries are required only when its agents directory holds a build-log marker. New:
  `--protect-prompt-roots` (Linux) and `--coord-root PATH`. (rc.7, rc.8) #8, #78
- **Goose's macOS Seatbelt profile denies all of `.claude`,** as on Linux. (rc.8) #86
- **Goose Linux runner: shell injection fixed (HIGH).** Write roots were pasted raw into an operator script. They
  are now validated and shell-quoted. (rc.8)
- **Linux setup.** `scripts/install-sandbox-deps.sh` installs bwrap and socat and diagnoses AppArmor user
  namespaces; `test-sandbox-apparmor-userns.sh` probes a profile. (rc.8)

#### Codex under the launcher

- **Codex runs under agentteams' launcher.** This is how Codex holds under the switch (see "Frameworks under the
  switch"). `confined` and `exclusive` on Codex expand to `codex:sandbox`. Linux and macOS teams get
  `.codex/confined-run.example.sh`, which runs Codex inside `confine-run.sh`. (rc.9) #160
- **A per-project `CODEX_HOME`.** The launcher validates it and makes its config, hooks, prompt and plugin files
  read-only. (rc.9) #160
- **The Codex role gate.** Under the switch, Codex teams get `.agentteams/bin/codex-role-gate.py`, the pinned
  read-only file server and `.codex/hooks.json`. Calls from a spawned agent may use only `agentteams_readfs` read
  tools; every call is denied without `AGENTTEAMS_CODEX_CONFINED=1`. (rc.9) #160, #167
- **The runner checks the gate before starting.** It refuses unless the gate, server and hooks file match their
  pinned hashes, and refuses nested Codex config. A self-probe before every confined launch checks that keys are
  unreadable and the control plane is unwritable. (rc.9) #167

#### MCP servers and checks

- **A foundational MCP server catalogue.** First-party read-only `recall` and `gitread` servers are on by default
  wherever an MCP host feature is set; `github-read`, `github-write` (no merge, delete or fork) and `fetch` are
  opt-in. `agentteams --serve-mcp {recall,gitread}` runs them over stdio, confined to the project. Nothing is
  emitted under the switch. New brief fields: `mcp_catalog`, `mcp_catalog_exclude`, `pr_management`. (rc.9) #150
- **The MCP-need protocol.** Under the switch, teams decide from runner-ledger evidence whether an agent needs an
  MCP server, keep `references/mcp-needs.csv` (orchestrator-only), and route every capability-gap plan to the
  orchestrator. `--mcp-need-report` summarizes the evidence per agent. (rc.9)
- **`AR_WRITE_POLICY` audits the switch.** Under the switch it errors on any non-orchestrator agent that can
  write, on capability front-matter keys, on a shell on any non-orchestrator agent in a team with grants, on a
  granted agent that isn't rendered exactly, and on an orchestrator without "Applying Proposals". Every render
  warns `[WRITE-POLICY]` for adopted agents that fail it. (rc.9)
- **`--check-wiring` covers the switch.** It refuses any config that defines `agentteams_runner`, checks the
  required deny rules and that the sandbox is enabled, refuses loadable files in the backup tree, and flags a
  project-local `python3`. (rc.9, rc.10)
- **`--check-wiring` refuses unsafe status-channel setups:** a Read rule on `.agentteams-status/`,
  `allowUnsandboxedCommands`, and any Linux host for a team under the switch, until the runner's status channel
  is measured under bwrap. (rc.10) #203

### Frameworks

#### Claude

- **Skills are discoverable.** Skills are emitted as `.claude/skills/<name>/SKILL.md`, so they run as `/name`
  commands. Old flat files get a notice and are never deleted. `recall` leads with lexical search. (rc.7)
- **Bridge features** (`bridge:copilot-vscode-to-claude:*`): subagent stubs, example hooks, a cache-split
  `CLAUDE.md`, `/schedule` routines and a plan-to-TodoWrite skill. (rc.7)
- **The team builder launches.** Its file has front matter, and under the switch its canonical tools map to Read,
  Grep and Glob. (rc.7, rc.9)
- **Claude Code version tripwire.** `--check-wiring` notes when the installed `claude --version` has no recorded
  sandbox test pass. (rc.8)

#### Copilot (VS Code and CLI)

- **copilot-cli emits `.github/agents/*.agent.md`,** the VS Code format, instead of `.github/copilot/<slug>.md`.
  Old files are left as orphans. Sync refuses copilot-vscode and copilot-cli together; `--frameworks` narrows the
  set. Interop into copilot-cli keeps tools, model and roster. (rc.7)
- **`user-invokable` is renamed `user-invocable`;** deployed files migrate automatically. (rc.7)
- **Body size.** A body over 30,000 characters warns on native generation and is refused on interop.
  (rc.7, rc.10) #210
- **`--update` never blanks an orchestrator's `agents:` list,** and filtering handles flow and block lists.
  (rc.1, rc.7)

#### Goose (Beta)

- **Goose support.** `--framework goose` emits recipes, orchestrator `sub_recipes`, `AGENTS.md`, `.goosehints`
  and a team builder. Goose is a convert and bridge target. `.goosehints` no longer imports `AGENTS.md`, which
  Goose reads natively. (rc.7)
- **Grant-scoped recipes.** `goose_tool_scoping: "grant"` derives each recipe's extensions from its declared
  tools (verified on Goose 1.37.0). In rc.9 the switch forced grant mode; the switch itself is now refused on
  Goose, so set `goose_tool_scoping` directly. In legacy mode an empty extension list emits `extensions: []`.
  (rc.9, rc.10)
- **`agentteams_readfs`.** Read-only agents read through a read-only stdio file server shipped as package data
  and launched `python3 -I -S`. (rc.9)
- **Recipe checks.** `--post-audit` reports `AR_GOOSE_GRANT_EXCEEDED`, `AR_GOOSE_MARKER_MISSING`,
  `AR_GOOSE_READONLY_WRITE` and `AR_GOOSE_EXTENSIONS_FAIL_OPEN`. An operator MCP server's name never excuses a
  builtin. `--check` compares the installed Goose version with 1.37.0 (advisory). (rc.9)
- **Delegation is narrowed.** In grant mode the orchestrator recipe lists the exact `extensions` argument for
  each sub-recipe; unknown targets get only `agentteams_readfs`. This stays cooperative. #206
- **Merge keeps recipes intact.** `--update --merge` reconciles `sub_recipes` and `extensions` from the render,
  keeps enriched bodies and valid YAML, puts new sections inside `instructions: |`, and adds a Project-Specific
  Notes region. It removes hand-added `team-builder` entries from `sub_recipes`. (rc.8, rc.9, rc.10) #15, #189
- **Goose leaves other owners' `AGENTS.md` alone.** It no longer overwrites a root `AGENTS.md` it didn't write,
  and marks its own. (rc.10) #222
- **Runtime helpers.** `goose-run-resilient.py` resubmits dead turns; an OpenRouter route proxy and
  `--providers` preflight help with backend routing; a coordination MCP server and `coordination_write_roots`
  support cross-repo work. (rc.7, rc.8)

#### Codex (Beta)

- **Agents are `.codex/agents/*.toml`.** Tools and handoffs go into a fenced `codex_translation` block, which is
  template-authoritative. Tool docs are `.agents/skills/<slug>/SKILL.md`. Handoffs are pruned to the roster.
  (rc.8) #25
- **Every role gets an explicit `sandbox_mode`:** `workspace-write` only when it declares edit, otherwise
  `read-only`, which means no edit, execute or retrieval. Read-only agents get a "Reading on Codex" section (the
  role-gate version under the switch); shell agents get a "Secrets on Codex" section. (rc.9) #132
- **Codex bodies update.** Agent bodies are fenced, and `--update --merge --yes` retrofits legacy files. Every
  native agent has a Project-Specific Notes region, so `--update --overwrite` carries notes. Learned blocks sync
  to and from the TOML. (rc.9, rc.12)
- **A merge never writes an agent TOML that doesn't parse.** Every merged `.toml` is parsed before writing; a
  failure is refused, the file is left as it was and the run exits non-zero. (rc.11)
- **MCP.** `codex:mcp` writes read-only servers into a managed block of `.codex/config.toml` with
  `default_tools_approval_mode = "prompt"`. (rc.7, rc.8)
- **Shared `AGENTS.md`.** A foreign or symlinked root `AGENTS.md` is never written, even with `--overwrite`, and
  even before `.codex/agents` exists. (rc.8)
- **`AGENTS.md` under the switch.** A goose-owned `AGENTS.md` gets only a `codex_write_policy` fence; a
  hand-written one gets a paste-in file under `.codex/examples/` (not when it is a symlink). (rc.11)
- **Codex is an interop source,** with a lossless round trip. (rc.8)

#### AGENTS.md

- **`--framework agents-md`** emits a neutral repository-root `AGENTS.md` plus `.agents/`. It is generate-only, and
  it still overwrites any owner's `AGENTS.md`. (rc.7, rc.10)
- **`AGENTS.md` carries the constitutional rules** in a template-sourced `constitutional_rules_baseline` fence,
  with a heading for project extensions, and a `## Code Style` section from `style_rules`. (rc.7, rc.8) #16

#### Grok (Beta)

- **Grok Build adapter.** `--framework grok` renders `.grok/agents/<slug>.md` without default tools or MCP
  inheritance, co-owns `AGENTS.md` through a `grok_runtime` fence, and protects `.grok/`. It works with interop,
  `--absorb` and fleet; convert and bridge refuse it. (rc.10) #214, #216, #218
- **The Grok hook gate is advisory.** A pinned shim runs the unmodified gate and fails open. #216
- **No widening on Grok.** Scoped `tools:` entries and `MCPTool` are dropped, and denies are applied by leaving
  the tool out. A deny list that leaves no tool is refused. `--update --merge` names any `.grok/agents` file that
  still widens. #227, #228
- **Run an agent by path:** `grok --agent .grok/agents/<slug>.md`. Grok 1.0.52 can't spawn custom subagents. #227

#### Interop, sync, convert and bridge

- **`--interop-from` never widens a grant.** Each projected agent is re-read as its target reads it and checked
  against its source grant before anything is written. Pinned sync and `--convert-from` check every agent first.
  Front-matter values are written on one line and quoted. #210
- **`--interop-allow-cooperative SLUG[,SLUG…]`.** A narrow agent projected to Codex (outside its role gate) or
  agents-md is refused unless named here. Naming it needs a decision log and records a row. #210
- **Interop carries the switch into Claude.** `--interop-from DIR --framework claude --description BRIEF` applies
  the brief's `write_policy` and `mcp_grants`, so adopted bespoke agents get the runner. A non-Goose bridge
  orchestrator is narrowed, not refused. (rc.9) #174, #178
- **Interop into Goose under the switch is refused,** because the switch is refused on Goose. Without the switch,
  interop into Goose works; a pinned sync to Goose needs the pinned `agentteams_readfs` server. (rc.10) #210
- **Convert and bridge refuse a switched team.** `--convert-from` and bridge subagent stubs refuse a team under the
  switch and point to interop. (rc.9) #183
- **Interop-projected teams are visible.** Codex, Copilot and Goose projections write a team marker, so fleet,
  `--check` and the launcher see them; the marker authorizes nothing. (rc.9)
- **Skills.** `--interop-skills-only` imports skills only. Skill paths are contained, descriptions are kept and
  safely quoted, and slugs are validated. (rc.8) #71
- **Pinned sync.** `sync_pin` keeps several framework renders in step from one canonical source. Unchanged agents
  are left byte-identical, instruction files receive only fenced regions, and projections back up first.
  `--sync-init` and `--sync` take their root from `--project`. (rc.7, rc.8)
- **Canonical format.** The CAI round trip keeps capabilities, tool scopes, names and descriptions. A canonical
  directory can be a bridge source, `--framework generic` is a bridge-only target, and `--package-team` exports a
  portable zip. (rc.7)
- **Bridges.** `--bridge-merge` leaves project-owned entry files and native agent bodies alone and says so; the
  banner names the mode; the check report records a source digest. Bridged Goose teams document
  `agentteams.research`. (rc.7, rc.8)
- **Framework watch.** Every team ships `references/framework-watch.reference.md`. `--agent-check` and
  `--framework-freshness` report provider drift and stale renders; `--stale-check` reports `PIN_UNSYNCABLE`.
  (rc.1, rc.8)
- **Scoped Bash support is tracked.** The framework watch records whether upstream docs show that Claude honours
  `Bash(...)` scopes in subagents. Only a person may mark it supported. (rc.7)

### CLI and pipeline

#### Update, merge and fences

- **`--update` merges by default.** It preserves content outside fences; a full re-render needs
  `--update --overwrite`. Byte-identical files are not rewritten. (rc.1)
- **Fenced sections.** Merges update fenced regions only, and every persona has a Project-Specific Notes region.
  Legacy files are wrapped in a `content` fence on `--update --merge --yes` (`--no-add-fence-markers` opts out),
  and a stale `content` fence is migrated to named fences. (rc.1, rc.7, rc.10) #201
- **Fence tools.** `--add-fence-markers` adds fences to a legacy file. `--migrate` tags a snapshot and re-renders
  with fences; `--revert-migration` restores the snapshot. (rc.1)
- **Merges keep your edits.** Missing sections are inserted in position. Front matter gets a three-way merge
  (skills included), keeping both-side changes as reported conflicts. Hand-written handoffs are kept.
  (rc.7, rc.9, rc.10)
- **Merges say what they skip.** Unfenced drift is reported for unedited files, and `--update` writes
  `update.report.md`. (rc.7)
- **Shrink policies.** `--shrink-policy` takes `warn`, `halt`, `allow`, `preserve` (default) and `additive`.
  Security, constitutional and `codex_translation` fences are template-authoritative. A replaced body is saved as
  a `.lost` sidecar and reported. (rc.1, rc.2, rc.7, rc.8)
- **`--shrink-allow FILE:FENCE@DIGEST`** lifts `preserve` for one reviewed section, including files above the
  agents directory. (rc.9, rc.10)
- **User regions survive `--overwrite`.** Project-Specific Notes and Rules are carried into the new render;
  `--discard-user-regions` opts out. (rc.9)
- **Project Layout region.** A USER-EDITABLE Project Layout region in the instruction files overrides the
  generated layout. (rc.10) #193
- **Fence twins.** An unfenced copy of a fenced section is dropped only on proof. A row in
  `references/fence-twin-acks.csv` acknowledges a twin kept on purpose; fleet flags new acknowledgements once.
  (rc.10) #198, #199
- **Previews.** `--update --dry-run` previews every action, including front-matter capability changes; `--json`
  prints pure JSON. `--check` uses the same pipeline. (rc.1, rc.7)
- **`--reconcile-front-matter`** reports divergence from template front matter; `--reconcile-apply` applies it
  and prints `[CAPABILITY GRANT CHANGED]`. (rc.7, rc.10)
- **Learned agent notes.** `--sync-agent-docs` propagates `AGENTTEAMS-LEARNED` blocks between framework copies.
  It reports by default; blocks with findings are quarantined. Regeneration keeps them. (rc.9)
- **Safer targets.** A relative `--output` on a foreign git-tracked directory is refused
  (`--allow-foreign-output`). `.vscode/tasks.json` is never written outside the output tree. An in-sandbox
  `--update` refuses before writing. (rc.7, rc.8)
- **`--self` without `--output`** writes to the chosen framework's agents directory (`.claude/agents` for
  Claude). It refuses when that directory's signing switch is weaker than `.github/agents`. (rc.10)
- **`--update` on a bridge target needs `--materialize-native`.** (rc.7)

#### Adoption, fleet and backups

- **Adopting bespoke agents.** `--adopt-orphans` adds agent files to the roster. With `--update` it is
  append-only and needs a once-only operator Ed25519 decision (`adopt-orphans-merge`). (rc.7, rc.9)
- **`--adopt-only SLUG[,SLUG…]`** adopts a named subset and touches only the orchestrator. Adopted agents are
  routed in every orchestrator. (rc.9, rc.10) #209
- **`--overwrite` keeps adopted routing rows.** It refuses with `[ADOPTED-ROWS] blocked` rather than drop a row
  whose agent file still exists. (rc.9)
- **`--fleet DIR`** updates many workspaces in process (dry run by default). It skips its own output, worktrees
  and submodules, refreshes bridges from their recorded source, detects USER-EDITABLE regions correctly, and
  reports shrink grants and tracked volatile churn. (rc.7, rc.9, rc.10) #181
- **Backups.** Writes are atomic and backed up to `.agentteams-backups/` with a hash manifest. New:
  `--list-backups`, `--restore-backup`, `--verify-backup`, `--prune-backups`, `--backup-mirror` and `--no-backup`.
  (rc.1, rc.7)

#### Retrieval, research and indexes

- **Memory index.** `references/memory-index.json` is a BM25 index the navigator queries first. Results carry a
  confidence label. Paths are relative and local paths are redacted. (rc.1, rc.7)
- **Memory-index shards.** The index is written compactly, and above 20 MiB it is sharded into sha256-pinned
  parts. (rc.10) #219
- **Code index.** `--refresh-code-index` and `--query-code` search code and APIs from a gitignored cache that is
  never executed. A partition path can't leave the cache. (rc.7, rc.9)
- **`agentteams[research]`.** Search with a backend fallback chain, scholarly search (OpenAlex, Crossref, arXiv),
  a TTL cache and page fetch (400 KB cap). The `retrieval` tool token grants it to two agents. (rc.7)
- **Browser rendering.** `python -m agentteams.research browser URL` renders a page with Playwright
  (`agentteams[browser]` plus `playwright install chromium`). (rc.7, rc.10)
- **News as perspective.** `agentteams.research.news` tags news sources and attributes their claims as
  perspective, with published dates. (rc.7)
- **Source allowlist presets.** `SOFTWARE_CONFIG`, `RESEARCH_CONFIG`, `DATA_CONFIG` and
  `config_for_project_type()` give per-archetype source allowlists. `DEFAULT_CONFIG` is unchanged. (rc.7)
- **Research-capability advisory.** The manifest advises, and does not enable, `research_verification` when a
  team could use it. (rc.7)
- **Every team ships an external-retrieval quality gate:** externally sourced summaries are reviewed before
  use. (rc.7)

#### Branch lifecycle

- **`--branch-inventory`, `--branch-cleanup` and `--branch-post-merge`.** Inventory classifies branches and writes a
  deletion plan. Cleanup needs a once-only `@security` PASS bound to the plan's hash; post-merge deletion needs an
  operator Ed25519 grant. Deletions are logged to a hash-chained ledger, and the gate asks before either one
  applies (see "The constitutional gate hook"). (rc.9) #102

#### Checks, audits and records

- **`--verify-integrity` passes on a clean checkout of a Claude team.** The gate's machine-local interpreter pin is
  gitignored, so it is reported as `LOCAL` when absent, not `MISSING`. Every other absence is still `MISSING`, and
  `--check-wiring` still checks the interpreter. (rc.14, found in baseAgent) #242
- **New checks:** `--check-budget`, `--check-rank` and `--check-rank-strict`, `--check-wiring`, `--stale-check`
  and `--stale-remediate`, `--capture-baseline` and `--check-baseline`, a living-document check and a dual
  descriptor advisory. `--post-audit` and the orphan advisory work for every framework. (rc.1, rc.3, rc.7, rc.9)
- **The build log records which code ran.** `build-log.json` records `agentteams_source`, and `--version` prints
  it. (rc.8, rc.9) #40, #106
- **Behavioural drift detection.** `behavioral_drift.detect_behavioral_drift` compares a run's trajectory with
  the team's eval suite and reports divergence. (rc.1)
- **`python -m agentteams.session_scan`** collects known issues, pending or blocked plan steps and git status
  anomalies. (rc.7)
- **A man page,** `agentteams.1`, is generated from the CLI. (rc.1)

#### Generation and templates

- **Tools are documents, not agents.** A tool emits a reference document (Copilot) or a skill (Claude) and is no
  longer on the roster. (rc.7)
- **The default model is Claude Opus 4.8** for every generated agent. `--cost-routing` tiers are unchanged.
  (rc.7)
- **Generated references and records:** an eval suite, a delivery receipt, a team graph and a model-routing
  contract (`--cost-routing`, off by default). (rc.1)
- **Eval adapters.** `agentteams/eval_adapters/` turns the eval suite into Inspect AI task source or an OpenAI
  Evals definition, without importing either framework. (rc.1)
- **Templates use the update features.** The orchestrator gains a behavioural-verification workflow that reads the
  eval suite. The conflict auditor checks typed handoffs. The adversarial and work-summarizer agents query the
  memory index first. The agent updater documents dry-run JSON, cost routing, receipts and backups. (rc.1)
- **Workflow templates:** governance workflow updates, work-summary capture and backfill, the Post-Deliverable
  Retrospective, a post-merge CI check and parallel plan waves. (rc.1, rc.7)
- **Code-hygiene and review rules:** new code-hygiene rules on exception handling, AI bad habits, script-first
  output and dispatch tables; technical-validator rules get their own numbering; quality and adversarial checks
  cover claims that depend on an unstated time, place or text version; read-only roles default to terse output.
  (rc.3, rc.7, rc.9) #180
- **A Unix-philosophy reference** maps the code-hygiene rules to Unix principles. (rc.1)
- **Post-production auditor** template and closure-gate schemas. (rc.1)
- **Opt-in agents:** `@pr-manager`, `@pr-notifier` and `@pr-reminder` (never merge), and `agentteams-updater`
  (proposal-only). (rc.7, rc.9)
- **`--enrich` and `--auto-correct`.** `--enrich` fills default template elements from project context and exports
  `defaults-audit.csv`. `--auto-correct` runs the `copilot` CLI to fix audit findings, then re-audits. (rc.1)
- **`--target-host-features`** takes `<namespace>:<feature>` tokens that turn on opt-in emission paths. Default
  output is unchanged. (rc.7)
- **MCP server auto-detection** is added but inert: default emission is unchanged. (rc.7)
- **Brief handling:** `{MANUAL:*}` tokens become N/A outside `--self`; archetype matching uses word boundaries;
  the module-doc pair needs packaging or docs-site signals; tool docs can follow a pinned version; scripts and
  destructive commands are never a default task; schema fixes. (rc.1, rc.7, rc.9, rc.10) #208
- **Ingest fallbacks.** A Markdown brief's `project_goal` comes from an overview heading or the first paragraph.
  With `doc_site_config_file` declared, reference and style paths are inferred from `docs/` or `docs_src/`.
  (rc.1, rc.7)
- **`devDependencies` no longer get a reference document each;** they are categorised `other`. (rc.7)
- **The `build-team` command is deprecated.** It still works through 1.x with a warning; use `agentteams`. (rc.1)

### Release and installation

- **Releases.** `v1.0.0` is a signed tag on `release/1.0`; `SECURITY.md` lists the release signing keys by tag.
  (rc.9, rc.10)
- **Install hints pin a real tag.** A release or pre-release maps to its own tag. Dev and local builds pin
  `LAST_RELEASE_TAG`, which a release PR updates with `pyproject.toml`. (rc.8, rc.9, rc.11)
- **agentteams itself is never installed from PyPI.** Every emitted install command uses the git source,
  `pip install "agentteams[<extra>] @ git+https://github.com/jlcatonjr/agentteams.git"`. Commands generated at
  runtime pin the installed tag (`…agentteams.git@<tag>`). (rc.8)
- **Dependencies.** The one runtime dependency is `jsonschema>=4.20`, installed from PyPI. Optional extras:
  `research`, `signing` (`cryptography==50.0.0`), `browser` and `test`. (rc.1, rc.2, rc.7, rc.8)
- **Packaging.** The wheel ships the JSON schemas, the Goose helper scripts and the read-only file server, and
  leaves out scratch directories. `__version__` comes from package metadata. (rc.1, rc.7, rc.9, rc.10)
- **The `signing` extra pins `cryptography==50.0.0`** (CVE-2026-69247). (rc.8)
- **Environment scripts:** `scripts/verify-env.py` (Python 3.11 or later, git 2.23 or later) and
  `scripts/install-agent-doc-sync.sh` (systemd units for learned-note sync). (rc.1, rc.9)

### Docs

- **`STABILITY.md`** lists the SemVer surface, a status table for all seven frameworks and the per-framework 1.0
  status of `write_policy`. `SECURITY.md` gives disclosure, the threat model and the signing keys. (rc.1, rc.11)
- **New:** `docs_src/known-limitations.md`; "Upgrading to 1.0" in `docs_src/migration-guide.md`; Grok privileges;
  the confinement and `proposal_run` API pages; runtime-governance guides. (rc.7, rc.9, rc.10, rc.11) #179
- **Corrected:** the claim that interop into Goose is unsupported (it is supported without the switch); the Goose
  privileges profile; the threat-model disclosure of laundering; the waiver example's placeholder key. The CLI
  reference lists every flag. (rc.7, rc.9, rc.10, rc.11, rc.12)
- **Release checkouts and signing.** The migration guide notes that a release checkout records its pin only when
  pip-installed: a source-path install (`.pth` or `PYTHONPATH`) reports `0.0.0+local` and records no pin.
  `SECURITY.md` explains why a signer installed under `$HOME` can be refused when a repository has no
  `.claude/settings.json`: install it outside `$HOME`, for example under `/opt`. (rc.14) #237
- **Architecture graph** (`references/architecture-graph.md` and its SVG) regenerated for the 1.0 module layout.
  (rc.14) #236

### Breaking changes and migration

This section is for anyone upgrading from 0.1.0 or from any release candidate. The steps, with commands, are in
`docs_src/migration-guide.md`, "Upgrading to 1.0". Run them from the 1.0 install, before re-rendering.

- **Check HALTs and the chain first.** Run `agentteams --verify-integrity`. Its report lists each unretracted HALT
  that the token rule now makes blocking, with the id to retract it by. Retract what no longer applies. (Step 1)
  #224, #225
- **Migrate the decision log.** Run `--migrate-decision-log --yes` for the signing columns, row padding and
  `text_digest`. Re-issue any revoked retraction as a signed row. (Step 2)
- **Re-sign rows** signed before rc.9 that have a non-empty `scope` or `effect_*` value, and every later row in a
  chained log. Don't clear the cells instead. (rc.9)
- **Replace weak HMAC keys.** Generate a 32-byte secret (`python -c 'import secrets; print(secrets.token_hex(32))'`),
  re-sign outstanding decisions, waivers, directives and grants, and write a new ledger key (mode 0600) before
  issuing new nonces. (rc.12)
- **Re-render, then check the gate.** Re-render, or copy the template hook into `.claude/hooks/` and
  `.github/hooks/`, then run `--check-wiring`. (Steps 3 and 4)
- **`research browser --screenshot` is removed.** Use the `browser_screenshot()` library call instead.
  (Step 5) #224
- **Scripted signing** needs `--confirm-review-sha256 <digest>`. Signing from a checkout is refused; sign from a
  trusted install, or pass `--allow-checkout-signing`. The key-provisioning helper needs `--team-dir`. (rc.8)
- **Move the signing key.** The operator runs `provision-operator-signing-key.sh --migrate` to move it to
  `~/.config/agentteams/keys/`, updates any exported keyfile path, and re-merges the sandbox block. (rc.8)
- **Grants.** HMAC write grants no longer widen a sandbox; re-issue them with `--sign-grant`. Create
  `references/security-approvers.txt` before issuing or verifying grants. (rc.7, rc.8)
- **`privilege_profile` defaults to `confined`.** To opt out, set `"privilege_profile": "cooperative"`. (rc.8)
- **Decision signing is on.** To opt out, set `enforce_decision_signing: false` in the brief. (rc.7)
- **`--update` merges.** Scripts that relied on a full re-render must pass `--update --overwrite`, which needs an
  `overwrite` clearance. (rc.1)
- **Merges wrap legacy files in fences.** To opt out, pass `--no-add-fence-markers`. (rc.7)
- **The default model is Opus 4.8.** A `model:` value you set by hand is kept: a merge reports template model
  changes but doesn't apply them. (rc.7)
- **Sandboxes.** Re-merge the Claude `sandbox` and `permissions` blocks (including `failIfUnavailable`) after
  updating. Dangerous write roots are refused; add a new external root with `--accept-write-root PATH`. (rc.8)
- **Profiles and hosts.** An unknown `privilege_profile` fails the build; fix the spelling. On native Windows and
  other platforms without a launcher, a confined non-Claude build exits non-zero; pass
  `--allow-unenforced-confinement` or use `"cooperative"`. (rc.7)
- **macOS launcher.** It refuses a team that is missing a control-plane entry; run `agentteams --update`. (rc.9)
- **The switch.** It needs an explicit `confined` or `exclusive` profile, and is refused on Goose, Copilot and
  agents-md. Interop under the switch targets Claude only. (rc.9, rc.10)
- **The confined-programs file.** Reinstall it once with `--install-confined` and `--confirm-review-sha256`, so it
  records `gate_argv_sha256`. (rc.9)
- **The runner.** Clients without a `reply_key` are refused: upgrade every agentteams install that talks to the
  runner to 1.0, then restart `--serve-requests`. (rc.10)
- **Interop with existing agents** under the switch needs `--overwrite`. (rc.9)
- **Framework output moved.** Codex agents are `.codex/agents/*.toml`; copilot-cli agents are
  `.github/agents/*.agent.md`; Claude skills are `<name>/SKILL.md`; tools are documents. Remove the old files by
  hand. (rc.7, rc.8)
- **Codex roles.** Command roles that don't declare edit are now `read-only`. Declare edit for a role that must
  write. (rc.9)
- **Goose and `AGENTS.md`.** Goose no longer overwrites an `AGENTS.md` it didn't write. To hand the file to Goose,
  delete it and re-render. (rc.10)
- **Goose and `.goosehints`.** `.goosehints` no longer imports `AGENTS.md`; Goose reads it natively, so no action
  is needed. (rc.7)
- **Grok scoped entries are dropped.** Run `--reconcile-front-matter --reconcile-apply`, or fix the files that
  `--update --merge` names. (rc.10)
- **Widening interop is refused.** Name each agent whose cooperative grant you accept in
  `--interop-allow-cooperative`. Interop also refuses a Copilot body over 30,000 characters; shorten the body
  first. (rc.10)
- **`--from-migrate` is removed.** Use `--migrate`, which sets its gate exemption internally. (rc.1)
- **`--self` writes elsewhere.** Without `--output`, it writes to the chosen framework's agents directory
  (`.claude/agents`, `.goose/recipes`, `.codex/agents`, `.agents`). Copilot (the default) still uses
  `.github/agents`. The old location was a bug that put non-Copilot agents in the Copilot directory in the wrong
  format, so do not recreate it with `--output`; remove any such stray files from `.github/agents`. (rc.10)
- **CLI.** `--update` on a bridge needs `--materialize-native`; `--sync-init` and `--sync` refuse `--output`
  (pass `--project`). Hand edits inside `codex_translation` are overwritten; move them to Project-Specific Notes.
  (rc.7, rc.8)
- **`scripts/resolve_fence_collisions.py --trust-provenance` exits 2.** Use `agentteams --update --merge`, which
  drops a fence twin only on proof. (rc.10)
- **Memory index.** Once one writer produces a sharded index, keep every writer on 1.0. (rc.10) #219
- **Rolling back:** see "Rollback A: turning `write_policy` off" and "Rollback B: reverting to rc.9" in the
  migration guide.

### Known limitations

These ship with 1.0. Those from rc.10 onward are described, with workarounds, in `docs_src/known-limitations.md`;
the rest are stated here.

- Clearances bind by id prefix; name them `<action>-<instance>` and use the `scope` column. A CONDITIONAL PASS
  needs `conditions_verified` to be exactly `verified`. A family retraction clears every prefix-matched HALT.
  (rc.10)
- Logs signed before 1.0 may verify through a legacy prefix; deletions inside it, and rows cut from the tail,
  are not detected. (rc.10)
- Grants are cooperative, not enforced, on Goose delegation, Codex outside its role gate, agents-md and Grok.
  (rc.10)
- Claude under the switch is refused on Linux. (rc.10)
- Claude Code's built-in general-purpose subagent holds Bash. (rc.10)
- The research cache still writes under `references/research-cache`. (rc.10)
- Codex: a merge doesn't narrow `sandbox_mode`; a project's own `.codex/hooks.json` keeps the role gate out; new
  teams start a legacy six-column decision log; the role gate has no codex-cli version pin. (rc.11, rc.12)
- A signed `overwrite` row can't cover a render's `CLAUDE.md` write. (rc.11)
- In an unconfined session, anything that can write the verify-key store can plant a key. (rc.11)
- Copilot: the orchestrator and security agents exceed GitHub's custom-agent body size. (rc.12)
- Repository scanning with `--project` can change the roster. (rc.12)
- macOS: only git gets a helper directory for an xcrun launcher, and an unresolved launcher alone warns but is
  not refused. (rc.13)
- Adopted agents can't be put under orchestrator-only on Codex, so a team with adopted agents keeps its Codex
  surface frozen for 1.0. (rc.14) #237
- `AGENTS.md` is not classed as a governance trust root: a clearance targeting it is classed by its other effects.
  Review such rows as you would a `CLAUDE.md` one. (rc.14) #237
- Revocation: proposals an agent staged before its MCP grant was revoked can still be applied with the
  orchestrator's approval. Reject them by hand. (rc.14)
- The prompt-injection evaluation (Experiment 1) runs after 1.0, under its approved test plan; it is not yet
  evidence for this release. Its findings ship as `v1.0.N` fixes or 1.1 changes. (1.0.0, release notes only)
- `.agentteams-backups/` is not added to `.gitignore` for you. Add it, and `git rm --cached -r` it if it was
  already committed. (rc.1)
- `--migrate` regenerates every agent file, so content added after generation is lost; recover it from the
  `pre-fencing-snapshot` tag. Use `--update --merge` for routine updates. (rc.1)
- `jsonschema` is a required runtime dependency, the one exception to the base install being stdlib-only. (rc.2)
- On `--update --merge` under the default `--shrink-policy preserve`, a fenced section whose enriched body would
  shrink keeps its old body, so a brief change may not reach it; check the shrink notices. (rc.7)
- The Tone and Style section names a fixed set of agents, some of which your team may not have. (rc.7)
- A confined command can be reported as failed (`undeclared_writes`) when the generated Claude hook writes
  `.claude/hook-notices/<date>.log` while the command runs. It is a false failure, never a false pass; re-run the
  command. Fixed in 1.0.1. (1.0.0, release notes only; M6-F7)

## [0.1.0] - 2026-04-15

### Added

- **Reference: Unix Philosophy Mapping for Code Hygiene Rules** — added `agentteams/templates/domain/unix-philosophy-mapping.template.md` and integrated into build pipeline. Each generated team includes `references/unix-philosophy-mapping.reference.md` mapping rules (CH-01 through CH-23) to Unix design principles. Three-tier classification: Tier 1 (foundational), Tier 2 (aligned), Tier 3 (project-specific). See audit report `tmp/by-week/2026-W20/unix-philosophy-mapping-audit-revisions.md`.

- `ingest` module: load project descriptions from `.json` or `.md` briefs; scan existing project directories to supplement missing fields
- `analyze` module: classify project type, select agent archetypes, detect tool agents, build team manifest
- `render` module: resolve auto and manual placeholders in agent templates; compute template hashes for drift detection
- `emit` module: write rendered agent files to disk with dry-run and overwrite-protection support
- `drift` module: detect content drift (template hash comparison) and structural drift (team composition changes) against build-log
- `scan` module: proactive security scan for PII paths, credentials, and unresolved placeholders
- `audit` module: post-generation static audit plus optional AI-powered review via `copilot` CLI
- `remediate` module: auto-correction support via standalone Copilot CLI after audit findings
- `graph` module: directed graph inference for agent team topology; outputs Mermaid, DOT, JSON, and Markdown
- `frameworks` package: `copilot-vscode`, `copilot-cli`, and `claude` framework adapters
- `build_team.py` CLI: 16-flag command-line interface wiring all pipeline stages
- Template library at the 0.1.0 release: 9 universal governance templates, 9+ domain archetype templates, 3 builder templates, 6 workstream expert-pattern templates
- JSON schemas: `project-description.schema.json` and `team-manifest.schema.json`
- Example project briefs: research, software, and data-pipeline projects
- `--self` mode: self-maintenance of the module's own agent team
- `--post-audit` mode: static + AI-powered conflict and presupposition review
- `--update` / `--prune` mode: incremental re-rendering with manual value preservation
