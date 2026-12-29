"""coord_provision.py — Default-on coord provisioning & Rule 11(c) Host Readiness Summary (WS2)."""

from __future__ import annotations

import json
import logging
import os
import sys
from pathlib import Path
from typing import Any

_LOG = logging.getLogger(__name__)

from agentteams._coord_team_discovery import default_teams_file, discover_team_id, load_team_roots_file

_COORD_READINESS_KEY = "_coord_cli"


def apply_cli_opts(manifest: dict[str, Any], args: Any, description: dict[str, Any]) -> None:
    """Attach transient CLI/brief coord provisioning options onto *manifest* (underscore-prefixed for drift)."""
    manifest["no_vscode_tasks"] = bool(getattr(args, "no_vscode_tasks", False))
    if getattr(args, "overwrite", False):
        manifest["_cli_overwrite"] = True
    if getattr(args, "output", None):
        manifest["_cli_output"] = str(Path(args.output).resolve())
    manifest[_COORD_READINESS_KEY] = {
        "no_coord": bool(getattr(args, "no_coord", False)),
        "update": bool(getattr(args, "update", False)),
        "merge": bool(getattr(args, "merge", False)),
        "force": bool(getattr(args, "agent_check_force", False) or getattr(args, "coord_force", False)),
        "team_id": getattr(args, "team_id", None) or description.get("team_id") or manifest.get("team_id"),
        "auto_enable_coord": description.get("auto_enable_coord"),
        "coord_receiver": description.get("coord_receiver") if isinstance(description.get("coord_receiver"), dict) else None,
        "cp_receiver": (
            description["coordination_protocol"].get("receiver")
            if isinstance(description.get("coordination_protocol"), dict)
            and isinstance(description["coordination_protocol"].get("receiver"), dict)
            else None
        ),
        "cp_encryption_mode": (
            description["coordination_protocol"]["encryption"].get("mode")
            if isinstance(description.get("coordination_protocol"), dict)
            and isinstance(description["coordination_protocol"].get("encryption"), dict)
            and isinstance(description["coordination_protocol"]["encryption"].get("mode"), str)
            else None
        ),
    }


def _is_explicitly_passive(opts: dict[str, Any]) -> bool:
    for rec_key in ("coord_receiver", "cp_receiver"):
        rec = opts.get(rec_key)
        if isinstance(rec, dict) and (
            rec.get("mode2b_sandboxed_branch_worker") is False
            and rec.get("operator_gated_gui_handoff") is False
        ):
            return True
    return False


def _repo_already_enrolled(project_root: Path, team_id: str | None) -> bool:
    mcp_path = project_root / ".mcp.json"
    if mcp_path.is_file() and not mcp_path.is_symlink():
        try:
            data = json.loads(mcp_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("mcpServers"), dict) and "agentteams-coord" in data["mcpServers"]:
                return True
        except (OSError, ValueError) as exc:
            _LOG.debug("ignoring unreadable %s: %s", mcp_path, exc)
    tf = default_teams_file().expanduser()
    if team_id and tf.is_file() and not tf.is_symlink():
        try:
            roots = load_team_roots_file(tf, require_mode_0600=False)
            if team_id in roots and roots[team_id].expanduser().resolve() == project_root.resolve():
                return True
        except (OSError, ValueError) as exc:
            _LOG.debug("ignoring unreadable teams.json %s: %s", tf, exc)
    return False


def _resolve_encryption_mode(opts: dict[str, Any]) -> str:
    rec = opts.get("coord_receiver")
    if isinstance(rec, dict) and isinstance(rec.get("encryption_mode"), str) and rec["encryption_mode"].strip():
        return rec["encryption_mode"].strip()
    cp_mode = opts.get("cp_encryption_mode")
    if isinstance(cp_mode, str) and cp_mode.strip():
        return cp_mode.strip()
    return "optional"


def build_host_readiness_summary(
    team_id: str | None,
    repo_root: Path,
    *,
    home_dir: Path | None = None,
    bus_dir: Path | None = None,
) -> dict[str, Any]:
    """Read-only Host Readiness Summary checking keyring, launchd daemon, team-projects, and roster (Rule 11(c))."""
    from agentteams import _coord_launchd, coord_daemon

    base_home = (home_dir or Path.home()).expanduser()
    eff_bus = (bus_dir or (base_home / ".agentteams" / "bus")).expanduser()
    slug = (team_id or "").strip()

    keyring_ok = False
    if slug:
        kdir = base_home / ".config" / "agentteams" / "keys" / slug
        keyring_ok = (kdir / "keymeta-x25519-mlkem768.json").is_file() and (kdir / "sig-mldsa87.pub.key").is_file()

    plist_path = base_home / "Library" / "LaunchAgents" / "com.agentteams.coord-daemon.plist"
    plist_info = _coord_launchd.inspect_launchd_plist(plist_path)
    hb = coord_daemon.read_heartbeat(eff_bus)
    daemon_ok = bool(plist_info.get("present") and plist_info.get("ok") and hb.get("status") == "alive")

    tp_bound = False
    tp_path = eff_bus.parent / "team-projects.json"
    if slug and tp_path.is_file() and not tp_path.is_symlink():
        try:
            tp_data = json.loads(tp_path.read_text(encoding="utf-8"))
            tp_bound = isinstance(tp_data, dict) and isinstance(tp_data.get(slug), dict) and bool(tp_data[slug].get("project_id"))
        except (OSError, ValueError):
            tp_bound = False

    rostered_managers: list[str] = []
    for rel in (
        "references/authorized-managers.txt",
        ".agents/references/authorized-managers.txt",
        ".github/agents/references/authorized-managers.txt",
    ):
        cand = repo_root / rel
        if cand.is_file() and not cand.is_symlink():
            try:
                for line in cand.read_text(encoding="utf-8").splitlines():
                    s = line.strip()
                    if s and not s.startswith("#"):
                        rostered_managers.append(s)
            except OSError as exc:
                _LOG.debug("ignoring unreadable roster %s: %s", cand, exc)
            if rostered_managers:
                break

    operator_commands: list[str] = []
    if slug and not keyring_ok:
        operator_commands.append(f"python3 -m agentteams.coord keygen --team {slug}")
    if not daemon_ok:
        operator_commands.append(
            "python3 -m agentteams.coord_daemon --emit-launchd-plist --execute "
            "> ~/Library/LaunchAgents/com.agentteams.coord-daemon.plist && "
            "launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.agentteams.coord-daemon.plist"
        )
    if not rostered_managers:
        operator_commands.append(
            "# Optional (operator-only): add manager team slugs to references/authorized-managers.txt"
        )

    return {
        "team_id": slug or None,
        "keyring_present": keyring_ok,
        "daemon_plist_ok": bool(plist_info.get("present") and plist_info.get("ok")),
        "daemon_status": hb.get("status", "stopped"),
        "team_project_bound": tp_bound,
        "authorized_managers_count": len(rostered_managers),
        "operator_only_commands": operator_commands,
    }


def format_host_readiness_summary(summary: dict[str, Any]) -> str:
    """Format Host Readiness Summary for terminal output (never runs operator-only trust-root/keygen cmds)."""
    lines = ["Host Readiness Summary (Rule 11(c) read-only check):"]
    tid = summary.get("team_id") or "<unset>"
    lines.append(f"  - Team ID: {tid}")
    lines.append(f"  - PQ Keyring (~/.config/agentteams/keys/{tid}): {'present' if summary['keyring_present'] else 'missing (operator keygen required)'}")
    lines.append(f"  - Coord Daemon (com.agentteams.coord-daemon): plist_ok={summary['daemon_plist_ok']} status={summary['daemon_status']}")
    lines.append(f"  - Antigravity team-projects.json: {'bound' if summary['team_project_bound'] else 'pending first Antigravity hook call'}")
    mgr_n = int(summary.get("authorized_managers_count") or 0)
    lines.append(f"  - Rostered managers (authorized-managers.txt): {mgr_n if mgr_n else 'none'}")
    cmds = summary.get("operator_only_commands") or []
    if cmds:
        lines.append("  Operator-only next steps (never auto-executed inside agent sessions):")
        for cmd in cmds:
            lines.append(f"    {cmd}")
    return "\n".join(lines)


def auto_provision_coord(manifest: dict[str, Any], project_root: Path) -> dict[str, Any] | None:
    """Run default-on idempotent coord provisioning after generation unless opted out or guarded."""
    opts = manifest.get(_COORD_READINESS_KEY)
    if not isinstance(opts, dict):
        return None
    if opts.get("no_coord") or opts.get("auto_enable_coord") is False:
        return {"status": "opted-out"}

    is_update_or_merge = bool(opts.get("update") or opts.get("merge"))
    if is_update_or_merge and _is_explicitly_passive(opts):
        return {"status": "preserved-passive"}

    disc = discover_team_id(project_root)
    eff_team = disc.team_id or (str(opts.get("team_id") or "").strip() or None)
    if is_update_or_merge:
        explicit_opt_in = (opts.get("auto_enable_coord") is True) or (opts.get("coord_receiver") is not None)
        if not explicit_opt_in and not _repo_already_enrolled(project_root, eff_team):
            return {"status": "skipped-unenrolled-update"}

    from agentteams.cli.enable_coord import enable_coord_fleet

    report = enable_coord_fleet(
        [project_root],
        explicit_team=eff_team,
        backfill_team_id=True,
        allow_peer_pointers=True,
        encryption_mode=_resolve_encryption_mode(opts),
        force=bool(opts.get("force", False)),
    )
    if report.get("global_home_writes_skipped"):
        print(
            f"  ⚠  Skipped global ~/.agentteams/teams.json write ({report['global_home_writes_skipped']}).",
            file=sys.stderr,
        )
    readiness = build_host_readiness_summary(eff_team, project_root)
    report["readiness"] = readiness
    if not os.environ.get("PYTEST_CURRENT_TEST"):
        print("\n" + format_host_readiness_summary(readiness))
    return report
