"""drafts.py — notice drafts: a read-only body plus metadata, checked against the operator's allowlists.

A draft is what an agent may prepare and the operator may later send (:mod:`agentteams.collab_watch.send`). Writing
one sends nothing. :func:`write_draft` writes ``<digest>.body`` (0400) and ``<digest>.json`` (0400) into the config's
``drafts_dir``. The metadata names the target, the recipients, the body's sha256, and the clearance id
``collab-send:<digest>`` an ``@security`` PASS must name before the draft can be sent. The digest
(:func:`clearance_digest`) covers a canonical encoding of the body's sha256, the target repository, kind and number,
and the sorted recipients, so editing any of them in the metadata changes the id and the PASS no longer applies
(SEC-2026-11-30-collab-watch-send-impl, 2).

:func:`check_draft` is the one policy check, run when the draft is written and again at send time. It refuses
(@security SEC-2026-11-30-collab-watch-design, notify drafts):

* a target not in ``allowed_targets``, or a recipient not in ``allowed_recipients`` (or named twice);
* an ``@mention`` of anyone who isn't one of the draft's recipients (a team mention is always refused);
* a reference to an issue or pull request other than an allowed target: ``owner/repo#N``, ``owner/repo@SHA``, and a
  bare ``#N`` or ``GH-N`` (read against the draft's own repository) unless a word character is glued to its front;
* any ``github.com`` URL (any subdomain, such as ``api.`` or ``gist.``, any scheme or none, any case, any path) that
  isn't exactly an allowed target's ``/OWNER/REPO/(issues|pull)/N`` page, optionally with a trailing ``/`` or a
  ``#fragment`` (IM open item 3);
* a link target that isn't absolute (#681): a Markdown inline link or reference definition (anywhere, so prose
  shaped like ``[x]: y`` too), or an HTML URL attribute (``href``, ``src``, each ``srcset`` candidate and the like),
  whose target is anything but an ``http://``, ``https://`` or ``mailto:`` URL or a bare ``#fragment`` (an empty
  target is refused). GitHub resolves ``/owner/repo/issues/N``, ``//host/path``, ``https:/path``, ``../pull/N`` and a
  bare ``N`` against the comment's own page, so each could reach an issue the checks above never see;
* a body ``agentteams.scan.scan_content`` flags, or one holding control characters or bidirectional overrides (the
  text the operator reviews must be the bytes that are posted).

The mention and reference checks run on the body as written and again after HTML character references and
percent-encoding are decoded, repeatedly, until it stops changing. Integrity-pinned. Stdlib only.
"""

from __future__ import annotations

import hashlib
import html
import json
import os
import re
import urllib.parse
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from agentteams.atomicio import read_regular_nofollow, write_new_atomic
from agentteams.collab_watch.clock import iso, utc_now
from agentteams.collab_watch.config import (
    LOGIN_RE,
    LOGIN_TEXT,
    REPO_TEXT,
    SHA256_RE,
    SLUG_RE,
    TARGET_KINDS,
)
from agentteams.collab_watch.sanitize import clean_line, clean_text
from agentteams.collab_watch.state import StateDirError, check_state_dir

#: The clearance-id family a send is cleared under: ``collab-send:<digest>``.
CLEARANCE_FAMILY = "collab-send"
#: GitHub refuses a comment longer than 65536 characters; stay well inside it.
MAX_BODY_BYTES = 60_000
MAX_META_BYTES = 64 << 10
MAX_RECIPIENTS = 20
META_KEYS = frozenset({"version", "target", "recipients", "body_file", "body_sha256", "clearance_sha256",
                       "clearance_id", "created"})

#: ``@login`` or ``@org/team``. Only a word character before the ``@`` (an e-mail address) stops a match: anything
#: else that might be a mention is treated as one.
MENTION_RE = re.compile(rf"(?<![A-Za-z0-9_])@({LOGIN_TEXT})(/[A-Za-z0-9._-]+)?")
#: ``owner/repo#N`` and ``owner/repo@SHA``, wherever they occur (no boundary is required, so more is refused).
XREF_RE = re.compile(rf"({LOGIN_TEXT})/({REPO_TEXT})(?:#(\d+)|@[0-9a-fA-F]{{7,40}}\b)")
#: A bare ``#N`` or ``GH-N`` not glued to a preceding word character; GitHub reads it against the comment's repository.
BARE_REF_RE = re.compile(r"(?<![A-Za-z0-9_])(?:#|[Gg][Hh]-)(\d+)")
#: Any ``github.com`` host (``www.``, ``api.``, ``gist.`` and the rest), with whatever path follows it.
GITHUB_URL_RE = re.compile(r"(?i)(?<![a-z0-9-])((?:[a-z0-9-]+\.)*github\.com)(?![a-z0-9-])([^\s<>()\[\]{}\"'`|\\]*)")
#: The only github.com path a draft may link to: an allowed target's issue or pull page.
ALLOWED_URL_PATH_RE = re.compile(rf"(?i)^/({LOGIN_TEXT})/({REPO_TEXT})/(?:issues|pull)/(\d+)/?(?:#[A-Za-z0-9_-]*)?\Z")
_ALLOWED_URL_HOSTS = frozenset({"github.com", "www.github.com"})
#: Markdown link targets: an inline link ``](target``, and a reference definition's ``]: target`` wherever it
#: occurs (in a quote or a list item, after a multi-line or escaped label, or with the target on the next line), each
#: captured up to its first space or closing delimiter. Prose that happens to match is refused too.
MD_LINK_TARGET_RES = (
    re.compile(r"\]\(\s*<?([^\s)>]*)"),
    re.compile(r"\]:[ \t]*(?:\n[ \t>]*)?<?([^\s>]*)"),
)
#: A tag-like run for the fallback scan: from ``<`` to the next ``>`` outside quotes, or the end of the body. It reads
#: every tag wherever it sits (in a comment, ``<xmp>`` or ``<style>`` too), so it doesn't depend on the parser.
HTML_TAG_RE = re.compile(r"""(?i)<[a-z](?:[^>"']|"[^"]*"?|'[^']*'?)*>?""")
#: URL-valued HTML attributes; ``srcset`` holds a comma-separated list of candidates.
URL_ATTRS = frozenset({"href", "src", "srcset", "action", "formaction", "cite", "poster", "background", "longdesc",
                       "data", "xlink:href"})
#: A URL-valued attribute in a tag-like run (quoted, single-quoted, unclosed or bare value): the fallback reading.
URL_ATTR_RE = re.compile(r"(?i)(?<![a-z0-9_:-])(href|src|srcset|action|formaction|cite|poster|background|longdesc"
                         r"|data|xlink:href)\s*=\s*(?:\"([^\"]*)\"?|'([^']*)'?|([^\s>]*))")
#: The only link targets a draft may use: an absolute web or mail URL, or a fragment of the comment's own page.
ABSOLUTE_TARGET_RE = re.compile(r"(?i)^(?:https?://(?![/\\])|mailto:|#)")
_TRAILING_PUNCT = ".,;:!?*_~"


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


def clearance_digest(target: dict[str, Any], recipients: list[str], body: bytes) -> str:
    """The digest a send's clearance names: a canonical encoding of the body, the target and the recipients.

    Args:
        target: ``{"repo", "kind", "number"}``.
        recipients: The logins the draft addresses.
        body: The body's bytes.

    Returns:
        The sha256 hex digest of the canonical JSON ``{"body_sha256", "kind", "number", "recipients" (lower-cased,
        sorted), "repo" (lower-cased), "v": 1}``.

    Raises:
        Nothing.
    """
    canon = {"v": 1, "body_sha256": hashlib.sha256(body).hexdigest(), "repo": str(target["repo"]).lower(),
             "kind": target["kind"], "number": target["number"], "recipients": sorted(r.lower() for r in recipients)}
    return hashlib.sha256(json.dumps(canon, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def _variants(body: str) -> list[str]:
    """The body, then with HTML character references and percent-encoding decoded, until it stops changing."""
    out = [body]
    for _ in range(8):
        nxt = urllib.parse.unquote(html.unescape(out[-1]))
        if nxt == out[-1]:
            break
        out.append(nxt)
    return out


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
    if len({n.casefold() for n in recipients}) != len(recipients):
        raise DraftError("a recipient is named twice")
    if not isinstance(body, str) or not body.strip():
        raise DraftError("the body is empty")
    if len(body.encode("utf-8")) > MAX_BODY_BYTES:
        raise DraftError(f"the body is larger than {MAX_BODY_BYTES} bytes")
    if clean_text(body, len(body)) != body:
        raise DraftError("the body holds control characters or bidirectional overrides")
    variants = _variants(body)
    for text in variants:
        _check_mentions(text, {n.casefold() for n in recipients})
    for text in variants:
        _check_references(text, target["repo"], allowed)
        _check_link_targets(text)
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
    for m in GITHUB_URL_RE.finditer(body):
        host, path = m.group(1).lower(), m.group(2).rstrip(_TRAILING_PUNCT)
        ok = host in _ALLOWED_URL_HOSTS and ALLOWED_URL_PATH_RE.match(path)
        if not ok or _target_key(f"{ok.group(1)}/{ok.group(2)}", int(ok.group(3))) not in allowed:
            raise DraftError(f"the body links to {clean_line(m.group(0), 200)!r}, which is not exactly an allowed "
                             "target's issue or pull request page")
    for m in BARE_REF_RE.finditer(body):
        if _target_key(own_repo, int(m.group(1))) not in allowed:
            raise DraftError(f"the body references {m.group(0)!r} in {own_repo}, which is not an allowed target")


class _UrlAttrs(HTMLParser):
    """Collect URL attribute values the way a browser's tokenizer reads them (a ``>`` inside quotes stays inside)."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.values: list[tuple[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.values += [(name, value or "") for name, value in attrs if name in URL_ATTRS]

    handle_startendtag = handle_starttag


def _attr_targets(name: str, value: str) -> list[str]:
    if name.lower() == "srcset":   # each candidate is "URL [descriptor]"
        return [c.split()[0] if c.split() else "" for c in value.split(",")]
    return [value.strip()]


def _check_link_targets(body: str) -> None:
    targets = [m.group(1) for pattern in MD_LINK_TARGET_RES for m in pattern.finditer(body)]
    parser = _UrlAttrs()
    try:
        parser.feed(body)
        parser.close()
    except (AssertionError, ValueError) as exc:   # html.parser on markup it can't read (its internal asserts)
        raise DraftError(f"the body's HTML can't be read ({type(exc).__name__}); simplify it") from exc
    attrs = list(parser.values)
    # A second, regex reading: an unclosed tag, or one the parser skips (inside a comment it reads differently from
    # HTML5, or inside <script>, <style>, <xmp> or <noembed>).
    for tag in HTML_TAG_RE.finditer(body):
        for m in URL_ATTR_RE.finditer(tag.group(0)):
            attrs.append((m.group(1), next(g for g in m.groups()[1:] if g is not None)))
    targets += [t for name, value in attrs for t in _attr_targets(name, value)]
    for target in targets:
        if not ABSOLUTE_TARGET_RE.match(target):
            raise DraftError(f"the body links to {clean_line(target, 200)!r}, which isn't an absolute URL: GitHub "
                             "resolves it against the comment's page; link the full https:// URL")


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
    target = {"repo": target["repo"], "kind": target["kind"], "number": target["number"]}
    digest = clearance_digest(target, recipients, data)
    directory = drafts_dir(cfg)
    meta = {"version": 1, "target": target, "recipients": list(recipients), "body_file": f"{digest}.body",
            "body_sha256": hashlib.sha256(data).hexdigest(), "clearance_sha256": digest,
            "clearance_id": clearance_id(digest), "created": iso(utc_now())}
    for name in (f"{digest}.body", f"{digest}.json"):
        if os.path.lexists(directory / name):
            raise DraftError(f"this draft already exists ({directory / name})")
    try:
        write_new_atomic(directory, f"{digest}.body", data, mode=0o400)
        return write_new_atomic(directory, f"{digest}.json",
                                (json.dumps(meta, indent=1, sort_keys=True) + "\n").encode("utf-8"), mode=0o400)
    except OSError as exc:
        raise DraftError(f"the draft can't be written: {exc}") from exc


def load_draft(cfg: dict[str, Any], meta_path: Path) -> tuple[dict[str, Any], str, bytes]:
    """Re-read a draft from the drafts directory, without following a symlink, and re-check its digests and policy.

    Args:
        cfg: A validated config.
        meta_path: The draft's metadata file; it must sit directly in the config's ``drafts_dir``.

    Returns:
        ``(metadata, body, body bytes)``, all re-checked; the bytes are the ones that were hashed.

    Raises:
        DraftError: The file is outside the drafts directory, a symlink, malformed, its body's sha256 or its
            clearance digest disagrees with the metadata, or :func:`check_draft` now refuses it.
    """
    directory = drafts_dir(cfg)
    meta_path = Path(meta_path)
    if meta_path.parent.resolve() != directory or not meta_path.name.endswith(".json"):
        raise DraftError(f"{meta_path} is not a draft's metadata in drafts_dir ({directory})")
    try:
        meta = json.loads(read_regular_nofollow(directory / meta_path.name, MAX_META_BYTES).decode("utf-8"))
    except (OSError, ValueError) as exc:
        raise DraftError(f"{meta_path}: {exc}") from exc
    if (not isinstance(meta, dict) or set(meta) != META_KEYS or type(meta["version"]) is not int
            or meta["version"] != 1 or not isinstance(meta["clearance_sha256"], str)):
        raise DraftError(f"{meta_path}: not a version-1 draft")
    digest = meta["clearance_sha256"]
    if (clearance_id(digest) != meta["clearance_id"] or meta["body_file"] != f"{digest}.body"
            or meta_path.name != f"{digest}.json"):
        raise DraftError(f"{meta_path}: its clearance digest, clearance id and file names disagree")
    try:
        data = read_regular_nofollow(directory / meta["body_file"], MAX_BODY_BYTES)
        body = data.decode("utf-8")
    except (OSError, ValueError) as exc:
        raise DraftError(f"the draft's body can't be read: {exc}") from exc
    if hashlib.sha256(data).hexdigest() != meta["body_sha256"]:
        raise DraftError("the draft's body no longer matches its sha256")
    check_draft(cfg, meta["target"], meta["recipients"], body)
    if clearance_digest(meta["target"], meta["recipients"], data) != digest:
        raise DraftError("the draft's target, recipients or body no longer match its clearance digest")
    return meta, body, data
