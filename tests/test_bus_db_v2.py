"""bus.db Protocol v2 schema (Phase 2 PR-1): columns, migration, enc_version 2, nack/renew/expire, drain, parity."""

from __future__ import annotations

import ast
import base64
import datetime as _dt
import hashlib
import inspect
import json
import os
import sqlite3
from pathlib import Path

import pytest

from agentteams import _bus_db, _bus_db_schema, _coord_bus

_SHA = "a" * 64
_NOW = _dt.datetime(2026, 12, 15, 12, 0, 0, tzinfo=_dt.timezone.utc)

# The bus.db shape shipped in 1.5.x (post-#735 hardening, before Protocol v2).
_V15_SCHEMA = """
CREATE TABLE bus_messages (
    id TEXT PRIMARY KEY, ts TEXT NOT NULL, sender TEXT NOT NULL, recipient TEXT NOT NULL,
    subject TEXT NOT NULL, body TEXT NOT NULL, handoff_id TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'open', directive_id TEXT NOT NULL DEFAULT '',
    idempotency_key TEXT, encryption_json TEXT, state TEXT NOT NULL DEFAULT 'new',
    attempt INTEGER NOT NULL DEFAULT 0, lease_expires_at REAL,
    created_at REAL NOT NULL, updated_at REAL NOT NULL
);
CREATE INDEX idx_bus_recipient_state ON bus_messages (recipient, state, created_at);
CREATE UNIQUE INDEX idx_bus_idem_scope ON bus_messages (sender, recipient, idempotency_key);
INSERT INTO bus_messages (id, ts, sender, recipient, subject, body, state, created_at, updated_at)
VALUES ('20261201T000000Z-0000aaaa', '2026-12-01T00:00:00Z', 'beta', 'alpha', 'old', 'b', 'new', 1.0, 1.0);
"""


def _ct(data: bytes = b"\x01\x02ciphertext", ver: int | None = None) -> dict[str, object]:
    block: dict[str, object] = {
        "alg": "PQ-HPKE",
        "ciphertext_b64": base64.b64encode(data).decode("ascii"),
        "ciphertext_sha256": hashlib.sha256(data).hexdigest(),
    }
    if ver is not None:
        block["enc_version"] = ver
    return block


def _columns(db: Path) -> set[str]:
    conn = sqlite3.connect(db)
    try:
        return {r[1] for r in conn.execute("PRAGMA table_info(bus_messages)")}
    finally:
        conn.close()


def _state(db: Path, msg_id: str) -> sqlite3.Row:
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    try:
        return conn.execute("SELECT * FROM bus_messages WHERE id = ?", (msg_id,)).fetchone()
    finally:
        conn.close()


# --- parity ---------------------------------------------------------------------------------


def _maildir_envelope_keys() -> set[str]:
    """Every key ``_coord_bus`` writes into a Maildir envelope (dict literals + ``x["k"] =``)."""
    tree = ast.parse(inspect.getsource(_coord_bus))
    keys: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "enqueue_message":
            for sub in ast.walk(node):
                if isinstance(sub, ast.Dict):
                    keys |= {k.value for k in sub.keys if isinstance(k, ast.Constant) and isinstance(k.value, str)}
        if isinstance(node, ast.Assign):
            for tgt in node.targets:
                if (
                    isinstance(tgt, ast.Subscript)
                    and isinstance(tgt.value, ast.Name)
                    and tgt.value.id in {"payload", "envelope"}
                    and isinstance(tgt.slice, ast.Constant)
                ):
                    keys.add(tgt.slice.value)
    return keys


def test_parity_every_maildir_envelope_key_has_a_bus_db_column(tmp_path: Path) -> None:
    keys = _maildir_envelope_keys()
    assert {"correlation_id", "expires_at", "not_before", "dlq_reason", "enc_version"} <= keys  # scan sanity
    unmapped = sorted(keys - set(_bus_db.ENVELOPE_KEY_COLUMNS))
    assert not unmapped, f"Maildir envelope keys with no bus.db column: {unmapped}"
    db = tmp_path / "bus.db"
    _bus_db.enqueue_bus_db(db, recipient="alpha", sender="beta", subject="s", body="b")
    cols = _columns(db)
    missing = sorted(c for c in _bus_db.ENVELOPE_KEY_COLUMNS.values() if c and c not in cols)
    assert not missing, f"ENVELOPE_KEY_COLUMNS names columns bus.db lacks: {missing}"


def test_parity_scan_catches_an_unmapped_key() -> None:
    trimmed = dict(_bus_db.ENVELOPE_KEY_COLUMNS)
    trimmed.pop("priority")
    assert "priority" in _maildir_envelope_keys() - set(trimmed)


def test_roundtrip_v2_fields_match_maildir(tmp_path: Path) -> None:
    kwargs = {
        "correlation_id": "corr-1", "in_reply_to": "20261201T000000Z-0000aaaa", "message_type": "query",
        "priority": "high", "expires_at": "2099-01-01T00:00:00Z", "to_agent": "orchestrator",
        "from_agent": "git-operations", "artifacts": [{"path": "~/x/y.md", "sha256": _SHA}],
    }
    path = _coord_bus.enqueue_message(tmp_path / "bus", recipient="alpha", sender="beta", subject="s", body="b", **kwargs)
    maildir = json.loads(path.read_text(encoding="utf-8"))
    db = tmp_path / "bus.db"
    _bus_db.enqueue_bus_db(db, recipient="alpha", sender="beta", subject="s", body="b", **kwargs)
    (env,) = _bus_db.list_inbox_bus_db(db, team="alpha")
    for key in (*kwargs, "from", "to", "subject", "body", "status", "handoff_id"):
        assert env[key] == maildir[key], key


# --- schema and migration -------------------------------------------------------------------


def test_fresh_schema_has_v2_columns_indexes_and_version(tmp_path: Path) -> None:
    db = tmp_path / "bus.db"
    _bus_db.enqueue_bus_db(db, recipient="alpha", sender="beta", subject="s", body="b")
    assert {name for name, _ in _bus_db_schema._V2_COLUMNS} <= _columns(db)
    conn = sqlite3.connect(db)
    names = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'")}
    assert {"idx_bus_not_before", "idx_bus_expires_at"} <= names
    assert conn.execute("PRAGMA user_version").fetchone()[0] == _bus_db.SCHEMA_VERSION == 3
    conn.close()
    assert "dlq" in _bus_db.BUS_STATES


def test_upgrade_1_5_x_bus_db_in_place(tmp_path: Path) -> None:
    db = tmp_path / "bus.db"
    conn = sqlite3.connect(db)
    conn.executescript(_V15_SCHEMA)
    conn.close()
    os.chmod(db, 0o600)
    # A read-only reader on the not-yet-migrated file still works and changes nothing.
    (old,) = _bus_db.list_inbox_bus_db(db, team="alpha")
    assert old["subject"] == "old" and "priority" not in old
    assert "priority" not in _columns(db)
    _bus_db.enqueue_bus_db(db, recipient="alpha", sender="beta", subject="new", body="b", priority="urgent")
    assert {name for name, _ in _bus_db_schema._V2_COLUMNS} <= _columns(db)
    row = _state(db, "20261201T000000Z-0000aaaa")
    assert (row["subject"], row["priority"], row["is_ack_reply"], row["expires_at"]) == ("old", "", 0, None)
    assert _bus_db.claim_next_bus_db(db, team="alpha")["subject"] == "new"  # urgent first
    assert _bus_db.claim_next_bus_db(db, team="alpha")["subject"] == "old"


def test_upgrade_pre_hardening_global_idem_and_v1_columns_together(tmp_path: Path) -> None:
    db = tmp_path / "bus.db"
    conn = sqlite3.connect(db)
    conn.executescript(_V15_SCHEMA.replace(
        "CREATE UNIQUE INDEX idx_bus_idem_scope ON bus_messages (sender, recipient, idempotency_key);",
        "CREATE UNIQUE INDEX idx_bus_idem_scope ON bus_messages (idempotency_key);",
    ))
    conn.close()
    os.chmod(db, 0o600)
    _bus_db.enqueue_bus_db(db, recipient="alpha", sender="beta", subject="s", body="b", idempotency_key="k")
    _bus_db.enqueue_bus_db(db, recipient="alpha", sender="gamma", subject="s", body="b", idempotency_key="k")
    assert len(_bus_db.list_inbox_bus_db(db, team="alpha")) == 3
    assert {name for name, _ in _bus_db_schema._V2_COLUMNS} <= _columns(db)


def test_migration_failure_rolls_back_every_column(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db = tmp_path / "bus.db"
    conn = sqlite3.connect(db)
    conn.executescript(_V15_SCHEMA)
    conn.close()
    os.chmod(db, 0o600)
    bad = (*_bus_db_schema._V2_COLUMNS[:3], ("broken", "NOT A TYPE (((("))
    monkeypatch.setattr(_bus_db_schema, "_V2_COLUMNS", bad)
    with pytest.raises(sqlite3.Error):
        _bus_db.enqueue_bus_db(db, recipient="alpha", sender="beta", subject="s", body="b")
    assert "correlation_id" not in _columns(db)


# --- encryption -----------------------------------------------------------------------------


def test_enc_version_1_2_and_3_accepted_others_refused() -> None:
    assert _bus_db.validate_encrypted_envelope(_ct(), "") == 1
    assert _bus_db.validate_encrypted_envelope(_ct(ver=1), "") == 1
    assert _bus_db.validate_encrypted_envelope(_ct(ver=2), "", routing={"priority": "high"}) == 2
    assert _bus_db.validate_encrypted_envelope(_ct(ver=3), "", routing={"priority": "high"}) == 3
    for ver in (0, 4, True, "2", 2.0, 1.0):
        with pytest.raises(_bus_db.InvalidEnvelopeError, match="enc_version"):
            _bus_db.validate_encrypted_envelope(_ct(ver=ver), "")  # type: ignore[arg-type]


def test_v1_block_with_v2_routing_fields_refused(tmp_path: Path) -> None:
    with pytest.raises(_bus_db.InvalidEnvelopeError, match="routing"):
        _bus_db.enqueue_bus_db(
            tmp_path / "bus.db", recipient="alpha", sender="beta", subject="s", body="",
            encryption=_ct(ver=1), correlation_id="c1",
        )


def test_v2_encrypted_row_is_ciphertext_only_with_aad_fields_verbatim(tmp_path: Path) -> None:
    db = tmp_path / "bus.db"
    _bus_db.enqueue_bus_db(
        db, recipient="alpha", sender="beta", subject="Q3 layoffs", body="", encryption=_ct(ver=2),
        enc_version=2, msg_id="m-enc", ts="2026-12-15T10:00:00Z", priority="high",
        expires_at="2099-01-01T00:00:00Z",
    )
    row = _state(db, "m-enc")
    assert (row["subject"], row["body"], row["enc_version"], row["ts"]) == ("[encrypted]", "", 2, "2026-12-15T10:00:00Z")
    assert b"Q3 layoffs" not in db.read_bytes()
    with pytest.raises(_bus_db.InvalidEnvelopeError, match="AAD-bound"):
        _bus_db.enqueue_bus_db(
            db, recipient="alpha", sender="beta", subject="s", body="", encryption=_ct(b"x", ver=2),
            msg_id="m-x", ts="2026-12-15T10:00:00Z", expires_at="2099-01-01T00:00:00+00:00",
        )
    with pytest.raises(_bus_db.InvalidEnvelopeError, match="enc_version"):
        _bus_db.enqueue_bus_db(
            db, recipient="alpha", sender="beta", subject="s", body="", encryption=_ct(b"y", ver=2), enc_version=1,
            priority="low", msg_id="m-y", ts="2026-12-15T10:00:00Z",
        )


def test_invalid_v2_fields_raise_invalid_envelope(tmp_path: Path) -> None:
    db = tmp_path / "bus.db"
    for bad in ({"priority": "asap"}, {"message_type": "nope"}, {"expires_at": "tomorrow"},
                {"in_reply_to": "../x"}, {"artifacts": [{"path": "/etc/passwd", "sha256": _SHA}]}):
        with pytest.raises(_bus_db.InvalidEnvelopeError):
            _bus_db.enqueue_bus_db(db, recipient="alpha", sender="beta", subject="s", body="b", **bad)


# --- claim / nack / renew / expire ----------------------------------------------------------


def test_claim_skips_future_not_before_and_expired(tmp_path: Path) -> None:
    db = tmp_path / "bus.db"
    _bus_db.enqueue_bus_db(db, recipient="alpha", sender="beta", subject="later", body="b", not_before="2099-01-01T00:00:00Z")
    _bus_db.enqueue_bus_db(db, recipient="alpha", sender="beta", subject="gone", body="b", expires_at="2000-01-01T00:00:00Z")
    assert _bus_db.claim_next_bus_db(db, team="alpha") is None
    _bus_db.enqueue_bus_db(db, recipient="alpha", sender="beta", subject="low", body="b", priority="low")
    _bus_db.enqueue_bus_db(db, recipient="alpha", sender="beta", subject="normal", body="b")
    claimed = _bus_db.claim_next_bus_db(db, team="alpha")
    assert claimed["subject"] == "normal" and claimed["lease_seconds"] == 300 and claimed["claimed_at"]


def test_nack_requeues_with_not_before(tmp_path: Path) -> None:
    db = tmp_path / "bus.db"
    mid = _bus_db.enqueue_bus_db(db, recipient="alpha", sender="beta", subject="s", body="b")["id"]
    _bus_db.claim_next_bus_db(db, team="alpha")
    res = _bus_db.nack_bus_db(db, team="alpha", msg_id=mid, reason="busy", retry_after_seconds=60, now=_NOW)
    assert res == {"id": mid, "team": "alpha", "action": "requeued", "reason": "busy", "not_before": "2026-12-15T12:01:00Z"}
    row = _state(db, mid)
    assert (row["state"], row["last_nack_reason"], row["claimed_at"], row["lease_expires_at"]) == ("new", "busy", None, None)
    with pytest.raises(_bus_db.BusMessageNotClaimed):
        _bus_db.nack_bus_db(db, team="alpha", msg_id=mid, reason="again")
    for bad in ({"reason": ""}, {"reason": "x" * 501}, {"reason": "r", "retry_after_seconds": -1},
                {"reason": "r", "retry_after_seconds": True}):
        with pytest.raises(ValueError):
            _bus_db.nack_bus_db(db, team="alpha", msg_id=mid, **bad)  # type: ignore[arg-type]


def test_permanent_nack_dead_letters_and_bounces_once(tmp_path: Path) -> None:
    db = tmp_path / "bus.db"
    mid = _bus_db.enqueue_bus_db(db, recipient="alpha", sender="beta", subject="s", body="b", correlation_id="c9")["id"]
    _bus_db.claim_next_bus_db(db, team="alpha")
    res = _bus_db.nack_bus_db(db, team="alpha", msg_id=mid, reason="bad input", permanent=True)
    assert res["action"] == "dlq" and res["bounced_to"] == "beta"
    assert (_state(db, mid)["state"], _state(db, mid)["dlq_reason"]) == ("dlq", "permanent-nack: bad input")
    (bounce,) = _bus_db.list_inbox_bus_db(db, team="beta")
    assert (bounce["message_type"], bounce["in_reply_to"], bounce["correlation_id"]) == ("dlq-bounce", mid, "c9")
    # A bounce is never bounced again (loop-proof).
    _bus_db.claim_next_bus_db(db, team="beta")
    again = _bus_db.nack_bus_db(db, team="beta", msg_id=bounce["id"], reason="x", permanent=True)
    assert again["bounced_to"] is None


def test_renew_lease(tmp_path: Path) -> None:
    db = tmp_path / "bus.db"
    mid = _bus_db.enqueue_bus_db(db, recipient="alpha", sender="beta", subject="s", body="b")["id"]
    with pytest.raises(_bus_db.BusMessageNotClaimed):
        _bus_db.renew_lease_bus_db(db, team="alpha", msg_id=mid)
    _bus_db.claim_next_bus_db(db, team="alpha")
    res = _bus_db.renew_lease_bus_db(db, team="alpha", msg_id=mid, extend_seconds=600, now=_NOW)
    assert res["lease_expires_at"] == "2026-12-15T12:10:00Z" and res["lease_renewals"] == 1
    assert _bus_db.renew_lease_bus_db(db, team="alpha", msg_id=mid, now=_NOW)["lease_renewals"] == 2
    for bad in (29, 3601, True):
        with pytest.raises(ValueError):
            _bus_db.renew_lease_bus_db(db, team="alpha", msg_id=mid, extend_seconds=bad)
    with pytest.raises(_bus_db.BusMessageNotClaimed):
        _bus_db.renew_lease_bus_db(db, team="gamma", msg_id=mid)


def test_expire_dead_letters_past_ttl_and_skips_ack_replies(tmp_path: Path) -> None:
    db = tmp_path / "bus.db"
    assert _bus_db.expire_bus_db(db, team="alpha") == {"expired": [], "bounced": []}
    assert not db.exists()  # C4-style: nothing created when nothing exists
    gone = _bus_db.enqueue_bus_db(db, recipient="alpha", sender="beta", subject="s", body="b", expires_at="2026-12-15T11:00:00Z")["id"]
    ack = _bus_db.enqueue_bus_db(db, recipient="alpha", sender="beta", subject="r", body="b", expires_at="2026-12-15T11:00:00Z", is_ack_reply=True)["id"]
    live = _bus_db.enqueue_bus_db(db, recipient="alpha", sender="beta", subject="s", body="b", expires_at="2026-12-15T13:00:00Z")["id"]
    res = _bus_db.expire_bus_db(db, team="alpha", now=_NOW)
    assert sorted(res["expired"]) == sorted([gone, ack])
    assert [b["bounced_to"] for b in res["bounced"]] == ["beta"]
    assert _state(db, gone)["dlq_reason"] == "ttl-expired" and _state(db, live)["state"] == "new"


# --- drain ----------------------------------------------------------------------------------


def test_drain_carries_v2_fields(tmp_path: Path) -> None:
    bus = tmp_path / "bus"
    path = _coord_bus.enqueue_message(
        bus, recipient="alpha", sender="beta", subject="s", body="b", correlation_id="c1", in_reply_to="m0",
        message_type="proposal", priority="urgent", expires_at="2099-01-01T00:00:00Z", is_ack_reply=True,
        to_agent="orchestrator", from_agent="security", artifacts=[{"path": "~/a.md", "sha256": _SHA}],
    )
    maildir = json.loads(path.read_text(encoding="utf-8"))
    db = tmp_path / "bus.db"
    assert _bus_db.drain_maildir_to_bus_db(bus, db, team="alpha") == {"team": "alpha", "drained": 1, "skipped": 0}
    (env,) = _bus_db.list_inbox_bus_db(db, team="alpha")
    for key in ("id", "ts", "correlation_id", "in_reply_to", "message_type", "priority", "expires_at",
                "is_ack_reply", "to_agent", "from_agent", "artifacts"):
        assert env[key] == maildir[key], key


def test_drain_skips_invalid_v2_envelope_and_continues(tmp_path: Path) -> None:
    new = tmp_path / "bus" / "alpha" / "new"
    new.mkdir(parents=True)
    (new / "a.json").write_text(json.dumps({"id": "a", "from": "beta", "subject": "s", "priority": "asap"}))
    (new / "b.json").write_text(json.dumps({"id": "b", "from": "beta", "subject": "s", "not_before": "2026-12-15T10:00:00Z"}))
    (new / "c.json").write_text(json.dumps({"id": "c", "from": "beta", "encryption": _ct(ver=1), "correlation_id": "x"}))
    res = _bus_db.drain_maildir_to_bus_db(tmp_path / "bus", tmp_path / "bus.db", team="alpha")
    assert (res["drained"], res["skipped"]) == (1, 2)
    assert sorted(p.name for p in new.iterdir()) == ["a.json", "c.json"]
    assert _state(tmp_path / "bus.db", "b")["not_before"] == "2026-12-15T10:00:00Z"


# --- @security CONDITIONAL PASS follow-ups (#774) -----------------------------------------------

_ENC_KW = {"recipient": "alpha", "sender": "beta", "subject": "s", "body": ""}


@pytest.mark.parametrize("missing", ["msg_id", "ts"])
def test_encrypted_row_never_generates_aad_bound_id_or_ts(tmp_path: Path, missing: str) -> None:
    kw = {"msg_id": "m-1", "ts": "2026-12-15T10:00:00Z"}
    kw.pop(missing)
    with pytest.raises(_bus_db.InvalidEnvelopeError, match="AAD-bound id and ts"):
        _bus_db.enqueue_bus_db(tmp_path / "bus.db", encryption=_ct(ver=2), **_ENC_KW, **kw)


def test_plaintext_row_still_generates_id_and_ts(tmp_path: Path) -> None:
    db = tmp_path / "bus.db"
    mid = _bus_db.enqueue_bus_db(db, recipient="alpha", sender="beta", subject="s", body="b")["id"]
    assert mid and _state(db, mid)["ts"]


@pytest.mark.parametrize("field,value", [("message_type", " query"), ("priority", "high "), ("priority", "\tlow")])
def test_encrypted_row_refuses_unstripped_aad_bound_enum(tmp_path: Path, field: str, value: str) -> None:
    with pytest.raises(_bus_db.InvalidEnvelopeError, match="verbatim"):
        _bus_db.enqueue_bus_db(
            tmp_path / "bus.db", encryption=_ct(ver=2), msg_id="m-1", ts="2026-12-15T10:00:00Z",
            **_ENC_KW, **{field: value},
        )


def test_plaintext_row_still_strips_enums(tmp_path: Path) -> None:
    db = tmp_path / "bus.db"
    mid = _bus_db.enqueue_bus_db(db, recipient="alpha", sender="beta", subject="s", body="b",
                                 message_type=" query", priority="high ")["id"]
    assert (_state(db, mid)["message_type"], _state(db, mid)["priority"]) == ("query", "high")


@pytest.mark.parametrize("ver", [True, 2.0, 1.0, "2"])
def test_envelope_enc_version_rejects_bool_float_and_str(tmp_path: Path, ver: object) -> None:
    with pytest.raises(_bus_db.InvalidEnvelopeError, match="enc_version"):
        _bus_db.enqueue_bus_db(
            tmp_path / "bus.db", encryption=_ct(ver=2), enc_version=ver, msg_id="m-1",  # type: ignore[arg-type]
            ts="2026-12-15T10:00:00Z", priority="high", **_ENC_KW,
        )


def test_watermark_refuses_off_posix(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from agentteams import _local_db

    monkeypatch.setattr(_local_db.os, "name", "nt")
    with pytest.raises(_local_db.UnsafeDatabasePathError):
        _bus_db.write_notify_watermark(tmp_path / "notify", team="alpha", pending=1, seq=1)
    assert not (tmp_path / "notify").exists()


@pytest.mark.parametrize(
    "kw",
    [
        {"msg_id": " m-1"},
        {"msg_id": "m-1\n"},
        {"correlation_id": "c1 "},
        {"in_reply_to": "\tm-0"},
        {"expires_at": " 2099-01-01T00:00:00Z"},
        {"expires_at": "2099-01-01T00:00:00Z\n"},
    ],
)
def test_encrypted_row_refuses_padded_aad_bound_ids_and_expiry(tmp_path: Path, kw: dict[str, str]) -> None:
    args = {"msg_id": "m-1", "ts": "2026-12-15T10:00:00Z", "priority": "high", **kw}
    with pytest.raises(_bus_db.InvalidEnvelopeError, match="AAD-bound"):
        _bus_db.enqueue_bus_db(tmp_path / "bus.db", encryption=_ct(ver=2), **_ENC_KW, **args)


def test_plaintext_row_still_strips_ids_and_expiry(tmp_path: Path) -> None:
    db = tmp_path / "bus.db"
    _bus_db.enqueue_bus_db(db, recipient="alpha", sender="beta", subject="s", body="b", msg_id=" m-1 ",
                           correlation_id=" c1", in_reply_to="m-0 ", expires_at=" 2099-01-01T00:00:00Z ")
    row = _state(db, "m-1")
    assert (row["correlation_id"], row["in_reply_to"], row["expires_at"]) == ("c1", "m-0", "2099-01-01T00:00:00Z")


@pytest.mark.parametrize("ver", [1, 2])
@pytest.mark.parametrize(
    "v3_kw",
    [
        {"to_agent": "orchestrator"},
        {"from_agent": "security"},
        {"to_instance": "inst-1"},
        {"from_instance": "inst-2"},
        {"artifacts": [{"path": "~/a.md", "sha256": _SHA}]},
    ],
)
def test_v1_and_v2_refuse_unauthenticated_v3_fields(tmp_path: Path, ver: int, v3_kw: dict[str, object]) -> None:
    with pytest.raises(_bus_db.InvalidEnvelopeError, match="expected enc_version 3"):
        _bus_db.enqueue_bus_db(
            tmp_path / "bus.db", encryption=_ct(ver=ver), msg_id="m-1",
            ts="2026-12-15T10:00:00Z", **_ENC_KW, **v3_kw,  # type: ignore[arg-type]
        )
