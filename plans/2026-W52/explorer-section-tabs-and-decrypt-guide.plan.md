---
type: plan
date: 2026-12-24
week: 2026-W52
topic: explorer section tabs and encrypted message decrypt guide
state: closed
outcome: "Implemented Feature A sticky sub-navigation tabs across all 10 Explorer views and Feature B #sec-bus-decrypt guide in view-bus with regression tests and strict docs checks."
supersedes:
---

# Explorer Per-Section Sub-Navigation Tabs & Encrypted Message Content Access Guide

**Branch:** `feat/explorer-section-tabs-and-decrypt-guide` (off `origin/dev`)
**Handoff ID:** `2026-W52-agentteams-explorer-section-tabs-and-decrypt-guide`
**Date:** 2026-12-24

## Design

Implement two coordinated Obsidian Signal Explorer UX upgrades in `docs_src/landing/index.html`, `docs_src/landing/controller.mjs`, and `docs_src/landing/runtime.mjs`:

1. **Feature A — Sticky Per-Section Sub-Navigation Tabs (`.view-subnav` / `.subnav-tabs`) across all 10 `.view` pages:**
   - Assign stable `id="sec-<view>-<slug>"` anchors to all major subsections across all 10 views (`view-overview`, `view-start`, `view-topology`, `view-wasm`, `view-labs`, `view-ci`, `view-bus`, `view-governance`, `view-api`, `view-docs`).
   - Add a sticky `.view-subnav` bar positioned directly beneath `.topbar` (`position: sticky; top: var(--topbar-h); z-index: 45;`), dynamically measuring `--topbar-h` and `--subnav-h` (with safe CSS fallbacks) and setting `scroll-margin-top: calc(var(--topbar-h) + var(--subnav-h) + 12px)` on all `[id^="sec-"]` anchors. Verify zero ancestor containers set `overflow: hidden/auto` that break viewport stickiness.
   - Render `.subnav-tabs` (`role="tablist"`) with horizontally scrollable pill links/buttons, `aria-current="location"` on the active subsection, smooth-scroll navigation, `IntersectionObserver` scroll-spy scoped to the active view, and WCAG 2.2 AA `ArrowLeft` / `ArrowRight` / `Home` / `End` keyboard navigation.
   - Pure inline CSS using existing Obsidian Signal custom properties (`--bg`, `--border`, `--accent`, `--accent-soft`, `--muted`, `--text`) with full dark/light parity and zero external requests.

2. **Feature B — Integrated Encrypted Message Content Access Guide (`#sec-bus-decrypt`) at the bottom of `view-bus`:**
   - Insert `<div id="sec-bus-decrypt" class="sec-head" style="margin-top:2rem;">` immediately after `#sec-bus-workflows` and immediately before `.ceiling-banner` / `.action-group-docs` in `view-bus`, and support `#/bus/decrypt` hash deep-linking.
   - Include:
     1. Envelope anatomy & interactive **Sealed (Metadata)** vs. **Decrypted (Recipient Key)** toggle displaying a synthetic v2 envelope before and after in-memory decryption (`signature_verified: true`, `content_authority: "tier-6-inert (C-4)"`).
     2. **4 Supported Access Paths** 4-card grid (`coord_dashboard --decrypt-workflows`, non-destructive Python peek via `agentteams._coord_crypto.decrypt_claimed_if_needed`, `coord claim --encryption-mode optional`, and C-4 hardened `coord_read_pointer`).
     3. **Interactive Decryption Command Builder** with canonical allowlisted synthetic team slugs, Access Path selector (Paths 1–4), Maildir folder (`new/`, `cur/`, `done/`), optional Envelope ID, dynamic **Safety Pill** (`NON-DESTRUCTIVE · READ-ONLY IN-MEMORY` vs. `MUTATES QUEUE · ACQUIRES LEASE (new/ -> cur/)`), and one-click Copy button with toast confirmation.
     4. **Filterable Troubleshooting Matrix** (5 core symptoms) rendered strictly via `document.createElement` + `textContent` (zero `innerHTML` on user/filter input).
     5. **C-4 / Rule S-2 Trust Boundary & Hygiene** (zero external URLs, zero local user paths, allowlisted synthetic slugs only).

## Steps

| Item | Severity | Breadth | Cost | Priority | Rationale |
|------|----------|---------|------|----------|-----------|
| Feature A: Sticky per-section sub-navigation tabs across all 10 views | Medium | High (all 10 Explorer views) | Low | 1 | Improves discoverability and navigation across every Explorer view with minimal CSS/JS footprint. |
| Feature B: `#sec-bus-decrypt` interactive guide at bottom of `view-bus` | Medium | Medium (`view-bus` + sub-nav integration) | Medium | 2 | Closes operator troubleshooting gap for encrypted Maildir envelopes while preserving C-4/S-2 and XSS safety. |
| Tests, CHANGELOG, docs build & clean-tree local CI verification | High | High (release gate) | Low | 3 | Enforces zero drift, DOM/OPSEC invariants, and 5/5 local CI compliance before reporting to hub. |

1. Create branch worktree off `origin/dev` and inspect `docs_src/landing/` and `tests/test_landing_index.py`.
2. Write plan and steps CSV under `plans/2026-W52/` and validate with `plan_header --check`.
3. Implement Feature A (`#sec-*` anchors, `.view-subnav` / `.subnav-tabs` CSS, `IntersectionObserver` scroll-spy, smooth-scroll, keyboard nav) across all 10 views.
4. Implement Feature B (`#sec-bus-decrypt` HTML, synthetic data/helpers, Sealed/Decrypted inspector, 4-card access paths, Command Builder + Safety Pill + Copy toast, DOM-safe Troubleshooting Matrix, `#/bus/decrypt` deep-link).
5. Add unit/DOM/OPSEC tests in `tests/test_landing_index.py` and add `CHANGELOG.md` `[Unreleased]` entry.
6. Run `scripts/build_landing_index.py --check`, `mkdocs build --strict`, `scripts/check_docs_site.py`, `pytest`, and clean-tree `agentteams --local-ci`.
7. Commit changes, update `workSummaries/daily/2026-12-24.md`, and report branch name + commit SHA to `infrastructure-management` via `coord_enqueue`.

## Acceptance

- Every multi-subsection `.view` (all 10 views) renders a sticky `.view-subnav` with valid `#sec-*` targets, `aria-current="location"`, scroll-spy, smooth-scroll, and `ArrowLeft`/`ArrowRight`/`Home`/`End` keyboard navigation.
- `view-bus` contains `#sec-bus-decrypt` immediately after `#sec-bus-workflows` and before `.ceiling-banner` / `.action-group-docs`, included in `view-bus`'s top sub-nav tabs, with zero `innerHTML` in the Troubleshooting Matrix filter rendering.
- Zero external script/link/img URLs and zero `/Users/` paths in `docs_src/landing/index.html`, `controller.mjs`, and `runtime.mjs`, and all CLI team slugs remain within the synthetic allowlist.
- `python3 scripts/build_landing_index.py --check`, `mkdocs build --strict`, `scripts/check_docs_site.py pages _site`, `scripts/check_docs_site.py inbound _site`, `pytest tests/test_landing_index.py`, and clean-tree `5/5 agentteams --local-ci` all PASS.
- `CHANGELOG.md` `[Unreleased]` updated and completion reported to `infrastructure-management` (`to_agent="orchestrator"`, `handoff_id="2026-W52-agentteams-explorer-section-tabs-and-decrypt-guide"`) without merging to `main` or signing tags.
