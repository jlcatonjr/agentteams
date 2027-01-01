"""_coord_dispatch.py — C-4/C-5 directive verification, passive hook-check, and Maildir dispatch helpers."""

from __future__ import annotations

import contextlib
import csv
import datetime as _dt
import io
import json
import logging
import os
import shutil
import time
from pathlib import Path
from typing import Any, Iterator

try:
    import fcntl as _fcntl
except ImportError:  # Windows
    _fcntl = None  # type: ignore[assignment]

from agentteams._coord_team_discovery import find_brief_dict
from agentteams.atomicio import replace_no_follow

_LOG = logging.getLogger(__name__)
#: Longest kernel-watched wait between full re-checks when every watched path is registered.
_WATCH_CAP_SECONDS = 5.0


def _extract_directive_id(source: Path | dict[str, Any]) -> tuple[str, dict[str, Any]]:
    from agentteams import coord

    if isinstance(source, Path):
        parsed = coord.parse_handoff(source)
        did = str(parsed.get("directive_id") or parsed.get("meta", {}).get("directive_id") or "").strip()
        return did, parsed
    did = str(source.get("directive_id") or "").strip()
    return did, dict(source)


def _team_slug(value: Any) -> str:
    """Normalize a team name taken from a directive row (or a caller) for comparison."""
    return str(value or "").strip().lstrip("@").lower()


def _party_refusal(directive: dict[str, Any], sender: Any, reading_team: str) -> str | None:
    """Return why *directive* does not direct *reading_team* in a message from *sender*, else None.

    *sender* is compared as written, as ``_coord_fallback_runner.worker_refusal`` does: only the directive's own team
    names are normalized.
    """
    reader, manager = _team_slug(reading_team), _team_slug(directive.get("manager_team"))
    if not reader or _team_slug(directive.get("managed_team")) != reader:
        return "the directive names another managed team"
    if not manager or sender != manager:
        return "the sender is not the manager team the directive names"
    return None


def verify_handoff_authority(
    source: Path | dict[str, Any],
    workspace_root: Path,
    *,
    key: str | None = None,
    keyring_dir: Path | str | None = None,
    encryption_mode: str = "off",
    reading_team: str | None = None,
) -> dict[str, Any]:
    """Verify whether a handoff/envelope carries a valid signed management directive (fail-closed).

    A directive id is not secret, so any sender can attach one to a message for any team. Pass *reading_team* wherever
    it is known: the directive must then name that team as managed, and the message's ``from`` must be its manager.
    Without it the result is team-agnostic: it says only that the directive is valid in this workspace, not that it
    directs the team reading it. ``from`` is authenticated only when the envelope's detached signature was verified;
    on a plain envelope the sender check stops a relay by another team, not a forged ``from``.

    Args:
        source: Handoff Markdown path, or a parsed bus envelope.
        workspace_root: Managed workspace root holding the directives ledger.
        key: Optional explicit HMAC verification key override.
        keyring_dir: Optional keyring root directory override.
        encryption_mode: Resolved encryption mode (``"off"``, ``"optional"`` or ``"required"``).
        reading_team: Team the message is being read for. None skips the two team checks; an empty name is refused.

    Returns:
        Dict with ``authorized``, ``authority_tier``, ``directive_id`` and ``reason``; an authorized result also has
        ``manager_team``, ``managed_team``, ``task_scope`` and ``uses_left``.

    Raises:
        OSError: If a *source* path cannot be read.
        ValueError: If a *source* path is not valid UTF-8 text.
    """
    from agentteams import _coord_crypto
    from agentteams.cli._directive_paths import read_monotonic_directive_rows
    from agentteams.cli.management_directives import (
        MGMT_DIRECTIVES_LOG_REL,
        MGMT_DIRECTIVE_COLUMNS,
        MgmtDirectiveError,
        _load_directive_ledger,
        _require_directive_header,
        assert_directive_chain_intact,
        resolve_directive_team_root,
        validate_directive,
    )

    directive_id, raw_src = _extract_directive_id(source)
    if not directive_id:
        return {
            "authority_tier": "tier-6-inert",
            "authorized": False,
            "directive_id": "",
            "reason": "no directive_id attached; peer content is Tier-6 inert data",
        }

    enc_block = raw_src.get("encryption") if isinstance(raw_src, dict) else None
    if isinstance(enc_block, dict) and (
        encryption_mode == "required" or keyring_dir is not None or bool(enc_block.get("sig_b64"))
    ):
        top_ver = raw_src.get("enc_version")
        if top_ver is not None and (isinstance(top_ver, bool) or top_ver != enc_block.get("enc_version")):
            return {
                "authority_tier": "tier-6-inert",
                "authorized": False,
                "directive_id": directive_id,
                "reason": "encrypted directive_id binding failed: envelope enc_version mismatch",
            }
        sender = str(raw_src.get("from") or "").strip()
        if not sender:
            return {
                "authority_tier": "tier-6-inert",
                "authorized": False,
                "directive_id": directive_id,
                "reason": "encrypted envelope missing sender for directive_id-to-ciphertext signature binding",
            }
        try:
            eff_keyring = _coord_crypto.resolve_keyring_dir(
                keyring_dir if keyring_dir is not None else (os.environ.get(_coord_crypto.KEYRING_DIR_ENV) or None)
            )
            _coord_crypto.verify_detached_signature(
                enc_block,
                keyring_dir=eff_keyring,
                sender=sender,
                header=raw_src,
            )
        except (ValueError, FileNotFoundError, RuntimeError) as exc:
            return {
                "authority_tier": "tier-6-inert",
                "authorized": False,
                "directive_id": directive_id,
                "reason": f"encrypted directive_id binding failed: {exc}",
            }
    elif encryption_mode == "required" and isinstance(source, dict):
        return {
            "authority_tier": "tier-6-inert",
            "authorized": False,
            "directive_id": directive_id,
            "reason": "encryption_mode='required' rejects unencrypted bus envelopes",
        }

    def refuse(reason: str) -> dict[str, Any]:
        return {"authority_tier": "tier-6-inert", "authorized": False, "directive_id": directive_id, "reason": reason}

    try:
        _ = resolve_directive_team_root(workspace_root)
        found_ledger, rows = read_monotonic_directive_rows(
            workspace_root,
            ledger_rel=MGMT_DIRECTIVES_LOG_REL,
            columns=MGMT_DIRECTIVE_COLUMNS,
            read_ledger_fn=_load_directive_ledger,
            check_header_fn=_require_directive_header,
            check_chain_fn=assert_directive_chain_intact,
            error_cls=MgmtDirectiveError,
        )
    except MgmtDirectiveError as exc:
        return refuse(str(exc))
    if not found_ledger:
        return refuse(f"directives ledger missing at {MGMT_DIRECTIVES_LOG_REL}")
    matches = [row for row in rows if row["directive_id"].strip() == directive_id]
    if len(matches) != 1:
        return refuse(f"directive_id {directive_id!r} " + ("occurs more than once in" if matches else "not found in")
                      + " the ledger")
    matched = matches[0]
    ok, reason = validate_directive(matched, workspace_root, key=key)
    if not ok:
        return refuse(reason)
    if reading_team is not None:
        mismatch = _party_refusal(matched, raw_src.get("from"), reading_team)
        if mismatch is not None:
            return refuse(mismatch)
    return {
        "authority_tier": "management-directive",
        "authorized": True,
        "directive_id": directive_id,
        "manager_team": matched.get("manager_team", ""),
        "task_scope": matched.get("task_scope", ""),
        "managed_team": matched["managed_team"],
        "uses_left": int(matched["max_uses"]) - int(matched["uses"]),
        "reason": "ok",
    }


def _resolve_coord_dir(coord_dir: Path | None, workspace_root: Path | None) -> Path | None:
    """Resolve coordination directory from *coord_dir* or *workspace_root*'s brief/default."""
    if coord_dir is not None:
        return coord_dir
    if workspace_root is None:
        return None
    rel_dir = "references/cross-orchestrator-requests"
    _brief_path, brief = find_brief_dict(workspace_root)
    if isinstance(brief, dict):
        cp = brief.get("coordination_protocol")
        if isinstance(cp, dict) and isinstance(cp.get("coordination_dir"), str) and cp["coordination_dir"].strip():
            rel_dir = cp["coordination_dir"].strip()
    candidate = (workspace_root / rel_dir).resolve()
    try:
        if not candidate.is_relative_to(workspace_root.resolve()):
            return None
    except ValueError:
        return None
    return candidate if candidate.is_dir() else None


def _watermark_seq(bus_dir: Path, team: str) -> int | None:
    """Return the watermark ``seq`` for the hook stamp, writing a first watermark when none exists."""
    from agentteams import _coord_notify

    try:
        mark = _coord_notify.read_watermark(bus_dir, team)
        if mark is None:
            _coord_notify.refresh_maildir_watermark(bus_dir, team)
            mark = _coord_notify.read_watermark(bus_dir, team)
    except (OSError, ValueError) as exc:
        _LOG.debug("no notify watermark for %s: %s", team, exc)
        return None
    return None if mark is None else int(mark["seq"])


def hook_check(
    coord_dir: Path | None,
    *,
    team: str,
    bus_dir: Path | None = None,
    workspace_root: Path | None = None,
    agent: str | None = None,
    provider: str = "",
    record_seen: bool = False,
    encryption_mode: str | None = None,
) -> dict[str, Any]:
    """Fail-open turn-boundary inbox check for SessionStart / UserPromptSubmit hooks.

    Reads the inbox, optionally filters by *agent* (or ``AGENTTEAMS_AGENT_ID``), records a
    cross-provider session heartbeat in ``active-sessions.json`` when *provider* is present,
    and with *record_seen* writes the ``<team>.hook-seen`` stamp when nothing is pending.

    Args:
        coord_dir: Optional local coordination directory.
        team: Recipient team slug.
        bus_dir: Optional Maildir bus root directory.
        workspace_root: Optional workspace root for directive verification.
        agent: Optional agent role filter.
        provider: Optional provider identifier for session heartbeat.
        record_seen: Persist ``<team>.hook-seen`` watermark when inbox is empty.
        encryption_mode: Optional encryption mode forwarded to directive verification.

    Returns:
        Dict with ``team``, ``count``, ``items``, and ``notice``.

    Raises:
        ValueError: If *encryption_mode* is invalid.
    """
    from agentteams import _coord_identity, coord

    resolved_agent = agent if agent is not None else (os.environ.get("AGENTTEAMS_AGENT_ID") or "").strip() or None
    env_prov, env_sid = _coord_identity.detect_provider_from_env()
    eff_provider = provider.strip() or env_prov
    if eff_provider and bus_dir is not None:
        try:
            _coord_identity.upsert_active_session(
                bus_dir,
                team=team,
                provider=eff_provider,
                instance_id=env_sid,
                conversation_id=env_sid if eff_provider == "antigravity" else "",
                agent=resolved_agent or _coord_identity.DEFAULT_AGENT_ROLE,
                role=resolved_agent or "",
                run_state="active",
                routable_gui=bool(eff_provider == "antigravity" and env_sid),
            )
        except (OSError, ValueError) as exc:
            _LOG.debug("skipping active-sessions.json heartbeat for %s: %s", team, exc)

    started = time.time()
    seen_seq = _watermark_seq(bus_dir, team) if record_seen and bus_dir is not None else None
    effective_coord_dir = _resolve_coord_dir(coord_dir, workspace_root)
    items = coord.list_inbox(
        effective_coord_dir, team=team, include_terminal=False, bus_dir=bus_dir, agent=resolved_agent
    )
    if bus_dir is not None and items:
        from agentteams import _coord_lifecycle, _coord_notify

        seen_acks = _coord_notify.read_seen_closed_ack_ids(bus_dir, team)
        filtered_items: list[dict[str, Any]] = []
        newly_seen_closed_acks: list[str] = []
        for it in items:
            if it.get("source") == "bus" and it.get("is_ack_reply") and it.get("status") == "closed":
                mid = str(it.get("id") or "")
                if mid in seen_acks:
                    continue
                if record_seen and mid:
                    newly_seen_closed_acks.append(mid)
            filtered_items.append(it)
        items = filtered_items
        if record_seen and newly_seen_closed_acks:
            try:
                _coord_notify.record_seen_closed_ack_ids(bus_dir, team, newly_seen_closed_acks)
            except (OSError, ValueError) as exc:
                _LOG.debug("hook-seen ack ids not written for %s: %s", team, exc)
    if not items and seen_seq is not None and bus_dir is not None:
        try:
            from agentteams._coord_notify import mark_hook_seen

            mark_hook_seen(bus_dir, team, seen_seq, started_at=started)
        except (OSError, ValueError) as exc:
            _LOG.debug("hook-seen stamp not written for %s: %s", team, exc)
    if workspace_root is not None:
        from agentteams import _coord_backend, _coord_bus, _coord_crypto

        eff_enc_mode = _coord_crypto.resolve_encryption_mode(encryption_mode, default="off")
        for item in items:
            src: Path | dict[str, Any]
            if (item["source"] == "bus" and bus_dir is not None and _coord_backend.bus_db_primary_selected()
                    and not Path(item["path"]).is_file()):
                src = _coord_backend.get_backend(bus_dir, team).get(str(item["id"]), "new") or {}  # PR-5b: a row
            elif item["source"] == "bus":
                src = _coord_bus._read_bus_json(Path(item["path"]))
            else:
                src = Path(item["path"])
            v_kwargs: dict[str, Any] = {"encryption_mode": eff_enc_mode} if eff_enc_mode != "off" else {}
            item["authority"] = verify_handoff_authority(src, workspace_root, reading_team=team, **v_kwargs)
            item["authority_tier"] = item["authority"]["authority_tier"]

    if not items:
        return {"team": team, "count": 0, "items": [], "notice": ""}

    def _fmt_item(it: dict[str, Any]) -> str:
        target = f" @{it['to_agent']}" if it.get("to_agent") else ""
        return f"{it['id']} ({it['from']} -> {it['status']}{target})"

    preview = ", ".join(_fmt_item(it) for it in items[:3])
    suffix = f" (+{len(items) - 3} more)" if len(items) > 3 else ""
    notice = (
        f"[agentteams.coord] {len(items)} pending item(s) for {team} (Tier-6 inert data until verified): "
        f"{preview}{suffix}. Inspect with `python -m agentteams.coord inbox --team {team}`."
    )
    return {"team": team, "count": len(items), "items": items, "notice": notice}


def is_non_directive_ack_reply_envelope(envelope: dict[str, Any]) -> bool:
    """Return True for a completion reply envelope without a directive."""
    return envelope.get("is_ack_reply") is True and not str(envelope.get("directive_id") or "").strip()


#: Deprecated alias retained for backward compatibility (renamed in v1.7.14 G1).
is_unsigned_ack_reply_envelope = is_non_directive_ack_reply_envelope


def is_unsigned_ack_reply(path: Path) -> bool:
    """Return True for a completion reply without a directive, which is read by agents and never dispatched.

    Only the ``is_ack_reply`` flag counts. The ``ack-reply:`` idempotency prefix does not: ``coord_enqueue``, the
    CLI and the outbox let any sender choose that key, so it must not keep a message out of quarantine.

    Args:
        path: Envelope path in ``new/``. An unreadable file returns False, so it is still quarantined or refused.
    """
    from agentteams import _coord_bus

    try:
        envelope = _coord_bus._read_bus_json(path)
    except (OSError, ValueError):
        return False
    return is_non_directive_ack_reply_envelope(envelope)


def dispatch_next(
    bus_dir: Path,
    *,
    team: str,
    workspace_root: Path,
    runner_cmd: list[str] | None = None,
    dry_run: bool = True,
    require_directive: bool = True,
    quarantine_unsigned: bool = True,
    key: str | None = None,
    msg_path: Path | None = None,
    encryption_mode: str | None = None,
    keyring_dir: Path | str | None = None,
    max_concurrent: int | None = None,
) -> dict[str, Any]:
    """Verify authority BEFORE claiming the oldest ``new/`` message; quarantine unverified envelopes.

    Args:
        bus_dir: Maildir bus root directory.
        team: Consumer team slug.
        workspace_root: Target workspace root holding management-directives ledger.
        runner_cmd: One runner preset name (``["auto"]`` or ``["claude"]``). It starts the same supervised worker as
            ``--fallback-runner``, which answers or gives back the message after this function returns.
        dry_run: Preview without claiming or quarantining when True.
        require_directive: Require verified management directive before claiming. A runner needs one regardless.
        quarantine_unsigned: Quarantine unverified envelopes when True.
        key: Optional explicit HMAC verification key override.
        msg_path: Optional specific ``new/`` envelope path to inspect.
        encryption_mode: Optional encryption mode forwarded to directive verification.
        keyring_dir: Optional keyring root directory override.
        max_concurrent: Most workers running at once across teams; None means the fallback runner's default.

    Returns:
        Dispatch status dict. With a runner, ``dispatched`` means that the worker started (``pid``); otherwise
        ``reason`` is ``runner-unavailable``, ``runner-refused``, ``runner-error``, ``worker-busy`` or
        ``concurrency-cap``, and ``detail`` says more.

    Raises:
        ValueError: If *team*, *encryption_mode* or *runner_cmd* is invalid.
    """
    from agentteams import _coord_backend, _coord_bus, _coord_crypto, coord

    eff_enc_mode = _coord_crypto.resolve_encryption_mode(encryption_mode, default="off")

    clean_team = coord._validate_slug(team, "team")
    new_dir = bus_dir / clean_team / "new"
    use_bus_db = _coord_backend.bus_db_primary_selected()
    if not use_bus_db and not new_dir.is_dir():
        return {"dispatched": False, "reason": "empty", "dry_run": dry_run}
    backend = _coord_backend.get_backend(bus_dir, clean_team)

    if msg_path is not None:
        if msg_path.is_symlink() or msg_path.parent.resolve() != new_dir.resolve():
            return {"dispatched": False, "reason": "empty", "dry_run": dry_run}
        if msg_path.is_file():
            head_path = msg_path
            envelope = _coord_bus._read_bus_json(head_path)
        elif use_bus_db:
            fetched = backend.get(msg_path.stem, "new")
            if fetched is None:
                return {"dispatched": False, "reason": "empty", "dry_run": dry_run}
            head_path = msg_path
            envelope = fetched
        else:
            return {"dispatched": False, "reason": "empty", "dry_run": dry_run}
    elif use_bus_db:
        pairs = _coord_backend.inbox_pairs(bus_dir, clean_team)
        if not pairs:
            return {"dispatched": False, "reason": "empty", "dry_run": dry_run}
        head_path, envelope = pairs[0]
        if require_directive:
            waiting = [(p, e) for p, e in pairs if not is_unsigned_ack_reply_envelope(e)]
            if not waiting:
                return {"dispatched": False, "reason": "ack-reply", "message_id": head_path.stem, "dry_run": dry_run}
            head_path, envelope = waiting[0]
    else:
        from agentteams._coord_backend import MaildirBackend

        candidates = MaildirBackend.list_envelope_paths(new_dir, include_symlinks=True)
        if not candidates:
            return {"dispatched": False, "reason": "empty", "dry_run": dry_run}
        head_path = candidates[0]
        if require_directive:
            # A completion reply is for this team's agents to read: leave it in new/, and do not let it block the queue.
            waiting_paths = [p for p in candidates if not is_unsigned_ack_reply(p)]
            if not waiting_paths:
                return {"dispatched": False, "reason": "ack-reply", "message_id": head_path.stem, "dry_run": dry_run}
            head_path = waiting_paths[0]
        envelope = _coord_bus._read_bus_json(head_path)
    if require_directive and is_unsigned_ack_reply_envelope(envelope):
        return {"dispatched": False, "reason": "ack-reply", "message_id": head_path.stem, "dry_run": dry_run}
    msg_id = str(envelope.get("id") or head_path.stem)
    verify_kwargs: dict[str, Any] = {"key": key, "reading_team": clean_team}
    if keyring_dir is not None:
        verify_kwargs["keyring_dir"] = keyring_dir
    if eff_enc_mode != "off":
        verify_kwargs["encryption_mode"] = eff_enc_mode
    auth = verify_handoff_authority(envelope, workspace_root, **verify_kwargs)

    if require_directive and not auth["authorized"]:
        if dry_run or (not quarantine_unsigned and not auth.get("directive_id")):
            return {
                "dispatched": False,
                "reason": "unverified-directive",
                "message_id": msg_id,
                "authority": auth,
                "quarantined": False,
                "dry_run": dry_run,
            }
        q_path = backend.quarantine(head_path)
        return {
            "dispatched": False,
            "reason": "unverified-directive",
            "message_id": msg_id,
            "authority": auth,
            "quarantined_path": str(q_path),
            "dry_run": False,
        }

    if dry_run or not runner_cmd:
        return {
            "dispatched": False,
            "dry_run": dry_run,
            "would_run": list(runner_cmd or ()),
            "message_id": msg_id,
            "authority": auth,
        }

    return {
        **_start_runner(
            bus_dir, team=clean_team, workspace_root=workspace_root, runner_cmd=runner_cmd, msg_path=head_path,
            envelope=envelope, authority=auth, max_concurrent=max_concurrent, encryption_mode=eff_enc_mode,
        ),
        "message_id": msg_id,
        "authority": auth,
        "dry_run": False,
    }


#: ``dispatch_next`` reason for each worker start that did not happen.
_RUNNER_REASONS = {
    "fallback-refused": "runner-refused",
    "fallback-worker-busy": "worker-busy",
    "fallback-concurrency-cap": "concurrency-cap",
}


def _start_runner(
    bus_dir: Path,
    *,
    team: str,
    workspace_root: Path,
    runner_cmd: list[str],
    msg_path: Path,
    envelope: dict[str, Any],
    authority: dict[str, Any],
    max_concurrent: int | None,
    encryption_mode: str,
) -> dict[str, Any]:
    """Start the fallback runner's supervised worker for *envelope*; raise ValueError when *runner_cmd* is not a preset.

    ``--runner`` has no execution path of its own, so the directive's use count, the locks, the time limit, the
    tool allow-list and the ack or nack are the fallback's.
    """
    from agentteams import _coord_fallback_runner as fallback

    if len(runner_cmd) != 1 or runner_cmd[0] not in fallback.FALLBACK_RUNNERS:
        raise ValueError(
            f"runner must be one of {', '.join(fallback.FALLBACK_RUNNERS)} "
            f"(arbitrary commands are refused under Invariant I-2), got {runner_cmd!r}"
        )
    program = fallback.resolve_fallback_runner(runner_cmd[0])
    if program is None:
        return {"dispatched": False, "reason": "runner-unavailable"}
    limit = fallback.DEFAULT_FALLBACK_MAX_CONCURRENT if max_concurrent is None else max_concurrent
    try:
        (bus_dir / team).mkdir(mode=0o700, exist_ok=True)  # the locks' folder; bus.db alone does not create it
        row = fallback.spawn_headless_fallback(
            bus_dir, team=team, workspace_root=workspace_root, msg_path=msg_path, envelope=envelope,
            authority=authority, program=program, dry_run=False, max_concurrent=limit, encryption_mode=encryption_mode,
        )
    except (OSError, ValueError) as exc:  # one bad path or message must not stop the daemon's tick
        return {"dispatched": False, "reason": "runner-error", "detail": str(exc)}
    if not row["woken"]:
        return {"dispatched": False, "reason": _RUNNER_REASONS[row["action"]], "detail": str(row.get("reason") or "")}
    return {"dispatched": True, "pid": row["pid"], "runner": program}


def repair_handoff(coord_dir: Path, *, log_csv: Path | None = None) -> dict[str, Any]:
    """Reconcile stale ``.md`` front matter from ``.events.jsonl`` WAL and reunite split archives."""
    from agentteams import _coord_bus, coord

    repaired_front_matter: list[str] = []
    reunited_archives: list[str] = []
    synced_logs: list[str] = []
    active_dir = coord_dir / "active"
    archive_root = coord_dir / "archive"

    if archive_root.is_dir() and active_dir.is_dir():
        for week_dir in sorted(p for p in archive_root.iterdir() if p.is_dir()):
            for md_path in sorted(week_dir.glob("*.md")):
                orphan_ev = active_dir / f"{md_path.stem}.events.jsonl"
                if orphan_ev.is_file():
                    shutil.move(str(orphan_ev), str(week_dir / orphan_ev.name))
                    _coord_bus._fsync_dir(active_dir)
                    _coord_bus._fsync_dir(week_dir)
                    reunited_archives.append(md_path.stem)
            for ev_path in sorted(week_dir.glob("*.events.jsonl")):
                stem = ev_path.name[: -len(".events.jsonl")]
                orphan_md = active_dir / f"{stem}.md"
                if orphan_md.is_file():
                    shutil.move(str(orphan_md), str(week_dir / orphan_md.name))
                    _coord_bus._fsync_dir(active_dir)
                    _coord_bus._fsync_dir(week_dir)
                    reunited_archives.append(stem)

    scan_dirs: list[Path] = []
    if active_dir.is_dir():
        scan_dirs.append(active_dir)
    if archive_root.is_dir():
        scan_dirs.extend(sorted(p for p in archive_root.iterdir() if p.is_dir()))
    for directory in scan_dirs:
        for md_path in sorted(directory.glob("*.md")):
            parsed = coord.parse_handoff(md_path)
            events = coord.read_events(md_path)
            if parsed["format"] != "yaml" or not events:
                continue
            latest = events[-1]
            wal_status = str(latest.get("status") or parsed["status"])
            wal_ts = str(latest.get("ts") or parsed["updated_at"])
            if parsed["status"] != wal_status or parsed["updated_at"] != wal_ts:
                meta = dict(parsed["meta"])
                meta["status"] = wal_status
                meta["updated_at"] = wal_ts
                replace_no_follow(md_path, coord._dump_front_matter(meta, coord._FRONT_MATTER_ORDER) + "\n" + parsed["body"].lstrip("\n"))
                _coord_bus._fsync_dir(directory)
                repaired_front_matter.append(parsed["id"])
                if log_csv is not None:
                    coord.sync_coordination_log(
                        log_csv,
                        adjacent_repo=parsed.get("to") or parsed.get("from") or "unknown",
                        direction="outbound",
                        outcome=wal_status,
                        handoff_id=parsed["id"],
                        dedupe=True,
                    )
                    synced_logs.append(parsed["id"])

    return {
        "repaired_front_matter": repaired_front_matter,
        "reunited_archives": sorted(set(reunited_archives)),
        "synced_logs": synced_logs,
    }


def _inbox_dir_snapshot(
    coord_dir: Path | None,
    bus_dir: Path | None,
    team: str | None,
) -> tuple[tuple[str, int, int, int], ...]:
    """Return a lightweight stat-only snapshot catching directory mutations AND in-place ``.events.jsonl`` appends."""
    from agentteams import _coord_backend

    snap: list[tuple[str, int, int, int]] = []
    targets: list[tuple[Path, bool]] = []
    if coord_dir is not None:
        targets.append((coord_dir / "active", True))
        targets.append((coord_dir, False))
    if bus_dir is not None and team is not None:
        targets.append((bus_dir / team / "new", False))
        if _coord_backend.bus_db_primary_selected():  # PR-5b: a bus.db write changes only the watermark
            targets.append((bus_dir / ".notify" / f"{team}.json", False))
    for d, track_children in targets:
        try:
            st = d.stat()
            count = 0
            max_child_mtime = 0
            if track_children:
                with os.scandir(d) as it:
                    for entry in it:
                        count += 1
                        if entry.name.endswith((".events.jsonl", ".md")):
                            try:
                                cm = entry.stat(follow_symlinks=False).st_mtime_ns
                                if cm > max_child_mtime:
                                    max_child_mtime = cm
                            except OSError:
                                cm = 0
            snap.append((str(d), st.st_mtime_ns, max_child_mtime, count))
        except OSError:
            snap.append((str(d), -1, -1, -1))
    return tuple(snap)


def _filter_items_after_ts(items: list[dict[str, Any]], after_dt: _dt.datetime) -> list[dict[str, Any]]:
    from agentteams import _coord_bus

    kept: list[dict[str, Any]] = []
    for item in items:
        if item.get("source") != "bus":
            kept.append(item)
            continue
        raw_ts = str(item.get("date") or "").strip()
        if not raw_ts:
            continue
        try:
            item_dt = _coord_bus._parse_utc_iso(raw_ts, "ts")
        except ValueError:
            kept.append(item)
            continue
        if item_dt > after_dt:
            kept.append(item)
    return kept


def wait_for_change(
    *,
    handoff_path: Path | None = None,
    coord_dir: Path | None = None,
    bus_dir: Path | None = None,
    team: str | None = None,
    since_seq: int | None = None,
    since_sha256: str | None = None,
    timeout_seconds: float = 120.0,
    poll_interval: float = 0.25,
    ignore_existing: bool = False,
    after_ts: str | None = None,
    agent: str = "",
    correlation_id: str = "",
) -> dict[str, Any]:
    """Block in Python (0 LLM tokens) until an update arrives.

    Checks with an ``st_mtime_ns`` fast path every *poll_interval* seconds. On macOS (wherever
    ``select.kqueue`` exists) the bus wait also registers ``EVFILT_VNODE`` on the team's ``new/``
    folder, the notify folder and its watermark, so an enqueue wakes it at once; a bus-only wait
    whose paths all registered then re-checks every 5 s instead of every poll. Linux keeps the poll.

    Args:
        handoff_path: Handoff Markdown file to watch.
        coord_dir: Coordination folder to watch.
        bus_dir: Maildir bus root to watch (with *team*).
        team: Team whose inbox is watched.
        since_seq: For *handoff_path*: return once ``last_seq`` exceeds it.
        since_sha256: For *handoff_path*: return once the digest differs.
        timeout_seconds: Seconds before giving up.
        poll_interval: Seconds between checks without a kernel watch.
        ignore_existing: Ignore items already present at wait start; wake only on new arrivals.
        after_ts: Ignore bus messages whose ``ts`` is ``<=`` this ISO-8601 UTC timestamp.

    Returns:
        ``{"changed": True, ...}`` with the new state or items, or ``{"changed": False, "timeout": True}``.

    Raises:
        ValueError: If no path to watch is given or *after_ts* is not valid ISO-8601 UTC.
    """
    from agentteams import _coord_bus, _coord_lifecycle, _coord_notify, coord

    if handoff_path is None and coord_dir is None and bus_dir is None:
        raise ValueError("Provide handoff_path, coord_dir, or bus_dir to wait_for_change().")

    with _coord_lifecycle.acquire_single_waiter_lock(
        bus_dir if (handoff_path is None and coord_dir is None) else None,
        team=team,
        agent=agent,
        correlation_id=correlation_id,
    ) as (acquired, holder_pid):
        if not acquired:
            return {
                "changed": False,
                "already_waiting": True,
                "team": team,
                "holder_pid": holder_pid,
            }
        return _wait_for_change_loop(
            handoff_path=handoff_path,
            coord_dir=coord_dir,
            bus_dir=bus_dir,
            team=team,
            since_seq=since_seq,
            since_sha256=since_sha256,
            timeout_seconds=timeout_seconds,
            poll_interval=poll_interval,
            ignore_existing=ignore_existing,
            after_ts=after_ts,
            correlation_id=correlation_id,
        )


def _wait_for_change_loop(
    *,
    handoff_path: Path | None,
    coord_dir: Path | None,
    bus_dir: Path | None,
    team: str | None,
    since_seq: int | None,
    since_sha256: str | None,
    timeout_seconds: float,
    poll_interval: float,
    ignore_existing: bool,
    after_ts: str | None,
    correlation_id: str = "",
) -> dict[str, Any]:
    from agentteams import _coord_bus, _coord_notify, coord

    after_dt: _dt.datetime | None = None
    if after_ts is not None and str(after_ts).strip():
        after_dt = _coord_bus._parse_utc_iso(str(after_ts), "after_ts")

    deadline = time.monotonic() + max(0.0, timeout_seconds)
    baseline_ids: set[str] | None = None
    last_snap: tuple[tuple[str, int, int, int], ...] | None = None
    last_file_mtime: tuple[int, int] | None = None
    cached_md_mtime: int | None = None
    cached_ev_path: Path | None = None
    watch_paths: list[Path] = []
    if bus_dir is not None and team is not None and handoff_path is None:
        watch_paths = [bus_dir / team / "new", _coord_notify.notify_dir_for(bus_dir),
                       _coord_notify.watermark_path(bus_dir, team)]
    bus_only = coord_dir is None and handoff_path is None

    while True:
        with _coord_notify.VnodeWatch(watch_paths) as watch:  # registered before the check: no lost wake
            if handoff_path is not None and handoff_path.is_file():
                md_mtime = handoff_path.stat().st_mtime_ns
                if cached_ev_path is not None and md_mtime == cached_md_mtime:
                    ev_mtime = cached_ev_path.stat().st_mtime_ns if cached_ev_path.is_file() else -1
                    cur_mtime = (md_mtime, ev_mtime)
                else:
                    cur_mtime = None
                if cur_mtime is None or cur_mtime != last_file_mtime:
                    state = coord.handoff_status(handoff_path)
                    cached_ev_path = Path(state["events_path"])
                    cached_md_mtime = md_mtime
                    ev_mtime = cached_ev_path.stat().st_mtime_ns if cached_ev_path.is_file() else -1
                    last_file_mtime = (md_mtime, ev_mtime)
                    if state["terminal"]:
                        return {"changed": True, **state}
                    if since_seq is not None and state["last_seq"] > since_seq:
                        return {"changed": True, **state}
                    if since_sha256 is not None and state["sha256"] != since_sha256:
                        return {"changed": True, **state}
            elif coord_dir is not None or bus_dir is not None:
                cur_snap = _inbox_dir_snapshot(coord_dir, bus_dir, team)
                if cur_snap != last_snap:
                    last_snap = cur_snap
                    current = coord.list_inbox(coord_dir, team=team, include_terminal=False, bus_dir=bus_dir)
                    if correlation_id:
                        current = [
                            it for it in current
                            if correlation_id in (str(it.get("correlation_id") or ""), str(it.get("handoff_id") or ""))
                        ]
                    if after_dt is not None:
                        current = _filter_items_after_ts(current, after_dt)
                    item_keys = [
                        f"{item['source']}:{item['id']}:{item['last_seq'] if 'last_seq' in item else item['status']}"
                        for item in current
                    ]
                    current_ids = set(item_keys)
                    if baseline_ids is None:
                        if current and not ignore_existing:
                            return {"changed": True, "items": current}
                        baseline_ids = current_ids
                    elif ignore_existing:
                        new_ids = current_ids - baseline_ids
                        if new_ids:
                            return {
                                "changed": True,
                                "items": [it for it, k in zip(current, item_keys) if k in new_ids],
                            }
                    elif current_ids != baseline_ids and current:
                        return {"changed": True, "items": current}

            if time.monotonic() >= deadline:
                return {"changed": False, "timeout": True}
            remaining = max(0.01, deadline - time.monotonic())
            cap = _WATCH_CAP_SECONDS if (bus_only and watch.complete) else poll_interval
            watch.wait(min(max(poll_interval, cap), remaining))


@contextlib.contextmanager
def _handoff_lock(ev_path: Path) -> Iterator[None]:
    """Acquire a cross-platform advisory lock around ``reply_handoff()`` sequence allocation."""
    lock_path = ev_path.parent / f".{ev_path.name}.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    if _fcntl is not None:
        fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR, 0o600)
        try:
            _fcntl.flock(fd, _fcntl.LOCK_EX)
            try:
                yield
            finally:
                _fcntl.flock(fd, _fcntl.LOCK_UN)
        finally:
            os.close(fd)
        return
    deadline = time.monotonic() + 10.0
    fd = -1
    while True:
        try:
            fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_RDWR, 0o600)
            break
        except FileExistsError:
            if time.monotonic() >= deadline:
                raise TimeoutError(f"Timed out waiting for handoff lock {lock_path}") from None
            time.sleep(0.02)
    try:
        yield
    finally:
        os.close(fd)
        if lock_path.exists():
            lock_path.unlink(missing_ok=True)


def _migrate_legacy_coord_csv(log_csv: Path, columns: tuple[str, ...]) -> None:
    """Upgrade legacy 4-column coordination CSVs (missing ``handoff_id``) atomically in place."""
    from agentteams import _coord_bus

    if not log_csv.is_file() or log_csv.stat().st_size == 0:
        return
    raw_text = log_csv.read_text(encoding="utf-8")
    reader = csv.DictReader(io.StringIO(raw_text))
    fields = list(reader.fieldnames or ())
    if fields != ["date", "adjacent_repo", "direction", "outcome"]:
        return
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(columns))
    writer.writeheader()
    for row in reader:
        writer.writerow({
            "date": row.get("date", ""),
            "adjacent_repo": row.get("adjacent_repo", ""),
            "direction": row.get("direction", ""),
            "outcome": row.get("outcome", ""),
            "handoff_id": "",
        })
    replace_no_follow(log_csv, buf.getvalue())
    _coord_bus._fsync_dir(log_csv.parent)


def archive_legacy_terminal_handoffs(coord_dir: Path) -> list[str]:
    """Move terminal flat legacy ``*.md`` handoffs in *coord_dir* into ``archive/legacy/``."""
    from agentteams import _coord_backend, _coord_bus, coord

    moved: list[str] = []
    if not coord_dir.is_dir():
        return moved
    dest_dir = coord_dir / "archive" / "legacy"
    for md_path in sorted(p for p in coord_dir.glob("*.md") if not p.name.endswith("-reply.md")):
        parsed = coord.parse_handoff(md_path)
        if parsed["status"] not in coord.TERMINAL_STATUSES:
            continue
        dest_dir.mkdir(parents=True, exist_ok=True)
        shutil.move(str(md_path), str(dest_dir / md_path.name))
        ev_path = coord._events_path_for(md_path, parsed)
        if ev_path.is_file():
            shutil.move(str(ev_path), str(dest_dir / ev_path.name))
        reply_path = coord_dir / f"{md_path.stem}-reply.md"
        if reply_path.is_file():
            shutil.move(str(reply_path), str(dest_dir / reply_path.name))
        moved.append(parsed["id"])
    if moved:
        _coord_bus._fsync_dir(coord_dir)
        _coord_bus._fsync_dir(dest_dir)
    return moved
