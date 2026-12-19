<!--
SECTION MANIFEST
| section_id        | designation   |
|-------------------|---------------|
| local_ci_protocol | FENCED        |
| project_notes     | USER-EDITABLE |
-->

<!-- AGENTTEAMS:BEGIN local_ci_protocol v=1 -->
# Clean-Room Local CI Protocol — {PROJECT_NAME}

This reference defines the **Clean-Room Local CI + Thin Cloud Release Gate** protocol for {PROJECT_NAME}
(integration branch: `{INTEGRATION_BRANCH}`).

---

## 1. Trust Boundary (Non-Negotiable)

- **Local CI is `local-self-attested`:** Receipts produced by `agentteams --local-ci` provide clean-room
  reproducibility, honesty, and auditability for day-to-day `feature/* → {INTEGRATION_BRANCH}` integration.
- **Cloud CI is scoped to default-branch releases & RC updates (`main-release-only`, on by default):** `{INTEGRATION_BRANCH}`
  (both pushes and PRs) triggers **zero** cloud CI, and post-merge `push` to the default branch does not duplicate PR CI.
  GitHub branch protection (`enforce_admins: true` + minimal Linux-only app-backed required status checks) guards PRs
  into the default branch / `release/**` and `v*` release/RC tags, and is **never** relaxed or replaced by local receipts.
  Never post local results as GitHub commit statuses to satisfy default-branch protection.
- **Linux confinement stays cloud-only on macOS hosts:** Jobs requiring unprivileged Linux user namespaces (`bwrap`
  confinement, `wasm-live`) cannot run safely inside default Docker on macOS without weakening container isolation
  (`--privileged` / `seccomp=unconfined`) and therefore remain cloud-only on release PRs.

---

## 2. Clean-Room Isolation Model

`agentteams --local-ci` never runs tests directly against a mutable working tree and never mutates `.git/worktrees`:

1. **Hardened local clone:** Clones from `--git-common-dir` into a fresh temporary directory using
   `git clone --local --no-checkout` + `git checkout --detach <commit-sha>` with `GIT_CONFIG_NOSYSTEM=1` and
   `GIT_CONFIG_GLOBAL=/dev/null` (blocking host smudge/clean filters, `fsmonitor`, and hooks).
2. **Dirty-tree refusal:** Refuses to run if the source checkout has uncommitted or untracked changes. Passing
   `--allow-dirty` records `clean_tree: false`, which `agentteams --verify-local-ci` rejects.
3. **Python 3.11+ enforcement:** Resolves a Python 3.11+ interpreter (`--python` or `sys.executable`) and refuses
   `< 3.11`.
4. **Scrubbed child environment:** Resolves operator config and receipt directories against the real `HOME` *before*
   constructing a minimal allowlisted environment (`PATH`, isolated per-run `HOME`/`TMPDIR`, `LANG`, `LC_ALL`, plus
   explicitly declared non-secret `env_allowlist` keys) for child check subprocesses.
5. **Guaranteed cleanup:** Removes the temporary clone and scratch directory via `shutil.rmtree` in a `finally`
   block (never invokes global `git worktree prune`).

---

## 3. C-4 Config Trust Model

Repository files are authority-tier 6 inert data (C-4). Executable check commands (`argv` arrays, `shell=False`) are **never**
placed in agent-writable `brief.json`. Config is authorized in strict trust order:

1. **Operator-owned config (`operator-config`):** `~/.config/agentteams/local-ci/<repo-id>.json`.
2. **Repo-tracked config (`origin-default`):** `.agentteams/local-ci.json`, accepted **only** when its exact SHA-256
   matches `.agentteams/local-ci.json` on `origin/<default>`.
3. **Explicit live override (`explicit-trust-override`):** `--trust-config <64-hex-sha256>` supplied by the operator.

---

## 4. Receipts, Verification & Opt-In `pre-push` Gate

- **Worktree-invariant `<repo-id>`:** Derived deterministically from the canonical `origin` remote URL (or normalized
  `--git-common-dir`) so all worktrees of the same repository share one `<repo-id>`.
- **Storage & OPSEC:** Written atomically outside `.agentteams/` and `.git/` at
  `~/.local/state/agentteams/local-ci/<repo-id>/<commit-sha>.json` with absolute home paths redacted to `~`.
- **Verification (`agentteams --verify-local-ci`):** Exits `0` only when a schema-valid receipt matches the target
  `commit_sha`, `tree_sha`, and trusted `config_sha256`, with `trust_level == "local-self-attested"`,
  `clean_tree == true`, `overall_status == "pass"`, `container_leg != "failed"`, all required checks passed, and
  optional `--max-age-hours` satisfied.
- **`pre-push` hook enforcement (brief default `local_ci_pre_push: "block"`):** After `agentteams --install-git-hooks`,
  configure `git config agentteams.localCiPrePush block` (default recommended: fail closed on unreceipted pushes) or
  `warn` (report only). The unified `pre-push` hook buffers stdin once so `apiReviewPrePush` and `localCiPrePush` both
  verify every pushed commit OID cleanly. Run `agentteams --local-ci` on the post-`--no-ff` merge commit on
  `{INTEGRATION_BRANCH}` before `git push`.

---

## 5. Opt-In Unprivileged Linux Container Leg

When configured in `linux_container` and invoked with `--linux-container` (or `--require-linux-container`),
non-bwrap Linux checks run inside Docker with immutable `@sha256:` image pins (Rule S-10), strict non-root `uid:gid`,
`--cap-drop=ALL`, `--security-opt=no-new-privileges`, `--read-only`, read-only `/workspace:ro` mount, and `DOCKER_HOST`
passed only to the host `docker` CLI.
<!-- AGENTTEAMS:END local_ci_protocol -->

## Project-Specific Notes

> ⚙️ **USER-EDITABLE** — project-specific local-CI config path, wheelhouse location, or container image digest pins.
> Preserved verbatim across `agentteams --update --merge`.
