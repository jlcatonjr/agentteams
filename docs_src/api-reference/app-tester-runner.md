# `app_tester_runner` — AgentTeamsModule

Field-hardened, lazy-Playwright runtime harness for the opt-in `application-tester` archetype (`G1`–`G12`).

Keeps base `agentteams` installs strictly stdlib-only: `playwright.sync_api` is imported lazily inside execution helpers so installations without `agentteams[browser]` remain importable and fail closed (`capability_check.status = "BLOCKED"`, `verdict = "INCONCLUSIVE"`).

> *Source: `agentteams/app_tester_runner.py`*

---

## Functions

### `run_app_tester(cfg, *, mode="explore", output_dir=None, clearance_file=None, monitor_ledger_dir=None, server_correlation_path=None, strict_parity=False, vault_backend=None, env_resolver=None, force_blocked=False)`

> *Source: `agentteams/app_tester_runner.py`*

Execute a bounded `explore` or `monitor` application-tester run against `cfg` and write validated JSON/Markdown evidence artifacts (`capability_check.json`, `coverage.json`, `harness_parity.json`, `retention_audit.json`, `run_report.json`, `summary.md`, and masked screenshots under `steps/`).

**Args:**

- `cfg` (`dict[str, Any]`) — Application-tester configuration object (`base_url`, `idp_origins`, `api_origins`, `ignore_paths`, `min_data_calls`, `matrix`, `test_identities`, `privilege_markers`, `monitor_mode`).
- `mode` (`str`) — `"explore"` or `"monitor"`.
- `output_dir` (`Path | None`) — Optional run artifact directory (defaults to `outputs/app-tester/<run-id>/`).
- `clearance_file` (`Path | None`) — Authoritative clearance JSON required for `--mode monitor`.
- `monitor_ledger_dir` (`Path | None`) — Directory holding atomic `0o600` per-clearance `.jsonl` usage ledgers.
- `server_correlation_path` (`Path | None`) — Optional Tier-6 `server_correlation.json` path (`G9`).
- `strict_parity` (`bool`) — Fail closed with `HARNESS_PARITY_MISMATCH` if the harness working tree is dirty or mismatched.
- `vault_backend` (`Callable[[str, str], str] | None`) — Optional callable `(service, account) -> base32_secret` overriding the default OS keychain lookup.
- `env_resolver` (`Callable[..., list[Any]] | None`) — Optional socket resolver for Rule S-8 environment address-family probing (`G6`).
- `force_blocked` (`bool`) — Force `BLOCKED` / `INCONCLUSIVE` preflight behavior without invoking Playwright.

**Returns:** `dict[str, Any]` — Summary dictionary containing `run_id`, `output_dir`, `verdict`, `capability_check`, `coverage`, and `run_report`.

---

### `build_harness_parity(cfg, *, strict_parity=False)`

> *Source: `agentteams/app_tester_runner.py`*

Compute the `harness_parity.json` contract payload comparing the live runner SHA-256 and git SHA against any pinned `expected_harness_git_sha` and `manifest_path`.

**Args:**

- `cfg` (`dict[str, Any]`) — Configuration object (optional `target_repo_dir`, `manifest_path`, `expected_harness_git_sha`).
- `strict_parity` (`bool`) — Escalate a dirty harness repository from `UNPINNED_WARNING` to `PARITY_MISMATCH`.

**Returns:** `dict[str, Any]`

---

### `build_retention_audit(*, retention_days=30, output_dir=None, mode="dry-run")`

> *Source: `agentteams/app_tester_runner.py`*

Emit a CH-19 `retention_audit.json` payload confined to `outputs/app-tester/`.

**Args:**

- `retention_days` (`int`) — Retention window in days (minimum `1`).
- `output_dir` (`Path | None`) — Optional run directory whose screenshots are audited.
- `mode` (`str`) — `"dry-run"` or `"prune"`.

**Returns:** `dict[str, Any]`

---

### `monitor_exit_code(verdict)`

> *Source: `agentteams/app_tester_runner.py`*

Map a `G10` monitor verdict to process exit code: `0` for `"PASS"`, `1` for `"PASS_WITH_NOTES"`, and `2` for `"FAIL"` or `"INCONCLUSIVE"`.

**Args:**

- `verdict` (`str`) — Run verdict from [`compute_verdict()`](index.md).

**Returns:** `int`

---

### `main(argv=None)`

> *Source: `agentteams/app_tester_runner.py`*

CLI entry point for `python -m agentteams.app_tester_runner` supporting `--mode explore|monitor`, `--config`, `--output-dir`, `--clearance-file`, `--monitor-ledger-dir`, `--server-correlation`, `--strict-parity`, `--interval-s` (`>= 10`), and `--json`.

**Args:**

- `argv` (`list[str] | None`) — Optional CLI argument vector.

**Returns:** `int`
