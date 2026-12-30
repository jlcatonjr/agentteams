---
type: plan
date: 2026-12-30
week: 2026-W53
topic: Unblock, verify, and merge PR #884 (feat/keystore-phase4b) into dev
state: closed
outcome: "Merged PR #884 (feat/keystore-phase4b, head bab462f04889) into dev after resolving origin/dev conflicts, passing 14/14 keystore+integrity tests, 0 unreviewed API impact, local-ci 6/6 PASS, green GitHub checks, and live operator approval."
supersedes:
---

# Plan (Item 1): Unblock, Verify, and Merge PR `#884` (`feat/keystore-phase4b` -> `dev`)

- **Target PR:** `jlcatonjr/agentteams#884` (`feat/keystore-phase4b` -> `dev`, head `b8e4498f`)
- **Prerequisite:** Forward-merge PR `#893` (`chore/forward-merge-1.7.16-to-dev` -> `dev`) merged first and a single `git fetch --prune origin` completed so `origin/dev` does not move mid-flight.
- **Constraints:** Merge `origin/dev` (no force-push per C-5); never modify trust roots or `ENFORCEMENT_MODULES` without operator `--write-integrity-manifest`; verify `agentteams --local-ci` and GitHub checks are green; because `feat/keystore-phase4b` touches protected CLI/scripts/packaging/enforcement paths, merging into `dev` requires **live operator approval** (interactive picker naming PR `#884` and verified head SHA) plus `@security` review of any protected path diff.

## Design

PR `#884` implements Phase 4B.1 generalized OS keystore (`--key` / `--run-with-key` CLI and opt-in shell-rc advisory). Its `changelog` and `linux-containers` checks passed on `b8e4498f`, but its merge state is `DIRTY` because PR `#891` (`wasmtime v36.0.24`), PR `#877` (`vulnscan-pipeline-companions`), and PR `#893` (`v1.7.16` forward-merge) advance `dev` past its last sync (`888f157d`).

1. Merge `origin/dev` into `feat/keystore-phase4b` in its isolated worktree (`keystore-phase4b`), resolve conflicts cleanly (preserving all Phase 4B.1 changes and all `origin/dev` changes), refresh generated artifacts if needed (`api-cli-index.json`, `agentteams.1`, architecture graph), and verify `api_impact status` has `0` unreviewed commits.
2. Run targeted keystore pytest suites plus full `agentteams --local-ci` (and `@security` review if any protected/enforcement path is touched). If `references/enforcement-integrity.json` requires `--write-integrity-manifest`, emit an operator handoff script in `tmp/by-week/2026-W53/` rather than editing the manifest autonomously.
3. Push to `origin/feat/keystore-phase4b`, wait for GitHub checks to register and pass, obtain **live operator approval** naming PR `#884` and exact head SHA, and merge PR `#884` into `dev` with `--merge --match-head-commit <sha>`.

## Steps

See `plans/2026-W53/item1-pr884-keystore-phase4b-merge.steps.csv` for ratings, dependencies, and status tracking.

1. Merge `origin/dev` into `feat/keystore-phase4b` in its isolated worktree and resolve conflicts.
2. Run targeted keystore tests, `api_impact status`, `@security` protected-path check, and `agentteams --local-ci` (or emit operator `--write-integrity-manifest` handoff if required).
3. Push verified head to `origin/feat/keystore-phase4b`, confirm green GitHub checks, obtain live operator approval naming PR `#884` and head SHA, and merge into `dev`.

## Acceptance

- Zero unresolved merge conflicts on `feat/keystore-phase4b`.
- Targeted keystore tests and `agentteams --local-ci` pass on the pushed head commit (`clean_tree=True`).
- PR `#884` merges cleanly into `dev` after live operator approval with green GitHub checks (or an operator handoff script is documented if integrity re-pinning is required).
