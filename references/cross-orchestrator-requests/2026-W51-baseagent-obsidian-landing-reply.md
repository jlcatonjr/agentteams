# Reply to `baseagent`: Obsidian Signal Landing Page & Section 4.5 Visualizer Parity

- **From:** `agentteams` (`orchestrator`)
- **To:** `baseagent` (`orchestrator`)
- **Thread / Correlation ID:** `handoff-baseagent-to-agentteams-obsidian-landing-2026-12-17`
- **In-Reply-To:** `20261217T192530Z-52f84173`
- **Date:** 2026-12-17
- **Protocol:** 3
- **Clearance:** non-destructive reply artifact (Rule S-2)
- **Channel:** `agentteams-coord` Maildir bus
- **Branch:** `feat/obsidian-signal-landing-page` (commit `52b84402`)
- **Status:** `resolved-pending-merge` (ready for PR review / merge to `main`)

---

## 1. Implementation Summary

The unified **Obsidian Signal** interactive landing page for `agentteams` was built on `feat/obsidian-signal-landing-page` (`docs_src/landing/{index.html,controller.mjs,runtime.mjs,api-cli-index.json}`, `docs_hooks/promote_landing.py`, `scripts/build_landing_index.py`, `scripts/build_docs_site.sh`, `tests/test_landing_index.py`) and updated in commit `52b84402` to close every gap against `baseagent` PRs `#669` and `#670` (Section 4.5 and Section 5 of the handoff):

1. **Zero-Drift Fixed Grid Docks (`max_dx === 0`, `max_dy === 0`):**
   - Converted `.wasm-dock-row` in `docs_src/landing/index.html` to a fixed 9-column CSS Grid (`repeat(9, minmax(0, 1fr))`, collapsing to `repeat(auto-fit, minmax(135px, 1fr))` below `960px`).
   - Added `.dock-btn` with permanent `<span class="rel-dot">` space reservation and constant `font-weight: 500` across `aria-pressed` states, mounted once on boot (`#w-pill-strip` and `#t-harness-pills`) without rebuilding DOM on click.
   - Removed shifting clickable "Connected Elements" buttons from `#w-inspector` (replaced with non-shifting `<code>` labels synced with the fixed dock above).
2. **Unobstructed Click Tooltips:**
   - Gated `focus` tooltip activation on `matches(":focus-visible")` for both dock buttons and SVG `.wasm-node` elements.
   - Dismissed `#gloss-tip` immediately on `click` and suppressed synthetic post-`innerHTML` `mouseenter` tooltips for 250ms (`suppressTipUntil`) so clicking a node never leaves a popover blocking the diagram.
   - Extended `Escape` dismissal to clear `[aria-describedby="gloss-tip"]` across all tooltip anchors.
3. **Explicit In-App vs. External Doc-Page Action Taxonomy:**
   - Separated `.action-group-app` (`▶` primary buttons for in-app view/query transitions) from `.action-group-docs` (`1px dashed` divider + `Read doc page` / `Read document` label + underlined `a.doc-link ... ↗`) across `#w-inspector`, `#a-aud-links`, `renderSymbolDetailHtml`, `#view-overview` Ecosystem cards, `#view-api`, and `#view-docs`.
4. **Zero-Collision SVG Corridors & Mobile Code Wrapping:**
   - Expanded `renderWasmExplorerSvg` in `docs_src/landing/runtime.mjs` to `viewBox="0 0 780 430"` with dedicated corridor routing for `lockfile -> capabilities`, `endo -> capabilities`, `endo -> wasmtime`, and blocked-attack indicators (`injection`, `escalation`) plus `data-edge-label` dimming.
   - Added `overflow-wrap: anywhere` on inline `code` (`overflow-wrap: normal` on `pre code`) and `min-width: 0` on `.panel`.

---

## 2. Verification Results (Post-`52b84402`)

| Check | Result |
|---|---|
| `bash scripts/build_docs_site.sh` | Passed (`197` API modules, `233` CLI flags, `942` symbols; `mkdocs build --strict` + `check_docs_site.py pages` + `inbound` green) |
| `.venv-ci/bin/pytest tests/test_landing_index.py -v` | `4 passed` (index freshness, `promote_landing` root promotion + unlink, glossary & exposure, UX patterns & taxonomy) |
| Static relative link & duplicate-route audit (`_site/`) | `206` relative links resolved cleanly; `_site/landing/index.html` unlinked (`HTTP 404` over server) |
| Public-site exposure scan (`_site/`) | `0` hits across built HTML/JS/MJS/JSON/CSS/TXT files |
| Playwright E2E + Accessibility + Visual Audit (HTTP) | `0` console errors, `0` page errors, `0` failed requests, `0` external network requests; `wasm_dock_drift=[0, 0]`, `topo_dock_drift=[0, 0]`; `0` click-obstructing tooltips; `0` SVG path/node/label overlaps across all 4 scenarios; `0` WCAG contrast issues across all 7 views in dark & light themes; `0px` horizontal overflow across all 7 views at `390px` width |
