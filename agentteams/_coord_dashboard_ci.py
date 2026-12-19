"""_coord_dashboard_ci.py — Local CI live status & stacked modal view for ``coord_dashboard``.

Carved into an internal helper so ``agentteams/coord_dashboard.py`` stays under the CH-07 ceiling.
Reads live active local-CI runs from ``~/.local/state/agentteams/local-ci/<repo-id>/active/<pid>.json``
(filtering out dead PIDs) and recent completed receipts from ``~/.local/state/agentteams/local-ci/<repo-id>/*.json``.

Stdlib only.
"""

from __future__ import annotations

import datetime as _dt
import html as _html
import json
import logging
import os
from pathlib import Path
from typing import Any

from agentteams.local_ci import LocalCIError, derive_repo_id

_LOG = logging.getLogger(__name__)
_MAX_RECENT_RECEIPTS = 10


def _default_state_root(receipt_dir: Path | None = None) -> Path:
    return receipt_dir if receipt_dir is not None else (Path.home() / ".local" / "state" / "agentteams" / "local-ci")


def _pid_alive(pid: int) -> bool:
    if not isinstance(pid, int) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _elapsed_seconds(started_at_utc: str) -> float | None:
    try:
        dt = _dt.datetime.strptime(started_at_utc, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=_dt.timezone.utc)
    except ValueError:
        return None
    return round(max(0.0, (_dt.datetime.now(_dt.timezone.utc) - dt).total_seconds()), 1)


def _read_json_regular(path: Path) -> dict[str, Any] | None:
    if not path.is_file() or path.is_symlink():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        _LOG.debug("skipping unreadable local-ci state %s: %s", path, exc)
        return None
    return data if isinstance(data, dict) else None


def _read_repo_ci_state(repo_id: str, state_root: Path) -> dict[str, Any]:
    repo_dir = state_root / repo_id
    active_runs: list[dict[str, Any]] = []
    recent_receipts: list[dict[str, Any]] = []
    if not repo_dir.is_dir() or repo_dir.is_symlink():
        return {"repo_id": repo_id, "executing_count": 0, "active_runs": [], "recent_receipts": []}

    # Recent completed receipts (newest first by mtime)
    rcpt_files = [p for p in repo_dir.glob("*.json") if p.is_file() and not p.is_symlink()]
    rcpt_files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    last_durations: dict[str, float] = {}
    for p in rcpt_files[:_MAX_RECENT_RECEIPTS]:
        data = _read_json_regular(p)
        if data is None:
            continue
        if not last_durations and isinstance(data.get("checks"), list):
            for c in data["checks"]:
                if isinstance(c, dict) and isinstance(c.get("name"), str) and isinstance(c.get("duration_s"), (int, float)):
                    last_durations[c["name"]] = float(c["duration_s"])
        recent_receipts.append({
            "commit_sha": str(data.get("commit_sha") or ""),
            "overall_status": str(data.get("overall_status") or "unknown"),
            "container_leg": str(data.get("container_leg") or "not_configured"),
            "clean_tree": bool(data.get("clean_tree", False)),
            "finished_at_utc": str(data.get("finished_at_utc") or ""),
            "checks": data.get("checks") if isinstance(data.get("checks"), list) else [],
        })

    # Active runs (pruning dead PIDs)
    active_dir = repo_dir / "active"
    if active_dir.is_dir() and not active_dir.is_symlink():
        for p in sorted(active_dir.glob("*.json")):
            data = _read_json_regular(p)
            if data is None:
                continue
            pid = data.get("pid")
            if not isinstance(pid, int) or not _pid_alive(pid):
                continue
            elapsed = _elapsed_seconds(str(data.get("started_at_utc") or ""))
            checks = data.get("checks") if isinstance(data.get("checks"), list) else []
            enriched_checks: list[dict[str, Any]] = []
            est_remaining = 0.0
            for chk in checks:
                if not isinstance(chk, dict):
                    continue
                name = str(chk.get("name") or "")
                status = str(chk.get("status") or "pending")
                eta_s = last_durations.get(name)
                if status in ("running", "pending") and eta_s is not None:
                    est_remaining += eta_s
                enriched_checks.append({
                    "name": name,
                    "status": status,
                    "duration_s": chk.get("duration_s"),
                    "eta_s": round(eta_s, 1) if eta_s is not None else None,
                    "exit_code": chk.get("exit_code"),
                })
            active_runs.append({
                "pid": pid,
                "commit_sha": str(data.get("commit_sha") or ""),
                "started_at_utc": str(data.get("started_at_utc") or ""),
                "elapsed_s": elapsed,
                "current_check": str(data.get("current_check") or ""),
                "checks_total": int(data.get("checks_total") or len(enriched_checks)),
                "checks_completed": int(data.get("checks_completed") or 0),
                "est_remaining_s": round(est_remaining, 1) if est_remaining > 0 else None,
                "checks": enriched_checks,
            })

    return {
        "repo_id": repo_id,
        "executing_count": len(active_runs),
        "active_runs": active_runs,
        "recent_receipts": recent_receipts,
    }


def _build_tooltip(team: str, info: dict[str, Any]) -> str:
    active = info.get("active_runs") or []
    recent = info.get("recent_receipts") or []
    lines: list[str] = []
    if active:
        lines.append(f"{team}: {len(active)} local CI run(s) executing")
        for run in active:
            sha = str(run.get("commit_sha") or "")[:10]
            cur = str(run.get("current_check") or "")
            done = run.get("checks_completed", 0)
            tot = run.get("checks_total", 0)
            el = run.get("elapsed_s")
            rem = run.get("est_remaining_s")
            eta_txt = f", ETA ~{rem}s" if rem is not None else ""
            lines.append(f"• pid {run.get('pid')} ({sha}): {cur} [{done}/{tot}] ({el}s elapsed{eta_txt})")
            for chk in run.get("checks") or []:
                lines.append(f"    - {chk.get('name')}: {chk.get('status')}")
    elif recent:
        latest = recent[0]
        sha = str(latest.get("commit_sha") or "")[:10]
        st = str(latest.get("overall_status") or "").upper()
        lines.append(f"{team}: 0 executing · latest {sha} {st} ({latest.get('finished_at_utc')})")
        for chk in latest.get("checks") or []:
            if isinstance(chk, dict):
                lines.append(f"  • {chk.get('name')}: {chk.get('status')} ({chk.get('duration_s')}s)")
    else:
        lines.append(f"{team}: 0 local CIs executing (no receipts yet)")
    return "\n".join(lines)


def collect_team_local_ci(
    team_roots: dict[str, Path],
    *,
    receipt_dir: Path | None = None,
) -> dict[str, dict[str, Any]]:
    """Return ``{team_slug: {executing_count, tooltip, repo_id, ...}}`` for all mapped teams."""
    state_root = _default_state_root(receipt_dir)
    out: dict[str, dict[str, Any]] = {}
    for team, root in team_roots.items():
        if not root.is_dir():
            continue
        try:
            repo_id = derive_repo_id(root)
        except LocalCIError as exc:
            _LOG.debug("skipping non-git team root %s: %s", root, exc)
            continue
        info = _read_repo_ci_state(repo_id, state_root)
        info["tooltip"] = _build_tooltip(team, info)
        out[team] = info
    return out


def get_team_local_ci_detail(
    team: str,
    team_roots: dict[str, Path],
    *,
    receipt_dir: Path | None = None,
) -> dict[str, Any]:
    """Return full local-CI detail JSON for ``GET /api/local-ci?team=<slug>``."""
    root = team_roots.get(team)
    if root is None or not root.is_dir():
        return {"team": team, "repo_id": None, "executing_count": 0, "active_runs": [], "recent_receipts": []}
    try:
        repo_id = derive_repo_id(root)
    except LocalCIError:
        return {"team": team, "repo_id": None, "executing_count": 0, "active_runs": [], "recent_receipts": []}
    info = _read_repo_ci_state(repo_id, _default_state_root(receipt_dir))
    return {"team": team, **info}


def render_ci_cell_html(team: str, ci_executing: int, ci_tooltip: str) -> str:
    """Render the server-side ``<td>`` cell for the ``# CIs Executing`` column."""
    cls = "ci-pill ci-pill-active" if ci_executing > 0 else "ci-pill ci-pill-idle"
    return (
        f"<td><button class=\"{cls}\" data-team=\"{_html.escape(team)}\" "
        f"title=\"{_html.escape(ci_tooltip)}\" "
        f"onclick=\"openCiModal(this.dataset.team)\">{ci_executing}</button></td>"
    )


CI_MODAL_CSS = """
  .ci-pill { background: #1e293b; color: #cbd5e1; border: 1px solid #334155; border-radius: 999px;
             padding: 2px 10px; font-weight: 700; cursor: pointer; font-size: 0.85rem; }
  .ci-pill:hover { border-color: #38bdf8; color: #f8fafc; }
  .ci-pill-active { background: #1d4ed8; color: #f8fafc; border-color: #60a5fa; }
  .ci-backdrop { position: fixed; inset: 0; background: rgba(15, 23, 42, 0.58);
                 backdrop-filter: blur(2px); display: flex; align-items: center;
                 justify-content: center; z-index: 1000; padding: 5vh 6vw; }
  .ci-backdrop[hidden] { display: none; }
  .ci-page { background: #0f172a; color: #e2e8f0; border: 1px solid #334155; border-radius: 14px;
             width: min(940px, 88vw); max-height: 86vh; overflow-y: auto; padding: 22px 26px;
             box-shadow: 0 24px 64px rgba(0, 0, 0, 0.55); }
  .ci-page-hdr { display: flex; justify-content: space-between; align-items: center;
                 border-bottom: 1px solid #1e293b; padding-bottom: 12px; margin-bottom: 16px; }
  .ci-page-hdr h2 { margin: 0; font-size: 1.15rem; }
  .ci-close-btn { background: #1e293b; color: #cbd5e1; border: 1px solid #475569;
                  border-radius: 6px; padding: 4px 10px; cursor: pointer; }
  .ci-close-btn:hover { background: #334155; color: #fff; }
  .ci-card { background: #1e293b; border: 1px solid #334155; border-radius: 8px;
             padding: 12px 14px; margin-bottom: 12px; }
"""

CI_MODAL_HTML = """
<div id="ciBackdrop" class="ci-backdrop" hidden role="dialog" aria-modal="true" aria-labelledby="ciPageTitle" onclick="if(event.target===this){closeCiModal();}">
  <div class="ci-page" onclick="event.stopPropagation()">
    <div class="ci-page-hdr">
      <div>
        <h2 id="ciPageTitle">Local CI Summary</h2>
        <div id="ciPageMeta" class="meta">Click anywhere on the dashboard in the margins to dismiss.</div>
      </div>
      <button class="ci-close-btn" onclick="closeCiModal()" aria-label="Close Local CI Summary">Close</button>
    </div>
    <div id="ciPageBody" class="meta">Loading local CI status...</div>
  </div>
</div>
"""

CI_MODAL_JS = """
let openCiTeam = null;
function openCiModal(team) {
  openCiTeam = String(team || "");
  const bd = document.getElementById("ciBackdrop");
  const title = document.getElementById("ciPageTitle");
  const body = document.getElementById("ciPageBody");
  if (title) title.textContent = "Local CI Execution — " + openCiTeam;
  if (body) body.textContent = "Loading local CI status...";
  if (bd) bd.hidden = false;
  refreshCiModal();
}
function closeCiModal() {
  openCiTeam = null;
  const bd = document.getElementById("ciBackdrop");
  if (bd) bd.hidden = true;
}
function refreshCiModal() {
  if (!openCiTeam) return;
  fetch(SERVER_URL + "api/local-ci?team=" + encodeURIComponent(openCiTeam), { cache: "no-store" })
    .then(r => r.json())
    .then(data => {
      const body = document.getElementById("ciPageBody");
      const meta = document.getElementById("ciPageMeta");
      if (meta) meta.textContent = "Repo ID: " + String(data.repo_id || "unmapped") + " · Executing: " + (data.executing_count || 0) + " · Click dashboard margin or press Esc to close";
      if (!body) return;
      let html = "";
      const active = Array.isArray(data.active_runs) ? data.active_runs : [];
      html += "<h3>Executing Local CIs (" + active.length + ")</h3>";
      if (!active.length) {
        html += "<p class=\\"meta\\">No local CI runs currently executing for this team.</p>";
      } else {
        active.forEach(run => {
          const sha = escHtml(String(run.commit_sha || "").slice(0, 12));
          const eta = run.est_remaining_s != null ? (" · Est. remaining: ~" + run.est_remaining_s + "s") : "";
          html += "<div class=\\"ci-card\\"><div><strong>PID " + escHtml(String(run.pid || "")) + "</strong> · commit <code>" + sha + "</code> · " + (run.checks_completed || 0) + "/" + (run.checks_total || 0) + " checks · " + (run.elapsed_s || 0) + "s elapsed" + escHtml(eta) + "</div>";
          const rows = (run.checks || []).map(c => "<tr><td>" + escHtml(String(c.name || "")) + "</td><td>" + escHtml(String(c.status || "")) + "</td><td>" + (c.duration_s != null ? (c.duration_s + "s") : "—") + "</td><td>" + (c.eta_s != null ? ("~" + c.eta_s + "s") : "—") + "</td></tr>").join("");
          html += "<table><thead><tr><th>Check</th><th>Status</th><th>Duration</th><th>ETA</th></tr></thead><tbody>" + rows + "</tbody></table></div>";
        });
      }
      const recent = Array.isArray(data.recent_receipts) ? data.recent_receipts : [];
      html += "<h3>Recent Local CI Receipts (" + recent.length + ")</h3>";
      if (!recent.length) {
        html += "<p class=\\"meta\\">No completed local CI receipts found yet.</p>";
      } else {
        recent.forEach(rcpt => {
          const sha = escHtml(String(rcpt.commit_sha || "").slice(0, 12));
          const st = String(rcpt.overall_status || "").toUpperCase();
          const cls = st === "PASS" ? "badge-ok" : "badge-err";
          html += "<div class=\\"ci-card\\"><div><code>" + sha + "</code> · <span class=\\"" + cls + "\\">" + escHtml(st) + "</span> · container: " + escHtml(String(rcpt.container_leg || "not_configured")) + " · " + escHtml(String(rcpt.finished_at_utc || "")) + "</div>";
          const crows = (rcpt.checks || []).map(c => "<tr><td>" + escHtml(String(c.name || "")) + "</td><td>" + escHtml(String(c.status || "")) + "</td><td>" + escHtml(String(c.exit_code)) + "</td><td>" + escHtml(String(c.duration_s)) + "s</td></tr>").join("");
          html += "<table><thead><tr><th>Check</th><th>Status</th><th>RC</th><th>Duration</th></tr></thead><tbody>" + crows + "</tbody></table></div>";
        });
      }
      body.innerHTML = html;
    })
    .catch(() => {});
}
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && openCiTeam) closeCiModal();
});
"""
