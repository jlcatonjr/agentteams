---
type: plan
date: 2026-12-29
week: 2026-W53
topic: Triage, verification, non-destructive remediation, and closure of the 13 open GitHub issues on jlcatonjr/agentteams
state: closed
outcome: "Closed #491 and #584 on main; opened PR #886 (#808) and feat/open-issues-triage-2026w53 PR (#698, #697, #563 Part B) targeting dev; prepared fix/vulnscan-585-a3-a4 (#585 A3/A4) awaiting operator manifest re-pin; audited #50, #571, #392, #602, #569, #493."
supersedes:
---

# Plan: Open GitHub Issues Triage, Remediation & Closure (`2026-W53`)

- **Correlation Thread:** `2026-W53-im-agentteams-open-issues-triage`
- **Requesting Team:** `infrastructure-management` (`20261230T022022Z-d553730666a67`)
- **Baseline Verified:** `origin/main` at `647165d1` (`v1.7.15`), `origin/dev` at `1b69a0aa`
- **Constraints:** No pushing/merging to `main`, `master`, or `release/*`; no tag signing; no modification of trust roots (`authorized-managers.txt`, signing keys, `security-decisions.log.csv`, constitution); no C-5 destructive or cross-repo action; zero `ENFORCEMENT_MODULES` edits in autonomous PRs targeting `dev` (separate branch/handoff for any `ENFORCEMENT_MODULES` or operator-gated item).

## Design

Verified triage of all 13 open issues on `jlcatonjr/agentteams` yields five execution lanes ordered by net benefit (`severity`, `breadth`, `cost`, `confidence` in `plans/2026-W53/im-open-issues-triage-and-remediation.steps.csv`):

1. **Ready-on-main closures (`#491`, `#584`)** — `S=3, B=4, C=1, p=1.0, net_benefit=11`:
   - `#491`: `d63ad8d3`..`db658566` (`bl48-67`) moved Rule 9 plans to `plans/YYYY-Www/`, added `session_work_rule` to `copilot-instructions.template.md`, added pre-commit scan of staged `plans/`, and updated `session_scan.py`. Verify and close `#491`.
   - `#584`: `faf919da`, `0f4a1572`, `3e13915a`, `0ced12d0` shipped `validate_fences`, public `FENCE_BEGIN_RE`/`FENCE_END_RE`, `TermIndexConfig.dir_name` derivation, `__all__` exports (`read_capped`, `escape`), runtime callable checks, and CPU-time tests (`138 passed` in `tests/test_term_index.py`). Item 4 (`term_index/` package split before beta exit) and `ENFORCEMENT_MODULES` entry (when gate blocks) are documented advisory/conditional dispositions. Verify and close `#584`.
2. **Ready-on-branch PR (`#808` — `fix/empty-tool-grant`)** — `S=5, B=4, C=1, p=1.0, net_benefit=19`:
   - `5b8c969d`, `f7d3c590` fix `tools: []` widening across Claude, Grok, Antigravity, and Codex (zero `ENFORCEMENT_MODULES`). Rebase onto `origin/dev`, verify tests/hygiene/scan, push feature branch, and open PR targeting `dev`. Keep `#808` open until merged into `main`.
3. **Autonomous non-`ENFORCEMENT_MODULES` fixes (`#698`, `#697`, `#563` Part B)** — `S=4, B=4, C=2, p=1.0, net_benefit=14`:
   - `#698`: Update `agentteams/_hook_python.py` `render_resolver` so the non-locked candidate loop checks `import sys, agentteams` when `_at_pp` is empty, updates `_at_why` without unconditionally claiming a recorded interpreter when none was recorded, and adds unit tests.
   - `#697`: Update `agentteams/interop.py` (`export_to_cai`) to store project-relative `source_dir` (checking downstream readers such as `interop.py:623`, `_wasm_enforcement`, and `multi_sync.py`) + regression tests.
   - `#563` Part B: Inspect whether one-step operator-run gate wiring (`--enable-gate` / `settings.hooks.example.json` + interpreter pin) can land cleanly without touching `ENFORCEMENT_MODULES` or trust roots; implement or document exact scope.
4. **`ENFORCEMENT_MODULES`-gated remediations (`#585` A3/A4)** — `S=4, B=3, C=2, p=0.9, net_benefit=8.8`:
   - `agentteams/vulnscan/runtimes.py` and `agentteams/vulnscan/daily.py` are in `ENFORCEMENT_MODULES`. Prepare A3 (`"resolute": "26.04"` in `OS_CODENAMES["ubuntu"]` + test) and evaluate/implement A4 (`daily --retry-hosts` for SSH exit 255) on a separate PR branch targeting `dev`, reporting exact module SHA-256 digests for operator `--write-integrity-manifest`.
5. **Audit, `@security` review & operator-gated evaluations (`#50`, `#571`, `#392`, `#602`, `#569`, `#493`)**:
   - `#50`: Independently verify all 5 `[F-5]` probes (`C0`, `C1`, `D1`, `E1`, `E4`) and local `[F-1]` findings; deliver verified probe-revalidation notes and exact `note_digest` values for operator `--redteam --accept-probe-baseline`.
   - `#571`: Check public `wasmtime` advisories (`36.0.21`..`36.0.25`, GHSA-5m8g, GHSA-hj27, GHSA-f8mm, GHSA-gcf4, GHSA-pjcp, GHSA-gwgc, GHSA-w2v8, GHSA-5465, GHSA-fc7q, GHSA-2fwf) under compute-only grant and prepare `@security` recommendation for operator decision-log/pin action.
   - `#392`: Compile full verified 17-item ledger (6.5 shipped, 10.5 remaining) without closing `#392` prematurely.
   - `#602`, `#569`, `#493`: Document verified Phase 1 / ruling status and operator-gated / trust-root blockers (`Rule 11(d)` constitution text + workflow for `#602`; `wasm_exec.py` C1–C9 vs closing `question` for `#569`; signed redirect file redesign for `#493`).

## Steps

See `plans/2026-W53/im-open-issues-triage-and-remediation.steps.csv` for ratings, dependencies, and status tracking.

1. Validate Rule 9 plan and steps CSV (`plan_header --check`, `plan_priority --require`).
2. Verify and close already-shipped issues `#491` and `#584` on GitHub with commit/test citations.
3. Rebase `fix/empty-tool-grant` onto `origin/dev` (`#808`), run tests/hygiene/scan, push feature branch, and open PR targeting `dev`.
4. Implement `#698` (`_hook_python.py`), `#697` (`interop.py`), and `#563` Part B (if non-`ENFORCEMENT_MODULES`) with tests on a clean feature branch targeting `dev`, verify CI/tests/hygiene/scan, and open PR.
5. Prepare `#585` A3 (`"resolute": "26.04"`) and A4 (`--retry-hosts`) on a separate `ENFORCEMENT_MODULES` feature branch targeting `dev` with tests and updated module SHA-256 report.
6. Finalize `#50`, `#571`, `#392`, `#602`, `#569`, `#493` verification audits and `docs_src` / API-impact / hygiene / conflict checks.
7. Commit Rule 9 plan artifacts, update `workSummaries/daily/2026-12-29.md`, and send `coord_enqueue` / `coord_ack` reply on `correlation_id: 2026-W53-im-agentteams-open-issues-triage` (`status=resolved-pending-merge`).

## Acceptance

- `#491` and `#584` closed on GitHub with verified commit/test citations (and zero premature closures of unmerged/incomplete issues).
- `#808` PR opened against `dev` with passing local unit/hygiene/integrity checks.
- `#698`, `#697` (and `#563` Part B if non-`ENFORCEMENT_MODULES`) implemented, tested, audited, and opened as a clean PR against `dev` with zero `ENFORCEMENT_MODULES` edits.
- `#585` A3/A4 prepared on a separate branch/PR targeting `dev` with explicit operator `--write-integrity-manifest` notice.
- `#50`, `#571`, `#392`, `#602`, `#569`, `#493` verified accurately; Rule 9 plan committed and `workSummaries/daily/2026-12-29.md` updated; Maildir reply sent via `coord_enqueue` / `coord_ack` with zero Rule S-1/S-2/S-8 leaks and zero trust-root or default-branch violations.
