"""
app.py — CLI entry point: argument dispatch + the generate/update/check pipeline.

Moved verbatim from build_team.py (CH-07) — no control-flow change; the inline
security gates stay in their exact positions in the linear pipeline. The 30
helper names main uses are imported directly from their cli/agentteams modules;
the 9 build_team-RESIDENT helpers (events, migrate, auto-correct, run-log,
prune, dual-descriptor) stay in build_team (they are __file__-anchored or
self-invoke main) and are reached via a lazy `import build_team` inside main.
build_team.py re-exports main/_finalize_exit_code/_deprecated_build_team_entry.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from agentteams.cli.commands import (
    _run_absorb,
    _run_bridge,
    _run_convert,
    _run_interop,
    _run_prune_backups,
    _run_framework_freshness,
    _run_stale_check,
    _run_stale_restore,
    _run_verify_backup,
    _run_redteam,
    _run_verify_integrity,
    _run_write_integrity_manifest,
    _run_verify_waivers,
    _run_verify_grants,
    _run_issue_grant,
    _run_sign_grant,
    _run_verify_directives,
    _run_issue_directive,
    _run_audit_exceptions,
    _run_list_exceptions,
    _run_sign_decision,
)

from agentteams.cli.decision_log_migrate import run_migrate_decision_log as _run_migrate_decision_log
# run_generate holds the generate/update/check pipeline; _finalize_exit_code is
# re-exported here so build_team's shim (from agentteams.cli.app import ...) and
# tests resolve build_team._finalize_exit_code unchanged.
from agentteams.cli.generate import _finalize_exit_code, run_generate
from agentteams.cli.json_mode import run_with_json_stdout
from agentteams.cli.parser import _build_parser, _validate_option_combinations
from agentteams.cli.render_pipeline import _resolve_strict_manual_mode

# Repo root = three levels up from agentteams/cli/app.py (identical to
# build_team's _SCRIPT_DIR = Path(build_team.py).parent at repo root).
# Re-exported for build_team's shim and tests that resolve build_team._finalize_exit_code.
__all__ = ["_deprecated_build_team_entry", "_finalize_exit_code", "main"]

_SCRIPT_DIR = Path(__file__).resolve().parents[2]

def _deprecated_build_team_entry(argv: list[str] | None = None) -> int:
    """Entry point for the legacy ``build-team`` console script.

    Emits a one-line deprecation notice to stderr then delegates to :func:`main`.
    The alias is retained through the 1.x series and will be removed at 2.0.
    """
    print(
        "warning: the 'build-team' command is a deprecated alias for "
        "'agentteams' and will be removed in agentteams 2.0. "
        "Switch your scripts to 'agentteams'.",
        file=sys.stderr,
    )
    return main(argv)


def _resolve_retrieval_brief(args: argparse.Namespace) -> None:
    """Fill in ``args.description`` (mutating *args*) for a retrieval command that needs a brief (baseAgent P6).

    Applies to ``--query-index``, ``--refresh-index``, ``--hydrate-local-db`` and ``--query-code``. The recall
    skills run the bare command, and the agents' fenced retrieval text names ``.agentteams/brief.json``, which many
    instances don't have. With no ``--description``, the project's brief under ``--project`` (else the working directory)
    is used (:func:`agentteams.memory_index_surfaces.resolve_brief`). A ``--description`` that doesn't exist is
    replaced only for the read-only ``--query-index`` / ``--query-code``: ``--refresh-index`` writes tracked
    files and ``--hydrate-local-db`` writes ``local.db``, so a mistyped brief fails there.
    """
    from agentteams.memory_index_surfaces import resolve_brief

    if args.description and Path(args.description).is_file():
        return
    if args.description and (getattr(args, "refresh_index", False) or getattr(args, "hydrate_local_db", False)):
        return  # a write: never swap in a brief nobody named
    root = Path(getattr(args, "project", None) or ".").resolve()
    found = resolve_brief(root)
    if found is None:
        if not args.description:
            print(f"  ✗  No brief of this project found under {root}; pass --description.", file=sys.stderr)
        return
    if args.description:
        print(f"  ℹ  --description {args.description} does not exist; using {found}.", file=sys.stderr)
    args.description = str(found)


def main(argv: list[str] | None = None, *, migrate_exemption: bool = False) -> int:
    """CLI entry point.

    The ``--dry-run --json`` stdout contract is enforced here rather than deeper in the pipeline.
    An earlier fix wrapped only ``run_generate``, which left every print issued *before* dispatch
    on real stdout — on the ``--self`` path the "Self-maintenance mode:" banner landed ahead of
    the document and ``json.load(sys.stdin)`` failed at line 1 again. Silencing that one line
    would have fixed the symptom and left the next added print to re-break it; the boundary was
    the bug, so the boundary moved out here.

    Argument parsing stays *outside* the redirect: a parse error exits before JSON mode is even
    determined, and its message belongs on stderr by argparse's own convention regardless.

    Args:
        argv: Command-line arguments, or ``None`` to read ``sys.argv``.

    Returns:
        The process exit code.
    """
    raw_argv = list(argv) if argv is not None else sys.argv[1:]
    if raw_argv and raw_argv[0] == "coord":
        from agentteams import coord as _coord

        return _coord.main(raw_argv[1:])
    parser = _build_parser()
    args = parser.parse_args(argv)
    args.raw_argv = list(argv) if argv is not None else sys.argv[1:]  # recorded, redacted, by update_lock
    _validate_option_combinations(parser, args)
    return run_with_json_stdout(
        _main_dispatch, args, parser, argv, migrate_exemption=migrate_exemption
    )


def _main_dispatch(
    args: argparse.Namespace,
    parser: argparse.ArgumentParser,
    argv: list[str] | None,
    *,
    migrate_exemption: bool = False,
) -> int:
    # --serve-mcp: a stdio MCP server; dispatched first so nothing else writes to the protocol's stdout.
    if getattr(args, "serve_mcp", None):
        if getattr(args, "multi_team", False):
            os.environ["AGENTTEAMS_COORD_MULTI_TEAM"] = "1"
        if getattr(args, "allowed_teams", None):
            os.environ["AGENTTEAMS_COORD_ALLOWED_TEAMS"] = str(args.allowed_teams)
        if getattr(args, "allow_peer_pointers", None) is True:
            os.environ["AGENTTEAMS_COORD_ALLOW_POINTERS"] = "1"
        if getattr(args, "team_roots_file", None):
            os.environ["AGENTTEAMS_COORD_TEAM_ROOTS_FILE"] = str(args.team_roots_file)
        if getattr(args, "coord_encryption_mode", None):
            os.environ["AGENTTEAMS_COORD_ENCRYPTION"] = str(args.coord_encryption_mode)
        if getattr(args, "allow_multi_team_decrypt", False):
            os.environ["AGENTTEAMS_COORD_ALLOW_MULTI_TEAM_DECRYPT"] = "1"
        from agentteams.mcp_servers import run_server
        return run_server(args.serve_mcp, Path(getattr(args, "project", None) or os.getcwd()).resolve())

    # --enable-coord / --coord-status / --coord-watch: standalone coordination CLI commands (R2/R4/R5).
    if getattr(args, "list_features", False):
        from agentteams.feature_catalog import run_list_features_cli
        return run_list_features_cli(args)
    if getattr(args, "onboard", False):
        from agentteams.onboard import run_onboard_cli
        return run_onboard_cli(args)
    if getattr(args, "enable_coord", False):
        from agentteams.cli.enable_coord import run_enable_coord_cli
        return run_enable_coord_cli(args)
    if getattr(args, "enable_gate", False):
        from agentteams.frameworks._claude_wiring_check import run_enable_gate_cli
        return run_enable_gate_cli(args)
    if getattr(args, "coord_status", False):
        from agentteams import coord as _coord
        tf = Path(args.team_roots_file) if getattr(args, "team_roots_file", None) else None
        report = _coord.fleet_status(_coord.DEFAULT_BUS_DIR, team_roots_file=tf)
        if getattr(args, "json", False):
            print(json.dumps(report, indent=2, ensure_ascii=False))
        else:
            print(_coord.format_fleet_status_table(report))
        return 0
    if getattr(args, "coord_backend_diff", False):
        from agentteams import coord as _coord
        from agentteams._coord_dual import run_backend_diff_cli
        return run_backend_diff_cli(_coord.DEFAULT_BUS_DIR, team=getattr(args, "team_id", None),
                                    as_json=bool(getattr(args, "json", False)))
    if getattr(args, "coord_export_maildir", False):
        from agentteams import coord as _coord
        from agentteams._bus_db_transfer import run_export_maildir_cli
        return run_export_maildir_cli(_coord.DEFAULT_BUS_DIR, team=getattr(args, "team_id", None),
                                      as_json=bool(getattr(args, "json", False)))
    if getattr(args, "coord_dashboard", False):
        from agentteams import coord_dashboard as _coord_dashboard
        tf = Path(args.team_roots_file) if getattr(args, "team_roots_file", None) else None
        return _coord_dashboard.serve_dashboard(
            teams_file=tf,
            port=int(getattr(args, "coord_dashboard_port", 8765)),
            open_browser=not bool(getattr(args, "coord_dashboard_no_open", False)),
        )
    if getattr(args, "coord_watch", None):
        from agentteams import coord as _coord
        res = _coord.watch_inbox(_coord.DEFAULT_BUS_DIR, team=args.coord_watch, once=True)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0 if res.get("changed") else 124

    # --set-vulnscan: standalone; writes one block of the brief after its own confirmation.
    if getattr(args, "set_vulnscan", None) or getattr(args, "set_vulnscan_confirm_sha256", None):
        if not getattr(args, "set_vulnscan", None):
            parser.error("--set-vulnscan-confirm-sha256 requires --set-vulnscan LEVEL")
        return _run_set_vulnscan(args)

    # --sync-agent-docs: standalone, dispatched before anything reads a brief/pin/config.
    if getattr(args, "sync_agent_docs", False):
        from agentteams.cli.agent_doc_sync_switch import run_agent_doc_sync_cli
        return run_agent_doc_sync_cli(args)
    if getattr(args, "check_docs_sync", False):
        from agentteams.cli.docs_sync_switch import run_docs_sync_cli
        return run_docs_sync_cli(args)
    if (getattr(args, "knowledge_refresh", False) or getattr(args, "knowledge_session", None) is not None
            or getattr(args, "knowledge_hook_digest", False)):
        # standalone too: agent files and git only, no brief (--knowledge-session branches inside)
        from agentteams.cli.knowledge_switch import run_knowledge_refresh_cli
        return run_knowledge_refresh_cli(args)

    # --wasm-install / --wasm-status / --wasm-pin-update (P03, D4): explicit operator commands, dispatched
    # before anything renders, so a render can never download or install the WASM runtime.
    if (getattr(args, "wasm_install", None) is not None or getattr(args, "wasm_status", None) is not None
            or getattr(args, "wasm_pin_update", None) is not None):
        from agentteams.cli import wasm_commands
        if getattr(args, "wasm_install", None) is not None:
            return wasm_commands.run_wasm_install(args)
        if getattr(args, "wasm_status", None) is not None:
            return wasm_commands.run_wasm_status(args)
        return wasm_commands.run_wasm_pin_update(args)

    # --run-wasm-agent / --revoke-wasm-run / --verify-wasm-run (P08): the WASM agent runtime launcher; read no brief.
    if any(getattr(args, a, None) is not None for a in ("run_wasm_agent", "revoke_wasm_run", "verify_wasm_run")):
        from agentteams.cli import wasm_agent_commands
        return wasm_agent_commands.dispatch(args)

    # --branch-inventory / --branch-cleanup / --branch-post-merge: standalone, read no brief.
    from agentteams.cli.branch_switch import branch_mode_active
    if branch_mode_active(args):
        from agentteams.cli.branch_switch import run_branch_cli
        return run_branch_cli(args)

    # --local-ci / --verify-local-ci (Option A, Phase 1): standalone clean-room local CI, read no brief.
    from agentteams.cli.local_ci_switch import local_ci_mode_active
    if local_ci_mode_active(args):
        from agentteams.cli.local_ci_switch import run_local_ci_cli
        return run_local_ci_cli(args)

    import build_team  # lazy: resident helpers (events/migrate/etc.) stay in build_team

    # --backup-mirror overrides AGENTTEAMS_BACKUP_MIRROR for this run so the
    # off-machine mirror (emit._mirror_backup) fires during any --update backup.
    # Set before fleet dispatch so re-entrant per-workspace runs inherit it.
    if getattr(args, "backup_mirror", None):
        os.environ["AGENTTEAMS_BACKUP_MIRROR"] = args.backup_mirror

    # -----------------------------------------------------------------------
    # --target-host-features: parse early so emitters can read the list.
    # Validation errors abort before any expensive work.
    # -----------------------------------------------------------------------
    try:
        from agentteams.host_features import parse_tokens as _parse_host_features
        args.host_features = _parse_host_features(getattr(args, "target_host_features", None))
    except Exception as exc:  # noqa: BLE001 — CH-24: surface any --target-host-features parse error to the user
        print(f"Error: --target-host-features: {exc}", file=sys.stderr)
        return 1

    # -----------------------------------------------------------------------
    # --agent-check: standalone read-only framework-conformance check. It needs no
    # description/manifest/output tree — it reads the module-tree snapshot and a small
    # local ledger — so it dispatches BEFORE the --description-required gate below, letting
    # a bare `agentteams --agent-check` run. See references/provider-adapter-refresh.procedure.md §7.
    # -----------------------------------------------------------------------
    if getattr(args, "agent_check", False):
        from agentteams.cli.artifacts import _run_agent_conformance_check
        return _run_agent_conformance_check(args)

    # -----------------------------------------------------------------------
    # --fleet: run --update --merge across every workspace under a parent dir.
    # Re-enters this main() in-process per (workspace, target); the constructed
    # argv never includes --fleet, so there is no recursion.
    # -----------------------------------------------------------------------
    if getattr(args, "fleet", None) is not None:
        if getattr(args, "fleet_migrate_snapshots", False):
            from agentteams._fleet_snapshot import run_fleet_migrate_snapshots
            return run_fleet_migrate_snapshots(
                Path(args.fleet).resolve(),
                dry_run=bool(getattr(args, "dry_run", False)) or not bool(getattr(args, "yes", False)),
                as_json=bool(getattr(args, "json_output", False)),
            )
        from agentteams import fleet as _fleet
        return _fleet.run_fleet(args, parser)

    # -----------------------------------------------------------------------
    # --capture-baseline / --check-baseline: standalone baseline ops.
    # Skip the generation pipeline; operate on an existing output tree.
    # -----------------------------------------------------------------------
    if args.capture_baseline or args.check_baseline:
        from agentteams import baseline as _baseline
        # Resolve the target tree: prefer --output, else --project, else CWD.
        target_dir = args.output or args.project or "."
        target_path = Path(target_dir).resolve()
        if not target_path.exists():
            print(f"Error: baseline target does not exist: {target_path}", file=sys.stderr)
            return 1
        label = args.baseline_label or (args.framework or "default")
        current = _baseline.capture(target_path, label=label)
        if args.capture_baseline:
            out_path = Path(args.capture_baseline)
            _baseline.write(current, out_path)
            print(f"  ✓  Baseline captured: {out_path} ({current['file_count']} files)")
            return 0
        if args.check_baseline:
            prior_path = Path(args.check_baseline)
            if not prior_path.exists():
                print(f"Error: baseline not found: {prior_path}", file=sys.stderr)
                return 1
            prior = _baseline.load(prior_path)
            d = _baseline.diff(prior, current)
            total = sum(len(d[k]) for k in ("added", "removed", "changed"))
            if total == 0:
                print(f"  ✓  Baseline match: {prior_path} ({current['file_count']} files)")
                return 0
            print(f"  ✗  Baseline drift: {prior_path}")
            for k in ("added", "removed", "changed"):
                for p in d[k]:
                    print(f"     {k:8s} {p}")
            return 2

    # -----------------------------------------------------------------------
    # --verify-waivers: standalone read-only audit of the security waiver log.
    # Never mints/consumes a waiver; skips the generation pipeline.
    # -----------------------------------------------------------------------
    if getattr(args, "verify_waivers", False):
        return _run_verify_waivers(args)

    # --apply-proposal / --run-request / --verify-proposal-ledger: orchestrator-only-writes pilot (P1).
    if getattr(args, "apply_proposal", None):
        from agentteams.cli.proposal_commands import run_apply_proposal
        return run_apply_proposal(args)
    if getattr(args, "run_request", None):
        from agentteams.cli.proposal_commands import run_command_request
        return run_command_request(args)
    if getattr(args, "serve_requests", False):
        from agentteams.cli.proposal_commands import run_serve_requests
        return run_serve_requests(args)
    if getattr(args, "wait_result", None):
        from agentteams.cli.proposal_commands import run_wait_result
        return run_wait_result(args)
    if getattr(args, "issue_dispatch", False):
        from agentteams.cli.proposal_commands import run_issue_dispatch
        return run_issue_dispatch(args)
    if getattr(args, "confined_path", False):
        from agentteams.cli.proposal_commands import run_confined_path
        return run_confined_path(args)
    if getattr(args, "install_confined", None):
        from agentteams.cli.proposal_commands import run_install_confined
        return run_install_confined(args)
    if getattr(args, "sign_mcp_direct_grant", None):
        from agentteams.cli.mcp_grant_commands import run_sign_mcp_direct_grant
        return run_sign_mcp_direct_grant(args)
    if getattr(args, "list_mcp_direct_grants", False):
        from agentteams.cli.mcp_grant_commands import run_list_mcp_direct_grants
        return run_list_mcp_direct_grants(args)
    if getattr(args, "revoke_mcp_direct_grant", None):
        from agentteams.cli.mcp_grant_commands import run_revoke_mcp_direct_grant
        return run_revoke_mcp_direct_grant(args)
    if (getattr(args, "list_staged", False) or getattr(args, "show_staged", None)
            or getattr(args, "apply_staged", None) or getattr(args, "reject_staged", None)):
        from agentteams.cli.proposal_commands import run_staged
        return run_staged(args)
    if getattr(args, "verify_proposal_ledger", False):
        from agentteams.cli.proposal_commands import run_verify_proposal_ledger
        return run_verify_proposal_ledger(args)
    if getattr(args, "mcp_need_report", False):
        from agentteams import mcp_need_report
        register = getattr(args, "mcp_need_register", None)
        return mcp_need_report.run(Path(getattr(args, "project", None) or os.getcwd()).resolve(),
                                   register=Path(register).resolve() if register else None,
                                   as_json=bool(getattr(args, "json", False)))

    # --verify-grants / --issue-grant: standalone cross-workspace capability-grant ops (P2).
    if getattr(args, "verify_grants", False):
        return _run_verify_grants(args)
    if getattr(args, "issue_grant", None):
        return _run_issue_grant(args)
    if getattr(args, "sign_grant", None):
        return _run_sign_grant(args)

    # --verify-directives / --issue-directive: standalone management-directive ops
    # (authenticated management-repository endowment).
    if getattr(args, "verify_directives", False):
        return _run_verify_directives(args)
    if getattr(args, "issue_directive", False):
        return _run_issue_directive(args)

    # --audit-exceptions / --list-exceptions / --sign-decision: constraint-relaxing exception
    # registry ops (read-only reports) and the operator-only Ed25519 decision minter.
    if getattr(args, "audit_exceptions", False):
        return _run_audit_exceptions(args)
    if getattr(args, "list_exceptions", False):
        return _run_list_exceptions(args)
    if getattr(args, "sign_decision", None):
        return _run_sign_decision(args)
    if getattr(args, "merge_pr", None) is not None:
        # 1.3.2 (operator ruling 2026-11-26): the unprompted merge runs only through its own entry point, which loads
        # just the pinned gate modules; this CLI loads the whole render pipeline first.
        print("Error: --merge-pr runs only through its dedicated entry point, which loads just the pinned merge-gate "
              f"modules: the installed `agentteams --merge-pr {args.merge_pr}` command.", file=sys.stderr)
        return 2
    if getattr(args, "sign_dev_merge_authorization", None) or getattr(args, "verify_dev_merge_authorization", False):
        from agentteams.cli.dev_merge_commands import run_dev_merge

        return run_dev_merge(args)
    if (getattr(args, "sign_managed_merge_authorization", None) or getattr(args, "verify_managed_merge", False)
            or getattr(args, "verify_managed_merge_authorization", False) or getattr(args, "pr", None) is not None):
        from agentteams.cli.managed_merge_commands import run_managed_merge

        return run_managed_merge(args)
    if (getattr(args, "sign_toolchain_group", None) or getattr(args, "verify_toolchain_group", False)
            or getattr(args, "verify_toolchain_pin", None)):
        from agentteams.cli.toolchain_group_commands import run_toolchain_group

        return run_toolchain_group(args)
    if getattr(args, "retire_verify_key", None):
        from agentteams.cli.key_retirement_verb import run_retire_verify_key

        return run_retire_verify_key(args)

    # -----------------------------------------------------------------------
    # --verify-integrity / --verify-backup: standalone read-only integrity
    # checks (no description/generation needed). The exit code IS the verdict.
    # -----------------------------------------------------------------------
    # -----------------------------------------------------------------------
    # --redteam / --redteam-freshness-check: the standing red-team audit, or the
    # separate operator-only corpus-freshness search. Both read-only against the
    # repository, writing only under the report dir (or references/); dispatched
    # before the generation pipeline because neither needs a description or renders
    # templates.
    # -----------------------------------------------------------------------
    if (
        getattr(args, "redteam", False)
        or getattr(args, "accept_probe_baseline", False)
        or getattr(args, "redteam_freshness_check", False)
    ):
        return _run_redteam(args)

    if getattr(args, "write_integrity_manifest", False):
        return _run_write_integrity_manifest(args)
    if getattr(args, "verify_integrity", False):
        return _run_verify_integrity(args)
    if getattr(args, "record_hmac_fingerprint", None) is not None:
        from agentteams.cli.signed_ledger import record_hmac_fingerprint

        try:
            fp_path = record_hmac_fingerprint(args.record_hmac_fingerprint)
        except (ValueError, RuntimeError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        from datetime import datetime

        from agentteams.cli.signed_ledger import HMAC_KEY_FILES, HMAC_KINDS, hmac_key_dir

        key_path = hmac_key_dir() / HMAC_KEY_FILES[HMAC_KINDS[args.record_hmac_fingerprint]]
        changed = datetime.fromtimestamp(key_path.stat().st_mtime).astimezone().isoformat(timespec="seconds")
        print(f"Recorded the {args.record_hmac_fingerprint} HMAC key fingerprint in {fp_path}: "
              f"{fp_path.read_text(encoding='utf-8').strip()}")
        print(f"  key file {key_path} was last changed {changed}; if you did not create it then, delete both files.")
        return 0
    if getattr(args, "verify_backup", None) is not None:
        return _run_verify_backup(args)

    # -----------------------------------------------------------------------
    # --prune-backups: standalone retention sweep — bound backup growth by
    # deleting old timestamped backups (never the newest). Maintenance op, not
    # a verdict; honours --dry-run and --keep-within-days.
    # -----------------------------------------------------------------------
    if getattr(args, "prune_backups", None) is not None:
        return _run_prune_backups(args)

    # -----------------------------------------------------------------------
    # --stale-check: standalone read-only staleness scan (docs + code/scripts).
    # The exit code IS the verdict (0 clean / 1 blocking). Never edits files.
    # -----------------------------------------------------------------------
    if getattr(args, "stale_check", False):
        return _run_stale_check(args)
    if getattr(args, "term_check", None) is not None:  # --term-check: read-only term-register gate (#548)
        from agentteams.cli.term_check import run_term_check
        return run_term_check(args)

    # -----------------------------------------------------------------------
    # --framework-freshness: standalone read-only cross-framework render-staleness
    # scan. Reports which provider renders lag the current templates (the "updated
    # one framework, forgot another" class). Exit code IS the verdict (0/1). No writes.
    # -----------------------------------------------------------------------
    if getattr(args, "framework_freshness", False):
        return _run_framework_freshness(args)

    # -----------------------------------------------------------------------
    # --stale-restore: recover files from a --stale-remediate --yes snapshot.
    # -----------------------------------------------------------------------
    if getattr(args, "stale_restore", None) is not None:
        return _run_stale_restore(args)

    # -----------------------------------------------------------------------
    # --add-fence-markers: standalone file-retrofit (no description needed).
    # Plan 4 of the W21 --update improvements.
    # -----------------------------------------------------------------------
    if args.add_fence_markers is not None:
        from agentteams.fence_inject import inject_fence_markers
        target_path = Path(args.add_fence_markers)
        if not target_path.exists():
            print(f"Error: file not found: {target_path}", file=sys.stderr)
            return 1
        if args.add_fence_markers_in_place and not args.yes:
            print(
                "Error: --in-place requires --yes (this rewrites the file; a "
                "backup is created first).",
                file=sys.stderr,
            )
            return 1
        try:
            mode = "in-place" if args.add_fence_markers_in_place else "sidecar"
            result = inject_fence_markers(
                target_path, mode=mode,
                confirm_in_place=args.add_fence_markers_in_place,
            )
        except (FileNotFoundError, ValueError) as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        if not result.injected:
            print(f"  ✓  Already fenced; no changes: {target_path}")
        elif mode == "sidecar":
            print(
                f"  ✓  Wrote sidecar with fence id {result.fence_id!r}: "
                f"{result.output_path}"
            )
        else:
            print(
                f"  ✓  Rewrote in place with fence id {result.fence_id!r}; "
                f"backup at {result.backup_path}"
            )
        return 0

    # -----------------------------------------------------------------------
    # --refresh-graph / --install-git-hooks: standalone commit-map ops.
    # No --description or generation pipeline needed; operate on an existing
    # tree. Resolve the target repo from --output, else --project, else CWD
    # (same precedence as --capture-baseline).
    # -----------------------------------------------------------------------
    if getattr(args, "refresh_graph", False):
        from agentteams import git_hooks as _git_hooks
        repo_root = Path(args.output or args.project or ".").resolve()
        result = _git_hooks.refresh_pipeline_graph(repo_root, dry_run=args.dry_run)
        if result.source is None:
            print(f"  ℹ  No agent files under {repo_root}; nothing to map.")
            return 0
        verb = "Would update" if (result.changed and args.dry_run) else (
            "Updated" if result.changed else "Already current"
        )
        print(f"  ✓  pipeline-graph: {verb} ({result.count} agents) → {result.out_path}")
        return 0

    if getattr(args, "refresh_architecture", False):
        from agentteams import git_hooks as _git_hooks
        repo_root = Path(args.output or args.project or ".").resolve()
        result = _git_hooks.refresh_architecture_graph(repo_root, dry_run=args.dry_run)
        if result.source is None:
            print(f"  ℹ  No importable Python package under {repo_root}; nothing to map.")
            return 0
        verb = "Would update" if (result.changed and args.dry_run) else (
            "Updated" if result.changed else "Already current"
        )
        print(f"  ✓  architecture-graph: {verb} ({result.count} modules) → {result.out_path}")
        return 0

    if getattr(args, "install_git_hooks", False):
        from agentteams import git_hooks as _git_hooks
        repo_root = Path(args.output or args.project or ".").resolve()
        try:
            result = _git_hooks.install_pre_commit_hook(
                repo_root, code_index_hook=getattr(args, "code_index_hook", False),
            )
        except FileNotFoundError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1
        print(f"  ✓  pre-commit hook {result.action}: {result.hook_path}")
        return 0

    # -----------------------------------------------------------------------
    # --self: redirect to the module's own build description
    # -----------------------------------------------------------------------
    if args.self_update:
        # External-output guard runs FIRST — it does not depend on the
        # self-description existing, and refusing to write into a foreign
        # repository is the more meaningful error in that scenario. (Also
        # makes the test hermetic on CI runners where the self-description
        # is gitignored and therefore absent.)
        if args.output and not args.dry_run:
            try:
                resolved_output = Path(args.output).resolve()
                module_root = _SCRIPT_DIR.resolve()
                output_inside_module = (
                    resolved_output == module_root
                    or resolved_output.is_relative_to(module_root)
                )
            except (OSError, ValueError):
                output_inside_module = False
            if not output_inside_module and not args.allow_external_self_output:
                print(
                    "Error: --self with an --output path outside the AgentTeamsModule "
                    "source tree is refused to prevent self-maintenance artifacts from "
                    "being written into consumer repositories.\n"
                    f"  module root:    {module_root}\n"
                    f"  requested out:  {resolved_output}\n"
                    "If this is intentional, pass --allow-external-self-output.",
                    file=sys.stderr,
                )
                return 1
        self_desc = _SCRIPT_DIR / ".github" / "agents" / "_build-description.json"
        if not self_desc.exists():
            print(f"Error: Self-description not found at {self_desc}", file=sys.stderr)
            return 1
        args.description = str(self_desc)
        args.project = str(_SCRIPT_DIR)
        from agentteams.frameworks.registry import FRAMEWORKS, agents_dir_for
        from agentteams.signing_switch import self_governance_refusal
        # Default to the chosen framework's own agents directory (registry-owned, CH-05); the
        # description above is still read from .github/agents. Non-rendering ids keep copilot's.
        self_fw = args.framework if args.framework in FRAMEWORKS else "copilot-vscode"
        if not args.output and not getattr(args, "all_surfaces", False):
            args.output = str(agents_dir_for(self_fw, _SCRIPT_DIR))
        # Fail closed when that surface's governance is weaker than .github/agents' (signing_switch).
        if args.output:
            target_dirs = [FRAMEWORKS[self_fw]().normalize_output_path(Path(args.output).resolve())]
        else:
            from agentteams.cli.all_surfaces_switch import detect_installed_surfaces
            target_dirs = [d for _, d in detect_installed_surfaces(_SCRIPT_DIR)]
        for target_dir in target_dirs:
            refusal = self_governance_refusal(target_dir, _SCRIPT_DIR / ".github" / "agents")
            if refusal:
                print(f"[SELF-GOVERNANCE] refused: {refusal}", file=sys.stderr)
                return 1
        print(f"Self-maintenance mode: using {self_desc.name}")

    # --migrate-decision-log: standalone header upgrade of the team's decisions log. Dispatched
    # after --self so the self team's agents dir is already resolved into --output.
    if getattr(args, "migrate_decision_log", False):
        return _run_migrate_decision_log(args)

    # --migrate-remediation-log: standalone 6->8 column upgrade of agentteams-remediation-log.csv.
    if getattr(args, "migrate_remediation_log", False):
        from agentteams.liaison_logs import run_migrate_remediation_log
        return run_migrate_remediation_log(args)

    strict_manual_placeholders = _resolve_strict_manual_mode(
        strict_arg=args.strict_manual_placeholders,
        self_update=args.self_update,
    )

    # -----------------------------------------------------------------------
    # --revert-migration: undo a previous --migrate run
    # -----------------------------------------------------------------------
    if args.revert_migration:
        project_dir = Path(args.project).resolve() if args.project else Path.cwd()
        return build_team._run_revert_migration(project_dir)

    # -----------------------------------------------------------------------
    # --migrate: tag + overwrite (delegates back into main with --overwrite)
    # -----------------------------------------------------------------------
    if args.migrate:
        if not args.description:
            parser.error("--description is required with --migrate")
        project_dir = Path(args.project).resolve() if args.project else Path.cwd()
        return build_team._run_migrate(project_dir, argv or sys.argv[1:])

    # -----------------------------------------------------------------------
    # --convert-from: format migration (no --description needed)
    # -----------------------------------------------------------------------
    if args.convert_from:
        brief, failed = _description_brief(args)
        if failed:
            return 1
        return _run_convert(
            description=brief,
            source_dir=Path(args.convert_from).resolve(),
            target_framework=args.framework,
            output=Path(args.output).resolve() if args.output else None,
            dry_run=args.dry_run,
            overwrite=args.overwrite,
        )

    # -----------------------------------------------------------------------
    # --interop-from: CAI-based cross-framework interop pipeline
    # -----------------------------------------------------------------------
    if args.interop_from:
        # M6: --description BRIEF carries the target team's write_policy/mcp_grants into the import.
        interop_wp: dict = {}
        if args.description:
            from agentteams import ingest as _ingest
            from agentteams.interop_write_policy import manifest_fields as _interop_wp_fields

            try:
                interop_wp = _interop_wp_fields(
                    _ingest.load(Path(args.description).resolve(), scan_project=False), args.framework)
            except (ValueError, OSError) as exc:
                print(f"Error: --description: {exc}", file=sys.stderr)
                return 1
        return _run_interop(
            write_policy_fields=interop_wp,
            source_dir=Path(args.interop_from).resolve(),
            source_framework=args.interop_source_framework,
            target_framework=args.framework,
            output=Path(args.output).resolve() if args.output else None,
            mode=args.interop_mode,
            dry_run=args.dry_run,
            overwrite=args.overwrite,
            skills_only=getattr(args, "interop_skills_only", False),
            allow_cooperative=getattr(args, "interop_allow_cooperative", None),
        )

    # -----------------------------------------------------------------------
    # --absorb-from: native→canonical three-way sync (report-only default)
    # -----------------------------------------------------------------------
    if args.absorb_from:
        return _run_absorb(
            native_dir=Path(args.absorb_from).resolve(),
            canonical_dir=Path(args.absorb_canonical_dir).resolve() if args.absorb_canonical_dir else None,
            source_framework=args.absorb_source_framework,
            apply=args.absorb_apply,
            dry_run=args.dry_run,
        )

    # -----------------------------------------------------------------------
    # --goose-source/--goose-model/--goose-show: standalone Goose config switch
    # -----------------------------------------------------------------------
    if (
        getattr(args, "goose_source", None)
        or getattr(args, "goose_model", None)
        or getattr(args, "goose_show", False)
    ):
        from agentteams.cli.goose_switch import run_goose_switch
        return run_goose_switch(args)

    # -----------------------------------------------------------------------
    # --recipe-check: standalone Goose recipe YAML structural validation
    # -----------------------------------------------------------------------
    if getattr(args, "recipe_check", False):
        from agentteams.cli.recipe_check import run_recipe_check
        from agentteams.frameworks.goose import GooseAdapter
        if args.output:
            recipes_dir = GooseAdapter().normalize_output_path(Path(args.output).resolve())
        else:
            recipes_dir = Path(".goose/recipes").resolve()
        if not recipes_dir.is_dir():
            print(f"Error: recipes directory not found: {recipes_dir}", file=sys.stderr)
            return 1
        return run_recipe_check(recipes_dir)

    # -----------------------------------------------------------------------
    # --bridge-from: lightweight bridge interface generation/check
    # -----------------------------------------------------------------------
    if args.bridge_from:
        # Mode mutual exclusion: at most one of {check, refresh, merge}.
        bridge_mode_flags = sum(
            (bool(args.bridge_check), bool(args.bridge_refresh), bool(args.bridge_merge))
        )
        if bridge_mode_flags > 1:
            parser.error(
                "--bridge-check, --bridge-refresh, and --bridge-merge are "
                "mutually exclusive; pass at most one."
            )
        brief, failed = _description_brief(args)
        if failed:
            return 1
        return _run_bridge(
            source_dir=Path(args.bridge_from).resolve(),
            source_framework=args.bridge_source_framework,
            target_framework=args.framework,
            output=Path(args.output).resolve() if args.output else None,
            dry_run=args.dry_run,
            overwrite=(args.overwrite or args.bridge_refresh),
            check_only=args.bridge_check,
            merge_only=args.bridge_merge,
            emit_skills=not args.bridge_no_skills,
            host_features=getattr(args, "host_features", []) or [],
            description=brief,
        )

    # -----------------------------------------------------------------------
    # --package-team: portable canonical + generic-bridge zip (standalone)
    # -----------------------------------------------------------------------
    if getattr(args, "package_team", False):
        from agentteams.cli.package_switch import run_package_team
        return run_package_team(args)

    # -----------------------------------------------------------------------
    # --sync-init / --sync: multi-framework pinned sync (standalone)
    # -----------------------------------------------------------------------
    if (getattr(args, "sync_init", False) or getattr(args, "sync", False)
            or getattr(args, "sync_refresh_instructions", False)):
        from agentteams.cli.sync_switch import run_sync_cli
        return run_sync_cli(args)

    if getattr(args, "doctor", False):
        from agentteams.doctor import run_doctor
        return run_doctor(
            getattr(args, "project", None),
            check_shell_rc=bool(getattr(args, "check_shell_rc", False)),
        )
    if getattr(args, "prune_orphan_fences", None):
        from agentteams.orphan_fences import run_prune_orphan_fences
        return run_prune_orphan_fences(getattr(args, "project", None), list(args.prune_orphan_fences),
                                       dry_run=bool(getattr(args, "dry_run", False)))
    if getattr(args, "reorder_agents_md", False):
        from agentteams.agents_md_order import run_reorder_agents_md
        return run_reorder_agents_md(
            getattr(args, "project", None), dry_run=bool(getattr(args, "dry_run", False)),
            accept_truncated_project_rules=bool(getattr(args, "accept_truncated_project_rules", False)))
    if getattr(args, "ide", None) and (getattr(args, "description", None) or getattr(args, "self_maintain", False)):
        print("Error: --ide runs on its own; it cannot be combined with --description or --self.", file=sys.stderr)
        return 2
    if getattr(args, "ide", None):
        from agentteams.ide_overlays import run_ide_overlay
        return run_ide_overlay(
            args.ide,
            getattr(args, "project", None),
            team_slug=getattr(args, "team_id", None),
            dry_run=bool(getattr(args, "dry_run", False)),
        )
    if getattr(args, "sync_carveouts", False):
        from agentteams.cli.carveout_commands import run_sync_carveouts
        return run_sync_carveouts(getattr(args, "project", None), dry_run=bool(getattr(args, "dry_run", False)))
    if getattr(args, "sign_carveouts", False):
        from agentteams.cli.carveout_commands import run_sign_carveouts
        return run_sign_carveouts(getattr(args, "project", None), getattr(args, "key_id", None),
                                  confirm_sha256=getattr(args, "confirm_review_sha256", None),
                                  allow_checkout=bool(getattr(args, "allow_checkout_signing", False)))
    if getattr(args, "verify_carveouts", False):
        from agentteams.cli.carveout_commands import run_verify_carveouts
        return run_verify_carveouts(getattr(args, "project", None))
    if getattr(args, "check_clearance", None):
        from agentteams.cli.carveout_commands import run_check_clearance
        return run_check_clearance(args.check_clearance, getattr(args, "clearance_file", None),
                                   getattr(args, "output", None))
    if getattr(args, "sync_project_rules", False):
        from agentteams.cli.post_build import run_sync_project_rules
        return run_sync_project_rules(getattr(args, "project", None), dry_run=bool(getattr(args, "dry_run", False)))
    if any(getattr(args, flag, None) for flag in ("query_index", "refresh_index", "query_code", "hydrate_local_db")):
        _resolve_retrieval_brief(args)  # baseAgent P6: the recall skills' bare commands
    if getattr(args, "adopt_only", None):
        from agentteams.cli.adopt_only import resolve_adopt_only_brief

        refusal = resolve_adopt_only_brief(args)  # #392 item 13
        if refusal:
            parser.error(refusal)
    if not args.description:
        parser.error("--description is required (or use --self for self-maintenance)")

    if getattr(args, "all_surfaces", False):
        from agentteams.cli.all_surfaces_switch import run_all_surfaces
        return run_all_surfaces(
            args,
            strict_manual_placeholders,
            migrate_exemption=migrate_exemption,
            runner=run_generate,
        )

    rc = run_generate(
        args, strict_manual_placeholders, migrate_exemption=migrate_exemption
    )
    if rc == 0:
        from agentteams.cli.all_surfaces_switch import emit_single_surface_drift_warning
        emit_single_surface_drift_warning(args)
    return rc


def _run_set_vulnscan(args: argparse.Namespace) -> int:
    """``--set-vulnscan LEVEL``: write the brief's scan level after its own confirmation.

    ``--yes`` is deliberately not an answer here: the level decides what leaves the machine, so a
    build's blanket yes must not enrol a project. On a terminal the diff is shown and y/N asked;
    otherwise the diff and its sha256 are printed and the brief is written only when
    ``--set-vulnscan-confirm-sha256`` names that sha256 (a diff someone reviewed).

    Args:
        args: Parsed CLI arguments.

    Returns:
        0 when written (or already at that level), 1 otherwise.
    """
    import hashlib

    from agentteams.vulnscan import project_policy as pp

    repo = Path(getattr(args, "project", None) or os.getcwd()).resolve()
    _brief, old, new, problem = pp.plan_level(repo, args.set_vulnscan)
    if not problem and new == old:
        print(f"vulnerability scanning level is already {args.set_vulnscan}")
        return 0
    expected = getattr(args, "set_vulnscan_confirm_sha256", None)

    def confirm(diff: str) -> bool:
        sha = hashlib.sha256(diff.encode("utf-8")).hexdigest()
        print(diff + f"\ndiff sha256: {sha}")
        if expected:
            if expected.strip().lower() != sha:
                print("Error: --set-vulnscan-confirm-sha256 does not match this diff", file=sys.stderr)
            return expected.strip().lower() == sha
        if not (sys.stdin.isatty() and sys.stdout.isatty()):
            print("Not a terminal: review the diff, then rerun with --set-vulnscan-confirm-sha256 " + sha,
                  file=sys.stderr)
            return False
        try:
            return input("Write this change to the brief? [y/N] ").strip().lower() in ("y", "yes")
        except EOFError:
            return False

    written = pp.set_level(repo, args.set_vulnscan, confirm=confirm)
    if written:
        print(f"vulnerability scanning level set to {args.set_vulnscan}; to scan it daily on this machine, "
              f"the operator runs `{pp.ENROLL_HINT} {repo}`")
    return 0 if written else 1


def _description_brief(args: argparse.Namespace) -> tuple[dict | None, bool]:
    """The ``--description`` brief for ``--convert-from`` / ``--bridge-from`` (write-policy detection), loaded once.

    Args:
        args: Parsed CLI arguments.

    Returns:
        ``(brief or None, failed)``; ``failed`` is True after an error has been printed.

    Raises:
        Nothing: errors are printed.
    """
    if not args.description:
        return None, False
    from agentteams import ingest as _ingest

    try:
        return _ingest.load(Path(args.description).resolve(), scan_project=False), False
    except (ValueError, OSError) as exc:
        print(f"Error: --description: {exc}", file=sys.stderr)
        return None, True


if __name__ == "__main__":  # `python -I -m agentteams.cli.app ...` (the doc-sync unit's entry)
    sys.exit(main())
