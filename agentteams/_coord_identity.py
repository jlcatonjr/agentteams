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
MAX_RECORDED_SESSIONS = 32
MAX_ACTIVE_SESSIONS_BYTES = 64 * 1024
ACTIVE_SESSION_MAX_AGE_SECONDS = 24 * 3600.0
_ACTIVE_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{1,128}\Z")
ACTIVE_SESSION_ALLOWED_KEYS: frozenset[str] = frozenset({
    "conversation_id",
    "instance_id",
    "team",
    "agent",
    "provider",
    "run_state",
    "routable_gui",
    "last_activity_ts",
    "role",
})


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


def _validate_session_field_id(value: str, label: str, *, allow_empty: bool = False) -> str:
    cleaned = str(value or "").strip()
    if not cleaned:
        if allow_empty:
            return ""
        raise ValueError(f"Invalid {label} {value!r}: must be non-empty")
    if "/" in cleaned or "\\" in cleaned or ".." in cleaned or not _ACTIVE_SESSION_ID_RE.fullmatch(cleaned):
        raise ValueError(
            f"Invalid {label} {value!r}: must match ^[A-Za-z0-9._:-]{{1,128}}$ without path traversal"
        )
    return cleaned


def _sanitize_active_session_entry(
    raw: dict[str, Any],
    *,
    default_team: str = "",
    now: float | None = None,
    max_age_seconds: float = ACTIVE_SESSION_MAX_AGE_SECONDS,
) -> dict[str, Any] | None:
    """Validate and project one ``active-sessions.json`` entry to the closed allowlist schema."""
    if not isinstance(raw, dict):
        return None
    extra = set(raw.keys()) - ACTIVE_SESSION_ALLOWED_KEYS
    if extra:
        return None
    ts_raw = raw.get("last_activity_ts")
    if isinstance(ts_raw, bool) or not isinstance(ts_raw, (int, float)):
        return None
    last_ts = float(ts_raw)
    ref_now = time.time() if now is None else float(now)
    if max_age_seconds > 0 and (ref_now - last_ts) > max_age_seconds:
        return None
    routable = raw.get("routable_gui", False)
    if not isinstance(routable, bool):
        return None
    try:
        conv_id = _validate_session_field_id(str(raw.get("conversation_id") or ""), "conversation_id", allow_empty=True)
        inst_id = _validate_session_field_id(str(raw.get("instance_id") or ""), "instance_id", allow_empty=False)
        team_val = validate_agent_role(str(raw.get("team") or default_team), "team")
        agent_val = validate_agent_role(str(raw.get("agent") or DEFAULT_AGENT_ROLE), "agent")
        prov_val = _validate_session_field_id(str(raw.get("provider") or "").lower(), "provider", allow_empty=False)
        run_state = _validate_session_field_id(str(raw.get("run_state") or "idle"), "run_state", allow_empty=False)
        role_raw = str(raw.get("role") or "").strip()
        role_val = _validate_session_field_id(role_raw, "role", allow_empty=False) if role_raw else ""
    except ValueError:
        return None
    if not conv_id:
        routable = False
    out: dict[str, Any] = {
        "conversation_id": conv_id,
        "instance_id": inst_id,
        "team": team_val,
        "agent": agent_val,
        "provider": prov_val,
        "run_state": run_state,
        "routable_gui": routable,
        "last_activity_ts": last_ts,
    }
    if role_val:
        out["role"] = role_val
    return out


def read_active_sessions(
    bus_dir: Path,
    *,
    team: str,
    now: float | None = None,
    max_age_seconds: float = ACTIVE_SESSION_MAX_AGE_SECONDS,
) -> list[dict[str, Any]]:
    """Read ``<bus_dir>/<team>/active-sessions.json`` safely (``O_NOFOLLOW``, <= 64 KiB, closed allowlist)."""
    clean_team = validate_agent_role(team, "team")
    if bus_dir.is_symlink():
        raise ValueError(f"refusing symlink: {bus_dir}")
    team_dir = bus_dir / clean_team
    if team_dir.is_symlink() or not team_dir.is_dir():
        return []
    target = team_dir / ACTIVE_SESSIONS_FILENAME
    if target.is_symlink() or not target.is_file():
        return []

    rflags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        rfd = os.open(str(target), rflags)
        try:
            st = os.fstat(rfd)
            if st.st_size > MAX_ACTIVE_SESSIONS_BYTES:
                return []
            raw = os.read(rfd, MAX_ACTIVE_SESSIONS_BYTES + 1)
        finally:
            os.close(rfd)
    except OSError:
        return []
    if len(raw) > MAX_ACTIVE_SESSIONS_BYTES:
        return []
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return []

    raw_list: list[Any]
    if isinstance(parsed, dict) and isinstance(parsed.get("sessions"), list):
        raw_list = parsed["sessions"]
    elif isinstance(parsed, list):
        raw_list = parsed
    else:
        return []

    ref_now = time.time() if now is None else float(now)
    valid: list[dict[str, Any]] = []
    for item in raw_list:
        if not isinstance(item, dict):
            continue
        # Tolerate legacy pre-R3 entries during migration by projecting only allowlisted fields
        # when legacy keys (session_id / workspace_root) are present on disk, while direct schema
        # writes enforce strict rejection.
        candidate = item
        if "session_id" in item or "workspace_root" in item:
            candidate = {
                "conversation_id": str(item.get("conversation_id") or ""),
                "instance_id": str(item.get("instance_id") or item.get("session_id") or ""),
                "team": str(item.get("team") or clean_team),
                "agent": str(item.get("agent") or DEFAULT_AGENT_ROLE),
                "provider": str(item.get("provider") or "unknown"),
                "run_state": str(item.get("run_state") or "idle"),
                "routable_gui": bool(item.get("routable_gui", False)) and bool(item.get("conversation_id")),
                "last_activity_ts": item.get("last_activity_ts", 0.0),
                **({"role": str(item["role"])} if item.get("role") else {}),
            }
        cleaned = _sanitize_active_session_entry(
            candidate, default_team=clean_team, now=ref_now, max_age_seconds=max_age_seconds
        )
        if cleaned is not None:
            valid.append(cleaned)
    valid.sort(key=lambda s: float(s.get("last_activity_ts") or 0.0))
    return valid[-MAX_RECORDED_SESSIONS:]


def upsert_active_session(
    bus_dir: Path,
    *,
    team: str,
    provider: str,
    instance_id: str = "",
    conversation_id: str = "",
    agent: str = DEFAULT_AGENT_ROLE,
    role: str = "",
    run_state: str = "idle",
    routable_gui: bool = False,
    extra_fields: dict[str, Any] | None = None,
    now: float | None = None,
) -> Path:
    """Atomically upsert a hardened session heartbeat in ``<bus_dir>/<team>/active-sessions.json``.

    Enforces:
    - ``0o600`` atomic write via ``replace_no_follow`` in ``0o700`` team directory.
    - Closed allowlist schema (never persists ``workspace_root``, ``ls_address``, or ``csrf_token``).
    - Strict regex ``^[A-Za-z0-9._:-]{1,128}$`` on IDs; ``routable_gui`` forced ``False`` without ``conversation_id``.
    - Max ``32`` entries per team, max ``64 KiB`` file size, and automatic pruning of entries stale ``> 24h``.
    """
    from agentteams.atomicio import replace_no_follow

    if extra_fields:
        unknown = sorted(set(extra_fields.keys()) - ACTIVE_SESSION_ALLOWED_KEYS)
        if unknown:
            raise ValueError(f"active-sessions.json rejects unknown field(s): {unknown}")

    clean_team = validate_agent_role(team, "team")
    clean_prov = _validate_session_field_id(provider.strip().lower(), "provider", allow_empty=False)
    clean_conv = _validate_session_field_id(conversation_id, "conversation_id", allow_empty=True)
    raw_inst = instance_id.strip() or clean_conv or f"{clean_prov}-pid-{os.getppid()}"
    clean_inst = _validate_session_field_id(raw_inst, "instance_id", allow_empty=False)
    clean_agent = validate_agent_role(agent.strip() or DEFAULT_AGENT_ROLE, "agent")
    clean_state = _validate_session_field_id(run_state.strip() or "idle", "run_state", allow_empty=False)
    clean_role = _validate_session_field_id(role.strip(), "role", allow_empty=False) if role.strip() else ""
    if not isinstance(routable_gui, bool):
        raise ValueError("routable_gui must be a boolean")
    eff_routable = bool(routable_gui and clean_conv)

    if bus_dir.is_symlink():
        raise ValueError(f"refusing symlink: {bus_dir}")
    bus_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    team_dir = bus_dir / clean_team
    if team_dir.is_symlink():
        raise ValueError(f"refusing symlink: {team_dir}")
    team_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    if os.name == "posix":
        os.chmod(team_dir, 0o700)
    target = team_dir / ACTIVE_SESSIONS_FILENAME
    if target.is_symlink():
        raise ValueError(f"refusing symlink: {target}")

    ts = time.time() if now is None else float(now)
    existing = read_active_sessions(bus_dir, team=clean_team, now=ts)

    entry: dict[str, Any] = {
        "conversation_id": clean_conv,
        "instance_id": clean_inst,
        "team": clean_team,
        "agent": clean_agent,
        "provider": clean_prov,
        "run_state": clean_state,
        "routable_gui": eff_routable,
        "last_activity_ts": ts,
    }
    if clean_role:
        entry["role"] = clean_role

    updated = [
        s for s in existing
        if not (
            str(s.get("provider") or "") == clean_prov
            and str(s.get("instance_id") or "") == clean_inst
        )
    ]
    updated.append(entry)
    updated.sort(key=lambda s: float(s.get("last_activity_ts") or 0.0))
    if len(updated) > MAX_RECORDED_SESSIONS:
        updated = updated[-MAX_RECORDED_SESSIONS:]

    rendered = json.dumps({"sessions": updated}, indent=2, sort_keys=True) + "\n"
    while len(rendered.encode("utf-8")) > MAX_ACTIVE_SESSIONS_BYTES and len(updated) > 1:
        updated = updated[1:]
        rendered = json.dumps({"sessions": updated}, indent=2, sort_keys=True) + "\n"
    if len(rendered.encode("utf-8")) > MAX_ACTIVE_SESSIONS_BYTES:
        raise ValueError(f"active-sessions.json payload exceeds {MAX_ACTIVE_SESSIONS_BYTES} bytes")

    replace_no_follow(target, rendered, mode=0o600)
    return target


def record_provider_session(
    bus_dir: Path,
    *,
    team: str,
    provider: str,
    workspace_root: Path | None = None,
    session_id: str = "",
    conversation_id: str = "",
    agent_role: str = "",
    run_state: str = "idle",
    routable_gui: bool = False,
    now: float | None = None,
) -> Path | None:
    """Backward-compatible wrapper around :func:`upsert_active_session` (never persists *workspace_root*)."""
    del workspace_root  # R3 OPSEC: workspace_root is dropped from active-sessions.json
    clean_prov = provider.strip().lower()
    if not clean_prov:
        return None
    conv = conversation_id.strip() or (session_id.strip() if clean_prov == "antigravity" else "")
    return upsert_active_session(
        bus_dir,
        team=team,
        provider=clean_prov,
        instance_id=session_id.strip(),
        conversation_id=conv,
        agent=agent_role.strip() or DEFAULT_AGENT_ROLE,
        role=agent_role.strip(),
        run_state=run_state,
        routable_gui=bool(routable_gui and conv),
        now=now,
    )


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
    "ACTIVE_SESSION_ALLOWED_KEYS",
    "ACTIVE_SESSION_MAX_AGE_SECONDS",
    "AgentIdentity",
    "DEFAULT_AGENT_ROLE",
    "MAX_ACTIVE_SESSIONS_BYTES",
    "MAX_RECORDED_SESSIONS",
    "NON_ROUTABLE_SYSTEM_SENDERS",
    "check_claim_owner",
    "detect_provider_from_env",
    "is_routable_sender",
    "read_active_sessions",
    "record_provider_session",
    "resolve_agent_identity",
    "stamp_claimed_by",
    "upsert_active_session",
    "validate_agent_role",
    "validate_artifacts",
    "validate_instance_id",
    "write_ack_receipt",
]
