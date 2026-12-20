"""Phase 2 PR-5b: ``bus.db`` as the primary store (``AGENTTEAMS_COORD_BACKEND=bus-db``), built but refused until PR-5c.

Every test here runs as if PR-5c had made ``bus-db`` selectable: the autouse fixture empties
``_coord_backend._NOT_ENABLED`` (test only; no variable or flag does this). The refusal itself, and
that ``maildir`` and ``dual`` are untouched, are tested in ``test_coord_backend_seam.py``.

Covers backend parity (the same scenario gives the same envelopes on ``maildir``, ``dual`` and
``bus-db``), encrypted ack replies (C6), the drain of peers' Maildir deliveries, the rollback
(``export-maildir``), the combined watermark, C8 and the daemon tick.
"""

from __future__ import annotations

import base64
import datetime as _dt
import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Any, Callable

import pytest

from agentteams import _bus_db, _bus_db_ops, _bus_db_transfer, _coord_backend, _coord_bus, _coord_crypto, _coord_notify
from agentteams._coord_backend import BusDbBackend, MaildirBackend

_PAST = "2026-12-01T00:00:00Z"
_MODES = ("maildir", "dual", "bus-db")
_SECRET = "zebra-quartz reply text"
_ENC = {"mode": "optional", "encrypt_bus": True, "keyring_dir": "/nonexistent-keyring"}
_CLOCK = ("ts", "claimed_at", "last_nack_at", "not_before")
_STORE_ONLY = ("claimed_path", "path", "deduplicated", "content_authority", "lease_expires_at", "idempotency_key")


@pytest.fixture(autouse=True)
def _plain_profile(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AGENTTEAMS_COORD_EXCLUSIVE", raising=False)
    monkeypatch.delenv("AGENTTEAMS_COORD_BACKEND", raising=False)


@pytest.fixture
def store(tmp_path: Path) -> Path:
    path = tmp_path / "store"
    path.mkdir(mode=0o700)
    return path


def _fake_encrypt(plaintext: bytes, **kw: Any) -> dict[str, Any]:
    """A stand-in for PQ-HPKE (not installed here): deterministic, and never contains the plaintext."""
    data = b"CT" + hashlib.sha256(plaintext).digest()
    return {"alg": "fake", "enc_version": kw["enc_version"], "ciphertext_b64": base64.b64encode(data).decode(),
            "ciphertext_sha256": hashlib.sha256(data).hexdigest()}


def _maker(store: Path, mode: str, monkeypatch: pytest.MonkeyPatch) -> Callable[[str], Any]:
    monkeypatch.setenv("AGENTTEAMS_COORD_BACKEND", mode)
    return lambda team: _coord_backend.get_backend(store / "bus", team)


# ---------------------------------------------------------------------------
# Parity: one scenario, three stores, the same envelopes
# ---------------------------------------------------------------------------


def _scenario(make: Callable[[str], Any]) -> tuple[list[str], list[Any]]:
    """Run every operation once; return the ids in the order they appeared and each step's outcome."""
    beta, alpha = make("beta"), make("alpha")
    ids: list[str] = []
    out: list[Any] = []
    t1 = beta.enqueue(recipient="alpha", subject="task one", body="do it", correlation_id="conv-1",
                      to_agent="worker", from_agent="lead", from_instance="b-1", priority="high")
    t2 = beta.enqueue(recipient="alpha", subject="task two", body="b2", idempotency_key="k2")
    dup = beta.enqueue(recipient="alpha", subject="task two again", body="dup", idempotency_key="k2")
    t3 = beta.enqueue(recipient="alpha", subject="task three", body="b3", expires_at=_PAST)
    w = make("coord-watchdog").enqueue(recipient="alpha", subject="reminder", body="r", priority="low")
    ids += [t1["id"], t2["id"], t3["id"], w["id"]]
    out.append(dup["id"] == t2["id"])
    expired = alpha.expire(now=_dt.datetime.now(_dt.timezone.utc))
    ids += [b["bounce_msg_id"] for b in expired["bounced"]]
    out.append(sorted(expired["expired"]) == [t3["id"]])
    c1 = alpha.claim(lease_seconds=60, agent="worker", instance_id="a-1")
    out.append(c1["id"] == t1["id"])
    with pytest.raises(ValueError, match="Lease ownership mismatch"):
        alpha.ack(msg_id=t1["id"], agent="worker", instance_id="a-2")
    out.append([e["subject"] for e in beta.inbox()])  # the refused ack sent no reply
    alpha.renew(msg_id=t1["id"], extend_seconds=120, agent="worker", instance_id="a-1")
    acked = alpha.ack(msg_id=t1["id"], outcome="closed", agent="worker", instance_id="a-1", reply_body="done")
    ids.append(acked["reply_msg_id"])
    out.append((acked["status"], acked["reply"]["notified"], acked["notified_sender"]))
    c2 = alpha.claim(lease_seconds=60, claimed_by_agent="ops", instance_id="a-1")
    out.append(c2["id"] == t2["id"])
    out.append(alpha.nack(msg_id=t2["id"], reason="later", retry_after_seconds=60, agent="ops", instance_id="a-1")
               ["action"])
    c3 = alpha.claim(lease_seconds=60, claimed_by_agent="ops", instance_id="a-1")
    out.append(c3["id"] == w["id"])
    perm = alpha.nack(msg_id=w["id"], reason="noise", permanent=True, agent="ops", instance_id="a-1")
    out.append((perm["action"], perm["bounced_to"]))  # no bounce to the non-routable coord-watchdog
    return ids, out


def _normalize(env: dict[str, Any], labels: dict[str, str]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in env.items():
        if key in _STORE_ONLY or value in (None, "", [], {}, False, 0):
            continue
        if key in _CLOCK:
            out[key] = "<time>"
            continue
        if isinstance(value, str):
            for real, label in labels.items():
                value = value.replace(real, label)
        out[key] = value
    return out


def _snapshot(make: Callable[[str], Any], labels: dict[str, str]) -> list[tuple[str, str, str]]:
    rows = []
    for team in ("alpha", "beta", "coord-watchdog"):
        backend = make(team)
        for bucket in ("new", "cur", "done", "dlq"):
            for _path, env in backend.read_bucket(bucket):
                rows.append((team, bucket, json.dumps(_normalize(env, labels), sort_keys=True)))
    return sorted(rows)


def test_the_same_scenario_gives_the_same_envelopes_on_every_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    results = {}
    for mode in _MODES:
        store = tmp_path / mode
        store.mkdir(mode=0o700)
        make = _maker(store, mode, monkeypatch)
        ids, outcomes = _scenario(make)
        labels = {real: f"<id{i}>" for i, real in enumerate(ids)}
        results[mode] = (outcomes, _snapshot(make, labels))
        if mode == "dual":
            from agentteams import _coord_dual

            report = _coord_dual.backend_diff(store / "bus")
            assert report["match"], report["differences"]
    assert results["maildir"] == results["dual"] == results["bus-db"]
    snapshot = results["bus-db"][1]
    assert sum(1 for team, _bucket, _env in snapshot if team == "beta") == 2  # one bounce, one reply
    assert not [r for r in snapshot if r[0] == "coord-watchdog"]


def test_parity_survives_an_owner_mismatch_with_force(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen = []
    for mode in _MODES:
        store = tmp_path / mode
        store.mkdir(mode=0o700)
        make = _maker(store, mode, monkeypatch)
        make("beta").enqueue(recipient="alpha", subject="s", body="b")
        alpha = make("alpha")
        claimed = alpha.claim(lease_seconds=60, instance_id="a-1")
        res = alpha.ack(msg_id=claimed["id"], instance_id="a-2", force=True, notify_sender=False)
        seen.append((res["status"], alpha.get(claimed["id"], "done")["claimed_by"]))
    assert seen[0] == seen[1] == seen[2] == ("closed", {"instance_id": "a-1"})


# ---------------------------------------------------------------------------
# Encrypted ack replies (C6)
# ---------------------------------------------------------------------------


def _db_bytes(store: Path) -> bytes:
    return b"".join(p.read_bytes() for p in store.glob("bus.db*") if p.is_file())


def test_encrypted_ack_reply_is_ciphertext_in_bus_db(store: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_coord_crypto, "encrypt_payload", _fake_encrypt)
    make = _maker(store, "bus-db", monkeypatch)
    task = make("beta").enqueue(recipient="alpha", subject="task", body="b", correlation_id="conv-9")
    alpha = make("alpha")
    alpha.claim(lease_seconds=60, instance_id="a-1")
    res = alpha.ack(msg_id=task["id"], instance_id="a-1", reply_body=_SECRET, encryption=_ENC)
    assert res["reply"]["notified"]
    (reply,) = make("beta").inbox()
    assert reply["subject"] == "[encrypted]" and reply["body"] == "" and reply["enc_version"] == 3
    assert reply["encryption"]["ciphertext_sha256"] and reply["in_reply_to"] == task["id"]
    assert _SECRET.encode() not in _db_bytes(store)


def test_encrypted_reply_matches_the_maildir_one(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_coord_crypto, "encrypt_payload", _fake_encrypt)
    replies = []
    for mode in ("maildir", "bus-db"):
        store = tmp_path / mode
        store.mkdir(mode=0o700)
        make = _maker(store, mode, monkeypatch)
        task = make("beta").enqueue(recipient="alpha", subject="task", body="b")
        make("alpha").claim(lease_seconds=60)
        res = make("alpha").ack(msg_id=task["id"], reply_body=_SECRET, encryption=_ENC)
        (reply,) = make("beta").inbox()
        replies.append(_normalize(reply, {task["id"]: "<task>", res["reply_msg_id"]: "<reply>"}))
    assert replies[0] == replies[1] and "body" not in replies[0]


def test_required_encryption_without_keys_sends_no_reply_and_stores_no_plaintext(
    store: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_keys(*_a: Any, **_k: Any) -> dict[str, Any]:
        raise FileNotFoundError("no public key for beta")

    monkeypatch.setattr(_coord_crypto, "encrypt_payload", no_keys)
    make = _maker(store, "bus-db", monkeypatch)
    task = make("beta").enqueue(recipient="alpha", subject="task", body="b")
    make("alpha").claim(lease_seconds=60)
    res = make("alpha").ack(msg_id=task["id"], reply_body=_SECRET, encryption={**_ENC, "mode": "required"})
    assert not res["reply"]["notified"] and "FileNotFoundError" in res["reply"]["reason"]
    assert make("beta").inbox() == [] and make("alpha").get(task["id"], "done") is not None
    assert _SECRET.encode() not in _db_bytes(store)


def test_a_refused_ack_sends_nothing(store: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    make = _maker(store, "bus-db", monkeypatch)
    task = make("beta").enqueue(recipient="alpha", subject="task", body="b")
    make("alpha").claim(lease_seconds=60, instance_id="a-1")
    sent: list[Any] = []
    monkeypatch.setattr(BusDbBackend, "enqueue", lambda self, **kw: sent.append(kw))
    with pytest.raises(ValueError, match="Lease ownership mismatch"):
        make("alpha").ack(msg_id=task["id"], instance_id="a-2")
    assert sent == [] and make("alpha").get(task["id"], "cur") is not None


def test_c1_and_opsec_on_bus_db_enqueue(store: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from agentteams import coord

    beta = _maker(store, "bus-db", monkeypatch)("beta")
    with pytest.raises(ValueError, match="C1"):
        beta.enqueue(recipient="alpha", subject="s", body="b", sender="mallory")
    with pytest.raises(ValueError, match="unexpected"):
        beta.enqueue(recipient="alpha", subject="s", body="b", msg_id="chosen-id")
    monkeypatch.setattr(coord, "validate_opsec_text", lambda *texts: ["flagged"] if "FLAGME" in texts[1] else [])
    with pytest.raises(ValueError, match="flagged"):
        beta.enqueue(recipient="alpha", subject="s", body="FLAGME")
    assert _bus_db.list_inbox_bus_db(store / "bus.db", team="alpha") == []


# ---------------------------------------------------------------------------
# Path methods: claim_specific and quarantine
# ---------------------------------------------------------------------------


def test_claim_specific_and_quarantine_take_maildir_form_paths(store: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    make = _maker(store, "bus-db", monkeypatch)
    first = make("beta").enqueue(recipient="alpha", subject="one", body="b")
    second = make("beta").enqueue(recipient="alpha", subject="two", body="b")
    alpha = make("alpha")
    new_dir = alpha.bucket_dir(store / "bus", "alpha", "new")
    assert {p.stem for p, _ in alpha.eligible_paths()} == {first["id"], second["id"]}
    assert not (new_dir / f"{first['id']}.json").exists()
    claimed = alpha.claim_specific(new_dir / f"{first['id']}.json", lease_seconds=60, instance_id="a-9")
    assert claimed["id"] == first["id"] and claimed["claimed_by"] == {"instance_id": "a-9"} and claimed["attempt"] == 1
    assert alpha.claim_specific(new_dir / f"{first['id']}.json") is None  # no longer pending
    dest = alpha.quarantine(new_dir / f"{second['id']}.json")
    assert dest.parent.name == "quarantine" and json.loads(dest.read_text())["id"] == second["id"]
    assert alpha.inbox() == [] and [p.stem for p, _ in alpha.read_bucket("quarantine")] == [second["id"]]
    with pytest.raises(FileNotFoundError):
        alpha.quarantine(new_dir / f"{second['id']}.json")
    with pytest.raises(ValueError, match="inside"):
        alpha.claim_specific(store / "elsewhere" / "x.json")


def test_claim_specific_drains_a_peers_undrained_file_first(store: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = _coord_bus.enqueue_message(store / "bus", recipient="alpha", sender="beta", subject="s", body="b")
    alpha = _maker(store, "bus-db", monkeypatch)("alpha")
    claimed = alpha.claim_specific(path, lease_seconds=60)
    assert claimed["id"] == path.stem and not path.exists() and alpha.get(path.stem, "cur") is not None


# ---------------------------------------------------------------------------
# Drain: every field, crash-safe, no duplicates
# ---------------------------------------------------------------------------


def _nacked_maildir_message(bus: Path) -> Path:
    path = _coord_bus.enqueue_message(bus, recipient="alpha", sender="beta", subject="s", body="b",
                                      to_agent="worker", from_instance="b-1")
    _coord_bus.claim_message(bus, team="alpha", claimed_by_agent="ops", instance_id="a-1")
    _coord_bus.nack_message(bus, team="alpha", msg_id=path.stem, reason="later", retry_after_seconds=60,
                            agent="ops", instance_id="a-1")
    return bus / "alpha" / "new" / path.name


def test_drain_carries_attempt_and_the_nack_fields(store: Path) -> None:
    path = _nacked_maildir_message(store / "bus")
    before = json.loads(path.read_text())
    assert before["attempt"] == 1 and before["not_before"]
    assert _bus_db.drain_maildir_to_bus_db(store / "bus", store / "bus.db", team="alpha")["drained"] == 1
    row = BusDbBackend(store / "bus.db", "alpha").get(path.stem, "new")
    for key in ("attempt", "not_before", "last_nack_reason", "last_nack_at", "to_agent", "from_instance"):
        assert row[key] == before[key], key


def test_a_crash_between_commit_and_rename_drains_once(store: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = _coord_bus.enqueue_message(store / "bus", recipient="alpha", sender="beta", subject="s", body="b")
    real = _bus_db_ops.os.replace

    def crash(*_a: Any, **_k: Any) -> None:
        raise OSError("power cut")

    monkeypatch.setattr(_bus_db_ops.os, "replace", crash)
    with pytest.raises(OSError, match="power cut"):
        _bus_db.drain_maildir_to_bus_db(store / "bus", store / "bus.db", team="alpha")
    monkeypatch.setattr(_bus_db_ops.os, "replace", real)
    assert path.exists() and len(_bus_db.list_inbox_bus_db(store / "bus.db", team="alpha")) == 1
    assert _bus_db.drain_maildir_to_bus_db(store / "bus", store / "bus.db", team="alpha")["drained"] == 1
    assert not path.exists() and len(_bus_db.list_inbox_bus_db(store / "bus.db", team="alpha")) == 1


def test_a_second_drainer_finds_the_message_already_stored(store: Path) -> None:
    path = _coord_bus.enqueue_message(store / "bus", recipient="alpha", sender="beta", subject="s", body="b")
    copy = json.loads(path.read_text())
    assert _bus_db_ops.drain_one(store / "bus", store / "bus.db", team="alpha", msg_file=path)[0] == "drained"
    assert _bus_db_ops.drain_one(store / "bus", store / "bus.db", team="alpha", msg_file=path)[0] == "gone"
    path.write_text(json.dumps(copy))  # the same delivery seen again (for example after a crash)
    assert _bus_db_ops.drain_one(store / "bus", store / "bus.db", team="alpha", msg_file=path)[0] == "present"
    assert len(_bus_db.list_inbox_bus_db(store / "bus.db", team="alpha")) == 1


def test_drain_leaves_an_envelope_addressed_to_another_team(store: Path, caplog: pytest.LogCaptureFixture) -> None:
    new = store / "bus" / "alpha" / "new"
    new.mkdir(parents=True)
    (new / "m-1.json").write_text(json.dumps({"id": "m-1", "from": "beta", "to": "gamma", "subject": "s",
                                              "body": "private words"}))
    res = _bus_db.drain_maildir_to_bus_db(store / "bus", store / "bus.db", team="alpha")
    assert (res["drained"], res["skipped"]) == (0, 1) and (new / "m-1.json").exists()
    assert "another team" in caplog.text and "private words" not in caplog.text


# ---------------------------------------------------------------------------
# Rollback: export-maildir
# ---------------------------------------------------------------------------


def test_round_trip_maildir_drain_export_gives_identical_envelopes(store: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_coord_crypto, "encrypt_payload", _fake_encrypt)
    bus = store / "bus"
    nacked = _nacked_maildir_message(bus)  # first: its claim must take this one
    plain = _coord_bus.enqueue_message(bus, recipient="alpha", sender="beta", subject="plain", body="b",
                                       idempotency_key="k-1", artifacts=[{"path": "~/a.md", "sha256": "a" * 64}],
                                       priority="urgent", expires_at="2099-01-01T00:00:00Z", directive_id="d-1")
    secret = _coord_bus.enqueue_message(bus, recipient="alpha", sender="beta", subject="hidden", body=_SECRET,
                                        encryption=_ENC, correlation_id="conv-1", handoff_id="h-1")
    originals = {p.stem: json.loads(p.read_text()) for p in (plain, secret, nacked)}
    assert "encryption" in originals[secret.stem] and "body" not in originals[secret.stem]
    assert _bus_db.drain_maildir_to_bus_db(bus, store / "bus.db", team="alpha")["drained"] == 3
    assert MaildirBackend.list_envelope_paths(bus / "alpha" / "new") == []
    assert _SECRET.encode() not in _db_bytes(store)
    report = _bus_db_transfer.export_maildir(bus)
    assert (report["written"], report["conflicts"]) == (3, [])
    exported = {p.stem: json.loads(p.read_text()) for p in MaildirBackend.list_envelope_paths(bus / "alpha" / "new")}
    assert exported == originals
    again = _bus_db_transfer.export_maildir(bus)
    assert (again["written"], again["updated"], again["unchanged"]) == (0, 0, 3)


def test_export_writes_claims_to_cur_and_maildir_can_finish_them(store: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    make = _maker(store, "bus-db", monkeypatch)
    task = make("beta").enqueue(recipient="alpha", subject="s", body="b")
    make("alpha").claim(lease_seconds=60, claimed_by_agent="ops", instance_id="a-1")
    make("alpha").renew(msg_id=task["id"], agent="ops", instance_id="a-1")
    assert _bus_db_transfer.export_maildir(store / "bus")["written"] == 1
    monkeypatch.setenv("AGENTTEAMS_COORD_BACKEND", "maildir")
    alpha = _coord_backend.get_backend(store / "bus", "alpha")
    cur = alpha.get(task["id"], "cur")
    assert cur["claimed_by"] == {"agent": "ops", "instance_id": "a-1"} and cur["lease_expires_at"]
    with pytest.raises(ValueError, match="Lease ownership mismatch"):
        alpha.ack(msg_id=task["id"], agent="ops", instance_id="a-2")
    assert alpha.ack(msg_id=task["id"], agent="ops", instance_id="a-1")["reply"]["notified"]


def test_export_does_not_duplicate_an_id_already_in_another_bucket(store: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    make = _maker(store, "bus-db", monkeypatch)
    task = make("beta").enqueue(recipient="alpha", subject="s", body="b")
    assert _bus_db_transfer.export_maildir(store / "bus")["written"] == 1
    _coord_bus.claim_message(store / "bus", team="alpha")  # a maildir process took it meanwhile
    report = _bus_db_transfer.export_maildir(store / "bus")
    assert report["conflicts"] == [f"alpha/{task['id']}"] and report["written"] == 0
    assert MaildirBackend.list_envelope_paths(store / "bus" / "alpha" / "new") == []
    assert _bus_db_transfer.run_export_maildir_cli(store / "bus", team="alpha", as_json=True) == 1


def test_c8_export_and_drain_tick_refuse_under_exclusive(store: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENTTEAMS_COORD_EXCLUSIVE", "1")
    with pytest.raises(_coord_backend.ExclusiveProfileError, match="C8"):
        _bus_db_transfer.export_maildir(store / "bus")
    monkeypatch.setenv("AGENTTEAMS_COORD_BACKEND", "bus-db")
    (res,) = _bus_db_transfer.drain_tick(store / "bus", ["alpha"])
    assert res["action"] == "drain-maildir-error" and "C8" in res["reason"]
    assert not (store / "bus.db").exists()


# ---------------------------------------------------------------------------
# One combined watermark; the daemon tick; the inbox and hook in bus-db mode
# ---------------------------------------------------------------------------


def test_the_watermark_counts_both_stores_once(store: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bus = store / "bus"
    _coord_bus.enqueue_message(bus, recipient="alpha", sender="beta", subject="peer", body="b")
    make = _maker(store, "bus-db", monkeypatch)
    make("beta").enqueue(recipient="alpha", subject="one", body="b")
    make("beta").enqueue(recipient="alpha", subject="two", body="b")
    assert _coord_notify.read_watermark(bus, "alpha")["pending"] == 3  # bus.db writer counts Maildir too
    _coord_notify.refresh_maildir_watermark(bus, "alpha")
    assert _coord_notify.read_watermark(bus, "alpha")["pending"] == 3  # and the Maildir writer counts bus.db
    _bus_db.drain_maildir_to_bus_db(bus, store / "bus.db", team="alpha", notify_dir=_coord_notify.notify_dir_for(bus))
    assert _coord_notify.read_watermark(bus, "alpha")["pending"] == 3


def test_dual_mirror_is_not_counted_twice(store: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    make = _maker(store, "dual", monkeypatch)
    make("beta").enqueue(recipient="alpha", subject="one", body="b")
    assert _bus_db.list_inbox_bus_db(store / "bus.db", team="alpha")  # mirrored
    _coord_notify.refresh_maildir_watermark(store / "bus", "alpha")
    assert _coord_notify.read_watermark(store / "bus", "alpha")["pending"] == 1


def test_daemon_tick_drains_in_bus_db_mode_only(store: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from agentteams import coord_daemon

    bus, root = store / "bus", store / "ws"
    root.mkdir()
    path = _coord_bus.enqueue_message(bus, recipient="alpha", sender="beta", subject="s", body="b")
    assert not [r for r in coord_daemon.poll_once(bus, {"alpha": root}, dry_run=False) if "drain" in r["action"]]
    monkeypatch.setenv("AGENTTEAMS_COORD_BACKEND", "bus-db")
    res = coord_daemon.poll_once(bus, {"alpha": root}, dry_run=False)
    assert {"action": "drain-maildir", "team": "alpha", "drained": 1, "skipped": 0} in res
    assert _coord_backend.get_backend(bus, "alpha").get(path.stem, "new") is not None


def test_inbox_and_hook_check_see_bus_db_rows(store: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from agentteams import coord

    bus, ws = store / "bus", store / "ws"
    ws.mkdir()
    make = _maker(store, "bus-db", monkeypatch)
    row = make("beta").enqueue(recipient="alpha", subject="from bus.db", body="b")
    peer = _coord_bus.enqueue_message(bus, recipient="alpha", sender="gamma", subject="undrained", body="b")
    items = coord.list_inbox(None, team="alpha", bus_dir=bus)
    assert [i["id"] for i in items] == [row["id"], peer.stem]
    res = coord.hook_check(None, team="alpha", bus_dir=bus, workspace_root=ws)
    assert res["count"] == 2 and all(i["authority_tier"] == "tier-6-inert" for i in res["items"])


def test_purge_tick_runs_in_bus_db_mode(store: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from agentteams._coord_dual import purge_tick

    make = _maker(store, "bus-db", monkeypatch)
    task = make("beta").enqueue(recipient="alpha", subject="s", body="b")
    make("alpha").claim(lease_seconds=60)
    make("alpha").ack(msg_id=task["id"], notify_sender=False)
    assert purge_tick(store / "bus", now=9_999_999_999.0) == 1


def test_mcp_tools_work_in_bus_db_mode(store: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from agentteams.mcp_servers import coord as coord_mcp

    monkeypatch.setenv("AGENTTEAMS_COORD_BACKEND", "bus-db")
    beta = coord_mcp.CoordServerConfig(bus_dir=store / "bus", pinned_team="beta", home_dir=store)
    alpha = coord_mcp.CoordServerConfig(bus_dir=store / "bus", pinned_team="alpha", home_dir=store)
    sent = coord_mcp.dispatch_tool("coord_enqueue", {"recipient": "alpha", "subject": "s", "body": "b"}, None, beta)
    assert [i["id"] for i in coord_mcp.dispatch_tool("coord_inbox", {}, None, alpha)["items"]] == [sent["id"]]
    waited = coord_mcp.dispatch_tool("coord_wait", {"timeout_seconds": 0.2}, None, alpha)
    assert waited["oldest_id"] == sent["id"]
    claimed = coord_mcp.dispatch_tool("coord_claim", {}, None, alpha)
    assert claimed["claimed"] and claimed["message"]["claimed_by"]["instance_id"] == alpha.instance_id
    acked = coord_mcp.dispatch_tool("coord_ack", {"msg_id": sent["id"]}, None, alpha)
    assert acked["reply"]["notified"]
    conn = sqlite3.connect(store / "bus.db")
    try:
        assert conn.execute("SELECT COUNT(*) FROM bus_messages").fetchone()[0] == 2
    finally:
        conn.close()


def test_export_runner_and_enqueue_cli(store: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture) -> None:
    from agentteams import coord
    from agentteams.cli.app import main as agentteams_main

    make = _maker(store, "bus-db", monkeypatch)
    task = make("beta").enqueue(recipient="alpha", subject="s", body="b")
    assert _bus_db_transfer.run_export_maildir_cli(store / "bus", team="alpha", as_json=True) == 0
    assert json.loads(capsys.readouterr().out)["written"] == 1
    assert _bus_db_transfer.run_export_maildir_cli(store / "bus", team=None, as_json=False) == 0
    assert "0 written, 0 updated, 1 unchanged" in capsys.readouterr().out
    assert (store / "bus" / "alpha" / "new" / f"{task['id']}.json").is_file()
    assert coord.main(["enqueue", "--bus-dir", str(store / "bus"), "--from", "beta", "--to", "alpha",
                       "--subject", "s", "--body", "b"]) == 0
    assert json.loads(capsys.readouterr().out)["store"] == "bus.db"
    assert coord.main(["export-maildir", "--bus-dir", str(store / "bus"), "--team", "alpha", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["unchanged"] >= 1
    monkeypatch.setattr(coord, "DEFAULT_BUS_DIR", store / "bus")
    assert agentteams_main(["--coord-export-maildir", "--team-id", "alpha", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["unchanged"] >= 1
    monkeypatch.setenv("AGENTTEAMS_COORD_EXCLUSIVE", "1")
    assert _bus_db_transfer.run_export_maildir_cli(store / "bus", team=None, as_json=False) == 2
    assert coord.main(["export-maildir", "--bus-dir", str(store / "bus")]) == 2
    assert agentteams_main(["--coord-export-maildir"]) == 2


# ---------------------------------------------------------------------------
# The daemon's headless worker (#809) on bus.db rows
# ---------------------------------------------------------------------------


def _worker_setup(store: Path, monkeypatch: pytest.MonkeyPatch, script: str) -> tuple[Path, Path, str]:
    """Sign a directive for alpha, put a directive message from its manager in bus.db, and return (bus, ws, id)."""
    import agentteams._coord_fallback_runner as fr
    from agentteams.cli import management_directives as md

    bus, ws = store / "bus", store / "ws"
    ws.mkdir()
    (ws / "references").mkdir()
    (ws / "references" / "authorized-managers.txt").write_text("manager-team\n", encoding="utf-8")
    monkeypatch.setenv("AGENTTEAMS_MANAGEMENT_SIGNING_KEY", "test-secret-key-for-coord-fallback-01")
    md.issue_directive(ws, manager_team="manager-team", managed_team="alpha", task_scope="draft-weekly-report",
                       expires_at="2099-01-01T00:00:00Z", max_uses=2, approver="operator", directive_id="dir-1",
                       timestamp="2026-12-05T12:00:00Z")
    claude = store / "bin" / "claude"
    claude.parent.mkdir()
    claude.write_text(f"#!/bin/sh\n{script}\n", encoding="utf-8")
    claude.chmod(0o755)
    monkeypatch.setattr(fr.shutil, "which", lambda *_a, **_k: str(claude))
    _maker(store, "bus-db", monkeypatch)
    msg = _coord_backend.get_backend(bus, "manager-team").enqueue(
        recipient="alpha", subject="s", body="write it", directive_id="dir-1")["id"]
    return bus, ws, msg


def _poll_worker_rows(bus: Path, ws: Path, popen: Any) -> list[dict[str, Any]]:
    from agentteams import coord_daemon

    rows = coord_daemon.poll_once(bus, {"alpha": ws}, grace_seconds=0.0, dry_run=False, fallback_runner="auto",
                                  fallback_popen=popen, now=_dt.datetime.now(_dt.timezone.utc).timestamp() + 60)
    return [r for r in rows if str(r.get("action", "")).startswith("fallback")]


def test_the_daemon_worker_claims_a_bus_db_row(store: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    bus, ws, msg = _worker_setup(store, monkeypatch, "echo answer")
    jobs: list[dict[str, Any]] = []

    def popen(argv: list[str], **kw: Any) -> Any:
        jobs.append(json.loads(kw["stdin"].read()))
        return SimpleNamespace(pid=4242)

    (row,) = _poll_worker_rows(bus, ws, popen)
    assert row["action"] == "fallback-wakeup" and row["woken"] is True and row["message_id"] == msg
    claimed = _coord_backend.get_backend(bus, "alpha").get(msg, "cur")
    assert claimed["claimed_by"]["instance_id"] == jobs[0]["instance"]
    assert jobs[0]["message"]["body"] == "write it"


def test_a_real_worker_answers_through_bus_db(store: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The supervisor runs in this process (its own process would not see the test-only stand-in for PR-5c)."""
    import io
    import signal
    import sys
    from types import SimpleNamespace

    import agentteams._coord_fallback_runner as fr

    bus, ws, msg = _worker_setup(store, monkeypatch, "cat >/dev/null; echo the report")
    jobs: list[dict[str, Any]] = []

    def popen(argv: list[str], **kw: Any) -> Any:
        jobs.append(json.loads(kw["stdin"].read()))
        return SimpleNamespace(pid=4242)

    (row,) = _poll_worker_rows(bus, ws, popen)
    assert row["woken"] is True
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps({**jobs[0], "locks": []})))
    on_term = signal.getsignal(signal.SIGTERM)
    try:
        assert fr.main() == 0
    finally:
        signal.signal(signal.SIGTERM, on_term)
    alpha = _coord_backend.get_backend(bus, "alpha")
    assert alpha.get(msg, "done") is not None
    (reply,) = [e for _p, e in _coord_backend.get_backend(bus, "manager-team").read_bucket("new")]
    assert reply["in_reply_to"] == msg and "the report" in reply["body"] and reply["from"] == "alpha"
    assert not list((bus / "alpha" / "new").glob("*.json")) and not list((bus / "alpha" / "cur").glob("*.json"))
