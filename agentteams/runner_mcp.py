"""runner_mcp.py — install and launch facts for the ``agentteams_runner`` MCP server (R4).

The server (``agentteams/data/agentteams-runner-mcp.py``) is how a non-orchestrator agent writes and executes under
``write_policy: "orchestrator-only"``: its tools queue requests for the runner. Generation installs it into the
session-write-denied control plane at :data:`PROTECTED_PATH`, and every granted agent launches that copy with
``python3 -I -S``. The runner checks the installed copy against :data:`SHA256` on every poll and refuses to serve on a
mismatch (:func:`agentteams.proposal_runner.check_installed_servers`). This module is integrity-pinned, so the pin
itself can't be edited silently. Plan: ``references/plans/mcp-mediated-agent-writes.plan.md``.
"""

from __future__ import annotations

from importlib import resources
from os import PathLike

#: The MCP server name agents see (``mcp__agentteams_runner__<tool>``).
SERVER_NAME = "agentteams_runner"
#: Version of what a grant may grant (the server's tool set and its semantics). Direct-write grants bind it, so a
#: change to the grantable surface voids existing grants (@security C1). Bump it with any change to TOOLS.
MAP_VERSION = "1"
#: The tools a grant may name (same list as ``proposal_policy.MCP_RUNNER_TOOLS``; a test keeps them equal).
TOOLS: tuple[str, ...] = ("write_file", "delete_file", "run_command", "request_status", "read_file_hashed")
#: Where generation installs the server: inside the control plane every session sandbox write-denies.
PROTECTED_PATH = ".agentteams/bin/agentteams-runner-mcp.py"
#: Python flags for the launch: no PYTHON* variables, user site-packages, script-dir imports or site hooks.
PYTHON_FLAGS: tuple[str, ...] = ("-I", "-S")
#: sha256 of the shipped server; ``tests/test_runner_mcp.py`` keeps it current.
SHA256 = "4620bcf383dd819e030be287b19fd95b0d57b881301b1aaeb8f663b672c28db9"


def server_content() -> str:
    """The shipped server's source.

    Returns:
        The text of ``agentteams/data/agentteams-runner-mcp.py``.

    Raises:
        OSError: The package data is missing.
    """
    return resources.files("agentteams").joinpath("data", "agentteams-runner-mcp.py").read_text(encoding="utf-8")


def launch_args(agent: str, tools: list[str], approval: str = "staged") -> list[str]:
    """The canonical argument list for one agent's server instance (after the interpreter).

    Args:
        agent: The granted agent's slug (bound into the instance; the runner checks it against the nonce).
        tools: The granted tools, in :data:`TOOLS` order.
        approval: ``"staged"`` or ``"direct"`` (a direct grant is honoured only once verified by the runner).

    Returns:
        ``[*PYTHON_FLAGS, PROTECTED_PATH, "--agent", agent, "--approval", approval, "--tools", "a,b"]``. The server
        derives the project root from its install location, so no machine path is written into the team.

    Raises:
        ValueError: An unknown tool or approval, or an empty tool list.
    """
    if not tools or any(t not in TOOLS for t in tools):
        raise ValueError(f"tools must be a non-empty list from {', '.join(TOOLS)}")
    if approval not in ("staged", "direct"):
        raise ValueError("approval must be 'staged' or 'direct'")
    ordered = [t for t in TOOLS if t in tools]
    return [*PYTHON_FLAGS, PROTECTED_PATH, "--agent", agent, "--approval", approval, "--tools", ",".join(ordered)]


#: Interpreters tried, in order, for the launch command: absolute, system-wide (never under a home directory, so no
#: username is written into the team), and never a project-local or PATH-planted ``python3`` (@security R4 cond. 5).
SYSTEM_PYTHONS: tuple[str, ...] = ("/usr/bin/python3", "/usr/local/bin/python3", "/opt/homebrew/bin/python3")


def interpreter() -> str:
    """The absolute system ``python3`` agents launch the server with.

    Each :data:`SYSTEM_PYTHONS` candidate is resolved through symlinks, and it is skipped when the resolved file or
    its directory is group- or world-writable, or owned by anyone other than root or the current user
    (:func:`_untrusted_reason`), since such a file could be swapped by another account. Residue, by design: a
    user-owned interpreter (Homebrew's ``/opt/homebrew/bin/python3``) is trusted as much as the user's own account,
    and the symlink's own directory (``/opt/homebrew/bin``, group ``admin``-writable on Homebrew), intermediate links
    and ancestor directories are not checked, so another admin-group account could re-point the chain. Anything
    running as the user (an agent included) could replace a user-owned interpreter; the sandbox write-deny on
    those install trees is the control for that. The choice is made once, at render: the audit and
    ``wasm_mcp.is_session_launch`` stay membership checks in :data:`SYSTEM_PYTHONS` and do not re-check trust.

    Returns:
        The first of :data:`SYSTEM_PYTHONS` that exists, is executable and passes the ownership check.

    Raises:
        ValueError: None qualifies; the message names why each existing candidate was skipped.
    """
    import os

    skipped: list[str] = []
    for path in SYSTEM_PYTHONS:
        if not (os.path.isfile(path) and os.access(path, os.X_OK)):
            continue
        reason = _untrusted_reason(path)
        if reason is None:
            return path
        skipped.append(f"{path} ({reason})")
    detail = f"; skipped: {'; '.join(skipped)}" if skipped else ""
    raise ValueError(f"no trusted system python3 at {', '.join(SYSTEM_PYTHONS)}{detail}; "
                     "the agentteams_runner server needs one")


def _untrusted_reason(path: str) -> str | None:
    """Why ``path`` (resolved through symlinks) is not trusted as the launch interpreter, or None when it is.

    Args:
        path: A candidate from :data:`SYSTEM_PYTHONS`.

    Returns:
        None when the resolved file and its directory are each owned by root or the current user and neither is
        group- or world-writable; otherwise a short reason.

    Raises:
        Nothing: an unreadable candidate is reported as a reason.
    """
    import os
    import stat

    real = os.path.realpath(path)
    me = os.geteuid() if hasattr(os, "geteuid") else None
    for label, target in (("file", real), ("directory", os.path.dirname(real))):
        try:
            st = os.lstat(target)  # lstat: a link swapped in after realpath is refused, not followed
        except OSError as exc:
            return f"cannot stat {label} {target}: {exc.strerror}"
        if stat.S_ISLNK(st.st_mode):
            return f"{label} {target} changed into a symlink after it was resolved"
        if st.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
            return f"{label} {target} is group- or world-writable"
        if me is not None and st.st_uid not in (0, me):
            return f"{label} {target} is owned by uid {st.st_uid}, not root or the current user"
    return None


def tool_names(tools: list[str]) -> list[str]:
    """Claude's exact tool names for granted tools: ``mcp__agentteams_runner__<tool>``, in :data:`TOOLS` order.

    Args:
        tools: The granted tools.

    Returns:
        The names.

    Raises:
        ValueError: An unknown tool.
    """
    if any(t not in TOOLS for t in tools):
        raise ValueError(f"unknown agentteams_runner tool in {tools!r}")
    return [f"mcp__{SERVER_NAME}__{t}" for t in TOOLS if t in tools]


def claude_block(agent: str, tools: list[str], approval: str, python: str) -> str:
    """The canonical ``mcpServers:`` front-matter block for a granted Claude agent (the audit compares it exactly).

    Args:
        agent: The agent.
        tools: Its granted tools.
        approval: ``staged`` or ``direct``.
        python: The interpreter (:func:`interpreter`).

    Returns:
        The YAML lines, ending in a newline.

    Raises:
        ValueError: From :func:`launch_args`.
    """
    import json as _json

    args = ", ".join(_json.dumps(a) for a in launch_args(agent, tools, approval))
    return (f"mcpServers:\n  - {SERVER_NAME}:\n      type: stdio\n      command: {_json.dumps(python)}\n"
            f"      args: [{args}]\n")


def goose_extension(agent: str, tools: list[str], approval: str, python: str) -> dict:
    """The canonical Goose stdio extension for a granted agent (the audit compares it exactly).

    Args:
        agent: The agent.
        tools: Its granted tools.
        approval: ``staged`` or ``direct``.
        python: The interpreter (:func:`interpreter`).

    Returns:
        The extension mapping, with an exact ``available_tools`` list.

    Raises:
        ValueError: From :func:`launch_args`.
    """
    return {"type": "stdio", "name": SERVER_NAME, "cmd": python, "args": launch_args(agent, tools, approval),
            "env_keys": [], "timeout": 300, "available_tools": [t for t in TOOLS if t in tools]}


def install_files(manifest: dict) -> list[tuple[str, str]]:
    """Files the switch installs for a rendered team: the server when any agent is granted, and the status tree.

    Relative to an agents directory two levels below the root (``.claude/agents``, ``.goose/recipes``). Empty
    unless the switch is on, so every other team is unchanged. Under the switch: ``.agentteams-status/.gitignore``
    (the runner's status tree exists from generation and its contents stay untracked), plus
    ``[("../../" + PROTECTED_PATH, source)]`` when ``mcp_grants`` names someone.

    Args:
        manifest: The team manifest.

    Returns:
        The ``(relative path, content)`` pairs for the emit phase.

    Raises:
        ValueError: The packaged server doesn't match :data:`SHA256` (fail closed: the runner would refuse it).
    """
    import hashlib

    if manifest.get("write_policy") != "orchestrator-only":
        return []
    # The runner's status tree must exist before a sandbox names it in denyWrite (a missing denyWrite path stops
    # bwrap initializing), and what the runner writes there (heartbeat, sealed results) is never committed.
    files = [(f"../../{STATUS_TREE}/.gitignore", STATUS_GITIGNORE)]
    if not manifest.get("mcp_grants"):
        return files
    source = server_content()
    if hashlib.sha256(source.encode("utf-8")).hexdigest() != SHA256:
        raise ValueError("the agentteams_runner server in this agentteams install doesn't match its pinned hash; "
                         "reinstall agentteams before rendering")
    return [(f"../../{PROTECTED_PATH}", source), *files]


#: Project files where an ``mcpServers`` entry would sit beside (and could shadow) the inline agentteams_runner.
SHADOW_FILES: tuple[str, ...] = (".mcp.json", ".claude/settings.json", ".claude/settings.local.json")
#: Machine-wide Claude Code MCP config (managed scope), per platform.
MANAGED_MCP_FILES: tuple[str, ...] = ("/Library/Application Support/ClaudeCode/managed-mcp.json",
                                      "/etc/claude-code/managed-mcp.json")
#: Live Claude rules a granted team needs (@security C4, C11).
REQUIRED_CLAUDE_DENY: tuple[str, ...] = ("Edit(/.agentteams/**)", "Edit(/.claude/agents/**)", "Read(/.agentteams/**)",
                                         "Read(/.agentteams-queue/**)", "Edit(/.agentteams-status/**)")
#: The runner's session-readable status tree (2026-10-11). Claude Code applies a ``Read(...)`` deny to sandboxed
#: subprocesses too, so a Read rule covering this tree cuts the orchestrator's CLI off from the runner.
STATUS_TREE = ".agentteams-status"
#: The status tree's ignore file: nothing the runner writes there is committed. The runner writes it too when missing.
STATUS_GITIGNORE = "*\n!.gitignore\n"
_STATUS_READ_BLOCKERS = ("/.agentteams-status/**", "/.agentteams-status", "**", "/**", "./**", "*")


def _json(path):
    import json

    return json.loads(path.read_text(encoding="utf-8"))


def _shadowing(root: str | PathLike[str], home: str | PathLike[str], name: str = SERVER_NAME) -> list[str]:
    """Every config scope that defines a server named *name* (default agentteams_runner; @security C13, R7 item 1).

    Which entry Claude Code prefers between a subagent's inline server and a configured one of the same name isn't
    something to rely on, so a match in any scope is refused: project ``.mcp.json`` and settings, the user's
    ``~/.claude.json`` (top level and this project's local entry), machine-managed config, and Goose's user config.
    ``agentteams_wasm`` (WASM P10, S7) passes its own *name*; the behaviour for ``agentteams_runner`` is unchanged.

    Args:
        root: The project root.
        home: The home directory holding ``.claude.json`` and Goose's ``config.yaml``.
        name: The MCP server name to look for.

    Returns:
        One message per scope that defines *name*, or that is unreadable (so a shadowing entry can't be ruled out).

    Raises:
        Nothing: an unreadable or malformed scope is reported in the list, never raised.
    """
    import os
    import re
    from pathlib import Path

    found: list[str] = []
    candidates = [(rel, Path(root) / rel) for rel in SHADOW_FILES]
    candidates += [(p, Path(p)) for p in MANAGED_MCP_FILES]
    for label, path in candidates:
        if not path.exists():
            continue
        try:
            servers = (_json(path) or {}).get("mcpServers")
        except (OSError, ValueError, AttributeError) as exc:
            found.append(f"{label} is unreadable ({exc}); can't rule out a shadowing {name}")
            continue
        if isinstance(servers, dict) and name in servers:
            found.append(f"{label} defines an MCP server named {name}")
    user = Path(home) / ".claude.json"
    if user.exists():
        try:
            data = _json(user) or {}
            scopes = [("~/.claude.json", data.get("mcpServers"))]
            project = (data.get("projects") or {}).get(os.path.realpath(root)) or {}
            scopes.append(("~/.claude.json (this project)", project.get("mcpServers")))
            found += [f"{label} defines an MCP server named {name}" for label, servers in scopes
                      if isinstance(servers, dict) and name in servers]
        except (OSError, ValueError, AttributeError) as exc:
            found.append(f"~/.claude.json is unreadable ({exc}); can't rule out a shadowing {name}")
    goose = Path(home) / ".config" / "goose" / "config.yaml"
    if goose.exists():
        try:
            if re.search(rf"^\s+{re.escape(name)}\s*:", goose.read_text(encoding="utf-8"), re.MULTILINE):
                found.append(f"~/.config/goose/config.yaml defines an extension named {name}")
        except OSError as exc:
            found.append(f"~/.config/goose/config.yaml is unreadable ({exc})")
    return found


def wiring_problems(root, framework: str, manifest: dict, *, home=None) -> list[str]:
    """Live-wiring problems for a team under ``write_policy`` (R7; @security C4, C11, C13). Empty when none apply.

    Runs for every team under the switch, with or without ``mcp_grants``: the orchestrator's own channel to the
    runner depends on the same settings (biographies pilot, 2026-10-11).

    * **C13 (teams with grants):** no config scope may define a server named ``agentteams_runner``
      (:func:`_shadowing`).
    * **Claude (C4, C11):** the live ``.claude/settings.json`` denies :data:`REQUIRED_CLAUDE_DENY`, and its merged
      sandbox ``denyWrite`` holds ``.agentteams``, ``.agentteams-status`` and ``.claude``; no ``Read(...)`` rule
      covers ``.agentteams-status`` (it would cut the orchestrator's CLI off from the runner); neither
      ``settings.json`` nor ``settings.local.json`` may switch the sandbox off or allow unsandboxed commands. Refused
      on Linux until the status channel is measured under bwrap.
    * **Goose (C11):** the emitted Seatbelt profile (``.goose/sandbox.sb``) denies writes to ``.agentteams``,
      ``.agentteams-status`` and ``.goose/recipes``.

    Args:
        root: The project root.
        framework: ``claude`` or ``goose``.
        manifest: The team manifest.
        home: The home directory to read user config from (tests); defaults to ``~``.

    Returns:
        One message per problem.

    Raises:
        Nothing: an unreadable file is a problem.
    """
    import os
    import platform
    from pathlib import Path

    if manifest.get("write_policy") != "orchestrator-only":
        return []
    root = Path(root)
    problems = []
    if manifest.get("mcp_grants"):
        problems += [f"{p}; remove it so it can't shadow the canonical inline server granted agents launch "
                     "(@security C13)" for p in _shadowing(root, home or os.path.expanduser("~"))]
    from agentteams.backup import loadable_backup_files

    agents_dir = root / (".claude/agents" if framework == "claude" else ".goose/recipes")
    shadow = loadable_backup_files(agents_dir) if framework in ("claude", "goose") else []
    if shadow:
        problems.append(f"{len(shadow)} backed-up agent file(s) under {agents_dir.relative_to(root)}/.agentteams-backups/ "
                        f"can be loaded as agents and shadow the narrowed ones (e.g. {shadow[0].name}); run "
                        "`agentteams --update` to neutralize them (renamed *.agentteams-bak), or move the backups "
                        "out of the agents directory")
    if framework == "claude":
        def load(rel):
            path = root / ".claude" / rel
            try:
                return _json(path) if path.exists() else {}
            except (OSError, ValueError):
                problems.append(f"live .claude/{rel} is unreadable")
                return {}
        data, local = load("settings.json"), load("settings.local.json")
        deny = ((data.get("permissions") or {}).get("deny") or []) if isinstance(data, dict) else []
        for rule in REQUIRED_CLAUDE_DENY:
            if rule not in deny:
                problems.append(f"live .claude/settings.json doesn't deny {rule} (@security C4/C11); merge the "
                                "emitted permissions")
        sandbox = (data.get("sandbox") or {}) if isinstance(data, dict) else {}
        if sandbox.get("enabled") is not True:
            problems.append("live .claude/settings.json doesn't enable the sandbox (sandbox.enabled true); merge the "
                            "emitted sandbox block (@security C4/C11)")
        fs = (sandbox.get("filesystem") or {})
        for rule in deny:
            target = rule[5:-1] if isinstance(rule, str) and rule.startswith("Read(") else None
            if target is not None and (target in _STATUS_READ_BLOCKERS or target.startswith(f"/{STATUS_TREE}/")
                                       or target.startswith(f"./{STATUS_TREE}/")):
                problems.append(f"live .claude/settings.json denies {rule}, which covers {STATUS_TREE}: Claude Code "
                                "applies Read denies to sandboxed commands too, so the orchestrator's CLI couldn't "
                                "reach the runner. Remove it")
        if sandbox.get("allowUnsandboxedCommands") is True:
            problems.append("live .claude/settings.json allows unsandboxed commands (@security C11)")
        if platform.system() == "Linux":
            problems.append(f"the orchestrator's {STATUS_TREE} channel isn't measured under Linux bwrap yet (a "
                            "read-denied queue may be masked rather than refused); not supported on Linux")
        for rel in (".agentteams", STATUS_TREE, ".claude"):
            if rel not in (fs.get("denyWrite") or []):
                problems.append(f"live .claude/settings.json's sandbox doesn't denyWrite {rel} (@security C11); "
                                "merge the emitted sandbox block")
        sandbox_local = (local.get("sandbox") or {}) if isinstance(local, dict) else {}
        if sandbox_local.get("enabled") is False or sandbox_local.get("allowUnsandboxedCommands") is True:
            problems.append(".claude/settings.local.json turns the sandbox off or allows unsandboxed commands, which "
                            "overrides settings.json (@security C11)")
    elif framework == "goose":
        # Always reported, override or not: the override must never silence the check that names it (@security).
        problems.append('write_policy "orchestrator-only" is not enforced on goose: delegates inherit the '
                        "orchestrator's write/edit/shell extensions (biographies pilot 1, G1); run this team's "
                        "Goose sessions without the switch, or not at all, until a confined per-agent launch exists")
        profile = root / ".goose" / "sandbox.sb"
        text = profile.read_text(encoding="utf-8") if profile.exists() else ""
        for rel in (".agentteams", STATUS_TREE, ".goose/recipes"):
            if f'"{rel}"' not in text and f"/{rel}\"" not in text:
                problems.append(f".goose/sandbox.sb doesn't deny writes to {rel} (@security C11); re-render with the "
                                "switch and wire the profile in")
    return problems


__all__ = ["PROTECTED_PATH", "PYTHON_FLAGS", "SERVER_NAME", "SHA256", "SYSTEM_PYTHONS", "TOOLS", "claude_block",
           "goose_extension", "install_files", "interpreter", "launch_args", "server_content", "tool_names",
           "MANAGED_MCP_FILES", "REQUIRED_CLAUDE_DENY", "SHADOW_FILES", "STATUS_TREE", "wiring_problems"]
