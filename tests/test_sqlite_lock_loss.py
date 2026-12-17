"""SQLite's locks survive our file checks, and concurrent processes lose nothing.

Closing any descriptor of a file drops every POSIX lock the process holds on it. The file checks used to
open and close live databases, which unlocked SQLite's connections: processes died with SIGBUS and
acknowledged rows disappeared.
"""

from __future__ import annotations

import os
import sqlite3
import stat
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

import pytest

from agentteams import _bus_db, _local_db, _local_db_quarantine
from agentteams._local_db import UnsafeDatabasePathError

REPO = Path(__file__).resolve().parents[1]
_OPENED: list[tuple[str, int]] = []
_WATCHING = False


def _audit(event: str, args: tuple[Any, ...]) -> None:
    if _WATCHING and event == "open" and isinstance(args[0], (str, bytes, os.PathLike)):
        flags = int(args[2] or 0)
        if not flags & getattr(os, "O_PATH", 0):  # closing an O_PATH descriptor drops no lock (Linux)
            _OPENED.append((os.path.basename(os.fsdecode(args[0])), flags))


sys.addaudithook(_audit)  # sees every Python-level open; SQLite's own opens do not pass through it


@pytest.fixture(autouse=True)
def _plain_profile(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AGENTTEAMS_COORD_EXCLUSIVE", raising=False)


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    path = tmp_path / "store"
    path.mkdir(mode=0o700)
    return path


def _send(db: Path, subject: str = "s") -> str:
    return str(_bus_db.enqueue_bus_db(db, recipient="alpha", sender="beta", subject=subject, body="b")["id"])


# No open outside SQLite ----------------------------------------------------------------------


def test_no_live_database_file_is_opened_outside_sqlite(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bus, local = folder / "bus.db", folder / "local.db"
    monkeypatch.setitem(globals(), "_WATCHING", True)
    _OPENED.clear()
    _send(bus)  # creates it
    _send(bus)
    with _bus_db.open_bus_db(bus):  # -wal and -shm exist now
        _send(bus)
        assert len(_bus_db.list_inbox_bus_db(bus, team="alpha")) == 3
    claimed = _bus_db.claim_next_bus_db(bus, team="alpha")
    assert claimed is not None and _bus_db.ack_bus_db(bus, team="alpha", msg_id=claimed["id"])
    _local_db.put_handoff_card(local, card_id="c", from_agent="a", to_agent="b", summary="s")
    assert _local_db.list_handoff_cards(local) and _local_db.is_wal_mode(local)
    assert not _local_db.header_is_damaged(local)
    os.chmod(local, 0o644)  # the mode repair must not open it either
    _local_db.put_handoff_card(local, card_id="d", from_agent="a", to_agent="b", summary="s")
    _local_db_quarantine.quarantine_database(local)
    monkeypatch.setitem(globals(), "_WATCHING", False)
    touched = [(name, flags) for name, flags in _OPENED if name.startswith(("bus.db", "local.db"))]
    assert [name for name, _ in touched] == ["bus.db", "local.db"]  # the two creations, before any connection
    assert all(flags & os.O_EXCL for _, flags in touched)


# Two connections in one process --------------------------------------------------------------


def _other_process_can_write(db: Path) -> bool:
    code = ("import sqlite3, sys\nc = sqlite3.connect(sys.argv[1], timeout=0)\n"
            "try:\n    c.execute('BEGIN IMMEDIATE'); print('yes')\n"
            "except sqlite3.OperationalError as exc:\n    print(exc.sqlite_errorname)\n")
    out = subprocess.run([sys.executable, "-c", code, str(db)], capture_output=True, text=True, check=True).stdout
    assert out.strip() in ("yes", "SQLITE_BUSY"), out
    return out.strip() == "yes"


def _second_connection(db: Path) -> None:
    with _bus_db.open_bus_db_readonly(db) as conn:
        assert conn is not None and conn.execute("SELECT COUNT(*) FROM bus_messages").fetchone()[0] == 1


@pytest.mark.parametrize("mode", ["WAL", "DELETE"])
@pytest.mark.parametrize("check", [
    _second_connection, _local_db.header_is_damaged, _local_db.is_wal_mode,
    lambda db: _local_db._verify_file(db, fix_mode=True), lambda db: _local_db._verify_sidecars(db, fix_mode=True),
], ids=["second-connection", "header", "wal-mode", "file", "sidecars"])
def test_a_check_in_the_same_process_keeps_the_writers_lock(
    folder: Path, mode: str, check: Callable[[Path], Any]
) -> None:
    db = folder / "bus.db"
    _send(db)
    writer = sqlite3.connect(db, isolation_level=None)
    try:
        writer.execute(f"PRAGMA journal_mode={mode}")
        writer.execute("BEGIN IMMEDIATE")
        assert not _other_process_can_write(db)
        check(db)
        assert not _other_process_can_write(db), "the check dropped this process's lock"
        writer.execute("UPDATE bus_messages SET subject = 'mine'")
        writer.execute("COMMIT")
    finally:
        writer.close()
    assert _bus_db.list_inbox_bus_db(db, team="alpha")[0]["subject"] == "mine"


_TAKE_LOCK = """
import fcntl, os, sys
fd = os.open(sys.argv[1], os.O_RDWR)
try:
    fcntl.lockf(fd, fcntl.LOCK_EX | fcntl.LOCK_NB, 510, 0x40000002)  # the range SQLite's readers share
    print("taken")
except OSError:
    print("held")
"""


@pytest.mark.parametrize("opener", [_bus_db.open_bus_db, _bus_db.open_bus_db_readonly])
def test_an_open_connection_still_holds_its_lock_once_the_opener_returns(folder: Path, opener: Any) -> None:
    db = folder / "bus.db"
    _send(db)

    def other_process() -> str:
        return subprocess.run([sys.executable, "-c", _TAKE_LOCK, str(db)], capture_output=True, text=True,
                              check=True).stdout.strip()

    assert other_process() == "taken"  # nobody has it open
    with opener(db):  # a WAL connection shares the lock for as long as it is open
        assert other_process() == "held"


# Many processes ------------------------------------------------------------------------------


@pytest.mark.parametrize("created_first", [True, False])
def test_concurrent_processes_keep_every_acknowledged_row(folder: Path, created_first: bool) -> None:
    code = ("import sys\nfrom pathlib import Path\nfrom agentteams import _bus_db\n"
            "for _ in range(8):\n"
            "    print(_bus_db.enqueue_bus_db(Path(sys.argv[1]), recipient='alpha', sender='beta', subject='s',"
            " body='b')['id'], flush=True)\n")
    env = {**os.environ, "PYTHONPATH": str(REPO)}
    for n in range(8):
        db = folder / f"r{n}" / "bus.db"
        db.parent.mkdir(mode=0o700)
        acknowledged = {_send(db)} if created_first else set()
        procs = [subprocess.Popen([sys.executable, "-c", code, str(db)], env=env, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, text=True) for _ in range(4)]
        for proc in procs:
            out, err = proc.communicate(timeout=60)
            assert proc.returncode == 0, f"round {n}: exit {proc.returncode}: {err[-400:]}"
            acknowledged |= set(out.split())
        assert len(acknowledged) == 32 + created_first
        assert {e["id"] for e in _bus_db.list_inbox_bus_db(db, team="alpha")} == acknowledged
        conn = sqlite3.connect(db)
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        conn.close()


def test_losing_the_creation_race_uses_the_other_file(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db = folder / "bus.db"
    real = _local_db._create_new_file

    def lose(path: Path) -> tuple[int, int]:
        real(path)  # the other process wins
        return real(path)

    monkeypatch.setattr(_local_db, "_create_new_file", lose)
    assert _send(db) and len(_bus_db.list_inbox_bus_db(db, team="alpha")) == 1


def test_the_creation_race_still_refuses_a_planted_symlink(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    target = folder / "target"
    target.write_bytes(b"")
    real = _local_db._create_new_file

    def planted(path: Path) -> tuple[int, int]:
        path.symlink_to(target)
        return real(path)

    monkeypatch.setattr(_local_db, "_create_new_file", planted)
    with pytest.raises(UnsafeDatabasePathError, match="symlink"):
        _send(folder / "bus.db")
    assert target.read_bytes() == b""


# Every refusal still refuses -----------------------------------------------------------------


def _fake_stat(monkeypatch: pytest.MonkeyPatch, path: Path, **fields: int) -> None:
    real = os.lstat
    index = {"st_nlink": 3, "st_uid": 4}

    def fake(target: Any, **kw: Any) -> os.stat_result:
        st = real(target, **kw)
        if Path(target) != path:
            return st
        values = list(st[:10])
        for name, value in fields.items():
            values[index[name]] = value
        return os.stat_result(values)

    monkeypatch.setattr(os, "lstat", fake)


@pytest.mark.parametrize("suffix", ["", "-wal", "-shm", "-journal"])
@pytest.mark.parametrize("problem, message", [
    ("symlink", "symlink"), ("fifo", "non-regular"), ("folder", "non-regular"), ("hard-link", "hard-linked"),
    ("owner", "another user"), ("mode", "group/other accessible")])
@pytest.mark.parametrize("readonly", [True, False])
def test_refusals(folder: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, suffix: str, problem: str,
                  message: str, readonly: bool) -> None:
    db = folder / "bus.db"
    _send(db)
    path = folder / f"bus.db{suffix}"
    if suffix:
        path.write_bytes(b"")
        path.chmod(0o600)
    if problem == "symlink":
        path.replace(tmp_path / "moved")
        path.symlink_to(tmp_path / "moved")
    elif problem in ("fifo", "folder"):
        path.unlink()
        os.mkfifo(path, 0o600) if problem == "fifo" else path.mkdir(mode=0o700)
    elif problem == "hard-link":
        os.link(path, tmp_path / "second-name")
    elif problem == "owner":
        _fake_stat(monkeypatch, path, st_uid=os.getuid() + 1)
    else:
        path.chmod(0o640)
        if not readonly:  # the writer repairs it instead
            _send(db)
            assert not path.exists() or stat.S_IMODE(path.stat().st_mode) == 0o600
            return
    with pytest.raises(UnsafeDatabasePathError, match=message):
        _bus_db.list_inbox_bus_db(db, team="alpha") if readonly else _send(db)


def test_a_sidecar_deleted_during_the_check_counts_as_absent(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db = folder / "bus.db"
    _send(db)
    wal = folder / "bus.db-wal"
    wal.write_bytes(b"")
    wal.chmod(0o600)
    _fake_stat(monkeypatch, wal, st_nlink=0)
    assert _local_db._verify_file(wal, fix_mode=False) is None
    _fake_stat(monkeypatch, wal, st_nlink=2)
    with pytest.raises(UnsafeDatabasePathError, match="hard-linked"):
        _local_db._verify_file(wal, fix_mode=False)


def test_mode_repair_refuses_a_file_swapped_meanwhile(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = folder / "bus.db"
    path.write_bytes(b"")
    path.chmod(0o644)
    real = os.chmod

    def swap(target: Any, mode: int, **kw: Any) -> None:
        (folder / "other").write_bytes(b"")
        os.replace(folder / "other", path)
        real(path, mode)

    if real in os.supports_follow_symlinks:
        monkeypatch.setattr(os, "supports_follow_symlinks", {*os.supports_follow_symlinks, swap})
    monkeypatch.setattr(os, "chmod", swap)
    with pytest.raises(UnsafeDatabasePathError, match="changed during check"):
        _local_db._verify_file(path, fix_mode=True)


def test_mode_repair_never_follows_a_link(folder: Path, tmp_path: Path) -> None:
    target = tmp_path / "target"
    target.write_bytes(b"")
    target.chmod(0o644)
    link = folder / "bus.db"
    link.symlink_to(target)
    st = link.lstat()
    try:
        _local_db._make_private(link, (st.st_dev, st.st_ino))
    except (UnsafeDatabasePathError, OSError) as exc:
        assert exc  # refused, or no such operation on a link
    assert stat.S_IMODE(target.stat().st_mode) == 0o644


@pytest.mark.parametrize("suffix", ["", "-wal"])
def test_a_mode_loosened_after_connecting_is_refused_not_repaired(
    folder: Path, monkeypatch: pytest.MonkeyPatch, suffix: str
) -> None:
    db = folder / "bus.db"
    _send(db)
    real = _bus_db._bus_setup

    def loosen(conn: sqlite3.Connection) -> None:
        real(conn)
        Path(f"{db}{suffix}").chmod(0o644)

    monkeypatch.setattr(_bus_db, "_bus_setup", loosen)
    with pytest.raises(UnsafeDatabasePathError, match="group/other accessible"):
        _send(db)


def test_a_database_replaced_during_open_is_refused(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db = folder / "bus.db"
    _send(db)
    real = sqlite3.connect

    def swap(*args: Any, **kw: Any) -> sqlite3.Connection:
        conn = real(*args, **kw)
        (folder / "other").write_bytes(db.read_bytes())
        (folder / "other").chmod(0o600)
        os.replace(folder / "other", db)
        return conn

    monkeypatch.setattr(sqlite3, "connect", swap)
    with pytest.raises(UnsafeDatabasePathError, match="replaced during open"):
        _send(db)
    with pytest.raises(UnsafeDatabasePathError, match="replaced during open"):
        _bus_db.list_inbox_bus_db(db, team="alpha")
