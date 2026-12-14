"""Regression tests for handoff 2026-W50-agentteams-v153-rerender-widening.

When a brief sets ``goose_tool_scoping: "grant"`` and ``write_policy: "orchestrator-only"``
scoped away from Goose via ``write_policy_frameworks: ["codex"]``, a native Goose render
(``--framework goose --update``) must not widen either:
  1. ``.goose/sandbox.sb`` (must retain ``/.agentteams`` and ``/.goose/recipes`` denies,
     matching ``--sync`` so a Goose session cannot tamper with the shared control plane), or
  2. ``.goose/recipes/team-builder.yaml`` (must honor ``goose_tool_scoping: "grant"`` with
     ``available_tools``, ``analyze: [__none__]``, and ``agentteams_readfs``).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from agentteams import analyze, multi_sync
from agentteams.frameworks._control_plane_protect import protect_control_plane
from agentteams.frameworks._goose_sandbox_emit import goose_sandbox_output_files
from agentteams.frameworks.goose import GooseAdapter
from agentteams.frameworks.goose_recipe_validate import _validate_recipe_yaml
from agentteams.frameworks.registry import FRAMEWORKS

REPO_ROOT = Path(__file__).resolve().parents[1]
GOOSE_BUILDER_TEMPLATE = REPO_ROOT / "agentteams" / "templates" / "builder" / "team-builder-goose.template.md"
MANIFEST_SCHEMA = REPO_ROOT / "agentteams" / "schemas" / "team-manifest.schema.json"

_SCOPED_BRIEF = {
    "project_name": "agenticstats",
    "project_goal": "Statistical analysis agents with Codex orchestrator-only write policy",
    "privilege_profile": "confined",
    "goose_tool_scoping": "grant",
    "write_policy": "orchestrator-only",
    "write_policy_frameworks": ["codex"],
    "components": [{"slug": "stats", "name": "Stats", "description": "Core stats"}],
}


def test_native_goose_sandbox_matches_sync_when_write_policy_scoped_to_codex(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "platform", "darwin")
    (tmp_path / ".agentteams").mkdir()
    (tmp_path / ".agentteams" / "brief.json").write_text(json.dumps(_SCOPED_BRIEF), encoding="utf-8")

    native_manifest = analyze.build_manifest(dict(_SCOPED_BRIEF), framework="goose")
    assert native_manifest.get("write_policy") is None
    assert native_manifest.get("control_plane_protect") is True
    assert protect_control_plane(native_manifest) is True

    native_sb = dict(goose_sandbox_output_files(native_manifest))["../sandbox.sb"]
    priv = multi_sync._read_brief_privilege(tmp_path)
    sync_manifest = multi_sync._projected_privilege_manifest(tmp_path, "goose", priv)
    sync_sb = dict(goose_sandbox_output_files(sync_manifest))["../sandbox.sb"]

    assert native_sb == sync_sb
    assert '(subpath (string-append (param "WORKSPACE_ROOT") "/.agentteams"))' in native_sb
    assert '(subpath (string-append (param "WORKSPACE_ROOT") "/.goose/recipes"))' in native_sb
    assert "/.agentteams-status" not in native_sb


def test_native_goose_team_builder_honors_grant_mode_without_write_policy():
    adapter = GooseAdapter()
    builder_src = GOOSE_BUILDER_TEMPLATE.read_text(encoding="utf-8")

    for brief in (
        dict(_SCOPED_BRIEF),
        {k: v for k, v in _SCOPED_BRIEF.items() if k not in ("write_policy", "write_policy_frameworks")},
    ):
        manifest = analyze.build_manifest(brief, framework="goose")
        recipe = adapter.render_builder_file(builder_src, manifest)
        assert "available_tools: [write, edit, shell, tree]" in recipe
        assert "name: analyze\n    available_tools: [__none__]" in recipe
        assert 'name: "agentteams_readfs"' in recipe
        assert '"scripts/goose-readfs-mcp.py"' in recipe
        assert "available_tools: [read_file, list_dir, find, grep, stat]" in recipe
        assert _validate_recipe_yaml(recipe) == []


def test_native_goose_team_builder_legacy_mode_unchanged():
    adapter = GooseAdapter()
    builder_src = GOOSE_BUILDER_TEMPLATE.read_text(encoding="utf-8")
    legacy_brief = {
        k: v for k, v in _SCOPED_BRIEF.items()
        if k not in ("goose_tool_scoping", "write_policy", "write_policy_frameworks")
    }
    manifest = analyze.build_manifest(legacy_brief, framework="goose")
    recipe = adapter.render_builder_file(builder_src, manifest)
    assert "name: developer" in recipe
    assert "available_tools:" not in recipe
    assert "agentteams_readfs" not in recipe
    assert _validate_recipe_yaml(recipe) == []


def test_native_claude_protects_shared_control_plane_when_write_policy_scoped_to_codex():
    manifest = analyze.build_manifest(dict(_SCOPED_BRIEF), framework="claude")
    assert manifest.get("write_policy") is None
    assert manifest.get("control_plane_protect") is True
    assert protect_control_plane(manifest) is True
    settings = json.loads(dict(FRAMEWORKS["claude"]().extra_output_files(manifest))["../settings.hooks.example.json"])
    assert ".agentteams" in settings["sandbox"]["filesystem"]["denyWrite"]
    assert "Edit(/.agentteams/**)" in settings["permissions"]["deny"]
    assert "Read(/.agentteams/**)" not in settings["permissions"]["deny"]


def test_manifest_with_control_plane_protect_validates_against_schema():
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads(MANIFEST_SCHEMA.read_text(encoding="utf-8"))
    manifest = analyze.build_manifest(dict(_SCOPED_BRIEF), framework="goose")
    jsonschema.validate(instance=manifest, schema=schema)
