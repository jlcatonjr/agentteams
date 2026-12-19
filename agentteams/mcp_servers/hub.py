"""hub.py — ``agentteams-hub``: optional read-only aggregate of the recall and coord-read MCP servers.

``agentteams --serve-mcp hub`` offers, from one stdio process, the tools named in :data:`ALLOWED_TOOLS` and
nothing else. It holds no tool logic of its own: each call goes to the handler the single servers use
(:func:`agentteams.mcp_servers.recall.call`, and :func:`agentteams.mcp_servers.coord.dispatch_tool` under a
read-only config), so results, refusals, path checks and Tier-6 labels are theirs.

- **Explicit allowlist.** A tool later added to either server is not offered here until it is named below.
- **Read-only.** The coord config is always built with ``force_read_only=True``. Unlike the coord servers, the
  hub also skips their launch-time writes (the runtime endpoint file and the error log); errors go to stderr.
- **Team bound at launch**, including a team inferred from the workspace brief, so editing the brief while the
  hub runs does not change whose inbox it reads. Multi-team mode needs an explicit ``--allowed-teams``
  (``AGENTTEAMS_COORD_ALLOWED_TEAMS``); ``coord-read`` does not require one.
- **Off under the** ``exclusive`` **profile:** the hub does not start
  (:func:`agentteams._coord_backend.is_exclusive_profile`).

Opt-in only: no catalogue entry, template or generated team refers to it.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any, NamedTuple

from agentteams import _coord_backend
from agentteams.mcp_servers import coord, recall
from agentteams.mcp_servers._stdio import ToolError, serve

SERVER_NAME = "agentteams-hub"
#: The only tools the hub serves -> the first-party server that owns each (``"recall"`` or ``"coord"``).
ALLOWED_TOOLS: dict[str, str] = {
    "query_index": "recall",
    "query_code": "recall",
    "coord_inbox": "coord",
    "coord_verify_authority": "coord",
}


def _tool_defs() -> list[dict[str, Any]]:
    """The owners' own definitions of the allowlisted tools; a tool its owner dropped is a ``KeyError``."""
    owned = {"recall": {t["name"]: t for t in recall.TOOLS},
             "coord": {t["name"]: t for t in coord.READ_ONLY_TOOLS_DEF}}
    return [owned[owner][name] for name, owner in ALLOWED_TOOLS.items()]


TOOLS: list[dict[str, Any]] = _tool_defs()


class _Binding(NamedTuple):
    """Launch-time coord policy: the read-only config and the workspace root its tools may use."""

    cfg: coord.CoordServerConfig
    root: Path | None


def _bind(root: Path) -> _Binding:
    """Build the read-only coord policy from ``AGENTTEAMS_COORD_*``, with the team fixed.

    Raises:
        ToolError: Under the ``exclusive`` profile, in multi-team mode without ``--allowed-teams``, or for an
            invalid launch setting.
    """
    if _coord_backend.is_exclusive_profile():
        raise ToolError("the hub is disabled under privilege_profile 'exclusive' (fail-closed)")
    try:
        cfg = coord._config_from_env(force_read_only=True)
    except ValueError as exc:  # an invalid agent or instance id
        raise ToolError(str(exc)) from None
    if cfg.multi_team:
        if not os.environ.get("AGENTTEAMS_COORD_ALLOWED_TEAMS"):  # a team-roots file alone is not enough
            raise ToolError("--multi-team needs --allowed-teams for the hub (fail-closed)")
        return _Binding(cfg, None)  # as coord.run_mcp_server does
    if cfg.pinned_team is None:
        cfg.pinned_team = coord._infer_team_from_root(root)
        if cfg.pinned_team is None:
            return _Binding(cfg, None)  # no root: a team_id added to the brief later cannot bind one
    return _Binding(cfg, root)


def _dispatch(name: str, arguments: dict[str, Any], root: Path, binding: _Binding) -> Any:
    owner = ALLOWED_TOOLS.get(name)
    if owner == "recall":
        return recall.call(name, arguments, root)
    if owner == "coord":
        return coord.dispatch_tool(name, arguments, binding.root, binding.cfg)
    raise ToolError(f"unknown tool {name!r}")


def call(name: str, arguments: dict[str, Any], root: Path) -> Any:
    """Run one hub tool under the current environment's launch settings.

    Args:
        name: A key of :data:`ALLOWED_TOOLS`.
        arguments: The tool arguments, validated by the owning server.
        root: The project root.

    Returns:
        Exactly what the owning server returns for the same call.

    Raises:
        ToolError: The tool is not allowlisted, the ``exclusive`` profile is active, multi-team mode lacks
            ``--allowed-teams``, a launch setting is invalid, or the owning server refused the call.
    """
    if name not in ALLOWED_TOOLS:  # refused by name first, whatever the launch settings
        raise ToolError(f"unknown tool {name!r}")
    return _dispatch(name, arguments, Path(root), _bind(Path(root)))


def run_mcp_server(root: Path) -> int:
    """Serve the hub over stdio until stdin closes (``agentteams --serve-mcp hub``).

    Args:
        root: The project root: recall reads its indexes, and the coord team is bound from it unless
            ``AGENTTEAMS_COORD_TEAM`` names one.

    Returns:
        0 when stdin closes; 2 when the hub refuses to start (``exclusive`` profile, multi-team mode without
        ``--allowed-teams``, or an invalid setting).

    Raises:
        Nothing: a refusal is reported on stderr, and no log file is written.
    """
    try:
        binding = _bind(root)
    except ToolError as exc:
        print(f"[{SERVER_NAME}] refusing to start: {exc}", file=sys.stderr)
        return 2
    return serve(SERVER_NAME, TOOLS, lambda name, args, r: _dispatch(name, args, r, binding), root)
