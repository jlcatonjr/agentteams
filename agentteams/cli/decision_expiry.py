"""decision_expiry.py — an optional, signed ``expires_at`` on a security decision row.

A clearance can be meant for a window ("a single overwrite, valid for 24 hours"). Written in ``conditions`` that
limit was prose the gate never read. ``expires_at`` makes it a cell the gate enforces.

* It is the last entry of ``decision_log._OPTIONAL_SIGNED_AXES``: signed and chained only when non-empty, so every
  row without it keeps a byte-identical payload and every existing signature still verifies. In an unsigned log it
  is honoured unauthenticated, because an expiry only restricts.
* It applies to a ``PASS`` or ``CONDITIONAL PASS``. A HALT never expires (C-2) and a HALT-RETRACTED does not either;
  ``--sign-decision`` refuses the column on those verdicts.
* The value is an ISO-8601 timestamp with an explicit offset or ``Z``. A value without one, or one that does not
  parse, makes the row refuse (fail-closed). The gate compares it with the clock of the machine it runs on.
* The newest matching row decides, as for ``consumed``: an expired newest row refuses, and an older unexpired row
  never stands in for it.
* It is honoured wherever a row is treated as a live authorization: the destructive-action gate, the carry-over and
  sunset of a standing exception, the off state a spent one-shot relaxation left behind, a toolchain group's
  ``derives_from`` parent, and a vulnscan known entry's decision reference.

Carved into its own module because ``decision_log`` and ``security_gate`` sit near the module-size ceiling. It is
integrity-pinned: the gate and the signer import it.
"""

from __future__ import annotations

from datetime import UTC, datetime

#: The optional signed column holding a clearance's deadline.
EXPIRES_AT_FIELD = "expires_at"


def _now() -> datetime:
    """The current time (UTC): the one clock every expiry check here reads (tests replace it)."""
    return datetime.now(UTC)


def parse_deadline(value: str) -> datetime:
    """Parse an expiry: an ISO-8601 timestamp with an explicit UTC offset (``Z`` accepted).

    The one strict expiry parser for decision rows and waivers: a value without an offset is refused rather than
    read as UTC or compared with an aware time.

    Args:
        value: The cell's text.

    Returns:
        The aware datetime.

    Raises:
        ValueError: The value does not parse, or has no UTC offset.
    """
    text = (value or "").strip()
    parsed = datetime.fromisoformat(text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text)
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("it has no UTC offset (write Z or +HH:MM)")
    return parsed


def capped_by_expiry(when: datetime, row: dict[str, str]) -> datetime:
    """The earlier of *when* and *row*'s ``expires_at`` (*when* itself when the row has none).

    Used for the sunset a standing exception is registered with, so a clearance signed for a day does not stand for
    the gate's whole TTL.

    Args:
        when: The sunset otherwise used.
        row: The decision row it derives from.

    Returns:
        The capped sunset.

    Raises:
        ValueError: The row's ``expires_at`` is unreadable (the gate has already refused such a row).
    """
    value = (row.get(EXPIRES_AT_FIELD) or "").strip()
    return min(when, parse_deadline(value)) if value else when


def expiry_problem(row: dict[str, str], *, now: datetime | None = None) -> str | None:
    """Why *row*'s ``expires_at`` stops it clearing an action, or None when it is empty or still in the future.

    Args:
        row: A decision row.
        now: The reference time; defaults to the current time (UTC).

    Returns:
        ``"expired at <value>"``, ``"has an unreadable expires_at (...)"``, or None.
    """
    value = (row.get(EXPIRES_AT_FIELD) or "").strip()
    if not value:
        return None
    try:
        deadline = parse_deadline(value)
    except ValueError as exc:
        return f"has an unreadable {EXPIRES_AT_FIELD} ({value!r}: {exc}), so it cannot clear anything (fail-closed)"
    if deadline <= (now or _now()):
        return f"expired at {value} (by this machine's clock)"
    return None


def assert_unexpired(row: dict[str, str], *, action: str, now: datetime | None = None) -> None:
    """Raise when the newest clearance for *action* has expired or carries an unreadable ``expires_at``.

    Args:
        row: The clearance the gate selected (the newest matching row).
        action: The gate action id, for the message.
        now: The reference time; defaults to the current time (UTC).

    Raises:
        RuntimeError: The row's ``expires_at`` is past or unreadable. An older row is never tried in its place.
    """
    problem = expiry_problem(row, now=now)
    if problem is not None:
        raise RuntimeError(f"the newest clearance for '{action}' {problem}: record a new one (an older clearance "
                           "does not stand in for it)")


def spec_expiry_refusal(row: dict[str, str], *, now: datetime | None = None) -> str | None:
    """Why ``--sign-decision`` must not sign the ``expires_at`` a spec gives, or None (also when it gives none).

    Args:
        row: The row being signed.
        now: The reference time; defaults to the current time (UTC).

    Returns:
        The refusal sentence: ``expires_at`` on a verdict other than PASS / CONDITIONAL PASS, without a UTC offset,
        unparseable, or not in the future. None otherwise.
    """
    value = (row.get(EXPIRES_AT_FIELD) or "").strip()
    if not value:
        return None
    verdict = (row.get("verdict") or row.get("status") or "").strip().upper()
    if verdict not in {"PASS", "CONDITIONAL PASS"}:
        return (f"refusing to sign: {EXPIRES_AT_FIELD} applies only to a PASS or CONDITIONAL PASS, and this row is "
                f"{verdict or 'empty'} (a HALT never expires). The key was not read.")
    try:
        deadline = parse_deadline(value)
    except ValueError as exc:
        return (f"refusing to sign: {EXPIRES_AT_FIELD} {value!r} is not an ISO-8601 timestamp with a UTC offset "
                f"({exc}). The key was not read.")
    if deadline <= (now or _now()):
        return f"refusing to sign: {EXPIRES_AT_FIELD} {value} is not in the future. The key was not read."
    return None


__all__ = ["EXPIRES_AT_FIELD", "assert_unexpired", "capped_by_expiry", "expiry_problem", "parse_deadline",
           "spec_expiry_refusal"]
