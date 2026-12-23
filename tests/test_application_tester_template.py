"""Tests for the opt-in application-tester archetype (v1.7.9 M4)."""

from __future__ import annotations

import copy
import hashlib
import http.server
import json
import threading
from pathlib import Path

import pytest

from agentteams import _application_tester, analyze, brief_schema, emit, feature_catalog, render
from agentteams.doctor import run_doctor
from agentteams.frameworks.registry import FRAMEWORKS

REPO_ROOT = Path(__file__).resolve().parents[1]
BASE_BRIEF = json.loads(
    (REPO_ROOT / "examples" / "software-project" / "brief.json").read_text(encoding="utf-8")
)

ALL_SEVEN_SURFACES: tuple[str, ...] = (
    "copilot-vscode",
    "claude",
    "agents-md",
    "codex",
    "goose",
    "grok",
    "antigravity",
)


def _brief(**overrides):
    doc = copy.deepcopy(BASE_BRIEF)
    doc.update(overrides)
    return doc


def test_schema_accepts_application_tester_variants():
    for val in (
        False,
        True,
        {},
        {"enabled": False},
        {"enabled": True, "base_url": "http://127.0.0.1:8080", "manifest_path": "tests/routes.json"},
        {
            "enabled": True,
            "auth_probe_url": "/api/auth/me",
            "silent_204_api_prefixes": ["/api/v1/"],
            "get_denylist": ["/logout", "/export"],
            "max_steps": 100,
            "max_depth": 3,
            "max_duration_s": 120,
            "retention_days": 14,
        },
    ):
        assert brief_schema.schema_errors(_brief(application_tester=val)) == [], val


def test_schema_rejects_invalid_application_tester():
    for bad in (
        123,
        "true",
        ["web"],
        {"unknown_key": True},
        {"max_steps": 0},
        {"retention_days": -1},
        {"base_url": ""},
    ):
        assert brief_schema.schema_errors(_brief(application_tester=bad)) != [], bad


def test_feature_catalog_registers_application_tester():
    by_key = {entry.key: entry for entry in feature_catalog.FEATURE_CATALOG}
    assert "application_tester" in by_key
    entry = by_key["application_tester"]
    assert entry.default is False
    assert entry.recommended is False
    assert entry.group == "core_and_surfaces"


def test_opt_in_default_false_emits_zero_files_across_all_seven_surfaces():
    for overrides in (
        {},
        {"application_tester": False},
        {"application_tester": {"enabled": False}},
        {"project_goal": "An interactive web application with Playwright tests, tabs, and forms."},
    ):
        brief = _brief(**overrides)
        assert "application-tester" not in analyze.select_archetypes(brief)
        for fw in ALL_SEVEN_SURFACES:
            manifest = analyze.build_manifest(brief, framework=fw)
            assert "application-tester" not in manifest["selected_archetypes"], (overrides, fw)
            paths = {f["path"] for f in manifest["output_files"]}
            assert not any("application-tester" in p for p in paths), (overrides, fw, paths)
            assert manifest["auto_resolved_placeholders"]["APPLICATION_TESTER_ROUTING_ROWS"] == ""
            assert manifest["auto_resolved_placeholders"]["APPLICATION_TESTER_TERSE_ROLE"] == ""


def test_opt_in_true_renders_across_all_seven_surfaces_with_c3_and_c4_bounds():
    brief = _brief(application_tester=True)
    for fw in ALL_SEVEN_SURFACES:
        manifest = analyze.build_manifest(brief, framework=fw)
        assert "application-tester" in manifest["selected_archetypes"], fw
        rendered = dict(render.render_all(manifest, templates_dir=REPO_ROOT / "agentteams" / "templates"))
        assert "application-tester.agent.md" in rendered, fw

        adapter = FRAMEWORKS[fw]()
        agent_out = adapter.render_agent_file(
            rendered["application-tester.agent.md"], "application-tester", manifest
        )
        assert "application-tester" in agent_out.lower() or "Application Tester" in agent_out, fw
        assert "content_privacy" in agent_out, fw
        assert "instruction-authority.reference.md" in agent_out, fw
        assert "capability_check.json" in agent_out, fw
        assert "harness_parity.json" in agent_out, fw
        assert "retention_audit.json" in agent_out, fw
        assert "{MANUAL:APP_TESTER_BASE_URL}" in agent_out, fw
        assert "{MANUAL:APP_TESTER_MANIFEST_PATH}" in agent_out, fw

    # Verify strict C-3 tool bounds on canonical rendered markdown (no edit tool)
    manifest = analyze.build_manifest(brief, framework="copilot-vscode")
    rendered = dict(render.render_all(manifest, templates_dir=REPO_ROOT / "agentteams" / "templates"))
    agent_md = rendered["application-tester.agent.md"]
    assert "user-invocable: false" in agent_md
    assert "tools: ['read', 'search', 'execute']" in agent_md
    assert "'edit'" not in agent_md.split("---", 2)[1]
    assert '"edit"' not in agent_md.split("---", 2)[1]

    # Verify orchestrator routing and terse role hooks
    orch_md = rendered["orchestrator.agent.md"]
    assert "@application-tester" in orch_md

    # Verify all universal defect taxonomy codes and safety guards are present
    for code in _application_tester.DEFECT_TAXONOMY:
        assert code in agent_md, code
    for verdict in _application_tester.VERDICTS:
        assert verdict in agent_md, verdict
    for token in (
        "169.254.169.254",
        "file://",
        "/logout",
        "/signout",
        "/export",
        "Authorization",
        "Cookie",
        "Set-Cookie",
        "outputs/app-tester/",
    ):
        assert token in agent_md, token


def test_config_object_populates_placeholders_and_clears_manual_slots():
    brief = _brief(
        application_tester={
            "enabled": True,
            "base_url": "http://127.0.0.1:4173",
            "manifest_path": "tests/e2e/routes.json",
            "auth_probe_url": "/api/session",
            "silent_204_api_prefixes": ["/api/v2/"],
            "get_denylist": ["/logout", "/download"],
            "max_steps": 75,
            "max_depth": 3,
            "max_duration_s": 180,
            "retention_days": 14,
        }
    )
    manifest = analyze.build_manifest(brief, framework="copilot-vscode")
    rendered = dict(render.render_all(manifest, templates_dir=REPO_ROOT / "agentteams" / "templates"))
    agent_md = rendered["application-tester.agent.md"]
    assert "{MANUAL:APP_TESTER_BASE_URL}" not in agent_md
    assert "{MANUAL:APP_TESTER_MANIFEST_PATH}" not in agent_md
    assert "http://127.0.0.1:4173" in agent_md
    assert "tests/e2e/routes.json" in agent_md
    assert "/api/session" in agent_md
    assert "/api/v2/" in agent_md
    assert "/download" in agent_md
    assert "`75`" in agent_md
    assert "`14`" in agent_md


def test_emitted_team_with_application_tester_passes_doctor(tmp_path: Path):
    brief = _brief(application_tester=True)
    manifest = analyze.build_manifest(brief, framework="copilot-vscode")
    rendered = render.render_all(manifest, templates_dir=REPO_ROOT / "agentteams" / "templates")
    emit.emit_all(rendered, output_dir=tmp_path / ".github" / "agents", overwrite=True)

    assert (tmp_path / ".github" / "agents" / "application-tester.agent.md").is_file()
    rc = run_doctor(str(tmp_path))
    assert rc == 0


def test_pure_unit_guards_and_contract_validators():
    # Same-origin, SSRF, file://, and GET denylist guards
    assert _application_tester.is_url_allowed(
        "http://127.0.0.1:8080/dashboard", base_url="http://127.0.0.1:8080"
    ) == (True, "ok")
    assert not _application_tester.is_url_allowed(
        "https://evil.example/phish", base_url="http://127.0.0.1:8080"
    )[0]
    assert not _application_tester.is_url_allowed(
        "file:///etc/passwd", base_url="http://127.0.0.1:8080"
    )[0]
    assert not _application_tester.is_url_allowed(
        "http://169.254.169.254/latest/meta-data/", base_url="http://169.254.169.254"
    )[0]
    assert not _application_tester.is_url_allowed(
        "http://127.0.0.1:8080/logout", base_url="http://127.0.0.1:8080"
    )[0]

    # Header redaction (S-1 / S-14)
    redacted = _application_tester.redact_headers({
        "Authorization": "Bearer secret",
        "Cookie": "sid=abc",
        "Set-Cookie": "sid=xyz; HttpOnly",
        "Content-Type": "application/json",
    })
    assert redacted["Authorization"] == "[REDACTED]"
    assert redacted["Cookie"] == "[REDACTED]"
    assert redacted["Set-Cookie"] == "[REDACTED]"
    assert redacted["Content-Type"] == "application/json"

    # capability_check.json contract
    assert _application_tester.validate_capability_check({
        "status": "DEGRADED_AUTH",
        "degraded_mode": True,
        "verdict_cap": "INCONCLUSIVE",
        "checks": [{"name": "auth_probe", "status": "FAIL"}],
    }) == []
    assert _application_tester.validate_capability_check({
        "status": "DEGRADED_AUTH",
        "degraded_mode": True,
        "verdict_cap": "PASS",
        "checks": [],
    }) != []

    # harness_parity.json contract
    assert _application_tester.validate_harness_parity({
        "harness_script_sha256": "a" * 64,
        "harness_git_sha": "abc1234",
        "harness_dirty": False,
        "target_repo_git_sha": "def5678",
        "route_manifest_sha256": "b" * 64,
        "parity_status": "PARITY_OK",
    }) == []

    # retention_audit.json contract
    assert _application_tester.validate_retention_audit({
        "mode": "dry-run",
        "root_dir": "outputs/app-tester/",
        "retention_days": 30,
        "removed": [],
        "preserved": ["outputs/app-tester/run1/steps/step_001_home.png"],
    }) == []
    assert _application_tester.validate_retention_audit({
        "mode": "prune",
        "root_dir": "docs_src/",
        "retention_days": 30,
        "removed": [],
        "preserved": [],
    }) != []


@pytest.mark.browser
def test_live_playwright_loopback_smoke(tmp_path: Path):
    """Optional live Playwright smoke test against ephemeral 127.0.0.1:0 (zero external network)."""
    pw_sync = pytest.importorskip("playwright.sync_api", reason="playwright extra not installed")

    class _Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            body = b"<!doctype html><html><body><h1>App Tester Smoke</h1><a href='/ok'>OK</a></body></html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format, *args):  # noqa: A002
            return

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with pw_sync.sync_playwright() as p:
            if not Path(p.chromium.executable_path).is_file():
                pytest.skip("Playwright Chromium binary not installed")
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            page.goto(f"http://127.0.0.1:{port}/", wait_until="domcontentloaded")
            assert page.locator("h1").inner_text() == "App Tester Smoke"
            shot = tmp_path / "step_001_home.png"
            page.screenshot(path=str(shot))
            digest = hashlib.sha256(shot.read_bytes()).hexdigest()
            assert len(digest) == 64
            browser.close()
    finally:
        server.shutdown()
        server.server_close()
