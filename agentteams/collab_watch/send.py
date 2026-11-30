"""send.py — the operator-only send of a notice draft (``python -m agentteams.collab_watch send DRAFT_META``).

This verb is the only sender; ``agentteams/data/collab_watch/send.sh.template`` is a thin wrapper that refuses an
agent session and a missing terminal, then execs it with a clean environment. :func:`send_draft` runs, in this order
(@security SEC-2026-11-30-collab-watch-design 2, 3, 5; SEC-2026-11-30-collab-watch-send-impl):

1. refuse inside an agent session (``dev_merge.agent_session``) and without a terminal on stdin and stdout;
2. refuse a config file others could change, re-read the draft without following a symlink, and re-check its body
   sha256 and its clearance digest (body, target and recipients);
3. re-check the allowlists and the content scan (:func:`agentteams.collab_watch.drafts.load_draft`), and gh's
   absolute path, custody and sha256 pin (:func:`agentteams.collab_watch.proc.check_executable`);
4. check the clearances in the config's ``governance_dir`` through :mod:`agentteams.cli.collab_send_gate`: a signed
   decisions log, a PASS naming exactly ``collab-send:<digest>``, no HALT on it that isn't retracted by its own exact
   id, and, for a target outside ``team_repo``, the operator's Ed25519 grant for that repository;
5. show the target, the recipients and the body, and require the operator to type ``SEND``;
6. re-check, then spend the clearance (and a new target grant), so a second send of the same draft is refused;
7. only then post with ``gh {pr|issue} comment N --repo OWNER/REPO --body-file -`` through the pinned gh, the body on
   stdin from the exact bytes that were hashed (:func:`agentteams.collab_watch.writes.post_comment`).

Exit codes: :data:`SENT` 0; :data:`REFUSED` 2, nothing spent and nothing posted; :data:`REFUSED_SPENT` 3, the
clearance was spent but gh never ran or refused before sending; :data:`GH_FAILED` 1, gh failed after starting, so the
comment may exist. Integrity-pinned. Stdlib only.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from agentteams.cli.collab_send_gate import (
    CollabGateError,
    authorize_target,
    check_send,
    spend_send,
)
from agentteams.collab_watch import writes
from agentteams.collab_watch.budget import FetchError, NotSent
from agentteams.collab_watch.config import ConfigError, check_config_file
from agentteams.collab_watch.drafts import DraftError, load_draft
from agentteams.collab_watch.fetch import GhBackend
from agentteams.collab_watch.proc import check_executable
from agentteams.collab_watch.sanitize import clean_line

SENT, GH_FAILED, REFUSED, REFUSED_SPENT = 0, 1, 2, 3


class SendRefused(RuntimeError):
    """A send refused by the verb's own checks."""


def _confirm(meta: dict[str, Any], body: str, ask: Callable[[str], str], out: Callable[[str], None]) -> bool:
    t = meta["target"]
    out(f"Target:     {t['repo']} {t['kind']} #{t['number']}")
    out(f"Recipients: {', '.join(meta['recipients'])}")
    out(f"Clearance:  {meta['clearance_id']}")
    out("----- body -----")
    out(body)
    out("----- end -----")
    return ask("Type SEND to post this comment as yourself: ").strip() == "SEND"


def _prepare(cfg: dict[str, Any], config_path: Path, meta_path: Path,
             gh: GhBackend | None) -> tuple[dict[str, Any], str, bytes, GhBackend, Path]:
    check_config_file(config_path)
    meta, body, data = load_draft(cfg, meta_path)
    gh_cfg = cfg["backends"].get("gh")
    if not gh_cfg or not gh_cfg["sha256"]:
        raise SendRefused("sending needs the gh backend configured with backends.gh.sha256")
    gh = gh or GhBackend(gh_cfg["path"], sha256=gh_cfg["sha256"], env=gh_cfg["env"])
    check_executable(gh.path, gh.sha256)
    if not cfg.get("governance_dir"):
        raise SendRefused("the config sets no governance_dir")
    governance = Path(cfg["governance_dir"])
    authorize_target(governance, meta["target"]["repo"], team_repo=cfg["team_repo"], consume=False)
    check_send(governance, meta["clearance_id"])
    return meta, body, data, gh, governance


def send_draft(cfg: dict[str, Any], config_path: Path, meta_path: Path, *,
               session: Callable[[], str | None] | None = None, isatty: Callable[[], bool] | None = None,
               ask: Callable[[str], str] = input, out: Callable[[str], None] = print,
               gh: GhBackend | None = None) -> int:
    """Send one draft, in the order the module docstring gives.

    Args:
        cfg: The validated config.
        config_path: Its file.
        meta_path: The draft's metadata file.
        session: The agent-session detector (default ``agentteams.cli.dev_merge.agent_session``).
        isatty: Whether stdin and stdout are terminals (default: asks ``sys``).
        ask: Reads the operator's answer.
        out: Shows a line to the operator.
        gh: The gh backend (default built from ``backends.gh``).

    Returns:
        :data:`SENT`, :data:`REFUSED`, :data:`REFUSED_SPENT` or :data:`GH_FAILED`.

    Raises:
        Nothing: every refusal is reported on stderr and returned as an exit code.
    """
    if session is None:
        from agentteams.cli.dev_merge import agent_session as session

    def refuse(why: object, code: int = REFUSED) -> int:
        print(f"collab-watch send: refused: {clean_line(why, 600)}", file=sys.stderr)
        return code

    host = session()
    if host:
        return refuse(f"this is an agent session ({host}); the operator sends from their own terminal")
    if not (isatty() if isatty is not None else sys.stdin.isatty() and sys.stdout.isatty()):
        return refuse("stdin and stdout must be a terminal")
    try:
        meta, body, data, gh, governance = _prepare(cfg, config_path, meta_path, gh)
    except (ConfigError, DraftError, FetchError, SendRefused, CollabGateError, OSError) as exc:
        return refuse(exc)
    if not _confirm(meta, body, ask, out):
        return refuse("not confirmed; nothing was sent and the clearance is unspent")
    action, t = meta["clearance_id"], meta["target"]
    try:   # spend before gh runs: a failure afterwards can't replay it (one PASS, one comment)
        authorize_target(governance, t["repo"], team_repo=cfg["team_repo"], consume=True)
        spend_send(governance, action)   # re-checks first: a HALT may have landed while the operator read
    except CollabGateError as exc:
        return refuse(exc)
    try:
        writes.post_comment(gh, t["repo"], t["kind"], t["number"], data)
    except NotSent as exc:
        return refuse(f"{exc} (the clearance is spent; record a new one to retry)", REFUSED_SPENT)
    except FetchError as exc:
        print(f"collab-watch send: {clean_line(exc, 400)} (the clearance is spent; check {t['repo']} before "
              "recording a new one)", file=sys.stderr)
        return GH_FAILED
    out(f"Sent to {t['repo']} {t['kind']} #{t['number']} (clearance {action} spent).")
    return SENT
