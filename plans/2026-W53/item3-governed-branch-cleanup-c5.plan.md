---
type: plan
date: 2026-12-30
week: 2026-W53
topic: C-5 governed bulk cleanup of merged remote and local branches via agentteams --branch-cleanup
state: closed
outcome: "Completed 2026-12-30: operator signed ancestor branch-cleanup-audit-2026-12-30 and Rule 11(b) Ed25519 PASS for branch-cleanup:7678f0482f2639eadeab2eb0746240082718e383c39da436c0a7eee13de510da, then ran --branch-cleanup --apply deleting all 24 merged refs (23 local + 1 remote)."
supersedes:
---

# Plan (Item 3): C-5 Governed Bulk Branch & Worktree Cleanup

- **Prerequisite:** Item 2 (`plans/2026-W53/item2-branch-inventory-and-worktree-prune.plan.md`) must complete after Items 1 and 4, producing `tmp/by-week/2026-W53/branch-inventory-report/branch-deletion-plan.json` pinned to the canonical repository root.
- **Constraints (Constitutional Core C-2, C-5 & Rule 11(b)):** Bulk branch deletion is a C-5 destructive bulk action and a Rule 11(b) constraint-relaxing bulk authorization in this governed workspace (`signing-governed.marker` present). `agentteams --branch-cleanup <plan.json>` is **dry-run by default**; applying requires `--apply` AND an operator Ed25519-signed `@security` PASS decision (`agentteams --sign-decision`) naming exact action `branch-cleanup:<plan sha256>` (consumed on use). Applying also appends to `references/branch-deletions.log.csv`, which must be committed in closeout if applied.

## Design

1. Perform `@security` audit of `tmp/by-week/2026-W53/branch-inventory-report/branch-deletion-plan.json`: verify every targeted ref is strictly merged into `origin/main` (noting `--branch-inventory` retains `dev`-only branches as `integrated`), confirm `main`, `dev`, `release/*`, and active PR heads (`feat/keystore-phase4b`, `chore/forward-merge-1.7.16-to-dev`, `docs/textgov-392-remediation-plan`, `chore/branch-hygiene-metaplan-2026w53`) are excluded, and separate older unmerged/squash-merged refs for explicit operator keep/drop review.
2. Run the dry-run preview `agentteams --branch-cleanup tmp/by-week/2026-W53/branch-inventory-report/branch-deletion-plan.json --project <canonical-repo-root>` (omitting `--apply`, which is dry-run by default) and write `tmp/by-week/2026-W53/operator-branch-cleanup.sh` containing the exact `--sign-decision` (for `branch-cleanup:<plan sha256>`) and `--branch-cleanup ... --apply` commands.
3. Present exact dry-run deletion counts and plan SHA-256 to the operator for live C-5 / Rule 11(b) approval and operator-run execution (and commit `references/branch-deletions.log.csv` if applied).

## Steps

See `plans/2026-W53/item3-governed-branch-cleanup-c5.steps.csv` for ratings, dependencies, and status tracking.

1. Run `@security` audit on `branch-deletion-plan.json` to verify protected-ref and `integrated`-ref exclusions and compute exact `branch-cleanup:<plan sha256>`.
2. Run default dry-run `agentteams --branch-cleanup <plan.json> --project <canonical-repo-root>` and write `tmp/by-week/2026-W53/operator-branch-cleanup.sh` (including `--sign-decision` + `--apply` instructions).
3. Present exact dry-run preview and handoff script to the operator for live C-5 / Rule 11(b) sign-off (and capture `references/branch-deletions.log.csv` if applied).

## Acceptance

- `@security` audit confirms zero protected refs (`main`, `dev`, `release/*`, active PRs) and zero unique-commit branches appear in `branch-deletion-plan.json`.
- Default dry-run (`agentteams --branch-cleanup <plan.json> --project <canonical-repo-root>`) succeeds cleanly.
- Bulk deletion executes only via operator-signed `branch-cleanup:<plan sha256>` PASS + `--apply` (handed off cleanly in `tmp/by-week/2026-W53/operator-branch-cleanup.sh`), with `references/branch-deletions.log.csv` accounted for if applied.
