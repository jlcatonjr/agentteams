# `handoff_sidecar`

`references/runtime-handoffs.json`, the file that keeps a team's typed handoffs (target, label, prompt, `send`) when its agent files cannot.

> *Source: `agentteams/handoff_sidecar.py`. The `--update` deletion is in `agentteams/cli/retire_handoff_sidecar.py`.*

## Who gets it

| `handoff_delivery_mode()` | Frameworks | Where typed handoffs go |
|---|---|---|
| `native` | `copilot-vscode`, `goose`, `codex` | In the agent files |
| `manifest` | `agents-md`, `grok`, `wasm` | `references/runtime-handoffs.json` |
| `none` | `claude`, `copilot-cli`, `antigravity` | Nowhere |

Native generation writes `<agents dir>/references/runtime-handoffs.json`. Interop and pinned sync write, and interop reads, `<agents dir>/../references/runtime-handoffs.json`.

## What `--update` does with an old copy

For a `none` framework, `--update` deletes `<agents dir>/references/runtime-handoffs.json` only when all of these hold:

- the previous build log is this framework's and records the file, and the content still has the recorded hash;
- the file itself names this framework;
- it is a plain file, opened without following a link, and none of the folders from `references/` up to the one that holds the agents dir (`.claude/`, say) is a symlink. Folders above that are not checked, and a link in `--output` is followed, because `--output` is resolved before any check;
- no frozen surface owns it;
- no other installed surface writes or reads the same path;
- the backup made by this same run holds a separate, byte-identical copy, which is read back and compared before the deletion.

With `--no-backup` the file is therefore always kept. The build log of that run no longer records it, so later updates keep it too; delete it by hand. Any other file is kept, with a notice that gives the reason. `--dry-run` only reports. A copy that interop wrote beside the agents dir is never deleted.

## What interop loses

A `none` source with no sidecar has no typed handoffs to export. The `@agent` mentions in its text are kept as text, but nothing is wired from them, because they carry no label, prompt or `send` flag. The build log records the roster, not the edges. An existing sidecar is still read. To get a wired target, generate it from the brief or start from a `copilot-vscode`, `goose` or `codex` team.

## Public functions

### `delivery_mode(framework)`

The framework's delivery mode, or `""` for an id with no adapter.

### `refresh_paths(adapter)`

`{"references/runtime-handoffs.json"}` for a `manifest` adapter, else an empty set. `--update` and `--check` treat it as a live file.

### `interop_sidecar(agents_dir)`

The path interop uses: `<agents_dir>/../references/runtime-handoffs.json`.

### `read_interop_sidecar(agents_dir)`

`{slug: handoffs}` in CAI shape; empty when the file is absent or unusable.

### `merge_sidecar_handoffs(agents, agents_dir)`

Adds the sidecar's handoffs to exported agents that have none inline.

### `write_interop_sidecar(target_dir, framework, entries, *, dry_run, overwrite)`

Writes the sidecar of a `manifest` target and returns `(path, written)`.

### `align_undelivered(native_agents, cai, target_dir)`

Keeps handoffs out of pinned sync's "is this agent file unchanged" check for a `none` target, so its files are not re-rendered for something they never hold.

### `keep_undelivered(native_cai, baseline, framework, agents_dir)`

In pinned sync, an absent sidecar is not read as "the team deleted its handoffs". Without it, a `claude` pin would empty the hub's handoffs.

### `source_loss_notices(cai, source_dir)`, `target_loss_notices(cai, framework, target_dir)`, `convert_loss_notices(source_dir, agent_count, target_framework)`

The `[HANDOFFS]` notices for a source that gave no typed handoffs, a target that cannot hold them, and a conversion that comes out flat.

### `other_surface_using(path, project_root, agents_dir)`

The id of another installed surface that writes or reads the sidecar at `path`, or `None`.
