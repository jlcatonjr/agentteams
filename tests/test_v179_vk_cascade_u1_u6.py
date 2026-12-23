"""Regression tests for VisualKnowledge Cascade Remediation (U1-U6) in v1.7.9."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from agentteams import analyze, ingest, render
from agentteams.agents_md_order import GOVERNANCE_FENCE_IDS, governance_overruns
from agentteams.analyze_tools import detect_reference_tools
from agentteams.budget import scan_instruction_budgets
from agentteams.cli import app as cli_app
from agentteams.cli.all_surfaces_switch import surface_version_drift_lines
from agentteams.doctor import run_doctor
from agentteams.frameworks import _agents_md_ownership as own
from agentteams.frameworks.registry import FRAMEWORKS
from agentteams.frameworks.structural_merge import post_merge_structural
from agentteams.rules_projection import (
    ANTIGRAVITY_BUDGET_BYTES,
    CODEX_BUDGET_BYTES,
    project,
    project_reference_sections,
)

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "agentteams" / "templates" / "copilot-instructions.template.md"


def _minimal_brief(tmp_path: Path, **extra: object) -> dict:
    return {
        "project_name": "CollectorManagement",
        "project_goal": "Backend collector management service for VisualKnowledge.",
        "deliverables": ["Python backend services"],
        "output_format": "Python 3.11",
        "primary_output_dir": "src/",
        "existing_project_path": str(tmp_path),
        **extra,
    }


# ---------------------------------------------------------------------------
# U1 — --framework agents-md safe adoption of existing fenced root AGENTS.md
# ---------------------------------------------------------------------------


def test_u1_agents_md_adopts_fenced_template_file_and_carries_co_owner_fences(tmp_path: Path) -> None:
    target = tmp_path / "AGENTS.md"
    existing = (
        "# CollectorManagement\n\n"
        "<!-- AGENTTEAMS:BEGIN constitutional_core v=5 -->\nOld core\n<!-- AGENTTEAMS:END constitutional_core -->\n\n"
        "## Custom User Notes\n\nKeep me verbatim.\n\n"
        "<!-- AGENTTEAMS:BEGIN grok_runtime v=1 -->\nGrok note\n<!-- AGENTTEAMS:END grok_runtime -->\n"
    )
    target.write_text(existing, encoding="utf-8")
    rendered = (
        f"{own.NEUTRAL_AGENTS_MD_MARKER}Neutral.\n-->\n\n"
        "<!-- AGENTTEAMS:BEGIN constitutional_core v=5 -->\nNew core\n<!-- AGENTTEAMS:END constitutional_core -->\n"
    )

    decided, notice = own.agents_md_decision(target, rendered, repo_root=tmp_path)
    assert decided is not None
    assert notice is not None and "adopted it" in notice
    assert "grok_runtime" in decided
    assert "New core" in decided


def test_u1_agents_md_still_refuses_hand_written_and_pointer_only_files(tmp_path: Path) -> None:
    target = tmp_path / "AGENTS.md"
    target.write_text("# Hand-written\n\nDo not touch.\n", encoding="utf-8")
    decided, notice = own.agents_md_decision(target, "RENDER\n", repo_root=tmp_path)
    assert decided is None
    assert notice is not None and "hand-written or fenced by another render" in notice

    # Pointer file with only a framework-owned fence is also left untouched.
    target.write_text(
        "# Pointer\n\n<!-- AGENTTEAMS:BEGIN goose_bridge_entry v=2 -->\nGoose.\n<!-- AGENTTEAMS:END goose_bridge_entry -->\n",
        encoding="utf-8",
    )
    decided2, notice2 = own.agents_md_decision(target, "RENDER\n", repo_root=tmp_path)
    assert decided2 is None
    assert notice2 is not None and "hand-written or fenced by another render" in notice2


# ---------------------------------------------------------------------------
# U2 — Reference-mode projection of extensions, layout, and local fences
# ---------------------------------------------------------------------------


def test_u2_reference_mode_projects_extensions_layout_and_local_fences_under_32k(tmp_path: Path) -> None:
    big_ext = "\n".join(f"- **Rule E{i}:** " + ("detailed extension guidance " * 25) for i in range(25)) + "\n"
    big_layout = "\n".join(f"- `services/mod_{i}/`: " + ("service ownership details " * 20) for i in range(22)) + "\n"
    big_cm = (
        "## Collector Management Invariants\n\n"
        + "\n".join(f"- **CM-{i}:** " + ("collector invariant requirement " * 22) for i in range(22))
        + "\n"
    )
    big_rules = "\n".join(f"- **Op-{i}:** " + ("operator standing ruling " * 15) for i in range(25)) + "\n"

    source_body = (
        "# CollectorManagement\n\n"
        "<!-- AGENTTEAMS:BEGIN constitutional_core v=5 -->\nCore.\n<!-- AGENTTEAMS:END constitutional_core -->\n\n"
        "## Project Constitutional Rules (extensions)\n\n"
        + big_ext
        + "\n## Project Layout\n\n"
        + big_layout
        + "\n<!-- AGENTTEAMS:BEGIN cm_invariants v=1 -->\n"
        + big_cm
        + "<!-- AGENTTEAMS:END cm_invariants -->\n\n"
        "## Project-Specific Rules\n\n"
        + big_rules
    )
    claude_dir = tmp_path / ".claude"
    claude_dir.mkdir(parents=True)
    (claude_dir / "CLAUDE.md").write_text(source_body, encoding="utf-8")

    # AGENTS.md starts with duplicated heavy user/project-local sections (> 32 KiB)
    agents_md_initial = (
        f"{own.NEUTRAL_AGENTS_MD_MARKER}Neutral. -->\n\n"
        "<!-- AGENTTEAMS:BEGIN constitutional_core v=5 -->\nCore.\n<!-- AGENTTEAMS:END constitutional_core -->\n\n"
        "## Project Constitutional Rules (extensions)\n\n"
        + big_ext
        + "\n## Project Layout\n\n"
        + big_layout
        + "\n<!-- AGENTTEAMS:BEGIN cm_invariants v=1 -->\n"
        + big_cm
        + "<!-- AGENTTEAMS:END cm_invariants -->\n\n"
        "## Project-Specific Rules\n\n"
    )
    assert len(agents_md_initial.encode("utf-8")) > CODEX_BUDGET_BYTES
    (tmp_path / "AGENTS.md").write_text(agents_md_initial, encoding="utf-8")

    report = project(tmp_path, configured=".claude/CLAUDE.md", write=True)
    assert report.source == ".claude/CLAUDE.md"
    final_agents = (tmp_path / "AGENTS.md").read_text(encoding="utf-8")
    assert len(final_agents.encode("utf-8")) <= CODEX_BUDGET_BYTES
    assert "PROJECTED-RULES:BEGIN" in final_agents and "mode=reference" in final_agents
    assert "PROJECTED-SECTION:BEGIN section=project_constitutional_rules_extensions" in final_agents
    assert "PROJECTED-SECTION:BEGIN section=project_layout" in final_agents
    assert "PROJECTED-SECTION:BEGIN section=cm_invariants" in final_agents
    # Authoritative source retains full text verbatim
    assert (claude_dir / "CLAUDE.md").read_text(encoding="utf-8") == source_body
    # Idempotent on second pass
    report2 = project(tmp_path, configured=".claude/CLAUDE.md", write=True)
    assert not report2.drift

    # Direct helper is a no-op when already under budget with no existing markers
    small = "# Small\n\n## Project Layout\n\n- `src/`\n"
    unchanged, names = project_reference_sections(small, source=".claude/CLAUDE.md", source_text=small)
    assert unchanged == small and names == []


# ---------------------------------------------------------------------------
# U3 — Antigravity 24 KB governance budget & automatic safe reorder on merge
# ---------------------------------------------------------------------------


def test_u3_post_merge_structural_reorders_out_of_order_governance_within_24k() -> None:
    filler = "<!-- AGENTTEAMS:BEGIN project_overview v=1 -->\n" + ("Overview line.\n" * 1650) + "<!-- AGENTTEAMS:END project_overview -->\n"
    gov = (
        "<!-- AGENTTEAMS:BEGIN constitutional_core v=5 -->\n## Core\nC-1\n<!-- AGENTTEAMS:END constitutional_core -->\n\n"
        "<!-- AGENTTEAMS:BEGIN github_management_rule v=1 -->\n## GitHub\nRule\n<!-- AGENTTEAMS:END github_management_rule -->\n"
    )
    out_of_order = f"{own.NEUTRAL_AGENTS_MD_MARKER}Neutral. -->\n\n# Team\n\n{filler}\n{gov}"
    assert governance_overruns(out_of_order), "precondition: governance must overrun 24,000 B before merge"

    reordered, notices = post_merge_structural("../AGENTS.md", out_of_order, out_of_order)
    assert governance_overruns(reordered) == []
    assert any("moved governance sections to the top" in n for n in notices)
    assert reordered.index("AGENTTEAMS:BEGIN constitutional_core") < reordered.index("AGENTTEAMS:BEGIN project_overview")


# ---------------------------------------------------------------------------
# U4 — Gate emitted ref-*.md tool references on brief config & manifests
# ---------------------------------------------------------------------------


def test_u4_reference_tools_gating_excludes_frontend_refs_and_manifests(tmp_path: Path) -> None:
    # Sub-package frontend manifest that should be ignored when exclude_manifests or declared_only is set
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "package.json").write_text(
        json.dumps({"dependencies": {"vue": "^3.4.0", "primevue": "^4.0.0", "axios": "^1.7.0"}}),
        encoding="utf-8",
    )
    (tmp_path / "requirements.txt").write_text("sqlalchemy==2.0.0\n", encoding="utf-8")

    # 1) exclude_manifests skips package.json completely
    brief_path = tmp_path / "brief.json"
    brief_path.write_text(
        json.dumps(_minimal_brief(tmp_path, reference_tools={"exclude_manifests": ["package.json"]})),
        encoding="utf-8",
    )
    loaded = ingest.load(brief_path, scan_project=True)
    tool_names = {t["name"].lower() for t in loaded["tools"]}
    assert "sqlalchemy" in tool_names
    assert not (tool_names & {"vue", "primevue", "axios"})

    # 2) declared_only keeps declared tools and skips undeclared manifest reference libs
    brief_decl = tmp_path / "brief_decl.json"
    brief_decl.write_text(
        json.dumps(_minimal_brief(
            tmp_path,
            tools=[{"name": "FastAPI", "category": "framework"}],
            reference_tools={"declared_only": True},
        )),
        encoding="utf-8",
    )
    loaded_decl = ingest.load(brief_decl, scan_project=True)
    refs_decl = detect_reference_tools(loaded_decl["tools"], policy=loaded_decl.get("reference_tools"))
    assert [r["tool_name"] for r in refs_decl] == ["FastAPI"]

    # 3) exclude / include_only filters in detect_reference_tools
    tools = [
        {"name": "Vue", "category": "framework"},
        {"name": "PrimeVue", "category": "library"},
        {"name": "axios", "category": "library"},
        {"name": "SQLAlchemy", "category": "library"},
    ]
    filtered = detect_reference_tools(tools, policy={"exclude": ["vue", "*primevue*", "axios"]})
    assert [r["tool_name"] for r in filtered] == ["SQLAlchemy"]

    allowlisted = detect_reference_tools(tools, policy={"include_only": ["sqlalchemy"]})
    assert [r["tool_name"] for r in allowlisted] == ["SQLAlchemy"]


# ---------------------------------------------------------------------------
# U5 — auto_merge_on_green_ci: false across all rendered surfaces
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("framework", ["copilot-vscode", "claude", "codex", "goose", "grok", "antigravity", "agents-md"])
def test_u5_auto_merge_opt_out_suppresses_text_on_all_surfaces(tmp_path: Path, framework: str) -> None:
    desc = _minimal_brief(tmp_path, auto_merge_on_green_ci=False)
    manifest = analyze.build_manifest(desc, framework=framework)
    raw = render.resolve_placeholders(TEMPLATE.read_text(encoding="utf-8"), manifest["auto_resolved_placeholders"])
    rendered = FRAMEWORKS[framework]().render_instructions_file(raw, manifest)
    assert "Auto-merge on green CI" not in rendered
    assert "auto_merge_on_green_ci" not in rendered
    assert "GitHub management through the `gh` and `git` CLIs" in rendered


# ---------------------------------------------------------------------------
# U6 — Atomic --all-surfaces update, --doctor FAIL on drift, and parity
# ---------------------------------------------------------------------------


def test_u6_all_surfaces_update_eliminates_drift_and_achieves_parity(tmp_path: Path) -> None:
    brief = tmp_path / "brief.json"
    brief.write_text(
        json.dumps(_minimal_brief(
            tmp_path,
            auto_merge_on_green_ci=False,
            reference_tools={"declared_only": True},
        )),
        encoding="utf-8",
    )

    # Seed two surfaces with drifted versions
    for rel, fw, ver in (
        (".github/agents", "copilot-vscode", "1.7.1.dev0"),
        (".claude/agents", "claude", "1.4.4"),
        (".agents", "agents-md", "1.4.4"),
    ):
        ref_dir = tmp_path / rel / "references"
        ref_dir.mkdir(parents=True, exist_ok=True)
        (ref_dir / "build-log.json").write_text(
            json.dumps({"framework": fw, "agentteams_version": ver}),
            encoding="utf-8",
        )

    # Pre-update: --doctor MUST fail on surface version drift
    lines, fails = surface_version_drift_lines(tmp_path)
    assert fails == 1
    assert any("FAIL Surface version drift" in line for line in lines)
    assert run_doctor(str(tmp_path)) == 1

    # Run --all-surfaces --update --merge
    rc = cli_app.main([
        "--description", str(brief),
        "--project", str(tmp_path),
        "--all-surfaces",
        "--update",
        "--merge",
        "--yes",
        "--no-coord",
    ])
    assert rc == 0

    # Post-update: zero drift, --doctor exits 0, Claude == Copilot byte-identical, AGENTS.md within budgets
    assert surface_version_drift_lines(tmp_path) == ([], 0)
    assert run_doctor(str(tmp_path)) == 0

    copilot_md = (tmp_path / ".github" / "copilot-instructions.md").read_text(encoding="utf-8")
    claude_md = (tmp_path / ".claude" / "CLAUDE.md").read_text(encoding="utf-8")
    assert claude_md == copilot_md
    assert "Auto-merge on green CI" not in copilot_md

    agents_md = (tmp_path / "AGENTS.md").read_text(encoding="utf-8")
    assert len(agents_md.encode("utf-8")) <= CODEX_BUDGET_BYTES
    assert governance_overruns(agents_md) == []
    budget_report = scan_instruction_budgets(tmp_path)
    assert not budget_report.has_failures
    for sid in GOVERNANCE_FENCE_IDS:
        assert f"AGENTTEAMS:END {sid}" in agents_md
