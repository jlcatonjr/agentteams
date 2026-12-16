"""_coord_identity.py — Agent identity, lease ownership, non-routable system senders, and cross-provider heartbeats."""

from __future__ import annotations

import json
import logging
import os
import re
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_LOG = logging.getLogger(__name__)

#: System-generated senders that have no inbox consumer and must never receive ack replies or DLQ bounces.
NON_ROUTABLE_SYSTEM_SENDERS: frozenset[str] = frozenset({"coord-watchdog"})

#: Default canonical agent role slug when a shared MCP server is not pinned via --agent / AGENTTEAMS_AGENT_ID.
DEFAULT_AGENT_ROLE: str = "orchestrator"

_ROLE_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,120}$")
_INSTANCE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:@-]{0,160}$")

_SESSION_ENV_VARS: tuple[tuple[str, str], ...] = (
    ("ANTIGRAVITY_CONVERSATION_ID", "antigravity"),
    ("CLAUDE_SESSION_ID", "claude"),
    ("CODEX_SESSION_ID", "codex"),
    ("COPILOT_SESSION_ID", "copilot"),
    ("GOOSE_SESSION_ID", "goose"),
)

ACTIVE_SESSIONS_FILENAME = "active-sessions.json"
MAX_RECORDED_SESSIONS = 20


def is_routable_sender(sender: str) -> bool:
    """Return False for non-routable system senders (e.g. ``coord-watchdog``) or empty strings."""
    cleaned = sender.strip().lower()
    return bool(cleaned) and cleaned not in NON_ROUTABLE_SYSTEM_SENDERS


def validate_agent_role(value: str, label: str = "agent") -> str:
    """Validate a canonical lowercase agent role slug."""
    cleaned = value.strip()
    if not cleaned or ".." in cleaned or not _ROLE_RE.fullmatch(cleaned):
        raise ValueError(f"Invalid {label} {value!r}: must match ^[a-z0-9][a-z0-9._-]{{0,120}}$ without '..'")
    return cleaned


def validate_instance_id(value: str, label: str = "instance_id") -> str:
    """Validate an agent instance/session identifier (no path separators or traversal)."""
    cleaned = value.strip()
    if not cleaned or "/" in cleaned or "\\" in cleaned or ".." in cleaned or not _INSTANCE_RE.fullmatch(cleaned):
        raise ValueError(f"Invalid {label} {value!r}")
    return cleaned


@dataclass(frozen=True)
class AgentIdentity:
    """Two-level agent messaging identity: canonical role slug + ephemeral session/instance ID."""

    role: str = ""
    instance_id: str = ""


def resolve_agent_identity(
    *,
    pinned_agent: str | None = None,
    instance_id: str | None = None,
    env: dict[str, str] | None = None,
    mint_instance: bool = True,
) -> AgentIdentity:
    """Resolve ``(role, instance_id)`` from explicit args, environment variables, or process-scoped minting."""
    environ = os.environ if env is None else env
    raw_role = pinned_agent if pinned_agent is not None else environ.get("AGENTTEAMS_AGENT_ID", "")
    role = validate_agent_role(raw_role, "agent") if raw_role and raw_role.strip() else ""

    raw_inst = instance_id if instance_id is not None else environ.get("AGENTTEAMS_INSTANCE_ID", "")
    if not raw_inst or not raw_inst.strip():
        for env_key, _prov in _SESSION_ENV_VARS:
            candidate = environ.get(env_key, "").strip()
            if candidate and _INSTANCE_RE.fullmatch(candidate) and ".." not in candidate:
                raw_inst = candidate
                break

    if raw_inst and raw_inst.strip():
        inst = validate_instance_id(raw_inst, "instance_id")
    elif mint_instance:
        prefix = role or "inst"
        inst = f"{prefix}-{uuid.uuid4().hex[:8]}"
    else:
        inst = ""

    return AgentIdentity(role=role, instance_id=inst)


def stamp_claimed_by(
    payload: dict[str, Any],
    *,
    agent: str = "",
    instance_id: str = "",
) -> None:
    """Record ``claimed_by`` ownership metadata on a claimed ``cur/`` envelope when identity is supplied."""
    clean_agent = validate_agent_role(agent, "claimed_by.agent") if agent.strip() else ""
    clean_inst = validate_instance_id(instance_id, "claimed_by.instance_id") if instance_id.strip() else ""
    if not clean_agent and not clean_inst:
        return
    owner: dict[str, str] = {}
    if clean_agent:
        owner["agent"] = clean_agent
    if clean_inst:
        owner["instance_id"] = clean_inst
    payload["claimed_by"] = owner


def check_claim_owner(
    payload: dict[str, Any],
    *,
    agent: str = "",
    instance_id: str = "",
    force: bool = False,
) -> None:
    """Verify lease ownership on ``renew_lease`` / ``nack_message`` / ``ack_message`` (backward-compatible).

    The instance id decides when both sides have one: the same instance owns the claim whatever agent
    it was claimed for, because ``coord_claim(agent=...)`` stamps the requested agent while a server
    with no pinned agent acks, renews and nacks as :data:`DEFAULT_AGENT_ROLE`. The agents are compared
    only when an instance id is missing on either side.

    Args:
        payload: The claimed envelope.
        agent: The caller's agent role, or ``""`` when unknown.
        instance_id: The caller's instance id, or ``""`` when unknown.
        force: Skip the check.

    Raises:
        ValueError: If the claim belongs to another instance, or (with an instance id missing) another agent.
    """
    if force:
        return
    owner = payload.get("claimed_by")
    if not isinstance(owner, dict):
        return
    owner_inst = str(owner.get("instance_id") or "").strip()
    owner_agent = str(owner.get("agent") or "").strip()
    caller_inst = instance_id.strip()
    caller_agent = agent.strip()
    if owner_inst and caller_inst:
        if owner_inst == caller_inst:
            return
        raise ValueError(
            f"Lease ownership mismatch: message is claimed by instance {owner_inst!r}, not {caller_inst!r} "
            "(pass force=True to override)."
        )
    if owner_agent and caller_agent and owner_agent != caller_agent:
        raise ValueError(
            f"Lease ownership mismatch: message is claimed by agent {owner_agent!r}, not {caller_agent!r} "
            "(pass force=True to override)."
        )


def detect_provider_from_env(env: dict[str, str] | None = None) -> tuple[str, str]:
    """Infer ``(provider, session_id)`` from known host session environment variables."""
    environ = os.environ if env is None else env
    for env_key, provider in _SESSION_ENV_VARS:
        val = environ.get(env_key, "").strip()
        if val:
            return provider, val
    return "", ""


def record_provider_session(
    bus_dir: Path,
    *,
    team: str,
    provider: str,
    workspace_root: Path | None = None,
    session_id: str = "",
    agent_role: str = "",
    now: float | None = None,
) -> Path | None:
    """Atomically upsert a cross-provider session heartbeat in ``<bus_dir>/<team>/active-sessions.json``."""
    clean_prov = provider.strip().lower()
    if not clean_prov:
        return None
    team_dir = bus_dir / team
    if team_dir.is_symlink():
        raise ValueError(f"refusing symlink: {team_dir}")
    team_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = team_dir / ACTIVE_SESSIONS_FILENAME
    if target.is_symlink():
        raise ValueError(f"refusing symlink: {target}")

    sessions: list[dict[str, Any]] = []
    if target.is_file():
        rflags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
        try:
            rfd = os.open(str(target), rflags)
            try:
                raw = os.read(rfd, 256 * 1024)
            finally:
                os.close(rfd)
            parsed = json.loads(raw.decode("utf-8"))
            if isinstance(parsed, dict) and isinstance(parsed.get("sessions"), list):
                sessions = [s for s in parsed["sessions"] if isinstance(s, dict)]
            elif isinstance(parsed, list):
                sessions = [s for s in parsed if isinstance(s, dict)]
        except (OSError, UnicodeDecodeError, ValueError) as exc:
            _LOG.debug("ignoring unreadable active-sessions.json %s: %s", target, exc)

    ts = time.time() if now is None else float(now)
    sid = session_id.strip() or f"{clean_prov}-pid-{os.getppid()}"
    entry: dict[str, Any] = {
        "provider": clean_prov,
        "session_id": sid,
        "last_activity_ts": ts,
    }
    if workspace_root is not None:
        entry["workspace_root"] = str(workspace_root)
    if agent_role.strip():
        entry["agent"] = agent_role.strip()

    updated = [
        s for s in sessions
        if not (str(s.get("provider") or "") == clean_prov and str(s.get("session_id") or "") == sid)
    ]
    updated.append(entry)
    if len(updated) > MAX_RECORDED_SESSIONS:
        updated = sorted(updated, key=lambda s: float(s.get("last_activity_ts") or 0.0))[-MAX_RECORDED_SESSIONS:]

    tmp = target.with_name(f".{target.name}.tmp.{os.getpid()}")
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(str(tmp), flags, 0o600)
    try:
        os.write(fd, (json.dumps({"sessions": updated}, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    finally:
        os.close(fd)
    if os.name == "posix":
        os.chmod(tmp, 0o600)
    os.replace(str(tmp), str(target))
    return target


_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")


def validate_artifacts(artifacts: list[dict[str, str]] | None) -> list[dict[str, str]]:
    """Validate structured pointer artifacts (``[{"path": "~/...", "sha256": "<64-hex>"}]``)."""
    if not artifacts:
        return []
    from agentteams import coord

    cleaned: list[dict[str, str]] = []
    for idx, entry in enumerate(artifacts):
        if not isinstance(entry, dict):
            raise ValueError(f"artifacts[{idx}] must be an object with 'path' and 'sha256'")
        raw_path, raw_sha = entry.get("path"), entry.get("sha256")
        if not isinstance(raw_path, str) or not isinstance(raw_sha, str):
            raise ValueError(f"artifacts[{idx}] requires string 'path' and 'sha256'")
        ap, ah = raw_path.strip(), raw_sha.strip()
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


def write_ack_receipt(
    receipt_dir: Path,
    *,
    clean_id: str,
    clean_team: str,
    clean_outcome: str,
    payload: dict[str, Any],
    fsync_dir_fn: Any,
) -> Path:
    """Write a durable Markdown ack receipt under ``<receipt_dir>/archive/<iso_week>/``."""
    from agentteams import coord
    from agentteams.atomicio import replace_no_follow
    from agentteams.sandbox_handoff import iso_week

    out_dir = receipt_dir / "archive" / iso_week()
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
    fsync_dir_fn(out_dir)
    return receipt_path


__all__ = [
    "ACTIVE_SESSIONS_FILENAME",
    "AgentIdentity",
    "DEFAULT_AGENT_ROLE",
    "NON_ROUTABLE_SYSTEM_SENDERS",
    "check_claim_owner",
    "detect_provider_from_env",
    "is_routable_sender",
    "record_provider_session",
    "resolve_agent_identity",
    "stamp_claimed_by",
    "validate_agent_role",
    "validate_artifacts",
    "validate_instance_id",
    "write_ack_receipt",
]
