"""ide_android_studio.py — Inert Android Studio IDE overlay emitter (``--ide android-studio``).

Emits inert example configuration files under ``<project>/.android-studio/`` for Android Studio
2026.2.3+ paired with existing multi-agent frameworks (``claude``, ``codex``, ``antigravity``).

Security invariants (Track B spec):
- **Inert-only:** Never writes to ``~/``, ``<PathManager.getConfigDir()>/mcp.json``,
  ``~/.android/studio/agent/acp.json``, or a repo-root ``.aiexclude``.
- **Least privilege (C-3):** Emitted ``LocalMcpServerConfig`` sets ``"trust": false``,
  explicit ``"includeTools"`` allowlist, explicit ``--team <slug>``, and zero remote URLs.
- **ACP confinement gate (B3):** ``acp.agentteams.example.json`` is intentionally omitted
  because live B3 probing did not pass (installed ``claude`` CLI has no ``--acp`` flag,
  ``antigravity-acp`` is absent, and ``goose acp`` does not enforce ``PreToolUse`` exit-2
  denial). Users are directed to the Claude Code JetBrains plugin (27310) or Android
  Studio's integrated terminal.

Stdlib only.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

OVERLAY_DIR_NAME = ".android-studio"
MCP_EXAMPLE_NAME = "mcp.agentteams.example.json"
AIEXCLUDE_EXAMPLE_NAME = "aiexclude.agentteams.example"
README_NAME = "README.md"

ALLOWED_MCP_TOP_KEYS = frozenset({
    "mcpServers",
    "disabledServers",
    "excludeTools",
    "mcpServersMetadata",
    "registryUrl",
})
ALLOWED_MCP_SERVER_KEYS = frozenset({
    "command",
    "args",
    "env",
    "enabled",
    "trust",
    "includeTools",
    "excludeTools",
})
DEFAULT_COORD_INCLUDE_TOOLS = (
    "coord_inbox",
    "coord_read_pointer",
    "coord_verify_authority",
    "coord_claim",
    "coord_ack",
)

AIEXCLUDE_EXAMPLE_CONTENT = (
    "# Governs Gemini in Android Studio plugin ONLY (not ACP/MCP subprocesses or Gradle sync)\n"
    "*.jks\n"
    "*.keystore\n"
    "local.properties\n"
    "gradle.properties\n"
    "google-services.json\n"
    ".env\n"
    ".env.*\n"
    ".gradle/\n"
    "build/\n"
    "app/build/\n"
    ".agentteams/\n"
)

OVERLAY_README_CONTENT = (
    "# Android Studio IDE Overlay (Inert Examples)\n"
    "\n"
    "These files are **inert examples** emitted by `agentteams --ide android-studio`.\n"
    "`agentteams` never modifies your live Android Studio profile or repo-root `.aiexclude`.\n"
    "\n"
    "## 1. Local MCP (`mcp.agentteams.example.json`)\n"
    "\n"
    "Android Studio reads MCP configuration from its **IDE-global** config directory\n"
    "(`<PathManager.getConfigDir()>/mcp.json`), **not** `.vscode/mcp.json`:\n"
    "\n"
    "- macOS (2026.2.3): `~/Library/Application Support/Google/AndroidStudio2026.2.3/mcp.json`\n"
    "- Linux: `~/.config/Google/AndroidStudio2026.2.3/mcp.json`\n"
    "- Windows: `%APPDATA%\\Google\\AndroidStudio2026.2.3\\mcp.json`\n"
    "\n"
    "> **Cross-Project Exposure Warning:** Because `mcp.json` is IDE-global, any server\n"
    "> added there is visible to **every** project opened in Android Studio. Keep\n"
    "> `\"trust\": false`, retain the explicit `\"includeTools\"` allowlist, and bind\n"
    "> `--team <slug>` explicitly.\n"
    "\n"
    "## 2. Exclusions (`aiexclude.agentteams.example`)\n"
    "\n"
    "Copy or merge `aiexclude.agentteams.example` into repo-root `.aiexclude`.\n"
    "`.aiexclude` governs the **Gemini in Android Studio plugin only** — it does **not**\n"
    "restrict ACP/MCP child processes or Gradle sync.\n"
    "\n"
    "## 3. Gradle Auto-Sync Risk\n"
    "\n"
    "`build.gradle`, `build.gradle.kts`, `settings.gradle`, and `settings.gradle.kts`\n"
    "execute code during IDE sync. Review changes to these files before syncing.\n"
    "\n"
    "## 4. ACP Confinement Gate (B3 Fallback)\n"
    "\n"
    "An `acp.agentteams.example.json` file is intentionally **not** emitted because live\n"
    "B3 confinement probing did not verify `PreToolUse` (`constitutional-gate.py`) exit-2\n"
    "enforcement over native ACP stdio. Use the **Claude Code JetBrains plugin (`27310`)**\n"
    "or Android Studio's **integrated terminal** (with `sandbox/confine-run.sh` on\n"
    "macOS/Linux, or WSL on Windows).\n"
)


@dataclass(frozen=True)
class OverlayResult:
    """Outcome of emitting the Android Studio IDE overlay."""

    written: tuple[str, ...]
    unchanged: tuple[str, ...]
    dry_run: bool = False


def render_mcp_example(team_slug: str | None = None) -> str:
    """Return the canonical JSON string for ``.android-studio/mcp.agentteams.example.json``."""
    slug = (team_slug or "").strip() or "<team-slug>"
    payload = {
        "mcpServers": {
            "agentteams-coord": {
                "command": "python3",
                "args": ["-m", "agentteams.coord_mcp", "--team", slug, "--root", "."],
                "env": {},
                "enabled": True,
                "trust": False,
                "includeTools": list(DEFAULT_COORD_INCLUDE_TOOLS),
                "excludeTools": [],
            }
        },
        "disabledServers": {},
        "excludeTools": [],
    }
    return json.dumps(payload, indent=2) + "\n"


def render_overlay_files(team_slug: str | None = None) -> dict[str, str]:
    """Return ``{relative_posix_path: content}`` for all inert Android Studio overlay files."""
    return {
        f"{OVERLAY_DIR_NAME}/{MCP_EXAMPLE_NAME}": render_mcp_example(team_slug=team_slug),
        f"{OVERLAY_DIR_NAME}/{AIEXCLUDE_EXAMPLE_NAME}": AIEXCLUDE_EXAMPLE_CONTENT,
        f"{OVERLAY_DIR_NAME}/{README_NAME}": OVERLAY_README_CONTENT,
    }


def emit_android_studio_overlay(
    project_root: Path,
    *,
    team_slug: str | None = None,
    dry_run: bool = False,
) -> OverlayResult:
    """Idempotently write inert Android Studio overlay files under ``project_root/.android-studio/``.

    Never writes outside ``project_root/.android-studio/`` and refuses to follow symlinks.
    """
    root = project_root.resolve()
    overlay_dir = root / OVERLAY_DIR_NAME
    if overlay_dir.is_symlink():
        raise ValueError(f"Refusing to write through symlink: {overlay_dir}")

    files = render_overlay_files(team_slug=team_slug)
    written: list[str] = []
    unchanged: list[str] = []

    for rel, content in files.items():
        target = root / rel
        if target.is_symlink():
            raise ValueError(f"Refusing to write through symlink: {target}")
        if not target.resolve().is_relative_to(root):
            raise ValueError(f"Refusing to write outside project root: {target}")
        if target.is_file() and target.read_text(encoding="utf-8") == content:
            unchanged.append(rel)
            continue
        written.append(rel)
        if not dry_run:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")

    return OverlayResult(written=tuple(written), unchanged=tuple(unchanged), dry_run=dry_run)


def run_ide_overlay(
    ide: str,
    project: str | None = None,
    *,
    team_slug: str | None = None,
    dry_run: bool = False,
) -> int:
    """CLI handler for ``--ide <ide>``."""
    if ide != "android-studio":
        print(f"Unsupported --ide target: {ide!r}")
        return 2
    root = Path(project or ".").resolve()
    result = emit_android_studio_overlay(root, team_slug=team_slug, dry_run=dry_run)
    prefix = "[dry-run] " if dry_run else ""
    for rel in result.written:
        print(f"  +  {prefix}{rel}")
    for rel in result.unchanged:
        print(f"  ✓  {rel} (unchanged)")
    return 0


__all__ = [
    "AIEXCLUDE_EXAMPLE_CONTENT",
    "AIEXCLUDE_EXAMPLE_NAME",
    "ALLOWED_MCP_SERVER_KEYS",
    "ALLOWED_MCP_TOP_KEYS",
    "DEFAULT_COORD_INCLUDE_TOOLS",
    "MCP_EXAMPLE_NAME",
    "OVERLAY_DIR_NAME",
    "OVERLAY_README_CONTENT",
    "OverlayResult",
    "README_NAME",
    "emit_android_studio_overlay",
    "render_mcp_example",
    "render_overlay_files",
    "run_ide_overlay",
]
