"""_coord_bus.py — Hardened POSIX Maildir bus, durability fsyncs, leases, DLQ, and idempotency."""

from __future__ import annotations

import datetime as _dt
import hashlib
import json
import logging
import os
import re
import uuid
from pathlib import Path
from typing import Any

from agentteams import _coord_identity
from agentteams.atomicio import read_regular_nofollow

_LOG = logging.getLogger(__name__)
_MSG_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}$")
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_MAX_ENVELOPE_BYTES = 1_048_576
_MAILDIR_SUBDIRS: tuple[str, ...] = ("tmp", "new", "cur", "done", "dlq", "quarantine")
#: Ack outcomes that owe the assigning team a completion reply unless the caller opts out.
ACK_NOTIFY_OUTCOMES: frozenset[str] = frozenset({"resolved-pending-merge", "closed", "blocked"})
TERMINAL_OR_BLOCKED_OUTCOMES = ACK_NOTIFY_OUTCOMES  # name released in 1.6.0
ACK_REPLY_KEY_PREFIX = "ack-reply:"
_MAX_SUBJECT_CHARS = 300

MIN_LEASE_SECONDS = 30
MAX_LEASE_SECONDS = 3600
MAX_NACK_DELAY_SECONDS = 86_400
MAX_NACK_REASON_CHARS = 500
MESSAGE_TYPES: tuple[str, ...] = (
    "query",
    "proposal",
    "directive",
    "progress",
    "reply",
    "error",
    "dlq-bounce",
)
PRIORITIES: tuple[str, ...] = ("low", "normal", "high", "urgent")
_PRIORITY_RANK: dict[str, int] = {"urgent": 0, "high": 1, "normal": 2, "low": 3}
_V2_ROUTING_FIELDS: tuple[str, ...] = (
    "correlation_id",
    "in_reply_to",
    "message_type",
    "priority",
    "expires_at",
)


def _parse_utc_iso(value: str, label: str) -> _dt.datetime:
    """Parse an ISO-8601 UTC timestamp string into an aware UTC datetime."""
    cleaned = value.strip()
    if not cleaned:
        raise ValueError(f"{label} must be a non-empty ISO-8601 UTC timestamp")
    try:
        parsed = _dt.datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"Invalid {label} {value!r}: expected ISO-8601 UTC timestamp") from exc
    if parsed.tzinfo is None:
        raise ValueError(f"Invalid {label} {value!r}: timezone offset or 'Z' is required")
    return parsed.astimezone(_dt.timezone.utc)


def _format_utc_iso(dt: _dt.datetime) -> str:
    return dt.astimezone(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _validate_message_type(value: str) -> str:
    cleaned = value.strip()
    if cleaned and cleaned not in MESSAGE_TYPES:
        raise ValueError(f"Invalid message_type {value!r}; expected one of: {', '.join(MESSAGE_TYPES)}")
    return cleaned


def _validate_priority(value: str) -> str:
    cleaned = value.strip()
    if cleaned and cleaned not in PRIORITIES:
        raise ValueError(f"Invalid priority {value!r}; expected one of: {', '.join(PRIORITIES)}")
    return cleaned


def is_not_before_future(envelope: dict[str, Any], now: _dt.datetime) -> bool:
    """Return True when *envelope* carries a ``not_before`` timestamp strictly after *now*."""
    raw = str(envelope.get("not_before") or "").strip()
    if not raw:
        return False
    try:
        return _parse_utc_iso(raw, "not_before") > now
    except ValueError:
        return False


def is_expired(envelope: dict[str, Any], now: _dt.datetime) -> bool:
    """Return True when *envelope* carries an ``expires_at`` timestamp at or before *now*."""
    raw = str(envelope.get("expires_at") or "").strip()
    if not raw:
        return False
    try:
        return _parse_utc_iso(raw, "expires_at") <= now
    except ValueError:
        return False


def priority_sort_key(path: Path, envelope: dict[str, Any]) -> tuple[int, str, str]:
    """Return deterministic sort key ordering by priority (urgent -> low), then timestamp, then filename."""
    prio = str(envelope.get("priority") or "normal").strip()
    rank = _PRIORITY_RANK.get(prio, 2)
    ts = str(envelope.get("ts") or "")
    return (rank, ts, path.name)


def _fsync_dir(directory: Path) -> bool:
    """Flush directory entry mutations to disk; return True when fsync succeeded."""
    flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
    try:
        fd = os.open(str(directory), flags)
    except OSError:
        return False
    try:
        os.fsync(fd)
        return True
    except OSError:
        return False
    finally:
        os.close(fd)


def _validate_msg_id(msg_id: str) -> str:
    """Validate *msg_id* against path traversal and unsafe characters."""
    cleaned = msg_id.strip()
    if not cleaned or "/" in cleaned or "\\" in cleaned or ".." in cleaned or not _MSG_ID_RE.fullmatch(cleaned):
        raise ValueError(f"Invalid msg_id {msg_id!r}: path traversal and '..' are forbidden.")
    return cleaned


def _read_bus_json(path: Path) -> dict[str, Any]:
    """Read a Maildir JSON envelope safely with ``O_NOFOLLOW`` regular-file enforcement."""
    raw = read_regular_nofollow(path, max_bytes=_MAX_ENVELOPE_BYTES)
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object in {path}")
    return data


def _write_private_json_atomic(tmp_dir: Path, dest_path: Path, payload: dict[str, Any]) -> None:
    """Write *payload* to a ``0o600`` temp file, fsync, atomically replace *dest_path*, and fsync its dir."""
    raw = (json.dumps(payload, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    tmp_name = f".{dest_path.name}.{uuid.uuid4().hex[:8]}.tmp"
    tmp_path = tmp_dir / tmp_name
    fd = os.open(str(tmp_path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        os.write(fd, raw)
        os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(tmp_path, dest_path)
    _fsync_dir(dest_path.parent)


def _ensure_maildir(team_dir: Path) -> dict[str, Path]:
    """Ensure restricted ``0o700`` Maildir subdirectories exist for a team."""
    team_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(team_dir, 0o700)
    dirs: dict[str, Path] = {}
    for sub in _MAILDIR_SUBDIRS:
        subdir = team_dir / sub
        subdir.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.chmod(subdir, 0o700)
        dirs[sub] = subdir
    return dirs


def _ensure_idem_dir(team_dir: Path) -> Path:
    idem_dir = team_dir / ".idem"
    if idem_dir.is_symlink():
        raise ValueError(f"Refusing symlinked idempotency dir: {idem_dir}")
    idem_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(idem_dir, 0o700)
    return idem_dir


def _idem_marker_path(team_dir: Path, key: str) -> Path:
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()
    return _ensure_idem_dir(team_dir) / digest


def _lookup_msg_by_id(dirs: dict[str, Path], msg_id: str) -> Path | None:
    try:
        clean_id = _validate_msg_id(msg_id)
    except ValueError:
        return None
    for bucket in ("new", "cur", "done"):
        candidate = dirs[bucket] / f"{clean_id}.json"
        if candidate.is_file() and not candidate.is_symlink():
            return candidate
    return None


def _write_idem_marker(marker: Path, msg_id: str) -> bool:
    """Atomically claim an idempotency marker via ``O_CREAT | O_EXCL``; returns False if it already exists."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(str(marker), flags, 0o600)
    except FileExistsError:
        return False
    try:
        os.write(fd, (msg_id + "\n").encode("utf-8"))
        os.fsync(fd)
    finally:
        os.close(fd)
    _fsync_dir(marker.parent)
    return True


def _validate_artifacts(artifacts: list[dict[str, str]] | None) -> list[dict[str, str]]:
    """Validate structured pointer artifacts (delegated to :mod:`agentteams._coord_identity`)."""
    return _coord_identity.validate_artifacts(artifacts)


def _find_by_idempotency_key(dirs: dict[str, Path], key: str) -> Path | None:
    team_dir = dirs["new"].parent
    marker = _idem_marker_path(team_dir, key)
    if marker.is_file() and not marker.is_symlink():
        try:
            raw_id = read_regular_nofollow(marker, max_bytes=256).decode("utf-8").strip()
        except (OSError, ValueError):
            raw_id = ""
        if raw_id:
            hit = _lookup_msg_by_id(dirs, raw_id)
            if hit is not None:
                return hit

    from agentteams._coord_backend import MaildirBackend

    for bucket in ("new", "cur", "done"):
        for candidate in MaildirBackend.list_envelope_paths(dirs[bucket]):
            try:
                env = _read_bus_json(candidate)
            except (OSError, ValueError) as exc:
                _LOG.debug("idempotency scan skipped %s: %s", candidate, exc)
                continue
            if env.get("idempotency_key") == key:
                msg_id = str(env.get("id") or candidate.stem)
                _write_idem_marker(marker, msg_id)
                return candidate
    return None


def enqueue_message(
    bus_dir: Path,
    *,
    recipient: str,
    sender: str,
    subject: str,
    body: str,
    handoff_id: str = "",
    status: str = "open",
    directive_id: str = "",
    idempotency_key: str = "",
    encryption: dict[str, Any] | None = None,
    artifacts: list[dict[str, str]] | None = None,
    to_agent: str = "",
    from_agent: str = "",
    to_instance: str = "",
    from_instance: str = "",
    in_reply_to: str = "",
    is_ack_reply: bool = False,
    correlation_id: str = "",
    message_type: str = "",
    priority: str = "",
    expires_at: str = "",
) -> Path:
    """Atomically deliver a ``0o600`` JSON envelope via the Maildir staging dir -> ``new/`` with fsync and dedup.

    *in_reply_to* names the message this one answers. *is_ack_reply* marks an automatic
    completion reply written by :func:`ack_message`; acking such an envelope never sends
    another reply.
    """
    from agentteams import _coord_crypto, coord

    clean_recipient = coord._validate_slug(recipient, "recipient")
    clean_sender = coord._validate_slug(sender, "sender")
    clean_to_agent = coord._validate_slug(to_agent, "to_agent") if to_agent.strip() else ""
    clean_from_agent = coord._validate_slug(from_agent, "from_agent") if from_agent.strip() else ""
    clean_to_inst = _coord_identity.validate_instance_id(to_instance, "to_instance") if to_instance.strip() else ""
    clean_from_inst = _coord_identity.validate_instance_id(from_instance, "from_instance") if from_instance.strip() else ""
    clean_status = coord._validate_status(status)
    clean_key = idempotency_key.strip()
    clean_in_reply_to = _validate_msg_id(in_reply_to) if in_reply_to.strip() else ""
    clean_correlation_id = _validate_msg_id(correlation_id) if correlation_id.strip() else ""
    clean_message_type = _validate_message_type(message_type)
    clean_priority = _validate_priority(priority)
    clean_expires_at = _format_utc_iso(_parse_utc_iso(expires_at, "expires_at")) if expires_at.strip() else ""
    clean_artifacts = _validate_artifacts(artifacts)
    coord._assert_opsec(
        subject,
        body,
        handoff_id,
        directive_id,
        clean_key,
        clean_to_agent,
        clean_from_agent,
        clean_in_reply_to,
        clean_correlation_id,
    )

    team_dir = bus_dir / clean_recipient
    dirs = _ensure_maildir(team_dir)
    if clean_key:
        existing = _find_by_idempotency_key(dirs, clean_key)
        if existing is not None:
            return existing

    stamp = _dt.datetime.now(_dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    msg_id = f"{stamp}-{uuid.uuid4().hex[:8]}"
    now_iso = coord._utc_now_iso()
    clean_handoff = handoff_id.strip()
    clean_directive = directive_id.strip()

    enc_cfg = _coord_crypto.normalize_encryption_config(encryption)
    use_enc = enc_cfg["mode"] in ("optional", "required") and enc_cfg["encrypt_bus"]

    if clean_key:
        marker = _idem_marker_path(team_dir, clean_key)
        if not _write_idem_marker(marker, msg_id):
            existing = _find_by_idempotency_key(dirs, clean_key)
            if existing is not None:
                return existing

    envelope: dict[str, Any] = {
        "id": msg_id,
        "ts": now_iso,
        "from": clean_sender,
        "to": clean_recipient,
        "subject": subject.strip(),
        "body": body.strip(),
        "handoff_id": clean_handoff,
        "status": clean_status,
        "attempt": 0,
        **({"directive_id": clean_directive} if clean_directive else {}),
        **({"idempotency_key": clean_key} if clean_key else {}),
        **({"artifacts": clean_artifacts} if clean_artifacts else {}),
        **({"to_agent": clean_to_agent} if clean_to_agent else {}),
        **({"from_agent": clean_from_agent} if clean_from_agent else {}),
        **({"to_instance": clean_to_inst} if clean_to_inst else {}),
        **({"from_instance": clean_from_inst} if clean_from_inst else {}),
        **({"in_reply_to": clean_in_reply_to} if clean_in_reply_to else {}),
        **({"is_ack_reply": True} if is_ack_reply else {}),
        **({"correlation_id": clean_correlation_id} if clean_correlation_id else {}),
        **({"message_type": clean_message_type} if clean_message_type else {}),
        **({"priority": clean_priority} if clean_priority else {}),
        **({"expires_at": clean_expires_at} if clean_expires_at else {}),
    }

    if use_enc:
        secret_bytes = json.dumps(
            {"subject": subject.strip(), "body": body.strip()},
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        enc_ver = 2 if any(envelope.get(f) for f in _V2_ROUTING_FIELDS) else 1
        try:
            enc_block = _coord_crypto.encrypt_payload(
                secret_bytes,
                keyring_dir=enc_cfg["keyring_dir"],
                recipient=clean_recipient,
                header=envelope,
                kem=enc_cfg["kem"],
                aead=enc_cfg["aead"],
                sender=clean_sender,
                sign=(enc_cfg["mode"] == "required"),
                enc_version=enc_ver,
            )
        except (FileNotFoundError, RuntimeError):
            if enc_cfg["mode"] == "required":
                raise
        else:
            envelope["enc_version"] = enc_ver
            envelope["subject"] = "[encrypted]"
            envelope.pop("body", None)
            envelope["encryption"] = enc_block

    new_path = dirs["new"] / f"{msg_id}.json"
    _write_private_json_atomic(dirs["tmp"], new_path, envelope)
    return new_path


def decrypt_envelope(
    envelope: dict[str, Any],
    *,
    keyring_dir: Path | str,
    team: str,
    mode: str = "optional",
) -> dict[str, Any]:
    """Decrypt an encrypted Maildir bus envelope and attach the Constitutional C-4 inert-data notice.

    Args:
        envelope: Parsed JSON envelope dict from ``new/``, ``cur/``, or ``done/``.
        keyring_dir: Keyring root directory.
        team: Recipient team slug whose private KEM key decrypts the payload.
        mode: ``"off"``, ``"optional"``, or ``"required"`` (fails closed on plaintext or missing signature).

    Returns:
        Copy of *envelope* with decrypted ``subject`` and ``body``, plus ``c4_notice``,
        ``authority_tier`` (``"tier-6-inert"``), ``signature_verified``, and ``ciphertext_sha256``.

    Raises:
        ValueError: On plaintext under ``mode="required"``, header tampering, or invalid signature.
        FileNotFoundError: If required keys are missing.
        RuntimeError: If PQ cryptography is unavailable.
    """
    from agentteams import _coord_crypto

    if mode not in _coord_crypto.ENCRYPTION_MODES:
        raise ValueError(f"Invalid encryption mode {mode!r}")
    enc_block = envelope.get("encryption")
    if not isinstance(enc_block, dict):
        if mode == "required":
            raise ValueError("Encryption mode is 'required', but envelope is not encrypted.")
        return {
            **envelope,
            "c4_notice": _coord_crypto.C4_DECRYPTED_NOTICE,
            "authority_tier": "tier-6-inert",
            "signature_verified": False,
        }

    plaintext, meta = _coord_crypto.decrypt_payload(
        enc_block,
        keyring_dir=keyring_dir,
        recipient=team,
        header=envelope,
        sender=str(envelope.get("from") or ""),
        require_signature=(mode == "required"),
    )
    decoded = json.loads(plaintext.decode("utf-8"))
    return {
        **envelope,
        "subject": str(decoded.get("subject") or ""),
        "body": str(decoded.get("body") or ""),
        "c4_notice": meta["c4_notice"],
        "authority_tier": meta["authority_tier"],
        "signature_verified": meta["signature_verified"],
        "ciphertext_sha256": meta["ciphertext_sha256"],
    }


def claim_specific_message(
    bus_dir: Path,
    *,
    team: str,
    msg_path: Path,
    lease_seconds: int = 300,
    claimed_by_agent: str = "",
    claimed_by_instance: str = "",
) -> dict[str, Any] | None:
    """Claim one ``new/`` envelope into ``cur/``. None if gone or unusable (quarantined); any other stop returns it."""
    from agentteams import _coord_notify, coord

    if lease_seconds <= 0:
        raise ValueError("lease_seconds must be positive")
    clean_team = coord._validate_slug(team, "team")
    dirs = _ensure_maildir(bus_dir / clean_team)
    if msg_path.is_symlink() or msg_path.parent.resolve() != dirs["new"].resolve():
        raise ValueError(f"msg_path must be a non-symlink file inside {dirs['new']}")

    _coord_identity.stamp_claimed_by({}, agent=claimed_by_agent, instance_id=claimed_by_instance)  # the caller's error
    cur_path = dirs["cur"] / msg_path.name
    try:
        os.replace(msg_path, cur_path)
    except FileNotFoundError:
        return None
    settled = False
    try:
        _fsync_dir(dirs["new"])
        _fsync_dir(dirs["cur"])
        payload = _read_bus_json(cur_path)
        payload["claimed_at"] = coord._utc_now_iso()
        payload["lease_seconds"] = int(lease_seconds)
        payload["attempt"] = max(0, payload["attempt"] if type(payload.get("attempt")) is int else 0) + 1
        _coord_identity.stamp_claimed_by(payload, agent=claimed_by_agent, instance_id=claimed_by_instance)
        _write_private_json_atomic(dirs["tmp"], cur_path, payload)
        settled = True
    except (ValueError, RecursionError) as exc:  # not JSON, nested too deeply, or text that cannot be written back
        _LOG.warning("quarantined unusable message %s for %s: %s", msg_path.name, clean_team, exc)
        quarantine_message(bus_dir, team=clean_team, msg_path=cur_path)
        settled = True
        return _coord_notify.refresh_quietly(bus_dir, (clean_team,))  # None; the caller sees no claim to refresh for
    finally:  # anything else, Ctrl-C too: without claimed_at no reclaim would ever return it
        if not settled and os.path.lexists(cur_path): os.replace(cur_path, msg_path)  # noqa: E701
    payload["claimed_path"] = str(cur_path)
    return payload


def claim_message(
    bus_dir: Path,
    *,
    team: str,
    lease_seconds: int = 300,
    agent: str | None = None,
    claimed_by_agent: str = "",
    instance_id: str = "",
    now: _dt.datetime | None = None,
) -> dict[str, Any] | None:
    """Atomically claim the highest-priority eligible ``new/`` envelope into ``cur/`` with lease metadata.

    Skips envelopes whose ``not_before`` is in the future or whose ``expires_at`` has passed.
    When *agent* is provided, skips envelopes explicitly addressed to a different
    ``to_agent`` while still claiming envelopes matching *agent* or team-wide
    broadcasts (empty ``to_agent``).
    """
    from agentteams import coord
    from agentteams._coord_backend import MaildirBackend

    if lease_seconds <= 0:
        raise ValueError("lease_seconds must be positive")
    clean_team = coord._validate_slug(team, "team")
    clean_agent = coord._validate_slug(agent, "agent") if (agent is not None and agent.strip()) else None
    _ensure_maildir(bus_dir / clean_team)
    for candidate, _ in MaildirBackend(bus_dir, clean_team).eligible_paths(now=now, agent=clean_agent):
        claimed = claim_specific_message(
            bus_dir, team=clean_team, msg_path=candidate, lease_seconds=lease_seconds,
            claimed_by_agent=clean_agent or claimed_by_agent, claimed_by_instance=instance_id,
        )
        if claimed is not None:
            return claimed
    return None


def _maybe_enqueue_dlq_bounce(
    bus_dir: Path,
    *,
    team: str,
    payload: dict[str, Any],
    reason: str,
) -> dict[str, str] | None:
    """Enqueue a loop-proof ``dlq-bounce`` notification back to *payload*'s sender (P3).

    Strict non-bounce rule: never bounce envelopes with ``message_type == "dlq-bounce"``
    or ``is_ack_reply == True``, and never self-bounce when ``from == team``.
    """
    from agentteams import coord

    if str(payload.get("message_type") or "").strip() == "dlq-bounce":
        return None
    if bool(payload.get("is_ack_reply")):
        return None
    orig_sender = str(payload.get("from") or "").strip()
    if not orig_sender or orig_sender == team or not _coord_identity.is_routable_sender(orig_sender):
        return None
    try:
        clean_sender = coord._validate_slug(orig_sender, "from")
    except ValueError:
        return None

    msg_id = str(payload.get("id") or "").strip()
    if not msg_id:
        return None
    orig_subject = str(payload.get("subject") or msg_id).strip()
    orig_handoff = str(payload.get("handoff_id") or "").strip()
    orig_corr = str(payload.get("correlation_id") or "").strip()
    orig_from_agent = str(payload.get("from_agent") or "").strip()
    orig_to_agent = str(payload.get("to_agent") or "").strip()
    clean_reason = reason.strip()[:MAX_NACK_REASON_CHARS] or "dead-lettered"

    bounce_path = enqueue_message(
        bus_dir,
        recipient=clean_sender,
        sender=team,
        subject=f"[dlq-bounce] {orig_subject}"[:300],
        body=f"Message `{msg_id}` addressed to `{team}` moved to `dlq/` ({clean_reason}).",
        handoff_id=orig_handoff,
        status="blocked",
        idempotency_key=f"dlq-bounce:{team}:{msg_id}",
        in_reply_to=msg_id,
        correlation_id=orig_corr,
        message_type="dlq-bounce",
        from_agent=orig_to_agent,
        to_agent=orig_from_agent,
    )
    return {"bounced_to": clean_sender, "bounce_msg_id": bounce_path.stem}


def renew_lease(
    bus_dir: Path,
    *,
    team: str,
    msg_id: str,
    extend_seconds: int = 300,
    agent: str = "",
    instance_id: str = "",
    force: bool = False,
    now: _dt.datetime | None = None,
) -> dict[str, Any]:
    """Atomically extend the lease deadline on a claimed ``cur/<msg_id>.json`` envelope (P1)."""
    from agentteams import coord

    if isinstance(extend_seconds, bool) or not isinstance(extend_seconds, int):
        raise ValueError("extend_seconds must be an integer")
    if not (MIN_LEASE_SECONDS <= extend_seconds <= MAX_LEASE_SECONDS):
        raise ValueError(f"extend_seconds must be between {MIN_LEASE_SECONDS} and {MAX_LEASE_SECONDS}")
    clean_team = coord._validate_slug(team, "team")
    clean_id = _validate_msg_id(msg_id)
    ref_now = now if now is not None else _dt.datetime.now(_dt.timezone.utc)
    dirs = _ensure_maildir(bus_dir / clean_team)
    cur_path = dirs["cur"] / f"{clean_id}.json"
    if cur_path.is_symlink() or not cur_path.is_file():
        raise FileNotFoundError(f"Claimed message not found in cur/: {cur_path}")

    payload = _read_bus_json(cur_path)
    _coord_identity.check_claim_owner(payload, agent=agent, instance_id=instance_id, force=force)
    claimed_iso = _format_utc_iso(ref_now)
    expires_iso = _format_utc_iso(ref_now + _dt.timedelta(seconds=extend_seconds))
    renewals = int(payload.get("lease_renewals") or 0) + 1
    payload["claimed_at"] = claimed_iso
    payload["lease_seconds"] = int(extend_seconds)
    payload["lease_expires_at"] = expires_iso
    payload["lease_renewals"] = renewals
    _write_private_json_atomic(dirs["tmp"], cur_path, payload)
    return {
        "id": clean_id,
        "team": clean_team,
        "claimed_at": claimed_iso,
        "lease_seconds": int(extend_seconds),
        "lease_expires_at": expires_iso,
        "lease_renewals": renewals,
    }


def nack_message(
    bus_dir: Path,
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
) -> dict[str, Any]:
    """Explicitly NACK a claimed ``cur/<msg_id>.json`` envelope back to ``new/`` (with ``not_before``) or ``dlq/`` (P1)."""
    from agentteams import coord

    clean_team = coord._validate_slug(team, "team")
    clean_id = _validate_msg_id(msg_id)
    clean_reason = reason.strip()
    if not clean_reason or len(clean_reason) > MAX_NACK_REASON_CHARS:
        raise ValueError(f"reason must be a non-empty string of at most {MAX_NACK_REASON_CHARS} chars")
    coord._assert_opsec(clean_reason)
    if isinstance(retry_after_seconds, bool) or not isinstance(retry_after_seconds, int):
        raise ValueError("retry_after_seconds must be an integer")
    if not (0 <= retry_after_seconds <= MAX_NACK_DELAY_SECONDS):
        raise ValueError(f"retry_after_seconds must be between 0 and {MAX_NACK_DELAY_SECONDS}")

    ref_now = now if now is not None else _dt.datetime.now(_dt.timezone.utc)
    dirs = _ensure_maildir(bus_dir / clean_team)
    cur_path = dirs["cur"] / f"{clean_id}.json"
    if cur_path.is_symlink() or not cur_path.is_file():
        raise FileNotFoundError(f"Claimed message not found in cur/: {cur_path}")

    payload = _read_bus_json(cur_path)
    _coord_identity.check_claim_owner(payload, agent=agent, instance_id=instance_id, force=force)
    payload["last_nack_reason"] = clean_reason
    payload["last_nack_at"] = _format_utc_iso(ref_now)
    payload.pop("claimed_at", None)
    payload.pop("claimed_by", None)
    payload.pop("lease_seconds", None)
    payload.pop("lease_expires_at", None)

    if permanent:
        payload["dlq_reason"] = f"permanent-nack: {clean_reason}"
        _write_private_json_atomic(dirs["tmp"], cur_path, payload)
        dest = dirs["dlq"] / cur_path.name
        os.replace(cur_path, dest)
        _fsync_dir(dirs["cur"])
        _fsync_dir(dirs["dlq"])
        bounce = _maybe_enqueue_dlq_bounce(
            bus_dir, team=clean_team, payload=payload, reason=f"permanent-nack: {clean_reason}"
        )
        return {
            "id": clean_id,
            "team": clean_team,
            "action": "dlq",
            "reason": clean_reason,
            "bounced_to": bounce["bounced_to"] if bounce else None,
            "bounce_msg_id": bounce["bounce_msg_id"] if bounce else None,
        }

    not_before = ""
    if retry_after_seconds > 0:
        not_before = _format_utc_iso(ref_now + _dt.timedelta(seconds=retry_after_seconds))
        payload["not_before"] = not_before
    else:
        payload.pop("not_before", None)
    _write_private_json_atomic(dirs["tmp"], cur_path, payload)
    dest = dirs["new"] / cur_path.name
    os.replace(cur_path, dest)
    _fsync_dir(dirs["cur"])
    _fsync_dir(dirs["new"])
    return {
        "id": clean_id,
        "team": clean_team,
        "action": "requeued",
        "reason": clean_reason,
        "not_before": not_before,
    }


def expire_new_messages(
    bus_dir: Path,
    *,
    team: str,
    now: _dt.datetime | None = None,
) -> dict[str, Any]:
    """Move past-``expires_at`` envelopes from ``new/`` to ``dlq/`` and emit ``dlq-bounce`` notifications (P2/P3)."""
    from agentteams import coord

    clean_team = coord._validate_slug(team, "team")
    dirs = _ensure_maildir(bus_dir / clean_team)
    ref_now = now if now is not None else _dt.datetime.now(_dt.timezone.utc)
    expired: list[str] = []
    bounced: list[dict[str, str]] = []

    from agentteams._coord_backend import MaildirBackend

    for new_path in MaildirBackend.list_envelope_paths(dirs["new"]):
        try:
            payload = _read_bus_json(new_path)
        except (OSError, ValueError) as exc:
            _LOG.debug("skipping unreadable envelope during TTL sweep %s: %s", new_path, exc)
            continue
        if not is_expired(payload, ref_now):
            continue
        msg_id = str(payload.get("id") or new_path.stem)
        payload["dlq_reason"] = "ttl-expired"
        _write_private_json_atomic(dirs["tmp"], new_path, payload)
        dest = dirs["dlq"] / new_path.name
        try:
            os.replace(new_path, dest)
        except FileNotFoundError as exc:
            _LOG.debug("envelope vanished before TTL move %s: %s", new_path, exc)
            continue
        _fsync_dir(dirs["new"])
        _fsync_dir(dirs["dlq"])
        expired.append(msg_id)
        bounce = _maybe_enqueue_dlq_bounce(bus_dir, team=clean_team, payload=payload, reason="ttl-expired")
        if bounce:
            bounced.append(bounce)

    return {"expired": expired, "bounced": bounced}


def reclaim_expired(
    bus_dir: Path,
    *,
    team: str,
    max_attempts: int = 3,
    now: _dt.datetime | None = None,
) -> dict[str, Any]:
    """Reclaim expired ``cur/`` leases back to ``new/``, dead-letter after *max_attempts* with bounce, and expire past-TTL ``new/`` items."""
    from agentteams import coord

    clean_team = coord._validate_slug(team, "team")
    dirs = _ensure_maildir(bus_dir / clean_team)
    ref_now = now if now is not None else _dt.datetime.now(_dt.timezone.utc)
    reclaimed: list[str] = []
    dead_lettered: list[str] = []
    bounced: list[dict[str, str]] = []

    from agentteams._coord_backend import MaildirBackend

    for cur_path in MaildirBackend.list_envelope_paths(dirs["cur"]):
        payload = _read_bus_json(cur_path)
        claimed_raw = str(payload.get("claimed_at") or "").strip()
        if not claimed_raw:
            continue
        claimed_dt = _dt.datetime.fromisoformat(claimed_raw.replace("Z", "+00:00"))
        lease_sec = int(payload.get("lease_seconds") or 300)
        if claimed_dt + _dt.timedelta(seconds=lease_sec) > ref_now:
            continue

        msg_id = str(payload.get("id") or cur_path.stem)
        attempt = int(payload.get("attempt") or 1)
        if attempt >= max_attempts:
            payload["dlq_reason"] = f"max-attempts-exceeded ({attempt})"
            _write_private_json_atomic(dirs["tmp"], cur_path, payload)
            dest = dirs["dlq"] / cur_path.name
            os.replace(cur_path, dest)
            _fsync_dir(dirs["cur"])
            _fsync_dir(dirs["dlq"])
            dead_lettered.append(msg_id)
            bounce = _maybe_enqueue_dlq_bounce(
                bus_dir,
                team=clean_team,
                payload=payload,
                reason=f"max-attempts-exceeded ({attempt})",
            )
            if bounce:
                bounced.append(bounce)
        else:
            dest = dirs["new"] / cur_path.name
            os.replace(cur_path, dest)
            _fsync_dir(dirs["cur"])
            _fsync_dir(dirs["new"])
            reclaimed.append(msg_id)

    ttl_res = expire_new_messages(bus_dir, team=clean_team, now=ref_now)
    dead_lettered.extend(ttl_res["expired"])
    bounced.extend(ttl_res["bounced"])

    return {
        "reclaimed": reclaimed,
        "dead_lettered": dead_lettered,
    }


def quarantine_message(bus_dir: Path, *, team: str, msg_path: Path) -> Path:
    """Move an unverified or invalid message out of ``new/`` into ``quarantine/``."""
    from agentteams import coord

    clean_team = coord._validate_slug(team, "team")
    dirs = _ensure_maildir(bus_dir / clean_team)
    src_dir = msg_path.parent
    dest = dirs["quarantine"] / msg_path.name
    os.replace(msg_path, dest)
    _fsync_dir(src_dir)
    _fsync_dir(dirs["quarantine"])
    return dest


def is_ack_reply_envelope(envelope: dict[str, Any]) -> bool:
    """Return True when *envelope* is an automatic completion reply written by :func:`ack_message`."""
    if envelope.get("is_ack_reply") is True:
        return True
    return str(envelope.get("idempotency_key") or "").startswith(ACK_REPLY_KEY_PREFIX)


def check_sender_key(key: str) -> str:
    """Return *key*, or raise ``ValueError`` when a sender picks the prefix reserved for automatic ack replies."""
    if key.strip().startswith(ACK_REPLY_KEY_PREFIX):
        raise ValueError(f"idempotency_key must not start with {ACK_REPLY_KEY_PREFIX!r} (reserved for ack replies)")
    return key


def ack_reply_failure(exc: Exception) -> str:
    """Return the ``reply.reason`` for a completion reply that could not be sent (no path or message text)."""
    return f"reply could not be sent ({type(exc).__name__}); notify the sender another way"


def _plan_ack_reply(
    envelope: dict[str, Any],
    *,
    team: str,
    outcome: str,
    notify_sender: bool | None,
) -> tuple[str, str]:
    """Decide whether acking *envelope* owes its sender a reply; return ``(recipient, skip_reason)``."""
    from agentteams import coord

    if notify_sender is False:
        return "", "notify_sender is off"
    if notify_sender is None and outcome not in ACK_NOTIFY_OUTCOMES:
        return "", f"outcome {outcome!r} is not a completion outcome"
    if is_ack_reply_envelope(envelope):
        return "", "acked envelope is itself an ack reply"
    if str(envelope.get("message_type") or "").strip() == "dlq-bounce":
        return "", "acked envelope is a dead-letter bounce"
    try:
        sender = coord._validate_slug(str(envelope.get("from") or ""), "sender")
    except ValueError:
        return "", "acked envelope has no valid sender"
    if sender == team:
        return "", "sender is this team"
    if not _coord_identity.is_routable_sender(sender):
        return "", "sender is a non-routable system sender"
    return sender, ""


def ack_message(
    bus_dir: Path,
    *,
    team: str,
    msg_id: str,
    receipt_dir: Path | None = None,
    outcome: str = "closed",
    notify_sender: bool | None = None,
    reply_body: str = "",
    encryption: dict[str, Any] | None = None,
    agent: str = "",
    instance_id: str = "",
    force: bool = False,
) -> dict[str, Any]:
    """Move a claimed message from ``cur/`` to ``done/``, notify its sender, and optionally write a receipt.

    The reply is enqueued *before* the envelope leaves ``cur/`` (idempotency key
    ``ack-reply:<msg_id>:<outcome>``), so a retried ack never sends it twice.
    *notify_sender*: ``None`` replies on :data:`ACK_NOTIFY_OUTCOMES`, ``True`` on any
    outcome, ``False`` never; an ack reply, a dlq bounce or a self-sent message is never
    answered. Returns ``id``, ``status``, ``done_path``, ``receipt_path``, ``reply``
    (``notified``/``to``/``id``/``reason``) and the 1.6.0 keys ``notified_sender`` and
    ``reply_msg_id``. A reply that cannot be sent does not fail the ack: ``reply.notified`` is
    false and ``reply.reason`` says why. Raises ``FileNotFoundError``/``ValueError`` before
    anything moves; a failed receipt write raises after the message is already in ``done/``.
    """
    from agentteams import coord

    clean_team = coord._validate_slug(team, "team")
    clean_id = _validate_msg_id(msg_id)
    clean_outcome = coord._validate_status(outcome)
    coord._assert_opsec(clean_id, reply_body)

    dirs = _ensure_maildir(bus_dir / clean_team)
    cur_path = dirs["cur"] / f"{clean_id}.json"
    if not cur_path.is_file():
        raise FileNotFoundError(f"Claimed message not found in cur/: {cur_path}")

    original = _read_bus_json(cur_path)
    _coord_identity.check_claim_owner(original, agent=agent, instance_id=instance_id, force=force)
    reply_to, skip_reason = _plan_ack_reply(
        original, team=clean_team, outcome=clean_outcome, notify_sender=notify_sender
    )
    reply: dict[str, Any] = {"notified": False, "to": reply_to, "id": "", "reason": skip_reason}
    if reply_to:
        try:
            reply_path = enqueue_message(
                bus_dir,
                recipient=reply_to,
                sender=clean_team,
                subject=f"Re: [{clean_outcome}] {original.get('subject') or clean_id}"[:_MAX_SUBJECT_CHARS],
                body=reply_body.strip()
                or f"Task {clean_id} acknowledged with outcome={clean_outcome} by {clean_team}.",
                handoff_id=str(original.get("handoff_id") or ""),
                status=clean_outcome,
                idempotency_key=f"{ACK_REPLY_KEY_PREFIX}{clean_id}:{clean_outcome}",
                encryption=encryption,
                in_reply_to=clean_id,
                is_ack_reply=True,
                correlation_id=str(original.get("correlation_id") or ""),
                message_type="reply",
                from_agent=agent.strip() or str(original.get("to_agent") or ""),
                to_agent=str(original.get("from_agent") or ""),
                from_instance=instance_id.strip(),
                to_instance=str(original.get("from_instance") or ""),
            )
            reply = {"notified": True, "to": reply_to, "id": reply_path.stem, "reason": ""}
        except (OSError, RuntimeError, ValueError) as exc:  # the work is finished: never redeliver it over a lost reply
            reply["reason"] = ack_reply_failure(exc)

    done_path = dirs["done"] / f"{clean_id}.json"
    os.replace(cur_path, done_path)
    _fsync_dir(dirs["cur"])
    _fsync_dir(dirs["done"])

    receipt_path: Path | None = None
    if receipt_dir is not None:
        from agentteams._coord_backend import write_ack_receipt

        receipt_path = write_ack_receipt(
            receipt_dir, _read_bus_json(done_path), msg_id=clean_id, team=clean_team, outcome=clean_outcome
        )

    return {
        "id": clean_id,
        "status": clean_outcome,
        "done_path": str(done_path),
        "receipt_path": str(receipt_path) if receipt_path is not None else None,
        "reply": reply,
        "notified_sender": reply["to"] if reply["notified"] else None,
        "reply_msg_id": reply["id"] if reply["notified"] else None,
    }
