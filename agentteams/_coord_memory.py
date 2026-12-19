"""_coord_memory.py — an in-process store for the coordination bus (used by :mod:`agentteams.message_bus`).

:class:`MemoryBackend` follows the :class:`agentteams._coord_backend.CoordBackend` contract without touching the disk.
Messages are always claimed in the order they were sent (within a priority). With ``wall_clock`` off, ids are
sequential and time is logical, so a run that makes the same calls produces identical messages and journal.
"""

from __future__ import annotations

import copy
import datetime as _dt
import json
import threading
import uuid
from pathlib import Path
from typing import Any

from agentteams import _coord_bus
from agentteams._coord_backend import _BUCKETS, _is_eligible, _WaitMixin, write_ack_receipt

_EPOCH = _dt.datetime(2000, 1, 1, tzinfo=_dt.timezone.utc)
_FIELDS = frozenset({
    "handoff_id", "status", "directive_id", "idempotency_key", "encryption", "artifacts", "to_agent", "from_agent",
    "in_reply_to", "is_ack_reply", "correlation_id", "message_type", "priority", "expires_at",
})


class MemoryStore:
    """The messages, clock and journal shared by every :class:`MemoryBackend` of one bus."""

    def __init__(self, *, wall_clock: bool, opsec_screen: bool, dead_letter_bounce: bool, journal: bool) -> None:
        """Create an empty store with the given switches."""
        self.lock = threading.RLock()
        self.wall_clock = wall_clock
        self.opsec_screen = opsec_screen
        self.dead_letter_bounce = dead_letter_bounce
        self.messages: dict[str, dict[str, Any]] = {}
        self.where: dict[str, tuple[str, str]] = {}
        self.order: dict[str, int] = {}
        self.idempotency: dict[tuple[str, str], str] = {}
        self._logical = _EPOCH
        self._sent = 0
        self._journal: list[dict[str, Any]] | None = [] if journal else None

    def now(self) -> _dt.datetime:
        """Return the current (system or logical) time."""
        return _dt.datetime.now(_dt.timezone.utc) if self.wall_clock else self._logical

    def advance(self, seconds: int) -> None:
        """Move the logical clock forward by whole *seconds*."""
        if isinstance(seconds, bool) or not isinstance(seconds, int) or seconds < 0:
            raise ValueError("seconds must be a non-negative integer")
        with self.lock:
            self._logical += _dt.timedelta(seconds=seconds)

    def next_id(self) -> tuple[str, int]:
        """Return the next message id and its place in the send order."""
        self._sent += 1
        if self.wall_clock:
            return f"{self.now().strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:8]}", self._sent
        return f"m{self._sent:010d}", self._sent

    def screen(self, *texts: str) -> None:
        """Apply the OPSEC text screen, when it is on."""
        if self.opsec_screen:
            from agentteams import coord

            coord._assert_opsec(*texts)

    def record(self, op: str, endpoint: str, detail: dict[str, Any]) -> None:
        """Append one operation to the journal, when it is on."""
        if self._journal is not None:
            self._journal.append({"seq": len(self._journal) + 1, "op": op, "endpoint": endpoint,
                                  "time": _coord_bus._format_utc_iso(self.now()), "detail": copy.deepcopy(detail)})

    def journal_entries(self) -> list[dict[str, Any]]:
        """Return a copy of the journal."""
        with self.lock:
            return copy.deepcopy(self._journal or [])


class MemoryBackend(_WaitMixin):
    """One participant's view of a :class:`MemoryStore`."""

    name = "memory"

    def __init__(self, store: MemoryStore, team: str) -> None:
        """Bind *store* to *team*, the sender of everything this backend writes (C1)."""
        from agentteams import coord

        self.store = store
        self.team = coord._validate_slug(team, "team")

    # -- helpers --------------------------------------------------------------------------------

    def _ids(self, bucket: str) -> list[str]:
        ids = [i for i, place in self.store.where.items() if place == (self.team, bucket)]
        return sorted(ids, key=self.store.order.__getitem__)

    def _claimed(self, msg_id: str) -> tuple[str, dict[str, Any]]:
        clean = _coord_bus._validate_msg_id(msg_id)
        if self.store.where.get(clean) != (self.team, "cur"):
            raise FileNotFoundError(f"Claimed message not found for {self.team}: {clean}")
        return clean, self.store.messages[clean]

    def _move(self, msg_id: str, bucket: str) -> None:
        self.store.where[msg_id] = (self.team, bucket)

    def _deliver(self, *, recipient: str, subject: str, body: str, **fields: Any) -> dict[str, Any]:
        from agentteams import coord

        unknown = sorted(set(fields) - _FIELDS)
        if unknown:
            raise TypeError(f"unknown message field(s): {', '.join(unknown)}")
        if fields.get("encryption"):
            raise ValueError("the in-memory store does not encrypt")
        text = {k: str(fields.get(k) or "").strip() for k in _FIELDS - {"encryption", "artifacts", "is_ack_reply"}}
        to = coord._validate_slug(recipient, "recipient")
        for key in ("to_agent", "from_agent"):
            text[key] = coord._validate_slug(text[key], key) if text[key] else ""
        for key in ("in_reply_to", "correlation_id"):
            text[key] = _coord_bus._validate_msg_id(text[key]) if text[key] else ""
        status = coord._validate_status(text.pop("status") or "open")
        text["message_type"] = _coord_bus._validate_message_type(text["message_type"])
        text["priority"] = _coord_bus._validate_priority(text["priority"])
        if text["expires_at"]:
            text["expires_at"] = _coord_bus._format_utc_iso(
                _coord_bus._parse_utc_iso(text["expires_at"], "expires_at"))
        artifacts = _coord_bus._validate_artifacts(fields.get("artifacts"))
        self.store.screen(subject, body, *text.values())

        dedup = (to, text["idempotency_key"])
        if text["idempotency_key"] and dedup in self.store.idempotency:
            return self.store.messages[self.store.idempotency[dedup]]
        envelope: dict[str, Any] = {
            "id": "", "ts": _coord_bus._format_utc_iso(self.store.now()), "from": self.team, "to": to,
            "subject": subject.strip(), "body": body.strip(), "handoff_id": text.pop("handoff_id"),
            "status": status, "attempt": 0,
            **{k: v for k, v in sorted(text.items()) if v},
            **({"artifacts": artifacts} if artifacts else {}),
            **({"is_ack_reply": True} if fields.get("is_ack_reply") else {}),
        }
        if len(json.dumps(envelope, ensure_ascii=False).encode("utf-8")) > _coord_bus._MAX_ENVELOPE_BYTES:
            raise ValueError(f"message exceeds {_coord_bus._MAX_ENVELOPE_BYTES} bytes")
        msg_id, place = self.store.next_id()
        envelope["id"] = msg_id
        self.store.messages[msg_id] = envelope
        self.store.where[msg_id] = (to, "new")
        self.store.order[msg_id] = place
        if text["idempotency_key"]:
            self.store.idempotency[dedup] = msg_id
        self.store.record("enqueue", self.team, envelope)
        return envelope

    def _dead_letter(self, msg_id: str, reason: str) -> dict[str, str] | None:
        env = self.store.messages[msg_id]
        env["dlq_reason"] = reason
        self._move(msg_id, "dlq")
        self.store.record("dead-letter", self.team, {"id": msg_id, "reason": reason})
        sender = str(env["from"])
        if (not self.store.dead_letter_bounce or sender == self.team or env.get("is_ack_reply")
                or env.get("message_type") == "dlq-bounce"):
            return None
        bounce = self._deliver(
            recipient=sender, subject=f"[dlq-bounce] {env['subject'] or msg_id}"[:_coord_bus._MAX_SUBJECT_CHARS],
            body=f"Message `{msg_id}` addressed to `{self.team}` was dead-lettered ({reason}).",
            handoff_id=env["handoff_id"], status="blocked", idempotency_key=f"dlq-bounce:{self.team}:{msg_id}",
            in_reply_to=msg_id, correlation_id=env.get("correlation_id", ""), message_type="dlq-bounce",
            from_agent=env.get("to_agent", ""), to_agent=env.get("from_agent", ""),
        )
        return {"bounced_to": sender, "bounce_msg_id": str(bounce["id"])}

    # -- the protocol ---------------------------------------------------------------------------

    def enqueue(self, *, recipient: str, subject: str, body: str, **fields: Any) -> dict[str, Any]:
        """Store a message from the bound team (C1: any ``sender`` field is refused)."""
        if "sender" in fields:
            raise ValueError("sender comes from the bound team, never from caller input (C1)")
        with self.store.lock:
            return copy.deepcopy(self._deliver(recipient=recipient, subject=subject, body=body, **fields))

    def claim(self, *, lease_seconds: int = 300, agent: str | None = None) -> dict[str, Any] | None:
        """Claim the next eligible message: highest priority first, then send order."""
        from agentteams import coord

        if lease_seconds <= 0:
            raise ValueError("lease_seconds must be positive")
        wanted = coord._validate_slug(agent, "agent") if agent and agent.strip() else ""
        with self.store.lock:
            ref = self.store.now()
            for env in self._eligible(ref, ""):
                if wanted and env.get("to_agent") not in (None, "", wanted):
                    continue
                env.update(claimed_at=_coord_bus._format_utc_iso(ref), lease_seconds=int(lease_seconds),
                           attempt=int(env["attempt"]) + 1)
                self._move(str(env["id"]), "cur")
                self.store.record("claim", self.team, {"id": env["id"], "attempt": env["attempt"]})
                return copy.deepcopy(env)
        return None

    def get(self, msg_id: str, bucket: str) -> dict[str, Any] | None:
        """Return the bound team's message *msg_id* in *bucket*, or None."""
        if bucket not in _BUCKETS:
            raise ValueError(f"bucket must be one of: {', '.join(_BUCKETS)}")
        clean = _coord_bus._validate_msg_id(msg_id)
        with self.store.lock:
            return copy.deepcopy(self.store.messages[clean]) if self.store.where.get(clean) == (self.team, bucket) else None

    def ack(self, *, msg_id: str, outcome: str = "closed", **options: Any) -> dict[str, Any]:
        """Complete a claimed message; options are ``notify_sender``, ``reply_body`` and ``receipt_dir``."""
        from agentteams import coord

        unknown = sorted(set(options) - {"notify_sender", "reply_body", "reply_artifacts", "receipt_dir", "encryption"})
        if unknown:
            raise TypeError(f"unknown ack option(s): {', '.join(unknown)}")
        if options.get("encryption"):
            raise ValueError("the in-memory store does not encrypt")
        clean_outcome = coord._validate_status(outcome)
        reply_body = str(options.get("reply_body") or "")
        with self.store.lock:
            clean, env = self._claimed(msg_id)
            self.store.screen(reply_body)
            to, skip = _coord_bus._plan_ack_reply(env, team=self.team, outcome=clean_outcome,
                                                  notify_sender=options.get("notify_sender"))
            reply: dict[str, Any] = {"notified": False, "to": to, "id": "", "reason": skip}
            if to:
                try:
                    sent = self._deliver(
                        recipient=to,
                        subject=f"Re: [{clean_outcome}] {env['subject'] or clean}"[:_coord_bus._MAX_SUBJECT_CHARS],
                        body=reply_body.strip() or f"Task {clean} acknowledged with outcome={clean_outcome} by {self.team}.",
                        handoff_id=env["handoff_id"], status=clean_outcome, in_reply_to=clean, is_ack_reply=True,
                        artifacts=options.get("reply_artifacts"),
                        idempotency_key=f"{_coord_bus.ACK_REPLY_KEY_PREFIX}{clean}:{clean_outcome}",
                        correlation_id=env.get("correlation_id", ""), message_type="reply",
                        from_agent=env.get("to_agent", ""), to_agent=env.get("from_agent", ""),
                    )
                    reply = {"notified": True, "to": to, "id": str(sent["id"]), "reason": ""}
                except (OSError, RuntimeError, ValueError) as exc:  # the work is finished: never redeliver it over a lost reply
                    reply["reason"] = _coord_bus.ack_reply_failure(exc)
            self._move(clean, "done")
            self.store.record("ack", self.team, {"id": clean, "outcome": clean_outcome})
            receipt = None
            if options.get("receipt_dir") is not None:
                receipt = write_ack_receipt(Path(options["receipt_dir"]), env, msg_id=clean, team=self.team,
                                            outcome=clean_outcome)
        return {
            "id": clean, "status": clean_outcome, "done_path": None,
            "receipt_path": str(receipt) if receipt is not None else None, "reply": reply,
            "notified_sender": reply["to"] if reply["notified"] else None,
            "reply_msg_id": reply["id"] if reply["notified"] else None,
        }

    def nack(self, *, msg_id: str, reason: str, retry_after_seconds: int = 0, permanent: bool = False,
             now: _dt.datetime | None = None) -> dict[str, Any]:
        """Requeue (optionally delayed) or dead-letter a claimed message."""
        why = reason.strip()
        if not why or len(why) > _coord_bus.MAX_NACK_REASON_CHARS:
            raise ValueError(f"reason must be a non-empty string of at most {_coord_bus.MAX_NACK_REASON_CHARS} chars")
        if isinstance(retry_after_seconds, bool) or not isinstance(retry_after_seconds, int):
            raise ValueError("retry_after_seconds must be an integer")
        if not 0 <= retry_after_seconds <= _coord_bus.MAX_NACK_DELAY_SECONDS:
            raise ValueError(f"retry_after_seconds must be between 0 and {_coord_bus.MAX_NACK_DELAY_SECONDS}")
        with self.store.lock:
            clean, env = self._claimed(msg_id)
            self.store.screen(why)
            ref = now if now is not None else self.store.now()
            env.update(last_nack_reason=why, last_nack_at=_coord_bus._format_utc_iso(ref))
            for key in ("claimed_at", "lease_seconds", "lease_expires_at", "not_before"):
                env.pop(key, None)
            base = {"id": clean, "team": self.team, "reason": why}
            if permanent:
                bounce = self._dead_letter(clean, f"permanent-nack: {why}") or {}
                return {**base, "action": "dlq", "bounced_to": bounce.get("bounced_to"),
                        "bounce_msg_id": bounce.get("bounce_msg_id")}
            if retry_after_seconds:
                env["not_before"] = _coord_bus._format_utc_iso(ref + _dt.timedelta(seconds=retry_after_seconds))
            self._move(clean, "new")
            self.store.record("nack", self.team, {"id": clean, "reason": why})
            return {**base, "action": "requeued", "not_before": env.get("not_before", "")}

    def renew(self, *, msg_id: str, extend_seconds: int = 300, now: _dt.datetime | None = None) -> dict[str, Any]:
        """Extend the lease on a claimed message."""
        low, high = _coord_bus.MIN_LEASE_SECONDS, _coord_bus.MAX_LEASE_SECONDS
        if isinstance(extend_seconds, bool) or not isinstance(extend_seconds, int) or not low <= extend_seconds <= high:
            raise ValueError(f"extend_seconds must be an integer between {low} and {high}")
        with self.store.lock:
            clean, env = self._claimed(msg_id)
            ref = now if now is not None else self.store.now()
            lease = {
                "claimed_at": _coord_bus._format_utc_iso(ref), "lease_seconds": extend_seconds,
                "lease_expires_at": _coord_bus._format_utc_iso(ref + _dt.timedelta(seconds=extend_seconds)),
                "lease_renewals": int(env.get("lease_renewals") or 0) + 1,
            }
            env.update(lease)
            self.store.record("renew", self.team, {"id": clean})
            return {"id": clean, "team": self.team, **lease}

    def expire(self, *, now: _dt.datetime | None = None) -> dict[str, Any]:
        """Dead-letter pending messages past ``expires_at``."""
        with self.store.lock:
            ref = now if now is not None else self.store.now()
            expired = [i for i in self._ids("new") if _coord_bus.is_expired(self.store.messages[i], ref)]
            bounced = [b for b in (self._dead_letter(i, "ttl-expired") for i in expired) if b]
        return {"expired": expired, "bounced": bounced}

    def reclaim(self, *, max_attempts: int = 3, now: _dt.datetime | None = None) -> dict[str, Any]:
        """Requeue expired leases (dead-letter past *max_attempts*), then expire messages."""
        reclaimed: list[str] = []
        dead: list[str] = []
        with self.store.lock:
            ref = now if now is not None else self.store.now()
            for msg_id in self._ids("cur"):
                env = self.store.messages[msg_id]
                since = _coord_bus._parse_utc_iso(str(env["claimed_at"]), "claimed_at")
                if since + _dt.timedelta(seconds=int(env["lease_seconds"])) > ref:
                    continue
                if int(env["attempt"]) >= max_attempts:
                    self._dead_letter(msg_id, f"max-attempts-exceeded ({env['attempt']})")
                    dead.append(msg_id)
                else:
                    self._move(msg_id, "new")
                    self.store.record("reclaim", self.team, {"id": msg_id})
                    reclaimed.append(msg_id)
            dead.extend(self.expire(now=ref)["expired"])
        return {"reclaimed": reclaimed, "dead_lettered": dead}

    def dead_letter(self, msg_path: Path, *, reason: str) -> dict[str, Any] | None:
        """Move a pending ``new`` message to ``dlq`` and bounce it to its sender when routable."""
        why = reason.strip()
        if not why:
            raise ValueError("reason must be a non-empty string")
        clean = _coord_bus._validate_msg_id(Path(msg_path).stem)
        with self.store.lock:
            if self.store.where.get(clean) != (self.team, "new"):
                raise FileNotFoundError(f"pending message {clean!r} not found for team {self.team!r}")
            self.store.screen(why)
            return self._dead_letter(clean, why)

    def inbox(self) -> list[dict[str, Any]]:
        """Return every pending message in send order."""
        with self.store.lock:
            return copy.deepcopy([self.store.messages[i] for i in self._ids("new")])

    def _eligible(self, ref: _dt.datetime, correlation_id: str) -> list[dict[str, Any]]:
        rank = _coord_bus._PRIORITY_RANK
        found = [e for e in (self.store.messages[i] for i in self._ids("new")) if _is_eligible(e, ref, correlation_id)]
        return sorted(found, key=lambda e: rank.get(str(e.get("priority") or "normal"), rank["normal"]))

    def eligible(self, *, correlation_id: str = "", now: _dt.datetime | None = None) -> list[dict[str, Any]]:
        """Return claimable messages in claim order."""
        with self.store.lock:
            return copy.deepcopy(self._eligible(now if now is not None else self.store.now(), correlation_id))

    def wait_for_correlation(self, correlation_id: str = "", *, timeout: float = 30.0,
                             poll_interval: float = 0.25) -> dict[str, Any] | None:
        """Wait as the other stores do; under a logical clock nothing can arrive meanwhile, so look once."""
        if self.store.wall_clock:
            return super().wait_for_correlation(correlation_id, timeout=timeout, poll_interval=poll_interval)
        found = self.eligible(correlation_id=correlation_id)
        return found[0] if found else None
