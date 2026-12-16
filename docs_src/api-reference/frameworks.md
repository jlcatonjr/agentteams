# `frameworks` — AgentTeamsModule

Per-framework adapter classes that control how rendered agent content is adjusted for a specific target framework.

See also: [`convert`](convert.md) and [`bridge`](bridge.md) drive these adapters for team migration and runtime bridging; the [interoperability guide](../interoperability.md) covers the CAI normalization path.

> *Source: `agentteams/frameworks/`*

---

## `FrameworkAdapter` (Abstract Base Class)

> *Source: `agentteams/frameworks/base.py`*

Abstract interface for per-framework agent file generation. All concrete adapters inherit from this class.

### Abstract Properties

#### `framework_id`

Short identifier for this framework (e.g., `'copilot-vscode'`).

**Type:** `str`

### Abstract Methods

#### `render_agent_file(content, agent_slug, manifest)`

Post-process rendered agent content for this framework.

This is the adapter step that turns the framework-agnostic output of `render.render_all()` into the final framework-specific file body.

**Args:**

- `content` (`str`) — Rendered agent file content (placeholders already resolved).
- `agent_slug` (`str`) — Agent slug derived from the filename.
- `manifest` (`dict[str, Any]`) — Team manifest from `analyze.build_manifest()`.

**Returns:** `str` — Framework-adjusted agent content.

---

#### `render_instructions_file(content, manifest)`

Post-process rendered `copilot-instructions` content.

**Args:**

- `content` (`str`) — Rendered instructions content.
- `manifest` (`dict[str, Any]`) — Team manifest.

**Returns:** `str` — Framework-adjusted instructions content.

---

#### `get_file_extension(file_type)`

Return the file extension for a given file type.

**Args:**

- `file_type` (`str`) — `'agent'`, `'instructions'`, or `'builder'`.

**Returns:** `str` — Extension string including the dot (e.g., `'.agent.md'`).

---

#### `supports_handoffs()`

Whether this framework supports YAML handoff blocks in agent files.

**Returns:** `bool`

---

#### `get_agents_dir(project_path)`

Return the default agent file directory for a given project path.

**Args:**

- `project_path` (`Path`) — Root of the target project.

**Returns:** `Path`

---

### Concrete Methods

#### `finalize_output_path(rel_path, file_type)`

Adjust an output path's extension for this framework. **Default implementation:** when `file_type` is `agent` or `builder`, rewrites the extension to this framework's `get_file_extension(file_type)` if it differs — e.g. this is what turns `CopilotCLIAdapter`'s planned `.agent.md` paths into plain `.md`. Other file types pass through unchanged by default; `ClaudeAdapter`, `AgentsMdAdapter`, `CodexAdapter` (repo-root `AGENTS.md` two levels above `.codex/agents`), `GrokAdapter` (the same, above `.grok/agents`), and `GooseAdapter` override this further to relocate the `instructions` file to their framework-native root file (`CLAUDE.md`, `AGENTS.md`).

**Args:**

- `rel_path` (`str`) — Relative output path.
- `file_type` (`str`) — Logical file type (`agent`, `builder`, `instructions`, etc.).

**Returns:** `str` — Path with adjusted extension.

#### `render_builder_file(content, manifest)`

Post-process the rendered team-builder meta-agent. **Default implementation: identity** (returns `content` unchanged), so the Copilot adapters emit the builder as a Markdown agent file. The others override it: `GooseAdapter` wraps the builder as a runnable recipe, so it is not a stray `.md` in the agents directory; `CodexAdapter` emits it as a Codex custom-agent TOML; `AgentsMdAdapter` emits it as a plain-Markdown `.agents` detail file through `render_agent_file`; and `ClaudeAdapter` overrides it to map a canonical `tools: [...]` front-matter line to Claude tool names (it appears only under `write_policy`, whose narrowing replaces the builder's Claude grant); a Claude-shaped builder passes through unchanged.

**Args:**

- `content` (`str`) — Rendered builder template body.
- `manifest` (`dict`) — Team manifest.

**Returns:** `str` — Framework-shaped builder content.

#### `extra_output_files(manifest)`

Return additional `(rel_path, content)` files the framework emits that are not derived from a template. **Default implementation: empty list.** `GooseAdapter` overrides this to emit three files unconditionally: the repo-root `.goosehints` integrator alongside `AGENTS.md`, a `references/goose-capabilities-reference.md` reference doc, and a repo-root `scripts/goose-run-resilient.py` resilient-runner script (a dead-turn-detecting wrapper around `goose run`, read from this package's own `scripts/` at generation time so the shipped copy can't drift). These files are emitted by the generate path **and** by `convert_team`, so a converted Goose team gets all three too. `ClaudeAdapter` also overrides this, shipping the constitutional PreToolUse hook with every generated Claude team: `../hooks/constitutional-gate.py` (the hook itself) and, when the shipped example asset is present, `../settings.hooks.example.json` (the block an operator merges into their own `settings.json` — never written directly, to avoid clobbering user config). For a team whose `agent_slug_list` has `work-summarizer`, `ClaudeAdapter` also ships the optional work-summary Stop hook through `_work_summary_hook_emit.work_summary_hook_files`: `../hooks/work-summary-stop.py` and its own `../settings.worksummary.example.json`, a separate file so that wiring the gate never switches it on. `GrokAdapter` does not ship it. For a team whose `agent_slug_list` has `devops-bloat`, it likewise ships the optional gate firing counter through `_gate_firing_hook_emit.gate_firing_hook_files`: `../hooks/gate-firing-counter.py` and its own `../settings.gatefirings.example.json` (see [`gate_catch_ledger`](gate-catch-ledger.md#the-gate-firing-counter)).

**Args:**

- `manifest` (`dict[str, Any]`) — Team manifest.

**Returns:** `list[tuple[str, str]]` — `(rel_path, content)` pairs, relative to the agents directory.

#### `has_skill_concept()`

Whether this framework has a first-class skill concept. **Default implementation: `False`.** `ClaudeAdapter` overrides it to return `True` (Claude Code's `skills/<slug>/SKILL.md` directories), `GrokAdapter` inherits Claude's `True` (`.grok/skills/<slug>/SKILL.md`), `CodexAdapter` returns `True` (Codex skills at `.agents/skills/<slug>/SKILL.md`), and `AntigravityAdapter` also returns `True` (sharing `.agents/skills/<slug>/SKILL.md`); every other framework emits operational tool docs as reference documents instead. Skill placement comes from two hooks: `skill_output_rel_path(slug)` (agents-dir-relative emit path; default `../` + `tool_doc_rel_path`, overridden by `CodexAdapter` to `../../.agents/skills/<slug>/SKILL.md` and `AntigravityAdapter` to `../skills/<slug>/SKILL.md`) and `skills_dir(agents_dir)` (the skills root; default the `skills` sibling of the agents dir, which `CodexAdapter` overrides to `<root>/.agents/skills`).

**Returns:** `bool`

#### `render_skill_file(content, slug, manifest)`

Post-process a rendered operational tool-doc emitted as a skill. **Default implementation: identity** (returns `content` unchanged). Only frameworks with a first-class skill concept invoke this path; `ClaudeAdapter` (inherited by `GrokAdapter`), `CodexAdapter`, and `AntigravityAdapter` override it to delegate to `_render_markdown_skill`, stripping stray front matter/handoffs and prepending a minimal skill front-matter block (`name` + `description`) for `.claude/skills/<slug>/SKILL.md`, `.grok/skills/<slug>/SKILL.md`, and `.agents/skills/<slug>/SKILL.md`.

**Args:**

- `content` (`str`) — Rendered operational tool-doc body.
- `slug` (`str`) — Tool-doc slug.
- `manifest` (`dict`) — Team manifest.

**Returns:** `str` — Framework-shaped skill content.

#### `tool_doc_rel_path(slug)`

Project-root-relative placement path for an operational tool doc. **Default implementation:** `references/ref-{base}-reference.md` (stripping a leading `tool-` prefix from `slug`). `ClaudeAdapter` overrides it to `skills/{slug}/SKILL.md`, since Claude Code discovers a skill only as a directory containing `SKILL.md`.

**Args:**

- `slug` (`str`) — Tool-doc slug.

**Returns:** `str`

#### `framework_root_prefix()`

Project-root-relative prefix of this framework's root dir. **Default implementation:** empty string (emitted paths are already project-root relative). `ClaudeAdapter` overrides it to `.claude`, used to build display paths like `.claude/skills/<slug>/SKILL.md` from `tool_doc_rel_path`; `GrokAdapter` overrides it to `.grok`.

**Returns:** `str`

#### `required_front_matter_keys()`

Front-matter keys every agent file of this framework must declare. **Default implementation:** empty tuple — this framework asserts no front-matter contract. Every adapter overrides this explicitly so "examined, and the answer is none" is distinguishable from "not yet examined": `CopilotVSCodeAdapter` → `(name, description, user-invocable, tools, model)`; `ClaudeAdapter` → `(name, description, tools)` (it also writes an optional `model`: `claude-fable-5-2` for the orchestrator and `opus` for other template-rendered agents); `CopilotCLIAdapter`, `GooseAdapter`, and `AgentsMdAdapter` → `()` (no front matter at all). `CodexAdapter` inherits `AgentsMdAdapter`'s override. `GrokAdapter` → `(name, description, tools, injectDefaultTools, mcpInheritance)`: the last two make `tools:` the declared exact limit for built-in tools (no live negative test yet; see STABILITY section 6), not for MCP servers, which an agent run with `grok --agent` reaches through `search_tool`/`use_tool` (`mcpInheritance` limits only subagents).

**Returns:** `tuple[str, ...]`

#### `handoff_delivery_mode()`

Describe how the framework receives handoff semantics.

- `native` keeps handoffs inline in the emitted agent file.
- `manifest` strips inline handoff syntax from the visible prompt and, when extracted handoffs exist, preserves routing metadata in `references/runtime-handoffs.json`.
- `none` means no handoff delivery mechanism is emitted.

**Default implementation:** `"native"` when `supports_handoffs()` is `True`, otherwise `"none"`. `ClaudeAdapter`, `CopilotCLIAdapter`, and `AgentsMdAdapter` override this to return `"manifest"` explicitly (`CodexAdapter` overrides it back to `"native"`: its handoffs travel inside each custom agent's `developer_instructions`), since they strip inline handoffs but still preserve extracted routing metadata.

**Returns:** `str`

#### `extract_handoffs(content)`

Extract handoff metadata from rendered agent content before adapter-specific stripping occurs. **Default implementation:** a concrete parser (~75 lines, not overridden by any built-in adapter) that reads YAML `handoffs:` entries from the front matter and the conventional `## Handoff Instructions` body section, then dedupes by `(agent, prompt)`.

**Args:**

- `content` (`str`) — Rendered agent file content before framework stripping.

**Returns:** `list[dict[str, Any]]`

#### `parse_agent_source(content)`

Framework-native source parse for CAI export. **Default implementation:** returns `None`, telling `interop.export_to_cai` to use its standard Markdown path (front-matter name/description, wrapper-stripped body, capability/handoff extraction per framework). `GooseAdapter` overrides this to parse a recipe YAML directly into CAI export fields (name/description/body, mapped capability tokens, `sub_recipes`/`load(...)` handoffs).

**Args:**

- `content` (`str`) — Rendered agent file content.

**Returns:** `dict[str, Any] | None`

#### `framework_extensions_from_sources(parsed_sources)`

Project-level framework-owned config captured on CAI export. **Default implementation:** returns `{}` (no project-level config). `GooseAdapter` overrides this to aggregate every `parse_agent_source` result's recipe config into the CAI document's `framework_extensions.goose` bucket (builtin extension names, `recipe_parameters`/`recipe_response`/`recipe_retry`).

**Args:**

- `parsed_sources` (`list[dict[str, Any]]`) — Every non-`None` `parse_agent_source` result collected during discovery.

**Returns:** `dict[str, Any]`

#### `apply_framework_extensions(manifest, cai)`

Merge this framework's CAI `framework_extensions` bucket into the import manifest stub. **Default implementation:** no-op (no framework-owned config). `GooseAdapter` overrides this to restore recipe configuration (`recipe_parameters`, `recipe_response`, `recipe_retry`, `recipe_extensions`, `recipe_extensions_mode`) at render time.

**Args:**

- `manifest` (`dict[str, Any]`) — Import manifest stub being built.
- `cai` (`dict[str, Any]`) — The CAI document being imported.

**Returns:** `None`

---

### Short sections in `AGENTS.md`

> *Source: `agentteams/frameworks/_agents_md_slim.py`* (integrity-pinned)

Codex reads at most 32,768 bytes of `AGENTS.md`, so every adapter that owns the file writes two sections in short form. `CLAUDE.md` and `copilot-instructions.md` keep the full text.

- **`dev_merge_rule`:** without `.agentteams/dev-merge-authorization.json`, the section says the authorization is not in force. After signing that file, run `--update --merge` to restore the full rule. If the file exists but does not verify, the full rule stays. `--merge-pr` reads the signed file, not this section.
- **`agent_team`:** handles only; `@orchestrator` keeps its line. `--update --merge` keeps an edited list, and the old list in a team with no fence baseline. `--sync` also keeps a longer list already on disk until a native update of that framework shortens it.

Text whose fences do not parse is written unshortened. A first `--sync-init` or a one-off interop from an `AGENTS.md` framework has no source for the descriptions, so its target also lists handles only.

## `CopilotVSCodeAdapter`

> *Source: `agentteams/frameworks/copilot_vscode.py`*

Adapter for GitHub Copilot in VS Code.

- **framework_id:** `'copilot-vscode'`
- **Output format:** `.agent.md` with YAML front matter
- **Handoffs:** Native inline YAML
- **Agents dir:** `<project>/.github/agents/`

Validates and normalizes YAML front matter; preserves all fields defined in the template.

**Current behavior notes:**

- Normalizes front matter while filtering `agents` references to generated team members.
- Supports both `agents:` flow-list and block-list syntax.
- Filters handoff targets to generated team members.
- Preserves original formatting when membership is unchanged to avoid no-op cosmetic drift in generated outputs.

---

## `CopilotCLIAdapter`

> *Source: `agentteams/frameworks/copilot_cli.py`*

Adapter for Copilot CLI.

- **framework_id:** `'copilot-cli'`
- **Output format:** Plain `.md` system prompts
- **Handoffs:** Runtime manifest when handoffs are present (`references/runtime-handoffs.json`)
- **Agents dir:** `<project>/.github/copilot/`

Strips YAML front matter and inline handoff blocks to produce plain Markdown system prompts compatible with the Copilot CLI, while preserving extracted handoff metadata in `references/runtime-handoffs.json` when any handoffs are present.

**Current behavior notes:**

- Handoff extraction happens before stripping so routing metadata can be persisted for runtime use.
- `handoff_delivery_mode()` is `manifest`, meaning routing metadata is delivered via `references/runtime-handoffs.json` rather than inline YAML.

---

## `ClaudeAdapter`

> *Source: `agentteams/frameworks/claude.py`*

- `render_builder_file` maps a canonical builder `tools:` line (written by `write_policy` narrowing) to Claude names, e.g. `Read, Grep, Glob`. Claude Code can't launch a sub-agent whose tool names don't resolve. A builder with no front matter, or no `tools:` / `allowed-tools:` key, raises `ValueError`: Claude would give it every tool (IM item 42).
- An agent with no usable tool scope (no front matter, no inline `tools: [...]` list, or a list that maps to no Claude tool) gets the read-only `Read, Grep, Glob` and a `UserWarning` naming it. `convert_team` also records the warning in `ConvertResult.notices`. Grok shares this mapping.
- Agent files get a default `model:` (`_claude_model.resolve_claude_model`): `claude-fable-5-2` for `orchestrator` and `bridge-orchestrator`, `opus` for every other agent, when the source declares a model Claude cannot read (the templates' Copilot list form). A valid Claude model is kept and an absent key stays absent. `render_builder_file` applies the same rule to the team-builder, so a converted Copilot builder gets `model: opus`.
- An agent file with no `model:` key runs on the session's model. The settings example (`settings.hooks.example.json`) therefore also sets the session `model` (`claude-fable-5-2`) and `env.CLAUDE_CODE_SUBAGENT_MODEL` (`opus`, for Claude Code's built-in agents and agents with no `model:`), via `_claude_model.inject_session_model`. It takes effect once merged into `.claude/settings.json`; `settings.local.json`, `ANTHROPIC_MODEL`, `--model` and `/model` still override the session model.

Adapter for Claude Projects.

- **framework_id:** `'claude'`
- **Output format:** Claude front matter `.md` (`CLAUDE.md`-compatible)
- **Handoffs:** Runtime manifest when handoffs are present (`references/runtime-handoffs.json`)
- **Agents dir:** `<project>/.claude/agents/`

Strips VS Code YAML and inline handoff blocks, then injects Claude-compatible front matter and preserves Markdown body content. Extracted handoff metadata is emitted separately in `references/runtime-handoffs.json` when any handoffs are present.

**Current behavior notes:**

- Uses manifest-based handoff delivery (`references/runtime-handoffs.json`) for routing semantics.
- Performs framework-specific output shaping while preserving rendered prompt body intent.

---

## `GooseAdapter`

> *Source: `agentteams/frameworks/goose.py`*

!!! note "Beta"
    The `GooseAdapter` is in **beta**: generate, convert, bridge, and interop-to-Goose are all supported and validated against the Goose CLI (see [interop.md](interop.md) for the CAI-to-Goose import path — handoffs render as `sub_recipes`, tool scopes as `recipe_extensions`), but convert from `claude`/`copilot-cli` sources currently yields flat recipes. Its API and emitted-artifact shapes are **not yet covered** by the [stability policy](https://github.com/jlcatonjr/agentteams/blob/main/STABILITY.md) and may change in a minor release.

Adapter for Block / AAIF Goose recipes.

- **framework_id:** `'goose'`
- **Output format:** Goose recipe YAML (`.goose/recipes/*.yaml`), schema version `1.0.0`
- **Handoffs:** Native, encoded inline in the recipes — orchestrator handoffs become `sub_recipes` (with the `summon` platform extension); every deeper edge becomes a `summon` `load("<slug>")` reference (Goose forbids nested delegation). **No** `references/runtime-handoffs.json` sidecar.
- **Agents dir:** `<project>/.goose/recipes/`
- **Instructions:** the team brief is written to the repo-root `AGENTS.md` (via `finalize_output_path`), and a `.goosehints` integrator (`@AGENTS.md` + operational notes) is emitted via `extra_output_files`.

Transforms each rendered Markdown agent into a recipe (`title`/`description`/`instructions`/`extensions`/optional `sub_recipes`). The team-builder is wrapped as a runnable `team-builder.yaml` recipe via the `render_builder_file` hook. `get_file_extension('agent')` and `'builder'` both return `.yaml`.

**Current behavior notes:**

- `supports_handoffs()` is `True`; `handoff_delivery_mode()` is `'native'`.
- One delegation layer only (Goose constraint); deeper structure is preserved as in-context `summon` `load(...)` references, not nested delegations.
- **Legacy tool recipes.** Brief tools are emitted as documents, never agents, so a fresh orchestrator never lists a `tool-<name>` sub-recipe. Under `--update --merge` (and `--check`), a legacy `tool-<name>.yaml` still on disk keeps its orchestrator `sub_recipes` entry, with a stderr notice that it is a legacy recipe agentteams no longer regenerates. `--overwrite` removes the file (after a verified backup) and the entry; deleting the file removes the entry on the next update.
- **AGENTS.md ownership** (`guard_rendered_files` → the pinned `_agents_md_ownership.goose_agents_md_decision`). `render_instructions_file` opens the file with a generated notice (`GOOSE_AGENTS_MD_MARKER`), so a later run classifies it as `goose`. Native generation, convert and interop all go through the guard:

  | Existing `AGENTS.md` | What goose does |
  |---|---|
  | Absent, or goose-generated | Writes the render (through `--merge` / `--overwrite` as usual), carrying the other targets' existing co-owner fences over in their on-disk order (`grok_runtime`, and Codex's `codex_write_policy`: `CO_OWNER_FENCE_IDS`); a duplicated or unbalanced one makes it skip the file with a warning |
  | agentteams-fenced with no marker and a fence other than a co-owner fence (a legacy goose render) | Adopts it, with a notice |
  | Hand-written, a legacy unfenced goose render (indistinguishable), or fenced only by co-owner fences (`grok_runtime`, `codex_write_policy`) | Never written; a warning says to remove `AGENTS.md` and re-render to hand it to goose |
  | Codex, Grok or agents-md generated | Never written; same warning |
  | A symlink (itself or `.goose`/`.goose/recipes`), unreadable, malformed fences, or outside the project | Never written |

---

## `AgentsMdAdapter`

> *Source: `agentteams/frameworks/agents_md.py`*

Adapter for the cross-tool `AGENTS.md` standard.

- **framework_id:** `'agents-md'`
- **Output format:** Agent files: `.agents/<slug>.md` (plain Markdown, no front matter); Instructions: repo-root `AGENTS.md`
- **Handoffs:** Inline handoffs removed from the body; routing preserved in `references/runtime-handoffs.json` (`handoff_delivery_mode()` is `'manifest'`)
- **Agents dir:** `<project>/.agents/`

`AGENTS.md` is an emerging cross-tool standard (Agentic AI Foundation / Linux Foundation, formed Dec 2025) read by many AI coding tools (Continue, Cursor, Cline, OpenAI Codex, Zed, Aider, Gemini CLI, Jules, and more). `--framework agents-md` emits one well-formed, framework-neutral `AGENTS.md` — the team brief: overview, conventions, agent roster + orchestrator routing — as the canonical entry those tools consume, plus the full per-specialist team under `.agents/` for humans and agentteams' own tooling. The standard consumers read only `AGENTS.md`; `.agents/<slug>.md` files are detail files for humans/version-control, so `AGENTS.md` carries its rules and routing itself. It lists agents by handle only; see [Short sections in `AGENTS.md`](#short-sections-in-agentsmd).

**Current behavior notes:**

- `render_agent_file` strips the VS Code YAML front matter and handoff blocks, rewrites `.github/agents` path references to `.agents` (except on a line that also names another surface's agents directory, such as `.claude/agents` or `.goose/recipes`: that line is a cross-surface list and is left as written, so Copilot stays in it; the same exception applies to the instructions file and to the Codex, Grok, Antigravity and WASM adapters), and prepends a `# {Name}` heading; idempotent on re-render (no compounding duplicate headers).
- `render_instructions_file` neutralizes the Copilot-authored instructions template — strips the leading SECTION-MANIFEST comment, retitles off "Copilot Instructions", rewrites paths, rewords Copilot-specific phrasing — while preserving the AGENTTEAMS fence markers.
- `finalize_output_path` maps the planned instructions path to the repo-root `AGENTS.md`.
- `required_front_matter_keys()` is `()`, stated explicitly rather than left as an unexamined default.
- Shared-namespace note: `--framework goose` also writes a repo-root `AGENTS.md`; if a project uses both, the emitted file carries a one-line generated notice to that effect (see `references/bridge-refresh-safety.md`).
- **Ownership guard:** `guard_rendered_files` applies `_agents_md_ownership.agents_md_decision` to the repo-root `AGENTS.md` only. It writes a file that is absent or generated by agents-md, carrying over any co-owner fence (`grok_runtime`, `codex_write_policy`). It leaves a Codex-, Grok- or goose-generated file, a hand-written one, or one fenced without a marker untouched with a notice. When the `.agents` dir itself is a symlink, the guard does not write `AGENTS.md` (the dir may not be where it appears); the `.agents/*.md` files are still written through it, as before. `--overwrite` does not bypass the guard. The `.agents/*.md` files are otherwise unaffected.
- Generate-only: not a `--convert-from` / `--interop-from` / `--bridge-from` target — the CLI rejects those combinations.

---

## `CodexAdapter`

> *Source: `agentteams/frameworks/codex.py`*

Adapter for the OpenAI Codex CLI. Emits each agent as a Codex **custom agent**, a TOML file under `.codex/agents/`. Subclasses `AgentsMdAdapter` only for the framework-neutral `AGENTS.md` rendering.

- **framework_id:** `'codex'`
- **Output format:** Agent files: `.codex/agents/<slug>.toml`, with keys `name` (the slug; authoritative over the file name), `description`, `developer_instructions` (a TOML multi-line string), and `sandbox_mode` (`"workspace-write"` when the canonical tools declare `edit`, otherwise `"read-only"`; omitted for a non-canonical or missing tool list). `sandbox_mode` is a declaration, not enforced (see below). `model` and `model_reasoning_effort` only when the brief's `agent_runtime` sets them (otherwise the session's apply; see [`agent_runtime`](agent-runtime.md)). No provider or approval keys. Instructions: repo-root `AGENTS.md`, written in full only when absent or already Codex-generated (under `write_policy: "orchestrator-only"`, a goose-generated one gets Codex's `codex_write_policy` block; see below).
- **Handoffs:** `native`. Translated into a "Hand off to" list inside a fenced `codex_translation` block in `developer_instructions`, and parsed back by `parse_agent_source`. No sidecar.
- **Agents dir:** `<project>/.codex/agents/` (`normalize_output_path` appends it to a project-root `--output`)

**Current behavior notes:**

- `tools:` is stated as a self-imposed limit, carried verbatim (Codex does not enforce tool grants). Codex ignores a spawned agent's `sandbox_mode` (codex-cli 0.160.1 drops it when it loads the role), so the session's sandbox, or agentteams' launcher when Codex is run through `.codex/confined-run.example.sh`, governs every agent. The key is still emitted as a declaration, labelled not enforced, because the `AR_WRITE_POLICY` audit reads it. **Per-role limits on Codex are instruction-level only**, except under `write_policy: "orchestrator-only"` (see Role gate below).
- An agent whose canonical tools include `read` or `search` but neither `execute` nor `retrieval` (those already run commands) also gets a **Reading on Codex** section. Codex has no separate read tool, so reading goes through the shell. The section allows read-only commands only (`cat`, `head`, `tail`, print-only `sed -n`, `ls`, `rg`, `grep`, `find`, `wc`), allows no shell operator but `|` between them, and names the forms that write or run code: `sed -i`/`-I`/`-f`/`w`/`e`, `rg --pre`/`--hostname-bin`/`-z`, `find -exec`/`-delete`/`-fprint*`, `tee`, and any other program. It also limits reads to the workspace and names the secret stores never to read (`~/.config/agentteams/`, `~/.ssh/`, `.env`, credential stores). Because Codex does not enforce `sandbox_mode`, the list is the guard.
- An agent whose canonical tools include `execute` or `retrieval` (it already runs commands, so it reads through the shell too) gets a **Secrets on Codex** section with the same secret-store line: read only inside the workspace, and never `~/.config/agentteams/`, `~/.ssh/`, `.env` or credential stores.
- Exactly one title H1: the body's own H1 is kept, and `# {name}` is added only when the body has none.
- `guard_rendered_files` (and the interop import) skip an existing repo-root `AGENTS.md` that was not generated for Codex, with a notice. `AGENTS.override.md` is never emitted.
- **Write-policy co-ownership** (`_agents_md_ownership.codex_write_policy_decision`). Under `write_policy: "orchestrator-only"` with Codex in scope (in `write_policy_frameworks`, or unscoped), the top-level Codex session reads its dispatch and proposal instructions ("Write Policy: You Are the Orchestrator") from `AGENTS.md`:

  | Existing `AGENTS.md` | What Codex does under the switch |
  |---|---|
  | Absent, or Codex-generated | Writes the render, section included |
  | goose-generated | Adds or refreshes only the `codex_write_policy` fence, via `upsert_fenced_block` (with `--merge` or `--overwrite`); every byte outside it stays goose's, and goose's re-render carries the fence over |
  | Hand-written, Grok, agents-md, legacy-fenced or unsafe | Never written; a `MISSING` notice names the absent section, and the block is written to `.codex/examples/AGENTS.codex-write-policy-block.md` to paste in (not when `.codex/examples` is a symlink) |

  With the switch off, nothing changes: a non-Codex `AGENTS.md` is left untouched, and a stale `codex_write_policy` block in a goose file is named in the notice.

  The fence carries `CODEX_WRITE_POLICY_SCOPE_NOTE` under its heading: the section applies to Codex sessions only, and Grok and Goose sessions reading the shared file ignore it (#249).
- An interop import keeps `.github/agents/...` paths as they are, because interop does not copy references. Native generation rewrites them to `.codex/agents/...`, except on a line that also names another surface's agents directory (a cross-surface list, left as written).
- Codex loads `.codex/agents/**/*.toml` only, so reference docs under `.codex/agents/references/` are ignored by Codex.
- `codex exec --ephemeral` breaks custom-agent spawning in codex-cli 0.160.1 ("collab spawn failed: ... no rollout found for thread id"): spawned agents need the session's rollout. Run multi-agent teams without `--ephemeral`. Observed in mathAgents' live check, 2026-10-07.
- MCP servers are configured separately in `.codex/config.toml`, emitted by [`codex_mcp_emit`](codex-mcp-emit.md) when the `codex:mcp` host-feature token is enabled and the project declares `mcp_servers[]`.

**Launcher mode (`codex:sandbox`, Phase 1a):**

- A `confined`/`exclusive` `privilege_profile` expands to the `codex:sandbox` host feature. `extra_output_files` then adds `.codex/confined-run.example.sh` on Linux and macOS, after the framework-neutral launcher `sandbox/confine-run.sh` that `super()` emits. The runner is an inert, operator-run example; agentteams never runs it. Before launch it validates `CODEX_HOME` (strictly under `~/.config/agentteams/codex-home/` or outside `~/.config/agentteams`; never `$HOME`, inside the project, or an ancestor of either), creates `config.toml`, `hooks.json`, `AGENTS.md`, `AGENTS.override.md` and the `rules/`, `prompts/`, `skills/`, `plugins/` dirs empty if absent, and protects them (`plugins/` holds installed plugin code), so a confined agent can't plant config Codex honours on its next run. An `exclusive` team's `protected_read_paths` become `--exclude`, through `_write_roots.runner_exclude_flags`, shared with the Goose runner. A `~/` path is spelled `"$HOME"/…`, because the launcher doesn't expand `~`. A bare `~` or a `~user/…` path is skipped, with a runtime note. Its `workspace_write_roots` become `--writable`.
- Codex's own sandbox cannot nest inside the launcher, so the runner starts `codex --sandbox danger-full-access` inside `sandbox/confine-run.sh`, and the launcher is the boundary. Writes reach only the project root and `CODEX_HOME`. The agentteams control plane, the prompt roots, `.agentteams/` and `CODEX_HOME`'s stubbed config, hooks, instructions and `plugins/` (listed above) are read-only, and credential directories, including `~/.config/agentteams/keys`, are masked.
- `CODEX_HOME` must be writable, so it defaults to a per-project directory outside the repo, `$HOME/.config/agentteams/codex-home/<project>` (override: `AGENTTEAMS_CODEX_HOME`). The runner refuses a `CODEX_HOME` under the key directory, inside the project, or at `$HOME` or above. Authenticate it once outside the launcher (`CODEX_HOME=<dir> codex login`).
- Egress defaults to `host`, because Codex needs its API (`CODEX_CONFINE_EGRESS` overrides it; the launcher's `--egress proxy --proxy ADDR:PORT` gives a loopback proxy instead).
- Every agent command inherits the launcher's write access, `CODEX_HOME` included. The launcher bounds the whole session, not one role. Generation can't verify that Codex is actually launched through the runner.
- **Self-probe.** The runner launches `bash -c "$SELF_PROBE" … codex …` inside the launcher, and the probe `exec`s Codex, so both run under the same profile. Before Codex starts, the probe checks from the inside that the signing-key dir lists empty or is unreadable, that a legacy `*.pem` key is unreadable, that `.agentteams/` can't be written, that `.codex/` and `CODEX_HOME`'s `config.toml`/`hooks.json` can't be written, and, under the role gate, that `.codex/hooks.json` and the gate itself can't be written. Any failure exits 3 without starting Codex. Whether those paths exist is read outside the launcher, because inside, a denied path can look absent.
- `write_policy: "orchestrator-only"` (and `write_policy_frameworks: ["codex"]`) is accepted on codex when `codex:sandbox` is in effect, which takes an explicit `confined`/`exclusive` profile. Its key custody relies on the launcher masking the key directory, so it holds only when Codex runs through the runner. Generation prints that it can't verify the launch.

**Role gate (`write_policy: "orchestrator-only"`, Phase 1b):**

- Codex passes a PreToolUse hook the calling agent's `agent_type` and `agent_id` for every call a spawned agent makes, and neither for the top-level session (probed live on codex-cli 0.160.1). Under the policy, `extra_output_files` also emits `.agentteams/bin/codex-role-gate.py` (pinned package data), the read-only file server Goose uses under the policy (`.agentteams/bin/goose-readfs-mcp.py`), and `.codex/hooks.json`, which runs the gate before every tool call as `"$AGENTTEAMS_PYTHON" -I -S "$AGENTTEAMS_ROOT/…" || exit 2` with a 60-second `timeout`. The gate's files come from `_codex_role_gate_emit` (integrity-pinned).
- Live probes found that every spawned-agent tool reaches PreToolUse tagged with the agent's role: shell, `apply_patch`, web search, spawn and send-message. A generic subagent is tagged `default`. The gate allows the top-level session (no `agent_type`, no `agent_id`) everything. Any call with an `agent_type` or `agent_id` may use only `mcp__agentteams_readfs__{read_file,list_dir,find,grep,stat}`. Any event other than PreToolUse, or a call without `AGENTTEAMS_CODEX_CONFINED=1` (set by the runner), is denied. Codex blocks on exit 2 and lets a call through on exit 1, so every deny, malformed input and internal error exits 2, and `|| exit 2` covers a missing interpreter or file.
- Before launch, the runner resolves `codex` once to an absolute path (following symlinks) and refuses one inside the project, `CODEX_HOME` or a write root; the launcher then starts that same path (`AGENTTEAMS_CODEX_BIN`). It refuses to start unless that path's `--version` prints exactly `codex-cli <v>` and one newline (compared byte for byte), exits 0 within 10 seconds, and `<v>` is in `CODEX_TESTED_VERSIONS` (`_codex_role_gate_emit`; today `0.160.1`, the version the hook contract was probed on). Any other version, output, exit or a timeout refuses with exit 2 and an install hint; nothing accepts an untested version short of adding it to the tuple after re-running the probes, which re-pins the module. The WASM-mode gate runs the same check; a runner without a gate does not. The runner also refuses to start unless the gate, the server and `.codex/hooks.json` match their pinned sha256 (and aren't symlinks). It resolves an absolute `python3`, or `AGENTTEAMS_CODEX_PYTHON`, outside the launcher, refuses one inside the project, `CODEX_HOME` or a write root, and passes it as `AGENTTEAMS_PYTHON`. It also refuses a project `.codex/config.toml` that mentions `agentteams_readfs` in any form, and any nested `subdir/.codex/hooks.json` or `config.toml`, matched case-insensitively and including symlinks and a symlinked `.codex` dir, because that config would apply to a session started below the root. `plugins` keys in `CODEX_HOME/config.toml` join the advisory security-relevant-keys warning. It writes the server's `[mcp_servers.agentteams_readfs]` entry into an empty `CODEX_HOME/config.toml`, or requires it in an operator's own config verbatim, exactly once and as one block. It also passes `--dangerously-bypass-hook-trust`, since Codex otherwise skips untrusted project hooks and the runner keeps `config.toml`, where trust is recorded, read-only. The hook files are read-only inside the launcher (`.codex/` is a prompt root; `.agentteams/` is protected).
- Non-orchestrator agents get a **Reading on Codex (role gate)** section naming those tools instead of the shell allowlist.
- `guard_rendered_files` never overwrites an operator's own `.codex/hooks.json`, meaning a symlink, non-JSON, or any hook that doesn't run the gate. It prints a notice instead, and the runner then refuses to start.
- **Label.** This is harness-level, like Claude's tool grants. It holds while Codex runs the hook, which only the runner arranges, and it relies on Codex's undocumented hook input. Residual: Codex lets a call through when a hook times out (probed live), so the gate is kept fast (stdlib, capped stdin, no other I/O). The OS boundary is still the launcher.
- **Derived outputs.** A checking command's generated outputs (for example `lean/.lake`, gate reports) are writable whenever the session, or the launcher's workspace root, is writable, and blocked for every agent in a read-only session. Codex 0.160 has no per-agent write grant, so these outputs can't be opened to one role only.
- Nested-directory `AGENTS.md` placement (subdirectory-scoped refinements) is documented but not yet built.

## `GrokAdapter`

> *Source: `agentteams/frameworks/grok.py`* (helpers: `_grok_tool_scoping.py`, `_agents_md_ownership.py`, both integrity-pinned)

Adapter for xAI Grok Build (the `grok` CLI). Subclasses `ClaudeAdapter`, because Grok Build reads Claude Code's agent format. **Beta.**

- **framework_id:** `'grok'`
- **Output format:**
  - Agent files: `.grok/agents/<slug>.md`, with YAML front matter `name`, `description`, `tools`, an optional `disallowedTools`, then `injectDefaultTools: false` and `mcpInheritance: none`, then the body with handoffs removed.
  - Instructions: the shared repo-root `AGENTS.md`, with a Grok ownership notice and a fenced `grok_runtime` block.
  - Builder: `.grok/agents/team-builder.md`, from `builder/team-builder-grok.template.md`.
- **Handoffs:** `manifest` (inherited from Claude; `references/runtime-handoffs.json`).
- **Agents dir:** `<project>/.grok/agents/` (`normalize_output_path` appends it to a project-root `--output`).
- **Skills:** `.grok/skills/<slug>/SKILL.md`.

**Current behavior notes:**

- **Tools are translated fail-closed** (`_grok_tool_scoping.translate_grok_tools`; `to_grok_tools` returns just the value): Claude names pass through, `Task` becomes `Agent`, and `TodoWrite` is dropped. A **scoped** entry (`Bash(cmd:*)`, `Agent(type)`, any `Name(...)`) is never emitted, because Grok Build 1.0.52 ignores the scope and widens the agent: a scoped allow entry (and `MCPTool`, which makes grok discard the whole list) is dropped, a scoped deny becomes the whole tool, and every deny is applied by leaving the tool out of `tools:` because grok ignores `disallowedTools`, each with a `[GROK-SCOPE]` notice on stderr, in interop notices and in the build log (`grok_tool_notices`). An unknown name, an allow-list that translates to nothing (Grok reads an empty list as "inherit every tool"), a deny-list that removes every allowed tool, or an untranslatable `disallowedTools` entry raises `ValueError`. `guard_rendered_files` also names any existing `.grok/agents` file that still carries a scoped entry. `model` and `permissionMode` are not emitted.
- **`name:` values are byte-identical to the Claude render** (operator decision D4). Grok always loads `.claude/agents/` too; which body runs when two agents share a `name:` is not confirmed at runtime (G15), so both teams are regenerated together. `guard_rendered_files` prints a notice for:
  - a name mismatch with the on-disk Claude twin
  - Claude agents with no Grok twin
  - a slug that shadows a Grok built-in type (`general-purpose`, `explore`, `plan`)
  - a gitignored `AGENTS.md`
- **AGENTS.md co-ownership** (operator decision D2; `_agents_md_ownership.classify_agents_md`):

  | Existing `AGENTS.md` | What Grok does |
  |---|---|
  | Absent, or Grok-generated | Keeps the full render |
  | Codex, goose, agents-md, or agentteams-fenced | Adds or refreshes only the `grok_runtime` fence, via `upsert_fenced_block`; every byte outside it is untouched |
  | Hand-written, unfenced | Never written; the block is emitted to `.grok/examples/AGENTS.grok-block.md` instead |
  | A symlink (itself or a parent such as `.grok`/`.grok/examples`), unreadable, malformed fences, or outside the project | Never written |

  `CodexAdapter` uses the same classifier, and it leaves a Grok- or goose-generated `AGENTS.md` alone, except for its own `codex_write_policy` block in a goose file under `write_policy: "orchestrator-only"`.
- **`extra_output_files`:**
  - always: the framework-neutral baseline plus `.grok/hooks/README.md`, which keeps the launcher-protected dir present
  - when confinement is requested (`grok:sandbox`, or a confined/exclusive profile) on Linux/macOS: `_grok_sandbox_emit.grok_sandbox_output_files` adds `.grok/sandbox.toml`, `.grok/confined-run.example.sh` and the advisory hook gate (`agentteams-gate.json` + `agentteams-gate-shim.py` + `constitutional-gate.py`)
  - Claude's own hook, settings example and runner files are never emitted under `.grok/`
  - the guard refuses any of these through a symlink, and never overwrites an existing profile, runner, hook JSON or shim that lacks the `agentteams-managed` marker, or a gate copy that lacks the gate template's own opening docstring
- **Refused combinations:** `write_policy: "orchestrator-only"` (rendering a runner grant raises), and convert and bridge (as target; grok is never a bridge source). Interop target/source and absorb source are supported (Phase 3, codex posture); interop writes the repo-root `AGENTS.md` only through `guard_rendered_files` (`agentteams/_interop_grok.py`).
- **Control plane:** `.grok` is protected alongside the other team dirs (team key `grok`):
  - the write roots, plus `~/.grok` as a protected home path
  - the prompt roots (`.grok`, `.agents/skills`)
  - the Claude block's sibling `Edit` denies
  - the goose Seatbelt profile and the launcher's `TEAM_DIRS_REL`, `CONTROL_PLANE_REL` (`.grok/config.toml`, `.grok/sandbox.toml` and `.grok/confined-run.example.sh` are protect-if-present) and `CONTROL_PLANE_DIRS_REL` (the whole `.grok` dir, Phase 2)
  - `signing_switch` and `projection_marker`
- **Version pin:** `FORMAT_SPECS["grok"].pinned_version`, a new `FormatSpec` field. It is the only place the version appears.

## `frameworks._wasm_wiring` — WASM MCP wiring (P11)

Where each framework launches the `agentteams_wasm` MCP server (WASM sandbox plan P11, decision D8). The server and
its entry builders are [`wasm_mcp`](wasm-mcp.md) (P10); this module decides, in one place, **who** gets a copy and
**where** it is written, so the renderers, the control-plane write protection (METAPLAN R1) and `--check-wiring`
can't drift apart. It never claims enforcement: whether a wired server is enforced is P13's `wasm_enforcement`.

> Source: `agentteams/frameworks/_wasm_wiring.py` (integrity-pinned). It imports only the P01/P00 state modules and
> `wasm_mcp`, never a P13 or P14 module.

### Who gets a copy

Only while WASM is on (`--wasm-sandbox on` or the brief's `wasm_sandbox.enabled`), and only for agents that
`wasm_config.wasm_eligible` accepts: the agent holds an execute-class tool (D12). A read-only auditor without a shell
never gets `run_wasm`. With WASM off nothing is recorded or emitted, so renders are byte-identical.

### Per framework

| Framework | Status | What is emitted |
|---|---|---|
| claude | `wired-per-agent` | Each eligible subagent's front matter gains its own `agentteams_wasm` entry in `mcpServers:` (after `agentteams_runner` when both are present) and `mcp__agentteams_wasm__run_wasm` in `tools:`. The top-level session is not wired: `.claude/mcp.agentteams-wasm.example.json` is an inert example the operator merges into `.mcp.json`. |
| goose | `wired-per-agent` with `goose_tool_scoping: grant`; `not-wired` under legacy scoping | The recipe's `extensions:` gains the exact `agentteams_wasm` stdio extension (`available_tools: [run_wasm]`). Honoured on a direct `goose run --recipe`; a `delegate` cannot add it. Legacy scoping has no per-recipe allowlist to rely on. |
| codex | `wired-shared` | One compute-only `--agent _session` table in `.codex/config.toml`, configured with `default_tools_approval_mode = "prompt"` (`"auto"` under the opt-in `codex:wasm-auto-approve` host feature, the gated `mcp-approval-auto:codex` relaxation; a default the host applies; agentteams does not verify it is enforced), through `codex_mcp_emit`'s `first_party_tables` hook. The hook admits only that exact table: keys `command`/`args`/`default_tools_approval_mode` (exactly the mode `first_party_approval_mode` selects), the command one of `runner_mcp.SYSTEM_PYTHONS`, and args an element-for-element compute-only launch (`wasm_mcp.is_session_launch`, the check Grok's `keep_if_exact` uses). No `codex:mcp` token is needed (turning WASM on is the opt-in); without it, an existing config's other `[mcp_servers.*]` tables refuse the write instead of being dropped. |
| copilot-vscode | `example-only` | Inert `.vscode/mcp.agentteams-wasm.example.json` (`servers` / `stdio`). `run_wasm` is not added to agent `tools:`; the custom-agent MCP tool spelling is unverified. |
| copilot-cli | `example-only` | Inert `.github/mcp.agentteams-wasm.example.json` (`mcpServers` / `local`). Per-agent `mcp-servers` in CLI agent profiles is unverified. |
| grok | `example-only` | Inert `.grok/mcp.agentteams-wasm.example.toml` (`[mcp_servers.agentteams_wasm]`, `command` / `args`). The operator merges the table into `.grok/config.toml` outside the agentteams-managed block; Grok loads it once the folder is trusted. No `[permission]` ask rule covers it. A render where `grok:mcp` wires any server keeps the merged table only while it equals that render's example exactly; a copy that differs (a widened `--read`/`--scratch` grant, an extra key, a quoted header, or WASM off) is replaced and reported, so check the example against a fresh render and merge it again. Grok's sandbox profile cannot write-protect the example (a `deny` also blocks reads): only the agentteams launcher (`.grok/confined-run.example.sh`, the default launcher mode) makes `.grok` read-only to a session. In profile mode (`GROK_CONFINE_MODE=profile`) a session can edit the example and `.grok/config.toml` alike, so merge only from a fresh render, after a diff; the example's header says so. Custom agents keep `mcpInheritance: none`, so whether they see it is untested. |
| agents-md | `instructions-only` | Nothing (no MCP channel). |

**Where the server runs.** Operator spike B (2026-11-01, dev wasmtime 36.0.16) showed that Claude Code (with its
session sandbox on or off) and Goose both launch stdio MCP servers *outside* their own session sandbox; the server
then applied its own nested Seatbelt profile around wasmtime (`os_confinement: "nested"`). So on these hosts the
session sandbox does not confine the server: its own nesting, and the shell-side `denyWrite` of every config file that
carries its launch flags, are what protect it.

Operator spike 07 (2026-11-03, wasmtime 36.0.20, macOS) made one `run_wasm` call from each other host's top-level
session:

| Host | Host sandbox | `os_confinement` |
|---|---|---|
| Codex (`codex exec`) | `workspace-write` (default) | none: the call is blocked, because non-interactive `codex exec` cannot answer the `prompt` approval (with `codex:wasm-auto-approve` the table is `auto` and the call is not blocked at the prompt; not re-spiked) |
| Codex | `danger-full-access`, or bypass approvals and sandbox | `nested` (Seatbelt) |
| Copilot CLI | off (default) | `nested` (Seatbelt) |
| Copilot CLI | `--sandbox` | `none` (`unavailable:darwin`): the server runs inside the host's Seatbelt, so read-only mounts fall back to a snapshot |
| Copilot VS Code | agent mode | `nested` (Seatbelt), after an approval prompt |
| Grok (`grok -p`, `--always-approve`) | `--sandbox off` | `nested` (Seatbelt) |
| Grok | `--sandbox workspace` | `none` (`unavailable:darwin`), as for Copilot CLI |

So where a host runs MCP servers inside its own sandbox, that sandbox is the only OS layer, and the result says so
(`os_confinement: "none"`). Linux hosts and custom agents were not measured.

Hosts with one shared copy (codex, copilot-vscode, copilot-cli, grok) refuse a widened `wasm_sandbox.agents` grant at
render time instead of downgrading it (I3). agentteams never writes a live `.mcp.json`, `.vscode/mcp.json` or
`.github/mcp.json`, and never adds the server's table to `.grok/config.toml`.

Where the server is installed (claude, codex, copilot, grok, goose when wired), the text bundle is emitted with the team and
the binary deny probe is written after the emit by `install_binary` (the emit phase writes text only).

### The manifest record

```json
"wasm_wiring": {
  "protected_config_paths": [".claude/mcp.agentteams-wasm.example.json", ".claude/agents/navigator.md"],
  "frameworks": {
    "claude": {"status": "wired-per-agent", "agents": ["navigator"], "grant_scope": "per-agent",
               "reason": "...", "verified": true, "config_paths": ["..."]}
  }
}
```

`protected_config_paths` lists every emitted file that launches the server. `_control_plane_protect` adds each one to
the session sandbox `denyWrite` (so a sandboxed shell cannot rewrite the launch flags) and an `Edit(/<path>)` deny.
`verified` is false wherever the host format or behaviour is unverified, and such a row never says "wired". The
generator prints one `[WASM-WIRING]` line per render; unverified and not-wired rows also become `advisories`.

### The R1 check

`scan_launching_configs(root)` scans the known MCP config locations on disk (Goose recipes recursively, `*.yaml`,
`*.yml` and `*.json`, within a depth and file-count bound) for files that launch the server. JSON (JSONC comments
allowed) and TOML are parsed and matched by the strings under their `command` / `cmd` / `args` keys; YAML and agent
front matter are searched with their `\x` / `\u` / `\U` escapes and escaped line breaks decoded, so no escape hides
the server's path. Nothing is skipped: a symlinked file or directory, a non-regular, unparseable or oversized file
and a tree past the bounds are returned as `unsafe` and always reported as not protected.

The scan runs whatever the WASM switch. With WASM off (or on a framework that wires nothing), every launching config
is reported as not protected, since no deny was emitted for it (`unprotected_config_problems`). With WASM on,
`wasm_mcp.control_plane_advisory` and `claude.verify_sandbox_wiring` (`--check-wiring`) union the launching files with
the manifest's list, so a file the manifest does not name (a hand-merged `.mcp.json`, a manifest-less check) still has
to be in the live `denyWrite` (itself or a denied ancestor directory) and, on Claude, behind an `Edit` deny; on Goose
the Seatbelt profile's `file-write*` rules are parsed (last match wins; comments and allow rules never count as a
deny). Otherwise the control plane is reported as agent-writable.

With WASM on, a render whose agents dir is not the framework's canonical one (`.claude/agents`, `.goose/recipes`,
`.codex/agents`, `.github/agents`) is refused (`agents_dir_problem`): the protected paths would miss the real files.

### Functions

| Function | Purpose |
|---|---|
| `wasm_on(manifest)` | The WASM switch, without building grants. |
| `wiring_row(manifest, framework)` | The framework's record row, created on first use; None when WASM is off. |
| `wasm_agent_entry(manifest, framework, slug, tools)` | Launch args for an eligible agent's own copy (claude, goose), recording it as wired and protected. |
| `output_files(manifest, framework)` | The server, text bundle and inert example for `extra_output_files`. |
| `codex_first_party_tables(manifest)` | The Codex `first_party_tables` argument. |
| `grok_kept_tables(manifest)` | The Grok `keep_if_exact` argument: the inert example's `agentteams_wasm` table, computed (None when WASM is off). Creates no wiring row. |
| `install_root(framework, path)` | The root the emit installed the server under (the grandparent of a canonical agents dir passed as `--output`). |
| `agents_dir_problem(manifest, framework, team_dir)` | Why a non-canonical agents dir cannot carry the WASM wiring, or None. |
| `install_binary(manifest, project_root)` | Writes the bundle's binary deny probe beside the server installed at `project_root`; refuses when it is not there (never searches a parent). |
| `unhonoured_grants(manifest, framework, state)` | Widened grants a shared-copy host cannot honour. |
| `report_line` / `print_report` | The `[WASM-WIRING]` line; `print_report` also refuses unhonoured grants. |
| `scan_launching_configs(root)` | The disk scan: a `ConfigScan` of launching and unsafe (uncheckable) paths. |
| `launching_config_paths(root)` | Every launching or uncheckable config on disk (the R1 truth source; fail closed). |
| `unprotected_config_problems(root, off_reason, scan)` | Uncheckable configs, and (with `off_reason`) every launching one, as not-protected messages. |
| `covered(path, entries)` | Whether a path or an ancestor is in a deny list. |
| `check_wiring_problems(root, framework, manifest)` | `wasm_mcp.wiring_problems` where this framework installs the server (or WASM is off); elsewhere, every launching config as not protected. |

## `WasmAdapter`

> *Source: `agentteams/frameworks/wasm.py`* (helpers: `_wasm_tool_scoping.py`, `_wasm_team_docs.py`; format and loader in `agentteams/wasm_agent/team.py`; all integrity-pinned)

Adapter for agentteams' own WASM agent runtime (plan P08). Not a vendor CLI: the rendered team is run by
`agentteams --run-wasm-agent`. **Beta.** User guide: [WASM agent runtime](../wasm-agent-runtime.md).

- **framework_id:** `'wasm'`
- **Output format:**
  - Agent files: `.agentteams-wasm/agents/<slug>.md` with exactly `name`, `description` (JSON-quoted), `tools`
    (runtime vocabulary), `model` (a tier from `model_routing.agent_tier`, never a model id) and `delegates` (team
    members the agent may delegate to), then the body with handoffs removed.
  - Instructions: `.agentteams-wasm/TEAM.md` (neutralised like `AGENTS.md`).
  - `extra_output_files`: the neutral baseline plus `../grants.json` (from `sandbox_state.wasm_grant_for` only),
    `../runtime.json` (`wasm_agent.team.runtime_record`) and `../README.md`.
  - Post-emit: `lock_wasm_team(manifest, output_dir)` (called from `cli/generate_helpers._emit_privilege_artifacts`
    on every write path; a no-op for other frameworks) runs `write_team_lock(agents_dir)`, which hashes the team into
    `.agentteams/wasm-team.lock.json`. A lock that cannot be written fails the render (`Error:` line, exit 1).
- **Handoffs:** `manifest`. **Agents dir:** `<project>/.agentteams-wasm/agents/` (`normalize_output_path` appends it).
- **`required_front_matter_keys()`:** `(name, description, tools, model, delegates)`; `FORMAT_SPECS["wasm"]` has
  `upstream=False` (the docs-watch exemption: `framework_research` watches only `UPSTREAM_SPECS`).
- **`wasm_team_state(manifest)`:** the effective `SandboxState` with WASM forced on (reason `framework`); raises
  `ValueError` when WASM is explicitly off.
- **Tools** (`_wasm_tool_scoping.translate_wasm_tools(scopes, *, has_read_mount, has_scratch, has_delegates, agent)
  -> (tools, notices)`): `read`/`search`/`edit`/`execute`/`agent` map to the runtime tools and are narrowed by the
  grant; `todo`/`retrieval` are dropped; anything else raises `WasmToolScopeError`; no `tools:` block is an empty
  toolset. `grant_supports(tool, ...)` is the shared rule the loader re-applies. Notices print as `[WASM-SCOPE]` and
  collect in `manifest["_wasm_tool_notices"]`.
- **Not in v1:** convert/bridge/interop/absorb (refused in `cli/parser_validate.py`), a builder, a session team key
  (`TEAM_KEY_BY_FRAMEWORK`), control-plane stubs. `.agentteams-wasm` is in `confinement.PROTECTED_REL` and the frozen
  surface `wasm`.

