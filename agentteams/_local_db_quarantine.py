"""_local_db_quarantine.py — setting a corrupt ``local.db`` aside without losing what it holds (Phase 2).

Split from :mod:`agentteams._local_db` (CH-07 line ceiling), whose file checks and rule it keeps: no code here
opens a database file except through SQLite. The one lock this needs on the file itself is taken by a child
process, because closing a descriptor in this one would drop the locks of its own connections.
"""

from __future__ import annotations

import contextlib
import os
import select
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from typing import Iterator

from agentteams._local_db import (
    SIDECAR_SUFFIXES, _header_connection, _open_dir, _require_posix, _verify_file, _verify_parent,
)

#: Added to a database's name when :func:`quarantine_database` sets it aside.
QUARANTINE_SUFFIX = ".corrupt"
#: Seconds allowed for the child process that holds the lock to start and answer, and to stop.
_CHILD_TIMEOUT_S = 30
#: Takes every lock byte SQLite uses (``PENDING_BYTE`` to the end of the shared range) and holds it until stdin ends.
_HOLD_LOCK = """
import fcntl, os, sys
fd = os.open(sys.argv[1], os.O_RDWR | os.O_NOFOLLOW)
try:
    fcntl.lockf(fd, fcntl.LOCK_EX | fcntl.LOCK_NB, 512, 0x40000000)
except (BlockingIOError, PermissionError):
    print("busy", flush=True)
else:
    print("held", flush=True)
    sys.stdin.read()
"""


def quarantine_path(db_path: Path) -> Path:
    """Where :func:`quarantine_database` puts a corrupt database.

    Args:
        db_path: The database path.

    Returns:
        *db_path* with :data:`QUARANTINE_SUFFIX` added to its name.
    """
    return db_path.with_name(db_path.name + QUARANTINE_SUFFIX)


def _quarantine_names(db_path: Path) -> list[str]:
    name = quarantine_path(db_path).name
    return [name, *(name + suffix for suffix in SIDECAR_SUFFIXES)]


def _first_line(child: subprocess.Popen[bytes], timeout: float) -> str | None:
    """The child's first line of output, or ``None`` when none ends within *timeout* seconds."""
    assert child.stdout is not None
    fd, data = child.stdout.fileno(), b""
    deadline = time.monotonic() + timeout
    while b"\n" not in data:
        left = deadline - time.monotonic()
        if left <= 0 or not select.select([fd], [], [], left)[0]:
            return None
        chunk = os.read(fd, 64)
        if not chunk:
            break  # it ended without a full line
        data += chunk
    return data.split(b"\n", 1)[0].decode("ascii", "replace").strip()


@contextlib.contextmanager
def _unused(db_path: Path) -> Iterator[None]:
    """Hold SQLite's locks on the database, so no connection is using it and none can start to.

    A WAL connection holds one for as long as it is open, as does any running transaction. An idle
    rollback-journal connection holds none, but SQLite itself refuses to write a database that was moved.
    A child that does not answer within :data:`_CHILD_TIMEOUT_S` is killed, and the database counts as in use.
    """
    child = subprocess.Popen([sys.executable, "-I", "-c", _HOLD_LOCK, os.path.abspath(db_path)],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        answer = _first_line(child, _CHILD_TIMEOUT_S)
        if answer is None:
            child.kill()
            raise RuntimeError("the lock check on the corrupt local.db did not answer in time, so the database counts "
                               "as in use and was not set aside; run this again")
        if answer == "busy":
            raise RuntimeError("the corrupt local.db is in use by another connection, so it was not set aside; "
                               "close the process that has it open and run this again")
        if answer != "held":
            raise RuntimeError("the corrupt local.db could not be locked, so it was not set aside")
        yield
    finally:
        try:
            child.communicate(timeout=_CHILD_TIMEOUT_S)  # closes its stdin, which ends it and the lock
        except subprocess.TimeoutExpired:
            child.kill()
            child.communicate()


def _is_readable(db_path: Path) -> bool:
    """Whether the file is an intact, non-empty SQLite database; its ``-wal`` is ignored and nothing is written."""
    if _verify_file(db_path, fix_mode=True) is None or os.lstat(db_path).st_size == 0:
        return False
    try:
        with _header_connection(db_path) as conn:
            return [str(r[0]) for r in conn.execute("PRAGMA quick_check").fetchall()] == ["ok"]
    except sqlite3.DatabaseError as exc:
        if getattr(exc, "sqlite_errorname", "").startswith(("SQLITE_CORRUPT", "SQLITE_NOTADB")):
            return False
        raise


def quarantine_database(db_path: Path) -> Path:
    """Set a corrupt database aside as ``<name>.corrupt``, replacing an earlier quarantine.

    Every sidecar moves with it under the matching name (``<name>.corrupt-wal``), so SQLite still pairs a
    ``-wal``, which can hold committed rows, with its database if someone recovers it. Files are renamed inside
    the verified folder: no link is followed, and each keeps mode ``0600``.

    Nothing is moved while any connection has the database open (its ``-wal`` would be deleted or split from it), and
    an earlier quarantine that is a readable database is never replaced: it may be the only good copy.
    The caller must have confirmed the corruption on a fresh connection.

    Args:
        db_path: The corrupt database.

    Returns:
        The quarantined database's path.

    Raises:
        UnsafeDatabasePathError: If the folder, the database, a sidecar, or an earlier quarantine file is a
            symlink, not a regular file, hard-linked or owned by someone else. Nothing is moved then.
        RuntimeError: If the database is in use, or the earlier quarantine is a readable database.
        OSError: If a file cannot be renamed.
    """
    _require_posix()
    _verify_parent(db_path.parent, create=True)
    old = _quarantine_names(db_path)
    for name in (db_path.name, *(db_path.name + suffix for suffix in SIDECAR_SUFFIXES), *old):
        _verify_file(db_path.with_name(name), fix_mode=True)
    if _is_readable(quarantine_path(db_path)):
        raise RuntimeError(f"{quarantine_path(db_path).name} is a readable database and may hold the only good copy; "
                           "move or delete it, then run this again")
    with _unused(db_path):
        purge_quarantine(db_path)  # all of it: an old -wal must not be paired with the new file
        fd = _open_dir(db_path.parent)
        try:
            for suffix in (*SIDECAR_SUFFIXES, ""):
                source = db_path.name + suffix
                if os.path.lexists(db_path.with_name(source)):
                    os.rename(source, quarantine_path(db_path).name + suffix, src_dir_fd=fd, dst_dir_fd=fd)
        finally:
            os.close(fd)
    return quarantine_path(db_path)


def purge_quarantine(db_path: Path) -> bool:
    """Delete a quarantined database and its sidecars, if there are any.

    Args:
        db_path: The live database path (not the quarantine's).

    Returns:
        Whether anything was deleted.

    Raises:
        UnsafeDatabasePathError: If the folder fails a check.
        OSError: If a file cannot be deleted.
    """
    if not _verify_parent(db_path.parent, create=True):
        return False
    found = False
    fd = _open_dir(db_path.parent)
    try:
        for name in _quarantine_names(db_path):
            if os.path.lexists(db_path.with_name(name)):
                os.unlink(name, dir_fd=fd)  # removes the entry itself, never a link's target
                found = True
    finally:
        os.close(fd)
    return found


__all__ = ["QUARANTINE_SUFFIX", "purge_quarantine", "quarantine_database", "quarantine_path"]
