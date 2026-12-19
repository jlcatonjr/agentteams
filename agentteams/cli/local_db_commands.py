"""local_db_commands.py — ``--hydrate-local-db``, and the ``--query-index`` hook that tries ``local.db`` first.

The storage, the staleness check and the search live in :mod:`agentteams._local_db_index`. This module maps a
manifest to the memory index's sources and prints. Only ``--hydrate-local-db`` writes; a query never does.
``sqlite3`` is imported on use, so a Python built without it keeps the JSON index.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

#: The memory index's lexical strategy is the only one local.db answers; ``vector`` always uses the JSON index.
_LEXICAL = "lexical"


def run_hydrate_local_db(manifest: dict[str, Any], output_dir: Path, *, dry_run: bool = False) -> int:
    """``--hydrate-local-db``: (re)build ``.agentteams/local.db`` from the project's memory-index sources.

    Args:
        manifest: The team manifest (the ``memory_index_*`` keys choose the sources).
        output_dir: The team's agents directory.
        dry_run: Say what would be built (or why it would be refused), and write nothing.

    Returns:
        ``0`` when the database was built (or could be, on a dry run), ``1`` when it could not be.
    """
    from agentteams.cli.artifacts import _memory_index_root

    root = _memory_index_root(manifest, output_dir)
    try:
        import sqlite3

        from agentteams import _local_db_index as index
    except ImportError as exc:
        print(f"  ✗  local.db needs Python's sqlite3 module ({exc}); queries keep using memory-index.json.",
              file=sys.stderr)
        return 1
    try:
        if dry_run:
            index.verify_git_ignored(root)
            print(f"  [DRY RUN] would rebuild {index.local_db_path(root)} from "
                  f"{len(index.collect_sources(manifest, output_dir))} memory-index source(s).")
            return 0
        result = index.hydrate(root, index.collect_sources(manifest, output_dir))
    except (OSError, RuntimeError, ValueError, sqlite3.Error) as exc:
        # SQLite's own message can quote a planted row or name, so only the error's name is printed.
        why = index._sqlite_error_name(exc) if isinstance(exc, sqlite3.Error) else exc
        print(f"  ✗  local.db was not built: {why}. Queries keep using memory-index.json.", file=sys.stderr)
        return 1
    if result.quarantined:
        print(f"  !  The previous local.db was corrupt. It was set aside as {result.quarantined}, in case handoff "
              "cards can be recovered from it, and a new one was built. It may still hold the text of sources "
              "removed or excluded since it was built; delete it when you no longer need it.", file=sys.stderr)
    if result.purged:
        print("  !  A source was removed or excluded since the last hydration, so the quarantined copy "
              "(local.db.corrupt) and its sidecars were deleted.", file=sys.stderr)
    print(f"  ✓  Hydrated {result.db_path}: {result.indexed} document(s) indexed.")
    if result.encrypted:
        print(f"     {result.encrypted} file(s) hold encrypted content, so none of their text was indexed.")
    return 0


def query_local_db(manifest: dict[str, Any], output_dir: Path, query: str, k: int,
                   strategy: str) -> list[dict[str, Any]] | None:
    """Answer ``--query-index`` from ``local.db``, or return ``None`` so the caller uses the JSON index.

    Prints nothing when there is no ``local.db``. When there is one that cannot be used, says why on stderr.

    Args:
        manifest: The team manifest.
        output_dir: The team's agents directory.
        query: The query text.
        k: The most hits to return.
        strategy: The query strategy; anything but ``lexical`` returns ``None``.

    Returns:
        The hits (possibly none), or ``None``.
    """
    from agentteams.cli.artifacts import _memory_index_root

    if strategy != _LEXICAL:
        return None
    root = _memory_index_root(manifest, output_dir)
    if not os.path.lexists(root / ".agentteams" / "local.db"):
        return None
    try:
        from agentteams._local_db_index import collect_sources, search
    except ImportError as exc:
        print(f"  ℹ  local.db not used ({exc}); querying memory-index.json.", file=sys.stderr)
        return None
    result = search(root, lambda: collect_sources(manifest, output_dir), query, k=k)
    if result.reason:
        print(f"  ℹ  local.db not used ({result.reason}); querying memory-index.json. "
              "`agentteams --hydrate-local-db` rebuilds it.", file=sys.stderr)
    return result.hits


__all__ = ["query_local_db", "run_hydrate_local_db"]
