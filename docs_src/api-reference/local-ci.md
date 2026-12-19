# `local_ci` — AgentTeamsModule

Clean-room local CI runner and SHA-bound attestation receipt verifier (Option A, Phase 1). Executes configured
checks inside a hardened detached local clone (`git clone --local --no-checkout` + `checkout --detach` via
`agentteams/git_exec.py` with `GIT_CONFIG_NOSYSTEM=1` and `GIT_CONFIG_GLOBAL=/dev/null`) without mutating
`.git/worktrees`, `.agentteams/`, or the source working tree.

> Source: `agentteams/local_ci.py` (stdlib only). Receipts carry `trust_level: "local-self-attested"` and
> provide clean-room honesty for local `dev` integration; they never replace GitHub Actions app-backed required
> checks on `main`.

## Functions

| Function | Purpose |
|---|---|
| `resolve_git_common_dir(project_dir)` | Resolve `--git-common-dir` via hardened git (worktree-safe) |
| `derive_repo_id(project_dir)` | Derive a deterministic, worktree-invariant `<repo-id>` shared across all worktrees of the same repository |
| `resolve_commit_and_tree(project_dir, ref)` | Resolve `ref` to `(commit_sha, tree_sha)` |
| `is_working_tree_clean(project_dir)` | Return `True` iff the checkout has no staged, unstaged, or untracked changes |
| `resolve_python_interpreter(explicit, min_version)` | Resolve a Python 3.11+ interpreter (`--python` or `sys.executable`); refuse `< min_version` |
| `redact_home_paths(text, real_home)` | Replace absolute user-home prefixes with `~` (OPSEC) |
| `operator_config_path(repo_id, real_home)` | Return `~/.config/agentteams/local-ci/<repo-id>.json` |
| `receipt_file_path(repo_id, commit_sha, receipt_dir, real_home)` | Return `~/.local/state/agentteams/local-ci/<repo-id>/<commit-sha>.json` (or under `--receipt-dir`) |
| `load_trusted_config(project_dir, repo_id, commit_sha, ...)` | Load and validate config under C-4 trust anchoring (`operator-config` > `origin/<default>` > `--trust-config <sha256>`) |
| `run_local_ci(project_dir, ...)` | Run checks in a hardened detached clone with scrubbed child env, symlink-safe `cwd_rel`, and atomic receipt write |
| `verify_local_ci(project_dir, ...)` | Verify a fresh, clean-tree, trusted-config passing receipt for `ref` |
