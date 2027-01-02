"""Tests for Surface (B): ``--doctor`` control-plane SoT checks (POS-4..6, NEG-6) and surface separation."""

from __future__ import annotations

import json
from pathlib import Path

from agentteams import _doctor_sot, doctor, hygiene
from agentteams.liaison_logs import AGENTTEAMS_REMEDIATION_HEADERS


def test_pos4_dual_descriptor_divergence_flagged(tmp_path: Path) -> None:
    (tmp_path / "brief.json").write_text(
        json.dumps({
            "project_name": "Demo",
            "selected_archetypes": ["security", "code-hygiene"],
            "write_policy": "default",
        }),
        encoding="utf-8",
    )
    agents_dir = tmp_path / ".github" / "agents"
    agents_dir.mkdir(parents=True)
    (agents_dir / "_build-description.json").write_text(
        json.dumps({
            "project_name": "Demo",
            "selected_archetypes": ["security"],
            "write_policy": "orchestrator-only",
        }),
        encoding="utf-8",
    )

    lines = _doctor_sot.check_dual_descriptors(tmp_path)
    assert len(lines) == 1
    assert "selected_archetypes" in lines[0]
    assert "write_policy" in lines[0]
    assert "brief.json" in lines[0]
    assert ".github/agents/_build-description.json" in lines[0]


def test_pos5_legacy_six_column_remediation_csv_flagged(tmp_path: Path) -> None:
    refs = tmp_path / "references"
    refs.mkdir()
    legacy_header = "date,source_repo,category,summary,proposed_touch_points,status\n"
    (refs / "agentteams-remediation-log.csv").write_text(legacy_header, encoding="utf-8")

    lines = _doctor_sot.check_remediation_log_headers(tmp_path)
    assert len(lines) == 1
    assert "references/agentteams-remediation-log.csv" in lines[0]
    assert "6 column(s)" in lines[0]
    assert "8 canonical columns" in lines[0]


def test_pos6_fenced_vs_unfenced_plan_path_contradiction_flagged(tmp_path: Path) -> None:
    (tmp_path / "AGENTS.md").write_text(
        "# Instructions\n\n"
        "<!-- AGENTTEAMS:BEGIN session_work_rule v=1 -->\n"
        "Save plans in `plans/YYYY-Www/<slug>.plan.md`.\n"
        "<!-- AGENTTEAMS:END session_work_rule -->\n",
        encoding="utf-8",
    )
    claude_dir = tmp_path / ".claude"
    claude_dir.mkdir()
    (claude_dir / "CLAUDE.md").write_text(
        "# Claude Rules\n\n"
        "9. Every request must save a plan to `tmp/by-week/YYYY-Www/<plan-slug>.plan.md`.\n",
        encoding="utf-8",
    )

    lines = _doctor_sot.check_plan_path_contradictions(tmp_path)
    assert len(lines) == 1
    assert ".claude/CLAUDE.md:3" in lines[0]
    assert "(unfenced)" in lines[0]
    assert "tmp/by-week/YYYY-Www/" in lines[0]
    assert "plans/YYYY-Www/" in lines[0]


def test_neg6_compliant_workspace_passes(tmp_path: Path, capsys) -> None:
    # Single canonical descriptor
    (tmp_path / "brief.json").write_text(
        json.dumps({"project_name": "Demo", "selected_archetypes": ["security"]}),
        encoding="utf-8",
    )
    # Canonical 8-column remediation log CSV
    refs = tmp_path / "references"
    refs.mkdir()
    (refs / "agentteams-remediation-log.csv").write_text(
        ",".join(AGENTTEAMS_REMEDIATION_HEADERS) + "\n",
        encoding="utf-8",
    )
    # Canonical plans/ write directive + legacy tmp/by-week/ read-fallback wording
    (tmp_path / "AGENTS.md").write_text(
        "<!-- AGENTTEAMS:BEGIN session_work_rule v=1 -->\n"
        "Save plans in `plans/YYYY-Www/`. Where another rule still names `tmp/by-week/YYYY-Www/`, "
        "use `plans/YYYY-Www/` instead.\n"
        "<!-- AGENTTEAMS:END session_work_rule -->\n",
        encoding="utf-8",
    )
    claude_dir = tmp_path / ".claude"
    claude_dir.mkdir()
    (claude_dir / "CLAUDE.md").write_text(
        "# Rules\n\n"
        "Save plans to `plans/YYYY-Www/<slug>.plan.md`; read earlier plans from `tmp/by-week/` when absent.\n",
        encoding="utf-8",
    )

    lines, fails = _doctor_sot.sot_control_plane_lines(tmp_path)
    assert lines == []
    assert fails == 0

    rc = doctor.run_doctor(str(tmp_path))
    assert rc == 0
    out = capsys.readouterr().out
    assert "Control-plane SoT drift" not in out


def test_strict_surface_separation(tmp_path: Path, capsys) -> None:
    # Plant deliverable AST defects (POS-2 & POS-3) AND control-plane defects (POS-4 & POS-5)
    (tmp_path / "bad_table.py").write_text(
        'T = r"""\\begin{tabular}{ll}\nA & 1 \\\\\nB & 2 \\\\\n\\end{tabular}"""\n',
        encoding="utf-8",
    )
    (tmp_path / "brief.json").write_text('{"write_policy": "default"}', encoding="utf-8")
    agents_dir = tmp_path / ".github" / "agents"
    agents_dir.mkdir(parents=True)
    (agents_dir / "_build-description.json").write_text('{"write_policy": "orchestrator-only"}', encoding="utf-8")

    # --doctor must ONLY report control-plane findings, never bad_table.py
    doctor.run_doctor(str(tmp_path))
    doc_out = capsys.readouterr().out
    assert "Control-plane SoT drift" in doc_out
    assert "bad_table.py" not in doc_out
    assert "static-tabular-literal" not in doc_out

    # --check-hygiene must ONLY report deliverable AST findings, never dual descriptors
    hyg = hygiene.scan_hygiene(tmp_path)
    assert any(f.file == "bad_table.py" and f.detector == "static-tabular-literal" for f in hyg.findings)
    assert not any("brief.json" in f.message or "_build-description.json" in f.message for f in hyg.findings)
