"""_bus_db.py — Cross-repo SQLite (WAL) bus store, Maildir drain, & notify watermark (``v1.5.0`` Phase 2).

Stores **only** explicitly addressed cross-repo ``bus_messages`` (idempotency keys unique per
``(sender, recipient)`` and atomic lease claims). Never holds workspace-private docs or conversations.

Security invariants:
- File safety (symlinks, owner, hard links, ``0o600`` modes on the DB and its ``-wal`` / ``-shm``
  sidecars, locked umask, post-connect identity and schema allowlist) comes from
  :func:`agentteams._local_db.secure_connect` / :func:`~agentteams._local_db.secure_connect_readonly`.
- Read functions (:func:`list_inbox_bus_db`) open read-only and never create anything.
- W49 PQ-HPKE compatibility: an encrypted envelope carries its ciphertext only in the
  ``encryption`` block (``ciphertext_b64`` + matching ``ciphertext_sha256``); a non-empty ``body``
  is refused and ``subject`` is stored as ``[encrypted]`` (mirrors ``_coord_bus.enqueue_message``).
  :func:`redact_encrypted_receipt` redacts ``subject`` and ``body`` for terminal archive receipts.
- Protocol v2 (1.6.x): v2 routing columns, state ``dlq``, ``enc_version`` 1 and 2, and
  :func:`nack_bus_db` / :func:`renew_lease_bus_db` / :func:`expire_bus_db` with the Maildir
  semantics of ``_coord_bus``. A 1.5.x database is migrated in place, in one transaction.
- :func:`purge_done_bus_db` deletes ``done`` rows older than a retention period.
- REVISE (b): :func:`drain_maildir_to_bus_db` imports ``v1.4.x`` Maildir ``new/*.json``
  envelopes into ``bus.db`` for mixed-version host compatibility; a colliding message id or an
  invalid envelope is logged and left in ``new/`` and the drain continues.
- 1-line atomic JSON watermark ``~/.agentteams/notify/<team>.json`` for ``<1 ms`` hooks.
"""

from __future__ import annotations

import base64
import binascii
import contextlib
import datetime as _dt
import hashlib
import json
import logging
import os
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Iterator, Mapping

from agentteams._coord_bus import (
    _V2_ROUTING_FIELDS,
    MAX_LEASE_SECONDS,
    MAX_NACK_DELAY_SECONDS,
    MAX_NACK_REASON_CHARS,
    MESSAGE_TYPES,
    MIN_LEASE_SECONDS,
    PRIORITIES,
    _format_utc_iso,
    _parse_utc_iso,
    _validate_artifacts,
    _validate_msg_id,
)

from agentteams import _coord_notify
from agentteams._bus_db_rows import _row_to_envelope, lock_owned_claim
from agentteams._bus_db_schema import (
    _BUS_ALLOWED_OBJECTS,
    BUS_STATES,
    ENVELOPE_KEY_COLUMNS,
    SCHEMA_VERSION,
    SchemaMigrationError,
    _bus_setup,
)
from agentteams._coord_backend import ExclusiveProfileError, is_exclusive_profile
from agentteams._coord_identity import is_routable_sender, validate_instance_id
from agentteams._coord_team_discovery import validate_team_slug
from agentteams._local_db import (
    UnsafeDatabasePathError,
    _require_posix,
    _verify_parent,
    secure_connect,
    secure_connect_readonly,
    table_exists,
)

DEFAULT_BUS_DB_REL = Path(".agentteams") / "bus.db"
DEFAULT_NOTIFY_DIR_REL = Path(".agentteams") / "notify"
DEFAULT_DONE_RETENTION_SECONDS = 7 * 24 * 3600
ENCRYPTED_SUBJECT = "[encrypted]"
#: ``encryption.enc_version`` values accepted (``_coord_crypto``: 1 = v1 AAD, 2 = v2 routing-field AAD).
ENC_VERSIONS: tuple[int, ...] = (1, 2)

_LOG = logging.getLogger(__name__)

class BusMessageIdConflict(ValueError):
    """A message ``id`` already exists in ``bus.db`` outside the caller's idempotency scope."""


class BusMessageNotClaimed(FileNotFoundError):
    """No ``cur`` message with that id belongs to the team (the Maildir backend's ``FileNotFoundError``)."""


class InvalidEnvelopeError(ValueError):
    """An envelope failed a fail-closed content rule (for example plaintext under ``encryption``)."""


def _refuse_exclusive() -> None:
    """C8: the ``exclusive`` privilege profile gets no ``bus.db``, whichever caller opens it."""
    if is_exclusive_profile():
        raise ExclusiveProfileError("bus.db is disabled under privilege_profile 'exclusive' (C8, fail-closed)")


@contextlib.contextmanager
def open_bus_db(db_path: Path) -> Iterator[sqlite3.Connection]:
    """Open the cross-repo ``bus.db`` read-write (creating it, its schema, or migrating it).

    Args:
        db_path: Path to ``bus.db``.

    Returns:
        A context manager yielding a connection; commits on normal exit and always closes.

    Raises:
        ExclusiveProfileError: Under the ``exclusive`` privilege profile (C8), before any file is touched.
        UnsafeDatabasePathError: If any fail-closed path, owner, mode or schema check fails.
        sqlite3.Error: If SQLite rejects the database.
    """
    _refuse_exclusive()
    conn = secure_connect(db_path, setup=_bus_setup, allowed_objects=_BUS_ALLOWED_OBJECTS)
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


@contextlib.contextmanager
def open_bus_db_readonly(db_path: Path) -> Iterator[sqlite3.Connection | None]:
    """Open ``bus.db`` read-only; yields ``None`` when no database exists.

    Never creates a directory, file, table or WAL, and never changes a mode.

    Args:
        db_path: Path to ``bus.db``.

    Returns:
        A context manager yielding a read-only connection or ``None``.

    Raises:
        ExclusiveProfileError: Under the ``exclusive`` privilege profile (C8).
        UnsafeDatabasePathError: If any fail-closed path, owner, mode or schema check fails.
        sqlite3.Error: If SQLite rejects the database.
    """
    _refuse_exclusive()
    conn = secure_connect_readonly(db_path, allowed_objects=_BUS_ALLOWED_OBJECTS)
    try:
        yield conn
    finally:
        if conn is not None:
            conn.close()


def write_notify_watermark(
    notify_dir: Path,
    *,
    team: str,
    pending: int,
    seq: int,
) -> Path:
    """Atomically write the 1-line JSON watermark ``<notify_dir>/<team>.json`` for ``<1 ms`` hooks.

    *notify_dir* and every ancestor up to ``$HOME`` are checked (C3) before anything is created,
    the folder is made ``0o700``, and the temp file is created ``O_CREAT | O_EXCL | O_NOFOLLOW``
    at ``0o600``, so a planted symlink or file at its name is refused, never followed.

    Args:
        notify_dir: Watermark folder.
        team: Team slug (the file name).
        pending: Pending ``new`` message count.
        seq: Refresh counter (see :func:`agentteams._coord_notify.refresh_watermark`).

    The line is ``{"pending":N,"seq":N}`` with exactly that key order and no
    spaces: the generated hook guards (``agentteams/frameworks/_coord_hook_emit.py``) match it with
    ``grep``/``sed``. Counts only, never a message id or subject (C2).

    Returns:
        The watermark path.

    Raises:
        UnsafeDatabasePathError: If the platform is not POSIX, or *notify_dir* or an ancestor fails C3.
        ValueError: If *team* is invalid, or the watermark or its temp name is already taken.
        OSError: If the file cannot be written.
    """
    line = json.dumps({"pending": int(pending), "seq": int(seq)}, separators=(",", ":")) + "\n"
    return write_notify_file(notify_dir, f"{validate_team_slug(team, 'team')}.json", line)


def write_notify_file(notify_dir: Path, name: str, text: str) -> Path:
    """Atomically write *text* to ``<notify_dir>/<name>``: the one hardened writer for the notify folder.

    Used for the watermark and for the hook's ``<team>.hook-seen`` stamp. *notify_dir* and every
    ancestor up to ``$HOME`` are checked (C3) before anything is created, the folder is made
    ``0o700``, and the temp file is created ``O_CREAT | O_EXCL | O_NOFOLLOW`` at ``0o600``, so a
    planted symlink or file at its name is refused, never followed.

    Args:
        notify_dir: The notify folder.
        name: Plain file name (no folder part, no leading dot).
        text: File content.

    Returns:
        The written path.

    Raises:
        UnsafeDatabasePathError: If the platform is not POSIX, or *notify_dir* or an ancestor fails C3.
        ValueError: If *name* is not a plain file name, or the target or its temp name is a symlink or taken.
        OSError: If the file cannot be written.
    """
    _require_posix()  # C9: refuse, never write a notify file without its 0o600 / 0o700 modes
    if not name or name.startswith(".") or os.sep in name or (os.altsep and os.altsep in name):
        raise ValueError(f"notify file name must be a plain file name: {name!r}")
    notify_dir = Path(os.path.abspath(notify_dir))
    _verify_parent(notify_dir, create=True)  # C3 ancestor walk, no symlink, owned, 0o700
    target = notify_dir / name
    if target.is_symlink():
        raise ValueError(f"refusing symlink notify file: {target}")
    # pid + thread id: two threads of one process never race for the same temp name.
    tmp = target.with_name(f".{target.name}.tmp.{os.getpid()}.{threading.get_ident()}")
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    except FileExistsError as exc:  # never unlink it: it may be someone else's symlink
        raise ValueError(f"refusing pre-existing notify temp file: {tmp}") from exc
    try:
        os.write(fd, text.encode("utf-8"))
        os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(tmp, target)
    return target


def _refresh_watermark(conn: sqlite3.Connection, notify_dir: Path | None, team: str) -> None:
    """Commit *conn*, then rewrite *team*'s watermark from the committed rows.

    The commit comes first so a hook that wakes on the watermark never finds a message that a
    rolled-back transaction removed again. Call it once, after the last write of the operation. The
    lock, the growing ``seq`` and the failure handling are the Maildir ones, in ``_coord_notify``.
    When ``bus.db`` is the primary store (``bus-db``, not selectable until PR-5c) and *notify_dir*
    is a bus's ``.notify`` folder, the count also takes in that bus's Maildir ``new/`` (distinct
    ids), so both stores write one combined count. A ``dual`` mirror counts its own rows, as before.
    """
    if notify_dir is None:
        return
    if conn.in_transaction:
        conn.commit()
    from agentteams._coord_backend import bus_db_primary_selected

    bus_dir = _coord_notify.bus_dir_of(notify_dir) if bus_db_primary_selected() else None

    def pending() -> int:
        sql = "SELECT id FROM bus_messages WHERE recipient = ? AND state = 'new'"
        ids = {str(r[0]) for r in conn.execute(sql, (team,)).fetchall()}
        return len(ids | _coord_notify.maildir_pending_ids(bus_dir, team)) if bus_dir is not None else len(ids)

    _coord_notify.refresh_counted_quietly(notify_dir, team, pending)


def validate_encrypted_envelope(
    encryption: Any,
    body: str,
    *,
    routing: Mapping[str, Any] | None = None,
) -> int:
    """Fail closed unless *encryption* carries verifiable ciphertext and *body* holds no plaintext.

    Accepts ``enc_version`` 1 (v1 AAD) and 2 (v2 AAD, which also binds the routing fields
    ``correlation_id``, ``in_reply_to``, ``message_type``, ``priority`` and ``expires_at``; see
    :func:`agentteams._coord_crypto.canonical_header_bytes`). A block without ``enc_version``
    is v1, as in ``_coord_crypto``.

    Args:
        encryption: The envelope's ``encryption`` block.
        body: The envelope body; must be empty (ciphertext lives in ``encryption``).
        routing: Optional envelope fields. A v1 block whose envelope sets any v2 routing field is
            refused: those fields would travel outside the AAD, unauthenticated.

    Returns:
        The block's ``enc_version`` (1 or 2).

    Raises:
        InvalidEnvelopeError: If the block is not a dict, ``enc_version`` is not 1 or 2,
            ``ciphertext_b64`` is missing or not strict base64, ``ciphertext_sha256`` does not
            match the decoded bytes, *body* is non-empty, or a v1 block carries v2 routing fields.
    """
    if not isinstance(encryption, dict):
        raise InvalidEnvelopeError("encryption block must be a JSON object")
    raw_ver = encryption.get("enc_version", 1)
    if not _is_enc_version(raw_ver):
        raise InvalidEnvelopeError(f"unsupported enc_version {raw_ver!r}; expected 1 or 2")
    ct_b64 = encryption.get("ciphertext_b64")
    ct_sha = encryption.get("ciphertext_sha256")
    if not isinstance(ct_b64, str) or not ct_b64 or not isinstance(ct_sha, str):
        raise InvalidEnvelopeError("encryption block lacks ciphertext_b64 / ciphertext_sha256")
    try:
        raw = base64.b64decode(ct_b64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise InvalidEnvelopeError(f"ciphertext_b64 is not valid base64: {exc}") from exc
    if not raw or hashlib.sha256(raw).hexdigest() != ct_sha.strip().lower():
        raise InvalidEnvelopeError("ciphertext_sha256 does not match ciphertext_b64")
    if body:
        raise InvalidEnvelopeError("encrypted envelope must not carry a body; ciphertext belongs in encryption")
    if raw_ver == 1 and routing is not None and any(routing.get(f) for f in _V2_ROUTING_FIELDS):
        raise InvalidEnvelopeError("enc_version 1 does not authenticate v2 routing fields; expected enc_version 2")
    return int(raw_ver)


def _is_enc_version(value: Any) -> bool:
    """True only for an ``int`` (never ``bool`` or ``float``) in :data:`ENC_VERSIONS`."""
    return isinstance(value, int) and not isinstance(value, bool) and value in ENC_VERSIONS


def _verbatim_enum(value: Any, label: str, allowed: tuple[str, ...], *, verbatim: bool) -> str:
    """Return *value* stripped, or refuse one that needs stripping when it is AAD-bound (*verbatim*)."""
    raw = str(value or "")
    clean = raw.strip()
    if verbatim and raw != clean:
        raise InvalidEnvelopeError(f"{label} {raw!r} is AAD-bound and must be stored verbatim")
    if clean and clean not in allowed:
        raise InvalidEnvelopeError(f"invalid {label} {clean!r}")
    return clean


def _canon_ts(value: Any, label: str, *, verbatim: bool) -> str | None:
    """Return *value* as canonical ``YYYY-MM-DDTHH:MM:SSZ`` (``None`` when empty).

    *verbatim* (an AAD-bound field of an encrypted envelope) refuses a value that is not
    already canonical, since rewriting it would break decryption.
    """
    full = str(value or "")
    raw = full.strip()
    if not raw:
        return None
    canon = _format_utc_iso(_parse_utc_iso(raw, label))
    if verbatim and canon != full:  # compare the unstripped value: the AAD binds it as sent
        raise InvalidEnvelopeError(f"{label} {full!r} is AAD-bound and not canonical ({canon!r})")
    return canon


def _prepare_row(
    *,
    recipient: str,
    sender: str,
    subject: str,
    body: str,
    msg_id: str | None,
    encryption: dict[str, Any] | None,
    enc_version: Any,
    v2: dict[str, Any],
    handoff_id: str,
    status: str,
    directive_id: str,
    idempotency_key: str | None,
) -> dict[str, Any]:
    """Validate an envelope and return its ``bus_messages`` column values (``InvalidEnvelopeError`` on failure)."""
    try:
        clean_to = validate_team_slug(recipient, "recipient")
        clean_from = validate_team_slug(sender, "sender")
        enc_ver = 0
        if encryption is not None:
            enc_ver = validate_encrypted_envelope(encryption, body, routing=v2)
            if enc_version is not None and not _is_enc_version(enc_version):
                raise InvalidEnvelopeError(f"unsupported envelope enc_version {enc_version!r}; expected 1 or 2")
            if enc_version is not None and enc_version != enc_ver:
                raise InvalidEnvelopeError(f"envelope enc_version {enc_version!r} != encryption block {enc_ver}")
            # The AAD binds id and ts: a generated value could never decrypt.
            if not msg_id or not str(v2.get("ts") or ""):
                raise InvalidEnvelopeError("encrypted envelope must carry its AAD-bound id and ts")
            subject, body = ENCRYPTED_SUBJECT, ""
        bound = encryption is not None
        mtype = _verbatim_enum(v2.get("message_type"), "message_type", MESSAGE_TYPES, verbatim=bound)
        prio = _verbatim_enum(v2.get("priority"), "priority", PRIORITIES, verbatim=bound)
        if bound:  # _validate_msg_id strips; an AAD-bound id must already be exact
            for label, val in (("id", msg_id), ("correlation_id", v2.get("correlation_id")),
                               ("in_reply_to", v2.get("in_reply_to"))):
                if str(val or "") != str(val or "").strip():
                    raise InvalidEnvelopeError(f"{label} {val!r} is AAD-bound and must be stored verbatim")
        artifacts = _validate_artifacts(v2.get("artifacts") or None)
        now = time.time()
        row: dict[str, Any] = {
            "id": _validate_msg_id(msg_id) if msg_id else f"{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime(now))}-{uuid.uuid4().hex[:8]}",
            "ts": str(v2.get("ts") or "") or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)),
            "sender": clean_from, "recipient": clean_to, "subject": subject, "body": body,
            "handoff_id": handoff_id, "status": status, "directive_id": directive_id,
            "idempotency_key": idempotency_key.strip() if isinstance(idempotency_key, str) and idempotency_key.strip() else None,
            "encryption_json": json.dumps(encryption) if encryption is not None else None,
            "state": "new", "attempt": 0, "created_at": now, "updated_at": now,
            "correlation_id": _validate_msg_id(v2["correlation_id"]) if str(v2.get("correlation_id") or "").strip() else "",
            "in_reply_to": _validate_msg_id(v2["in_reply_to"]) if str(v2.get("in_reply_to") or "").strip() else "",
            "message_type": mtype, "priority": prio,
            "expires_at": _canon_ts(v2.get("expires_at"), "expires_at", verbatim=encryption is not None),
            "not_before": _canon_ts(v2.get("not_before"), "not_before", verbatim=False),
            "is_ack_reply": 1 if v2.get("is_ack_reply") is True else 0,
            "artifacts": json.dumps(artifacts) if artifacts else None,
            "enc_version": enc_ver,
            "to_agent": validate_team_slug(v2["to_agent"], "to_agent") if str(v2.get("to_agent") or "").strip() else "",
            "from_agent": validate_team_slug(v2["from_agent"], "from_agent") if str(v2.get("from_agent") or "").strip() else "",
            **{k: validate_instance_id(str(v2[k]), k) if str(v2.get(k) or "").strip() else ""
               for k in ("to_instance", "from_instance")},
        }
    except InvalidEnvelopeError:
        raise
    except ValueError as exc:
        raise InvalidEnvelopeError(str(exc)) from exc
    return row


def _insert_row(conn: sqlite3.Connection, row: dict[str, Any]) -> dict[str, Any]:
    """Insert a prepared row on *conn*, deduplicating on ``(sender, recipient, idempotency_key)``."""
    base = {"to": row["recipient"], "from": row["sender"]}
    if row["idempotency_key"] is not None:
        existing = conn.execute(
            "SELECT id FROM bus_messages WHERE sender = ? AND recipient = ? AND idempotency_key = ?",
            (row["sender"], row["recipient"], row["idempotency_key"]),
        ).fetchone()
        if existing is not None:
            return {"id": existing["id"], "deduplicated": True, **base}
    if conn.execute("SELECT 1 FROM bus_messages WHERE id = ?", (row["id"],)).fetchone() is not None:
        raise BusMessageIdConflict(f"message id {row['id']!r} already exists in bus.db")
    cols = list(row)
    conn.execute(
        f"INSERT INTO bus_messages ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})",
        tuple(row[c] for c in cols),
    )
    return {"id": row["id"], "deduplicated": False, **base}


def enqueue_bus_db(
    db_path: Path,
    *,
    recipient: str,
    sender: str,
    subject: str,
    body: str,
    handoff_id: str = "",
    status: str = "open",
    directive_id: str = "",
    idempotency_key: str | None = None,
    encryption: dict[str, Any] | None = None,
    msg_id: str | None = None,
    notify_dir: Path | None = None,
    correlation_id: str = "",
    in_reply_to: str = "",
    message_type: str = "",
    priority: str = "",
    expires_at: str = "",
    not_before: str = "",
    is_ack_reply: bool = False,
    artifacts: list[dict[str, str]] | None = None,
    to_agent: str = "",
    from_agent: str = "",
    to_instance: str = "",
    from_instance: str = "",
    enc_version: int | None = None,
    ts: str = "",
) -> dict[str, Any]:
    """Enqueue a cross-repo envelope (Protocol v2 fields included) into ``bus.db``.

    Deduplicates on ``(sender, recipient, idempotency_key)``. When *encryption* is given the
    envelope is validated by :func:`validate_encrypted_envelope` and ``subject`` is stored as
    :data:`ENCRYPTED_SUBJECT`; the AAD-bound routing fields are stored verbatim.

    Args:
        db_path: Path to ``bus.db``.
        recipient: Recipient team slug.
        sender: Sender team slug.
        subject: Subject (replaced by ``[encrypted]`` when *encryption* is set).
        body: Body (must be empty when *encryption* is set).
        handoff_id: Optional handoff id.
        status: Envelope status.
        directive_id: Optional directive id.
        idempotency_key: Optional key, scoped to ``(sender, recipient)``.
        encryption: Optional PQ-HPKE block (``enc_version`` 1 or 2).
        msg_id: Optional explicit message id (Maildir id rules).
        notify_dir: Optional watermark directory.
        correlation_id: Optional v2 conversation id.
        in_reply_to: Optional id of the message this one answers.
        message_type: Optional v2 type (``_coord_bus.MESSAGE_TYPES``).
        priority: Optional v2 priority (``_coord_bus.PRIORITIES``).
        expires_at: Optional ISO-8601 UTC TTL; past it the message is dead-lettered.
        not_before: Optional ISO-8601 UTC time before which the message is not claimable.
        is_ack_reply: Marks an automatic completion reply (never answered or bounced).
        artifacts: Optional ``[{"path": "~/...", "sha256": ...}]`` pointers.
        to_agent: Optional recipient agent slug.
        from_agent: Optional sender agent slug.
        to_instance: Optional recipient instance id.
        from_instance: Optional sender instance id.
        enc_version: Optional envelope ``enc_version``; must match the encryption block.
        ts: Optional original envelope timestamp (kept verbatim: it is AAD-bound).

    Returns:
        ``{"id", "deduplicated", "to", "from"}``.

    Raises:
        ValueError: If a team slug is invalid.
        InvalidEnvelopeError: If any field, or an encrypted envelope, fails validation.
        BusMessageIdConflict: If *msg_id* already exists outside this idempotency scope.
        UnsafeDatabasePathError: If a fail-closed database check fails.
    """
    v2 = {
        "correlation_id": correlation_id, "in_reply_to": in_reply_to, "message_type": message_type,
        "priority": priority, "expires_at": expires_at, "not_before": not_before,
        "is_ack_reply": is_ack_reply, "artifacts": artifacts, "to_agent": to_agent,
        "from_agent": from_agent, "to_instance": to_instance, "from_instance": from_instance, "ts": ts,
    }
    row = _prepare_row(
        recipient=recipient, sender=sender, subject=subject, body=body, msg_id=msg_id,
        encryption=encryption, enc_version=enc_version, v2=v2, handoff_id=handoff_id,
        status=status, directive_id=directive_id, idempotency_key=idempotency_key,
    )
    with open_bus_db(db_path) as conn:
        result = _insert_row(conn, row)
        if not result["deduplicated"]:
            _refresh_watermark(conn, notify_dir, row["recipient"])
    return result


_PRIORITY_RANK_SQL = "CASE priority WHEN 'urgent' THEN 0 WHEN 'high' THEN 1 WHEN 'low' THEN 3 ELSE 2 END"


def _now_dt(now: _dt.datetime | None) -> _dt.datetime:
    return now if now is not None else _dt.datetime.now(_dt.timezone.utc)


def claim_next_bus_db(
    db_path: Path,
    *,
    team: str,
    lease_seconds: int = 300,
    notify_dir: Path | None = None,
) -> dict[str, Any] | None:
    """Claim *team*'s next message for any agent (see :func:`agentteams._bus_db_ops.claim_bus_db`).

    Unlike that function, a *lease_seconds* below the bus minimum, even zero, is raised to it.
    """
    from agentteams import _bus_db_ops  # lazy: _bus_db_ops imports this module

    return _bus_db_ops.claim_bus_db(db_path, team=team, lease_seconds=max(MIN_LEASE_SECONDS, int(lease_seconds)),
                                    notify_dir=notify_dir)


def ack_bus_db(
    db_path: Path,
    *,
    team: str,
    msg_id: str,
    outcome: str = "closed",
    agent: str = "",
    instance_id: str = "",
    force: bool = False,
) -> bool:
    """Acknowledge a claimed ``cur`` message into ``done``; ``claimed_by`` stays on the row.

    As in Maildir, the row keeps the sender's ``status``: it is AAD-bound in an encrypted envelope,
    so rewriting it would make the stored ciphertext undecryptable (PR-5b). The outcome travels in
    the ack reply and the receipt.

    Args:
        db_path: Path to ``bus.db``.
        team: Recipient team slug.
        msg_id: Claimed message id.
        outcome: The ack outcome (validated by the caller; not stored).
        agent: The caller's agent role, or ``""`` when unknown.
        instance_id: The caller's instance id, or ``""`` when unknown.
        force: Skip the ownership check.

    Returns:
        True when the message was acked; False when it is not a ``cur`` message of *team*.

    Raises:
        ValueError: If *team* is invalid or another owner holds the claim.
        UnsafeDatabasePathError: If a fail-closed database check fails.
    """
    clean_team = validate_team_slug(team, "team")
    with open_bus_db(db_path) as conn:
        if not lock_owned_claim(conn, team=clean_team, msg_id=msg_id, agent=agent, instance_id=instance_id,
                                force=force):
            return False
        cur = conn.execute(
            """
            UPDATE bus_messages
            SET state = 'done', lease_expires_at = NULL, updated_at = ?
            WHERE id = ? AND recipient = ? AND state = 'cur'
            """,
            (time.time(), msg_id, clean_team),
        )
        return cur.rowcount > 0


def renew_lease_bus_db(
    db_path: Path,
    *,
    team: str,
    msg_id: str,
    extend_seconds: int = 300,
    agent: str = "",
    instance_id: str = "",
    force: bool = False,
    now: _dt.datetime | None = None,
) -> dict[str, Any]:
    """Extend the lease on a claimed ``cur`` message (``_coord_bus.renew_lease`` semantics).

    Args:
        db_path: Path to ``bus.db``.
        team: Recipient team slug.
        msg_id: Claimed message id.
        extend_seconds: New lease length from *now*, between 30 and 3600 seconds.
        agent: The caller's agent role, or ``""`` when unknown.
        instance_id: The caller's instance id, or ``""`` when unknown.
        force: Skip the ownership check.
        now: Optional clock override (aware UTC datetime), for tests.

    Returns:
        ``{"id", "team", "claimed_at", "lease_seconds", "lease_expires_at", "lease_renewals"}``.

    Raises:
        ValueError: If *extend_seconds* is not an integer in range, a slug / id is invalid, or
            another owner holds the claim.
        BusMessageNotClaimed: If *msg_id* is not a ``cur`` message of *team*.
        UnsafeDatabasePathError: If a fail-closed database check fails.
    """
    if isinstance(extend_seconds, bool) or not isinstance(extend_seconds, int):
        raise ValueError("extend_seconds must be an integer")
    if not (MIN_LEASE_SECONDS <= extend_seconds <= MAX_LEASE_SECONDS):
        raise ValueError(f"extend_seconds must be between {MIN_LEASE_SECONDS} and {MAX_LEASE_SECONDS}")
    clean_team = validate_team_slug(team, "team")
    clean_id = _validate_msg_id(msg_id)
    ref_now = _now_dt(now)
    claimed_iso = _format_utc_iso(ref_now)
    until = ref_now + _dt.timedelta(seconds=extend_seconds)
    with open_bus_db(db_path) as conn:
        lock_owned_claim(conn, team=clean_team, msg_id=clean_id, agent=agent, instance_id=instance_id, force=force)
        row = conn.execute(
            """
            UPDATE bus_messages
            SET claimed_at = ?, lease_seconds = ?, lease_expires_at = ?,
                lease_renewals = lease_renewals + 1, updated_at = ?
            WHERE id = ? AND recipient = ? AND state = 'cur'
            RETURNING lease_renewals
            """,
            (claimed_iso, extend_seconds, until.timestamp(), time.time(), clean_id, clean_team),
        ).fetchone()
    if row is None:
        raise BusMessageNotClaimed(f"claimed message not found in bus.db: {clean_id}")
    return {
        "id": clean_id,
        "team": clean_team,
        "claimed_at": claimed_iso,
        "lease_seconds": extend_seconds,
        "lease_expires_at": _format_utc_iso(until),
        "lease_renewals": int(row["lease_renewals"]),
    }


def _dlq_bounce(conn: sqlite3.Connection, row: sqlite3.Row, *, team: str, reason: str) -> dict[str, str] | None:
    """Insert a loop-proof ``dlq-bounce`` to *row*'s sender on *conn* (``_coord_bus`` P3 rules)."""
    if row["message_type"] == "dlq-bounce" or row["is_ack_reply"]:
        return None
    sender = str(row["sender"] or "").strip()
    if not sender or sender == team or not is_routable_sender(sender):  # no bounce to coord-watchdog
        return None
    msg_id = str(row["id"])
    clean_reason = reason.strip()[:MAX_NACK_REASON_CHARS] or "dead-lettered"
    try:
        bounce = _prepare_row(
            recipient=sender, sender=team, subject=f"[dlq-bounce] {row['subject'] or msg_id}"[:300],
            body=f"Message `{msg_id}` addressed to `{team}` moved to `dlq/` ({clean_reason}).",
            msg_id=None, encryption=None, enc_version=None, handoff_id=str(row["handoff_id"] or ""),
            status="blocked", directive_id="", idempotency_key=f"dlq-bounce:{team}:{msg_id}",
            v2={"in_reply_to": msg_id, "correlation_id": row["correlation_id"], "message_type": "dlq-bounce",
                "from_agent": row["to_agent"], "to_agent": row["from_agent"]},
        )
    except InvalidEnvelopeError as exc:
        _LOG.warning("bus.db: no dlq-bounce for %s: %s", msg_id, exc)
        return None
    result = _insert_row(conn, bounce)
    return {"bounced_to": sender, "bounce_msg_id": str(result["id"])}


def nack_bus_db(
    db_path: Path,
    *,
    team: str,
    msg_id: str,
    reason: str,
    retry_after_seconds: int = 0,
    permanent: bool = False,
    agent: str = "",
    instance_id: str = "",
    force: bool = False,
    now: _dt.datetime | None = None,
    notify_dir: Path | None = None,
) -> dict[str, Any]:
    """NACK a claimed ``cur`` message back to ``new`` (optionally delayed) or into ``dlq``.

    Mirrors ``_coord_bus.nack_message``: the lease and ``claimed_by`` are cleared, ``last_nack_reason`` and
    ``last_nack_at`` are recorded; *permanent* dead-letters the message and bounces it to its
    sender in the same transaction.

    Args:
        db_path: Path to ``bus.db``.
        team: Recipient team slug.
        msg_id: Claimed message id.
        reason: Non-empty reason, at most 500 characters.
        retry_after_seconds: Delay (0-86400 s) before the requeued message is claimable again.
        permanent: Dead-letter instead of requeueing.
        agent: The caller's agent role, or ``""`` when unknown.
        instance_id: The caller's instance id, or ``""`` when unknown.
        force: Skip the ownership check.
        now: Optional clock override (aware UTC datetime), for tests.
        notify_dir: Optional watermark directory.

    Returns:
        ``{"id", "team", "action": "requeued", "reason", "not_before"}`` or
        ``{"id", "team", "action": "dlq", "reason", "bounced_to", "bounce_msg_id"}``.

    Raises:
        ValueError: If *reason*, *retry_after_seconds*, a slug or an id is invalid, or another
            owner holds the claim.
        BusMessageNotClaimed: If *msg_id* is not a ``cur`` message of *team*.
        UnsafeDatabasePathError: If a fail-closed database check fails.
    """
    from agentteams import coord  # lazy: the same opsec gate as the Maildir nack

    clean_team = validate_team_slug(team, "team")
    clean_id = _validate_msg_id(msg_id)
    clean_reason = reason.strip()
    if not clean_reason or len(clean_reason) > MAX_NACK_REASON_CHARS:
        raise ValueError(f"reason must be a non-empty string of at most {MAX_NACK_REASON_CHARS} chars")
    coord._assert_opsec(clean_reason)
    if isinstance(retry_after_seconds, bool) or not isinstance(retry_after_seconds, int):
        raise ValueError("retry_after_seconds must be an integer")
    if not (0 <= retry_after_seconds <= MAX_NACK_DELAY_SECONDS):
        raise ValueError(f"retry_after_seconds must be between 0 and {MAX_NACK_DELAY_SECONDS}")
    ref_now = _now_dt(now)
    nack_at = _format_utc_iso(ref_now)
    not_before = (
        _format_utc_iso(ref_now + _dt.timedelta(seconds=retry_after_seconds)) if retry_after_seconds > 0 else ""
    )
    state = "dlq" if permanent else "new"
    dlq_reason = f"permanent-nack: {clean_reason}" if permanent else ""
    with open_bus_db(db_path) as conn:
        lock_owned_claim(conn, team=clean_team, msg_id=clean_id, agent=agent, instance_id=instance_id, force=force)
        row = conn.execute(
            """
            UPDATE bus_messages
            SET state = ?, last_nack_reason = ?, last_nack_at = ?, claimed_at = NULL, claimed_by = NULL,
                lease_seconds = NULL, lease_expires_at = NULL, updated_at = ?,
                not_before = CASE WHEN ? THEN not_before ELSE ? END,
                dlq_reason = CASE WHEN ? THEN ? ELSE dlq_reason END
            WHERE id = ? AND recipient = ? AND state = 'cur'
            RETURNING *
            """,
            (state, clean_reason, nack_at, time.time(), permanent, not_before or None,
             permanent, dlq_reason, clean_id, clean_team),
        ).fetchone()
        if row is None:
            raise BusMessageNotClaimed(f"claimed message not found in bus.db: {clean_id}")
        if not permanent:
            _refresh_watermark(conn, notify_dir, clean_team)
            return {"id": clean_id, "team": clean_team, "action": "requeued", "reason": clean_reason,
                    "not_before": not_before}
        bounce = _dlq_bounce(conn, row, team=clean_team, reason=dlq_reason)
        if bounce:
            _refresh_watermark(conn, notify_dir, bounce["bounced_to"])
    return {
        "id": clean_id,
        "team": clean_team,
        "action": "dlq",
        "reason": clean_reason,
        "bounced_to": bounce["bounced_to"] if bounce else None,
        "bounce_msg_id": bounce["bounce_msg_id"] if bounce else None,
    }


def expire_bus_db(
    db_path: Path,
    *,
    team: str,
    now: _dt.datetime | None = None,
    notify_dir: Path | None = None,
) -> dict[str, Any]:
    """Dead-letter *team*'s ``new`` messages past ``expires_at`` and bounce them to their senders.

    Mirrors ``_coord_bus.expire_new_messages`` (``dlq_reason = "ttl-expired"``), in one transaction.

    Args:
        db_path: Path to ``bus.db``.
        team: Recipient team slug.
        now: Optional clock override (aware UTC datetime), for tests.
        notify_dir: Optional watermark directory.

    Returns:
        ``{"expired": [ids], "bounced": [{"bounced_to", "bounce_msg_id"}]}`` (empty when no database exists).

    Raises:
        ValueError: If *team* is not a valid slug.
        UnsafeDatabasePathError: If a fail-closed database check fails.
    """
    clean_team = validate_team_slug(team, "team")
    if not os.path.lexists(db_path):
        return {"expired": [], "bounced": []}
    now_iso = _format_utc_iso(_now_dt(now))
    bounced: list[dict[str, str]] = []
    with open_bus_db(db_path) as conn:
        rows = conn.execute(
            """
            UPDATE bus_messages SET state = 'dlq', dlq_reason = 'ttl-expired', updated_at = ?
            WHERE recipient = ? AND state = 'new' AND expires_at IS NOT NULL AND expires_at <= ?
            RETURNING *
            """,
            (time.time(), clean_team, now_iso),
        ).fetchall()
        rows = sorted(rows, key=lambda r: (r["created_at"], r["id"]))
        for row in rows:
            bounce = _dlq_bounce(conn, row, team=clean_team, reason="ttl-expired")
            if bounce:
                bounced.append(bounce)
        # Every watermark is written after the one commit that dead-letters and bounces.
        for target in sorted({b["bounced_to"] for b in bounced} | ({clean_team} if rows else set())):
            _refresh_watermark(conn, notify_dir, target)
    return {"expired": [str(r["id"]) for r in rows], "bounced": bounced}


def purge_done_bus_db(
    db_path: Path,
    *,
    older_than_seconds: float = DEFAULT_DONE_RETENTION_SECONDS,
    now: float | None = None,
) -> int:
    """Delete ``done`` rows last updated more than *older_than_seconds* ago.

    Args:
        db_path: Path to ``bus.db``.
        older_than_seconds: Retention period in seconds (must be >= 0).
        now: Optional clock override (epoch seconds), for tests.

    Returns:
        Number of rows deleted (0 when no database exists).

    Raises:
        ValueError: If *older_than_seconds* is negative or not a number.
        UnsafeDatabasePathError: If a fail-closed database check fails.
    """
    if isinstance(older_than_seconds, bool) or not isinstance(older_than_seconds, (int, float)):
        raise ValueError("older_than_seconds must be a number")
    if older_than_seconds < 0:
        raise ValueError("older_than_seconds must be >= 0")
    if not os.path.lexists(db_path):
        return 0
    cutoff = (time.time() if now is None else float(now)) - float(older_than_seconds)
    with open_bus_db(db_path) as conn:
        cur = conn.execute("DELETE FROM bus_messages WHERE state = 'done' AND updated_at < ?", (cutoff,))
        return int(cur.rowcount)


def list_inbox_bus_db(db_path: Path, *, team: str) -> list[dict[str, Any]]:
    """List pending ``new`` envelopes for *team* (read-only; empty when no database exists)."""
    clean_team = validate_team_slug(team, "team")
    with open_bus_db_readonly(db_path) as conn:
        if conn is None or not table_exists(conn, "bus_messages"):
            return []
        rows = conn.execute(
            "SELECT * FROM bus_messages WHERE recipient = ? AND state = 'new' ORDER BY created_at ASC, id ASC",
            (clean_team,),
        ).fetchall()
    return [_row_to_envelope(r) for r in rows]


def redact_encrypted_receipt(envelope: dict[str, Any]) -> dict[str, Any]:
    """W49 PQ-HPKE: redact ``subject`` and ``body`` for terminal archive receipts when encrypted."""
    if not envelope.get("encryption"):
        return dict(envelope)
    ct_raw = json.dumps(envelope["encryption"], sort_keys=True).encode("utf-8")
    digest = hashlib.sha256(ct_raw).hexdigest()
    return {
        "id": envelope.get("id", ""),
        "ts": envelope.get("ts", ""),
        "from": envelope.get("from", ""),
        "to": envelope.get("to", ""),
        "handoff_id": envelope.get("handoff_id", ""),
        "status": envelope.get("status", "closed"),
        "subject": "[REDACTED-PQ-HPKE]",
        "body": "[REDACTED-PQ-HPKE]",
        "ciphertext_sha256": digest,
        "content_authority": "tier-6-inert",
    }


def drain_maildir_to_bus_db(
    maildir_bus_dir: Path, db_path: Path, *, team: str, notify_dir: Path | None = None
) -> dict[str, Any]:
    """REVISE (b): import Maildir ``new/`` into ``bus.db`` (see :func:`agentteams._bus_db_ops.drain_maildir_to_bus_db`).

    Args:
        maildir_bus_dir: Maildir bus root.
        db_path: Path to ``bus.db``.
        team: Team slug.
        notify_dir: Optional watermark directory.

    Returns:
        ``{"team", "drained", "skipped"}``.

    Raises:
        ValueError: If *team* is invalid.
    """
    from agentteams import _bus_db_ops  # lazy: _bus_db_ops imports this module

    return _bus_db_ops.drain_maildir_to_bus_db(maildir_bus_dir, db_path, team=team, notify_dir=notify_dir)


__all__ = [
    "BUS_STATES",
    "DEFAULT_BUS_DB_REL",
    "DEFAULT_DONE_RETENTION_SECONDS",
    "DEFAULT_NOTIFY_DIR_REL",
    "ENCRYPTED_SUBJECT",
    "ENC_VERSIONS",
    "ENVELOPE_KEY_COLUMNS",
    "SCHEMA_VERSION",
    "BusMessageIdConflict",
    "BusMessageNotClaimed",
    "InvalidEnvelopeError",
    "SchemaMigrationError",
    "ack_bus_db",
    "claim_next_bus_db",
    "drain_maildir_to_bus_db",
    "enqueue_bus_db",
    "expire_bus_db",
    "list_inbox_bus_db",
    "nack_bus_db",
    "open_bus_db",
    "open_bus_db_readonly",
    "purge_done_bus_db",
    "redact_encrypted_receipt",
    "renew_lease_bus_db",
    "validate_encrypted_envelope",
    "write_notify_file",
    "write_notify_watermark",
]
