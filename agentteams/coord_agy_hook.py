"""coord_agy_hook.py — First-party Antigravity turn-boundary hook for ``agentteams-coord``.

Uses unified multi-path ``team_id`` discovery (``.agentteams/brief.json`` ->
``brief.json`` -> ``.github/agents/_build-description.json``). Never infers
``team_id`` from ``.git/config``.

When a descriptor exists but lacks a valid ``team_id``, emits a visible advisory
warning instead of silently returning ``{}``.
"""

from __future__ import annotations

import json
import logging
import os
import sys
import time
from pathlib import Path
from typing import Any

from agentteams import _coord_dispatch, _coord_runtime
from agentteams._coord_team_discovery import default_teams_file, discover_team_id, load_team_roots_file

_LOG = logging.getLogger(__name__)
ACTIVE_SESSION_FILENAME = "active-session.json"


def _find_team_id(root: Path | None) -> tuple[str | None, str | None]:
    """Return ``(team_id, advisory)`` via unified multi-path discovery."""
    res = discover_team_id(root)
    return res.team_id, res.advisory


def _lookup_team_id_in_teams_file(root: Path, teams_file: Path | None = None) -> str | None:
    """Read-only ``0o600`` ``O_NOFOLLOW`` reverse-lookup of *root* in ``teams.json``."""
    tf = (teams_file or default_teams_file()).expanduser()
    if not tf.is_file() or tf.is_symlink():
        return None
    try:
        roots = load_team_roots_file(tf, require_mode_0600=True)
    except (OSError, ValueError):
        return None
    resolved_root = root.resolve()
    for team, mapped_root in sorted(roots.items()):
        try:
            if mapped_root.resolve() == resolved_root:
                return team
        except OSError as exc:
            _LOG.debug("skipping unresolvable team root %s: %s", mapped_root, exc)
    return None


def register_active_session(
    bus_dir: Path,
    *,
    team: str,
    workspace_root: Path,
    conversation_id: str | None = None,
    ls_address: str | None = None,
    project_id: str | None = None,
) -> Path | None:
    """Write ``0o600`` ``O_NOFOLLOW`` ``<bus_dir>/<team>/active-session.json`` (no secrets).

    Delegates to :func:`agentteams._coord_runtime.record_active_session` for loopback validation,
    health-probed overwrite protection, and atomic ``0o600`` persistence.
    """
    return _coord_runtime.record_active_session(
        bus_dir,
        team=team,
        workspace_root=workspace_root,
        conversation_id=conversation_id,
        ls_address=ls_address,
        project_id=project_id,
        source=f"agy-hook:{team}",
    )


def run_hook(
    workspace_root: Path | None = None,
    *,
    bus_dir: Path | None = None,
    teams_file: Path | None = None,
) -> dict[str, Any]:
    """Execute read-only turn-boundary inbox check for Antigravity hooks."""
    root = (workspace_root or Path.cwd()).resolve()
    team_id, advisory = _find_team_id(root)
    if not team_id:
        team_id = _lookup_team_id_in_teams_file(root, teams_file=teams_file)
    if not team_id:
        if advisory:
            return {"additionalContext": advisory, "advisory": advisory}
        return {}

    resolved_bus = (bus_dir or (Path.home() / ".agentteams" / "bus")).expanduser()
    try:
        register_active_session(resolved_bus, team=team_id, workspace_root=root)
    except (OSError, ValueError) as exc:
        _LOG.debug("active-session registration skipped for %s: %s", team_id, exc)

    res = _coord_dispatch.hook_check(
        None,
        team=team_id,
        bus_dir=bus_dir,
        workspace_root=root,
    )
    notice = str(res.get("notice") or "").strip()
    if not notice:
        return {}
    return {
        "additionalContext": notice,
        "team": team_id,
        "count": int(res.get("count", 0)),
    }


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for ``python3 -m agentteams.coord_agy_hook``."""
    workspace: Path | None = None
    if argv:
        workspace = Path(argv[0])
    elif not sys.stdin.isatty():
        raw = ""
        try:
            raw = sys.stdin.read().strip()
        except OSError:
            raw = ""
        if raw:
            try:
                payload = json.loads(raw)
            except ValueError:
                payload = None
            if isinstance(payload, dict):
                cwd = payload.get("cwd") or payload.get("workspace") or payload.get("workspace_root")
                if isinstance(cwd, str) and cwd.strip():
                    workspace = Path(cwd.strip())

    out = run_hook(workspace)
    sys.stdout.write(json.dumps(out) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
