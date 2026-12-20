"""message_bus.py — import the coordination bus as a library, with every optional feature a boolean.

:class:`BusFeatures` names each optional feature of the bus as one boolean. Its defaults are the agentic-development
bus exactly as the ``agentteams-coord`` tools run it, so ``MessageBus(bus_dir=...)`` changes nothing. An embedding
program (for example an agent-based model) imports this module, switches features off, and gets a bus that fits it::

    from agentteams.message_bus import SIMULATION, MessageBus

    bus = MessageBus(features=SIMULATION)
    bus.endpoint("trader-0").enqueue(recipient="critic", subject="quote", body="Check 55.")
    msg = bus.endpoint("critic").claim()

Two rules keep the switches honest:

- A switch that is off is refused at the point of use (:class:`FeatureDisabledError`), never silently ignored.
- A combination the selected store cannot honour is refused at construction (:class:`FeatureConflictError`).

Protections are not features and have no switch: the sender is always the bound endpoint (C1), slugs, ids and sizes
are always validated, and the ``exclusive`` profile rules of :mod:`agentteams._coord_backend` still apply. The OPSEC
text screen can be switched off only for the in-memory store, whose messages never leave the process. No environment
variable or file changes a feature: only the importing code does.
"""

from __future__ import annotations

import dataclasses
import datetime as _dt
import hashlib
import json
from pathlib import Path
from typing import Any, Mapping

from agentteams._coord_backend import CoordBackend, get_backend
from agentteams._coord_memory import MemoryBackend, MemoryStore


class FeatureDisabledError(ValueError):
    """The caller used a bus feature that is switched off."""


class FeatureConflictError(ValueError):
    """The selected store cannot honour this combination of switches."""


@dataclasses.dataclass(frozen=True)
class BusFeatures:
    """One boolean per optional bus feature. The defaults are the agentic-development bus.

    Attributes:
        persistent_store: Keep messages on disk, shared between processes. Off: in this process's memory only.
        wall_clock: Stamp ids and times from the system clock. Off: sequential ids and a logical clock that moves
            only through :meth:`MessageBus.advance`, so the same calls always give the same messages.
        priorities: Accept ``priority`` and claim urgent messages first.
        agent_addressing: Accept ``to_agent`` / ``from_agent`` and the ``agent`` claim filter.
        conversations: Accept ``correlation_id`` / ``in_reply_to`` and the correlation wait.
        idempotency: Accept ``idempotency_key`` to deduplicate sends.
        expiry: Accept ``expires_at`` and run :meth:`expire`.
        delayed_retry: Accept a non-zero ``retry_after_seconds`` on a nack.
        lease_recovery: Run :meth:`renew` and :meth:`reclaim`.
        dead_letter_bounce: Tell the sender when a message is dead-lettered.
        ack_replies: Reply to the sender automatically when its message is completed.
        ack_receipts: Accept ``receipt_dir`` and write a Markdown receipt.
        artifacts: Accept SHA-256-pinned file pointers.
        encryption: Accept an ``encryption`` configuration.
        opsec_screen: Refuse text that holds an absolute home path.
        journal: Keep an ordered in-memory record of every operation (:meth:`MessageBus.journal`).
    """

    persistent_store: bool = True
    wall_clock: bool = True
    priorities: bool = True
    agent_addressing: bool = True
    conversations: bool = True
    idempotency: bool = True
    expiry: bool = True
    delayed_retry: bool = True
    lease_recovery: bool = True
    dead_letter_bounce: bool = True
    ack_replies: bool = True
    ack_receipts: bool = True
    artifacts: bool = True
    encryption: bool = True
    opsec_screen: bool = True
    journal: bool = False

    def __post_init__(self) -> None:
        """Refuse non-boolean values and combinations no store can honour.

        Raises:
            TypeError: If a value is not a ``bool``.
            FeatureConflictError: If the switches contradict the store they select.
        """
        for field in dataclasses.fields(self):
            if not isinstance(getattr(self, field.name), bool):
                raise TypeError(f"{field.name} must be True or False, not {getattr(self, field.name)!r}")
        if self.persistent_store:
            needs_on = [n for n in ("wall_clock", "dead_letter_bounce", "opsec_screen") if not getattr(self, n)]
            if needs_on:
                raise FeatureConflictError(f"persistent_store=True requires {', '.join(needs_on)}=True")
            if self.journal:
                raise FeatureConflictError("journal=True requires persistent_store=False")
            if self.lease_recovery and not self.expiry:
                raise FeatureConflictError("on disk, lease recovery also expires messages: switch both off, or neither")
        elif self.encryption:
            raise FeatureConflictError("encryption=True requires persistent_store=True")

    @classmethod
    def from_mapping(cls, values: Mapping[str, bool], *, base: "BusFeatures | None" = None) -> "BusFeatures":
        """Build switches from a mapping (for example a JSON config), on top of *base*.

        Args:
            values: Feature name to boolean. Names left out keep *base*'s value.
            base: Starting switches; defaults to :data:`AGENTIC_DEVELOPMENT`.

        Returns:
            The combined switches.

        Raises:
            ValueError: If a name is not a feature.
            TypeError: If a value is not a ``bool``.
            FeatureConflictError: If the combination cannot be honoured.
        """
        unknown = sorted(set(values) - {f.name for f in dataclasses.fields(cls)})
        if unknown:
            raise ValueError(f"unknown bus feature(s): {', '.join(unknown)}")
        return dataclasses.replace(base if base is not None else AGENTIC_DEVELOPMENT, **values)

    def to_dict(self) -> dict[str, bool]:
        """Return every switch with its explicit value, for a run record.

        Returns:
            Feature name to boolean, in declaration order.

        Raises:
            Nothing.
        """
        return dataclasses.asdict(self)

    def digest(self) -> str:
        """Return the sha256 of the switches, so a run record can pin them.

        Returns:
            A 64-character lowercase hex digest.

        Raises:
            Nothing.
        """
        return hashlib.sha256(json.dumps(self.to_dict(), sort_keys=True).encode("utf-8")).hexdigest()


#: The default: the bus as the ``agentteams-coord`` tools run it.
AGENTIC_DEVELOPMENT = BusFeatures()

#: A reproducible in-process bus for simulations: no disk, no system clock, no automatic messages, full journal.
SIMULATION = BusFeatures(
    persistent_store=False,
    wall_clock=False,
    priorities=False,
    agent_addressing=True,
    conversations=True,
    idempotency=False,
    expiry=False,
    delayed_retry=False,
    lease_recovery=False,
    dead_letter_bounce=False,
    ack_replies=False,
    ack_receipts=False,
    artifacts=False,
    encryption=False,
    opsec_screen=False,
    journal=True,
)

#: Message fields each feature unlocks.
_FIELD_FEATURE: dict[str, str] = {
    "priority": "priorities",
    "to_agent": "agent_addressing",
    "from_agent": "agent_addressing",
    "correlation_id": "conversations",
    "in_reply_to": "conversations",
    "idempotency_key": "idempotency",
    "expires_at": "expiry",
    "artifacts": "artifacts",
    "encryption": "encryption",
}


class _GatedEndpoint:
    """A :class:`CoordBackend` for one endpoint that refuses every switched-off feature."""

    def __init__(self, backend: CoordBackend, features: BusFeatures) -> None:
        """Wrap *backend* so that only the features switched on in *features* are usable."""
        self._backend = backend
        self._features = features
        self.name = backend.name
        self.team = backend.team

    def _need(self, feature: str, what: str) -> None:
        if not getattr(self._features, feature):
            raise FeatureDisabledError(f"{what} needs the bus feature {feature!r}, which is switched off")

    def enqueue(self, *, recipient: str, subject: str, body: str, **fields: Any) -> dict[str, Any]:
        """Send a message, refusing any field whose feature is off."""
        for field, feature in _FIELD_FEATURE.items():
            if fields.get(field):
                self._need(feature, field)
        return self._backend.enqueue(recipient=recipient, subject=subject, body=body, **fields)

    def claim(self, *, lease_seconds: int = 300, agent: str | None = None) -> dict[str, Any] | None:
        """Take the next message, or None."""
        if agent:
            self._need("agent_addressing", "the agent filter")
        return self._backend.claim(lease_seconds=lease_seconds, agent=agent)

    def get(self, msg_id: str, bucket: str) -> dict[str, Any] | None:
        """Return one of this endpoint's messages, or None."""
        return self._backend.get(msg_id, bucket)

    def ack(self, *, msg_id: str, outcome: str = "closed", **options: Any) -> dict[str, Any]:
        """Complete a claimed message; sends no automatic reply when ``ack_replies`` is off."""
        if options.get("receipt_dir") is not None:
            self._need("ack_receipts", "receipt_dir")
        if options.get("reply_artifacts"):
            self._need("artifacts", "reply_artifacts")
        if options.get("encryption") is not None:
            self._need("encryption", "encryption")
        if not self._features.ack_replies:
            if options.get("notify_sender") or options.get("reply_body") or options.get("reply_artifacts"):
                self._need("ack_replies", "an ack reply")
            options["notify_sender"] = False
        return self._backend.ack(msg_id=msg_id, outcome=outcome, **options)

    def _with_encryption(self, encryption: dict[str, Any] | None) -> dict[str, Any]:
        if encryption is not None:
            self._need("encryption", "encryption")
            return {"encryption": encryption}
        return {}

    def nack(self, *, msg_id: str, reason: str, retry_after_seconds: int = 0, permanent: bool = False,
             now: _dt.datetime | None = None, encryption: dict[str, Any] | None = None) -> dict[str, Any]:
        """Return a claimed message to the queue, or dead-letter it."""
        if retry_after_seconds:
            self._need("delayed_retry", "retry_after_seconds")
        return self._backend.nack(
            msg_id=msg_id, reason=reason, retry_after_seconds=retry_after_seconds,
            permanent=permanent, now=now, **self._with_encryption(encryption),
        )

    def renew(self, *, msg_id: str, extend_seconds: int = 300, now: _dt.datetime | None = None) -> dict[str, Any]:
        """Extend a lease."""
        self._need("lease_recovery", "renew")
        return self._backend.renew(msg_id=msg_id, extend_seconds=extend_seconds, now=now)

    def expire(self, *, now: _dt.datetime | None = None,
               encryption: dict[str, Any] | None = None) -> dict[str, Any]:
        """Dead-letter messages past ``expires_at``."""
        self._need("expiry", "expire")
        return self._backend.expire(now=now, **self._with_encryption(encryption))

    def reclaim(self, *, max_attempts: int = 3, now: _dt.datetime | None = None,
                encryption: dict[str, Any] | None = None) -> dict[str, Any]:
        """Requeue expired leases."""
        self._need("lease_recovery", "reclaim")
        return self._backend.reclaim(max_attempts=max_attempts, now=now, **self._with_encryption(encryption))

    def dead_letter(self, msg_path: Path, *, reason: str,
                    encryption: dict[str, Any] | None = None) -> dict[str, Any] | None:
        """Move a pending ``new`` message to ``dlq``."""
        return self._backend.dead_letter(msg_path, reason=reason, **self._with_encryption(encryption))

    def inbox(self) -> list[dict[str, Any]]:
        """Return every pending message."""
        return self._backend.inbox()

    def eligible(self, *, correlation_id: str = "", now: _dt.datetime | None = None) -> list[dict[str, Any]]:
        """Return claimable messages in claim order."""
        if correlation_id:
            self._need("conversations", "correlation_id")
        return self._backend.eligible(correlation_id=correlation_id, now=now)

    def wait_for_correlation(self, correlation_id: str = "", *, timeout: float = 30.0,
                             poll_interval: float = 0.25) -> dict[str, Any] | None:
        """Wait for a message; under a logical clock, look once and return at once."""
        if correlation_id:
            self._need("conversations", "correlation_id")
        return self._backend.wait_for_correlation(correlation_id, timeout=timeout, poll_interval=poll_interval)


class MessageBus:
    """A bus with a fixed set of features. Each participant talks through its own :meth:`endpoint`."""

    def __init__(self, *, features: BusFeatures = AGENTIC_DEVELOPMENT, bus_dir: Path | None = None) -> None:
        """Open a bus.

        Args:
            features: The switches; defaults to :data:`AGENTIC_DEVELOPMENT`.
            bus_dir: Folder of the on-disk store. Required with ``persistent_store`` and refused without it, so a
                program never writes to the shared bus by accident.

        Raises:
            TypeError: If *features* is not a :class:`BusFeatures`.
            ValueError: If *bus_dir* does not match ``persistent_store``.
        """
        if not isinstance(features, BusFeatures):
            raise TypeError("features must be a BusFeatures")
        if features.persistent_store and bus_dir is None:
            raise ValueError("persistent_store=True needs an explicit bus_dir")
        if not features.persistent_store and bus_dir is not None:
            raise ValueError("bus_dir is only used with persistent_store=True")
        self.features = features
        self.bus_dir = Path(bus_dir) if bus_dir is not None else None
        self._store: MemoryStore | None = None
        if not features.persistent_store:
            self._store = MemoryStore(wall_clock=features.wall_clock, opsec_screen=features.opsec_screen,
                                      dead_letter_bounce=features.dead_letter_bounce, journal=features.journal)

    def _memory(self, what: str) -> MemoryStore:
        if self._store is None:
            raise FeatureDisabledError(f"{what} needs persistent_store=False")
        return self._store

    def endpoint(self, name: str) -> CoordBackend:
        """Return the bus as seen by participant *name*, which is the sender of everything it writes (C1).

        Args:
            name: Participant (team) slug.

        Returns:
            A :class:`agentteams._coord_backend.CoordBackend`. With the default features it is the same backend the
            ``agentteams-coord`` tools use.

        Raises:
            ValueError: If *name* is not a valid slug.
        """
        if self._store is not None:
            return _GatedEndpoint(MemoryBackend(self._store, name), self.features)
        assert self.bus_dir is not None
        backend = get_backend(self.bus_dir, name)
        return backend if self.features == AGENTIC_DEVELOPMENT else _GatedEndpoint(backend, self.features)

    def advance(self, seconds: int) -> None:
        """Move the logical clock forward.

        Args:
            seconds: Whole seconds, zero or more.

        Raises:
            FeatureDisabledError: With ``persistent_store`` or ``wall_clock`` on.
            ValueError: If *seconds* is negative or not an integer.
        """
        store = self._memory("advance")
        if self.features.wall_clock:
            raise FeatureDisabledError("advance needs wall_clock=False")
        store.advance(seconds)

    def journal(self) -> list[dict[str, Any]]:
        """Return a copy of every recorded operation, in order.

        Returns:
            Journal entries with ``seq``, ``op``, ``endpoint``, ``time`` and the message or result.

        Raises:
            FeatureDisabledError: If ``journal`` is off.
        """
        if not self.features.journal:
            raise FeatureDisabledError("journal() needs the bus feature 'journal', which is switched off")
        return self._memory("journal").journal_entries()


__all__ = [
    "AGENTIC_DEVELOPMENT",
    "SIMULATION",
    "BusFeatures",
    "FeatureConflictError",
    "FeatureDisabledError",
    "MessageBus",
]
