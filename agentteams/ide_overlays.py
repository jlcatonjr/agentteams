"""ide_overlays.py — Generalized inert ``--ide <target>`` overlay registry.

Subsumes :mod:`agentteams.ide_android_studio` (preserving full backwards compatibility for
``--ide android-studio``) and provides inert example overlays for:

- **Wave 1:** ``positron`` (Posit Positron IDE, ``.positron/``) and ``codex`` (OpenAI Codex IDE/Desktop, ``.codex/``).
- **Wave 2:** ``claude`` (Claude IDE/Desktop, ``.claude/``), ``goose`` (Goose Desktop, ``.goose/``),
  and ``grok`` (Grok Build IDE, ``.grok/``).

Security invariants (``SEC-IM-MULTI-IDE-2026-12-14``, C-3, C-4, S-8):
- **Inert-only:** Emits only ``*.agentteams.example*`` and ``IDE-README.md`` (or ``README.md`` for
  Android Studio) under ``<project>/.<ide>/``; never writes to ``~/``, live IDE profiles, or
  active repo configs. Refuses symlinks and path escapes.
- **Repo-local first & read-only global examples:** Repo-local MCP examples pin ``trust: false``,
  ``AGENTTEAMS_COORD_TEAM``, and ``includeTools`` / ``enabled_tools``. Every IDE-global example
  further restricts to read-only ``coord_inbox`` + ``coord_verify_authority`` (and ``coord-read``
  server mode) with an explicit cross-project exposure warning.
- **No auto-approve / no home paths:** Never emits ``"trust": true``, ``approval_policy = "never"``,
  remote URLs, or ``/Users/`` paths.

Stdlib only.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Callable

from agentteams.ide_android_studio import (
    DEFAULT_COORD_INCLUDE_TOOLS,
    OverlayResult,
    ROOT_PLACEHOLDER,
    check_team_slug,
    emit_android_studio_overlay,
    render_overlay_files as render_android_studio_files,
)

#: All supported ``--ide`` overlay targets in canonical order.
SUPPORTED_IDES: tuple[str, ...] = (
    "android-studio",
    "positron",
    "codex",
    "claude",
    "goose",
    "grok",
)

#: Read-only tool allowlist enforced on every IDE-global MCP example.
READ_ONLY_GLOBAL_COORD_TOOLS: tuple[str, ...] = (
    "coord_inbox",
    "coord_verify_authority",
)

#: Repo-local tool allowlist for project-scoped MCP examples.
REPO_LOCAL_COORD_TOOLS: tuple[str, ...] = DEFAULT_COORD_INCLUDE_TOOLS


def _env_block(slug: str | None) -> dict[str, str]:
    return {"AGENTTEAMS_COORD_TEAM": slug} if slug else {}


def _root_str(project_root: Path | None) -> str:
    return str(project_root.resolve()) if project_root is not None else ROOT_PLACEHOLDER


# ---------------------------------------------------------------------------
# Wave 1 — Posit Positron IDE (--ide positron)
# ---------------------------------------------------------------------------

def _render_positron_files(team_slug: str | None = None, project_root: Path | None = None) -> dict[str, str]:
    slug = check_team_slug(team_slug)
    root = _root_str(project_root)

    repo_local_mcp = {
        "servers": {
            "agentteams-coord": {
                "type": "stdio",
                "command": "agentteams",
                "args": ["--serve-mcp", "coord", "--project", root],
                "env": _env_block(slug),
                "trust": False,
                "includeTools": list(REPO_LOCAL_COORD_TOOLS),
            }
        }
    }

    global_assistant_mcp = {
        "_warning": (
            "CROSS-PROJECT EXPOSURE WARNING: ~/.posit/assistant/settings.json is IDE-global across all "
            "Positron workspaces. Keep read-only coord-read mode, trust=false, and includeTools restricted "
            "to coord_inbox and coord_verify_authority."
        ),
        "mcpServers": {
            "agentteams-coord-read": {
                "command": "agentteams",
                "args": ["--serve-mcp", "coord-read", "--project", root],
                "env": _env_block(slug),
                "trust": False,
                "includeTools": list(READ_ONLY_GLOBAL_COORD_TOOLS),
            }
        },
    }

    readme = (
        "# Posit Positron IDE Overlay (Inert Examples)\n"
        "\n"
        "These files are **inert examples** emitted by `agentteams --ide positron` (Posit Positron IDE, Code OSS).\n"
        "`agentteams` never modifies your live `.vscode/mcp.json` or `~/.posit/assistant/settings.json`.\n"
        "\n"
        "## Live-Binary Gate (`UNVERIFIED-LIVE`)\n"
        "\n"
        "`Positron.app` / `positron` CLI launch, `.vscode/mcp.json`, and `~/.posit/assistant/settings.json`\n"
        "require live verification against an installed `Positron.app` build before promoting out of `UNVERIFIED-LIVE`.\n"
        "\n"
        "## 1. Repo-Local MCP (Recommended — `mcp.agentteams.example.json`)\n"
        "\n"
        "Merge into repo-local `.vscode/mcp.json`. Keeps `\"trust\": false`, pins `AGENTTEAMS_COORD_TEAM`,\n"
        "and restricts `includeTools` to `coord_inbox`, `coord_verify_authority`, `coord_claim`, `coord_ack`.\n"
        "\n"
        "## 2. IDE-Global Positron Assistant (`assistant-mcp.agentteams.example.json`)\n"
        "\n"
        "> **Cross-Project Exposure Warning:** `~/.posit/assistant/settings.json` is IDE-global and visible\n"
        "> to **every** workspace opened in Positron. Keep it strictly read-only (`coord-read` + `coord_inbox`,\n"
        "> `coord_verify_authority` only) and `\"trust\": false`.\n"
        "\n"
        "## 3. Confinement\n"
        "\n"
        "Positron does not enforce `agentteams` `PreToolUse` hooks natively. Keep `AGENTS.md` at the repo root\n"
        "and run confined agent sessions in Positron's integrated terminal using your framework's sandbox launcher.\n"
    )

    return {
        ".positron/mcp.agentteams.example.json": json.dumps(repo_local_mcp, indent=2) + "\n",
        ".positron/assistant-mcp.agentteams.example.json": json.dumps(global_assistant_mcp, indent=2) + "\n",
        ".positron/IDE-README.md": readme,
    }


# ---------------------------------------------------------------------------
# Wave 1 — OpenAI Codex IDE / Desktop (--ide codex)
# ---------------------------------------------------------------------------

def _render_codex_files(team_slug: str | None = None, project_root: Path | None = None) -> dict[str, str]:
    slug = check_team_slug(team_slug)
    root = _root_str(project_root)
    tools_toml = ", ".join(json.dumps(t) for t in REPO_LOCAL_COORD_TOOLS)
    env_line = f'env = {{ AGENTTEAMS_COORD_TEAM = {json.dumps(slug)} }}\n' if slug else "env = {}\n"

    toml_example = (
        "# Inert OpenAI Codex IDE / Desktop example emitted by `agentteams --ide codex`.\n"
        '# Review and merge into repo-local `.codex/config.toml` (keep approval_policy = "on-request").\n'
        'approval_policy = "on-request"\n'
        "\n"
        "[mcp_servers.agentteams-coord]\n"
        'command = "agentteams"\n'
        f'args = ["--serve-mcp", "coord", "--project", {json.dumps(root)}]\n'
        f"{env_line}"
        f"enabled_tools = [{tools_toml}]\n"
    )

    readme = (
        "# OpenAI Codex IDE / Desktop Overlay (Inert Examples)\n"
        "\n"
        "These files are **inert examples** emitted by `agentteams --ide codex`.\n"
        "`agentteams` never modifies your live `.codex/config.toml` or `Codex.app` profile.\n"
        "\n"
        "## Live-Binary Gate (`UNVERIFIED-LIVE`)\n"
        "\n"
        "Verify `open -a Codex <repo>`, `Codex.app` worktree window titles, and `.codex/config.toml`\n"
        "`enabled_tools` enforcement against a live `Codex.app` installation.\n"
        "\n"
        "## 1. Repo-Local MCP (`ide.agentteams.example.toml`)\n"
        "\n"
        "Merge into `.codex/config.toml`. Preserves `approval_policy = \"on-request\"` and explicit\n"
        "`enabled_tools` allowlist with `AGENTTEAMS_COORD_TEAM` pinned.\n"
        "\n"
        "## 2. Confinement\n"
        "\n"
        "GUI Codex sessions do not automatically wrap child processes in `.codex/confined-run.example.sh`.\n"
        "Use `.codex/confined-run.example.sh` in the terminal for confined / `write_policy: orchestrator-only` runs.\n"
    )

    return {
        ".codex/ide.agentteams.example.toml": toml_example,
        ".codex/IDE-README.md": readme,
    }


# ---------------------------------------------------------------------------
# Wave 2 — Claude IDE / Desktop (--ide claude)
# ---------------------------------------------------------------------------

def _render_claude_files(team_slug: str | None = None, project_root: Path | None = None) -> dict[str, str]:
    slug = check_team_slug(team_slug)
    root = _root_str(project_root)

    repo_local_mcp = {
        "mcpServers": {
            "agentteams-coord": {
                "command": "agentteams",
                "args": ["--serve-mcp", "coord", "--project", root],
                "env": _env_block(slug),
                "trust": False,
                "includeTools": list(REPO_LOCAL_COORD_TOOLS),
            }
        }
    }

    desktop_global_mcp = {
        "_warning": (
            "CROSS-PROJECT EXPOSURE WARNING: claude_desktop_config.json is IDE-global across all "
            "Claude Desktop sessions. Keep read-only coord-read mode, trust=false, and includeTools "
            "restricted to coord_inbox and coord_verify_authority."
        ),
        "mcpServers": {
            "agentteams-coord-read": {
                "command": "agentteams",
                "args": ["--serve-mcp", "coord-read", "--project", root],
                "env": _env_block(slug),
                "trust": False,
                "includeTools": list(READ_ONLY_GLOBAL_COORD_TOOLS),
            }
        },
    }

    readme = (
        "# Claude IDE / Desktop Overlay (Inert Examples)\n"
        "\n"
        "These files are **inert examples** emitted by `agentteams --ide claude`.\n"
        "`agentteams` never modifies your live `.mcp.json` or `claude_desktop_config.json`.\n"
        "\n"
        "## Live-Binary Gate (`UNVERIFIED-LIVE`)\n"
        "\n"
        "Verify `open -a Claude <repo>`, `Claude.app` Code workspace window titles, and\n"
        "`claude_desktop_config.json` reload behavior against an installed `Claude.app`.\n"
        "\n"
        "## 1. Repo-Local MCP (Recommended — `mcp.agentteams.example.json`)\n"
        "\n"
        "Merge into repo-local `.mcp.json`. Keeps `\"trust\": false`, pins `AGENTTEAMS_COORD_TEAM`,\n"
        "and restricts `includeTools`.\n"
        "\n"
        "## 2. Claude Desktop Global Config (`desktop-mcp.agentteams.example.json`)\n"
        "\n"
        "> **Cross-Project Exposure Warning:** `claude_desktop_config.json` is global to every\n"
        "> Claude Desktop conversation. Keep it strictly read-only (`coord-read` + `coord_inbox`,\n"
        "> `coord_verify_authority` only) and `\"trust\": false`.\n"
        "\n"
        "## 3. Confinement\n"
        "\n"
        "Ensure `.claude/hooks/constitutional-gate.py` is wired under `PreToolUse` in `.claude/settings.json`\n"
        "for Claude Code IDE sessions; Claude Desktop does not execute repo-local `PreToolUse` hooks.\n"
    )

    return {
        ".claude/mcp.agentteams.example.json": json.dumps(repo_local_mcp, indent=2) + "\n",
        ".claude/desktop-mcp.agentteams.example.json": json.dumps(desktop_global_mcp, indent=2) + "\n",
        ".claude/IDE-README.md": readme,
    }


# ---------------------------------------------------------------------------
# Wave 2 — Goose Desktop (--ide goose)
# ---------------------------------------------------------------------------

def _render_goose_files(team_slug: str | None = None, project_root: Path | None = None) -> dict[str, str]:
    slug = check_team_slug(team_slug)
    root = _root_str(project_root)
    env_yaml = f"    envs:\n      AGENTTEAMS_COORD_TEAM: {json.dumps(slug)}\n" if slug else "    envs: {}\n"

    yaml_example = (
        "# Inert Goose Desktop extension example emitted by `agentteams --ide goose`.\n"
        "# CROSS-PROJECT EXPOSURE WARNING: ~/.config/goose/config.yaml is IDE-global across all\n"
        "# Goose Desktop sessions. Keep read-only coord-read mode, trust: false, and include_tools\n"
        "# restricted to coord_inbox and coord_verify_authority.\n"
        "extensions:\n"
        "  agentteams-coord-read:\n"
        "    name: agentteams-coord-read\n"
        "    type: stdio\n"
        "    cmd: agentteams\n"
        "    args:\n"
        '      - "--serve-mcp"\n'
        '      - "coord-read"\n'
        '      - "--project"\n'
        f"      - {json.dumps(root)}\n"
        f"{env_yaml}"
        "    enabled: true\n"
        "    trust: false\n"
        "    include_tools:\n"
        "      - coord_inbox\n"
        "      - coord_verify_authority\n"
    )

    readme = (
        "# Goose Desktop Overlay (Inert Examples)\n"
        "\n"
        "These files are **inert examples** emitted by `agentteams --ide goose` (`Goose.app`, `com.electron.goose`).\n"
        "`agentteams` never modifies your live `~/.config/goose/config.yaml`.\n"
        "\n"
        "## Live Verification Gate\n"
        "\n"
        "Confirm `config.yaml` extension reload in an isolated Goose Desktop profile.\n"
        "\n"
        "## 1. IDE-Global Extension (`extension.agentteams.example.yaml`)\n"
        "\n"
        "> **Cross-Project Exposure Warning:** `~/.config/goose/config.yaml` is global to all Goose Desktop\n"
        "> sessions. Keep `trust: false`, `coord-read`, and `include_tools` restricted to read-only\n"
        "> `coord_inbox` and `coord_verify_authority`.\n"
        "\n"
        "## 2. Confinement\n"
        "\n"
        "Goose Desktop GUI sessions do not automatically launch under `.goose/sandbox.sb`.\n"
        "For confined runs, launch Goose via `sandbox-exec -f .goose/sandbox.sb` in the terminal.\n"
    )

    return {
        ".goose/extension.agentteams.example.yaml": yaml_example,
        ".goose/IDE-README.md": readme,
    }


# ---------------------------------------------------------------------------
# Wave 2 — Grok Build IDE (--ide grok)
# ---------------------------------------------------------------------------

def _render_grok_files(team_slug: str | None = None, project_root: Path | None = None) -> dict[str, str]:
    slug = check_team_slug(team_slug)
    root = _root_str(project_root)

    repo_local_mcp = {
        "mcpServers": {
            "agentteams-coord": {
                "command": "agentteams",
                "args": ["--serve-mcp", "coord", "--project", root],
                "env": _env_block(slug),
                "trust": False,
                "includeTools": list(REPO_LOCAL_COORD_TOOLS),
            }
        }
    }

    readme = (
        "# Grok Build IDE Overlay (Inert Examples)\n"
        "\n"
        "These files are **inert examples** emitted by `agentteams --ide grok`.\n"
        "`agentteams` never modifies your live `.grok/mcp.json`.\n"
        "\n"
        "## Live-Binary Gate (`UNVERIFIED-LIVE`)\n"
        "\n"
        "Verify `.grok/mcp.json` schema and `grok mcp doctor` against a live Grok Build binary.\n"
        "\n"
        "## 1. Repo-Local MCP (`mcp.agentteams.example.json`)\n"
        "\n"
        "Merge into repo-local `.grok/mcp.json`. Keeps `\"trust\": false`, pins `AGENTTEAMS_COORD_TEAM`,\n"
        "and restricts `includeTools`.\n"
        "\n"
        "## 2. Confinement\n"
        "\n"
        "Grok hooks fail open on runtime/timeout; keep repo-local sandbox confinement active via\n"
        "`.grok/sandbox.toml` and review tool grants carefully.\n"
    )

    return {
        ".grok/mcp.agentteams.example.json": json.dumps(repo_local_mcp, indent=2) + "\n",
        ".grok/IDE-README.md": readme,
    }


_RENDERERS: dict[str, Callable[..., dict[str, str]]] = {
    "android-studio": render_android_studio_files,
    "positron": _render_positron_files,
    "codex": _render_codex_files,
    "claude": _render_claude_files,
    "goose": _render_goose_files,
    "grok": _render_grok_files,
}


def render_overlay_files(
    ide: str,
    *,
    team_slug: str | None = None,
    project_root: Path | None = None,
) -> dict[str, str]:
    """Return ``{relative_posix_path: content}`` for *ide*."""
    renderer = _RENDERERS.get(ide)
    if renderer is None:
        raise ValueError(f"Unsupported --ide target: {ide!r}; supported: {', '.join(SUPPORTED_IDES)}")
    return renderer(team_slug=team_slug, project_root=project_root)


def emit_ide_overlay(
    ide: str,
    project_root: Path,
    *,
    team_slug: str | None = None,
    dry_run: bool = False,
) -> OverlayResult:
    """Idempotently emit inert overlay files for *ide* under ``project_root/.<ide>/``."""
    if ide == "android-studio":
        return emit_android_studio_overlay(project_root, team_slug=team_slug, dry_run=dry_run)
    if ide not in _RENDERERS:
        raise ValueError(f"Unsupported --ide target: {ide!r}; supported: {', '.join(SUPPORTED_IDES)}")

    root = project_root.resolve()
    overlay_dir = root / f".{ide}"
    if overlay_dir.is_symlink():
        raise ValueError(f"Refusing to write through symlink: {overlay_dir}")

    # Root stays a placeholder in committed/emitted example files (OPSEC S-8: no /Users/ paths).
    files = render_overlay_files(ide, team_slug=team_slug, project_root=None)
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
    if ide not in _RENDERERS:
        print(f"Unsupported --ide target: {ide!r}", file=sys.stderr)
        return 2
    root = Path(project or ".").resolve()
    try:
        result = emit_ide_overlay(ide, root, team_slug=team_slug, dry_run=dry_run)
    except ValueError as exc:
        print(f"--ide {ide}: refused: {exc}", file=sys.stderr)
        return 2
    prefix = "[dry-run] " if dry_run else ""
    for rel in result.written:
        print(f"  +  {prefix}{rel}")
    for rel in result.unchanged:
        print(f"  ✓  {rel} (unchanged)")
    return 0


__all__ = [
    "OverlayResult",
    "READ_ONLY_GLOBAL_COORD_TOOLS",
    "REPO_LOCAL_COORD_TOOLS",
    "SUPPORTED_IDES",
    "emit_ide_overlay",
    "render_overlay_files",
    "run_ide_overlay",
]
