"""
parser.py — CLI argument parser and option-combination validation.

Extracted verbatim from build_team.py (CH-07 modular structure). build_team
re-exports _build_parser / _validate_option_combinations / _BRIDGE_USAGE_HINT,
so callers (main, agentteams.man) and tests resolve them in build_team's
namespace unchanged.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from agentteams import __version__
from agentteams.capability_hints import AGENTTEAMS_GIT_SOURCE
from agentteams.cli.all_surfaces_switch import add_all_surfaces_arguments
from agentteams.cli.backup_switch import add_stale_and_backup_arguments
from agentteams.cli.fleet_switch import add_fleet_arguments
from agentteams.cli.goose_switch import add_goose_arguments
from agentteams.cli.package_switch import add_package_arguments
from agentteams.cli.sync_switch import add_sync_arguments
from agentteams.mcp_servers import SERVERS as _MCP_SERVERS
from agentteams.cli.agent_doc_sync_switch import add_agent_doc_sync_arguments
from agentteams.cli.docs_sync_switch import add_docs_sync_arguments
from agentteams.cli.knowledge_switch import add_knowledge_arguments
from agentteams.cli.branch_switch import add_branch_arguments
from agentteams.cli.local_ci_switch import add_local_ci_arguments
from agentteams.cli.merge_authorization_switch import add_merge_authorization_arguments
from agentteams.cli.key_retirement_verb import add_arguments as add_key_retirement_arguments
from agentteams.cli.agent_runtime_switch import add_agent_runtime_arguments
from agentteams.emit import DEFAULT_BACKUP_KEEP_LAST
from agentteams.frameworks.registry import FRAMEWORKS, FRAMEWORK_IDS, agents_dir_for


class _VersionAction(argparse.Action):
    """``--version``: the package version plus where the code comes from, computed only when asked."""

    def __init__(self, option_strings: list[str], dest: str = argparse.SUPPRESS, default: Any = argparse.SUPPRESS,
                 help: str | None = None) -> None:
        super().__init__(option_strings=option_strings, dest=dest, default=default, nargs=0, help=help)

    def __call__(self, parser: argparse.ArgumentParser, namespace: argparse.Namespace, values: Any,
                 option_string: str | None = None) -> None:
        from agentteams.source_provenance import describe

        print(f"{parser.prog} {__version__} {describe()}")  # stdout, like argparse's own version action
        parser.exit()

def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="agentteams",
        description="Generate a complete agent team for any project.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__,
    )
    parser.add_argument(
        "--description", "-d",
        metavar="PATH",
        required=False,
        default=None,
        help="Project description file (.json or .md). Required unless --self is used. With --interop-from, "
             "supplies the target team's write_policy and mcp_grants (claude, goose and codex imports; codex "
             "only into a native Codex team rendered under the switch).",
    )
    parser.add_argument(
        "--project", "-p",
        metavar="PATH",
        default=None,
        help="Project directory to scan and use as base (overrides existing_project_path in description)",
    )
    parser.add_argument(
        "--framework", "-f",
        choices=list(FRAMEWORKS.keys()) + ["canonical", "generic"],
        default="copilot-vscode",
        metavar="NAME",
        help=(
            f"Target framework: {', '.join(FRAMEWORKS)} (default: copilot-vscode). "
            "'canonical' is the durable on-disk canonical format (interop-only, "
            "pair with --interop-from; not a rendering target). 'generic' emits "
            "only framework-agnostic bridge artifacts (bridge-only, pair with "
            "--bridge-from; no native consumer entry files)."
        ),
    )
    parser.add_argument(
        "--output", "-o",
        metavar="DIR",
        default=None,
        help=(
            "Output directory for agent files. "
            "Default: <project>/.github/agents/ (copilot-vscode, copilot-cli), "
            "<project>/.claude/agents/ (claude), "
            "<project>/.goose/recipes/ (goose), "
            "<project>/.agents/ (agents-md; team brief also written to repo-root AGENTS.md). "
            "<project>/.codex/agents/ (codex custom-agent TOML; repo-root AGENTS.md only "
            "when absent or Codex-generated). "
            "With --package-team: the destination .zip FILE path, not a directory "
            "(default: ./team-package.zip)."
        ),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be generated without writing files",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="With --dry-run: emit the per-file action plan as a single JSON "
             "document on stdout. With --mcp-need-report or --knowledge-refresh: emit the report as "
             "JSON. (No-op otherwise.)",
    )
    overwrite_group = parser.add_mutually_exclusive_group()
    overwrite_group.add_argument(
        "--overwrite",
        action="store_true",
        help="Overwrite existing agent files unconditionally (full-file replacement). "
             "Use --merge instead to preserve user-authored content in fenced files. "
             "With --package-team: replace an existing output zip file instead of "
             "refusing to run.",
    )
    parser.add_argument(
        "--discard-user-regions",
        action="store_true",
        dest="discard_user_regions",
        default=False,
        help="With --overwrite: drop the user-editable '## Project-Specific Notes' / '## Project-Specific "
             "Rules' / '## Project Layout' regions instead of carrying them into the new files (the default carries them and "
             "prints each one, since carried text is instruction-bearing).",
    )
    overwrite_group.add_argument(
        "--merge",
        action="store_true",
        help="Update only template-fenced regions in existing agent files, "
             "preserving all user-authored content outside fence markers. "
             "Skips legacy files (no fence markers) with a warning.",
    )
    parser.add_argument(
        "--yes", "-y",
        action="store_true",
        help="Non-interactive: answer yes to all prompts",
    )
    parser.add_argument(
        "--no-scan",
        action="store_true",
        help="Disable project directory scanning",
    )
    parser.add_argument(
        "--cost-routing",
        action="store_true",
        help="OFF by default. When set, emit references/model-routing.json — a "
             "framework-neutral per-agent model-tier contract (governance agents "
             "-> 'cheap', producers/experts -> 'primary'). Generated agent files "
             "are unchanged either way; this only adds the opt-in contract artifact.",
    )
    parser.add_argument(
        "--update",
        action="store_true",
        help="Re-render drifted files and emit new agents added to the taxonomy. "
             "Default behavior merges only template-fenced regions, preserving all "
             "user-authored content outside fence markers (same as --update --merge), except "
             "the generated PROJECTED-RULES / PROJECT-RULES-POINTER blocks (see --sync-project-rules). "
             "Use --update --overwrite to fully re-render existing files, replacing "
             "user-authored content (requires security clearance). "
             "Preserves manually-filled {MANUAL:*} values from existing files. "
             "Removed agents are reported but not deleted (use --prune to remove them).",
    )
    parser.add_argument(
        "--prune",
        action="store_true",
        help="Used with --update: also delete agent files that are no longer part of the team.",
    )
    parser.add_argument(
        "--materialize-native",
        action="store_true",
        dest="materialize_native",
        help="Used with --update against a BRIDGE target (a .claude/ etc. that bridges to a "
             "canonical framework elsewhere): opt in to generating a full NATIVE team over "
             "the bridge. Without this flag, --update on a detected bridge fails closed with "
             "guidance rather than silently materializing a native team (D3). Detection uses "
             "a structured bridge marker (references/bridges/<source>-to-<framework>/"
             "bridge-manifest.json for the target framework, or an AGENTTEAMS-BRIDGE "
             "HTML-comment fence in an entry file), never a substring match on agent bodies.",
    )
    parser.add_argument(
        "--adopt-orphans",
        action="store_true",
        dest="adopt_orphans",
        help="Register pre-existing agent files that the generated taxonomy does "
             "not produce (e.g. bespoke custom agents) into the team roster — the "
             "orchestrator's handoff list and domain routing — WITHOUT generating "
             "or overwriting their files. The opposite of --prune: integrate "
             "orphans instead of removing them. With --overwrite or --migrate the "
             "orchestrator is re-rendered (overwrite clearance). With --update (merge) "
             "every agent gets a routing row and the orchestrator's agents: list is "
             "extended append-only, gated as `adopt-orphans-merge`: governed workspaces "
             "only, and a signed decision whose scope is adopt-orphans-merge, whose effect_grants "
             "list exactly agents:<slug> for the slugs a --dry-run --json reports, and whose "
             "derives_from names the recorded decision it descends from.",
    )
    parser.add_argument(
        "--adopt-only",
        metavar="SLUG[,SLUG...]",
        dest="adopt_only",
        default=None,
        help="Adopt exactly the named orphan agents and nothing else: no render. Each slug must be "
             "an adoptable orphan in the target agent directory, or the whole run refuses. Only the "
             "adopted rows inside the orchestrator's routing_table_rows fence are rewritten (every "
             "other row stays byte-identical; a second run is a no-op; a later --update carries "
             "them forward). Where the orchestrator has an agents: list (Copilot) it is extended "
             "with exactly the named slugs through the adopt-orphans-merge gate (governed "
             "workspace, Ed25519-signed decision with effect_grants exactly agents:<slug>). "
             "--dry-run --json reports the row diff, the agents: additions and each slug's tools: "
             "line, flagged when wider than read-only (Read/Grep/Glob, read/search; any other or "
             "unknown tool counts as wider). Needs --description, --self, or the project's own brief "
             "(found under --project or the working directory when the agents directory is in that "
             "project); --output, when given, is "
             "the agents directory that holds the orchestrator (copilot and claude take it as given, "
             "so a project root refuses). Mutually exclusive with --update, --overwrite, --migrate, "
             "--prune and --adopt-orphans.",
    )
    parser.add_argument(
        "--accept-routing-loss",
        metavar="SLUG[,SLUG...]",
        dest="accept_routing_loss",
        default=None,
        help="Let an --overwrite (or --migrate) replace an orchestrator that routes to agents this build "
             "does not keep (#392 item 12). Without it such a run refuses before any write and names them. "
             "The list must equal exactly the slugs the refusal (or --dry-run --json's routing_loss) names: "
             "no wildcard, superset or subset. --yes never acknowledges the loss.",
    )
    parser.add_argument(
        "--migrate-decision-log",
        action="store_true",
        dest="migrate_decision_log",
        help="Upgrade the target team's references/security-decisions.log.csv header to the signing "
             "schema, then exit (no render). Existing columns stay in place; the missing columns of "
             "decision_log.SIGNED_DECISION_COLUMNS are appended, except prev_digest (chaining stays "
             "opt-in unless --include-prev-digest is also passed); text_digest, which binds a signed row's conditions and evidence, is added empty and "
             "filled by --sign-decision on new rows. The header line is rewritten; each data line keeps its bytes as a prefix, and a row "
             "narrower than the new header gets empty cells appended (signed payloads unchanged; a torn "
             "row is refused). Backed "
             "up first, written atomically, idempotent; a malformed or unknown header is refused, as is "
             "a row with a value past the old header. Adding the signature column activates signing, so "
             "every live unsigned PASS, CONDITIONAL PASS or HALT-RETRACTED row stops clearing: --dry-run "
             "lists them by line and action, and a real run prints them and requires --yes. Works with "
             "--self or --description, --framework, --output, --dry-run and --json.",
    )
    parser.add_argument(
        "--include-prev-digest",
        action="store_true",
        dest="include_prev_digest",
        help="With --migrate-decision-log: also append prev_digest (empty on existing rows so signed "
             "payloads stay unchanged) for ledgers that require the full 24-column hash-chained schema.",
    )
    parser.add_argument(
        "--migrate-remediation-log",
        action="store_true",
        dest="migrate_remediation_log",
        help="Upgrade legacy 6-column references/agentteams-remediation-log.csv files (repo-root and "
             "surface directories under --project, else CWD) to the canonical 8-column schema "
             "(appending empty resolved_date and resolved_evidence columns), then exit. Atomic, "
             "idempotent, supports --dry-run and --json, and fails closed on malformed rows or "
             "unrecognized headers without mutating disk.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Check for template drift and structural changes without writing any files "
             "(exit code 1 if drift or structural changes are detected, when a Copilot "
             "agent's Project-Specific Notes start past the 30,000-character body limit, or "
             "when a projected Project-Specific Rules copy is out of date or refused). "
             "Operator text in a Project-Specific Notes/Rules region is not drift.",
    )
    parser.add_argument(
        "--strict-prompt-roots",
        action="store_true",
        dest="strict_prompt_roots",
        help="With --check: also exit 1 when a prompt root (copilot-instructions.md, AGENTS.md, "
             ".github/prompts/**, a team agent file, ...) changed since the last build. Without "
             "it the PROMPT-ROOT CHANGED warning is advisory",
    )
    parser.add_argument(
        "--doctor",
        action="store_true",
        dest="doctor",
        help=(
            "Report whether the project's providers agree, and write nothing: Project-Specific Rules copies and "
            "notes pointers, memory-index copies, Copilot body limits, agents missing on some provider, notes "
            "that differ by provider, and a frozen AGENTS.md with an older constitutional core. Exit code 1 on "
            "a failure. Uses --project (else the working directory)."
        ),
    )
    parser.add_argument(
        "--check-shell-rc",
        action="store_true",
        dest="check_shell_rc",
        help=(
            "With --doctor: opt-in advisory scan of ~/.zshrc and ~/.bashrc for plaintext API key exports "
            "(recommends `agentteams --key store <provider>`; never causes a FAIL)."
        ),
    )
    parser.add_argument(
        "--prune-orphan-fences",
        nargs="+",
        metavar="FENCE_ID",
        dest="prune_orphan_fences",
        help=(
            "Remove the named co-owner fences (grok_runtime, antigravity_runtime) from the "
            "project's root AGENTS.md when no trace of their framework is left (pin, build log, agents or "
            "top-level dir; --doctor lists them). codex_write_policy is never removed: edit it out by hand. Refuses a still-rendered, "
            "unknown, duplicated, unbalanced, nested or code-block fence and a symlinked or non-UTF-8 file; "
            "backs the file up first and prints the diff. With --dry-run it writes nothing. Uses --project "
            "(else the working directory)."
        ),
    )
    parser.add_argument(
        "--reorder-agents-md",
        action="store_true",
        dest="reorder_agents_md",
        help=(
            "Move the seven generator-owned governance sections of the project's root AGENTS.md to the top, after "
            "its notice and title, in the template's order, so Antigravity reads them within its first 24,000 bytes. "
            "No section's text changes. Lists every section still past the limit; refuses, writing nothing, malformed "
            "or code-block fences, a file agentteams did not generate, governance or project rules that would end past "
            "the limit, and a move that would push other unfenced text or the write policy past it. Backs the file up first and prints the diff. With --dry-run it writes nothing. Uses "
            "--project (else the working directory)."
        ),
    )
    parser.add_argument(
        "--accept-truncated-project-rules",
        action="store_true",
        dest="accept_truncated_project_rules",
        help="With --reorder-agents-md: write even when project rules would end past the 24,000-byte "
             "limit, or the move would push other unfenced text or the write policy past it.",
    )
    parser.add_argument(
        "--ide",
        choices=("android-studio", "positron", "codex", "claude", "goose", "grok"),
        default=None,
        dest="ide",
        help=(
            "Emit inert IDE-specific overlay examples under the project root (e.g. --ide positron, "
            "--ide codex, --ide android-studio, --ide claude, --ide goose, --ide grok) without touching "
            "live IDE profiles or active repo configs. Uses --project (else the working directory) and "
            "optional --team-id / --dry-run."
        ),
    )
    parser.add_argument(
        "--sync-project-rules",
        action="store_true",
        dest="sync_project_rules",
        help=(
            "Copy the project's Project-Specific Rules (from the brief's project_rules_source, else the source "
            "the copies record, else the one instruction file that has rules) into every other provider's entry "
            "file, and a pointer into the security and orchestrator notes; frozen surfaces skipped, hand-edited "
            "copies refused. Runs after every generate and --update too. Runs in the working directory only; "
            "with --dry-run it writes nothing."
        ),
    )
    parser.add_argument(
        "--refresh-index",
        action="store_true",
        dest="refresh_index",
        help=(
            "Rebuild every surface's references/memory-index.json from the same sources "
            "(frozen surfaces skipped; no template emit/update). Useful after editing "
            "work summaries or docs."
        ),
    )
    parser.add_argument(
        "--hydrate-local-db",
        action="store_true",
        dest="hydrate_local_db",
        help=(
            "(Re)build .agentteams/local.db, a disposable SQLite full-text copy of the memory "
            "index's sources (gitignored work summaries included), and exit. Refuses unless git ignores "
            ".agentteams/local.db*. --query-index and the recall MCP server use it "
            "while it matches the sources, and references/memory-index.json otherwise. POSIX only. "
            "With --dry-run it writes nothing."
        ),
    )
    parser.add_argument(
        "--agent-check",
        action="store_true",
        dest="agent_check",
        help=(
            "Run the ≤24h framework-conformance check and exit (no template emit/update, no "
            "fetch, no adapter edits; records only a small local ledger). Prints "
            "STATUS=/NEEDS_AGENT_ACTION=/ROUTE=; on a route it "
            "names the drifting frameworks for @framework-adapters-expert. See "
            "references/provider-adapter-refresh.procedure.md §7."
        ),
    )
    parser.add_argument(
        "--window-hours",
        metavar="H",
        dest="agent_check_window_hours",
        type=float,
        default=None,
        help="Cadence window for --agent-check (default 24). Ignored without --agent-check.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        dest="agent_check_force",
        help="With --agent-check: bypass the 24h ledger gate and check now. Ignored otherwise.",
    )
    parser.add_argument(
        "--query-index",
        metavar="TEXT",
        dest="query_index",
        default=None,
        help=(
            "Query the memory index and print ranked hits: from .agentteams/local.db when it is "
            "current, else from references/memory-index.json. Read-only: a stale index is reported, "
            "not rebuilt. Uses another surface's index when "
            "the output directory has none."
        ),
    )
    parser.add_argument(
        "--query-k",
        metavar="N",
        dest="query_k",
        type=int,
        default=5,
        help="Number of ranked results to return with --query-index (default: 5).",
    )
    parser.add_argument(
        "--query-strategy",
        choices=["lexical", "vector"],
        default="lexical",
        dest="query_strategy",
        help=(
            "Query strategy for --query-index: 'lexical' (BM25, default) or 'vector' "
            "(cosine similarity, better for semantic/thematic matching)."
        ),
    )
    parser.add_argument(
        "--refresh-code-index",
        action="store_true",
        dest="refresh_code_index",
        help=(
            "Rebuild the code & API index only (references/code-index/, a "
            "gitignored local cache) and exit. Indexes local scripts (and, in "
            "later phases, the external API modules/docs they use). Useful after "
            "editing scripts or bumping dependencies."
        ),
    )
    parser.add_argument(
        "--query-code",
        metavar="TEXT",
        dest="query_code",
        default=None,
        help=(
            "Query the code & API index and print ranked hits. Auto-refreshes a "
            "stale local partition first. Requires a pre-existing cache (run "
            "--refresh-code-index or --update once)."
        ),
    )
    parser.add_argument(
        "--code-query-k",
        metavar="N",
        dest="code_query_k",
        type=int,
        default=5,
        help="Number of ranked results to return with --query-code (default: 5).",
    )
    parser.add_argument(
        "--code-query-strategy",
        choices=["lexical", "vector"],
        default="lexical",
        dest="code_query_strategy",
        help=(
            "Query strategy for --query-code: 'lexical' (BM25, default — better "
            "for identifier/keyword matching) or 'vector' (cosine similarity)."
        ),
    )
    parser.add_argument(
        "--code-kind",
        choices=["local", "api", "doc", "all"],
        default="all",
        dest="code_kind",
        help=(
            "Filter --query-code by source kind: 'local' (repository scripts), "
            "'api' (external API modules), 'doc' (API documentation), or 'all' "
            "(default)."
        ),
    )
    parser.add_argument(
        "--fail-on-legacy-skip",
        action="store_true",
        dest="fail_on_legacy_skip",
        help=(
            "Exit with non-zero status if --merge skipped any files due to "
            "missing fence markers (legacy files). Use in CI to enforce that "
            "template updates always propagate to downstream repositories."
        ),
    )
    parser.add_argument(
        "--no-vscode-tasks",
        action="store_true",
        dest="no_vscode_tasks",
        help=(
            "Suppress generation of .vscode/tasks.json. By default, agentteams "
            "emits a tasks.json at the project root containing discovered project "
            "commands (npm scripts, Makefile PHONY targets, etc.) and agentteams "
            "meta-tasks. Pass this flag for repositories that manage tasks.json "
            "manually."
        ),
    )
    parser.add_argument(
        "--refresh-graph",
        action="store_true",
        dest="refresh_graph",
        help=(
            "Standalone: regenerate references/pipeline-graph.md from the agent "
            "files on disk (.github/agents/ or .claude/agents/) and exit. Writes "
            "only when the topology changed. Offline, no --description needed. "
            "This is what the installed pre-commit hook calls; resolve the target "
            "tree from --output/--project (default: current directory)."
        ),
    )
    parser.add_argument(
        "--refresh-architecture",
        action="store_true",
        dest="refresh_architecture",
        help=(
            "Standalone: regenerate references/architecture-graph.md — a "
            "module-dependency map of the repository's own Python package "
            "(auto-detected) built from its import statements — and exit. Writes "
            "only when the module graph changed. Offline, no --description needed. "
            "Refreshed by the same pre-commit hook on any staged .py change."
        ),
    )
    parser.add_argument(
        "--install-git-hooks",
        action="store_true",
        dest="install_git_hooks",
        help=(
            "Standalone: install (or sentinel-merge) a pre-commit hook that "
            "refreshes references/pipeline-graph.md whenever agent files are part "
            "of a commit, then exit. Idempotent; preserves any pre-existing hook "
            "body. Target repo resolved from --output/--project (default: CWD)."
        ),
    )
    parser.add_argument(
        "--no-git-hooks",
        action="store_true",
        dest="no_git_hooks",
        help=(
            "Opt OUT of the default behaviour where a successful generate/update "
            "auto-installs the pipeline-graph pre-commit hook into the target git "
            "repository. Pass this flag for repositories that manage git hooks "
            "manually or run in environments where hooks are undesirable."
        ),
    )
    parser.add_argument(
        "--code-index-hook",
        action="store_true",
        dest="code_index_hook",
        help=(
            "Opt IN to a pre-commit warm-up that refreshes the code & API index "
            "cache when scripts or dependency manifests are committed. The cache "
            "is gitignored, so this clause never stages anything (unlike the "
            "graph refreshes). Off by default: --query-code already rebuilds a "
            "stale partition on demand. Applies to --install-git-hooks and the "
            "auto-install on generate/update."
        ),
    )
    parser.add_argument(
        "--no-add-fence-markers",
        action="store_true",
        dest="no_add_fence_markers",
        help=(
            "Opt OUT of the default behaviour where --update --merge (with "
            "--yes) auto-retrofits AGENTTEAMS `content` fence markers onto "
            "legacy (unfenced) files so their template region becomes mergeable "
            "instead of being skipped. Each retrofit is backed up first and the "
            "shrink-guard still suppresses material template shrinks, so the "
            "legacy body is recoverable. Pass this flag to keep the conservative "
            "skip-legacy behaviour (distinct from the standalone per-file "
            "`--add-fence-markers PATH` retrofit)."
        ),
    )
    parser.add_argument(
        "--scan-security",
        action="store_true",
        help="Scan generated agent files for security issues (PII, credentials, unresolved placeholders)",
    )
    parser.add_argument(
        "--check-budget",
        action="store_true",
        dest="check_budget",
        help=(
            "Audit live .agent.md files for token-budget overrun and "
            "prompt-cache prefix volatility. Read-only. Exits 1 on fail-class "
            "findings; 0 on warn-class only. Routes remediation to @agent-refactor."
        ),
    )
    parser.add_argument(
        "--check-rank",
        action="store_true",
        dest="check_rank",
        help=(
            "AP-2: audit live agent files for rank-conformance — flag any agent "
            "whose declared tools exceed what its taxonomy rank permits "
            "(C-3 capability surface vs. rank ceiling + recorded per-agent "
            "overrides). Read-only, warn-only: always exits 0. Routes real "
            "over-grants to @security."
        ),
    )
    parser.add_argument(
        "--check-rank-strict",
        action="store_true",
        dest="check_rank_strict",
        help="AP-2 blocking variant of --check-rank: exits non-zero on any rank "
        "over-grant (opt-in CI gate; implies --check-rank).",
    )
    parser.add_argument(
        "--check-wiring",
        action="store_true",
        dest="check_wiring",
        help="P1-3: verify an emitted workspace-confinement sandbox block was actually "
        "merged into the live .claude/settings.json (it is inert until merged), together with "
        "the PreToolUse constitutional-gate hook and every emitted permissions.deny rule. "
        "Read-only, output-only; exits non-zero when a confinement was emitted but any of "
        "these is not live (warns only when no confinement was requested). Also "
        "checks that the constitutional gate's interpreter pin (<hooks>/agentteams-python) or "
        "plain python3 can import agentteams, and fails with the fix when neither can.",
    )
    parser.add_argument(
        "--enable-gate",
        action="store_true",
        dest="enable_gate",
        default=False,
        help="Operator-only (#563; refused inside an agent session): merge only the "
        "PreToolUse constitutional-gate entry from .claude/settings.hooks.example.json into "
        ".claude/settings.json and write the .claude/hooks/agentteams-python interpreter pin "
        "with its .gitignore rule. Supports --project and --dry-run.",
    )
    parser.add_argument(
        "--term-check",
        nargs="?",
        const="",
        default=None,
        metavar="AGENTS_DIR",
        dest="term_check",
        help="Beta (#548): check a team's term register (<AGENTS_DIR>/terminology/terms.json, default the "
        "working directory) against the text inside well-formed AGENTTEAMS fences only, never user-editable "
        "sections; a file with broken fences is not scanned and is a FENCE defect. Live check: blocking codes "
        "SCHEMA AMBIG SCOPE DISC ORPHAN NOREG FENCE (NOREG for a named directory with no register). Read-only "
        "and standalone; exits 1 on a defect, 2 on an I/O error, and 0 with NOTHING CHECKED when the working "
        "directory has no register. Matching finds forms, not meanings.",
    )
    parser.add_argument(
        "--term-check-advisory",
        action="store_true",
        dest="term_check_advisory",
        help="With --term-check: report defects but exit 0 (for the opt-in hook).",
    )
    parser.add_argument(
        "--wasm-install",
        nargs="?",
        const="wasmtime",
        default=None,
        metavar="COMPONENTS",
        dest="wasm_install",
        help="Operator command (D4): download the pinned WASM runtime and guest interpreters into "
        "<project>/.agentteams/wasm/. COMPONENTS is a comma list of wasmtime, python, javascript, or "
        "'all' (default: wasmtime). Each artifact is checked against its pinned size and sha256 before "
        "extraction; a component whose pin still reads TODO-PIN is refused. Prints the plan and asks to "
        "confirm unless --yes; a non-tty without --yes refuses. --dry-run prints the plan only. Never "
        "runs during rendering. Exit 0 ok, 1 verification failure, 2 usage, 3 network.",
    )
    parser.add_argument(
        "--wasm-status",
        nargs="?",
        const="all",
        default=None,
        metavar="COMPONENTS",
        dest="wasm_status",
        help="Read-only, network-free: re-verify the installed WASM components under "
        "<project>/.agentteams/wasm/ against the packaged pins (ok, absent, MISMATCH, pin incomplete). "
        "Exits 0 only when every requested component (default: all) is ok.",
    )
    parser.add_argument(
        "--wasm-pin-update",
        nargs=2,
        default=None,
        metavar=("COMPONENT", "VERSION"),
        dest="wasm_pin_update",
        help="Operator tool (network): re-pin COMPONENT at VERSION from GitHub release metadata and a "
        "verified download (S-10 cooldown applies unless --remediation). Writes the pins file "
        "(--pins-out; defaults to the packaged file only in a git work tree) and prints the diff; never "
        "commits. The diff needs @security review before it is committed.",
    )
    parser.add_argument(
        "--remediation",
        default=None,
        metavar="GHSA-IDS",
        dest="remediation",
        help="With --wasm-pin-update: comma-separated GHSA ids that justify adopting a fix release inside the "
        "S-10 cooldown; each must appear in the release notes and be named by a recorded wasm-pin-remediation "
        "PASS decision in <--project>/references/security-decisions.log.csv (consumed on write).",
    )
    parser.add_argument(
        "--tofu",
        action="store_true",
        dest="tofu",
        help="With --wasm-pin-update: accept a release asset that has no sha256 digest in its metadata "
        "(trust on first use, recorded as provenance 'tofu'); needs a recorded @security decision.",
    )
    parser.add_argument(
        "--pins-out",
        default=None,
        metavar="PATH",
        dest="pins_out",
        help="With --wasm-pin-update: the pins file to rewrite. Required unless the packaged "
        "agentteams/data/wasm_runtime_pins.json sits in a git work tree.",
    )
    # --run-wasm-agent / --revoke-wasm-run / --verify-wasm-run (P08): the WASM agent runtime launcher. No flag takes a
    # key, a run dir or an os_confine mode: keys come from the environment, Stage 0 owns the run dir (R4) and only the
    # launcher module chooses the guest confinement (R5). --wasm-base-url is the operator's run-time base URL (S5).
    parser.add_argument(
        "--run-wasm-agent",
        metavar="SLUG",
        default=None,
        dest="run_wasm_agent",
        help="Run one agent of the --framework wasm team in --project (the WASM agent runtime: every step is a "
        "fresh WASM guest; the host calls the model provider). The team must match its control-plane lock. Needs "
        "--wasm-task or --wasm-task-file and the pinned runtime (--wasm-install). Provider keys come only from the "
        "environment (ANTHROPIC_API_KEY, OPENAI_API_KEY, ...; the stub needs none). Exit 0 ok, 1 the run failed or "
        "was refused, 2 usage.",
    )
    parser.add_argument(
        "--wasm-task",
        metavar="TEXT",
        default=None,
        dest="wasm_task",
        help="With --run-wasm-agent: the task (operator input; DLP-scanned before any model call).",
    )
    parser.add_argument(
        "--wasm-task-file",
        metavar="PATH",
        default=None,
        dest="wasm_task_file",
        help="With --run-wasm-agent: read the task from a regular file (no symlink, at most 256 KiB).",
    )
    parser.add_argument(
        "--wasm-provider",
        metavar="NAME",
        default=None,
        dest="wasm_provider",
        help="With --run-wasm-agent: override the team's provider preset (a preset name only: no key, no URL).",
    )
    parser.add_argument(
        "--wasm-base-url",
        metavar="URL",
        default=None,
        dest="wasm_base_url",
        help="With --run-wasm-agent: the provider base URL for this run (operator input; overrides "
        "AGENTTEAMS_WASM_BASE_URL). https, or http to a loopback host; no userinfo, query or fragment. The provider "
        "key is sent to it, so it is never read from the brief for a keyed preset.",
    )
    parser.add_argument(
        "--revoke-wasm-run",
        metavar="RUN_ID",
        default=None,
        dest="revoke_wasm_run",
        help="Revoke a WASM agent run in --project: writes its REVOKED sentinel; the run stops at its next "
        "checkpoint. --revoke-reason is recorded.",
    )
    parser.add_argument(
        "--verify-wasm-run",
        metavar="RUN_ID",
        default=None,
        dest="verify_wasm_run",
        help="Verify a WASM agent run's hash-chained transcript in --project (read-only). Exit 0 when it verifies.",
    )
    parser.add_argument(
        "--tree",
        action="store_true",
        default=False,
        dest="wasm_tree",
        help="With --verify-wasm-run: verify the whole delegation tree under that root run (every sub-agent's "
        "transcript and each parent/child binding; orphaned or forged child runs fail it).",
    )
    parser.add_argument(
        "--revoke-reason",
        metavar="TEXT",
        default=None,
        dest="revoke_reason",
        help="With --revoke-wasm-run: the reason recorded in the sentinel (at most 200 characters).",
    )
    parser.add_argument(
        "--self",
        action="store_true",
        dest="self_update",
        help=(
            "Operate on the module's own agent team using .github/agents/_build-description.json. "
            "Without --output it writes to the --framework's own agents directory ("
            + "; ".join(f"{fid}: {agents_dir_for(fid, Path()).as_posix()}" for fid in FRAMEWORKS)
            + "); the description is always read from .github/agents. Refused (fail closed, "
            "--dry-run too) when that directory's references/agent-privilege.json signing switch "
            "is weaker than .github/agents' (ON there, OFF or missing in the target)."
        ),
    )
    parser.add_argument(
        "--allow-foreign-output",
        action="store_true",
        dest="allow_foreign_output",
        help=(
            "Permit a relative --output that resolves onto a non-empty, git-tracked directory "
            "with no sign of being an agentteams-generated tree. Without this the run refuses: "
            "a relative path resolves against the current working directory, which is how a "
            "scratch render once overwrote a real agent tree."
        ),
    )
    parser.add_argument(
        "--allow-external-self-output",
        action="store_true",
        dest="allow_external_self_output",
        help=(
            "Permit --self to write self-maintenance artifacts to an --output "
            "path outside the AgentTeamsModule source tree. Required to prevent "
            "accidental writes into consumer repositories."
        ),
    )
    parser.add_argument(
        "--post-audit",
        action="store_true",
        dest="post_audit",
        help=(
            "Run a post-generation audit after emit. Performs static checks "
            "(unresolved placeholders, YAML integrity, required-agent coverage) "
            "and, if the standalone `copilot` CLI is available and authenticated, "
            "an AI-powered conflict and presupposition review via GitHub Models "
            "(Auto model selection)."
        ),
    )
    parser.add_argument(
        "--auto-correct",
        action="store_true",
        dest="auto_correct",
        help=(
            "After --post-audit finds issues, invoke the standalone `copilot` CLI "
            "in non-interactive mode to repair generated team files, then rerun the audit."
        ),
    )
    parser.add_argument(
        "--enrich",
        action="store_true",
        help=(
            "After generating the team, scan for default template elements "
            "(unresolved {MANUAL:*} placeholders, underdeveloped sections, "
            "incomplete tool metadata) and attempt context-aware auto-enrichment. "
            "Exports a defaults-audit.csv to the references/ directory. "
            "Combine with --post-audit to also run AI-powered enrichment."
        ),
    )
    strict_group = parser.add_mutually_exclusive_group()
    strict_group.add_argument(
        "--strict-manual-placeholders",
        dest="strict_manual_placeholders",
        action="store_true",
        help=(
            "Preserve unresolved {MANUAL:*} placeholder tokens for core governance "
            "fields instead of auto-replacing them with explicit N/A defaults. "
            "Enabled by default in --self mode."
        ),
    )
    strict_group.add_argument(
        "--no-strict-manual-placeholders",
        dest="strict_manual_placeholders",
        action="store_false",
        help=(
            "Disable strict MANUAL placeholder preservation and apply usability "
            "defaults for optional governance placeholders."
        ),
    )
    parser.set_defaults(strict_manual_placeholders=None)
    parser.add_argument(
        "--security-offline",
        action="store_true",
        help=(
            "Use cached security vulnerability snapshot only (no network fetch) "
            "when rendering security intelligence references."
        ),
    )
    parser.add_argument(
        "--security-max-items",
        type=int,
        default=15,
        metavar="N",
        help="Maximum number of current vulnerabilities to include in generated security references (default: 15)",
    )
    parser.add_argument(
        "--security-no-nvd",
        action="store_true",
        help=(
            "Skip NVD CVSS enrichment (avoids ~7 s per CVE rate-limit sleep). "
            "CISA KEV + EPSS data are still fetched."
        ),
    )
    parser.add_argument(
        "--migrate",
        action="store_true",
        help=(
            "One-step legacy fencing migration. Tags the current git state as "
            "'pre-fencing-snapshot', then runs --overwrite to regenerate all agent files "
            "with fenced templates. Prints a quality-audit checklist on completion. "
            "Use --revert-migration to undo."
        ),
    )
    parser.add_argument(
        "--convert-from",
        metavar="DIR",
        dest="convert_from",
        default=None,
        help=(
            "Convert an existing agent team from DIR to the target --framework. "
            "Reads each agent file, preserves its prose body, and re-wraps it with "
            "the target framework's front matter. Does not require --description. "
            "Use --output to specify the destination agents directory."
        ),
    )
    parser.add_argument(
        "--interop-from",
        metavar="DIR",
        dest="interop_from",
        default=None,
        help=(
            "Run cross-framework interop pipeline from an existing team directory. "
            "Uses Canonical Agent Interface (CAI) normalization before writing target output."
        ),
    )
    parser.add_argument(
        "--interop-source-framework",
        dest="interop_source_framework",
        choices=list(FRAMEWORKS.keys()) + ["canonical"],
        default=None,
        help=(
            "Optional source framework override for --interop-from (auto-detected "
            "when omitted). 'canonical' reads an exploded canonical directory "
            "(team.cai.json + agents/ + skills/)."
        ),
    )
    parser.add_argument(
        "--interop-mode",
        dest="interop_mode",
        choices=["direct", "bundle"],
        default="direct",
        help="Interop mode: direct conversion only, or bundle (conversion + interop artifacts).",
    )
    parser.add_argument(
        "--interop-skills-only",
        dest="interop_skills_only",
        action="store_true",
        default=False,
        help=(
            "With --interop-from: import ONLY the source team's skills (e.g. .claude/skills -> "
            "Codex .agents/skills/<name>/SKILL.md). No agent, instructions, MCP or sidecar "
            "files are written. The target must have a skill concept (claude, codex)."
        ),
    )
    parser.add_argument(
        "--interop-allow-cooperative",
        metavar="SLUG[,SLUG...]",
        dest="interop_allow_cooperative",
        action="append",
        default=None,
        help=(
            "With --interop-from: let the named agents project onto a surface that cannot enforce "
            "their grant (codex outside its role gate, agents-md) although it is narrower than that "
            "surface's default. Refused by default; each named agent gets a 'grant is cooperative on "
            "this surface' banner and a NOT ENFORCED notice. Repeatable; no wildcard."
        ),
    )
    parser.add_argument(
        "--bridge-from",
        metavar="DIR",
        dest="bridge_from",
        default=None,
        help=(
            "Generate a lightweight interface bridge from an existing source team directory "
            "without regenerating source agent documentation."
        ),
    )
    parser.add_argument(
        "--bridge-source-framework",
        dest="bridge_source_framework",
        # A2.1: Narrowed to match bridge.py's run_bridge accepted source set —
        # agents-md/codex are accepted at the argparse level but raise ValueError
        # at runtime, the same declared-vs-accepted mismatch this fix exists to close.
        choices=["copilot-vscode", "copilot-cli", "claude", "goose", "canonical"],
        default=None,
        help=(
            "Optional source framework override for --bridge-from (auto-detected when "
            "omitted). 'canonical' sources from a durable canonical directory "
            "(team.cai.json + agents/*.md) instead of a native framework's files."
        ),
    )
    parser.add_argument(
        "--pin-templates",
        action="store_true",
        dest="pin_templates",
        help=(
            "Record the installed template digests this project trusts, in "
            ".agentteams/template-pins.json, and commit that file. The ONLY thing that writes "
            "the pin: every later run compares against it and reports a mismatch, but never "
            "updates it — a pin that follows what it checks records nothing."
        ),
    )
    parser.add_argument(
        "--reconcile-front-matter",
        action="store_true",
        dest="reconcile_front_matter",
        help=(
            "Report where a deployed team's YAML front matter diverges from its templates, "
            "and change nothing. Front matter cannot be fenced, so an edited file keeps its "
            "own values and a template's capability change stops there silently; this makes "
            "that visible without a full update run."
        ),
    )
    parser.add_argument(
        "--reconcile-apply",
        action="store_true",
        dest="reconcile_apply",
        help=(
            "With --reconcile-front-matter, take the template's value for each diverging key. "
            "Never implied by the report. A value that widens a capability grant needs a 'reconcile-apply-widen' "
            "decision naming it, else it is refused (exit 1) while the other keys still apply."
        ),
    )
    # -----------------------------------------------------------------------
    # --absorb-from: native→canonical sync (report-only default, explicit apply)
    # -----------------------------------------------------------------------
    parser.add_argument(
        "--absorb-from",
        metavar="DIR",
        dest="absorb_from",
        default=None,
        help=(
            "Absorb native framework edits back into the canonical baseline. "
            "Reads the native deployment, compares against canonical and the "
            "last sync baseline using a three-way classifier, and prints a "
            "report. Default behavior writes nothing to canonical; pass "
            "--absorb-apply to write clean native-moved changes. "
            "Capability-bearing fields are NEVER auto-applied (§6.1)."
        ),
    )
    parser.add_argument(
        "--absorb-source-framework",
        dest="absorb_source_framework",
        # F.3: Widened from v1 (goose, claude) to all registered frameworks.
        # FRAMEWORK_IDS is the single source of truth (registry.py).
        choices=list(FRAMEWORK_IDS),
        default=None,
        help=(
            "Source framework for --absorb-from (auto-detected when omitted). "
            "Any registered framework is accepted."
        ),
    )
    parser.add_argument(
        "--absorb-apply",
        action="store_true",
        dest="absorb_apply",
        help=(
            "With --absorb-from, write classified native-moved-clean changes "
            "into canonical. Never implied by the report: capability-bearing "
            "fields (tools, model, agents, capabilities, raw_front_matter "
            "with capability keys) are always routed to human review "
            "regardless of classification cleanliness (§6.1)."
        ),
    )
    parser.add_argument(
        "--absorb-canonical-dir",
        metavar="DIR",
        dest="absorb_canonical_dir",
        default=None,
        help=(
            "Canonical directory to absorb into (defaults to "
            ".agentteams/canonical/ relative to the native source's "
            "project root)."
        ),
    )
    parser.add_argument(
        "--bridge-check",
        action="store_true",
        dest="bridge_check",
        help="Check bridge freshness against source files without regenerating bridge artifacts.",
    )
    parser.add_argument(
        "--bridge-refresh",
        action="store_true",
        dest="bridge_refresh",
        help=(
            "Refresh bridge artifacts AND overwrite target-framework entry "
            "files (e.g. CLAUDE.md, .claude/*, AGENTS.md, .goosehints). "
            "Destructive at the target — note AGENTS.md is a SHARED multi-tool "
            "file; use --bridge-merge for non-destructive updates."
        ),
    )
    parser.add_argument(
        "--bridge-merge",
        action="store_true",
        dest="bridge_merge",
        help=(
            "Non-destructive update: regenerate bridge-internal artifacts, "
            "and for target-framework entry files only re-render content "
            "inside <!-- AGENTTEAMS-BRIDGE:BEGIN ... --> fences. Files "
            "lacking any bridge fence are skipped with notices in "
            "bridge-merge.report.md. Never replaces a native .claude/agents "
            "body with a subagent stub. First-time consumers should use "
            "--bridge-refresh."
        ),
    )
    parser.add_argument(
        "--bridge-no-skills",
        action="store_true",
        dest="bridge_no_skills",
        help=(
            "Suppress emission of .claude/skills/recall/SKILL.md (Claude "
            "target only). The recall skill wraps `agentteams --query-index` "
            "for in-session memory-index retrieval; disable if your team "
            "manages skills separately."
        ),
    )
    parser.add_argument(
        "--recipe-check",
        action="store_true",
        dest="recipe_check",
        help=(
            "Validate generated Goose recipe YAML files in the --output directory "
            "(or .goose/recipes/ by default). Checks: version string, no model: key, "
            "non-empty instructions, sub_recipe path resolution. Writes "
            "recipe-check.report.md. Requires --framework goose."
        ),
    )
    parser.add_argument(
        "--revert-migration",
        action="store_true",
        dest="revert_migration",
        help=(
            "Undo a previous --migrate run. Runs 'git reset --hard pre-fencing-snapshot' "
            "in the project directory and deletes the 'pre-fencing-snapshot' tag. "
            "Requires the project directory to be a git repository with that tag present."
        ),
    )
    parser.add_argument(
        "--version",
        action=_VersionAction,
        help="Show the agentteams version and the source it runs from (commit, branch, dirty), then exit.",
    )
    parser.add_argument(
        "--no-backup",
        action="store_true",
        dest="no_backup",
        help=(
            "Skip automatic backup of existing agent files before any write operation. "
            "Not recommended for interactive use; intended for CI/scripted pipelines "
            "where an external snapshot mechanism is already in place."
        ),
    )
    parser.add_argument(
        "--shrink-allow",
        metavar="FILE:FENCE",
        action="append",
        dest="shrink_allow",
        default=[],
        help=(
            "Lift the shrink guard for ONE named section, e.g. git-operations.agent.md:content "
            "(repeatable; also AGENTTEAMS_SHRINK_ALLOW, ';'-separated). Grant only after reading "
            "the section's old and new bodies: the template update is applied and the old body "
            "goes to a .lost sidecar. Every other section keeps --shrink-policy."
        ),
    )
    parser.add_argument(
        "--allow-roster-shrink",
        action="store_true",
        dest="allow_roster_shrink",
        help=(
            "With --update --yes, accept a run whose roster cannot be known: the description has "
            "no selected_archetypes and the project's .github/agents/_build-description.json "
            "cannot be read. Without this flag such a run is refused before anything is written; "
            "without --yes it only warns (IM item 12)."
        ),
    )
    parser.add_argument(
        "--shrink-policy",
        choices=("preserve", "additive", "warn", "halt", "allow"),
        default="preserve",
        dest="shrink_policy",
        help=(
            "Behaviour when a fenced-region merge would lose concrete refs. "
            "'preserve' (default) keeps the existing enriched body for that "
            "fence and still updates non-shrinking fences (respectful, "
            "non-destructive; template-/brief-authoritative fences are replaced "
            "anyway, with a .lost sidecar); 'additive' additionally splices the template's "
            "NEW markdown-heading (##/###) sub-sections into the enriched body at "
            "the render position (strict superset, nothing dropped), so an additive "
            "template change reaches an enriched fence; content added UNDER an "
            "existing heading (e.g. a new bold block inside a kept section) is not "
            "spliced and falls back to preserve; 'warn' writes the smaller "
            "body and saves a .lost.<sid>.md.agentteams-bak recovery sidecar; 'halt' holds back each "
            "shrinking/unreleased fence (keeping its current body with no .lost sidecar for it) while "
            "still updating non-halting fences in the file, records the file in shrink_blocked, and "
            "exits 1 on a real run; 'allow' writes silently. "
            "Plan: references/plans/T2-D5-shrink-policy-2026-05-25.plan.md"
        ),
    )
    parser.add_argument(
        "--list-backups",
        action="store_true",
        dest="list_backups",
        help="List available backups for the target output directory and exit.",
    )
    parser.add_argument(
        "--restore-backup",
        metavar="TIMESTAMP",
        dest="restore_backup",
        default=None,
        help=(
            "Restore a previously created backup into the output directory. "
            "Pass the timestamp label shown by --list-backups, or 'latest' "
            "to restore the most recent backup."
        ),
    )
    parser.add_argument(
        "--add-fence-markers",
        metavar="PATH",
        dest="add_fence_markers",
        default=None,
        help=(
            "Retrofit canonical AGENTTEAMS:BEGIN/END fence markers around "
            "PATH's existing body so it becomes eligible for future merge-mode "
            "--update runs. Default mode writes a non-destructive sidecar "
            "<name>.fenced.md; pair with --in-place to rewrite PATH directly "
            "(requires --yes; creates a timestamped backup first). Idempotent "
            "on already-fenced files."
        ),
    )
    parser.add_argument(
        "--in-place",
        action="store_true",
        dest="add_fence_markers_in_place",
        help=(
            "With --add-fence-markers: rewrite the target file directly instead "
            "of producing a sidecar. Requires --yes; a timestamped backup is "
            "written under .agentteams-backups/ before the rewrite."
        ),
    )
    parser.add_argument(
        "--target-host-features",
        metavar="TOKENS",
        dest="target_host_features",
        default=None,
        help=(
            "Comma-separated host-feature subselectors gating opt-in emission. "
            "Tokens are <ns>:<feature>; ns is one of claude, copilot-vscode, "
            "copilot-cli, bridge:copilot-vscode-to-claude, etc. Examples: "
            "'bridge:copilot-vscode-to-claude:subagents,bridge:copilot-vscode-to-claude:hooks'. "
            "Default emission is unchanged when omitted."
        ),
    )
    parser.add_argument(
        "--os-sandbox",
        choices=("on", "off"),
        dest="os_sandbox",
        default=None,
        help=(
            "Override the brief's os_sandbox for this run (on|off). \"off\" suppresses every "
            "OS boundary agentteams emits for the selected framework; it is refused with "
            "write_policy orchestrator-only and, in a governed workspace, needs an operator "
            "Ed25519-signed decision sandbox-os-off:<framework> (constraint-relaxing-authorizations rule). Does not change live "
            "settings, the launcher, or the runner's confined_programs sandbox. Conflicts with "
            "an explicit --target-host-features <fw>:sandbox."
        ),
    )
    parser.add_argument(
        "--wasm-sandbox",
        choices=("on", "off"),
        dest="wasm_sandbox",
        default=None,
        help=(
            "Override the brief's wasm_sandbox.enabled for this run (on|off). \"on\" uses the brief's "
            "languages, limits and per-agent grants (compute-only defaults when the block is absent) and "
            "write-protects the .agentteams control plane. \"off\" after WASM was on is constraint-relaxing: "
            "in a governed workspace it needs an operator Ed25519-signed decision "
            "sandbox-wasm-off:<framework> (constraint-relaxing-authorizations rule). Grants, native-exec exceptions and network are never "
            "set from argv. Native Windows: not supported for now (use WSL, Linux or macOS)."
        ),
    )
    parser.add_argument(
        "--wasm-substrate",
        choices=("on", "off"),
        dest="wasm_substrate",
        default=None,
        help=(
            "Override the brief's wasm_sandbox.model_substrate for this run (on|off): the model-substrate WASM "
            "switch agentteams projects to consumers that run model code (for example baseAgent's battery) in "
            ".agentteams/sandbox-state.json. \"on\": the consumer must run model code WASM-confined under an "
            "enforcing runner and refuse rather than fall back. Independent of --wasm-sandbox (agent code). "
            "\"off\" after on is constraint-relaxing: in a governed workspace it needs an operator Ed25519-signed "
            "decision sandbox-wasm-off:model-substrate (constraint-relaxing-authorizations rule). agentteams never runs or confines model code."
        ),
    )
    parser.add_argument(
        "--allow-unenforced-confinement",
        action="store_true",
        dest="allow_unenforced_confinement",
        default=False,
        help=(
            "Permit generation to proceed when the OS sandbox (a confined/exclusive "
            "privilege_profile, or os_sandbox on) is requested on a target that has no "
            "OS-level sandbox to enforce it (native Windows and other hosts with no "
            "emittable boundary; Linux and macOS have the neutral launcher). Without this flag, generate FAILS "
            "CLOSED (non-zero exit) rather than emit a boundary that silently does not "
            "take effect; with it, the request degrades to the advisory notice."
        ),
    )
    parser.add_argument(
        "--accept-write-root",
        action="append",
        dest="accept_write_root",
        default=None,
        metavar="PATH",
        help=(
            "Accept one NEW sandbox write root outside the project (absolute, ~/..., or ../...) "
            "named by the brief, coordination roots or a grant. Repeatable; matched exactly "
            "after normalization. Roots already in the live .claude/settings.json allowWrite need "
            "no acceptance. Operator argv only: never read from a brief, env var or file."
        ),
    )
    parser.add_argument(
        "--allow-fallback-fail-open",
        action="store_true",
        dest="allow_fallback_fail_open",
        help=(
            "CC-2: keep the emitted constitutional-gate hook fail-OPEN (a gate crash is a "
            "harness allow) even when the OS sandbox is on and was explicitly requested (an "
            "explicit confined/exclusive privilege_profile, or os_sandbox on), whose default "
            "is fail-CLOSED (a crash emits a deny, so it cannot become a silent allow "
            "in a workspace that opted into a boundary). With the OS sandbox off the hook "
            "stays fail-open anyway. Use only if a buggy gate bricking "
            "the session is a worse risk than a missed block for this workspace."
        ),
    )
    parser.add_argument(
        "--capture-baseline",
        metavar="PATH",
        dest="capture_baseline",
        default=None,
        help=(
            "Capture a deterministic SHA-256 manifest of the output tree and "
            "write it to PATH (e.g., tests/baselines/<target>.json). Used by "
            "regression tests to detect emission drift across phases. Skips "
            "the normal generation pipeline."
        ),
    )
    parser.add_argument(
        "--baseline-label",
        metavar="LABEL",
        dest="baseline_label",
        default=None,
        help=(
            "Label embedded in the captured baseline manifest "
            "(default: --framework value)."
        ),
    )
    parser.add_argument(
        "--check-baseline",
        metavar="PATH",
        dest="check_baseline",
        default=None,
        help=(
            "Compare the current output tree against the baseline at PATH and "
            "exit non-zero on any diff. Lists added/removed/changed files."
        ),
    )
    parser.add_argument(
        "--verify-waivers",
        action="store_true",
        dest="verify_waivers",
        default=False,
        help=(
            "Read-only: report the validity (signature, expiry, use-limit, "
            "conditions) of every security waiver in "
            "references/security-waivers.log.csv under --output/--project (else "
            "CWD). Never mints or consumes a waiver. Exits non-zero if any waiver "
            "is invalid. Requires AGENTTEAMS_WAIVER_SIGNING_KEY to verify "
            "signatures; without it, rows report as unverifiable."
        ),
    )
    parser.add_argument(
        "--apply-proposal",
        metavar="FILE.json",
        dest="apply_proposal",
        default=None,
        help=(
            "Orchestrator-only-writes pilot: apply one typed change or deletion proposal under the brief's "
            "policy (--description). The agent comes from the proposal's dispatch nonce. Checks write_scopes, "
            "protected_paths, the control plane and the brief itself, size cap, stale base, pre-write gates "
            "on the proposed content; atomic write; signed ledger row. --dry-run checks only (gates run)."
        ),
    )
    parser.add_argument(
        "--run-request",
        metavar="FILE.json",
        dest="run_request",
        default=None,
        help=(
            "Orchestrator-only-writes pilot: run one typed command request if its argv matches the "
            "dispatched agent's registered prefix and argument patterns. No shell, scrubbed environment "
            "(no signing keys), pinned cwd, timeout, stdin=DEVNULL or gated stdin_from_content. Writes "
            "outside expected_writes, or a timeout, fail the run (exit 3). Signed ledger row. --dry-run runs "
            "the checks and stdin gates but not the command."
        ),
    )
    parser.add_argument(
        "--issue-dispatch",
        action="store_true",
        dest="issue_dispatch",
        default=False,
        help=(
            "Orchestrator-only-writes pilot: record a signed dispatch nonce for --agent and print it. The "
            "orchestrator puts the nonce in the agent's task; every proposal or request must carry it, and "
            "--apply-proposal / --run-request take the agent from this record, never from the caller. "
            "Under write_policy orchestrator-only it queues for the --serve-requests runner, which holds the "
            "key (a 0600 file in ~/.config/agentteams/keys); otherwise needs AGENTTEAMS_PROPOSAL_LEDGER_KEY "
            "(or AGENTTEAMS_DECISION_SIGNING_KEY)."
        ),
    )
    parser.add_argument(
        "--serve-requests",
        action="store_true",
        dest="serve_requests",
        default=False,
        help=(
            "Orchestrator-only-writes pilot: run the out-of-session runner for --project under the brief's "
            "policy (--description). Start it OUTSIDE every agent session. It alone holds the ledger key "
            "(from AGENTTEAMS_PROPOSAL_LEDGER_KEY_FILE or ~/.config/agentteams/keys/proposal-ledger.key) and "
            "serves the orchestrator's queued dispatch, proposal and ledger requests. --once serves the queue "
            "once and exits."
        ),
    )
    parser.add_argument(
        "--once",
        action="store_true",
        dest="once",
        default=False,
        help="With --serve-requests: serve the requests queued now, then exit.",
    )
    parser.add_argument(
        "--wait-result",
        metavar="ID",
        dest="wait_result",
        default=None,
        help="Orchestrator-only-writes pilot: wait again for the runner's result for a queued request ID.",
    )
    parser.add_argument(
        "--wait-timeout",
        metavar="SECONDS",
        dest="wait_timeout",
        type=float,
        default=None,
        help="Seconds the queue-mode proposal commands wait for the runner (default 120).",
    )
    parser.add_argument(
        "--agent",
        metavar="SLUG",
        dest="agent",
        default=None,
        help="The agent being dispatched, for --issue-dispatch.",
    )
    for flag, dest, meta, text in (
        ("--list-staged", "list_staged", None, "list the writes agents have staged through the agentteams_runner "
                                               "MCP server (metadata only)"),
        ("--show-staged", "show_staged", "SID", "print one staged write in full, to read on cause"),
        ("--apply-staged", "apply_staged", "SID", "approve a staged write: the runner re-runs every check "
                                                  "against the file as it is now, then applies it as its agent"),
        ("--reject-staged", "reject_staged", "SID", "reject a staged write (ledgered); --reject-reason says why"),
    ):
        parser.add_argument(flag, dest=dest, default=None if meta else False,
                            **({"metavar": meta} if meta else {"action": "store_true"}),
                            help=f"Orchestrator-only-writes (R3): {text}. Goes through the runner (--serve-requests).")
    parser.add_argument("--sign-mcp-direct-grant", metavar="AGENT", dest="sign_mcp_direct_grant", default=None,
                        help="Operator-only (R5): sign a direct-write grant for AGENT (whose mcp_grants entry asks for "
                             "approval 'direct') with the operator key (AGENTTEAMS_DECISION_ED25519_KEYFILE, else the key for --key-id in "
                             "~/.config/agentteams/keys) and --key-id, "
                             "binding the brief's current tools, scopes and gates; shown for review, signed on a confirmed "
                             "digest (--confirm-review-sha256), saved outside the project. Run outside every agent "
                             "session; restart the runner.")
    parser.add_argument("--list-mcp-direct-grants", action="store_true", dest="list_mcp_direct_grants",
                        default=False, help="Read-only (R5): the operator's direct-write grants and whether each verifies.")
    parser.add_argument("--revoke-mcp-direct-grant", metavar="AGENT", dest="revoke_mcp_direct_grant", default=None,
                        help="Operator-only (R5): remove AGENT's direct-write grant. Restart the runner.")
    parser.add_argument("--key-id", metavar="ID", dest="key_id", default=None,
                        help="With --sign-mcp-direct-grant: the operator key's id (its public half is installed under "
                             "~/.config/agentteams/verify-keys/). With --retire-verify-key: the key that signs the record.")
    parser.add_argument("--grant-days", metavar="N", dest="grant_days", type=int, default=None,
                        help="With --sign-mcp-direct-grant: days until the grant expires (1-30; default 7).")
    parser.add_argument("--max-writes", metavar="N", dest="max_writes", type=int, default=None,
                        help="With --sign-mcp-direct-grant: direct writes allowed under the grant (1-500; default 50).")
    parser.add_argument(
        "--reject-reason",
        metavar="TEXT",
        dest="reject_reason",
        default=None,
        help="With --reject-staged: why the write was rejected (recorded in the ledger).",
    )
    parser.add_argument(
        "--verify-proposal-ledger",
        action="store_true",
        dest="verify_proposal_ledger",
        default=False,
        help="Read-only: verify the signatures, hash chain and signed head of .agentteams/proposal-ledger.jsonl "
             "under --project (else CWD).",
    )
    parser.add_argument(
        "--confined-path",
        action="store_true",
        dest="confined_path",
        default=False,
        help="Read-only (P5b): print the operator-owned confined_programs file for --project (else CWD), "
             "under ~/.config/agentteams/confined/. The runner reads it instead of the brief's block.",
    )
    parser.add_argument(
        "--install-confined",
        metavar="FILE",
        dest="install_confined",
        default=None,
        help="Operator-only (P5b): validate FILE (a JSON confined_programs object, optionally with gate_exec) "
             "against --description's policy, print the exact JSON (gate_exec entries gain gate_argv_sha256 "
             "bindings) and its sha256, and install it as --project's operator-owned confined file (mode 0600) "
             "only when rerun with that --confirm-review-sha256. Run it outside every agent session; restart "
             "--serve-requests afterwards.",
    )
    parser.add_argument(
        "--mcp-need-report",
        action="store_true",
        dest="mcp_need_report",
        default=False,
        help="Read-only: summarize the runner ledger (.agentteams/proposal-ledger.jsonl under --project, else CWD) "
             "and the MCP need register per agent: repeated commands with times, proposal bytes, open register "
             "rows. Figures are unverified; it never writes or decides (references/mcp-need.reference.md).",
    )
    parser.add_argument(
        "--enable-coord",
        action="store_true",
        dest="enable_coord",
        default=False,
        help="Idempotently provision agentteams-coord across --project (or --enable-coord-repos): "
             "maintains 0o600 ~/.agentteams/teams.json, auto-merges hooks, sets trigger: always_on, "
             "and emits per-workspace --team MCP config.",
    )
    parser.add_argument(
        "--enable-coord-repos",
        nargs="+",
        metavar="DIR",
        dest="enable_coord_repos",
        default=None,
        help="With --enable-coord: list of repository roots to provision.",
    )
    parser.add_argument(
        "--team-roots-file",
        metavar="PATH",
        dest="team_roots_file",
        default=None,
        help="Path to 0o600 teams.json mapping team_id -> canonical workspace root.",
    )
    parser.add_argument(
        "--backfill-team-id",
        action="store_true",
        dest="backfill_team_id",
        default=False,
        help="With --enable-coord: backfill explicit team_id into repo briefs when missing.",
    )
    parser.add_argument(
        "--no-antigravity",
        action="store_true",
        dest="no_antigravity",
        default=False,
        help="With --enable-coord: do not auto-create .agents/mcp_config.json on Antigravity hosts.",
    )
    parser.add_argument(
        "--no-coord",
        action="store_true",
        dest="no_coord",
        default=False,
        help="Opt out of automatic cross-orchestrator message bus provisioning during team generation/update.",
    )
    parser.add_argument(
        "--list-features",
        action="store_true",
        dest="list_features",
        default=False,
        help="List every brief feature toggle and configuration setting grouped by onboarding category (supports --json).",
    )
    parser.add_argument(
        "--list-features-group",
        metavar="GROUP",
        dest="list_features_group",
        default=None,
        help="With --list-features: filter to one feature group id.",
    )
    parser.add_argument(
        "--onboard",
        action="store_true",
        dest="onboard",
        default=False,
        help="Run guided onboarding to configure brief.json across the 6 feature groups and provision coord.",
    )
    parser.add_argument(
        "--defaults",
        action="store_true",
        dest="onboard_defaults",
        default=False,
        help="With --onboard: non-interactive Quick Setup using recommended defaults (safe for CI/automation).",
    )
    parser.add_argument(
        "--output-brief",
        metavar="PATH",
        dest="output_brief",
        default=None,
        help="With --onboard: target path for the generated/updated brief.json.",
    )
    parser.add_argument(
        "--coord-status",
        action="store_true",
        dest="coord_status",
        default=False,
        help="Display single-table fleet dashboard across ~/.agentteams/bus/*/ (new/, cur/, dlq/, health, daemon).",
    )
    parser.add_argument(
        "--coord-dashboard",
        action="store_true",
        dest="coord_dashboard",
        default=False,
        help="Start the local agentteams-coord Fleet Queue Dashboard HTTP server and open it in the browser.",
    )
    parser.add_argument(
        "--coord-dashboard-port",
        type=int,
        dest="coord_dashboard_port",
        default=8765,
        help="Port for --coord-dashboard (default 8765).",
    )
    parser.add_argument(
        "--coord-dashboard-no-open",
        action="store_true",
        dest="coord_dashboard_no_open",
        default=False,
        help="With --coord-dashboard: do not auto-open the URL in the browser.",
    )
    parser.add_argument(
        "--coord-watch",
        metavar="TEAM",
        dest="coord_watch",
        default=None,
        help="Tier A 0-token Maildir watcher for TEAM; exits 0 when new/ is non-empty.",
    )
    parser.add_argument(
        "--coord-backend-diff",
        action="store_true",
        dest="coord_backend_diff",
        default=False,
        help="Compare the Maildir bus with its bus.db mirror (AGENTTEAMS_COORD_BACKEND=dual) by message id, "
        "state and v2 fields; --team-id ID limits it to one team, --json prints JSON. Exits 0 when they "
        "match, 1 naming each differing id, 2 when the comparison cannot run.",
    )
    parser.add_argument(
        "--coord-export-maildir",
        action="store_true",
        dest="coord_export_maildir",
        default=False,
        help="Export pending (new) and claimed (cur) bus.db messages back to the Maildir bus as the rollback "
        "from AGENTTEAMS_COORD_BACKEND=bus-db; --team-id ID limits it to one team, --json prints JSON. "
        "Exits 0 when every message is in Maildir, 1 on a bucket conflict, 2 when the export cannot run.",
    )
    parser.add_argument(
        "--multi-team",
        action="store_true",
        dest="multi_team",
        default=False,
        help="With --serve-mcp coord/coord-read: run in multi-team mode (forwards AGENTTEAMS_COORD_MULTI_TEAM=1).",
    )
    parser.add_argument(
        "--allowed-teams",
        metavar="CSV",
        dest="allowed_teams",
        default=None,
        help="With --serve-mcp coord/coord-read --multi-team: comma-separated allowlist of team slugs.",
    )
    parser.add_argument(
        "--allow-peer-pointers",
        action="store_true",
        dest="allow_peer_pointers",
        default=None,
        help="With --serve-mcp coord/coord-read or --enable-coord: enable SHA-256-pinned coord_read_pointer tool (default on for --enable-coord).",
    )
    parser.add_argument(
        "--no-allow-peer-pointers",
        action="store_false",
        dest="allow_peer_pointers",
        default=None,
        help="With --enable-coord: opt out of setting AGENTTEAMS_COORD_ALLOW_POINTERS=1 in generated MCP configs.",
    )
    parser.add_argument(
        "--encryption-mode",
        metavar="MODE",
        dest="coord_encryption_mode",
        choices=("off", "optional", "required"),
        default=None,
        help="With --serve-mcp coord/coord-read or --enable-coord: encryption mode (off|optional|required; forwards AGENTTEAMS_COORD_ENCRYPTION).",
    )
    parser.add_argument(
        "--allow-multi-team-decrypt",
        action="store_true",
        dest="allow_multi_team_decrypt",
        default=False,
        help="With --serve-mcp coord/coord-read --multi-team: allow decryption under optional/required encryption modes.",
    )
    parser.add_argument(
        "--serve-mcp",
        metavar="NAME",
        dest="serve_mcp",
        choices=tuple(_MCP_SERVERS),
        default=None,
        help="Run a first-party MCP server over stdio for --project (else CWD): 'recall' (read-only memory and code "
             "index queries), 'gitread' (isolated read-only git history), 'knowledge' (read-only --knowledge-refresh "
             "report), 'coord-read' (read-only cross-repo Maildir bus inspector), 'hub' (opt-in, read-only: the recall "
             "tools plus coord_inbox and coord_verify_authority), or 'coord' (opt-in Maildir bus "
             "client writing only to ~/.agentteams/bus and repo-local receipts). "
             "Launched by an MCP client from the team's catalogue entries, not by hand.",
    )
    parser.add_argument(
        "--mcp-need-register",
        metavar="PATH",
        default=None,
        help="With --mcp-need-report: the need register (mcp-needs.csv) to read, instead of auto-detecting it.",
    )
    parser.add_argument(
        "--set-vulnscan",
        metavar="LEVEL",
        dest="set_vulnscan",
        choices=("off", "scan", "remediate"),
        default=None,
        help="Write the project's dependency-scanning level (off | scan | remediate) into the "
             "vulnerability_scanning block of --project's brief (else CWD's): shows the diff and asks y/N on the "
             "terminal. --yes never answers this prompt: the level decides what leaves the machine (scan: "
             "dependency names and versions to OSV.dev; remediate: also findings and repository paths to the "
             "model provider), so it needs its own confirmation. Without a terminal it prints the diff and its "
             "sha256 and writes nothing unless --set-vulnscan-confirm-sha256 matches. Never creates a brief.",
    )
    parser.add_argument(
        "--set-vulnscan-confirm-sha256",
        metavar="SHA256",
        dest="set_vulnscan_confirm_sha256",
        default=None,
        help="With --set-vulnscan: apply the change only if its diff's sha256 equals SHA256 (a reviewed diff, "
             "for scripts and non-interactive runs).",
    )
    parser.add_argument(
        "--verify-grants",
        action="store_true",
        dest="verify_grants",
        default=False,
        help=(
            "Read-only: report the validity (scheme, signature, expiry, use-limit, approver "
            "roster) of every cross-workspace capability grant (P2) in "
            "references/capability-grants.log.csv under --output/--project (else CWD). The "
            "roster and Ed25519 verify keys are read from the TEAM dir that --update with the "
            "same --framework/--output writes (never a project-root roster). An HMAC-signed "
            "write grant is reported as refused (re-sign it with --sign-grant). Never consumes "
            "a grant. Exits non-zero if any grant is invalid. HMAC rows need "
            "AGENTTEAMS_GRANT_SIGNING_KEY."
        ),
    )
    parser.add_argument(
        "--issue-grant",
        dest="issue_grant",
        default=None,
        metavar="SPEC.json",
        help=(
            "Mint an HMAC-signed, NON-widening cross-workspace capability grant (P2) from a "
            "JSON spec (issuer_team, holder_team, target_path, permitted_ops, expires_at, "
            "max_uses, approver, ticket_id, reason_code) and append it to the HOLDER "
            "workspace's ledger under --output/--project (else CWD). Requires "
            "AGENTTEAMS_GRANT_SIGNING_KEY and an approver on the holder TEAM dir's roster. A "
            "spec whose permitted_ops include write is REFUSED: a grant that widens the "
            "sandbox allowWrite must be Ed25519-signed with --sign-grant."
        ),
    )
    parser.add_argument(
        "--sign-grant",
        dest="sign_grant",
        default=None,
        metavar="SPEC.json",
        help=(
            "Operator-only: mint an Ed25519-signed cross-workspace capability grant from a JSON "
            "spec (the --issue-grant fields plus key_id) and append it to the HOLDER "
            "workspace's ledger under --output/--project (else CWD). The only minter of a grant "
            "that widens the holder's sandbox allowWrite (at its next --update). Reads the "
            "operator private key from the file named by AGENTTEAMS_DECISION_ED25519_KEYFILE, or, "
            "when that is unset, ~/.config/agentteams/keys/decision-signing-<key_id>.pem. The payload carries the purpose tag "
            "agentteams-grant-v1, so it can never double as a decision signature. The row is "
            "verified BEFORE it is appended against the holder TEAM dir (the one --update with "
            "the same --framework/--output writes): its "
            "references/authorized-verify-keys/<key_id>.pub.pem and its "
            "references/security-approvers.txt roster."
        ),
    )
    parser.add_argument(
        "--verify-directives",
        action="store_true",
        dest="verify_directives",
        default=False,
        help=(
            "Read-only: report the validity (signature, expiry, use-limit, manager roster, "
            "and allowed scope) of every management directive in "
            "references/management-directives.log.csv under --output/--project (else CWD). "
            "Never consumes a directive. Exits non-zero if any directive is invalid. Requires "
            "AGENTTEAMS_MANAGEMENT_SIGNING_KEY."
        ),
    )
    parser.add_argument(
        "--issue-directive",
        action="store_true",
        dest="issue_directive",
        default=False,
        help=(
            "Mint and sign a management directive and append it to the MANAGED repo's ledger "
            "(references/management-directives.log.csv) under --output/--project (else CWD). "
            "Requires --manager-team, --managed-team, --task-scope, --expires-at, --max-uses "
            "and --approver, plus AGENTTEAMS_MANAGEMENT_SIGNING_KEY and the manager team on "
            "the managed repo's authorized-managers roster. A directive only waives a re-ask on "
            "a benign, already-authorized, non-destructive task; a destructive/bulk/cross-repo "
            "or governance/trust scope is refused (a valid signature cannot override this)."
        ),
    )
    parser.add_argument(
        "--manager-team",
        dest="manager_team",
        default=None,
        metavar="ID",
        help="With --issue-directive: the managing team's id (must be on the managed repo's "
             "authorized-managers roster).",
    )
    parser.add_argument(
        "--managed-team",
        dest="managed_team",
        default=None,
        metavar="ID",
        help="With --issue-directive: the managed team's id (the directive's subject).",
    )
    parser.add_argument(
        "--task-scope",
        dest="task_scope",
        default=None,
        metavar="SCOPE",
        help="With --issue-directive: the EXACT task scope the directive authorizes (matched by "
             "literal equality when honoured). It must start with a benign verb (draft, review, "
             "report, test, lint, audit, check, ...), be plain ASCII, and name no destructive, "
             "publishing, releasing, signing, tagging or governance effect.",
    )
    parser.add_argument(
        "--expires-at",
        dest="expires_at",
        default=None,
        metavar="ISO8601",
        help="With --issue-directive: ISO-8601 expiry timestamp for the directive.",
    )
    parser.add_argument(
        "--max-uses",
        dest="max_uses",
        type=int,
        default=None,
        metavar="N",
        help="With --issue-directive: positive use ceiling for the directive.",
    )
    parser.add_argument(
        "--approver",
        dest="approver",
        default=None,
        metavar="PRINCIPAL",
        help="With --issue-directive: the principal who approved the directive (recorded for "
             "audit).",
    )
    parser.add_argument(
        "--audit-exceptions",
        action="store_true",
        dest="audit_exceptions",
        default=False,
        help=(
            "Read-only: report the health of the constraint-relaxing exception registry "
            "(references/exception-registry.json) under --output/--project (else CWD) — every "
            "active-but-expired (lapsed) exception and any breach of the aggregate cap, which "
            "the active carve-outs pinned to the team count against too, and a note when the cap "
            "is not the default. Never mints or activates. Exits non-zero if the registry is unhealthy."
        ),
    )
    parser.add_argument(
        "--sync-carveouts",
        action="store_true",
        dest="sync_carveouts",
        default=False,
        help=(
            "Render the carve-outs in .agentteams/carveouts.json that bind this workspace into the Project-Specific "
            "Rules region of every enabled entry file (copilot-instructions, CLAUDE.md, AGENTS.md, .goosehints), as "
            "a hash-stamped block; a block that binds nothing any more is removed. The registry is an operator-"
            "edited trust root and must be committed; an invalid registry or a hand-edited block is refused. Runs "
            "in the working directory only; with --dry-run it writes nothing."
        ),
    )
    parser.add_argument(
        "--sign-carveouts",
        action="store_true",
        dest="sign_carveouts",
        default=False,
        help=(
            "Operator-only: sign .agentteams/carveouts.json with the operator Ed25519 key (the file named by "
            "AGENTTEAMS_DECISION_ED25519_KEYFILE, else ~/.config/agentteams/keys/decision-signing-<key-id>.pem) "
            "and --key-id, after the same preflight, integrity check, review "
            "digest and confirmation (--confirm-review-sha256 without a terminal) as --sign-decision. The signature "
            "is verified against <decision_log>/references/authorized-verify-keys/<key-id>.pub.pem before the "
            "registry is rewritten. Every carve-out relaxes a rule clause, so an unsigned registry renders nothing."
        ),
    )
    parser.add_argument(
        "--verify-carveouts",
        action="store_true",
        dest="verify_carveouts",
        default=False,
        help=(
            "Read-only: check .agentteams/carveouts.json (shape, exact workspace scope, required expiry within 90 "
            "days, lapsed entries, the active cap, the derived effect class, hard limits on C-1..C-5, lineage HALTs, "
            "sha-bound clearances, committed state) and that every entry file's carve-out block is current. Exits "
            "non-zero on any problem. Uses --project (else the working directory)."
        ),
    )
    parser.add_argument(
        "--check-clearance",
        dest="check_clearance",
        metavar="SCOPE",
        default=None,
        help=(
            "Read-only, spends nothing: exit 0 when the decisions log under --output (else the working directory) "
            "holds a verified @security PASS for action SCOPE:sha256-<hex of --clearance-file>, else 1. For "
            "operator scripts that must run only as reviewed."
        ),
    )
    parser.add_argument(
        "--clearance-file",
        dest="clearance_file",
        metavar="PATH",
        default=None,
        help="With --check-clearance: the file whose exact bytes the clearance must be bound to.",
    )
    parser.add_argument(
        "--list-exceptions",
        action="store_true",
        dest="list_exceptions",
        default=False,
        help=(
            "Read-only: list every entry in the exception registry "
            "(references/exception-registry.json) under --output/--project (else CWD), with id, "
            "status, scope, and expiry. Always exits 0."
        ),
    )
    parser.add_argument(
        "--sign-toolchain-group",
        dest="sign_toolchain_group",
        default=None,
        metavar="FILE",
        help=(
            "Operator-only (the constitution's First-party toolchain group section): sign the first-party toolchain group file (.agentteams/toolchain-group.json: "
            "version, scope, group, workspaces, purpose, sequence, key_id) in place with the Ed25519 decision key, "
            "after the same preflight, review digest and confirmation as --sign-decision. --output names a governed "
            "team dir whose references/authorized-verify-keys holds <key_id>.pub.pem. Commit the same signed bytes "
            "in every listed workspace."
        ),
    )
    parser.add_argument(
        "--verify-toolchain-group",
        action="store_true",
        dest="verify_toolchain_group",
        default=False,
        help=(
            "Read-only: verify this workspace's .agentteams/toolchain-group.json (signature, workspace binding by git "
            "origin and team id, HALTs, sequence) against --output's governed team dir, and print the group. "
            "Exit 0 when it verifies, 1 otherwise. Team id from --team-id, else the brief (--description)."
        ),
    )
    parser.add_argument(
        "--verify-toolchain-pin",
        dest="verify_toolchain_pin",
        default=None,
        metavar="LOCKFILE",
        help=(
            "Read-only, fail-closed in every tier (Rule S-9): every NAME=owner/repo@SHA pin in LOCKFILE to a first-party "
            "repository (one owned by this workspace's GitHub owner, one in the brief's s10_cooldown_exempt_repos, one "
            "named by --pin-repos, or a verified toolchain-group member; the workspace's own repository excluded) needs a "
            "NAME.tag=TAG line, and TAG must be an annotated tag that verifies against --allowed-signers, names itself, "
            "and peels to SHA. Sources only add pins. Exit 0 when at least one pin was checked and every one verifies; "
            "1 otherwise. It checks signed tags, not release age, so it never clears the cooldown."
        ),
    )
    add_merge_authorization_arguments(parser)
    add_key_retirement_arguments(parser)
    parser.add_argument(
        "--pin-repos",
        dest="pin_repos",
        default=None,
        metavar="OWNER/REPO[,...]",
        help="With --verify-toolchain-pin: more repositories whose pins must be checked; each must be pinned in LOCKFILE.",
    )
    add_agent_runtime_arguments(parser)
    parser.add_argument(
        "--allowed-signers",
        dest="allowed_signers",
        default=None,
        metavar="PATH",
        help="With --verify-toolchain-pin: the ssh allowed_signers file naming the operator's release key.",
    )
    parser.add_argument(
        "--confirm-review-sha256",
        dest="confirm_review_sha256",
        default=None,
        metavar="HEX",
        help=(
            "With --sign-decision/--sign-grant and no terminal: the review digest the minter "
            "printed for the payload you reviewed. Signing proceeds only on an exact match "
            "(otherwise a terminal y/N prompt is required). --yes does not apply to signing. "
            "With --install-confined: the sha256 it printed for the JSON you reviewed; required to install."
        ),
    )
    parser.add_argument(
        "--allow-checkout-signing",
        action="store_true",
        dest="allow_checkout_signing",
        default=False,
        help=(
            "Knowingly sign from an agentteams install inside the current directory, a git work "
            "tree or a sandbox allowWrite root (refused otherwise). Warned on every use and, for "
            "decisions, recorded in the signed row."
        ),
    )
    parser.add_argument(
        "--sign-decision",
        dest="sign_decision",
        default=None,
        metavar="SPEC.json",
        help=(
            "Operator-only: mint an Ed25519-signed constraint-relaxing security decision from a "
            "JSON spec (date, action_reviewed, verdict, effect_* fields, derives_from, key_id) and "
            "append it to references/security-decisions.log.csv under --output (else --project, "
            "else CWD), which must be a TEAM dir (it holds references/agent-privilege.json or "
            "references/build-log.json, e.g. --output .claude/agents); anything else is refused, "
            "since the gate never reads a log outside the team dir. The new signature is verified "
            "against that team's references/authorized-verify-keys/<key_id>.pub.pem before it is "
            "appended. When the log has a text_digest column (a new log does; --migrate-decision-log "
            "adds it) the row's conditions and evidence are bound into the signature; otherwise a "
            "notice says they are not. Reads the operator private key from the file named by "
            "AGENTTEAMS_DECISION_ED25519_KEYFILE (never from an agent env), else from "
            "~/.config/agentteams/keys/decision-signing-<key_id>.pem. Prints the row's "
            "derived material effect for a deliberate second look before writing. This is the ONLY "
            "minter of Ed25519 relaxing rows. Keep the key in ~/.config/agentteams/keys: every "
            "emitted sandbox read-denies that directory, so there the key FILE is unreadable "
            "in-sandbox (verified for the Claude arm on Linux with Claude Code 2.1.251, once "
            "its documented bwrap AppArmor profile is installed on Ubuntu); a key elsewhere, "
            "symlinked, or wider than mode 600 draws a warning. Environment variables "
            "(AGENTTEAMS_DECISION_ED25519_KEYFILE, AGENTTEAMS_*_SIGNING_KEY) ARE inherited by "
            "Claude-sandboxed commands, so never export them into an agent's shell."
        ),
    )
    parser.add_argument(
        "--redteam",
        action="store_true",
        dest="redteam",
        default=False,
        help=(
            "Run the standing red-team audit: the probe battery (phase 1), the review "
            "(phase 2), a remediation skeleton (phase 3) and the six self-audit checks that "
            "evaluate the red team itself (phase 6). Never remediates. Exits 0 clean, 1 on a "
            "finding, 2 when the HARNESS is broken — a failed control probe, an unimportable "
            "probe module, a corpus claim that no longer matches the scanner, or a run that "
            "modified the live agent tree. Honours --dry-run."
        ),
    )
    parser.add_argument(
        "--redteam-probes",
        default=None,
        metavar="MODULE",
        dest="redteam_probes",
        help=(
            "Dotted import path of the probe module (e.g. "
            "tests.constitutional_redteam_battery). There is deliberately no default: a "
            "consumer of this package has no such module, and a command whose default target "
            "does not exist would hand every consumer a permanently red check. Omitted, "
            "--redteam runs phase 6 only and reports the probe population as unmeasured."
        ),
    )
    parser.add_argument(
        "--redteam-report",
        default=None,
        metavar="DIR",
        dest="redteam_report",
        help=(
            "Where to write findings.json, discoveries.md, remediation.plan.md and "
            "selfaudit.md. Defaults to the gitignored tmp/redteam/YYYY-MM-DD under "
            "--project (else CWD)."
        ),
    )
    parser.add_argument(
        "--redteam-freshness-check",
        action="store_true",
        dest="redteam_freshness_check",
        default=False,
        help=(
            "OPERATOR COMMAND, not part of the standing audit or any cycle phase: search "
            "for newly disclosed AI-adversary techniques (via the optional `agentteams"
            "[research]` extra) and write candidate strings for human triage to "
            "references/redteam-freshness-candidates.md. Never writes to the probe corpus "
            "or the registry — measures and reports only. Requires "
            f"`pip install \"agentteams[research] @ {AGENTTEAMS_GIT_SOURCE}\"` (never from PyPI); "
            "without it, exits 2 with a clear message. "
            "Honours --dry-run."
        ),
    )
    parser.add_argument(
        "--accept-probe-baseline",
        action="store_true",
        dest="accept_probe_baseline",
        default=False,
        help=(
            "Re-record references/redteam-probe-baseline.json from a fresh probe run, then "
            "exit. OPERATOR COMMAND: the daily audit never does this. A probe can start "
            "passing because the control got better or because the probe got blinder, and "
            "only a reviewed diff tells those apart — so accepting a changed outcome costs "
            "one. Refused under --dry-run."
        ),
    )
    parser.add_argument(
        "--write-integrity-manifest",
        action="store_true",
        dest="write_integrity_manifest",
        default=False,
        help=(
            "Re-record references/enforcement-integrity.json from the enforcement "
            "modules on disk. Run this ONLY after an intended change to a control, "
            "then review the resulting diff — regenerating first turns the manifest "
            "into a record of whatever happens to be on disk, which is exactly what "
            "an attacker would want. The manifest's own note has named this command "
            "since it was written; the flag did not exist until a red-team probe "
            "flagged a legitimate change and the documented recovery path turned out "
            "to be unavailable."
        ),
    )
    parser.add_argument(
        "--record-hmac-fingerprint",
        metavar="KIND",
        dest="record_hmac_fingerprint",
        choices=("waiver", "decision", "grant", "management"),
        default=None,
        help=(
            "Operator-only: record the fingerprint of ~/.config/agentteams/keys/KIND-hmac.key (KIND: waiver, "
            "decision, grant, management) in ~/.config/agentteams/verify-keys/KIND-hmac.fp. With its "
            "AGENTTEAMS_<KIND>_SIGNING_KEY unset, agentteams trusts a key file only when its fingerprint is "
            "recorded there, so a planted key file is refused. No sandbox write root can reach that directory (on macOS it is "
            "also write-denied). "
            "Refused from an install an agent could edit. Prints the fingerprint, never the key."
        ),
    )
    parser.add_argument(
        "--verify-integrity",
        action="store_true",
        dest="verify_integrity",
        default=False,
        help=(
            "Read-only: classify every generated output file under --output/"
            "--project (else CWD) against the build-log file_hashes baseline — "
            "OK / MODIFIED / TRUNCATED / MISSING / FENCE-BROKEN. Detects silent "
            "corruption. Exits non-zero on any TRUNCATED/MISSING/FENCE-BROKEN; "
            "MODIFIED (a legitimate edit or drift) is advisory. Unlike --update, "
            "this exit code IS the integrity gate. Also checks the enforcement-integrity "
            "manifest (references/enforcement-integrity.json); a MISSING manifest is a "
            "finding (exit 1) when the repository tracks one or the scanner runs from inside it. Also checks the "
            "governance CSV logs (security decisions, remediation, red-team findings, MCP needs, conflict log) and "
            "exits 1 on a malformed one. Also reports the security-decisions log's hash chain: exits 1 on a "
            "broken chain, and reports a pre-1.0 legacy prefix (rows with no link) and any HALT row inside it."
        ),
    )
    parser.add_argument(
        "--verify-backup",
        nargs="?",
        const="latest",
        default=None,
        metavar="TIMESTAMP",
        dest="verify_backup",
        help=(
            "Read-only: verify a backup is restorable — its bytes match the "
            "recorded source_sha256 in _manifest.json. Defaults to the latest "
            "backup; pass a TIMESTAMP for a specific one. Exits non-zero on any "
            "bit-rot/tamper mismatch."
        ),
    )
    add_stale_and_backup_arguments(parser)

    # -- Fleet update: run --update --merge across every workspace under a dir --
    add_all_surfaces_arguments(parser)
    add_fleet_arguments(parser)
    add_sync_arguments(parser)
    add_agent_doc_sync_arguments(parser)
    add_docs_sync_arguments(parser)
    add_knowledge_arguments(parser)
    add_branch_arguments(parser)
    add_local_ci_arguments(parser)
    add_goose_arguments(parser)
    add_package_arguments(parser)
    parser.add_argument(
        "--x-discourse",
        action="store_true",
        dest="x_discourse",
        default=False,
        help=(
            "Opt in to emitting Layer-1 X-discourse extraction scaffolding "
            "(references/x-discourse-extraction.reference.md, x-discourse-sweep skill, "
            "scripts/grok_x_worker.py, bus/wave1-request.json, and requirements-xsearch.txt). "
            "Off by default so unrelated repositories never receive X-discourse files."
        ),
    )
    return parser

# _BRIDGE_USAGE_HINT + _validate_option_combinations were carved into
# parser_validate.py (CH-07). Re-exported here so importers resolve them from
# agentteams.cli.parser unchanged (app, build_team re-export, tests).
from agentteams.cli.parser_validate import (  # noqa: E402,F401
    _BRIDGE_USAGE_HINT,
    _validate_option_combinations,
)
