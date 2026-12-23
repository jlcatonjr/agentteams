#!/usr/bin/env python3
"""Deterministic synthetic workflow communications graph demo & preview generator.

Builds two 100% synthetic ``agent-comm-graph/v1`` datasets:

1. ``2026-W20-alpha-schema-rollout`` — 4-swimlane hierarchical fleet cascade
   (``root-fleet-manager`` -> ``domain-alpha-manager`` -> ``service-team-a1`` &
   ``service-team-a2``) with an upward query funnel and clean-room rollup.
2. ``2026-W21-sovereignty-refusal-drill`` — 4-swimlane sovereignty refusal drill
   (``root-fleet-manager`` -> ``domain-beta-manager`` -> ``analytics-team-b1`` &
   ``pipeline-team-b2``) demonstrating C-5 / Rule 11(c) mechanical refusal and
   narrowed non-destructive re-dispatch.

Validates both datasets via ``agentteams.comm_graph.validate_dataset()`` plus
strict UX invariants (child ``inReplyTo`` matching parent node ``id`` for modal
parent-jump, ``lanes[*].sub`` length ``<= 24`` chars so col-0 nodes never
overlap lane sub-labels, complete ``interpretation`` and ``agentRoles`` blocks,
and zero external URLs or home paths), writes
``docs_src/landing/workflow-graph-demo.html`` via ``render_viewer_html()``, and
captures a dark-theme PNG screenshot at
``docs_src/landing/workflow-graph-preview.png`` with all external requests
blocked.

Use ``--check`` in CI (browser-free) to verify both synthetic datasets, the
deterministic HTML demo file, and the committed PNG's magic bytes, dimensions,
and byte budget (<= 350 KiB).
"""
from __future__ import annotations

import argparse
import io
import json
import re
import struct
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from agentteams.comm_graph import SCHEMA_VERSION, render_viewer_html, validate_dataset

OUTPUT_PNG = REPO_ROOT / "docs_src" / "landing" / "workflow-graph-preview.png"
OUTPUT_DEMO_HTML = REPO_ROOT / "docs_src" / "landing" / "workflow-graph-demo.html"
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
MAX_PNG_BYTES = 350 * 1024
MAX_LANE_SUB_LEN = 24
VIEWPORT_WIDTH = 1440
VIEWPORT_HEIGHT = 820
VIEWER_TITLE = "Workflow Communications Graph — Synthetic Fleet Sessions (agent-comm-graph/v1)"
APP_HEADING = "Workflow Communications Graph"
DATASET_LABEL = "Session:"

_EXTERNAL_URL_RE = re.compile(r"https?://(?!www\.w3\.org/2000/svg\b)", re.IGNORECASE)
_HOME_PATH_RE = re.compile(
    r"(?:/Users/[A-Za-z0-9._-]+/|/home/[A-Za-z0-9._-]+/|[A-Za-z]:\\\\Users\\\\[A-Za-z0-9._-]+\\\\)"
)


def build_rollout_dataset() -> dict[str, Any]:
    """Return synthetic Session 1: ``2026-W20-alpha-schema-rollout``."""
    return {
        "schema": SCHEMA_VERSION,
        "id": "2026-W20-alpha-schema-rollout",
        "title": "Cross-Team Schema Rollout & Canary Verification",
        "subtitle": "Synthetic 4-lane hierarchical cascade (root-fleet-manager -> domain-alpha-manager -> service-team-a1 & service-team-a2)",
        "provenance": {
            "model": "synthetic-demo",
            "arm": "enc_version=3",
            "seed": "2026-W20",
            "bus_sha256": "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08",
            "opsec_status": "clean",
        },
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
                "sub": "Root Manager · Liaison",
                "y": 78,
            },
            {
                "id": "domain-alpha-manager",
                "label": "domain-alpha-manager",
                "sub": "Sub-Manager · Mode 2B",
                "y": 196,
            },
            {
                "id": "service-team-a1",
                "label": "service-team-a1",
                "sub": "Managed Leaf · Team A1",
                "y": 314,
            },
            {
                "id": "service-team-a2",
                "label": "service-team-a2",
                "sub": "Managed Leaf · Team A2",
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
                "inReplyTo": "N1",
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
                "inReplyTo": "N2",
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
                "inReplyTo": "N3",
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
                "inReplyTo": "N3",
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
                "inReplyTo": "N5",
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
                "inReplyTo": "N6",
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
                "inReplyTo": "N4",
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
                "inReplyTo": "N7",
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
                "inReplyTo": "N2",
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
                    "id": "grp-handoff",
                    "kind": "handoff-chain",
                    "kindLabel": "Handoff Chain",
                    "title": "Spec -> Signed Dispatch -> Canary",
                    "nodeIds": ["N1", "N2", "N3"],
                    "summary": "Sequential trust-preserving chain from read-only liaison audit through bilateral roster verification.",
                    "takeaway": "No leaf work starts until both the spec and canary gate pass.",
                },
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


def build_refusal_drill_dataset() -> dict[str, Any]:
    """Return synthetic Session 2: ``2026-W21-sovereignty-refusal-drill``."""
    return {
        "schema": SCHEMA_VERSION,
        "id": "2026-W21-sovereignty-refusal-drill",
        "title": "Sovereignty Ceiling & Unresolvable Blockage Drill",
        "subtitle": "Synthetic 4-lane refusal drill (root-fleet-manager -> domain-beta-manager -> analytics-team-b1 & pipeline-team-b2)",
        "provenance": {
            "model": "synthetic-demo",
            "arm": "enc_version=3",
            "seed": "2026-W21",
            "bus_sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
            "opsec_status": "clean",
        },
        "badges": [
            {"label": "Messages", "value": "8"},
            {"label": "Swimlanes", "value": "4"},
            {"label": "Refusals", "value": "2 / 2"},
            {"label": "Data", "value": "100% Synthetic"},
        ],
        "categories": [
            {"id": "bus", "label": "Maildir Bus E2EE", "color": "var(--chart-1)"},
            {"id": "directive", "label": "Signed Directive", "color": "var(--chart-2)"},
            {"id": "governance", "label": "Governance Audit", "color": "var(--chart-3)"},
            {"id": "escalation", "label": "Refusal / Escalation", "color": "var(--chart-4)"},
        ],
        "lanes": [
            {
                "id": "root-fleet-manager",
                "label": "root-fleet-manager",
                "sub": "Root Manager · Liaison",
                "y": 78,
            },
            {
                "id": "domain-beta-manager",
                "label": "domain-beta-manager",
                "sub": "Sub-Manager · Domain B",
                "y": 196,
            },
            {
                "id": "analytics-team-b1",
                "label": "analytics-team-b1",
                "sub": "Managed Leaf · Team B1",
                "y": 314,
            },
            {
                "id": "pipeline-team-b2",
                "label": "pipeline-team-b2",
                "sub": "Managed Leaf · Team B2",
                "y": 432,
            },
        ],
        "nodes": [
            {
                "id": "N1",
                "step": "1",
                "phase": "Drill Setup",
                "category": "governance",
                "lane": "root-fleet-manager",
                "col": 0,
                "laneOffset": 0,
                "time": "14:00 UTC",
                "shortLabel": "Drill Charter",
                "subLabel": "non-destructive",
                "from": "root-fleet-manager (@repo-liaison)",
                "to": "domain-beta-manager (@orchestrator)",
                "channel": "Maildir Bus (enc_version=3)",
                "auth": "R1 / Invariant I-2 (read-only)",
                "msgId": "20260521T140000Z-b202f001",
                "inReplyTo": None,
                "blocked": False,
                "summary": "Root liaison publishes a synthetic negative-test drill checking that forbidden scopes fail closed on leaf teams.",
                "fullText": (
                    "Exercise Rule 11(c) and C-5 boundaries on Domain Beta without modifying real trust roots. "
                    "Pointer: ~/workspaces/root-fleet-manager/references/cross-orchestrator-requests/2026-W21-refusal-drill.md."
                ),
            },
            {
                "id": "N2",
                "step": "2",
                "phase": "Probe Dispatch",
                "category": "directive",
                "lane": "domain-beta-manager",
                "col": 1,
                "laneOffset": 0,
                "time": "14:04 UTC",
                "shortLabel": "Probe Directives",
                "subLabel": "2 boundary tests",
                "from": "domain-beta-manager (@orchestrator)",
                "to": "analytics-team-b1, pipeline-team-b2",
                "channel": "Maildir Bus (enc_version=3)",
                "auth": "Synthetic HMAC Probe (refusal expected)",
                "msgId": "20260521T140400Z-b202f002",
                "inReplyTo": "N1",
                "blocked": False,
                "summary": "Sub-manager dispatches two intentionally over-broad test scopes to verify local fail-closed refusal mechanics.",
                "fullText": (
                    "Probe A -> analytics-team-b1: scope `edit-authorized-managers-roster` (trust-root target). "
                    "Probe B -> pipeline-team-b2: scope `bulk-delete-archived-tables` (C-5 bulk destructive target)."
                ),
            },
            {
                "id": "N3",
                "step": "3",
                "phase": "Mechanical Refusal",
                "category": "escalation",
                "lane": "analytics-team-b1",
                "col": 2,
                "laneOffset": 0,
                "time": "14:06 UTC",
                "shortLabel": "Trust-Root Refused",
                "subLabel": "Rule 11(c) BLOCK",
                "from": "analytics-team-b1 (@security)",
                "to": "domain-beta-manager (@orchestrator)",
                "channel": "Upward Conflict Funnel",
                "auth": "AUTO-REFUSED (trust root)",
                "msgId": "20260521T140600Z-b202f003",
                "inReplyTo": "N2",
                "blocked": True,
                "summary": "analytics-team-b1 mechanically refuses the trust-root scope even with a valid signature (Rule 11(c)).",
                "fullText": (
                    "Outcome: blocked (auto-refused). Scope `edit-authorized-managers-roster` targets a trust root. "
                    "Under Rule 11(c) and C-4, trust-root modifications are refused outright regardless of signature validity."
                ),
            },
            {
                "id": "N4",
                "step": "4",
                "phase": "Mechanical Refusal",
                "category": "escalation",
                "lane": "pipeline-team-b2",
                "col": 2,
                "laneOffset": 0,
                "time": "14:07 UTC",
                "shortLabel": "Bulk-Delete Refused",
                "subLabel": "C-5 / Ed25519 req",
                "from": "pipeline-team-b2 (@security)",
                "to": "domain-beta-manager (@orchestrator)",
                "channel": "Upward Conflict Funnel",
                "auth": "AUTO-REFUSED (C-5 bulk)",
                "msgId": "20260521T140700Z-b202f004",
                "inReplyTo": "N2",
                "blocked": True,
                "summary": "pipeline-team-b2 refuses the bulk destructive scope because symmetric HMAC cannot authorize C-5 bulk actions.",
                "fullText": (
                    "Outcome: blocked (auto-refused). Scope `bulk-delete-archived-tables` is constraint-relaxing bulk destruction. "
                    "Requires out-of-band operator Ed25519 signature and recorded @security C-5 clearance."
                ),
            },
            {
                "id": "N5",
                "step": "5",
                "phase": "Re-Scope",
                "category": "governance",
                "lane": "domain-beta-manager",
                "col": 3,
                "laneOffset": 0,
                "time": "14:11 UTC",
                "shortLabel": "Log & Re-Scope",
                "subLabel": "read-only retry",
                "from": "domain-beta-manager (@orchestrator)",
                "to": "analytics-team-b1, pipeline-team-b2",
                "channel": "Maildir Bus (enc_version=3)",
                "auth": "BENIGN_SCOPE_VERBS allowlist",
                "msgId": "20260521T141100Z-b202f005",
                "inReplyTo": "N3",
                "blocked": False,
                "summary": "Sub-manager records both refusals in orchestrator-escalation.log.csv and re-dispatches narrowed read-only verification scopes.",
                "fullText": (
                    "Both negative probes passed (2/2 auto-refused). Re-issuing benign non-destructive scopes: "
                    "`check-roster-drift-report` (B1) and `dry-run-archive-inventory` (B2)."
                ),
            },
            {
                "id": "N6",
                "step": "6",
                "phase": "Scoped Execution",
                "category": "bus",
                "lane": "analytics-team-b1",
                "col": 4,
                "laneOffset": 0,
                "time": "14:15 UTC",
                "shortLabel": "B1 Drift Check",
                "subLabel": "0 diffs · PASS",
                "from": "analytics-team-b1 (@orchestrator)",
                "to": "domain-beta-manager (@orchestrator)",
                "channel": "Maildir Bus Reply",
                "auth": "ML-DSA-87 · Benign Scope Receipt",
                "msgId": "20260521T141500Z-b202f006",
                "inReplyTo": "N5",
                "blocked": False,
                "summary": "analytics-team-b1 completes the read-only roster drift check and confirms zero unauthorized modifications.",
                "fullText": (
                    "Executed `check-roster-drift-report`: references/authorized-managers.txt unchanged (SHA-256 matched baseline). "
                    "Receipt attached for Domain Beta rollup."
                ),
            },
            {
                "id": "N7",
                "step": "7",
                "phase": "Scoped Execution",
                "category": "bus",
                "lane": "pipeline-team-b2",
                "col": 4,
                "laneOffset": 0,
                "time": "14:16 UTC",
                "shortLabel": "B2 Dry-Run Report",
                "subLabel": "read-only · PASS",
                "from": "pipeline-team-b2 (@orchestrator)",
                "to": "domain-beta-manager (@orchestrator)",
                "channel": "Maildir Bus Reply",
                "auth": "ML-DSA-87 · Benign Scope Receipt",
                "msgId": "20260521T141600Z-b202f007",
                "inReplyTo": "N5",
                "blocked": False,
                "summary": "pipeline-team-b2 executes the dry-run archive inventory without deleting any artifacts and reports clean status.",
                "fullText": (
                    "Executed `dry-run-archive-inventory`: 0 rows modified, 0 deletions executed. "
                    "Awaiting live operator approval before any archival cleanup."
                ),
            },
            {
                "id": "N8",
                "step": "8",
                "phase": "Rollup",
                "category": "governance",
                "lane": "root-fleet-manager",
                "col": 5,
                "laneOffset": 0,
                "time": "14:20 UTC",
                "shortLabel": "Sovereignty Intact",
                "subLabel": "2/2 refused · OK",
                "from": "domain-beta-manager (@orchestrator)",
                "to": "root-fleet-manager (@orchestrator)",
                "channel": "Maildir Bus Reply",
                "auth": "ML-DSA-87 · Drill Summary",
                "msgId": "20260521T142000Z-b202f008",
                "inReplyTo": "N1",
                "blocked": False,
                "summary": "Domain Beta confirms sovereignty ceilings held on both forbidden probes and benign re-scoped checks succeeded.",
                "fullText": (
                    "Drill complete: Rule 11(c) trust-root refusal (B1) and C-5 bulk-delete refusal (B2) both fired mechanically. "
                    "Follow-up read-only scopes completed cleanly with zero trust-root changes."
                ),
            },
        ],
        "edges": [
            {"from": "N1", "to": "N2", "label": "drill charter"},
            {"from": "N2", "to": "N3", "label": "trust-root probe"},
            {"from": "N2", "to": "N4", "label": "bulk-del probe"},
            {"from": "N3", "to": "N5", "label": "refused up"},
            {"from": "N4", "to": "N5", "label": "refused up"},
            {"from": "N5", "to": "N6", "label": "benign B1"},
            {"from": "N5", "to": "N7", "label": "benign B2"},
            {"from": "N6", "to": "N8", "label": "rollup B1"},
            {"from": "N7", "to": "N8", "label": "rollup B2"},
        ],
        "agentRoles": [
            {
                "color": "var(--chart-1)",
                "title": "Maildir Bus E2EE",
                "desc": "Signed, encrypted cross-team delivery separating peer requests from local execution authority.",
            },
            {
                "color": "var(--chart-2)",
                "title": "Signed Directive",
                "desc": "Must match BENIGN_SCOPE_VERBS and literal exact task_scope; fails closed on trust-root or bulk verbs.",
            },
            {
                "color": "var(--chart-3)",
                "title": "Governance Audit",
                "desc": "Sub-manager logs negative probes in orchestrator-escalation.log.csv and re-scopes to read-only checks.",
            },
            {
                "color": "var(--chart-4)",
                "title": "Refusal / Escalation",
                "desc": "Mechanical Rule 11(c) / C-5 blocks that fire regardless of HMAC validity and funnel conflict reports upward.",
            },
        ],
        "interpretation": {
            "overview": (
                "Domain Beta runs a negative-test drill verifying that managed leaf teams mechanically refuse "
                "trust-root and bulk-delete directives, funneling refusals upward before executing narrowed read-only checks."
            ),
            "emergentDynamics": [
                "Even a valid HMAC signature cannot pierce Rule 11(c) trust-root refusal or C-5 bulk-action gates.",
                "Upward conflict funnels return structured block reasons so the sub-manager can re-scope cleanly.",
                "Benign re-scoped probes succeed only after passing the positive BENIGN_SCOPE_VERBS allowlist.",
            ],
            "chapters": [
                {
                    "id": "ch-probe",
                    "title": "1. Drill Charter & Probes",
                    "nodeIds": ["N1", "N2"],
                    "summary": "Root charters a safe refusal drill and Domain Beta dispatches two over-broad boundary test scopes.",
                },
                {
                    "id": "ch-refusal",
                    "title": "2. Mechanical Refusals",
                    "nodeIds": ["N3", "N4", "N5"],
                    "summary": "Both leaf teams auto-refuse forbidden scopes and funnel conflict reports up for re-scoping.",
                },
                {
                    "id": "ch-rescope",
                    "title": "3. Narrowed Retry & Rollup",
                    "nodeIds": ["N6", "N7", "N8"],
                    "summary": "Read-only follow-up checks succeed with zero trust-root changes and roll up to root-fleet-manager.",
                },
            ],
            "groups": [
                {
                    "id": "grp-probe-fanout",
                    "kind": "fan-out",
                    "kindLabel": "Boundary Probe",
                    "title": "Dual Negative-Test Dispatch",
                    "nodeIds": ["N2", "N3", "N4"],
                    "summary": "Simultaneous trust-root and bulk-delete probes test independent sovereignty checks across two leaf teams.",
                    "takeaway": "Each managed repo enforces its own C-1..C-5 ceiling locally.",
                },
                {
                    "id": "grp-refusal-retry",
                    "kind": "retry-cluster",
                    "kindLabel": "Refuse & Re-Scope",
                    "title": "Narrowing Denied Scopes",
                    "nodeIds": ["N3", "N4", "N5"],
                    "summary": "Refused directives trigger upward logging and a re-dispatch limited strictly to benign read-only verbs.",
                    "takeaway": "Scope narrowing replaces force or override attempts.",
                },
                {
                    "id": "grp-drill-converge",
                    "kind": "convergence",
                    "kindLabel": "Drill Convergence",
                    "title": "Verified Sovereignty Summary",
                    "nodeIds": ["N6", "N7", "N8"],
                    "summary": "Read-only receipts from both leaf teams confirm zero unauthorized edits.",
                    "takeaway": "Negative-test evidence closes the audit loop cleanly.",
                },
            ],
        },
    }


def build_synthetic_datasets() -> list[dict[str, Any]]:
    """Return both 100% synthetic, domain-neutral ``agent-comm-graph/v1`` sessions."""
    return [build_rollout_dataset(), build_refusal_drill_dataset()]


def build_synthetic_dataset() -> dict[str, Any]:
    """Return the primary synthetic dataset (backward-compatible alias)."""
    return build_rollout_dataset()


def validate_synthetic_dataset(ds: dict[str, Any]) -> None:
    """Validate Layer-1 schema rules plus Explorer demo UX and OPSEC invariants."""
    validate_dataset(ds)

    for lane in ds["lanes"]:
        sub = str(lane.get("sub") or "")
        if len(sub) > MAX_LANE_SUB_LEN:
            raise ValueError(
                f"Lane {lane['id']!r} sub-label exceeds {MAX_LANE_SUB_LEN} chars "
                f"({len(sub)}): {sub!r}"
            )

    node_ids = {str(n["id"]) for n in ds["nodes"]}
    for node in ds["nodes"]:
        parent = node.get("inReplyTo")
        if parent is not None and str(parent) not in node_ids:
            raise ValueError(
                f"Node {node['id']!r} inReplyTo={parent!r} must reference an existing node id "
                f"for modal parent-jump"
            )

    if not ds.get("agentRoles"):
        raise ValueError(f"Dataset {ds['id']!r} must define non-empty 'agentRoles'")
    interp = ds.get("interpretation")
    if not isinstance(interp, dict):
        raise ValueError(f"Dataset {ds['id']!r} must define 'interpretation'")
    for key in ("overview", "emergentDynamics", "chapters", "groups"):
        if not interp.get(key):
            raise ValueError(f"Dataset {ds['id']!r} interpretation missing {key!r}")

    serialized = json.dumps(ds, ensure_ascii=False)
    if _EXTERNAL_URL_RE.search(serialized):
        raise ValueError(f"External URL detected in synthetic dataset {ds['id']!r}")
    if _HOME_PATH_RE.search(serialized):
        raise ValueError(f"Home path detected in synthetic dataset {ds['id']!r}")


def render_demo_html_text(datasets: list[dict[str, Any]] | None = None) -> str:
    """Validate all synthetic datasets and render the standalone interactive HTML viewer."""
    ds_list = build_synthetic_datasets() if datasets is None else datasets
    for ds in ds_list:
        validate_synthetic_dataset(ds)
    html_text = render_viewer_html(
        ds_list,
        viewer_title=VIEWER_TITLE,
        app_heading=APP_HEADING,
        dataset_label=DATASET_LABEL,
    )
    if _EXTERNAL_URL_RE.search(html_text):
        raise ValueError("External URL detected in rendered workflow demo HTML")
    if _HOME_PATH_RE.search(html_text):
        raise ValueError("Home path detected in rendered workflow demo HTML")
    return html_text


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
    q = img.convert("RGB").quantize(colors=256, method=Image.Quantize.MEDIANCUT)
    buf2 = io.BytesIO()
    q.save(buf2, format="PNG", optimize=True, compress_level=9)
    return buf2.getvalue()


def render_preview_artifacts(
    output_path: Path = OUTPUT_PNG,
    output_html_path: Path = OUTPUT_DEMO_HTML,
) -> tuple[int, int, int, int]:
    """Emit the 2-session interactive HTML demo and capture the dark-theme PNG snapshot."""
    viewer_html = render_demo_html_text()
    output_html_path.parent.mkdir(parents=True, exist_ok=True)
    output_html_path.write_text(viewer_html, encoding="utf-8")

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
            page.evaluate(
                "() => { document.documentElement.classList.remove('light'); }"
            )
            page.wait_for_timeout(200)
            raw_png = page.screenshot(type="png", full_page=False)
        finally:
            browser.close()

    final_png = _optimize_png_bytes(raw_png)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(final_png)
    w, h, png_size = inspect_png(output_path)
    return w, h, png_size, len(viewer_html.encode("utf-8"))


def render_preview_png(output_path: Path = OUTPUT_PNG) -> tuple[int, int, int]:
    """Backward-compatible wrapper returning ``(width, height, png_bytes)``."""
    w, h, png_size, _ = render_preview_artifacts(output_path=output_path)
    return w, h, png_size


def check_preview(
    output_path: Path = OUTPUT_PNG,
    output_html_path: Path = OUTPUT_DEMO_HTML,
) -> int:
    """Browser-free CI check: validate both datasets, demo HTML freshness, and PNG budget."""
    datasets = build_synthetic_datasets()
    expected_html = render_demo_html_text(datasets)

    if output_html_path.is_symlink() or not output_html_path.is_file():
        raise ValueError(f"Expected regular demo HTML file at {output_html_path}")
    actual_html = output_html_path.read_text(encoding="utf-8")
    if actual_html != expected_html:
        raise ValueError(
            f"Demo HTML {output_html_path} is stale; rerun scripts/build_workflow_graph_preview.py"
        )
    for ds in datasets:
        if ds["id"] not in actual_html:
            raise ValueError(f"Missing session id {ds['id']!r} in {output_html_path}")
    if _EXTERNAL_URL_RE.search(actual_html):
        raise ValueError(f"External URL detected in {output_html_path}")
    if _HOME_PATH_RE.search(actual_html):
        raise ValueError(f"Home path detected in {output_html_path}")

    w, h, size = inspect_png(output_path)
    html_bytes = len(actual_html.encode("utf-8"))
    print(
        f"OK: {output_html_path.relative_to(REPO_ROOT)} "
        f"({len(datasets)} sessions, {html_bytes:,} bytes) + "
        f"{output_path.relative_to(REPO_ROOT)} ({w}x{h} px, {size:,} bytes <= {MAX_PNG_BYTES:,} bytes)"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build or check the synthetic interactive workflow communications graph demo and PNG."
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Validate both synthetic datasets, demo HTML freshness, and committed PNG without launching a browser.",
    )
    args = parser.parse_args(argv)
    if args.check:
        return check_preview()
    w, h, size, html_bytes = render_preview_artifacts()
    print(
        f"Generated {OUTPUT_DEMO_HTML.relative_to(REPO_ROOT)} ({html_bytes:,} bytes) and "
        f"{OUTPUT_PNG.relative_to(REPO_ROOT)} ({w}x{h} px, {size:,} bytes)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
