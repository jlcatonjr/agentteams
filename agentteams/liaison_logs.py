"""liaison_logs.py — Manage external CSV log files for the Repo Liaison agent.

The Repo Liaison and security workflows track four kinds of log data:

  * Per-repo changelogs — one row per cross-repository file change
  * Cross-orchestrator coordination log — one row per orchestrator exchange
  * Security decisions log — one row per PASS/HALT/CONDITIONAL PASS verdict
  * AgentTeamsModule remediation log — one row per Post-Deliverable Retrospective
    finding about the agentteams tool itself (see
    ``retrospective-remediation.reference.template.md``)

These are stored as CSV files in the ``references/`` directory rather than
inline markdown tables, so they stay machine-readable and do not bloat the
agent file over time.

Public API
----------
init_csv_stubs(refs_dir)
    Create the CSV stub files (header row only; a new MCP need register may get seeded rows) if they do not
    yet exist.
    Safe to call on every generation run — never overwrites existing data.

migrate_inline_logs(adjacent_repos_md, refs_dir)
    Scan an existing ``adjacent-repos.md`` for inline markdown log tables,
    extract any data rows to the corresponding CSV files, and rewrite the
    markdown file to reference the CSVs instead.  Returns a ``MigrateResult``
    describing what was found and moved.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from agentteams.atomicio import atomic_rewrite_csv_rows
from agentteams.mcp_need import MCP_NEEDS_CSV, MCP_NEEDS_HEADERS

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

#: File name for the per-repo changelog CSV (relative to references/)
CHANGELOG_CSV = "adjacent-repos-changelog.csv"

#: File name for the cross-orchestrator coordination log CSV
COORD_LOG_CSV = "adjacent-repos-coordination-log.csv"

#: File name for the security decisions log CSV
SECURITY_DECISIONS_CSV = "security-decisions.log.csv"

#: File name for the AgentTeamsModule-itself remediation backlog CSV (Post-Deliverable
#: Retrospective — see retrospective-remediation.reference.template.md). Deliberately has no
#: matching `*.csv.template` static file: the 3 existing ones (changelog/coord-log/security)
#: have zero readers anywhere in this package and are a drift risk, not a pattern to extend —
#: this constant list is the only source of truth for the header row.
AGENTTEAMS_REMEDIATION_CSV = "agentteams-remediation-log.csv"

#: File name for the spawn-authority query-funnel escalation ledger CSV. A prime orchestrator
#: appends one row per ambiguous decision it resolves on the user's behalf (see
#: orchestrator-spawn-authority.reference.template.md). Writing it is a governance obligation, not
#: runtime-enforced — it is the sole detection surface for silent self-resolution, so it doubles as
#: the source for the session-close post-implementation review report. Append-only; a generated
#: agent never edits an existing row.
ESCALATION_LOG_CSV = "orchestrator-escalation.log.csv"

#: File name for the conflict log that ``@conflict-auditor`` fills (via rows it returns to the orchestrator)
#: and ``@conflict-resolution`` reads. Seeded beside the other logs so the orchestrator's validated
#: append (``python -m agentteams.governance_logs append``) has a header to check against: an unseeded
#: log could not be appended to, so it stayed empty and Workflow 11 Part B never saw an open row
#: (item 06, G-09-2). Its path in agent prose is ``{CONFLICT_LOG_PATH}``.
CONFLICT_LOG_CSV = "conflict-log.csv"

#: Column headers for each CSV
CHANGELOG_HEADERS: list[str] = ["date", "repo_name", "action", "files_changed", "summary"]
COORD_LOG_HEADERS: list[str] = ["date", "adjacent_repo", "direction", "outcome", "handoff_id"]
SECURITY_DECISIONS_HEADERS: list[str] = [
    "timestamp",
    "requesting_agent",
    "action_reviewed",
    "verdict",
    "conditions",
    "conditions_verified",
]
#: `resolved_date`/`resolved_evidence` were added 2026-07-30. Before them the log had no way to
#: express "done": every one of 53 rows read `status=open`, including 8 whose defect had
#: demonstrably been fixed, so the backlog overstated outstanding work by ~15% and anyone
#: prioritising from it spent effort on solved problems. The two columns make a status transition
#: falsifiable — a `shipped` row has to say when, and point at something.
#:
#: The status lifecycle itself is unchanged and remains maintainer-owned
#: (`open` -> `triaged` -> `shipped` | `wontfix`); a generated agent still only ever appends rows
#: with `status=open` and never edits an existing one. See
#: `templates/universal/retrospective-remediation.reference.template.md`.
AGENTTEAMS_REMEDIATION_HEADERS: list[str] = [
    "date",
    "source_repo",
    "category",
    "summary",
    "proposed_touch_points",
    "status",
    "resolved_date",
    "resolved_evidence",
]
#: Pre-2026-07-30 6-column header upgraded by :func:`migrate_remediation_log`.
LEGACY_REMEDIATION_HEADERS: list[str] = [
    "date",
    "source_repo",
    "category",
    "summary",
    "proposed_touch_points",
    "status",
]
#: Surface subdirectories checked alongside repo-root ``references/`` for remediation logs.
_REMEDIATION_SURFACE_DIRS: tuple[str, ...] = (
    ".github/agents",
    ".claude/agents",
    ".goose/recipes",
    ".codex/agents",
    ".grok/agents",
    ".agents/agents",
    ".agentteams/canonical",
)
#: Escalation ledger columns. `resolution_mode` ∈ {self-resolved, user-forwarded};
#: `needs_user_review` ∈ {yes, no} drives the session-close post-implementation review report.
ESCALATION_LOG_HEADERS: list[str] = [
    "date",
    "prime",
    "delegate",
    "delegate_repo",
    "query",
    "resolution_mode",
    "decision",
    "ambiguity",
    "needs_user_review",
    "notes",
]
#: The conflict-log columns ``conflict-auditor.template.md`` (Conflict Log Format) defines; a test keeps
#: the two equal.
CONFLICT_LOG_HEADERS: list[str] = [
    "date", "category", "code", "severity", "file", "description", "status", "resolution",
]

# ---------------------------------------------------------------------------
# Result dataclass
# ---------------------------------------------------------------------------

@dataclass
class MigrateResult:
    """Result of a ``migrate_inline_logs`` call.

    Attributes:
        changelog_rows_moved:   Number of changelog rows extracted to CSV.
        coord_log_rows_moved:   Number of coordination log rows extracted to CSV.
        adjacent_repos_md_updated: True if the markdown file was rewritten.
        skipped:                True if the markdown file did not exist.
        errors:                 Human-readable messages for any failures.
    """
    changelog_rows_moved: int = 0
    coord_log_rows_moved: int = 0
    adjacent_repos_md_updated: bool = False
    skipped: bool = False
    errors: list[str] = field(default_factory=list)

    @property
    def rows_moved(self) -> int:
        """Total rows moved across both logs."""
        return self.changelog_rows_moved + self.coord_log_rows_moved

    @property
    def success(self) -> bool:
        return not self.errors


# ---------------------------------------------------------------------------
# Regex helpers
# ---------------------------------------------------------------------------

# Markdown table separator row: |---|---|...
_TABLE_SEP_RE = re.compile(r"^\|[-| :]+\|$")

# A markdown table data row: starts and ends with |
_TABLE_ROW_RE = re.compile(r"^\|(.+)\|$")

# Changelog table header: | Date | Action | Files changed | Summary |
_CHANGELOG_HDR_RE = re.compile(
    r"^\|\s*Date\s*\|\s*Action\s*\|\s*Files\s+changed\s*\|\s*Summary\s*\|",
    re.IGNORECASE,
)

# Coordination log table header: | Date | Adjacent repo | Direction | Outcome |
_COORD_LOG_HDR_RE = re.compile(
    r"^\|\s*Date\s*\|\s*Adjacent\s+repo\s*\|\s*Direction\s*\|\s*Outcome\s*\|",
    re.IGNORECASE,
)

# #### Changelog heading (not inside an HTML comment)
_CHANGELOG_HEADING_RE = re.compile(r"^#{1,6}\s+Changelog\s*$", re.IGNORECASE)

# ## Cross-Orchestrator Coordination Log heading
_COORD_LOG_HEADING_RE = re.compile(
    r"^#{1,6}\s+Cross-Orchestrator\s+Coordination\s+Log\s*$", re.IGNORECASE
)

# CSV reference note (already migrated marker)
_CSV_REF_RE = re.compile(r"adjacent-repos-(changelog|coordination-log)\.csv")


# ---------------------------------------------------------------------------
# Public: init_csv_stubs
# ---------------------------------------------------------------------------

def init_csv_stubs(refs_dir: Path, *, mcp_needs: bool = False,
                   mcp_seed_rows: list[dict[str, str]] | None = None) -> list[str]:
    """Create CSV log stubs if they do not already exist: header row only, except a new MCP need register, which
    gets ``mcp_seed_rows``.

    Args:
        refs_dir: Absolute path to the ``references/`` directory inside the
                  agents output directory.
        mcp_needs: Also create the MCP need register (``mcp-needs.csv``). Only teams under
                   ``write_policy: "orchestrator-only"`` get it, so other teams stay unchanged.
        mcp_seed_rows: Rows written into a *newly created* register (``mcp_need.seed_rows``): the brief's
                   hints, unverified. An existing register is never touched.

    Returns:
        List of relative file names (within *refs_dir*) that were created.
        Empty if every file already existed.
    """
    created: list[str] = []
    refs_dir.mkdir(parents=True, exist_ok=True)
    for fname, headers in (
        (CHANGELOG_CSV, CHANGELOG_HEADERS),
        (COORD_LOG_CSV, COORD_LOG_HEADERS),
        (SECURITY_DECISIONS_CSV, SECURITY_DECISIONS_HEADERS),
        (AGENTTEAMS_REMEDIATION_CSV, AGENTTEAMS_REMEDIATION_HEADERS),
        (ESCALATION_LOG_CSV, ESCALATION_LOG_HEADERS),
        (CONFLICT_LOG_CSV, CONFLICT_LOG_HEADERS),
        *(((MCP_NEEDS_CSV, MCP_NEEDS_HEADERS),) if mcp_needs else ()),
    ):
        target = refs_dir / fname
        if not target.exists():
            seed = list(mcp_seed_rows or []) if fname == MCP_NEEDS_CSV else []
            atomic_rewrite_csv_rows(target, seed, headers)
            created.append(fname)
    return created


# ---------------------------------------------------------------------------
# Public: migrate_inline_logs
# ---------------------------------------------------------------------------

def migrate_inline_logs(
    adjacent_repos_md: Path,
    refs_dir: Path,
) -> MigrateResult:
    """Extract inline markdown log tables from ``adjacent-repos.md`` to CSV.

    Detects two kinds of inline log tables:

    1. ``#### Changelog`` tables (per-repo, 4-column: Date/Action/Files/Summary)
       These are matched wherever they appear outside HTML comment blocks.
       The repo name is inferred from the nearest preceding ``### <Name>`` heading.

    2. ``## Cross-Orchestrator Coordination Log`` table (4-column:
       Date/Adjacent repo/Direction/Outcome)

    Any data rows found are appended to the corresponding CSV file (creating it
    with headers first if absent).  The inline table in the markdown is then
    replaced with a brief CSV reference note.

    Args:
        adjacent_repos_md: Absolute path to the ``adjacent-repos.md`` file.
        refs_dir:          Absolute path to the ``references/`` directory.

    Returns:
        MigrateResult describing what was done.
    """
    result = MigrateResult()

    if not adjacent_repos_md.exists():
        result.skipped = True
        return result

    text = adjacent_repos_md.read_text(encoding="utf-8")
    lines = text.splitlines(keepends=True)

    # Ensure CSV stubs exist before we try to append
    refs_dir.mkdir(parents=True, exist_ok=True)
    _ensure_csv(refs_dir / CHANGELOG_CSV, CHANGELOG_HEADERS)
    _ensure_csv(refs_dir / COORD_LOG_CSV, COORD_LOG_HEADERS)

    new_lines, changelog_moved, coord_moved = _rewrite_inline_tables(
        lines, refs_dir
    )
    result.changelog_rows_moved = changelog_moved
    result.coord_log_rows_moved = coord_moved

    if changelog_moved > 0 or coord_moved > 0:
        try:
            adjacent_repos_md.write_text("".join(new_lines), encoding="utf-8")
            result.adjacent_repos_md_updated = True
        except OSError as exc:
            result.errors.append(f"Failed to rewrite {adjacent_repos_md}: {exc}")

    return result


# ---------------------------------------------------------------------------
# Internal: line-by-line rewriter
# ---------------------------------------------------------------------------

def _rewrite_inline_tables(
    lines: list[str],
    refs_dir: Path,
) -> tuple[list[str], int, int]:
    """Scan lines, extract table data, return rewritten lines + counts."""
    out: list[str] = []
    i = 0
    changelog_moved = 0
    coord_moved = 0

    # Track whether we're inside an HTML comment block
    in_html_comment = False
    # Track the most recent ### repo-name heading (for changelog CSV rows)
    current_repo_name = ""

    while i < len(lines):
        raw = lines[i]
        stripped = raw.rstrip("\n").rstrip("\r")

        # Track HTML comment blocks (<!-- ... -->)
        if "<!--" in stripped:
            in_html_comment = True
        if "-->" in stripped:
            in_html_comment = False
            out.append(raw)
            i += 1
            continue

        if in_html_comment:
            out.append(raw)
            i += 1
            continue

        # Track ### repo name headings for changelog attribution
        repo_heading_match = re.match(r"^###\s+(.+?)\s*$", stripped)
        if repo_heading_match:
            current_repo_name = repo_heading_match.group(1)
            out.append(raw)
            i += 1
            continue

        # Detect #### Changelog heading
        if _CHANGELOG_HEADING_RE.match(stripped):
            # Check if already migrated (CSV reference present in next few lines)
            lookahead = "".join(l.rstrip() for l in lines[i + 1 : i + 5])
            if _CSV_REF_RE.search(lookahead):
                # Already references CSV — pass through unchanged
                out.append(raw)
                i += 1
                continue

            # Look for the table starting on the next non-blank line
            j = i + 1
            while j < len(lines) and lines[j].strip() == "":
                j += 1

            if j < len(lines) and _CHANGELOG_HDR_RE.match(lines[j].rstrip()):
                # Found a changelog table: consume it, extract rows
                rows, j = _consume_table(lines, j)
                data_rows = _filter_data_rows(rows)
                if data_rows:
                    _append_csv_rows(
                        refs_dir / CHANGELOG_CSV,
                        CHANGELOG_HEADERS,
                        _tag_repo_rows(data_rows, current_repo_name),
                    )
                    changelog_moved += len(data_rows)
                # Emit the heading + replacement reference
                out.append(raw)
                out.append(
                    "\n"
                    "> Log entries are stored in "
                    f"[`{CHANGELOG_CSV}`]({CHANGELOG_CSV})."
                    " Append one row per update:"
                    " `date,repo_name,action,files_changed,summary`\n"
                )
                i = j
                continue
            else:
                out.append(raw)
                i += 1
                continue

        # Detect ## Cross-Orchestrator Coordination Log heading
        if _COORD_LOG_HEADING_RE.match(stripped):
            lookahead = "".join(l.rstrip() for l in lines[i + 1 : i + 8])
            if _CSV_REF_RE.search(lookahead):
                out.append(raw)
                i += 1
                continue

            # Scan forward for the table (may be separated by descriptive text)
            j = i + 1
            table_start = None
            # Search up to 6 lines ahead for the table header
            while j < len(lines) and j < i + 7:
                if _COORD_LOG_HDR_RE.match(lines[j].rstrip()):
                    table_start = j
                    break
                j += 1

            if table_start is not None:
                # Emit everything between heading and table as-is
                for k in range(i, table_start):
                    out.append(lines[k])
                rows, end = _consume_table(lines, table_start)
                data_rows = _filter_data_rows(rows)
                if data_rows:
                    _append_csv_rows(
                        refs_dir / COORD_LOG_CSV,
                        COORD_LOG_HEADERS,
                        data_rows,
                    )
                    coord_moved += len(data_rows)
                out.append(
                    f"Full log: [`{COORD_LOG_CSV}`]({COORD_LOG_CSV})."
                    " Append one row per coordination:"
                    " `date,adjacent_repo,direction,outcome`\n"
                )
                i = end
                continue
            else:
                out.append(raw)
                i += 1
                continue

        out.append(raw)
        i += 1

    return out, changelog_moved, coord_moved


# ---------------------------------------------------------------------------
# Table parsing helpers
# ---------------------------------------------------------------------------

def _consume_table(lines: list[str], start: int) -> tuple[list[list[str]], int]:
    """Read a markdown table starting at *start*, returning (rows, next_index).

    Rows are lists of cell strings (stripped, without leading/trailing ``|``).
    Includes the header row and separator row in the returned list.
    """
    rows: list[list[str]] = []
    i = start
    while i < len(lines):
        stripped = lines[i].rstrip("\n").rstrip("\r")
        if not _TABLE_ROW_RE.match(stripped):
            break
        cells = [c.strip() for c in stripped.strip("|").split("|")]
        rows.append(cells)
        i += 1
    return rows, i


def _filter_data_rows(rows: list[list[str]]) -> list[list[str]]:
    """Return only data rows (skip header row and separator row)."""
    data: list[list[str]] = []
    for row in rows:
        joined = "|".join(row)
        if _TABLE_SEP_RE.match(f"|{joined}|"):
            continue  # separator
        if all(c.lower() in ("date", "action", "files changed", "summary",
                              "adjacent repo", "direction", "outcome",
                              "repo_name", "files_changed") for c in row):
            continue  # header
        data.append(row)
    return data


def _tag_repo_rows(rows: list[list[str]], repo_name: str) -> list[list[str]]:
    """Insert repo_name as second column in changelog rows (date, repo, action, files, summary)."""
    tagged: list[list[str]] = []
    for row in rows:
        # row from markdown: [date, action, files_changed, summary]
        # CSV target: [date, repo_name, action, files_changed, summary]
        if len(row) >= 4:
            tagged.append([row[0], repo_name, row[1], row[2], row[3]])
        else:
            # Pad with empty strings to avoid index errors
            padded = (row + [""] * 4)[:4]
            tagged.append([padded[0], repo_name, padded[1], padded[2], padded[3]])
    return tagged


# ---------------------------------------------------------------------------
# CSV helpers
# ---------------------------------------------------------------------------

def _write_csv_header(path: Path, headers: list[str]) -> None:
    """Write a CSV file containing only the header row."""
    atomic_rewrite_csv_rows(path, [], headers)


def _ensure_csv(path: Path, headers: list[str]) -> None:
    """Create the CSV file with headers only if it does not already exist."""
    if not path.exists():
        _write_csv_header(path, headers)


def _append_csv_rows(path: Path, headers: list[str], rows: list[list[str]]) -> None:
    """Append data rows to a CSV file, creating it with headers first if absent.

    Rows that already exist in the file (exact match on all columns) are skipped
    to prevent duplicates when a pre-migration backup is restored and migration
    is re-run.

    2026-08-13: rewritten to build the full row set in memory and rewrite the file
    once via `atomic_rewrite_csv_rows` (verify-then-commit, preserves the file's
    existing line-ending convention) instead of a raw `"a"`-mode append -- the
    append form had no atomicity guard at all (a crash mid-append could leave a
    truncated final row).
    """
    _ensure_csv(path, headers)

    # Read existing rows for deduplication
    existing: set[tuple[str, ...]] = set()
    existing_ordered: list[tuple[str, ...]] = []
    with path.open("r", newline="", encoding="utf-8") as fh:
        reader = csv.reader(fh)
        next(reader, None)  # skip header
        for existing_row in reader:
            key = tuple(existing_row)
            existing.add(key)
            existing_ordered.append(key)

    for row in rows:
        # Pad/trim to match expected column count
        padded = (list(row) + [""] * len(headers))[: len(headers)]
        key = tuple(padded)
        if key not in existing:
            existing_ordered.append(key)
            existing.add(key)  # guard against duplicates within the same batch

    atomic_rewrite_csv_rows(
        path,
        [dict(zip(headers, row_tuple)) for row_tuple in existing_ordered],
        headers,
    )


# ---------------------------------------------------------------------------
# Public: migrate_remediation_log (6-column -> 8-column upgrade)
# ---------------------------------------------------------------------------

@dataclass
class RemediationMigrationResult:
    """Result of a :func:`migrate_remediation_log` run."""

    checked: list[str] = field(default_factory=list)
    upgraded: list[str] = field(default_factory=list)
    already_current: list[str] = field(default_factory=list)
    rows_migrated: int = 0
    dry_run: bool = False
    errors: list[str] = field(default_factory=list)

    @property
    def success(self) -> bool:
        """Return True when no validation or I/O errors occurred."""
        return not self.errors


def _discover_remediation_logs(project_root: Path) -> tuple[list[Path], list[str]]:
    """Locate repo-root and surface remediation log CSVs under *project_root* (refusing symlinks)."""
    found: list[Path] = []
    seen: set[Path] = set()
    errors: list[str] = []
    if project_root.is_symlink():
        return [], [f"refusing symlinked project root: {project_root}"]

    base_dirs = [project_root, *(project_root / rel for rel in _REMEDIATION_SURFACE_DIRS)]
    for base in base_dirs:
        if base.is_symlink():
            errors.append(f"refusing symlinked directory: {base}")
            continue
        refs_dir = base / "references"
        if refs_dir.is_symlink():
            errors.append(f"refusing symlinked references directory: {refs_dir}")
            continue
        csv_path = refs_dir / AGENTTEAMS_REMEDIATION_CSV
        if csv_path.is_symlink():
            errors.append(f"refusing symlinked remediation log: {csv_path}")
            continue
        if not csv_path.exists():
            continue
        if not csv_path.is_file():
            errors.append(f"remediation log is not a regular file: {csv_path}")
            continue
        resolved = csv_path.resolve()
        if resolved not in seen:
            seen.add(resolved)
            found.append(csv_path)
    return found, errors


def _parse_remediation_csv(path: Path) -> tuple[list[str], list[list[str]]]:
    """Read and strictly parse a remediation log CSV using Python's ``csv`` module."""
    raw = path.read_bytes()
    if b"\x00" in raw:
        raise ValueError(f"{path}: NUL byte detected in CSV")
    text = raw.decode("utf-8")
    rows = list(csv.reader(text.splitlines(keepends=True)))
    if not rows or not rows[0]:
        raise ValueError(f"{path}: empty remediation log (missing header)")
    return rows[0], rows[1:]


def migrate_remediation_log(project_root: Path, *, dry_run: bool = False) -> RemediationMigrationResult:
    """Upgrade legacy 6-column ``agentteams-remediation-log.csv`` files to the canonical 8-column schema.

    Scans repo-root ``references/agentteams-remediation-log.csv`` and existing per-surface
    ``<surface>/references/agentteams-remediation-log.csv`` files under *project_root*.
    Validates every discovered file before mutating disk so malformed rows or unknown
    headers fail closed with zero partial writes.
    """
    result = RemediationMigrationResult(dry_run=dry_run)
    logs, disc_errors = _discover_remediation_logs(project_root)
    if disc_errors:
        result.errors.extend(disc_errors)
        return result

    pending: list[tuple[Path, list[dict[str, str]]]] = []
    for path in logs:
        result.checked.append(str(path))
        try:
            header, data_rows = _parse_remediation_csv(path)
        except (OSError, UnicodeDecodeError, csv.Error, ValueError) as exc:
            result.errors.append(str(exc))
            continue

        if header == AGENTTEAMS_REMEDIATION_HEADERS:
            bad = [
                f"line {idx}: expected {len(AGENTTEAMS_REMEDIATION_HEADERS)} columns, got {len(row)}"
                for idx, row in enumerate(data_rows, start=2)
                if row and len(row) != len(AGENTTEAMS_REMEDIATION_HEADERS)
            ]
            if bad:
                result.errors.append(f"{path}: " + "; ".join(bad))
            else:
                result.already_current.append(str(path))
            continue

        if header == LEGACY_REMEDIATION_HEADERS:
            upgraded_rows: list[dict[str, str]] = []
            bad = []
            for idx, row in enumerate(data_rows, start=2):
                if not row:
                    continue
                if len(row) != len(LEGACY_REMEDIATION_HEADERS):
                    bad.append(
                        f"line {idx}: expected {len(LEGACY_REMEDIATION_HEADERS)} columns, got {len(row)}"
                    )
                else:
                    upgraded_rows.append(dict(zip(AGENTTEAMS_REMEDIATION_HEADERS, [*row, "", ""])))
            if bad:
                result.errors.append(f"{path}: " + "; ".join(bad))
            else:
                pending.append((path, upgraded_rows))
            continue

        result.errors.append(
            f"{path}: unrecognized header {header!r} (expected 6-column legacy or 8-column canonical header)"
        )

    if result.errors:
        return result

    for path, upgraded_rows in pending:
        if not dry_run:
            atomic_rewrite_csv_rows(path, upgraded_rows, AGENTTEAMS_REMEDIATION_HEADERS)
        result.upgraded.append(str(path))
        result.rows_migrated += len(upgraded_rows)
    return result


def run_migrate_remediation_log(args: argparse.Namespace) -> int:
    """CLI entrypoint for ``agentteams --migrate-remediation-log [--project DIR] [--dry-run] [--json]``."""
    import sys

    project_dir = Path(getattr(args, "project", None) or ".").resolve()
    dry_run = bool(getattr(args, "dry_run", False))
    as_json = bool(getattr(args, "json_output", False))
    res = migrate_remediation_log(project_dir, dry_run=dry_run)
    if as_json:
        print(json.dumps({
            "success": res.success,
            "dry_run": res.dry_run,
            "checked": res.checked,
            "upgraded": res.upgraded,
            "already_current": res.already_current,
            "rows_migrated": res.rows_migrated,
            "errors": res.errors,
        }, indent=2))
        return 0 if res.success else 1

    if not res.success:
        for err in res.errors:
            print(f"Error: {err}", file=sys.stderr)
        return 1
    if not res.checked:
        print(f"No {AGENTTEAMS_REMEDIATION_CSV} found under {project_dir}.")
        return 0
    verb = "Would upgrade" if dry_run else "Upgraded"
    for p in res.upgraded:
        print(f"  ✓  {verb} {p} to 8-column schema ({res.rows_migrated} row(s) across upgraded file(s))")
    for p in res.already_current:
        print(f"  ✓  Already 8-column: {p}")
    return 0
