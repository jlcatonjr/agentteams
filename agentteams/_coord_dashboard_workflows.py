"""_coord_dashboard_workflows.py — Workflow conversations scanner, graph builder & overlay UI for ``coord_dashboard``.

Carved into an internal helper so ``agentteams/coord_dashboard.py`` stays under the CH-07 1000-line ceiling.
Implements all 12 ``@security``, ``@adversarial``, and ``ux-auditor`` mitigations:
1. Loopback ``Host`` header DNS-rebinding guard (`403` on mismatched ``Host``).
2. Strict ``correlation_id`` and ``team`` validation (`400` static JSON error with zero raw-input reflection).
3. ``<iframe sandbox="allow-scripts">`` origin isolation (never ``allow-same-origin``).
4. Tightened CSP + ``X-Content-Type-Options: nosniff`` + ``Cache-Control: no-store``.
5. Metadata-only default for PQ-encrypted envelopes (opt-in ``decrypt_workflows=True`` in-memory only).
6. Bounded 15s thread-safe TTL scan (`max_done_days=14`, `max_envelopes=500/team`, `max_nodes=250`).
7. ``msg_id`` deduplication across Maildir/bus.db buckets with precedence ``dlq > cur > new > done``.
8. Fallback grouping ``unthreaded-<msg_id>`` for envelopes lacking ``correlation_id`` / ``handoff_id``.
9. Full-page overlay (`min(92vw, 1560px) x 88vh`), dimmed backdrop (`mousedown === mouseup` click-off),
   3-step ``Esc`` cascade (`postMessage({type: "comm-graph:escape"})`), and paused background auto-refresh.
10. ``Fleet Queues`` per-repo ``Workflows`` pill (`0` muted, `1` direct overlay, `>1` repo-filtered tab).
11. In-overlay repo-scoped Workflow Switcher ``<select>``.
12. Filtered empty state with one-click ``Show all teams`` reset.
"""

from __future__ import annotations

import collections
from datetime import datetime, timezone
import html
import json
import logging
from pathlib import Path
import re
import threading
import time
from typing import Any
from urllib.parse import parse_qs

from agentteams import _coord_backend, _coord_bus, _coord_threads
from agentteams._coord_backend import MaildirBackend
from agentteams._coord_team_discovery import load_team_roots_file
from agentteams.comm_graph import render_viewer_html

_LOG = logging.getLogger(__name__)

BUCKET_PRECEDENCE: dict[str, int] = {"dlq": 4, "cur": 3, "new": 2, "done": 1}
CACHE_TTL_SECONDS: float = 15.0
MAX_DONE_DAYS: int = 14
MAX_ENVELOPES_PER_TEAM: int = 500
MAX_GRAPH_NODES: int = 250

VIEWER_CSP: str = (
    "default-src 'self' 'unsafe-inline'; "
    "frame-ancestors 'self'; "
    "object-src 'none'; "
    "base-uri 'none'; "
    "connect-src 'none'; "
    "form-action 'none'"
)
DASHBOARD_CSP: str = "frame-ancestors 'none'"

_SAFE_KEY_RE = _coord_threads._SAFE_KEY_RE
_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,120}$")
_HOME_PATH_RE = re.compile(r"(?:/Users/[A-Za-z0-9._-]+/|/home/[A-Za-z0-9._-]+/)")

_CACHE_LOCK = threading.Lock()
_WORKFLOW_CACHE: dict[tuple[str, str], tuple[float, dict[str, Any]]] = {}


def clear_workflow_cache() -> None:
    """Clear the 15-second in-memory workflow scan cache (used in deterministic tests)."""
    with _CACHE_LOCK:
        _WORKFLOW_CACHE.clear()


def scrub_home_paths(text: Any) -> str:
    """Scrub raw macOS/Linux home directory prefixes to ``~/`` (Rule S-8)."""
    return _HOME_PATH_RE.sub("~/", str(text or ""))


def check_loopback_host(host_header: str | None, actual_port: int) -> bool:
    """Return ``True`` only when *host_header* matches loopback ``127.0.0.1:<port>`` or ``localhost:<port>``."""
    allowed = {f"127.0.0.1:{int(actual_port)}", f"localhost:{int(actual_port)}"}
    return (host_header or "").strip().lower() in allowed


def _parse_ts(raw: str) -> float:
    s = str(raw or "").strip()
    if not s:
        return 0.0
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def _fmt_age(seconds: float) -> str:
    s = max(0, int(seconds))
    if s < 60:
        return f"{s}s"
    if s < 3600:
        return f"{s // 60}m"
    if s < 86400:
        return f"{s // 3600}h{(s % 3600) // 60:02d}m"
    return f"{s // 86400}d{(s % 86400) // 3600:02d}h"


def _is_encrypted_envelope(env: dict[str, Any]) -> bool:
    if isinstance(env.get("encryption"), dict):
        return True
    try:
        if int(env.get("enc_version") or 0) >= 1:
            return True
    except (TypeError, ValueError):
        _LOG.debug("workflow: non-integer enc_version on %s", env.get("id"))
    return str(env.get("subject") or "").strip() == "[encrypted]" or bool(env.get("encrypted"))


def _resolve_workflow_id(env: dict[str, Any], msg_id: str) -> tuple[str, bool]:
    key = _coord_threads.resolve_thread_key(env)
    if key:
        return key, False
    safe_id = re.sub(r"[^A-Za-z0-9._-]", "-", msg_id).strip("._-")[:120] or "unknown"
    if not safe_id[0].isalnum():
        safe_id = f"m{safe_id}"[:120]
    return f"unthreaded-{safe_id}", True


def _extract_artifacts(env: dict[str, Any]) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    top_path = scrub_home_paths(env.get("artifact_path") or "").strip()
    top_sha = str(env.get("artifact_sha256") or "").strip()
    if top_path:
        out.append((top_path, top_sha))
    raw_list = env.get("artifacts")
    if isinstance(raw_list, list):
        for item in raw_list:
            if isinstance(item, dict):
                p = scrub_home_paths(item.get("path") or item.get("artifact_path") or "").strip()
                sha = str(item.get("sha256") or item.get("artifact_sha256") or "").strip()
                if p and (p, sha) not in out:
                    out.append((p, sha))
    return out


def _try_decrypt_in_memory(
    env: dict[str, Any],
    *,
    team_candidates: list[str],
    keyring_dir: Path | None,
) -> tuple[str, str, bool]:
    """Attempt local in-memory PQ decryption without writing plaintext to disk."""
    from agentteams import _coord_keyring

    kdir = keyring_dir or _coord_keyring.resolve_keyring_dir(None)
    for candidate in team_candidates:
        if not candidate or not _SLUG_RE.fullmatch(candidate):
            continue
        try:
            dec = _coord_bus.decrypt_envelope(env, keyring_dir=kdir, team=candidate, mode="optional")
            return (
                scrub_home_paths(dec.get("subject") or "(no subject)"),
                scrub_home_paths(dec.get("body") or ""),
                True,
            )
        except (OSError, ValueError, RuntimeError) as exc:
            _LOG.debug("workflow decrypt skipped for %s via %s: %s", env.get("id"), candidate, exc)
    return "Encrypted · Metadata Only", "", False


def collect_workflows(
    bus_dir: Path,
    teams_file: Path,
    *,
    force: bool = False,
    now: float | None = None,
) -> dict[str, Any]:
    """Scan *bus_dir* read-only with a 15s TTL cache, deduplicating ``msg_id`` (`dlq > cur > new > done`)."""
    bdir = Path(bus_dir).expanduser()
    tfile = Path(teams_file).expanduser()
    now_ts = time.time() if now is None else float(now)
    cache_key = (str(bdir), str(tfile))

    with _CACHE_LOCK:
        cached = _WORKFLOW_CACHE.get(cache_key)
        if not force and now is None and cached is not None and (now_ts - cached[0]) < CACHE_TTL_SECONDS:
            return cached[1]

    teams_map: dict[str, str] = {}
    if tfile.is_file() and not tfile.is_symlink():
        try:
            teams_map = {k: str(v) for k, v in load_team_roots_file(tfile, require_mode_0600=False).items()}
        except (OSError, ValueError) as exc:
            _LOG.debug("workflow: teams_file load skipped: %s", exc)
            teams_map = {}

    team_names = set(teams_map.keys())
    if bdir.is_dir() and not bdir.is_symlink():
        for entry in bdir.iterdir():
            if entry.is_dir() and not entry.name.startswith(".") and _SLUG_RE.fullmatch(entry.name):
                team_names.add(entry.name)

    use_bus_db = _coord_backend.bus_db_primary_selected()
    if use_bus_db:
        from agentteams._bus_db_ops import list_bus_db_teams

        for name in list_bus_db_teams(bdir):
            if _SLUG_RE.fullmatch(name):
                team_names.add(name)

    done_cutoff = now_ts - (MAX_DONE_DAYS * 86400.0)
    by_msg_id: dict[str, dict[str, Any]] = {}

    for team in sorted(team_names):
        seen_for_team = 0
        if use_bus_db:
            backend = _coord_backend.get_backend(bdir, team)
            for bucket in ("dlq", "cur", "new", "done"):
                try:
                    entries = (
                        [env for _, env in _coord_backend.pending_pairs(bdir, team)]
                        if bucket == "new"
                        else backend.read_bucket(bucket)
                    )
                except (OSError, ValueError, RuntimeError) as exc:
                    _LOG.debug("workflow: skipping %s/%s: %s", team, bucket, exc)
                    continue
                for env in entries:
                    if not isinstance(env, dict):
                        continue
                    msg_id = str(env.get("id") or "").strip()
                    if not msg_id:
                        continue
                    ts = _parse_ts(str(env.get("ts") or ""))
                    if bucket == "done" and ts > 0 and ts < done_cutoff:
                        continue
                    seen_for_team += 1
                    if seen_for_team > MAX_ENVELOPES_PER_TEAM:
                        break
                    rec = {"env": env, "bucket": bucket, "team_box": team, "ts": ts}
                    prev = by_msg_id.get(msg_id)
                    if prev is None or BUCKET_PRECEDENCE[bucket] > BUCKET_PRECEDENCE[prev["bucket"]]:
                        by_msg_id[msg_id] = rec
                if seen_for_team > MAX_ENVELOPES_PER_TEAM:
                    break
        else:
            for bucket in ("dlq", "cur", "new", "done"):
                bpath = MaildirBackend.bucket_dir(bdir, team, bucket)
                if not bpath.is_dir() or bpath.is_symlink():
                    continue
                for fpath in MaildirBackend.list_bucket_entries(bpath):
                    if seen_for_team >= MAX_ENVELOPES_PER_TEAM:
                        break
                    try:
                        raw_text = fpath.read_text(encoding="utf-8")
                        env = json.loads(raw_text)
                        mtime = fpath.stat().st_mtime
                    except (FileNotFoundError, OSError, ValueError) as exc:
                        _LOG.debug("workflow: skipping transient/unreadable %s: %s", fpath.name, exc)
                        continue
                    if not isinstance(env, dict):
                        continue
                    msg_id = str(env.get("id") or fpath.stem).strip()
                    if not msg_id:
                        continue
                    ts = _parse_ts(str(env.get("ts") or "")) or mtime
                    if bucket == "done" and ts < done_cutoff:
                        continue
                    seen_for_team += 1
                    rec = {"env": env, "bucket": bucket, "team_box": team, "ts": ts}
                    prev = by_msg_id.get(msg_id)
                    if prev is None or BUCKET_PRECEDENCE[bucket] > BUCKET_PRECEDENCE[prev["bucket"]]:
                        by_msg_id[msg_id] = rec

    wf_map: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    wf_unthreaded: dict[str, bool] = {}
    for msg_id, rec in by_msg_id.items():
        wf_id, is_unthreaded = _resolve_workflow_id(rec["env"], msg_id)
        wf_map[wf_id].append(rec)
        wf_unthreaded[wf_id] = is_unthreaded

    workflows: list[dict[str, Any]] = []
    team_wf_counts: collections.Counter[str] = collections.Counter()
    team_wf_first: dict[str, str] = {}

    for wf_id, recs in wf_map.items():
        recs.sort(key=lambda r: (r["ts"], str(r["env"].get("id") or "")))
        participants: list[str] = []
        buckets: collections.Counter[str] = collections.Counter()
        encrypted_any = False
        latest_status = "open"
        for r in recs:
            env = r["env"]
            buckets[r["bucket"]] += 1
            for side in (env.get("from"), env.get("to"), r["team_box"]):
                s = str(side or "").strip()
                if s and _SLUG_RE.fullmatch(s) and s not in participants:
                    participants.append(s)
            if _is_encrypted_envelope(env):
                encrypted_any = True
            if env.get("status"):
                latest_status = str(env["status"])
        last_ts = recs[-1]["ts"] if recs else 0.0
        age_sec = max(0.0, now_ts - last_ts) if last_ts else 0.0
        has_graph = any(isinstance(r.get("env"), dict) and str(r["env"].get("id") or "").strip() for r in recs) and bool(participants)
        workflows.append(
            {
                "workflow_id": wf_id,
                "unthreaded": wf_unthreaded[wf_id],
                "teams": participants,
                "message_count": len(recs),
                "has_graph": has_graph,
                "new": buckets["new"],
                "cur": buckets["cur"],
                "done": buckets["done"],
                "dlq": buckets["dlq"],
                "status": "blocked" if buckets["dlq"] > 0 else latest_status,
                "encrypted": encrypted_any,
                "last_ts": last_ts,
                "age_seconds": int(age_sec) if last_ts else None,
                "age": _fmt_age(age_sec) if last_ts else "-",
                "records": recs,
            }
        )

    workflows.sort(key=lambda w: (-w["new"] - w["cur"] - w["dlq"], -w["last_ts"], w["workflow_id"]))
    for w in workflows:
        if w["unthreaded"]:
            continue
        for t in w["teams"]:
            team_wf_counts[t] += 1
            team_wf_first.setdefault(t, w["workflow_id"])

    team_summary: dict[str, dict[str, Any]] = {
        t: {
            "workflow_count": int(team_wf_counts[t]),
            "first_workflow_id": team_wf_first.get(t, ""),
        }
        for t in sorted(team_names)
    }
    result = {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "team_summary": team_summary,
        "workflows": workflows,
        "by_id": {w["workflow_id"]: w for w in workflows},
        "registered_teams": set(team_names),
    }
    if now is None:
        with _CACHE_LOCK:
            _WORKFLOW_CACHE[cache_key] = (now_ts, result)
    return result


def build_workflow_graph(
    wf: dict[str, Any],
    *,
    decrypt_workflows: bool = False,
    keyring_dir: Path | None = None,
) -> dict[str, Any]:
    """Project a workflow record into a validated ``agent-comm-graph/v1`` dataset (`max_nodes=250`)."""
    wf_id = str(wf["workflow_id"])
    total_records = len(wf["records"])
    recs = wf["records"][:MAX_GRAPH_NODES]
    truncated = total_records > len(recs)
    teams = list(wf["teams"]) or ["unknown"]
    lanes = [
        {
            "id": t,
            "label": t,
            "sub": "Coordinating Team",
            "y": 78 + idx * 126,
        }
        for idx, t in enumerate(teams)
    ]
    lane_set = {lane["id"] for lane in lanes}

    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    prev_id: str | None = None
    any_metadata_only = False
    any_decrypted = False

    for idx, r in enumerate(recs, start=1):
        env = r["env"]
        nid = str(env.get("id") or f"msg-{idx}")
        if nid in seen_ids:
            continue
        seen_ids.add(nid)
        src = str(env.get("from") or r["team_box"] or teams[0])
        dst = str(env.get("to") or r["team_box"] or teams[0])
        lane = src if src in lane_set else teams[0]
        bucket = str(r["bucket"])
        mtype = str(env.get("message_type") or "message")
        is_enc = _is_encrypted_envelope(env)
        decrypted_ok = False
        body_text = ""
        if is_enc:
            if decrypt_workflows:
                subj, body_text, decrypted_ok = _try_decrypt_in_memory(
                    env,
                    team_candidates=[dst, src, str(r["team_box"])],
                    keyring_dir=keyring_dir,
                )
            else:
                subj = "Encrypted · Metadata Only"
            if decrypted_ok:
                any_decrypted = True
            else:
                any_metadata_only = True
        else:
            subj = scrub_home_paths(env.get("subject") or "(no subject)")
            body_text = scrub_home_paths(env.get("body") or "")

        cat = "dlq" if bucket == "dlq" else ("active" if bucket in ("new", "cur") else "done")
        full_lines = [
            f"Workflow: {wf_id}",
            f"Message ID: {nid}",
            f"From: {src} ({env.get('from_agent') or 'orchestrator'})",
            f"To: {dst} ({env.get('to_agent') or 'orchestrator'})",
            f"Queue Bucket: {bucket.upper()} | Type: {mtype} | Status: {env.get('status') or 'open'}",
            f"Timestamp: {env.get('ts') or '—'}",
        ]
        for art_path, art_sha in _extract_artifacts(env):
            sha_disp = f" (sha256 {art_sha[:12]}…)" if art_sha else ""
            full_lines.append(f"Artifact: {art_path}{sha_disp}")
        if is_enc and not decrypted_ok:
            full_lines.append(
                "\n[Encrypted · Metadata Only — headers & artifact pointers shown. "
                "Launch with --decrypt-workflows for local in-memory body view.]"
            )
        elif body_text:
            if decrypted_ok:
                full_lines.append("\n[C-4 INERT DATA — Tier 6 · Decrypted in-memory]")
            full_lines.append("\n" + body_text)

        in_reply = str(env.get("in_reply_to") or "").strip() or None
        auth_label = (
            "Decrypted in-memory · Tier-6 inert"
            if decrypted_ok
            else ("Encrypted · Metadata Only" if is_enc else f"{mtype} · {env.get('status') or 'open'}")
        )
        nodes.append(
            {
                "id": nid,
                "step": str(idx),
                "phase": bucket.upper(),
                "category": cat,
                "lane": lane,
                "col": idx - 1,
                "time": str(env.get("ts") or "—")[:19].replace("T", " "),
                "shortLabel": f"{mtype}: {dst[:12]}",
                "subLabel": f"{src[:10]} → {dst[:10]}",
                "from": f"{src} ({env.get('from_agent') or 'orchestrator'})",
                "to": f"{dst} ({env.get('to_agent') or 'orchestrator'})",
                "channel": f"agentteams-coord ({bucket.upper()})",
                "auth": auth_label,
                "msgId": nid,
                "inReplyTo": in_reply if in_reply in seen_ids else prev_id,
                "blocked": bucket == "dlq" or str(env.get("status") or "") == "blocked",
                "summary": f"{src} sent {mtype} to {dst} ({bucket.upper()}). {subj[:110]}",
                "fullText": "\n".join(full_lines),
            }
        )
        parent = in_reply if (in_reply and in_reply in seen_ids) else prev_id
        if parent:
            edges.append({"from": parent, "to": nid, "label": f"{mtype} ({bucket})"[:18]})
        prev_id = nid

    active_ids = [n["id"] for n in nodes if n["category"] == "active"]
    dlq_ids = [n["id"] for n in nodes if n["category"] == "dlq"]
    done_ids = [n["id"] for n in nodes if n["category"] == "done"]

    groups: list[dict[str, Any]] = []
    if active_ids:
        groups.append(
            {
                "id": "active-hops",
                "kind": "call-and-response",
                "kindLabel": "Active / Pending Hops",
                "title": f"In-Flight Messages ({len(active_ids)} nodes)",
                "nodeIds": active_ids,
                "summary": "Messages currently waiting in new or claimed queues across participating teams.",
                "takeaway": "Inspect these nodes first to see which team holds the active handoff.",
            }
        )
    if dlq_ids:
        groups.append(
            {
                "id": "dlq-escalations",
                "kind": "retry-cluster",
                "kindLabel": "Blocked / DLQ Escalation",
                "title": f"Dead-Letter or Blocked Messages ({len(dlq_ids)} nodes)",
                "nodeIds": dlq_ids,
                "summary": "Messages that bounced or hit a blocked state and require operator triage.",
                "takeaway": "Resolve or re-enqueue blocked hops before the workflow can close.",
            }
        )
    if done_ids:
        groups.append(
            {
                "id": "completed-hops",
                "kind": "call-and-response",
                "kindLabel": "Request–Response Exchange",
                "title": f"Completed Exchanges ({len(done_ids)} nodes)",
                "nodeIds": done_ids,
                "summary": "Acknowledged messages forming the completed audit trail of this workflow.",
                "takeaway": "Shows how handoffs progressed across repositories up to the latest step.",
            }
        )

    mode_badge = (
        "Encrypted · Metadata Only"
        if any_metadata_only
        else ("Decrypted (In-Memory)" if any_decrypted else "Plaintext")
    )
    trunc_note = f" (capped at {MAX_GRAPH_NODES}/{total_records})" if truncated else ""
    overview = (
        f"Cross-repository workflow involving {len(teams)} team(s) ({', '.join(teams[:4])}) "
        f"across {len(nodes)} recorded messages{trunc_note} "
        f"({len(active_ids)} active, {len(done_ids)} completed, {len(dlq_ids)} DLQ)."
    )
    badges = [
        {"label": "Messages", "value": str(len(nodes))},
        {"label": "Active", "value": str(len(active_ids))},
        {"label": "Done", "value": str(len(done_ids))},
        {"label": "Mode", "value": mode_badge},
    ]
    if truncated:
        badges.append({"label": "Cap", "value": f"{MAX_GRAPH_NODES}/{total_records}"})

    return {
        "schema": "agent-comm-graph/v1",
        "id": wf_id,
        "title": f"Workflow · {wf_id}",
        "subtitle": (
            f"Live read-only view · {len(nodes)} messages{trunc_note} · {len(teams)} teams"
            + (f" · {mode_badge}" if wf["encrypted"] else "")
        ),
        "provenance": {
            "model": "agentteams-coord live bus (read-only)",
            "arm": mode_badge,
            "seed": str(wf["status"]),
            "opsec_status": "clean",
        },
        "badges": badges,
        "categories": [
            {"id": "active", "label": "Active (NEW / CUR)", "color": "var(--chart-3)"},
            {"id": "done", "label": "Completed (DONE)", "color": "var(--chart-2)"},
            {"id": "dlq", "label": "Blocked / DLQ", "color": "var(--error)"},
        ],
        "lanes": lanes,
        "nodes": nodes,
        "edges": edges,
        "agentRoles": [
            {
                "color": "var(--chart-1)",
                "title": t,
                "desc": f"Participating repository team in workflow {wf_id}.",
            }
            for t in teams[:6]
        ],
        "interpretation": {
            "overview": overview,
            "emergentDynamics": [
                f"Traffic flows across {len(teams)} team lane(s) with {len(active_ids)} message(s) awaiting terminal closure.",
                "Encrypted envelopes display verified headers and artifact pointers by default without exposing private keys.",
            ],
            "chapters": [
                {
                    "id": "all-messages",
                    "title": f"Full Workflow Timeline ({len(nodes)} Messages)",
                    "nodeIds": [n["id"] for n in nodes],
                    "summary": f"Chronological sequence of all {len(nodes)} deduplicated messages recorded for this workflow.",
                }
            ],
            "groups": groups,
        },
    }


def handle_workflow_get(
    path: str,
    query_string: str,
    *,
    bus_dir: Path,
    teams_file: Path,
    decrypt_workflows: bool = False,
    keyring_dir: Path | None = None,
) -> tuple[int, bytes, str, dict[str, str]] | None:
    """Handle workflow API/viewer GET routes; return ``(status, body, content_type, extra_headers)`` or ``None``."""
    if path not in ("/api/workflows", "/api/workflows/graph", "/workflows/view"):
        return None

    qs = parse_qs(query_string)
    data = collect_workflows(bus_dir, teams_file)

    if path == "/api/workflows":
        team = (qs.get("team") or [""])[0].strip()
        if team and team not in data["registered_teams"]:
            return 400, b'{"error":"invalid team"}', "application/json; charset=utf-8", {}
        raw_unthreaded = (qs.get("unthreaded") or ["1"])[0].strip().lower()
        include_unthreaded = raw_unthreaded not in ("0", "false", "no")
        status_filter = (qs.get("status") or [""])[0].strip().lower()
        try:
            limit = min(200, max(1, int((qs.get("limit") or ["100"])[0])))
            offset = max(0, int((qs.get("offset") or ["0"])[0]))
        except ValueError:
            return 400, b'{"error":"invalid pagination"}', "application/json; charset=utf-8", {}

        wfs = [
            {k: v for k, v in w.items() if k != "records"}
            for w in data["workflows"]
            if (include_unthreaded or not w["unthreaded"])
            and (not team or team in w["teams"])
            and (not status_filter or str(w["status"]).lower() == status_filter)
        ]
        payload = {
            "generated_at": data["generated_at"],
            "teams": sorted(data["registered_teams"]),
            "team_summary": data["team_summary"],
            "decrypt_workflows": bool(decrypt_workflows),
            "total": len(wfs),
            "workflows": wfs[offset : offset + limit],
        }
        return 200, json.dumps(payload).encode("utf-8"), "application/json; charset=utf-8", {}

    cid = (qs.get("correlation_id") or [""])[0].strip()
    if not cid or ".." in cid or "/" in cid or "\\" in cid or not _SAFE_KEY_RE.fullmatch(cid):
        return 400, b'{"error":"invalid correlation_id"}', "application/json; charset=utf-8", {}

    wf = data["by_id"].get(cid)
    if wf is None:
        return 404, b'{"error":"workflow not found"}', "application/json; charset=utf-8", {}

    if not wf.get("has_graph", bool(wf.get("records"))):
        return 404, b'{"error":"no graph available"}', "application/json; charset=utf-8", {}
    try:
        graph = build_workflow_graph(wf, decrypt_workflows=decrypt_workflows, keyring_dir=keyring_dir)
        if path == "/api/workflows/graph":
            return 200, json.dumps(graph).encode("utf-8"), "application/json; charset=utf-8", {}
        html_out = render_viewer_html(
            [graph],
            viewer_title=f"Workflow · {cid}",
            app_heading="Workflow Communications Graph",
            dataset_label="Workflow:",
        )
    except (
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        IndexError,
        LookupError,
        ArithmeticError,
        AssertionError,
        RecursionError,
        RuntimeError,
        OSError,
    ) as exc:
        _LOG.warning("workflow view render failed for %s: %s", cid, exc)
        if path == "/api/workflows/graph":
            return 500, b'{"error":"graph render failed"}', "application/json; charset=utf-8", {}
        err_html = (
            "<!doctype html><html lang='en'><head><meta charset='utf-8'><title>Workflow Render Error</title></head>"
            "<body style='background:#0d1117;color:#e6edf3;font-family:sans-serif;padding:24px;'>"
            "<h1>Unable to render workflow graph</h1><p>An internal rendering error occurred.</p></body></html>"
        )
        return 500, err_html.encode("utf-8"), "text/html; charset=utf-8", {"Content-Security-Policy": VIEWER_CSP}
    return 200, html_out.encode("utf-8"), "text/html; charset=utf-8", {"Content-Security-Policy": VIEWER_CSP}


from agentteams._coord_dashboard_workflows_ui import (  # noqa: E402,F401
    QUEUE_THEAD_HTML,
    WORKFLOW_CSS,
    WORKFLOW_JS,
    WORKFLOW_OVERLAY_HTML,
    WORKFLOW_PANEL_HTML,
    render_workflow_cell_html,
    render_workflow_tab_button_html,
)
