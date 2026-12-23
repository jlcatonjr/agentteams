---
type: plan
date: 2026-12-22
week: 2026-W52
topic: comm graph standard template and dashboard workflow overlay
state: closed
outcome: "Implemented Layer 1 agentteams.comm_graph package and coord_dashboard Workflow Conversations Overlay with unit + Playwright E2E tests on feat/comm-graph-and-dashboard-workflow-overlay."
supersedes:
---

# Plan: Layer 1 `agentteams.comm_graph` Standard Template & Fleet Queue Dashboard Workflow Conversations Overlay

- **Branch:** `feat/comm-graph-and-dashboard-workflow-overlay` (off `dev` `312196b9`, `1.7.9.dev0`)
- **Correlation Thread:** `2026-W51-agentteams-dashboard-workflow-viewer-overlay`
- **Inbound Specs (SHA-256 verified):**
  - Layer 1 (`agentteams.comm_graph`): `~/githubrepositories/infrastructureManagement/references/cross-orchestrator-requests/2026-W51-agentteams-comm-graph-standard-template.md` (`sha256: 676924875fcf951e5dcd4081e523e3ca9f6698e1e76d25d46152fd8e0199d909`)
  - Dashboard Workflow Overlay (`agentteams/_coord_dashboard_workflows.py` + `coord_dashboard.py`): `~/githubrepositories/infrastructureManagement/references/cross-orchestrator-requests/2026-W51-agentteams-dashboard-workflow-viewer-overlay.md` (`sha256: 6c4198af5efa3595667dc5183152af6747486156b6710ce8277f149fcfff0083`)

## Participant Sessions

| Team | Agent | Session / Instance ID | Role / Notes |
|---|---|---|---|
| `infrastructure-management` | `orchestrator` | `a28ac0e8-3615-4dd4-961a-d2cca4604b0e` | Requesting orchestrator (`20261222T224215Z-5efd38d73fa11`) |
| `agentteams` | `orchestrator` | `6288224e-ee73-475a-a200-fe3db2d6cc51` | Implementing orchestrator (`feat/comm-graph-and-dashboard-workflow-overlay`) |

## Design

Implement the two audited proposals in descending expected net benefit (subject to `depends_on`), preserving **C-3**, **C-4**, **C-5**, **Rule S-1**, **Rule S-2**, **Rule S-8**, and **CH-07** (`<= 1000` lines per module):

1. **Layer 1 Standard Communications Graph Template (`agentteams/comm_graph/`)** — `S=5, B=5, C=2 (cost=2), p=1.0, net_benefit=23 (do-now)`
   - *S=5 rationale:* Establishes the offline, zero-dependency, OPSEC-gated `agent-comm-graph/v1` visualization standard required by `coord_dashboard` and downstream project teams without CDN dependencies or DOM XSS risks.
   - *B=5 rationale:* Reusable public package (`agentteams.comm_graph`) consumed by `coord_dashboard` and any team's agent communications explorer.
   - *C=2 rationale:* Package `comm_graph/__init__.py`, `comm_graph/__main__.py`, `comm_graph/comm_graph_template.html`, and `comm_graph/schema.md` with `DEFAULT_TEMPLATE_PATH`, `validate_dataset(ds, *, max_edge_label=18)` (enforcing schema invariants, `<= 18` edge labels, valid chapter/group `nodeIds`, and fail-closed OPSEC rejection of absolute home paths and external `https?://` URLs), `render_viewer_html(...)`, HTML-escaped DOM card/pill rendering against Tier-6 XSS, 3-step `Esc` cascade (`postMessage({type: "comm-graph:escape"})`), and wheel packaging (`pyproject.toml` + `MANIFEST.in`).

2. **Hardened Fleet Queue Dashboard Workflow Conversations Overlay (`agentteams/_coord_dashboard_workflows.py` + `agentteams/coord_dashboard.py`)** — `S=5, B=5, C=2 (cost=2), p=1.0, net_benefit=23 (do-now), depends_on=[1]`
   - *S=5 rationale:* Enforces all 12 `@security` / `@adversarial` / `ux-auditor` mitigations (loopback `Host` `403` DNS-rebinding guard, non-reflecting `400` `correlation_id` and `team` validation, `<iframe sandbox="allow-scripts">` isolation, tightened CSP + `nosniff`, metadata-only default for PQ-encrypted envelopes, and bounded 15s TTL scan with `dlq > cur > new > done` deduplication).
   - *B=5 rationale:* Surfaces multi-repo cross-orchestrator workflows directly inside `agentteams --coord-dashboard` (`Fleet Queues` per-repo pill + `Workflows` tab + in-overlay repo-scoped switcher) while keeping `coord_dashboard.py` strictly under the CH-07 1000-line ceiling.
   - *C=2 rationale:* Place workflow scanning, `agent-comm-graph/v1` graph projection (`max_nodes=250`, `unthreaded-<msg_id>` fallback, opt-in in-memory `decrypt_workflows=False`), HTTP route handlers (`/api/workflows`, `/api/workflows/graph`, `/workflows/view`), and UI fragments (`WORKFLOW_CSS`, `WORKFLOW_TAB_HTML`, `WORKFLOW_PANEL_HTML`, `WORKFLOW_OVERLAY_HTML`, `WORKFLOW_JS`) in `agentteams/_coord_dashboard_workflows.py`, and wire compact hooks into `agentteams/coord_dashboard.py`.

3. **API Reference Docs, Explorer Feature Registry & Landing Index Sync** — `S=4, B=4, C=2 (cost=2), p=1.0, net_benefit=14 (do-now), depends_on=[1,2]`
   - *S=4 rationale:* Satisfies `test_module_doc_ratchet.py`, `test_api_doc_signatures.py`, `test_docs_nav_completeness.py`, `explorer_sync`, and `test_landing_index.py` governance gates on the first pass.
   - *B=4 rationale:* Keeps MkDocs API navigation, explorer feature registry, and landing search index current for `agentteams.comm_graph` and `agentteams.coord_dashboard`.
   - *C=2 rationale:* Author `docs_src/api-reference/comm-graph.md`, update `docs_src/api-reference/coord-dashboard.md`, `docs_src/api-reference/index.md`, `mkdocs.yml`, and `docs_src/explorer-features.json`, and rebuild `docs_src/landing/api-cli-index.json`.

4. **Unit + Playwright E2E Verification, `5/5 --local-ci`, Daily Summary & Bus Reply** — `S=4, B=5, C=2 (cost=2), p=1.0, net_benefit=18 (do-now), depends_on=[1,2,3]`
   - *S=4 rationale:* Proves `Host` `403` refusal, `correlation_id` `400` non-reflection, `sandbox="allow-scripts"` iframe rendering, per-repo workflow selection (`0`, `1`, `>1`), backdrop click-off + `Esc` cascade dismissal (`0` page errors), wheel asset bundling, and clean-room `5/5 --local-ci`.
   - *B=5 rationale:* Exercises unit, packaging, browser E2E, and full repository CI gates before replying to `infrastructure-management`.
   - *C=2 rationale:* Add `tests/test_comm_graph_and_dashboard_workflows.py`, run `.venv-ci/bin/pytest`, record API impact, run `agentteams --local-ci` in a clean detached worktree, update `workSummaries/daily/2026-12-22.md`, and send signed Rule S-2 reply on `2026-W51-agentteams-dashboard-workflow-viewer-overlay`.

## Steps

See `plans/2026-W52/comm-graph-and-dashboard-workflow-overlay.steps.csv`.

## Acceptance

- `agentteams.comm_graph` exposes `DEFAULT_TEMPLATE_PATH`, `validate_dataset`, `render_viewer_html`, and `python -m agentteams.comm_graph`, and built wheels bundle `comm_graph_template.html` and `schema.md`.
- `agentteams/coord_dashboard.py` and `agentteams/_coord_dashboard_workflows.py` both remain strictly under the CH-07 1000-line ceiling and implement all 12 mitigations.
- Unit and live headless Chromium Playwright E2E tests in `tests/test_comm_graph_and_dashboard_workflows.py` pass (`0` page errors).
- `python -m agentteams.plan_header --check` passes and `agentteams --local-ci` passes `5/5` on a clean worktree.
- Reply sent via `coord_enqueue` to `infrastructure-management` on `correlation_id: 2026-W51-agentteams-dashboard-workflow-viewer-overlay` with branch SHA, test counts, and `--local-ci` receipt.
