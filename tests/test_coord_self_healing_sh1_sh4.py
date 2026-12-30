"""Tests for SH-1 through SH-4 self-healing coord remediation (v1.4.4)."""

from __future__ import annotations

import json
import os
import stat
import sys
from pathlib import Path

from agentteams import _coord_bus, coord, coord_daemon
from agentteams.cli.enable_coord import enable_coord_fleet
from agentteams.mcp_servers import coord as mcp_coord


def test_sh1_enable_coord_emits_and_upgrades_to_sys_executable(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    repo = tmp_path / "demo"
    (repo / ".agentteams").mkdir(parents=True)
    (repo / ".agentteams" / "brief.json").write_text(json.dumps({"team_id": "demo"}), encoding="utf-8")

    # Pre-seed stale bare python3 hook in .claude/settings.json
    claude_settings = repo / ".claude" / "settings.json"
    claude_settings.parent.mkdir(parents=True)
    claude_settings.write_text(
        json.dumps({
            "hooks": {
                "SessionStart": [
                    {"matcher": "*", "hooks": [{"type": "command", "command": "python3 -m agentteams.coord hook-check --team demo", "timeout": 10}]}
                ]
            }
        }),
        encoding="utf-8",
    )

    res = enable_coord_fleet([repo], home_dir=home)
    assert res["repos"][0]["claude_hooks"]["changed"] is True
    mcp_cfg = json.loads((repo / ".mcp.json").read_text(encoding="utf-8"))
    assert mcp_cfg["mcpServers"]["agentteams-coord"] == {
        "command": "agentteams",
        "args": ["--serve-mcp", "coord", "--project", "."],
        "env": {"AGENTTEAMS_COORD_TEAM": "demo"},
    }
    updated_claude = json.loads(claude_settings.read_text(encoding="utf-8"))
    hook_cmd = updated_claude["hooks"]["SessionStart"][0]["hooks"][0]["command"]
    assert "agentteams coord hook-check --team demo" in hook_cmd
    assert "python3 -m agentteams.coord" not in hook_cmd


def test_sh2_fleet_status_reports_quarantine_and_dlq_alerts(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    q_dir = bus_dir / "alpha" / "quarantine"
    q_dir.mkdir(parents=True)
    (q_dir / "bad.json").write_text("{}", encoding="utf-8")

    report = coord.fleet_status(bus_dir, team_roots_file=tmp_path / "missing-teams.json")
    assert report["teams"][0]["quarantine_count"] == 1
    assert any("alpha: dlq=0 quarantine=1" in a for a in report["alerts"])
    table = coord.format_fleet_status_table(report)
    assert "QUAR" in table
    assert "ALERTS:" in table


def test_sh3_mcp_server_error_log_0600_nofollow(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    mcp_coord._log_server_error(bus_dir, "test startup failure")
    log_path = bus_dir / "mcp-server.err.log"
    assert log_path.is_file()
    if os.name == "posix":
        assert stat.S_IMODE(log_path.stat().st_mode) == 0o600
    assert "test startup failure" in log_path.read_text(encoding="utf-8")


def test_sh4_outbox_drain_pins_sender_and_moves_to_sent(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    repo = tmp_path / "alpha-repo"
    outbox = repo / ".agentteams" / "outbox"
    outbox.mkdir(parents=True)
    # Attacker tries to spoof 'from': 'root' — must be pinned to 'alpha'
    (outbox / "msg1.json").write_text(
        json.dumps({"from": "spoofed", "to": "beta", "subject": "Hi", "body": "Outbox body"}),
        encoding="utf-8",
    )

    drained = coord_daemon.drain_workspace_outbox(bus_dir, team="alpha", workspace_root=repo, dry_run=False)
    assert len(drained) == 1
    assert drained[0]["sender"] == "alpha"
    assert (outbox / "sent" / "msg1.json").is_file()

    # Verify enqueued message on beta's bus has pinned sender 'alpha'
    beta_new = list((bus_dir / "beta" / "new").glob("*.json"))
    assert len(beta_new) == 1
    env = _coord_bus._read_bus_json(beta_new[0])
    assert env["from"] == "alpha"


def test_enable_coord_mcp_json_upgrades_absolute_entry_in_place(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    repo = tmp_path / "demo"
    (repo / ".agentteams").mkdir(parents=True)
    (repo / ".agentteams" / "brief.json").write_text(json.dumps({"team_id": "demo"}), encoding="utf-8")
    old_entry = {
        "command": "/opt/example-venv/bin/python",
        "args": ["-m", "agentteams.mcp_servers.coord", "--team", "demo", "--root", "."],
    }
    other = {"command": "other-server", "args": []}
    (repo / ".mcp.json").write_text(
        json.dumps({"mcpServers": {"other": other, "agentteams-coord": old_entry}, "extra": 1}),
        encoding="utf-8",
    )

    res = enable_coord_fleet([repo], home_dir=home)
    assert res["repos"][0]["workspace_mcp"]["changed"] is True
    text = (repo / ".mcp.json").read_text(encoding="utf-8")
    cfg = json.loads(text)
    assert cfg["extra"] == 1
    assert cfg["mcpServers"]["other"] == other
    assert cfg["mcpServers"]["agentteams-coord"]["command"] == "agentteams"
    assert sys.executable not in text and "example-venv" not in text

    res2 = enable_coord_fleet([repo], home_dir=home)
    assert res2["repos"][0]["workspace_mcp"]["changed"] is False
    assert (repo / ".mcp.json").read_text(encoding="utf-8") == text
