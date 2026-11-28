"""The shared slug and safe-name checks.

Two spellings recur across the package: an agent slug (lower-case letters, digits and hyphens, not starting
with a hyphen) and a safe file-name stem (letters, digits, ``.``, ``_`` and ``-``, not starting with
punctuation). Both patterns carry no ``^``/``$`` anchors and are only ever applied with ``fullmatch``, so a
trailing newline is refused (``re.match`` with a ``$``-anchored pattern accepts ``"agent\\n"``). Integrity-pinned:
pinned gates import these checks.
"""
from __future__ import annotations

import re

__all__ = ["AGENT_SLUG_RE", "SAFE_NAME_RE", "is_agent_slug", "is_safe_name"]

#: An agent slug. Apply with ``fullmatch`` only.
AGENT_SLUG_RE = re.compile(r"[a-z0-9][a-z0-9-]*")
#: A safe file-name stem (CAI and canonical slugs). Apply with ``fullmatch`` only.
SAFE_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


def is_agent_slug(value: object, *, max_len: int | None = None) -> bool:
    """Return whether ``value`` is a whole agent slug.

    Args:
        value: The candidate; anything but a ``str`` is refused.
        max_len: The longest slug accepted, or ``None`` for no cap.

    Returns:
        True when the whole string is a slug within the cap.
    """
    return isinstance(value, str) and bool(AGENT_SLUG_RE.fullmatch(value)) \
        and (max_len is None or len(value) <= max_len)


def is_safe_name(value: object) -> bool:
    """Return whether ``value`` is a whole safe file-name stem.

    Args:
        value: The candidate; anything but a ``str`` is refused.

    Returns:
        True when the whole string matches :data:`SAFE_NAME_RE`.
    """
    return isinstance(value, str) and bool(SAFE_NAME_RE.fullmatch(value))
