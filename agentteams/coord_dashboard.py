"""coord_dashboard.py — First-party local web dashboard for ``agentteams-coord``.

Serves the Fleet Queue Dashboard over loopback HTTP (``http://127.0.0.1:8765/``)
with clickable ``TEAM`` buttons that focus or open any registered fleet repository
in the operator's currently active or last-used allowlisted IDE via ``POST /api/focus``.

Security invariants (``SEC-IM-MULTI-IDE-2026-12-14``):
- Loopback bind only (``127.0.0.1`` / ``localhost``).
- ``POST /api/focus`` requires allowlisted ``Host`` and ``Origin`` headers, a
  per-session random ``X-Coord-CSRF`` token (verified via ``hmac.compare_digest``),
  ``Content-Type: application/json``, canonical ``os.path.realpath`` equality against
  ``teams.json``, and an allowlisted ``ide`` slug (or ``"auto"`` / ``null``).
"""

from __future__ import annotations

import argparse
import hmac
import html
import json
import logging
import os
import secrets
import signal
import time
import webbrowser
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from agentteams import _coord_backend, _coord_bus, _coord_dashboard_ci, _coord_dashboard_workflows, _coord_stale_digest, coord_daemon
from agentteams._coord_backend import MaildirBackend
from agentteams._coord_team_discovery import default_teams_file, load_team_roots_file
from agentteams._ide_launcher import (
    IDE_REGISTRY,
    IDE_SLUGS,
    focus_or_open_workspace as _launcher_focus_or_open,
    validate_ide_override,
    validate_repo_path_chars,
)

_LOG = logging.getLogger(__name__)

DEFAULT_BUS_DIR = Path.home() / ".agentteams" / "bus"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
DEFAULT_REFRESH_SECONDS = 15
#: An unclaimed ``new/`` envelope older than this is flagged ``STALE`` (15 minutes).
DEFAULT_STALE_SECONDS = 900.0
#: Name released in 1.6.0 for the same default.
STALE_NEW_THRESHOLD_SECONDS: float = DEFAULT_STALE_SECONDS
PID_FILENAME = ".coord-dashboard.pid"
MAX_FOCUS_BODY_BYTES = 4096
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost"})


def _stop_existing_dashboard(bus_dir: Path) -> None:
    """Stop any previously running coord_dashboard instance recorded in PID_FILENAME."""
    pfile = bus_dir / PID_FILENAME
    if not pfile.is_file() or pfile.is_symlink():
        return
    try:
        old_pid = int(pfile.read_text(encoding="utf-8").strip())
    except (OSError, ValueError) as exc:
        _LOG.debug("unreadable dashboard pid file %s: %s", pfile, exc)
        return
    if old_pid <= 0 or old_pid == os.getpid():
        return
    try:
        os.kill(old_pid, signal.SIGTERM)
    except OSError as exc:
        _LOG.debug("previous dashboard pid %d not running: %s", old_pid, exc)
        return
    deadline = time.time() + 3.0
    while time.time() < deadline:
        try:
            os.kill(old_pid, 0)
            time.sleep(0.1)
        except OSError:
            break


def _write_dashboard_pid(bus_dir: Path) -> Path:
    bus_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    pfile = bus_dir / PID_FILENAME
    if pfile.is_symlink():
        raise ValueError(f"refusing symlink: {pfile}")
    pfile.write_text(f"{os.getpid()}\n", encoding="utf-8")
    if os.name == "posix":
        os.chmod(pfile, 0o600)
    return pfile


def _fmt_age(seconds: float | None) -> str:
    if seconds is None or seconds < 0:
        return "-"
    s = int(seconds)
    if s < 60:
        return f"{s}s"
    if s < 3600:
        return f"{s // 60}m{s % 60:02d}s"
    if s < 86400:
        return f"{s // 3600}h{(s % 3600) // 60:02d}m"
    return f"{s // 86400}d{(s % 86400) // 3600:02d}h"


#: How long after it was sent a message may stay out of ``STALE`` because it keeps being deferred.
MAX_DEFERRED_SECONDS: float = 24 * 3600.0


def _envelope_age_seconds(path: Path, now: float, *, envelope: dict[str, Any] | None = None) -> float:
    """Return how long ago the envelope at *path* was enqueued.

    The message id leads with its enqueue time (``YYYYmmddTHHMMSSZ-<hex>``), which is
    preferred over the file mtime: a claim that expires and is reclaimed rewrites the
    file, so the mtime would make a long-unhandled message look fresh.
    """
    try:
        enqueued = datetime.strptime(path.name[:16], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc).timestamp()
    except ValueError:
        if path.exists():
            enqueued = path.stat().st_mtime
        elif envelope is not None and envelope.get("ts"):
            enqueued = _coord_bus._parse_utc_iso(str(envelope["ts"]), "ts").timestamp()
        else:
            enqueued = path.stat().st_mtime
    return max(0.0, now - enqueued)


def _task_wait_seconds(path: Path, now: float, *, envelope: dict[str, Any] | None = None) -> float | None:
    """Return how long the envelope at *path* has waited for someone to act, or None if nobody needs to yet.

    An automatic ack reply reports on work rather than asking for it, so it does not wait, unless it
    reports ``blocked``, which the assigner has to resolve. A message deferred with ``not_before`` cannot
    be claimed until then, so its wait starts there, but only for :data:`MAX_DEFERRED_SECONDS` after it
    was sent: a task deferred again and again still surfaces. An envelope that cannot be read counts from its
    enqueue time, so a broken file still surfaces.
    """
    try:
        age = _envelope_age_seconds(path, now, envelope=envelope)
    except (OSError, ValueError):
        return None  # claimed since the directory was listed or invalid timestamp
    if envelope is None:
        try:
            envelope = _coord_bus._read_bus_json(path)
        except FileNotFoundError:
            return None
        except (OSError, ValueError):
            return age
    if _coord_bus.is_ack_reply_envelope(envelope) and envelope.get("status") != "blocked":
        return None
    raw = str(envelope.get("not_before") or "").strip()
    if not raw:
        return age
    try:
        since_due = now - _coord_bus._parse_utc_iso(raw, "not_before").timestamp()
    except (ValueError, OverflowError):
        return age
    if age > MAX_DEFERRED_SECONDS:
        return age
    return None if since_due < 0 else min(age, since_due)


def collect_snapshot(
    bus_dir: Path | None = None,
    teams_file: Path | None = None,
    *,
    stale_after_seconds: float = DEFAULT_STALE_SECONDS,
    now: float | None = None,
) -> dict[str, Any]:
    """Collect a read-only snapshot of all Maildir queues and daemon heartbeat.

    Args:
        bus_dir: Bus root directory (default ``~/.agentteams/bus``).
        teams_file: Team-to-repository map (default fleet ``teams.json``).
        stale_after_seconds: A team whose oldest unclaimed ``new/`` envelope is older
            than this is marked ``stale``. ``0`` or less turns the check off. Automatic
            ack replies waiting in ``new/`` do not count unless they report ``blocked``, and
            a message deferred with ``not_before`` is aged from that time.

    Returns:
        Dict with ``generated_at``, ``daemon``, ``stale_after_seconds``, ``totals``
        (including ``stale``) and one row per team (including ``oldest_new_seconds``
        and ``stale``).
    """
    bdir = (bus_dir or DEFAULT_BUS_DIR).expanduser()
    tfile = (teams_file or default_teams_file()).expanduser()
    now_ts = time.time() if now is None else now

    teams_map: dict[str, str] = {}
    if tfile.is_file() and not tfile.is_symlink():
        try:
            loaded = load_team_roots_file(tfile, require_mode_0600=False)
            teams_map = {k: str(v) for k, v in loaded.items()}
        except (OSError, ValueError) as exc:
            _LOG.debug("unreadable teams file %s: %s", tfile, exc)

    use_bus_db = _coord_backend.bus_db_primary_selected()
    team_names = set(teams_map.keys())
    if bdir.is_dir() and not bdir.is_symlink():
        for entry in bdir.iterdir():
            if entry.is_dir() and not entry.name.startswith("."):
                team_names.add(entry.name)
    if use_bus_db:
        from agentteams._bus_db_ops import list_bus_db_teams

        team_names |= list_bus_db_teams(bdir)

    rows: list[dict[str, Any]] = []
    totals = {"teams": 0, "mapped": 0, "new": 0, "cur": 0, "done": 0, "dlq": 0, "quarantine": 0, "stale": 0, "ci_executing": 0, "workflows": 0}
    ci_map = _coord_dashboard_ci.collect_team_local_ci({k: Path(v) for k, v in teams_map.items()})
    wf_scan = _coord_dashboard_workflows.collect_workflows(bdir, tfile, now=now)
    wf_summary = wf_scan["team_summary"]
    totals["workflows"] = sum(1 for w in wf_scan["workflows"] if not w["unthreaded"])
    for team in sorted(team_names):
        counts: dict[str, int] = {}
        oldest_new: float | None = None
        oldest_task: float | None = None
        if use_bus_db:
            backend = _coord_backend.get_backend(bdir, team)
            new_pairs = _coord_backend.pending_pairs(bdir, team)
            counts["new"] = len(new_pairs)
            if new_pairs:
                new_ages: list[float] = []
                for p, env in new_pairs:
                    try:
                        new_ages.append(_envelope_age_seconds(p, now_ts, envelope=env))
                    except (OSError, ValueError) as exc:
                        _LOG.debug("dashboard: skipping unreadable age for %s: %s", p.name, exc)
                oldest_new = max(new_ages) if new_ages else None
                task_ages = [w for w in (_task_wait_seconds(p, now_ts, envelope=env) for p, env in new_pairs) if w is not None]
                oldest_task = max(task_ages) if task_ages else None
            for sub in ("cur", "done", "dlq"):
                counts[sub] = len(backend.read_bucket(sub))
            qdir = MaildirBackend.bucket_dir(bdir, team, "quarantine")
            counts["quarantine"] = len(MaildirBackend.list_bucket_entries(qdir)) if (qdir.is_dir() and not qdir.is_symlink()) else 0
        else:
            for sub in ("new", "cur", "done", "dlq", "quarantine"):
                sdir = MaildirBackend.bucket_dir(bdir, team, sub)
                if sdir.is_dir() and not sdir.is_symlink():
                    files = MaildirBackend.list_bucket_entries(sdir)
                    counts[sub] = len(files)
                    if sub == "new" and files:
                        oldest_new = max(_envelope_age_seconds(p, now_ts) for p in files)
                        task_ages = [w for w in (_task_wait_seconds(p, now_ts) for p in files) if w is not None]
                        oldest_task = max(task_ages) if task_ages else None
                else:
                    counts[sub] = 0

        repo_path = teams_map.get(team, "")
        mapped = bool(repo_path)
        totals["teams"] += 1
        if mapped:
            totals["mapped"] += 1
        for k in ("new", "cur", "done", "dlq", "quarantine"):
            totals[k] += counts[k]
        stale = stale_after_seconds > 0 and oldest_task is not None and oldest_task > stale_after_seconds
        if stale:
            totals["stale"] += 1
        ci_info = ci_map.get(team) or {}
        ci_exec = int(ci_info.get("executing_count", 0))
        totals["ci_executing"] += ci_exec
        wf_info = wf_summary.get(team) or {}
        rows.append(
            {
                "team": team,
                "repo_path": repo_path,
                "mapped": mapped,
                "new": counts["new"],
                "oldest_new": _fmt_age(oldest_new),
                "oldest_new_seconds": None if oldest_new is None else int(oldest_new),
                "oldest_task_seconds": None if oldest_task is None else int(oldest_task),
                "stale": stale,
                "stale_new": stale,
                "cur": counts["cur"],
                "done": counts["done"],
                "dlq": counts["dlq"],
                "quarantine": counts["quarantine"],
                "ci_executing": ci_exec,
                "ci_tooltip": str(ci_info.get("tooltip") or f"{team}: 0 local CIs executing"),
                "workflow_count": int(wf_info.get("workflow_count", 0)),
                "first_workflow_id": str(wf_info.get("first_workflow_id", "")),
            }
        )

    daemon = coord_daemon.read_heartbeat(bdir)
    return {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "daemon": daemon,
        "stale_after_seconds": stale_after_seconds,
        "totals": totals,
        "teams": rows,
    }


def render_html(
    snap: dict[str, Any],
    *,
    refresh_sec: int = DEFAULT_REFRESH_SECONDS,
    server_url: str | None = None,
    csrf_token: str = "",
) -> str:
    """Render the Fleet Queue Dashboard HTML with clickable TEAM buttons and IDE selector."""
    resolved_url = server_url if server_url is not None else ("http://" + DEFAULT_HOST + ":" + str(DEFAULT_PORT) + "/")
    meta = f'<noscript><meta http-equiv="refresh" content="{int(refresh_sec)}"></noscript>' if refresh_sec > 0 else ""
    totals = snap["totals"]
    daemon = snap.get("daemon") or {}
    d_status = str(daemon.get("status") or "stopped").upper()
    d_pid = daemon.get("pid")
    d_age = daemon.get("age_seconds")
    d_cls = "badge-live" if d_status == "ALIVE" else ("badge-warn" if d_status == "STALE" else "badge-err")
    daemon_detail = f" · pid {d_pid} · {d_age}s ago" if d_pid else ""

    ide_options = ['<option value="auto">Auto (Active / Last Used)</option>']
    for slug in IDE_SLUGS:
        spec = IDE_REGISTRY[slug]
        ide_options.append(
            f'<option value="{html.escape(slug, quote=True)}">{html.escape(spec.display_name)}</option>'
        )

    stale_limit = _fmt_age(float(snap.get("stale_after_seconds") or DEFAULT_STALE_SECONDS))
    stale_total = int(totals.get("stale") or 0)
    ci_total = int(totals.get("ci_executing") or 0)
    stale_summary = (f' · <span class="badge-err">STALE: {stale_total}</span>' if stale_total else "") + (f' · <span class="badge-live">CI: {ci_total}</span>' if ci_total else "")

    trs: list[str] = []
    for row in snap["teams"]:
        team = str(row["team"])
        esc_team = html.escape(team, quote=True)
        active = "1" if (row["new"] > 0 or row["cur"] > 0 or int(row.get("ci_executing", 0)) > 0) else "0"
        if row["mapped"]:
            team_cell = (
                f'<button class="team-btn" data-team="{esc_team}" '
                f'onclick="focusTeam(this.dataset.team)" '
                f'title="Focus existing workspace for {esc_team} (or open in active/last-used IDE)">'
                f"{html.escape(team)}</button>"
            )
        else:
            team_cell = f'<span class="muted">{html.escape(team)}</span>'
        new_cls = "badge-warn" if row["new"] > 0 else "badge-ok"
        stale_badge = (
            f' <span class="badge-err" title="Unclaimed task for more than {html.escape(stale_limit, quote=True)}">STALE</span>'
            if row.get("stale")
            else ""
        )
        dlq_cls = "badge-err" if row["dlq"] > 0 else "badge-ok"
        oldest_sec_attr = "" if row.get("oldest_new_seconds") is None else str(int(row["oldest_new_seconds"]))
        trs.append(
            f'<tr data-team="{html.escape(team.lower(), quote=True)}" data-active="{active}">'
            f"<td>{team_cell}</td>"
            f'<td><span class="{new_cls}">{row["new"]}</span></td>'
            f'<td data-sort-val="{oldest_sec_attr}">{html.escape(str(row["oldest_new"]))}{stale_badge}</td>'
            f"<td>{row['cur']}</td>"
            f"<td>{row['done']}</td>"
            f'<td><span class="{dlq_cls}">{row["dlq"]}</span></td>'
            f"<td>{row['quarantine']}</td>"
            f"{_coord_dashboard_workflows.render_workflow_cell_html(team, int(row.get('workflow_count', 0)), str(row.get('first_workflow_id', '')))}"
            f"{_coord_dashboard_ci.render_ci_cell_html(team, int(row.get('ci_executing', 0)), str(row.get('ci_tooltip', '')))}"
            "</tr>"
        )

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
{meta}
<title>agentteams-coord Fleet Queue Dashboard</title>
<style>
  :root {{ --bg:#0d1117; --panel:#161b22; --border:#30363d; --text:#e6edf3; --muted:#8b949e; --accent:#58a6ff; --ok:#3fb950; --warn:#d29922; --err:#f85149; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif; background:var(--bg); color:var(--text); padding:20px 24px; }}
  header {{ display:flex; flex-direction:column; gap:10px; margin-bottom:16px; border-bottom:1px solid var(--border); padding-bottom:12px; }}
  .hdr-top {{ display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px; }}
  h1 {{ margin:0; font-size:20px; }}
  .meta {{ color:var(--muted); font-size:13px; }}
  .tabs {{ display:flex; gap:8px; align-items:center; flex-wrap:wrap; }}
  .tab-btn {{ background:transparent; border:1px solid var(--border); color:var(--muted); padding:6px 14px; min-height:32px; border-radius:8px; font-size:13px; font-weight:600; cursor:pointer; display:inline-flex; align-items:center; gap:8px; }}
  .tab-btn:hover {{ color:var(--text); border-color:var(--accent); }}
  .tab-btn[aria-selected="true"] {{ background:rgba(88,166,255,.14); border-color:var(--accent); color:var(--text); }}
  .tab-count {{ background:var(--panel); border:1px solid var(--border); color:var(--muted); padding:1px 7px; border-radius:999px; font-size:11px; font-family:ui-monospace,SFMono-Regular,Menlo,monospace; }}
  .tab-btn[aria-selected="true"] .tab-count {{ border-color:var(--accent); color:var(--accent); }}
  .controls {{ display:flex; gap:10px; margin-bottom:14px; flex-wrap:wrap; align-items:center; }}
  input[type=search], select, .ctrl-btn {{ background:var(--panel); border:1px solid var(--border); color:var(--text); padding:6px 12px; min-height:32px; border-radius:8px; font-size:13px; }}
  .ctrl-btn {{ cursor:pointer; }}
  .ctrl-btn.active {{ border-color:var(--accent); color:var(--accent); background:rgba(88,166,255,.10); }}
  button:focus-visible, input:focus-visible, select:focus-visible, a:focus-visible {{ outline:2px solid var(--accent); outline-offset:2px; }}
  .status-msg {{ color:var(--muted); font-size:12px; margin-left:auto; }}
  .view-panel[hidden] {{ display:none; }}
  table {{ width:100%; border-collapse:collapse; background:var(--panel); border:1px solid var(--border); border-radius:10px; overflow:hidden; font-size:13px; }}
  th, td {{ padding:10px 12px; border-bottom:1px solid var(--border); text-align:left; }}
  th {{ color:var(--muted); font-size:12px; text-transform:uppercase; }}
  .team-btn {{ background:transparent; border:1px solid var(--border); color:var(--accent); font-family:ui-monospace,SFMono-Regular,Menlo,monospace; font-weight:600; padding:4px 10px; min-height:28px; border-radius:6px; cursor:pointer; }}
  .team-btn:hover {{ border-color:var(--accent); background:rgba(88,166,255,.12); }}
  .muted {{ color:var(--muted); font-family:ui-monospace,SFMono-Regular,Menlo,monospace; }}
  .badge-live {{ background:rgba(63,185,80,.18); color:var(--ok); padding:2px 8px; border-radius:999px; font-weight:700; font-size:11px; }}
  .badge-warn {{ background:rgba(210,153,34,.2); color:var(--warn); padding:2px 8px; border-radius:999px; font-weight:700; font-size:12px; }}
  .badge-err {{ background:rgba(248,81,73,.2); color:var(--err); padding:2px 8px; border-radius:999px; font-weight:700; font-size:12px; }}
  .badge-ok {{ color:var(--muted); }}
  .digest-panel {{ margin-top:20px; background:var(--panel); border:1px solid var(--border); border-radius:10px; padding:14px 16px; }}
  .digest-hdr {{ display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px; margin-bottom:10px; }}
  .digest-hdr h2 {{ margin:0; font-size:15px; }}
  .link-btn {{ background:none; border:none; color:var(--accent); cursor:pointer; padding:2px 4px; font-size:13px; text-decoration:underline; }}
{_coord_dashboard_ci.CI_MODAL_CSS}{_coord_dashboard_workflows.WORKFLOW_CSS}
</style>
</head>
<body>
<header>
  <div class="hdr-top">
    <h1>agentteams-coord Fleet Queue Dashboard</h1>
    <div class="meta">
      <span id="hdrUpdated">Updated: {html.escape(str(snap['generated_at']))}</span> ·
      Daemon: <span id="hdrDaemon" class="{d_cls}">{html.escape(d_status)}</span><span id="hdrDaemonDetail">{html.escape(daemon_detail)}</span> ·
      <span id="hdrTotals">Teams: {totals['teams']} (mapped: {totals['mapped']}) · NEW: {totals['new']} · CUR: {totals['cur']} · DONE: {totals['done']} · DLQ: {totals['dlq']}{stale_summary}</span>
    </div>
  </div>
  <nav class="tabs" role="tablist" aria-label="Dashboard views">
    <button id="tabQueues" class="tab-btn" role="tab" tabindex="0" aria-selected="true" aria-controls="viewQueues" onclick="selectTab('queues')">Fleet Queues <span id="queuesTabCount" class="tab-count">{totals['new'] + totals['cur']}</span></button>
    {_coord_dashboard_workflows.render_workflow_tab_button_html(int(totals.get('workflows', 0)))}
    <button id="tabDirty" class="tab-btn" role="tab" tabindex="-1" aria-selected="false" aria-controls="viewDirty" onclick="selectTab('dirty')">Dirty Worktrees <span id="dirtyTabCount" class="tab-count">0</span></button>
    <div style="margin-left:auto; display:flex; gap:8px; align-items:center; flex-wrap:wrap;">
      <label for="ideSelect" class="meta">Target IDE:</label>
      <select id="ideSelect" aria-label="Target IDE">
        {"".join(ide_options)}
      </select>
      <button id="btnRefreshNow" class="ctrl-btn" onclick="refreshNow()" title="Refresh fleet queues and stale digest now">Refresh now</button>
      <button id="btnRefresh" class="ctrl-btn" aria-pressed="false" onclick="toggleAutoRefresh()">Pause refresh</button>
    </div>
  </nav>
</header>
<div id="focusStatus" class="status-msg" role="status" aria-live="polite" style="margin-bottom:8px;"></div>
<main>
<section id="viewQueues" class="view-panel" role="tabpanel" aria-labelledby="tabQueues">
  <div class="controls">
    <input id="q" type="search" placeholder="Filter teams..." aria-label="Filter teams" oninput="applyFilter()">
    <button id="btnActive" class="ctrl-btn" aria-pressed="false" onclick="toggleActive()">Active queues only</button>
    <span id="queueColFilterPills"></span>
    <span id="queueFilterEmpty" class="meta" hidden>No teams match filter. <button class="link-btn" onclick="clearQueueFilter()">Clear filter</button></span>
  </div>
  <table id="queueTable">
    {_coord_dashboard_workflows.QUEUE_THEAD_HTML}
    <tbody id="rows">
      {"".join(trs)}
    </tbody>
  </table>
  <section id="staleDigestPanel" class="digest-panel">
    <div class="digest-hdr">
      <h2>Stale-Work Digest</h2>
      <span id="staleDigestMeta" class="meta">Loading stale-work digest...</span>
    </div>
    <div id="staleDigestBody" class="meta"></div>
  </section>
</section>
<section id="viewDirty" class="view-panel" role="tabpanel" aria-labelledby="tabDirty" hidden>
  <div class="controls">
    <input id="dirtyQ" type="search" placeholder="Filter dirty worktrees or branches..." aria-label="Filter dirty worktrees" oninput="applyDirtyFilter()">
    <span id="dirtyFilterEmpty" class="meta" hidden>No dirty worktrees match filter. <button class="link-btn" onclick="clearDirtyFilter()">Clear filter</button></span>
    <span id="dirtyMeta" class="meta">Loading dirty worktrees...</span>
  </div>
  <div id="dirtyBody" class="meta"></div>
</section>
{_coord_dashboard_workflows.WORKFLOW_PANEL_HTML}
</main>
{_coord_dashboard_ci.CI_MODAL_HTML}{_coord_dashboard_workflows.WORKFLOW_OVERLAY_HTML}
<script>
const SERVER_URL = {json.dumps(resolved_url)};
const CSRF_TOKEN = {json.dumps(csrf_token)};
const REFRESH_SEC = {int(refresh_sec)};
let onlyActive = false;
let autoRefreshPaused = false;
let activeTab = "queues";
let lastDirtyItems = [];
function selectTab(tab, pushHash) {{
  activeTab = (tab === "dirty" || tab === "workflows") ? tab : "queues";
  const map = [["queues", "tabQueues", "viewQueues", "queues"], ["workflows", "tabWorkflows", "viewWorkflows", "workflows"], ["dirty", "tabDirty", "viewDirty", "dirty-worktrees"]];
  for (const [key, bId, vId] of map) {{
    const btn = document.getElementById(bId), view = document.getElementById(vId);
    if (btn) {{ btn.setAttribute("aria-selected", activeTab === key ? "true" : "false"); btn.tabIndex = activeTab === key ? 0 : -1; }}
    if (view) view.hidden = activeTab !== key;
  }}
  const targetHash = "#" + (activeTab === "dirty" ? "dirty-worktrees" : activeTab);
  if (pushHash !== false && window.location.hash !== targetHash) history.pushState(null, "", targetHash);
}}
function refreshNow() {{
  const st = document.getElementById("focusStatus");
  if (st) st.textContent = "Refreshing dashboard...";
  refreshSnapshot();
  loadStaleDigest();
  if (typeof loadWorkflows === "function") loadWorkflows();
  setTimeout(() => {{ if (st && st.textContent === "Refreshing dashboard...") st.textContent = "Dashboard refreshed."; }}, 400);
}}
function toggleAutoRefresh() {{
  autoRefreshPaused = !autoRefreshPaused;
  const btn = document.getElementById("btnRefresh");
  if (btn) {{
    btn.classList.toggle("active", autoRefreshPaused);
    btn.setAttribute("aria-pressed", autoRefreshPaused ? "true" : "false");
    btn.textContent = autoRefreshPaused ? "Resume refresh" : "Pause refresh";
  }}
}}
function focusTeam(team) {{
  const ideEl = document.getElementById("ideSelect");
  const ide = ideEl ? ideEl.value : "auto";
  const st = document.getElementById("focusStatus");
  if (st) st.textContent = "Focusing " + team + "...";
  fetch(SERVER_URL + "api/focus", {{
    method: "POST",
    headers: {{
      "Content-Type": "application/json",
      "X-Coord-CSRF": CSRF_TOKEN
    }},
    body: JSON.stringify({{ team: team, ide: ide }})
  }})
  .then(r => r.json())
  .then(d => {{
    if (st) st.textContent = d.ok ? ("Opened " + team + " (" + d.ide + " / " + d.action + ")") : ("Could not focus " + team + ": " + (d.error || d.action) + ". Check Target IDE or ~/.agentteams/teams.json.");
  }})
  .catch(() => {{
    if (st) st.textContent = "Focus request failed for " + team + ". Confirm the dashboard server is running and retry.";
  }});
}}
function toggleActive() {{
  onlyActive = !onlyActive;
  const btn = document.getElementById("btnActive");
  if (btn) {{ btn.classList.toggle("active", onlyActive); btn.setAttribute("aria-pressed", onlyActive ? "true" : "false"); }}
  applyFilter();
}}
function clearQueueFilter() {{
  const qEl = document.getElementById("q"); if (qEl) qEl.value = "";
  if (typeof clearAllColumnNonNullFilters === "function") clearAllColumnNonNullFilters("queues");
  if (onlyActive) toggleActive(); else applyFilter();
}}
function applyFilter() {{
  const q = (document.getElementById("q").value || "").toLowerCase();
  const hasColF = typeof tableState !== "undefined" && tableState.queues && tableState.queues.nonNullCols.size > 0;
  let visible = 0;
  for (const tr of document.querySelectorAll("#rows tr")) {{
    const colOk = !hasColF || (typeof rowPassesColumnNonNullFilters === "function" ? rowPassesColumnNonNullFilters("queues", tr) : true);
    const show = tr.dataset.team.includes(q) && (!onlyActive || tr.dataset.active === "1") && colOk;
    tr.style.display = show ? "" : "none";
    if (show) visible++;
  }}
  const emptyEl = document.getElementById("queueFilterEmpty");
  if (emptyEl) emptyEl.hidden = !(visible === 0 && (q || onlyActive || hasColF));
}}
function clearDirtyFilter() {{
  const dqEl = document.getElementById("dirtyQ"); if (dqEl) dqEl.value = ""; applyDirtyFilter();
}}
function applyDirtyFilter() {{
  const q = ((document.getElementById("dirtyQ") || {{}}).value || "").toLowerCase();
  let visible = 0;
  for (const tr of document.querySelectorAll("#dirtyRows tr")) {{
    const show = (tr.dataset.hay || "").toLowerCase().includes(q);
    tr.style.display = show ? "" : "none";
    if (show) visible++;
  }}
  const emptyEl = document.getElementById("dirtyFilterEmpty");
  if (emptyEl) emptyEl.hidden = !(visible === 0 && q && lastDirtyItems.length > 0);
}}
function escHtml(val) {{ return String(val == null ? "" : val).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;"); }}
function fmtDigestAge(it) {{
  if (typeof it.age === "string" && it.age.trim()) return it.age.trim();
  const secs = typeof it.age_seconds === "number" ? it.age_seconds : (typeof it.age_hours === "number" ? it.age_hours * 3600 : null);
  if (secs === null || secs <= 0) return "—";
  const s = Math.floor(secs);
  if (s < 60) return s + "s";
  if (s < 3600) return Math.floor(s / 60) + "m" + String(s % 60).padStart(2, "0") + "s";
  if (s < 86400) return Math.floor(s / 3600) + "h" + String(Math.floor((s % 3600) / 60)).padStart(2, "0") + "m";
  return Math.floor(s / 86400) + "d" + String(Math.floor((s % 86400) / 3600)).padStart(2, "0") + "h";
}}
function renderDirtyWorktrees(dirtyItems) {{
  lastDirtyItems = dirtyItems;
  const countEl = document.getElementById("dirtyTabCount"), metaEl = document.getElementById("dirtyMeta"), bodyEl = document.getElementById("dirtyBody");
  if (countEl) countEl.textContent = String(dirtyItems.length);
  if (metaEl) metaEl.textContent = dirtyItems.length ? (dirtyItems.length + " repositories with uncommitted changes (click a team to open in Target IDE)") : "All scanned repositories have clean worktrees.";
  if (!bodyEl) return;
  if (!dirtyItems.length) {{ bodyEl.textContent = "No dirty worktrees detected."; return; }}
  const sorted = dirtyItems.slice().sort((a, b) => (Number(b.dirty_count || 0) - Number(a.dirty_count || 0)) || String(a.team || "").localeCompare(String(b.team || "")));
  const rows = sorted.map(it => {{
    const team = String(it.team || "unknown"), branch = String(it.branch || it.anchor || "—"), cnt = Number(it.dirty_count || 0);
    const cntHtml = cnt >= 10 ? ("<span class=\\"badge-warn\\">" + cnt + " files</span>") : ("<span class=\\"badge-ok\\">" + (cnt > 0 ? (cnt + " file" + (cnt === 1 ? "" : "s")) : "modified") + "</span>");
    const ws = String(it.workspace_rel || it.path || "—"), hay = escHtml((team + " " + branch + " " + ws).toLowerCase());
    return "<tr data-hay=\\"" + hay + "\\"><td><button class=\\"team-btn\\" data-team=\\"" + escHtml(team) + "\\" onclick=\\"focusTeam(this.dataset.team)\\">" + escHtml(team) + "</button></td><td class=\\"muted\\">" + escHtml(branch) + "</td><td>" + cntHtml + "</td><td class=\\"muted\\">" + escHtml(ws) + "</td></tr>";
  }}).join("");
  bodyEl.innerHTML = "<table><thead><tr><th>Team</th><th>Branch</th><th>Modified</th><th>Workspace</th></tr></thead><tbody id=\\"dirtyRows\\">" + rows + "</tbody></table>";
  applyDirtyFilter();
}}
function loadStaleDigest() {{
  const metaEl = document.getElementById("staleDigestMeta");
  const bodyEl = document.getElementById("staleDigestBody");
  if (!metaEl || !bodyEl) return;
  fetch(SERVER_URL + "api/stale-digest", {{ cache: "no-store" }})
    .then(r => r.json())
    .then(d => {{
      const items = Array.isArray(d.stalled_items) ? d.stalled_items : [];
      const dirtyItems = items.filter(it => String(it.kind || "").toLowerCase() === "dirty_worktree");
      const queueStalls = items.filter(it => String(it.kind || "").toLowerCase() !== "dirty_worktree");
      renderDirtyWorktrees(dirtyItems);
      const scanned = Number(d.teams_scanned || 0);
      const retired = Number(d.retired_count || 0);
      metaEl.textContent = "Teams scanned: " + scanned + " · Bus/PR stalls: " + queueStalls.length + " · Dirty worktrees: " + dirtyItems.length + " · Auto-retired threads: " + retired;
      if (!queueStalls.length) {{
        bodyEl.innerHTML = "No stalled bus messages or conflicting PRs." + (dirtyItems.length ? (" <button class=\\"link-btn\\" onclick=\\"selectTab('dirty')\\">View " + dirtyItems.length + " dirty worktree" + (dirtyItems.length === 1 ? "" : "s") + " &rarr;</button>") : "");
        return;
      }}
      const sevRank = {{ critical: 0, high: 1, medium: 2, low: 3, info: 4 }};
      const ranked = queueStalls.slice().sort((a, b) => (sevRank[String(a.severity || "medium").toLowerCase()] ?? 5) - (sevRank[String(b.severity || "medium").toLowerCase()] ?? 5));
      const rows = ranked.map(it => {{
        const sev = String(it.severity || "medium").toLowerCase();
        const cls = (sev === "critical" || sev === "high") ? "badge-err" : (sev === "medium" ? "badge-warn" : "badge-ok");
        const anchor = it.anchor || it.branch || it.thread_key || it.path || "—";
        const team = String(it.team || "unknown");
        return "<tr><td><span class=\\"" + cls + "\\">" + escHtml(sev.toUpperCase()) + "</span></td>"
          + "<td><button class=\\"team-btn\\" data-team=\\"" + escHtml(team) + "\\" onclick=\\"focusTeam(this.dataset.team)\\">" + escHtml(team) + "</button></td>"
          + "<td>" + escHtml(it.kind || "work") + "</td>"
          + "<td class=\\"muted\\">" + escHtml(anchor) + "</td>"
          + "<td>" + escHtml(fmtDigestAge(it)) + "</td></tr>";
      }}).join("");
      bodyEl.innerHTML = "<table><thead><tr><th>Severity</th><th>Team</th><th>Kind</th><th>Anchor</th><th>Age</th></tr></thead><tbody>" + rows + "</tbody></table>";
    }})
    .catch(() => {{
      metaEl.textContent = "Stale-work digest unavailable";
    }});
}}
function refreshSnapshot() {{
  fetch(SERVER_URL + "api/snapshot", {{ cache: "no-store" }})
    .then(r => r.json())
    .then(snap => {{
      const uEl = document.getElementById("hdrUpdated");
      if (uEl) uEl.textContent = "Updated: " + String(snap.generated_at || "");
      const d = snap.daemon || {{}};
      const st = String(d.status || "stopped").toLowerCase();
      const dEl = document.getElementById("hdrDaemon");
      if (dEl) {{
        dEl.textContent = st.toUpperCase();
        dEl.className = st === "alive" ? "badge-live" : (st === "stale" ? "badge-warn" : "badge-err");
      }}
      const ddEl = document.getElementById("hdrDaemonDetail");
      if (ddEl) ddEl.textContent = d.pid ? (" · pid " + d.pid + " · " + d.age_seconds + "s ago") : "";
      const t = snap.totals || {{}};
      const qCnt = document.getElementById("queuesTabCount");
      if (qCnt) qCnt.textContent = String((t.new || 0) + (t.cur || 0));
      const tEl = document.getElementById("hdrTotals");
      const staleLabel = "stale".toUpperCase();
      if (tEl) tEl.innerHTML = "Teams: " + (t.teams || 0) + " (mapped: " + (t.mapped || 0) + ") · NEW: " + (t.new || 0) + " · CUR: " + (t.cur || 0) + " · DONE: " + (t.done || 0) + " · DLQ: " + (t.dlq || 0) + ((t.stale || 0) ? (" · <span class=\\"badge-err\\">" + staleLabel + ": " + t.stale + "</span>") : "") + ((t.ci_executing || 0) ? (" · <span class=\\"badge-live\\">CI: " + t.ci_executing + "</span>") : "");
      const tbody = document.getElementById("rows");
      if (tbody && Array.isArray(snap.teams)) {{
        tbody.innerHTML = snap.teams.map(row => {{
          const team = String(row.team || "");
          const act = (row.new > 0 || row.cur > 0 || Number(row.ci_executing || 0) > 0) ? "1" : "0";
          const btn = row.mapped ? ("<button class=\\"team-btn\\" data-team=\\"" + escHtml(team) + "\\" onclick=\\"focusTeam(this.dataset.team)\\">" + escHtml(team) + "</button>") : ("<span class=\\"muted\\">" + escHtml(team) + "</span>");
          const nCls = row.new > 0 ? "badge-warn" : "badge-ok";
          const sBadge = row.stale ? (" <span class=\\"badge-err\\">" + staleLabel + "</span>") : "";
          const dCls = row.dlq > 0 ? "badge-err" : "badge-ok";
          const ciN = Number(row.ci_executing || 0);
          const ciCls = ciN > 0 ? "ci-pill ci-pill-active" : "ci-pill ci-pill-idle";
          const ciTip = escHtml(String(row.ci_tooltip || ""));
          const wfCell = typeof renderWfCellJs === "function" ? renderWfCellJs(team, row.workflow_count, row.first_workflow_id) : "0";
          const oldSec = row.oldest_new_seconds == null ? "" : String(Number(row.oldest_new_seconds));
          return "<tr data-team=\\"" + escHtml(team.toLowerCase()) + "\\" data-active=\\"" + act + "\\"><td>" + btn + "</td><td><span class=\\"" + nCls + "\\">" + row.new + "</span></td><td data-sort-val=\\"" + oldSec + "\\">" + escHtml(row.oldest_new) + sBadge + "</td><td>" + row.cur + "</td><td>" + row.done + "</td><td><span class=\\"" + dCls + "\\">" + row.dlq + "</span></td><td>" + row.quarantine + "</td><td data-sort-val=\\"" + Number(row.workflow_count || 0) + "\\">" + wfCell + "</td><td><button class=\\"" + ciCls + "\\" data-team=\\"" + escHtml(team) + "\\" title=\\"" + ciTip + "\\" onclick=\\"openCiModal(this.dataset.team)\\">" + ciN + "</button></td></tr>";
        }}).join("");
        if (typeof applyTableSort === "function") applyTableSort("queues");
        applyFilter();
        if (typeof refreshCiModal === "function") refreshCiModal();
      }}
    }})
    .catch(() => {{}});
}}
document.querySelector(".tabs").addEventListener("keydown", (e) => {{
  if (e.key === "ArrowRight" || e.key === "ArrowLeft") {{
    e.preventDefault();
    const order = ["queues", "workflows", "dirty"], ids = {{ queues: "tabQueues", workflows: "tabWorkflows", dirty: "tabDirty" }};
    const next = order[(order.indexOf(activeTab) + (e.key === "ArrowRight" ? 1 : 2)) % 3];
    selectTab(next);
    document.getElementById(ids[next]).focus();
  }}
}});
function syncHashTab() {{
  const h = window.location.hash;
  selectTab(h === "#dirty-worktrees" ? "dirty" : (h === "#workflows" ? "workflows" : "queues"), false);
}}
window.addEventListener("hashchange", syncHashTab);
syncHashTab();
loadStaleDigest();
if (REFRESH_SEC > 0) {{
  setInterval(() => {{
    if (!autoRefreshPaused && !(typeof wfOverlayOpen !== "undefined" && wfOverlayOpen)) {{
      refreshSnapshot();
      loadStaleDigest();
      if (typeof loadWorkflows === "function") loadWorkflows();
    }}
  }}, REFRESH_SEC * 1000);
}}
{_coord_dashboard_ci.CI_MODAL_JS}
{_coord_dashboard_workflows.WORKFLOW_JS}
</script>
</body>
</html>
"""


def focus_or_open_workspace(
    repo_path: Path,
    *,
    bus_dir: Path | None = None,
    ide_override: str | None = None,
) -> dict[str, Any]:
    """Focus an existing window for *repo_path* or open it in the resolved allowlisted IDE."""
    bdir = (bus_dir or DEFAULT_BUS_DIR).expanduser()
    return _launcher_focus_or_open(repo_path, bus_dir=bdir, ide_override=ide_override)


def validate_focus_request(
    *,
    host_header: str | None,
    origin_header: str | None,
    csrf_header: str | None,
    content_type: str | None,
    expected_csrf: str,
    port: int,
    raw_body: bytes,
    team_roots: dict[str, Path],
) -> tuple[int, dict[str, Any]]:
    """Validate ``POST /api/focus`` headers, CSRF token, body, and canonical team root.

    Returns ``(200, {"team": ..., "repo_path": Path(...), "ide": ...})`` on success,
    or ``(status_code, {"ok": False, "error": ...})`` on any refusal.
    """
    allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    if (host_header or "").strip().lower() not in allowed_hosts:
        return 403, {"ok": False, "error": "forbidden host"}

    allowed_origins = {f"http://127.0.0.1:{port}", f"http://localhost:{port}"}
    if (origin_header or "").strip().lower() not in allowed_origins:
        return 403, {"ok": False, "error": "forbidden origin"}

    supplied_csrf = (csrf_header or "").strip()
    if not expected_csrf or not supplied_csrf or not hmac.compare_digest(supplied_csrf, expected_csrf):
        return 403, {"ok": False, "error": "invalid CSRF token"}

    ctype = (content_type or "").split(";", 1)[0].strip().lower()
    if ctype != "application/json":
        return 415, {"ok": False, "error": "Content-Type must be application/json"}

    if len(raw_body) > MAX_FOCUS_BODY_BYTES:
        return 413, {"ok": False, "error": "request body too large"}

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return 400, {"ok": False, "error": "invalid JSON body"}
    if not isinstance(payload, dict):
        return 400, {"ok": False, "error": "JSON body must be an object"}

    team = payload.get("team")
    if not isinstance(team, str) or not team.strip():
        return 400, {"ok": False, "error": "missing team"}
    team = team.strip()

    try:
        ide_override = validate_ide_override(payload.get("ide"))
    except ValueError as exc:
        return 400, {"ok": False, "error": str(exc)}

    registered_root = team_roots.get(team)
    if registered_root is None:
        return 404, {"ok": False, "error": "unknown team"}

    try:
        canonical_registered = validate_repo_path_chars(os.path.realpath(str(registered_root)))
    except ValueError as exc:
        return 403, {"ok": False, "error": str(exc)}

    caller_repo = payload.get("repo_path")
    if caller_repo is not None:
        try:
            canonical_caller = validate_repo_path_chars(os.path.realpath(str(caller_repo)))
        except ValueError as exc:
            return 403, {"ok": False, "error": str(exc)}
        if canonical_caller != canonical_registered:
            return 403, {"ok": False, "error": "repo_path does not match registered fleet root"}

    return 200, {"team": team, "repo_path": Path(canonical_registered), "ide": ide_override}


class _ReusableThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True


def create_dashboard_server(
    *,
    bus_dir: Path | None = None,
    teams_file: Path | None = None,
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    refresh_sec: int = DEFAULT_REFRESH_SECONDS,
    csrf_token: str | None = None,
    focus_fn: Any = None,
    stale_after_seconds: float = DEFAULT_STALE_SECONDS,
    decrypt_workflows: bool = False,
    keyring_dir: Path | None = None,
) -> tuple[_ReusableThreadingHTTPServer, str]:
    """Build a loopback-only HTTP server and return ``(httpd, csrf_token)``."""
    if host not in LOOPBACK_HOSTS:
        raise ValueError(f"coord_dashboard must bind loopback only (127.0.0.1/localhost), got {host!r}")
    bdir = (bus_dir or DEFAULT_BUS_DIR).expanduser()
    tfile = (teams_file or default_teams_file()).expanduser()
    token = csrf_token if csrf_token is not None else secrets.token_urlsafe(32)
    launcher = focus_fn or (lambda repo, ide: focus_or_open_workspace(repo, bus_dir=bdir, ide_override=ide))

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def _server_url(self) -> str:
            actual_port = self.server.server_address[1]
            return f"http://{host}:{actual_port}/"

        def _send_resp(self, code: int, body: bytes, ctype: str, extra: dict[str, str] | None = None) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            actual_port = int(self.server.server_address[1])
            if not _coord_dashboard_workflows.check_loopback_host(self.headers.get("Host"), actual_port):
                self._send_resp(403, b'{"error":"forbidden host"}', "application/json; charset=utf-8")
                return
            parsed = urlparse(self.path)
            wf_res = _coord_dashboard_workflows.handle_workflow_get(
                parsed.path, parsed.query, bus_dir=bdir, teams_file=tfile, decrypt_workflows=decrypt_workflows, keyring_dir=keyring_dir,
            )
            if wf_res is not None:
                self._send_resp(*wf_res)
                return
            extra: dict[str, str] = {}
            ctype = "application/json; charset=utf-8"
            if parsed.path == "/api/stale-digest":
                body = json.dumps(_coord_stale_digest.read_stale_digest(bdir), indent=2).encode("utf-8")
            elif parsed.path == "/api/local-ci":
                team_q = (parse_qs(parsed.query).get("team") or [""])[0].strip()
                tmap = load_team_roots_file(tfile, require_mode_0600=False) if (tfile.is_file() and not tfile.is_symlink()) else {}
                body = json.dumps(_coord_dashboard_ci.get_team_local_ci_detail(team_q, tmap), indent=2).encode("utf-8")
            elif parsed.path == "/api/snapshot":
                body = json.dumps(collect_snapshot(bdir, tfile, stale_after_seconds=stale_after_seconds), indent=2).encode("utf-8")
            else:
                snap = collect_snapshot(bdir, tfile, stale_after_seconds=stale_after_seconds)
                body = render_html(snap, refresh_sec=refresh_sec, server_url=self._server_url(), csrf_token=token).encode("utf-8")
                ctype = "text/html; charset=utf-8"
                extra["Content-Security-Policy"] = _coord_dashboard_workflows.DASHBOARD_CSP
            self._send_resp(200, body, ctype, extra)

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path != "/api/focus":
                self.send_error(404)
                return
            try:
                content_len = int(self.headers.get("Content-Length") or "0")
            except ValueError:
                content_len = -1
            if content_len < 0 or content_len > MAX_FOCUS_BODY_BYTES:
                body = json.dumps({"ok": False, "error": "invalid or oversized Content-Length"}).encode("utf-8")
                self.send_response(413 if content_len > MAX_FOCUS_BODY_BYTES else 400)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            raw_body = self.rfile.read(content_len) if content_len > 0 else b""
            roots = load_team_roots_file(tfile, require_mode_0600=False) if tfile.is_file() else {}
            actual_port = int(self.server.server_address[1])
            status, result = validate_focus_request(
                host_header=self.headers.get("Host"),
                origin_header=self.headers.get("Origin"),
                csrf_header=self.headers.get("X-Coord-CSRF"),
                content_type=self.headers.get("Content-Type"),
                expected_csrf=token,
                port=actual_port,
                raw_body=raw_body,
                team_roots=roots,
            )
            if status != 200:
                body = json.dumps(result).encode("utf-8")
                self.send_response(status)
            else:
                outcome = launcher(result["repo_path"], result["ide"])
                body = json.dumps(outcome).encode("utf-8")
                self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    httpd = _ReusableThreadingHTTPServer((host, port), Handler)
    return httpd, token


def serve_dashboard(
    *,
    bus_dir: Path | None = None,
    teams_file: Path | None = None,
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    refresh_sec: int = DEFAULT_REFRESH_SECONDS,
    open_browser: bool = True,
    stale_after_seconds: float = DEFAULT_STALE_SECONDS,
    decrypt_workflows: bool = False,
) -> int:
    """Run the local Fleet Queue Dashboard HTTP server on ``http://<host>:<port>/``."""
    bdir = (bus_dir or DEFAULT_BUS_DIR).expanduser()
    _stop_existing_dashboard(bdir)
    httpd, _ = create_dashboard_server(
        bus_dir=bdir, teams_file=teams_file, host=host, port=port, refresh_sec=refresh_sec,
        stale_after_seconds=stale_after_seconds, decrypt_workflows=decrypt_workflows,
    )
    actual_port = httpd.server_address[1]
    server_url = f"http://{host}:{actual_port}/"
    _write_dashboard_pid(bdir)
    print(f"agentteams-coord Fleet Queue Dashboard serving at {server_url} (Ctrl+C to stop)")
    if open_browser:
        webbrowser.open(server_url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        return 0
    finally:
        httpd.server_close()
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="python3 -m agentteams.coord_dashboard",
        description="Serve the agentteams-coord Fleet Queue Dashboard over local HTTP.",
    )
    ap.add_argument("--bus-dir", type=Path, default=None)
    ap.add_argument("--teams-file", type=Path, default=None)
    ap.add_argument("--host", default=DEFAULT_HOST)
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--refresh", type=int, default=DEFAULT_REFRESH_SECONDS)
    ap.add_argument(
        "--stale-minutes",
        type=float,
        default=DEFAULT_STALE_SECONDS / 60,
        help="Flag a team STALE when its oldest unclaimed task is older than this; automatic replies count only if blocked (default 15; 0 disables)",
    )
    ap.add_argument("--no-open", action="store_true", help="Do not open the dashboard URL in the browser")
    ap.add_argument("--decrypt-workflows", action="store_true", help="Decrypt PQ-encrypted workflow bodies in-memory locally")
    args = ap.parse_args(argv)
    return serve_dashboard(
        bus_dir=args.bus_dir, teams_file=args.teams_file, host=args.host, port=args.port,
        refresh_sec=args.refresh, open_browser=not args.no_open, stale_after_seconds=args.stale_minutes * 60,
        decrypt_workflows=bool(args.decrypt_workflows),
    )


if __name__ == "__main__":
    raise SystemExit(main())
