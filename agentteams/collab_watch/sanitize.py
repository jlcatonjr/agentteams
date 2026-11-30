"""sanitize.py — the one sanitizer for text collab-watch did not write (@security SEC-2026-11-30-collab-watch-design, 7).

Everything a coauthor or GitHub controls (titles, bodies, a helper's stderr) passes through :func:`clean_text` before
it is stored, and is stored only under a key ending in ``_untrusted`` (:func:`untrusted_fields`). Text under those keys
is data (C-4): it never reaches a notification, a tracking issue or a draft. :func:`md_untrusted` is the only way it
enters the Markdown inbox, and it can't form a link, an image, HTML or a table cell break there.

Integrity-pinned. Stdlib only.
"""

from __future__ import annotations

import html
import re
from collections.abc import Mapping

#: The default bound on one stored field, in characters.
MAX_FIELD = 500
#: The bound on a stored body (a commit message, an issue or comment body).
MAX_BODY = 4000
#: The suffix every key holding untrusted text carries.
UNTRUSTED_SUFFIX = "_untrusted"

# C0 controls except tab and newline, DEL, C1 controls, and the bidirectional overrides and isolates that can
# make stored text read differently from its bytes.
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u200e\u200f\u202a-\u202e\u2066-\u2069]")
#: Markdown punctuation that can open a link, an image, emphasis, code, a heading or a table cell.
_MD_SPECIAL_RE = re.compile(r"([\\`*_\[\]()!#|~{}+<>-])")


def clean_text(value: object, limit: int = MAX_FIELD) -> str:
    """Bound and strip a string that came from outside collab-watch.

    Args:
        value: Any value; ``None`` becomes ``""`` and anything else is ``str()``-ed.
        limit: The largest number of characters kept.

    Returns:
        The text without control characters (tab and newline are kept) or bidirectional overrides, cut to
        *limit* characters.

    Raises:
        Nothing.
    """
    text = "" if value is None else str(value)
    return _CONTROL_RE.sub("", text)[: max(0, int(limit))]


def clean_line(value: object, limit: int = MAX_FIELD) -> str:
    """:func:`clean_text` folded onto one line (tabs and newlines become spaces).

    Args:
        value: Any value.
        limit: The largest number of characters kept.

    Returns:
        One line of cleaned text.

    Raises:
        Nothing.
    """
    return " ".join(clean_text(value, limit).split())


def untrusted_fields(fields: Mapping[str, object], *, limit: int = MAX_FIELD,
                     body_keys: frozenset[str] = frozenset({"body"})) -> dict[str, str]:
    """Clean each field and store it under ``<key>_untrusted``.

    Args:
        fields: Field name to raw value, such as ``{"title": ..., "body": ...}``.
        limit: The bound for ordinary fields.
        body_keys: Fields bounded by :data:`MAX_BODY` instead.

    Returns:
        A new mapping whose every key ends in :data:`UNTRUSTED_SUFFIX`.

    Raises:
        Nothing.
    """
    out: dict[str, str] = {}
    for key, value in fields.items():
        bound = MAX_BODY if key in body_keys else limit
        out[f"{key}{UNTRUSTED_SUFFIX}"] = clean_text(value, bound)
    return out


def is_untrusted_key(key: str) -> bool:
    """True when *key* names a field holding untrusted text.

    Args:
        key: A record key.

    Returns:
        Whether it ends in :data:`UNTRUSTED_SUFFIX`.

    Raises:
        Nothing.
    """
    return key.endswith(UNTRUSTED_SUFFIX)


def md_untrusted(value: object, limit: int = 120) -> str:
    """Render untrusted text as inert Markdown for one table cell.

    HTML is escaped, every Markdown punctuation mark that could open a link, an image, code or a cell break is
    backslash-escaped, and the shapes GitHub-flavoured Markdown autolinks (``scheme://``, ``www.``, an address
    with ``@``) are broken with character references, so no link or image can render from the text.

    Args:
        value: The untrusted value.
        limit: The largest number of source characters kept.

    Returns:
        One escaped line.

    Raises:
        Nothing.
    """
    text = html.escape(clean_line(value, limit), quote=False)
    text = text.replace("&", "\x00")  # keep the entities html.escape made out of the escaping below
    text = _MD_SPECIAL_RE.sub(r"\\\1", text)
    text = text.replace("\x00", "&")
    text = text.replace(":", "&#58;").replace("@", "&#64;")
    return re.sub(r"(?i)www\.", "www&#46;", text)


def md_cell(value: object, limit: int = 160) -> str:
    """Render a deterministic value (a slug, an id, a kind) for one table cell, with ``|`` escaped.

    Args:
        value: A value collab-watch built from validated parts.
        limit: The largest number of characters kept.

    Returns:
        One line with ``|`` and backslashes escaped.

    Raises:
        Nothing.
    """
    return clean_line(value, limit).replace("\\", "\\\\").replace("|", "\\|")
