"""_coord_quarantine.py — setting aside Maildir messages that can never be rewritten, and telling their sender.

A claim and the TTL sweep both rewrite an envelope through a temporary file. Some envelopes can never
be rewritten: the file is not a JSON object, is nested too deeply, holds text UTF-8 cannot encode, or has
a name so long that the temporary name built from it exceeds the file system's limit. Left in ``new/``,
such a message fails again on every pass and blocks the queue, so it goes to ``quarantine/`` instead.
A real disk error (no space, I/O error) is not the message's fault and is never treated this way.
"""

from __future__ import annotations

import errno
import hashlib
import logging
from pathlib import Path
from typing import Any, Callable

_LOG = logging.getLogger(__name__)


def is_unusable(exc: BaseException) -> bool:
    """Return True when *exc* means the message itself can never be rewritten, however often it is retried.

    Args:
        exc: The error raised while reading or rewriting an envelope.

    Returns:
        True for a content error (``ValueError``, ``RecursionError``) or a file name that is too long
        (``ENAMETOOLONG``); False for anything else, such as a full or failing disk.

    Raises:
        Nothing.
    """
    if isinstance(exc, OSError):
        return exc.errno == errno.ENAMETOOLONG
    return isinstance(exc, (ValueError, RecursionError))


def _valid_or_blank(check: Callable[[str], str], value: str) -> str:
    """Return ``check(value)``, or ``""`` when *value* is blank or refused."""
    try:
        return check(value) if value else ""
    except ValueError:
        return ""


def _bounce_payload(payload: dict[str, Any], file_name: str) -> dict[str, Any]:
    """Return the fields a bounce needs from an untrusted *payload*, each one safe to write."""
    from agentteams import _coord_bus, coord

    text = {
        key: value.encode("utf-8", "replace").decode("utf-8").strip() if isinstance(value, str) else ""
        for key, value in ((k, payload.get(k)) for k in (
            "id", "from", "message_type", "subject", "handoff_id", "correlation_id", "from_agent", "to_agent"))
    }
    digest = hashlib.sha256(file_name.encode("utf-8", "surrogateescape")).hexdigest()[:16]
    return {
        **text,
        "id": _valid_or_blank(_coord_bus._validate_msg_id, text["id"]) or f"unnamed-{digest}",
        "correlation_id": _valid_or_blank(_coord_bus._validate_msg_id, text["correlation_id"]),
        "from_agent": _valid_or_blank(coord._validate_slug, text["from_agent"]),
        "to_agent": _valid_or_blank(coord._validate_slug, text["to_agent"]),
        "is_ack_reply": _coord_bus.is_ack_reply_envelope(payload),
    }


def set_aside_unusable(
    bus_dir: Path,
    *,
    team: str,
    msg_path: Path,
    payload: dict[str, Any],
    error: Exception,
    encryption: dict[str, Any] | None = None,
) -> dict[str, str] | None:
    """Quarantine the message at *msg_path* and send its sender one ``dlq-bounce``, when the sender is known.

    No bounce is sent when the envelope could not be read (the log line is then the only record), nor for a
    ``dlq-bounce``, an ack reply, a message the team sent itself, or a sender that is not a valid team, so
    bounces never loop. A bounce that cannot be sent is logged and changes nothing.

    Args:
        bus_dir: Maildir bus root.
        team: Validated slug of the team whose message it is.
        msg_path: The message file, in ``new/`` or ``cur/``.
        payload: The envelope as read, or ``{}`` when it could not be read.
        error: Why the message is unusable (only its type is logged or sent, never message text).
        encryption: Optional encryption configuration for the bounce.

    Returns:
        ``{"bounced_to", "bounce_msg_id"}`` when a bounce was sent, else ``None``.

    Raises:
        OSError: If the file cannot be moved to ``quarantine/``.
    """
    from agentteams import _coord_backend, _coord_bus, _coord_notify

    why = "its file name is too long" if isinstance(error, OSError) else f"unusable content, {type(error).__name__}"
    _LOG.warning("quarantining unusable message %r for %s: %s", msg_path.name, team, why)
    _coord_bus.quarantine_message(bus_dir, team=team, msg_path=msg_path)
    bounce = _coord_backend._maybe_enqueue_dlq_bounce(
        bus_dir, team=team, payload=_bounce_payload(payload, msg_path.name), reason=why,
        encryption=encryption, bucket="quarantine",
    )
    _coord_notify.refresh_quietly(bus_dir, (team, bounce["bounced_to"] if bounce else ""))
    return bounce
