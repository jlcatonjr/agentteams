---
type: plan
date: 2026-12-30
week: 2026-W53
topic: Validate, push, and open PR for #392 text-governance remediation plan and next-track decision matrix
state: closed
outcome: "Validated docs/textgov-392-remediation-plan (plan_header, plan_priority, scan, local-ci 6/6 PASS), pushed, opened PR #894 targeting dev, and compiled the 4-issue next-track matrix (#392, #602, #493, #888)."
supersedes:
---

# Plan (Item 4): Next Feature Track — Validate & Open PR for `#392` Plan (`docs/textgov-392-remediation-plan`)

- **Source Branch:** `docs/textgov-392-remediation-plan` (local commit `6e51d813`, containing `plans/2026-W53/textgov-392-remaining-items.{plan.md,steps.csv}`)
- **Prerequisite:** Wave 0 (`PR #893` merged into `dev`, single `git fetch --prune origin`, and `git worktree prune -v` completed) so creating the worktree and merging `origin/dev` incurs zero race hazard.
- **Open Issues Considered:** `#392` (`10.5/17` remaining), `#602` (Phase 2 workflow + Rule 11(d) exemption), `#493` (signed `.github/agents` redirect), `#888` (`wasm_exec.py` C1–C9 implementation).
- **Constraints:** Zero `ENFORCEMENT_MODULES` changes; validate plans with `plan_header --check`, `plan_priority --require`, `agentteams.scan`, and `agentteams --local-ci` before pushing; target `dev` (never `main`).

## Design

Local branch `docs/textgov-392-remediation-plan` already contains a Rule 9 prioritized 3-wave plan for the remaining `10.5/17` items of `#392`, but it has never been pushed or opened as a PR.

1. Create an isolated worktree (`textgov-392-plan`) for `docs/textgov-392-remediation-plan`, merge `origin/dev` cleanly, and validate `plans/2026-W53/textgov-392-remaining-items.plan.md` and `.steps.csv` with `plan_header --check`, `plan_priority --require`, and `agentteams.scan`.
2. Run `agentteams --local-ci` to generate the pre-push receipt, push `docs/textgov-392-remediation-plan` to `origin`, and open a PR targeting `dev`.
3. Present a concise decision matrix comparing the 4 remaining open issues (`#392`, `#602`, `#493`, `#888`) so the operator can confirm which implementation wave runs next.

## Steps

See `plans/2026-W53/item4-next-feature-track-392-plan-pr.steps.csv` for ratings, dependencies, and status tracking.

1. Check out `docs/textgov-392-remediation-plan` in a clean worktree, merge `origin/dev`, and validate its plan/CSV (`plan_header`, `plan_priority`, `agentteams.scan`).
2. Run `agentteams --local-ci`, push `docs/textgov-392-remediation-plan`, and open a PR targeting `dev`.
3. Compile the 4-issue next-track decision matrix (`#392`, `#602`, `#493`, `#888`) for operator confirmation.

## Acceptance

- `plan_header --check`, `plan_priority --require`, `agentteams.scan`, and `agentteams --local-ci` all PASS on `docs/textgov-392-remediation-plan`.
- PR for `docs/textgov-392-remediation-plan` -> `dev` is open on GitHub.
- Clear net-benefit comparison of `#392`, `#602`, `#493`, and `#888` is ready for operator track selection.
