"""drafts.py — notice drafts: a read-only body plus metadata, checked against the operator's allowlists.

A draft is what an agent may prepare and the operator may later send (:mod:`agentteams.collab_watch.send`). Writing
one sends nothing. :func:`write_draft` writes ``<sha256>.body`` (0400) and ``<sha256>.json`` (0400) into the config's
``drafts_dir``; the metadata names the target, the recipients, the body's sha256 and the clearance id
``collab-send:<sha256>`` an ``@security`` PASS must name before the draft can be sent.

:func:`check_draft` is the one policy check, run when the draft is written and again at send time. It refuses
(@security SEC-2026-11-30-collab-watch-design, notify drafts):

* a target not in ``allowed_targets``, or a recipient not in ``allowed_recipients``;
* an ``@mention`` of anyone who isn't one of the draft's recipients (a team mention is always refused);
* a reference to an issue or pull request other than an allowed target: ``owner/repo#N``, ``owner/repo@SHA``,
  a bare ``#N`` or ``GH-N`` (resolved against the draft's own repository), and the URL form
  ``github.com/OWNER/REPO/(issues|pull|pulls|discussions)/N`` with any scheme, ``www.``, case, trailing path or
  fragment (IM open item 3);
* a body ``agentteams.scan.scan_content`` flags, or one holding control characters or bidirectional overrides (the
  text the operator reviews must be the bytes that are posted).

Integrity-pinned. Stdlib only.
"""

from __future__ import annotations

import hashlib
import html
import json
import os
import re
from pathlib import Path
from typing import Any

from agentteams.atomicio import read_regular_nofollow, write_new_atomic
from agentteams.collab_watch.clock import iso, utc_now
from agentteams.collab_watch.config import LOGIN_RE, SHA256_RE, SLUG_RE, TARGET_KINDS
from agentteams.collab_watch.sanitize import clean_line, clean_text
from agentteams.collab_watch.state import StateDirError, check_state_dir

#: The clearance-id family a send is cleared under; one id per body: ``collab-send:<sha256>``.
CLEARANCE_FAMILY = "collab-send"
#: GitHub refuses a comment longer than 65536 characters; stay well inside it.
MAX_BODY_BYTES = 60_000
MAX_META_BYTES = 64 << 10
MAX_RECIPIENTS = 20

_NAME = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})"
_REPO = r"[A-Za-z0-9._-]{1,100}"
#: ``@login`` or ``@org/team``. Only a word character before the ``@`` (an e-mail address) stops a match: anything
#: else that might be a mention is treated as one.
MENTION_RE = re.compile(rf"(?<![A-Za-z0-9_])@({_NAME})(/[A-Za-z0-9._-]+)?")
#: ``owner/repo#N`` and ``owner/repo@SHA``, wherever they occur (no boundary is required, so more is refused).
XREF_RE = re.compile(rf"({_NAME})/({_REPO})(?:#(\d+)|@[0-9a-fA-F]{{7,40}}\b)")
#: A bare ``#N`` or ``GH-N``: GitHub resolves it against the repository the comment is posted in.
BARE_REF_RE = re.compile(r"(?<![A-Za-z0-9_&/#-])(?:#|\b[Gg][Hh]-)(\d+)\b")
#: The URL form, any scheme (or none), ``www.`` or not, any case; whatever follows the number is ignored.
URL_REF_RE = re.compile(rf"(?i)github\.com/+({_NAME})/+({_REPO})/+(?:issues|pulls?|discussions)/+(\d+)")


class DraftError(ValueError):
    """A draft collab-watch refuses to write or send."""


def clearance_id(sha256: str) -> str:
    """The clearance id a send of this body needs.

    Args:
        sha256: The body's hex digest.

    Returns:
        ``collab-send:<sha256>``.

    Raises:
        DraftError: *sha256* isn't a lower-case hex digest.
    """
    if not isinstance(sha256, str) or not SHA256_RE.match(sha256):
        raise DraftError("not a sha256 hex digest")
    return f"{CLEARANCE_FAMILY}:{sha256}"


def _target_key(repo: str, number: int) -> tuple[str, int]:
    return repo.casefold(), int(number)


def check_draft(cfg: dict[str, Any], target: dict[str, Any], recipients: list[str], body: str) -> None:
    """Refuse a draft the operator's policy doesn't allow (see the module docstring).

    Args:
        cfg: A validated config.
        target: ``{"repo": owner/name, "kind": "issue"|"pull", "number": N}``.
        recipients: The logins the draft addresses.
        body: The body text.

    Raises:
        DraftError: Any refusal, naming the first reason found.
    """
    allowed = {_target_key(t["repo"], t["number"]): t for t in cfg["allowed_targets"]}
    if (not isinstance(target, dict) or set(target) != {"repo", "kind", "number"}
            or not isinstance(target["repo"], str) or not SLUG_RE.match(target["repo"])
            or target["kind"] not in TARGET_KINDS or isinstance(target["number"], bool)
            or not isinstance(target["number"], int)):
        raise DraftError("the target must be {repo, kind (issue|pull), number}")
    hit = allowed.get(_target_key(target["repo"], target["number"]))
    if hit is None or hit["kind"] != target["kind"]:
        raise DraftError(f"target {target['repo']} {target['kind']} {target['number']} is not in allowed_targets")
    if not isinstance(recipients, list) or not 1 <= len(recipients) <= MAX_RECIPIENTS:
        raise DraftError(f"a draft names 1 to {MAX_RECIPIENTS} recipients")
    permitted = {n.casefold() for n in cfg["allowed_recipients"]}
    for name in recipients:
        if not isinstance(name, str) or not LOGIN_RE.match(name) or name.casefold() not in permitted:
            raise DraftError(f"recipient {clean_line(name, 60)!r} is not in allowed_recipients")
    if not isinstance(body, str) or not body.strip():
        raise DraftError("the body is empty")
    if len(body.encode("utf-8")) > MAX_BODY_BYTES:
        raise DraftError(f"the body is larger than {MAX_BODY_BYTES} bytes")
    if clean_text(body, len(body)) != body:
        raise DraftError("the body holds control characters or bidirectional overrides")
    # Scanned as written and with HTML character references decoded (``&#64;`` renders as ``@``).
    for text in dict.fromkeys((body, html.unescape(body))):
        _check_mentions(text, {n.casefold() for n in recipients})
        _check_references(text, target["repo"], allowed)
    from agentteams.scan import scan_content

    findings = scan_content(body, "<collab-watch-draft>")
    if findings:
        raise DraftError(f"the content scanner flags the body ({findings[0].severity} {findings[0].category})")


def _check_mentions(body: str, recipients: set[str]) -> None:
    for m in MENTION_RE.finditer(body):
        if m.group(2):
            raise DraftError(f"the body mentions a team (@{m.group(1)}{m.group(2)}); mention recipients only")
        if m.group(1).casefold() not in recipients:
            raise DraftError(f"the body mentions @{m.group(1)}, who is not a recipient of this draft")


def _check_references(body: str, own_repo: str, allowed: dict[tuple[str, int], Any]) -> None:
    for m in XREF_RE.finditer(body):
        if m.group(3) is None or _target_key(f"{m.group(1)}/{m.group(2)}", int(m.group(3))) not in allowed:
            raise DraftError(f"the body references {m.group(0)!r}, which is not an allowed target")
    for m in URL_REF_RE.finditer(body):
        if _target_key(f"{m.group(1)}/{m.group(2)}", int(m.group(3))) not in allowed:
            raise DraftError(f"the body links to {clean_line(m.group(0), 200)!r}, which is not an allowed target")
    for m in BARE_REF_RE.finditer(body):
        if _target_key(own_repo, int(m.group(1))) not in allowed:
            raise DraftError(f"the body references {m.group(0)!r} in {own_repo}, which is not an allowed target")


def drafts_dir(cfg: dict[str, Any]) -> Path:
    """The config's drafts directory, created 0700 and refused inside a git worktree.

    Args:
        cfg: A validated config.

    Returns:
        The resolved directory.

    Raises:
        DraftError: ``drafts_dir`` isn't set, or the directory is refused.
    """
    if not cfg.get("drafts_dir"):
        raise DraftError("the config sets no drafts_dir")
    try:
        return check_state_dir(Path(cfg["drafts_dir"]))
    except (StateDirError, OSError) as exc:
        raise DraftError(f"drafts_dir refused: {exc}") from exc


def write_draft(cfg: dict[str, Any], target: dict[str, Any], recipients: list[str], body: str) -> Path:
    """Check a draft and write its read-only body and metadata.

    Args:
        cfg: A validated config.
        target: ``{"repo", "kind", "number"}``.
        recipients: The logins it addresses.
        body: The body text.

    Returns:
        The metadata file's path.

    Raises:
        DraftError: :func:`check_draft` refuses it, the drafts directory is refused, a draft of the same body
            exists, or it can't be written.
    """
    check_draft(cfg, target, recipients, body)
    data = body.encode("utf-8")
    digest = hashlib.sha256(data).hexdigest()
    directory = drafts_dir(cfg)
    meta = {"version": 1, "target": {"repo": target["repo"], "kind": target["kind"], "number": target["number"]},
            "recipients": list(recipients), "body_file": f"{digest}.body", "sha256": digest,
            "clearance_id": clearance_id(digest), "created": iso(utc_now())}
    for name in (f"{digest}.body", f"{digest}.json"):
        if os.path.lexists(directory / name):
            raise DraftError(f"a draft of this body already exists ({directory / name})")
    try:
        write_new_atomic(directory, f"{digest}.body", data, mode=0o400)
        return write_new_atomic(directory, f"{digest}.json",
                                (json.dumps(meta, indent=1, sort_keys=True) + "\n").encode("utf-8"), mode=0o400)
    except OSError as exc:
        raise DraftError(f"the draft can't be written: {exc}") from exc


def load_draft(cfg: dict[str, Any], meta_path: Path) -> tuple[dict[str, Any], str]:
    """Re-read a draft from the drafts directory, without following a symlink, and re-check its sha256 and policy.

    Args:
        cfg: A validated config.
        meta_path: The draft's metadata file; it must sit directly in the config's ``drafts_dir``.

    Returns:
        ``(metadata, body)``, both re-checked.

    Raises:
        DraftError: The file is outside the drafts directory, a symlink, malformed, its body's sha256 differs from
            the metadata, or :func:`check_draft` now refuses it.
    """
    directory = drafts_dir(cfg)
    meta_path = Path(meta_path)
    if meta_path.parent.resolve() != directory or not meta_path.name.endswith(".json"):
        raise DraftError(f"{meta_path} is not a draft's metadata in drafts_dir ({directory})")
    try:
        meta = json.loads(read_regular_nofollow(directory / meta_path.name, MAX_META_BYTES).decode("utf-8"))
    except (OSError, ValueError) as exc:
        raise DraftError(f"{meta_path}: {exc}") from exc
    if not isinstance(meta, dict) or set(meta) != {"version", "target", "recipients", "body_file", "sha256",
                                                   "clearance_id", "created"} or meta["version"] != 1:
        raise DraftError(f"{meta_path}: not a version-1 draft")
    digest = meta["sha256"]
    if (clearance_id(digest) != meta["clearance_id"] or meta["body_file"] != f"{digest}.body"
            or meta_path.name != f"{digest}.json"):
        raise DraftError(f"{meta_path}: its sha256, clearance id and file names disagree")
    try:
        data = read_regular_nofollow(directory / meta["body_file"], MAX_BODY_BYTES)
        body = data.decode("utf-8")
    except (OSError, ValueError) as exc:
        raise DraftError(f"the draft's body can't be read: {exc}") from exc
    if hashlib.sha256(data).hexdigest() != digest:
        raise DraftError("the draft's body no longer matches its sha256")
    check_draft(cfg, meta["target"], meta["recipients"], body)
    return meta, body
