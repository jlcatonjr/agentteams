# `git_hooks` — AgentTeamsModule

Commit-triggered refresh of the repository maps. Installs a `pre-commit` hook
that regenerates the maps from the *staged* files and stages the result into the
same commit — so the committed maps are always in step with the committed source.

## Refresh flow at a glance

The installed hook runs four **independent, separately-guarded** steps — each fires only when
its own kind of file is staged, so unrelated commits pay no cost. Generated deterministically from
`scripts/gen_api_cluster_figures.py`.

![git-hooks: four guarded steps](../book/figures/api-clusters/api-fig-git-hooks.svg)

Two maps are refreshed, each under its own guard, plus an optional cache warm-up and the API-impact check:

- agent files staged → `<agent-dir>/references/pipeline-graph.md` (agent topology, kept *with the team* — same location `--update`/emit writes — via [`graph`](graph.md))
- `*.py` files staged → `references/architecture-graph.md` (repo-level module architecture, via [`architecture`](architecture.md))
- (opt-in via `--code-index-hook`) script/dependency files staged → warm the [code & API index cache](code-index.md) (`references/code-index/`, gitignored — never staged) via `refresh_code_index()`
- anything staged (deletions included) → `python -m agentteams.api_impact --pre-commit --strict-capable` ([`api-impact`](api-impact.md)): a one-line summary of the staged API impact, a line for each module whose API page needs attention, and in the agentteams repository with `git config agentteams.regenerateMan true` a regenerated, staged `agentteams.1`. The hook captures the step's exit code (`|| _at_api=$?`, safe under `set -e`). Exit 3 fails the commit, which happens only when the operator has opted in with `git config agentteams.apiDocsStrict true` ([strict mode](api-impact.md#strict-mode)); any other non-zero exit is ignored.

In an agent session (a variable in `update_lock.INVOKER_ENV_MARKERS` is set) the two map refreshes are skipped with
one stderr line, unless `git config --bool agentteams.hookAgentRefresh` is `true`: the maps are built from the working
tree, so other sessions' uncommitted edits would land in the commit. The env guard, the warm-up and the API-impact
step run as usual. The markers are advisory (an environment can be forged); skipping loses a convenience, not a gate.

**Interpreter.** The block resolves its own Python (`agentteams._hook_python`, #447):

- **Release-locked repository** (the root `toolchain.lock` has an `agentteams=` or `agentteams.tag=` key; failing closed like [`fleet`](fleet.md) release locks, also a `toolchain.lock` that is not a readable regular file or has a line without `=`): the locked installation, `<root>/.venv/bin/python`, run with `-I`. It must import `agentteams` on Python 3.11+, and `.venv` must be untracked. Otherwise the hook skips; it never falls back to the agentteams checkout, which would run unreleased code in a repository that pins a release.
- **Otherwise:** the interpreter recorded at install time (`agentteams --install-git-hooks` / `--update`), then `python3.14` … `python3.11`, then `python3` on PATH, run with `-P`, with the checkout on `PYTHONPATH` (dropped when it lies strictly inside the repository, such as an in-repo `.venv`; the agentteams repository's own root is kept). A candidate must be 3.11+, and neither its path nor its `readlink -f` target may be inside the working tree.

**A hooks dir inside the working tree** (`core.hooksPath` pointing at a tracked directory such as `.githooks/`) can be
committed, so the installer writes neither machine path into it. It stores the checkout in `git config --local
agentteams.hookImportPath` and the interpreter in `agentteams.hookPython` (in `.git/config`, never committed; an empty
value removes the key), and the hook reads them at run time. The import path is dropped unless it is an absolute
directory outside the working tree; the interpreter passes the same checks as every candidate. The default
`.git/hooks` install is unchanged.

When none qualifies, every step is skipped: the hook prints `agentteams: hooks SKIPPED, API impact not checked: <reason>` and appends `<UTC time>\t<reason>` to `agentteams-api-impact-skipped` in the git directory. An API impact step that fails (any exit other than 0 or 3) is appended there too. `python -m agentteams.api_impact status` prints those lines and exits 1 until a hook run whose API impact step completes (exit 0, or 3 in strict mode) removes the marker. The commit itself still succeeds; a skip is recorded, not blocking.

**Knowledge-refresh blocks.** The same install adds a `knowledge-refresh` block to `pre-commit` and `pre-push`, placed
before the blocks above (which end in `exit`), and installs `post-merge` and `post-rewrite` hooks. They list the agent
files that cite a path the commit, push or merge deletes or renames, stage nothing, run in agent sessions too, and are
advisory unless `git config agentteams.knowledgeStrict` is true ([knowledge-refresh](knowledge-refresh.md)).

**Pre-push block.** The same install adds an `api-review-pre-push` block to the `pre-push` hook. It is inert until
`git config agentteams.apiReviewPrePush` is `warn` or `block` ([pre-push](api-impact.md#pre-push-opt-in)).

> *Source: `agentteams/git_hooks.py`*

---

## Determinism contract

The refresh reads source files from disk while `--update` builds the same maps
from the in-memory render. Both go through the deterministic serialisers in
[`graph`](graph.md) / [`architecture`](architecture.md), so a disk-built refresh
reproduces the pipeline output **byte-for-byte**. Without that guarantee the hook
would rewrite the maps with meaningless reorderings on every commit and never
agree with `--update`.

---

## Key functions

### `refresh_pipeline_graph(repo_root, *, agents_dir=None, dry_run=False, stage=False) -> RefreshResult`

Rebuild the agent dir's `references/pipeline-graph.md` (+ `pipeline-graph.svg` and
`pipeline-handoffs.svg`) from the agent files on disk (`.github/agents/` or
`.claude/agents/`) — the same location `--update`/emit writes, so there is a single
copy (no repo-root duplicate). Fence-normalised, written only when the topology
changed. Backup/ghost agents under dot-prefixed directories are excluded. When
`stage=True` (the hook path) the written files are `git add`-ed.

### `refresh_architecture_graph(repo_root, *, package_dir=None, dry_run=False, stage=False) -> RefreshResult`

Rebuild `references/architecture-graph.md` from the repo's primary Python package
(auto-detected). Same write-if-changed contract.

### `refresh_code_index(repo_root, *, agents_dir=None, dry_run=False, stage=False) -> RefreshResult`

The optional pre-commit warm-up (off by default; opt in via `--code-index-hook`).
Refreshes the code & API index cache (`references/code-index/`) from the working
tree. Unlike the two graph refreshes, this is a **gitignored local cache** — it is
never staged (`stage` is accepted for a uniform job signature but ignored), and
correctness never depends on it since `--query-code` rebuilds a stale partition on
demand. Best-effort and non-raising.

### `install_pre_commit_hook(repo_root, *, agentteams_path=None, hooks_dir=None, code_index_hook=False) -> InstallResult`

Write (or sentinel-merge) the refresh block into the repo's `pre-commit` hook,
preserving any pre-existing hook body. Idempotent. The block is non-blocking
(`|| true`) so a refresh failure never aborts a commit; the one exception is the
API-impact step's exit 3 in opt-in strict mode. Each guard fires only
when relevant files are staged. Resolves the hooks directory via
`git rev-parse --git-path hooks` (honours `core.hooksPath`, worktrees, submodules).
`code_index_hook` (default `False`) additionally installs the opt-in code-index
warm-up guard described above. When the hooks directory is inside the working tree, the machine paths go to local
git config instead of the hook text, and `InstallResult.notice` says so (printed by `maybe_install_git_hooks`).

### `maybe_install_git_hooks(args, project_root) -> None`

Default-on auto-install called from the generate/update success path (see the
[update lifecycle guide](../update-lifecycle-guide.md)); opt out
with `--no-git-hooks`. No-op outside a git repository.

### `maybe_refresh_architecture_map(args, project_root) -> None`

Auto-invoked alongside `maybe_install_git_hooks` from the generate/update success
path: regenerates `references/architecture-graph.md` (+ SVGs) at the repo root
after every build, not just when the `*.py`-staged pre-commit hook fires. Closes
the gap where a repo whose Python changed via a [fleet](fleet.md) `--update`
(rather than a hook-fired commit) would otherwise keep a stale architecture map
indefinitely.
No-op when the repo has no importable package; never fails the build.

---

## CLI

```
agentteams --install-git-hooks [--project DIR]     # install the hook
agentteams --refresh-graph        [--project DIR]  # refresh agent topology map
agentteams --refresh-architecture [--project DIR]  # refresh module architecture map
agentteams --update --no-git-hooks                 # opt out of auto-install
agentteams --update --code-index-hook              # opt IN to the code-index cache warm-up guard
```

The installed hook calls `python -m agentteams.git_hooks --refresh` /
`--refresh-architecture` / `--refresh-code-index` (the last only when the
`--code-index-hook` guard was installed).

## Plan scan (blocking)

Inside the refresh block, when the commit adds or changes anything under `plans/` (any case), the hook runs
[`python -m agentteams.plan_scan`](plan-scan.md). It scans every staged file there as staged and
refuses the commit on a high-severity finding, on a file it cannot read, or on a git failure. When no qualifying
interpreter is found and `plans/` files are staged, the hook refuses the commit instead of skipping the scan.
Bypass: `git commit --no-verify`.

## Env-file guard (blocking)

The same install also writes an `AGENTTEAMS:env-file-guard` block **before** the refresh block, which stays last
and non-blocking (apart from API-docs strict mode). The guard refuses a commit that adds, copies, modifies or renames an env file: a basename
`.env`, `.env.<suffix>` or `<name>.env`. Placeholders (`.example` / `.sample` / `.template`) are exempt, and so are
deletions, so a `git rm --cached` untracking commit passes. It saves `$?` on entry and restores it on exit, so a
failing earlier hook body still fails the hook. The guard can be skipped with `git commit --no-verify`, and a clone
that never ran `--install-git-hooks` doesn't have it. For a repository-wide check, use
[`env_hygiene`](env-hygiene.md).
