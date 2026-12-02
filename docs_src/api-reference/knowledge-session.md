# `knowledge_session` — An Agent CLI with a Check on Each Side

> *Source: `agentteams/knowledge_session.py`*

The module behind [`--knowledge-session`](../cli-reference.md#-knowledge-session): the session-close
substitute for a framework that has no hook. It prints the [`knowledge_refresh`](knowledge-refresh.md)
report, runs the operator's command attached to the terminal, then runs the session-end check with the
topology-graph update and prints that report.

## API

### `run_session(...) -> int`

Runs one wrapped session and returns the command's exit code (127 when it cannot be started; 128 plus the
signal number when it is killed by a signal; 2 when the wrapper refuses to run; 1 when the project is not
a directory). **Raises:** `TypeError` when the command is not a string.

It refuses an empty command, a run inside an agent session (any variable in
`update_lock.INVOKER_ENV_MARKERS`), and a run without a terminal on standard input. The command is split
with `shlex.split` and started without a shell. An interrupt goes to the command; the closing check still
runs afterwards.

## Limits

The closing report is printed after the agent's session has ended, so it reaches the operator, not the
agent. To reach the agent while it works, use the `knowledge_report` tool of `--serve-mcp knowledge` or a
session hook.
