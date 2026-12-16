"""sync_switch.py — CLI flags + dispatch for multi-framework pinned sync.

Mirrors goose_switch.py / package_switch.py / fleet_switch.py's own-module
pattern: cli/parser.py is at its CH-07 line ceiling, so this standalone-mode
flag group + dispatch lives in its own module.

Flags:
- ``--sync-init --pin <framework>`` bootstraps the pin (seeds canonical from the
  pinned framework, projects to the whole sync set, records baselines).
- ``--sync`` runs one on-demand pass (detects changed frameworks from commit
  diffs, reconciles to the pin, projects to all, logs conflicts).
- ``--sync-since <commit>`` overrides the change-detection anchor.
- ``--sync-refresh-instructions`` fence-merges the pin's deployed instruction
  file into the canonical hub (``sync_hub_refresh``), taking a peer's newer
  fence too; ``--sync`` runs the same refresh from the pin alone.
- ``--frameworks <fw1,fw2,...>`` narrows --sync-init's sync set (default: every
  registered framework). Needed since the P1 convergence (2026-08-15):
  copilot-vscode and copilot-cli now share one physical agents directory, so
  the unqualified default set is rejected — see
  ``multi_sync._reject_directory_collisions``.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

#: How many conflicts a dry ``--sync`` prints (it writes no conflict log).
_DRY_RUN_CONFLICTS_SHOWN = 50


def add_sync_arguments(parser: argparse.ArgumentParser) -> None:
    """Register the multi-framework pinned-sync flags on the main parser.

    Args:
        parser: The main CLI argument parser to extend in place.

    Returns:
        None. The parser gains a "multi-framework pinned sync" group
        (--sync-init, --pin, --sync, --sync-since, --sync-refresh-instructions).
    """
    group = parser.add_argument_group("multi-framework pinned sync")
    group.add_argument(
        "--sync-init",
        action="store_true",
        dest="sync_init",
        default=False,
        help=(
            "Bootstrap pinned multi-framework sync: seed the canonical hub from "
            "the --pin framework, project it to every framework in the sync set, "
            "and record per-framework baselines. Writes .agentteams/pin.json. "
            "The project root is --project (default: CWD); --output is refused."
        ),
    )
    group.add_argument(
        "--pin",
        metavar="FRAMEWORK",
        default=None,
        dest="pin",
        help=(
            "The bootstrap-pin framework for --sync-init. Seeds canonical and "
            "wins every conflict thereafter (each conflict is logged for review)."
        ),
    )
    group.add_argument(
        "--sync",
        action="store_true",
        dest="sync",
        default=False,
        help=(
            "Run one on-demand sync pass: detect frameworks changed since the "
            "last synced commit, reconcile changes to the pin (pin wins conflicts, "
            "peer capability changes are withheld and logged), project canonical "
            "to every framework, and advance the sync anchor."
        ),
    )
    group.add_argument(
        "--sync-since",
        metavar="COMMIT",
        default=None,
        dest="sync_since",
        help="Override the change-detection anchor (default: pin's last_synced_commit).",
    )
    group.add_argument(
        "--sync-refresh-instructions",
        action="store_true",
        dest="sync_refresh_instructions",
        default=False,
        help=(
            "Refresh the canonical hub's instruction-file fences from the pin's "
            "deployed instruction file (fenced regions only; a fence version is "
            "never lowered), without syncing. --sync runs the same refresh "
            "before projecting. Honors --dry-run."
        ),
    )
    group.add_argument(
        "--frameworks",
        metavar="FW1,FW2,...",
        default=None,
        dest="sync_frameworks",
        help=(
            "Comma-separated sync set for --sync-init (default: every registered "
            "framework). Required whenever the default set would collide — "
            "copilot-vscode and copilot-cli render to the same physical "
            "'.github/agents' directory and can genuinely disagree (handoffs), "
            "so --sync-init refuses that combination; list only one of the two."
        ),
    )


def run_sync_cli(args: argparse.Namespace) -> int:
    """Dispatch --sync-init / --sync / --sync-refresh-instructions.

    Args:
        args: Parsed CLI namespace carrying sync_init/sync/pin/sync_since,
            plus the shared project/dry_run flags.

    Returns:
        Process exit code: 0 on success, non-zero on validation or sync failure.
    """
    from agentteams.multi_sync import CONFLICT_LOG_SUBPATH, run_sync, sync_init

    if getattr(args, "output", None):
        # --sync/--sync-init take their root from --project; a silently ignored --output ran a
        # projection against the CWD project instead of the intended one (incident 2026-09-29).
        print("Error: --sync-init/--sync/--sync-refresh-instructions do not use --output; pass the project root with "
              "--project <dir>.", file=sys.stderr)
        return 2
    root = Path(getattr(args, "project", None) or ".").resolve()
    if not root.is_dir():
        print(f"Error: --project {root} is not a directory.", file=sys.stderr)
        return 2
    dry = bool(getattr(args, "dry_run", False))
    dry_label = " (dry-run)" if dry else ""

    if getattr(args, "sync_refresh_instructions", False):
        if getattr(args, "sync_init", False) or getattr(args, "sync", False) or getattr(args, "sync_since", None):
            print("Error: --sync-refresh-instructions runs on its own; run --sync/--sync-init "
                  "(and --sync-since) separately.", file=sys.stderr)
            return 2
        return _run_refresh(root, dry_run=dry, dry_label=dry_label)

    if getattr(args, "sync_init", False):
        pin = getattr(args, "pin", None)
        if not pin:
            print("Error: --sync-init requires --pin <framework>", file=sys.stderr)
            return 2
        raw_fws = getattr(args, "sync_frameworks", None)
        fws = [f.strip() for f in raw_fws.split(",") if f.strip()] if raw_fws else None
        try:
            result = sync_init(
                root, pin=pin, frameworks=fws, dry_run=dry,
                accepted_write_roots=getattr(args, "accept_write_root", None),
                shrink_policy=getattr(args, "shrink_policy", None) or "preserve",
            )
        except ValueError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 2
        print(f"Pinned sync initialized{dry_label}:")
        print(f"  {result.note}")
        print(f"  projected to: {', '.join(result.projected_frameworks)}")
        for notice in result.notices:
            print(f"  ⚠  {notice}")
        return 0

    try:
        result = run_sync(
            root, since=getattr(args, "sync_since", None), dry_run=dry,
            accepted_write_roots=getattr(args, "accept_write_root", None),
            shrink_policy=getattr(args, "shrink_policy", None) or "preserve",
        )
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    print(f"Sync{dry_label}: {result.note}")
    for notice in result.notices:
        print(f"  ⚠  {notice}")
    if result.changed_frameworks:
        print(f"  changed:   {', '.join(result.changed_frameworks)}")
        print(f"  projected: {', '.join(result.projected_frameworks)}")
    if result.conflicts and result.dry_run:
        # A dry run writes no conflict log, so the conflicts are listed here for review before they apply.
        print(f"  {len(result.conflicts)} conflict(s) would be resolved to the pin (a dry run logs nothing); "
              f"first {_DRY_RUN_CONFLICTS_SHOWN}:")
        for c in result.conflicts[:_DRY_RUN_CONFLICTS_SHOWN]:
            print(f"    {c.framework} {c.agent} {c.field_name}: {c.classification} -> {c.resolution}")
        if len(result.conflicts) > _DRY_RUN_CONFLICTS_SHOWN:
            print(f"    … and {len(result.conflicts) - _DRY_RUN_CONFLICTS_SHOWN} more")
    elif result.conflicts:
        print(
            f"  {len(result.conflicts)} conflict(s) resolved to the pin — "
            f"logged to {CONFLICT_LOG_SUBPATH} for review."
        )
    return 0


def _run_refresh(root: Path, *, dry_run: bool, dry_label: str) -> int:
    """Run --sync-refresh-instructions and print what moved into the hub."""
    from agentteams.sync_hub_refresh import refresh_hub_instructions

    try:
        result = refresh_hub_instructions(root, dry_run=dry_run)
    except (ValueError, FileNotFoundError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    verb = ("would refresh from" if dry_run else "refreshed from") if result.changed else "already current with"
    print(f"Hub instructions{dry_label}: {verb} the pin ({result.pin})")
    if result.refreshed:
        print(f"  fences replaced: {', '.join(result.refreshed)}")
    if result.added:
        print(f"  fences added:    {', '.join(result.added)}")
    for notice in result.notices:
        print(f"  ⚠  {notice}")
    return 0
