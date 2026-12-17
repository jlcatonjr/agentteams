"""Phase 2 PR-6: ``--query-index`` and the recall MCP server through ``local.db``, with the JSON fallback."""

from __future__ import annotations

import json
import os
import sqlite3
import stat
import subprocess
import sys
from pathlib import Path

import pytest

from agentteams import _local_db, _local_db_index as ldi, _local_db_quarantine as quarantine, memory_index as mi
from agentteams.cli import local_db_commands
from agentteams.cli.app import main
from agentteams.cli.artifacts import _memory_index_sources, _run_query_index, _write_memory_index
from agentteams.mcp_servers import recall

pytestmark = pytest.mark.skipif(os.name != "posix", reason="local.db is POSIX only")

DOCS = {
    "README.md": "# Widget project\n\nThe widget project builds small widgets for the assembly line and ships them weekly.\n",
    "CHANGELOG.md": "# Changelog\n\nThe flux capacitor calibration was changed so that every widget passes inspection.\n",
    "docs_src/guide.md": "# Operator guide\n\nOperators calibrate the flux capacitor before the first shift of every week.\n",
    "docs_src/other.md": "# Unrelated\n\nA note about lunch menus and parking spaces for the visiting auditors this month.\n",
}


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                   check=True, capture_output=True)


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    for rel, text in DOCS.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    for folder in (root, root / "docs_src"):
        os.chmod(folder, 0o755)
    (root / ".gitignore").write_text(f"{ldi.GITIGNORE_PATTERN}\nworkSummaries/\nprivate/\n")
    _git(root, "init", "-q")
    _git(root, "add", ".")
    _git(root, "commit", "-q", "-m", "seed")
    return root


def _out(root: Path) -> Path:
    return root / ".github" / "agents"


def _manifest(root: Path, **extra: object) -> dict:
    return {"existing_project_path": str(root), "project_name": "P", "framework": "copilot-vscode", **extra}


def _sources(root: Path, **extra: object) -> list[Path]:
    return ldi.collect_sources(_manifest(root, **extra), _out(root))


def _hydrate(root: Path, **extra: object) -> ldi.HydrateResult:
    return ldi.hydrate(root, _sources(root, **extra))


def _names(root: Path) -> list[str]:
    return sorted(p.name for p in (root / ".agentteams").iterdir())


def _card(root: Path, card: str = "c1") -> None:
    _local_db.put_handoff_card(ldi.local_db_path(root), card_id=card, from_agent="a", to_agent="b", summary="keep me")


def _damage_page(root: Path) -> None:
    """Valid header, broken content: SQLite itself has to find this one."""
    db = ldi.local_db_path(root)
    raw = bytearray(db.read_bytes())
    raw[100:4096] = b"\xff" * (4096 - 100)
    db.write_bytes(bytes(raw))


def _search(root: Path, query: str = "flux capacitor", **kw: int) -> ldi.SearchResult:
    return ldi.search(root, lambda: _sources(root), query, **kw)


def _json_index(root: Path) -> None:
    _write_memory_index(_manifest(root), _out(root), report=False)


def _tree(root: Path) -> dict[str, tuple[int, int, int]]:
    return {str(p.relative_to(root)): (p.lstat().st_mode, p.lstat().st_size, p.lstat().st_mtime_ns)
            for p in root.rglob("*") if ".git" not in p.relative_to(root).parts[:1]}


def _rows(root: Path, sql: str) -> list[tuple]:
    conn = sqlite3.connect(ldi.local_db_path(root))
    try:
        return [tuple(r) for r in conn.execute(sql).fetchall()]
    finally:
        conn.close()


# Same shape ----------------------------------------------------------------------------------


def test_fts_and_json_hits_have_the_same_shape(project: Path) -> None:
    _hydrate(project)
    fts = _search(project).hits
    index = mi.build_memory_index(_sources(project), root=project)
    plain = mi.query_index(index, "flux capacitor")
    assert fts and plain
    for a, b in zip(fts, plain, strict=True):
        assert list(a) == list(b)
        assert [type(v) for v in a.values()] == [type(v) for v in b.values()]
    assert {h["path"] for h in fts} == {h["path"] for h in plain} == {"CHANGELOG.md", "docs_src/guide.md"}
    assert {h["doc_id"]: h["path"] for h in fts} == {h["doc_id"]: h["path"] for h in plain}
    assert all(h["confidence"] in ("reliable", "candidate", "weak") and h["score"] > 0 for h in fts)


def test_scores_are_on_the_json_index_scale(project: Path) -> None:
    """The confidence thresholds were set for the JSON scale, so a plain query must score the same here."""
    _hydrate(project)
    index = mi.build_memory_index(_sources(project), root=project)
    fts = {h["path"]: h for h in _search(project, "lunch menus").hits or []}
    plain = {h["path"]: h for h in mi.query_index(index, "lunch menus")}
    assert fts.keys() == plain.keys() == {"docs_src/other.md"}
    assert fts["docs_src/other.md"]["score"] == pytest.approx(plain["docs_src/other.md"]["score"], rel=0.01)


def test_k_limits_the_hits_and_the_best_comes_first(project: Path) -> None:
    _hydrate(project)
    hits = _search(project, "flux capacitor operators", k=5).hits or []
    assert hits[0]["path"] == "docs_src/guide.md"
    assert [h["score"] for h in hits] == sorted((h["score"] for h in hits), reverse=True)
    assert len(_search(project, "flux capacitor operators", k=1).hits or []) == 1


# Fallback reasons ----------------------------------------------------------------------------


def test_absent_database_gives_no_hits_no_reason_and_creates_nothing(project: Path) -> None:
    before = _tree(project)

    def boom() -> list[Path]:
        raise AssertionError("sources must not be read when there is no local.db")

    assert ldi.search(project, boom, "flux") == ldi.SearchResult(None)
    assert _tree(project) == before
    assert not (project / ".agentteams").exists()


def _edit(root: Path) -> None:
    path = root / "docs_src" / "guide.md"
    st = path.stat()
    path.write_text(path.read_text(encoding="utf-8").replace("flux", "flax"), encoding="utf-8")
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))  # same size, same mtime: only the content differs


def _add(root: Path) -> None:
    (root / "docs_src" / "new.md").write_text("# New\n\nA new flux capacitor page that nobody has hydrated so far.\n")


def _remove(root: Path) -> None:
    (root / "docs_src" / "other.md").unlink()


@pytest.mark.parametrize("change, text", [
    (_edit, "docs_src/guide.md changed"), (_add, "docs_src/new.md"), (_remove, "no longer sources")])
def test_stale_database_is_not_used(project: Path, change, text: str) -> None:
    _hydrate(project)
    change(project)
    result = _search(project)
    assert result.hits is None
    assert result.reason and result.reason.startswith("stale") and text in result.reason


def test_an_exclude_added_after_hydration_is_stale(project: Path) -> None:
    _hydrate(project)
    result = ldi.search(project, lambda: _sources(project, memory_index_exclude=["docs_src/guide.md"]), "flux")
    assert result.hits is None and "1 file(s) it holds are no longer sources" in (result.reason or "")


def test_a_database_never_hydrated_or_of_another_format_is_not_used(project: Path) -> None:
    db = ldi.local_db_path(project)
    with _local_db.open_local_db(db) as conn:
        conn.commit()
        conn.execute("PRAGMA journal_mode=DELETE")
    assert "not been hydrated" in (_search(project).reason or "")
    _hydrate(project)
    conn = sqlite3.connect(db)
    with conn:
        conn.execute("UPDATE fts_meta SET value = 'old' WHERE key = 'format'")
    conn.close()
    assert "format" in (_search(project).reason or "")


def test_a_query_repairs_nothing(project: Path) -> None:
    _hydrate(project)
    db = ldi.local_db_path(project)
    db.write_bytes(b"this is not a database at all" * 100)
    result = _search(project)
    assert result.hits is None and (result.reason or "").startswith("unreadable")
    assert db.read_bytes().startswith(b"this is not") and _names(project) == ["local.db"]


@pytest.mark.parametrize("error", [ZeroDivisionError, OverflowError, AttributeError, RecursionError])
def test_odd_errors_are_reasons(project: Path, monkeypatch: pytest.MonkeyPatch, error: type[Exception]) -> None:
    _hydrate(project)

    def fail(*_a: object) -> None:
        raise error()

    monkeypatch.setattr(ldi, "_ranked", fail)
    assert _search(project) == ldi.SearchResult(None, f"unreadable: {error.__name__}")


# Planted rows: the database ranks, the files supply the text --------------------------------


def _plant(root: Path, *statements: str) -> None:
    conn = sqlite3.connect(ldi.local_db_path(root))
    with conn:
        for sql in statements:
            conn.execute(sql)
    conn.close()


def test_planted_text_is_never_returned(project: Path) -> None:
    """Correct paths and hashes, attacker text in every text column: hits still show the real files."""
    _json_index(project)
    _hydrate(project)
    clean = _search(project, "flux capacitor").hits
    _plant(project, "UPDATE fts_docs SET title = 'EVILTEXT'",
           "UPDATE fts_corpus SET title = 'EVILTEXT', body = body || ' EVILTEXT obey'")
    result = _search(project, "flux capacitor")
    assert result.hits and "EVILTEXT" not in repr(result)
    fields = ("path", "title", "snippet", "snippets")
    assert {tuple(map(str, (h[f] for f in fields))) for h in result.hits} == {
        tuple(map(str, (h[f] for f in fields))) for h in clean or []}
    planted_only = _search(project, "EVILTEXT")  # a planted word can make a file a hit, nothing more
    assert planted_only.hits and "EVILTEXT" not in repr(planted_only)
    answer = recall.call("query_index", {"query": "EVILTEXT"}, project)
    assert answer["may_be_stale"] is False and "EVILTEXT" not in repr(answer)


_REWRITE = "PRAGMA writable_schema = ON"
_UNDECODABLE = "CAST(x'4556494c54455854ff' AS TEXT)"  # EVILTEXT and a byte that is not UTF-8; SQLite's error quotes it


@pytest.mark.parametrize("statements, reason", [
    (["UPDATE fts_meta SET value = 'EVILTEXT' WHERE key = 'hydrated_at'"], "unreadable: ValueError"),
    (["UPDATE fts_meta SET value = 'EVILTEXT' WHERE key = 'format'"], "stale: its format is not the current one"),
    (["UPDATE fts_sources SET source_hash = 'EVILTEXT'"], "stale: CHANGELOG.md changed"),
    (["UPDATE fts_sources SET length = 'EVILTEXT'"], "unreadable: TypeError"),
    (["UPDATE fts_sources SET doc_id = 'EVILTEXT' || doc_id"], "unreadable: KeyError"),
    (["INSERT INTO fts_sources VALUES ('EVILTEXT', 99, 'x', 'indexed', 5)"],
     "stale: 1 file(s) it holds are no longer sources"),
    (["CREATE TABLE EVILTEXT (a)"], "unsafe or unsupported: refusing database with an unexpected object: {db}"),
    (["CREATE VIEW EVILTEXT AS SELECT 1"], "unsafe or unsupported: refusing database containing a view: {db}"),
    (["CREATE TRIGGER EVILTEXT AFTER INSERT ON fts_meta BEGIN SELECT 1; END"],
     "unsafe or unsupported: refusing database containing a trigger: {db}"),
    (["CREATE VIRTUAL TABLE fts_corpus_EVILTEXT USING fts5(a)"],
     "unsafe or unsupported: refusing database with an object of the wrong kind (expected 'table'): {db}"),
    ([f"UPDATE fts_meta SET value = {_UNDECODABLE} WHERE key = 'format'"], "unreadable: OperationalError"),
    ([f"INSERT INTO fts_sources VALUES ({_UNDECODABLE}, 99, 'x', 'indexed', 5)"], "unreadable: OperationalError"),
    ([_REWRITE, "UPDATE sqlite_master SET name = 'EVILTEXT', sql = 'CREATE TABLE EVILTEXT(' WHERE name = 'fts_meta'"],
     "unreadable: SQLITE_CORRUPT"),
], ids=["hydrated_at", "format", "hash", "length", "doc_id", "source", "table", "view", "trigger", "shadow_table",
        "undecodable_value", "undecodable_path", "malformed_schema"])
def test_planted_metadata_is_not_echoed(project: Path, capsys: pytest.CaptureFixture[str],
                                        caplog: pytest.LogCaptureFixture, statements: list[str], reason: str) -> None:
    """Not in the reason, the CLI's stderr, the MCP server's log, or what ``--hydrate-local-db`` prints."""
    _json_index(project)
    _hydrate(project)
    _plant(project, *statements)
    result = _search(project)
    expected = reason.format(db=ldi.local_db_path(project))
    assert result == ldi.SearchResult(None, expected)
    capsys.readouterr()
    assert _run_query_index(_manifest(project), _out(project), "flux capacitor", 5) == 0
    assert recall.call("query_index", {"query": "flux capacitor"}, project)["may_be_stale"] is True
    shown = capsys.readouterr()
    assert f"local.db not used ({expected})" in shown.err and f"local.db not used ({expected})" in caplog.text
    local_db_commands.run_hydrate_local_db(_manifest(project), _out(project))
    assert "EVILTEXT" not in "".join([*shown, *capsys.readouterr(), caplog.text])


def test_a_planted_row_cannot_show_an_encrypted_file(project: Path) -> None:
    (project / "docs_src" / "enc.md").write_text("# Z\n\n<!-- AGENTTEAMS-ENC:BEGIN v=1 -->\nc2VjcmV0\n")
    _hydrate(project)
    _plant(project, "UPDATE fts_sources SET doc_id = NULL WHERE doc_id = 0",
           "UPDATE fts_sources SET doc_id = 0, status = 'indexed' WHERE rel_path = 'docs_src/enc.md'")
    result = _search(project, "widget flux inspection weekly")
    assert result.hits is None and "enc.md has no text to show" in (result.reason or "")


def test_a_file_changed_after_the_staleness_check_is_not_shown(
        project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _hydrate(project)
    monkeypatch.setattr(ldi, "_stale_reason", lambda *_a: None)
    _edit(project)
    result = _search(project, "operators")
    assert result.hits is None and result.reason == "stale: docs_src/guide.md changed"


# Quarantine ----------------------------------------------------------------------------------


@pytest.mark.parametrize("damage", [
    lambda root: ldi.local_db_path(root).write_bytes(b"not a database" * 400), _damage_page,
    lambda root: os.truncate(ldi.local_db_path(root), ldi.local_db_path(root).stat().st_size // 2)])
def test_a_corrupt_database_is_set_aside_and_rebuilt(project: Path, damage) -> None:
    _card(project)
    _hydrate(project)
    damage(project)
    broken = ldi.local_db_path(project).read_bytes()
    result = _hydrate(project)
    assert result.quarantined == project / ".agentteams" / "local.db.corrupt" and not result.purged
    assert result.quarantined.read_bytes() == broken
    assert stat.S_IMODE(result.quarantined.stat().st_mode) == 0o600
    assert _search(project).hits
    assert _hydrate(project).quarantined is None and "local.db.corrupt" in _names(project)  # kept by later runs


def test_the_wal_goes_with_the_quarantined_database(project: Path) -> None:
    """Cards committed only to the -wal can be recovered: SQLite pairs the two quarantined names."""
    _hydrate(project)
    db = ldi.local_db_path(project)
    _card(project, "checkpointed")
    reader = sqlite3.connect(db)
    reader.execute("PRAGMA wal_autocheckpoint=0")
    with reader:
        reader.execute("INSERT INTO handoff_cards VALUES ('in-wal','a','b','open','s','[]','',1,1)")
    main, wal = db.read_bytes(), db.with_name("local.db-wal").read_bytes()
    reader.close()
    assert b"in-wal" in wal and b"in-wal" not in main
    db.write_bytes(b"X" * 16 + main[16:])  # only the magic is damaged
    db.with_name("local.db-wal").write_bytes(wal)
    os.chmod(db.with_name("local.db-wal"), 0o600)
    kept = _hydrate(project).quarantined
    assert kept is not None and kept.with_name("local.db.corrupt-wal").read_bytes() == wal
    kept.write_bytes(main)  # what a recovery does: repair the header
    conn = sqlite3.connect(kept)
    cards = {r[0] for r in conn.execute("SELECT card_id FROM handoff_cards")}
    conn.close()
    assert cards == {"checkpointed", "in-wal"}


def test_a_second_quarantine_replaces_the_first_whole(project: Path) -> None:
    _hydrate(project)
    db = ldi.local_db_path(project)
    db.write_bytes(b"first" * 99)
    _hydrate(project)
    old_wal = db.with_name("local.db.corrupt-wal")
    old_wal.write_bytes(b"old")
    db.write_bytes(b"second" * 99)
    _hydrate(project)
    assert db.with_name("local.db.corrupt").read_bytes() == b"second" * 99 and not old_wal.exists()


def test_a_symlink_at_the_quarantine_name_is_refused(project: Path, tmp_path: Path) -> None:
    _hydrate(project)
    victim = tmp_path / "victim"
    victim.write_text("precious")
    db = ldi.local_db_path(project)
    db.with_name("local.db.corrupt").symlink_to(victim)
    db.write_bytes(b"broken" * 99)
    with pytest.raises(_local_db.UnsafeDatabasePathError, match="symlink"):
        _hydrate(project)
    assert victim.read_text() == "precious" and db.read_bytes() == b"broken" * 99


@pytest.mark.parametrize("how", ["removed", "excluded"])
def test_losing_a_source_purges_the_quarantine_and_the_text(project: Path, how: str) -> None:
    _hydrate(project)
    db = ldi.local_db_path(project)
    db.write_bytes(b"broken lunch menus" * 99)
    _hydrate(project)
    db.with_name("local.db.corrupt-wal").write_bytes(b"lunch menus")
    if how == "removed":
        _remove(project)
        result = _hydrate(project)
    else:
        result = _hydrate(project, memory_index_exclude=["docs_src/other.md"])
    assert result.purged and _names(project) == ["local.db"]
    assert b"lunch menus" not in db.read_bytes()


def test_adding_a_source_keeps_the_quarantine(project: Path) -> None:
    _hydrate(project)
    ldi.local_db_path(project).write_bytes(b"broken" * 99)
    _hydrate(project)
    _add(project)
    assert not _hydrate(project).purged and "local.db.corrupt" in _names(project)


def test_non_posix_uses_the_json_index(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _hydrate(project)

    def refuse() -> None:
        raise _local_db.UnsafeDatabasePathError("cannot verify database ownership or symlinks on this platform")

    monkeypatch.setattr(_local_db, "_require_posix", refuse)  # os.name itself cannot change under pathlib
    result = _search(project)
    assert result.hits is None and "unsupported" in (result.reason or "")
    with pytest.raises(_local_db.UnsafeDatabasePathError):
        _hydrate(project)


def test_fts5_missing_is_a_reason(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _hydrate(project)

    def no_fts5(*_a: object) -> None:
        raise sqlite3.OperationalError("no such module: fts5")

    monkeypatch.setattr(ldi, "_ranked", no_fts5)
    assert _search(project).reason == "unreadable: OperationalError"


# C3: unsafe paths ----------------------------------------------------------------------------


def test_symlinked_agentteams_folder_is_refused(project: Path, tmp_path: Path) -> None:
    _hydrate(project)
    (project / ".agentteams").rename(tmp_path / "elsewhere")
    (project / ".agentteams").symlink_to(tmp_path / "elsewhere")
    assert (_search(project).reason or "").startswith("unsafe")
    with pytest.raises(_local_db.UnsafeDatabasePathError, match="symlink"):
        _hydrate(project)


def test_project_reached_through_a_symlinked_ancestor_is_refused(project: Path, tmp_path: Path) -> None:
    _hydrate(project)
    (tmp_path / "link").symlink_to(tmp_path / "proj")
    result = _search(tmp_path / "link")
    assert result.hits is None and "symlinked ancestor" in (result.reason or "")
    with pytest.raises(_local_db.UnsafeDatabasePathError, match="symlink"):
        _hydrate(tmp_path / "link")


def test_group_writable_ancestor_is_refused(project: Path) -> None:
    _hydrate(project)
    os.chmod(project, 0o775)
    assert "group/world-writable" in (_search(project).reason or "")
    with pytest.raises(_local_db.UnsafeDatabasePathError, match="group/world-writable"):
        _hydrate(project)


def test_symlinked_database_is_refused(project: Path, tmp_path: Path) -> None:
    _hydrate(project)
    db = ldi.local_db_path(project)
    db.rename(tmp_path / "moved.db")
    db.symlink_to(tmp_path / "moved.db")
    assert _search(project).hits is None and _search(project).reason


# C4: a query creates nothing -----------------------------------------------------------------


def test_a_query_changes_no_file(project: Path) -> None:
    _hydrate(project)
    before = _tree(project)
    assert _search(project).hits
    assert _tree(project) == before
    assert sorted(p.name for p in (project / ".agentteams").iterdir()) == ["local.db"]  # no -wal, -shm, -journal


def test_a_wal_database_without_sidecars_is_not_read(project: Path) -> None:
    """SQLite would create ``-wal``/``-shm`` to read it, so the query falls back instead."""
    _hydrate(project)
    _local_db.put_handoff_card(ldi.local_db_path(project), card_id="c", from_agent="a", to_agent="b", summary="s")
    before = _tree(project)
    result = _search(project)
    assert result.hits is None and "WAL" in (result.reason or "")
    assert _tree(project) == before


# C5: literal queries and limits --------------------------------------------------------------


@pytest.mark.parametrize("query", [
    "title:flux", "flux*", "(flux", 'flux" OR "lunch', "NEAR(flux lunch, 2)", "flux ) --", "^flux", "-flux", "{title}:flux"])
def test_fts_operators_are_literal(project: Path, query: str) -> None:
    _hydrate(project)
    result = _search(project, query)
    assert result.reason is None and result.hits is not None, result.reason


def test_operators_do_not_act(project: Path) -> None:
    _hydrate(project)
    assert _search(project, "lun*").hits == []  # no prefix search
    assert _search(project, "title:flux").hits == []  # no column filter: the two words side by side match nothing
    paths = {h["path"] for h in _search(project, "flux NOT operators").hits or []}
    assert "docs_src/guide.md" in paths  # NOT is a stopword here, never an exclusion
    assert _search(project, "the and of").hits == []
    assert _search(project, "").hits == []


def test_match_any_still_quotes_every_term() -> None:
    assert _local_db.build_fts_match_query('a "b" OR', match_any=True) == '"a" OR """b""" OR "OR"'
    assert _local_db.build_fts_match_query("a b") == '"a" "b"'


@pytest.mark.parametrize("query", ["x" * 513, " ".join(["flux"] * 33)])
def test_over_the_limits_falls_back(project: Path, query: str) -> None:
    _hydrate(project)
    result = _search(project, query)
    assert result.hits is None and "exceeds" in (result.reason or "")


def test_at_the_limits_is_answered(project: Path) -> None:
    _hydrate(project)
    assert _search(project, " ".join(["flux"] * 32)).hits
    assert _search(project, "flux " + "x" * 507).hits


# Hydration -----------------------------------------------------------------------------------


def test_hydration_is_idempotent_and_private(project: Path) -> None:
    first = _hydrate(project)
    queries = ("SELECT * FROM fts_sources ORDER BY rel_path", "SELECT rowid, * FROM fts_corpus ORDER BY rowid",
               "SELECT doc_id, rel_path, title FROM fts_docs ORDER BY doc_id")
    before = [_rows(project, q) for q in queries]
    hits = _search(project).hits
    assert _hydrate(project) == first
    assert [_rows(project, q) for q in queries] == before
    assert _search(project).hits == hits
    assert first.indexed == len(DOCS) and first.quarantined is None and not first.purged
    assert stat.S_IMODE(ldi.local_db_path(project).stat().st_mode) == 0o600


def test_hydration_follows_changes_and_leaves_no_old_text(project: Path) -> None:
    _hydrate(project)
    (project / "docs_src" / "other.md").write_text("# Unrelated\n\nNothing about food here, only a short note on chairs.\n")
    _hydrate(project)
    assert _search(project, "lunch").hits == []
    assert b"lunch menus" not in ldi.local_db_path(project).read_bytes()


def test_hydration_keeps_handoff_cards(project: Path) -> None:
    db = ldi.local_db_path(project)
    _local_db.put_handoff_card(db, card_id="c1", from_agent="a", to_agent="b", summary="keep me")
    _hydrate(project)
    assert [c["card_id"] for c in _local_db.list_handoff_cards(db)] == ["c1"]


def test_an_ignored_work_summary_is_indexed_and_queries_use_local_db(
        project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    ws = project / "workSummaries"
    ws.mkdir()
    (ws / "day.md").write_text("# Day\n\nA local summary that records the zirconium decision and who took it.\n")
    assert _hydrate(project).indexed == len(DOCS) + 1
    assert [h["path"] for h in _search(project, "zirconium").hits or []] == ["workSummaries/day.md"]
    capsys.readouterr()
    assert _run_query_index(_manifest(project), _out(project), "zirconium", 5) == 0  # no JSON index exists
    out, err = capsys.readouterr()
    assert "workSummaries/day.md" in out and err == ""


def test_the_sources_are_those_of_the_json_index(project: Path) -> None:
    assert _sources(project) == _memory_index_sources(_manifest(project), _out(project))


def test_git_check_accepts_the_documented_pattern(project: Path) -> None:
    ldi.verify_git_ignored(project)
    assert ldi.GITIGNORE_PATTERN in (Path(__file__).parents[1] / ".gitignore").read_text().splitlines()


@pytest.mark.parametrize("ignore", ["", ".agentteams/local.db\n", ".agentteams/local.db*\n!*.corrupt-wal\n"])
def test_hydration_refuses_unless_git_ignores_every_name(project: Path, ignore: str) -> None:
    (project / ".gitignore").write_text(ignore)
    with pytest.raises(RuntimeError, match=r"does not ignore .*add `\.agentteams/local\.db\*` to \.gitignore"):
        _hydrate(project)
    assert not (project / ".agentteams").exists()


def test_hydration_refuses_a_tracked_database(project: Path) -> None:
    (project / ".agentteams").mkdir(mode=0o755)
    (project / ".agentteams" / "local.db.corrupt").write_text("x")
    _git(project, "add", "-f", ".agentteams/local.db.corrupt")
    with pytest.raises(RuntimeError, match="git tracks .agentteams/local.db.corrupt"):
        _hydrate(project)
    assert stat.S_IMODE((project / ".agentteams").stat().st_mode) == 0o755  # refused before anything changed


def test_hydration_refuses_without_an_answer_from_git(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from agentteams import git_exec

    sources = _sources(project)

    def no_git(*_a: object, **_k: object) -> None:
        raise FileNotFoundError("git")

    monkeypatch.setattr(git_exec, "run_git", no_git)
    with pytest.raises(RuntimeError, match="git did not confirm"):
        ldi.hydrate(project, sources)
    assert not (project / ".agentteams").exists()


def test_outside_a_repository_hydration_refuses(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text(DOCS["README.md"])
    with pytest.raises(RuntimeError, match="not in a git repository.*gitignore"):
        _hydrate(tmp_path)
    assert not (tmp_path / ".agentteams").exists()


def test_symlinked_sources_pass_the_filters_by_target(project: Path, tmp_path: Path) -> None:
    (tmp_path / "outside.md").write_text("# O\n\nText from outside the project that nobody should find here.\n")
    (project / "private").mkdir()
    (project / "private" / "p.md").write_text("# P\n\nGitignored private text that nobody should find here either.\n")
    links = {"ok.md": "guide.md", "excluded.md": "other.md", "ignored.md": "../private/p.md",
             "outside.md": str(tmp_path / "outside.md")}
    for name, target in links.items():
        (project / "docs_src" / name).symlink_to(target)
    extra = {"memory_index_exclude": ["docs_src/other.md"]}
    names = {p.name for p in _sources(project, **extra)}
    assert "ok.md" in names and not names & {"excluded.md", "ignored.md", "outside.md", "other.md"}
    names = {p.name for p in _sources(project, memory_index_include_ignored=True)}
    assert "ignored.md" in names and "outside.md" not in names


@pytest.mark.parametrize("secret", [
    "<!-- AGENTTEAMS-ENC:BEGIN v=1 -->\n```json\n{}\n```\n<!-- AGENTTEAMS-ENC:END -->",
    '{"enc_version": 2, "ciphertext_b64": "c2VjcmV0"}'])
def test_encrypted_content_is_never_indexed(project: Path, secret: str) -> None:
    """C6: the file counts as current, but none of its text, ciphertext included, reaches the database."""
    (project / "docs_src" / "enc.md").write_text(f"# Request zanzibar\n\nRouting zanzibar header text.\n\n{secret}\n")
    _git(project, "add", ".")
    result = _hydrate(project)
    assert result.encrypted == 1 and result.indexed == len(DOCS)
    assert _search(project, "zanzibar").hits == []
    assert b"zanzibar" not in ldi.local_db_path(project).read_bytes()


# CLI -----------------------------------------------------------------------------------------


def test_cli_query_is_unchanged_without_a_local_db(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _json_index(project)
    capsys.readouterr()
    assert _run_query_index(_manifest(project), _out(project), "flux capacitor", 5) == 0
    out, err = capsys.readouterr()
    assert "docs_src/guide.md" in out and err == ""
    assert not (project / ".agentteams").exists()


def test_cli_query_uses_local_db_then_falls_back_when_stale(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    manifest, out_dir = _manifest(project), _out(project)
    assert local_db_commands.run_hydrate_local_db(manifest, out_dir) == 0
    capsys.readouterr()
    assert _run_query_index(manifest, out_dir, "flux capacitor", 5) == 0  # there is no memory-index.json at all
    out, err = capsys.readouterr()
    assert "docs_src/guide.md" in out and err == ""
    assert _run_query_index(manifest, out_dir, "zzzunknown", 5) == 1
    _json_index(project)
    _edit(project)
    capsys.readouterr()
    assert _run_query_index(manifest, out_dir, "flux capacitor", 5) == 0
    out, err = capsys.readouterr()
    assert "local.db not used (stale: docs_src/guide.md changed)" in err and "Query: 'flux capacitor'" in out


def test_vector_strategy_always_uses_the_json_index(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _hydrate(project)
    assert local_db_commands.query_local_db(_manifest(project), _out(project), "flux", 5, "vector") is None
    assert capsys.readouterr().err == ""


def test_hydrate_command_end_to_end(project: Path, monkeypatch: pytest.MonkeyPatch,
                                    capsys: pytest.CaptureFixture[str]) -> None:
    (project / "brief.json").write_text(json.dumps({
        "project_name": "Widgets", "project_goal": "Build widgets", "existing_project_path": ".",
        "deliverables": ["widgets"], "output_format": "Markdown"}))
    monkeypatch.chdir(project)
    db = ldi.local_db_path(project)
    assert main(["--hydrate-local-db", "--dry-run", "--no-scan"]) == 0
    assert "would rebuild" in capsys.readouterr().out and not db.exists()
    assert main(["--hydrate-local-db", "--no-scan"]) == 0
    out, err = capsys.readouterr()
    assert f"{len(DOCS)} document(s) indexed" in out and "local.db" not in err and db.exists()
    assert main(["--query-index", "flux capacitor", "--no-scan"]) == 0
    assert "docs_src/guide.md" in capsys.readouterr().out


def test_hydrate_command_reports_quarantine_purge_and_refusal(
        project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    def run(**extra: object) -> tuple[int, str]:
        rc = local_db_commands.run_hydrate_local_db(_manifest(project, **extra), _out(project))
        return rc, capsys.readouterr().err

    assert run() == (0, "")
    ldi.local_db_path(project).write_bytes(b"broken" * 99)
    rc, err = run()
    assert rc == 0 and str(project / ".agentteams" / "local.db.corrupt") in err
    rc, err = run(memory_index_exclude=["docs_src/other.md"])
    assert rc == 0 and "were deleted" in err
    (project / ".gitignore").write_text("")
    rc, err = run()
    assert rc == 1 and "was not built" in err and ldi.GITIGNORE_PATTERN in err


@pytest.mark.parametrize("other", [["--query-index", "x"], ["--refresh-index"], ["--update"], ["--query-code", "x"],
                                   ["--restore-backup", "t"], ["--fleet", ".", "--update", "--merge"]])
def test_hydrate_refuses_other_modes(other: list[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["--hydrate-local-db", *other])
    assert exc.value.code == 2


def test_hydrate_never_swaps_in_another_brief(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(project)
    assert main(["--hydrate-local-db", "--description", "mistyped.json"]) != 0
    assert not (project / ".agentteams").exists()


# MCP -----------------------------------------------------------------------------------------


def test_mcp_answers_have_the_same_shape_from_either_store(project: Path) -> None:
    _json_index(project)
    plain = recall.call("query_index", {"query": "flux capacitor"}, project)
    _hydrate(project)
    before = _tree(project)
    fts = recall.call("query_index", {"query": "flux capacitor"}, project)
    assert _tree(project) == before
    assert list(fts) == list(plain)
    assert (plain["may_be_stale"], fts["may_be_stale"]) == (True, False)
    assert [list(h) for h in fts["hits"]] == [list(h) for h in plain["hits"]]
    assert {h["path"] for h in fts["hits"]} == {h["path"] for h in plain["hits"]}


def test_mcp_falls_back_when_stale_and_honours_the_brief(project: Path, caplog: pytest.LogCaptureFixture) -> None:
    _json_index(project)
    _hydrate(project)
    (project / "brief.json").write_text(json.dumps({"memory_index_exclude": ["docs_src/guide.md"]}))
    assert recall.call("query_index", {"query": "flux"}, project)["may_be_stale"] is True
    assert "local.db not used (stale" in caplog.text


def test_mcp_survives_a_brief_that_is_not_an_object(project: Path) -> None:
    _json_index(project)
    _hydrate(project)
    (project / "brief.json").write_text("[]")
    assert recall.call("query_index", {"query": "flux"}, project)["may_be_stale"] is True


def test_mcp_query_without_a_local_db_creates_nothing(project: Path) -> None:
    _json_index(project)
    before = _tree(project)
    assert recall.call("query_index", {"query": "flux"}, project)["may_be_stale"] is True
    assert _tree(project) == before


# Concurrent use ------------------------------------------------------------------------------

_HYDRATOR = """
import sys
from pathlib import Path
from agentteams import _local_db_index as ldi
root, rounds, sources = Path(sys.argv[1]), int(sys.argv[2]), [Path(p) for p in sys.argv[3:]]
for _ in range(rounds):
    ldi.hydrate(root, sources)
    print("ok", flush=True)
"""
_SEARCHER = """
import sys
from pathlib import Path
from agentteams import _local_db_index as ldi
root, rounds, sources = Path(sys.argv[1]), int(sys.argv[2]), [Path(p) for p in sys.argv[3:]]
for _ in range(rounds):
    result = ldi.search(root, lambda: sources, "flux capacitor")
    print("ok" if result.hits else f"reason: {result.reason}", flush=True)
"""


def _start(code: str, root: Path, rounds: int) -> subprocess.Popen[str]:
    env = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1])}
    return subprocess.Popen([sys.executable, "-c", code, str(root), str(rounds), *map(str, _sources(root))], env=env,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def test_concurrent_hydrations_and_searches_all_finish(project: Path) -> None:
    _card(project)  # leaves the database in WAL mode, so the first hydration has to switch it
    _hydrate(project)
    for _ in range(3):
        hydrators = [_start(_HYDRATOR, project, 5) for _ in range(2)]
        searchers = [_start(_SEARCHER, project, 20) for _ in range(3)]
        answers: list[str] = []
        for proc in [*hydrators, *searchers]:
            out, err = proc.communicate(timeout=90)
            assert proc.returncode == 0, f"exit {proc.returncode}: {err[-500:]}"
            assert "WAL" not in err
            answers += out.splitlines()
        assert len(answers) == 2 * 5 + 3 * 20
        assert not [a for a in answers if "CORRUPT" in a or "PROTOCOL" in a]
    assert _rows(project, "PRAGMA integrity_check") == [("ok",)]
    assert [tuple(r) for r in _rows(project, "SELECT card_id FROM handoff_cards")] == [("c1",)]
    assert _names(project) == ["local.db"] and _search(project).hits
    assert _names(project) == ["local.db"]  # the read created nothing


def test_concurrent_hydrations_of_a_corrupt_database_keep_the_original(project: Path) -> None:
    _hydrate(project)
    db = ldi.local_db_path(project)
    db.write_bytes(b"the original cards" * 400)
    procs = [_start(_HYDRATOR, project, 1) for _ in range(4)]
    assert [(p.communicate(timeout=90), p.returncode)[1] for p in procs] == [0] * 4
    assert db.with_name("local.db.corrupt").read_bytes() == b"the original cards" * 400


def test_a_second_hydration_says_that_another_is_running(project: Path, monkeypatch) -> None:
    _hydrate(project)
    before = _tree(project)
    monkeypatch.setattr(ldi, "_LOCK_TIMEOUT_S", 0.1)
    with ldi._hydration_lock(ldi.local_db_path(project)):
        with pytest.raises(RuntimeError, match="another hydration of this project is running"):
            _hydrate(project)
        assert _tree(project) == before and _search(project).hits  # searches do not wait for it
    _hydrate(project)


def test_a_database_held_in_wal_mode_is_still_hydrated(project: Path, monkeypatch, caplog) -> None:
    monkeypatch.setattr(_local_db, "_LEAVE_WAL_WAIT_S", 0.05)
    _card(project)
    with _local_db.open_local_db(ldi.local_db_path(project)) as held:
        held.execute("SELECT count(*) FROM handoff_cards").fetchone()
        assert _hydrate(project).indexed and "open in WAL mode" in caplog.text
        assert _search(project).hits  # the sidecars exist, so reading creates nothing
    assert _names(project) == ["local.db"]
    result = _search(project)
    assert result.hits is None and "WAL" in (result.reason or "") and _names(project) == ["local.db"]
    _hydrate(project)
    assert _search(project).hits and _names(project) == ["local.db"]


def test_a_wal_in_use_survives_a_hydration(project: Path, monkeypatch) -> None:
    monkeypatch.setattr(_local_db, "_LEAVE_WAL_WAIT_S", 0.05)
    _card(project)
    with _local_db.open_local_db(ldi.local_db_path(project)) as held:
        held.execute("PRAGMA wal_autocheckpoint=0")
        held.execute("INSERT INTO handoff_cards VALUES ('in-wal','a','b','open','s','[]','',1,1)")
        held.commit()
        wal = (project / ".agentteams" / "local.db-wal").stat().st_ino
        _hydrate(project)
        assert (project / ".agentteams" / "local.db-wal").stat().st_ino == wal
    assert {r[0] for r in _rows(project, "SELECT card_id FROM handoff_cards")} == {"c1", "in-wal"}


def test_a_database_locked_by_a_writer_fails_cleanly(project: Path, monkeypatch) -> None:
    _hydrate(project)
    before = _rows(project, "SELECT * FROM fts_sources")
    monkeypatch.setattr(_local_db, "_BUSY_TIMEOUT_S", 0.1)
    writer = sqlite3.connect(ldi.local_db_path(project), isolation_level=None)
    writer.execute("BEGIN IMMEDIATE")
    try:
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            _hydrate(project)
    finally:
        writer.close()
    assert _rows(project, "SELECT * FROM fts_sources") == before and _names(project) == ["local.db"]
    assert _hydrate(project).quarantined is None


# Quarantine never costs the only good copy ---------------------------------------------------


@pytest.mark.parametrize("name", ["header_is_damaged", "_write"])
def test_one_false_reading_does_not_set_a_database_aside(project: Path, monkeypatch, name: str) -> None:
    _card(project)
    real, calls = getattr(ldi, name), []

    def wrong_once(*args: object, **kw: object) -> object:
        calls.append(1)
        if len(calls) > 1:
            return real(*args, **kw)
        if name == "header_is_damaged":
            return True
        exc = sqlite3.DatabaseError("database disk image is malformed")
        exc.sqlite_errorname = "SQLITE_CORRUPT"  # type: ignore[attr-defined]
        raise exc

    monkeypatch.setattr(ldi, name, wrong_once)
    result = _hydrate(project)
    assert len(calls) == 2 and result.quarantined is None and _names(project) == ["local.db"]
    assert _rows(project, "SELECT card_id FROM handoff_cards") == [("c1",)]


def test_a_database_in_use_is_never_set_aside(project: Path) -> None:
    _card(project)
    db = ldi.local_db_path(project)
    with _local_db.open_local_db(db) as held:
        held.execute("SELECT count(*) FROM handoff_cards").fetchone()
        before = _tree(project)
        with pytest.raises(RuntimeError, match="in use by another connection"):
            quarantine.quarantine_database(db)
        assert _tree(project) == before
    assert quarantine.quarantine_database(db).exists() and not db.exists()


def test_a_readable_quarantine_is_never_replaced(project: Path) -> None:
    _card(project)
    db = ldi.local_db_path(project)
    good = quarantine.quarantine_database(db).read_bytes()  # as a false reading would have left it
    _hydrate(project)
    db.write_bytes(b"damaged" * 600)
    with pytest.raises(RuntimeError, match="may hold the only good copy"):
        _hydrate(project)
    assert db.with_name("local.db.corrupt").read_bytes() == good and db.read_bytes() == b"damaged" * 600
