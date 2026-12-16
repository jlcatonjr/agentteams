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
    """``--hydrate-local-db``: (re)build ``.agentteams/local.db`` from the project's git-tracked index sources.

    Args:
        manifest: The team manifest (the ``memory_index_*`` keys choose the sources).
        output_dir: The team's agents directory.
        dry_run: Say what would be built, and write nothing.

    Returns:
        ``0`` when the database was built (or on a dry run), ``1`` when it could not be.
    """
    from agentteams.cli.artifacts import _memory_index_root, _memory_index_sources

    root = _memory_index_root(manifest, output_dir)
    sources = _memory_index_sources(manifest, output_dir)
    try:
        import sqlite3

        from agentteams._local_db_index import hydrate, local_db_path
    except ImportError as exc:
        print(f"  ✗  local.db needs Python's sqlite3 module ({exc}); queries keep using memory-index.json.",
              file=sys.stderr)
        return 1
    if dry_run:
        print(f"  [DRY RUN] would rebuild {local_db_path(root)} from the git-tracked files among "
              f"{len(sources)} memory-index source(s).")
        return 0
    try:
        result = hydrate(root, sources)
    except (OSError, RuntimeError, ValueError, sqlite3.Error) as exc:
        print(f"  ✗  local.db was not built: {exc}. Queries keep using memory-index.json.", file=sys.stderr)
        return 1
    if result.recreated:
        print("  !  The previous local.db was corrupt; it was deleted and built again.", file=sys.stderr)
    print(f"  ✓  Hydrated {result.db_path}: {result.indexed} document(s) indexed.")
    if result.encrypted:
        print(f"     {result.encrypted} file(s) hold encrypted content, so none of their text was indexed.")
    if result.untracked:
        print(f"  !  {len(result.untracked)} memory-index source(s) are not tracked by git, so local.db leaves them "
              f"out (such as {result.untracked[0]}). While they exist, queries keep using memory-index.json, "
              "so that no result is lost.", file=sys.stderr)
    if not _ignored(root, result.db_path):
        print("  ℹ  git does not ignore this file; add `.agentteams/local.db*` to .gitignore.", file=sys.stderr)
    return 0


def _ignored(root: Path, db_path: Path) -> bool:
    """Whether git ignores *db_path* (True when git gives no answer: there is then nothing useful to advise)."""
    from agentteams.memory_index_surfaces import _git_ignored

    rel = Path(os.path.relpath(db_path, os.path.abspath(root))).as_posix()
    ignored, problem, not_a_repo = _git_ignored(root, [rel])
    return bool(problem) or not_a_repo or rel in ignored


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
    from agentteams.cli.artifacts import _memory_index_root, _memory_index_sources

    if strategy != _LEXICAL:
        return None
    root = _memory_index_root(manifest, output_dir)
    if not os.path.lexists(root / ".agentteams" / "local.db"):
        return None
    try:
        from agentteams._local_db_index import search
    except ImportError as exc:
        print(f"  ℹ  local.db not used ({exc}); querying memory-index.json.", file=sys.stderr)
        return None
    result = search(root, lambda: _memory_index_sources(manifest, output_dir), query, k=k)
    if result.reason:
        print(f"  ℹ  local.db not used ({result.reason}); querying memory-index.json. "
              "`agentteams --hydrate-local-db` rebuilds it.", file=sys.stderr)
    return result.hits


__all__ = ["query_local_db", "run_hydrate_local_db"]
