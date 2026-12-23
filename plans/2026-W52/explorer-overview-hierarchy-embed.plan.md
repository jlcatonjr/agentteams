---
type: plan
date: 2026-12-23
week: 2026-W52
topic: embed interactive hierarchical fleet management and message bus stage inside landing page overview
state: closed
outcome: "Embedded #sec-overview-hierarchy inside #view-overview with Hero CTA, ov-ha/ov-hb markers (0 duplicate IDs), 9-card bidirectional dock, lazy sandboxed workflow iframe + overlay reuse, unit tests, and 0-defect Playwright WCAG 2.2 AA audit."
supersedes: ""
---

# Plan: Overview Interactive Hierarchy & Workflow Graph Embed (`#sec-overview-hierarchy`)

## Design

Mirror the interactive Overview embed pattern inside `#view-overview` (`docs_src/landing/{index.html,runtime.mjs,controller.mjs}`) while reusing all existing `HIERARCHY_*` data, SVG renderers, and `#wf-overlay-backdrop` with zero duplication and zero duplicate DOM/SVG IDs:

1. **Parameterize SVG marker prefixes (`docs_src/landing/runtime.mjs`):**
   - Add `markerPrefix = "ha"` to `renderHierarchyConceptSvg(selectedId, hoveredId, scenarioId, flowStageIdx = null, markerPrefix = "ha")` and `markerPrefix = "hb"` to `renderHierarchyScalingSvg(selectedId, hoveredId, scenarioId, flowStageIdx = null, markerPrefix = "hb")`.
   - Emit `hierMarkerDefs(markerPrefix, palette)`, `url(#${markerPrefix}-arr-${mKey})`, and `data-marker-prefix="${esc(markerPrefix)}"` so `#view-bus` uses `ha`/`hb` and `#view-overview` uses `ov-ha`/`ov-hb`.
2. **Add Hero CTA & `#sec-overview-hierarchy` (`docs_src/landing/index.html`):**
   - Add a `Message Bus & Fleet` CTA button in `#view-overview .hero-cta` that smoothly scrolls to `#sec-overview-hierarchy` and focuses its `<h2>`.
   - Insert `#sec-overview-hierarchy` (`03 // Hierarchical Fleet Management & Message Bus`) directly after `02 // Entry Paths` and renumber `Connected Ecosystem` to `04 // Connected Ecosystem`.
   - Provide 3-mode switcher (`#ov-h-mode-tabs`): `Graph A: Concept & @repo-liaison` (`concept`, default), `Graph B: Multi-Tier Fleet Scaling` (`scaling`), and `Live Workflow Graph (comm_graph)` (`workflow`).
   - Inside `#ov-h-graph-panel`: compact 6-stage flow bar (`#ov-h-flow-bar`, `#ov-h-step`, `#ov-h-play`, `#ov-h-reset`, `#ov-h-flow-stages`, `#ov-h-status`), 9-card prototypical role mini-graph dock (`#ov-h-pill-strip` sharing `.wasm-dock-row .h-dock-row .hier-motif-dock`), `#ov-h-svg-slot`, `#ov-h-trail`, and `#ov-h-inspector`.
   - Inside `#ov-h-workflow-panel` (`hidden` by default): lazy-loaded `<iframe id="ov-h-wf-frame" class="wf-embed-frame" data-src="./landing/workflow-graph-demo.html" sandbox="allow-scripts" ...>` (no `allow-same-origin`) and `#ov-h-open-overlay` reusing `#wf-overlay-backdrop`.
   - Add a stage footer bar with deep-link buttons to `#/bus/hierarchy` and `#/bus/workflows` plus a doc link to `./cross-repository-coordination-guide/`.
   - Share `.hier-motif-dock` CSS with `.h-dock-row` across `1440px` (9-col), `768px`/`375px` (3×3), and `320px` (2-col) with `0.0px` layout shift and `>= 24×24px` touch targets.
3. **Wire Shared Hierarchy Instance & Theme/Lifecycle Sync (`docs_src/landing/controller.mjs`):**
   - Factor shared dock/flow/SVG/bidirectional-hover logic cleanly for both `#h-*` (`ha`/`hb`) and `#ov-h-*` (`ov-ha`/`ov-hb`) instances while keeping all existing `#view-bus` symbol names and behaviors intact.
   - Auto-stop `#ov-h-play` when switching to `workflow` mode or leaving `#view-overview`; auto-stop `#h-flow-play` when leaving `#view-bus`.
   - Lazy-load `#ov-h-wf-frame` from `data-src` on first `workflow` mode activation and sync Dark/Light `comm-graph:theme` `postMessage` on load and `#theme-toggle`.
   - Redraw `#sec-overview-hierarchy` on `#theme-toggle` and handle `[data-scroll-to]` and `[data-go-hash]` controls cleanly.
4. **Unit Tests (`tests/test_landing_index.py`):**
   - Cover `#sec-overview-hierarchy`, `04 // Connected Ecosystem`, `ov-ha`/`ov-hb` marker prefix separation (via Node ESM check or AST/runtime check), zero duplicate HTML/SVG `id`s, `data-src` lazy-load, and `sandbox="allow-scripts"` with zero `allow-same-origin`.
5. **Strict Build, Live Playwright Audit & Revision Loop:**
   - Run `build_landing_index.py --check`, `check_explorer_feature_sync.py --check`, `pytest tests/test_landing_index.py tests/test_explorer_feature_sync.py`, and `mkdocs build --strict --site-dir /tmp/at-overview-site`.
   - Serve `/tmp/at-overview-site` on an ephemeral `127.0.0.1:<port>` loopback port and run a full Playwright `application-tester` user-path matrix + `ux-auditor` WCAG 2.2 AA audit covering 0 duplicate DOM IDs, 9-card bidirectional hover/click on Overview Graph A & B, 6-stage `Step`/`Play`/`Reset`, lazy-loaded `#ov-h-wf-frame`, `comm-graph:theme` sync, overlay `Esc`, deep-links to `#/bus/hierarchy` and `#/bus/workflows`, `0.0px` dock drift, `0px` overflow at `1440`/`768`/`375`/`320px` in Dark & Light themes, and `>= 24×24px` targets. Fix any defect found and re-run until 0 defects remain.
6. **Commit, Local CI, PR & Coordination Reply:**
   - Commit cleanly on `feat/explorer-overview-hierarchy-embed` off `origin/main` (`86f264bed5b418d92399d1283d39d55ac388102f`), keeping Playwright scratch outputs under gitignored `tmp/`.
   - Run clean-tree `agentteams --local-ci --project .` (`5/5 PASS`), push branch to `origin`, open PR into `dev` and follow repository merge flow (holding final `main` merge for operator approval), and reply via `coord_enqueue` (`status: resolved-pending-merge`).

## Prioritization (Net Benefit)

- **Item 1 (Parameterized SVG marker prefixes `ha`/`hb` vs `ov-ha`/`ov-hb`):** Severity High (prevents broken marker references and duplicate DOM IDs), Breadth High (both Overview and Message Bus views), Cost Low, Confidence High.
- **Item 2 (Hero CTA + `#sec-overview-hierarchy` HTML/CSS + shared `.hier-motif-dock`):** Severity High (core requested user-facing embed and responsive grid), Breadth High (every landing-page visitor), Cost Medium, Confidence High.
- **Item 3 (Controller wiring: lazy iframe, theme sync, auto-pause, bidirectional hover, deep-links):** Severity High (interactive parity and zero layout shift / zero leaks), Breadth High (Overview and Bus workflows), Cost Medium, Confidence High.
- **Item 4 (Unit tests + strict MkDocs build + Playwright audit loop):** Severity High (proves 0 duplicate IDs, WCAG 2.2 AA, 0 defects across 4 viewports × 2 themes), Breadth High (release safety), Cost Medium, Confidence High.
- **Item 5 (Clean commit, local CI, PR, coordination reply):** Severity High (completes governed delivery), Breadth Medium (maintainers & peer coordinator), Cost Low, Confidence High.

## Steps

1. Read Tier-6 specification via `coord_read_pointer`, branch `feat/explorer-overview-hierarchy-embed` off `origin/main` (`86f264bed5b4`), and author plan and steps CSV.
2. Parameterize `markerPrefix` on `renderHierarchyConceptSvg` and `renderHierarchyScalingSvg` in `docs_src/landing/runtime.mjs`.
3. Add Hero CTA, `#sec-overview-hierarchy`, renumbered `04 // Connected Ecosystem`, and shared `.hier-motif-dock` CSS in `docs_src/landing/index.html`.
4. Wire shared hierarchy controller for `#view-overview` (`#ov-h-*`, `ov-ha`/`ov-hb`), lazy `#ov-h-wf-frame`, `#ov-h-open-overlay`, theme sync, auto-pause, `[data-scroll-to]`, and `[data-go-hash]` in `docs_src/landing/controller.mjs`.
5. Add unit tests in `tests/test_landing_index.py` covering `#sec-overview-hierarchy`, `ov-ha`/`ov-hb` marker prefix separation, zero duplicate IDs, and `sandbox="allow-scripts"` hygiene.
6. Run `build_landing_index.py --check`, `check_explorer_feature_sync.py --check`, `pytest`, and `mkdocs build --strict --site-dir /tmp/at-overview-site`, then run full live Playwright `application-tester` + `ux-auditor` audit and revision loop until 0 defects remain.
7. Commit cleanly on `feat/explorer-overview-hierarchy-embed`, run clean-tree `agentteams --local-ci --project .`, push and open PR(s) (holding `main` merge for operator approval), and send `coord_enqueue` reply (`resolved-pending-merge`).

## Acceptance

- `#view-overview .hero-cta` includes a `Message Bus & Fleet` CTA jumping cleanly to `#sec-overview-hierarchy`.
- `#sec-overview-hierarchy` sits between `02 // Entry Paths` and `04 // Connected Ecosystem` with 3-mode switcher (`concept` default, `scaling`, `workflow`), 6-stage `Step`/`Play`/`Reset` bar, 9-card mini-graph dock, bidirectional hover/focus/click highlighting, expanded role motif in `#ov-h-inspector`, lazy-loaded `#ov-h-wf-frame` (`sandbox="allow-scripts"` only, no `allow-same-origin`), `#ov-h-open-overlay` reusing `#wf-overlay-backdrop`, Dark/Light `comm-graph:theme` sync, and deep-link footer CTAs (`#/bus/hierarchy`, `#/bus/workflows`, `./cross-repository-coordination-guide/`).
- Zero duplicate DOM or SVG `<marker>` `id` attributes exist anywhere in the document (`ha`/`hb` in `#view-bus`, `ov-ha`/`ov-hb` in `#view-overview`).
- `build_landing_index.py --check`, `check_explorer_feature_sync.py --check`, `pytest tests/test_landing_index.py tests/test_explorer_feature_sync.py`, and `mkdocs build --strict --site-dir /tmp/at-overview-site` pass.
- Playwright `application-tester` + `ux-auditor` reports 0 defects across `1440`/`768`/`375`/`320px` in Dark & Light themes, `0.0px` dock drift, `0px` horizontal overflow, `>= 24×24px` target sizes, 0 console/page/HTTP/network/route/empty-render errors, and 0 external requests.
- Clean-tree `agentteams --local-ci --project .` passes `5/5`, zero private names or local home paths appear in tracked files/tests/comments/commits, PR is opened (with `main` merge held for operator approval), and `coord_enqueue` reply is sent.
