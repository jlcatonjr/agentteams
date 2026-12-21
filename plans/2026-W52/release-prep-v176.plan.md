---
type: plan
date: 2026-12-21
week: 2026-W52
topic: agentteams v1.7.6 release preparation (immutable tag after v1.7.5 tag-ruleset block)
state: closed
outcome: "Prepared release-prep/1.7.6 in isolated worktree; verified clean-tree --local-ci; handed off to operator for PR merge and SSH-signed v1.7.6 tag."
supersedes: plans/2026-W52/release-prep-v175.plan.md
---

# Plan: AgentTeams `v1.7.6` Release Preparation

- **Date:** 2026-12-21 (`2026-W52`)
- **Branch:** `release-prep/1.7.6` (from `origin/main` `1b430bba`)
- **Context:** `v1.7.5` was accidentally tagged on `c91554f0` before PR #848 merged, and GitHub's tag-protection ruleset (`GH013`) properly enforces tag immutability. Cut `v1.7.6` cleanly from `origin/main` (`1b430bba`).

## Design

1. **Bump Release Version & Literals to `1.7.6` / `v1.7.6`**
   - *Severity:* High (required so the immutable signed tag `v1.7.6` matches `pyproject.toml`, `capability_hints.py`, docs, and landing pages).
   - *Breadth:* Medium (14 release files).
   - *Cost:* Low.
   - *Expected Net Benefit:* High.
2. **Document `1.7.6` in `CHANGELOG.md` & Verify via `--local-ci`**
   - *Severity:* High (records why `v1.7.6` supersedes the mis-pointed `v1.7.5` tag and verifies all 5 local-CI checks).
   - *Breadth:* Medium.
   - *Cost:* Low.
   - *Expected Net Benefit:* High.

## Steps

1. Branch `release-prep/1.7.6` from `origin/main` (`1b430bba`).
2. Bump version, `LAST_RELEASE_TAG`, docs/landing literals, and `CHANGELOG.md` to `1.7.6` / `v1.7.6` and rebuild `docs_src/landing/api-cli-index.json`.
3. Commit `chore(release): 1.7.6` on `release-prep/1.7.6` and verify with `agentteams --local-ci --allow-dirty`.
4. Hand off to operator to push `release-prep/1.7.6`, open/merge PR -> `main` after CI green, and cut SSH-signed `v1.7.6`.

## Acceptance

- All release literals (`v1.7.6` / `1.7.6`) pass `test_docs_release_literals.py` and `test_landing_index.py`.
- `agentteams --local-ci --allow-dirty` passes 5/5 checks.
- No pushes/merges to `main`/`master`/`release/*` or tag signing performed without live operator approval.
