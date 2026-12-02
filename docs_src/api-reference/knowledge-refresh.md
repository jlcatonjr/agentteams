# `knowledge_refresh` — Agent Knowledge Kept Current

> *Source: `agentteams/knowledge_refresh.py`, `agentteams/frameworks/_knowledge_hook_emit.py`*

Checks a project's agent files for knowledge that has gone stale, at the moments it goes stale:
commit, push, merge and the close of a work session. The CLI surface is
[`--knowledge-refresh`](../cli-reference.md#-knowledge-refresh).

The check is stateless: every run recomputes from the agent files on disk and from git.

## What an agent is shown

Findings are derived from agent files, which are read content. So the output carries only a fixed
finding code, the agent file's own path and a line number. A cited path or an `@slug` is never
printed. The one exception is the path git itself reports as deleted or renamed. Every printed path
must pass `reportable()`.

## `knowledge_refresh`

### `refresh(root, event="manual", *, apply=False, push_input="", remote="", today=None, open_row_days=30, budget=10.0) -> KnowledgeReport`

Check a project for one event. `commit`, `push` and `merge` report only `CITES_CHANGED_PATH`;
`session-end` and `manual` run every check. With `apply` (ignored for `commit` and `push`) the team
topology graph is regenerated from the agent files on disk, written only when it differs. The
regeneration is refused, with a note, when the agents directory, its `references/`, a graph file or
an agent file is a symlink, or an agent file is over 1 MiB.

**Raises:** `ValueError` for an event not in `EVENTS`.

### `changed_paths(root, event, *, push_input="", remote="") -> dict[str, str]`

The paths the event deletes or renames, from git's diff: the index for `commit`, the pushed ranges
for `push`, `ORIG_HEAD..HEAD` for `merge`, and uncommitted changes against `HEAD` otherwise.

### `broken_refs(root, *, kinds=("inline", "md_link")) -> list[Finding]`

`BROKEN_REF` findings for every agent file under `root`, tracked by git or not. Used by
`stale_detector.detect_inline_refs`.

### `reportable(path) -> str`

The path when it is safe to print to an agent, else `<path withheld sha256:…>`. Safe means only
`[A-Za-z0-9._/-]`, no leading `/` or `-`, no `..` segment, segments of at most 64 characters, 160
characters in all, and no override phrase from the scanner's Rule S-5 lists.

### Output and the Stop decision

`render_text`, `render_json` and `stop_decision` live in [`knowledge_report`](knowledge-report.md) and are
still reachable from this module.

### `main(argv=None) -> int`

`python -m agentteams.knowledge_refresh`, the command the hooks run. Returns 0, or 3 for a
strict-mode refusal. An internal error prints one line and returns 0.

### `Finding` and `KnowledgeReport`

`Finding` has `code`, `file`, `line`, `region` (`template`, `learned`, `project`, `unfenced` or empty), `detail`,
`tracked`, `key` and the property `fixable` (a `CITES_CHANGED_PATH` or `BROKEN_REF` finding in a
`learned` or `project` region, that is, the learned block or Project-Specific Notes). `KnowledgeReport` has `event`, `findings`, `updated`, `notes`,
`strict` and `exit_code()`.

## Related modules

- [`knowledge_refs`](knowledge-refs.md) — the paths an agent file cites, and who owns each line.
- [`knowledge_hooks`](knowledge-hooks.md) — the git hook blocks that run the refresh.
- [`knowledge_report`](knowledge-report.md) — how a report is shown, and what a Stop hook asks.
- [`knowledge_session`](knowledge-session.md) — an agent CLI with the check before and after.
- `mcp_servers.knowledge` — the `knowledge_report` tool of `--serve-mcp knowledge`.

## `frameworks._knowledge_hook_emit`

### `knowledge_hook_files(manifest) -> list[tuple[str, str]]`

The Stop-hook launcher and its settings example for a Claude team. The example's command carries the
launcher's SHA-256 and is inert until an operator merges it. The launcher runs the package in
isolated mode (`-I`) from outside the project and refuses an interpreter inside the project, so
nothing in the working tree can be imported by it.

### `optional_hook_files(manifest) -> list[tuple[str, str]]`

Every optional hook pair a Claude team gets besides the work-summary hook: the gate firing counter
and the knowledge-refresh Stop hook. One call for the Claude adapter.

### `session_hook_files(framework_id, manifest) -> list[tuple[str, str]]`

The session-hook kit for a framework other than Claude, emitted beside the agents in
`references/knowledge-hooks/`: the launcher and one example. `copilot-vscode` and `copilot-cli` get
`copilot-hooks.example.json` (`sessionStart`, `sessionEnd`); `codex` gets `codex-hooks.example.json` (`Stop`).
Every other framework gets nothing. Called once from `FrameworkAdapter.extra_output_files`.

### The launcher

One script serves every framework, in three modes chosen by its first argument: `stop` (default; relays a
block decision), `session-end` (refresh with the graph update; report on stderr; never blocks) and
`session-start` (report only). It takes the project root from its own location (the nearest ancestor
holding `.git`); `CLAUDE_PROJECT_DIR`, a `cwd` in the hook payload and the working directory are only
cross-checked against it. "Inside the project" is measured against the outermost ancestor holding `.git`, so
an interpreter or package anywhere in it is refused. When more than one `.git` lies above the launcher it refuses outright (a `.git` planted beside it would otherwise redirect git; a project nested in another repository is not supported). A symlinked launcher is refused. The digest
to compare an example against is `agentteams --knowledge-hook-digest`.

## Limits

- A squash merge is seen at the commit that follows; a merge made on the hosting service at the next
  local pull.
- A missing path is judged only when its first path segment exists in the project.
- The Copilot and Codex examples follow the vendors' published formats and were not run against a live CLI.
- Goose and Grok have no session-close event; their substitute is the `knowledge_report` MCP tool.
- The launcher and its emitter are not yet pinned in the integrity manifest.
