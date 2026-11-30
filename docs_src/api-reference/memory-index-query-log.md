# `memory_index_query_log` — AgentTeamsModule

An opt-in, local log of real `--query-index` calls, kept so the retrieval experiment can be rerun on them.

> *Source: `agentteams/memory_index_query_log.py`*

---

**Why it exists.** The memory index's retrieval was measured on a synthetic set of queries. The way to
check it against real use is to record the queries agents actually ask for a few weeks, then rerun the
experiment on them. This module does the recording.

**It is off by default.** A team switches it on in its brief:

```json
{ "memory_index_query_log": true }
```

Only the boolean `true` switches it on. Rebuild or update the team, or pass the brief with
`--description`, so that `--query-index` sees the key.

**What is recorded.** One JSON line per `--query-index` call, appended to
`.agentteams-local/memory-index-queries.jsonl` at the project root:

```json
{"time": "2026-11-28T12:00:00+00:00", "query": "where is the merge gate", "k": 5, "strategy": "lexical", "hits": 2, "paths": ["docs_src/a.md", "references/b.md"]}
```

- `query` is the text as asked, cut to 500 characters. `paths` are the results in rank order.
- Snippets and scores are not recorded.
- A query the secret scanner rates high, such as one holding a token or an access key, is not written:
  its entry has `"query": null` and `"redacted": true`, and keeps the counts and paths. Only findings
  rated high are redacted; a query with, say, a password in plain words is written as asked.
- Text that is not plain ASCII is written as JSON escapes.

**It is never committed.** Queries can hold words a team would not publish. So the folder
`.agentteams-local/` is created with its own `.gitignore` of `*`, and git ignores everything in it in
any repository, whatever that repository's own ignore rules say. When the folder already has a
`.gitignore` that is not a regular file with a `*` line, that has any `!` line (which would
un-ignore the log), or that is larger than 65,536 bytes (too large to check whole), nothing is logged. Only `git add -f` gets past this: once the log has been
force-added, git tracks its later lines too.

**It never gets in the way.** A failure to log prints one line on stderr and leaves the query's result
and exit status as they were. Logging stops, with that one line, once the log reaches 5,000,000 bytes.
The folder and the log are never written through a symbolic link.

**To stop.** Set the key to `false` or remove it. To discard what was recorded, delete
`.agentteams-local/memory-index-queries.jsonl`.

## Key surface

### enabled(manifest)

Whether the manifest's `memory_index_query_log` is the boolean `True`.

### record(root, query, *, k, strategy, hits, now)

Appends one line and returns the log file. Raises `OSError` when the folder or the log is a symbolic
link or not the right kind of file, when the folder's `.gitignore` has no `*` line, has a `!` line or
is over 65,536 bytes, when the log has reached `MAX_LOG_BYTES`, or when it cannot be written.

### maybe_record(manifest, root, query, *, k, strategy, hits)

Calls `record` when the team asked for it, and turns a failure into one line on stderr. This is what
`--query-index` calls.

### log_path(root)

Where the log is for a project.

### Constants

`BRIEF_KEY`, `LOG_DIR_NAME`, `LOG_NAME`, `MAX_LOG_BYTES`, `MAX_QUERY_CHARS`.
