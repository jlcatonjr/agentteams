---
type: plan
date: 2026-12-30
week: 2026-W53
topic: Prune dead temporary worktrees and run agentteams --branch-inventory against canonical repo root
state: closed
outcome: "Pruned all 18 dead temporary worktrees and ran agentteams --branch-inventory against canonical repo root: 300 merged-undeleted, 7 patch-equivalent, 91 stale-unmerged; generated 24-item zero-hold branch-deletion-plan.json (SHA-256 7678f0482f26)."
supersedes:
---

# Plan (Item 2): Dead Worktree Prune & Governed Branch Inventory

- **Baseline:** `96` remote branches (`39` merged, `47` unmerged/squash-merged), `334` local branches (`257` merged, `72` unmerged), `148` worktrees (`18` `prunable` in already-deleted temporary directories).
- **Sequencing:** `git worktree prune -v` runs **first** (before Wave A creates any worktree and before `--branch-inventory`, so `branch_inventory.py` does not place `worktree:prunable` holds on dead worktrees). `agentteams --branch-inventory` runs **after** Items 1 and 4 push/merge so `branch-deletion-plan.json` captures a fresh, non-drifting snapshot.
- **Constraints:** Always pass `--project <canonical-repo-root>` so `plan["repo"]` matches the canonical repository root required by `branch_cleanup.run_cleanup`; strictly non-destructive (zero branch deletions; all deletions are deferred to C-5 gated Item 3).

## Design

Before deleting any branch or worktree, `agentteams` requires a machine-verified inventory distinguishing truly merged refs, `dev`-only `integrated` refs, squash-merged refs, and refs carrying unique commits.

1. Run `git worktree prune -v` first to clear stale administrative metadata for the `18` already-deleted temporary worktrees (eliminating `worktree:prunable` holds).
2. After Items 1 and 4 push/merge, run `agentteams --branch-inventory --project <canonical-repo-root> --branch-report tmp/by-week/2026-W53/branch-inventory-report` to produce the structured report and `tmp/by-week/2026-W53/branch-inventory-report/branch-deletion-plan.json`.
3. Inspect the generated inventory report to verify bucket counts (`merged`, `integrated`, `unmerged`, `protected`) and hand the exact `branch-deletion-plan.json` path and SHA-256 to Item 3 (`@security` C-5 review).

## Steps

See `plans/2026-W53/item2-branch-inventory-and-worktree-prune.steps.csv` for ratings, dependencies, and status tracking.

1. Run non-destructive `git worktree prune -v` to clear stale metadata for already-deleted temporary worktrees.
2. Run `agentteams --branch-inventory --project <canonical-repo-root> --branch-report tmp/by-week/2026-W53/branch-inventory-report` to generate the classified report and `branch-deletion-plan.json`.
3. Summarize inventory buckets and verify `branch-deletion-plan.json` (and its SHA-256) is ready for Item 3 `@security` C-5 review.

## Acceptance

- `git worktree list` reports `0` `prunable` worktrees before `--branch-inventory` runs.
- `tmp/by-week/2026-W53/branch-inventory-report/branch-deletion-plan.json` exists, binds `plan["repo"]` to the canonical repository root, and parses cleanly.
- Zero live branches or live worktrees are deleted during Item 2.
