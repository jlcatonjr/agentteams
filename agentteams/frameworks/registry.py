"""
registry.py — single source of truth for framework adapter registration.

CH-05 (Single Source of Truth for Mappings, Critical): the framework-id →
adapter-class map lives here and ONLY here. ``build_team``, ``interop``, and
``convert`` import ``FRAMEWORKS`` from this module; adding a new target framework
is a one-line edit in this file instead of three.

No import cycle: this module imports adapter classes (which depend only on
``base``); the CLI/interop/convert consumers import this module. Adapters never
import the registry.
"""

from __future__ import annotations

from pathlib import Path

from agentteams.frameworks.agents_md import AgentsMdAdapter
from agentteams.frameworks.antigravity import AntigravityAdapter
from agentteams.frameworks.base import FrameworkAdapter
from agentteams.frameworks.claude import ClaudeAdapter
from agentteams.frameworks.codex import CodexAdapter
from agentteams.frameworks.copilot_cli import CopilotCLIAdapter
from agentteams.frameworks.copilot_vscode import CopilotVSCodeAdapter
from agentteams.frameworks.goose import GooseAdapter
from agentteams.frameworks.grok import GrokAdapter
from agentteams.frameworks.wasm import WasmAdapter

FRAMEWORKS: dict[str, type[FrameworkAdapter]] = {
    "copilot-vscode": CopilotVSCodeAdapter,
    "copilot-cli": CopilotCLIAdapter,
    "claude": ClaudeAdapter,
    "goose": GooseAdapter,
    "agents-md": AgentsMdAdapter,
    # Codex custom-agent TOML target (.codex/agents/<slug>.toml; AGENTS.md
    # rendering shared with agents_md; config.toml MCP emission is separate — see
    # agentteams/codex_mcp_emit.py). The schema framework enums must carry
    # this id too — pinned by tests/test_framework_enum_consistency.py.
    "codex": CodexAdapter,
    # xAI Grok Build custom agents (.grok/agents/<slug>.md) + a co-owned repo-root AGENTS.md
    # (frameworks/grok.py, frameworks/_agents_md_ownership.py). Schema enums carry this id too.
    "grok": GrokAdapter,
    # Google Antigravity custom agents (.agents/agents/<slug>.md) + shared .agents/skills/ + co-owned AGENTS.md
    # (frameworks/antigravity.py, frameworks/_agents_md_ownership.py). Schema enums carry this id too.
    "antigravity": AntigravityAdapter,
    # agentteams' own WASM agent runtime (.agentteams-wasm/agents/<slug>.md, plan P08): not a vendor CLI, so it has
    # no upstream docs to watch (FormatSpec upstream=False) and no session team key. Schema enums carry this id too.
    "wasm": WasmAdapter,
}

# Ordered framework-id list derived from FRAMEWORKS (insertion order).
# Schema enums (team-manifest.schema.json, agent-cai.schema.json) must match
# this exactly — pinned by tests/test_framework_enum_consistency.py so the
# recurring enum-staleness bug cannot return silently (CH-05 extension).
FRAMEWORK_IDS: tuple[str, ...] = tuple(FRAMEWORKS.keys())


def agents_dir_for(framework: str, project_root: Path) -> Path:
    """Return a registered framework's default agents directory under a project root.

    The per-framework directory is owned by each adapter's ``get_agents_dir``; this
    accessor is the one place callers resolve it by framework id, so no caller keeps
    its own framework → directory table (CH-05).

    Args:
        framework: A registered framework id (a key of :data:`FRAMEWORKS`).
        project_root: The project root directory.

    Returns:
        The framework's agents directory (e.g. ``<root>/.claude/agents`` for ``claude``).

    Raises:
        ValueError: If ``framework`` is not registered.
    """
    if framework not in FRAMEWORKS:
        raise ValueError(f"unknown framework {framework!r}")
    return FRAMEWORKS[framework]().get_agents_dir(Path(project_root))


def conflict_log_path_for(framework: str) -> str:
    """Return the project-relative conflict log path for a framework's team.

    The log is seeded in the team's own ``references/`` directory (``liaison_logs.init_csv_stubs``),
    which lives under that framework's agents directory. The path used to be the Copilot literal
    ``.github/agents/references/conflict-log.csv`` on every surface, so on Claude and the other
    surfaces the orchestrator's validated append found no log and the auditor's rows were lost
    (item 06, G-09-2).

    Args:
        framework: A registered framework id; an unknown id falls back to the Copilot layout.

    Returns:
        str: e.g. ``.claude/agents/references/conflict-log.csv``.

    Raises:
        None.
    """
    try:
        agents_dir = agents_dir_for(framework, Path(".")).as_posix()
    except ValueError:
        agents_dir = ".github/agents"
    return f"{agents_dir}/references/conflict-log.csv"
