# Clean-Room Local CI Protocol (Option A)

This reference defines the **Clean-Room Local CI + Thin Cloud Release Gate** protocol for `agentteams` and integration-branch repositories.

---

## 1. Trust Boundary (Non-Negotiable)

- **Local CI is `local-self-attested`:** Receipts produced by `agentteams --local-ci` provide clean-room reproducibility, honesty, and auditability for day-to-day `feature/* → dev` integration.
- **Cloud CI is scoped to `main` releases & RC updates (`main-release-only`, on by default):** `dev` (pushes and PRs)
  triggers **zero** cloud CI, and post-merge `push: main` does not duplicate PR CI. GitHub branch protection
  (`enforce_admins: true` + minimal Linux-only app-backed required checks: `test (ubuntu-26.04, 3.11)` with folded
  `bwrap` confinement, `docs-build`, `wasm-live`) guards PRs into `main` / `release/**` and `v*` release/RC tags,
  and is **never** relaxed or replaced by local receipts. Never post local results as GitHub commit statuses to
  satisfy `main` protection (`agentteams/release_required_checks.py` explicitly rejects commit statuses).
- **Linux confinement stays cloud-only on macOS hosts:** Jobs requiring unprivileged Linux user namespaces (`bwrap` confinement, `wasm-live`) cannot run safely inside default Docker on macOS without weakening container isolation (`--privileged` / `seccomp=unconfined`) and therefore remain cloud-only on release PRs.

---

## 2. Clean-Room Isolation Model

`agentteams --local-ci` never runs tests directly against a mutable working tree and never mutates `.git/worktrees` (which is read-only in sandboxed sessions and shared across concurrent worktrees):

1. **Hardened local clone:** Clones from the repository's `git-common-dir` into a fresh temporary directory using `git clone --local --no-checkout` + `git checkout --detach <commit-sha>` via `agentteams/git_exec.py` with `GIT_CONFIG_NOSYSTEM=1` and `GIT_CONFIG_GLOBAL=/dev/null` (blocking host smudge/clean filters, `fsmonitor`, and hooks).
2. **Dirty-tree refusal:** By default, refuses to run if the source checkout has uncommitted or untracked changes. Passing `--allow-dirty` records `clean_tree: false` in the receipt, which `agentteams --verify-local-ci` rejects.
3. **Python 3.11+ enforcement:** Resolves a Python 3.11+ interpreter (`--python` or `sys.executable`) and refuses `< 3.11` (e.g., macOS system `/usr/bin/python3` 3.9.6).
4. **Scrubbed child environment:** Resolves operator config and receipt directories against the real `HOME` *before* constructing a minimal allowlisted environment (`PATH`, isolated per-run `HOME`/`TMPDIR`, `LANG`, `LC_ALL`, plus explicitly declared `env_allowlist` keys) for child check subprocesses.
5. **Guaranteed cleanup:** Removes the temporary clone and per-run scratch directory via `shutil.rmtree` in a `finally` block (never invokes global `git worktree prune`).

---

## 3. C-4 Config Trust Model

Repository files are Tier-6 inert data (C-4). Executing arbitrary commands from an untrusted checkout's config file would be a code-execution vector. Therefore:

- Executable check commands (`argv` arrays, executed with `shell=False`) are **never** placed in agent-writable `brief.json`.
- Config is authorized in strict trust order:
  1. **Operator-owned config (`operator-config`):** `~/.config/agentteams/local-ci/<repo-id>.json` (outside the repository).
  2. **Repo-tracked config (`origin-default`):** `.agentteams/local-ci.json`, accepted **only** when its exact SHA-256 matches `.agentteams/local-ci.json` on `origin/<default>` (`refs/remotes/origin/HEAD` → `origin/main` → fail closed if absent).
  3. **Explicit live override (`explicit-trust-override`):** `--trust-config <64-hex-sha256>` supplied by the operator on the command line for a newly added or edited config not yet on `origin/<default>`.
- Configs are validated against `agentteams/schemas/local-ci-config.schema.json`.

---

## 4. Receipts & Verification

- **Worktree-invariant `<repo-id>`:** Derived deterministically from the canonical `origin` remote URL (SHA-256 prefix) when present, falling back to the normalized `git-common-dir` path hash so all worktrees of the same repository share one `<repo-id>`.
- **Storage:** Written atomically outside `.agentteams/` and `.git/` at `~/.local/state/agentteams/local-ci/<repo-id>/<commit-sha>.json` (overridable via `--receipt-dir` for tests).
- **OPSEC redaction:** Absolute home directory prefixes (`/Users/<user>`, `/home/<user>`) are redacted to `~` in recorded `argv` and diagnostics.
- **Verification (`agentteams --verify-local-ci`):** Exits `0` **only** when:
  1. A schema-valid receipt exists for the target `commit_sha` and matches the commit's exact `tree_sha`;
  2. `trust_level == "local-self-attested"`, `clean_tree is True`, and `overall_status == "pass"`;
  3. `config_sha256` matches the currently trusted config baseline;
  4. Every `required: true` check in that trusted config is present in the receipt with `status == "pass"` and `exit_code == 0`;
  5. If `--max-age-hours N` is set, `finished_at_utc` is within `N` hours of now.

---

## 5. CLI Quick Reference

```bash
# Run clean-room local CI on HEAD
agentteams --local-ci

# Run with an explicit config trust digest or offline wheelhouse
agentteams --local-ci --trust-config <sha256> --wheelhouse ~/.cache/wheels --venv-mode reuse-cached-wheels

# Verify a valid, fresh receipt for HEAD (machine-readable JSON on stdout; diagnostics on stderr)
agentteams --verify-local-ci --max-age-hours 24 --json
```

---

## 6. Opt-In `pre-push` Gate & Unprivileged Linux Container Leg (Phase 2)

- **Unified `pre-push` hook (`agentteams --install-git-hooks`):** Enable with
  `git config agentteams.localCiPrePush warn` (report missing/invalid receipts) or `block` (fail the push; also fails
  closed if no Python 3.11+ interpreter is found). The hook buffers git's `pre-push` stdin once via `mktemp` so
  `apiReviewPrePush` and `localCiPrePush` both inspect every pushed `<local_oid>` without draining stdin. Run
  `agentteams --local-ci` on the post-`--no-ff` merge commit on `dev` before `git push`.
- **Unprivileged Linux container leg (`--linux-container` / `--require-linux-container`):** Runs optional
  `linux_container.checks` inside Docker with immutable `@sha256:<64-hex>` image pins (Rule S-10), strict non-root
  numeric `uid:gid`, `--cap-drop=ALL`, `--security-opt=no-new-privileges`, `--read-only`, `--tmpfs /tmp`, read-only
  `/workspace:ro` mount, separate `/scratch:rw`, and `DOCKER_HOST` passed only to the host `docker` CLI. Linux
  `bwrap` confinement and `wasm-live` remain cloud-only on `main`/release PRs.
- **Emitted to integration-model teams:** `agentteams/branch_model.py` emits
  `agentteams/templates/universal/local-ci-protocol.reference.template.md` as `references/local-ci-protocol.reference.md`
  for integration-model briefs (trunk briefs remain byte-identical).
