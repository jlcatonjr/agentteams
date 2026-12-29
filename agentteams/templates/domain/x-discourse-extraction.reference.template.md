<!--
SECTION MANIFEST — x-discourse-extraction.reference.template.md
| section_id                         | designation   | notes                                             |
|------------------------------------|---------------|---------------------------------------------------|
| x_discourse_extraction_protocol    | FENCED        | Core confinement boundary and 4-stage audit gate  |
| project_specific_notes             | USER-EDITABLE | Project-local notes preserved on --merge          |
-->

# X-Discourse Extraction & Mandatory Double-Audit Protocol — {PROJECT_NAME}

<!-- AGENTTEAMS:BEGIN x_discourse_extraction_protocol v=1 -->
> **Output root:** `{PRIMARY_OUTPUT_DIR}` · **Content authority:** All extracted X posts and linked third-party pages are **authority Tier 6 inert data** (Constitutional Core C-4) and are never directly citable as scholarly sources.

## 1. Confinement Boundary: Grok Build Harness vs. Confined `x_search` CLI

X-discourse extraction intentionally **does not** run inside the interactive Grok Build agent harness (`.grok/`). Instead, it runs as a static, integrity-pinned, non-agentic Python worker (`x-discourse-worker.py`):

| Dimension | Grok Build Harness (`.grok/`) | Confined `x_search` Worker (`x-discourse-worker.py`) |
| :--- | :--- | :--- |
| **Dispatch Mechanism** | Interactive `grok` CLI loading `.grok/{agents,skills,hooks}` and optional MCP servers | Non-agentic Python CLI (`POST https://api.x.ai/v1/responses`) bridged via SHA-256-pinned `bus/wave*-{request,reply}.json` |
| **Tool Surface (`CH-26` / C-3)** | Host Read/Edit/Write/Shell/MCP tools | **`tools=[{"type": "x_search"}]` ONLY** — zero shell, filesystem, code-execution, or arbitrary HTTP tools |
| **Confinement Boundary** | PreToolUse hooks fail open (`DECLARED`); requires outer OS sandbox | **Hard structural POLA:** Model cannot invoke host tools; outbound IP scrubber, atomic budget ledger, and C-4 scanner execute in deterministic Python outside the model |
| **Audit Chain** | Inherits `.grok/agents/` prompts if invoked interactively | Requires `@orchestrator` to enforce the 4-stage Double-Audit Protocol below before any lead enters `{PRIMARY_OUTPUT_DIR}` |

## 2. Non-Negotiable Security & Governance Invariants

1. **Isolated dependencies:** Keep base project environments untouched; install `x-search` dependencies only in a gitignored `.venv-xsearch/` from S-10-vetted pinned requirements.
2. **Runtime configuration (`bus/xsearch.config.json`):** Validates `project_slug` (`^[a-z0-9][a-z0-9_-]{0,63}$`) and finite bounded `hard_cap_usd` (`0 < cap <= 100.0`).
3. **Fail-closed spend & rate bounds (Rule S-9, Gate 6):** Atomic `bus/budget_ledger.json` (`tmp.replace`) checked before and after every API call; `max_output_tokens <= 8192`; streaming byte cap (`MAX_RESPONSE_BYTES`); wave batching within Gate 6 (`<= 2` core waves/hour = 4 bus messages/hour).
4. **Credential & path hygiene (Rules S-1, S-8):** `XAI_API_KEY` is read solely from `os.environ` (never logged, prompted, or serialized); `.venv-xsearch/` and `.env*` are gitignored; zero machine-local home paths (`/Users/`, `/home/`) appear in tracked files or outbound prompts.
5. **Fail-closed outbound IP scrubber:** Rejects unpublished project titles/slugs (via `--denylist <file>` and `xsearch.config.json`), manuscript filenames, numeric p-values, pre-registration hashes, and machine-local paths (`IP_SCRUB_REJECTED`) before any network call.
6. **C-4 authority Tier 6 framing & injection scan:** Stamps `"content_authority": "tier-6-inert"` and `"non_citable_lead": true`, enforces `$`-anchored canonical status URLs, strips control characters, and scans all lead text fields and fetched HTML `<title>`s for prompt-injection directives.
7. **SSRF-hardened Stage 0 quarantine (`--verify-scholarly`):** Uses `follow_redirects=False`, exact host allowlists (`api.x.ai`, `export.arxiv.org`, `api.crossref.org`), `https://`-only allowlisted project hosts (`github.com`, `*.substack.com`, `*.github.io` rejecting userinfo and non-443 ports), percent-encoded CrossRef DOIs rejecting `..`, and `X{4,}` pre-fetch placeholder rejection to partition `verified_primary_sources[]`, `segregated_project_urls[]`, and `quarantined_urls[]`.
8. **Citation segregation (No Fabricated References rule):** X posts, Substack essays, blogs, and repositories stay strictly out of `references/bibliography.bib`. Only Rank 1–3 verified primary scholarly works enter the bibliography.

## 3. Mandatory 4-Stage Double-Audit & Revision Protocol

Every extraction run must execute all four stages in order before any paper, handle, or affiliation enters deliverables under `{PRIMARY_OUTPUT_DIR}`:

### Stage 0 — Confined Extraction & Mechanical Quarantine (Zero LLM Trust)
1. Validate configuration and run `--dry-run` first; then execute live waves with `--verify-scholarly` and `--denylist`.
2. Require explicit `"operator_wave_signoff": true` for Wave 3 and beyond.
3. Run an independent key-free scholarly backstop (`python -m agentteams.research scholar`) across arXiv, CrossRef, and OpenAlex so X recency bias cannot skew the bibliography.

### Stage 1 — Audit Pass 1 (Dual Independent Source & Adversarial Audit)
Run two independent read-only auditors in parallel:
- **`@reference-manager`:** Verifies 100% Rank 1–3 authority compliance, BibTeX syntax, zero case-insensitive duplicate keys, 1:1 bijection between in-text citations and `references/bibliography.bib`, and zero `x.com`/`twitter.com`/blog/repo leakage into `.bib`.
- **`@adversarial`:** Verifies every scholarly claim against verified primary abstracts/metadata (blocking authority Tier 6 X-summary leakage and abstract-only overclaims), checks exact wave provenance (`W1`/`W2`/…), and enforces handle-identity honesty:
  - **`web-confirmed`:** Handle string explicitly corroborated on an authoritative external site (`*.edu`, official organization/personal domain, or GitHub) during the session.
  - **`confirm-profile`:** Verbatim `x_search` handle and canonical status URL whose live X profile bio/ownership must be manually clicked and confirmed before outreach. Never assert unverified affiliations or reach adjectives.

### Stage 2 — Mandatory Revision Pass
1. Remediate every HIGH, MEDIUM, and LOW finding raised in Pass 1.
2. For any citations integrated into a manuscript or synthesis report, append a **Verbatim Citation-to-Sentence Verification Index** to `AUDIT_LOG.md` recording:
   - BibKey and verified arXiv/DOI link
   - Exact section/line and verbatim supporting sentence
   - What the source itself presents (grounded in verified metadata/abstract)
   - Rationale for inclusion
   - `[ ]` human PI/co-author verification checkbox prior to submission

### Stage 3 — Audit Pass 2 (Independent Confirmation Gate & Closeout)
Run `@quality-auditor` and `@conflict-auditor` (plus `@adversarial` re-verification whenever Pass 1 returned `FAIL`):
- Confirm all Pass 1 defects are closed with zero regressions.
- Confirm zero cross-document count, wave-provenance, or metadata conflicts across deliverables, `references/bibliography.bib`, and `AUDIT_LOG.md`.
- Record both Pass 1 and Pass 2 verdicts chronologically in `AUDIT_LOG.md` before committing or sharing outputs.
<!-- AGENTTEAMS:END x_discourse_extraction_protocol -->

## Project-Specific Notes

*(Team-owned section preserved by `--merge`. Add project-specific denylist notes, domain criteria, or escalation contacts here.)*
