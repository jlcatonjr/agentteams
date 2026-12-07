"""Tests for agentteams.session_scan (repo at-large issue scan, git subprocess fully mocked)."""

from __future__ import annotations

import json
import subprocess
import warnings
from pathlib import Path

import pytest

from agentteams import session_scan as ss


def _cp(rc=0, stdout="", stderr=""):
    return subprocess.CompletedProcess(args=["git"], returncode=rc, stdout=stdout, stderr=stderr)


# ------------------------------ changelog ------------------------------

def test_scan_changelog_known_issues_skips_struck_and_stops_at_next_heading(tmp_path):
    (tmp_path / "CHANGELOG.md").write_text(
        "# Changelog\n\n"
        "### Known Issues / Bugs\n\n"
        "- ~~**BUG: fixed thing**~~ — resolved in this release.\n"
        "- **KNOWN ISSUE: still broken** — needs a fix.\n\n"
        "### Added\n\n"
        "- Some unrelated feature.\n",
        encoding="utf-8",
    )
    issues = ss._scan_changelog_known_issues(tmp_path)
    assert len(issues) == 1
    assert issues[0].source == "changelog"
    assert "still broken" in issues[0].detail


def test_scan_changelog_no_heading_returns_empty(tmp_path):
    (tmp_path / "CHANGELOG.md").write_text("# Changelog\n\n### Added\n\n- Something.\n")
    assert ss._scan_changelog_known_issues(tmp_path) == []


def test_scan_changelog_missing_file_returns_empty(tmp_path):
    assert ss._scan_changelog_known_issues(tmp_path) == []


# ------------------------------ steps.csv ------------------------------

def test_scan_pending_blocked_steps_filters_by_status(tmp_path):
    d = tmp_path / "tmp" / "by-week" / "2026-W99"
    d.mkdir(parents=True)
    csv_path = d / "x.steps.csv"
    csv_path.write_text(
        "step,agent,action,inputs,outputs,status,notes\n"
        "1,navigator,do a thing,a,b,done,\n"
        "2,security,review it,a,b,pending,\n"
        "3,cleanup,tidy up,a,b,blocked,waiting on review\n",
        encoding="utf-8",
    )
    issues = ss._scan_pending_blocked_steps(tmp_path)
    assert len(issues) == 2
    assert {i.detail.split(":")[0] for i in issues} == {"security", "cleanup"}


def test_scan_pending_blocked_steps_excludes_given_paths(tmp_path):
    d = tmp_path / "tmp" / "by-week" / "2026-W99"
    d.mkdir(parents=True)
    csv_path = d / "excluded.steps.csv"
    csv_path.write_text(
        "step,agent,action,inputs,outputs,status,notes\n"
        "1,navigator,do a thing,a,b,pending,\n",
        encoding="utf-8",
    )
    issues = ss._scan_pending_blocked_steps(tmp_path, exclude_paths={csv_path})
    assert issues == []


def test_scan_pending_blocked_steps_warns_but_continues_on_overflow_row(tmp_path):
    d = tmp_path / "tmp"
    d.mkdir(parents=True)
    csv_path = d / "x.steps.csv"
    csv_path.write_text(
        "step,agent,action,inputs,outputs,status,notes\n"
        '1,navigator,"do a thing, with a stray comma",a,b,pending,extra,overflow\n',
        encoding="utf-8",
    )
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        issues = ss._scan_pending_blocked_steps(tmp_path)
    assert any("more fields than the header" in str(w.message) for w in caught)
    assert len(issues) == 1


# ------------------------------ git status ------------------------------

def test_scan_git_status_flags_untracked_tmp_and_modified_outside_known(tmp_path):
    stdout = (
        "?? tmp/scratch-file.md\n"
        " M examples/software-project/expected/security.agent.md\n"
        " M agentteams/scan.py\n"
    )
    runner = lambda argv: _cp(stdout=stdout)
    issues = ss._scan_git_status(
        tmp_path,
        known_output_paths={"examples/software-project/expected/security.agent.md"},
        runner=runner,
    )
    paths = {i.path for i in issues}
    assert "tmp/scratch-file.md" in paths
    assert "agentteams/scan.py" in paths
    assert "examples/software-project/expected/security.agent.md" not in paths


def test_scan_git_status_ignores_untracked_outside_tmp(tmp_path):
    runner = lambda argv: _cp(stdout="?? some-new-file.md\n")
    issues = ss._scan_git_status(tmp_path, runner=runner)
    assert issues == []


def test_scan_git_status_returns_empty_on_git_failure(tmp_path):
    runner = lambda argv: _cp(rc=1, stderr="not a git repo")
    assert ss._scan_git_status(tmp_path, runner=runner) == []


def test_scan_git_status_passes_repo_root_to_runner(tmp_path):
    seen = {}
    def runner(argv):
        seen["argv"] = argv
        return _cp(stdout="")
    ss._scan_git_status(tmp_path, runner=runner)
    assert seen["argv"] == ["-C", str(tmp_path), "status", "--short"]


# ------------------------------ scan_repo_issues (integration) ------------------------------

def test_scan_repo_issues_combines_all_three_sources(tmp_path):
    (tmp_path / "CHANGELOG.md").write_text(
        "### Known Issues / Bugs\n\n- **KNOWN ISSUE: X** — needs a fix.\n\n### Added\n\n- Y\n"
    )
    d = tmp_path / "tmp" / "by-week" / "2026-W50"  # a real week: W99 would add a misnamed-folder finding
    d.mkdir(parents=True)
    (d / "x.steps.csv").write_text(
        "step,agent,action,inputs,outputs,status,notes\n"
        "1,security,review it,a,b,pending,\n",
        encoding="utf-8",
    )
    runner = lambda argv: _cp(stdout="?? tmp/scratch.md\n")
    issues = ss.scan_repo_issues(tmp_path, runner=runner)
    sources = {i.source for i in issues}
    assert sources == {"changelog", "steps_csv", "git_status"}


# ------------------------------ main() CLI ------------------------------

def test_main_prints_json_and_returns_0(tmp_path, capsys, monkeypatch):
    (tmp_path / "CHANGELOG.md").write_text("### Known Issues / Bugs\n\n- **X** — y.\n")
    monkeypatch.setattr(ss, "_run_git", lambda argv: _cp(stdout=""))
    rc = ss.main([str(tmp_path)])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert isinstance(out, list)
    assert out and out[0]["source"] == "changelog"


# ------------------------------ tracked plan folder ------------------------------

_STEPS = "step,agent,action,inputs,outputs,status,notes\n1,security,review it,a,b,pending,\n"


def _write(root: Path, rel: str, text: str = _STEPS) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _ls_files(*tracked: str):
    def runner(argv):
        assert argv[2:] == ["ls-files", "-z", "--", "plans"], argv
        return _cp(stdout="".join(f"{p}\0" for p in tracked))
    return runner


def test_session_scan_reads_plan_dir_steps(tmp_path):
    _write(tmp_path, "plans/2026-W48/x.steps.csv")
    issues = ss._scan_pending_blocked_steps(tmp_path)
    assert [(i.path, i.source) for i in issues] == [("plans/2026-W48/x.steps.csv", "steps_csv")]


def test_a_working_copy_in_tmp_is_read_once_from_the_plan_dir(tmp_path):
    _write(tmp_path, "plans/2026-W48/x.steps.csv")
    _write(tmp_path, "tmp/by-week/2026-W48/x.steps.csv")
    _write(tmp_path, "tmp/by-week/2026-W48/y.steps.csv")  # negative control: no tracked copy, still read
    assert [i.path for i in ss._scan_pending_blocked_steps(tmp_path)] == [
        "plans/2026-W48/x.steps.csv", "tmp/by-week/2026-W48/y.steps.csv"]


def test_session_scan_flags_untracked_plan_in_tmp(tmp_path):
    _write(tmp_path, "plans/2026-W47/old.plan.md", "# old\n")
    _write(tmp_path, "tmp/by-week/2026-W48/x.plan.md", "# x\n")
    issues = ss._scan_plan_locations(tmp_path, runner=_ls_files("plans/2026-W47/old.plan.md"))
    assert [(i.source, i.path, i.detail) for i in issues] == [
        ("plan_location", "tmp/by-week/2026-W48/x.plan.md",
         "plan not on a tracked path: move it to plans/2026-W48/x.plan.md")]


def test_a_plan_also_committed_under_the_plan_dir_is_not_reported(tmp_path):
    _write(tmp_path, "plans/2026-W48/x.plan.md", "# x\n")
    _write(tmp_path, "tmp/by-week/2026-W48/x.plan.md", "# x\n")
    assert ss._scan_plan_locations(tmp_path, runner=_ls_files("plans/2026-W48/x.plan.md")) == []


def test_an_untracked_or_ignored_plan_under_the_plan_dir_is_reported(tmp_path):
    _write(tmp_path, "plans/2026-W48/x.plan.md", "# x\n")
    _write(tmp_path, "plans/2026-W48/x.steps.csv")
    _write(tmp_path, "plans/2026-W48/notes.txt", "not a plan\n")
    issues = ss._scan_plan_locations(tmp_path, runner=_ls_files("plans/2026-W48/x.plan.md"))
    assert [(i.path, i.detail) for i in issues] == [("plans/2026-W48/x.steps.csv", "plan not committed: add it to git")]


def test_weeks_before_the_move_and_teams_that_have_not_moved_are_not_reported(tmp_path):
    _write(tmp_path, "tmp/by-week/2026-W40/old.plan.md", "# old\n")
    _write(tmp_path, "tmp/by-week/notes/old.plan.md", "# not a week folder\n")
    calls = []
    def runner(argv):
        calls.append(argv)
        return _cp()
    assert ss._scan_plan_locations(tmp_path, runner=runner) == [] and calls == []  # no plans/ folder: no check
    _write(tmp_path, "plans/2026-W48/new.plan.md", "# new\n")
    issues = ss._scan_plan_locations(tmp_path, runner=_ls_files("plans/2026-W48/new.plan.md"))
    assert issues == []
    _write(tmp_path, "tmp/by-week/2026-W49/late.plan.md", "# late\n")  # negative control: after the move
    issues = ss._scan_plan_locations(tmp_path, runner=_ls_files("plans/2026-W48/new.plan.md"))
    assert [i.path for i in issues] == ["tmp/by-week/2026-W49/late.plan.md"]


def test_plan_locations_against_a_real_git_index(tmp_path):
    if subprocess.run(["git", "init", "-q", str(tmp_path)], check=False).returncode != 0:
        pytest.skip("git unavailable")
    _write(tmp_path, "plans/2026-W48/x.plan.md", "# x\n")
    _write(tmp_path, "plans/2026-W48/y.plan.md", "# y\n")
    subprocess.run(["git", "-C", str(tmp_path), "add", "plans/2026-W48/x.plan.md"], check=True)
    assert [i.path for i in ss._scan_plan_locations(tmp_path)] == ["plans/2026-W48/y.plan.md"]


def test_git_failure_reports_no_plan_locations(tmp_path):
    _write(tmp_path, "plans/2026-W48/x.plan.md", "# x\n")
    assert ss._scan_plan_locations(tmp_path, runner=lambda argv: _cp(rc=128)) == []


def test_a_working_copy_that_differs_from_the_tracked_plan_is_reported(tmp_path):
    _write(tmp_path, "plans/2026-W48/x.plan.md", "# x\n")
    _write(tmp_path, "tmp/by-week/2026-W48/x.plan.md", "# x, edited after the commit\n")
    _write(tmp_path, "plans/2026-W48/y.plan.md", "# y\n")
    _write(tmp_path, "tmp/by-week/2026-W48/y.plan.md", "# y\n")  # negative control: identical, silent
    issues = ss._scan_plan_locations(tmp_path, runner=_ls_files("plans/2026-W48/x.plan.md", "plans/2026-W48/y.plan.md"))
    assert [(i.path, i.detail) for i in issues] == [
        ("tmp/by-week/2026-W48/x.plan.md", "differs from plans/2026-W48/x.plan.md, which is the copy read; reconcile them")]


def test_misnamed_week_folders_are_reported_even_before_the_move(tmp_path):
    for rel in ("plans/2026-W00/a.plan.md", "plans/2026-w48/b.plan.md", "tmp/by-week/2026-W54/c.plan.md",
                "tmp/by-week/2026-W5/d.plan.md", "tmp/by-week/2026-W48/e.plan.md", "tmp/by-week/infra-audit/f.md"):
        _write(tmp_path, rel, "# x\n")
    issues = ss._scan_plan_locations(tmp_path, runner=_ls_files())  # no valid plans/ week folder: the gate is closed
    assert [i.path for i in issues] == ["plans/2026-W00", "plans/2026-w48", "tmp/by-week/2026-W5",
                                        "tmp/by-week/2026-W54"]  # negative controls: W48 and infra-audit
    assert all("named like a week but not one" in i.detail for i in issues)


def test_plan_suffixes_are_matched_without_regard_to_case(tmp_path):
    _write(tmp_path, "plans/2026-W48/x.PLAN.MD", "# x\n")
    _write(tmp_path, "tmp/by-week/2026-W48/y.Steps.CSV")
    _write(tmp_path, "tmp/by-week/2026-W48/z.txt", "not a plan\n")  # negative control
    issues = ss._scan_plan_locations(tmp_path, runner=_ls_files())
    assert [i.path for i in issues] == ["plans/2026-W48/x.PLAN.MD", "tmp/by-week/2026-W48/y.Steps.CSV"]
