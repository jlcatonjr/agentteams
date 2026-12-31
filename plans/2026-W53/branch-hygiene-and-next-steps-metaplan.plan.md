---
type: plan
date: 2026-12-30
week: 2026-W53
topic: Metaplan coordinating PR #893/#884 merges, governed branch inventory/cleanup, and #392 plan PR
state: closed
outcome: "All 4 items completed (PRs #893/#884/#894/#895, v1.7.17 f2ca907b, 24 merged refs deleted via signed --branch-cleanup). Follow-on 5-issue track merged to dev: #392 (#899), #888 (#900), #602 (#901), #897 (#902), #493 (#903); cutting v1.8.0."
supersedes:
---

# Metaplan: Open Branch Hygiene, PR `#884` Merge & Next-Track Coordination (`2026-W53`)

- **Child Plans:**
  1. **Item 1:** `plans/2026-W53/item1-pr884-keystore-phase4b-merge.plan.md` (+ `.steps.csv`)
  2. **Item 2:** `plans/2026-W53/item2-branch-inventory-and-worktree-prune.plan.md` (+ `.steps.csv`)
  3. **Item 3:** `plans/2026-W53/item3-governed-branch-cleanup-c5.plan.md` (+ `.steps.csv`)
  4. **Item 4:** `plans/2026-W53/item4-next-feature-track-392-plan-pr.plan.md` (+ `.steps.csv`)
- **Baseline:** `origin/main` at `b8fd388c` (`v1.7.16`), `origin/dev` at `984c9a6e`, open green forward-merge PR `#893` (`chore/forward-merge-1.7.16-to-dev` -> `dev`), open `PR #884` (`DIRTY`), `96` remote branches, `334` local branches, `148` worktrees (`18` prunable).
- **Constitutional Constraints:** Rule 9 (plans & net-benefit CSVs validated before execution; after each step completes, remaining steps are checked through `@adversarial` and `@conflict-auditor` before proceeding), Rule 8 (`@conflict-auditor` closeout), Rule 10 (`@work-summarizer` daily work summary), Rule S-8 (OPSEC scan clean on all committed plans), C-5 & Rule 11(b) (no bulk branch/worktree deletions without `@security` audit + operator Ed25519-signed `branch-cleanup:<plan sha256>` decision), and zero autonomous edits to trust roots or `main`.

## Design

Revised after `@adversarial` + `@conflict-auditor` review to eliminate git lock/worktree races (`worktree prune` vs `worktree add`, concurrent `fetch --prune` vs `push`), sequence PR `#893` cleanly ahead of `origin/dev` merges, enforce canonical `--project` repo binding for `--branch-cleanup`, and split closeout roles cleanly:

- **Wave 0 (Audit, Pre-Sync & Worktree Prune — Steps 1–2):**
  - **Step 1:** Validate and audit the metaplan and all 4 child plans (`plan_header --check`, `plan_priority --require`, `agentteams.scan`, `@adversarial`, `@conflict-auditor`) and apply all revisions before execution.
  - **Step 2:** Merge green forward-merge PR `#893` (`chore/forward-merge-1.7.16-to-dev` -> `dev`), run one `git fetch --prune origin`, and run non-destructive `git worktree prune -v` (Item 2 Step 1) to clear all `18` prunable worktrees before any new worktree is created.
- **Wave A (Parallel Isolated Worktrees — Steps 3 & 4; `depends_on: 2`, zero shared mutable state):**
  - **Step 3 (Item 1 — PR `#884`):** Runs in existing isolated worktree `keystore-phase4b` (`feat/keystore-phase4b`). Merges `origin/dev`, resolves conflicts, runs keystore tests + `@security` protected-path check + `--local-ci`, pushes, obtains live operator approval (required for protected paths), and merges PR `#884` into `dev` (or emits operator `--write-integrity-manifest` handoff if needed).
  - **Step 4 (Item 4 — `#392` Plan PR):** Runs in isolated worktree `textgov-392-plan` (`docs/textgov-392-remediation-plan`). Merges `origin/dev`, validates `textgov-392-remaining-items.{plan.md,steps.csv}`, runs `--local-ci`, pushes, opens PR targeting `dev`, and prepares the 4-issue next-track matrix (`#392`, `#602`, `#493`, `#888`).
- **Wave B (Fresh Inventory -> C-5 Cleanup Gate — Steps 5–6; sequential after Wave A):**
  - **Step 5 (Item 2 Step 2 — Branch Inventory; `depends_on: 3;4`):** Runs `agentteams --branch-inventory --project <canonical-repo-root> --branch-report tmp/by-week/2026-W53/branch-inventory-report` AFTER Wave A pushes/merges so `branch-deletion-plan.json` has zero mid-flight drift and binds `plan["repo"]` to the canonical repository root.
  - **Step 6 (Item 3 — C-5 Cleanup Gate; `depends_on: 5`):** Runs `@security` audit of `branch-deletion-plan.json`, runs default dry-run `agentteams --branch-cleanup <plan.json> --project <canonical-repo-root>`, writes `tmp/by-week/2026-W53/operator-branch-cleanup.sh` (with exact Rule 11(b) `--sign-decision` for `branch-cleanup:<plan sha256>` + `--apply`), and presents counts to the operator.
- **Wave C (Role-Separated Closeout — Steps 7–9):**
  - **Step 7 (`@work-summarizer`; `depends_on: 3;4;5;6`):** Update plan/CSV statuses and write `workSummaries/daily/2026-12-30.md` (Rule 10).
  - **Step 8 (`@conflict-auditor`; `depends_on: 7`):** Run Rule 8 closeout audit and `agentteams.scan` across all committed plans and daily summary.
  - **Step 9 (`@git-operations`; `depends_on: 8`):** Commit plans and daily summary on `chore/branch-hygiene-metaplan-2026w53`, run `agentteams --local-ci`, push, and open PR targeting `dev`.

## Steps

See `plans/2026-W53/branch-hygiene-and-next-steps-metaplan.steps.csv` for ratings, dependencies, and status tracking.

1. Validate and audit metaplan and all 4 item plans (`plan_header`, `plan_priority`, `agentteams.scan`, `@adversarial`, `@conflict-auditor`) and apply revisions.
2. Merge green PR `#893` into `dev`, run one `git fetch --prune origin`, and run `git worktree prune -v` (Item 2 Step 1).
3. Execute Item 1 in parallel (`feat/keystore-phase4b` -> `dev`, PR `#884`).
4. Execute Item 4 in parallel (`docs/textgov-392-remediation-plan` -> `dev` PR + 4-issue track matrix).
5. Execute Item 2 Step 2 (`agentteams --branch-inventory --project <canonical-repo-root>`) after Wave A completes.
6. Execute Item 3 (`@security` audit + default dry-run `--branch-cleanup` + Rule 11(b) operator handoff script).
7. Run `@work-summarizer` to update plan/CSV statuses and write `workSummaries/daily/2026-12-30.md` (Rule 10).
8. Run `@conflict-auditor` closeout audit (Rule 8) and `agentteams.scan`.
9. Run `@git-operations` to commit, run `--local-ci`, push `chore/branch-hygiene-metaplan-2026w53`, and open PR targeting `dev`.

## Acceptance

- All 5 plans and 5 steps CSVs pass `plan_header --check`, `plan_priority --require` (0 advisories), and `agentteams.scan` (0 findings).
- All 10 `@adversarial` / `@conflict-auditor` findings from Step 1 are resolved before Wave A starts.
- Wave A (Items 1 & 4) executes cleanly in parallel without git lock or worktree races; Wave B produces a fresh, canonical-root `branch-deletion-plan.json` and enforces `@security` + Rule 11(b) operator signing before any bulk deletion.
- Role-separated Wave C closeout (`@work-summarizer` -> `@conflict-auditor` -> `@git-operations`) completes and opens the tracked plans PR targeting `dev`.
