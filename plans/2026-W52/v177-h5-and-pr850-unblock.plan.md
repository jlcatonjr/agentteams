---
type: plan
date: 2026-12-21
week: 2026-W52
topic: v177 h5 mode2b supervisor and pr850 unblock
state: closed
outcome: Migrated .agents/mcp_config.json via --enable-coord, unblocked PR #850 against origin/dev (384b2312, CLEAN + green changelog), and implemented H5 supervisor-brokered Mode 2B execution, flock lease deduplication, and CWE-918 loopback CONNECT proxy confinement on feat/v177-default-coord-and-onramp.
supersedes:
---
# Plan: Unblock PR #850, Migrate MCP Config, and Implement H5 Mode 2B Supervisor-Brokered Execution

## Design

Address the urgent cross-orchestrator handoff (`20261221T201450Z-5e9a6aa171cd8`) from `infrastructure-management` and operator instructions in three prioritized tracks (rated per `references/net-benefit-prioritization.reference.md`):

1. **Item 1 — Migrate `.agents/mcp_config.json` via `agentteams --enable-coord`**
   - Severity: Medium (2), Breadth: Low (1), Cost: Low (1) — immediate unblocker for native Antigravity MCP coordination (`agentteams-coord-agentteams`).
   - Run `agentteams --enable-coord` in the repository root and verify `.agents/mcp_config.json` uses the namespaced key `"agentteams-coord-agentteams"`.

2. **Item 2 — Unblock PR #850 (`feat/v176-sync-explorer-bus-tab` -> `dev`)**
   - Severity: High (3), Breadth: Medium (2), Cost: Low (1) — PR #850 is blocked by a failed `changelog` CI check and 4 merge conflicts against `origin/dev` (`9ec39e17`).
   - In an isolated git worktree on `feat/v176-sync-explorer-bus-tab`, merge `origin/dev`, regenerate the 4 derived files (`agentteams.1`, `docs_src/landing/api-cli-index.json`, `references/architecture-graph.md`, `references/architecture-modules.svg`), add the `[Unreleased]` entry to `CHANGELOG.md`, run `agentteams --local-ci`, commit, push, and remove the temporary worktree.

3. **Item 3 — Implement H5 (`H5a`/`H5b`/`H5c`) Supervisor-Brokered Mode 2B Execution & Loopback `CONNECT` Proxy (`feat/v177-default-coord-and-onramp`)**
   - Severity: Critical (4), Breadth: High (3), Cost: Medium (2) — stops the live 31-process Mode 2B spawn storm on `v1.7.7-rc.1` and enables real headless `readonly-proposal` and directive-authorized writable Mode 2B execution without violating Invariant I-2, C-4, C-5, CWE-377, or CWE-918.
   - Add `agentteams/_coord_mode2b_supervisor.py` (reusing the proven `_coord_fallback_runner.py` supervisor-brokered pattern) and wire `_coord_daemon_receiver.py`, `_coord_mode2b.py`, and `_coord_worker_sandbox.py`:
     - **H5a + H5b:** Acquire non-blocking per-team and global `flock` concurrency locks before `claim`, atomically claim `msg_id` (`new/` -> `cur/`) with lease `WORKER_TIMEOUT_SECONDS + 120`, decrypt in the trusted supervisor outside the sandbox, pass Tier-6-framed message content via `stdin` only (zero `$TMPDIR` envelope files), spawn detached (`start_new_session=True`, `CI=1`, `NO_BROWSER=1`) with a worker-specific prompt (no MCP `coord_claim` prompt), enforce timeout with `os.killpg`, prune orphan Mode 2B worktrees on startup and in `finally`, run `verify_mode2b_trust_root_diff` for writable Mode 2B, run Rule S-1/S-8 secret & injection scan on worker `stdout`, frame output as Tier-6 `untrusted_worker_output` with supervisor-pinned reply metadata, enqueue signed `ML-DSA-87` reply and `ack` (`cur/` -> `done/`). On failure/timeout, log Rule S-1 allowlisted `mode2b-error` to `coord-daemon.err.log`, `nack` with retry backoff (DLQ after `WORKER_MAX_ATTEMPTS`), and never fall through to GUI `CreateConversation`.
     - **H5c:** Enforce `deny_network=True` unconditionally in Seatbelt/`bwrap` for all Mode 2B workers (zero `deny_network=False` fallback); bind a supervisor-owned loopback HTTP `CONNECT` proxy on `127.0.0.1:<ephemeral_port>` allowing only configured LLM API hosts on port `443`, resolving DNS in the supervisor and blocking RFC-1918, loopback, link-local, and cloud-metadata IP ranges (CWE-918); keep `allow_loopback_port=None` for offline `wasm`; fail closed if sandbox or proxy is unavailable.
   - Add `tests/test_coord_mode2b_supervisor.py` covering all 4 verification requirements, run `pytest`, `agentteams --local-ci`, and `python -m agentteams.api_impact status --range origin/dev..HEAD`.

## Steps

1. Migrate `.agents/mcp_config.json` via `agentteams --enable-coord`.
2. Unblock PR #850 in a clean worktree: merge `origin/dev`, regenerate derived files, add `CHANGELOG.md` `[Unreleased]` entry, run `--local-ci`, push.
3. Implement H5 (`_coord_mode2b_supervisor.py`, `_coord_daemon_receiver.py`, `_coord_mode2b.py`, `_coord_worker_sandbox.py`) and add `tests/test_coord_mode2b_supervisor.py`.
4. Run targeted pytest suite, `agentteams --local-ci`, and `api_impact` review; commit and push `feat/v177-default-coord-and-onramp`.
5. Acknowledge `20261221T201450Z-5e9a6aa171cd8` and send signed reply on thread `2026-W51-agentteams-v177-default-coord-and-onramp`.

## Acceptance

- `.agents/mcp_config.json` uses `"agentteams-coord-agentteams"`.
- PR #850 (`feat/v176-sync-explorer-bus-tab`) merges cleanly against `origin/dev` with `[Unreleased]` changelog entry and green `--local-ci`.
- `tests/test_coord_mode2b_supervisor.py` and existing coord tests pass.
- `agentteams --local-ci` passes cleanly on `feat/v177-default-coord-and-onramp` with 0 unreviewed `api_impact` items.
- Signed bus reply delivered to `infrastructure-management` with updated HEAD SHA, PR #850 status, and verification results.
