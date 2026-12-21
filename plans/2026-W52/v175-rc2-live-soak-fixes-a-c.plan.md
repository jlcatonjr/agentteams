---
type: plan
date: 2026-12-21
week: 2026-W52
topic: agentteams v1.7.5-rc.2 live-soak fixes A B C
state: closed
outcome: Implemented live-soak fixes A, B, C with regression tests and 5/5 local-ci PASS.
supersedes:
---

# Plan: AgentTeams v1.7.5-rc.2 Live-Soak Fixes (A, B, C)

- **Date:** 2026-12-21 (`2026-W52`)
- **Branch:** `dev` (from `79847dcf`, target prerelease: `v1.7.5-rc.2`)
- **Source Request:** `infrastructure-management` message `20261221T153215Z-77fdb277ae442` (`handoff_id: 2026-W51-agentteams-v175-auto-reception-wiring-fix`)

## Design

Live host soak of `v1.7.5-rc.1` (`79847dcf`) confirmed F1–F3 and all 6 D3 gates pass, and identified three live-environment bugs preventing `CreateConversation` from spawning cleanly. Items are prioritized by expected net benefit:

1. **Fix A — Freshest Reachable `ls_address` Endpoint Resolution & Session Refresh**
   - *Severity:* High (stale pre-reload port causes `http_status=0` connection refused on `CreateConversation`).
   - *Breadth:* High (every team using Antigravity `operator-gated-handoff`).
   - *Cost:* Low (`agentteams/_coord_runtime.py`, `agentteams/_coord_daemon_receiver.py`, `agentteams/coord.py`, `agentteams/mcp_servers/coord.py`).
   - *Change:*
     - Add `list_wakeup_endpoint_candidates()` and `_is_tcp_endpoint_reachable()` in `_coord_runtime.py` to collect candidate endpoints from explicit args, `ANTIGRAVITY_LS_ADDRESS`, `.agy-runtime.json`, and all `<bus_dir>/*/active-session.json` sorted by freshness/mtime descending, preferring the freshest TCP-reachable endpoint (falling back to freshest candidate when none are reachable, preserving mocked-HTTP test behavior).
     - In `_coord_daemon_receiver.sweep_d2_d3_receiver()`, if `execute_operator_gated_handoff()` fails with `http_status == 0`, retry the next freshest candidate endpoint before returning `handoff-error`.
     - Refresh `<bus_dir>/<team>/active-session.json` (in addition to `.agy-runtime.json`) from `coord.py` `hook-check` and `mcp_servers/coord.py` `_sync_runtime()` whenever `ANTIGRAVITY_LS_ADDRESS` / `ANTIGRAVITY_CONVERSATION_ID` is present.
2. **Fix B — Eliminate Head-of-Line Blocking in `<team>/new/`**
   - *Severity:* High (pre-v1.7.5 unsigned envelopes failing Gate 1 block newer ML-DSA-87-signed messages behind them).
   - *Breadth:* High (all teams with legacy unsigned envelopes in `new/`).
   - *Cost:* Low (`agentteams/coord_daemon.py`).
   - *Change:* In `poll_once()`'s receiver sweep (`receiver_mode != "off"`), iterate over all eligible envelopes in `new/` rather than stopping at `candidates[0]`, continuing past Gate-1 failures and skipped/already-staged envelopes until a valid signed message spawns (or all candidates are evaluated).
3. **Fix C — Surface Exact Connection/HTTP Error in `handoff-error`**
   - *Severity:* Medium (improves live-host diagnosability in `coord-daemon.err.log`).
   - *Breadth:* Medium (all `operator-gated-handoff` error paths).
   - *Cost:* Low (`agentteams/_coord_receiver.py`).
   - *Change:* Include `error` (`resp.get("error")`) and `ls_address` in `execute_operator_gated_handoff()`'s `handoff-error` return dict.

## Steps

1. Claim `20261221T153215Z-77fdb277ae442`, close superseded `20261221T153038Z-ee2962e545e09`, and inspect live-soak code paths.
2. Implement Fix A in `agentteams/_coord_runtime.py`, `agentteams/_coord_daemon_receiver.py`, `agentteams/coord.py`, and `agentteams/mcp_servers/coord.py`.
3. Implement Fix B in `agentteams/coord_daemon.py`.
4. Implement Fix C in `agentteams/_coord_receiver.py`.
5. Add regression tests for A, B, and C in `tests/test_coord_v175_f1_f3.py` and run targeted tests + clean-room `--local-ci`.
6. Commit and push `dev`, prep SSH-signed `v1.7.5-rc.2`, and reply on the bus.

## Acceptance

- `resolve_wakeup_endpoint()` scans `<bus_dir>/*/active-session.json` + `.agy-runtime.json` sorted by freshness descending, skips unreachable/dead TCP ports in favor of reachable ones, and `sweep_d2_d3_receiver()` retries the next freshest endpoint on `http_status == 0`.
- An old unsigned message in `<team>/new/` failing Gate 1 never blocks a newer ML-DSA-87-signed message behind it from spawning.
- `execute_operator_gated_handoff()` includes `error` from `resp.get("error")` in `handoff-error` results.
- All regression tests and 5/5 clean-room `--local-ci` gates pass.
