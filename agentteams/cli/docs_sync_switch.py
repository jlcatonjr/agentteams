"""docs_sync_switch.py — CLI flags + dispatch for ``--check-docs-sync``.

Own-module pattern (``agent_doc_sync_switch.py``, ``local_ci_switch.py``):
``cli/parser.py`` gains one registrar call and ``cli/app.py`` one standalone
dispatch for :func:`agentteams.explorer_sync.check_docs_sync`.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def add_docs_sync_arguments(parser: argparse.ArgumentParser) -> None:
    """Register ``--check-docs-sync`` on the main CLI parser."""
    group = parser.add_argument_group("explorer & API docs sync (P1-P3)")
    group.add_argument(
        "--check-docs-sync",
        action="store_true",
        dest="check_docs_sync",
        default=False,
        help=(
            "Read-only: verify docs_src/explorer-features.json, landing/API index freshness, "
            "API doc parity, and public-site exposure for --project (or CWD). Exits 1 on drift."
        ),
    )


def validate_docs_sync_args(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """Refuse incompatible flag combinations with ``--check-docs-sync``."""
    if not getattr(args, "check_docs_sync", False):
        return
    clashes = [flag for flag, set_ in (
        ("--description", getattr(args, "description", None) is not None),
        ("--self", bool(getattr(args, "self_update", False))),
        ("--update", bool(getattr(args, "update", False))),
        ("--output", bool(getattr(args, "output", None))),
        ("--fleet", getattr(args, "fleet", None) is not None),
    ) if set_]
    if clashes:
        parser.error(f"--check-docs-sync is standalone; it cannot be combined with {', '.join(clashes)}")


def run_docs_sync_cli(args: argparse.Namespace) -> int:
    """Execute ``--check-docs-sync`` and emit JSON or human-readable output."""
    from agentteams.explorer_sync import ExplorerSyncReport, check_docs_sync, format_explorer_report

    project_root = Path(getattr(args, "project", None) or ".").resolve()
    res = check_docs_sync(project_root)
    if getattr(args, "json", False):
        print(json.dumps(res, indent=2, ensure_ascii=False))
    else:
        if res["feature_sync"] is not None:
            print(format_explorer_report(ExplorerSyncReport(**res["feature_sync"])))
        for sub in res["subchecks"]:
            print(f"[{'PASS' if sub['ok'] else 'FAIL'}] {sub['script']}")
            if not sub["ok"] and sub["output"]:
                print(sub["output"])
        for err in res["errors"]:
            print(f"FAIL: {err}")
    return 0 if res["ok"] else 1
