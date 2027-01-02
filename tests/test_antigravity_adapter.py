"""Tests for the Google Antigravity framework adapter and cross-surface wiring."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from agentteams.capability_map import (
    ANTIGRAVITY_KNOWN_TOOLS,
    ANTIGRAVITY_PICKER_TOOL,
    ANTIGRAVITY_READ_ONLY_TOOLS,
    antigravity_declared_tools,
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
    assert adapter.handoff_delivery_mode() == "none"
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
    assert "  - ask_question" in orch
    assert "define_subagent" not in orch
    assert "commandExecutionPolicy: sandbox" in orch
    assert "## Handoffs" not in orch

    auditor = adapter.render_agent_file(SAMPLE_AUDITOR, "security", {})
    assert "subagent: true" in auditor
    assert "mainAgent: true" not in auditor
    assert "  - read_file" in auditor
    assert "run_command" not in auditor
    assert "ask_question" not in auditor
    assert "commandExecutionPolicy: off" in auditor

    # Non-orchestrator writable subagent must also never receive ask_question (C-3 / Workflow 12)
    worker_src = "---\nname: Worker\ndescription: Implements code\ntools: [read, edit, execute]\n---\n# Worker\n"
    worker = adapter.render_agent_file(worker_src, "code-implementer", {})
    assert "subagent: true" in worker
    assert "mainAgent: true" not in worker
    assert "ask_question" not in worker


def test_fail_closed_tool_validation() -> None:
    assert ANTIGRAVITY_PICKER_TOOL == "ask_question"
    assert ANTIGRAVITY_PICKER_TOOL in ANTIGRAVITY_KNOWN_TOOLS
    assert ANTIGRAVITY_PICKER_TOOL not in ANTIGRAVITY_READ_ONLY_TOOLS
    assert validate_antigravity_tools(["read_file", "run_command", "ask_question"]) == [
        "read_file", "run_command", "ask_question",
    ]
    with pytest.raises(ValueError, match="Unknown Antigravity tool"):
        validate_antigravity_tools(["read_file", "read_files"])
    with pytest.raises(ValueError, match="Unknown Antigravity tool"):
        validate_antigravity_tools(["read_file", "ask_questions"])
    with pytest.raises(ValueError, match="Unknown Antigravity tool"):
        validate_antigravity_tools(["browser"])
    assert "define_subagent" not in ANTIGRAVITY_READ_ONLY_TOOLS
    assert "read_file" in ANTIGRAVITY_READ_ONLY_TOOLS
    assert canonical_to_antigravity_tools(["read", "edit", "execute", "agent"]) == [
        "read_file", "edit_file", "write_file", "run_command", "invoke_subagent",
    ]
    assert antigravity_tools_to_canonical(["read_file", "run_command", "ask_question"]) == ["read", "execute"]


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


def test_render_skill_file_valid_yaml_and_matches_codex() -> None:
    """AntigravityAdapter.render_skill_file emits valid YAML frontmatter matching CodexAdapter."""
    from agentteams.yaml_frontmatter import parse_yaml_front_matter

    ag = AntigravityAdapter()
    codex = CodexAdapter()

    tool_body = "# tool-doctl\n\n## API Surface\n\nUse `doctl compute`.\n"
    manifest = {
        "project_name": "CloudOps",
        "tool_agents": [{"slug": "tool-doctl", "tool_name": "doctl"}],
    }
    ag_rendered = ag.render_skill_file(tool_body, "tool-doctl", manifest)
    codex_rendered = codex.render_skill_file(tool_body, "tool-doctl", manifest)

    assert ag_rendered == codex_rendered
    assert ag_rendered.startswith("---\n")
    yaml_text, body = parse_yaml_front_matter(ag_rendered)
    assert yaml_text is not None
    parsed = yaml.safe_load(yaml_text)
    assert isinstance(parsed, dict)
    assert parsed["name"] == "tool-doctl"
    assert isinstance(parsed["description"], str) and "doctl" in parsed["description"]
    assert "## API Surface" in body

    # Imported skill description with quotes, colons, backslashes, and stray frontmatter/handoffs.
    stray = (
        "---\nname: stale\n---\n"
        "# Intake Skill\n\nCollect details.\n\n"
        "## Handoffs\n\n- `@other` — ignored\n"
    )
    imported_desc = 'Intake: handle "quoted" paths like C:\\logs\\intake'
    skill_manifest = {
        "project_name": "Support",
        "skill_descriptions": {"tech-support-intake": imported_desc},
    }
    ag_skill = ag.render_skill_file(stray, "tech-support-intake", skill_manifest)
    codex_skill = codex.render_skill_file(stray, "tech-support-intake", skill_manifest)
    assert ag_skill == codex_skill
    yaml_text_2, body_2 = parse_yaml_front_matter(ag_skill)
    assert yaml_text_2 is not None
    parsed_2 = yaml.safe_load(yaml_text_2)
    assert parsed_2 == {"name": "tech-support-intake", "description": imported_desc}
    assert "stale" not in body_2
    assert "## Handoffs" not in body_2
    assert "# Intake Skill" in body_2


def test_render_pipeline_and_emit_all_merge_preserves_antigravity_skill_frontmatter(tmp_path: Path) -> None:
    """Direct render_pipeline + emit_all (fresh and --update --merge) keeps SKILL.md frontmatter."""
    from agentteams import analyze, emit
    from agentteams.cli.render_pipeline import _build_final_rendered
    from agentteams.yaml_frontmatter import parse_yaml_front_matter

    adapter = AntigravityAdapter()
    manifest = analyze.build_manifest(
        {
            "project_name": "DataProj",
            "project_goal": "Query PostgreSQL databases reliably",
            "tools": [{"name": "postgresql"}],
        },
        framework="antigravity",
    )
    agents_dir = adapter.get_agents_dir(tmp_path)
    final = _build_final_rendered(manifest, adapter, "DataProj", output_dir=agents_dir)
    skill_entries = [(p, c) for p, c in final if p == "../skills/tool-postgresql/SKILL.md"]
    assert len(skill_entries) == 1

    res1 = emit.emit_all(final, output_dir=agents_dir, yes=True)
    assert res1.errors == []

    skill_path = tmp_path / ".agents" / "skills" / "tool-postgresql" / "SKILL.md"
    assert skill_path.is_file()
    initial_text = skill_path.read_text(encoding="utf-8")
    yaml_1, _ = parse_yaml_front_matter(initial_text)
    assert yaml_1 is not None
    meta_1 = yaml.safe_load(yaml_1)
    assert meta_1["name"] == "tool-postgresql"
    assert isinstance(meta_1["description"], str) and meta_1["description"].strip()

    # Re-emit in --update --merge mode (merge=True) and verify frontmatter stays valid.
    final_2 = _build_final_rendered(
        manifest, adapter, "DataProj", output_dir=agents_dir, filled_from=agents_dir
    )
    res2 = emit.emit_all(final_2, output_dir=agents_dir, merge=True, yes=True)
    assert res2.errors == []
    merged_text = skill_path.read_text(encoding="utf-8")
    assert merged_text.startswith("---\n")
    yaml_2, _ = parse_yaml_front_matter(merged_text)
    assert yaml_2 is not None
    meta_2 = yaml.safe_load(yaml_2)
    assert meta_2 == meta_1


def test_claude_skills_interop_import_to_antigravity_and_codex_parity(tmp_path: Path) -> None:
    """Claude export -> Antigravity import (skills_only & full) + Codex shared .agents/skills/ parity."""
    from agentteams.interop import export_to_cai, import_from_cai
    from agentteams.yaml_frontmatter import parse_yaml_front_matter

    src = tmp_path / "src"
    claude_agents = src / ".claude" / "agents"
    claude_skills = src / ".claude" / "skills" / "recall"
    claude_agents.mkdir(parents=True)
    claude_skills.mkdir(parents=True)
    (src / ".claude" / "CLAUDE.md").write_text("# Claude Team\n\nFollow rules.\n", encoding="utf-8")
    (claude_agents / "orchestrator.md").write_text(
        "---\nname: orchestrator\ndescription: Coordinates\ntools: Read, Bash\n---\n# Orchestrator\n",
        encoding="utf-8",
    )
    (claude_skills / "SKILL.md").write_text(
        '---\nname: recall\ndescription: "Recall prior decisions & logs"\n---\n# Recall\n\nQuery index.\n',
        encoding="utf-8",
    )
    (claude_skills / "helper.sh").write_text("#!/bin/sh\necho ok\n", encoding="utf-8")

    cai = export_to_cai(claude_agents, "claude")
    assert len(cai["skills"]) == 1

    # 1. skills_only=True writes only .agents/skills/recall/...
    dst_skills_only = tmp_path / "dst_skills_only"
    res_only = import_from_cai(cai, "antigravity", dst_skills_only / ".agents" / "agents", skills_only=True)
    assert res_only.errors == []
    assert not (dst_skills_only / ".agents" / "agents" / "orchestrator.md").exists()
    assert not (dst_skills_only / "AGENTS.md").exists()
    skill_only_md = dst_skills_only / ".agents" / "skills" / "recall" / "SKILL.md"
    assert skill_only_md.is_file()
    assert (dst_skills_only / ".agents" / "skills" / "recall" / "helper.sh").is_file()
    yaml_only, body_only = parse_yaml_front_matter(skill_only_md.read_text(encoding="utf-8"))
    assert yaml_only is not None
    assert yaml.safe_load(yaml_only) == {"name": "recall", "description": "Recall prior decisions & logs"}
    assert "Query index." in body_only

    # 2. Full import writes agents, AGENTS.md, and .agents/skills/recall/SKILL.md
    dst_full = tmp_path / "dst_full"
    res_full = import_from_cai(cai, "antigravity", dst_full / ".agents" / "agents")
    assert res_full.errors == []
    assert (dst_full / ".agents" / "agents" / "orchestrator.md").is_file()
    assert (dst_full / "AGENTS.md").is_file()
    assert (dst_full / ".agents" / "skills" / "recall" / "SKILL.md").read_text(encoding="utf-8") == (
        skill_only_md.read_text(encoding="utf-8")
    )

    # 3. Shared .agents/skills/ parity: codex runs first, then antigravity runs after codex
    shared = tmp_path / "shared"
    res_codex = import_from_cai(cai, "codex", shared / ".codex" / "agents", skills_only=True)
    assert res_codex.errors == []
    shared_skill = shared / ".agents" / "skills" / "recall" / "SKILL.md"
    codex_text = shared_skill.read_text(encoding="utf-8")

    # Antigravity without overwrite skips existing skill without stripping frontmatter
    res_ag_skip = import_from_cai(cai, "antigravity", shared / ".agents" / "agents", overwrite=False)
    assert res_ag_skip.errors == []
    assert shared_skill.read_text(encoding="utf-8") == codex_text

    # Antigravity with overwrite=True produces identical valid frontmatter
    res_ag_over = import_from_cai(cai, "antigravity", shared / ".agents" / "agents", overwrite=True)
    assert res_ag_over.errors == []
    ag_text = shared_skill.read_text(encoding="utf-8")
    assert ag_text == codex_text
    yaml_shared, _ = parse_yaml_front_matter(ag_text)
    assert yaml_shared is not None
    assert yaml.safe_load(yaml_shared) == {"name": "recall", "description": "Recall prior decisions & logs"}


def test_all_skill_concept_adapters_emit_valid_yaml_frontmatter() -> None:
    """Invariant: every adapter with has_skill_concept() is True emits valid name/description YAML."""
    from agentteams.yaml_frontmatter import parse_yaml_front_matter

    skill_adapters = [fw for fw, cls in FRAMEWORKS.items() if cls().has_skill_concept()]
    assert {"claude", "codex", "antigravity"} <= set(skill_adapters)

    manifest = {
        "project_name": "InvariantProj",
        "tool_agents": [{"slug": "demo-skill", "tool_name": "DemoTool"}],
    }
    for fw in skill_adapters:
        adapter = FRAMEWORKS[fw]()
        rendered = adapter.render_skill_file("# DemoTool\n\nBody text.\n", "demo-skill", manifest)
        assert rendered.startswith("---\n"), f"{fw}: missing opening YAML fence"
        yaml_text, body = parse_yaml_front_matter(rendered)
        assert yaml_text is not None, f"{fw}: unclosed YAML frontmatter"
        meta = yaml.safe_load(yaml_text)
        assert isinstance(meta, dict), f"{fw}: YAML frontmatter is not a mapping"
        assert meta.get("name") == "demo-skill", f"{fw}: unexpected name {meta.get('name')!r}"
        desc = meta.get("description")
        assert isinstance(desc, str) and desc.strip(), f"{fw}: empty description"
        assert "# DemoTool" in body, f"{fw}: body stripped"


def test_interop_grant_check_antigravity_picker_orchestrator_only() -> None:
    """interop_grant_check allows ask_question on antigravity orchestrator but fails closed on subagents."""
    from agentteams.interop_grant_check import ProjectionPolicy, check_agent, projected_grant

    adapter = AntigravityAdapter()
    orch_rendered = adapter.render_agent_file(SAMPLE_ORCHESTRATOR, "orchestrator", {})
    assert antigravity_declared_tools(orch_rendered) == ["read_file", "run_command", "invoke_subagent", "ask_question"]

    scopes, unmapped = projected_grant("antigravity", orch_rendered)
    assert scopes == frozenset({"read", "execute", "agent"})
    assert unmapped == frozenset({"ask_question"})

    policy = ProjectionPolicy(strict=False)
    assert check_agent("orchestrator", ["read", "search", "execute", "agent"], "antigravity", orch_rendered, {}, policy) == []

    # Injected ask_question on a non-orchestrator subagent must fail closed
    injected_subagent = (
        "---\nname: security\ndescription: \"Read-only\"\ntools:\n  - read_file\n  - ask_question\n"
        "subagent: true\ncommandExecutionPolicy: off\n---\n# Security\n"
    )
    problems = check_agent("security", ["read", "search"], "antigravity", injected_subagent, {}, policy)
    assert any("ask_question" in p and "fails closed" in p for p in problems)


def test_operator_decision_reference_and_runtime_rules_cover_antigravity_picker() -> None:
    """operator-decision.reference.md, onboard skill, and Antigravity runtime rules align on ask_question."""
    from agentteams import analyze, onboard, render
    from agentteams.frameworks.antigravity import antigravity_runtime_notes

    manifest = analyze.build_manifest(
        {"project_name": "PickerDemo", "project_goal": "Verify picker docs"},
        framework="antigravity",
    )
    templates_dir = Path(render.__file__).parent / "templates"
    rendered_files = dict(render.render_all(manifest, templates_dir=templates_dir))
    rendered_ref = rendered_files["references/operator-decision.reference.md"]
    assert "| Google Antigravity (Gemini) | `ask_question` |" in rendered_ref
    assert "BuiltinTools.ASK_QUESTION" in rendered_ref
    assert "mainAgent: true" in rendered_ref

    skill_md = onboard.render_onboard_skill()
    assert "`ask_question` in Google Antigravity" in skill_md
    assert "`AskUserQuestion` in Claude Code" in skill_md

    notes = antigravity_runtime_notes()
    assert "ask_question" in notes
    assert "Workflow 12" in notes
    assert "Tier-6 data (C-4)" in notes

    extras = dict(AntigravityAdapter().extra_output_files({"team_id": "picker-demo", "project_name": "PickerDemo"}))
    bridge = extras["../rules/agentteams-orchestrator-bridge.md"]
    assert "ask_question" in bridge
    assert "Workflow 12" in bridge
    assert "`plans/YYYY-Www/<slug>.plan.md`" in bridge
    assert "`tmp/by-week/YYYY-Www/<slug>.plan.md`" not in bridge

    legacy_extras = dict(
        AntigravityAdapter().extra_output_files(
            {"team_id": "picker-demo", "project_name": "PickerDemo", "legacy_plan_folder": True}
        )
    )
    assert "`tmp/by-week/YYYY-Www/<slug>.plan.md`" in legacy_extras["../rules/agentteams-orchestrator-bridge.md"]
