"""Tests for Grok Build coordination MCP wiring and coord_daemon runner compatibility."""

from __future__ import annotations

import tomllib
from pathlib import Path

from agentteams import _coord_bus, coord_daemon, grok_config_emit, mcp_catalog


def test_grok_mcp_catalog_wires_coord_read_into_config_toml(tmp_path: Path) -> None:
    manifest = {
        "host_features": ["grok:mcp", "grok:sandbox"],
        "agent_slug_list": ["orchestrator"],
        "mcp_catalog": ["agentteams-coord-read"],
        "mcp_servers": [],
        "workstream_expert_slugs": [],
    }
    mcp_catalog.expand(manifest, "grok")
    ids = [s["server_id"] for s in manifest["mcp_servers"]]
    assert "agentteams-coord-read" in ids

    res = grok_config_emit.emit_grok_config(
        servers=manifest["mcp_servers"],
        features=manifest["host_features"],
        output_root=tmp_path,
    )
    cfg_path = tmp_path / ".grok" / "config.toml"
    assert cfg_path.is_file(), res
    parsed = tomllib.loads(cfg_path.read_text(encoding="utf-8"))
    assert "agentteams-coord-read" in parsed.get("mcp_servers", {})
    entry = parsed["mcp_servers"]["agentteams-coord-read"]
    assert entry["command"] == "agentteams"
    assert entry["args"] == ["--serve-mcp", "coord-read"]


def test_grok_coord_daemon_dry_run_runner(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    ws = tmp_path / "repo"
    ws.mkdir()
    msg_path = _coord_bus.enqueue_message(
        bus_dir,
        recipient="agentteams",
        sender="infrastructure-management",
        subject="grok runner smoke",
        body="test",
        directive_id="DIR-TEST-001",
    )
    mtime = msg_path.stat().st_mtime
    res = coord_daemon.poll_once(
        bus_dir,
        {"agentteams": ws},
        runner_cmd=["grok", "-p"],
        dry_run=True,
        now=mtime + 35.0,
    )
    assert len(res) == 1
    assert res[0]["team"] == "agentteams"
    assert res[0]["action"] == "dispatch"
