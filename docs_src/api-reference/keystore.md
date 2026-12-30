# `keystore`

> *Source: `agentteams/keystore.py`*

Generalized stdlib-only OS keystore for API keys (macOS Keychain via `/usr/bin/security` and Linux libsecret via
`secret-tool`), backing `agentteams --key` and `agentteams --run-with-key`. Leaves
`agentteams.collab_watch.keystore` (`SERVICE = "agentteams-collab-watch-reviewer"`) unchanged for backward
compatibility.

```
agentteams --key {store,status,rotate,delete} <provider> [--service <svc>]
agentteams --run-with-key <provider> [--verify-sha256 <hex>] [--service <svc>] -- <cmd...>
```

## Security invariants

- **Condition-6 agent-session refusal:** `check_key_access` refuses every read, status, write, and `run_with_key`
  call when `agentteams.collab_watch.terminal.session_from(os.environ)` detects an agent session.
- **Operator-terminal writes:** `store_key`, `rotate_key`, and `delete_key` additionally require an interactive TTY
  (`check_operator_terminal`) and pass secrets via `/usr/bin/security ... -w` or `secret-tool store` terminal prompts,
  never in `argv`.
- **Executable custody & core-dump protection:** backend tools and target executables pass
  `agentteams.collab_watch.proc.check_executable`, child environments are scrubbed via `build_env([], {env_var: key})`
  using `PROVIDER_ENV_VARS` only, and POSIX child processes set `RLIMIT_CORE = (0, 0)`.
- **Optional SHA-256 pinning:** `--verify-sha256 <hex>` verifies the target executable (or target script file when
  `cmd[0]` is a Python or shell interpreter, refusing `-m`/`-c`) before injecting the key.

## Public surface

### `check_key_access(platform=None, session=None)`

Refuse keystore access on unsupported platforms or inside an agent session (Condition 6), returning `"darwin"` or
`"linux"`.

### `store_key_argv(provider, *, service=DEFAULT_SERVICE, platform=None, security=SECURITY, secret_tool=None)`

Return the interactive command argv used to store *provider* without putting the secret in `argv`.

### `read_key(provider, *, service=DEFAULT_SERVICE, platform=None, session=None, run=None, security=SECURITY, secret_tool=None)`

Read *provider*'s key from the OS keystore without logging or printing the secret.

### `key_status(provider, *, service=DEFAULT_SERVICE, platform=None, session=None, run=None, security=SECURITY, secret_tool=None)`

Return `True` if *provider* has an item in the OS keystore without reading its secret value.

### `store_key(provider, *, service=DEFAULT_SERVICE, platform=None, session=None, isatty=None, interactive_run=None, security=SECURITY, secret_tool=None)`

Store or update *provider*'s key interactively from the operator's terminal.

### `rotate_key(provider, *, service=DEFAULT_SERVICE, platform=None, session=None, isatty=None, interactive_run=None, security=SECURITY, secret_tool=None)`

Rotate *provider*'s key interactively (overwrites the existing keystore item).

### `delete_key(provider, *, service=DEFAULT_SERVICE, platform=None, session=None, isatty=None, run=None, security=SECURITY, secret_tool=None)`

Delete *provider*'s key from the OS keystore (operator terminal only).

### `run_with_key(provider, cmd, *, verify_sha256=None, service=DEFAULT_SERVICE, platform=None, session=None, run=None, exec_run=None, security=SECURITY, secret_tool=None)`

Run *cmd* with only the allowlisted environment variable for *provider* (`PROVIDER_ENV_VARS`) injected into a
scrubbed child environment, optionally enforcing a 64-character hex SHA-256 pin on the target executable or script.
