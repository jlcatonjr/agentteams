"""Staged plans/ files are scanned before a commit: a secret or a home-directory path refuses it."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from agentteams import git_hooks, plan_scan

REPO_ROOT = Path(__file__).resolve().parent.parent
_ENV = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"} | {
    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t",
    "GIT_COMMITTER_EMAIL": "t@example.invalid", "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
_SECRET = "token: ghp_" + "abcdefghijklmnopqrstuvwxyz0123456789AB\n"  # split so this file is not itself a finding
_HOME = "see " + "/Users/" + "alice/projects/x/run.py\n"
_CLEAN = "# Plan\n\n## Design\n\nMove the parser into its own module.\n"


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], env=_ENV, capture_output=True, text=True, check=False)


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    root.mkdir()
    assert _git(root, "init", "-q", "-b", "main").returncode == 0
    (root / "README.md").write_text("x\n")
    _git(root, "add", "README.md")
    assert _git(root, "commit", "-q", "--no-verify", "-m", "base").returncode == 0
    return root


def _stage(repo: Path, rel: str, text: str) -> None:
    path = repo / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    assert _git(repo, "add", rel).returncode == 0


@pytest.mark.parametrize(("text", "category"), [(_SECRET, "credential"), (_HOME, "PII")])
def test_a_planted_secret_or_home_path_is_a_high_finding(repo: Path, text: str, category: str) -> None:
    _stage(repo, "plans/2026-W48/x.plan.md", _CLEAN + text)
    found = [f for f in plan_scan.scan_staged_plans(repo) if f.severity == "high"]
    assert [(f.file, f.category) for f in found][:1] == [("plans/2026-W48/x.plan.md", category)]
    assert plan_scan.main(["--repo", str(repo)]) == 1


def test_a_clean_plan_and_other_files_pass(repo: Path) -> None:
    _stage(repo, "plans/2026-W48/x.plan.md", _CLEAN)  # negative control
    _stage(repo, "plans/2026-W48/x.steps.csv", "step,agent,action,inputs,outputs,status,notes\n1,a,b,c,d,pending,\n")
    _stage(repo, "notes/n.md", _SECRET)  # outside plans/: not this check's subject
    assert plan_scan.staged_plan_paths(repo) == ["plans/2026-W48/x.plan.md", "plans/2026-W48/x.steps.csv"]
    assert plan_scan.main(["--repo", str(repo)]) == 0


def test_every_file_under_plans_is_scanned_whatever_its_name_or_case(repo: Path, capsys) -> None:
    _stage(repo, "Plans/2026-W48/X.PLAN.MD", _CLEAN + _SECRET)  # upper-case folder and suffix
    _stage(repo, "plans/2026-W48/notes.txt", _CLEAN + _HOME)  # not a plan or steps CSV, scanned all the same
    high = {f.file.lower() for f in plan_scan.scan_staged_plans(repo) if f.severity == "high"}
    assert high == {"plans/2026-w48/x.plan.md", "plans/2026-w48/notes.txt"}  # folder case follows the disk
    assert plan_scan.main(["--repo", str(repo)]) == 1
    assert "ghp_" not in capsys.readouterr().err


def test_a_file_that_is_not_utf8_is_refused_and_named(repo: Path, capsys) -> None:
    path = repo / "plans" / "2026-W48" / "blob.bin"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"\xff\xfe token \x80")
    assert _git(repo, "add", "plans").returncode == 0
    assert plan_scan.main(["--repo", str(repo)]) == 1
    assert "plans/2026-W48/blob.bin is not UTF-8 text" in capsys.readouterr().err


def test_the_staged_content_is_scanned_not_the_working_tree(repo: Path) -> None:
    _stage(repo, "plans/2026-W48/x.plan.md", _CLEAN + _SECRET)
    (repo / "plans" / "2026-W48" / "x.plan.md").write_text(_CLEAN, encoding="utf-8")  # cleaned, not restaged
    assert plan_scan.main(["--repo", str(repo)]) == 1


@pytest.mark.parametrize("codec", ["utf-16-le", "utf-16-be"])
def test_bomless_utf16_with_a_planted_secret_is_refused(repo: Path, capsys, codec: str) -> None:
    """ASCII text in BOM-less UTF-16 is valid UTF-8 full of NULs, which would hide the token from the scanner."""
    path = repo / "plans" / "2026-W48" / "x.plan.md"
    path.parent.mkdir(parents=True)
    path.write_bytes((_CLEAN + _SECRET).encode(codec))
    assert _git(repo, "add", "plans").returncode == 0
    assert plan_scan.main(["--repo", str(repo)]) == 1
    err = capsys.readouterr().err
    assert "plans/2026-W48/x.plan.md holds a NUL byte" in err and "ghp_" not in err


def test_a_utf8_bom_is_allowed(repo: Path) -> None:
    path = repo / "plans" / "2026-W48" / "x.plan.md"
    path.parent.mkdir(parents=True)
    path.write_bytes(_CLEAN.encode("utf-8-sig"))  # negative control: a clean plan with a UTF-8 BOM
    assert _git(repo, "add", "plans").returncode == 0
    assert plan_scan.main(["--repo", str(repo)]) == 0
    path.write_bytes((_CLEAN + _SECRET).encode("utf-8-sig"))  # and the BOM does not hide a secret
    assert _git(repo, "add", "plans").returncode == 0
    assert plan_scan.main(["--repo", str(repo)]) == 1


def test_a_git_failure_refuses(tmp_path: Path) -> None:
    assert plan_scan.main(["--repo", str(tmp_path)]) == 1  # not a repository: fail closed


def _install(repo: Path) -> None:
    git_hooks.install_pre_commit_hook(repo, agentteams_path=str(REPO_ROOT))


def test_the_pre_commit_hook_refuses_a_plan_with_a_secret(repo: Path) -> None:
    _install(repo)
    _stage(repo, "plans/2026-W48/x.plan.md", _CLEAN + _SECRET)
    proc = _git(repo, "commit", "-q", "-m", "plan")
    assert proc.returncode != 0 and "plans/2026-W48/x.plan.md" in proc.stderr and "ghp_" not in proc.stderr
    assert _git(repo, "rev-list", "--count", "HEAD").stdout.strip() == "1"


def test_the_pre_commit_hook_refuses_a_home_path_in_a_path_only_commit(repo: Path) -> None:
    """``git commit <path>`` builds the commit from a temporary index; that index is the one scanned."""
    _install(repo)
    (repo / "plans" / "2026-W48").mkdir(parents=True)
    (repo / "plans" / "2026-W48" / "x.plan.md").write_text(_CLEAN, encoding="utf-8")
    _git(repo, "add", "plans")
    (repo / "plans" / "2026-W48" / "x.plan.md").write_text(_CLEAN + _HOME, encoding="utf-8")
    proc = _git(repo, "commit", "-q", "-m", "plan", "--", "plans/2026-W48/x.plan.md")
    assert proc.returncode != 0 and "[PII]" in proc.stderr


def test_the_pre_commit_hook_passes_a_clean_plan(repo: Path) -> None:
    _install(repo)
    _stage(repo, "plans/2026-W48/x.plan.md", _CLEAN)
    proc = _git(repo, "commit", "-q", "-m", "plan")
    assert proc.returncode == 0, proc.stderr
