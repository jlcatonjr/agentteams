# `capability_map` — AgentTeamsModule

Canonical tool-scope vocabulary and framework↔canonical capability mapping for the CAI interop pipeline (Phase C of the durable-canonical-agent-format plan).

> *Source: `agentteams/capability_map.py`*

---

## Canonical Vocabulary

### `CANONICAL_TOOL_SCOPES`

The seven canonical tool-scope tokens, in stable order:

1. `read`
2. `edit`
3. `search`
4. `execute`
5. `todo`
6. `agent`
7. `retrieval`

This matches the forward map in [`agentteams/frameworks/claude.py`](frameworks.md) (`_VSCODE_TO_CLAUDE_TOOLS`), which remains the forward authority for Claude rendering.

---

## Public Functions

### `canonical_tools_for_copilot_vscode(content)`

Extracts the canonical tool scopes declared in a copilot-vscode agent file's YAML front matter (`tools:` list). Returns the tokens in canonical order (`[]` when an explicit empty `tools: []` list is declared), or `None` when no front matter is present, no `tools:` key is present, or `tools:` uses YAML block-list style (e.g. `tools:\n  - read`) rather than the inline bracket form (`tools: [read, edit]`) the extractor matches. Unknown tokens are ignored; the result is identity-plus-validation.

### `claude_allowed_tools_to_canonical(claude_tools)`

Reverse-maps Claude tool names (`Read`, `Edit`, `Write`, `Grep`, `Glob`, `Bash`, `TodoWrite`, `Task`, and the scoped `Bash(python -m agentteams.research:*)`) to canonical tokens. Reproduces Claude's dedup rule: when both `execute` and `retrieval` are implied, `retrieval` is dropped because unrestricted `Bash` subsumes the scoped retrieval grant.

### `canonical_tools_for_claude(content)`

Extracts the `tools:` (current key since 2026-08-06) or legacy `allowed-tools:` front-matter line from a Claude agent file and reverse-maps it via `claude_allowed_tools_to_canonical`. Bracket-form lists are skipped. Returns `None` when absent or empty.

### `goose_extensions_to_canonical(extension_names)`

Best-effort mapping from goose extension names to canonical tokens: `developer` implies `read`, `edit`, `search`, `execute`; `agentteams_readfs` implies `read`, `search`; `todo` implies `todo`. There is no goose extension for `retrieval` (shell execution of `python -m agentteams.research` through developer tooling). Allowlists are not seen; use `goose_grants_to_canonical` for those.

### `goose_grants_to_canonical(grants)`

Reverse-maps a recipe's parsed extensions (`goose_recipe_read.recipe_extension_grants` output), allowlists included. This is the reader behind `GooseAdapter.parse_agent_source` and the interop no-widening check ([`interop_grant_check`](interop-grant-check.md)). It errs wide wherever Goose would. A missing `extensions` key (`None`) loads the user's configured extensions, so it reads as the whole `developer`. An unscoped `developer`, or an entry the parser could not read, is the whole `developer`. A scoped one maps `write`/`edit` to `edit` and `shell` to `execute`, and `tree` alone to `search`. `agentteams_readfs` is `read` and `search`, and so is `analyze` unless its allowlist disables it. `summon` is `agent`, and `todo` is `todo`. Operator MCP servers, `agentteams_runner` and the coordination server map to nothing: the target team's own configuration grants them, not a tool scope.

### `canonical_to_goose_extensions(tokens)`

Inverse coarse mapping: canonical tokens fold back into the goose extensions that provide them (`developer`, `todo`). Multiple tokens may map to the same extension; results are deduplicated and ordered. Interop no longer calls it: it gave read-only agents the whole `developer` builtin, and goose projections now render grant-scoped instead.

### `capabilities_from_tokens(tokens, framework)`

Builds the CAI `capabilities` object: `{"tool_scopes": [...]}` when tokens are present, else `{}`. Framework-agnostic today; the parameter reserves room for framework-specific capability channels.

---

## Google Antigravity Tool Vocabulary

### `ANTIGRAVITY_PICKER_TOOL`

Canonical wire name for Antigravity's native interactive picker tool: `"ask_question"` (`BuiltinTools.ASK_QUESTION`, opt-in / omitted from `BuiltinTools.default()`). Emitted exclusively on `orchestrator` (`mainAgent: true`) by `AntigravityAdapter.render_agent_file()`.

### `ANTIGRAVITY_KNOWN_TOOLS` & `ANTIGRAVITY_READ_ONLY_TOOLS`

- `ANTIGRAVITY_KNOWN_TOOLS`: fail-closed allowlist of verified Antigravity built-in tool names (`read_file`, `write_file`, `edit_file`, `run_command`, `search_web`, `call_mcp_tool`, `list_resources`, `invoke_subagent`, `define_subagent`, `manage_subagents`, `ask_question`).
- `ANTIGRAVITY_READ_ONLY_TOOLS`: strictly read-only subset (`read_file`, `list_resources`); excludes `ask_question`, edit/execute tools, subagent tools, and MCP tools.

### `validate_antigravity_tools(tools)`

Validates Antigravity tool names fail-closed against `ANTIGRAVITY_KNOWN_TOOLS` and raises `ValueError` on any unknown or misspelled name (which can hang Antigravity subagents).

### `canonical_to_antigravity_tools(tokens)` & `antigravity_tools_to_canonical(tools)`

Forward-maps canonical tool scopes to validated Antigravity tool names (defaulting to `["read_file"]` when empty) and reverse-maps Antigravity tool names to canonical scopes. `ask_question` intentionally does not map to a canonical scope so CAI round-trips and `interop_grant_check` do not treat it as a canonical scope expansion.

### `antigravity_declared_tools(content)` & `canonical_tools_for_antigravity(content)`

`antigravity_declared_tools(content)` extracts the raw declared tool names from an Antigravity agent file's `tools:` YAML front matter (used by `interop_grant_check.projected_grant` to catch unmapped tools fail-closed). `canonical_tools_for_antigravity(content)` maps those raw tool names to canonical tokens.

---

## Design Notes

- copilot-cli and agents-md have no native capability channel; their capabilities travel only via the CAI `raw` escape hatch.
- All front-matter extraction delegates to the shared scanner `agentteams.yaml_frontmatter.parse_yaml_front_matter` (Phase B consolidation).
- `export_to_cai` / `import_from_cai` in [`agentteams/interop.py`](interop.md) are the primary callers; `agentteams/frameworks/goose.py` also calls `goose_grants_to_canonical` and `capabilities_from_tokens` directly when parsing a native goose recipe (`parse_agent_source`). Capabilities survive round-trips as typed CAI data.

---

## See also

- [`canonical`](canonical.md) — materializes the canonical tool-scope vocabulary into agent front matter.
- [`sync_classifier`](sync-classifier.md) — routes capability-bearing fields to human review via the §6.1 carve-out.
