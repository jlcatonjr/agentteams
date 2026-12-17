# Handoff to `researchteam`: Unified "Obsidian Signal" Interactive Website, CLI/API Explorer & `agentteams` Ecosystem Integration

- **From:** `agentteams`
- **To:** `researchteam`
- **Date:** 2026-12-17
- **Status:** Ready for implementation
- **Reference Implementations:**
  - `~/githubrepositories/agentteams/docs_src/landing/{index.html,controller.mjs,runtime.mjs}`
  - `~/githubrepositories/agentteams/scripts/build_landing_index.py`
  - `~/githubrepositories/agentteams/docs_hooks/promote_landing.py`
  - `~/githubrepositories/agentteams/scripts/build_docs_site.sh`
  - `~/githubrepositories/baseAgent/docs_src/landing/{index.html,controller.mjs,runtime.mjs}`

---

## 1. Objective

Build a unified, interactive **Obsidian Signal** landing page and CLI/API Explorer for **`researchteam`** promoted to `_site/index.html` on `https://jlcatonjr.github.io/researchteam/`, and interconnect it bidirectionally with **`agentteams`** (`https://jlcatonjr.github.io/agentteams/`) so users experience Layer-1 (`agentteams`) and Layer-2 (`researchteam`) as one cohesive documentation and exploration platform.

---

## 2. Bidirectional Interconnection Contract (`agentteams` ↔ `researchteam`)

Both sites share the exact Obsidian Signal design tokens, dark-first + WCAG AA light mode toggle, zero-external-request asset discipline, and matching 5-view hash routing:

| Integration Surface | On `agentteams` (Implemented) | On `researchteam` (Target) |
|---|---|---|
| **Topbar Companion Pill** | `ResearchTeam ↗` → `https://jlcatonjr.github.io/researchteam/` | `agentteams ↗` → `https://jlcatonjr.github.io/agentteams/` |
| **Overview Ecosystem Strip (`03 // Connected Ecosystem`)** | Cards for `agentteams` (Layer-1), `ResearchTeam` (Layer-2), and `baseAgent` | Cards for `ResearchTeam` (Layer-2, this site), `agentteams` (Layer-1 Constitutional Engine), and `baseAgent` |
| **Deep-Link Route Symmetry** | `#/overview`, `#/topology/researchteam`, `#/governance`, `#/api`, `#/docs` | `#/overview`, `#/topology`, `#/provenance`, `#/api`, `#/docs` |
| **Cross-Site Layer Deep-Links** | Research Team audience & ResearchTeam topology link to `https://jlcatonjr.github.io/researchteam/` and `.../api-reference/` | Layer-1 governance & `toolchain.lock` provenance link to `https://jlcatonjr.github.io/agentteams/#/governance` and `https://jlcatonjr.github.io/agentteams/#/api` |
| **Zero External Asset Requests** | Cross-site links are standard `<a>` navigations only; zero external CSS/JS/font/image fetches | Same: zero external network requests during page load or interaction |

---

## 3. MkDocs Integration Architecture for `researchteam`

`researchteam` already uses `docs_dir: docs_src`, `site_dir: _site`, `use_directory_urls: true`, and Material for MkDocs with strict validation (`omitted_files: warn`, `absolute_links: warn`, `unrecognized_links: warn`, `anchors: warn`).

1. **Author the landing app under `docs_src/landing/`:**
   - `docs_src/landing/index.html` — Obsidian Signal 5-view shell, WCAG 2.2 AA dark/light tokens, ARIA combobox (`⌘K` / `/`), WCAG 1.4.13 hoverable `<dfn>` tooltips.
   - `docs_src/landing/runtime.mjs` — JSON index loader, 2-layer file-ownership & update engine, research workflow topology SVG renderer (reading computed CSS variables), glossary, audience paths, docs & ecosystem nav.
   - `docs_src/landing/controller.mjs` — 5-view routing (`pushState` + hash hydration), interactive proofs, topology stepping, provenance sandbox, CLI/API filters, combobox, theme toggle.
2. **Generate `docs_src/landing/api-cli-index.json` via `scripts/build_landing_index.py` (stdlib-only, supports `--check`):**
   - Extracts metadata from `pyproject.toml`.
   - Indexes all 19 API reference modules in `docs_src/api-reference/` (`cli`, `update`, `init`, `adopt`, `personalize`, `doctor`, `drift`, `fetch`, `frozen`, `frozen-snapshot`, `manifest`, `notes`, `referee`, `release`, `scripts`, `term-core-upstream`, `workflow-sync`, `agentteams-provenance`).
   - Indexes CLI commands/flags from `docs_src/cli-reference.md` and bridge commands from `docs_src/bridge-reference.md`.
   - Note: `researchteam/mkdocs.yml` currently lists only 5 of the 19 `api-reference/*.md` files in `nav:`; ensure `mkdocs build --strict` stays green and consider adding the remaining `api-reference/*.md` pages to `nav:` if desired so every indexed doc link resolves cleanly.
3. **Promote `_site/landing/index.html` to `_site/index.html` via `docs_hooks/promote_landing.py`:**
   - Register `hooks: [docs_hooks/promote_landing.py]` in `mkdocs.yml`.
   - Copy `_site/landing/index.html` → `_site/index.html` and **unlink** `_site/landing/index.html` so `/landing/` cannot serve broken relative paths.
4. **Provide a location-agnostic build script** (`scripts/build_docs_site.sh`) that runs `scripts/build_landing_index.py` and `mkdocs build --strict --site-dir _site`.

---

## 4. Mapping the 5 Unified Views to `researchteam`

| View Tab | `researchteam` Implementation |
|---|---|
| **1. Overview (`#/overview`)** | Hero thesis (*"Conduct rigorous, source-grounded scholarly research with two-layer auto-updating agent infrastructure."*) + pinned install bar (`pip install "researchteam @ git+https://github.com/jlcatonjr/researchteam.git@v1.6.2"`) + **Live Two-Layer Update Proof** (click `Layer-1 (.github/agents/)`, `Layer-2 (docs/, scripts/, .claude/)`, `Project Identity (README.md, CLAUDE.md header)`, `User Research (Projects/, references/)` to see exact ownership and update rules) + **Live Scholarly Workflow Stage** (shared with View 2) + 3-Property Bento (*Source-Grounded Citations* / *Two-Layer Update Safety* / *Provenance-Verified Toolchain*) + **Honest Ceiling** (citation verification scope, `toolchain.lock` boundaries, beta surfaces) + 4-Audience Switcher (*Solo Researcher*, *Research Lab / PI*, *Derived-Repo Maintainer*, *agentteams Integrator*) + **Connected Ecosystem Strip** (`ResearchTeam` ↔ `agentteams` ↔ `baseAgent`). |
| **2. Workflow & Layers (`#/topology`)** | **Interactive Research Pipeline & Layer Ownership Simulator**: pick an archetype (*Empirical Study*, *Literature Review*, *Derived-Repo Autosync CI*, *Referee Audit*), toggle update mode (`researchteam update`, `--layer2-only`, `--layer1-only`, `personalize`, `materialize`), step through stages (`init` → `personalize` → `source grounding` → `drafting in Projects/` → `referee audit` → `2-layer update`), inspect each agent's role & file ownership, and view an accessible `<details class="table-twin">` ownership matrix. |
| **3. Update & Provenance Sandbox (`#/provenance`)** | **Two-Layer Update & `toolchain.lock` Sandbox**: toggle `toolchain.lock` tag signature status, frozen fence drift, local customizations in managed files, `--dry-run`, `--yes`, `--accept-upstream`, and `--no-codex`; test concrete operations (`researchteam update`, `researchteam materialize`, `researchteam personalize --force`, `researchteam doctor --drift`, `researchteam workflow-sync`) and observe exact fail-closed outcomes + deep-link to `agentteams`'s Governance Sandbox (`https://jlcatonjr.github.io/agentteams/#/governance`) for Layer-1 constitutional rules. |
| **4. CLI & API Browser (`#/api`)** | **Unified CLI, Bridge & Public API Browser**: searches `docs_src/landing/api-cli-index.json` across `researchteam` CLI subcommands, Bridge reference, and all 19 Python API modules, with package group filter, kind checkboxes, Reset, GitHub source links, and cross-link to `https://jlcatonjr.github.io/agentteams/#/api` for Layer-1 `agentteams` APIs. |
| **5. Guides & Ecosystem (`#/docs`)** | Prominent **Getting Started & Two-Layer Architecture** card + **agentteams Layer-1 Companion** card (`https://jlcatonjr.github.io/agentteams/` + Security Handbook + Book) + 3-column directory covering `getting-started/`, `cli-reference/`, `bridge-reference/`, `guides/`, and `api-reference/`. |

---

## 5. Mandatory Post-Production Audit & Playwright Validation Protocol

Before committing or opening a PR in `researchteam`, verify every gate:

1. **Code Snippet Truthfulness:** Verify every `researchteam` CLI command and Python API signature against `researchteam --help` and `researchteam/cli.py`.
2. **Duplicate Route Cleanup:** Confirm `_site/landing/index.html` is unlinked by `on_post_build`.
3. **Static Link & Asset Audit:** Programmatically verify every `./` `href`, generated API/CLI doc link, and `<dfn data-term="...">` glossary key resolves in `_site/`.
4. **WCAG 2.2 AA Accessibility:** Contrast `>= 4.5:1` in dark and light themes; full ARIA combobox semantics on `⌘K` / `/`; WCAG 1.4.13 hoverable `<dfn>` tooltips with `Escape` dismissal; `prefers-reduced-motion: reduce`; `0px` horizontal overflow at `390px` mobile width.
5. **Public-Site Exposure Gate:** Scan `_site/` for 0 local home paths, 0 private names, and 0 secrets.
6. **Playwright E2E + Screenshot Validation (over HTTP, never `file://`):** Assert 0 console errors, 0 uncaught page errors, 0 failed requests, and 0 external network requests across all 5 views, interactive controls, dark/light themes, and 390px mobile layout.
