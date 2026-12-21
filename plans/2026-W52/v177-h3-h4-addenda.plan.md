---
type: plan
date: 2026-12-21
week: 2026-W52
topic: v177 h3 h4 addenda
state: closed
outcome: Implemented H3 (namespaced agentteams-coord-<team_id> Antigravity MCP key + Gate 4 AGENTTEAMS_COORD_TEAM pinning) and H4 (Option 1 Mode 2B default + headless read-only/proposal routing + non-interactive bus-only prompt contract) on feat/v177-default-coord-and-onramp.
supersedes:
---
# Plan: `agentteams v1.7.7` Addenda H3 & H4 (`feat/v177-default-coord-and-onramp`)

- **Branch:** `feat/v177-default-coord-and-onramp` (from `1d889a7b`)
- **Correlation Thread:** `2026-W51-agentteams-v177-h3-h4-addenda`
- **Inbound Message:** `20261221T193603Z-dfebd4d4e4abb` (from `infrastructure-management`, ML-DSA-87 verified, Tier-6 inert pointer `~/githubrepositories/infrastructureManagement/references/cross-orchestrator-requests/2026-W51-agentteams-v177-default-coord-and-onramp.md`, `sha256:fd3ab61b3939a323f04caf9d297d7d8940ef1a96ee36da357c04b1533960eba3`)

## Design

Implement operator-mandated addenda H3 and H4 in descending expected net benefit (subject to `depends_on`), preserving **C-3**, **C-4**, **C-5**, **Rule 11(c)**, **Rule S-1**, and **Rule S-2**:

1. **H4 — Enforce Native-Only Operator Interaction & Restore Option 1 Mode 2B Default** — `S=5, B=5, C=2 (cost=2), p=1.0, net_benefit=23 (do-now)`
   - *S=5 rationale:* Spawned `Coord handoff` GUI tabs directly prompted the operator for approval and popped up `plan-only` tabs for `orchestrator-only` repos, breaking the native-only operator interaction invariant.
   - *B=5 rationale:* Governs every cross-repo message delivered by `coord_daemon` across all teams and repositories.
   - *C=2 rationale:* Focused edits in `_coord_daemon_receiver.py`, `_coord_mode2b.py`, `_coord_receiver.py`, `project-description.schema.json`, `feature_catalog.py`, `onboard.py`, and unit tests.
   - Restore `host_default = "mode2b_sandboxed_branch_worker"` in `_coord_daemon_receiver.py`, `project-description.schema.json` (`coord_receiver.default_handoff_mode`), `feature_catalog.py`, and `onboard.py`.
   - Enforce strict routing precedence: (1) active native listener (`score == 1`), (2) headless Mode 2B (`mode2b_sandboxed_branch_worker` for eligible directives, or headless read-only/proposal runner via `_coord_worker_sandbox.build_worker_sandbox_argv` with zero repo writes for `orchestrator-only` repos and non-directive `ml-dsa-87` messages), (3) Option 2 GUI handoff only when explicitly opted in via `default_handoff_mode == "operator_gated_gui_handoff"` (or `mode2b_sandboxed_branch_worker: false, operator_gated_gui_handoff: true`), while preserving passive `false`/`false`.
   - Add hard non-interactive / bus-only contract to `_coord_receiver.build_handoff_static_prompt` forbidding coord sessions from ever prompting the user directly and requiring `status=blocked` / `status=resolved-pending-merge` bus replies to the requesting native orchestrator.

2. **H3 — Eliminate Multi-Workspace Antigravity MCP Key Collision (`agentteams-coord-<team_id>`)** — `S=4, B=5, C=2 (cost=2), p=1.0, net_benefit=18 (do-now)`
   - *S=4 rationale:* Identical `"agentteams-coord"` keys across `.agents/mcp_config.json` caused Antigravity to reuse one pinned MCP server process across open workspaces, causing Gate 4 team-pinning refusals.
   - *B=5 rationale:* Affects every Antigravity workspace provisioned by `agentteams --enable-coord` or default-on generation.
   - *C=2 rationale:* Targeted changes in `cli/enable_coord.py`, `_coord_receiver.py`, `docs_src/cli-reference.md` / `docs_src/api-reference/coord.md` if needed, and unit tests.
   - Emit `.agents/mcp_config.json` under `f"agentteams-coord-{slug}"` with `AGENTTEAMS_COORD_TEAM: slug` and remove any legacy `"agentteams-coord"` key; update `_DEFAULT_AGY_RULE_CONTENT` to reference `agentteams-coord-<team_id>` (or legacy `agentteams-coord`).
   - Update Gate 4 `audit_runtime_confinement` to accept `f"agentteams-coord-{team}"` (preferred) or legacy `"agentteams-coord"`, require `env.AGENTTEAMS_COORD_TEAM == team`, and reject any `agentteams-coord*` entry with `--multi-team` in workspace or global `~/.gemini/config/mcp_config.json`.

3. **Verification, Hygiene, Local-CI & Bus Reply** — `S=3, B=5, C=2 (cost=2), p=1.0, net_benefit=13 (next), depends_on=[1,2]`
   - *S=3 rationale:* Ensures zero regressions across all coord, onboarding, hygiene, schema, docs, and clean-room `--local-ci` gates before cutting `v1.7.7-rc.1`.
   - *B=5 rationale:* Validates the full module and release-readiness pipeline.
   - *C=2 rationale:* Targeted pytest suites, full `agentteams --local-ci`, plan/work-summary closeout, commit on `feat/v177-default-coord-and-onramp`, and Rule S-2 bus reply.

## Steps

See `plans/2026-W52/v177-h3-h4-addenda.steps.csv`.

## Acceptance

- All H3 and H4 unit/integration tests plus existing coord, onramp, feature-catalog, and hygiene tests pass.
- `agentteams --local-ci` passes 5/5 cleanly after final commit on `feat/v177-default-coord-and-onramp`.
- `python -m agentteams.plan_header --check` passes on this plan, work summary is recorded, and `infrastructure-management` receives a Rule S-2 bus reply on `2026-W51-agentteams-v177-h3-h4-addenda` with the new commit SHA (no merge/push to `main`, `master`, or `release/*`, no signed tags).
