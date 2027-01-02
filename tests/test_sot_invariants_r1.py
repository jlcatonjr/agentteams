"""Contract tests for R1: Declarative Source-of-Truth & Stateless Projection governance rules."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from agentteams import analyze, emit, render
from agentteams.frameworks.antigravity import AntigravityAdapter
from agentteams.frameworks.registry import FRAMEWORKS

ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = ROOT / "agentteams" / "templates"


def _read_template(rel: str) -> str:
    return (TEMPLATES / rel).read_text(encoding="utf-8")


def test_ch29_and_ch32_declarative_sot_contracts() -> None:
    text = _read_template("domain/code-hygiene-rules-reference.template.md")
    assert "### CH-30 — No Exemption Without Provenance" in text
    assert "### CH-31 — When to Convert an `if`/`elif` Chain to a Dispatch Table" in text

    ch29_block = text.split("### CH-29 —", 1)[1].split("### CH-30 —", 1)[0]
    assert "stateless transformation mechanism" in ch29_block
    assert "[[CH-32]]" in ch29_block
    assert "outputs_k = f(declarative_source, structured_inputs)" in ch29_block

    ch32_block = text.split("### CH-32 — Declarative Source of Truth & Stateless Projection", 1)[1]
    assert "**Severity:** High" in ch32_block
    assert "outputs_k = f(declarative_source, structured_inputs)" in ch32_block
    assert "Topology A — Unidirectional Stateless Projection" in ch32_block
    assert "Topology B — Provenance-Fenced Idempotent Splices" in ch32_block
    assert "Topology C — Verified Bidirectional AST/IR Codecs" in ch32_block
    for invariant in (
        "Typed Document AST / IR",
        "Zero Hardcoded Assets in Prose Codecs",
        "Single-Source or Parity-Gated External Assets",
        "Symmetric Mechanically Verified Round-Trip Closure",
    ):
        assert invariant in ch32_block
    assert "Sibling Declarative Data-Store Parity" in ch32_block
    assert "[[CH-05]]" in ch32_block and "[[CH-29]]" in ch32_block and "BH-12" in ch32_block


def test_primary_producer_and_format_converter_forbid_code_as_content() -> None:
    producer = _read_template("domain/primary-producer.template.md")
    step3 = " ".join(producer.split("3. Apply CH-29", 1)[1].split("\n4. ", 1)[0].split())
    assert "stateless transformations" in step3
    assert "never embed authored prose, scholarly claims, bibliography entries, or empirical tables" in step3
    assert "CH-32" in step3

    converter = " ".join(_read_template("domain/format-converter.template.md").split())
    assert "Declarative Input & Statelessness Rule" in converter
    assert "CH-32" in converter and "BH-12" in converter
    assert "forbidden from embedding hardcoded empirical tables" in converter


def test_workflow0_intent_to_topology_gate_and_pre_exec_plan_paths() -> None:
    wf = _read_template("universal/orchestrator-workflows.reference.template.md")
    assert "Intent-to-Topology Gate" in wf
    assert "(SoT, Topology A | B | C, Derived Outputs, Parity Gate)" in wf
    assert "BH-12" in wf

    pre_exec = wf.split("### Pre-Execution Requirement: Plan Documentation", 1)[1].split(
        "### Workflow 0A:", 1
    )[0]
    assert "create `{PLAN_DIR}/YYYY-Www/`" in pre_exec
    assert "Write `{PLAN_DIR}/YYYY-Www/<plan-slug>.plan.md`" in pre_exec
    assert "Write `{PLAN_DIR}/YYYY-Www/<plan-slug>.steps.csv`" in pre_exec
    assert "create `tmp/by-week/YYYY-Www/`" not in pre_exec
    assert "Write `tmp/by-week/YYYY-Www/" not in pre_exec
    assert "Legacy undated plans already present in `tmp/` remain readable" in pre_exec


@pytest.mark.parametrize("framework", ["claude", "copilot-vscode", "goose", "codex", "grok", "antigravity"])
def test_cross_surface_update_merge_renders_r1_rules_cleanly(tmp_path: Path, framework: str) -> None:
    from agentteams import ai_bad_habits
    from agentteams.cli.render_pipeline import _build_final_rendered

    brief = json.loads((ROOT / "examples" / "software-project" / "brief.json").read_text(encoding="utf-8"))
    manifest = analyze.build_manifest(brief, framework=framework)
    manifest["auto_resolved_placeholders"].update(ai_bad_habits.build_catalog_placeholders())
    rendered = _build_final_rendered(manifest, FRAMEWORKS[framework](), manifest["project_name"])

    team_dir = tmp_path / framework / ".agents" / "agents"
    team_dir.mkdir(parents=True)
    res1 = emit.emit_all(rendered, output_dir=team_dir, merge=True, yes=True)
    assert res1.errors == [], f"{framework} initial emit errors: {res1.errors}"

    res2 = emit.emit_all(rendered, output_dir=team_dir, merge=True, yes=True)
    assert res2.errors == [], f"{framework} --update --merge errors: {res2.errors}"

    ch_rules = (team_dir / "references" / "code-hygiene-rules.reference.md").read_text(encoding="utf-8")
    assert "### CH-32 — Declarative Source of Truth & Stateless Projection" in ch_rules
    assert "stateless transformation mechanism" in ch_rules

    bad_habits = (team_dir / "references" / "ai-bad-habits-watch.reference.md").read_text(encoding="utf-8")
    assert "BH-12" in bad_habits

    wf_ref = (team_dir / "references" / "orchestrator-workflows.reference.md").read_text(encoding="utf-8")
    assert "Intent-to-Topology Gate" in wf_ref
    assert re.search(r"Write `plans/YYYY-Www/<plan-slug>\.plan\.md`", wf_ref)

    if framework == "antigravity":
        bridge = (team_dir.parent / "rules" / "agentteams-orchestrator-bridge.md").read_text(encoding="utf-8")
        assert "`plans/YYYY-Www/<slug>.plan.md`" in bridge
        assert len(bridge.encode("utf-8")) < 24_000
