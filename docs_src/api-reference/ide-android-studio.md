# `ide_android_studio` — inert Android Studio IDE overlay

> *Source: `agentteams/ide_android_studio.py`*

Emits inert example configuration files under `<project>/.android-studio/` for Android Studio 2026.2.3+ paired with existing multi-agent frameworks (`claude`, `codex`, `antigravity`). See the [Android Studio Integration Guide](../android-studio-guide.md).

## Public API

- `render_mcp_example(team_slug: str | None = None, project_root: Path | None = None) -> str` — returns the JSON for `.android-studio/mcp.agentteams.example.json`: `agentteams --serve-mcp coord --project <root>`, `trust: false`, an explicit `includeTools` allowlist, the team pinned through `AGENTTEAMS_COORD_TEAM`, zero remote URLs.
- `check_team_slug(team_slug: str | None) -> str | None` — validates `--team-id` against `TEAM_SLUG_RE` (`ValueError` otherwise).
- `render_overlay_files(team_slug: str | None = None, project_root: Path | None = None) -> dict[str, str]` — returns `{relative_posix_path: content}` for all inert overlay files (`mcp.agentteams.example.json`, `aiexclude.agentteams.example`, `README.md`).
- `emit_android_studio_overlay(project_root: Path, *, team_slug: str | None = None, dry_run: bool = False) -> OverlayResult` — idempotently writes the inert overlay under `project_root/.android-studio/` (refuses symlinks and never writes outside `.android-studio/`).
- `run_ide_overlay(ide: str, project: str | None = None, *, team_slug: str | None = None, dry_run: bool = False) -> int` — CLI handler for `--ide <ide>`.
- `write_replacing(root: Path, target: Path, content: str) -> None` — writes an overlay file by renaming a temporary file over it, so a hard link or symlink at the destination is replaced, never written through; every directory from `root` down must be a real directory. Shared by every `--ide` target.
