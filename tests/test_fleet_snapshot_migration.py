"""Tests for T8 legacy branch-commit snapshot migration and fleet report REVIEW indicator."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from agentteams import _fleet_snapshot as snap
from agentteams import fleet


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
    )


def _init_repo_with_upstream(tmp_path: Path, name: str = "ws") -> tuple[Path, Path]:
    remote = tmp_path / f"{name}-remote.git"
    subprocess.run(["git", "init", "--bare", str(remote)], check=True, capture_output=True, text=True)
    ws = tmp_path / name
    ws.mkdir()
    _git(ws, "init", "-b", "main")
    _git(ws, "config", "user.email", "test@example.com")
    _git(ws, "config", "user.name", "Test")
    (ws / "README.md").write_text("base\n", encoding="utf-8")
    (ws / ".github" / "agents").mkdir(parents=True)
    (ws / ".github" / "agents" / "_build-description.json").write_text(
        json.dumps({"project_name": "Demo", "primary_output_dir": "out", "reference_db_path": "refs", "deliverables": ["a"]}),
        encoding="utf-8",
    )
    (ws / ".github" / "agents" / "orchestrator.agent.md").write_text("# Orchestrator\n", encoding="utf-8")
    _git(ws, "add", ".")
    _git(ws, "commit", "-m", "init")
    _git(ws, "remote", "add", "origin", str(remote))
    _git(ws, "push", "-u", "origin", "main")
    return ws, remote


def test_migrate_legacy_snapshot_commits_moves_to_ref_and_rebases_later_commits(tmp_path: Path) -> None:
    ws, _ = _init_repo_with_upstream(tmp_path)

    # Legacy snapshot commit on branch
    (ws / ".github" / "agents" / "orchestrator.agent.md").write_text("# Legacy snap\n", encoding="utf-8")
    _git(ws, "add", ".github/agents/orchestrator.agent.md")
    _git(ws, "commit", "-m", snap.LEGACY_SNAPSHOT_SUBJECT)
    legacy_sha = _git(ws, "rev-parse", "HEAD").stdout.strip()

    # Subsequent real local commit on an independent file
    (ws / "local.txt").write_text("real work\n", encoding="utf-8")
    _git(ws, "add", "local.txt")
    _git(ws, "commit", "-m", "feat: real local work")

    assert snap.legacy_snapshot_commits(ws) == [legacy_sha]

    dry = snap.migrate_legacy_snapshot_commits(ws, dry_run=True)
    assert dry["status"] == "would-migrate" and dry["migrated"] == 1 and dry["rebased"] == 1
    assert snap.legacy_snapshot_commits(ws) == [legacy_sha]

    applied = snap.migrate_legacy_snapshot_commits(ws, dry_run=False)
    assert applied["status"] == "migrated"
    assert applied["migrated"] == 1
    assert applied["rebased"] == 1
    assert len(applied["refs"]) == 1 and applied["refs"][0].startswith(snap.SNAPSHOT_REF_PREFIX)

    # Snapshot ref points to exact legacy commit; branch history no longer carries it; real work preserved
    assert _git(ws, "rev-parse", applied["refs"][0]).stdout.strip() == legacy_sha
    assert snap.legacy_snapshot_commits(ws) == []
    assert (ws / "local.txt").read_text(encoding="utf-8") == "real work\n"
    subjects = _git(ws, "log", "--format=%s", "@{u}..HEAD").stdout.splitlines()
    assert subjects == ["feat: real local work"]


def test_migrate_legacy_snapshot_commits_refuses_on_rebase_conflict_without_branch_mutation(tmp_path: Path) -> None:
    ws, _ = _init_repo_with_upstream(tmp_path)

    # Legacy snapshot creates a new file; later commit edits that exact file -> cherry-pick onto upstream conflicts
    conflict_file = ws / ".github" / "agents" / "conflict.md"
    conflict_file.write_text("snapshot line\n", encoding="utf-8")
    _git(ws, "add", str(conflict_file))
    _git(ws, "commit", "-m", snap.LEGACY_SNAPSHOT_SUBJECT)

    conflict_file.write_text("local edit on top of snapshot\n", encoding="utf-8")
    _git(ws, "add", str(conflict_file))
    _git(ws, "commit", "-m", "feat: depends on legacy snapshot")
    orig_head = _git(ws, "rev-parse", "HEAD").stdout.strip()

    res = snap.migrate_legacy_snapshot_commits(ws, dry_run=False)
    assert res["status"] == "refused"
    assert "conflict" in res["reason"]
    assert _git(ws, "rev-parse", "HEAD").stdout.strip() == orig_head
    assert _git(ws, "status", "--porcelain").stdout.strip() == ""


def test_migrate_legacy_snapshot_commits_refuses_dirty_detached_and_no_upstream(tmp_path: Path) -> None:
    ws, _ = _init_repo_with_upstream(tmp_path)
    (ws / "dirty.txt").write_text("x\n", encoding="utf-8")
    assert snap.migrate_legacy_snapshot_commits(ws)["status"] == "refused"
    (ws / "dirty.txt").unlink()

    _git(ws, "checkout", "--detach", "HEAD")
    assert snap.migrate_legacy_snapshot_commits(ws)["status"] == "refused"
    _git(ws, "checkout", "main")

    _git(ws, "branch", "--unset-upstream")
    assert snap.migrate_legacy_snapshot_commits(ws)["status"] == "refused"


def test_fleet_report_flags_legacy_branch_snapshot_as_review(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    parent = tmp_path / "fleet"
    parent.mkdir()
    ws, _ = _init_repo_with_upstream(parent)
    (ws / ".github" / "agents" / "orchestrator.agent.md").write_text("# Legacy snap\n", encoding="utf-8")
    _git(ws, "add", ".github/agents/orchestrator.agent.md")
    _git(ws, "commit", "-m", snap.LEGACY_SNAPSHOT_SUBJECT)

    monkeypatch.setattr(fleet, "_run_main", lambda argv: (0, "ok"))
    report_dir = tmp_path / "reports"
    import argparse
    ns = argparse.Namespace(
        fleet=str(parent),
        fleet_frameworks="github",
        fleet_report=str(report_dir),
        fleet_exclude=None,
        fleet_skip_parent=False,
        fleet_ignore_locks=None,
        fleet_allow_no_verify=False,
        yes=False,
        shrink_policy=None,
    )
    rc = fleet.run_fleet(ns, argparse.ArgumentParser())
    assert rc == 0
    rep_files = list(report_dir.rglob("report.json"))
    assert len(rep_files) == 1
    data = json.loads(rep_files[0].read_text(encoding="utf-8"))
    assert data["summary"].get("REVIEW", 0) >= 1
    detail = data["workspaces"][0]["targets"][0]["detail"]
    assert "legacy branch snapshot commit(s) to migrate" in detail


def test_cli_fleet_migrate_snapshots_end_to_end(tmp_path: Path) -> None:
    import build_team

    parent = tmp_path / "fleet"
    parent.mkdir()
    ws, _ = _init_repo_with_upstream(parent)
    (ws / ".github" / "agents" / "orchestrator.agent.md").write_text("# Legacy snap\n", encoding="utf-8")
    _git(ws, "add", ".github/agents/orchestrator.agent.md")
    _git(ws, "commit", "-m", snap.LEGACY_SNAPSHOT_SUBJECT)

    # Dry-run without --yes leaves legacy commit on branch
    assert build_team.main(["--fleet", str(parent), "--fleet-migrate-snapshots"]) == 0
    assert len(snap.legacy_snapshot_commits(ws)) == 1

    # Apply with --yes migrates off branch
    assert build_team.main(["--fleet", str(parent), "--fleet-migrate-snapshots", "--yes"]) == 0
    assert snap.legacy_snapshot_commits(ws) == []
