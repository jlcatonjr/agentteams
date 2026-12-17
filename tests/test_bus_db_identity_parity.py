"""Phase 2 PR-5a: bus.db identity fields, claim ownership, schema 3 and the shared watermark refresh.

The parity tests run one operation sequence against the Maildir functions and the bus.db functions
and compare the outcome of every step and the envelope after it.
"""

from __future__ import annotations

import contextlib
import datetime as _dt
import json
import os
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, Iterator

import pytest

from agentteams import _bus_db, _bus_db_ops, _bus_db_schema, _coord_bus, _coord_dual, _coord_identity, _coord_notify

MSG = "20261216T000000Z-0000abcd"
REPO = Path(__file__).resolve().parents[1]
#: Timestamps each store stamps from its own clock: compared by presence only.
_CLOCK_KEYS = ("claimed_at", "last_nack_at", "not_before")
#: Known representation differences, not identity fields: bus.db never returns the first three, and
#: its ack stores the outcome as ``status`` where Maildir leaves the sender's status.
_STORE_KEYS = ("claimed_path", "idempotency_key", "lease_expires_at", "content_authority", "status")


@pytest.fixture(autouse=True)
def _plain_profile(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AGENTTEAMS_COORD_EXCLUSIVE", raising=False)
    monkeypatch.delenv("AGENTTEAMS_COORD_BACKEND", raising=False)


@contextlib.contextmanager
def _held_open(db: Path) -> Iterator[None]:
    """Keep one connection open, so no thread's close deletes the WAL sidecars another is checking."""
    conn = sqlite3.connect(db)
    try:
        conn.execute("SELECT COUNT(*) FROM bus_messages").fetchone()
        yield
    finally:
        conn.close()


@pytest.fixture
def store(tmp_path: Path) -> Path:
    path = tmp_path / "store"
    path.mkdir(mode=0o700)
    return path


# ---------------------------------------------------------------------------
# One driver per store, same method names
# ---------------------------------------------------------------------------


class _Maildir:
    def __init__(self, store: Path) -> None:
        self.bus = store / "bus"

    def enqueue(self, **kw: Any) -> None:
        path = _coord_bus.enqueue_message(self.bus, recipient="alpha", sender="beta", subject="s", body="b", **kw)
        env = json.loads(path.read_text(encoding="utf-8"))
        env["id"] = MSG
        path.unlink()
        (path.parent / f"{MSG}.json").write_text(json.dumps(env), encoding="utf-8")

    def claim(self, **kw: Any) -> Any:
        return _coord_bus.claim_message(self.bus, team="alpha", **kw)

    def ack(self, **kw: Any) -> Any:
        return bool(_coord_bus.ack_message(self.bus, team="alpha", msg_id=MSG, notify_sender=False, **kw))

    def renew(self, **kw: Any) -> Any:
        return _coord_bus.renew_lease(self.bus, team="alpha", msg_id=MSG, **kw)

    def nack(self, **kw: Any) -> Any:
        return _coord_bus.nack_message(self.bus, team="alpha", msg_id=MSG, reason="r", **kw)

    def reclaim(self, **kw: Any) -> Any:
        return _coord_bus.reclaim_expired(self.bus, team="alpha", **kw)

    def state(self) -> tuple[str, dict[str, Any]]:
        (path,) = [p for s in _bus_db.BUS_STATES for p in (self.bus / "alpha" / s).glob(f"{MSG}.json")]
        return path.parent.name, json.loads(path.read_text(encoding="utf-8"))


class _Db:
    def __init__(self, store: Path) -> None:
        self.db = store / "bus.db"

    def enqueue(self, **kw: Any) -> None:
        _bus_db.enqueue_bus_db(self.db, recipient="alpha", sender="beta", subject="s", body="b", msg_id=MSG, **kw)

    def claim(self, **kw: Any) -> Any:
        return _bus_db_ops.claim_bus_db(self.db, team="alpha", **kw)

    def ack(self, **kw: Any) -> Any:
        if not _bus_db.ack_bus_db(self.db, team="alpha", msg_id=MSG, **kw):
            raise FileNotFoundError(MSG)
        return True

    def renew(self, **kw: Any) -> Any:
        return _bus_db.renew_lease_bus_db(self.db, team="alpha", msg_id=MSG, **kw)

    def nack(self, **kw: Any) -> Any:
        return _bus_db.nack_bus_db(self.db, team="alpha", msg_id=MSG, reason="r", **kw)

    def reclaim(self, **kw: Any) -> Any:
        return _bus_db_ops.reclaim_bus_db(self.db, team="alpha", **kw)

    def state(self) -> tuple[str, dict[str, Any]]:
        with _bus_db.open_bus_db_readonly(self.db) as conn:
            row = conn.execute("SELECT * FROM bus_messages WHERE id = ?", (MSG,)).fetchone()
        return row["state"], _bus_db._row_to_envelope(row)


def _norm(env: dict[str, Any]) -> dict[str, Any]:
    out = {k: v for k, v in env.items() if k not in _STORE_KEYS and v not in (None, "", [], False)}
    out.pop("ts", None)
    return {k: "<time>" if k in _CLOCK_KEYS else v for k, v in out.items()}


def _run(driver: Any, steps: list[tuple[str, dict[str, Any]]]) -> list[Any]:
    """Run *steps*; record each outcome (or error type and text) and the envelope after it."""
    trace: list[Any] = []
    for op, kw in steps:
        try:
            getattr(driver, op)(**kw)
            outcome = "ok"
        except FileNotFoundError:
            outcome = "not-claimed"
        except ValueError as exc:
            outcome = str(exc)
        state, env = driver.state()
        trace.append((op, outcome, state, _norm(env)))
    return trace


_A1 = {"claimed_by_agent": "ops", "instance_id": "s-1"}
_LATER = {"now": _dt.datetime.now(_dt.timezone.utc) + _dt.timedelta(hours=2)}
_CALLERS: dict[str, dict[str, Any]] = {
    "anonymous": {},
    "owner": {"agent": "ops", "instance_id": "s-1"},
    "owner-instance-other-agent": {"agent": "orchestrator", "instance_id": "s-1"},
    "other-instance": {"agent": "ops", "instance_id": "s-2"},
    "other-instance-only": {"instance_id": "s-2"},
    "other-agent-only": {"agent": "security"},
    "forced-stranger": {"agent": "security", "instance_id": "s-2", "force": True},
}
_CLAIMS: dict[str, dict[str, Any]] = {
    "claim-anonymous": {},
    "claim-by-agent-and-instance": _A1,
    "claim-by-instance": {"instance_id": "s-1"},
    "claim-for-agent-filter": {"agent": "ops", "claimed_by_agent": "orchestrator", "instance_id": "s-1"},
}


@pytest.mark.parametrize("claim", _CLAIMS.values(), ids=_CLAIMS)
@pytest.mark.parametrize("caller", _CALLERS.values(), ids=_CALLERS)
@pytest.mark.parametrize("op", ["ack", "renew", "nack", "nack-permanent"])
def test_parity_owner_check_per_operation(store: Path, claim: dict, caller: dict, op: str) -> None:
    extra = {"permanent": True} if op == "nack-permanent" else {}
    steps = [("enqueue", {}), ("claim", claim), (op.split("-")[0], {**caller, **extra})]
    assert _run(_Maildir(store), steps) == _run(_Db(store), steps)


_SEQUENCES: dict[str, list[tuple[str, dict[str, Any]]]] = {
    "instances-are-stored": [("enqueue", {"from_instance": "b-1", "to_instance": "a-1", "from_agent": "x"}),
                             ("claim", _A1), ("ack", {})],
    "nack-clears-then-second-owner": [("enqueue", {}), ("claim", _A1), ("nack", _CALLERS["owner"]),
                                      ("claim", {"instance_id": "s-2"}), ("ack", _CALLERS["owner"]),
                                      ("ack", {"instance_id": "s-2"})],
    "delayed-nack": [("enqueue", {}), ("claim", _A1), ("nack", {"retry_after_seconds": 60})],
    "reclaim-keeps-owner": [("enqueue", {}), ("claim", _A1), ("reclaim", _LATER)],
    "anonymous-claim-after-reclaim": [("enqueue", {}), ("claim", _A1), ("reclaim", _LATER), ("claim", {}),
                                      ("ack", {"instance_id": "s-2"}), ("ack", {})],
    "new-owner-after-reclaim": [("enqueue", {}), ("claim", _A1), ("reclaim", _LATER),
                                ("claim", {"instance_id": "s-2"}), ("renew", _CALLERS["owner"]),
                                ("nack", {"instance_id": "s-2"})],
    "reclaim-to-dlq-keeps-owner": [("enqueue", {}), ("claim", _A1), ("reclaim", {"max_attempts": 1, **_LATER})],
    "renew-twice": [("enqueue", {}), ("claim", _A1), ("renew", _CALLERS["owner"]), ("renew", {})],
    "not-claimed": [("enqueue", {}), ("ack", {}), ("renew", {}), ("nack", _CALLERS["owner"])],
    "expired-claim-is-still-owned": [("enqueue", {}), ("claim", {**_A1, "lease_seconds": 30}),
                                     ("ack", {"instance_id": "s-2"})],
}


@pytest.mark.parametrize("steps", _SEQUENCES.values(), ids=_SEQUENCES)
def test_parity_sequences(store: Path, steps: list) -> None:
    assert _run(_Maildir(store), steps) == _run(_Db(store), steps)


def test_the_parity_trace_really_shows_owners_and_refusals(store: Path) -> None:
    """Guards the two tests above: the normalisation must not hide what they compare."""
    trace = _run(_Db(store), _SEQUENCES["new-owner-after-reclaim"])
    owners = [env.get("claimed_by") for _op, _out, _state, env in trace]
    first, second = {"agent": "ops", "instance_id": "s-1"}, {"instance_id": "s-2"}
    assert owners == [None, first, first, second, second, None]
    assert "ownership mismatch" in trace[4][1] and trace[5][1] == "ok"
    trace = _run(_Db(store.parent / "two"), _SEQUENCES["instances-are-stored"])
    assert trace[0][3]["from_instance"] == "b-1" and trace[0][3]["to_instance"] == "a-1"


# ---------------------------------------------------------------------------
# Ownership in the storage functions
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("op", ["ack", "renew", "nack"])
def test_check_and_change_share_one_write_transaction(store: Path, monkeypatch: pytest.MonkeyPatch, op: str) -> None:
    driver = _Db(store)
    driver.enqueue()
    driver.claim(**_A1)
    real, probes = _coord_identity.check_claim_owner, []

    def spy(payload: dict[str, Any], **kw: Any) -> None:
        other = sqlite3.connect(driver.db, timeout=0)
        try:
            other.execute("UPDATE bus_messages SET claimed_by = NULL")
            probes.append("written")
        except sqlite3.OperationalError as exc:
            probes.append(str(exc))
        finally:
            other.close()
        real(payload, **kw)

    monkeypatch.setattr(_coord_identity, "check_claim_owner", spy)
    getattr(driver, op)(instance_id="s-1")
    assert probes == ["database is locked"]


def test_a_refused_call_changes_nothing_and_releases_the_lock(store: Path) -> None:
    driver = _Db(store)
    driver.enqueue()
    driver.claim(**_A1)
    before = driver.state()
    for op in ("ack", "renew", "nack"):
        with pytest.raises(ValueError, match="ownership mismatch"):
            getattr(driver, op)(instance_id="s-2")
    assert driver.state() == before
    assert driver.ack(instance_id="s-1")


def test_claim_with_a_malformed_identity_claims_nothing(store: Path) -> None:
    driver = _Db(store)
    driver.enqueue()
    with pytest.raises(ValueError, match="instance_id"):
        driver.claim(instance_id="../x")
    assert driver.state()[0] == "new"


def test_malformed_instance_on_enqueue_is_refused(store: Path) -> None:
    with pytest.raises(_bus_db.InvalidEnvelopeError, match="from_instance"):
        _Db(store).enqueue(from_instance="a/b")


def test_mirror_and_drain_carry_the_identity_fields(store: Path) -> None:
    maildir, db = _Maildir(store), _Db(store)
    maildir.enqueue(from_instance="b-1", to_instance="a-1")
    maildir.claim(**_A1)
    state, env = maildir.state()
    _bus_db_ops.mirror_envelope(db.db, env, state=state)
    assert _norm(db.state()[1]) == _norm(env)
    maildir.nack()
    state, env = maildir.state()
    _bus_db_ops.mirror_envelope(db.db, env, state=state)
    assert "claimed_by" not in db.state()[1]

    drained = _Db(store / "drained")
    assert _bus_db.drain_maildir_to_bus_db(maildir.bus, drained.db, team="alpha")["drained"] == 1
    assert (drained.state()[1]["from_instance"], drained.state()[1]["to_instance"]) == ("b-1", "a-1")


@pytest.mark.parametrize("owner", ["ops", ["ops"], {"instance_id": "a/b"}])
def test_mirror_refuses_a_malformed_owner(store: Path, owner: Any) -> None:
    env = {"id": MSG, "ts": "2026-12-16T00:00:00Z", "from": "beta", "to": "alpha", "claimed_by": owner}
    with pytest.raises(_bus_db.InvalidEnvelopeError, match="claimed_by"):
        _bus_db_ops.mirror_envelope(store / "bus.db", env, state="cur")


# ---------------------------------------------------------------------------
# Schema 2 -> 3
# ---------------------------------------------------------------------------


def _make_v2(db: Path) -> None:
    """A database as schema 2 wrote it, with one pending and one claimed message."""
    conn = sqlite3.connect(db)
    cols = "".join(f", {name} {ddl}" for name, ddl in _bus_db_schema._V2_COLUMNS)
    conn.executescript(_bus_db_schema._V1_TABLE_SQL + cols + ");" + ";".join(_bus_db_schema._INDEX_STATEMENTS) + ";")
    for msg_id, state, claimed in (("m-new", "new", None), ("m-cur", "cur", "2026-12-16T00:00:00Z")):
        conn.execute(
            "INSERT INTO bus_messages (id, ts, sender, recipient, subject, body, state, created_at, updated_at,"
            " priority, claimed_at, lease_seconds, lease_expires_at)"
            " VALUES (?, 't', 'beta', 'alpha', ?, 'b', ?, 1.0, 1.0, 'high', ?, 300, 1.0)",
            (msg_id, f"subject {msg_id}", state, claimed),
        )
    conn.execute("PRAGMA user_version = 2")
    conn.commit()
    conn.close()
    os.chmod(db, 0o600)


def _dump(db: Path) -> tuple[int, list[str], list[dict[str, Any]]]:
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    try:
        cols = [r["name"] for r in conn.execute("PRAGMA table_info(bus_messages)")]
        rows = [dict(r) for r in conn.execute("SELECT * FROM bus_messages ORDER BY id")]
        return conn.execute("PRAGMA user_version").fetchone()[0], cols, rows
    finally:
        conn.close()


def test_schema_2_migrates_in_place_and_keeps_rows(store: Path) -> None:
    db = store / "bus.db"
    _make_v2(db)
    _version, cols, rows = _dump(db)
    assert "claimed_by" not in cols
    with _bus_db.open_bus_db(db):
        pass
    version, new_cols, new_rows = _dump(db)
    assert version == _bus_db.SCHEMA_VERSION == 3 and new_cols == [*cols, "claimed_by"]
    assert new_rows == [{**r, "claimed_by": None} for r in rows]
    # A claim made before the upgrade names no owner, so any caller may still finish it.
    assert _bus_db.ack_bus_db(db, team="alpha", msg_id="m-cur", agent="ops", instance_id="s-9")


def test_readonly_open_copes_with_schema_2(store: Path) -> None:
    db = store / "bus.db"
    _make_v2(db)
    before = _dump(db)
    (env,) = _bus_db.list_inbox_bus_db(db, team="alpha")
    assert env["id"] == "m-new" and "claimed_by" not in env
    assert _coord_dual.backend_diff(store / "bus", db_path=db)["compared"] == 2
    assert _dump(db) == before


def test_failed_migration_leaves_schema_2_untouched(store: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db = store / "bus.db"
    _make_v2(db)
    before = _dump(db)
    monkeypatch.setattr(_bus_db_schema, "_V3_COLUMNS", (("claimed_by", "TEXT"), ("broken", "NOT A TYPE ((((")))
    with pytest.raises(sqlite3.Error):
        _bus_db.ack_bus_db(db, team="alpha", msg_id="m-cur")
    assert _dump(db) == before


def test_claimed_by_is_in_the_envelope_column_map() -> None:
    """``stamp_claimed_by`` writes it outside ``_coord_bus``, so the source scan cannot see it."""
    payload: dict[str, Any] = {}
    _coord_identity.stamp_claimed_by(payload, agent="ops")
    assert set(payload) <= set(_bus_db.ENVELOPE_KEY_COLUMNS)


# ---------------------------------------------------------------------------
# The watermark: one lock, a growing seq, after the commit
# ---------------------------------------------------------------------------


def _mark(bus: Path) -> dict[str, Any]:
    mark = _coord_notify.read_watermark(bus, "alpha")
    assert mark is not None
    return mark


def _send(db: Path, notify: Path, **kw: Any) -> str:
    return str(_bus_db.enqueue_bus_db(db, recipient="alpha", sender="beta", subject="s", body="b",
                                      notify_dir=notify, **kw)["id"])


def test_seq_grows_across_a_purge(store: Path) -> None:
    db, bus = store / "bus.db", store / "bus"
    notify = _coord_notify.notify_dir_for(bus)
    seqs = []
    for _ in range(3):
        _send(db, notify)
        seqs.append(_mark(bus)["seq"])
    while (claimed := _bus_db_ops.claim_bus_db(db, team="alpha", notify_dir=notify)) is not None:
        seqs.append(_mark(bus)["seq"])
        assert _bus_db.ack_bus_db(db, team="alpha", msg_id=claimed["id"])
    assert _bus_db.purge_done_bus_db(db, older_than_seconds=0, now=time.time() + 60) == 3
    _send(db, notify)  # SQLite reuses rowid 1 here, so the old MAX(rowid) seq went down
    assert _dump(db)[2] and _mark(bus)["pending"] == 1
    seqs.append(_mark(bus)["seq"])
    assert seqs == sorted(set(seqs)) and len(seqs) == 7


def test_seq_grows_even_when_the_clock_does_not(store: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db, bus = store / "bus.db", store / "bus"
    notify = _coord_notify.notify_dir_for(bus)
    _send(db, notify)
    first = _mark(bus)["seq"]
    monkeypatch.setattr(_coord_notify.time, "time_ns", lambda: 0)
    _send(db, notify)
    assert _mark(bus)["seq"] == first + 1


def test_watermark_holds_counts_only(store: Path) -> None:
    notify = _coord_notify.notify_dir_for(store / "bus")
    msg_id = _send(store / "bus.db", notify, from_instance="b-1")
    raw = (notify / "alpha.json").read_text(encoding="utf-8")
    assert raw.startswith('{"pending":1,"seq":') and set(json.loads(raw)) == {"pending", "seq"}
    assert msg_id not in raw and "b-1" not in raw


def _record_writes(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    seqs: list[int] = []
    real: Callable[..., Path] = _bus_db.write_notify_watermark

    def spy(notify_dir: Path, *, team: str, pending: int, seq: int) -> Path:
        time.sleep(0.002)  # widen the window an unlocked writer would race in
        path = real(notify_dir, team=team, pending=pending, seq=seq)
        seqs.append(seq)
        return path

    monkeypatch.setattr(_bus_db, "write_notify_watermark", spy)
    return seqs


def test_concurrent_threads_write_in_seq_order(store: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db, bus = store / "bus.db", store / "bus"
    notify = _coord_notify.notify_dir_for(bus)
    _send(db, notify)  # create the database once, before the race
    seqs, errors = _record_writes(monkeypatch), []

    def work(kind: int) -> None:
        try:
            for _ in range(5):
                if kind % 2:
                    _send(db, notify)
                else:  # a Maildir writer on the same watermark file
                    _coord_notify.refresh_maildir_watermark(bus, "alpha")
        except (OSError, ValueError, sqlite3.Error) as exc:  # reported by the assert below
            errors.append(exc)

    threads = [threading.Thread(target=work, args=(i,)) for i in range(6)]
    with _held_open(db):
        for t in threads:
            t.start()
        for t in threads:
            t.join(60)
    assert not errors and len(seqs) == 30
    assert seqs == sorted(set(seqs)), "a watermark write landed out of order"
    _send(db, notify)
    assert _mark(bus)["pending"] == 17


def test_concurrent_processes_never_write_seq_backwards(store: Path) -> None:
    """The lock is an OS lock, so it also orders writers in different processes."""
    bus = store / "bus"
    notify = _coord_notify.notify_dir_for(bus)
    _coord_notify.refresh_watermark(notify, "alpha", lambda: 0)
    code = (
        "import sys\nfrom pathlib import Path\nfrom agentteams import _coord_notify as n\n"
        "for _ in range(50):\n"
        "    n.refresh_watermark(Path(sys.argv[1]), 'alpha', lambda: 1 + (n._read_watermark_file("
        "Path(sys.argv[1]) / 'alpha.json') or {'pending': 0})['pending'])\n"
    )
    env = {**os.environ, "PYTHONPATH": str(REPO)}
    procs = [subprocess.Popen([sys.executable, "-c", code, str(notify)], env=env) for _ in range(4)]
    seqs = []
    while any(p.poll() is None for p in procs):
        seqs.append(_mark(bus)["seq"])
        time.sleep(0.001)
    assert [p.returncode for p in procs] == [0] * 4
    assert seqs == sorted(seqs)
    assert _mark(bus)["pending"] == 200  # a read-then-write outside the lock would lose some


def test_bus_db_waits_for_the_maildir_lock_after_committing(store: Path) -> None:
    db, bus = store / "bus.db", store / "bus"
    notify = _coord_notify.notify_dir_for(bus)
    _send(db, notify)
    before = _mark(bus)
    with _held_open(db), _coord_notify._team_lock(notify, "alpha"):  # the lock refresh_maildir_watermark takes
        writer = threading.Thread(target=_send, args=(db, notify))
        writer.start()
        deadline = time.monotonic() + 10
        while len(_bus_db.list_inbox_bus_db(db, team="alpha")) < 2 and time.monotonic() < deadline:
            time.sleep(0.01)
        assert len(_bus_db.list_inbox_bus_db(db, team="alpha")) == 2  # committed before the lock was free
        assert writer.is_alive() and _mark(bus) == before
    writer.join(10)
    assert _mark(bus)["pending"] == 2


def test_a_failed_refresh_keeps_the_claim_and_drops_the_watermark(
    store: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    db, bus = store / "bus.db", store / "bus"
    notify = _coord_notify.notify_dir_for(bus)
    _send(db, notify)

    def boom(*_a: object, **_k: object) -> Path:
        raise OSError("disk full")

    monkeypatch.setattr(_bus_db, "write_notify_watermark", boom)
    assert _bus_db_ops.claim_bus_db(db, team="alpha", notify_dir=notify) is not None
    assert not (notify / "alpha.json").exists() and "not refreshed" in caplog.text


# ---------------------------------------------------------------------------
# Processes racing on the same claims
# ---------------------------------------------------------------------------

_RACER = """
import json, random, sys, time
from pathlib import Path
from agentteams import _bus_db
db, notify, go, instance, ids = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4], sys.argv[5:]
owner = instance == "s-1"
write = _bus_db.write_notify_watermark


def slow_write(*args, **kwargs):
    time.sleep(random.random() / 300)  # widens the count-to-write window, which the team lock must cover
    return write(*args, **kwargs)


_bus_db.write_notify_watermark = slow_write
while not go.exists():
    time.sleep(0.001)
out = []
for i, mid in enumerate(ids):
    held = i % 2 == 1  # owners only renew a held claim, so the intruders always meet it still claimed
    ops = ["renew"] if owner and held else ["renew", "ack"]
    random.shuffle(ops)
    for op in ops:
        try:
            if op == "ack":
                got = "true" if _bus_db.ack_bus_db(db, team="alpha", msg_id=mid, agent="ops", instance_id=instance) \\
                    else "false"
            else:
                _bus_db.renew_lease_bus_db(db, team="alpha", msg_id=mid, agent="ops", instance_id=instance)
                got = "true"
        except _bus_db.BusMessageNotClaimed:
            got = "not-claimed"
        except ValueError as exc:
            got = "refused" if "Lease ownership mismatch" in str(exc) else "error: " + str(exc)
        out.append([mid, op, got])
    for _ in range(2):
        _bus_db.enqueue_bus_db(db, recipient="alpha", sender="beta", subject="s", body="b", notify_dir=notify)
print(json.dumps(out))
"""


def test_processes_racing_on_one_claim_keep_the_owner_and_the_watermark(store: Path) -> None:
    """Two owner processes and two other instances ack and renew the same claims at once.

    Exactly one ack per contested claim succeeds, always the owner's; the other instances are refused
    every time and change nothing; the watermark that the same processes refresh never goes back.
    """
    db, bus = store / "bus.db", store / "bus"
    notify = _coord_notify.notify_dir_for(bus)
    ids = []
    for _ in range(16):
        _send(db, None)
        claimed = _bus_db_ops.claim_bus_db(db, team="alpha", **_A1)
        assert claimed is not None
        ids.append(str(claimed["id"]))
    _coord_notify.refresh_watermark(notify, "alpha", lambda: 0)
    go = store / "go"
    env = {**os.environ, "PYTHONPATH": str(REPO)}
    instances = ["s-1", "s-2", "s-1", "s-2"]
    procs = [subprocess.Popen([sys.executable, "-c", _RACER, str(db), str(notify), str(go), inst, *ids],
                              env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
             for inst in instances]
    go.touch()
    seqs = []
    deadline = time.monotonic() + 60
    while any(p.poll() is None for p in procs) and time.monotonic() < deadline:
        seqs.append(_mark(bus)["seq"])  # a failed refresh removes the watermark, which fails here
        time.sleep(0.0005)
    outputs = [p.communicate(timeout=10) for p in procs]
    assert [p.returncode for p in procs] == [0] * 4, [err[-2000:] for _, err in outputs]
    seqs.append(_mark(bus)["seq"])
    assert seqs == sorted(seqs) and seqs[-1] > seqs[0]
    assert _mark(bus)["pending"] == 4 * 2 * len(ids)  # every process enqueued twice per claim

    results = [(inst, *row) for inst, (out, _) in zip(instances, outputs) for row in json.loads(out)]
    assert not [r for r in results if r[3].startswith("error")]
    intruder = {(op, got) for inst, _, op, got in results if inst == "s-2"}
    assert intruder <= {("ack", "refused"), ("renew", "refused"), ("ack", "false"), ("renew", "not-claimed")}
    owners = sum(1 for inst, _, op, got in results if inst == "s-1" and op == "renew" and got == "true")
    assert owners > 0
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    try:
        for i, mid in enumerate(ids):
            row = conn.execute("SELECT state, claimed_by, lease_renewals FROM bus_messages WHERE id = ?",
                               (mid,)).fetchone()
            assert json.loads(row["claimed_by"])["instance_id"] == "s-1"
            renewed = sum(1 for inst, m, op, got in results if m == mid and op == "renew" and got == "true")
            assert row["lease_renewals"] == renewed  # a refused renew changed nothing
            acks = [inst for inst, m, op, got in results if m == mid and op == "ack" and got == "true"]
            if i % 2:
                assert row["state"] == "cur" and acks == []
                assert ("s-2", mid, "ack", "refused") in results and ("s-2", mid, "renew", "refused") in results
            else:
                assert row["state"] == "done" and acks == ["s-1"]
    finally:
        conn.close()
