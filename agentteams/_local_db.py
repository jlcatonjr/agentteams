"""_local_db.py — Workspace-local SQLite (WAL + FTS5) store for ``v1.5.0`` Phase 2.

Stores strictly this repository's:
- ``fts_corpus`` (BM25 full-text search over local docs/memories), with ``fts_docs``,
  ``fts_sources`` and ``fts_meta`` (written by :mod:`agentteams._local_db_index`)
- ``handoff_cards`` (compact ~150-token structured intra-team handoff cards)
- ``conversation_entries`` (local session pointers)

Never stores cross-repo bus envelopes or PQ-HPKE decrypted peer content.

File-safety rules (shared with :mod:`agentteams._bus_db` through :func:`secure_connect`
and :func:`secure_connect_readonly`), all fail closed:

- C3: every ancestor folder up to ``$HOME`` (or ``/``) is checked by :func:`verify_ancestors`.
- **No code here opens an existing database or sidecar except through SQLite.** Closing any
  descriptor of a file drops every POSIX lock the whole process holds on it, so an open-and-close
  check would silently unlock SQLite's other connections: that lost committed rows and crashed
  processes with ``SIGBUS``. Never add an ``open()`` of these files, not even to read the header.
- The parent directory is checked with ``lstat`` and again through an ``O_NOFOLLOW`` descriptor. It
  is owned by this user and ``0o700`` *before* the files in it are checked, so no other user can
  add, remove or swap an entry afterwards.
- The database and its ``-wal`` / ``-shm`` / ``-journal`` sidecars are checked with ``lstat`` only: a
  symlink, a non-regular file, a hard-linked file or a file owned by another user is refused.
- A new database is created with ``O_CREAT | O_EXCL | O_NOFOLLOW`` and mode ``0o600``, while the lock
  every connect takes is held, so no connection of this process can exist on it yet.
- The writer repairs a loose mode *before* it connects, without following a link, then checks the file
  again. After connecting a loose mode is refused, and the read-only opener never changes one.
- The ``0o077`` umask is held only around connect + first-write setup, under a process-wide
  lock, so two threads cannot restore the wrong value.
- After connecting, the database's ``(st_dev, st_ino)`` is compared with the verified one,
  and the schema is checked against an allowlist (no triggers, no views, no foreign objects).
- ``SQLITE_DBCONFIG_DEFENSIVE`` is enabled when the running Python exposes
  ``Connection.setconfig`` (3.12+); ``PRAGMA trusted_schema=OFF`` is always set.

Residual risk: SQLite opens the database by path, so a process running as the *same* user
could still swap entries between our checks and ``connect``; the post-connect identity check
detects a swapped database file but cannot detect a sidecar swapped in that window.
Every check of the sidecars is repeated after connecting, but their inodes are not compared: SQLite
deletes them when the last connection closes and the next one makes new files, so a changed inode is normal.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import sqlite3
import stat
import threading
import time
import urllib.parse
from pathlib import Path
from typing import Any, Callable, Iterator, Mapping

DEFAULT_LOCAL_DB_REL = Path(".agentteams") / "local.db"

SIDECAR_SUFFIXES = ("-wal", "-shm", "-journal")
#: Tries to create a database that another process creates and deletes at the same time.
_CREATE_ATTEMPTS = 5
#: Seconds SQLite waits for another connection's lock, and :func:`_enter_wal_mode` for the switch to WAL.
_BUSY_TIMEOUT_S = 10.0
#: Seconds :func:`_leave_wal_mode` waits for other connections to close.
_LEAVE_WAL_WAIT_S = 1.0
MAX_FTS_QUERY_LEN = 512
MAX_FTS_TERMS = 32

_UMASK_LOCK = threading.Lock()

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

CREATE TABLE IF NOT EXISTS fts_sources (
    rel_path TEXT PRIMARY KEY,
    doc_id INTEGER,
    source_hash TEXT NOT NULL,
    status TEXT NOT NULL,
    length INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS fts_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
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

_LOG = logging.getLogger(__name__)

# name -> expected kind ("table", "index" or "virtual:<module>"); prefixes map to a kind too.
_LOCAL_ALLOWED_OBJECTS: Mapping[str, str] = {
    "fts_docs": "table",
    "fts_corpus": "virtual:fts5",
    "fts_sources": "table",
    "fts_meta": "table",
    "handoff_cards": "table",
    "conversation_entries": "table",
}
DEFAULT_ALLOWED_PREFIXES: tuple[tuple[str, str], ...] = (("sqlite_autoindex_", "index"),)
_LOCAL_ALLOWED_PREFIXES = (("fts_corpus_", "table"),) + DEFAULT_ALLOWED_PREFIXES


class UnsafeDatabasePathError(ValueError):
    """A database path, sidecar, parent directory or schema failed a fail-closed safety check."""


def _require_posix() -> None:
    if os.name != "posix" or not hasattr(os, "O_NOFOLLOW"):
        raise UnsafeDatabasePathError("cannot verify database ownership or symlinks on this platform")


def _check_owned(st: os.stat_result, path: Path) -> None:
    if st.st_uid != os.getuid():
        raise UnsafeDatabasePathError(f"refusing path owned by another user: {path}")


def _ancestor_stop(path: Path) -> Path:
    """Return the highest folder :func:`verify_ancestors` checks: ``$HOME`` when *path* is under it, else ``/``."""
    home = Path(os.path.abspath(os.path.expanduser("~")))
    if path == home or home in path.parents:
        return home
    return Path(path.anchor or "/")


def verify_ancestors(path: Path) -> None:
    """C3: refuse a database path whose ancestor folders could be swapped by someone else.

    Walks every existing ancestor of *path* (the folder itself included) up to ``$HOME``, or to
    the filesystem root when *path* is outside ``$HOME``. Each one is checked with ``lstat`` and
    re-checked through an ``O_NOFOLLOW | O_DIRECTORY`` descriptor: it must not be a symlink, must
    be a directory, must be owned by this user (or by root, for system folders such as ``/``), and
    must not be group- or world-writable. The one exception is a root-owned sticky folder (``/tmp``),
    where only the owner of an entry may rename or remove it. ``resolve()`` is never used, so a
    symlink anywhere on the path is refused rather than followed. Fails closed.

    Args:
        path: Folder to check (normally the database's parent). Made absolute without resolving.

    Returns:
        None.

    Raises:
        UnsafeDatabasePathError: If any existing ancestor fails a check.
    """
    _require_posix()
    current = Path(os.path.abspath(path))
    stop = _ancestor_stop(current)
    uid = os.getuid()
    while True:
        try:
            pre = os.lstat(current)
        except FileNotFoundError:
            pre = None  # not created yet: its existing ancestors are still checked
        if pre is not None:
            if stat.S_ISLNK(pre.st_mode):
                raise UnsafeDatabasePathError(f"refusing symlinked ancestor folder: {current}")
            if not stat.S_ISDIR(pre.st_mode):
                raise UnsafeDatabasePathError(f"ancestor is not a directory: {current}")
            fd = os.open(current, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                st = os.fstat(fd)
            finally:
                os.close(fd)
            if (st.st_dev, st.st_ino) != (pre.st_dev, pre.st_ino):
                raise UnsafeDatabasePathError(f"ancestor folder changed during check: {current}")
            if st.st_uid not in (uid, 0):
                raise UnsafeDatabasePathError(f"refusing ancestor folder owned by another user: {current}")
            sticky_root = st.st_uid == 0 and bool(st.st_mode & stat.S_ISVTX)
            if stat.S_IMODE(st.st_mode) & 0o022 and not sticky_root:
                raise UnsafeDatabasePathError(f"ancestor folder is group/world-writable: {current}")
        if current == stop or current.parent == current:
            return
        current = current.parent


def _verify_parent(parent: Path, *, create: bool) -> bool:
    """Verify (and when *create*, make and tighten) the parent directory; ``False`` if absent."""
    verify_ancestors(parent.parent)  # C3: before anything is created under them
    try:
        pre = os.lstat(parent)
    except FileNotFoundError:
        if not create:
            return False
        parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        verify_ancestors(parent.parent)
        pre = os.lstat(parent)
    if stat.S_ISLNK(pre.st_mode):
        raise UnsafeDatabasePathError(f"refusing symlink parent directory: {parent}")
    if not stat.S_ISDIR(pre.st_mode):
        raise UnsafeDatabasePathError(f"parent is not a directory: {parent}")
    fd = os.open(parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        st = os.fstat(fd)
        if (st.st_dev, st.st_ino) != (pre.st_dev, pre.st_ino):
            raise UnsafeDatabasePathError(f"parent directory changed during check: {parent}")
        _check_owned(st, parent)
        if stat.S_IMODE(st.st_mode) & 0o077:
            if not create:
                raise UnsafeDatabasePathError(f"parent directory is group/other accessible: {parent}")
            os.fchmod(fd, 0o700)
    finally:
        os.close(fd)
    return True


def _verify_file(path: Path, *, fix_mode: bool) -> tuple[int, int] | None:
    """Verify an existing database/sidecar file; return ``(st_dev, st_ino)`` or ``None`` if absent.

    Uses ``lstat`` only and never opens the file (see the module docstring). Call it after
    :func:`_verify_parent`: with the folder private to this user, only a process of the same user could
    change the entry between this check and SQLite's open, and such a process can write the database anyway.
    """
    try:
        pre = os.lstat(path)
    except FileNotFoundError:
        return None
    if stat.S_ISLNK(pre.st_mode):
        raise UnsafeDatabasePathError(f"refusing symlink path: {path}")
    if not stat.S_ISREG(pre.st_mode):
        raise UnsafeDatabasePathError(f"refusing non-regular file: {path}")
    _check_owned(pre, path)
    if pre.st_nlink == 0:
        return None  # deleted while it was being checked, as SQLite does with a sidecar
    if pre.st_nlink > 1:
        raise UnsafeDatabasePathError(f"refusing hard-linked file: {path}")
    ident = (pre.st_dev, pre.st_ino)
    if stat.S_IMODE(pre.st_mode) & 0o077:
        if not fix_mode:
            raise UnsafeDatabasePathError(f"file is group/other accessible: {path}")
        return _make_private(path, ident)
    return ident


def _make_private(path: Path, ident: tuple[int, int]) -> tuple[int, int] | None:
    """Set *path* to ``0o600`` without following a link or dropping a lock, then check it is still file *ident*.

    Only for a file that was loose before this process connected; afterwards a loose mode is refused.
    """
    try:
        if os.chmod in os.supports_follow_symlinks:  # macOS
            os.chmod(path, 0o600, follow_symlinks=False)
        elif hasattr(os, "O_PATH"):  # Linux: closing an O_PATH descriptor leaves POSIX locks alone
            fd = os.open(path, os.O_PATH | os.O_NOFOLLOW)
            try:
                st = os.fstat(fd)
                if (st.st_dev, st.st_ino) != ident:
                    raise UnsafeDatabasePathError(f"file changed during check: {path}")
                os.chmod(f"/proc/self/fd/{fd}", 0o600)  # the open file itself, whatever its name says now
            finally:
                os.close(fd)
        else:
            raise UnsafeDatabasePathError(f"file is group/other accessible: {path}")
        post = os.lstat(path)
    except FileNotFoundError:
        return None  # a sidecar SQLite deleted meanwhile
    if (post.st_dev, post.st_ino) != ident or not stat.S_ISREG(post.st_mode) or stat.S_IMODE(post.st_mode) & 0o077:
        raise UnsafeDatabasePathError(f"file changed during check: {path}")
    return ident


def _verify_sidecars(db_path: Path, *, fix_mode: bool) -> None:
    for suffix in SIDECAR_SUFFIXES:
        _verify_file(db_path.with_name(db_path.name + suffix), fix_mode=fix_mode)


def _create_db_file(db_path: Path) -> tuple[int, int]:
    """Create the database, or verify the one another process created first. Call it under ``_UMASK_LOCK``.

    The descriptor opened here is closed again, which is safe only because the file is new and every
    connect in this process waits for that lock.
    """
    for _attempt in range(_CREATE_ATTEMPTS):
        try:
            return _create_new_file(db_path)
        except FileExistsError:
            ident = _verify_file(db_path, fix_mode=True)
        if ident is not None:
            return ident
    raise UnsafeDatabasePathError(f"database file keeps appearing and disappearing: {db_path}")


def _create_new_file(db_path: Path) -> tuple[int, int]:
    fd = os.open(db_path, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        st = os.fstat(fd)
        _check_owned(st, db_path)
        return (st.st_dev, st.st_ino)
    finally:
        os.close(fd)


def _harden_connection(conn: sqlite3.Connection) -> None:
    setconfig = getattr(conn, "setconfig", None)
    defensive = getattr(sqlite3, "SQLITE_DBCONFIG_DEFENSIVE", None)
    if setconfig is not None and defensive is not None:
        setconfig(defensive, True)
    conn.execute("PRAGMA trusted_schema=OFF;")
    conn.execute("PRAGMA cell_size_check=ON;")


def _leave_wal_mode(conn: sqlite3.Connection) -> bool:
    """Switch to a rollback journal, waiting briefly; return whether the database is in that mode now.

    SQLite refuses while another connection has the database open in WAL mode. That is not an error here: the
    store works either way, so after :data:`_LEAVE_WAL_WAIT_S` it stays in WAL mode.
    """
    deadline = time.monotonic() + _LEAVE_WAL_WAIT_S
    conn.execute("PRAGMA busy_timeout=0;")  # this loop does the waiting
    try:
        while True:
            try:
                return str(conn.execute("PRAGMA journal_mode=DELETE;").fetchone()[0]).lower() == "delete"
            except sqlite3.OperationalError as exc:
                if getattr(exc, "sqlite_errorname", "") != "SQLITE_BUSY":
                    raise
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.01)
    finally:
        conn.execute(f"PRAGMA busy_timeout={int(_BUSY_TIMEOUT_S * 1000)};")


def _enter_wal_mode(conn: sqlite3.Connection) -> None:
    """Switch to WAL, retrying while busy: SQLite ignores its own busy timeout when several openers switch at once."""
    deadline = time.monotonic() + _BUSY_TIMEOUT_S
    while True:
        try:
            conn.execute("PRAGMA journal_mode=WAL;")
            return
        except sqlite3.OperationalError as exc:
            if getattr(exc, "sqlite_errorname", "") != "SQLITE_BUSY" or time.monotonic() >= deadline:
                raise
        time.sleep(0.01)


_VIRTUAL_RE = re.compile(
    r'\A\s*CREATE\s+VIRTUAL\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?(?:"[^"]+"|\w+)\s+USING\s+(\w+)\s*\(',
    re.IGNORECASE,
)


def _object_kind(kind: str, sql: str) -> str:
    """Classify a ``sqlite_master`` row as ``table``, ``index`` or ``virtual:<module>``."""
    if kind == "table" and re.match(r"\A\s*CREATE\s+VIRTUAL\b", sql, re.IGNORECASE):
        m = _VIRTUAL_RE.match(sql)
        return f"virtual:{m.group(1).lower()}" if m else "virtual:?"
    return kind


def _check_schema_allowlist(
    conn: sqlite3.Connection,
    allowed: Mapping[str, str],
    prefixes: tuple[tuple[str, str], ...],
    db_path: Path,
) -> None:
    """Refuse any schema object that is not allowed. The messages never name it: its name is the database's text."""
    for row in conn.execute("SELECT type, name, sql FROM sqlite_master").fetchall():
        name = str(row[1])
        kind = _object_kind(str(row[0]), str(row[2] or ""))
        if kind in ("trigger", "view"):
            raise UnsafeDatabasePathError(f"refusing database containing a {kind}: {db_path}")
        expected = allowed.get(name)
        if expected is None:
            expected = next((k for p, k in prefixes if name.startswith(p)), None)
        if expected is None:
            raise UnsafeDatabasePathError(f"refusing database with an unexpected object: {db_path}")
        if kind != expected:
            raise UnsafeDatabasePathError(
                f"refusing database with an object of the wrong kind (expected {expected!r}): {db_path}"
            )


def _check_identity(db_path: Path, expected: tuple[int, int], *, fix_mode: bool) -> None:
    if _verify_file(db_path, fix_mode=fix_mode) != expected:
        raise UnsafeDatabasePathError(f"database file was replaced during open: {db_path}")


def secure_connect(
    db_path: Path,
    *,
    setup: Callable[[sqlite3.Connection], None],
    allowed_objects: Mapping[str, str],
    allowed_prefixes: tuple[tuple[str, str], ...] = DEFAULT_ALLOWED_PREFIXES,
    wal: bool = True,
) -> sqlite3.Connection:
    """Open a read-write SQLite connection after fail-closed path, owner and mode checks.

    Args:
        db_path: Database file path; created ``0o600`` with ``O_EXCL|O_NOFOLLOW`` if absent.
        setup: Callable run once on the new connection (schema creation / migration).
        allowed_objects: ``sqlite_master`` name -> expected kind (``table``, ``index``, ``virtual:fts5``).
        allowed_prefixes: ``(prefix, kind)`` pairs also allowed (internal and FTS5 shadow tables).
        wal: Put the database in WAL mode. When False it is taken out of WAL mode, unless another connection
            has it open in that mode.

    Returns:
        An open :class:`sqlite3.Connection` with ``row_factory`` set to :class:`sqlite3.Row`.

    Raises:
        UnsafeDatabasePathError: On a symlink, foreign owner, hard link, swapped file,
            unsupported platform or disallowed schema object.
        OSError: If the parent directory or file cannot be created or opened.
        sqlite3.Error: If SQLite rejects the database.
    """
    _require_posix()
    _verify_parent(db_path.parent, create=True)
    _verify_sidecars(db_path, fix_mode=True)
    ident = _verify_file(db_path, fix_mode=True)
    with _UMASK_LOCK:
        old_umask = os.umask(0o077)
        try:
            if ident is None:
                ident = _create_db_file(db_path)
            conn = sqlite3.connect(str(db_path), timeout=_BUSY_TIMEOUT_S)
        finally:
            os.umask(old_umask)
    verified = False
    try:
        conn.row_factory = sqlite3.Row
        _harden_connection(conn)
        _check_identity(db_path, ident, fix_mode=False)
        _check_schema_allowlist(conn, allowed_objects, allowed_prefixes, db_path)
        with _UMASK_LOCK:  # the WAL / SHM sidecars are created by the first statements
            old_umask = os.umask(0o077)
            try:
                if wal:
                    _enter_wal_mode(conn)
                    conn.execute("PRAGMA synchronous=NORMAL;")  # safe in WAL mode; a rollback journal needs FULL
                else:
                    _leave_wal_mode(conn)
                setup(conn)
                conn.commit()
            finally:
                os.umask(old_umask)
        _check_identity(db_path, ident, fix_mode=False)
        _verify_sidecars(db_path, fix_mode=False)
        _check_schema_allowlist(conn, allowed_objects, allowed_prefixes, db_path)
        verified = True
    finally:
        if not verified:
            conn.close()
    return conn


def secure_connect_readonly(
    db_path: Path,
    *,
    allowed_objects: Mapping[str, str],
    allowed_prefixes: tuple[tuple[str, str], ...] = DEFAULT_ALLOWED_PREFIXES,
    readonly_shm: bool = False,
) -> sqlite3.Connection | None:
    """Open a read-only SQLite connection (``file:...?mode=ro``, normal locking, no ``immutable``).

    Never creates a directory, the database, a table, or changes a mode, and never writes
    database content. Residual behaviour: SQLite itself may create empty ``-wal`` and ``-shm``
    sidecars when it reads a WAL-mode database whose sidecars are absent (they are left behind
    on close). That happens only while the process umask is ``0o077`` under the shared umask
    lock, so they are created ``0o600``, and they are re-verified afterwards. If the parent
    directory is not writable and the sidecars are absent, SQLite refuses the read
    (``sqlite3.OperationalError``) rather than reading without locks.

    With *readonly_shm*, SQLite opens an existing ``-shm`` read-only (``readonly_shm=1``) and never writes it. When
    no other connection holds the database open (a writer crashed and left its ``-wal`` and ``-shm``), SQLite then
    rebuilds the WAL index in this connection's own memory instead of rewriting the ``-shm`` file. A WAL database
    whose ``-shm`` is absent is refused (``SQLITE_CANTOPEN``), so check for that first.

    Args:
        db_path: Database file path.
        allowed_objects: ``sqlite_master`` name -> expected kind (``table``, ``index``, ``virtual:fts5``).
        allowed_prefixes: ``(prefix, kind)`` pairs also allowed.
        readonly_shm: Open an existing ``-shm`` read-only and never write it (see above).

    Returns:
        An open read-only connection, or ``None`` when the directory or database does not exist.

    Raises:
        UnsafeDatabasePathError: On a symlink, foreign owner, hard link, group/other-accessible
            file or directory, swapped file, unsupported platform or disallowed schema object.
        sqlite3.Error: If SQLite rejects the database.
    """
    _require_posix()
    if not _verify_parent(db_path.parent, create=False):
        return None
    _verify_sidecars(db_path, fix_mode=False)
    ident = _verify_file(db_path, fix_mode=False)
    if ident is None:
        return None
    uri = f"file:{urllib.parse.quote(str(db_path.resolve(strict=True)))}?mode=ro"
    if readonly_shm:
        uri += "&readonly_shm=1"
    with _UMASK_LOCK:  # the first read of a WAL database may create -wal / -shm
        old_umask = os.umask(0o077)
        try:
            conn = sqlite3.connect(uri, uri=True, timeout=10.0)
            verified = False
            try:
                conn.row_factory = sqlite3.Row
                _harden_connection(conn)
                conn.execute("PRAGMA query_only=ON;")
                _check_schema_allowlist(conn, allowed_objects, allowed_prefixes, db_path)
                verified = True
            finally:
                if not verified:
                    conn.close()
        finally:
            os.umask(old_umask)
    verified = False
    try:
        _check_identity(db_path, ident, fix_mode=False)
        _verify_sidecars(db_path, fix_mode=False)
        verified = True
    finally:
        if not verified:
            conn.close()
    return conn


def _open_dir(folder: Path) -> int:
    return os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)


@contextlib.contextmanager
def _header_connection(db_path: Path) -> Iterator[sqlite3.Connection]:
    """A connection for reading the header of a verified database: the only safe way to look at its bytes.

    ``immutable=1`` takes no lock, ignores any ``-wal`` or ``-journal`` and creates or deletes nothing. The file is
    opened by SQLite itself, which postpones the close while another connection of this process holds a lock.
    Rows read this way may be stale or torn; use it for the header only. It is hardened like every other
    connection (:func:`_harden_connection`). Defensive mode cancels ``writable_schema``, so a header that counts
    more pages than the file holds yet (another process is growing it) reads as ``SQLITE_CORRUPT``.
    """
    uri = f"file:{urllib.parse.quote(os.path.abspath(db_path))}?mode=ro&immutable=1"
    conn = sqlite3.connect(uri, uri=True)
    try:
        _harden_connection(conn)
        yield conn
    finally:
        conn.close()


def is_wal_mode(db_path: Path) -> bool:
    """Whether reading a database would go through a WAL, found without creating a file and without a lock.

    A read-only ``nolock=1`` connection reads page 1. SQLite cannot share a WAL index without locks, so it refuses
    (``SQLITE_CANTOPEN``) as soon as the header says WAL or a non-empty ``-wal`` lies beside the database, before it
    opens or creates any sidecar. Only page 1 is read, so the cost does not grow with the database. The file is
    opened by SQLite itself, as for :func:`_header_connection`.

    Args:
        db_path: The database path.

    Returns:
        ``True`` when the header says WAL or a non-empty ``-wal`` exists. ``False`` for an absent or empty database.

    Raises:
        UnsafeDatabasePathError: If a path, owner, mode or file check fails.
        sqlite3.Error: If the file is not a database, or SQLite cannot read it (``SQLITE_READONLY_ROLLBACK`` beside
            a hot journal, for one).
    """
    if not _verify_parent(db_path.parent, create=False) or _verify_file(db_path, fix_mode=False) is None:
        return False
    if os.lstat(db_path).st_size == 0:
        return False  # also keeps SQLite from deleting a -wal it finds beside an empty database
    conn = sqlite3.connect(f"file:{urllib.parse.quote(os.path.abspath(db_path))}?mode=ro&nolock=1", uri=True)
    try:
        _harden_connection(conn)
        conn.execute("PRAGMA schema_version").fetchone()
    except sqlite3.DatabaseError as exc:
        name = str(getattr(exc, "sqlite_errorname", ""))
        if name == "SQLITE_CANTOPEN":
            return True
        if not name.startswith("SQLITE_CORRUPT"):
            raise
        # SQLite checks the WAL flag before the page counts: a header counting pages the file does not hold yet
        # (another process is growing it) passed that check.
    finally:
        conn.close()
    return False


def header_is_damaged(db_path: Path) -> bool:
    """Whether a database is visibly not SQLite, read without its ``-wal`` (which SQLite may delete if unusable).

    Args:
        db_path: The database path.

    Returns:
        ``True`` for a non-empty file whose header is not SQLite's, or an empty file beside a non-empty ``-wal``.
        ``False`` when the database is absent.

    Raises:
        UnsafeDatabasePathError: If a path, owner or file check fails.
        sqlite3.Error: If the file cannot be read.
    """
    if not _verify_parent(db_path.parent, create=True) or _verify_file(db_path, fix_mode=True) is None:
        return False
    _verify_sidecars(db_path, fix_mode=True)
    if os.lstat(db_path).st_size > 0:
        with _header_connection(db_path) as conn:
            try:
                conn.execute("PRAGMA schema_version").fetchone()
            except sqlite3.DatabaseError as exc:
                name = str(getattr(exc, "sqlite_errorname", ""))
                if name.startswith("SQLITE_CORRUPT"):
                    return False  # SQLite's own header, whose page count may be torn: hydration's connections judge
                if name != "SQLITE_NOTADB":
                    raise
                return True
        return False
    wal = db_path.with_name(db_path.name + "-wal")
    return os.path.lexists(wal) and os.lstat(wal).st_size > 0


def table_exists(conn: sqlite3.Connection, name: str) -> bool:
    """Return whether table *name* exists in the connected database.

    Args:
        conn: An open connection.
        name: Table name.

    Returns:
        ``True`` when ``sqlite_master`` lists a table or virtual table called *name*.

    Raises:
        sqlite3.Error: If the query fails.
    """
    row = conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)).fetchone()
    return row is not None


def _local_setup(conn: sqlite3.Connection) -> None:
    conn.execute("PRAGMA foreign_keys=ON;")
    conn.executescript(_SCHEMA_SQL)


@contextlib.contextmanager
def open_local_db(db_path: Path, *, wal: bool = True) -> Iterator[sqlite3.Connection]:
    """Open the workspace-local DB read-write (creating it and its schema if needed).

    Args:
        db_path: Path to ``local.db``.
        wal: Use WAL mode (see :func:`secure_connect`).

    Returns:
        A context manager yielding a connection; commits on normal exit and always closes.

    Raises:
        UnsafeDatabasePathError: If any fail-closed path, owner, mode or schema check fails.
        sqlite3.Error: If SQLite rejects the database.
    """
    conn = secure_connect(
        db_path, setup=_local_setup, allowed_objects=_LOCAL_ALLOWED_OBJECTS, allowed_prefixes=_LOCAL_ALLOWED_PREFIXES,
        wal=wal,
    )
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


@contextlib.contextmanager
def open_local_db_readonly(db_path: Path, *, readonly_shm: bool = False) -> Iterator[sqlite3.Connection | None]:
    """Open the workspace-local DB read-only; yields ``None`` when no database exists.

    Never creates a directory, file, table or WAL, and never changes a mode.

    Args:
        db_path: Path to ``local.db``.
        readonly_shm: Never write an existing ``-shm`` (see :func:`secure_connect_readonly`).

    Returns:
        A context manager yielding a read-only connection or ``None``.

    Raises:
        UnsafeDatabasePathError: If any fail-closed path, owner, mode or schema check fails.
        sqlite3.Error: If SQLite rejects the database.
    """
    conn = secure_connect_readonly(
        db_path, allowed_objects=_LOCAL_ALLOWED_OBJECTS, allowed_prefixes=_LOCAL_ALLOWED_PREFIXES,
        readonly_shm=readonly_shm,
    )
    try:
        yield conn
    finally:
        if conn is not None:
            conn.close()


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


def build_fts_match_query(query: str, *, match_any: bool = False) -> str:
    """Turn free text into an FTS5 ``MATCH`` expression of quoted phrases (implicit AND).

    Every whitespace-separated term is wrapped in double quotes (inner quotes doubled), so
    FTS5 operators (``AND``/``OR``/``NOT``/``NEAR``), column filters (``title:``), prefix
    ``*`` and parentheses are matched as literal text, never interpreted.

    Args:
        query: Free-text query.
        match_any: Join the phrases with ``OR``, so a document matching any term is a hit.

    Returns:
        The MATCH expression, or ``""`` when the query has no terms.

    Raises:
        TypeError: If *query* is not a string.
        ValueError: If *query* exceeds :data:`MAX_FTS_QUERY_LEN` characters or
            :data:`MAX_FTS_TERMS` terms.
    """
    if not isinstance(query, str):
        raise TypeError("query must be a string")
    if len(query) > MAX_FTS_QUERY_LEN:
        raise ValueError(f"query exceeds {MAX_FTS_QUERY_LEN} characters")
    cleaned = "".join(ch if ord(ch) >= 32 and ord(ch) != 127 else " " for ch in query)
    terms = cleaned.split()
    if len(terms) > MAX_FTS_TERMS:
        raise ValueError(f"query exceeds {MAX_FTS_TERMS} terms")
    return (" OR " if match_any else " ").join('"' + term.replace('"', '""') + '"' for term in terms)


def search_fts(db_path: Path, query: str, *, limit: int = 10) -> list[dict[str, Any]]:
    """Run a BM25-ranked FTS5 query against workspace-local ``fts_corpus`` (read-only).

    Args:
        db_path: Path to ``local.db``.
        query: Free text; each term is matched as a quoted phrase (see :func:`build_fts_match_query`).
        limit: Maximum number of hits (at least 1).

    Returns:
        Hit dicts; empty when no database exists, the query is empty, or FTS5 rejects it.

    Raises:
        TypeError: If *query* is not a string.
        ValueError: If *query* is over the length or term cap.
        UnsafeDatabasePathError: If a fail-closed safety check fails.
    """
    match = build_fts_match_query(query)
    if not match:
        return []
    with open_local_db_readonly(db_path) as conn:
        if conn is None or not table_exists(conn, "fts_corpus"):
            return []
        try:
            rows = conn.execute(
                """
                SELECT doc_id, rel_path, title, bm25(fts_corpus) AS score
                FROM fts_corpus
                WHERE fts_corpus MATCH ?
                ORDER BY score ASC
                LIMIT ?
                """,
                (match, max(1, int(limit))),
            ).fetchall()
        except sqlite3.OperationalError as exc:
            if str(exc).startswith("fts5:"):
                _LOG.warning("local.db search_fts: FTS5 rejected query, returning no hits: %s", exc)
                return []
            raise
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
    """List compact intra-team handoff cards from ``local.db`` (read-only; empty if no database)."""
    clauses: list[str] = []
    params: list[Any] = []
    if to_agent:
        clauses.append("to_agent = ?")
        params.append(to_agent)
    if status:
        clauses.append("status = ?")
        params.append(status)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with open_local_db_readonly(db_path) as conn:
        if conn is None or not table_exists(conn, "handoff_cards"):
            return []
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
    with open_local_db_readonly(db_path) as conn:
        if conn is not None and table_exists(conn, "fts_docs"):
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
    "MAX_FTS_QUERY_LEN",
    "MAX_FTS_TERMS",
    "SIDECAR_SUFFIXES",
    "UnsafeDatabasePathError",
    "build_fts_match_query",
    "export_memory_json",
    "header_is_damaged",
    "is_wal_mode",
    "list_handoff_cards",
    "open_local_db",
    "open_local_db_readonly",
    "put_handoff_card",
    "search_fts",
    "secure_connect",
    "secure_connect_readonly",
    "table_exists",
    "upsert_fts_doc",
    "verify_ancestors",
]
