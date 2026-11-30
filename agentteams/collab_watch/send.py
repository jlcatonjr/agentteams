"""send.py — the operator-only send of a notice draft (``python -m agentteams.collab_watch send DRAFT_META``).

This verb is the only sender; ``agentteams/data/collab_watch/send.sh.template`` is a thin wrapper that execs it with
a clean environment. :func:`send_draft` runs, in this order (@security SEC-2026-11-30-collab-watch-design, 2, 3, 5):

1. refuse inside an agent session (``dev_merge.agent_session``) and without a terminal on stdin and stdout;
2. re-read the draft without following a symlink and re-check its sha256 against its metadata;
3. re-check the allowlists and the content scan (:func:`agentteams.collab_watch.drafts.load_draft`), and gh's
   absolute path, custody and sha256 pin (:func:`agentteams.collab_watch.proc.check_executable`);
4. check the clearance in the config's ``governance_dir`` (:func:`check_send_clearance`): a PASS naming exactly
   ``collab-send:<sha256>`` (never a suffixed id, never a waiver), no open HALT on it, on the bare ``collab-send``
   family, or on a derives-from ancestor, and every HALT that blocks it retracted by **its own exact id** (IM open
   item 1);
5. show the target, the recipients and the body, and require the operator to type ``SEND``;
6. spend the clearance (``_assert_destructive_action_allowed(consume=True)``), so it is single-use;
7. only then post with ``gh {pr|issue} comment N --repo OWNER/REPO --body-file`` through the pinned gh, from a
   private copy of the checked bytes (the draft file can't change between the check and the post).

Exit codes: 0 sent, 2 refused (nothing sent), 1 gh failed after the clearance was spent. Integrity-pinned. Stdlib
only.
"""

from __future__ import annotations

import os
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from agentteams.collab_watch.budget import FetchError, NotSent
from agentteams.collab_watch.config import ConfigError, check_config_file
from agentteams.collab_watch.drafts import DraftError, load_draft
from agentteams.collab_watch.fetch import GhBackend
from agentteams.collab_watch.proc import check_executable
from agentteams.collab_watch.sanitize import clean_line


class SendRefused(RuntimeError):
    """A send refused before anything was spent or posted."""


def check_send_clearance(governance_dir: Path, action: str) -> None:
    """Refuse a send whose clearance doesn't hold. Read-only: nothing is spent.

    Args:
        governance_dir: The governed team dir holding ``references/security-decisions.log.csv``.
        action: ``collab-send:<sha256>``.

    Raises:
        SendRefused: No usable PASS (``security_gate.check_clearance``), the newest clearance predates a HALT
            retraction on the action or the ``collab-send`` family, or a HALT that blocks the action is not
            retracted by a ``HALT-RETRACTED`` row carrying that HALT's own exact id.
    """
    from agentteams.cli import security_gate
    from agentteams.cli.action_ids import _colon_parent, action_matches, halt_has_no_id
    from agentteams.cli.decision_log import (
        _decision_signing_active,
        _open_halt_for,
        _read_decision_rows,
    )

    # The shared gate: an open HALT on the action, on the bare ``collab-send`` family (a colon parent) or on a
    # derives-from ancestor refuses, and so does a clearance older than a retraction of any of them. A HALT on
    # another draft's id does not block this one.
    allowed, why = security_gate.check_clearance(governance_dir, action=action)
    if not allowed:
        raise SendRefused(f"no usable @security PASS for {action} ({why})")
    try:   # read-only, and only a row naming exactly this action counts
        security_gate._assert_destructive_action_allowed(governance_dir, action=action, consume=False,
                                                         row_check=_exact_row(action))
    except RuntimeError as exc:
        raise SendRefused(f"no usable @security PASS for {action} ({exc})") from exc
    read = _read_decision_rows(governance_dir)
    rows, fieldnames = read if read is not None else ([], [])
    signing = _decision_signing_active(fieldnames)
    for row in rows:
        reviewed = (row.get("action_reviewed") or row.get("decision") or "").strip()
        verdict = (row.get("verdict") or row.get("status") or "").strip().upper()
        if verdict != "HALT" or halt_has_no_id(reviewed):
            continue   # an id-less HALT is the gate's own case, already checked above
        # A HALT that blocks the action, scanned under its own id: a retraction clears it only by that exact id, never
        # a suffixed or a parent id, and never the gate action's id standing in for its family (IM open item 1).
        blocks = action_matches(reviewed, action) or _colon_parent(reviewed, action)
        if blocks and _open_halt_for(rows, reviewed, output_dir=governance_dir, signing_active=signing) is not None:
            raise SendRefused(f"a HALT on {reviewed!r} blocks {action}; only a HALT-RETRACTED of exactly "
                              f"{reviewed!r} clears it")


def _exact_row(action: str) -> Callable[[dict[str, str]], None]:
    def check(row: dict[str, str]) -> None:
        if (row.get("action_reviewed") or row.get("decision") or "").strip().lower() != action:
            raise RuntimeError(f"the newest clearance does not name exactly {action}")
    return check


def _confirm(meta: dict[str, Any], body: str, ask: Callable[[str], str], out: Callable[[str], None]) -> bool:
    t = meta["target"]
    out(f"Target:     {t['repo']} {t['kind']} #{t['number']}")
    out(f"Recipients: {', '.join(meta['recipients'])}")
    out(f"sha256:     {meta['sha256']}")
    out("----- body -----")
    out(body)
    out("----- end -----")
    return ask("Type SEND to post this comment as yourself: ").strip() == "SEND"


def send_draft(cfg: dict[str, Any], config_path: Path, meta_path: Path, *,
               session: Callable[[], str | None] | None = None, isatty: Callable[[], bool] | None = None,
               ask: Callable[[str], str] = input, out: Callable[[str], None] = print,
               gh: GhBackend | None = None) -> int:
    """Send one draft, in the order the module docstring gives.

    Args:
        cfg: The validated config.
        config_path: Its file (refused when a symlink, in a git worktree, not the user's, or writable by others).
        meta_path: The draft's metadata file.
        session: The agent-session detector (default ``agentteams.cli.dev_merge.agent_session``).
        isatty: Whether stdin and stdout are terminals (default: asks ``sys``).
        ask: Reads the operator's answer.
        out: Shows a line to the operator.
        gh: The gh backend (default built from ``backends.gh``).

    Returns:
        0 sent; 2 refused, nothing sent and nothing spent (or spent and refused before gh ran); 1 gh failed after
        the clearance was spent.

    Raises:
        Nothing: every refusal is reported on stderr and returned as an exit code.
    """
    if session is None:
        from agentteams.cli.dev_merge import agent_session as session
    if isatty is None:
        def isatty() -> bool:
            return sys.stdin.isatty() and sys.stdout.isatty()
    from agentteams.cli import security_gate

    def refuse(why: str) -> int:
        print(f"collab-watch send: refused: {why}", file=sys.stderr)
        return 2

    host = session()
    if host:
        return refuse(f"this is an agent session ({host}); the operator sends from their own terminal")
    if not isatty():
        return refuse("stdin and stdout must be a terminal")
    try:
        check_config_file(config_path)
        meta, body = load_draft(cfg, meta_path)
        gh_cfg = cfg["backends"].get("gh")
        if not gh_cfg or not gh_cfg["sha256"]:
            raise SendRefused("sending needs the gh backend configured with backends.gh.sha256")
        if gh is None:
            gh = GhBackend(gh_cfg["path"], sha256=gh_cfg["sha256"], env=gh_cfg["env"])
        check_executable(gh.path, gh.sha256)
        if not cfg.get("governance_dir"):
            raise SendRefused("the config sets no governance_dir")
        governance = Path(cfg["governance_dir"])
        action = meta["clearance_id"]
        check_send_clearance(governance, action)
    except (ConfigError, DraftError, FetchError, SendRefused, RuntimeError, OSError) as exc:
        return refuse(clean_line(exc, 600))
    if not _confirm(meta, body, ask, out):
        return refuse("not confirmed; nothing was sent and the clearance is unspent")
    try:   # spend before gh runs: a failure afterwards can't replay it (one PASS, one comment)
        check_send_clearance(governance, action)   # again: a HALT may have landed while the operator read
        security_gate._assert_destructive_action_allowed(governance, action=action, consume=True,
                                                         row_check=_exact_row(action))
    except (SendRefused, RuntimeError, OSError) as exc:
        return refuse(f"the @security PASS for {action} could not be spent ({clean_line(exc, 400)})")
    t = meta["target"]
    with tempfile.TemporaryDirectory(prefix="collab-send-") as tmp:
        copy = Path(tmp) / "body.md"
        fd = os.open(copy, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(body.encode("utf-8"))
        try:
            gh.post_comment(t["repo"], t["kind"], t["number"], str(copy))
        except NotSent as exc:
            return refuse(f"{clean_line(exc, 400)} (the clearance is spent; record a new one to retry)")
        except FetchError as exc:
            print(f"collab-watch send: {clean_line(exc, 400)} (the clearance is spent; check {t['repo']} before "
                  "recording a new one)", file=sys.stderr)
            return 1
    out(f"Sent to {t['repo']} {t['kind']} #{t['number']} (clearance {action} spent).")
    return 0
