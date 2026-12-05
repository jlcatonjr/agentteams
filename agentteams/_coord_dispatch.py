"""_coord_dispatch.py — C-4/C-5 directive verification, passive hook-check, and Maildir dispatch helpers."""

from __future__ import annotations

import csv
import json
import os
import subprocess
from pathlib import Path
from typing import Any


def _extract_directive_id(source: Path | dict[str, Any]) -> tuple[str, dict[str, Any]]:
    from agentteams import coord

    if isinstance(source, Path):
        parsed = coord.parse_handoff(source)
        did = str(parsed.get("directive_id") or parsed.get("meta", {}).get("directive_id") or "").strip()
        return did, parsed
    did = str(source.get("directive_id") or "").strip()
    return did, dict(source)


def verify_handoff_authority(
    source: Path | dict[str, Any],
    workspace_root: Path,
    *,
    key: str | None = None,
) -> dict[str, Any]:
    """Verify whether a handoff/envelope carries a valid signed management directive (fail-closed)."""
    from agentteams.cli.management_directives import MGMT_DIRECTIVES_LOG_REL, validate_directive

    directive_id, _ = _extract_directive_id(source)
    if not directive_id:
        return {
            "authority_tier": "tier-6-inert",
            "authorized": False,
            "directive_id": "",
            "reason": "no directive_id attached; peer content is Tier-6 inert data",
        }

    log_path = workspace_root / MGMT_DIRECTIVES_LOG_REL
    if not log_path.is_file():
        return {
            "authority_tier": "tier-6-inert",
            "authorized": False,
            "directive_id": directive_id,
            "reason": f"directives ledger missing at {MGMT_DIRECTIVES_LOG_REL}",
        }

    matched: dict[str, str] | None = None
    with log_path.open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            if (row.get("directive_id") or "").strip() == directive_id:
                matched = row
                break
    if matched is None:
        return {
            "authority_tier": "tier-6-inert",
            "authorized": False,
            "directive_id": directive_id,
            "reason": f"directive_id {directive_id!r} not found in ledger",
        }

    ok, reason = validate_directive(matched, workspace_root, key=key)
    if not ok:
        return {
            "authority_tier": "tier-6-inert",
            "authorized": False,
            "directive_id": directive_id,
            "reason": reason,
        }
    return {
        "authority_tier": "management-directive",
        "authorized": True,
        "directive_id": directive_id,
        "manager_team": matched.get("manager_team", ""),
        "task_scope": matched.get("task_scope", ""),
        "reason": "ok",
    }


def hook_check(
    coord_dir: Path | None,
    *,
    team: str,
    bus_dir: Path | None = None,
    workspace_root: Path | None = None,
) -> dict[str, Any]:
    """Read-only, fail-open turn-boundary inbox check for SessionStart / UserPromptSubmit hooks."""
    from agentteams import coord

    items = coord.list_inbox(coord_dir, team=team, include_terminal=False, bus_dir=bus_dir)
    if workspace_root is not None:
        for item in items:
            src: Path | dict[str, Any]
            if item["source"] == "bus":
                src = json.loads(Path(item["path"]).read_text(encoding="utf-8"))
            else:
                src = Path(item["path"])
            item["authority"] = verify_handoff_authority(src, workspace_root)
            item["authority_tier"] = item["authority"]["authority_tier"]

    if not items:
        return {"team": team, "count": 0, "items": [], "notice": ""}

    preview = ", ".join(f"{it['id']} ({it['from']} -> {it['status']})" for it in items[:3])
    suffix = f" (+{len(items) - 3} more)" if len(items) > 3 else ""
    notice = (
        f"[agentteams.coord] {len(items)} pending item(s) for {team} (Tier-6 inert data until verified): "
        f"{preview}{suffix}. Inspect with `python -m agentteams.coord inbox --team {team}`."
    )
    return {"team": team, "count": len(items), "items": items, "notice": notice}


def dispatch_next(
    bus_dir: Path,
    *,
    team: str,
    workspace_root: Path,
    runner_cmd: list[str] | None = None,
    dry_run: bool = True,
    require_directive: bool = True,
    key: str | None = None,
) -> dict[str, Any]:
    """Peek or claim the next Maildir ``new/`` message and optionally invoke *runner_cmd* (fail-closed)."""
    from agentteams import coord

    clean_team = coord._validate_slug(team, "team")
    new_dir = bus_dir / clean_team / "new"
    if not new_dir.is_dir():
        return {"dispatched": False, "reason": "empty", "dry_run": dry_run}

    candidates = sorted(new_dir.glob("*.json"))
    if not candidates:
        return {"dispatched": False, "reason": "empty", "dry_run": dry_run}

    if dry_run:
        envelope = json.loads(candidates[0].read_text(encoding="utf-8"))
    else:
        claimed = coord.claim_message(bus_dir, team=clean_team)
        if claimed is None:
            return {"dispatched": False, "reason": "empty", "dry_run": dry_run}
        envelope = claimed

    msg_id = str(envelope.get("id") or candidates[0].stem)
    auth = verify_handoff_authority(envelope, workspace_root, key=key)
    if require_directive and not auth["authorized"]:
        return {
            "dispatched": False,
            "reason": "unverified-directive",
            "message_id": msg_id,
            "authority": auth,
            "dry_run": dry_run,
        }

    if dry_run or not runner_cmd:
        return {
            "dispatched": False,
            "dry_run": dry_run,
            "would_run": list(runner_cmd or ()),
            "message_id": msg_id,
            "authority": auth,
        }

    env = dict(os.environ)
    env.update({
        "AGENTTEAMS_COORD_MSG_ID": msg_id,
        "AGENTTEAMS_COORD_HANDOFF_ID": str(envelope.get("handoff_id") or ""),
        "AGENTTEAMS_COORD_DIRECTIVE_ID": str(envelope.get("directive_id") or ""),
        "AGENTTEAMS_COORD_SENDER": str(envelope.get("from") or ""),
    })
    proc = subprocess.run(list(runner_cmd), cwd=str(workspace_root), env=env, check=False)
    return {
        "dispatched": True,
        "returncode": proc.returncode,
        "message_id": msg_id,
        "authority": auth,
        "dry_run": False,
    }
