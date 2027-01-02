"""
parser_validate.py — CLI option-combination validation, carved from parser.py
(CH-07 line ceiling). Holds _BRIDGE_USAGE_HINT and _validate_option_combinations;
parser.py re-exports them so importers resolve them from agentteams.cli.parser
(agentteams.cli.app, build_team, tests) unchanged.
"""

from __future__ import annotations

import argparse


_BRIDGE_USAGE_HINT = (
    " Bridge mode is independent of description/project-driven generation (--description is read only to\n"
    "  detect write_policy, under which subagent stubs are refused).\n"
    "  Example:\n"
    "    agentteams --bridge-from <source-agents-dir> \\\n"
    "               --bridge-source-framework <claude|copilot-cli|copilot-vscode|goose|canonical> \\\n"
    "               --framework <target-framework> \\\n"
    "               [--bridge-check | --bridge-refresh]"
)
def _validate_option_combinations(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """Validate explicit incompatible option pairs and mode-specific constraints."""
    from agentteams.cli.agent_doc_sync_switch import validate_agent_doc_sync_args
    from agentteams.cli.branch_switch import validate_branch_args
    from agentteams.cli.docs_sync_switch import validate_docs_sync_args
    from agentteams.cli.knowledge_switch import validate_knowledge_args
    from agentteams.cli.local_ci_switch import validate_local_ci_args

    validate_agent_doc_sync_args(parser, args)
    validate_docs_sync_args(parser, args)
    validate_knowledge_args(parser, args)
    validate_branch_args(parser, args)
    validate_local_ci_args(parser, args)
    # --shrink-allow / AGENTTEAMS_SHRINK_ALLOW: an entry the run cannot apply is skipped with a warning when the
    # run resolves them (shrink_allow.resolve), never a usage error that fails the whole run.
    # The Goose source/model switch is a standalone action (dispatched in app.py before
    # the generate pipeline); it cannot be combined with generation/bridge/convert/interop.
    if (
        getattr(args, "goose_source", None)
        or getattr(args, "goose_model", None)
        or getattr(args, "goose_show", False)
    ):
        _goose_conflicts = [
            flag for flag, on in (
                ("--description", getattr(args, "description", None) is not None),
                ("--bridge-from", bool(getattr(args, "bridge_from", None))),
                ("--convert-from", bool(getattr(args, "convert_from", None))),
                ("--interop-from", bool(getattr(args, "interop_from", None))),
                ("--absorb-from", bool(getattr(args, "absorb_from", None))),
                ("--self", bool(getattr(args, "self_update", False))),
                ("--fleet", getattr(args, "fleet", None) is not None),
                ("--package-team", bool(getattr(args, "package_team", None))),
            ) if on
        ]
        if _goose_conflicts:
            parser.error(
                "--goose-source/--goose-model/--goose-show cannot be combined with "
                f"{', '.join(_goose_conflicts)} (the goose switch is a standalone action)."
            )

    if args.query_k < 1:
        parser.error("--query-k must be >= 1")

    if args.auto_correct and not args.post_audit:
        parser.error("--auto-correct requires --post-audit")

    if args.prune and not args.update:
        parser.error("--prune can only be used with --update")

    if getattr(args, "accept_truncated_project_rules", False) and not getattr(args, "reorder_agents_md", False):
        parser.error("--accept-truncated-project-rules requires --reorder-agents-md")
    if getattr(args, "reorder_agents_md", False) and (getattr(args, "check", False) or getattr(args, "update", False)):
        parser.error("--reorder-agents-md runs on its own; it cannot be combined with --check or --update")
    if getattr(args, "sync_project_rules", False) and getattr(args, "check", False):
        parser.error("--sync-project-rules cannot be combined with --check; use --dry-run instead")
    if getattr(args, "sync_carveouts", False) and getattr(args, "check", False):
        parser.error("--sync-carveouts cannot be combined with --check; use --dry-run instead")

    # CP-1: the standalone integrity/retention ops are mutually exclusive. Each
    # is a terminal read-or-prune action with its own exit-code contract;
    # combining them would silently run only the first in app.py dispatch order.
    _standalone_ops = [
        ("--verify-integrity", bool(getattr(args, "verify_integrity", False))),
        ("--record-hmac-fingerprint", getattr(args, "record_hmac_fingerprint", None) is not None),
        ("--verify-backup", getattr(args, "verify_backup", None) is not None),
        ("--prune-backups", getattr(args, "prune_backups", None) is not None),
        ("--stale-check", bool(getattr(args, "stale_check", False))),
        ("--stale-restore", getattr(args, "stale_restore", None) is not None),
        ("--wasm-install", getattr(args, "wasm_install", None) is not None),
        ("--wasm-status", getattr(args, "wasm_status", None) is not None),
        ("--wasm-pin-update", getattr(args, "wasm_pin_update", None) is not None),
        ("--term-check", getattr(args, "term_check", None) is not None),  # "" (bare flag) is still on
    ]
    _active_ops = [flag for flag, on in _standalone_ops if on]
    if len(_active_ops) > 1:
        parser.error(
            f"{' and '.join(_active_ops)} are mutually exclusive "
            "(each is a standalone, dispatch-shadowing integrity/retention operation)"
        )

    # #548: --term-check is a read-only standalone gate; a render or update flag beside it would be ignored.
    if getattr(args, "term_check_advisory", False) and getattr(args, "term_check", None) is None:
        parser.error("--term-check-advisory requires --term-check")
    if "--term-check" in _active_ops:  # every other flag would be ignored or would run instead: refuse them all
        _beside = sorted(a.option_strings[0] for a in parser._actions if a.option_strings and a.dest not in
                         ("help", "term_check", "term_check_advisory") and getattr(args, a.dest, a.default) != a.default)
        if _beside:
            parser.error(f"--term-check is a standalone read-only check; drop {', '.join(_beside)}")

    # P03 (D4): the WASM provisioning commands are standalone operator acts; they never ride along with
    # a render, so combining one with a generation flag is refused rather than silently ignored.
    _wasm_ops = [f for f in ("--wasm-install", "--wasm-status", "--wasm-pin-update") if f in _active_ops]
    if _wasm_ops:
        _wasm_generation = [flag for flag, on in (
            ("--description", bool(getattr(args, "description", None))),
            ("--self", bool(getattr(args, "self_update", False))),
            ("--update", bool(getattr(args, "update", False))),
            ("--output", bool(getattr(args, "output", None))),
        ) if on]
        if _wasm_generation:
            parser.error(f"{_wasm_ops[0]} cannot be combined with {', '.join(_wasm_generation)} "
                         "(WASM provisioning is a standalone operator command, never part of a render)")
    for _flag, _on in (("--remediation", getattr(args, "remediation", None) is not None),
                       ("--tofu", bool(getattr(args, "tofu", False))),
                       ("--pins-out", getattr(args, "pins_out", None) is not None)):
        if _on and getattr(args, "wasm_pin_update", None) is None:
            parser.error(f"{_flag} requires --wasm-pin-update")

    # --stale-remediate / --stale-no-git are modifiers for --stale-check.
    if getattr(args, "stale_remediate", False) and not getattr(args, "stale_check", False):
        parser.error("--stale-remediate requires --stale-check")
    if getattr(args, "stale_no_git", False) and not getattr(args, "stale_check", False):
        parser.error("--stale-no-git requires --stale-check")

    # --keep-within-days is a modifier for --prune-backups; alone it does nothing.
    if (
        getattr(args, "keep_within_days", None) is not None
        and getattr(args, "prune_backups", None) is None
    ):
        parser.error("--keep-within-days only applies with --prune-backups")

    if getattr(args, "fleet", None) is not None and not getattr(args, "fleet_migrate_snapshots", False):
        # Fleet mode is non-destructive by construction: merge-only, and every
        # destructive or single-target mode is rejected.
        if not args.update:
            parser.error("--fleet requires --update")
        if args.overwrite:
            parser.error("--fleet requires --merge (not --overwrite)")
        if not args.merge:
            parser.error("--fleet requires --merge (fleet mode is merge-only)")
        if getattr(args, "shrink_policy", "preserve") == "allow":
            parser.error("--fleet forbids --shrink-policy=allow (it can drop retrofitted user content)")
        _fleet_incompatible = [
            ("self", "--self"), ("prune", "--prune"), ("migrate", "--migrate"),
            ("revert_migration", "--revert-migration"), ("overwrite", "--overwrite"),
            ("adopt_orphans", "--adopt-orphans"), ("adopt_only", "--adopt-only"),
            ("bridge_from", "--bridge-from"),
            ("bridge_refresh", "--bridge-refresh"), ("convert_from", "--convert-from"),
            ("interop_from", "--interop-from"), ("refresh_index", "--refresh-index"),
            ("hydrate_local_db", "--hydrate-local-db"),
            ("query_index", "--query-index"), ("list_backups", "--list-backups"),
            ("restore_backup", "--restore-backup"), ("description", "--description"),
            ("project", "--project"), ("output", "--output"),
            ("add_fence_markers", "--add-fence-markers"),
            ("capture_baseline", "--capture-baseline"), ("check_baseline", "--check-baseline"),
            ("stale_check", "--stale-check"), ("package_team", "--package-team"),
        ]
        for attr, flag in _fleet_incompatible:
            val = getattr(args, attr, None)
            if val:
                parser.error(f"--fleet cannot be combined with {flag} (it operates on many workspaces)")

    if getattr(args, "adopt_only", None):
        # --adopt-only is its own write scope (orchestrator rows, gated agents:); a render mode or
        # a whole-orphan-set adoption alongside it would widen that scope (cli/adopt_only.py).
        for attr, flag in (("overwrite", "--overwrite"), ("migrate", "--migrate"),
                           ("prune", "--prune"), ("adopt_orphans", "--adopt-orphans"),
                           ("update", "--update")):
            if getattr(args, attr, False):
                parser.error(f"--adopt-only and {flag} are mutually exclusive")

    if getattr(args, "accept_routing_loss", None) is not None:
        from agentteams.cli.routing_at_risk import parse_accept_list

        if not (args.overwrite or getattr(args, "migrate", False)):
            parser.error("--accept-routing-loss needs --overwrite or --migrate (only they replace the orchestrator)")
        try:
            parse_accept_list(args.accept_routing_loss)
        except ValueError as exc:
            parser.error(str(exc))

    if getattr(args, "include_prev_digest", False) and not getattr(args, "migrate_decision_log", False):
        parser.error("--include-prev-digest requires --migrate-decision-log")

    if getattr(args, "fleet_migrate_snapshots", False) and getattr(args, "fleet", None) is None:
        parser.error("--fleet-migrate-snapshots requires --fleet DIR")

    if getattr(args, "migrate_decision_log", False):
        # A standalone header upgrade of one file (cli/decision_log_migrate.py): the render modes, the
        # adopt modes and the standalone ops listed below are refused with it, as is skipping its backup.
        # (Not every app.py standalone mode is listed; those not listed simply dispatch first.)
        for attr, flag in (("update", "--update"), ("overwrite", "--overwrite"), ("merge", "--merge"),
                           ("migrate", "--migrate"), ("prune", "--prune"), ("check", "--check"),
                           ("adopt_orphans", "--adopt-orphans"), ("adopt_only", "--adopt-only"),
                           ("no_backup", "--no-backup"), ("fleet", "--fleet"),
                           ("sign_decision", "--sign-decision"), ("verify_waivers", "--verify-waivers"),
                           ("verify_integrity", "--verify-integrity"), ("verify_backup", "--verify-backup"),
                           ("prune_backups", "--prune-backups"), ("convert_from", "--convert-from"),
                           ("interop_from", "--interop-from"), ("bridge_from", "--bridge-from"),
                           ("package_team", "--package-team")):
            if getattr(args, attr, None) not in (None, False):
                parser.error(f"--migrate-decision-log and {flag} are mutually exclusive")

    if getattr(args, "migrate_remediation_log", False):
        for attr, flag in (("update", "--update"), ("overwrite", "--overwrite"), ("merge", "--merge"),
                           ("migrate", "--migrate"), ("prune", "--prune"), ("check", "--check"),
                           ("adopt_orphans", "--adopt-orphans"), ("adopt_only", "--adopt-only"),
                           ("migrate_decision_log", "--migrate-decision-log"),
                           ("fleet", "--fleet"), ("sign_decision", "--sign-decision"),
                           ("convert_from", "--convert-from"), ("interop_from", "--interop-from"),
                           ("bridge_from", "--bridge-from"), ("package_team", "--package-team")):
            if getattr(args, attr, None) not in (None, False):
                parser.error(f"--migrate-remediation-log and {flag} are mutually exclusive")

    if getattr(args, "adopt_orphans", False):
        # Adoption extends the orchestrator's `agents:` roster. A full re-render (--overwrite /
        # --migrate) does that through the `overwrite` clearance. Under --update's default merge,
        # front matter is preserved, so the roster is extended only by the gated
        # `adopt-orphans-merge` path (cli/adopt_merge_gate.py). Anything else would be a silent no-op.
        if not (args.overwrite or args.migrate or getattr(args, "update", False)):
            parser.error(
                "--adopt-orphans requires --overwrite, --migrate or --update "
                "(--update merges: a gated, append-only extension of the orchestrator's agents: list)"
            )
        if args.prune:
            parser.error(
                "--adopt-orphans and --prune are mutually exclusive "
                "(adopt integrates orphan agents; prune deletes them)"
            )

    # agents-md / codex are generate-only AGENTS.md emitters for the
    # convert/bridge paths (their instructions-file emission still hardcodes
    # copilot/claude names and would mislabel the file). The interop path IS
    # supported as of F.2: import_from_cai writes the framework-owned
    # AGENTS.md next to the target agents dir, and both are valid CAI
    # source/target values (agent-cai.schema.json v2 enum). agents-md import
    # is best-effort by nature — its rendered output carries no front matter,
    # so capabilities/handoffs land inferred-or-empty (surfaced via
    # compatibility-report.md). codex emits custom-agent TOML but shares the
    # agents-md AGENTS.md rendering, so it shares this guard.
    # grok (Phase 3, Codex posture): interop target/source and absorb source are supported; convert and bridge stay
    # refused for the same reason (its instructions live in the shared repo-root AGENTS.md).
    if getattr(args, "framework", None) in ("agents-md", "codex", "grok", "antigravity"):
        for attr, flag in (
            ("convert_from", "--convert-from"),
            ("bridge_from", "--bridge-from"),
        ):
            if getattr(args, attr, None):
                fw = getattr(args, "framework")
                parser.error(
                    f"--framework {fw} is a generate-only AGENTS.md emitter and "
                    f"cannot be a {flag} target. Generate a team with "
                    f"`--framework {fw} --description …`, or use the interop "
                    f"path (`--interop-from`), which supports {fw} targets."
                )

    # The WASM agent launcher (P08): --wasm-task/--wasm-task-file/--wasm-provider/--wasm-base-url only with
    # --run-wasm-agent, which needs exactly one task source; --revoke-reason only with --revoke-wasm-run; one launcher
    # action per invocation.
    _wasm_actions = [f for a, f in (("run_wasm_agent", "--run-wasm-agent"), ("revoke_wasm_run", "--revoke-wasm-run"),
                                    ("verify_wasm_run", "--verify-wasm-run")) if getattr(args, a, None) is not None]
    if len(_wasm_actions) > 1:
        parser.error(f"{' and '.join(_wasm_actions)} are mutually exclusive")
    _tasks = [getattr(args, a, None) is not None for a in ("wasm_task", "wasm_task_file")]
    if getattr(args, "run_wasm_agent", None) is not None and sum(_tasks) != 1:
        parser.error("--run-wasm-agent needs exactly one of --wasm-task TEXT or --wasm-task-file PATH")
    if getattr(args, "run_wasm_agent", None) is None and (any(_tasks) or getattr(args, "wasm_provider", None)
                                                          or getattr(args, "wasm_base_url", None) is not None):
        parser.error("--wasm-task, --wasm-task-file, --wasm-provider and --wasm-base-url require --run-wasm-agent")
    if getattr(args, "revoke_reason", None) is not None and getattr(args, "revoke_wasm_run", None) is None:
        parser.error("--revoke-reason requires --revoke-wasm-run")
    if getattr(args, "wasm_tree", False) and getattr(args, "verify_wasm_run", None) is None:
        parser.error("--tree requires --verify-wasm-run")

    # wasm (plan P08): agentteams' own runtime format is generate-only in v1. No convert, bridge, interop (either
    # direction) or absorb: those paths would need CAI mappings for `delegates` and grants (plan Q-2).
    _wasm_uses = (getattr(args, "framework", None) == "wasm" and any(
        getattr(args, a, None) for a in ("convert_from", "bridge_from", "interop_from", "absorb_from")))
    if _wasm_uses or "wasm" in (getattr(args, "interop_source_framework", None),
                                getattr(args, "absorb_source_framework", None)):
        parser.error("--framework wasm is generate-only in v1: it cannot be a --convert-from / --bridge-from / "
                     "--interop-from / --absorb-from target or source. Render it with "
                     "`--framework wasm --description …`.")

    # F.2: interop-to-goose is now supported — the old refusal predates C.3
    # (CAI captures handoffs and the goose adapter renders sub_recipes from
    # them natively), so the "disconnected pile of recipes" failure mode no
    # longer applies. goose is a valid CAI source/target value
    # (agent-cai.schema.json v2 enum).

    # G.1 (plan §5.7): canonical is an INTEROP-ONLY pseudo-framework — the
    # durable on-disk CAI directory (team.cai.json + agents/ + skills/). It
    # has no generation template and no convert/bridge path; it dispatches to
    # canonical.py (materialize/load). Bundle mode is refused here too (the
    # run-time refusal in interop.run_interop stays as the backstop).
    if getattr(args, "interop_skills_only", False) and not getattr(args, "interop_from", None):
        parser.error("--interop-skills-only requires --interop-from <source team dir>")
    if getattr(args, "interop_allow_cooperative", None) and not getattr(args, "interop_from", None):
        parser.error("--interop-allow-cooperative requires --interop-from <source team dir>")

    if getattr(args, "framework", None) == "canonical":
        if not getattr(args, "interop_from", None):
            parser.error(
                "--framework canonical is interop-only: pair it with "
                "--interop-from <source team dir> to export the durable "
                "canonical format (there is no generate/convert/bridge path "
                "for canonical)."
            )
        if getattr(args, "interop_mode", None) == "bundle":
            parser.error(
                "--framework canonical does not support --interop-mode bundle: "
                "bundle artifacts would land inside the canonical directory and "
                "corrupt its references/ tree on load. Use --interop-mode direct."
            )
    if (
        getattr(args, "interop_source_framework", None) == "canonical"
        and not getattr(args, "interop_from", None)
    ):
        parser.error(
            "--interop-source-framework canonical requires --interop-from "
            "<canonical dir> (a directory holding team.cai.json)."
        )

    # Open-items remediation OPEN-3: generic is a BRIDGE-ONLY target — it has no
    # registry.py adapter entry (FRAMEWORKS[...] lookups in cli/commands.py's
    # _run_convert/_run_interop would KeyError on it, the same reachability gap
    # canonical already needed the block above to avoid), so it must be rejected
    # here rather than left to crash further down.
    if getattr(args, "framework", None) == "generic" and not getattr(args, "bridge_from", None):
        parser.error(
            "--framework generic is bridge-only: pair it with --bridge-from "
            "<source team dir> (there is no generate/convert/interop path for "
            "generic)."
        )

    if args.convert_from and args.interop_from:
        parser.error("--convert-from and --interop-from are mutually exclusive")

    if args.bridge_from and args.convert_from:
        parser.error("--bridge-from and --convert-from are mutually exclusive")

    if args.bridge_from and args.interop_from:
        parser.error("--bridge-from and --interop-from are mutually exclusive")

    if args.bridge_from and args.interop_from:
        parser.error("--bridge-from and --interop-from are mutually exclusive")

    # C.1: --absorb-from is mutually exclusive with the other source-dir flags
    if args.absorb_from and args.convert_from:
        parser.error("--absorb-from and --convert-from are mutually exclusive")
    if args.absorb_from and args.interop_from:
        parser.error("--absorb-from and --interop-from are mutually exclusive")
    if args.absorb_from and args.bridge_from:
        parser.error("--absorb-from and --bridge-from are mutually exclusive")

    if args.bridge_check and args.bridge_refresh:
        parser.error("--bridge-check cannot be combined with --bridge-refresh")

    if args.bridge_check and not args.bridge_from:
        parser.error("--bridge-check requires --bridge-from." + _BRIDGE_USAGE_HINT)

    if args.bridge_refresh and not args.bridge_from:
        parser.error("--bridge-refresh requires --bridge-from." + _BRIDGE_USAGE_HINT)

    if getattr(args, "recipe_check", False) and getattr(args, "framework", None) != "goose":
        parser.error("--recipe-check requires --framework goose")

    if args.refresh_index and args.query_index:
        parser.error("--refresh-index and --query-index are mutually exclusive")

    if getattr(args, "hydrate_local_db", False):
        # A standalone write of one disposable file: nothing that renders, reads or rebuilds beside it.
        for attr, flag in (
            ("refresh_index", "--refresh-index"), ("query_index", "--query-index"),
            ("refresh_code_index", "--refresh-code-index"), ("query_code", "--query-code"),
            ("update", "--update"), ("overwrite", "--overwrite"), ("prune", "--prune"), ("check", "--check"),
            ("scan_security", "--scan-security"), ("post_audit", "--post-audit"),
            ("auto_correct", "--auto-correct"), ("enrich", "--enrich"), ("migrate", "--migrate"),
            ("revert_migration", "--revert-migration"), ("list_backups", "--list-backups"),
            ("restore_backup", "--restore-backup"), ("absorb_from", "--absorb-from"),
        ):
            if getattr(args, attr, None) not in (None, False):
                parser.error(f"{flag} cannot be used with --hydrate-local-db")

    if args.refresh_index:
        refresh_incompatible = [
            ("update", "--update"),
            ("prune", "--prune"),
            ("check", "--check"),
            ("scan_security", "--scan-security"),
            ("post_audit", "--post-audit"),
            ("auto_correct", "--auto-correct"),
            ("enrich", "--enrich"),
            ("migrate", "--migrate"),
            ("revert_migration", "--revert-migration"),
            ("list_backups", "--list-backups"),
            ("restore_backup", "--restore-backup"),
            ("convert_from", "--convert-from"),
            ("interop_from", "--interop-from"),
            ("bridge_from", "--bridge-from"),
            ("bridge_check", "--bridge-check"),
            ("bridge_refresh", "--bridge-refresh"),
            ("absorb_from", "--absorb-from"),
        ]
        for attr, flag in refresh_incompatible:
            val = getattr(args, attr)
            if attr == "restore_backup":
                if val is not None:
                    parser.error(f"{flag} cannot be used with --refresh-index")
            elif val:
                parser.error(f"{flag} cannot be used with --refresh-index")

    if args.query_index:
        query_incompatible = [
            ("update", "--update"),
            ("prune", "--prune"),
            ("check", "--check"),
            ("scan_security", "--scan-security"),
            ("post_audit", "--post-audit"),
            ("auto_correct", "--auto-correct"),
            ("enrich", "--enrich"),
            ("migrate", "--migrate"),
            ("revert_migration", "--revert-migration"),
            ("list_backups", "--list-backups"),
            ("restore_backup", "--restore-backup"),
            ("convert_from", "--convert-from"),
            ("interop_from", "--interop-from"),
            ("bridge_from", "--bridge-from"),
            ("bridge_check", "--bridge-check"),
            ("bridge_refresh", "--bridge-refresh"),
            ("absorb_from", "--absorb-from"),
        ]
        for attr, flag in query_incompatible:
            val = getattr(args, attr)
            if attr == "restore_backup":
                if val is not None:
                    parser.error(f"{flag} cannot be used with --query-index")
            elif val:
                parser.error(f"{flag} cannot be used with --query-index")

    # --description is allowed: under write_policy it makes convert refuse (it doesn't apply the policy).
    convert_incompatible = [
        ("project", "--project"),
        ("self_update", "--self"),
        ("no_scan", "--no-scan"),
        ("update", "--update"),
        ("prune", "--prune"),
        ("check", "--check"),
        ("refresh_index", "--refresh-index"),
        ("hydrate_local_db", "--hydrate-local-db"),
        ("query_index", "--query-index"),
        ("scan_security", "--scan-security"),
        ("post_audit", "--post-audit"),
        ("auto_correct", "--auto-correct"),
        ("enrich", "--enrich"),
        ("merge", "--merge"),
        ("migrate", "--migrate"),
        ("revert_migration", "--revert-migration"),
        ("list_backups", "--list-backups"),
        ("restore_backup", "--restore-backup"),
    ]

    # --description is allowed: it supplies the target team's write_policy/mcp_grants (M6); no generation runs.
    interop_incompatible = [
        ("project", "--project"),
        ("self_update", "--self"),
        ("no_scan", "--no-scan"),
        ("update", "--update"),
        ("prune", "--prune"),
        ("check", "--check"),
        ("refresh_index", "--refresh-index"),
        ("hydrate_local_db", "--hydrate-local-db"),
        ("query_index", "--query-index"),
        ("scan_security", "--scan-security"),
        ("post_audit", "--post-audit"),
        ("auto_correct", "--auto-correct"),
        ("enrich", "--enrich"),
        ("merge", "--merge"),
        ("migrate", "--migrate"),
        ("revert_migration", "--revert-migration"),
        ("list_backups", "--list-backups"),
        ("restore_backup", "--restore-backup"),
    ]

    # --description is allowed: under write_policy it makes bridge subagent stubs refuse.
    bridge_incompatible = [
        ("project", "--project"),
        ("self_update", "--self"),
        ("no_scan", "--no-scan"),
        ("update", "--update"),
        ("prune", "--prune"),
        ("check", "--check"),
        ("refresh_index", "--refresh-index"),
        ("hydrate_local_db", "--hydrate-local-db"),
        ("query_index", "--query-index"),
        ("scan_security", "--scan-security"),
        ("post_audit", "--post-audit"),
        ("auto_correct", "--auto-correct"),
        ("enrich", "--enrich"),
        ("merge", "--merge"),
        ("migrate", "--migrate"),
        ("revert_migration", "--revert-migration"),
        ("list_backups", "--list-backups"),
        ("restore_backup", "--restore-backup"),
    ]

    if args.convert_from:
        for attr, flag in convert_incompatible:
            val = getattr(args, attr)
            if attr == "description":
                if val is not None:
                    parser.error(f"{flag} cannot be used with --convert-from")
            elif attr == "restore_backup":
                if val is not None:
                    parser.error(f"{flag} cannot be used with --convert-from")
            elif val:
                parser.error(f"{flag} cannot be used with --convert-from")

    if args.interop_from:
        for attr, flag in interop_incompatible:
            val = getattr(args, attr)
            if attr == "restore_backup":
                if val is not None:
                    parser.error(f"{flag} cannot be used with --interop-from")
            elif val:
                parser.error(f"{flag} cannot be used with --interop-from")

    if args.bridge_from:
        for attr, flag in bridge_incompatible:
            val = getattr(args, attr)
            if attr == "description":
                if val is not None:
                    parser.error(f"{flag} cannot be used with --bridge-from." + _BRIDGE_USAGE_HINT)
            elif attr == "restore_backup":
                if val is not None:
                    parser.error(f"{flag} cannot be used with --bridge-from." + _BRIDGE_USAGE_HINT)
            elif val:
                parser.error(f"{flag} cannot be used with --bridge-from." + _BRIDGE_USAGE_HINT)

    # Open-items remediation OPEN-5: --package-team is its own standalone mode
    # (like --bridge-from/--convert-from/--interop-from), mutually exclusive
    # with every other standalone op that dispatches earlier in app.py's
    # if-chain (D.7 finding: unlike the other three modes, --package-team is
    # new rather than inherited, so this closes the full dispatch-shadowing
    # set here rather than only the two combinations D.6 originally covered
    # — a silent no-op, not an error, is what happens without this: whichever
    # branch app.py reaches first wins and --package-team is dropped).
    _package_team_incompatible = [
        ("backup_mirror", "--backup-mirror"), ("fleet", "--fleet"),
        ("capture_baseline", "--capture-baseline"), ("check_baseline", "--check-baseline"),
        ("verify_waivers", "--verify-waivers"), ("verify_grants", "--verify-grants"),
        ("issue_grant", "--issue-grant"), ("sign_grant", "--sign-grant"),
        ("verify_directives", "--verify-directives"), ("issue_directive", "--issue-directive"),
        ("audit_exceptions", "--audit-exceptions"), ("list_exceptions", "--list-exceptions"),
        ("sign_decision", "--sign-decision"),
        ("redteam", "--redteam"),
        ("accept_probe_baseline", "--accept-probe-baseline"),
        ("write_integrity_manifest", "--write-integrity-manifest"),
        ("verify_integrity", "--verify-integrity"), ("verify_backup", "--verify-backup"),
        ("prune_backups", "--prune-backups"), ("stale_check", "--stale-check"),
        ("stale_restore", "--stale-restore"), ("add_fence_markers", "--add-fence-markers"),
        ("refresh_graph", "--refresh-graph"), ("refresh_architecture", "--refresh-architecture"),
        ("install_git_hooks", "--install-git-hooks"), ("self_update", "--self"),
        ("revert_migration", "--revert-migration"), ("migrate", "--migrate"),
        ("convert_from", "--convert-from"), ("interop_from", "--interop-from"),
        ("goose_source", "--goose-source"), ("goose_model", "--goose-model"),
        ("goose_show", "--goose-show"), ("recipe_check", "--recipe-check"),
        ("bridge_from", "--bridge-from"), ("absorb_from", "--absorb-from"),
    ]
    if getattr(args, "package_team", None):
        for attr, flag in _package_team_incompatible:
            if getattr(args, attr, None):
                parser.error(f"--package-team and {flag} are mutually exclusive")
    elif getattr(args, "package_source_framework", None):
        parser.error("--package-source-framework requires --package-team")
