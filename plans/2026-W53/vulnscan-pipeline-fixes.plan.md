---
type: plan
date: 2026-12-28
week: 2026-W53
topic: vulnscan pipeline fixes for stage-cargo companions, retry guard major_next, and scan mirrors
state: closed
outcome: "Implemented stage-cargo workspace companion reachability + yanked/OSV S-10 checks, stage_fix_held + immediate zero-fix major_next in executor_guard/mcp/handoff-lib, and scan-mirror diagnostics + idempotent mirror sync --enroll-missing CLI; refreshed enforcement-integrity.json and passed all vulnscan tests."
supersedes:
---

# Vulnscan Pipeline Fixes: `stage-cargo` Companions, `stage_fix_held` / Immediate `major_next`, and Scan-Mirror Diagnostics & Sync

- **Date:** 2026-12-28
- **Branch:** `fix/vulnscan-pipeline-companions-retry-mirrors` (base: `origin/dev`)
- **Related bus envelopes:** `20261228T194336Z-2f1af67d42adc`, `20261227T134150Z-431c8b07f56c8`, `20261227T134317Z-818a5e600e033`, `20261227T233922Z-b7c5827ad64ed`

## Design

### Prioritization (Net-Benefit Order)

| Priority | Item | Severity | Breadth | Cost | Confidence | Rationale |
|---|---|---|---|---|---|---|
| 1 | `stage-cargo` workspace companion moves (`cargo_fix.py`) | Critical | High | Low | High | Unblocks 17 CRITICAL `wasmtime` and 5 HIGH advisories across Rust workspace lockfiles while tightening companion verification (yanked + OSV S-10, fail closed). |
| 2 | `stage_fix_held` & immediate `major_next` (`executor_guard.py`, `mcp.py`, `vulnscan-handoff-lib.sh`) | High | High | Low | High | Eliminates daily false-failure `stage-fix` retry loops and sacrifice failures on major-only or hash-held repos. |
| 3 | Scan-mirror diagnostics & idempotent `mirror sync` CLI (`scan_mirror.py`, `__main__.py`) | Medium | Medium | Medium | High | Surfaces why enrolled repos fall back to checkout and provides an idempotent `vulnscan mirror sync --enroll-missing` path supporting any remote default branch (`main`/`master`). |

### 1. `stage-cargo` Workspace Companions (`agentteams/vulnscan/cargo_fix.py`)
- Parse the base `Cargo.lock` dependency graph (using `tomllib.loads` on `old`, mapping `(name, version)` to its dependency `(dep_name, dep_ver_or_None)` entries, resolving unambiguous single-version names when a dependency entry omits the version).
- In `check_lock_edit(rel, old, new, *, planned=None) -> dict[tuple[str, str], str]`:
  - Keep every existing per-line invariant: unchanged line count (no added/removed `[[package]]` or dependency lines), crates.io source only, final release only, strictly higher version in the same caret major line, valid 64-hex checksum only beside a version move, dependency-version references only following a moved package, and `Cargo.toml` unchanged.
  - When `planned` is provided:
    - Require every `(name, old) -> target` in `planned` to be present in `moves` with the exact target version (`all(moves.get(k) == v for k, v in planned.items())`).
    - Compute the set of packages reachable from `planned.keys()` in the **base** `Cargo.lock` dependency graph **exclusively through crates that also moved** (BFS/DFS starting at `planned.keys()`, following base dependencies only to nodes in `moves`).
    - Refuse if any extra moved crate is not in that reachable-through-moved set.
    - Include `sorted(moves.items())` and `sorted(planned.items())` (with target versions) in the refusal message.
  - Return `moves` so `run_updates()` knows every co-moved companion crate.
- In `run_updates(lock, moves)`:
  - After `actual = check_lock_edit(LOCK, old, new, planned=moves)`, identify `companions = {k: v for k, v in actual.items() if k not in moves}`.
  - For every companion `(name, _was) -> now`:
    - Run `yanked_problem(name, now, fetch_index(name))` and raise `ExecError` if non-empty.
  - Query `osv.vulnerable_ids([("crates.io", name, now) for (name, _was), now in sorted(companions.items())])` for all companions; convert `osv.FeedError` into `ExecError` (fail closed), and refuse with `ExecError` if any companion has any advisory (highlighting malicious advisories).
  - Only write `new` back to `lock` after all companion checks pass.
- Record `@security` sign-off in `references/security-decisions.log.csv` updating the 2026-11-02 "exactly the planned packages" condition with the tightened reachability + yanked + OSV S-10 invariants.

### 2. Suppress False-Failure `stage-fix` Retry Loops (`executor_guard.py`, `mcp.py`, `vulnscan-handoff-lib.sh`)
- In `agentteams/vulnscan/executor_guard.py`:
  - Add helper `_has_fix_row(plan: str) -> bool` (inspecting requirements and npm tables for `action == "fix"`).
  - Add helper `_stage_fix_held(plans: list[tuple[str, str]], today: str) -> dict[str, dict[str, str]]`:
    - For each remediate-level `(target, text)`:
      - If `retry_guard.futile_reason("stage-fix", target, rows)` is non-empty, record `{target: {"since": day, "reason": reason}}` (where `day` comes from `retry_guard._last_futile(target, rows, "stage-fix")`).
      - Else if `not _has_fix_row(text)`, record `{target: {"since": today, "reason": "no fix rows in current plan"}}`.
  - In `_major_next(plans, today)`:
    - Existing paths: `retry_guard.major_next_since(target, rows)` and `retry_guard.major_beside_since(target, rows)` (with `"after": "fix-pr"`).
    - New path: if `not _has_fix_row(text)` and `stage_major_packages(text, Path(target))` is non-empty (and no `stage-major` row already followed for the current plan / not staged), emit `{target: {"since": today, "packages": packages, "after": "no-fix-rows"}}` immediately without requiring a sacrifice `stage-fix` failure first.
  - In `write_plan_levels(run_dir)`:
    - Include `"stage_fix_held": stage_fix_held` in `plan-levels.json` alongside `"scan_only"`, `"registry_problem"`, and `"major_next"`.
- In `agentteams/vulnscan/mcp.py`:
  - In `Server._plan_section()`:
    - Support rendering `"after": "no-fix-rows"` in `major_next` (host-authored text using only validated date and `package_name_ok` names, C-4 safe).
    - When `target` is in `levels.get("stage_fix_held")` (and not already marked `major_next` or staged), add a host-authored preamble note telling the agent not to request `stage-fix` (using validated date and fixed/sanitized reason category).
- In `scripts/vulnscan-remediation/vulnscan-handoff-lib.sh`:
  - Add `is_stage_fix_held <run_dir> <repo>` helper reading `plan-levels.json`'s `stage_fix_held` and update `fix_repos` / document usage so site-local `vulnscan-operator-actions.sh` skips `stage-fix` for held targets while still processing pending handoffs, `stage-major`, and `open-pr`.

### 3. Scan-Mirror Coverage Diagnostics & Enrollment (`scan_mirror.py`, `__main__.py`)
- In `agentteams/vulnscan/scan_mirror.py`:
  - Improve `label()` / `choose_all()` diagnostics so when a repo falls back to `checkout`, the reason distinguishes:
    - `checkout (mirror directory missing; run vulnscan mirror sync --enroll-missing)` when `<repo>.worktrees/<name>` does not exist;
    - `checkout (mirror refresh failed today: <reason>)` when today's stamp recorded `failed ...` and no last-good mirror was usable;
    - `checkout (no mirror refreshed in 7 days)` when the directory exists but has no `ok` stamp in the last 7 days.
  - Add idempotent mirror sync functions (`resolve_default_ref`, `sync_one`, `sync_all`, `register`, `dispatch`) supporting `python -m agentteams.vulnscan mirror sync [--enroll-missing] [--json]`:
    - Discovers all scanned effective roots from config + registry (`coverage.effective_roots`).
    - Resolves each repo's remote default branch dynamically (`origin/HEAD`, falling back to `origin/main` or `origin/master` via hardened read-only git / `git fetch origin`), so `master`-based repos (`vk-infrastructure`, `portal`, `jameslcaton`) sync cleanly alongside `main`-based repos.
    - When `--enroll-missing` is passed, creates missing detached worktrees at `<repo>.worktrees/<scan_mirror>` (`git worktree add --detach`).
    - Updates existing clean detached mirrors to the fetched default-branch commit (`git checkout --detach <sha>`), records `<state>/scan-mirrors/<YYYY-MM-DD>.json` atomically, and emits clear per-repo diagnostics (created, refreshed, skipped-missing, failed + reason).
- Wire `scan_mirror.register(sub)` and `scan_mirror.dispatch(...)` into `agentteams/vulnscan/__main__.py`.

## Steps

1. Create worktree and commit plan + steps CSV (`plans/2026-W53/vulnscan-pipeline-fixes.{plan.md,steps.csv}`).
2. Implement `stage-cargo` workspace companion validation and yanked/OSV S-10 checks in `agentteams/vulnscan/cargo_fix.py` and add unit/regression tests in `tests/test_vulnscan_cargo_fix.py`.
3. Implement `stage_fix_held` and zero-`fix`-row immediate `major_next` in `agentteams/vulnscan/executor_guard.py`, `agentteams/vulnscan/mcp.py`, and `scripts/vulnscan-remediation/vulnscan-handoff-lib.sh`, and add unit tests in `tests/test_vulnscan_major_next.py`.
4. Implement scan-mirror diagnostics and `vulnscan mirror sync [--enroll-missing]` in `agentteams/vulnscan/scan_mirror.py` and `agentteams/vulnscan/__main__.py`, and add unit tests in `tests/test_vulnscan_scan_mirror.py`.
5. Record `@security` sign-off for the updated `stage-cargo` condition in `references/security-decisions.log.csv`, run `@code-hygiene` / `--verify-integrity` / `scan_content` checks, and run the pytest suite.
6. Push branch, open PR targeting `dev`, verify CI, and send completion reply to `infrastructure-management` on `agentteams-coord`.

## Acceptance

- `check_lock_edit()` accepts in-major crates.io companion moves reachable exclusively through moved crates from `planned` in the base `Cargo.lock` dependency graph, refuses unrelated moves / major jumps / pre-releases / added-removed lines, and reports `moves.items()` with versions on refusal.
- `run_updates()` runs `yanked_problem()` and `osv.vulnerable_ids()` on every co-moved companion crate and converts `osv.FeedError` into `ExecError` (fail closed).
- `write_plan_levels()` writes `"stage_fix_held"` for held or zero-`fix`-row remediate targets, `_major_next()` marks zero-`fix`-row plans with takeable majors immediately, `mcp.py` surfaces both cleanly (C-4 safe), and `vulnscan-handoff-lib.sh` provides `is_stage_fix_held` for operator scripts.
- `scan_mirror` distinguishes missing mirrors / failed refreshes / stale records in diagnostics and `python -m agentteams.vulnscan mirror sync --enroll-missing` idempotently creates and refreshes mirrors for both `main` and `master` default branches.
- All new and existing vulnscan tests pass, `plan_header --check` passes, and `references/security-decisions.log.csv` records the `@security` sign-off.
