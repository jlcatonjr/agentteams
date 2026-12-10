"""Tests for Antigravity Fit Remediation items R2, R3, R4, and R6."""

from __future__ import annotations

from pathlib import Path

from agentteams.budget import scan_instruction_budgets
from agentteams.doctor import _agents_dir_hygiene, _instruction_budgets
from agentteams.frameworks.antigravity import AntigravityAdapter
from agentteams.interop_grant_check import DECLARED, _allowed, enforcement_class
from agentteams.rules_projection import ANTIGRAVITY_BUDGET_BYTES, CODEX_BUDGET_BYTES


def test_r3_antigravity_enforcement_class_and_read_class() -> None:
    assert enforcement_class("antigravity", {}) == DECLARED
    # Regression: search-without-read agent (e.g. agent-refactor, agent-updater, cleanup)
    # projects search -> read_file on antigravity without triggering a false widening refusal.
    allowed = _allowed(["edit", "search", "agent"], "antigravity")
    assert {"read", "search", "edit", "agent"} <= allowed


def test_r2_instruction_budgets(tmp_path: Path) -> None:
    assert ANTIGRAVITY_BUDGET_BYTES == 24_000
    assert CODEX_BUDGET_BYTES == 32 * 1024

    # Under 24,000 B -> clean
    (tmp_path / "AGENTS.md").write_bytes(b"a" * 1000)
    rep_ok = scan_instruction_budgets(tmp_path)
    assert rep_ok.scanned_files == 1
    assert rep_ok.findings == []

    # Between 24,000 B and 32,768 B -> warn
    (tmp_path / "AGENTS.md").write_bytes(b"a" * 25_000)
    rep_warn = scan_instruction_budgets(tmp_path)
    assert len(rep_warn.findings) == 1
    assert rep_warn.findings[0].severity == "warn"

    # Over 32,768 B -> fail
    (tmp_path / "AGENTS.md").write_bytes(b"a" * 35_000)
    rep_fail = scan_instruction_budgets(tmp_path)
    assert len(rep_fail.findings) == 1
    assert rep_fail.findings[0].severity == "fail"
    lines, fails = _instruction_budgets(tmp_path)
    assert fails == 1
    assert any("FAIL" in ln for ln in lines)


def test_r4_antigravity_extra_rules_emitted() -> None:
    adapter = AntigravityAdapter()
    files = dict(adapter.extra_output_files({"team_id": "demo", "project_name": "DemoProj"}))
    assert "../rules/agentteams-antigravity-runtime.md" in files
    assert "../rules/agentteams-orchestrator-bridge.md" in files

    runtime_md = files["../rules/agentteams-antigravity-runtime.md"]
    bridge_md = files["../rules/agentteams-orchestrator-bridge.md"]
    assert "trigger: always_on" in runtime_md
    assert "trigger: always_on" in bridge_md
    assert len(bridge_md.encode("utf-8")) < 4096
    assert "DemoProj" in bridge_md


def test_r6_doctor_agents_dir_hygiene(tmp_path: Path) -> None:
    agents = tmp_path / ".agents"
    (agents / ".agents").mkdir(parents=True)
    (agents / "orchestrator.md").write_text("# flat", encoding="utf-8")
    (agents / "agents").mkdir()
    (agents / "agents" / "orchestrator.md").write_text("# nested", encoding="utf-8")
    (agents / "skills" / "empty-skill").mkdir(parents=True)
    (agents / "skills" / "broken-link").symlink_to(tmp_path / "nonexistent")

    lines, fails = _agents_dir_hygiene(tmp_path)
    assert fails == 0
    joined = "\n".join(lines)
    assert "stale nested .agents/.agents/" in joined
    assert "dual agent trees" in joined
    assert "missing SKILL.md" in joined
    assert "broken symlink" in joined
