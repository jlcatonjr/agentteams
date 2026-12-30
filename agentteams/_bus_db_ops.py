"""_bus_db_ops.py — ``bus.db`` operations added for the dual-write (Phase 2, PR-3).

- :func:`mirror_envelope` / :func:`delete_mirrored` copy one Maildir envelope's current state into
  ``bus.db`` (or drop a quarantined one). The dual-write mirrors **state**, not operations: Maildir
  stays the source of truth, so a later mirror of the same id repairs an earlier failed one.
- :func:`claim_bus_db` is the one claim: it takes the ``agent`` filter, the claimer's identity and a
  clock override (:func:`agentteams._bus_db.claim_next_bus_db` calls it without them).
- :func:`reclaim_bus_db` returns expired leases to ``new`` (dead-letters them past
  ``max_attempts``) and then expires TTLs, with ``_coord_bus.reclaim_expired`` semantics.
- :func:`claim_specific_bus_db` claims one message by id (PR-5b, the ``bus-db`` backend's
  ``claim_specific``); :func:`drain_one` / :func:`drain_maildir_to_bus_db` move a peer's Maildir
  ``new/`` envelopes into ``bus.db`` with every field, crash-safe and idempotent.

Every function opens the database through :func:`agentteams._bus_db.open_bus_db`, so the C3
ancestor walk, the C8 ``exclusive`` refusal and the file-safety checks apply.
"""

from __future__ import annotations

import datetime as _dt
import logging
import os
import time
import uuid
from pathlib import Path
from typing import Any, Mapping

from agentteams import _bus_db
from agentteams._bus_db_rows import envelope_owner_json, owner_json
from agentteams._bus_db_schema import BUS_STATES
from agentteams._coord_bus import MIN_LEASE_SECONDS, _format_utc_iso, _parse_utc_iso, _validate_msg_id
from agentteams._coord_identity import is_routable_sender
from agentteams._coord_team_discovery import validate_team_slug

_LOG = logging.getLogger(__name__)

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
        encryption: Optional encryption configuration for any ``dlq-bounce`` notification.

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
    encryption: dict[str, Any] | None = None,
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
        encryption: Optional encryption configuration for any ``dlq-bounce`` notification.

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
                bounce = _dlq_bounce(conn, row, team=clean_team, reason=reason, encryption=encryption)
                if bounce:
                    targets.add(bounce["bounced_to"])
            else:
                conn.execute("UPDATE bus_messages SET state = 'new', lease_expires_at = NULL, updated_at = ? "
                             "WHERE id = ?", (time.time(), row["id"]))
                reclaimed.append(str(row["id"]))
        for target in sorted(targets | ({clean_team} if rows else set())):
            _bus_db._refresh_watermark(conn, notify_dir, target)
    ttl = _bus_db.expire_bus_db(db_path, team=clean_team, now=ref, notify_dir=notify_dir, encryption=encryption)
    return {"reclaimed": reclaimed, "dead_lettered": dead + list(ttl["expired"])}


def claim_specific_bus_db(
    db_path: Path,
    *,
    team: str,
    msg_id: str,
    lease_seconds: int = 300,
    claimed_by_agent: str = "",
    instance_id: str = "",
    now: _dt.datetime | None = None,
    notify_dir: Path | None = None,
) -> dict[str, Any] | None:
    """Claim *team*'s pending message *msg_id* (``_coord_bus.claim_specific_message`` semantics).

    Like the Maildir function it claims the message whatever its ``not_before`` or ``expires_at``
    (the caller chose it), increments ``attempt`` and records *instance_id* as the owner; a claim
    with no instance id leaves ``claimed_by`` as it was.

    Args:
        db_path: Path to ``bus.db``.
        team: Recipient team slug.
        msg_id: Message id.
        lease_seconds: Lease length (positive).
        claimed_by_agent: Agent slug recorded as the owner.
        instance_id: Instance id recorded as the owner.
        now: Optional clock override (aware UTC datetime).
        notify_dir: Optional watermark directory.
        encryption: Optional encryption configuration for any ``dlq-bounce`` notification.

    Returns:
        The claimed envelope, or None when *msg_id* is not a pending message of *team*.

    Raises:
        ValueError: If *lease_seconds* is not positive, or the team, id or instance id is invalid.
        agentteams._local_db.UnsafeDatabasePathError: If a fail-closed database check fails.
    """
    if int(lease_seconds) <= 0:
        raise ValueError("lease_seconds must be positive")
    clean_team = validate_team_slug(team, "team")
    clean_id = _validate_msg_id(msg_id)
    owner = owner_json(agent=claimed_by_agent, instance_id=instance_id)
    ref = now if now is not None else _dt.datetime.now(_dt.timezone.utc)
    with _bus_db.open_bus_db(db_path) as conn:
        row = conn.execute(
            "UPDATE bus_messages SET state = 'cur', attempt = attempt + 1, lease_expires_at = ?, claimed_at = ?, "
            "lease_seconds = ?, updated_at = ?, claimed_by = COALESCE(?, claimed_by) "
            "WHERE id = ? AND recipient = ? AND state = 'new' RETURNING *",
            (ref.timestamp() + int(lease_seconds), _format_utc_iso(ref), int(lease_seconds), time.time(), owner,
             clean_id, clean_team),
        ).fetchone()
        if row is None:
            return None
        _bus_db._refresh_watermark(conn, notify_dir, clean_team)
        return _bus_db._row_to_envelope(row)


def _drain_row(raw: Mapping[str, Any], *, team: str, fallback_id: str) -> dict[str, Any]:
    """Return the ``bus.db`` row for a peer's Maildir envelope: every field carried, ``attempt`` included.

    Raises:
        agentteams._bus_db.InvalidEnvelopeError: If the envelope is addressed to another team or invalid.
        ValueError: If the sender is not a valid slug.
    """
    to = str(raw.get("to") or team)
    if to != team:
        raise _bus_db.InvalidEnvelopeError("envelope is addressed to another team")
    sender = validate_team_slug(str(raw.get("from") or "unknown"), "sender")
    return envelope_to_row({**raw, "to": team, "from": sender, "id": str(raw.get("id") or fallback_id)}, state="new")


def drain_one(
    maildir_bus_dir: Path,
    db_path: Path,
    *,
    team: str,
    msg_file: Path,
    notify_dir: Path | None = None,
) -> tuple[str, str]:
    """Move one envelope from *team*'s Maildir ``new/`` into ``bus.db`` (a pending row), then to ``done/``.

    Crash-safe and idempotent: the row is committed first, and a later drain that finds the same id
    from the same sender to the same team already stored moves the file without a second row. Two
    drains of one file store it once (the write lock orders them; the loser's rename finds nothing).

    Args:
        maildir_bus_dir: Maildir bus root.
        db_path: Path to ``bus.db``.
        team: Validated team slug.
        msg_file: A file in ``<maildir_bus_dir>/<team>/new/``.
        notify_dir: Optional watermark directory (refreshed when the file moved).

    Returns:
        ``(outcome, msg_id)``; outcome is ``drained``, ``present`` (already stored), ``deduplicated``
        (its idempotency key is held), ``gone`` (another process moved it) or ``skipped`` (left in
        ``new/``: unreadable, invalid, addressed elsewhere, or its id belongs to another message).

    Raises:
        agentteams._local_db.UnsafeDatabasePathError: If a fail-closed database check fails.
        sqlite3.Error: If SQLite rejects the write.
    """
    from agentteams._coord_bus import _ensure_maildir, _fsync_dir, _read_bus_json

    if msg_file.is_symlink():
        return "skipped", ""
    try:
        raw = _read_bus_json(msg_file)
    except FileNotFoundError:
        return "gone", ""
    except (OSError, ValueError) as exc:
        _bus_db._LOG.warning("bus.db drain: skipped %s: %s", msg_file.name, type(exc).__name__)
        return "skipped", ""
    try:
        row = _drain_row(raw, team=team, fallback_id=msg_file.stem)
    except ValueError as exc:  # InvalidEnvelopeError and slug errors; never quotes the body
        _bus_db._LOG.warning("bus.db drain: skipped %s: %s", msg_file.name, exc)
        return "skipped", ""
    with _bus_db.open_bus_db(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        existing = conn.execute("SELECT sender, recipient FROM bus_messages WHERE id = ?", (row["id"],)).fetchone()
        if existing is not None and (existing["sender"], existing["recipient"]) != (row["sender"], row["recipient"]):
            _bus_db._LOG.warning("bus.db drain: skipped %s: its id belongs to another stored message", msg_file.name)
            return "skipped", ""
        outcome = "present" if existing is not None else (
            "deduplicated" if _bus_db._insert_row(conn, row)["deduplicated"] else "drained")
    dirs = _ensure_maildir(maildir_bus_dir / team)
    try:
        os.replace(msg_file, dirs["done"] / msg_file.name)
    except FileNotFoundError:
        return "gone", str(row["id"])
    _fsync_dir(dirs["new"])
    _fsync_dir(dirs["done"])
    return outcome, str(row["id"])


def drain_maildir_to_bus_db(
    maildir_bus_dir: Path,
    db_path: Path,
    *,
    team: str,
    notify_dir: Path | None = None,
) -> dict[str, Any]:
    """REVISE (b) / PR-5b: move Maildir ``new/*.json`` envelopes (v1 and Protocol v2) into ``bus.db``.

    Every field is carried (see :func:`envelope_to_row`): the v2 routing fields, the AAD-bound
    ``id`` and ``ts``, the encryption block unchanged, ``attempt``, the nack fields and the owner.
    Each moved file goes to ``done/`` (see :func:`drain_one`, which makes a crash or a second drain
    safe). An envelope whose id belongs to a different stored message, whose sender is not a valid
    slug, that is addressed to another team, or whose fields or encryption block are invalid is
    logged, counted in ``skipped`` and left in ``new/``; the drain continues.

    Args:
        maildir_bus_dir: Maildir bus root.
        db_path: Path to ``bus.db``.
        team: Team slug.
        notify_dir: Optional watermark directory.

    Returns:
        ``{"team", "drained", "skipped"}`` (``drained`` counts every file moved out of ``new/``).

    Raises:
        ValueError: If *team* is invalid.
        agentteams._local_db.UnsafeDatabasePathError: If a fail-closed database check fails.
    """
    clean_team = validate_team_slug(team, "team")
    new_dir = maildir_bus_dir / clean_team / "new"
    drained = skipped = 0
    if new_dir.is_dir() and not new_dir.is_symlink():
        from agentteams._coord_backend import MaildirBackend  # lazy: the backend imports this module

        for msg_file in MaildirBackend.list_envelope_paths(new_dir, include_symlinks=True):
            outcome, _ = drain_one(maildir_bus_dir, db_path, team=clean_team, msg_file=msg_file)
            drained += outcome in ("drained", "present", "deduplicated")
            skipped += outcome == "skipped"
    if drained and notify_dir is not None:
        with _bus_db.open_bus_db(db_path) as conn:
            _bus_db._refresh_watermark(conn, notify_dir, clean_team)
    return {"team": clean_team, "drained": drained, "skipped": skipped}


def _dlq_bounce(
    conn: Any,
    row: Any,
    *,
    team: str,
    reason: str,
    encryption: dict[str, Any] | None = None,
) -> dict[str, str] | None:
    """Insert a loop-proof ``dlq-bounce`` to *row*'s sender on *conn* (``_coord_bus`` P3 rules)."""
    if row["message_type"] == "dlq-bounce" or row["is_ack_reply"]:
        return None
    sender = str(row["sender"] or "").strip()
    if not sender or sender == team or not is_routable_sender(sender):  # no bounce to coord-watchdog
        return None
    msg_id = str(row["id"])
    clean_reason = reason.strip()[:_bus_db.MAX_NACK_REASON_CHARS] or "dead-lettered"
    bounce_id = f"{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}-{uuid.uuid4().hex[:8]}"
    bounce_ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    from_agent = str(row["to_agent"] or "")
    to_agent = str(row["from_agent"] or "")
    corr_id = str(row["correlation_id"] or "")
    handoff_id = str(row["handoff_id"] or "")
    subject = f"[dlq-bounce] {row['subject'] or msg_id}"[:300]
    body = f"Message `{msg_id}` addressed to `{team}` moved to `dlq/` ({clean_reason})."
    header: dict[str, Any] = {
        "id": bounce_id,
        "ts": bounce_ts,
        "from": team,
        "to": sender,
        "subject": subject,
        "body": body,
        "handoff_id": handoff_id,
        "status": "blocked",
        "attempt": 0,
        **{k: v for k, v in (
            ("correlation_id", corr_id),
            ("in_reply_to", msg_id),
            ("message_type", "dlq-bounce"),
            ("from_agent", from_agent),
            ("to_agent", to_agent),
        ) if v},
    }
    try:
        from agentteams._coord_busdb_backend import _encrypt_fields

        env = _encrypt_fields(header, encryption, recipient=sender, sender=team)
        bounce = _bus_db._prepare_row(
            recipient=sender, sender=team, subject=env["subject"], body=env.get("body", ""),
            msg_id=bounce_id, encryption=env.get("encryption"), enc_version=env.get("enc_version"),
            handoff_id=handoff_id, status="blocked", directive_id="",
            idempotency_key=f"dlq-bounce:{team}:{msg_id}",
            v2={"in_reply_to": msg_id, "correlation_id": corr_id, "message_type": "dlq-bounce",
                "from_agent": from_agent, "to_agent": to_agent, "ts": bounce_ts},
        )
    except (_bus_db.InvalidEnvelopeError, OSError, RuntimeError, ValueError) as exc:
        _LOG.warning("bus.db: no dlq-bounce for %s (%s)", msg_id, type(exc).__name__)
        return None
    result = _bus_db._insert_row(conn, bounce)
    return {"bounced_to": sender, "bounce_msg_id": str(result["id"])}


def dead_letter_new_bus_db(
    db_path: Path,
    *,
    team: str,
    msg_id: str,
    reason: str,
    notify_dir: Path | None = None,
    encryption: dict[str, Any] | None = None,
) -> dict[str, str] | None:
    """Move a pending ``new`` row in ``bus.db`` to ``dlq`` and enqueue a loop-proof bounce to its sender.

    Args:
        db_path: Path to ``bus.db``.
        team: Recipient team slug.
        msg_id: Pending message id.
        reason: Non-empty dead-letter reason.
        notify_dir: Optional watermark directory (refreshed for *team* and any bounced sender).
        encryption: Optional encryption configuration for any ``dlq-bounce`` notification.

    Returns:
        ``{"bounced_to", "bounce_msg_id"}`` when a bounce was enqueued, or None.

    Raises:
        ValueError: If *team* or *msg_id* is invalid.
        agentteams._local_db.UnsafeDatabasePathError: If a fail-closed database check fails.
    """
    clean_team = validate_team_slug(team, "team")
    clean_id = _validate_msg_id(msg_id)
    clean_reason = reason.strip()[:_bus_db.MAX_NACK_REASON_CHARS] or "dead-lettered"
    with _bus_db.open_bus_db(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = conn.execute(
            """
            UPDATE bus_messages
            SET state = 'dlq', dlq_reason = ?, updated_at = ?
            WHERE id = ? AND recipient = ? AND state = 'new'
            RETURNING *
            """,
            (clean_reason, time.time(), clean_id, clean_team),
        ).fetchone()
        if row is None:
            return None
        bounce = _dlq_bounce(conn, row, team=clean_team, reason=clean_reason, encryption=encryption)
        _bus_db._refresh_watermark(conn, notify_dir, clean_team)
        if bounce:
            _bus_db._refresh_watermark(conn, notify_dir, bounce["bounced_to"])
    return bounce


def list_bus_db_teams(bus_dir: Path, *, environ: Mapping[str, str] | None = None) -> set[str]:
    """Return all distinct recipient team slugs present in ``bus.db`` (read-only; never creates the DB).

    Returns an empty set under the ``exclusive`` profile (C8) or when no ``bus.db`` exists.

    Args:
        bus_dir: Maildir bus root.
        environ: Environment for the C8 check; defaults to :data:`os.environ`.

    Returns:
        Set of valid team slugs stored in ``bus.db``.

    Raises:
        agentteams._local_db.UnsafeDatabasePathError: If a fail-closed database check fails.
    """
    from agentteams._coord_backend import is_exclusive_profile
    from agentteams._coord_dual import default_bus_db_path

    if is_exclusive_profile(environ):
        return set()
    db_path = default_bus_db_path(bus_dir)
    out: set[str] = set()
    with _bus_db.open_bus_db_readonly(db_path) as conn:
        if conn is None or not _bus_db.table_exists(conn, "bus_messages"):
            return out
        for row in conn.execute("SELECT DISTINCT recipient FROM bus_messages").fetchall():
            raw = str(row["recipient"] or "").strip()
            if raw:
                out.add(raw)
    return out


__all__ = [
    "claim_bus_db", "claim_specific_bus_db", "dead_letter_new_bus_db", "delete_mirrored",
    "drain_maildir_to_bus_db", "drain_one", "envelope_to_row", "list_bus_db_teams",
    "mirror_envelope", "reclaim_bus_db",
]
