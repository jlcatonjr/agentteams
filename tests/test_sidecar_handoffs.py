"""A.4 regression tests: runtime-handoffs.json sidecar read-back.

Report section 4.3: the ``references/runtime-handoffs.json`` sidecar (written
by ``import_from_cai`` for manifest-delivery frameworks) was never read back
by ``export_to_cai``, so handoffs vanished on every native→canonical round trip
of a manifest-delivery framework.

These tests verify the sidecar is read back and handoffs survive the round trip.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from agentteams.canonical import load_canonical, materialize_canonical
from agentteams.interop import export_to_cai, import_from_cai

# codex left this set on 2026-09-29: its handoffs travel natively inside each custom
# agent's developer_instructions (tests/test_codex_custom_agents.py covers the round trip).
# claude, copilot-cli and antigravity left it on 2026-12-16 (delivery mode "none"); see test_retire_runtime_handoffs.py.
_MANIFEST_FRAMEWORKS = ("agents-md", "grok")


def _seed_cai_with_handoffs() -> dict:
    """Seed CAI with handoffs that will go through the sidecar path."""
    return {
        "schema_version": "2.0",
        "created_at": "2026-08-12T00:00:00+00:00",
        "source_framework": "claude",
        "source_dir": "seed",
        "instructions_binding": {
            "source_name": "CLAUDE.md",
            "content": "# Project Instructions\n\nSIDEFAR_SEED\n",
        },
        "agents": [
            {
                "slug": "orchestrator",
                "name": "Orchestrator",
                "description": "Routes work to worker.",
                "body_markdown": "# Orchestrator\n\nSIDECAR_ORCH_TOKEN\n",
                "capabilities": {"tool_scopes": ["read", "edit", "agent"]},
                "handoffs": [{
                    "to": "worker", "label": "Delegate to worker",
                    "prompt": "Do the work.", "send": False,
                }],
                "invariant_core_markdown": None,
                "raw_front_matter": {},
                "source_path": "orchestrator.md",
            },
            {
                "slug": "worker",
                "name": "Worker",
                "description": "Does the work.",
                "body_markdown": "# Worker\n\nSIDECAR_WORKER_TOKEN\n",
                "capabilities": {"tool_scopes": ["read"]},
                "handoffs": [],
                "invariant_core_markdown": None,
                "raw_front_matter": {},
                "source_path": "worker.md",
            },
        ],
        "skills": [],
        "mcp_servers": [],
        "references": [],
        "framework_extensions": {},
    }


@pytest.mark.parametrize("framework", _MANIFEST_FRAMEWORKS)
def test_sidecar_handoffs_survive_round_trip(tmp_path: Path, framework: str):
    """For manifest-delivery frameworks, handoffs written to the sidecar on
    import must be read back on a subsequent export."""
    seed = _seed_cai_with_handoffs()

    # Materialize to canonical
    canon_dir = tmp_path / "canon"
    materialize_canonical(seed, canon_dir)
    loaded = load_canonical(canon_dir)

    # Import to native (writes the sidecar)
    _AGENTS_REL = {
        "agents-md": Path(".agents"),
        "grok": Path(".grok/agents"),
    }
    native_dir = tmp_path / "native" / _AGENTS_REL[framework]
    result = import_from_cai(loaded, framework, native_dir, overwrite=True)
    assert result.errors == [], f"{framework}: import errors: {result.errors}"

    # Verify the sidecar was written
    sidecar = native_dir.parent / "references" / "runtime-handoffs.json"
    assert sidecar.is_file(), f"{framework}: sidecar not written at {sidecar}"
    sidecar_data = json.loads(sidecar.read_text())
    assert len(sidecar_data["agents"]) > 0, f"{framework}: sidecar has no agents"

    # Export back from the native dir
    final_cai = export_to_cai(native_dir, framework)
    orch = [a for a in final_cai["agents"] if a["slug"] == "orchestrator"]
    assert orch, f"{framework}: orchestrator not found in exported CAI"
    orch = orch[0]
    assert orch["handoffs"], (
        f"{framework}: orchestrator handoffs empty after round trip — "
        f"sidecar was not read back"
    )
    # Verify the handoff target
    targets = [h["to"] for h in orch["handoffs"]]
    assert "worker" in targets, (
        f"{framework}: handoff to 'worker' missing after round trip: {orch['handoffs']}"
    )


@pytest.mark.parametrize("framework", ("claude", "grok", "antigravity", "agents-md", "copilot-cli"))
def test_runtime_handoffs_filters_absent_roster_targets(framework: str):
    """Manifest-delivery runtime-handoffs.json drops conditional targets not in the active roster."""
    from agentteams import analyze
    from agentteams.cli.render_pipeline import _build_final_rendered
    from agentteams.frameworks.registry import FRAMEWORKS

    description = {
        "project_name": "RosterFilterDemo",
        "project_goal": "Verify runtime-handoffs.json excludes absent conditional teammates.",
        "project_type": "software-development",
        "primary_output_dir": "src/",
        "components": [{"name": "core", "slug": "core", "description": "Core module"}],
    }
    manifest = analyze.build_manifest(description, framework=framework)
    assert "style-guardian" not in manifest["agent_slug_list"]

    adapter = FRAMEWORKS[framework]()
    rendered = dict(_build_final_rendered(manifest, adapter, manifest["project_name"]))
    assert "references/runtime-handoffs.json" in rendered
    sidecar = json.loads(rendered["references/runtime-handoffs.json"])
    all_targets = {
        h["agent"]
        for entry in sidecar["agents"]
        for h in entry["handoffs"]
    }
    assert "style-guardian" not in all_targets, (
        f"{framework}: style-guardian leaked into runtime-handoffs.json: {sorted(all_targets)}"
    )
    assert all_targets, f"{framework}: expected at least one in-roster handoff target"


def test_runtime_handoffs_preserves_existing_agent_slugs_until_pruned():
    """Rule D1: a teammate still on disk (existing_agent_slugs) stays in runtime-handoffs.json."""
    from agentteams import analyze
    from agentteams.cli.render_pipeline import _build_final_rendered
    from agentteams.frameworks.registry import FRAMEWORKS

    description = {
        "project_name": "RosterFilterDiskDemo",
        "project_goal": "Verify existing_agent_slugs preserves deployed teammates until pruned.",
        "project_type": "software-development",
        "primary_output_dir": "src/",
        "components": [{"name": "core", "slug": "core", "description": "Core module"}],
    }
    manifest = analyze.build_manifest(description, framework="claude")
    assert "style-guardian" not in manifest["agent_slug_list"]
    manifest["existing_agent_slugs"] = ["style-guardian"]

    adapter = FRAMEWORKS["claude"]()
    rendered = dict(_build_final_rendered(manifest, adapter, manifest["project_name"]))
    sidecar = json.loads(rendered["references/runtime-handoffs.json"])
    all_targets = {
        h["agent"]
        for entry in sidecar["agents"]
        for h in entry["handoffs"]
    }
    assert "style-guardian" in all_targets
