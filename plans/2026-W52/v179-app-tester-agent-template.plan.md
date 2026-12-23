---
type: plan
date: 2026-12-22
week: 2026-W52
topic: v179 application tester agent template m4
state: closed
outcome: Implemented opt-in application-tester specialist template across all 7 surfaces (M4) with schema/catalog registration, standardized contracts, safety guards, and unit/browser-gated tests.
supersedes:
---

# Plan: `agentteams v1.7.9` (M4) — Playwright Application Tester / Debugger Agent Template

- **Branch:** `feat/v179-app-tester-agent-template` (off rebased S3 head `375dce41` on `origin/dev` `caeb040d`)
- **Correlation Thread:** `2026-W52-agentteams-v179-wave1-execution` (Step `S5`, bus message `20261223T022329Z-47f678c638a4e`)
- **Inbound Spec:** `~/githubrepositories/infrastructureManagement/references/cross-orchestrator-requests/2026-W52-agentteams-v179-app-tester-agent-template.md` (`sha256: 09c13af6433566f36362d780ac9faf48122041f2cf382b565da964e7e4b67809`)

## Design

Implement M4 strictly within the `v1.7.9` opt-in template scope, ordered by descending expected net benefit (subject to `depends_on`):

1. **Brief Schema, Feature Catalog & Opt-In Helper (`agentteams/schemas/project-description.schema.json`, `agentteams/feature_catalog.py`, `agentteams/_application_tester.py`)** — `S=5, B=5, C=2 (cost=2), p=1.0, net_benefit=23 (do-now)`
   - *S=5 rationale:* Guarantees `application_tester` defaults to `false` so non-UI/CLI/ETL repositories emit zero unused scaffolding while UI repositories can opt in via boolean or typed config block.
   - *B=5 rationale:* Surfaces cleanly across schema validation, `--list-features --json`, `--onboard`, and `agentteams-onboard`.
   - *C=2 rationale:* Add `application-tester` to `x-agentteams-known-archetypes`, add `application_tester` (`boolean | object`) to schema and `FEATURE_CATALOG`, and implement `_application_tester.py` opt-in, placeholder, and contract-constant helpers.

2. **Application Tester Domain Template & Multi-Surface Wiring (`agentteams/templates/domain/application-tester.template.md`, `agentteams/analyze.py`, `agentteams/templates/universal/orchestrator.template.md`, `agentteams/templates/copilot-instructions.template.md`, `agentteams/templates/PLACEHOLDER-CONVENTIONS.md`, `agentteams/manifest_format.py`, `agentteams/audit.py`, `agentteams/audit_agent_contract.py`, `agentteams/graph.py`, `agentteams/graph_inputs.py`, `agentteams/templates/template-chapter-audit.csv`)** — `S=5, B=5, C=3 (cost=3), p=1.0, net_benefit=22 (do-now), depends_on=[1]`
   - *S=5 rationale:* Delivers the read-only `application-tester` agent (`tools: ['read', 'search', 'execute']`, no `edit`), C-4 content-is-data framing, no-fabricated-PASS cap, standardized JSON contracts (`capability_check.json`, `harness_parity.json`, `retention_audit.json`), crawl/same-origin/SSRF/GET-denylist/mutation/header-redaction guards, and `{MANUAL:...}` slots across all 7 surfaces.
   - *B=5 rationale:* Works uniformly across `.github/agents/`, `.claude/agents/`, `.agents/`, `.codex/agents/`, `.goose/recipes/`, `.grok/agents/`, and `.agents/agents/` while keeping non-opt-in renders byte-identical.
   - *C=3 rationale:* Author fenced domain template and register slug in analyze, orchestrator/instructions conditional hooks, audit/contract/graph/ledger metadata.

3. **Pure-Unit Test Suite & `@pytest.mark.browser` Smoke Gate (`tests/test_application_tester_template.py`)** — `S=4, B=5, C=2 (cost=2), p=1.0, net_benefit=18 (do-now), depends_on=[1,2]`
   - *S=4 rationale:* Locks in opt-in gating (`false`/omitted -> 0 files), all-7-surface rendering, C-3 tool bounds (no `edit`), C-4 framing, `--doctor` 0 FAILs, schema/catalog registration, and standardized contract/guard invariants.
   - *B=5 rationale:* Runs inside `5/5 --local-ci` without requiring Chromium, with any live Playwright smoke test gated behind `@pytest.mark.browser` using ephemeral `127.0.0.1:0`.
   - *C=2 rationale:* Add focused pytest suite modeled on `tests/test_ux_auditor_template.py`.

4. **Docs, Architecture, Index Sync, CHANGELOG & Full `--local-ci` Verification (`CHANGELOG.md`, `docs_src/landing/api-cli-index.json`, `references/architecture-graph.md`, `references/architecture-modules.svg`)** — `S=4, B=4, C=1 (cost=1), p=1.0, net_benefit=15 (do-now), depends_on=[1,2,3]`
   - *S=4 rationale:* Ensures `docs-build-strict`, `--check-docs-sync`, `api-cli-index.json`, and `5/5 --local-ci` pass cleanly on a clean worktree.
   - *B=4 rationale:* Keeps release documentation, changelog, and architecture artifacts synchronized for `v1.7.9`.
   - *C=1 rationale:* Regenerate index/architecture files if changed, add `[Unreleased]` CHANGELOG entry, run `5/5 --local-ci`, and report completion on the bus.

## Steps

See `plans/2026-W52/v179-app-tester-agent-template.steps.csv`.

## Acceptance

- `brief.json` with `application_tester: false` (or omitted) emits zero `application-tester` files across all 7 surfaces.
- `brief.json` with `application_tester: true` (or config object) renders `application-tester` cleanly across all 7 surfaces with `tools: ['read', 'search', 'execute']` (no `edit`), C-4 framing, `{MANUAL:...}` slots, standardized JSON contracts, safety guards, and `--doctor` 0 FAILs.
- Pure-unit tests pass inside `5/5 --local-ci` without Chromium; any live Playwright smoke test is gated behind `@pytest.mark.browser`.
- `CHANGELOG.md` `[Unreleased]` entry, API/feature indexes, and architecture files are synchronized; `5/5 --local-ci PASS` on clean worktree; completion SHA reported to `infrastructure-management` on `2026-W52-agentteams-v179-wave1-execution`.
