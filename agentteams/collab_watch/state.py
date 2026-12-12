"""state.py — collab-watch's state directory, state file and run lock.

* **Where.** ``$XDG_STATE_HOME/agentteams-collab-watch``, else ``~/Library/Application Support/agentteams-collab-watch``
  on macOS and ``~/.local/state/agentteams-collab-watch`` elsewhere. The directory is created 0700 and files 0600.
  A state directory inside a git worktree is refused, so the inbox (which holds untrusted text) can never be
  committed (@security SEC-2026-11-30-collab-watch-design, 8).
* **Lock.** An exclusive, non-blocking ``fcntl`` lock: a second run sees it held and exits 0.
* **Writes.** Atomic (a temporary file, fsync, rename). A corrupt state file is moved aside and the run starts from
  now, so a lost or broken file never replays history.
* **Reset.** A missing or corrupt state marks the fresh state with ``rebaseline`` (every source records its blockers'
  current status without firing) and ``filing_hold`` (no tracking issue is filed for the rest of that UTC day, since
  the day's count was lost). The marks are saved with the state, so whichever command saves first carries them.
* **Size.** A state file over :data:`MAX_STATE_BYTES` is refused (:class:`StateTooLargeError`), never treated as
  corrupt: emptying it would reset blockers, the filing count and the outbox.

Stdlib only.
"""

from __future__ import annotations

import fcntl
import json
import os
import stat
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from agentteams.atomicio import (
    FileTooLargeError,
    read_regular_nofollow,
    write_new_atomic,
)
from agentteams.gitdirs import worktree_refusal

APP_DIR = "agentteams-collab-watch"
STATE_FILE = "state.json"
#: The inbox's file names (here so the state can tell a lost state from a fresh directory).
INBOX_JSONL = "inbox.jsonl"
INBOX_MD = "inbox.md"
MAX_STATE_BYTES = 16 << 20
#: How many seen event ids are kept (newest first).
MAX_SEEN = 5000
_SECTIONS = ("heads", "cursors", "blockers", "seen", "sources", "issues", "issue_days", "issue_begun", "rate", "health",
             "rebaseline", "reviewer")
#: ``filing_hold``'s value before a poll replaces it with the day it holds.
HOLD_PENDING = "pending"
_LISTS = ("outbox", "issue_pending", "issue_check", "wake_pending")


class StateDirError(RuntimeError):
    """A state directory collab-watch refuses to use."""


class StateTooLargeError(RuntimeError):
    """A state file larger than :data:`MAX_STATE_BYTES`: refused, never moved aside or emptied."""


def default_state_dir(env: Mapping[str, str] | None = None, platform: str | None = None) -> Path:
    """The default state directory.

    Args:
        env: The environment (default ``os.environ``).
        platform: ``sys.platform`` (default the running one).

    Returns:
        ``$XDG_STATE_HOME/agentteams-collab-watch`` when that is an absolute path, else the platform default.

    Raises:
        Nothing.
    """
    env = os.environ if env is None else env
    platform = sys.platform if platform is None else platform
    xdg = env.get("XDG_STATE_HOME", "")
    if xdg and os.path.isabs(xdg):
        return Path(xdg) / APP_DIR
    home = Path(env.get("HOME") or Path.home())
    if platform == "darwin":
        return home / "Library" / "Application Support" / APP_DIR
    return home / ".local" / "state" / APP_DIR


def check_state_dir(path: Path) -> Path:
    """Create (0700) and vet the state directory.

    Args:
        path: The directory; it must be absolute.

    Returns:
        The directory, resolved.

    Raises:
        StateDirError: It is relative, inside a git worktree (or a ``.git`` pointer on its way can't be vetted), a
            symlink or not a directory, or owned by another user.
    """
    path = Path(path)
    if not path.is_absolute():
        raise StateDirError("the state directory must be an absolute path")
    why = worktree_refusal(path, str(path))
    if why:
        raise StateDirError(f"{why}; the state directory must live outside every checkout")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    st = os.lstat(path)
    if not stat.S_ISDIR(st.st_mode):
        raise StateDirError(f"{path} is a symlink or not a directory")
    if st.st_uid != os.geteuid():
        raise StateDirError(f"{path} is owned by another user")
    if stat.S_IMODE(st.st_mode) != 0o700:
        os.chmod(path, 0o700)
    return path.resolve()


def write_private(directory: Path, name: str, text: str) -> Path:
    """Atomically write a 0600 file in the state directory.

    Args:
        directory: The vetted state directory.
        name: The file name.
        text: Its content.

    Returns:
        The file's path.

    Raises:
        OSError: The write fails.
    """
    return write_new_atomic(directory, name, text.encode("utf-8"), mode=0o600)


def append_private(path: Path, line: str) -> None:
    """Append one line to a 0600 file, never following a symlink.

    Args:
        path: The file (created 0600 when absent).
        line: The line, without its newline.

    Raises:
        OSError: The file can't be opened or written.
    """
    fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        os.write(fd, (line + "\n").encode("utf-8"))
    finally:
        os.close(fd)


def lost_state_trace(directory: Path) -> str | None:
    """Name a file in the state directory that only an earlier state leaves behind (F7, R2).

    Any of ``inbox.jsonl``, ``inbox.md``, a rotated ``inbox.jsonl.full-*`` or a moved-aside ``state.json.corrupt-*``
    shows a state existed, so a missing ``state.json`` beside one was lost, not never written. Each is checked, not
    just the inbox, so losing the inbox too, or losing the state before any delivery after a rotation or a corrupt
    file, is still reported rather than re-baselining silently.

    Args:
        directory: The state directory.

    Returns:
        The first such file's name, or None for a directory with none (a fresh one).

    Raises:
        OSError: The directory can't be listed.
    """
    directory = Path(directory)
    for name in (INBOX_JSONL, INBOX_MD):
        if os.path.lexists(directory / name):
            return name
    for name in sorted(os.listdir(directory)):
        if name.startswith((f"{INBOX_JSONL}.full-", f"{STATE_FILE}.corrupt-")):
            return name
    return None


class State:
    """The state file: heads, cursors, blocker results, seen ids, source health, outbox and rate state."""

    def __init__(self, directory: Path) -> None:
        """Bind to a vetted state directory.

        Args:
            directory: The directory :func:`check_state_dir` returned.

        Raises:
            ValueError: *directory* isn't an absolute path.
        """
        if not isinstance(directory, (str, Path)) or not Path(directory).is_absolute():
            raise ValueError("the state directory must be an absolute path (from check_state_dir)")
        self.dir = Path(directory)
        self.data: dict[str, Any] = {}
        self.reset_reason: str | None = None

    def load(self, stamp: str = "") -> State:
        """Read the state file; a missing one is empty, a corrupt one is moved aside, an oversized one is refused.

        A missing or corrupt file marks the fresh state with ``rebaseline`` and ``filing_hold`` (see the module
        docstring), so the lost blocker results and filing count can't replay. A corrupt file, or a missing one in a
        directory that holds a trace of an earlier state (:func:`lost_state_trace`: the state was lost, not never
        written), also sets :attr:`reset_reason` and records it in the state's ``reset_reason``, which the next poll
        reports as an error and a notification. A truly fresh directory stays quiet.

        Args:
            stamp: A timestamp for the moved-aside name.

        Returns:
            ``self``.

        Raises:
            OSError: A corrupt file can't be moved aside.
            StateTooLargeError: The file is larger than :data:`MAX_STATE_BYTES`; it is left where it is.
        """
        path = self.dir / STATE_FILE
        try:
            data = json.loads(read_regular_nofollow(path, MAX_STATE_BYTES).decode("utf-8"))
            if not isinstance(data, dict) or not all(isinstance(data.get(k, {}), dict) for k in _SECTIONS):
                raise ValueError("not a state object")
        except FileNotFoundError:
            data, reset = {}, True
            trace = lost_state_trace(self.dir)
            if trace:
                self.reset_reason = (f"the state file is missing but {trace!r} exists, so the state was lost; starting "
                                     "from now: blockers re-baselined without firing, tracking issues held today")
        except FileTooLargeError as exc:
            raise StateTooLargeError(
                f"{path} is larger than {MAX_STATE_BYTES >> 20} MiB; refusing it rather than starting from empty. "
                "Check its outbox and issue_pending lists, trim or move the file aside, then run again") from exc
        except (OSError, ValueError):
            aside = path.with_name(f"{STATE_FILE}.corrupt-{stamp or 'unknown'}")
            os.replace(path, aside)
            data, reset = {}, True
            self.reset_reason = (f"the state file was corrupt; moved to {aside.name}; starting from now: blockers "
                                 "re-baselined without firing, tracking issues held today")
        else:
            reset = False
        if reset:
            data.update(rebaseline={"done": {}}, filing_hold=HOLD_PENDING)
        if self.reset_reason:
            data["reset_reason"] = self.reset_reason
        for key in _SECTIONS:
            data.setdefault(key, {})
        for key in _LISTS:
            if not isinstance(data.get(key), list):
                data[key] = []
        self.data = data
        return self

    def save(self) -> None:
        """Write the state file atomically (0600), keeping the newest :data:`MAX_SEEN` seen ids.

        Raises:
            OSError: The write fails.
        """
        seen = self.data["seen"]
        if len(seen) > MAX_SEEN:
            for key in sorted(seen, key=lambda k: (str(seen[k]), k))[: len(seen) - MAX_SEEN]:
                del seen[key]
        write_private(self.dir, STATE_FILE, json.dumps(self.data, indent=1, sort_keys=True))


class Lock:
    """The run lock: one poll or health check at a time per state directory."""

    def __init__(self, directory: Path) -> None:
        """Open (0600) the lock file.

        Args:
            directory: The vetted state directory.
        """
        self.fd = os.open(Path(directory) / "lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)

    def acquire(self) -> bool:
        """Take the lock without waiting.

        Returns:
            True when taken; False when another run holds it.

        Raises:
            OSError: Locking fails for another reason.
        """
        try:
            fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        return True

    def release(self) -> None:
        """Release the lock and close the file.

        Raises:
            OSError: Closing fails.
        """
        os.close(self.fd)
