---
type: plan
date: 2026-12-29
week: 2026-W53
topic: Prioritized remediation and split plan for remaining 10.5/17 items of issue #392
state: closed
outcome: "Implemented Wave 1 (Items 17, 2–5) and Wave 2 (Items 8, 11b, 10, 6) on feat/textgov-392-waves1-2; split Item 16 (--prune retired archetypes) to #897 and dropped Item 7 (role_overrides) per operator ruling (2026-12-30)."
supersedes:
---

# Plan: Issue `#392` Remaining Text-Governance Items (`10.5 / 17`) — Prioritized Remediation & Split Proposal

- **Source Issue:** `jlcatonjr/agentteams#392` (2026-W45 coordination request, 17 items total; `6.5/17` shipped via `#495`, `#496`, `#523`, `#526`, `#527`, `#529`, `#531`, `#583`)
- **Prior Disposition:** `references/cross-orchestrator-requests/2026-W46-textgov-392-disposition.md`
- **Baseline:** `origin/dev` (`e03a12f5`)
- **Correlation Thread:** `2026-W53-im-agentteams-open-issues-triage`

## Design

Separates the remaining `10.5 / 17` items of `#392` into three operator-actionable waves ranked by `agentteams.plan_priority` (`expected_benefit = p * S * B`, `net_benefit = expected_benefit - cost_points(C)`):

1. **Wave 1 (`do-now`, net benefit `10–12`) — Core Voice-Governance Payload & Instruction-Roster Parity:**
   - **Item 17 (`net_benefit=12.0`):** Instruction-file `Agent Team` roster lists adopted agents and allows declaring existing agents as workstream experts without re-ingest `components` duplication.
   - **Items `2 -> 3 -> 4 -> 5` (`net_benefit=10.0` chain -> `8.0`):** `voice_governance` schema/ingest (`2`), `style-guardian` conditional calibration-sources & `style_rules` fences (`3`), `deviation_catalog` E/A/V contract (`4`), and richer style report (`5`).
2. **Wave 2 (`next`, net benefit `5–8`) — Schema Honesty, Sources Ingest, Critic Hook & Prose Metrics:**
   - **Item 8 (`net_benefit=8.0`):** Manifest schema & `--dry-run` selector-reason honesty (completes the warning half shipped in `#523`).
   - **Item 11b (`net_benefit=7.0`):** Second half of item 11 — ingest Markdown `## Source Repositories` table rows into `source_repositories`.
   - **Item 10 (`net_benefit=5.0`):** `quality-auditor` optional `defect_taxonomy` extension table (byte-identical default when unset).
   - **Item 6 (`net_benefit=5.0`):** `python -m agentteams.prose_metrics` CLI with literal/bounded patterns (no ReDoS, no hard-coded paths).
3. **Wave 3 (`later` / `reconsider` — Split / Deferral Candidates):**
   - **Item 16 (`net_benefit=1.0`, `later`):** `--prune` retired archetypes — widens deletion scope so requires pre-delete backups, `prunable()` filtering, generation-marker checks, and hand-edited-region dry-run reporting + `@security` review.
   - **Item 7 (`net_benefit=-1.0`, `reconsider`):** `role_overrides` — `orchestrator.template.md` steps are already conditional `(If ... in team)` and `selected_archetypes` deselection + `--adopt-only`/`--adopt-orphans` cover suppression; recommend operator confirmation to drop or split.

## Steps

| Step | Issue Item | Action | Net Benefit | Band | Dependencies |
|---|---|---|---|---|---|
| 1 | #392 Item 17 | Instruction-file roster for adopted agents & declared workstream experts | 12.0 | `do-now` | — |
| 2 | #392 Item 2 | Add `voice_governance` brief schema block & Markdown ingest | 10.0 | `do-now` | — |
| 3 | #392 Item 3 | Render calibration payload & `style_rules` in `style-guardian` | 10.0 | `do-now` | 2 |
| 4 | #392 Item 4 | Add numbered E/A/V `deviation_catalog` contract & tie-break | 10.0 | `do-now` | 2, 3 |
| 5 | #392 Item 5 | Emit richer style report (series counts, severity tally, V-source) | 8.0 | `next` | 3, 4 |
| 6 | #392 Item 8 | Add selector-reason manifest & `--dry-run` honesty fields | 8.0 | `next` | — |
| 7 | #392 Item 11b | Ingest Markdown `## Source Repositories` table into `source_repositories` | 7.0 | `next` | — |
| 8 | #392 Item 10 | Add optional `quality-auditor` `defect_taxonomy` extension table | 5.0 | `next` | — |
| 9 | #392 Item 6 | Ship `agentteams.prose_metrics` bounded-pattern CLI | 5.0 | `next` | — |
| 10 | #392 Item 16 | Guarded `--prune` for retired archetypes (split/security-gated) | 1.0 | `later` | — |
| 11 | #392 Item 7 | Evaluate/implement `role_overrides` vs `selected_archetypes` (reconsider) | -1.0 | `reconsider` | 2 |
| 12 | Closeout | Run `@security`/`@code-hygiene`/`@conflict-auditor`, `--local-ci`, and close/split `#392` | — | `closing` | 1–11 |

## Acceptance

- `python -m agentteams.plan_header --check plans/2026-W53/textgov-392-remaining-items.plan.md` exits `0`.
- `python -m agentteams.plan_priority --require plans/2026-W53/textgov-392-remaining-items.steps.csv` exits `0`.
- Operator selects either: (A) execute Wave 1 + Wave 2 on `dev` and split Wave 3 (`#16`, `#7`), (B) execute Wave 1 only and split Wave 2–3, or (C) close `#392` after Wave 1/split issues are created.
