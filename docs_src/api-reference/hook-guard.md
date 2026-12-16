# `hook_guard` — AgentTeamsModule

Thin fail-closed constitutional guard shim for Google Antigravity `PreToolUse` / `PostToolUse` hooks (`R1`).

> *Source: `agentteams/hook_guard.py`*

---

## Public API

### `evaluate_pre_tool_use(payload, *, workspace=None)`

Inspect a parsed Antigravity `PreToolUse` hook JSON payload and return `{"decision": "deny", "reason": "..."}` if the payload is malformed, invokes a destructive shell command (`rm -rf`, `git push --force`, `git reset --hard`, `git clean -f`), or targets a protected trust-root path (`.agentteams/`, `references/security-decisions.log.csv`, `references/enforcement-integrity.json`, hook directories). Returns `None` when allowed.

### `main(argv=None, *, stdin=None, stdout=None)`

CLI entrypoint for `python3 -m agentteams.hook_guard --event PreToolUse|PostToolUse [--workspace DIR]`. Reads Antigravity hook JSON from `stdin`, emits `{"decision": "deny", "reason": "..."}` on `stdout` with exit code `0` on any block or malformed `PreToolUse` input, and returns `0` cleanly on `PostToolUse`.
