# `operator_script_check`

Static checker for operator-run `bash` and `sh` scripts — both generated handoffs and hand-authored operator scripts — that enforces non-interactive execution and at-most-one upfront approval without executing the script.

> *Source: `agentteams/operator_script_check.py`*

## Command line

```
python -m agentteams.operator_script_check FILE_OR_DIR [FILE_OR_DIR ...]
```

Each `FILE_OR_DIR` may be a script file or a directory (directories expand recursively to sorted `*.sh` files). The same checker is exposed via `python -m agentteams.sandbox_handoff check PATH [PATH ...]`.

Exit codes:

- `0` — every checked script is clean, or every finding is explicitly marked `ALLOWED`.
- `1` — one or more unallowed findings were reported.
- `2` — arguments are missing, a path does not exist, a directory holds no `*.sh` scripts, or a file is not regular/readable UTF-8.

## Rules checked

| Rule | What it checks |
|---|---|
| `PROMPTS` | At most one interactive confirmation prompt in top-level script code (multiline shell function definition bodies are excluded). Recognizes `read` with `-p` or `< /dev/tty` (ignoring bare `read` such as `while IFS= read -r line` loops), `confirm`, `ask`, `ask_word`, `select` loops, and `git commit` lacking a non-interactive flag (`-m`, `--message`, `-F`, `--file`, `--no-edit`, `-C`, `--reuse-message`). An interactive `git commit` fails even when it is the only prompt. |
| `PAGER` | Requires `GIT_PAGER=cat`, `PAGER=cat`, `GH_PAGER=cat`, and `GH_PROMPT_DISABLED=1` to be effectively exported across the script, tracking later overwrites and `unset` calls. |
| `EDITOR` | Requires `GIT_EDITOR`, `EDITOR`, and `VISUAL` to be effectively exported with a value in `{"true", ":", "/usr/bin/true"}`. |
| `VIEWER` | Flags interactive pagers and editors (`less`, `more`, `most`, `nano`, `vi`, `vim`, `view`, `nvim`, `emacs`, `pico`, including path-qualified commands), `$EDITOR` / `$VISUAL` / `$PAGER` / `$GIT_PAGER` in command position, and `git -p` / `git --paginate`. Quoted prose, heredoc bodies, arithmetic expressions `(( ... ))`, `case` patterns, `gh pr view`, and `git log -p` are ignored. |

## Standalone export rule

Operator scripts should emit the non-interactive exports on a single standalone line immediately after `set -euo pipefail`:

```bash
export GIT_PAGER=cat PAGER=cat GH_PAGER=cat GIT_EDITOR=true EDITOR=true VISUAL=true GH_PROMPT_DISABLED=1
```

Avoid inline per-command overrides such as `GIT_EDITOR=true git ...`: an inline assignment does not export the setting across the script (failing `EDITOR`) and triggers `constitutional-gate.py`'s `_GIT_PROGRAM_ENV` (`git-alias-config`) check.

## Allow directives

To permit a specific exception explicitly and audibly, add a real shell comment with a non-empty reason:

```bash
# operator-script-check: allow VIEWER intentional inspection by operator
```

Comments inside quoted strings or heredoc bodies, as well as directives missing `<reason>`, are ignored. Matching findings are still printed as `ALLOWED` with their line number, rule, message, and reason (never silenced). For `VIEWER`, an inline comment allows only that line and a standalone comment on line `L` applies only to line `L + 1` (broken by blank lines); for `PROMPTS`, `PAGER`, and `EDITOR`, the directive applies to that rule across the script.

## Public surface

### `RULES`

Tuple `("PROMPTS", "PAGER", "EDITOR", "VIEWER")` naming the supported rule identifiers.

### `ScriptFinding`

Frozen dataclass representing one finding or `ALLOWED` record, with fields `rule: str`, `message: str`, `allowed_reason: str = ""`, and `line: int = 0` (`1` for script-wide export findings).

### `check_text(text, *, name="<script>")`

Scan raw shell script `text` against `PROMPTS`, `PAGER`, `EDITOR`, and `VIEWER`, returning `list[ScriptFinding]` (both unallowed findings and `ALLOWED` records). `name` is retained for diagnostic parity.

### `check_path(path)`

Read `path` (`Path | str`) as UTF-8 and return `check_text` findings.

### `main(argv=None)`

CLI entry point accepting `argv` (defaults to `sys.argv[1:]`) and returning exit code `0`, `1`, or `2`.

See [`sandbox_handoff`](sandbox-handoff.md) for generated handoff scripts and [Operator Script Helpers](../cli-reference.md#operator-script-helpers) for CLI usage alongside other script helpers.
