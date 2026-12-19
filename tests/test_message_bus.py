"""agentteams.message_bus: every switch takes effect, or its combination is refused."""

from __future__ import annotations

import dataclasses
import threading
from pathlib import Path
from typing import Any, Callable

import pytest

from agentteams import _coord_backend
from agentteams.message_bus import (
    AGENTIC_DEVELOPMENT,
    SIMULATION,
    BusFeatures,
    FeatureConflictError,
    FeatureDisabledError,
    MessageBus,
)

NAMES = [f.name for f in dataclasses.fields(BusFeatures)]
HOME_PATH = "/" + "Users/someone/secret.txt"


def _sim(**on: bool) -> MessageBus:
    return MessageBus(features=dataclasses.replace(SIMULATION, **on))


def _send(bus: MessageBus, **fields: Any) -> dict[str, Any]:
    return bus.endpoint("beta").enqueue(**{"recipient": "alpha", "subject": "s", "body": "b", **fields})


def _claimed(bus: MessageBus) -> tuple[Any, str]:
    _send(bus)
    alpha = bus.endpoint("alpha")
    return alpha, alpha.claim()["id"]


# -- presets and construction ---------------------------------------------------------------------


def test_defaults_are_agentic_development() -> None:
    assert BusFeatures() == AGENTIC_DEVELOPMENT
    assert [n for n in NAMES if not getattr(AGENTIC_DEVELOPMENT, n)] == ["journal"]


def test_default_bus_is_exactly_the_existing_backend(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AGENTTEAMS_COORD_BACKEND", raising=False)
    endpoint = MessageBus(bus_dir=tmp_path).endpoint("alpha")
    assert type(endpoint) is type(_coord_backend.get_backend(tmp_path, "alpha"))


def test_store_and_bus_dir_must_agree(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="explicit bus_dir"):
        MessageBus()
    with pytest.raises(ValueError, match="only used with"):
        MessageBus(features=SIMULATION, bus_dir=tmp_path)
    with pytest.raises(TypeError):
        MessageBus(features={"journal": True})  # type: ignore[arg-type]


@pytest.mark.parametrize("name", NAMES)
def test_values_must_be_booleans(name: str) -> None:
    with pytest.raises(TypeError, match=name):
        BusFeatures(**{name: 1})  # type: ignore[arg-type]


def test_from_mapping() -> None:
    assert BusFeatures.from_mapping({}) == AGENTIC_DEVELOPMENT
    assert BusFeatures.from_mapping(SIMULATION.to_dict()) == SIMULATION
    assert BusFeatures.from_mapping({"priorities": True}, base=SIMULATION).priorities is True
    with pytest.raises(ValueError, match="prioritys"):
        BusFeatures.from_mapping({"prioritys": True})
    with pytest.raises(TypeError):
        BusFeatures.from_mapping({"priorities": "false"})  # type: ignore[dict-item]


def test_digest_pins_the_switches() -> None:
    assert len(SIMULATION.digest()) == 64
    assert BusFeatures.from_mapping(SIMULATION.to_dict()).digest() == SIMULATION.digest()
    assert len({SIMULATION.digest(), AGENTIC_DEVELOPMENT.digest(), _sim(priorities=True).features.digest()}) == 3


@pytest.mark.parametrize("changes", [
    {"wall_clock": False}, {"dead_letter_bounce": False}, {"opsec_screen": False}, {"journal": True},
    {"expiry": False},
])
def test_disk_refuses_what_it_cannot_honour(changes: dict[str, bool]) -> None:
    with pytest.raises(FeatureConflictError):
        dataclasses.replace(AGENTIC_DEVELOPMENT, **changes)


def test_memory_refuses_encryption() -> None:
    with pytest.raises(FeatureConflictError):
        dataclasses.replace(SIMULATION, encryption=True)


# -- each switch, in memory and on disk -----------------------------------------------------------

FIELD_CASES = [
    ("priorities", {"priority": "urgent"}),
    ("agent_addressing", {"to_agent": "worker"}),
    ("agent_addressing", {"from_agent": "worker"}),
    ("conversations", {"correlation_id": "conv-1"}),
    ("conversations", {"in_reply_to": "m1"}),
    ("idempotency", {"idempotency_key": "k"}),
    ("expiry", {"expires_at": "2100-01-01T00:00:00Z"}),
    ("artifacts", {"artifacts": [{"path": "~/a.txt", "sha256": "0" * 64}]}),
]


def _disk_off(name: str) -> dict[str, bool]:
    return {"expiry": False, "lease_recovery": False} if name == "expiry" else {name: False}


def _buses(name: str, tmp_path: Path) -> list[tuple[MessageBus, bool]]:
    """Return (bus, feature is on) for both stores with the feature on and off."""
    disk = dataclasses.replace(AGENTIC_DEVELOPMENT, **_disk_off(name))
    return [
        (_sim(**{name: True}), True),
        (_sim(**{name: False}), False),
        (MessageBus(bus_dir=tmp_path / "on"), True),
        (MessageBus(features=disk, bus_dir=tmp_path / "off"), False),
    ]


@pytest.mark.parametrize(("name", "fields"), FIELD_CASES)
def test_message_fields_follow_their_switch(name: str, fields: dict[str, Any], tmp_path: Path) -> None:
    for bus, on in _buses(name, tmp_path):
        if on:
            assert _send(bus, **fields)[next(iter(fields))]
        else:
            with pytest.raises(FeatureDisabledError, match=name):
                _send(bus, **fields)
            assert bus.endpoint("alpha").inbox() == []


OPERATION_CASES: list[tuple[str, Callable[[Any, str], Any]]] = [
    ("delayed_retry", lambda a, i: a.nack(msg_id=i, reason="r", retry_after_seconds=5)),
    ("lease_recovery", lambda a, i: a.renew(msg_id=i)),
    ("lease_recovery", lambda a, i: a.reclaim()),
    ("expiry", lambda a, i: a.expire()),
    ("agent_addressing", lambda a, i: a.claim(agent="worker") or True),
    ("conversations", lambda a, i: a.eligible(correlation_id="c") == []),
    ("conversations", lambda a, i: a.wait_for_correlation("c", timeout=0.01, poll_interval=0.01) is None),
]


@pytest.mark.parametrize(("name", "call"), OPERATION_CASES)
def test_operations_follow_their_switch(name: str, call: Callable[[Any, str], Any], tmp_path: Path) -> None:
    for bus, on in _buses(name, tmp_path):
        alpha, msg_id = _claimed(bus)
        if on:
            assert call(alpha, msg_id)
        else:
            with pytest.raises(FeatureDisabledError, match=name):
                call(alpha, msg_id)


def test_ack_replies_switch(tmp_path: Path) -> None:
    for bus, on in _buses("ack_replies", tmp_path):
        alpha, msg_id = _claimed(bus)
        if not on:
            with pytest.raises(FeatureDisabledError, match="ack_replies"):
                alpha.ack(msg_id=msg_id, reply_body="done")
        assert alpha.ack(msg_id=msg_id)["reply"]["notified"] is on
        assert len(bus.endpoint("beta").inbox()) == int(on)


def test_ack_receipts_switch(tmp_path: Path) -> None:
    for n, (bus, on) in enumerate(_buses("ack_receipts", tmp_path)):
        alpha, msg_id = _claimed(bus)
        target = tmp_path / f"receipts-{n}"
        if on:
            assert Path(alpha.ack(msg_id=msg_id, receipt_dir=target)["receipt_path"]).is_file()
        else:
            with pytest.raises(FeatureDisabledError, match="ack_receipts"):
                alpha.ack(msg_id=msg_id, receipt_dir=target)
            assert not target.exists() and alpha.get(msg_id, "cur") is not None


def test_encryption_switch_on_disk(tmp_path: Path) -> None:
    features = dataclasses.replace(AGENTIC_DEVELOPMENT, encryption=False)
    bus = MessageBus(features=features, bus_dir=tmp_path)
    with pytest.raises(FeatureDisabledError, match="encryption"):
        _send(bus, encryption={"mode": "required"})
    alpha, msg_id = _claimed(bus)
    with pytest.raises(FeatureDisabledError, match="encryption"):
        alpha.ack(msg_id=msg_id, encryption={"mode": "required"})


def test_dead_letter_bounce_switch() -> None:
    for on in (True, False):
        bus = _sim(dead_letter_bounce=on)
        alpha, msg_id = _claimed(bus)
        assert alpha.nack(msg_id=msg_id, reason="r", permanent=True)["bounced_to"] == ("beta" if on else None)
        assert len(bus.endpoint("beta").inbox()) == int(on)


def test_opsec_screen_switch() -> None:
    assert _send(_sim(), body=HOME_PATH)["body"] == HOME_PATH
    with pytest.raises(ValueError):
        _send(_sim(opsec_screen=True), body=HOME_PATH)


def test_wall_clock_switch() -> None:
    first = _send(_sim())
    assert (first["id"], first["ts"]) == ("m0000000001", "2000-01-01T00:00:00Z")
    live = _sim(wall_clock=True)
    assert _send(live)["id"].startswith("2")
    with pytest.raises(FeatureDisabledError):
        live.advance(1)


def test_journal_switch(tmp_path: Path) -> None:
    bus = _sim()
    alpha, msg_id = _claimed(bus)
    alpha.ack(msg_id=msg_id)
    assert [(e["seq"], e["op"], e["endpoint"]) for e in bus.journal()] == [
        (1, "enqueue", "beta"), (2, "claim", "alpha"), (3, "ack", "alpha")]
    bus.journal()[0]["detail"]["body"] = "changed"
    assert bus.journal()[0]["detail"]["body"] == "b"
    for other in (_sim(journal=False), MessageBus(bus_dir=tmp_path)):
        with pytest.raises(FeatureDisabledError):
            other.journal()


def test_memory_bus_writes_no_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    alpha, msg_id = _claimed(_sim())
    alpha.ack(msg_id=msg_id)
    assert list(tmp_path.iterdir()) == []


def test_environment_cannot_change_features(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENTTEAMS_COORD_BACKEND", "dual")
    bus = _sim()
    assert bus.features == SIMULATION and bus.endpoint("alpha").name == "memory"


# -- protections without a switch -----------------------------------------------------------------


def test_sender_is_always_the_endpoint() -> None:
    bus = _sim()
    with pytest.raises(ValueError, match="C1"):
        _send(bus, sender="gamma")
    assert bus.endpoint("alpha").inbox() == [] and _send(bus)["from"] == "beta"


def test_validation_is_always_on() -> None:
    bus = _sim()
    with pytest.raises(ValueError):
        bus.endpoint("../x")
    with pytest.raises(ValueError):
        _send(bus, recipient="../x")
    with pytest.raises(ValueError):
        _send(bus, body="x" * (1 << 20))
    with pytest.raises(TypeError):
        _send(bus, colour="red")


def test_caller_cannot_change_stored_messages() -> None:
    bus = _sim()
    sent = _send(bus)
    sent["body"] = "changed"
    alpha = bus.endpoint("alpha")
    alpha.inbox()[0]["body"] = "changed"
    claimed = alpha.claim()
    assert claimed["body"] == "b"
    claimed["from"] = "gamma"
    assert alpha.get(claimed["id"], "cur")["from"] == "beta"


def test_one_endpoint_cannot_take_anothers_message() -> None:
    bus = _sim()
    _, msg_id = _claimed(bus)
    other = bus.endpoint("gamma")
    assert other.claim() is None and other.get(msg_id, "cur") is None
    with pytest.raises(FileNotFoundError):
        other.ack(msg_id=msg_id)


# -- order, determinism and threads ---------------------------------------------------------------


def test_messages_are_claimed_in_send_order() -> None:
    for wall_clock in (True, False):
        bus = _sim(wall_clock=wall_clock)
        sent = [_send(bus)["id"] for _ in range(50)]
        alpha = bus.endpoint("alpha")
        assert [alpha.claim()["id"] for _ in sent] == sent


def test_same_calls_give_the_same_journal() -> None:
    def run() -> list[dict[str, Any]]:
        bus = _sim(expiry=True, delayed_retry=True, lease_recovery=True, dead_letter_bounce=True, priorities=True)
        _send(bus, priority="low")
        _send(bus, priority="urgent", correlation_id="c")
        _send(bus, expires_at="2000-01-01T00:00:30Z")
        alpha = bus.endpoint("alpha")
        alpha.nack(msg_id=alpha.claim(lease_seconds=10)["id"], reason="later", retry_after_seconds=60)
        alpha.claim(lease_seconds=10)
        bus.advance(61)
        alpha.reclaim()
        alpha.ack(msg_id=alpha.claim()["id"])
        return bus.journal()

    first = run()
    assert first == run()
    assert {"enqueue", "claim", "nack", "reclaim", "dead-letter", "ack"} == {e["op"] for e in first}


def test_logical_clock() -> None:
    bus = _sim(delayed_retry=True)
    alpha, msg_id = _claimed(bus)
    alpha.nack(msg_id=msg_id, reason="r", retry_after_seconds=10)
    bus.advance(9)
    assert alpha.claim() is None
    bus.advance(1)
    assert alpha.claim()["id"] == msg_id
    for bad in (-1, 1.5, True):
        with pytest.raises(ValueError):
            bus.advance(bad)  # type: ignore[arg-type]


def test_concurrent_claims_never_share_a_message() -> None:
    bus = _sim()
    for _ in range(200):
        _send(bus)
    got: list[str] = []

    def worker() -> None:
        alpha = bus.endpoint("alpha")
        while (message := alpha.claim()) is not None:
            got.append(message["id"])

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(got) == len(set(got)) == 200
