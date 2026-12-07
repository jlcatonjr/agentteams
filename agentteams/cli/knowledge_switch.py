"""knowledge_switch.py — CLI flags + dispatch for ``--knowledge-refresh`` and ``--knowledge-session``.

Own-module pattern (``agent_doc_sync_switch.py``, ``sync_switch.py``): ``cli/parser.py`` gains one
registrar call and ``cli/app.py`` one dispatch. The mode is standalone and is dispatched before
anything reads a brief: it works from the agent files on disk and git alone
(see :mod:`agentteams.knowledge_refresh`).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def add_knowledge_arguments(parser: argparse.ArgumentParser) -> None:
    """Register ``--knowledge-refresh``, ``--knowledge-event``, ``--knowledge-apply`` and ``--knowledge-session``.

    Args:
        parser: The main CLI argument parser to extend in place.

    Returns:
        None. The parser gains a "knowledge refresh" group.
    """
    from agentteams.knowledge_refresh import EVENTS

    group = parser.add_argument_group("knowledge refresh (agent notes kept current)")
    group.add_argument(
        "--knowledge-refresh",
        action="store_true",
        dest="knowledge_refresh",
        default=False,
        help=(
            "Check the agent files of --project (else the current directory) for knowledge that has gone "
            "stale: a cited path that a commit deleted or renamed, a cited path that does not exist, a named "
            "agent the team does not have, dated notes, notes that differ between framework copies, a render "
            "behind its templates, and governance-log rows left open. Prints file:line locations only. "
            "Read-only unless --knowledge-apply. The git hooks from --install-git-hooks run it at commit, "
            "push and merge; the optional session hooks (Claude, Copilot, Codex) run it as a session closes. With --json, prints "
            "the report as JSON. Exit 3 only when git config agentteams.knowledgeStrict is true and a "
            "tracked agent file cites a path the commit or push removes."
        ),
    )
    group.add_argument(
        "--knowledge-event",
        choices=EVENTS,
        default="manual",
        dest="knowledge_event",
        help="With --knowledge-refresh: which moment to check for. commit, push and merge report only "
             "citations of paths that moment deletes or renames; session-end and manual (default) run "
             "every check. From the command line push has no ref list to read, so it reports nothing.",
    )
    group.add_argument(
        "--knowledge-apply",
        action="store_true",
        dest="knowledge_apply",
        default=False,
        help="With --knowledge-refresh: also regenerate the team topology graph from the agent files on "
             "disk (written only when it differs; never staged). Agent prose is never edited.",
    )
    group.add_argument(
        "--knowledge-hook-digest",
        action="store_true",
        dest="knowledge_hook_digest",
        default=False,
        help="Print the SHA-256 of the knowledge-refresh hook launcher as shipped in this installation, and "
             "exit. Compare it with the digest in a hook example's command before switching the hook on, and "
             "whenever that command reports a mismatch: the example and the launcher in a project sit where "
             "agents can write.",
    )
    group.add_argument(
        "--knowledge-session",
        metavar="COMMAND",
        dest="knowledge_session",
        default=None,
        help="Run an agent CLI (for example \"goose session\") with a knowledge check on each side: print the "
             "--knowledge-refresh report for --project (else the current directory), run COMMAND attached to "
             "the terminal (split like a shell would, but no shell runs it), then run the session-end check "
             "with the topology-graph update and print that report. Exits with COMMAND's code (127 when it "
             "cannot start). Refused (exit 2) inside an agent session or without a terminal on stdin; there, "
             "use --knowledge-refresh.",
    )


def shipped_launcher_digest() -> str:
    """Return the SHA-256 of the hook launcher as shipped in this installation.

    The digest inside an emitted example was computed from a file that sits where agents can write. This one
    is computed from the package's own template, so an operator can compare the two from their own terminal
    before trusting a launcher.

    Returns:
        The hex digest.

    Raises:
        OSError: The shipped launcher cannot be read.
    """
    import hashlib

    asset = Path(__file__).resolve().parents[1] / "templates" / "universal" / "hooks" / "knowledge-refresh-stop.py"
    return hashlib.sha256(asset.read_bytes()).hexdigest()


def validate_knowledge_args(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """Refuse incoherent ``--knowledge-refresh`` / ``--knowledge-session`` flag combinations (argparse exits 2).

    Args:
        parser: The main parser (for ``parser.error``).
        args: The parsed namespace.

    Returns:
        None when the combination is valid.

    Raises:
        SystemExit: Through ``parser.error`` (exit 2) for an incoherent combination.
    """
    on = bool(getattr(args, "knowledge_refresh", False))
    session = getattr(args, "knowledge_session", None) is not None
    if session and on:
        parser.error("--knowledge-session and --knowledge-refresh are separate modes; use one")
    if getattr(args, "knowledge_apply", False) and not on:
        parser.error("--knowledge-apply requires --knowledge-refresh")
    if getattr(args, "knowledge_event", "manual") != "manual" and not on:
        parser.error("--knowledge-event requires --knowledge-refresh")
    if not (on or session):
        return
    clashes = [flag for flag, set_ in (
        ("--description", getattr(args, "description", None) is not None),
        ("--self", bool(getattr(args, "self_update", False))),
        ("--update", bool(getattr(args, "update", False))),
        ("--fleet", getattr(args, "fleet", None) is not None),
        ("--sync-agent-docs", bool(getattr(args, "sync_agent_docs", False))),
        ("--serve-mcp", bool(getattr(args, "serve_mcp", None))),
        ("--json", session and bool(getattr(args, "json", False))),
    ) if set_]
    if clashes:
        mode = "--knowledge-session" if session else "--knowledge-refresh"
        parser.error(f"{mode} is standalone; it cannot be combined with {', '.join(clashes)}")
    if session and not args.knowledge_session.strip():
        parser.error("--knowledge-session needs a command, for example --knowledge-session \"goose session\"")


def run_knowledge_refresh_cli(args: argparse.Namespace) -> int:
    """Run the refresh for a validated namespace and print its report.

    Args:
        args: Parsed CLI namespace with ``knowledge_refresh`` set (or ``knowledge_session``, which is
            handed to :func:`run_knowledge_session_cli`).

    Returns:
        The session's code when ``knowledge_session`` is set; else 0; 3 for a strict-mode refusal (see :meth:`agentteams.knowledge_refresh.KnowledgeReport.exit_code`);
        1 when the project is not a directory.

    Raises:
        ValueError: Never in practice: argparse restricts the event to the known ones.
    """
    if getattr(args, "knowledge_hook_digest", False):
        print(shipped_launcher_digest())
        return 0
    if getattr(args, "knowledge_session", None) is not None:
        return run_knowledge_session_cli(args)
    from agentteams import knowledge_refresh as kn
    from agentteams import knowledge_report as kp
    from agentteams.knowledge_session import MAX_LINES

    root = Path(getattr(args, "project", None) or ".").resolve()
    if not root.is_dir():
        print(f"Error: --knowledge-refresh target is not a directory: {root}", file=sys.stderr)
        return 1
    report = kn.refresh(root, args.knowledge_event, apply=bool(args.knowledge_apply))
    if getattr(args, "json", False):
        print(kp.render_json(report))
    else:
        # A person at a terminal gets the long list; anything else (an agent's shell) the hook's cap.
        text = kp.render_text(report, max_lines=MAX_LINES if sys.stdout.isatty() else kp.MAX_HOOK_LINES)
        print(text if text else "agentteams: knowledge refresh: nothing to revise")
    return report.exit_code()


def run_knowledge_session_cli(args: argparse.Namespace) -> int:
    """Run ``--knowledge-session`` for a validated namespace.

    Args:
        args: Parsed CLI namespace with ``knowledge_session`` set.

    Returns:
        The wrapped command's exit code, or 2 (refused), 1 (project not a directory) or 127 (command could not
        start); see :func:`agentteams.knowledge_session.run_session`.

    Raises:
        KeyboardInterrupt: Only from an interrupt during a report, never from one during the command.
    """
    from agentteams.knowledge_session import run_session

    return run_session(args.knowledge_session, Path(getattr(args, "project", None) or "."))
