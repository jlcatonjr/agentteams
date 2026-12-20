---
type: plan
date: 2026-12-20
week: 2026-W51
topic: complete R1-R4 follow-up gaps from IM confirmation and regenerate example snapshots
state: closed
outcome: "Completed R1-R4 followup (Workflow 9/Retrospective Protocol 2 retirement, Goose/Codex isolation, macOS Seatbelt loopback egress proxy, coord_read_pointer origin check, 20 refreshed snapshots); 701 targeted tests + local-ci passed."
supersedes:
---

# Plan: R1–R4 Message-Agent Sandboxing Follow-Up (Workflows, Goose/Codex Isolation, Loopback Egress, Pointer Origin, Snapshots)

- **Week:** 2026-W51
- **Branch:** `feat/coord-sandboxing-r1-r4-followup` (from `dev` `587275a5`)
- **Correlation Thread:** `2026-W51-agentteams-coord-message-agent-sandboxing`

## Design

Address the five remaining gaps identified against `infrastructure-management`'s confirmation (`20261220T143851Z-a15205fb940cb`) and golden snapshot drift on `dev` (`587275a5`), ordered by net benefit (`severity × breadth / cost`):

1. **R1 Workflow & Golden Snapshot Parity (Severity: High, Breadth: All 6 surfaces + CI, Cost: Low, Net Benefit: Highest):**
   - Update `agentteams/templates/universal/orchestrator-workflows.reference.template.md` Workflow 9 step 3 (retire Protocol 2 direct cross-repo writes) and Post-Deliverable Retrospective step 6 (reassigned local append of `references/agentteams-remediation-log.csv` to `@orchestrator` / `@agent-updater`, with `@repo-liaison` read-only auditing/drafting).
   - Update `tests/test_post_deliverable_retrospective.py` to assert the read-only `@repo-liaison` Protocol 2/5 contract.
   - Regenerate `examples/*/expected/` golden snapshots via `scripts/regen_example_snapshots.py` so `tests/test_integration.py::test_snapshot_comparison` passes cleanly.
   - *Rationale:* Fixes failing snapshot/retrospective tests and keeps generated orchestrator workflows aligned with read-only `@repo-liaison`.
2. **R1 Goose & Codex Read-Only Enforcement (Severity: High, Breadth: Goose & Codex generated teams + Mode 2 workers, Cost: Low, Net Benefit: High):**
   - In `agentteams/frameworks/goose.py` and `agentteams/frameworks/goose_coordination.py`: explicitly strip `"developer"` and `"summon"` from `repo-liaison.yaml` even in legacy mode, exclude `"repo-liaison"` from `COORDINATION_AGENT_SLUGS` (local coordination writes belong to `@orchestrator`), and prevent legacy `sub_recipes` / `delegate` from inheriting `"developer"` on `repo-liaison`. Update `tests/test_goose_coordination_surface.py`.
   - In `agentteams/_coord_worker_sandbox.py`: configure Mode 2 `codex` preset (`_codex_cmd`) to disable MCP server inheritance (`-c mcp_servers={}`) and isolate `CODEX_HOME` inside `tmp_dir` so `codex exec --sandbox read-only` never loads `agentteams-coord` / `coord_enqueue` and always runs inside `build_worker_sandbox_argv`.
   - *Rationale:* Closes Goose legacy-mode / delegate tool widening and Codex MCP inheritance inside Mode 2 workers.
3. **R3 Supervisor-Owned Loopback Egress Proxy + `deny_network=True` (Severity: High, Breadth: macOS Seatbelt Mode 2 workers, Cost: Medium, Net Benefit: High):**
   - Add `worker_egress_proxy` context manager and `resolve_allowed_egress_hosts` in `agentteams/_coord_worker_sandbox.py`, reusing `agentteams/data/vulnscan_tools/egress_proxy.py` (restricting `CONNECT` to configured LLM API `host:port` endpoints only).
   - Wire `deny_network=True`, `allow_loopback_port=port`, and `HTTPS_PROXY`/`https_proxy` in `agentteams/_coord_fallback_runner.py` (`_run_worker`) and `agentteams/_coord_dispatch.py` (`dispatch_next`) on macOS (`sys.platform == "darwin"`), keeping Linux `bwrap` cleanly handled without breaking connectivity where `--unshare-net` has no host loopback bridge.
   - *Rationale:* Prevents arbitrary outbound exfiltration from inside macOS Seatbelt Mode 2 worker jails.
4. **R1 `coord_read_pointer` Origin Check (Severity: High, Breadth: Interactive `@repo-liaison`, Cost: Low, Net Benefit: High):**
   - Update `agentteams/mcp_servers/_coord_tools.py` (`_read_peer_pointer_impl` and `coord_read_pointer` schema) so that when `cfg.team_roots` is configured, the pointer's repo root must match a registered team root, and when `from_team` / `msg_id` is provided, it must match that `from` team's registered root (and claimed `cur/` envelope's `from` team).
   - *Rationale:* Prevents cross-peer pointer spoofing for interactive `@repo-liaison`.

## Steps

See `plans/2026-W51/coord-sandboxing-r1-r4-followup.steps.csv` for the ordered execution table.

## Acceptance

- `orchestrator-workflows.reference.template.md` retires Protocol 2 in Workflow 9 step 3 and reassigns Retrospective step 6 CSV append to `@orchestrator`/`@agent-updater`.
- `GooseAdapter` never grants `developer` or `agentteams_coordination` to `repo-liaison`, and `sub_recipes` / `delegate` cannot widen `repo-liaison` with `developer`.
- `_coord_worker_sandbox._codex_cmd` disables MCP inheritance and isolates `CODEX_HOME`.
- `_coord_fallback_runner._run_worker` and `_coord_dispatch.dispatch_next` enforce `deny_network=True` + supervisor loopback CONNECT egress proxy on macOS (`darwin`).
- `coord_read_pointer` enforces registered team-root and optional `from_team`/`msg_id` origin checks when `team_roots` is configured.
- `scripts/regen_example_snapshots.py --check` reports zero drift and `tests/test_integration.py`, `tests/test_post_deliverable_retrospective.py`, `tests/test_goose_coordination_surface.py`, `tests/test_mcp_coord.py`, `tests/test_coord_message_agent_sandboxing_r1_r4.py`, and `agentteams --local-ci` all pass.
