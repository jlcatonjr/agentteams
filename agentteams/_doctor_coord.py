"""_doctor_coord.py — Doctor checks for coord config, hook portability, and toolchain drift (v1.7.14 G7)."""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
from pathlib import Path
from typing import Any

_LOG = logging.getLogger(__name__)

_ABS_HOME_RE = re.compile(r"(?:/Users/[^/\s\"']+|/home/[^/\s\"']+|[A-Za-z]:\\\\Users\\\\[^\\\\\s\"']+)")
_TOOLCHAIN_VER_RE = re.compile(r"agentteams==([0-9A-Za-z.+_-]+)")


def _read_json_safe(path: Path) -> dict[str, Any] | None:
    if path.is_symlink() or not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _venv_agentteams_version(root: Path) -> str | None:
    venv_dir = root / ".venv"
    if venv_dir.is_symlink() or not venv_dir.is_dir():
        return None
    py = venv_dir / ("Scripts" if os.name == "nt" else "bin") / ("python.exe" if os.name == "nt" else "python")
    if not py.is_file():
        return None
    try:
        cp = subprocess.run(
            [str(py), "-c", "import importlib.metadata as m; print(m.version('agentteams'))"],
            capture_output=True, text=True, timeout=5, check=False, stdin=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if cp.returncode == 0 and cp.stdout.strip():
        return cp.stdout.strip()
    return None


def _toolchain_lock_version(root: Path) -> str | None:
    for rel in ("toolchain.lock", ".agentteams/toolchain.lock"):
        cand = root / rel
        if cand.is_symlink() or not cand.is_file():
            continue
        try:
            text = cand.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            _LOG.debug("ignoring unreadable %s: %s", rel, exc)
            continue
        try:
            data = json.loads(text)
            if isinstance(data, dict):
                v = str(data.get("agentteams_version") or data.get("version") or "").strip()
                if v:
                    return v
        except ValueError as exc:
            _LOG.debug("%s is not JSON, falling back to regex: %s", rel, exc)
        m = _TOOLCHAIN_VER_RE.search(text)
        if m:
            return m.group(1)
    return None


def _surface_build_versions(root: Path) -> dict[str, str]:
    from agentteams.memory_index_surfaces import surface_dirs

    out: dict[str, str] = {}
    for sdir in surface_dirs(root):
        log_path = sdir / "references" / "build-log.json"
        data = _read_json_safe(log_path)
        if data and isinstance(data.get("agentteams_version"), str):
            rel = log_path.relative_to(root).as_posix()
            out[rel] = data["agentteams_version"].strip()
    return out


def _check_mcp_coord_env(root: Path) -> list[str]:
    lines: list[str] = []
    targets = (
        (root / ".mcp.json", "mcpServers"),
        (root / ".agents" / "mcp_config.json", "mcpServers"),
        (root / ".vscode" / "mcp.json", "servers"),
    )
    for path, key in targets:
        data = _read_json_safe(path)
        if data is None:
            continue
        servers = data.get(key)
        if not isinstance(servers, dict):
            continue
        rel = path.relative_to(root).as_posix()
        for s_name, s_val in sorted(servers.items()):
            if not str(s_name).startswith("agentteams-coord") or not isinstance(s_val, dict):
                continue
            env = s_val.get("env") if isinstance(s_val.get("env"), dict) else {}
            missing = [
                var for var in ("AGENTTEAMS_COORD_ALLOW_POINTERS", "AGENTTEAMS_COORD_ENCRYPTION")
                if var not in env
            ]
            if missing:
                lines.append(
                    f"  !  WARN {rel} ({s_name}) is missing {', '.join(missing)}; "
                    "re-run `agentteams --enable-coord --project .`."
                )
    return lines


def _check_portable_hooks(root: Path) -> list[str]:
    lines: list[str] = []
    for rel in (".claude/settings.json", ".github/hooks/agentteams-coord.json"):
        path = root / rel
        if path.is_symlink() or not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            _LOG.debug("ignoring unreadable hook file %s: %s", rel, exc)
            continue
        if ("agentteams.coord" in text or "agentteams coord" in text) and _ABS_HOME_RE.search(text):
            lines.append(
                f"  !  WARN {rel} embeds an expanded user-home executable path (Rule S-8); "
                "re-run `agentteams --enable-coord --project .` to emit portable `agentteams coord hook-check`."
            )
    return lines


def coord_and_toolchain_lines(root: Path) -> tuple[list[str], int]:
    """Check ``.venv``/``toolchain.lock``/``build-log.json`` drift, coord MCP env vars, and hook portability."""
    lines: list[str] = []
    venv_ver = _venv_agentteams_version(root)
    lock_ver = _toolchain_lock_version(root)
    surface_vers = _surface_build_versions(root)

    if venv_ver and lock_ver and venv_ver != lock_ver:
        lines.append(
            f"  !  WARN .venv agentteams=={venv_ver} drifts from toolchain.lock ({lock_ver})."
        )
    if venv_ver:
        for rel, sver in sorted(surface_vers.items()):
            if sver and sver != venv_ver:
                lines.append(
                    f"  !  WARN {rel} recorded agentteams_version={sver} vs .venv agentteams=={venv_ver}."
                )
    elif lock_ver:
        for rel, sver in sorted(surface_vers.items()):
            if sver and sver != lock_ver:
                lines.append(
                    f"  !  WARN {rel} recorded agentteams_version={sver} vs toolchain.lock ({lock_ver})."
                )

    lines.extend(_check_mcp_coord_env(root))
    lines.extend(_check_portable_hooks(root))
    return lines, 0


__all__ = ["coord_and_toolchain_lines"]
