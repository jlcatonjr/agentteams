"""Regression tests for 2026-W49 placeholder remediation (4 fixes)."""

from __future__ import annotations

from pathlib import Path

import pytest

from agentteams import analyze, ingest, manifest_format, placeholder_scan, tool_metadata_catalog
from agentteams.cli.render_pipeline import _build_final_rendered
from agentteams.frameworks.registry import FRAMEWORKS


def test_pip_and_doc_site_placeholders_omitted_without_module_doc_author():
    desc = {
        "project_name": "PlainRepo",
        "project_goal": "Manage infrastructure configuration.",
        "selected_archetypes": ["technical-validator"],
    }
    manifest = analyze.build_manifest(desc, framework="antigravity")
    manual_names = {item["placeholder"] for item in manifest["manual_required_placeholders"]}
    assert "PIP_PACKAGE_NAME" not in manual_names
    assert "DOC_SITE_CONFIG_FILE" not in manual_names
    assert manifest["auto_resolved_placeholders"]["PIP_PACKAGE_NAME"] == ""
    assert manifest["auto_resolved_placeholders"]["DOC_SITE_CONFIG_FILE"] == ""


def test_pip_and_doc_site_placeholders_flagged_when_module_doc_author_selected():
    desc = {
        "project_name": "PyPkg",
        "project_goal": "Publish a Python package with docs.",
        "selected_archetypes": ["module-doc-author"],
    }
    manifest = analyze.build_manifest(desc, framework="copilot-vscode")
    manual_names = {item["placeholder"] for item in manifest["manual_required_placeholders"]}
    assert "PIP_PACKAGE_NAME" in manual_names
    assert "DOC_SITE_CONFIG_FILE" in manual_names


def test_post_production_auditor_defaults_and_overrides():
    base_desc = {
        "project_name": "AuditRepo",
        "project_goal": "Verify post-production outcomes.",
        "selected_archetypes": ["post-production-auditor"],
        "authority_sources": [
            {"name": "Live repo", "path": "~/githubrepositories/", "scope": "ground truth", "rank": 1},
        ],
    }
    assert ingest.validate(base_desc) == []
    manifest = analyze.build_manifest(base_desc, framework="antigravity")
    files = dict(_build_final_rendered(manifest, FRAMEWORKS["antigravity"](), "AuditRepo"))
    auditor_text = files["post-production-auditor.md"]
    assert "{MANUAL:" not in auditor_text
    assert "`v1`" in auditor_text
    assert "`10`" in auditor_text
    assert "`Live repo (~/githubrepositories/)`" in auditor_text
    assert "`20`" in auditor_text
    assert "tmp/by-week/YYYY-Www/post-production-audit/" in auditor_text

    override_desc = {
        **base_desc,
        "post_production_audit": {
            "trigger_contract_version": "v2.1",
            "bulk_mutation_threshold": 50,
            "source_of_truth_spec": "Postgres orders table",
            "duplicate_cluster_cap": 100,
            "audit_slug": "custom-audit",
        },
    }
    assert ingest.validate(override_desc) == []
    override_manifest = analyze.build_manifest(override_desc, framework="antigravity")
    override_files = dict(_build_final_rendered(override_manifest, FRAMEWORKS["antigravity"](), "AuditRepo"))
    override_text = override_files["post-production-auditor.md"]
    assert "`v2.1`" in override_text
    assert "`50`" in override_text
    assert "`Postgres orders table`" in override_text
    assert "`100`" in override_text
    assert "tmp/by-week/YYYY-Www/custom-audit/" in override_text


@pytest.mark.parametrize("tool_name", ["git", "gh", "pandoc", "doctl", "agentteams", "researchteam"])
def test_common_cli_tools_resolve_full_metadata_without_manual_tokens(tool_name):
    meta = tool_metadata_catalog.well_known_tool_metadata(tool_name)
    assert meta.get("docs_url")
    assert meta.get("api_surface")
    assert meta.get("common_patterns")

    desc = {
        "project_name": "CliRepo",
        "project_goal": "Use CLI tools cleanly.",
        "tools": [{"name": tool_name, "category": "cli"}],
    }
    manifest = analyze.build_manifest(desc, framework="antigravity")
    manual_names = {item["placeholder"] for item in manifest["manual_required_placeholders"]}
    assert not (manual_names & {"TOOL_DOCS_URL", "TOOL_API_SURFACE", "TOOL_COMMON_PATTERNS"})


def test_collect_tool_metadata_suppresses_populated_skill_on_disk(tmp_path: Path):
    skill_path = tmp_path / ".agents" / "skills" / "tool-customcli" / "SKILL.md"
    skill_path.parent.mkdir(parents=True, exist_ok=True)
    skill_path.write_text("# tool-customcli\n\nAll fields populated.\n", encoding="utf-8")

    agents_dir = tmp_path / ".agents" / "agents"
    specs = [
        {
            "slug": "tool-customcli",
            "tool_name": "customcli",
            "docs_url": "",
            "api_surface": "",
            "common_patterns": "",
        }
    ]
    assert manifest_format._collect_tool_metadata_manual_required(
        specs, [], "antigravity", output_dir=agents_dir
    ) == []

    # When one {MANUAL:TOOL_*} remains in the skill file on disk, only that item is reported.
    skill_path.write_text("# tool-customcli\n\nAPI: {MANUAL:TOOL_API_SURFACE}\n", encoding="utf-8")
    remaining = manifest_format._collect_tool_metadata_manual_required(
        specs, [], "antigravity", output_dir=agents_dir
    )
    assert [item["placeholder"] for item in remaining] == ["TOOL_API_SURFACE"]


def test_universal_reference_templates_emit_no_manual_tokens_and_honor_redteam_notes():
    desc = {
        "project_name": "CleanUniversal",
        "project_goal": "Verify clean universal references.",
        "selected_archetypes": ["technical-validator"],
        "reference_db_path": "references/bibliography.bib",
        "style_reference": "STYLE.md",
        "conversion_pipeline": "pandoc -o out.html",
    }
    assert ingest.validate(desc) == []
    manifest = analyze.build_manifest(desc, framework="antigravity")
    files = dict(_build_final_rendered(manifest, FRAMEWORKS["antigravity"](), "CleanUniversal"))

    adjacent = files["references/adjacent-repos.md"]
    redteam = files["references/redteam-methodology.reference.md"]
    assert "{MANUAL:" not in adjacent
    assert "~/githubrepositories/<repo>" in adjacent
    assert ".github/agents/" in adjacent
    assert "{MANUAL:" not in redteam
    assert "<!-- Add project-specific redteam probes and notes here. -->" in redteam
    assert placeholder_scan.scan_manual_tokens(files.items()) == []

    desc_with_notes = {
        **desc,
        "redteam_notes": "- Probe custom auth boundary on /admin.",
    }
    assert ingest.validate(desc_with_notes) == []
    manifest_notes = analyze.build_manifest(desc_with_notes, framework="antigravity")
    files_notes = dict(_build_final_rendered(manifest_notes, FRAMEWORKS["antigravity"](), "CleanUniversal"))
    assert "- Probe custom auth boundary on /admin." in files_notes["references/redteam-methodology.reference.md"]
