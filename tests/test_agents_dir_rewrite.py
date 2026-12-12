"""The `.github/agents` rewrite leaves cross-surface lists intact.

codex, agents-md and wasm (and grok/antigravity through the shared instructions neutraliser) used to
run a blanket ``body.replace(".github/agents", <own dir>)``, which turned the Copilot entry of a line
listing several surfaces' agents directories into the adapter's own directory, dropping Copilot.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

from agentteams.frameworks._agents_dir_rewrite import rewrite_agents_dir
from agentteams.frameworks.agents_md import AgentsMdAdapter
from agentteams.frameworks.codex import CodexAdapter
from agentteams.frameworks.wasm import WasmAdapter

_TEMPLATES = Path(__file__).resolve().parents[1] / "agentteams" / "templates"


def _line(rel: str, needle: str) -> str:
    for line in (_TEMPLATES / rel).read_text(encoding="utf-8").splitlines():
        if needle in line:
            return line
    raise AssertionError(f"{needle!r} not in {rel}")


SECURITY_LINE = _line("universal/security.template.md", "`.github/agents/*.agent.md`, `.claude/agents/*.md`")
GOVERNED_LINE = _line("copilot-instructions.template.md", "team agents directory (`.github/agents/`")
OWN_LINE = "Read .github/agents/references/x.md first."


# --- helper -------------------------------------------------------------------------------------


@pytest.mark.parametrize("other", [
    ".claude/agents", ".goose/recipes", ".codex/agents", ".grok/agents", ".agentteams-wasm/agents",
    "`.agents/*.md`", "see .agents/x.md",
])
def test_a_line_naming_another_surface_is_left_alone(other: str) -> None:
    line = f"`.github/agents/` and {other}"
    assert rewrite_agents_dir(line, ".codex/agents") == line


def test_every_registered_frameworks_agents_dir_is_recognised() -> None:
    """A framework added to the registry must also be added to the other-surface pattern."""
    from agentteams.frameworks._agents_dir_rewrite import COPILOT_AGENTS_DIR, is_cross_surface_line
    from agentteams.frameworks.registry import FRAMEWORKS

    dirs = {cls().get_agents_dir(Path(".")).as_posix() for cls in FRAMEWORKS.values()} - {COPILOT_AGENTS_DIR}
    assert len(dirs) >= 7, dirs
    missed = sorted(d for d in dirs if not is_cross_surface_line(f"`{COPILOT_AGENTS_DIR}/` and `{d}/x.md`"))
    assert not missed, f"agents dirs not recognised as another surface: {missed}"


_TEAM_PLACEHOLDER_ALLOWLIST = {
    # The agent-file glob list (every surface) plus {TEAM_AGENTS_DIR}/references paths on one line.
    ("universal/security.template.md", "Any modification to an agent file (`.github/agents/*.agent.md`"),
    # Authoring documentation (not rendered into a team): defines the placeholders per framework.
    ("PLACEHOLDER-CONVENTIONS.md", "`{TEAM_INSTRUCTIONS_FILE}`, `{TEAM_AGENTS_DIR}`, `{AGENT_FILE_SUFFIX}`"),
}


def test_template_lines_mixing_copilot_dir_and_team_placeholders_are_allowlisted() -> None:
    """Such a line is skipped by the rewrite when it names another surface, so its own-team
    references must come from the {TEAM_...} placeholder; each one is reviewed and listed here."""
    found = set()
    for path in sorted(_TEMPLATES.rglob("*")):
        if not path.is_file():
            continue
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        rel = path.relative_to(_TEMPLATES).as_posix()
        for line in lines:
            if ".github/agents" in line and "{TEAM_" in line:
                match = [key for key in _TEAM_PLACEHOLDER_ALLOWLIST if key[0] == rel and key[1] in line]
                assert match, f"{rel}: unreviewed line mixing .github/agents and a TEAM placeholder: {line[:160]}"
                found.update(match)
    assert found == _TEAM_PLACEHOLDER_ALLOWLIST, "stale allowlist entry"


def test_an_own_team_line_is_rewritten() -> None:
    assert rewrite_agents_dir(OWN_LINE, ".agents") == "Read .agents/references/x.md first."


def test_lines_are_judged_independently_and_line_endings_kept() -> None:
    text = f"{OWN_LINE}\r\n{SECURITY_LINE}\n{OWN_LINE}"
    out = rewrite_agents_dir(text, ".codex/agents")
    assert out == f"Read .codex/agents/references/x.md first.\r\n{SECURITY_LINE}\nRead .codex/agents/references/x.md first."


@pytest.mark.parametrize("text", ["x.agents/y and .github/agents", "a/.agentsy/ and .github/agents"])
def test_dot_agents_counts_only_as_a_path_component(text: str) -> None:
    assert rewrite_agents_dir(text, ".t") == text.replace(".github/agents", ".t")


# --- adapters -----------------------------------------------------------------------------------


def _agent(body: str) -> str:
    return f"---\nname: Security\ndescription: \"Guards\"\ntools: ['read']\n---\n\n# Security\n\n{body}\n"


def test_codex_agent_keeps_the_cross_surface_list() -> None:
    out = CodexAdapter().render_agent_file(_agent(f"{SECURITY_LINE}\n\n{OWN_LINE}"), "security", {})
    instr = tomllib.loads(out)["developer_instructions"]
    assert SECURITY_LINE in instr
    assert ".codex/agents/references/x.md" in instr and OWN_LINE not in instr


def test_agents_md_agent_keeps_the_cross_surface_list() -> None:
    out = AgentsMdAdapter().render_agent_file(_agent(f"{SECURITY_LINE}\n\n{OWN_LINE}"), "security", {})
    assert SECURITY_LINE in out and "Read .agents/references/x.md first." in out


def test_wasm_agent_keeps_the_cross_surface_list() -> None:
    team = {"agent_slug_list": ["security"], "project_name": "Demo"}
    out = WasmAdapter().render_agent_file(_agent(f"{SECURITY_LINE}\n\n{OWN_LINE}"), "security", team)
    assert SECURITY_LINE in out and "Read .agentteams-wasm/agents/references/x.md first." in out


@pytest.mark.parametrize(("adapter", "own"), [
    (AgentsMdAdapter(), ".agents"), (CodexAdapter(), ".codex/agents"), (WasmAdapter(), ".agentteams-wasm/agents"),
])
def test_instructions_keep_the_governed_workspace_list(adapter: object, own: str) -> None:
    content = f"# P — Copilot Instructions\n\n{GOVERNED_LINE}\n\n{OWN_LINE}\n"
    out = adapter.render_instructions_file(content, {})  # type: ignore[attr-defined]
    assert GOVERNED_LINE in out
    assert f"Read {own}/references/x.md first." in out
