// Production controller for the unified agentteams Obsidian Signal landing page.

import {
  BASE_CONFIG,
  TOPOLOGIES,
  TOPOLOGY_ORDER,
  HARNESSES,
  GATE_ACTIONS,
  AUDIENCES,
  DOCS_NAV,
  GLOSSARY,
  HONEST_CEILING_TEXT,
  esc,
  loadApiCliData,
  parseExplorerHash,
  evaluateGate,
  renderTopologySvg,
  renderRoleMatrixTableHtml,
  renderSymbolDetailHtml,
  WASM_NODES,
  WASM_NODE_ORDER,
  WASM_DOCK_SHORT,
  WASM_SCENARIOS,
  WASM_WALKTHROUGH,
  WASM_RECALL_QUIZ,
  renderWasmExplorerSvg,
  simulateFenceMerge,
  INTEROP_FRAMEWORKS,
  evaluateInterop,
  evaluateCiCostModel,
  evaluateLocalCiGate,
  renderCiMatrixTableHtml,
  BUS_NODES,
  BUS_NODE_ORDER,
  BUS_DOCK_SHORT,
  BUS_SCENARIOS,
  renderBusExplorerSvg,
  HIERARCHY_NODES,
  HIERARCHY_NODE_ORDER,
  HIERARCHY_DOCK_SHORT,
  HIERARCHY_SCENARIOS,
  HIERARCHY_FLOW_STAGES,
  HIERARCHY_AUTHORITY_AXES,
  renderHierarchyMiniGraphSvg,
  renderHierarchyMotifSvg,
  renderHierarchyConceptSvg,
  renderHierarchyScalingSvg,
  START_STARTER_PROMPT,
  START_IDES,
  START_PROVIDERS,
  START_DOWNLOAD_GROUPS,
  renderStartSetupPlan,
  DECRYPT_ENVELOPE_SAMPLES,
  DECRYPT_TROUBLESHOOTING_ROWS,
  buildDecryptCommand,
} from "./runtime.mjs";

export function mountLanding({ defaultTheme = "dark" } = {}) {
  const $ = (s) => document.querySelector(s);
  const $$ = (s) => [...document.querySelectorAll(s)];

  const root = document.documentElement;
  if (!root.getAttribute("data-theme")) root.setAttribute("data-theme", defaultTheme);
  function isDark() {
    return root.getAttribute("data-theme") === "dark";
  }

  const themeBtn = $("#theme-toggle");
  function syncThemeLabel() {
    if (!themeBtn) return;
    themeBtn.textContent = isDark() ? "Light" : "Dark";
    themeBtn.setAttribute("aria-label", `Switch to ${isDark() ? "light" : "dark"} mode`);
  }
  syncThemeLabel();
  if (themeBtn) {
    themeBtn.addEventListener("click", () => {
      root.setAttribute("data-theme", isDark() ? "light" : "dark");
      syncThemeLabel();
      redrawTopology();
      redrawWasmExplorer();
      redrawBusExplorer();
      redrawHierarchyExplorer();
      redrawOvHierarchyExplorer();
      syncWfThemes();
    });
  }

  const ceilingEl = $("#a-ceiling-text");
  if (ceilingEl) ceilingEl.textContent = HONEST_CEILING_TEXT;

  // Shared Topology State
  const sim = {
    topoId: "software",
    harnessId: "claude",
    stageIdx: 0,
    selectedRoleId: "orchestrator",
    timer: null,
  };

  // 10-View Routing
  const VIEWS = ["overview", "start", "topology", "wasm", "labs", "ci", "bus", "governance", "api", "docs"];
  function showView(v, pushHash = true, { subHash = "" } = {}) {
    if (!VIEWS.includes(v)) v = "overview";
    VIEWS.forEach((id) => {
      const el = $(`#view-${id}`);
      if (el) el.hidden = id !== v;
    });
    $$(".mode-nav button").forEach((b) => {
      if (b.dataset.view === v) b.setAttribute("aria-current", "page");
      else b.removeAttribute("aria-current");
    });
    if (v !== "overview" && v !== "topology") stopPlay();
    if (v !== "overview") stopOvHierarchyPlay();
    if (v !== "bus") stopHierarchyPlay();
    if (v === "overview" || v === "topology") redrawTopology();
    if (v === "overview") redrawOvHierarchyExplorer();
    if (v === "start") renderStartView();
    if (v === "wasm") redrawWasmExplorer();
    if (v === "labs") {
      renderFenceLab();
      renderInteropLab();
    }
    if (v === "ci") renderCiView();
    if (v === "bus") {
      redrawBusExplorer();
      redrawHierarchyExplorer();
      renderDecryptGuide();
    }
    if (pushHash) {
      const isBusSubsection =
        v === "bus" &&
        (subHash ||
          location.hash === "#/bus/hierarchy" ||
          location.hash === "#/bus/hierarchy/scaling" ||
          location.hash === "#/bus/workflows" ||
          location.hash === "#/bus/decrypt");
      const nextHash = subHash
        ? subHash
        : isBusSubsection
          ? location.hash
          : `#/${v}${v === "topology" ? "/" + sim.topoId : v === "wasm" ? "/" + wasmState.selectedId : v === "bus" ? "/" + busState.selectedId : ""}`;
      if (location.hash !== nextHash) history.pushState(null, "", nextHash);
    }
    activateSubnavForView(v);
    const h = $(`#view-${v} h1, #view-${v} h2`);
    if (h) h.focus({ preventScroll: true });
  }
  $$(".mode-nav button").forEach((b) =>
    b.addEventListener("click", () => {
      showView(b.dataset.view);
      window.scrollTo({ top: 0 });
    })
  );
  $$("[data-go]").forEach((el) =>
    el.addEventListener("click", (e) => {
      e.preventDefault();
      showView(el.dataset.go);
      window.scrollTo({ top: 0 });
    })
  );
  $$("[data-scroll-to]").forEach((el) =>
    el.addEventListener("click", (e) => {
      e.preventDefault();
      const target = el.dataset.scrollTo ? $(el.dataset.scrollTo) : null;
      if (!target) return;
      scrollToSection(target);
      target.querySelector("h2, h3")?.focus({ preventScroll: true });
    })
  );
  $$("[data-go-hash]").forEach((el) =>
    el.addEventListener("click", (e) => {
      e.preventDefault();
      const target = el.dataset.goHash;
      if (!target) return;
      if (location.hash !== target) history.pushState(null, "", target);
      applyHash();
    })
  );

  // Copy install command
  const copyBtn = $("#copy-install");
  const installCmd = 'pip install "agentteams @ git+https://github.com/jlcatonjr/agentteams.git@v1.7.11"';
  if (copyBtn) {
    copyBtn.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(installCmd);
        copyBtn.textContent = "Copied";
      } catch {
        copyBtn.textContent = "Copy";
      }
      setTimeout(() => {
        copyBtn.textContent = "Copy";
      }, 1400);
    });
  }

  // Hero Live Constitutional Gate Proof
  $$("[data-hero-gate]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const res = evaluateGate(btn.dataset.heroGate, {
        governed: true,
        activeHalt: false,
        ed25519Signed: true,
        devMergeAuth: true,
        sandboxOn: true,
      });
      const out = $("#hero-proof-out");
      if (!out) return;
      out.className = "proof-out " + res.cls;
      out.textContent = `${res.verdict} [${res.rule}] — ${res.reason}`;
    });
  });

  // 4-Audience Switcher
  const audTabs = $("#a-aud-tabs");
  if (audTabs) {
    Object.values(AUDIENCES).forEach((a) => {
      const b = document.createElement("button");
      b.type = "button";
      b.textContent = a.label;
      b.dataset.aud = a.id;
      b.addEventListener("click", () => selectAud(a.id));
      audTabs.appendChild(b);
    });
  }
  function selectAud(id) {
    const a = AUDIENCES[id];
    if (!a) return;
    $$("#a-aud-tabs button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.aud === id)));
    $("#a-aud-title").textContent = `${a.label} — ${a.tagline}`;
    $("#a-aud-summary").textContent = a.summary;
    $("#a-aud-code").textContent = a.snippet;
    const appActions = a.nextLinks.filter((l) => !l.href);
    const docActions = a.nextLinks.filter((l) => l.href);
    $("#a-aud-links").innerHTML = `
      ${appActions.length ? `<div class="action-group-app" style="width:100%;">${appActions.map((l) => `<button type="button" class="btn sm primary" data-aud-act="${esc(l.action)}">▶ ${esc(l.label)}</button>`).join("")}</div>` : ""}
      ${docActions.length ? `<div class="action-group-docs" style="width:100%;"><span class="docs-label">Read doc page</span>${docActions.map((l) => `<a class="doc-link" href="${esc(l.href)}"${l.external ? ' target="_blank" rel="noopener noreferrer"' : ""}>${esc(l.label)} ↗</a>`).join("")}</div>` : ""}
    `;
    $$("#a-aud-links [data-aud-act]").forEach((btn) =>
      btn.addEventListener("click", () => {
        const [k, val] = btn.dataset.audAct.split(":");
        if (k === "topo") {
          initTopology(val);
          showView("topology");
        } else if (k === "view") {
          showView(val);
        } else if (k === "api") {
          jumpToApiQuery(val);
        }
      })
    );
  }
  selectAud("solo");

  // Topology Stage & Simulator
  const heroTopoTabs = $("#hero-topo-tabs");
  const tSelect = $("#t-select");
  const tHarnessPills = $("#t-harness-pills");
  TOPOLOGY_ORDER.forEach((id) => {
    const t = TOPOLOGIES[id];
    if (heroTopoTabs) {
      const b = document.createElement("button");
      b.type = "button";
      b.textContent = t.shortLabel;
      b.title = t.label;
      b.dataset.tid = id;
      b.addEventListener("click", () => initTopology(id));
      heroTopoTabs.appendChild(b);
    }
    if (tSelect) {
      const o = document.createElement("option");
      o.value = id;
      o.textContent = t.label;
      tSelect.appendChild(o);
    }
  });
  function syncHarnessPills() {
    if (!tHarnessPills) return;
    tHarnessPills.querySelectorAll("[data-hid]").forEach((b) => {
      const on = b.dataset.hid === sim.harnessId;
      b.setAttribute("aria-pressed", String(on));
    });
  }
  if (tHarnessPills) {
    HARNESSES.forEach((h) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "dock-btn";
      b.dataset.hid = h.id;
      b.title = h.status === "beta" ? `${h.label} (beta)` : h.label;
      b.innerHTML = `<span class="rel-dot" aria-hidden="true"></span><span>${esc(h.label)}</span>`;
      b.addEventListener("click", () => {
        sim.harnessId = h.id;
        syncHarnessPills();
        redrawTopology();
      });
      tHarnessPills.appendChild(b);
    });
  }
  if (tSelect) {
    tSelect.addEventListener("change", () => {
      initTopology(tSelect.value);
      if (!$("#view-topology").hidden) history.replaceState(null, "", `#/topology/${sim.topoId}`);
    });
  }

  function stopPlay() {
    if (sim.timer) {
      clearInterval(sim.timer);
      sim.timer = null;
    }
    ["#hero-play", "#t-play"].forEach((s) => {
      const b = $(s);
      if (b) {
        b.setAttribute("aria-pressed", "false");
        b.textContent = "Play";
      }
    });
  }
  function stepTopology() {
    const topo = TOPOLOGIES[sim.topoId];
    sim.stageIdx = (sim.stageIdx + 1) % topo.stages.length;
    sim.selectedRoleId = topo.stages[sim.stageIdx].role;
    redrawTopology();
  }
  function togglePlay() {
    if (sim.timer) {
      stopPlay();
      return;
    }
    ["#hero-play", "#t-play"].forEach((s) => {
      const b = $(s);
      if (b) {
        b.setAttribute("aria-pressed", "true");
        b.textContent = "Pause";
      }
    });
    sim.timer = setInterval(stepTopology, 1300);
  }

  function initTopology(id) {
    stopPlay();
    sim.topoId = TOPOLOGIES[id] ? id : "software";
    const topo = TOPOLOGIES[sim.topoId];
    sim.harnessId = topo.defaultHarness;
    sim.stageIdx = 0;
    sim.selectedRoleId = topo.stages[0].role;
    if (tSelect) tSelect.value = sim.topoId;
    syncHarnessPills();
    $$("#hero-topo-tabs button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.tid === sim.topoId)));
    const roleSel = $("#t-role-select");
    if (roleSel) {
      roleSel.innerHTML = topo.roles.map((r) => `<option value="${esc(r.id)}">${esc(r.name)} (${esc(r.tier)})</option>`).join("");
    }
    redrawTopology();
  }

  function bindSvgNodes(container) {
    if (!container) return;
    container.querySelectorAll(".topo-node").forEach((g) => {
      const pick = () => {
        sim.selectedRoleId = g.dataset.roleId;
        redrawTopology();
      };
      g.addEventListener("click", pick);
      g.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          pick();
        }
      });
    });
  }

  function redrawTopology() {
    const topo = TOPOLOGIES[sim.topoId];
    const harness = HARNESSES.find((h) => h.id === sim.harnessId) || HARNESSES[0];
    const stage = topo.stages[sim.stageIdx];
    const role = topo.roles.find((r) => r.id === sim.selectedRoleId) || topo.roles[0];
    const svg = renderTopologySvg(topo, sim.stageIdx, sim.selectedRoleId);

    if ($("#hero-question")) $("#hero-question").textContent = topo.question;
    if ($("#hero-world-slot")) {
      $("#hero-world-slot").innerHTML = svg;
      bindSvgNodes($("#hero-world-slot"));
    }
    if ($("#hero-kpis")) {
      $("#hero-kpis").innerHTML = `
        <div class="kpi"><small>Stage</small><strong>${sim.stageIdx + 1} / ${topo.stages.length}</strong></div>
        <div class="kpi"><small>Active Role</small><strong style="font-size:0.95rem;">${esc(role.name)}</strong></div>
        <div class="kpi"><small>Gate Verdict</small><strong style="font-size:0.95rem;color:${stage.status === "PROMPT" ? "var(--warn)" : "var(--ok)"}">${esc(stage.status)}</strong></div>
        <div class="kpi"><small>Output Dir</small><strong style="font-size:0.86rem;">${esc(harness.outDir)}</strong></div>
      `;
    }
    if ($("#hero-stage-note")) $("#hero-stage-note").textContent = stage.detail;

    if ($("#t-question")) $("#t-question").textContent = `${topo.question} (${topo.cliExample})`;
    if ($("#t-world")) {
      $("#t-world").innerHTML = svg;
      bindSvgNodes($("#t-world"));
    }
    if ($("#t-status")) {
      $("#t-status").textContent = `${stage.label} · ${harness.label} (${harness.outDir})`;
    }
    if ($("#t-role-select")) $("#t-role-select").value = role.id;
    if ($("#t-inspector")) {
      $("#t-inspector").innerHTML = `
        <div style="display:grid;gap:0.32rem;margin-bottom:0.75rem;">
          <div style="display:flex;justify-content:space-between;border-bottom:1px solid var(--border);padding:0.2rem 0;"><span style="color:var(--muted)">Agent</span><span class="mono">${esc(role.name)}</span></div>
          <div style="display:flex;justify-content:space-between;border-bottom:1px solid var(--border);padding:0.2rem 0;"><span style="color:var(--muted)">Tier</span><span class="mono">${esc(role.tier)}</span></div>
          <div style="display:flex;justify-content:space-between;border-bottom:1px solid var(--border);padding:0.2rem 0;"><span style="color:var(--muted)">Harness</span><span class="mono">${esc(harness.label)} (${esc(harness.format)})</span></div>
          <div style="display:flex;justify-content:space-between;border-bottom:1px solid var(--border);padding:0.2rem 0;"><span style="color:var(--muted)">Output Path</span><span class="mono">${esc(harness.outDir)}</span></div>
        </div>
        <div style="background:var(--code-bg);border:1px solid var(--border);border-radius:7px;padding:0.55rem 0.75rem;margin-bottom:0.55rem;">
          <div class="meta-label" style="margin-bottom:0.25rem;">Declared C-3 Tools</div>
          <div class="mono" style="color:var(--ok);font-size:0.82rem;">[${esc(role.tools.join(", "))}]</div>
        </div>
        <div style="background:var(--code-bg);border:1px solid var(--border);border-radius:7px;padding:0.55rem 0.75rem;margin-bottom:0.55rem;font-size:0.84rem;color:var(--text-2);">
          <strong class="mono" style="color:var(--text);font-size:0.76rem;">SCOPE:</strong> ${esc(role.scope)}<br>
          <strong class="mono" style="color:var(--accent);font-size:0.76rem;">GATE:</strong> ${esc(role.gate)}
        </div>
        <div style="font-size:0.82rem;color:var(--muted);">${esc(stage.detail)}</div>
      `;
    }
    if ($("#t-matrix")) $("#t-matrix").innerHTML = renderRoleMatrixTableHtml(topo);
  }

  $("#hero-step")?.addEventListener("click", stepTopology);
  $("#t-step")?.addEventListener("click", stepTopology);
  $("#hero-play")?.addEventListener("click", togglePlay);
  $("#t-play")?.addEventListener("click", togglePlay);
  $("#hero-reset")?.addEventListener("click", () => initTopology(sim.topoId));
  $("#t-reset")?.addEventListener("click", () => initTopology(sim.topoId));
  $("#t-role-select")?.addEventListener("change", (e) => {
    sim.selectedRoleId = e.target.value;
    redrawTopology();
  });
  $("#t-open-gov")?.addEventListener("click", () => showView("governance"));

  // WASM Sandbox Security Explorer (informed by baseAgent #sec-wasm-arch & agentteams-at-work UX research)
  const wasmState = {
    mode: "guided",
    walkStep: 0,
    selectedId: "stage0",
    hoveredId: null,
    depth: "overview",
    scenarioId: "normal",
    quizChoice: null,
  };

  function setWasmMode(mode) {
    wasmState.mode = mode === "free" ? "free" : "guided";
    const gBtn = $("#w-mode-guided");
    const fBtn = $("#w-mode-free");
    if (gBtn) {
      gBtn.setAttribute("aria-pressed", String(wasmState.mode === "guided"));
      gBtn.classList.toggle("primary", wasmState.mode === "guided");
    }
    if (fBtn) {
      fBtn.setAttribute("aria-pressed", String(wasmState.mode === "free"));
      fBtn.classList.toggle("primary", wasmState.mode === "free");
    }
    if ($("#w-guided-bar")) $("#w-guided-bar").hidden = wasmState.mode !== "guided";
    if ($("#w-free-bar")) $("#w-free-bar").hidden = wasmState.mode !== "free";
    if (wasmState.mode === "guided") applyWalkStep(wasmState.walkStep);
    else redrawWasmExplorer();
  }

  function applyWalkStep(idx) {
    wasmState.walkStep = Math.max(0, Math.min(WASM_WALKTHROUGH.length - 1, idx));
    const st = WASM_WALKTHROUGH[wasmState.walkStep];
    wasmState.scenarioId = st.scenario;
    wasmState.selectedId = st.focusNode;
    redrawWasmExplorer();
  }

  $("#w-mode-guided")?.addEventListener("click", () => setWasmMode("guided"));
  $("#w-mode-free")?.addEventListener("click", () => setWasmMode("free"));

  function renderWasmGuidedBar() {
    const bar = $("#w-guided-bar");
    if (!bar) return;
    const st = WASM_WALKTHROUGH[wasmState.walkStep];
    bar.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center;gap:0.5rem;flex-wrap:wrap;margin-bottom:0.45rem;">
        <span class="meta-tag">GUIDED WALKTHROUGH // STEP ${st.step} OF ${WASM_WALKTHROUGH.length}</span>
        <div style="display:flex;gap:0.35rem;">
          <button type="button" class="btn sm" id="w-prev" ${wasmState.walkStep === 0 ? "disabled" : ""}>← Previous</button>
          <button type="button" class="btn sm primary" id="w-next">${wasmState.walkStep === WASM_WALKTHROUGH.length - 1 ? "Switch to Explore Freely →" : "Next step →"}</button>
        </div>
      </div>
      <h3 style="margin:0 0 0.35rem;font-size:1.05rem;">${esc(st.title)}</h3>
      <p style="margin:0 0 0.35rem;color:var(--text-2);font-size:0.9rem;">${esc(st.body)}</p>
      <div class="mono" style="font-size:0.78rem;color:var(--muted);">${esc(st.nextTeaser)}</div>
    `;
    $("#w-prev")?.addEventListener("click", () => applyWalkStep(wasmState.walkStep - 1));
    $("#w-next")?.addEventListener("click", () => {
      if (wasmState.walkStep === WASM_WALKTHROUGH.length - 1) setWasmMode("free");
      else applyWalkStep(wasmState.walkStep + 1);
    });
  }

  function renderWasmRecallQuiz() {
    const box = $("#w-recall-box");
    if (!box) return;
    const chosen = WASM_RECALL_QUIZ.options.find((o) => o.id === wasmState.quizChoice);
    box.innerHTML = `
      <span class="meta-label" style="margin-bottom:0.4rem;">1-TAP CONCEPTUAL CHECK // RETRIEVAL PRACTICE</span>
      <p style="margin:0 0 0.65rem;font-weight:500;">${esc(WASM_RECALL_QUIZ.question)}</p>
      <div style="display:grid;gap:0.42rem;margin-bottom:${chosen ? "0.7rem" : "0"};">
        ${WASM_RECALL_QUIZ.options
          .map(
            (o) =>
              `<button type="button" class="btn sm${wasmState.quizChoice === o.id ? " primary" : ""}" style="justify-content:flex-start;text-align:left;border-radius:8px;padding:0.52rem 0.78rem;" data-w-quiz="${esc(o.id)}" aria-pressed="${wasmState.quizChoice === o.id}">${esc(o.label)}</button>`
          )
          .join("")}
      </div>
      ${chosen ? `<div class="proof-out ${chosen.correct ? "ok" : "err"}" role="status" aria-live="polite">${esc(chosen.feedback)}</div>` : ""}
    `;
    box.querySelectorAll("[data-w-quiz]").forEach((b) =>
      b.addEventListener("click", () => {
        wasmState.quizChoice = b.dataset.wQuiz;
        renderWasmRecallQuiz();
      })
    );
  }

  let suppressTipUntil = 0;

  function showNodeTooltip(anchorEl, node, catalog = WASM_NODES, { preferAbove = false } = {}) {
    if (Date.now() < suppressTipUntil) return;
    const tipEl = $("#gloss-tip");
    if (!tipEl || !node) return;
    const relNames = node.relates.map((rid) => catalog[rid]?.label).filter(Boolean).join(" · ");
    tipEl.innerHTML = `<b>${esc(node.label)} [${esc(node.tag)}]</b>${esc(node.brief)}<div style="margin-top:0.35rem;font-size:0.76rem;color:var(--tip-accent);font-family:var(--mono);">Relates to → ${esc(relNames)}</div>`;
    tipEl.hidden = false;
    anchorEl.setAttribute("aria-describedby", "gloss-tip");
    const r = anchorEl.getBoundingClientRect();
    const topbarH = ($(".topbar")?.getBoundingClientRect().height || 52) + 6;
    const tipH = tipEl.offsetHeight;
    const placeAbove = preferAbove
      ? r.top - tipH - 8 >= topbarH
      : r.bottom + 8 + tipH > window.innerHeight && r.top - tipH - 8 >= topbarH;
    tipEl.style.left = Math.min(window.innerWidth - 344, Math.max(12, r.left)) + "px";
    tipEl.style.top = (placeAbove ? Math.max(topbarH, r.top - tipH - 8) : r.bottom + 8) + "px";
  }

  function hideNodeTooltip(anchorEl) {
    const tipEl = $("#gloss-tip");
    if (tipEl) tipEl.hidden = true;
    if (anchorEl) anchorEl.removeAttribute("aria-describedby");
    document.querySelectorAll('[aria-describedby="gloss-tip"]').forEach((el) => el.removeAttribute("aria-describedby"));
  }

  const wasmPillStrip = $("#w-pill-strip");
  if (wasmPillStrip) {
    WASM_NODE_ORDER.forEach((id) => {
      const n = WASM_NODES[id];
      const b = document.createElement("button");
      b.type = "button";
      b.className = "dock-btn";
      b.dataset.wPill = id;
      b.title = n.label;
      b.innerHTML = `<span class="rel-dot" aria-hidden="true"></span><span>${esc(WASM_DOCK_SHORT[id] || n.label)}</span>`;
      b.addEventListener("click", () => {
        suppressTipUntil = Date.now() + 250;
        wasmState.hoveredId = null;
        hideNodeTooltip(b);
        wasmState.selectedId = id;
        redrawWasmExplorer();
      });
      b.addEventListener("mouseenter", () => showNodeTooltip(b, WASM_NODES[id]));
      b.addEventListener("focus", () => {
        if (b.matches(":focus-visible")) showNodeTooltip(b, WASM_NODES[id]);
      });
      b.addEventListener("mouseleave", () => hideNodeTooltip(b));
      b.addEventListener("blur", () => hideNodeTooltip(b));
      wasmPillStrip.appendChild(b);
    });
  }

  function renderWasmScenarios() {
    const box = $("#w-scenarios");
    if (!box) return;
    box.innerHTML = Object.values(WASM_SCENARIOS)
      .map(
        (sc) =>
          `<button type="button" class="btn sm${sc.id === wasmState.scenarioId ? " primary" : ""}" data-w-scen="${esc(sc.id)}" aria-pressed="${sc.id === wasmState.scenarioId}">${esc(sc.label)}</button>`
      )
      .join("");
    box.querySelectorAll("[data-w-scen]").forEach((btn) => {
      btn.addEventListener("click", () => {
        wasmState.scenarioId = btn.dataset.wScen;
        const sc = WASM_SCENARIOS[wasmState.scenarioId];
        if (sc && sc.activeNodes.length) wasmState.selectedId = sc.activeNodes[0];
        redrawWasmExplorer();
      });
    });
    const sc = WASM_SCENARIOS[wasmState.scenarioId];
    const out = $("#w-scenario-out");
    if (out && sc) {
      out.className = "proof-out " + sc.cls;
      out.innerHTML = `<strong>${esc(sc.verdict)}</strong> — ${esc(sc.summary)}<span class="log-py">CLI: ${esc(sc.cli)}</span>`;
    }
  }

  function redrawWasmExplorer() {
    renderWasmGuidedBar();
    renderWasmScenarios();
    renderWasmRecallQuiz();
    const slot = $("#w-svg-slot");
    const sel = WASM_NODES[wasmState.selectedId] || WASM_NODES.wasmtime;
    const relSet = new Set(sel.relates || []);
    if ($("#w-trail")) $("#w-trail").textContent = `YOU ARE HERE // ${sel.label.toUpperCase()}`;
    if (slot) {
      slot.innerHTML = renderWasmExplorerSvg(wasmState.selectedId, wasmState.hoveredId, wasmState.scenarioId);
      slot.querySelectorAll(".wasm-node").forEach((g) => {
        const nid = g.dataset.wasmNode;
        const node = WASM_NODES[nid];
        const select = () => {
          suppressTipUntil = Date.now() + 250;
          wasmState.selectedId = nid;
          wasmState.hoveredId = null;
          hideNodeTooltip(g);
          redrawWasmExplorer();
        };
        g.addEventListener("click", select);
        g.addEventListener("keydown", (e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            select();
          }
        });
        g.addEventListener("mouseenter", () => {
          wasmState.hoveredId = nid;
          showNodeTooltip(g, node);
        });
        g.addEventListener("focus", () => {
          if (g.matches(":focus-visible")) {
            wasmState.hoveredId = nid;
            showNodeTooltip(g, node);
          }
        });
        g.addEventListener("mouseleave", () => {
          wasmState.hoveredId = null;
          hideNodeTooltip(g);
        });
        g.addEventListener("blur", () => {
          wasmState.hoveredId = null;
          hideNodeTooltip(g);
        });
      });
    }

    if (wasmPillStrip) {
      wasmPillStrip.querySelectorAll("[data-w-pill]").forEach((b) => {
        const id = b.dataset.wPill;
        const active = id === wasmState.selectedId;
        const related = !active && relSet.has(id);
        b.setAttribute("aria-pressed", String(active));
        b.dataset.rel = String(related);
      });
    }

    const insp = $("#w-inspector");
    if (insp && sel) {
      const depthText = sel.depths[wasmState.depth] || sel.depths.overview;
      insp.innerHTML = `
        <div style="display:flex;justify-content:space-between;align-items:center;gap:0.5rem;flex-wrap:wrap;margin-bottom:0.4rem;">
          <span class="meta-tag">${esc(sel.category)} // ${esc(sel.tag)}</span>
          <span class="meta-tag">DEPTH: ${esc(wasmState.depth.toUpperCase())}</span>
        </div>
        <h3 style="margin:0 0 0.55rem;font-size:1.18rem;">${esc(sel.label)}</h3>
        <p style="margin:0 0 0.85rem;color:var(--text-2);font-size:0.92rem;">${esc(depthText)}</p>
        <div style="margin-bottom:0.85rem;">
          <span class="meta-label" style="margin-bottom:0.35rem;">RELATED ELEMENTS (HIGHLIGHTED IN DOCK ABOVE)</span>
          <div style="display:flex;gap:0.35rem;flex-wrap:wrap;">
            ${sel.relates
              .map((rid) => {
                const rn = WASM_NODES[rid];
                return rn ? `<code>${esc(WASM_DOCK_SHORT[rid] || rn.label)}</code>` : "";
              })
              .join("")}
          </div>
        </div>
        <div>
          <span class="meta-tag" style="display:block;margin-bottom:0.35rem;">Open in this app</span>
          <div class="action-group-app">
            <button type="button" class="btn sm primary" id="w-jump-api">▶ Search API: ${esc(sel.apiQuery)}</button>
            <button type="button" class="btn sm primary" id="w-jump-gov">▶ Test in Governance Sandbox</button>
          </div>
        </div>
        <div class="action-group-docs">
          <span class="docs-label">Read doc page</span>
          <a class="doc-link" href="${esc(sel.docHref)}">Reference Doc ↗</a>
        </div>
      `;
      $("#w-jump-api")?.addEventListener("click", () => jumpToApiQuery(sel.apiQuery));
      $("#w-jump-gov")?.addEventListener("click", () => showView("governance"));
    }

    const tbl = $("#w-compare-table");
    if (tbl && !tbl.dataset.built) {
      tbl.dataset.built = "1";
      tbl.innerHTML = `<div class="table-scroll">
        <table class="series-table">
          <thead>
            <tr>
              <th style="text-align:left;">Element</th>
              <th style="text-align:left;">Layer / Role</th>
              <th style="text-align:left;">What It Secures</th>
              <th style="text-align:left;">Relates To</th>
            </tr>
          </thead>
          <tbody>
            ${WASM_NODE_ORDER.map((id) => {
              const n = WASM_NODES[id];
              return `<tr>
                <td style="text-align:left;"><strong>${esc(n.label)}</strong></td>
                <td style="text-align:left;">${esc(n.category)}</td>
                <td style="text-align:left;">${esc(n.brief)}</td>
                <td style="text-align:left;">${esc(n.relates.map((r) => WASM_NODES[r]?.label).join(", "))}</td>
              </tr>`;
            }).join("")}
          </tbody>
        </table>
      </div>`;
    }
  }

  $$("[data-w-depth]").forEach((btn) => {
    btn.addEventListener("click", () => {
      wasmState.depth = btn.dataset.wDepth;
      $$("[data-w-depth]").forEach((b) => {
        const on = b.dataset.wDepth === wasmState.depth;
        b.setAttribute("aria-pressed", String(on));
        b.classList.toggle("primary", on);
      });
      redrawWasmExplorer();
    });
  });

  // Feature Labs (Lab A: Section Fencing + Lab B: CAI Interop)
  function renderFenceLab() {
    const res = simulateFenceMerge({
      hasFences: Boolean($("#f-fenced")?.checked),
      customNotes: Boolean($("#f-custom")?.checked),
      templateShrink: Boolean($("#f-shrink")?.checked),
      shrinkPolicy: $("#f-policy")?.value || "preserve",
    });
    if ($("#f-verdict")) {
      $("#f-verdict").className = "proof-out " + res.cls;
      $("#f-verdict").innerHTML = `<strong>${esc(res.verdict)}</strong> — ${esc(res.summary)}<span class="log-py">${esc(res.backup)} · CLI: ${esc(res.cli)}</span>`;
    }
    if ($("#f-preview")) $("#f-preview").textContent = res.output;
  }
  ["#f-fenced", "#f-custom", "#f-shrink", "#f-policy"].forEach((s) => $(s)?.addEventListener("change", renderFenceLab));

  const iSrc = $("#i-src");
  const iTgt = $("#i-tgt");
  if (iSrc && iTgt) {
    INTEROP_FRAMEWORKS.forEach((f) => {
      const o1 = document.createElement("option");
      o1.value = f.id;
      o1.textContent = f.label;
      if (f.id === "copilot-vscode") o1.selected = true;
      iSrc.appendChild(o1);
      const o2 = document.createElement("option");
      o2.value = f.id;
      o2.textContent = `${f.label} (${f.status})`;
      if (f.id === "canonical") o2.selected = true;
      iTgt.appendChild(o2);
    });
  }
  function renderInteropLab() {
    const res = evaluateInterop($("#i-pipe")?.value || "interop", iSrc?.value || "copilot-vscode", iTgt?.value || "canonical");
    if ($("#i-verdict")) {
      $("#i-verdict").className = "proof-out " + res.cls;
      $("#i-verdict").innerHTML = `<strong>${esc(res.verdict)}</strong> — ${esc(res.summary)}`;
    }
    if ($("#i-details")) {
      $("#i-details").innerHTML = `
        <div style="display:flex;justify-content:space-between;border-bottom:1px solid var(--border);padding:0.2rem 0;"><span style="color:var(--muted);">Emitted Output</span><span class="mono">${esc(res.emitted)}</span></div>
        <div style="display:flex;justify-content:space-between;border-bottom:1px solid var(--border);padding:0.2rem 0;"><span style="color:var(--muted);">Handoffs</span><span class="mono">${esc(res.handoffs)}</span></div>
      `;
    }
    if ($("#i-cli")) $("#i-cli").textContent = res.cli;
  }
  ["#i-pipe", "#i-src", "#i-tgt"].forEach((s) => $(s)?.addEventListener("change", renderInteropLab));

  // Governance Sandbox
  const gActionSel = $("#g-action");
  if (gActionSel) {
    GATE_ACTIONS.forEach((a) => {
      const o = document.createElement("option");
      o.value = a.id;
      o.textContent = a.label;
      gActionSel.appendChild(o);
    });
  }
  function gateState() {
    return {
      governed: Boolean($("#g-governed")?.checked),
      activeHalt: Boolean($("#g-halt")?.checked),
      ed25519Signed: Boolean($("#g-ed25519")?.checked),
      devMergeAuth: Boolean($("#g-devmerge")?.checked),
      sandboxOn: Boolean($("#g-sandbox")?.checked),
    };
  }
  function syncGateSummary() {
    const st = gateState();
    if ($("#g-state")) {
      $("#g-state").textContent =
        `workspace=${st.governed ? "governed" : "ungoverned"} · HALT=${st.activeHalt ? "ACTIVE" : "clear"} · Ed25519=${st.ed25519Signed ? "verified" : "absent"} · sandbox=${st.sandboxOn ? "on" : "off"}`;
    }
  }
  function runGateCheck(actionId) {
    const res = evaluateGate(actionId, gateState());
    const ul = $("#g-log");
    if (!ul) return;
    const li = document.createElement("li");
    li.className = res.cls;
    li.innerHTML = `<strong>${esc(res.verdict)}</strong> · ${esc(res.action.label)} <span class="mono" style="color:var(--muted);">[${esc(res.rule)}]</span><br>${esc(res.reason)}<span class="log-py">CLI: ${esc(res.action.cli)}</span>`;
    ul.prepend(li);
  }
  ["#g-governed", "#g-halt", "#g-ed25519", "#g-devmerge", "#g-sandbox"].forEach((s) =>
    $(s)?.addEventListener("change", syncGateSummary)
  );
  $("#g-run")?.addEventListener("click", () => runGateCheck(gActionSel?.value || "read-audit"));
  $("#g-run-suite")?.addEventListener("click", () => {
    ["read-audit", "work-branch-push", "integration-merge", "main-merge", "cross-repo-write", "edit-trust-root"].forEach(runGateCheck);
  });
  $("#g-clear")?.addEventListener("click", () => {
    if ($("#g-log")) $("#g-log").innerHTML = "";
  });

  // CLI & API Browser + Command Palette
  let apiData = null;
  let cmdHits = [];
  let cmdIdx = 0;
  let cmdPrevFocus = null;

  function jumpToApiQuery(q) {
    $("#api-q").value = q;
    $("#api-group").value = "";
    $$('input[name="api-kind"]').forEach((c) => {
      c.checked = true;
    });
    renderApiList();
    showView("api");
  }

  const baseCmdItems = [
    { label: "Getting Started · Drop-In PDFs & IDE Setup (VS Code, Positron, Android Studio)", tag: "start", run: () => showView("start") },
    ...TOPOLOGY_ORDER.map((id) => ({
      label: `Topology: ${TOPOLOGIES[id].label}`,
      tag: "topology",
      run: () => {
        initTopology(id);
        showView("topology");
      },
    })),
    ...WASM_NODE_ORDER.map((id) => ({
      label: `WASM Security: ${WASM_NODES[id].label}`,
      tag: "wasm",
      run: () => {
        wasmState.selectedId = id;
        showView("wasm");
      },
    })),
    { label: "WASM Sandbox Security Explorer", tag: "WASM", run: () => showView("wasm") },
    { label: "Feature Lab: Section Fencing & Safe --update --merge", tag: "fencing", run: () => showView("labs") },
    { label: "Feature Lab: Multi-Framework CAI Interop Matrix", tag: "interop", run: () => showView("labs") },
    { label: "Local CI & Cloud Cost Minimization (Option A, Main-Only CI, Auto-Merge)", tag: "local-ci", run: () => showView("ci") },
    { label: "Provider-Agnostic Message Bus (enc_version=3, R1–R4, D1–D3C)", tag: "bus", run: () => showView("bus") },
    {
      label: "Message Bus · Hierarchical Management & @repo-liaison",
      tag: "hierarchy",
      run: () => {
        hierState.graphMode = "concept";
        showView("bus", true, { subHash: "#/bus/hierarchy" });
        $("#sec-bus-hierarchy")?.scrollIntoView({ behavior: "smooth", block: "start" });
      },
    },
    {
      label: "Message Bus · Multi-Tier Sub-Manager Scaling Graph",
      tag: "scaling",
      run: () => {
        hierState.graphMode = "scaling";
        showView("bus", true, { subHash: "#/bus/hierarchy/scaling" });
        $("#sec-bus-hierarchy")?.scrollIntoView({ behavior: "smooth", block: "start" });
      },
    },
    {
      label: "Message Bus · Workflow Communications Graphs (comm_graph)",
      tag: "workflows",
      run: () => {
        showView("bus", true, { subHash: "#/bus/workflows" });
        $("#sec-bus-workflows")?.scrollIntoView({ behavior: "smooth", block: "start" });
      },
    },
    ...BUS_NODE_ORDER.map((id) => ({
      label: `Message Bus: ${BUS_NODES[id].label}`,
      tag: "bus",
      run: () => {
        busState.selectedId = id;
        showView("bus");
      },
    })),
    { label: "Constitutional Gate & Decision-Log Sandbox", tag: "C-1..C-5", run: () => showView("governance") },
    { label: "CLI & Public API Browser", tag: "index", run: () => showView("api") },
    { label: "Book, Guides & ResearchTeam Ecosystem", tag: "docs", run: () => showView("docs") },
    { label: "Overview", tag: "home", run: () => showView("overview") },
  ];
  let cmdItems = [...baseCmdItems];

  function showSymDetail(mod, sym) {
    $("#api-detail").innerHTML = renderSymbolDetailHtml(mod, sym, { tryGateId: "jump-gov" });
    $("#jump-gov")?.addEventListener("click", () => showView("governance"));
  }

  function renderApiList() {
    if (!apiData) return;
    const q = $("#api-q").value.trim().toLowerCase();
    const terms = q ? q.split(/\s+/) : [];
    const grp = $("#api-group").value;
    const kinds = new Set($$('input[name="api-kind"]:checked').map((c) => c.value));
    $("#api-reset").disabled = !q && !grp && kinds.size === 6;
    const ul = $("#api-list");
    ul.innerHTML = "";
    let count = 0;
    let first = null;
    for (const mod of apiData.modules) {
      if (grp && mod.group !== grp) continue;
      const matches = (mod.symbols || []).filter((s) => {
        if (!kinds.has(s.kind)) return false;
        if (!terms.length) return true;
        const hay = `${mod.module} ${mod.group} ${s.name} ${s.signature || ""} ${s.summary || ""}`.toLowerCase();
        return terms.every((t) => hay.includes(t));
      });
      if (!matches.length) continue;
      const hdr = document.createElement("li");
      hdr.className = "mod-hdr";
      hdr.textContent = `${mod.module} (${matches.length})`;
      ul.appendChild(hdr);
      for (const sym of matches) {
        count++;
        const li = document.createElement("li");
        const b = document.createElement("button");
        b.type = "button";
        b.innerHTML = `<span class="sym-kind">${esc(sym.kind)}</span><span class="mono">${esc(sym.name)}</span>`;
        b.addEventListener("click", () => {
          $$("#api-list button").forEach((x) => x.removeAttribute("aria-current"));
          b.setAttribute("aria-current", "true");
          showSymDetail(mod, sym);
        });
        li.appendChild(b);
        ul.appendChild(li);
        if (!first) first = { b, mod, sym };
      }
    }
    $("#api-count").textContent = `${count} symbol${count === 1 ? "" : "s"}`;
    if (first) {
      first.b.setAttribute("aria-current", "true");
      showSymDetail(first.mod, first.sym);
    } else {
      $("#api-detail").innerHTML = `<p style="color:var(--muted)">No matching CLI flags or API symbols.</p>`;
    }
  }
  $("#api-q")?.addEventListener("input", renderApiList);
  $("#api-group")?.addEventListener("change", renderApiList);
  $$('input[name="api-kind"]').forEach((c) => c.addEventListener("change", renderApiList));
  $("#api-reset")?.addEventListener("click", () => {
    $("#api-q").value = "";
    $("#api-group").value = "";
    $$('input[name="api-kind"]').forEach((c) => {
      c.checked = true;
    });
    renderApiList();
  });

  // Accessible Command Palette (ARIA combobox + focus trap + focus restore)
  const cmdBackdrop = $("#cmd-backdrop");
  const cmdInput = $("#cmd-input");
  const cmdList = $("#cmd-list");
  function openCmd() {
    if (!cmdBackdrop) return;
    cmdPrevFocus = document.activeElement;
    cmdBackdrop.hidden = false;
    cmdInput.value = "";
    cmdIdx = 0;
    cmdInput.setAttribute("aria-expanded", "true");
    renderCmd("");
    cmdInput.focus();
  }
  function closeCmd() {
    if (!cmdBackdrop || cmdBackdrop.hidden) return;
    cmdBackdrop.hidden = true;
    cmdInput.setAttribute("aria-expanded", "false");
    cmdInput.removeAttribute("aria-activedescendant");
    if (cmdPrevFocus && typeof cmdPrevFocus.focus === "function") cmdPrevFocus.focus();
  }
  function renderCmd(q) {
    if (!cmdList) return;
    const ql = q.trim().toLowerCase();
    cmdHits = cmdItems
      .filter((it) => !ql || it.label.toLowerCase().includes(ql) || it.tag.toLowerCase().includes(ql))
      .slice(0, 14);
    cmdIdx = Math.min(cmdIdx, Math.max(0, cmdHits.length - 1));
    cmdList.innerHTML = "";
    cmdHits.forEach((it, i) => {
      const li = document.createElement("li");
      li.setAttribute("role", "none");
      const b = document.createElement("button");
      b.type = "button";
      b.setAttribute("role", "option");
      b.id = `cmd-opt-${i}`;
      b.setAttribute("aria-selected", String(i === cmdIdx));
      b.innerHTML = `<span>${esc(it.label)}</span><span class="kbd">${esc(it.tag)}</span>`;
      b.addEventListener("click", () => {
        closeCmd();
        it.run();
      });
      li.appendChild(b);
      cmdList.appendChild(li);
    });
    if (cmdHits.length) cmdInput.setAttribute("aria-activedescendant", `cmd-opt-${cmdIdx}`);
    else cmdInput.removeAttribute("aria-activedescendant");
  }
  $("#open-cmd")?.addEventListener("click", openCmd);
  cmdBackdrop?.addEventListener("click", (e) => {
    if (e.target === cmdBackdrop) closeCmd();
  });
  cmdInput?.addEventListener("input", (e) => {
    cmdIdx = 0;
    renderCmd(e.target.value);
  });
  cmdInput?.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      cmdIdx = (cmdIdx + 1) % Math.max(1, cmdHits.length);
      renderCmd(cmdInput.value);
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      cmdIdx = (cmdIdx - 1 + Math.max(1, cmdHits.length)) % Math.max(1, cmdHits.length);
      renderCmd(cmdInput.value);
    } else if (e.key === "Enter" && cmdHits[cmdIdx]) {
      e.preventDefault();
      const chosen = cmdHits[cmdIdx];
      closeCmd();
      chosen.run();
    } else if (e.key === "Tab") {
      e.preventDefault();
      cmdInput.focus();
    }
  });
  document.addEventListener("keydown", (e) => {
    if (
      (e.key === "/" && !["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName)) ||
      ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k")
    ) {
      e.preventDefault();
      openCmd();
    } else if (e.key === "Escape") {
      closeCmd();
    }
  });

  // WCAG 1.4.13 Hoverable <dfn> glossary tooltips
  const tip = $("#gloss-tip");
  if (tip) {
    let tipTimer = null;
    let activeDfn = null;
    const showG = (el) => {
      clearTimeout(tipTimer);
      const def = GLOSSARY[el.dataset.term];
      if (!def) return;
      activeDfn = el;
      el.setAttribute("aria-describedby", "gloss-tip");
      tip.innerHTML = `<b>${esc(el.dataset.term)}</b>${esc(def)}`;
      tip.hidden = false;
      const r = el.getBoundingClientRect();
      tip.style.left = Math.min(window.innerWidth - 340, Math.max(12, r.left)) + "px";
      tip.style.top = (r.bottom + 8 + 125 > window.innerHeight ? Math.max(12, r.top - tip.offsetHeight - 8) : r.bottom + 8) + "px";
    };
    const hideG = () => {
      clearTimeout(tipTimer);
      tipTimer = setTimeout(() => {
        tip.hidden = true;
        if (activeDfn) {
          activeDfn.removeAttribute("aria-describedby");
          activeDfn = null;
        }
      }, 180);
    };
    tip.addEventListener("mouseenter", () => clearTimeout(tipTimer));
    tip.addEventListener("mouseleave", hideG);
    $$("dfn[data-term]").forEach((el) => {
      el.tabIndex = 0;
      el.addEventListener("mouseenter", () => showG(el));
      el.addEventListener("focus", () => showG(el));
      el.addEventListener("mouseleave", hideG);
      el.addEventListener("blur", hideG);
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        clearTimeout(tipTimer);
        tip.hidden = true;
        if (activeDfn) {
          activeDfn.removeAttribute("aria-describedby");
          activeDfn = null;
        }
        document.querySelectorAll('[aria-describedby="gloss-tip"]').forEach((el) => el.removeAttribute("aria-describedby"));
      }
    });
  }

  // Render Docs Directory
  if ($("#docs-grid")) {
    $("#docs-grid").innerHTML = DOCS_NAV.map(
      (g) => `
      <div class="card">
        <span class="meta-label">${esc(g.group)}</span>
        <div style="display:grid;gap:0.55rem;margin-top:0.25rem;">
          ${g.items
            .map(
              (it) =>
                `<div><a href="${esc(it.href)}" style="font-weight:600;">${esc(it.label)}</a><p style="font-size:0.83rem;color:var(--muted);">${esc(it.desc)}</p></div>`
            )
            .join("")}
        </div>
      </div>`
    ).join("");
  }

  // Load api-cli-index.json
  loadApiCliData()
    .then((data) => {
      apiData = data;
      if ($("#ver-pill")) $("#ver-pill").textContent = `v${data.version}`;
      if ($("#foot-ver")) $("#foot-ver").textContent = `v${data.version}`;
      if ($("#api-stat-pill") && data.stats) {
        $("#api-stat-pill").textContent = `${data.stats.api_modules} MODULES · ${data.stats.cli_flags} FLAGS`;
      }
      [...new Set(data.modules.map((m) => m.group))].forEach((g) => {
        const o = document.createElement("option");
        o.value = g;
        o.textContent = g;
        $("#api-group").appendChild(o);
      });
      renderApiList();

      cmdItems = [
        ...baseCmdItems,
        ...data.modules.flatMap((mod) =>
          (mod.symbols || []).map((sym) => ({
            label: `${mod.module === "agentteams CLI" ? "CLI" : mod.module} · ${sym.name}`,
            tag: sym.kind,
            run: () => jumpToApiQuery(sym.name),
          }))
        ),
      ];
    })
    .catch((err) => {
      const al = $("#global-alert");
      if (al) {
        al.hidden = false;
        al.textContent = `CLI & API index unavailable: ${err.message}`;
      }
    });

  // --- Local CI & Cost Minimization View ---
  function renderCiCost() {
    const policyEl = $("#ci-policy");
    const pushesEl = $("#ci-pushes");
    const releasesEl = $("#ci-releases");
    if (!policyEl || !pushesEl || !releasesEl) return;
    const pushes = Number(pushesEl.value);
    const releases = Number(releasesEl.value);
    const pushesVal = $("#ci-pushes-val");
    const releasesVal = $("#ci-releases-val");
    if (pushesVal) pushesVal.textContent = String(pushes);
    if (releasesVal) releasesVal.textContent = String(releases);
    const res = evaluateCiCostModel(policyEl.value, pushes, releases);
    const out = $("#ci-cost-out");
    if (out) {
      out.className = "proof-out " + res.cls;
      out.textContent = `${res.billableMin.toLocaleString()} billable min/mo (${res.cloudRuns} cloud runs/mo) — ${res.savingsPct}% lower cloud spend vs. trunk baseline (${res.trunkRef.toLocaleString()} min/mo).`;
    }
    const snip = $("#ci-policy-snippet");
    if (snip) snip.textContent = res.policy.briefSnippet;
  }

  function renderCiGate() {
    const blockEl = $("#ci-block");
    const receiptEl = $("#ci-receipt");
    const cloudEl = $("#ci-cloud-green");
    const protEl = $("#ci-protected");
    if (!blockEl || !receiptEl || !cloudEl || !protEl) return;
    const g = evaluateLocalCiGate({
      blockEnabled: blockEl.checked,
      hasReceipt: receiptEl.checked,
      cloudGreen: cloudEl.checked,
      touchesProtected: protEl.checked,
    });
    const pOut = $("#ci-push-out");
    if (pOut) {
      pOut.className = "proof-out " + (g.pushAllowed ? (receiptEl.checked ? "ok" : "warn") : "err");
      pOut.textContent = g.pushVerdict;
    }
    const mOut = $("#ci-merge-out");
    if (mOut) {
      mOut.className = "proof-out " + g.mergeCls;
      mOut.textContent = g.mergeVerdict;
    }
    const cli = $("#ci-gate-cli");
    if (cli) cli.textContent = g.cli;
  }

  function renderCiView() {
    renderCiCost();
    renderCiGate();
    const tbl = $("#ci-matrix-table");
    if (tbl && !tbl.innerHTML) tbl.innerHTML = renderCiMatrixTableHtml();
  }
  ["#ci-policy", "#ci-pushes", "#ci-releases"].forEach((sel) => {
    const el = $(sel);
    if (!el) return;
    el.addEventListener("input", renderCiCost);
    el.addEventListener("change", renderCiCost);
  });
  ["#ci-block", "#ci-receipt", "#ci-cloud-green", "#ci-protected"].forEach((sel) => {
    const el = $(sel);
    if (!el) return;
    el.addEventListener("change", renderCiGate);
  });

  // --- Provider-Agnostic Message Bus Explorer ---
  const busState = {
    selectedId: "maildir_bus",
    hoveredId: null,
    depth: "overview",
    scenarioId: "e2ee",
  };

  const busPillStrip = $("#b-pill-strip");
  if (busPillStrip) {
    BUS_NODE_ORDER.forEach((id) => {
      const n = BUS_NODES[id];
      const b = document.createElement("button");
      b.type = "button";
      b.className = "dock-btn";
      b.dataset.bPill = id;
      b.title = n.label;
      b.innerHTML = `<span class="rel-dot" aria-hidden="true"></span><span>${esc(BUS_DOCK_SHORT[id] || n.label)}</span>`;
      b.addEventListener("click", () => {
        suppressTipUntil = Date.now() + 250;
        busState.hoveredId = null;
        hideNodeTooltip(b);
        busState.selectedId = id;
        redrawBusExplorer();
      });
      b.addEventListener("mouseenter", () => showNodeTooltip(b, BUS_NODES[id], BUS_NODES));
      b.addEventListener("focus", () => {
        if (b.matches(":focus-visible")) showNodeTooltip(b, BUS_NODES[id], BUS_NODES);
      });
      b.addEventListener("mouseleave", () => hideNodeTooltip(b));
      b.addEventListener("blur", () => hideNodeTooltip(b));
      busPillStrip.appendChild(b);
    });
  }

  function renderBusScenarios() {
    const box = $("#b-scenarios");
    if (!box) return;
    box.innerHTML = Object.values(BUS_SCENARIOS)
      .map(
        (sc) =>
          `<button type="button" class="btn sm${sc.id === busState.scenarioId ? " primary" : ""}" data-b-scen="${esc(sc.id)}" aria-pressed="${sc.id === busState.scenarioId}">${esc(sc.label)}</button>`
      )
      .join("");
    box.querySelectorAll("[data-b-scen]").forEach((btn) => {
      btn.addEventListener("click", () => {
        busState.scenarioId = btn.dataset.bScen;
        const sc = BUS_SCENARIOS[busState.scenarioId];
        if (sc && sc.activeNodes.length) busState.selectedId = sc.activeNodes[0];
        redrawBusExplorer();
      });
    });
    const sc = BUS_SCENARIOS[busState.scenarioId];
    const out = $("#b-scenario-out");
    if (out && sc) {
      out.className = "proof-out " + sc.cls;
      out.innerHTML = `<strong>${esc(sc.verdict)}</strong> — ${esc(sc.summary)}<span class="log-py">CLI: ${esc(sc.cli)}</span>`;
    }
  }

  function redrawBusExplorer() {
    renderBusScenarios();
    const slot = $("#b-svg-slot");
    const sel = BUS_NODES[busState.selectedId] || BUS_NODES.maildir_bus;
    const relSet = new Set(sel.relates || []);
    if ($("#b-trail")) $("#b-trail").textContent = `YOU ARE HERE // ${sel.label.toUpperCase()}`;
    if (slot) {
      slot.innerHTML = renderBusExplorerSvg(busState.selectedId, busState.hoveredId, busState.scenarioId);
      slot.querySelectorAll(".bus-node").forEach((g) => {
        const nid = g.dataset.busNode;
        const node = BUS_NODES[nid];
        const select = () => {
          suppressTipUntil = Date.now() + 250;
          busState.selectedId = nid;
          busState.hoveredId = null;
          hideNodeTooltip(g);
          redrawBusExplorer();
        };
        g.addEventListener("click", select);
        g.addEventListener("keydown", (e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            select();
          }
        });
        g.addEventListener("mouseenter", () => {
          busState.hoveredId = nid;
          showNodeTooltip(g, node, BUS_NODES);
        });
        g.addEventListener("focus", () => {
          if (g.matches(":focus-visible")) {
            busState.hoveredId = nid;
            showNodeTooltip(g, node, BUS_NODES);
          }
        });
        g.addEventListener("mouseleave", () => {
          busState.hoveredId = null;
          hideNodeTooltip(g);
        });
        g.addEventListener("blur", () => {
          busState.hoveredId = null;
          hideNodeTooltip(g);
        });
      });
    }
    if (busPillStrip) {
      busPillStrip.querySelectorAll("[data-b-pill]").forEach((b) => {
        const id = b.dataset.bPill;
        const active = id === busState.selectedId;
        const related = !active && relSet.has(id);
        b.setAttribute("aria-pressed", String(active));
        b.dataset.rel = String(related);
      });
    }
    const insp = $("#b-inspector");
    if (insp && sel) {
      const depthText = sel.depths[busState.depth] || sel.depths.overview;
      insp.innerHTML = `
        <div style="display:flex;justify-content:space-between;align-items:center;gap:0.5rem;flex-wrap:wrap;margin-bottom:0.4rem;">
          <span class="meta-tag">${esc(sel.category)} // ${esc(sel.tag)}</span>
          <span class="meta-tag">DEPTH: ${esc(busState.depth.toUpperCase())}</span>
        </div>
        <h3 style="margin:0 0 0.55rem;font-size:1.18rem;">${esc(sel.label)}</h3>
        <p style="margin:0 0 0.85rem;color:var(--text-2);font-size:0.92rem;">${esc(depthText)}</p>
        <div style="margin-bottom:0.85rem;">
          <span class="meta-label" style="margin-bottom:0.35rem;">RELATED CONTROLS (HIGHLIGHTED IN DOCK ABOVE)</span>
          <div style="display:flex;gap:0.35rem;flex-wrap:wrap;">
            ${sel.relates
              .map((rid) => {
                const rn = BUS_NODES[rid];
                return rn ? `<code>${esc(BUS_DOCK_SHORT[rid] || rn.label)}</code>` : "";
              })
              .join("")}
          </div>
        </div>
        <div>
          <span class="meta-tag" style="display:block;margin-bottom:0.35rem;">Open in this app</span>
          <div class="action-group-app">
            <button type="button" class="btn sm primary" id="b-jump-api">▶ Search API: ${esc(sel.apiQuery)}</button>
            <button type="button" class="btn sm primary" id="b-jump-gov">▶ Test in Governance Sandbox</button>
          </div>
        </div>
        <div class="action-group-docs">
          <span class="docs-label">Read doc page</span>
          <a class="doc-link" href="${esc(sel.docHref)}">Reference Doc ↗</a>
        </div>
      `;
      $("#b-jump-api")?.addEventListener("click", () => jumpToApiQuery(sel.apiQuery));
      $("#b-jump-gov")?.addEventListener("click", () => showView("governance"));
    }
    const tbl = $("#b-compare-table");
    if (tbl && !tbl.dataset.built) {
      tbl.dataset.built = "1";
      tbl.innerHTML = `<div class="table-scroll">
        <table class="series-table">
          <thead>
            <tr>
              <th style="text-align:left;">Component</th>
              <th style="text-align:left;">Layer / Role</th>
              <th style="text-align:left;">Invariant / Control</th>
              <th style="text-align:left;">Relates To</th>
            </tr>
          </thead>
          <tbody>
            ${BUS_NODE_ORDER.map((id) => {
              const n = BUS_NODES[id];
              return `<tr>
                <td style="text-align:left;"><strong>${esc(n.label)}</strong></td>
                <td style="text-align:left;">${esc(n.category)}</td>
                <td style="text-align:left;">${esc(n.brief)}</td>
                <td style="text-align:left;">${esc(n.relates.map((r) => BUS_NODES[r]?.label).join(", "))}</td>
              </tr>`;
            }).join("")}
          </tbody>
        </table>
      </div>`;
    }
  }
  $$("[data-b-depth]").forEach((btn) => {
    btn.addEventListener("click", () => {
      busState.depth = btn.dataset.bDepth;
      $$("[data-b-depth]").forEach((b) => {
        const on = b.dataset.bDepth === busState.depth;
        b.setAttribute("aria-pressed", String(on));
        b.classList.toggle("primary", on);
      });
      redrawBusExplorer();
      redrawHierarchyExplorer();
    });
  });

  // =========================================================================
  // TRACK A: HIERARCHICAL TEAM MANAGEMENT EXPLORER (#sec-bus-hierarchy + #sec-overview-hierarchy)
  // =========================================================================
  const hierState = {
    graphMode: "concept",
    selectedId: "root_mgr",
    hoveredId: null,
    scenarioId: "liaison_spec",
    flowStageIdx: null,
    flowTimer: null,
  };
  const ovHierState = {
    viewMode: "concept",
    graphMode: "concept",
    selectedId: "root_mgr",
    hoveredId: null,
    scenarioId: null,
    flowStageIdx: null,
    flowTimer: null,
  };

  function hierPalette() {
    const cs = getComputedStyle(document.documentElement);
    return {
      border: cs.getPropertyValue("--border-strong").trim() || "rgba(255,255,255,0.22)",
      text: cs.getPropertyValue("--text").trim() || "#fafafa",
      muted: cs.getPropertyValue("--muted").trim() || "#94949f",
      accent: cs.getPropertyValue("--accent").trim() || "#f59e0b",
      ok: cs.getPropertyValue("--ok").trim() || "#34d399",
      warn: cs.getPropertyValue("--warn").trim() || "#fbbf24",
      err: cs.getPropertyValue("--err").trim() || "#fb7185",
    };
  }

  function createHierarchyInstance(cfg) {
    const {
      state,
      idPrefix,
      conceptPrefix,
      scalingPrefix,
      getDepth,
      stepSel,
      playSel,
      resetSel,
      stagesSel,
      statusSel,
      pillStripSel,
      svgSlotSel,
      trailSel,
      inspectorSel,
      scenariosSel = null,
      scenarioOutSel = null,
      compareTableSel = null,
      onGraphModeChange = null,
    } = cfg;
    const pillStrip = $(pillStripSel);

    function stopPlay() {
      if (state.flowTimer) {
        clearInterval(state.flowTimer);
        state.flowTimer = null;
      }
      const playBtn = $(playSel);
      if (playBtn) {
        playBtn.setAttribute("aria-pressed", "false");
        playBtn.textContent = "Play";
      }
    }

    function stepFlow() {
      if (state.flowStageIdx === null) state.flowStageIdx = 0;
      else state.flowStageIdx = (state.flowStageIdx + 1) % HIERARCHY_FLOW_STAGES.length;
      const st = HIERARCHY_FLOW_STAGES[state.flowStageIdx];
      if (st && st.nodes.length) state.selectedId = st.nodes[0];
      if (state.flowStageIdx >= 3 && state.graphMode === "concept") {
        state.graphMode = "scaling";
        if (onGraphModeChange) onGraphModeChange("scaling");
      }
      redraw();
    }

    function togglePlay() {
      if (state.flowTimer) {
        stopPlay();
        return;
      }
      const playBtn = $(playSel);
      if (playBtn) {
        playBtn.setAttribute("aria-pressed", "true");
        playBtn.textContent = "Pause";
      }
      if (state.flowStageIdx === null) {
        state.flowStageIdx = 0;
        redraw();
      }
      state.flowTimer = setInterval(stepFlow, 1600);
    }

    $(stepSel)?.addEventListener("click", () => {
      stopPlay();
      stepFlow();
    });
    $(playSel)?.addEventListener("click", togglePlay);
    $(resetSel)?.addEventListener("click", () => {
      stopPlay();
      state.flowStageIdx = null;
      state.selectedId = "root_mgr";
      redraw();
    });

    function renderFlowBar() {
      const box = $(stagesSel);
      if (box) {
        box.innerHTML = HIERARCHY_FLOW_STAGES.map((st) => {
          const active = state.flowStageIdx === st.idx;
          return `<button type="button" class="h-stage-btn" data-h-stage="${st.idx}" aria-pressed="${active}" title="Stage ${esc(st.num)}: ${esc(st.title)}">
            <span class="h-stage-num" aria-hidden="true">${esc(st.num)}</span>
            <span class="h-stage-label">${esc(st.short)}</span>
          </button>`;
        }).join("");
        box.querySelectorAll("[data-h-stage]").forEach((btn) => {
          btn.addEventListener("click", () => {
            stopPlay();
            const idx = Number(btn.dataset.hStage);
            state.flowStageIdx = idx;
            const st = HIERARCHY_FLOW_STAGES[idx];
            if (st && st.nodes.length) state.selectedId = st.nodes[0];
            redraw();
          });
        });
      }
      const out = $(statusSel);
      if (out) {
        if (state.flowStageIdx === null) {
          out.className = "proof-out";
          out.innerHTML =
            `<strong>All 6 stages shown</strong> — Click <em>Step</em>, <em>Play</em>, or any numbered stage pill (1–6) to trace the hierarchical cascade on the SVG.`;
        } else {
          const st = HIERARCHY_FLOW_STAGES[state.flowStageIdx];
          out.className = "proof-out " + (st.cls || "ok");
          out.innerHTML = `<strong>Stage ${esc(st.num)} / 6: ${esc(st.title)}</strong> (${esc(st.graphHint)}) — ${esc(st.detail)}`;
        }
      }
    }

    function syncHighlight() {
      const hoveredId = state.hoveredId;
      const activeId = hoveredId || state.selectedId;
      const activeNode = HIERARCHY_NODES[activeId] || HIERARCHY_NODES.root_mgr;
      const relSet = new Set(activeNode.relates || []);

      const trail = $(trailSel);
      if (trail) {
        if (hoveredId && HIERARCHY_NODES[hoveredId]) {
          trail.textContent = `PREVIEWING // ${HIERARCHY_NODES[hoveredId].label.toUpperCase()}`;
        } else {
          const st =
            typeof state.flowStageIdx === "number"
              ? HIERARCHY_FLOW_STAGES[state.flowStageIdx]
              : null;
          const sel = HIERARCHY_NODES[state.selectedId] || HIERARCHY_NODES.root_mgr;
          trail.textContent = st
            ? `STAGE ${st.num}/6 // ${st.short.toUpperCase()}`
            : `YOU ARE HERE // ${sel.label.toUpperCase()}`;
        }
      }

      if (pillStrip) {
        pillStrip.querySelectorAll("[data-h-pill]").forEach((b) => {
          const id = b.dataset.hPill;
          const isSelected = id === state.selectedId;
          const isHovered = id === hoveredId;
          const isRel = id !== activeId && relSet.has(id);
          b.setAttribute("aria-pressed", String(isSelected));
          b.dataset.hovered = String(isHovered);
          b.dataset.rel = String(isRel);
        });
      }

      const svg = $(`${svgSlotSel} svg`);
      if (!svg) return;
      const { border, text, muted, accent, ok, warn, err } = hierPalette();
      const prefix = svg.dataset.markerPrefix || (state.graphMode === "scaling" ? scalingPrefix : conceptPrefix);
      const flowStage =
        typeof state.flowStageIdx === "number" && HIERARCHY_FLOW_STAGES[state.flowStageIdx]
          ? HIERARCHY_FLOW_STAGES[state.flowStageIdx]
          : null;
      const scenario = state.scenarioId ? HIERARCHY_SCENARIOS[state.scenarioId] : null;
      const activeTone = flowStage ? flowStage.cls : scenario ? scenario.cls : "";
      const toneKey = activeTone === "err" ? "err" : activeTone === "warn" ? "warn" : activeTone === "ok" ? "ok" : "accent";
      const toneColor = toneKey === "err" ? err : toneKey === "warn" ? warn : toneKey === "ok" ? ok : accent;
      const scenSet = flowStage ? new Set(flowStage.nodes) : new Set(scenario ? scenario.activeNodes : []);
      const flowEdges = flowStage ? new Set(flowStage.edges) : null;

      svg.querySelectorAll(".hier-node[data-hier-node]").forEach((g) => {
        const id = g.dataset.hierNode;
        const rect = g.querySelector("rect");
        const dot = g.querySelector("[data-node-dot]");
        if (hoveredId) {
          const isHot = id === hoveredId;
          const isRel = relSet.has(id);
          const isSel = id === state.selectedId;
          const stroke = isHot ? accent : isRel ? accent : isSel ? text : border;
          const sw = isHot ? 2.5 : isRel ? 1.85 : 1.1;
          g.setAttribute("opacity", isHot || isRel || isSel ? "1" : "0.3");
          if (rect) {
            rect.setAttribute("stroke", stroke);
            rect.setAttribute("stroke-width", String(sw));
          }
          if (dot) {
            dot.setAttribute("fill", accent);
            dot.setAttribute("opacity", isHot || isRel ? "1" : "0");
          }
        } else {
          const isSel = id === state.selectedId;
          const inHighlight = scenSet.has(id);
          const isRel = id === activeId || relSet.has(id);
          const isLeaf = rect && Number(rect.getAttribute("height")) <= 45 && id === "leaf_sovereign";
          const stroke = inHighlight ? toneColor : isSel || isRel ? accent : border;
          const sw = isLeaf ? (inHighlight || isSel || isRel ? 1.7 : 1) : isSel || (flowStage && inHighlight) ? 2.3 : inHighlight || isRel ? 1.8 : 1.1;
          const op = flowStage ? (inHighlight ? "1" : "0.42") : !isRel && !inHighlight ? "0.48" : "1";
          g.setAttribute("opacity", op);
          if (rect) {
            rect.setAttribute("stroke", stroke);
            rect.setAttribute("stroke-width", String(sw));
          }
          if (dot) {
            dot.setAttribute("fill", inHighlight ? toneColor : accent);
            dot.setAttribute("opacity", isSel || inHighlight ? "1" : "0");
          }
        }
      });

      svg.querySelectorAll("[data-hier-edge]").forEach((p) => {
        const eid = p.dataset.hierEdge;
        const a = p.dataset.edgeA;
        const b = p.dataset.edgeB;
        const noArrow = p.dataset.edgeNoarrow === "true";
        let isActive;
        let stroke;
        let mKey;
        let op;
        if (hoveredId) {
          isActive = a === hoveredId || b === hoveredId;
          stroke = isActive ? accent : border;
          mKey = isActive ? "accent" : "def";
          op = isActive ? "1" : "0.18";
        } else {
          isActive = flowEdges
            ? flowEdges.has(eid) ||
              (eid === "roster_to_beta" && flowEdges.has("roster_to_sub")) ||
              (eid === "beta_to_leaf" && flowEdges.has("sub_to_leaf"))
            : a === activeId || b === activeId || (scenSet.size > 0 && scenSet.has(a) && scenSet.has(b));
          stroke = isActive ? toneColor : border;
          mKey = isActive ? toneKey : "def";
          op = flowEdges ? (isActive ? "1" : "0.25") : !isActive ? "0.34" : "0.94";
        }
        p.setAttribute("stroke", stroke);
        p.setAttribute("stroke-width", isActive ? "2.15" : "1.3");
        p.setAttribute("opacity", op);
        if (!noArrow) p.setAttribute("marker-end", `url(#${prefix}-arr-${mKey})`);
      });

      svg.querySelectorAll("[data-edge-pill]").forEach((g) => {
        const eid = g.dataset.edgePill;
        const a = g.dataset.edgeA;
        const b = g.dataset.edgeB;
        const pillRect = g.querySelector("rect");
        const pillText = g.querySelector("text");
        let isActive;
        let stroke;
        let op;
        if (hoveredId) {
          isActive =
            a === hoveredId ||
            b === hoveredId ||
            (state.graphMode === "concept" &&
              hoveredId === "sub_mgr_beta" &&
              (eid === "roster_to_sub" || eid === "sub_to_leaf"));
          stroke = isActive ? accent : border;
          op = isActive ? "1" : "0.2";
        } else {
          isActive = flowEdges
            ? flowEdges.has(eid)
            : a === activeId || b === activeId || (scenSet.size > 0 && scenSet.has(a) && scenSet.has(b));
          stroke = isActive ? toneColor : border;
          op = flowEdges ? (isActive ? "1" : "0.25") : !isActive ? "0.34" : "0.94";
        }
        g.setAttribute("opacity", op);
        if (pillRect) {
          pillRect.setAttribute("stroke", stroke);
          pillRect.setAttribute("stroke-width", isActive ? "0.9" : "0.55");
        }
        if (pillText) {
          pillText.setAttribute("fill", isActive ? text : muted);
          pillText.setAttribute("font-weight", isActive ? "600" : "500");
        }
      });
    }

    if (pillStrip) {
      HIERARCHY_NODE_ORDER.forEach((id) => {
        const n = HIERARCHY_NODES[id];
        const b = document.createElement("button");
        b.type = "button";
        b.className = "dock-btn h-dock-card";
        b.dataset.hPill = id;
        b.dataset.hovered = "false";
        b.dataset.rel = "false";
        b.title = n.label;
        b.innerHTML = `${renderHierarchyMiniGraphSvg(id)}<span class="h-card-meta"><span class="rel-dot" aria-hidden="true"></span><span class="h-card-label">${esc(HIERARCHY_DOCK_SHORT[id] || n.label)}</span></span>`;
        b.addEventListener("click", () => {
          suppressTipUntil = Date.now() + 250;
          state.hoveredId = null;
          hideNodeTooltip(b);
          state.selectedId = id;
          redraw();
        });
        b.addEventListener("mouseenter", () => {
          state.hoveredId = id;
          syncHighlight();
          showNodeTooltip(b, HIERARCHY_NODES[id], HIERARCHY_NODES, { preferAbove: true });
        });
        b.addEventListener("focus", () => {
          if (b.matches(":focus-visible")) {
            state.hoveredId = id;
            syncHighlight();
            showNodeTooltip(b, HIERARCHY_NODES[id], HIERARCHY_NODES, { preferAbove: true });
          }
        });
        b.addEventListener("mouseleave", () => {
          state.hoveredId = null;
          syncHighlight();
          hideNodeTooltip(b);
        });
        b.addEventListener("blur", () => {
          state.hoveredId = null;
          syncHighlight();
          hideNodeTooltip(b);
        });
        pillStrip.appendChild(b);
      });
    }

    function renderScenarios() {
      if (!scenariosSel) return;
      const box = $(scenariosSel);
      if (!box) return;
      box.innerHTML = Object.values(HIERARCHY_SCENARIOS)
        .map(
          (sc) =>
            `<button type="button" class="btn sm${sc.id === state.scenarioId ? " primary" : ""}" data-h-scen="${esc(sc.id)}" aria-pressed="${sc.id === state.scenarioId}">${esc(sc.label)}</button>`
        )
        .join("");
      box.querySelectorAll("[data-h-scen]").forEach((btn) => {
        btn.addEventListener("click", () => {
          stopPlay();
          state.flowStageIdx = null;
          state.scenarioId = btn.dataset.hScen;
          const sc = HIERARCHY_SCENARIOS[state.scenarioId];
          if (sc?.preferredGraph) {
            state.graphMode = sc.preferredGraph;
            if (onGraphModeChange) onGraphModeChange(state.graphMode);
          }
          if (sc && sc.activeNodes.length) state.selectedId = sc.activeNodes[0];
          redraw();
        });
      });
      const sc = HIERARCHY_SCENARIOS[state.scenarioId];
      const out = scenarioOutSel ? $(scenarioOutSel) : null;
      if (out && sc) {
        out.className = "proof-out " + sc.cls;
        out.innerHTML = `<strong>${esc(sc.verdict)}</strong> — ${esc(sc.summary)}<span class="log-py">CLI: ${esc(sc.cli)}</span>`;
      }
    }

    function redraw() {
      renderScenarios();
      renderFlowBar();
      if (idPrefix === "h") {
        $$("[data-h-graph]").forEach((b) => {
          const on = b.dataset.hGraph === state.graphMode;
          b.setAttribute("aria-pressed", String(on));
          b.classList.toggle("primary", on);
        });
      }
      const slot = $(svgSlotSel);
      const sel = HIERARCHY_NODES[state.selectedId] || HIERARCHY_NODES.root_mgr;
      const prevSvgFocus = document.activeElement?.closest?.(`${svgSlotSel} [data-hier-node]`)?.dataset.hierNode || null;
      if (slot) {
        slot.innerHTML =
          state.graphMode === "scaling"
            ? renderHierarchyScalingSvg(state.selectedId, state.hoveredId, state.scenarioId, state.flowStageIdx, scalingPrefix)
            : renderHierarchyConceptSvg(state.selectedId, state.hoveredId, state.scenarioId, state.flowStageIdx, conceptPrefix);
        slot.querySelectorAll(".hier-node").forEach((g) => {
          const nid = g.dataset.hierNode;
          const node = HIERARCHY_NODES[nid];
          if (!node) return;
          const select = () => {
            suppressTipUntil = Date.now() + 250;
            state.selectedId = nid;
            state.hoveredId = null;
            hideNodeTooltip(g);
            redraw();
          };
          g.addEventListener("click", select);
          g.addEventListener("keydown", (e) => {
            if (e.key === "Enter" || e.key === " ") {
              e.preventDefault();
              select();
            }
          });
          g.addEventListener("mouseenter", () => {
            state.hoveredId = nid;
            syncHighlight();
            showNodeTooltip(g, node, HIERARCHY_NODES);
          });
          g.addEventListener("focus", () => {
            if (g.matches(":focus-visible")) {
              state.hoveredId = nid;
              syncHighlight();
              showNodeTooltip(g, node, HIERARCHY_NODES);
            }
          });
          g.addEventListener("mouseleave", () => {
            state.hoveredId = null;
            syncHighlight();
            hideNodeTooltip(g);
          });
          g.addEventListener("blur", () => {
            state.hoveredId = null;
            syncHighlight();
            hideNodeTooltip(g);
          });
        });
        if (prevSvgFocus) {
          const restored = slot.querySelector(`.hier-node[data-hier-node="${prevSvgFocus}"]`);
          if (restored) restored.focus({ preventScroll: true });
        }
      }
      syncHighlight();
      const insp = $(inspectorSel);
      if (insp && sel) {
        const depth = getDepth();
        const depthText = sel.depths[depth] || sel.depths.overview;
        const jumpApiId = `${idPrefix}-jump-api`;
        const jumpGovId = `${idPrefix}-jump-gov`;
        insp.innerHTML = `
          <div style="display:flex;justify-content:space-between;align-items:center;gap:0.5rem;flex-wrap:wrap;margin-bottom:0.4rem;">
            <span class="meta-tag">${esc(sel.category)} // ${esc(sel.tag)}</span>
            <span class="meta-tag">DEPTH: ${esc(depth.toUpperCase())}</span>
          </div>
          <h3 style="margin:0 0 0.5rem;font-size:1.15rem;">${esc(sel.label)}</h3>
          <div class="h-motif-wrap">${renderHierarchyMotifSvg(sel.id)}</div>
          <p style="margin:0 0 0.85rem;color:var(--text-2);font-size:0.92rem;">${esc(depthText)}</p>
          <div style="margin-bottom:0.85rem;">
            <span class="meta-label" style="margin-bottom:0.35rem;">RELATED CONTROLS (HIGHLIGHTED IN DOCK ABOVE)</span>
            <div style="display:flex;gap:0.35rem;flex-wrap:wrap;">
              ${sel.relates
                .map((rid) => {
                  const rn = HIERARCHY_NODES[rid];
                  return rn ? `<code>${esc(HIERARCHY_DOCK_SHORT[rid] || rn.label)}</code>` : "";
                })
                .join("")}
            </div>
          </div>
          <div>
            <span class="meta-tag" style="display:block;margin-bottom:0.35rem;">Open in this app</span>
            <div class="action-group-app">
              <button type="button" class="btn sm primary" id="${esc(jumpApiId)}">▶ Search API: ${esc(sel.apiQuery)}</button>
              <button type="button" class="btn sm primary" id="${esc(jumpGovId)}">▶ Test in Governance Sandbox</button>
            </div>
          </div>
          <div class="action-group-docs">
            <span class="docs-label">Read doc page</span>
            <a class="doc-link" href="${esc(sel.docHref)}">Coordination Guide ↗</a>
          </div>
        `;
        $(`#${jumpApiId}`)?.addEventListener("click", () => jumpToApiQuery(sel.apiQuery));
        $(`#${jumpGovId}`)?.addEventListener("click", () => showView("governance"));
      }
      if (compareTableSel) {
        const tbl = $(compareTableSel);
        if (tbl && !tbl.dataset.built) {
          tbl.dataset.built = "1";
          tbl.innerHTML = `<div class="table-scroll" style="margin-bottom:0.9rem;">
            <table class="series-table">
              <thead>
                <tr>
                  <th style="text-align:left;">Authority Axis (Non-Conflatable)</th>
                  <th style="text-align:left;">On-Disk Artifact / Module</th>
                  <th style="text-align:left;">Binding Invariant</th>
                </tr>
              </thead>
              <tbody>
                ${HIERARCHY_AUTHORITY_AXES.map(
                  (a) => `<tr>
                    <td style="text-align:left;"><strong>${esc(a.axis)}</strong></td>
                    <td style="text-align:left;"><code>${esc(a.artifact)}</code></td>
                    <td style="text-align:left;">${esc(a.invariant)}</td>
                  </tr>`
                ).join("")}
              </tbody>
            </table>
          </div>
          <div class="table-scroll">
            <table class="series-table">
              <thead>
                <tr>
                  <th style="text-align:left;">Hierarchy Role</th>
                  <th style="text-align:left;">Layer</th>
                  <th style="text-align:left;">Responsibility &amp; On-Disk Artifacts</th>
                </tr>
              </thead>
              <tbody>
                ${HIERARCHY_NODE_ORDER.map((id) => {
                  const n = HIERARCHY_NODES[id];
                  return `<tr>
                    <td style="text-align:left;"><strong>${esc(n.label)}</strong></td>
                    <td style="text-align:left;">${esc(n.category)}</td>
                    <td style="text-align:left;">${esc(n.brief)}</td>
                  </tr>`;
                }).join("")}
              </tbody>
            </table>
          </div>`;
        }
      }
    }

    return { stopPlay, renderFlowBar, syncHighlight, redraw };
  }

  const busHier = createHierarchyInstance({
    state: hierState,
    idPrefix: "h",
    conceptPrefix: "ha",
    scalingPrefix: "hb",
    getDepth: () => busState.depth,
    stepSel: "#h-flow-step",
    playSel: "#h-flow-play",
    resetSel: "#h-flow-reset",
    stagesSel: "#h-flow-stages",
    statusSel: "#h-flow-status",
    pillStripSel: "#h-pill-strip",
    svgSlotSel: "#h-svg-slot",
    trailSel: "#h-trail",
    inspectorSel: "#h-inspector",
    scenariosSel: "#h-scenarios",
    scenarioOutSel: "#h-scenario-out",
    compareTableSel: "#h-compare-table",
  });
  const stopHierarchyPlay = () => busHier.stopPlay();
  const renderHierarchyFlowBar = () => busHier.renderFlowBar();
  const syncHierarchyHighlight = () => busHier.syncHighlight();
  const redrawHierarchyExplorer = () => busHier.redraw();

  $$("[data-h-graph]").forEach((btn) => {
    btn.addEventListener("click", () => {
      hierState.graphMode = btn.dataset.hGraph === "scaling" ? "scaling" : "concept";
      redrawHierarchyExplorer();
    });
  });

  function syncOvModeTabs() {
    $$("[data-ov-h-mode]").forEach((b) => {
      const on = b.dataset.ovHMode === ovHierState.viewMode;
      b.setAttribute("aria-pressed", String(on));
      b.classList.toggle("primary", on);
    });
  }

  const ovHier = createHierarchyInstance({
    state: ovHierState,
    idPrefix: "ov-h",
    conceptPrefix: "ov-ha",
    scalingPrefix: "ov-hb",
    getDepth: () => "overview",
    stepSel: "#ov-h-step",
    playSel: "#ov-h-play",
    resetSel: "#ov-h-reset",
    stagesSel: "#ov-h-flow-stages",
    statusSel: "#ov-h-status",
    pillStripSel: "#ov-h-pill-strip",
    svgSlotSel: "#ov-h-svg-slot",
    trailSel: "#ov-h-trail",
    inspectorSel: "#ov-h-inspector",
    onGraphModeChange: (gm) => {
      if (ovHierState.viewMode !== "workflow") {
        ovHierState.viewMode = gm;
        syncOvModeTabs();
      }
    },
  });
  const stopOvHierarchyPlay = () => ovHier.stopPlay();
  const redrawOvHierarchyExplorer = () => ovHier.redraw();

  const ovGraphPanel = $("#ov-h-graph-panel");
  const ovWorkflowPanel = $("#ov-h-workflow-panel");
  const ovWfFrame = $("#ov-h-wf-frame");
  const ovOpenOverlayBtn = $("#ov-h-open-overlay");

  function setOvHierMode(mode) {
    const next = mode === "scaling" || mode === "workflow" ? mode : "concept";
    ovHierState.viewMode = next;
    if (next === "workflow") {
      stopOvHierarchyPlay();
      if (ovGraphPanel) ovGraphPanel.hidden = true;
      if (ovWorkflowPanel) ovWorkflowPanel.hidden = false;
      if (ovWfFrame && !ovWfFrame.getAttribute("src") && ovWfFrame.dataset.src) {
        ovWfFrame.setAttribute("src", ovWfFrame.dataset.src);
      }
      syncWfFrameTheme(ovWfFrame);
    } else {
      ovHierState.graphMode = next;
      if (ovGraphPanel) ovGraphPanel.hidden = false;
      if (ovWorkflowPanel) ovWorkflowPanel.hidden = true;
      redrawOvHierarchyExplorer();
    }
    syncOvModeTabs();
  }
  $$("[data-ov-h-mode]").forEach((btn) => {
    btn.addEventListener("click", () => setOvHierMode(btn.dataset.ovHMode));
  });

  // =========================================================================
  // TRACK B: GETTING STARTED TAB (#view-start)
  // =========================================================================
  const startState = {
    ideId: "vscode",
    providerId: "claude",
  };

  const starterPre = $("#s-starter-prompt");
  if (starterPre) starterPre.textContent = START_STARTER_PROMPT;

  const copyPromptBtn = $("#s-copy-prompt");
  if (copyPromptBtn) {
    copyPromptBtn.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(START_STARTER_PROMPT);
        copyPromptBtn.textContent = "Copied Starter Prompt";
      } catch {
        copyPromptBtn.textContent = "Copy Starter Prompt";
      }
      setTimeout(() => {
        copyPromptBtn.textContent = "Copy Starter Prompt";
      }, 1800);
    });
  }

  function renderStartView() {
    const ideBox = $("#s-ide-picker");
    if (ideBox) {
      ideBox.innerHTML =
        `<span class="meta-tag" style="margin:0 0.25rem 0 0;">1. Editor / IDE</span>` +
        Object.values(START_IDES)
          .map(
            (ide) =>
              `<button type="button" class="btn sm${ide.id === startState.ideId ? " primary" : ""}" data-s-ide="${esc(ide.id)}" aria-pressed="${ide.id === startState.ideId}">${esc(ide.label)} <span style="opacity:0.75;font-size:0.72rem;">(${esc(ide.badge)})</span></button>`
          )
          .join("");
      ideBox.querySelectorAll("[data-s-ide]").forEach((b) => {
        b.addEventListener("click", () => {
          startState.ideId = b.dataset.sIde;
          renderStartView();
        });
      });
    }

    const provBox = $("#s-provider-picker");
    if (provBox) {
      provBox.innerHTML =
        `<span class="meta-tag" style="margin:0 0.25rem 0 0;">2. AI Provider</span>` +
        Object.values(START_PROVIDERS)
          .map(
            (p) =>
              `<button type="button" class="btn sm${p.id === startState.providerId ? " primary" : ""}" data-s-prov="${esc(p.id)}" aria-pressed="${p.id === startState.providerId}">${esc(p.label)}</button>`
          )
          .join("");
      provBox.querySelectorAll("[data-s-prov]").forEach((b) => {
        b.addEventListener("click", () => {
          startState.providerId = b.dataset.sProv;
          renderStartView();
        });
      });
    }

    const out = $("#s-setup-out");
    if (out) {
      const plan = renderStartSetupPlan(startState.ideId, startState.providerId);
      out.innerHTML = `
        <div class="grid-2" style="gap:0.85rem;">
          <div class="card">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:0.4rem;flex-wrap:wrap;margin-bottom:0.4rem;">
              <strong>${esc(plan.ide.label)} + ${esc(plan.prov.label)}</strong>
              <span class="meta-tag" style="margin:0;">--framework ${esc(plan.prov.framework)}</span>
            </div>
            <p style="font-size:0.85rem;color:var(--text-2);margin:0 0 0.45rem;">${esc(plan.ide.summary)}</p>
            <p style="font-size:0.82rem;color:var(--text-2);margin:0 0 0.45rem;"><strong>Provider surface:</strong> ${esc(plan.prov.summary)}</p>
            <p style="font-size:0.81rem;color:var(--muted);margin:0 0 0.65rem;"><strong>Important note:</strong> ${esc(plan.ide.caveat)}</p>
            <div style="display:flex;gap:0.45rem;flex-wrap:wrap;">
              <a class="doc-link" href="${esc(plan.ide.downloadUrl)}" target="_blank" rel="noopener noreferrer">${esc(plan.ide.downloadLabel)}</a>
              <a class="doc-link" href="${esc(plan.prov.docsUrl)}" target="_blank" rel="noopener noreferrer">${esc(plan.prov.label)} Docs ↗</a>
              ${plan.prov.extraUrl ? `<a class="doc-link" href="${esc(plan.prov.extraUrl)}" target="_blank" rel="noopener noreferrer">${esc(plan.prov.extraLabel)}</a>` : ""}
            </div>
          </div>
          <div class="card">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:0.4rem;margin-bottom:0.45rem;">
              <span class="meta-label" style="margin:0;">TAILORED SETUP COMMANDS</span>
              <button type="button" class="btn sm" id="s-copy-cli">Copy Commands</button>
            </div>
            <pre style="margin:0;font-size:0.78rem;white-space:pre-wrap;"><code>${esc(plan.cliBlock)}</code></pre>
          </div>
        </div>
      `;
      const copyCli = $("#s-copy-cli");
      if (copyCli) {
        copyCli.addEventListener("click", async () => {
          try {
            await navigator.clipboard.writeText(plan.cliBlock);
            copyCli.textContent = "Copied";
          } catch {
            copyCli.textContent = "Copy Commands";
          }
          setTimeout(() => {
            copyCli.textContent = "Copy Commands";
          }, 1500);
        });
      }
    }

    const dlGrid = $("#s-downloads-grid");
    if (dlGrid && !dlGrid.dataset.built) {
      dlGrid.dataset.built = "1";
      dlGrid.innerHTML = START_DOWNLOAD_GROUPS.map(
        (grp) => `
          <div class="card">
            <span class="meta-label" style="margin:0 0 0.5rem;">${esc(grp.group.toUpperCase())}</span>
            <ul style="margin:0;padding-left:1.05rem;font-size:0.83rem;display:grid;gap:0.4rem;">
              ${grp.items
                .map(
                  (it) =>
                    `<li><a class="doc-link" href="${esc(it.url)}" target="_blank" rel="noopener noreferrer" style="padding:0;border:none;background:none;">${esc(it.name)} ↗</a><br><span style="color:var(--muted);font-size:0.77rem;">${esc(it.note)}</span></li>`
                )
                .join("")}
            </ul>
          </div>`
      ).join("");
    }
  }

  // =========================================================================
  // WORKFLOW COMMUNICATIONS GRAPH EMBED & OVERLAY (#sec-bus-workflows)
  // =========================================================================
  const WF_DEMO_SRC = "./landing/workflow-graph-demo.html";
  const wfInlineFrame = $("#wf-inline-frame");
  const wfOverlayFrame = $("#wf-overlay-frame");
  const wfOverlayBackdrop = $("#wf-overlay-backdrop");
  const wfOpenOverlayBtn = $("#wf-open-overlay");
  const wfCloseOverlayBtn = $("#wf-overlay-close");
  const wfModeInteractiveBtn = $("#wf-mode-interactive");
  const wfModeSnapshotBtn = $("#wf-mode-snapshot");
  const wfInteractivePanel = $("#wf-interactive-panel");
  const wfStaticPanel = $("#wf-static-panel");
  let wfPrevFocus = null;
  let wfBackdropDownTarget = null;

  function syncWfFrameTheme(frame) {
    if (!frame || !frame.contentWindow) return;
    try {
      frame.contentWindow.postMessage(
        { type: "comm-graph:theme", theme: isDark() ? "dark" : "light" },
        "*"
      );
    } catch {
      // Ignore detached or sandboxed frame errors.
    }
  }
  function syncWfThemes() {
    syncWfFrameTheme(wfInlineFrame);
    syncWfFrameTheme(wfOverlayFrame);
    syncWfFrameTheme(ovWfFrame);
  }
  wfInlineFrame?.addEventListener("load", () => syncWfFrameTheme(wfInlineFrame));
  wfOverlayFrame?.addEventListener("load", () => syncWfFrameTheme(wfOverlayFrame));
  ovWfFrame?.addEventListener("load", () => syncWfFrameTheme(ovWfFrame));

  function setWfMode(mode) {
    const showInteractive = mode !== "snapshot";
    if (wfInteractivePanel) wfInteractivePanel.hidden = !showInteractive;
    if (wfStaticPanel) wfStaticPanel.hidden = showInteractive;
    if (wfModeInteractiveBtn) {
      wfModeInteractiveBtn.setAttribute("aria-pressed", String(showInteractive));
      wfModeInteractiveBtn.classList.toggle("primary", showInteractive);
    }
    if (wfModeSnapshotBtn) {
      wfModeSnapshotBtn.setAttribute("aria-pressed", String(!showInteractive));
      wfModeSnapshotBtn.classList.toggle("primary", !showInteractive);
    }
    if (showInteractive) syncWfFrameTheme(wfInlineFrame);
  }
  wfModeInteractiveBtn?.addEventListener("click", () => setWfMode("interactive"));
  wfModeSnapshotBtn?.addEventListener("click", () => setWfMode("snapshot"));

  function openWfOverlay() {
    if (!wfOverlayBackdrop) return;
    wfPrevFocus = document.activeElement;
    if (wfOverlayFrame && !wfOverlayFrame.getAttribute("src")) {
      wfOverlayFrame.setAttribute("src", WF_DEMO_SRC);
    }
    wfOverlayBackdrop.hidden = false;
    syncWfFrameTheme(wfOverlayFrame);
    wfCloseOverlayBtn?.focus({ preventScroll: true });
  }
  function closeWfOverlay() {
    if (!wfOverlayBackdrop || wfOverlayBackdrop.hidden) return;
    wfOverlayBackdrop.hidden = true;
    const prev = wfPrevFocus;
    wfPrevFocus = null;
    if (prev && typeof prev.focus === "function") prev.focus({ preventScroll: true });
  }
  wfOpenOverlayBtn?.addEventListener("click", openWfOverlay);
  ovOpenOverlayBtn?.addEventListener("click", openWfOverlay);
  wfCloseOverlayBtn?.addEventListener("click", closeWfOverlay);
  wfOverlayBackdrop?.addEventListener("mousedown", (ev) => {
    wfBackdropDownTarget = ev.target;
  });
  wfOverlayBackdrop?.addEventListener("mouseup", (ev) => {
    if (ev.target === wfOverlayBackdrop && wfBackdropDownTarget === wfOverlayBackdrop) {
      closeWfOverlay();
    }
    wfBackdropDownTarget = null;
  });
  document.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape" && wfOverlayBackdrop && !wfOverlayBackdrop.hidden) {
      closeWfOverlay();
    }
  });
  window.addEventListener("message", (ev) => {
    if (ev.data?.type === "comm-graph:escape" && wfOverlayFrame && ev.source === wfOverlayFrame.contentWindow) {
      closeWfOverlay();
    }
  });

  // =========================================================================
  // FEATURE A: STICKY PER-SECTION SUB-NAVIGATION TABS (.view-subnav)
  // =========================================================================
  let subnavObserver = null;
  let activeSubnavView = "overview";
  let activeSubnavTargets = [];
  let subnavLockUntil = 0;
  let subnavScrollRaf = 0;

  function getStickyHeaderHeight() {
    const topbar = $(".topbar");
    const topbarH = topbar ? Math.floor(topbar.getBoundingClientRect().height) : 48;
    const activeSubnav = $(`#view-${activeSubnavView} .view-subnav`);
    const subnavH = activeSubnav ? Math.ceil(activeSubnav.getBoundingClientRect().height) : 44;
    return { topbarH, subnavH, total: Math.max(0, topbarH - 1) + subnavH };
  }

  function syncStickyMetrics() {
    const { topbarH, subnavH } = getStickyHeaderHeight();
    root.style.setProperty("--topbar-h", `${topbarH}px`);
    root.style.setProperty("--subnav-h", `${subnavH}px`);
  }
  syncStickyMetrics();
  window.addEventListener("resize", syncStickyMetrics);
  if (typeof ResizeObserver === "function") {
    const topbarEl = $(".topbar");
    if (topbarEl) new ResizeObserver(syncStickyMetrics).observe(topbarEl);
  }

  function scrollTabIntoContainer(tablist, tab) {
    if (!tablist || !tab) return;
    const listRect = tablist.getBoundingClientRect();
    const tabRect = tab.getBoundingClientRect();
    if (tabRect.left < listRect.left + 8) {
      tablist.scrollTo({
        left: Math.max(0, tablist.scrollLeft + (tabRect.left - listRect.left) - 12),
        behavior: "smooth",
      });
    } else if (tabRect.right > listRect.right - 8) {
      tablist.scrollTo({
        left: tablist.scrollLeft + (tabRect.right - listRect.right) + 12,
        behavior: "smooth",
      });
    }
  }

  function scrollToSection(targetEl, { behavior = "smooth" } = {}) {
    if (!targetEl) return;
    if (targetEl.tagName === "DETAILS") targetEl.open = true;
    syncStickyMetrics();
    const { total } = getStickyHeaderHeight();
    const targetY = Math.max(
      0,
      Math.round(window.scrollY + targetEl.getBoundingClientRect().top - total - 12)
    );
    subnavLockUntil = Date.now() + 850;
    window.scrollTo({ top: targetY, behavior });
  }

  function setSubnavActive(viewEl, targetId) {
    if (!viewEl || !targetId) return;
    const tabs = [...viewEl.querySelectorAll(".view-subnav .subnav-tab[data-subnav-target]")];
    tabs.forEach((tab) => {
      const active = tab.dataset.subnavTarget === targetId;
      if (active) {
        tab.setAttribute("aria-current", "location");
        tab.setAttribute("aria-selected", "true");
        tab.setAttribute("tabindex", "0");
      } else {
        tab.removeAttribute("aria-current");
        tab.setAttribute("aria-selected", "false");
        tab.setAttribute("tabindex", "-1");
      }
    });
  }

  function updateSubnavFromScroll() {
    if (Date.now() < subnavLockUntil) return;
    const viewEl = $(`#view-${activeSubnavView}`);
    const targets = activeSubnavTargets;
    if (!viewEl || !targets.length) return;
    const maxScroll = Math.max(0, document.documentElement.scrollHeight - window.innerHeight);
    let activeId = targets[0].id;
    if (window.scrollY <= 4) {
      activeId = targets[0].id;
    } else if (maxScroll > 0 && window.scrollY >= maxScroll - 4) {
      activeId = targets[targets.length - 1].id;
    } else {
      const { total } = getStickyHeaderHeight();
      const probeY = total + 24;
      let prevTop = -Infinity;
      for (const el of targets) {
        const top = el.getBoundingClientRect().top;
        // Skip side-by-side peers sharing the same vertical band (e.g. 2-col grid) so scroll-spy stays monotonic.
        if (top <= probeY && top > prevTop + 4) {
          activeId = el.id;
          prevTop = top;
        }
      }
    }
    const prevActive = viewEl.querySelector('.view-subnav .subnav-tab[aria-current="location"]');
    if (prevActive && prevActive.dataset.subnavTarget === activeId) return;
    setSubnavActive(viewEl, activeId);
    const tablist = viewEl.querySelector(".view-subnav .subnav-tabs");
    const nextTab = viewEl.querySelector(`.view-subnav .subnav-tab[data-subnav-target="${activeId}"]`);
    if (tablist && nextTab) scrollTabIntoContainer(tablist, nextTab);
  }

  window.addEventListener(
    "scroll",
    () => {
      if (subnavScrollRaf) return;
      subnavScrollRaf = requestAnimationFrame(() => {
        subnavScrollRaf = 0;
        updateSubnavFromScroll();
      });
    },
    { passive: true }
  );

  function activateSubnavForView(viewId, preferredTargetId = "") {
    activeSubnavView = viewId;
    if (subnavObserver) {
      subnavObserver.disconnect();
      subnavObserver = null;
    }
    const viewEl = $(`#view-${viewId}`);
    if (!viewEl) {
      activeSubnavTargets = [];
      return;
    }
    const tabs = [...viewEl.querySelectorAll(".view-subnav .subnav-tab[data-subnav-target]")];
    if (!tabs.length) {
      activeSubnavTargets = [];
      return;
    }
    syncStickyMetrics();
    const initialId =
      preferredTargetId && tabs.some((t) => t.dataset.subnavTarget === preferredTargetId)
        ? preferredTargetId
        : tabs[0].dataset.subnavTarget;
    setSubnavActive(viewEl, initialId);
    if (preferredTargetId) {
      subnavLockUntil = Date.now() + 850;
    }

    const targets = tabs
      .map((t) => document.getElementById(t.dataset.subnavTarget))
      .filter(Boolean);
    activeSubnavTargets = targets;
    if (!targets.length || typeof IntersectionObserver !== "function") return;

    subnavObserver = new IntersectionObserver(
      () => {
        updateSubnavFromScroll();
      },
      {
        rootMargin: "-100px 0px -60% 0px",
        threshold: [0, 0.1],
      }
    );
    targets.forEach((el) => subnavObserver.observe(el));
  }

  $$(".view").forEach((viewEl) => {
    const tablist = viewEl.querySelector(".view-subnav .subnav-tabs");
    if (!tablist) return;
    const tabs = [...tablist.querySelectorAll(".subnav-tab[data-subnav-target]")];
    tabs.forEach((tab, idx) => {
      tab.addEventListener("click", () => {
        const targetId = tab.dataset.subnavTarget;
        const targetEl = targetId ? document.getElementById(targetId) : null;
        if (!targetEl) return;
        setSubnavActive(viewEl, targetId);
        scrollToSection(targetEl, { behavior: "smooth" });
        scrollTabIntoContainer(tablist, tab);
      });
      tab.addEventListener("keydown", (ev) => {
        let nextIdx = null;
        if (ev.key === "ArrowRight") nextIdx = (idx + 1) % tabs.length;
        else if (ev.key === "ArrowLeft") nextIdx = (idx - 1 + tabs.length) % tabs.length;
        else if (ev.key === "Home") nextIdx = 0;
        else if (ev.key === "End") nextIdx = tabs.length - 1;
        if (nextIdx === null) return;
        ev.preventDefault();
        tabs[nextIdx].focus({ preventScroll: true });
        tabs[nextIdx].click();
      });
    });
  });

  // =========================================================================
  // FEATURE B: ENCRYPTED MESSAGE CONTENT ACCESS GUIDE (#sec-bus-decrypt)
  // =========================================================================
  const decryptState = {
    mode: "sealed",
    team: "service-team-a1",
    pathId: "dashboard",
    folder: "new",
    envId: "",
    query: "",
  };
  let decToastTimer = null;

  function renderDecryptEnvelope() {
    const sample = DECRYPT_ENVELOPE_SAMPLES[decryptState.mode] || DECRYPT_ENVELOPE_SAMPLES.sealed;
    const lbl = $("#dec-env-label");
    const meta = $("#dec-env-meta");
    const pre = $("#dec-env-preview");
    const note = $("#dec-env-note");
    if (lbl) lbl.textContent = sample.label;
    if (meta) meta.textContent = sample.meta;
    if (pre) pre.textContent = sample.json;
    if (note) note.textContent = sample.note;
    $$("[data-dec-mode]").forEach((btn) => {
      btn.setAttribute("aria-pressed", String(btn.dataset.decMode === decryptState.mode));
    });
  }

  function renderDecryptCommandBuilder() {
    const res = buildDecryptCommand({
      team: decryptState.team,
      pathId: decryptState.pathId,
      folder: decryptState.folder,
      envId: decryptState.envId,
    });
    const pill = $("#dec-safety-pill");
    if (pill) {
      pill.className = `dec-safety-pill ${res.safetyCls}`;
      pill.textContent = res.safetyText;
    }
    const out = $("#dec-cmd-out");
    if (out) out.textContent = res.cmd;
  }

  function renderDecryptTroubleshooting() {
    const tbody = $("#dec-trouble-body");
    const countEl = $("#dec-trouble-count");
    if (!tbody) return;
    const q = decryptState.query.trim().toLowerCase();
    const matches = DECRYPT_TROUBLESHOOTING_ROWS.filter((row) => {
      if (!q) return true;
      return (
        row.symptom.toLowerCase().includes(q) ||
        row.cause.toLowerCase().includes(q) ||
        row.resolution.toLowerCase().includes(q)
      );
    });
    tbody.replaceChildren();
    if (!matches.length) {
      const tr = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = 3;
      td.textContent = "No troubleshooting entries match the current filter.";
      tr.appendChild(td);
      tbody.appendChild(tr);
    } else {
      matches.forEach((row) => {
        const tr = document.createElement("tr");
        const tdSym = document.createElement("td");
        const strong = document.createElement("strong");
        strong.textContent = row.symptom;
        tdSym.appendChild(strong);
        const tdCause = document.createElement("td");
        tdCause.textContent = row.cause;
        const tdRes = document.createElement("td");
        tdRes.textContent = row.resolution;
        tr.append(tdSym, tdCause, tdRes);
        tbody.appendChild(tr);
      });
    }
    if (countEl) {
      countEl.textContent = `Showing ${matches.length} of ${DECRYPT_TROUBLESHOOTING_ROWS.length} symptoms`;
    }
  }

  function renderDecryptGuide() {
    renderDecryptEnvelope();
    renderDecryptCommandBuilder();
    renderDecryptTroubleshooting();
  }

  $$("[data-dec-mode]").forEach((btn) => {
    btn.addEventListener("click", () => {
      decryptState.mode = btn.dataset.decMode === "decrypted" ? "decrypted" : "sealed";
      renderDecryptEnvelope();
    });
  });
  $("#dec-team")?.addEventListener("change", (ev) => {
    decryptState.team = ev.target.value;
    renderDecryptCommandBuilder();
  });
  $("#dec-path")?.addEventListener("change", (ev) => {
    decryptState.pathId = ev.target.value;
    renderDecryptCommandBuilder();
  });
  $("#dec-folder")?.addEventListener("change", (ev) => {
    decryptState.folder = ev.target.value;
    renderDecryptCommandBuilder();
  });
  $("#dec-env-id")?.addEventListener("input", (ev) => {
    decryptState.envId = ev.target.value;
    renderDecryptCommandBuilder();
  });
  $("#dec-trouble-q")?.addEventListener("input", (ev) => {
    decryptState.query = ev.target.value;
    renderDecryptTroubleshooting();
  });
  $("#dec-copy-btn")?.addEventListener("click", async () => {
    const out = $("#dec-cmd-out");
    const toast = $("#dec-copy-toast");
    const cmdText = out ? out.textContent : "";
    if (!cmdText) return;
    try {
      await navigator.clipboard.writeText(cmdText);
      if (toast) toast.textContent = "Copied to clipboard";
    } catch {
      if (toast) toast.textContent = "Copy ready (clipboard unavailable)";
    }
    if (decToastTimer) clearTimeout(decToastTimer);
    decToastTimer = setTimeout(() => {
      if (toast) toast.textContent = "";
    }, 1800);
  });

  // Boot & Hash Deep-Link Hydration
  initTopology("software");
  renderStartView();
  setWasmMode("guided");
  renderFenceLab();
  renderInteropLab();
  renderCiView();
  redrawBusExplorer();
  redrawHierarchyExplorer();
  redrawOvHierarchyExplorer();
  renderDecryptGuide();
  activateSubnavForView("overview");
  syncGateSummary();
  runGateCheck("read-audit");

  function applyHash() {
    if (location.hash === "#sec-wasm-arch") {
      showView("wasm", false);
      return;
    }
    const h = parseExplorerHash("overview");
    if (h.view === "topology" && h.parts[1] && TOPOLOGIES[h.parts[1]]) {
      initTopology(h.parts[1]);
      showView("topology", false);
      return;
    }
    if (h.view === "wasm" && h.parts[1] && WASM_NODES[h.parts[1]]) {
      wasmState.selectedId = h.parts[1];
      showView("wasm", false);
      return;
    }
    if (h.view === "bus") {
      if (h.parts[1] === "hierarchy") {
        hierState.graphMode = h.parts[2] === "scaling" ? "scaling" : "concept";
        showView("bus", false);
        activateSubnavForView("bus", "sec-bus-hierarchy");
        const sec = $("#sec-bus-hierarchy");
        if (sec) {
          scrollToSection(sec);
          sec.querySelector("h3")?.focus({ preventScroll: true });
        }
        return;
      }
      if (h.parts[1] === "workflows") {
        showView("bus", false);
        activateSubnavForView("bus", "sec-bus-workflows");
        const sec = $("#sec-bus-workflows");
        if (sec) {
          scrollToSection(sec);
          sec.querySelector("h3")?.focus({ preventScroll: true });
        }
        return;
      }
      if (h.parts[1] === "decrypt") {
        showView("bus", false);
        activateSubnavForView("bus", "sec-bus-decrypt");
        const sec = $("#sec-bus-decrypt");
        if (sec) {
          scrollToSection(sec);
          sec.querySelector("h3")?.focus({ preventScroll: true });
        }
        return;
      }
      if (h.parts[1] && BUS_NODES[h.parts[1]]) {
        busState.selectedId = h.parts[1];
      }
      showView("bus", false);
      return;
    }
    showView(h.view, false);
  }
  window.addEventListener("hashchange", applyHash);
  if (location.hash) applyHash();
}
