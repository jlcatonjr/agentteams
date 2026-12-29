"""_directive_paths.py — Surface-aware roster and directive ledger path resolution.

Resolves ``references/authorized-managers.txt`` and ``references/management-directives.log.csv``
consistently whether ``--project`` points to a repository root (where ``agentteams --update``
renders surface directories such as ``.claude/agents/references/``) or directly to a surface
team directory.
"""

from __future__ import annotations

from pathlib import Path

#: Canonical team surface subdirectories checked when a repository root has no top-level
#: ``references/authorized-managers.txt`` or ``references/management-directives.log.csv``.
SURFACE_TEAM_DIRS: tuple[str, ...] = (
    ".claude/agents",
    ".github/agents",
    ".goose/recipes",
    ".codex/agents",
    ".grok/agents",
    ".agents/agents",
    ".agentteams/canonical",
)


def parse_roster_file(roster_path: Path) -> set[str]:
    """Read and normalize manager team IDs from a non-symlink roster file."""
    if roster_path.is_symlink() or not roster_path.is_file():
        return set()
    try:
        raw = roster_path.read_text(encoding="utf-8")
    except OSError:
        return set()
    return {
        line.strip().lstrip("@").lower()
        for line in raw.splitlines()
        if line.strip() and not line.strip().startswith("#")
    }


def resolve_directive_team_root(
    root: Path,
    *,
    roster_rel: str,
    ledger_rel: str,
    error_cls: type[Exception] = RuntimeError,
) -> Path:
    """Resolve the directory holding *roster_rel* and *ledger_rel* under *root* (fail-closed on conflicts)."""
    top_roster = root / roster_rel
    top_log = root / ledger_rel
    if (top_roster.is_file() and not top_roster.is_symlink()) or (top_log.is_file() and not top_log.is_symlink()):
        return root

    roster_matches: list[tuple[Path, set[str]]] = []
    ledger_matches: list[Path] = []
    for rel in SURFACE_TEAM_DIRS:
        cand = root / rel
        if cand.is_symlink() or not cand.is_dir():
            continue
        r_path = cand / roster_rel
        l_path = cand / ledger_rel
        if l_path.is_file() and not l_path.is_symlink():
            ledger_matches.append(cand)
        if r_path.is_file() and not r_path.is_symlink():
            managers = parse_roster_file(r_path)
            if managers:
                roster_matches.append((cand, managers))

    if len(roster_matches) > 1:
        first_set = roster_matches[0][1]
        for other_dir, other_set in roster_matches[1:]:
            if other_set != first_set:
                raise error_cls(
                    f"authorized-managers.txt disagrees across surfaces "
                    f"({roster_matches[0][0]} vs {other_dir}); reconcile surfaces before issuing/verifying directives"
                )
    if ledger_matches:
        return ledger_matches[0]
    if roster_matches:
        return roster_matches[0][0]
    return root


def _iter_active_directive_roots(root: Path) -> list[Path]:
    """Return ``[root]`` plus every non-symlink existing surface directory under *root*."""
    candidates: list[Path] = [root]
    for rel in SURFACE_TEAM_DIRS:
        cand = root / rel
        if cand.is_symlink() or not cand.is_dir():
            continue
        if cand not in candidates:
            candidates.append(cand)
    return candidates


def read_monotonic_directive_rows(
    root: Path,
    *,
    ledger_rel: str,
    columns: tuple[str, ...] | list[str],
    read_ledger_fn: object,
    check_header_fn: object,
    check_chain_fn: object,
    error_cls: type[Exception] = RuntimeError,
) -> tuple[bool, list[dict[str, str]]]:
    """Read and merge ``management-directives.log.csv`` across all active surfaces (fail-closed union).

    Returns ``(any_ledger_found, merged_rows)``. Refuses symlinks, malformed/unreadable ledgers,
    broken chains, or conflicting signed fields for the same ``directive_id``, and takes
    ``max(uses)`` / ``min(max_uses)`` across surfaces so replay/exhaustion on any surface holds everywhere.
    """
    found_any = False
    merged_by_id: dict[str, dict[str, str]] = {}
    order: list[str] = []
    anonymous_rows: list[dict[str, str]] = []
    immutable_fields = ("manager_team", "managed_team", "task_scope", "expires_at")

    for cand_dir in _iter_active_directive_roots(root):
        log_path = cand_dir / ledger_rel
        if log_path.is_symlink():
            raise error_cls(f"refusing symlinked directive ledger: {log_path}")
        if not log_path.exists():
            continue
        if not log_path.is_file():
            raise error_cls(f"directive ledger is not a regular file: {log_path}")
        found_any = True
        cols, rows = read_ledger_fn(log_path)  # type: ignore[operator]
        check_header_fn(cols)  # type: ignore[operator]
        check_chain_fn(rows, cols)  # type: ignore[operator]
        for row in rows:
            did = (row.get("directive_id") or "").strip()
            if not did:
                anonymous_rows.append(dict(row))
                continue
            prev = merged_by_id.get(did)
            if prev is None:
                merged_by_id[did] = dict(row)
                order.append(did)
                continue
            for fld in immutable_fields:
                if (prev.get(fld) or "").strip() != (row.get(fld) or "").strip():
                    raise error_cls(
                        f"directive_id {did!r} disagrees on {fld!r} across surface ledgers; refusing"
                    )
            try:
                prev_uses = int(prev.get("uses", ""))
                cur_uses = int(row.get("uses", ""))
            except (TypeError, ValueError):
                prev["uses"] = "malformed"
            else:
                if cur_uses > prev_uses:
                    prev["uses"] = str(cur_uses)
                    prev["signature"] = row.get("signature", "")
                    prev["prev_digest"] = row.get("prev_digest", "")
            try:
                prev_max = int(prev.get("max_uses", ""))
                cur_max = int(row.get("max_uses", ""))
                prev["max_uses"] = str(min(prev_max, cur_max))
            except (TypeError, ValueError):
                prev["max_uses"] = "malformed"

    return found_any, [merged_by_id[did] for did in order] + anonymous_rows
