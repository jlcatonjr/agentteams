"""Tests for R1-R5 inter-agent mailbox monitoring, wakeup, and fleet provisioning."""

from __future__ import annotations

import json
import os
import stat
import time
from pathlib import Path

import pytest

from agentteams import _coord_bus, coord, coord_agy_hook, coord_daemon
from agentteams._coord_team_discovery import (
    discover_team_id,
    load_team_roots_file,
    save_team_roots_file,
)
from agentteams.cli.enable_coord import enable_coord_fleet
from agentteams.mcp_servers import coord as mcp_coord


# ---------------------------------------------------------------------------
# R1: Multi-path team_id discovery + POLA boundary
# ---------------------------------------------------------------------------


def test_r1_discovery_precedence_and_fallback(tmp_path: Path) -> None:
    # 1. Only .github/agents/_build-description.json
    gh_desc = tmp_path / ".github" / "agents" / "_build-description.json"
    gh_desc.parent.mkdir(parents=True)
    gh_desc.write_text(json.dumps({"team_id": "from-gh"}), encoding="utf-8")
    assert discover_team_id(tmp_path).team_id == "from-gh"

    # 2. brief.json takes precedence over .github/agents/_build-description.json
    (tmp_path / "brief.json").write_text(json.dumps({"team_id": "from-root"}), encoding="utf-8")
    assert discover_team_id(tmp_path).team_id == "from-root"

    # 3. .agentteams/brief.json takes highest precedence
    at_brief = tmp_path / ".agentteams" / "brief.json"
    at_brief.parent.mkdir(parents=True)
    at_brief.write_text(json.dumps({"team_id": "from-agentteams"}), encoding="utf-8")
    assert discover_team_id(tmp_path).team_id == "from-agentteams"


def test_r1_pola_never_infers_from_git_config(tmp_path: Path) -> None:
    git_dir = tmp_path / ".git"
    git_dir.mkdir()
    (git_dir / "config").write_text(
        '[remote "origin"]\n\turl = git@github.com:org/collector-management.git\n',
        encoding="utf-8",
    )
    res = discover_team_id(tmp_path)
    assert res.team_id is None
    assert res.advisory is None


def test_r1_advisory_on_descriptor_missing_team_id(tmp_path: Path) -> None:
    at_brief = tmp_path / ".agentteams" / "brief.json"
    at_brief.parent.mkdir(parents=True)
    at_brief.write_text(json.dumps({"project_name": "DemoRepo"}), encoding="utf-8")

    res = discover_team_id(tmp_path)
    assert res.team_id is None
    assert res.advisory is not None
    assert "missing 'team_id'" in res.advisory

    # coord_agy_hook emits visible advisory instead of silent {}
    hook_out = coord_agy_hook.run_hook(tmp_path, bus_dir=tmp_path / "bus")
    assert "additionalContext" in hook_out
    assert "Advisory" in hook_out["additionalContext"]


def test_r1_rejects_symlink_descriptor(tmp_path: Path) -> None:
    real = tmp_path / "real.json"
    real.write_text(json.dumps({"team_id": "spoofed"}), encoding="utf-8")
    (tmp_path / "brief.json").symlink_to(real)
    assert discover_team_id(tmp_path).team_id is None


# ---------------------------------------------------------------------------
# R2: One-command --enable-coord fleet provisioner
# ---------------------------------------------------------------------------


def test_r2_enable_coord_idempotent_provisioning(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    repo = tmp_path / "collector-management"
    at_brief = repo / ".agentteams" / "brief.json"
    at_brief.parent.mkdir(parents=True)
    at_brief.write_text(json.dumps({"project_name": "Collector Management"}), encoding="utf-8")

    # First run with backfill
    r1 = enable_coord_fleet([repo], home_dir=home, backfill_team_id=True)
    assert r1["teams_count"] == 1
    assert r1["repos"][0]["team_id"] == "collector-management"
    assert r1["repos"][0]["backfill"]["changed"] is True
    assert r1["repos"][0]["claude_hooks"]["changed"] is True
    assert r1["repos"][0]["copilot_hooks"]["changed"] is True
    assert r1["repos"][0]["workspace_mcp"]["changed"] is True
    assert r1["global_agy"]["hooks"]["changed"] is True
    assert r1["global_agy"]["rule"]["changed"] is True

    # Verify 0o600 on teams.json
    tf = Path(r1["teams_file"])
    assert tf.is_file()
    if os.name == "posix":
        assert stat.S_IMODE(tf.stat().st_mode) == 0o600

    # Verify trigger: always_on in rule
    rule_text = (home / ".gemini" / "config" / "rules" / "agentteams-coord.md").read_text(encoding="utf-8")
    assert "trigger: always_on" in rule_text

    # Second run is fully idempotent
    r2 = enable_coord_fleet([repo], home_dir=home, backfill_team_id=True)
    assert r2["repos"][0]["backfill"]["changed"] is False
    assert r2["repos"][0]["claude_hooks"]["changed"] is False
    assert r2["repos"][0]["copilot_hooks"]["changed"] is False
    assert r2["repos"][0]["workspace_mcp"]["changed"] is False
    assert r2["global_agy"]["hooks"]["changed"] is False
    assert r2["global_agy"]["rule"]["changed"] is False


# ---------------------------------------------------------------------------
# R3: --team-roots-file restores _root_for_team & eliminates CSV drift
# ---------------------------------------------------------------------------


def test_r3_team_roots_file_restores_multi_team_receipts(tmp_path: Path) -> None:
    repo = tmp_path / "alpha-repo"
    (repo / ".agentteams").mkdir(parents=True)
    (repo / ".agentteams" / "brief.json").write_text(json.dumps({"team_id": "alpha"}), encoding="utf-8")
    bus_dir = tmp_path / "bus"
    tf = tmp_path / "teams.json"
    save_team_roots_file(tf, {"alpha": repo})

    loaded = load_team_roots_file(tf, require_mode_0600=True)
    cfg = mcp_coord.CoordServerConfig(bus_dir=bus_dir, multi_team=True, team_roots=loaded)
    assert cfg.allowed_teams == frozenset({"alpha"})
    assert mcp_coord._root_for_team(None, cfg, "alpha") == repo.resolve()

    # Insecure permissions rejected fail-closed
    if os.name == "posix":
        os.chmod(tf, 0o644)
        with pytest.raises(ValueError, match="insecure permissions"):
            load_team_roots_file(tf, require_mode_0600=True)


# ---------------------------------------------------------------------------
# R4: Two-tier event-driven wakeup (watch_inbox + coord_daemon)
# ---------------------------------------------------------------------------


def test_r4_tier_a_watch_and_tier_b_daemon(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    repo = tmp_path / "beta-repo"
    repo.mkdir()

    # Empty watch times out cleanly
    empty = coord.watch_inbox(bus_dir, team="beta", once=True, timeout_seconds=0.05, poll_interval=0.02)
    assert empty["changed"] is False
    assert empty["timeout"] is True

    # Enqueue a message -> watch returns immediately
    _coord_bus.enqueue_message(bus_dir, recipient="beta", sender="alpha", subject="Ping", body="Hello")
    hit = coord.watch_inbox(bus_dir, team="beta", once=True, timeout_seconds=1.0, poll_interval=0.02)
    assert hit["changed"] is True
    assert hit["count"] == 1

    # Daemon respects 15s grace window
    now = time.time()
    res_grace = coord_daemon.poll_once(bus_dir, {"beta": repo}, grace_seconds=15.0, dry_run=True, now=now)
    assert res_grace[0]["action"] == "grace-wait"

    # After grace window expires, daemon evaluates dispatch (fail-closed on unverified directive)
    res_after = coord_daemon.poll_once(bus_dir, {"beta": repo}, grace_seconds=15.0, dry_run=True, now=now + 20.0)
    assert res_after[0]["action"] == "dispatch"
    assert res_after[0]["reason"] == "unverified-directive"

    # Heartbeat + launchd plist
    coord_daemon.write_heartbeat(bus_dir, teams=["beta"], cycle=1)
    hb = coord_daemon.read_heartbeat(bus_dir)
    assert hb["status"] == "alive"
    plist = coord_daemon.generate_launchd_plist(bus_dir=bus_dir)
    assert "com.agentteams.coord-daemon" in plist


# ---------------------------------------------------------------------------
# R5: coord-status fleet dashboard
# ---------------------------------------------------------------------------


def test_r5_fleet_status_dashboard(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    repo_ok = tmp_path / "alpha"
    (repo_ok / ".agentteams").mkdir(parents=True)
    (repo_ok / ".agentteams" / "brief.json").write_text(json.dumps({"team_id": "alpha"}), encoding="utf-8")

    tf = tmp_path / "teams.json"
    save_team_roots_file(tf, {"alpha": repo_ok})
    _coord_bus.enqueue_message(bus_dir, recipient="alpha", sender="beta", subject="Hi", body="Body")
    coord_daemon.write_heartbeat(bus_dir, teams=["alpha"], cycle=2)

    report = coord.fleet_status(bus_dir, team_roots_file=tf)
    assert report["daemon"]["status"] == "alive"
    assert len(report["teams"]) == 1
    row = report["teams"][0]
    assert row["team"] == "alpha"
    assert row["new_count"] == 1
    assert row["descriptor_health"] == "ok"

    table = coord.format_fleet_status_table(report)
    assert "coord-daemon: alive" in table
    assert "alpha" in table
    assert "ok" in table


def test_r3_nested_org_repo_peer_pointer_allowed(tmp_path: Path) -> None:
    import hashlib

    home = tmp_path / "home"
    peer_base = home / "githubrepositories"
    handoff = (
        peer_base
        / "visualknowledge"
        / "collector-management"
        / "references"
        / "cross-orchestrator-requests"
        / "handoff.md"
    )
    handoff.parent.mkdir(parents=True)
    body = "# Nested Org/Repo Handoff\n"
    handoff.write_text(body, encoding="utf-8")
    digest = hashlib.sha256(body.encode("utf-8")).hexdigest()

    cfg = mcp_coord.CoordServerConfig(
        bus_dir=tmp_path / "bus",
        pinned_team="agentteams",
        allow_peer_pointers=True,
        peer_base_dir=peer_base,
        home_dir=home,
    )
    res = mcp_coord._read_peer_pointer(
        "~/githubrepositories/visualknowledge/collector-management/references/cross-orchestrator-requests/handoff.md",
        digest,
        cfg,
    )
    assert res["content"] == body
    assert res["sha256"] == digest

    # Non-allowlisted nested subdir is still refused
    bad = peer_base / "visualknowledge" / "collector-management" / "secrets" / "key.txt"
    bad.parent.mkdir(parents=True)
    bad.write_text("secret", encoding="utf-8")
    with pytest.raises(mcp_coord.ToolError, match="outside allowlisted handoff subdirectories"):
        mcp_coord._read_peer_pointer(
            "~/githubrepositories/visualknowledge/collector-management/secrets/key.txt",
            hashlib.sha256(b"secret").hexdigest(),
            cfg,
        )
