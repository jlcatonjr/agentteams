"""Regression tests: explicit empty ``tools: []`` must never widen across framework renders (C-3)."""

from __future__ import annotations

import tomllib
import warnings

import pytest

from agentteams.capability_map import (
    canonical_to_antigravity_tools,
    canonical_tools_for_antigravity,
    canonical_tools_for_copilot_vscode,
)
from agentteams.frameworks.agents_md import AgentsMdAdapter
from agentteams.frameworks.antigravity import AntigravityAdapter
from agentteams.frameworks.claude import ClaudeAdapter
from agentteams.frameworks.codex import CodexAdapter
from agentteams.frameworks.copilot_cli import CopilotCLIAdapter
from agentteams.frameworks.copilot_vscode import CopilotVSCodeAdapter
from agentteams.frameworks.goose import GooseAdapter
from agentteams.frameworks.goose_recipe_read import recipe_extension_grants
from agentteams.frameworks.grok import GrokAdapter
from agentteams.frameworks.wasm import WasmAdapter
from agentteams.interop_grant_check import projected_grant

_EMPTY_TOOLS_AGENT = (
    "---\n"
    "name: Blind Coder\n"
    'description: "Codes without workspace tools"\n'
    "tools: []\n"
    "---\n\n"
    "# Blind Coder\n\n"
    "Work from the prompt only.\n"
)

_MISSING_TOOLS_AGENT = (
    "---\n"
    "name: Unscoped\n"
    'description: "Missing tools line"\n'
    "---\n\n"
    "# Unscoped\n"
)

_UNMAPPED_TOOLS_AGENT = (
    "---\n"
    "name: Unmapped\n"
    'description: "Unknown tool token"\n'
    "tools: ['frobnicate']\n"
    "---\n\n"
    "# Unmapped\n"
)


def _tools_line(rendered: str) -> str:
    return next(line for line in rendered.splitlines() if line.startswith("tools:"))


def test_claude_preserves_empty_keeps_missing_fallback_and_refuses_unmapped() -> None:
    adapter = ClaudeAdapter()

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        rendered_empty = adapter.render_agent_file(_EMPTY_TOOLS_AGENT, "blind-coder", {})
    assert _tools_line(rendered_empty) == "tools: []"
    assert projected_grant("claude", rendered_empty) == (frozenset(), frozenset())

    with pytest.warns(UserWarning, match=r"unscoped.*no usable tool scope"):
        rendered_missing = adapter.render_agent_file(_MISSING_TOOLS_AGENT, "unscoped", {})
    assert _tools_line(rendered_missing) == "tools: Read, Grep, Glob"

    with pytest.raises(ValueError, match="maps to no Claude tool"):
        adapter.render_agent_file(_UNMAPPED_TOOLS_AGENT, "unmapped", {})


def test_claude_empty_tools_with_runner_mcp_grant_omits_brackets() -> None:
    manifest = {
        "write_policy": "orchestrator-only",
        "mcp_grants": {"blind-coder": {"tools": ["read_file_hashed"]}},
    }
    rendered = ClaudeAdapter().render_agent_file(_EMPTY_TOOLS_AGENT, "blind-coder", manifest)
    line = _tools_line(rendered)
    assert "[]" not in line
    assert "mcp__agentteams_runner__read_file_hashed" in line


def test_grok_refuses_empty_tools_rather_than_widening() -> None:
    adapter = GrokAdapter()
    with pytest.raises(ValueError, match="explicit empty `tools: \\[\\]`"):
        adapter.render_agent_file(_EMPTY_TOOLS_AGENT, "blind-coder", {})
    with pytest.raises(ValueError, match="explicit empty `tools: \\[\\]`"):
        adapter.render_builder_file(_EMPTY_TOOLS_AGENT, {})


def test_antigravity_preserves_empty_and_keeps_missing_fallback() -> None:
    adapter = AntigravityAdapter()
    assert canonical_tools_for_copilot_vscode(_EMPTY_TOOLS_AGENT) == []
    assert canonical_tools_for_copilot_vscode(_MISSING_TOOLS_AGENT) is None
    assert canonical_to_antigravity_tools([]) == []

    rendered_empty = adapter.render_agent_file(_EMPTY_TOOLS_AGENT, "blind-coder", {})
    assert _tools_line(rendered_empty) == "tools: []"
    assert "read_file" not in rendered_empty
    assert "commandExecutionPolicy: off" in rendered_empty
    assert canonical_tools_for_antigravity(rendered_empty) == []
    assert projected_grant("antigravity", rendered_empty) == (frozenset(), frozenset())

    rendered_missing = adapter.render_agent_file(_MISSING_TOOLS_AGENT, "unscoped", {})
    assert "  - read_file" in rendered_missing


def test_codex_distinguishes_empty_tools_from_missing() -> None:
    adapter = CodexAdapter()
    rendered_empty = adapter.render_agent_file(_EMPTY_TOOLS_AGENT, "blind-coder", {})
    doc = tomllib.loads(rendered_empty)
    assert doc["sandbox_mode"] == "read-only"
    assert "Declared tools: none." in doc["developer_instructions"]
    assert "declares no tool list" not in doc["developer_instructions"]

    parsed = adapter.parse_agent_source(rendered_empty)
    assert parsed["capabilities"] == {"raw": {"codex": "[]"}}
    assert projected_grant("codex", rendered_empty) == (frozenset(), frozenset())

    rendered_missing = adapter.render_agent_file(_MISSING_TOOLS_AGENT, "unscoped", {})
    doc_missing = tomllib.loads(rendered_missing)
    assert "sandbox_mode" not in doc_missing
    assert "declares no tool list" in doc_missing["developer_instructions"]


def test_other_frameworks_do_not_widen_empty_tools() -> None:
    vscode_out = CopilotVSCodeAdapter().render_agent_file(_EMPTY_TOOLS_AGENT, "blind-coder", {})
    assert _tools_line(vscode_out) == "tools: []"

    cli_out = CopilotCLIAdapter().render_agent_file(_EMPTY_TOOLS_AGENT, "blind-coder", {})
    assert _tools_line(cli_out) == "tools: []"

    goose_out = GooseAdapter().render_agent_file(
        _EMPTY_TOOLS_AGENT,
        "blind-coder",
        {"goose_tool_scoping": "grant", "project_name": "Demo"},
    )
    assert recipe_extension_grants(goose_out) == []
    assert "extensions: []" in goose_out

    wasm_out = WasmAdapter().render_agent_file(
        _EMPTY_TOOLS_AGENT,
        "blind-coder",
        {"project_name": "Demo", "agent_slug_list": ["blind-coder"]},
    )
    assert _tools_line(wasm_out) == "tools: []"

    agents_md_out = AgentsMdAdapter().render_agent_file(_EMPTY_TOOLS_AGENT, "blind-coder", {})
    assert "tools:" not in agents_md_out
