---
type: plan
date: 2026-12-22
week: 2026-W52
topic: v179 visualknowledge cascade remediation u1 u6
state: closed
outcome: Implemented VisualKnowledge Cascade Remediation U1-U6 on feat/v179-vk-cascade-u1-u6 (1.7.9.dev0) with full verification.
supersedes:
---

# Plan: `agentteams v1.7.9` — VisualKnowledge Cascade Remediation (`U1`–`U6`)

- **Branch:** `feat/v179-vk-cascade-u1-u6` (off `origin/dev` `b76a40fe`, `1.7.9.dev0`)
- **Correlation Thread:** `2026-W52-agentteams-v179-wave1-execution`
- **Inbound Spec:** `~/githubrepositories/infrastructureManagement/references/cross-orchestrator-requests/2026-W52-agentteams-v179-vk-cascade-u1-u6.md` (`sha256: 368dc77ad8651a1bdb9a884442d924370321a2c46dc2fd0510f145f268474a22`)

## Design

Implement `U1`–`U6` in descending expected net benefit (subject to `depends_on`), deferring `CHANGELOG.md` and SVG regeneration to the final rebase so M4 can serialize cleanly:

1. **U6 — `--doctor` Surface-Drift FAIL Escalation & `--all-surfaces` Parity (`agentteams/cli/all_surfaces_switch.py`, `tests/test_all_surfaces_update.py`)** — `S=5, B=5, C=1 (cost=1), p=1.0, net_benefit=24 (do-now)`
   - *S=5 rationale:* Multi-surface version drift silently broke `.claude/CLAUDE.md` vs `.github/copilot-instructions.md` parity without failing `--doctor`.
   - *B=5 rationale:* Applies to every multi-surface repository checked by `--doctor` and updated by `--all-surfaces`.
   - *C=1 rationale:* Escalate `surface_version_drift_lines` from `WARN` (`0` fails) to `FAIL` (`1` fail) when 2+ installed surfaces diverge in `agentteams_version` or have missing/corrupt build logs, and verify single-pass `--all-surfaces --update --merge` convergence and parity.

2. **U1 — `--framework agents-md` Safe Adoption of Fenced Root `AGENTS.md` (`agentteams/frameworks/_agents_md_ownership.py`, `references/enforcement-integrity.json`)** — `S=5, B=4, C=2 (cost=2), p=1.0, net_benefit=18 (do-now)`
   - *S=5 rationale:* Unblocks `--framework agents-md --update --merge` on repos whose root `AGENTS.md` carries agentteams template fences without a neutral marker.
   - *B=4 rationale:* Governs every repo adopting `--framework agents-md` over a legacy or cross-surface fenced `AGENTS.md`.
   - *C=2 rationale:* Adopt `FENCED` files in `agents_md_decision` when they carry non-framework-owned agentteams template fences (matching `goose_agents_md_decision`, carrying `CO_OWNER_FENCE_IDS`, preserving user text outside fences, while continuing to leave hand-written and pointer-only files untouched) and refresh `references/enforcement-integrity.json`.

3. **U3 — Antigravity `24,000 B` Governance Budget & Safe Reordering on `--update --merge` (`agentteams/emit.py`, `agentteams/agents_md_order.py`)** — `S=4, B=5, C=2 (cost=2), p=1.0, net_benefit=18 (do-now)`
   - *S=4 rationale:* Ensures governance fences (`constitutional_core`, `constitutional_rules_baseline`, `toolchain_group_rule`, `github_management_rule`, `dev_merge_rule`, `session_work_rule`, `governed_workspace_term`) sit inside Antigravity's first `24,000 B` even after `--update --merge` on older out-of-order `AGENTS.md` files.
   - *B=5 rationale:* Protects every Antigravity session reading a merged root `AGENTS.md`.
   - *C=2 rationale:* Reuse `agents_md_order.reorder` + `verify_reorder` automatically during `AGENTS.md` merge when existing governance fences overrun `24,000 B` and reordering safely places them within budget without truncating guarded rules.

4. **U2 — Extended Reference-Mode Projection into `AGENTS.md` (`agentteams/rules_projection.py`)** — `S=5, B=4, C=3 (cost=3), p=1.0, net_benefit=17 (do-now)`
   - *S=5 rationale:* Brings oversized `AGENTS.md` files (e.g. `48.5 KB` with extensions, layout, and project-local `cm_*` fences) safely below Codex's `32,768 B` FAIL limit without hand edits.
   - *B=4 rationale:* Applies to all multi-surface repos using `rules_projection` / `--sync-project-rules` with rich local instruction sections.
   - *C=3 rationale:* Extend `rules_projection.project` (when `provider == "codex"` and `AGENTS.md` remains over `CODEX_BUDGET_BYTES`) to project `## Project Constitutional Rules (extensions)`, `## Project Layout`, and project-local fenced blocks (e.g. `cm_*`) verified present in the authoritative source file as hash-checked `PROJECTED-SECTION` reference blocks (pointer + TOC summary).

5. **U4 — Gate Emitted `ref-*.md` Tool References (`agentteams/schemas/project-description.schema.json`, `agentteams/feature_catalog.py`, `agentteams/ingest.py`, `agentteams/analyze_tools.py`, `agentteams/analyze.py`)** — `S=4, B=4, C=2 (cost=2), p=1.0, net_benefit=14 (do-now)`
   - *S=4 rationale:* Prevents backend-only repos from receiving irrelevant front-end `ref-*.md` files (`Vue`, `PrimeVue`, `axios`, etc.).
   - *B=4 rationale:* Benefits every repo with sub-package manifests or explicit tool-doc scoping.
   - *C=2 rationale:* Add optional `reference_tools` brief config (`exclude`, `include_only`, `declared_only`, `exclude_manifests`) in schema + feature catalog, tag manifest-scanned tools in `ingest.py`, and filter in `detect_reference_tools`.

6. **U5 — Multi-Surface Verification of `auto_merge_on_green_ci: false` & Full Parity Suite (`tests/test_v179_vk_cascade_u1_u6.py`)** — `S=4, B=4, C=1 (cost=1), p=1.0, net_benefit=15 (do-now), depends_on=[1,2,3,4,5]`
   - *S=4 rationale:* Confirms `auto_merge_on_green_ci: false` suppresses `_AUTO_MERGE` across all surfaces and verifies end-to-end VK parity acceptance criteria.
   - *B=4 rationale:* Covers all 7 rendered surfaces, `--doctor`, `--sync-project-rules`, and `--all-surfaces`.
   - *C=1 rationale:* Add comprehensive unit and integration tests covering U1–U6, `.claude/CLAUDE.md` == `.github/copilot-instructions.md` byte-identical parity, `AGENTS.md <= 32,768 B` with governance inside `24,000 B`, and `--doctor` exit 0.

## Steps

See `plans/2026-W52/v179-vk-cascade-u1-u6.steps.csv`.

## Acceptance

- All U1–U6 requirements implemented and verified in `tests/test_v179_vk_cascade_u1_u6.py` and existing test suites.
- `python3 -m agentteams.plan_header --check` passes on `plans/2026-W52/v179-vk-cascade-u1-u6.plan.md`.
- `.claude/CLAUDE.md` == `.github/copilot-instructions.md` byte-identical parity, `--doctor` 0 FAILs after `--all-surfaces`, and `AGENTS.md <= 32,768 B` with governance inside first `24,000 B` verified in tests.
- Full `pytest`, `--check-docs-sync`, and `5/5 --local-ci` PASS on clean `feat/v179-vk-cascade-u1-u6` (deferring `CHANGELOG.md` and SVG regeneration to final rebase).
- Signed bus completion report sent to `infrastructure-management` (`orchestrator`) on `2026-W52-agentteams-v179-wave1-execution`.
