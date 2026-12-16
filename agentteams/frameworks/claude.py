"""
claude.py — Framework adapter for Claude Code sub-agents.

Agent files:  .claude/agents/<slug>.md  (Claude Code sub-agent format)
Instructions: CLAUDE.md (merged with agents for smaller teams)
Format:       Claude Code front matter (name, description, tools) + Markdown body
Handoffs:     Inline handoffs removed from prompt body and not written elsewhere
              (``none`` delivery; references/runtime-handoffs.json was retired)

Claude Code sub-agent front matter specification
-------------------------------------------------
Source: https://docs.anthropic.com/en/docs/claude-code/sub-agents

Recognised front matter keys (all optional, but name + description are strongly recommended):
  name:          Display name shown in the agent picker
  description:   When/how to invoke this agent (used for automatic routing)
  tools:         Comma-separated list of Claude tool names the agent may use
                 (Bash, Read, Write, Edit, MultiEdit, Glob, Grep, LS,
                  WebFetch, WebSearch, TodoRead, TodoWrite), optionally with a
                  parenthesised command scope, e.g. Bash(git diff:*).
                 OMITTING THIS KEY INHERITS EVERY TOOL. `allowed-tools` is the
                 slash-command key and is ignored here — emitting it was finding
                 F-1 of the 2026-08-06 constitutional audit.
  disallowedTools: Comma-separated deny list, subtracted from the inherited pool
  model:         Claude model alias or id (e.g. opus, claude-fable-5-2). Rendered
                 teams default to `claude-fable-5-2` for the orchestrator and `opus` for every other
                 agent (see _claude_model.py)

VS Code Copilot keys (user-invocable:, agents:) are NOT recognised by Claude Code and
must NOT be passed through. `tools:` IS recognised, but its VALUE FORMAT differs: copilot
writes an inline quoted list, Claude a bare comma-separated scalar.

External retrieval note: `WebSearch`/`WebFetch` appear in the list above because Claude
Code recognises them, NOT because this adapter grants them — no vocabulary token maps to
either. Generated teams reach the web through the `retrieval` token, which grants a scoped
Bash permission for this package's own research CLI. That is a deliberate standing
constraint, not an oversight; see references/retrieval-transport-policy.md.
"""

from __future__ import annotations

import json
import os
import re
import sys
import warnings
from pathlib import Path
from typing import Any

from ._claude_wiring_check import gate_warnings
from ._claude_wiring_check import verify_emitted_sandbox_merged as _verify_emitted_sandbox_merged
from .base import FrameworkAdapter, inject_skill_front_matter, skill_description
from ._sandbox_emit import (  # re-exported so existing importers keep resolving these from claude
    _DEFAULT_PROTECTED_READ_PATHS,
    _READ_EXCLUSION_ABSPATH_COMMENT_LINES,
    _READ_EXCLUSION_COMMENT_LINES,
    _SANDBOX_COMMENT_LINES,
    VERIFY_KEY_STORE_SENTINEL_REL,
    VERIFY_KEY_STORE_SENTINEL_TEXT,
    _build_sandbox_block,
    _exclusive_read_deny_paths,
    _inject_sandbox_block,
    _sandbox_feature_enabled,
    sibling_deny_dirs,
)
from ._control_plane_protect import control_plane_for, gate_policy_protect_paths, substrate_protect_paths
from . import _wasm_wiring
from ._sandbox_drift import verify_control_plane_merged  # noqa: F401  (re-export: P13 reads it from here)
from ._prompt_root_protect import prompt_roots_enabled
from ._write_roots import project_root_of
from ._claude_model import (  # noqa: F401  (constants re-exported for importers of claude)
    CLAUDE_AGENT_MODEL_DEFAULT,
    CLAUDE_ORCHESTRATOR_MODEL_DEFAULT,
    _claude_runtime,
    inject_session_model,
    resolve_claude_model as _resolve_claude_model,
)
from agentteams.yaml_frontmatter import FRONT_MATTER_MODEL_LINE_RE, parse_yaml_front_matter as _parse_yaml_front_matter


# ---------------------------------------------------------------------------
# Claude Code front matter constants
# ---------------------------------------------------------------------------

#: The front-matter key Claude Code actually reads as a subagent capability limit.
#: NOT ``allowed-tools`` — that key belongs to slash commands and is ignored in a subagent
#: file, which silently granted every generated agent the full tool pool until 2026-08-06.
CLAUDE_CAPABILITY_KEY = "tools"

#: The superseded key. Retained as a named constant so the detectors that must still
#: RECOGNISE it (framework detection, front-matter migration) share one definition with
#: the emitter that no longer WRITES it.
CLAUDE_LEGACY_CAPABILITY_KEY = "allowed-tools"

#: DELIBERATE narrow-by-default (C1, decided 2026-08-15 —
#: references/claude-agent-infrastructure-expert.md): current upstream docs
#: state that omitting `tools:` entirely grants inheritance of every tool
#: available to sub-agents. This fallback default is applied only on the
#: no-front-matter / no-tools-block / empty-mapping paths in
#: `_map_allowed_tools` below — never on a normal render with a real tools
#: vocabulary — and intentionally stays narrower than upstream's inherit-all
#: semantics: a fallback path is exactly where a silent capability grant is
#: least likely to be reviewed, and this project's own C-3 ("capability
#: declarations are binding, widening one is privileged") favors the
#: conservative reading when the source data gives no explicit signal.
#:
#: Read-only since IM item 42 (G-04-9). It was ``Bash, Read, Write, Edit``, which gave write access and an
#: unrestricted shell to exactly the agent nobody scoped. ``_map_allowed_tools`` warns, naming the agent, whenever
#: it falls back, so a hand-written agent that needs more declares it.
_CLAUDE_DEFAULT_ALLOWED_TOOLS = "Read, Grep, Glob"

# The command the `retrieval` token grants, and nothing else. Scoped `Bash(<prefix>:*)` rather
# than bare `Bash`: an agent that needs to look something up on the web should not thereby gain
# arbitrary shell execution. See references/retrieval-transport-policy.md for why retrieval is
# CLI-mediated here rather than delivered through WebSearch/WebFetch or an MCP server.
#
# Honest limitation: whether a given Claude Code version honours the scoped `Bash(...)` form
# inside SUB-AGENT front matter (as opposed to slash-command front matter, where it is
# long-established) is not verifiable from inside this repository, and this project already
# tracks exactly that class of upstream drift in `agentteams/framework_research.py`. If a host
# were to ignore the parenthesised scope, it would read the entry as plain `Bash` and grant MORE
# than intended. That is why `retrieval` is NOT added to any read-only auditor's tool list: the
# blast radius of the uncertainty is bounded to agents that were already going to hold `execute`
# or that a template author opted in deliberately.
_RETRIEVAL_CLI_SCOPE = "Bash(python -m agentteams.research:*)"

# VS Code Copilot tool → Claude Code `tools:` names. Per-agent scoping matters:
# read-only governance/audit agents (tools: ['read','search']) must NOT receive
# Bash/Write/Edit, or their template-declared read-only invariant becomes false
# in generated Claude teams (least-privilege regression).
_VSCODE_TO_CLAUDE_TOOLS: dict[str, tuple[str, ...]] = {
    "read": ("Read",),
    "search": ("Grep", "Glob"),
    "edit": ("Edit", "Write"),
    "execute": ("Bash",),
    "todo": ("TodoWrite",),
    "agent": ("Task",),
    "retrieval": (_RETRIEVAL_CLI_SCOPE,),
}

# Required keys for a well-formed Claude Code sub-agent front matter block
_CLAUDE_REQUIRED_KEYS = {"name", "description"}


class ClaudeAdapter(FrameworkAdapter):

    @property
    def framework_id(self) -> str:
        return "claude"

    def render_agent_file(self, content: str, agent_slug: str, manifest: dict[str, Any]) -> str:
        """Produce a Claude Code sub-agent file from VS Code Copilot template content.

        Transformation steps:
        1. Extract name, description, and optional Claude-specific keys
           (model, disallowedTools, permissionMode) from the YAML front matter
           (if present).
        2. Map the per-agent tool scope BEFORE the front matter is stripped.
        3. Strip the VS Code YAML front matter entirely (keys are incompatible).
        4. Strip handoffs sections (Claude Code does not support them).
        5. Prepend a Claude Code-compatible front matter block, including the
           optional keys captured in step 1 (A.5).
        """
        name, description = _extract_name_description(content, agent_slug, manifest)
        # Map the per-agent tool scope BEFORE the VS Code front matter is stripped.
        allowed_tools = _map_allowed_tools(content, agent_slug)
        mcp_block = None
        grant = _runner_grant(agent_slug, manifest)
        if grant is not None:
            # R6: a granted agent writes and executes only through agentteams_runner: its exact tool names join
            # the narrowed read tools, and the server is defined inline, scoped to this subagent alone.
            from agentteams import runner_mcp

            allowed_tools = ", ".join([allowed_tools, *runner_mcp.tool_names(grant["tools"])])
            mcp_block = runner_mcp.claude_block(agent_slug, grant["tools"], "staged",
                                                runner_mcp.interpreter())
        from agentteams.wasm_enforcement import wiring_tools  # P13: the pre-narrowing tools decide eligibility

        wasm_args = _wasm_wiring.wasm_agent_entry(manifest, "claude", agent_slug,
                                                  wiring_tools(manifest, agent_slug, allowed_tools.split(", ")))
        if wasm_args is not None:
            # P11: an eligible agent's own agentteams_wasm copy (its grant in the launch flags), after the runner.
            from agentteams import wasm_mcp

            allowed_tools = ", ".join([allowed_tools, *wasm_mcp.tool_names()])
            mcp_block = (mcp_block or "mcpServers:\n") + wasm_mcp.claude_entry(wasm_args, wasm_mcp.interpreter())
        # A.5: Extract optional Claude-specific keys before stripping front matter.
        model, disallowed_tools, permission_mode = _extract_claude_optional_keys(content)
        model, effort = _claude_runtime(content, _resolve_claude_model(content, model, agent_slug), agent_slug, manifest)
        content = self._strip_yaml_front_matter(content)
        content = self._strip_handoffs_section(content)
        content = _inject_claude_front_matter(
            content, name, description, allowed_tools,
            model=model, effort=effort,
            disallowed_tools=disallowed_tools,
            permission_mode=permission_mode,
            mcp_block=mcp_block,
        )
        return content.strip() + "\n"

    def render_instructions_file(self, content: str, manifest: dict[str, Any]) -> str:
        return content

    def render_builder_file(self, content: str, manifest: dict[str, Any]) -> str:
        """Keep the Claude-shaped team-builder as is, mapping a canonical ``tools: [...]`` line to Claude names.

        The Claude builder template declares a canonical ``tools: [...]`` list (it used the retired
        ``allowed-tools`` key until IM item 02), which is mapped here to Claude names. Under ``write_policy: "orchestrator-only"``, narrowing replaces that grant with a
        canonical flow list (``tools: ['read', 'search']``). Claude Code can't launch a sub-agent whose tool
        names don't resolve, so the list is mapped like an agent file's (``Read, Grep, Glob``). Reported from
        mathAgents' P5 render (2026-10-07).

        A ``model:`` Claude cannot read (a converted Copilot builder's list form) becomes the agent default, like
        an agent file's (``_claude_model.resolve_claude_model``); a valid Claude model and an absent key are kept.

        Args:
            content: The rendered builder file.
            manifest: The team manifest (unused).

        Returns:
            The builder, with a canonical front-matter ``tools`` line mapped to Claude tool names and any
            unreadable ``model:`` replaced by the Claude default.

        Raises:
            ValueError: The builder has no front matter, or front matter with no ``tools:`` or ``allowed-tools:``
                key. Claude would give such a sub-agent every tool, so it fails closed, as Grok's builder does
                (IM item 42, @security).
        """
        yaml_text, body = _parse_yaml_front_matter(content)
        if yaml_text is None or not _BUILDER_SCOPE_KEY_RE.search(yaml_text):
            raise ValueError(
                "the Claude team-builder needs front matter with a `tools:` line; without one Claude gives it every "
                "tool (fail closed)")
        head = content[: len(content) - len(body)]  # the parser's own front-matter span: never touch the body
        source_model = _extract_claude_optional_keys(content)[0]
        model = _resolve_claude_model(content, source_model, "team-builder")
        if model is not None and model != source_model:
            head = FRONT_MATTER_MODEL_LINE_RE.sub(f"model: {model}\n", head, count=1)
        if _YAML_TOOLS_RE.search(yaml_text):
            head = _YAML_TOOLS_RE.sub(f"{CLAUDE_CAPABILITY_KEY}: {_map_allowed_tools(content, 'team-builder')}", head, count=1)
        return head + body

    def render_skill_file(self, content: str, slug: str, manifest: dict[str, Any]) -> str:
        """Produce a Claude Code skill file from an operational tool-doc body.

        Tool docs are authored without front matter (so the Copilot target can
        reuse them verbatim as reference docs). For Claude we strip any stray
        front matter / handoffs and prepend a minimal skill front matter block
        (name + description) — the same shape as the recall and todo-from-plan
        skills.

        This renders the *body* only. The caller writes it to
        ``.claude/skills/<slug>/SKILL.md``: Claude Code discovers a project
        skill only as a directory containing ``SKILL.md``, and the directory
        name — not the ``name:`` key — is the invocable command name.
        See https://code.claude.com/docs/en/skills.md.
        """
        return self._render_markdown_skill(content, slug, manifest)

    def has_skill_concept(self) -> bool:
        return True

    def tool_doc_rel_path(self, slug: str) -> str:
        # Directory-per-skill: Claude Code loads only `<name>/SKILL.md`.
        return f"skills/{slug}/SKILL.md"

    def framework_root_prefix(self) -> str:
        return ".claude"

    def get_file_extension(self, file_type: str) -> str:
        return ".md"

    def supports_handoffs(self) -> bool:
        return False

    def required_front_matter_keys(self) -> tuple[str, ...]:
        """Claude subagent headers require `tools`; `model` is optional here (copilot-vscode requires both).

        The key is `tools` and not `allowed-tools`: Claude Code's subagent front-matter
        schema defines `name`, `description`, `tools`, `disallowedTools`, `model` and
        `permissionMode`, and documents that omitting `tools` makes the subagent "inherit
        every tool available to subagents". `allowed-tools` is the *slash-command* key and
        is silently ignored in a subagent file — so emitting it declared a capability limit
        that the runtime never applied, which is a C-3 violation rather than a cosmetic
        naming choice. See references/plans/constitutional-redteam-audit-2026-08-06.report.md
        finding F-1.
        """
        return ("name", "description", "tools")

    def guard_rendered_files(
        self, rendered_files: list[tuple[str, str]], output_dir: Path
    ) -> tuple[list[tuple[str, str]], list[str]]:
        """Leave an operator's ``.claude/hooks/.gitignore`` alone, and then emit no interpreter pin.

        See :func:`guard_gate_pin_files`.

        Args:
            rendered_files: ``(rel_path, content)`` pairs relative to *output_dir*.
            output_dir: The agents output directory.

        Returns:
            ``(kept_files, notices)``.
        """
        kept, notices = super().guard_rendered_files(rendered_files, output_dir)
        kept, pin_notices = guard_gate_pin_files(list(kept), output_dir)
        return kept, [*notices, *pin_notices]

    def handoff_delivery_mode(self) -> str:
        """Return ``"none"``: no runtime reads the sidecar, so handoffs are dropped from the render."""
        return "none"

    def extra_output_files(self, manifest: dict[str, Any]) -> list[tuple[str, str]]:
        """Ship the constitutional PreToolUse hook with every generated Claude team.

        The hook is what gives C-5 any reach over agent tool calls: without it, the
        destructive-action gate guards four CLI entry points and an agent using ``Write`` or
        ``Bash`` never touches it (2026-08-06 audit, probe E3).

        Two files, landing outside the agents dir (``../`` → ``.claude/``):

        * ``hooks/constitutional-gate.py`` — the hook itself, executable content;
        * ``settings.hooks.example.json`` — the block an operator merges into their own
          ``settings.json``, with the session ``model`` and ``env.CLAUDE_CODE_SUBAGENT_MODEL``
          (:func:`~agentteams.frameworks._claude_model.inject_session_model`).

        **The settings file is deliberately NOT written.** That is the standing convention in
        ``hooks_emit.py`` and it is right: clobbering an operator's config is a worse failure
        than an unwired hook. It does mean the hook arrives inert until someone wires it, which
        is stated in the example's own comment block rather than left to be discovered.

        When the ``claude:sandbox`` host feature is active, the emitted settings example also
        carries a ``sandbox`` block (workspace write-confinement). It follows the SAME
        inert-until-merged convention — the operator must merge it into their own
        ``settings.json`` for the OS-level boundary to take effect. See
        :func:`_inject_sandbox_block`.

        A team that has ``work-summarizer`` also gets the optional work-summary Stop hook
        (``hooks/work-summary-stop.py``) with its OWN example, ``settings.worksummary.example.json``,
        so that wiring the gate never switches it on. See ``_work_summary_hook_emit``.
        A team with ``devops-bloat`` gets the optional gate firing counter likewise (``_gate_firing_hook_emit``).

        Args:
            manifest: The team manifest. ``host_features`` gates the sandbox block;
                ``workspace_write_roots`` (optional) overrides the confined roots.

        Returns:
            List of ``(relative_path, content)`` tuples for the emit phase to write.
        """
        # Framework-neutral baseline first (the Linux confinement launcher on linux); the
        # constitutional hook below is Claude-specific and layered on top.
        files = super().extra_output_files(manifest)
        from agentteams.frameworks._work_summary_hook_emit import work_summary_hook_files

        # Optional and separate from the gate: its own example file, inert until merged.
        files.extend(work_summary_hook_files(manifest))
        from agentteams.frameworks._knowledge_hook_emit import optional_hook_files

        files.extend(optional_hook_files(manifest))  # gate firing counter, knowledge-refresh Stop hook: each optional
        hook = _read_template_asset("hooks/constitutional-gate.py")
        example = _read_template_asset("hooks/settings.hooks.example.json")
        if not hook:
            return files
        files.append(("../hooks/constitutional-gate.py", render_gate(hook, manifest)))
        files.extend(gate_interpreter_pin_files("../hooks"))
        from agentteams import runner_mcp  # R6: granted agents launch the installed agentteams_runner server

        files.extend(runner_mcp.install_files(manifest))
        if example:
            if _sandbox_feature_enabled(manifest):
                example = _inject_sandbox_block(
                    example,
                    manifest.get("workspace_write_roots") or None,
                    _exclusive_read_deny_paths(manifest),
                    deny_read_resolved_abspath=bool(
                        manifest.get("resolve_deny_read_abspath")
                    ),
                    # Present sibling teams, computed by the CLI (transient; never from input).
                    sibling_deny_dirs=sibling_deny_dirs(manifest),
                    project_root=project_root_of(manifest),  # transient, CLI-set (never input)
                    protect_prompt_roots=prompt_roots_enabled(manifest),  # #8 phase 2, opt-in
                    protect_ledger=manifest.get("write_policy") == "orchestrator-only",  # P4a
                    control_plane_protect=control_plane_for(manifest),  # METAPLAN R1: protect_ledger or wasm
                    # P20 D5: the projected floor alone; #456: the gate, its pin and a recorded policy file.
                    substrate_protect=substrate_protect_paths(manifest) + gate_policy_protect_paths(manifest),
                )
                # The denyWrite names the verify-key store DIRECTORY (bwrap cannot start on a
                # missing deny path). Its frozen sentinel is emitted for every team by
                # FrameworkAdapter.extra_output_files (super() above), so a deny never ships
                # without it. The old "sentinel only with the deny" rule is superseded
                # (2026-09-30): the sentinel reads like an empty store.
            files.append(("../settings.hooks.example.json", inject_session_model(example, manifest)))
        return files

    def get_agents_dir(self, project_path: Path) -> Path:
        return project_path / ".claude" / "agents"

    def vscode_tasks_rel_path(self) -> str | None:
        return "../../.vscode/tasks.json"

    def finalize_output_path(self, rel_path: str, file_type: str) -> str:
        """Map generic planned paths to Claude-native file names/locations."""
        if file_type == "instructions" and rel_path.endswith("copilot-instructions.md"):
            return "../CLAUDE.md"
        return super().finalize_output_path(rel_path, file_type)



def _read_template_asset(rel_path: str) -> str:
    """Return a shipped template asset's text, or "" when it is absent.

    Absent rather than raising: a source checkout missing an optional asset should degrade to
    "no hook emitted" rather than break generation. The consequence — a team that silently gets
    no hook — is covered by tests/test_constitutional_gate_hook.py asserting the asset exists.
    """
    asset = Path(__file__).resolve().parents[1] / "templates" / "universal" / rel_path
    try:
        return asset.read_text(encoding="utf-8")
    except OSError:
        return ""


#: Basename of the interpreter pin the constitutional gate reads beside itself (1.0 must-fix).
GATE_PIN_NAME = "agentteams-python"
#: The ignore file emitted beside the pin. Its first line carries the owned marker so the Grok guard
#: (which never overwrites an unmarked file) can tell it is agentteams'.
GATE_PIN_GITIGNORE = (
    "# agentteams-managed: the constitutional gate's interpreter pin is a machine-specific path\n"
    "# (Rule S-8), so it is never committed. Regenerated by agentteams on every render.\n"
    f"/{GATE_PIN_NAME}\n"
)


def gate_interpreter_pin_files(hooks_rel: str) -> list[tuple[str, str]]:
    """Return the interpreter pin and its ignore file for a constitutional-gate copy in *hooks_rel*.

    The harness runs the gate as plain ``python3``; when that interpreter cannot import agentteams,
    the gate re-executes itself under the interpreter named in ``agentteams-python`` beside it. The
    pin is the absolute ``sys.executable`` of the rendering interpreter — a machine path, so it goes
    only into that one file, which the emitted ``.gitignore`` beside it ignores (Rule S-8). Nothing
    else agentteams emits may carry it.

    Args:
        hooks_rel: The hooks directory relative to the agents dir (e.g. ``"../hooks"``).

    Returns:
        ``[(pin_rel, pin_line), (gitignore_rel, rules)]``; ``[]`` when this interpreter has no
        absolute ``sys.executable`` (embedded runtimes).

    Raises:
        Nothing.
    """
    executable = sys.executable or ""
    if not os.path.isabs(executable):
        return []
    return [(f"{hooks_rel}/{GATE_PIN_NAME}", executable + "\n"), (f"{hooks_rel}/.gitignore", GATE_PIN_GITIGNORE)]


def guard_gate_pin_files(
    files: list[tuple[str, str]], output_dir: Path
) -> tuple[list[tuple[str, str]], list[str]]:
    """Never emit an interpreter pin without the ignore rule that keeps it out of git (Rule S-8).

    The hooks-dir ``.gitignore`` has a generic name, so an existing one without the
    ``agentteams-managed`` marker (or a symlink) is the operator's and is left untouched. Its pin is
    then dropped too, as is any pin whose sibling ``.gitignore`` is not among *files* (refused by an
    earlier guard): a pin with no ignore rule could be committed. ``--check-wiring`` then reports
    the missing pin.

    Args:
        files: ``(rel_path, content)`` pairs relative to *output_dir*.
        output_dir: The agents output directory.

    Returns:
        ``(kept_files, notices)``.

    Raises:
        Nothing.
    """
    notices: list[str] = []
    refused: set[str] = set()
    pin_dirs = {r.rsplit("/", 1)[0] for r, _ in files if r.endswith("/" + GATE_PIN_NAME)}
    for rel_path, _ in files:
        if not rel_path.endswith("/.gitignore") or rel_path.rsplit("/", 1)[0] not in pin_dirs:
            continue  # only the ignore file beside a pin (other emitted .gitignore files are not this guard's)
        target = Path(os.path.normpath(output_dir / rel_path))
        if target.is_symlink():
            refused.add(rel_path)
        elif target.is_file():
            try:
                head = target.read_text(encoding="utf-8")[:400]
            except (OSError, UnicodeDecodeError):
                head = ""
            if "agentteams-managed" not in head:
                refused.add(rel_path)
        if rel_path in refused:
            notices.append(f"{target}: existing file is not agentteams-managed; left untouched (add "
                           "'agentteams-managed' to its first line, or add the rule "
                           f"'/{GATE_PIN_NAME}' yourself and remove it, to let agentteams regenerate it).")
    kept = [(r, c) for r, c in files if r not in refused]
    present = {r for r, _ in kept}
    out: list[tuple[str, str]] = []
    for rel_path, content in kept:
        if rel_path.endswith("/" + GATE_PIN_NAME) and rel_path.rsplit("/", 1)[0] + "/.gitignore" not in present:
            notices.append(f"{Path(os.path.normpath(output_dir / rel_path))}: interpreter pin NOT written — its "
                           "ignore file was not written, and a machine path must never be committed (Rule S-8). "
                           "The gate falls back to python3; run `agentteams --check-wiring`.")
            continue
        out.append((rel_path, content))
    return out, notices


#: The sentinel line in the emitted constitutional-gate hook that
#: :func:`_apply_fail_closed_policy` flips for a confined/exclusive profile (CC-2).
_FAIL_CLOSED_SENTINEL = "_FAIL_CLOSED_ON_ERROR = False"


#: The gate template's crash-deny reason, and its replacement when only ``os_sandbox: on`` flipped the hook (P00).
_PROFILE_CRASH_REASON = "because this workspace uses a confined/exclusive privilege_profile"
_SWITCH_CRASH_REASON = "because this workspace's OS sandbox is on and was explicitly requested (os_sandbox on)"


def _apply_fail_closed_policy(hook_text: str, manifest: dict[str, Any]) -> str:
    """Emit the constitutional gate fail-CLOSED for a confined/exclusive profile (CC-2).

    The gate defaults to fail-OPEN (a crash is a harness allow) so a buggy gate never bricks
    a cooperative session. But an operator who **explicitly** chose a ``confined``/``exclusive``
    ``privilege_profile`` opted into a boundary a crash must not silently drop — so unless
    ``fallback_fail_open`` is set (from ``--allow-fallback-fail-open``), flip the emitted
    hook's ``_FAIL_CLOSED_ON_ERROR`` sentinel to ``True``. Byte-identical to the template for
    cooperative teams and for the opt-out.

    **Gated on EXPLICIT opt-in (2026-W39).** ``constitutional-gate.py`` is written directly
    (not an inert example) and is full-replaced under ``--update --merge``, so flipping it
    changes a *wired* team's live runtime behavior (fail-open→fail-closed). Since the
    ``privilege_profile`` default flipped ``cooperative``→``confined`` that turn, keying this
    flip on the *effective* profile would silently flip every existing team's live gate on a
    routine ``--update``/``fleet`` — a non-inert change the default flip's "inert until
    merged" contract must not make. So this reads ``privilege_profile_explicit``: the
    defaulted ``confined`` still emits the (inert) sandbox example but leaves a wired hook
    fail-OPEN; only an explicit ``confined``/``exclusive`` in the brief flips it.

    **Keyed on the effective OS sandbox (P00).** The flip also needs the boundary to be on
    (``sandbox_state.effective_sandbox_state``): a team whose ``os_sandbox`` is ``off`` has no
    boundary for a crash to silently drop, so it keeps a fail-OPEN hook. An explicit
    ``os_sandbox: "on"`` (brief or ``--os-sandbox on``) counts as the explicit opt-in, so it
    flips the hook even under a defaulted or ``cooperative`` profile.

    Args:
        hook_text: The verbatim ``constitutional-gate.py`` template text.
        manifest: The team manifest (read for ``privilege_profile``,
            ``privilege_profile_explicit``, ``os_sandbox``, and ``fallback_fail_open``).

    Returns:
        The hook text, fail-closed sentinel flipped only when the profile warrants it.
    """
    from agentteams.sandbox_state import os_switch_state

    os_on, os_reason = os_switch_state(manifest)  # the OS half only (P01: no WASM grant, so no project root needed)
    if not os_on:
        return hook_text  # no boundary: nothing for a crash to drop
    explicit_on = os_reason in ("brief", "cli")  # the OS boundary is on, so the switch said "on"
    explicit_profile = (manifest.get("privilege_profile") in {"confined", "exclusive"}
                        and manifest.get("privilege_profile_explicit"))
    if not (explicit_on or explicit_profile):
        return hook_text  # defaulted confined stays fail-OPEN — explicit opt-in required
    if manifest.get("fallback_fail_open"):
        return hook_text
    flipped = hook_text.replace(_FAIL_CLOSED_SENTINEL, "_FAIL_CLOSED_ON_ERROR = True", 1)
    if not explicit_profile:
        # P00 row 21: the crash-deny text names the profile; a switch-only flip names the switch instead. Done here,
        # not in the (pinned) template, so every team without the switch keeps a byte-identical hook.
        flipped = flipped.replace(_PROFILE_CRASH_REASON, _SWITCH_CRASH_REASON, 1)
    return flipped


def render_gate(hook_text: str, manifest: dict[str, Any]) -> str:
    """Return the emitted constitutional gate: the fail-closed flip (CC-2), then the project policy digest (#456).

    Args:
        hook_text: The verbatim ``constitutional-gate.py`` template text.
        manifest: The team manifest (its CLI project root locates ``.agentteams/gate-policy.json``).

    Returns:
        The hook text to install.

    Raises:
        GatePolicyRenderError: The project's policy file is invalid or not a regular file (the render stops).
    """
    from agentteams.gate_policy import apply_gate_policy, manifest_policy

    return apply_gate_policy(_apply_fail_closed_policy(hook_text, manifest), manifest_policy(manifest))


#: Where each framework installs the constitutional gate (project-relative), for ``--check-wiring``.
GATE_HOOKS_DIR_BY_FRAMEWORK: dict[str, str] = {
    "claude": ".claude/hooks", "grok": ".grok/hooks",
    "copilot-vscode": ".github/hooks", "copilot-cli": ".github/hooks",
}
_SCRUBBED_PY_ENV = ("PYTHONPATH", "PYTHONSTARTUP", "PYTHONHOME")


def _pin_refusal(value: str, project_root: Path) -> str | None:
    """Why the gate would refuse *value* as its pinned interpreter, else None (mirrors the hook's rules)."""
    if not value or not os.path.isabs(value):
        return "is not an absolute path"
    if not os.path.basename(value).lower().startswith("python"):
        return "does not name a python interpreter"
    if not os.path.isfile(value) or not os.access(value, os.X_OK):
        return "does not name an existing executable"
    roots = [project_root.resolve()]
    found, resolved = Path(os.path.abspath(value)), Path(os.path.realpath(value))

    def inside(p: Path) -> bool:
        return any(p == r or r in p.parents for r in roots)

    if inside(found) or inside(resolved) or any((p / "pyvenv.cfg").is_file() and inside(p) for p in found.parents):
        return "points inside the project tree, which agents can write"
    return None


def _imports_agentteams(argv: list[str], cwd: Path) -> bool:
    """Whether ``argv + ["-c", ...]`` imports agentteams, run as the hook would (scrubbed env, hook dir cwd)."""
    import subprocess

    env = {k: v for k, v in os.environ.items() if k not in _SCRUBBED_PY_ENV}
    try:
        proc = subprocess.run(argv, cwd=str(cwd), env=env, capture_output=True, timeout=60, check=False)
    except (OSError, subprocess.SubprocessError):
        return False
    return proc.returncode == 0


def verify_gate_interpreter(project_root: Path, framework: str = "claude") -> tuple[bool, list[str]]:
    """Check that some interpreter the constitutional gate will try can import agentteams (1.0 must-fix).

    The harness runs the gate as ``python3``; when that cannot import agentteams the gate re-executes
    under the pin beside it (``agentteams-python``). If neither works, every content-bearing write
    gets ``ask``/``deny`` instead of a check. This prints the pin's value and resolved target, runs
    ``<pin> -c "import agentteams"`` and the plain ``python3`` (with the gate's in-checkout
    fallback), and fails with the exact fix when neither imports agentteams.

    Args:
        project_root: The generated project root.
        framework: Selects the hooks directory (:data:`GATE_HOOKS_DIR_BY_FRAMEWORK`).

    Returns:
        ``(ok, messages)``; ``ok`` is True when no gate is installed or an interpreter works.

    Raises:
        Nothing.
    """
    import shutil

    hooks_rel = GATE_HOOKS_DIR_BY_FRAMEWORK.get(framework)
    hooks = project_root / hooks_rel if hooks_rel else None
    if hooks is None or not (hooks / "constitutional-gate.py").is_file():
        return True, ["gate interpreter: no constitutional gate installed — nothing to check."]
    pin_file = hooks / GATE_PIN_NAME
    messages: list[str] = []
    pin_ok = False
    try:
        lines = pin_file.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        lines = None
    if lines is None:
        messages.append(f"gate interpreter pin: {pin_file} is missing.")
    else:
        value = lines[0].strip() if lines else ""
        refusal = _pin_refusal(value, project_root)
        if refusal:
            messages.append(f"gate interpreter pin: {value or '(empty)'} — REFUSED by the gate: it {refusal}.")
        else:
            pin_ok = _imports_agentteams([value, "-c", "import agentteams"], hooks)
            messages.append(f"gate interpreter pin: {value} (resolves to {os.path.realpath(value)}) — "
                            + ("imports agentteams." if pin_ok else "CANNOT import agentteams."))
    python3 = shutil.which("python3")
    root_fallback = str(Path(hooks / "constitutional-gate.py").resolve().parents[2])
    py3_ok = bool(python3) and _imports_agentteams(
        [python3, "-c", f"import sys; sys.path.insert(0, {root_fallback!r}); import agentteams"], hooks)
    messages.append(f"hook command python3: {python3 or '(not on PATH)'} — "
                    + ("imports agentteams." if py3_ok else "cannot import agentteams.")
                    + " (The harness resolves python3 from its own PATH, which may differ from this shell's.)")
    if pin_ok or py3_ok:
        return True, messages
    messages.append(
        "ERROR: no interpreter the constitutional gate tries can import agentteams, so it cannot check "
        "writes (it asks or denies each one). Fix: with the Python that has agentteams installed, run "
        f"`<that-python> -c \"import sys; print(sys.executable)\" > {pin_file}` — or re-render this team "
        "from that environment, which rewrites the pin — then re-run `agentteams --check-wiring`.")
    return False, messages


def verify_sandbox_wiring(project_root: Path,
                          manifest: dict[str, Any] | None = None) -> tuple[bool, list[str]]:
    """Verify an emitted sandbox boundary was actually merged into live settings (P1-3).

    The emitted ``sandbox`` block lives in ``.claude/settings.hooks.example.json`` and is
    **inert until the operator merges it** into ``.claude/settings.json``; nothing otherwise
    confirms the boundary took effect, so a team can believe it is confined when it is not.
    This read-only check closes that silent-failure gap (audit H-1 / CC-5).

    It is **output-only**: it reports booleans and the *expected* (agentteams-generated)
    write roots, and it never echoes values read out of the operator's live
    ``settings.json`` (which may hold secrets) — a mismatch is reported as a boolean, not
    by printing the live content.

    **Brief/live drift (P00 D8).** When the effective OS state (from ``manifest``, else the
    build-log ``sandbox_state``) is OFF by the dedicated switch, or OFF by the profile after a
    previous boundary existed (a recorded ``sandbox_state``), but the live settings still enable a
    sandbox, that is reported as ``DRIFT`` (``ok=False``; the operator decides; nothing is
    rewritten); with the live sandbox gone the profile case says ``RELAXED``, and an unparsable
    live ``settings.json`` is ``UNREADABLE`` (``ok=False``). While WASM
    is on, the live settings must also carry the control-plane rules
    (:func:`verify_control_plane_merged`); missing ones are ``WASM CONTROL PLANE NOT MERGED``.
    Whatever the WASM switch, a config on disk that launches ``agentteams_wasm`` while WASM is off, or
    that the scan cannot check (symlinked, unparseable), is ``WASM LAUNCH CONFIG NOT PROTECTED``
    (``ok=False``).

    Args:
        project_root: The generated project root (holds ``.claude/``).
        manifest: The team manifest (brief + ``--os-sandbox``), or None to use the build-log record.

    Returns:
        ``(ok, messages)``. ``ok`` is ``False`` only when a confinement WAS emitted but the
        live settings do not enable it (or leave the unsandboxed-command escape hatch open,
        or carry different write roots) — the "unmerged/ineffective boundary" case — or on
        brief/live drift, an unmerged WASM control plane, or an unprotected launching
        config. When no confinement was requested, or the example is absent, ``ok`` is
        ``True`` with an explanatory message (nothing to enforce).

    Raises:
        ValueError: An invalid ``os_sandbox`` value in ``manifest``.
        ImportError: The recorded state carries WASM grants and ``agentteams.wasm_exec`` is not importable (fail
            closed, never "nothing to check").
    """
    from agentteams.sandbox_state import verifier_sandbox_state

    from ._control_plane_protect import wasm_protected_config_paths
    from ._sandbox_drift import claude_off_drift, previous_boundary_recorded, switched_off

    team_dir = project_root / ".claude" / "agents"
    state = verifier_sandbox_state(manifest, team_dir, project_root)
    # P11 (@security C1/C2): the disk scan runs whatever the WASM switch (and the OS one); an uncheckable config, or
    # (WASM off) any config that launches agentteams_wasm, is never protected.
    scan = _wasm_wiring.scan_launching_configs(project_root)
    wasm = state is not None and state.wasm
    unprotected = [f"WASM LAUNCH CONFIG NOT PROTECTED: {u}" for u in _wasm_wiring.unprotected_config_problems(
        project_root, None if wasm else "WASM is off for this team", scan)]
    # S2: a profile-derived off (cooperative) is reported too once a previous boundary existed (recorded state);
    # a cooperative team that never had one keeps today's check below.
    if switched_off(state, previous_boundary=previous_boundary_recorded(team_dir)):
        ok, msgs = claude_off_drift(project_root, state)
        return (ok and not unprotected), [*msgs, *gate_warnings(project_root), *unprotected]
    ok, msgs = _verify_emitted_sandbox_merged(project_root)
    if unprotected:
        ok, msgs = False, [*msgs, *unprotected]
    if wasm:
        # P11 (S4): the manifest's protected_config_paths plus every config on disk that launches agentteams_wasm,
        # so a manifest-less --check-wiring (or a hand-merged .mcp.json) checks those denies too.
        listed = wasm_protected_config_paths(manifest) if manifest is not None else ()
        extra = tuple(dict.fromkeys([*listed, *scan.launching]))
        merged, missing = verify_control_plane_merged(project_root, extra)
        if not merged:
            ok, msgs = False, [*msgs, f"WASM CONTROL PLANE NOT MERGED: {', '.join(missing)}"]
    return ok, msgs



# ---------------------------------------------------------------------------
# Claude Code front matter helpers
# ---------------------------------------------------------------------------

# Matches a single-line YAML scalar: key: value (with optional surrounding quotes)
_YAML_SCALAR_RE = re.compile(r'^([a-zA-Z][a-zA-Z0-9_-]*)\s*:\s*"?([^"\n]+)"?\s*$', re.MULTILINE)

# Captures an inline-list `tools: ['read', 'search']` line in the VS Code front matter.
_YAML_TOOLS_RE = re.compile(r"^tools:\s*\[([^\]]*)\]\s*$", re.MULTILINE)
#: Any declared scope key on a builder, in any form (canonical list, Claude scalar, or the legacy key that
#: ``--update --merge`` renames). Its absence is what ``render_builder_file`` refuses.
_BUILDER_SCOPE_KEY_RE = re.compile(r"^(?:tools|allowed-tools):", re.MULTILINE)


def claude_tool_names(tokens: list[str] | tuple[str, ...]) -> list[str]:
    """Map canonical tool tokens to the Claude Code tool names they grant (unknown tokens map to nothing).

    An empty result falls back to the blanket default; ``wasm_enforcement.apply_canonical`` refuses that.

    Args:
        tokens: Canonical tokens (``read``, ``search``, ``edit``, ``execute``, ...); case-insensitive.

    Returns:
        The Claude names, de-duplicated, in first-seen order.

    Raises:
        Nothing.
    """
    mapped: list[str] = []
    for token in tokens:
        for claude_tool in _VSCODE_TO_CLAUDE_TOOLS.get(token.lower(), ()):
            if claude_tool not in mapped:
                mapped.append(claude_tool)
    return mapped


def _fallback_grant(agent: str | None, reason: str) -> str:
    """Return the read-only default grant, warning that ``agent`` had no usable tool scope (IM item 42).

    Args:
        agent: The agent's slug, or None when the caller has none.
        reason: Which scope was missing, for the warning.

    Returns:
        :data:`_CLAUDE_DEFAULT_ALLOWED_TOOLS`.

    Raises:
        Nothing. It emits a ``UserWarning``; ``convert_team`` records it in ``ConvertResult.notices``.
    """
    warnings.warn(
        f"{agent or 'an agent'}: no usable tool scope ({reason}); granting the read-only default "
        f"`{_CLAUDE_DEFAULT_ALLOWED_TOOLS}`. Declare `tools:` in its front matter if it needs more.",
        UserWarning,
        stacklevel=3,
    )
    return _CLAUDE_DEFAULT_ALLOWED_TOOLS


def _map_allowed_tools(content: str, agent: str | None = None) -> str:
    """Map an agent's VS Code ``tools:`` list to a Claude ``tools:`` value.

    Falls back to the read-only default, with a warning naming ``agent``, when there is no front matter (or it never
    closes), no inline ``tools: [...]`` list, or a list none of whose tokens maps to a Claude tool.

    Args:
        content: The agent file, front matter included.
        agent: The agent's slug, for the fallback warning.

    Returns:
        The comma-separated Claude tool names.

    Raises:
        Nothing. The fallback emits a ``UserWarning``.
    """
    yaml_text, _ = _parse_yaml_front_matter(content)
    if yaml_text is None:
        return _fallback_grant(agent, "no front matter")
    tools_match = _YAML_TOOLS_RE.search(yaml_text)
    if not tools_match:
        return _fallback_grant(agent, "no inline `tools: [...]` list")
    vscode_tools = [item.strip().strip("'\"") for item in tools_match.group(1).split(",") if item.strip()]
    mapped = claude_tool_names(vscode_tools)
    # `execute` already grants unrestricted Bash, which subsumes the scoped retrieval command.
    # Emitting both would read as though the scope constrained something when it constrains
    # nothing — a misleading least-privilege signal in the generated file.
    if "Bash" in mapped and _RETRIEVAL_CLI_SCOPE in mapped:
        mapped.remove(_RETRIEVAL_CLI_SCOPE)
    if not mapped:
        return _fallback_grant(agent, f"`tools: [{tools_match.group(1).strip()}]` maps to no Claude tool")
    return ", ".join(mapped)


def _extract_claude_optional_keys(content: str) -> tuple[str | None, str | None, str | None]:
    """Extract optional Claude-specific front-matter keys (A.5).

    Returns ``(model, disallowedTools, permissionMode)`` — each ``None`` when
    absent. These keys are recognized by Claude Code's subagent schema but were
    previously dropped on round trip because ``render_agent_file`` stripped all
    front matter before re-injecting only name/description/tools.
    """
    model: str | None = None
    disallowed: str | None = None
    permission: str | None = None

    yaml_body, _ = _parse_yaml_front_matter(content)
    if yaml_body is None:
        return model, disallowed, permission
    for key_match in _YAML_SCALAR_RE.finditer(yaml_body):
        key = key_match.group(1).strip()
        val = key_match.group(2).strip().strip('"\'')
        if key == "model" and not model:
            model = val
        elif key == "disallowedTools" and not disallowed:
            disallowed = val
        elif key == "permissionMode" and not permission:
            permission = val

    return model, disallowed, permission


def _extract_name_description(
    content: str,
    agent_slug: str,
    manifest: dict[str, Any],
) -> tuple[str, str]:
    """Return (name, description) sourced from VS Code YAML front matter.

    Falls back to a slug-derived name when no YAML is present or the name key
    is absent.  Description defaults to empty string when absent.
    """
    name = ""
    description = ""

    yaml_body, _ = _parse_yaml_front_matter(content)
    if yaml_body is not None:
        for key_match in _YAML_SCALAR_RE.finditer(yaml_body):
            key = key_match.group(1).strip()
            val = key_match.group(2).strip().strip('"\'')
            if key == "name" and not name:
                name = val
            elif key == "description" and not description:
                description = val

    if not name:
        project_name = manifest.get("project_name", "")
        agent_name = FrameworkAdapter._slug_to_name(agent_slug)
        name = f"{agent_name} — {project_name}" if project_name else agent_name

    return name, description


def _runner_grant(agent_slug: str, manifest: dict[str, Any]) -> dict[str, Any] | None:
    """The agent's ``agentteams_runner`` grant under the switch (R6), else None. The orchestrator never has one."""
    from agentteams import write_policy as _wp

    if not _wp.enabled(manifest) or agent_slug in _wp.ORCHESTRATOR_SLUGS:
        return None
    grant = (manifest.get("mcp_grants") or {}).get(agent_slug)
    return grant if isinstance(grant, dict) and grant.get("tools") else None


def _inject_claude_front_matter(
    content: str,
    name: str,
    description: str,
    allowed_tools: str = _CLAUDE_DEFAULT_ALLOWED_TOOLS,
    *,
    model: str | None = None,
    effort: str | None = None,
    disallowed_tools: str | None = None,
    permission_mode: str | None = None,
    mcp_block: str | None = None,
) -> str:
    """Prepend a Claude Code-compatible YAML front matter block to content.

    The capability key is ``tools`` (comma-separated, e.g. ``tools: Read, Glob, Grep``).
    It was ``allowed-tools`` until 2026-08-06; that key is not part of Claude Code's
    subagent schema, so every grant emitted under it was inert and every agent inherited
    the full tool pool. See :meth:`ClaudeAdapter.required_front_matter_keys`.

    A.5: ``model``, ``effort``, ``disallowedTools`` and ``permissionMode`` are optional
    Claude Code front-matter keys recognized per Claude's subagent schema but
    previously dropped on round trip. When provided, they are emitted after
    ``tools`` so the output carries the full Claude front-matter contract.
    """
    lines = ["---", f"name: {name}"]
    if description:
        lines.append(f'description: "{description}"')
    lines.append(f"{CLAUDE_CAPABILITY_KEY}: {allowed_tools}")
    # A.5: emit optional Claude-specific front-matter keys when provided.
    for key, value in (("model", model), ("effort", effort), ("disallowedTools", disallowed_tools),
                       ("permissionMode", permission_mode)):
        if value:
            lines.append(f"{key}: {value}")
    if mcp_block:  # R6: the canonical agentteams_runner block, last, exactly as runner_mcp renders it
        lines.append(mcp_block.rstrip("\n"))
    lines.append("---")
    lines.append("")
    return "\n".join(lines) + content


# Promoted to base.py (2026-09-29) so codex can share them; aliases keep old importers working.
_skill_description = skill_description
_inject_skill_front_matter = inject_skill_front_matter


