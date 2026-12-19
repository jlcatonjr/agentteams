"""_bus_db_schema.py — ``bus.db`` schema (version 3) and its in-place migrations.

Split from :mod:`agentteams._bus_db` (CH-07 line ceiling). Only ``_bus_db`` imports it.
Every migration runs inside one ``BEGIN IMMEDIATE`` transaction, so a failure leaves the
previous schema untouched:

- 1.5.0 pre-hardening: ``idempotency_key`` unique table-wide -> scoped to ``(sender, recipient)``.
- 1.5.x -> v2: the Protocol v2 columns are added with ``ALTER TABLE ADD COLUMN``.
- v2 -> v3: ``claimed_by`` (the claim's owner) is added the same way.
"""

from __future__ import annotations

import contextlib
import logging
import sqlite3

_LOG = logging.getLogger("agentteams._bus_db")


class SchemaMigrationError(ValueError):
    """An existing ``bus.db`` schema cannot be recognised or migrated safely."""


_V1_TABLE_SQL = """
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
    updated_at REAL NOT NULL"""

#: Protocol v2 columns, added in place to a 1.5.x database by :func:`_migrate_added_columns`.
#: Timestamps are canonical ``YYYY-MM-DDTHH:MM:SSZ`` text (the Maildir form), so they sort.
_V2_COLUMNS: tuple[tuple[str, str], ...] = (
    ("correlation_id", "TEXT NOT NULL DEFAULT ''"),
    ("in_reply_to", "TEXT NOT NULL DEFAULT ''"),
    ("message_type", "TEXT NOT NULL DEFAULT ''"),
    ("priority", "TEXT NOT NULL DEFAULT ''"),
    ("expires_at", "TEXT"),
    ("not_before", "TEXT"),
    ("is_ack_reply", "INTEGER NOT NULL DEFAULT 0"),
    ("artifacts", "TEXT"),
    ("enc_version", "INTEGER NOT NULL DEFAULT 0"),
    ("to_agent", "TEXT NOT NULL DEFAULT ''"),
    ("from_agent", "TEXT NOT NULL DEFAULT ''"),
    ("to_instance", "TEXT NOT NULL DEFAULT ''"),
    ("from_instance", "TEXT NOT NULL DEFAULT ''"),
    ("claimed_at", "TEXT"),
    ("lease_seconds", "INTEGER"),
    ("lease_renewals", "INTEGER NOT NULL DEFAULT 0"),
    ("last_nack_reason", "TEXT NOT NULL DEFAULT ''"),
    ("last_nack_at", "TEXT"),
    ("dlq_reason", "TEXT NOT NULL DEFAULT ''"),
)

#: Schema 3: the claim's owner as JSON ``{"agent", "instance_id"}``; ``NULL`` when none is recorded.
_V3_COLUMNS: tuple[tuple[str, str], ...] = (("claimed_by", "TEXT"),)

_TABLE_SQL = (
    _V1_TABLE_SQL + "".join(f",\n    {name} {ddl}" for name, ddl in (*_V2_COLUMNS, *_V3_COLUMNS)) + "\n);\n"
)

SCHEMA_VERSION = 3
#: Row states. ``dlq`` holds dead-lettered envelopes (permanent nack, TTL expiry).
BUS_STATES: tuple[str, ...] = ("new", "cur", "done", "dlq")

# F6: an idempotency key is unique per (sender, recipient), never table-wide, so one sender
# cannot pre-claim a key and silently suppress another team's message.
_INDEX_STATEMENTS = (
    "CREATE INDEX IF NOT EXISTS idx_bus_recipient_state ON bus_messages (recipient, state, created_at)",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_bus_idem_scope ON bus_messages (sender, recipient, idempotency_key)",
    "CREATE INDEX IF NOT EXISTS idx_bus_not_before ON bus_messages (not_before)",
    "CREATE INDEX IF NOT EXISTS idx_bus_expires_at ON bus_messages (expires_at)",
)

_BUS_ALLOWED_OBJECTS = {
    "bus_messages": "table",
    "idx_bus_recipient_state": "index",
    "idx_bus_idem_scope": "index",
    "idx_bus_not_before": "index",
    "idx_bus_expires_at": "index",
}

_BUS_V1_COLUMNS = (
    "id", "ts", "sender", "recipient", "subject", "body", "handoff_id", "status", "directive_id",
    "idempotency_key", "encryption_json", "state", "attempt", "lease_expires_at", "created_at", "updated_at",
)
_BUS_COLUMNS = _BUS_V1_COLUMNS + tuple(name for name, _ddl in (*_V2_COLUMNS, *_V3_COLUMNS))

#: Every key a Maildir envelope (``_coord_bus``) can carry -> the ``bus.db`` column holding it.
#: ``None`` marks a key that is returned to the caller but never persisted. The parity test in
#: ``tests/test_bus_db_v2.py`` fails when ``_coord_bus`` writes a key missing from this map.
ENVELOPE_KEY_COLUMNS: dict[str, str | None] = {
    "id": "id", "ts": "ts", "from": "sender", "to": "recipient", "subject": "subject", "body": "body",
    "handoff_id": "handoff_id", "status": "status", "directive_id": "directive_id",
    "idempotency_key": "idempotency_key", "encryption": "encryption_json", "attempt": "attempt",
    "lease_expires_at": "lease_expires_at", "claimed_path": None,
    **{name: name for name, _ddl in (*_V2_COLUMNS, *_V3_COLUMNS)},
}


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


def _migrate_added_columns(conn: sqlite3.Connection) -> list[str]:
    """Add any missing v2 or v3 column to an older ``bus_messages`` (``ALTER TABLE ADD COLUMN``).

    Runs inside the caller's ``BEGIN IMMEDIATE`` transaction, so a failure leaves the old schema
    untouched. Existing rows take each column's default (empty / ``NULL`` / ``0``).
    """
    present = {r["name"] for r in conn.execute("PRAGMA table_info(bus_messages)").fetchall()}
    missing_v1 = [c for c in _BUS_V1_COLUMNS if c not in present]
    if missing_v1:
        raise SchemaMigrationError(f"cannot migrate bus_messages: missing columns {missing_v1}")
    added: list[str] = []
    for name, ddl in (*_V2_COLUMNS, *_V3_COLUMNS):
        if name not in present:
            conn.execute(f"ALTER TABLE bus_messages ADD COLUMN {_quote_ident(name)} {ddl}")
            added.append(name)
    return added


def _bus_setup(conn: sqlite3.Connection) -> None:
    """Create the table, then re-check for the old schema, migrate and index in one transaction."""
    conn.executescript(_TABLE_SQL)
    conn.execute("BEGIN IMMEDIATE")
    committed = False
    migrated = False
    added: list[str] = []
    try:
        added = _migrate_added_columns(conn)  # under the write lock, before the idem rebuild
        if _old_global_idem_unique(conn):  # re-checked under the write lock
            _migrate_idem_scope(conn)
            migrated = True
        for stmt in _INDEX_STATEMENTS:
            conn.execute(stmt)
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        conn.execute("COMMIT")
        committed = True
    finally:
        if not committed:
            # A failing ROLLBACK must not replace the exception that caused it.
            with contextlib.suppress(sqlite3.Error):
                conn.execute("ROLLBACK")
    if migrated:
        _LOG.warning("bus.db: migrated idempotency_key uniqueness to (sender, recipient, idempotency_key)")
    if added:
        _LOG.warning("bus.db: migrated schema to version %d (added %d columns)", SCHEMA_VERSION, len(added))
