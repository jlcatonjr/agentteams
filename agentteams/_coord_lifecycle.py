"""_coord_lifecycle.py — Non-lossy ack-reply lifecycle, thread-affine claim filters, and single-waiter locks (v1.7.14 G1/G5)."""

from __future__ import annotations

import contextlib
import datetime as _dt
import hashlib
import logging
import os
import re
from pathlib import Path
from typing import Any, Iterator

try:
    import fcntl as _fcntl
except ImportError:  # Windows fallback
    _fcntl = None  # type: ignore[assignment]

_LOG = logging.getLogger(__name__)

ACK_REPLY_TTL_ENV = "AGENTTEAMS_COORD_ACK_REPLY_TTL_HOURS"
MIN_ACK_REPLY_TTL_HOURS = 24.0
DEFAULT_ACK_REPLY_TTL_HOURS = 24.0
WAIT_LOCK_DIRNAME = ".wait-locks"

_DEFAULT_CLOSED_ACK_BODY_RE = re.compile(
    r"^Task [A-Za-z0-9._-]+ acknowledged with outcome=closed by [a-z0-9._-]+\.$"
)
_WAIT_AGENT_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,60}$")


def is_non_directive_ack_reply_envelope(envelope: dict[str, Any]) -> bool:
    """Return True for a completion reply envelope without a directive."""
    return envelope.get("is_ack_reply") is True and not str(envelope.get("directive_id") or "").strip()


def is_boilerplate_closed_ack_reply(envelope: dict[str, Any]) -> bool:
    """Return True iff *envelope* is an empty/default-template ``closed`` ack reply with no artifacts."""
    if not is_non_directive_ack_reply_envelope(envelope):
        return False
    if str(envelope.get("status") or "").strip() != "closed":
        return False
    artifacts = envelope.get("artifacts")
    if isinstance(artifacts, list) and len(artifacts) > 0:
        return False
    if artifacts not in (None, []):
        return False
    # Never classify an un-decrypted encrypted envelope as boilerplate.
    if isinstance(envelope.get("encryption"), dict) and "ciphertext_sha256" not in envelope:
        return False
    body = str(envelope.get("body") or "").strip()
    return bool(_DEFAULT_CLOSED_ACK_BODY_RE.fullmatch(body))


def resolve_ack_reply_ttl_hours(ttl_hours: float | None = None) -> float:
    """Return effective ``closed`` ack-reply TTL in hours (enforced ``>= 24h``)."""
    raw = ttl_hours
    if raw is None:
        env_val = (os.environ.get(ACK_REPLY_TTL_ENV) or "").strip()
        if env_val:
            try:
                raw = float(env_val)
            except ValueError:
                raw = DEFAULT_ACK_REPLY_TTL_HOURS
        else:
            raw = DEFAULT_ACK_REPLY_TTL_HOURS
    return max(MIN_ACK_REPLY_TTL_HOURS, float(raw))


def is_ack_reply_past_ttl(
    envelope: dict[str, Any],
    *,
    now: _dt.datetime,
    ttl_hours: float | None = None,
) -> bool:
    """Return True when a ``closed`` non-directive ack reply has aged past TTL (``>= 24h``)."""
    from agentteams import _coord_bus

    if not is_non_directive_ack_reply_envelope(envelope):
        return False
    if str(envelope.get("status") or "").strip() != "closed":
        return False
    ts_raw = str(envelope.get("ts") or "").strip()
    if not ts_raw:
        return False
    try:
        ts_dt = _coord_bus._parse_utc_iso(ts_raw, "ts")
    except ValueError:
        return False
    eff_ttl = resolve_ack_reply_ttl_hours(ttl_hours)
    return (now - ts_dt).total_seconds() >= eff_ttl * 3600.0


def _move_new_to_done(bus_dir: Path, team: str, msg_path: Path) -> bool:
    """Atomically archive a non-symlink ``new/`` envelope to ``done/`` without sending any reply."""
    from agentteams import _coord_bus

    dirs = _coord_bus._ensure_maildir(bus_dir / team)
    if msg_path.is_symlink() or msg_path.parent.resolve() != dirs["new"].resolve():
        return False
    done_path = dirs["done"] / msg_path.name
    try:
        os.replace(msg_path, done_path)
    except FileNotFoundError:
        return False
    _coord_bus._fsync_dir(dirs["new"])
    _coord_bus._fsync_dir(dirs["done"])
    return True


def archive_ack_replies(
    bus_dir: Path,
    *,
    team: str,
    up_to_ts: str = "",
    correlation_id: str = "",
    notify_sender: bool = False,
    include_substantive: bool = True,
) -> dict[str, Any]:
    """Batch-archive ``is_ack_reply=True, status=='closed'`` envelopes from ``new/`` to ``done/``.

    Never triggers cascading ack-of-ack replies (``notify_sender`` is always suppressed on ack replies)
    and never archives ``blocked``, ``resolved-pending-merge``, ``in-progress``, or directive-bearing items.
    """
    from agentteams import _coord_backend, _coord_bus, _coord_notify, coord

    clean_team = coord._validate_slug(team, "team")
    clean_corr = correlation_id.strip()
    cutoff_dt: _dt.datetime | None = None
    if up_to_ts.strip():
        cutoff_dt = _coord_bus._parse_utc_iso(up_to_ts.strip(), "up_to_ts")

    backend = _coord_backend.MaildirBackend(bus_dir, clean_team)
    archived_ids: list[str] = []
    skipped_ids: list[str] = []
    for msg_path, env in backend.read_bucket("new"):
        if not is_non_directive_ack_reply_envelope(env):
            continue
        if str(env.get("status") or "").strip() != "closed":
            continue
        if clean_corr:
            ids = (str(env.get("correlation_id") or "").strip(), str(env.get("handoff_id") or "").strip())
            if clean_corr not in ids:
                continue
        if cutoff_dt is not None:
            ts_raw = str(env.get("ts") or "").strip()
            if not ts_raw:
                continue
            try:
                if _coord_bus._parse_utc_iso(ts_raw, "ts") > cutoff_dt:
                    continue
            except ValueError as exc:
                _LOG.debug("skipping ack reply %s with invalid ts %r: %s", msg_path.name, ts_raw, exc)
                continue
        if not include_substantive and not is_boilerplate_closed_ack_reply(env):
            skipped_ids.append(str(env.get("id") or msg_path.stem))
            continue
        if _move_new_to_done(bus_dir, clean_team, msg_path):
            archived_ids.append(str(env.get("id") or msg_path.stem))

    if archived_ids:
        _coord_notify.refresh_quietly(bus_dir, (clean_team,))

    return {
        "team": clean_team,
        "archived_count": len(archived_ids),
        "archived_ids": archived_ids,
        "skipped_ids": skipped_ids,
        "notified": False,
        "notify_sender_suppressed": bool(notify_sender),
    }


def _decrypt_for_ack_inspection(
    envelope: dict[str, Any],
    *,
    team: str,
    keyring_dir: Path | str | None,
) -> dict[str, Any] | None:
    """Decrypt an encrypted ack-reply envelope read-only for boilerplate inspection; None on failure."""
    from agentteams import _coord_bus, _coord_crypto

    if not isinstance(envelope.get("encryption"), dict):
        return envelope
    try:
        eff_kdir = _coord_crypto.resolve_keyring_dir(
            str(keyring_dir) if keyring_dir is not None else os.environ.get(_coord_crypto.KEYRING_DIR_ENV)
        )
        return _coord_bus.decrypt_envelope(
            envelope,
            keyring_dir=eff_kdir,
            team=team,
            mode="optional",
            pinned_team=team,
        )
    except (OSError, ValueError, RuntimeError) as exc:
        _LOG.debug("ack-reply decrypt skipped for %s/%s: %s", team, envelope.get("id"), exc)
        return None


def sweep_closed_ack_replies(
    bus_dir: Path,
    *,
    team: str,
    workspace_root: Path,
    team_roots: dict[str, Path],
    keyring_dir: Path | str | None = None,
    ttl_hours: float | None = None,
    now: _dt.datetime | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Archive Gate-1-verified boilerplate ``closed`` receipts and past-TTL ``closed`` ack replies.

    Invariant I1: Unauthenticated local writers can never forge ``closed`` receipts or mask
    ``blocked`` signals — boilerplate receipts are auto-archived ONLY after Gate-1 ``ML-DSA-87``
    verification passes against registered sender keys.
    """
    from agentteams import _coord_backend, _coord_notify, _coord_router, coord

    clean_team = coord._validate_slug(team, "team")
    ref_now = now if now is not None else _dt.datetime.now(_dt.timezone.utc)
    backend = _coord_backend.MaildirBackend(bus_dir, clean_team)
    archived_boilerplate: list[str] = []
    archived_ttl: list[str] = []

    for msg_path, env in backend.read_bucket("new"):
        if not is_non_directive_ack_reply_envelope(env):
            continue
        if str(env.get("status") or "").strip() != "closed":
            continue
        msg_id = str(env.get("id") or msg_path.stem)

        # Past-TTL closed ack replies age out to done/ regardless of boilerplate shape.
        if is_ack_reply_past_ttl(env, now=ref_now, ttl_hours=ttl_hours):
            if dry_run or _move_new_to_done(bus_dir, clean_team, msg_path):
                archived_ttl.append(msg_id)
            continue

        # Invariant I1: boilerplate auto-archive requires Gate-1 ML-DSA-87 signature verification.
        g1 = _coord_router.verify_gate1_crypto_auth(
            env,
            team_roots=team_roots,
            workspace_root=workspace_root,
            keyring_dir=keyring_dir,
            reading_team=clean_team,
        )
        if not g1.get("authorized"):
            continue
        inspected = _decrypt_for_ack_inspection(env, team=clean_team, keyring_dir=keyring_dir)
        if inspected is None or not is_boilerplate_closed_ack_reply(inspected):
            continue
        if dry_run or _move_new_to_done(bus_dir, clean_team, msg_path):
            archived_boilerplate.append(msg_id)

    if not dry_run and (archived_boilerplate or archived_ttl):
        _coord_notify.refresh_quietly(bus_dir, (clean_team,))

    return {
        "team": clean_team,
        "archived_boilerplate": archived_boilerplate,
        "archived_ttl": archived_ttl,
    }


def claim_filtered_message(
    bus_dir: Path,
    *,
    team: str,
    lease_seconds: int = 300,
    agent: str | None = None,
    claimed_by_agent: str = "",
    instance_id: str = "",
    caller_conversation_id: str = "",
    correlation_id: str = "",
    handoff_id: str = "",
    exclude_ack_replies: bool = False,
    exclude_directives: bool = False,
    steal_unowned: bool = False,
    now: _dt.datetime | None = None,
) -> dict[str, Any] | None:
    """Claim the highest-priority eligible message matching filters and ``_coord_threads`` owner affinity."""
    from agentteams import _coord_backend, _coord_threads

    backend = _coord_backend.get_backend(bus_dir, team)
    clean_corr = correlation_id.strip()
    clean_handoff = handoff_id.strip()
    caller_conv = caller_conversation_id.strip()

    candidates = backend.eligible_paths(correlation_id=clean_corr, agent=agent, now=now)
    for cand_path, env in candidates:
        if clean_handoff and str(env.get("handoff_id") or "").strip() != clean_handoff:
            continue
        if exclude_ack_replies and is_non_directive_ack_reply_envelope(env):
            continue
        if exclude_directives and str(env.get("directive_id") or "").strip():
            continue

        # G5: Unfiltered claim skips threads actively heartbeated (< TTL) by another conversation_id.
        if not clean_corr and not clean_handoff:
            tkey = _coord_threads.resolve_thread_key(env)
            if tkey:
                active = _coord_threads.get_active_thread(bus_dir, team=team, thread_key=tkey)
                if active is not None:
                    owner_conv = str(active.get("conversation_id") or "").strip()
                    if owner_conv:
                        if not caller_conv or owner_conv != caller_conv:
                            continue
                    elif not steal_unowned:
                        continue

        claimed = backend.claim_specific(
            cand_path,
            lease_seconds=lease_seconds,
            claimed_by_agent=claimed_by_agent or (agent or ""),
            instance_id=instance_id,
        )
        if claimed is not None:
            return claimed
    return None


@contextlib.contextmanager
def acquire_single_waiter_lock(
    bus_dir: Path | None,
    *,
    team: str | None,
    agent: str = "",
    correlation_id: str = "",
) -> Iterator[tuple[bool, int | None]]:
    """Acquire a non-blocking ``0o600`` ``O_NOFOLLOW`` single-waiter flock inside ``0700`` *bus_dir*.

    Yields ``(True, None)`` when acquired (or when *bus_dir* / *team* is unset),
    or ``(False, holder_pid)`` when another live waiter holds the lock for ``(team, agent, correlation_id)``.
    """
    if bus_dir is None or not (team and team.strip()) or _fcntl is None:
        yield True, None
        return

    from agentteams import coord

    clean_team = coord._validate_slug(team, "team")
    clean_agent = agent.strip().lower()
    if clean_agent and not _WAIT_AGENT_RE.fullmatch(clean_agent):
        raise ValueError(f"Invalid agent slug {agent!r}")
    clean_corr = correlation_id.strip()

    bus_abs = Path(os.path.abspath(str(bus_dir)))
    if bus_abs.is_symlink():
        raise ValueError(f"refusing symlinked bus_dir: {bus_abs}")
    bus_abs.mkdir(mode=0o700, parents=True, exist_ok=True)
    if os.name == "posix":
        os.chmod(bus_abs, 0o700)

    lock_dir = bus_abs / WAIT_LOCK_DIRNAME
    if lock_dir.is_symlink():
        raise ValueError(f"refusing symlinked wait-locks dir: {lock_dir}")
    lock_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    if os.name == "posix":
        os.chmod(lock_dir, 0o700)

    key_digest = hashlib.sha256(f"{clean_team}\0{clean_agent}\0{clean_corr}".encode("utf-8")).hexdigest()[:16]
    lock_path = lock_dir / f"{clean_team}-{key_digest}.lock"
    if lock_path.is_symlink():
        raise ValueError(f"refusing symlinked wait lockfile: {lock_path}")

    flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(str(lock_path), flags, 0o600)
    if os.name == "posix":
        os.fchmod(fd, 0o600)
    acquired = False
    try:
        try:
            _fcntl.flock(fd, _fcntl.LOCK_EX | _fcntl.LOCK_NB)
            acquired = True
        except BlockingIOError:
            holder_pid: int | None = None
            try:
                os.lseek(fd, 0, os.SEEK_SET)
                raw = os.read(fd, 64).decode("utf-8", errors="ignore").strip()
                if raw.isdigit():
                    holder_pid = int(raw)
            except OSError as exc:
                _LOG.debug("could not read waiter lock PID: %s", exc)
            yield False, holder_pid
            return

        os.ftruncate(fd, 0)
        os.lseek(fd, 0, os.SEEK_SET)
        os.write(fd, f"{os.getpid()}\n".encode("ascii"))
        yield True, None
    finally:
        if acquired:
            with contextlib.suppress(OSError):
                _fcntl.flock(fd, _fcntl.LOCK_UN)
        os.close(fd)


def mark_handoff_pointer_deferred(
    bus_dir: Path,
    *,
    team: str,
    msg_id: str,
    reason: str,
    now: float | None = None,
) -> dict[str, Any]:
    """Record persistent per-``msg_id`` ``mode2b-pointer-deferred`` marker so non-directive messages do not spin."""
    import json
    import time
    from agentteams import _coord_receiver
    from agentteams.atomicio import replace_no_follow

    clean_id = msg_id.strip()
    ts = time.time() if now is None else float(now)
    path = _coord_receiver._handoff_attempts_path(bus_dir, team)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    raw_state = _coord_receiver._read_json_nofollow(path) or {}
    state, _ = _coord_receiver._prune_handoff_attempts(raw_state, now=ts)
    prev = state.get(clean_id) if isinstance(state.get(clean_id), dict) else {}
    entry = {
        **prev,
        "mode2b_pointer_deferred": True,
        "pointer_reason": reason.strip()[:200],
        "updated_at": ts,
    }
    state[clean_id] = entry
    replace_no_follow(path, json.dumps(state, indent=2, sort_keys=True) + "\n", mode=0o600)
    return entry


def sync_mcp_runtime(
    cfg: Any,
    effective_root: Path,
    *,
    force: bool,
    infer_team_fn: Any,
    resolve_conv_fn: Any,
    log_err_fn: Any,
) -> None:
    """Refresh ``.agy-runtime.json``, ``active-session.json``, and ``active-sessions.json`` on MCP calls."""
    from agentteams import _coord_identity, _coord_runtime, coord_agy_hook

    bdir = cfg.bus_dir or (Path.home() / ".agentteams" / "bus")
    try:
        fn = _coord_runtime.publish_agy_runtime if force else _coord_runtime.maybe_refresh_agy_runtime
        fn(bdir, source="mcp-coord")
        sync_team = cfg.pinned_team or (None if cfg.multi_team else infer_team_fn(effective_root))
        env_prov, env_sid = _coord_identity.detect_provider_from_env()
        agy_conv = os.environ.get("ANTIGRAVITY_CONVERSATION_ID", "").strip()
        if sync_team and (os.environ.get("ANTIGRAVITY_LS_ADDRESS") or agy_conv):
            coord_agy_hook.register_active_session(bdir, team=sync_team, workspace_root=effective_root)
        if sync_team and os.environ.get("ANTIGRAVITY_PROJECT_ID"):
            _coord_runtime.upsert_verified_team_project(bdir, team=sync_team, workspace_root=effective_root)
        if sync_team and not cfg.read_only:
            verified_conv = agy_conv or (resolve_conv_fn(cfg, sync_team) if not force else "")
            eff_prov = env_prov or ("antigravity" if (os.environ.get("ANTIGRAVITY_LS_ADDRESS") or agy_conv) else "mcp")
            _coord_identity.upsert_active_session(
                bdir,
                team=sync_team,
                provider=eff_prov,
                instance_id=verified_conv or env_sid or cfg.instance_id,
                conversation_id=verified_conv,
                agent=cfg.pinned_agent or _coord_identity.DEFAULT_AGENT_ROLE,
                role=cfg.pinned_agent or _coord_identity.DEFAULT_AGENT_ROLE,
                run_state="idle" if force else "active",
                routable_gui=bool(verified_conv),
            )
    except (OSError, ValueError) as exc:
        log_err_fn(cfg.bus_dir, f"agy runtime publish skipped: {exc}")


__all__ = [
    "ACK_REPLY_TTL_ENV",
    "DEFAULT_ACK_REPLY_TTL_HOURS",
    "MIN_ACK_REPLY_TTL_HOURS",
    "WAIT_LOCK_DIRNAME",
    "acquire_single_waiter_lock",
    "archive_ack_replies",
    "claim_filtered_message",
    "is_ack_reply_past_ttl",
    "is_boilerplate_closed_ack_reply",
    "is_non_directive_ack_reply_envelope",
    "mark_handoff_pointer_deferred",
    "resolve_ack_reply_ttl_hours",
    "sweep_closed_ack_replies",
]
