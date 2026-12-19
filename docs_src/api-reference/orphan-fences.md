# `orphan_fences` — orphaned co-owner fences in the shared AGENTS.md

> *Source: `agentteams/orphan_fences.py`* (integrity-pinned)

Grok, Antigravity and Codex each keep one fenced block in a repo-root `AGENTS.md` another target owns
(`grok_runtime`, `antigravity_runtime`, `codex_write_policy`: `_agents_md_ownership.CO_OWNER_FENCE_IDS`). The
owner's re-render carries every such block over, so when the framework that wrote one is no longer rendered,
nothing refreshes or removes it. This module finds those blocks and removes them on request.

| Function | What |
|---|---|
| `rendered_frameworks(root) -> frozenset[str]` | Gathers the facts (the sync pin when it is a readable regular file, the `framework` of every registered framework's `references/build-log.json`, and which `FRAMEWORK_TRACE_PATHS` exist) and returns the pinned `rendered_from_evidence` verdict. Never raises. |
| `doctor_lines(root) -> list[str]` | The `--doctor` "Shared AGENTS.md" WARN naming the orphaned ids and the `--prune-orphan-fences` command (for `codex_write_policy`, a "remove by hand" hint instead); a WARN when the file or pin cannot be read; never a FAIL. |
| `run_prune_orphan_fences(project, fence_ids, *, dry_run=False) -> int` | `--prune-orphan-fences`. Returns `0` on success or nothing to do, `1` on a refusal (nothing written). |
| `read_agents_md(path) -> str` | The strict read: a regular, non-symlinked UTF-8 file, else `ValueError`. Shared with [`agents_md_order`](agents-md-order.md). |
| `backup_and_replace(root, path, old, new, *, reason) -> Path` | Backs the file up, confirms it still holds *old*, writes *new* atomically without following a link, and returns the backup directory. `ValueError` when any step fails. Shared with `agents_md_order`. |
| `PRUNE_FLAG` | `"--prune-orphan-fences"`. |

The text decisions live in the integrity-pinned `frameworks/_agents_md_ownership.py`:

- `orphaned_co_owner_fences(text, rendered_frameworks) -> list[str]` returns the co-owner fence ids present in
  *text* (a stray BEGIN or END half counts) whose framework (`FRAMEWORK_OWNED_FENCE_IDS`) is not in
  *rendered_frameworks*; sorted, deduplicated, read-only.
- `rendered_from_evidence(*, pin_frameworks, present_paths, manifest_frameworks) -> frozenset[str]` is the
  fail-closed rule: a framework is rendered when the pin or a build log names it, or any of its
  `FRAMEWORK_TRACE_PATHS` (agents dir or top-level dir: `.grok/agents`/`.grok`, `.agents/agents`/`.agents`,
  `.codex/agents`/`.codex`) exists. Traces count with or without a pin.
- `remove_co_owner_fence(text, fence_id, rendered_frameworks) -> str` is the only place that
  allows a removal. It removes the one fence, its line ending and at most one separating blank line (the one
  before it, else the one after). Raises `ValueError` for a non-co-owner id, a fence whose framework is in
  *rendered_frameworks*, any `HAND_REMOVAL_ONLY_FENCE_IDS` fence (`codex_write_policy`, always), a
  duplicated or unbalanced fence, a span holding another fence's marker, a fence inside a Markdown fenced code block (tracked CommonMark-style: same character, at least the opener's length), or a
  fence sharing a line with other text.

`run_prune_orphan_fences` reads `AGENTS.md` without following a link (`atomicio.read_regular_nofollow`, 4 MiB cap,
strict UTF-8), validates every id before editing, backs the file up with `backup.backup_output_dir` (reason
`prune-orphan-fences`), prints a unified diff, re-reads the file to confirm it did not change, and writes it with
`atomicio.replace_no_follow(..., mode=...)`, which sets the original permission bits on the temp file before the
rename.
