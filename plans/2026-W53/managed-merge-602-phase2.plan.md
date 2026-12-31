---
type: plan
date: 2026-12-30
week: 2026-W53
topic: Implement #602 Phase 2 managed-merge workflow template and Rule 11(d) third named exemption
state: closed
outcome: "Shipped hardened two-job agentteams-managed-merge.yml workflow and Rule 11(d) third named exemption (managed_merge_rule + AGENTS.md slim stub under 24,000 B), re-pinned enforcement-integrity.json via operator handoff, and merged PR #901 into dev (cd3af6b2)."
supersedes:
---

# Implement `#602` Phase 2 — Managed-Repository Merge Workflow & Rule 11(d) Constitution Exemption

- **Issue:** `jlcatonjr/agentteams#602` (Phase 1 verifier shipped in `cf97a27d` / `687d6955`)
- **Rulings:** Operator rulings (2026-11-21) & `@security` CONDITIONAL PASS (2026-11-22)
- **Branch:** `feat/managed-merge-602-phase2` (target: `dev`)

## Design

Complete Phase 2 of `#602` so managed repositories have both the constitution text (Rule 11(d) third named exemption + Tier 1/Tier 2 rules + release-only default-branch exception + private-repo non-required-check note) and the hardened two-job merge workflow:

1. **Constitution & Template Wiring (`copilot-instructions.template.md`, `fences.py`, `budget.py`, `agents_md_order.py`):**
   - Add template-authoritative fenced section `<!-- AGENTTEAMS:BEGIN managed_merge_rule v=1 -->` documenting `.agentteams/managed-merge-authorization.json` as the constitution's third named Rule 11(d) exemption (no sunset, no cap slot; alongside the first-party toolchain group and integration-branch merge authorization), HALT families (`managed-merge-authorization`, `managed-merge:`, `integration-merge`) in either repository, managed-team-only `@security` PASS (`<= 24h`, signing required, single-use via PR closure + expiry), release-only default-branch exception, Tier 1 orchestrator coordination, and non-required check disclosure on private repos without ruleset plans.
   - Update `dev_merge_rule` ("These three are the only such authorizations") and `governed_workspace_term` to reference the managed-repository merge authorization.
   - Register `managed_merge_rule` in `agentteams/fences.py`, `agentteams/budget.py`, and `agentteams/agents_md_order.py`.
2. **Hardened Two-Job Workflow (`agentteams/data/agentteams-managed-merge.yml` and `.github/workflows/agentteams-managed-merge.yml`):**
   - Name: `agentteams managed merge`; trigger: `workflow_dispatch` with `inputs.pr` (read strictly via `env: PR_NUMBER` and validated as a positive integer).
   - Concurrency: one group per PR (`agentteams-managed-merge-pr-${{ inputs.pr }}`, `cancel-in-progress: false`).
   - Top-level `permissions: {}`.
   - `merge` job: `permissions: { contents: write, pull-requests: write }` (never `workflows`), default-branch checkout with `persist-credentials: false`, zero PR-head code execution, installs exact released wheel via `python -I -m pip install --require-hashes --no-deps --only-binary :all: -r .agentteams/managed-merge-requirements.txt`, runs `python -I -m agentteams --verify-managed-merge --pr "$PR_NUMBER"`, parses verified `head_sha`, and merges via `gh pr merge "$PR_NUMBER" --merge --match-head-commit "$HEAD_SHA"`.
   - `dispatch` job: `permissions: { actions: write, contents: read }`, dispatches only the signed `post_merge_workflows` from `.agentteams/managed-merge-authorization.json` on the merged base branch and verifies each dispatched run's `head_sha` matches the merge commit SHA.
3. **Tests & Docs (`tests/test_managed_merge_phase2.py`, `CHANGELOG.md`):**
   - Validate workflow YAML invariants (two jobs, exact permissions, no `workflows` permission, `persist-credentials: false`, `python -I`, `--require-hashes --no-deps --only-binary :all:`, `PR_NUMBER` via `env:`, integer guard, `--match-head-commit`, per-PR concurrency, byte-identical packaged template and `.github/workflows/agentteams-managed-merge.yml`).
   - Validate `managed_merge_rule` fence rendering, ordering, and `dev_merge_rule` three-exemption text.

## Steps

1. Wire `managed_merge_rule` into `copilot-instructions.template.md`, `agentteams/fences.py`, `agentteams/budget.py`, and `agentteams/agents_md_order.py`.
2. Author the hardened two-job workflow in `agentteams/data/agentteams-managed-merge.yml` and `.github/workflows/agentteams-managed-merge.yml`.
3. Add `tests/test_managed_merge_phase2.py` and update `CHANGELOG.md`; verify pytest across managed-merge, fence, budget, and hygiene suites.
4. Emit operator handoff script for `--write-integrity-manifest`, `local-ci`, push, and PR creation into `dev`.

## Acceptance

- `managed_merge_rule` renders in generated instruction files, is template-authoritative in `fences.py` / `budget.py` / `agents_md_order.py`, and `dev_merge_rule` names all three Rule 11(d) exemptions.
- `.github/workflows/agentteams-managed-merge.yml` and `agentteams/data/agentteams-managed-merge.yml` satisfy every `@security` 2026-11-22 workflow condition.
- All managed-merge, fence, ordering, budget, and code-hygiene tests pass.
- `plan_header --check`, `plan_priority --require`, `agentteams.scan`, and `explorer_sync --check` pass.
