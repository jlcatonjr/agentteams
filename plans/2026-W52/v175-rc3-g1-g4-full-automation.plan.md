---
type: plan
date: 2026-12-21
week: 2026-W52
topic: agentteams v1.7.5-rc.3 full-automation fixes G1 G2 G3 G4
state: closed
outcome: Implemented G1-G4 with regression tests and 5/5 local-ci PASS.
supersedes:
---

# Plan: AgentTeams v1.7.5-rc.3 Full-Automation Fixes (G1–G4)

- **Date:** 2026-12-21 (`2026-W52`)
- **Branch:** `dev` (from `a2b91d55`, target prerelease: `v1.7.5-rc.3`)
- **Source Request:** `infrastructure-management` message `20261221T155653Z-103bf1ce00462` (`handoff_id: 2026-W51-agentteams-v175-auto-reception-wiring-fix`, addendum sha256 `63b46142a71e5c163f366d17d3b0a95f4ae60c1155d5c873314ed57e1f4157f9`)

## Design

Live host soak of `v1.7.5-rc.2` (`a2b91d55`) passed 100% and operator ruling approved folding G1–G4 into `v1.7.5-rc.3` → signed `v1.7.5` as one combined release. Items are prioritized by expected net benefit:

1. **G1 — Gate 6 Per-`(sender, recipient)` Rate-Limit Scoping & No Double-Charging**
   - *Severity:* High (global 6/hr cap locked out fleet recipients after a single broadcast).
   - *Breadth:* High (all multi-repo broadcasts).
   - *Cost:* Low (`agentteams/_coord_receiver.py`).
   - *Change:* Scope Gate 6's `max_per_hour` (default 6) per `(sender, recipient)` pair, add a higher global safety ceiling (`24/hour`, or `36/hour` when `sender` is on `authorized-managers.txt`), and track `charged_msg_ids` so expired/retried `handoff_pending` entries for the same `msg_id` are never double-charged.
2. **G2 — Per-`(team, thread)` Coalescing & CLI `coord inbox` Maildir Parity**
   - *Severity:* High (prevents duplicate conversation tabs per broadcast and fixes empty CLI `coord inbox --team <t>`).
   - *Breadth:* High (all teams using `coord_daemon` and CLI `coord inbox`).
   - *Cost:* Low (`agentteams/_coord_receiver.py`, `agentteams/_coord_daemon_receiver.py`, `agentteams/coord_daemon.py`, `agentteams/coord.py`).
   - *Change:* Store `thread_key` in `handoff_pending` entries, coalesce pending messages sharing `(team, thread_key)` so no duplicate tab spawns while an active `handoff_pending` or `active-threads.json` conversation owns `(team, thread_key)`, and default `--bus-dir` to `~/.agentteams/bus` in CLI `coord inbox --team <team>`.
3. **G3 — Zero-Touch Gate 3 (`team-projects.json`) & Gate 4 (`.agents/mcp_config.json`) Onboarding**
   - *Severity:* Medium-High (eliminates manual per-repo onboarding friction for Gate 3 and Gate 4).
   - *Breadth:* High (entire fleet on Antigravity hosts).
   - *Cost:* Low (`agentteams/_coord_runtime.py`, `agentteams/coord.py`, `agentteams/coord_agy_hook.py`, `agentteams/mcp_servers/coord.py`, `agentteams/cli/enable_coord.py`).
   - *Change:* Add `upsert_verified_team_project()` to atomically write `0o600` `{team: {project_id, workspace_root}}` to `~/.agentteams/team-projects.json` when `ANTIGRAVITY_PROJECT_ID` is valid and `workspace_root` matches `teams.json[team]`; wire into `coord hook-check`, `coord_agy_hook`, and MCP `_sync_runtime()`. Update `_emit_antigravity_mcp_config()` to auto-create `.agents/` and emit pinned single-team `.agents/mcp_config.json` on Antigravity hosts unless `no_antigravity=True`.
4. **G4 — Dual Autonomous Execution Path (Mode 2B + Rostered-Manager `ML-DSA-87` Feature-Branch Auto-Execution)**
   - *Severity:* High (enables safe unattended feature-branch execution for rostered managers while keeping non-rostered peers `plan-only` and preserving trust-root / `main` / `orchestrator-only` boundaries).
   - *Breadth:* High (all managed repos).
   - *Cost:* Medium (`agentteams/_coord_receiver.py`).
   - *Change:* Add `is_rostered_manager()` (fail-closed against `authorized-managers.txt`). When Gate 1 authenticates a detached `ML-DSA-87` signature AND `sender` is on `authorized-managers.txt` AND `write_policy != "orchestrator-only"`, set `execution_mode = "feature-branch"` (`permissionMode="default"`) with a C-4-static prompt authorizing non-destructive feature-branch work + bus replies while forbidding `main`/`master`/`release/*` writes, tag signing, trust-root edits, and C-5 destructive/cross-repo actions. Non-rostered peers and `orchestrator-only` repos stay `plan-only`.

## Steps

1. Claim `20261221T155653Z-103bf1ce00462`, close superseded `20261221T154514Z-db5a733462caa`, and read updated G1–G4 addendum spec.
2. Implement G1 and G4 in `agentteams/_coord_receiver.py`.
3. Implement G2 in `agentteams/_coord_daemon_receiver.py`, `agentteams/coord_daemon.py`, and `agentteams/coord.py`.
4. Implement G3 in `agentteams/_coord_runtime.py`, `agentteams/coord.py`, `agentteams/coord_agy_hook.py`, `agentteams/mcp_servers/coord.py`, and `agentteams/cli/enable_coord.py`.
5. Add comprehensive unit + E2E tests for G1–G4, update `tests/test_enable_coord_antigravity.py`, and run targeted tests + clean-room `--local-ci`.
6. Commit and push `dev`, prep SSH-signed `v1.7.5-rc.3`, and reply on the bus.

## Acceptance

- Gate 6 scopes `max_per_hour` (default 6) per `(sender, recipient)` pair with higher global ceiling (`24/hr`, `36/hr` for rostered managers) and never double-charges retried `msg_id`s.
- Duplicate pending messages on the same `(team, thread_key)` coalesce into a single handoff; `python -m agentteams.coord inbox --team <team>` lists Maildir `new/` messages by default.
- `coord hook-check` / MCP `_sync_runtime` auto-upsert verified `(team -> project_id, workspace_root)` into `~/.agentteams/team-projects.json`; `--enable-coord` auto-creates `.agents/mcp_config.json` on Antigravity hosts unless `--no-antigravity` is passed.
- Rostered-manager `ML-DSA-87` handoffs on non-`orchestrator-only` repos use `execution_mode="feature-branch"` with strict C-4-static boundaries; non-rostered peers and `orchestrator-only` repos stay `plan-only`.
- All G1–G4 tests and 5/5 clean-room `--local-ci` gates pass.
