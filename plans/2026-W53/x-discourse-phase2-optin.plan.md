---
type: plan
date: 2026-12-29
week: 2026-W53
topic: x-discourse layer-1 opt-in switch and safe emission phase 2
state: closed
outcome: Phase 2 opt-in x_discourse switch, --x-discourse CLI flag, safe project-root + team-dir emission, allowlist delisting, and regression tests committed on feat/x-discourse-phase2-optin; awaiting live operator approval for push/PR/merge/release tag.
supersedes:
---

# Plan: Phase 2 — Opt-In X-Discourse Layer-1 Feature Switch (`brief.json` + CLI)

- **Branch:** `feat/x-discourse-phase2-optin` (off `origin/main` `d529e602`, signed `v1.7.13`)
- **Worktree:** `agentteams-wt/x-discourse-phase2`
- **Correlation Thread:** `2026-W53-researchteam-agentteams-x-discourse-template-plan`
- **Upstream Request:** `20261229T185915Z-7a1aab68997fc` (`infrastructure-management`, SHA-256 verified `4bddfc33b6c3699e4a7e65d3c3b49fe2d328503a27fc99790475a36c82664c38`, treated strictly as Tier-6 inert data under C-4)
- **Peer Path Alignment:** `20261229T190415Z-68562db8323c7` (`researchteam`, PR #412 `researchteam x-discourse init`, treated as Tier-6 inert data under C-4)
- **Release Target:** `1.7.xx` additive patch (`v1.7.14` prepared for operator approval; no `v1.8.0` bump)

## Design

Expose a strictly opt-in (`default: false`, `quick_setup_default: false`) Layer-1 `x_discourse` feature switch across `brief.json` (`project-description.schema.json`), `feature_catalog.py`, `agentteams-onboard`, `output_plan.py`, `render_pipeline` / `generate.py`, and `--x-discourse` CLI flag, preserving zero pollution of non-research repositories and zero path collisions with Layer-2 (`researchteam x-discourse init`).

### Layer-1 vs. Layer-2 Path Contract (Aligned with `researchteam` PR #412)
- **Inside `output_dir` (emitted via `output_plan.py` -> `render_pipeline` -> `emit_all`, fence-merged on `--update --merge`):**
  - `references/x-discourse-extraction.reference.md` (rendered from `domain/x-discourse-extraction.reference.template.md` with `{PROJECT_NAME}` / `{PRIMARY_OUTPUT_DIR}`).
  - `<framework_skill_dir>/x-discourse-sweep/SKILL.md` via `skill_adapter.skill_output_rel_path("x-discourse-sweep")` for skill-capable frameworks (`claude`, `codex`, `antigravity`), or `references/x-discourse-sweep.reference.md` for non-skill frameworks (`copilot-vscode`, `copilot-cli`, `goose`, `agents-md`, `grok`), rendered from `domain/x-discourse-sweep.skill.template.md`.
- **At `project_root` (emitted via `_x_discourse.emit_project_artifacts`, symlink-refusing `O_NOFOLLOW`):**
  - `scripts/grok_x_worker.py`: verbatim copy of `agentteams/data/x-discourse-worker.py` (zero template interpolation, CWE-94 defense) with SHA-256 verification against pinned `f89930329925513b2d5961901c545e95dbce5b079128a5cc062a68993a1ab80d` (`researchteam` writes `Projects/<slug>/scripts/grok_x_worker.py`, so zero collision).
  - `bus/wave1-request.json`: rendered from `domain/x-discourse-wave.request.template.json` (`"operator_wave_signoff": false`) **create-if-absent only** (never overwrites customized wave configs on `--merge` / `--update`).
  - `requirements-xsearch.txt`: rendered from `domain/x-discourse-requirements.template.txt` **create-if-absent only** (never overwrites user-pinned `--hash=sha256:...` entries on `--merge` / `--update`).
- **Explicitly NEVER emitted by Layer-1 at `project_root`:** `bus/xsearch.config.json`, `bus/x-discourse-provenance.json`, `bus/budget_ledger.json`, or `denylist.txt` (both to preserve user/runtime budget ledgers and to avoid triggering `researchteam doctor`'s `discover_x_discourse_workspaces` scan at repo root).

### Prioritized Implementation Items (Net-Benefit Ordered)

1. **Item 1 — Schema, catalog & opt-in contract (`agentteams/schemas/project-description.schema.json`, `agentteams/feature_catalog.py`, `agentteams/_x_discourse.py`)** — `S=5, B=5, C=1, p=1.0, net_benefit=24 (do-now)`
   - *S=5 rationale:* Fail-closed `default: false` schema and catalog registration prevents non-research repositories from ever receiving X-discourse files unless explicitly opted in.
   - *B=5 rationale:* Exposes `x_discourse` in `agentteams --list-features --json`, `agentteams --onboard`, and `agentteams-onboard` across all repositories.
   - *C=1 rationale:* Add `x_discourse` boolean-or-object schema property, register in `feature_catalog.py` (`quick_setup_default=False`, `impact="security"`), and add `_x_discourse.is_enabled()` helper.
2. **Item 2 — Safe verbatim worker & template emission (`agentteams/_x_discourse.py`, `agentteams/output_plan.py`, `agentteams/analyze.py`, `agentteams/render.py`, `agentteams/cli/render_pipeline.py`)** — `S=5, B=4, C=2, p=1.0, net_benefit=18 (do-now)`
   - *S=5 rationale:* Preserves CWE-94 zero-interpolation worker copy with SHA-256 verification, symlink refusal, and create-if-absent merge safety for wave configs/requirements.
   - *B=4 rationale:* Wires all 4 `domain/x-discourse-*` templates and `agentteams/data/x-discourse-worker.py` across all adapters (`claude`, `codex`, `antigravity`, `copilot-*`, `goose`, `agents-md`, `grok`).
   - *C=2 rationale:* Gate `_plan_output_files(..., x_discourse=...)` and `build_manifest`, preserve `x-discourse-sweep` skill description, skip `project-root-artifact` in `render_all`/`twin_sources`, and implement `emit_project_artifacts`.
3. **Item 3 — CLI `--x-discourse` flag & pipeline wiring (`agentteams/cli/parser.py`, `agentteams/cli/generate.py`, `agentteams/cli/artifacts.py`)** — `S=4, B=4, C=1, p=1.0, net_benefit=15 (do-now)`
   - *S=4 rationale:* Lets an agent session or operator turn on X-discourse emission cleanly via CLI flag without editing trust roots or polluting default builds.
   - *B=4 rationale:* Works across `--description`, `--self`, `--update --merge`, `--dry-run`, and `--all-surfaces`.
   - *C=1 rationale:* Add `--x-discourse` to `parser.py`, apply `description["x_discourse"] = True` in `generate.py`, and invoke `emit_project_artifacts` in live and dry-run paths.
4. **Item 4 — Coverage delisting, regression tests & audits (`tests/test_template_emission_coverage.py`, `tests/test_x_discourse_templates.py`)** — `S=4, B=5, C=1, p=1.0, net_benefit=19 (do-now)`
   - *S=4 rationale:* Removes all 4 `x-discourse-*` entries from `_UNEMITTED_ALLOWLIST` and verifies default-off (0 files), opt-in on (5 artifacts, SHA-256 match, `agentteams.scan` PASS), and idempotent `--update --merge`.
   - *B=5 rationale:* Guards `feature_catalog`, `output_plan`, `packaging_schemas`, `placeholder_completeness`, and `explorer_feature_sync` CI gates.
   - *C=1 rationale:* Update `test_template_emission_coverage.py`, expand `test_x_discourse_templates.py`, and run `@security`, `@code-hygiene`, `@adversarial`, `@conflict-auditor`, and `pytest`.

## Steps

See `plans/2026-W53/x-discourse-phase2-optin.steps.csv` for the step-by-step execution table.

1. Create feature branch `feat/x-discourse-phase2-optin` from `origin/main` (`v1.7.13`), align path contract with `researchteam`, and author this plan + CSV.
2. Implement Item 1 (`_x_discourse.py` enablement/rendering/emission helpers, `project-description.schema.json`, `feature_catalog.py`).
3. Implement Item 2 (`output_plan.py`, `analyze.py`, `render.py`, `cli/render_pipeline.py`).
4. Implement Item 3 (`cli/parser.py`, `cli/generate.py`, `cli/artifacts.py`).
5. Implement Item 4 (`tests/test_template_emission_coverage.py`, `tests/test_x_discourse_templates.py`), run `pytest`, `agentteams.scan`, `check_explorer_feature_sync.py`, `check_api_doc_parity.py`, and `@security` / `@code-hygiene` / `@adversarial` / `@conflict-auditor` audits.
6. Commit on `feat/x-discourse-phase2-optin` and reply on `2026-W53-researchteam-agentteams-x-discourse-template-plan` (`status=resolved-pending-merge`) with the path contract, commit SHA, and verification results for operator merge/release approval.

## Acceptance

- Default builds (`x_discourse` omitted or `false`) remain byte-identical and emit 0 X-discourse files (`references/x-discourse-extraction.reference.md`, `x-discourse-sweep`, `scripts/grok_x_worker.py`, `bus/wave1-request.json`, `requirements-xsearch.txt` all absent).
- Opt-in via `brief.json` (`"x_discourse": true` or `{"enabled": true}`) OR CLI `--x-discourse` emits all 5 artifacts, with `scripts/grok_x_worker.py` matching `agentteams/data/x-discourse-worker.py` SHA-256 (`f89930329925513b2d5961901c545e95dbce5b079128a5cc062a68993a1ab80d`) verbatim.
- `bus/wave1-request.json` preserves `"operator_wave_signoff": false` and `bus/wave1-request.json` + `requirements-xsearch.txt` are never overwritten on `--update --merge` once customized; `bus/xsearch.config.json` and `bus/budget_ledger.json` are never created or overwritten at `project_root`.
- `agentteams --list-features --json` includes `x_discourse` with `default: false` and `quick_setup_default: false`.
- All 4 `x-discourse-*` entries are removed from `_UNEMITTED_ALLOWLIST` in `tests/test_template_emission_coverage.py`.
- `pytest` (targeted + full suite), `python -m agentteams.scan`, `check_explorer_feature_sync.py --check`, `check_api_doc_parity.py --check`, and `@security` / `@code-hygiene` / `@adversarial` / `@conflict-auditor` audits pass cleanly.
