#!/usr/bin/env python3
"""Deterministic synthetic workflow communications graph preview generator.

Builds a 100% synthetic ``agent-comm-graph/v1`` dataset depicting a 4-swimlane
hierarchical fleet cascade (``root-fleet-manager`` -> ``domain-alpha-manager`` ->
``service-team-a1`` & ``service-team-a2``), validates it via
``agentteams.comm_graph.validate_dataset()``, renders the offline viewer via
``agentteams.comm_graph.render_viewer_html()``, and captures a dark-theme PNG
screenshot at ``docs_src/landing/workflow-graph-preview.png`` with all external
network requests blocked.

Use ``--check`` in CI (browser-free) to verify the synthetic dataset and the
committed PNG's magic bytes, dimensions, and byte budget (<= 350 KiB).
"""
from __future__ import annotations

import argparse
import io
import struct
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from agentteams.comm_graph import SCHEMA_VERSION, render_viewer_html, validate_dataset

OUTPUT_PNG = REPO_ROOT / "docs_src" / "landing" / "workflow-graph-preview.png"
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
MAX_PNG_BYTES = 350 * 1024
VIEWPORT_WIDTH = 1440
VIEWPORT_HEIGHT = 820


def build_synthetic_dataset() -> dict[str, Any]:
    """Return a 100% synthetic, domain-neutral ``agent-comm-graph/v1`` dataset."""
    return {
        "schema": SCHEMA_VERSION,
        "id": "2026-W20-alpha-schema-rollout",
        "title": "Cross-Team Schema Rollout & Canary Verification",
        "subtitle": "Synthetic 4-lane hierarchical cascade (root-fleet-manager -> domain-alpha-manager -> service-team-a1 & service-team-a2)",
        "badges": [
            {"label": "Messages", "value": "10"},
            {"label": "Swimlanes", "value": "4"},
            {"label": "Crypto", "value": "enc_version=3 (PQ-HPKE + ML-DSA-87)"},
            {"label": "Data", "value": "100% Synthetic"},
        ],
        "categories": [
            {"id": "bus", "label": "Maildir Bus E2EE", "color": "var(--chart-1)"},
            {"id": "directive", "label": "Signed Directive", "color": "var(--chart-2)"},
            {"id": "governance", "label": "Governance Audit", "color": "var(--chart-3)"},
            {"id": "escalation", "label": "Escalation / Funnel", "color": "var(--chart-4)"},
        ],
        "lanes": [
            {
                "id": "root-fleet-manager",
                "label": "root-fleet-manager",
                "sub": "Root Orchestrator & @repo-liaison",
                "y": 78,
            },
            {
                "id": "domain-alpha-manager",
                "label": "domain-alpha-manager",
                "sub": "Delegated Sub-Manager · Mode 2B",
                "y": 196,
            },
            {
                "id": "service-team-a1",
                "label": "service-team-a1",
                "sub": "Managed Service Team · Leaf",
                "y": 314,
            },
            {
                "id": "service-team-a2",
                "label": "service-team-a2",
                "sub": "Managed Service Team · Leaf",
                "y": 432,
            },
        ],
        "nodes": [
            {
                "id": "N1",
                "step": "1",
                "phase": "Impact & Spec",
                "category": "governance",
                "lane": "root-fleet-manager",
                "col": 0,
                "laneOffset": 0,
                "time": "09:15 UTC",
                "shortLabel": "Liaison Impact",
                "subLabel": "read/search · S-2",
                "from": "root-fleet-manager (@repo-liaison)",
                "to": "root-fleet-manager (@orchestrator)",
                "channel": "Local Protocol 1 Audit",
                "auth": "R1 / Invariant I-2 (read-only)",
                "msgId": "20260514T091500Z-a101f001",
                "inReplyTo": None,
                "blocked": False,
                "summary": "Read-only @repo-liaison audits adjacent-repos.md and drafts the v2 schema rollout spec for Domain Alpha.",
                "fullText": (
                    "Protocol 1 impact assessment complete. Target domain: domain-alpha-manager "
                    "(non-transitive delegation to service-team-a1 and service-team-a2). "
                    "Committed spec at ~/workspaces/root-fleet-manager/references/cross-orchestrator-requests/2026-W20-schema-v2.md."
                ),
            },
            {
                "id": "N2",
                "step": "2",
                "phase": "Root Dispatch",
                "category": "directive",
                "lane": "root-fleet-manager",
                "col": 1,
                "laneOffset": 0,
                "time": "09:18 UTC",
                "shortLabel": "enc_v3 Dispatch",
                "subLabel": "HMAC · SHA-256",
                "from": "root-fleet-manager (@orchestrator)",
                "to": "domain-alpha-manager (@orchestrator)",
                "channel": "Maildir Bus (enc_version=3)",
                "auth": "ML-DSA-87 + HMAC exact task_scope",
                "msgId": "20260514T091800Z-a101f002",
                "inReplyTo": "20260514T091500Z-a101f001",
                "blocked": False,
                "summary": "Root orchestrator enqueues an x25519-mlkem768 + ML-DSA-87 envelope with Rule S-2 pointer and bounded directive.",
                "fullText": (
                    "Dispatched schema-v2 rollout pointer (sha256: 9f86d081...c4e2) to domain-alpha-manager "
                    "with bounded non-destructive directive scope `rollout-schema-v2-alpha`."
                ),
            },
            {
                "id": "N3",
                "step": "3",
                "phase": "Canary & Gate",
                "category": "governance",
                "lane": "domain-alpha-manager",
                "col": 2,
                "laneOffset": 0,
                "time": "09:24 UTC",
                "shortLabel": "Canary + PASS",
                "subLabel": "bilateral roster",
                "from": "domain-alpha-manager (@security)",
                "to": "domain-alpha-manager (@orchestrator)",
                "channel": "Bilateral Roster & D3 Gate",
                "auth": "authorized-managers.txt + @security PASS",
                "msgId": "20260514T092400Z-a101f003",
                "inReplyTo": "20260514T091800Z-a101f002",
                "blocked": False,
                "summary": "Sub-manager verifies root-fleet-manager in authorized-managers.txt, runs canary schema check, and records @security PASS.",
                "fullText": (
                    "Bilateral roster verified (O_NOFOLLOW). Canary fixture passed schema-v2 validation "
                    "on commit a1b2c3d. Recorded @security PASS for delegated fan-out to service-team-a1 and service-team-a2."
                ),
            },
            {
                "id": "N4",
                "step": "4",
                "phase": "Delegated Fan-Out",
                "category": "bus",
                "lane": "service-team-a1",
                "col": 3,
                "laneOffset": 0,
                "time": "09:28 UTC",
                "shortLabel": "Fan-Out -> A1",
                "subLabel": "Mode 2B worktree",
                "from": "domain-alpha-manager (@orchestrator)",
                "to": "service-team-a1 (@orchestrator)",
                "channel": "Maildir Bus (enc_version=3)",
                "auth": "ML-DSA-87 · Tier-6 C-4 pointer",
                "msgId": "20260514T092800Z-a101f004",
                "inReplyTo": "20260514T092400Z-a101f003",
                "blocked": False,
                "summary": "Delegated sub-manager fans out the verified schema-v2 pointer to service-team-a1 inside its domain boundary.",
                "fullText": (
                    "Apply schema-v2 adapter update on isolated feature branch feat/schema-v2-a1. "
                    "Pointer: ~/workspaces/domain-alpha-manager/references/cross-orchestrator-requests/2026-W20-schema-v2.md."
                ),
            },
            {
                "id": "N5",
                "step": "5",
                "phase": "Delegated Fan-Out",
                "category": "bus",
                "lane": "service-team-a2",
                "col": 3,
                "laneOffset": 0,
                "time": "09:29 UTC",
                "shortLabel": "Fan-Out -> A2",
                "subLabel": "Mode 2B worktree",
                "from": "domain-alpha-manager (@orchestrator)",
                "to": "service-team-a2 (@orchestrator)",
                "channel": "Maildir Bus (enc_version=3)",
                "auth": "ML-DSA-87 · Tier-6 C-4 pointer",
                "msgId": "20260514T092900Z-a101f005",
                "inReplyTo": "20260514T092400Z-a101f003",
                "blocked": False,
                "summary": "Delegated sub-manager fans out the verified schema-v2 pointer to service-team-a2 in parallel.",
                "fullText": (
                    "Apply schema-v2 serialization update on isolated feature branch feat/schema-v2-a2. "
                    "Pointer: ~/workspaces/domain-alpha-manager/references/cross-orchestrator-requests/2026-W20-schema-v2.md."
                ),
            },
            {
                "id": "N6",
                "step": "6",
                "phase": "Upward Funnel",
                "category": "escalation",
                "lane": "service-team-a2",
                "col": 4,
                "laneOffset": 0,
                "time": "09:35 UTC",
                "shortLabel": "Schema Blocked",
                "subLabel": "coord_ack(blocked)",
                "from": "service-team-a2 (@orchestrator)",
                "to": "domain-alpha-manager (@orchestrator)",
                "channel": "Upward Query Funnel",
                "auth": "Rostered Manager Edge (non-transitive)",
                "msgId": "20260514T093500Z-a101f006",
                "inReplyTo": "20260514T092900Z-a101f005",
                "blocked": True,
                "summary": "service-team-a2 detects an optional-field nullability ambiguity and funnels the blockage upward to domain-alpha-manager.",
                "fullText": (
                    "Outcome: blocked. Field `event_epoch` allows null in legacy fixtures but v2 spec omits nullability rule. "
                    "Routing upward to rostered manager domain-alpha-manager instead of interrupting the operator."
                ),
            },
            {
                "id": "N7",
                "step": "7",
                "phase": "Upward Funnel",
                "category": "escalation",
                "lane": "domain-alpha-manager",
                "col": 4,
                "laneOffset": 0,
                "time": "09:39 UTC",
                "shortLabel": "Resolve Guidance",
                "subLabel": "escalation.log",
                "from": "domain-alpha-manager (@orchestrator)",
                "to": "service-team-a2 (@orchestrator)",
                "channel": "Maildir Bus (enc_version=3)",
                "auth": "ML-DSA-87 · Logged Resolution",
                "msgId": "20260514T093900Z-a101f007",
                "inReplyTo": "20260514T093500Z-a101f006",
                "blocked": False,
                "summary": "Sub-manager resolves the domain-scoped ambiguity, logs it in orchestrator-escalation.log.csv, and unblocks service-team-a2.",
                "fullText": (
                    "Keep `event_epoch` nullable during the v2 transition window and emit a deprecation counter. "
                    "Decision recorded in references/orchestrator-escalation.log.csv for session-close review."
                ),
            },
            {
                "id": "N8",
                "step": "8",
                "phase": "Verification & Ack",
                "category": "governance",
                "lane": "service-team-a1",
                "col": 4,
                "laneOffset": 0,
                "time": "09:44 UTC",
                "shortLabel": "A1 --local-ci",
                "subLabel": "b4d9e21 · PASS",
                "from": "service-team-a1 (@orchestrator)",
                "to": "domain-alpha-manager (@orchestrator)",
                "channel": "Maildir Bus Reply",
                "auth": "ML-DSA-87 + Clean-Room CI Receipt",
                "msgId": "20260514T094400Z-a101f008",
                "inReplyTo": "20260514T092800Z-a101f004",
                "blocked": False,
                "summary": "service-team-a1 passes clean-room agentteams --local-ci and replies with branch feat/schema-v2-a1 (b4d9e21).",
                "fullText": (
                    "Feature branch feat/schema-v2-a1 ready at commit b4d9e21. "
                    "agentteams --local-ci receipt verified; zero trust-root diffs; awaiting hub merge approval."
                ),
            },
            {
                "id": "N9",
                "step": "9",
                "phase": "Verification & Ack",
                "category": "governance",
                "lane": "service-team-a2",
                "col": 5,
                "laneOffset": 0,
                "time": "09:47 UTC",
                "shortLabel": "A2 --local-ci",
                "subLabel": "c7e1f04 · PASS",
                "from": "service-team-a2 (@orchestrator)",
                "to": "domain-alpha-manager (@orchestrator)",
                "channel": "Maildir Bus Reply",
                "auth": "ML-DSA-87 + Clean-Room CI Receipt",
                "msgId": "20260514T094700Z-a101f009",
                "inReplyTo": "20260514T093900Z-a101f007",
                "blocked": False,
                "summary": "service-team-a2 applies the nullable transition rule, passes --local-ci, and replies with commit c7e1f04.",
                "fullText": (
                    "Feature branch feat/schema-v2-a2 ready at commit c7e1f04. "
                    "agentteams --local-ci receipt verified; zero trust-root diffs; awaiting hub merge approval."
                ),
            },
            {
                "id": "N10",
                "step": "10",
                "phase": "Rollup",
                "category": "bus",
                "lane": "root-fleet-manager",
                "col": 5,
                "laneOffset": 0,
                "time": "09:51 UTC",
                "shortLabel": "Hub Rollup Reply",
                "subLabel": "2/2 leafs green",
                "from": "domain-alpha-manager (@orchestrator)",
                "to": "root-fleet-manager (@orchestrator)",
                "channel": "Maildir Bus Reply",
                "auth": "ML-DSA-87 · Hub Summary",
                "msgId": "20260514T095100Z-a101f010",
                "inReplyTo": "20260514T091800Z-a101f002",
                "blocked": False,
                "summary": "domain-alpha-manager converges both leaf receipts and returns a single consolidated status report to root-fleet-manager.",
                "fullText": (
                    "Domain Alpha schema-v2 wave complete: service-team-a1 (b4d9e21) and service-team-a2 (c7e1f04) "
                    "both green on --local-ci. 1 domain ambiguity self-resolved and logged; ready for operator review."
                ),
            },
        ],
        "edges": [
            {"from": "N1", "to": "N2", "label": "Protocol 1 spec"},
            {"from": "N2", "to": "N3", "label": "enc_v3 pointer"},
            {"from": "N3", "to": "N4", "label": "fan-out A1"},
            {"from": "N3", "to": "N5", "label": "fan-out A2"},
            {"from": "N5", "to": "N6", "label": "blocked query"},
            {"from": "N6", "to": "N7", "label": "escalate up"},
            {"from": "N7", "to": "N9", "label": "unblock A2"},
            {"from": "N4", "to": "N8", "label": "local-ci pass"},
            {"from": "N8", "to": "N10", "label": "converge A1"},
            {"from": "N9", "to": "N10", "label": "converge A2"},
        ],
        "agentRoles": [
            {
                "color": "var(--chart-1)",
                "title": "Maildir Bus E2EE",
                "desc": "Atomic ~/.agentteams/bus delivery using x25519-mlkem768 + ML-DSA-87 envelopes and Rule S-2 SHA-256 pointers.",
            },
            {
                "color": "var(--chart-2)",
                "title": "Signed Directive",
                "desc": "Out-of-band HMAC directive authorizing one exact non-destructive task_scope after bilateral roster verification.",
            },
            {
                "color": "var(--chart-3)",
                "title": "Governance Audit",
                "desc": "Read-only @repo-liaison impact review, @security PASS checks, and clean-room --local-ci verification.",
            },
            {
                "color": "var(--chart-4)",
                "title": "Escalation / Funnel",
                "desc": "Upward blockage routing along rostered manager edges so sub-managers self-resolve domain questions first.",
            },
        ],
        "interpretation": {
            "overview": (
                "Root manager delegates a schema rollout to domain-alpha-manager, which fans out to two "
                "leaf service teams, resolves one ambiguity via the upward query funnel, and returns a single green rollup."
            ),
            "emergentDynamics": [
                "Non-transitive delegation keeps root-fleet-manager communicating solely with domain-alpha-manager.",
                "Upward query funnel prevented a routine nullability question from interrupting the human operator.",
                "Both leaf teams converged on clean-room --local-ci receipts before any merge approval request.",
            ],
            "chapters": [
                {
                    "id": "ch-dispatch",
                    "title": "1. Root Spec & Canary",
                    "nodeIds": ["N1", "N2", "N3"],
                    "summary": "Read-only liaison drafts the spec, root dispatches enc_v3 pointer, and sub-manager clears canary.",
                },
                {
                    "id": "ch-fanout-funnel",
                    "title": "2. Fan-Out & Query Funnel",
                    "nodeIds": ["N4", "N5", "N6", "N7"],
                    "summary": "Sub-manager fans out to two leaf teams and self-resolves a nullability ambiguity escalated by Team A2.",
                },
                {
                    "id": "ch-convergence",
                    "title": "3. Local CI & Rollup",
                    "nodeIds": ["N8", "N9", "N10"],
                    "summary": "Both leaf teams pass clean-room --local-ci and converge into one hub status report.",
                },
            ],
            "groups": [
                {
                    "id": "grp-fanout",
                    "kind": "fan-out",
                    "kindLabel": "Delegated Fan-Out",
                    "title": "Domain Alpha Parallel Dispatch",
                    "nodeIds": ["N3", "N4", "N5"],
                    "summary": "Sub-manager dispatches verified schema-v2 pointers to both rostered leaf teams in parallel.",
                    "takeaway": "Sub-managers fan out inside their own delegation boundary without root bypass.",
                },
                {
                    "id": "grp-funnel",
                    "kind": "call-and-response",
                    "kindLabel": "Upward Query Funnel",
                    "title": "Resolve-First Ambiguity Handling",
                    "nodeIds": ["N6", "N7"],
                    "summary": "service-team-a2 escalates a schema question upward; domain-alpha-manager resolves and logs it.",
                    "takeaway": "Routine ambiguities resolve one tier up without interrupting the operator.",
                },
                {
                    "id": "grp-converge",
                    "kind": "convergence",
                    "kindLabel": "Rollup Convergence",
                    "title": "Clean-Room CI Convergence",
                    "nodeIds": ["N8", "N9", "N10"],
                    "summary": "Both leaf receipts converge into a single consolidated reply to root-fleet-manager.",
                    "takeaway": "Hub rollup compresses N leaf updates into one operator-ready summary.",
                },
            ],
        },
    }


def inspect_png(path: Path) -> tuple[int, int, int]:
    """Validate PNG magic bytes and return ``(width, height, size_bytes)``."""
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Expected regular PNG file at {path}")
    raw = path.read_bytes()
    if len(raw) < 24 or not raw.startswith(PNG_MAGIC):
        raise ValueError(f"Invalid PNG magic header in {path}")
    if raw[12:16] != b"IHDR":
        raise ValueError(f"Missing IHDR chunk in {path}")
    width, height = struct.unpack(">II", raw[16:24])
    if width <= 0 or height <= 0:
        raise ValueError(f"Invalid PNG dimensions {width}x{height} in {path}")
    if len(raw) > MAX_PNG_BYTES:
        raise ValueError(
            f"PNG exceeds {MAX_PNG_BYTES} byte budget: {len(raw)} bytes ({path})"
        )
    return width, height, len(raw)


def _optimize_png_bytes(png_bytes: bytes) -> bytes:
    """Losslessly or cleanly palette-optimize PNG bytes if needed to stay <= MAX_PNG_BYTES."""
    if len(png_bytes) <= MAX_PNG_BYTES:
        return png_bytes
    try:
        from PIL import Image
    except ImportError:
        return png_bytes
    img = Image.open(io.BytesIO(png_bytes))
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True, compress_level=9)
    opt = buf.getvalue()
    if len(opt) <= MAX_PNG_BYTES:
        return opt
    # Palette-quantize with 256 colors for crisp UI diagrams while keeping sharp text.
    q = img.convert("RGB").quantize(colors=256, method=Image.Quantize.MEDIANCUT)
    buf2 = io.BytesIO()
    q.save(buf2, format="PNG", optimize=True, compress_level=9)
    return buf2.getvalue()


def render_preview_png(output_path: Path = OUTPUT_PNG) -> tuple[int, int, int]:
    """Render the synthetic workflow graph HTML in offline headless Chromium and save PNG."""
    ds = build_synthetic_dataset()
    validate_dataset(ds)
    viewer_html = render_viewer_html(
        [ds],
        viewer_title="Workflow Communications Graph — Synthetic Fleet Cascade (agent-comm-graph/v1)",
        app_heading="Workflow Communications Graph",
        dataset_label="Workflow:",
    )

    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError(
            "Playwright is required to regenerate the screenshot. "
            "Install playwright and Chromium (`pip install playwright && playwright install chromium`), "
            "or run with `--check` in browser-free CI."
        ) from exc

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            context = browser.new_context(
                viewport={"width": VIEWPORT_WIDTH, "height": VIEWPORT_HEIGHT},
                device_scale_factor=2,
                color_scheme="dark",
            )
            page = context.new_page()

            def _block_external(route: Any) -> None:
                url = route.request.url
                if url.startswith(("about:", "data:")):
                    route.continue_()
                else:
                    route.abort()

            page.route("**/*", _block_external)
            page.set_content(viewer_html, wait_until="load")
            page.wait_for_selector("svg", timeout=10000)
            # Ensure dark Obsidian aesthetic if the viewer honors a theme toggle or data-theme.
            page.evaluate(
                "() => { document.documentElement.setAttribute('data-theme', 'dark'); }"
            )
            page.wait_for_timeout(200)
            raw_png = page.screenshot(type="png", full_page=False)
        finally:
            browser.close()

    final_png = _optimize_png_bytes(raw_png)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(final_png)
    return inspect_png(output_path)


def check_preview(output_path: Path = OUTPUT_PNG) -> int:
    """Browser-free CI check: validate synthetic dataset and inspect committed PNG."""
    ds = build_synthetic_dataset()
    validate_dataset(ds)
    # Also verify HTML renders cleanly with zero OPSEC/external-URL violations.
    render_viewer_html([ds])
    w, h, size = inspect_png(output_path)
    print(
        f"OK: {output_path.relative_to(REPO_ROOT)} ({w}x{h} px, {size:,} bytes <= {MAX_PNG_BYTES:,} bytes)"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build or check the synthetic workflow communications graph preview PNG."
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Validate the synthetic dataset and committed PNG without launching a browser.",
    )
    args = parser.parse_args(argv)
    if args.check:
        return check_preview()
    w, h, size = render_preview_png()
    print(
        f"Generated {OUTPUT_PNG.relative_to(REPO_ROOT)} ({w}x{h} px, {size:,} bytes)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
