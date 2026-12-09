"""_bus_db.py — Cross-repo SQLite (WAL) bus store, Maildir drain, & notify watermark (``v1.5.0`` Phase 2).

Stores **only** explicitly addressed cross-repo ``bus_messages`` (``UNIQUE(idempotency_key)``
and atomic lease claims). Never holds workspace-private docs or conversations.

Security invariants:
- ``0o600`` DB file with explicit ``0o077`` umask covering ``-wal``/``-shm`` sidecars.
- Symlink refusal on parent dir and DB file.
- W49 PQ-HPKE compatibility: encrypted envelopes store ciphertext + plaintext routing AAD
  only and are NEVER indexed into plaintext FTS5; :func:`redact_encrypted_receipt` redacts
  ``subject`` and ``body`` for terminal archive receipts.
- REVISE (b): :func:`drain_maildir_to_bus_db` imports ``v1.4.x`` Maildir ``new/*.json``
  envelopes into ``bus.db`` for mixed-version host compatibility.
- 1-line atomic JSON watermark ``~/.agentteams/notify/<team>.json`` for ``<1 ms`` hooks.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any, Iterator

from agentteams._coord_team_discovery import validate_team_slug

DEFAULT_BUS_DB_REL = Path(".agentteams") / "bus.db"
DEFAULT_NOTIFY_DIR_REL = Path(".agentteams") / "notify"

_SCHEMA_SQL = """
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
    idempotency_key TEXT UNIQUE,
    encryption_json TEXT,
    state TEXT NOT NULL DEFAULT 'new',
    attempt INTEGER NOT NULL DEFAULT 0,
    lease_expires_at REAL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_bus_recipient_state
    ON bus_messages (recipient, state, created_at);
"""


def _check_safe_path(path: Path) -> None:
    if path.parent.is_symlink():
        raise ValueError(f"refusing symlink parent directory: {path.parent}")
    if path.is_symlink():
        raise ValueError(f"refusing symlink path: {path}")


@contextlib.contextmanager
def open_bus_db(db_path: Path) -> Iterator[sqlite3.Connection]:
    """Open cross-repo SQLite WAL DB with ``0o600`` / ``0o077`` umask."""
    _check_safe_path(db_path)
    db_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if db_path.parent.is_symlink():
        raise ValueError(f"refusing symlink parent directory: {db_path.parent}")
    if os.name == "posix":
        os.chmod(db_path.parent, 0o700)

    old_umask = os.umask(0o077) if os.name == "posix" else 0
    try:
        conn = sqlite3.connect(str(db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.executescript(_SCHEMA_SQL)
        if os.name == "posix" and db_path.is_file():
            os.chmod(db_path, 0o600)
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()
    finally:
        if os.name == "posix":
            os.umask(old_umask)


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
    """Enqueue a cross-repo envelope into ``bus.db`` with ``UNIQUE(idempotency_key)`` deduplication."""
    clean_to = validate_team_slug(recipient, "recipient")
    clean_from = validate_team_slug(sender, "sender")
    now = time.time()
    ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))
    mid = msg_id or f"{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime(now))}-{uuid.uuid4().hex[:8]}"
    enc_json = json.dumps(encryption) if encryption is not None else None
    idem = idempotency_key.strip() if isinstance(idempotency_key, str) and idempotency_key.strip() else None

    with open_bus_db(db_path) as conn:
        if idem is not None:
            existing = conn.execute(
                "SELECT id, status FROM bus_messages WHERE idempotency_key = ?",
                (idem,),
            ).fetchone()
            if existing is not None:
                return {"id": existing["id"], "deduplicated": True, "to": clean_to, "from": clean_from}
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


def list_inbox_bus_db(db_path: Path, *, team: str) -> list[dict[str, Any]]:
    """List pending ``new`` envelopes for *team* from ``bus.db``."""
    clean_team = validate_team_slug(team, "team")
    if not db_path.is_file():
        return []
    with open_bus_db(db_path) as conn:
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
    """REVISE (b): Import ``v1.4.x`` Maildir ``new/*.json`` envelopes into ``bus.db`` and move to ``done/``."""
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
        enqueue_bus_db(
            db_path,
            recipient=clean_team,
            sender=str(raw.get("from") or "unknown"),
            subject=str(raw.get("subject") or ""),
            body=str(raw.get("body") or ""),
            handoff_id=str(raw.get("handoff_id") or ""),
            status=str(raw.get("status") or "open"),
            directive_id=str(raw.get("directive_id") or ""),
            idempotency_key=raw.get("idempotency_key") or f"maildir:{raw.get('id') or msg_file.stem}",
            encryption=raw.get("encryption") if isinstance(raw.get("encryption"), dict) else None,
            msg_id=str(raw.get("id") or msg_file.stem),
            notify_dir=notify_dir,
        )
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
    "DEFAULT_NOTIFY_DIR_REL",
    "ack_bus_db",
    "claim_next_bus_db",
    "drain_maildir_to_bus_db",
    "enqueue_bus_db",
    "list_inbox_bus_db",
    "open_bus_db",
    "redact_encrypted_receipt",
    "write_notify_watermark",
]
