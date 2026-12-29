---
type: plan
date: 2026-12-29
week: 2026-W53
topic: v1.7.14 bus lifecycle, surface governance, portable hooks, doctor, and YAML block-list parser
state: open
outcome:
supersedes:
---

# Plan: `agentteams v1.7.14` — Message Bus Lifecycle, Routing, Governance & Doctor Hardening (Two-PR Split)

- **PR-A Branch:** `feat/v1.7.14-bus-lifecycle-and-doctor` (off `origin/main` `d529e602`, `v1.7.13`)
- **PR-B Branch:** `feat/v1.7.14-front-matter-yaml-block-list` (`ENFORCEMENT_MODULES`: `agentteams/front_matter_merge.py`)
- **Correlation Thread:** `2026-W53-agentteams-v1714-bus-lifecycle-governance-and-doctor`
- **Release Target:** `v1.7.14` (additive patch on `1.7.xx`; no `v1.8.0` bump)

## Design

Addresses the seven independently verified `v1.7.13` (`d529e602`) bus, governance, hook-portability, doctor, and front-matter defects (`G1`–`G7`, `G6b`) using a clean two-PR split:

- **PR-A (non-`ENFORCEMENT_MODULES` — autonomous CI):** `G1`–`G5`, `G6a`, `G7`, plus branch sync (`origin/main` -> `origin/dev` via feature-branch PR or dedicated forward-merge PR).
- **PR-B (`ENFORCEMENT_MODULES` — requires operator `--write-integrity-manifest`):** `G6b` (`agentteams/front_matter_merge.py` Antigravity YAML block-list capability parser + `.agents/rules/agentteams-orchestrator-bridge.md` alignment).

### Prioritized Implementation Items (Net-Benefit Ordered)

1. **G1 — Non-lossy `is_ack_reply` lifecycle, `.hook-seen` watermark, & `coord_ack_replies` (`_coord_bus.py`, `_coord_dispatch.py`, `_coord_daemon_receiver.py`, `coord.py`, `mcp_servers/coord.py`, `mcp_servers/_coord_tools.py`)** — `S=5, B=5, C=2, p=1.0, net_benefit=23`
   - *S=5 rationale:* 129/129 `new/` bus items are TTL-less `is_ack_reply=True` receipts that re-nag hooks every turn while substantive peer deliverables in `reply_body`/`artifacts` must never be lost.
   - *B=5 rationale:* Impacts every team on the Maildir bus and every turn-boundary hook invocation.
   - *C=2 rationale:* Rename `is_unsigned_ack_reply_envelope` -> `is_non_directive_ack_reply_envelope` (keep deprecated alias), preserve substantive replies (`artifacts` or non-default `reply_body`) until claimed/`coord_ack_replies`/TTL, auto-archive only Gate-1-verified boilerplate `"closed"` receipts, add `.hook-seen` watermark in `coord hook-check`, and honor `include_terminal=False` for seen/boilerplate `"closed"` bus receipts.
2. **G3 — Authenticated vs unauthenticated LS health probe & unconditional cold-write guard (`_coord_runtime.py`, `coord_agy_hook.py`)** — `S=5, B=4, C=1, p=1.0, net_benefit=19`
   - *S=5 rationale:* Eliminates false-ready HTTP 401/403 wakeup probes and prevents cold/dead writes of non-Connect-RPC ports into `.agy-runtime.json` and `active-session.json`.
   - *B=4 rationale:* Affects all multi-window Antigravity sessions across registered workspaces.
   - *C=1 rationale:* Reject HTTP 401/403 in `probe_antigravity_ls_health` when `csrf_token` is supplied (or wakeup readiness requested), pass `(addr, csrf_token)` through `probe_fn` wrappers, and enforce `probe_antigravity_ls_health(new_addr)` unconditionally in `publish_agy_runtime` and `record_active_session`.
3. **G5 — `_coord_threads` conversation-owner affinity in `coord_claim` & `0700` single-waiter `coord wait` lock (`mcp_servers/coord.py`, `mcp_servers/_coord_tools.py`, `_coord_backend.py`, `_coord_bus.py`, `coord.py`, `_coord_dispatch.py`)** — `S=4, B=5, C=2, p=1.0, net_benefit=18`
   - *S=4 rationale:* Stops cross-session `coord_claim` thread hijacking / 3x-NACK DLQ bounces and unbounded `coord wait` process accumulation.
   - *B=5 rationale:* Protects all multi-session MCP consumers and background listeners.
   - *C=2 rationale:* Filter `coord_claim` against fresh `active-threads.json` owners unless matching `correlation_id` or `steal_unowned=True` post-TTL, add `correlation_id`/`handoff_id`/`exclude_ack_replies`/server-enforced `exclude_directives` parameters, and add a `0600` `O_NOFOLLOW` single-waiter lock inside `0700` `~/.agentteams/bus/` for `coord wait`.
4. **G4 — Confined governed-deliverable & linked-worktree pointer resolution + spin-free Mode 2B fallback (`mcp_servers/_coord_pointer.py`, `mcp_servers/_coord_tools.py`, `_coord_mode2b_supervisor.py`)** — `S=4, B=5, C=2, p=1.0, net_benefit=18`
   - *S=4 rationale:* Unblocks legitimate peer reports/plans/docs and linked-worktree artifacts while enforcing `git check-ignore`, `scan_secrets=True`, and OPSEC checks, and stopping 5s Mode 2B blocked-ack loops on non-directive messages.
   - *B=5 rationale:* Affects all cross-repo pointer handoffs and Mode 2B non-directive peer messages.
   - *C=2 rationale:* Replace rigid `<4`-part depth slicing with registered `teams.json` root + `O_NOFOLLOW`-verified linked-worktree lookup (excluding nested independent `.git` repos, `tmp/`, `.git/`, `.agentteams/`), allow governed text extensions under allowlisted subdirectories with non-gitignored + SHA-256 + secret/OPSEC checks, and defer unreadable pointers on non-directive Mode 2B messages via persistent per-`msg_id` `mode2b-pointer-deferred` marker.
5. **G2 — Single canonical `~/.agentteams/team-projects.json`, provisional `project_id` discovery & provisioning alignment (`_coord_runtime.py`, `_coord_receiver.py`, `cli/coord_provision.py`, `feature_catalog.py`)** — `S=4, B=4, C=2, p=1.0, net_benefit=14`
   - *S=4 rationale:* Eliminates split-brain `team-projects.json` paths and binds missing `project_id` rows cleanly without heuristic guessing.
   - *B=4 rationale:* Improves Antigravity GUI routing across all 39 registered workspaces.
   - *C=2 rationale:* Consolidate onto `0600` `O_NOFOLLOW` `~/.agentteams/team-projects.json` with one-time migration from `~/.agentteams/bus/team-projects.json`, add exact 1:1 provisional Antigravity workspace-storage discovery (`source="workspace-storage-provisional"`), enroll repos on `--update --merge` unless opted out, and align `coordination_protocol.queue_mode` default to `"maildir"`.
6. **G7 — Portable hooks (Rule S-8), `--allow-peer-pointers` default, wheel SHA provenance, `--doctor`, `--local-ci` (`cli/enable_coord.py`, `cli/parser.py`, `doctor.py`, `source_provenance.py`, `local_ci.py`, `docs_src/explorer-features.json`, `pyproject.toml`)** — `S=4, B=4, C=2, p=1.0, net_benefit=14`
   - *S=4 rationale:* Removes leaked local home paths from repo-tracked hooks (Rule S-8), fixes ineffective `Write(...)` Claude deny rules, enables peer pointers by default, embeds wheel SHA provenance, and adds drift/explorer checks.
   - *B=4 rationale:* Applies to every generated workspace, wheel build, and `--doctor` / `--local-ci` run.
   - *C=2 rationale:* Emit portable `"agentteams"` hook commands, keep `Edit(...)` + `Read(...)` deny rules, embed `_build_provenance.json` during wheel/build, extend `--doctor`, run `explorer_sync --check` in `--local-ci` when manifest exists, and register core `_coord_*` runtime modules in `docs_src/explorer-features.json`.
7. **G6a — Complete surface directive-path resolution & fail-closed multi-surface ledger union (`_coord_auto_spawn.py`, `cli/coord_provision.py`, `cli/_directive_paths.py`, `_coord_dispatch.py`)** — `S=4, B=3, C=1, p=1.0, net_benefit=11`
   - *S=4 rationale:* Fixes `.agents/agents/references/` typo, wires surface-aware roster discovery, and closes multi-surface directive ledger replay gaps without touching `ENFORCEMENT_MODULES` in PR-A.
   - *B=3 rationale:* Protects multi-surface managed repositories.
   - *C=1 rationale:* Wire `resolve_directive_team_root()` into `_coord_auto_spawn.py` and `cli/coord_provision.py`, and compute fail-closed monotonic union (`max(uses)` across active surface ledgers, rejecting symlinks/exhausted/malformed ledgers) in `cli/_directive_paths.py` + `_coord_dispatch.py`.
8. **G6b (PR-B, `ENFORCEMENT_MODULES`) — Antigravity YAML block-list capability parser & bridge alignment (`front_matter_merge.py`, `frameworks/antigravity.py`)** — `S=4, B=4, C=2, p=1.0, net_benefit=14`
   - *S=4 rationale:* Closes C-3 capability-diff blindness on Antigravity indented YAML block lists (`tools:\n  - ...`) and keeps `agentteams-orchestrator-bridge.md` truthful when `ask_question` is absent.
   - *B=4 rationale:* Protects all Antigravity teams during `--update --merge`.
   - *C=2 rationale:* Isolated to PR-B because `agentteams/front_matter_merge.py` is in `ENFORCEMENT_MODULES` and requires operator `--write-integrity-manifest`.

## Steps

See `plans/2026-W53/v1714-bus-lifecycle-governance-and-doctor.steps.csv` for the step-by-step execution table.

1. Create Rule 9 plan and steps CSV and validate headers/priorities.
2. Implement G1 and G5 (bus `is_ack_reply` lifecycle, `.hook-seen` watermark, `coord_ack_replies`, `coord_claim` thread affinity/filters, `coord wait` single-waiter lock).
3. Implement G3 and G2 (LS health probe CSRF distinction + cold-write guard, canonical `team-projects.json`, provisional discovery, provisioning defaults).
4. Implement G4, G6a, and G7 (governed deliverable & worktree pointer resolution, spin-free Mode 2B deferral, surface directive union, portable hooks, `--allow-peer-pointers` default, provenance, `--doctor`, `--local-ci`, `explorer-features.json`).
5. Add comprehensive PR-A unit/integration tests, bump `1.7.14` metadata/changelog as appropriate, and run `@security`, `@code-hygiene`, `@adversarial`, `@conflict-auditor`, full `pytest`, `explorer_sync`, and `scan`.
6. Commit PR-A branch, push feature branch, open PR-A targeting `dev` (plus `origin/main -> origin/dev` sync PR if needed), and verify CI.
7. Implement PR-B (`G6b` in `front_matter_merge.py` + `frameworks/antigravity.py` + tests) on separate branch `feat/v1.7.14-front-matter-yaml-block-list`, compute new `front_matter_merge.py` SHA-256, open PR-B, and reply on bus with `status=resolved-pending-merge`.

## Acceptance

- PR-A modifies zero `ENFORCEMENT_MODULES` and passes `tests/test_integrity_manifest_is_current.py`, `tests/test_code_hygiene.py`, `tests/test_explorer_feature_sync.py`, full `pytest`, and `python -m agentteams.scan`.
- PR-B implements G6b fail-closed Antigravity YAML block-list parsing and bridge rule alignment, passes targeted and hygiene tests, and reports the exact new `front_matter_merge.py` SHA-256 for operator `--write-integrity-manifest`.
- Bus reply on `correlation_id: 2026-W53-agentteams-v1714-bus-lifecycle-governance-and-doctor` provides PR numbers, CI status, `front_matter_merge.py` SHA-256, and any operator-gated steps.
