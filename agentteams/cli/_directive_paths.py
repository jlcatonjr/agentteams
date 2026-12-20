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
