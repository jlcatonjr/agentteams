---
type: plan
date: 2026-12-23
week: 2026-W52
topic: Harden application-tester G1-G12 runtime harness and G12 guardrail
state: closed
outcome: Implemented G1-G12 field-hardened application-tester harness, contracts reference, G12 orchestrator guardrail, and tests.
supersedes:
---

# Plan: Harden `application-tester` (`G1`–`G12`) + Runtime Harness & Orchestrator G12 Guardrail

- **Plan Slug:** `v1710-application-tester-field-hardening`
- **Branch:** `feat/v1710-application-tester-field-hardening` (off `origin/dev` `86f264be`)
- **Directive:** `directive-610a7c959eb57318` (`task_scope: "draft v1710-application-tester-field-hardening"`, ML-DSA-87 verified)
- **Steps CSV:** [v1710-application-tester-field-hardening.steps.csv](plans/2026-W52/v1710-application-tester-field-hardening.steps.csv)

## Design

Extend the opt-in `application-tester` archetype (`v1.7.9` PR `#858`) across `G1`–`G12` and operator rulings §11 Q1–Q3 while preserving:
1. Base package stdlib-only runtime boundary (`pyproject.toml`: `playwright` remains lazily imported inside runtime execution functions in `agentteams/app_tester_runner.py` under `[browser]`, never at module top level).
2. Strict C-3 capability limit (`['read', 'search', 'execute']` — no `edit` tool) and C-4 content-is-data framing.
3. Render-time injection (`{APP_TESTER_MONITOR_SECTION}`), fenced Tier-4 contracts reference (`universal/application-tester-contracts.reference.template.md`, read line in `contracts_and_verdicts`), `< 22,000` rendered body chars (`< 30,000` cap across all 7 surfaces), and zero non-RFC-2606 / real hostnames or secrets.
4. G12 1-bullet orchestrator rollback-command guardrail placed inside fenced `available_workflows` (`v=20` -> `v=21`) and `workflow_procedures` (`v=3` -> `v=4`).
5. Preserve `agentteams/fences.py` and `references/enforcement-integrity.json` untouched (no trust-root mutations).

### Net-Benefit Prioritization (Constitutional Rule 9)

1. **S1 (`_application_tester.py` + `project-description.schema.json`)** — Severity: HIGH, Breadth: HIGH, Cost: MEDIUM — rationale: core stdlib security guards (phase-aware IdP/API/ignore precedence, RFC 6238 TOTP, S-8 IP-literal rejection, inline-secret rejection, verdict lattice) all runtime/template layers depend on.
2. **S2 (`app_tester_runner.py`)** — Severity: HIGH, Breadth: MEDIUM, Cost: MEDIUM — rationale: shipped lazy-Playwright explore/monitor harness enforcing G1–G12 runtime contracts and exit codes.
3. **S3 (`application-tester.template.md`, `application-tester-contracts.reference.template.md`, `orchestrator*.template.md`, `output_plan.py`, `PLACEHOLDER-CONVENTIONS.md`, `template-chapter-audit.csv`)** — Severity: HIGH, Breadth: HIGH, Cost: MEDIUM — rationale: 7-surface template delivery, Tier-4 contract extraction under `< 30k` chars, and G12 orchestrator guardrail.
4. **S4 (Tests: `test_application_tester_template.py`, `test_analyze.py`, version parity assertions, multi-origin browser smoke test)** — Severity: HIGH, Breadth: HIGH, Cost: MEDIUM — rationale: proves every `G1`–`G12` invariant + backward compatibility + live loopback multi-origin execution.
5. **S5 (Docs, Explorer registry, API Impact, Local CI)** — Severity: MEDIUM, Breadth: HIGH, Cost: LOW — rationale: satisfies `explorer-features.json`, `mkdocs --strict`, `agentteams --local-ci` (`5/5`), and `api_impact`.

## Steps

See [v1710-application-tester-field-hardening.steps.csv](plans/2026-W52/v1710-application-tester-field-hardening.steps.csv).

## Acceptance

1. `application_tester: false` / omitted emits zero files across all 7 surfaces; `v1.7.9` briefs stay 100% backward compatible.
2. Rendered `application-tester` agent body stays `< 30,000` chars (target `< 22,000`) across all 7 surfaces even with `monitor_mode` enabled.
3. All unit tests for `G1`–`G12` (including RFC 6238 Appendix B SHA-1/256/512 vectors, S-8 IP rejection, inline-secret schema & Python validator rejection, pairwise selector, `ignore_paths` precedence, replay/`FLAKY`, monitor clearance `0o600` ledger & exit codes `0/1/2`) pass without `playwright`.
4. `@pytest.mark.browser` multi-origin `127.0.0.1:0` loopback smoke test passes with `playwright`.
5. `5/5 agentteams --local-ci`, `scripts/check_explorer_feature_sync.py --check`, `scripts/check_api_doc_parity.py --check`, and clean commit + `api_impact` ledger on `feat/v1710-application-tester-field-hardening` pass.
