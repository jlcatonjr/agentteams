"""Regression tests for collector-management v1.4.5 soak bug report (2026-12-10).

Covers:
1. sync_init() respecting --shrink-policy=halt, preserving Copilot user-invocable/model/handoffs,
   and defaulting orchestrator to user-invocable: true.
2. Codex model_reasoning_effort emitted from brief agent_runtime during --sync-init.
3. OPSEC Rule S-8: repo-relative source_dir in .agentteams/canonical/team.cai.json and sync-baselines/*.json.
4. coord_daemon leaving unsigned Tier-6 peer envelopes (no directive_id) in new/ by default while still
   quarantining forged/invalid directive_id envelopes and honoring --quarantine-unsigned.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from agentteams import _coord_bus, coord_daemon
from agentteams.frameworks.copilot_vscode import CopilotVSCodeAdapter
from agentteams.multi_sync import sync_init


def _make_claude_team(root: Path, *, brief: dict | None = None) -> None:
    agents = root / ".claude" / "agents"
    agents.mkdir(parents=True, exist_ok=True)
    (agents / "orchestrator.md").write_text(
        "---\n"
        "name: Orchestrator\n"
        'description: "Coordinates the team"\n'
        "model: claude-sonnet-4-6\n"
        "tools: Read, Grep, Glob\n"
        "---\n\n"
        "# Orchestrator\n\n"
        "<!-- AGENTTEAMS:BEGIN core v=1 -->\n"
        "Short canonical body.\n"
        "<!-- AGENTTEAMS:END core -->\n",
        encoding="utf-8",
    )
    (agents / "security.md").write_text(
        "---\n"
        "name: Security\n"
        'description: "Reviews security"\n'
        "model: claude-sonnet-4-6\n"
        "tools: Read, Grep\n"
        "---\n\n"
        "# Security\n\nReviews code.\n",
        encoding="utf-8",
    )
    (root / ".claude" / "CLAUDE.md").write_text(
        "# Team Instructions\n\n"
        "<!-- AGENTTEAMS:BEGIN rules v=1 -->\n"
        "Rule 1.\n"
        "<!-- AGENTTEAMS:END rules -->\n",
        encoding="utf-8",
    )
    if brief is not None:
        brief_path = root / ".agentteams" / "brief.json"
        brief_path.parent.mkdir(parents=True, exist_ok=True)
        brief_path.write_text(json.dumps(brief, indent=2), encoding="utf-8")


def test_copilot_orchestrator_defaults_user_invocable_true() -> None:
    adapter = CopilotVSCodeAdapter()
    rendered = adapter.render_agent_file(
        "---\nname: Orchestrator\ndescription: \"Coords\"\ntools: ['read']\n---\n\n# Body\n",
        "orchestrator",
        {"project_name": "Demo"},
    )
    assert "user-invocable: true" in rendered


def test_sync_init_relativizes_source_dir_and_emits_codex_reasoning_effort(tmp_path: Path) -> None:
    _make_claude_team(
        tmp_path,
        brief={
            "project_name": "Demo",
            "privilege_profile": "cooperative",
            "agent_runtime": {
                "orchestrator": {"effort": "high"},
                "subagents": {"effort": "high"},
            },
        },
    )
    sync_init(tmp_path, pin="claude", frameworks=["claude", "codex", "copilot-vscode"])

    # OPSEC Rule S-8: no absolute home/tmp paths in team.cai.json or sync-baselines/*.json
    team_cai = json.loads((tmp_path / ".agentteams" / "canonical" / "team.cai.json").read_text(encoding="utf-8"))
    assert team_cai["source_dir"] == ".claude/agents"
    assert not Path(team_cai["source_dir"]).is_absolute()

    for fw, expected_rel in (
        ("claude", ".claude/agents"),
        ("codex", ".codex/agents"),
        ("copilot-vscode", ".github/agents"),
    ):
        bl = json.loads(
            (tmp_path / ".agentteams" / "canonical" / "sync-baselines" / f"{fw}.json").read_text(encoding="utf-8")
        )
        assert bl["source_dir"] == expected_rel
        assert not Path(bl["source_dir"]).is_absolute()

    # Codex TOML emits model_reasoning_effort = "high" matching --doctor
    codex_orch = (tmp_path / ".codex" / "agents" / "orchestrator.toml").read_text(encoding="utf-8")
    assert 'model_reasoning_effort = "high"' in codex_orch

    # Copilot orchestrator is user-invocable: true
    copilot_orch = (tmp_path / ".github" / "agents" / "orchestrator.agent.md").read_text(encoding="utf-8")
    assert "user-invocable: true" in copilot_orch


def test_sync_init_preserves_existing_copilot_frontmatter_and_honors_shrink_policy_halt(tmp_path: Path) -> None:
    _make_claude_team(tmp_path)
    gh_agents = tmp_path / ".github" / "agents"
    gh_agents.mkdir(parents=True, exist_ok=True)
    enriched_orch = (
        "---\n"
        "name: Orchestrator\n"
        'description: "Coordinates the team"\n'
        "user-invocable: true\n"
        "tools: ['read', 'search']\n"
        'model: ["Claude Sonnet 4.6 (copilot)"]\n'
        "handoffs:\n"
        '  - label: "Security Review"\n'
        "    agent: security\n"
        '    prompt: "Review this"\n'
        "    send: false\n"
        "---\n\n"
        "# Orchestrator\n\n"
        "<!-- AGENTTEAMS:BEGIN core v=1 -->\n"
        "Much longer enriched body with many project-specific rules, tables, and operational notes "
        "that must not be silently shrunk when --shrink-policy=halt is active.\n"
        "Line 2 of enriched body.\n"
        "Line 3 of enriched body.\n"
        "Line 4 of enriched body.\n"
        "<!-- AGENTTEAMS:END core -->\n"
    )
    (gh_agents / "orchestrator.agent.md").write_text(enriched_orch, encoding="utf-8")

    # Under shrink_policy="halt", the shrinking Copilot orchestrator file is preserved untouched
    res_halt = sync_init(tmp_path, pin="claude", frameworks=["claude", "copilot-vscode"], shrink_policy="halt")
    assert (gh_agents / "orchestrator.agent.md").read_text(encoding="utf-8") == enriched_orch
    assert any("--shrink-policy=halt" in n for n in res_halt.notices)

    # Under shrink_policy="allow", Copilot projection still preserves target-native model, user-invocable, handoffs
    sync_init(tmp_path, pin="claude", frameworks=["claude", "copilot-vscode"], shrink_policy="allow")
    projected_orch = (gh_agents / "orchestrator.agent.md").read_text(encoding="utf-8")
    assert "user-invocable: true" in projected_orch
    assert "Claude Sonnet 4.6 (copilot)" in projected_orch
    assert "handoffs:" in projected_orch
    assert 'agent: "security"' in projected_orch or "agent: security" in projected_orch


def test_coord_daemon_leaves_unsigned_peer_envelopes_in_new_by_default(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    repo = tmp_path / "cm-repo"
    (repo / "references").mkdir(parents=True)

    unsigned = _coord_bus.enqueue_message(
        bus_dir, recipient="cm", sender="tra", subject="Status", body="Peer status update"
    )
    now = time.time() + 30.0

    # Default execute mode leaves unsigned Tier-6 peer envelope in new/ (not quarantined)
    res = coord_daemon.poll_once(bus_dir, {"cm": repo}, grace_seconds=15.0, dry_run=False, now=now)
    assert res[0]["action"] == "dispatch"
    assert res[0]["reason"] == "unverified-directive"
    assert res[0]["quarantined"] is False
    assert unsigned.exists()
    assert list((bus_dir / "cm" / "quarantine").glob("*.json")) == []

    # An envelope claiming an invalid directive_id IS still quarantined (fail-closed)
    forged = _coord_bus.enqueue_message(
        bus_dir,
        recipient="cm",
        sender="tra",
        subject="Forged",
        body="Pretend directive",
        directive_id="DIR-FORGED-999",
    )
    res_forged = coord_daemon.poll_once(bus_dir, {"cm": repo}, grace_seconds=15.0, dry_run=False, now=now)
    assert res_forged[0]["action"] == "dispatch"
    assert res_forged[0]["reason"] == "unverified-directive"
    assert not forged.exists()
    assert unsigned.exists()  # original unsigned peer envelope still untouched in new/
    assert len(list((bus_dir / "cm" / "quarantine").glob("*.json"))) == 1

    # Opt-in quarantine_unsigned=True still quarantines unsigned envelopes when requested
    res_strict = coord_daemon.poll_once(
        bus_dir, {"cm": repo}, grace_seconds=15.0, dry_run=False, quarantine_unsigned=True, now=now
    )
    assert res_strict[0]["action"] == "dispatch"
    assert not unsigned.exists()
    assert len(list((bus_dir / "cm" / "quarantine").glob("*.json"))) == 2
