"""budget.py — the request budget, and the read errors and reply type.

@security SEC-2026-11-30-collab-watch-design, condition 10.

:class:`RequestBudget` is shared by every read of one run: a per-run request cap, a per-backend backoff, and the
anonymous backend's allowance of at most 60 requests an hour. A backoff starts on ``Retry-After``,
``X-RateLimit-Remaining: 0``, a 429, or a 403 whose JSON ``message`` is GitHub's rate-limit text. A 403 that is
none of those (a repository the token can't read) is not a rate limit: it fails only that read's source, never the
whole backend. Its state lives in the state file's ``rate`` section, so a backoff and the anonymous hour survive
between runs. Carved out of :mod:`agentteams.collab_watch.fetch`. Integrity-pinned. Stdlib only.
"""

from __future__ import annotations

import datetime as _dt
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from agentteams.collab_watch.clock import iso, try_parse_iso

#: The most unauthenticated requests GitHub allows an address in an hour.
ANONYMOUS_HOURLY_MAX = 60
#: Backoff after a rate limit that names no wait, and the longest backoff any header can ask for.
DEFAULT_BACKOFF_S = 300
MAX_BACKOFF_S = 3600
#: How much of a non-200 body is read for GitHub's rate-limit message (an error body is far smaller).
LIMIT_MESSAGE_SCAN = 64 << 10
#: GitHub's rate-limit messages: the primary limit, the secondary limit, and the older abuse-detection wording.
_LIMIT_MESSAGE_RE = re.compile(r"API rate limit exceeded|secondary rate limit|abuse detection mechanism",
                               re.IGNORECASE)


class FetchError(Exception):
    """A read failed; the source it belongs to fails for this run and nothing of it is applied."""


class NotSent(FetchError):
    """A write failed before anything reached GitHub (a refused target, a failed pin check); safe to retry."""


class RateLimited(FetchError):
    """A read refused by the budget, or answered with a rate limit; the backend backs off."""


@dataclass(frozen=True)
class Response:
    """One reply. ``body`` is set only for a 200; any other status carries no body.

    ``limit_message`` is True when a non-200 body's JSON ``message`` was GitHub's rate-limit text (the secondary
    limit can answer 403 with that message and no rate-limit header); the body itself is not kept.
    """

    status: int
    body: Any = None
    headers: Mapping[str, str] = field(default_factory=dict)
    limit_message: bool = False


def mentions_rate_limit(body: Any) -> bool:
    """Whether a non-200 reply's JSON ``message`` is GitHub's rate-limit text.

    Only the ``message`` field is read: ``documentation_url`` and every other field are ignored, so a plain 403 whose
    docs link mentions rate limits never backs a backend off. Fail-safe: a body that isn't a JSON object with a
    string ``message`` (unparseable, oversized, another shape) is not a rate limit.

    Args:
        body: The raw bytes or text of the body, or its parsed JSON.

    Returns:
        True when the message names a rate limit.

    Raises:
        Nothing.
    """
    if isinstance(body, (bytes, bytearray, str)):
        if len(body) > LIMIT_MESSAGE_SCAN:
            return False
        try:
            body = json.loads(body)
        except ValueError:
            return False
    message = body.get("message") if isinstance(body, dict) else None
    return isinstance(message, str) and _LIMIT_MESSAGE_RE.search(message[:1000]) is not None


class RequestBudget:
    """The run's request budget: a per-run cap, per-backend backoff, and the anonymous hourly allowance.

    ``rate`` is the state's ``rate`` section, changed in place so the caller persists it: ``backoff_until`` maps a
    backend to the time it may be asked again, and ``anonymous`` lists the times of recent anonymous requests.
    """

    def __init__(self, rate: dict[str, Any], now: _dt.datetime, *, max_per_run: int,
                 anonymous_per_hour: int = ANONYMOUS_HOURLY_MAX) -> None:
        """Set up the budget.

        Args:
            rate: The state's ``rate`` section.
            now: The run's time.
            max_per_run: The most requests this run may make.
            anonymous_per_hour: The anonymous allowance, at most :data:`ANONYMOUS_HOURLY_MAX`.

        Raises:
            TypeError: *rate* isn't a dict or *now* isn't an aware datetime.
            ValueError: A cap isn't a positive integer.
        """
        if not isinstance(rate, dict):
            raise TypeError("rate must be the state's rate section (a dict)")
        if not isinstance(now, _dt.datetime) or now.tzinfo is None:
            raise TypeError("now must be an aware datetime")
        for name, value in (("max_per_run", max_per_run), ("anonymous_per_hour", anonymous_per_hour)):
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{name} must be a positive integer")
        self.rate, self.now, self.max_per_run = rate, now, max_per_run
        self.anonymous_per_hour = min(anonymous_per_hour, ANONYMOUS_HOURLY_MAX)
        self.used = 0
        rate.setdefault("backoff_until", {})
        cutoff = now - _dt.timedelta(hours=1)
        rate["anonymous"] = [t for t in rate.get("anonymous", []) if _parses_after(t, cutoff)]

    def take(self, backend: str) -> None:
        """Spend one request, or refuse it.

        Args:
            backend: The backend's name.

        Raises:
            RateLimited: The run's cap is spent, the backend is backing off, or the anonymous hour is spent.
        """
        until = self.rate["backoff_until"].get(backend)
        if until and _parses_after(until, self.now):
            raise RateLimited(f"{backend} is backing off until {until}")
        if self.used >= self.max_per_run:
            raise RateLimited(f"the per-run cap of {self.max_per_run} requests is spent")
        if backend == "anonymous":
            if len(self.rate["anonymous"]) >= self.anonymous_per_hour:
                raise RateLimited(f"the anonymous allowance of {self.anonymous_per_hour} requests an hour is spent")
            self.rate["anonymous"].append(iso(self.now))
        self.used += 1

    def observe(self, backend: str, response: Response, source: str = "") -> None:
        """Back off when a reply asks for it.

        ``Retry-After`` or ``X-RateLimit-Remaining: 0`` on any reply starts a backoff. A 429 is always a rate limit.
        A 403 is one only when it carries one of those headers or its body says so (:func:`mentions_rate_limit`);
        any other 403 is returned like any non-200, so it fails only the source that asked.

        Args:
            backend: The backend's name.
            response: The reply.
            source: The repository whose read got the reply; the error names it, so a run's errors say which
                repository started the backoff.

        Raises:
            RateLimited: The reply is a 429, or a 403 that is a rate limit.
        """
        h = response.headers if isinstance(response.headers, Mapping) else {}
        retry, remaining = h.get("retry-after"), h.get("x-ratelimit-remaining")
        exhausted = isinstance(remaining, str) and remaining.strip() == "0"
        wait = None
        if _digits(retry):
            wait = int(retry)
        elif exhausted:
            reset = h.get("x-ratelimit-reset", "")
            wait = int(reset) - int(self.now.timestamp()) if _digits(reset) else DEFAULT_BACKOFF_S
        limited = response.status == 429 or (response.status == 403 and (
            retry is not None or exhausted or response.limit_message is True))
        if wait is None and limited:
            wait = DEFAULT_BACKOFF_S
        if wait is not None:
            wait = min(max(wait, 60), MAX_BACKOFF_S)
            self.rate["backoff_until"][backend] = iso(self.now + _dt.timedelta(seconds=wait))
        if limited:
            raise RateLimited(f"{backend}: HTTP {response.status} rate limit on a read of "
                              f"{source or 'a repository'}; backing off the backend {wait} s")


def _digits(value: str | None) -> bool:
    return isinstance(value, str) and value.strip().isascii() and value.strip().isdigit()


def _parses_after(stamp: Any, t: _dt.datetime) -> bool:
    parsed = try_parse_iso(stamp)
    return parsed is not None and parsed > t
