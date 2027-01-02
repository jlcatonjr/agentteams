"""Tests for agentteams/liaison_logs.py"""

import csv
from pathlib import Path

import pytest

from agentteams.liaison_logs import (
    AGENTTEAMS_REMEDIATION_CSV,
    AGENTTEAMS_REMEDIATION_HEADERS,
    CHANGELOG_CSV,
    CHANGELOG_HEADERS,
    COORD_LOG_CSV,
    COORD_LOG_HEADERS,
    ESCALATION_LOG_CSV,
    CONFLICT_LOG_CSV,
    SECURITY_DECISIONS_CSV,
    SECURITY_DECISIONS_HEADERS,
    MigrateResult,
    init_csv_stubs,
    migrate_inline_logs,
)


# ---------------------------------------------------------------------------
# init_csv_stubs
# ---------------------------------------------------------------------------

def test_init_csv_stubs_creates_both_files(tmp_path):
    refs = tmp_path / "references"
    created = init_csv_stubs(refs)
    assert set(created) == {
        CHANGELOG_CSV,
        COORD_LOG_CSV,
        SECURITY_DECISIONS_CSV,
        AGENTTEAMS_REMEDIATION_CSV,
        ESCALATION_LOG_CSV,
        CONFLICT_LOG_CSV,
    }
    assert (refs / CONFLICT_LOG_CSV).exists()
    assert (refs / CHANGELOG_CSV).exists()
    assert (refs / COORD_LOG_CSV).exists()
    assert (refs / SECURITY_DECISIONS_CSV).exists()
    assert (refs / AGENTTEAMS_REMEDIATION_CSV).exists()
    assert (refs / ESCALATION_LOG_CSV).exists()


def test_init_csv_stubs_writes_correct_headers(tmp_path):
    refs = tmp_path / "references"
    init_csv_stubs(refs)

    with (refs / CHANGELOG_CSV).open(newline="", encoding="utf-8") as fh:
        row = next(csv.reader(fh))
    assert row == CHANGELOG_HEADERS

    with (refs / COORD_LOG_CSV).open(newline="", encoding="utf-8") as fh:
        row = next(csv.reader(fh))
    assert row == COORD_LOG_HEADERS

    with (refs / AGENTTEAMS_REMEDIATION_CSV).open(newline="", encoding="utf-8") as fh:
        row = next(csv.reader(fh))
    assert row == AGENTTEAMS_REMEDIATION_HEADERS

    with (refs / SECURITY_DECISIONS_CSV).open(newline="", encoding="utf-8") as fh:
        row = next(csv.reader(fh))
    assert row == SECURITY_DECISIONS_HEADERS


def test_init_csv_stubs_does_not_overwrite_existing(tmp_path):
    refs = tmp_path / "references"
    refs.mkdir()
    existing = refs / CHANGELOG_CSV
    existing.write_text("sentinel content\n", encoding="utf-8")

    created = init_csv_stubs(refs)
    # Coordination and security decision logs should be created
    assert CHANGELOG_CSV not in created
    assert COORD_LOG_CSV in created
    assert SECURITY_DECISIONS_CSV in created
    # Existing file must be untouched
    assert existing.read_text(encoding="utf-8") == "sentinel content\n"


def test_init_csv_stubs_idempotent(tmp_path):
    refs = tmp_path / "references"
    init_csv_stubs(refs)
    created_second = init_csv_stubs(refs)
    assert created_second == []


def test_init_csv_stubs_creates_refs_dir(tmp_path):
    refs = tmp_path / "does" / "not" / "exist"
    init_csv_stubs(refs)
    assert refs.exists()


# ---------------------------------------------------------------------------
# migrate_inline_logs — skipped cases
# ---------------------------------------------------------------------------

def test_migrate_skipped_when_md_absent(tmp_path):
    refs = tmp_path / "references"
    result = migrate_inline_logs(tmp_path / "adjacent-repos.md", refs)
    assert result.skipped is True
    assert result.rows_moved == 0


def test_migrate_no_op_when_no_tables(tmp_path):
    md = tmp_path / "adjacent-repos.md"
    md.write_text(
        "# Adjacent Repository Registry\n\n*No entries.*\n",
        encoding="utf-8",
    )
    refs = tmp_path / "references"
    result = migrate_inline_logs(md, refs)
    assert result.rows_moved == 0
    assert result.adjacent_repos_md_updated is False


# ---------------------------------------------------------------------------
# migrate_inline_logs — coordination log
# ---------------------------------------------------------------------------

def _make_coord_log_md(rows: list[str]) -> str:
    table_rows = "\n".join(rows)
    return (
        "# Adjacent Repository Registry\n\n"
        "## Cross-Orchestrator Coordination Log\n\n"
        "Full log stored here.\n\n"
        "| Date | Adjacent repo | Direction | Outcome |\n"
        "|------|--------------|-----------|--------|\n"
        f"{table_rows}\n"
    )


def test_migrate_extracts_coord_log_rows(tmp_path):
    md = tmp_path / "adjacent-repos.md"
    md.write_text(
        _make_coord_log_md(
            ["| 2025-01-10 | my-other-repo | outbound | ACCEPT |",
             "| 2025-02-20 | third-repo | inbound | REJECT |"]
        ),
        encoding="utf-8",
    )
    refs = tmp_path / "references"
    result = migrate_inline_logs(md, refs)
    assert result.coord_log_rows_moved == 2
    assert result.adjacent_repos_md_updated is True

    with (refs / COORD_LOG_CSV).open(newline="", encoding="utf-8") as fh:
        rows = list(csv.reader(fh))
    assert rows[0] == COORD_LOG_HEADERS
    assert rows[1] == ["2025-01-10", "my-other-repo", "outbound", "ACCEPT", ""]
    assert rows[2] == ["2025-02-20", "third-repo", "inbound", "REJECT", ""]


def test_migrate_coord_log_removes_table_from_md(tmp_path):
    md = tmp_path / "adjacent-repos.md"
    md.write_text(
        _make_coord_log_md(["| 2025-03-01 | repo-x | outbound | ACCEPT |"]),
        encoding="utf-8",
    )
    refs = tmp_path / "references"
    migrate_inline_logs(md, refs)
    updated = md.read_text(encoding="utf-8")
    # Inline table row should be gone
    assert "| 2025-03-01 |" not in updated
    # CSV reference should be present
    assert COORD_LOG_CSV in updated


def test_migrate_coord_log_skips_empty_table(tmp_path):
    md = tmp_path / "adjacent-repos.md"
    md.write_text(
        _make_coord_log_md([]),  # empty table — header + separator only
        encoding="utf-8",
    )
    refs = tmp_path / "references"
    result = migrate_inline_logs(md, refs)
    assert result.coord_log_rows_moved == 0
    assert result.adjacent_repos_md_updated is False


# ---------------------------------------------------------------------------
# migrate_inline_logs — per-repo changelog
# ---------------------------------------------------------------------------

def _make_changelog_md(repo_name: str, rows: list[str]) -> str:
    table_rows = "\n".join(rows)
    return (
        "# Adjacent Repository Registry\n\n"
        "## Active Entries\n\n"
        f"### {repo_name}\n\n"
        "| Field | Value |\n"
        "|-------|-------|\n"
        "| **Local path** | `/path/to/repo` |\n\n"
        "#### Changelog\n\n"
        "| Date | Action | Files changed | Summary |\n"
        "|------|--------|---------------|---------|\n"
        f"{table_rows}\n"
    )


def test_migrate_extracts_changelog_rows(tmp_path):
    md = tmp_path / "adjacent-repos.md"
    md.write_text(
        _make_changelog_md(
            "MyOtherRepo",
            ["| 2025-04-01 | Updated rules | orchestrator.agent.md | New protocol added |"],
        ),
        encoding="utf-8",
    )
    refs = tmp_path / "references"
    result = migrate_inline_logs(md, refs)
    assert result.changelog_rows_moved == 1
    assert result.adjacent_repos_md_updated is True

    with (refs / CHANGELOG_CSV).open(newline="", encoding="utf-8") as fh:
        rows = list(csv.reader(fh))
    assert rows[0] == CHANGELOG_HEADERS
    assert rows[1][0] == "2025-04-01"
    assert rows[1][1] == "MyOtherRepo"
    assert rows[1][2] == "Updated rules"
    assert rows[1][3] == "orchestrator.agent.md"
    assert rows[1][4] == "New protocol added"


def test_migrate_changelog_removes_table_from_md(tmp_path):
    md = tmp_path / "adjacent-repos.md"
    md.write_text(
        _make_changelog_md(
            "Repo1",
            ["| 2025-05-01 | Added agent | new.agent.md | Initial entry |"],
        ),
        encoding="utf-8",
    )
    refs = tmp_path / "references"
    migrate_inline_logs(md, refs)
    updated = md.read_text(encoding="utf-8")
    assert "| 2025-05-01 |" not in updated
    assert CHANGELOG_CSV in updated


def test_migrate_changelog_inside_html_comment_not_extracted(tmp_path):
    """Tables inside HTML comment blocks (template guides) must not be extracted."""
    md = tmp_path / "adjacent-repos.md"
    md.write_text(
        "# Registry\n\n"
        "<!-- Guide:\n"
        "#### Changelog\n\n"
        "| Date | Action | Files changed | Summary |\n"
        "|------|--------|---------------|---------|\n"
        "| 2025-01-01 | example | file.md | example row |\n"
        "-->\n\n"
        "*No entries.*\n",
        encoding="utf-8",
    )
    refs = tmp_path / "references"
    result = migrate_inline_logs(md, refs)
    assert result.rows_moved == 0


# ---------------------------------------------------------------------------
# migrate_inline_logs — idempotency
# ---------------------------------------------------------------------------

def test_migrate_already_referencing_csv_not_doubled(tmp_path):
    """Running migrate twice must not duplicate CSV rows."""
    md = tmp_path / "adjacent-repos.md"
    md.write_text(
        _make_coord_log_md(["| 2025-06-01 | repo-y | outbound | ACCEPT |"]),
        encoding="utf-8",
    )
    refs = tmp_path / "references"
    result1 = migrate_inline_logs(md, refs)
    assert result1.coord_log_rows_moved == 1

    # Second run — md now references CSV; table is gone
    result2 = migrate_inline_logs(md, refs)
    assert result2.coord_log_rows_moved == 0

    with (refs / COORD_LOG_CSV).open(newline="", encoding="utf-8") as fh:
        rows = list(csv.reader(fh))
    # header + exactly one data row
    assert len(rows) == 2


# ---------------------------------------------------------------------------
# MigrateResult
# ---------------------------------------------------------------------------

def test_migrate_result_rows_moved_sum():
    r = MigrateResult(changelog_rows_moved=3, coord_log_rows_moved=2)
    assert r.rows_moved == 5


def test_migrate_result_success_no_errors():
    r = MigrateResult()
    assert r.success is True


def test_migrate_result_failure_with_errors():
    r = MigrateResult(errors=["something went wrong"])
    assert r.success is False


# ---------------------------------------------------------------------------
# _append_csv_rows — deduplication
# ---------------------------------------------------------------------------

from agentteams.liaison_logs import _append_csv_rows, CHANGELOG_HEADERS


def test_append_csv_rows_dedup_skips_exact_duplicate(tmp_path):
    """Appending the same row twice results in only one data row."""
    csv_path = tmp_path / "test.csv"
    row = ["2026-01-01", "myrepo", "init", "f.md", "setup"]
    _append_csv_rows(csv_path, CHANGELOG_HEADERS, [row])
    _append_csv_rows(csv_path, CHANGELOG_HEADERS, [row])

    import csv as csv_mod
    with csv_path.open(newline="", encoding="utf-8") as fh:
        rows = list(csv_mod.reader(fh))
    # 1 header + 1 data row
    assert len(rows) == 2, f"Expected 1 data row, got {len(rows) - 1}: {rows}"


def test_append_csv_rows_dedup_allows_distinct_rows(tmp_path):
    """Distinct rows are all written."""
    csv_path = tmp_path / "test.csv"
    row_a = ["2026-01-01", "repoA", "init", "f.md", "setup"]
    row_b = ["2026-01-02", "repoB", "update", "g.md", "change"]
    _append_csv_rows(csv_path, CHANGELOG_HEADERS, [row_a])
    _append_csv_rows(csv_path, CHANGELOG_HEADERS, [row_b])

    import csv as csv_mod
    with csv_path.open(newline="", encoding="utf-8") as fh:
        rows = list(csv_mod.reader(fh))
    assert len(rows) == 3  # header + 2 data


def test_append_csv_rows_dedup_within_single_batch(tmp_path):
    """Duplicate rows within a single batch call are also deduplicated."""
    csv_path = tmp_path / "test.csv"
    row = ["2026-01-01", "myrepo", "init", "f.md", "setup"]
    _append_csv_rows(csv_path, CHANGELOG_HEADERS, [row, row, row])

    import csv as csv_mod
    with csv_path.open(newline="", encoding="utf-8") as fh:
        rows = list(csv_mod.reader(fh))
    assert len(rows) == 2  # header + 1


def test_migrate_inline_logs_dedup_on_rerun(tmp_path):
    """migrate_inline_logs called twice on restored inline tables does not duplicate CSV rows."""
    refs = tmp_path / "references"
    refs.mkdir()
    md_content = """\
# Registry

### myrepo

| Field | Value |
|-------|-------|
| **Local path** | `/path/to/myrepo` |

#### Changelog

| Date | Action | Files changed | Summary |
|------|--------|---------------|---------|
| 2026-01-01 | init | f.md | setup |

"""
    md_file = refs / "adjacent-repos.md"
    md_file.write_text(md_content, encoding="utf-8")

    from agentteams.liaison_logs import migrate_inline_logs
    # First migration
    r1 = migrate_inline_logs(md_file, refs)
    assert r1.changelog_rows_moved == 1

    # Simulate: restore pre-migration backup (write inline tables back)
    md_file.write_text(md_content, encoding="utf-8")

    # Second migration
    r2 = migrate_inline_logs(md_file, refs)
    assert r2.changelog_rows_moved == 1  # row detected and "moved" but not duplicated

    import csv as csv_mod
    with (refs / "adjacent-repos-changelog.csv").open(newline="", encoding="utf-8") as fh:
        rows = list(csv_mod.reader(fh))
    assert len(rows) == 2, f"Expected 1 data row, got {len(rows) - 1}"


# ---------------------------------------------------------------------------
# Template-vs-stub parity & --migrate-remediation-log (R3 §3.2)
# ---------------------------------------------------------------------------

def test_remediation_log_headers_match_templates_and_stubs(tmp_path):
    """Retrospective reference doc, repo-liaison Protocol 5, and init_csv_stubs share the exact 8-col tuple."""
    import re
    repo = Path(__file__).resolve().parents[1]
    retro_tpl = (
        repo / "agentteams" / "templates" / "universal" / "retrospective-remediation.reference.template.md"
    ).read_text(encoding="utf-8")
    schema_section = retro_tpl.split("## CSV Schema", 1)[1].split("## Status Lifecycle", 1)[0]
    retro_cols = re.findall(r"^\|\s*`([a-z_]+)`\s*\|", schema_section, re.MULTILINE)
    assert retro_cols == AGENTTEAMS_REMEDIATION_HEADERS

    liaison_tpl = (
        repo / "agentteams" / "templates" / "universal" / "repo-liaison.template.md"
    ).read_text(encoding="utf-8")
    m = re.search(r"local append:\s*`([a-z_,]+)`", liaison_tpl)
    assert m is not None
    assert m.group(1).split(",") == AGENTTEAMS_REMEDIATION_HEADERS

    refs = tmp_path / "references"
    init_csv_stubs(refs)
    with (refs / AGENTTEAMS_REMEDIATION_CSV).open(newline="", encoding="utf-8") as fh:
        stub_header = next(csv.reader(fh))
    assert stub_header == AGENTTEAMS_REMEDIATION_HEADERS


def test_migrate_remediation_log_upgrades_6_to_8_preserving_quotes_and_multiline(tmp_path):
    import build_team
    from agentteams.liaison_logs import LEGACY_REMEDIATION_HEADERS

    root_csv = tmp_path / "references" / AGENTTEAMS_REMEDIATION_CSV
    surf_csv = tmp_path / ".github" / "agents" / "references" / AGENTTEAMS_REMEDIATION_CSV
    root_csv.parent.mkdir(parents=True)
    surf_csv.parent.mkdir(parents=True)

    rows_in = [
        LEGACY_REMEDIATION_HEADERS,
        ["2026-07-01", "repo-a", "agentteams-remediation", "Comma, inside summary", "a.py; b.py", "open"],
        ["2026-07-02", "repo-b", "agentteams-remediation", "Line 1\nLine 2", "c.py", "triaged"],
    ]
    for p in (root_csv, surf_csv):
        with p.open("w", newline="", encoding="utf-8") as fh:
            csv.writer(fh, lineterminator="\n").writerows(rows_in)

    # Dry-run previews without mutating disk
    rc_dry = build_team.main(["--migrate-remediation-log", "--project", str(tmp_path), "--dry-run"])
    assert rc_dry == 0
    with root_csv.open(newline="", encoding="utf-8") as fh:
        assert next(csv.reader(fh)) == LEGACY_REMEDIATION_HEADERS

    # Apply upgrades both files
    rc = build_team.main(["--migrate-remediation-log", "--project", str(tmp_path)])
    assert rc == 0
    for p in (root_csv, surf_csv):
        with p.open(newline="", encoding="utf-8") as fh:
            parsed = list(csv.reader(fh))
        assert parsed[0] == AGENTTEAMS_REMEDIATION_HEADERS
        assert parsed[1] == [
            "2026-07-01", "repo-a", "agentteams-remediation", "Comma, inside summary", "a.py; b.py", "open", "", ""
        ]
        assert parsed[2] == [
            "2026-07-02", "repo-b", "agentteams-remediation", "Line 1\nLine 2", "c.py", "triaged", "", ""
        ]

    # Idempotent re-run on already-8-column CSVs
    before_bytes = root_csv.read_bytes()
    assert build_team.main(["--migrate-remediation-log", "--project", str(tmp_path)]) == 0
    assert root_csv.read_bytes() == before_bytes


@pytest.mark.parametrize(
    "bad_text",
    [
        "date,source_repo,category,summary,proposed_touch_points,status\n2026-07-01,repo-a,bad\n",
        "col1,col2,col3\n1,2,3\n",
        "",
    ],
)
def test_migrate_remediation_log_fails_closed_without_mutation(tmp_path, bad_text):
    import build_team

    csv_path = tmp_path / "references" / AGENTTEAMS_REMEDIATION_CSV
    csv_path.parent.mkdir(parents=True)
    csv_path.write_text(bad_text, encoding="utf-8")

    rc = build_team.main(["--migrate-remediation-log", "--project", str(tmp_path)])
    assert rc == 1
    assert csv_path.read_text(encoding="utf-8") == bad_text


def test_migrate_remediation_log_refuses_symlink(tmp_path):
    import build_team

    real_file = tmp_path / "real.csv"
    real_file.write_text(
        "date,source_repo,category,summary,proposed_touch_points,status\n", encoding="utf-8"
    )
    refs = tmp_path / "references"
    refs.mkdir()
    (refs / AGENTTEAMS_REMEDIATION_CSV).symlink_to(real_file)

    assert build_team.main(["--migrate-remediation-log", "--project", str(tmp_path)]) == 1
    assert real_file.read_text(encoding="utf-8").startswith("date,source_repo,category,")
