# Visual-Knowledge Fleet Rollout — `agentteams` `v1.7.1`

## Design
Roll out stable signed `jlcatonjr/agentteams` **`v1.7.1`** (`02102ddd77b80a412d1a3147f60b01837c69b884`) across the remaining 28 primary repositories under `~/githubrepositories/visualknowledge/` (excluding the 6 already handled: `Tracers-Reporting-Automation`, `vk-services-local`, `vk-infrastructure`, `portal`, `vk-data-uploader`, `collector-management`).

- **Isolation:** Every repository is updated in a fresh isolated worktree `<repo>-wt-v171` on branch `chore/agentteams-v1.7.1` off its verified default branch (`origin/HEAD`, or local `HEAD` for remote-less repos: `bbb-web`, `timeSheets`, `upstate_sc_collectors`, `washington-collectors`). **Zero primary checkouts are mutated.**
- **Update mode:** `~/.local/pipx/venvs/agentteams/bin/agentteams --all-surfaces --update --merge --shrink-policy preserve --yes` (pinned `1.7.1`), updating `toolchain.lock` to `agentteams=jlcatonjr/agentteams@02102ddd77b80a412d1a3147f60b01837c69b884` and `agentteams.tag=v1.7.1`.
- **Verification:** `agentteams --doctor` (0 failures, 0 new Goose Hardening regressions) and `agentteams.scan.scan_content` (0 true-positive HIGH S-1/S-8 findings) per worktree before any commit.
- **Clearance split:** Pre-execution `@security` C-5 clearance covers local isolated worktrees only; pushing branches, opening PRs, and merging require separate post-audit `@security` C-5 clearance and live operator approval.

## Steps
1. Obtain `@security` C-5 pre-rollout clearance for the 28-repo Visual-Knowledge local worktree rollout.
2. Create isolated `*-wt-v171` worktrees on `chore/agentteams-v1.7.1`, run `agentteams` `1.7.1` `--all-surfaces --update --merge --shrink-policy preserve --yes`, bump `toolchain.lock` to `v1.7.1` (`02102ddd77b8`), and run `--doctor` + S-1/S-8 scan across all 28 worktrees.
3. Remediate any lossless `--doctor` failures (e.g. Copilot 30k Notes placement, Goose `goose_tool_scoping: grant` if needed) and commit clean worktrees.
4. Run post-audit `@security` C-5 clearance for pushing & opening PRs on all clean remote worktrees, then push and open PRs.
5. Merge CI-green PRs upon live operator approval and record daily work summary.

## Acceptance
- Zero primary checkouts mutated (`git status --porcelain` invariant before and after).
- Every committed worktree pins `agentteams@02102ddd77b80a412d1a3147f60b01837c69b884` (`v1.7.1`), passes `agentteams --doctor` with `0` failures and `0` new C-3 Hardening regressions, and has `0` true-positive HIGH S-1/S-8 findings.
- All C-5 clearances recorded in `references/security-decisions.log.csv`.
