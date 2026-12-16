"""_local_db_index.py — the memory-index search through ``local.db`` (Phase 2 PR-6).

:func:`hydrate` fills ``<project>/.agentteams/local.db`` from the memory index's own source files, keeping
only those git tracks, and :func:`search` answers a lexical query from it. ``local.db`` is disposable: the
committed ``references/memory-index.json`` stays the fallback for every case this module cannot answer.

**Writers and readers are separate (C4).** Only :func:`hydrate` writes. :func:`search` opens the database
``mode=ro`` and never creates, hydrates or repairs anything. Hydration leaves the file in rollback-journal
mode, because reading a WAL database makes SQLite create ``-wal``/``-shm`` files; a WAL database without
them is not read at all.

**Staleness is checked on every query, by content.** The set of current source paths must equal the set
recorded at hydration, and each file's SHA-256 must equal the recorded one. Timestamps are not used. Any
difference (a source edited, added, removed or newly excluded) gives a reason instead of hits, and the
caller uses the JSON index. A source git does not track is never hydrated, so it counts as missing too:
the JSON index may hold it, and dropping it silently would lose results.

**C6.** A file holding an encrypted envelope is recorded by hash only; none of its text is indexed.
Hits are Tier-6 read content, like every memory-index hit (C-4).
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import re
import sqlite3
import subprocess
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agentteams import memory_index as mi
from agentteams._local_db import (
    DEFAULT_LOCAL_DB_REL, SIDECAR_SUFFIXES, UnsafeDatabasePathError, build_fts_match_query, open_local_db,
    open_local_db_readonly, table_exists, verify_ancestors,
)

#: Bumped when the hydrated rows change meaning; any other recorded value is stale.
LOCAL_INDEX_FORMAT = "fts5-memory-v1"
#: Seconds allowed for the one ``git ls-files`` call of a hydration.
_GIT_TIMEOUT_S = 30
#: Documents FTS5 ranks first that are then rescored (more when *k* is larger).
_MIN_CANDIDATES = 20
_INDEXED, _EMPTY, _ENCRYPTED = "indexed", "empty", "encrypted"
#: An encrypted handoff body (its BEGIN line), or an envelope's ciphertext field (``_coord_crypto``).
_ENCRYPTED_RE = re.compile(r'^\s*<!-- AGENTTEAMS-ENC:BEGIN\b|"ciphertext_b64"\s*:', re.MULTILINE)

_LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class HydrateResult:
    """What one hydration stored.

    Attributes:
        db_path: The database written.
        indexed: Documents in the full-text index.
        encrypted: Files recorded by hash only because they hold encrypted content (C6).
        untracked: Project-relative sources left out because git does not track them.
        recreated: True when a corrupt database was deleted and built again.
    """

    db_path: Path
    indexed: int
    encrypted: int
    untracked: tuple[str, ...]
    recreated: bool


@dataclass(frozen=True)
class SearchResult:
    """The answer to one query.

    Attributes:
        hits: Hits shaped like :func:`agentteams.memory_index.query_index`'s, or ``None``: use the JSON index.
        reason: Why ``hits`` is ``None``; ``None`` itself when there is simply no ``local.db``.
        hydrated_at: When the database was built (ISO 8601, UTC), with ``hits``.
    """

    hits: list[dict[str, Any]] | None
    reason: str | None = None
    hydrated_at: str | None = None


def local_db_path(root: Path) -> Path:
    """The workspace-local database of a project.

    Args:
        root: The project root. Made absolute but not resolved, so a symlinked folder is refused (C3).

    Returns:
        ``<root>/.agentteams/local.db``.
    """
    return Path(os.path.abspath(root)) / DEFAULT_LOCAL_DB_REL


def _tracked_files(root: Path) -> set[str]:
    """Project-relative paths of the files git tracks under *root*; raises ``RuntimeError`` without an answer."""
    from agentteams.git_exec import run_git, scrubbed_env

    try:
        proc = run_git(root, "ls-files", "-z", hardened=True, env=scrubbed_env(), timeout=_GIT_TIMEOUT_S, text=False)
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError(f"could not run git ({type(exc).__name__})") from exc
    if proc.returncode != 0:
        detail = proc.stderr.decode("utf-8", "replace").strip().splitlines()
        raise RuntimeError(f"git ls-files failed: {detail[0] if detail else f'exit {proc.returncode}'}")
    return {os.fsdecode(rel) for rel in proc.stdout.split(b"\0") if rel}


def _split_tracked(root: Path, sources: Iterable[Path]) -> tuple[list[tuple[str, Path]], list[str]]:
    """``(tracked (stored path, file) pairs, untracked stored paths)``; a symlink's target must be tracked as well."""
    tracked = _tracked_files(root)
    real_root = Path(os.path.realpath(root))
    kept: list[tuple[str, Path]] = []
    left_out: list[str] = []
    for path in dict.fromkeys(sources):
        rel = mi.store_path(path, root)
        target = Path(os.path.realpath(path))
        ok = rel in tracked and target.is_relative_to(real_root) and str(target.relative_to(real_root)) in tracked
        if ok:
            kept.append((rel, path))
        else:
            left_out.append(rel)
    return kept, left_out


def _store(conn: sqlite3.Connection, sources: list[tuple[str, Path]], now: float) -> tuple[int, int]:
    """Replace every hydrated row in the open transaction; return ``(indexed, encrypted)``."""
    for table in ("fts_corpus", "fts_docs", "fts_sources", "fts_meta"):
        conn.execute(f"DELETE FROM {table}")
    doc_id = encrypted = 0
    for rel, path in sources:
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            _LOG.warning("local.db: %s is unreadable (%s); its text is not indexed", rel, type(exc).__name__)
            _add_source(conn, rel, None, "", _EMPTY)
            continue
        text_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()  # of the text read here, not a second read
        if _ENCRYPTED_RE.search(text):
            encrypted += 1
            _add_source(conn, rel, None, text_hash, _ENCRYPTED)
            continue
        jsonl = mi._is_jsonl(path.name)
        built = mi._index_document(doc_id, rel, path.name, text, jsonl=jsonl, source_mtime=0.0)
        if built is None:
            _add_source(conn, rel, None, text_hash, _EMPTY)
        else:
            doc = built[0]
            body = "\n".join(mi._record_texts(text)) if jsonl else text
            _add_source(conn, rel, doc_id, text_hash, _INDEXED, doc)
            # The body is stored once, in fts_corpus; fts_docs keeps the catalogue row export_memory_json lists.
            conn.execute("INSERT INTO fts_docs (doc_id, rel_path, title, updated_at) VALUES (?, ?, ?, ?)",
                         (str(doc_id), rel, doc["title"], now))
            conn.execute("INSERT INTO fts_corpus (rowid, doc_id, rel_path, title, body) VALUES (?, ?, ?, ?, ?)",
                         (doc_id, str(doc_id), rel, doc["title"], body))
            doc_id += 1
    conn.execute("INSERT INTO fts_corpus (fts_corpus) VALUES ('optimize')")
    conn.executemany("INSERT INTO fts_meta (key, value) VALUES (?, ?)", [
        ("format", LOCAL_INDEX_FORMAT), ("hydrated_at", mi._utc_now_iso()), ("documents", str(doc_id))])
    return doc_id, encrypted


def _add_source(conn: sqlite3.Connection, rel: str, doc_id: int | None, source_hash: str, status: str,
                doc: dict[str, Any] | None = None) -> None:
    doc = doc or {}
    conn.execute(
        "INSERT INTO fts_sources (rel_path, doc_id, source_hash, status, length, snippet, paragraphs_json) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (rel, doc_id, source_hash, status, doc.get("length", 0), doc.get("snippet", ""),
         json.dumps(doc.get("paragraphs", []))))


def _is_corrupt(exc: sqlite3.Error) -> bool:
    return str(getattr(exc, "sqlite_errorname", "")).startswith(("SQLITE_CORRUPT", "SQLITE_NOTADB"))


def _write(db_path: Path, sources: list[tuple[str, Path]]) -> tuple[int, int]:
    """One hydration in one transaction, so a reader sees the old rows or the new ones, never a mix."""
    with open_local_db(db_path) as conn:
        conn.execute("PRAGMA secure_delete=ON;")  # a source excluded since the last run leaves no text behind
        conn.execute("BEGIN IMMEDIATE")
        counts = _store(conn, sources, time.time())
        conn.commit()
        conn.execute("PRAGMA journal_mode=DELETE;")  # a later read then creates no -wal / -shm
    return counts


def hydrate(root: Path, sources: Iterable[Path]) -> HydrateResult:
    """Build or rebuild ``local.db`` from the git-tracked files among *sources*. The only writer here.

    Every hydrated row is replaced in one transaction; other tables (handoff cards) are kept. Running it
    again on unchanged sources gives the same index. A database SQLite reports as corrupt is deleted and
    built again. The path checks of :func:`agentteams._local_db.secure_connect` run first, and they set
    ``.agentteams/`` to mode ``0700``.

    Args:
        root: The project root.
        sources: The memory index's source files (absolute, under *root*).

    Returns:
        What was stored and what was left out.

    Raises:
        RuntimeError: If git cannot say which files are tracked.
        UnsafeDatabasePathError: If a path, owner, mode or schema check fails, or on a non-POSIX platform.
        OSError: If the database cannot be created or written.
        sqlite3.Error: If SQLite rejects the write (for example no FTS5, or a lock held too long).
    """
    db_path = local_db_path(root)
    kept, left_out = _split_tracked(root, sources)
    recreated = False
    try:
        indexed, encrypted = _write(db_path, kept)
    except sqlite3.DatabaseError as exc:
        if not _is_corrupt(exc):
            raise
        recreated = True  # disposable, and the failed open already verified the path and every sidecar
        for suffix in ("", *SIDECAR_SUFFIXES):
            db_path.with_name(db_path.name + suffix).unlink(missing_ok=True)
        indexed, encrypted = _write(db_path, kept)
    return HydrateResult(db_path, indexed, encrypted, tuple(left_out), recreated)


def _stale_reason(conn: sqlite3.Connection, root: Path, sources: Iterable[Path]) -> str | None:
    """Why the hydrated rows do not describe the current *sources* exactly, or ``None`` when they do."""
    if not table_exists(conn, "fts_meta") or not table_exists(conn, "fts_sources"):
        return "it has not been hydrated"
    found = conn.execute("SELECT value FROM fts_meta WHERE key = 'format'").fetchone()
    if found is None:
        return "it has not been hydrated"
    if found["value"] != LOCAL_INDEX_FORMAT:
        return "its format is not the current one"
    recorded = {r["rel_path"]: r["source_hash"] for r in conn.execute("SELECT rel_path, source_hash FROM fts_sources")}
    current = {mi.store_path(p, root): p for p in sources}
    if missing := sorted(current.keys() - recorded.keys()):
        return f"it does not hold {len(missing)} source file(s) (new, or not tracked by git), such as {missing[0]}"
    if gone := sorted(recorded.keys() - current.keys()):
        return f"{len(gone)} file(s) it holds are no longer sources, such as {gone[0]}"
    for rel, path in current.items():
        if mi._source_text_hash(path) != recorded[rel]:
            return f"{rel} changed"
    return None


def _query_terms(query: str) -> list[str]:
    """The distinct words of *query*, without those the JSON index ignores (stopwords, one or two letters)."""
    kept: dict[str, None] = {}
    for term in query.split():
        bare = re.sub(r"\W", "", term).lower()
        if bare and bare not in mi._STOPWORDS and not (len(bare) < 3 and bare.isalpha()):
            kept[term] = None
    return list(kept)


def _rescore(conn: sqlite3.Connection, terms: list[str],
             rowids: list[int]) -> tuple[dict[int, float], dict[str, float]]:
    """BM25 scores for *rowids* with the JSON index's formula and parameters, and each term's IDF.

    FTS5's own ``bm25()`` picks the candidates, but its IDF is lower and is clamped near zero for a common
    word, so the confidence thresholds, which are set for the JSON index's scale, would not fit it. Term
    counts and document frequencies come from FTS5, so they keep its stemming.
    """
    total, avgdl = conn.execute(
        "SELECT count(*), avg(length) FROM fts_sources WHERE status = ?", (_INDEXED,)).fetchone()
    lengths = dict(conn.execute("SELECT doc_id, length FROM fts_sources WHERE status = ?", (_INDEXED,)).fetchall())
    scores = dict.fromkeys(rowids, 0.0)
    idf: dict[str, float] = {}
    # highlight() adds one character per match, so the growth of the text is the term's count in the column.
    grown = " + ".join(f"length(highlight(fts_corpus, {col}, char(1), '')) - length({name})"
                       for col, name in ((1, "rel_path"), (2, "title"), (3, "body")))
    for term in terms:
        match = build_fts_match_query(term)
        df = conn.execute("SELECT count(*) FROM fts_corpus WHERE fts_corpus MATCH ?", (match,)).fetchone()[0]
        idf[term] = math.log(1.0 + (total - df + 0.5) / (df + 0.5))
        counts = conn.execute(
            f"SELECT rowid, {grown} FROM fts_corpus WHERE fts_corpus MATCH ? "
            f"AND rowid IN ({','.join('?' * len(rowids))})", (match, *rowids))
        for rowid, tf in counts.fetchall():
            norm = mi._K1 * (1.0 - mi._B + mi._B * lengths[rowid] / (avgdl or 1.0))
            scores[rowid] += idf[term] * tf * (mi._K1 + 1.0) / (tf + norm)
    return scores, idf


def _ranked(conn: sqlite3.Connection, query: str, k: int) -> list[dict[str, Any]]:
    build_fts_match_query(query)  # C5: the caps apply to the query as given
    terms = _query_terms(query)
    match = build_fts_match_query(" ".join(terms), match_any=True)
    if not match:
        return []
    rowids = [r[0] for r in conn.execute(
        "SELECT rowid FROM fts_corpus WHERE fts_corpus MATCH ? ORDER BY bm25(fts_corpus), rowid LIMIT ?",
        (match, max(k, _MIN_CANDIDATES))).fetchall()]
    if not rowids:
        return []
    scores, idf = _rescore(conn, terms, rowids)
    ranked = sorted(scores.items(), key=lambda item: (-item[1], item[0]))[:k]
    documents = {}
    for rowid, _score in ranked:
        row = conn.execute("SELECT s.rel_path, d.title, s.snippet, s.paragraphs_json FROM fts_docs d "
                           "JOIN fts_sources s ON s.rel_path = d.rel_path WHERE s.doc_id = ?", (rowid,)).fetchone()
        documents[rowid] = {"path": row[0], "title": row[1], "snippet": row[2], "paragraphs": json.loads(row[3])}
    words = {word: idf[term] for term in terms for word in mi._with_parts(mi._tokenize(term))}
    # The JSON index's own formatter, so a hit has the same fields, snippet choice and confidence labels.
    return mi._ranked_hits({"documents": documents}, ranked, q_terms=list(words), idf_map=words, strategy="lexical")


def _needs_sidecars(db_path: Path) -> bool:
    """True when a read would make SQLite create files: WAL mode (header byte 19) and no ``-wal``/``-shm``."""
    fd = os.open(db_path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    with os.fdopen(fd, "rb") as fh:
        header = fh.read(20)
    return header[19:20] == b"\x02" and not all(
        os.path.lexists(db_path.with_name(db_path.name + suffix)) for suffix in ("-wal", "-shm"))


def search(root: Path, sources: Callable[[], Iterable[Path]], query: str, *, k: int = 5) -> SearchResult:
    """Answer a lexical memory-index query from ``local.db`` when it is present, safe and current.

    Read-only: nothing is created, hydrated, repaired or re-moded. Any problem is returned as a reason, so
    the caller can fall back to ``memory-index.json``.

    Args:
        root: The project root.
        sources: Returns the current source files of the memory index, the same set the JSON index is built
            from. Called only once the database is open, so an absent one costs nothing.
        query: Free text, matched literally (no FTS5 operators). Over 512 characters or 32 terms is a reason.
        k: The most hits to return.

    Returns:
        The hits, or why there are none to use.

    Raises:
        Nothing for an absent, stale, corrupt, unsafe or unsupported database.
    """
    db_path = local_db_path(root)
    if not os.path.lexists(db_path):
        return SearchResult(None)
    try:
        verify_ancestors(db_path.parent)  # C3, before the file is touched at all
        if _needs_sidecars(db_path):
            return SearchResult(None, "unreadable: it is in WAL mode, and reading it would create files")
        with open_local_db_readonly(db_path) as conn:
            if conn is None:
                return SearchResult(None)
            conn.execute("BEGIN")  # one snapshot for the staleness check and the query
            reason = _stale_reason(conn, root, sources())
            if reason:
                return SearchResult(None, f"stale: {reason}")
            hits = _ranked(conn, query, k)
            stamp = conn.execute("SELECT value FROM fts_meta WHERE key = 'hydrated_at'").fetchone()
            return SearchResult(hits, None, str(stamp["value"]) if stamp else None)
    except UnsafeDatabasePathError as exc:
        return SearchResult(None, f"unsafe or unsupported: {exc}")
    except sqlite3.Error as exc:
        return SearchResult(None, f"unreadable: {exc}")
    except (OSError, ValueError, TypeError, KeyError) as exc:
        return SearchResult(None, f"{exc}")


def project_sources(root: Path) -> list[Path]:
    """The memory index's current sources, for a caller with no manifest (the recall MCP server).

    Reads the ``memory_index_*`` keys of the project's own brief, as the manifest carries them. If that is
    not the brief the database was hydrated with and the source sets differ, the database counts as stale.

    Args:
        root: The project root.

    Returns:
        The source files.

    Raises:
        OSError: If the brief cannot be read.
        ValueError: If it is not a JSON object.
    """
    from agentteams.cli.artifacts import _memory_index_sources
    from agentteams.memory_index_surfaces import resolve_brief

    brief = resolve_brief(root)
    data = json.loads(brief.read_text(encoding="utf-8")) if brief is not None else {}
    if not isinstance(data, dict):
        raise ValueError(f"the brief {brief} is not a JSON object")
    manifest = {key: value for key, value in data.items() if key.startswith("memory_index_")}
    return _memory_index_sources({**manifest, "existing_project_path": str(root)}, root)


__all__ = ["LOCAL_INDEX_FORMAT", "HydrateResult", "SearchResult", "hydrate", "local_db_path", "project_sources",
           "search"]
