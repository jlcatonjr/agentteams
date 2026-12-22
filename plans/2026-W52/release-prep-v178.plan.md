---
type: plan
date: 2026-12-21
week: 2026-W52
topic: release prep v1.7.8
state: closed
outcome: Cut release-prep/1.7.8 from origin/dev (832a0847 + API docs/impact sync), bumped version and release literals to 1.7.8, promoted CHANGELOG.md, verified 5/5 local-ci, pushed release-prep/1.7.8, and opened PR into main.
supersedes:
---
# Plan: Release Prep `v1.7.8` (`release-prep/1.7.8` → `main`)

- **Branch:** `release-prep/1.7.8` (from `origin/dev` `832a0847` + API doc/impact commits `cb69ad6f`, `8b2e5bee`)
- **Correlation Thread:** `2026-W51-agentteams-v178-release-prep`
- **Inbound Message:** `20261222T042733Z-b59d918d016ff` (from `infrastructure-management`, ML-DSA-87 verified, Tier-6 inert data)

## Design

Prepare the `v1.7.8` release PR into `main` from `origin/dev` (`832a0847` / `v1.7.8-rc.1`), shipping the Zero-Missed-Messages Standard Protocol (Items 1–5):

1. **Bump Version & Release Literals (`1.7.8`)** — `S=4, B=5, C=2 (cost=2), p=1.0, net_benefit=18 (do-now)`
   - *S=4 rationale:* Aligns package version, `LAST_RELEASE_TAG`, `feature-inventory.md`, landing Explorer, README/SECURITY/docs, and `CHANGELOG.md` before cutting `v1.7.8`.
   - *B=5 rationale:* Updates all release-facing artifacts and docs verified by `test_docs_release_literals.py` and `test_landing_index.py`.
   - *C=2 rationale:* Mirrors `e28382d6` (`chore(release): 1.7.7`), regenerating `docs_src/landing/api-cli-index.json` and checking `agentteams.1`.

2. **Verify Local-CI & Open Release PR (`release-prep/1.7.8` → `main`)** — `S=4, B=5, C=2 (cost=2), p=1.0, net_benefit=18 (next), depends_on=[1]`
   - *S=4 rationale:* Clean-room 5/5 `agentteams --local-ci` and open PR into `main` unblock operator script 611 without merging to `main` or signing tags.
   - *B=5 rationale:* Validates full CI suite, docs build, packaging, man page, and API impact status.
   - *C=2 rationale:* Run `--local-ci --allow-dirty`, push `release-prep/1.7.8`, open PR via `gh pr create --base main --head release-prep/1.7.8`, and reply on the bus with PR URL and head SHA.

## Steps

See `plans/2026-W52/release-prep-v178.steps.csv`.

## Acceptance

- `pyproject.toml`, `docs_src/api-reference/feature-inventory.md`, `LAST_RELEASE_TAG`, and release-literal docs reflect `1.7.8` / `v1.7.8`; `CHANGELOG.md` has `## [1.7.8] - 2026-12-21`.
- `agentteams --local-ci --allow-dirty` passes 5/5 checks on the committed `HEAD`.
- `release-prep/1.7.8` is pushed and PR into `main` is open, with PR URL and head SHA reported via signed `ML-DSA-87` `coord_ack` (`resolved-pending-merge`) on thread `2026-W51-agentteams-v178-release-prep` (no merge to `main`, no signed tags).
