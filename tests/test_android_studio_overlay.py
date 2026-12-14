"""Tests for Android Studio IDE overlay (--ide android-studio) and --doctor checks (Track B)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from agentteams.cli.app import main as cli_main
from agentteams.doctor import _android_studio
from agentteams.ide_android_studio import (
    AIEXCLUDE_EXAMPLE_NAME,
    ALLOWED_MCP_SERVER_KEYS,
    ALLOWED_MCP_TOP_KEYS,
    MCP_EXAMPLE_NAME,
    OVERLAY_DIR_NAME,
    README_NAME,
    emit_android_studio_overlay,
)


def test_mcp_example_schema_and_least_privilege(tmp_path: Path) -> None:
    """Exact JSON schema validation: trust=false, non-empty includeTools, zero remote URLs, zero /Users/ paths."""
    res = emit_android_studio_overlay(tmp_path, team_slug="demo-team")
    assert f"{OVERLAY_DIR_NAME}/{MCP_EXAMPLE_NAME}" in res.written
    assert f"{OVERLAY_DIR_NAME}/{AIEXCLUDE_EXAMPLE_NAME}" in res.written
    assert f"{OVERLAY_DIR_NAME}/{README_NAME}" in res.written
    # B3 failed: acp.agentteams.example.json MUST NOT be emitted.
    assert not (tmp_path / OVERLAY_DIR_NAME / "acp.agentteams.example.json").exists()

    mcp_path = tmp_path / OVERLAY_DIR_NAME / MCP_EXAMPLE_NAME
    raw = mcp_path.read_text(encoding="utf-8")
    assert "/Users/" not in raw
    assert "http://" not in raw and "https://" not in raw

    data = json.loads(raw)
    assert set(data.keys()).issubset(ALLOWED_MCP_TOP_KEYS)
    assert "agentteams-coord" in data["mcpServers"]
    srv = data["mcpServers"]["agentteams-coord"]
    assert set(srv.keys()).issubset(ALLOWED_MCP_SERVER_KEYS)
    assert srv["trust"] is False
    assert isinstance(srv["includeTools"], list) and len(srv["includeTools"]) > 0
    assert "--team" in srv["args"] and "demo-team" in srv["args"]


def test_inert_only_guarantee_does_not_touch_existing_aiexclude(tmp_path: Path) -> None:
    """Overlay never writes to ~/ or overwrites an existing repo-root .aiexclude."""
    existing = tmp_path / ".aiexclude"
    existing.write_text("# operator custom\n*.jks\n", encoding="utf-8")

    emit_android_studio_overlay(tmp_path, team_slug="demo")
    assert existing.read_text(encoding="utf-8") == "# operator custom\n*.jks\n"

    # All emitted files live strictly under .android-studio/
    top_entries = {p.name for p in tmp_path.iterdir()}
    assert top_entries == {".aiexclude", OVERLAY_DIR_NAME}


def test_overlay_idempotency_produces_zero_diff(tmp_path: Path) -> None:
    """Re-running the overlay produces zero written files and identical bytes."""
    first = emit_android_studio_overlay(tmp_path, team_slug="demo")
    assert len(first.written) == 3
    assert len(first.unchanged) == 0

    second = emit_android_studio_overlay(tmp_path, team_slug="demo")
    assert second.written == ()
    assert len(second.unchanged) == 3


def test_cli_ide_android_studio_standalone(tmp_path: Path) -> None:
    """CLI --ide android-studio --project <dir> exits 0 and emits inert overlay."""
    rc = cli_main(["--ide", "android-studio", "--project", str(tmp_path), "--team-id", "my-team"])
    assert rc == 0
    assert (tmp_path / OVERLAY_DIR_NAME / MCP_EXAMPLE_NAME).is_file()
    assert (tmp_path / OVERLAY_DIR_NAME / AIEXCLUDE_EXAMPLE_NAME).is_file()


def test_doctor_non_android_workspace_is_silent(tmp_path: Path) -> None:
    """Non-Android/JetBrains workspaces emit no Android Studio section."""
    lines, fails = _android_studio(tmp_path)
    assert lines == []
    assert fails == 0


def test_doctor_missing_aiexclude_vscode_mcp_and_gradle_advisory(tmp_path: Path) -> None:
    """--doctor warns on missing .aiexclude, .vscode/mcp.json, and Gradle auto-sync."""
    (tmp_path / "build.gradle.kts").write_text("plugins {}\n", encoding="utf-8")
    vscode = tmp_path / ".vscode"
    vscode.mkdir()
    (vscode / "mcp.json").write_text("{}\n", encoding="utf-8")

    lines, fails = _android_studio(tmp_path, platform_name="darwin")
    joined = "\n".join(lines)
    assert fails == 0
    assert "mcp.json" in joined and "IDE-global" in joined
    assert ".aiexclude is missing" in joined
    assert "Gradle auto-sync" in joined


def test_doctor_partial_aiexclude_warns_missing_patterns(tmp_path: Path) -> None:
    """--doctor detects partial .aiexclude missing gradle.properties or *.jks."""
    (tmp_path / ".idea").mkdir()
    (tmp_path / ".aiexclude").write_text(
        "*.keystore\nlocal.properties\ngoogle-services.json\n",
        encoding="utf-8",
    )

    lines, fails = _android_studio(tmp_path, platform_name="linux")
    joined = "\n".join(lines)
    assert fails == 0
    assert "*.jks" in joined
    assert "gradle.properties" in joined


def test_doctor_windows_host_with_sh_launcher_advises_wsl(tmp_path: Path) -> None:
    """--doctor advises WSL when Windows host has .sh confinement launchers."""
    (tmp_path / ".idea").mkdir()
    (tmp_path / ".aiexclude").write_text(
        "*.jks\n*.keystore\nlocal.properties\ngradle.properties\ngoogle-services.json\n",
        encoding="utf-8",
    )
    sb = tmp_path / "sandbox"
    sb.mkdir()
    (sb / "confine-run.sh").write_text("#!/usr/bin/env bash\n", encoding="utf-8")

    lines, fails = _android_studio(tmp_path, platform_name="win32")
    joined = "\n".join(lines)
    assert fails == 0
    assert "WSL" in joined
