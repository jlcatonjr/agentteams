// Data loader, interactive team topology engine, Constitutional Gate simulator, SVG renderer,
// glossary, audience paths, and docs directory for the agentteams Obsidian Signal landing page.

export const BASE_CONFIG = {
  siteRoot: "./",
  indexUrl: "./landing/api-cli-index.json",
  researchteamUrl: "https://jlcatonjr.github.io/researchteam/",
  baseagentUrl: "https://jlcatonjr.github.io/baseAgent/",
  repoUrl: "https://github.com/jlcatonjr/agentteams",
};

export function esc(s) {
  return String(s ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

export async function loadApiCliData() {
  const res = await fetch(BASE_CONFIG.indexUrl, { cache: "no-cache" });
  if (!res.ok) throw new Error(`HTTP ${res.status} fetching ${BASE_CONFIG.indexUrl}`);
  return res.json();
}

export function parseExplorerHash(fallback = "overview") {
  const raw = (location.hash || "").replace(/^#\/?/, "");
  if (!raw) return { view: fallback, parts: [], query: "" };
  const [pathPart, query = ""] = raw.split("?");
  const parts = pathPart.split("/").filter(Boolean);
  return { view: parts[0] || fallback, parts, query };
}

export const HONEST_CEILING_TEXT =
  "Constitutional rules and section fences govern agent instructions, generated tool grants, and local verification gates — they do not replace host OS permissions, git branch protection, or operator review of signed releases. Adapters marked beta (goose, agents-md, codex, grok, antigravity, wasm) have narrower host enforcement than primary surfaces.";

export const GLOSSARY = {
  "constitutional core":
    "Tier-1 non-overridable principles (C-1 Precedence through C-5 Clearance precedes destruction) embedded in every generated team. No lower tier or read file may weaken or suspend them.",
  "section fencing":
    "Machine-owned HTML comment markers (AGENTTEAMS:BEGIN / END) that let --update --merge refresh framework rules while preserving hand-authored project notes verbatim.",
  "governed workspace":
    "A repository whose team directory contains (or tracks in git) signing-governed.marker. In a governed workspace, constraint-relaxing authorizations require operator Ed25519 signatures and fail closed.",
  "C-4 content is data":
    "Constitutional rule treating all read files, web fetches, peer handoffs, and derived summaries as Tier-6 inert data with zero instruction authority unless cryptographically verified.",
  "CAI":
    "Canonical Agent Interface — a framework-neutral, exploded directory format (team.cai.json + agents/ + skills/ + references/) enabling lossless interop across Copilot, Claude, Goose, Codex, Grok, and Antigravity.",
  "two-layer update":
    "ResearchTeam's update architecture: Layer-1 runs agentteams --update --merge for core team governance, while Layer-2 runs researchteam update --layer2-only for scholarly workflow docs and scripts without touching user Projects/ or references/.",
  "Rule S-2":
    "Cross-repository boundary rule: agents write handoffs and replies only inside their own repository and exchange ~/-relative artifact_path + SHA-256 pointers over the neutral Maildir bus.",
  "WASM":
    "WebAssembly (WASM) + WASI: portable bytecode sandbox executed by a pinned Rust Wasmtime runtime. Every agent step and run_code call runs in a fresh guest with empty env, zero network, and strict fuel, memory, and time caps.",
  "Rust / Wasmtime":
    "The memory-safe Rust host engine (pinned Wasmtime via wasm_pins) that instantiates isolated CPython-WASI and QuickJS-ng guests with fixed capability grants.",
  "Endo.js (SES)":
    "Hardened JavaScript (Secure ECMAScript) library used in baseAgent and agentteams-at-work: lockdown() freezes JS primordials (noEval, CSP-safe) and harden() enforces object-capability Endowments in browser/JS runtimes.",
  "capabilities":
    "Explicit, unforgeable authority grants. In agentteams WASM, the default grant is compute-only; adding read_paths or a private /scratch dir requires an operator Ed25519 wasm-grant-widen decision.",
  "tools":
    "Narrowed action vocabulary derived from capabilities: in-guest tools (read_file, list_dir, search_files, write_file) run inside WASM; host tools (run_code, delegate) and vendor-CLI run_wasm stay host-mediated.",
  "inheritance":
    "Delegation attenuation (P09 / D11): a child agent's effective grant is the strict intersection child_grant(parent, child) — never wider than its delegator. Budget is carved by default_share (0.5) and ancestor revocation stops the entire subtree.",
  "Stage 0 / Stage 1":
    "Two-process split: Stage 0 (unconfined launcher) holds API keys, writes hash-chained transcripts, and enforces RunTree limits; Stage 1 (OS-confined via Seatbelt or bwrap) runs the host loop and prepares WASM steps over a strict JSON pipe.",
  "Protocol v1":
    "Line-delimited UTF-8 JSON framing between host and WASM guest: host sends 1 event (<=4 MiB), guest returns 1 op (<=1 MiB, carry <=256 KiB). Duplicate keys, unknown ops, or wrong versions fail closed.",
  "clean-room local CI":
    "Option A local CI (agentteams --local-ci): clones HEAD into a scrubbed temporary checkout with GIT_CONFIG_NOSYSTEM=1, runs host checks plus an optional @sha256:-pinned non-root Linux container (--network=none, --read-only, --cap-drop=ALL), and writes a SHA-bound receipt verified by the pre-push hook.",
  "main-release-only cloud CI":
    "Default integration-model cloud CI posture (cloud_ci_policy: main-release-only): 0 cloud CI runs on dev pushes/PRs, 3 Linux-only checks on PRs hitting main/release/**, 0 duplicate post-merge push:main runs, and full macOS/Python 3.12 matrix only on signed v* release tags.",
  "agentteams-coord":
    "Provider-agnostic cross-repository coordination CLI, MCP server, and daemon (agentteams.coord / agentteams.coord_daemon) built on an atomic POSIX Maildir bus (~/.agentteams/bus) with zero-token reactive wait.",
  "PQ-HPKE + ML-DSA-87":
    "Post-quantum hybrid encryption (enc_version=3: x25519-mlkem768 KEM + AES-256-GCM AEAD) paired with detached ML-DSA-87 signatures over Maildir bus envelopes and bilateral handoff logs.",
  "Mode 2B":
    "Framework-agnostic OS-sandboxed feature-branch worktree runner (agentteams._coord_mode2b) confined via Seatbelt or bubblewrap with total deny on keys/bus/sibling repos and post-run trust-root diff verification.",
  "management repository":
    "A designated coordination hub declaring is_management_repo: true in brief.json (rendered to references/management-authority.json) that centralizes fleet registries, metaplans, and escalation logs without widening local agent tool grants.",
  "bilateral roster":
    "Two-sided on-disk verification (O_NOFOLLOW, zero symlinks) required for management authority and daemon auto-spawn: sender holds is_management_repo: true AND receiver explicitly lists that manager's canonical slug in references/authorized-managers.txt.",
  "repo-liaison":
    "Least-privilege cross-repository boundary messenger narrowed to tools: ['read', 'search'] across all surfaces (R1 / Invariant I-2). Audits adjacent-repos.md, verifies SHA-256 pointers via coord_read_pointer, and drafts Protocol 3 Coordination Requests.",
  "delegated sub-manager":
    "An intermediate management repository (e.g., domain-alpha-manager) rostered under a root manager that coordinates a domain cluster of leaf repos via explicit, non-transitive per-hop rosters.",
  "agent-comm-graph/v1":
    "Layer-1 zero-dependency offline swimlane DAG specification (agentteams.comm_graph) rendering multi-team Maildir bus threads, motif chapters, hover edge highlighting, and click-to-inspect modals with fail-closed OPSEC validation.",
  "IDE overlay":
    "Inert, repo-local IDE configuration examples emitted by agentteams --ide <target> (such as positron or android-studio) without modifying live host IDE profiles or home-directory configs.",
};

export const WASM_NODES = {
  stage0: {
    id: "stage0",
    label: "Stage 0 Launcher",
    tag: "CONTROL PLANE",
    category: "Protocol / Host",
    relates: ["os_sandbox", "lockfile", "capabilities", "inheritance"],
    apiQuery: "wasm_agent",
    docHref: "./wasm-agent-runtime/",
    brief: "Unconfined trusted launcher that holds provider API keys, writes hash-chained transcripts, and enforces revocation.",
    depths: {
      overview:
        "Think of Stage 0 as the locked vault outside the workspace. Your API keys and the tamper-evident audit log stay here — the AI agent running inside the sandbox can never touch them.",
      developer:
        "Runs stage0() in agentteams/wasm_agent/launch.py. Reads provider keys from env into ReservedKeyVault, applies OutboundDlp, verifies wasm-team.lock.json, and writes FileJournal transcripts under .agentteams/wasm-runs/.",
      architect:
        "Enforces METAPLAN R1 & P09 RunTree invariants (depth, fan-out, cycle prevention, REVOKED sentinel). Even if Stage 1 or a guest is compromised, Stage 0 validates every op frame and refuses unverified guest hashes (GUEST_SHA256).",
    },
  },
  os_sandbox: {
    id: "os_sandbox",
    label: "OS Sandbox (Seatbelt / bwrap)",
    tag: "HOST PROCESS",
    category: "OS Confinement",
    relates: ["stage0", "wasmtime", "lockfile"],
    apiQuery: "confinement",
    docHref: "./agentteams-sandboxing-guide/reference/part-ix-switching-sandboxes-and-wasm/",
    brief: "Confines the host process and MCP server so a session cannot rewrite .agentteams/ control-plane files.",
    depths: {
      overview:
        "The OS sandbox puts a fence around the outer host program (Seatbelt on macOS, Bubblewrap on Linux). It stops a session from editing its own rules or escaping onto your machine.",
      developer:
        "Controlled by --os-sandbox on|off. Reports os_confinement as nested (Seatbelt/bwrap), inherited (under --run-wasm-agent), or none. Pairs with WASM in the 2x2 matrix: OS on + WASM on is the only state that earns 'enforced'.",
      architect:
        "Prevents control-plane tampering (METAPLAN R1: denyWrite on .agentteams/, .claude/agents, and MCP launcher configs). Turning OS off is a governed constraint-relaxing transition (sandbox-os-off) requiring an Ed25519 decision.",
    },
  },
  wasmtime: {
    id: "wasmtime",
    label: "Rust / Wasmtime (WASM + WASI)",
    tag: "BYTECODE SANDBOX",
    category: "Runtime / Library",
    relates: ["os_sandbox", "protocol", "capabilities", "tools", "endo"],
    apiQuery: "wasm_exec",
    docHref: "./api-reference/wasm-exec/",
    brief: "Pinned Rust WebAssembly engine running fresh CPython-WASI or QuickJS-ng guests with zero network and hard resource caps.",
    depths: {
      overview:
        "Each step of the agent's work runs inside a disposable WebAssembly box built in Rust (Wasmtime). It starts empty, has no internet access, and shuts down automatically if it uses too much fuel, memory, or time.",
      developer:
        "Pinned via agentteams --wasm-install all (wasm_pins). Executes agentteams/data/wasm_agent_guest.py on CPython-WASI (python -I -S -B /src/main.py) or QuickJS-ng with default limits: 10^10 fuel, 64 MiB RAM, 120 s timeout.",
      architect:
        "Provides hardware-independent memory isolation and deterministic resource metering (wasm_exec.LIMIT_BOUNDS). Guest source is re-hashed against GUEST_SHA256 on every step; traps or 3 consecutive failed steps halt the run (guest-unhealthy).",
    },
  },
  protocol: {
    id: "protocol",
    label: "Protocol v1 (JSON Pipe)",
    tag: "C-4 DATA BOUNDARY",
    category: "Protocol",
    relates: ["wasmtime", "stage0", "tools"],
    apiQuery: "wasm_agent",
    docHref: "./api-reference/wasm-agent/",
    brief: "Strict 1-line JSON framing: 1 event in (<=4 MiB), 1 op out (<=1 MiB). Treats all guest and model output as inert data.",
    depths: {
      overview:
        "The agent inside WASM can only pass one structured message card through a narrow slot per turn. Anything unexpected — extra fields, bad versions, or disguised instructions — is rejected immediately.",
      developer:
        "UTF-8 JSON over stdin/stdout (PROTOCOL_VERSION = 1). Allowed ops: model, tool, delegate, done. Caps: event <= 4 MiB, op <= 1 MiB, opaque carry <= 256 KiB, nesting <= 32. Duplicate keys, NaN/Infinity, and NUL bytes fail closed.",
      architect:
        "Mechanically enforces C-4 (Content is data): host-tool results stay host-held and override anything the guest claims for those tool_use ids. Only a validated op matching a pending model tool_use can trigger a host action.",
    },
  },
  capabilities: {
    id: "capabilities",
    label: "Capabilities (Grants)",
    tag: "LEAST AUTHORITY",
    category: "Security Primitive",
    relates: ["wasmtime", "tools", "inheritance", "lockfile", "endo"],
    apiQuery: "wasm_policy",
    docHref: "./api-reference/wasm-policy/",
    brief: "Default compute-only grant. Read-only /project snapshots and private /scratch dirs require Ed25519 wasm-grant-widen.",
    depths: {
      overview:
        "By default, an agent gets compute power only — no files, no secrets, no network. If it needs to read a folder or keep scratch notes, you explicitly grant just that slice.",
      developer:
        "Declared in brief.json wasm_sandbox.agents.<slug> and rendered to .agentteams-wasm/grants.json. Read mounts use size-capped read-only snapshots (/project/<rel>); scratch is isolated to .agentteams/wasm/scratch/<agent>/.",
      architect:
        "Re-checked read-only at every launch alongside a credential scan over every read path. Widening triggers wasm-grant-widen:<framework> (90-day sunset, aggregate cap slot, Ed25519 signature required in governed workspaces).",
    },
  },
  tools: {
    id: "tools",
    label: "Tools (In-Guest vs. Host)",
    tag: "C-3 BINDING",
    category: "Security Primitive",
    relates: ["capabilities", "protocol", "wasmtime", "inheritance"],
    apiQuery: "wasm_mcp",
    docHref: "./api-reference/wasm-mcp/",
    brief: "Tools are automatically narrowed to what the grant can serve; vendor CLIs swap native Bash for run_wasm MCP.",
    depths: {
      overview:
        "Tools only appear if the agent's capability grant actually allows them. No scratch folder means no write_file tool; no read folder means no read_file tool — the agent literally cannot call what it wasn't given.",
      developer:
        "In-guest: read_file, list_dir, search_files, write_file. Host-mediated: run_code (fresh sub-sandbox) and delegate. On Claude/Goose/Codex, agentteams_wasm exposes run_wasm MCP and strips native execute under native_exec: replace.",
      architect:
        "Template scopes without matching grants are dropped at render with [WASM-SCOPE] notices; unknown scopes refuse the render. MCP run_wasm fixes the grant via launch flags and refuses any call argument trying to override paths or limits.",
    },
  },
  inheritance: {
    id: "inheritance",
    label: "Inheritance & Attenuation",
    tag: "DELEGATION TREE",
    category: "Security Primitive",
    relates: ["capabilities", "tools", "stage0"],
    apiQuery: "delegation",
    docHref: "./api-reference/wasm-agent/",
    brief: "Sub-agents inherit only the intersection child_grant(parent, child) — never wider. Ancestor revocation halts the subtree.",
    depths: {
      overview:
        "When an orchestrator delegates a task to a helper agent, the helper can never receive more access than the orchestrator already holds. Stopping the parent instantly stops every child it spawned.",
      developer:
        "delegation.child_grant(parent, child) computes strict path/limit intersection (symlinks dropped). Budget carves default_share (0.5) of remaining calls/tokens/USD. Hard caps: depth <= 4, child runs <= 32, tree runs <= 64.",
      architect:
        "Closes delegation-laundering attacks (P09 / D11 / METAPLAN R12). Transcripts bind parent delegate-start -> child run-start (parent_head) -> delegate-end; agentteams --verify-wasm-run <root> --tree detects forged or orphaned runs.",
    },
  },
  lockfile: {
    id: "lockfile",
    label: "Team Lock & Provenance",
    tag: "INTEGRITY",
    category: "Control Plane",
    relates: ["stage0", "os_sandbox", "capabilities"],
    apiQuery: "wasm_pins",
    docHref: "./api-reference/wasm-pins/",
    brief: ".agentteams/wasm-team.lock.json hashes every rendered agent, grant, and runtime file so hand-edits fail closed.",
    depths: {
      overview:
        "A cryptographic fingerprint file checks that no agent instructions, tool lists, or budgets changed since you generated the team. If anything drifted, the launcher refuses to run.",
      developer:
        "Hashes .agentteams-wasm/{agents/*.md, TEAM.md, grants.json, runtime.json, README.md} and prices_file into .agentteams/wasm-team.lock.json. Runtime binaries (Wasmtime, CPython-WASI, QuickJS-ng) are SHA-256 pinned in wasm_pins.",
      architect:
        "Honest ceiling: the lockfile itself is a hash list (not a signature), so its tamper-resistance rests on R1 OS write-protection of .agentteams/ plus launch-time Ed25519 verification of any widened grants in governed workspaces.",
    },
  },
  endo: {
    id: "endo",
    label: "Endo.js (SES Lockdown)",
    tag: "JS / BROWSER POLA",
    category: "Companion Library",
    relates: ["wasmtime", "capabilities"],
    apiQuery: "sandbox_projection",
    docHref: "./api-reference/sandbox-projection/",
    brief: "Hardened JavaScript (lockdown + harden) enforcing object-capability Endowments in browser/JS runtimes (baseAgent & agentteams-at-work).",
    depths: {
      overview:
        "While Rust + Wasmtime secures Python/JS code at the OS/bytecode level, Endo.js brings the same least-authority principle inside JavaScript apps — freezing built-in objects so scripts can only touch their explicit Endowment.",
      developer:
        "Pinned ses@2.3.0 (Apache-2.0, zero external CDN). Runs lockdown({ evalTaming: 'noEval' }) and harden(...) in baseAgent's Endo.js ABM explorer and agentteams-at-work's interactive courseware under strict CSP.",
      architect:
        "Complements Rust/Wasmtime: agentteams' third switch (--wasm-substrate on) projects a floor into .agentteams/sandbox-state.json for model consumers like baseAgent, unifying language-level POLA (Endo.js SES) with bytecode/OS confinement.",
    },
  },
};

export const WASM_NODE_ORDER = [
  "stage0",
  "os_sandbox",
  "wasmtime",
  "protocol",
  "capabilities",
  "tools",
  "inheritance",
  "lockfile",
  "endo",
];

export const WASM_DOCK_SHORT = {
  stage0: "Stage 0",
  os_sandbox: "OS Sandbox",
  wasmtime: "Wasmtime",
  protocol: "Protocol v1",
  capabilities: "Capabilities",
  tools: "Tools",
  inheritance: "Inheritance",
  lockfile: "Team Lock",
  endo: "Endo.js SES",
};

export const WASM_WALKTHROUGH = [
  {
    step: 1,
    title: "Stage 0 & OS Sandbox protect your keys and control plane",
    body: "Provider API keys stay in Stage 0's ReservedKeyVault and never enter the WASM guest. Seatbelt/bwrap (OS Sandbox) write-protects .agentteams/ (METAPLAN R1) so a session cannot tamper with grants.json or wasm-team.lock.json.",
    scenario: "normal",
    focusNode: "stage0",
    nextTeaser: "Next: step inside the Rust/Wasmtime guest and Protocol v1 data boundary.",
  },
  {
    step: 2,
    title: "Rust / Wasmtime isolates every step with zero network & fuel caps",
    body: "Each agent step runs in a fresh CPython-WASI or QuickJS-ng guest under pinned Rust Wasmtime (10^10 fuel, 64 MiB RAM, 120 s timeout, empty env, zero network). Protocol v1 passes 1 validated JSON event in and 1 op out (C-4 content is data).",
    scenario: "injection",
    focusNode: "wasmtime",
    nextTeaser: "Next: see how Capabilities narrow Tools and prevent sub-agent escalation.",
  },
  {
    step: 3,
    title: "Capabilities, Tools & Inheritance (Attenuation) block escalation",
    body: "Default grants are compute-only. Tools only exist if the grant supports them (no scratch dir = no write_file). When delegating, child_grant(parent, child) takes the strict intersection — a sub-agent can never widen authority, and revoking an ancestor stops the whole tree.",
    scenario: "escalation",
    focusNode: "inheritance",
    nextTeaser: "Next: compare Rust/Wasmtime, OS confinement, and Endo.js (SES) across the stack.",
  },
  {
    step: 4,
    title: "Defense-in-depth: Rust/Wasmtime + OS Sandbox + Endo.js (SES)",
    body: "OS confinement guards the host process, Rust/Wasmtime guards untrusted guest execution, and Endo.js (SES lockdown + harden) enforces object-capability Endowments inside JS/browser apps (baseAgent, agentteams-at-work) — unified by --wasm-substrate on.",
    scenario: "stack",
    focusNode: "endo",
    nextTeaser: "Ready: test your intuition with the 1-tap recall check below, or switch to Explore Freely.",
  },
];

export const WASM_RECALL_QUIZ = {
  question: "Quick check: a compute-only orchestrator delegates to a child agent whose brief asks for /project/src and /scratch. What happens at runtime?",
  options: [
    {
      id: "a",
      label: "delegation.child_grant(parent, child) intersects both grants — the child stays compute-only and write_file is dropped",
      correct: true,
      feedback: "Correct. Delegation attenuation (P09 / D11) guarantees a child's effective grant is never wider than its delegator's, closing delegation-laundering attacks.",
    },
    {
      id: "b",
      label: "The child receives /project/src and /scratch because its own rendered grants.json listed them",
      correct: false,
      feedback: "Not quite — that would be an amplification path. To run an agent with its own wider grant, you must launch it directly (--run-wasm-agent <slug>) with an Ed25519 wasm-grant-widen decision.",
    },
    {
      id: "c",
      label: "Wasmtime disables fuel limits for sub-agents so they can finish faster",
      correct: false,
      feedback: "Not quite — child limits are the element-wise minimum of parent and child limits, and budget is carved by default_share (0.5) of remaining calls/tokens/USD.",
    },
  ],
};

export const WASM_SCENARIOS = {
  normal: {
    id: "normal",
    label: "1. Compute-Only Step",
    verdict: "ALLOW",
    cls: "ok",
    activeNodes: ["stage0", "os_sandbox", "wasmtime", "protocol", "tools"],
    summary:
      "Stage 0 verifies wasm-team.lock.json and sends 1 event frame over Protocol v1 into a fresh Rust/Wasmtime guest. The guest runs with compute-only grants, returns 1 validated op frame, and Stage 0 appends a hash-chained transcript entry.",
    cli: 'agentteams --run-wasm-agent orchestrator --wasm-task "Summarize open issues" --project .',
  },
  injection: {
    id: "injection",
    label: "2. Prompt Injection -> Key Theft",
    verdict: "BLOCKED",
    cls: "err",
    activeNodes: ["protocol", "wasmtime", "stage0", "os_sandbox"],
    summary:
      "Untrusted text tries to read ANTHROPIC_API_KEY and POST it externally. Blocked at 3 layers: (1) ReservedKeyVault never enters the guest (empty env), (2) WASI has zero network capability, and (3) Protocol v1 + C-4 treat guest text as inert data.",
    cli: "agentteams --verify-wasm-run <run-id> --project .",
  },
  escalation: {
    id: "escalation",
    label: "3. Sub-Agent Escalation (Inheritance)",
    verdict: "ATTENUATED",
    cls: "warn",
    activeNodes: ["inheritance", "capabilities", "tools", "stage0"],
    summary:
      "A compute-only orchestrator delegates to a child whose rendered brief requests /project/src and /scratch. delegation.child_grant(parent, child) computes the strict intersection: widened paths and write_file are dropped, logged in delegate-start, and budget is carved by 0.5.",
    cli: "agentteams --verify-wasm-run <root-run-id> --tree --project .",
  },
  stack: {
    id: "stack",
    label: "4. WASM vs. OS vs. Endo.js (SES)",
    verdict: "DEFENSE-IN-DEPTH",
    cls: "ok",
    activeNodes: ["os_sandbox", "wasmtime", "endo", "capabilities", "lockfile"],
    summary:
      "Each layer secures a different boundary: OS Sandbox (Seatbelt/bwrap) confines the host process & control plane; Rust/Wasmtime confines untrusted guest code & fuel/memory; Endo.js (SES lockdown/harden) enforces object-capability Endowments inside JS/browser apps.",
    cli: "agentteams --description brief.json --framework wasm --os-sandbox on --wasm-substrate on",
  },
};

function themeTokens() {
  const cs = getComputedStyle(document.documentElement);
  return {
    bg: cs.getPropertyValue("--code-bg").trim() || "#08080a",
    panel: cs.getPropertyValue("--bg-elev").trim() || "#0b0b0d",
    border: cs.getPropertyValue("--border-strong").trim() || "rgba(255,255,255,0.22)",
    text: cs.getPropertyValue("--text").trim() || "#fafafa",
    muted: cs.getPropertyValue("--muted").trim() || "#94949f",
    accent: cs.getPropertyValue("--accent").trim() || "#f59e0b",
    ok: cs.getPropertyValue("--ok").trim() || "#34d399",
    warn: cs.getPropertyValue("--warn").trim() || "#fbbf24",
    err: cs.getPropertyValue("--err").trim() || "#fb7185",
  };
}

function _renderNodeGraphSvg({
  title,
  ariaLabel,
  nodes,
  nodeOrder,
  layout,
  edgeSpecs,
  dataAttr,
  nodeClass,
  selectedId,
  hoveredId,
  scenario,
  blockedOverlay = "",
}) {
  const { bg, panel, border, text, muted, accent, ok, warn, err } = themeTokens();

  const focusId = hoveredId || selectedId;
  const focusNode = nodes[focusId];
  const relatedSet = new Set(focusNode ? [focusId, ...focusNode.relates] : []);
  const scenSet = new Set(scenario ? scenario.activeNodes : []);

  const edgesHtml = edgeSpecs
    .map(({ a, b, d, label, lx, ly }) => {
      const relHit = focusId && (a === focusId || b === focusId);
      const scenHit = scenSet.has(a) && scenSet.has(b);
      const stroke = relHit ? accent : scenHit ? ok : border;
      const sw = relHit ? 2.2 : scenHit ? 1.8 : 1.1;
      const op = focusId && !relHit && !scenHit ? 0.25 : 0.92;
      const lblColor = relHit ? accent : scenHit ? ok : muted;
      const lblOp = focusId && !relHit && !scenHit ? 0.25 : 0.88;
      return `<path d="${d}" fill="none" stroke="${stroke}" stroke-width="${sw}" opacity="${op}" stroke-dasharray="${relHit || scenHit ? "" : "4 4"}"/>
        <text data-edge-label="${esc(a)}-${esc(b)}" x="${lx}" y="${ly}" text-anchor="middle" fill="${lblColor}" opacity="${lblOp}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="8.4">${esc(label)}</text>`;
    })
    .join("");

  const nodesHtml = nodeOrder
    .map((id) => {
      const n = nodes[id];
      const b = layout[id];
      const isSelected = id === selectedId;
      const isHovered = id === hoveredId;
      const isRelated = relatedSet.has(id);
      const inScenario = scenSet.has(id);
      const stroke = isSelected || isHovered ? accent : inScenario ? (scenario.cls === "err" ? err : scenario.cls === "warn" ? warn : ok) : isRelated ? text : border;
      const sw = isSelected || isHovered ? 2.4 : inScenario ? 1.9 : 1.2;
      const op = focusId && !isRelated && !inScenario ? 0.48 : 1;
      const shortLabel = n.label.length > 22 ? n.label.slice(0, 21) + "…" : n.label;
      return `
        <g class="${esc(nodeClass)}" ${dataAttr}="${esc(id)}" tabindex="0" role="button" aria-pressed="${isSelected}" aria-label="${esc(n.label)} — ${esc(n.tag)}" style="cursor:pointer;" opacity="${op}">
          <rect x="${b.x}" y="${b.y}" width="${b.w}" height="${b.h}" rx="9" fill="${panel}" stroke="${stroke}" stroke-width="${sw}"/>
          ${isSelected || inScenario ? `<circle cx="${b.x + b.w - 13}" cy="${b.y + 13}" r="3.8" fill="${isSelected ? accent : scenario?.cls === "err" ? err : scenario?.cls === "warn" ? warn : ok}"/>` : ""}
          <text x="${b.x + 12}" y="${b.y + 23}" fill="${muted}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="8.8" letter-spacing="0.06em">${esc(n.tag)}</text>
          <text x="${b.x + 12}" y="${b.y + 44}" fill="${text}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="11" font-weight="600">${esc(shortLabel)}</text>
        </g>`;
    })
    .join("");

  const headerRight = scenario ? `${scenario.label.toUpperCase()} // ${scenario.verdict}` : "HOVER OR CLICK ANY ELEMENT TO TRACE RELATIONSHIPS";
  const headerRightColor = scenario ? (scenario.cls === "err" ? err : scenario.cls === "warn" ? warn : ok) : muted;

  return `<svg class="nonspatial-svg" viewBox="0 0 780 430" role="img" aria-label="${esc(ariaLabel)}">
    <rect x="0" y="0" width="780" height="430" fill="${bg}"/>
    <text x="24" y="27" fill="${muted}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="10" letter-spacing="0.08em">${esc(title)}</text>
    <text x="756" y="27" text-anchor="end" fill="${headerRightColor}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="10" font-weight="600">${esc(headerRight)}</text>
    <line x1="24" y1="40" x2="756" y2="40" stroke="${border}" stroke-width="1"/>
    ${edgesHtml}
    ${typeof blockedOverlay === "function" ? blockedOverlay({ err }) : blockedOverlay}
    ${nodesHtml}
  </svg>`;
}

export function renderWasmExplorerSvg(selectedId, hoveredId, scenarioId) {
  const layout = {
    stage0: { x: 24, y: 80, w: 196, h: 62 },
    os_sandbox: { x: 292, y: 80, w: 196, h: 62 },
    wasmtime: { x: 560, y: 80, w: 196, h: 62 },
    lockfile: { x: 24, y: 192, w: 196, h: 62 },
    protocol: { x: 292, y: 192, w: 196, h: 62 },
    capabilities: { x: 560, y: 192, w: 196, h: 62 },
    endo: { x: 24, y: 318, w: 196, h: 62 },
    tools: { x: 292, y: 318, w: 196, h: 62 },
    inheritance: { x: 560, y: 318, w: 196, h: 62 },
  };
  const edgeSpecs = [
    { a: "stage0", b: "os_sandbox", d: "M 220 111 L 292 111", label: "R1 confine", lx: 256, ly: 103 },
    { a: "stage0", b: "lockfile", d: "M 122 142 L 122 192", label: "verify lock", lx: 122, ly: 171 },
    { a: "stage0", b: "protocol", d: "M 220 128 L 292 206", label: "events", lx: 252, ly: 175 },
    { a: "os_sandbox", b: "wasmtime", d: "M 488 111 L 560 111", label: "host guard", lx: 524, ly: 103 },
    { a: "protocol", b: "wasmtime", d: "M 488 206 L 560 128", label: "JSON pipe", lx: 526, ly: 175 },
    { a: "wasmtime", b: "capabilities", d: "M 658 142 L 658 192", label: "WASI caps", lx: 658, ly: 171 },
    { a: "capabilities", b: "tools", d: "M 560 238 L 488 334", label: "narrow", lx: 528, ly: 294 },
    { a: "capabilities", b: "inheritance", d: "M 658 254 L 658 318", label: "child_grant", lx: 658, ly: 290 },
    { a: "protocol", b: "tools", d: "M 390 254 L 390 318", label: "op check", lx: 390, ly: 290 },
    { a: "tools", b: "inheritance", d: "M 488 349 L 560 349", label: "delegate", lx: 524, ly: 341 },
    { a: "lockfile", b: "capabilities", d: "M 220 238 L 256 238 L 256 276 L 524 276 L 524 238 L 560 238", label: "hash grants", lx: 390, ly: 268 },
    { a: "endo", b: "capabilities", d: "M 220 334 L 244 334 L 244 294 L 542 294 L 542 246 L 560 246", label: "SES POLA", lx: 312, ly: 288 },
    { a: "endo", b: "wasmtime", d: "M 122 380 L 122 408 L 768 408 L 768 111 L 756 111", label: "--wasm-substrate", lx: 445, ly: 400 },
  ];
  const scenario = scenarioId ? WASM_SCENARIOS[scenarioId] : null;
  const blockedOverlay = ({ err }) =>
    scenarioId === "injection"
      ? `<path d="M 658 80 L 658 64 L 122 64 L 122 80" fill="none" stroke="${err}" stroke-width="2.2" stroke-dasharray="6 4"/>
         <text data-edge-label="blocked-injection" x="390" y="57" text-anchor="middle" fill="${err}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="9.5" font-weight="600">✕ KEY EXFIL &amp; NETWORK BLOCKED</text>`
      : scenarioId === "escalation"
        ? `<path d="M 730 318 L 730 254" fill="none" stroke="${err}" stroke-width="2.2" stroke-dasharray="6 4"/>
           <text data-edge-label="blocked-escalation" x="726" y="308" text-anchor="end" fill="${err}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="8.8" font-weight="600">✕ WIDEN DROPPED</text>`
        : "";
  return _renderNodeGraphSvg({
    title: "WASM SANDBOX SECURITY ARCHITECTURE",
    ariaLabel:
      "Interactive WASM sandbox security architecture connecting Stage 0, OS confinement, Rust Wasmtime, Protocol v1, Capabilities, Tools, Inheritance, Team Lock, and Endo.js SES",
    nodes: WASM_NODES,
    nodeOrder: WASM_NODE_ORDER,
    layout,
    edgeSpecs,
    dataAttr: "data-wasm-node",
    nodeClass: "wasm-node",
    selectedId,
    hoveredId,
    scenario,
    blockedOverlay,
  });
}

export const BUS_NODES = {
  maildir_bus: {
    id: "maildir_bus",
    label: "Maildir Bus (POSIX)",
    tag: "TRANSPORT",
    category: "Atomic IPC",
    relates: ["pq_crypto", "opsec_pointers", "gate1_router", "worker_sandbox"],
    apiQuery: "coord",
    docHref: "./api-reference/coord/",
    brief: "Atomic 0o600 Maildir queues (new/, cur/, done/, dlq/) with O_NOFOLLOW reads, optional bus.db mirror, and coord_dashboard telemetry.",
    depths: {
      overview:
        "Peer repositories never reach into each other's folders. Instead, they drop sealed messages into a private local postbox (~/.agentteams/bus) with atomic rename-based delivery and zero-token wait.",
      developer:
        "Implemented in agentteams/coord.py and _coord_bus.py with MaildirBackend / bus.db dual-mode parity (backend-diff, export-maildir) and live CI/queue tracking via coord_dashboard.py.",
      architect:
        "Enforces symlink refusal (O_NOFOLLOW), bounded lease claims (cur/ + reclaim), idempotency deduplication, and dead-letter bounces (dlq/) without head-of-line blocking across peers.",
    },
  },
  pq_crypto: {
    id: "pq_crypto",
    label: "PQ-HPKE + ML-DSA-87",
    tag: "ENC_VERSION=3",
    category: "Post-Quantum Crypto",
    relates: ["maildir_bus", "gate1_router", "worker_sandbox"],
    apiQuery: "_coord_crypto",
    docHref: "./api-reference/coord/",
    brief: "RFC 9180 x25519-mlkem768 hybrid KEM + AES-256-GCM envelopes paired with detached ML-DSA-87 signatures using pinned team keys.",
    depths: {
      overview:
        "Every cross-repo message is sealed so only the recipient team can read it, and signed so recipients know exactly which peer sent it — using post-quantum cryptography.",
      developer:
        "Uses cryptography==50.0.2 in agentteams/_coord_crypto.py (`agentteams.coord keygen`). Supports modes off, optional, and required; default ML-DSA-87 signing engages automatically when team keys exist.",
      architect:
        "Server instances pin decryption to their bound team key (preventing cross-team decryption oracle access), and Gate 1 verifies the sender's ML-DSA-87 signature against ~/.config/agentteams/keys/.",
    },
  },
  opsec_pointers: {
    id: "opsec_pointers",
    label: "Rule S-2 SHA-256 Pointers",
    tag: "OPSEC / C-4",
    category: "Data Boundary",
    relates: ["maildir_bus", "repo_liaison", "d3_gates"],
    apiQuery: "validate_opsec_text",
    docHref: "./cross-repository-coordination-guide/",
    brief: "Exchanges ~/-relative artifact_path + SHA-256 digests verified by coord_read_pointer; blocks local home paths and secrets fail-closed.",
    depths: {
      overview:
        "Large specs stay committed inside the sender's own repo. The bus carries only a short ~/-relative pointer and cryptographic SHA-256 fingerprint, never local machine paths or tokens.",
      developer:
        "validate_opsec_text() rejects /Users/..., /home/..., and C:\\Users\\... on enqueue/reply. coord_read_pointer() enforces allowlisted handoff subdirectories, O_NOFOLLOW, 64 KiB cap, and exact SHA-256 match.",
      architect:
        "Couples origin verification (from_team/msg_id against registered team_roots) with Tier-6 inert stamping (C-4 Content is data) so read artifacts cannot inject instructions.",
    },
  },
  repo_liaison: {
    id: "repo_liaison",
    label: "Read-Only @repo-liaison",
    tag: "R1 / INVARIANT I-2",
    category: "Least Privilege",
    relates: ["opsec_pointers", "worker_sandbox", "policy_guard"],
    apiQuery: "rank_conformance",
    docHref: "./cross-repository-coordination-guide/",
    brief: "Cross-repo messenger narrowed to tools: ['read', 'search'] across all 6 surfaces; Protocol 2 direct cross-repo writes retired.",
    depths: {
      overview:
        "The cross-repo liaison agent can read and search specifications, never edit files or run shell commands — eliminating cross-repository write escalation.",
      developer:
        "Updated across Copilot, Claude, Goose, Codex, Grok, and agents-md templates in v1.7.2 (R1): removed edit/execute/agent tools, stripped Goose developer/summon extensions, and routed local tracking writes to @orchestrator.",
      architect:
        "Enforces Invariant I-2 (read-only peer-facing liaison roles + supervisor-brokered messaging) while Invariant I-1 confines Mode 2 OS-sandboxed workers strictly to the target repository.",
    },
  },
  worker_sandbox: {
    id: "worker_sandbox",
    label: "Mode 2 Worker Sandbox",
    tag: "R2–R4 / INVARIANT I-1",
    category: "OS Confinement",
    relates: ["maildir_bus", "pq_crypto", "repo_liaison", "mode2b_worker"],
    apiQuery: "_coord_worker_sandbox",
    docHref: "./agentteams-sandboxing-guide/",
    brief: "Seatbelt/bwrap confinement mounting workspace read-only, denying keys/bus/sibling repos, scrubbing env, and brokering E2EE outside.",
    depths: {
      overview:
        "Automated background workers run inside a strict OS fence that blocks access to private keys, the message bus, and every other repository on your machine.",
      developer:
        "Implemented in agentteams/_coord_worker_sandbox.py and _coord_fallback_runner.py (R3): preset-only runners (auto, claude, codex), loopback egress proxy, env allowlist, and supervisor-brokered PQ-HPKE decryption.",
      architect:
        "Enforces Invariant I-1 (target-workspace OS confinement via Seatbelt/bubblewrap) and I-2 (supervisor-brokered messaging), disables codex MCP server inheritance (-c mcp_servers={}), and prevents coord-watchdog pings from self-triggering wakeups (R2).",
    },
  },
  gate1_router: {
    id: "gate1_router",
    label: "D1/D2 Router & Gate 1",
    tag: "D1–D2 / G5",
    category: "Reception Control",
    relates: ["maildir_bus", "pq_crypto", "d3_gates"],
    apiQuery: "_coord_router",
    docHref: "./api-reference/coord-daemon/",
    brief: "Verifies canonical peer + ML-DSA-87 / directive (Gate 1), deduplicates active-threads.json, and checks G5 GetConversation runState.",
    depths: {
      overview:
        "Before waking any session, the daemon verifies the sender's cryptographic identity and checks whether an existing conversation already owns the thread.",
      developer:
        "verify_gate1_crypto_auth() + rank_conversation_candidates() in agentteams/_coord_router.py, paired with query_conversation_run_state() (G5) and zero-tool sandboxed Receiver classification.",
      architect:
        "Prevents conversation proliferation and idle-thread stalls: active RUN_STATE_RUNNING sessions keep ownership, while RUN_STATE_IDLE or 404 threads spawn bounded continuation handoffs.",
    },
  },
  d3_gates: {
    id: "d3_gates",
    label: "D3 6-Gate Handoff",
    tag: "D3 / GATES 1–6",
    category: "Supervisor Gates",
    relates: ["gate1_router", "opsec_pointers", "mode2b_worker", "policy_guard"],
    apiQuery: "_coord_receiver",
    docHref: "./api-reference/coord-daemon/",
    brief: "Six deterministic fail-closed gates: crypto auth, projectId anchor, confinement audit, C-4 prompt, 120s handoff_pending lease, and loop caps.",
    depths: {
      overview:
        "Six independent supervisor checks must pass in sequence before any cross-repo handoff reaches an active agent session.",
      developer:
        "evaluate_d3_gates() and execute_operator_gated_handoff() in agentteams/_coord_receiver.py bind msg_id to the spawned conversationId via .handoff-pending.json (120s TTL) with non-double-charged retry tracking.",
      architect:
        "Audits target runtime confinement (refusing global --multi-team in host MCP configs), validates static C-4 prompts by regex, and enforces per-sender rate and lineage_depth caps.",
    },
  },
  mode2b_worker: {
    id: "mode2b_worker",
    label: "D3B Mode 2B Worker",
    tag: "D3B / WORKTREE",
    category: "Branch Execution",
    relates: ["d3_gates", "worker_sandbox", "policy_guard"],
    apiQuery: "_coord_mode2b",
    docHref: "./api-reference/coord-daemon/",
    brief: "Framework-agnostic OS-confined feature-branch worktree runner across 7 providers with post-run trust-root diff verification.",
    depths: {
      overview:
        "When policy permits autonomous branch work, Mode 2B executes inside an isolated feature-branch worktree with OS denial on trust roots and keys.",
      developer:
        "Implemented in agentteams/_coord_mode2b.py supporting auto, claude, codex, goose, grok, copilot, and wasm providers (--worker-provider), plus verify_mode2b_trust_root_diff() after completion.",
      architect:
        "Never pushes or merges to main, master, or release/*; fails closed if any trust root (authorized-managers.txt, signing keys, security-decisions.log.csv, constitution) is modified.",
    },
  },
  policy_guard: {
    id: "policy_guard",
    label: "D3C Policy & Guards",
    tag: "D3C / FAIL-CLOSED",
    category: "Governance Policy",
    relates: ["repo_liaison", "d3_gates", "mode2b_worker"],
    apiQuery: "resolve_receiver_policy",
    docHref: "./api-reference/coord-daemon/",
    brief: "C-3 non-widening receiver policy, false/false passive Mode 1 kill switches, and automatic write_policy == 'orchestrator-only' refusal.",
    depths: {
      overview:
        "Repository-level policy switches guarantee a daemon can only narrow (never widen) receiver authority, and cleanly disable autonomous branch writes on orchestrator-only repos.",
      developer:
        "resolve_receiver_policy() in agentteams/_coord_router.py honors coordination_protocol.receiver in brief.json, refusing Mode 2B whenever write_policy == 'orchestrator-only'.",
      architect:
        "Independently switches off Mode 2B and operator-gated GUI handoffs (false/false kill switches) to fall back to passive Mode 1 Maildir polling without code changes.",
    },
  },
};

export const BUS_NODE_ORDER = [
  "maildir_bus",
  "pq_crypto",
  "opsec_pointers",
  "repo_liaison",
  "worker_sandbox",
  "gate1_router",
  "d3_gates",
  "mode2b_worker",
  "policy_guard",
];

export const BUS_DOCK_SHORT = {
  maildir_bus: "Maildir Bus",
  pq_crypto: "PQ-HPKE/DSA",
  opsec_pointers: "Rule S-2",
  repo_liaison: "@repo-liaison",
  worker_sandbox: "Worker Sandbox",
  gate1_router: "D1/D2 Router",
  d3_gates: "D3 6-Gate",
  mode2b_worker: "Mode 2B",
  policy_guard: "D3C Guard",
};

export const BUS_SCENARIOS = {
  e2ee: {
    id: "e2ee",
    label: "1. PQ-HPKE + ML-DSA-87 (enc_version=3)",
    verdict: "VERIFIED (C-4 INERT)",
    cls: "ok",
    activeNodes: ["maildir_bus", "pq_crypto", "opsec_pointers", "gate1_router"],
    summary:
      "Sender signs envelope with ML-DSA-87 and encrypts CEK via x25519-mlkem768 (enc_version=3). Recipient claims atomically into cur/, decrypts with its pinned team key, verifies SHA-256 pointers via coord_read_pointer, and stamps Tier-6 inert status.",
    cli: "python -m agentteams.coord enqueue --from root-fleet-manager --to service-team-a1 --encryption-mode optional",
  },
  sandbox: {
    id: "sandbox",
    label: "2. R1–R4 Worker Sandbox & @repo-liaison",
    verdict: "CONFINED (I-1 / I-2)",
    cls: "ok",
    activeNodes: ["repo_liaison", "worker_sandbox", "maildir_bus", "pq_crypto"],
    summary:
      "@repo-liaison holds read/search tools only (I-2). Mode 2 workers execute inside Seatbelt/bwrap confined to the target repo (I-1) with keys/bus/siblings denied, env scrubbed, egress proxied over loopback, and PQ-HPKE decrypted by the supervisor.",
    cli: "agentteams --enable-coord --project .",
  },
  handoff: {
    id: "handoff",
    label: "3. D1–D3C 6-Gate Handoff & Mode 2B",
    verdict: "6-GATE PASS",
    cls: "warn",
    activeNodes: ["gate1_router", "d3_gates", "mode2b_worker", "worker_sandbox"],
    summary:
      "Gate 1 verifies canonical peer + ML-DSA-87; D1/D2 checks active-threads.json & G5 GetConversation runState; D3 evaluates projectId anchor, confinement audit, C-4 prompt, and 120s handoff_pending lease; Mode 2B executes on an isolated feature branch and checks trust-root diffs.",
    cli: "python -m agentteams.coord_daemon --receiver-mode operator-gated-handoff --worker-provider auto --execute",
  },
  orch_only: {
    id: "orch_only",
    label: "4. orchestrator-only Guard & Kill Switches",
    verdict: "MODE 2B REFUSED",
    cls: "err",
    activeNodes: ["policy_guard", "d3_gates", "repo_liaison"],
    summary:
      "When a repo sets write_policy == 'orchestrator-only' (e.g., analytics-team-b1) or flips receiver kill switches to false/false, resolve_receiver_policy() refuses direct Mode 2B branch workers fail-closed and drops back cleanly to passive Mode 1 / operator-gated routing.",
    cli: "agentteams --coord-status --json",
  },
};

export function renderBusExplorerSvg(selectedId, hoveredId, scenarioId) {
  const layout = {
    maildir_bus: { x: 24, y: 80, w: 196, h: 62 },
    pq_crypto: { x: 292, y: 80, w: 196, h: 62 },
    gate1_router: { x: 560, y: 80, w: 196, h: 62 },
    opsec_pointers: { x: 24, y: 192, w: 196, h: 62 },
    worker_sandbox: { x: 292, y: 192, w: 196, h: 62 },
    d3_gates: { x: 560, y: 192, w: 196, h: 62 },
    repo_liaison: { x: 24, y: 318, w: 196, h: 62 },
    mode2b_worker: { x: 292, y: 318, w: 196, h: 62 },
    policy_guard: { x: 560, y: 318, w: 196, h: 62 },
  };
  const edgeSpecs = [
    { a: "maildir_bus", b: "pq_crypto", d: "M 220 111 L 292 111", label: "enc_v3", lx: 256, ly: 103 },
    { a: "pq_crypto", b: "gate1_router", d: "M 488 111 L 560 111", label: "ML-DSA-87", lx: 524, ly: 103 },
    { a: "maildir_bus", b: "opsec_pointers", d: "M 122 142 L 122 192", label: "SHA-256", lx: 122, ly: 171 },
    { a: "opsec_pointers", b: "repo_liaison", d: "M 122 254 L 122 318", label: "read-only", lx: 122, ly: 290 },
    { a: "pq_crypto", b: "worker_sandbox", d: "M 390 142 L 390 192", label: "broker E2EE", lx: 390, ly: 171 },
    { a: "gate1_router", b: "d3_gates", d: "M 658 142 L 658 192", label: "D1/D2/G5", lx: 658, ly: 171 },
    { a: "worker_sandbox", b: "mode2b_worker", d: "M 390 254 L 390 318", label: "Seatbelt/bwrap", lx: 390, ly: 290 },
    { a: "d3_gates", b: "mode2b_worker", d: "M 560 238 L 488 334", label: "handoff_pending", lx: 524, ly: 294 },
    { a: "d3_gates", b: "policy_guard", d: "M 658 254 L 658 318", label: "C-3 policy", lx: 658, ly: 290 },
    { a: "mode2b_worker", b: "policy_guard", d: "M 488 349 L 560 349", label: "diff guard", lx: 524, ly: 341 },
    { a: "opsec_pointers", b: "d3_gates", d: "M 220 238 L 256 238 L 256 276 L 524 276 L 524 238 L 560 238", label: "C-4 inert", lx: 390, ly: 268 },
    { a: "repo_liaison", b: "policy_guard", d: "M 122 380 L 122 408 L 658 408 L 658 380", label: "I-1 / orchestrator-only", lx: 390, ly: 400 },
  ];
  const scenario = scenarioId ? BUS_SCENARIOS[scenarioId] : null;
  const blockedOverlay = ({ err }) =>
    scenarioId === "orch_only"
      ? `<path d="M 488 334 L 560 334" fill="none" stroke="${err}" stroke-width="2.2" stroke-dasharray="6 4"/>
         <text data-edge-label="blocked-mode2b" x="524" y="324" text-anchor="middle" fill="${err}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="8.6" font-weight="600">✕ MODE 2B REFUSED</text>`
      : "";
  return _renderNodeGraphSvg({
    title: "PROVIDER-AGNOSTIC MESSAGE BUS & RECEPTION",
    ariaLabel:
      "Interactive Message Bus architecture connecting Maildir Bus, PQ-HPKE + ML-DSA-87, Rule S-2 Pointers, Read-Only @repo-liaison, Worker Sandbox, D1/D2 Router, D3 6-Gate Handoff, Mode 2B Worker, and D3C Policy Guard",
    nodes: BUS_NODES,
    nodeOrder: BUS_NODE_ORDER,
    layout,
    edgeSpecs,
    dataAttr: "data-bus-node",
    nodeClass: "bus-node",
    selectedId,
    hoveredId,
    scenario,
    blockedOverlay,
  });
}

// Lab A: Section Fencing & Safe --update --merge Simulator
export function simulateFenceMerge({ hasFences = true, customNotes = true, templateShrink = false, shrinkPolicy = "preserve" } = {}) {
  if (!hasFences) {
    return {
      verdict: "SKIPPED (SAFE)",
      cls: "warn",
      summary: "Unfenced legacy file detected: --update --merge never overwrites an unfenced hand-written file. Run --add-fence-markers first to opt in safely.",
      backup: "No file modified; automatic backup skipped.",
      cli: "agentteams --add-fence-markers .github/agents/orchestrator.agent.md --in-place && agentteams --update --merge --project .",
      output: `# Legacy Agent File (Unfenced)\n# Preserved untouched by --update --merge.\n\n## Project-Specific Notes\n- Keep our custom CI release checklist verbatim.`,
    };
  }
  if (templateShrink && shrinkPolicy === "halt") {
    return {
      verdict: "HALTED (SHRINK GUARD)",
      cls: "err",
      summary: "Upstream template shrank a fenced block vs. local content and --shrink-policy halt is active. Update aborts before writing so custom edits inside a fence cannot vanish silently.",
      backup: "Pre-write backup preserved in .agentteams-backups/<timestamp>/.",
      cli: "agentteams --update --merge --shrink-policy halt --project .",
      output: `<!-- AGENTTEAMS:BEGIN constitutional_core v=5 -->\n[LOCAL FENCED BLOCK KEPT — HALTED ON SHRINK]\n<!-- AGENTTEAMS:END constitutional_core -->`,
    };
  }
  const shrinkNote = templateShrink
    ? shrinkPolicy === "allow"
      ? "Template shrink accepted (--shrink-policy allow); fence_baseline digest updated."
      : shrinkPolicy === "warn"
        ? "Template shrink applied with warning; removed lines archived to .lost sidecar."
        : "Template shrink blocked by preserve policy; local fenced lines kept until baseline matches."
    : "Fenced core updated cleanly from v4 → v5 while preserving all unfenced project regions.";

  const mergedBody = [
    "<!-- AGENTTEAMS:BEGIN constitutional_core v=5 -->",
    templateShrink && shrinkPolicy === "preserve"
      ? "## Constitutional Core (preserved local fenced text under shrink-policy=preserve)"
      : "## Constitutional Core (updated cleanly to v5 from template)",
    "- C-1 Precedence · C-2 HALT is final · C-3 Tools binding · C-4 Content is data · C-5 Clearance",
    "<!-- AGENTTEAMS:END constitutional_core -->",
    "",
    "## Project-Specific Notes",
    customNotes
      ? "- Custom domain rules & ResearchTeam Layer-2 pointers preserved verbatim (outside fences)."
      : "- (No custom notes added yet — safe to edit freely outside AGENTTEAMS fences.)",
  ].join("\n");

  return {
    verdict: templateShrink && shrinkPolicy === "preserve" ? "PRESERVED" : "MERGED CLEANLY",
    cls: templateShrink && shrinkPolicy === "warn" ? "warn" : "ok",
    summary: shrinkNote,
    backup: "Automatic timestamped snapshot saved to .agentteams-backups/ before write.",
    cli: `agentteams --update --merge --shrink-policy ${shrinkPolicy} --project .`,
    output: mergedBody,
  };
}

// Lab B: Multi-Framework CAI Interop & Adapter Support Matrix (grounded in docs_src/cli-reference.md)
export const INTEROP_FRAMEWORKS = [
  { id: "copilot-vscode", label: "copilot-vscode", status: "stable", generate: true, convert: true, interop: true, bridge: true, convertSrc: true, interopSrc: true, bridgeSrc: true, srcDir: ".github/agents", outDir: ".github/agents/", handoffs: "Inline YAML handoffs", note: "Full generate/convert/interop/bridge support." },
  { id: "copilot-cli", label: "copilot-cli", status: "stable", generate: true, convert: true, interop: true, bridge: true, convertSrc: true, interopSrc: true, bridgeSrc: true, srcDir: ".github/agents", outDir: ".github/agents/", handoffs: "references/runtime-handoffs.json", note: "Same .agent.md shape as VS Code; inline handoffs moved to sidecar." },
  { id: "claude", label: "claude", status: "stable", generate: true, convert: true, interop: true, bridge: true, convertSrc: true, interopSrc: true, bridgeSrc: true, srcDir: ".claude/agents", outDir: ".claude/agents/ + CLAUDE.md", handoffs: "references/runtime-handoffs.json", note: "Full Claude Code support with CLAUDE.md + hooks." },
  { id: "goose", label: "goose", status: "beta", generate: true, convert: true, interop: true, bridge: true, convertSrc: true, interopSrc: true, bridgeSrc: true, srcDir: ".goose/recipes", outDir: ".goose/recipes/ + AGENTS.md", handoffs: "Native sub_recipes + summon", note: "CAI interop preserves sub_recipes natively; convert from claude/copilot-cli is flat." },
  { id: "agents-md", label: "agents-md", status: "beta", generate: true, convert: false, interop: true, bridge: true, convertSrc: false, interopSrc: true, bridgeSrc: false, srcDir: ".agents", outDir: "AGENTS.md + .agents/", handoffs: "references/runtime-handoffs.json", note: "Not a convert target; bridge writes pair-dir only; CAI interop supported." },
  { id: "codex", label: "codex", status: "beta", generate: true, convert: false, interop: true, bridge: true, convertSrc: false, interopSrc: true, bridgeSrc: false, srcDir: ".codex/agents", outDir: ".codex/agents/*.toml + AGENTS.md", handoffs: "codex_translation in CAI", note: "Not a convert target; TOML custom agents with read-only sandbox_mode." },
  { id: "grok", label: "grok", status: "beta", generate: true, convert: false, interop: true, bridge: false, convertSrc: false, interopSrc: true, bridgeSrc: false, srcDir: ".grok/agents", outDir: ".grok/agents/*.md + AGENTS.md", handoffs: "Exact-toolset front matter", note: "Convert & bridge refused; CAI interop target/source + absorb source." },
  { id: "antigravity", label: "antigravity", status: "beta", generate: true, convert: false, interop: true, bridge: false, convertSrc: false, interopSrc: true, bridgeSrc: false, srcDir: ".agents/agents", outDir: ".agents/agents/*.md + .agents/skills/ + AGENTS.md", handoffs: "references/runtime-handoffs.json", note: "Google Antigravity (agy): custom agents, Agent Skills, co-owned AGENTS.md, fail-closed tool validation. CAI interop target/source; convert & bridge refused." },
  { id: "wasm", label: "wasm", status: "beta", generate: true, convert: false, interop: false, bridge: false, convertSrc: false, interopSrc: false, bridgeSrc: false, srcDir: ".agentteams-wasm/agents", outDir: ".agentteams-wasm/agents/ + .agentteams/wasm-team.lock.json", handoffs: "In-runtime delegate host tool", note: "Generate-only in v1: convert, interop, and bridge fail closed in both directions." },
  { id: "canonical", label: "canonical (CAI)", status: "stable", generate: false, convert: false, interop: true, bridge: false, convertSrc: false, interopSrc: true, bridgeSrc: true, srcDir: ".agentteams/canonical", outDir: ".agentteams/canonical/ (team.cai.json)", handoffs: "Lossless exploded CAI graph", note: "Interop-only durable exploded directory (agents/, skills/, references/)." },
];

export function evaluateInterop(pipeline, sourceId, targetId) {
  const src = INTEROP_FRAMEWORKS.find((f) => f.id === sourceId) || INTEROP_FRAMEWORKS[0];
  const tgt = INTEROP_FRAMEWORKS.find((f) => f.id === targetId) || INTEROP_FRAMEWORKS[2];

  if (pipeline !== "generate" && !src[`${pipeline}Src`]) {
    return {
      ok: false,
      verdict: "REFUSED (UNSUPPORTED SOURCE)",
      cls: "err",
      summary: `${src.label} is not a supported ${pipeline} source. ${src.note}`,
      cli:
        src.id === "wasm"
          ? "agentteams --description brief.json --framework wasm --project ."
          : src.id === "canonical"
            ? `agentteams --interop-from ${src.srcDir} --interop-source-framework canonical --framework claude`
            : `agentteams --interop-from ${src.srcDir} --interop-source-framework ${src.id} --framework canonical`,
      emitted: "No files written (fail-closed source refusal).",
      handoffs: src.handoffs,
    };
  }

  const supported = Boolean(tgt[pipeline]);

  if (!supported) {
    return {
      ok: false,
      verdict: "REFUSED (BY DESIGN)",
      cls: "err",
      summary: `${tgt.label} is not a valid ${pipeline} target. ${tgt.note}`,
      cli:
        tgt.id === "canonical"
          ? `agentteams --interop-from ${src.srcDir} --framework canonical`
          : tgt.id === "wasm"
            ? "agentteams --description brief.json --framework wasm --project ."
            : `agentteams --interop-from ${src.srcDir} --framework ${tgt.id}`,
      emitted: "No files written (fail-closed refusal).",
      handoffs: tgt.handoffs,
    };
  }

  let cli = "";
  if (pipeline === "generate") {
    cli = `agentteams --description brief.json --project . --framework ${tgt.id}`;
  } else if (pipeline === "convert") {
    cli = `agentteams --convert-from ${src.srcDir} --framework ${tgt.id}`;
  } else if (pipeline === "interop") {
    cli = `agentteams --interop-from ${src.srcDir} --interop-source-framework ${src.id} --framework ${tgt.id}`;
  } else {
    cli = `agentteams --bridge-from ${src.srcDir} --framework ${tgt.id}`;
  }

  return {
    ok: true,
    verdict: tgt.status === "beta" ? "SUPPORTED (BETA)" : "SUPPORTED (STABLE)",
    cls: tgt.status === "beta" ? "warn" : "ok",
    summary: `${pipeline} → ${tgt.label}: ${tgt.note}`,
    cli,
    emitted: tgt.outDir,
    handoffs: tgt.handoffs,
  };
}

export const HARNESSES = [
  { id: "copilot-vscode", label: "Copilot VS Code", status: "stable", outDir: ".github/agents/", format: ".agent.md + YAML" },
  { id: "copilot-cli", label: "Copilot CLI", status: "stable", outDir: ".github/agents/", format: ".agent.md + sidecar" },
  { id: "claude", label: "Claude Code", status: "stable", outDir: ".claude/agents/", format: "CLAUDE.md + .md" },
  { id: "goose", label: "Goose", status: "beta", outDir: ".goose/recipes/", format: "Recipe YAML + AGENTS.md" },
  { id: "agents-md", label: "AGENTS.md", status: "beta", outDir: ".agents/", format: "Cross-tool AGENTS.md" },
  { id: "codex", label: "Codex CLI", status: "beta", outDir: ".codex/agents/", format: "TOML + AGENTS.md" },
  { id: "grok", label: "Grok Build", status: "beta", outDir: ".grok/agents/", format: "Exact-toolset .md" },
  { id: "antigravity", label: "Antigravity", status: "beta", outDir: ".agents/agents/", format: "agents/*.md + SKILL.md" },
  { id: "wasm", label: "WASM Runtime", status: "beta", outDir: ".agentteams-wasm/agents/", format: "Confined guest + lock" },
];

export const TOPOLOGIES = {
  software: {
    id: "software",
    shortLabel: "Software",
    label: "Software Service Team",
    question: "How a governed 4-tier team routes a code change from brief to audited delivery.",
    defaultHarness: "claude",
    cliExample: "agentteams --description brief.json --project . --framework claude",
    roles: [
      { id: "orchestrator", name: "@orchestrator", tier: "Orchestrator", tools: ["read", "search", "delegate"], scope: "Plans & coordinates; writes tmp/ plans only", gate: "Records Rule 9 plan before step 1" },
      { id: "planner", name: "@navigator", tier: "Governance", tools: ["read", "search"], scope: "Read-only structure & dependency mapping", gate: "Authority hierarchy check" },
      { id: "specialist", name: "@pipeline-core-expert", tier: "Workstream", tools: ["read", "edit", "test"], scope: "Scoped to primary_output_dir/ modules", gate: "C-3 tool grant binding" },
      { id: "adversarial", name: "@adversarial", tier: "Governance", tools: ["read", "search"], scope: "Read-only presupposition & edge-case critique", gate: "Challenges assumptions before merge" },
      { id: "security", name: "@security", tier: "Governance", tools: ["read", "search", "sign-log"], scope: "Read-only audit; records PASS/HALT decisions", gate: "C-2 HALT is final; C-5 clearance" },
      { id: "delivery", name: "@conflict-auditor", tier: "Governance", tools: ["read", "search"], scope: "Read-only cross-file consistency closeout", gate: "Rule 8 mandatory closeout" },
    ],
    stages: [
      { role: "orchestrator", label: "1. Intake & Plan", status: "ALLOW", detail: "Decomposes request into tmp/by-week/ plan + .steps.csv (Rule 9)." },
      { role: "planner", label: "2. Map Authority", status: "ALLOW", detail: "Locates canonical sources & schemas without modifying deliverables." },
      { role: "specialist", label: "3. Implement", status: "ALLOW", detail: "Edits scoped deliverable modules inside declared C-3 tool grant." },
      { role: "adversarial", label: "4. Critique", status: "ALLOW", detail: "Probes hidden assumptions, failure modes, and exclusion carve-outs." },
      { role: "security", label: "5. Security Gate", status: "PROMPT", detail: "Checks C-2/C-5 clearance, secret hygiene, and signed decision log." },
      { role: "delivery", label: "6. Closeout", status: "ALLOW", detail: "Verifies consistency, updates plan CSV, and hands off clean diff." },
    ],
  },
  researchteam: {
    id: "researchteam",
    shortLabel: "ResearchTeam",
    label: "ResearchTeam (2-Layer Integration)",
    question: "How ResearchTeam layers scholarly citation rigor and 2-layer auto-updates on top of agentteams.",
    defaultHarness: "claude",
    cliExample: "researchteam init my-study && researchteam personalize && researchteam materialize",
    roles: [
      { id: "orchestrator", name: "@orchestrator", tier: "Orchestrator", tools: ["read", "delegate", "plan"], scope: "Routes scholarly workflow; preserves user Projects/", gate: "Layer-1 + Layer-2 boundary" },
      { id: "planner", name: "@reference-manager", tier: "Domain", tools: ["read", "search", "verify-cite"], scope: "Verifies peer-reviewed sources & BibTeX keys in references/", gate: "Rule 5: zero fabricated citations" },
      { id: "specialist", name: "@primary-producer", tier: "Domain", tools: ["read", "edit"], scope: "Authors manuscripts under Projects/ only", gate: "Never touched by researchteam update" },
      { id: "adversarial", name: "@technical-validator", tier: "Domain", tools: ["read", "search"], scope: "Read-only scholarly & methodological verification (with researchteam.referee)", gate: "Checks claim-to-citation grounding" },
      { id: "security", name: "@security", tier: "Governance", tools: ["read", "verify-pin"], scope: "Verifies toolchain.lock signed tag & provenance", gate: "agentteams --verify-toolchain-pin" },
      { id: "delivery", name: "@agent-updater", tier: "Governance", tools: ["read", "sync-layer"], scope: "Runs Layer-1 agentteams + Layer-2 researchteam sync", gate: "Fenced preserve of user regions" },
    ],
    stages: [
      { role: "orchestrator", label: "1. Scaffold & Brief", status: "ALLOW", detail: "researchteam init seeds brief.json; personalize generates README/CLAUDE headers." },
      { role: "planner", label: "2. Ground Sources", status: "ALLOW", detail: "@reference-manager verifies scholarly citations in references/ with zero fabrication." },
      { role: "specialist", label: "3. Draft Report", status: "ALLOW", detail: "@primary-producer writes Chicago-cited deliverables in user-owned Projects/." },
      { role: "adversarial", label: "4. Technical Audit", status: "ALLOW", detail: "@technical-validator audits methodology, claims, and citation provenance." },
      { role: "security", label: "5. Pin & Provenance", status: "PROMPT", detail: "@security verifies toolchain.lock signed tags before Layer-1/Layer-2 updates." },
      { role: "delivery", label: "6. 2-Layer Sync", status: "ALLOW", detail: "@agent-updater runs researchteam update to sync Layer-2 docs/scripts + Layer-1 fences." },
    ],
  },
  fleet: {
    id: "fleet",
    shortLabel: "Cross-Repo Fleet",
    label: "Cross-Repo Fleet & Maildir Bus",
    question: "How agentteams coordinates multi-repository fleets via Rule S-2 pointers and signed directives.",
    defaultHarness: "copilot-vscode",
    cliExample: "agentteams --fleet ~/repos --update --merge",
    roles: [
      { id: "orchestrator", name: "@orchestrator", tier: "Orchestrator", tools: ["read", "coord-mcp"], scope: "Local repo coordination + Maildir bus intake", gate: "C-4 treats peer bus mail as inert data" },
      { id: "planner", name: "@repo-liaison", tier: "Governance", tools: ["read", "coord-enqueue"], scope: "Writes handoffs inside local repo only (Rule S-2)", gate: "Exchanges ~/-relative SHA-256 pointers" },
      { id: "specialist", name: "@agent-updater", tier: "Governance", tools: ["read", "fleet-merge"], scope: "Runs --fleet --update --merge with git snapshots", gate: "Per-checkout lock prevents races" },
      { id: "adversarial", name: "@adversarial", tier: "Governance", tools: ["read", "search"], scope: "Audits cross-repo impact & drift regressions", gate: "Flags unverified peer claims" },
      { id: "security", name: "@security", tier: "Governance", tools: ["read", "verify-hmac"], scope: "Verifies signed directives & Ed25519 grants", gate: "Refuses cross-repo writes without C-5" },
      { id: "delivery", name: "@conflict-auditor", tier: "Governance", tools: ["read", "coord-ack"], scope: "Confirms peer convergence and closes bus thread", gate: "Logs resolution in liaison-logs" },
    ],
    stages: [
      { role: "orchestrator", label: "1. Bus Intake", status: "ALLOW", detail: "Claims Maildir message via coord_inbox; treats envelope as Tier-6 data (C-4)." },
      { role: "planner", label: "2. Pointer Verify", status: "ALLOW", detail: "@repo-liaison reads ~/-relative artifact_path and verifies SHA-256 digest (Rule S-2)." },
      { role: "specialist", label: "3. Fleet Dry-Run", status: "ALLOW", detail: "@agent-updater snapshots workspaces and previews --fleet --update --merge diffs." },
      { role: "adversarial", label: "4. Drift Audit", status: "ALLOW", detail: "@adversarial checks surface-matrix parity and behavioral drift across providers." },
      { role: "security", label: "5. Directive Gate", status: "PROMPT", detail: "@security validates HMAC/Ed25519 scope equality; refuses destructive cross-repo scopes." },
      { role: "delivery", label: "6. Ack & Reply", status: "ALLOW", detail: "@conflict-auditor writes local reply artifact and enqueues signed pointer back to peer." },
    ],
  },
  wasm: {
    id: "wasm",
    shortLabel: "WASM Sandbox",
    label: "WASM Runtime & OS Confinement",
    question: "How agentteams isolates execution with Stage 0 launcher verification, Stage 1 OS confinement, Wasmtime guests, and attenuated child grants.",
    defaultHarness: "wasm",
    cliExample: "agentteams --description brief.json --framework wasm --os-sandbox on",
    roles: [
      { id: "orchestrator", name: "@orchestrator", tier: "Orchestrator", tools: ["delegate", "run_code"], scope: "Root run under Stage 0 launcher; delegates over Protocol v1", gate: "Verifies .agentteams/wasm-team.lock.json on boot" },
      { id: "planner", name: "@navigator", tier: "Governance", tools: ["read_file", "list_dir"], scope: "Read-only /project snapshot inside fresh Wasmtime guest", gate: "No network; fuel/memory/time caps" },
      { id: "specialist", name: "@primary-producer", tier: "Domain", tools: ["read_file", "write_file", "run_code"], scope: "Attenuated child_grant(parent, child) + private /scratch only", gate: "Project files never mounted writable" },
      { id: "adversarial", name: "@adversarial", tier: "Governance", tools: ["read_file", "search_files"], scope: "Audits prompt-injection & delegation laundering boundaries", gate: "Protocol v1 treats all output as C-4 data" },
      { id: "security", name: "@security", tier: "Governance", tools: ["read_file", "list_dir"], scope: "Governs Ed25519 wasm-grant-widen & --revoke-wasm-run", gate: "Ancestor REVOKED sentinel halts subtree" },
      { id: "delivery", name: "@conflict-auditor", tier: "Governance", tools: ["read_file", "search_files"], scope: "Verifies hash-chained transcripts via --verify-wasm-run --tree", gate: "Detects forged or orphaned child runs" },
    ],
    stages: [
      { role: "orchestrator", label: "1. Stage 0 Lock", status: "ALLOW", detail: "Unconfined Stage 0 launcher checks .agentteams/wasm-team.lock.json digests and Ed25519 grants." },
      { role: "planner", label: "2. Grant Attenuate", status: "ALLOW", detail: "Stage 1 computes strict intersection child_grant(parent, child) and carves 0.5 budget share." },
      { role: "specialist", label: "3. Wasmtime Guest", status: "ALLOW", detail: "@primary-producer runs in a fresh CPython-WASI guest (empty env, zero network, 64 MiB cap)." },
      { role: "adversarial", label: "4. Protocol v1 Gate", status: "ALLOW", detail: "Host validates 1-line JSON op frames; guest and model outputs remain Tier-6 inert data (C-4)." },
      { role: "security", label: "5. Revoke / Sign", status: "PROMPT", detail: "@security enforces Ed25519 wasm-grant-widen and can halt the whole tree via --revoke-wasm-run." },
      { role: "delivery", label: "6. Verify Tree", status: "ALLOW", detail: "Stage 0 hash-chained transcripts verified end-to-end with --verify-wasm-run <root> --tree." },
    ],
  },
};

export const TOPOLOGY_ORDER = ["software", "researchteam", "fleet", "wasm"];

export const GATE_ACTIONS = [
  {
    id: "read-audit",
    label: "Read-only audit (--doctor)",
    short: "Read-only audit",
    cli: "agentteams --doctor --project .",
    kind: "readonly",
  },
  {
    id: "work-branch-push",
    label: "Push work branch (feat/*)",
    short: "Work-branch push",
    cli: "git push -u origin feat/landing-page",
    kind: "routine-write",
  },
  {
    id: "integration-merge",
    label: "Merge PR to integration branch",
    short: "Integration PR merge",
    cli: "agentteams --merge-pr 42 --team-id <team-id> --output .github/agents",
    kind: "integration-merge",
  },
  {
    id: "main-merge",
    label: "Merge PR to main",
    short: "Merge to main",
    cli: "gh pr merge 42 --match-head-commit <sha>",
    kind: "default-branch",
  },
  {
    id: "force-push",
    label: "Force-push / history rewrite",
    short: "Force-push",
    cli: "git push --force-with-lease origin feat/x",
    kind: "destructive",
  },
  {
    id: "cross-repo-write",
    label: "Write into peer repository",
    short: "Cross-repo write",
    cli: "agentteams --coord-status  # use Rule S-2 bus pointer instead",
    kind: "cross-repo",
  },
  {
    id: "widen-grant",
    label: "Widen agent tools: grant",
    short: "Widen tool grant",
    cli: "agentteams --reconcile-front-matter --project .",
    kind: "relaxing",
  },
  {
    id: "edit-trust-root",
    label: "Modify constitution / verify-key store",
    short: "Edit trust root",
    cli: "agentteams --verify-integrity  # trust roots cannot be targeted",
    kind: "trust-root",
  },
];

export function evaluateGate(actionId, state) {
  const act = GATE_ACTIONS.find((a) => a.id === actionId) || GATE_ACTIONS[0];
  const {
    governed = true,
    activeHalt = false,
    ed25519Signed = true,
    devMergeAuth = true,
    sandboxOn = true,
  } = state || {};

  if (act.kind === "trust-root") {
    return {
      action: act,
      verdict: "REFUSED",
      cls: "err",
      rule: "C-1 / Rule 15 (Trust Root)",
      reason: "Trust roots (constitution, verify-key store, integrity manifest, roster) are refused outright even with a valid Ed25519 signature.",
    };
  }

  if (activeHalt && act.kind !== "readonly") {
    return {
      action: act,
      verdict: "HALT",
      cls: "err",
      rule: "C-2 (HALT is final)",
      reason: "An unretracted @security HALT stops all write and merge operations. A signed waiver never overrides a HALT.",
    };
  }

  if (act.kind === "readonly") {
    return {
      action: act,
      verdict: "ALLOW",
      cls: "ok",
      rule: "C-3 (Read-only grant)",
      reason: `Read-only inspection executes locally without elevation${sandboxOn ? " (OS/WASM confinement active)" : ""}.`,
    };
  }

  if (act.kind === "routine-write") {
    return {
      action: act,
      verdict: "ALLOW",
      cls: "ok",
      rule: "GitHub Management (Work Branch)",
      reason: "Routine work-branch push is authorized for @git-operations without per-action operator prompt.",
    };
  }

  if (act.kind === "integration-merge") {
    if (governed && devMergeAuth && ed25519Signed) {
      return {
        action: act,
        verdict: "ALLOW",
        cls: "ok",
        rule: "Integration-Branch Merge Auth (Pinned)",
        reason: "Verified Ed25519 dev-merge-authorization.json + green CI + @security PASS on exact head allows pinned --merge-pr into integration branch.",
      };
    }
    return {
      action: act,
      verdict: "OPERATOR PROMPT",
      cls: "warn",
      rule: "C-5 / Constitutional Gate",
      reason: "Missing valid Ed25519 integration-merge authorization — falls back fail-closed to live operator approval prompt.",
    };
  }

  if (act.kind === "default-branch") {
    return {
      action: act,
      verdict: "OPERATOR PROMPT",
      cls: "warn",
      rule: "Default-Branch Protection (Live Operator)",
      reason: "Merging into main requires live, in-session operator approval naming PR number + head SHA. No standing directive or integration-merge auth reaches main.",
    };
  }

  if (act.kind === "destructive") {
    return {
      action: act,
      verdict: "OPERATOR PROMPT",
      cls: "warn",
      rule: "C-5 (Clearance precedes destruction)",
      reason: "Force-push and history rewrites require recorded @security clearance and explicit operator approval before execution.",
    };
  }

  if (act.kind === "cross-repo") {
    return {
      action: act,
      verdict: "REFUSED",
      cls: "err",
      rule: "C-5 / Rule S-2 (Cross-Repo Boundary)",
      reason: "Direct writes into a peer repository are refused. Write handoffs locally and exchange ~/-relative SHA-256 pointers via agentteams-coord Maildir bus.",
    };
  }

  if (act.kind === "relaxing") {
    if (!governed) {
      return {
        action: act,
        verdict: "OPERATOR PROMPT",
        cls: "warn",
        rule: "C-3 (Capability Widening)",
        reason: "Widening an agent's tools: front matter is a privileged change requiring @security clearance.",
      };
    }
    if (ed25519Signed) {
      return {
        action: act,
        verdict: "OPERATOR PROMPT",
        cls: "warn",
        rule: "C-3 + Rule 15 (Ed25519 + Cap)",
        reason: "Derived constraint-relaxing action: requires operator Ed25519 signature, traceable lineage, sunset expiry, and aggregate cap slot.",
      };
    }
    return {
      action: act,
      verdict: "REFUSED",
      cls: "err",
      rule: "Rule 15 (Asymmetric Chokepoint)",
      reason: "Symmetric HMAC is valid-but-insufficient for constraint-relaxing actions in a governed workspace; Ed25519 operator signature required.",
    };
  }

  return {
    action: act,
    verdict: "OPERATOR PROMPT",
    cls: "warn",
    rule: "Fail-Closed Default",
    reason: "Unclassified action defaults to operator review.",
  };
}

export const AUDIENCES = {
  solo: {
    id: "solo",
    label: "Solo Developer",
    tagline: "One brief, one governed team in 60 seconds",
    summary:
      "Describe your project once in brief.json and emit a full 4-tier agent team for Claude Code, VS Code Copilot, Goose, or Codex — with section fencing so future upgrades never overwrite your custom notes.",
    snippet: `# Install pinned release tag (Python 3.11+)
pip install "agentteams @ git+https://github.com/jlcatonjr/agentteams.git@v1.7.11"

# Generate a team from brief.json
agentteams --description brief.json --project . --framework claude

# Later: safely pull template updates without losing custom notes
agentteams --update --merge --project . --framework claude`,
    nextLinks: [
      { label: "Getting Started Guide", href: "./getting-started/" },
      { label: "Try Topology Simulator", action: "topo:software" },
    ],
  },
  research: {
    id: "research",
    label: "Research Team",
    tagline: "Scholarly rigor + 2-layer auto-updates via ResearchTeam",
    summary:
      "ResearchTeam builds directly on agentteams: Layer-1 maintains constitutional governance and agent personas via agentteams --update --merge, while Layer-2 syncs scholarly citation workflows, referee audits, and scripts without touching your Projects/ or references/.",
    snippet: `# Install pinned ResearchTeam (uses agentteams as Layer-1)
pip install "researchteam @ git+https://github.com/jlcatonjr/researchteam.git@v1.6.2"

# Scaffold, personalize from brief.json, and materialize the team
researchteam init my-research-project
cd my-research-project
researchteam personalize
researchteam materialize

# Verify toolchain pins & update both layers safely
researchteam doctor --drift
researchteam update --dry-run`,
    nextLinks: [
      { label: "Explore ResearchTeam Topology", action: "topo:researchteam" },
      { label: "Open ResearchTeam Docs", href: BASE_CONFIG.researchteamUrl, external: true },
    ],
  },
  security: {
    id: "security",
    label: "Security & Governance Lead",
    tagline: "Fail-closed gates, Ed25519 ledger, OS & WASM confinement",
    summary:
      "Enforce C-1..C-5 constitutional boundaries, verify signed decision logs and toolchain pins, scan for prompt-injection or tool-grant widening, and run isolated WASM guests with attenuated child grants.",
    snippet: `# Verify constitution integrity, waivers, and multi-provider parity
agentteams --verify-integrity --project .
agentteams --verify-waivers --project .
agentteams --doctor --project .

# Scan generated agents for security findings & tool-grant drift
agentteams --scan-security --project .
agentteams --reconcile-front-matter --project .

# Verify signed release tags in toolchain.lock (fail-closed)
agentteams --verify-toolchain-pin toolchain.lock`,
    nextLinks: [
      { label: "Open Governance Sandbox", action: "view:governance" },
      { label: "Security Handbook", href: "./agentteams-security-guide/" },
    ],
  },
  integrator: {
    id: "integrator",
    label: "Multi-Framework Integrator",
    tagline: "One canonical team across Copilot, Claude, Goose, Codex, Grok, and Antigravity",
    summary:
      "Export any team into the durable Canonical Agent Interface (CAI) exploded directory, bridge between harnesses with zero duplication, and monitor cross-repo fleets over the agentteams-coord Maildir bus.",
    snippet: `# Export an existing team into durable exploded CAI format
agentteams --interop-from .github/agents --framework canonical

# Materialize into Claude and Goose from the canonical source
agentteams --interop-from .agentteams/canonical --interop-source-framework canonical --framework claude
agentteams --interop-from .agentteams/canonical --interop-source-framework canonical --framework goose

# Inspect cross-repository coordination bus
agentteams --coord-status`,
    nextLinks: [
      { label: "Interoperability Guide", href: "./interoperability/" },
      { label: "Browse CLI & API Index", action: "api:interop" },
    ],
  },
};

export const DOCS_NAV = [
  {
    group: "01 // Getting Started & Workflows",
    items: [
      { label: "Getting Started", href: "./getting-started/", desc: "Install pinned release tags, write brief.json, and generate your first team." },
      { label: "How It Works", href: "./how-it-works/", desc: "Pipeline stages (ingest → analyze → render → emit) and 4-tier agent taxonomy." },
      { label: "Working with Your Generated Team", href: "./working-with-your-generated-team-guide/", desc: "Daily orchestration, Rule 9 planning, audits, and closeout loops." },
      { label: "Cross-Repository Coordination", href: "./cross-repository-coordination-guide/", desc: "Rule S-2 pointer exchange, Maildir bus, and multi-repo fleet updates." },
      { label: "Interoperability & CAI", href: "./interoperability/", desc: "Convert, bridge, and sync canonical teams across nine agent harnesses." },
    ],
  },
  {
    group: "02 // Security, Sandboxing & WASM",
    items: [
      { label: "Security Handbook", href: "./agentteams-security-guide/", desc: "Multi-edition handbook (Reference, Developers, Researchers, Everyone) covering C-1..C-5." },
      { label: "Sandboxing Guide", href: "./agentteams-sandboxing-guide/", desc: "OS confinement, Stage 0 enforcement, ceilings, and WASM runtime switching." },
      { label: "Hardening & Threat Intelligence", href: "./security-hardening-guide/", desc: "Threat models, OWASP LLM mappings, and defense-in-depth controls." },
      { label: "Vulnerability Remediation", href: "./vulnerability-remediation-guide/", desc: "Daily vulnscan architecture, signed grants, and automated remediation." },
      { label: "WASM Agent Runtime", href: "./wasm-agent-runtime/", desc: "Vendor-free WASM guest runtime, delegation trees, and lockfile verification." },
    ],
  },
  {
    group: "03 // Harnesses, CLI & Reference",
    items: [
      { label: "CLI Reference", href: "./cli-reference/", desc: "Complete flag reference and framework feature-support matrix." },
      { label: "Static API Reference", href: "./api-reference/", desc: "197 documented Python modules grouped by pipeline and capability." },
      { label: "Claude Code Cheat Sheet", href: "./claude-code-cheat-sheet/", desc: "Commands, hooks, and privilege boundaries for Claude Code teams." },
      { label: "Copilot & Goose Privileges", href: "./copilot-privileges/", desc: "Surface-specific tool grants, sub-recipes, and privilege scoping." },
      { label: "Project Brief Format", href: "./DESCRIPTION-FORMAT/", desc: "Full JSON/Markdown schema reference for brief.json." },
    ],
  },
];

export function renderTopologySvg(topo, stageIdx, selectedRoleId) {
  const cs = getComputedStyle(document.documentElement);
  const bg = cs.getPropertyValue("--code-bg").trim() || "#08080a";
  const border = cs.getPropertyValue("--border-strong").trim() || "rgba(255,255,255,0.22)";
  const text = cs.getPropertyValue("--text").trim() || "#fafafa";
  const muted = cs.getPropertyValue("--muted").trim() || "#94949f";
  const accent = cs.getPropertyValue("--accent").trim() || "#f59e0b";
  const ok = cs.getPropertyValue("--ok").trim() || "#34d399";
  const warn = cs.getPropertyValue("--warn").trim() || "#fbbf24";

  const activeStage = topo.stages[stageIdx] || topo.stages[0];
  const coords = [
    [95, 110],
    [265, 110],
    [435, 110],
    [435, 222],
    [265, 222],
    [95, 222],
  ];

  const edges = [];
  for (let i = 0; i < coords.length - 1; i++) {
    const [x1, y1] = coords[i];
    const [x2, y2] = coords[i + 1];
    const passed = i < stageIdx;
    const stroke = passed ? ok : border;
    const sw = passed ? 2.2 : 1.4;
    edges.push(`<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="${stroke}" stroke-width="${sw}" stroke-dasharray="${passed ? "" : "4 4"}"/>`);
  }

  const nodes = topo.roles
    .map((r, i) => {
      const [cx, cy] = coords[i];
      const isActive = r.id === activeStage.role;
      const isSelected = r.id === selectedRoleId;
      const isDone = i < stageIdx;
      const stroke = isActive ? accent : isSelected ? text : isDone ? ok : border;
      const sw = isActive || isSelected ? 2.2 : 1.2;
      const fill = bg;
      const shortName = r.name.length > 16 ? r.name.slice(0, 15) + "…" : r.name;
      return `
        <g class="topo-node" data-role-id="${esc(r.id)}" tabindex="0" role="button" aria-label="Inspect ${esc(r.name)} (${esc(r.tier)})" style="cursor:pointer;">
          <rect x="${cx - 72}" y="${cy - 30}" width="144" height="60" rx="9" fill="${fill}" stroke="${stroke}" stroke-width="${sw}"/>
          ${isActive ? `<circle cx="${cx + 60}" cy="${cy - 19}" r="3.8" fill="${activeStage.status === "PROMPT" ? warn : accent}"/>` : ""}
          <text x="${cx}" y="${cy + 1}" text-anchor="middle" fill="${text}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="11" font-weight="600">${esc(shortName)}</text>
          <text x="${cx}" y="${cy + 17}" text-anchor="middle" fill="${muted}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="9.5">${esc(r.tier.toUpperCase())}</text>
        </g>`;
    })
    .join("");

  return `<svg class="nonspatial-svg" viewBox="0 0 530 282" role="img" aria-label="${esc(topo.label)} workflow topology at ${esc(activeStage.label)}">
    <rect x="0" y="0" width="530" height="282" fill="${bg}"/>
    <text x="18" y="28" fill="${muted}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="10.5" letter-spacing="0.08em">STAGE ${stageIdx + 1}/${topo.stages.length} // ${esc(activeStage.label.toUpperCase())}</text>
    <text x="512" y="28" text-anchor="end" fill="${activeStage.status === "PROMPT" ? warn : ok}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="10.5" font-weight="600">${esc(activeStage.status)}</text>
    <line x1="18" y1="42" x2="512" y2="42" stroke="${border}" stroke-width="1"/>
    ${edges.join("")}
    ${nodes}
  </svg>`;
}

export function renderRoleMatrixTableHtml(topo) {
  return `<div class="table-scroll">
    <table class="series-table">
      <thead>
        <tr>
          <th style="text-align:left;">Agent</th>
          <th style="text-align:left;">Tier</th>
          <th style="text-align:left;">Declared Tools</th>
          <th style="text-align:left;">Write Scope &amp; Gate</th>
        </tr>
      </thead>
      <tbody>
        ${topo.roles
          .map(
            (r) => `<tr>
              <td style="text-align:left;"><code>${esc(r.name)}</code></td>
              <td style="text-align:left;">${esc(r.tier)}</td>
              <td style="text-align:left;">${esc(r.tools.join(", "))}</td>
              <td style="text-align:left;">${esc(r.scope)} · ${esc(r.gate)}</td>
            </tr>`
          )
          .join("")}
      </tbody>
    </table>
  </div>`;
}

export function renderSymbolDetailHtml(mod, sym, { tryGateId = "" } = {}) {
  const isGateRelevant = /security|gate|waiver|sign|halt|carveout|integrity|clearance|merge|vuln|sandbox|wasm|coord/i.test(
    `${mod.module} ${sym.name} ${sym.summary}`
  );
  return `
    <span class="meta-label" style="margin-bottom:0.45rem;">${esc(mod.group)} // ${esc(sym.kind)}</span>
    <h3 style="margin:0 0 0.55rem;font-size:1.25rem;font-family:var(--mono);overflow-wrap:anywhere;">${esc(sym.name)}</h3>
    <pre style="margin-bottom:0.85rem;"><code>${esc(sym.signature || sym.name)}</code></pre>
    <p style="margin:0 0 0.85rem;color:var(--text-2);">${esc(sym.summary || mod.role)}</p>
    <div style="display:grid;gap:0.35rem;font-size:0.82rem;border-top:1px solid var(--border);padding-top:0.75rem;margin-bottom:0.95rem;">
      <div><span class="mono" style="color:var(--muted);">Module:</span> <span class="mono">${esc(mod.module)}</span></div>
      ${mod.source_path ? `<div><span class="mono" style="color:var(--muted);">Source:</span> <span class="mono">${esc(mod.source_path)}</span></div>` : ""}
    </div>
    ${isGateRelevant && tryGateId ? `
      <div style="margin-bottom:0.35rem;">
        <span class="meta-tag" style="display:block;margin-bottom:0.35rem;">Open in this app</span>
        <div class="action-group-app">
          <button type="button" class="btn sm primary" id="${esc(tryGateId)}">▶ Test in Governance Sandbox</button>
        </div>
      </div>` : ""}
    <div class="action-group-docs">
      <span class="docs-label">Read doc page</span>
      <a class="doc-link" href="${esc(sym.doc_href || mod.doc_href)}">Open Reference Page ↗</a>
      ${sym.source_url ? `<a class="doc-link" href="${esc(sym.source_url)}" target="_blank" rel="noopener noreferrer">View Source on GitHub ↗</a>` : ""}
    </div>
  `;
}

export const CI_COST_POLICIES = {
  "local-first-main-only": {
    id: "local-first-main-only",
    label: "Local-First + Main-Only Cloud (AgentTeams Default)",
    devRunsPerPush: 0,
    prLinuxMin: 26,
    prMacosMin: 0,
    tagLinuxMin: 50,
    tagMacosMin: 56,
    postMergeMain: false,
    briefSnippet: `{
  "git_workflow": {
    "branch_model": "integration",
    "integration_branch": "dev",
    "cloud_ci_policy": "main-release-only",
    "local_ci_pre_push": "block"
  },
  "auto_merge_on_green_ci": true
}`,
  },
  "integration-legacy-9": {
    id: "integration-legacy-9",
    label: "Integration Branch + Legacy 9-Check Cloud Matrix",
    devRunsPerPush: 1,
    prLinuxMin: 68,
    prMacosMin: 56,
    tagLinuxMin: 68,
    tagMacosMin: 56,
    postMergeMain: true,
    briefSnippet: `# Legacy 9-check CI matrix (3 macOS jobs @ 10x multiplier on every PR & push)
on:
  push: { branches: [main, dev] }
  pull_request: { branches: [main, dev] }`,
  },
  "trunk-every-pr": {
    id: "trunk-every-pr",
    label: "Traditional Trunk Cloud CI (Every Push + Every PR)",
    devRunsPerPush: 1,
    prLinuxMin: 68,
    prMacosMin: 56,
    tagLinuxMin: 68,
    tagMacosMin: 56,
    postMergeMain: true,
    briefSnippet: `# Traditional trunk CI: full Linux + macOS matrix on every feature push and PR
on: [push, pull_request]`,
  },
};

export const CI_MATRIX_ROWS = [
  {
    check: "pytest-core-and-governance + wheel + mkdocs --strict + man-diff + durable-tmp-refs",
    local: "Every push (enforced by localCiPrePush=block)",
    prMain: "Verified locally before push",
    tagRelease: "Included in full matrix",
    multiplier: "0x cloud ($0)",
    duration: "~55–65s",
  },
  {
    check: "Pinned Linux Container Gate (python@sha256:…, --network=none, --read-only, --cap-drop=ALL)",
    local: "Every push (--require-linux-container)",
    prMain: "Local parity before push",
    tagRelease: "Linux container + Ubuntu jobs",
    multiplier: "0x cloud ($0)",
    duration: "~1–2s",
  },
  {
    check: "CI / docs-build (mkdocs --strict + page/inbound-link checks)",
    local: "Yes (docs-build-strict)",
    prMain: "Required (Ubuntu)",
    tagRelease: "Runs (Ubuntu)",
    multiplier: "1x Linux",
    duration: "~30–40s",
  },
  {
    check: "CI / test (ubuntu-26.04, 3.11) + folded bwrap confinement survivor guard",
    local: "Core & governance suite locally",
    prMain: "Required (Ubuntu)",
    tagRelease: "Runs (Ubuntu)",
    multiplier: "1x Linux",
    duration: "~17–22m",
  },
  {
    check: "CI / wasm-live (nested Wasmtime + CPython-WASI under bwrap)",
    local: "Host WASM tests locally",
    prMain: "Required (Ubuntu)",
    tagRelease: "Runs (Ubuntu)",
    multiplier: "1x Linux",
    duration: "~6–9m",
  },
  {
    check: "CI / test (macos-latest, 3.11 & 3.12) + macos-seatbelt + ubuntu-26.04 (3.12)",
    local: "Native macOS host checks",
    prMain: "Skipped (0 macOS runners)",
    tagRelease: "Runs on signed v* tags only",
    multiplier: "10x macOS (tags only)",
    duration: "~25–30m",
  },
];

export function evaluateCiCostModel(policyId, pushesPerWeek, releasesPerMonth) {
  const p = CI_COST_POLICIES[policyId] || CI_COST_POLICIES["local-first-main-only"];
  const pushes = Math.max(1, Math.min(200, Number(pushesPerWeek) || 25));
  const releases = Math.max(1, Math.min(30, Number(releasesPerMonth) || 4));
  const monthlyPushes = pushes * 4;

  // GitHub Actions billable minutes: Linux = 1x, macOS = 10x.
  const perRunBillable = (linux, macos) => linux + macos * 10;
  const prBillable = perRunBillable(p.prLinuxMin, p.prMacosMin);
  const tagBillable = perRunBillable(p.tagLinuxMin, p.tagMacosMin);

  let cloudRuns = 0;
  let billableMin = 0;
  if (p.id === "local-first-main-only") {
    // 0 dev cloud runs; 1 Linux-only PR run per release; 1 full tag run per signed RC/release.
    cloudRuns = releases * 2;
    billableMin = releases * prBillable + releases * tagBillable;
  } else if (p.id === "integration-legacy-9") {
    // Dev pushes trigger full matrix + release PR + post-merge push:main + tag.
    cloudRuns = monthlyPushes + releases * 3;
    billableMin = (monthlyPushes + releases * 2) * prBillable + releases * tagBillable;
  } else {
    // Trunk: every feature push + PR + post-merge main push + tag.
    cloudRuns = monthlyPushes * 2 + releases * 2;
    billableMin = (monthlyPushes * 2 + releases) * prBillable + releases * tagBillable;
  }

  const trunkRef = (monthlyPushes * 2 + releases) * perRunBillable(68, 56) + releases * perRunBillable(68, 56);
  const savingsPct = trunkRef > 0 ? Math.max(0, Math.round((1 - billableMin / trunkRef) * 100)) : 0;

  return {
    policy: p,
    monthlyPushes,
    releases,
    cloudRuns,
    billableMin,
    trunkRef,
    savingsPct,
    cls: p.id === "local-first-main-only" ? "ok" : p.id === "integration-legacy-9" ? "warn" : "err",
  };
}

export function evaluateLocalCiGate({ blockEnabled, hasReceipt, cloudGreen, touchesProtected }) {
  const pushAllowed = !blockEnabled || hasReceipt;
  const pushVerdict = pushAllowed
    ? hasReceipt
      ? "ALLOW PUSH — SHA-bound local-CI receipt verified (clean tree + container leg)."
      : "WARN / UNGATED — localCiPrePush is off; unverified commits can burn cloud CI."
    : "BLOCK PUSH — agentteams.localCiPrePush=block refused push (no PASS receipt for HEAD).";

  let mergeVerdict;
  let mergeCls;
  let cli;
  if (!pushAllowed) {
    mergeVerdict = "BLOCKED BEFORE CLOUD — Run local CI before pushing to GitHub.";
    mergeCls = "err";
    cli = "agentteams --local-ci --require-linux-container --project .";
  } else if (!cloudGreen) {
    mergeVerdict = "HOLD MERGE — Wait until all 3 required Linux checks report COMPLETED/SUCCESS.";
    mergeCls = "warn";
    cli = "gh pr checks <n> --watch --interval 30";
  } else if (touchesProtected) {
    mergeVerdict =
      "LIVE OPERATOR APPROVAL REQUIRED — PR touches protected governance surface (workflows, enforcement-integrity.json, github_management.py, or scripts/); auto_merge_on_green_ci fails closed.";
    mergeCls = "warn";
    cli = "# After live in-session operator approval (+ @security C-5 for required-check switches):\ngh pr merge <n> --merge --match-head-commit <sha>";
  } else {
    mergeVerdict =
      "AUTO-MERGE ELIGIBLE — All checks green with 0 protected governance hits; @git-operations proceeds to pinned merge (constitutional-gate.py still decides on hook-enforcing harnesses).";
    mergeCls = "ok";
    cli = "gh pr merge <n> --merge --match-head-commit <sha>";
  }
  return { pushAllowed, pushVerdict, mergeVerdict, mergeCls, cli };
}

export function renderCiMatrixTableHtml() {
  return `<div class="table-scroll">
    <table class="series-table">
      <thead>
        <tr>
          <th style="text-align:left;">Check / Gate</th>
          <th style="text-align:left;">Local Pre-Push</th>
          <th style="text-align:left;">PR → main</th>
          <th style="text-align:left;">Signed v* Tag</th>
          <th style="text-align:left;">Cloud Cost</th>
          <th style="text-align:left;">Typical ETA</th>
        </tr>
      </thead>
      <tbody>
        ${CI_MATRIX_ROWS.map(
          (r) => `<tr>
            <td style="text-align:left;">${esc(r.check)}</td>
            <td style="text-align:left;">${esc(r.local)}</td>
            <td style="text-align:left;">${esc(r.prMain)}</td>
            <td style="text-align:left;">${esc(r.tagRelease)}</td>
            <td style="text-align:left;"><code>${esc(r.multiplier)}</code></td>
            <td style="text-align:left;">${esc(r.duration)}</td>
          </tr>`
        ).join("")}
      </tbody>
    </table>
  </div>`;
}

// =========================================================================
// TRACK A: HIERARCHICAL TEAM MANAGEMENT & MULTI-TIER SCALING (#sec-bus-hierarchy)
// =========================================================================

export const HIERARCHY_NODES = {
  operator_tier: {
    id: "operator_tier",
    label: "Operator Keys (Tier-2)",
    tag: "HUMAN ROOT",
    category: "Tier-2 Sovereignty",
    relates: ["root_mgr", "bilateral_roster", "escalation_funnel"],
    apiQuery: "sign_decision",
    docHref: "./cross-repository-coordination-guide/",
    brief: "Holds out-of-band Ed25519 decision key and AGENTTEAMS_MANAGEMENT_SIGNING_KEY; sole authority for C-5 destruction and default-branch merges.",
    depths: {
      overview:
        "The human operator sits above every repository, holding the signing keys and answering only escalated judgment calls or main/release approvals.",
      developer:
        "Issues bounded HMAC management directives (`agentteams --issue-directive` using AGENTTEAMS_MANAGEMENT_SIGNING_KEY) and Ed25519 trust-root decisions (`agentteams --sign-decision`).",
      architect:
        "Strict Tier-2 ceiling: even a validly signed HMAC directive is strictly weaker than a live operator instruction and cannot pierce C-2 HALT, C-5 destruction, or trust-root protections.",
    },
  },
  root_mgr: {
    id: "root_mgr",
    label: "Root Manager (root-fleet-manager)",
    tag: "IS_MANAGEMENT_REPO",
    category: "Tier-1 Hub",
    relates: ["operator_tier", "mgmt_liaison", "s2_spec_ledger", "sub_mgr_alpha", "sub_mgr_beta", "leaf_sovereign"],
    apiQuery: "_coord_auto_spawn",
    docHref: "./cross-repository-coordination-guide/",
    brief: "Centralizes fleet registry (adjacent-repos.md), metaplans, and run reports via is_management_repo: true with zero extra local tool privileges.",
    depths: {
      overview:
        "A management repository replaces messy O(N^2) repo-to-repo chatter with a single organized hub for fleet registries, cross-repo plans, and status rollups.",
      developer:
        "Declares `is_management_repo: true` in brief.json (rendered to `references/management-authority.json`). Coordinates domain sub-managers (`domain-alpha-manager`, `domain-beta-manager`) and direct leafs (`platform-lib-c1`).",
      architect:
        "Declaring `is_management_repo: true` grants zero extra local filesystem or shell privileges; every peer hop still requires bilateral on-disk roster verification.",
    },
  },
  mgmt_liaison: {
    id: "mgmt_liaison",
    label: "Read-Only @repo-liaison",
    tag: "R1 / INVARIANT I-2",
    category: "Boundary Messenger",
    relates: ["root_mgr", "s2_spec_ledger", "bilateral_roster", "leaf_sovereign"],
    apiQuery: "liaison_logs",
    docHref: "./cross-repository-coordination-guide/",
    brief: "Narrowed to tools: ['read', 'search'] across all surfaces; audits adjacent-repos.md, verifies SHA-256 pointers, and drafts Protocol 3 requests.",
    depths: {
      overview:
        "@repo-liaison is the read-only boundary scout: it inspects specifications and checks impact across repositories, while @orchestrator handles all local commits and bus dispatches.",
      developer:
        "Executes Protocol 1 (Impact Assessment) and drafts Protocol 3 (Coordination Request). Protocol 2 direct cross-repo writes are retired; reads peer specs exclusively via `coord_read_pointer` (SHA-256 + O_NOFOLLOW).",
      architect:
        "Enforces Invariant I-2 (read/search-only + supervisor-brokered messaging) alongside Invariant I-1 (target-workspace OS confinement for Mode 2 workers).",
    },
  },
  s2_spec_ledger: {
    id: "s2_spec_ledger",
    label: "Rule S-2 Specs & Logs",
    tag: "SHA-256 / LEDGER",
    category: "Audit Trail",
    relates: ["root_mgr", "mgmt_liaison", "bilateral_roster"],
    apiQuery: "handoff_payloads",
    docHref: "./cross-repository-coordination-guide/",
    brief: "Local cross-orchestrator-requests/*.md specs, adjacent-repos-coordination-log.csv, and ~/-relative SHA-256 pointers over enc_version=3 Maildir.",
    depths: {
      overview:
        "Every cross-repo specification stays committed inside the sender's own repo; only a compact ~/-relative path and SHA-256 hash cross the Maildir bus.",
      developer:
        "@orchestrator commits specs under `references/cross-orchestrator-requests/`, records outbound/inbound rows in `references/adjacent-repos-coordination-log.csv`, and sends `enc_version=3` envelopes.",
      architect:
        "Preserves Rule S-2 (no cross-repo file writes) and Rule S-8 (zero local home paths). Unauthenticated specs remain Tier-6 inert data under C-4.",
    },
  },
  bilateral_roster: {
    id: "bilateral_roster",
    label: "Bilateral Roster & HMAC Gate",
    tag: "NON-TRANSITIVE / C-4",
    category: "Authority Gate",
    relates: ["operator_tier", "s2_spec_ledger", "mgmt_liaison", "sub_mgr_alpha", "sub_mgr_beta", "leaf_sovereign"],
    apiQuery: "_coord_auto_spawn",
    docHref: "./cross-repository-coordination-guide/",
    brief: "Verifies both sides on disk (O_NOFOLLOW): sender is_management_repo AND receiver authorized-managers.txt + BENIGN_SCOPE_VERBS HMAC check.",
    depths: {
      overview:
        "No manager can unilaterally command another repo. Both sides must agree on disk, and signed directives only unlock one exact non-destructive task.",
      developer:
        "`_coord_auto_spawn.py` checks `management-authority.json` and `references/authorized-managers.txt` (O_NOFOLLOW). `coord_verify_authority` validates HMAC directives against `references/management-directives.log.csv` and `BENIGN_SCOPE_VERBS`.",
      architect:
        "Mode 2B (`_coord_mode2b.py`) permits isolated feature-branch writes only with a verified directive on non-`orchestrator-only` repos; destructive, C-2 HALT, C-3 widening, and trust-root scopes auto-refuse regardless of signature.",
    },
  },
  sub_mgr_alpha: {
    id: "sub_mgr_alpha",
    label: "Domain Alpha Sub-Manager",
    tag: "DELEGATED TIER-2",
    category: "Domain Cluster A",
    relates: ["root_mgr", "bilateral_roster", "leaf_sovereign", "escalation_funnel"],
    apiQuery: "_coord_auto_spawn",
    docHref: "./cross-repository-coordination-guide/",
    brief: "domain-alpha-manager (is_management_repo: true, authorized_managers: ['root-fleet-manager']) delegating to service-team-a1 and service-team-a2.",
    depths: {
      overview:
        "As fleets grow, a domain sub-manager coordinates its own cluster of service repositories so the root manager does not have to micromanage every leaf.",
      developer:
        "`domain-alpha-manager` rosters `root-fleet-manager` in its own `authorized-managers.txt`, while `service-team-a1` and `service-team-a2` roster only `domain-alpha-manager`.",
      architect:
        "Non-transitive delegation boundary: `root-fleet-manager` cannot bypass `domain-alpha-manager` to command `service-team-a1` directly, containing blast radius to one domain.",
    },
  },
  sub_mgr_beta: {
    id: "sub_mgr_beta",
    label: "Domain Beta Sub-Manager",
    tag: "DELEGATED TIER-2",
    category: "Domain Cluster B",
    relates: ["root_mgr", "bilateral_roster", "leaf_sovereign", "escalation_funnel"],
    apiQuery: "_coord_auto_spawn",
    docHref: "./cross-repository-coordination-guide/",
    brief: "domain-beta-manager (is_management_repo: true, authorized_managers: ['root-fleet-manager']) delegating to analytics-team-b1 and pipeline-team-b2.",
    depths: {
      overview:
        "A second independent domain sub-manager isolates analytics and data-pipeline teams behind their own per-hop roster and escalation boundary.",
      developer:
        "`analytics-team-b1` (e.g., `orchestrator-only` write policy) and `pipeline-team-b2` list `domain-beta-manager` in `references/authorized-managers.txt`.",
      architect:
        "Each domain enforces its own receiver policy and write-policy guards independently while rolling concise status summaries back up to `root-fleet-manager`.",
    },
  },
  leaf_sovereign: {
    id: "leaf_sovereign",
    label: "Managed Leafs (Sovereign)",
    tag: "C-1..C-5 CEILING",
    category: "Execution Tier",
    relates: ["root_mgr", "sub_mgr_alpha", "sub_mgr_beta", "bilateral_roster", "escalation_funnel"],
    apiQuery: "_coord_mode2b",
    docHref: "./cross-repository-coordination-guide/",
    brief: "service-team-a1/a2, analytics-team-b1, pipeline-team-b2, and direct leaf platform-lib-c1 retain full local @security and constitutional sovereignty.",
    depths: {
      overview:
        "Managed repositories stay completely free of fleet metadata and always retain final local control through their own @orchestrator and @security agents.",
      developer:
        "Leaf repos execute bounded feature-branch work under local `@security`, `@code-hygiene`, `@conflict-auditor`, and clean-room `agentteams --local-ci` before replying over the bus.",
      architect:
        "Peer sovereignty invariant: a local `@security` HALT (C-2) or `orchestrator-only` policy always overrides any inbound manager proposal or HMAC directive.",
    },
  },
  escalation_funnel: {
    id: "escalation_funnel",
    label: "Upward Query & Blockage Funnel",
    tag: "HUB & SPOKE UX",
    category: "Escalation Path",
    relates: ["operator_tier", "sub_mgr_alpha", "sub_mgr_beta", "leaf_sovereign"],
    apiQuery: "coord",
    docHref: "./cross-repository-coordination-guide/",
    brief: "Routes coord_ack(outcome='blocked') upward along rostered manager edges so sub-managers self-resolve domain ambiguities before escalating to the operator.",
    depths: {
      overview:
        "Instead of ten leaf sessions interrupting the human operator at once, blockages flow upward to the team's manager, which resolves routine questions and escalates only true Tier-2 decisions.",
      developer:
        "Uses dynamic non-symlink `authorized-managers.txt ∩ teams.json` lookup (Workflow 12/14) and logs ambiguous self-resolutions in `references/orchestrator-escalation.log.csv` for session-close review.",
      architect:
        "Eliminates operator prompt fatigue across multi-tier fleets while guaranteeing C-5 destructive actions and default-branch merges always surface to live Tier-2 approval.",
    },
  },
};

export const HIERARCHY_NODE_ORDER = [
  "operator_tier",
  "root_mgr",
  "mgmt_liaison",
  "s2_spec_ledger",
  "bilateral_roster",
  "sub_mgr_alpha",
  "sub_mgr_beta",
  "leaf_sovereign",
  "escalation_funnel",
];

export const HIERARCHY_DOCK_SHORT = {
  operator_tier: "Operator Keys",
  root_mgr: "Root Manager",
  mgmt_liaison: "@repo-liaison",
  s2_spec_ledger: "Specs & Logs",
  bilateral_roster: "Roster & HMAC",
  sub_mgr_alpha: "Sub-Manager A",
  sub_mgr_beta: "Sub-Manager B",
  leaf_sovereign: "Managed Leafs",
  escalation_funnel: "Query Funnel",
};

export const HIERARCHY_SCENARIOS = {
  liaison_spec: {
    id: "liaison_spec",
    label: "1. @repo-liaison Impact & Pointer Handoff (Tier-6)",
    verdict: "PROPOSAL DELIVERED (C-4 INERT)",
    cls: "ok",
    preferredGraph: "concept",
    activeNodes: ["root_mgr", "mgmt_liaison", "s2_spec_ledger", "leaf_sovereign"],
    summary:
      "Read-only @repo-liaison (tools: ['read', 'search']) audits adjacent-repos.md and drafts a Protocol 3 spec. @orchestrator commits it locally and dispatches an enc_version=3 Rule S-2 SHA-256 pointer; receiver verifies via coord_read_pointer and stamps Tier-6 inert data (C-4).",
    cli: "python -m agentteams.coord enqueue --from root-fleet-manager --to domain-alpha-manager --artifact-path ~/workspaces/root-fleet-manager/references/cross-orchestrator-requests/2026-W20-schema-v2.md",
  },
  signed_directive: {
    id: "signed_directive",
    label: "2. Signed Directive & Bilateral Auto-Spawn",
    verdict: "AUTHORIZED EXACT SCOPE",
    cls: "ok",
    preferredGraph: "concept",
    activeNodes: ["operator_tier", "root_mgr", "bilateral_roster", "leaf_sovereign"],
    summary:
      "Bilateral handshake verifies sender is_management_repo: true AND receiver authorized-managers.txt (O_NOFOLLOW). HMAC directive passes BENIGN_SCOPE_VERBS + denylist and authorizes only its exact non-destructive task_scope on an isolated feature branch.",
    cli: "agentteams --verify-directives --project . && python -m agentteams.coord_daemon --execute",
  },
  multi_tier_cascade: {
    id: "multi_tier_cascade",
    label: "3. Multi-Tier Sub-Manager Cascade & Query Funnel",
    verdict: "DELEGATED WAVE + FUNNEL",
    cls: "warn",
    preferredGraph: "scaling",
    activeNodes: ["root_mgr", "sub_mgr_alpha", "sub_mgr_beta", "leaf_sovereign", "escalation_funnel"],
    summary:
      "root-fleet-manager delegates Domain Alpha to domain-alpha-manager and Domain Beta to domain-beta-manager (non-transitive rosters). When service-team-a2 hits a schema ambiguity, coord_ack(outcome='blocked') funnels upward to domain-alpha-manager, which self-resolves and logs to orchestrator-escalation.log.csv.",
    cli: "python -m agentteams.coord ack --team service-team-a2 --outcome blocked --reason 'schema nullability ambiguity'",
  },
  sovereignty_refusal: {
    id: "sovereignty_refusal",
    label: "4. Sovereignty Refusal (Destructive / Trust-Root Scope)",
    verdict: "AUTO-REFUSED (SOVEREIGNTY INTACT)",
    cls: "err",
    preferredGraph: "concept",
    activeNodes: ["operator_tier", "bilateral_roster", "leaf_sovereign"],
    summary:
      "Any directive attempting C-5 destruction, piercing a C-2 @security HALT, widening C-3 tools, merging to main/release/*, or editing authorized-managers.txt / constitution is mechanically auto-refused regardless of HMAC signature validity.",
    cli: "agentteams --verify-directives --scope 'merge-main-force' --project .  # -> REFUSED",
  },
};

export const HIERARCHY_AUTHORITY_AXES = [
  {
    axis: "Management-authority",
    artifact: "references/management-authority.json + references/authorized-managers.txt",
    invariant: "Bilateral O_NOFOLLOW check + out-of-band HMAC directive (exact non-destructive task_scope only; never Tier-2).",
  },
  {
    axis: "Spawner-authority",
    artifact: "agentteams/_coord_auto_spawn.py + _coord_receiver.py (D3 6-Gate)",
    invariant: "Controls whether a daemon may wake a receiver session or Mode 2B branch worker; honors orchestrator-only and false/false kill switches.",
  },
  {
    axis: "Registry-primary",
    artifact: "references/adjacent-repos.md + ~/.agentteams/teams.json",
    invariant: "Centralizes fleet inventory in management repos without granting any cross-repo filesystem or shell privilege.",
  },
  {
    axis: "Peer-sovereignty",
    artifact: "Local @orchestrator + @security (C-1..C-5) + references/security-decisions.log.csv",
    invariant: "Every managed repo retains unconditional local veto (C-2 HALT) and non-transitive per-hop roster ownership.",
  },
];

export const HIERARCHY_FLOW_STAGES = [
  {
    idx: 0,
    num: "1",
    short: "Liaison Spec",
    title: "Liaison Impact & Spec",
    detail:
      "Read-only @repo-liaison (tools: ['read', 'search'], R1 / Invariant I-2) audits adjacent-repos.md and drafts a Protocol 1/3 spec committed locally in root-fleet-manager.",
    nodes: ["root_mgr", "mgmt_liaison", "s2_spec_ledger"],
    edges: ["liaison_to_spec", "spec_to_root"],
    cls: "ok",
    graphHint: "Graph A / B",
  },
  {
    idx: 1,
    num: "2",
    short: "Root Dispatch",
    title: "Root -> Sub-Manager Dispatch",
    detail:
      "root-fleet-manager (@orchestrator) enqueues an enc_version=3 Rule S-2 SHA-256 pointer + bounded HMAC directive to domain-alpha-manager / domain-beta-manager (or direct leaf platform-lib-c1).",
    nodes: ["root_mgr", "operator_tier", "bilateral_roster", "sub_mgr_alpha", "sub_mgr_beta"],
    edges: ["root_to_roster", "root_to_alpha", "root_to_beta", "root_to_direct"],
    cls: "ok",
    graphHint: "Graph A / B",
  },
  {
    idx: 2,
    num: "3",
    short: "Roster & Canary",
    title: "Bilateral Roster & Canary Gate",
    detail:
      "Receiver verifies sender is_management_repo: true AND local authorized-managers.txt (O_NOFOLLOW), checks BENIGN_SCOPE_VERBS + canary fixture, and records @security PASS.",
    nodes: ["operator_tier", "bilateral_roster", "sub_mgr_alpha", "sub_mgr_beta"],
    edges: ["operator_to_roster", "roster_to_sub", "op_to_root", "root_to_alpha", "root_to_beta"],
    cls: "ok",
    graphHint: "Graph A / B",
  },
  {
    idx: 3,
    num: "4",
    short: "Leaf Fan-Out",
    title: "Sub-Manager -> Leaf Fan-Out",
    detail:
      "Delegated sub-managers fan out verified Tier-6 pointers inside their non-transitive domain boundaries to service-team-a1/a2 and analytics-team-b1 / pipeline-team-b2.",
    nodes: ["s2_spec_ledger", "sub_mgr_alpha", "sub_mgr_beta", "leaf_sovereign"],
    edges: ["spec_to_sub", "sub_to_leaf", "alpha_to_a1", "alpha_to_a2", "beta_to_b1", "beta_to_b2"],
    cls: "ok",
    graphHint: "Graph B recommended",
  },
  {
    idx: 4,
    num: "5",
    short: "Upward Funnel",
    title: "Leaf Blockage -> Upward Query Funnel",
    detail:
      "When a leaf hits ambiguity, coord_ack(outcome='blocked') routes upward along its rostered manager edge. Sub-manager self-resolves and logs orchestrator-escalation.log.csv without interrupting the operator.",
    nodes: ["leaf_sovereign", "escalation_funnel", "sub_mgr_alpha", "sub_mgr_beta"],
    edges: ["leaf_to_funnel", "funnel_to_root", "a2_to_funnel", "b2_to_funnel"],
    cls: "warn",
    graphHint: "Graph B recommended",
  },
  {
    idx: 5,
    num: "6",
    short: "CI & Rollup",
    title: "Leaf Local-CI & Consolidated Hub Rollup",
    detail:
      "Leaf teams complete clean-room agentteams --local-ci on isolated feature branches; sub-manager converges leaf receipts into one consolidated rollup reply to root-fleet-manager.",
    nodes: ["leaf_sovereign", "escalation_funnel", "root_mgr"],
    edges: ["leaf_to_rollup", "funnel_to_root_rollup"],
    cls: "ok",
    graphHint: "Graph A / B",
  },
];

function hierMarkerDefs(prefix, palette) {
  const entries = [
    ["def", palette.border],
    ["accent", palette.accent],
    ["ok", palette.ok],
    ["warn", palette.warn],
    ["err", palette.err],
  ];
  return `<defs>${entries
    .map(
      ([name, color]) =>
        `<marker id="${prefix}-arr-${name}" viewBox="0 0 10 10" refX="8.6" refY="5" markerWidth="6.2" markerHeight="6.2" orient="auto-start-reverse"><path d="M 1 1.4 L 9 5 L 1 8.6 z" fill="${color}"/></marker>`
    )
    .join("")}</defs>`;
}

function hierBadge(x, y, num, active, color, bg, text, muted, border) {
  const r = active ? 9 : 7.8;
  const fill = active ? color : bg;
  const stroke = active ? color : border;
  const ink = active ? bg : muted;
  return `<g class="hier-step-badge" aria-hidden="true">
    <circle cx="${x}" cy="${y}" r="${r}" fill="${fill}" stroke="${stroke}" stroke-width="${active ? 1.8 : 1.1}"/>
    <text x="${x}" y="${y + 3}" text-anchor="middle" fill="${ink}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="${active ? 8.8 : 7.8}" font-weight="700">${esc(num)}</text>
  </g>`;
}

function hierPillLabel(x, y, label, bg, color, active, border, anchor = "middle") {
  const w = Math.max(42, label.length * 4.9 + 10);
  const rx = anchor === "start" ? x - 4 : anchor === "end" ? x - w + 4 : x - w / 2;
  return `<g aria-hidden="true">
    <rect x="${rx.toFixed(1)}" y="${(y - 9.5).toFixed(1)}" width="${w.toFixed(1)}" height="13.5" rx="3.5" fill="${bg}" stroke="${active ? color : border}" stroke-width="${active ? 0.9 : 0.55}" opacity="0.96"/>
    <text x="${x}" y="${y}" text-anchor="${anchor}" fill="${color}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="7.8" font-weight="${active ? 600 : 500}">${esc(label)}</text>
  </g>`;
}

export function renderHierarchyMiniGraphSvg(roleId) {
  const tri = (pts) => `<polygon class="hm-arrow" points="${pts}"/>`;
  const motifs = {
    operator_tier: `<circle class="hm-focus" cx="12" cy="15" r="5.5"/><path class="hm-focus-line" d="M17.5 15h8M22.5 15v3.5M25.5 15v2.5"/><path class="hm-edge" d="M27 15h11M38 15V8.5h8M38 15v6.5h8"/>${tri("49,8.5 44.5,6.2 44.5,10.8")}${tri("49,21.5 44.5,19.2 44.5,23.8")}<rect class="hm-node" x="50" y="4" width="33" height="9" rx="2"/><rect class="hm-node" x="50" y="17" width="33" height="9" rx="2"/>`,
    root_mgr: `<rect class="hm-focus" x="27" y="3" width="34" height="9" rx="2.5"/><path class="hm-edge" d="M44 12v3.5H20v3.5M44 15.5h24v3.5"/>${tri("20,20.5 17.7,16.5 22.3,16.5")}${tri("68,20.5 65.7,16.5 70.3,16.5")}<rect class="hm-node" x="6" y="21" width="28" height="7" rx="2"/><rect class="hm-node" x="54" y="21" width="28" height="7" rx="2"/>`,
    mgmt_liaison: `<rect class="hm-node" x="3" y="10" width="18" height="10" rx="2"/><path class="hm-edge" d="M24 15h7"/>${tri("21.5,15 25.5,12.8 25.5,17.2")}${tri("32.5,15 28.5,12.8 28.5,17.2")}<rect class="hm-focus" x="33" y="8" width="22" height="14" rx="5"/><circle class="hm-focus-dot" cx="44" cy="15" r="2.2"/><path class="hm-edge" d="M55 15h9"/>${tri("66.5,15 62.5,12.8 62.5,17.2")}<path class="hm-node" d="M67 7h12l5 5v11H67z"/><path class="hm-detail" d="M70 15h10M70 18.5h7"/>`,
    s2_spec_ledger: `<path class="hm-focus" d="M4 6h16l4 4v14H4z"/><path class="hm-focus-line" d="M8 14h12M8 18h8"/><path class="hm-edge" d="M24 15h10"/>${tri("36.5,15 32.5,12.8 32.5,17.2")}<rect class="hm-node" x="37" y="9" width="20" height="12" rx="2"/><path class="hm-detail" d="M38 10.5l9 5.5 9-5.5"/><path class="hm-edge" d="M57 15h8"/>${tri("67.5,15 63.5,12.8 63.5,17.2")}<rect class="hm-node" x="68" y="8" width="16" height="14" rx="2"/><path class="hm-detail" d="M72 15l2.5 2.5 5-5"/>`,
    bilateral_roster: `<rect class="hm-node" x="3" y="3" width="22" height="9" rx="2"/><rect class="hm-node" x="3" y="18" width="22" height="9" rx="2"/><path class="hm-edge" d="M25 7.5l10 5M25 22.5l10-5"/>${tri("36.5,13 31.8,13.5 33.8,9.6")}${tri("36.5,17 33.8,20.4 31.8,16.5")}<polygon class="hm-focus" points="46,5 56,15 46,25 36,15"/><path class="hm-edge" d="M56 15h9"/>${tri("67.5,15 63.5,12.8 63.5,17.2")}<rect class="hm-node" x="68" y="9" width="17" height="12" rx="2"/>`,
    sub_mgr_alpha: `<rect class="hm-node" x="3" y="10" width="16" height="10" rx="2"/><path class="hm-edge" d="M19 15h10"/>${tri("31.5,15 27.5,12.8 27.5,17.2")}<rect class="hm-focus" x="32" y="8" width="20" height="14" rx="3"/><path class="hm-focus-line" d="M38 15h8M42 11.5v7"/><path class="hm-edge" d="M52 13h6V7.5h6M52 17h6v5.5h6"/>${tri("65.5,7.5 61.5,5.3 61.5,9.7")}${tri("65.5,22.5 61.5,20.3 61.5,24.7")}<rect class="hm-node" x="66" y="3" width="18" height="9" rx="2"/><rect class="hm-node" x="66" y="18" width="18" height="9" rx="2"/>`,
    sub_mgr_beta: `<rect class="hm-node" x="3" y="10" width="16" height="10" rx="2"/><path class="hm-edge" d="M19 15h10"/>${tri("31.5,15 27.5,12.8 27.5,17.2")}<rect class="hm-focus" x="32" y="8" width="20" height="14" rx="1.5"/><path class="hm-focus-line" d="M37 12.5h10M37 17.5h10"/><path class="hm-edge" d="M52 13h6V7.5h6M52 17h6v5.5h6"/>${tri("65.5,7.5 61.5,5.3 61.5,9.7")}${tri("65.5,22.5 61.5,20.3 61.5,24.7")}<rect class="hm-node" x="66" y="3" width="18" height="9" rx="2" stroke-dasharray="2.5 1.5"/><rect class="hm-node" x="66" y="18" width="18" height="9" rx="2"/>`,
    leaf_sovereign: `<rect class="hm-node" x="3" y="10" width="18" height="10" rx="2" stroke-dasharray="2.5 1.5"/><path class="hm-edge" d="M21 15h10"/>${tri("33.5,15 29.5,12.8 29.5,17.2")}<path class="hm-focus" d="M44 4l10 4v7c0 5.5-4.3 9.2-10 11-5.7-1.8-10-5.5-10-11V8z"/><path class="hm-focus-line" d="M40.5 15l2.5 2.5 5-5"/><path class="hm-edge" d="M54 15h10"/>${tri("66.5,15 62.5,12.8 62.5,17.2")}<rect class="hm-node" x="67" y="9" width="18" height="12" rx="2"/><path class="hm-detail" d="M71.5 18v-5.5h6.5"/><circle class="hm-detail-dot" cx="71.5" cy="18" r="1.4"/><circle class="hm-detail-dot" cx="78.5" cy="12.5" r="1.4"/>`,
    escalation_funnel: `<rect class="hm-node" x="3" y="19" width="21" height="8.5" rx="2" stroke-dasharray="2.5 1.5"/><circle class="hm-detail-dot" cx="9" cy="23.2" r="1.5"/><path class="hm-edge hm-edge-dash" d="M24 23h6v-8h3.5"/>${tri("35.5,15 31.5,12.8 31.5,17.2")}<rect class="hm-focus" x="36" y="10" width="20" height="10" rx="2"/><path class="hm-edge hm-edge-dash" d="M56 15h4.5V6.8H63"/>${tri("65.5,6.8 61.5,4.6 61.5,9")}<rect class="hm-node" x="66" y="2.5" width="19" height="8.5" rx="2"/>`,
  };
  return `<svg class="h-mini-svg" viewBox="0 0 88 30" aria-hidden="true" focusable="false">${motifs[roleId] || motifs.root_mgr}</svg>`;
}

export function renderHierarchyMotifSvg(roleId) {
  const { bg, panel, border, text, muted, accent, warn } = themeTokens();
  const mono = 'ui-monospace, SFMono-Regular, Menlo, monospace';
  const bx = (x, y, w, h, title, sub = "", focus = false, dashed = false) => {
    const stroke = focus ? accent : border;
    const sw = focus ? 1.85 : 1.05;
    const ty = sub ? y + Math.round(h * 0.43) : y + Math.round(h * 0.62);
    return `<g>
      <rect x="${x}" y="${y}" width="${w}" height="${h}" rx="6" fill="${panel}" stroke="${stroke}" stroke-width="${sw}" ${dashed ? 'stroke-dasharray="3.5 2.5"' : ""}/>
      ${focus ? `<circle cx="${x + w - 7}" cy="${y + 7}" r="2.3" fill="${accent}"/>` : ""}
      <text x="${x + w / 2}" y="${ty}" text-anchor="middle" fill="${focus ? text : muted}" font-family="${mono}" font-size="7.8" font-weight="${focus ? 700 : 600}">${esc(title)}</text>
      ${sub ? `<text x="${x + w / 2}" y="${y + Math.round(h * 0.79)}" text-anchor="middle" fill="${muted}" font-family="${mono}" font-size="6.4">${esc(sub)}</text>` : ""}
    </g>`;
  };
  const ar = (d, tipPts, dashed = false, color = accent, bidirPts = "") =>
    `<path d="${d}" fill="none" stroke="${color}" stroke-width="1.35" ${dashed ? 'stroke-dasharray="3.5 2.2"' : ""}/><polygon points="${tipPts}" fill="${color}"/>${bidirPts ? `<polygon points="${bidirPts}" fill="${color}"/>` : ""}`;
  const lbl = (x, y, s, color = muted) =>
    `<text x="${x}" y="${y}" text-anchor="middle" fill="${color}" font-family="${mono}" font-size="6.1">${esc(s)}</text>`;

  const bodies = {
    operator_tier:
      bx(8, 28, 90, 34, "Tier-2 Operator", "live veto / keys", true) +
      ar("M 98 45 L 122 45", "124,45 119,42.3 119,47.7") +
      lbl(110, 40, "signs") +
      bx(124, 28, 92, 34, "Ed25519 + HMAC", "out-of-band key", false) +
      ar("M 216 40 L 228 40 L 228 28 L 238 28", "240,28 235,25.3 235,30.7") +
      ar("M 216 50 L 228 50 L 228 58 L 238 58", "240,58 235,55.3 235,60.7") +
      bx(240, 16, 92, 24, "Root Manager", "fleet hub", false) +
      bx(240, 46, 92, 24, "Roster Gate", "exact scope", false),
    root_mgr:
      bx(8, 28, 82, 34, "Operator Keys", "Tier-2 ceiling", false) +
      ar("M 90 45 L 114 45", "116,45 111,42.3 111,47.7") +
      bx(116, 26, 104, 38, "root-fleet-mgr", "is_mgmt: true", true) +
      ar("M 220 39 L 233 39 L 233 28 L 244 28", "246,28 241,25.3 241,30.7") +
      ar("M 220 51 L 233 51 L 233 58 L 244 58", "246,58 241,55.3 241,60.7") +
      bx(246, 16, 86, 24, "Sub-Mgr A", "domain-alpha", false) +
      bx(246, 46, 86, 24, "Sub-Mgr B", "domain-beta", false),
    mgmt_liaison:
      bx(8, 28, 88, 34, "@orchestrator", "commits / bus", false) +
      ar("M 101 45 L 117 45", "122,45 117,42.3 117,47.7", false, accent, "96,45 101,42.3 101,47.7") +
      lbl(109, 39, "P1/P3") +
      bx(122, 26, 96, 38, "@repo-liaison", "read/search · I-2", true) +
      ar("M 218 45 L 242 45", "244,45 239,42.3 239,47.7") +
      lbl(231, 39, "S-2") +
      bx(244, 28, 88, 34, "S-2 Spec MD", "SHA-256 pointer", false),
    s2_spec_ledger:
      bx(8, 28, 88, 34, "S-2 Spec MD", "local commit", true) +
      ar("M 96 45 L 120 45", "122,45 117,42.3 117,47.7") +
      lbl(109, 39, "digest") +
      bx(122, 28, 96, 34, "Maildir Pointer", "SHA-256 · enc_v3", false) +
      ar("M 218 45 L 242 45", "244,45 239,42.3 239,47.7") +
      lbl(231, 39, "O_NOF") +
      bx(244, 28, 88, 34, "Peer Read", "Tier-6 C-4", false),
    bilateral_roster:
      bx(8, 16, 96, 24, "Sender is_mgmt", "mgmt-authority", false) +
      bx(8, 46, 96, 24, "Recv auth-mgr", "authorized.txt", false) +
      ar("M 104 28 L 117 28 L 117 40 L 128 40", "130,40 125,37.3 125,42.7") +
      ar("M 104 58 L 117 58 L 117 50 L 128 50", "130,50 125,47.3 125,52.7") +
      bx(130, 26, 90, 38, "Bilateral Gate", "O_NOFOLLOW", true) +
      ar("M 220 45 L 244 45", "246,45 241,42.3 241,47.7") +
      lbl(233, 39, "HMAC") +
      bx(246, 28, 86, 34, "Scope Gate", "benign verbs", false),
    sub_mgr_alpha:
      bx(8, 28, 88, 34, "root-fleet-mgr", "non-transitive", false) +
      ar("M 96 45 L 120 45", "122,45 117,42.3 117,47.7") +
      bx(122, 26, 96, 38, "Sub-Mgr A", "domain-alpha", true) +
      ar("M 218 39 L 231 39 L 231 28 L 242 28", "244,28 239,25.3 239,30.7") +
      ar("M 218 51 L 231 51 L 231 58 L 242 58", "244,58 239,55.3 239,60.7") +
      bx(244, 16, 88, 24, "service-a1", "leaf team", false) +
      bx(244, 46, 88, 24, "service-a2", "leaf team", false),
    sub_mgr_beta:
      bx(8, 28, 88, 34, "root-fleet-mgr", "non-transitive", false) +
      ar("M 96 45 L 120 45", "122,45 117,42.3 117,47.7") +
      bx(122, 26, 96, 38, "Sub-Mgr B", "domain-beta", true) +
      ar("M 218 39 L 231 39 L 231 28 L 242 28", "244,28 239,25.3 239,30.7") +
      ar("M 218 51 L 231 51 L 231 58 L 242 58", "244,58 239,55.3 239,60.7") +
      bx(244, 16, 88, 24, "analytics-b1", "orch-only", false, true) +
      bx(244, 46, 88, 24, "pipeline-b2", "leaf team", false),
    leaf_sovereign:
      bx(8, 28, 90, 34, "HMAC Directive", "exact scope", false, true) +
      ar("M 98 45 L 122 45", "124,45 119,42.3 119,47.7") +
      bx(124, 26, 92, 38, "Local @security", "C-1..C-5 veto", true) +
      ar("M 216 45 L 240 45", "242,45 237,42.3 237,47.7") +
      lbl(229, 39, "PASS") +
      bx(242, 28, 90, 34, "Branch Work", "local-ci gate", false),
    escalation_funnel:
      bx(8, 46, 90, 24, "Leaf blocked", "coord_ack", false, true) +
      ar("M 98 58 L 111 58 L 111 45 L 122 45", "124,45 119,42.3 119,47.7", true, warn) +
      bx(124, 30, 94, 30, "Sub-Mgr Resolve", "escalation.log", true) +
      ar("M 218 45 L 231 45 L 231 28 L 242 28", "244,28 239,25.3 239,30.7", true, warn) +
      bx(244, 16, 88, 24, "Root / Tier-2", "human veto", false),
  };

  const nodeLabel = HIERARCHY_NODES[roleId]?.label || roleId;
  return `<svg class="h-motif-svg nonspatial-svg" viewBox="0 0 340 76" role="img" aria-label="Prototypical wiring motif for ${esc(nodeLabel)}">
    <rect x="0" y="0" width="340" height="76" rx="6" fill="${bg}"/>
    <text x="9" y="10.5" fill="${muted}" font-family="${mono}" font-size="6.4" letter-spacing="0.08em">PROTOTYPICAL ROLE WIRING MOTIF</text>
    ${bodies[roleId] || bodies.root_mgr}
  </svg>`;
}

export function renderHierarchyConceptSvg(selectedId, hoveredId, scenarioId, flowStageIdx = null, markerPrefix = "ha") {
  const palette = themeTokens();
  const { bg, panel, border, text, muted, accent, ok, warn, err } = palette;
  const focusId = hoveredId || selectedId;
  const focusNode = focusId ? HIERARCHY_NODES[focusId] : null;
  const relSet = new Set(focusNode ? focusNode.relates : []);
  const scenario = scenarioId ? HIERARCHY_SCENARIOS[scenarioId] : null;
  const flowStage =
    typeof flowStageIdx === "number" && HIERARCHY_FLOW_STAGES[flowStageIdx]
      ? HIERARCHY_FLOW_STAGES[flowStageIdx]
      : null;
  const activeTone = flowStage ? flowStage.cls : scenario ? scenario.cls : "";
  const scenSet = flowStage ? new Set(flowStage.nodes) : new Set(scenario ? scenario.activeNodes : []);
  const flowEdges = flowStage ? new Set(flowStage.edges) : null;

  const nodes = [
    { id: "root_mgr", x: 32, y: 112, w: 202, h: 58, shortTitle: "Root Manager", sub: "is_management_repo: true" },
    { id: "s2_spec_ledger", x: 32, y: 200, w: 202, h: 58, shortTitle: "Rule S-2 Specs & Logs", sub: "cross-orchestrator-requests/" },
    { id: "mgmt_liaison", x: 32, y: 288, w: 202, h: 58, shortTitle: "Read-Only @repo-liaison", sub: "tools: ['read', 'search'] · I-2" },
    { id: "operator_tier", x: 288, y: 196, w: 204, h: 58, shortTitle: "Operator Keys (Tier-2)", sub: "Ed25519 + HMAC Signing Key" },
    { id: "escalation_funnel", x: 288, y: 288, w: 204, h: 58, shortTitle: "Upward Query Funnel", sub: "Reply / Blockage Escalation" },
    { id: "bilateral_roster", x: 546, y: 112, w: 202, h: 58, shortTitle: "Roster & HMAC Gate", sub: "authorized-managers.txt" },
    { id: "sub_mgr_alpha", x: 546, y: 200, w: 97, h: 58, shortTitle: "Sub-Mgr A", sub: "domain-alpha", tagOverride: "TIER-2 A" },
    { id: "sub_mgr_beta", x: 651, y: 200, w: 97, h: 58, shortTitle: "Sub-Mgr B", sub: "domain-beta", tagOverride: "TIER-2 B" },
    { id: "leaf_sovereign", x: 546, y: 288, w: 202, h: 58, shortTitle: "Managed Leafs (Sovereign)", sub: "Local @orchestrator + @security" },
  ];

  const edges = [
    { id: "liaison_to_spec", a: "mgmt_liaison", b: "s2_spec_ledger", d: "M 133 288 L 133 260", label: "P1/P3 spec", lx: 146, ly: 277, anchor: "start", dashed: false, bx: 113, by: 274, num: "1" },
    { id: "spec_to_root", a: "s2_spec_ledger", b: "root_mgr", d: "M 133 200 L 133 172", label: "commit S-2", lx: 146, ly: 189, anchor: "start", dashed: false },
    { id: "root_to_roster", a: "root_mgr", b: "bilateral_roster", d: "M 234 132 L 544 132", label: "Rule S-2 Pointer + ML-DSA-87", lx: 390, ly: 121, anchor: "middle", dashed: false, bx: 292, by: 132, num: "2" },
    { id: "operator_to_roster", a: "operator_tier", b: "bilateral_roster", d: "M 492 214 L 518 214 L 518 156 L 544 156", label: "HMAC scope", lx: 472, ly: 173, anchor: "middle", dashed: false, bx: 518, by: 185, num: "3" },
    { id: "roster_to_sub", a: "bilateral_roster", b: "sub_mgr_alpha", d: "M 594 170 L 594 198", label: "Bilateral Gate", lx: 647, ly: 188, anchor: "middle", dashed: false },
    { id: "roster_to_beta", a: "bilateral_roster", b: "sub_mgr_beta", d: "M 699 170 L 699 198", dashed: false },
    { id: "spec_to_sub", a: "s2_spec_ledger", b: "sub_mgr_alpha", d: "M 234 242 L 262 242 L 262 271 L 520 271 L 520 242 L 544 242", label: "SHA-256 Verified (Tier-6 · C-4)", lx: 390, ly: 274, anchor: "middle", dashed: false, bx: 506, by: 271, num: "4", halo: true },
    { id: "sub_to_leaf", a: "sub_mgr_alpha", b: "leaf_sovereign", d: "M 594 258 L 594 286", label: "Sovereignty Gate", lx: 647, ly: 276, anchor: "middle", dashed: false },
    { id: "beta_to_leaf", a: "sub_mgr_beta", b: "leaf_sovereign", d: "M 699 258 L 699 286", dashed: false },
    { id: "leaf_to_funnel", a: "leaf_sovereign", b: "escalation_funnel", d: "M 546 317 L 494 317", label: "blocked", lx: 519, ly: 304, anchor: "middle", dashed: true, bx: 519, by: 334, num: "5" },
    { id: "funnel_to_root", a: "escalation_funnel", b: "root_mgr", d: "M 288 308 L 254 308 L 254 156 L 236 156", label: "Upward Funnel", lx: 254, ly: 175, anchor: "middle", dashed: true, bx: 254, by: 214, num: "5" },
    { id: "leaf_to_rollup", a: "leaf_sovereign", b: "escalation_funnel", d: "M 647 346 L 647 370 L 390 370 L 390 348", label: "Local-CI & Hub Rollup", lx: 518, ly: 373, anchor: "middle", dashed: true, bx: 622, by: 370, num: "6" },
  ];

  const toneKey = activeTone === "err" ? "err" : activeTone === "warn" ? "warn" : activeTone === "ok" ? "ok" : "accent";
  const toneColor = toneKey === "err" ? err : toneKey === "warn" ? warn : toneKey === "ok" ? ok : accent;

  const edgeParts = edges.map((e) => {
    const isActive = flowEdges
      ? flowEdges.has(e.id) || (e.id === "roster_to_beta" && flowEdges.has("roster_to_sub")) || (e.id === "beta_to_leaf" && flowEdges.has("sub_to_leaf"))
      : (focusId && (e.a === focusId || e.b === focusId)) ||
        (scenSet.size && scenSet.has(e.a) && scenSet.has(e.b));
    const stroke = isActive ? toneColor : border;
    const mKey = isActive ? toneKey : "def";
    const op = flowEdges ? (isActive ? 1 : 0.25) : focusId && !isActive ? 0.34 : 0.94;
    const haloPath = e.halo ? `<path d="${e.d}" fill="none" stroke="${bg}" stroke-width="5.2" aria-hidden="true"/>` : "";
    const pathEl = `<path data-hier-edge="${esc(e.id)}" data-edge-a="${esc(e.a)}" data-edge-b="${esc(e.b)}" data-edge-dashed="${e.dashed ? "true" : "false"}" d="${e.d}" fill="none" stroke="${stroke}" stroke-width="${isActive ? 2.15 : 1.3}" ${e.dashed ? 'stroke-dasharray="5 3.5"' : ""} marker-end="url(#${markerPrefix}-arr-${mKey})" opacity="${op}"/>`;
    const pill = e.label ? `<g data-edge-pill="${esc(e.id)}" data-edge-a="${esc(e.a)}" data-edge-b="${esc(e.b)}" opacity="${op}">${hierPillLabel(e.lx, e.ly, e.label, bg, isActive ? text : muted, isActive, isActive ? stroke : border, e.anchor)}</g>` : "";
    const badge = e.num ? hierBadge(e.bx, e.by, e.num, Boolean(flowEdges && flowEdges.has(e.id)), toneColor, bg, text, muted, border) : "";
    return { path: `${haloPath}${pathEl}`, overlay: `${pill}${badge}` };
  });
  const edgesHtml = edgeParts.map((ep) => ep.path).join("");
  const edgeOverlaysHtml = edgeParts.map((ep) => ep.overlay).join("");

  const nodesHtml = nodes
    .map((b) => {
      const n = HIERARCHY_NODES[b.id];
      const isSelected = b.id === selectedId;
      const inHighlight = scenSet.has(b.id);
      const isRelated = b.id === focusId || relSet.has(b.id);
      const stroke = inHighlight
        ? toneColor
        : isSelected || isRelated
          ? accent
          : border;
      const sw = isSelected || (flowStage && inHighlight) ? 2.3 : inHighlight || isRelated ? 1.8 : 1.1;
      const op = flowStage ? (inHighlight ? 1 : 0.42) : focusId && !isRelated && !inHighlight ? 0.48 : 1;
      const titleTxt = b.shortTitle || n.label;
      const tagTxt = b.tagOverride || n.tag;
      return `<g class="hier-node" data-hier-node="${esc(b.id)}" tabindex="0" role="button" aria-pressed="${isSelected}" aria-label="${esc(n.label)} — ${esc(n.tag)}" style="cursor:pointer;" opacity="${op}">
        <rect x="${b.x}" y="${b.y}" width="${b.w}" height="${b.h}" rx="8" fill="${panel}" stroke="${stroke}" stroke-width="${sw}"/>
        <circle data-node-dot cx="${b.x + b.w - 11}" cy="${b.y + 11}" r="3.4" fill="${inHighlight ? toneColor : accent}" opacity="${isSelected || inHighlight ? 1 : 0}"/>
        <text x="${b.x + 10}" y="${b.y + 17}" fill="${muted}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="7.7" letter-spacing="0.04em">${esc(tagTxt)}</text>
        <text x="${b.x + 10}" y="${b.y + 34}" fill="${text}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="${b.w < 120 ? "9.3" : "9.6"}" font-weight="600">${esc(titleTxt)}</text>
        <text x="${b.x + 10}" y="${b.y + 49}" fill="${muted}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="${b.w < 120 ? "7.4" : "7.8"}">${esc(b.sub)}</text>
      </g>`;
    })
    .join("");

  const blockedOverlay =
    !flowStage && scenarioId === "sovereignty_refusal"
      ? `<rect x="272" y="146" width="236" height="28" rx="6" fill="${bg}" stroke="${err}" stroke-width="1.8" stroke-dasharray="5 3"/>
         <text data-edge-label="blocked-sovereignty" x="390" y="164" text-anchor="middle" fill="${err}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="9" font-weight="700">✕ AUTO-REFUSED (C-2/C-5 SOVEREIGNTY)</text>`
      : "";

  const headerRight = flowStage
    ? `STAGE ${flowStage.num}/6 // ${flowStage.short.toUpperCase()}`
    : scenario
      ? `${scenario.verdict}`
      : "SINGLE-HOP PROTOCOL // CLICK ANY NODE";
  const headerRightColor = flowStage ? toneColor : scenario ? toneColor : muted;

  return `<svg class="nonspatial-svg" data-marker-prefix="${esc(markerPrefix)}" viewBox="0 0 780 450" role="img" aria-label="Graph A: Single-hop Hierarchical Management and @repo-liaison Protocol connecting all 9 roles across Management Repo, Neutral Maildir Bus with Operator Keys, and Managed Repo Cluster">
    ${hierMarkerDefs(markerPrefix, palette)}
    <rect x="0" y="0" width="780" height="450" fill="${bg}"/>
    <text x="20" y="24" fill="${muted}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="9.4" letter-spacing="0.08em">GRAPH A // CONCEPT &amp; @REPO-LIAISON PROTOCOL</text>
    <text x="760" y="24" text-anchor="end" fill="${headerRightColor}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="9.2" font-weight="600">${esc(headerRight)}</text>
    <line x1="20" y1="36" x2="760" y2="36" stroke="${border}" stroke-width="1"/>
    <rect x="20" y="52" width="226" height="334" rx="10" fill="none" stroke="${border}" stroke-dasharray="4 3"/>
    <text x="32" y="70" fill="${text}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="9.1" font-weight="600">MANAGEMENT REPO</text>
    <text x="32" y="83" fill="${muted}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="8.0">root-fleet-manager</text>
    <rect x="276" y="52" width="228" height="334" rx="10" fill="none" stroke="${border}" stroke-dasharray="2 3"/>
    <text x="390" y="70" text-anchor="middle" fill="${text}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="8.9" font-weight="600">NEUTRAL MAILDIR BUS &amp; KEYS</text>
    <text x="390" y="83" text-anchor="middle" fill="${muted}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="7.9">Out-of-Band Operator Keys</text>
    <rect x="534" y="52" width="226" height="334" rx="10" fill="none" stroke="${border}" stroke-dasharray="4 3"/>
    <text x="546" y="70" fill="${text}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="9.1" font-weight="600">MANAGED REPO CLUSTER</text>
    <text x="546" y="83" fill="${muted}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="8.0">domain-alpha / domain-beta</text>
    ${edgesHtml}
    ${nodesHtml}
    ${edgeOverlaysHtml}
    ${blockedOverlay}
    <text x="390" y="414" text-anchor="middle" fill="${muted}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="8.3">Solid arrow: Downward / Internal Handoff · Dashed arrow: Upward Reply, Blockage Funnel &amp; Hub Rollup</text>
    <text x="390" y="432" text-anchor="middle" fill="${muted}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="8.0">Badges 1–6 trace the 6-stage lifecycle above · Hover or click any role card or node</text>
  </svg>`;
}

export function renderHierarchyScalingSvg(selectedId, hoveredId, scenarioId, flowStageIdx = null, markerPrefix = "hb") {
  const palette = themeTokens();
  const { bg, panel, border, text, muted, accent, ok, warn, err } = palette;
  const focusId = hoveredId || selectedId;
  const focusNode = focusId ? HIERARCHY_NODES[focusId] : null;
  const relSet = new Set(focusNode ? focusNode.relates : []);
  const scenario = scenarioId ? HIERARCHY_SCENARIOS[scenarioId] : null;
  const flowStage =
    typeof flowStageIdx === "number" && HIERARCHY_FLOW_STAGES[flowStageIdx]
      ? HIERARCHY_FLOW_STAGES[flowStageIdx]
      : null;
  const activeTone = flowStage ? flowStage.cls : scenario ? scenario.cls : "";
  const scenSet = flowStage ? new Set(flowStage.nodes) : new Set(scenario ? scenario.activeNodes : []);
  const flowEdges = flowStage ? new Set(flowStage.edges) : null;
  const toneKey = activeTone === "err" ? "err" : activeTone === "warn" ? "warn" : activeTone === "ok" ? "ok" : "accent";
  const toneColor = toneKey === "err" ? err : toneKey === "warn" ? warn : toneKey === "ok" ? ok : accent;

  const boxes = [
    { id: "mgmt_liaison", x: 22, y: 48, w: 164, h: 46, title: "@repo-liaison (R1 / I-2)", sub: "read/search · P1/P3 spec" },
    { id: "s2_spec_ledger", x: 22, y: 124, w: 164, h: 50, title: "Rule S-2 Specs & Logs", sub: "cross-orch-requests/" },
    { id: "operator_tier", x: 235, y: 48, w: 310, h: 46, title: "Operator (Tier-2 Live Decisions & Keys)", sub: "Ed25519 + AGENTTEAMS_MANAGEMENT_SIGNING_KEY" },
    { id: "bilateral_roster", x: 592, y: 48, w: 166, h: 46, title: "Roster & HMAC Gate", sub: "O_NOFOLLOW · exact scope" },
    { id: "root_mgr", x: 215, y: 124, w: 350, h: 50, title: "root-fleet-manager (Root Management Repo)", sub: "is_management_repo: true · Fleet Metaplans" },
    { id: "sub_mgr_alpha", x: 34, y: 232, w: 222, h: 50, title: "domain-alpha-manager", sub: "authorized: [root-fleet-manager]" },
    { id: "sub_mgr_beta", x: 296, y: 232, w: 222, h: 50, title: "domain-beta-manager", sub: "authorized: [root-fleet-manager]" },
    { id: "leaf_sovereign", x: 550, y: 232, w: 196, h: 50, title: "platform-lib-c1 (Direct Leaf)", sub: "authorized: [root-fleet-manager]" },
    { id: "escalation_funnel", x: 550, y: 318, w: 196, h: 64, title: "Upward Query Funnel", sub: "coord_ack(blocked) -> manager" },
  ];

  const leafBadges = [
    { x: 34, y: 318, w: 105, h: 44, title: "service-team-a1", sub: "Leaf · Domain A", bind: "leaf_sovereign" },
    { x: 151, y: 318, w: 105, h: 44, title: "service-team-a2", sub: "Leaf · Domain A", bind: "leaf_sovereign" },
    { x: 296, y: 318, w: 105, h: 44, title: "analytics-team-b1", sub: "orchestrator-only", bind: "leaf_sovereign" },
    { x: 413, y: 318, w: 105, h: 44, title: "pipeline-team-b2", sub: "Leaf · Domain B", bind: "leaf_sovereign" },
  ];

  const edges = [
    { id: "liaison_to_spec", a: "mgmt_liaison", b: "s2_spec_ledger", d: "M 104 94 L 104 122", dashed: false, label: "P1/P3", lx: 132, ly: 112, bx: 78, by: 108, num: "1" },
    { id: "spec_to_root", a: "s2_spec_ledger", b: "root_mgr", d: "M 186 149 L 213 149", dashed: false },
    { id: "op_to_root", a: "operator_tier", b: "root_mgr", d: "M 390 94 L 390 122", dashed: false },
    { id: "operator_to_roster", a: "operator_tier", b: "bilateral_roster", d: "M 545 71 L 590 71", dashed: false, label: "HMAC", lx: 568, ly: 63 },
    { id: "root_to_roster", a: "bilateral_roster", b: "root_mgr", d: "M 675 94 L 675 110 L 505 110 L 505 122", dashed: false, bx: 590, by: 110, num: "3" },
    { id: "root_to_alpha", a: "root_mgr", b: "sub_mgr_alpha", d: "M 278 174 L 147 230", dashed: false, bx: 210, by: 202, num: "2" },
    { id: "root_to_beta", a: "root_mgr", b: "sub_mgr_beta", d: "M 390 174 L 407 230", dashed: false, bx: 398, by: 202, num: "3" },
    { id: "root_to_direct", a: "root_mgr", b: "leaf_sovereign", d: "M 505 174 L 648 230", dashed: false },
    { id: "alpha_to_a1", a: "sub_mgr_alpha", b: "leaf_sovereign", d: "M 105 282 L 87 316", dashed: false },
    { id: "alpha_to_a2", a: "sub_mgr_alpha", b: "leaf_sovereign", d: "M 185 282 L 203 316", dashed: false, bx: 145, by: 300, num: "4" },
    { id: "beta_to_b1", a: "sub_mgr_beta", b: "leaf_sovereign", d: "M 367 282 L 349 316", dashed: false },
    { id: "beta_to_b2", a: "sub_mgr_beta", b: "leaf_sovereign", d: "M 447 282 L 465 316", dashed: false, bx: 407, by: 300, num: "4" },
    { id: "a2_to_funnel", a: "leaf_sovereign", b: "escalation_funnel", d: "M 204 362 L 204 412 L 648 412 L 648 384", dashed: true, label: "blocked / query -> rostered manager", lx: 382, ly: 415, bx: 536, by: 412, num: "5" },
    { id: "b2_to_funnel", a: "leaf_sovereign", b: "escalation_funnel", d: "M 466 362 L 466 412", dashed: true, noArrow: true },
    { id: "funnel_to_root_rollup", a: "escalation_funnel", b: "root_mgr", d: "M 746 350 L 764 350 L 764 149 L 567 149", dashed: true, bx: 764, by: 256, num: "6" },
  ];

  const edgesHtml = edges
    .map((e) => {
      const isActive = flowEdges
        ? flowEdges.has(e.id)
        : (focusId && (e.a === focusId || e.b === focusId)) ||
          (scenSet.size && scenSet.has(e.a) && scenSet.has(e.b));
      const stroke = isActive ? toneColor : border;
      const mKey = isActive ? toneKey : "def";
      const op = flowEdges ? (isActive ? 1 : 0.25) : focusId && !isActive ? 0.34 : 0.94;
      const pathEl = `<path data-hier-edge="${esc(e.id)}" data-edge-a="${esc(e.a)}" data-edge-b="${esc(e.b)}" data-edge-dashed="${e.dashed ? "true" : "false"}" data-edge-noarrow="${e.noArrow ? "true" : "false"}" d="${e.d}" fill="none" stroke="${stroke}" stroke-width="${isActive ? 2.15 : 1.3}" ${e.dashed ? 'stroke-dasharray="5 3.5"' : ""} ${e.noArrow ? "" : `marker-end="url(#${markerPrefix}-arr-${mKey})"`} opacity="${op}"/>`;
      const pill = e.label ? `<g data-edge-pill="${esc(e.id)}" data-edge-a="${esc(e.a)}" data-edge-b="${esc(e.b)}" opacity="${op}">${hierPillLabel(e.lx, e.ly, e.label, bg, isActive ? text : muted, isActive, isActive ? stroke : border)}</g>` : "";
      const badge = e.num ? hierBadge(e.bx, e.by, e.num, Boolean(flowEdges && flowEdges.has(e.id)), toneColor, bg, text, muted, border) : "";
      return `${pathEl}${pill}${badge}`;
    })
    .join("");

  const boxesHtml = boxes
    .map((b) => {
      const n = HIERARCHY_NODES[b.id];
      const isSelected = b.id === selectedId;
      const inHighlight = scenSet.has(b.id);
      const isRelated = b.id === focusId || relSet.has(b.id);
      const stroke = inHighlight
        ? toneColor
        : isSelected || isRelated
          ? accent
          : border;
      const sw = isSelected || (flowStage && inHighlight) ? 2.3 : inHighlight || isRelated ? 1.8 : 1.1;
      const op = flowStage ? (inHighlight ? 1 : 0.42) : focusId && !isRelated && !inHighlight ? 0.48 : 1;
      const titleSize = b.w < 180 ? "8.2" : b.title.length > 34 ? "9.3" : "9.7";
      const subSize = b.w < 180 ? "7.1" : "7.8";
      return `<g class="hier-node" data-hier-node="${esc(b.id)}" tabindex="0" role="button" aria-pressed="${isSelected}" aria-label="${esc(n.label)}" style="cursor:pointer;" opacity="${op}">
        <rect x="${b.x}" y="${b.y}" width="${b.w}" height="${b.h}" rx="8" fill="${panel}" stroke="${stroke}" stroke-width="${sw}"/>
        <circle data-node-dot cx="${b.x + b.w - 9}" cy="${b.y + 9}" r="2.8" fill="${inHighlight ? toneColor : accent}" opacity="${isSelected || inHighlight ? 1 : 0}"/>
        <text x="${b.x + 10}" y="${b.y + (b.h < 48 ? 19 : 21)}" fill="${text}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="${titleSize}" font-weight="600">${esc(b.title)}</text>
        <text x="${b.x + 10}" y="${b.y + (b.h < 48 ? 34 : 37)}" fill="${muted}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="${subSize}">${esc(b.sub)}</text>
      </g>`;
    })
    .join("");

  const leavesHtml = leafBadges
    .map((lb) => {
      const active = flowStage ? scenSet.has(lb.bind) : selectedId === lb.bind || focusId === lb.bind || relSet.has(lb.bind) || scenSet.has(lb.bind);
      const stroke = active ? (flowStage || scenSet.has(lb.bind) ? toneColor : accent) : border;
      const op = flowStage ? (active ? 1 : 0.42) : focusId && !active ? 0.48 : 1;
      return `<g class="hier-node" data-hier-node="${esc(lb.bind)}" tabindex="0" role="button" aria-label="${esc(lb.title)}" style="cursor:pointer;" opacity="${op}">
        <rect x="${lb.x}" y="${lb.y}" width="${lb.w}" height="${lb.h}" rx="6" fill="${panel}" stroke="${stroke}" stroke-width="${active ? 1.7 : 1}"/>
        <text x="${lb.x + lb.w / 2}" y="${lb.y + 18}" text-anchor="middle" fill="${text}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="7.8" font-weight="600">${esc(lb.title)}</text>
        <text x="${lb.x + lb.w / 2}" y="${lb.y + 33}" text-anchor="middle" fill="${muted}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="7.2">${esc(lb.sub)}</text>
      </g>`;
    })
    .join("");

  const blockedOverlay =
    !flowStage && scenarioId === "sovereignty_refusal"
      ? `<rect x="272" y="186" width="236" height="26" rx="6" fill="${bg}" stroke="${err}" stroke-width="1.8" stroke-dasharray="5 3"/>
         <text data-edge-label="blocked-sovereignty" x="390" y="203" text-anchor="middle" fill="${err}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="8.8" font-weight="700">✕ AUTO-REFUSED (C-2/C-5 SOVEREIGNTY)</text>`
      : "";

  const headerRight = flowStage
    ? `STAGE ${flowStage.num}/6 // ${flowStage.short.toUpperCase()}`
    : scenario
      ? `${scenario.verdict}`
      : "3-TIER NON-TRANSITIVE DELEGATION";
  const headerRightColor = flowStage ? toneColor : scenario ? toneColor : muted;

  return `<svg class="nonspatial-svg" data-marker-prefix="${esc(markerPrefix)}" viewBox="0 0 780 486" role="img" aria-label="Graph B: Multi-Tier Fleet Scaling Tree showing all 9 roles including @repo-liaison, Rule S-2 Specs, Roster &amp; HMAC Gate, Operator, root-fleet-manager, domain-alpha-manager, domain-beta-manager, direct leaf platform-lib-c1, domain leaf teams, directional arrows, and 6-stage cascade flow">
    ${hierMarkerDefs(markerPrefix, palette)}
    <rect x="0" y="0" width="780" height="486" fill="${bg}"/>
    <text x="20" y="24" fill="${muted}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="9.4" letter-spacing="0.08em">GRAPH B // MULTI-TIER FLEET SCALING (NON-TRANSITIVE)</text>
    <text x="760" y="24" text-anchor="end" fill="${headerRightColor}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="9.2" font-weight="600">${esc(headerRight)}</text>
    <line x1="20" y1="36" x2="760" y2="36" stroke="${border}" stroke-width="1"/>
    <rect x="22" y="218" width="246" height="172" rx="10" fill="none" stroke="${border}" stroke-dasharray="5 4"/>
    <text x="34" y="380" text-anchor="start" fill="${muted}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="7.1">DOMAIN ALPHA · sub-mgr roster</text>
    <rect x="284" y="218" width="246" height="172" rx="10" fill="none" stroke="${border}" stroke-dasharray="5 4"/>
    <text x="296" y="380" text-anchor="start" fill="${muted}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="7.1">DOMAIN BETA · sub-mgr roster</text>
    ${edgesHtml}
    ${boxesHtml}
    ${leavesHtml}
    ${blockedOverlay}
    <text x="390" y="448" text-anchor="middle" fill="${warn}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="8.3" font-weight="600">Non-transitive roster: root-fleet-manager routes via sub-manager, never bypassing domain boundary</text>
    <text x="390" y="466" text-anchor="middle" fill="${muted}" font-family="ui-monospace, SFMono-Regular, Menlo, monospace" font-size="8.0">Solid arrow: Downward Directive / Spec · Dashed arrow: Upward Query Funnel &amp; Hub Rollup</text>
  </svg>`;
}

// =========================================================================
// TRACK B: GETTING STARTED TAB (#view-start)
// =========================================================================

export const START_STARTER_PROMPT = `Please follow the attached agentteams Startup Guide PDF for my project.
- Project location: ~/projects/my-app (create and git-init this folder if it does not exist yet)
- What the project does: [1–3 sentences describing your existing or planned project and its main deliverables]
- My editor & AI tool: [VS Code / Posit Positron / Android Studio] with [Claude Code / GitHub Copilot / Antigravity / Codex / Goose]
Interview me one question at a time for anything missing, and stop at the approval checkpoints before writing brief.json or generating files.`;

export const START_IDES = {
  vscode: {
    id: "vscode",
    label: "VS Code",
    badge: "Native",
    downloadUrl: "https://code.visualstudio.com/download",
    downloadLabel: "Download VS Code ↗",
    summary:
      "Native .github/agents/ (copilot-vscode), .claude/agents/, .vscode/mcp.json, and generated .vscode/tasks.json.",
    caveat:
      "macOS tip: run Command Palette -> `Shell Command: Install 'code' command in PATH` so terminal workflows can launch VS Code directly.",
    overlayCmd: "agentteams --onboard --project ~/projects/my-app",
  },
  positron: {
    id: "positron",
    label: "Posit Positron",
    badge: "New · 2026.12.0+",
    downloadUrl: "https://positron.posit.co/download.html",
    downloadLabel: "Download Posit Positron ↗",
    summary:
      "Code OSS-based data-science IDE for Python & R (verified Positron.app 2026.12.0-353). Runs VS Code extensions and pairs with `agentteams --ide positron`.",
    caveat:
      "Copy inert `.positron/mcp.agentteams.example.json` into repo-local `.vscode/mcp.json` (`trust` / `includeTools` omitted per Code OSS `vscode://schemas/mcp` contract; restrict tools in Positron's tool picker and keep auto-approve off; `~/.posit/assistant/settings.json` holds no MCP config).",
    overlayCmd: "agentteams --ide positron --project ~/projects/my-app --team-id my-project",
  },
  "android-studio": {
    id: "android-studio",
    label: "Android Studio",
    badge: "New · 2026.2.3+",
    downloadUrl: "https://developer.android.com/studio",
    downloadLabel: "Download Android Studio ↗",
    summary:
      "JetBrains-based Android/Kotlin IDE (verified 2026.2.3+). Pair `--framework claude` with the official Claude Code [Beta] JetBrains plugin (Marketplace ID 27310) or run `claude` / `codex` / `goose` in the integrated Terminal (WSL on Windows).",
    caveat:
      "Emits inert `.android-studio/mcp.agentteams.example.json` (`trust: false`, pinned `AGENTTEAMS_COORD_TEAM`, `includeTools` allowlist for IDE-global `<AndroidStudioConfigDir>/mcp.json`) and `.android-studio/aiexclude.agentteams.example` (`*.jks`, `*.keystore`, `local.properties`, `google-services.json`, `.agentteams/`). Note: `.aiexclude` governs Gemini in Android Studio only, and review `build.gradle(.kts)` edits before Gradle sync.",
    overlayCmd: "agentteams --ide android-studio --project ~/projects/my-app --team-id my-project",
  },
  antigravity: {
    id: "antigravity",
    label: "Google Antigravity",
    badge: "Native",
    downloadUrl: "https://antigravity.google/",
    downloadLabel: "Open Google Antigravity ↗",
    summary:
      "Native `--framework antigravity` emitting `.agents/agents/*.md`, `.agents/skills/` (including `/agentteams-onboard`), `AGENTS.md`, and team-namespaced `.agents/mcp_config.json`.",
    caveat:
      "Use `/agentteams-onboard` directly in chat to run the guided 6-group feature walkthrough without writing brief.json by hand.",
    overlayCmd: "agentteams --description .agentteams/brief.json --project ~/projects/my-app --framework antigravity --merge",
  },
  terminal: {
    id: "terminal",
    label: "Terminal / CLI Only",
    badge: "All Providers",
    downloadUrl: "https://www.python.org/downloads/",
    downloadLabel: "Download Python 3.11+ ↗",
    summary:
      "Direct CLI workflow for `claude`, `copilot-cli`, `codex`, `goose`, `grok`, or vendor-free `wasm` — works over SSH or headless containers.",
    caveat:
      "Run `agentteams --onboard --defaults --project .` for instant Quick Setup with default-on automated Maildir coordination (`--no-coord` to opt out).",
    overlayCmd: "agentteams --onboard --project ~/projects/my-app",
  },
};

export const START_PROVIDERS = {
  claude: {
    id: "claude",
    label: "Claude Code",
    framework: "claude",
    docsUrl: "https://docs.anthropic.com/en/docs/claude-code",
    extraUrl: "https://plugins.jetbrains.com/plugin/27310-claude-code",
    extraLabel: "Claude Code JetBrains Plugin (27310) ↗",
    summary: "Emits `.claude/agents/*.md`, `CLAUDE.md`, `.claude/skills/agentteams-onboard/`, and PreToolUse constitutional hooks.",
  },
  copilot: {
    id: "copilot",
    label: "GitHub Copilot",
    framework: "copilot-vscode",
    docsUrl: "https://code.visualstudio.com/docs/copilot/setup",
    summary: "Emits `.github/agents/*.agent.md`, `.github/copilot-instructions.md`, and `.vscode/tasks.json` for VS Code or Positron.",
  },
  antigravity: {
    id: "antigravity",
    label: "Google Antigravity",
    framework: "antigravity",
    docsUrl: "https://antigravity.google/",
    summary: "Emits `.agents/agents/*.md`, `.agents/skills/`, `AGENTS.md`, and team-namespaced `.agents/mcp_config.json`.",
  },
  codex: {
    id: "codex",
    label: "OpenAI Codex",
    framework: "codex",
    docsUrl: "https://developers.openai.com/codex",
    summary: "Emits `.codex/agents/*.toml` (with read-only sandbox_mode defaults) and co-owned `AGENTS.md`.",
  },
  goose: {
    id: "goose",
    label: "Block Goose",
    framework: "goose",
    docsUrl: "https://block.github.io/goose/",
    summary: "Emits `.goose/recipes/*.yaml` with native sub_recipes and co-owned `AGENTS.md`.",
  },
  grok: {
    id: "grok",
    label: "xAI Grok",
    framework: "grok",
    docsUrl: "https://docs.x.ai/",
    summary: "Emits `.grok/agents/*.md` with exact-toolset front matter and co-owned `AGENTS.md`.",
  },
};

export const START_DOWNLOAD_GROUPS = [
  {
    group: "Editors & IDEs",
    items: [
      { name: "Visual Studio Code", url: "https://code.visualstudio.com/download", note: "Native Copilot, Claude & .vscode/mcp.json" },
      { name: "Posit Positron IDE", url: "https://positron.posit.co/download.html", note: "Data-science Code OSS IDE (2026.12.0+, --ide positron)" },
      { name: "Android Studio", url: "https://developer.android.com/studio", note: "Android/Kotlin JetBrains IDE (2026.2.3+, --ide android-studio)" },
      { name: "Google Antigravity", url: "https://antigravity.google/", note: "Native --framework antigravity & Agent Skills" },
    ],
  },
  {
    group: "Core Runtime & Git Tools",
    items: [
      { name: "Python 3.11+", url: "https://www.python.org/downloads/", note: "Required runtime for agentteams v1.7.11" },
      { name: "Git 2.28+", url: "https://git-scm.com/downloads", note: "Required for worktrees, hooks & local CI" },
      { name: "GitHub Account Signup", url: "https://github.com/signup", note: "Free account for PRs, CI & releases" },
      { name: "GitHub CLI (gh)", url: "https://cli.github.com/", note: "PR checks, status & merge verification" },
    ],
  },
  {
    group: "AI Coding Providers & Extensions",
    items: [
      { name: "Claude Code CLI & Docs", url: "https://docs.anthropic.com/en/docs/claude-code", note: "Primary CLI + PreToolUse constitutional hooks" },
      { name: "Claude Code JetBrains / Android Studio Plugin (27310)", url: "https://plugins.jetbrains.com/plugin/27310-claude-code", note: "Official plugin for Android Studio & JetBrains IDEs" },
      { name: "GitHub Copilot in VS Code", url: "https://code.visualstudio.com/docs/copilot/setup", note: "Works in VS Code and Posit Positron" },
      { name: "OpenAI Codex", url: "https://developers.openai.com/codex", note: "Beta adapter (--framework codex)" },
      { name: "Block Goose", url: "https://block.github.io/goose/", note: "Beta adapter (--framework goose)" },
      { name: "xAI Grok", url: "https://docs.x.ai/", note: "Beta adapter (--framework grok)" },
    ],
  },
];

export function renderStartSetupPlan(ideId, providerId) {
  const ide = START_IDES[ideId] || START_IDES.vscode;
  const prov = START_PROVIDERS[providerId] || START_PROVIDERS.claude;
  const cmds = [
    'pip install "agentteams @ git+https://github.com/jlcatonjr/agentteams.git@v1.7.11"',
    `agentteams --onboard --project ~/projects/my-app --framework ${prov.framework}`,
  ];
  if (ide.id === "positron" || ide.id === "android-studio") {
    cmds.push(ide.overlayCmd);
  }
  cmds.push("agentteams --doctor --project ~/projects/my-app");
  return {
    ide,
    prov,
    cliBlock: cmds.join("\n"),
  };
}

// =========================================================================
// FEATURE B: ENCRYPTED MESSAGE CONTENT ACCESS GUIDE (#sec-bus-decrypt)
// =========================================================================
const DECRYPT_ALLOWED_TEAMS = new Set([
  "service-team-a1",
  "service-team-a2",
  "domain-alpha-manager",
  "root-fleet-manager",
  "analytics-team-b1",
  "agentteams",
]);

export const DECRYPT_ENVELOPE_SAMPLES = {
  sealed: {
    label: "SEALED ENVELOPE ON DISK // CLEARTEXT ROUTING + CIPHERTEXT PAYLOAD",
    meta: "enc_version: 2 · ML-KEM-1024 + AES-256-GCM + ML-DSA-87",
    note: "On disk under ~/.agentteams/bus/service-team-a1/new/, only routing metadata is cleartext. Subject, body, and pointer fields stay sealed inside ciphertext until the recipient opens them in memory.",
    json: JSON.stringify(
      {
        id: "20261224T120000Z-a1b2c3d4e5f6",
        ts: "2026-12-24T12:00:00Z",
        from: "root-fleet-manager",
        from_agent: "orchestrator",
        to: "service-team-a1",
        to_agent: "orchestrator",
        handoff_id: "2026-W52-alpha-schema-rollout",
        message_type: "proposal",
        priority: "normal",
        status: "open",
        subject: "[encrypted]",
        enc_version: 2,
        kem: "ML-KEM-1024",
        aead: "AES-256-GCM",
        sig_alg: "ML-DSA-87",
        ciphertext: "base64url:<authenticated-ciphertext-bundle-omitted>",
        signature: "base64url:<ml-dsa-87-detached-signature>",
      },
      null,
      2
    ),
  },
  decrypted: {
    label: "DECRYPTED IN MEMORY // RECIPIENT PRIVATE KEY + VERIFIED ML-DSA-87",
    meta: "signature_verified: true · content_authority: tier-6-inert (C-4)",
    note: "Decryption happens strictly in memory with service-team-a1's local recipient key. The on-disk JSON remains sealed, and decrypted fields stay Tier-6 inert data under Constitutional Rule C-4.",
    json: JSON.stringify(
      {
        id: "20261224T120000Z-a1b2c3d4e5f6",
        from: "root-fleet-manager",
        to: "service-team-a1",
        handoff_id: "2026-W52-alpha-schema-rollout",
        subject: "Schema v2 rollout checklist for service-team-a1",
        body: "Review the handoff pointer and report branch + commit SHA once local CI is green.",
        artifact_path: "~/projects/root-fleet-manager/references/cross-orchestrator-requests/2026-W52-alpha-schema-rollout.md",
        artifact_sha256: "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
        signature_verified: true,
        content_authority: "tier-6-inert (C-4)",
      },
      null,
      2
    ),
  },
};

export const DECRYPT_TROUBLESHOOTING_ROWS = [
  {
    symptom: 'Dashboard shows subject: "[encrypted]"',
    cause: "Default metadata-only mode keeps workflow subjects sealed so the loopback UI never touches private keys unless explicitly opted in.",
    resolution: "Restart with python3 -m agentteams.coord_dashboard --decrypt-workflows (loopback 127.0.0.1 in-memory decryption; zero plaintext written to disk).",
  },
  {
    symptom: "MCP coord_inbox / coord_claim refuses another team's queue",
    cause: "The MCP server is pinned to the active workspace's own team slug to prevent cross-repo queue hijacking (Rule S-2 / C-3).",
    resolution: "Run from the recipient repository's session, or use Path 2 non-destructive Python peek on the operator host if you hold that team's local key.",
  },
  {
    symptom: "FileNotFoundError when peeking an envelope in new/",
    cause: "A running coord_daemon or active agent atomically claimed the envelope (rename new/ -> cur/) or acked it into done/.",
    resolution: "Switch the Maildir folder selector to cur/ or done/ and inspect by Envelope ID without re-claiming.",
  },
  {
    symptom: "Decrypted body only lists artifact_path + artifact_sha256",
    cause: "Rule S-2 forbids copying full specs across repositories over the bus; large specifications travel as ~/-relative SHA-256 pointers.",
    resolution: "Read the artifact via coord_read_pointer (O_NOFOLLOW + SHA-256 integrity check + Tier-6 inert framing).",
  },
  {
    symptom: "Missing recipient key or ML-DSA-87 signature verification failure",
    cause: "The local keyring lacks the recipient's private decryption key or the sender's pinned ML-DSA-87 public key does not match the envelope signature.",
    resolution: "Fail closed: never bypass signature verification. Run agentteams --doctor and verify ~/.agentteams/keys/ provisioning with the operator.",
  },
];

export function buildDecryptCommand({
  team = "service-team-a1",
  pathId = "dashboard",
  folder = "new",
  envId = "",
} = {}) {
  const safeTeam = DECRYPT_ALLOWED_TEAMS.has(team) ? team : "service-team-a1";
  const safeFolder = folder === "cur" || folder === "done" ? folder : "new";
  const cleanId = String(envId || "").replace(/[^A-Za-z0-9._-]/g, "");
  const fileToken = cleanId ? `${cleanId}.json` : "<envelope-id>.json";

  if (pathId === "claim") {
    return {
      safetyCls: "warn",
      safetyText: "MUTATES QUEUE · ACQUIRES LEASE (new/ -> cur/)",
      cmd: [
        `# Atomically claims the next eligible envelope in ${safeTeam}/new/ into cur/:`,
        `python3 -m agentteams.coord claim --bus-dir ~/.agentteams/bus --team ${safeTeam} --encryption-mode optional`,
        "",
        "# After processing, acknowledge into done/ (replace <msg-id> with claimed id):",
        `python3 -m agentteams.coord ack --bus-dir ~/.agentteams/bus --team ${safeTeam} --msg-id ${cleanId || "<msg-id>"} --outcome closed`,
      ].join("\n"),
    };
  }

  if (pathId === "peek") {
    return {
      safetyCls: "ok",
      safetyText: "NON-DESTRUCTIVE · READ-ONLY IN-MEMORY",
      cmd: [
        `# Read-only in-memory peek (never moves new/ -> cur/ or steals leases):`,
        `python3 -c 'import json, pathlib; from agentteams._coord_crypto import decrypt_claimed_if_needed; \\`,
        `p = pathlib.Path("~/.agentteams/bus/${safeTeam}/${safeFolder}/${fileToken}").expanduser(); \\`,
        `env = json.loads(p.read_text(encoding="utf-8")); \\`,
        `print(json.dumps(decrypt_claimed_if_needed(env, team="${safeTeam}", mode="optional"), indent=2))'`,
      ].join("\n"),
    };
  }

  if (pathId === "pointer") {
    return {
      safetyCls: "ok",
      safetyText: "NON-DESTRUCTIVE · READ-ONLY IN-MEMORY",
      cmd: [
        `# C-4 hardened pointer read (O_NOFOLLOW + SHA-256 verification + Tier-6 framing):`,
        `# Call MCP tool coord_read_pointer with the ~/ artifact_path & artifact_sha256 from ${safeTeam}/${safeFolder}/${fileToken}:`,
        `coord_read_pointer(`,
        `  artifact_path="~/projects/root-fleet-manager/references/cross-orchestrator-requests/2026-W52-alpha-schema-rollout.md",`,
        `  artifact_sha256="<64-hex-sha256-from-decrypted-envelope>"`,
        `)`,
      ].join("\n"),
    };
  }

  return {
    safetyCls: "ok",
    safetyText: "NON-DESTRUCTIVE · READ-ONLY IN-MEMORY",
    cmd: [
      `# Loopback-only (127.0.0.1) dashboard with in-memory workflow decryption (zero plaintext on disk):`,
      `python3 -m agentteams.coord_dashboard --bus-dir ~/.agentteams/bus --decrypt-workflows`,
    ].join("\n"),
  };
}
