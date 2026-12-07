"""Tests for the Google Antigravity framework adapter and cross-surface wiring."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from agentteams.capability_map import (
    ANTIGRAVITY_KNOWN_TOOLS,
    ANTIGRAVITY_READ_ONLY_TOOLS,
    antigravity_tools_to_canonical,
    canonical_to_antigravity_tools,
    canonical_tools_for_antigravity,
    validate_antigravity_tools,
)
from agentteams.cli.frozen_surfaces import FROZEN_SURFACE_PATHS
from agentteams.frameworks._agents_md_ownership import (
    ANTIGRAVITY,
    ANTIGRAVITY_FENCE_ID,
    CODEX_AGENTS_MD_MARKER,
    classify_agents_md,
)
from agentteams.frameworks.antigravity import AntigravityAdapter
from agentteams.frameworks.codex import CodexAdapter
from agentteams.frameworks.registry import FRAMEWORKS, agents_dir_for
from agentteams.surface_matrix import build_matrix, capability


SAMPLE_ORCHESTRATOR = """---
name: Orchestrator — Demo
description: Coordinates the team
tools: [read, search, execute, agent]
---

# Orchestrator

Coordinate work.

## Handoffs

- `@security` — security checks
"""

SAMPLE_AUDITOR = """---
name: Security — Demo
description: Read-only security auditor
tools: [read, search]
---

# Security

Audit everything.
"""


def test_registry_and_adapter_contract(tmp_path: Path) -> None:
    assert "antigravity" in FRAMEWORKS
    adapter = AntigravityAdapter()
    codex = CodexAdapter()
    assert adapter.framework_id == "antigravity"
    assert adapter.get_agents_dir(tmp_path) == tmp_path / ".agents" / "agents"
    assert agents_dir_for("antigravity", tmp_path) == tmp_path / ".agents" / "agents"
    assert adapter.get_file_extension("agent") == ".md"
    assert adapter.get_file_extension("instructions") == ".md"
    assert adapter.framework_root_prefix() == ".agents"
    assert adapter.has_skill_concept() is True
    assert adapter.skills_dir(adapter.get_agents_dir(tmp_path)) == tmp_path / ".agents" / "skills"
    # Shared skill path matches CodexAdapter exactly
    assert adapter.tool_doc_rel_path("recall") == codex.tool_doc_rel_path("recall") == ".agents/skills/recall/SKILL.md"
    assert adapter.skill_output_rel_path("tool-doctl") == "../skills/tool-doctl/SKILL.md"
    assert (
        adapter.get_agents_dir(tmp_path) / adapter.skill_output_rel_path("tool-doctl")
    ).resolve() == (tmp_path / ".agents" / "skills" / "tool-doctl" / "SKILL.md").resolve()
    assert adapter.supports_handoffs() is False
    assert adapter.handoff_delivery_mode() == "manifest"
    assert adapter.required_front_matter_keys() == ("name", "description", "tools")
    assert adapter.finalize_output_path("copilot-instructions.md", "instructions") == "../../AGENTS.md"
    assert adapter.finalize_output_path("orchestrator.agent.md", "agent") == "orchestrator.md"


def test_frozen_surfaces_does_not_freeze_shared_skills() -> None:
    assert FROZEN_SURFACE_PATHS["antigravity"] == (".agents/agents/",)


def test_render_agent_file_orchestrator_and_auditor() -> None:
    adapter = AntigravityAdapter()
    orch = adapter.render_agent_file(SAMPLE_ORCHESTRATOR, "orchestrator", {})
    assert "name: orchestrator" in orch
    assert 'description: "' in orch
    assert "mainAgent: true" in orch
    assert "subagent: true" not in orch
    assert "  - read_file" in orch
    assert "  - run_command" in orch
    assert "  - invoke_subagent" in orch
    assert "define_subagent" not in orch
    assert "commandExecutionPolicy: sandbox" in orch
    assert "## Handoffs" not in orch

    auditor = adapter.render_agent_file(SAMPLE_AUDITOR, "security", {})
    assert "subagent: true" in auditor
    assert "mainAgent: true" not in auditor
    assert "  - read_file" in auditor
    assert "run_command" not in auditor
    assert "commandExecutionPolicy: off" in auditor


def test_fail_closed_tool_validation() -> None:
    assert validate_antigravity_tools(["read_file", "run_command"]) == ["read_file", "run_command"]
    with pytest.raises(ValueError, match="Unknown Antigravity tool"):
        validate_antigravity_tools(["read_file", "read_files"])
    with pytest.raises(ValueError, match="Unknown Antigravity tool"):
        validate_antigravity_tools(["browser"])
    assert "define_subagent" not in ANTIGRAVITY_READ_ONLY_TOOLS
    assert "read_file" in ANTIGRAVITY_READ_ONLY_TOOLS
    assert canonical_to_antigravity_tools(["read", "edit", "execute", "agent"]) == [
        "read_file", "edit_file", "write_file", "run_command", "invoke_subagent",
    ]
    assert antigravity_tools_to_canonical(["read_file", "run_command"]) == ["read", "execute"]


def test_parse_agent_source_roundtrip(tmp_path: Path) -> None:
    adapter = AntigravityAdapter()
    rendered = adapter.render_agent_file(SAMPLE_ORCHESTRATOR, "orchestrator", {})
    parsed = adapter.parse_agent_source(rendered, tmp_path / "orchestrator.md")
    assert parsed["slug"] == "orchestrator"
    assert "read" in parsed["tool_scopes"]
    assert "execute" in parsed["tool_scopes"]
    assert "agent" in parsed["tool_scopes"]
    assert parsed["capabilities"] == {"tool_scopes": ["read", "execute", "agent"]}
    assert parsed["handoffs"] == []
    assert canonical_tools_for_antigravity(rendered) == ["read", "execute", "agent"]

    # 1-arg call matching interop.export_to_cai(source_dir, "antigravity")
    parsed_no_path = adapter.parse_agent_source(rendered)
    assert parsed_no_path["slug"] == "orchestrator"
    assert parsed_no_path["name"] == "orchestrator"
    assert parsed_no_path["capabilities"] == {"tool_scopes": ["read", "execute", "agent"]}
    assert parsed_no_path["handoffs"] == []


def test_agents_md_co_ownership(tmp_path: Path) -> None:
    adapter = AntigravityAdapter()
    rendered = adapter.render_instructions_file("# Instructions\n\nFollow rules.\n", {})
    agents_md = tmp_path / "AGENTS.md"

    # 1. Absent -> writes full rendered file
    text, notice = adapter.merge_agents_md(agents_md, rendered, repo_root=tmp_path)
    assert notice is None
    assert text is not None
    agents_md.write_text(text, encoding="utf-8")
    assert classify_agents_md(agents_md, repo_root=tmp_path) == ANTIGRAVITY

    # 2. Owned by Codex -> upserts only antigravity_runtime block
    codex_text = f"{CODEX_AGENTS_MD_MARKER} -->\n\n# Codex Instructions\n"
    agents_md.write_text(codex_text, encoding="utf-8")
    merged, notice = adapter.merge_agents_md(agents_md, rendered, repo_root=tmp_path)
    assert merged is not None
    assert notice is not None and "codex" in notice
    assert CODEX_AGENTS_MD_MARKER in merged
    assert f"AGENTTEAMS:BEGIN {ANTIGRAVITY_FENCE_ID}" in merged

    # 3. Hand-written (foreign) -> left untouched
    agents_md.write_text("# My Hand-Written Agents\n", encoding="utf-8")
    merged, notice = adapter.merge_agents_md(agents_md, rendered, repo_root=tmp_path)
    assert merged is None
    assert notice is not None and "foreign" in notice


def test_inert_hooks_and_mcp_extra_output_files() -> None:
    adapter = AntigravityAdapter()
    extras = dict(adapter.extra_output_files({"team_id": "demo-team"}))
    assert "../hooks.agentteams.example.json" in extras
    assert "../mcp_config.agentteams.json" in extras
    assert "../hooks.json" not in extras
    assert "../mcp_config.json" not in extras

    hooks = json.loads(extras["../hooks.agentteams.example.json"])
    assert hooks["agentteams-security-gate"]["enabled"] is False
    assert hooks["agentteams-hygiene-audit"]["enabled"] is False
    assert hooks["agentteams-coord-inbox"]["enabled"] is False
    session_cmd = hooks["agentteams-coord-inbox"]["SessionStart"][0]["command"]
    pre_cmd = hooks["agentteams-coord-inbox"]["PreInvocation"][0]["command"]
    for cmd in (session_cmd, pre_cmd):
        assert "hook-check --team demo-team" in cmd
        assert "--dir references/cross-orchestrator-requests" in cmd
        assert "--workspace ." in cmd
        assert "--format antigravity" in cmd
    assert "UserPromptSubmit" not in hooks["agentteams-coord-inbox"]

    mcp = json.loads(extras["../mcp_config.agentteams.json"])
    assert mcp["mcpServers"] == {}

    # When manifest carries mcp_servers, _inert_mcp_example renders them with pinned team env
    extras_with_mcp = dict(adapter.extra_output_files({
        "team_id": "demo-team",
        "mcp_servers": [
            {
                "server_id": "agentteams-coord",
                "transport": "stdio",
                "command": "agentteams",
                "args": ["--serve-mcp", "coord"],
                "security_review": {"required": True},
            },
            {
                "server_id": "agentteams-recall",
                "transport": "stdio",
                "command": "agentteams",
                "args": ["--serve-mcp", "recall"],
                "security_review": {"required": False},
            },
        ],
    }))
    mcp_populated = json.loads(extras_with_mcp["../mcp_config.agentteams.json"])
    coord_srv = mcp_populated["mcpServers"]["agentteams-coord"]
    assert coord_srv["command"] == "agentteams"
    assert coord_srv["args"] == ["--serve-mcp", "coord", "--project", "."]
    assert coord_srv["env"] == {"AGENTTEAMS_COORD_TEAM": "demo-team"}
    assert coord_srv["_security_review_required"] is True
    assert mcp_populated["mcpServers"]["agentteams-recall"]["args"] == ["--serve-mcp", "recall"]


def test_surface_matrix_antigravity_read_only_classification(tmp_path: Path) -> None:
    agents_dir = tmp_path / ".agents" / "agents"
    agents_dir.mkdir(parents=True)
    (agents_dir / "auditor.md").write_text(
        "---\nname: Auditor\ndescription: Read only\ntools:\n  - read_file\n---\n# Auditor\n",
        encoding="utf-8",
    )
    (agents_dir / "with-mcp.md").write_text(
        "---\nname: WithMCP\ndescription: Has MCP\ntools:\n  - read_file\nmcpServers: [github]\n---\n# WithMCP\n",
        encoding="utf-8",
    )
    (agents_dir / "definer.md").write_text(
        "---\nname: Definer\ndescription: Defines subagents\ntools:\n  - read_file\n  - define_subagent\n---\n# Definer\n",
        encoding="utf-8",
    )

    matrix = build_matrix(tmp_path)
    assert capability(matrix.agents["auditor"]["antigravity"].tools) == "read-only"
    assert capability(matrix.agents["with-mcp"]["antigravity"].tools) != "read-only"
    assert capability(matrix.agents["definer"]["antigravity"].tools) != "read-only"


def test_export_to_cai_antigravity_roundtrip(tmp_path: Path) -> None:
    """export_to_cai parses .agents/agents/ via 1-arg parse_agent_source and strips repo-root AGENTS.md."""
    from agentteams.interop import export_to_cai

    adapter = AntigravityAdapter()
    agents_dir = tmp_path / ".agents" / "agents"
    agents_dir.mkdir(parents=True)
    (agents_dir / "orchestrator.md").write_text(
        adapter.render_agent_file(SAMPLE_ORCHESTRATOR, "orchestrator", {}),
        encoding="utf-8",
    )
    (tmp_path / "AGENTS.md").write_text(
        adapter.render_instructions_file("# Team Instructions\n\nKEEP_ME_IN_CAI\n", {}),
        encoding="utf-8",
    )

    cai = export_to_cai(agents_dir, "antigravity")
    assert cai["source_framework"] == "antigravity"
    assert len(cai["agents"]) == 1
    agent = cai["agents"][0]
    assert agent["slug"] == "orchestrator"
    assert agent["capabilities"] == {"tool_scopes": ["read", "execute", "agent"]}
    assert cai["instructions_binding"]["source_name"] == "AGENTS.md"
    assert "KEEP_ME_IN_CAI" in cai["instructions_binding"]["content"]
    assert ANTIGRAVITY_FENCE_ID not in cai["instructions_binding"]["content"]


def test_sync_init_dry_run_with_antigravity_agents_present(tmp_path: Path) -> None:
    """Regression: --sync-init --pin claude --frameworks ...,antigravity,... must not crash on .agents/agents/."""
    from agentteams.cli.entry import main as cli_main

    claude_dir = tmp_path / ".claude" / "agents"
    claude_dir.mkdir(parents=True)
    (claude_dir / "orchestrator.md").write_text(
        "---\nname: orchestrator\ndescription: Coordinates work\ntools: Read, Bash\n---\n# Orchestrator\n",
        encoding="utf-8",
    )
    (tmp_path / "CLAUDE.md").write_text("# Team Instructions\n\nFollow rules.\n", encoding="utf-8")

    adapter = AntigravityAdapter()
    ag_dir = tmp_path / ".agents" / "agents"
    ag_dir.mkdir(parents=True)
    (ag_dir / "orchestrator.md").write_text(
        adapter.render_agent_file(SAMPLE_ORCHESTRATOR, "orchestrator", {}),
        encoding="utf-8",
    )
    (tmp_path / "AGENTS.md").write_text(
        adapter.render_instructions_file("# Team Instructions\n\nFollow rules.\n", {}),
        encoding="utf-8",
    )

    rc = cli_main([
        "--sync-init",
        "--pin", "claude",
        "--frameworks", "claude,copilot-vscode,codex,grok,antigravity,agents-md",
        "--project", str(tmp_path),
        "--dry-run",
    ])
    assert rc == 0


def test_r5_antigravity_known_tools_excludes_define_subagent_bool_params() -> None:
    from agentteams.capability_map import ANTIGRAVITY_KNOWN_TOOLS

    for param in ("enable_mcp_tools", "enable_write_tools", "enable_subagent_tools"):
        assert param not in ANTIGRAVITY_KNOWN_TOOLS


def test_r1_hook_guard_fail_closed_pre_tool_use() -> None:
    import io
    from agentteams import hook_guard

    # 1. Malformed JSON fails closed with decision: deny and exit 0
    out = io.StringIO()
    rc = hook_guard.main(["--event", "PreToolUse"], stdin=io.StringIO("{bad json"), stdout=out)
    assert rc == 0
    assert json.loads(out.getvalue())["decision"] == "deny"

    # 2. Destructive command blocked
    out2 = io.StringIO()
    rc2 = hook_guard.main(
        ["--event", "PreToolUse"],
        stdin=io.StringIO(json.dumps({"tool_name": "run_command", "tool_input": {"CommandLine": "rm -rf /tmp/x"}})),
        stdout=out2,
    )
    assert rc2 == 0
    assert json.loads(out2.getvalue())["decision"] == "deny"

    # 3. Protected trust-root path blocked
    out3 = io.StringIO()
    rc3 = hook_guard.main(
        ["--event", "PreToolUse"],
        stdin=io.StringIO(json.dumps({"tool_name": "edit_file", "tool_input": {"Path": "references/security-decisions.log.csv"}})),
        stdout=out3,
    )
    assert rc3 == 0
    assert json.loads(out3.getvalue())["decision"] == "deny"

    # 4. Benign command produces empty output (allow)
    out4 = io.StringIO()
    rc4 = hook_guard.main(
        ["--event", "PreToolUse"],
        stdin=io.StringIO(json.dumps({"tool_name": "run_command", "tool_input": {"CommandLine": "git status"}})),
        stdout=out4,
    )
    assert rc4 == 0
    assert out4.getvalue() == ""
