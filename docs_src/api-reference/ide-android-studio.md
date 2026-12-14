# `ide_android_studio` — inert Android Studio IDE overlay

> *Source: `agentteams/ide_android_studio.py`*

Emits inert example configuration files under `<project>/.android-studio/` for Android Studio 2026.2.3+ paired with existing multi-agent frameworks (`claude`, `codex`, `antigravity`). See the [Android Studio Integration Guide](../android-studio-guide.md).

## Public API

- `render_mcp_example(team_slug: str | None = None) -> str` — returns canonical JSON for `.android-studio/mcp.agentteams.example.json` (`trust: false`, explicit `includeTools`, explicit `--team <slug>`, zero remote URLs).
- `render_overlay_files(team_slug: str | None = None) -> dict[str, str]` — returns `{relative_posix_path: content}` for all inert overlay files (`mcp.agentteams.example.json`, `aiexclude.agentteams.example`, `README.md`).
- `emit_android_studio_overlay(project_root: Path, *, team_slug: str | None = None, dry_run: bool = False) -> OverlayResult` — idempotently writes the inert overlay under `project_root/.android-studio/` (refuses symlinks and never writes outside `.android-studio/`).
- `run_ide_overlay(ide: str, project: str | None = None, *, team_slug: str | None = None, dry_run: bool = False) -> int` — CLI handler for `--ide <ide>`.
