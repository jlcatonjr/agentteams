"""coord.py — ``agentteams-coord`` / ``agentteams-coord-read``: first-party stdio MCP server for cross-repo coordination.

Serves ``agentteams --serve-mcp coord`` (bus-write opt-in, scoped to ``orchestrator`` and ``repo-liaison``)
and ``agentteams --serve-mcp coord-read`` (strictly read-only, scoped to auditors and orchestrators)
over ``agentteams``'s hardened POSIX Maildir bus (``~/.agentteams/bus/<team_id>/{tmp,new,cur,done,dlq,quarantine}/``).

Design invariants:
- **Stdlib-only, zero network, zero credentials:** Delegates directly to :mod:`agentteams._coord_bus`,
  :mod:`agentteams._coord_dispatch`, :mod:`agentteams.coord`, and :mod:`agentteams.mcp_servers._stdio`.
- **Strict Rule S-2 (no cross-repo git/tree writes):** Writes ONLY to the neutral Maildir bus
  (``0o700`` dirs, ``0o600`` atomic fsynced JSON envelopes) and, on ``coord_ack`` with
  ``write_receipt=true``, to the caller's *own* ``<root>/references/cross-orchestrator-requests/archive/``.
- **C-4 (Content is data):** Every inbox item, claimed envelope, wait wake-up, and pointer read carries
  ``content_authority`` (``"tier-6-inert"`` by default; ``"management-directive"`` only when
  :func:`agentteams._coord_dispatch.verify_handoff_authority` verifies a signed row against ``root``).
- **POLA & anti-spoofing:** Launch-time ``--team`` / ``AGENTTEAMS_COORD_TEAM`` (or ``<root>/brief.json``
  ``team_id`` in single-workspace mode) pins ``sender`` and consumer ``team`` fail-closed. ``bus_dir`` and
  ``root`` are never accepted from tool arguments.
- **OPSEC:** Rejects absolute local home paths fail-closed on every outbound write.
- **Optional SHA-256-pinned peer pointer reads (``--allow-peer-pointers`` / ``AGENTTEAMS_COORD_ALLOW_POINTERS=1``):**
  Default OFF. Read-only, lexically confined before filesystem access, ``dir_fd`` + ``O_DIRECTORY|O_NOFOLLOW``
  traversal, exact 64-hex SHA-256 match required, capped at 64 KiB.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any, TextIO

from agentteams import _coord_backend, _coord_bus, _coord_crypto, _coord_dispatch, _coord_identity, _coord_lifecycle, _coord_threads, coord
from agentteams._coord_team_discovery import discover_team_id
from agentteams.mcp_servers._coord_tools import (
    ALLOWED_POINTER_SUBDIRS,
    MAX_BODY_CHARS,
    MAX_ENVELOPE_BYTES,
    MAX_LEASE_SECONDS,
    MAX_META_STR_CHARS,
    MAX_POINTER_BYTES,
    MAX_POINTER_PATH_CHARS,
    MAX_POLL_INTERVAL,
    MAX_SUBJECT_CHARS,
    MAX_WAIT_SECONDS,
    MIN_LEASE_SECONDS,
    MIN_POLL_INTERVAL,
    READ_ONLY_SERVER_NAME,
    READ_ONLY_TOOLS,
    SERVER_NAME,
    _TOOL_ALLOWED_KEYS,
    _assert_opsec,
    _build_thread_status,
    _check_allowed_keys,
    _check_not_symlink,
    _list_sessions_impl,
    _load_team_roots,
    _log_server_error,
    _opt_bool,
    _opt_str,
    _outbound_encryption,
    _parse_allowed_teams,
    _read_fd_bounded,
    _read_peer_pointer_impl,
    _read_regular_nofollow,
    _read_session_conversation_id,
    _tool_defs,
    _validate_msg_id,
    _validate_slug,
    _validate_status,
)
from agentteams.mcp_servers._stdio import ToolError, serve

_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")

#: Default module-level tool definitions for ``agentteams --serve-mcp coord`` / ``coord-read``.
TOOLS: list[dict[str, Any]] = _tool_defs(read_only=False, allow_peer_pointers=True)
READ_ONLY_TOOLS_DEF: list[dict[str, Any]] = _tool_defs(read_only=True, allow_peer_pointers=True)


# ---------------------------------------------------------------------------
# Strict runtime validation, OPSEC, and symlink-hardened filesystem helpers
# ---------------------------------------------------------------------------


def _bus_dirs_readonly(bus_dir: Path, team: str) -> dict[str, Path] | None:
    """Validate existing Maildir structure without creating or chmodding any directory."""
    _check_not_symlink(bus_dir, "bus_dir")
    if not bus_dir.exists():
        return None
    team_dir = bus_dir / team
    _check_not_symlink(team_dir, f"team dir {team}")
    if not team_dir.exists():
        return None
    dirs: dict[str, Path] = {}
    for sub in _coord_bus._MAILDIR_SUBDIRS:
        sub_dir = team_dir / sub
        _check_not_symlink(sub_dir, f"maildir {team}/{sub}")
        dirs[sub] = sub_dir
    return dirs


def _ensure_bus_safe(bus_dir: Path, team: str, *, read_only: bool = False) -> dict[str, Path]:
    """Ensure ``bus_dir`` and ``bus_dir/<team>/{tmp,new,cur,done,dlq,quarantine}`` are 0o700 non-symlinks."""
    if read_only:
        existing = _bus_dirs_readonly(bus_dir, team)
        if existing is not None:
            return existing
        return {sub: bus_dir / team / sub for sub in _coord_bus._MAILDIR_SUBDIRS}

    _check_not_symlink(bus_dir, "bus_dir")
    bus_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    _check_not_symlink(bus_dir, "bus_dir")
    os.chmod(bus_dir, 0o700)

    team_dir = bus_dir / team
    _check_not_symlink(team_dir, f"team dir {team}")
    team_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    _check_not_symlink(team_dir, f"team dir {team}")
    os.chmod(team_dir, 0o700)

    dirs: dict[str, Path] = {}
    for sub in _coord_bus._MAILDIR_SUBDIRS:
        sub_dir = team_dir / sub
        _check_not_symlink(sub_dir, f"maildir {team}/{sub}")
        sub_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        _check_not_symlink(sub_dir, f"maildir {team}/{sub}")
        os.chmod(sub_dir, 0o700)
        dirs[sub] = sub_dir
    return dirs


def _backend(cfg: CoordServerConfig, team: str) -> Any:
    """Return the selected storage backend bound to *team* (C1: its sender is *team*)."""
    try:
        return _coord_backend.get_backend(cfg.bus_dir, team)
    except (ValueError, PermissionError) as exc:  # PermissionError: C8 refuses dual under exclusive
        raise ToolError(str(exc)) from None


def _read_envelope(path: Path) -> dict[str, Any]:
    raw = _read_regular_nofollow(path, max_bytes=MAX_ENVELOPE_BYTES)
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise ToolError(f"malformed JSON envelope: {path.name}") from None
    if not isinstance(data, dict):
        raise ToolError(f"envelope {path.name} is not a JSON object")
    return data


def _inside(root: Path, candidate: Path) -> Path:
    resolved_root = root.resolve()
    resolved = candidate.resolve()
    if not resolved.is_relative_to(resolved_root):
        raise ToolError("path resolves outside the workspace root; refusing")
    return resolved


def _check_no_symlinks_under(root: Path, rel_parts: tuple[str, ...]) -> Path:
    cursor = root
    for part in rel_parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ToolError(f"refusing symlink component {part!r} under workspace")
    return cursor


def _infer_team_from_root(root: Path | None) -> str | None:
    """Discover explicit schema-validated ``team_id`` across canonical descriptor paths.

    Checks ``.agentteams/brief.json`` -> ``brief.json`` -> ``.github/agents/_build-description.json``.
    Never infers ``team_id`` from ``.git/config`` (POLA / ADV-2026-12-08-04).
    """
    return discover_team_id(root).team_id


def _validate_pointer_args(artifact_path: Any, artifact_sha256: Any) -> tuple[str, str]:
    if artifact_path is None and artifact_sha256 is None:
        return "", ""
    if not isinstance(artifact_path, str) or not isinstance(artifact_sha256, str):
        raise ToolError("artifact_path and artifact_sha256 must both be provided as strings")
    ap = artifact_path.strip()
    ah = artifact_sha256.strip()
    if not ap or not ah:
        raise ToolError("artifact_path and artifact_sha256 must both be non-empty when either is set")
    if len(ap) > MAX_POINTER_PATH_CHARS:
        raise ToolError(f"artifact_path exceeds maxLength {MAX_POINTER_PATH_CHARS}")
    _assert_opsec(ap)
    if not ap.startswith("~/") or "\\" in ap:
        raise ToolError("artifact_path must be a clean '~/'-relative POSIX path")
    tail = ap[2:]
    if not tail or tail.startswith("/") or Path(tail).is_absolute():
        raise ToolError("artifact_path must not start with multiple slashes or an absolute path")
    parts = tail.split("/")
    if any(p in ("", ".", "..") for p in parts):
        raise ToolError("artifact_path must not contain empty, '.', or '..' path segments")
    if not _HEX64_RE.fullmatch(ah):
        raise ToolError("artifact_sha256 must be a 64-character lowercase hex SHA-256 digest")
    return ap, ah


def _verify_authority(envelope: dict[str, Any], root: Path | None, *, team: str, encryption_mode: str = "off") -> dict[str, Any]:
    if root is not None:
        try:
            res = _coord_dispatch.verify_handoff_authority(envelope, root, encryption_mode=encryption_mode, reading_team=team)
            if isinstance(res, dict) and res.get("authorized") is True:
                return res
            if isinstance(res, dict):
                return {
                    **res,
                    "authority_tier": "tier-6-inert",
                    "authorized": False,
                }
        except (OSError, ValueError, RuntimeError) as exc:
            return {
                "authority_tier": "tier-6-inert",
                "authorized": False,
                "directive_id": str(envelope.get("directive_id") or ""),
                "reason": f"verification failed closed ({type(exc).__name__})",
            }
    directive_id = str(envelope.get("directive_id") or "").strip()
    if not directive_id:
        return {
            "authority_tier": "tier-6-inert",
            "authorized": False,
            "directive_id": "",
            "reason": "no directive_id attached; peer content is Tier-6 inert data",
        }
    return {
        "authority_tier": "tier-6-inert",
        "authorized": False,
        "directive_id": directive_id,
        "reason": "directive verification requires a matching workspace root (fail-closed)",
    }


# ---------------------------------------------------------------------------
# Server context & tool dispatch
# ---------------------------------------------------------------------------


class CoordServerConfig:
    """Immutable launch-time policy for an ``agentteams-coord`` MCP server instance."""

    __slots__ = (
        "bus_dir", "pinned_team", "pinned_agent", "instance_id", "multi_team", "allowed_teams",
        "team_roots", "read_only", "exclusive_profile", "allow_peer_pointers", "peer_base_dir",
        "home_dir", "encryption_mode", "allow_multi_team_decrypt", "allow_unsigned_insecure",
        "exclude_directives", "_configured_encryption_mode", "_instance_id_explicit",
    )

    def __init__(
        self,
        *,
        bus_dir: Path | None = None,
        pinned_team: str | None = None,
        pinned_agent: str | None = None,
        instance_id: str | None = None,
        multi_team: bool = False,
        allowed_teams: frozenset[str] | None = None,
        team_roots: dict[str, Path] | None = None,
        read_only: bool = False,
        exclusive_profile: bool = False,
        allow_peer_pointers: bool = False,
        peer_base_dir: Path | None = None,
        home_dir: Path | None = None,
        encryption_mode: str | None = None,
        allow_multi_team_decrypt: bool = False,
        allow_unsigned_insecure: bool = False,
        exclude_directives: bool = False,
    ) -> None:
        if pinned_team and multi_team:
            raise ToolError("--team and --multi-team are mutually exclusive")
        self.home_dir = (home_dir or Path.home()).expanduser()
        self.bus_dir = (bus_dir or (self.home_dir / ".agentteams" / "bus")).expanduser()
        self.pinned_team = _validate_slug(pinned_team, "team") if pinned_team else None
        unminted = _coord_identity.resolve_agent_identity(
            pinned_agent=pinned_agent, instance_id=instance_id, mint_instance=False
        )
        ident = _coord_identity.resolve_agent_identity(
            pinned_agent=pinned_agent, instance_id=instance_id, mint_instance=True
        )
        self.pinned_agent = ident.role or None
        self.instance_id = ident.instance_id
        self._instance_id_explicit = bool(unminted.instance_id)
        self.multi_team = bool(multi_team)
        self.team_roots: dict[str, Path] = dict(team_roots) if team_roots else {}
        if allowed_teams is not None:
            self.allowed_teams = allowed_teams
        elif self.multi_team and self.team_roots:
            self.allowed_teams = frozenset(self.team_roots.keys())
        else:
            self.allowed_teams = None
        self.read_only = bool(read_only)
        self.exclusive_profile = bool(exclusive_profile)
        self.allow_peer_pointers = bool(allow_peer_pointers)
        self.peer_base_dir = (peer_base_dir or (self.home_dir / "githubrepositories")).expanduser()
        self.allow_unsigned_insecure = bool(allow_unsigned_insecure)
        self.exclude_directives = bool(exclude_directives)
        self._configured_encryption_mode = encryption_mode
        eff_kr = os.environ.get(_coord_crypto.KEYRING_DIR_ENV) or str(self.home_dir / ".config" / "agentteams" / "keys")
        try:
            if self.pinned_team and not self.multi_team:
                self.encryption_mode = _coord_crypto.resolve_outbound_encryption_mode(
                    encryption_mode,
                    sender=self.pinned_team,
                    allow_unsigned_insecure=self.allow_unsigned_insecure,
                    keyring_dir=eff_kr,
                )
            else:
                self.encryption_mode = _coord_crypto.resolve_encryption_mode(encryption_mode, default="off")
        except ValueError as exc:
            raise ToolError(str(exc)) from None
        self.allow_multi_team_decrypt = bool(allow_multi_team_decrypt)
        if self.multi_team and self.encryption_mode == "required" and not self.allow_multi_team_decrypt:
            raise ToolError(
                "--multi-team is refused when encryption_mode='required' to prevent cross-team decryption "
                "oracle access (use per-workspace --team servers, or pass --allow-multi-team-decrypt explicitly)"
            )


def _resolve_session_conversation_id(cfg: CoordServerConfig, team: str) -> str:
    return _read_session_conversation_id(cfg.bus_dir, team, _read_regular_nofollow)


def _resolve_sender_instance(cfg: CoordServerConfig, team: str) -> str:
    if cfg._instance_id_explicit:
        return cfg.instance_id
    return _resolve_session_conversation_id(cfg, team) or cfg.instance_id


def _resolve_team(arguments: dict[str, Any], cfg: CoordServerConfig, root: Path | None, field: str = "team") -> str:
    pinned = cfg.pinned_team or (None if cfg.multi_team else _infer_team_from_root(root))
    raw = arguments.get(field)
    if pinned is not None:
        if raw is not None:
            given = _validate_slug(raw, field)
            if given != pinned:
                raise ToolError(
                    f"{field} is pinned to {pinned!r} for this server instance; refusing {given!r}"
                )
        return pinned
    if not cfg.multi_team:
        raise ToolError(
            "server has no pinned team_id (pass --team or run from a workspace with brief.json team_id, "
            "or launch explicitly with --multi-team)"
        )
    if raw is None:
        raise ToolError(f"{field} is required in multi-team mode")
    team = _validate_slug(raw, field)
    if cfg.allowed_teams is not None and team not in cfg.allowed_teams:
        raise ToolError(f"{field} {team!r} is outside --allowed-teams")
    return team


def _root_for_team(root: Path | None, cfg: CoordServerConfig, team: str) -> Path | None:
    """Resolve workspace root for *team*, honoring ``--team-roots-file`` in multi-team mode."""
    if cfg.multi_team:
        mapped = cfg.team_roots.get(team)
        if mapped is not None and not mapped.is_symlink() and mapped.is_dir():
            inferred = _infer_team_from_root(mapped)
            if inferred is None or inferred == team:
                return mapped
        if root is not None:
            inferred = _infer_team_from_root(root)
            if inferred == team:
                return root
        return None
    return root


def _sanitize_envelope_for_client(env: dict[str, Any], auth: dict[str, Any]) -> dict[str, Any]:
    out = {k: v for k, v in env.items() if k != "claimed_path"}
    out["content_authority"] = auth["authority_tier"]
    out["authority"] = auth
    return out


def _read_peer_pointer(
    artifact_path: Any,
    expected_sha256: Any,
    cfg: CoordServerConfig,
    *,
    root: Path | None = None,
    from_team: Any = None,
    msg_id: Any = None,
    team: Any = None,
) -> dict[str, Any]:
    return _read_peer_pointer_impl(
        artifact_path, expected_sha256, cfg,
        validate_pointer_args=_validate_pointer_args, read_fd_bounded=_read_fd_bounded,
        root=root, infer_team=_infer_team_from_root,
        from_team=from_team, msg_id=msg_id, team=team,
    )


def dispatch_tool(
    name: str,
    arguments: dict[str, Any],
    root: Path | None,
    cfg: CoordServerConfig,
) -> Any:
    """Execute one ``agentteams-coord`` tool under *cfg*."""
    if not isinstance(arguments, dict):
        raise ToolError("arguments must be a JSON object")
    _check_allowed_keys(name, arguments)
    if cfg.exclusive_profile:
        raise ToolError("cross-repo coordination bus is disabled under privilege_profile 'exclusive' (fail-closed)")
    if cfg.read_only and name not in READ_ONLY_TOOLS:
        raise ToolError(f"tool {name!r} is disabled in --read-only mode")

    try:
        return _dispatch_inner(name, arguments, root, cfg)
    except ToolError:
        raise
    except (OSError, ValueError) as exc:
        raise ToolError(f"{name} failed ({type(exc).__name__})") from None


def _dispatch_inner(
    name: str,
    arguments: dict[str, Any],
    root: Path | None,
    cfg: CoordServerConfig,
) -> Any:
    if name == "coord_inbox":
        team = _resolve_team(arguments, cfg, root, "team")
        raw_agent = arguments.get("agent")
        agent_filter = _validate_slug(raw_agent, "agent") if raw_agent is not None else cfg.pinned_agent
        include_local = _opt_bool(arguments, "include_local", False)
        do_verify = _opt_bool(arguments, "verify_authority", False)
        team_root = _root_for_team(root, cfg, team)
        _ensure_bus_safe(cfg.bus_dir, team, read_only=cfg.read_only)
        items: list[dict[str, Any]] = []
        for msg_path, env in _backend(cfg, team).read_bucket("new", _read_envelope, (ToolError,)):
            to_agent = str(env.get("to_agent") or "").strip()
            if agent_filter is not None and to_agent and to_agent != agent_filter:
                continue
            from_agent = str(env.get("from_agent") or "").strip()
            auth = _verify_authority(env, team_root, team=team, encryption_mode=cfg.encryption_mode) if do_verify else {
                "authority_tier": "tier-6-inert",
                "authorized": False,
                "directive_id": str(env.get("directive_id") or ""),
                "reason": "unverified inbox preview (Tier-6 inert data)",
            }
            items.append(
                {
                    "source": "bus",
                    "id": str(env.get("id") or msg_path.stem),
                    "from": str(env.get("from") or ""),
                    "to": str(env.get("to") or team),
                    "ts": str(env.get("ts") or ""),
                    "status": str(env.get("status") or "open"),
                    "subject": str(env.get("subject") or ""),
                    "handoff_id": str(env.get("handoff_id") or ""),
                    "content_authority": auth["authority_tier"],
                    **({"to_agent": to_agent} if to_agent else {}),
                    **({"from_agent": from_agent} if from_agent else {}),
                    **({k: env[k] for k in ("correlation_id", "in_reply_to", "message_type", "priority", "expires_at", "not_before") if env.get(k)}),
                    **({"authority": auth} if do_verify else {}),
                }
            )
        if include_local and team_root is not None:
            coord_dir = _check_no_symlinks_under(team_root, ("references", "cross-orchestrator-requests"))
            if coord_dir.is_dir():
                _inside(team_root, coord_dir)
                for item in coord.list_inbox(coord_dir, team=team, include_terminal=False, bus_dir=None):
                    items.append(
                        {
                            "source": "coord",
                            "id": item["id"],
                            "from": item["from"],
                            "to": item["to"],
                            "date": item["date"],
                            "status": item["status"],
                            "last_seq": item.get("last_seq", 0),
                            "content_authority": "tier-6-inert",
                        }
                    )
        return {
            "team": team,
            "agent": agent_filter or _coord_identity.DEFAULT_AGENT_ROLE,
            "instance_id": cfg.instance_id,
            "mode": "multi-team" if cfg.multi_team else "pinned",
            "count": len(items),
            "content_authority": "tier-6-inert",
            "items": items,
        }

    if name == "coord_enqueue":
        sender = _resolve_team(arguments, cfg, root, "sender")
        recipient = _validate_slug(arguments.get("recipient"), "recipient")
        raw_to_agent = arguments.get("to_agent")
        raw_from_agent = arguments.get("from_agent")
        raw_to_instance = arguments.get("to_instance")
        to_agent = _validate_slug(raw_to_agent, "to_agent") if raw_to_agent is not None else ""
        from_agent = (
            _validate_slug(raw_from_agent, "from_agent")
            if raw_from_agent is not None
            else (cfg.pinned_agent or _coord_identity.DEFAULT_AGENT_ROLE)
        )
        try:
            to_instance = (
                _coord_identity.validate_instance_id(str(raw_to_instance), "to_instance")
                if raw_to_instance is not None and str(raw_to_instance).strip()
                else ""
            )
        except ValueError as exc:
            raise ToolError(str(exc)) from None
        sender_instance = _resolve_sender_instance(cfg, sender)
        if cfg.allowed_teams is not None and recipient not in cfg.allowed_teams:
            raise ToolError(f"recipient {recipient!r} is outside --allowed-teams")
        subject = arguments.get("subject")
        body = arguments.get("body")
        if not isinstance(subject, str) or not subject.strip() or len(subject) > MAX_SUBJECT_CHARS:
            raise ToolError(f"subject must be a non-empty string of at most {MAX_SUBJECT_CHARS} chars")
        if not isinstance(body, str) or not body.strip() or len(body) > MAX_BODY_CHARS:
            raise ToolError(f"body must be a non-empty string of at most {MAX_BODY_CHARS} chars")
        status = _validate_status(arguments.get("status", "open"))
        handoff_id = _opt_str(arguments, "handoff_id", max_len=MAX_META_STR_CHARS)
        directive_id = _opt_str(arguments, "directive_id", max_len=MAX_META_STR_CHARS)
        idempotency_key = _opt_str(arguments, "idempotency_key", max_len=MAX_META_STR_CHARS)
        if idempotency_key.strip().startswith(_coord_bus.ACK_REPLY_KEY_PREFIX):
            raise ToolError("idempotency_key prefix 'ack-reply:' is reserved for automatic ack replies")
        correlation_id = _opt_str(arguments, "correlation_id", max_len=121)
        in_reply_to = _opt_str(arguments, "in_reply_to", max_len=121)
        message_type = _opt_str(arguments, "message_type", max_len=32)
        priority = _opt_str(arguments, "priority", max_len=16)
        expires_at = _opt_str(arguments, "expires_at", max_len=64)
        ap, ah = _validate_pointer_args(arguments.get("artifact_path"), arguments.get("artifact_sha256"))
        _assert_opsec(subject, body, handoff_id, directive_id, idempotency_key, correlation_id, in_reply_to, ap)

        _ensure_bus_safe(cfg.bus_dir, recipient)
        artifacts = [{"path": ap, "sha256": ah}] if (ap and ah) else None
        try:
            env = _backend(cfg, sender).enqueue(  # C1: the sender is the bound team
                recipient=recipient, subject=subject.strip(), body=body.strip(),
                handoff_id=handoff_id, status=status, directive_id=directive_id,
                idempotency_key=idempotency_key, artifacts=artifacts,
                to_agent=to_agent, from_agent=from_agent, to_instance=to_instance, from_instance=sender_instance,
                in_reply_to=in_reply_to, correlation_id=correlation_id, message_type=message_type,
                priority=priority, expires_at=expires_at,
                encryption=_outbound_encryption(cfg, sender),
            )
        except (OSError, ValueError, RuntimeError) as exc:
            raise ToolError(str(exc)) from None
        tkey = _coord_threads.resolve_thread_key(env)
        if tkey:
            try:
                _coord_threads.register_thread_session(
                    cfg.bus_dir, team=sender, thread_key=tkey,
                    conversation_id=_resolve_session_conversation_id(cfg, sender) or _resolve_sender_instance(cfg, sender),
                    to_agent=from_agent, initial_msg_id=str(env["id"]),
                )
            except (OSError, ValueError) as exc:
                _log_server_error(cfg.bus_dir, f"thread registration skipped for {sender}/{tkey}: {exc}")
        return {
            "enqueued": True,
            "id": str(env["id"]),
            "from": sender,
            "to": recipient,
            **({"to_agent": to_agent} if to_agent else {}),
            **({"from_agent": from_agent} if from_agent else {}),
            **({"to_instance": to_instance} if to_instance else {}),
            "from_instance": sender_instance,
            "status": status,
            "handoff_id": handoff_id,
            **({k: env[k] for k in ("correlation_id", "in_reply_to", "message_type", "priority", "expires_at") if env.get(k)}),
            **({"artifact_path": ap, "artifact_sha256": ah, "artifacts": env.get("artifacts", [])} if ap else {}),
            "idempotency_key": idempotency_key,
        }

    if name == "coord_claim":
        team = _resolve_team(arguments, cfg, root, "team")
        raw_agent = arguments.get("agent")
        agent_filter = _validate_slug(raw_agent, "agent") if raw_agent is not None else cfg.pinned_agent
        lease_seconds = arguments.get("lease_seconds", 300)
        if not isinstance(lease_seconds, int) or isinstance(lease_seconds, bool):
            raise ToolError("lease_seconds must be an integer")
        if not (MIN_LEASE_SECONDS <= lease_seconds <= MAX_LEASE_SECONDS):
            raise ToolError(f"lease_seconds must be between {MIN_LEASE_SECONDS} and {MAX_LEASE_SECONDS}")
        corr_filter = _opt_str(arguments, "correlation_id", max_len=121)
        handoff_filter = _opt_str(arguments, "handoff_id", max_len=MAX_META_STR_CHARS)
        excl_acks = _opt_bool(arguments, "exclude_ack_replies", False)
        excl_dirs = cfg.exclude_directives or _opt_bool(arguments, "exclude_directives", False)
        steal_unowned = _opt_bool(arguments, "steal_unowned", False)
        _ensure_bus_safe(cfg.bus_dir, team)
        try:
            claimed = _coord_lifecycle.claim_filtered_message(
                cfg.bus_dir, team=team, lease_seconds=lease_seconds, agent=agent_filter,
                claimed_by_agent=agent_filter or _coord_identity.DEFAULT_AGENT_ROLE,
                instance_id=cfg.instance_id,
                caller_conversation_id=_resolve_session_conversation_id(cfg, team) or _resolve_sender_instance(cfg, team),
                correlation_id=corr_filter, handoff_id=handoff_filter,
                exclude_ack_replies=excl_acks, exclude_directives=excl_dirs, steal_unowned=steal_unowned,
            )
        except (OSError, ValueError) as exc:
            raise ToolError(str(exc)) from None
        active_agent = agent_filter or _coord_identity.DEFAULT_AGENT_ROLE
        if claimed is None:
            return {"claimed": False, "team": team, "agent": active_agent, "instance_id": cfg.instance_id, "message": None}
        if cfg.multi_team and not cfg.allow_multi_team_decrypt and cfg.encryption_mode != "off" and isinstance(claimed.get("encryption"), dict):
            claimed = {
                **claimed,
                "c4_notice": _coord_crypto.C4_DECRYPTED_NOTICE,
                "authority_tier": "tier-6-inert",
                "decryption_refused": True,
                "decryption_refused_reason": "multi-team server without --allow-multi-team-decrypt",
            }
        else:
            try:
                claimed = _coord_crypto.decrypt_claimed_if_needed(
                    claimed, team=team, mode=cfg.encryption_mode, pinned_team=cfg.pinned_team,
                )
            except (OSError, ValueError, RuntimeError) as exc:
                raise ToolError(str(exc)) from None
        auth = _verify_authority(claimed, _root_for_team(root, cfg, team), team=team, encryption_mode=cfg.encryption_mode)
        return {
            "claimed": True, "team": team, "agent": active_agent, "instance_id": cfg.instance_id,
            "message": _sanitize_envelope_for_client(claimed, auth),
        }

    if name == "coord_renew_lease":
        team = _resolve_team(arguments, cfg, root, "team")
        msg_id = _validate_msg_id(arguments.get("msg_id"))
        extend_seconds = arguments.get("extend_seconds", 300)
        force = _opt_bool(arguments, "force", False)
        _ensure_bus_safe(cfg.bus_dir, team)
        try:
            return _backend(cfg, team).renew(
                msg_id=msg_id, extend_seconds=extend_seconds,
                agent=cfg.pinned_agent or _coord_identity.DEFAULT_AGENT_ROLE, instance_id=cfg.instance_id, force=force,
            )
        except (FileNotFoundError, OSError, ValueError) as exc:
            raise ToolError(str(exc)) from None

    if name == "coord_nack":
        team = _resolve_team(arguments, cfg, root, "team")
        msg_id = _validate_msg_id(arguments.get("msg_id"))
        reason = _opt_str(arguments, "reason", max_len=_coord_bus.MAX_NACK_REASON_CHARS)
        retry_after_seconds = arguments.get("retry_after_seconds", 0)
        permanent = _opt_bool(arguments, "permanent", False)
        force = _opt_bool(arguments, "force", False)
        _ensure_bus_safe(cfg.bus_dir, team)
        try:
            return _backend(cfg, team).nack(
                msg_id=msg_id, reason=reason, retry_after_seconds=retry_after_seconds, permanent=permanent,
                agent=cfg.pinned_agent or _coord_identity.DEFAULT_AGENT_ROLE, instance_id=cfg.instance_id, force=force,
                encryption=_outbound_encryption(cfg, team),
            )
        except (FileNotFoundError, OSError, ValueError) as exc:
            raise ToolError(str(exc)) from None

    if name == "coord_ack":
        team = _resolve_team(arguments, cfg, root, "team")
        msg_id = _validate_msg_id(arguments.get("msg_id"))
        outcome = _validate_status(arguments.get("outcome", "closed"))
        write_receipt = _opt_bool(arguments, "write_receipt", False)
        team_root = _root_for_team(root, cfg, team)
        if write_receipt and team_root is None:
            raise ToolError("write_receipt requires a matching workspace --root for this team")

        _ensure_bus_safe(cfg.bus_dir, team)
        backend = _backend(cfg, team)
        try:
            payload = backend.get(msg_id, "cur")
        except ValueError:
            raise ToolError(f"refusing symlinked claimed message {msg_id!r}") from None
        if payload is None:
            raise ToolError(f"claimed message {msg_id!r} not found in cur/")
        notify_sender: bool | None = _opt_bool(arguments, "notify_sender") if "notify_sender" in arguments else None
        reply_body = _opt_str(arguments, "reply_body", max_len=MAX_BODY_CHARS)
        ap, ah = _validate_pointer_args(arguments.get("artifact_path"), arguments.get("artifact_sha256"))
        _assert_opsec(reply_body, ap)
        reply_artifacts = [{"path": ap, "sha256": ah}] if (ap and ah) else None
        reply_refused = ""
        reply_to, _skip = _coord_bus._plan_ack_reply(payload, team=team, outcome=outcome, notify_sender=notify_sender)
        if reply_to:
            if cfg.allowed_teams is not None and reply_to not in cfg.allowed_teams:
                # The allowlist bounds every Maildir this server writes to, replies included.
                notify_sender, reply_refused = False, "sender is outside --allowed-teams"
            else:
                try:
                    _ensure_bus_safe(cfg.bus_dir, reply_to)
                except (OSError, ValueError, ToolError) as exc:  # an unusable mailbox must not block the ack
                    notify_sender, reply_refused = False, _coord_bus.ack_reply_failure(exc)
        receipt_dir: Path | None = None
        if write_receipt and team_root is not None:
            receipt_dir = _check_no_symlinks_under(team_root, ("references", "cross-orchestrator-requests"))
            _inside(team_root, receipt_dir)
            _assert_opsec(str(payload.get("subject") or ""), str(payload.get("body") or ""))

        try:
            res = backend.ack(
                msg_id=msg_id, receipt_dir=receipt_dir, outcome=outcome,
                notify_sender=notify_sender, reply_body=reply_body, reply_artifacts=reply_artifacts,
                encryption=_outbound_encryption(cfg, team),
                agent=cfg.pinned_agent or _coord_identity.DEFAULT_AGENT_ROLE, instance_id=cfg.instance_id,
                force=_opt_bool(arguments, "force", False),
            )
        except (OSError, ValueError) as exc:
            raise ToolError(str(exc)) from None
        reply = dict(res.get("reply") or {})
        if reply_refused:
            reply["reason"] = reply_refused
        if outcome in ("closed", "resolved-pending-merge"):
            tkey = _coord_threads.resolve_thread_key(payload)
            if tkey:
                _coord_threads.retire_thread_session(cfg.bus_dir, team=team, thread_key=tkey, outcome=outcome)
        return {
            "id": res["id"],
            "status": res["status"],
            "receipt_written": res.get("receipt_path") is not None,
            "reply": reply,
            "notified_sender": res.get("notified_sender"),
            "reply_msg_id": res.get("reply_msg_id"),
        }

    if name == "coord_ack_replies":
        team = _resolve_team(arguments, cfg, root, "team")
        up_to_ts = _opt_str(arguments, "up_to_ts", max_len=64)
        corr_filter = _opt_str(arguments, "correlation_id", max_len=121)
        notify_sender = _opt_bool(arguments, "notify_sender", False)
        include_substantive = _opt_bool(arguments, "include_substantive", True)
        _ensure_bus_safe(cfg.bus_dir, team)
        try:
            return _coord_lifecycle.archive_ack_replies(
                cfg.bus_dir, team=team, up_to_ts=up_to_ts, correlation_id=corr_filter,
                notify_sender=notify_sender, include_substantive=include_substantive,
            )
        except (OSError, ValueError) as exc:
            raise ToolError(str(exc)) from None

    if name == "coord_reclaim":
        team = _resolve_team(arguments, cfg, root, "team")
        max_attempts = arguments.get("max_attempts", 3)
        if not isinstance(max_attempts, int) or isinstance(max_attempts, bool) or not (1 <= max_attempts <= 10):
            raise ToolError("max_attempts must be an integer from 1 to 10")
        _ensure_bus_safe(cfg.bus_dir, team)
        try:
            return _backend(cfg, team).reclaim(
                max_attempts=max_attempts,
                encryption=_outbound_encryption(cfg, team),
            )
        except (OSError, ValueError) as exc:
            raise ToolError(str(exc)) from None

    if name == "coord_wait":
        team = _resolve_team(arguments, cfg, root, "team")
        corr_filter = _opt_str(arguments, "correlation_id", max_len=121)
        if corr_filter:
            _validate_msg_id(corr_filter)
        timeout_s = arguments.get("timeout_seconds", 30.0)
        poll_s = arguments.get("poll_interval", 0.25)
        if isinstance(timeout_s, bool) or not isinstance(timeout_s, (int, float)) or not (0.1 <= timeout_s <= MAX_WAIT_SECONDS):
            raise ToolError(f"timeout_seconds must be a number in [0.1, {MAX_WAIT_SECONDS}]")
        if isinstance(poll_s, bool) or not isinstance(poll_s, (int, float)) or not (MIN_POLL_INTERVAL <= poll_s <= MAX_POLL_INTERVAL):
            raise ToolError(f"poll_interval must be a number in [{MIN_POLL_INTERVAL}, {MAX_POLL_INTERVAL}]")
        _ensure_bus_safe(cfg.bus_dir, team, read_only=cfg.read_only)
        if corr_filter and not cfg.read_only:
            _coord_threads.touch_thread_heartbeat(
                cfg.bus_dir, team=team, thread_key=corr_filter,
                conversation_id=_resolve_session_conversation_id(cfg, team) or _resolve_sender_instance(cfg, team),
            )
        deadline = time.monotonic() + float(timeout_s)
        while True:
            matching = _backend(cfg, team).eligible_paths(
                correlation_id=corr_filter, read_envelope=_read_envelope, error_types=(ToolError, OSError, ValueError)
            )
            if matching:
                return {
                    "changed": True,
                    "team": team,
                    "count": len(matching),
                    "oldest_id": matching[0][0].stem,
                    **({"correlation_id": corr_filter} if corr_filter else {}),
                    "content_authority": "tier-6-inert",
                }
            if time.monotonic() >= deadline:
                return {
                    "changed": False,
                    "timeout": True,
                    "team": team,
                    **({"correlation_id": corr_filter} if corr_filter else {}),
                }
            time.sleep(min(float(poll_s), max(0.01, deadline - time.monotonic())))

    if name == "coord_verify_authority":
        team = _resolve_team(arguments, cfg, root, "team")
        msg_id = _validate_msg_id(arguments.get("msg_id"))
        bucket = arguments.get("bucket", "cur")
        if bucket not in ("new", "cur", "done"):
            raise ToolError("bucket must be one of: new, cur, done")
        _ensure_bus_safe(cfg.bus_dir, team, read_only=cfg.read_only)
        try:
            env = _backend(cfg, team).get(msg_id, bucket)
        except ValueError:
            env = None
        if env is None:
            raise ToolError(f"message {msg_id!r} not found in {bucket}/")
        return _verify_authority(env, _root_for_team(root, cfg, team), team=team, encryption_mode=cfg.encryption_mode)

    if name == "coord_read_pointer":
        return _read_peer_pointer(
            arguments.get("artifact_path"),
            arguments.get("expected_sha256"),
            cfg,
            root=root,
            from_team=arguments.get("from_team"),
            msg_id=arguments.get("msg_id"),
            team=arguments.get("team"),
        )

    if name == "coord_thread_status":
        team = _resolve_team(arguments, cfg, root, "team")
        corr_filter = _opt_str(arguments, "correlation_id", max_len=121)
        msg_filter = _opt_str(arguments, "msg_id", max_len=121)
        if not corr_filter and not msg_filter:
            raise ToolError("coord_thread_status requires at least one of correlation_id or msg_id")
        if corr_filter:
            _validate_msg_id(corr_filter)
        if msg_filter:
            _validate_msg_id(msg_filter)
        _ensure_bus_safe(cfg.bus_dir, team, read_only=True)
        return _build_thread_status(
            cfg.bus_dir,
            _backend(cfg, team),
            team=team,
            corr_filter=corr_filter,
            msg_filter=msg_filter,
            read_envelope=_read_envelope,
        )

    if name == "coord_list_sessions":
        req_team = _opt_str(arguments, "team", max_len=121)
        return _list_sessions_impl(
            cfg.bus_dir,
            requested_team=req_team,
            team_roots=cfg.team_roots or None,
        )

    raise ToolError(f"unknown tool {name!r}")


def _config_from_env(*, force_read_only: bool = False) -> CoordServerConfig:
    bus_env = os.environ.get("AGENTTEAMS_COORD_BUS_DIR")
    team_env = os.environ.get("AGENTTEAMS_COORD_TEAM")
    allowed_env = os.environ.get("AGENTTEAMS_COORD_ALLOWED_TEAMS")
    roots_env = os.environ.get("AGENTTEAMS_COORD_TEAM_ROOTS_FILE")
    peer_base_env = os.environ.get("AGENTTEAMS_COORD_PEER_BASE_DIR")
    return CoordServerConfig(
        bus_dir=Path(bus_env).expanduser() if bus_env else None,
        pinned_team=team_env if team_env else None,
        pinned_agent=os.environ.get("AGENTTEAMS_AGENT_ID") or None,
        multi_team=os.environ.get("AGENTTEAMS_COORD_MULTI_TEAM") == "1",
        allowed_teams=_parse_allowed_teams(allowed_env),
        team_roots=_load_team_roots(Path(roots_env)) if roots_env else None,
        read_only=force_read_only or os.environ.get("AGENTTEAMS_COORD_READ_ONLY") == "1",
        exclusive_profile=_coord_backend.is_exclusive_profile(),
        allow_peer_pointers=os.environ.get("AGENTTEAMS_COORD_ALLOW_POINTERS", "0") == "1",
        peer_base_dir=Path(peer_base_env).expanduser() if peer_base_env else None,
        encryption_mode=os.environ.get(_coord_crypto.ENCRYPTION_MODE_ENV),
        allow_multi_team_decrypt=os.environ.get(_coord_crypto.ALLOW_MULTI_TEAM_DECRYPT_ENV) == "1",
        allow_unsigned_insecure=os.environ.get("AGENTTEAMS_COORD_ALLOW_UNSIGNED_INSECURE") == "1",
        exclude_directives=os.environ.get("AGENTTEAMS_COORD_EXCLUDE_DIRECTIVES") == "1",
    )


def call(name: str, arguments: dict[str, Any], root: Path) -> Any:
    """Entry point for ``agentteams --serve-mcp coord``."""
    cfg = _config_from_env(force_read_only=False)
    return dispatch_tool(name, arguments, Path(root) if root is not None else None, cfg)


def call_read_only(name: str, arguments: dict[str, Any], root: Path) -> Any:
    """Entry point for ``agentteams --serve-mcp coord-read`` (write tools always refused)."""
    cfg = _config_from_env(force_read_only=True)
    return dispatch_tool(name, arguments, Path(root) if root is not None else None, cfg)


def serve_stdio(
    cfg: CoordServerConfig,
    *,
    root: Path | None = None,
    stdin: TextIO | None = None,
    stdout: TextIO | None = None,
) -> int:
    """Serve ``agentteams-coord`` (or ``agentteams-coord-read``) over JSON-RPC 2.0 stdio."""
    server_name = READ_ONLY_SERVER_NAME if cfg.read_only else SERVER_NAME
    tools = _tool_defs(read_only=cfg.read_only, allow_peer_pointers=cfg.allow_peer_pointers)
    effective_root = root if root is not None else Path.cwd()

    def _sync_runtime(*, force: bool = False) -> None:
        _coord_lifecycle.sync_mcp_runtime(
            cfg,
            effective_root,
            force=force,
            infer_team_fn=_infer_team_from_root,
            resolve_conv_fn=_resolve_session_conversation_id,
            log_err_fn=_log_server_error,
        )
    def _handler(tool_name: str, args: dict[str, Any], _root: Path) -> Any:
        _sync_runtime()
        return dispatch_tool(tool_name, args, root, cfg)
    _sync_runtime(force=True)
    return serve(server_name, tools, _handler, effective_root, stdin=stdin, stdout=stdout)


def run_mcp_server(root: Path, *, read_only: bool = False) -> int:
    """Launch from ``agentteams --serve-mcp coord`` or ``coord-read`` honoring ``AGENTTEAMS_COORD_*`` env vars."""
    try:
        cfg = _config_from_env(force_read_only=read_only)
    except ToolError as exc:
        _log_server_error(None, f"configuration error: {exc}")
        print(f"[{SERVER_NAME}] configuration error: {exc}", file=sys.stderr)
        return 2
    effective_root = None if cfg.multi_team else root
    return serve_stdio(cfg, root=effective_root)


def main(argv: list[str] | None = None) -> int:
    """Direct CLI entrypoint (``python -m agentteams.mcp_servers.coord``)."""
    ap = argparse.ArgumentParser(
        prog="python -m agentteams.mcp_servers.coord",
        description="First-party MCP stdio server for agentteams Maildir cross-repo coordination.",
    )
    ap.add_argument("--bus-dir", type=Path, default=None, help="Neutral Maildir bus dir (default ~/.agentteams/bus)")
    ap.add_argument("--root", type=Path, default=None, help="Workspace root (for brief.json team_id, receipts, directives)")
    mode_grp = ap.add_mutually_exclusive_group()
    mode_grp.add_argument("--team", default=None, help="Pin sender & consumer team_id (recommended anti-spoofing mode)")
    mode_grp.add_argument("--multi-team", action="store_true", help="Allow multi-team calls (for global Antigravity mcp_config.json)")
    ap.add_argument("--agent", default=None, help="Pin default agent role slug (or AGENTTEAMS_AGENT_ID env)")
    ap.add_argument("--allowed-teams", default=None, help="Optional comma-separated allowlist of team slugs in --multi-team mode")
    ap.add_argument("--team-roots-file", type=Path, default=None, help="Path to 0o600 teams.json mapping team_id -> canonical workspace root")
    ap.add_argument("--read-only", action="store_true", help="Expose only read-only inbox/wait/verify/pointer tools")
    ap.add_argument("--allow-peer-pointers", action="store_true", help="Enable SHA-256-pinned coord_read_pointer tool")
    ap.add_argument("--peer-base-dir", type=Path, default=None, help="Allowed base dir for peer pointers (default ~/githubrepositories)")
    ap.add_argument("--home-dir", type=Path, default=None, help="Home dir for '~/' pointer expansion (default Path.home())")
    ap.add_argument("--encryption-mode", default=None, help="Encryption mode (off|optional|required; default AGENTTEAMS_COORD_ENCRYPTION, or optional when sender ML-DSA-87 key exists)")
    ap.add_argument("--allow-multi-team-decrypt", action="store_true", help="Allow decryption on a --multi-team server under optional/required encryption modes")
    ap.add_argument("--allow-unsigned-insecure", action="store_true", help="Debug flag: allow unsigned outbound envelopes even when sender ML-DSA-87 key exists")
    ap.add_argument("--exclude-directives", action="store_true", help="Server-enforced exclusion of directive-bearing messages from coord_claim")
    args = ap.parse_args(argv)

    try:
        allowed = _parse_allowed_teams(args.allowed_teams)
        team_roots = _load_team_roots(args.team_roots_file)
        cfg = CoordServerConfig(
            bus_dir=args.bus_dir, pinned_team=args.team, pinned_agent=args.agent, multi_team=args.multi_team,
            allowed_teams=allowed, team_roots=team_roots, read_only=args.read_only,
            allow_peer_pointers=args.allow_peer_pointers, peer_base_dir=args.peer_base_dir,
            home_dir=args.home_dir, encryption_mode=args.encryption_mode,
            allow_multi_team_decrypt=args.allow_multi_team_decrypt,
            allow_unsigned_insecure=args.allow_unsigned_insecure,
            exclude_directives=args.exclude_directives,
        )
    except ToolError as exc:
        _log_server_error(args.bus_dir, f"configuration error: {exc}")
        print(f"[{SERVER_NAME}] configuration error: {exc}", file=sys.stderr)
        return 2
    effective_root = args.root if args.root is not None else (None if args.multi_team else Path.cwd())
    return serve_stdio(cfg, root=effective_root)


if __name__ == "__main__":
    raise SystemExit(main())
