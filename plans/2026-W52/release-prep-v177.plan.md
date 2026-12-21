---
type: plan
date: 2026-12-21
week: 2026-W52
topic: release prep v1.7.7
state: closed
outcome: Cut release-prep/1.7.7 from origin/dev (6f0f4417), bumped version and release literals to 1.7.7, promoted CHANGELOG.md, verified 5/5 clean-tree local-ci, pushed release-prep/1.7.7, and opened the release PR into main.
supersedes:
---
# Plan: Release Prep `v1.7.7` (`release-prep/1.7.7` → `main`)

## Design

Prepare the `v1.7.7` release PR into `main` from `origin/dev` (`6f0f4417`, `v1.7.7-rc.2`), bundling H1–H5, default-on automated coordination, feature catalog, guided onramp, Message Bus landing tab / Explorer doc sync (PR #850), and supervisor-brokered Mode 2B + CWE-918 loopback proxy (PR #851). Do NOT merge to `main` or sign/push the `v1.7.7` tag without live operator approval.

## Steps

1. Cut `release-prep/1.7.7` from `origin/dev` (`6f0f4417`).
2. Bump version in `pyproject.toml`, `agentteams/capability_hints.py`, and release-literal docs to `1.7.7`, promote `CHANGELOG.md`, and regenerate `docs_src/landing/api-cli-index.json` / `agentteams.1`.
3. Run 5/5 clean-tree `agentteams --local-ci` and verify `api_impact` / `plan_header`.
4. Push `release-prep/1.7.7`, open PR into `main`, and send signed `ML-DSA-87` reply on thread `2026-W51-agentteams-v177-release-prep-go`.

## Acceptance

- `pyproject.toml` and `LAST_RELEASE_TAG` set to `1.7.7` / `v1.7.7`; `CHANGELOG.md` has `## [1.7.7] - 2026-12-21`.
- Clean-tree `agentteams --local-ci` passes 5/5 checks.
- Release PR into `main` is open and reported to `infrastructure-management` on `2026-W51-agentteams-v177-release-prep-go`.
