---
type: plan
date: 2026-12-24
week: 2026-W52
topic: remediate macOS CI test races and tag-release Deploy Docs environment failure
state: closed
outcome: "Fixed macOS startup race in test_coord_fallback_runner, disabled git background maintenance in test_mcp_hub, gated Deploy Docs deploy job to refs/heads/main, logged 2026-12-24 daily work summary, and verified 109/109 targeted tests pass."
supersedes: none
---

# Plan: Remediate macOS CI Test Races & Tag-Release Deploy Docs Gate

## Design

Remediate the three heads-up items observed on the `v1.7.10-rc.1` tag runs (`CI` run `51618326871` and `Deploy Docs` run `51618337756`), plus Rule 10 daily work summary capture for `2026-12-24`:

1. **Fix `tests/test_coord_fallback_runner.py::test_a_worker_and_its_children_are_stopped_at_the_timeout` (macOS 3.11 & 3.12 startup race):**
   - Root cause: under loaded `macos-latest` CI runners, `sandbox-exec` + `/bin/sh` startup can exceed the 1.5s `WORKER_TIMEOUT_SECONDS` before the worker prints its two PIDs (`$!` and `$$`), causing `capfd.readouterr().err` to be empty (`assert 0 >= 2`).
   - Fix: route worker stderr to a dedicated pipe (`pid_r_fd, pid_w_fd = os.pipe()`) inside the existing `popen_and_close_pipe` hook and wait (up to 15s) until both PID lines are received before returning `proc` to `_run_worker`. That starts the 1.5s timeout clock only once the worker shell and its background child are actually running, eliminating startup flakiness without adding runtime latency on fast hosts.
2. **Fix `tests/test_mcp_hub.py::test_query_index_through_local_db_creates_nothing[absent]` (macOS 3.12 `git maintenance.lock` race):**
   - Root cause: `git commit` inside `_local_db_state` spawns detached background `git maintenance` / `git gc` on modern Git, which briefly creates and removes `.git/objects/maintenance.lock` while `_snapshot(world.base)` walks `base.rglob("*")`, raising `FileNotFoundError` in `path.lstat()`.
   - Fix: pass `-c gc.auto=0 -c maintenance.auto=false` to the `git` command in `_local_db_state` so `git commit` never spawns background maintenance processes inside the test repo.
3. **Fix `.github/workflows/docs.yml` `deploy` job on tag/release events:**
   - Root cause: `docs.yml` triggers on `release: types: [published]` (where `github.ref` is `refs/tags/v*`), and `deploy` only checks `if: github.event_name != 'pull_request'`. GitHub Pages' `github-pages` environment restricts deployments to `main`, causing `deploy` to fail immediately on every release/pre-release publish even though `main` already deployed on push.
   - Fix: gate `deploy` with `if: github.event_name != 'pull_request' && github.ref == 'refs/heads/main'` so `release` events still run `verify` cleanly while only `main` deploys to `github-pages`.
4. **Daily Work Summary (Rule 10):**
   - Write `workSummaries/daily/2026-12-24.md` capturing `v1.7.10-rc.1` tag/pre-release and this remediation.

## Prioritization (Net Benefit)

- **Item 1 (macOS timeout test startup race):** Severity High (failed both macOS 3.11 and 3.12 CI legs on `v1.7.10-rc.1`), Breadth High (every tag/release CI run), Cost Low, Confidence High.
- **Item 2 (macOS `git maintenance.lock` race in `test_mcp_hub.py`):** Severity High (failed macOS 3.12 CI leg), Breadth High (every CI run on modern Git), Cost Low, Confidence High.
- **Item 3 (`docs.yml` `deploy` job gated to `refs/heads/main`):** Severity Medium (red check on every release/pre-release publish), Breadth High (every release), Cost Low, Confidence High.
- **Item 4 (Daily work summary `2026-12-24.md`):** Severity Low (Rule 10 governance closeout), Breadth Low, Cost Low, Confidence High.

## Steps

See `plans/2026-W52/remediate-macos-ci-and-docs-deploy-gate.steps.csv`.

## Acceptance

- `python3 -m agentteams.plan_header --check plans/2026-W52/remediate-macos-ci-and-docs-deploy-gate.plan.md` exits 0.
- `pytest tests/test_coord_fallback_runner.py tests/test_mcp_hub.py -q` passes cleanly (including repeated runs of both remediated tests).
- `.github/workflows/docs.yml` is valid YAML and gates `deploy` to `github.event_name != 'pull_request' && github.ref == 'refs/heads/main'`.
- `agentteams --local-ci --project .` passes cleanly on the committed tree.
- `workSummaries/daily/2026-12-24.md` exists and captures today's completed work.
