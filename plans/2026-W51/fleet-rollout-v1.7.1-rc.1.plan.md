---
type: plan
date: 2026-12-19
week: 2026-W51
topic: fleet rollout v1.7.1-rc.1 isolated worktrees
state: open
outcome:
supersedes:
---

# Plan: Fleet Rollout of `agentteams` `v1.7.1-rc.1` Across 22 Local Peer Repositories

## Design

Operator-directed local isolated-worktree rollout of verified signed tag `v1.7.1-rc.1` (tag object `5757e7572f85`, peeled commit `2935214f0b1aea5685b9c58effd2efc0c74c0e1a`, SSH release signer `SHA256:IPdnLwlFdHNhr7QGKVWU40BOKyYzv2u8qxP/qxnzTNM`, GitHub Actions run `50496215578` 7/7 PASS) across all 22 peer repositories registered in `~/.agentteams/teams.json`.

**Priority ratings (per `references/net-benefit-prioritization.reference.md`):**
1. **Batch 1 — Direct / Standalone & VisualKnowledge repos (8 repos):** Severity: High (stale pins `v1.1.0`–`v1.5.6`, missing Local CI / auto-merge rules); Breadth: High (8 repos); Cost: Low (parallel isolated worktrees).
2. **Batch 2 — `researchteam` upstream (1 repo):** Severity: High (Layer-2 parent for 13 derived repos; unlocks cascade); Breadth: Critical (14 repos); Cost: Low (single worktree + pin update).
3. **Batch 3 — `researchteam`-derived repos (13 repos):** Severity: High (stale pins `v1.1.0`–`v1.6.1`); Breadth: Critical (13 repos); Cost: Medium (parallel Layer-1 + Layer-2 updates).

**Hard guardrails (`@security` C-5 `CONDITIONAL PASS`, `cross-repo-write-sequence:fleet-rollout-v1.7.1-rc.1-2935214f0b1a`):**
- Zero writes to any of the 22 existing primary checkouts (21 currently dirty); every update executes inside a fresh worktree `<repo>-wt-v171rc1` on branch `chore/agentteams-v1.7.1-rc.1` branched from each repository's verified default branch (`origin/HEAD`, or local `main` for remote-less `healthresearch`).
- Invoke `~/.local/pipx/venvs/agentteams/bin/agentteams` from outside `~/githubrepositories/agentteams` with `--all-surfaces --update --merge --shrink-policy preserve --yes` (never `--overwrite`, `--prune`, or `--bridge-refresh`).
- Verify every updated `toolchain.lock` with `agentteams --verify-toolchain-pin` against `~/.config/agentteams/allowed_signers`, run `agentteams --doctor` and `python -m agentteams.scan` on every worktree, record full results under untracked `tmp/`, and halt commit on any `WARN`/failure.
- Local-only commits on `chore/agentteams-v1.7.1-rc.1`; zero `git push`, `gh pr create`, merge, or `git worktree remove` under this clearance.

## Steps

1. Log `@security` C-5 `CONDITIONAL PASS` and commit this plan + steps CSV (`plans/2026-W51/fleet-rollout-v1.7.1-rc.1.{plan.md,steps.csv}`).
2. Execute Batch 1 in parallel (8 direct/standalone & VisualKnowledge repos): isolated worktrees, pin bumps, `--all-surfaces --update --merge --shrink-policy preserve --yes`, `--verify-toolchain-pin`, `--doctor`, `agentteams.scan`, local branch commits.
3. Execute Batch 2 (`researchteam` upstream): isolated worktree off `origin/main`, bump `toolchain.lock` + `pyproject.toml` extras to `v1.7.1-rc.1` (`2935214f0b1aea5685b9c58effd2efc0c74c0e1a`), update surfaces, verify gates, local branch commit.
4. Execute Batch 3 in parallel (13 `researchteam`-derived repos): isolated worktrees off each repo's default branch, bump `toolchain.lock` where present, Layer-1 `agentteams` update + Layer-2 `researchteam update --layer2-only` from the updated `researchteam` worktree, verify `--verify-toolchain-pin`, `--doctor`, `agentteams.scan`, local branch commits.
5. Verify pre/post `git status --porcelain` is unchanged across all 22 primary checkouts and write untracked summary log to `tmp/by-week/2026-W51/fleet-rollout-v1.7.1-rc.1-results.json`.

## Acceptance

- All 22 primary checkouts have identical pre- and post-run `git status --porcelain` (zero accidental mutations).
- Every eligible repo has a clean local branch `chore/agentteams-v1.7.1-rc.1` in `<repo>-wt-v171rc1` with updated agent surfaces, verified `toolchain.lock` pin (`--verify-toolchain-pin` exit 0), `--doctor` exit 0, and 0 high-severity S-1/S-8 scan findings.
- Any repo hitting a warning, bridge guard, or `--doctor` failure is explicitly halted without commit and listed for operator review.
- Zero remote pushes, PR creations, merges, or worktree deletions performed without a separate post-audit clearance.
