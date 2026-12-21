---
type: plan
date: 2026-12-21
week: 2026-W52
topic: agentteams v1.7.5-rc.4 G5 multi-turn idle-thread runState wakeup
state: closed
outcome: "Implemented G5 with unit+E2E tests and 5/5 local-ci PASS."
supersedes:
---

# Plan: AgentTeams v1.7.5-rc.4 Multi-Turn Idle-Thread `runState` Wakeup (G5)

- **Date:** 2026-12-21 (`2026-W52`)
- **Branch:** `dev` (from `b54fcbcb`, target prerelease: `v1.7.5-rc.4`)
- **Source Request:** `infrastructure-management` message `20261221T161905Z-486d6e59f00f6` (`handoff_id: 2026-W51-agentteams-v175-auto-reception-wiring-fix`, Addendum §4 sha256 `5b99919c4315ce0caebba3e08a94bf92a56fbab3ae5c949b1e4d34ec842368ba`)

## Design

When a conversation registers in `active-threads.json` and completes Turn 1 (entering `RUN_STATE_IDLE`), `sweep_d2_d3_receiver()` previously returned `skipped_policy` for any Turn 2+ message on the same thread until `last_heartbeat` expired.

1. **G5 — `GetConversation` `runState` Check & Continuation Handoff**
   - *Severity:* High (prevents multi-turn cross-repo threads from stalling after Turn 1 completes).
   - *Breadth:* High (all multi-turn threads across the fleet).
   - *Cost:* Low (`agentteams/_coord_router.py`, `agentteams/_coord_receiver.py`, `agentteams/_coord_daemon_receiver.py`).
   - *Change:*
     - Add `query_conversation_run_state()` in `_coord_router.py` calling `ConversationService/GetConversation` on the freshest reachable `ls_address`.
     - In `rank_conversation_candidates()`, when `active-threads.json` has a fresh heartbeat AND a newer message (`arrival_ts > last_heartbeat` and `msg_id != initial_msg_id`) arrives, query `GetConversation`:
       - Skip (Score 1) if `runState` is `RUN_STATE_RUNNING` or `RUN_STATE_CANCELLING`.
       - Return Score 3 with `allow_thread_continuation=True` if `runState == "RUN_STATE_IDLE"` or HTTP 404.
     - Thread `allow_thread_continuation` through `_coord_daemon_receiver.sweep_d2_d3_receiver()`, `_coord_receiver.evaluate_d3_gates()`, `_coord_receiver._check_and_record_gate6()`, and `_coord_receiver.execute_operator_gated_handoff()` (bypassing Gate 6's same-thread duplicate guard only when prior conversation is confirmed `RUN_STATE_IDLE`/404 and message is newer, and updating `active-threads.json` with the new `conversation_id`, `initial_msg_id`, and `last_heartbeat`).

## Steps

1. Claim `20261221T161905Z-486d6e59f00f6`, close superseded `b442c7a867ecf`, and read Addendum §4.
2. Implement `query_conversation_run_state()` and G5 logic in `agentteams/_coord_router.py`.
3. Thread `allow_thread_continuation` and `active-threads.json` update through `agentteams/_coord_receiver.py` and `agentteams/_coord_daemon_receiver.py`.
4. Add unit + E2E tests for `RUN_STATE_RUNNING` skip, `RUN_STATE_IDLE` + newer `msg_id` continuation spawn (and `active-threads.json` update), and `RUN_STATE_IDLE` + same `initial_msg_id` skip; run targeted tests + clean-room `--local-ci`.
5. Commit and push `dev`, prep SSH-signed `v1.7.5-rc.4`, and reply on the bus.

## Acceptance

- `RUN_STATE_RUNNING` / `RUN_STATE_CANCELLING` skips cleanly without spawning.
- `RUN_STATE_IDLE` (or 404) + newer Gate-1-verified `msg_id` (`arrival_ts > last_heartbeat`, `msg_id != initial_msg_id`) spawns a continuation handoff and updates `active-threads.json` to the new `conversation_id` + `initial_msg_id` + `last_heartbeat`.
- `RUN_STATE_IDLE` + same `initial_msg_id` skips without re-spawning.
- All regression tests and 5/5 clean-room `--local-ci` gates pass.
