"""The memory index leaves gitignored files out, so a committed index carries no snippet of them.

An ignored report under ``references/`` used to be indexed because the ``references`` scan saw every ``*.md``; which
ignored files happened to exist at build time decided what the committed index held. Inside a git repository,
gitignored files are now left out, except under ``workSummaries/`` and ``references/plans/`` (local, but the durable
history the index serves) and the exact files in ``memory_index_extra_files``. A file is kept only when its path and
its real path both pass. A file git cannot classify (beyond a symlinked folder, inside a nested repository, or any
file when git gives no answer) is left out. ``memory_index_include_ignored: true`` restores the old set, and outside
git nothing changes.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

import build_team
from agentteams import git_exec
from agentteams import memory_index_surfaces as mis
from agentteams.analyze import build_manifest

REPORT = "references/bridges/x/bridge-1.report.md"
SECRET = "restricted-snippet-zq7"
_ID = ("-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false",
       "-c", "protocol.file.allow=always")


@pytest.fixture(autouse=True)
def _isolated_git_config(monkeypatch):
    """The git commands these tests run read no global or system config. The code under test drops both variables
    (``git_exec.scrubbed_env``), so this cannot mask that; ``test_injected_config_is_dropped`` checks it."""
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", *_ID, "-C", str(root), *args], check=True, capture_output=True)


def _project(root: Path, *, ignore: str | None = "**/bridge-*.report.md\nworkSummaries/\nreferences/plans/\nnotes/\n",
             repo: bool = True) -> Path:
    """A project with a policy, an ignored report, a work summary, a plan and a note; a git repo when *repo*."""
    for rel in ("references/policy.md", REPORT, "workSummaries/daily/d.md", "references/plans/p.plan.md",
                "notes/n.md"):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        body = SECRET if rel in (REPORT, "notes/n.md") else "body text"
        (root / rel).write_text(f"# {rel}\n\n{body}\n", encoding="utf-8")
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


def _index_text(root: Path, monkeypatch) -> str:
    from agentteams.cli import artifacts

    monkeypatch.setattr(artifacts, "_validate_memory_index_bytes", lambda *_a, **_k: None)  # no jsonschema needed
    out = root / ".github" / "agents"
    build_team._write_memory_index({"existing_project_path": str(root), "project_name": "P"}, out, report=False)
    return "".join(p.read_text(encoding="utf-8") for p in (out / "references").glob("memory-index*.json"))


def test_gitignored_report_is_not_indexed(tmp_path: Path, monkeypatch):
    root = _project(tmp_path)
    notes: list[str] = []
    rels = _rels({}, root, notes)
    assert REPORT not in rels and "references/policy.md" in rels
    assert notes == ["skipped 1 gitignored file(s); set memory_index_include_ignored: true to keep them, "
                     "or name them in memory_index_extra_files"]
    assert SECRET not in _index_text(root, monkeypatch)


def test_negative_control_the_same_report_not_ignored_is_indexed(tmp_path: Path, monkeypatch):
    root = _project(tmp_path, ignore="unrelated/\n")
    notes: list[str] = []
    assert REPORT in _rels({}, root, notes) and notes == []
    assert SECRET in _index_text(root, monkeypatch)


def test_a_tracked_file_matching_an_ignore_rule_stays(tmp_path: Path):
    root = _project(tmp_path, ignore=None)
    _git(root, "add", REPORT)
    (root / ".gitignore").write_text("**/bridge-*.report.md\n", encoding="utf-8")
    assert REPORT in _rels({}, root)  # git ignores untracked files only


def test_worksummaries_and_plans_stay_indexed_when_ignored(tmp_path: Path):
    root = _project(tmp_path)
    assert {"workSummaries/daily/d.md", "references/plans/p.plan.md"} <= _rels({}, root)


def test_only_exact_extra_files_beat_gitignore(tmp_path: Path):
    root = _project(tmp_path)
    assert REPORT in _rels({"memory_index_extra_files": [REPORT]}, root)
    for entry, rel in (("notes", "notes/n.md"), ("references/bridges/*/*.md", REPORT)):
        notes: list[str] = []
        assert rel not in _rels({"memory_index_extra_dirs": [entry]}, root, notes)
        assert f"memory_index_extra_dirs entry '{entry}' left out 1 file(s) git ignores or cannot classify; " \
               "name the ones to keep in memory_index_extra_files" in notes
    assert "notes/n.md" in _rels({"memory_index_extra_dirs": ["notes"], "memory_index_extra_files": ["notes/n.md"]},
                                 root)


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


def _assert_fails_closed(root: Path, notes: list[str], monkeypatch, why: str) -> None:
    rels = _rels({}, root, notes)
    assert REPORT not in rels and "references/policy.md" not in rels  # nothing git had to classify
    assert {"workSummaries/daily/d.md", "references/plans/p.plan.md"} <= rels
    assert len(notes) == 1 and f"git gave no answer ({why}" in notes[0]
    assert SECRET not in _index_text(root, monkeypatch)


@pytest.mark.parametrize("exc", [FileNotFoundError("git"), subprocess.TimeoutExpired("git", 10)])
def test_git_missing_or_hung_leaves_out_what_it_did_not_classify(tmp_path: Path, monkeypatch, exc):
    root = _project(tmp_path)

    def boom(*_a, **_k):
        raise exc

    monkeypatch.setattr(git_exec.subprocess, "run", boom)
    _assert_fails_closed(root, [], monkeypatch, "could not run git")


def test_a_real_hung_git_is_killed_at_the_timeout(tmp_path: Path, monkeypatch):
    root = _project(tmp_path)
    fake = tmp_path / "bin"
    fake.mkdir()
    (fake / "git").write_text("#!/bin/sh\nexec /bin/sleep 30\n", encoding="utf-8")
    (fake / "git").chmod(0o755)
    monkeypatch.setenv("PATH", str(fake))
    monkeypatch.setattr(mis, "_GIT_TIMEOUT_S", 0.5)
    _assert_fails_closed(root, [], monkeypatch, "could not run git (TimeoutExpired)")


def test_a_broken_repository_leaves_out_what_it_did_not_classify(tmp_path: Path, monkeypatch):
    root = _project(tmp_path, repo=False)
    (root / ".git").write_text("gitdir: /nonexistent/worktree\n", encoding="utf-8")
    _assert_fails_closed(root, [], monkeypatch, "git check-ignore failed")


def test_a_submodule_or_nested_repository_does_not_turn_the_filter_off(tmp_path: Path, monkeypatch):
    inner = tmp_path / "inner"
    inner.mkdir()
    _git(inner, "init", "-q")
    (inner / "s.md").write_text(f"# s\n\n{SECRET}\n", encoding="utf-8")
    _git(inner, "add", "s.md")
    _git(inner, "commit", "-qm", "i")
    root = _project(tmp_path / "proj")
    _git(root, "submodule", "add", "-q", str(inner), "references/sm")
    nested = root / "references" / "nested"
    nested.mkdir()
    _git(nested, "init", "-q")
    (nested / "n.md").write_text("# n\n", encoding="utf-8")
    notes: list[str] = []
    rels = _rels({}, root, notes)
    assert not {"references/sm/s.md", "references/nested/n.md", REPORT} & rels and "references/policy.md" in rels
    assert any(n.startswith("left out 2 file(s) beyond a symlinked folder or inside a nested repository") for n in notes)
    assert SECRET not in _index_text(root, monkeypatch)


def test_a_symlinked_folder_does_not_turn_the_filter_off(tmp_path: Path, monkeypatch):
    root = _project(tmp_path / "proj")
    (tmp_path / "elsewhere").mkdir()
    (tmp_path / "elsewhere" / "e.md").write_text(f"# e\n\n{SECRET}\n", encoding="utf-8")
    (root / "references" / "linked").symlink_to(tmp_path / "elsewhere", target_is_directory=True)
    (root / "docs_src").mkdir()
    (root / "docs_src" / "linked.md").symlink_to(root / "notes" / "n.md")  # a link file into an ignored folder
    rels = _rels({"memory_index_extra_dirs": ["references/linked"]}, root)
    assert not {"references/linked/e.md", "docs_src/linked.md", REPORT} & rels and "references/policy.md" in rels
    assert SECRET not in _index_text(root, monkeypatch)


def test_a_link_is_kept_only_when_its_target_passes(tmp_path: Path):
    root = _project(tmp_path / "proj")
    ws = root / "workSummaries" / "daily"
    (ws / "to-ignored.md").symlink_to(root / "notes" / "n.md")
    (ws / "to-policy.md").symlink_to(root / "references" / "policy.md")
    (root / "references" / "tracked-link.md").symlink_to(root / "notes" / "n.md")
    _git(root, "add", "references/tracked-link.md")  # tracked, so git never reports the link path itself
    (tmp_path / "out.md").write_text("# out\n", encoding="utf-8")
    (ws / "to-outside.md").symlink_to(tmp_path / "out.md")
    notes: list[str] = []
    rels = _rels({}, root, notes)
    assert "workSummaries/daily/to-policy.md" in rels
    assert not {"workSummaries/daily/to-ignored.md", "references/tracked-link.md",
                "workSummaries/daily/to-outside.md"} & rels
    assert "left out 1 file(s) whose real path is outside the project" in notes


def test_injected_config_is_dropped(tmp_path: Path, monkeypatch):
    """Each variable would make git ignore ``references/policy.md`` if it reached git."""
    root = _project(tmp_path / "proj")
    excludes = tmp_path / "excludes"
    excludes.write_text("references/policy.md\n", encoding="utf-8")
    config = tmp_path / "gitconfig"
    config.write_text(f"[core]\n\texcludesFile = {excludes}\n", encoding="utf-8")
    other = _project(tmp_path / "other", ignore="references/policy.md\n")
    for env in ({"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "core.excludesFile", "GIT_CONFIG_VALUE_0": str(excludes)},
                {"GIT_CONFIG_PARAMETERS": f"'core.excludesfile'='{excludes}'"},
                {"GIT_CONFIG_GLOBAL": str(config), "GIT_CONFIG_NOSYSTEM": "1"},
                {"GIT_DIR": str(other / ".git"), "GIT_WORK_TREE": str(other)}):
        with monkeypatch.context() as m:
            for key, value in env.items():
                m.setenv(key, value)
            assert "references/policy.md" in _rels({}, root), env
            m.setattr(git_exec, "scrubbed_env", lambda: dict(os.environ))  # sensitivity: unscrubbed, it bites
            assert "references/policy.md" not in _rels({}, root), env


def test_the_repository_cannot_run_code(tmp_path: Path):
    root = _project(tmp_path)
    marker = tmp_path / "ran"
    script = tmp_path / "fsmon.sh"
    script.write_text(f"#!/bin/sh\ntouch {marker}\n", encoding="utf-8")
    script.chmod(0o755)
    _git(root, "config", "core.fsmonitor", str(script))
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


@pytest.mark.parametrize("ignore", [":(*\n", "unrelated/\n"])
def test_a_name_that_looks_like_pathspec_magic_is_classified_literally(tmp_path: Path, ignore: str):
    root = _project(tmp_path, ignore=ignore)
    (root / ":(top).md").write_text(f"# top\n\n{SECRET}\n", encoding="utf-8")
    rels = _rels({"memory_index_extra_dirs": ["*.md"]}, root)
    assert (":(top).md" in rels) is (ignore == "unrelated/\n")  # ignored: left out; negative control: indexed
    assert "references/policy.md" in rels


def test_tracked_plans_are_indexed_and_an_ignored_plan_folder_is_not(tmp_path: Path):
    root = _project(tmp_path)
    plan = root / "plans" / "2026-W48" / "p.plan.md"
    plan.parent.mkdir(parents=True)
    plan.write_text("# p\n\nbody text\n", encoding="utf-8")
    assert "plans/2026-W48/p.plan.md" in _rels({}, root)
    (root / ".gitignore").write_text("plans/\n", encoding="utf-8")  # negative control: an ignored plans/ stays out
    assert "plans/2026-W48/p.plan.md" not in _rels({}, root)
