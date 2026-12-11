"""coord_dashboard.py — First-party local web dashboard for ``agentteams-coord``.

Serves the Fleet Queue Dashboard over ``http://127.0.0.1:8765/`` with clickable
``TEAM`` column buttons that focus (or open) the corresponding editor workspace
via ``POST /api/focus`` using exact workspace-segment matching.
"""

from __future__ import annotations

import argparse
import html
import json
import logging
import os
import shutil
import signal
import subprocess
import time
import webbrowser
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from agentteams import coord_daemon
from agentteams._coord_team_discovery import default_teams_file, load_team_roots_file

_LOG = logging.getLogger(__name__)

DEFAULT_BUS_DIR = Path.home() / ".agentteams" / "bus"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
DEFAULT_REFRESH_SECONDS = 15
PID_FILENAME = ".coord-dashboard.pid"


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

_APPLESCRIPT_FOCUS = """
on titleMatchesWorkspace(t, repoName)
  if t is missing value then return false
  if t is repoName then return true
  set emDash to " \u2014 "
  if t ends with (emDash & repoName) then return true
  if t contains (emDash & repoName & emDash) then return true
  set hyDash to " - "
  if t ends with (hyDash & repoName) then return true
  if t contains (hyDash & repoName & hyDash) then return true
  return false
end titleMatchesWorkspace

on run argv
  set repoName to item 1 of argv
  set procOrder to {"Antigravity", "Code"}
  tell application "System Events"
    repeat with procName in procOrder
      if exists process procName then
        tell process procName
          repeat with w in windows
            try
              set wTitle to name of w
              if my titleMatchesWorkspace(wTitle, repoName) then
                perform action "AXRaise" of w
                set frontmost to true
                return "focused:" & procName
              end if
            end try
          end repeat
        end tell
      end if
    end repeat
    repeat with procName in procOrder
      if exists process procName then
        tell process procName
          try
            set winMenu to menu "Window" of menu bar item "Window" of menu bar 1
            repeat with mi in menu items of winMenu
              try
                set mTitle to name of mi
                if my titleMatchesWorkspace(mTitle, repoName) then
                  click mi
                  set frontmost to true
                  return "space_switched:" & procName
                end if
              end try
            end repeat
          end try
        end tell
      end if
    end repeat
  end tell
  return "not_found"
end run
""".strip()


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


def collect_snapshot(
    bus_dir: Path | None = None,
    teams_file: Path | None = None,
) -> dict[str, Any]:
    """Collect a read-only snapshot of all Maildir queues and daemon heartbeat."""
    bdir = (bus_dir or DEFAULT_BUS_DIR).expanduser()
    tfile = (teams_file or default_teams_file()).expanduser()
    now = time.time()

    teams_map: dict[str, str] = {}
    if tfile.is_file() and not tfile.is_symlink():
        try:
            loaded = load_team_roots_file(tfile, require_mode_0600=False)
            teams_map = {k: str(v) for k, v in loaded.items()}
        except (OSError, ValueError) as exc:
            _LOG.debug("unreadable teams file %s: %s", tfile, exc)

    team_names = set(teams_map.keys())
    if bdir.is_dir() and not bdir.is_symlink():
        for entry in bdir.iterdir():
            if entry.is_dir() and not entry.name.startswith("."):
                team_names.add(entry.name)

    rows: list[dict[str, Any]] = []
    totals = {"teams": 0, "mapped": 0, "new": 0, "cur": 0, "done": 0, "dlq": 0, "quarantine": 0}
    for team in sorted(team_names):
        tdir = bdir / team
        counts: dict[str, int] = {}
        oldest_new: float | None = None
        for sub in ("new", "cur", "done", "dlq", "quarantine"):
            sdir = tdir / sub
            if sdir.is_dir() and not sdir.is_symlink():
                files = [p for p in sdir.iterdir() if p.is_file() and not p.name.startswith(".")]
                counts[sub] = len(files)
                if sub == "new" and files:
                    mtimes = [p.stat().st_mtime for p in files]
                    oldest_new = max(0.0, now - min(mtimes))
            else:
                counts[sub] = 0

        repo_path = teams_map.get(team, "")
        mapped = bool(repo_path)
        totals["teams"] += 1
        if mapped:
            totals["mapped"] += 1
        for k in ("new", "cur", "done", "dlq", "quarantine"):
            totals[k] += counts[k]

        rows.append(
            {
                "team": team,
                "repo_path": repo_path,
                "mapped": mapped,
                "new": counts["new"],
                "oldest_new": _fmt_age(oldest_new),
                "cur": counts["cur"],
                "done": counts["done"],
                "dlq": counts["dlq"],
                "quarantine": counts["quarantine"],
            }
        )

    daemon = coord_daemon.read_heartbeat(bdir)
    return {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "daemon": daemon,
        "totals": totals,
        "teams": rows,
    }


def render_html(
    snap: dict[str, Any],
    *,
    refresh_sec: int = DEFAULT_REFRESH_SECONDS,
    server_url: str = f"http://{DEFAULT_HOST}:{DEFAULT_PORT}/",
) -> str:
    """Render the Fleet Queue Dashboard HTML with clickable TEAM column buttons."""
    meta = f'<meta http-equiv="refresh" content="{int(refresh_sec)}">' if refresh_sec > 0 else ""
    totals = snap["totals"]
    daemon = snap.get("daemon") or {}
    d_status = str(daemon.get("status") or "stopped").upper()
    d_pid = daemon.get("pid")
    d_age = daemon.get("age_seconds")
    daemon_text = f"{d_status}" + (f" · pid {d_pid} · {d_age}s ago" if d_pid else "")

    trs: list[str] = []
    for row in snap["teams"]:
        team = str(row["team"])
        esc_team = html.escape(team)
        active = "1" if (row["new"] > 0 or row["cur"] > 0) else "0"
        if row["mapped"]:
            vscode_href = html.escape("vscode://file" + str(row["repo_path"]), quote=True)
            team_cell = (
                f'<button class="team-btn" data-team="{esc_team}" data-href="{vscode_href}" '
                f'onclick="focusTeam(this.dataset.team, this.dataset.href)" '
                f'title="Focus existing workspace for {esc_team} (or open if closed)">'
                f"{esc_team}</button>"
            )
        else:
            team_cell = f'<span class="muted">{esc_team}</span>'
        new_cls = "badge-warn" if row["new"] > 0 else "badge-ok"
        dlq_cls = "badge-err" if row["dlq"] > 0 else "badge-ok"
        trs.append(
            f'<tr data-team="{esc_team.lower()}" data-active="{active}">'
            f"<td>{team_cell}</td>"
            f'<td><span class="{new_cls}">{row["new"]}</span></td>'
            f"<td>{html.escape(str(row['oldest_new']))}</td>"
            f"<td>{row['cur']}</td>"
            f"<td>{row['done']}</td>"
            f'<td><span class="{dlq_cls}">{row["dlq"]}</span></td>'
            f"<td>{row['quarantine']}</td>"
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
  body {{ margin:0; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif; background:var(--bg); color:var(--text); padding:24px; }}
  header {{ display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px; margin-bottom:16px; }}
  h1 {{ margin:0; font-size:20px; }}
  .meta {{ color:var(--muted); font-size:13px; }}
  .controls {{ display:flex; gap:10px; margin-bottom:14px; }}
  input[type=search], .ctrl-btn {{ background:var(--panel); border:1px solid var(--border); color:var(--text); padding:7px 12px; border-radius:8px; font-size:13px; }}
  .ctrl-btn {{ cursor:pointer; }}
  .ctrl-btn.active {{ border-color:var(--accent); color:var(--accent); }}
  table {{ width:100%; border-collapse:collapse; background:var(--panel); border:1px solid var(--border); border-radius:10px; overflow:hidden; font-size:13px; }}
  th, td {{ padding:10px 12px; border-bottom:1px solid var(--border); text-align:left; }}
  th {{ color:var(--muted); font-size:12px; text-transform:uppercase; }}
  .team-btn {{ background:transparent; border:1px solid var(--border); color:var(--accent); font-family:ui-monospace,SFMono-Regular,Menlo,monospace; font-weight:600; padding:4px 10px; border-radius:6px; cursor:pointer; }}
  .team-btn:hover {{ border-color:var(--accent); background:rgba(88,166,255,.12); }}
  .muted {{ color:var(--muted); font-family:ui-monospace,SFMono-Regular,Menlo,monospace; }}
  .badge-warn {{ background:rgba(210,153,34,.2); color:var(--warn); padding:2px 8px; border-radius:999px; font-weight:700; }}
  .badge-err {{ background:rgba(248,81,73,.2); color:var(--err); padding:2px 8px; border-radius:999px; font-weight:700; }}
  .badge-ok {{ color:var(--muted); }}
</style>
</head>
<body>
<header>
  <h1>agentteams-coord Fleet Queue Dashboard</h1>
  <div class="meta">Updated: {html.escape(str(snap['generated_at']))} · Daemon: {html.escape(daemon_text)} · Teams: {totals['teams']} (mapped: {totals['mapped']}) · NEW: {totals['new']} · CUR: {totals['cur']} · DONE: {totals['done']} · DLQ: {totals['dlq']}</div>
</header>
<div class="controls">
  <input id="q" type="search" placeholder="Filter teams..." oninput="applyFilter()">
  <button id="btnActive" class="ctrl-btn" onclick="toggleActive()">Active queues only</button>
</div>
<table>
  <thead>
    <tr><th>Team</th><th>New</th><th>Oldest</th><th>Cur</th><th>Done</th><th>DLQ</th><th>Quar</th></tr>
  </thead>
  <tbody id="rows">
    {"".join(trs)}
  </tbody>
</table>
<script>
const SERVER_URL = {json.dumps(server_url)};
let onlyActive = false;
function focusTeam(team, fallbackHref) {{
  fetch(SERVER_URL + 'api/focus?team=' + encodeURIComponent(team), {{ method: 'POST' }})
    .then(r => {{ if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); }})
    .then(d => {{ if (!d || !d.ok) throw new Error('focus failed'); }})
    .catch(() => {{ if (fallbackHref) window.location.href = fallbackHref; }});
}}
function toggleActive() {{
  onlyActive = !onlyActive;
  document.getElementById('btnActive').classList.toggle('active', onlyActive);
  applyFilter();
}}
function applyFilter() {{
  const q = document.getElementById('q').value.trim().toLowerCase();
  for (const tr of document.querySelectorAll('#rows tr')) {{
    const matchQ = !q || tr.dataset.team.includes(q);
    const matchA = !onlyActive || tr.dataset.active === '1';
    tr.style.display = (matchQ && matchA) ? '' : 'none';
  }}
}}
</script>
</body>
</html>
"""


def focus_or_open_workspace(repo_path: Path) -> dict[str, Any]:
    """Focus an open editor window for *repo_path* by exact workspace segment, or open it."""
    repo_name = repo_path.name
    try:
        res = subprocess.run(
            ["osascript", "-e", _APPLESCRIPT_FOCUS, repo_name],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        out = res.stdout.strip()
        if res.returncode == 0 and (out.startswith("focused:") or out.startswith("space_switched:")):
            return {"ok": True, "action": out, "workspace": str(repo_path)}
    except (OSError, subprocess.SubprocessError) as exc:
        _LOG.debug("osascript focus skipped for %s: %s", repo_path, exc)

    code_bin = shutil.which("code") or ("/opt/homebrew/bin/code" if Path("/opt/homebrew/bin/code").is_file() else None)
    if code_bin:
        subprocess.Popen([code_bin, str(repo_path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return {"ok": True, "action": "opened_cli", "workspace": str(repo_path)}
    return {"ok": False, "action": "not_found", "workspace": str(repo_path)}


class _ReusableThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True


def serve_dashboard(
    *,
    bus_dir: Path | None = None,
    teams_file: Path | None = None,
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    refresh_sec: int = DEFAULT_REFRESH_SECONDS,
    open_browser: bool = True,
) -> int:
    """Run the local Fleet Queue Dashboard HTTP server on ``http://<host>:<port>/``."""
    bdir = (bus_dir or DEFAULT_BUS_DIR).expanduser()
    tfile = (teams_file or default_teams_file()).expanduser()
    server_url = f"http://{host}:{port}/"

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            snap = collect_snapshot(bdir, tfile)
            if parsed.path == "/api/snapshot":
                body = json.dumps(snap, indent=2).encode("utf-8")
                ctype = "application/json; charset=utf-8"
            else:
                body = render_html(snap, refresh_sec=refresh_sec, server_url=server_url).encode("utf-8")
                ctype = "text/html; charset=utf-8"
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            if parsed.path != "/api/focus":
                self.send_error(404)
                return
            qs = parse_qs(parsed.query)
            team = (qs.get("team") or [""])[0].strip()
            roots = load_team_roots_file(tfile, require_mode_0600=False) if tfile.is_file() else {}
            repo_path = roots.get(team)
            if not repo_path:
                body = json.dumps({"ok": False, "error": "unknown team"}).encode("utf-8")
                self.send_response(404)
            else:
                body = json.dumps(focus_or_open_workspace(repo_path)).encode("utf-8")
                self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    _stop_existing_dashboard(bdir)
    httpd = _ReusableThreadingHTTPServer((host, port), Handler)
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
    ap.add_argument("--no-open", action="store_true", help="Do not open the dashboard URL in the browser")
    args = ap.parse_args(argv)
    return serve_dashboard(
        bus_dir=args.bus_dir,
        teams_file=args.teams_file,
        host=args.host,
        port=args.port,
        refresh_sec=args.refresh,
        open_browser=not args.no_open,
    )


if __name__ == "__main__":
    raise SystemExit(main())
