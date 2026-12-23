"""Tests for the opt-in application-tester archetype (v1.7.9 M4)."""

from __future__ import annotations

import base64
import copy
import hashlib
import http.server
import json
import os
import stat
import subprocess
import threading
import types
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs

import pytest

from agentteams import _application_tester, analyze, app_tester_runner, brief_schema, emit, feature_catalog, render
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

    # Verify C-3 + rendered character ceiling (< 30,000; target < 22,000) across all 7 surfaces even with monitor_mode
    brief_mon = _brief(
        application_tester={
            "enabled": True,
            "monitor_mode": {"enabled": True, "target_path_id": "/health", "interval_s": 30},
        }
    )
    for fw in ALL_SEVEN_SURFACES:
        m_mon = analyze.build_manifest(brief_mon, framework=fw)
        r_mon = dict(render.render_all(m_mon, templates_dir=REPO_ROOT / "agentteams" / "templates"))
        rendered_mon = FRAMEWORKS[fw]().render_agent_file(
            r_mon["application-tester.agent.md"], "application-tester", m_mon
        )
        assert len(rendered_mon) < 22000, (fw, len(rendered_mon))
        assert "application-tester-contracts.reference.md" in rendered_mon, fw
        assert "Post-Deploy Monitor Mode" in rendered_mon, fw

    # Verify strict C-3 tool bounds on canonical rendered markdown (no edit tool)
    manifest = analyze.build_manifest(brief, framework="copilot-vscode")
    rendered = dict(render.render_all(manifest, templates_dir=REPO_ROOT / "agentteams" / "templates"))
    agent_md = rendered["application-tester.agent.md"]
    assert "Post-Deploy Monitor Mode" not in agent_md
    assert "user-invocable: false" in agent_md
    assert "tools: ['read', 'search', 'execute']" in agent_md
    assert "'edit'" not in agent_md.split("---", 2)[1]
    assert '"edit"' not in agent_md.split("---", 2)[1]
    assert "references/application-tester-contracts.reference.md" in rendered
    assert "<!-- AGENTTEAMS:BEGIN app_tester_contracts v=1 -->" in rendered["references/application-tester-contracts.reference.md"]

    # Verify orchestrator routing, G12 rollback-output guardrail, and terse role hooks
    orch_md = rendered["orchestrator.agent.md"]
    assert "@application-tester" in orch_md
    assert "rollback command as a ready-to-paste action step" in orch_md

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
    assert "max_steps=75" in agent_md
    assert "retention_days=14" in agent_md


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


def test_schema_g1_to_g12_fields_and_inline_secret_rejection():
    valid_cfg = {
        "enabled": True,
        "base_url": "https://app.example.test",
        "idp_origins": ["https://idp.example.test"],
        "idp_form_actions": ["https://idp.example.test/login", "https://idp.example.test/otp"],
        "api_origins": ["https://api.example.test"],
        "ignore_paths": ["/csp-report", "/telemetry/"],
        "min_data_calls": 2,
        "auth_max_posts": 4,
        "auth_timeout_s": 60,
        "auth_max_sessions": 2,
        "matrix": {
            "strategy": "pairwise",
            "max_cells": 8,
            "dimensions": {"role": ["reader", "editor"], "address_family": ["ipv4", "ipv6"]},
            "symptom_cells": [{"role": "reader", "address_family": "ipv4"}],
        },
        "test_identities": [
            {
                "id": "reader_a",
                "username_env": "APP_TEST_USER_A",
                "password_env": "APP_TEST_PASS_A",
                "totp_keychain_service": "app-tester-totp",
                "totp_keychain_account": "reader_a",
                "expected_persona": "reader",
                "tenant": "tenant_alpha",
                "factor_owner": "security-ops",
                "factor_removal_date": "2027-06-01",
            }
        ],
        "privilege_markers": {"reader": {"forbidden_selectors": ["[data-staff-panel]"]}},
        "monitor_mode": {"enabled": True, "target_path_id": "/health", "interval_s": 30, "clearance_id": "MON-001"},
    }
    assert brief_schema.schema_errors(_brief(application_tester=valid_cfg)) == []

    bad_ident_secret = copy.deepcopy(valid_cfg)
    bad_ident_secret["test_identities"][0]["totp_secret"] = "JBSWY3DPEHPK3PXP"
    assert brief_schema.schema_errors(_brief(application_tester=bad_ident_secret)) != []

    bad_ident_env = copy.deepcopy(valid_cfg)
    bad_ident_env["test_identities"][0]["username_env"] = "lowercase_env"
    assert brief_schema.schema_errors(_brief(application_tester=bad_ident_env)) != []

    bad_interval = copy.deepcopy(valid_cfg)
    bad_interval["monitor_mode"]["interval_s"] = 5
    assert brief_schema.schema_errors(_brief(application_tester=bad_interval)) != []


def test_g1_bounded_auth_phase_and_g2_g3_origin_beacon_precedence():
    common = {
        "base_url": "https://app.example.test",
        "idp_origins": ("https://idp.example.test",),
        "idp_form_actions": ("https://idp.example.test/login", "https://idp.example.test/otp"),
        "api_origins": ("https://api.example.test",),
    }
    # G1: IdP POST allowed in auth, refused in explore, refused on timeout/post-budget/session-budget
    d_auth = _application_tester.evaluate_request(
        "https://idp.example.test/login", method="POST", kind="subrequest", phase="auth", auth_posts_used=0, **common
    )
    assert d_auth.allowed and d_auth.classification == "auth_post"

    assert not _application_tester.evaluate_request(
        "https://idp.example.test/login", method="POST", kind="subrequest", phase="explore", **common
    ).allowed
    assert not _application_tester.evaluate_request(
        "https://idp.example.test/login", method="POST", kind="subrequest", phase="auth", auth_elapsed_s=61.0, auth_timeout_s=60, **common
    ).allowed
    assert not _application_tester.evaluate_request(
        "https://idp.example.test/login", method="POST", kind="subrequest", phase="auth", auth_posts_used=4, auth_max_posts=4, **common
    ).allowed
    assert _application_tester.evaluate_request(
        "https://idp.example.test/login", method="POST", kind="subrequest", phase="auth", auth_sessions_used=2, auth_max_sessions=2, **common
    ).allowed
    assert not _application_tester.evaluate_request(
        "https://idp.example.test/login", method="POST", kind="subrequest", phase="auth", auth_sessions_used=3, auth_max_sessions=2, **common
    ).allowed
    assert not _application_tester.evaluate_request(
        "https://idp.example.test/otp", method="POST", kind="subrequest", phase="auth", otp_attempts_in_session=1, is_otp_submission=True, **common
    ).allowed

    # G2: api_origins subrequest allowed, top-level navigation blocked; origin+prefix silent-204 matching
    sub_api = _application_tester.evaluate_request(
        "https://api.example.test/v1/items", method="GET", kind="subrequest", phase="explore", **common
    )
    assert sub_api.allowed and sub_api.classification == "subrequest"
    assert not _application_tester.evaluate_request(
        "https://api.example.test/v1/items", method="GET", kind="navigation", phase="explore", **common
    ).allowed
    assert _application_tester.matches_origin_or_path_prefix(
        "https://api.example.test/v1/items", base_url="https://app.example.test",
        prefixes=("https://api.example.test/v1/",), extra_origins=("https://api.example.test",),
    ) == "https://api.example.test/v1/"
    assert _application_tester.matches_origin_or_path_prefix(
        "https://app.example.test/api/projects", base_url="https://app.example.test", prefixes=("/api/",),
    ) == "/api/"

    # G3: ignore_paths evaluated before non-GET blocking; absent defaults to ["/csp-report"], explicit [] disables
    assert _application_tester.resolve_ignore_paths({}) == ("/csp-report",)
    assert _application_tester.resolve_ignore_paths({"ignore_paths": []}) == ()
    beacon = _application_tester.evaluate_request(
        "https://app.example.test/csp-report", method="POST", kind="subrequest", phase="explore", **common
    )
    assert beacon.allowed and beacon.classification == "ignored"
    no_ignore = _application_tester.evaluate_request(
        "https://app.example.test/csp-report", method="POST", kind="subrequest", phase="explore", ignore_paths=(), **common
    )
    assert not no_ignore.allowed


def test_g4_g5_g6_g7_matrix_environment_and_verdict_lattice():
    # G4: state hash volatility removal & min_data_calls verdict uncapped when unset vs INCONCLUSIVE on EMPTY_COVERAGE
    h1 = _application_tester.normalize_state_hash({"path": "/items", "heading": "Items", "nonce": "abc", "ts": "1"})
    h2 = _application_tester.normalize_state_hash({"path": "/items", "heading": "Items", "nonce": "xyz", "ts": "999"})
    assert h1 == h2
    assert _application_tester.compute_verdict(findings=[], inconclusive_reasons=[]) == "PASS"
    assert _application_tester.compute_verdict(findings=[], inconclusive_reasons=["EMPTY_COVERAGE"]) == "INCONCLUSIVE"
    assert _application_tester.compute_verdict(findings=[], inconclusive_reasons=["PERSONA_MISMATCH"]) == "INCONCLUSIVE"

    # G5: pairwise selection within max_cells + ceiling refusal
    sel = _application_tester.select_matrix_cells({
        "strategy": "pairwise",
        "max_cells": 6,
        "dimensions": {"role": ["reader", "editor"], "browser": ["chromium", "webkit"], "net": ["ipv4", "ipv6"]},
        "symptom_cells": [{"browser": "chromium", "net": "ipv6", "role": "reader"}],
    })
    selected = [c for c in sel["cells"] if c["disposition"] != "SKIPPED_BY_STRATEGY"]
    assert sel["status"] == "OK" and len(selected) <= 6
    assert selected[0]["mandatory"] is True
    too_many = _application_tester.select_matrix_cells({
        "strategy": "pairwise",
        "max_cells": 1,
        "symptom_cells": [{"a": "1"}, {"a": "2"}],
    })
    assert too_many["status"] == "CONFIG_ERROR" and too_many["verdict_cap"] == "INCONCLUSIVE"
    assert _application_tester.validate_coverage({
        "strategy": "pairwise", "max_cells": 4, "dimensions": {},
        "symptom_cell_ids": ["cell-1"], "cells": [{"cell_id": "cell-1", "disposition": "NOT_COVERED", "mandatory": True}],
        "all_symptom_cells_covered": True, "overall_verdict_cap": "INCONCLUSIVE",
    }) != []

    # Verify runner maps unavailable IPv6 env to NOT_COVERED and INCONCLUSIVE on mandatory cell
    cov_ipv4_only, cfg_err = app_tester_runner._evaluate_matrix_against_env(
        {"strategy": "explicit", "max_cells": 4, "symptom_cells": [{"address_family": "ipv6", "role": "reader"}]},
        {"ipv4_available": True, "ipv6_available": False},
    )
    assert not cfg_err
    assert cov_ipv4_only["all_symptom_cells_covered"] is False
    assert cov_ipv4_only["cells"][0]["disposition"] == "NOT_COVERED"
    assert cov_ipv4_only["cells"][0]["reason"] == "environment_unavailable:ipv6"

    # G6: environment enums only (no raw IPs per S-8)
    env = _application_tester.probe_environment(
        {"base": "https://app.example.test", "api": "https://api.example.test"},
        resolver=lambda host, port, fam, sock: [(2, 1, 6, "", ("127.0.0.1", port))],
    )
    assert env["ipv4_available"] is True and env["origins"] == {"base": "ipv4", "api": "ipv4"}
    assert _application_tester.validate_capability_check({
        "status": "READY", "degraded_mode": False, "verdict_cap": "PASS", "checks": [], "environment": env,
    }) == []
    assert _application_tester.validate_capability_check({
        "status": "READY", "degraded_mode": False, "verdict_cap": "PASS", "checks": [],
        "environment": {"ipv4_available": True, "note": "leaked 10.24.0.5"},
    }) != []
    assert _application_tester.validate_capability_check({
        "status": "READY", "degraded_mode": False, "verdict_cap": "PASS", "checks": [],
        "environment": {"ipv6_available": True, "note": "2001:db8::1"},
    }) != []


def test_g8_rfc6238_totp_vectors_keychain_and_identity_validation(monkeypatch: pytest.MonkeyPatch):
    k1 = base64.b32encode(b"12345678901234567890").decode()
    k256 = base64.b32encode(b"12345678901234567890123456789012").decode()
    k512 = base64.b32encode(b"1234567890123456789012345678901234567890123456789012345678901234").decode()
    vectors = [
        (59, "sha1", k1, "94287082"), (59, "sha256", k256, "46119246"), (59, "sha512", k512, "90693936"),
        (1111111109, "sha1", k1, "07081804"), (1111111109, "sha256", k256, "68084774"), (1111111109, "sha512", k512, "25091201"),
        (1111111111, "sha1", k1, "14050471"), (1111111111, "sha256", k256, "67062674"), (1111111111, "sha512", k512, "99943326"),
        (1234567890, "sha1", k1, "89005924"), (1234567890, "sha256", k256, "91819424"), (1234567890, "sha512", k512, "93441116"),
        (2000000000, "sha1", k1, "69279037"), (2000000000, "sha256", k256, "90698825"), (2000000000, "sha512", k512, "38618901"),
        (20000000000, "sha1", k1, "65353130"), (20000000000, "sha256", k256, "77737706"), (20000000000, "sha512", k512, "47863826"),
    ]
    for ts, digest, secret_b32, expected in vectors:
        assert _application_tester.generate_totp(secret_b32, timestamp=ts, digits=8, digest=digest) == expected

    # Mocked macOS & Linux keychain backends plus callable override
    assert _application_tester.read_totp_secret_from_keychain(
        "svc", "acct", backend=lambda s, a: f"B32_{s}_{a}".upper()
    ) == "B32_SVC_ACCT"
    cmds: list[list[str]] = []

    def _fake_subprocess_run(cmd, **_kw):
        cmds.append(list(cmd))
        return types.SimpleNamespace(returncode=0, stdout="JBSWY3DPEHPK3PXP\n", stderr="")

    monkeypatch.setattr(subprocess, "run", _fake_subprocess_run)
    assert _application_tester.read_totp_secret_from_keychain(
        "svc", "acct", platform_name="Darwin",
    ) == "JBSWY3DPEHPK3PXP"
    assert cmds[-1][0] == "/usr/bin/security"
    assert _application_tester.read_totp_secret_from_keychain(
        "svc", "acct", platform_name="Linux",
    ) == "JBSWY3DPEHPK3PXP"
    assert cmds[-1][0] == "secret-tool"
    assert _application_tester.validate_test_identities([{"id": "bad", "password": "secret"}]) != []
    assert _application_tester.validate_test_identities([{"id": "bad", "username_env": "lowercase"}]) != []


def test_g9_g10_g11_g12_correlation_monitor_cli_flaky_and_update_merge(tmp_path: Path):
    # G9: server_correlation.json window + clock skew
    sc_ok = {
        "window_start": "2026-12-23T10:00:00Z", "window_end": "2026-12-23T10:05:00Z",
        "measured_clock_skew_s": 1.5, "skew_tolerance_s": 5.0,
        "route_status_counts": {"200": 3}, "reason_codes": ["FIXED"], "probe_id": "probe-1",
    }
    assert _application_tester.validate_server_correlation(
        sc_ok, run_start="2026-12-23T10:01:00Z", run_end="2026-12-23T10:02:00Z", expected_reason="FIXED",
    ) == []
    assert _application_tester.validate_server_correlation(
        {**sc_ok, "measured_clock_skew_s": 12.0}, run_start="2026-12-23T10:01:00Z", run_end="2026-12-23T10:02:00Z",
    ) != []

    # G11/G12: FLAKY caps at PASS_WITH_NOTES, REPRODUCIBLE forces FAIL, run_report enforces staff_ui_visible/tenant
    assert _application_tester.compute_verdict(findings=[{"code": "HTTP_ERROR", "status": "FLAKY"}]) == "PASS_WITH_NOTES"
    assert _application_tester.compute_verdict(findings=[
        {"code": "HTTP_ERROR", "status": "FLAKY"}, {"code": "CONSOLE_ERROR", "status": "REPRODUCIBLE"},
    ]) == "FAIL"
    assert _application_tester.validate_run_report({
        "run_id": "r1", "mode": "explore", "verdict": "PASS_WITH_NOTES",
        "phases_used": ["explore"], "auth_sessions_used": 0,
        "steps": [{
            "step_index": 1, "phase": "explore", "auth_session_index": 0,
            "staff_ui_visible": False, "tenant": "t1", "screenshot_sha256": "a" * 64,
        }],
        "data_call_count": 1, "ignored_request_count": 1, "states_visited": ["s1"],
        "uncovered_mutating_controls": [], "findings": [{"code": "HTTP_ERROR", "status": "FLAKY"}],
    }) == []
    assert _application_tester.validate_run_report({
        "run_id": "r1", "mode": "explore", "verdict": "PASS",
        "phases_used": ["explore"], "auth_sessions_used": 0,
        "steps": [{"step_index": 1}],
        "data_call_count": 0, "ignored_request_count": 0, "states_visited": [],
        "uncovered_mutating_controls": [], "findings": [],
    }) != []

    # G10: monitor exit codes, clearance enforcement, 0o600 ledger, and fail-closed missing browser
    assert app_tester_runner.monitor_exit_code("PASS") == 0
    assert app_tester_runner.monitor_exit_code("PASS_WITH_NOTES") == 1
    assert app_tester_runner.monitor_exit_code("FAIL") == 2
    assert app_tester_runner.monitor_exit_code("INCONCLUSIVE") == 2

    cfg_path = tmp_path / "cfg.json"
    cfg_path.write_text(json.dumps({
        "base_url": "https://app.example.test",
        "verify_server_fix": True,
        "matrix": {"strategy": "pairwise", "max_cells": 4, "symptom_cells": [{"role": "reader"}]},
    }), encoding="utf-8")
    ledger_dir = tmp_path / "ledger"
    out_dir = tmp_path / "out_explore"
    rc_explore = app_tester_runner.main(["--mode", "explore", "--config", str(cfg_path), "--output-dir", str(out_dir)])
    assert rc_explore == 0  # fail-closed BLOCKED -> INCONCLUSIVE (exit 0 in explore)
    assert json.loads((out_dir / "run_report.json").read_text(encoding="utf-8"))["verdict"] == "INCONCLUSIVE"

    # Missing clearance -> exit 2; valid clearance (max_uses=1) -> runs, writes 0o600 ledger, 2nd run exhausted -> exit 2
    assert app_tester_runner.main([
        "--mode", "monitor", "--config", str(cfg_path), "--output-dir", str(tmp_path / "m1"),
        "--monitor-ledger-dir", str(ledger_dir),
    ]) == 2
    assert app_tester_runner.main(["--mode", "monitor", "--config", str(cfg_path), "--interval-s", "5"]) == 2
    exp_future = (datetime.now(timezone.utc) + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    clr = tmp_path / "clr.json"
    clr.write_text(json.dumps({"clearance_id": "C-1", "max_uses": 1, "expires_at": exp_future}), encoding="utf-8")
    assert app_tester_runner.main([
        "--mode", "monitor", "--config", str(cfg_path), "--clearance-file", str(clr),
        "--monitor-ledger-dir", str(ledger_dir), "--output-dir", str(tmp_path / "m2"),
    ]) == 2  # BLOCKED because no Playwright -> INCONCLUSIVE -> exit 2, yet consumes 1 ledger entry
    assert stat.S_IMODE((ledger_dir / "C-1.jsonl").stat().st_mode) == 0o600
    clr_exp = tmp_path / "clr_exp.json"
    clr_exp.write_text(json.dumps({"clearance_id": "C-2", "max_uses": 2, "expires_at": "2020-01-01T00:00:00Z"}), encoding="utf-8")
    assert app_tester_runner.main([
        "--mode", "monitor", "--config", str(cfg_path), "--clearance-file", str(clr_exp),
        "--monitor-ledger-dir", str(ledger_dir), "--output-dir", str(tmp_path / "m3"),
    ]) == 2

    # --update --merge preserves ## Project-Specific Notes across all 7 surfaces
    brief = _brief(application_tester=True)
    for fw in ALL_SEVEN_SURFACES:
        tdir = tmp_path / f"merge_{fw}"
        m = analyze.build_manifest(brief, framework=fw)
        rendered = render.render_all(m, templates_dir=REPO_ROOT / "agentteams" / "templates")
        first_emit = emit.emit_all(rendered, output_dir=tdir, overwrite=True)
        assert not first_emit.errors, (fw, first_emit.errors)
        sentinel = f"\nCustom Auth Adapter Note for {fw}: keep-me-verbatim\n"
        edited_paths: list[Path] = []
        for written_path in first_emit.written:
            p = Path(written_path)
            if p.is_file() and "## Project-Specific Notes" in p.read_text(encoding="utf-8"):
                p.write_text(p.read_text(encoding="utf-8") + sentinel, encoding="utf-8")
                edited_paths.append(p)
        assert edited_paths, fw
        merge_emit = emit.emit_all(rendered, output_dir=tdir, merge=True)
        assert not merge_emit.errors, (fw, merge_emit.errors)
        for p in edited_paths:
            assert "keep-me-verbatim" in p.read_text(encoding="utf-8"), (fw, p)


@pytest.mark.browser
def test_live_playwright_loopback_smoke(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Multi-origin loopback G1-G12 smoke test (zero external network)."""
    pw_sync = pytest.importorskip("playwright.sync_api", reason="playwright extra not installed")
    with pw_sync.sync_playwright() as p:
        if not Path(p.chromium.executable_path).is_file():
            pytest.skip("Playwright Chromium binary not installed")

    totp_secret = base64.b32encode(b"12345678901234567890").decode()
    state: dict[str, object] = {"otp_ok": False, "remember_unchecked": True, "csp_beacons": 0, "api_hits": 0}
    ports: dict[str, int] = {}

    class _BaseHandler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            if self.path.startswith("/staff-leak"):
                body = b"<!doctype html><html><body><div data-staff-panel='1'>Staff</div><h1>Staff</h1></body></html>"
            else:
                body = (
                    "<!doctype html><html><body><h1>App Home</h1>"
                    "<button type='button' id='load-btn' onclick='loadData()'>Load Items</button>"
                    "<div id='items'></div><script>"
                    "fetch('/csp-report', {method:'POST', body:'{}'});"
                    f"function loadData(){{fetch('http://127.0.0.1:{ports['api']}/v1/items')"
                    ".then(r=>r.json()).then(d=>{document.getElementById('items').textContent=d.items.join(',');});}"
                    "</script></body></html>"
                ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):  # noqa: N802
            if self.path == "/csp-report":
                state["csp_beacons"] = int(state["csp_beacons"]) + 1
                self.send_response(204)
                self.end_headers()
                return
            self.send_response(404)
            self.end_headers()

        def log_message(self, format, *args):  # noqa: A002
            return

    class _IdpHandler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            if self.path.startswith("/otp"):
                html = (
                    "<!doctype html><html><body><form method='POST' action='/otp'>"
                    "<input name='otp'><input type='checkbox' name='remember_device' checked>"
                    "<button type='submit'>Verify</button></form></body></html>"
                ).encode("utf-8")
            else:
                html = (
                    "<!doctype html><html><body><form method='POST' action='/login'>"
                    "<input name='username'><input type='password' value=''>"
                    "<input type='checkbox' name='remember_device' checked>"
                    "<button type='submit'>Sign In</button></form></body></html>"
                ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)

        def do_POST(self):  # noqa: N802
            length = int(self.headers.get("Content-Length") or "0")
            form = parse_qs(self.rfile.read(length).decode("utf-8"))
            if "remember_device" in form:
                state["remember_unchecked"] = False
            if self.path.startswith("/login"):
                self.send_response(302)
                self.send_header("Location", "/otp")
                self.end_headers()
                return
            if self.path.startswith("/otp"):
                submitted = (form.get("otp") or [""])[0]
                if submitted == _application_tester.generate_totp(totp_secret):
                    state["otp_ok"] = True
                    self.send_response(302)
                    self.send_header("Location", f"http://127.0.0.1:{ports['base']}/")
                    self.end_headers()
                    return
            self.send_response(401)
            self.end_headers()

        def log_message(self, format, *args):  # noqa: A002
            return

    class _ApiHandler(http.server.BaseHTTPRequestHandler):
        def do_OPTIONS(self):  # noqa: N802
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
            self.end_headers()

        def do_GET(self):  # noqa: N802
            state["api_hits"] = int(state["api_hits"]) + 1
            payload = json.dumps({"items": ["alpha", "beta"]}).encode("utf-8")
            self.send_response(200)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, format, *args):  # noqa: A002
            return

    base_srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _BaseHandler)
    idp_srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _IdpHandler)
    api_srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _ApiHandler)
    ports["base"] = base_srv.server_address[1]
    ports["idp"] = idp_srv.server_address[1]
    ports["api"] = api_srv.server_address[1]
    for srv in (base_srv, idp_srv, api_srv):
        threading.Thread(target=srv.serve_forever, daemon=True).start()

    monkeypatch.setenv("AT_TEST_USER", "reader-user")
    monkeypatch.setenv("AT_TEST_PASS", "reader-pass")
    base_url = f"http://127.0.0.1:{ports['base']}"
    idp_origin = f"http://127.0.0.1:{ports['idp']}"
    api_origin = f"http://127.0.0.1:{ports['api']}"
    common_cfg = {
        "base_url": base_url,
        "idp_origins": [idp_origin],
        "idp_form_actions": [f"{idp_origin}/login", f"{idp_origin}/otp"],
        "api_origins": [api_origin],
        "ignore_paths": ["/csp-report"],
        "min_data_calls": 1,
        "tenant": "tenant_alpha",
        "expected_persona": "reader",
        "privilege_markers": {"reader": {"forbidden_selectors": ["[data-staff-panel]"]}},
        "auth_entry": {"login_url": f"{idp_origin}/login", "identity_id": "reader_a"},
        "test_identities": [{"id": "reader_a", "username_env": "AT_TEST_USER", "password_env": "AT_TEST_PASS",
                             "totp_keychain_service": "svc", "totp_keychain_account": "reader_a"}],
    }
    try:
        res_ok = app_tester_runner.run_app_tester(
            common_cfg, output_dir=tmp_path / "run_ok", vault_backend=lambda s, a: totp_secret,
        )
        assert state["otp_ok"] is True
        assert state["remember_unchecked"] is True
        assert int(state["csp_beacons"]) >= 1
        assert int(state["api_hits"]) >= 1
        assert res_ok["verdict"] == "PASS"
        rep = res_ok["run_report"]
        assert "auth" in rep["phases_used"] and "explore" in rep["phases_used"]
        assert rep["auth_sessions_used"] == 1
        assert rep["ignored_request_count"] >= 1
        assert rep["data_call_count"] >= 1
        assert all(s["staff_ui_visible"] is False and s["tenant"] == "tenant_alpha" for s in rep["steps"])
        assert not (tmp_path / "run_ok" / "storage_state.json").exists()
        assert not _application_tester.evaluate_request(
            f"{idp_origin}/login", base_url=base_url, method="POST", kind="subrequest", phase="explore",
            idp_origins=(idp_origin,), idp_form_actions=(f"{idp_origin}/login",),
        ).allowed

        # Landing-only (single_page_only=True) with min_data_calls=1 triggers EMPTY_COVERAGE -> INCONCLUSIVE
        res_empty = app_tester_runner.run_app_tester(
            {**common_cfg, "auth_entry": None, "single_page_only": True, "min_data_calls": 1},
            output_dir=tmp_path / "run_empty",
        )
        assert res_empty["verdict"] == "INCONCLUSIVE"
        assert "EMPTY_COVERAGE" in res_empty["run_report"]["inconclusive_reasons"]

        # Visible forbidden privilege control triggers PERSONA_MISMATCH + staff_ui_visible=True -> INCONCLUSIVE
        res_staff = app_tester_runner.run_app_tester(
            {**common_cfg, "auth_entry": None, "start_path": "/staff-leak", "min_data_calls": None},
            output_dir=tmp_path / "run_staff",
        )
        assert res_staff["verdict"] == "INCONCLUSIVE"
        assert "PERSONA_MISMATCH" in res_staff["run_report"]["inconclusive_reasons"]
        assert any(s["staff_ui_visible"] is True for s in res_staff["run_report"]["steps"])
    finally:
        for srv in (base_srv, idp_srv, api_srv):
            srv.shutdown()
            srv.server_close()
