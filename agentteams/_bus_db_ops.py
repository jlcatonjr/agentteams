"""_bus_db_ops.py — ``bus.db`` operations added for the dual-write (Phase 2, PR-3).

- :func:`mirror_envelope` / :func:`delete_mirrored` copy one Maildir envelope's current state into
  ``bus.db`` (or drop a quarantined one). The dual-write mirrors **state**, not operations: Maildir
  stays the source of truth, so a later mirror of the same id repairs an earlier failed one.
- :func:`claim_bus_db` is the one claim: it takes the ``agent`` filter, the claimer's identity and a
  clock override (:func:`agentteams._bus_db.claim_next_bus_db` calls it without them).
- :func:`reclaim_bus_db` returns expired leases to ``new`` (dead-letters them past
  ``max_attempts``) and then expires TTLs, with ``_coord_bus.reclaim_expired`` semantics.

Every function opens the database through :func:`agentteams._bus_db.open_bus_db`, so the C3
ancestor walk, the C8 ``exclusive`` refusal and the file-safety checks apply.
"""

from __future__ import annotations

import datetime as _dt
import json
import os
import time
from pathlib import Path
from typing import Any, Mapping

from agentteams import _bus_db
from agentteams._bus_db_rows import envelope_owner_json, owner_json
from agentteams._bus_db_schema import BUS_STATES
from agentteams._coord_bus import _V2_ROUTING_FIELDS, MIN_LEASE_SECONDS, _format_utc_iso, _parse_utc_iso, _validate_msg_id
from agentteams._coord_team_discovery import validate_team_slug

#: Envelope keys copied into the routing part of the row (validated by ``_bus_db._prepare_row``).
_V2_KEYS = ("correlation_id", "in_reply_to", "message_type", "priority", "expires_at", "not_before",
            "is_ack_reply", "artifacts", "to_agent", "from_agent", "to_instance", "from_instance", "ts")


def _epoch(iso: str) -> float | None:
    """Return the epoch seconds of an ISO-8601 UTC string, or None when it does not parse."""
    try:
        return _parse_utc_iso(iso, "timestamp").timestamp()
    except ValueError:
        return None


def _envelope_owner(envelope: Mapping[str, Any]) -> str | None:
    """Return the ``claimed_by`` column value of *envelope*; a malformed owner is an ``InvalidEnvelopeError``."""
    try:
        return envelope_owner_json(envelope.get("claimed_by"))
    except ValueError as exc:
        raise _bus_db.InvalidEnvelopeError(str(exc)) from exc


def envelope_to_row(envelope: Mapping[str, Any], *, state: str) -> dict[str, Any]:
    """Return the ``bus_messages`` row for a Maildir *envelope* sitting in bucket *state*.

    Args:
        envelope: A Maildir envelope as ``_coord_bus`` wrote it.
        state: Its Maildir bucket: one of ``new``, ``cur``, ``done``, ``dlq``.

    Returns:
        Column values, validated exactly as an enqueue validates them (ids, slugs, the v2 fields
        and, for an encrypted envelope, its ciphertext block and AAD-bound fields).

    Raises:
        ValueError: If *state* is not a ``bus.db`` state.
        agentteams._bus_db.InvalidEnvelopeError: If the envelope fails validation.
    """
    if state not in BUS_STATES:
        raise ValueError(f"state must be one of: {', '.join(BUS_STATES)}")
    try:  # non-string or malformed fields become InvalidEnvelopeError, never a stray TypeError
        row = _bus_db._prepare_row(
            recipient=str(envelope.get("to") or ""), sender=str(envelope.get("from") or ""),
            subject=str(envelope.get("subject") or ""), body=str(envelope.get("body") or ""),
            msg_id=str(envelope.get("id") or ""), encryption=envelope.get("encryption"),
            enc_version=envelope.get("enc_version"), v2={k: envelope.get(k) for k in _V2_KEYS},
            handoff_id=str(envelope.get("handoff_id") or ""), status=str(envelope.get("status") or "open"),
            directive_id=str(envelope.get("directive_id") or ""), idempotency_key=envelope.get("idempotency_key"),
        )
        claimed = str(envelope.get("claimed_at") or "") or None
        lease = int(envelope.get("lease_seconds") or 0) or None
        claimed_epoch = _epoch(claimed) if claimed else None
        created = _epoch(str(envelope.get("ts") or ""))
        row.update(
            state=state, attempt=int(envelope.get("attempt") or 0), claimed_at=claimed, lease_seconds=lease,
            lease_expires_at=claimed_epoch + lease if state == "cur" and claimed_epoch is not None and lease else None,
            lease_renewals=int(envelope.get("lease_renewals") or 0),
            last_nack_reason=str(envelope.get("last_nack_reason") or ""),
            last_nack_at=str(envelope.get("last_nack_at") or "") or None,
            dlq_reason=str(envelope.get("dlq_reason") or ""),
            created_at=created if created is not None else row["created_at"],
            claimed_by=_envelope_owner(envelope),
        )
    except (TypeError, AttributeError) as exc:
        raise _bus_db.InvalidEnvelopeError(f"malformed envelope field: {exc}") from exc
    return row


def mirror_envelope(db_path: Path, envelope: Mapping[str, Any], *, state: str) -> str:
    """Insert or update *envelope*'s row in ``bus.db`` so it matches its Maildir state.

    An existing row keeps its ``created_at``. A row with the same id but a different sender or
    recipient is never overwritten.

    Args:
        db_path: Path to ``bus.db``.
        envelope: The Maildir envelope.
        state: Its Maildir bucket (``new``, ``cur``, ``done`` or ``dlq``).

    Returns:
        ``"inserted"`` or ``"updated"``.

    Raises:
        ValueError: If *state* is invalid.
        agentteams._bus_db.InvalidEnvelopeError: If the envelope fails validation.
        agentteams._bus_db.BusMessageIdConflict: If the id belongs to another sender/recipient
            pair, or the idempotency key is already held by a different id.
        agentteams._local_db.UnsafeDatabasePathError: If a fail-closed database check fails.
        sqlite3.Error: If SQLite rejects the write.
    """
    row = envelope_to_row(envelope, state=state)
    with _bus_db.open_bus_db(db_path) as conn:
        existing = conn.execute(
            "SELECT sender, recipient, created_at FROM bus_messages WHERE id = ?", (row["id"],)
        ).fetchone()
        if existing is None:
            if _bus_db._insert_row(conn, row)["deduplicated"]:
                raise _bus_db.BusMessageIdConflict(
                    f"idempotency key of {row['id']!r} is already held by another bus.db row"
                )
            return "inserted"
        if (existing["sender"], existing["recipient"]) != (row["sender"], row["recipient"]):
            raise _bus_db.BusMessageIdConflict(f"message id {row['id']!r} belongs to another sender/recipient")
        row["created_at"] = existing["created_at"]
        row["updated_at"] = time.time()
        cols = [c for c in row if c != "id"]
        conn.execute(
            f"UPDATE bus_messages SET {', '.join(f'{c} = ?' for c in cols)} WHERE id = ?",
            (*(row[c] for c in cols), row["id"]),
        )
    return "updated"


def delete_mirrored(db_path: Path, *, team: str, msg_id: str) -> int:
    """Delete *team*'s pending (``new``) row *msg_id*: a message Maildir quarantined from ``new/``.

    Args:
        db_path: Path to ``bus.db``.
        team: Recipient team slug.
        msg_id: Message id.

    Returns:
        Number of rows deleted (0 or 1).

    Raises:
        ValueError: If *team* or *msg_id* is invalid.
        agentteams._local_db.UnsafeDatabasePathError: If a fail-closed database check fails.
    """
    clean_team = validate_team_slug(team, "team")
    clean_id = _validate_msg_id(msg_id)
    with _bus_db.open_bus_db(db_path) as conn:
        cur = conn.execute("DELETE FROM bus_messages WHERE id = ? AND recipient = ? AND state = 'new'", (clean_id, clean_team))
        return int(cur.rowcount)


def claim_bus_db(
    db_path: Path,
    *,
    team: str,
    lease_seconds: int = 300,
    agent: str | None = None,
    claimed_by_agent: str = "",
    instance_id: str = "",
    now: _dt.datetime | None = None,
    notify_dir: Path | None = None,
) -> dict[str, Any] | None:
    """Claim *team*'s highest-priority eligible ``new`` message, optionally for one agent.

    Mirrors ``_coord_bus.claim_message``: skips rows whose ``not_before`` is in the future or whose
    ``expires_at`` has passed, and orders by priority (urgent first), then age. With *agent*, a
    message addressed to a different ``to_agent`` is skipped; team-wide messages still match.

    The owner stored in ``claimed_by`` is *agent*, else *claimed_by_agent*, plus *instance_id*. A
    claim with no identity leaves the column as it is: as in Maildir, a message reclaimed from an
    expired lease then still names its previous owner.

    Args:
        db_path: Path to ``bus.db``.
        team: Recipient team slug.
        lease_seconds: Lease length (at least the bus minimum).
        agent: Optional consumer agent slug.
        claimed_by_agent: Agent role recorded as the owner when *agent* is not given.
        instance_id: Instance id recorded as the owner.
        now: Optional clock override (aware UTC datetime).
        notify_dir: Optional watermark directory.

    Returns:
        The claimed envelope, or None when nothing is eligible.

    Raises:
        ValueError: If *lease_seconds* is not positive, or a slug or the identity is invalid.
        agentteams._local_db.UnsafeDatabasePathError: If a fail-closed database check fails.
    """
    if int(lease_seconds) <= 0:
        raise ValueError("lease_seconds must be positive")
    clean_team = validate_team_slug(team, "team")
    clean_agent = validate_team_slug(agent, "agent") if agent is not None and agent.strip() else None
    owner = owner_json(agent=clean_agent or claimed_by_agent, instance_id=instance_id)
    ref = now if now is not None else _dt.datetime.now(_dt.timezone.utc)
    ts, now_iso = ref.timestamp(), _format_utc_iso(ref)
    lease = max(MIN_LEASE_SECONDS, int(lease_seconds))
    with _bus_db.open_bus_db(db_path) as conn:
        row = conn.execute(
            f"""
            UPDATE bus_messages
            SET state = 'cur', attempt = attempt + 1, lease_expires_at = ?, claimed_at = ?,
                lease_seconds = ?, updated_at = ?, claimed_by = COALESCE(?, claimed_by)
            WHERE id = (
                SELECT id FROM bus_messages
                WHERE recipient = ? AND state = 'new'
                  AND (not_before IS NULL OR not_before <= ?)
                  AND (expires_at IS NULL OR expires_at > ?)
                  AND (? IS NULL OR to_agent = '' OR to_agent = ?)
                ORDER BY {_bus_db._PRIORITY_RANK_SQL} ASC, created_at ASC, id ASC
                LIMIT 1
            )
            RETURNING *
            """,
            (ts + lease, now_iso, lease, time.time(), owner, clean_team, now_iso, now_iso, clean_agent, clean_agent),
        ).fetchone()
        if row is None:
            return None
        _bus_db._refresh_watermark(conn, notify_dir, clean_team)
        return _bus_db._row_to_envelope(row)


def reclaim_bus_db(
    db_path: Path,
    *,
    team: str,
    max_attempts: int = 3,
    now: _dt.datetime | None = None,
    notify_dir: Path | None = None,
) -> dict[str, Any]:
    """Return *team*'s expired leases to ``new`` (or ``dlq`` past *max_attempts*), then expire TTLs.

    Mirrors ``_coord_bus.reclaim_expired``: a dead-lettered message is bounced to its sender, and
    ``claimed_by`` is kept in both cases until the next claim that gives an identity.

    Args:
        db_path: Path to ``bus.db``.
        team: Recipient team slug.
        max_attempts: Dead-letter a message claimed this many times.
        now: Optional clock override (aware UTC datetime).
        notify_dir: Optional watermark directory.

    Returns:
        ``{"reclaimed": [ids], "dead_lettered": [ids]}`` (empty when no database exists).

    Raises:
        ValueError: If *team* is invalid.
        agentteams._local_db.UnsafeDatabasePathError: If a fail-closed database check fails.
    """
    clean_team = validate_team_slug(team, "team")
    ref = now if now is not None else _dt.datetime.now(_dt.timezone.utc)
    reclaimed: list[str] = []
    dead: list[str] = []
    if not db_path.exists():
        return {"reclaimed": reclaimed, "dead_lettered": dead}
    with _bus_db.open_bus_db(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM bus_messages WHERE recipient = ? AND state = 'cur' AND lease_expires_at IS NOT NULL "
            "AND lease_expires_at <= ? ORDER BY created_at ASC, id ASC",
            (clean_team, ref.timestamp()),
        ).fetchall()
        targets: set[str] = set()
        for row in rows:
            attempt = int(row["attempt"] or 1)
            if attempt >= max_attempts:
                reason = f"max-attempts-exceeded ({attempt})"
                conn.execute("UPDATE bus_messages SET state = 'dlq', lease_expires_at = NULL, dlq_reason = ?, "
                             "updated_at = ? WHERE id = ?", (reason, time.time(), row["id"]))
                dead.append(str(row["id"]))
                bounce = _bus_db._dlq_bounce(conn, row, team=clean_team, reason=reason)
                if bounce:
                    targets.add(bounce["bounced_to"])
            else:
                conn.execute("UPDATE bus_messages SET state = 'new', lease_expires_at = NULL, updated_at = ? "
                             "WHERE id = ?", (time.time(), row["id"]))
                reclaimed.append(str(row["id"]))
        for target in sorted(targets | ({clean_team} if rows else set())):
            _bus_db._refresh_watermark(conn, notify_dir, target)
    ttl = _bus_db.expire_bus_db(db_path, team=clean_team, now=ref, notify_dir=notify_dir)
    return {"reclaimed": reclaimed, "dead_lettered": dead + list(ttl["expired"])}


_DRAIN_TEXT_FIELDS = (*_V2_ROUTING_FIELDS, "not_before", "to_agent", "from_agent", "to_instance", "from_instance")


def drain_maildir_to_bus_db(
    maildir_bus_dir: Path,
    db_path: Path,
    *,
    team: str,
    notify_dir: Path | None = None,
) -> dict[str, Any]:
    """REVISE (b): Import Maildir ``new/*.json`` envelopes (v1 and Protocol v2) into ``bus.db`` and move to ``done/``.

    The v2 fields (``correlation_id``, ``in_reply_to``, ``message_type``, ``priority``,
    ``expires_at``, ``not_before``, ``is_ack_reply``, ``artifacts``, ``to_agent``, ``from_agent``,
    ``to_instance``, ``from_instance``, ``enc_version``) and the AAD-bound ``id`` / ``ts`` are carried unchanged. An envelope whose
    message id collides with a different stored message, whose sender is not a valid slug, or
    whose fields or encryption block are invalid is logged, counted in ``skipped`` and left in
    ``new/``; the drain continues. A duplicate within the same idempotency scope is moved to ``done/``.

    Args:
        maildir_bus_dir: Maildir bus root.
        db_path: Path to ``bus.db``.
        team: Team slug.
        notify_dir: Optional watermark directory.

    Returns:
        ``{"team", "drained", "skipped"}``.

    Raises:
        ValueError: If *team* is invalid.
    """
    clean_team = validate_team_slug(team, "team")
    new_dir = maildir_bus_dir / clean_team / "new"
    done_dir = maildir_bus_dir / clean_team / "done"
    if not new_dir.is_dir() or new_dir.is_symlink():
        return {"team": clean_team, "drained": 0, "skipped": 0}

    done_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    drained = 0
    skipped = 0
    from agentteams._coord_backend import MaildirBackend  # lazy: the backend imports this module

    for msg_file in MaildirBackend.list_envelope_paths(new_dir, include_symlinks=True):
        if msg_file.is_symlink() or not msg_file.is_file():
            skipped += 1
            continue
        try:
            raw = json.loads(msg_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            skipped += 1
            continue
        if not isinstance(raw, dict):
            skipped += 1
            continue
        enc = raw.get("encryption")
        try:
            sender = validate_team_slug(str(raw.get("from") or "unknown"), "sender")
        except ValueError as exc:  # slug validation raises plain ValueError
            _bus_db._LOG.warning("bus.db drain: skipped %s: %s", msg_file.name, exc)
            skipped += 1
            continue
        try:
            if enc is not None and not isinstance(enc, dict):
                raise _bus_db.InvalidEnvelopeError("encryption block must be a JSON object")
            _bus_db.enqueue_bus_db(
                db_path,
                recipient=clean_team,
                sender=sender,
                subject=str(raw.get("subject") or ""),
                body=str(raw.get("body") or ""),
                handoff_id=str(raw.get("handoff_id") or ""),
                status=str(raw.get("status") or "open"),
                directive_id=str(raw.get("directive_id") or ""),
                idempotency_key=raw.get("idempotency_key") or f"maildir:{raw.get('id') or msg_file.stem}",
                encryption=enc,
                msg_id=str(raw.get("id") or msg_file.stem),
                notify_dir=notify_dir,
                ts=str(raw.get("ts") or ""),
                enc_version=raw.get("enc_version"),
                is_ack_reply=raw.get("is_ack_reply") is True,
                artifacts=raw.get("artifacts"),
                **{k: str(raw.get(k) or "") for k in _DRAIN_TEXT_FIELDS},
            )
        except (_bus_db.InvalidEnvelopeError, _bus_db.BusMessageIdConflict) as exc:
            _bus_db._LOG.warning("bus.db drain: skipped %s: %s", msg_file.name, exc)
            skipped += 1
            continue
        os.replace(str(msg_file), str(done_dir / msg_file.name))
        drained += 1
    return {"team": clean_team, "drained": drained, "skipped": skipped}


__all__ = ["claim_bus_db", "delete_mirrored", "drain_maildir_to_bus_db", "envelope_to_row", "mirror_envelope", "reclaim_bus_db"]
