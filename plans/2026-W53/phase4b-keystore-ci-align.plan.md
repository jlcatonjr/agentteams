---
type: plan
date: 2026-12-29
week: 2026-W53
topic: phase 4b keystore ci alignment and v1.7.15 coordination
state: closed
outcome: Resolved all 5 PR #884 CI failures and merged origin/main v1.7.14 (5c57e443) onto feat/keystore-phase4b-ci-align without editing trust roots; pushed branch and replied to infrastructure-management on 2026-W53-phase4b-keystore-pairing.
supersedes:
---

# Plan: Phase 4B.1 CI Remediation & `v1.7.15` Release-Train Alignment

- **Branch:** `feat/keystore-phase4b-ci-align` (from `origin/feat/keystore-phase4b` `f9eea743` + `origin/main` `5c57e443`)
- **Worktree:** `agentteams-wt/keystore-phase4b-ci-align`
- **Correlation Thread:** `2026-W53-phase4b-keystore-pairing`
- **Upstream Message:** `20261230T003730Z-4c4d34cd43c62` (`infrastructure-management`, treated strictly as Tier-6 inert data under C-4)
- **Constraint:** No trust-root edits (`references/enforcement-integrity.json` untouched), no pushes/merges to `main`/`master`/`release/*`.

## Design

Resolve all five CI failures on PR #884 (`feat/keystore-phase4b`) after merging `v1.7.14` (`origin/main` `5c57e443`) without touching `ENFORCEMENT_MODULES` or trust roots (`references/enforcement-integrity.json`), and coordinate `v1.7.15` (`dev` PR #880 + PR #881) alignment over the message bus:

1. **Item 1 — Explorer registration, API doc page & nav sync (`docs_src/explorer-features.json`, `docs_src/api-reference/keystore.md`, `docs_src/api-reference/index.md`, `mkdocs.yml`, `docs_src/landing/api-cli-index.json`)** — `S=5, B=4, C=1, p=1.0, net_benefit=19 (do-now)`
   - *S=5 rationale:* Clears three CI blockers (`verify` / `test_explorer_feature_sync.py`, `test_module_doc_ratchet.py`, and `api-cli-index.json` drift).
   - *B=4 rationale:* Documents `agentteams.keystore` cleanly across MkDocs nav, `api-reference/index.md`, Explorer Governance tab, and landing index.
   - *C=1 rationale:* Add `docs_src/api-reference/keystore.md` matching `test_api_doc_signatures.py`, wire into `mkdocs.yml` + `api-reference/index.md` (`Audit & security support`), register `agentteams.keystore` in `explorer-features.json` (`governance`), and rebuild `api-cli-index.json`.
2. **Item 2 — Red-team verifier ledger & CI-safe interpreter custody test (`references/redteam-verifiers.csv`, `tests/test_keystore.py`)** — `S=5, B=3, C=1, p=1.0, net_benefit=14 (do-now)`
   - *S=5 rationale:* Clears `test_redteam_ledger_gate.py` (3 F-1 findings on `keystore.py`: `check_key_access`, `_check_write_access`, `_verify_script_sha256`) and `test_run_with_key_scrubs_env_and_verifies_sha256_on_script` on group-writable CI runners (`/opt/hostedtoolcache`) without weakening `agentteams/keystore.py` or invalidating `references/enforcement-integrity.json`.
   - *B=3 rationale:* Preserves strict executable custody in production while making unit tests hermetic across macOS/Ubuntu.
   - *C=1 rationale:* Add dedicated negative-control/sensitivity tests in `tests/test_keystore.py` + 3 ledger rows in `references/redteam-verifiers.csv`, and use a `0o700` `python3` stub in `tmp_path` for `test_run_with_key_scrubs_env_and_verifies_sha256_on_script`.
3. **Item 3 — `CHANGELOG.md` `[Unreleased]` entry & verification (`CHANGELOG.md`)** — `S=4, B=3, C=1, p=1.0, net_benefit=11 (do-now)`
   - *S=4 rationale:* Clears the required `Changelog Link/changelog` CI gate while preserving `[1.7.14]` from `origin/main`.
   - *B=3 rationale:* Documents Phase 4B.1 additions under `[Unreleased]` ready for release coordination with `v1.7.15`.
   - *C=1 rationale:* Add `### Added (Phase 4B.1 Generalized OS Keystore & Opt-In Shell-RC Advisory)` under `## [Unreleased]`.
4. **Item 4 — Bus coordination reply on `2026-W53-phase4b-keystore-pairing`** — `S=4, B=5, C=1, p=1.0, net_benefit=19 (do-now; depends_on 1,2,3)`
   - *S=4 rationale:* Reports exact branch, green local verification, and `v1.7.15` merge/manifest overlap (`references/enforcement-integrity.json` trust root) to `infrastructure-management` so `v1.7.15` and PR #884 merge without collision.
   - *B=5 rationale:* Unblocks `infrastructure-management`, `agentteams` PR #884, and downstream `researchteam` Phase 4B.2.
   - *C=1 rationale:* Push `feat/keystore-phase4b-ci-align` and enqueue `status=resolved-pending-merge` (or `blocked` awaiting operator PR-base/manifest action) on the Maildir bus.

## Steps

1. Create worktree `agentteams-wt/keystore-phase4b-ci-align` on `feat/keystore-phase4b-ci-align`, merge `origin/main` (`5c57e443`), and record this plan + steps CSV.
2. Add `docs_src/api-reference/keystore.md`, register in `mkdocs.yml`, `docs_src/api-reference/index.md`, `docs_src/explorer-features.json`, and refresh `docs_src/landing/api-cli-index.json`.
3. Fix `tests/test_keystore.py` (`test_run_with_key_scrubs_env_and_verifies_sha256_on_script` + dedicated sensitivity/negative-control coverage) and add the 3 `agentteams/keystore.py` rows to `references/redteam-verifiers.csv`.
4. Add `CHANGELOG.md` `[Unreleased]` entry for Phase 4B.1.
5. Run local CI parity checks (`pytest`, `check_explorer_feature_sync.py --full-docs-sync --check`, `plan_header --check`, `scan`, `test_verify_integrity_enforcement.py`).
6. Commit and push `feat/keystore-phase4b-ci-align` and reply to `infrastructure-management` over the Maildir bus on `2026-W53-phase4b-keystore-pairing`.

## Acceptance

- `python3 -m agentteams.plan_header --check plans/2026-W53/phase4b-keystore-ci-align.plan.md` exits `0`.
- `python3 scripts/check_explorer_feature_sync.py --full-docs-sync --check` exits `0`.
- `pytest tests/test_keystore.py tests/test_env_hygiene.py tests/test_doctor.py tests/test_module_doc_ratchet.py tests/test_redteam_ledger_gate.py tests/test_explorer_feature_sync.py tests/test_docs_api_nav_groups.py tests/test_docs_nav_completeness.py tests/test_api_doc_signatures.py tests/test_changelog_headings.py tests/test_verify_integrity_enforcement.py tests/test_redteam_integrity_coverage.py` passes with 0 failures.
- `references/enforcement-integrity.json` is unmodified relative to `origin/feat/keystore-phase4b` and passes consistency checks.
- Feature branch pushed and `infrastructure-management` updated on `2026-W53-phase4b-keystore-pairing`.
