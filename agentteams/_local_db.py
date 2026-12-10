"""_local_db.py — Workspace-local SQLite (WAL + FTS5) store for ``v1.5.0`` Phase 2.

Stores strictly this repository's:
- ``fts_corpus`` (BM25 full-text search over local docs/memories)
- ``handoff_cards`` (compact ~150-token structured intra-team handoff cards)
- ``conversation_entries`` (local session pointers)

Never stores cross-repo bus envelopes or PQ-HPKE decrypted peer content.
Enforces ``0o600`` permissions with explicit ``0o077`` umask (covering ``-wal``/``-shm``)
and rejects symlinks on parent dir and DB file.
"""

from __future__ import annotations

import contextlib
import json
import os
import sqlite3
import time
from pathlib import Path
from typing import Any, Iterator

DEFAULT_LOCAL_DB_REL = Path(".agentteams") / "local.db"

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS fts_docs (
    doc_id TEXT PRIMARY KEY,
    rel_path TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL DEFAULT '',
    mtime_ns INTEGER NOT NULL DEFAULT 0,
    updated_at REAL NOT NULL
);

CREATE VIRTUAL TABLE IF NOT EXISTS fts_corpus USING fts5(
    doc_id UNINDEXED,
    rel_path,
    title,
    body,
    tokenize='porter unicode61'
);

CREATE TABLE IF NOT EXISTS handoff_cards (
    card_id TEXT PRIMARY KEY,
    from_agent TEXT NOT NULL,
    to_agent TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open',
    summary TEXT NOT NULL,
    artifacts_json TEXT NOT NULL DEFAULT '[]',
    conversation_ref TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS conversation_entries (
    entry_id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    agent TEXT NOT NULL,
    summary TEXT NOT NULL,
    created_at REAL NOT NULL
);
"""


def _check_safe_path(db_path: Path) -> None:
    if db_path.parent.is_symlink():
        raise ValueError(f"refusing symlink parent directory: {db_path.parent}")
    if db_path.is_symlink():
        raise ValueError(f"refusing symlink database path: {db_path}")


@contextlib.contextmanager
def open_local_db(db_path: Path) -> Iterator[sqlite3.Connection]:
    """Open workspace-local SQLite WAL+FTS5 DB with ``0o600`` / ``0o077`` umask."""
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
        conn.execute("PRAGMA foreign_keys=ON;")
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


def upsert_fts_doc(
    db_path: Path,
    *,
    doc_id: str,
    rel_path: str,
    title: str,
    body: str,
    mtime_ns: int = 0,
) -> None:
    """Incrementally upsert a workspace-local document into ``fts_docs`` and ``fts_corpus``."""
    now = time.time()
    with open_local_db(db_path) as conn:
        conn.execute(
            """
            INSERT INTO fts_docs (doc_id, rel_path, title, body, mtime_ns, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(doc_id) DO UPDATE SET
                rel_path=excluded.rel_path,
                title=excluded.title,
                body=excluded.body,
                mtime_ns=excluded.mtime_ns,
                updated_at=excluded.updated_at
            """,
            (doc_id, rel_path, title, body, int(mtime_ns), now),
        )
        conn.execute("DELETE FROM fts_corpus WHERE doc_id = ?", (doc_id,))
        conn.execute(
            "INSERT INTO fts_corpus (doc_id, rel_path, title, body) VALUES (?, ?, ?, ?)",
            (doc_id, rel_path, title, body),
        )


def search_fts(db_path: Path, query: str, *, limit: int = 10) -> list[dict[str, Any]]:
    """Run a BM25-ranked FTS5 query against workspace-local ``fts_corpus``."""
    cleaned = query.strip()
    if not cleaned or not db_path.is_file():
        return []
    with open_local_db(db_path) as conn:
        rows = conn.execute(
            """
            SELECT doc_id, rel_path, title, bm25(fts_corpus) AS score
            FROM fts_corpus
            WHERE fts_corpus MATCH ?
            ORDER BY score ASC
            LIMIT ?
            """,
            (cleaned, max(1, int(limit))),
        ).fetchall()
    return [
        {
            "doc_id": r["doc_id"],
            "rel_path": r["rel_path"],
            "title": r["title"],
            "score": float(r["score"]),
            "provenance": "workspace-local",
        }
        for r in rows
    ]


def put_handoff_card(
    db_path: Path,
    *,
    card_id: str,
    from_agent: str,
    to_agent: str,
    summary: str,
    status: str = "open",
    artifacts: list[str] | None = None,
    conversation_ref: str = "",
) -> dict[str, Any]:
    """Store a compact intra-team handoff card in ``local.db``."""
    now = time.time()
    arts_json = json.dumps(list(artifacts or []))
    with open_local_db(db_path) as conn:
        conn.execute(
            """
            INSERT INTO handoff_cards
                (card_id, from_agent, to_agent, status, summary, artifacts_json, conversation_ref, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(card_id) DO UPDATE SET
                from_agent=excluded.from_agent,
                to_agent=excluded.to_agent,
                status=excluded.status,
                summary=excluded.summary,
                artifacts_json=excluded.artifacts_json,
                conversation_ref=excluded.conversation_ref,
                updated_at=excluded.updated_at
            """,
            (card_id, from_agent, to_agent, status, summary, arts_json, conversation_ref, now, now),
        )
    return {
        "card_id": card_id,
        "from_agent": from_agent,
        "to_agent": to_agent,
        "status": status,
        "summary": summary,
        "artifacts": list(artifacts or []),
        "conversation_ref": conversation_ref,
    }


def list_handoff_cards(
    db_path: Path,
    *,
    to_agent: str | None = None,
    status: str | None = None,
) -> list[dict[str, Any]]:
    """List compact intra-team handoff cards from ``local.db``."""
    if not db_path.is_file():
        return []
    clauses: list[str] = []
    params: list[Any] = []
    if to_agent:
        clauses.append("to_agent = ?")
        params.append(to_agent)
    if status:
        clauses.append("status = ?")
        params.append(status)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with open_local_db(db_path) as conn:
        rows = conn.execute(
            f"SELECT * FROM handoff_cards {where} ORDER BY updated_at DESC",
            tuple(params),
        ).fetchall()
    return [
        {
            "card_id": r["card_id"],
            "from_agent": r["from_agent"],
            "to_agent": r["to_agent"],
            "status": r["status"],
            "summary": r["summary"],
            "artifacts": json.loads(r["artifacts_json"]),
            "conversation_ref": r["conversation_ref"],
        }
        for r in rows
    ]


def export_memory_json(db_path: Path, output_path: Path) -> dict[str, Any]:
    """REVISE (a): Opt-in JSON export of ``fts_docs`` for CI/schema consumers during deprecation."""
    if output_path.is_symlink():
        raise ValueError(f"refusing symlink export target: {output_path}")
    docs: list[dict[str, Any]] = []
    if db_path.is_file():
        with open_local_db(db_path) as conn:
            rows = conn.execute(
                "SELECT doc_id, rel_path, title, mtime_ns, updated_at FROM fts_docs ORDER BY rel_path ASC"
            ).fetchall()
        docs = [dict(r) for r in rows]
    payload = {"schema_version": 1, "source": "local.db", "count": len(docs), "documents": docs}
    output_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = output_path.with_name(f".{output_path.name}.tmp.{os.getpid()}")
    tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, output_path)
    return payload


__all__ = [
    "DEFAULT_LOCAL_DB_REL",
    "export_memory_json",
    "list_handoff_cards",
    "open_local_db",
    "put_handoff_card",
    "search_fts",
    "upsert_fts_doc",
]
