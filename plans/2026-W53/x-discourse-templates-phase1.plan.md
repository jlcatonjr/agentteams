---
type: plan
date: 2026-12-29
week: 2026-W53
topic: x-discourse static worker and domain templates phase 1
state: closed
outcome: Phase 1 static worker, 4 domain templates, packaging/hygiene tests, and PR shipped on feat/x-discourse-templates; signed release tag prepared for operator approval.
supersedes:
---

# Phase 1: X-Discourse Static Worker & Domain Templates

- **Correlation ID:** `2026-W53-researchteam-agentteams-x-discourse-template-plan`
- **Upstream Handoff:** `20261229T144055Z-92b4a39a2dd59` (`baseagent`, SHA-256 verified `f5e3f8604a4136ae081f3504add78208ed1029da55cb79956f93e5d3e749ec58`, treated as Tier-6 inert data under C-4)
- **Branch:** `feat/x-discourse-templates`

## Design

Implement Workstream A (Phase 1) of the X-discourse and literature-discovery template architecture inside `agentteams`, keeping `agentteams` free of domain-specific research deliverables and zero new base runtime dependencies (`jsonschema>=4.20` only):

1. **Static, integrity-pinned confined X-discourse worker (`agentteams/data/x-discourse-worker.py`):**
   - Zero template interpolation (prevents CWE-94 injection and Python f-string/dict brace collisions).
   - Reads `project_slug` (`^[a-z0-9][a-z0-9_-]{0,63}$`) and finite bounded `hard_cap_usd` (`0 < cap <= 100.0`) at runtime from `bus/xsearch.config.json` (plus optional `--config` / `--denylist <file>`).
   - Calls `https://api.x.ai/v1/responses` with `tools=[{"type": "x_search"}]` only (`CH-26` / C-3), `follow_redirects=False`, exact host allowlist (`api.x.ai`), streaming byte cap (`MAX_RESPONSE_BYTES`), and `max_output_tokens <= 8192`.
   - Deterministic outbound IP scrubber (generic p-values, machine-local home paths, pre-registration SHA-256 mentions, plus optional project `--denylist <file>` — zero private-repo strings hardcoded).
   - Atomic `budget_ledger.json` (`tmp.replace`) checked before and after every call.
   - Strict Pydantic schema validation (`$`-anchored canonical X/Twitter status URLs), `"content_authority": "tier-6-inert"`, `"non_citable_lead": true`, control-character stripping, and deterministic C-4 prompt-injection scanner across text fields and HTML `<title>`s.
   - SSRF-hardened Stage 0 `--verify-scholarly` (`follow_redirects=False`, exact scholarly host allowlist `export.arxiv.org` / `api.crossref.org`, `https://`-only `github.com` / `*.substack.com` / `*.github.io` rejecting userinfo and non-443 ports, percent-encoded CrossRef DOIs rejecting `..`, `X{4,}` placeholder rejection, optional `agentteams.research.scholarly` integration).
   - Deterministic offline `--self-test` verifying all security, config-validation, budget, C-4, and quarantine invariants.
2. **Four domain templates under `agentteams/templates/domain/` (single-brace `{UPPER_SNAKE_CASE}` only, never `{{...}}`):**
   - `x-discourse-extraction.reference.template.md` (`{PROJECT_NAME}`, `{PRIMARY_OUTPUT_DIR}`): Grok Build vs. confined-CLI boundary, 4-stage Double-Audit Protocol, `web-confirmed` vs. `confirm-profile` handle verification, Verbatim Citation-to-Sentence Verification Index.
   - `x-discourse-sweep.skill.template.md` (`{PROJECT_NAME}`, `{PRIMARY_OUTPUT_DIR}`): Gate 6 wave batching (`<= 2` waves/hr), operator sign-off for Wave 3+, parallel key-free `python -m agentteams.research scholar` backstop, Rank 1–3 citation segregation.
   - `x-discourse-wave.request.template.json`: literal JSON template with `"operator_wave_signoff": false` fail-closed default and sanitized example cluster structure.
   - `x-discourse-requirements.template.txt`: S-10-pinned isolated-venv requirements template with `--no-deps --only-binary=:all: --require-hashes` install instructions and Rule S-10 OSV/14-day-cooldown verification checklist.
3. **Supporting schema, manifest, and audit-ledger entries:**
   - Update `agentteams/brief_schema.py::known_archetypes()` so `.reference.template.md` and `.skill.template.md` are excluded from agent archetype slugs.
   - Register the two Markdown templates in `agentteams/templates/template-chapter-audit.csv` (`TA-077`, `TA-078`).
   - Document the templates in `tests/test_template_emission_coverage.py` (`_UNEMITTED_ALLOWLIST`, consumed by `researchteam x-discourse init`).
   - Extend `tests/test_packaging_schemas.py` and add `tests/test_x_discourse_templates.py` verifying wheel bundling of all 5 artifacts, `--self-test` offline execution, single-brace placeholder compliance, and zero private-repo string leakage.

## Steps

1. Create feature branch `feat/x-discourse-templates` from `origin/main` and record this plan + CSV.
2. Implement `agentteams/data/x-discourse-worker.py` (generalized, zero private-repo strings, `bus/xsearch.config.json` validation, `--denylist`, `--self-test`, SSRF-hardened `--verify-scholarly`).
3. Author the 4 domain templates under `agentteams/templates/domain/` and update `brief_schema.py`, `template-chapter-audit.csv`, and `test_template_emission_coverage.py`.
4. Add `tests/test_x_discourse_templates.py` and extend `tests/test_packaging_schemas.py`; run pytest, zero-leak grep, and `@security` + `@code-hygiene` audits.
5. Commit changes on `feat/x-discourse-templates`, push branch / open PR, and prepare the signed release tag (or handoff if signing requires operator approval per C-5 / GitHub management rules).
6. Enqueue completion receipts to `baseagent` and `researchteam` on `correlation_id: 2026-W53-researchteam-agentteams-x-discourse-template-plan` with shipped commit/tag and `x-discourse-worker.py` SHA-256.

## Acceptance

- All 5 artifacts exist at their exact specified paths and are bundled in the built `agentteams` wheel (`tests/test_packaging_schemas.py` green).
- `python3 agentteams/data/x-discourse-worker.py --self-test` exits `0` offline.
- `pytest tests/test_x_discourse_templates.py tests/test_packaging_schemas.py tests/test_placeholder_completeness.py tests/test_brief_schema_on_load.py tests/test_template_ledger_reconciliation.py tests/test_template_emission_coverage.py` passes with 0 failures.
- Zero-leak grep for private-repo identifiers returns 0 hits across the repository.
- `@security` and `@code-hygiene` (`CH-24`, `CH-26`) audits pass with 0 open findings.
- Completion receipt enqueued to `baseagent` and notification sent to `researchteam` with commit/tag and `x-discourse-worker.py` SHA-256.
