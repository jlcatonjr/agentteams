"""clock.py — collab-watch's one notion of time: UTC to the second, in GitHub's timestamp format. Stdlib only."""

from __future__ import annotations

import datetime as _dt
from typing import Any


def utc_now() -> _dt.datetime:
    """The current UTC time, to the second.

    Returns:
        An aware datetime.

    Raises:
        Nothing.
    """
    return _dt.datetime.now(_dt.UTC).replace(microsecond=0)


def iso(t: _dt.datetime) -> str:
    """Format a UTC time as GitHub does (``YYYY-MM-DDTHH:MM:SSZ``).

    Args:
        t: An aware datetime.

    Returns:
        The timestamp.

    Raises:
        Nothing.
    """
    return t.astimezone(_dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(s: str) -> _dt.datetime:
    """Parse a timestamp :func:`iso` wrote.

    Args:
        s: ``YYYY-MM-DDTHH:MM:SSZ``.

    Returns:
        An aware datetime.

    Raises:
        ValueError: Any other shape.
        TypeError: *s* isn't a string.
    """
    return _dt.datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=_dt.UTC)


def try_parse_iso(s: Any) -> _dt.datetime | None:
    """:func:`parse_iso`, or None for anything that isn't such a timestamp (a missing or corrupt state value).

    Args:
        s: Any value.

    Returns:
        The datetime, or None.

    Raises:
        Nothing.
    """
    try:
        return parse_iso(s)
    except (TypeError, ValueError):
        return None
