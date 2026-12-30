---
type: plan
date: 2026-12-29
week: 2026-W53
topic: phase 4b keystore pairing generalized keystore cli and env hygiene advisory
state: closed
outcome: Implemented generalized agentteams/keystore.py, --key / --run-with-key CLI commands, opt-in shell-rc plaintext-key advisory in env_hygiene and --doctor, updated integrity manifest and landing index, verified with 72 passing tests, and opened PR on feat/keystore-phase4b.
supersedes:
---

# Phase 4B.1: Generalized OS Keystore, `--key` / `--run-with-key` CLI, and Opt-In Shell RC Advisory

- **Correlation ID:** `2026-W53-phase4b-keystore-pairing`
- **Upstream Handoff:** `20261229T192918Z-cc76c83e8532b` & `20261229T194139Z-1a06b59cef532` (`baseagent`, clarified (a)–(c), live-authorized by operator)
- **Branch:** `feat/keystore-phase4b`

## Design

Implement Follow-On 2 / Phase 4B.1 in `agentteams` (stdlib-only, zero new dependencies) while keeping `agentteams/collab_watch/keystore.py` 100% backward compatible:

1. **Generalized OS Keystore (`agentteams/keystore.py`):**
   - Service namespace `DEFAULT_SERVICE = "agentteams-api-keys"` (leaving `agentteams/collab_watch/keystore.py` at `SERVICE = "agentteams-collab-watch-reviewer"`).
   - Strict allowlisted provider-to-env-var map `PROVIDER_ENV_VARS`:
     - `xai` → `XAI_API_KEY`
     - `openrouter` → `OPENROUTER_API_KEY`
     - `openai` → `OPENAI_API_KEY`
     - `anthropic` → `ANTHROPIC_API_KEY`
     - `semanticscholar` → `SEMANTIC_SCHOLAR_API_KEY`
   - Condition-6 agent-session refusal via `agentteams.collab_watch.terminal.session_from` on every read/write/status/run operation; TTY-only enforcement via `check_operator_terminal` on write operations (`store`, `rotate`, `delete`).
   - Platform backends with executable custody checks (`agentteams.collab_watch.proc.check_executable`):
     - macOS (`darwin`): `/usr/bin/security` (`find-generic-password`, `add-generic-password -U ... -w` with terminal prompt, `delete-generic-password`).
     - Linux (`linux`): `secret-tool` (`lookup`, `search`, `store` via terminal/stdin, `clear`) resolved via safe fixed PATH (`/usr/bin:/bin`) or explicit absolute path.
   - `run_with_key(provider, cmd, *, verify_sha256=None, ...)`:
     - Injects ONLY the mapped `<ENV_VAR>` for `<provider>` via `build_env([], {env_var: key})` (scrubbing all unrelated secrets).
     - Enforces executable custody (`check_executable`) and optional `--verify-sha256 <hex>` against the target executable (or target script path when `cmd[0]` is a Python/shell interpreter), rejecting `-m`/`-c` when `--verify-sha256` is requested.
     - Sets `RLIMIT_CORE = (0, 0)` in child processes on POSIX so crashes cannot dump injected keys.
2. **CLI Commands (`agentteams/cli/keystore_commands.py`, wired in `agentteams/cli/entry.py` and `agentteams/cli/parser.py`):**
   - `agentteams --key {store,status,rotate,delete} <provider> [--service <svc>]`
   - `agentteams --run-with-key <provider> [--verify-sha256 <hex>] [--service <svc>] -- <cmd...>`
   - Fast-path dispatch in `agentteams/cli/entry.py` (like `--merge-pr`) so keystore operations do not load the full render pipeline and cleanly forward `<cmd...>` after `--`.
3. **Opt-In Plaintext-Key Advisory (`agentteams/env_hygiene.py`, `agentteams/doctor.py`):**
   - `audit_shell_rc_files(home=None, rc_files=None)` in `agentteams/env_hygiene.py`: strictly opt-in, uses `O_NOFOLLOW`, scans `~/.zshrc` and `~/.bashrc` for uncommented `export (XAI|OPENAI|ANTHROPIC|OPENROUTER|SEMANTIC_SCHOLAR)_API_KEY=` lines, emits `"low"`-severity advisory `ScanFinding`s (`plaintext-shell-api-key`) recommending `agentteams --key store <provider>`, never logs secret values, and never alters existing `.env` HALT rules.
   - Wired behind opt-in `--check-shell-rc` in `python -m agentteams.env_hygiene` and `agentteams --doctor --check-shell-rc`.

## Steps

1. Create feature worktree `feat/keystore-phase4b` from `origin/main` and record this plan + steps CSV.
2. Implement `agentteams/keystore.py` (Darwin `/usr/bin/security` + Linux `secret-tool`, Condition-6 refusal, TTY-only writes, `run_with_key` with env scrubbing, `RLIMIT_CORE=0`, and `--verify-sha256`).
3. Implement `agentteams/cli/keystore_commands.py` and wire `--key` / `--run-with-key` in `agentteams/cli/entry.py`, `agentteams/cli/parser.py`, and `agentteams/cli/app.py`.
4. Add opt-in `audit_shell_rc_files()` and `--check-shell-rc` advisory to `agentteams/env_hygiene.py` and `agentteams/doctor.py`.
5. Add unit tests (`tests/test_keystore.py`, extended `tests/test_env_hygiene.py`), run pytest, `plan_header --check`, `scan`, and API impact checks.
6. Commit on `feat/keystore-phase4b`, push branch, open PR, and send completion receipt on `2026-W53-phase4b-keystore-pairing` to `baseagent` and `researchteam`.

## Acceptance

- `python3 -m agentteams.plan_header --check plans/2026-W53/phase4b-keystore-pairing.plan.md` exits `0`.
- `pytest tests/test_keystore.py tests/test_env_hygiene.py tests/test_doctor.py` passes with 0 failures.
- `agentteams/collab_watch/keystore.py` remains 100% backward compatible and existing `collab_watch` tests pass.
- `agentteams --key` and `agentteams --run-with-key` refuse inside agent sessions (Condition-6), scrub unrelated env vars, and enforce `--verify-sha256` on target executables/scripts.
- `env_hygiene` shell-rc advisory is strictly opt-in, never prints secret values, and never alters `.env` HALT verdicts.
- Feature branch pushed, PR opened, and bus completion receipt enqueued to `baseagent` and `researchteam` on `2026-W53-phase4b-keystore-pairing`.
