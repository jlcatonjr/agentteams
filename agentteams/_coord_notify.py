"""_coord_notify.py — the notify watermark and the macOS kernel wake (Phase 2, PR-4).

**Where it lives.** One notify folder per bus: ``<bus_dir>/.notify/`` (so ``~/.agentteams/bus/.notify/``
by default). The leading dot keeps it out of every bus-team listing. It holds, per team:

- ``<team>.json``: the watermark ``{"pending":N,"seq":N}``. Counts
  only, never a subject (C2). Rewritten after every write that changes the team's ``new/``
  bucket (enqueue, claim, ack, nack, expire, reclaim, quarantine), always *after* the Maildir
  rename (and, in ``dual`` mode, after the ``bus.db`` mirror commit). Each store counts its own
  ``new/``. Only when ``bus.db`` is the primary store (``bus-db``, not selectable until PR-5c) is
  ``pending`` one combined count: the distinct ids pending in Maildir ``new/`` or in ``bus.db``, so
  an undrained peer delivery keeps it above 0.
- ``<team>.hook-seen``: the watermark ``seq`` the last full ``hook-check`` saw with nothing
  pending. Its mtime is set to the moment that check started.

Both files go through the one hardened writer, :func:`agentteams._bus_db.write_notify_file`
(C3 ancestor walk, ``0o700`` folder, ``O_EXCL | O_NOFOLLOW`` temp file at ``0o600``).

**The hook guard.** A generated hook skips Python only when the watermark says ``pending`` is 0,
its ``seq`` equals the stamp, and nothing in the coordination folder or ``new/`` is newer than
the stamp. Any missing, unreadable or unexpected file means the full check runs (fail open).

**The wake.** :class:`VnodeWatch` registers ``EVFILT_VNODE`` on the given paths through
``select.kqueue`` (macOS and the BSDs) so :func:`agentteams._coord_dispatch.wait_for_change`
wakes as soon as ``new/`` or the watermark changes. Without ``select.kqueue`` (Linux, by
operator decision) it sleeps, and the caller's 250 ms poll stays in charge.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import select
import sqlite3
import time
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator

try:
    import fcntl as _fcntl
except ImportError:  # Windows: no watermark there (C9), so no lock either
    _fcntl = None  # type: ignore[assignment]

_LOG = logging.getLogger(__name__)
NOTIFY_DIRNAME = ".notify"
SEEN_SUFFIX = ".hook-seen"
SEEN_ACKS_SUFFIX = ".hook-seen-acks.json"
_MAX_WATERMARK_BYTES = 4096
_MAX_SEEN_ACK_IDS = 500
#: Errors a watermark refresh may raise. They are logged; the bus operation has already succeeded.
_NOTIFY_ERRORS: tuple[type[BaseException], ...] = (OSError, ValueError, sqlite3.Error)


def notify_dir_for(bus_dir: Path) -> Path:
    """Return the notify folder of the bus at *bus_dir*: ``<bus_dir>/.notify``.

    Args:
        bus_dir: Maildir bus root.

    Returns:
        The absolute notify folder (made absolute without resolving symlinks).

    Raises:
        Nothing.
    """
    return Path(os.path.abspath(bus_dir)) / NOTIFY_DIRNAME


def watermark_path(bus_dir: Path, team: str) -> Path:
    """Return ``<bus_dir>/.notify/<team>.json`` for a validated *team*.

    Args:
        bus_dir: Maildir bus root.
        team: Team slug.

    Returns:
        The watermark path.

    Raises:
        ValueError: If *team* is not a valid slug.
    """
    from agentteams._coord_team_discovery import validate_team_slug

    return notify_dir_for(bus_dir) / f"{validate_team_slug(team, 'team')}.json"


def read_watermark(bus_dir: Path, team: str) -> dict[str, Any] | None:
    """Read *team*'s watermark without following a symlink; None when missing or malformed.

    Args:
        bus_dir: Maildir bus root.
        team: Team slug.

    Returns:
        ``{"pending": int, "seq": int}``, or None.

    Raises:
        ValueError: If *team* is not a valid slug.
    """
    return _read_watermark_file(watermark_path(bus_dir, team))


def _read_watermark_file(path: Path) -> dict[str, Any] | None:
    """Read and validate the watermark at *path*; None when missing, a symlink or malformed."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError:
        return None
    try:
        raw = os.read(fd, _MAX_WATERMARK_BYTES + 1)
    finally:
        os.close(fd)
    try:
        data = json.loads(raw.decode("utf-8")) if len(raw) <= _MAX_WATERMARK_BYTES else None
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict):
        return None
    pending, seq = data.get("pending"), data.get("seq")
    if type(pending) is not int or type(seq) is not int or pending < 0 or seq < 0:
        return None
    return {"pending": pending, "seq": seq}


@contextlib.contextmanager
def _team_lock(notify_dir: Path, team: str) -> Iterator[None]:
    """Serialize count-then-write for one team, so the last watermark written is never stale."""
    if _fcntl is None:
        yield
        return
    fd = os.open(notify_dir / f".{team}.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        _fcntl.flock(fd, _fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)  # closing the descriptor releases the lock


def refresh_watermark(notify_dir: Path, team: str, count: Callable[[], int]) -> Path:
    """Rewrite *team*'s watermark from *count*: the one refresh both stores use.

    Runs under a per-team ``flock`` in *notify_dir*, so a Maildir and a ``bus.db`` writer sharing
    the folder serialize on the same lock, and a writer that committed later always writes later. The
    ``seq`` grows on every refresh (at least the wall clock in milliseconds), so a hook's stamp
    never matches a watermark written after it. Call it only after the change is committed.

    Args:
        notify_dir: Notify folder.
        team: Team slug.
        count: Returns the team's pending count. Called while the lock is held, so it never goes stale.

    Returns:
        The watermark path.

    Raises:
        UnsafeDatabasePathError: If the notify folder or an ancestor fails C3, or off POSIX.
        ValueError: If *team* is invalid or the watermark file is refused.
        OSError: If the watermark cannot be written.
    """
    from agentteams._bus_db import write_notify_watermark
    from agentteams._coord_team_discovery import validate_team_slug
    from agentteams._local_db import _verify_parent

    clean = validate_team_slug(team, "team")
    notify_dir = Path(os.path.abspath(notify_dir))
    _verify_parent(notify_dir, create=True)  # C3 before the lock file is created
    with _team_lock(notify_dir, clean):
        prev = _read_watermark_file(notify_dir / f"{clean}.json")
        seq = max((prev["seq"] + 1) if prev else 0, time.time_ns() // 1_000_000)
        return write_notify_watermark(notify_dir, team=clean, pending=count(), seq=seq)


def maildir_pending_ids(bus_dir: Path, team: str) -> set[str]:
    """Return the ids (file stems) waiting in *team*'s Maildir ``new/`` bucket.

    Args:
        bus_dir: Maildir bus root.
        team: Validated team slug.

    Returns:
        The ids; empty when the bucket is missing or a symlink.

    Raises:
        OSError: If the bucket exists but cannot be listed.
    """
    from agentteams._coord_backend import MaildirBackend

    return {p.stem for p in MaildirBackend.list_envelope_paths(MaildirBackend.bucket_dir(bus_dir, team, "new"))}


def bus_dir_of(notify_dir: Path | None) -> Path | None:
    """Return the Maildir bus whose notify folder is *notify_dir*, or None for any other folder.

    Args:
        notify_dir: A notify folder, or None.

    Returns:
        ``<bus_dir>`` when *notify_dir* is ``<bus_dir>/.notify``; otherwise None.

    Raises:
        Nothing.
    """
    if notify_dir is None:
        return None
    path = Path(os.path.abspath(notify_dir))
    return path.parent if path.name == NOTIFY_DIRNAME else None


def _bus_db_pending_ids(bus_dir: Path, team: str) -> set[str]:
    """Return the ids pending in ``bus.db`` beside *bus_dir*; empty with no database or under ``exclusive`` (C8)."""
    from agentteams import _bus_db
    from agentteams._coord_backend import is_exclusive_profile
    from agentteams._coord_dual import default_bus_db_path

    db_path = default_bus_db_path(bus_dir)
    if is_exclusive_profile() or not os.path.lexists(db_path):
        return set()
    with _bus_db.open_bus_db_readonly(db_path) as conn:
        if conn is None or not _bus_db.table_exists(conn, "bus_messages"):
            return set()
        rows = conn.execute("SELECT id FROM bus_messages WHERE recipient = ? AND state = 'new'", (team,)).fetchall()
    return {str(r[0]) for r in rows}


def refresh_maildir_watermark(bus_dir: Path, team: str) -> Path:
    """Recount *team*'s pending messages and rewrite its watermark (see :func:`refresh_watermark`).

    The count is Maildir ``new/``. Only when ``bus.db`` is the primary store
    (:func:`agentteams._coord_backend.bus_db_primary_selected`) does it also take in the ids pending
    in ``bus.db`` beside the bus (distinct ids; not under ``exclusive``), the same combined count the
    ``bus.db`` writer then uses. In ``maildir`` and ``dual`` modes it never opens ``bus.db``.

    Args:
        bus_dir: Maildir bus root.
        team: Team slug.

    Returns:
        The watermark path.

    Raises:
        UnsafeDatabasePathError: If the notify folder, an ancestor or ``bus.db`` fails a check, or off POSIX.
        ValueError: If *team* is invalid or the watermark file is refused.
        OSError: If the watermark cannot be written.
        sqlite3.Error: If ``bus.db`` cannot be read.
    """
    from agentteams._coord_team_discovery import validate_team_slug

    from agentteams._coord_backend import bus_db_primary_selected

    clean = validate_team_slug(team, "team")
    if not bus_db_primary_selected():
        return refresh_watermark(notify_dir_for(bus_dir), clean, lambda: len(maildir_pending_ids(bus_dir, clean)))
    return refresh_watermark(
        notify_dir_for(bus_dir), clean,
        lambda: len(maildir_pending_ids(bus_dir, clean) | _bus_db_pending_ids(bus_dir, clean)),
    )


def refresh_quietly(bus_dir: Path, teams: Iterable[str]) -> None:
    """Refresh the watermark of each team in *teams*; a failure is logged, never raised.

    When a refresh fails, the old watermark is removed so the hooks fall back to the full check
    instead of trusting a count that is now wrong.

    Args:
        bus_dir: Maildir bus root.
        teams: Team slugs whose ``new/`` bucket may have changed (duplicates and blanks are skipped).

    Returns:
        None.

    Raises:
        Nothing.
    """
    for team in dict.fromkeys(t for t in teams if t):
        try:
            refresh_maildir_watermark(bus_dir, team)
        except _NOTIFY_ERRORS as exc:
            _refresh_failed(notify_dir_for(bus_dir), team, exc)


def refresh_counted_quietly(notify_dir: Path, team: str, count: Callable[[], int]) -> None:
    """Run :func:`refresh_watermark`; a failure is handled exactly as :func:`refresh_quietly` does.

    For a store whose change is already committed: raising now would report a completed claim or
    enqueue as failed.

    Args:
        notify_dir: Notify folder.
        team: Team slug.
        count: Returns the team's pending count (see :func:`refresh_watermark`).

    Returns:
        None.

    Raises:
        Nothing.
    """
    try:
        refresh_watermark(notify_dir, team, count)
    except _NOTIFY_ERRORS as exc:
        _refresh_failed(notify_dir, team, exc)


def _refresh_failed(notify_dir: Path, team: str, exc: BaseException) -> None:
    """Log a failed refresh and remove the watermark, whose count is now wrong.

    The file is removed only through a verified folder: the ancestors pass C3, the folder is opened
    without following a symlink and must be ours, and the unlink is relative to that open folder. A
    folder that fails a check keeps its file; a hook that finds a stale count still runs the full
    check once ``seq`` moves or a newer file appears.
    """
    from agentteams._coord_team_discovery import validate_team_slug
    from agentteams._local_db import UnsafeDatabasePathError, _check_owned, verify_ancestors

    _LOG.warning("notify watermark for %s not refreshed (hooks fall back to the full check): %s: %s",
                 team, type(exc).__name__, exc)
    try:
        name = f"{validate_team_slug(team, 'team')}.json"
        verify_ancestors(notify_dir.parent)  # C3: never delete through a folder that was not checked
        dir_fd = os.open(notify_dir, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return
    except _NOTIFY_ERRORS as err:  # UnsafeDatabasePathError is a ValueError
        _LOG.warning("stale notify watermark for %s not removed: its folder failed a check: %s",
                     team, type(err).__name__)
        return
    try:
        _check_owned(os.fstat(dir_fd), notify_dir)
        os.unlink(name, dir_fd=dir_fd)  # relative to the verified folder; unlink never follows the last link
    except FileNotFoundError:
        return
    except (UnsafeDatabasePathError, *_NOTIFY_ERRORS) as err:
        _LOG.warning("stale notify watermark for %s could not be removed: %s", team, type(err).__name__)
    finally:
        os.close(dir_fd)


def mark_hook_seen(bus_dir: Path, team: str, seq: int, *, started_at: float) -> Path:
    """Record that a full ``hook-check`` found nothing pending at watermark *seq*.

    Args:
        bus_dir: Maildir bus root.
        team: Team slug.
        seq: The watermark ``seq`` read *before* the check listed anything.
        started_at: Epoch seconds when the check started; becomes the stamp's mtime, so anything
            written while the check ran still counts as newer than the stamp.

    Returns:
        The stamp path.

    Raises:
        UnsafeDatabasePathError: If the notify folder or an ancestor fails C3, or off POSIX.
        ValueError: If *team* is invalid or the stamp file is refused.
        OSError: If the stamp cannot be written.
    """
    from agentteams._bus_db import write_notify_file
    from agentteams._coord_team_discovery import validate_team_slug

    clean = validate_team_slug(team, "team")
    path = write_notify_file(notify_dir_for(bus_dir), f"{clean}{SEEN_SUFFIX}", f"{int(seq)}\n")
    os.utime(path, (started_at, started_at), follow_symlinks=False)
    return path


def read_seen_closed_ack_ids(bus_dir: Path, team: str) -> set[str]:
    """Read already-surfaced ``closed`` ack-reply IDs from ``.notify/<team>.hook-seen-acks.json``."""
    from agentteams._coord_team_discovery import validate_team_slug

    clean = validate_team_slug(team, "team")
    path = notify_dir_for(bus_dir) / f"{clean}{SEEN_ACKS_SUFFIX}"
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError:
        return set()
    try:
        raw = os.read(fd, 65536)
    finally:
        os.close(fd)
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return set()
    ids = data.get("seen_ids") if isinstance(data, dict) else None
    if not isinstance(ids, list):
        return set()
    return {str(x).strip() for x in ids if isinstance(x, str) and x.strip()}


def record_seen_closed_ack_ids(bus_dir: Path, team: str, msg_ids: Iterable[str]) -> Path | None:
    """Persist surfaced ``closed`` ack-reply IDs into ``.notify/<team>.hook-seen-acks.json`` (0o600)."""
    from agentteams._bus_db import write_notify_file
    from agentteams._coord_team_discovery import validate_team_slug

    new_ids = [str(m).strip() for m in msg_ids if str(m).strip()]
    if not new_ids:
        return None
    clean = validate_team_slug(team, "team")
    existing = list(read_seen_closed_ack_ids(bus_dir, clean))
    merged = list(dict.fromkeys(existing + new_ids))[-_MAX_SEEN_ACK_IDS:]
    payload = json.dumps({"seen_ids": merged, "updated_at": round(time.time(), 3)}, separators=(",", ":")) + "\n"
    return write_notify_file(notify_dir_for(bus_dir), f"{clean}{SEEN_ACKS_SUFFIX}", payload)


def kqueue_available() -> bool:
    """Return True when ``select.kqueue`` exists (macOS and the BSDs; never Linux or Windows).

    Returns:
        Whether the kernel wake can be used.

    Raises:
        Nothing.
    """
    return hasattr(select, "kqueue")


class VnodeWatch:
    """A kqueue ``EVFILT_VNODE`` watch on a few paths; a plain sleep where kqueue is missing.

    Use it as a context manager: the descriptors and the kqueue are closed on exit, whatever
    happens. Register *before* checking for changes, then :meth:`wait`, so a change that lands
    between the check and the wait still wakes it.
    """

    def __init__(self, paths: Iterable[Path]) -> None:
        """Remember *paths*; nothing is opened until the ``with`` block starts.

        Args:
            paths: Files or folders to watch. Missing ones are skipped (see :attr:`complete`).

        Raises:
            Nothing.
        """
        self.paths = [Path(p) for p in paths]
        self._fds: list[int] = []
        self._kq: Any = None
        #: True when kqueue is in use and every path was registered.
        self.complete = False

    def __enter__(self) -> "VnodeWatch":
        """Open each path ``O_NOFOLLOW`` and register it; fall back to sleeping on any kqueue error."""
        if not kqueue_available() or not self.paths:
            return self
        flags = os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_EVTONLY", 0)
        fflags = (select.KQ_NOTE_WRITE | select.KQ_NOTE_DELETE | select.KQ_NOTE_RENAME
                  | select.KQ_NOTE_EXTEND | select.KQ_NOTE_ATTRIB)
        try:
            self._kq = select.kqueue()
            changes = []
            for path in self.paths:
                try:
                    fd = os.open(path, flags)
                except OSError as exc:
                    _LOG.debug("kqueue: not watching %s: %s", path, exc)
                    continue
                self._fds.append(fd)
                changes.append(select.kevent(fd, filter=select.KQ_FILTER_VNODE,
                                             flags=select.KQ_EV_ADD | select.KQ_EV_CLEAR, fflags=fflags))
            if changes:
                self._kq.control(changes, 0, 0)
            self.complete = len(changes) == len(self.paths)
        except OSError as exc:
            _LOG.debug("kqueue unavailable, polling instead: %s", exc)
            self._close()
        return self

    def wait(self, timeout: float) -> bool:
        """Block until a watched path changes or *timeout* seconds pass.

        Args:
            timeout: Seconds to wait at most (negative counts as 0).

        Returns:
            True when a kernel event woke it; False on timeout or when it only slept.

        Raises:
            Nothing.
        """
        timeout = max(0.0, float(timeout))
        if self._kq is None or not self._fds:
            time.sleep(timeout)
            return False
        start = time.monotonic()
        try:
            return bool(self._kq.control(None, len(self._fds), timeout))
        except OSError as exc:
            _LOG.debug("kqueue wait failed, sleeping instead: %s", exc)
            time.sleep(max(0.0, timeout - (time.monotonic() - start)))
            return False

    def _close(self) -> None:
        fds, self._fds = self._fds, []
        for fd in fds:
            with contextlib.suppress(OSError):  # already closed: nothing left to release
                os.close(fd)
        kq, self._kq = self._kq, None
        if kq is not None:
            kq.close()
        self.complete = False

    def __exit__(self, *exc_info: object) -> None:
        """Close every descriptor and the kqueue."""
        self._close()


__all__ = [
    "NOTIFY_DIRNAME",
    "SEEN_ACKS_SUFFIX",
    "SEEN_SUFFIX",
    "VnodeWatch",
    "bus_dir_of",
    "kqueue_available",
    "maildir_pending_ids",
    "mark_hook_seen",
    "notify_dir_for",
    "read_seen_closed_ack_ids",
    "read_watermark",
    "record_seen_closed_ack_ids",
    "refresh_counted_quietly",
    "refresh_maildir_watermark",
    "refresh_quietly",
    "refresh_watermark",
    "watermark_path",
]
