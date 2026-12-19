"""_coord_dashboard_ci.py — Unified Local + GitHub Actions CI live status & modal view for ``coord_dashboard``.

Carved into an internal helper so ``agentteams/coord_dashboard.py`` stays under the CH-07 ceiling.
Combines:
1. Live active local-CI runs from ``~/.local/state/agentteams/local-ci/<repo-id>/active/<pid>.json``
   (filtering out dead PIDs) and recent completed receipts from ``~/.local/state/agentteams/local-ci/<repo-id>/*.json``.
2. Live active & recent GitHub Actions workflow runs (``in_progress``, ``queued``, ``waiting``,
   ``pending``, ``requested``) via a short-TTL thread-safe background cache so ``/api/snapshot``
   stays non-blocking.

Stdlib only.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import datetime as _dt
import html as _html
import json
import logging
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
import time
from typing import Any, Callable

from agentteams.local_ci import LocalCIError, derive_repo_id

_LOG = logging.getLogger(__name__)
_MAX_RECENT_RECEIPTS = 10
_MAX_RECENT_CLOUD_RUNS = 8
CLOUD_CI_CACHE_TTL_SECONDS = 25.0
_CLOUD_CI_ACTIVE_STATUSES = frozenset({"in_progress", "queued", "waiting", "pending", "requested"})
_GH_SLUG_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_GH_URL_RE = re.compile(
    r"^(?:https?://github\.com/|ssh://git@github\.com/|git@github\.com:)([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?/?$"
)

_CACHE_LOCK = threading.Lock()
_REPO_META_CACHE: dict[str, tuple[float, str | None, str | None]] = {}
_CLOUD_CI_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_CLOUD_REFRESH_IN_FLIGHT: set[str] = set()


def _default_state_root(receipt_dir: Path | None = None) -> Path:
    return receipt_dir if receipt_dir is not None else (Path.home() / ".local" / "state" / "agentteams" / "local-ci")


def _cloud_ci_enabled() -> bool:
    return os.environ.get("AGENTTEAMS_DASHBOARD_CLOUD_CI", "1").strip().lower() not in {"0", "false", "no", "off"}


def _find_gh_binary() -> str | None:
    found = shutil.which("gh")
    if found:
        return found
    for candidate in ("/opt/homebrew/bin/gh", "/usr/local/bin/gh", "/usr/bin/gh"):
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return None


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
    raw = str(started_at_utc or "").strip()
    if not raw:
        return None
    try:
        dt = _dt.datetime.strptime(raw, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=_dt.timezone.utc)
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


def _parse_github_slug(remote_url: str) -> str | None:
    m = _GH_URL_RE.match(str(remote_url or "").strip())
    if not m:
        return None
    slug = m.group(1)
    return slug if _GH_SLUG_RE.fullmatch(slug) else None


def _resolve_repo_meta(root: Path) -> tuple[str | None, str | None]:
    """Return cached ``(repo_id, github_slug)`` for *root*, invalidated on ``.git/config`` mtime."""
    try:
        resolved = str(root.resolve())
    except OSError:
        return None, None
    cfg_mtime = 0.0
    git_entry = root / ".git"
    cfg_path = (git_entry / "config") if git_entry.is_dir() else git_entry
    try:
        cfg_mtime = cfg_path.stat().st_mtime
    except OSError:
        cfg_mtime = 0.0

    with _CACHE_LOCK:
        cached = _REPO_META_CACHE.get(resolved)
        if cached is not None and cached[0] == cfg_mtime:
            return cached[1], cached[2]

    repo_id: str | None = None
    try:
        repo_id = derive_repo_id(root)
    except LocalCIError as exc:
        _LOG.debug("skipping non-git team root %s: %s", root, exc)

    gh_slug: str | None = None
    if repo_id is not None:
        try:
            proc = subprocess.run(
                ["git", "-C", resolved, "remote", "get-url", "origin"],
                capture_output=True,
                text=True,
                timeout=3.0,
                check=False,
            )
            if proc.returncode == 0:
                gh_slug = _parse_github_slug(proc.stdout.strip())
        except (OSError, subprocess.SubprocessError) as exc:
            _LOG.debug("git remote lookup failed for %s: %s", resolved, exc)

    with _CACHE_LOCK:
        _REPO_META_CACHE[resolved] = (cfg_mtime, repo_id, gh_slug)
    return repo_id, gh_slug


def _empty_cloud_state(error: str | None = None) -> dict[str, Any]:
    return {
        "cloud_executing_count": 0,
        "cloud_active_runs": [],
        "cloud_recent_runs": [],
        "cloud_error": error,
    }


def _safe_github_url(url: str) -> str:
    raw = str(url or "").strip()
    return raw if raw.startswith("https://github.com/") else ""


def _parse_cloud_runs_payload(payload: dict[str, Any]) -> dict[str, Any]:
    raw_runs = payload.get("workflow_runs")
    if not isinstance(raw_runs, list):
        return _empty_cloud_state()
    active_runs: list[dict[str, Any]] = []
    recent_runs: list[dict[str, Any]] = []
    for run in raw_runs:
        if not isinstance(run, dict):
            continue
        status = str(run.get("status") or "").strip().lower()
        started = str(run.get("run_started_at") or run.get("created_at") or "")
        entry = {
            "id": run.get("id"),
            "name": str(run.get("name") or run.get("display_title") or "Workflow"),
            "display_title": str(run.get("display_title") or ""),
            "head_branch": str(run.get("head_branch") or ""),
            "head_sha": str(run.get("head_sha") or "")[:12],
            "status": status or "unknown",
            "conclusion": str(run.get("conclusion") or ""),
            "event": str(run.get("event") or ""),
            "started_at_utc": started,
            "updated_at_utc": str(run.get("updated_at") or ""),
            "elapsed_s": _elapsed_seconds(started) if status in _CLOUD_CI_ACTIVE_STATUSES else None,
            "html_url": _safe_github_url(str(run.get("html_url") or "")),
        }
        if status in _CLOUD_CI_ACTIVE_STATUSES:
            active_runs.append(entry)
        elif len(recent_runs) < _MAX_RECENT_CLOUD_RUNS:
            recent_runs.append(entry)
    return {
        "cloud_executing_count": len(active_runs),
        "cloud_active_runs": active_runs,
        "cloud_recent_runs": recent_runs,
        "cloud_error": None,
    }


def _fetch_github_actions_runs(slug: str, *, timeout: float = 5.0) -> dict[str, Any]:
    if not _GH_SLUG_RE.fullmatch(slug):
        return _empty_cloud_state("invalid github slug")
    gh_bin = _find_gh_binary()
    if not gh_bin:
        return _empty_cloud_state("gh CLI not found")
    try:
        proc = subprocess.run(
            [gh_bin, "api", f"repos/{slug}/actions/runs?per_page=12"],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        _LOG.debug("gh actions poll failed for %s: %s", slug, exc)
        return _empty_cloud_state(str(exc))
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip().splitlines()
        return _empty_cloud_state(err[0] if err else f"gh exit {proc.returncode}")
    try:
        payload = json.loads(proc.stdout)
    except ValueError as exc:
        return _empty_cloud_state(f"invalid gh json: {exc}")
    if not isinstance(payload, dict):
        return _empty_cloud_state("unexpected gh payload")
    return _parse_cloud_runs_payload(payload)


def _refresh_cloud_slugs_async(
    slugs: list[str],
    *,
    cloud_fetcher: Callable[[str], dict[str, Any]] | None = None,
) -> None:
    to_fetch: list[str] = []
    with _CACHE_LOCK:
        for slug in slugs:
            if slug and slug not in _CLOUD_REFRESH_IN_FLIGHT:
                _CLOUD_REFRESH_IN_FLIGHT.add(slug)
                to_fetch.append(slug)
    if not to_fetch:
        return

    fetcher = cloud_fetcher or _fetch_github_actions_runs

    def _worker(slug: str) -> None:
        try:
            state = fetcher(slug)
            with _CACHE_LOCK:
                _CLOUD_CI_CACHE[slug] = (time.monotonic(), state)
        finally:
            with _CACHE_LOCK:
                _CLOUD_REFRESH_IN_FLIGHT.discard(slug)

    def _run_pool() -> None:
        with ThreadPoolExecutor(max_workers=min(6, len(to_fetch))) as pool:
            for slug in to_fetch:
                pool.submit(_worker, slug)

    threading.Thread(target=_run_pool, daemon=True, name="coord-dashboard-cloud-ci").start()


def _get_cloud_ci_state(
    slug: str | None,
    *,
    sync: bool = False,
    ttl_seconds: float = CLOUD_CI_CACHE_TTL_SECONDS,
    cloud_fetcher: Callable[[str], dict[str, Any]] | None = None,
) -> tuple[dict[str, Any], bool]:
    """Return ``(cloud_state, needs_async_refresh)`` for *slug*."""
    if not slug:
        return _empty_cloud_state(), False
    now_mono = time.monotonic()
    with _CACHE_LOCK:
        cached = _CLOUD_CI_CACHE.get(slug)
    if cached is not None and (now_mono - cached[0]) < ttl_seconds:
        return cached[1], False
    if sync:
        fetcher = cloud_fetcher or _fetch_github_actions_runs
        state = fetcher(slug)
        with _CACHE_LOCK:
            _CLOUD_CI_CACHE[slug] = (time.monotonic(), state)
        return state, False
    return (cached[1] if cached is not None else _empty_cloud_state()), True


def _read_repo_ci_state(repo_id: str, state_root: Path) -> dict[str, Any]:
    repo_dir = state_root / repo_id
    active_runs: list[dict[str, Any]] = []
    recent_receipts: list[dict[str, Any]] = []
    if not repo_dir.is_dir() or repo_dir.is_symlink():
        return {"repo_id": repo_id, "local_executing_count": 0, "executing_count": 0, "active_runs": [], "recent_receipts": []}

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
        "local_executing_count": len(active_runs),
        "executing_count": len(active_runs),
        "active_runs": active_runs,
        "recent_receipts": recent_receipts,
    }


def _merge_cloud_state(info: dict[str, Any], cloud: dict[str, Any], github_repo: str | None) -> dict[str, Any]:
    local_n = int(info.get("local_executing_count", len(info.get("active_runs") or [])))
    cloud_n = int(cloud.get("cloud_executing_count", 0))
    return {
        **info,
        "github_repo": github_repo,
        "local_executing_count": local_n,
        "cloud_executing_count": cloud_n,
        "executing_count": local_n + cloud_n,
        "cloud_active_runs": cloud.get("cloud_active_runs") or [],
        "cloud_recent_runs": cloud.get("cloud_recent_runs") or [],
        "cloud_error": cloud.get("cloud_error"),
    }


def _build_tooltip(team: str, info: dict[str, Any]) -> str:
    active_local = info.get("active_runs") or []
    active_cloud = info.get("cloud_active_runs") or []
    recent_local = info.get("recent_receipts") or []
    recent_cloud = info.get("cloud_recent_runs") or []
    total_exec = len(active_local) + len(active_cloud)
    lines: list[str] = []
    if total_exec > 0:
        lines.append(
            f"{team}: {total_exec} CI run(s) executing ({len(active_local)} local, {len(active_cloud)} GitHub Actions)"
        )
        for run in active_cloud:
            el = f", {run['elapsed_s']}s elapsed" if run.get("elapsed_s") is not None else ""
            lines.append(
                f"• [GHA] {run.get('name')} ({run.get('head_branch') or run.get('head_sha')}, {run.get('status')}{el})"
            )
        for run in active_local:
            sha = str(run.get("commit_sha") or "")[:10]
            cur = str(run.get("current_check") or "")
            done = run.get("checks_completed", 0)
            tot = run.get("checks_total", 0)
            el = run.get("elapsed_s")
            rem = run.get("est_remaining_s")
            eta_txt = f", ETA ~{rem}s" if rem is not None else ""
            lines.append(f"• [Local] pid {run.get('pid')} ({sha}): {cur} [{done}/{tot}] ({el}s elapsed{eta_txt})")
            for chk in run.get("checks") or []:
                lines.append(f"    - {chk.get('name')}: {chk.get('status')}")
    elif recent_local or recent_cloud:
        parts: list[str] = []
        if recent_cloud:
            rc = recent_cloud[0]
            parts.append(f"GHA {rc.get('name')} {str(rc.get('conclusion') or rc.get('status')).upper()}")
        if recent_local:
            rl = recent_local[0]
            parts.append(f"local {str(rl.get('commit_sha') or '')[:10]} {str(rl.get('overall_status') or '').upper()}")
        lines.append(f"{team}: 0 executing · latest " + " · ".join(parts))
        if recent_local:
            for chk in recent_local[0].get("checks") or []:
                if isinstance(chk, dict):
                    lines.append(f"  • {chk.get('name')}: {chk.get('status')} ({chk.get('duration_s')}s)")
    else:
        lines.append(f"{team}: 0 CIs executing (no local receipts or GitHub Actions runs found)")
    return "\n".join(lines)


def collect_team_local_ci(
    team_roots: dict[str, Path],
    *,
    receipt_dir: Path | None = None,
    include_cloud: bool | None = None,
    cloud_fetcher: Callable[[str], dict[str, Any]] | None = None,
) -> dict[str, dict[str, Any]]:
    """Return ``{team_slug: {executing_count, tooltip, repo_id, ...}}`` for all mapped teams."""
    state_root = _default_state_root(receipt_dir)
    use_cloud = (
        include_cloud
        if include_cloud is not None
        else (cloud_fetcher is not None or (receipt_dir is None and _cloud_ci_enabled()))
    )
    out: dict[str, dict[str, Any]] = {}
    stale_slugs: list[str] = []
    for team, root in team_roots.items():
        if not root.is_dir():
            continue
        repo_id, gh_slug = _resolve_repo_meta(root)
        if repo_id is None:
            continue
        info = _read_repo_ci_state(repo_id, state_root)
        if use_cloud and gh_slug:
            cloud, needs_refresh = _get_cloud_ci_state(
                gh_slug, sync=(cloud_fetcher is not None), cloud_fetcher=cloud_fetcher
            )
            if needs_refresh:
                stale_slugs.append(gh_slug)
        else:
            cloud = _empty_cloud_state()
        merged = _merge_cloud_state(info, cloud, gh_slug)
        merged["tooltip"] = _build_tooltip(team, merged)
        out[team] = merged
    if stale_slugs:
        _refresh_cloud_slugs_async(stale_slugs, cloud_fetcher=cloud_fetcher)
    return out


def get_team_local_ci_detail(
    team: str,
    team_roots: dict[str, Path],
    *,
    receipt_dir: Path | None = None,
    include_cloud: bool | None = None,
    cloud_fetcher: Callable[[str], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Return full local + GitHub Actions CI detail JSON for ``GET /api/local-ci?team=<slug>``."""
    root = team_roots.get(team)
    if root is None or not root.is_dir():
        return {
            "team": team,
            "repo_id": None,
            "github_repo": None,
            "local_executing_count": 0,
            "cloud_executing_count": 0,
            "executing_count": 0,
            "active_runs": [],
            "recent_receipts": [],
            "cloud_active_runs": [],
            "cloud_recent_runs": [],
            "cloud_error": None,
        }
    repo_id, gh_slug = _resolve_repo_meta(root)
    if repo_id is None:
        return {
            "team": team,
            "repo_id": None,
            "github_repo": None,
            "local_executing_count": 0,
            "cloud_executing_count": 0,
            "executing_count": 0,
            "active_runs": [],
            "recent_receipts": [],
            "cloud_active_runs": [],
            "cloud_recent_runs": [],
            "cloud_error": None,
        }
    info = _read_repo_ci_state(repo_id, _default_state_root(receipt_dir))
    use_cloud = (
        include_cloud
        if include_cloud is not None
        else (cloud_fetcher is not None or (receipt_dir is None and _cloud_ci_enabled()))
    )
    if use_cloud and gh_slug:
        cloud, _ = _get_cloud_ci_state(gh_slug, sync=True, cloud_fetcher=cloud_fetcher)
    else:
        cloud = _empty_cloud_state()
    return {"team": team, **_merge_cloud_state(info, cloud, gh_slug)}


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
             width: min(960px, 90vw); max-height: 86vh; overflow-y: auto; padding: 22px 26px;
             box-shadow: 0 24px 64px rgba(0, 0, 0, 0.55); }
  .ci-page-hdr { display: flex; justify-content: space-between; align-items: center;
                 border-bottom: 1px solid #1e293b; padding-bottom: 12px; margin-bottom: 16px; }
  .ci-page-hdr h2 { margin: 0; font-size: 1.15rem; }
  .ci-close-btn { background: #1e293b; color: #cbd5e1; border: 1px solid #475569;
                  border-radius: 6px; padding: 4px 10px; cursor: pointer; }
  .ci-close-btn:hover { background: #334155; color: #fff; }
  .ci-card { background: #1e293b; border: 1px solid #334155; border-radius: 8px;
             padding: 12px 14px; margin-bottom: 12px; }
  .ci-link { color: #38bdf8; text-decoration: none; }
  .ci-link:hover { text-decoration: underline; }
"""

CI_MODAL_HTML = """
<div id="ciBackdrop" class="ci-backdrop" hidden role="dialog" aria-modal="true" aria-labelledby="ciPageTitle" onclick="if(event.target===this){closeCiModal();}">
  <div class="ci-page" onclick="event.stopPropagation()">
    <div class="ci-page-hdr">
      <div>
        <h2 id="ciPageTitle">CI Execution Summary</h2>
        <div id="ciPageMeta" class="meta">Click anywhere on the dashboard in the margins to dismiss.</div>
      </div>
      <button class="ci-close-btn" onclick="closeCiModal()" aria-label="Close CI Summary">Close</button>
    </div>
    <div id="ciPageBody" class="meta">Loading CI status...</div>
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
  if (title) title.textContent = "CI Execution — " + openCiTeam;
  if (body) body.textContent = "Loading CI status...";
  if (bd) bd.hidden = false;
  refreshCiModal();
}
function closeCiModal() {
  openCiTeam = null;
  const bd = document.getElementById("ciBackdrop");
  if (bd) bd.hidden = true;
}
function fmtCiSec(val) {
  if (val == null || isNaN(Number(val))) return "—";
  const s = Number(val);
  if (s < 60) return s + "s";
  return Math.floor(s / 60) + "m" + String(Math.floor(s % 60)).padStart(2, "0") + "s";
}
function refreshCiModal() {
  if (!openCiTeam) return;
  fetch(SERVER_URL + "api/local-ci?team=" + encodeURIComponent(openCiTeam), { cache: "no-store" })
    .then(r => { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); })
    .then(data => {
      const body = document.getElementById("ciPageBody");
      const meta = document.getElementById("ciPageMeta");
      const localN = Number(data.local_executing_count || 0);
      const cloudN = Number(data.cloud_executing_count || 0);
      const repoLabel = data.github_repo ? (data.github_repo + " (" + (data.repo_id || "—") + ")") : String(data.repo_id || "unmapped");
      if (meta) meta.textContent = "Repo: " + repoLabel + " · Executing: " + (data.executing_count || 0) + " (" + localN + " local, " + cloudN + " GitHub Actions) · Press Esc to close";
      if (!body) return;
      let html = "";
      const cActive = Array.isArray(data.cloud_active_runs) ? data.cloud_active_runs : [];
      html += "<h3>Executing GitHub Actions CIs (" + cActive.length + ")</h3>";
      if (!cActive.length) {
        const cerr = data.cloud_error ? (" (" + escHtml(String(data.cloud_error)) + ")") : "";
        html += "<p class=\\"meta\\">No GitHub Actions runs currently executing" + cerr + ".</p>";
      } else {
        const crows = cActive.map(run => {
          const link = run.html_url ? ("<a class=\\"ci-link\\" href=\\"" + escHtml(run.html_url) + "\\" target=\\"_blank\\" rel=\\"noopener\\">Open ↗</a>") : "—";
          return "<tr><td><strong>" + escHtml(String(run.name || "")) + "</strong></td><td><code>" + escHtml(String(run.head_branch || "")) + "</code></td><td><code>" + escHtml(String(run.head_sha || "")) + "</code></td><td><span class=\\"badge-live\\">" + escHtml(String(run.status || "").toUpperCase()) + "</span></td><td>" + escHtml(fmtCiSec(run.elapsed_s)) + "</td><td>" + link + "</td></tr>";
        }).join("");
        html += "<div class=\\"ci-card\\"><table><thead><tr><th>Workflow</th><th>Branch</th><th>Commit</th><th>Status</th><th>Elapsed</th><th>Run</th></tr></thead><tbody>" + crows + "</tbody></table></div>";
      }
      const active = Array.isArray(data.active_runs) ? data.active_runs : [];
      html += "<h3>Executing Local CIs (" + active.length + ")</h3>";
      if (!active.length) {
        html += "<p class=\\"meta\\">No local CI runs currently executing for this team.</p>";
      } else {
        active.forEach(run => {
          const sha = escHtml(String(run.commit_sha || "").slice(0, 12));
          const eta = run.est_remaining_s != null ? (" · Est. remaining: ~" + fmtCiSec(run.est_remaining_s)) : "";
          html += "<div class=\\"ci-card\\"><div><strong>PID " + escHtml(String(run.pid || "")) + "</strong> · commit <code>" + sha + "</code> · " + (run.checks_completed || 0) + "/" + (run.checks_total || 0) + " checks · " + escHtml(fmtCiSec(run.elapsed_s)) + " elapsed" + escHtml(eta) + "</div>";
          const rows = (run.checks || []).map(c => "<tr><td>" + escHtml(String(c.name || "")) + "</td><td>" + escHtml(String(c.status || "")) + "</td><td>" + escHtml(fmtCiSec(c.duration_s)) + "</td><td>" + (c.eta_s != null ? ("~" + escHtml(fmtCiSec(c.eta_s))) : "—") + "</td></tr>").join("");
          html += "<table><thead><tr><th>Check</th><th>Status</th><th>Duration</th><th>ETA</th></tr></thead><tbody>" + rows + "</tbody></table></div>";
        });
      }
      const cRecent = Array.isArray(data.cloud_recent_runs) ? data.cloud_recent_runs : [];
      if (cRecent.length) {
        html += "<h3>Recent GitHub Actions Runs (" + cRecent.length + ")</h3>";
        const rrows = cRecent.map(run => {
          const conc = String(run.conclusion || run.status || "").toUpperCase();
          const cls = conc === "SUCCESS" ? "badge-ok" : (conc === "CANCELLED" || conc === "SKIPPED" ? "badge-warn" : "badge-err");
          const link = run.html_url ? ("<a class=\\"ci-link\\" href=\\"" + escHtml(run.html_url) + "\\" target=\\"_blank\\" rel=\\"noopener\\">Open ↗</a>") : "—";
          return "<tr><td>" + escHtml(String(run.name || "")) + "</td><td><code>" + escHtml(String(run.head_branch || "")) + "</code></td><td><code>" + escHtml(String(run.head_sha || "")) + "</code></td><td><span class=\\"" + cls + "\\">" + escHtml(conc) + "</span></td><td>" + escHtml(String(run.updated_at_utc || "")) + "</td><td>" + link + "</td></tr>";
        }).join("");
        html += "<div class=\\"ci-card\\"><table><thead><tr><th>Workflow</th><th>Branch</th><th>Commit</th><th>Result</th><th>Updated</th><th>Run</th></tr></thead><tbody>" + rrows + "</tbody></table></div>";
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
          const crows = (rcpt.checks || []).map(c => "<tr><td>" + escHtml(String(c.name || "")) + "</td><td>" + escHtml(String(c.status || "")) + "</td><td>" + escHtml(String(c.exit_code ?? "—")) + "</td><td>" + escHtml(fmtCiSec(c.duration_s)) + "</td></tr>").join("");
          html += "<table><thead><tr><th>Check</th><th>Status</th><th>RC</th><th>Duration</th></tr></thead><tbody>" + crows + "</tbody></table></div>";
        });
      }
      body.innerHTML = html;
    })
    .catch(err => {
      const body = document.getElementById("ciPageBody");
      if (body) body.textContent = "Failed to load CI status (" + String(err && err.message ? err.message : "network error") + ").";
    });
}
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && openCiTeam) closeCiModal();
});
"""
