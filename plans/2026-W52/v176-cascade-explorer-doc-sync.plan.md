---
type: plan
date: 2026-12-21
week: 2026-W52
topic: v1.7.6 forward-merge, surface sync, and Obsidian Explorer/API doc sync P1-P3 with Message Bus tab
state: closed
outcome: Forward-merged v1.7.6 into dev branch (1.7.7.dev0), synced all 4 surfaces to v1.7.6, added Message Bus tab, and shipped P1-P3 Explorer/API Doc Sync.
supersedes:
---

# Plan: v1.7.6 Forward-Merge, Surface Sync & Obsidian Explorer / API Doc Sync (P1–P3 + Message Bus Tab)

- **Date:** 2026-12-21 (`2026-W52`)
- **Branch:** `feat/v176-sync-explorer-bus-tab` (from `origin/dev` at `cd943643`, preserving PR #844)
- **Source Requests:**
  - `infrastructure-management` message `20261221T181323Z-6d5828cce4a16` (`handoff_id: 2026-W51-v176-fleet-pin-cascade`)
  - Cross-orchestrator spec `~/githubrepositories/infrastructureManagement/references/cross-orchestrator-requests/2026-W51-obsidian-explorer-and-api-doc-auto-sync.md` (`handoff_id: 2026-W51-obsidian-explorer-doc-sync`, sha256 `102c552cdeeaf9655ca1d85507d6a0428bfa0940c5821d5a3da114f7c0505c03`)

## Design

Execute the `v1.7.6` cascade on a new feature branch off `origin/dev` (`cd943643`), merging signed release `v1.7.6` (`2e69ac7c`) while preserving PR #844, bumping `dev` to `1.7.7.dev0`, re-rendering `agentteams`'s own four surfaces under `v1.7.6` (with zero trust-root changes), and implementing the module-level Explorer/API Doc Sync protocol (P1–P3) plus the dedicated Obsidian Signal `Message Bus` tab.

### Net-Benefit Prioritization (per `references/net-benefit-prioritization.reference.md`)

| Item | Summary | S | B | C | p | Expected Benefit | Net Benefit | Band | `depends_on` | Rationale |
|---|---|---|---|---|---|---|---|---|---|---|
| `FWD-1` | Forward-merge `v1.7.6` (`2e69ac7c`) into feature branch off `dev` (`cd943643`) & bump `pyproject.toml` to `1.7.7.dev0` | 4 | 5 | 2 | 1.0 | 20.0 | 18.0 | `do-now` | — | `dev` lags signed `v1.7.6` and advertises stale `1.7.5.dev0`; unblocks all downstream CI and surface work. |
| `SURF-1` | Re-render `agentteams`'s 4 installed surfaces under `v1.7.6` (`--all-surfaces --update --merge`) | 3 | 4 | 2 | 1.0 | 12.0 | 10.0 | `do-now` | `FWD-1` | Local surfaces currently stamp `1.7.2` instead of `v1.7.6`; re-render aligns all 4 surfaces without touching trust roots. |
| `BUS-1` | Add dedicated `Message Bus` tab (`data-view="bus"` / `#view-bus`) to `docs_src/landing/{index.html,runtime.mjs,controller.mjs}` | 3 | 4 | 3 | 1.0 | 12.0 | 8.0 | `next` | `FWD-1` | Major `agentteams-coord` E2EE/sandboxing/D1–D3C subsystem lacks a dedicated landing view; required before P3 tab manifest checks pass (effective rank inherited from `SYNC-P3`). |
| `SYNC-P3` | Implement reusable `agentteams/explorer_sync.py`, `--check-docs-sync`, `scripts/check_explorer_feature_sync.py`, `docs_src/explorer-features.json` & template propagation | 4 | 5 | 3 | 1.0 | 20.0 | 16.0 | `do-now` | `BUS-1` | Prevents unregistered subsystems and stale explorer indices across `agentteams` and downstream fleet repos (`baseagent`, `researchteam`, `mathagents`). |
| `SYNC-P1` | Harden `.github/workflows/docs.yml` with `pull_request` (to `main`), `release: [published]`, index/parity/feature-sync & exposure gates | 4 | 4 | 2 | 1.0 | 16.0 | 14.0 | `do-now` | `SYNC-P3` | Enforces freshness, parity, feature-sync, and public-site exposure gates on every PR and release hitting `main` (never `dev`). |
| `SYNC-P2` | Add `.github/workflows/docs-sync-on-merge.yml` (auto-sync PR on `main`/`release` + `docs-feature-sync` issue) & reusable local pre-release check | 3 | 4 | 2 | 1.0 | 12.0 | 10.0 | `do-now` | `SYNC-P3` | Automates post-merge/post-release explorer synchronization without bypassing branch protection on `main`. |

## Steps

1. **`FWD-1`**: Merge `v1.7.6` (`2e69ac7c`) into `feat/v176-sync-explorer-bus-tab` (preserving PR #844 `cd943643`), merge `CHANGELOG.md` cleanly (keeping `[1.7.6]`/`[1.7.5]`/`[1.7.4]` and PR #844 `[Unreleased]`), bump `pyproject.toml` to `1.7.7.dev0`, and verify `LAST_RELEASE_TAG = "v1.7.6"`.
2. **`SURF-1`**: Run `agentteams --all-surfaces --description .github/agents/_build-description.json --project . --update --merge --yes --no-scan --security-offline` (with `v1.7.6` pipx binary) and verify all 4 `references/build-log.json` files report `1.7.6` with zero trust-root modifications.
3. **`BUS-1`**: Implement dedicated `Message Bus` tab (`data-view="bus"` / `#view-bus`) in `docs_src/landing/index.html`, `docs_src/landing/runtime.mjs`, and `docs_src/landing/controller.mjs` (covering `enc_version=3` PQ-HPKE `x25519-mlkem768` + `ML-DSA-87`, `R1`–`R4` / I-1 & I-2 Seatbelt/bwrap confinement, `D1`–`D3C` 6-gate `operator-gated-handoff`, Mode 2B OS-sandboxed worker, `orchestrator-only` guard, interactive SVG flow diagram + policy simulator, glossary terms, command palette items, and `v1.7.6` release tags).
4. **`SYNC-P3`**: Implement `agentteams/explorer_sync.py`, `agentteams/cli/docs_sync_switch.py` (`--check-docs-sync`, keeping `cli/app.py` under CH-07 ceiling), `scripts/check_explorer_feature_sync.py`, `docs_src/explorer-features.json`, and reusable template/script assets in `agentteams/templates/universal/` for downstream `--update --merge` propagation.
5. **`SYNC-P1` & `SYNC-P2`**: Update `.github/workflows/docs.yml` (adding `pull_request` to `main`, `release: [published]`, `build_landing_index.py --check`, `check_api_doc_parity.py --check`, `check_explorer_feature_sync.py`, `check_docs_site.py`, and exposure scan without triggering on `dev`) and add `.github/workflows/docs-sync-on-merge.yml` (with `chore/docs-explorer-sync` PR and `docs-feature-sync` issue on `main` / `release`).
6. **`VERIFY-1`**: Regenerate `docs_src/landing/api-cli-index.json` and `agentteams.1`, add unit tests in `tests/test_explorer_feature_sync.py` and update `tests/test_landing_index.py`, run `pytest`, `mkdocs build --strict`, `scripts/build_docs_site.sh`, and `agentteams --check-docs-sync`, then close plan, commit on feature branch, and reply on the bus.

## Acceptance

- `git merge-base --is-ancestor 2e69ac7c HEAD` and `git merge-base --is-ancestor cd943643 HEAD` both succeed; `pyproject.toml` declares `version = "1.7.7.dev0"`.
- All 4 installed agent surfaces (`.github/agents`, `.claude/agents`, `.goose/recipes`, `.agents`) report `agentteams_version: "1.7.6"` in `references/build-log.json`, with zero changes to trust roots (`authorized-managers.txt`, signing keys, `security-decisions.log.csv`, constitution).
- `docs_src/landing/` includes a working, accessible `Message Bus` tab (`data-view="bus"`, `#view-bus`), interactive diagram/simulator, and glossary parity.
- `docs_src/explorer-features.json`, `agentteams/explorer_sync.py`, `scripts/check_explorer_feature_sync.py`, and `agentteams --check-docs-sync` pass fail-closed checks; `.github/workflows/docs.yml` and `.github/workflows/docs-sync-on-merge.yml` pass `tests/test_branch_model.py` (never triggering on `dev`).
- `scripts/build_landing_index.py --check`, `scripts/check_api_doc_parity.py --check`, `scripts/check_explorer_feature_sync.py`, `scripts/build_docs_site.sh`, and targeted `pytest` suites pass with zero regressions.
