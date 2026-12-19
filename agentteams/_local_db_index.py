"""_local_db_index.py — the memory-index search through ``local.db`` (Phase 2 PR-6).

:func:`hydrate` fills ``<project>/.agentteams/local.db`` from the memory index's own source files, and
:func:`search` answers a lexical query from it. Some sources (``workSummaries/``) are gitignored, so the
database can hold text git does not: it must itself be ignored, and hydration refuses when git does not confirm
that (:func:`verify_git_ignored`). ``references/memory-index.json`` stays the fallback for every case this
module cannot answer.

**Writers and readers are separate (C4).** Only :func:`hydrate` writes. :func:`search` opens the database
``mode=ro`` and never creates, hydrates or repairs anything. Hydration works in rollback-journal mode,
because reading a WAL database makes SQLite create ``-wal``/``-shm`` files; a WAL database without them is not
read at all. With them, the search opens the ``-shm`` read-only (``readonly_shm``), so it never rewrites one that a
crashed writer left behind. Hydrations of one project run one at a time (:func:`_hydration_lock`).

**The database only ranks.** A hit's title, snippet and paragraphs are extracted from its source file during
the query, from the same bytes whose hash is compared, and its path must be a current source. Rows planted in
the database can change the order and the scores of the hits, never their text.

**Staleness is checked on every query, by content.** The set of current source paths must equal the set
recorded at hydration, and each file's SHA-256 must equal the recorded one. Timestamps are not used. Any
difference gives a reason instead of hits, and the caller uses the JSON index.

**A reason never quotes the database.** Callers print it. Its wording is fixed; a file it names is a current
source, and a folder it names comes from the project root. Python's and SQLite's own messages can quote a planted
value or name, so of those only the error's name is used.

**C6.** A file holding an encrypted envelope is recorded by hash only; none of its text is indexed or
returned. Hits are Tier-6 read content, like every memory-index hit (C-4).
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import math
import os
import re
import sqlite3
import subprocess
import time
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from agentteams import memory_index as mi
from agentteams._local_db import (
    DEFAULT_LOCAL_DB_REL, SIDECAR_SUFFIXES, UnsafeDatabasePathError, _leave_wal_mode, _open_dir, _verify_parent,
    build_fts_match_query, header_is_damaged, is_wal_mode, open_local_db, open_local_db_readonly, table_exists,
    verify_ancestors,
)
from agentteams._local_db_quarantine import QUARANTINE_SUFFIX, purge_quarantine, quarantine_database

#: Bumped when the hydrated rows change meaning; any other recorded value is stale.
LOCAL_INDEX_FORMAT = "fts5-memory-v2"
#: Covers the database, its sidecars and the quarantine files.
GITIGNORE_PATTERN = ".agentteams/local.db*"
#: Seconds allowed for a hydration's ``git ls-files`` call.
_GIT_TIMEOUT_S = 30
#: Seconds a hydration waits for another one of the same project.
_LOCK_TIMEOUT_S = 60.0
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
        quarantined: Where a corrupt database was set aside, or ``None``.
        purged: True when quarantine files were deleted because a source was removed or excluded.
    """

    db_path: Path
    indexed: int
    encrypted: int
    quarantined: Path | None
    purged: bool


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


class _NotUsable(ValueError):
    """``local.db`` cannot answer this query. The message becomes the reason, so it must hold no database text."""


def _sqlite_error_name(exc: sqlite3.Error) -> str:
    """SQLite's name for an error (``SQLITE_BUSY``), or the type; never its message, which can quote rows."""
    return str(getattr(exc, "sqlite_errorname", None) or type(exc).__name__)


def local_db_path(root: Path) -> Path:
    """The workspace-local database of a project.

    Args:
        root: The project root. Made absolute but not resolved, so a symlinked folder is refused (C3).

    Returns:
        ``<root>/.agentteams/local.db``.
    """
    return Path(os.path.abspath(root)) / DEFAULT_LOCAL_DB_REL


def collect_sources(manifest: dict[str, Any], output_dir: Path) -> list[Path]:
    """The memory index's sources, as ``--refresh-index`` collects them, less unsafe symlinks.

    The path filters (gitignore, ``memory_index_exclude``) see a symlink's own name. Here its target must also
    stay inside the project and pass the exclude list; :func:`agentteams.memory_index_surfaces.drop_gitignored`
    has already put the target through the ignore rules. Hydration and queries both use this list.

    Args:
        manifest: The team manifest, or a mapping with its ``memory_index_*`` keys and ``existing_project_path``.
        output_dir: The team's agents directory.

    Returns:
        The source files, in index order, without repeats.
    """
    from agentteams.cli.artifacts import _memory_index_root, _memory_index_sources

    real_root = Path(os.path.realpath(_memory_index_root(manifest, output_dir)))
    exclude = manifest.get("memory_index_exclude")
    kept = []
    for path in dict.fromkeys(_memory_index_sources(manifest, output_dir)):
        target = Path(os.path.realpath(path))
        if target.is_relative_to(real_root) and (
                not isinstance(exclude, list) or mi.apply_memory_index_exclude([target], real_root, exclude)):
            kept.append(path)
    return kept


def verify_git_ignored(root: Path) -> None:
    """Refuse unless git confirms every file a hydration may leave behind is ignored and untracked.

    The database holds text from sources git does not track, so it must not be committable. No answer is a
    refusal.

    Args:
        root: The project root.

    Raises:
        RuntimeError: If git does not answer, the folder is not in a repository, or any name (the database, its
            sidecars, the quarantine files) is tracked or not ignored.
    """
    from agentteams.git_exec import run_git, scrubbed_env
    from agentteams.memory_index_surfaces import _git_ignored

    db = DEFAULT_LOCAL_DB_REL.as_posix()
    names = [base + suffix for base in (db, db + QUARANTINE_SUFFIX) for suffix in ("", *SIDECAR_SUFFIXES)]
    advice = f"add `{GITIGNORE_PATTERN}` to .gitignore"
    ignored, problem, not_a_repo = _git_ignored(root, names)
    if not_a_repo:
        raise RuntimeError("this folder is not in a git repository, so git cannot confirm that local.db is "
                           f"ignored; run `git init` and {advice}")
    if problem:
        raise RuntimeError(f"git did not confirm that local.db is ignored ({problem}); {advice}")
    try:
        proc = run_git(root, "ls-files", "-z", "--", *names, hardened=True, env=scrubbed_env(),
                       timeout=_GIT_TIMEOUT_S, text=False)
    except (OSError, subprocess.SubprocessError) as exc:
        raise RuntimeError(f"git did not confirm that local.db is untracked ({type(exc).__name__})") from exc
    if proc.returncode != 0:
        raise RuntimeError(f"git did not confirm that local.db is untracked (exit {proc.returncode})")
    if tracked := [os.fsdecode(n) for n in proc.stdout.split(b"\0") if n]:
        raise RuntimeError(f"git tracks {tracked[0]}; run `git rm --cached {tracked[0]}` and {advice}")
    if exposed := [n for n in names if n not in ignored]:
        raise RuntimeError(f"git does not ignore {exposed[0]}; {advice}")


def _read(path: Path) -> tuple[str, str | None]:
    """``(SHA-256 of the bytes, their text)`` from one read; ``("", None)`` when unreadable, no text when not UTF-8."""
    try:
        raw = path.read_bytes()
    except OSError as exc:
        _LOG.debug("local.db: %s is unreadable: %s", path, exc)
        return "", None
    digest = hashlib.sha256(raw).hexdigest()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        _LOG.debug("local.db: %s is not UTF-8: %s", path, exc)
        return digest, None
    return digest, text.replace("\r\n", "\n").replace("\r", "\n")  # as read_text does for the JSON index


def _document(rel: str, path: Path, text: str | None, doc_id: int) -> tuple[str, dict[str, Any] | None]:
    """``(status, document)`` for one source, by the JSON index's own extraction; encrypted text gives no document."""
    if text is None:
        return _EMPTY, None
    if _ENCRYPTED_RE.search(text):
        return _ENCRYPTED, None
    built = mi._index_document(doc_id, rel, path.name, text, jsonl=mi._is_jsonl(path.name), source_mtime=0.0)
    return (_INDEXED, built[0]) if built else (_EMPTY, None)


def _store(conn: sqlite3.Connection, root: Path, sources: list[Path], now: float) -> tuple[int, int]:
    """Replace every hydrated row in the open transaction; return ``(indexed, encrypted)``."""
    for table in ("fts_corpus", "fts_docs", "fts_sources", "fts_meta"):
        conn.execute(f"DELETE FROM {table}")
    doc_id = encrypted = 0
    for path in sources:
        rel = mi.store_path(path, root)
        digest, text = _read(path)
        if text is None:
            _LOG.warning("local.db: %s cannot be read as UTF-8; its text is not indexed", rel)
        status, doc = _document(rel, path, text, doc_id)
        encrypted += status == _ENCRYPTED
        conn.execute("INSERT INTO fts_sources (rel_path, doc_id, source_hash, status, length) VALUES (?, ?, ?, ?, ?)",
                     (rel, doc_id if doc else None, digest, status, doc["length"] if doc else 0))
        if doc is None or text is None:
            continue
        body = "\n".join(mi._record_texts(text)) if mi._is_jsonl(path.name) else text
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


def _is_corrupt(exc: sqlite3.Error) -> bool:
    return str(getattr(exc, "sqlite_errorname", "")).startswith(("SQLITE_CORRUPT", "SQLITE_NOTADB"))


@contextlib.contextmanager
def _hydration_lock(db_path: Path) -> Iterator[None]:
    """Let one hydration of a project run at a time, waiting up to :data:`_LOCK_TIMEOUT_S`.

    Two at once could each set the same corrupt database aside, and the second would replace the first one's
    quarantine with the freshly built database. The lock is an advisory ``flock`` on the database's *folder*, so it
    leaves no file behind and ends with the process.
    """
    import fcntl  # POSIX only, which _verify_parent has checked

    _verify_parent(db_path.parent, create=True)
    fd = _open_dir(db_path.parent)
    try:
        deadline = time.monotonic() + _LOCK_TIMEOUT_S
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError as exc:
                if time.monotonic() >= deadline:
                    raise RuntimeError("another hydration of this project is running; try again when it ends") from exc
            time.sleep(0.05)
        yield
    finally:
        os.close(fd)  # releases the lock


def _write(db_path: Path, root: Path, sources: list[Path], previous: set[str]) -> tuple[int, int, bool]:
    """One hydration in one transaction, so a reader sees the old rows or the new ones, never a mix.

    *previous* collects the paths recorded by earlier hydrations (kept by the caller across a rebuild). When
    one of them is no longer a source, the quarantine is deleted before the commit: if that fails, nothing is
    committed and the next run sees the loss again. Returns ``(indexed, encrypted, purged)``.
    """
    with open_local_db(db_path, wal=False) as conn:
        conn.execute("PRAGMA cache_spill=OFF;")  # searches are locked out only during the commit, not the rebuild
        conn.execute("PRAGMA secure_delete=ON;")  # a source excluded since the last run leaves no text behind
        conn.execute("BEGIN IMMEDIATE")
        previous.update(str(r[0]) for r in conn.execute("SELECT rel_path FROM fts_sources"))
        indexed, encrypted = _store(conn, root, sources, time.time())
        lost = previous - {mi.store_path(p, root) for p in sources}
        purged = purge_quarantine(db_path) if lost else False
        conn.commit()
        # Already done, unless another connection held the database in WAL mode. The rows are committed, so a
        # second failure is not a failed hydration: searches just use the JSON index until it is out of WAL mode.
        if not _leave_wal_mode(conn):
            _LOG.warning("local.db is up to date, but another process has it open in WAL mode; once that process "
                         "closes it, queries use memory-index.json until the next hydration")
    return indexed, encrypted, purged


def hydrate(root: Path, sources: Iterable[Path]) -> HydrateResult:
    """Build or rebuild ``local.db`` from *sources*. The only writer here.

    Nothing is touched until git confirms that the database, its sidecars and the quarantine files are ignored
    and untracked. Every hydrated row is then replaced in one transaction; other tables (handoff cards) are
    kept. Running it again on unchanged sources gives the same index. A corrupt database is set aside as
    ``local.db.corrupt`` with its sidecars, since it may hold handoff cards, and a new one is built. That happens
    only when a second, fresh connection finds it corrupt too (:func:`quarantine_database` has further conditions). When a
    source recorded by the last hydration is gone from *sources*, the quarantine is deleted too, so that no
    text of an excluded or removed source stays. ``.agentteams/`` is set to mode ``0700``. A second hydration of
    the same project waits for the first.

    Args:
        root: The project root.
        sources: The memory index's source files, from :func:`collect_sources`.

    Returns:
        What was stored, and what happened to a corrupt database and the quarantine.

    Raises:
        RuntimeError: If git does not confirm that the files are ignored and untracked, another hydration of
            this project is still running after a minute, or a corrupt database cannot safely be set aside.
        UnsafeDatabasePathError: If a path, owner, mode or schema check fails, or on a non-POSIX platform.
        OSError: If the database cannot be created, written or set aside.
        sqlite3.Error: If SQLite rejects the write (for example no FTS5, or a lock held too long).
    """
    db_path = local_db_path(root)
    verify_ancestors(db_path.parent)  # C3; reads only
    verify_git_ignored(root)
    unique = list(dict.fromkeys(sources))
    previous: set[str] = set()
    with _hydration_lock(db_path):
        # Each check opens its own connection: one false reading never sets a database aside.
        damaged = header_is_damaged(db_path) and header_is_damaged(db_path)
        quarantined = quarantine_database(db_path) if damaged else None
        for attempt in range(3):
            try:
                indexed, encrypted, purged = _write(db_path, root, unique, previous)
                break
            except sqlite3.DatabaseError as exc:
                if not _is_corrupt(exc) or attempt == 2:
                    raise
                if attempt == 1:
                    quarantined = quarantine_database(db_path)
    return HydrateResult(db_path, indexed, encrypted, None if purged else quarantined, purged)


def _stale_reason(conn: sqlite3.Connection, current: dict[str, Path]) -> str | None:
    """Why the hydrated rows do not describe the *current* sources exactly, or ``None`` when they do."""
    if not table_exists(conn, "fts_meta") or not table_exists(conn, "fts_sources"):
        return "it has not been hydrated"
    found = conn.execute("SELECT value FROM fts_meta WHERE key = 'format'").fetchone()
    if found is None:
        return "it has not been hydrated"
    if found["value"] != LOCAL_INDEX_FORMAT:
        return "its format is not the current one"
    recorded = {r["rel_path"]: r["source_hash"] for r in conn.execute("SELECT rel_path, source_hash FROM fts_sources")}
    if missing := sorted(current.keys() - recorded.keys()):
        return f"it does not hold {len(missing)} source file(s), such as {missing[0]}"
    if gone := recorded.keys() - current.keys():
        return f"{len(gone)} file(s) it holds are no longer sources"  # not named: that text is the database's
    for rel, path in current.items():
        if _read(path)[0] != recorded[rel]:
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


def _source_document(conn: sqlite3.Connection, current: dict[str, Path], rowid: int) -> dict[str, Any]:
    """The text of one hit, read from its source file now; ``_NotUsable`` when it is not the file that was hydrated."""
    row = conn.execute("SELECT rel_path, source_hash FROM fts_sources WHERE doc_id = ?", (rowid,)).fetchone()
    path = current.get(row["rel_path"]) if row is not None else None
    if path is None:
        raise _NotUsable("stale: a document it ranks is not a current source")
    rel = row["rel_path"]  # equal to a current source's own path
    digest, text = _read(path)
    if digest != row["source_hash"]:
        raise _NotUsable(f"stale: {rel} changed")
    _status, doc = _document(rel, path, text, rowid)
    if doc is None:
        raise _NotUsable(f"stale: {rel} has no text to show")
    return doc


def _ranked(conn: sqlite3.Connection, current: dict[str, Path], query: str, k: int) -> list[dict[str, Any]]:
    try:
        build_fts_match_query(query)  # C5: the caps apply to the query as given
    except ValueError as exc:
        raise _NotUsable(str(exc)) from exc  # quotes only the cap, not the query or the database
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
    documents = {rowid: _source_document(conn, current, rowid) for rowid, _score in ranked}
    words = {word: idf[term] for term in terms for word in mi._with_parts(mi._tokenize(term))}
    # The JSON index's own formatter, so a hit has the same fields, snippet choice and confidence labels.
    return mi._ranked_hits({"documents": documents}, ranked, q_terms=list(words), idf_map=words, strategy="lexical")


def _needs_sidecars(db_path: Path) -> bool:
    """True when a read would make SQLite create files: it would read a WAL, and the ``-wal`` or ``-shm`` is absent.

    When both exist, :func:`search` reads with ``readonly_shm`` and writes neither. Then either another process
    holds the database open in WAL mode, or a writer crashed and left them behind. Only a lock on the ``-shm`` tells
    those apart, and only SQLite may look at it: with a holder the read shares its WAL index; without one SQLite
    rebuilds the index in the reader's own memory from the ``-wal`` instead of rewriting the ``-shm``. The next
    hydration recovers the database as before.
    """
    if all(os.path.lexists(db_path.with_name(db_path.name + suffix)) for suffix in ("-wal", "-shm")):
        return False
    return is_wal_mode(db_path)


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
        with open_local_db_readonly(db_path, readonly_shm=True) as conn:  # never writes a -shm (C4)
            if conn is None:
                return SearchResult(None)
            conn.execute("BEGIN")  # one snapshot for the staleness check and the query
            current = {mi.store_path(p, root): p for p in sources()}
            reason = _stale_reason(conn, current)
            if reason:
                return SearchResult(None, f"stale: {reason}")
            hits = _ranked(conn, current, query, k)
            stamp = conn.execute("SELECT value FROM fts_meta WHERE key = 'hydrated_at'").fetchone()
            # Parsed and formatted again, so only a timestamp can come out of this row; a parse error quotes the
            # value, and is reported by its type below.
            built = datetime.fromisoformat(stamp["value"]).isoformat().replace("+00:00", "Z")
            return SearchResult(hits, None, built)
    except UnsafeDatabasePathError as exc:
        return SearchResult(None, f"unsafe or unsupported: {exc}")
    except sqlite3.Error as exc:
        return SearchResult(None, f"unreadable: {_sqlite_error_name(exc)}")
    except _NotUsable as exc:
        return SearchResult(None, str(exc))
    except (OSError, ValueError, TypeError, KeyError, ArithmeticError, AttributeError, RecursionError) as exc:
        return SearchResult(None, f"unreadable: {type(exc).__name__}")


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
    from agentteams.memory_index_surfaces import resolve_brief

    brief = resolve_brief(root)
    data = json.loads(brief.read_text(encoding="utf-8")) if brief is not None else {}
    if not isinstance(data, dict):
        raise ValueError(f"the brief {brief} is not a JSON object")
    manifest = {key: value for key, value in data.items() if key.startswith("memory_index_")}
    return collect_sources({**manifest, "existing_project_path": str(root)}, root)


__all__ = ["GITIGNORE_PATTERN", "LOCAL_INDEX_FORMAT", "HydrateResult", "SearchResult", "collect_sources", "hydrate",
           "local_db_path", "project_sources", "verify_git_ignored", "search"]
