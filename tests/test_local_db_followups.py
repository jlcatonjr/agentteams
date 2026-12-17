"""Follow-ups to the SQLite lock-loss fix (#815): a search writes nothing, every connection is hardened, the WAL
check reads one page, the quarantine's lock check cannot hang, and ``.agentteams/`` is never an index source.
"""

from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
import time
import tracemalloc
from pathlib import Path

import pytest

from agentteams import _local_db, _local_db_index as ldi, _local_db_quarantine as quarantine
from agentteams.cli.artifacts import _memory_index_sources

pytestmark = pytest.mark.skipif(os.name != "posix", reason="local.db is POSIX only")

REPO = Path(__file__).resolve().parents[1]
DOCS = {
    "README.md": "# Widget project\n\nThe widget project builds small widgets for the assembly line.\n",
    "docs_src/guide.md": "# Operator guide\n\nOperators calibrate the flux capacitor before the first shift.\n",
}
#: A writer that commits into the WAL and dies without closing, so its -wal and -shm stay behind with no holder.
_CRASH = """
import os, sys
from pathlib import Path
from agentteams import _local_db
opened = _local_db.open_local_db(Path(sys.argv[1]))
conn = opened.__enter__()
conn.execute("INSERT INTO handoff_cards VALUES ('crashed','a','b','open','s','[]','',1,1)")
conn.commit()
os._exit(0)
"""


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                   check=True, capture_output=True)


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    for rel, text in DOCS.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    for folder in (root, root / "docs_src"):
        os.chmod(folder, 0o755)
    (root / ".gitignore").write_text(f"{ldi.GITIGNORE_PATTERN}\n")
    _git(root, "init", "-q")
    _git(root, "add", ".")
    _git(root, "commit", "-q", "-m", "seed")
    return root


def _manifest(root: Path, **extra: object) -> dict:
    return {"existing_project_path": str(root), "project_name": "P", "framework": "copilot-vscode", **extra}


def _sources(root: Path) -> list[Path]:
    return ldi.collect_sources(_manifest(root), root / ".github" / "agents")


def _search(root: Path) -> ldi.SearchResult:
    return ldi.search(root, lambda: _sources(root), "flux capacitor")


def _listing(root: Path) -> dict[str, tuple[int, int, int, int]]:
    """Every entry of ``.agentteams/``: mode, size, mtime and inode."""
    return {p.name: (p.lstat().st_mode, p.lstat().st_size, p.lstat().st_mtime_ns, p.lstat().st_ino)
            for p in sorted((root / ".agentteams").iterdir())}


def _cards(root: Path) -> set[str]:
    conn = sqlite3.connect(ldi.local_db_path(root))
    try:
        return {str(r[0]) for r in conn.execute("SELECT card_id FROM handoff_cards")}
    finally:
        conn.close()


# 1. A search writes nothing beside a crashed writer's sidecars --------------------------------


def test_a_search_never_writes_the_sidecars_a_crashed_writer_left(project: Path) -> None:
    ldi.hydrate(project, _sources(project))
    env = {**os.environ, "PYTHONPATH": str(REPO)}
    subprocess.run([sys.executable, "-c", _CRASH, str(ldi.local_db_path(project))], env=env, check=True)
    assert sorted(_listing(project)) == ["local.db", "local.db-shm", "local.db-wal"]
    time.sleep(0.05)  # so a rewrite would show in the mtimes
    before = _listing(project)
    result = _search(project)
    assert _listing(project) == before, "the search wrote to .agentteams/"
    # Nothing holds the -shm, so SQLite rebuilt the WAL index in the reader's own memory and read through it.
    assert result.hits and result.reason is None
    ldi.hydrate(project, _sources(project))  # the next hydration still recovers the database
    assert sorted(_listing(project)) == ["local.db"] and "crashed" in _cards(project)
    assert _search(project).hits


def test_a_search_beside_a_live_wal_holder_reads_it_and_writes_nothing(project: Path) -> None:
    ldi.hydrate(project, _sources(project))
    with _local_db.open_local_db(ldi.local_db_path(project)) as held:
        held.execute("SELECT count(*) FROM handoff_cards").fetchone()
        time.sleep(0.05)
        before = _listing(project)
        assert _search(project).hits
        assert _listing(project) == before


# 2. The header connection is hardened ------------------------------------------------------


def test_the_header_connection_is_hardened(tmp_path: Path) -> None:
    db = tmp_path / "ws" / "local.db"
    _local_db.put_handoff_card(db, card_id="c", from_agent="a", to_agent="b", summary="s")
    with _local_db._header_connection(db) as conn:
        assert conn.execute("PRAGMA trusted_schema").fetchone()[0] == 0
        if hasattr(conn, "getconfig") and hasattr(sqlite3, "SQLITE_DBCONFIG_DEFENSIVE"):
            assert conn.getconfig(sqlite3.SQLITE_DBCONFIG_DEFENSIVE) is True


# 3. The WAL check reads one page -----------------------------------------------------------


def _big_database(folder: Path, mode: str) -> Path:
    folder.mkdir(mode=0o700)
    db = folder / "local.db"
    _local_db.put_handoff_card(db, card_id="c", from_agent="a", to_agent="b", summary="s")
    with _local_db.open_local_db(db, wal=mode == "wal") as conn:
        conn.executemany("INSERT INTO conversation_entries VALUES (?, 's', 'a', ?, 1)",
                         [(str(i), "x" * 4000) for i in range(2500)])  # about 10 MB
    return db


@pytest.mark.parametrize("mode", ["wal", "delete"])
def test_the_wal_check_does_not_copy_the_database(tmp_path: Path, mode: str) -> None:
    db = _big_database(tmp_path / "ws", mode)
    assert os.lstat(db).st_size > 8_000_000
    before = sorted(p.name for p in db.parent.iterdir())
    tracemalloc.start()
    try:
        found = _local_db.is_wal_mode(db)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert found is (mode == "wal")
    assert peak < 1_000_000, f"is_wal_mode allocated {peak} bytes"
    assert sorted(p.name for p in db.parent.iterdir()) == before  # created nothing


def test_the_wal_check_counts_a_stray_wal_and_ignores_an_empty_database(tmp_path: Path) -> None:
    folder = tmp_path / "ws"
    db = _big_database(folder, "delete")
    stray = folder / "local.db-wal"
    stray.write_bytes(b"")
    os.chmod(stray, 0o600)
    assert not _local_db.is_wal_mode(db)  # SQLite ignores an empty -wal
    stray.write_bytes(b"x" * 5000)
    assert _local_db.is_wal_mode(db)  # a read would open this WAL and create a -shm
    stray.unlink()
    db.write_bytes(b"")
    assert not _local_db.is_wal_mode(db)
    db.write_bytes(b"not a database at all, just text" * 200)
    with pytest.raises(sqlite3.DatabaseError):
        _local_db.is_wal_mode(db)


# 4. The quarantine's lock check cannot hang -------------------------------------------------


def test_a_lock_check_that_does_not_answer_counts_as_in_use(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    folder = tmp_path / "ws"
    folder.mkdir(mode=0o700)
    db = folder / "local.db"
    db.write_bytes(b"corrupt" * 100)
    os.chmod(db, 0o600)
    monkeypatch.setattr(quarantine, "_HOLD_LOCK", "import sys, time\ntime.sleep(5)\nprint('held', flush=True)\n"
                                                  "sys.stdin.read()\n")
    monkeypatch.setattr(quarantine, "_CHILD_TIMEOUT_S", 0.5)
    before = sorted(p.name for p in folder.iterdir())
    started = time.monotonic()
    with pytest.raises(RuntimeError, match="did not answer in time"):
        quarantine.quarantine_database(db)
    assert time.monotonic() - started < 4
    assert sorted(p.name for p in folder.iterdir()) == before


def test_a_lock_check_that_answers_still_sets_the_database_aside(tmp_path: Path) -> None:
    folder = tmp_path / "ws"
    folder.mkdir(mode=0o700)
    db = folder / "local.db"
    db.write_bytes(b"corrupt" * 100)
    os.chmod(db, 0o600)
    assert quarantine.quarantine_database(db).name == "local.db.corrupt" and not db.exists()


# 5. Nothing under .agentteams/ is a memory-index source -------------------------------------


def test_nothing_under_agentteams_is_ever_a_memory_index_source(project: Path) -> None:
    store = project / ".agentteams"
    store.mkdir(mode=0o700, exist_ok=True)
    (store / "notes.md").write_text("# Notes\n\nflux capacitor notes kept beside the database\n")
    (store / "local.db.corrupt.md").write_text("# Planted\n\ntext\n")
    (project / "docs_src" / "link.md").symlink_to(store / "notes.md")
    (project / ".gitignore").write_text(f"{ldi.GITIGNORE_PATTERN}\n!.agentteams/\n")
    manifest = _manifest(project, memory_index_extra_dirs=[".agentteams", ".agentteams/*.md"],
                         memory_index_extra_files=[".agentteams/notes.md"], memory_index_include_ignored=True)
    out = project / ".github" / "agents"
    for sources in (_memory_index_sources(manifest, out), ldi.collect_sources(manifest, out)):
        assert sources, "the other sources must stay"
        assert not [p for p in sources if ".agentteams" in Path(os.path.realpath(p)).parts or ".agentteams" in p.parts]
        assert project / "docs_src" / "guide.md" in sources
