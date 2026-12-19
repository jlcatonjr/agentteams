"""git_hooks.py — commit-triggered refresh of the agent-team topology map.

The team topology graph (``<agent-dir>/references/pipeline-graph.md``) is regenerated on
every ``agentteams --update``. Between updates it can go stale whenever an agent
file is edited by hand and committed. This module closes that gap with a
``pre-commit`` hook that, when a commit touches agent files, regenerates the
graph from the **working tree** and stages the result into the same commit — so
the committed graph tracks the committed agents. (Like most format-on-commit
hooks it reflects the working tree, not a partial index; with fully-staged
changes — the common case — the two coincide.)

Two public capabilities, exposed on the CLI as ``--refresh-graph`` and
``--install-git-hooks`` (and auto-installed by ``--update`` unless
``--no-git-hooks``):

- :func:`refresh_pipeline_graph` — rebuild the agent-dir ``references/pipeline-graph.md`` from
  the agent files on disk, writing only when the content actually changes. This
  is what the installed hook invokes via ``python -m agentteams.git_hooks``.
- :func:`install_pre_commit_hook` — write (or sentinel-merge) the refresh block
  into the repo's ``pre-commit`` hook, preserving any pre-existing hook body. The
  block ends with the API-impact check (:mod:`agentteams.api_impact`), which reports
  what the staged diff changes in the API and which API pages fell behind. It fails
  the commit only when the operator opted in with ``git config agentteams.apiDocsStrict true``.
  The same install adds the **blocking** env-file guard, which refuses a commit that
  adds or modifies a ``.env`` file. It is a separate block placed before the
  refresh block, which is non-blocking apart from API-docs strict mode. See :func:`_render_env_guard_block`.

Determinism note
----------------
The refresh reads agent files from disk (filesystem order) while the render
pipeline builds the same graph from ``dict(final)`` (render order). These orders
differ, so the graph serialisers in :mod:`agentteams.graph` sort nodes and edges
deterministically (:meth:`TeamGraph.ordered_edges`, sorted adjacency keys). That
guarantee is what lets a disk-built refresh reproduce the pipeline output
byte-for-byte — without it the hook would rewrite the file with meaningless
reorderings on every commit and never agree with ``--update``.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from agentteams import emit, graph as _graph
from agentteams.knowledge_hooks import BEGIN as _KN_BEGIN, END as _KN_END
from agentteams.knowledge_hooks import install_event_hooks as _kn_install, render_block as _kn_block

# Paths within a project of the generated maps.
GRAPH_REL_PATH = "references/pipeline-graph.md"          # agent topology (md)
GRAPH_SVG_REL_PATH = "references/pipeline-graph.svg"     # agent topology (svg, full)
GRAPH_HANDOFF_SVG_REL_PATH = "references/pipeline-handoffs.svg"   # handoff backbone (svg)
ARCH_REL_PATH = "references/architecture-graph.md"       # module architecture (md)
ARCH_SVG_REL_PATH = "references/architecture-graph.svg"  # architecture (svg, package level)
ARCH_MODULE_SVG_REL_PATH = "references/architecture-modules.svg"  # architecture (svg, module level)

# Canonical agent-source directories, in preference order. The first that exists
# and contains ``*.agent.md`` files is mapped.
_AGENT_DIRS = (".github/agents", ".claude/agents")

# Sentinel markers delimiting the agentteams-owned block inside a pre-commit
# hook. A pre-existing hook body outside these markers is preserved verbatim.
_HOOK_BEGIN = "# >>> AGENTTEAMS:pipeline-graph-refresh >>>"
_HOOK_END = "# <<< AGENTTEAMS:pipeline-graph-refresh <<<"
# The blocking env-file guard is its own block so the refresh block stays non-blocking
# (its one exception is the API-impact step's opt-in strict mode).
_ENV_GUARD_BEGIN = "# >>> AGENTTEAMS:env-file-guard >>>"
_ENV_GUARD_END = "# <<< AGENTTEAMS:env-file-guard <<<"
# The pre-push API review check (#447 b) lives in the pre-push hook, off unless agentteams.apiReviewPrePush is set.
_PRE_PUSH_BEGIN = "# >>> AGENTTEAMS:api-review-pre-push >>>"
_PRE_PUSH_END = "# <<< AGENTTEAMS:api-review-pre-push <<<"
_BLOCK_SENTINELS = ((_ENV_GUARD_BEGIN, _ENV_GUARD_END), (_KN_BEGIN, _KN_END), (_HOOK_BEGIN, _HOOK_END),
                    (_PRE_PUSH_BEGIN, _PRE_PUSH_END))

# Recovers the project name the pipeline last wrote, so the refresh preserves it
# rather than re-inferring (which could differ and cause churn).
_H1_RE = re.compile(r"^# (?P<name>.+?) — Agent Team Topology\s*$", re.MULTILINE)


@dataclass
class RefreshResult:
    """Outcome of a map-refresh call (agent topology or module architecture)."""

    changed: bool          # map content differs from what was on disk
    wrote: bool            # a write actually happened (False in dry-run / no-op)
    out_path: Path         # the map file
    source: Path | None    # agents dir / package dir the map was built from
    count: int             # items mapped (agents, or modules)
    reason: str = ""       # human-readable note (e.g. "no agent files")


@dataclass
class InstallResult:
    """Outcome of an :func:`install_pre_commit_hook` call."""

    action: str            # "created" | "updated" | "unchanged"
    hook_path: Path
    agentteams_path: str
    notice: str = ""       # set when the machine paths went to .git/config (hooks dir inside the working tree)


# ---------------------------------------------------------------------------
# Refresh
# ---------------------------------------------------------------------------

def _resolve_agents_dir(repo_root: Path) -> Path | None:
    """Return the first canonical agent-source dir holding ``*.agent.md`` files."""
    for rel in _AGENT_DIRS:
        candidate = repo_root / rel
        if candidate.is_dir() and any(candidate.glob("*.agent.md")):
            return candidate
    return None


def _project_name_for(src_dir: Path, file_map: dict[str, str]) -> str:
    """Recover the project name, preferring the existing graph's H1 for stability.

    Reads the existing pipeline graph from the agent-dir ``references/`` (where it
    is written). Falls back to inference from agent ``name:`` fields when the graph
    file does not yet exist. Preferring the existing heading guarantees the refresh
    never changes the project name spuriously — it only ever updates topology.
    """
    existing = src_dir / GRAPH_REL_PATH
    if existing.is_file():
        m = _H1_RE.search(existing.read_text(encoding="utf-8"))
        if m:
            return m.group("name")
    return _graph.infer_project_name(file_map)


def _stage(repo_root: Path, paths: list[Path]) -> None:
    """Best-effort ``git add`` of the existing paths in ``paths``.

    Staging is non-blocking: a ``git add`` of a gitignored path exits non-zero
    (``check=False`` ignores that), a missing ``git`` binary or a subprocess error
    is swallowed via a narrow catch — the pre-commit hook must never fail because
    of staging.
    """
    existing = [str(p) for p in paths if p.exists()]
    if not existing or shutil.which("git") is None:
        return
    try:
        subprocess.run(
            ["git", "-C", str(repo_root), "add", "--"] + existing,
            capture_output=True, timeout=30, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return


def refresh_pipeline_graph(
    repo_root: Path,
    *,
    agents_dir: Path | None = None,
    dry_run: bool = False,
    stage: bool = False,
) -> RefreshResult:
    """Regenerate the team topology graph in the agent dir's ``references/``.

    Writes to ``<agents_dir>/references/`` — the same location ``agentteams --update``
    / emit writes — so there is a single pipeline-graph copy (no repo-root duplicate).
    When ``stage`` is set (the hook path), the written files are ``git add``-ed.

    Writes only when the freshly-built graph differs from the file on disk, so a
    no-op commit leaves the file (and the git index) untouched. The output is
    fence-normalised through :func:`emit._normalize_generated_content`, i.e. it
    is byte-identical to what ``agentteams --update`` writes for the same agents.

    Args:
        repo_root:  Project root containing ``.github/agents/`` (or
                    ``.claude/agents/``) and ``references/``.
        agents_dir: Explicit agent-source directory; auto-detected when omitted.
        dry_run:    Compute and compare but never write.

    Returns:
        A :class:`RefreshResult` describing what happened.
    """
    repo_root = repo_root.resolve()

    src_dir = agents_dir if agents_dir is not None else _resolve_agents_dir(repo_root)
    if src_dir is None or not src_dir.is_dir():
        return RefreshResult(
            changed=False, wrote=False, out_path=repo_root / GRAPH_REL_PATH,
            source=src_dir, count=0, reason="no agent files found",
        )

    file_map = _graph.load_from_disk(src_dir)
    if not file_map:
        return RefreshResult(
            changed=False, wrote=False, out_path=src_dir / GRAPH_REL_PATH,
            source=src_dir, count=0, reason="no agent files found",
        )

    # Pipeline graph lives WITH the team (agent-dir references/), matching emit.
    graph_path = src_dir / GRAPH_REL_PATH
    svg_path = src_dir / GRAPH_SVG_REL_PATH
    handoff_path = src_dir / GRAPH_HANDOFF_SVG_REL_PATH

    project_name = _project_name_for(src_dir, file_map)
    raw = _graph.generate_graph_document(file_map, project_name=project_name)
    new_content = emit._normalize_generated_content(GRAPH_REL_PATH, raw)
    changed, wrote = _write_if_changed(graph_path, new_content, dry_run=dry_run)

    # Companion SVGs (raw XML, not fence-normalised); regenerated independently so
    # a stale/absent svg is fixed even when the .md is current.
    svg = _graph.generate_graph_svg(file_map, project_name=project_name)
    svg_changed, svg_wrote = _write_if_changed(svg_path, svg, dry_run=dry_run)

    handoff = _graph.generate_graph_handoff_svg(file_map, project_name=project_name)
    h_changed, h_wrote = _write_if_changed(handoff_path, handoff, dry_run=dry_run)

    if stage and not dry_run:
        _stage(repo_root, [graph_path, svg_path, handoff_path])

    any_changed = changed or svg_changed or h_changed
    return RefreshResult(
        changed=any_changed, wrote=wrote or svg_wrote or h_wrote, out_path=graph_path,
        source=src_dir, count=len(file_map),
        reason="updated" if any_changed else "already current",
    )


def refresh_architecture_graph(
    repo_root: Path,
    *,
    package_dir: Path | None = None,
    dry_run: bool = False,
    stage: bool = False,
) -> RefreshResult:
    """Regenerate ``references/architecture-graph.md`` from the repo's package.

    Maps the module import-dependency graph of the repo's primary Python package
    (auto-detected unless ``package_dir`` is given). Like the topology refresh,
    the output is deterministic and written only when it changed. No-op (with a
    ``reason``) when the repo has no importable package.
    """
    from agentteams import architecture as _arch

    repo_root = repo_root.resolve()
    out_path = repo_root / ARCH_REL_PATH
    pkg = package_dir if package_dir is not None else _arch.discover_package_root(repo_root)
    if pkg is None:
        return RefreshResult(
            changed=False, wrote=False, out_path=out_path,
            source=None, count=0, reason="no importable package found",
        )

    graph = _arch.build_architecture(repo_root, pkg)
    if not graph.nodes:
        return RefreshResult(
            changed=False, wrote=False, out_path=out_path,
            source=pkg, count=0, reason="no modules found",
        )

    new_content = emit._normalize_generated_content(ARCH_REL_PATH, graph.to_markdown_document())
    changed, wrote = _write_if_changed(out_path, new_content, dry_run=dry_run)

    svg_path = repo_root / ARCH_SVG_REL_PATH
    svg_changed, svg_wrote = _write_if_changed(svg_path, graph.to_svg(), dry_run=dry_run)

    mod_path = repo_root / ARCH_MODULE_SVG_REL_PATH
    mod_changed, mod_wrote = _write_if_changed(mod_path, graph.to_module_svg(), dry_run=dry_run)

    if stage and not dry_run:
        _stage(repo_root, [out_path, svg_path, mod_path])

    any_changed = changed or svg_changed or mod_changed
    return RefreshResult(
        changed=any_changed, wrote=wrote or svg_wrote or mod_wrote, out_path=out_path,
        source=pkg, count=len(graph.nodes),
        reason="updated" if any_changed else "already current",
    )


def refresh_code_index(
    repo_root: Path,
    *,
    agents_dir: Path | None = None,
    dry_run: bool = False,
    stage: bool = False,
) -> RefreshResult:
    """Refresh the code & API index cache (F-CODEIDX) from the working tree.

    This is the optional pre-commit warm-up (off by default). Unlike the graph
    refreshes, the code index is a **gitignored local cache** — it is NEVER
    staged, so the ``stage`` argument is accepted (for a uniform job signature)
    but ignored. Correctness does not depend on this hook: ``--query-code``
    rebuilds a stale partition on demand. Best-effort and non-raising.
    """
    repo_root = repo_root.resolve()
    src_dir = agents_dir if agents_dir is not None else _resolve_agents_dir(repo_root)
    out_dir = src_dir if (src_dir is not None and src_dir.is_dir()) else repo_root
    cache_dir = out_dir / "references" / "code-index"
    if dry_run:
        return RefreshResult(
            changed=False, wrote=False, out_path=cache_dir, source=src_dir,
            count=0, reason="dry-run (code index cache)",
        )
    from agentteams.cli.artifacts import _write_code_index, _read_code_index

    manifest = {
        "project_name": repo_root.name,
        "framework": "",
        "existing_project_path": str(repo_root),
    }
    from agentteams.errors import CodeIndexError

    try:
        cache_dir = _write_code_index(manifest, out_dir)
    except (OSError, CodeIndexError, ValueError) as exc:  # never block a commit on the warm-up
        return RefreshResult(
            changed=False, wrote=False, out_path=cache_dir, source=src_dir,
            count=0, reason=f"code index refresh failed: {exc}",
        )
    count = 0
    try:
        data = _read_code_index(out_dir)
        count = sum(int(p.get("N", 0)) for p in data["partitions"].values())
    except (OSError, CodeIndexError, KeyError, ValueError):
        count = 0
    return RefreshResult(
        changed=True, wrote=True, out_path=cache_dir, source=src_dir,
        count=count, reason="updated (gitignored code index cache; not staged)",
    )


def _write_if_changed(path: Path, content: str, *, dry_run: bool) -> tuple[bool, bool]:
    """Write ``content`` to ``path`` only when it differs. Returns (changed, wrote)."""
    old = path.read_text(encoding="utf-8") if path.is_file() else None
    changed = old != content
    if changed and not dry_run:
        path.parent.mkdir(parents=True, exist_ok=True)
        # Replaced whole, so a killed hook leaves no half file. mkstemp creates the temp file exclusively:
        # a name planted there beforehand (a symlink, say) is never opened or followed.
        mode = path.stat().st_mode & 0o777 if path.is_file() else 0o644  # keep an existing file's mode
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".agentteams-tmp")
        try:
            with open(fd, "w", encoding="utf-8") as fh:
                fh.write(content)
            Path(tmp).chmod(mode)
            Path(tmp).replace(path)
        finally:
            Path(tmp).unlink(missing_ok=True)  # a failed write leaves nothing behind; after replace it is gone
        return True, True
    return changed, False


# ---------------------------------------------------------------------------
# Hook installation
# ---------------------------------------------------------------------------

def _agentteams_import_path() -> str:
    """Return the directory that must be on sys.path for ``import agentteams``.

    Baked into the installed hook as PYTHONPATH so the hook works from any repo
    (including consumer repos that do not vendor agentteams). When agentteams is
    pip-installed this is site-packages and the entry is harmless.
    """
    import agentteams
    return str(Path(agentteams.__file__).resolve().parent.parent)


def _resolve_hooks_dir(repo_root: Path) -> Path:
    """Return the repo's git hooks directory, honouring core.hooksPath/worktrees.

    Uses ``git rev-parse --git-path hooks`` when git is available (the canonical
    resolution that respects ``core.hooksPath``, submodules and linked
    worktrees), falling back to ``<repo>/.git/hooks`` for environments without a
    git binary.
    """
    try:
        out = subprocess.run(
            ["git", "-C", str(repo_root), "rev-parse", "--git-path", "hooks"],
            capture_output=True, text=True, timeout=15,
        )
    except (OSError, subprocess.SubprocessError):
        # No usable git binary — resolve the hooks dir ourselves (explicit
        # return, not a swallow-and-continue).
        return _hooks_dir_fallback(repo_root)
    if out.returncode == 0 and out.stdout.strip():
        hp = Path(out.stdout.strip())
        if not hp.is_absolute():
            hp = repo_root / hp
        return hp.resolve()
    return _hooks_dir_fallback(repo_root)


def _hooks_dir_fallback(repo_root: Path) -> Path:
    """Resolve ``<gitdir>/hooks`` without git, honouring a ``.git`` *file*.

    In a linked worktree or submodule ``.git`` is a ``gitdir: <path>`` pointer
    file, not a directory, so the naive ``.git/hooks`` is invalid; parse the
    pointer to find the real git dir.
    """
    dot_git = repo_root / ".git"
    if dot_git.is_file():
        try:
            text = dot_git.read_text(encoding="utf-8").strip()
        except OSError:
            text = ""
        if text.startswith("gitdir:"):
            gd = Path(text[len("gitdir:"):].strip())
            if not gd.is_absolute():
                gd = (repo_root / gd).resolve()
            return gd / "hooks"
    return (dot_git / "hooks").resolve()


def _render_hook_block(agentteams_path: str, *, code_index_hook: bool = False, recorded_python: str = "",
                       from_git_config: bool = False) -> str:
    """Render the sentinel-delimited refresh block for a pre-commit hook.

    Independent, guarded refreshes, each firing only when relevant files are
    staged so unrelated commits pay no cost:

    - agent files staged  → refresh references/pipeline-graph.md (agent topology, staged)
    - ``*.py`` files staged → refresh references/architecture-graph.md (module map, staged)
    - anything staged → ``python -m agentteams.api_impact --pre-commit --strict-capable``: a one-line
      summary of the staged API impact (``references/api-impact.reference.md``), a line per module whose
      API page fell behind and, in the agentteams repository, a regenerated and staged ``agentteams.1``
      when the CLI parser changed. Exit 3 (strict mode, opted into through git config) fails the commit;
      any other failure does not
    - (opt-in ``code_index_hook``) script/dependency files staged → warm the code
      & API index cache. This clause is **sequential to, not a replacement of**,
      the ``*.py`` architecture guard: it refreshes a *gitignored* cache and does
      **NOT** ``git add`` anything (C2-2). It is off by default because
      ``--query-code`` already rebuilds a stale partition on demand.

    A refresh failure never aborts a commit. The block fails one in two cases: the API-impact step's strict mode
    (``git config agentteams.apiDocsStrict true``), and :mod:`agentteams.plan_scan`, which refuses a commit whose
    staged ``plans/`` file holds a high-severity scan finding, or that it cannot scan (also when no
    interpreter qualifies and ``plans/`` files are staged).

    In an agent session (a variable in ``update_lock.INVOKER_ENV_MARKERS`` is set) the two map refreshes are skipped
    with one stderr line unless ``git config agentteams.hookAgentRefresh`` is true: they are built from the working
    tree and would carry other sessions' uncommitted edits into the commit.

    The interpreter is resolved by :func:`agentteams._hook_python.render_resolver` (#447 a, c): the locked
    installation in a release-locked repository, else ``recorded_python`` or a 3.11+ ``python3.x`` on PATH. When none
    qualifies, every step is skipped and the skip is appended to a marker in the git directory, which
    ``api_impact status`` reports until a hook run that reaches the API impact step removes it. With
    ``from_git_config`` (a hooks dir inside the working tree) the import path and interpreter are read from local git
    config at run time instead.
    """
    from agentteams._hook_python import render_resolver
    from agentteams.update_lock import INVOKER_ENV_MARKERS

    run = "_at_run"
    agent_re = "(^|/)\\.(github|claude)/agents/[^/]*\\.agent\\.md$"
    # The agent-host markers, from the one list update_lock keeps (advisory: an environment can be forged).
    agent_check = '        _at_agent=""\n' + "".join(
        f'        {"if" if i == 0 else "elif"} [ -n "${{{name}:-}}" ]; then _at_agent={invoker}\n'
        for i, (name, invoker) in enumerate(INVOKER_ENV_MARKERS)) + "        fi\n"
    code_index_clause = ""
    if code_index_hook:
        code_index_clause = (
            "        if printf '%s\\n' \"$_staged\" | grep -qE "
            "'\\.(py|sh|bash)$|(^|/)(pyproject\\.toml|requirements[^/]*\\.txt|poetry\\.lock|Pipfile\\.lock|uv\\.lock)$'; then\n"
            f'            {run} -m agentteams.git_hooks --refresh-code-index --repo "$_at_root" >/dev/null 2>&1 || echo "agentteams: code-index warm-up failed (gitignored cache; self-heals on next --query-code)" >&2\n'
            "        fi\n"
        )
    # `_at_rc=$?` captures the exit status of whatever ran before this block (a
    # pre-existing hook whose body was preserved by the sentinel merge), and the
    # closing `exit $_at_rc` restores it — so appending this block can never mask
    # a prior hook's failing status (e.g. a `npm test` guard). The merge always
    # keeps this block LAST, so the exit is safe.
    return (
        f"{_HOOK_BEGIN}\n"
        "_at_rc=$?\n"
        "# Auto-installed by `agentteams --install-git-hooks`. Regenerates the\n"
        "# repository maps (references/pipeline-graph.md from agent files;\n"
        "# references/architecture-graph.md from package .py files) that are part\n"
        "# of the commit, from the working tree, and stages the result; then reports\n"
        "# the commit's API impact (agentteams.api_impact). Non-blocking unless\n"
        "# the operator opted in with git config agentteams.apiDocsStrict true. Remove this block (or\n"
        "# agentteams --update --no-git-hooks) to disable.\n"
        'if command -v git >/dev/null 2>&1; then\n'
        '    _at_root="$(git rev-parse --show-toplevel 2>/dev/null)"\n'
        '    _staged="$(git diff --cached --name-only --diff-filter=ACMR 2>/dev/null)"\n'
        '    if [ -n "$_at_root" ]; then\n'
        f"{render_resolver(recorded_python, agentteams_path, from_git_config=from_git_config)}"
        '    fi\n'
        '    if [ -n "$_at_root" ] && [ -z "$_at_py" ]; then\n'
        '        if [ -n "$(git diff --cached --name-only 2>/dev/null)" ]; then\n'
        '            echo "agentteams: hooks SKIPPED, API impact not checked: $_at_why (recorded; see: python -m agentteams.api_impact status)" >&2\n'
        '            if [ -n "$_at_mark" ]; then printf \'%s\\t%s\\n\' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$_at_why" >> "$_at_mark" 2>/dev/null || true; fi\n'
        '        fi\n'
        "        # No interpreter to scan staged plans/ files with: refuse rather than commit them unscanned.\n"
        '        if ! git -C "$_at_root" diff --cached --quiet --diff-filter=ACMRT -- ":(top,icase)plans/" 2>/dev/null; then\n'
        '            echo "agentteams: plans/ files staged but no Python to scan them; commit refused (bypass: git commit --no-verify)" >&2\n'
        "            _at_rc=1\n"
        "        fi\n"
        '    elif [ -n "$_at_root" ]; then\n'
        "        # In an agent session the maps, built from the working tree, would carry other sessions'\n"
        "        # uncommitted edits into this commit; skip them unless git config agentteams.hookAgentRefresh is true.\n"
        f"{agent_check}"
        '        if [ -n "$_at_agent" ] && [ "$(git config --bool agentteams.hookAgentRefresh 2>/dev/null)" != true ]; then\n'
        f"            if printf '%s\\n' \"$_staged\" | grep -qE '{agent_re}|\\.py$'; then\n"
        '                echo "agentteams: map refresh skipped in an agent session ($_at_agent); run agentteams --refresh-graph / --refresh-architecture, or set git config agentteams.hookAgentRefresh true" >&2\n'
        "            fi\n"
        "        else\n"
        f"            if printf '%s\\n' \"$_staged\" | grep -qE '{agent_re}'; then\n"
        f'                if {run} -m agentteams.git_hooks --refresh --repo "$_at_root" >/dev/null 2>&1; then\n'
        '                    git -C "$_at_root" add references/pipeline-graph.md references/pipeline-graph.svg references/pipeline-handoffs.svg >/dev/null 2>&1 || true\n'
        "                else\n"
        '                    echo "agentteams: pipeline-graph refresh failed; references/pipeline-graph.md may be stale (run: agentteams --refresh-graph)" >&2\n'
        "                fi\n"
        "            fi\n"
        "            if printf '%s\\n' \"$_staged\" | grep -qE '\\.py$'; then\n"
        f'                if {run} -m agentteams.git_hooks --refresh-architecture --repo "$_at_root" >/dev/null 2>&1; then\n'
        '                    git -C "$_at_root" add references/architecture-graph.md references/architecture-graph.svg references/architecture-modules.svg >/dev/null 2>&1 || true\n'
        "                else\n"
        '                    echo "agentteams: architecture-graph refresh failed; references/architecture-graph.md may be stale (run: agentteams --refresh-architecture)" >&2\n'
        "                fi\n"
        "            fi\n"
        "        fi\n"
        f"{code_index_clause}"
        "        # BLOCKING: every staged plans/ file is scanned for secrets and machine paths (Rules S-1, S-8).\n"
        '        if ! git -C "$_at_root" diff --cached --quiet --diff-filter=ACMRT -- ":(top,icase)plans/" 2>/dev/null; then\n'
        f'            {run} -m agentteams.plan_scan --repo "$_at_root" || _at_rc=1\n'
        "        fi\n"
        "        # API impact: report what the staged diff changes in the API (deletions and renames\n"
        "        # included) and regenerate built-in derived artifacts. Exit 3 (strict mode, git config\n"
        "        # agentteams.apiDocsStrict) fails the commit. Any other failure does not, but it is recorded\n"
        "        # in the skip marker; a completed check (exit 0 or 3) clears the marker.\n"
        "        if [ -n \"$(git diff --cached --name-only 2>/dev/null)\" ]; then\n"
        "            _at_api=0\n"
        f'            {run} -m agentteams.api_impact --pre-commit --strict-capable --repo "$_at_root" || _at_api=$?\n'
        '            if [ "$_at_api" -eq 3 ]; then _at_rc=1; fi\n'
        '            if [ "$_at_api" -eq 0 ] || [ "$_at_api" -eq 3 ]; then\n'
        '                if [ -n "$_at_mark" ]; then rm -f "$_at_mark" 2>/dev/null || true; fi\n'
        '            elif [ -n "$_at_mark" ]; then\n'
        '                printf \'%s\\t%s\\n\' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "the API impact step failed (exit $_at_api) with $_at_py" >> "$_at_mark" 2>/dev/null || true\n'
        '            fi\n'
        "        fi\n"
        "    fi\n"
        "fi\n"
        "exit $_at_rc\n"
        f"{_HOOK_END}\n"
    )


def _render_pre_push_block(agentteams_path: str, *, recorded_python: str = "", from_git_config: bool = False) -> str:
    """Render the sentinel-delimited API review block for a pre-push hook (#447 b).

    It does nothing unless ``git config agentteams.apiReviewPrePush`` is set. Then it runs
    ``python -m agentteams.api_impact --pre-push <remote>`` on the ref updates git passes on standard input, with the
    interpreter :func:`agentteams._hook_python.render_resolver` picks: ``warn`` reports impactful commits pushed
    without a review record at the pushed tip, and ``block`` also fails the push (exit 3). A missing interpreter is
    reported and recorded in the skip marker. The block is appended last, so a preserved hook body that reads standard
    input first leaves it nothing to check.

    Args:
        agentteams_path: Directory put on ``PYTHONPATH`` outside a release-locked repository.
        recorded_python: The interpreter recorded at install time (may be ``""``).
        from_git_config: Read both from local git config at run time (a hooks dir inside the working tree).

    Returns:
        The block text.

    Raises:
        Nothing.
    """
    from agentteams._hook_python import render_resolver

    return (
        f"{_PRE_PUSH_BEGIN}\n"
        "_at_rc=$?\n"
        "# Auto-installed by `agentteams --install-git-hooks`. Runs apiReviewPrePush and/or\n"
        "# localCiPrePush (each warn|block) on buffered stdin ref updates. Bypass: git push --no-verify.\n"
        '_at_api="$(git config --get agentteams.apiReviewPrePush 2>/dev/null || true)"\n'
        '_at_lci="$(git config --get agentteams.localCiPrePush 2>/dev/null || true)"\n'
        'if command -v git >/dev/null 2>&1 && { [ -n "$_at_api" ] || [ -n "$_at_lci" ]; }; then\n'
        '    _at_root="$(git rev-parse --show-toplevel 2>/dev/null)"\n'
        '    if [ -n "$_at_root" ]; then\n'
        '        _at_push_in="$(mktemp "${TMPDIR:-/tmp}/agentteams-push-hook.XXXXXX" 2>/dev/null)"\n'
        '        if [ -n "$_at_push_in" ]; then cat > "$_at_push_in"; fi\n'
        f"{render_resolver(recorded_python, agentteams_path, from_git_config=from_git_config)}"
        '        if [ -z "$_at_py" ]; then\n'
        '            echo "agentteams: pre-push checks SKIPPED: $_at_why" >&2\n'
        '            if [ -n "$_at_mark" ]; then printf \'%s\\t%s\\n\' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "pre-push: $_at_why" >> "$_at_mark" 2>/dev/null || true; fi\n'
        '            if [ "$_at_lci" = "block" ]; then _at_rc=1; fi\n'
        '        elif [ -n "$_at_push_in" ]; then\n'
        '            if [ -n "$_at_api" ]; then\n'
        '                _at_push=0; _at_run -m agentteams.api_impact --pre-push "$1" --repo "$_at_root" < "$_at_push_in" || _at_push=$?\n'
        '                if [ "$_at_push" -eq 3 ]; then _at_rc=1; fi\n'
        '            fi\n'
        '            if [ -n "$_at_lci" ]; then\n'
        '                _at_lci_rc=0; _at_run -m agentteams._local_ci_pre_push "$1" --repo "$_at_root" < "$_at_push_in" || _at_lci_rc=$?\n'
        '                if [ "$_at_lci_rc" -eq 3 ]; then _at_rc=1; fi\n'
        '            fi\n'
        '        elif [ "$_at_lci" = "block" ]; then\n'
        '            echo "agentteams: local-ci pre-push BLOCKED: mktemp failed" >&2; _at_rc=1\n'
        '        fi\n'
        '        if [ -n "$_at_push_in" ]; then rm -f "$_at_push_in"; fi\n'
        "    fi\n"
        "fi\n"
        "exit $_at_rc\n"
        f"{_PRE_PUSH_END}\n"
    )


def _render_env_guard_block() -> str:
    """Render the sentinel-delimited, **blocking** env-file guard for a pre-commit hook.

    Refuses a commit that adds, copies, modifies or renames an env file (basename ``.env``,
    ``.env.<suffix>`` or ``<name>.env``). Exempt: placeholder templates (any
    ``example``/``sample``/``template`` name component), the same rule as
    :func:`agentteams.env_hygiene.is_env_file`. Deletions are allowed (``--diff-filter=ACMR``), so
    the ``git rm --cached`` commit that untracks an env file passes.

    It captures ``$?`` on entry and restores it on exit, so a failing status from an earlier hook
    body still reaches the refresh block's ``exit $_at_rc``. Bypass: ``git commit --no-verify``, or
    a clone that never ran ``--install-git-hooks``. The server-side check is
    ``python -m agentteams.env_hygiene``.

    Returns:
        The block text.

    Raises:
        Nothing.
    """
    return (
        f"{_ENV_GUARD_BEGIN}\n"
        "_at_env_rc=$?\n"
        "# Auto-installed by `agentteams --install-git-hooks`. BLOCKING: refuses to commit\n"
        "# an env file (.env, .env.*, *.env; .example/.sample/.template placeholders exempt).\n"
        "# Deletions pass, so `git rm --cached .env.x` works. Bypass: git commit --no-verify.\n"
        "if command -v git >/dev/null 2>&1; then\n"
        "    _at_env_bad=\"$(git -c core.quotePath=false diff --cached --name-only --diff-filter=ACMR 2>/dev/null | awk -F/ '\n"
        "        { n = $NF; l = tolower(n) }\n"
        "        (n == \".env\" || n ~ /^\\.env\\./ || (n ~ /\\.env$/ && length(n) > 4)) &&\n"
        "        l !~ /(^|\\.)(example|sample|template)(\\.|$)/ { print }')\"\n"
        "    if [ -n \"$_at_env_bad\" ]; then\n"
        "        echo \"agentteams: refusing to commit env file(s); .env files must stay gitignored:\" >&2\n"
        "        printf '%s\\n' \"$_at_env_bad\" | sed 's/^/    /' >&2\n"
        "        echo \"  unstage: git restore --staged <file>; then add it to .gitignore\" >&2\n"
        "        exit 1\n"
        "    fi\n"
        "fi\n"
        "(exit $_at_env_rc)\n"
        f"{_ENV_GUARD_END}\n"
    )


def _strip_all_blocks(text: str) -> str:
    """Remove every agentteams sentinel block from ``text``, self-repairing.

    Complete BEGIN…END pairs are excised. A trailing orphan BEGIN with no END
    (a truncated/corrupted install) is dropped from the BEGIN to end-of-file, so
    a re-install never leaves an unbalanced ``if`` that would break every commit.
    Duplicate blocks are all removed, so only one is ever re-appended.
    """
    out = text
    for begin_s, end_s in _BLOCK_SENTINELS:
        while True:
            begin = out.find(begin_s)
            if begin == -1:
                break
            end = out.find(end_s, begin + len(begin_s))
            if end == -1:
                out = out[:begin]
                break
            after = end + len(end_s)
            if after < len(out) and out[after] == "\n":
                after += 1
            out = out[:begin] + out[after:]
    return out


def _merge_hook_content(existing: str | None, block: str) -> str:
    """Insert/replace the agentteams block, keeping it LAST and self-repairing.

    - No existing hook → a fresh ``#!/bin/sh`` script containing the block.
    - Existing hook → all prior agentteams blocks (complete, duplicated, or a
      truncated orphan) are stripped and one block is appended after the
      preserved body. Idempotent: re-running with the same baked path is a no-op.
      Uses pure string ops (never ``re.sub``) so backslash sequences in ``block``
      are preserved verbatim.
    """
    if not existing:
        return "#!/bin/sh\n" + block
    cleaned = _strip_all_blocks(existing)
    if not cleaned.strip():
        return "#!/bin/sh\n" + block
    body = cleaned if cleaned.endswith("\n") else cleaned + "\n"
    return body + block


def install_pre_commit_hook(
    repo_root: Path,
    *,
    agentteams_path: str | None = None,
    hooks_dir: Path | None = None,
    code_index_hook: bool = False,
) -> InstallResult:
    """Install (or refresh) the agentteams pipeline-graph pre-commit hook, and the pre-push API review block.

    The pre-push block (:func:`_render_pre_push_block`) is inert until ``git config agentteams.apiReviewPrePush``
    is set; the returned result describes the pre-commit hook.

    Idempotent: re-running when the block is already present and identical
    returns ``action="unchanged"`` and writes nothing.

    Args:
        repo_root:       Project root (must be a git repository).
        agentteams_path: Directory to bake as the hook's PYTHONPATH; computed
                         from the running agentteams install when omitted.
        hooks_dir:       Explicit hooks directory (mainly for tests); resolved
                         via git when omitted.
        code_index_hook: Also warm the code & API index cache when scripts or
                         dependency files are staged (off by default).

    Returns:
        An :class:`InstallResult`.

    Raises:
        FileNotFoundError: if ``repo_root`` is not a git repository.
    """
    repo_root = repo_root.resolve()
    if not (repo_root / ".git").exists():
        raise FileNotFoundError(f"not a git repository: {repo_root}")

    at_path = agentteams_path or _agentteams_import_path()
    target_dir = hooks_dir if hooks_dir is not None else _resolve_hooks_dir(repo_root)
    hook_path = target_dir / "pre-commit"

    from agentteams import _hook_python as hp

    checkout, recorded, notice = hp.checkout_path(at_path, repo_root), hp.recorded_interpreter(repo_root), ""
    in_tree = hp.hooks_dir_in_tree(repo_root, target_dir)
    if in_tree:  # a committable hook carries no machine path: they go to .git/config instead
        hp.record_in_git_config(repo_root, checkout, recorded)
        checkout, recorded = "", ""
        notice = f"hooks dir {target_dir} is inside the working tree: machine paths kept in .git/config"
    # The knowledge-refresh blocks (agentteams.knowledge_hooks) go before the blocks that end in `exit`.
    kn = {"recorded_python": recorded, "from_git_config": in_tree}
    block = _render_env_guard_block() + _kn_block("pre-commit", checkout, **kn) + _render_hook_block(
        checkout, code_index_hook=code_index_hook, recorded_python=recorded, from_git_config=in_tree)
    existing = hook_path.read_text(encoding="utf-8") if hook_path.is_file() else None
    merged = _merge_hook_content(existing, block)

    push_path = target_dir / "pre-push"
    push_existing = push_path.read_text(encoding="utf-8") if push_path.is_file() else None
    push_merged = _merge_hook_content(push_existing, _kn_block("pre-push", checkout, **kn) + _render_pre_push_block(
        checkout, recorded_python=recorded, from_git_config=in_tree))
    _kn_install(target_dir, checkout, **kn)  # post-merge and post-rewrite
    from agentteams._local_ci_pre_push import configure_default_local_ci_pre_push
    configure_default_local_ci_pre_push(repo_root)
    if push_existing != push_merged:
        target_dir.mkdir(parents=True, exist_ok=True)
        push_path.write_text(push_merged, encoding="utf-8")
        push_path.chmod(0o755)

    if existing == merged:
        return InstallResult(action="unchanged", hook_path=hook_path, agentteams_path=at_path, notice=notice)

    action = "updated" if existing else "created"
    target_dir.mkdir(parents=True, exist_ok=True)
    hook_path.write_text(merged, encoding="utf-8")
    hook_path.chmod(0o755)
    return InstallResult(action=action, hook_path=hook_path, agentteams_path=at_path, notice=notice)


# ---------------------------------------------------------------------------
# Auto-install wiring (called from the generate/update success path)
# ---------------------------------------------------------------------------

def resolve_repo_root(args, fallback: Path) -> Path:
    """Resolve the git repository root for hook installation.

    Prefers an explicit ``--project`` (the canonical invocation passes
    ``--project . --output .github/agents``, so ``--output`` is NOT the repo
    root). Otherwise walks up from ``fallback`` (the resolved output/project
    path) to the nearest ancestor containing ``.git``.
    """
    if getattr(args, "project", None):
        return Path(args.project).resolve()
    start = fallback.resolve()
    for cand in (start, *start.parents):
        if (cand / ".git").exists():
            return cand
    return start


def maybe_install_git_hooks(args, project_root: Path) -> None:
    """Auto-install the pipeline-graph pre-commit hook after a successful build.

    Default-on (the commit-triggered map refresh is a standard agentteams
    feature); opt out with ``--no-git-hooks``. No-op when the target is not a
    git repository. Non-fatal: a hook-install failure never fails the build.
    Quiet unless the hook was actually created or updated.
    """
    if getattr(args, "no_git_hooks", False):
        return
    repo_root = resolve_repo_root(args, project_root)
    if not (repo_root / ".git").exists():
        return
    # Guard against a global core.hooksPath: auto-installing into a hooks dir
    # OUTSIDE this repo would silently run the hook for every repository. Skip
    # (with a note) on auto-install; an explicit --install-git-hooks still honours
    # the operator's configured path.
    hooks_dir = _resolve_hooks_dir(repo_root)
    try:
        _inside_repo = hooks_dir.is_relative_to(repo_root)
    except AttributeError:  # pragma: no cover - Python < 3.9
        _inside_repo = str(hooks_dir).startswith(str(repo_root))
    if not _inside_repo:
        print(
            f"  ℹ  Skipping auto-install of the pre-commit hook: git hooks resolve "
            f"outside this repo ({hooks_dir}) — likely a global core.hooksPath. "
            f"Run `agentteams --install-git-hooks` explicitly to install there.",
            file=sys.stderr,
        )
        return
    try:
        res = install_pre_commit_hook(
            repo_root, hooks_dir=hooks_dir,
            code_index_hook=getattr(args, "code_index_hook", False),
        )
    except (OSError, FileNotFoundError) as exc:  # never block a build on hooks
        print(f"  !  Git hook install skipped: {exc}", file=sys.stderr)
        return
    if res.action != "unchanged":
        print(f"  ✓  Pipeline-graph pre-commit hook {res.action}: {res.hook_path}")
    if res.notice:
        print(f"  i  {res.notice}")


def maybe_refresh_architecture_map(args, project_root: Path) -> None:
    """Regenerate the module-architecture map after a successful build/update.

    ``agentteams --update`` regenerates the *team* topology graph (md + SVGs) on
    every run, but the *module* architecture map was previously refreshed only by
    the ``*.py``-staged pre-commit hook or an explicit ``--refresh-architecture``.
    A repo whose Python changed via a fleet ``--update`` (rather than a hook-fired
    commit) would keep a stale ``architecture-*.svg`` indefinitely. This closes that
    gap by refreshing it alongside the topology graph, writing to the repo-root
    ``references/`` (the same location the hook and ``--refresh-architecture`` use —
    NOT the agent dir), so no divergent second copy is created.

    No-op (quietly) when the repo has no importable package. Non-fatal: a failure
    never fails the build. Deterministic + write-if-changed, so a run with no code
    change touches nothing.
    """
    repo_root = resolve_repo_root(args, project_root)
    try:
        res = refresh_architecture_graph(repo_root, stage=False)
    except (OSError, ImportError, ValueError) as exc:  # never block a build on this
        print(f"  !  Architecture map refresh skipped: {exc}", file=sys.stderr)
        return
    if res.changed and res.wrote:
        print(f"  ✓  Architecture map refreshed ({res.count} modules): {res.out_path}")


# ---------------------------------------------------------------------------
# Module entry point (invoked by the installed hook)
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    """Entry point for ``python -m agentteams.git_hooks``.

    ``--refresh --repo <root>`` regenerates the topology map (what the installed
    pre-commit hook calls). Exit code 0 on success, 1 on error. The refresh is
    intentionally quiet unless ``--verbose`` is passed.
    """
    import argparse

    parser = argparse.ArgumentParser(
        prog="python -m agentteams.git_hooks",
        description="Commit-triggered agent-team topology map refresh.",
    )
    parser.add_argument("--refresh", action="store_true",
                        help="Regenerate references/pipeline-graph.md from agent files on disk.")
    parser.add_argument("--refresh-architecture", action="store_true", dest="refresh_architecture",
                        help="Regenerate references/architecture-graph.md from the package's .py files.")
    parser.add_argument("--refresh-code-index", action="store_true", dest="refresh_code_index",
                        help="Refresh the gitignored code & API index cache (references/code-index/). "
                             "Not staged. Called by the optional --code-index-hook pre-commit warm-up.")
    parser.add_argument("--repo", metavar="DIR", default=".",
                        help="Repository root (default: current directory).")
    parser.add_argument("--dry-run", action="store_true",
                        help="Compare only; never write.")
    parser.add_argument("--verbose", action="store_true",
                        help="Print a one-line result summary.")
    args = parser.parse_args(argv)

    if not args.refresh and not args.refresh_architecture and not args.refresh_code_index:
        parser.error("nothing to do: pass --refresh, --refresh-architecture, and/or --refresh-code-index")

    repo_root = Path(args.repo).resolve()
    jobs = []
    if args.refresh:
        jobs.append(("pipeline-graph", "agents", refresh_pipeline_graph))
    if args.refresh_architecture:
        jobs.append(("architecture-graph", "modules", refresh_architecture_graph))
    if args.refresh_code_index:
        jobs.append(("code-index", "units", refresh_code_index))

    for label, unit, fn in jobs:
        try:
            result = fn(repo_root, dry_run=args.dry_run, stage=True)
        except (OSError, ImportError, ValueError) as exc:
            # CLI boundary: report cleanly rather than dumping a traceback. Narrow
            # set — file I/O (OSError) and the architecture build's parse/resolve
            # failures (ValueError/ImportError) — not a blanket catch.
            print(f"{label} refresh failed: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 1
        if args.verbose:
            verb = "would update" if (result.changed and args.dry_run) else result.reason
            print(f"{label}: {verb} ({result.count} {unit}) -> {result.out_path}")
    return 0


def redraw_graph_after_merge(output_dir: Path) -> None:
    """Redraw the pipeline graph from the agent files a merge-mode ``--update`` actually wrote.

    The graph rendered before the write overlays freshly rendered agents on the disk copies, but a merge keeps the
    on-disk front matter (an adopted agent's place in the orchestrator's ``agents:``, for one). So the pre-write graph
    described files that were never written, and dropped the adopted agents' edges (found by baseAgent: 13 lost, 6
    added). Rebuilding from disk afterwards is what ``--refresh-graph`` and the commit hook do, so the three agree.
    ``cli.generate`` calls this after the write and before the build log, so the logged hashes are the redrawn files'.

    Args:
        output_dir: The agents directory the update wrote.

    Returns:
        None.

    Raises:
        Nothing: a refresh failure is reported and the update's own result stands.
    """
    try:
        res = refresh_pipeline_graph(output_dir.parent.parent, agents_dir=output_dir, stage=False)
    except OSError as exc:  # I/O only: a program error must surface, not read as a skipped redraw
        print(f"  !  Could not redraw the pipeline graph from disk after the merge: {exc}", file=sys.stderr)
        return
    if res.wrote:
        print(f"  ✓  Pipeline graph redrawn from the merged files ({res.count} agents).")


if __name__ == "__main__":
    raise SystemExit(main())
