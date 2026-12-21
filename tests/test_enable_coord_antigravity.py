"""Tests for the Antigravity live MCP config written by ``agentteams --enable-coord``."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from agentteams.cli.enable_coord import antigravity_coord_mcp_entry, enable_coord_fleet

_TEMPLATE = Path(__file__).resolve().parents[1] / "agentteams" / "templates" / "mcp" / "agentteams-coord.json"


def _repo(tmp_path: Path, *, agents_dir: bool = True) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "brief.json").write_text(json.dumps({"team_id": "alpha"}), encoding="utf-8")
    if agents_dir:
        (repo / ".agents").mkdir()
    return repo


def _run(tmp_path: Path, repo: Path, **kw: object) -> dict:
    return enable_coord_fleet([repo], home_dir=tmp_path / "home", configure_global_agy=False, **kw)


def test_entry_matches_template_launch_and_has_no_paths() -> None:
    tpl = json.loads(_TEMPLATE.read_text(encoding="utf-8"))
    entry = antigravity_coord_mcp_entry("alpha")
    assert entry["command"] == tpl["command"]
    assert entry["args"][: len(tpl["args"])] == tpl["args"]
    assert entry["env"] == {"AGENTTEAMS_COORD_TEAM": "alpha"}
    blob = json.dumps(entry)
    assert str(Path.home()) not in blob and os.sep + "Users" not in blob and "python" not in blob


def test_rejects_bad_slug() -> None:
    with pytest.raises(ValueError):
        antigravity_coord_mcp_entry("../evil")


def test_entry_with_peer_pointers_and_encryption_mode(tmp_path: Path) -> None:
    entry = antigravity_coord_mcp_entry("alpha", allow_peer_pointers=True, encryption_mode="required")
    assert entry["env"] == {
        "AGENTTEAMS_COORD_TEAM": "alpha",
        "AGENTTEAMS_COORD_ALLOW_POINTERS": "1",
        "AGENTTEAMS_COORD_ENCRYPTION": "required",
    }
    with pytest.raises(ValueError):
        antigravity_coord_mcp_entry("alpha", encryption_mode="bogus")

    repo = _repo(tmp_path)
    res = _run(tmp_path, repo, allow_peer_pointers=True, encryption_mode="optional")
    assert res["repos"][0]["workspace_mcp"]["changed"] is True
    assert res["repos"][0]["antigravity_mcp"]["changed"] is True
    mcp_data = json.loads((repo / ".mcp.json").read_text(encoding="utf-8"))
    agy_data = json.loads((repo / ".agents" / "mcp_config.json").read_text(encoding="utf-8"))
    expected = {
        "AGENTTEAMS_COORD_TEAM": "alpha",
        "AGENTTEAMS_COORD_ALLOW_POINTERS": "1",
        "AGENTTEAMS_COORD_ENCRYPTION": "optional",
    }
    assert mcp_data["mcpServers"]["agentteams-coord"]["env"] == expected
    assert agy_data["mcpServers"]["agentteams-coord-alpha"]["env"] == expected
    assert "agentteams-coord" not in agy_data["mcpServers"]


def test_writes_merges_and_is_idempotent(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    cfg = repo / ".agents" / "mcp_config.json"
    cfg.write_text(json.dumps({"mcpServers": {"other": {"command": "x"}}, "keep": 1}), encoding="utf-8")
    r1 = _run(tmp_path, repo)
    assert r1["repos"][0]["antigravity_mcp"]["changed"] is True
    data = json.loads(cfg.read_text(encoding="utf-8"))
    assert data["keep"] == 1 and data["mcpServers"]["other"] == {"command": "x"}
    assert data["mcpServers"]["agentteams-coord-alpha"] == antigravity_coord_mcp_entry("alpha")
    assert "agentteams-coord" not in data["mcpServers"]
    before = cfg.read_text(encoding="utf-8")
    r2 = _run(tmp_path, repo)
    assert r2["repos"][0]["antigravity_mcp"]["changed"] is False
    assert cfg.read_text(encoding="utf-8") == before


def test_dry_run_writes_nothing(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    r = _run(tmp_path, repo, dry_run=True)
    assert r["repos"][0]["antigravity_mcp"]["changed"] is True
    assert not (repo / ".agents" / "mcp_config.json").exists()


def test_skipped_without_agents_dir(tmp_path: Path) -> None:
    repo = _repo(tmp_path, agents_dir=False)
    r = _run(tmp_path, repo)
    assert r["repos"][0]["antigravity_mcp"]["action"] == "skipped-no-agents-dir"
    assert not (repo / ".agents").exists()


def test_refuses_symlinked_config(tmp_path: Path) -> None:
    repo = _repo(tmp_path)
    target = tmp_path / "elsewhere.json"
    target.write_text("{}", encoding="utf-8")
    (repo / ".agents" / "mcp_config.json").symlink_to(target)
    with pytest.raises(ValueError, match="symlink"):
        _run(tmp_path, repo)
    assert target.read_text(encoding="utf-8") == "{}"


def test_refuses_symlinked_agents_dir(tmp_path: Path) -> None:
    repo = _repo(tmp_path, agents_dir=False)
    real = tmp_path / "realagents"
    real.mkdir()
    (repo / ".agents").symlink_to(real, target_is_directory=True)
    with pytest.raises(ValueError, match="symlink"):
        _run(tmp_path, repo)
    assert not (real / "mcp_config.json").exists()
