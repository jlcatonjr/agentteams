"""agent_runtime.py — the model and reasoning effort each generated agent runs with, from the brief (agentteams #508).

The brief's optional ``agent_runtime`` block sets four values: the orchestrator's model and effort, and every other
agent's (the "subagents") model and effort. Per-agent overrides go under ``agents.<slug>``::

    "agent_runtime": {
      "orchestrator": {"effort": "medium", "model": {"claude": "claude-fable-5-2"}},
      "subagents":    {"effort": "medium", "model": {"claude": "opus", "copilot": "Claude Opus 4.8 (copilot)"}},
      "agents":       {"security": {"effort": "high"}}
    }

* **Effort** is named once on a neutral scale, :data:`NEUTRAL_EFFORTS` (``low``…``max``). Each level maps to the
  provider's level of the same name: "medium" is each provider's own medium, not the same amount of reasoning
  everywhere. ``effort`` may also be an object ``{"default": "medium", "<provider>": "<that provider's level>"}``,
  so a level only one provider offers (Codex's ``ultra``) stays reachable. A level a provider cannot take is refused
  at render with :class:`AgentRuntimeError`; it is never silently changed. The default is ``medium`` for both roles.
* **Model** is an object keyed by provider (a bare string means Claude). Each provider has its own grammar
  (:data:`_MODEL_GRAMMAR`). The brief never names a provider, base URL or profile: endpoint routing stays in session
  configuration, so a brief cannot send a provider's traffic elsewhere. With no model set, the adapters keep their
  1.2 defaults.
* **The orchestrator** is ``write_policy.ORCHESTRATOR_SLUGS``.

Precedence on a render: ``agents.<slug>`` (for the providers it names; any other provider falls through) → the role →
the default. A source file's own ``effort:`` is kept unless the brief sets that agent's effort (:func:`explicit_effort`).
On ``--update``/``--merge`` the ordinary three-way front-matter merge decides: a hand-edited value is kept and
reported. ``model`` stays a capability key there (report-only; operator ruling 2026-11-15).

Where a provider has no per-agent surface for a value, :func:`report_lines` says so: nothing is dropped silently at
render. A provider in :data:`SESSION_INHERITED` (Codex) gets a value only when the brief sets it; otherwise its agents
inherit the session's. What a render cannot see is named in :data:`RUNTIME_CAVEATS`.

Stdlib only.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

#: The neutral effort scale, lowest first.
NEUTRAL_EFFORTS: tuple[str, ...] = ("low", "medium", "high", "xhigh", "max")
#: The default effort for both roles (operator request, agentteams #508).
DEFAULT_EFFORT = "medium"
#: The roles the brief sets.
ROLES: tuple[str, ...] = ("orchestrator", "subagents")

#: Each framework's per-agent effort levels (verified 2026-11-15; ``references`` in the #508 plan). ``None``: the
#: framework has no per-agent effort setting. An empty tuple: any non-empty level is passed through (the provider's
#: levels depend on the model).
PROVIDER_EFFORTS: dict[str, tuple[str, ...] | None] = {
    "claude": ("low", "medium", "high", "xhigh", "max"),       # front matter `effort:`
    "copilot-vscode": (),                                       # `reasoning-effort:` (model-dependent)
    "copilot-cli": None,                                        # no per-agent key; the --effort flag only
    # Codex `model_reasoning_effort`: https://learn.chatgpt.com/docs/config-file/config-reference (read 2026-12-02;
    # developers.openai.com/codex/config-reference redirects there): "Reasoning effort advertised by the selected
    # model, such as low, medium, high, xhigh, max, or ultra. Available levels depend on the model and client."
    # These six are the documented examples, not a closed list (operator ruling R-a keeps all six). The live probe
    # (codex-cli 0.160.1, 2026-12-02) confirmed only low and high.
    "codex": ("low", "medium", "high", "xhigh", "max", "ultra"),
    "goose": None,                                              # no effort setting
    "grok": None,                                               # report-only: keys not in xAI's docs (ruling Q4)
    "agents-md": None,
    "wasm": None,
}
#: Levels Claude Code's ``effortLevel`` setting takes (no ``max``; Claude Code model-config docs, 2026-11-15).
CLAUDE_SESSION_EFFORTS: tuple[str, ...] = ("low", "medium", "high", "xhigh")
#: Frameworks that write a value only when the brief sets it: with none set the key is omitted, so the agent inherits
#: the session's (an omitted Codex key inherits the parent session's model and effort; live probe 2026-12-02).
SESSION_INHERITED: frozenset[str] = frozenset({"codex"})
#: The keys a Codex custom agent may carry from the brief (bl48-55; the S-row reversing "no model keys" for these two
#: only). ``model_provider``, ``profile`` and the approval keys stay unwritten: endpoint routing stays in the session.
CODEX_AGENT_KEYS: tuple[str, ...] = ("model", "model_reasoning_effort")
#: The date of the live probe that showed :data:`CODEX_AGENT_KEYS` take effect on every version in
#: ``_codex_role_gate_emit.CODEX_TESTED_VERSIONS`` (handoff ``results/codex-agent-keys.probe``). Re-probe and
#: update both together.
CODEX_AGENT_KEYS_PROBED = "2026-12-02"

#: A Claude Code ``model:`` value: an alias or model id, optionally with ``[1m]``. The one copy
#: (``_claude_model.is_claude_model_value`` imports it).
CLAUDE_MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*(\[1m\])?$")
#: A front-matter ``effort:`` line (Claude); ``doctor`` and the Claude adapter share it.
EFFORT_LINE_RE = re.compile(r"^effort\s*:\s*(\S+)\s*$", re.MULTILINE)
#: The brief's family key for both Copilot surfaces, in a model or an effort object.
_COPILOT_FAMILY = ("copilot-vscode", "copilot-cli")

#: Model keys the brief may use, and the frameworks each one covers.
MODEL_PROVIDERS: dict[str, tuple[str, ...]] = {
    "claude": ("claude",),
    "copilot": ("copilot-vscode", "copilot-cli"),
    "copilot-vscode": ("copilot-vscode",),
    "copilot-cli": ("copilot-cli",),
    "codex": ("codex",),
    "goose": ("goose",),
    "grok": ("grok",),
}
_MODEL_GRAMMAR: dict[str, re.Pattern[str]] = {
    # Claude: an alias or model id, optionally `[1m]` (the same rule as _claude_model.is_claude_model_value).
    "claude": CLAUDE_MODEL_RE,
    # Copilot: a picker display name such as `Claude Opus 4.8 (copilot)`: printable, no quotes, brackets or commas.
    "copilot": re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._()+-]{0,99}$"),
    # Codex / Goose / Grok: one token. No `/` (a provider path) and no whitespace.
    "token": re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,99}$"),
}
#: Frameworks that write a configured model per agent today. Others report it.
MODEL_WRITTEN: frozenset[str] = frozenset({"claude", "copilot-vscode", "copilot-cli", "codex"})

#: Review-critical governance agents: lowering their effort below the default, or giving them their own model, is
#: warned (the #508 plan, A7; @security condition 2026-11-15). Not ``analyze.GOVERNANCE_AGENTS`` (the whole tier).
REVIEW_CRITICAL_SLUGS: frozenset[str] = frozenset({"security", "adversarial", "conflict-auditor", "code-hygiene"})

#: What a render cannot see, stated by ``doctor``.
RUNTIME_CAVEATS: tuple[str, ...] = (
    "Claude Code lowers a level the model does not support to the highest one it does (for example xhigh runs as "
    "high on Opus 4.6); a render cannot see which model a session picks.",
    "CLAUDE_CODE_EFFORT_LEVEL in the caller's environment outranks every file agentteams writes (confine-run.sh "
    "drops it unless --env-allow names it).",
    "Codex's levels depend on the model (`codex debug models` lists each model's supported_reasoning_levels); a render "
    "cannot see whether the session's or the agent's model takes the level written.",
)


class AgentRuntimeError(ValueError):
    """The brief's ``agent_runtime`` block is malformed, or names a level or model a provider cannot take."""


@dataclass(frozen=True)
class RoleSetting:
    """One role's (or one agent's) settings: an effort per framework and a model per framework.

    Attributes:
        effort: Framework id (or ``"default"``) to effort level.
        model: Framework id to model value.
        effort_explicit: True when the brief set the effort (not the default).
        default_explicit: True when the brief named the framework-neutral level itself (a bare level, or an object's
            ``default``), not only provider-specific ones. A :data:`SESSION_INHERITED` framework takes the default
            only then (operator ruling R-b, 2026-12-02).
    """

    effort: dict[str, str] = field(default_factory=dict)
    model: dict[str, str] = field(default_factory=dict)
    effort_explicit: bool = False
    default_explicit: bool = False


@dataclass(frozen=True)
class AgentRuntime:
    """The normalised ``agent_runtime`` block.

    Attributes:
        roles: ``"orchestrator"`` and ``"subagents"`` to their :class:`RoleSetting`.
        agents: Agent slug to its override.
    """

    roles: dict[str, RoleSetting]
    agents: dict[str, RoleSetting]


def _effort_map(value: object, where: str, *, role: bool = True) -> tuple[dict[str, str], bool]:
    """Return ``{"default"|framework: level}`` from a string or object effort value, and whether it was set.

    A role gets ``default`` (``medium``) when the object omits it; a per-agent override (``role=False``) does not, so a
    provider it does not name falls through to the role. ``copilot`` names both Copilot surfaces.
    """
    if value is None:
        return ({"default": DEFAULT_EFFORT} if role else {}), False
    if isinstance(value, str):
        if value not in NEUTRAL_EFFORTS:
            raise AgentRuntimeError(f"{where}.effort {value!r} is not one of {', '.join(NEUTRAL_EFFORTS)} "
                                    "(use an object to name a level only one provider offers)")
        return {"default": value}, True
    if not isinstance(value, dict) or not value:
        raise AgentRuntimeError(f"{where}.effort must be a level or a non-empty object of provider levels")
    out: dict[str, str] = {}
    for key, level in sorted(value.items(), key=lambda kv: kv[0] != "copilot"):  # the family key first, then specifics
        if key != "default" and key != "copilot" and key not in PROVIDER_EFFORTS:
            raise AgentRuntimeError(f"{where}.effort names unknown provider {key!r}")
        if not isinstance(level, str) or not re.fullmatch(r"[a-z][a-z0-9_-]{0,31}", level):
            raise AgentRuntimeError(f"{where}.effort.{key} must be a lowercase level name")
        if key == "default" and level not in NEUTRAL_EFFORTS:
            raise AgentRuntimeError(f"{where}.effort.default {level!r} is not one of {', '.join(NEUTRAL_EFFORTS)}")
        for fw in (_COPILOT_FAMILY if key == "copilot" else (key,)):
            out[fw] = level
    if role:
        out.setdefault("default", DEFAULT_EFFORT)
    for key, level in out.items():
        if key != "default":
            check_effort(key, level, where=f"{where}.effort.{key}")
    return out, True


def check_effort(framework: str, level: str, *, where: str = "effort") -> None:
    """Refuse a level the framework cannot take.

    Args:
        framework: A framework id.
        level: The level.
        where: Where the value came from, for the message.

    Returns:
        None.

    Raises:
        AgentRuntimeError: The framework lists its levels and this is not one of them.
    """
    levels = PROVIDER_EFFORTS.get(framework)
    if levels and level not in levels:
        raise AgentRuntimeError(f"{where}: {framework} takes {', '.join(levels)}, not {level!r}")


def check_model(key: str, model: object, *, where: str = "model") -> str:
    """Refuse a model value that is not a bare model name in *key*'s grammar.

    Args:
        key: A model key from :data:`MODEL_PROVIDERS` (``claude``, ``copilot``, ``codex``...).
        model: The value.
        where: Where the value came from, for the message.

    Returns:
        The value, unchanged.

    Raises:
        TypeError: *key* is not a string.
        AgentRuntimeError: The value is not a string in the key's grammar (a provider path, URL, quote or newline).
    """
    if not isinstance(key, str):
        raise TypeError(f"{where}: the model key must be a string, not {type(key).__name__}")
    grammar = _MODEL_GRAMMAR["claude" if key == "claude" else "copilot" if key.startswith("copilot") else "token"]
    if not isinstance(model, str) or not grammar.fullmatch(model):
        raise AgentRuntimeError(f"{where}.{key} {model!r} is not a {key} model name (a bare name: no "
                                "provider path, URL, quotes or newline)")
    return model


def _model_map(value: object, where: str) -> dict[str, str]:
    """Return ``{framework: model}`` from a string (Claude) or a provider-keyed object."""
    if value is None:
        return {}
    if isinstance(value, str):
        value = {"claude": value}
    if not isinstance(value, dict):
        raise AgentRuntimeError(f"{where}.model must be a Claude model string or an object keyed by provider")
    out: dict[str, str] = {}
    for key, model in value.items():
        if key not in MODEL_PROVIDERS:
            raise AgentRuntimeError(f"{where}.model names unknown provider {key!r} "
                                    f"(one of {', '.join(MODEL_PROVIDERS)})")
        check_model(key, model, where=f"{where}.model")
        for fw in MODEL_PROVIDERS[key]:
            if key == fw or fw not in out:  # a framework-specific key beats the "copilot" family key
                out[fw] = model
    return out


def _role(value: object, where: str) -> RoleSetting:
    if value is None:
        value = {}
    if not isinstance(value, dict) or set(value) - {"effort", "model"}:
        raise AgentRuntimeError(f"{where} must be an object with only 'effort' and 'model'")
    effort, explicit = _effort_map(value.get("effort"), where)
    return RoleSetting(effort=effort, model=_model_map(value.get("model"), where), effort_explicit=explicit,
                       default_explicit=_names_default(value.get("effort")))


def _names_default(value: object) -> bool:
    """Whether a brief effort value names the framework-neutral level (a bare level or an object's ``default``)."""
    return isinstance(value, str) or (isinstance(value, dict) and "default" in value)


def parse(description: dict[str, Any]) -> AgentRuntime:
    """Normalise the brief's ``agent_runtime`` block (absent means every default).

    Args:
        description: The project brief.

    Returns:
        The :class:`AgentRuntime`.

    Raises:
        AgentRuntimeError: The block is malformed or names a value a provider cannot take.
    """
    block = description.get("agent_runtime")
    if block is None:
        block = {}
    if not isinstance(block, dict) or set(block) - {"orchestrator", "subagents", "agents"}:
        raise AgentRuntimeError("agent_runtime must be an object with only 'orchestrator', 'subagents' and 'agents'")
    roles = {role: _role(block.get(role), f"agent_runtime.{role}") for role in ROLES}
    agents_raw = block.get("agents") or {}
    if not isinstance(agents_raw, dict):
        raise AgentRuntimeError("agent_runtime.agents must be an object keyed by agent slug")
    agents: dict[str, RoleSetting] = {}
    for slug, value in agents_raw.items():
        if not isinstance(slug, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", slug):
            raise AgentRuntimeError(f"agent_runtime.agents key {slug!r} is not an agent slug")
        where = f"agent_runtime.agents.{slug}"
        if not isinstance(value, dict) or set(value) - {"effort", "model"}:
            raise AgentRuntimeError(f"{where} must be an object with only 'effort' and 'model'")
        effort, explicit = _effort_map(value.get("effort"), where, role=False)
        agents[slug] = RoleSetting(effort=effort, model=_model_map(value.get("model"), where), effort_explicit=explicit,
                                   default_explicit=_names_default(value.get("effort")))
    return AgentRuntime(roles=roles, agents=agents)


def to_manifest(runtime: AgentRuntime) -> dict[str, Any]:
    """Return the manifest record for *runtime* (plain JSON).

    Args:
        runtime: The parsed block.

    Returns:
        ``{"roles": {...}, "agents": {...}}`` with ``effort``, ``model``, ``effort_explicit`` and
        ``default_explicit`` per entry.

    Raises:
        Nothing.
    """
    def one(s: RoleSetting) -> dict[str, Any]:
        return {"effort": dict(s.effort), "model": dict(s.model), "effort_explicit": s.effort_explicit,
                "default_explicit": s.default_explicit}

    return {"roles": {k: one(v) for k, v in runtime.roles.items()},
            "agents": {k: one(v) for k, v in sorted(runtime.agents.items())}}


def from_manifest(manifest: dict[str, Any]) -> AgentRuntime:
    """Rebuild the :class:`AgentRuntime` a manifest carries (every default when it carries none).

    Every value is validated again (the grammar and level checks :func:`parse` applies), so a manifest that did not come
    from :func:`to_manifest` cannot pass an unchecked value into a generated file.

    Args:
        manifest: The team manifest.

    Returns:
        The runtime.

    Raises:
        AgentRuntimeError: The record is present but malformed, or a value fails its check.
    """
    rec = manifest.get("agent_runtime")
    if rec is None:
        return parse({})
    if not isinstance(rec, dict) or set(rec) - {"roles", "agents"}:
        raise AgentRuntimeError("manifest agent_runtime is malformed")

    def one(d: object, where: str, role: bool) -> RoleSetting:
        if not isinstance(d, dict) or set(d) - {"effort", "model", "effort_explicit", "default_explicit"}:
            raise AgentRuntimeError(f"manifest {where} is malformed")
        effort, model = d.get("effort") or {}, d.get("model") or {}
        if not isinstance(effort, dict) or not isinstance(model, dict):
            raise AgentRuntimeError(f"manifest {where} is malformed")
        if effort:
            _effort_map(effort, where, role=role)          # raises on a bad level
        elif role:
            effort = {"default": DEFAULT_EFFORT}
        for fw, value in model.items():
            key = "claude" if fw == "claude" else "copilot" if fw.startswith("copilot") else fw
            _model_map({key: value}, where)                # raises on a bad provider or model
        return RoleSetting(effort=dict(effort), model=dict(model), effort_explicit=d.get("effort_explicit") is True,
                           default_explicit=d.get("default_explicit") is True)  # absent (older record): inherit

    roles, agents = rec.get("roles", {}), rec.get("agents", {})
    if not isinstance(roles, dict) or not isinstance(agents, dict):
        raise AgentRuntimeError("manifest agent_runtime is malformed")
    return AgentRuntime(roles={r: one(roles.get(r, {}), f"agent_runtime.{r}", True) for r in ROLES},
                        agents={str(k): one(v, f"agent_runtime.agents.{k}", False) for k, v in agents.items()})


def role_of(slug: str) -> str:
    """Return ``"orchestrator"`` for the orchestrator slugs, else ``"subagents"``.

    Args:
        slug: An agent slug.

    Returns:
        The role name.

    Raises:
        Nothing.
    """
    from agentteams.write_policy import ORCHESTRATOR_SLUGS

    return "orchestrator" if slug in ORCHESTRATOR_SLUGS else "subagents"


def _pick(effort: dict[str, str], framework: str) -> str | None:
    return effort.get(framework) or effort.get("default")


def effort_for(runtime: AgentRuntime, slug: str, framework: str) -> str | None:
    """Return the effort level to write for *slug* on *framework*, or None when the framework writes none.

    Args:
        runtime: The parsed block.
        slug: The agent slug.
        framework: The framework id.

    Returns:
        The level, or None (also for a :data:`SESSION_INHERITED` framework when the brief names no effort for *slug*
        on it: :func:`names_effort`).

    Raises:
        AgentRuntimeError: The resolved level is one the framework cannot take.
    """
    if PROVIDER_EFFORTS.get(framework) is None:
        return None
    if framework in SESSION_INHERITED and not names_effort(runtime, slug, framework):
        return None
    override = runtime.agents.get(slug)
    level = (_pick(override.effort, framework) if override is not None else None) \
        or _pick(runtime.roles[role_of(slug)].effort, framework)
    if level is not None:
        check_effort(framework, level, where=f"effort for {slug}")
    return level


def names_effort(runtime: AgentRuntime, slug: str, framework: str) -> bool:
    """Whether the brief names an effort for *slug* that reaches *framework*: its own key or the neutral level.

    Stricter than :func:`explicit_effort`: a role effort set only for another provider (``{"claude": "high"}``) does
    not count, so a :data:`SESSION_INHERITED` framework keeps the session's level (operator ruling R-b, 2026-12-02).

    Args:
        runtime: The parsed block.
        slug: The agent slug.
        framework: The framework id.

    Returns:
        True when the agent's override or its role names *framework* or the framework-neutral level.

    Raises:
        Nothing.
    """
    override = runtime.agents.get(slug)
    if override is not None and (framework in override.effort or override.default_explicit):
        return True
    role = runtime.roles[role_of(slug)]
    return framework in role.effort or role.default_explicit


def explicit_effort(runtime: AgentRuntime, slug: str, framework: str = "claude") -> bool:
    """Whether the brief set *slug*'s effort on *framework* itself (its override or its role), not the default.

    Used at render: a source file's own ``effort:`` line gives way only to an explicit setting. (``--update`` does not
    use this; the three-way front-matter merge decides there.)

    Args:
        runtime: The parsed block.
        slug: The agent slug.
        framework: The framework id.

    Returns:
        True when the brief sets this agent's effort for this framework.

    Raises:
        Nothing.
    """
    override = runtime.agents.get(slug)
    if override is not None and _pick(override.effort, framework) is not None:
        return True
    return runtime.roles[role_of(slug)].effort_explicit


def model_for(runtime: AgentRuntime, slug: str, framework: str) -> str | None:
    """Return the configured model for *slug* on *framework*, or None (the adapter keeps its default).

    Args:
        runtime: The parsed block.
        slug: The agent slug.
        framework: The framework id.

    Returns:
        The model value, or None.

    Raises:
        Nothing.
    """
    override = runtime.agents.get(slug)
    if override is not None and framework in override.model:
        return override.model[framework]
    return runtime.roles[role_of(slug)].model.get(framework)


def session_effort(runtime: AgentRuntime, framework: str) -> str | None:
    """Return the session-level effort to write for *framework* (Claude's ``effortLevel``), or None.

    The orchestrator role's effort is the session's. Claude's ``effortLevel`` takes no ``max``, so ``max`` gives None
    here and :func:`report_lines` says why.

    Args:
        runtime: The parsed block.
        framework: The framework id.

    Returns:
        The level, or None.

    Raises:
        Nothing.
    """
    if framework != "claude":
        return None
    level = _pick(runtime.roles["orchestrator"].effort, "claude")
    return level if level in CLAUDE_SESSION_EFFORTS else None


def report_lines(runtime: AgentRuntime, framework: str, slugs: list[str] | None = None) -> list[str]:
    """Return one line per value this framework does not write, and per governance-role lowering.

    Args:
        runtime: The parsed block.
        framework: The framework id being rendered.
        slugs: The team's agent slugs (for the governance check); None skips it.

    Returns:
        Human-readable lines (empty when every value is written).

    Raises:
        Nothing.
    """
    lines: list[str] = []
    if PROVIDER_EFFORTS.get(framework) is None:
        why = {
            "copilot-cli": "Copilot CLI agent files take no effort key; pass --effort when starting a session",
            "goose": "Goose has no effort setting",
            "grok": "not written: Grok's effort key is not in xAI's docs (operator ruling 2026-11-15)",
        }.get(framework, f"{framework} has no effort setting")
        levels = sorted({_pick(runtime.roles[r].effort, framework) or "" for r in ROLES} - {""})
        lines.append(f"agent runtime: effort ({'/'.join(levels)}) is not written for {framework}: {why}.")
    if framework == "claude" and _pick(runtime.roles["orchestrator"].effort, "claude") == "max":
        lines.append("agent runtime: orchestrator effort max is written to the orchestrator agent file only; Claude "
                     "Code's effortLevel setting takes no max, so a main session not started as that agent runs at "
                     "its own level (start it with --effort max or /effort max).")
    configured = {fw for s in [*runtime.roles.values(), *runtime.agents.values()] for fw in s.model}
    if framework in configured and framework not in MODEL_WRITTEN:
        why = {"goose": "Goose takes its model from session config (--goose-model); a recipe model would need a "
                        "provider from the brief",
               "grok": "Grok's model key is not in xAI's docs (operator ruling 2026-11-15)"}.get(framework, "")
        lines.append(f"agent runtime: the configured {framework} model is not written: {why}.")
    if framework == "codex" and slugs:  # R1 (@security, bl48-55): name every Codex value written
        written: dict[str, list[str]] = {}
        for slug in sorted(slugs):
            keys = _codex_keys(runtime, slug)
            if keys:
                written.setdefault(", ".join(f"{k} {v!r}" for k, v in keys.items()), []).append(slug)
        lines += [f"agent runtime: codex writes {what} for {', '.join(names)}." for what, names in written.items()]
    if slugs:
        floor = NEUTRAL_EFFORTS.index(DEFAULT_EFFORT)
        for slug in sorted(REVIEW_CRITICAL_SLUGS & set(slugs)):
            if PROVIDER_EFFORTS.get(framework) is not None:
                level = effort_for(runtime, slug, framework)
                if level is not None and (level not in NEUTRAL_EFFORTS or NEUTRAL_EFFORTS.index(level) < floor):
                    # A provider-only level (e.g. VS Code `minimal`) cannot be ranked, so it is warned too.
                    lines.append(f"agent runtime: WARNING: @{slug} (review-critical governance) runs at effort {level}, "
                                 f"not a neutral level at or above the default {DEFAULT_EFFORT}.")
            if framework in MODEL_WRITTEN:
                model = model_for(runtime, slug, framework)
                if model is not None:
                    lines.append(f"agent runtime: WARNING: @{slug} (review-critical governance) runs on a configured "
                                 f"model {model!r}, not the adapter default.")
    return lines


def codex_agent_keys(manifest: dict[str, Any], slug: str) -> dict[str, str]:
    """Return the :data:`CODEX_AGENT_KEYS` the brief sets for *slug*; a key it does not set is left out (session's).

    Args:
        manifest: The team manifest (its ``agent_runtime`` record).
        slug: The agent slug. ``team-builder`` gets none: it is a meta-agent, not a team role.

    Returns:
        ``{"model": ..., "model_reasoning_effort": ...}``, either or both absent.

    Raises:
        AgentRuntimeError: The manifest record is malformed or names a level Codex cannot take.
    """
    return _codex_keys(from_manifest(manifest), slug)


def _codex_keys(runtime: AgentRuntime, slug: str) -> dict[str, str]:
    """:func:`codex_agent_keys` from a parsed runtime (shared with :func:`report_lines`)."""
    if slug == "team-builder":
        return {}
    values = (model_for(runtime, slug, "codex"), effort_for(runtime, slug, "codex"))
    return {k: v for k, v in zip(CODEX_AGENT_KEYS, values) if v is not None}


def check_codex_agent_keys(keys: dict[str, str], where: str) -> dict[str, str]:
    """Refuse any key outside :data:`CODEX_AGENT_KEYS` (``model_provider`` included) and any value Codex cannot take.

    Args:
        keys: The keys about to be written into a Codex custom agent.
        where: The agent name, for the message.

    Returns:
        *keys*, unchanged.

    Raises:
        TypeError: *keys* is not a dict, or a key or value in it is not a string.
        AgentRuntimeError: Another key, a model that is not one bare token, or a level not in ``PROVIDER_EFFORTS``.
    """
    if not isinstance(keys, dict):
        raise TypeError(f"{where}: Codex agent keys must be a dict, not {type(keys).__name__}")
    for key, value in keys.items():
        if not isinstance(key, str) or not isinstance(value, str):
            raise TypeError(f"{where}: Codex agent key {key!r} and its value must be strings")
        if key == "model":
            check_model("codex", value, where=f"{where}: model")
        elif key == "model_reasoning_effort":
            check_effort("codex", value, where=f"{where}: model_reasoning_effort")
        else:
            raise AgentRuntimeError(f"{where}: a Codex custom agent takes only {', '.join(CODEX_AGENT_KEYS)} from "
                                    f"the brief, not {key!r}")
    return keys


def print_report(manifest: dict[str, Any], framework: str) -> None:
    """Print :func:`report_lines` for a render to stderr (``emit.print_summary`` calls it).

    Args:
        manifest: The team manifest.
        framework: The framework id.

    Returns:
        None.

    Raises:
        AgentRuntimeError: The manifest record is malformed.
    """
    import sys

    for line in report_lines(from_manifest(manifest), framework, list(manifest.get("agent_slug_list") or [])):
        print(f"  !  {line}", file=sys.stderr)


__all__ = [
    "AgentRuntime", "AgentRuntimeError", "CLAUDE_MODEL_RE", "CLAUDE_SESSION_EFFORTS", "CODEX_AGENT_KEYS",
    "CODEX_AGENT_KEYS_PROBED", "DEFAULT_EFFORT", "EFFORT_LINE_RE", "MODEL_PROVIDERS", "MODEL_WRITTEN",
    "NEUTRAL_EFFORTS", "PROVIDER_EFFORTS", "REVIEW_CRITICAL_SLUGS", "ROLES", "RUNTIME_CAVEATS", "RoleSetting",
    "SESSION_INHERITED", "check_codex_agent_keys", "check_effort", "check_model", "codex_agent_keys", "effort_for",
    "explicit_effort", "from_manifest", "model_for", "names_effort", "parse", "print_report", "report_lines", "role_of",
    "session_effort", "to_manifest",
]
