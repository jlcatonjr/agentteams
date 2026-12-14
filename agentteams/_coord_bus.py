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

from agentteams.atomicio import read_regular_nofollow, replace_no_follow
from agentteams.sandbox_handoff import iso_week

_LOG = logging.getLogger(__name__)
_MSG_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}$")
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_MAX_ENVELOPE_BYTES = 1_048_576
_MAILDIR_SUBDIRS: tuple[str, ...] = ("tmp", "new", "cur", "done", "dlq", "quarantine")
#: Ack outcomes that owe the assigning team a completion reply unless the caller opts out.
ACK_NOTIFY_OUTCOMES: frozenset[str] = frozenset({"resolved-pending-merge", "closed", "blocked"})
ACK_REPLY_KEY_PREFIX = "ack-reply:"
_MAX_SUBJECT_CHARS = 300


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
    """Validate structured pointer artifacts (``[{"path": "~/...", "sha256": "<64-hex>"}]``)."""
    if not artifacts:
        return []
    from agentteams import coord

    cleaned: list[dict[str, str]] = []
    for idx, entry in enumerate(artifacts):
        if not isinstance(entry, dict):
            raise ValueError(f"artifacts[{idx}] must be an object with 'path' and 'sha256'")
        raw_path = entry.get("path")
        raw_sha = entry.get("sha256")
        if not isinstance(raw_path, str) or not isinstance(raw_sha, str):
            raise ValueError(f"artifacts[{idx}] requires string 'path' and 'sha256'")
        ap = raw_path.strip()
        ah = raw_sha.strip()
        coord._assert_opsec(ap)
        if not ap.startswith("~/") or "\\" in ap:
            raise ValueError(f"artifacts[{idx}].path must be a clean '~/'-relative POSIX path")
        tail = ap[2:]
        if not tail or tail.startswith("/") or Path(tail).is_absolute():
            raise ValueError(f"artifacts[{idx}].path must not start with multiple slashes or an absolute path")
        if any(seg in ("", ".", "..") for seg in tail.split("/")):
            raise ValueError(f"artifacts[{idx}].path must not contain empty, '.', or '..' segments")
        if not _HEX64_RE.fullmatch(ah):
            raise ValueError(f"artifacts[{idx}].sha256 must be a 64-character lowercase hex digest")
        cleaned.append({"path": ap, "sha256": ah})
    return cleaned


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

    for bucket in ("new", "cur", "done"):
        unreadable = 0
        for candidate in sorted(dirs[bucket].glob("*.json")):
            try:
                env = _read_bus_json(candidate)
            except (OSError, ValueError):
                unreadable += 1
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
    in_reply_to: str = "",
    is_ack_reply: bool = False,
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
    clean_status = coord._validate_status(status)
    clean_key = idempotency_key.strip()
    clean_artifacts = _validate_artifacts(artifacts)
    clean_reply_to = _validate_msg_id(in_reply_to) if in_reply_to.strip() else ""
    coord._assert_opsec(subject, body, handoff_id, directive_id, clean_key, clean_to_agent, clean_from_agent)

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
        **({"in_reply_to": clean_reply_to} if clean_reply_to else {}),
        **({"is_ack_reply": True} if is_ack_reply else {}),
    }

    if use_enc:
        secret_bytes = json.dumps(
            {"subject": subject.strip(), "body": body.strip()},
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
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
            )
        except (FileNotFoundError, RuntimeError):
            if enc_cfg["mode"] == "required":
                raise
        else:
            envelope["enc_version"] = 1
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
) -> dict[str, Any] | None:
    """Atomically claim a specific ``new/`` envelope into ``cur/`` with lease metadata."""
    from agentteams import coord

    if lease_seconds <= 0:
        raise ValueError("lease_seconds must be positive")
    clean_team = coord._validate_slug(team, "team")
    dirs = _ensure_maildir(bus_dir / clean_team)
    if msg_path.is_symlink() or msg_path.parent.resolve() != dirs["new"].resolve():
        raise ValueError(f"msg_path must be a non-symlink file inside {dirs['new']}")

    cur_path = dirs["cur"] / msg_path.name
    try:
        os.replace(msg_path, cur_path)
    except FileNotFoundError:
        return None
    _fsync_dir(dirs["new"])
    _fsync_dir(dirs["cur"])
    payload = _read_bus_json(cur_path)
    payload["claimed_at"] = coord._utc_now_iso()
    payload["lease_seconds"] = int(lease_seconds)
    payload["attempt"] = int(payload.get("attempt") or 0) + 1
    _write_private_json_atomic(dirs["tmp"], cur_path, payload)
    payload["claimed_path"] = str(cur_path)
    return payload


def claim_message(
    bus_dir: Path,
    *,
    team: str,
    lease_seconds: int = 300,
    agent: str | None = None,
) -> dict[str, Any] | None:
    """Atomically claim the oldest ``new/`` envelope into ``cur/`` with lease metadata.

    When *agent* is provided, skips envelopes explicitly addressed to a different
    ``to_agent`` while still claiming envelopes matching *agent* or team-wide
    broadcasts (empty ``to_agent``).
    """
    from agentteams import coord

    if lease_seconds <= 0:
        raise ValueError("lease_seconds must be positive")
    clean_team = coord._validate_slug(team, "team")
    clean_agent = coord._validate_slug(agent, "agent") if (agent is not None and agent.strip()) else None
    dirs = _ensure_maildir(bus_dir / clean_team)
    for candidate in sorted(dirs["new"].glob("*.json")):
        if candidate.is_symlink():
            continue
        if clean_agent is not None:
            try:
                preview = _read_bus_json(candidate)
            except (OSError, ValueError) as exc:
                _LOG.debug("skipping unreadable envelope %s: %s", candidate, exc)
                continue
            target_agent = str(preview.get("to_agent") or "").strip()
            if target_agent and target_agent != clean_agent:
                continue
        claimed = claim_specific_message(bus_dir, team=clean_team, msg_path=candidate, lease_seconds=lease_seconds)
        if claimed is not None:
            return claimed
    return None


def reclaim_expired(
    bus_dir: Path,
    *,
    team: str,
    max_attempts: int = 3,
    now: _dt.datetime | None = None,
) -> dict[str, Any]:
    """Reclaim expired ``cur/`` leases back to ``new/``, or move to ``dlq/`` after *max_attempts*."""
    from agentteams import coord

    clean_team = coord._validate_slug(team, "team")
    dirs = _ensure_maildir(bus_dir / clean_team)
    ref_now = now if now is not None else _dt.datetime.now(_dt.timezone.utc)
    reclaimed: list[str] = []
    dead_lettered: list[str] = []

    for cur_path in sorted(dirs["cur"].glob("*.json")):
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
            dest = dirs["dlq"] / cur_path.name
            os.replace(cur_path, dest)
            _fsync_dir(dirs["cur"])
            _fsync_dir(dirs["dlq"])
            dead_lettered.append(msg_id)
        else:
            dest = dirs["new"] / cur_path.name
            os.replace(cur_path, dest)
            _fsync_dir(dirs["cur"])
            _fsync_dir(dirs["new"])
            reclaimed.append(msg_id)

    return {"reclaimed": reclaimed, "dead_lettered": dead_lettered}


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
    try:
        sender = coord._validate_slug(str(envelope.get("from") or ""), "sender")
    except ValueError:
        return "", "acked envelope has no valid sender"
    if sender == team:
        return "", "sender is this team"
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
) -> dict[str, Any]:
    """Move a claimed message from ``cur/`` to ``done/``, notify its sender, and optionally write a receipt.

    The completion reply is enqueued to the sender's ``new/`` *before* the envelope leaves
    ``cur/``, under the idempotency key ``ack-reply:<msg_id>:<outcome>``. A failed ack can
    therefore be retried without sending the reply twice, and an ack never completes silently.

    Args:
        bus_dir: Bus root directory.
        team: Team acknowledging the message.
        msg_id: ID of the claimed message in ``cur/``.
        receipt_dir: Coordination dir for an optional durable receipt.
        outcome: Final status recorded for the message.
        notify_sender: ``None`` (default) replies when *outcome* is in
            :data:`ACK_NOTIFY_OUTCOMES`; ``True`` replies for any outcome; ``False`` never
            replies. An ack reply, and a message this team sent itself, is never answered.
        reply_body: Completion summary for the reply (commit, PR, verification result).
            A structured default is used when empty.
        encryption: Optional encryption config applied to the reply, as for
            :func:`enqueue_message`.

    Returns:
        Dict with ``id``, ``status``, ``done_path``, ``receipt_path`` and ``reply``
        (``{"notified": bool, "to": str, "id": str, "reason": str}``).

    Raises:
        FileNotFoundError: If the message is not claimed in ``cur/``.
        ValueError: On an invalid team, id or outcome, or an OPSEC violation in *reply_body*.
            Nothing has moved when this is raised.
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
    reply_to, skip_reason = _plan_ack_reply(
        original, team=clean_team, outcome=clean_outcome, notify_sender=notify_sender
    )
    reply: dict[str, Any] = {"notified": False, "to": reply_to, "id": "", "reason": skip_reason}
    if reply_to:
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
        )
        reply = {"notified": True, "to": reply_to, "id": reply_path.stem, "reason": ""}

    done_path = dirs["done"] / f"{clean_id}.json"
    os.replace(cur_path, done_path)
    _fsync_dir(dirs["cur"])
    _fsync_dir(dirs["done"])

    payload = _read_bus_json(done_path)
    receipt_path: Path | None = None
    if receipt_dir is not None:
        week_str = iso_week()
        out_dir = receipt_dir / "archive" / week_str
        out_dir.mkdir(parents=True, exist_ok=True)
        receipt_path = out_dir / f"{clean_id}-receipt.md"
        is_encrypted = int(payload.get("enc_version") or 0) >= 1 or isinstance(payload.get("encryption"), dict)
        if is_encrypted:
            enc_info = payload.get("encryption") if isinstance(payload.get("encryption"), dict) else {}
            ct_sha = str(enc_info.get("ciphertext_sha256") or "unknown")
            receipt_subject = "[encrypted]"
            receipt_body = f"[encrypted payload redacted — ciphertext_sha256: `{ct_sha}`]"
        else:
            receipt_subject = str(payload.get("subject") or clean_id)
            receipt_body = str(payload.get("body") or "")
        receipt_text = (
            f"# Coordination Receipt: {receipt_subject}\n\n"
            f"- **Message ID:** `{clean_id}`\n"
            f"- **From:** `{payload.get('from', '')}`\n"
            f"- **To:** `{payload.get('to', clean_team)}`\n"
            f"- **Outcome:** `{clean_outcome}`\n"
            f"- **Acked at:** `{coord._utc_now_iso()}`\n\n"
            "## Summary\n\n"
            f"{receipt_body}\n"
        )
        coord._assert_opsec(receipt_text)
        replace_no_follow(receipt_path, receipt_text)
        _fsync_dir(out_dir)

    return {
        "id": clean_id,
        "status": clean_outcome,
        "done_path": str(done_path),
        "receipt_path": str(receipt_path) if receipt_path is not None else None,
        "reply": reply,
    }
