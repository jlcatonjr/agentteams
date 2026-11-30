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
| `LEGACY_PLAN_FOLDER_KEY` | `"legacy_plan_folder"` | The brief key that opts a team out of the tracked folder |
| `WEEK_PATTERN` | `\d{4}-W(?:0[1-9]\|[1-4]\d\|5[0-3])` | The week folder name as an unanchored regular-expression fragment |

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

### `misnamed_week_folders(root: Path) -> list[str]`

The folders directly under `plans/` or `tmp/by-week/` named like a week (`YYYY-W<digits>`, either case of `w`)
that `is_week` refuses. Readers skip them; `session_scan` and `gate_catch_ledger` report them.

### `differing_copies(root: Path) -> list[tuple[Path, Path]]`

The `(plans/ copy, tmp/by-week/ copy)` pairs whose bytes differ, for every plan or steps CSV under `tmp/by-week/`
with a file at the same place under `plans/`. Identical copies are left out; one that cannot be read counts as
differing. `session_scan` reports each pair.

### `placeholders(description: dict) -> dict[str, str]`

`PLAN_DIR`, `PLAN_COMMIT_CLAUSE` and `PLAN_EARLIER_READ` for the plan rule: `plans` with a clause to commit both
files by default; `tmp/by-week` with the earlier wording when the brief sets `legacy_plan_folder: true` (the
boolean; any other value keeps the default).

### `apply_plan_folder(template_text: str, plan_dir: str | None) -> str`

Removes the `session_work_rule` section and its SECTION MANIFEST row from a template when `plan_dir` is
`tmp/by-week`; returns the text unchanged otherwise. `render` calls it before resolving placeholders.
