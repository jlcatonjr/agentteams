"""Tests for agentteams.ide_overlays, CLI --ide dispatch, and --doctor IDE overlay advisories."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from agentteams import doctor, ide_overlays
from agentteams.cli.parser import _build_parser


@pytest.mark.parametrize("ide", ide_overlays.SUPPORTED_IDES)
def test_emit_ide_overlay_inert_idempotent_and_opsec_clean(tmp_path: Path, ide: str) -> None:
    res1 = ide_overlays.emit_ide_overlay(ide, tmp_path, team_slug="agentteams")
    assert len(res1.written) >= 2
    assert res1.unchanged == ()

    # Idempotency: second run writes nothing
    res2 = ide_overlays.emit_ide_overlay(ide, tmp_path, team_slug="agentteams")
    assert res2.written == ()
    assert set(res2.unchanged) == set(res1.written)

    # Security invariants across every emitted file
    for rel in res1.written:
        assert rel.startswith(f".{ide}/")
        text = (tmp_path / rel).read_text(encoding="utf-8")
        assert "/Users/" not in text
        assert '"trust": true' not in text.lower()
        assert "trust: true" not in text.lower()
        assert 'approval_policy = "never"' not in text
        assert "http://" not in text and "https://" not in text
        if rel.endswith(".json"):
            data = json.loads(text)
            servers = data.get("mcpServers") or data.get("servers") or {}
            assert servers
            for srv in servers.values():
                if ide == "positron":
                    assert "trust" not in srv
                    assert "includeTools" not in srv
                else:
                    assert srv.get("trust") is False
                assert srv["env"].get("AGENTTEAMS_COORD_TEAM") == "agentteams"
                assert "<absolute-project-root>" in srv["args"]


def test_global_ide_examples_are_strictly_read_only_with_cross_project_warning(tmp_path: Path) -> None:
    ide_overlays.emit_ide_overlay("positron", tmp_path, team_slug="agentteams")
    assert not (tmp_path / ".positron/assistant-mcp.agentteams.example.json").exists()

    for ide, rel in (
        ("claude", ".claude/desktop-mcp.agentteams.example.json"),
    ):
        ide_overlays.emit_ide_overlay(ide, tmp_path, team_slug="agentteams")
        data = json.loads((tmp_path / rel).read_text(encoding="utf-8"))
        assert "CROSS-PROJECT EXPOSURE WARNING" in data["_warning"]
        srv = data["mcpServers"]["agentteams-coord-read"]
        assert srv["trust"] is False
        assert "coord-read" in srv["args"]
        assert srv["includeTools"] == ["coord_inbox", "coord_verify_authority"]

    ide_overlays.emit_ide_overlay("goose", tmp_path, team_slug="agentteams")
    goose_yaml = (tmp_path / ".goose/extension.agentteams.example.yaml").read_text(encoding="utf-8")
    assert "CROSS-PROJECT EXPOSURE WARNING" in goose_yaml
    assert "trust: false" in goose_yaml
    assert "coord-read" in goose_yaml
    assert "coord_inbox" in goose_yaml
    assert "coord_verify_authority" in goose_yaml
    assert "coord_claim" not in goose_yaml
    assert "coord_ack" not in goose_yaml


def test_codex_overlay_sets_on_request_and_enabled_tools(tmp_path: Path) -> None:
    ide_overlays.emit_ide_overlay("codex", tmp_path, team_slug="agentteams")
    toml_text = (tmp_path / ".codex/ide.agentteams.example.toml").read_text(encoding="utf-8")
    assert 'approval_policy = "on-request"' in toml_text
    assert "[mcp_servers.agentteams-coord]" in toml_text
    assert 'AGENTTEAMS_COORD_TEAM = "agentteams"' in toml_text
    assert "enabled_tools = [" in toml_text


def test_overlay_refuses_symlinks_and_bad_team_slugs(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (tmp_path / ".positron").symlink_to(outside)
    with pytest.raises(ValueError, match="symlink"):
        ide_overlays.emit_ide_overlay("positron", tmp_path)

    with pytest.raises(ValueError, match="--team-id"):
        ide_overlays.emit_ide_overlay("codex", tmp_path, team_slug="../evil")


def test_cli_parser_accepts_all_supported_ide_targets() -> None:
    parser = _build_parser()
    for ide in ide_overlays.SUPPORTED_IDES:
        args = parser.parse_args(["--ide", ide, "--dry-run"])
        assert args.ide == ide
        assert args.dry_run is True


def test_doctor_ide_overlay_advisories(tmp_path: Path) -> None:
    # Positron without AGENTS.md
    (tmp_path / ".positron").mkdir()
    # Codex with approval_policy = "never" and missing enabled_tools
    (tmp_path / ".codex").mkdir()
    (tmp_path / ".codex" / "config.toml").write_text(
        'approval_policy = "never"\n[mcp_servers.foo]\ncommand = "x"\n',
        encoding="utf-8",
    )
    # Claude overlay without hooks/constitutional-gate.py
    ide_overlays.emit_ide_overlay("claude", tmp_path, team_slug="agentteams")

    lines, fails = doctor._ide_overlays(tmp_path)
    assert fails == 0
    joined = "\n".join(lines)
    assert "AGENTS.md" in joined
    assert 'approval_policy = "never"' in joined
    assert "enabled_tools" in joined
    assert "constitutional-gate.py" in joined
