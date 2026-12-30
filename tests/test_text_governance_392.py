"""test_text_governance_392.py — regression tests for #392 Wave 1 + Wave 2 text-governance items.

Covers:
- Item 17: adopted agents listed in instruction-file Agent Team fence + declared existing-agent
  workstream_experts without generating duplicate component files.
- Item 2: voice_governance optional schema block (rejects unknown subkeys) + Markdown heading ingest.
- Item 3: style-guardian renders calibration-sources table, deviation-catalog reference, and style_rules.
- Item 4: numbered, severity-ranked E/A/V deviation-catalog contract (E > A > V tie-break; default
  A-series when unset, project catalog replaces default when set).
- Item 5: richer style report fields (Series counts, Severity tally, [CODE], Calibration source).
- Item 8: selector honesty in manifest (archetype_selection_reasons + selection_warnings) and --dry-run --json.
- Item 11b: Markdown ## Source Repositories table ingest into source_repositories without corrupting
  authority_sources.
- Item 10: quality-auditor optional defect_taxonomy extension reference (byte-identical when unset).
- Item 6: python -m agentteams.prose_metrics bounded-pattern CLI (MD + HTML, defaults exit 0, threshold
  violations exit 1, ReDoS nested quantifiers rejected).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from agentteams import analyze, ingest, prose_metrics, render
from agentteams.adopted_agents import adopt_orphan_agents, format_adopted_roster_section
from agentteams.ingest import validate as validate_description


TEMPLATES_DIR = Path(render.__file__).resolve().parent / "templates"


def _base_brief(**extra) -> dict:
    brief = {
        "project_name": "WritingBook",
        "project_goal": "Author a technical manuscript with rigorous voice calibration and chapter reviews.",
        "deliverable_type": "book chapters",
        "output_format": "Markdown",
        "primary_output_dir": "manuscript/",
    }
    brief.update(extra)
    return brief


# ---------------------------------------------------------------------------
# Item 17: Adopted roster in instruction file + declared workstream_experts
# ---------------------------------------------------------------------------

def test_item17_adopted_agents_appear_in_instruction_roster_and_empty_is_byte_identical():
    assert format_adopted_roster_section([]) == ""
    manifest_plain = analyze.build_manifest(_base_brief())
    assert manifest_plain["auto_resolved_placeholders"]["ADOPTED_AGENT_ROSTER_SECTION"] == ""

    manifest = analyze.build_manifest(_base_brief())
    adopt_orphan_agents(
        manifest,
        ["ch01-expert", "voice-style"],
        metadata={
            "ch01-expert": {"name": "Chapter 1", "description": "Guards chapter 1 claims"},
            "voice-style": {"name": "Voice Style", "description": "Calibrates author voice"},
        },
        agent_dir=".github/agents",
        agent_ext=".agent.md",
    )
    rendered = dict(render.render_all(manifest, templates_dir=TEMPLATES_DIR))
    instr = rendered["../copilot-instructions.md"]
    assert "### Adopted Agents" in instr
    assert "`@ch01-expert`" in instr
    assert "`@voice-style`" in instr


def test_item17_declared_workstream_experts_listed_without_duplicate_files():
    brief = _base_brief(
        components=[{"slug": "ch01", "name": "Chapter 1"}],
        workstream_experts=[
            "ch01-expert",  # duplicate of generated component expert — must deduplicate
            {"slug": "ch02-bespoke", "name": "Chapter 2 Bespoke Expert"},
            "ch03-bespoke",
        ],
    )
    errors = validate_description(brief)
    assert errors == [], errors
    manifest = analyze.build_manifest(brief)
    rendered = dict(render.render_all(manifest, templates_dir=TEMPLATES_DIR))
    instr = rendered["../copilot-instructions.md"]
    assert "`@ch01-expert`" in instr
    assert "`@ch02-bespoke` — Chapter 2 Bespoke Expert *(existing agent)*" in instr
    assert "`@ch03-bespoke`" in instr
    # Must NOT emit duplicate agent files for declared existing experts
    assert "ch01-expert.agent.md" in rendered
    assert "ch02-bespoke.agent.md" not in rendered
    assert "ch02-bespoke-expert.agent.md" not in rendered
    assert "ch03-bespoke.agent.md" not in rendered


# ---------------------------------------------------------------------------
# Item 2: voice_governance schema block + Markdown ingest
# ---------------------------------------------------------------------------

def test_item2_voice_governance_schema_accepts_valid_and_rejects_unknown():
    valid = _base_brief(
        voice_governance={
            "profile_ref": "references/voice-profile.md",
            "calibration_sources": [
                {"path": "samples/ch01.md", "features": ["cadence", "active voice"]},
            ],
            "deviation_catalog_ref": "references/deviation-catalog.md",
            "priority_order": ["E", "A", "V"],
            "mechanical_checks": [
                {"name": "semicolons", "pattern": ";", "threshold": 0, "unit": "total", "severity": "CRITICAL"},
            ],
        }
    )
    assert validate_description(valid) == []

    bad = _base_brief(voice_governance={"profile_ref": "x.md", "unexpected_subkey": True})
    errs = validate_description(bad)
    assert errs, "unknown subkey in voice_governance must fail schema validation"


def test_item2_and_11b_markdown_ingest_voice_governance_and_source_repositories(tmp_path: Path):
    md = tmp_path / "brief.md"
    md.write_text(
        "# Book Project\n\n"
        "## Project Goal\n"
        "Write an academic book manuscript with calibrated voice governance.\n\n"
        "## Authority Hierarchy\n"
        "1. **Primary Manuscript** (`manuscript/`) — authoritative\n"
        "2. **Bibliography** (`references/bibliography.bib`) — citations\n\n"
        "## Source Repositories (Read-Only)\n"
        "| Name | Path | Role | Notes |\n"
        "|---|---|---|---|\n"
        "| upstream-book | `../upstream-book` | reference | read-only mirror |\n"
        "| data-repo | `../data-repo` | datasets | verified figures |\n\n"
        "## Voice Governance\n"
        "- **Profile:** `references/voice-profile.md`\n"
        "- **Deviation Catalog:** `references/deviations.md`\n"
        "- **Priority Order:** E > A > V\n\n"
        "| Path | Features |\n"
        "|---|---|\n"
        "| `samples/essay1.md` | cadence, transitions |\n",
        encoding="utf-8",
    )
    desc = ingest.load(md, scan_project=False)
    assert len(desc["authority_sources"]) == 2
    assert desc["authority_sources"][0]["name"] == "Primary Manuscript"
    assert len(desc["source_repositories"]) == 2
    assert desc["source_repositories"][0]["name"] == "upstream-book"
    assert desc["source_repositories"][0]["path"] == "../upstream-book"
    vg = desc["voice_governance"]
    assert vg["profile_ref"] == "references/voice-profile.md"
    assert vg["deviation_catalog_ref"] == "references/deviations.md"
    assert vg["priority_order"] == ["E", "A", "V"]
    assert vg["calibration_sources"] == [{"path": "samples/essay1.md", "features": "cadence, transitions"}]


# ---------------------------------------------------------------------------
# Items 3, 4, 5: style-guardian calibration, deviation catalog & richer report
# ---------------------------------------------------------------------------

def test_items3_4_5_style_guardian_default_vs_project_catalog_and_report():
    # Default: no project catalog -> default A-series renders, no calibration/style_rules fences
    m_default = analyze.build_manifest(_base_brief(selected_archetypes=["style-guardian"]))
    sg_default = dict(render.render_all(m_default, templates_dir=TEMPLATES_DIR))["style-guardian.agent.md"]
    assert "`A-01`" in sg_default
    assert "`E > A > V`" in sg_default
    assert "Series counts: E=<n> | A=<n> | V=<n>" in sg_default
    assert "Severity tally: CRITICAL=<n>" in sg_default
    assert "Calibration source:" in sg_default
    assert "AGENTTEAMS:BEGIN calibration_sources" not in sg_default
    assert "AGENTTEAMS:BEGIN project_style_rules" not in sg_default

    # With project voice_governance + style_rules -> project catalog replaces default A-series
    m_proj = analyze.build_manifest(
        _base_brief(
            selected_archetypes=["style-guardian"],
            style_rules=["Avoid semicolons in prose.", "Prefer active verbs."],
            voice_governance={
                "profile_ref": "references/voice-profile.md",
                "calibration_sources": [{"path": "samples/ch01.md", "features": "cadence"}],
                "deviation_catalog_ref": "references/custom-catalog.md",
                "deviation_catalog": [
                    {"code": "V-01", "series": "V", "pattern": "Semicolon overuse", "severity": "CRITICAL", "anchor": "clause"},
                ],
            },
        )
    )
    sg_proj = dict(render.render_all(m_proj, templates_dir=TEMPLATES_DIR))["style-guardian.agent.md"]
    assert "AGENTTEAMS:BEGIN calibration_sources" in sg_proj
    assert "`samples/ch01.md`" in sg_proj
    assert "AGENTTEAMS:BEGIN project_style_rules" in sg_proj
    assert "- Avoid semicolons in prose." in sg_proj
    assert "`V-01`" in sg_proj
    assert "`A-01`" not in sg_proj


# ---------------------------------------------------------------------------
# Item 8: Selector honesty in manifest & dry-run JSON
# ---------------------------------------------------------------------------

def test_item8_selector_honesty_records_reason_and_warning():
    brief = _base_brief()  # "voice" and "chapter" trigger style-guardian with no style payload
    manifest = analyze.build_manifest(brief)
    assert "style-guardian" in manifest["selected_archetypes"]
    assert "style-guardian" in manifest["archetype_selection_reasons"]
    assert "keyword:" in manifest["archetype_selection_reasons"]["style-guardian"]
    assert "style-guardian selected without a style payload" in manifest.get("selection_warnings", [])

    brief_with_payload = _base_brief(style_reference="docs/style.md")
    m2 = analyze.build_manifest(brief_with_payload)
    assert "selection_warnings" not in m2


# ---------------------------------------------------------------------------
# Item 10: quality-auditor defect_taxonomy extension (byte-identical when unset)
# ---------------------------------------------------------------------------

def test_item10_quality_auditor_taxonomy_extension_and_byte_identical_default():
    m1 = analyze.build_manifest(_base_brief())
    qa1 = dict(render.render_all(m1, templates_dir=TEMPLATES_DIR))["quality-auditor.agent.md"]
    assert "Project Extension Taxonomy" not in qa1

    m2 = analyze.build_manifest(_base_brief(quality_auditor_taxonomy_ref="references/critic-taxonomy.md"))
    qa2 = dict(render.render_all(m2, templates_dir=TEMPLATES_DIR))["quality-auditor.agent.md"]
    assert "Project Extension Taxonomy" in qa2
    assert "`references/critic-taxonomy.md`" in qa2
    assert "@style-guardian" in qa2


# ---------------------------------------------------------------------------
# Item 6: agentteams.prose_metrics bounded-pattern CLI
# ---------------------------------------------------------------------------

def test_item6_prose_metrics_md_html_defaults_thresholds_and_redos(tmp_path: Path):
    md = tmp_path / "ch1.md"
    md.write_text(
        "It is important to note that prose — with an em-dash; and a semicolon — works.\n\n"
        "First, this is not just clear, but concise.\n"
        "```python\nx = 1; y = 2  # code semicolon ignored\n```\n",
        encoding="utf-8",
    )
    html = tmp_path / "ch2.html"
    html.write_text(
        "<html><head><style>body { color: red; }</style></head>"
        "<body><p>Plain prose; one semicolon.</p><p>Second paragraph — dash.</p></body></html>",
        encoding="utf-8",
    )

    # Default (no config) reports counts and exits 0
    report, rc = prose_metrics.run_metrics([str(tmp_path / "*.md"), str(tmp_path / "*.html")])
    assert rc == 0
    assert report["files_scanned"] == 2
    md_m = report["files"][md.as_posix()]["metrics"]
    assert md_m["semicolons"]["count"] == 1  # code-fence semicolon excluded
    assert md_m["filler_openings"]["count"] == 1
    assert md_m["negation_assertion"]["count"] == 1
    html_m = report["files"][html.as_posix()]["metrics"]
    assert html_m["semicolons"]["count"] == 1  # <style> semicolon excluded

    # Configured threshold violation exits 1
    cfg = tmp_path / "cfg.json"
    cfg.write_text(
        json.dumps({"checks": [{"name": "semicolons", "literal": ";", "unit": "total", "threshold": 0}]}),
        encoding="utf-8",
    )
    rep2, rc2 = prose_metrics.run_metrics([str(md)], config_path=cfg)
    assert rc2 == 1
    assert rep2["violations"] == 1

    # ReDoS nested quantifier rejected
    with pytest.raises(ValueError, match="nested-quantifier"):
        prose_metrics.validate_pattern(r"(a+)+$")
