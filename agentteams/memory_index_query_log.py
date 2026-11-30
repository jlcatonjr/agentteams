"""An opt-in, local log of real ``--query-index`` calls, for rerunning the retrieval experiment.

Recommendation R7 of the plan-format research: the retrieval experiment ran on a synthetic query set,
and the way to test it on real use is to record real queries for a few weeks. This module appends one
JSON line per query when the brief sets ``memory_index_query_log: true``. It is off by default.

The log is local and cannot be committed. It lives in :data:`LOG_DIR_NAME` at the project root, a folder
that holds its own ``.gitignore`` of ``*``, so git ignores everything in it in any repository. Queries can
contain words a team would not publish, which is why the folder ignores itself rather than relying on the
repository's own ignore rules.

A query the secret scanner rates high (a token, a key) is not written: its entry says ``"redacted": true``
and keeps only the counts and paths. A failure to log never changes a query's result or exit status: it
prints one line to stderr.
"""

from __future__ import annotations

import datetime
import json
import os
import stat
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

#: The brief key that switches logging on. Only the boolean ``True`` does.
BRIEF_KEY: str = "memory_index_query_log"
#: The self-ignoring folder at the project root.
LOG_DIR_NAME: str = ".agentteams-local"
#: The log file inside it: one JSON object per line.
LOG_NAME: str = "memory-index-queries.jsonl"
#: Logging stops (with one notice per query) once the log is this large.
MAX_LOG_BYTES: int = 5_000_000
#: Longest query text kept, in characters.
MAX_QUERY_CHARS: int = 500


def enabled(manifest: dict[str, Any]) -> bool:
    """Whether the team asked for query logging.

    Args:
        manifest: The team manifest.

    Returns:
        ``True`` only when :data:`BRIEF_KEY` is the boolean ``True``.
    """
    return manifest.get(BRIEF_KEY) is True


def log_path(root: Path) -> Path:
    """Where the log is for a project.

    Args:
        root: The project root.

    Returns:
        ``<root>/.agentteams-local/memory-index-queries.jsonl``.
    """
    return root / LOG_DIR_NAME / LOG_NAME


_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
_IGNORE_TEXT = "# Local state written by agentteams; never committed.\n*\n"
#: An existing ``.gitignore`` larger than this is refused: git reads all of it, so one read in part could hide a ``!``.
_MAX_IGNORE_BYTES = 65536


def _open_log_dir(root: Path) -> int:
    """A descriptor for the log folder, created when missing, opened without following a link.

    Every later open is relative to this descriptor, so the folder cannot be swapped for a link
    between the check and the write. Its ``.gitignore`` is created when missing; an existing one
    must be a regular file with a ``*`` line and no ``!`` line (a negation would un-ignore the log),
    or nothing is logged.
    """
    folder = root / LOG_DIR_NAME
    if not os.path.lexists(folder):
        os.mkdir(folder, 0o700)  # a race that creates it first is an OSError: one stderr line, nothing logged
    try:
        dir_fd = os.open(folder, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | _NOFOLLOW)
    except OSError as exc:
        raise OSError(f"{folder} is a symbolic link or not a folder; nothing was logged") from exc
    ready = False
    try:
        try:
            fd = os.open(".gitignore", os.O_WRONLY | os.O_CREAT | os.O_EXCL | _NOFOLLOW, 0o644, dir_fd=dir_fd)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(_IGNORE_TEXT)
        except FileExistsError:
            fd = os.open(".gitignore", os.O_RDONLY | _NOFOLLOW | os.O_NONBLOCK, dir_fd=dir_fd)
            with os.fdopen(fd, "rb") as fh:
                if not stat.S_ISREG(os.fstat(fh.fileno()).st_mode):
                    raise OSError(f"{folder}/.gitignore is not a regular file; nothing was logged") from None
                raw = fh.read(_MAX_IGNORE_BYTES + 1)
            if len(raw) > _MAX_IGNORE_BYTES:
                raise OSError(f"{folder}/.gitignore is larger than {_MAX_IGNORE_BYTES} bytes, so it cannot be checked "
                              "whole; nothing was logged") from None
            lines = raw.decode("utf-8", errors="replace").splitlines()
            rules = [line.strip() for line in lines if line.strip() and not line.strip().startswith("#")]
            if "*" not in rules or any(rule.startswith("!") for rule in rules):
                raise OSError(f"{folder}/.gitignore does not ignore everything (it needs a '*' line and no '!' line), "
                              "so the log could be committed; nothing was logged") from None
        ready = True
    finally:
        if not ready:
            os.close(dir_fd)
    return dir_fd


def _secret_shaped(query: str) -> bool:
    from agentteams.scan import scan_content

    return any(f.severity == "high" for f in scan_content(query, "<query>"))


def record(root: Path, query: str, *, k: int, strategy: str, hits: Sequence[dict[str, Any]],
           now: datetime.datetime | None = None) -> Path:
    """Append one query to the log.

    Args:
        root: The project root.
        query: The query text; longer text is cut to :data:`MAX_QUERY_CHARS`.
        k: The number of results asked for.
        strategy: The retrieval strategy used.
        hits: The results, in rank order; their ``path`` values are kept.
        now: The time to record (default: now, in UTC).

    Returns:
        The log file.

    Raises:
        OSError: The folder or the log is a symbolic link or not a regular file, the folder's
            ``.gitignore`` is not a regular file of at most 65,536 bytes with a ``*`` line and no ``!`` line,
            the log is at :data:`MAX_LOG_BYTES`, or it cannot be written.
    """
    text = query[:MAX_QUERY_CHARS]
    redacted = _secret_shaped(text)
    entry = {
        "time": (now or datetime.datetime.now(datetime.timezone.utc)).isoformat(timespec="seconds"),
        "query": None if redacted else text, "k": k, "strategy": strategy,
        "hits": len(hits), "paths": [str(h.get("path", "")) for h in hits],
    }
    if redacted:
        entry["redacted"] = True
    # ASCII escapes: a query that is not valid UTF-8 reaches Python as lone surrogates, which cannot be encoded.
    line = (json.dumps(entry) + "\n").encode("ascii")
    dir_fd = _open_log_dir(root)
    try:
        fd = os.open(LOG_NAME, os.O_WRONLY | os.O_APPEND | os.O_CREAT | _NOFOLLOW | os.O_NONBLOCK, 0o600, dir_fd=dir_fd)
    except OSError as exc:
        os.close(dir_fd)
        raise OSError(f"{root / LOG_DIR_NAME / LOG_NAME} cannot be opened ({exc.strerror}); nothing was logged") from exc
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise OSError(f"{root / LOG_DIR_NAME / LOG_NAME} is not a regular file; nothing was logged")
        if st.st_size + len(line) > MAX_LOG_BYTES:
            raise OSError(f"{root / LOG_DIR_NAME / LOG_NAME} has reached {MAX_LOG_BYTES} bytes; nothing was logged")
        os.write(fd, line)
    finally:
        os.close(fd)
        os.close(dir_fd)
    return log_path(root)


def maybe_record(manifest: dict[str, Any], root: Path, query: str, *, k: int, strategy: str,
                 hits: Sequence[dict[str, Any]]) -> None:
    """Log a query when the team asked for it; report a failure on stderr and carry on.

    Args:
        manifest: The team manifest.
        root: The project root.
        query: The query text.
        k: The number of results asked for.
        strategy: The retrieval strategy used.
        hits: The results.

    Raises:
        Nothing: a query never fails because it could not be logged.
    """
    if not enabled(manifest):
        return
    try:
        record(root, query, k=k, strategy=strategy, hits=hits)
    except (OSError, ValueError) as exc:  # ValueError: anything the encoding or scanner refuses
        print(f"  !  The query was not logged ({exc}).", file=sys.stderr)


__all__ = ["BRIEF_KEY", "LOG_DIR_NAME", "LOG_NAME", "MAX_LOG_BYTES", "MAX_QUERY_CHARS", "enabled", "log_path",
           "maybe_record", "record"]
