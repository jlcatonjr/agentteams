---
type: plan
date: 2026-12-21
week: 2026-W52
topic: agentteams v1.7.5 final release preparation
state: closed
outcome: "Prepared release-prep/1.7.5 with version 1.7.5, CHANGELOG, release literals, and landing index; paused for live operator PR/merge to main and SSH-signed v1.7.5 tag."
supersedes:
---

# Plan: AgentTeams `v1.7.5` Final Release Preparation

- **Date:** 2026-12-21 (`2026-W52`)
- **Branch:** `release-prep/1.7.5` (from `dev` / `v1.7.5-rc.5` `42b4d82c`)
- **Source Request:** `infrastructure-management` message `20261221T164630Z-2a5a0ee86aa3b` (`handoff_id: 2026-W51-agentteams-v175-auto-reception-wiring-fix`, live host soak of SSH-signed `v1.7.5-rc.5` 100% PASS)

## Design

Prepare the final `1.7.5` release commit on `release-prep/1.7.5` matching the `chore(release): 1.7.4` (`532d6052`) release-literal and changelog contract:

1. **Release Version & Literals (`pyproject.toml`, `capability_hints.py`, docs & landing pages)**
   - *Severity:* High (required by `test_docs_release_literals.py`, `test_install_source_guard.py`, and `test_landing_index.py`).
   - *Breadth:* Medium (14 files).
   - *Cost:* Low.
   - *Expected Net Benefit:* High.
2. **Changelog & Verification (`CHANGELOG.md`, `build_landing_index.py`, tests & `--local-ci`)**
   - *Severity:* High (documents F1–F3, live-soak A–C, G1–G5, and G3b shipped in `v1.7.5` and verifies all release gates).
   - *Breadth:* Medium.
   - *Cost:* Low.
   - *Expected Net Benefit:* High.

## Steps

1. Claim `20261221T164630Z-2a5a0ee86aa3b` and branch `release-prep/1.7.5` from `dev` (`42b4d82c`).
2. Update `pyproject.toml`, `CHANGELOG.md`, `agentteams/capability_hints.py`, docs/landing release literals, and regenerate `docs_src/landing/api-cli-index.json`.
3. Run release-literal, install-source, landing-index, and coord tests plus clean-room `agentteams --local-ci`.
4. Commit `chore(release): 1.7.5` on `release-prep/1.7.5`, ack `20261221T164630Z-2a5a0ee86aa3b`, reply on the bus, and hand off to the operator for PR/merge to `main` and SSH-signed `v1.7.5` tag.

## Acceptance

- All release literals (`v1.7.5` / `1.7.5`) pass `tests/test_docs_release_literals.py`, `tests/test_install_source_guard.py`, and `tests/test_landing_index.py`.
- `CHANGELOG.md` includes `## [1.7.5] - 2026-12-21` covering F1–F3, A–C, G1–G5, and G3b.
- Clean-room `agentteams --local-ci` passes 5/5 checks.
- No pushes/merges to `main`, `master`, or `release/*` and no tag signing performed without live operator approval.
