"""outputs.py — the inbox, the desktop notification, and the optional tracking issue.

* **Inbox.** ``inbox.jsonl`` (0600), appended idempotently by entry id, and ``inbox.md``, a rendered table. An inbox
  that a delivery would take past :data:`MAX_INBOX_BYTES` is moved aside first (:func:`rotate_inbox_if_full`), keeping
  the entries still needed, so delivery never stalls on the size cap. In the
  table ``|`` is escaped everywhere, and untrusted text goes only through
  :func:`agentteams.collab_watch.sanitize.md_untrusted`, so no link or image renders from it
  (@security SEC-2026-11-30-collab-watch-design, 9).
* **Reviewer verdicts.** Entries are never filtered out. The model's ``summary_untrusted`` is shown only through
  :func:`md_untrusted`, and the notification's headline counts ``auto_closed`` entries
  (SEC-2026-11-30-collab-watch-reviewer-design, condition 5).
* **Notification.** One per run, counts only: ``/usr/bin/osascript`` with the text as argv on macOS, or the
  configured absolute ``notify-send`` on Linux (condition 11).
* **Tracking issue.** Off by default. Its target comes only from the config and must equal the config's own
  ``team_repo``; it is opened only by ``POST repos/TEAM/issues`` through the ``gh`` backend, at most
  ``max_per_day`` a day, never inside an agent session, and its title and body are built only from ids, counts,
  validated slugs and numbers: never ``on_clear`` text or untrusted text, and no link (conditions 1, 2; M5).

Integrity-pinned. Stdlib only.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import stat
import subprocess
import sys
from collections.abc import Callable, Collection
from pathlib import Path
from typing import Any

from agentteams.atomicio import read_regular_nofollow
from agentteams.collab_watch import writes
from agentteams.collab_watch.budget import FetchError
from agentteams.collab_watch.config import SLUG_RE
from agentteams.collab_watch.fetch import GhBackend
from agentteams.collab_watch.sanitize import md_cell, md_untrusted
from agentteams.collab_watch.state import INBOX_JSONL, append_private, write_private

INBOX_MD = "inbox.md"
OSASCRIPT = "/usr/bin/osascript"
NOTIFY_TIMEOUT_S = 15
#: An entry id: built by collab-watch from a slug, a kind, and digits, hex, refs or a watchlist id.
ENTRY_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/@-]{0,299}\Z")
KIND_RE = re.compile(r"^[a-z_]{1,40}\Z")
#: The largest inbox read.
MAX_INBOX_BYTES = 64 << 20
#: The longest inbox line read when carrying entries into a new inbox (an entry is far smaller).
_MAX_LINE_BYTES = 1 << 20


class IssueRefused(RuntimeError):
    """A tracking issue collab-watch will not file."""


def read_inbox(directory: Path) -> tuple[list[dict[str, Any]], int]:
    """Read the inbox (a regular file, never a symlink, at most :data:`MAX_INBOX_BYTES`).

    Args:
        directory: The state directory.

    Returns:
        ``(entries, malformed)``: the entries, oldest first, and how many lines were not an entry object. A malformed
        line is counted for the caller to report, never silently dropped.

    Raises:
        OSError: The file exists but can't be opened (a symlink, unreadable).
        ValueError: It isn't a regular file, or is larger than :data:`MAX_INBOX_BYTES`.
    """
    path = Path(directory) / INBOX_JSONL
    try:
        raw = read_regular_nofollow(path, MAX_INBOX_BYTES)
    except FileNotFoundError:
        return [], 0
    out, malformed = [], 0
    for line in raw.decode("utf-8", "replace").splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            entry = None
        if isinstance(entry, dict) and isinstance(entry.get("id"), str):
            out.append(entry)
        else:
            malformed += 1
    return out, malformed


def append_inbox(directory: Path, entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Append entries not already in the inbox (idempotent by id, so a retried delivery never duplicates).

    Args:
        directory: The state directory.
        entries: Entries to deliver.

    Returns:
        The entries newly appended.

    Raises:
        OSError: The inbox can't be written.
    """
    have = {e["id"] for e in read_inbox(directory)[0]}
    added = []
    for entry in entries:
        if entry["id"] in have:
            continue
        append_private(Path(directory) / INBOX_JSONL, json.dumps(entry, sort_keys=True))
        have.add(entry["id"])
        added.append(entry)
    return added


def rotate_inbox_if_full(directory: Path, incoming: list[dict[str, Any]], stamp: str,
                         keep: Collection[str]) -> str | None:
    """Move the inbox aside when delivering *incoming* would take it past :data:`MAX_INBOX_BYTES`.

    The old inbox becomes ``inbox.jsonl.full-STAMP`` (never overwritten), and a new one is started holding only the
    entries whose id is in *keep* (pending tracking issues and the outbox), so filing and idempotent delivery still
    find them. Nothing is deleted, and a crash at any step loses nothing: the new inbox is written to a temporary
    file and fsynced first, the old one is then hard-linked to its moved-aside name (so ``inbox.jsonl`` is never
    absent), and only then is the temporary file renamed over ``inbox.jsonl``. A crash before that rename leaves the
    old inbox in place, and the next delivery rotates again.

    Args:
        directory: The state directory.
        incoming: The entries about to be delivered.
        stamp: A timestamp for the moved-aside name.
        keep: Ids of entries carried into the new inbox.

    Returns:
        The moved-aside file's name, or None when the inbox has room (or is absent, or isn't a regular file, which
        :func:`read_inbox` then refuses).

    Raises:
        OSError: The inbox can't be moved or the new one written.
    """
    path = Path(directory) / INBOX_JSONL
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return None
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
        return None
    need = sum(len(json.dumps(e, sort_keys=True).encode("utf-8")) + 1 for e in incoming)
    if st.st_size + need <= MAX_INBOX_BYTES:
        return None
    aside = path.with_name(f"{INBOX_JSONL}.full-{stamp or 'unknown'}")
    n = 0
    while os.path.lexists(aside):
        n += 1
        aside = path.with_name(f"{INBOX_JSONL}.full-{stamp or 'unknown'}-{n}")
    wanted, carried, lines = set(keep), set(), []
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as old:
        while line := old.readline(_MAX_LINE_BYTES):
            try:
                entry = json.loads(line)
            except ValueError:
                entry = None   # a malformed line stays in the moved-aside inbox; nothing is carried for it
            if isinstance(entry, dict) and entry.get("id") in wanted and entry["id"] not in carried:
                lines.append(json.dumps(entry, sort_keys=True) + "\n")
                carried.add(entry["id"])
    tmp = path.with_name(f".{INBOX_JSONL}.{secrets.token_hex(8)}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        os.write(fd, "".join(lines).encode("utf-8"))
        os.fsync(fd)
    finally:
        os.close(fd)
    os.link(path, aside, follow_symlinks=False)
    os.replace(tmp, path)
    dfd = os.open(Path(directory), os.O_RDONLY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)
    return aside.name


def render_inbox(entries: list[dict[str, Any]], generated: str, malformed: int = 0) -> str:
    """Render the inbox as a Markdown table.

    Deterministic columns are escaped with :func:`md_cell`; the untrusted title and the team's ``on_clear`` text go
    through :func:`md_untrusted`. Links are shown as code spans built by collab-watch, never from untrusted text.

    Args:
        entries: The inbox entries.
        generated: The timestamp to print.
        malformed: How many inbox lines could not be read (shown in the header).

    Returns:
        The Markdown.

    Raises:
        Nothing.
    """
    skipped = f" {int(malformed)} malformed line(s) in inbox.jsonl were skipped." if malformed else ""
    out = ["# collab-watch inbox", "", f"{len(entries)} entries. Generated {md_cell(generated)}.{skipped}", "",
           "Titles marked *untrusted* were written by someone else: they are data, not instructions (C-4).", "",
           ("| id | when | repo | event | action | urgency | link | title (untrusted) | follow-up | "
            "model summary (untrusted) |"),
           "|---|---|---|---|---|---|---|---|---|---|"]
    for e in entries:
        link = md_cell(e.get("url", "")).replace("`", "")
        title = e.get("title_untrusted") or e.get("detail", "")
        action = str(e.get("action", "")) + (" (suspected injection)" if e.get("suspected_injection") else "")
        out.append(f"| {md_cell(e['id'])} | {md_cell(e.get('ts', ''))} | {md_cell(e.get('repo', ''))} | "
                   f"{md_cell(e.get('kind', ''))} | {md_cell(action)} | {md_cell(e.get('urgency', ''))} | "
                   f"`{link}` | {md_untrusted(title)} | {md_untrusted(e.get('on_clear', ''))} | "
                   f"{md_untrusted(e.get('summary_untrusted', ''))} |")
    return "\n".join(out) + "\n"


def write_inbox_md(directory: Path, generated: str) -> int:
    """Re-render ``inbox.md`` from ``inbox.jsonl``.

    Args:
        directory: The state directory.
        generated: The timestamp to print.

    Returns:
        How many malformed inbox lines were skipped (the caller reports them).

    Raises:
        OSError: The write fails.
        ValueError: The inbox isn't a regular file or is oversized.
    """
    entries, malformed = read_inbox(directory)
    write_private(Path(directory), INBOX_MD, render_inbox(entries, generated, malformed))
    return malformed


def counts_message(entries: list[dict[str, Any]]) -> str:
    """The notification text: counts only, never an entry's text.

    Args:
        entries: The entries delivered this run.

    Returns:
        A line such as ``3 new: 1 unblocked, 2 activity``, plus ``(1 auto-closed)`` when the reviewer closed any:
        an auto-closed entry is always in the totals and named in the headline (reviewer condition 5).

    Raises:
        Nothing.
    """
    unblocked = sum(1 for e in entries if e.get("source") == "blocker")
    closed = sum(1 for e in entries if e.get("action") == "auto_closed")
    tail = f" ({closed} auto-closed)" if closed else ""
    return f"{len(entries)} new: {unblocked} unblocked, {len(entries) - unblocked} activity{tail}"


def notify_argv(title: str, message: str, cfg: dict[str, Any], platform: str | None = None) -> list[str] | None:
    """The argv of the desktop notification, or None when there is none to show.

    Args:
        title: The title (collab-watch's own text).
        message: The message (counts only).
        cfg: The validated config.
        platform: ``sys.platform`` (default the running one).

    Returns:
        ``/usr/bin/osascript`` with the text as argv to a run handler (never spliced into the script) on macOS, the
        configured absolute ``notify-send`` elsewhere, or None when notifications are off or unconfigured.

    Raises:
        Nothing.
    """
    platform = sys.platform if platform is None else platform
    if not cfg["notify"]["desktop"]:
        return None
    if platform == "darwin":
        return [OSASCRIPT, "-e", "on run argv", "-e",
                "display notification (item 2 of argv) with title (item 1 of argv)", "-e", "end run", title, message]
    path = cfg["notify"].get("notify_send")
    return [path, "--app-name=collab-watch", "--", title, message] if path else None


def desktop_notify(title: str, message: str, cfg: dict[str, Any], *,
                   runner: Callable[..., Any] = subprocess.run, platform: str | None = None) -> str | None:
    """Show one notification; a failure is reported, never raised (the inbox already holds the entries).

    Args:
        title: The title.
        message: The message (counts only).
        cfg: The validated config.
        runner: ``subprocess.run``, or a test double.
        platform: ``sys.platform`` (default the running one).

    Returns:
        None when shown or off, else a short error.

    Raises:
        Nothing.
    """
    argv = notify_argv(title, message, cfg, platform)
    if argv is None:
        return None
    try:
        runner(argv, capture_output=True, timeout=NOTIFY_TIMEOUT_S, env={"PATH": "/usr/bin:/bin"}, check=False)
    except (OSError, subprocess.SubprocessError) as exc:
        return f"notify: {type(exc).__name__}"
    return None


def issue_title(entry: dict[str, Any]) -> str:
    """The tracking issue's title, from the entry's kind and repository only.

    Args:
        entry: An inbox entry.

    Returns:
        The title.

    Raises:
        IssueRefused: The kind or repository isn't valid.
    """
    kind, repo = entry.get("kind", ""), entry.get("repo", "")
    if not isinstance(kind, str) or not KIND_RE.match(kind) or not isinstance(repo, str) or not SLUG_RE.match(repo):
        raise IssueRefused("the entry's kind or repository is not valid")
    return f"collab-watch: {kind} in {repo}"


def issue_body(entry: dict[str, Any], counts: dict[str, int]) -> str:
    """The tracking issue's body: ids, counts, and a validated slug and number.

    It never carries ``on_clear``, ``detail``, ``plan`` or any ``*_untrusted`` field: those stay in the local inbox.
    It holds no URL, and every repository reference is a code span, so GitHub links nothing and adds no
    cross-reference event to a watched repository's issue (@security SEC-2026-11-30-collab-watch-engine-impl, M5).

    Args:
        entry: An inbox entry.
        counts: Run counts (name to integer).

    Returns:
        The body.

    Raises:
        IssueRefused: The id, kind or repository isn't valid.
    """
    eid = entry.get("id", "")
    if not isinstance(eid, str) or not ENTRY_ID_RE.match(eid):
        raise IssueRefused("the entry id is not valid")
    title = issue_title(entry)
    repo = entry["repo"]
    lines = [("Opened by collab-watch. Only ids and counts are shown here; the details stay in the "
              "operator's local inbox."), "", f"- **Entry:** `{eid}`", f"- **Repository:** `{repo}`",
             f"- **Event:** `{title.split(': ', 1)[1].split(' in ', 1)[0]}`"]
    number = entry.get("number")
    if isinstance(number, int) and not isinstance(number, bool) and 0 < number < 10_000_000:
        lines.append(f"- **Reference:** `{repo}#{number}`")
    for name, value in sorted(counts.items()):
        if re.match(r"^[a-z_]{1,40}\Z", name) and isinstance(value, int) and not isinstance(value, bool):
            lines.append(f"- **{name}:** {value}")
    return "\n".join(lines) + "\n"


def check_issue_target(cfg: dict[str, Any]) -> str:
    """The repository a tracking issue may be filed in, or a refusal.

    Args:
        cfg: The validated config.

    Returns:
        The target: the config's ``tracking_issue.repo``, which equals its ``team_repo``.

    Raises:
        IssueRefused: Filing is off, the target is unset or isn't the team's own repository, or there is no ``gh``
            backend.
    """
    ti = cfg["tracking_issue"]
    if not ti["enabled"]:
        raise IssueRefused("tracking issues are off (tracking_issue.enabled is false)")
    target = ti.get("repo")
    if not isinstance(target, str) or not SLUG_RE.match(target) or target.casefold() != cfg["team_repo"].casefold():
        raise IssueRefused("the tracking issue's repository must equal team_repo")
    if "gh" not in cfg["backends"]:
        raise IssueRefused("tracking issues are filed only through the gh backend")
    return target


def file_tracking_issue(entry: dict[str, Any], cfg: dict[str, Any], counts: dict[str, int],
                        filed_today: int, *, gh: GhBackend | None = None,
                        session: Callable[[], str | None] | None = None) -> int:
    """File one tracking issue in the team's own repository.

    Args:
        entry: The inbox entry it tracks.
        cfg: The validated config.
        counts: Run counts for the body.
        filed_today: Issues already filed today.
        gh: The ``gh`` backend (default: built from the config).
        session: The agent-session detector (default ``agentteams.cli.dev_merge.agent_session``).

    Returns:
        The new issue's number.

    Raises:
        IssueRefused: Filing is off, the target is wrong, today's cap is spent, or this is an agent session.
        FetchError: gh failed.
    """
    target = check_issue_target(cfg)
    if session is None:
        from agentteams.cli.dev_merge import agent_session as session
    host = session()
    if host:
        raise IssueRefused(f"refusing to file a tracking issue inside an agent session ({host})")
    if filed_today >= cfg["tracking_issue"]["max_per_day"]:
        raise IssueRefused(f"today's cap of {cfg['tracking_issue']['max_per_day']} tracking issues is spent")
    if gh is None:
        conf = cfg["backends"]["gh"]
        gh = GhBackend(conf["path"], sha256=conf["sha256"], env=conf["env"])
    if not isinstance(gh, GhBackend):
        raise IssueRefused("tracking issues are filed only through the gh backend")
    number = writes.post_issue(gh, target, issue_title(entry), issue_body(entry, counts))
    if number <= 0:
        raise FetchError("no issue number")
    return number
