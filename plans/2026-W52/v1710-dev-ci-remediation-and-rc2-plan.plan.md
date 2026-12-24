---
type: plan
date: 2026-12-24
week: 2026-W52
topic: remediate v1.7.10 dev CI failures, retitle PR #867, and plan v1.7.10-rc.2 follow-up
state: closed
outcome: "Remediated all 5 v1.7.10 dev CI failures (orchestrator budget, application-tester long-list ratchet, universal slug check, redteam verifier ledger, and golden snapshots; 101 passed), passed clean-tree local-ci, opened fix PR into dev, retitled PR #867, and documented v1.7.10-rc.2 steps."
supersedes: ""
---

# Plan: Remediate `v1.7.10` `dev` CI Failures, Retitle PR #867, & Plan `v1.7.10-rc.2`

## Design

Remediate the 5 test failures introduced on `dev` by PR #865 (`feat/v1710-unified-rc`) on branch `fix/v1710-dev-ci-green`, align PR #867 (`dev` → `main`) with its actual `v1.7.10` payload (since PR #863 already landed on `main` via PR #864 / `v1.7.10-rc.1`), and document the follow-up `v1.7.10-rc.2` cut sequence:

1. **Trim `orchestrator.template.md` under body budget (`tests/test_agent_body_budget.py`):**
   - Tighten the duplicate rollback-formatting bullet in `Operator Decision Query` (keeping full wording in `orchestrator-workflows.reference.template.md` v=4) and trim redundant phrasing in the same subsection so `project-repositories` stays comfortably below `28,000` chars (`32,106` on Codex).
2. **Bring `domain/application-tester.template.md` to 0 long blocks (`tests/test_template_long_list_ratchet.py`):**
   - Tighten the 3 list blocks over `1,500` chars (`invariant_core`, `safety_guards`, `contracts_and_verdicts`) into concise rule summaries under `1,400` chars each while preserving every `{APP_TESTER_*}` placeholder, C-3/C-4/C-5 invariant, and the read line pointing to `references/application-tester-contracts.reference.md` (which already carries the full G1–G12 details).
3. **Qualify `@application-tester` in `universal/application-tester-contracts.reference.template.md` (`tests/test_universal_template_slugs.py`):**
   - Mark the opening `@application-tester` mention conditional (`when present`) per `#635`.
4. **Register the 2 new `v1.7.10` verifiers in `references/redteam-verifiers.csv` (`tests/test_redteam_ledger_gate.py`):**
   - Add ledger rows for `agentteams/audit_agent_contract.py::_check_secure_auto_write_policy` and `agentteams/frozen_team_spec.py::verify_frozen_team_spec` pointing to their sensitivity and negative-control tests in `tests/test_secure_auto_write_policy.py`.
5. **Refresh golden example snapshots (`tests/test_integration.py`):**
   - Run `python3 scripts/regen_example_snapshots.py` so `examples/{software-project,research-project,data-pipeline}/expected/` match the updated `orchestrator` and `orchestrator-workflows.reference` templates.
6. **Verify full test suite & clean-tree `agentteams --local-ci`, open fix PR into `dev`, and retitle PR #867:**
   - Run the 5 failing suites, full `pytest` / `local-ci`, push `fix/v1710-dev-ci-green`, open PR into `dev`, and retitle PR #867 (`dev` → `main`) accurately for `v1.7.10` (holding any `main` merge or tag for operator approval).
7. **Follow-up `v1.7.10-rc.2` sequence (documented for operator execution after fix PR merges into `dev`):**
   - Step A: Operator merges fix PR (`fix/v1710-dev-ci-green` → `dev`).
   - Step B: PR #867 (`dev` → `main`) automatically re-runs GitHub Actions CI (`test (ubuntu-26.04, 3.11)`, `docs-build`, `wasm-live`, `changelog`, `Deploy Docs / verify`) against the remediated `dev` HEAD.
   - Step C: Once PR #867 is all green and operator approves merging PR #867 into `main` (pinned to its green head SHA), cut and sign `v1.7.10-rc.2` on `main` (with `pyproject.toml` / `CHANGELOG.md` `[Unreleased]` promoted only if cutting final `v1.7.10`, or tag `v1.7.10-rc.2` directly on `main` after PR #867 merges, matching how `v1.7.10-rc.1` was tagged on `ea737ebd`).

## Prioritization (Net Benefit)

- **Item 1 (`orchestrator.template.md` budget + `application-tester` template/reference fixes):** Severity High (unblocks 8 CI test failures across 6 frameworks), Breadth High (all generated teams), Cost Low, Confidence High.
- **Item 2 (`references/redteam-verifiers.csv` ledger rows):** Severity High (unblocks F-1 redteam gate), Breadth Medium (governance verifiers), Cost Low, Confidence High.
- **Item 3 (Golden snapshot refresh via `scripts/regen_example_snapshots.py`):** Severity High (unblocks 3 integration snapshot tests), Breadth Medium (example fixtures), Cost Low, Confidence High.
- **Item 4 (Local CI, fix PR into `dev`, retitle PR #867, `v1.7.10-rc.2` handoff):** Severity High (restores green `dev` and prepares clean `v1.7.10-rc.2` promotion), Breadth High, Cost Low, Confidence High.

## Steps

1. Branch `fix/v1710-dev-ci-green` off `origin/dev` (`4648122d`) and reproduce all 5 failing test modules locally.
2. Author plan and steps CSV (`plans/2026-W52/v1710-dev-ci-remediation-and-rc2-plan.{plan.md,steps.csv}`) including `v1.7.10-rc.2` follow-up sequence.
3. Remediate `orchestrator.template.md`, `domain/application-tester.template.md`, `universal/application-tester-contracts.reference.template.md`, `references/redteam-verifiers.csv`, and regenerate golden snapshots via `scripts/regen_example_snapshots.py`.
4. Verify all 5 test modules pass, check `enforcement-integrity` / `template_ledger_reconciliation`, commit cleanly, and pass clean-tree `agentteams --local-ci --project .` (`5/5 PASS`).
5. Push `fix/v1710-dev-ci-green`, open PR into `dev`, retitle PR #867 (`dev` → `main`) for `v1.7.10`, and present exact operator merge + `v1.7.10-rc.2` steps.

## Acceptance

- `pytest tests/test_agent_body_budget.py tests/test_template_long_list_ratchet.py tests/test_universal_template_slugs.py tests/test_redteam_ledger_gate.py tests/test_integration.py` passes with 0 failures.
- Clean-tree `agentteams --local-ci --project .` passes `5/5`.
- Fix PR targeting `dev` is open and clean; PR #867 (`dev` → `main`) is retitled to reflect `v1.7.10` (`secure-auto` + `application-tester` G1–G12).
- Follow-up `v1.7.10-rc.2` plan is documented clearly; no unapproved merge to `main` or tag creation is executed.
