"""Tests for broken agent-stub detection in --doctor and hub-stub overwrite refusal in sync."""

from __future__ import annotations

from pathlib import Path

import pytest

from agentteams._agent_stub_check import (
    doctor_agent_stub_lines,
    is_stub_text,
    refuse_hub_stub_overwrites,
    stub_target_from_text,
)
from agentteams.doctor import run_doctor
from agentteams.multi_sync import run_sync, sync_init
from tests.test_sync_low_severity import _commit, _quiet, _team

_REAL_BODY = (
    "---\n"
    "name: helper\n"
    "description: Helpful specialist\n"
    "---\n\n"
    "# Helper\n\n"
    "## Invariant Core\n\n"
    "Follow the repository rules and verify every change before reporting completion.\n"
)


def _claude_stub(target: str) -> str:
    return (
        "---\n"
        "name: helper\n"
        "description: Helpful specialist\n"
        f"source: {target}\n"
        "source_sha256: deadbeef\n"
        "bridge: copilot-vscode-to-claude\n"
        "---\n\n"
        "# Bridged agent (copilot-vscode -> claude)\n\n"
        "This is a Claude subagent stub. The canonical agent definition lives at:\n\n"
        f"    {target}\n\n"
        "**On invocation, first read the source file at the path above**.\n"
    )


def _goose_stub(target: str) -> str:
    return (
        "version: 1.0.0\n"
        "title: Helper\n"
        "description: Helpful specialist\n"
        "instructions: |\n"
        "  This is a bridged Goose stub recipe. The canonical agent definition lives in "
        "the source framework at:\n\n"
        f"      {target}\n\n"
        "  On activation, read that source file.\n"
    )


class TestStubTargetExtraction:
    def test_claude_stub(self) -> None:
        assert stub_target_from_text(_claude_stub(".github/agents/helper.agent.md")) == ".github/agents/helper.agent.md"
        assert is_stub_text(_claude_stub(".github/agents/helper.agent.md"))

    def test_goose_stub(self) -> None:
        assert stub_target_from_text(_goose_stub(".github/agents/helper.agent.md")) == ".github/agents/helper.agent.md"

    def test_real_body_is_not_stub(self) -> None:
        assert stub_target_from_text(_REAL_BODY) is None
        assert not is_stub_text(_REAL_BODY)

    def test_strips_quotes_and_backticks(self) -> None:
        text = "This is a Claude subagent stub. The canonical agent definition lives at:\n\n    `.github/agents/x.agent.md`\n"
        assert stub_target_from_text(text) == ".github/agents/x.agent.md"


class TestDoctorAgentStubs:
    def test_valid_stub_pointing_to_real_body_passes(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        (tmp_path / ".github" / "agents").mkdir(parents=True)
        (tmp_path / ".claude" / "agents").mkdir(parents=True)
        (tmp_path / ".github" / "agents" / "helper.agent.md").write_text(_REAL_BODY, encoding="utf-8")
        (tmp_path / ".claude" / "agents" / "helper.md").write_text(
            _claude_stub(".github/agents/helper.agent.md"), encoding="utf-8"
        )

        lines, fails = doctor_agent_stub_lines(tmp_path)
        assert lines == []
        assert fails == 0
        assert run_doctor(str(tmp_path)) == 0
        assert "Agent stubs" not in capsys.readouterr().out

    def test_self_pointing_stub_fails_doctor(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        (tmp_path / ".github" / "agents").mkdir(parents=True)
        (tmp_path / ".github" / "agents" / "helper.agent.md").write_text(
            _claude_stub(".github/agents/helper.agent.md"), encoding="utf-8"
        )

        rc = run_doctor(str(tmp_path))
        out = capsys.readouterr().out
        assert rc == 1
        assert "Agent stubs" in out
        assert "points to itself" in out
        assert ".github/agents/helper.agent.md" in out

    def test_missing_target_fails_doctor(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        (tmp_path / ".claude" / "agents").mkdir(parents=True)
        (tmp_path / ".claude" / "agents" / "helper.md").write_text(
            _claude_stub(".github/agents/missing.agent.md"), encoding="utf-8"
        )

        rc = run_doctor(str(tmp_path))
        out = capsys.readouterr().out
        assert rc == 1
        assert "points to missing file .github/agents/missing.agent.md" in out

    def test_stub_to_stub_chain_fails_doctor(self, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
        (tmp_path / ".github" / "agents").mkdir(parents=True)
        (tmp_path / ".claude" / "agents").mkdir(parents=True)
        (tmp_path / ".goose" / "recipes").mkdir(parents=True)
        (tmp_path / ".github" / "agents" / "helper.agent.md").write_text(
            _claude_stub(".github/agents/helper.agent.md"), encoding="utf-8"
        )
        (tmp_path / ".claude" / "agents" / "helper.md").write_text(
            _claude_stub(".github/agents/helper.agent.md"), encoding="utf-8"
        )
        (tmp_path / ".goose" / "recipes" / "helper.yaml").write_text(
            _goose_stub(".github/agents/helper.agent.md"), encoding="utf-8"
        )

        lines, fails = doctor_agent_stub_lines(tmp_path)
        assert fails == 3
        assert any(".github/agents/helper.agent.md" in l and "points to itself" in l for l in lines)
        assert any(".claude/agents/helper.md" in l and "points to another stub" in l for l in lines)
        assert any(".goose/recipes/helper.yaml" in l and "points to another stub" in l for l in lines)
        assert run_doctor(str(tmp_path)) == 1
        capsys.readouterr()

    def test_escaping_and_absolute_stub_targets_fail_doctor(self, tmp_path: Path) -> None:
        (tmp_path / ".claude" / "agents").mkdir(parents=True)
        (tmp_path / ".claude" / "agents" / "escape.md").write_text(
            _claude_stub("../../outside.md"), encoding="utf-8"
        )
        (tmp_path / ".claude" / "agents" / "abs.md").write_text(
            _claude_stub("/etc/passwd"), encoding="utf-8"
        )

        lines, fails = doctor_agent_stub_lines(tmp_path)
        assert fails == 2
        assert any("outside project root" in l for l in lines)
        assert any("absolute path" in l for l in lines)

    def test_canonical_hub_stub_fails_doctor_even_when_target_is_real(self, tmp_path: Path) -> None:
        (tmp_path / ".github" / "agents").mkdir(parents=True)
        (tmp_path / ".agentteams" / "canonical" / "agents").mkdir(parents=True)
        (tmp_path / ".github" / "agents" / "helper.agent.md").write_text(_REAL_BODY, encoding="utf-8")
        (tmp_path / ".agentteams" / "canonical" / "agents" / "helper.md").write_text(
            _claude_stub(".github/agents/helper.agent.md"), encoding="utf-8"
        )

        lines, fails = doctor_agent_stub_lines(tmp_path)
        assert fails == 1
        assert "canonical hub agent is a stub" in lines[0]


class TestSyncRefusesHubStubOverwrite:
    def test_run_sync_refuses_to_overwrite_real_bodies_with_hub_stub(self, tmp_path: Path) -> None:
        _team(tmp_path, frameworks=("copilot-vscode", "claude"))
        copilot_helper = tmp_path / ".github" / "agents" / "helper.agent.md"
        claude_helper = tmp_path / ".claude" / "agents" / "helper.md"
        hub_helper = tmp_path / ".agentteams" / "canonical" / "agents" / "helper.md"

        orig_copilot = copilot_helper.read_text(encoding="utf-8")
        orig_claude = claude_helper.read_text(encoding="utf-8")
        assert not is_stub_text(orig_copilot)
        assert not is_stub_text(orig_claude)

        # Corrupt the canonical hub agent into a stub and make a peer change so run_sync executes.
        hub_helper.write_text(_claude_stub(".github/agents/helper.agent.md"), encoding="utf-8")
        claude_orch = tmp_path / ".claude" / "agents" / "orchestrator.md"
        claude_orch.write_text(claude_orch.read_text(encoding="utf-8") + "\n<!-- peer note -->\n", encoding="utf-8")
        _commit(tmp_path)

        with pytest.raises(ValueError, match="canonical hub holds stub"):
            _quiet(run_sync, tmp_path, dry_run=True)

        with pytest.raises(ValueError, match="canonical hub holds stub"):
            _quiet(run_sync, tmp_path)

        # Both real agent bodies on disk must remain untouched.
        assert copilot_helper.read_text(encoding="utf-8") == orig_copilot
        assert claude_helper.read_text(encoding="utf-8") == orig_claude

    def test_sync_init_refuses_stub_pin_overwriting_real_peer(self, tmp_path: Path) -> None:
        (tmp_path / ".claude" / "agents").mkdir(parents=True)
        (tmp_path / ".github" / "agents").mkdir(parents=True)
        (tmp_path / ".claude" / "agents" / "helper.md").write_text(
            _claude_stub(".github/agents/helper.agent.md"), encoding="utf-8"
        )
        (tmp_path / ".github" / "agents" / "helper.agent.md").write_text(_REAL_BODY, encoding="utf-8")

        with pytest.raises(ValueError, match="canonical hub holds stub"):
            _quiet(sync_init, tmp_path, pin="claude", frameworks=["claude", "copilot-vscode"])

        assert (tmp_path / ".github" / "agents" / "helper.agent.md").read_text(encoding="utf-8") == _REAL_BODY
        assert not (tmp_path / ".agentteams" / "canonical" / "agents" / "helper.md").exists()

    def test_refuse_hub_stub_overwrites_allows_real_hub_bodies(self, tmp_path: Path) -> None:
        (tmp_path / ".github" / "agents").mkdir(parents=True)
        (tmp_path / ".github" / "agents" / "helper.agent.md").write_text(_REAL_BODY, encoding="utf-8")
        cai = {"agents": [{"slug": "helper", "body_markdown": _REAL_BODY}]}
        refuse_hub_stub_overwrites(tmp_path, cai, ["copilot-vscode"])
