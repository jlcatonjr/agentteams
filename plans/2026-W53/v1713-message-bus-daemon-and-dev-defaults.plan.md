---
type: plan
date: 2026-12-29
week: 2026-W53
topic: v1.7.13 automated message bus daemon stability and dev defaults
state: open
outcome:
supersedes:
---

# Plan: `agentteams v1.7.13` — Automated Message Bus Daemon Stability & IDE Development-Environment Defaults

- **Branch:** `fix/v1.7.13-coord-daemon-and-dev-defaults` (off `origin/main` `229dcf46`, `v1.7.12`)
- **Worktree:** `agentteams-wt/release-1.7.13`
- **Correlation Thread:** `2026-W53-agentteams-message-bus-dev-defaults-and-daemon-fix`
- **Release Target:** `v1.7.13` (additive patch on `1.7.xx`; no `v1.8.0` bump)
- **Additional Operator-Directed Scope:** Integrated `origin/feat/x-discourse-templates` (`3c19001c`, `119f1a55`, `b266a8c7` — Phase 1 static confined X-discourse worker + 4 domain templates) into `v1.7.13` per live operator instruction.

## Design

Addresses the verified `v1.7.12` automated cross-orchestrator messaging defects across IDE development environments while incorporating all four `@security` refinements and preserving every C-3 / C-4 / C-5 / Rule S-1 / Rule S-8 / `orchestrator-only` invariant.

### Explicitly Out of Scope
- Do NOT auto-provision unenrolled repos on `--update --merge` (keep `skipped-unenrolled-update` + diagnostic).
- Do NOT change `coordination_protocol.queue_mode` default from `bilateral` to `maildir` (keep `recommended="maildir"`).
- Do NOT auto-write `team-projects.json` from repo-controlled hooks.
- Do NOT alter `agentteams.message_bus.SIMULATION` / `BusFeatures` isolation.

### Prioritized Implementation Items (Net-Benefit Ordered)

1. **A1 — Daemon & router `HTTPException` resilience (`agentteams/coord_daemon.py`, `agentteams/_coord_router.py`)** — `S=5, B=5, C=1, p=1.0, net_benefit=24 (do-now)`
   - *S=5 rationale:* Unhandled `http.client.BadStatusLine` / `IncompleteRead` crashes `com.agentteams.coord-daemon` in a continuous `KeepAlive` loop and bloats `coord-daemon.err.log`.
   - *B=5 rationale:* Breaks automated bus delivery across all registered teams on the host.
   - *C=1 rationale:* Add `http.client.HTTPException` to exception tuples in `_default_http_post`, `query_conversation_run_state`, and `rank_conversation_candidates`, plus a top-level poll-tick exception guard in `coord_daemon.main`.
2. **A2 — Connect-RPC health probe (`agentteams/_coord_runtime.py`)** — `S=5, B=5, C=1, p=1.0, net_benefit=24 (do-now)`
   - *S=5 rationale:* Raw TCP connect admits non-HTTP `agy --hub` ports that trigger `BadStatusLine` on RPC calls.
   - *B=5 rationale:* Affects every multi-window Antigravity endpoint resolution across the fleet.
   - *C=1 rationale:* Switch `list_wakeup_endpoint_candidates` and `resolve_wakeup_endpoint` from `_is_tcp_endpoint_reachable` to `probe_antigravity_ls_health` using each endpoint's own paired token.
3. **A3 — Per-port `0600` CSRF pairing & log redaction (`agentteams/_coord_runtime.py`, `agentteams/_coord_launchd.py`)** — `S=5, B=4, C=2, p=1.0, net_benefit=18 (do-now)`
   - *S=5 rationale:* Fixes both multi-window HTTP 401 failures and cross-port CSRF token leakage.
   - *B=4 rationale:* Affects all multi-window Antigravity sessions and daemon error logs.
   - *C=2 rationale:* Remove the global `env_csrf` fallback at `_coord_runtime.py:661` (fail closed with `""`), persist per-port `{ls_address: token}` in `0600` `O_NOFOLLOW` `.agy-runtime.json` written only by the trusted Antigravity hook, and harden `_SECRET_REDACT_RE` to redact the CSRF header and value.
4. **A4 — Gate-1/Gate-2 log backoff (`agentteams/coord_daemon.py`)** — `S=4, B=5, C=1, p=1.0, net_benefit=19 (do-now)`
   - *S=4 rationale:* Eliminates unbounded 5-second log spam from unsigned envelopes remaining in `new/`.
   - *B=5 rationale:* Protects host disk and daemon log readability across all teams.
   - *C=1 rationale:* Route Gate-1 and Gate-2 failures through `error_backoff` keyed on `(team, msg_id, gate)` — log once on first occurrence, then at most once per hour.
5. **B1 — Reachability-gated Antigravity GUI handoff vs Mode 2B fallback (`agentteams/_coord_daemon_receiver.py`, `agentteams/_coord_router.py`)** — `S=4, B=5, C=2, p=1.0, net_benefit=18 (do-now)`
   - *S=4 rationale:* Restores visible Antigravity GUI handoff when healthy while eliminating headless `claude -p` failure spam on non-directive peer messages.
   - *B=5 rationale:* Governs default routing for all 39 registered repositories.
   - *C=2 rationale:* Gate GUI handoff on `probe_antigravity_ls_health` (with paired token) AND bound `project_id`, preserve host-flag dominance (`readonly-only`/`passive`/`off`), repo opt-outs, and `write_policy == "orchestrator-only"`, and keep non-directive peer messages passive in `new/` when GUI handoff is unavailable.
6. **B2 — Encryption default precedence (`agentteams/cli/coord_provision.py`, `agentteams/feature_catalog.py`)** — `S=3, B=4, C=1, p=1.0, net_benefit=11 (do-now)`
   - *S=3 rationale:* Resolves drift between `coord_receiver.encryption_mode` and legacy `coordination_protocol.encryption.mode`.
   - *B=4 rationale:* Applies to all newly generated and updated team briefs.
   - *C=1 rationale:* Resolve `coord_receiver.encryption_mode -> coordination_protocol.encryption.mode -> "optional"` and update the catalog default for `coordination_protocol.encryption.mode` to `"optional"`.
7. **C1 — `.vscode/mcp.json` provisioning & Gate-4 confinement (`agentteams/cli/enable_coord.py`, `agentteams/_coord_receiver.py`)** — `S=4, B=5, C=2, p=1.0, net_benefit=18 (do-now)`
   - *S=4 rationale:* Enables native VS Code Copilot MCP access to `agentteams-coord` with strict team pinning and Rule S-8 portability.
   - *B=5 rationale:* Provisions all VS Code workspaces across the fleet.
   - *C=2 rationale:* Merge VS Code native `"servers"` + `"type": "stdio"` entry (`agentteams-coord-<team_id>`, `"command": "agentteams"`, `--project "${workspaceFolder}"`, `AGENTTEAMS_COORD_ALLOW_POINTERS=1`, never `--multi-team`) without overwriting unrelated servers, extend Gate-4 in `_coord_receiver.py` to cover `.vscode/mcp.json`, and verify `python -m agentteams.scan`.

## Steps

See `plans/2026-W53/v1713-message-bus-daemon-and-dev-defaults.steps.csv` for the step-by-step execution table.

1. Implement A1, A2, A3, and A4 across `coord_daemon.py`, `_coord_router.py`, `_coord_runtime.py`, and `_coord_launchd.py`.
2. Implement B1 and B2 across `_coord_daemon_receiver.py`, `_coord_router.py`, `cli/coord_provision.py`, and `feature_catalog.py`.
3. Implement C1 across `cli/enable_coord.py` and `_coord_receiver.py`.
4. Add comprehensive regression tests covering A1–A4, B1–B2, and C1, and bump release metadata/changelog to `1.7.13`.
5. Run governance audits (`@security`, `@code-hygiene`, `@adversarial`, `@conflict-auditor`), full `pytest` suite, `python -m agentteams.scan`, and `--local-ci`.
6. Open PR, wait for green GitHub CI, and prepare the operator-run merge, SSH-signed `v1.7.13` tag, and host `pipx` upgrade handoff.

## Acceptance

- `BadStatusLine` / `IncompleteRead` / `RemoteDisconnected` in `_default_http_post`, `query_conversation_run_state`, and `rank_conversation_candidates` return `(0, ...)` / `(0, "")`, and `coord_daemon.main` survives unexpected poll-tick exceptions without crash-looping.
- Non-HTTP TCP ports are filtered out by `probe_antigravity_ls_health` in `list_wakeup_endpoint_candidates` and `resolve_wakeup_endpoint`.
- Secondary window ports without paired tokens receive `""` (never global `ANTIGRAVITY_CSRF_TOKEN`), per-port tokens persist in `0600` `O_NOFOLLOW` `.agy-runtime.json`, and `_SECRET_REDACT_RE` redacts CSRF header names and values.
- 100 consecutive Gate-1/Gate-2 failures for the same `(team, msg_id, gate)` log once per hour.
- Reachability-gated routing selects Antigravity GUI handoff only when `probe_antigravity_ls_health` passes with paired token AND `project_id` is bound, preserves host flags (`readonly-only`/`passive`/`off`), repo opt-outs, and `write_policy == "orchestrator-only"`, and leaves non-directive peer messages passive in `new/` when GUI handoff is unavailable.
- Encryption default precedence is `coord_receiver.encryption_mode -> coordination_protocol.encryption.mode -> "optional"`, and catalog default is `"optional"`.
- `enable_coord` merges `.vscode/mcp.json` cleanly (`servers`, `type: stdio`, `agentteams-coord-<team_id>`, portable `command: agentteams`, `--project "${workspaceFolder}"`, `AGENTTEAMS_COORD_ALLOW_POINTERS=1`, no `--multi-team`), Gate-4 covers `.vscode/mcp.json`, and `python -m agentteams.scan` passes.
- Full test suite, `--local-ci`, and GitHub CI are green on the `v1.7.13` PR.
