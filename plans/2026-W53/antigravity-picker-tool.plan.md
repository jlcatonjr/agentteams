---
type: plan
date: 2026-12-28
week: 2026-W53
topic: antigravity interactive picker tool binding and gemini docs
state: closed
outcome: Bound ask_question picker to Antigravity orchestrator (mainAgent only), hardened interop_grant_check, updated operator-decision template, onboard skill, Gemini/Antigravity docs, and unit tests on feat/antigravity-picker-tool.
supersedes:
---

# Plan: Google Antigravity Interactive Picker Tool (`ask_question`) Binding, Orchestrator Funnel & Gemini/Antigravity Docs

- **Branch:** `feat/antigravity-picker-tool` (off `origin/dev` `f20900e3`, `v1.7.11`)
- **Correlation Thread:** `2026-W53-agentteams-antigravity-picker-tool`

## Design

### Verification Gate (§2 Fail-Closed Check)

Verified against live `https://antigravity.google/docs/` and installed `agy` `1.5.25`:
- Canonical wire identifier: `ask_question` (`google.antigravity.types.BuiltinTools.ASK_QUESTION`).
- Opt-in status: omitted from `BuiltinTools.default()` for background/headless agents; requires explicit inclusion in `tools:` for interactive human-in-the-loop sessions.
- Parameter schema: `questions: [{question, options, is_multi_select}]`; the Antigravity UI automatically adds numbering and an "Other" option (recommended option listed first with `(Recommended)`).

### Prioritized Implementation Items

1. **Item 1 — Fail-closed `ask_question` tool allowlist & orchestrator-only emission (`agentteams/capability_map.py`, `agentteams/frameworks/antigravity.py`)** — `S=4, B=5, C=1, p=1.0, net_benefit=19 (do-now)`
   - *S=4 rationale:* Without `ask_question` in `tools:`, Antigravity `@orchestrator` sessions cannot invoke the native interactive picker for Operator Decision Queries and must fall back to plain text lists.
   - *B=5 rationale:* Affects every Antigravity-enabled team generated or updated by `agentteams`.
   - *C=1 rationale:* Add `ANTIGRAVITY_PICKER_TOOL = "ask_question"` and include it in `ANTIGRAVITY_KNOWN_TOOLS` (keeping `ANTIGRAVITY_READ_ONLY_TOOLS` strictly read-only and `validate_antigravity_tools()` fail-closed); emit `ask_question` in `AntigravityAdapter.render_agent_file()` exclusively for `orchestrator` (`mainAgent: true`), never for read-only or background subagents (preserving C-3 least privilege and Workflow 12 single-funnel governance); document the orchestrator-funnel convention in `antigravity_runtime_block()`, `antigravity_runtime_notes()`, and the orchestrator bridge rule.
2. **Item 2 — Operator-decision template & onboarding skill alignment (`agentteams/templates/universal/operator-decision.reference.template.md`, `agentteams/onboard.py`, golden references)** — `S=3, B=5, C=1, p=1.0, net_benefit=14 (do-now)`
   - *S=3 rationale:* Eliminates internal drift where `onboard.py` advertised `ask_question` for both Antigravity and Claude while `operator-decision.reference.template.md` omitted Google Antigravity entirely.
   - *B=5 rationale:* Emitted to every generated team's `references/operator-decision.reference.md` and `agentteams-onboard` skill.
   - *C=1 rationale:* Add the verified Google Antigravity (Gemini) row to §2 of `operator-decision.reference.template.md` and align `agentteams/onboard.py` to distinguish `ask_question` (Google Antigravity) from `AskUserQuestion` (Claude Code).
3. **Item 3 — Gemini/Antigravity & API documentation (`docs_src/`)** — `S=3, B=4, C=2, p=1.0, net_benefit=10 (do-now)`
   - *S=3 rationale:* Operators configuring Antigravity/Gemini teams lack a dedicated privilege/surface reference and up-to-date picker documentation across user and API guides.
   - *B=4 rationale:* Covers getting started, working with generated teams, conversion API, capability-map API, and dedicated Antigravity privilege reference.
   - *C=2 rationale:* Update `docs_src/working-with-your-generated-team-guide.md`, `docs_src/getting-started.md`, `docs_src/api-reference/convert.md`, and `docs_src/api-reference/capability-map.md`; add `docs_src/antigravity-privileges.md` and wire it in `mkdocs.yml`.
4. **Item 4 — Unit tests & full verification (`tests/`)** — `S=4, B=5, C=1, p=1.0, net_benefit=19 (do-now)`
   - *S=4 rationale:* Guards fail-closed tool validation, C-3 least-privilege separation between `orchestrator` and subagents, and template rendering against regressions.
   - *B=5 rationale:* Protects core Antigravity adapter, capability map, and universal reference rendering.
   - *C=1 rationale:* Add focused tests in `tests/test_antigravity_adapter.py` and verify the full `pytest` suite, `enforcement-integrity.json` (if affected), and governance audits.

## Steps

See `plans/2026-W53/antigravity-picker-tool.steps.csv` for the step-by-step execution table.

1. Record `@security` C-3 capability-widening review for adding `ask_question` to `ANTIGRAVITY_KNOWN_TOOLS` and binding it exclusively to `orchestrator` (`mainAgent: true`).
2. Update `agentteams/capability_map.py` and `agentteams/frameworks/antigravity.py`.
3. Update `agentteams/templates/universal/operator-decision.reference.template.md` and `agentteams/onboard.py`.
4. Update `docs_src/` guides, API reference pages, `docs_src/antigravity-privileges.md`, and `mkdocs.yml`.
5. Add unit tests and run the full test suite and integrity/hygiene checks.
6. Run `@code-hygiene`, `@conflict-auditor`, and `@work-summarizer`, commit cleanly on `feat/antigravity-picker-tool`, and reply on correlation ID `2026-W53-agentteams-antigravity-picker-tool`.

## Acceptance

- `ANTIGRAVITY_KNOWN_TOOLS` includes `ask_question`; `ANTIGRAVITY_READ_ONLY_TOOLS` excludes `ask_question`; `validate_antigravity_tools()` accepts `ask_question` and rejects unknown/misspelled tools fail-closed.
- `AntigravityAdapter.render_agent_file()` emits `ask_question` for `orchestrator` (`mainAgent: true`) and never emits it for read-only or background subagents.
- `operator-decision.reference.template.md` §2 includes the verified Google Antigravity (Gemini) `ask_question` row; `agentteams/onboard.py` accurately names `ask_question` (Google Antigravity) and `AskUserQuestion` (Claude Code).
- `docs_src/` and `mkdocs.yml` document Antigravity/Gemini tool emission, `mainAgent: true` picker binding, orchestrator funnel, and fail-closed validation.
- Full `pytest` suite passes with zero regressions, `references/enforcement-integrity.json` (if required) and `agentteams.plan_header --check` pass, and no downstream repo names or local home paths appear in source, tests, docs, or commits (Rules S-1, S-2, S-8).
- Reply sent on correlation ID `2026-W53-agentteams-antigravity-picker-tool` via `agentteams-coord` MCP with verified tool name, commit/branch info, and behavioral caveats.
