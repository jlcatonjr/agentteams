"""An opt-in, local log of real ``--query-index`` calls, for rerunning the retrieval experiment.

Recommendation R7 of the plan-format research: the retrieval experiment ran on a synthetic query set,
and the way to test it on real use is to record real queries for a few weeks. This module appends one
JSON line per query when the brief sets ``memory_index_query_log: true``. It is off by default.

The log is local and cannot be committed. It lives in :data:`LOG_DIR_NAME` at the project root, a folder
that holds its own ``.gitignore`` of ``*``, so git ignores everything in it in any repository. Queries can
contain words a team would not publish, which is why the folder ignores itself rather than relying on the
repository's own ignore rules.

A failure to log never changes a query's result or exit status: it prints one line to stderr.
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


def _log_dir(root: Path) -> Path:
    """The log folder, created with its ``.gitignore`` when missing; never a link."""
    folder = root / LOG_DIR_NAME
    if os.path.lexists(folder):
        if not stat.S_ISDIR(os.lstat(folder).st_mode):
            raise OSError(f"{folder} is a symbolic link or not a folder; nothing was logged")
    else:
        folder.mkdir(mode=0o700)
    ignore = folder / ".gitignore"
    if not os.path.lexists(ignore):
        fd = os.open(ignore, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o644)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write("# Local state written by agentteams; never committed.\n*\n")
    return folder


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
        OSError: The folder or the log is a symbolic link or not a regular file, the log is at
            :data:`MAX_LOG_BYTES`, or it cannot be written.
    """
    folder = _log_dir(root)
    entry = {
        "time": (now or datetime.datetime.now(datetime.timezone.utc)).isoformat(timespec="seconds"),
        "query": query[:MAX_QUERY_CHARS], "k": k, "strategy": strategy,
        "hits": len(hits), "paths": [str(h.get("path", "")) for h in hits],
    }
    line = (json.dumps(entry, ensure_ascii=False) + "\n").encode("utf-8")
    target = folder / LOG_NAME
    flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(target, flags, 0o600)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise OSError(f"{target} is not a regular file; nothing was logged")
        if st.st_size + len(line) > MAX_LOG_BYTES:
            raise OSError(f"{target} has reached {MAX_LOG_BYTES} bytes; nothing was logged")
        os.write(fd, line)
    finally:
        os.close(fd)
    return target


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
    except OSError as exc:
        print(f"  !  The query was not logged ({exc}).", file=sys.stderr)


__all__ = ["BRIEF_KEY", "LOG_DIR_NAME", "LOG_NAME", "MAX_LOG_BYTES", "MAX_QUERY_CHARS", "enabled", "log_path",
           "maybe_record", "record"]
