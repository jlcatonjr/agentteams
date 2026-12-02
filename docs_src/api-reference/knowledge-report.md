# `knowledge_report` — Showing a Knowledge-Refresh Report

> *Source: `agentteams/knowledge_report.py`*

Turns a [`knowledge_refresh`](knowledge-refresh.md) report into the lines a git hook prints, the `--json`
document, and the one decision a `Stop` hook may make. Carved out of `knowledge_refresh` to keep that module
under the line ceiling; the names are still reachable from `knowledge_refresh`.

Everything here reaches an agent, so it prints only a finding code, the agent file's own path (through
`knowledge_refresh.reportable`), a line number and a fixed-vocabulary detail.

## API

### `render_text(report, *, max_lines=50) -> str`

The lines a git hook prints. Agent-fixable locations come first; findings in template text are one count
per code.

### `render_json(report) -> str`

The `--json` document: `event`, `findings` (at most 500), `findings_total`, `updated`, `notes`, `strict`,
`exit_code`.

### `stop_decision(report, root, *, stop_hook_active=False) -> str`

What a `Stop` hook should print: `""`, or a `{"decision": "block", "reason": …}` document listing at most 20
locations in 2 KB. It asks only when the set of fixable findings differs from the set it last asked about.
That digest is kept in `<XDG_STATE_HOME or ~/.local/state>/agentteams/knowledge/<project hash>/asked.json`
(`AGENTTEAMS_KNOWLEDGE_STATE_DIR` overrides the directory). If it cannot be written, the hook does not ask.

## Constants

`MAX_HOOK_LINES` (50), `MAX_STOP_FINDINGS` (20), `MAX_STOP_BYTES` (2048), `MAX_JSON_FINDINGS` (500).
