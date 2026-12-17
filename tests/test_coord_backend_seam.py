"""Coordination backend seam (Phase 2 PR-2, PR-3): selection, contract parity, C1/C3/C8, watermark order."""

from __future__ import annotations

import datetime as _dt
import os
import re
import sqlite3
from pathlib import Path
from typing import Callable

import pytest

from agentteams import _bus_db, _coord_backend, _local_db
from agentteams._coord_backend import BusDbBackend, CoordBackend, MaildirBackend
from agentteams._coord_dual import DualBackend

REPO = Path(__file__).resolve().parents[1]
_NOW = _dt.datetime(2026, 12, 15, 12, 0, 0, tzinfo=_dt.timezone.utc)
_PAST = "2026-12-01T00:00:00Z"


# ---------------------------------------------------------------------------
# Selection: maildir by default, dual selectable (PR-3), bus-db built (PR-5b) but refused until PR-5c
# ---------------------------------------------------------------------------


@pytest.fixture
def bus_db_selectable(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test only: stands in for PR-5c, which takes bus-db out of ``_NOT_ENABLED``. No variable or flag does this."""
    monkeypatch.setattr(_coord_backend, "_NOT_ENABLED", {})


def test_default_backend_is_maildir(tmp_path: Path) -> None:
    assert _coord_backend.selected_backend_name({}) == "maildir"
    assert isinstance(_coord_backend.get_backend(tmp_path, "alpha", environ={}), MaildirBackend)
    assert _coord_backend.selected_backend_name({"AGENTTEAMS_COORD_BACKEND": "maildir"}) == "maildir"


@pytest.mark.parametrize("value", ["dual", " DUAL "])
def test_dual_is_selectable(tmp_path: Path, value: str) -> None:
    backend = _coord_backend.get_backend(tmp_path / "bus", "alpha", environ={"AGENTTEAMS_COORD_BACKEND": value})
    assert isinstance(backend, DualBackend) and backend.name == "dual"
    assert backend.db_path == tmp_path / "bus.db"


@pytest.mark.parametrize("value", ["bus-db", " BUS-DB "])
def test_bus_db_is_refused_and_says_why(tmp_path: Path, value: str) -> None:
    env = {"AGENTTEAMS_COORD_BACKEND": value}
    for call in (lambda: _coord_backend.selected_backend_name(env),
                 lambda: _coord_backend.get_backend(tmp_path / "bus", "alpha", environ=env)):
        with pytest.raises(_coord_backend.BackendNotEnabledError) as info:
            call()
        message = str(info.value)
        assert "is not selectable yet, because" in message and "PR-5c" in message
        for reader in ("--runner dispatch", "wake-ups", "dead-letter", "fleet status", "dashboard", "stale watchdog"):
            assert reader in message
    assert not _coord_backend.bus_db_primary_selected(env)
    assert not (tmp_path / "bus.db").exists() and not (tmp_path / "bus").exists()
    assert _coord_backend.DEFAULT_BACKEND == "maildir"


@pytest.mark.parametrize("value", ["bus-db", " BUS-DB "])
def test_once_selectable_bus_db_gets_the_bus_notify_folder(tmp_path: Path, value: str, bus_db_selectable: None) -> None:
    from agentteams._coord_notify import notify_dir_for

    assert _coord_backend.bus_db_primary_selected({"AGENTTEAMS_COORD_BACKEND": value})
    backend = _coord_backend.get_backend(tmp_path / "bus", "alpha", environ={"AGENTTEAMS_COORD_BACKEND": value})
    assert isinstance(backend, BusDbBackend) and backend.name == "bus-db"
    assert backend.db_path == tmp_path / "bus.db" and backend.bus_dir == tmp_path / "bus"
    assert backend.notify_dir == notify_dir_for(tmp_path / "bus")


@pytest.mark.parametrize("mode", ["dual", "bus-db"])
def test_c8_bus_db_modes_are_refused_under_exclusive(tmp_path: Path, mode: str, bus_db_selectable: None) -> None:
    env = {"AGENTTEAMS_COORD_BACKEND": mode, "AGENTTEAMS_COORD_EXCLUSIVE": "1"}
    with pytest.raises(_coord_backend.ExclusiveProfileError, match="C8"):
        _coord_backend.get_backend(tmp_path / "bus", "alpha", environ=env)
    assert not (tmp_path / "bus.db").exists()


def test_c9_bus_db_is_posix_only(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, bus_db_selectable: None) -> None:
    def not_posix() -> None:
        raise _local_db.UnsafeDatabasePathError("cannot verify database ownership or symlinks on this platform")

    monkeypatch.setattr(_local_db, "_require_posix", not_posix)
    with pytest.raises(_local_db.UnsafeDatabasePathError, match="platform"):
        _coord_backend.get_backend(tmp_path / "bus", "alpha", environ={"AGENTTEAMS_COORD_BACKEND": "bus-db"})


def test_unknown_backend_is_refused() -> None:
    with pytest.raises(ValueError, match="must be one of"):
        _coord_backend.selected_backend_name({"AGENTTEAMS_COORD_BACKEND": "postgres"})


def test_mcp_tool_reports_the_c8_refusal(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from agentteams.mcp_servers import _stdio
    from agentteams.mcp_servers import coord as coord_mcp

    monkeypatch.setenv("AGENTTEAMS_COORD_BACKEND", "dual")
    monkeypatch.setenv("AGENTTEAMS_COORD_EXCLUSIVE", "1")
    cfg = coord_mcp.CoordServerConfig(bus_dir=tmp_path / "bus", pinned_team="alpha", home_dir=tmp_path)
    with pytest.raises(_stdio.ToolError, match="C8"):
        coord_mcp.dispatch_tool("coord_claim", {}, None, cfg)


# ---------------------------------------------------------------------------
# Contract: the same operations behave the same on both backends
# ---------------------------------------------------------------------------

Factory = Callable[[str], CoordBackend]


@pytest.fixture(params=["maildir", "bus-db", "dual"])
def make(request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Factory:
    monkeypatch.delenv("AGENTTEAMS_COORD_EXCLUSIVE", raising=False)
    store = tmp_path / "store"
    store.mkdir(mode=0o700)
    if request.param == "maildir":
        return lambda team: MaildirBackend(store / "bus", team)
    if request.param == "dual":
        created: list[DualBackend] = []
        request.addfinalizer(lambda: _assert_dual_clean(store, created))
        monkeypatch.setenv("AGENTTEAMS_COORD_BACKEND", "dual")

        def dual(team: str) -> CoordBackend:
            backend = _coord_backend.get_backend(store / "bus", team)
            assert isinstance(backend, DualBackend)
            created.append(backend)
            return backend

        return dual
    from agentteams._coord_dual import default_bus_db_path
    from agentteams._coord_notify import notify_dir_for

    def bus_db(team: str) -> CoordBackend:  # built directly: bus-db cannot be selected until PR-5c
        bus = store / "bus"
        return BusDbBackend(default_bus_db_path(bus), team, notify_dir=notify_dir_for(bus), bus_dir=bus)

    return bus_db


def _assert_dual_clean(store: Path, backends: list[DualBackend]) -> None:
    """After every dual contract test: no mirror failed, and bus.db matches Maildir exactly."""
    from agentteams import _coord_dual

    assert sum(b.mirror_failures for b in backends) == 0
    report = _coord_dual.backend_diff(store / "bus")
    assert report["match"], report["differences"]


def test_backends_satisfy_the_protocol(make: Factory) -> None:
    assert isinstance(make("alpha"), CoordBackend)


def test_enqueue_inbox_and_sender_is_the_bound_team(make: Factory) -> None:
    env = make("beta").enqueue(recipient="alpha", subject="hello", body="world", priority="high")
    assert env["from"] == "beta" and env["to"] == "alpha" and env["priority"] == "high"
    inbox = make("alpha").inbox()
    assert [e["id"] for e in inbox] == [env["id"]]
    assert inbox[0]["from"] == "beta"


def test_c1_caller_cannot_choose_the_sender(make: Factory) -> None:
    with pytest.raises(ValueError, match="C1"):
        make("beta").enqueue(recipient="alpha", subject="s", body="b", sender="gamma")
    assert make("alpha").inbox() == []


def test_idempotent_enqueue(make: Factory) -> None:
    first = make("beta").enqueue(recipient="alpha", subject="s", body="b", idempotency_key="k-1")
    second = make("beta").enqueue(recipient="alpha", subject="s", body="b", idempotency_key="k-1")
    assert first["id"] == second["id"]
    assert len(make("alpha").inbox()) == 1


def test_claim_orders_by_priority_and_ack_replies(make: Factory) -> None:
    beta = make("beta")
    beta.enqueue(recipient="alpha", subject="low", body="b", priority="low")
    urgent = beta.enqueue(recipient="alpha", subject="urgent", body="b", priority="urgent")
    alpha = make("alpha")
    claimed = alpha.claim(lease_seconds=60)
    assert claimed is not None and claimed["id"] == urgent["id"] and claimed["attempt"] == 1
    assert alpha.get(urgent["id"], "cur") is not None
    res = alpha.ack(msg_id=urgent["id"], outcome="closed")
    assert res["status"] == "closed" and res["notified_sender"] == "beta"
    assert alpha.get(urgent["id"], "done") is not None
    replies = beta.inbox()
    assert len(replies) == 1 and replies[0]["in_reply_to"] == urgent["id"] and replies[0]["is_ack_reply"] is True
    # Acking an ack reply never answers it.
    reply_claim = beta.claim(lease_seconds=60)
    assert reply_claim is not None
    assert beta.ack(msg_id=reply_claim["id"], outcome="closed")["notified_sender"] is None
    assert alpha.inbox()[0]["subject"] == "low"


def test_ack_reply_is_addressed_to_the_agent_that_sent_the_task(make: Factory) -> None:
    alpha, beta = make("alpha"), make("beta")
    beta.enqueue(recipient="alpha", subject="s", body="b", from_agent="planner", to_agent="builder")
    alpha.ack(msg_id=alpha.claim()["id"], outcome="closed")
    (reply,) = beta.inbox()
    assert (reply["to_agent"], reply["from_agent"]) == ("planner", "builder")


def test_ack_completes_when_the_reply_cannot_be_sent(make: Factory, monkeypatch: pytest.MonkeyPatch) -> None:
    alpha, beta = make("alpha"), make("beta")
    beta.enqueue(recipient="alpha", subject="s", body="b")
    msg_id = alpha.claim()["id"]

    def refuse(*_args: object, **_kwargs: object) -> None:
        raise PermissionError("/private/path")

    monkeypatch.setattr("agentteams._coord_bus.enqueue_message", refuse)
    monkeypatch.setattr("agentteams._bus_db.enqueue_bus_db", refuse)
    res = alpha.ack(msg_id=msg_id, outcome="closed")
    assert res["reply"]["notified"] is False and "PermissionError" in res["reply"]["reason"]
    assert "/private/path" not in res["reply"]["reason"]
    assert alpha.get(msg_id, "done") is not None and beta.inbox() == []


def test_ack_of_an_unclaimed_message_fails(make: Factory) -> None:
    env = make("beta").enqueue(recipient="alpha", subject="s", body="b")
    with pytest.raises(FileNotFoundError):
        make("alpha").ack(msg_id=env["id"])


def test_renew_extends_the_lease(make: Factory) -> None:
    make("beta").enqueue(recipient="alpha", subject="s", body="b")
    alpha = make("alpha")
    claimed = alpha.claim(lease_seconds=60)
    assert claimed is not None
    res = alpha.renew(msg_id=claimed["id"], extend_seconds=120, now=_NOW)
    assert res["lease_renewals"] == 1 and res["lease_seconds"] == 120
    assert res["lease_expires_at"] == "2026-12-15T12:02:00Z"
    with pytest.raises(ValueError):
        alpha.renew(msg_id=claimed["id"], extend_seconds=5)


def test_nack_requeues_with_a_delay(make: Factory) -> None:
    make("beta").enqueue(recipient="alpha", subject="s", body="b")
    alpha = make("alpha")
    claimed = alpha.claim(lease_seconds=60)
    assert claimed is not None
    now = _dt.datetime.now(_dt.timezone.utc)
    res = alpha.nack(msg_id=claimed["id"], reason="busy", retry_after_seconds=600, now=now)
    assert res["action"] == "requeued" and res["not_before"]
    assert alpha.eligible(now=now) == []
    later = alpha.eligible(now=now + _dt.timedelta(seconds=601))
    assert [e["id"] for e in later] == [claimed["id"]]
    assert later[0]["last_nack_reason"] == "busy"


def test_permanent_nack_dead_letters_and_bounces(make: Factory) -> None:
    env = make("beta").enqueue(recipient="alpha", subject="s", body="b")
    alpha = make("alpha")
    alpha.claim(lease_seconds=60)
    res = alpha.nack(msg_id=env["id"], reason="bad input", permanent=True)
    assert res["action"] == "dlq" and res["bounced_to"] == "beta"
    bounce = make("beta").inbox()
    assert len(bounce) == 1 and bounce[0]["message_type"] == "dlq-bounce" and bounce[0]["in_reply_to"] == env["id"]
    assert alpha.get(env["id"], "dlq") is not None


def test_expire_dead_letters_past_ttl_and_bounces(make: Factory) -> None:
    beta = make("beta")
    stale = beta.enqueue(recipient="alpha", subject="old", body="b", expires_at=_PAST)
    fresh = beta.enqueue(recipient="alpha", subject="new", body="b", expires_at="2027-01-01T00:00:00Z")
    alpha = make("alpha")
    assert [e["id"] for e in alpha.eligible(now=_NOW)] == [fresh["id"]]
    res = alpha.expire(now=_NOW)
    assert res["expired"] == [stale["id"]]
    assert [b["bounced_to"] for b in res["bounced"]] == ["beta"]
    assert [e["id"] for e in alpha.inbox()] == [fresh["id"]]
    assert beta.inbox()[0]["message_type"] == "dlq-bounce"


def test_bounce_never_bounces(make: Factory) -> None:
    env = make("beta").enqueue(recipient="alpha", subject="s", body="b")
    alpha = make("alpha")
    alpha.claim(lease_seconds=60)
    alpha.nack(msg_id=env["id"], reason="drop", permanent=True)
    beta = make("beta")
    bounce = beta.claim(lease_seconds=60)
    assert bounce is not None and bounce["message_type"] == "dlq-bounce"
    assert beta.nack(msg_id=bounce["id"], reason="drop", permanent=True)["bounced_to"] is None
    assert alpha.inbox() == []


def test_correlation_wait(make: Factory) -> None:
    beta = make("beta")
    beta.enqueue(recipient="alpha", subject="other", body="b", correlation_id="conv-2")
    target = beta.enqueue(recipient="alpha", subject="mine", body="b", correlation_id="conv-1")
    alpha = make("alpha")
    hit = alpha.wait_for_correlation("conv-1", timeout=0.5, poll_interval=0.05)
    assert hit is not None and hit["id"] == target["id"]
    assert alpha.wait_for_correlation("conv-9", timeout=0.1, poll_interval=0.05) is None


def test_bus_db_backend_has_every_maildir_method() -> None:
    import inspect

    public = [n for n, _ in inspect.getmembers(MaildirBackend, callable) if not n.startswith("_")]
    for name in public:
        assert hasattr(BusDbBackend, name), name
        maildir = set(inspect.signature(getattr(MaildirBackend, name)).parameters) - {"options", "fields"}
        assert maildir <= set(inspect.signature(getattr(BusDbBackend, name)).parameters), name
    assert "instance_id" in inspect.signature(BusDbBackend.claim_specific).parameters  # as #809 adds to Maildir


def test_claim_agent_filter(make: Factory) -> None:
    beta = make("beta")
    mine = beta.enqueue(recipient="alpha", subject="mine", body="b", to_agent="worker")
    beta.enqueue(recipient="alpha", subject="other", body="b", to_agent="reviewer", priority="urgent")
    claimed = make("alpha").claim(lease_seconds=60, agent="worker")
    assert claimed is not None and claimed["id"] == mine["id"]


def test_reclaim_returns_expired_leases_and_dead_letters(make: Factory) -> None:
    beta = make("beta")
    first = beta.enqueue(recipient="alpha", subject="one", body="b")
    alpha = make("alpha")
    claimed = alpha.claim(lease_seconds=60)
    assert claimed is not None and claimed["id"] == first["id"]
    later = _dt.datetime.now(_dt.timezone.utc) + _dt.timedelta(hours=1)
    assert alpha.reclaim(max_attempts=3, now=later) == {"reclaimed": [first["id"]], "dead_lettered": []}
    assert [e["id"] for e in alpha.inbox()] == [first["id"]]
    assert alpha.claim(lease_seconds=60) is not None
    res = alpha.reclaim(max_attempts=2, now=later + _dt.timedelta(hours=1))
    assert res == {"reclaimed": [], "dead_lettered": [first["id"]]}
    assert alpha.get(first["id"], "dlq") is not None
    assert [b["message_type"] for b in beta.inbox()] == ["dlq-bounce"]


def test_ack_writes_a_receipt(make: Factory, tmp_path: Path) -> None:
    env = make("beta").enqueue(recipient="alpha", subject="receipt me", body="done body")
    alpha = make("alpha")
    alpha.claim(lease_seconds=60)
    res = alpha.ack(msg_id=env["id"], outcome="closed", receipt_dir=tmp_path / "receipts")
    receipt = Path(res["receipt_path"])
    assert receipt.is_file() and "receipt me" in receipt.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# C8: no bus.db under the exclusive profile
# ---------------------------------------------------------------------------


def test_c8_bus_db_backend_refuses_under_exclusive(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENTTEAMS_COORD_EXCLUSIVE", "1")
    with pytest.raises(_coord_backend.ExclusiveProfileError, match="C8"):
        BusDbBackend(tmp_path / "bus.db", "alpha")
    assert not (tmp_path / "bus.db").exists()


def test_c8_bus_db_backend_constructs_outside_exclusive(tmp_path: Path) -> None:
    assert BusDbBackend(tmp_path / "bus.db", "alpha", environ={"AGENTTEAMS_COORD_EXCLUSIVE": "0"}).team == "alpha"


def test_mcp_server_uses_the_shared_exclusive_check(monkeypatch: pytest.MonkeyPatch) -> None:
    from agentteams.mcp_servers import coord as coord_mcp

    monkeypatch.setenv("AGENTTEAMS_COORD_EXCLUSIVE", "1")
    assert coord_mcp._config_from_env(force_read_only=False).exclusive_profile is True
    monkeypatch.setenv("AGENTTEAMS_COORD_EXCLUSIVE", "0")
    assert coord_mcp._config_from_env(force_read_only=False).exclusive_profile is False


# ---------------------------------------------------------------------------
# Watermark: written only after the transaction commits
# ---------------------------------------------------------------------------


def test_watermark_is_written_after_commit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AGENTTEAMS_COORD_EXCLUSIVE", raising=False)
    db = tmp_path / "bus.db"
    seen: list[tuple[str, int]] = []
    real = _bus_db.write_notify_watermark

    def spy(notify_dir: Path, *, team: str, pending: int, seq: int) -> Path:
        other = sqlite3.connect(str(db))  # a second connection sees only committed rows
        try:
            committed = other.execute(
                "SELECT COUNT(*) FROM bus_messages WHERE recipient = ? AND state = 'new'", (team,)
            ).fetchone()[0]
        finally:
            other.close()
        seen.append((team, committed))
        assert committed == pending, "watermark written before its transaction committed"
        return real(notify_dir, team=team, pending=pending, seq=seq)

    monkeypatch.setattr(_bus_db, "write_notify_watermark", spy)
    beta = BusDbBackend(db, "beta", notify_dir=tmp_path / "notify")
    alpha = BusDbBackend(db, "alpha", notify_dir=tmp_path / "notify")
    beta.enqueue(recipient="alpha", subject="s", body="b")
    beta.enqueue(recipient="alpha", subject="old", body="b", expires_at=_PAST)
    alpha.expire(now=_NOW)
    claimed = alpha.claim(lease_seconds=60)
    assert claimed is not None
    alpha.nack(msg_id=claimed["id"], reason="drop", permanent=True)
    assert ("alpha", 1) in seen and ("alpha", 2) in seen and ("beta", 1) in seen


# ---------------------------------------------------------------------------
# C3: every ancestor folder is checked, not only the parent
# ---------------------------------------------------------------------------


def _private_dir(path: Path) -> Path:
    """Make *path* and every missing parent ``0o700`` (``mkdir(parents=True)`` uses the umask for parents)."""
    missing = [p for p in (path, *path.parents) if not p.exists()]
    for p in reversed(missing):
        p.mkdir(mode=0o700)
        os.chmod(p, 0o700)
    return path


def test_c3_accepts_private_ancestors(tmp_path: Path) -> None:
    base = _private_dir(tmp_path / "a" / "b")
    _local_db.verify_ancestors(base / "not-yet")


def test_c3_refuses_a_symlinked_ancestor(tmp_path: Path) -> None:
    real = _private_dir(tmp_path / "real" / "deep")
    (tmp_path / "link").symlink_to(real.parent, target_is_directory=True)
    with pytest.raises(_local_db.UnsafeDatabasePathError, match="symlinked ancestor"):
        _local_db.verify_ancestors(tmp_path / "link" / "deep" / "store")
    with pytest.raises(_local_db.UnsafeDatabasePathError):
        with _bus_db.open_bus_db(tmp_path / "link" / "deep" / "store" / "bus.db"):
            pass
    assert not (real / "store").exists()


def test_c3_refuses_a_foreign_owned_ancestor(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    base = _private_dir(tmp_path / "a" / "b")
    monkeypatch.setattr(_local_db.os, "getuid", lambda: 4242)  # every folder we own now looks foreign
    with pytest.raises(_local_db.UnsafeDatabasePathError, match="owned by another user"):
        _local_db.verify_ancestors(base / "store")


def test_c3_refuses_a_group_writable_ancestor(tmp_path: Path) -> None:
    base = _private_dir(tmp_path / "a" / "b")
    os.chmod(tmp_path / "a", 0o775)
    with pytest.raises(_local_db.UnsafeDatabasePathError, match="group/world-writable"):
        _local_db.verify_ancestors(base / "store")
    with pytest.raises(_local_db.UnsafeDatabasePathError):
        with _bus_db.open_bus_db(base / "store" / "bus.db"):
            pass


def test_c3_stops_at_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    outer = _private_dir(tmp_path / "outer")
    home = _private_dir(outer / "home")
    os.chmod(outer, 0o777)  # above $HOME: not ours to judge
    monkeypatch.setenv("HOME", str(home))
    _local_db.verify_ancestors(home / ".agentteams")
    os.chmod(outer, 0o700)


# ---------------------------------------------------------------------------
# Readers do not bypass the seam
# ---------------------------------------------------------------------------

_LISTING = re.compile(r"\.(glob|rglob|iterdir)\(|os\.(listdir|scandir)\(")
_BUCKET_PATH = re.compile(r"""(\w+)\s*=\s*[^\n]*/\s*["'](new|cur)["']""")
_INLINE = re.compile(r"""["'](new|cur)["']\s*\)?\s*\.(glob|rglob|iterdir)\(|\[["'](new|cur)["']\]\s*\.(glob|rglob|iterdir)\(""")
_SEAM = "agentteams/_coord_backend.py"


def test_no_maildir_bucket_listing_outside_the_backend() -> None:
    offenders: list[str] = []
    for path in sorted((REPO / "agentteams").rglob("*.py")):
        rel = path.relative_to(REPO).as_posix()
        if rel == _SEAM:
            continue
        text = path.read_text(encoding="utf-8")
        bucket_vars = {m.group(1) for m in _BUCKET_PATH.finditer(text)}
        for lineno, line in enumerate(text.splitlines(), 1):
            if _INLINE.search(line):
                offenders.append(f"{rel}:{lineno}")
                continue
            if _LISTING.search(line) and any(re.search(rf"\b{re.escape(v)}\b", line) for v in bucket_vars):
                offenders.append(f"{rel}:{lineno}")
    assert offenders == [], (
        "List Maildir new/ or cur/ only through agentteams._coord_backend.MaildirBackend: " + ", ".join(offenders)
    )


def test_the_grep_guard_catches_a_direct_listing() -> None:
    sample = 'new_dir = bus_dir / team / "new"\nfor p in sorted(new_dir.glob("*.json")):\n'
    bucket_vars = {m.group(1) for m in _BUCKET_PATH.finditer(sample)}
    assert bucket_vars == {"new_dir"}
    assert _LISTING.search(sample.splitlines()[1])
    assert _INLINE.search('x = list((tdir / "cur").glob("*.json"))')
    assert _INLINE.search('for p in dirs["new"].glob("*.json"):')
    assert not _INLINE.search('for p in coord_dir.glob("*.md"):')


# ---------------------------------------------------------------------------
# While bus-db is refused, maildir and dual do what they did before PR-5b
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("mode", ["", "maildir", "dual"])
def test_the_daemon_drains_nothing_and_creates_no_bus_db_outside_bus_db(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str) -> None:
    from agentteams import _bus_db_transfer, _coord_bus, coord_daemon

    monkeypatch.delenv("AGENTTEAMS_COORD_EXCLUSIVE", raising=False)
    monkeypatch.setenv("AGENTTEAMS_COORD_BACKEND", mode)
    store = tmp_path / "store"
    store.mkdir(mode=0o700)
    bus, root = store / "bus", store / "ws"
    root.mkdir()
    path = _coord_bus.enqueue_message(bus, recipient="alpha", sender="beta", subject="s", body="b")
    for _ in range(2):
        rows = coord_daemon.poll_once(bus, {"alpha": root}, dry_run=False)
        assert not [r for r in rows if "drain" in r["action"]]
    assert path.is_file() and not list((bus / "alpha").glob("done/*.json"))
    assert not (store / "bus.db").exists()  # dual mirrors only what goes through its backend
    assert _bus_db_transfer.drain_tick(bus, ["alpha"]) == []


def test_a_bus_db_setting_reaches_no_bus_db_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from agentteams import _bus_db_transfer, _coord_bus, coord_daemon

    monkeypatch.delenv("AGENTTEAMS_COORD_EXCLUSIVE", raising=False)
    store = tmp_path / "store"
    store.mkdir(mode=0o700)
    bus, root = store / "bus", store / "ws"
    root.mkdir()
    path = _coord_bus.enqueue_message(bus, recipient="alpha", sender="beta", subject="s", body="b")
    monkeypatch.setenv("AGENTTEAMS_COORD_BACKEND", "bus-db")
    assert _bus_db_transfer.drain_tick(bus, ["alpha"]) == []
    assert [p for p, _ in _coord_backend.inbox_pairs(bus, "alpha")] == [path]
    with pytest.raises(_coord_backend.BackendNotEnabledError):  # as before PR-5b
        coord_daemon.poll_once(bus, {"alpha": root}, dry_run=False)
    assert path.is_file() and not (store / "bus.db").exists()


@pytest.mark.parametrize("mode", ["maildir", "dual"])
def test_the_maildir_watermark_never_reads_bus_db_outside_bus_db(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mode: str) -> None:
    from agentteams import _coord_notify
    from agentteams._coord_dual import default_bus_db_path

    monkeypatch.delenv("AGENTTEAMS_COORD_EXCLUSIVE", raising=False)
    monkeypatch.setenv("AGENTTEAMS_COORD_BACKEND", mode)
    store = tmp_path / "store"
    store.mkdir(mode=0o700)
    bus = store / "bus"
    BusDbBackend(default_bus_db_path(bus), "beta", bus_dir=bus).enqueue(recipient="alpha", subject="s", body="b")
    opened: list[str] = []
    monkeypatch.setattr(_coord_notify, "_bus_db_pending_ids", lambda *a: opened.append("bus.db") or set())
    _coord_notify.refresh_maildir_watermark(bus, "alpha")
    assert opened == [] and _coord_notify.read_watermark(bus, "alpha")["pending"] == 0
