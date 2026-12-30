"""_coord_busdb_backend.py — the ``bus-db`` coordination backend (Phase 2, PR-5b).

``AGENTTEAMS_COORD_BACKEND=bus-db`` makes ``bus.db`` (beside the Maildir bus, so
``~/.agentteams/bus.db``) the primary store (opt-in selectable; the default stays ``maildir``).
:class:`BusDbBackend` offers every method :class:`agentteams._coord_backend.MaildirBackend` has,
with the same arguments and the same meaning:

- **Paths.** A message in ``bus.db`` has no file. The path-based methods (:meth:`BusDbBackend.read_bucket`,
  :meth:`BusDbBackend.eligible_paths`) return the path the message would have in Maildir,
  ``<bus_dir>/<team>/<bucket>/<id>.json``; callers use only its stem (the id). :meth:`BusDbBackend.claim_specific`
  and :meth:`BusDbBackend.quarantine` accept such a path, or the real path of an envelope a peer
  still delivered to Maildir ``new/`` (which is drained into ``bus.db`` first).
- **Identity.** Claims record the claimer; ack, renew and nack check the owner under the write
  lock (PR-5a), and ack checks it before any reply is planned or sent.
- **Encryption (C6).** ``enqueue`` takes the Maildir ``encryption`` configuration and encrypts the
  subject and body before anything is stored, exactly as ``_coord_bus.enqueue_message`` does, so
  an encrypted ack reply is ciphertext in ``bus.db`` too. ``bus.db`` never holds its plaintext.

Seam rules: C1 (the sender is the bound team; a ``sender`` argument is refused), C8 (refused under
the ``exclusive`` profile), C9 (POSIX only).
"""

from __future__ import annotations

import datetime as _dt
import json
import os
import uuid
from pathlib import Path
from typing import Any, Callable, Mapping

from agentteams._coord_backend import (
    _BUCKETS,
    ExclusiveProfileError,
    MaildirBackend,
    _is_eligible,
    _WaitMixin,
    is_exclusive_profile,
    write_ack_receipt,
)

#: Read errors :meth:`BusDbBackend.read_bucket` skips by default (the Maildir defaults).
_READ_ERRORS: tuple[type[BaseException], ...] = (OSError, ValueError)


def _encrypt_fields(
    envelope: dict[str, Any], encryption: dict[str, Any] | None, *, recipient: str, sender: str
) -> dict[str, Any]:
    """Return *envelope* encrypted as ``_coord_bus.enqueue_message`` would encrypt it, or unchanged.

    The subject and body go into the ciphertext; the AAD binds the routing header (``id``, ``ts``
    and the rest), which is why *envelope* already carries its final id and timestamp.

    Raises:
        FileNotFoundError, RuntimeError: Only in ``required`` mode, when the keys or the crypto
            library are missing (``optional`` mode then sends plaintext, as Maildir does).
        ValueError: If the configuration is invalid.
    """
    from agentteams import _coord_bus, _coord_crypto

    cfg = _coord_crypto.normalize_encryption_config(encryption)
    if cfg["mode"] not in ("optional", "required") or not cfg["encrypt_bus"]:
        return envelope
    secret = json.dumps({"subject": envelope["subject"], "body": envelope["body"]}, ensure_ascii=False,
                        separators=(",", ":")).encode("utf-8")
    enc_ver = _coord_crypto._DEFAULT_ENC_VERSION
    want_sign = _coord_crypto._should_default_sign(cfg, sender=sender, enc_version=enc_ver)
    try:
        block = _coord_crypto.encrypt_payload(
            secret, keyring_dir=cfg["keyring_dir"], recipient=recipient, header=envelope, kem=cfg["kem"],
            aead=cfg["aead"], sender=sender, sign=want_sign, enc_version=enc_ver,
            pinned_team=cfg.get("pinned_team"),
        )
    except (FileNotFoundError, RuntimeError):
        if cfg["mode"] == "required":
            raise
        return envelope
    out = {**envelope, "enc_version": enc_ver, "subject": "[encrypted]", "encryption": block}
    out.pop("body", None)
    return out


class BusDbBackend(_WaitMixin):
    """The SQLite ``bus.db`` store (:mod:`agentteams._bus_db`), bound to one team."""

    name = "bus-db"

    def __init__(self, db_path: Path, team: str, *, notify_dir: Path | None = None,
                 environ: Mapping[str, str] | None = None, bus_dir: Path | None = None) -> None:
        """Bind ``bus.db`` at *db_path* to *team*.

        Args:
            db_path: Path to ``bus.db``.
            team: Bound team slug (the sender of everything this backend writes).
            notify_dir: Notify watermark folder; defaults to the bus's ``.notify`` folder.
            environ: Environment for the C8 check; defaults to :data:`os.environ`.
            bus_dir: The Maildir bus beside it (peers' deliveries, quarantine, paths); defaults
                to ``<db_path's folder>/bus``.

        Raises:
            ExclusiveProfileError: Under the ``exclusive`` privilege profile (C8).
            agentteams._local_db.UnsafeDatabasePathError: Off POSIX (C9).
            ValueError: If *team* is not a valid slug.
        """
        from agentteams._coord_notify import notify_dir_for
        from agentteams._coord_team_discovery import validate_team_slug
        from agentteams._local_db import _require_posix

        if is_exclusive_profile(environ):
            raise ExclusiveProfileError("bus.db is disabled under privilege_profile 'exclusive' (C8, fail-closed)")
        _require_posix()  # C9
        self.db_path = Path(db_path)
        self.team = validate_team_slug(team, "team")
        self.bus_dir = Path(bus_dir) if bus_dir is not None else Path(os.path.abspath(self.db_path)).parent / "bus"
        self.notify_dir = notify_dir if notify_dir is not None else notify_dir_for(self.bus_dir)

    # -- the Maildir folder helpers (static, the same functions) ------------------------------------

    bucket_dir = staticmethod(MaildirBackend.bucket_dir)
    list_envelope_paths = staticmethod(MaildirBackend.list_envelope_paths)
    list_bucket_entries = staticmethod(MaildirBackend.list_bucket_entries)

    def _path(self, bucket: str, msg_id: str) -> Path:
        """Return the Maildir path *msg_id* would have in *bucket* (the stem is the id)."""
        return self.bucket_dir(self.bus_dir, self.team, bucket) / f"{msg_id}.json"

    def _row(self, msg_id: str, *, recipient: str, state: str | None = None) -> dict[str, Any] | None:
        from agentteams import _bus_db

        sql = "SELECT * FROM bus_messages WHERE id = ? AND recipient = ?" + (" AND state = ?" if state else "")
        args = (msg_id, recipient, state) if state else (msg_id, recipient)
        with _bus_db.open_bus_db_readonly(self.db_path) as conn:
            if conn is None or not _bus_db.table_exists(conn, "bus_messages"):
                return None
            row = conn.execute(sql, args).fetchone()
        return _bus_db._row_to_envelope(row) if row is not None else None

    def _undrained(self, msg_path: Path) -> bool:
        """True when *msg_path* is a real envelope a peer delivered to this team's Maildir ``new/``."""
        new_dir = self.bucket_dir(self.bus_dir, self.team, "new")
        if msg_path.is_symlink() or msg_path.parent.resolve() != new_dir.resolve():
            raise ValueError(f"msg_path must be a non-symlink file inside {new_dir}")
        return msg_path.is_file()

    def read_bucket(
        self,
        bucket: str,
        read_envelope: Callable[[Path], dict[str, Any]] | None = None,
        error_types: tuple[type[BaseException], ...] = _READ_ERRORS,
    ) -> list[tuple[Path, dict[str, Any]]]:
        """Read every readable envelope in one of the bound team's buckets, in id (file-name) order.

        ``new``, ``cur``, ``done`` and ``dlq`` come from ``bus.db``; ``quarantine`` and ``tmp`` are
        Maildir folders and are read there.

        Args:
            bucket: Maildir bucket name.
            read_envelope: Reader for the Maildir folders (rows are never files).
            error_types: Errors that skip one envelope (a row that does not decode, for ``bus.db``).

        Returns:
            ``(path, envelope)`` pairs; for ``bus.db`` the path is the Maildir path the id would have.

        Raises:
            ValueError: If *bucket* is unknown.
        """
        from agentteams import _bus_db

        if bucket not in _BUCKETS:
            return MaildirBackend(self.bus_dir, self.team).read_bucket(bucket, read_envelope, error_types)
        out: list[tuple[Path, dict[str, Any]]] = []
        with _bus_db.open_bus_db_readonly(self.db_path) as conn:
            if conn is None or not _bus_db.table_exists(conn, "bus_messages"):
                return out
            rows = conn.execute("SELECT * FROM bus_messages WHERE recipient = ? AND state = ? ORDER BY id",
                                (self.team, bucket)).fetchall()
        for row in rows:
            try:
                out.append((self._path(bucket, str(row["id"])), _bus_db._row_to_envelope(row)))
            except error_types as exc:
                _bus_db._LOG.debug("skipping undecodable bus.db row %s: %s", row["id"], type(exc).__name__)
        return out

    def eligible_paths(
        self,
        *,
        correlation_id: str = "",
        now: _dt.datetime | None = None,
        read_envelope: Callable[[Path], dict[str, Any]] | None = None,
        error_types: tuple[type[BaseException], ...] = _READ_ERRORS,
        agent: str | None = None,
    ) -> list[tuple[Path, dict[str, Any]]]:
        """Return claimable pending envelopes with their Maildir-form paths, in claim (priority) order.

        Args:
            correlation_id: Keep only this conversation (``correlation_id`` or ``handoff_id``).
            now: Clock override (aware UTC).
            read_envelope: Unused for rows (kept for the Maildir signature).
            error_types: Errors that skip one row.
            agent: Skip envelopes addressed to a different ``to_agent``.

        Returns:
            ``(path, envelope)`` pairs.

        Raises:
            Nothing beyond the database's fail-closed checks.
        """
        from agentteams import _coord_bus

        ref_now = now if now is not None else _dt.datetime.now(_dt.timezone.utc)
        pairs = []
        for path, env in self.read_bucket("new", read_envelope, error_types):
            target = str(env.get("to_agent") or "").strip()
            if not _is_eligible(env, ref_now, correlation_id) or (agent is not None and target and target != agent):
                continue
            pairs.append((path, env))
        pairs.sort(key=lambda item: _coord_bus.priority_sort_key(item[0], item[1]))
        return pairs

    # -- the protocol ---------------------------------------------------------------------------

    def enqueue(self, *, recipient: str, subject: str, body: str, handoff_id: str = "", status: str = "open",
                directive_id: str = "", idempotency_key: str = "", encryption: dict[str, Any] | None = None,
                artifacts: list[dict[str, str]] | None = None, to_agent: str = "", from_agent: str = "",
                to_instance: str = "", from_instance: str = "", in_reply_to: str = "", is_ack_reply: bool = False,
                correlation_id: str = "", message_type: str = "", priority: str = "",
                expires_at: str = "", **fields: Any) -> dict[str, Any]:
        """Store an envelope from the bound team, with the Maildir enqueue rules (C1, opsec, encryption).

        Args:
            recipient: Recipient team slug.
            subject: Subject.
            body: Body.
            handoff_id: Optional handoff id.
            status: Envelope status.
            directive_id: Optional directive id.
            idempotency_key: Optional key, scoped to ``(sender, recipient)``.
            encryption: Optional ``coordination_protocol.encryption`` configuration (as for Maildir):
                with ``encrypt_bus`` on, the subject and body are encrypted before anything is stored.
            artifacts: Optional pointer list.
            to_agent: Optional recipient agent slug.
            from_agent: Optional sender agent slug.
            to_instance: Optional recipient instance id.
            from_instance: Optional sender instance id.
            in_reply_to: Optional id of the message this one answers.
            is_ack_reply: Marks an automatic completion reply.
            correlation_id: Optional conversation id.
            message_type: Optional v2 message type.
            priority: Optional v2 priority.
            expires_at: Optional ISO-8601 UTC TTL.
            **fields: Refused: ``sender`` (C1) or any keyword Maildir does not take.

        Returns:
            The stored envelope plus ``deduplicated`` and ``path`` (None: a row has no file).

        Raises:
            ValueError: If ``sender`` or another unknown keyword is passed, or a field is invalid.
            FileNotFoundError, RuntimeError: In ``required`` encryption mode without usable keys.
        """
        from agentteams import _bus_db, _coord_bus, _coord_identity, coord

        if "sender" in fields:
            raise ValueError("sender comes from the bound team, never from caller input (C1)")
        if fields:
            raise ValueError(f"unexpected enqueue field(s): {', '.join(sorted(fields))}")
        clean_key = idempotency_key.strip()
        clean_to_agent = coord._validate_slug(to_agent, "to_agent") if to_agent.strip() else ""
        clean_from_agent = coord._validate_slug(from_agent, "from_agent") if from_agent.strip() else ""
        clean_to_inst = _coord_identity.validate_instance_id(to_instance, "to_instance") if to_instance.strip() else ""
        clean_from_inst = (
            _coord_identity.validate_instance_id(from_instance, "from_instance") if from_instance.strip() else ""
        )
        clean_artifacts = _coord_bus._validate_artifacts(artifacts)
        clean_expires = (_coord_bus._format_utc_iso(_coord_bus._parse_utc_iso(expires_at, "expires_at"))
                         if expires_at.strip() else "")
        coord._assert_opsec(subject, body, handoff_id, directive_id, clean_key, clean_to_agent,
                            clean_from_agent, in_reply_to.strip(), correlation_id.strip())
        msg_id = f"{_dt.datetime.now(_dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{uuid.uuid4().hex[:8]}"
        header: dict[str, Any] = {
            "id": msg_id, "ts": coord._utc_now_iso(), "from": self.team,
            "to": coord._validate_slug(recipient, "recipient"), "subject": subject.strip(), "body": body.strip(),
            "handoff_id": handoff_id.strip(), "status": coord._validate_status(status), "attempt": 0,
            **{k: v for k, v in (
                ("directive_id", directive_id.strip()),
                ("correlation_id", correlation_id.strip()),
                ("in_reply_to", in_reply_to.strip()),
                ("message_type", message_type.strip()),
                ("priority", priority.strip()),
                ("expires_at", clean_expires),
                ("to_agent", clean_to_agent),
                ("from_agent", clean_from_agent),
                ("to_instance", clean_to_inst),
                ("from_instance", clean_from_inst),
                ("artifacts", clean_artifacts),
            ) if v},
        }
        env = _encrypt_fields(header, encryption, recipient=header["to"], sender=self.team)
        res = _bus_db.enqueue_bus_db(
            self.db_path, recipient=header["to"], sender=self.team, subject=env["subject"], body=env.get("body", ""),
            handoff_id=header["handoff_id"], status=header["status"], directive_id=header.get("directive_id", ""),
            idempotency_key=clean_key or None, encryption=env.get("encryption"), msg_id=msg_id,
            notify_dir=self.notify_dir, correlation_id=header.get("correlation_id", ""),
            in_reply_to=header.get("in_reply_to", ""), message_type=header.get("message_type", ""),
            priority=header.get("priority", ""), expires_at=clean_expires, is_ack_reply=is_ack_reply,
            artifacts=clean_artifacts or None, to_agent=clean_to_agent, from_agent=clean_from_agent,
            to_instance=clean_to_inst, from_instance=clean_from_inst,
            enc_version=env.get("enc_version"), ts=header["ts"],
        )
        stored = self._row(str(res["id"]), recipient=str(res["to"])) or {"id": res["id"]}
        return {**stored, "deduplicated": bool(res["deduplicated"]), "path": None}

    def claim(self, *, lease_seconds: int = 300, agent: str | None = None,
              claimed_by_agent: str = "", instance_id: str = "",
              now: _dt.datetime | None = None) -> dict[str, Any] | None:
        """Claim the highest-priority eligible message and record the claimer (see ``_bus_db_ops.claim_bus_db``)."""
        from agentteams import _bus_db_ops

        return _bus_db_ops.claim_bus_db(self.db_path, team=self.team, lease_seconds=lease_seconds, agent=agent,
                                        claimed_by_agent=claimed_by_agent, instance_id=instance_id, now=now,
                                        notify_dir=self.notify_dir)

    def claim_specific(self, msg_path: Path, *, lease_seconds: int = 300,
                       claimed_by_agent: str = "", instance_id: str = "") -> dict[str, Any] | None:
        """Claim one pending message by its ``new/`` path (Maildir form, or a peer's undrained file).

        Args:
            msg_path: ``<bus_dir>/<team>/new/<id>.json``.
            lease_seconds: Lease length (positive).
            claimed_by_agent: Agent slug recorded as the owner.
            instance_id: Instance id recorded as the owner.

        Returns:
            The claimed envelope, or None when the message is no longer pending.

        Raises:
            ValueError: If *msg_path* is not in the team's ``new/`` or is a symlink, or *lease_seconds*
                is not positive.
        """
        from agentteams import _bus_db_ops

        msg_id = msg_path.stem
        if self._undrained(msg_path):
            msg_id = _bus_db_ops.drain_one(self.bus_dir, self.db_path, team=self.team, msg_file=msg_path,
                                           notify_dir=self.notify_dir)[1] or msg_id
        return _bus_db_ops.claim_specific_bus_db(self.db_path, team=self.team, msg_id=msg_id,
                                                 lease_seconds=lease_seconds,
                                                 claimed_by_agent=claimed_by_agent, instance_id=instance_id,
                                                 notify_dir=self.notify_dir)

    def quarantine(self, msg_path: Path) -> Path:
        """Take an unverified pending message out of delivery into Maildir ``quarantine/``.

        A peer's undrained file is moved there as Maildir does; a ``bus.db`` row is written there
        first and then deleted, so a crash between the two leaves it pending, never lost.

        Args:
            msg_path: ``<bus_dir>/<team>/new/<id>.json``.

        Returns:
            The quarantined file.

        Raises:
            ValueError: If *msg_path* is not in the team's ``new/``.
            FileNotFoundError: If the message is not pending.
        """
        from agentteams import _bus_db_transfer, _coord_bus

        if self._undrained(msg_path):
            dest = _coord_bus.quarantine_message(self.bus_dir, team=self.team, msg_path=msg_path)
        else:
            dest = _bus_db_transfer.quarantine_row(self.bus_dir, self.db_path, team=self.team, msg_id=msg_path.stem,
                                                 notify_dir=self.notify_dir)
        return dest

    def dead_letter(self, msg_path: Path, *, reason: str,
                    encryption: dict[str, Any] | None = None) -> dict[str, Any] | None:
        """Move a pending ``new`` message to ``dlq`` in ``bus.db`` and bounce it to its sender.

        An undrained peer file in Maildir ``new/`` is drained into ``bus.db`` first.

        Args:
            msg_path: ``<bus_dir>/<team>/new/<id>.json``.
            reason: Non-empty dead-letter reason.
            encryption: Optional encryption configuration for the ``dlq-bounce`` notification.

        Returns:
            ``{"bounced_to", "bounce_msg_id"}`` when a bounce was enqueued, or None.

        Raises:
            ValueError: If *msg_path* is not in the team's ``new/`` or is a symlink.
        """
        from agentteams import _bus_db_ops

        msg_id = msg_path.stem
        if self._undrained(msg_path):
            msg_id = _bus_db_ops.drain_one(self.bus_dir, self.db_path, team=self.team, msg_file=msg_path,
                                           notify_dir=self.notify_dir)[1] or msg_id
        return _bus_db_ops.dead_letter_new_bus_db(self.db_path, team=self.team, msg_id=msg_id, reason=reason,
                                                  notify_dir=self.notify_dir, encryption=encryption)

    def get(self, msg_id: str, bucket: str) -> dict[str, Any] | None:
        """Return the bound team's message *msg_id* in state *bucket*, or None.

        Raises:
            ValueError: If *msg_id* or *bucket* is invalid.
        """
        from agentteams import _coord_bus

        if bucket not in _BUCKETS:
            raise ValueError(f"bucket must be one of: {', '.join(_BUCKETS)}")
        return self._row(_coord_bus._validate_msg_id(msg_id), recipient=self.team, state=bucket)

    def ack(self, *, msg_id: str, outcome: str = "closed", receipt_dir: Path | None = None,
            notify_sender: bool | None = None, reply_body: str = "",
            reply_artifacts: list[dict[str, str]] | None = None, encryption: dict[str, Any] | None = None,
            agent: str = "", instance_id: str = "", force: bool = False) -> dict[str, Any]:
        """Ack ``cur`` -> ``done``; the owner is checked first, then the sender is replied to, as Maildir does.

        Args:
            msg_id: Claimed message id.
            outcome: Ack outcome (a coordination status).
            receipt_dir: Optional receipt folder.
            notify_sender: ``None`` replies on completion outcomes, ``True`` always, ``False`` never.
            reply_body: Optional reply text.
            encryption: Optional encryption configuration for the reply (see :meth:`enqueue`).
            agent: The caller's agent role.
            instance_id: The caller's instance id.
            force: Skip the ownership check.

        Returns:
            ``{"id", "status", "done_path": None, "receipt_path", "reply", "notified_sender", "reply_msg_id"}``.

        Raises:
            ValueError: If an argument is invalid or another owner holds the claim (nothing is sent).
            FileNotFoundError: If *msg_id* is not a claimed message of the bound team.
        """
        from agentteams import _bus_db, _coord_bus, _coord_identity, coord

        clean_id = _coord_bus._validate_msg_id(msg_id)
        clean_outcome = coord._validate_status(outcome)
        coord._assert_opsec(clean_id, reply_body)
        original = self.get(clean_id, "cur")
        if original is None:
            raise _bus_db.BusMessageNotClaimed(f"claimed message not found in bus.db: {clean_id}")
        _coord_identity.check_claim_owner(original, agent=agent, instance_id=instance_id, force=force)
        reply_to, skip = _coord_bus._plan_ack_reply(original, team=self.team, outcome=clean_outcome,
                                                    notify_sender=notify_sender)
        reply: dict[str, Any] = {"notified": False, "to": reply_to, "id": "", "reason": skip}
        if reply_to:
            try:
                sent = self.enqueue(
                    recipient=reply_to,
                    subject=f"Re: [{clean_outcome}] {original.get('subject') or clean_id}"[:_coord_bus._MAX_SUBJECT_CHARS],
                    body=reply_body.strip() or f"Task {clean_id} acknowledged with outcome={clean_outcome} by {self.team}.",
                    handoff_id=str(original.get("handoff_id") or ""), status=clean_outcome,
                    idempotency_key=f"{_coord_bus.ACK_REPLY_KEY_PREFIX}{clean_id}:{clean_outcome}",
                    encryption=encryption, artifacts=reply_artifacts, in_reply_to=clean_id, is_ack_reply=True,
                    correlation_id=str(original.get("correlation_id") or ""), message_type="reply",
                    from_agent=agent.strip() or str(original.get("to_agent") or ""),
                    to_agent=str(original.get("from_agent") or ""),
                    from_instance=instance_id.strip(), to_instance=str(original.get("from_instance") or ""),
                )
                reply = {"notified": True, "to": reply_to, "id": str(sent["id"]), "reason": ""}
            except (OSError, RuntimeError, ValueError) as exc:  # the work is finished: never redeliver it
                reply["reason"] = _coord_bus.ack_reply_failure(exc)
        if not _bus_db.ack_bus_db(self.db_path, team=self.team, msg_id=clean_id, outcome=clean_outcome,
                                  agent=agent, instance_id=instance_id, force=force):
            raise _bus_db.BusMessageNotClaimed(f"claimed message not found in bus.db: {clean_id}")
        receipt = None
        if receipt_dir is not None:
            receipt = write_ack_receipt(Path(receipt_dir), self.get(clean_id, "done") or original,
                                        msg_id=clean_id, team=self.team, outcome=clean_outcome)
        return {
            "id": clean_id, "status": clean_outcome, "done_path": None,
            "receipt_path": str(receipt) if receipt is not None else None, "reply": reply,
            "notified_sender": reply["to"] if reply["notified"] else None,
            "reply_msg_id": reply["id"] if reply["notified"] else None,
        }

    def nack(self, *, msg_id: str, reason: str, retry_after_seconds: int = 0, permanent: bool = False,
             agent: str = "", instance_id: str = "", force: bool = False,
             now: _dt.datetime | None = None, encryption: dict[str, Any] | None = None) -> dict[str, Any]:
        """NACK a claimed message, checking the owner (see ``_bus_db.nack_bus_db``).

        Args:
            msg_id: Claimed message id.
            reason: Non-empty NACK reason.
            retry_after_seconds: Delay before requeued message becomes claimable.
            permanent: Move to ``dlq`` and bounce when True.
            agent: Caller agent role.
            instance_id: Caller instance id.
            force: Skip ownership check when True.
            now: Optional aware UTC clock override.
            encryption: Optional encryption configuration for any ``dlq-bounce``.

        Returns:
            NACK action summary dict.

        Raises:
            ValueError, FileNotFoundError: Propagated from :func:`agentteams._bus_db.nack_bus_db`.
        """
        from agentteams import _bus_db

        return _bus_db.nack_bus_db(self.db_path, team=self.team, msg_id=msg_id, reason=reason,
                                   retry_after_seconds=retry_after_seconds, permanent=permanent, agent=agent,
                                   instance_id=instance_id, force=force, now=now, notify_dir=self.notify_dir,
                                   encryption=encryption)

    def renew(self, *, msg_id: str, extend_seconds: int = 300, agent: str = "", instance_id: str = "",
              force: bool = False, now: _dt.datetime | None = None) -> dict[str, Any]:
        """Extend a lease, checking the owner (see ``_bus_db.renew_lease_bus_db``)."""
        from agentteams import _bus_db

        return _bus_db.renew_lease_bus_db(self.db_path, team=self.team, msg_id=msg_id, extend_seconds=extend_seconds,
                                          agent=agent, instance_id=instance_id, force=force, now=now)

    def expire(self, *, now: _dt.datetime | None = None,
               encryption: dict[str, Any] | None = None) -> dict[str, Any]:
        """Dead-letter past-TTL messages (see ``_bus_db.expire_bus_db``).

        Args:
            now: Optional aware UTC clock override.
            encryption: Optional encryption configuration for any ``dlq-bounce``.

        Returns:
            Expiry summary dict.

        Raises:
            ValueError: If arguments are invalid.
        """
        from agentteams import _bus_db

        return _bus_db.expire_bus_db(
            self.db_path, team=self.team, now=now, notify_dir=self.notify_dir, encryption=encryption,
        )

    def reclaim(self, *, max_attempts: int = 3, now: _dt.datetime | None = None,
                encryption: dict[str, Any] | None = None) -> dict[str, Any]:
        """Reclaim expired leases, then expire TTLs (see ``_bus_db_ops.reclaim_bus_db``).

        Args:
            max_attempts: Dead-letter threshold on claim attempts.
            now: Optional aware UTC clock override.
            encryption: Optional encryption configuration for any ``dlq-bounce``.

        Returns:
            Reclaim summary dict.

        Raises:
            ValueError: If arguments are invalid.
        """
        from agentteams import _bus_db_ops

        return _bus_db_ops.reclaim_bus_db(self.db_path, team=self.team, max_attempts=max_attempts, now=now,
                                          notify_dir=self.notify_dir, encryption=encryption)

    def inbox(self) -> list[dict[str, Any]]:
        """Return every pending message in id order (read-only; empty when no database exists)."""
        return [env for _, env in self.read_bucket("new")]

    def eligible(self, *, correlation_id: str = "", now: _dt.datetime | None = None) -> list[dict[str, Any]]:
        """Return claimable pending messages in claim order."""
        return [env for _, env in self.eligible_paths(correlation_id=correlation_id, now=now)]


__all__ = ["BusDbBackend"]
