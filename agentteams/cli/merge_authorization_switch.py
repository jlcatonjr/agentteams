"""merge_authorization_switch.py — both merge authorizations' CLI flags (#602; kept out of parser.py).

:func:`add_merge_authorization_arguments` registers the dev-merge flags (``dev_merge_switch``) and the managed-merge
flags in one call, so parser.py does not grow.

Stdlib only.
"""

from __future__ import annotations

import argparse

from agentteams.cli.dev_merge_switch import add_dev_merge_arguments


def add_managed_merge_arguments(parser: argparse.ArgumentParser) -> None:
    """Add ``--verify-managed-merge``, ``--pr``, ``--sign-managed-merge-authorization`` and its verify verb.

    Args:
        parser: The agentteams argument parser.

    Returns:
        None.
    """
    parser.add_argument(
        "--verify-managed-merge",
        action="store_true",
        dest="verify_managed_merge",
        default=False,
        help=(
            "Read-only, for a managed repository's merge workflow: exit 0 only when pull request --pr may be merged "
            "under the operator-signed managed-merge authorization (.agentteams/managed-merge-authorization.json). "
            "Refuses (exit 2) unless the file verifies (signature, lineage, no HALT on managed-merge-authorization, "
            "managed-merge: or integration-merge, workspace, sequence, decision signing on), the run is a "
            "workflow_dispatch of the default branch started by the signed dispatch identity on a checkout of its "
            "live tip, the PR qualifies as for --merge-pr against a signed base branch (the default branch only in a "
            "signed release-only repository, never with a tagged or release head or a signed release file), and the "
            "managed team's @security recorded a signed PASS managed-merge:<owner/name>:pr-<N>-<head>-<base> scoped "
            "to team:<id>, expiring within 24 h. Spends nothing. 1 an error. --output names the team dir."
        ),
    )
    parser.add_argument(
        "--pr",
        dest="pr",
        type=int,
        default=None,
        metavar="N",
        help=("With --verify-managed-merge, and only with it: the pull-request number (an integer; never interpolated "
              "into a shell)."),
    )
    parser.add_argument(
        "--sign-managed-merge-authorization",
        dest="sign_managed_merge_authorization",
        default=None,
        metavar="FILE",
        help=(
            "Operator-only, refused inside an agent session: sign the managed-merge authorization file (version, "
            "scope, purpose, actors, workspaces, branches, release_only, release_files, required_checks, "
            "post_merge_workflows, sequence, key_id, derives_from) in place with the Ed25519 decision key, after the "
            "same preflight, review digest and confirmation as --sign-decision. --output names a governed team dir "
            "whose references/authorized-verify-keys holds <key_id>.pub.pem."
        ),
    )
    parser.add_argument(
        "--verify-managed-merge-authorization",
        action="store_true",
        dest="verify_managed_merge_authorization",
        default=False,
        help=(
            "Read-only: verify this workspace's .agentteams/managed-merge-authorization.json (signature, decision "
            "signing on, HALTs, lineage, workspace binding by team id and git origin, sequence) against --output's "
            "governed team dir. Exit 0 when it verifies here, 1 otherwise."
        ),
    )


def add_merge_authorization_arguments(parser: argparse.ArgumentParser) -> None:
    """Add the dev-merge flags (:func:`add_dev_merge_arguments`), then the managed-merge flags.

    Args:
        parser: The agentteams argument parser.

    Returns:
        None.
    """
    add_dev_merge_arguments(parser)
    add_managed_merge_arguments(parser)


__all__ = ["add_managed_merge_arguments", "add_merge_authorization_arguments"]
