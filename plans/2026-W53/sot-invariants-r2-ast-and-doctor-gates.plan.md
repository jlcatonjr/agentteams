---
type: plan
date: 2027-01-02
week: 2026-W53
topic: R2 provenance-scoped AST hygiene linter and doctor control-plane checks
state: closed
outcome: Implemented R2 Surfaces A B and C on feat/sot-invariants-r2 and opened PR targeting dev
supersedes:
---

# Plan: `R2` — Provenance-Scoped AST Hygiene Linter (`--check-hygiene`) & `--doctor` Control-Plane Detectors

- **Branch:** `feat/sot-invariants-r2` (off `origin/dev`)
- **Correlation ID:** `2026-W53-sot-invariants-r2`
- **Depends On:** `2026-W53-sot-invariants-r1` (`CH-32` / `BH-12` rule IDs)

## Design

Separates deliverable content linting from agent-infrastructure control-plane health across three strict surfaces:

1. **Surface (A) — Deliverable AST Hygiene Linter (`agentteams/hygiene.py`, `agentteams --check-hygiene`)** — `S=4, B=5, C=3, p=0.90, net_benefit=14.00`
   - *S=4 rationale:* Eliminates silent inline manuscript AST embedding, hardcoded regression tables, and unlinked `.json`/`.bib` bibliography drift.
   - *B=5 rationale:* Applies across all git-tracked non-test `.py` files and asset directories in every managed repository without filename-glob triggers (`CH-30`).
   - *C=3 rationale:* Requires AST docstring stripping, interpolation-aware template exclusions, calibrated prose/tabular detectors, and sibling-store parity detection.
2. **Surface (B) — `--doctor` Control-Plane Detectors (`agentteams/_doctor_sot.py`, `agentteams/doctor.py`)** — `S=4, B=4, C=2, p=0.95, net_benefit=13.20`
   - *S=4 rationale:* Surfaces silent descriptor precedence drift, legacy 6-column CSV log drift, and fenced-vs-unfenced plan-folder write contradictions.
   - *B=4 rationale:* Covers every multi-surface workspace inspected by `agentteams --doctor` without invoking deliverable AST scanning.
   - *C=2 rationale:* Three bounded, read-only, symlink-safe checks wired cleanly into `doctor.run_doctor`.
3. **Surface (C) — Template-vs-Schema Parity & Docs/Registry Sync (`retrospective-remediation.reference.template.md`, `tests/`, `docs_src/`, `agentteams.1`)** — `S=3, B=4, C=1, p=1.00, net_benefit=11.00`
   - *S=3 rationale:* Restores the missing `resolved_date` and `resolved_evidence` columns in `retrospective-remediation.reference.template.md` and enforces parity in CI.
   - *B=4 rationale:* Keeps every generated project's reference documentation, CLI reference, man page, and explorer manifest synchronized with code constants.
   - *C=1 rationale:* Small template edit, golden snapshot refresh, unit parity test, CLI flag docs, and `explorer-features.json` registration.

## Steps

See `plans/2026-W53/sot-invariants-r2-ast-and-doctor-gates.steps.csv` for the step-by-step execution table.

1. Validate Rule 9 plan header and steps CSV.
2. Implement Surface (A): `agentteams/hygiene.py` (`--check-hygiene`) with `CH-30` provenance file discovery, docstring stripping, interpolation-aware template exclusion, `static-prose-ast`, `static-tabular-literal`, and `unlinked-sibling-store` detectors, plus CLI wiring in `parser.py` and `app.py`.
3. Implement Surface (B): `agentteams/_doctor_sot.py` and wire Checks 1–3 (dual descriptor divergence, CSV governance log header drift, fenced-vs-unfenced `plans/` vs legacy write-directive contradiction) into `agentteams/doctor.py`.
4. Implement Surface (C): fix `retrospective-remediation.reference.template.md` CSV schema (8 columns matching `AGENTTEAMS_REMEDIATION_HEADERS`), refresh affected example snapshots if needed, add `docs_src/cli-reference.md` + `agentteams.1` + `docs_src/explorer-features.json` entries.
5. Add comprehensive unit and integration tests covering `POS-1`..`POS-6`, `NEG-1`..`NEG-6`, strict surface separation, `NEG-2` zero-false-positive verification across `agentteams`, and template-vs-schema CI parity.
6. Run `pytest`, `--check-hygiene`, `--doctor`, `explorer_sync`, `cli_reference_flag_parity`, `check-durable-tmp-refs.sh`, `@code-hygiene` / `@security` checks, commit to `feat/sot-invariants-r2`, push branch / open PR targeting `dev`, and reply on the coordination bus.

## Acceptance

- `pytest` passes all `POS-1`..`POS-6`, `NEG-1`..`NEG-6`, template-vs-schema parity, code-hygiene, CLI-reference parity, and explorer-sync tests.
- `python3 -m build_team --check-hygiene --project .` returns exit code `0` with zero findings across `agentteams`'s non-test `.py` files.
- Strict surface separation holds between `--doctor` and `--check-hygiene`.
- `ENFORCEMENT_MODULES` is untouched and no trust roots or protected branches are modified.
