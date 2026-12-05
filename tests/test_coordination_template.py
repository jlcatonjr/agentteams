"""Tests for the standard cross-agent & cross-repository coordination templates."""

from __future__ import annotations

from pathlib import Path

import pytest

from agentteams import analyze, ingest, placeholder_scan, scan
from agentteams.cli.render_pipeline import _build_final_rendered
from agentteams.frameworks.registry import FRAMEWORKS


@pytest.mark.parametrize("framework", sorted(FRAMEWORKS))
def test_coordination_templates_emit_cleanly_across_all_frameworks(framework: str):
    desc = {
        "project_name": "CoordTest",
        "project_goal": "Verify standard cross-agent coordination templates across all frameworks.",
        "selected_archetypes": ["technical-validator"],
    }
    assert ingest.validate(desc) == []
    manifest = analyze.build_manifest(desc, framework=framework)
    files = dict(_build_final_rendered(manifest, FRAMEWORKS[framework](), "CoordTest"))

    coord_path = "references/cross-agent-coordination.reference.md"
    handoff_path = "references/handoff-request.template.md"
    assert coord_path in files
    assert handoff_path in files

    coord_text = files[coord_path]
    handoff_text = files[handoff_path]
    assert "{MANUAL:" not in coord_text
    assert "{MANUAL:" not in handoff_text
    assert "references/cross-orchestrator-requests" in coord_text
    assert "~/.agentteams/bus" in coord_text
    assert "agentteams.coord" in coord_text
    assert ".events.jsonl" in coord_text
    assert "active/" in coord_text
    assert "archive/" in coord_text
    assert "bilateral" in coord_text
    assert "15s" in coord_text
    assert "| `20` |" in coord_text
    assert "resolved-pending-merge" in coord_text
    assert "C-4 Notice" in handoff_text
    assert "events_file:" in handoff_text

    # No unresolved {MANUAL:*} tokens scanned from either coordination file
    scanned_paths = {item["agent_file"] for item in placeholder_scan.scan_manual_tokens(files.items())}
    assert coord_path not in scanned_paths
    assert handoff_path not in scanned_paths

    # Rendered orchestrator references the new coordination doc
    orch_key = next(
        p for p in files
        if Path(p).name.startswith("orchestrator") and "references/" not in p
    )
    assert "cross-agent-coordination.reference.md" in files[orch_key]


def test_coordination_protocol_custom_overrides_render_and_validate():
    desc = {
        "project_name": "CustomCoord",
        "project_goal": "Test custom coordination_protocol overrides.",
        "selected_archetypes": ["technical-validator"],
        "coordination_protocol": {
            "coordination_dir": "coord/queue",
            "bus_dir": "~/custom-bus",
            "queue_mode": "maildir",
            "event_log_format": "markdown",
            "poll_interval_seconds": 30,
            "max_poll_iterations": 12,
            "archive_on_terminal": False,
        },
    }
    assert ingest.validate(desc) == []
    manifest = analyze.build_manifest(desc, framework="antigravity")
    files = dict(_build_final_rendered(manifest, FRAMEWORKS["antigravity"](), "CustomCoord"))
    coord_text = files["references/cross-agent-coordination.reference.md"]
    assert "coord/queue" in coord_text
    assert "~/custom-bus" in coord_text
    assert "`maildir`" in coord_text
    assert "`markdown`" in coord_text
    assert "`30s`" in coord_text
    assert "| `12` |" in coord_text


def test_coordination_templates_pass_security_scan(tmp_path: Path):
    desc = {
        "project_name": "ScanCoord",
        "project_goal": "Verify security scan passes on coordination templates.",
        "selected_archetypes": ["technical-validator"],
    }
    manifest = analyze.build_manifest(desc, framework="antigravity")
    files = dict(_build_final_rendered(manifest, FRAMEWORKS["antigravity"](), "ScanCoord"))
    for rel in ("references/cross-agent-coordination.reference.md", "references/handoff-request.template.md"):
        target = tmp_path / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(files[rel], encoding="utf-8")

    report = scan.scan_directory(tmp_path)
    assert report.high_count == 0, f"Unexpected HIGH security findings: {[f.describe() for f in report.findings]}"


def test_claude_coord_inbox_hook_example_emitted_inert(tmp_path: Path):
    import json

    adapter = FRAMEWORKS["claude"]()
    extras = dict(adapter.extra_output_files({"team_id": "demo-claude", "agent_slug_list": ["orchestrator"]}))
    assert "../settings.coord-inbox.example.json" in extras
    assert "../settings.json" not in extras
    payload = json.loads(extras["../settings.coord-inbox.example.json"])
    assert "SessionStart" in payload["hooks"]
    assert "UserPromptSubmit" in payload["hooks"]
    assert "hook-check --team demo-claude" in payload["hooks"]["SessionStart"][0]["hooks"][0]["command"]

    target = tmp_path / ".claude" / "settings.coord-inbox.example.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(extras["../settings.coord-inbox.example.json"], encoding="utf-8")
    assert scan.scan_directory(tmp_path).high_count == 0


@pytest.mark.parametrize("fw", ["copilot-vscode", "copilot-cli"])
def test_copilot_coord_inbox_hook_kit_emitted_inert(tmp_path: Path, fw: str):
    import json

    adapter = FRAMEWORKS[fw]()
    extras = dict(adapter.extra_output_files({"team_id": "demo-copilot"}))
    rel = "references/coord-hooks/copilot-hooks.example.json"
    assert rel in extras
    payload = json.loads(extras[rel])
    assert payload["version"] == 1
    assert "hook-check --team demo-copilot" in payload["hooks"]["sessionStart"][0]["bash"]

    target = tmp_path / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(extras[rel], encoding="utf-8")
    assert scan.scan_directory(tmp_path).high_count == 0


def test_codex_coord_inbox_hook_kit_emitted_inert(tmp_path: Path):
    import json

    adapter = FRAMEWORKS["codex"]()
    extras = dict(adapter.extra_output_files({"team_id": "demo-codex"}))
    rel = "references/coord-hooks/codex-hooks.example.json"
    assert rel in extras
    payload = json.loads(extras[rel])
    assert "hook-check --team demo-codex" in payload["hooks"]["Stop"][0]["hooks"][0]["command"]

    target = tmp_path / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(extras[rel], encoding="utf-8")
    assert scan.scan_directory(tmp_path).high_count == 0
