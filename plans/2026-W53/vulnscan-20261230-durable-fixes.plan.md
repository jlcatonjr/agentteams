---
type: plan
date: 2026-12-30
week: 2026-W53
topic: durable remediation of 2026-12-30 vulnscan run failures
state: closed
outcome: "Implemented durable fixes for all 2026-12-30 vulnscan run failures: mcp.py summary.json cap & stage-major hold wording, cargo_fix.py exact Cargo.toml pin detection, post-agent plan-levels.json refresh in agent_run.py and vulnscan-remediate-auto.sh, and scan_mirror.py HTTPS auth + no-origin skip."
supersedes:
---

# Durable Remediation of 2026-12-30 Vulnscan Run Failures

- **Date:** 2026-12-30
- **Branch:** `fix/vulnscan-20261230-durable-fixes` (base: `origin/dev`)

## Design

### Prioritization (Net-Benefit Order)

| Priority | Item | Severity | Breadth | Cost | Confidence | Rationale |
|---|---|---|---|---|---|---|
| 1 | `mcp.py` `list_findings` JSON truncation (`summary.json` > 200 KB) | Critical | High | Low | High | `summary.json` reached 202,652 B and `_read()` sliced it at `MAX_TEXT = 200_000`, breaking `list_findings` for every daily agent run. |
| 2 | `cargo_fix.py` exact `=` pin in `Cargo.toml` (`serde_json = "=1.0.154"`) | Critical | Medium | Low | High | One exact-pinned crate in `wasm/exp3/host-rust/Cargo.toml` aborted the entire `baseAgent` `stage-cargo` run, throwing away 17 CRITICAL `wasmtime` fixes across 3 other lockfiles. |
| 3 | `mcp.py` `stage_fix_held` preamble wording (suppress doomed `stage-major`) | High | High | Low | High | Transitive-only `major-held` repos (`traffic-file-enrichment-app`) triggered doomed `stage-major` calls because `stage_fix_held` didn't explicitly forbid `stage-major` when `major_next` is absent. |
| 4 | Refresh `plan-levels.json` after agent executor pass (`agent_run.py`, `vulnscan-remediate-auto.sh`) | High | High | Low | High | Eliminates double-failure on newly-held repos (`data-quality-monitor`) where `vulnscan-operator-actions.sh` read stale pre-agent `plan-levels.json`. |
| 5 | `scan_mirror.py` HTTPS fetch credentials & no-origin skip | Medium | Medium | Low | High | Private HTTPS repos (`baseAgent`) fetch cleanly with `gh` credential helper (`push=True`), and local-only repos without `origin` (`washington-collectors`, `ci-exp-agentteams`) report `skipped` instead of `failed`. |

### 1. `mcp.py` — Never Truncate `summary.json` & Clarify `stage_fix_held`
- Add `MAX_SUMMARY_JSON_BYTES = 10 * 1024 * 1024` and `_read_json(path, max_bytes)` in `agentteams/vulnscan/mcp.py` so `Server._findings()` never truncates JSON at `MAX_TEXT = 200_000` (fails closed with `ToolError` if larger than `MAX_SUMMARY_JSON_BYTES`).
- In `Server._plan_section()`, update the `stage_fix_held` preamble (when NOT in `major_next`) to explicitly state `do not request stage-fix or stage-major for this repository until the fix plan changes (no direct major-held rows stage-major can take)`.

### 2. `cargo_fix.py` — Detect Exact `=` Pins in `Cargo.toml`
- Add `exact_pin_problem(lock: Path, name: str, old: str) -> str` inspecting `Cargo.toml` files under `lock.parent` (bounded by `MAX_TREE_FILES` / `MAX_TOML_BYTES`, skipping symlinks and `_SKIP_DIRS`) for any exact `=<old>` requirement on `name` (supporting both string and table specs, including `package = "<name>"` aliases across `[dependencies]`, `[dev-dependencies]`, `[build-dependencies]`, `[workspace.dependencies]`, and `[target.*.*dependencies]`).
- In `annotate(path, rows)`: if `exact_pin_problem(path, c.name, c.old)` returns a reason, keep the row `plan-only` with that reason so `stage-cargo` cleanly updates all other crates/lockfiles without aborting.

### 3. Refresh `plan-levels.json` After Agent Executor Pass
- In `agentteams/vulnscan/agent_run.py`, call `executor_guard.write_plan_levels(run_dir)` after `_run_container()`'s final `serve()` completes so any new `retry_guard` holds recorded during the agent run are reflected in `plan-levels.json`.
- In `scripts/vulnscan-remediation/vulnscan-remediate-auto.sh`, refresh `plan-levels.json` right before invoking `vulnscan-target-agents.sh` and `vulnscan-operator-actions.sh`.

### 4. `scan_mirror.py` — HTTPS Fetch Auth & No-Origin Skip
- In `sync_one()`, read `remote.origin.url` first via `executor.query_git`:
  - If empty, return `status: "skipped"` (`"no origin remote configured"`) without failing.
  - If it starts with `https://`, pass `push=True` to `executor.git_proc(root, "fetch", "--quiet", "--prune", "origin", push=True, timeout=120)`.
- Include `"skipped"` in `sync_all()` summary and CLI output.

## Steps

1. Create worktree and commit plan + steps CSV (`plans/2026-W53/vulnscan-20261230-durable-fixes.{plan.md,steps.csv}`).
2. Fix `mcp.py` `list_findings` JSON truncation and `stage_fix_held` `stage-major` suppression + tests.
3. Add `exact_pin_problem()` in `cargo_fix.py` + regression tests in `tests/test_vulnscan_cargo_fix.py`.
4. Refresh `plan-levels.json` after agent executor pass in `agent_run.py` and `vulnscan-remediate-auto.sh` + tests.
5. Update `scan_mirror.py` for HTTPS `origin` fetch credentials and no-origin `skipped` status + tests.
6. Refresh `references/enforcement-integrity.json`, record API-impact review if needed, run tests + `--local-ci`, and open PR against `dev`.

## Acceptance

- `list_findings` parses `summary.json` larger than 200 KB cleanly without truncation.
- `cargo_fix.annotate()` leaves exact-pinned (`=x.y.z`) `Cargo.toml` dependencies as `plan-only` while staging all other eligible `stage-cargo` rows/lockfiles.
- `mcp.py` `stage_fix_held` preamble explicitly instructs not to request `stage-fix` or `stage-major` when `major_next` is absent.
- `plan-levels.json` is refreshed after the agent's executor pass and before `vulnscan-operator-actions.sh` runs.
- `scan_mirror.sync_one()` skips repos without `origin` cleanly and passes `push=True` when fetching `https://` origins.
- All targeted + conformity + local-CI tests pass and enforcement integrity manifest matches.
