---
type: plan
date: 2026-12-23
week: 2026-W52
topic: rev7 explorer follow-up — prototypical role mini-graphs, 1:1 node parity across graphs A and B, and live bidirectional hover highlighting
state: closed
outcome: "Added 9 prototypical role mini-graphs (88x30), expanded 340x76 inspector motifs, 1:1 9-role parity on Graph A and Graph B, in-place bidirectional hover/focus highlighting (0px drift, zero focus loss), and passed Playwright audit with 0 defects."
supersedes: explorer-rev6-hierarchy-flow-and-audit
---

# Plan: Rev 7 Explorer Follow-Up — Prototypical Role Mini-Graphs & Bidirectional Interactive Highlighting

## Design

Upgrade `#sec-bus-hierarchy` in `docs_src/landing/{index.html,runtime.mjs,controller.mjs}` and `tests/test_landing_index.py` on branch `feat/explorer-hierarchy-workflows-and-getting-started`:

1. **Prototypical Role Mini-Graphs (`#h-pill-strip`) & Expanded Wiring Motif (`#h-inspector`):**
   - Add `renderHierarchyMiniGraphSvg(roleId)` in `docs_src/landing/runtime.mjs` returning a crisp, distinct `viewBox="0 0 88 30"` (`aria-hidden="true"`) SVG using CSS variables and inline geometric arrowheads so every role card in `#h-pill-strip` displays its prototypical local wiring pattern directly above its label.
   - Add `renderHierarchyMotifSvg(roleId)` returning a labeled `viewBox="0 0 340 76"` SVG placed inside `HIERARCHY INSPECTOR` (`#h-inspector`) showing the selected role and its upstream/downstream neighbors.
   - Style `.h-dock-row` / `.h-dock-card` cleanly across `1440px` (9-col), `768px` (3x3), `375px` (3x3 compact), and `320px` (compact 2-col, zero horizontal overflow), with `>= 24x24px` target sizes and strictly `0px` height/width shift on hover, focus, related, and active states.
2. **1:1 Role Node Presence Across BOTH Conceptual Graphs (Zero Orphaned Roles):**
   - Update `renderHierarchyConceptSvg` (Graph A) to render all 9 role IDs as `[data-hier-node="<id>"]` elements by placing `sub_mgr_alpha` and `sub_mgr_beta` side-by-side inside the Managed Repo column with clean downward arrows from `bilateral_roster` and downward arrows to `leaf_sovereign`.
   - Update `renderHierarchyScalingSvg` (Graph B) to render all 9 role IDs as `[data-hier-node="<id>"]` elements by adding compact clickable control nodes for `mgmt_liaison`, `s2_spec_ledger`, and `bilateral_roster` along the Root cascade with directed edges.
   - Remove the jarring automatic graph-mode jump when clicking `sub_mgr_alpha` or `sub_mgr_beta` in `#h-pill-strip`.
   - Keep `bilateral_roster` <-> `sub_mgr_beta` adjacency symmetric in `HIERARCHY_NODES`.
3. **True Bidirectional In-Place Interactive Highlighting (Hover + Focus + Click):**
   - Tag every directed edge path and edge label pill in Graph A and Graph B with `data-hier-edge`, `data-edge-a`, `data-edge-b`, and `data-marker-prefix` on the SVG.
   - Add `syncHierarchyHighlight()` in `docs_src/landing/controller.mjs` to update `#h-pill-strip` (`data-hovered`, `data-rel`, `aria-pressed`), `#h-trail`, and `#h-svg-slot svg` nodes/edges/pills strictly in-place on `mouseenter`, `mouseleave`, `focus`, and `blur` without destroying DOM nodes (zero flicker, zero focus loss, `0px` layout shift).
   - Preserve keyboard focus across `redrawHierarchyExplorer()` when activating an SVG node via `Enter`/`Space`.
4. **Tests, Live Playwright Audit & Verification:**
   - Extend `tests/test_landing_index.py` to execute Node ESM verification (or structural/DOM assertions) confirming all 9 role IDs emit `[data-hier-node="<id>"]` in both Graph A and Graph B, all 9 mini-graph SVGs (`viewBox="0 0 88 30"`) and expanded motif SVGs (`viewBox="0 0 340 76"`) render cleanly, no `sub_mgr_alpha`/`sub_mgr_beta` jump exists, and zero private leakage occurs.
   - Extend `tmp/app-tester-explorer/run_audit.py` to verify bidirectional `hover()` between all 9 `#h-pill-strip [data-h-pill]` cards and all 9 `#h-svg-slot [data-hier-node]` nodes on BOTH Graph A and Graph B, `0px` dock drift, `1440px`/`768px`/`375px`/`320px` overflow/target checks, Dark/Light themes, and `0` console/page/HTTP errors.
   - Run `pytest`, `build_workflow_graph_preview.py --check`, `check_explorer_feature_sync.py --check`, `build_landing_index.py --check`, `mkdocs build --strict`, commit cleanly, run clean-tree `agentteams --local-ci`, and reply over the coordination bus (`status: resolved-pending-merge`).

## Prioritization (Net Benefit)

- **Item 1 (Prototypical mini-graphs + expanded motif SVG):** Severity Medium-High (directly addresses user request for role motifs inside container), Breadth High (all `#/bus/hierarchy` users), Cost Medium, Confidence High.
- **Item 2 (1:1 9-role presence on Graph A & B + remove jump):** Severity High (eliminates orphaned container elements on both conceptual graphs), Breadth High, Cost Low-Medium, Confidence High.
- **Item 3 (In-place bidirectional hover/focus highlighting):** Severity High (eliminates static disconnect between container and graph without flicker/focus loss), Breadth High, Cost Medium, Confidence High.
- **Item 4 (Tests, live Playwright audit & clean-tree local CI):** Severity High (verifies zero regressions across all viewports/themes), Breadth High, Cost Low, Confidence High.

## Steps

1. Claim/verify inbound coordination message and read Rev 7 specification via `coord_read_pointer`; write Rev 7 plan and steps CSV.
2. Add `renderHierarchyMiniGraphSvg`, `renderHierarchyMotifSvg`, symmetric `sub_mgr_beta`/`bilateral_roster` edges, 9-role Graph A and Graph B SVGs with `data-hier-edge` metadata in `docs_src/landing/runtime.mjs`.
3. Add responsive 9-col / 3x3 / compact mobile mini-graph card CSS with `0px` shift in `docs_src/landing/index.html` and wire mini-graphs, expanded motif, `syncHierarchyHighlight()`, focus preservation, and no-jump click behavior in `docs_src/landing/controller.mjs`.
4. Update `tests/test_landing_index.py` for 1:1 9-role presence on both graphs, mini-graph/motif SVGs, bidirectional highlighting hooks, and zero private leakage.
5. Rebuild `/tmp/at-rev7-site` via `mkdocs build --strict` and run extended live Playwright `application-tester` + `ux-auditor` audit covering all 9 bidirectional hovers on both Graph A and Graph B, viewports `1440`/`768`/`375`/`320`, and Dark/Light themes; fix any defects found and re-run.
6. Run `pytest`, landing/sync/preview `--check` scripts, and `mkdocs build --strict`; commit cleanly; run clean-tree `agentteams --local-ci`; ack claimed message and reply `resolved-pending-merge`.

## Acceptance

- All 9 role cards in `#h-pill-strip` render distinct `viewBox="0 0 88 30"` (`aria-hidden="true"`) prototypical mini-graph SVGs above their labels, and `#h-inspector` renders a labeled `viewBox="0 0 340 76"` motif SVG.
- Both Graph A (`renderHierarchyConceptSvg`) and Graph B (`renderHierarchyScalingSvg`) contain all 9 `[data-hier-node="<id>"]` elements with zero text/border collisions and crisp directional arrowheads.
- Clicking `sub_mgr_alpha` or `sub_mgr_beta` in `#h-pill-strip` does not switch `graphMode`.
- Hovering/focusing any dock card highlights the matching SVG node, incident edges, and related nodes/cards in-place; hovering/focusing any SVG node highlights the matching dock card (`data-hovered="true"`) and related dock cards (`data-rel="true"`) in real time with `0px` height/width shift and zero focus loss.
- Playwright reports `0` console/page/HTTP/network/route/empty errors, `0px` dock drift, `0px` overflow at `375px` and `320px`, and `>= 24x24px` target sizes; `pytest`, `mkdocs build --strict`, and clean-tree `agentteams --local-ci` pass.
- No external sender repo names or local home paths exist in tracked files, tests, comments, or commit messages.
