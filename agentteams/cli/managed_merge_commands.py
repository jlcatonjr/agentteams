"""managed_merge_commands.py — the CLI verbs for the managed-repository merge authorization (#602, phase 1).

``--sign-managed-merge-authorization FILE`` (operator-only), ``--verify-managed-merge-authorization`` (read-only) and
``--verify-managed-merge --pr N`` (read-only; the managed repository's merge workflow runs it). The logic lives in
:mod:`agentteams.cli.managed_merge`; this module resolves the team dir, project root, governance dir and team id from
the CLI arguments, as the dev-merge verbs do.

Stdlib only.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from agentteams.cli import managed_merge as mm
from agentteams.cli.commands_output import _resolve_output_dir
from agentteams.cli.toolchain_group_commands import _resolve, _team_id


def run_managed_merge(args: argparse.Namespace) -> int:
    """Dispatch the managed-merge verb named by *args*.

    Args:
        args: Parsed CLI namespace.

    Returns:
        ``--verify-managed-merge``: 0 every condition holds, 2 not authorized, 1 an error. The file verb: 0 or 1. The
        sign verb: 0 signed, 1 otherwise.
    """
    merge = bool(getattr(args, "verify_managed_merge", False))
    if (getattr(args, "pr", None) is not None) != merge:
        print("Error: --pr and --verify-managed-merge go together (--verify-managed-merge --pr N).", file=sys.stderr)
        return 1
    if getattr(args, "sign_managed_merge_authorization", None):
        return mm.sign_file(Path(args.sign_managed_merge_authorization), _resolve_output_dir(args),
                            confirm_sha256=getattr(args, "confirm_review_sha256", None),
                            allow_checkout=bool(getattr(args, "allow_checkout_signing", False)))
    resolved = _resolve(args, "no managed-merge authorization applies here; a managed team's PASS cannot be "
                        "authenticated without decision signing.")
    if resolved is None:
        return 2 if merge else 1
    _team_dir, root, governance, halt_dirs = resolved
    team_id = _team_id(args, root)
    if not team_id:
        print("Error: name this workspace's team id with --team-id (or --description <brief>).", file=sys.stderr)
        return 1
    if not merge:
        return mm.verify_command(root, governance, team_id, halt_dirs)
    return mm.verify_merge(root, governance, team_id=team_id, number=args.pr, halt_dirs=halt_dirs)


__all__ = ["run_managed_merge"]
