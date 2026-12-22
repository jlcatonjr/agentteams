"""Unit, packaging, security-gate, and Playwright E2E tests for ``agentteams.comm_graph`` and ``coord_dashboard`` workflow overlay."""

from __future__ import annotations

import http.client
import json
from pathlib import Path
import subprocess
import sys
import threading
from typing import Any
from urllib.parse import quote
import zipfile

import pytest

from agentteams import _coord_dashboard_workflows, coord_dashboard
from agentteams.comm_graph import (
    DEFAULT_TEMPLATE_PATH,
    SCHEMA_VERSION,
    main as comm_graph_main,
    render_viewer_html,
    validate_dataset,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def _sample_dataset(*, ds_id: str = "sample-session", edge_label: str = "handoff") -> dict[str, Any]:
    return {
        "schema": SCHEMA_VERSION,
        "id": ds_id,
        "title": "Sample Workflow Session",
        "subtitle": "2 messages · 2 teams",
        "provenance": {
            "model": "agentteams-coord",
            "arm": "Plaintext",
            "seed": "open",
            "opsec_status": "clean",
        },
        "badges": [{"label": "Messages", "value": "2"}],
        "categories": [
            {"id": "active", "label": "Active", "color": "var(--chart-3)"},
            {"id": "done", "label": "Done", "color": "var(--chart-2)"},
        ],
        "lanes": [
            {"id": "team-alpha", "label": "team-alpha", "sub": "Coordinating Team", "y": 78},
            {"id": "team-beta", "label": "team-beta", "sub": "Coordinating Team", "y": 204},
        ],
        "nodes": [
            {
                "id": "N1",
                "step": "1",
                "phase": "DONE",
                "category": "done",
                "lane": "team-alpha",
                "col": 0,
                "time": "2026-12-22 18:00:00",
                "shortLabel": "proposal: team-beta",
                "subLabel": "team-alpha → team-beta",
                "from": "team-alpha (orchestrator)",
                "to": "team-beta (orchestrator)",
                "channel": "agentteams-coord (DONE)",
                "auth": "proposal · open",
                "msgId": "N1",
                "inReplyTo": None,
                "blocked": False,
                "summary": "Initial handoff proposal.",
                "fullText": "Full proposal body.",
            },
            {
                "id": "N2",
                "step": "2",
                "phase": "NEW",
                "category": "active",
                "lane": "team-beta",
                "col": 1,
                "time": "2026-12-22 18:05:00",
                "shortLabel": "reply: team-alpha",
                "subLabel": "team-beta → team-alpha",
                "from": "team-beta (orchestrator)",
                "to": "team-alpha (orchestrator)",
                "channel": "agentteams-coord (NEW)",
                "auth": "reply · resolved",
                "msgId": "N2",
                "inReplyTo": "N1",
                "blocked": False,
                "summary": "Reply confirming review.",
                "fullText": "Full reply body.",
            },
        ],
        "edges": [{"from": "N1", "to": "N2", "label": edge_label}],
        "agentRoles": [
            {"color": "var(--chart-1)", "title": "team-alpha", "desc": "Initiating team."},
            {"color": "var(--chart-2)", "title": "team-beta", "desc": "Receiving team."},
        ],
        "interpretation": {
            "overview": "Two-step cross-repository handoff between team-alpha and team-beta.",
            "emergentDynamics": ["Clean request-reply cycle across two lanes."],
            "chapters": [
                {
                    "id": "ch-1",
                    "title": "Handoff Exchange",
                    "nodeIds": ["N1", "N2"],
                    "summary": "Full two-message exchange.",
                }
            ],
            "groups": [
                {
                    "id": "grp-1",
                    "kind": "call-and-response",
                    "kindLabel": "Call and Response",
                    "title": "Proposal and Reply",
                    "nodeIds": ["N1", "N2"],
                    "summary": "Direct peer reply.",
                    "takeaway": "Healthy bilateral turn.",
                }
            ],
        },
    }


def _write_env(bus_dir: Path, team: str, bucket: str, msg_id: str, payload: dict[str, Any]) -> Path:
    bdir = bus_dir / team / bucket
    bdir.mkdir(parents=True, exist_ok=True)
    fpath = bdir / f"{msg_id}.json"
    doc = {"id": msg_id, **payload}
    fpath.write_text(json.dumps(doc), encoding="utf-8")
    return fpath


def _http_get(port: int, path: str, *, host_header: str | None = None) -> tuple[int, dict[str, str], bytes]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5.0)
    try:
        headers = {"Host": host_header} if host_header is not None else {}
        conn.request("GET", path, headers=headers)
        resp = conn.getresponse()
        body = resp.read()
        hdrs = {k.lower(): v for k, v in resp.getheaders()}
        return resp.status, hdrs, body
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Layer 1: agentteams.comm_graph tests
# ---------------------------------------------------------------------------


def test_comm_graph_template_is_domain_neutral_and_offline() -> None:
    assert DEFAULT_TEMPLATE_PATH.is_file()
    raw_html = DEFAULT_TEMPLATE_PATH.read_text(encoding="utf-8")
    assert "https://" not in raw_html
    assert "baseAgent" not in raw_html
    assert "CDAMarketModel" not in raw_html
    assert "comm-graph:escape" in raw_html


def test_comm_graph_validate_and_render_enforces_edge_truncation_and_opsec(tmp_path: Path) -> None:
    ds = _sample_dataset(edge_label="this-edge-label-is-way-longer-than-eighteen-characters")
    validate_dataset(ds, max_edge_label=18)
    assert len(ds["edges"][0]["label"]) <= 18
    assert ds["edges"][0]["label"].endswith("…")

    rendered = render_viewer_html(
        [ds],
        viewer_title="Custom Title <1>",
        app_heading="Custom Heading",
        dataset_label="Workflow:",
    )
    assert "<title id=\"viewer-title\">Custom Title &lt;1&gt;</title>" in rendered
    assert "<h1 id=\"app-heading\">Custom Heading</h1>" in rendered
    assert "<span id=\"dataset-label\">Workflow:</span>" in rendered
    assert "https://" not in rendered

    # CLI python -m agentteams.comm_graph round-trip
    ds_path = tmp_path / "ds.json"
    out_path = tmp_path / "viewer.html"
    ds_path.write_text(json.dumps(_sample_dataset()), encoding="utf-8")
    assert comm_graph_main(["--out", str(out_path), str(ds_path)]) == 0
    assert out_path.is_file()
    assert "Sample Workflow Session" in out_path.read_text(encoding="utf-8")


def test_comm_graph_rejects_invalid_chapter_node_ids_home_paths_and_external_urls() -> None:
    bad_chapter = _sample_dataset()
    bad_chapter["interpretation"]["chapters"][0]["nodeIds"] = ["N1", "N-MISSING"]
    with pytest.raises(ValueError, match="invalid nodeIds"):
        validate_dataset(bad_chapter)

    bad_home = _sample_dataset()
    bad_home["nodes"][0]["fullText"] = "Leaked path /" + "Users/alice/secret.txt"
    with pytest.raises(ValueError, match="OPSEC violation"):
        validate_dataset(bad_home)

    bad_url = _sample_dataset()
    bad_url["nodes"][0]["fullText"] = "External link https://example.com/tracker.js"
    with pytest.raises(ValueError, match="Offline violation"):
        render_viewer_html([bad_url])


def test_wheel_bundles_comm_graph_template_and_schema(tmp_path: Path) -> None:
    pytest.importorskip("build.__main__", reason="`build` backend not installed")
    out = tmp_path / "dist"
    proc = subprocess.run(
        [sys.executable, "-m", "build", "--wheel", "--no-isolation", "--outdir", str(out), str(REPO_ROOT)],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, f"wheel build failed:\n{proc.stdout}\n{proc.stderr}"
    wheels = list(out.glob("agentteams-*.whl"))
    assert len(wheels) == 1
    with zipfile.ZipFile(wheels[0]) as zf:
        names = set(zf.namelist())
    assert "agentteams/comm_graph/comm_graph_template.html" in names
    assert "agentteams/comm_graph/schema.md" in names


# ---------------------------------------------------------------------------
# Dashboard Workflow Overlay unit & security tests
# ---------------------------------------------------------------------------


def test_workflow_dedup_precedence_unthreaded_fallback_encryption_and_node_cap(tmp_path: Path) -> None:
    _coord_dashboard_workflows.clear_workflow_cache()
    bus_dir = tmp_path / "bus"
    teams_file = tmp_path / "teams.json"
    repo_a = tmp_path / "repo-a"
    repo_b = tmp_path / "repo-b"
    repo_a.mkdir()
    repo_b.mkdir()
    teams_file.write_text(json.dumps({"team-a": str(repo_a), "team-b": str(repo_b)}), encoding="utf-8")

    # Same msg_id present in done, new, cur, and dlq -> dlq must win (dlq > cur > new > done)
    for bucket in ("done", "new", "cur", "dlq"):
        _write_env(
            bus_dir,
            "team-a",
            bucket,
            "20261222T180000Z-dup01",
            {
                "from": "team-b",
                "to": "team-a",
                "ts": "2026-12-22T18:00:00Z",
                "correlation_id": "2026-W51-dedup-test",
                "subject": f"Seen in {bucket}",
                "status": "open",
            },
        )

    # Encrypted v3 envelope -> must default to Encrypted · Metadata Only without leaking body/ciphertext
    _write_env(
        bus_dir,
        "team-b",
        "cur",
        "20261222T180100Z-enc01",
        {
            "from": "team-a",
            "to": "team-b",
            "ts": "2026-12-22T18:01:00Z",
            "correlation_id": "2026-W51-dedup-test",
            "enc_version": 3,
            "subject": "[encrypted]",
            "encryption": {"alg": "x25519-mlkem768/aes-256-gcm", "ciphertext_b64": "SECRET_CIPHERTEXT_DO_NOT_LEAK"},
            "artifacts": [{"path": "~/githubrepositories/team-a/references/spec.md", "sha256": "abcd1234ef567890"}],
        },
    )

    # Unthreaded envelope (empty correlation_id and handoff_id) -> unthreaded-<msg_id>
    _write_env(
        bus_dir,
        "team-a",
        "new",
        "20261222T180200Z-loose99",
        {
            "from": "team-b",
            "to": "team-a",
            "ts": "2026-12-22T18:02:00Z",
            "subject": "Ad-hoc ping",
        },
    )

    # Large workflow with 265 messages -> build_workflow_graph caps at max_nodes=250
    for i in range(265):
        _write_env(
            bus_dir,
            "team-a",
            "done",
            f"20261222T190000Z-cap{i:04d}",
            {
                "from": "team-a",
                "to": "team-b",
                "ts": "2026-12-22T19:00:00Z",
                "correlation_id": "2026-W51-large-cap",
                "subject": f"Step {i}",
            },
        )

    scan = _coord_dashboard_workflows.collect_workflows(bus_dir, teams_file, force=True)
    by_id = scan["by_id"]

    assert "2026-W51-dedup-test" in by_id
    dedup_wf = by_id["2026-W51-dedup-test"]
    assert dedup_wf["message_count"] == 2
    assert dedup_wf["dlq"] == 1
    assert dedup_wf["cur"] == 1
    assert dedup_wf["status"] == "blocked"
    assert dedup_wf["encrypted"] is True

    graph = _coord_dashboard_workflows.build_workflow_graph(dedup_wf, decrypt_workflows=False)
    validate_dataset(graph)
    serialized_graph = json.dumps(graph, ensure_ascii=False)
    assert "Encrypted · Metadata Only" in serialized_graph
    assert "SECRET_CIPHERTEXT_DO_NOT_LEAK" not in serialized_graph
    assert "~/githubrepositories/team-a/references/spec.md" in serialized_graph

    assert "unthreaded-20261222T180200Z-loose99" in by_id
    assert by_id["unthreaded-20261222T180200Z-loose99"]["unthreaded"] is True

    large_graph = _coord_dashboard_workflows.build_workflow_graph(by_id["2026-W51-large-cap"])
    assert len(large_graph["nodes"]) == 250
    validate_dataset(large_graph)


def test_dashboard_http_host_403_correlation_id_400_non_reflection_and_sandbox_headers(tmp_path: Path) -> None:
    _coord_dashboard_workflows.clear_workflow_cache()
    bus_dir = tmp_path / "bus"
    teams_file = tmp_path / "teams.json"
    repo_a = tmp_path / "repo-a"
    repo_a.mkdir()
    teams_file.write_text(json.dumps({"team-a": str(repo_a)}), encoding="utf-8")
    _write_env(
        bus_dir,
        "team-a",
        "new",
        "20261222T181000Z-msg01",
        {
            "from": "team-a",
            "to": "team-a",
            "ts": "2026-12-22T18:10:00Z",
            "correlation_id": "2026-W51-sec-test",
            "subject": "Security header check",
        },
    )

    httpd, _csrf = coord_dashboard.create_dashboard_server(
        bus_dir=bus_dir,
        teams_file=teams_file,
        host="127.0.0.1",
        port=0,
    )
    port = int(httpd.server_address[1])
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        # 1. Host header DNS-rebinding guard -> 403 across all GET routes
        for route in ("/", "/api/workflows", "/api/workflows/graph?correlation_id=2026-W51-sec-test", "/workflows/view?correlation_id=2026-W51-sec-test"):
            code, hdrs, raw = _http_get(port, route, host_header="evil.attacker.invalid:8765")
            assert code == 403, f"expected 403 on {route}, got {code}"
            assert json.loads(raw.decode("utf-8")) == {"error": "forbidden host"}
            assert hdrs.get("x-content-type-options") == "nosniff"
            assert hdrs.get("cache-control") == "no-store"

        # 2. correlation_id 400 non-reflection (XSS & traversal payloads never echoed in body)
        hostile_payloads = [
            "<script>alert('xss-canary-991')</script>",
            "../../etc/passwd",
            "bad/slash\\id",
            "-leading-dash",
        ]
        for payload in hostile_payloads:
            for prefix in ("/api/workflows/graph?correlation_id=", "/workflows/view?correlation_id="):
                code, hdrs, raw = _http_get(port, prefix + quote(payload, safe=""))
                text = raw.decode("utf-8")
                assert code == 400
                assert text == '{"error":"invalid correlation_id"}'
                assert "xss-canary-991" not in text
                assert "passwd" not in text

        # 3. Invalid team query param -> 400 non-reflection
        code, _hdrs, raw = _http_get(port, "/api/workflows?team=" + quote("<img src=x onerror=alert(77)>", safe=""))
        assert code == 400
        assert raw.decode("utf-8") == '{"error":"invalid team"}'

        # 4. Dashboard root HTML -> exact sandbox="allow-scripts" (never allow-same-origin) + CSP
        code, hdrs, raw = _http_get(port, "/")
        dash_html = raw.decode("utf-8")
        assert code == 200
        assert hdrs.get("content-security-policy") == "frame-ancestors 'none'"
        assert hdrs.get("x-content-type-options") == "nosniff"
        assert 'sandbox="allow-scripts"' in dash_html
        assert "allow-same-origin" not in dash_html

        # 5. Viewer route -> tightened CSP + valid rendered Layer 1 HTML
        code, hdrs, raw = _http_get(port, "/workflows/view?correlation_id=2026-W51-sec-test")
        view_html = raw.decode("utf-8")
        assert code == 200
        csp = hdrs.get("content-security-policy", "")
        assert "frame-ancestors 'self'" in csp
        assert "connect-src 'none'" in csp
        assert "object-src 'none'" in csp
        assert "Workflow · 2026-W51-sec-test" in view_html
    finally:
        httpd.shutdown()
        httpd.server_close()


# ---------------------------------------------------------------------------
# Live Playwright E2E test (per-repo selection, sandbox iframe, Esc & backdrop click-off)
# ---------------------------------------------------------------------------


def test_playwright_e2e_dashboard_workflow_overlay_selection_and_dismissal(tmp_path: Path) -> None:
    pw_sync = pytest.importorskip("playwright.sync_api", reason="playwright extra not installed")
    _coord_dashboard_workflows.clear_workflow_cache()

    bus_dir = tmp_path / "bus"
    teams_file = tmp_path / "teams.json"
    teams: dict[str, str] = {}
    for slug in ("repo-zero", "repo-single", "repo-multi", "repo-peer"):
        rdir = tmp_path / slug
        rdir.mkdir()
        teams[slug] = str(rdir)
    teams_file.write_text(json.dumps(teams), encoding="utf-8")

    # repo-single participates in exactly 1 workflow
    _write_env(
        bus_dir,
        "repo-single",
        "new",
        "20261222T200000Z-single1",
        {
            "from": "repo-single",
            "to": "repo-peer",
            "ts": "2026-12-22T20:00:00Z",
            "correlation_id": "2026-W51-single-wf",
            "message_type": "proposal",
            "subject": "Single repo workflow proposal",
            "body": "Proposal body for single workflow.",
        },
    )

    # repo-multi participates in 2 workflows
    for idx, cid in enumerate(("2026-W51-multi-alpha", "2026-W51-multi-beta"), start=1):
        _write_env(
            bus_dir,
            "repo-multi",
            "cur",
            f"20261222T200{idx}00Z-multi{idx}",
            {
                "from": "repo-multi",
                "to": "repo-peer",
                "ts": f"2026-12-22T20:0{idx}:00Z",
                "correlation_id": cid,
                "message_type": "query",
                "subject": f"Multi workflow {cid}",
                "body": f"Body for {cid}",
            },
        )

    httpd, _csrf = coord_dashboard.create_dashboard_server(
        bus_dir=bus_dir,
        teams_file=teams_file,
        host="127.0.0.1",
        port=0,
        refresh_sec=0,
    )
    port = int(httpd.server_address[1])
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()

    page_errors: list[str] = []
    try:
        with pw_sync.sync_playwright() as p:
            try:
                browser = p.chromium.launch(headless=True)
            except Exception as exc:  # pragma: no cover - clean-room CI venv without chromium binary
                if "Executable doesn't exist" in str(exc):
                    pytest.skip(f"Chromium binary not installed in current environment: {exc}")
                raise

            context = browser.new_context(viewport={"width": 1440, "height": 900})
            page = context.new_page()
            page.on("pageerror", lambda err: page_errors.append(str(err)))

            page.goto(f"http://127.0.0.1:{port}/", wait_until="networkidle")

            # Verify 0 workflows row is muted non-interactive text
            zero_row = page.locator('#rows tr[data-team="repo-zero"]')
            assert zero_row.locator("button.wf-pill").count() == 0
            assert zero_row.locator("td").nth(7).inner_text().strip() == "0"

            # Verify 1 workflow row opens overlay directly with sandbox="allow-scripts"
            single_pill = page.locator('#rows tr[data-team="repo-single"] button.wf-pill')
            assert single_pill.inner_text().strip() == "1 workflow"
            single_pill.click()

            backdrop = page.locator("#wf-overlay-backdrop")
            page.wait_for_selector("#wf-overlay-backdrop.open")
            assert backdrop.is_visible()
            assert page.locator("#wf-ov-repo").inner_text().strip() == "repo-single"

            iframe_el = page.locator("#wf-overlay-frame")
            assert iframe_el.get_attribute("sandbox") == "allow-scripts"

            # Wait for iframe SVG graph to render nodes
            frame = page.frame_locator("#wf-overlay-frame")
            frame.locator("#comm-svg .node-group").first.wait_for(state="visible", timeout=5000)
            assert frame.locator("#comm-svg .node-group").count() == 1

            # Test 3-step Esc cascade from inside iframe: open node modal -> Esc closes modal -> Esc closes parent overlay
            frame.locator("#comm-svg .node-group").first.click()
            frame.locator("#modal-backdrop.open").wait_for(state="visible", timeout=3000)
            frame.locator("#close-modal-btn").focus()
            page.keyboard.press("Escape")
            assert frame.locator("#modal-backdrop.open").count() == 0
            assert backdrop.evaluate("el => el.classList.contains('open')") is True

            # Second Esc inside iframe posts comm-graph:escape -> parent closes overlay
            frame.locator("#theme-btn").focus()
            page.keyboard.press("Escape")
            page.wait_for_function("!document.getElementById('wf-overlay-backdrop').classList.contains('open')")

            # Verify >1 workflows pill opens #workflows tab pre-filtered to repo-multi
            multi_pill = page.locator('#rows tr[data-team="repo-multi"] button.wf-pill')
            assert multi_pill.inner_text().strip() == "2 workflows"
            multi_pill.click()

            assert page.url.endswith("#workflows")
            assert page.locator("#wfTeamFilter").input_value() == "repo-multi"
            assert page.locator("#wfRows tr").count() == 2

            # Open overlay from filtered table and switch workflows via in-overlay switcher
            page.locator("#wfRows tr").first.locator("button.wf-pill").click()
            page.wait_for_selector("#wf-overlay-backdrop.open")
            assert page.locator("#wf-ov-repo").inner_text().strip() == "repo-multi"
            assert page.locator("#wf-switcher option").count() == 2
            page.locator("#wf-switcher").select_option("2026-W51-multi-beta")
            frame.locator("#header-pill", has_text="2026-W51-multi-beta").wait_for(state="visible", timeout=5000)

            # Dismiss overlay via backdrop click-off (mousedown + mouseup outside #wf-overlay-page)
            page.mouse.move(10, 10)
            page.mouse.down()
            page.mouse.up()
            page.wait_for_function("!document.getElementById('wf-overlay-backdrop').classList.contains('open')")

            # Filter to repo-zero -> verify empty state + Show all teams reset
            page.locator("#wfTeamFilter").select_option("repo-zero")
            assert "No workflows for repo-zero" in page.locator("#wfEmptyState").inner_text()
            page.locator("#wfEmptyState button", has_text="Show all teams").click()
            assert page.locator("#wfTeamFilter").input_value() == ""
            assert page.locator("#wfRows tr").count() == 3

            browser.close()
    finally:
        httpd.shutdown()
        httpd.server_close()

    assert page_errors == [], f"Unexpected browser page errors: {page_errors}"
