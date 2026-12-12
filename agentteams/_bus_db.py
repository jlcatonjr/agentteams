"""_bus_db.py — Cross-repo SQLite (WAL) bus store, Maildir drain, & notify watermark (``v1.5.0`` Phase 2).

Stores **only** explicitly addressed cross-repo ``bus_messages`` (idempotency keys unique per
``(sender, recipient)`` and atomic lease claims). Never holds workspace-private docs or conversations.

Security invariants:
- File safety (symlinks, owner, hard links, ``0o600`` modes on the DB and its ``-wal`` / ``-shm``
  sidecars, locked umask, post-connect identity and schema allowlist) comes from
  :func:`agentteams._local_db.secure_connect` / :func:`~agentteams._local_db.secure_connect_readonly`.
- Read functions (:func:`list_inbox_bus_db`) open read-only and never create anything.
- W49 PQ-HPKE compatibility: an encrypted envelope carries its ciphertext only in the
  ``encryption`` block (``ciphertext_b64`` + matching ``ciphertext_sha256``); a non-empty ``body``
  is refused and ``subject`` is stored as ``[encrypted]`` (mirrors ``_coord_bus.enqueue_message``).
  :func:`redact_encrypted_receipt` redacts ``subject`` and ``body`` for terminal archive receipts.
- :func:`purge_done_bus_db` deletes ``done`` rows older than a retention period.
- REVISE (b): :func:`drain_maildir_to_bus_db` imports ``v1.4.x`` Maildir ``new/*.json``
  envelopes into ``bus.db`` for mixed-version host compatibility; a colliding message id or an
  invalid envelope is logged and left in ``new/`` and the drain continues.
- 1-line atomic JSON watermark ``~/.agentteams/notify/<team>.json`` for ``<1 ms`` hooks.
"""

from __future__ import annotations

import base64
import binascii
import contextlib
import hashlib
import json
import logging
import os
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any, Iterator

from agentteams._coord_team_discovery import validate_team_slug
from agentteams._local_db import (
    UnsafeDatabasePathError,
    secure_connect,
    secure_connect_readonly,
    table_exists,
)

DEFAULT_BUS_DB_REL = Path(".agentteams") / "bus.db"
DEFAULT_NOTIFY_DIR_REL = Path(".agentteams") / "notify"
DEFAULT_DONE_RETENTION_SECONDS = 7 * 24 * 3600
ENCRYPTED_SUBJECT = "[encrypted]"

_LOG = logging.getLogger(__name__)

_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS bus_messages (
    id TEXT PRIMARY KEY,
    ts TEXT NOT NULL,
    sender TEXT NOT NULL,
    recipient TEXT NOT NULL,
    subject TEXT NOT NULL,
    body TEXT NOT NULL,
    handoff_id TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'open',
    directive_id TEXT NOT NULL DEFAULT '',
    idempotency_key TEXT,
    encryption_json TEXT,
    state TEXT NOT NULL DEFAULT 'new',
    attempt INTEGER NOT NULL DEFAULT 0,
    lease_expires_at REAL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
"""

# F6: an idempotency key is unique per (sender, recipient), never table-wide, so one sender
# cannot pre-claim a key and silently suppress another team's message.
_INDEX_STATEMENTS = (
    "CREATE INDEX IF NOT EXISTS idx_bus_recipient_state ON bus_messages (recipient, state, created_at)",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_bus_idem_scope ON bus_messages (sender, recipient, idempotency_key)",
)

_BUS_ALLOWED_OBJECTS = {"bus_messages": "table", "idx_bus_recipient_state": "index", "idx_bus_idem_scope": "index"}

_BUS_COLUMNS = (
    "id", "ts", "sender", "recipient", "subject", "body", "handoff_id", "status", "directive_id",
    "idempotency_key", "encryption_json", "state", "attempt", "lease_expires_at", "created_at", "updated_at",
)


class BusMessageIdConflict(ValueError):
    """A message ``id`` already exists in ``bus.db`` outside the caller's idempotency scope."""


class SchemaMigrationError(ValueError):
    """An existing ``bus.db`` schema cannot be recognised or migrated safely."""


class InvalidEnvelopeError(ValueError):
    """An envelope failed a fail-closed content rule (for example plaintext under ``encryption``)."""


def _quote_ident(name: str) -> str:
    return '"' + str(name).replace('"', '""') + '"'


def _old_global_idem_unique(conn: sqlite3.Connection) -> bool:
    for idx in conn.execute("PRAGMA index_list(bus_messages)").fetchall():
        if not int(idx["unique"]):
            continue
        cols = [c["name"] for c in conn.execute(f"PRAGMA index_info({_quote_ident(idx['name'])})").fetchall()]
        if cols == ["idempotency_key"]:
            return True
    return False


def _migrate_idem_scope(conn: sqlite3.Connection) -> None:
    """Rebuild a pre-hardening ``bus_messages`` whose ``idempotency_key`` was unique table-wide.

    Runs inside the caller's ``BEGIN IMMEDIATE`` transaction. The old constraint is strictly
    stronger than the new one, so every existing row fits the new scoped index.
    """
    present = {r["name"] for r in conn.execute("PRAGMA table_info(bus_messages)").fetchall()}
    missing = [c for c in _BUS_COLUMNS if c not in present]
    if missing:
        raise SchemaMigrationError(f"cannot migrate bus_messages: missing columns {missing}")
    cols = ", ".join(_BUS_COLUMNS)
    conn.execute("DROP INDEX IF EXISTS idx_bus_recipient_state")
    conn.execute("DROP INDEX IF EXISTS idx_bus_idem_scope")
    conn.execute("ALTER TABLE bus_messages RENAME TO bus_messages_pre_idem_scope")
    conn.execute(_TABLE_SQL)
    conn.execute(f"INSERT INTO bus_messages ({cols}) SELECT {cols} FROM bus_messages_pre_idem_scope")
    conn.execute("DROP TABLE bus_messages_pre_idem_scope")


def _bus_setup(conn: sqlite3.Connection) -> None:
    """Create the table, then re-check for the old schema, migrate and index in one transaction."""
    conn.executescript(_TABLE_SQL)
    conn.execute("BEGIN IMMEDIATE")
    committed = False
    migrated = False
    try:
        if _old_global_idem_unique(conn):  # re-checked under the write lock
            _migrate_idem_scope(conn)
            migrated = True
        for stmt in _INDEX_STATEMENTS:
            conn.execute(stmt)
        conn.execute("COMMIT")
        committed = True
    finally:
        if not committed:
            # A failing ROLLBACK must not replace the exception that caused it.
            with contextlib.suppress(sqlite3.Error):
                conn.execute("ROLLBACK")
    if migrated:
        _LOG.warning("bus.db: migrated idempotency_key uniqueness to (sender, recipient, idempotency_key)")


@contextlib.contextmanager
def open_bus_db(db_path: Path) -> Iterator[sqlite3.Connection]:
    """Open the cross-repo ``bus.db`` read-write (creating it, its schema, or migrating it).

    Args:
        db_path: Path to ``bus.db``.

    Returns:
        A context manager yielding a connection; commits on normal exit and always closes.

    Raises:
        UnsafeDatabasePathError: If any fail-closed path, owner, mode or schema check fails.
        sqlite3.Error: If SQLite rejects the database.
    """
    conn = secure_connect(db_path, setup=_bus_setup, allowed_objects=_BUS_ALLOWED_OBJECTS)
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


@contextlib.contextmanager
def open_bus_db_readonly(db_path: Path) -> Iterator[sqlite3.Connection | None]:
    """Open ``bus.db`` read-only; yields ``None`` when no database exists.

    Never creates a directory, file, table or WAL, and never changes a mode.

    Args:
        db_path: Path to ``bus.db``.

    Returns:
        A context manager yielding a read-only connection or ``None``.

    Raises:
        UnsafeDatabasePathError: If any fail-closed path, owner, mode or schema check fails.
        sqlite3.Error: If SQLite rejects the database.
    """
    conn = secure_connect_readonly(db_path, allowed_objects=_BUS_ALLOWED_OBJECTS)
    try:
        yield conn
    finally:
        if conn is not None:
            conn.close()


def write_notify_watermark(
    notify_dir: Path,
    *,
    team: str,
    pending: int,
    seq: int,
    latest_id: str = "",
) -> Path:
    """Atomically write 1-line JSON watermark ``<notify_dir>/<team>.json`` for ``<1 ms`` hooks."""
    clean_team = validate_team_slug(team, "team")
    if notify_dir.is_symlink():
        raise ValueError(f"refusing symlink notify_dir: {notify_dir}")
    notify_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    if os.name == "posix":
        os.chmod(notify_dir, 0o700)
    target = notify_dir / f"{clean_team}.json"
    if target.is_symlink():
        raise ValueError(f"refusing symlink watermark: {target}")
    line = json.dumps({"pending": int(pending), "seq": int(seq), "latest_id": latest_id}, separators=(",", ":")) + "\n"
    tmp = target.with_name(f".{target.name}.tmp.{os.getpid()}")
    tmp.write_text(line, encoding="utf-8")
    if os.name == "posix":
        os.chmod(tmp, 0o600)
    os.replace(tmp, target)
    return target


def _refresh_watermark(conn: sqlite3.Connection, notify_dir: Path | None, team: str) -> None:
    if notify_dir is None:
        return
    row = conn.execute(
        "SELECT COUNT(*) AS cnt, MAX(rowid) AS seq FROM bus_messages WHERE recipient = ? AND state = 'new'",
        (team,),
    ).fetchone()
    latest = conn.execute(
        "SELECT id FROM bus_messages WHERE recipient = ? AND state = 'new' ORDER BY created_at DESC LIMIT 1",
        (team,),
    ).fetchone()
    write_notify_watermark(
        notify_dir,
        team=team,
        pending=int(row["cnt"] or 0),
        seq=int(row["seq"] or 0),
        latest_id=str(latest["id"]) if latest else "",
    )


def validate_encrypted_envelope(encryption: Any, body: str) -> None:
    """Fail closed unless *encryption* carries verifiable ciphertext and *body* holds no plaintext.

    Args:
        encryption: The envelope's ``encryption`` block.
        body: The envelope body; must be empty (ciphertext lives in ``encryption``).

    Returns:
        None.

    Raises:
        InvalidEnvelopeError: If the block is not a dict, ``ciphertext_b64`` is missing or not
            strict base64, ``ciphertext_sha256`` does not match the decoded bytes, or *body*
            is non-empty.
    """
    if not isinstance(encryption, dict):
        raise InvalidEnvelopeError("encryption block must be a JSON object")
    ct_b64 = encryption.get("ciphertext_b64")
    ct_sha = encryption.get("ciphertext_sha256")
    if not isinstance(ct_b64, str) or not ct_b64 or not isinstance(ct_sha, str):
        raise InvalidEnvelopeError("encryption block lacks ciphertext_b64 / ciphertext_sha256")
    try:
        raw = base64.b64decode(ct_b64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise InvalidEnvelopeError(f"ciphertext_b64 is not valid base64: {exc}") from exc
    if not raw or hashlib.sha256(raw).hexdigest() != ct_sha.strip().lower():
        raise InvalidEnvelopeError("ciphertext_sha256 does not match ciphertext_b64")
    if body:
        raise InvalidEnvelopeError("encrypted envelope must not carry a body; ciphertext belongs in encryption")


def enqueue_bus_db(
    db_path: Path,
    *,
    recipient: str,
    sender: str,
    subject: str,
    body: str,
    handoff_id: str = "",
    status: str = "open",
    directive_id: str = "",
    idempotency_key: str | None = None,
    encryption: dict[str, Any] | None = None,
    msg_id: str | None = None,
    notify_dir: Path | None = None,
) -> dict[str, Any]:
    """Enqueue a cross-repo envelope into ``bus.db``.

    Deduplicates on ``(sender, recipient, idempotency_key)``. When *encryption* is given the
    envelope is validated by :func:`validate_encrypted_envelope` and ``subject`` is stored as
    :data:`ENCRYPTED_SUBJECT`.

    Args:
        db_path: Path to ``bus.db``.
        recipient: Recipient team slug.
        sender: Sender team slug.
        subject: Subject (replaced by ``[encrypted]`` when *encryption* is set).
        body: Body (must be empty when *encryption* is set).
        handoff_id: Optional handoff id.
        status: Envelope status.
        directive_id: Optional directive id.
        idempotency_key: Optional key, scoped to ``(sender, recipient)``.
        encryption: Optional PQ-HPKE block.
        msg_id: Optional explicit message id.
        notify_dir: Optional watermark directory.

    Returns:
        ``{"id", "deduplicated", "to", "from"}``.

    Raises:
        ValueError: If a team slug is invalid.
        InvalidEnvelopeError: If an encrypted envelope fails validation.
        BusMessageIdConflict: If *msg_id* already exists outside this idempotency scope.
        UnsafeDatabasePathError: If a fail-closed database check fails.
    """
    clean_to = validate_team_slug(recipient, "recipient")
    clean_from = validate_team_slug(sender, "sender")
    if encryption is not None:
        validate_encrypted_envelope(encryption, body)
        subject = ENCRYPTED_SUBJECT
        body = ""
    now = time.time()
    ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))
    mid = msg_id or f"{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime(now))}-{uuid.uuid4().hex[:8]}"
    enc_json = json.dumps(encryption) if encryption is not None else None
    idem = idempotency_key.strip() if isinstance(idempotency_key, str) and idempotency_key.strip() else None

    with open_bus_db(db_path) as conn:
        if idem is not None:
            existing = conn.execute(
                "SELECT id FROM bus_messages WHERE sender = ? AND recipient = ? AND idempotency_key = ?",
                (clean_from, clean_to, idem),
            ).fetchone()
            if existing is not None:
                return {"id": existing["id"], "deduplicated": True, "to": clean_to, "from": clean_from}
        if conn.execute("SELECT 1 FROM bus_messages WHERE id = ?", (mid,)).fetchone() is not None:
            raise BusMessageIdConflict(f"message id {mid!r} already exists in bus.db")
        conn.execute(
            """
            INSERT INTO bus_messages
                (id, ts, sender, recipient, subject, body, handoff_id, status, directive_id,
                 idempotency_key, encryption_json, state, attempt, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'new', 0, ?, ?)
            """,
            (mid, ts, clean_from, clean_to, subject, body, handoff_id, status, directive_id, idem, enc_json, now, now),
        )
        _refresh_watermark(conn, notify_dir, clean_to)
    return {"id": mid, "deduplicated": False, "to": clean_to, "from": clean_from}


def claim_next_bus_db(
    db_path: Path,
    *,
    team: str,
    lease_seconds: int = 300,
    notify_dir: Path | None = None,
) -> dict[str, Any] | None:
    """Atomically claim the oldest ``new`` message for *team* with a bounded lease."""
    clean_team = validate_team_slug(team, "team")
    now = time.time()
    lease_until = now + max(30, int(lease_seconds))
    with open_bus_db(db_path) as conn:
        row = conn.execute(
            """
            UPDATE bus_messages
            SET state = 'cur', attempt = attempt + 1, lease_expires_at = ?, updated_at = ?
            WHERE id = (
                SELECT id FROM bus_messages
                WHERE recipient = ? AND state = 'new'
                ORDER BY created_at ASC, id ASC
                LIMIT 1
            )
            RETURNING *
            """,
            (lease_until, now, clean_team),
        ).fetchone()
        if row is None:
            return None
        _refresh_watermark(conn, notify_dir, clean_team)
        return _row_to_envelope(row)


def ack_bus_db(
    db_path: Path,
    *,
    team: str,
    msg_id: str,
    outcome: str = "closed",
) -> bool:
    """Acknowledge a claimed ``cur`` message into ``done``."""
    clean_team = validate_team_slug(team, "team")
    now = time.time()
    with open_bus_db(db_path) as conn:
        cur = conn.execute(
            """
            UPDATE bus_messages
            SET state = 'done', status = ?, lease_expires_at = NULL, updated_at = ?
            WHERE id = ? AND recipient = ? AND state = 'cur'
            """,
            (outcome, now, msg_id, clean_team),
        )
        return cur.rowcount > 0


def purge_done_bus_db(
    db_path: Path,
    *,
    older_than_seconds: float = DEFAULT_DONE_RETENTION_SECONDS,
    now: float | None = None,
) -> int:
    """Delete ``done`` rows last updated more than *older_than_seconds* ago.

    Args:
        db_path: Path to ``bus.db``.
        older_than_seconds: Retention period in seconds (must be >= 0).
        now: Optional clock override (epoch seconds), for tests.

    Returns:
        Number of rows deleted (0 when no database exists).

    Raises:
        ValueError: If *older_than_seconds* is negative or not a number.
        UnsafeDatabasePathError: If a fail-closed database check fails.
    """
    if isinstance(older_than_seconds, bool) or not isinstance(older_than_seconds, (int, float)):
        raise ValueError("older_than_seconds must be a number")
    if older_than_seconds < 0:
        raise ValueError("older_than_seconds must be >= 0")
    if not os.path.lexists(db_path):
        return 0
    cutoff = (time.time() if now is None else float(now)) - float(older_than_seconds)
    with open_bus_db(db_path) as conn:
        cur = conn.execute("DELETE FROM bus_messages WHERE state = 'done' AND updated_at < ?", (cutoff,))
        return int(cur.rowcount)


def list_inbox_bus_db(db_path: Path, *, team: str) -> list[dict[str, Any]]:
    """List pending ``new`` envelopes for *team* (read-only; empty when no database exists)."""
    clean_team = validate_team_slug(team, "team")
    with open_bus_db_readonly(db_path) as conn:
        if conn is None or not table_exists(conn, "bus_messages"):
            return []
        rows = conn.execute(
            "SELECT * FROM bus_messages WHERE recipient = ? AND state = 'new' ORDER BY created_at ASC, id ASC",
            (clean_team,),
        ).fetchall()
    return [_row_to_envelope(r) for r in rows]


def redact_encrypted_receipt(envelope: dict[str, Any]) -> dict[str, Any]:
    """W49 PQ-HPKE: redact ``subject`` and ``body`` for terminal archive receipts when encrypted."""
    if not envelope.get("encryption"):
        return dict(envelope)
    ct_raw = json.dumps(envelope["encryption"], sort_keys=True).encode("utf-8")
    digest = hashlib.sha256(ct_raw).hexdigest()
    return {
        "id": envelope.get("id", ""),
        "ts": envelope.get("ts", ""),
        "from": envelope.get("from", ""),
        "to": envelope.get("to", ""),
        "handoff_id": envelope.get("handoff_id", ""),
        "status": envelope.get("status", "closed"),
        "subject": "[REDACTED-PQ-HPKE]",
        "body": "[REDACTED-PQ-HPKE]",
        "ciphertext_sha256": digest,
        "content_authority": "tier-6-inert",
    }


def drain_maildir_to_bus_db(
    maildir_bus_dir: Path,
    db_path: Path,
    *,
    team: str,
    notify_dir: Path | None = None,
) -> dict[str, Any]:
    """REVISE (b): Import ``v1.4.x`` Maildir ``new/*.json`` envelopes into ``bus.db`` and move to ``done/``.

    An envelope whose message id collides with a different stored message, whose sender is not
    a valid slug, or whose encryption block is invalid is logged, counted in ``skipped`` and left
    in ``new/``; the drain continues. A duplicate within the same idempotency scope is moved
    to ``done/``.
    """
    clean_team = validate_team_slug(team, "team")
    new_dir = maildir_bus_dir / clean_team / "new"
    done_dir = maildir_bus_dir / clean_team / "done"
    if not new_dir.is_dir() or new_dir.is_symlink():
        return {"team": clean_team, "drained": 0, "skipped": 0}

    done_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    drained = 0
    skipped = 0
    for msg_file in sorted(new_dir.glob("*.json")):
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
            _LOG.warning("bus.db drain: skipped %s: %s", msg_file.name, exc)
            skipped += 1
            continue
        try:
            if enc is not None and not isinstance(enc, dict):
                raise InvalidEnvelopeError("encryption block must be a JSON object")
            enqueue_bus_db(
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
            )
        except (InvalidEnvelopeError, BusMessageIdConflict) as exc:
            _LOG.warning("bus.db drain: skipped %s: %s", msg_file.name, exc)
            skipped += 1
            continue
        os.replace(str(msg_file), str(done_dir / msg_file.name))
        drained += 1
    return {"team": clean_team, "drained": drained, "skipped": skipped}


def _row_to_envelope(row: sqlite3.Row) -> dict[str, Any]:
    env: dict[str, Any] = {
        "id": row["id"],
        "ts": row["ts"],
        "from": row["sender"],
        "to": row["recipient"],
        "subject": row["subject"],
        "body": row["body"],
        "handoff_id": row["handoff_id"],
        "status": row["status"],
        "directive_id": row["directive_id"],
        "attempt": int(row["attempt"]),
        "content_authority": "tier-6-inert",
    }
    if row["encryption_json"]:
        env["encryption"] = json.loads(row["encryption_json"])
    return env


__all__ = [
    "DEFAULT_BUS_DB_REL",
    "DEFAULT_DONE_RETENTION_SECONDS",
    "DEFAULT_NOTIFY_DIR_REL",
    "ENCRYPTED_SUBJECT",
    "BusMessageIdConflict",
    "InvalidEnvelopeError",
    "SchemaMigrationError",
    "ack_bus_db",
    "claim_next_bus_db",
    "drain_maildir_to_bus_db",
    "enqueue_bus_db",
    "list_inbox_bus_db",
    "open_bus_db",
    "open_bus_db_readonly",
    "purge_done_bus_db",
    "redact_encrypted_receipt",
    "validate_encrypted_envelope",
    "write_notify_watermark",
]
