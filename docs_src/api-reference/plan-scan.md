# `plan_scan` — AgentTeamsModule

Scans the plans a commit stages for secrets and machine paths, before the commit.

> *Source: `agentteams/plan_scan.py`*

---

A team commits its plans and steps CSVs to the tracked `plans/` folder ([`plan_paths`](plan-paths.md)), so what a
session writes into one is published with it. The pre-commit hook [`git_hooks`](git-hooks.md) installs runs this
module whenever the commit adds or changes a file under `plans/`. It reads each staged `*.plan.md` and
`*.steps.csv` from the index the commit is built from (so `git commit <path>`, which uses a temporary index, is
covered), not from the working tree, and scans it with [`scan`](scan.md)'s `scan_content`. A high-severity
finding (a credential, an absolute path with a user name, an injection pattern) refuses the commit. The message
names the file, line and category, never the matched text.

It fails closed: a staged plan it cannot read or decode as UTF-8, or a git query that fails, refuses the commit.
Bypass: `git commit --no-verify`.

## Command line

```bash
python -m agentteams.plan_scan [--repo PATH]
```

Exit `1` on a high-severity finding or a failure, `0` otherwise.

## Functions

### `staged_plan_paths(repo_root: Path) -> list[str]`

The `plans/` plan and steps CSV paths the index adds, copies, modifies or renames, sorted. Raises `PlanScanError`
when git fails.

### `scan_staged_plans(repo_root: Path) -> list[ScanFinding]`

Every finding, of every severity, in the staged content of those files. Raises `PlanScanError` when git fails or a
file cannot be read or decoded.

### `main(argv: list[str] | None = None) -> int`

The command line above.
