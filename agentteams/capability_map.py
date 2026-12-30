"""Canonical tool-scope vocabulary and per-framework capability mappings.

The canonical vocabulary is the 7 tokens ``read, edit, search, execute, todo,
agent, retrieval`` — exactly the keys of ``claude.py::_VSCODE_TO_CLAUDE_TOOLS``
(copilot-vscode's existing vocabulary, reused as canonical per the
durable-canonical-agent-format plan §5.2).

Direction ownership (single owner per direction, no duplication):

* **copilot-vscode -> claude** stays in ``claude.py`` (``_VSCODE_TO_CLAUDE_TOOLS``
  + ``_map_allowed_tools``), where it has always lived.
* **claude -> canonical** (reverse) lives here, reproducing ``claude.py``'s dedup
  rule: unrestricted ``Bash`` (canonical ``execute``) subsumes the scoped
  retrieval grant, so a file listing both collapses to ``execute`` alone.
* **copilot-vscode -> canonical** is a trivial identity check (tokens are already
  canonical); provided here for validation.
* **goose <-> canonical** is documented best-effort/coarse: Goose recipes have no
  per-agent tool-scope channel comparable to Claude ``allowed-tools``. Tool
  surface travels in the recipe ``extensions:`` list, which is coarser than the
  7-token vocabulary; recipe-level configuration that isn't tool-scope data at
  all (parameters/response/retry) belongs in ``framework_extensions.goose``, not
  here.
* **copilot-cli and agents-md have no capability channel at all** — capabilities
  travel only in CAI's ``raw`` escape hatch for those two frameworks.

Claude tool-collapse coarseness (disclosed, not fixable without redesigning the
canonical token granularity): the canonical ``edit`` token maps to BOTH Claude
``Edit`` and ``Write``, and the canonical ``search`` token maps to BOTH ``Grep``
and ``Glob``. A hand-scoped ``tools: Read, Edit, Bash`` (read+edit-only-existing-
files+shell) round-trips through canonical as ``tools: Read, Edit, Write, Bash``
(read+edit+write/create+shell) — a real grant-expansion risk, not just a formatting
difference. Similarly, ``tools: Read, Grep`` (read+search-via-grep) expands to
``tools: Read, Grep, Glob`` (read+search+filesystem-traversal). This is the same
class of coarseness goose's ``developer`` bundle already discloses above; it is
inherent to collapsing 10 Claude tool names into 7 canonical tokens. The
``capabilities.raw`` escape hatch (A.3) preserves the original tool string so an
operator can detect the expansion, but the canonical ``tool_scopes`` field cannot
distinguish the original sub-grants.
"""

from __future__ import annotations

import re
from typing import Any, Iterable

from agentteams.yaml_frontmatter import parse_yaml_front_matter

# Canonical vocabulary, in canonical order (matches claude.py dict key order).
CANONICAL_TOOL_SCOPES: tuple[str, ...] = (
    "read",
    "edit",
    "search",
    "execute",
    "todo",
    "agent",
    "retrieval",
)

# The scoped retrieval grant Claude emits for the canonical `retrieval` token.
# Must stay identical to claude.py::_RETRIEVAL_CLI_SCOPE.
_RETRIEVAL_CLI_SCOPE = "Bash(python -m agentteams.research:*)"

# Forward map (canonical -> claude). Mirrors claude.py::_VSCODE_TO_CLAUDE_TOOLS
# exactly; kept here ONLY to derive the reverse direction without importing
# claude.py (interop.py must not create an interop -> framework-render cycle).
_CANONICAL_TO_CLAUDE: dict[str, tuple[str, ...]] = {
    "read": ("Read",),
    "edit": ("Edit", "Write"),
    "search": ("Grep", "Glob"),
    "execute": ("Bash",),
    "todo": ("TodoWrite",),
    "agent": ("Task",),
    "retrieval": (_RETRIEVAL_CLI_SCOPE,),
}

# Reverse map (claude tool -> canonical token), derived, so it can never drift
# from _CANONICAL_TO_CLAUDE.
_CLAUDE_TO_CANONICAL: dict[str, str] = {
    claude_tool: token
    for token, claude_tools in _CANONICAL_TO_CLAUDE.items()
    for claude_tool in claude_tools
}
# `Agent` is the spawn tool's current name in Claude Code and its only name in Grok Build (grok.py writes it for
# canonical `agent`); `Task` stays the forward spelling for Claude, so it is added to the reverse map only.
_CLAUDE_TO_CANONICAL["Agent"] = "agent"

# --- copilot-vscode front-matter parsing ------------------------------------

# copilot-vscode writes an inline list: tools: ['read', 'edit'] or [read, edit]
_VSCODE_TOOLS_RE = re.compile(r"^tools:\s*\[([^\]]*)\]\s*$", re.MULTILINE)


def canonical_tools_for_copilot_vscode(content: str) -> list[str] | None:
    """Extract canonical tokens from a copilot-vscode agent file's ``tools:`` list.

    copilot-vscode's vocabulary already IS the canonical vocabulary, so this is
    an identity extraction with validation: unrecognized tokens are dropped
    (they cannot round-trip into CAI's typed enum), duplicates collapse, and
    canonical order is imposed for deterministic output.

    Returns:
        Canonical-order token list (``[]`` when an explicit empty ``tools: []``
        list is declared), or None when no inline ``tools: [...]`` list is
        present (an agent authored without a tool scope — no capability signal
        to capture; CAI records no capabilities rather than inventing them).
    """
    yaml_block, _ = parse_yaml_front_matter(content)
    if yaml_block is None:
        return None
    m = _VSCODE_TOOLS_RE.search(yaml_block)
    if not m:
        return None
    tokens = {item.strip().strip("'\"").lower() for item in m.group(1).split(",") if item.strip()}
    if not tokens:
        return []
    return [t for t in CANONICAL_TOOL_SCOPES if t in tokens] or None


# --- claude reverse mapping --------------------------------------------------

_CLAUDE_TOOLS_LINE_RE = re.compile(r"^(?:allowed-tools|tools):\s*(.*)$")


def claude_allowed_tools_to_canonical(claude_tools: Iterable[str]) -> list[str]:
    """Reverse-map Claude ``allowed-tools`` entries to canonical tokens.

    Reproduces ``claude.py``'s dedup rule rather than doing a naive per-token
    inversion: ``Bash`` grants unrestricted shell, which subsumes the scoped
    retrieval command, so a file listing both collapses to ``execute`` alone
    (emitting both would read as though the scope constrained something when it
    constrains nothing — a misleading least-privilege signal).

    Args:
        claude_tools: Claude tool names as they appear in ``tools:`` /
            ``allowed-tools:`` (e.g. ``Read``, ``Bash``,
            ``Bash(python -m agentteams.research:*)``).

    Returns:
        Canonical-order token list (possibly empty when nothing maps).
    """
    mapped: set[str] = set()
    for tool in claude_tools:
        name = str(tool).strip()
        if name.startswith("Agent(") and name.endswith(")"):
            name = "Agent"  # Agent(type) restricts which agents may be spawned; still the agent capability
        token = _CLAUDE_TO_CANONICAL.get(name)
        if token is not None:
            mapped.add(token)
    if "execute" in mapped and "retrieval" in mapped:
        mapped.discard("retrieval")
    return [t for t in CANONICAL_TOOL_SCOPES if t in mapped]


def canonical_tools_for_claude(content: str) -> list[str] | None:
    """Extract canonical tokens from a Claude sub-agent file's front matter.

    Accepts BOTH capability keys: ``tools:`` (current shape since 2026-08-06)
    and ``allowed-tools:`` (every previously generated team still on disk).
    Claude writes a bare comma-separated scalar; the bracket discriminates it
    from copilot-vscode's inline list and is rejected here.

    Returns:
        Canonical-order token list, or None when no capability key is present.
    """
    yaml_block, _ = parse_yaml_front_matter(content)
    if yaml_block is None:
        return None
    for line in yaml_block.splitlines():
        m = _CLAUDE_TOOLS_LINE_RE.match(line.strip())
        if not m or "[" in m.group(1):
            continue
        tools = [t.strip() for t in m.group(1).split(",") if t.strip()]
        return claude_allowed_tools_to_canonical(tools) or None
    return None


# --- goose mapping (best-effort, coarse) -------------------------------------

# Canonical token -> goose builtin extension names. Goose recipes declare tool
# surface via `extensions:`; the grain is coarser than the 7-token vocabulary:
#   * developer bundles shell + text-editor + file tools, covering
#     read/edit/search/execute indistinguishably.
#   * todo maps to goose's todo extension.
#   * agent has no extension: goose handoffs travel as sub_recipes / load()
#     references, a recipe-structure channel, not a tool grant.
#   * retrieval has no dedicated extension: it is `python -m agentteams.research`
#     run through developer's shell, already covered by the developer grant.
_CANONICAL_TO_GOOSE_EXTENSIONS: dict[str, tuple[str, ...]] = {
    "read": ("developer",),
    "edit": ("developer",),
    "search": ("developer",),
    "execute": ("developer",),
    "todo": ("todo",),
    "agent": (),
    "retrieval": (),
}

# Reverse (goose extension -> canonical tokens). Deliberately coarse and
# conservative: unknown/MCP extensions map to nothing here — they are not
# tool-scope data and belong in framework_extensions.goose / mcp_servers.
# ``agentteams_readfs`` is the read-only file server grant-mode recipes give
# readers (goose_tool_scoping.READFS_NAME): it serves both read and search.
_GOOSE_EXTENSION_TO_CANONICAL: dict[str, tuple[str, ...]] = {
    "developer": ("read", "edit", "search", "execute"),
    "todo": ("todo",),
    "agentteams_readfs": ("read", "search"),
}

# A grant-mode ``developer`` allowlist, tool by tool (goose_tool_scoping.GOOSE_TOOL_MAP
# in reverse). ``tree`` comes with both edit and execute, so on its own it reads as
# ``search`` (a directory listing) and beside them it adds nothing.
_GOOSE_DEVELOPER_TOOL_TO_CANONICAL: dict[str, str] = {"write": "edit", "edit": "edit", "shell": "execute"}
# goose_recipe_read.UNPARSED / goose_tool_scoping.DISABLED, restated so this module
# imports no framework module (interop must not gain a render-side import cycle).
_GOOSE_UNPARSED = "<unparsed>"
_GOOSE_DISABLED = "__none__"


def goose_extensions_to_canonical(extension_names: Iterable[str]) -> list[str]:
    """Best-effort reverse map of goose recipe ``extensions:`` names to canonical.

    Coarse by design (see module docstring): ``developer`` expands to the four
    tokens it bundles, ``agentteams_readfs`` to ``read`` and ``search``;
    unrecognized extensions contribute nothing. Allowlists are not seen here;
    :func:`goose_grants_to_canonical` reads them.

    Args:
        extension_names: Extension names from a recipe's ``extensions:`` block.

    Returns:
        Canonical-order token list (possibly empty).
    """
    mapped: set[str] = set()
    for name in extension_names:
        for token in _GOOSE_EXTENSION_TO_CANONICAL.get(str(name).strip().lower(), ()):
            mapped.add(token)
    return [t for t in CANONICAL_TOOL_SCOPES if t in mapped]


def goose_grants_to_canonical(grants: list[dict[str, Any]] | None) -> list[str]:
    """Reverse-map a recipe's parsed extensions, allowlists included, to canonical tokens.

    The reader behind ``GooseAdapter.parse_agent_source`` and the interop no-widening check
    (``interop_grant_check``). It errs wide wherever Goose would:

    * a missing (or ``null``) ``extensions`` key loads the user's configured extensions, so it reads
      as the whole ``developer`` (``read``, ``edit``, ``search``, ``execute``);
    * an unscoped ``developer`` (no allowlist) or an entry the parser could not read is the whole
      ``developer``; a scoped one maps tool by tool;
    * ``agentteams_readfs`` is ``read`` and ``search``; ``analyze`` is too unless its allowlist
      disables it; ``summon`` is ``agent`` unless its allowlist is empty of real tools;
      ``todo`` is ``todo``.

    Other entries (operator MCP servers, ``agentteams_runner``, the coordination server) are
    granted by the target team's own configuration, not by a tool scope, and map to nothing.

    Args:
        grants: ``goose_recipe_read.recipe_extension_grants`` output: ``None`` when the key is
            missing, else one ``{"name", "available_tools", ...}`` per entry.

    Returns:
        Canonical-order token list (possibly empty).
    """
    if grants is None:
        return list(_GOOSE_EXTENSION_TO_CANONICAL["developer"])
    mapped: set[str] = set()
    for ext in grants:
        name = str(ext.get("name", "")).strip().lower()
        allow = ext.get("available_tools")
        if name in ("developer", _GOOSE_UNPARSED):
            if allow is None:
                mapped.update(_GOOSE_EXTENSION_TO_CANONICAL["developer"])
                continue
            tokens = {_GOOSE_DEVELOPER_TOOL_TO_CANONICAL[t] for t in allow if t in _GOOSE_DEVELOPER_TOOL_TO_CANONICAL}
            mapped.update(tokens or ({"search"} if "tree" in allow else set()))
        elif name == "analyze":
            if allow != [_GOOSE_DISABLED]:
                mapped.update(("read", "search"))
        elif name == "summon":
            if allow is None or any(t != _GOOSE_DISABLED for t in allow):
                mapped.add("agent")
        else:
            mapped.update(_GOOSE_EXTENSION_TO_CANONICAL.get(name, ()))
    return [t for t in CANONICAL_TOOL_SCOPES if t in mapped]


def canonical_to_goose_extensions(tokens: Iterable[str]) -> list[str]:
    """Forward map canonical tokens to goose extension names (deduped, ordered)."""
    seen: dict[str, None] = {}
    for token in tokens:
        for ext in _CANONICAL_TO_GOOSE_EXTENSIONS.get(str(token).strip().lower(), ()):
            seen.setdefault(ext, None)
    return list(seen)


def capabilities_from_tokens(tokens: list[str] | None, framework: str) -> dict[str, Any]:
    """Build a CAI v2 ``capabilities`` object from extracted canonical tokens.

    Args:
        tokens: canonical-order token list, or None when the source file carries
            no capability signal.
        framework: source framework id; recorded nowhere here (CAI's
            ``source_framework`` owns it) but kept in the signature so callers
            document intent.

    Returns:
        ``{"tool_scopes": [...], "model_hint": None, "raw": None}`` with None
        fields omitted, per agent-cai.schema.json v2 (all fields optional).
    """
    del framework  # documented; unused by design
    if not tokens:
        return {}
    return {"tool_scopes": list(tokens)}


from agentteams.frameworks._grok_tool_scoping import GROK_EXACT_TOOLSET_KEYS, split_tool_list  # noqa: E402


def _grok_list_values(yaml_text: str) -> dict[str, list[str]]:
    """Return every top-level ``tools:`` / ``disallowedTools:`` value, flattened to comma-separated text.

    Only keys at column 0 count (a nested ``tools:``, e.g. under ``mcpServers:``, is not the agent's list). Flow lists
    (``[Read, Grep]``) and block lists (``- Read``) are flattened, and surrounding quotes are removed.

    Args:
        yaml_text: An agent file's YAML front matter.

    Returns:
        ``{key: [value, ...]}``; more than one value means the key is duplicated.

    Raises:
        Nothing.
    """
    lines = yaml_text.splitlines()
    values: dict[str, list[str]] = {}
    for idx, line in enumerate(lines):
        if not line or line[0].isspace():
            continue
        key, sep, value = line.partition(":")
        if not sep or key.strip() not in ("tools", "disallowedTools"):
            continue
        value = value.strip().strip("'\"")
        if not value:  # a YAML block list follows
            items = []
            for nxt in lines[idx + 1:]:
                if nxt.strip().startswith("- "):
                    items.append(nxt.strip()[2:].strip())
                elif nxt.strip() and not nxt[0].isspace():
                    break
            value = ", ".join(items)
        elif value.startswith("[") and value.endswith("]"):
            value = value[1:-1]
        values.setdefault(key.strip(), []).append(value)
    return values


def grok_widening_entries(yaml_text: str) -> list[str]:
    """Return the ``tools:`` / ``disallowedTools:`` problems that make grok offer MORE than the agent's list.

    Each was shown live on the pinned release (expert reference G11, G18, G19): a scoped entry (``Name(...)``) and an
    ``MCPTool`` entry make grok discard the list and grant a shell plus an edit tool, and ``disallowedTools`` is ignored,
    so a tool that is both allowed and denied is still granted. A duplicated key or an unbalanced parenthesis is also
    reported: grok's reading of either is untested. Teams rendered before the fix can carry any of these.

    Args:
        yaml_text: An agent file's YAML front matter (the text between the ``---`` lines).

    Returns:
        One short description per problem found; empty when the lists are safe for grok.

    Raises:
        Nothing.
    """
    found: list[str] = []
    raw = _grok_list_values(yaml_text)
    for key, vals in raw.items():
        if len(vals) > 1:
            found.append(f"{len(vals)} {key}: lines (grok's reading of a duplicated key is untested)")
        for value in vals:
            if "(" in value or ")" in value:
                found.append(f"a scoped entry in {key}: ({value})")

    def _entries(key: str) -> list[str]:
        return [e.strip().strip("'\"") for v in raw.get(key, []) if v for e in split_tool_list(v)]

    try:
        allowed = _entries("tools")
        denied = set(_entries("disallowedTools"))
    except ValueError:
        found.append("an unbalanced parenthesis in tools:/disallowedTools: (grok's reading is untested)")
        return found
    if "MCPTool" in allowed:
        found.append("MCPTool in tools (grok discards the list)")
    both = [t for t in allowed if t in denied]
    if both:
        found.append(f"{', '.join(both)} both allowed and denied (grok ignores disallowedTools)")
    return found


_GROK_EXACT_KEY_RE = re.compile(rf"^({'|'.join(GROK_EXACT_TOOLSET_KEYS)})\s*:\s*(.*?)\s*$", re.MULTILINE | re.IGNORECASE)


def grok_exact_toolset(content: str) -> bool:
    """Whether a Grok Build agent's ``tools:`` list is its exact limit.

    Grok widens a declared list unless BOTH ``injectDefaultTools: false`` (default true: session tools are layered
    on) and ``mcpInheritance: none`` (default all: every parent MCP server) are set. "Exact" covers built-in tools:
    a custom agent run with ``--agent`` still reaches the session's MCP servers through ``search_tool``/``use_tool``
    (``mcpInheritance`` limits only subagents; remediation row 693). Parsed case-insensitively, as
    Grok does; a duplicate key, a missing key or any other value means NOT exact (@security Phase 3 condition 3).

    A list that grok widens is also NOT exact (:func:`grok_widening_entries`: a scoped entry, ``MCPTool``, or a tool both
    allowed and denied; GROK-FU-R8-SCOPE). Teams rendered before the fix can carry one, and must export as FULL.

    Args:
        content: The agent file text.

    Returns:
        True only for exactly one ``injectDefaultTools: false`` and one ``mcpInheritance: none``, a non-empty top-level
        ``tools:`` list, and lists grok does not widen.

    Raises:
        Nothing.
    """
    yaml_text, _ = parse_yaml_front_matter(content)
    if yaml_text is None:
        return False
    if grok_widening_entries(yaml_text):
        return False
    if not any(v.strip() for v in _grok_list_values(yaml_text).get("tools", [])):
        return False  # no top-level tools: (e.g. only allowed-tools:) -> grok sees an empty list and grants everything
    seen: dict[str, list[str]] = {}
    for m in _GROK_EXACT_KEY_RE.finditer(yaml_text):
        seen.setdefault(m.group(1).lower(), []).append(m.group(2).strip().strip("'\"").lower())
    inject, inherit = (k.lower() for k in GROK_EXACT_TOOLSET_KEYS)
    return seen.get(inject) == ["false"] and seen.get(inherit) == ["none"]


# ---------------------------------------------------------------------------
# Google Antigravity tool vocabulary (verified against antigravity.google/docs/hooks,
# /docs/subagents, and BuiltinTools for agy 1.5.25). Misspelled tool names in a
# custom agent's tools: list can cause the subagent to hang, so emission validates
# fail-closed against ANTIGRAVITY_KNOWN_TOOLS.
# ---------------------------------------------------------------------------

#: Antigravity's native interactive picker tool (``BuiltinTools.ASK_QUESTION``,
#: opt-in / omitted from ``BuiltinTools.default()``). Emitted exclusively on
#: ``orchestrator`` (``mainAgent: true``) to preserve C-3 least privilege and
#: Workflow 12 single-funnel governance.
ANTIGRAVITY_PICKER_TOOL: str = "ask_question"

ANTIGRAVITY_KNOWN_TOOLS: frozenset[str] = frozenset({
    "read_file",
    "write_file",
    "edit_file",
    "run_command",
    "search_web",
    "call_mcp_tool",
    "list_resources",
    "invoke_subagent",
    "define_subagent",
    "manage_subagents",
    ANTIGRAVITY_PICKER_TOOL,
})

#: Strictly read-only Antigravity tools. Explicitly excludes edit_file, write_file,
#: run_command, invoke_subagent, define_subagent, manage_subagents, ask_question,
#: browser, call_mcp_tool, and enable_* meta-tools.
ANTIGRAVITY_READ_ONLY_TOOLS: frozenset[str] = frozenset({
    "read_file",
    "list_resources",
})

_CANONICAL_TO_ANTIGRAVITY: dict[str, tuple[str, ...]] = {
    "read": ("read_file",),
    "edit": ("edit_file", "write_file"),
    "search": ("read_file",),
    "execute": ("run_command",),
    "agent": ("invoke_subagent",),
    "todo": (),
    "retrieval": (),
}

_ANTIGRAVITY_TO_CANONICAL: dict[str, str] = {
    "read_file": "read",
    "list_resources": "read",
    "edit_file": "edit",
    "write_file": "edit",
    "run_command": "execute",
    "invoke_subagent": "agent",
    "define_subagent": "agent",
    "manage_subagents": "agent",
}


def validate_antigravity_tools(tools: Iterable[str]) -> list[str]:
    """Validate Antigravity tool names fail-closed against :data:`ANTIGRAVITY_KNOWN_TOOLS`.

    Antigravity documentation warns that an unmapped or misspelled tool name in a
    custom agent's ``tools:`` list can cause the subagent process to hang.

    Args:
        tools: Tool names to validate.

    Returns:
        Deduplicated, order-preserving list of validated tool names.

    Raises:
        ValueError: If any tool name is not in :data:`ANTIGRAVITY_KNOWN_TOOLS`.
    """
    seen: dict[str, None] = {}
    unknown: list[str] = []
    for raw in tools:
        name = str(raw).strip()
        if not name:
            continue
        if name not in ANTIGRAVITY_KNOWN_TOOLS:
            unknown.append(name)
        else:
            seen.setdefault(name, None)
    if unknown:
        raise ValueError(
            f"Unknown Antigravity tool name(s) {unknown!r}; refusing to emit "
            f"(misspelled tool names hang Antigravity subagents). "
            f"Allowed: {sorted(ANTIGRAVITY_KNOWN_TOOLS)}"
        )
    return list(seen)


def canonical_to_antigravity_tools(tokens: Iterable[str]) -> list[str]:
    """Forward map canonical tool scopes to validated Antigravity tool names.

    Args:
        tokens: Canonical tool scopes (``read``, ``edit``, ``search``, ``execute``, ``agent``, ``todo``, ``retrieval``).

    Returns:
        Deduplicated, order-preserving list of Antigravity tool names (empty when no token maps, never widened).

    Raises:
        ValueError: If a mapped tool is not in :data:`ANTIGRAVITY_KNOWN_TOOLS`.
    """
    seen: dict[str, None] = {}
    for token in tokens:
        for tool in _CANONICAL_TO_ANTIGRAVITY.get(str(token).strip().lower(), ()):
            seen.setdefault(tool, None)
    return validate_antigravity_tools(seen.keys())


def antigravity_tools_to_canonical(tools: Iterable[str]) -> list[str]:
    """Reverse map Antigravity tool names to canonical tool scopes.

    Args:
        tools: Antigravity tool names from a custom agent's ``tools:`` front matter.

    Returns:
        Canonical-order token list (possibly empty).
    """
    mapped: set[str] = set()
    for raw in tools:
        token = _ANTIGRAVITY_TO_CANONICAL.get(str(raw).strip())
        if token is not None:
            mapped.add(token)
    return [t for t in CANONICAL_TOOL_SCOPES if t in mapped]


def antigravity_declared_tools(content: str) -> list[str] | None:
    """Extract raw declared tool names from an Antigravity agent file's ``tools:`` front matter.

    Args:
        content: Raw Antigravity agent file text (YAML front matter + Markdown body).

    Returns:
        List of declared tool names in front-matter order, ``[]`` when an explicit
        empty inline ``tools: []`` list is present, or ``None`` if no ``tools:``
        entries are present.
    """
    yaml_text, _ = parse_yaml_front_matter(content)
    if yaml_text is None:
        return None
    tools: list[str] = []
    saw_inline_empty = False
    in_tools_list = False
    for line in yaml_text.splitlines():
        stripped = line.strip()
        if in_tools_list:
            if stripped.startswith("- "):
                tools.append(stripped[2:].strip().strip("'\""))
                continue
            elif stripped and not stripped.startswith("#"):
                in_tools_list = False
        if stripped.startswith("tools:"):
            rest = stripped[len("tools:"):].strip()
            if not rest:
                in_tools_list = True
            elif rest.startswith("[") and rest.endswith("]"):
                items = [item.strip().strip("'\"") for item in rest[1:-1].split(",") if item.strip().strip("'\"")]
                if not items:
                    saw_inline_empty = True
                tools.extend(items)
            else:
                for item in rest.split(","):
                    cleaned = item.strip().strip("'\"")
                    if cleaned:
                        tools.append(cleaned)
    if tools:
        return tools
    return [] if saw_inline_empty else None


def canonical_tools_for_antigravity(content: str) -> list[str] | None:
    """Extract canonical tool scopes from an Antigravity custom agent Markdown file.

    Args:
        content: Raw Antigravity agent file text (YAML front matter + Markdown body).

    Returns:
        Canonical-order token list, ``[]`` when an explicit empty ``tools: []`` list
        is present, or ``None`` if no ``tools:`` front matter is present.
    """
    tools = antigravity_declared_tools(content)
    if tools is None:
        return None
    return antigravity_tools_to_canonical(tools) if tools else []


