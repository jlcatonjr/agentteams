"""keystore_commands.py — standalone CLI handlers for ``--key`` and ``--run-with-key``.

Dispatched directly from :mod:`agentteams.cli.entry` (like ``--merge-pr``) so keystore
operations stay fast, stdlib-only, and never load the template render pipeline.

Usage::

    agentteams --key {store,status,rotate,delete} <provider> [--service <name>]
    agentteams --run-with-key <provider> [--verify-sha256 <hex>] [--service <name>] -- <cmd...>

Stdlib only.
"""

from __future__ import annotations

import argparse
import sys

from agentteams.keystore import (
    DEFAULT_SERVICE,
    PROVIDER_ENV_VARS,
    KeyUnavailable,
    delete_key,
    key_status,
    rotate_key,
    run_with_key,
    store_key,
)

KEY_ACTIONS = ("store", "status", "rotate", "delete")


def _split_double_dash(argv: list[str]) -> tuple[list[str], list[str]]:
    if "--" in argv:
        idx = argv.index("--")
        return argv[:idx], argv[idx + 1 :]
    return argv, []


def build_key_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="agentteams --key",
        description="Manage API keys in the OS keystore (macOS Keychain / Linux secret-tool). "
        "Refuses inside agent sessions (Condition 6); mutating actions require an operator TTY.",
    )
    parser.add_argument(
        "--key",
        dest="key_action",
        choices=KEY_ACTIONS,
        required=True,
        help="Keystore action: store, status, rotate, or delete.",
    )
    parser.add_argument("provider", help=f"Provider slug (e.g. {', '.join(sorted(PROVIDER_ENV_VARS))}).")
    parser.add_argument(
        "--service",
        default=DEFAULT_SERVICE,
        help=f"Keystore service namespace (default: {DEFAULT_SERVICE}).",
    )
    return parser


def build_run_with_key_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="agentteams --run-with-key",
        description="Run a command with a single allowlisted API key injected from the OS keystore "
        "into a scrubbed environment. Refuses inside agent sessions (Condition 6).",
    )
    parser.add_argument(
        "--run-with-key",
        dest="provider",
        required=True,
        help=f"Allowlisted provider ({', '.join(sorted(PROVIDER_ENV_VARS))}).",
    )
    parser.add_argument(
        "--verify-sha256",
        dest="verify_sha256",
        default=None,
        metavar="HEX",
        help="Require exact 64-hex SHA-256 match on the target executable or script before running.",
    )
    parser.add_argument(
        "--service",
        default=DEFAULT_SERVICE,
        help=f"Keystore service namespace (default: {DEFAULT_SERVICE}).",
    )
    return parser


def run_key_cli(argv: list[str]) -> int:
    """Execute ``agentteams --key {store,status,rotate,delete} <provider>``."""
    args = build_key_parser().parse_args(argv)
    action: str = args.key_action
    provider: str = args.provider
    service: str = args.service
    try:
        if action == "store":
            rc = store_key(provider, service=service)
            if rc != 0:
                print(f"Error: keystore store exited with status {rc}.", file=sys.stderr)
            return rc
        if action == "rotate":
            rc = rotate_key(provider, service=service)
            if rc != 0:
                print(f"Error: keystore rotate exited with status {rc}.", file=sys.stderr)
            return rc
        if action == "delete":
            delete_key(provider, service=service)
            print(f"Deleted {service}/{provider} from OS keystore.")
            return 0
        present = key_status(provider, service=service)
        state = "present" if present else "absent"
        print(f"{service}/{provider}: {state}")
        return 0 if present else 1
    except KeyUnavailable as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2


def run_with_key_cli(argv: list[str]) -> int:
    """Execute ``agentteams --run-with-key <provider> [--verify-sha256 <hex>] -- <cmd...>``."""
    head, cmd = _split_double_dash(argv)
    args = build_run_with_key_parser().parse_args(head)
    if not cmd:
        print("Error: --run-with-key requires a command after `--`.", file=sys.stderr)
        return 2
    try:
        return run_with_key(
            args.provider,
            cmd,
            verify_sha256=args.verify_sha256,
            service=args.service,
        )
    except KeyUnavailable as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2


def main(argv: list[str] | None = None) -> int:
    """Dispatch ``--key`` or ``--run-with-key``."""
    args = list(sys.argv[1:] if argv is None else argv)
    head, _ = _split_double_dash(args)
    if any(a == "--run-with-key" or a.startswith("--run-with-key=") for a in head):
        return run_with_key_cli(args)
    return run_key_cli(args)


__all__ = [
    "KEY_ACTIONS",
    "build_key_parser",
    "build_run_with_key_parser",
    "main",
    "run_key_cli",
    "run_with_key_cli",
]
