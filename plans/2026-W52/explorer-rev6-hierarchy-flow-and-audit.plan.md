---
type: plan
date: 2026-12-23
week: 2026-W52
topic: rev6 explorer upgrades — interactive comm_graph, hierarchy arrows + 6-stage flow stepper, and playwright application-tester + ux-auditor loop
state: closed
outcome: "Completed all Rev 6 upgrades (interactive comm_graph embed, directional SVG markers + collision-free Graph A/B + 6-stage flow stepper, and full live Playwright application-tester + ux-auditor pass with 0 defects)."
supersedes: explorer-workflow-graph-interactive-embed
---

# Plan: Rev 6 Explorer Upgrades — Interactive `comm_graph`, Hierarchy Flow Stepper, and Full Audit/Revision Loop

## Design

Complete all three Rev 6 upgrades on `feat/explorer-hierarchy-workflows-and-getting-started`:

1. **(A) Live Interactive `comm_graph` in `#sec-bus-workflows`:** Validate and keep the existing Rev 5 uncommitted foundation (`agentteams/comm_graph/comm_graph_template.html` `comm-graph:theme` listener, `scripts/build_workflow_graph_preview.py` 2-session synthetic generator emitting `docs_src/landing/workflow-graph-demo.html` + refreshed `workflow-graph-preview.png`, sandboxed `<iframe id="wf-inline-frame" src="./landing/workflow-graph-demo.html" sandbox="allow-scripts">` with zero `allow-same-origin`, Interactive/Snapshot toggle, `92vw × 88vh` overlay modal with `comm-graph:escape` cascade, and `comm-graph:theme` sync). Audit and fix any defects surfaced in live Playwright testing.
2. **(B) Hierarchical Structure & Step-by-Step Flow Conceptualization (`#sec-bus-hierarchy`):**
   - Add crisp SVG `<defs><marker>` directional arrowheads (`marker-end`) on every directed path in both Graph A (`renderHierarchyConceptSvg`) and Graph B (`renderHierarchyScalingSvg`).
   - Redesign Graph A (`viewBox="0 0 780 450"`) and Graph B (`viewBox="0 0 780 486"`) coordinates so every arrow clears node boxes, `"Sovereignty Gate"` sits cleanly between rows with zero border overlap, `DOMAIN ALPHA/BETA` boundary captions fit comfortably inside dashed boxes, and every edge label sits on an opaque pill backing.
   - Add `HIERARCHY_FLOW_STAGES` (6 stages: `Liaison Impact & Spec` -> `Root -> Sub-Manager Dispatch` -> `Bilateral Roster & Canary` -> `Sub-Manager -> Leaf Fan-Out` -> `Leaf Blockage -> Upward Funnel` -> `Leaf Local-CI & Hub Rollup`) with numbered SVG step badges (`1`..`6`) and an interactive **6-Stage Flow Stepper** (`#h-flow-bar`: stage buttons `1..6`, `Step`, `Play`/`Pause`, `Reset`, live `#h-flow-status` readout) wired in `controller.mjs` with automatic timer stop on view switch.
3. **(C) Full Live Playwright `application-tester` Multi-Dimension Matrix + `ux-auditor` Audit & Revision Loop:**
   - Build the site to `/tmp/at-rev6-site` with `mkdocs build --strict`, serve it on an ephemeral `127.0.0.1:<port>` loopback server with zero external requests, and run headless Playwright covering all 10 routes + deep links, `#/start` IDE/provider pills & PDF/HTML downloads, `#sec-bus-hierarchy` Graph A/B + 6-Stage Flow Stepper + 4 scenarios + 9-pill `0px`-drift dock + keyboard activation + depth switching, `#sec-bus-workflows` sandboxed iframe + Session 1/2 switcher + drawers + filters + node modal + parent jump + `Esc` 3-step cascade + overlay modal + PNG toggle, Dark/Light themes + `comm-graph:theme` sync, and Desktop (`1440×900`) / Tablet (`768×1024`) / Mobile (`375×812` & `320×812` zero-horizontal-overflow) viewports.
   - Write gitignored `capability_check.json`, `harness_parity.json`, `run_report.json` + SHA-256 hashed screenshots under `tmp/app-tester-explorer/`.
   - Audit built DOM, MkDocs anchor hygiene (`index.md#/start` warnings if present), WCAG 2.2 AA (`2.4.11` focus not obscured, `2.5.8` `>=24×24px` targets, contrast, heading order), and SVG bounding-box overlap/clipping against `docs-site-ux-rubric.reference.md` and `experiential-ux.reference.template.md`.
   - Fix every defect surfaced, rebuild, re-verify `0` defects, run `pytest`, `mkdocs build --strict`, commit cleanly, run clean-tree `agentteams --local-ci`, and reply to the coordinating hub via `coord_enqueue` (`status: resolved-pending-merge`).

## Prioritization (Net Benefit)

- **Item 1 (Upgrade B — Hierarchy arrowheads, collision fixes & 6-stage flow stepper):** Severity High (edges currently lack direction and cut through boxes/labels), Breadth High (all `#/bus/hierarchy` visitors), Cost Medium, Confidence High.
- **Item 2 (Upgrade C — Live Playwright `application-tester` + `ux-auditor` audit & fix loop):** Severity High (verifies zero defects across 10 routes, sandboxed iframe, WCAG, mobile overflow), Breadth High (entire Explorer), Cost Medium, Confidence High.
- **Item 3 (Upgrade A verification, regression tests & hygiene/CI closeout):** Severity High (guarantees sandbox invariant, OPSEC allowlist, deterministic builds, clean-tree receipt), Breadth High, Cost Low, Confidence High.

## Steps

1. Finalize Rev 6 plan (`plans/2026-W52/explorer-rev6-hierarchy-flow-and-audit.{plan.md,steps.csv}`) and validate header.
2. Implement Upgrade B in `docs_src/landing/runtime.mjs`, `docs_src/landing/index.html`, and `docs_src/landing/controller.mjs` (`HIERARCHY_FLOW_STAGES`, directional `<marker>` arrowheads, collision-free Graph A & Graph B coordinates, 6-Stage Flow Stepper UI & timer logic).
3. Expand `tests/test_landing_index.py` for Upgrade B (`HIERARCHY_FLOW_STAGES`, `<marker` arrowheads, `marker-end`, flow stepper controls) and run baseline checks (`build_workflow_graph_preview.py --check`, `check_explorer_feature_sync.py --check`, `build_landing_index.py --check`).
4. Build `/tmp/at-rev6-site` via `mkdocs build --strict` and inspect MkDocs INFO link output (`index.md#/start` etc.).
5. Execute live headless Playwright `application-tester` multi-dimension matrix + `ux-auditor` checks against `http://127.0.0.1:<port>/`, writing gitignored artifacts & SHA-256 screenshots to `tmp/app-tester-explorer/`, and inspect key screenshots visually.
6. Fix every UI, UX, WCAG, SVG overlap, or MkDocs link defect surfaced, rebuild, and re-run the live audit until `0` defects remain.
7. Run full verification (`pytest`, `build_workflow_graph_preview.py --check`, `check_explorer_feature_sync.py --check`, `build_landing_index.py --check`, `mkdocs build --strict`), verify zero OPSEC/external-sender leaks, commit cleanly on `feat/explorer-hierarchy-workflows-and-getting-started`, and run clean-tree `agentteams --local-ci`.
8. Ack claimed bus message and reply to the coordinating hub via `coord_enqueue` (`status: resolved-pending-merge`) with post-audit HEAD SHA and audit summary (do not merge to `dev`/`main`).

## Acceptance

- Both Graph A and Graph B render `<marker>` arrowheads (`marker-end`) on every directed edge with zero label/border/box collisions, plus working 6-Stage Flow Stepper (`Step`/`Play`/`Reset`).
- `#sec-bus-workflows` embeds `./landing/workflow-graph-demo.html` (2 synthetic sessions) inside `<iframe sandbox="allow-scripts">` (never `allow-same-origin`), with Interactive/PNG toggle, `92vw × 88vh` overlay modal, `comm-graph:escape` 3-step cascade, and `comm-graph:theme` sync.
- Live Playwright `application-tester` reports `0` `CONSOLE_ERROR`, `PAGE_ERROR`, `HTTP_ERROR`, `NETWORK_FAILURE`, `BROKEN_ROUTE`, `EMPTY_RENDER`, `0px` dock drift, and `0px` horizontal overflow at `375px` and `320px`, with valid `capability_check.json`, `harness_parity.json`, `run_report.json`, and SHA-256 screenshots in gitignored `tmp/app-tester-explorer/`.
- `ux-auditor` defects found are fixed and re-verified.
- Zero external sender repo names or local home paths anywhere in `agentteams` tracked files, tests, comments, or commit messages.
- `pytest`, `mkdocs build --strict`, and clean-tree `agentteams --local-ci` pass, and `coord_enqueue` reply sent with `status: resolved-pending-merge`.
