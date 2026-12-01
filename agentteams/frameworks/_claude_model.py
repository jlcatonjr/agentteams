"""Default ``model:`` values for generated Claude Code agent files.

Split from ``claude.py`` (CH-07 line ceiling). ``claude.py`` re-exports the constants and calls
:func:`resolve_claude_model` and :func:`_claude_runtime` from ``ClaudeAdapter.render_agent_file``.
"""

from __future__ import annotations

import json
import re
from typing import Any, TypeGuard

from agentteams import agent_runtime as _ar  # stdlib-only module; one-way import
from agentteams.agent_runtime import CLAUDE_MODEL_RE as _CLAUDE_MODEL_VALUE_RE
from agentteams.yaml_frontmatter import parse_yaml_front_matter as _parse_yaml_front_matter

#: Default Claude Code ``model:`` for the orchestrator slugs (``write_policy.ORCHESTRATOR_SLUGS``).
#: Pinned to Fable 5.2 (operator choice, 2026-11-11): the model picker lists Fable 5.2 and 5.1 side by
#: side, so the bare ``fable`` alias is not guaranteed to select 5.2. Revisit when a newer Fable ships.
CLAUDE_ORCHESTRATOR_MODEL_DEFAULT = "claude-fable-5-2"

#: Default Claude Code ``model:`` for every other agent. Pinning it, rather than letting
#: subagents inherit, keeps a Fable session from spawning Fable subagents (operator rule, 2026-11-11).
CLAUDE_AGENT_MODEL_DEFAULT = "opus"

#: The ``env`` variable that sets the model of a subagent whose definition names none: Claude Code's built-in
#: agents (``general-purpose``, …) and team agents with no ``model:`` key. It ranks below a front-matter ``model:``,
#: so the orchestrator file keeps :data:`CLAUDE_ORCHESTRATOR_MODEL_DEFAULT`.
CLAUDE_SUBAGENT_MODEL_ENV = "CLAUDE_CODE_SUBAGENT_MODEL"

def _session_comment(orchestrator_model: str, subagent_model: str, level: str | None) -> tuple[str, ...]:
    """The ``_comment`` lines explaining the session keys."""
    lines = [
        "",
        f"`model` and `env.{CLAUDE_SUBAGENT_MODEL_ENV}`: the main session runs {orchestrator_model} and every "
        f"subagent whose file names no model runs {subagent_model}, matching the agent files' own `model:` lines.",
        "settings.local.json, ANTHROPIC_MODEL, --model and /model still override the session model.",
    ]
    if level is not None:
        lines.append(f"`effortLevel`: the main session's reasoning effort ({level}); each agent file's `effort:` sets "
                     "its own. CLAUDE_CODE_EFFORT_LEVEL, /effort and --effort still override it.")
    else:
        lines.append("No `effortLevel`: the orchestrator effort is max, which this setting does not take; start the "
                     "session with --effort max, or rely on the orchestrator agent file's `effort: max`.")
    return tuple(lines)

# A value Claude Code accepts as ``model:`` (an alias, a model id, optionally ``[1m]``) is
# ``agent_runtime.CLAUDE_MODEL_RE``, imported above. Copilot's display names and list form do not match.


def is_claude_model_value(value: object) -> TypeGuard[str]:
    """Return True when ``value`` is a ``model:`` value Claude Code can read.

    Args:
        value: A scalar front-matter value; anything that is not a ``str`` is not a model value.

    Returns:
        True for an alias or model id (``opus``, ``inherit``, ``claude-fable-5-2``, ``opus[1m]``).

    Raises:
        Nothing.
    """
    return isinstance(value, str) and _CLAUDE_MODEL_VALUE_RE.match(value) is not None


def default_claude_model(agent_slug: str) -> str:
    """Return the default Claude ``model:`` for ``agent_slug``.

    Args:
        agent_slug: The agent's slug.

    Returns:
        :data:`CLAUDE_ORCHESTRATOR_MODEL_DEFAULT` for the orchestrator slugs, else
        :data:`CLAUDE_AGENT_MODEL_DEFAULT`.

    Raises:
        Nothing.
    """
    from agentteams.write_policy import ORCHESTRATOR_SLUGS

    if agent_slug in ORCHESTRATOR_SLUGS:
        return CLAUDE_ORCHESTRATOR_MODEL_DEFAULT
    return CLAUDE_AGENT_MODEL_DEFAULT


def resolve_claude_model(content: str, model: str | None, agent_slug: str) -> str | None:
    """Return the ``model:`` value to emit for a Claude agent file.

    A source ``model:`` that Claude Code can read (an alias or model id) is kept. A source that
    declares a model Claude cannot read — every template carries Copilot's
    ``model: ["Claude Opus 4.8 (copilot)"]`` — gets the Claude default instead:
    :data:`CLAUDE_ORCHESTRATOR_MODEL_DEFAULT` for the orchestrator slugs and
    :data:`CLAUDE_AGENT_MODEL_DEFAULT` for every other agent. A source with no ``model:`` key at
    all (for example a Claude team imported through CAI) keeps inheriting the session model.

    Args:
        content: The agent file content, front matter included.
        model: The scalar ``model`` value captured by :func:`agentteams.frameworks.claude._extract_claude_optional_keys`.
        agent_slug: The agent's slug.

    Returns:
        The model value to emit, or ``None`` to emit no ``model:`` key.

    Raises:
        Nothing.
    """
    if is_claude_model_value(model):
        return model
    yaml_body, _ = _parse_yaml_front_matter(content)
    if model is None and (yaml_body is None or not re.search(r"^model\s*:", yaml_body, re.MULTILINE)):
        return None
    return default_claude_model(agent_slug)


def _claude_runtime(content: str, model: str | None, agent_slug: str,
                    manifest: dict[str, Any]) -> tuple[str | None, str | None]:
    """Apply the brief's ``agent_runtime`` to one Claude agent: its ``model:`` and ``effort:``.

    A configured model (the agent's override, else its role's) replaces the resolved one. The effort is the
    configured or default level, except that a source ``effort:`` the brief does not set explicitly is kept.

    Args:
        content: The agent file content, front matter included.
        model: The model resolved so far (:func:`resolve_claude_model`).
        agent_slug: The agent slug.
        manifest: The team manifest.

    Returns:
        ``(model, effort)`` to emit; either may be None.

    Raises:
        agentteams.agent_runtime.AgentRuntimeError: The resolved level is one Claude cannot take.
    """
    runtime = _ar.from_manifest(manifest)
    configured = _ar.model_for(runtime, agent_slug, "claude")
    if configured is not None:
        model = configured
    effort = _ar.effort_for(runtime, agent_slug, "claude")
    yaml_body, _ = _parse_yaml_front_matter(content)
    source = _ar.EFFORT_LINE_RE.search(yaml_body or "")
    if source and not _ar.explicit_effort(runtime, agent_slug, "claude"):
        effort = source.group(1).strip("\"'")
    return model, effort


def session_values(manifest: dict[str, Any] | None) -> dict[str, str | None]:
    """The session keys the Claude settings example carries for *manifest*'s ``agent_runtime``.

    Args:
        manifest: The team manifest (its ``agent_runtime``); None means every default.

    Returns:
        ``model`` (the orchestrator's Claude model), ``subagent_model`` (``env.CLAUDE_CODE_SUBAGENT_MODEL``) and
        ``effortLevel`` (the orchestrator's effort; None for ``max``, which the setting does not take).

    Raises:
        agentteams.agent_runtime.AgentRuntimeError: The manifest's ``agent_runtime`` record is malformed.
    """
    runtime = _ar.from_manifest(manifest or {})
    return {"model": runtime.roles["orchestrator"].model.get("claude", CLAUDE_ORCHESTRATOR_MODEL_DEFAULT),
            "subagent_model": runtime.roles["subagents"].model.get("claude", CLAUDE_AGENT_MODEL_DEFAULT),
            "effortLevel": _ar.session_effort(runtime, "claude")}


def inject_session_model(example_text: str, manifest: dict[str, Any] | None = None) -> str:
    """Return the Claude settings example with the session-model keys added.

    Adds ``"model"`` (the brief's orchestrator Claude model, else :data:`CLAUDE_ORCHESTRATOR_MODEL_DEFAULT`),
    ``"env": {CLAUDE_SUBAGENT_MODEL_ENV: <the subagents' Claude model, else CLAUDE_AGENT_MODEL_DEFAULT>}`` and
    ``"effortLevel"`` (the orchestrator's effort, default ``medium``; omitted for ``max``, which the setting does not
    take: agentteams #508), keeping any value the example already sets, and a ``_comment`` note. The example stays
    inert until an operator merges it into ``settings.json``.

    Args:
        example_text: The ``settings.hooks.example.json`` text (with or without the sandbox block).
        manifest: The team manifest (its ``agent_runtime``); None means every default.

    Returns:
        The example re-serialized (keys sorted, as the sandbox injector writes it) with the keys added.

    Raises:
        TypeError: ``example_text`` is not a ``str``.
        ValueError: the example is not a JSON object, or its ``env`` is not an object. It is an agentteams-shipped,
            test-covered asset, so this is agentteams' own bug and fails loud, as ``_inject_sandbox_block`` does.
    """
    if not isinstance(example_text, str):
        raise TypeError(f"settings example must be str, not {type(example_text).__name__}")
    try:
        data = json.loads(example_text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"settings.hooks.example.json is not valid JSON; cannot add the session model: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError("settings.hooks.example.json did not parse to a JSON object; cannot add the session model")
    values = session_values(manifest)
    orchestrator_model, subagent_model, level = values["model"], values["subagent_model"], values["effortLevel"]
    data.setdefault("model", orchestrator_model)
    env = data.setdefault("env", {})
    if not isinstance(env, dict):
        raise ValueError("settings.hooks.example.json `env` is not an object; cannot add the session model")
    env.setdefault(CLAUDE_SUBAGENT_MODEL_ENV, subagent_model)
    if level is not None:
        data.setdefault("effortLevel", level)
    comment = data.setdefault("_comment", [])
    if isinstance(comment, list):
        comment.extend(_session_comment(orchestrator_model, subagent_model, level))
    return json.dumps(data, indent=2, sort_keys=True) + "\n"
