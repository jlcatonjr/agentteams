"""ide_android_studio.py — Inert Android Studio IDE overlay emitter (``--ide android-studio``).

Emits inert example configuration files under ``<project>/.android-studio/`` for Android Studio
2026.2.3+ paired with existing multi-agent frameworks (``claude``, ``codex``, ``antigravity``).

Security invariants (Track B spec):
- **Inert-only:** Never writes to ``~/``, ``<PathManager.getConfigDir()>/mcp.json``,
  ``~/.android/studio/agent/acp.json``, or a repo-root ``.aiexclude``.
- **Least privilege (C-3):** Emitted ``LocalMcpServerConfig`` sets ``"trust": false``,
  explicit ``"includeTools"`` allowlist, the team pinned via ``AGENTTEAMS_COORD_TEAM``, and zero remote URLs.
- **ACP confinement gate (B3):** ``acp.agentteams.example.json`` is intentionally omitted
  because live B3 probing did not pass (installed ``claude`` CLI has no ``--acp`` flag,
  ``antigravity-acp`` is absent, and ``goose acp`` does not enforce ``PreToolUse`` exit-2
  denial). Users are directed to the Claude Code JetBrains plugin (27310) or Android
  Studio's integrated terminal.

Stdlib only.
"""

from __future__ import annotations

import json
import os
import re
import stat
import sys
import tempfile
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
    "*.env\n"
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
    "> the team explicitly (`AGENTTEAMS_COORD_TEAM` in `env`). `coord_ack` is the one\n"
    "> allowed tool that writes outside this team: on a completion outcome it sends one\n"
    "> reply to the message's original sender (pass `notify_sender: false` to skip it).\n"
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


#: A team slug as briefs spell ``team_id``; anything else could inject an argument or env value.
TEAM_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}\Z")
ROOT_PLACEHOLDER = "<absolute-project-root>"


def check_team_slug(team_slug: str | None) -> str | None:
    """Validate an optional team slug.

    Args:
        team_slug: The ``--team-id`` value, or ``None``.

    Returns:
        The stripped slug, or ``None`` when none was given.

    Raises:
        ValueError: The slug is not lowercase letters, digits and hyphens.
    """
    if team_slug is None or not team_slug.strip():
        return None
    slug = team_slug.strip()
    if not TEAM_SLUG_RE.match(slug):
        raise ValueError(f"--team-id must match {TEAM_SLUG_RE.pattern}: {slug!r}")
    return slug


def render_mcp_example(team_slug: str | None = None, project_root: Path | None = None) -> str:
    """Return the JSON for ``.android-studio/mcp.agentteams.example.json``.

    The server is launched the canonical way, ``agentteams --serve-mcp coord --project ROOT``
    (``agentteams/templates/mcp/agentteams-coord.json``), with the team pinned through
    ``AGENTTEAMS_COORD_TEAM`` when a slug is given (otherwise from ROOT's brief).

    Args:
        team_slug: The team to pin, or ``None`` to use the project's brief.
        project_root: The absolute project root; ``None`` writes a placeholder.

    Returns:
        The JSON text, newline-terminated.

    Raises:
        ValueError: *team_slug* is malformed.
    """
    slug = check_team_slug(team_slug)
    root = str(project_root.resolve()) if project_root is not None else ROOT_PLACEHOLDER
    payload = {
        "mcpServers": {
            "agentteams-coord": {
                "command": "agentteams",
                "args": ["--serve-mcp", "coord", "--project", root],
                "env": {"AGENTTEAMS_COORD_TEAM": slug} if slug else {},
                "enabled": True,
                "trust": False,
                "includeTools": list(DEFAULT_COORD_INCLUDE_TOOLS),
                "excludeTools": [],
            }
        },
        "disabledServers": {},
    }
    return json.dumps(payload, indent=2) + "\n"


def render_overlay_files(team_slug: str | None = None, project_root: Path | None = None) -> dict[str, str]:
    """Return every inert Android Studio overlay file.

    Args:
        team_slug: The team to pin in the MCP example, or ``None``.
        project_root: The absolute project root for the MCP example, or ``None`` for a placeholder.

    Returns:
        ``{relative_posix_path: content}``.

    Raises:
        ValueError: *team_slug* is malformed.
    """
    return {
        f"{OVERLAY_DIR_NAME}/{MCP_EXAMPLE_NAME}": render_mcp_example(team_slug=team_slug, project_root=project_root),
        f"{OVERLAY_DIR_NAME}/{AIEXCLUDE_EXAMPLE_NAME}": AIEXCLUDE_EXAMPLE_CONTENT,
        f"{OVERLAY_DIR_NAME}/{README_NAME}": OVERLAY_README_CONTENT,
    }


def write_replacing(root: Path, target: Path, content: str) -> None:
    """Write *content* to *target* by renaming a temporary file over it, never writing through it.

    A hard link or a symlink at *target* is replaced, not written through, so a file it points to
    (for example a live ``.codex/config.toml``) is left alone. Every directory from *root* down to
    ``target.parent`` must be a real directory, not a symlink.

    Args:
        root: The resolved project root; *target* must lie under it.
        target: The file to write.
        content: The text to write (UTF-8).

    Returns:
        None.

    Raises:
        ValueError: A directory on the path is a symlink or not a directory, or changed during the write.
        OSError: The write itself failed.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    parts = target.parent.relative_to(root).parts
    current = root
    for part in parts:
        current = current / part
        if not stat.S_ISDIR(os.lstat(current).st_mode):
            raise ValueError(f"Refusing to write through symlink or non-directory: {current}")
    before = os.lstat(target.parent).st_ino
    fd, tmp = tempfile.mkstemp(dir=target.parent, prefix=".agentteams-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(content)
        os.chmod(tmp, 0o644)
        if os.lstat(target.parent).st_ino != before:
            raise ValueError(f"Refusing to write: {target.parent} changed during the write")
        os.replace(tmp, target)
    finally:
        if os.path.lexists(tmp):   # only after a failure: a successful replace moved it
            os.unlink(tmp)


def emit_android_studio_overlay(
    project_root: Path,
    *,
    team_slug: str | None = None,
    dry_run: bool = False,
) -> OverlayResult:
    """Idempotently write the inert overlay files under ``project_root/.android-studio/``.

    Never writes outside ``project_root/.android-studio/`` and refuses to follow symlinks.

    Args:
        project_root: The project to write into.
        team_slug: The team to pin in the MCP example, or ``None``.
        dry_run: Report what would be written without writing.

    Returns:
        The files written (or that would be) and those already up to date.

    Raises:
        ValueError: A target is a symlink or outside the project, or *team_slug* is malformed.
    """
    root = project_root.resolve()
    overlay_dir = root / OVERLAY_DIR_NAME
    if overlay_dir.is_symlink():
        raise ValueError(f"Refusing to write through symlink: {overlay_dir}")

    files = render_overlay_files(team_slug=team_slug)   # root stays a placeholder: no home path in a committable file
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
            write_replacing(root, target, content)

    return OverlayResult(written=tuple(written), unchanged=tuple(unchanged), dry_run=dry_run)


def run_ide_overlay(
    ide: str,
    project: str | None = None,
    *,
    team_slug: str | None = None,
    dry_run: bool = False,
) -> int:
    """CLI handler for ``--ide <ide>``.

    Args:
        ide: The IDE target; only ``android-studio`` is supported.
        project: The project root (default: the current directory).
        team_slug: The ``--team-id`` value, or ``None``.
        dry_run: Report without writing.

    Returns:
        0 on success; 2 for an unsupported IDE or a refused write.

    Raises:
        Nothing: refusals are reported on stderr.
    """
    if ide != "android-studio":
        print(f"Unsupported --ide target: {ide!r}", file=sys.stderr)
        return 2
    root = Path(project or ".").resolve()
    try:
        result = emit_android_studio_overlay(root, team_slug=team_slug, dry_run=dry_run)
    except (ValueError, OSError) as exc:
        print(f"--ide android-studio: refused: {exc}", file=sys.stderr)
        return 2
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
    "TEAM_SLUG_RE",
    "check_team_slug",
    "MCP_EXAMPLE_NAME",
    "OVERLAY_DIR_NAME",
    "OVERLAY_README_CONTENT",
    "OverlayResult",
    "README_NAME",
    "emit_android_studio_overlay",
    "render_mcp_example",
    "render_overlay_files",
    "run_ide_overlay",
    "write_replacing",
]
