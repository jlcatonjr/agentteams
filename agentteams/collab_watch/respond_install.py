"""respond_install.py — the installer's responder step: which agent, which workspace, and the agent's pin.

Run by :func:`agentteams.collab_watch.install.run_install` before the snapshot is built, only when
``respond.enabled`` is set. In the operator's terminal it:

1. asks which agent the responder starts (:data:`agentteams.collab_watch.config.RESPOND_AGENTS`), unless the config
   already names one, and shows the choice back;
2. shows the workspace and asks the operator to confirm it; refuses one that isn't a git checkout whose
   ``.gitignore`` covers :data:`agentteams.collab_watch.respond.WORKSPACE_SUBDIR` (batch files and reply drafts must
   never be committed);
3. finds the agent's executable (the operator's PATH, then the fixed tool path), checks its custody, and pins its
   real path and sha256 into the snapshot's config (``respond.agent_path``/``agent_sha256``); a changed hash is
   refused unless the operator passes ``--repin-agent``.

:func:`grant_lines` names the Ed25519 grant a governed ``governance_dir`` needs once the snapshot exists.
SEC-2026-12-12-collab-watch-respond-design. Integrity-pinned. Stdlib only.
"""

from __future__ import annotations

import copy
import os
import shutil
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from agentteams.collab_watch.budget import FetchError
from agentteams.collab_watch.config import RESPOND_AGENTS, validate_config
from agentteams.collab_watch.pins import TOOL_PATH, PinRefused, Run, find_tool
from agentteams.collab_watch.proc import build_env, check_executable, file_sha256
from agentteams.collab_watch.respond import WORKSPACE_SUBDIR

#: The executable each agent choice runs.
AGENT_EXECUTABLES = {"claude-code": "claude", "codex": "codex", "copilot-cli": "copilot"}


def _choose_agent(current: str | None, ask: Callable[[str], str], out: Callable[[str], None]) -> str:
    if current:
        out(f"Responder agent (from the config): {current}")
        return current
    menu = ", ".join(f"{i}) {name}" for i, name in enumerate(RESPOND_AGENTS, 1))
    answer = ask(f"Which agent should collab-watch start when watched work arrives? {menu}: ").strip()
    if answer.isdigit() and 1 <= int(answer) <= len(RESPOND_AGENTS):
        return RESPOND_AGENTS[int(answer) - 1]
    if answer in RESPOND_AGENTS:
        return answer
    raise PinRefused(f"no agent chosen ({answer!r}); choose one of {', '.join(RESPOND_AGENTS)}")


def _check_workspace(workspace: str, ask: Callable[[str], str], out: Callable[[str], None], run: Run) -> None:
    out(f"Responder workspace: {workspace}\n  The agent works in this checkout and may edit it; it never pushes.")
    if ask("Type YES to use this workspace: ").strip() != "YES":
        raise PinRefused("the workspace was not confirmed")
    path = Path(workspace)
    if path.is_symlink() or not path.is_dir():
        raise PinRefused(f"the workspace {workspace} is a symlink or not a directory")
    git = find_tool("git")
    if git is None:
        raise PinRefused("git was not found, so the workspace's .gitignore can't be checked")
    rc, _out, _err = run([git, "-C", workspace, "check-ignore", "-q", f"{WORKSPACE_SUBDIR}/batch-check.json"],
                         build_env([], {"GIT_OPTIONAL_LOCKS": "0"}))
    if rc != 0:
        raise PinRefused(f"the workspace's .gitignore does not cover {WORKSPACE_SUBDIR}/ (add `{WORKSPACE_SUBDIR}/` "
                         "to it): "
                         "batch files and reply drafts must never be committed")


def _find_agent(name: str, env: Mapping[str, str]) -> str:
    search = ":".join(p for p in (env.get("PATH", ""), TOOL_PATH) if p)
    found = shutil.which(name, path=search)
    if found is None:
        raise PinRefused(f"{name} was not found on PATH; install it or set respond.agent_path")
    return found


def configure_respond(raw: dict[str, Any], *, ask: Callable[[str], str], out: Callable[[str], None], run: Run,
                      env: Mapping[str, str], repin: bool = False) -> dict[str, Any]:
    """Settle the responder's agent, workspace and pin; a config with ``respond`` off comes back unchanged.

    Args:
        raw: The raw config (after the other pins).
        ask: Reads the operator's answer.
        out: Shows a line.
        run: Runs an argv with an environment.
        env: The operator's environment (its PATH is searched for the agent).
        repin: ``--repin-agent``: accept an agent whose sha256 differs from the config's pin.

    Returns:
        A copy of *raw* with ``respond.agent``, ``agent_path`` and ``agent_sha256`` set.

    Raises:
        PinRefused: No agent was chosen, the workspace wasn't confirmed or isn't safe, or the agent can't be found,
            isn't safely owned, or changed without ``--repin-agent``.
    """
    block = raw.get("respond") or {}
    if not block.get("enabled"):
        return raw
    raw = copy.deepcopy(raw)
    block = raw["respond"]
    agent = _choose_agent(block.get("agent"), ask, out)
    if not block.get("workspace"):
        raise PinRefused("respond.workspace is not set: name the checkout the agent works in")
    _check_workspace(block["workspace"], ask, out, run)
    configured = block.get("agent_path") or _find_agent(AGENT_EXECUTABLES[agent], env)
    try:
        real = check_executable(os.path.normpath(configured), None)
        digest = file_sha256(real)
    except (FetchError, OSError) as exc:
        raise PinRefused(f"the agent {configured}: {exc}") from exc
    old = block.get("agent_sha256")
    if old and old != digest and not repin:
        raise PinRefused(f"the agent {real} changed since its pin (sha256 {old[:12]}… is now {digest[:12]}…); check "
                         "the upgrade, then reinstall with --repin-agent")
    block.update(agent=agent, agent_path=real, agent_sha256=digest)
    validate_config(raw)
    out(f"Responder agent: {agent} at {real}\n  sha256 {digest}")
    return raw


def grant_lines(cfg: dict[str, Any], manifest_sha256: str) -> list[str]:
    """What the operator signs before a governed responder starts anything (nothing when it isn't governed).

    Args:
        cfg: The snapshot's validated config.
        manifest_sha256: The snapshot's manifest sha256.

    Returns:
        Lines to show.

    Raises:
        Nothing.
    """
    gov = cfg.get("governance_dir")
    if not cfg["respond"]["enabled"] or not gov:
        return []
    from agentteams.cli.collab_send_gate import RESPOND_KIND, grant_hint
    from agentteams.cli.decision_log import _enforce_decision_signing

    try:
        governed = _enforce_decision_signing(Path(gov))
    except (RuntimeError, OSError, ValueError):
        governed = True
    if not governed:
        return [f"The responder is authorized by this install: {gov} is not governed."]
    return ["The governance dir is governed, so the responder starts nothing until you sign its grant (30-day sunset; "
            "a reinstall needs a new one):",
            "  " + grant_hint(RESPOND_KIND, f"{cfg['team_repo']}:{manifest_sha256}")]
