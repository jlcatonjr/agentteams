---
type: plan
date: 2026-12-22
week: 2026-W52
topic: dashboard workflow bugfix and table sort filter controls
state: closed
outcome: "Implemented B1 prose https:// URL fix + clean 500 guard and F1-F3 has_graph disabled state, column sorting, and right-click non-null context menu on feat/comm-graph-and-dashboard-workflow-overlay."
supersedes:
---

# Plan: Live-Testing Bugfix (`B1`) & Table UX Controls (`F1`–`F3`) for `coord_dashboard` Workflow Overlay

- **Branch:** `feat/comm-graph-and-dashboard-workflow-overlay` (extending `846610a0` off `dev` `312196b9`, `1.7.9.dev0`)
- **Correlation Thread:** `2026-W51-agentteams-dashboard-workflow-viewer-overlay`
- **Inbound Spec (SHA-256 verified):** `~/githubrepositories/infrastructureManagement/references/cross-orchestrator-requests/2026-W51-agentteams-dashboard-workflow-bugfix-and-table-controls.md` (`sha256: 9c67d70976a137eba7a2d9415e835e350078385ce7bbacefecc2bf6ee03d6412`)

## Participant Sessions

| Team | Agent | Session / Instance ID | Role / Notes |
|---|---|---|---|
| `infrastructure-management` | `orchestrator` | `a28ac0e8-3615-4dd4-961a-d2cca4604b0e` | Requesting orchestrator (`20261222T235425Z-5f8f7a3837a97`) |
| `agentteams` | `orchestrator` | `6288224e-ee73-475a-a200-fe3db2d6cc51` | Implementing orchestrator (`feat/comm-graph-and-dashboard-workflow-overlay`) |

## Design

Implement `B1` and `F1`–`F3` in descending expected net benefit (subject to `depends_on`), preserving **C-3**, **C-4**, **C-5**, **Rule S-1**, **Rule S-2**, **Rule S-8**, **CH-07** (`<= 1000` lines with `>25` line margin), and **CH-24** (zero broad `except`):

1. **B1 — Scope `comm_graph` Offline Check to HTML Template Shell & Guard `/workflows/view` Against `ERR_EMPTY_RESPONSE` (`agentteams/comm_graph/__init__.py`, `agentteams/_coord_dashboard_workflows.py`)** — `S=5, B=5, C=1 (cost=1), p=1.0, net_benefit=24 (do-now)`
   - *S=5 rationale:* Fixes live HTTP handler crash (`ERR_EMPTY_RESPONSE`) whenever a real workflow message contains plain-text `https://github.com/...` PR/issue URLs (e.g. `2026-W51-agentteams-v1-6-1-patch-prep`).
   - *B=5 rationale:* Affects every workflow conversation containing URL citations across all fleet repositories.
   - *C=1 rationale:* Enforce `_EXTERNAL_URL_RE` strictly against the HTML/CSS/JS template shell (before embedding `#embedded-datasets` JSON, while keeping Rule S-8 `_HOME_PATH_RE` across the entire rendered HTML) and catch narrow `(ValueError, KeyError, TypeError, OSError)` in `handle_workflow_get` to return a clean `500` HTML/JSON response (`Cache-Control: no-store`, `X-Content-Type-Options: nosniff`) instead of dropping the TCP socket.

2. **F1 — `has_graph` Field & Disabled/Greyed-Out `View Graph` State (`agentteams/_coord_dashboard_workflows.py`)** — `S=3, B=4, C=1 (cost=1), p=1.0, net_benefit=11 (do-now), depends_on=[1]`
   - *S=3 rationale:* Prevents dead-end clicks on workflows lacking renderable graph nodes by surfacing graph availability upfront.
   - *B=4 rationale:* Applies to `GET /api/workflows`, the `Workflows` table `Action` column, and the in-overlay Workflow Switcher.
   - *C=1 rationale:* Emit boolean `has_graph` (plus numeric `age_seconds`) per workflow item in `/api/workflows`, render `disabled` greyed-out `View Graph` buttons (`cursor: not-allowed`, tooltip `"No graph available for this conversation"`) when `!w.has_graph`, and omit/disable non-graphable items in `#wf-switcher`.

3. **F2 & F3 — Clickable Column Sorting (`▲`/`▼`, `aria-sort`) & Right-Click Non-Null Context Menu on `Fleet Queues` and `Workflows` (`agentteams/_coord_dashboard_workflows.py`, `agentteams/coord_dashboard.py`)** — `S=4, B=4, C=2 (cost=2), p=1.0, net_benefit=14 (do-now), depends_on=[2]`
   - *S=4 rationale:* Gives operators fast keyboard/mouse column sorting and right-click non-null filtering across dense fleet queue and workflow tables.
   - *B=4 rationale:* Shared table-controls controller enhances both `Fleet Queues` (9 columns) and `Workflows` (6 columns) while keeping `coord_dashboard.py` `< 975` lines.
   - *C=2 rationale:* Add clickable/keyboard-accessible (`tabindex="0"`) `<th>` sorting (`aria-sort="ascending"` / `"descending"`, numeric sorting for counts/`Age`/`Oldest` seconds, lexicographic for text, `has_graph` for `Action`, predictable null placement) and right-click `contextmenu` floating menu (`Only show non-null rows for "<Column>"`, `Clear column filter`, `Clear all column filters`, `<th>` filter badge + controls-bar active filter pill, dismiss on outside click or `Esc`).

4. **Unit + Playwright E2E Verification, `5/5 --local-ci`, Daily Summary & Bus Reply** — `S=4, B=5, C=2 (cost=2), p=1.0, net_benefit=18 (do-now), depends_on=[1,2,3]`
   - *S=4 rationale:* Regression-pins `https://github.com/...` workflow rendering, `500` clean fallback, `has_graph=false` disabled button, `aria-sort` ascending/descending toggling, and right-click non-null filtering in headless Chromium before notifying `infrastructure-management`.
   - *B=5 rationale:* Exercises unit, browser E2E, code-hygiene (`CH-07`, `CH-24`), and full 5-check `--local-ci`.
   - *C=2 rationale:* Extend `tests/test_comm_graph_and_dashboard_workflows.py`, run `.venv-ci/bin/pytest`, record API impact if public signatures change, pass clean-worktree `agentteams --local-ci` (5/5), update `workSummaries/daily/2026-12-22.md`, and reply on `2026-W51-agentteams-dashboard-workflow-viewer-overlay`.

## Steps

See `plans/2026-W52/dashboard-workflow-bugfix-and-table-controls.steps.csv`.

## Acceptance

- Workflows containing `https://...` URLs in message text render `200` in `/workflows/view` with `0` errors, while external URLs in the HTML template shell are still rejected and unexpected render errors return a clean `500` response.
- `GET /api/workflows` includes `has_graph`, and `has_graph=false` rows render a disabled, greyed-out `View Graph` button (`title="No graph available for this conversation"`).
- `Fleet Queues` and `Workflows` column headers support click/keyboard ascending and descending sort (`aria-sort`) and right-click context-menu non-null row filtering with header indicators, active filter pills, and outside-click/`Esc` dismissal.
- Unit + live headless Chromium Playwright E2E tests pass (`0` page errors) and clean-worktree `agentteams --local-ci` passes `5/5`.
- Reply sent to `infrastructure-management` on `correlation_id: 2026-W51-agentteams-dashboard-workflow-viewer-overlay`.
