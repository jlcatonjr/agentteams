"""The memory index leaves gitignored files out, so a committed index carries no snippet of them.

An ignored report under ``references/`` used to be indexed because the ``references`` scan saw every ``*.md``; which
ignored files happened to exist at build time decided what the committed index held. Gitignored files are now left
out, except under ``workSummaries/`` and ``references/plans/`` (local, but the durable history the index serves) and
paths the manifest names. ``memory_index_include_ignored: true`` restores the old set, and outside git nothing
changes. When git gives no answer the sources are left as they were, with a notice.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

import build_team
from agentteams import memory_index_surfaces as mis
from agentteams.analyze import build_manifest

REPORT = "references/bridges/x/bridge-1.report.md"


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True)


def _project(root: Path, *, ignore: str | None = "**/bridge-*.report.md\nworkSummaries/\nreferences/plans/\nnotes/\n",
             repo: bool = True) -> Path:
    """A project with a policy, an ignored report, a work summary, a plan and a note; a git repo when *repo*."""
    for rel in ("references/policy.md", REPORT, "workSummaries/daily/d.md", "references/plans/p.plan.md",
                "notes/n.md"):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(f"# {rel}\n\nbody text\n", encoding="utf-8")
    (root / ".github" / "agents").mkdir(parents=True, exist_ok=True)
    if repo:
        _git(root, "init", "-q")
    if ignore is not None:
        (root / ".gitignore").write_text(ignore, encoding="utf-8")
    return root


def _rels(manifest: dict, root: Path, notes: list[str] | None = None) -> set[str]:
    sources = build_team._memory_index_sources({"existing_project_path": str(root), **manifest},
                                              root / ".github" / "agents", notes)
    return {p.relative_to(root).as_posix() for p in sources}


def test_gitignored_report_is_not_indexed(tmp_path: Path):
    root = _project(tmp_path)
    notes: list[str] = []
    rels = _rels({}, root, notes)
    assert REPORT not in rels and "references/policy.md" in rels
    assert notes == ["skipped 1 gitignored file(s); set memory_index_include_ignored: true to keep them, "
                     "or name them in memory_index_extra_files / memory_index_extra_dirs"]


def test_negative_control_the_same_report_not_ignored_is_indexed(tmp_path: Path):
    root = _project(tmp_path, ignore="unrelated/\n")
    notes: list[str] = []
    assert REPORT in _rels({}, root, notes) and notes == []


def test_a_tracked_file_matching_an_ignore_rule_stays(tmp_path: Path):
    root = _project(tmp_path, ignore=None)
    _git(root, "add", REPORT)
    (root / ".gitignore").write_text("**/bridge-*.report.md\n", encoding="utf-8")
    assert REPORT in _rels({}, root)  # git ignores untracked files only


def test_worksummaries_and_plans_stay_indexed_when_ignored(tmp_path: Path):
    root = _project(tmp_path)
    rels = _rels({}, root)
    assert {"workSummaries/daily/d.md", "references/plans/p.plan.md"} <= rels


def test_extra_dirs_opt_in_beats_gitignore(tmp_path: Path):
    root = _project(tmp_path)
    assert "notes/n.md" in _rels({"memory_index_extra_dirs": ["notes"]}, root)
    assert REPORT in _rels({"memory_index_extra_dirs": ["references/bridges/*/*.md"]}, root)
    assert REPORT in _rels({"memory_index_extra_files": [REPORT]}, root)
    assert REPORT not in _rels({"memory_index_extra_dirs": ["notes"]}, root)  # naming one path keeps only that one


def test_include_ignored_switch_restores_old_set(tmp_path: Path):
    root = _project(tmp_path / "repo")
    notes: list[str] = []
    switched = _rels({"memory_index_include_ignored": True}, root, notes)
    unfiltered = _rels({}, _project(tmp_path / "plain", repo=False))  # a sibling, outside the repository
    assert REPORT in switched and notes == [] and switched == unfiltered
    assert REPORT not in _rels({"memory_index_include_ignored": "true"}, root)  # only a JSON true counts


def test_non_git_project_is_unfiltered(tmp_path: Path):
    root = _project(tmp_path, repo=False)
    notes: list[str] = []
    assert REPORT in _rels({}, root, notes) and notes == []


def test_exclude_still_applies_after_the_filter(tmp_path: Path):
    root = _project(tmp_path)
    assert "references/policy.md" not in _rels({"memory_index_exclude": ["references/policy.md"]}, root)


@pytest.mark.parametrize("exc", [FileNotFoundError("git"), subprocess.TimeoutExpired("git", 10)])
def test_git_missing_or_hung_leaves_sources_unchanged_with_a_notice(tmp_path: Path, monkeypatch, exc):
    root = _project(tmp_path)

    def boom(*_a, **_k):
        raise exc

    monkeypatch.setattr(mis.subprocess, "run", boom)
    notes: list[str] = []
    assert REPORT in _rels({}, root, notes)
    assert len(notes) == 1 and "gitignored files were not left out (could not run git" in notes[0]


def test_a_hung_git_is_killed_at_the_timeout(tmp_path: Path, monkeypatch):
    root = _project(tmp_path)
    fake = tmp_path / "bin"
    fake.mkdir()
    (fake / "git").write_text("#!/bin/sh\nexec /bin/sleep 30\n", encoding="utf-8")
    (fake / "git").chmod(0o755)
    monkeypatch.setenv("PATH", str(fake))
    monkeypatch.setattr(mis, "_GIT_TIMEOUT_S", 0.5)
    notes: list[str] = []
    assert REPORT in _rels({}, root, notes) and "TimeoutExpired" in notes[0]


def test_a_broken_repository_leaves_sources_unchanged_with_a_notice(tmp_path: Path):
    root = _project(tmp_path, repo=False)
    (root / ".git").write_text("gitdir: /nonexistent/worktree\n", encoding="utf-8")
    notes: list[str] = []
    assert REPORT in _rels({}, root, notes)
    assert len(notes) == 1 and "git check-ignore failed" in notes[0]


def test_the_repository_cannot_run_code_and_the_environment_cannot_redirect_git(tmp_path: Path, monkeypatch):
    root = _project(tmp_path)
    marker = tmp_path / "ran"
    script = tmp_path / "fsmon.sh"
    script.write_text(f"#!/bin/sh\ntouch {marker}\n", encoding="utf-8")
    script.chmod(0o755)
    _git(root, "config", "core.fsmonitor", str(script))
    other = _project(tmp_path / "other", ignore="unrelated/\n")
    monkeypatch.setenv("GIT_DIR", str(other / ".git"))
    monkeypatch.setenv("GIT_WORK_TREE", str(other))
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "core.excludesFile")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", os.devnull)
    assert REPORT not in _rels({}, root)
    assert not marker.exists()


def test_the_build_report_names_the_skip(tmp_path: Path, capsys, monkeypatch):
    from agentteams.cli import artifacts

    monkeypatch.setattr(artifacts, "_validate_memory_index_bytes", lambda *_a, **_k: None)  # no jsonschema needed
    root = _project(tmp_path)
    build_team._write_memory_index({"existing_project_path": str(root), "project_name": "P"}, root / ".github" / "agents")
    assert "Memory index: skipped 1 gitignored file(s)" in capsys.readouterr().out


def test_the_switch_reaches_the_manifest_only_as_true():
    base = {"project_goal": "x" * 20, "project_name": "P"}
    assert build_manifest({**base, "memory_index_include_ignored": True})["memory_index_include_ignored"] is True
    assert "memory_index_include_ignored" not in build_manifest({**base, "memory_index_include_ignored": "true"})
    assert "memory_index_include_ignored" not in build_manifest(base)


def test_an_index_built_with_the_ignored_files_reads_stale_afterwards(tmp_path: Path):
    from agentteams.memory_index import build_memory_index, index_staleness

    root = _project(tmp_path)
    out = root / ".github" / "agents"
    old = build_memory_index(build_team._memory_index_sources(
        {"existing_project_path": str(root), "memory_index_include_ignored": True}, out), root=root)
    now = build_team._memory_index_sources({"existing_project_path": str(root)}, out)
    assert "source file(s); there are" in index_staleness(old, now, root=root, complete_sources=True)
