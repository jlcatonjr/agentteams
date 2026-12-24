---
type: plan
date: 2026-12-23
week: 2026-W52
topic: Sandboxed secure-auto write policy and deterministic security gate
state: closed
outcome: Implemented sandboxed secure-auto write policy, DeterministicSecurityGate, frozen_team_spec, and ENFORCEMENT_MODULES registration.
supersedes:
---

# Plan: Sandboxed `secure_auto` Write-Privilege Policy & Deterministic `@security` Gate (`v1.7.10` M2)

## Design

Implement the upstream `agentteams v1.7.10` Track M2 specification (Rev 3, findings `F1`–`F9`) under authorized management directive `directive-3d2e977c4cbac181` on isolated branch `feat/v1710-secure-auto-write-policy` off `origin/dev` (`bae8eef3dc61`):

1. **Schemas & `WritePrivilegePolicy` (`A1`, `F1`–`F4`, `F9`):**
   - Extend `write_policy` enum in `agentteams/schemas/project-description.schema.json` to `["default", "orchestrator-only", "secure-auto"]` and `write_policy_frameworks` to include `"wasm"`. Add optional `write_privilege_policy` object (`additionalProperties: false`) restricting JSON brief `runtime_sandbox` to `["none", "wasm"]` (excluding library-only `"endojs"`). Extend `agentteams/schemas/team-manifest.schema.json` cleanly.
   - Add `SECURE_SANDBOXES`, `GOVERNANCE_READ_ONLY_SLUGS`, and `WritePrivilegePolicy` (fail-closed `PermissionError` on `runtime_sandbox not in SECURE_SANDBOXES` with `secure_auto=True` or `orchestrator_only_writes=False`; `1 <= sub_plan_max_steps <= 10`) in `agentteams/write_policy.py`.
   - Keep `resolve(description, framework)` returning `None` for `default`/unset briefs (`F2` byte-identical compatibility), fail closed (`ValueError`) on `write_policy` vs. `write_privilege_policy` conflicts, enforce `--framework wasm` only for rendered `"secure-auto"` (`F1` — rejecting all host frameworks even when `wasm_sandbox.enabled == true`), preserve `"orchestrator-only"` refusal of `--framework wasm` (`F3`), apply `secure-auto` canonical narrowing on `GOVERNANCE_READ_ONLY_SLUGS` + `application-tester`, and document `secure-auto` inside `references/write-policy.reference.md` under `< 30,000` char agent body ceilings.
   - Import `GOVERNANCE_READ_ONLY_SLUGS` into `agentteams/audit_agent_contract.py` so `AR_WRITE_POLICY` enforces `secure-auto` on `--framework wasm` without generator/audit drift (`F9`).
2. **Deterministic `@security` Gate, 1-Pass Revision, C-4 Framing, & Frozen Team Spec (`A2`–`A4`, `F5`–`F8`):**
   - Add stdlib-only `agentteams/auto_governance.py`: `DeterministicSecurityGate` (reusing `agentteams/frameworks/_control_plane_protect.py` + rejecting NUL bytes, host-absolute/`~` paths outside sandbox `/scratch`, `..` segments, symlink escapes, and case-folded collisions; POLA capability predicate; anti-oscillation reversal check; `1..sub_plan_max_steps` cap), `should_trigger_revision` (C-2 `HALT` finality + `>= 2`-auditor consensus), `evaluate_subplan_with_single_revision` (mandatory post-revision gate re-check + fail-closed 0-action abort on second `HALT`/consensus objection), `frame_peer_inbox` (C0 strip, UTF-8 truncation before XML escaping `&`, `<`, `>`, `"`, `'`), and `drain_tick_inbox`.
   - Add stdlib-only `agentteams/frozen_team_spec.py`: `compile_frozen_team_spec` and `verify_frozen_team_spec` using `brief_schema.schema_errors`, hub-and-spoke bus edge validation, and canonical SHA-256 `spec_digest` verification.
   - Add `"agentteams/auto_governance.py"` and `"agentteams/frozen_team_spec.py"` to `ENFORCEMENT_MODULES` in `agentteams/integrity.py` without editing `references/enforcement-integrity.json` (trust root reserved for operator `--write-integrity-manifest`).
3. **Tests, Feature Catalog, Docs & Local CI (`S3`–`S4`):**
   - Add comprehensive unit/contract tests covering `F1`–`F9`, schemas, `--framework wasm` renders, `AR_WRITE_POLICY`, `DeterministicSecurityGate` path/cycle/cap/revision checks, `frame_peer_inbox`, and `frozen_team_spec`.
   - Update `feature_catalog.py`, `docs_src/explorer-features.json`, `docs_src/api-reference/`, `mkdocs.yml`, `docs_src/landing/api-cli-index.json`, `references/architecture-graph.md`, and `CHANGELOG.md` `[Unreleased]`, record `api_impact`, and verify `--local-ci`.

## Steps

See [`plans/2026-W52/v1710-secure-auto-write-policy.steps.csv`](v1710-secure-auto-write-policy.steps.csv).

## Acceptance

- Briefs with `write_policy` unset or `"default"` return `resolve(...) is None` and render byte-identically to `v1.7.9`.
- Unconfined `WritePrivilegePolicy` (`runtime_sandbox == "none"`) with `secure_auto=True` or `orchestrator_only_writes=False` raises `PermissionError`; rendered `"secure-auto"` succeeds only on `--framework wasm` and raises `ValueError` on host surfaces even when `wasm_sandbox.enabled == true`.
- `"endojs"` is excluded from `project-description.schema.json` and valid only via `WritePrivilegePolicy.for_secure_sandbox("endojs")`; conflicting `write_policy` and `write_privilege_policy` raise `ValueError`.
- `AR_WRITE_POLICY` checks `GOVERNANCE_READ_ONLY_SLUGS` + `application-tester` (`READ_ONLY_TOKENS | {"execute"}`) on `secure-auto` `--framework wasm`.
- `DeterministicSecurityGate`, `evaluate_subplan_with_single_revision`, `frame_peer_inbox`, and `frozen_team_spec` pass all `F5`–`F8` edge cases and stdlib-only `--local-ci` (noting exact SHA-256 digests of modified/added enforcement files if `test_integrity_manifest_is_current.py` awaits operator `--write-integrity-manifest`).
