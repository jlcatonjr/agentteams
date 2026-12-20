# Plan: Reliable Zero-Latency Reception, Valid-Agent Routing & Dual-Option Safe Handoff (D1–D3C) for v1.7.4

- **Week:** 2026-W51
- **Branch:** `feat/coord-safe-reception-d1-d3c` (from `dev` `130ebf5a`, `1.7.4.dev0`)
- **Correlation Threads:** `2026-W51-agentteams-coord-safe-reception-and-routing`, `2026-W51-fleet-d1-d3-v174-cascade`
- **Pinned Spec:** `~/githubrepositories/infrastructureManagement/references/cross-orchestrator-requests/2026-W51-agentteams-coord-safe-reception-and-routing.md` (`sha256:1af1bb121f2a226c94c665d4cac2c17c41da865f07dd0a60aa88a91f613afc4d`)
- **Target Prerelease / Release:** `v1.7.4-rc.1` → `v1.7.4`

## Design

Implement the three-tier safe reception, routing, and dual-option handoff architecture (**D1–D3C**) while preserving Invariants **I-1**, **I-2**, **C-3**, **C-4**, and **C-5**:

1. **D1 + D2 Candidate Router & D3C Policy Resolver (`agentteams/_coord_router.py`)** — *Severity: High, Breadth: Fleet-wide, Cost: Low, Net Benefit: Highest.*
   - `resolve_receiver_policy()`: reads `coordination_protocol.receiver` (`mode2b_sandboxed_branch_worker`, `operator_gated_gui_handoff`, `default_handoff_mode`) and `write_policy` from `brief.json`. Enforces C-3 non-widening relative to host daemon policy, supports independent `false`/`false` kill switches (clean Mode 1 passive fallback), and auto-guards `write_policy == "orchestrator-only"` repos (like `baseAgent`) by refusing Mode 2B direct feature-branch writes.
   - `rank_conversation_candidates()`: checks `active-threads.json` fresh heartbeats (`< 300s`, Score 1 `routed-to-active-listener`) and `ListConversations(projectId=...)` (Score 2 `busy-repo-orchestrator`, Score 3 `no-suited-conversation`).
   - `verify_gate1_crypto_auth()`: unconditionally fail-closed Gate 1 requiring a registered `teams.json` peer + verified `ML-DSA-87` signature against `<keyring>/<sender>/sig-mldsa87.pub.key` OR a verified operator-signed management directive.
2. **D2 Receiver & D3 6-Gate `operator-gated-handoff` (`agentteams/_coord_receiver.py`)** — *Severity: Critical, Breadth: Fleet-wide, Cost: Medium, Net Benefit: Very High.*
   - Strict schema validation for Receiver JSON (`ack_metadata_only | handoff_new_conversation | defer_to_human`, closed `task_category` enum, `c4_injection_detected` bool).
   - Non-directive D2 Receiver runs with zero repo-file read tools (`--tools ""`) to eliminate repo-exfiltration oracles.
   - All 6 deterministic supervisor gates (`evaluate_d3_gates`): Gate 1 crypto auth, Gate 2 closed-enum policy + `c4_injection_detected == False`, Gate 3 verified `projectId` in `team-projects.json`, Gate 4 target-runtime confinement audit (refusing global `--multi-team` in `~/.gemini/config/mcp_config.json`, verifying `.agents/mcp_config.json` or `.claude/settings.json` `CLAUDE_COORD_DENY_RULES` + `.mcp.json`), Gate 5 regex-validated C-4-static prompt + atomic `handoff_pending` lease transfer bound to `spawned_conversation_id` with 120s TTL, and Gate 6 per-sender sliding-window rate limits + max 1 spawn per `(team, correlation_id)` + supervisor `lineage_depth <= max_auto_turns`.
3. **D3B Framework-Agnostic Mode 2B OS-Sandboxed Feature-Branch Worker (`agentteams/_coord_mode2b.py`)** — *Severity: High, Breadth: All 6 providers, Cost: Medium, Net Benefit: High.*
   - Wraps any allowlisted provider CLI (`auto | claude | codex | goose | grok | copilot | wasm`) in `_sandbox_profiles` Seatbelt / `bwrap` confinement with writes restricted strictly to a fresh feature-branch worktree (`<team_root>/.agentteams/worktrees/coord-<msg_id>` on branch `coord/<msg_id>`) + ephemeral `$TMPDIR`, total OS deny on keys/bus/credentials/siblings/trust roots, loopback egress proxy, scrubbed env, and post-run trust-root diff verification.
4. **Daemon CLI, Launchd Plist & Brief Schema Integration (`coord_daemon.py`, `_coord_runtime.py`, `project-description.schema.json`)** — *Severity: Medium, Breadth: Host + Briefs, Cost: Low, Net Benefit: High.*
   - Add `--receiver-mode {off,readonly-only,operator-gated-handoff}` (default `readonly-only`), `--receiver-grace-seconds` (default `10.0`), and `--worker-provider {auto,claude,codex,goose,grok,copilot,wasm}` to `coord_daemon.py` and `generate_launchd_plist()`.

## Steps

See `plans/2026-W51/coord-safe-reception-d1-d3c.steps.csv`.

## Acceptance

- All 8 required integration scenarios (a–h) plus D3B framework-agnostic worktree confinement + D3C `false`/`false` kill switches and `write_policy == "orchestrator-only"` guard pass in `tests/test_coord_safe_reception_d1_d3c.py`.
- All new modules stay under CH-07's 1,000-line ceiling and pass `test_code_hygiene.py`.
- Integrity manifest, API impact review, `api-cli-index.json`, and clean-room `agentteams --local-ci` (5/5) pass.
- Merged to `dev`, pushed to `origin/dev`, `v1.7.4-rc.1` prerelease prepared, and `infrastructure-management` notified on `2026-W51-fleet-d1-d3-v174-cascade`.
