"""Tests for agentteams.git_hooks — commit-triggered pipeline-graph refresh.

Covers the two public capabilities (refresh + install), the determinism
guarantee that lets a disk-built refresh reproduce the render-pipeline output,
and the CLI/auto-install wiring.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

from agentteams import git_hooks as gh
from agentteams import graph as _graph

EXAMPLES = Path(__file__).parent.parent / "examples"
_EXAMPLE_AGENTS = EXAMPLES / "software-project" / "expected"
_EXAMPLE_GRAPH = _EXAMPLE_AGENTS / "references" / "pipeline-graph.md"
_EXAMPLE_GRAPH_SVG = _EXAMPLE_AGENTS / "references" / "pipeline-graph.svg"
_EXAMPLE_GRAPH_HANDOFF_SVG = _EXAMPLE_AGENTS / "references" / "pipeline-handoffs.svg"


def _has_git() -> bool:
    return shutil.which("git") is not None


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)


def _make_repo(tmp_path: Path, *, agents_subdir: str = ".github/agents") -> Path:
    """Create a git repo with the example agent files under an agents dir."""
    repo = tmp_path / "repo"
    agents = repo / agents_subdir
    agents.mkdir(parents=True)
    for p in _EXAMPLE_AGENTS.glob("*.agent.md"):
        shutil.copy(p, agents / p.name)
    if _has_git():
        _git(repo, "init", "-q")
        _git(repo, "config", "user.email", "t@t.co")
        _git(repo, "config", "user.name", "t")
    return repo


# ---------------------------------------------------------------------------
# Refresh
# ---------------------------------------------------------------------------

def test_refresh_creates_graph_when_missing(tmp_path):
    repo = _make_repo(tmp_path)
    result = gh.refresh_pipeline_graph(repo)
    assert result.wrote and result.changed
    assert result.count == 24
    assert (repo / ".github" / "agents" / "references" / "pipeline-graph.md").is_file()


def test_refresh_writes_pipeline_to_agent_dir_not_repo_root(tmp_path):
    """Pipeline graph lives in the agent dir's references/ (matching emit) — never repo-root."""
    repo = _make_repo(tmp_path)
    gh.refresh_pipeline_graph(repo)
    agref = repo / ".github" / "agents" / "references"
    assert (agref / "pipeline-graph.svg").is_file()
    assert (agref / "pipeline-handoffs.svg").is_file()
    # No repo-root duplicate is created.
    assert not (repo / "references" / "pipeline-graph.md").exists()
    assert not (repo / "references" / "pipeline-graph.svg").exists()


def test_refresh_stage_stages_agent_dir_pipeline(tmp_path):
    """stage=True git-adds the agent-dir pipeline files (so the hook commits them)."""
    if not _has_git():
        pytest.skip("git required")
    repo = _make_repo(tmp_path)
    gh.refresh_pipeline_graph(repo, stage=True)
    staged = _git(repo, "diff", "--cached", "--name-only").stdout
    assert ".github/agents/references/pipeline-graph.svg" in staged
    assert ".github/agents/references/pipeline-handoffs.svg" in staged


def test_refresh_is_idempotent(tmp_path):
    repo = _make_repo(tmp_path)
    gh.refresh_pipeline_graph(repo)
    second = gh.refresh_pipeline_graph(repo)
    assert not second.changed and not second.wrote
    assert second.reason == "already current"


def test_refresh_output_is_fence_wrapped(tmp_path):
    repo = _make_repo(tmp_path)
    gh.refresh_pipeline_graph(repo)
    text = (repo / ".github" / "agents" / "references" / "pipeline-graph.md").read_text()
    assert text.startswith("<!-- AGENTTEAMS:BEGIN content v=1 -->")
    assert text.rstrip().endswith("<!-- AGENTTEAMS:END content -->")


def test_refresh_reproduces_pipeline_golden_byte_for_byte(tmp_path):
    """A disk-built refresh must equal what the render pipeline committed."""
    repo = _make_repo(tmp_path)
    (repo / ".github" / "agents" / "references").mkdir(parents=True, exist_ok=True)
    _agref = repo / ".github" / "agents" / "references"
    shutil.copy(_EXAMPLE_GRAPH, _agref / "pipeline-graph.md")
    shutil.copy(_EXAMPLE_GRAPH_SVG, _agref / "pipeline-graph.svg")
    shutil.copy(_EXAMPLE_GRAPH_HANDOFF_SVG, _agref / "pipeline-handoffs.svg")
    result = gh.refresh_pipeline_graph(repo)
    # Golden is the pipeline output (md + svg); refresh must not want to change either.
    assert not result.changed, "hook refresh diverges from --update output"


def test_refresh_no_agent_files_is_graceful(tmp_path):
    repo = tmp_path / "empty"
    repo.mkdir()
    result = gh.refresh_pipeline_graph(repo)
    assert not result.changed and not result.wrote
    assert result.source is None
    assert "no agent files" in result.reason


def test_refresh_dry_run_does_not_write(tmp_path):
    repo = _make_repo(tmp_path)
    result = gh.refresh_pipeline_graph(repo, dry_run=True)
    assert result.changed and not result.wrote
    assert not (repo / ".github" / "agents" / "references" / "pipeline-graph.md").exists()


def test_refresh_excludes_backup_ghost_agents(tmp_path):
    """Agents under .agentteams-backups/ must not become graph nodes."""
    repo = _make_repo(tmp_path)
    backup = repo / ".github" / "agents" / ".agentteams-backups" / "20260101-000000"
    backup.mkdir(parents=True)
    shutil.copy(_EXAMPLE_AGENTS / "cleanup.agent.md", backup / "stale-ghost.agent.md")
    gh.refresh_pipeline_graph(repo)
    text = (repo / ".github" / "agents" / "references" / "pipeline-graph.md").read_text()
    assert "stale-ghost" not in text
    assert "stale_ghost" not in text


def test_refresh_preserves_project_name_from_existing_h1(tmp_path):
    repo = _make_repo(tmp_path)
    graph_path = repo / ".github" / "agents" / "references" / "pipeline-graph.md"
    graph_path.parent.mkdir(exist_ok=True)
    graph_path.write_text(
        "<!-- AGENTTEAMS:BEGIN content v=1 -->\n"
        "# CustomName — Agent Team Topology\n\n"
        "<!-- AGENTTEAMS:END content -->\n"
    )
    gh.refresh_pipeline_graph(repo)
    assert "# CustomName — Agent Team Topology" in graph_path.read_text()


def test_refresh_prefers_github_over_claude_agents(tmp_path):
    repo = _make_repo(tmp_path)
    # Add a .claude/agents dir too; .github/agents should win.
    claude = repo / ".claude" / "agents"
    claude.mkdir(parents=True)
    shutil.copy(_EXAMPLE_AGENTS / "orchestrator.agent.md", claude / "orchestrator.agent.md")
    result = gh.refresh_pipeline_graph(repo)
    assert result.source == (repo / ".github" / "agents").resolve()


# ---------------------------------------------------------------------------
# Determinism (the guarantee the hook relies on)
# ---------------------------------------------------------------------------

def test_graph_output_is_order_independent():
    files = sorted(_EXAMPLE_AGENTS.glob("*.agent.md"))
    from agentteams import emit
    fm_fwd = {p.name: p.read_text() for p in files}
    fm_rev = {p.name: p.read_text() for p in reversed(files)}
    name = _graph.infer_project_name(fm_fwd)
    out_fwd = emit._normalize_generated_content(
        "references/pipeline-graph.md",
        _graph.generate_graph_document(fm_fwd, project_name=name),
    )
    out_rev = emit._normalize_generated_content(
        "references/pipeline-graph.md",
        _graph.generate_graph_document(fm_rev, project_name=name),
    )
    assert out_fwd == out_rev


def test_ordered_edges_are_sorted_by_source_then_kind_then_target():
    fm = {p.name: p.read_text() for p in _EXAMPLE_AGENTS.glob("*.agent.md")}
    graph = _graph.build_graph(fm, project_name="X")
    edges = graph.ordered_edges()
    keys = [
        (e.source, 0 if e.edge_type == "handoff" else 1, e.target, e.label or "")
        for e in edges
    ]
    assert keys == sorted(keys)


def test_load_from_disk_skips_dot_dirs(tmp_path):
    agents = tmp_path / "agents"
    agents.mkdir()
    shutil.copy(_EXAMPLE_AGENTS / "orchestrator.agent.md", agents / "orchestrator.agent.md")
    hidden = agents / ".agentteams-backups"
    hidden.mkdir()
    shutil.copy(_EXAMPLE_AGENTS / "cleanup.agent.md", hidden / "ghost.agent.md")
    fm = _graph.load_from_disk(agents)
    assert "orchestrator.agent.md" in fm
    assert not any(".agentteams-backups" in k for k in fm)


# ---------------------------------------------------------------------------
# Architecture-map refresh
# ---------------------------------------------------------------------------

def _make_pkg_repo(tmp_path: Path) -> Path:
    """A git repo with a small importable package to map."""
    repo = tmp_path / "pkgrepo"
    pkg = repo / "mypkg"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("")
    (pkg / "core.py").write_text("import os\nimport json\n")
    (pkg / "api.py").write_text("from mypkg import core\nimport sys\n")
    (pkg / "util.py").write_text("from . import core\nimport requests\n")
    if _has_git():
        _git(repo, "init", "-q")
    return repo


def test_refresh_architecture_creates_map(tmp_path):
    repo = _make_pkg_repo(tmp_path)
    result = gh.refresh_architecture_graph(repo)
    assert result.wrote and result.changed
    assert result.count == 4  # __init__, core, api, util
    out = repo / "references" / "architecture-graph.md"
    assert out.is_file()
    text = out.read_text()
    assert "Repository Architecture Map" in text
    assert "mypkg.core" in text


def test_refresh_architecture_is_idempotent(tmp_path):
    repo = _make_pkg_repo(tmp_path)
    gh.refresh_architecture_graph(repo)
    second = gh.refresh_architecture_graph(repo)
    assert not second.changed and not second.wrote


def test_refresh_architecture_fence_wrapped(tmp_path):
    repo = _make_pkg_repo(tmp_path)
    gh.refresh_architecture_graph(repo)
    text = (repo / "references" / "architecture-graph.md").read_text()
    assert text.startswith("<!-- AGENTTEAMS:BEGIN content v=1 -->")
    assert text.rstrip().endswith("<!-- AGENTTEAMS:END content -->")


def test_refresh_architecture_detects_external_deps(tmp_path):
    repo = _make_pkg_repo(tmp_path)
    gh.refresh_architecture_graph(repo)
    text = (repo / "references" / "architecture-graph.md").read_text()
    assert "requests" in text          # third-party, listed
    assert "`os`" not in text          # stdlib, excluded from external deps


def test_refresh_architecture_no_package_is_graceful(tmp_path):
    repo = tmp_path / "nopkg"
    repo.mkdir()
    (repo / "loose.py").write_text("x = 1\n")  # no __init__.py anywhere
    result = gh.refresh_architecture_graph(repo)
    assert not result.changed and result.source is None
    assert "no importable package" in result.reason


def test_maybe_refresh_architecture_map_on_update_writes_repo_root(tmp_path):
    """The --update hook writes architecture SVGs to repo-root/references (F1b).

    Regression guard: the module map must be refreshed by the build/update path
    (not only the *.py pre-commit hook), and it must land in the REPO-ROOT
    references dir — the same place the hook and --refresh-architecture write — so
    no divergent agent-dir copy is created.
    """
    import types
    repo = _make_pkg_repo(tmp_path)
    args = types.SimpleNamespace(project=str(repo))
    gh.maybe_refresh_architecture_map(args, repo)
    for name in ("architecture-graph.svg", "architecture-modules.svg", "architecture-graph.md"):
        assert (repo / "references" / name).is_file(), f"{name} not written to repo-root references"
    # No agent-dir copy was created.
    assert not (repo / ".github" / "agents" / "references" / "architecture-graph.svg").exists()
    # Idempotent: a second call with no code change rewrites nothing.
    svg_before = (repo / "references" / "architecture-graph.svg").read_text()
    gh.maybe_refresh_architecture_map(args, repo)
    assert (repo / "references" / "architecture-graph.svg").read_text() == svg_before


def test_maybe_refresh_architecture_map_no_package_is_quiet(tmp_path):
    """No importable package → no files written, no crash."""
    import types
    repo = tmp_path / "nopkg2"
    repo.mkdir()
    (repo / "loose.py").write_text("x = 1\n")
    gh.maybe_refresh_architecture_map(types.SimpleNamespace(project=str(repo)), repo)
    assert not (repo / "references" / "architecture-graph.svg").exists()


# ---------------------------------------------------------------------------
# Hook block rendering
# ---------------------------------------------------------------------------

def test_hook_block_has_sentinels_and_baked_path():
    block = gh._render_hook_block("/opt/agentteams")
    assert gh._HOOK_BEGIN in block and gh._HOOK_END in block
    assert "_at_pp=/opt/agentteams" in block
    assert 'PYTHONPATH="$_at_pp${PYTHONPATH:+:$PYTHONPATH}"' in block
    assert "_at_run -m agentteams.git_hooks --refresh" in block
    # The refresh clauses are non-blocking: each refresh runs as an `if` condition (a failure takes the
    # warning branch), and each staging step swallows its own failure.
    lines = block.splitlines()
    for flag in ("--refresh --repo", "--refresh-architecture --repo"):
        (line,) = [ln for ln in lines if flag in ln and "agentteams.git_hooks" in ln]
        assert line.strip().startswith("if ") and line.rstrip().endswith("; then"), line
    adds = [ln for ln in lines if 'git -C "$_at_root" add' in ln]
    assert len(adds) == 2 and all(ln.rstrip().endswith("|| true") for ln in adds), adds


def test_hook_block_fires_only_on_staged_agent_files():
    block = gh._render_hook_block("/x")
    # The guard is scoped to the canonical .github/agents or .claude/agents dirs
    # (not e.g. docs/agents/), restricting the topology refresh to real agents.
    assert r"grep -qE '(^|/)\.(github|claude)/agents/[^/]*\.agent\.md$'" in block
    assert "--cached --name-only" in block


def test_hook_block_has_architecture_guard():
    block = gh._render_hook_block("/x")
    # A second guard refreshes the architecture map on any staged .py change.
    assert r"grep -qE '\.py$'" in block
    assert "--refresh-architecture" in block
    assert "architecture-graph.md" in block


def test_hook_block_warns_on_refresh_failure():
    # A failed refresh must surface an actionable stderr warning instead of
    # silently leaving the map stale — but without asserting a specific cause.
    block = gh._render_hook_block("/x")
    assert 'echo "agentteams: pipeline-graph refresh failed' in block
    assert 'echo "agentteams: architecture-graph refresh failed' in block
    assert ">&2" in block                # warning goes to stderr
    assert "--refresh-graph" in block     # tells the user how to refresh manually
    # still non-blocking: the block restores the prior exit status
    assert "exit $_at_rc" in block


def test_hook_block_preserves_prior_exit_status():
    # The block must capture $? on entry and restore it on exit so appending it
    # after a pre-existing hook cannot mask that hook's failing status.
    block = gh._render_hook_block("/x")
    assert block.split("\n")[1] == "_at_rc=$?"     # first line after BEGIN
    assert "exit $_at_rc" in block


def test_merge_repairs_orphan_begin_without_end():
    # A truncated install (BEGIN, no END) must not leave an unbalanced `if`.
    corrupt = "#!/bin/sh\necho keep\n" + gh._HOOK_BEGIN + "\nif true; then\n"
    merged = gh._merge_hook_content(corrupt, gh._render_hook_block("/x"))
    assert merged.count(gh._HOOK_BEGIN) == 1
    assert merged.count(gh._HOOK_END) == 1
    assert "echo keep" in merged
    assert "if true; then\n# <<<" not in merged   # orphan body removed


def test_merge_dedups_multiple_blocks():
    twice = gh._merge_hook_content("#!/bin/sh\n", gh._render_hook_block("/OLDPATH1"))
    twice = twice + "\n" + gh._render_hook_block("/OLDPATH2")   # two blocks now
    assert twice.count(gh._HOOK_BEGIN) == 2
    merged = gh._merge_hook_content(twice, gh._render_hook_block("/NEWPATH"))
    assert merged.count(gh._HOOK_BEGIN) == 1
    assert "/NEWPATH" in merged
    assert "/OLDPATH1" not in merged and "/OLDPATH2" not in merged


def test_hooks_dir_fallback_parses_git_file_pointer(tmp_path):
    # Worktree/submodule: .git is a "gitdir: <path>" file, not a directory.
    repo = tmp_path / "wt"
    repo.mkdir()
    real_gitdir = tmp_path / "realgit" / "worktrees" / "wt"
    real_gitdir.mkdir(parents=True)
    (repo / ".git").write_text(f"gitdir: {real_gitdir}\n")
    hd = gh._hooks_dir_fallback(repo)
    assert hd == real_gitdir / "hooks"


def test_merge_hook_creates_fresh_when_absent():
    merged = gh._merge_hook_content(None, gh._render_hook_block("/x"))
    assert merged.startswith("#!/bin/sh\n")
    assert gh._HOOK_BEGIN in merged


def test_merge_hook_appends_and_preserves_existing_body():
    existing = "#!/bin/sh\necho pre-existing-guard\n"
    merged = gh._merge_hook_content(existing, gh._render_hook_block("/x"))
    assert "pre-existing-guard" in merged
    assert gh._HOOK_BEGIN in merged
    assert merged.index("pre-existing-guard") < merged.index(gh._HOOK_BEGIN)


def test_merge_hook_replaces_existing_block_in_place():
    first = gh._merge_hook_content("#!/bin/sh\necho x\n", gh._render_hook_block("/old"))
    second = gh._merge_hook_content(first, gh._render_hook_block("/new"))
    assert second.count(gh._HOOK_BEGIN) == 1  # not duplicated
    assert "/new" in second and "/old" not in second
    assert "echo x" in second  # body preserved


# ---------------------------------------------------------------------------
# Install
# ---------------------------------------------------------------------------

@pytest.mark.skipif(not _has_git(), reason="git not available")
def test_install_creates_executable_hook(tmp_path):
    repo = _make_repo(tmp_path)
    result = gh.install_pre_commit_hook(repo, agentteams_path="/opt/agentteams")
    assert result.action == "created"
    assert result.hook_path.is_file()
    assert os.access(result.hook_path, os.X_OK)


@pytest.mark.skipif(not _has_git(), reason="git not available")
def test_install_is_idempotent(tmp_path):
    repo = _make_repo(tmp_path)
    gh.install_pre_commit_hook(repo, agentteams_path="/opt/agentteams")
    second = gh.install_pre_commit_hook(repo, agentteams_path="/opt/agentteams")
    assert second.action == "unchanged"


@pytest.mark.skipif(not _has_git(), reason="git not available")
def test_install_merges_into_existing_hook(tmp_path):
    repo = _make_repo(tmp_path)
    hook = gh._resolve_hooks_dir(repo) / "pre-commit"
    hook.parent.mkdir(parents=True, exist_ok=True)
    hook.write_text("#!/bin/sh\necho other-tooling\n")
    result = gh.install_pre_commit_hook(repo, agentteams_path="/opt/agentteams")
    assert result.action == "updated"
    body = hook.read_text()
    assert "other-tooling" in body and gh._HOOK_BEGIN in body


def test_install_raises_for_non_git_dir(tmp_path):
    plain = tmp_path / "not-a-repo"
    plain.mkdir()
    with pytest.raises(FileNotFoundError):
        gh.install_pre_commit_hook(plain, agentteams_path="/x")


@pytest.mark.skipif(not _has_git(), reason="git not available")
def test_auto_install_skips_global_hookspath(tmp_path, monkeypatch, capsys):
    """A hooks dir OUTSIDE the repo (global core.hooksPath) must not auto-install."""
    repo = _make_repo(tmp_path)
    outside = tmp_path / "global-hooks"
    outside.mkdir()
    monkeypatch.setattr(gh, "_resolve_hooks_dir", lambda _r: outside)

    class _Args:
        no_git_hooks = False
        project = str(repo)

    gh.maybe_install_git_hooks(_Args(), repo)
    assert not (outside / "pre-commit").exists()
    assert "outside this repo" in capsys.readouterr().err


# ---------------------------------------------------------------------------
# End-to-end: the installed hook fires on a real commit
# ---------------------------------------------------------------------------

def _no_agent_markers(monkeypatch) -> None:
    """Commit as a terminal would: the suite itself may run inside an agent host that sets these (bl48-35)."""
    from agentteams.update_lock import INVOKER_ENV_MARKERS

    for name, _ in INVOKER_ENV_MARKERS:
        monkeypatch.delenv(name, raising=False)


@pytest.mark.skipif(not _has_git(), reason="git not available")
def test_installed_hook_refreshes_and_stages_on_commit(tmp_path, monkeypatch):
    _no_agent_markers(monkeypatch)
    repo = _make_repo(tmp_path)
    gh.install_pre_commit_hook(
        repo, agentteams_path=str(Path(_graph.__file__).resolve().parent.parent)
    )
    _git(repo, "add", ".github/agents")
    commit = _git(repo, "commit", "-m", "add agents")
    assert commit.returncode == 0, commit.stderr
    # The hook should have generated and staged pipeline-graph.md into the commit.
    tracked = _git(repo, "ls-files", ".github/agents/references/pipeline-graph.md").stdout.strip()
    assert tracked == ".github/agents/references/pipeline-graph.md"
    assert _git(repo, "status", "--porcelain").stdout.strip() == ""


# ---------------------------------------------------------------------------
# CLI dispatch + auto-install
# ---------------------------------------------------------------------------

@pytest.mark.skipif(not _has_git(), reason="git not available")
def test_cli_refresh_graph_and_install(tmp_path):
    import build_team
    repo = _make_repo(tmp_path)
    rc = build_team.main(["--install-git-hooks", "--output", str(repo)])
    assert rc == 0
    assert (gh._resolve_hooks_dir(repo) / "pre-commit").is_file()
    rc = build_team.main(["--refresh-graph", "--output", str(repo)])
    assert rc == 0
    assert (repo / ".github" / "agents" / "references" / "pipeline-graph.md").is_file()


# ---------------------------------------------------------------------------
# Env-file guard (blocking, separate block before the non-blocking refresh)
# ---------------------------------------------------------------------------

def _guarded_repo(tmp_path: Path, body: str | None = None) -> tuple[Path, Path]:
    repo = tmp_path / "envrepo"
    repo.mkdir()
    _git(repo, "init", "-q")
    _git(repo, "config", "user.email", "t@t.co")
    _git(repo, "config", "user.name", "t")
    hooks = repo / ".git" / "hooks"
    hooks.mkdir(parents=True, exist_ok=True)
    if body is not None:
        (hooks / "pre-commit").write_text(body)
    gh.install_pre_commit_hook(repo, agentteams_path=str(Path(gh.__file__).parent.parent), hooks_dir=hooks)
    return repo, hooks / "pre-commit"


def _commit(repo: Path, name: str, text: str = "x\n") -> subprocess.CompletedProcess:
    (repo / name).parent.mkdir(parents=True, exist_ok=True)
    (repo / name).write_text(text)
    _git(repo, "add", "-f", name)
    return _git(repo, "commit", "-q", "-m", f"add {name}")


def test_env_guard_block_has_sentinels_and_restores_status():
    block = gh._render_env_guard_block()
    assert block.startswith(gh._ENV_GUARD_BEGIN + "\n_at_env_rc=$?\n")
    assert block.rstrip().endswith(gh._ENV_GUARD_END)
    assert "(exit $_at_env_rc)" in block
    assert "--diff-filter=ACMR" in block       # deletions (git rm --cached) pass


@pytest.mark.skipif(not _has_git(), reason="git not available")
def test_install_puts_guard_before_refresh_block_which_stays_last(tmp_path):
    _, hook = _guarded_repo(tmp_path, "#!/bin/sh\necho user-body\n")
    text = hook.read_text()
    assert text.index("user-body") < text.index(gh._ENV_GUARD_BEGIN) < text.index(gh._HOOK_BEGIN)
    assert text.rstrip().endswith(gh._HOOK_END)
    # re-install is idempotent and never duplicates either block
    gh.install_pre_commit_hook(hook.parent.parent.parent, agentteams_path=str(Path(gh.__file__).parent.parent),
                               hooks_dir=hook.parent)
    again = hook.read_text()
    assert again.count(gh._ENV_GUARD_BEGIN) == 1 and again.count(gh._HOOK_BEGIN) == 1


@pytest.mark.skipif(not _has_git(), reason="git not available")
@pytest.mark.parametrize("name", [".env", ".env.production", "frontend/.env.local", "deploy/app.env"])
def test_env_guard_refuses_env_files(tmp_path, name):
    repo, _ = _guarded_repo(tmp_path)
    result = _commit(repo, name)
    assert result.returncode != 0
    assert "refusing to commit env file" in result.stderr and name in result.stderr


@pytest.mark.skipif(not _has_git(), reason="git not available")
@pytest.mark.parametrize("name", [".env.example", ".env.sample", "deploy/app.env.template", "dev.example.env",
                                  ".envrc", "environment.yml", "README.md"])
def test_env_guard_allows_placeholders_and_non_env_files(tmp_path, name):
    repo, _ = _guarded_repo(tmp_path)
    assert _commit(repo, name).returncode == 0


@pytest.mark.skipif(not _has_git(), reason="git not available")
def test_env_guard_allows_untracking_commit(tmp_path):
    repo, hook = _guarded_repo(tmp_path)
    hook.chmod(0o644)                       # seed a tracked .env with the hook disabled
    assert _commit(repo, ".env.production").returncode == 0
    hook.chmod(0o755)
    _git(repo, "rm", "-q", "--cached", ".env.production")
    assert _git(repo, "commit", "-q", "-m", "untrack").returncode == 0


@pytest.mark.skipif(not _has_git(), reason="git not available")
def test_env_guard_does_not_mask_prior_failing_body(tmp_path):
    # A pre-existing body that ends in a failing command must still fail the hook.
    repo, hook = _guarded_repo(tmp_path, "#!/bin/sh\nfalse\n")
    proc = subprocess.run(["sh", str(hook)], cwd=repo, capture_output=True, text=True)
    assert proc.returncode != 0



@pytest.mark.skipif(not _has_git(), reason="git not available")
def test_env_guard_catches_non_ascii_path(tmp_path):
    # core.quotePath would print "caf\303\251/.env", which the basename match would miss.
    repo, _ = _guarded_repo(tmp_path)
    _git(repo, "config", "core.quotePath", "true")
    result = _commit(repo, "café/.env")
    assert result.returncode != 0 and "refusing to commit env file" in result.stderr


# ---------------------------------------------------------------------------
# bl48-35: an agent session's commit does not sweep working-tree maps into it
# ---------------------------------------------------------------------------

def _agent_pkg_repo(tmp_path: Path, monkeypatch) -> Path:
    _no_agent_markers(monkeypatch)
    repo = _make_pkg_repo(tmp_path)
    _git(repo, "config", "user.email", "t@t.co")
    _git(repo, "config", "user.name", "t")
    gh.install_pre_commit_hook(repo, agentteams_path=str(Path(gh.__file__).resolve().parent.parent))
    return repo


def _commit_py(repo: Path) -> subprocess.CompletedProcess:
    _git(repo, "add", "mypkg")
    return _git(repo, "commit", "-q", "-m", "add pkg")


_MAP = "references/architecture-graph.md"


def _markers() -> tuple[tuple[str, str], ...]:
    from agentteams.update_lock import INVOKER_ENV_MARKERS

    return INVOKER_ENV_MARKERS


@pytest.mark.skipif(not _has_git(), reason="git not available")
@pytest.mark.parametrize("name, invoker", _markers())
def test_hook_skips_map_staging_under_an_agent_marker(tmp_path, monkeypatch, name, invoker):
    repo = _agent_pkg_repo(tmp_path, monkeypatch)
    monkeypatch.setenv(name, "1")
    result = _commit_py(repo)
    assert result.returncode == 0, result.stderr
    assert f"map refresh skipped in an agent session ({invoker})" in result.stderr
    assert _git(repo, "ls-files", _MAP).stdout.strip() == ""


@pytest.mark.skipif(not _has_git(), reason="git not available")
def test_an_empty_marker_does_not_skip(tmp_path, monkeypatch):
    # A marker variable that is set but empty is not an agent session: the map is staged as usual.
    repo = _agent_pkg_repo(tmp_path, monkeypatch)
    monkeypatch.setenv("CLAUDECODE", "")
    result = _commit_py(repo)
    assert result.returncode == 0, result.stderr
    assert "map refresh skipped" not in result.stderr
    assert _git(repo, "ls-files", _MAP).stdout.strip() == _MAP


@pytest.mark.skipif(not _has_git(), reason="git not available")
def test_hook_stages_maps_without_a_marker(tmp_path, monkeypatch):
    # Negative control: a terminal commit still stages the map (the behaviour before bl48-35).
    repo = _agent_pkg_repo(tmp_path, monkeypatch)
    result = _commit_py(repo)
    assert result.returncode == 0, result.stderr
    assert "map refresh skipped" not in result.stderr
    assert _git(repo, "ls-files", _MAP).stdout.strip() == _MAP


@pytest.mark.skipif(not _has_git(), reason="git not available")
def test_hook_agent_refresh_opt_in(tmp_path, monkeypatch):
    repo = _agent_pkg_repo(tmp_path, monkeypatch)
    _git(repo, "config", "agentteams.hookAgentRefresh", "true")
    monkeypatch.setenv("GOOSE_SESSION_ID", "x")
    result = _commit_py(repo)
    assert result.returncode == 0, result.stderr
    assert "map refresh skipped" not in result.stderr
    assert _git(repo, "ls-files", _MAP).stdout.strip() == _MAP


@pytest.mark.skipif(not _has_git(), reason="git not available")
def test_env_guard_still_blocks_in_an_agent_session(tmp_path, monkeypatch):
    repo, _ = _guarded_repo(tmp_path)
    monkeypatch.setenv("CLAUDECODE", "1")
    result = _commit(repo, ".env")
    assert result.returncode != 0 and "refusing to commit env file" in result.stderr


def test_marker_list_matches_update_lock():
    from agentteams.update_lock import INVOKER_ENV_MARKERS

    block = gh._render_hook_block("/x")
    for name, invoker in INVOKER_ENV_MARKERS:
        assert f'"${{{name}:-}}"' in block and f"_at_agent={invoker}" in block, name


def test_write_if_changed_keeps_the_file_mode_and_leaves_no_temp_file(tmp_path: Path, monkeypatch) -> None:
    """The write goes through an exclusively created temp file and a rename (a planted name is never followed),
    keeps an existing file's mode, and cleans up when the write fails."""
    target = tmp_path / "references" / "pipeline-graph.md"
    assert gh._write_if_changed(target, "one\n", dry_run=False) == (True, True)
    target.chmod(0o600)
    assert gh._write_if_changed(target, "two\n", dry_run=False) == (True, True)
    assert target.read_text(encoding="utf-8") == "two\n" and (target.stat().st_mode & 0o777) == 0o600
    assert gh._write_if_changed(target, "two\n", dry_run=False) == (False, False)
    assert sorted(p.name for p in target.parent.iterdir()) == ["pipeline-graph.md"]

    def boom(self, mode):  # the step after the content is written
        raise OSError("disk full")

    monkeypatch.setattr(Path, "chmod", boom)
    with pytest.raises(OSError):
        gh._write_if_changed(target, "three\n", dry_run=False)
    assert target.read_text(encoding="utf-8") == "two\n"
    assert sorted(p.name for p in target.parent.iterdir()) == ["pipeline-graph.md"]
