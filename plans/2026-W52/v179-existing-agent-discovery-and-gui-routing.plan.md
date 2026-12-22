---
type: plan
date: 2026-12-22
week: 2026-W52
topic: v179 existing agent discovery and gui routing r1 r4
state: closed
outcome: Implemented R1-R4 existing-agent discovery, multi-LS GUI routing, coord_list_sessions, and Mode 2B pointer verification on feat/v179-existing-agent-discovery-and-gui-routing (1.7.9.dev0).
supersedes:
---

# Plan: `agentteams v1.7.9` — Existing-Agent Discovery, Multi-LS GUI Routing & Supervisor Pointer Verification (`R1`–`R4`)

- **Branch:** `feat/v179-existing-agent-discovery-and-gui-routing` (off `dev` `312196b9`, `1.7.9.dev0`)
- **Correlation Thread:** `2026-W51-agentteams-v179-existing-agent-discovery-and-gui-routing`
- **Inbound Spec:** `~/githubrepositories/infrastructureManagement/references/cross-orchestrator-requests/2026-W51-agentteams-v179-existing-agent-discovery-and-gui-routing.md` (`sha256: 75fe5b2229f9955dcf829e5f1a99a179f0e06a75c295f2050dfd8742b83bde7e`)
- **Mode 2B Review Baseline:** `20261222T183305Z-0e4b2016c3540`

## Participant Sessions

| Team | Agent | Session / Instance ID | Role / Notes |
|---|---|---|---|
| `infrastructure-management` | `orchestrator` | `a28ac0e8-3615-4dd4-961a-d2cca4604b0e` | Requesting orchestrator (`20261222T183158Z-eb6aa094de911`) |
| `agentteams` | `orchestrator` | `6288224e-ee73-475a-a200-fe3db2d6cc51` | Implementing orchestrator (`feat/v179-existing-agent-discovery-and-gui-routing`) |

## Design

Implement `R1`–`R4` in descending expected net benefit (subject to `depends_on`), preserving **C-3**, **C-4**, **C-5**, **Rule S-1**, **Rule S-2**, and **Rule S-8**:

1. **R1 — Respect `selected_mode == "operator_gated_gui_handoff"` for `orchestrator-only` Repos (`agentteams/_coord_daemon_receiver.py`, `_coord_router.py`, `_coord_receiver.py`)** — `S=5, B=5, C=2 (cost=2), p=1.0, net_benefit=23 (do-now)`
   - *S=5 rationale:* Fixes live M2 hijacking where `orchestrator-only` repos (`baseAgent`, `agentteams`) with verified `project_id` and `selected_mode == "operator_gated_gui_handoff"` were diverted into headless read-only Mode 2B instead of visible Antigravity GUI conversations.
   - *B=5 rationale:* Governs inbound GUI handoff routing across every `orchestrator-only` repository on `com.agentteams.coord-daemon`.
   - *C=2 rationale:* Compute `gui_selected` when `receiver_mode == "operator-gated-handoff"`, `policy["operator_gated_gui_handoff"] is True`, `policy["selected_mode"] == "operator_gated_gui_handoff"`, and Gate 3 resolves a verified `project_id`; preserve C-3 non-widening (`brief.json` may only narrow); assert `write_policy == "orchestrator-only"` unconditionally locks `execution_mode == permissionMode == "plan-only"` even when `rostered_manager=True`; narrow fail-closed fallback to read-only Mode 2B strictly to missing `project_id` or all LS endpoints failing with `http_status == 0` (Gate 1/2/4/5/6 failures stay `gate_failed` with zero fallback).

2. **R2 — Multi-LS Discovery, `score == 2` Deferral, Persistent Loop-Breaker & Serialization (`agentteams/_coord_router.py`, `_coord_daemon_receiver.py`, `_coord_receiver.py`)** — `S=5, B=5, C=2 (cost=2), p=1.0, net_benefit=23 (do-now)`
   - *S=5 rationale:* Eliminates duplicate conversation spawns across multi-window Antigravity LS ports and prevents infinite re-spawn loops when handoffs go unclaimed.
   - *B=5 rationale:* Applies to all candidate ranking, busy-orchestrator deferral, and `CreateConversation` spawns in `coord_daemon`.
   - *C=2 rationale:* Iterate `ListConversations`, `GetConversation`, and `CreateConversation` across all deduplicated `[resolved_ls] + endpoints` filtered strictly by `projectId == verified_project_id` and `annotations.archived != True`; handle `ranked["score"] == 2` (`defer-busy-orchestrator`, `retry_after_seconds=30`) in `sweep_d2_d3_receiver()`; add persistent `<bus>/<team>/handoff-attempts.json` (`0o600`, `replace_no_follow`, `MAX_HANDOFF_ATTEMPTS = 3`, backoff `(120, 300, 900)`, 7-day pruning, surviving `reap_expired_handoffs`, emitting one idempotent timeout notice at cap without head-of-line blocking); serialize active `handoff_pending` by `project_id` as well as `thread_key`; require non-empty `corr_id` and tag `CreateConversation` with `["role:orchestrator", f"thread:{corr_id}"]`.

3. **R4 — Fail-Closed Supervisor-Brokered Pointer Verification for Mode 2B Fallback (`agentteams/_coord_mode2b_supervisor.py`, `_coord_mode2b.py`, `mcp_servers/_coord_tools.py`)** — `S=4, B=4, C=2 (cost=2), p=1.0, net_benefit=14 (do-now)`
   - *S=4 rationale:* Enables headless Mode 2B workers (which lack MCP and cross-repo reads under Invariant I-2) to receive SHA-256-verified cross-repo specs fail-closed while blocking tampered, oversized, binary, symlinked, or secret-bearing artifacts.
   - *B=4 rationale:* Shared hardened helper secures both `coord_read_pointer` and Mode 2B supervisor fallback across the fleet.
   - *C=2 rationale:* Extract shared `O_NOFOLLOW` `dir_fd` pointer reader enforcing `~/`-relative paths, `teams.json` canonical peer root containment, allowlisted handoff subdirs + explicit `.git/`/`.env*`/key-file denylist, single-read `O_NOFOLLOW` (zero TOCTOU), NUL/UTF-8 check, `64 KiB` per-file / `128 KiB` total / `max_artifacts = 4` caps, Rule S-1 secret scan, and `hmac.compare_digest` SHA-256 check; on any violation do not spawn worker and emit sanitized `status=blocked` reply with zero host paths; deliver verified content inside `[C-4 INERT POINTER ARTIFACT — Tier 6]` fences.

4. **R3 — Hardened `active-sessions.json` Heartbeat, `coord_list_sessions` MCP Tool & Plan Participant-ID Block (`agentteams/_coord_identity.py`, `_coord_stale_watchdog.py`, `_coord_runtime.py`, `mcp_servers/_coord_tools.py`, `mcp_servers/coord.py`, templates)** — `S=4, B=4, C=2 (cost=2), p=1.0, net_benefit=14 (do-now)`
   - *S=4 rationale:* Removes absolute `workspace_root` OPSEC leakage from `active-sessions.json` and gives orchestrators live read-only peer session discovery (`coord_list_sessions`) without exposing host paths, ports, or tokens.
   - *B=4 rationale:* Spans MCP startup/tool heartbeats, `hook-check`, stale-session watchdog, `coord-read`, and plan/handoff templates.
   - *C=2 rationale:* Implement `upsert_active_session` (with backward-compatible `record_provider_session` wrapper dropping `workspace_root`) writing closed allowlist fields (`conversation_id`, `instance_id`, `team`, `agent`, `provider`, `run_state`, `routable_gui`, `last_activity_ts`, optional `role`) via `replace_no_follow` (`0o600`), `O_NOFOLLOW` `64 KiB` read cap, `^[A-Za-z0-9._:-]{1,128}$` ID validation, max `32` entries/team, `>24h` pruning, and MCP startup refresh; add read-only `coord_list_sessions` MCP tool validating optional `team` strictly against `teams.json` slugs and projecting only allowlisted fields + `content_authority: "tier-6-inert"`; document optional `## Participant Sessions` table in cross-repo plan/handoff templates.

5. **Verification — Unit/Regression Matrix, API Docs Sync, `5/5 --local-ci`, Work Summary & Bus Reply** — `S=4, B=5, C=2 (cost=2), p=1.0, net_benefit=18 (do-now), depends_on=[1,2,3,4]`
   - *S=4 rationale:* Confirms full Mode 2B review test matrix, existing regression suites, API/CLI docs parity, and clean-room `5/5 --local-ci` before notifying `infrastructure-management`.
   - *B=5 rationale:* Covers the entire repository test and CI gate matrix.
   - *C=2 rationale:* Add `tests/test_coord_v179_discovery_and_gui_routing.py`, update impacted existing tests/docs, commit on `feat/v179-existing-agent-discovery-and-gui-routing`, pass `agentteams --local-ci` (5/5), update daily work summary, hold merge into `dev`/`main`, and send signed Rule S-2 bus reply.

## Steps

See `plans/2026-W52/v179-existing-agent-discovery-and-gui-routing.steps.csv`.

## Acceptance

- All unit and regression tests in `tests/test_coord_v179_discovery_and_gui_routing.py` and existing `tests/test_coord*.py` / `tests/test_mcp*.py` suites pass.
- `python -m agentteams.plan_header --check` passes on `plans/2026-W52/v179-existing-agent-discovery-and-gui-routing.plan.md`.
- `agentteams --local-ci` passes 5/5 on clean `feat/v179-existing-agent-discovery-and-gui-routing` (`1.7.9.dev0`).
- Merge into `dev`/`main` and `v1.7.9` tagging are held for live operator approval, and `infrastructure-management` receives a signed Rule S-2 bus reply on `correlation_id: 2026-W51-agentteams-v179-existing-agent-discovery-and-gui-routing` with branch SHA and test counts.
