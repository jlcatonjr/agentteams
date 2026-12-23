"""_coord_dashboard_workflows_ui.py — HTML/CSS/JS fragments for the ``coord_dashboard`` workflow overlay & table controls.

Carved from ``_coord_dashboard_workflows.py`` so every module stays comfortably below the CH-07 1000-line ceiling.
Provides:
- Workflow tab, full-page ``<iframe sandbox="allow-scripts">`` overlay, and disabled ``View Graph`` state (``has_graph``).
- Clickable/keyboard-accessible ascending & descending column header sorting (``aria-sort``) on ``Fleet Queues`` and ``Workflows``.
- Right-click column header context menu to filter out null/empty/zero rows with header badges and active filter pills.
"""

from __future__ import annotations

import html


def render_workflow_cell_html(team: str, count: int, first_wf_id: str) -> str:
    """Render the ``Fleet Queues`` per-repo ``Workflows`` table cell."""
    if count <= 0:
        return '<td data-sort-val="0"><span class="muted">0</span></td>'
    esc_team = html.escape(team, quote=True)
    if count == 1 and first_wf_id:
        esc_wf = html.escape(first_wf_id, quote=True)
        return (
            f'<td data-sort-val="1"><button class="wf-pill" type="button" data-team="{esc_team}" data-wf="{esc_wf}" '
            f'onclick="openWorkflowOverlay(this.dataset.wf, this.dataset.team, this)" '
            f'title="Open workflow {esc_wf}">1 workflow</button></td>'
        )
    return (
        f'<td data-sort-val="{int(count)}"><button class="wf-pill" type="button" data-team="{esc_team}" '
        f'onclick="openRepoWorkflowsTab(this.dataset.team)" '
        f'title="View {int(count)} workflows for {esc_team}">{int(count)} workflows</button></td>'
    )


def render_workflow_tab_button_html(initial_count: int) -> str:
    """Render the ``Workflows`` top-level navigation tab button."""
    return (
        '<button id="tabWorkflows" class="tab-btn" role="tab" tabindex="-1" aria-selected="false" '
        'aria-controls="viewWorkflows" onclick="selectTab(\'workflows\')">Workflows '
        f'<span id="wfTabCount" class="tab-count">{int(initial_count)}</span></button>'
    )


QUEUE_THEAD_HTML: str = (
    "<thead><tr><th>Team</th><th>New</th><th>Oldest</th><th>Cur</th><th>Done</th>"
    "<th>DLQ</th><th>Quar</th><th>Workflows</th><th># CIs Executing</th></tr></thead>"
)

WORKFLOW_CSS: str = """
  .wf-pill { background:rgba(88,166,255,.12); border:1px solid var(--accent); color:var(--accent); padding:3px 10px; min-height:26px; border-radius:999px; font-size:12px; font-weight:600; cursor:pointer; font-family:ui-monospace,SFMono-Regular,Menlo,monospace; }
  .wf-pill:hover:not(:disabled) { background:rgba(88,166,255,.22); }
  .wf-pill:disabled, .wf-pill-disabled { background:rgba(139,148,158,.10); border-color:var(--border); color:var(--muted); opacity:0.55; cursor:not-allowed; }
  .badge-enc { background:rgba(210,153,34,.18); color:var(--warn); padding:2px 8px; border-radius:999px; font-size:11px; font-weight:600; }
  th.sortable-th { cursor:pointer; user-select:none; white-space:nowrap; }
  th.sortable-th:hover { color:var(--text); }
  .th-sort-ind { margin-left:4px; color:var(--accent); font-size:10px; }
  .th-filt-ind { margin-left:4px; background:rgba(88,166,255,.18); border:1px solid var(--accent); color:var(--accent); padding:0 5px; border-radius:999px; font-size:10px; font-weight:700; }
  .col-filter-pill { display:inline-flex; align-items:center; gap:6px; background:rgba(88,166,255,.14); border:1px solid var(--accent); color:var(--accent); padding:3px 10px; border-radius:999px; font-size:12px; font-weight:600; }
  .col-filter-pill button { background:none; border:none; color:inherit; cursor:pointer; font-weight:700; padding:0 2px; font-size:13px; }
  #col-ctx-menu { position:fixed; z-index:95; display:none; min-width:250px; background:var(--panel); border:1px solid var(--border); border-radius:10px; box-shadow:0 16px 40px rgba(0,0,0,0.55); padding:6px; font-size:12.5px; }
  #col-ctx-menu.open { display:block; }
  .ctx-item { width:100%; text-align:left; background:transparent; border:none; color:var(--text); padding:7px 10px; border-radius:6px; cursor:pointer; display:flex; align-items:center; gap:8px; font-size:12.5px; }
  .ctx-item:hover { background:rgba(88,166,255,.15); color:var(--accent); }
  .ctx-sep { height:1px; background:var(--border); margin:4px 0; }
  #wf-overlay-backdrop { position:fixed; inset:0; z-index:90; display:none; align-items:center; justify-content:center; background:rgba(0,0,0,0.72); backdrop-filter:blur(3px); padding:24px; }
  #wf-overlay-backdrop.open { display:flex; }
  #wf-overlay-page { width:min(92vw, 1560px); height:88vh; background:var(--panel); border:1px solid var(--border); border-radius:14px; box-shadow:0 28px 80px rgba(0,0,0,0.65); display:flex; flex-direction:column; overflow:hidden; }
  .wf-ov-hdr { height:44px; flex:0 0 44px; display:flex; align-items:center; justify-content:space-between; gap:10px; padding:0 14px; background:var(--bg); border-bottom:1px solid var(--border); }
  .wf-ov-left, .wf-ov-right { display:flex; align-items:center; gap:8px; min-width:0; }
  .repo-pill { background:rgba(88,166,255,.15); border:1px solid var(--accent); color:var(--accent); padding:2px 9px; border-radius:999px; font-size:12px; font-weight:600; white-space:nowrap; font-family:ui-monospace,SFMono-Regular,Menlo,monospace; }
  #wf-switcher { max-width:520px; height:30px; min-height:30px; padding:2px 8px; font-size:12px; }
  #wf-overlay-frame { flex:1; width:100%; border:0; background:var(--bg); }
"""

WORKFLOW_PANEL_HTML: str = """
<section id="viewWorkflows" class="view-panel" role="tabpanel" aria-labelledby="tabWorkflows" hidden>
  <div class="controls">
    <label class="meta" style="display:inline-flex;align-items:center;gap:6px;">Repo:
      <select id="wfTeamFilter" aria-label="Filter workflows by repository" onchange="renderWorkflowsTable()">
        <option value="">All repositories</option>
      </select>
    </label>
    <input id="wfSearch" type="search" placeholder="Filter workflow ID or team..." aria-label="Filter workflow ID or team" oninput="renderWorkflowsTable()">
    <button id="wfUnthreadedBtn" class="ctrl-btn" type="button" aria-pressed="false" onclick="toggleUnthreaded()">Include unthreaded</button>
    <span id="wfColFilterPills"></span>
    <span id="wfEmptyState" class="meta" hidden></span>
  </div>
  <table id="wfTable">
    <thead><tr><th>Workflow ID</th><th>Teams</th><th>Messages</th><th>Status</th><th>Age</th><th>Action</th></tr></thead>
    <tbody id="wfRows"></tbody>
  </table>
</section>
"""

WORKFLOW_OVERLAY_HTML: str = """
<div id="col-ctx-menu" role="menu" aria-label="Column filter options"></div>
<div id="wf-overlay-backdrop" role="dialog" aria-modal="true" aria-label="Workflow Communications Viewer">
  <div id="wf-overlay-page">
    <div class="wf-ov-hdr">
      <div class="wf-ov-left">
        <span id="wf-ov-repo" class="repo-pill">All repos</span>
        <select id="wf-switcher" aria-label="Switch workflow in this repository" onchange="switchOverlayWorkflow(this.value)"></select>
      </div>
      <div class="wf-ov-right">
        <button id="wf-ov-refresh" class="ctrl-btn" type="button" onclick="refreshOverlayFrame()">Refresh</button>
        <a id="wf-ov-newtab" class="ctrl-btn" href="#" target="_blank" rel="noopener noreferrer" style="text-decoration:none;">Open in tab &#8599;</a>
        <button id="wf-ov-close" class="ctrl-btn" type="button" onclick="closeWorkflowOverlay()">Close (Esc) &#10005;</button>
      </div>
    </div>
    <iframe id="wf-overlay-frame" sandbox="allow-scripts" title="Workflow Communications Graph"></iframe>
  </div>
</div>
"""

WORKFLOW_JS: str = """
let allWorkflows = [], allWorkflowTeams = [], showUnthreaded = false, wfOverlayOpen = false;
let wfLastFocusedEl = null, wfBackdropMouseDown = false, activeOverlayTeam = "", activeOverlayWf = "";
const wfBackdrop = document.getElementById("wf-overlay-backdrop");
const wfOverlayFrame = document.getElementById("wf-overlay-frame");
const wfSwitcherEl = document.getElementById("wf-switcher");
const colCtxMenu = document.getElementById("col-ctx-menu");
const tableState = {
  queues: { sortCol: null, sortDir: "asc", nonNullCols: new Set(), tbodyId: "rows", pillsId: "queueColFilterPills" },
  workflows: { sortCol: null, sortDir: "asc", nonNullCols: new Set(), tbodyId: "wfRows", pillsId: "wfColFilterPills" }
};

function parseAgeStrSeconds(txt) {
  const s = String(txt || "").trim().toLowerCase();
  if (!s || s === "-" || s === "—" || s === "none") return null;
  let total = 0, matched = false, re = /(\\d+)\\s*([dhms])/g, m;
  while ((m = re.exec(s)) !== null) {
    matched = true;
    const n = Number(m[1]), u = m[2];
    total += u === "d" ? n * 86400 : (u === "h" ? n * 3600 : (u === "m" ? n * 60 : n));
  }
  return matched ? total : null;
}
function extractCellMeta(tr, colIdx, colType) {
  const td = tr.children[colIdx];
  if (!td) return { isNull: true, val: null };
  const dsVal = td.getAttribute("data-sort-val");
  const rawTxt = (dsVal !== null ? dsVal : td.textContent || "").trim();
  const low = rawTxt.toLowerCase();
  if (colType === "bool") {
    const ok = rawTxt === "1" || rawTxt === "true" || (!td.querySelector("button:disabled") && Boolean(td.querySelector("button")));
    return { isNull: !ok, val: ok ? 1 : 0 };
  }
  if (colType === "age") {
    if (dsVal !== null && dsVal !== "" && !Number.isNaN(Number(dsVal))) {
      const n = Number(dsVal);
      return { isNull: n < 0, val: n < 0 ? null : n };
    }
    const parsed = parseAgeStrSeconds(rawTxt);
    return { isNull: parsed === null, val: parsed };
  }
  if (colType === "num") {
    const m = rawTxt.match(/-?\\d+(?:\\.\\d+)?/);
    if (!m) return { isNull: true, val: null };
    const n = Number(m[0]);
    return { isNull: n === 0 || Number.isNaN(n), val: n };
  }
  const empty = !low || low === "-" || low === "—" || low === "none";
  return { isNull: empty, val: empty ? null : low };
}
function syncTableHeadersAndPills(tKey) {
  const st = tableState[tKey];
  if (!st) return;
  const ths = document.querySelectorAll('th[data-table="' + tKey + '"]');
  const activeLabels = [];
  ths.forEach(th => {
    const col = Number(th.dataset.col), lbl = th.dataset.label || th.textContent.trim();
    const isSorted = st.sortCol === col, isFilt = st.nonNullCols.has(col);
    if (isFilt) activeLabels.push([col, lbl]);
    th.setAttribute("aria-sort", isSorted ? (st.sortDir === "asc" ? "ascending" : "descending") : "none");
    let htmlStr = escHtml(lbl);
    if (isSorted) htmlStr += '<span class="th-sort-ind" aria-hidden="true">' + (st.sortDir === "asc" ? "&#9650;" : "&#9660;") + "</span>";
    if (isFilt) htmlStr += '<span class="th-filt-ind" title="Non-null filter active">&ne;&empty;</span>';
    th.innerHTML = htmlStr;
  });
  const pillsWrap = document.getElementById(st.pillsId);
  if (pillsWrap) {
    if (!activeLabels.length) { pillsWrap.innerHTML = ""; }
    else {
      pillsWrap.innerHTML = activeLabels.map(([col, lbl]) =>
        '<span class="col-filter-pill">Non-null: ' + escHtml(lbl) + '<button type="button" aria-label="Clear ' + escHtml(lbl) + ' filter" onclick="clearColumnNonNullFilter(\\'' + tKey + '\\',' + col + ')">&times;</button></span> '
      ).join("") + (activeLabels.length > 1 ? '<button class="link-btn" type="button" onclick="clearAllColumnNonNullFilters(\\'' + tKey + '\\')">Clear all</button>' : "");
    }
  }
}
function applyTableSort(tKey) {
  const st = tableState[tKey];
  if (!st || st.sortCol === null) return;
  const tbody = document.getElementById(st.tbodyId);
  const th = document.querySelector('th[data-table="' + tKey + '"][data-col="' + st.sortCol + '"]');
  if (!tbody || !th) return;
  const col = st.sortCol, colType = th.dataset.type || "text", dir = st.sortDir === "asc" ? 1 : -1;
  const rows = Array.from(tbody.querySelectorAll("tr"));
  rows.sort((a, b) => {
    const ma = extractCellMeta(a, col, colType), mb = extractCellMeta(b, col, colType);
    const aMissing = ma.val === null, bMissing = mb.val === null;
    if (aMissing && bMissing) return 0;
    if (aMissing) return st.sortDir === "asc" ? 1 : -1;
    if (bMissing) return st.sortDir === "asc" ? -1 : 1;
    if (typeof ma.val === "number" && typeof mb.val === "number") return (ma.val - mb.val) * dir;
    return String(ma.val).localeCompare(String(mb.val)) * dir;
  });
  rows.forEach(r => tbody.appendChild(r));
}
function rowPassesColumnNonNullFilters(tKey, tr) {
  const st = tableState[tKey];
  if (!st || !st.nonNullCols.size) return true;
  for (const col of st.nonNullCols) {
    const th = document.querySelector('th[data-table="' + tKey + '"][data-col="' + col + '"]');
    const colType = (th && th.dataset.type) || "text";
    if (extractCellMeta(tr, col, colType).isNull) return false;
  }
  return true;
}
function refreshTableView(tKey) {
  syncTableHeadersAndPills(tKey);
  if (tKey === "queues") {
    applyTableSort("queues");
    if (typeof applyFilter === "function") applyFilter();
  } else {
    renderWorkflowsTable();
  }
}
function toggleColumnSort(tKey, col) {
  const st = tableState[tKey];
  if (!st) return;
  if (st.sortCol === col) st.sortDir = st.sortDir === "asc" ? "desc" : "asc";
  else { st.sortCol = col; st.sortDir = "asc"; }
  refreshTableView(tKey);
}
function toggleColumnNonNullFilter(tKey, col) {
  const st = tableState[tKey];
  if (!st) return;
  if (st.nonNullCols.has(col)) st.nonNullCols.delete(col); else st.nonNullCols.add(col);
  closeColCtxMenu();
  refreshTableView(tKey);
}
function clearColumnNonNullFilter(tKey, col) {
  const st = tableState[tKey];
  if (!st) return;
  st.nonNullCols.delete(col);
  closeColCtxMenu();
  refreshTableView(tKey);
}
function clearAllColumnNonNullFilters(tKey) {
  const st = tableState[tKey];
  if (!st) return;
  st.nonNullCols.clear();
  closeColCtxMenu();
  refreshTableView(tKey);
}
function closeColCtxMenu() {
  if (colCtxMenu) { colCtxMenu.classList.remove("open"); colCtxMenu.innerHTML = ""; }
}
function openColCtxMenu(ev, th) {
  ev.preventDefault();
  if (!colCtxMenu) return;
  const tKey = th.dataset.table, col = Number(th.dataset.col), lbl = th.dataset.label || th.textContent.trim();
  const st = tableState[tKey];
  if (!st) return;
  const active = st.nonNullCols.has(col), anyActive = st.nonNullCols.size > 0;
  let items = '<button class="ctx-item" type="button" role="menuitemcheckbox" aria-checked="' + (active ? "true" : "false") + '" onclick="toggleColumnNonNullFilter(\\'' + tKey + '\\',' + col + ')">'
    + '<span>' + (active ? "&#10003;" : "&nbsp;&nbsp;") + '</span><span>Only show non-null rows for "' + escHtml(lbl) + '"</span></button>';
  if (active || anyActive) items += '<div class="ctx-sep"></div>';
  if (active) items += '<button class="ctx-item" type="button" role="menuitem" onclick="clearColumnNonNullFilter(\\'' + tKey + '\\',' + col + ')"><span>&nbsp;&nbsp;</span><span>Clear column filter</span></button>';
  if (anyActive) items += '<button class="ctx-item" type="button" role="menuitem" onclick="clearAllColumnNonNullFilters(\\'' + tKey + '\\')"><span>&nbsp;&nbsp;</span><span>Clear all column filters</span></button>';
  colCtxMenu.innerHTML = items;
  colCtxMenu.classList.add("open");
  const x = Math.min(ev.clientX, Math.max(8, window.innerWidth - 260));
  const y = Math.min(ev.clientY, Math.max(8, window.innerHeight - 150));
  colCtxMenu.style.left = x + "px";
  colCtxMenu.style.top = y + "px";
}
function initSortableFilterableHeaders() {
  const specs = [
    ["queueTable", "queues", ["text", "num", "age", "num", "num", "num", "num", "num", "num"]],
    ["wfTable", "workflows", ["text", "text", "num", "text", "age", "bool"]]
  ];
  specs.forEach(([tblId, tKey, types]) => {
    const tbl = document.getElementById(tblId);
    if (!tbl) return;
    tbl.querySelectorAll("thead th").forEach((th, col) => {
      th.dataset.table = tKey;
      th.dataset.col = String(col);
      th.dataset.type = types[col] || "text";
      th.dataset.label = th.textContent.trim();
      th.classList.add("sortable-th");
      th.tabIndex = 0;
      th.setAttribute("aria-sort", "none");
      th.addEventListener("click", () => toggleColumnSort(tKey, col));
      th.addEventListener("keydown", ev => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); toggleColumnSort(tKey, col); } });
      th.addEventListener("contextmenu", ev => openColCtxMenu(ev, th));
    });
  });
}

function renderWfCellJs(team, cnt, firstWf) {
  const n = Number(cnt || 0);
  if (n <= 0) return '<span class="muted">0</span>';
  if (n === 1 && firstWf) return '<button class="wf-pill" type="button" data-team="' + escHtml(team) + '" data-wf="' + escHtml(firstWf) + '" onclick="openWorkflowOverlay(this.dataset.wf, this.dataset.team, this)">1 workflow</button>';
  return '<button class="wf-pill" type="button" data-team="' + escHtml(team) + '" onclick="openRepoWorkflowsTab(this.dataset.team)">' + n + ' workflows</button>';
}
function openRepoWorkflowsTab(team) {
  selectTab("workflows");
  const sel = document.getElementById("wfTeamFilter");
  if (sel) {
    if (team && ![...sel.options].some(o => o.value === team)) {
      const opt = document.createElement("option"); opt.value = team; opt.textContent = team; sel.appendChild(opt);
    }
    sel.value = team || "";
  }
  renderWorkflowsTable();
}
function toggleUnthreaded() {
  showUnthreaded = !showUnthreaded;
  const btn = document.getElementById("wfUnthreadedBtn");
  if (btn) { btn.classList.toggle("active", showUnthreaded); btn.setAttribute("aria-pressed", showUnthreaded ? "true" : "false"); }
  updateWfTabCount(); renderWorkflowsTable();
}
function updateWfTabCount() {
  const cntEl = document.getElementById("wfTabCount");
  if (cntEl) cntEl.textContent = String(allWorkflows.filter(w => showUnthreaded || !w.unthreaded).length);
}
function renderWorkflowsTable() {
  if (wfOverlayOpen) return;
  const sel = document.getElementById("wfTeamFilter"), sEl = document.getElementById("wfSearch");
  const emptyEl = document.getElementById("wfEmptyState"), tbody = document.getElementById("wfRows");
  if (!tbody || !emptyEl) return;
  const team = sel ? sel.value : "", q = ((sEl && sEl.value) || "").trim().toLowerCase();
  const baseFiltered = allWorkflows.filter(w => {
    if (!showUnthreaded && w.unthreaded) return false;
    if (team && !(w.teams || []).includes(team)) return false;
    if (q && !(String(w.workflow_id || "").toLowerCase().includes(q) || (w.teams || []).join(" ").toLowerCase().includes(q))) return false;
    return true;
  });
  tbody.innerHTML = baseFiltered.map(w => {
    const activeN = Number(w.new || 0) + Number(w.cur || 0);
    const hasGraph = Boolean(w.has_graph);
    const stCls = w.status === "blocked" ? "badge-err" : (activeN > 0 ? "badge-warn" : "badge-live");
    const encTag = w.encrypted ? ' <span class="badge-enc" title="Headers and artifact pointers shown; launch with --decrypt-workflows for local in-memory body view">Encrypted · Metadata Only</span>' : "";
    const scopeTeam = team || ((w.teams && w.teams[0]) || "");
    const teamsTxt = (w.teams || []).join(", ");
    const ageSecs = typeof w.age_seconds === "number" ? String(w.age_seconds) : "";
    const actionBtn = hasGraph
      ? '<button class="wf-pill" type="button" data-wf="' + escHtml(w.workflow_id) + '" data-team="' + escHtml(scopeTeam) + '" onclick="openWorkflowOverlay(this.dataset.wf, this.dataset.team, this)">View Graph</button>'
      : '<button class="wf-pill wf-pill-disabled" type="button" disabled title="No graph available for this conversation">View Graph</button>';
    return "<tr>"
      + '<td class="muted" data-sort-val="' + escHtml(w.workflow_id) + '">' + escHtml(w.workflow_id) + encTag + "</td>"
      + '<td class="muted" data-sort-val="' + escHtml(teamsTxt) + '">' + escHtml(teamsTxt || "-") + "</td>"
      + '<td data-sort-val="' + Number(w.message_count || 0) + '">' + Number(w.message_count || 0) + ' <span class="muted">(' + activeN + " active)</span></td>"
      + '<td data-sort-val="' + escHtml(w.status || "") + '"><span class="' + stCls + '">' + escHtml(w.status || "-") + "</span></td>"
      + '<td data-sort-val="' + escHtml(ageSecs) + '">' + escHtml(w.age || "-") + "</td>"
      + '<td data-sort-val="' + (hasGraph ? "1" : "0") + '">' + actionBtn + "</td>"
      + "</tr>";
  }).join("");
  applyTableSort("workflows");
  let shown = 0;
  for (const tr of tbody.querySelectorAll("tr")) {
    const keep = rowPassesColumnNonNullFilters("workflows", tr);
    tr.style.display = keep ? "" : "none";
    if (keep) shown++;
  }
  if (shown === 0) {
    emptyEl.hidden = false;
    emptyEl.innerHTML = (team ? ("No workflows for " + escHtml(team) + ". ") : "No matching workflows. ") + '<button class="link-btn" type="button" onclick="resetWorkflowFilters()">Show all teams</button>';
  } else {
    emptyEl.hidden = true;
  }
}
function resetWorkflowFilters() {
  const sel = document.getElementById("wfTeamFilter"), sEl = document.getElementById("wfSearch");
  if (sel) sel.value = ""; if (sEl) sEl.value = "";
  tableState.workflows.nonNullCols.clear();
  syncTableHeadersAndPills("workflows");
  renderWorkflowsTable();
}
function populateOverlaySwitcher(wfId, teamScope) {
  if (!wfSwitcherEl) return;
  const scoped = allWorkflows.filter(w => Boolean(w.has_graph) && (!teamScope || (w.teams || []).includes(teamScope)) && (showUnthreaded || !w.unthreaded || w.workflow_id === wfId));
  wfSwitcherEl.innerHTML = scoped.map(w => '<option value="' + escHtml(w.workflow_id) + '"' + (w.workflow_id === wfId ? " selected" : "") + ">" + escHtml(w.workflow_id + " · " + w.status + " · " + w.message_count + " msgs") + "</option>").join("");
  if (!scoped.some(w => w.workflow_id === wfId)) {
    const opt = document.createElement("option"); opt.value = wfId; opt.textContent = wfId; opt.selected = true; wfSwitcherEl.prepend(opt);
  }
}
function openWorkflowOverlay(wfId, teamScope, triggerEl) {
  if (!wfId || !wfBackdrop || !wfOverlayFrame) return;
  wfLastFocusedEl = triggerEl || document.activeElement;
  activeOverlayTeam = teamScope || ""; activeOverlayWf = wfId; wfOverlayOpen = true;
  document.body.style.overflow = "hidden";
  const repoEl = document.getElementById("wf-ov-repo");
  if (repoEl) repoEl.textContent = activeOverlayTeam || "All repos";
  populateOverlaySwitcher(wfId, activeOverlayTeam); loadOverlayFrame(wfId);
  wfBackdrop.classList.add("open");
  const closeBtn = document.getElementById("wf-ov-close"); if (closeBtn) closeBtn.focus();
}
function loadOverlayFrame(wfId) {
  activeOverlayWf = wfId;
  const base = SERVER_URL.endsWith("/") ? SERVER_URL : (SERVER_URL + "/");
  const url = base + "workflows/view?correlation_id=" + encodeURIComponent(wfId);
  wfOverlayFrame.src = url;
  const newTab = document.getElementById("wf-ov-newtab"); if (newTab) newTab.href = url;
}
function switchOverlayWorkflow(wfId) { if (wfId) loadOverlayFrame(wfId); }
function refreshOverlayFrame() { if (activeOverlayWf) loadOverlayFrame(activeOverlayWf); }
function closeWorkflowOverlay() {
  if (!wfOverlayOpen) return;
  wfOverlayOpen = false;
  if (wfBackdrop) wfBackdrop.classList.remove("open");
  if (wfOverlayFrame) wfOverlayFrame.src = "about:blank";
  document.body.style.overflow = "";
  if (wfLastFocusedEl && typeof wfLastFocusedEl.focus === "function") wfLastFocusedEl.focus();
  renderWorkflowsTable();
}
function loadWorkflows() {
  if (wfOverlayOpen) return;
  const base = SERVER_URL.endsWith("/") ? SERVER_URL : (SERVER_URL + "/");
  fetch(base + "api/workflows?limit=200&unthreaded=1", { cache: "no-store" })
    .then(r => r.json())
    .then(d => {
      allWorkflows = Array.isArray(d.workflows) ? d.workflows : [];
      allWorkflowTeams = Array.isArray(d.teams) ? d.teams : [];
      updateWfTabCount();
      const sel = document.getElementById("wfTeamFilter");
      if (sel) {
        const prev = sel.value, known = new Set([...sel.options].map(o => o.value));
        allWorkflowTeams.forEach(t => { if (!known.has(t)) { const o = document.createElement("option"); o.value = t; o.textContent = t; sel.appendChild(o); } });
        if (prev) sel.value = prev;
      }
      if (wfOverlayOpen && activeOverlayWf) populateOverlaySwitcher(activeOverlayWf, activeOverlayTeam);
      renderWorkflowsTable();
    })
    .catch(() => {});
}
if (wfBackdrop) {
  wfBackdrop.addEventListener("mousedown", ev => { wfBackdropMouseDown = (ev.target === wfBackdrop); });
  wfBackdrop.addEventListener("mouseup", ev => { if (wfBackdropMouseDown && ev.target === wfBackdrop) closeWorkflowOverlay(); wfBackdropMouseDown = false; });
}
document.addEventListener("click", ev => {
  if (colCtxMenu && colCtxMenu.classList.contains("open") && !colCtxMenu.contains(ev.target)) closeColCtxMenu();
});
document.addEventListener("keydown", ev => {
  if (ev.key === "Escape") {
    if (colCtxMenu && colCtxMenu.classList.contains("open")) { closeColCtxMenu(); return; }
    if (wfOverlayOpen) closeWorkflowOverlay();
  }
});
window.addEventListener("message", ev => {
  if (wfOverlayOpen && wfOverlayFrame && ev.source === wfOverlayFrame.contentWindow && ev.data && ev.data.type === "comm-graph:escape") closeWorkflowOverlay();
});
initSortableFilterableHeaders();
loadWorkflows();
"""
