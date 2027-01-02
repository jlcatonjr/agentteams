# `fleet` — AgentTeamsModule

Safely run `--update --merge` across **every** agent-infrastructure workspace under a parent directory (and its subfolders) in one command, except folders matching `--fleet-exclude` and release-locked workspaces, — covering both `.github/agents/` (copilot-vscode) and `.claude/` infrastructures — with a git-commit snapshot before each apply and a `git diff` content audit after.

> *Source: `agentteams/fleet.py`*

---

## Command-line usage

The fleet runner is driven entirely from the CLI via the **`--fleet`** option (there is no separate executable):

```bash
# Dry-run preview — discovers workspaces and reports what WOULD change. No writes.
agentteams --fleet /path/to/parent --update --merge

# Apply — snapshot each git workspace, run the merge, then analyse the diff.
agentteams --fleet /path/to/parent --update --merge --yes

# Restrict to one infrastructure, or change the report location.
agentteams --fleet /path/to/parent --update --merge --yes --fleet-frameworks github
agentteams --fleet /path/to/parent --update --merge --yes --fleet-report /tmp/fleet-out

# Leave some folders alone (repeatable; matches the relative path or the folder name).
agentteams --fleet /path/to/parent --update --merge --yes --fleet-exclude 'agentteams*'
```

`--fleet` **requires** `--update` and `--merge`. The default (without `--yes`) is a **dry-run preview**; pass `--yes` to apply. See the [CLI Reference → Fleet Update](../cli-reference.md#fleet-update-multi-workspace) for the option table and the full exclusivity rules.

### What one run does, per discovered workspace

1. **Discover** — find directories containing `.github/agents/` and/or `.claude/`, pruning `node_modules`, `.git`, `.agentteams-backups`, `__pycache__`, `.venv`, `venv`, `.goose`, `tmp`, `.worktrees`, and `archive`, and never recursing into `.github`/`.claude` internals. **Guards:** a folder matching a `--fleet-exclude` glob ([`_fleet_locks.excluded_by`](#guards)) is not descended into and gets a `SKIP` row with target `(excluded)`. A workspace whose repository release-locks agentteams in `toolchain.lock` gets a `SKIP` row with target `(release-locked)`, before the snapshot and any write, unless a `--fleet-ignore-locks` glob matches its locked repository (see [Guards](#guards)).
2. **Snapshot (to a ref)** — before applying, record the workspace's agent-infra state as a commit (`chore(fleet): pre-update snapshot`) under `refs/agentteams/fleet-snapshots/<UTC time>-<workspace hash>` (or stay at `HEAD` when already clean). It is built in a temporary index: the checked-out branch, `HEAD`, the index and the working tree are never changed, and no commit hook runs (`update-ref` still fires a `reference-transaction` hook if one is installed). Untracked agent files are captured (ignored ones are not). Because no pre-commit secret scanner sees a ref, a workspace whose changed agent files hold a known-format credential (a typed `agentteams.scan` rule, or `_fleet_snapshot._EXTRA_CREDENTIAL_FORMATS`: any `-----BEGIN … PRIVATE KEY-----` header, Anthropic, OpenAI, Google, GitLab, Hugging Face, npm, PyPI, Stripe restricted and AWS temporary keys) gets no snapshot, while an entropy- or keyword-only finding is a `[WARN]` (file and line) and the snapshot is recorded (`_fleet_snapshot.credential_findings`; the warning reaches the report rows and raises them to `REVIEW`; a binary or over-1 MB file gets a "not scanned" note), and a dirty workspace with no snapshot is SKIPped (never updated over uncommitted edits it could not snapshot). This is the recoverable rollback point and the diff base. The refs stay local, but they survive `gc` and `clone --mirror` / `push --mirror` copy them; list them with `git for-each-ref refs/agentteams/fleet-snapshots/` and delete one with `git update-ref -d <ref>`. Non-git workspaces fall back to the automatic `<output_dir>/.agentteams-backups/<ts>/` snapshot.
3. **Update in-process** — re-enter the standard update path per target (`--update --merge` for `.github/agents/` and native `.claude/agents/`, `.goose/recipes/` and `.codex/agents/` teams, each with `--project <workspace>` so the project scan runs; `--bridge-merge` for bridge consumers). A bridge refreshes from the source framework its entry file records inside the `AGENTTEAMS-BRIDGE` fence ("Use source framework `goose` …": `.goose/recipes`; `claude`: `.claude/agents`; otherwise `.github/agents`). A recorded source fleet can't use is a `SKIP`, never a re-bridge from `.github/agents`. No subprocess is spawned, so a successful merge is never misreported because of an interpreter/exit-code quirk, and a failure in one target is isolated.
4. **Diff analysis** — after applying, the snapshot is diffed tree to tree against the agent paths as they are now (so a file untracked before the update is not a deletion, and a file the update creates is an addition) and classified by the **authoritative content signals** — shrink Notices and deletions inside `USER-EDITABLE` regions — **not** the process exit code. A `USER-EDITABLE` region opens only at a real marker (a blockquote notice naming it, such as `## Project-Specific Notes`' `> ⚙️ **USER-EDITABLE**` or the orchestrator's project-rules notice; a heading naming it; or an explicit `BEGIN USER-EDITABLE` comment). It runs to the next real `<!-- AGENTTEAMS:BEGIN … -->` fence, an end marker, or the end of the file, so a user's own `## ` heading inside it stays covered. A fenced line is never user-editable, and prose that merely mentions the phrase (or quotes a fence marker) opens nothing. Per-workspace `.diff` files plus `report.json` and `summary.md` are written under `<DIR>/.agentteams-fleet/<run-id>/`.

### Per-target status

Each `(workspace, target)` row is one of:

| Status | Meaning |
|--------|---------|
| `OK` | Merge succeeded; only fenced/generated regeneration and intel churn. |
| `REVIEW` | A workspace rendered past its release lock by `--fleet-ignore-locks` (`target = "(lock-lifted)"`), or whose checked-out branch still carries residual legacy `chore(fleet): pre-update snapshot` commits (migrate off-branch with `--fleet DIR --fleet-migrate-snapshots --yes`). A shrink Notice or a `USER-EDITABLE`-region deletion was detected — inspect the saved diff before committing. Also a kept pre-fencing twin, a dropped twin that retired a rule, a duplicate section (`duplicates`: a heading present twice, including both copies inside fences; [`whole_body_migration`](whole-body-migration.md)), or a fence-twin acknowledgement that no earlier applied run has shown (see below). Twin and duplicate classes are matched at the start of the notice, so a quoted heading cannot reclassify one. |
| `FAIL` | The update exited non-zero, in a dry run too: it raised (`[fleet] exception: …`), a gate refused it (`[SEC-GATE/INTEL-FRESHNESS] blocked: …`, `[UPDATE-LOCK] refused: …`), its brief failed validation, or the merge errored (e.g. invalid/absent descriptor, bridge source missing); the detail shows that line. Or it refused a file to keep a user region it couldn't carry (#533). A refusal is `FAIL` in a dry run too, and its detail starts `USER REGION REFUSED (file not updated until fixed by hand):` and names the file: that file gets no template updates, tool and permission tightening included, until its region is fixed. |
| `SKIP` | An excluded folder (`target = "(excluded)"`), a release-locked workspace (`"(release-locked)"`) or a linked worktree (`"(linked-worktree)"`); see [Guards](#guards). Ambiguous `.claude/` (no bridge signal and no resolvable descriptor), left for manual review. Also a bridge whose recorded source framework fleet can't bridge from: an unknown framework, a missing source directory, an unreadable entry file, or a source equal to the bridge's own framework. Also used for an interop-projected `.codex/agents` team (`origin: "interop"` marker): the row's `detail` carries the refresh command (`agentteams --interop-from <source> --framework codex --output . --overwrite`), which fleet never runs. |
| `WOULD-UPDATE` | Dry-run preview only. |

> **Note on the `target` field when parsing `report.json`:** updated rows use one of `target = "github"`, `"claude-direct"`, `"claude-bridge"`, `"goose-direct"`, `"goose-bridge"`, or `"codex-direct"` (a native `.codex/agents` team, `--update --merge --framework codex`, `all` only). Guard rows carry `target = "(excluded)"`, `"(release-locked)"`, `"(parent-skipped)"` or `"(linked-worktree)"` and never another row for the same workspace. A `SKIP` row for an ambiguous `.claude/` carries `target = "claude"` (it could not be classified); an interop-projected Codex team's `SKIP` row carries `target = "codex"`. Filter for these explicitly so manual-review rows are not dropped.

### Guards

`agentteams/_fleet_locks.py` (integrity-pinned) holds the guards, added after the 2026-11-09 weekly run re-rendered release-locked
repositories with a different build and rolled their teams back:

- **`read_release_lock(ws, parent)`** searches for `toolchain.lock` from the workspace upward to its git toplevel,
  wherever the fleet parent is, so `--fleet <repo>/Projects` still sees `<repo>/toolchain.lock`. Only for a
  workspace outside git does the search stop at the fleet parent. The nearest lock with an
  `agentteams=<repo>@<commit>` or `agentteams.tag=<tag>` line decides; a lock without one (a sub-tool's) is passed
  over. A submodule or nested repository is its own toplevel and does not inherit its superproject's lock. It returns `{"tag", "commit", "lock"}` or `None`;
  a lock that cannot be trusted (unreadable, unparsable, or a `toolchain.lock` path that is not a regular file) counts as a lock, so in doubt the workspace is skipped. Only a `.git` directory or a `gitdir:` file marks a toplevel, so an empty planted `.git` file cannot cut the search short. A lock that matches the running
  build still counts: the repository's own pin process (validate, gates, lock bump) is what moves it.
- **`excluded_by(rel, patterns)`** returns the first `--fleet-exclude` glob matching the folder's path relative to
  the parent, or its name.

`--fleet-ignore-locks GLOB` (repeatable; `'*'` for all; **`lock_ignored`**) renders a locked workspace anyway when
`GLOB` matches the folder holding its lock, i.e. the locked repository (by path relative to the parent, or by
name), never the workspace's own name. Each lifted workspace also gets a `REVIEW` row with target `(lock-lifted)` (pattern and lock path), so it is never auto-committed, and the constitutional gate asks the operator before any command carrying the flag runs, so one deliberate exception does not lift every lock in the run.

`--fleet-skip-parent` leaves the fleet parent's own workspace alone (`target = "(parent-skipped)"`); `--fleet-exclude`
never matches the parent, so this is the only way to keep a parent that is itself a workspace, such as a non-git
folder of repositories with no snapshot rollback, out of a single-root run.

`report.json` rows for these carry `target = "(excluded)"` or `"(release-locked)"`, alongside the existing
`"(linked-worktree)"` rows.

### Fence-twin acknowledgements are reviewed once

A row in a team's `references/fence-twin-acks.csv` ([`fence_twin_acks`](fence-twin-acks.md)) turns a kept
twin's REVIEW into a `twin kept (acknowledged)` notice. Nothing ties the row to the operator, so fleet
(`agentteams/_fleet_twin_acks.py`, integrity-pinned) keeps it a REVIEW reason until an applied run has shown
it. Each applied run writes the acknowledged-twin notices it showed, per workspace and target, to
`<run dir>/fence-twin-acks-seen.json` beside `report.json`. The next applied run reads the record of the
latest earlier run directory that has one. A notice missing from it (a new row, a changed reason or digest,
a row removed and restored) is listed in the target's `twins_ack_unreviewed` and makes the row `REVIEW`:
"fence-twin acknowledgement new or changed since the last fleet run (N) — needs operator review".

The key is the sha256 of the whole notice line, so only an identical acknowledgement counts as seen.
A new agentteams release that rewords a kept-twin reason re-flags those acknowledgements once (safe).
It fails safe: a missing, unreadable or malformed record, or a `--fleet-report` directory with no
earlier run, flags every acknowledgement. So does a record that is, or sits in, a symlink, one whose
location git cannot check, or one inside a git work tree: when the fleet parent is itself a repository, its agents could plant a record in the
default report dir, so pass `--fleet-report` outside every repository. A target with unflagged
acknowledgements is recorded only when its row is `REVIEW` with no fence imbalance and that reason in
its detail. A `FAIL`, a fence-imbalance `REVIEW` or a target that did not run keeps its old record, so a
flag that was not shown is shown next time. Dry runs neither read nor write the record.

**What it does not prove.** The record means "fleet showed this to the operator", not "the operator
approved it": the flag is shown once, and an operator who rejects the acknowledgement deletes the row.
An agent that can run `agentteams --fleet --yes` itself, or write the operator's fleet output directory,
can still clear the flag; tying a row to the operator would take an operator signature. A non-git
workspace is not classified at all, so neither this check nor the kept-twin one applies there.

### Safety guarantees

Fleet mode is **non-destructive by construction**: it is merge-only, and `--overwrite`, `--prune`, `--migrate`, `--bridge-refresh`, `--shrink-policy=allow`, and every single-target flag (`--description`, `--project`, `--output`, `--self`, …) are rejected — see the [full exclusivity list](../cli-reference.md#explicitly-excluded-option-pairs). `.claude/` is only ever **bridge-merged**, never bridge-refreshed. Descriptor resolution prefers `.agentteams/brief.json` over the thin `_build-description.json` stub; a brief with no `selected_archetypes` takes the stub's roster when it is loaded ([`descriptor_union`](descriptor-union.md), IM item 12). The exit code is `1` only when a target genuinely `FAIL`ed; a `REVIEW` exits `0` with a warning so the report can be inspected.

---

## Classes

### `TargetResult`

> *Source: `agentteams/fleet.py`*

Outcome of updating one target (`"github"`, `"claude-direct"`, `"claude-bridge"`, `"goose-direct"`, or `"goose-bridge"`) within a workspace.

**Attributes:**

- `workspace` (`str`) — Absolute path of the workspace.
- `target` (`str`) — Which infrastructure was updated.
- `status` (`str`) — `OK` | `REVIEW` | `FAIL` | `SKIP` | `WOULD-UPDATE`.
- `detail` (`str`) — Human-readable explanation (e.g. the first error, or the review reason).
- `descriptor` (`str`) — The descriptor file used.
- `files_changed`, `added_lines`, `removed_lines` (`int`) — Diff magnitude vs the snapshot.
- `shrink_notices` (`list[str]`) — Shrink-guard Notices emitted during the merge.
- `user_editable_deletions` (`list[str]`) — Deleted lines that fell inside a `USER-EDITABLE` region (the real content-loss signal).
- `shrink_grant_warnings` (`list[str]`) — The run's `WARNING: --shrink-allow` lines: a grant skipped as unappliable, refused for want of a backup dir, or one that released nothing. Recorded on every path, dry runs included. `summary.md` counts them per target and adds a **Shrink grants** section: skipped or refused grants per target, and grants that released nothing on *any* target that announced them (an exported `AGENTTEAMS_SHRINK_ALLOW` is read by every target, so a grant meant for one workspace is not reported as unused because the others ignored it). A skipped entry is echoed as typed, so whatever is in `AGENTTEAMS_SHRINK_ALLOW` lands in the report as well as on stderr: keep only grant entries in it.
- `shrink_grants_active` (`list[str]`) — Grant entries the run announced as active (the input to that cross-target check).
- `rc` (`int | None`) — Raw return code of the in-process update (diagnostic only — status is derived from content, not this).

### `WorkspaceResult`

> *Source: `agentteams/fleet.py`*

Aggregate result for one workspace.

**Attributes:**

- `path` (`str`) — Absolute path of the workspace.
- `is_git` (`bool`) — Whether the workspace is a git repository.
- `snapshot_ref` (`str | None`) — The snapshot commit (kept under `refs/agentteams/fleet-snapshots/`) or `HEAD`, used as the diff base and rollback point.
- `snapshot_committed` (`bool`) — `True` if a snapshot commit was recorded (workspace was dirty), `False` if `HEAD` was already clean. No commit is ever made on the checked-out branch.
- `diff_file` (`str | None`) — Path to the persisted per-workspace `.diff`.
- `targets` (`list[TargetResult]`) — One entry per updated target.

---

## Functions

### `discover_workspaces(parent, frameworks="both", *, skipped_worktrees=None, exclude=(), excluded=None)`

> *Source: `agentteams/fleet.py`*

Return the sorted list of workspace directories under `parent` (recursively) that contain `.github/agents/` and/or `.claude/` (and, for `goose`/`all`, a Goose-bridged workspace). `frameworks` (`"github"` | `"claude"` | `"goose"` | `"both"` | `"all"`) filters which infrastructure qualifies a directory: `"both"` is the legacy default (copilot + claude only); `"all"` adds Goose and Codex. A Codex team qualifies only with a regular, non-symlink `.codex/agents/references/build-log.json` marker, native or `origin: "interop"`. Prunes `node_modules`, `.git`, `.agentteams-backups`, `__pycache__`, `.venv`, `venv`, `.goose`, `.codex`, `tmp`, `.worktrees`, `archive`, and the fleet's own `.agentteams-fleet` output/backup tree, never recurses into `.github`/`.claude` internals, and skips git linked worktrees (and submodules) — their agent infra is covered via the main working tree. If `skipped_worktrees` (a keyword-only `list[Path]`) is passed, each excluded linked worktree that carries agent infra is appended to it so the caller can surface the exclusion as a visible report row. A folder below `parent` matching an `exclude` glob is neither a workspace nor descended into; when `excluded` is a list, `(folder, pattern)` is appended for a visible SKIP row. `parent` itself is never excluded. A bare-string `exclude` raises `TypeError`.

**Returns:** `list[Path]`

### `run_fleet(args, parser)`

> *Source: `agentteams/fleet.py`*

Entry point dispatched from `build_team.main()` when `--fleet` is set. Discovers workspaces, snapshots and updates each target in-process, classifies the resulting diff, writes the report under `<DIR>/.agentteams-fleet/<run-id>/`, and returns an exit code (`1` if any target `FAIL`ed, else `0`).

**Parameters:**

- `args` (`argparse.Namespace`) — Parsed CLI arguments (reads `fleet`, `fleet_frameworks`, `fleet_report`, `fleet_exclude`, `fleet_skip_parent`, `fleet_ignore_locks`, `yes`, `dry_run`, `shrink_policy`, `fleet_allow_no_verify`).
- `parser` (`argparse.ArgumentParser`) — The CLI parser (reserved for error reporting).

**Returns:** `int` — Process exit code.

---

## Rollback

The pre-update snapshot is the recoverable point. To undo a workspace's update, put the agent paths back as they
were and remove the files the update added (the workspace's `.diff` in the report lists them as `new file`):

```bash
git -C /path/to/workspace restore --source=<snapshot_ref> --worktree -- .github/agents .claude   # the agent paths
```

Name only paths that exist in the snapshot (`restore` stops on a pathspec it doesn't have). This touches only the agent paths and leaves the branch, the index and any other work alone. Never use
`reset --hard`: it would also discard unrelated uncommitted work in that checkout.

Non-git workspaces restore from their `<output_dir>/.agentteams-backups/<ts>/` snapshot (see [`emit.restore_backup`](emit.md)).

---

## See also

- [`update_report`](update-report.md) — the durable per-run record each in-process `--update` target leaves.
- [`drift`](drift.md) — the template-to-instance drift detection the per-target updates rely on.
- [Cross-Repository Coordination Guide](../cross-repository-coordination-guide.md) — coordinating agent-infrastructure changes across many workspaces.
- [Update Lifecycle Guide](../update-lifecycle-guide.md) — where a fleet run sits in the broader update lifecycle.
