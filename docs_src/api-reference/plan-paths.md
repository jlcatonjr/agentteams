# `plan_paths` — AgentTeamsModule

Where a team's plans live, for every module that reads them.

> *Source: `agentteams/plan_paths.py`*

---

A generated team saves each plan and its steps CSV under the tracked folder `plans/YYYY-Www/`, so they are
committed with the work they describe. `tmp/by-week/YYYY-Www/` is the earlier plan folder, which most
repositories gitignore. It is still read, so a team that has not moved its plans keeps working and their history
stays visible. [`session_scan`](session_scan.md), [`gate_catch_ledger`](gate-catch-ledger.md) and
[`plan_header`](plan-header.md) go through this module, so a plan present in both folders is counted once, from
`plans/`.

## Constants

| Name | Value | Meaning |
|---|---|---|
| `PLAN_DIR` | `"plans"` | The tracked plan folder, relative to the repository root |
| `LEGACY_PLAN_DIR` | `"tmp/by-week"` | The earlier plan folder, still read |
| `PLAN_SUFFIXES` | `(".plan.md", ".steps.csv")` | File-name endings of the plan artifacts a session commits |

## Functions

### `is_week(name: str) -> bool`

True when `name` is an ISO week folder name, `YYYY-Www` with week 01 to 53.

### `week_folder(path: Path | str) -> str | None`

The `YYYY-Www` folder a plan sits in, directly under a `plans` or `by-week` folder; `None` when there is none.

### `plan_files(root: Path, pattern: str) -> list[Path]`

The paths matching `pattern` (a glob relative to each plan folder, such as `"*/*.steps.csv"`) under `plans/`, then
under `tmp/by-week/`. A `tmp/by-week/` path whose part below the folder was already listed from `plans/` is left
out: the tracked copy is the plan. Each folder's paths are sorted. Matches are not checked to be regular files; the
reader reports one it cannot read.
