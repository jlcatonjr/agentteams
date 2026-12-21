---
type: plan
date: 2026-12-21
week: 2026-W52
topic: v177 default coord reliability and guided onramp
state: closed
outcome: Implemented WS1-WS5 on feat/v177-default-coord-and-onramp with 617 coord/onramp/governance tests passing.
supersedes:
---
# Plan: Default-On Automated Message Bus, H1/H2 Reliability Fixes & Guided Onramp (`agentteams v1.7.7`)

- **Branch:** `feat/v177-default-coord-and-onramp` (from `origin/dev` `689f58e0`, `1.7.7.dev0`)
- **Correlation Thread:** `2026-W51-agentteams-v177-default-coord-and-onramp`
- **Inbound Message:** `20261221T191231Z-3e30445945bbc` (from `infrastructure-management`, ML-DSA-87 verified, Tier-6 inert pointer `~/githubrepositories/infrastructureManagement/references/cross-orchestrator-requests/2026-W51-agentteams-v177-default-coord-and-onramp.md`, `sha256:ff2a942353381921a11e6a0a53fc1f6c15aef2949662b7aafda0220b69d0a811`)
- **Target Prerelease / Release:** `v1.7.7-rc.1` on `dev` (awaiting operator approval before `main`/tag)

## Design

Implement Workstreams 1–5 in descending expected net benefit (subject to `depends_on`), preserving **C-3**, **C-4**, **C-5**, **Rule 11(c)**, **Rule S-1**, and **Rule S-2**:

1. **WS1 — H1 + H2 Daemon Reliability Fixes** — `S=4, B=5, C=2 (cost=2), p=1.0, net_benefit=18 (do-now)`
   - *S=4 rationale:* Dead-port `ls_address` overwrites and swallowed `handoff-error` logs cause silent daemon wakeup failures on Antigravity LS restarts.
   - *B=5 rationale:* Affects every team using Antigravity + `coord_daemon`.
   - *C=2 rationale:* Targeted changes in `_coord_runtime.py`, `coord_agy_hook.py`, `coord.py`, and `coord_daemon.py` plus unit tests.
   - Loopback-only validation (`127.0.0.1`, `::1`, `localhost`) + fast `0.2s` Antigravity LS health probe (`_probe_antigravity_ls_health`) before overwriting any reachable `ls_address` in `.agy-runtime.json` or `active-session.json`; paired `csrf_token` + PID/start-time precedence; opportunistic refresh in `coord.py` (`enqueue`, `inbox`, `claim`, `wait`, `status`) preserving G3b CWD containment; `list_wakeup_endpoint_candidates` sorts reachable endpoints ahead of unreachable ones and prunes dead ports when a newer reachable endpoint exists; `coord_daemon.poll_once` prioritizes surfacing `handoff-error`/`mode2b-error` over earlier `gate_failed` entries and logs structured per-failure diagnostics under a strict Rule S-1 field allowlist.

2. **WS2 — Default-On Automated Cross-Orchestrator Message Bus & Hardened Daemon Defaults** — `S=3, B=5, C=3 (cost=4), p=1.0, net_benefit=11 (do-now)`
   - *S=3 rationale:* Automated bus provisioning and hardened daemon reception currently require manual opt-in flags.
   - *B=5 rationale:* Applies to every team generated or updated with `agentteams`.
   - *C=3 rationale:* Updates `project-description.schema.json`, `cli/parser.py`, `cli/generate.py`, `cli/enable_coord.py`, `_coord_runtime.py`, `coord_daemon.py`.
   - Add `auto_enable_coord` (default `true`) and `coord_receiver` (`mode2b_sandboxed_branch_worker`, `operator_gated_gui_handoff`, `default_handoff_mode`, `encryption_mode`) to `project-description.schema.json`; add `--no-coord` CLI opt-out; auto-run idempotent `enable_coord` during generation with CI/temp-dir/unwritable-`$HOME` guard, no silent `team_id` clobber unless `--force`, and passive/`--update --merge` preservation guard; update `generate_launchd_plist` / `coord_daemon` defaults to `--receiver-mode operator-gated-handoff --receiver-grace-seconds 10.0 --worker-provider auto --encryption-mode optional` (preserving I-1); emit a Rule 11(c)-compliant **Host Readiness Summary** that never executes trust-root edits or `coord keygen`.

3. **WS3 — Machine-Readable Feature Catalog & CI Coverage Gate** — `S=3, B=5, C=3 (cost=4), p=1.0, net_benefit=11 (do-now)`
   - *S=3 rationale:* Over 40 schema feature toggles lack a single machine-readable catalog and CI drift check.
   - *B=5 rationale:* Powers both `--list-features` and guided onboarding across all surfaces.
   - *C=3 rationale:* New `agentteams/feature_catalog.py`, CLI `--list-features [--json]`, and `tests/test_feature_catalog_coverage.py`.
   - Catalog every user-configurable schema toggle across 6 progressive groups (`core_and_surfaces`, `cross_repo_bus`, `security_and_sandboxing`, `git_and_ci`, `knowledge_and_docs`, `mcp_and_recipes`) with `operator_only: true` on `authorized_managers` and `s10_cooldown_deprecated` (plus trust-root/relaxing settings) and enforce 100% coverage of schema booleans/enums/feature-toggles in CI.

4. **WS4 — Guided Onramp (`agentteams-onboard` Skill + `agentteams --onboard` CLI)** — `S=3, B=5, C=4 (cost=8), p=1.0, net_benefit=7 (next), depends_on=[2,3]`
   - *S=3 rationale:* Without a guided onramp, users miss default-on bus setup or risk Rule 11(c) / C-4 mistakes configuring briefs manually.
   - *B=5 rationale:* Covers all agent surfaces (Antigravity, Claude, Codex, Copilot, Goose) plus terminal CLI users.
   - *C=4 rationale:* Canonical skill rendering across surfaces, orchestrator template wiring, interactive `--onboard [--defaults]` CLI, C-4 brief guard, and Rule 11(c) refusal enforcement.

5. **WS5 — Docs, Dashboard Integration, Full Tests & `--local-ci` Verification** — `S=2, B=5, C=3 (cost=4), p=1.0, net_benefit=6 (next), depends_on=[1,2,3,4]`
   - *S=2 rationale:* Aligns user documentation and verifies all new and existing tests, hygiene, API index, and clean-room local CI.
   - *B=5 rationale:* Shared documentation and release-readiness gate across the project.
   - *C=3 rationale:* Doc updates in 3 `docs_src/` guides, unit/integration test suites, integrity manifest/API impact/doc sync checks, and 5/5 `--local-ci`.

## Steps

See `plans/2026-W52/v177-default-coord-and-onramp.steps.csv`.

## Acceptance

- WS1–WS5 unit and integration tests pass (`H1`, `H2`, default-on coord + `--no-coord` + guards, `test_feature_catalog_coverage.py`, `--onboard --defaults`, `agentteams-onboard` skill rendering).
- Code hygiene (`tests/test_code_hygiene.py`, CH-07 `< 1000` lines, CH-24), integrity manifest, API impact/index checks, and `agentteams --local-ci` pass cleanly (5/5).
- `plans/2026-W52/v177-default-coord-and-onramp.plan.md` passes `python -m agentteams.plan_header --check`, work summary is recorded, and `infrastructure-management` receives a Rule S-2 bus reply on `2026-W51-agentteams-v177-default-coord-and-onramp` (without pushing/merging to `main`, `master`, or `release/*` or signing tags).
