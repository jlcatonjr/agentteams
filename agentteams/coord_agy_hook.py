"""coord_agy_hook.py — First-party Antigravity turn-boundary hook for ``agentteams-coord``.

Uses unified multi-path ``team_id`` discovery (``.agentteams/brief.json`` ->
``brief.json`` -> ``.github/agents/_build-description.json``). Never infers
``team_id`` from ``.git/config``.

When a descriptor exists but lacks a valid ``team_id``, emits a visible advisory
warning instead of silently returning ``{}``.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from agentteams import _coord_dispatch
from agentteams._coord_team_discovery import discover_team_id


def _find_team_id(root: Path | None) -> tuple[str | None, str | None]:
    """Return ``(team_id, advisory)`` via unified multi-path discovery."""
    res = discover_team_id(root)
    return res.team_id, res.advisory


def run_hook(
    workspace_root: Path | None = None,
    *,
    bus_dir: Path | None = None,
) -> dict[str, Any]:
    """Execute read-only turn-boundary inbox check for Antigravity hooks."""
    root = (workspace_root or Path.cwd()).resolve()
    team_id, advisory = _find_team_id(root)
    if not team_id:
        if advisory:
            return {"additionalContext": advisory, "advisory": advisory}
        return {}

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
