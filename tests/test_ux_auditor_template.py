"""Tests for the shipped ux-auditor archetype, conditional reference, and hooks."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from agentteams import analyze, brief_schema, render

REPO_ROOT = Path(__file__).resolve().parents[1]
BASE_BRIEF = json.loads(
    (REPO_ROOT / "examples" / "software-project" / "brief.json").read_text(encoding="utf-8")
)


def _brief(**overrides):
    doc = copy.deepcopy(BASE_BRIEF)
    doc.update(overrides)
    return doc


def test_schema_accepts_user_facing_surfaces_variants():
    for val in (True, False, [], ["web UI", "desktop app"]):
        assert brief_schema.schema_errors(_brief(user_facing_surfaces=val)) == []


def test_schema_rejects_invalid_user_facing_surfaces():
    for bad in (123, "web UI", [""], [42]):
        assert brief_schema.schema_errors(_brief(user_facing_surfaces=bad)) != []


def test_cli_report_html_and_bare_ui_do_not_select_ux_auditor():
    for desc in (
        "A Python CLI tool that generates HTML and PDF reports from CSV files.",
        "Backend API service with CLI flags and automated HTML report output.",
        "Internal library mentioning ui and ux terminology in passing without an app.",
    ):
        brief = _brief(project_goal=desc, components=[{"name": "Core", "description": desc}])
        assert "ux-auditor" not in analyze.select_archetypes(brief)


def test_user_facing_surfaces_opt_in_selects_ux_auditor_and_implies_technical_validator():
    brief = _brief(
        project_goal="A minimal CLI tool.",
        user_facing_surfaces=["interactive CLI prompt", "generated status report"],
        selected_archetypes=["primary-producer", "quality-auditor"],
    )
    manifest = analyze.build_manifest(brief)
    assert "ux-auditor" in manifest["selected_archetypes"]
    assert "technical-validator" in manifest["selected_archetypes"]


def test_user_facing_surfaces_false_or_empty_suppresses_keyword_trigger():
    desc = "An interactive web application with navigation, dialogs, and user onboarding screens."
    for disabled in (False, []):
        brief = _brief(project_goal=desc, user_facing_surfaces=disabled)
        assert "ux-auditor" not in analyze.select_archetypes(brief)


def test_guarded_ui_keyword_cooccurrence_selects_ux_auditor():
    desc = "An interactive web application with user navigation and accessible forms."
    brief = _brief(project_goal=desc)
    assert "ux-auditor" in analyze.select_archetypes(brief)


def test_conditional_emission_and_hooks_when_selected_vs_not_selected():
    # Not selected: no ux-auditor, no experiential-ux reference, all 4 hook placeholders empty
    plain_brief = _brief(project_goal="A Python batch processor that converts CSV to JSON.")
    plain_manifest = analyze.build_manifest(plain_brief)
    assert "ux-auditor" not in plain_manifest["selected_archetypes"]
    plain_paths = {f["path"] for f in plain_manifest["output_files"]}
    assert "ux-auditor.agent.md" not in plain_paths
    assert "references/experiential-ux.reference.md" not in plain_paths
    for key in (
        "UX_AUDITOR_ROUTING_ROWS",
        "UX_BRIEF_MANIFEST_ROW",
        "UX_BRIEF_SECTION",
        "UX_AUDIT_WF1_NOTE",
        "UX_AUDIT_GATE_SECTION",
        "UX_AUDITOR_TERSE_ROLE",
    ):
        assert plain_manifest["auto_resolved_placeholders"][key] == ""

    # Selected: ux-auditor + experiential-ux reference + non-empty hooks
    ux_brief = _brief(user_facing_surfaces=["web app"])
    ux_manifest = analyze.build_manifest(ux_brief)
    assert "ux-auditor" in ux_manifest["selected_archetypes"]
    ux_paths = {f["path"] for f in ux_manifest["output_files"]}
    assert "ux-auditor.agent.md" in ux_paths
    assert "references/experiential-ux.reference.md" in ux_paths
    assert "@ux-auditor" in ux_manifest["auto_resolved_placeholders"]["UX_AUDITOR_ROUTING_ROWS"]
    assert "ux_brief" in ux_manifest["auto_resolved_placeholders"]["UX_BRIEF_MANIFEST_ROW"]
    assert "AGENTTEAMS:BEGIN ux_brief" in ux_manifest["auto_resolved_placeholders"]["UX_BRIEF_SECTION"]
    assert "Workflows 1 and 2" in ux_manifest["auto_resolved_placeholders"]["UX_AUDIT_WF1_NOTE"]
    assert "**UX audit.**" in ux_manifest["auto_resolved_placeholders"]["UX_AUDIT_GATE_SECTION"]
    assert "`@ux-auditor`" in ux_manifest["auto_resolved_placeholders"]["UX_AUDITOR_TERSE_ROLE"]


def test_project_repositories_and_cross_component_gui_do_not_select_ux_auditor():
    pr_brief = json.loads((REPO_ROOT / "examples" / "project-repositories" / "brief.json").read_text(encoding="utf-8"))
    assert "ux-auditor" not in analyze.select_archetypes(pr_brief)

    split_brief = _brief(
        project_goal="Interactive HTML data visualizations.",
        components=[
            {"name": "Model", "description": "Python simulation with GUI.py runner."},
            {"name": "Charts", "description": "Interactive Plotly exports."},
        ],
    )
    assert "ux-auditor" not in analyze.select_archetypes(split_brief)


def test_rendered_ux_auditor_and_reference_contract():
    ux_brief = _brief(user_facing_surfaces=["web app"])
    manifest = analyze.build_manifest(ux_brief)
    rendered = dict(render.render_all(manifest, templates_dir=REPO_ROOT / "agentteams" / "templates"))

    assert "ux-auditor.agent.md" in rendered
    assert "references/experiential-ux.reference.md" in rendered

    agent_text = rendered["ux-auditor.agent.md"]
    assert "user-invocable: false" in agent_text
    assert "tools: ['read', 'search']" in agent_text
    assert "AGENTTEAMS:BEGIN content_privacy v=1" in agent_text
    assert "instruction-authority.reference.md" in agent_text
    assert "S-1" in agent_text and "S-8" in agent_text

    ref_text = rendered["references/experiential-ux.reference.md"]
    assert "AGENTTEAMS:BEGIN content v=2" in ref_text
    assert "sha256 cce8e643989d" in ref_text
    assert "SC 2.1.2" in ref_text and "SC 2.4.3" in ref_text
    assert "SC 1.4.3" in ref_text and "advisory companion check" in ref_text
    assert "Tie-break — XG-05 vs XN-02" in ref_text and "**XN-02 governs**" in ref_text
    assert "0 audit rounds" in ref_text
    assert "provisional" in ref_text.lower()

    wf_text = rendered["references/orchestrator-workflows.reference.md"]
    assert "apply the UX audit gate below Workflow 2" in wf_text
    assert "**UX audit.** *(Workflows 1 and 2.)*" in wf_text


def test_multi_framework_ux_auditor_smoke():
    from agentteams.frameworks.registry import FRAMEWORKS

    for fw in ("copilot-vscode", "claude", "goose", "codex", "antigravity", "grok"):
        ux_brief = _brief(user_facing_surfaces=["web app"])
        manifest = analyze.build_manifest(ux_brief, framework=fw)
        rendered = dict(render.render_all(manifest, templates_dir=REPO_ROOT / "agentteams" / "templates"))
        adapter = FRAMEWORKS[fw]()
        agent_out = adapter.render_agent_file(rendered["ux-auditor.agent.md"], "ux-auditor", manifest)
        assert "ux-auditor" in agent_out.lower() or "UX Auditor" in agent_out, fw
        assert "references/experiential-ux.reference.md" in rendered, fw
        assert "content_privacy" in agent_out, fw
