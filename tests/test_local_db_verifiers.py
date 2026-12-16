"""Sensitivity tests and negative controls for the ``_local_db`` verifiers (pinned in PR-3).

``agentteams/_local_db.py`` holds the file-safety checks every SQLite store relies on (C3 ancestor
walk, owner, symlink, hard link and mode checks, the schema allowlist). Pinning it in
``integrity.ENFORCEMENT_MODULES`` puts each verifier-shaped function in the F-1 ledger
(``references/redteam-verifiers.csv``), which names one pair per function here.
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

import pytest

from agentteams import _local_db
from agentteams._local_db import UnsafeDatabasePathError


def _private(path: Path) -> Path:
    missing = [p for p in (path, *path.parents) if not p.exists()]
    for p in reversed(missing):
        p.mkdir(mode=0o700)
        os.chmod(p, 0o700)
    return path


def _file(path: Path, mode: int = 0o600) -> Path:
    path.write_bytes(b"x")
    os.chmod(path, mode)
    return path


# _check_owned -------------------------------------------------------------------------------


def test_check_owned_refuses_another_users_file(tmp_path: Path) -> None:
    st = os.stat(_file(tmp_path / "f"))
    with pytest.raises(UnsafeDatabasePathError, match="another user"):
        _local_db._check_owned(os.stat_result((*st[:4], st.st_uid + 1, *st[5:])), tmp_path / "f")


def test_check_owned_accepts_own_file(tmp_path: Path) -> None:
    _local_db._check_owned(os.stat(_file(tmp_path / "f")), tmp_path / "f")


# _verify_parent -----------------------------------------------------------------------------


def test_verify_parent_refuses_a_group_accessible_parent_without_create(tmp_path: Path) -> None:
    parent = _private(tmp_path / "a" / "db")
    os.chmod(parent, 0o750)
    with pytest.raises(UnsafeDatabasePathError, match="group/other accessible"):
        _local_db._verify_parent(parent, create=False)


def test_verify_parent_accepts_a_private_parent(tmp_path: Path) -> None:
    parent = _private(tmp_path / "a" / "db")
    assert _local_db._verify_parent(parent, create=False) is True
    assert _local_db._verify_parent(tmp_path / "a" / "missing", create=False) is False


# _verify_file -------------------------------------------------------------------------------


def test_verify_file_refuses_a_hard_linked_file(tmp_path: Path) -> None:
    db = _file(tmp_path / "bus.db")
    os.link(db, tmp_path / "other")
    with pytest.raises(UnsafeDatabasePathError, match="hard-linked"):
        _local_db._verify_file(db, fix_mode=False)


def test_verify_file_accepts_a_private_regular_file(tmp_path: Path) -> None:
    db = _file(tmp_path / "bus.db")
    st = os.stat(db)
    assert _local_db._verify_file(db, fix_mode=False) == (st.st_dev, st.st_ino)


# _verify_sidecars ---------------------------------------------------------------------------


def test_verify_sidecars_refuses_a_symlinked_wal(tmp_path: Path) -> None:
    db = _file(tmp_path / "bus.db")
    (tmp_path / "bus.db-wal").symlink_to(_file(tmp_path / "elsewhere"))
    with pytest.raises(UnsafeDatabasePathError, match="symlink"):
        _local_db._verify_sidecars(db, fix_mode=False)


def test_verify_sidecars_accepts_private_sidecars(tmp_path: Path) -> None:
    db = _file(tmp_path / "bus.db")
    _file(tmp_path / "bus.db-wal")
    _local_db._verify_sidecars(db, fix_mode=False)


# _check_schema_allowlist --------------------------------------------------------------------


def _conn_with(sql: str) -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE t (a TEXT)")
    if sql:
        conn.execute(sql)
    return conn


def test_check_schema_allowlist_refuses_a_trigger(tmp_path: Path) -> None:
    conn = _conn_with("CREATE TRIGGER tr AFTER INSERT ON t BEGIN SELECT 1; END")
    with pytest.raises(UnsafeDatabasePathError, match="trigger"):
        _local_db._check_schema_allowlist(conn, {"t": "table"}, (), tmp_path / "db")


def test_check_schema_allowlist_accepts_the_allowed_schema(tmp_path: Path) -> None:
    _local_db._check_schema_allowlist(_conn_with(""), {"t": "table"}, (), tmp_path / "db")


# _check_identity ----------------------------------------------------------------------------


def test_check_identity_refuses_a_replaced_file(tmp_path: Path) -> None:
    db = _file(tmp_path / "bus.db")
    before = (os.stat(db).st_dev, os.stat(db).st_ino)
    os.replace(_file(tmp_path / "swap"), db)
    with pytest.raises(UnsafeDatabasePathError, match="replaced"):
        _local_db._check_identity(db, before, fix_mode=False)


def test_check_identity_accepts_the_same_file(tmp_path: Path) -> None:
    db = _file(tmp_path / "bus.db")
    _local_db._check_identity(db, (os.stat(db).st_dev, os.stat(db).st_ino), fix_mode=False)
