"""Security hardening of the Phase 2 storage modules (review findings F1-F3, F5-F9).

One test per finding and per listed bypass. Ownership tests cannot create a file owned by
another user here, so they simulate it by monkeypatching ``os.fstat`` / ``os.getuid``.
"""

from __future__ import annotations

import base64
import hashlib
import inspect
import logging
import os
import sqlite3
import stat
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from agentteams import _bus_db, _local_db, _schema_redos, handoff_payloads
from agentteams._local_db import UnsafeDatabasePathError


def _mode(p: Path) -> int:
    return stat.S_IMODE(os.lstat(p).st_mode)


def _ct(data: bytes = b"\x01\x02ciphertext") -> dict[str, str]:
    return {
        "alg": "PQ-HPKE",
        "ciphertext_b64": base64.b64encode(data).decode("ascii"),
        "ciphertext_sha256": hashlib.sha256(data).hexdigest(),
    }


def _seed_local(db: Path) -> None:
    _local_db.upsert_fts_doc(db, doc_id="d1", rel_path="docs/a.md", title="Alpha", body="BM25 ranking text")


# ------------------------------------------------------------------ F1


def test_f1_new_db_created_0600_parent_0700(tmp_path: Path) -> None:
    db = tmp_path / "ws" / "local.db"
    _seed_local(db)
    assert _mode(db) == 0o600
    assert _mode(db.parent) == 0o700


def test_f1_refuses_symlinked_db(tmp_path: Path) -> None:
    target = tmp_path / "victim.db"
    target.write_bytes(b"")
    ws = tmp_path / "ws"
    ws.mkdir(mode=0o700)
    (ws / "local.db").symlink_to(target)
    with pytest.raises(UnsafeDatabasePathError, match="symlink"):
        _seed_local(ws / "local.db")


@pytest.mark.parametrize("suffix", ["-wal", "-shm", "-journal"])
def test_f1_refuses_symlinked_sidecar(tmp_path: Path, suffix: str) -> None:
    victim = tmp_path / "victim"
    victim.write_bytes(b"keep")
    ws = tmp_path / "ws"
    ws.mkdir(mode=0o700)
    (ws / f"local.db{suffix}").symlink_to(victim)
    with pytest.raises(UnsafeDatabasePathError, match="symlink"):
        _seed_local(ws / "local.db")
    with pytest.raises(UnsafeDatabasePathError, match="symlink"):
        _local_db.search_fts(ws / "local.db", "x")
    assert victim.read_bytes() == b"keep"


def test_f1_refuses_symlinked_parent(tmp_path: Path) -> None:
    real = tmp_path / "real"
    real.mkdir(mode=0o700)
    (tmp_path / "link").symlink_to(real, target_is_directory=True)
    with pytest.raises(UnsafeDatabasePathError, match="symlink parent"):
        _seed_local(tmp_path / "link" / "local.db")


def test_f1_refuses_hardlinked_db(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    _seed_local(ws / "local.db")
    os.link(ws / "local.db", tmp_path / "other")
    with pytest.raises(UnsafeDatabasePathError, match="hard-linked"):
        _seed_local(ws / "local.db")


def test_f1_refuses_db_owned_by_another_user(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Simulated: os.lstat reports a foreign uid for regular files only."""
    db = tmp_path / "ws" / "local.db"
    _seed_local(db)
    real_lstat = os.lstat

    def fake_lstat(path: object, **kw: object) -> os.stat_result:
        st = real_lstat(path, **kw)
        if stat.S_ISREG(st.st_mode):
            fields = list(st[:10])
            fields[4] = st.st_uid + 1
            return os.stat_result(fields)
        return st

    monkeypatch.setattr(os, "lstat", fake_lstat)
    with pytest.raises(UnsafeDatabasePathError, match="another user"):
        _seed_local(db)
    with pytest.raises(UnsafeDatabasePathError, match="another user"):
        _local_db.list_handoff_cards(db)


def test_f1_refuses_parent_owned_by_another_user(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Simulated: os.getuid reports a different user than the directory owner."""
    real = os.getuid()
    monkeypatch.setattr(os, "getuid", lambda: real + 1)
    with pytest.raises(UnsafeDatabasePathError, match="another user"):
        _seed_local(tmp_path / "ws" / "local.db")


def test_f1_refuses_crafted_db_with_trigger(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir(mode=0o700)
    db = ws / "local.db"
    conn = sqlite3.connect(db)
    conn.executescript(
        "CREATE TABLE handoff_cards (card_id TEXT PRIMARY KEY, x TEXT);"
        "CREATE TRIGGER evil AFTER INSERT ON handoff_cards BEGIN SELECT 1; END;"
    )
    conn.close()
    os.chmod(db, 0o600)
    with pytest.raises(UnsafeDatabasePathError, match="trigger"):
        _seed_local(db)
    with pytest.raises(UnsafeDatabasePathError, match="trigger"):
        _local_db.list_handoff_cards(db)


def test_f1_refuses_crafted_db_with_foreign_object(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir(mode=0o700)
    db = ws / "local.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE something_else (a)")
    conn.close()
    os.chmod(db, 0o600)
    with pytest.raises(UnsafeDatabasePathError, match="unexpected object"):
        _seed_local(db)


def test_f1_detects_db_swapped_before_connect(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db = tmp_path / "ws" / "local.db"
    _seed_local(db)
    real_connect = sqlite3.connect

    def swapping_connect(*args: object, **kwargs: object) -> sqlite3.Connection:
        other = db.with_name("swap.db")
        other.write_bytes(db.read_bytes())
        os.chmod(other, 0o600)
        os.replace(other, db)
        return real_connect(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(_local_db.sqlite3, "connect", swapping_connect)
    with pytest.raises(UnsafeDatabasePathError, match="replaced"):
        _seed_local(db)


@pytest.mark.skipif(
    not hasattr(sqlite3.Connection, "setconfig") or not hasattr(sqlite3, "SQLITE_DBCONFIG_DEFENSIVE"),
    reason="SQLITE_DBCONFIG_DEFENSIVE needs Connection.setconfig (Python 3.12+)",
)
def test_f1_defensive_mode_enabled_when_available(tmp_path: Path) -> None:
    with _local_db.open_local_db(tmp_path / "ws" / "local.db") as conn:
        assert conn.getconfig(sqlite3.SQLITE_DBCONFIG_DEFENSIVE) is True
        assert conn.execute("PRAGMA trusted_schema").fetchone()[0] == 0


def test_f1_bus_db_shares_the_safe_opener(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir(mode=0o700)
    (ws / "bus.db-wal").symlink_to(tmp_path / "nowhere")
    with pytest.raises(UnsafeDatabasePathError, match="symlink"):
        _bus_db.enqueue_bus_db(ws / "bus.db", recipient="alpha", sender="beta", subject="s", body="b")


# ------------------------------------------------------------------ F2


def test_f2_umask_scoped_to_connect_and_restored_across_threads(tmp_path: Path) -> None:
    previous = os.umask(0o022)
    try:
        def worker(i: int) -> None:
            for _ in range(5):
                _seed_local(tmp_path / f"ws{i}" / "local.db")

        with ThreadPoolExecutor(max_workers=8) as pool:
            for fut in [pool.submit(worker, i) for i in range(8)]:
                fut.result()  # re-raises any worker failure
        for i in range(8):
            assert _mode(tmp_path / f"ws{i}" / "local.db") == 0o600
        with _local_db.open_local_db(tmp_path / "ws0" / "local.db"):
            inside = os.umask(0o022)  # not held for the whole with-block
            os.umask(inside)
            assert inside == 0o022
        current = os.umask(0o022)
        assert current == 0o022
    finally:
        os.umask(previous)


def test_f2_existing_loose_db_and_sidecars_are_tightened(tmp_path: Path) -> None:
    db = tmp_path / "ws" / "local.db"
    _seed_local(db)
    os.chmod(db, 0o644)
    for suffix in ("-wal", "-shm"):
        side = db.with_name(db.name + suffix)
        side.write_bytes(b"")
        os.chmod(side, 0o644)
    with _local_db.open_local_db(db):
        for p in (db, db.with_name("local.db-wal"), db.with_name("local.db-shm")):
            if p.exists():
                assert _mode(p) == 0o600, p


# ------------------------------------------------------------------ F3


def test_f3_reads_create_nothing_when_no_database(tmp_path: Path) -> None:
    ws = tmp_path / "absent"
    assert _local_db.search_fts(ws / "local.db", "anything") == []
    assert _local_db.list_handoff_cards(ws / "local.db") == []
    assert _bus_db.list_inbox_bus_db(ws / "bus.db", team="alpha") == []
    out = _local_db.export_memory_json(ws / "local.db", tmp_path / "out" / "memory.json")
    assert out["count"] == 0
    assert not ws.exists()


def test_f3_reads_never_change_database_content(tmp_path: Path) -> None:
    """Residual, documented: a WAL-mode read may leave empty 0600 -wal/-shm sidecars; nothing else."""
    ws = tmp_path / "ws"
    _seed_local(ws / "local.db")
    _local_db.put_handoff_card(ws / "local.db", card_id="c1", from_agent="a", to_agent="b", summary="s")
    _bus_db.enqueue_bus_db(ws / "bus.db", recipient="alpha", sender="beta", subject="s", body="b")
    before = {p.name: (p.stat().st_mtime_ns, _mode(p), p.read_bytes()) for p in ws.iterdir()}
    dir_mode = _mode(ws)
    previous = os.umask(0o022)
    try:
        assert _local_db.search_fts(ws / "local.db", "BM25")[0]["doc_id"] == "d1"
        assert _local_db.list_handoff_cards(ws / "local.db")[0]["card_id"] == "c1"
        assert len(_bus_db.list_inbox_bus_db(ws / "bus.db", team="alpha")) == 1
    finally:
        os.umask(previous)
    after = {p.name: (p.stat().st_mtime_ns, _mode(p), p.read_bytes()) for p in ws.iterdir()}
    for name, state in before.items():
        assert after[name] == state, name
    for name in set(after) - set(before):
        assert name in {"local.db-wal", "local.db-shm", "bus.db-wal", "bus.db-shm"}, name
        assert _mode(ws / name) == 0o600, name
        if name.endswith("-wal"):
            assert after[name][2] == b"", name
    assert _mode(ws) == dir_mode


def test_f3_read_in_unwritable_dir_without_sidecars_fails_closed(tmp_path: Path) -> None:
    """No immutable/lock-free fallback: SQLite refuses rather than reading without locks."""
    ws = tmp_path / "ws"
    _seed_local(ws / "local.db")
    os.chmod(ws, 0o500)
    try:
        with pytest.raises(sqlite3.OperationalError):
            _local_db.list_handoff_cards(ws / "local.db")
        assert _mode(ws) == 0o500
    finally:
        os.chmod(ws, 0o700)
    assert sorted(p.name for p in ws.iterdir()) == ["local.db"]


def test_f3_readonly_sees_committed_wal_frames_while_writer_open(tmp_path: Path) -> None:
    db = tmp_path / "ws" / "local.db"
    _seed_local(db)
    with _local_db.open_local_db(db) as writer:
        writer.execute(
            "INSERT INTO handoff_cards (card_id, from_agent, to_agent, summary, created_at, updated_at)"
            " VALUES ('w1', 'a', 'b', 's', 1, 1)"
        )
        writer.commit()
        assert db.with_name("local.db-wal").exists()
        assert [c["card_id"] for c in _local_db.list_handoff_cards(db)] == ["w1"]


def test_f3_readonly_refuses_rather_than_fixes_loose_mode(tmp_path: Path) -> None:
    db = tmp_path / "ws" / "local.db"
    _seed_local(db)
    os.chmod(db, 0o644)
    with pytest.raises(UnsafeDatabasePathError, match="group/other"):
        _local_db.search_fts(db, "BM25")
    assert _mode(db) == 0o644


# ------------------------------------------------------------------ F7


@pytest.mark.parametrize(
    "query", ['title:Alpha', 'NOT', 'a OR', '"unbalanced', 'NEAR(a b', '*', 'body:x AND (', "a\x00b"]
)
def test_f7_fts_operators_and_column_filters_are_literal(tmp_path: Path, query: str) -> None:
    db = tmp_path / "ws" / "local.db"
    _seed_local(db)
    assert isinstance(_local_db.search_fts(db, query), list)


def test_f7_column_filter_does_not_restrict_columns(tmp_path: Path) -> None:
    db = tmp_path / "ws" / "local.db"
    _seed_local(db)
    assert _local_db.build_fts_match_query('title:x "y') == '"title:x" """y"'


def test_f7_query_length_and_term_caps(tmp_path: Path) -> None:
    db = tmp_path / "ws" / "local.db"
    with pytest.raises(ValueError, match="characters"):
        _local_db.search_fts(db, "a" * (_local_db.MAX_FTS_QUERY_LEN + 1))
    with pytest.raises(ValueError, match="terms"):
        _local_db.search_fts(db, " ".join(["a"] * (_local_db.MAX_FTS_TERMS + 1)))


def test_f7_malformed_match_returns_empty(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    db = tmp_path / "ws" / "local.db"
    _seed_local(db)
    monkeypatch.setattr(_local_db, "build_fts_match_query", lambda q: "AND AND (")
    with caplog.at_level(logging.WARNING, logger="agentteams._local_db"):
        assert _local_db.search_fts(db, "x") == []
    assert "FTS5 rejected query" in caplog.text


# ------------------------------------------------------------------ F5


def test_f5_encrypted_envelope_refuses_plaintext_body(tmp_path: Path) -> None:
    with pytest.raises(_bus_db.InvalidEnvelopeError, match="body"):
        _bus_db.enqueue_bus_db(
            tmp_path / "bus.db", recipient="alpha", sender="beta", subject="s", body="secret", encryption=_ct()
        )


@pytest.mark.parametrize(
    "enc",
    [
        {},
        {"alg": "PQ-HPKE", "ct": "deadbeef"},
        {"ciphertext_b64": "not base64!!", "ciphertext_sha256": "0" * 64},
        {"ciphertext_b64": base64.b64encode(b"x").decode(), "ciphertext_sha256": "0" * 64},
    ],
)
def test_f5_encrypted_envelope_requires_verifiable_ciphertext(tmp_path: Path, enc: dict[str, str]) -> None:
    with pytest.raises(_bus_db.InvalidEnvelopeError):
        _bus_db.enqueue_bus_db(tmp_path / "bus.db", recipient="alpha", sender="beta", subject="s", body="", encryption=enc)


def test_f5_encrypted_subject_is_never_stored_in_clear(tmp_path: Path) -> None:
    db = tmp_path / "bus.db"
    _bus_db.enqueue_bus_db(db, recipient="alpha", sender="beta", subject="Q3 layoffs", body="", encryption=_ct(),
                            msg_id="m1", ts="2026-12-15T10:00:00Z")
    raw = sqlite3.connect(db).execute("SELECT subject, body FROM bus_messages").fetchone()
    assert raw == (_bus_db.ENCRYPTED_SUBJECT, "")
    assert b"Q3 layoffs" not in db.read_bytes()


def test_f5_purge_done_rows_older_than_retention(tmp_path: Path) -> None:
    db = tmp_path / "bus.db"
    for i in range(3):
        _bus_db.enqueue_bus_db(db, recipient="alpha", sender="beta", subject=f"s{i}", body="b")
    for _ in range(2):
        claimed = _bus_db.claim_next_bus_db(db, team="alpha")
        assert claimed is not None
        assert _bus_db.ack_bus_db(db, team="alpha", msg_id=claimed["id"])
    assert _bus_db.purge_done_bus_db(db, older_than_seconds=3600) == 0
    assert _bus_db.purge_done_bus_db(db, older_than_seconds=0, now=10**12) == 2
    assert len(_bus_db.list_inbox_bus_db(db, team="alpha")) == 1
    with pytest.raises(ValueError):
        _bus_db.purge_done_bus_db(db, older_than_seconds=-1)
    assert _bus_db.purge_done_bus_db(tmp_path / "absent.db") == 0


# ------------------------------------------------------------------ F6


def test_f6_idempotency_key_scoped_per_sender(tmp_path: Path) -> None:
    db = tmp_path / "bus.db"
    attacker = _bus_db.enqueue_bus_db(db, recipient="alpha", sender="mallory", subject="x", body="x", idempotency_key="k1")
    victim = _bus_db.enqueue_bus_db(db, recipient="alpha", sender="beta", subject="real", body="real", idempotency_key="k1")
    assert victim["deduplicated"] is False
    assert victim["id"] != attacker["id"]
    again = _bus_db.enqueue_bus_db(db, recipient="alpha", sender="beta", subject="real", body="real", idempotency_key="k1")
    assert again["deduplicated"] is True and again["id"] == victim["id"]


_OLD_BUS_SCHEMA = """
CREATE TABLE bus_messages (
    id TEXT PRIMARY KEY, ts TEXT NOT NULL, sender TEXT NOT NULL, recipient TEXT NOT NULL,
    subject TEXT NOT NULL, body TEXT NOT NULL, handoff_id TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'open', directive_id TEXT NOT NULL DEFAULT '',
    idempotency_key TEXT UNIQUE, encryption_json TEXT, state TEXT NOT NULL DEFAULT 'new',
    attempt INTEGER NOT NULL DEFAULT 0, lease_expires_at REAL, created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE INDEX idx_bus_recipient_state ON bus_messages (recipient, state, created_at);
INSERT INTO bus_messages (id, ts, sender, recipient, subject, body, idempotency_key, created_at, updated_at)
VALUES ('old-1', 't', 'mallory', 'alpha', 's', 'b', 'k1', 1.0, 1.0);
"""


def test_f6_migrates_table_with_global_unique_key(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    ws = tmp_path / "ws"
    ws.mkdir(mode=0o700)
    db = ws / "bus.db"
    conn = sqlite3.connect(db)
    conn.executescript(_OLD_BUS_SCHEMA)
    conn.close()
    os.chmod(db, 0o600)
    with caplog.at_level(logging.WARNING, logger="agentteams._bus_db"):
        res = _bus_db.enqueue_bus_db(db, recipient="alpha", sender="beta", subject="s", body="b", idempotency_key="k1")
    assert res["deduplicated"] is False
    assert "migrated" in caplog.text
    ids = {e["id"] for e in _bus_db.list_inbox_bus_db(db, team="alpha")}
    assert ids == {"old-1", res["id"]}
    # second open is a no-op (already migrated)
    _bus_db.enqueue_bus_db(db, recipient="alpha", sender="gamma", subject="s", body="b", idempotency_key="k1")
    assert len(_bus_db.list_inbox_bus_db(db, team="alpha")) == 3


def test_f6_drain_skips_colliding_msg_id_and_continues(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    import json

    db = tmp_path / "bus.db"
    _bus_db.enqueue_bus_db(db, recipient="gamma", sender="mallory", subject="x", body="x", msg_id="m-1")
    new_dir = tmp_path / "maildir" / "gamma" / "new"
    new_dir.mkdir(parents=True)
    (new_dir / "m-1.json").write_text(json.dumps({"id": "m-1", "from": "alpha", "subject": "s", "body": "b"}))
    (new_dir / "m-2.json").write_text(json.dumps({"id": "m-2", "from": "alpha", "subject": "s", "body": "b"}))
    (new_dir / "m-3.json").write_text(json.dumps({"id": "m-3", "from": "alpha", "encryption": "not-a-dict"}))
    with caplog.at_level(logging.WARNING, logger="agentteams._bus_db"):
        res = _bus_db.drain_maildir_to_bus_db(tmp_path / "maildir", db, team="gamma")
    assert res == {"team": "gamma", "drained": 1, "skipped": 2}
    assert sorted(p.name for p in new_dir.iterdir()) == ["m-1.json", "m-3.json"]
    assert "m-1.json" in caplog.text
    with pytest.raises(_bus_db.BusMessageIdConflict):
        _bus_db.enqueue_bus_db(db, recipient="gamma", sender="alpha", subject="s", body="b", msg_id="m-1")


# ------------------------------------------------------------------ F8


@pytest.mark.parametrize(
    ("pattern", "reason"),
    [
        (r"((a+))+", "nested quantifier"),
        (r"(a|a)*", "alternation"),
        (r"(a|aa)+", "alternation"),
        (r"a*a*a*a*b", "adjacent"),
        (r"(?P<x>a)(?P=x)", "backreference"),
        (r"([a-z]+)\1", "backreference"),
        (r"(?<=a)b", "lookaround"),
        (r"\w+\s*\w+", "adjacent"),
        (r"a+aa+", "adjacent"),
        (r"(a?)*", "nested quantifier"),
        (r"(?:\b)+", "empty-matching"),
        (r"(?>a+)", "unanalysable"),
        (r"a++", "unanalysable"),
        (r"(?i)A+a+", "adjacent"),
    ],
)
def test_f8_rejects_redos_bypasses(pattern: str, reason: str) -> None:
    ok, why = _schema_redos.is_redos_safe_pattern(pattern)
    assert ok is False
    assert reason in why


@pytest.mark.parametrize("pattern", [r"^[a-z0-9-]+$", r"^\d+\.\d+$", r"^[A-Z][a-z]+$", r"^v\d{1,3}$", r"^(ab)+$"])
def test_f8_accepts_ordinary_patterns(pattern: str) -> None:
    assert _schema_redos.is_redos_safe_pattern(pattern) == (True, "ok")


def test_f8_input_length_capped_before_match() -> None:
    schema = {"type": "string", "pattern": r"^[a-z]+$"}
    ok, errs = _schema_redos.validate_bounded_schema("a" * (_schema_redos.MAX_MATCH_INPUT_LEN + 1), schema)
    assert ok is False
    assert "refused before pattern match" in errs[0]
    assert _schema_redos.validate_bounded_schema("abc", schema) == (True, [])


def test_f8_static_filter_is_documented_first_filter_and_v5_guard_remains() -> None:
    assert "first filter, not a guarantee" in (_schema_redos.__doc__ or "")
    src = inspect.getsource(handoff_payloads.validate)
    assert "proc.join(timeout)" in src


# ------------------------------------------------------------------ F9


def test_f9_items_as_list_is_refused() -> None:
    with pytest.raises(NotImplementedError, match="items"):
        _schema_redos.validate_bounded_schema([1, "x"], {"type": "array", "items": [{"type": "integer"}]})


def test_f9_additional_properties_as_schema_is_refused() -> None:
    with pytest.raises(NotImplementedError, match="additionalProperties"):
        _schema_redos.validate_bounded_schema({"a": 1}, {"type": "object", "additionalProperties": {"type": "string"}})


def test_f9_enum_as_string_is_refused() -> None:
    with pytest.raises(_schema_redos.SchemaSubsetError, match="enum"):
        _schema_redos.validate_bounded_schema("adm", {"type": "string", "enum": "admin"})


def test_f9_required_as_string_is_refused() -> None:
    with pytest.raises(_schema_redos.SchemaSubsetError, match="required"):
        _schema_redos.validate_bounded_schema({"i": 1, "d": 2}, {"type": "object", "required": "id"})


@pytest.mark.parametrize(
    "schema",
    [
        {"type": "strng"},
        {"minLength": "3"},
        {"minLength": -1},
        {"maximum": True},
        {"pattern": 5},
        {"properties": []},
        {"additionalProperties": "no"},
        {"items": "x"},
    ],
)
def test_f9_wrongly_typed_keyword_values_are_refused(schema: dict[str, object]) -> None:
    with pytest.raises(_schema_redos.SchemaSubsetError):
        _schema_redos.validate_bounded_schema("x", schema)
    assert _schema_redos.schema_uses_only_supported_keywords(schema) is False


def test_f9_enum_uses_json_equality() -> None:
    ok, _ = _schema_redos.validate_bounded_schema(True, {"enum": [1]})
    assert ok is False


# ------------------------------------------------------------------ review follow-ups


@pytest.mark.parametrize(
    "pattern",
    [
        "(?i)k*K*$",  # KELVIN SIGN folds to k
        "(?i)s*ſ*$",  # LATIN SMALL LONG S folds to s
        "(?i)µ*μ*$",  # MICRO SIGN <-> GREEK MU
        "(?i)å*Å*$",  # ANGSTROM SIGN folds to a-ring
        "中*中*",  # a non-Latin-1 literal never gets an empty set
    ],
)
def test_f8_unicode_case_folding_overlaps_are_rejected(pattern: str) -> None:
    ok, why = _schema_redos.is_redos_safe_pattern(pattern)
    assert ok is False
    assert "adjacent" in why


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
@pytest.mark.parametrize("key", ["minimum", "maximum"])
def test_f9_non_finite_schema_bounds_are_refused(key: str, bad: float) -> None:
    with pytest.raises(_schema_redos.SchemaSubsetError, match="finite"):
        _schema_redos.validate_bounded_schema(1, {"type": "number", key: bad})


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_f9_non_finite_instance_numbers_fail(bad: float) -> None:
    ok, errs = _schema_redos.validate_bounded_schema(bad, {"type": "number", "minimum": 0, "maximum": 10})
    assert ok is False
    assert "non-finite" in errs[0]


def _crafted(tmp_path: Path, name: str, sql: str) -> Path:
    ws = tmp_path / "ws"
    ws.mkdir(mode=0o700)
    db = ws / name
    conn = sqlite3.connect(db)
    conn.executescript(sql)
    conn.close()
    os.chmod(db, 0o600)
    return db


def test_review_allowlist_parses_virtual_table_module(tmp_path: Path) -> None:
    sql = 'CREATE VIRTUAL TABLE fts_corpus USING rtree(id, "USING FTS5(", y);'
    assert _local_db._object_kind("table", sql) == "virtual:rtree"
    db = _crafted(tmp_path, "local.db", sql)
    with pytest.raises(UnsafeDatabasePathError, match="expected 'virtual:fts5'"):  # the message omits the planted kind
        _local_db.list_handoff_cards(db)


def test_review_allowlist_checks_object_kind(tmp_path: Path) -> None:
    db = _crafted(tmp_path, "bus.db", "CREATE TABLE idx_bus_idem_scope (a);")
    with pytest.raises(UnsafeDatabasePathError, match="expected 'index'"):
        _bus_db.list_inbox_bus_db(db, team="alpha")


def test_review_migration_creates_scoped_unique_index(tmp_path: Path) -> None:
    db = _crafted(tmp_path, "bus.db", _OLD_BUS_SCHEMA)
    with _bus_db.open_bus_db(db) as conn:
        idx = {r["name"]: r["unique"] for r in conn.execute("PRAGMA index_list(bus_messages)")}
        assert idx.get("idx_bus_idem_scope") == 1
        cols = [r["name"] for r in conn.execute("PRAGMA index_info(idx_bus_idem_scope)")]
        assert cols == ["sender", "recipient", "idempotency_key"]
        for name in idx:  # no table-wide UNIQUE(idempotency_key) survives
            cols = [r["name"] for r in conn.execute(f'PRAGMA index_info("{name}")')]
            assert cols != ["idempotency_key"]


def test_review_failed_migration_raises_schema_error_and_rolls_back(tmp_path: Path) -> None:
    db = _crafted(
        tmp_path,
        "bus.db",
        "CREATE TABLE bus_messages (id TEXT PRIMARY KEY, sender TEXT, recipient TEXT, idempotency_key TEXT UNIQUE);",
    )
    with pytest.raises(_bus_db.SchemaMigrationError, match="missing columns"):
        _bus_db.enqueue_bus_db(db, recipient="alpha", sender="beta", subject="s", body="b")
    cols = [r[1] for r in sqlite3.connect(db).execute("PRAGMA table_info(bus_messages)")]
    assert cols == ["id", "sender", "recipient", "idempotency_key"]


def test_review_drain_keeps_unsafe_database_fatal(tmp_path: Path) -> None:
    import json

    ws = tmp_path / "ws"
    ws.mkdir(mode=0o700)
    (ws / "bus.db-wal").symlink_to(tmp_path / "nowhere")
    new_dir = tmp_path / "maildir" / "gamma" / "new"
    new_dir.mkdir(parents=True)
    (new_dir / "m-1.json").write_text(json.dumps({"id": "m-1", "from": "alpha", "subject": "s", "body": "b"}))
    with pytest.raises(UnsafeDatabasePathError):
        _bus_db.drain_maildir_to_bus_db(tmp_path / "maildir", ws / "bus.db", team="gamma")


def test_review_drain_skips_invalid_sender_slug(tmp_path: Path) -> None:
    import json

    new_dir = tmp_path / "maildir" / "gamma" / "new"
    new_dir.mkdir(parents=True)
    (new_dir / "m-1.json").write_text(json.dumps({"id": "m-1", "from": "../evil", "subject": "s", "body": "b"}))
    res = _bus_db.drain_maildir_to_bus_db(tmp_path / "maildir", tmp_path / "bus.db", team="gamma")
    assert res["skipped"] == 1 and res["drained"] == 0
