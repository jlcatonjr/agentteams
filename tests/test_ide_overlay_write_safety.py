"""Overlay writes replace files instead of writing through them (hard links, permission errors)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from agentteams.ide_android_studio import run_ide_overlay as run_android_studio
from agentteams.ide_overlays import emit_ide_overlay, render_overlay_files, run_ide_overlay


def _first_file(ide: str) -> str:
    return next(iter(render_overlay_files(ide)))


@pytest.mark.parametrize("ide", ["android-studio", "positron", "codex", "claude", "goose", "grok"])
def test_hard_linked_destination_is_replaced_not_written_through(tmp_path: Path, ide: str) -> None:
    rel = _first_file(ide) if ide != "android-studio" else ".android-studio/README.md"
    live = tmp_path / "live-config"
    live.write_text("live settings\n", encoding="utf-8")
    dest = tmp_path / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    os.link(live, dest)
    emit_ide_overlay(ide, tmp_path)
    assert live.read_text(encoding="utf-8") == "live settings\n"
    assert dest.stat().st_nlink == 1


@pytest.mark.parametrize("ide", ["positron", "codex"])
def test_no_temp_files_left_behind(tmp_path: Path, ide: str) -> None:
    emit_ide_overlay(ide, tmp_path)
    assert not [p for p in tmp_path.rglob(".agentteams-*.tmp")]


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores directory permissions")
@pytest.mark.parametrize("runner,ide", [(run_ide_overlay, "codex"), (run_android_studio, "android-studio")])
def test_permission_error_is_exit_2(tmp_path: Path, runner, ide: str) -> None:
    proj = tmp_path / "proj"
    proj.mkdir()
    proj.chmod(0o555)
    try:
        assert runner(ide, str(proj)) == 2
    finally:
        proj.chmod(0o755)
