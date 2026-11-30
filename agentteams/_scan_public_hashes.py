"""Public-hash exemptions for :mod:`agentteams.scan`'s entropy detector (#460).

The context-free high-entropy detector in :func:`agentteams.scan._check_line` raised
``credential``/high findings on two kinds of **public** value, turning ordinary repositories
into a HALT verdict:

* npm/yarn **Subresource Integrity** hashes in lockfile ``integrity`` values (one package-lock
  produced 104 high findings);
* the full **commit SHA** in a public ``https://github.com/<owner>/<repo>/commit/<sha>`` URL
  (about one in eight 40-hex SHAs clears the entropy threshold).

:func:`check_public_hash_exemption` suppresses exactly those tokens. It is bound to the token's
span and to its position in a recognised form, never to the line and never to a path glob
alone, so every other token on the same line (a minified lockfile is a single line) is still
scanned. Split out of ``scan.py`` to keep that module under the CH-07 line ceiling; it is an
integrity-pinned enforcement module in its own right because it narrows a credential detector.

It also holds the later exemptions of the same kind: labelled git object ids, SSH key fingerprints, and the body
of a PEM ``PUBLIC KEY`` block that decodes as a public key (:func:`public_key_body_spans`).
"""

from __future__ import annotations

import base64
import re
from collections.abc import Callable, Sequence

#: Lockfiles whose ``integrity`` values are SRI hashes written by the package manager and
#: checked by it on install. Matched on the basename; the basename alone exempts nothing.
SRI_LOCKFILE_NAMES = frozenset({"package-lock.json", "npm-shrinkwrap.json", "yarn.lock"})

#: One SRI item, the base64 body length bound to the algorithm's digest size (sha1 20 B -> 28
#: chars, sha256 32 B -> 44, sha384 48 B -> 64, sha512 64 B -> 88, padding included). A secret
#: merely prefixed ``sha512-`` with any other length does not match.
_SRI_ITEM_RE = re.compile(
    r"(?:sha1-(?P<b1>[A-Za-z0-9+/]{27}=)"
    r"|sha256-(?P<b256>[A-Za-z0-9+/]{43}=)"
    r"|sha384-(?P<b384>[A-Za-z0-9+/]{64})"
    r"|sha512-(?P<b512>[A-Za-z0-9+/]{86}==))"
)

#: The value of a JSON ``"integrity"`` key (package-lock.json, npm-shrinkwrap.json). A value
#: holding a backslash escape does not match, so it is never exempted.
_JSON_INTEGRITY_RE = re.compile(r'"integrity"\s*:\s*"(?P<value>[^"\\]*)"')

#: A yarn.lock (v1) ``integrity`` field: the whole line is the field, quoted or bare.
_YARN_INTEGRITY_RE = re.compile(r'^\s*integrity\s+(?:"(?P<quoted>[^"\\]*)"|(?P<bare>\S+))\s*$')

#: A public GitHub commit URL whose last path segment is a full 40- or 64-hex SHA that does
#: not run on into further token characters.
_GITHUB_COMMIT_URL_RE = re.compile(
    r"https://github\.com/[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100}/commit/"
    r"(?P<sha>[0-9a-f]{64}|[0-9a-f]{40})(?![A-Za-z0-9+/=])"
)


#: A git object id or hex digest: exactly 40 (SHA-1) or 64 (SHA-256) lowercase hex characters. Git and
#: ``sha256sum``/``shasum`` print lowercase; an uppercase or mixed-case run is not exempted.
_GIT_HEX_RE = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")

#: The label that must sit immediately before the token (only spaces, ``=`` or ``:`` between) for it to be
#: read as a git object id or digest: a merge-pin flag, or a git/digest word. Case-insensitive.
_GIT_HEX_LABEL_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?:--match-head-commit|merged\s+as|commit|sha|sha1|sha-1|sha256|sha-256|digest|head|merge|tree|parent|tag|oid)"
    r"[ \t]*[=:]?[ \t]*$",
    re.IGNORECASE,
)


#: ``<label>=<hex>`` or ``<label>:<hex>`` read as one token by the sensitive-context matcher.
_JOINED_GIT_HEX_RE = re.compile(
    r"(?:--match-head-commit|commit|sha|sha1|sha-1|sha256|sha-256|digest|head|merge|tree|parent|tag|oid)"
    r"[=:](?P<hex>[0-9a-f]{40}|[0-9a-f]{64})",
    re.IGNORECASE,
)

#: An OpenSSH / git SSH key fingerprint as ``ssh-keygen -l`` and ``git tag -v`` print it: ``SHA256:`` then
#: exactly 43 unpadded base64 characters (a 32-byte digest).
_SSH_FINGERPRINT_BODY_RE = re.compile(r"[A-Za-z0-9+/]{43}")

def is_labelled_git_hash(line: str, start: int, end: int) -> bool:
    """True when ``line[start:end]`` is a git object id or hex digest introduced by a git/digest label.

    Security-decision logs and release records cite commits (``--match-head-commit <sha>``, ``merged as
    <sha>``) and digests (``sha256 <hex>``); the entropy detector reported them (v1.2.0-rc.1 soak, 2026-11-16).
    The scanner applies this only on a line with no secret keyword: on a line that says "token", "secret" or
    "password", a labelled hex value is still reported, as before (IM @security, 2026-11-16).

    The exemption is bound to the token span, never the line: the token must be exactly 40 or 64 lowercase hex
    characters, and the text before it must end with a label from :data:`_GIT_HEX_LABEL_RE`. A bare hex run
    with no such label is still reported, because some credentials are 40-hex (older GitHub OAuth tokens).

    Accepted residue (Rule 12): a secret that is itself exactly 40 or 64 lowercase hex characters, written
    straight after one of these labels on a line with no secret keyword, is not reported. The label may not follow a
    letter, digit or ``_`` (``api_key_digest`` does not count), but may follow ``-`` or ``.``, so a label that ends a
    config key counts too: ``webhook-secret.digest: <64hex>`` or ``x-tag: <hex>``
    is exempt. ``digest``, ``tag``, ``head`` and ``merge`` are common words; that is the price of reading logs.

    Args:
        line: The line being scanned.
        start: Start offset of the candidate token in ``line``.
        end: End offset of the candidate token in ``line``.

    Returns:
        True to suppress the entropy or secret-context finding for this token; False to report it.
    """
    token = line[start:end]
    hex_at = start
    if _GIT_HEX_RE.fullmatch(token) is None:
        # The sensitive-context matcher reads ``--match-head-commit=<sha>`` as one token: accept it only when the
        # token is exactly a label, one ``=`` or ``:``, then the hex, so nothing else in the token is waved through.
        joined = _JOINED_GIT_HEX_RE.fullmatch(token)
        if joined is None:
            return False
        hex_at = start + joined.start("hex")
    return _GIT_HEX_LABEL_RE.search(line[:hex_at]) is not None


def sri_body_spans(line: str, filepath: str) -> list[tuple[int, int]]:
    """Return the spans of SRI base64 bodies inside a lockfile ``integrity`` value.

    Args:
        line: One line of the file.
        filepath: The file's path; only its basename is consulted.

    Returns:
        ``(start, end)`` offsets into ``line``, one per SRI item body. Empty unless the basename
        is a known lockfile and **every** space-separated item of the value is a well-formed
        SRI item: a value with any stray item exempts nothing.
    """
    name = filepath.replace("\\", "/").rsplit("/", 1)[-1]
    if name not in SRI_LOCKFILE_NAMES:
        return []
    values: list[tuple[int, str]] = []
    if name == "yarn.lock":
        match = _YARN_INTEGRITY_RE.fullmatch(line)
        if match is not None:
            group = "quoted" if match.group("quoted") is not None else "bare"
            values.append((match.start(group), match.group(group)))
    else:
        values.extend((m.start("value"), m.group("value")) for m in _JSON_INTEGRITY_RE.finditer(line))
    spans: list[tuple[int, int]] = []
    for offset, value in values:
        items: list[tuple[int, int]] = []
        position = offset
        for part in value.split(" "):
            item = _SRI_ITEM_RE.fullmatch(part)
            if item is None:
                items = []
                break
            body = next(g for g in ("b1", "b256", "b384", "b512") if item.group(g) is not None)
            items.append((position + item.start(body), position + item.end(body)))
            position += len(part) + 1
        spans.extend(items)
    return spans


def check_public_hash_exemption(
    line: str,
    filepath: str,
    start: int,
    end: int,
    is_opaque_segment: Callable[[str], bool],
) -> bool:
    """True when the high-entropy token at ``line[start:end]`` is a known public hash (#460).

    * **SRI:** the token is exactly the base64 body of an SRI item in a lockfile ``integrity``
      value (see :func:`sri_body_spans`).
    * **Commit URL:** the token ends exactly at the 40/64-hex SHA that is the last segment of
      ``https://github.com/<owner>/<repo>/commit/<sha>``. The scanner reads
      ``com/<owner>/<repo>/commit/<sha>`` as one token, so every other ``/`` segment is
      re-tested with ``is_opaque_segment``; a secret in the owner or repo segment still fires.

    Accepted residue (Rule 12): a secret that is itself shaped exactly like one of these public
    hashes, in exactly that position, is not reported. And a secret of 23 characters or fewer in a
    commit URL's owner or repo segment is not re-flagged, because ``is_opaque_segment`` (the same
    test :func:`agentteams.scan._looks_like_filesystem_path` applies) needs 24 or more.

    Args:
        line: The line being scanned.
        filepath: The file's path (the SRI form consults its basename).
        start: Start offset of the candidate token in ``line``.
        end: End offset of the candidate token in ``line``.
        is_opaque_segment: The scanner's own test for whether one segment, alone, is a
            high-entropy opaque token (passed in so the threshold has one source of truth).

    Returns:
        True to suppress the entropy finding for this token; False to report it.
    """
    if (start, end) in sri_body_spans(line, filepath):
        return True
    for url in _GITHUB_COMMIT_URL_RE.finditer(line):
        if url.end("sha") != end or not url.start() <= start <= url.start("sha"):
            continue
        return not any(is_opaque_segment(s) for s in line[start:url.start("sha")].split("/"))
    return False


def is_ssh_key_fingerprint(line: str, start: int, end: int) -> bool:
    """True when ``line[start:end]`` is the body of an SSH key fingerprint, ``SHA256:<43 base64>``.

    Security logs record release-signature checks (``Good "git" signature … key SHA256:IPdnLw…``); the 43-character
    base64 body clears the entropy bar (about 5 bits) and was reported as a high-severity secret, so the fleet
    snapshot guard refused every governed team's log (v1.2.0-rc.1 soak, 2026-11-16). A fingerprint is a public
    digest of a public key.

    Bound to the token span: the token must be exactly 43 characters of unpadded base64, the 7 characters before it
    must be ``SHA256:`` (as ssh-keygen and git print it, case-sensitive), and the next character must not continue a
    base64 run. A bare 43-character base64 value with no ``SHA256:`` label is still reported.

    Accepted residue (Rule 12): a secret that is itself 43 unpadded base64 characters, written straight after
    ``SHA256:``, is not reported.

    Args:
        line: The line being scanned.
        start: Start offset of the candidate token in ``line``.
        end: End offset of the candidate token in ``line``.

    Returns:
        True to suppress the finding for this token; False to report it.
    """
    if _SSH_FINGERPRINT_BODY_RE.fullmatch(line[start:end]) is None:
        return False
    if end < len(line) and (line[end].isalnum() or line[end] in "+/="):
        return False
    if start < 7 or line[start - 7:start] != "SHA256:":
        return False
    # ``key SHA256:…`` (git tag -v, ssh-keygen -l) is a cited fingerprint; ``api_key=SHA256:…`` is an assignment and
    # stays reported (IM @security, 2026-11-16).
    return start == 7 or line[start - 8].isspace() or line[start - 8] in "([{<\"'`"


def is_labelled_public_identifier(line: str, start: int, end: int) -> bool:
    """True when ``line[start:end]`` is a labelled git object id / digest or an SSH key fingerprint.

    The scanner's one call for both public-identifier exemptions (v1.2.0-rc.1 soak). It is applied only on a line
    with no secret keyword, like the #460 exemptions and the path guard (IM @security, 2026-11-16).

    Args:
        line: The line being scanned.
        start: Start offset of the candidate token in ``line``.
        end: End offset of the candidate token in ``line``.

    Returns:
        True to suppress the finding for this token; False to report it.
    """
    return is_labelled_git_hash(line, start, end) or is_ssh_key_fingerprint(line, start, end)


# --- PEM public keys --------------------------------------------------------------------------

_PEM_PUBLIC_BEGIN_RE = re.compile(r"(?P<pre>[+\- ]?[ \t]*)-----BEGIN PUBLIC KEY-----[ \t]*")
_PEM_PUBLIC_END = "-----END PUBLIC KEY-----"
_PEM_BODY_LINE_RE = re.compile(r"[A-Za-z0-9+/]{1,76}=?")
#: An Ed448 key is 92 base64 characters: two lines at the usual 64 per line.
_PEM_MAX_BODY_LINES = 4


def _fixed_key_pattern(spki_prefix_hex: str, key_bytes: int) -> str:
    """Regex for the base64 of one fixed-layout SubjectPublicKeyInfo: its 12-byte DER prefix, then the key."""
    prefix = base64.b64encode(bytes.fromhex(spki_prefix_hex)).decode()  # 12 bytes -> 16 characters, no padding
    free, rest = divmod((key_bytes * 8), 6)
    return re.escape(prefix) + "[A-Za-z0-9+/]{%d}" % (free + (1 if rest else 0)) + ("=" if rest else "")


#: The whole base64 body of a public key whose DER has one possible layout: every byte except the key itself is
#: fixed. Ed25519 and X25519 (32-byte key, 60 characters), Ed448 (57 bytes, 92) and X448 (56 bytes, 92). RSA and EC
#: keys are left out on purpose: their modulus and curve fields are variable-length and would carry kilobytes of
#: arbitrary text past the detector (@security review, 2026-11-29).
_PUBLIC_KEY_BODY_RE = re.compile("|".join((
    _fixed_key_pattern("302a300506032b6570032100", 32),  # Ed25519
    _fixed_key_pattern("302a300506032b656e032100", 32),  # X25519
    _fixed_key_pattern("3043300506032b6571033a00", 57),  # Ed448
    _fixed_key_pattern("3042300506032b656f033900", 56),  # X448
)))


def public_key_body_spans(lines: Sequence[str]) -> dict[int, tuple[int, int]]:
    """Find the body lines of PEM ``PUBLIC KEY`` blocks that hold an Ed25519, X25519, Ed448 or X448 public key.

    A verify key committed as ``<key-id>.pub.pem`` is public, but its base64 body clears the entropy bar and was
    reported as a high-severity secret, so every checked key-add stopped (reported from a consumer rollout,
    2026-11-29).

    A block counts only when all of this holds: a ``-----BEGIN PUBLIC KEY-----`` line, one to four base64 body
    lines and the matching ``END`` line, each alone on its line; every line of the block carries the same prefix
    (nothing, or one diff ``+``, ``-`` or space, then optional indentation); and the joined body is exactly the
    base64 of one of those four key types, whose encoding is fixed apart from the key bytes. The headers alone
    exempt nothing: an RSA or EC key, a certificate, a private key under public headers, any other base64 and an
    unterminated block are all still reported. ``PRIVATE KEY`` blocks are never read here.

    Accepted residue (Rule 12): text placed where the key bytes go is not reported. That is 43 base64-alphabet
    characters after the fixed 16-character prefix (Ed25519, X25519), 76 (Ed448) or 75 (X448): enough for a short
    secret written as is, or for a raw 32-byte private seed encoded in the key's place.

    Args:
        lines: The file's lines, without line endings.

    Returns:
        ``{1-based line number: (start, end)}`` for each body line, the offsets of the base64 run in that line.
    """
    spans: dict[int, tuple[int, int]] = {}
    for index, line in enumerate(lines):
        begin = _PEM_PUBLIC_BEGIN_RE.fullmatch(line)
        if begin is None:
            continue
        pre = begin.group("pre")
        block: dict[int, tuple[int, int]] = {}
        for number, body in enumerate(lines[index + 1:index + 2 + _PEM_MAX_BODY_LINES], start=index + 2):
            if not body.startswith(pre):
                break
            text = body[len(pre):].rstrip(" \t")
            if text == _PEM_PUBLIC_END:
                if _PUBLIC_KEY_BODY_RE.fullmatch("".join(lines[n - 1][a:b] for n, (a, b) in block.items())):
                    spans.update(block)
                break
            if _PEM_BODY_LINE_RE.fullmatch(text) is None:
                break
            block[number] = (len(pre), len(pre) + len(text))
    return spans

def is_public_key_body(line: str, start: int, end: int, span: tuple[int, int] | None) -> bool:
    """True when the token ``line[start:end]`` is exactly a verified public-key body line.

    Args:
        line: The line being scanned.
        start: Start offset of the candidate token in ``line``.
        end: End offset of the candidate token in ``line``.
        span: This line's entry from :func:`public_key_body_spans`, or None.

    Returns:
        True to suppress the finding for this token; False to report it. The token may also take in the single
        diff ``+`` before the body, which the entropy detector reads as a base64 character.
    """
    return span is not None and end == span[1] and start <= span[0] and line[start:span[0]] in ("", "+")


def is_public_identifier(line: str, start: int, end: int, public_key_span: tuple[int, int] | None = None) -> bool:
    """True when ``line[start:end]`` is a labelled public identifier or a verified public-key body line.

    The scanner's one call for the span-bound public-value exemptions that need no filename:
    :func:`is_labelled_public_identifier` and :func:`is_public_key_body`. Applied only on a line with no secret
    keyword.

    Args:
        line: The line being scanned.
        start: Start offset of the candidate token in ``line``.
        end: End offset of the candidate token in ``line``.
        public_key_span: This line's entry from :func:`public_key_body_spans`, or None.

    Returns:
        True to suppress the finding for this token; False to report it.
    """
    return is_labelled_public_identifier(line, start, end) or is_public_key_body(line, start, end, public_key_span)
