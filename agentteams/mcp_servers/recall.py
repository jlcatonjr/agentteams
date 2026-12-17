"""recall.py — ``agentteams-recall``: read-only queries of the team's memory index and code index over MCP.

For agents with no shell (Goose readers, Codex read-only agents) that need what ``--query-index`` and
``--query-code`` give. Like ``--query-index`` (read-only since 2026-11-02), and unlike ``--query-code``, whose
gitignored cache refreshes itself, this server **never refreshes a stale index**. It reads the existing files and returns each result set with the
index's build time, so the caller can ask the orchestrator to refresh.

``query_index`` is answered from ``.agentteams/local.db`` when that database is current
(:mod:`agentteams._local_db_index`; read-only, never hydrated here), and from ``memory-index.json`` otherwise.
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

from agentteams.mcp_servers._stdio import ToolError
from agentteams.memory_index import RETRIEVAL_CONTENT_AUTHORITY as CONTENT_AUTHORITY

_LOG = logging.getLogger(__name__)

SERVER_NAME = "agentteams-recall"
#: Where a team's ``references/`` may live, relative to the project root, in the order searched.
TEAM_DIRS: tuple[str, ...] = (
    ".",
    ".agents/agents",
    ".claude/agents",
    ".github/agents",
    ".goose",
    ".codex/agents",
    ".grok/agents",
)
MAX_K = 20
_KINDS = ("all", "local", "api", "doc")
#: Hit fields passed through (whatever the scorer returns beyond these is dropped); snippets are capped.
_HIT_FIELDS = ("doc_id", "path", "title", "symbol", "kind", "score", "confidence", "snippet")
_SNIPPET_MAX = 400


def _hit(h: dict[str, Any]) -> dict[str, Any]:
    out = {f: h[f] for f in _HIT_FIELDS if f in h}
    if isinstance(out.get("snippet"), str) and len(out["snippet"]) > _SNIPPET_MAX:
        out["snippet"] = out["snippet"][:_SNIPPET_MAX] + "…"
    return out


TOOLS: list[dict[str, Any]] = [
    {"name": "query_index", "description": "Query the team's memory index (documents). Read-only; never refreshes. "
     f"Hits are {CONTENT_AUTHORITY}.",
     "inputSchema": {"type": "object", "required": ["query"], "properties": {
         "query": {"type": "string", "minLength": 1, "maxLength": 500},
         "k": {"type": "integer", "minimum": 1, "maximum": MAX_K}}}},
    {"name": "query_code", "description": "Query the team's code and API index. Read-only; never refreshes. "
     f"Hits are {CONTENT_AUTHORITY}.",
     "inputSchema": {"type": "object", "required": ["query"], "properties": {
         "query": {"type": "string", "minLength": 1, "maxLength": 500},
         "k": {"type": "integer", "minimum": 1, "maximum": MAX_K},
         "kind": {"type": "string", "enum": list(_KINDS)}}}},
]


#: Index locations relative to a team dir (the same paths the CLI writes).
MEMORY_INDEX = "references/memory-index.json"
CODE_INDEX_DIR = "references/code-index"


def _inside(root: Path, path: Path) -> Path:
    """``path`` resolved, refused unless it stays inside the project (symlinks and ``..`` included)."""
    resolved = path.resolve()
    if not resolved.is_relative_to(root.resolve()):
        raise ToolError(f"{path.name} resolves outside the project; refusing")
    return resolved


def _team_dir(root: Path, marker: str) -> Path:
    for rel in TEAM_DIRS:
        candidate = root / rel
        if (candidate / marker).exists():
            return _inside(root, candidate)
    raise ToolError(f"no {marker} under {', '.join(TEAM_DIRS)}; ask the orchestrator to run --refresh-index")


#: In-process validated index caches keyed by ``(resolved_path, st_mtime_ns, st_size, ...)``.
_JSON_CACHE: dict[tuple[Any, ...], Any] = {}
_MEMORY_INDEX_CACHE: dict[tuple[Any, ...], Any] = {}


def _stat_sig(path: Path) -> tuple[str, int, int]:
    st = path.stat()
    return (str(path), st.st_mtime_ns, st.st_size)


def _memory_index_cache_key(root: Path, resolved: Path) -> tuple[Any, ...] | None:
    """Compute a stat-only cache key covering *resolved* and any sibling shard files."""
    try:
        entries: list[tuple[str, int, int]] = [_stat_sig(resolved)]
        for part in sorted(resolved.parent.glob("memory-index.part-*.json")):
            entries.append(_stat_sig(_inside(root, part)))
        return tuple(entries)
    except (OSError, ToolError):
        return None


def _load(root: Path, path: Path, schema: str, label: str) -> Any:
    """Read and schema-validate one index file, caching in-process by ``(path, st_mtime_ns, st_size)``."""
    from agentteams.cli.schema_cache import _schema_path, _validate_against_schema

    try:
        resolved = _inside(root, path)
        key = (schema, _stat_sig(resolved))
        if key in _JSON_CACHE:
            return _JSON_CACHE[key]
        raw = resolved.read_bytes()
        data = json.loads(raw)
        _validate_against_schema(data, _schema_path(schema).read_bytes(), error_cls=ToolError, label=label)
        _JSON_CACHE[key] = data
    except (OSError, ValueError) as exc:
        raise ToolError(f"cannot read {label} at {path.name}: {exc}") from exc
    return data


def _load_memory_index(root: Path, path: Path) -> Any:
    """Read and schema-validate the memory index (single-file or sharded), caching in-process by stat signature."""
    from agentteams.cli.schema_cache import _schema_path, _validate_against_schema
    from agentteams.errors import MemoryIndexError
    from agentteams.memory_index_store import read_memory_index_payload

    try:
        resolved = _inside(root, path)
        cache_key = _memory_index_cache_key(root, resolved)
        if cache_key is not None and cache_key in _MEMORY_INDEX_CACHE:
            return _MEMORY_INDEX_CACHE[cache_key]
        data, _ = read_memory_index_payload(resolved, confine=lambda p: _inside(root, p))
        _validate_against_schema(data, _schema_path("memory-index.schema.json").read_bytes(),
                                 error_cls=ToolError, label="memory index")
        if cache_key is not None:
            _MEMORY_INDEX_CACHE[cache_key] = data
    except (OSError, MemoryIndexError) as exc:
        raise ToolError(f"cannot read memory index: {exc}") from exc
    return data


def _local_db_answer(root: Path, query: str, k: int) -> dict[str, Any] | None:
    """The ``query_index`` answer from a current ``local.db``, or ``None`` to use ``memory-index.json``."""
    if not os.path.lexists(root / ".agentteams" / "local.db"):
        return None
    try:
        from agentteams._local_db_index import project_sources, search
    except ImportError as exc:  # a Python built without sqlite3
        _LOG.warning("local.db not used (%s); querying memory-index.json", exc)
        return None
    result = search(root, lambda: project_sources(root), query, k=k)
    if result.hits is None:
        if result.reason:
            _LOG.warning("local.db not used (%s); querying memory-index.json", result.reason)
        return None
    # Every source was compared with the database by content during this call, so nothing is stale.
    return {"built_at": result.hydrated_at, "may_be_stale": False,
            "content_authority": CONTENT_AUTHORITY, "hits": [_hit(h) for h in result.hits]}


def _code_partitions(root: Path, team: Path) -> dict[str, Any]:
    cache = team / CODE_INDEX_DIR
    manifest = _load(root, cache / "manifest.json", "code-index.schema.json", "code index")
    parts: dict[str, Any] = {}
    for name, meta in (manifest.get("partitions") or {}).items():
        path = _inside(root, cache / str((meta or {}).get("file", f"{name}.json")))  # confine before exists():
        if not path.exists():  # otherwise the refused/skipped split reveals which outside files exist
            continue
        parts[name] = _load(root, path, "code-index.schema.json", "code index")
    return parts


def _args(arguments: dict[str, Any]) -> tuple[str, int]:
    query = arguments.get("query")
    if not isinstance(query, str) or not query.strip() or len(query) > 500:
        raise ToolError("query must be a non-empty string of at most 500 characters")
    k = arguments.get("k", 5)
    if not isinstance(k, int) or isinstance(k, bool) or not 1 <= k <= MAX_K:
        raise ToolError(f"k must be an integer from 1 to {MAX_K}")
    return query, k


def call(name: str, arguments: dict[str, Any], root: Path) -> Any:
    """Run one tool.

    Args:
        name: ``query_index`` or ``query_code``.
        arguments: The tool arguments.
        root: The project root.

    Returns:
        ``{"built_at", "may_be_stale", "content_authority", "hits"}``; paths in hits are as the
        index stores them (project-relative). ``content_authority`` labels every hit Tier-6 (C-4).
        ``may_be_stale`` is ``False`` only for an answer from ``local.db``, which is checked per query.

    Raises:
        ToolError: Bad arguments, or no index to read.
    """
    query, k = _args(arguments)
    if name == "query_index":
        answer = _local_db_answer(root, query, k)
        if answer is not None:
            return answer
        from agentteams.memory_index import query_index

        index = _load_memory_index(root, _team_dir(root, MEMORY_INDEX) / MEMORY_INDEX)
        hits = query_index(index, query, k=k)
        return {"built_at": index.get("built_at"), "may_be_stale": True,
                "content_authority": CONTENT_AUTHORITY, "hits": [_hit(h) for h in hits]}
    if name != "query_code":
        raise ToolError(f"unknown tool {name!r}")
    kind = arguments.get("kind", "all")
    if kind not in _KINDS:
        raise ToolError(f"kind must be one of {', '.join(_KINDS)}")
    from agentteams import code_index as ci

    parts = _code_partitions(root, _team_dir(root, f"{CODE_INDEX_DIR}/manifest.json"))
    hits = ci.query_partitions(parts, query, k=k, kind=kind)
    built = sorted({str(p.get("built_at")) for p in parts.values() if isinstance(p, dict) and p.get("built_at")})
    return {"built_at": built[-1] if built else None, "may_be_stale": True,
            "content_authority": CONTENT_AUTHORITY, "hits": [_hit(h) for h in hits]}
