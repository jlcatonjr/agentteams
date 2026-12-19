"""_coord_stale_watchdog.py — Periodic stale-session watchdog across all providers (3h staleness / 5m sweep).

Every 5 minutes (configurable), inspects active threads, active provider sessions,
and aging bus envelopes across all teams/providers. Any session or message that has
not had activity or a human directive in 3 hours (10,800s) is prompted with a C-4-safe
4-step closeout checklist:
  1) Check the message bus for pending messages, handle them, and follow up with sender.
  2) Investigate whether adjacent work has impacted or further developed the session's work.
  3) If work is completed, close out the session and commit, push, and merge per repo rules.
  4) If nothing further is needed, close out the session cleanly.

Once pinged, the target's clock resets immediately so it is no longer considered stale
until another full 3-hour inactivity window elapses.
"""

from __future__ import annotations

import datetime as _dt
import json
import logging
import os
import re
import time
from pathlib import Path
from typing import Any, Callable

from agentteams import _coord_bus, _coord_fallback_runner, _coord_stale_triage, _coord_threads

_LOG = logging.getLogger(__name__)

DEFAULT_STALE_SESSION_SECONDS = 3 * 3600.0  # 3 hours
DEFAULT_STALE_SWEEP_INTERVAL_SECONDS = 5 * 60.0  # 5 minutes
DEFAULT_STALE_WAKEUP_COOLDOWN_SECONDS = 12 * 3600.0  # 12 hours per stalled item
STALE_WATCHDOG_STATE_FILENAME = ".stale-watchdog.json"
ACTIVE_SESSIONS_FILENAME = "active-sessions.json"
_SAFE_CONV_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}$")


def _state_path(bus_dir: Path) -> Path:
    return bus_dir / STALE_WATCHDOG_STATE_FILENAME


def _read_watchdog_state(bus_dir: Path) -> dict[str, Any]:
    path = _state_path(bus_dir)
    if not path.is_file() or path.is_symlink():
        return {"last_sweep_ts": 0.0, "last_ping_ts": {}}
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(str(path), flags)
    except OSError:
        return {"last_sweep_ts": 0.0, "last_ping_ts": {}}
    try:
        raw = os.read(fd, 256 * 1024)
    finally:
        os.close(fd)
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return {"last_sweep_ts": 0.0, "last_ping_ts": {}}
    if not isinstance(data, dict):
        return {"last_sweep_ts": 0.0, "last_ping_ts": {}}
    pings = data.get("last_ping_ts")
    return {
        "last_sweep_ts": float(data.get("last_sweep_ts") or 0.0),
        "last_ping_ts": {str(k): float(v) for k, v in pings.items() if isinstance(v, (int, float))}
        if isinstance(pings, dict)
        else {},
    }


def _write_watchdog_state(bus_dir: Path, state: dict[str, Any]) -> Path:
    path = _state_path(bus_dir)
    if path.is_symlink():
        raise ValueError(f"refusing symlink: {path}")
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp.{os.getpid()}")
    tmp.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if os.name == "posix":
        os.chmod(tmp, 0o600)
    os.replace(tmp, path)
    return path


def _parse_ts_epoch(value: Any, fallback: float = 0.0) -> float:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    if isinstance(value, str) and value.strip():
        try:
            dt = _dt.datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=_dt.timezone.utc)
            return dt.timestamp()
        except ValueError:
            return fallback
    return fallback


def build_stale_session_prompt(
    team: str,
    *,
    target_id: str,
    provider: str = "unknown",
    stale_hours: float = 3.0,
    thread_key: str = "",
) -> str:
    """Return a C-4-safe static prompt for a stale session or aging message (never inlines untrusted body)."""
    hrs = f"{stale_hours:g}"
    thread_clause = f", thread: {thread_key}" if thread_key else ""
    return (
        f"Stale-session check for team {team} (target: {target_id}, provider: {provider}{thread_clause}; "
        f"inactive >= {hrs}h):\n"
        "1) Check the agentteams-coord message bus (coord_inbox / coord_claim) for any pending messages, "
        "handle any such pending message, and follow up with the agent who sent it.\n"
        "2) Investigate to identify if any adjacent work has impacted or further developed the work from this session.\n"
        "3) If work is completed, close out the session and commit, push, and merge the work per repository governance rules.\n"
        "4) If nothing further is needed, close out the session cleanly (retiring any open thread via coord_ack)."
    )


def _read_provider_sessions(bus_dir: Path, team: str) -> list[dict[str, Any]]:
    """Collect active session records from ``active-session.json`` and optional ``active-sessions.json``."""
    from agentteams import coord_daemon

    sessions: list[dict[str, Any]] = []
    single = coord_daemon.read_active_session(bus_dir, team)
    if single is not None:
        p = bus_dir / team / coord_daemon.ACTIVE_SESSION_FILENAME
        mtime = p.stat().st_mtime if p.is_file() else 0.0
        sessions.append({"provider": "antigravity", **single, "_mtime": mtime})

    multi_path = bus_dir / team / ACTIVE_SESSIONS_FILENAME
    if multi_path.is_file() and not multi_path.is_symlink():
        try:
            raw = json.loads(multi_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raw = None
        mtime = multi_path.stat().st_mtime
        entries: list[Any] = []
        if isinstance(raw, list):
            entries = raw
        elif isinstance(raw, dict):
            val = raw.get("sessions")
            entries = val if isinstance(val, list) else list(raw.values())
        for item in entries:
            if isinstance(item, dict):
                sessions.append({**item, "_mtime": mtime})
    return sessions


def _has_open_watchdog_reminder(bus_dir: Path, team: str, subject: str) -> bool:
    """Return True if ``<bus_dir>/<team>/new/`` already holds an unclaimed ``coord-watchdog`` reminder for *subject*."""
    bdir = bus_dir / team / "new"
    if not bdir.is_dir() or bdir.is_symlink():
        return False
    for mpath in sorted(bdir.glob("*.json")):
        if mpath.is_symlink():
            continue
        try:
            env = _coord_bus._read_bus_json(mpath)
        except (OSError, ValueError) as exc:
            _LOG.debug("skipping unreadable envelope during watchdog dedup %s: %s", mpath, exc)
            continue
        if str(env.get("from") or "") == "coord-watchdog" and str(env.get("subject") or "") == subject:
            return True
    return False


def _deliver_stale_ping(
    bus_dir: Path,
    *,
    team: str,
    target_id: str,
    provider: str,
    prompt: str,
    conversation_id: str = "",
    ls_address: str = "",
    project_id: str = "",
    to_agent: str = "",
    thread_key: str = "",
    dry_run: bool = True,
    csrf_token: str | None = None,
    http_post: Callable[[str, dict[str, str], dict[str, Any]], tuple[int, dict[str, Any]]] | None = None,
    current_ts: float = 0.0,
) -> dict[str, Any]:
    """Deliver a stale-session prompt via Antigravity ConversationService or cross-provider bus reminder."""
    from agentteams import coord_daemon

    if dry_run:
        return {
            "team": team,
            "action": "stale-ping",
            "target_id": target_id,
            "provider": provider,
            "pinged": False,
            "dry_run": True,
            "prompt": prompt,
        }

    from agentteams import _coord_runtime

    resolved_ls, resolved_csrf, resolved_project = _coord_runtime.resolve_wakeup_endpoint(
        bus_dir,
        team=team,
        session={"ls_address": ls_address, "project_id": project_id},
        csrf_token=csrf_token,
        now=current_ts,
    )
    project_id = resolved_project or project_id
    poster = http_post or coord_daemon._default_http_post

    if provider == "antigravity" and resolved_ls:
        headers = {
            "Content-Type": "application/json",
            "Connect-Protocol-Version": "1",
        }
        if resolved_csrf:
            headers["x-antigravity-csrf-token"] = resolved_csrf
        if conversation_id:
            get_url = f"http://{resolved_ls}/product.v1.ConversationService/GetConversation"
            g_status, g_resp = poster(get_url, headers, {"conversationId": conversation_id})
            run_state = str(((g_resp.get("conversation") or g_resp).get("state") or {}).get("runState") or "")
            if g_status == 200 and run_state == "RUN_STATE_RUNNING":
                return {
                    "team": team,
                    "action": "stale-skip-running",
                    "target_id": target_id,
                    "provider": provider,
                    "conversation_id": conversation_id,
                    "pinged": False,
                }
        create_url = f"http://{resolved_ls}/product.v1.ConversationService/CreateConversation"
        payload: dict[str, Any] = {
            "title": f"Stale session check: {team} ({target_id})",
            "tags": ["agentteams-coord", "stale-watchdog", team, f"provider:{provider}"],
            "prompt": [{"text": prompt}],
        }
        if project_id:
            payload["projectId"] = project_id
        status, _resp = poster(create_url, headers, payload)
        ok = 200 <= status < 300
        return {
            "team": team,
            "action": "stale-ping" if ok else "stale-ping-error",
            "target_id": target_id,
            "provider": provider,
            "delivery": "antigravity-conversation",
            "http_status": status,
            "pinged": ok,
        }

    if provider == "antigravity":
        return {
            "team": team,
            "action": "stale-skip-runtime-offline",
            "target_id": target_id,
            "provider": provider,
            "delivery": "antigravity-conversation",
            "pinged": False,
            "reason": "missing ANTIGRAVITY_LS_ADDRESS",
        }

    # Cross-provider fallback (Claude Code, Codex, Goose, Copilot):
    # enqueue a C-4-safe reminder envelope so turn-boundary hooks / coord_inbox / runners deliver it.
    # Deduplicate per (team, target_id) while an unclaimed reminder is already waiting in new/.
    reminder_subject = f"[stale-session] Check & closeout: {target_id}"
    if _has_open_watchdog_reminder(bus_dir, team, reminder_subject):
        return {
            "team": team,
            "action": "stale-ping-dedup",
            "target_id": target_id,
            "provider": provider,
            "delivery": "bus-reminder",
            "pinged": False,
            "deduped": True,
        }
    msg_path = _coord_bus.enqueue_message(
        bus_dir,
        recipient=team,
        sender="coord-watchdog",
        subject=reminder_subject,
        body=prompt,
        handoff_id=thread_key,
        correlation_id=thread_key,
        message_type="progress",
        status="open",
        to_agent=to_agent,
        idempotency_key=f"stale-ping:{team}:{target_id}:{int(current_ts)}",
    )
    return {
        "team": team,
        "action": "stale-ping",
        "target_id": target_id,
        "provider": provider,
        "delivery": "bus-reminder",
        "reminder_msg_id": msg_path.stem,
        "pinged": True,
    }


def sweep_stale_sessions(
    bus_dir: Path,
    team_roots: dict[str, Path],
    *,
    stale_after_seconds: float = DEFAULT_STALE_SESSION_SECONDS,
    dry_run: bool = True,
    http_post: Callable[[str, dict[str, str], dict[str, Any]], tuple[int, dict[str, Any]]] | None = None,
    now: float | None = None,
) -> list[dict[str, Any]]:
    """Inspect all teams/providers for sessions or messages inactive >= *stale_after_seconds* and ping them.

    Resets each pinged target's clock immediately in ``0o600`` ``.stale-watchdog.json`` so it is
    no longer considered stale until another full *stale_after_seconds* window elapses.
    """
    current_ts = time.time() if now is None else float(now)
    state = _read_watchdog_state(bus_dir)
    last_pings: dict[str, float] = state["last_ping_ts"]
    stale_hours = round(stale_after_seconds / 3600.0, 2)
    results: list[dict[str, Any]] = []
    state_dirty = False

    for team in sorted(team_roots.keys()):
        # Resolve default Antigravity session metadata for this team (if present)
        team_sessions = _read_provider_sessions(bus_dir, team)
        default_ls = ""
        default_proj = ""
        for s in team_sessions:
            if s.get("ls_address"):
                default_ls = str(s["ls_address"]).strip()
                default_proj = str(s.get("project_id") or "").strip()
                break

        # 1. Active persistent threads (active-threads.json)
        threads = _coord_threads._read_registry(bus_dir, team)
        for tkey, entry in sorted(threads.items()):
            if entry.get("status") != "active":
                continue
            target_id = f"thread:{tkey}"
            ping_key = f"{team}:{target_id}"
            last_act = max(
                float(entry.get("last_heartbeat") or 0.0),
                float(entry.get("created_at") or 0.0),
                float(last_pings.get(ping_key, 0.0)),
            )
            if last_act <= 0.0 or (current_ts - last_act) < stale_after_seconds:
                continue
            provider = str(entry.get("provider") or "antigravity").strip() or "antigravity"
            prompt = build_stale_session_prompt(
                team, target_id=target_id, provider=provider, stale_hours=stale_hours, thread_key=tkey
            )
            res = _deliver_stale_ping(
                bus_dir,
                team=team,
                target_id=target_id,
                provider=provider,
                prompt=prompt,
                conversation_id=str(entry.get("conversation_id") or ""),
                ls_address=default_ls,
                project_id=default_proj,
                to_agent=str(entry.get("to_agent") or ""),
                thread_key=tkey,
                dry_run=dry_run,
                http_post=http_post,
                current_ts=current_ts,
            )
            if res.get("pinged") or res.get("deduped"):
                last_pings[ping_key] = current_ts
                _coord_threads.touch_thread_heartbeat(bus_dir, team=team, thread_key=tkey, now=current_ts)
                state_dirty = True
            results.append(res)

        # 2. Provider sessions (active-session.json & active-sessions.json across all providers)
        for idx, sess in enumerate(team_sessions):
            provider = str(sess.get("provider") or ("antigravity" if sess.get("ls_address") else "unknown")).strip()
            sess_id = str(sess.get("conversation_id") or sess.get("session_id") or f"idx-{idx}").strip()
            target_id = f"session:{provider}:{sess_id}"
            ping_key = f"{team}:{target_id}"
            explicit_ts = max(
                _parse_ts_epoch(sess.get("last_activity_ts")),
                _parse_ts_epoch(sess.get("updated_at")),
                _parse_ts_epoch(sess.get("ts")),
            )
            base_act = explicit_ts if explicit_ts > 0.0 else float(sess.get("_mtime") or 0.0)
            last_act = max(base_act, float(last_pings.get(ping_key, 0.0)))
            if last_act <= 0.0 or (current_ts - last_act) < stale_after_seconds:
                continue
            prompt = build_stale_session_prompt(
                team, target_id=target_id, provider=provider, stale_hours=stale_hours
            )
            res = _deliver_stale_ping(
                bus_dir,
                team=team,
                target_id=target_id,
                provider=provider,
                prompt=prompt,
                conversation_id=str(sess.get("conversation_id") or ""),
                ls_address=str(sess.get("ls_address") or default_ls),
                project_id=str(sess.get("project_id") or default_proj),
                dry_run=dry_run,
                http_post=http_post,
                current_ts=current_ts,
            )
            if res.get("pinged") or res.get("deduped"):
                last_pings[ping_key] = current_ts
                state_dirty = True
            results.append(res)

        # 3. Aging messages across new/ and cur/ (all providers)
        for bucket in ("new", "cur"):
            bdir = bus_dir / team / bucket
            if not bdir.is_dir() or bdir.is_symlink():
                continue
            for mpath in sorted(bdir.glob("*.json")):
                if mpath.is_symlink():
                    continue
                try:
                    env = _coord_bus._read_bus_json(mpath)
                except (OSError, ValueError) as exc:
                    _LOG.debug("skipping unreadable envelope during stale sweep %s: %s", mpath, exc)
                    continue
                if str(env.get("from") or "") == "coord-watchdog":
                    continue
                msg_id = str(env.get("id") or mpath.stem)
                target_id = f"msg:{msg_id}"
                ping_key = f"{team}:{target_id}"
                last_act = max(
                    _parse_ts_epoch(env.get("claimed_at")),
                    _parse_ts_epoch(env.get("last_nack_at")),
                    _parse_ts_epoch(env.get("ts")),
                    float(last_pings.get(ping_key, 0.0)),
                )
                if last_act <= 0.0 or (current_ts - last_act) < stale_after_seconds:
                    continue
                provider = str(env.get("provider") or ("antigravity" if default_ls else "bus")).strip()
                tkey = _coord_threads.resolve_thread_key(env)
                prompt = build_stale_session_prompt(
                    team, target_id=target_id, provider=provider, stale_hours=stale_hours, thread_key=tkey
                )
                res = _deliver_stale_ping(
                    bus_dir,
                    team=team,
                    target_id=target_id,
                    provider=provider,
                    prompt=prompt,
                    ls_address=default_ls,
                    project_id=default_proj,
                    to_agent=str(env.get("to_agent") or ""),
                    thread_key=tkey,
                    dry_run=dry_run,
                    http_post=http_post,
                    current_ts=current_ts,
                )
                if res.get("pinged") or res.get("deduped"):
                    last_pings[ping_key] = current_ts
                    state_dirty = True
                results.append(res)

    if not dry_run and (state_dirty or state["last_sweep_ts"] == 0.0):
        state["last_sweep_ts"] = current_ts
        state["last_ping_ts"] = last_pings
        _write_watchdog_state(bus_dir, state)

    return results


def find_antigravity_transcript(conversation_id: str, *, brain_dir: Path | None = None) -> str:
    """Return a ``~/``-normalized path to a conversation's ``transcript.jsonl`` if present, else ``""``."""
    cid = (conversation_id or "").strip()
    if not cid or ".." in cid or "/" in cid or "\\" in cid or not _SAFE_CONV_ID_RE.fullmatch(cid):
        return ""
    base = (brain_dir or (Path.home() / ".gemini" / "antigravity" / "brain")).expanduser()
    if base.is_symlink() or not base.is_dir():
        return ""
    candidate = base / cid / ".system_generated" / "logs" / "transcript.jsonl"
    if candidate.is_symlink() or not candidate.is_file():
        return ""
    try:
        rel = candidate.resolve().relative_to(Path.home().resolve())
        return f"~/{rel.as_posix()}"
    except ValueError:
        return str(candidate)


def build_context_anchored_stale_prompt(
    team: str,
    *,
    item: dict[str, Any],
    stale_hours: float = 3.0,
) -> str:
    """Return a C-4-safe stale-work prompt anchored to verified durable repo/bus/transcript metadata."""
    hrs = f"{stale_hours:g}"
    kind = str(item.get("kind") or "stalled_work")
    severity = str(item.get("severity") or "medium")
    anchors: list[str] = []
    if item.get("workspace_rel"):
        anchors.append(f"- workspace: {item['workspace_rel']}")
    if item.get("branch"):
        anchors.append(f"- branch: {item['branch']}")
    if item.get("dirty_count"):
        anchors.append(f"- dirty_files: {item['dirty_count']}")
    if item.get("pr_number"):
        pr_url = f" ({item['pr_url']})" if item.get("pr_url") else ""
        anchors.append(f"- conflicting_pr: #{item['pr_number']}{pr_url}")
    if item.get("thread_key"):
        anchors.append(f"- thread_key: {item['thread_key']}")
    if item.get("msg_id"):
        anchors.append(f"- pending_msg_id: {item['msg_id']} (bucket: {item.get('bucket') or 'new'})")
    if item.get("transcript_path"):
        anchors.append(f"- prior_transcript: {item['transcript_path']}")
    anchor_block = "\n".join(anchors) if anchors else "- (no additional durable anchors)"
    return (
        f"Stale-work triage for team {team} (kind: {kind}, severity: {severity}, inactive >= {hrs}h):\n"
        f"Durable anchors:\n{anchor_block}\n"
        "Instructions:\n"
        "1) Investigate to update your understanding of the current context using the durable anchors above.\n"
        "2) Check the agentteams-coord message bus (coord_inbox / coord_claim) for pending messages on this thread.\n"
        "3) Recommend concise next steps according to your findings, or close out and retire the thread (coord_ack) if work is complete."
    )


def run_three_stage_stale_triage(
    bus_dir: Path,
    team_roots: dict[str, Path],
    *,
    stale_after_seconds: float = DEFAULT_STALE_SESSION_SECONDS,
    wakeup_cooldown_seconds: float = DEFAULT_STALE_WAKEUP_COOLDOWN_SECONDS,
    auto_retire: bool = True,
    archive_conversations: bool = False,
    check_prs: bool = False,
    dry_run: bool = True,
    fallback_runner: list[str] | None = None,
    fallback_max_concurrent: int = _coord_fallback_runner.DEFAULT_FALLBACK_MAX_CONCURRENT,
    fallback_popen: Callable[..., Any] | None = None,
    http_post: Callable[[str, dict[str, str], dict[str, Any]], tuple[int, dict[str, Any]]] | None = None,
    brain_dir: Path | None = None,
    now: float | None = None,
) -> dict[str, Any]:
    """Execute Stage 1 deterministic triage, Stage 2 digest refresh, and Stage 3 targeted context-anchored wakeups."""
    current_ts = time.time() if now is None else float(now)
    digest = _coord_stale_triage.run_deterministic_triage(
        bus_dir,
        team_roots,
        stale_after_seconds=stale_after_seconds,
        auto_retire=auto_retire,
        archive_conversations=archive_conversations,
        check_prs=check_prs,
        dry_run=dry_run,
        write_digest=not dry_run,
        http_post=http_post,
        now=current_ts,
    )
    state = _read_watchdog_state(bus_dir)
    last_pings: dict[str, float] = state["last_ping_ts"]
    stale_hours = round(stale_after_seconds / 3600.0, 2)
    wakeups: list[dict[str, Any]] = []
    state_dirty = False

    for item in digest.get("stalled_items", []):
        team = str(item.get("team") or "").strip()
        if not team:
            continue
        kind = str(item.get("kind") or "stalled")
        anchor_id = str(item.get("msg_id") or item.get("thread_key") or item.get("pr_number") or item.get("branch") or "repo")
        ping_key = f"triage:{team}:{kind}:{anchor_id}"
        last_ts = float(last_pings.get(ping_key, 0.0))
        if last_ts > 0.0 and (current_ts - last_ts) < wakeup_cooldown_seconds:
            continue
        enriched = dict(item)
        conv_id = str(item.get("conversation_id") or "").strip()
        if conv_id:
            tpath = find_antigravity_transcript(conv_id, brain_dir=brain_dir)
            if tpath:
                enriched["transcript_path"] = tpath
        prompt = build_context_anchored_stale_prompt(team, item=enriched, stale_hours=stale_hours)
        ws = team_roots.get(team)
        if dry_run:
            wakeups.append(
                {
                    "team": team,
                    "action": "stale-triage-wakeup",
                    "kind": kind,
                    "anchor": anchor_id,
                    "pinged": False,
                    "dry_run": True,
                    "prompt": prompt,
                }
            )
            continue
        resolved_cmd = _coord_fallback_runner.resolve_fallback_runner(fallback_runner) if fallback_runner else None
        if resolved_cmd and ws is not None and ws.is_dir():
            fb = _coord_fallback_runner.spawn_headless_fallback(
                bus_dir,
                team=team,
                workspace_root=ws,
                msg_id=f"stale-{kind}-{anchor_id}",
                prompt=prompt,
                runner_cmd=resolved_cmd,
                to_agent=str(item.get("to_agent") or "orchestrator"),
                dry_run=False,
                max_concurrent=fallback_max_concurrent,
                popen_fn=fallback_popen,
                now=current_ts,
            )
            if fb.get("woken"):
                last_pings[ping_key] = current_ts
                state_dirty = True
            wakeups.append({"kind": kind, "anchor": anchor_id, **fb})
        else:
            res = _deliver_stale_ping(
                bus_dir,
                team=team,
                target_id=f"{kind}:{anchor_id}",
                provider="antigravity",
                prompt=prompt,
                conversation_id=conv_id,
                to_agent=str(item.get("to_agent") or ""),
                thread_key=str(item.get("thread_key") or ""),
                dry_run=False,
                http_post=http_post,
                current_ts=current_ts,
            )
            if res.get("pinged") or res.get("deduped"):
                last_pings[ping_key] = current_ts
                state_dirty = True
            wakeups.append({"kind": kind, "anchor": anchor_id, **res})

    if not dry_run and (state_dirty or state["last_sweep_ts"] == 0.0):
        state["last_sweep_ts"] = current_ts
        state["last_ping_ts"] = last_pings
        _write_watchdog_state(bus_dir, state)

    return {"digest": digest, "wakeups": wakeups}


def maybe_run_stale_sweep(
    bus_dir: Path,
    team_roots: dict[str, Path],
    *,
    stale_after_seconds: float = DEFAULT_STALE_SESSION_SECONDS,
    sweep_interval_seconds: float = DEFAULT_STALE_SWEEP_INTERVAL_SECONDS,
    dry_run: bool = True,
    triage_mode: bool = False,
    archive_conversations: bool = False,
    fallback_runner: list[str] | None = None,
    fallback_max_concurrent: int = _coord_fallback_runner.DEFAULT_FALLBACK_MAX_CONCURRENT,
    fallback_popen: Callable[..., Any] | None = None,
    http_post: Callable[[str, dict[str, str], dict[str, Any]], tuple[int, dict[str, Any]]] | None = None,
    now: float | None = None,
) -> list[dict[str, Any]]:
    """Run stale-session sweep (or 3-stage deterministic triage when *triage_mode=True*) every *sweep_interval_seconds*."""
    current_ts = time.time() if now is None else float(now)
    state = _read_watchdog_state(bus_dir)
    last_sweep = float(state.get("last_sweep_ts") or 0.0)
    if last_sweep > 0.0 and (current_ts - last_sweep) < sweep_interval_seconds:
        return []
    if triage_mode:
        out = run_three_stage_stale_triage(
            bus_dir,
            team_roots,
            stale_after_seconds=stale_after_seconds,
            auto_retire=True,
            archive_conversations=archive_conversations,
            check_prs=False,
            dry_run=dry_run,
            fallback_runner=fallback_runner,
            fallback_max_concurrent=fallback_max_concurrent,
            fallback_popen=fallback_popen,
            http_post=http_post,
            now=current_ts,
        )
        return list(out.get("wakeups") or [])
    res = sweep_stale_sessions(
        bus_dir,
        team_roots,
        stale_after_seconds=stale_after_seconds,
        dry_run=dry_run,
        http_post=http_post,
        now=current_ts,
    )
    if not dry_run:
        refreshed = _read_watchdog_state(bus_dir)
        refreshed["last_sweep_ts"] = current_ts
        _write_watchdog_state(bus_dir, refreshed)
    return res
