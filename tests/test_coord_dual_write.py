"""Dual-write (Phase 2 PR-3): mirror failures, --backend-diff, the purge tick, C1/C3/C8, watermark hardening."""

from __future__ import annotations

import datetime as _dt
import json
import logging
import os
import sqlite3
import threading
import time
from pathlib import Path

import pytest

from agentteams import _bus_db, _coord_backend, _coord_dual, _local_db, coord, coord_daemon
from agentteams._coord_dual import DualBackend


def _private(path: Path) -> Path:
    missing = [p for p in (path, *path.parents) if not p.exists()]
    for p in reversed(missing):
        p.mkdir(mode=0o700)
        os.chmod(p, 0o700)
    return path


@pytest.fixture
def store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.delenv("AGENTTEAMS_COORD_EXCLUSIVE", raising=False)
    monkeypatch.setenv("AGENTTEAMS_COORD_BACKEND", "dual")
    return _private(tmp_path / "store")


def _dual(store: Path, team: str) -> DualBackend:
    backend = _coord_backend.get_backend(store / "bus", team)
    assert isinstance(backend, DualBackend)
    return backend


# ---------------------------------------------------------------------------
# A mirror failure never fails the Maildir operation
# ---------------------------------------------------------------------------


def test_mirror_failure_is_logged_counted_and_maildir_succeeds(
    store: Path, caplog: pytest.LogCaptureFixture
) -> None:
    locked = _private(store / "locked")
    os.chmod(locked, 0o500)  # bus.db cannot be created here
    try:
        beta = DualBackend(store / "bus", "beta", db_path=locked / "bus.db")
        before = _coord_dual.mirror_failures().get("enqueue", 0)
        with caplog.at_level(logging.WARNING, logger="agentteams._coord_dual"):
            env = beta.enqueue(recipient="alpha", subject="s", body="b")
        assert (store / "bus" / "alpha" / "new" / f"{env['id']}.json").is_file()
        assert beta.mirror_failures == 1
        assert _coord_dual.mirror_failures()["enqueue"] == before + 1
        assert "Maildir unaffected" in caplog.text and env["id"] in caplog.text
        assert not (locked / "bus.db").exists()
        # Reads come from Maildir, so the message is still delivered.
        alpha = DualBackend(store / "bus", "alpha", db_path=locked / "bus.db")
        assert [e["id"] for e in alpha.inbox()] == [env["id"]]
        claimed = alpha.claim(lease_seconds=60)
        assert claimed is not None and alpha.mirror_failures == 1
    finally:
        os.chmod(locked, 0o700)


def test_a_later_mirror_repairs_an_earlier_failure(store: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from agentteams import _bus_db_ops

    beta = _dual(store, "beta")
    real = _bus_db_ops.mirror_envelope

    def broken(*_a: object, **_k: object) -> str:
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(_bus_db_ops, "mirror_envelope", broken)
    env = beta.enqueue(recipient="alpha", subject="s", body="b")
    assert beta.mirror_failures == 1
    assert _coord_dual.backend_diff(store / "bus")["differences"][0]["kind"] == "missing-in-bus-db"
    monkeypatch.setattr(_bus_db_ops, "mirror_envelope", real)
    _dual(store, "alpha").claim(lease_seconds=60)
    report = _coord_dual.backend_diff(store / "bus")
    assert report["match"] and env["id"] in {r["id"] for r in _rows(store)}


# ---------------------------------------------------------------------------
# C1 and C3 at the seam
# ---------------------------------------------------------------------------


def test_c1_mirror_refuses_an_envelope_the_bound_team_did_not_send(store: Path) -> None:
    env = _dual(store, "beta").enqueue(recipient="alpha", subject="s", body="b")
    gamma = _dual(store, "gamma")
    _bus_db_delete(store, env["id"])
    gamma._mirror("enqueue", [("alpha", env["id"], "sender")])  # gamma did not send it
    gamma._mirror("claim", [("alpha", env["id"], "recipient")])  # nor is it gamma's to receive
    assert gamma.mirror_failures == 2
    assert env["id"] not in {r["id"] for r in _rows(store)}


def test_c1_mirror_accepts_the_bound_team(store: Path) -> None:
    env = _dual(store, "beta").enqueue(recipient="alpha", subject="s", body="b")
    _bus_db_delete(store, env["id"])
    beta = _dual(store, "beta")
    beta._mirror("enqueue", [("alpha", env["id"], "sender")])
    assert beta.mirror_failures == 0 and env["id"] in {r["id"] for r in _rows(store)}


def test_c3_mirror_refuses_a_symlinked_ancestor(store: Path) -> None:
    real = _private(store / "real")
    (store / "link").symlink_to(real, target_is_directory=True)
    beta = DualBackend(store / "bus", "beta", db_path=store / "link" / "db" / "bus.db")
    env = beta.enqueue(recipient="alpha", subject="s", body="b")
    assert beta.mirror_failures == 1 and env["id"]
    assert not (real / "db").exists()


def test_quarantine_drops_the_mirrored_row(store: Path) -> None:
    env = _dual(store, "beta").enqueue(recipient="alpha", subject="s", body="b")
    alpha = _dual(store, "alpha")
    alpha.quarantine(Path(env["path"]))
    assert (store / "bus" / "alpha" / "quarantine" / f"{env['id']}.json").is_file()
    assert _rows(store) == [] and _coord_dual.backend_diff(store / "bus")["match"]


# ---------------------------------------------------------------------------
# --backend-diff
# ---------------------------------------------------------------------------


def _rows(store: Path) -> list[sqlite3.Row]:
    conn = sqlite3.connect(str(store / "bus.db"))
    conn.row_factory = sqlite3.Row
    try:
        return conn.execute("SELECT * FROM bus_messages ORDER BY id").fetchall()
    finally:
        conn.close()


def _bus_db_exec(store: Path, sql: str, args: tuple[object, ...]) -> None:
    conn = sqlite3.connect(str(store / "bus.db"))
    try:
        conn.execute(sql, args)
        conn.commit()
    finally:
        conn.close()


def _bus_db_delete(store: Path, msg_id: str) -> None:
    _bus_db_exec(store, "DELETE FROM bus_messages WHERE id = ?", (msg_id,))


def test_backend_diff_match_then_altered_then_missing(store: Path, capsys: pytest.CaptureFixture[str]) -> None:
    beta = _dual(store, "beta")
    kept = beta.enqueue(recipient="alpha", subject="one", body="b", priority="high", correlation_id="conv-1")
    other = beta.enqueue(recipient="alpha", subject="two", body="b")
    alpha = _dual(store, "alpha")
    claimed = alpha.claim(lease_seconds=60)
    assert claimed is not None and claimed["id"] == kept["id"]

    report = _coord_dual.backend_diff(store / "bus")
    assert report["match"] and report["compared"] == 2 and report["differences"] == []
    assert _coord_dual.run_backend_diff_cli(store / "bus", team=None, as_json=False) == 0
    assert "MATCH" in capsys.readouterr().out

    _bus_db_exec(store, "UPDATE bus_messages SET priority = 'low', state = 'new' WHERE id = ?", (kept["id"],))
    report = _coord_dual.backend_diff(store / "bus", team="alpha")
    assert not report["match"]
    assert report["differences"] == [{"team": "alpha", "id": kept["id"], "kind": "mismatch",
                                      "fields": ["state", "priority"]}]
    assert _coord_dual.run_backend_diff_cli(store / "bus", team="alpha", as_json=False) == 1
    out = capsys.readouterr().out
    assert "DIFFER" in out and kept["id"] in out and "priority" in out

    _bus_db_delete(store, other["id"])
    assert _coord_dual.run_backend_diff_cli(store / "bus", team=None, as_json=True) == 1
    parsed = json.loads(capsys.readouterr().out)
    kinds = {d["id"]: d["kind"] for d in parsed["differences"]}
    assert kinds == {kept["id"]: "mismatch", other["id"]: "missing-in-bus-db"}


def test_backend_diff_reports_a_row_maildir_does_not_have(store: Path) -> None:
    env = _dual(store, "beta").enqueue(recipient="alpha", subject="s", body="b")
    Path(env["path"]).unlink()
    report = _coord_dual.backend_diff(store / "bus")
    assert report["differences"] == [{"team": "alpha", "id": env["id"], "kind": "missing-in-maildir", "fields": []}]


def test_backend_diff_counts_purged_done_rows_apart(store: Path) -> None:
    env = _dual(store, "beta").enqueue(recipient="alpha", subject="s", body="b")
    alpha = _dual(store, "alpha")
    alpha.claim(lease_seconds=60)
    alpha.ack(msg_id=env["id"], outcome="closed", notify_sender=False)
    _bus_db_delete(store, env["id"])
    report = _coord_dual.backend_diff(store / "bus")
    assert report["match"] and report["purged_done"] == 1


def test_backend_diff_never_creates_bus_db(store: Path) -> None:
    from agentteams._coord_bus import enqueue_message

    enqueue_message(store / "bus", recipient="alpha", sender="beta", subject="s", body="b")
    report = _coord_dual.backend_diff(store / "bus")
    assert not report["match"] and not (store / "bus.db").exists()


def test_backend_diff_cli_surfaces(store: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from agentteams.cli.app import main as agentteams_main

    env = _dual(store, "beta").enqueue(recipient="alpha", subject="s", body="b")
    monkeypatch.setattr(coord, "DEFAULT_BUS_DIR", store / "bus")
    assert agentteams_main(["--coord-backend-diff", "--team-id", "alpha", "--json"]) == 0
    assert coord.main(["backend-diff", "--bus-dir", str(store / "bus"), "--team", "alpha"]) == 0
    _bus_db_delete(store, env["id"])
    assert agentteams_main(["--coord-backend-diff", "--json"]) == 1
    assert coord.main(["backend-diff", "--bus-dir", str(store / "bus"), "--json"]) == 1


def test_backend_diff_refuses_under_exclusive(store: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENTTEAMS_COORD_EXCLUSIVE", "1")
    with pytest.raises(_coord_backend.ExclusiveProfileError):
        _coord_dual.backend_diff(store / "bus")
    assert _coord_dual.run_backend_diff_cli(store / "bus", team=None, as_json=False) == 2


# ---------------------------------------------------------------------------
# The purge tick
# ---------------------------------------------------------------------------


def _old_done_row(store: Path) -> str:
    env = _dual(store, "beta").enqueue(recipient="alpha", subject="s", body="b")
    alpha = _dual(store, "alpha")
    alpha.claim(lease_seconds=60)
    alpha.ack(msg_id=env["id"], outcome="closed", notify_sender=False)
    _bus_db_exec(store, "UPDATE bus_messages SET updated_at = ? WHERE id = ?", (time.time() - 30 * 86400, env["id"]))
    return str(env["id"])


def test_purge_tick_runs_only_in_dual(store: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    msg_id = _old_done_row(store)
    monkeypatch.setenv("AGENTTEAMS_COORD_BACKEND", "maildir")
    assert _coord_dual.purge_tick(store / "bus") is None
    assert msg_id in {r["id"] for r in _rows(store)}
    monkeypatch.setenv("AGENTTEAMS_COORD_BACKEND", "dual")
    assert _coord_dual.purge_tick(store / "bus") == 1
    assert msg_id not in {r["id"] for r in _rows(store)}


def test_daemon_reclaim_tick_purges_in_dual(store: Path) -> None:
    _old_done_row(store)
    results = coord_daemon.poll_once(store / "bus", {}, dry_run=False)
    assert {"team": "", "action": "purge-done-bus-db", "purged": 1} in results
    assert coord_daemon.poll_once(store / "bus", {}, dry_run=False) == []


def test_purge_tick_failure_is_counted_not_raised(store: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _old_done_row(store)

    def boom(*_a: object, **_k: object) -> int:
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(_bus_db, "purge_done_bus_db", boom)
    before = _coord_dual.mirror_failures().get("purge", 0)
    assert _coord_dual.purge_tick(store / "bus") is None
    assert _coord_dual.mirror_failures()["purge"] == before + 1


# ---------------------------------------------------------------------------
# C8 inside open_bus_db
# ---------------------------------------------------------------------------


def test_c8_open_bus_db_refuses_under_exclusive(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENTTEAMS_COORD_EXCLUSIVE", "1")
    db = _private(tmp_path / "s") / "bus.db"
    with pytest.raises(_coord_backend.ExclusiveProfileError, match="C8"):
        with _bus_db.open_bus_db(db):
            pass
    with pytest.raises(_coord_backend.ExclusiveProfileError, match="C8"):
        with _bus_db.open_bus_db_readonly(db):
            pass
    with pytest.raises(_coord_backend.ExclusiveProfileError):
        _bus_db.enqueue_bus_db(db, recipient="alpha", sender="beta", subject="s", body="b")
    assert not db.exists()


def test_c8_open_bus_db_opens_outside_exclusive(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENTTEAMS_COORD_EXCLUSIVE", "0")
    db = _private(tmp_path / "s") / "bus.db"
    with _bus_db.open_bus_db(db) as conn:
        assert _local_db.table_exists(conn, "bus_messages")


# ---------------------------------------------------------------------------
# write_notify_watermark: ancestor walk and an O_EXCL | O_NOFOLLOW temp file
# ---------------------------------------------------------------------------


def test_watermark_writes_0600_in_a_0700_folder(tmp_path: Path) -> None:
    notify = _private(tmp_path / "a") / "notify"
    target = _bus_db.write_notify_watermark(notify, team="alpha", pending=2, seq=7, latest_id="m-1")
    assert json.loads(target.read_text(encoding="utf-8")) == {"pending": 2, "seq": 7, "latest_id": "m-1"}
    assert oct(target.stat().st_mode & 0o777) == "0o600" and oct(notify.stat().st_mode & 0o777) == "0o700"
    assert [p.name for p in notify.iterdir()] == ["alpha.json"]


def test_watermark_refuses_a_symlinked_temp_file(tmp_path: Path) -> None:
    notify = _private(tmp_path / "a" / "notify")
    victim = tmp_path / "victim.txt"
    victim.write_text("keep", encoding="utf-8")
    (notify / f".alpha.json.tmp.{os.getpid()}.{threading.get_ident()}").symlink_to(victim)
    with pytest.raises(ValueError, match="pre-existing notify temp file"):
        _bus_db.write_notify_watermark(notify, team="alpha", pending=1, seq=1)
    assert victim.read_text(encoding="utf-8") == "keep"
    assert not (notify / "alpha.json").exists()


def test_watermark_refuses_a_bad_ancestor(tmp_path: Path) -> None:
    base = _private(tmp_path / "a" / "b")
    os.chmod(tmp_path / "a", 0o777)
    try:
        with pytest.raises(_local_db.UnsafeDatabasePathError, match="group/world-writable"):
            _bus_db.write_notify_watermark(base / "notify", team="alpha", pending=1, seq=1)
        assert not (base / "notify").exists()
    finally:
        os.chmod(tmp_path / "a", 0o700)


def test_watermark_refuses_a_symlinked_notify_dir(tmp_path: Path) -> None:
    real = _private(tmp_path / "real")
    (tmp_path / "notify").symlink_to(real, target_is_directory=True)
    with pytest.raises(_local_db.UnsafeDatabasePathError, match="symlink"):
        _bus_db.write_notify_watermark(tmp_path / "notify", team="alpha", pending=1, seq=1)
    assert list(real.iterdir()) == []


# ---------------------------------------------------------------------------
# @security CONDITIONAL PASS on #783: bounce lookup and malformed envelopes
# ---------------------------------------------------------------------------


def _dead_letter_with_sender(store: Path, sender: object) -> tuple[DualBackend, str]:
    """Put a message in alpha's dlq/ whose ``from`` is *sender* (written by hand, as a hostile peer could)."""
    env = _dual(store, "beta").enqueue(recipient="alpha", subject="s", body="b")
    alpha = _dual(store, "alpha")
    alpha.claim(lease_seconds=60)
    cur = store / "bus" / "alpha" / "cur" / f"{env['id']}.json"
    data = json.loads(cur.read_text(encoding="utf-8"))
    data["from"] = sender
    data["attempt"] = 9
    cur.write_text(json.dumps(data), encoding="utf-8")
    return alpha, str(env["id"])


@pytest.mark.parametrize("sender", ["../../escape", "../outside", "Bad Slug"])
def test_reclaim_refuses_a_traversal_sender_and_creates_nothing(store: Path, sender: str) -> None:
    alpha, msg_id = _dead_letter_with_sender(store, sender)
    before = sorted(p.relative_to(store.parent) for p in store.parent.rglob("*") if p.is_dir())
    later = _dt.datetime.now(_dt.timezone.utc) + _dt.timedelta(hours=1)
    res = alpha.reclaim(max_attempts=3, now=later)  # Maildir result stands; never raises
    assert msg_id in res["dead_lettered"]
    after = sorted(p.relative_to(store.parent) for p in store.parent.rglob("*") if p.is_dir())
    assert after == before
    assert not (store.parent / "escape").exists() and not (store / "outside").exists()
    assert alpha.mirror_failures >= 1


def test_reclaim_survives_a_bounce_lookup_error(store: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    alpha, msg_id = _dead_letter_with_sender(store, "beta")

    def boom(self: DualBackend, _msg_id: str) -> None:
        raise OSError("lookup failed")

    monkeypatch.setattr(DualBackend, "_bounce_item", boom)
    before = _coord_dual.mirror_failures().get("reclaim", 0)
    later = _dt.datetime.now(_dt.timezone.utc) + _dt.timedelta(hours=1)
    res = alpha.reclaim(max_attempts=3, now=later)
    assert res["dead_lettered"] == [msg_id]
    assert alpha.get(msg_id, "dlq") is not None
    assert _coord_dual.mirror_failures()["reclaim"] == before + 1


def test_reclaim_mirrors_the_real_bounce(store: Path) -> None:
    alpha, msg_id = _dead_letter_with_sender(store, "beta")
    later = _dt.datetime.now(_dt.timezone.utc) + _dt.timedelta(hours=1)
    alpha.reclaim(max_attempts=3, now=later)
    assert alpha.mirror_failures == 0
    assert _coord_dual.backend_diff(store / "bus")["match"]


@pytest.mark.parametrize("field,value", [("correlation_id", {"x": 1}), ("in_reply_to", ["a"]), ("attempt", [1])])
def test_non_string_fields_become_invalid_envelope(field: str, value: object) -> None:
    from agentteams import _bus_db_ops

    env = {"id": "20261216T000000Z-abcdef01", "ts": "2026-12-16T00:00:00Z", "from": "beta", "to": "alpha",
           "subject": "s", "body": "b", field: value}
    with pytest.raises(_bus_db.InvalidEnvelopeError):
        _bus_db_ops.envelope_to_row(env, state="new")


def test_a_malformed_envelope_is_counted_not_raised(store: Path) -> None:
    env = _dual(store, "beta").enqueue(recipient="alpha", subject="s", body="b")
    path = Path(env["path"])
    data = json.loads(path.read_text(encoding="utf-8"))
    data["correlation_id"] = {"x": 1}
    path.write_text(json.dumps(data), encoding="utf-8")
    beta = _dual(store, "beta")
    beta._mirror("enqueue", [("alpha", env["id"], "sender")])  # TypeError at the source -> counted
    assert beta.mirror_failures == 1


def test_quarantine_deletes_only_a_pending_row(store: Path) -> None:
    from agentteams import _bus_db_ops

    env = _dual(store, "beta").enqueue(recipient="alpha", subject="s", body="b")
    _dual(store, "alpha").claim(lease_seconds=60)
    assert _bus_db_ops.delete_mirrored(store / "bus.db", team="alpha", msg_id=env["id"]) == 0
    assert env["id"] in {r["id"] for r in _rows(store)}
