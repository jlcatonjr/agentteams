"""local_ci_switch.py — CLI flags, validation, and dispatch for clean-room local CI (Option A, Phase 1).

Own-module pattern (matching ``branch_switch.py``): ``cli/parser.py`` gains one registrar call,
``cli/parser_validate.py`` one validator call, and ``cli/app.py`` one early standalone dispatch.
Both verbs are standalone and read no brief:

* ``--local-ci`` — execute trusted checks inside a hardened detached local clone and emit a SHA-bound
  ``local-self-attested`` receipt under ``~/.local/state/agentteams/local-ci/<repo-id>/<commit-sha>.json``.
* ``--verify-local-ci`` — verify that a fresh, clean-tree, trusted-config passing receipt exists for ``--ref``.

Reuses root ``--project`` (default ``.``) and ``--json`` (human diagnostics go to ``stderr`` when ``--json`` is set).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from agentteams.local_ci import LocalCIError, VALID_VENV_MODES, run_local_ci, verify_local_ci


def add_local_ci_arguments(parser: argparse.ArgumentParser) -> None:
    """Register the clean-room local CI flags."""
    group = parser.add_argument_group("local CI protocol (Option A)")
    group.add_argument(
        "--local-ci", action="store_true", dest="local_ci", default=False,
        help="Run trusted local-CI checks inside a hardened detached clone of --project (default: .) "
             "and write a local-self-attested SHA-bound receipt. Never replaces cloud required checks on main.",
    )
    group.add_argument(
        "--verify-local-ci", action="store_true", dest="verify_local_ci", default=False,
        help="Verify that a valid, clean-tree, trusted-config passing local-CI receipt exists for --ref "
             "(default: HEAD). Exits 0 on pass, 1 on verification failure, 2 on error.",
    )
    group.add_argument(
        "--ref", metavar="REF", dest="local_ci_ref", default=None,
        help="With --local-ci / --verify-local-ci: git ref to test or verify (default: HEAD).",
    )
    group.add_argument(
        "--config", metavar="PATH", dest="local_ci_config", default=None,
        help="With --local-ci / --verify-local-ci: explicit local-CI JSON config path (still subject to C-4 trust).",
    )
    group.add_argument(
        "--trust-config", metavar="SHA256", dest="local_ci_trust_config", default=None,
        help="With --local-ci / --verify-local-ci: 64-hex SHA-256 explicitly authorizing a config not yet on "
             "origin/<default>.",
    )
    group.add_argument(
        "--python", metavar="PATH", dest="local_ci_python", default=None,
        help="With --local-ci: Python 3.11+ interpreter to use (default: current interpreter; refuses < 3.11).",
    )
    group.add_argument(
        "--wheelhouse", metavar="DIR", dest="local_ci_wheelhouse", default=None,
        help="With --local-ci: local wheel directory forwarded offline via PIP_FIND_LINKS / PIP_NO_INDEX=1.",
    )
    group.add_argument(
        "--venv-mode", choices=VALID_VENV_MODES, dest="local_ci_venv_mode", default=None,
        help="With --local-ci: isolated venv mode ('fresh' or 'reuse-cached-wheels').",
    )
    group.add_argument(
        "--allow-dirty", action="store_true", dest="local_ci_allow_dirty", default=False,
        help="With --local-ci: allow running against a dirty source working tree (marks clean_tree=false; "
             "rejected by --verify-local-ci).",
    )
    group.add_argument(
        "--linux-container", action="store_true", dest="local_ci_linux_container", default=False,
        help="With --local-ci: also run the configured unprivileged linux_container leg (skips gracefully if "
             "docker is unavailable unless --require-linux-container is set).",
    )
    group.add_argument(
        "--require-linux-container", action="store_true", dest="local_ci_require_linux_container", default=False,
        help="With --local-ci: require the unprivileged linux_container leg to execute and pass (fails closed if "
             "linux_container is unconfigured or docker is unavailable).",
    )
    group.add_argument(
        "--max-age-hours", metavar="HOURS", type=float, dest="local_ci_max_age_hours", default=None,
        help="With --verify-local-ci: maximum allowed receipt age in hours (must be > 0).",
    )
    group.add_argument(
        "--receipt-dir", metavar="DIR", dest="local_ci_receipt_dir", default=None,
        help="With --local-ci / --verify-local-ci: override receipt storage root "
             "(default: ~/.local/state/agentteams/local-ci).",
    )


def local_ci_mode_active(args: argparse.Namespace) -> bool:
    """Return True when either ``--local-ci`` or ``--verify-local-ci`` is set."""
    return bool(getattr(args, "local_ci", False) or getattr(args, "verify_local_ci", False))


def validate_local_ci_args(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """Refuse incoherent local-CI flag combinations (exits 2 via ``parser.error``)."""
    run_on = bool(getattr(args, "local_ci", False))
    ver_on = bool(getattr(args, "verify_local_ci", False))
    if run_on and ver_on:
        parser.error("--local-ci and --verify-local-ci are mutually exclusive.")

    any_mod = [
        flag for flag, val in (
            ("--ref", getattr(args, "local_ci_ref", None)),
            ("--config", getattr(args, "local_ci_config", None)),
            ("--trust-config", getattr(args, "local_ci_trust_config", None)),
            ("--python", getattr(args, "local_ci_python", None)),
            ("--wheelhouse", getattr(args, "local_ci_wheelhouse", None)),
            ("--venv-mode", getattr(args, "local_ci_venv_mode", None)),
            ("--allow-dirty", getattr(args, "local_ci_allow_dirty", False)),
            ("--linux-container", getattr(args, "local_ci_linux_container", False)),
            ("--require-linux-container", getattr(args, "local_ci_require_linux_container", False)),
            ("--max-age-hours", getattr(args, "local_ci_max_age_hours", None)),
            ("--receipt-dir", getattr(args, "local_ci_receipt_dir", None)),
        ) if val
    ]
    if not (run_on or ver_on):
        if any_mod:
            parser.error(f"{', '.join(any_mod)} require --local-ci or --verify-local-ci.")
        return

    if ver_on:
        run_only = [
            flag for flag, val in (
                ("--python", getattr(args, "local_ci_python", None)),
                ("--wheelhouse", getattr(args, "local_ci_wheelhouse", None)),
                ("--venv-mode", getattr(args, "local_ci_venv_mode", None)),
                ("--allow-dirty", getattr(args, "local_ci_allow_dirty", False)),
                ("--linux-container", getattr(args, "local_ci_linux_container", False)),
                ("--require-linux-container", getattr(args, "local_ci_require_linux_container", False)),
            ) if val
        ]
        if run_only:
            parser.error(f"{', '.join(run_only)} apply only to --local-ci, not --verify-local-ci.")

    if run_on and getattr(args, "local_ci_max_age_hours", None) is not None:
        parser.error("--max-age-hours applies only to --verify-local-ci, not --local-ci.")

    if getattr(args, "local_ci_max_age_hours", None) is not None and args.local_ci_max_age_hours <= 0:
        parser.error("--max-age-hours must be > 0.")

    clashes = [
        flag for flag, on in (
            ("--description", getattr(args, "description", None) is not None),
            ("--update", bool(getattr(args, "update", False))),
            ("--bridge-from", bool(getattr(args, "bridge_from", None))),
            ("--convert-from", bool(getattr(args, "convert_from", None))),
            ("--interop-from", bool(getattr(args, "interop_from", None))),
            ("--absorb-from", bool(getattr(args, "absorb_from", None))),
            ("--self", bool(getattr(args, "self_update", False))),
            ("--fleet", getattr(args, "fleet", None) is not None),
            ("--package-team", bool(getattr(args, "package_team", None))),
            ("--branch-inventory", bool(getattr(args, "branch_inventory", False))),
            ("--branch-cleanup", bool(getattr(args, "branch_cleanup", None))),
            ("--branch-post-merge", bool(getattr(args, "branch_post_merge", None))),
        ) if on
    ]
    if clashes:
        verb = "--local-ci" if run_on else "--verify-local-ci"
        parser.error(f"{verb} is a standalone action and cannot be combined with {', '.join(clashes)}.")


def run_local_ci_cli(args: argparse.Namespace) -> int:
    """Execute ``--local-ci`` or ``--verify-local-ci`` and return the process exit code."""
    project_dir = Path(getattr(args, "project", None) or ".").resolve()
    ref = getattr(args, "local_ci_ref", None) or "HEAD"
    cfg_arg = getattr(args, "local_ci_config", None)
    cfg_path = Path(cfg_arg) if cfg_arg else None
    receipt_dir_arg = getattr(args, "local_ci_receipt_dir", None)
    receipt_dir = Path(receipt_dir_arg) if receipt_dir_arg else None
    json_out = bool(getattr(args, "json_output", False) or getattr(args, "json", False))

    if getattr(args, "local_ci", False):
        wheelhouse_arg = getattr(args, "local_ci_wheelhouse", None)
        wheelhouse = Path(wheelhouse_arg) if wheelhouse_arg else None
        try:
            receipt, rpath = run_local_ci(
                project_dir,
                ref=ref,
                explicit_config=cfg_path,
                trust_config_sha256=getattr(args, "local_ci_trust_config", None),
                explicit_python=getattr(args, "local_ci_python", None),
                wheelhouse=wheelhouse,
                venv_mode=getattr(args, "local_ci_venv_mode", None),
                allow_dirty=bool(getattr(args, "local_ci_allow_dirty", False)),
                linux_container=bool(getattr(args, "local_ci_linux_container", False)),
                require_linux_container=bool(getattr(args, "local_ci_require_linux_container", False)),
                receipt_dir=receipt_dir,
            )
        except LocalCIError as exc:
            if json_out:
                print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
            else:
                print(f"local-ci error: {exc}", file=sys.stderr)
            return 2

        ok = receipt["overall_status"] == "pass"
        if json_out:
            print(f"local-ci: {receipt['overall_status']} ({receipt['commit_sha'][:12]})", file=sys.stderr)
            print(json.dumps({"ok": ok, "receipt_path": str(rpath), "receipt": receipt}, indent=2))
        else:
            print(f"local-ci {receipt['overall_status'].upper()} for {receipt['commit_sha'][:12]} "
                  f"(trust={receipt['trust_level']}, clean_tree={receipt['clean_tree']})")
            for chk in receipt["checks"]:
                print(f"  [{chk['status'].upper():4s}] {chk['name']} (rc={chk['exit_code']}, {chk['duration_s']}s)")
            print(f"Receipt: {rpath}")
        return 0 if ok else 1

    res = verify_local_ci(
        project_dir,
        ref=ref,
        explicit_config=cfg_path,
        trust_config_sha256=getattr(args, "local_ci_trust_config", None),
        max_age_hours=getattr(args, "local_ci_max_age_hours", None),
        receipt_dir=receipt_dir,
    )
    if json_out:
        print(json.dumps({
            "ok": res.ok,
            "reasons": list(res.reasons),
            "receipt_path": str(res.receipt_path) if res.receipt_path else None,
            "receipt": res.receipt,
        }, indent=2))
    else:
        if res.ok:
            sha = (res.receipt or {}).get("commit_sha", "")[:12]
            print(f"verify-local-ci PASS for {sha} ({res.receipt_path})")
        else:
            print("verify-local-ci FAIL:", file=sys.stderr)
            for reason in res.reasons:
                print(f"  - {reason}", file=sys.stderr)
    return 0 if res.ok else 1
