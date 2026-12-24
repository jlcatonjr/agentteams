"""Regression tests for the Obsidian Signal landing page index, hook, glossary, and exposure invariants."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

from docs_hooks.promote_landing import on_post_build

REPO_ROOT = Path(__file__).resolve().parents[1]
LANDING_DIR = REPO_ROOT / "docs_src" / "landing"


def test_landing_index_is_up_to_date() -> None:
    """`scripts/build_landing_index.py --check` must pass so api-cli-index.json never drifts."""
    res = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "build_landing_index.py"), "--check"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, f"api-cli-index.json is stale:\n{res.stdout}\n{res.stderr}"


def test_promote_landing_hook_promotes_and_unlinks(tmp_path: Path) -> None:
    """on_post_build promotes landing/index.html to root and preserves sibling assets & guides/."""
    landing_dir = tmp_path / "landing"
    guides_dir = landing_dir / "guides"
    guides_dir.mkdir(parents=True)
    (tmp_path / "index.html").write_text("old mkdocs index", encoding="utf-8")
    (landing_dir / "index.html").write_text("obsidian signal root", encoding="utf-8")
    (landing_dir / "controller.mjs").write_text("export {};", encoding="utf-8")
    (landing_dir / "workflow-graph-preview.png").write_bytes(b"\x89PNG\r\n\x1a\n")
    (landing_dir / "workflow-graph-demo.html").write_text("<!doctype html><html></html>", encoding="utf-8")
    (guides_dir / "agentteams-editor-setup-guide.pdf").write_bytes(b"%PDF-1.4\n")
    (guides_dir / "agentteams-startup-guide.pdf").write_bytes(b"%PDF-1.4\n")

    on_post_build({"site_dir": str(tmp_path)})

    assert (tmp_path / "index.html").read_text(encoding="utf-8") == "obsidian signal root"
    assert not (landing_dir / "index.html").exists(), "duplicate /landing/index.html must be unlinked"
    assert (landing_dir / "controller.mjs").is_file(), "landing JS assets must remain intact"
    assert (landing_dir / "workflow-graph-preview.png").is_file(), "workflow preview PNG must remain intact"
    assert (landing_dir / "workflow-graph-demo.html").is_file(), "workflow demo HTML must remain intact"
    assert (guides_dir / "agentteams-editor-setup-guide.pdf").is_file(), "editor setup PDF must remain intact"
    assert (guides_dir / "agentteams-startup-guide.pdf").is_file(), "startup guide PDF must remain intact"


def test_landing_glossary_terms_and_exposure() -> None:
    """Every <dfn data-term> in index.html must exist in runtime.mjs GLOSSARY, with zero local-path exposure."""
    html = (LANDING_DIR / "index.html").read_text(encoding="utf-8")
    runtime = (LANDING_DIR / "runtime.mjs").read_text(encoding="utf-8")
    controller = (LANDING_DIR / "controller.mjs").read_text(encoding="utf-8")
    index_json = (LANDING_DIR / "api-cli-index.json").read_text(encoding="utf-8")

    terms = set(re.findall(r'<dfn\s+data-term="([^"]+)"', html))
    assert terms, "expected <dfn data-term=...> elements in docs_src/landing/index.html"
    missing = [t for t in sorted(terms) if f'"{t}"' not in runtime]
    assert not missing, f"missing GLOSSARY entries in runtime.mjs: {missing}"

    data = json.loads(index_json)
    assert data["stats"]["api_modules"] >= 150
    assert data["stats"]["cli_flags"] >= 150

    bad_patterns = (
        r"/Users/[A-Za-z0-9_-]+",
        r"/home/[A-Za-z0-9_-]+",
        r"C:\\Users\\[A-Za-z0-9_-]+",
        r"ghp_[A-Za-z0-9]{20,}",
        r"sk-[A-Za-z0-9]{20,}",
    )
    for name, text in (
        ("index.html", html),
        ("runtime.mjs", runtime),
        ("controller.mjs", controller),
        ("api-cli-index.json", index_json),
    ):
        for pat in bad_patterns:
            m = re.search(pat, text)
            assert m is None, f"public-site exposure pattern {pat!r} matched {m.group(0)!r} in {name}"


def test_landing_ux_patterns_and_action_taxonomy() -> None:
    """Landing page preserves 0px-drift grid dock, unobstructed click tooltips, and doc-link separation."""
    html = (LANDING_DIR / "index.html").read_text(encoding="utf-8")
    controller = (LANDING_DIR / "controller.mjs").read_text(encoding="utf-8")
    runtime = (LANDING_DIR / "runtime.mjs").read_text(encoding="utf-8")

    assert "overflow-wrap: anywhere;" in html
    assert "overflow-wrap: normal;" in html
    assert "grid-template-columns: repeat(9, minmax(0, 1fr));" in html
    assert "grid-template-columns: repeat(auto-fit, minmax(135px, 1fr));" in html
    assert ".dock-btn[data-rel=\"true\"] .rel-dot" in html
    assert "a.doc-link" in html
    assert "action-group-docs" in html
    assert "action-group-docs" in controller
    assert "action-group-docs" in runtime
    assert ':focus-visible' in controller
    assert "suppressTipUntil" in controller
    assert 'data-view="ci"' in html
    assert 'id="view-ci"' in html
    assert 'data-view="bus"' in html
    assert 'id="view-bus"' in html
    assert "evaluateCiCostModel" in runtime
    assert "evaluateLocalCiGate" in runtime
    assert "CI_MATRIX_ROWS" in runtime
    assert "BUS_NODES" in runtime
    assert "renderBusExplorerSvg" in runtime
    assert "renderCiView" in controller
    assert "redrawBusExplorer" in controller


def test_bus_hierarchy_and_workflow_graph_subsections() -> None:
    """Track A: #sec-bus-hierarchy, #sec-bus-workflows, dual SVG renderers, and synthetic preview PNG."""
    html = (LANDING_DIR / "index.html").read_text(encoding="utf-8")
    runtime = (LANDING_DIR / "runtime.mjs").read_text(encoding="utf-8")
    controller = (LANDING_DIR / "controller.mjs").read_text(encoding="utf-8")

    for marker in (
        'id="sec-bus-hierarchy"',
        'data-h-graph="concept"',
        'data-h-graph="scaling"',
        'id="h-scenarios"',
        'id="h-flow-bar"',
        'id="h-flow-stages"',
        'id="h-flow-step"',
        'id="h-flow-play"',
        'id="h-flow-reset"',
        'id="h-flow-status"',
        'id="h-pill-strip"',
        'id="h-svg-slot"',
        'id="h-inspector"',
        'id="h-compare-table"',
        'id="sec-bus-workflows"',
        'id="wf-inline-frame"',
        'src="./landing/workflow-graph-demo.html"',
        'sandbox="allow-scripts"',
        'id="wf-mode-interactive"',
        'id="wf-mode-snapshot"',
        'id="wf-open-overlay"',
        'id="wf-overlay-backdrop"',
        'id="wf-overlay-frame"',
        './landing/workflow-graph-preview.png',
    ):
        assert marker in html, f"missing Track A HTML marker {marker!r}"

    iframe_tags = re.findall(r"<iframe\b[^>]*>", html, re.I)
    assert len(iframe_tags) >= 2, f"expected inline and overlay iframes, found {len(iframe_tags)}"
    for tag in iframe_tags:
        assert 'sandbox="allow-scripts"' in tag, f"iframe must enforce sandbox=\"allow-scripts\": {tag}"
        assert "allow-same-origin" not in tag.lower(), f"iframe must NEVER grant allow-same-origin: {tag}"

    for sym in (
        "HIERARCHY_NODES",
        "HIERARCHY_NODE_ORDER",
        "HIERARCHY_DOCK_SHORT",
        "HIERARCHY_SCENARIOS",
        "HIERARCHY_FLOW_STAGES",
        "HIERARCHY_AUTHORITY_AXES",
        "renderHierarchyMiniGraphSvg",
        "renderHierarchyMotifSvg",
        "renderHierarchyConceptSvg",
        "renderHierarchyScalingSvg",
        'viewBox="0 0 88 30"',
        'viewBox="0 0 340 76"',
        'aria-hidden="true"',
        "data-hier-edge=",
        "data-edge-pill=",
        "data-marker-prefix=",
        "function themeTokens(",
        "marker-end=",
        "<marker id=",
    ):
        assert sym in runtime, f"missing Track A runtime symbol {sym!r}"

    # Verify all 9 roles have prototypical mini-graphs, expanded motifs, and 1:1 nodes on BOTH Graph A and Graph B.
    role_ids = (
        "operator_tier",
        "root_mgr",
        "mgmt_liaison",
        "s2_spec_ledger",
        "bilateral_roster",
        "sub_mgr_alpha",
        "sub_mgr_beta",
        "leaf_sovereign",
        "escalation_funnel",
    )
    mini_block = runtime[runtime.index("export function renderHierarchyMiniGraphSvg") : runtime.index("export function renderHierarchyMotifSvg")]
    motif_block = runtime[runtime.index("export function renderHierarchyMotifSvg") : runtime.index("export function renderHierarchyConceptSvg")]
    graph_a_block = runtime[runtime.index("export function renderHierarchyConceptSvg") : runtime.index("export function renderHierarchyScalingSvg")]
    graph_b_block = runtime[runtime.index("export function renderHierarchyScalingSvg") : runtime.index("export const START_STARTER_PROMPT")]
    mini_bodies = set()
    for rid in role_ids:
        m_mini = re.search(rf"\b{rid}:\s*`([^`]+)`", mini_block)
        assert m_mini, f"missing mini-graph SVG entry for {rid!r}"
        mini_bodies.add(m_mini.group(1))
        assert re.search(rf"\b{rid}:\s*\n", motif_block), f"missing expanded motif SVG entry for {rid!r}"
        assert f'id: "{rid}"' in graph_a_block, f"missing [data-hier-node] for {rid!r} in Graph A (renderHierarchyConceptSvg)"
        assert f'id: "{rid}"' in graph_b_block, f"missing [data-hier-node] for {rid!r} in Graph B (renderHierarchyScalingSvg)"
    assert len(mini_bodies) == 9, f"expected 9 distinct mini-graph SVGs, got {len(mini_bodies)}"

    assert "h-dock-row" in html
    assert "h-dock-card" in html
    assert "h-mini-svg" in html
    assert "h-motif-svg" in html
    assert "redrawHierarchyExplorer" in controller
    assert "syncHierarchyHighlight" in controller
    assert "data-hovered" in controller or ".hovered" in controller
    assert "renderHierarchyMiniGraphSvg" in controller
    assert "renderHierarchyMotifSvg" in controller
    assert 'if ((id === "sub_mgr_alpha" || id === "sub_mgr_beta")' not in controller, (
        "clicking sub_mgr_alpha or sub_mgr_beta must not force a jarring graph-mode jump"
    )
    assert "renderHierarchyFlowBar" in controller
    assert "stopHierarchyPlay" in controller
    assert "#/bus/hierarchy" in controller
    assert "#/bus/workflows" in controller
    assert "comm-graph:escape" in controller
    assert "comm-graph:theme" in controller
    assert "openWfOverlay" in controller
    assert "closeWfOverlay" in controller

    demo_html_path = LANDING_DIR / "workflow-graph-demo.html"
    assert demo_html_path.is_file() and demo_html_path.stat().st_size > 0
    demo_html = demo_html_path.read_text(encoding="utf-8")
    assert "2026-W20-alpha-schema-rollout" in demo_html
    assert "2026-W21-sovereignty-refusal-drill" in demo_html
    assert "comm-graph:theme" in demo_html
    assert "comm-graph:escape" in demo_html
    assert not re.search(r"https?://(?!www\.w3\.org/2000/svg\b)", demo_html, re.I), (
        "workflow-graph-demo.html must contain zero external URLs"
    )

    preview_png = LANDING_DIR / "workflow-graph-preview.png"
    assert preview_png.is_file() and preview_png.stat().st_size > 0
    assert preview_png.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")

    res = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "build_workflow_graph_preview.py"), "--check"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, f"workflow graph preview check failed:\n{res.stdout}\n{res.stderr}"


def test_getting_started_tab_ide_selector_and_dropin_pdfs() -> None:
    """Track B: #view-start, IDE configurator data, Rule 11(c) guard, and 2-page US Letter PDFs."""
    html = (LANDING_DIR / "index.html").read_text(encoding="utf-8")
    runtime = (LANDING_DIR / "runtime.mjs").read_text(encoding="utf-8")
    controller = (LANDING_DIR / "controller.mjs").read_text(encoding="utf-8")

    for marker in (
        'data-view="start"',
        'id="view-start"',
        './landing/guides/agentteams-editor-setup-guide.pdf',
        './landing/guides/agentteams-startup-guide.pdf',
        './landing/guides/agentteams-editor-setup-guide.html',
        './landing/guides/agentteams-startup-guide.html',
        'id="s-ide-picker"',
        'id="s-provider-picker"',
        'id="s-starter-prompt"',
        'id="s-downloads-grid"',
    ):
        assert marker in html, f"missing Track B HTML marker {marker!r}"

    for sym in ("START_IDES", "START_PROVIDERS", "START_DOWNLOAD_GROUPS", "renderStartSetupPlan"):
        assert sym in runtime, f"missing Track B runtime symbol {sym!r}"
    for ide_id in ("vscode", "positron", "android-studio", "antigravity", "terminal"):
        assert f"{ide_id}:" in runtime or f'"{ide_id}"' in runtime, f"missing IDE entry {ide_id!r}"
    assert "renderStartView" in controller


def test_overview_hierarchy_embed_marker_prefixes_and_iframe_hygiene() -> None:
    """Overview #sec-overview-hierarchy reuses shared renderers with distinct IDs and lazy sandboxed iframe."""
    html = (LANDING_DIR / "index.html").read_text(encoding="utf-8")
    runtime = (LANDING_DIR / "runtime.mjs").read_text(encoding="utf-8")
    controller = (LANDING_DIR / "controller.mjs").read_text(encoding="utf-8")

    # Hero CTA + renumbered Ecosystem section + Overview Hierarchy markers
    for marker in (
        'id="ov-hero-bus-cta"',
        "Message Bus &amp; Fleet",
        'id="sec-overview-hierarchy"',
        "03 // Hierarchical Fleet Management &amp; Message Bus",
        "04 // Connected Ecosystem",
        'id="ov-h-mode-tabs"',
        'data-ov-h-mode="concept"',
        'data-ov-h-mode="scaling"',
        'data-ov-h-mode="workflow"',
        'id="ov-h-graph-panel"',
        'id="ov-h-flow-bar"',
        'id="ov-h-step"',
        'id="ov-h-play"',
        'id="ov-h-reset"',
        'id="ov-h-flow-stages"',
        'id="ov-h-status"',
        'id="ov-h-pill-strip"',
        'id="ov-h-svg-slot"',
        'id="ov-h-trail"',
        'id="ov-h-inspector"',
        'id="ov-h-workflow-panel"',
        'id="ov-h-open-overlay"',
        'id="ov-h-wf-frame"',
        'data-src="./landing/workflow-graph-demo.html"',
        'data-go-hash="#/bus/hierarchy"',
        'data-go-hash="#/bus/workflows"',
        './cross-repository-coordination-guide/',
        ".hier-motif-dock",
    ):
        assert marker in html, f"missing Overview hierarchy embed marker {marker!r}"

    # Overview section must appear between 02 // Entry Paths and 04 // Connected Ecosystem.
    pos_entry = html.index("02 // Entry Paths")
    pos_ov_h = html.index('id="sec-overview-hierarchy"')
    pos_eco = html.index("04 // Connected Ecosystem")
    assert pos_entry < pos_ov_h < pos_eco, "expected #sec-overview-hierarchy between Entry Paths and Connected Ecosystem"

    # Zero duplicate HTML id attributes across the entire document.
    all_ids = re.findall(r'\bid="([^"]+)"', html)
    dups = sorted({x for x in all_ids if all_ids.count(x) > 1})
    assert not dups, f"duplicate HTML id attributes in index.html: {dups}"

    # Every iframe (including #ov-h-wf-frame) enforces sandbox="allow-scripts" with zero allow-same-origin.
    iframe_tags = re.findall(r"<iframe\b[^>]*>", html, re.I)
    assert len(iframe_tags) >= 3, f"expected bus inline, overlay, and overview iframes, found {len(iframe_tags)}"
    ov_iframe_matches = [t for t in iframe_tags if 'id="ov-h-wf-frame"' in t]
    assert len(ov_iframe_matches) == 1
    ov_iframe = ov_iframe_matches[0]
    assert 'data-src="./landing/workflow-graph-demo.html"' in ov_iframe
    assert not re.search(r'(?<!data-)src="', ov_iframe), f"#ov-h-wf-frame must lazy-load via data-src only: {ov_iframe}"
    for tag in iframe_tags:
        assert 'sandbox="allow-scripts"' in tag, f"iframe must enforce sandbox=\"allow-scripts\": {tag}"
        assert "allow-same-origin" not in tag.lower(), f"iframe must NEVER grant allow-same-origin: {tag}"

    # Pure-Python static verification (runs even on scrubbed CI runners without node on PATH).
    assert 'markerPrefix = "ha"' in runtime
    assert 'markerPrefix = "hb"' in runtime
    assert "hierMarkerDefs(markerPrefix, palette)" in runtime
    assert "url(#${markerPrefix}-arr-${mKey})" in runtime
    graph_a_block = runtime[runtime.index("export function renderHierarchyConceptSvg") : runtime.index("export function renderHierarchyScalingSvg")]
    graph_b_block = runtime[runtime.index("export function renderHierarchyScalingSvg") : runtime.index("export const START_STARTER_PROMPT")]
    assert "ha-arr-" not in graph_a_block and 'hierMarkerDefs("ha"' not in graph_a_block
    assert "hb-arr-" not in graph_b_block and 'hierMarkerDefs("hb"' not in graph_b_block
    assert '"ov-ha"' in controller
    assert '"ov-hb"' in controller
    assert "redrawOvHierarchyExplorer" in controller
    assert "stopOvHierarchyPlay" in controller
    assert "syncWfFrameTheme(ovWfFrame)" in controller

    # Optional Node ESM check when node is available on PATH.
    node_bin = shutil.which("node")
    if node_bin:
        mjs_url = (LANDING_DIR / "runtime.mjs").resolve().as_uri()
        node_script = (
            'globalThis.document = { documentElement: {} };\n'
            'globalThis.getComputedStyle = () => ({ getPropertyValue: () => "" });\n'
            f'import {{ renderHierarchyConceptSvg, renderHierarchyScalingSvg }} from "{mjs_url}";\n'
            'const ids = (svg) => [...svg.matchAll(/\\bid="([^"]+)"/g)].map(m => m[1]);\n'
            'const refs = (svg) => [...svg.matchAll(/marker-end="url\\(#([^)]+)\\)"/g)].map(m => m[1]);\n'
            'const a = renderHierarchyConceptSvg("root_mgr", null, null, null, "ha");\n'
            'const b = renderHierarchyScalingSvg("root_mgr", null, null, null, "hb");\n'
            'const oa = renderHierarchyConceptSvg("root_mgr", null, null, null, "ov-ha");\n'
            'const ob = renderHierarchyScalingSvg("root_mgr", null, null, null, "ov-hb");\n'
            'console.log(JSON.stringify({\n'
            '  ha: ids(a), hb: ids(b), ovHa: ids(oa), ovHb: ids(ob),\n'
            '  ra: refs(a), rb: refs(b), roa: refs(oa), rob: refs(ob),\n'
            '}));\n'
        )
        res = subprocess.run([node_bin, "--input-type=module", "-e", node_script], capture_output=True, text=True, check=False)
        assert res.returncode == 0, f"Node ESM check failed:\n{res.stderr}"
        parsed = json.loads(res.stdout)
        combined = parsed["ha"] + parsed["hb"] + parsed["ovHa"] + parsed["ovHb"]
        assert len(parsed["ha"]) == 5 and len(parsed["hb"]) == 5
        assert len(parsed["ovHa"]) == 5 and len(parsed["ovHb"]) == 5
        assert len(combined) == len(set(combined)), f"marker ID collision detected: {combined}"
        assert all(i.startswith("ov-ha-arr-") for i in parsed["ovHa"])
        assert all(i.startswith("ov-hb-arr-") for i in parsed["ovHb"])
        assert parsed["roa"] and set(parsed["roa"]).issubset(set(parsed["ovHa"]))
        assert parsed["rob"] and set(parsed["rob"]).issubset(set(parsed["ovHb"]))
        assert parsed["ra"] and set(parsed["ra"]).issubset(set(parsed["ha"]))
        assert parsed["rb"] and set(parsed["rb"]).issubset(set(parsed["hb"]))

    startup_html = (LANDING_DIR / "guides" / "agentteams-startup-guide.html").read_text(encoding="utf-8")
    for op_key in (
        "authorized_managers",
        "is_management_repo",
        "s10_cooldown_deprecated",
        "s10_cooldown_exempt_repos",
    ):
        assert op_key in startup_html, f"Rule 11(c) operator-only key {op_key!r} must be forbidden in startup guide"

    res = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "build_startup_guide_pdfs.py"), "--check"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, f"startup guide PDF check failed:\n{res.stdout}\n{res.stderr}"


def test_public_synthetic_allowlist_and_generic_exposure_guard() -> None:
    """Enforce zero-leak generic structural bans and positive synthetic team allowlist across scoped blocks."""
    html = (LANDING_DIR / "index.html").read_text(encoding="utf-8")
    runtime = (LANDING_DIR / "runtime.mjs").read_text(encoding="utf-8")
    controller = (LANDING_DIR / "controller.mjs").read_text(encoding="utf-8")
    preview_script = (REPO_ROOT / "scripts" / "build_workflow_graph_preview.py").read_text(encoding="utf-8")
    pdf_script = (REPO_ROOT / "scripts" / "build_startup_guide_pdfs.py").read_text(encoding="utf-8")
    coord_guide = (REPO_ROOT / "docs_src" / "cross-repository-coordination-guide.md").read_text(encoding="utf-8")
    editor_guide = (LANDING_DIR / "guides" / "agentteams-editor-setup-guide.html").read_text(encoding="utf-8")
    startup_guide = (LANDING_DIR / "guides" / "agentteams-startup-guide.html").read_text(encoding="utf-8")
    workflow_demo = (LANDING_DIR / "workflow-graph-demo.html").read_text(encoding="utf-8")

    bus_sec_match = re.search(r'<section id="view-bus"[^>]*>.*?</section>', html, re.S)
    assert bus_sec_match, "expected #view-bus section in index.html"
    bus_section = bus_sec_match.group(0)

    start_sec_match = re.search(r'<section id="view-start"[^>]*>.*?</section>', html, re.S)
    assert start_sec_match, "expected #view-start section in index.html"
    start_section = start_sec_match.group(0)

    ov_h_match = re.search(r'<section id="sec-overview-hierarchy"[^>]*>.*?</section>', html, re.S)
    assert ov_h_match, "expected #sec-overview-hierarchy section in index.html"
    ov_h_section = ov_h_match.group(0)

    bus_runtime_start = runtime.index("export const BUS_NODES")
    bus_runtime_end = runtime.index("// Lab A: Section Fencing")
    bus_runtime_block = runtime[bus_runtime_start:bus_runtime_end]
    track_ab_runtime_start = runtime.index("export const HIERARCHY_NODES")
    track_ab_runtime_block = runtime[track_ab_runtime_start:]

    scoped_texts = {
        "index.html#sec-overview-hierarchy": ov_h_section,
        "index.html#view-bus": bus_section,
        "index.html#view-start": start_section,
        "runtime.mjs#BUS": bus_runtime_block,
        "runtime.mjs#TRACK_AB": track_ab_runtime_block,
        "controller.mjs": controller,
        "scripts/build_workflow_graph_preview.py": preview_script,
        "scripts/build_startup_guide_pdfs.py": pdf_script,
        "docs_src/cross-repository-coordination-guide.md": coord_guide,
        "guides/agentteams-editor-setup-guide.html": editor_guide,
        "guides/agentteams-startup-guide.html": startup_guide,
        "landing/workflow-graph-demo.html": workflow_demo,
    }

    generic_ban_patterns = (
        r"\bvk-[a-z0-9_-]+\b",
        r"\b[a-z0-9_-]+[-_]collectors\b",
        r"/Users/[A-Za-z0-9_-]+",
        r"/home/[A-Za-z0-9_-]+",
        r"C:\\Users\\[A-Za-z0-9_-]+",
    )
    for name, text in scoped_texts.items():
        # Scripts legitimately define regex literals that match /Users/ or /home/ for OPSEC checking.
        patterns = generic_ban_patterns[:2] if name.startswith("scripts/") else generic_ban_patterns
        for pat in patterns:
            m = re.search(pat, text)
            assert m is None, f"generic exposure pattern {pat!r} matched {m.group(0)!r} in {name}"

    allowed_synthetic_slugs = {
        "root-fleet-manager",
        "domain-alpha-manager",
        "domain-beta-manager",
        "service-team-a1",
        "service-team-a2",
        "analytics-team-b1",
        "pipeline-team-b2",
        "platform-lib-c1",
        "my-project",
        "my-app",
        "team-alpha",
        "team-beta",
        "agentteams",
    }

    cli_slug_re = re.compile(r"(?:--from|--to|--team|--team-id)\s+([a-z0-9][a-z0-9_-]+)")
    for name in (
        "index.html#view-bus",
        "index.html#view-start",
        "runtime.mjs#BUS",
        "runtime.mjs#TRACK_AB",
        "scripts/build_workflow_graph_preview.py",
        "docs_src/cross-repository-coordination-guide.md",
    ):
        for slug in cli_slug_re.findall(scoped_texts[name]):
            assert slug in allowed_synthetic_slugs, (
                f"non-allowlisted team slug {slug!r} found in {name}; "
                f"must be one of {sorted(allowed_synthetic_slugs)}"
            )


def test_explorer_subnav_tabs_and_bus_decrypt_guide() -> None:
    """Feature A (.view-subnav across all 10 views) & Feature B (#sec-bus-decrypt in view-bus)."""
    html = (LANDING_DIR / "index.html").read_text(encoding="utf-8")
    runtime = (LANDING_DIR / "runtime.mjs").read_text(encoding="utf-8")
    controller = (LANDING_DIR / "controller.mjs").read_text(encoding="utf-8")

    expected_views = {
        "view-overview": [
            "sec-overview-proof",
            "sec-overview-properties",
            "sec-overview-audience",
            "sec-overview-hierarchy",
            "sec-overview-suite",
        ],
        "view-start": ["sec-start-pdf", "sec-start-install", "sec-start-onboard"],
        "view-topology": ["sec-topology-lab", "sec-topology-table"],
        "view-wasm": ["sec-wasm-arch", "sec-wasm-controls", "sec-wasm-table"],
        "view-labs": ["sec-labs-selector", "sec-labs-stage"],
        "view-ci": ["sec-ci-local", "sec-ci-dashboard", "sec-ci-table"],
        "view-bus": ["sec-bus-arch", "sec-bus-hierarchy", "sec-bus-workflows", "sec-bus-decrypt"],
        "view-governance": ["sec-gov-gate", "sec-gov-ledger"],
        "view-api": ["sec-api-search", "sec-api-results"],
        "view-docs": ["sec-docs-book", "sec-docs-guides", "sec-docs-ecosystem"],
    }

    # Split out each top-level <section id="view-..." class="view"> block cleanly.
    view_starts = list(re.finditer(r'<section id="(view-[a-z]+)" class="view"[^>]*>', html))
    assert [m.group(1) for m in view_starts] == list(expected_views.keys())
    for idx, match in enumerate(view_starts):
        vid = match.group(1)
        start = match.start()
        end = view_starts[idx + 1].start() if idx + 1 < len(view_starts) else html.index("</main>")
        block = html[start:end]
        assert 'class="view-subnav"' in block, f"{vid} missing .view-subnav"
        assert 'class="subnav-tabs" role="tablist"' in block, f"{vid} missing .subnav-tabs role=tablist"
        assert 'aria-current="location"' in block, f"{vid} missing initial aria-current=location"
        targets = re.findall(r'data-subnav-target="(sec-[a-z0-9-]+)"', block)
        assert targets == expected_views[vid], f"{vid} subnav targets mismatch: {targets} != {expected_views[vid]}"
        for tid in targets:
            assert f'id="{tid}"' in block, f"{vid} subnav target #{tid} missing inside {vid}"

    # CSS sticky & scroll-margin-top + flush header mesh + controller scroll-spy & keyboard nav
    assert ".view-subnav {" in html
    assert "position: sticky;" in html
    assert "top: calc(var(--topbar-h) - 1px);" in html
    assert "overflow-x: clip;" in html
    assert "scroll-padding-top: 0;" in html
    assert "scroll-margin-top: calc(var(--topbar-h) + var(--subnav-h) + 12px);" in html
    assert "Math.floor(topbar.getBoundingClientRect().height)" in controller
    assert "scrollToSection(" in controller
    assert "scrollTabIntoContainer(" in controller
    assert "updateSubnavFromScroll(" in controller
    assert "subnavLockUntil" in controller
    assert "tab.scrollIntoView(" not in controller, "tab.scrollIntoView cancels window smooth scroll on sticky subnav"
    for sym in (
        "IntersectionObserver",
        "activateSubnavForView",
        "ArrowLeft",
        "ArrowRight",
        'aria-current", "location"',
        "#/bus/decrypt",
    ):
        assert sym in controller, f"missing Feature A/B controller symbol {sym!r}"

    # Feature B: #sec-bus-decrypt positioned after #sec-bus-workflows and before .ceiling-banner/.action-group-docs
    bus_start = html.index('<section id="view-bus" class="view"')
    bus_end = html.index('<section id="view-governance" class="view"')
    bus_block = html[bus_start:bus_end]
    pos_wf = bus_block.index('id="sec-bus-workflows"')
    pos_dec = bus_block.index('id="sec-bus-decrypt"')
    pos_ceil = bus_block.index('class="ceiling-banner"')
    pos_docs = bus_block.index('class="action-group-docs"')
    assert pos_wf < pos_dec < pos_ceil < pos_docs, (
        "#sec-bus-decrypt must sit immediately after #sec-bus-workflows and before .ceiling-banner/.action-group-docs"
    )

    for marker in (
        'id="dec-mode-sealed"',
        'id="dec-mode-open"',
        'id="dec-env-preview"',
        'id="dec-team"',
        'id="dec-path"',
        'id="dec-folder"',
        'id="dec-env-id"',
        'id="dec-safety-pill"',
        'id="dec-copy-btn"',
        'id="dec-copy-toast"',
        'id="dec-cmd-out"',
        'id="dec-trouble-q"',
        'id="dec-trouble-body"',
    ):
        assert marker in bus_block, f"missing Feature B marker {marker!r} in view-bus"

    # DOM security (XSS): renderDecryptTroubleshooting must use createElement + textContent and NEVER innerHTML.
    trouble_fn_start = controller.index("function renderDecryptTroubleshooting()")
    trouble_fn_end = controller.index("function renderDecryptGuide()")
    trouble_fn = controller[trouble_fn_start:trouble_fn_end]
    assert "document.createElement" in trouble_fn
    assert ".textContent" in trouble_fn
    assert "innerHTML" not in trouble_fn, "renderDecryptTroubleshooting must NEVER use innerHTML"

    # Zero external <script>, <link>, or <img> requests and zero /Users/<name> paths across landing assets.
    ext_asset_re = re.compile(r'<(?:script|link|img)\b[^>]+(?:src|href)=["\']https?://', re.I)
    user_path_re = re.compile(r"/Users/[A-Za-z0-9_-]+")
    for name, text in (("index.html", html), ("controller.mjs", controller), ("runtime.mjs", runtime)):
        assert ext_asset_re.search(text) is None, f"external script/link/img URL found in {name}"
        assert user_path_re.search(text) is None, f"/Users/<name> path found in {name}"

    # Optional Node ESM functional check for buildDecryptCommand() when node is available.
    node_bin = shutil.which("node")
    if node_bin:
        mjs_url = (LANDING_DIR / "runtime.mjs").resolve().as_uri()
        node_script = (
            f'import {{ buildDecryptCommand, DECRYPT_TROUBLESHOOTING_ROWS, DECRYPT_ENVELOPE_SAMPLES }} from "{mjs_url}";\n'
            'const r1 = buildDecryptCommand({ team: "service-team-a1", pathId: "dashboard" });\n'
            'const r2 = buildDecryptCommand({ team: "service-team-a1", pathId: "peek", folder: "cur", envId: "20261224T120000Z-abc; rm -rf /" });\n'
            'const r3 = buildDecryptCommand({ team: "service-team-a1", pathId: "claim" });\n'
            'const r4 = buildDecryptCommand({ team: "service-team-a1", pathId: "pointer" });\n'
            'console.log(JSON.stringify({ r1, r2, r3, r4, rows: DECRYPT_TROUBLESHOOTING_ROWS.length, sealed: !!DECRYPT_ENVELOPE_SAMPLES.sealed.json, dec: !!DECRYPT_ENVELOPE_SAMPLES.decrypted.json }));\n'
        )
        res = subprocess.run([node_bin, "--input-type=module", "-e", node_script], capture_output=True, text=True, check=False)
        assert res.returncode == 0, f"Node ESM decrypt check failed:\n{res.stderr}"
        parsed = json.loads(res.stdout)
        assert parsed["rows"] == 5
        assert parsed["sealed"] and parsed["dec"]
        assert parsed["r1"]["safetyCls"] == "ok" and "--decrypt-workflows" in parsed["r1"]["cmd"]
        assert parsed["r2"]["safetyCls"] == "ok" and "rm -rf" not in parsed["r2"]["cmd"] and "20261224T120000Z-abcrm-rf.json" in parsed["r2"]["cmd"] and "decrypt_claimed_if_needed" in parsed["r2"]["cmd"]
        assert parsed["r3"]["safetyCls"] == "warn" and "MUTATES QUEUE" in parsed["r3"]["safetyText"]
        assert parsed["r4"]["safetyCls"] == "ok" and "coord_read_pointer" in parsed["r4"]["cmd"]
