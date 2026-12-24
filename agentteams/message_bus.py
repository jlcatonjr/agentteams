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

import contextlib
import copy
import dataclasses
import datetime as _dt
import hashlib
import json
import threading
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import Any

from agentteams._coord_backend import CoordBackend, get_backend
from agentteams._coord_crypto import C4_INERT_NOTICE
from agentteams._coord_memory import MemoryBackend, MemoryStore


class FeatureDisabledError(ValueError):
    """The caller used a bus feature that is switched off."""


class FeatureConflictError(ValueError):
    """The selected store cannot honour this combination of switches."""


class BusLimitError(PermissionError):
    """A configured bus rate, payload-size, or pending-queue limit was exceeded."""


def _validate_slug(value: Any, label: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{label} must be a string slug, got {type(value).__name__}")
    from agentteams import coord

    return coord._validate_slug(value, label)


def _validate_positive_int(value: Any, field_name: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{field_name} must be an integer >= 1 or None, got {type(value).__name__}")
    if value < 1:
        raise ValueError(f"{field_name} must be >= 1, got {value}")
    return value


@dataclasses.dataclass(frozen=True)
class TopologyPolicy:
    """Default-deny directed communication graph ``(sender, recipient)`` for a :class:`MessageBus`."""

    allowed_edges: frozenset[tuple[str, str]]

    def __post_init__(self) -> None:
        if isinstance(self.allowed_edges, (str, bytes)) or not isinstance(self.allowed_edges, Iterable):
            raise TypeError("allowed_edges must be an iterable of (sender, recipient) pairs")
        cleaned: set[tuple[str, str]] = set()
        for edge in self.allowed_edges:
            if isinstance(edge, (str, bytes)) or not isinstance(edge, (tuple, list)) or len(edge) != 2:
                raise TypeError(f"each topology edge must be a (sender, recipient) pair, got {edge!r}")
            cleaned.add((_validate_slug(edge[0], "sender"), _validate_slug(edge[1], "recipient")))
        object.__setattr__(self, "allowed_edges", frozenset(cleaned))

    @classmethod
    def hub_and_spoke(cls, hub: str, spokes: Iterable[str]) -> "TopologyPolicy":
        """Build a hub-and-spoke topology permitting bidirectional traffic between *hub* and each spoke."""
        hub_slug = _validate_slug(hub, "hub")
        if isinstance(spokes, (str, bytes)) or not isinstance(spokes, Iterable):
            raise TypeError("spokes must be an iterable of endpoint slugs")
        edges: set[tuple[str, str]] = set()
        for spoke in spokes:
            spoke_slug = _validate_slug(spoke, "spoke")
            if spoke_slug == hub_slug:
                continue
            edges.add((hub_slug, spoke_slug))
            edges.add((spoke_slug, hub_slug))
        return cls(frozenset(edges))

    @classmethod
    def all_to_all(cls, participants: Iterable[str]) -> "TopologyPolicy":
        """Build a complete directed graph over *participants*, excluding self-edges."""
        if isinstance(participants, (str, bytes)) or not isinstance(participants, Iterable):
            raise TypeError("participants must be an iterable of endpoint slugs")
        peers = tuple(dict.fromkeys(_validate_slug(p, "participant") for p in participants))
        edges = frozenset((src, dst) for src in peers for dst in peers if src != dst)
        return cls(edges)

    def allows(self, sender: str, recipient: str) -> bool:
        """Return True iff *sender* -> *recipient* is an allowed edge."""
        return isinstance(sender, str) and isinstance(recipient, str) and (sender, recipient) in self.allowed_edges

    def digest(self) -> str:
        """Return the canonical SHA-256 hex digest of sorted allowed edges."""
        payload = {"allowed_edges": [list(edge) for edge in sorted(self.allowed_edges)]}
        return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()


@dataclasses.dataclass(frozen=True)
class BusLimits:
    """Fail-closed size, rate, and inbox-depth bounds enforced prior to enqueue mutation."""

    max_body_bytes: int | None = None
    max_messages_per_turn: int | None = None
    max_messages_per_run: int | None = None
    max_pending_per_endpoint: int | None = None

    def __post_init__(self) -> None:
        for field in dataclasses.fields(self):
            _validate_positive_int(getattr(self, field.name), field.name)

    def to_dict(self) -> dict[str, int | None]:
        """Return the limit settings as a JSON-serializable dict."""
        return dataclasses.asdict(self)

    def digest(self) -> str:
        """Return the canonical SHA-256 hex digest of the limits."""
        return hashlib.sha256(json.dumps(self.to_dict(), sort_keys=True).encode("utf-8")).hexdigest()


class TickBarrier:
    """Deterministic turn barrier staging tick-``t`` messages until :meth:`advance` opens tick ``t+1``."""

    def __init__(self, initial_tick: int = 0) -> None:
        if isinstance(initial_tick, bool) or not isinstance(initial_tick, int) or initial_tick < 0:
            raise ValueError(f"initial_tick must be a non-negative integer, got {initial_tick!r}")
        self._tick = initial_tick
        self._lock = threading.RLock()
        self._on_advance: list[Callable[[int], None]] = []

    @property
    def tick(self) -> int:
        """Return the current tick index."""
        with self._lock:
            return self._tick

    def _register(self, callback: Callable[[int], None]) -> None:
        with self._lock:
            self._on_advance.append(callback)

    def advance(self) -> int:
        """Advance to ``tick + 1`` and release all staged messages from tick ``tick``."""
        with self._lock:
            completed_tick = self._tick
            self._tick += 1
            for callback in list(self._on_advance):
                callback(completed_tick)
            return self._tick


def frame_untrusted(
    messages: Iterable[dict[str, Any]],
    *,
    tag: str = "peer_inbox",
    max_bytes: int = 4096,
) -> str:
    """Frame peer messages as C-4 inert Tier-6 data with C0 stripping, UTF-8 byte truncation, and XML escaping."""
    from agentteams.auto_governance import _TAG_RE, frame_peer_inbox

    if not isinstance(tag, str) or not _TAG_RE.fullmatch(tag):
        raise ValueError(f"invalid tag slug: {tag!r}")
    if isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or max_bytes < 0:
        raise ValueError(f"max_bytes must be a non-negative integer, got {max_bytes!r}")

    normalized: list[dict[str, Any]] = []
    for item in messages:
        if isinstance(item, dict):
            if "sender" not in item and "from" in item:
                item = {**item, "sender": item.get("from", "")}
            normalized.append(item)
    framed = frame_peer_inbox(normalized, tag=tag, max_bytes=max_bytes)
    return f"{C4_INERT_NOTICE}\n{framed}"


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
    """A :class:`CoordBackend` for one endpoint enforcing feature switches and bus governance."""

    def __init__(
        self,
        backend: CoordBackend,
        features: BusFeatures,
        *,
        bus: "MessageBus | None" = None,
    ) -> None:
        """Wrap *backend* so that only the features switched on in *features* are usable."""
        self._backend = backend
        self._features = features
        self._bus = bus
        self.name = backend.name
        self.team = backend.team

    def _need(self, feature: str, what: str) -> None:
        if not getattr(self._features, feature):
            raise FeatureDisabledError(f"{what} needs the bus feature {feature!r}, which is switched off")

    def enqueue(self, *, recipient: str, subject: str, body: str, **fields: Any) -> dict[str, Any]:
        """Send a message, refusing switched-off features and topology/limit violations."""
        for field, feature in _FIELD_FEATURE.items():
            if fields.get(field):
                self._need(feature, field)
        if self._bus is not None:
            return self._bus._governed_enqueue(
                sender=self.team,
                backend=self._backend,
                recipient=recipient,
                subject=subject,
                body=body,
                fields=fields,
            )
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

    def __init__(
        self,
        *,
        features: BusFeatures = AGENTIC_DEVELOPMENT,
        bus_dir: Path | None = None,
        topology: TopologyPolicy | None = None,
        limits: BusLimits | None = None,
        tick_barrier: TickBarrier | None = None,
    ) -> None:
        """Open a bus.

        Args:
            features: The switches; defaults to :data:`AGENTIC_DEVELOPMENT`.
            bus_dir: Folder of the on-disk store. Required with ``persistent_store`` and refused without it, so a
                program never writes to the shared bus by accident.
            topology: Optional default-deny directed edge policy.
            limits: Optional fail-closed payload-size, rate, and inbox-depth bounds.
            tick_barrier: Optional in-memory turn barrier staging tick-``t`` sends until ``t+1``.

        Raises:
            TypeError: If an argument has the wrong type.
            FeatureConflictError: If *limits* or *tick_barrier* conflicts with ``features``.
            ValueError: If *bus_dir* does not match ``persistent_store``.
        """
        if not isinstance(features, BusFeatures):
            raise TypeError("features must be a BusFeatures")
        if topology is not None and not isinstance(topology, TopologyPolicy):
            raise TypeError("topology must be a TopologyPolicy")
        if limits is not None and not isinstance(limits, BusLimits):
            raise TypeError("limits must be a BusLimits")
        if tick_barrier is not None and not isinstance(tick_barrier, TickBarrier):
            raise TypeError("tick_barrier must be a TickBarrier")
        if features.persistent_store and bus_dir is None:
            raise ValueError("persistent_store=True needs an explicit bus_dir")
        if not features.persistent_store and bus_dir is not None:
            raise ValueError("bus_dir is only used with persistent_store=True")
        if tick_barrier is not None and features.persistent_store:
            raise FeatureConflictError("tick_barrier requires persistent_store=False")
        if limits is not None:
            if limits.max_messages_per_turn is not None and tick_barrier is None:
                raise FeatureConflictError("max_messages_per_turn requires tick_barrier to be set")
            if limits.max_pending_per_endpoint is not None and features.persistent_store:
                raise FeatureConflictError("max_pending_per_endpoint requires persistent_store=False")

        self.features = features
        self.bus_dir = Path(bus_dir) if bus_dir is not None else None
        self.topology = topology
        self.limits = limits
        self.tick_barrier = tick_barrier
        self._store: MemoryStore | None = None
        if not features.persistent_store:
            self._store = MemoryStore(wall_clock=features.wall_clock, opsec_screen=features.opsec_screen,
                                      dead_letter_bounce=features.dead_letter_bounce, journal=features.journal)
        self._gate_lock = self._store.lock if self._store is not None else threading.RLock()
        self._run_count = 0
        self._turn_counts: dict[int, int] = {}
        self._enqueued_ids: set[str] = set()
        self._tick_by_msg_id: dict[str, int] = {}
        self._staged_by_tick: dict[int, list[tuple[str, str]]] = {}
        if tick_barrier is not None:
            tick_barrier._register(self._release_tick)

    def _memory(self, what: str) -> MemoryStore:
        if self._store is None:
            raise FeatureDisabledError(f"{what} needs persistent_store=False")
        return self._store

    def _release_tick(self, completed_tick: int) -> None:
        with self._gate_lock:
            assert self._store is not None
            staged = self._staged_by_tick.pop(completed_tick, ())
            for msg_id, clean_recipient in staged:
                if self._store.where.get(msg_id) == (clean_recipient, "staged"):
                    self._store.where[msg_id] = (clean_recipient, "new")

    def _governed_enqueue(
        self,
        *,
        sender: str,
        backend: CoordBackend,
        recipient: str,
        subject: str,
        body: str,
        fields: dict[str, Any],
    ) -> dict[str, Any]:
        tick_ctx = self.tick_barrier._lock if self.tick_barrier is not None else contextlib.nullcontext()
        with tick_ctx, self._gate_lock:
            if "sender" in fields:
                raise ValueError("sender comes from the bound team, never from caller input (C1)")
            clean_recipient = _validate_slug(recipient, "recipient")
            if self.topology is not None and not self.topology.allows(sender, clean_recipient):
                raise PermissionError(f"topology denies {sender!r} -> {clean_recipient!r}")
            tick_at_send = self.tick_barrier.tick if self.tick_barrier is not None else None
            if self.limits is not None:
                if self.limits.max_body_bytes is not None:
                    if not isinstance(body, str):
                        raise TypeError("body must be a str")
                    body_bytes = len(body.encode("utf-8"))
                    if body_bytes > self.limits.max_body_bytes:
                        raise BusLimitError(
                            f"body exceeds max_body_bytes ({body_bytes} > {self.limits.max_body_bytes})"
                        )
                if self.limits.max_messages_per_run is not None and self._run_count >= self.limits.max_messages_per_run:
                    raise BusLimitError(f"max_messages_per_run reached ({self.limits.max_messages_per_run})")
                if self.limits.max_messages_per_turn is not None:
                    assert tick_at_send is not None
                    if self._turn_counts.get(tick_at_send, 0) >= self.limits.max_messages_per_turn:
                        raise BusLimitError(
                            f"max_messages_per_turn reached for tick {tick_at_send} "
                            f"({self.limits.max_messages_per_turn})"
                        )
                if self.limits.max_pending_per_endpoint is not None:
                    assert self._store is not None
                    pending = sum(
                        1 for ep, bucket in self._store.where.values()
                        if ep == clean_recipient and bucket in {"new", "staged"}
                    )
                    if pending >= self.limits.max_pending_per_endpoint:
                        raise BusLimitError(
                            f"max_pending_per_endpoint reached for {clean_recipient!r} "
                            f"({self.limits.max_pending_per_endpoint})"
                        )
            envelope = backend.enqueue(recipient=recipient, subject=subject, body=body, **fields)
            msg_id = str(envelope.get("id") or "")
            if not msg_id or msg_id not in self._enqueued_ids:
                if msg_id:
                    self._enqueued_ids.add(msg_id)
                self._run_count += 1
                if tick_at_send is not None:
                    self._turn_counts[tick_at_send] = self._turn_counts.get(tick_at_send, 0) + 1
                    if msg_id and self._store is not None:
                        self._tick_by_msg_id[msg_id] = tick_at_send
                        self._store.where[msg_id] = (clean_recipient, "staged")
                        self._staged_by_tick.setdefault(tick_at_send, []).append((msg_id, clean_recipient))
            return envelope

    def endpoint(self, name: str) -> CoordBackend:
        """Return the bus as seen by participant *name*, which is the sender of everything it writes (C1).

        Args:
            name: Participant (team) slug.

        Returns:
            A :class:`agentteams._coord_backend.CoordBackend`. With the default features and no governance policy,
            it is the same backend the ``agentteams-coord`` tools use.

        Raises:
            ValueError: If *name* is not a valid slug.
        """
        has_governance = self.topology is not None or self.limits is not None or self.tick_barrier is not None
        if self._store is not None:
            return _GatedEndpoint(MemoryBackend(self._store, name), self.features, bus=self if has_governance else None)
        assert self.bus_dir is not None
        backend = get_backend(self.bus_dir, name)
        if self.features == AGENTIC_DEVELOPMENT and not has_governance:
            return backend
        return _GatedEndpoint(backend, self.features, bus=self if has_governance else None)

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

    def export_messages(self) -> list[dict[str, Any]]:
        """Return ordered message records derived from the ``journal=True`` enqueue log.

        Raises:
            FeatureDisabledError: If ``journal`` is off.
        """
        if not self.features.journal:
            raise FeatureDisabledError("export_messages() needs the bus feature 'journal', which is switched off")
        entries = self._memory("export_messages").journal_entries()
        with self._gate_lock:
            out: list[dict[str, Any]] = []
            for entry in entries:
                if entry.get("op") != "enqueue":
                    continue
                detail = entry.get("detail")
                if not isinstance(detail, dict):
                    continue
                msg_id = str(detail.get("id") or "")
                kind = str(detail.get("message_type") or ("ack-reply" if detail.get("is_ack_reply") else "message"))
                out.append({
                    "seq": int(entry["seq"]),
                    "tick": self._tick_by_msg_id.get(msg_id) if msg_id else None,
                    "from": str(detail.get("from") or ""),
                    "to": str(detail.get("to") or ""),
                    "subject": str(detail.get("subject") or ""),
                    "body": str(detail.get("body") or ""),
                    "kind": kind,
                })
            return out

    def drain_inbox(self, endpoint: str) -> list[dict[str, Any]]:
        """Atomically drain all deliverable current-tick messages for *endpoint* (in-memory store only)."""
        if self.features.persistent_store:
            raise FeatureConflictError("drain_inbox requires persistent_store=False")
        store = self._memory("drain_inbox")
        clean_ep = _validate_slug(endpoint, "endpoint")
        from agentteams.auto_governance import drain_tick_inbox

        with self._gate_lock:
            pending_ids = sorted(
                (mid for mid, loc in store.where.items() if loc == (clean_ep, "new")),
                key=lambda mid: store.order[mid],
            )
            inbox_msgs = [copy.deepcopy(store.messages[mid]) for mid in pending_ids]
            for mid in pending_ids:
                store.where[mid] = (clean_ep, "done")
            return drain_tick_inbox(inbox_msgs)


__all__ = [
    "AGENTIC_DEVELOPMENT",
    "C4_INERT_NOTICE",
    "SIMULATION",
    "BusFeatures",
    "BusLimitError",
    "BusLimits",
    "FeatureConflictError",
    "FeatureDisabledError",
    "MessageBus",
    "TickBarrier",
    "TopologyPolicy",
    "frame_untrusted",
]
