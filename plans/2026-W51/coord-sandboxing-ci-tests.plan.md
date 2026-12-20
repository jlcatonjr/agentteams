---
type: plan
date: 2026-12-20
week: 2026-W51
topic: "fix dev and Linux bwrap CI test failures blocking PR #845 v1.7.2"
state: closed
outcome: "Fixed all 8 remaining PR #845 CI/test blockers (audit allowlist, integrity manifest, unfenced constraint line + 4 snapshots, PATH preservation for Linux bwrap, and PID-namespace/die-with-parent fallback runner tests)."
supersedes:
---

# Plan: Fix `dev` & Linux `bwrap` CI Test Failures Blocking PR #845 (`v1.7.2`)

- **Week:** 2026-W51
- **Branch:** `fix/coord-sandboxing-ci-tests` (from `dev` `5b0e31e2`)
- **Correlation Thread:** `2026-W51-agentteams-coord-message-agent-sandboxing`

## Design

Auditing PR #845 (`release-prep/1.7.2`, `c6cbef4e`) and `dev` (`5b0e31e2`) revealed 8 remaining `CI/test (ubuntu-26.04, 3.11)` failures (3 reproducing locally on `dev`, 5 specific to Linux `bwrap --unshare-pid --die-with-parent`), ordered by net benefit (`severity × breadth / cost`):

1. **Remove `repo-liaison` from `_WRITER_DISPATCH_ALLOWLIST` and re-record integrity manifest (Severity: High, Breadth: Audit contract + CI, Cost: Low, Net Benefit: Highest):**
   - `repo-liaison.template.md` was narrowed to `tools: ['read', 'search']`, so `agentteams/audit_agent_contract.py` must drop `"repo-liaison"` from `_WRITER_DISPATCH_ALLOWLIST`, followed by `agentteams --write-integrity-manifest` to update `references/enforcement-integrity.json`.
   - *Rationale:* Fixes `tests/test_audit.py::test_writer_dispatch_allowlist_matches_the_templates` and keeps enforcement integrity consistent.
2. **Fix unfenced constraint-line regression in `retrospective-remediation.reference.template.md` and refresh example snapshots (Severity: High, Breadth: Template ratchet + all 4 example snapshots, Cost: Low, Net Benefit: High):**
   - Replace `(read-only)` on unfenced line 143 of `agentteams/templates/universal/retrospective-remediation.reference.template.md` with `(auditor/drafter; no write tools)` so the Related References note does not trigger `CONSTRAINT_BEARING_RE`, then run `scripts/regen_example_snapshots.py --allow-dirty`.
   - *Rationale:* Fixes `tests/test_unfenced_constraint_ratchet.py::test_no_template_gains_an_unfenced_constraint` and `tests/test_constraint_line_definition.py::test_the_real_library_still_measures_what_it_measured` without re-baselining the ratchet.
3. **Preserve `PATH` in `tests/test_coord_auto_spawn.py` so `/usr/bin/bwrap` stays reachable on Linux (Severity: High, Breadth: Linux CI + auto-spawn tests, Cost: Low, Net Benefit: High):**
   - In `tests/test_coord_auto_spawn.py` (`test_poll_once_management_to_subordinate_auto_spawns_when_unregistered` and `test_poll_once_unanchored_project_id_auto_spawns_instead_of_misrouting`), prepend `bin_dir` to `os.environ.get("PATH", "")` instead of overwriting `PATH` with `str(bin_dir)`.
   - *Rationale:* Fixes `ConfinementError: Linux bwrap is unavailable; refusing unconfined worker` in Ubuntu CI.
4. **Make `tests/test_coord_fallback_runner.py` lifecycle tests PID-namespace and `--die-with-parent` aware for Linux `bwrap` (Severity: High, Breadth: Linux CI + fallback runner tests, Cost: Low, Net Benefit: High):**
   - Update `test_a_worker_whose_supervisor_was_killed_still_counts`, `test_stopping_the_supervisor_stops_the_worker_and_gives_the_message_back`, and `test_a_worker_and_its_children_are_stopped_at_the_timeout` so they verify process/child termination via inherited lock/pipe FDs rather than passing container-internal `$$`/`$!` PIDs from `bwrap --unshare-pid` to host `os.kill()`, and account for `bwrap --die-with-parent` on Linux when the supervisor receives `SIGKILL`.
   - *Rationale:* Eliminates container-PID `PermissionError` and false orphan assumptions on Linux CI while preserving full macOS Seatbelt assertions.

## Steps

See `plans/2026-W51/coord-sandboxing-ci-tests.steps.csv`.

## Acceptance

- `tests/test_audit.py`, `tests/test_unfenced_constraint_ratchet.py`, `tests/test_constraint_line_definition.py`, `tests/test_post_deliverable_retrospective.py`, `tests/test_integration.py`, `tests/test_coord_auto_spawn.py`, `tests/test_coord_fallback_runner.py`, `tests/test_verify_integrity_enforcement.py`, `tests/test_code_hygiene.py`, and full `pytest tests/` pass cleanly.
- `agentteams --local-ci`, `scripts/regen_example_snapshots.py --check`, `scripts/check-durable-tmp-refs.sh`, and `python -m agentteams.plan_header --check` pass.
- Changes are merged into `dev`, pushed to `origin/dev`, and `infrastructure-management` + the operator are updated for PR #845 (`release-prep/1.7.2`) / `v1.7.2`.
