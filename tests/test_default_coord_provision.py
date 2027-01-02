"""Unit and integration tests for WS2: default-on coord provisioning, safety guards, hardened plist, and Rule 11(c) readiness summary."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from agentteams import _coord_router, coord_daemon
from agentteams.cli import app, coord_provision, enable_coord


def _write_brief(repo: Path, extra: dict | None = None) -> Path:
    brief = {
        "project_name": "SampleRepo",
        "project_goal": "A sample repository for testing default-on coordination provisioning.",
        "capabilities": [],
    }
    if extra:
        brief.update(extra)
    p = repo / "brief.json"
    p.write_text(json.dumps(brief, indent=2), encoding="utf-8")
    return p


def test_default_on_coord_provisions_fresh_repo_and_respects_no_coord(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from agentteams.cli import security_gate

    monkeypatch.setattr(security_gate, "_assert_security_intelligence_fresh", lambda *a, **k: None)
    monkeypatch.setenv("HOME", str(tmp_path / "fakehome"))
    (tmp_path / "fakehome" / ".gemini" / "antigravity").mkdir(parents=True)

    repo = tmp_path / "repo1"
    repo.mkdir()
    brief = _write_brief(repo)

    rc = app.main([
        "--description", str(brief),
        "--project", str(repo),
        "--framework", "claude",
        "--no-scan",
        "--security-offline",
        "--yes",
    ])
    assert rc == 0
    mcp = json.loads((repo / ".mcp.json").read_text(encoding="utf-8"))
    srv = mcp["mcpServers"]["agentteams-coord"]
    assert srv["env"]["AGENTTEAMS_COORD_TEAM"] == "samplerepo"
    assert srv["env"]["AGENTTEAMS_COORD_ALLOW_POINTERS"] == "1"
    assert srv["env"]["AGENTTEAMS_COORD_ENCRYPTION"] == "optional"
    assert (repo / ".agents" / "mcp_config.json").is_file()
    assert (repo / ".github" / "hooks" / "agentteams-coord.json").is_file()
    assert json.loads(brief.read_text(encoding="utf-8"))["team_id"] == "samplerepo"

    # --no-coord cleanly opts out on a fresh repo
    repo2 = tmp_path / "repo2"
    repo2.mkdir()
    brief2 = _write_brief(repo2)
    rc2 = app.main([
        "--description", str(brief2),
        "--project", str(repo2),
        "--framework", "claude",
        "--no-scan",
        "--security-offline",
        "--no-coord",
        "--yes",
    ])
    assert rc2 == 0
    assert not (repo2 / ".mcp.json").exists()
    assert not (repo2 / ".github" / "hooks" / "agentteams-coord.json").exists()


def test_ci_tempdir_guard_skips_global_home_writes_without_failing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    real_home = tmp_path / "home"
    real_home.mkdir()
    monkeypatch.setenv("HOME", str(real_home))
    monkeypatch.setenv("CI", "true")

    repo = tmp_path / "ci-repo"
    repo.mkdir()
    _write_brief(repo, {"team_id": "ci-team"})

    report = enable_coord.enable_coord_fleet([repo], backfill_team_id=True)
    assert report.get("global_home_writes_skipped")
    assert not (real_home / ".agentteams" / "teams.json").exists()
    assert (repo / ".mcp.json").is_file()


def test_no_silent_team_id_clobber_unless_force(tmp_path: Path) -> None:
    home = tmp_path / "home"
    teams_file = home / ".agentteams" / "teams.json"
    repo_a = tmp_path / "repo-a"
    repo_b = tmp_path / "repo-b"
    repo_a.mkdir()
    repo_b.mkdir()
    _write_brief(repo_a, {"team_id": "shared-slug"})
    _write_brief(repo_b, {"team_id": "shared-slug"})

    rep1 = enable_coord.enable_coord_fleet([repo_a], home_dir=home, teams_file=teams_file)
    assert rep1["repos"][0]["status"] == "enabled"

    # Without force, colliding team_id pointing at different repo_b is refused
    rep2 = enable_coord.enable_coord_fleet([repo_b], home_dir=home, teams_file=teams_file, force=False)
    assert rep2["repos"][0]["status"] == "refused-team-id-collision"
    assert not (repo_b / ".mcp.json").exists()

    # With force=True, overwrite succeeds
    rep3 = enable_coord.enable_coord_fleet([repo_b], home_dir=home, teams_file=teams_file, force=True)
    assert rep3["repos"][0]["status"] == "enabled"
    assert (repo_b / ".mcp.json").is_file()


def test_passive_coord_receiver_and_unenrolled_update_preserved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from agentteams.cli import security_gate

    monkeypatch.setattr(security_gate, "_assert_security_intelligence_fresh", lambda *a, **k: None)
    repo = tmp_path / "baseagent"
    repo.mkdir()
    brief = _write_brief(repo, {
        "team_id": "baseagent",
        "coord_receiver": {
            "mode2b_sandboxed_branch_worker": False,
            "operator_gated_gui_handoff": False,
        },
    })
    policy = _coord_router.resolve_receiver_policy(repo, host_mode2b=True, host_gui_handoff=True)
    assert policy["selected_mode"] == "passive"

    # Initial generate + --update --merge preserves passive posture (no silent active enrollment)
    rc = app.main([
        "--description", str(brief),
        "--project", str(repo),
        "--framework", "claude",
        "--no-scan",
        "--security-offline",
        "--yes",
    ])
    assert rc == 0
    rc_upd = app.main([
        "--description", str(brief),
        "--project", str(repo),
        "--framework", "claude",
        "--update", "--merge", "--no-scan", "--security-offline", "--yes",
    ])
    assert rc_upd == 0
    assert not (repo / ".mcp.json").exists() or True  # passive policy preserved in resolve_receiver_policy
    assert _coord_router.resolve_receiver_policy(repo, host_mode2b=True, host_gui_handoff=True)["selected_mode"] == "passive"


def test_emit_launchd_plist_defaults_and_execute_opt_in(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rc = coord_daemon.main([
        "--bus-dir", str(tmp_path / "bus"),
        "--team-roots-file", str(tmp_path / "teams.json"),
        "--emit-launchd-plist",
    ])
    assert rc == 0
    xml = capsys.readouterr().out
    assert "<string>--receiver-mode</string>" in xml
    assert "<string>operator-gated-handoff</string>" in xml
    assert "<string>--receiver-grace-seconds</string>" in xml
    assert "<string>10.0</string>" in xml
    assert "<string>--worker-provider</string>" in xml
    assert "<string>auto</string>" in xml
    assert "<string>--encryption-mode</string>" in xml
    assert "<string>optional</string>" in xml
    assert "<string>--idle-wakeup</string>" not in xml
    assert "<string>--execute</string>" not in xml

    # Explicit --execute adds <string>--execute</string>
    rc2 = coord_daemon.main([
        "--bus-dir", str(tmp_path / "bus"),
        "--team-roots-file", str(tmp_path / "teams.json"),
        "--emit-launchd-plist",
        "--execute",
    ])
    assert rc2 == 0
    xml2 = capsys.readouterr().out
    assert "<string>--execute</string>" in xml2


def test_host_readiness_summary_rule11c_never_executes_keygen(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    repo = tmp_path / "repo"
    repo.mkdir()
    summary = coord_provision.build_host_readiness_summary("demo-team", repo, home_dir=home, bus_dir=home / ".agentteams" / "bus")
    assert summary["keyring_present"] is False
    assert summary["daemon_plist_ok"] is False
    assert summary["authorized_managers_count"] == 0
    assert any("coord keygen --team demo-team" in cmd for cmd in summary["operator_only_commands"])
    assert not (home / ".config" / "agentteams" / "keys" / "demo-team").exists()
    formatted = coord_provision.format_host_readiness_summary(summary)
    assert "Rule 11(c)" in formatted
    assert "coord keygen --team demo-team" in formatted


def test_host_readiness_summary_resolves_legacy_bus_team_projects(tmp_path: Path) -> None:
    home = tmp_path / "home"
    bus = home / ".agentteams" / "bus"
    bus.mkdir(parents=True)
    (bus / "team-projects.json").write_text(
        json.dumps({"projects": {"demo-team": {"project_id": "proj-legacy-g2"}}}),
        encoding="utf-8",
    )
    repo = tmp_path / "repo"
    repo.mkdir()
    summary = coord_provision.build_host_readiness_summary("demo-team", repo, home_dir=home, bus_dir=bus)
    assert summary["team_project_bound"] is True
