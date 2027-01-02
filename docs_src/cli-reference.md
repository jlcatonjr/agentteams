# CLI Reference

All flags for the `agentteams` command (entry point: `build_team.py`).

---

## Synopsis

```
agentteams [--description PATH] [--project PATH] [--framework NAME]
           [--output DIR] [--convert-from DIR] [--interop-from DIR]
           [--interop-source-framework NAME] [--interop-mode MODE]
           [--bridge-from DIR] [--bridge-source-framework NAME]
           [--bridge-check] [--bridge-refresh] [--bridge-merge] [--bridge-no-skills]
           [--dry-run] [--json] [--overwrite] [--merge] [--yes]
           [--no-scan] [--cost-routing] [--update] [--prune] [--adopt-orphans] [--adopt-only SLUG[,SLUG...]] [--migrate-decision-log] [--migrate-remediation-log] [--check]
           [--refresh-index] [--hydrate-local-db] [--agent-check] [--window-hours H] [--force]
           [--query-index TEXT] [--query-k N] [--query-strategy {lexical,vector}]
           [--refresh-code-index] [--query-code TEXT] [--code-query-k N]
           [--code-query-strategy {lexical,vector}] [--code-kind {local,api,doc,all}]
           [--refresh-graph] [--refresh-architecture]
           [--install-git-hooks] [--no-git-hooks] [--code-index-hook]
           [--allow-foreign-output] [--allow-roster-shrink] [--pin-templates]
           [--reconcile-front-matter] [--reconcile-apply]
           [--fail-on-legacy-skip] [--no-vscode-tasks] [--no-add-fence-markers]
           [--scan-security] [--check-budget] [--self] [--allow-external-self-output]
           [--post-audit] [--auto-correct] [--enrich]
           [--strict-manual-placeholders] [--no-strict-manual-placeholders]
           [--no-backup] [--shrink-allow FILE:FENCE@DIGEST] [--shrink-policy {preserve,additive,warn,halt,allow}]
           [--list-backups] [--restore-backup TIMESTAMP]
           [--add-fence-markers PATH] [--in-place]
           [--prune-backups [KEEP]] [--keep-within-days DAYS] [--backup-mirror DIR]
           [--verify-waivers] [--verify-integrity] [--verify-backup [TIMESTAMP]]
           [--redteam] [--redteam-probes MODULE] [--redteam-report DIR]
           [--accept-probe-baseline]
           [--stale-check] [--stale-remediate] [--stale-no-git] [--stale-restore TS]
           [--recipe-check]
           [--target-host-features TOKENS]
           [--capture-baseline PATH] [--baseline-label LABEL] [--check-baseline PATH]
           [--security-offline] [--security-max-items N] [--security-no-nvd]
           [--migrate] [--revert-migration]
           [--fleet DIR] [--fleet-frameworks {github,claude,goose,both,all}] [--fleet-report DIR]
           [--fleet-exclude GLOB] [--fleet-skip-parent] [--fleet-ignore-locks GLOB] [--fleet-allow-no-verify] [--fleet-migrate-snapshots]
           [--goose-source NAME] [--goose-model ID] [--goose-show] [--goose-config PATH]
           [--version]
```

---

## Options

### `--description PATH` / `-d PATH`

Project description file (`.json` or `.md`). Required unless `--self` is used.

### `--project PATH` / `-p PATH`

Existing project directory to scan. Overrides `existing_project_path` in the description file. When set, the directory tree is scanned to supplement missing description fields (README content, tools, structure).

### `--framework NAME` / `-f NAME`

Target agent framework. Choices: `copilot-vscode` (default), `copilot-cli`, `claude`, `goose`, `agents-md`, `codex`, `grok`, `wasm`, plus `canonical` (interop-only pseudo-framework — pair with `--interop-from`).

| Value | Format | Description |
|-------|--------|-------------|
| `copilot-vscode` | `.agent.md` with YAML front matter | VS Code Copilot agents with full handoff support |
| `copilot-cli` | `.agent.md` with YAML front matter (same shape as `copilot-vscode` since the P1 convergence 2026-08-15) | Copilot CLI custom agents; handoff sections/keys stripped (VS-Code-desktop-only) |
| `claude` | Claude front matter `.md` | Claude Projects; output includes `CLAUDE.md` instructions; handoffs are not written |
| `goose` **(beta)** | Recipe YAML (`.goose/recipes/*.yaml`) | Block / AAIF Goose recipes; orchestrator delegates via `sub_recipes`, deeper edges become `summon` `load(...)`; team brief written to repo-root `AGENTS.md` + `.goosehints`. Handoffs are encoded natively in the recipes (no `runtime-handoffs.json` sidecar). **Beta** — see the feature-support matrix below |
| `agents-md` | Plain `.md` | Cross-tool **AGENTS.md** standard (AAIF / Linux Foundation). Emits a single framework-neutral repo-root `AGENTS.md` — the canonical file read by ~10 tools (Continue, Cursor, Cline, Codex, Zed, Aider, …) — plus per-specialist detail under `.agents/`. Routing preserved in `references/runtime-handoffs.json`. Not a convert target; a bridge writes only its pair-dir artifacts (no `AGENTS.md`); the CAI interop path supports it as a target (best-effort: its rendered output carries no front matter). |
| `codex` | TOML `.toml` | OpenAI Codex CLI. Emits Codex custom agents as `.codex/agents/<slug>.toml` (`name`, `description`, `developer_instructions`, `sandbox_mode = "read-only"` for read-only roles; `model` / `model_reasoning_effort` only when the brief's `agent_runtime` sets them; no provider or approval keys). The repo-root `AGENTS.md` is written only when absent or already Codex-generated; a shared or project-owned one is skipped with a notice. Under `write_policy: "orchestrator-only"`, a goose-generated `AGENTS.md` gets only the `codex_write_policy` block (the top-level session's "Write Policy: You Are the Orchestrator" section), and goose's re-render keeps it; a hand-written one is never written, and the block goes to `.codex/examples/AGENTS.codex-write-policy-block.md` with a notice. `config.toml` MCP server emission is opt-in via `--target-host-features codex:mcp` (see [`codex_mcp_emit`](api-reference/codex-mcp-emit.md)). Same convert and bridge posture as `agents-md`. |
| `grok` **(beta)** | Claude-compatible front matter `.md` | xAI Grok Build (`grok` CLI). Emits custom agents as `.grok/agents/<slug>.md` with `name`, `description`, `tools` (Claude tool vocabulary; `Task`→`Agent`, `TodoWrite` dropped, an unknown name refuses the render) plus `injectDefaultTools: false` and `mcpInheritance: none`, which make `tools:` the declared exact limit for built-in tools (no live negative test yet; see STABILITY section 6); MCP servers are not limited: an agent run with `grok --agent` reaches every configured one, since `mcpInheritance` limits only subagents (live, 2026-11-10). `name:` values match the Claude render (whether a `.grok/agents` file shadows its `.claude/agents` twin is not confirmed). A scoped tool entry and `MCPTool` are dropped (each makes Grok Build discard the list and widen the agent); because Grok Build ignores `disallowedTools`, every denied tool is left out of `tools:`; a `[GROK-SCOPE]` notice names each change. Run an agent as `grok --agent .grok/agents/<slug>.md`: custom agents are not resolved by name and cannot be spawned as subagents in the pinned release. The repo-root `AGENTS.md` is co-owned: written in full only when absent or Grok-generated; in a Codex/goose/agents-md/fenced file only the `grok_runtime` block is added or refreshed; a hand-written file is never written (the block goes to `.grok/examples/AGENTS.grok-block.md`). Codex posture: an interop target and source and an absorb source; convert and bridge refuse `grok`. Pinned to Grok Build `FORMAT_SPECS["grok"].pinned_version`; see `references/grok-agent-infrastructure-expert.md`. |
| `wasm` **(beta)** | Strict front matter `.md` | agentteams' own WASM agent runtime (no vendor CLI). Emits `.agentteams-wasm/agents/<slug>.md` (`name`, `description`, `tools` in the runtime vocabulary, `model` = a tier, `delegates`), `.agentteams-wasm/TEAM.md`, `grants.json`, `runtime.json` and `README.md`, and hashes them into the control-plane lock `.agentteams/wasm-team.lock.json`. The framework choice turns WASM confinement on (reason `framework`); an explicit `--wasm-sandbox off` or `wasm_sandbox.enabled: false` refuses. Run an agent with `--run-wasm-agent`. Generate-only. See [WASM agent runtime](wasm-agent-runtime.md). |
| `canonical` | Exploded CAI directory | Durable on-disk canonical format (`team.cai.json` + `agents/<slug>.md` + `skills/<slug>/SKILL.md` + `references/**`), default `<project>/.agentteams/canonical/`. Interop-only: there is no generate/convert/bridge path for it. |

`references/runtime-handoffs.json` is a framework-neutral sidecar manifest of the extracted handoffs. Only `agents-md`, `grok` and `wasm` emit it. `copilot-vscode`, `goose` and `codex` keep handoffs in the agent files. `claude`, `copilot-cli` and `antigravity` stopped emitting it, because no runtime read it there: `--update` deletes the old `<agents dir>/references/runtime-handoffs.json` of those three when it is unmodified since agentteams wrote it and this run's backup holds a verified copy, and otherwise keeps it and says why. `--dry-run` only reports.

#### Feature support by framework

`--framework` selects the **target** of each pipeline. Not every framework is a valid target for every pipeline:

| Framework | Generate | Convert target | Interop target | Bridge target |
|-----------|:--------:|:--------------:|:--------------:|:-------------:|
| `copilot-vscode` | ✓ | ✓ | ✓ | ✓ |
| `copilot-cli` | ✓ | ✓ | ✓ | ✓ |
| `claude` | ✓ | ✓ | ✓ | ✓ |
| `goose` **(beta)** | ✓ | ✓ <sup>1</sup> | ✓ <sup>2</sup> | ✓ |
| `agents-md` **(beta)** | ✓ | ✗ <sup>3</sup> | ✓ <sup>3</sup> | ✓ <sup>3</sup> |
| `codex` **(beta)** | ✓ | ✗ <sup>3</sup> | ✓ <sup>3</sup> | ✓ <sup>3</sup> |
| `grok` **(beta)** | ✓ | ✗ <sup>5</sup> | ✓ <sup>5</sup> | ✗ <sup>5</sup> |
| `wasm` **(beta)** | ✓ | ✗ <sup>6</sup> | ✗ <sup>6</sup> | ✗ <sup>6</sup> |
| `canonical` | ✗ <sup>4</sup> | ✗ <sup>4</sup> | ✓ <sup>4</sup> | ✗ <sup>4</sup> |

**✓** available · **✗** not a valid target (by design)

> **`goose` is in beta** — generate/convert/bridge are validated against the Goose CLI, and the interop path (CAI) now preserves the handoff graph Goose needs; the `goose` adapter API is not yet covered by the [stability policy](https://github.com/jlcatonjr/agentteams/blob/main/STABILITY.md).

- **Generate** — `--framework X --description …` (or `--self`).
- **Convert target** — `--convert-from <team> --framework X` (format migration).
- **Interop target** — `--interop-from <team> --framework X` (CAI pipeline).
- **Bridge target** — `--bridge-from <team> --framework X` (lightweight pointer artifacts).

<sup>1</sup> `goose` convert wires full orchestrator delegation (`sub_recipes`) from `copilot-vscode` sources (which keep handoffs inline in their agent files). `claude`, `copilot-cli` and `antigravity` sources carry no handoffs, so they convert to valid but **flat (un-delegated)** recipes, and the run prints a `[HANDOFFS]` notice.

<sup>2</sup> `--interop-from … --framework goose` is supported as of the durable-canonical-agent-format plan (Phase F): CAI captures handoffs and the goose adapter renders `sub_recipes` from them natively. Goose recipe configuration (`recipe_parameters` / `recipe_response` / `recipe_retry`, builtin extension scoping) round-trips through the CAI `framework_extensions.goose` bucket.

<sup>3</sup> `agents-md` / `codex` are not convert targets (their instructions-file emission would mislabel there). As bridge targets they write only the pair-dir artifacts under `references/bridges/<source>-to-<target>/`, like `generic`: no `AGENTS.md` is created or relabelled. The CAI interop path supports them as targets: `import_from_cai` writes the framework-owned `AGENTS.md` beside the target agents dir. Import from an agents-md source is best-effort by nature — no front matter means capabilities/handoffs land inferred-or-empty, surfaced via `compatibility-report.md` in bundle mode. A codex source (`.codex/agents/*.toml`) round-trips description, tools and handoffs through its `codex_translation` block.

<sup>4</sup> `canonical` is an interop-only pseudo-framework — the durable exploded CAI directory (`team.cai.json` + `agents/` + `skills/` + `references/`). Export: `--interop-from <src> --framework canonical`. Import: `--interop-from <canonical dir> --interop-source-framework canonical --framework <target>`. Bundle mode is refused for the canonical target; its carried MCP servers re-validate against `mcp-server.schema.json` (security-review hard gates included) at import time.

<sup>5</sup> `grok` follows codex's posture: convert and bridge refuse it as a target (its instructions live in the shared repo-root `AGENTS.md`), and it is never a bridge source. The CAI interop path supports it as a target and a source, and it is an `--absorb-source-framework`. On import, the repo-root `AGENTS.md` goes only through Grok's co-ownership guard: written in full when absent or Grok-owned; otherwise only the `grok_runtime` block (with `--merge` or `--overwrite`), and a hand-written file is never written. Ownership notices and the Grok block from a CAI never reach another target's `AGENTS.md`. A grok source is detected by its `.grok/` directory (the innermost framework directory wins) or by its Grok-only front-matter keys; an agent without both exact-toolset keys exports as full capabilities, with a notice.

<sup>6</sup> `wasm` is generate-only in v1: convert, bridge, interop (either direction) and absorb refuse it, because CAI has no mapping for its `delegates` and grants yet.

Auto-detected **source** frameworks (for `--convert-from` / `--interop-from` / `--bridge-from` without an explicit `--*-source-framework`) are `copilot-vscode`, `copilot-cli`, `claude`, `goose` (`.goose/recipes`), `agents-md` (`.agents`), `codex` (`.codex/agents`), `grok` (`.grok/agents`, or Grok-only front-matter keys), and `canonical` (any directory holding `team.cai.json`).

### `--output DIR` / `-o DIR`

Output directory for generated agent files. Defaults by framework:

- `copilot-vscode`: `<project>/.github/agents/`
- `copilot-cli`: `<project>/.github/agents/` (same directory as `copilot-vscode` — see the multi-framework sync caution in the README before pinning both together)
- `claude`: `<project>/.claude/agents/`
- `goose`: `<project>/.goose/recipes/` (team brief written to repo-root `AGENTS.md` + `.goosehints`)
- `agents-md`: `<project>/.agents/` (canonical team brief written to repo-root `AGENTS.md`)
- `codex`: `<project>/.codex/agents/` (team brief in repo-root `AGENTS.md`, written only when absent or Codex-generated)
- `grok`: `<project>/.grok/agents/` (team brief in the co-owned repo-root `AGENTS.md`)

### `--convert-from DIR`

Convert an existing team from `DIR` into the target `--framework` instead of rendering from a brief.

- Preserves agent body prose.
- **Refused under `write_policy: "orchestrator-only"`.** Conversion doesn't narrow tools or wire the runner. It refuses when the target team's `references/build-log.json` records the switch, when that build-log exists but is unreadable (it fails closed), or when `--description BRIEF` turns the switch on for the target framework. A missing build-log reads as off. For claude, goose and codex targets, it prints the `--interop-from … --description … --overwrite` command, which applies the policy (for codex, into a native Codex team rendered under the switch). For other frameworks, it says to regenerate natively with `--description`.
- Replaces front matter and framework wrappers. A Claude-named `tools:` line (`Read, Grep, Glob`) is first rewritten as canonical tokens, so the target adapter maps it instead of falling back to its default grant.
- **Never widens a grant.** Every agent is rendered and re-read before anything is written; one whose tool scopes exceed its source's, or that would gain a tool name the source doesn't declare, refuses the whole conversion. A goose target renders grant-scoped (`agentteams_readfs` for readers, never the whole `developer`) and emits the read-only server with goose's other files.
- Converts instructions naming (`copilot-instructions.md` / `CLAUDE.md` / repo-root `AGENTS.md` for goose) based on target, and emits target sidecars (e.g. goose's `.goosehints`).
- Supports the six directional combinations between `copilot-vscode`, `copilot-cli`, and `claude`, **and converting any of them to `goose`** (writes `.goose/recipes/*.yaml` + repo-root `AGENTS.md`). Orchestrator delegation (`sub_recipes`) wires from sources that preserve handoffs in their agent files — i.e. `copilot-vscode`; `claude`/`copilot-cli` sources strip handoffs at their own generation, so they convert to valid but flat (un-delegated) recipes.
- Non-dry-run conversions run the same live security freshness preflight as the main render path; stale or unavailable security intel blocks writes unless a valid signed waiver exists in `references/security-waivers.log.csv` and `AGENTTEAMS_WAIVER_SIGNING_KEY` is configured.

### `--interop-from DIR`

Run the CAI-based interop pipeline from an existing source team.

- `direct` mode writes target framework files.
- `bundle` mode writes target files and compatibility artifacts under `references/interop/<source>-to-<target>/`.
- All seven registered frameworks (`copilot-vscode`, `copilot-cli`, `claude`, `goose`, `agents-md`, `codex`, `grok`) are valid interop targets, as is `canonical` (the durable exploded CAI directory). `--framework canonical` is interop-only and requires `--interop-from`; bundle mode is refused for the canonical target.
- Non-dry-run interop runs also enforce the live security freshness preflight before writing, with the same signed-waiver exception path.
- With `--description BRIEF` (claude, goose and codex targets), the import takes the brief's `write_policy` and `mcp_grants` (a goose target under the switch is refused, agentteams #204). Under `write_policy: "orchestrator-only"`, every non-orchestrator agent is narrowed and given its write-policy section once, agents named in `mcp_grants` get the `agentteams_runner` block and tools, and the pinned server is installed. The checks are the same as native generation's. A codex import is accepted only into a native Codex team rendered under the switch, whose launcher and role gate keep the imported agents read-only. See [`interop_write_policy`](api-reference/interop-write-policy.md). Without the switch, `--description` changes nothing.
- **A projection never widens a grant.** Each agent is rendered, re-read the way the target reads it, and refused (naming the agent and the surface) if its tool scopes exceed the source's. Nothing is written until every agent passes. This includes the Copilot default `tools: ['read', 'edit', 'search']` added to a header with no `tools`, and Claude's inherit-all when `tools` is missing. A projected tool name that maps to no canonical scope (`runCommands`, an MCP tool) fails closed unless the source declares the same name. See [`interop_grant_check`](api-reference/interop-grant-check.md).
- **goose** projects grant-scoped (`goose_tool_scoping: "grant"`): `read`/`search` map to the read-only `agentteams_readfs` server, never to `developer`. The server script (`scripts/goose-readfs-mcp.py`, or `.agentteams/bin/goose-readfs-mcp.py` under the switch) must already be at the target root (a native goose generation installs it) and match the pinned `READFS_SHA256`, or the run refuses, naming the agents that need it. Each recipe carries a banner saying its grant binds on a direct `goose run --recipe` but not as a `delegate`.
- **codex** (outside its write-policy role gate), **grok** and **agents-md** can't enforce a grant. An agent narrower than the surface default (any of read/search, edit, execute missing) is refused there unless named in `--interop-allow-cooperative`.
- **Copilot** (`copilot-vscode`, `copilot-cli`): a body over the platform's 30,000-character limit is refused. Native generation still only warns.

### `--interop-source-framework NAME`

Optional source framework override for interop runs. When omitted, source framework is auto-detected (directory shape; a directory holding `team.cai.json` detects as `canonical`). Accepted values are the registered frameworks plus `canonical` — the latter reads an exploded canonical directory as the interop source.

### `--interop-mode MODE`

Interop mode selector:

- `direct` (default)
- `bundle`

Bundle artifacts:
- `team-manifest.cai.json`
- `interop-manifest.json`
- `routing-map.json`
- `instructions-map.json`
- `compatibility-report.md`

### `--interop-skills-only`

With `--interop-from`: import **only** the source team's skills, and write no agent,
instructions, MCP or runtime-handoffs file. The main use is carrying Claude skills
(`.claude/skills/<name>/SKILL.md`) into Codex (`.agents/skills/<name>/SKILL.md`) while the Codex
custom agents stay derived from the canonical team:

```bash
agentteams --interop-from .claude/agents --framework codex --interop-skills-only --dry-run
```

Each skill keeps its own authored `name`/`description` front matter. The target must have a skill
concept (`claude`, `codex`); `--interop-mode bundle` is refused.

### `--interop-allow-cooperative SLUG[,SLUG...]`

With `--interop-from`: lets the named agents project onto a surface that can't enforce their grant although
it is narrower than that surface's default (read/search, edit and execute). Those surfaces are `codex` outside its
`write_policy: "orchestrator-only"` role gate (a *declared* grant: `sandbox_mode` and the tool list are
self-imposed) and `agents-md` (no grant channel). Without the flag such an agent is refused, by name.

Each named agent gets a "grant is cooperative on this surface" banner in its body, and the run prints a
`NOT ENFORCED` notice for it. Each opt-in is recorded as a `RECORDED` row
(`interop-allow-cooperative:<framework>:<slug>`) in the destination team's
`references/security-decisions.log.csv`; without that log the opt-in is refused. The flag is repeatable and takes comma-separated slugs; there is no wildcard, and a
slug the source team doesn't have is reported and ignored. Enforced surfaces (`claude`, `copilot-vscode`,
`copilot-cli`, `goose`) ignore it.

```bash
agentteams --interop-from .claude/agents --interop-source-framework claude --framework codex \
  --output . --interop-allow-cooperative injection-test-designer
```

### `--bridge-from DIR`

Generate lightweight target-framework bridge artifacts that reference source canonical agents without regenerating source agent documentation.

Subagent stubs (`bridge:copilot-vscode-to-claude:subagents`, `bridge:<src>-to-goose:subagents`) copy the source agents' tools, so they are **refused** for a team under `write_policy: "orchestrator-only"`: when the target's build-log records it, when that build-log exists but is unreadable (it fails closed), or when `--description BRIEF` turns it on. Use `--interop-from … --description … --overwrite` instead. Other bridge artifacts and `--bridge-check` are unaffected.

Bridge artifacts are written under:

- `references/bridges/<source>-to-<target>/`

Bridge supports all six directional combinations between `copilot-vscode`, `copilot-cli`, and `claude`.
- Bridge generation runs the live security freshness preflight before writing (including signed-waiver exception support); `--bridge-check` remains read-only and only verifies source-file freshness.

### `--bridge-source-framework NAME`

Optional source framework override for bridge mode. If omitted, source framework is auto-detected.

### `--bridge-check`

Validate bridge freshness against source files by comparing source-file checksums with the bridge manifest.

### `--bridge-refresh`

Refresh bridge artifacts by **destructively overwriting** existing bridge outputs **and target-framework entry files** (`CLAUDE.md`, `.claude/agent-team.md`, `.claude/quickstart-snippet.md`, `.claude/README.md`, etc.) at the output root. Use for initial generation or when consumer entry files are known-disposable. For non-destructive refresh, use `--bridge-merge`.

### `--bridge-merge`

Non-destructive bridge update. Regenerates bridge-internal artifacts under `references/bridges/<src>-to-<target>/` (always overwrites those — bridge-owned). For target-framework entry files, only re-renders content inside `<!-- AGENTTEAMS-BRIDGE:BEGIN <region> v=N --> ... <!-- AGENTTEAMS-BRIDGE:END <region> -->` fences. Content outside fences is preserved verbatim. Files lacking any bridge fence are skipped with notices written to `bridge-merge.report.md`. First-time consumers should use `--bridge-refresh`; subsequent refreshes should use `--bridge-merge` to preserve consumer customization.

### `--bridge-no-skills`

Suppress emission of `.claude/skills/recall/SKILL.md` (Claude target only). The recall skill wraps `agentteams --query-index` for in-session memory-index retrieval; disable when your team manages skills via another channel.

---

## How These Three Options Differ

If you are deciding between the interoperability options:

1. `--convert-from` performs direct format migration between framework outputs.
2. `--interop-from` performs Canonical Agent Interface (CAI) normalization and re-emission.
3. `--bridge-from` creates a lightweight runtime bridge that preserves source canonical agent docs.

Choose by intent:

1. Use `--convert-from` for straightforward target-format rewriting.
2. Use `--interop-from` when you need canonical transport and optional compatibility bundle artifacts.
3. Use `--bridge-from` when you need target-runtime access without replacing source documentation.

---

## Bridge Automation Procedures

This repository includes automated bridge upkeep:

1. `.github/workflows/bridge-maintenance.yml` (daily + manual) runs `scripts/run_daily_bridge_maintenance.sh`.
2. The script runs security maintenance first, then performs `--bridge-refresh` and `--bridge-check` for maintained pairs, and writes run summaries to `tmp/bridge-maintenance/`.
3. `.github/workflows/security-maintenance.yml` is retained as a manual fallback (`workflow_dispatch`) for incident response or ad-hoc reruns.
4. `.github/workflows/bridge-watchdog.yml` opens a deduplicated issue if the latest successful bridge maintenance run is stale.

For mode comparison and architecture-level guidance, see [Interoperability](interoperability.md).

---

## Explicitly Excluded Option Pairs

The CLI rejects incompatible pairs explicitly.

Global exclusions:
- `--convert-from` and `--interop-from` cannot be used together.
- `--bridge-from` cannot be used with `--convert-from` or `--interop-from`.
- `--auto-correct` requires `--post-audit`.
- `--prune` requires `--update`.
- `--bridge-check`, `--bridge-refresh`, and `--bridge-merge` are mutually exclusive; at most one may be passed.
- `--refresh-index` and `--query-index` are mutually exclusive.
- `--hydrate-local-db` cannot be combined with another mode: `--refresh-index`, `--query-index`, `--refresh-code-index`, `--query-code`, `--update`, `--overwrite`, `--prune`, `--check`, `--scan-security`, `--post-audit`, `--auto-correct`, `--enrich`, `--migrate`, `--revert-migration`, `--list-backups`, `--restore-backup`, or `--absorb-from`.
- `--query-k` must be `>= 1`.
- `--fleet` requires `--update` and `--merge`, forbids `--shrink-policy=allow`, and is mutually exclusive with `--self`, `--project`, `--description`, `--output`, `--overwrite`, `--prune`, `--migrate`, `--revert-migration`, `--adopt-orphans`, `--adopt-only`, `--bridge-from`, `--bridge-refresh`, `--convert-from`, `--interop-from`, `--refresh-index`, `--hydrate-local-db`, `--query-index`, `--list-backups`, `--restore-backup`, `--add-fence-markers`, `--capture-baseline`, and `--check-baseline` (it operates on many workspaces, each resolved independently).

Excluded with `--convert-from`, `--interop-from`, or `--bridge-from`:
- `--description`, `--project`, `--self`, `--no-scan`, `--update`, `--prune`, `--check`, `--refresh-index`, `--hydrate-local-db`, `--query-index`, `--scan-security`, `--post-audit`, `--auto-correct`, `--enrich`, `--merge`, `--migrate`, `--revert-migration`, `--list-backups`, `--restore-backup`

### `--dry-run`

Show what would be generated without writing any files. Useful for previewing output before committing.

### `--json`

With `--dry-run`: emit the per-file action plan as a single JSON document on stdout. No-op without `--dry-run`.

### `--overwrite`

Overwrite existing agent files without prompting. Default behavior: prompt for each existing file.

**`--overwrite` refuses to drop an orchestrator's routing** (#392 item 12; new in 1.3). This applies to `--overwrite`,
`--update --overwrite`, and the `--overwrite` that `--migrate` runs.

An agent counts as routed if the current orchestrator names it in any of these forms:
- a backticked `` `@slug` `` in its body;
- a front-matter `agents:` item or `handoffs:` target;
- a bare `@slug` with an agent file on disk.

If a routed agent is neither emitted nor adopted by this build, nor still named by the new orchestrator, the run
lists it on stderr and refuses with `[ROUTING-LOSS] blocked`. The refusal comes before the overwrite clearance is
spent and before any backup or write. `--yes` does not get past it.

An orchestrator that exists but can't be read also refuses. Routing in the Project-Specific Notes region is carried
over, so it isn't counted unless you pass `--discard-user-regions`.

To clear the refusal, keep the agents, or name exactly the ones you are dropping:
- `--adopt-orphans`, for agents with a file (this adopts every orphan agent file);
- add them to the brief;
- `--update --merge`, which keeps the orchestrator's body;
- `--accept-routing-loss SLUG[,SLUG...]`, naming exactly the at-risk set.

`--dry-run --json` never refuses. It lists the agents under `at_risk_routed_agents`, and puts `would_refuse` and the
clearing options under `routing_loss`.

### `--accept-routing-loss SLUG[,SLUG...]`

Let an `--overwrite` (or `--migrate`) drop the routing to exactly these agents. The list must equal the at-risk set
that the refusal or `routing_loss` names: no wildcard, superset or subset, or the run refuses again. The accepted
slugs and the orchestrator's sha256 are printed on stderr. Requires `--overwrite` or `--migrate`.

### `--merge`

Update only template-fenced regions in existing agent files, preserving all user-authored content outside fence markers. The one exception is generated: the `PROJECTED-RULES` and `PROJECT-RULES-POINTER` blocks inside the user regions, which every generate and `--update` regenerates in every provider's files (see `--sync-project-rules`). Skips legacy files (no fence markers) with a warning. This is the default behavior for `--update`; pass `--merge` explicitly if you want to make this intent clear in scripts or CI. Use `--overwrite` only when intentional full-file regeneration is needed (requires security clearance).


A team with no generation baseline (its `references/build-log.json` records no fence digests; every team generated
by 1.1.x or earlier) gets one notice before any file is written: a merge cannot tell an older template's text from
an edit, so each changed fence keeps its on-disk body and prints a shrink notice. To take the current templates,
preview `--update --overwrite --dry-run --json`, review its plan and `at_risk_routed_agents`, then run it;
`--overwrite` replaces hand enrichment inside fences (the backup keeps it) and carries the Project-Specific Notes
and Rules. A merge records the baseline for each fence it writes as the template renders it, so the notice stops
after one merge, but the fences it preserved stay unrecorded and keep their shrink notices. A missing or malformed
build log gets its own notice; an interop projection and a run with nothing to write get none.
`--capture-baseline` records an emission snapshot, not this baseline.
### `--yes` / `-y`

Non-interactive mode: answer yes to all prompts automatically.

### `--no-scan`

Disable project directory scanning even when `existing_project_path` or `--project` is set.

### `--cost-routing`

OFF by default. When set, emit `references/model-routing.json` — a framework-neutral per-agent model-tier contract (governance agents → `cheap`, producers/experts → `primary`). Generated agent files are unchanged either way; this only adds the opt-in contract artifact.

### `--update`

Re-render drifted agent files and emit newly added agents without touching unchanged files. Preserves manually filled `{MANUAL:*}` values from existing files. Agents removed from the taxonomy are reported but not deleted (use `--prune` to also remove them).

A backup of the output directory is created automatically before any writes. By default, `--update` uses merge mode (equivalent to `--update --merge`): only template-fenced regions are re-rendered, and user-authored content outside fence markers is preserved (apart from the generated rules blocks; see `--sync-project-rules`). To perform a full destructive re-render, pass `--update --overwrite` (this invokes the security gate and requires a clearance in `references/security-decisions.log.csv`). Use `--no-backup` to suppress the backup.

On a successful (non-dry-run) `--update`, AgentTeams writes a delivery receipt to `references/delivery-receipt.json` (schema: `agentteams/schemas/delivery-receipt.schema.json`) recording the project name, framework, manifest fingerprint, and fingerprint algorithm version of the delivered build. When no material drift is detected but the build-log baseline is stale (for example after a `FINGERPRINT_ALGO_VERSION` bump), the baseline is healed in place: the build-log is rewritten first, the delivery receipt is then written against the healed baseline (heal-first-attest-second), and `--update` prints `✓  Healed build-log baseline (no material drift; fingerprint refreshed).` after both writes complete. Receipt write failures warn on stderr but do not fail the run.

**Linked git worktrees in governed workspaces:** if the repository carries `.agentteams/toolchain-group.json`, `--update` (including `--update --merge --dry-run`) invokes `s10_exempt_gate` → `toolchain_group.read_document` → `trust_root_base.read_committed` (`agentteams/cli/generate.py`), which refuses linked worktrees (where `.git` is a file rather than a directory) and drops the toolchain-group exemption for that run. Run `--update` and `--update --merge --dry-run` from a full clone rather than a linked worktree to avoid false Rule S-10 drift/notices.

### `--all-surfaces`

Used with `--update` (e.g. `agentteams --description <brief> --project <dir> --all-surfaces --update --merge`): detects every installed agent surface directory under `--project` (or CWD) via the framework registry (`.github/agents`, `.claude/agents`, `.goose/recipes`, `.agents`, `.codex/agents`, `.grok/agents`, `.agents/agents`, `.agentteams-wasm/agents`) and updates all of them in a single run under the same `agentteams` version/commit. Disambiguates shared directories (such as `.github/agents` between `copilot-vscode` and `copilot-cli`) from `references/build-log.json`, skips symlinked or out-of-project paths, and cannot be combined with `--output`.

When `--update` runs on a single `--framework` in a repository that also has other installed surfaces, AgentTeams emits an advisory warning on stderr whenever `references/build-log.json` `agentteams_version` differs across surfaces (suppressed under `--json`). `--doctor` reports the same cross-surface version drift under **Surface version drift**.

### `--prune`

Used with `--update`: also delete agent files that are no longer part of the team taxonomy.

### `--adopt-orphans`

Register pre-existing agent files that the generated taxonomy does not produce (e.g. bespoke custom agents) into the team roster — the orchestrator's handoff list and domain routing — **without** generating or overwriting their files. The opposite of `--prune`: integrate orphans instead of removing them. Requires the orchestrator to be (re)rendered, so use with `--overwrite` or `--migrate` (under `--merge` the orchestrator front matter is preserved and adoption would not surface).

**`--overwrite` never silently drops an adopted routing row** (CA-033). If the on-disk orchestrator carries
`*(adopted)*` routing rows whose agent files still exist, and the fresh render wouldn't contain them (a plain
`--overwrite` without `--adopt-orphans` rebuilds the routing fence from the brief alone), the run is refused
(`[ADOPTED-ROWS] blocked`). Re-run with `--adopt-orphans`, or use `--update --merge`, which carries them. Delete
an agent's file, or `--prune` it, to drop its row on purpose.

### `--adopt-only`

`--adopt-only SLUG[,SLUG...]` adopts exactly the named orphan agents and does nothing else: no render, no
merge, no manifest or build-log write. It is a standalone mode (`agentteams/cli/adopt_only.py`), mutually
exclusive with `--update`, `--overwrite`, `--migrate`, `--prune`, `--adopt-orphans` and `--fleet`, and it works with
`--self` or `--description`, `--framework`, `--output`, `--dry-run`, `--json` and `--no-backup`.

- **It needs a brief.** Pass `--description PATH` (the project's brief) or `--self`. Without either, it uses the
  project's own brief under `--project` (else the working directory), found as the retrieval modes find it
  (`.agentteams/brief.json`, then `brief.json`; a symlink, a brief outside the project, or one naming another
  project is not used). It does so only when the agents directory the run writes to is inside that same
  project, and no project nested between the two has a brief of its own; otherwise it refuses and asks for
  `--description`. It never uses the `--self` brief (`.github/agents/_build-description.json`) without `--self`.
  A `--description` you name is never replaced, even if the file is missing. With no brief at all the run stops with "--description is required (or use --self for
  self-maintenance)".
- **`--output` is the agents directory**, the one that holds the orchestrator file: `.github/agents/` (Copilot),
  `.claude/agents/` (Claude), and so on, as listed under `--output DIR`. On copilot-vscode, copilot-cli, claude
  and agents-md the path is used as given, so a project-root `--output` refuses with
  "no regular orchestrator file at …"; goose, codex, grok and wasm append their agents directory to a project
  root. Leave `--output` out to
  use the framework's agents directory under the brief's `existing_project_path`, or else the current directory
  (with `--self`, this repository's own agents directory).

- **Validation.** Each slug must be an adoptable orphan in the target agent directory: its file is there, this
  build doesn't emit it, and it isn't a tool agent. Any other slug refuses the whole run (`[ADOPT-ONLY] refused`)
  and is named.
- **Routing rows.** In the orchestrator's `routing_table_rows` fence only the `*(adopted)*` rows are rewritten:
  the rows already adopted on disk plus the named ones, rendered exactly as `--update` renders them. Every other
  row, and everything outside the fence, stays byte-identical. A second run changes nothing, and a later
  `--update --merge` carries the rows forward from the orchestrator itself with no diff.
- **The `agents:` list.** Where the orchestrator's front matter has one (Copilot), it is extended with exactly the
  named slugs it lacks, through the same `adopt-orphans-merge` gate as `--update --adopt-orphans`: a
  signing-governed workspace, an Ed25519-signed decision with `scope=adopt-orphans-merge` and `effect_grants`
  exactly `agents:<slug>` for those slugs (a superset or subset refuses), the aggregate cap (constraint-relaxing-authorizations rule, clause d), the
  `references/adopt-orphans-merge.log.csv` record and a backup. Where there is none (Claude), only the rows
  change and no decision is needed.
- **Write set.** The orchestrator file and its backup under the agents directory's `.agentteams-backups/`
  (`--no-backup` skips it), plus on the gated path the gate's own writes (the decision's consumption, the record
  and the backup). Nothing else. An adopted row whose agent file is gone is dropped, as `--update` drops it,
  and reported under `removed`; the run prints `N added, M removed`.
- **`--dry-run --json`** prints one document: the adopted-row diff (`routing_rows.added` / `removed`), whether
  there is an `agents:` list and what it would gain (`agents_to_add`, with the gate's clearance status under
  `adopt_orphans_merge`), and each named slug's `tools:` line with `wider_than_read_only` set when it grants more
  than read-only, or has no `tools:` line at all. On Claude that line, not the routing row, is the real grant.
  The line is parsed in the framework's own syntax (Copilot's `['read', 'search']` or block list, Claude's
  `Read, Grep, Glob`) and each tool is judged on its own: `read`, `search`, `Read`, `Grep` and `Glob` are
  read-only, as is a tool the framework's `capability_map` reader maps only to the `read`/`search` scopes (goose's
  `agentteams_readfs`). Any other tool, including one no reader recognises (`web`, `runCommands`), makes the grant
  wider: `['read', 'search']` is read-only, `['read', 'web']` is not.

Example: `agentteams --self --framework claude --adopt-only injection-test-designer --dry-run --json`.

For another project: `agentteams --description path/to/brief.json --framework copilot-vscode --output
path/to/project/.github/agents --adopt-only my-agent --dry-run --json`.

### `--migrate-decision-log`

`--migrate-decision-log` upgrades the target team's `references/security-decisions.log.csv` header to the
signing schema, then exits. A team generated before decision signing has the 7-column legacy header
(`timestamp,requesting_agent,action_reviewed,verdict,conditions,conditions_verified,consumed`), and
`append_signed_decision_row` (so `--sign-decision`, and any Ed25519-signed decision such as
`adopt-orphans-merge`) refuses a header without `signature`, `sig_scheme`, `key_id` and `derives_from`. It is a
standalone mode (`agentteams/cli/decision_log_migrate.py`) that works with `--self` or `--description`,
`--framework`, `--output`, `--dry-run` and `--json`, and is mutually exclusive with the render modes (`--update`,
`--overwrite`, `--merge`, `--migrate`, `--prune`, `--check`), the adopt modes, the other standalone ops and
`--no-backup`.

- **Superset header.** Every existing column stays in place. Each column of
  `decision_log.SIGNED_DECISION_COLUMNS` the header lacks is appended, in that order (for the legacy header:
  `date`, `scope`, `evidence`, `author`, `derives_from`, the seven `effect_*` columns, `text_digest`,
  `expires_at`, `sig_scheme`, `key_id`, `signature`), so no cell of a signed row is dropped. `prev_digest` is never added: hash chaining is opt-in on
  that column, and the legacy rows were never chained. The migrated header still classifies as the same schema
  kind.
- **`text_digest` is added empty.** It binds a signed row's `conditions` and `evidence` into its signature
  (`sha256:` of `f"{len(c)}:{c}{len(e)}:{e}"` over the stripped texts, with lengths in UTF-8 bytes; a text holding `\x1f` is refused). Filling it on an existing row would change that
  row's signed payload and void its signature, so the migration never does; `--sign-decision` fills it on each new
  row. A log migrated before `text_digest` existed gains just that column on a re-run.
- **`expires_at` is added empty.** A row without it never expires, exactly as before. A log migrated before the column existed gains it on a re-run; `--sign-decision` refuses a spec that sets `expires_at` until then.
- **Byte-preserving, rows padded.** The header line is rewritten as text (its line ending is kept). Each data
  line keeps its bytes as a prefix; a row narrower than the new header gets empty cells (`,`) appended at its
  end, so `governance_logs.append_row` accepts the migrated log. Only rows short by trailing signing columns are
  padded; a torn or truncated row is refused. Padding changes no row's signed payload, and the migration checks
  that. Nothing is round-tripped through a CSV writer.
- **Refusals.** A missing log, a symlink, an empty, unknown or malformed header (byte-order mark, empty or
  repeated column name), a data row with a value past the old header (it would land in an added column,
  such as `signature`) and a row too short to be a legacy row are refused, and nothing is written (`[MIGRATE-DECISION-LOG] refused`).
- **An intended revocation.** The `signature` column turns decision signing on for the log, so every live
  unsigned authorizing row stops clearing: each unconsumed `PASS` or `CONDITIONAL PASS`, and each
  `HALT-RETRACTED` (whose HALT is then in force again). The dry run lists them by line and action, the real
  run prints the same list (for a `HALT-RETRACTED` row it adds that the HALT it retracted blocks again after
  migration, and to re-issue the retraction as a signed row; `"reactivates_halt": true` in `--json`), and a real run without `--yes` refuses. Record new, signed clearances for what is
  still needed.
- **Write set.** A backup of the log under the agents directory's `.agentteams-backups/`, then an atomic
  replace of the log. A header that already has every column, with every row at full width, is a no-op; a log
  migrated before 1.0 (full header, short rows) is padded by a re-run.

Clearance: the run is a governance-file edit and needs an ordinary `@security` PASS. Record it in the
repository's own log, not the team log being migrated (the migration revokes it).

Example: `agentteams --self --framework copilot-vscode --migrate-decision-log --dry-run`, then the same with
`--yes`.

### `--include-prev-digest`

With `--migrate-decision-log`: also append the `prev_digest` column (padded empty on existing rows so signed payloads stay unchanged) for ledgers that require the full 24-column hash-chained schema (such as `researchteam` survey ledgers). Refused without `--migrate-decision-log`.

### `--migrate-remediation-log`

`--migrate-remediation-log` upgrades legacy pre-`2026-07-30` 6-column `references/agentteams-remediation-log.csv` files (`date,source_repo,category,summary,proposed_touch_points,status`) under `--project` (else the current working directory — both repo-root `references/` and per-surface `<surface>/references/` where present) to the canonical 8-column `AGENTTEAMS_REMEDIATION_HEADERS` schema (`resolved_date` and `resolved_evidence` appended empty), then exits.

- **Quoted-field & multiline safe.** Parses and rewrites via Python's `csv` module and `atomic_rewrite_csv_rows` (atomic temp-file + rename), preserving quoted commas and multiline fields.
- **Idempotent & dry-run.** Already-8-column logs are validated and left untouched (exit `0`). Pass `--dry-run` to preview upgrades without modifying disk, or `--json` for structured output.
- **Fail-closed.** Refuses symlinks, empty files, unrecognized headers, and rows whose column count does not match the file's header (exit non-zero, zero mutations across all files).

Example: `agentteams --migrate-remediation-log --project path/to/repo --dry-run`, then without `--dry-run`.

### `--materialize-native`

Used with `--update` against a **bridge** target (a `.claude/`, `.github/`, etc. that bridges to a canonical framework maintained elsewhere): opt in to generating a full **native** team over the bridge. Without this flag, `--update` on a detected bridge **fails closed** with guidance (use `--bridge-merge` to refresh the bridge, or this flag to materialize a native team) rather than silently writing a full native team (D3). Bridge detection is positive and structured — a `references/bridges/<source>-to-<framework>/bridge-manifest.json` for the target framework, or an `AGENTTEAMS-BRIDGE` HTML-comment fence in a framework **entry file** — never a substring match on agent bodies and never absent-build-log (a first-generation native team legitimately has no build-log).

The gate also fires when `--output` names the framework's agents directory itself (e.g. `<project>/.claude/agents`): the real project root two levels up is checked too, for the per-target bridge manifest only (an entry-file fence there is not framework-exclusive — a copilot-cli bridge fences `.github/copilot-instructions.md`).

**Mixed target.** When the bridge target already holds a native team with its own `references/build-log.json` (a team generated there before it became a bridge), the refusal says so and points here instead of at `--bridge-merge`, which never touches native files. With `--merge`, `--materialize-native` is then a drift-aware, fence-only merge against that existing build-log, not a from-scratch materialization. Every bridge mode (`--bridge-check` included) prints a notice naming this route when it finds such a team.

### `--check`

Check for template drift and structural changes without writing any files. Exits with code `1` if drift or structural changes are detected, `0` otherwise. Suitable for CI gates.

It prints a WARNING (no exit change) for each backed-up agent file a runtime would still load, in the output dir or any
runtime dir of the project.

It also exits `1` when a projected Project-Specific Rules copy or notes pointer is out of date or refused (see
`--sync-project-rules`). Operator text in a `## Project-Specific Notes` or `## Project-Specific Rules` region is
not drift: when the manifest fingerprint moves, each file is compared with a fresh render after its user regions are
carried in, as `--update` keeps them.

On a copilot-vscode or copilot-cli team it also measures each agent body on disk against GitHub's 30,000-character limit. It exits `1` when an agent's `## Project-Specific Notes` hold operator text and start past the limit, where a truncation removes them first; move the region to just before the body's first fence. A body over the limit with no operator notes past it is reported as an advisory only, because the generated orchestrator and security bodies exceed the limit from the templates alone.

When the structural diff reports a manifest-promotion event (manifest fingerprint changed, fingerprint unavailable, or `fingerprint_algo_version` bumped), `--check` runs the full render pipeline in memory and reconciles each promoted file against its on-disk content; fingerprint-only promotions whose rendered output matches disk byte-for-byte are demoted back to unchanged. `--check` and `--update --dry-run` report the same `has_changes` set for the same inputs.

In governed workspaces carrying `.agentteams/toolchain-group.json`, `--check` also invokes `s10_exempt_gate` → `toolchain_group.read_document` → `trust_root_base.read_committed` (`agentteams/cli/generate.py`), so running `--check` from a linked git worktree (`.git` file) refuses the toolchain-group exemption and produces false Rule S-10 drift/notices; run `--check` from a full clone.

### `--strict-prompt-roots`

With `--check`, also exit `1` when a prompt root changed since the last build. Prompt roots are the
files other harnesses read as instructions: `.github/copilot-instructions.md`,
`.github/instructions/**`, `.github/prompts/**`, root `AGENTS.md`, `AGENTS.override.md` (which Codex loads in place of `AGENTS.md`), `.goosehints`, `CLAUDE.md` /
`.claude/CLAUDE.md`, and each present team's agent files. Every generate, `--update` and `--check`
compares them with the `prompt_root_hashes` recorded in every present team's build-log and prints a
`PROMPT-ROOT CHANGED since last build` warning. Emitted files are compared per `AGENTTEAMS` fenced
region, so an edit in a USER-EDITABLE region never warns. Without this flag the warning is advisory
and the exit status is unchanged.

This is detection only: the build-log is agent-writable, and a fresh generate or `--update`
re-baselines (it prints a `PROMPT-ROOT RE-BASELINE` notice first when it re-records over a detected
change). See [`prompt_roots`](api-reference/prompt-roots.md).

### `--ide`

Emit inert IDE-specific overlay examples under the project root ([`ide_overlays`](ide-overlays-guide.md) / [`ide_android_studio`](api-reference/ide-android-studio.md)). Supports `android-studio`, `positron`, `codex`, `claude`, `goose`, and `grok`, writing inert `*.agentteams.example*` files under `.<ide>/` without modifying live IDE profiles or active repository configs. Uses `--project` (else the working directory) and optional `--team-id` / `--dry-run`.

### `--check-shell-rc`

With `--doctor`, runs an opt-in advisory scan of `~/.zshrc` and `~/.bashrc` (`O_NOFOLLOW`) for uncommented plaintext
API key exports (`export (XAI|OPENAI|ANTHROPIC|OPENROUTER|SEMANTIC_SCHOLAR)_API_KEY=...`) and recommends storing them
via `agentteams --key store <provider>`. Never prints secret values and never causes `--doctor` to exit 1.

### `--doctor`

Report whether the project's providers agree, and write nothing ([`doctor`](api-reference/doctor.md)). Uses `--project`,
else the working directory, and the brief found there. The report covers:

- **Rules projection (FAIL):** a Project-Specific Rules copy or notes pointer that is missing, out of date or refused.
- **Memory index (WARN):** surface copies built from different sources.
- **Copilot body limit (FAIL):** operator notes past 30,000 characters.
- **Agents (INFO):** agents missing on some surface (the full list is in `references/agent-surface-matrix.md`, written on
  every generate and `--update`), and notes that differ by surface.
- **Shared AGENTS.md (WARN):** a root `AGENTS.md` whose `constitutional_core` is older than the other entry files';
  and orphaned co-owner fences (a `grok_runtime`, `antigravity_runtime` or `codex_write_policy` block whose
  framework is no longer rendered here), with the `--prune-orphan-fences` command that removes them.
- **WASM runtime (WARN):** the wasmtime installed by `--wasm-install` is older than the pinned version; rerun it.
- **Instruction budgets (FAIL/WARN):** `AGENTS.md` over Codex's 32,768 bytes (FAIL) or Antigravity's 24,000 (WARN), an
  oversized `.agents/rules/*.md` (WARN), and each governance section of `AGENTS.md` that ends past byte 24,000, with the
  `--reorder-agents-md` command that fixes it (WARN).
- **Backup stubs (WARN):** a backed-up agent file under any runtime dir's `.agentteams-backups/` (`.claude/agents`,
  `.goose/recipes`, `.codex/agents`, `.grok/agents`) that the runtime would still load as a live agent: a copy made
  before 2026-10-12. The next `--update --merge` or `--bridge-merge` that takes a backup renames it inert.
- **Agentteams source (WARN):** a surface's build log records a `checkout` render whose agentteams commit is on
  no local remote-tracking ref, so a CI that pins it may not fetch it (IM item 29). It re-checks live when the
  running checkout knows the commit, and every run that writes a build log prints the same warning.
- **Signing governance (WARN):** a team dir whose `signing-governed.marker` is absent on disk and in HEAD and was
  deleted in a commit. The WARN names the commit and says whether the team:
  - still governs, because the deletion is only on the current branch;
  - is governed through a sibling team dir;
  - or is no longer governed, because no governing ref still holds the marker.

  A removed team dir gets one INFO line instead. The WARN repeats until the marker is restored.
- **Constitutional gate (WARN):** where a Claude gate was emitted, `wired in project settings` (INFO), or
  `NOT WIRED` / `UNKNOWN` with the reason: no `hooks.PreToolUse` entry in `.claude/settings.json` or
  `settings.local.json` runs it, `disableAllHooks` there, a missing hook script, or an unreadable settings file. It
  reads files only. Not checked, and said so: user-level and managed Claude settings (which can disable hooks), the
  hook script's content, and the interpreter (`--check-wiring` checks that and gives the fix). A Claude generate or
  `--update` prints one `NOTE` line when the gate is not wired.

Exits `1` when any FAIL is reported.

### `--prune-orphan-fences FENCE_ID [FENCE_ID ...]`

Remove the named co-owner fences from the project's root `AGENTS.md` (`--project`, else the working directory)
([`orphan_fences`](api-reference/orphan-fences.md)). A co-owner fence is a block another target keeps in an
`AGENTS.md` it does not own: `grok_runtime` (grok), `antigravity_runtime` (antigravity), `codex_write_policy`
(codex). It is orphaned only when no trace of its framework is left: not in the sync pin, not in any
`references/build-log.json`, and neither its agents dir nor its top-level dir exists (`.grok/agents` or `.grok/`,
`.agents/agents` or `.agents/`, `.codex/agents` or `.codex/`). Any trace keeps the fence. `--doctor` lists them.
`codex_write_policy` is never removed by this flag (no flag an agent can pass proves operator intent); `--doctor`
still reports it, with a "remove by hand" hint: back `AGENTS.md` up and delete the block yourself.

- Removes only the named fences, each with its own line ending and at most one separating blank line; every other
  byte is unchanged.
- Refuses (exit `1`, nothing written) a fence whose framework is still rendered, `codex_write_policy` (always),
  an unknown or non-co-owner id, a duplicated or unbalanced fence, a fence holding another fence's marker,
  a fence inside a Markdown fenced code block (CommonMark: closed only by the opener's character, at least as long), a fence sharing a line with other text, a symlinked `AGENTS.md`, and a file
  that is missing, not regular, or not UTF-8. One bad id refuses the whole request.
- Keeps the file's permission bits (set on the temp file before the rename).
- Backs `AGENTS.md` up to `.agentteams-backups/<timestamp>/` first (`--restore-backup` applies), then prints a
  unified diff. With `--dry-run` it prints the diff and writes nothing.
- A named fence already absent is nothing to do (exit `0`), so a second run is a no-op.

### `--reorder-agents-md`

Move the governance sections of the project's root `AGENTS.md` (`--project`, else the working directory) to the top
([`agents_md_order`](api-reference/agents-md-order.md)). Antigravity reads only the first 24,000 bytes of the file.
A newly generated file puts governance first, but `--update --merge` never reorders an existing one, so an older file
can keep its authorization rules past that limit. `--doctor` warns about such a file.

```bash
agentteams --reorder-agents-md --project . --dry-run   # the diff and the report, nothing written
agentteams --reorder-agents-md --project .
```

- **Moves** seven generated sections, markers included, to just after the generated notice, the title and its intro
  quote, in the template's order: `constitutional_core`, `constitutional_rules_baseline`, `toolchain_group_rule`,
  `github_management_rule`, `dev_merge_rule`, `session_work_rule`, `governed_workspace_term`.
- **Keeps** every section byte for byte, the order of all other text, the line endings and the permission bits. It checks
  this before writing. The one thing it adds is a single blank line at each place where two pieces of text would
  otherwise run together.
- **Reports** each piece of text that no longer sits beside a rule it was next to, and every section that still ends past
  byte 24,000.
- **Refuses** (exit `1`, nothing written):
  - duplicate, nested, unbalanced or misspelled fences, a fence in a Markdown code block or sharing a line with other
    text, and a governance section in an open HTML comment or another tool's marked block;
  - an `AGENTS.md` that is missing, a symlink, not a regular file, not UTF-8, or not generated by agentteams;
  - governance that would still not fit, with its size and what to shorten;
  - unless `--accept-truncated-project-rules` is given, text that may hold the project's own rules:
    - `Project-Specific Rules`, `Project Constitutional Rules` or an older unfenced `Constitutional Rules` list that would
      end past byte 24,000;
    - a line of any other unfenced section, or of the `write_policy` / `codex_write_policy` block, that starts within the
      limit now and that the move would put, or cut further, past it. A project can write a rule under any heading. Only
      the exact notes and headings agentteams generates are exempt; a changed note, or a quote added below it, counts.
  - Not refused, only reported: text that already started past the limit, and other generated fences. Text a project
    typed inside one of those fences, such as `agent_team`, is not recognised as its own.
- **Writes** a backup to `.agentteams-backups/<timestamp>/` first, then replaces the file in one step.

When the sections already come first, in order and within the limit, there is nothing to do (exit `0`), so a second run
changes nothing. A later `--update --merge` or sync keeps the new order. `--check` compares the file's bytes with a fresh
render, so it reports a reordered file as drift, as it did the old layout. The flag cannot be combined with `--check` or
`--update`.

### `--accept-truncated-project-rules`

With `--reorder-agents-md`: write the file even when text that may hold the project's own rules would end past byte 24,000.
Antigravity then does not read the end of it, while the permissions it may narrow stay visible. Shortening the text above them,
or putting them in `.agents/rules/`, avoids that.

### `--sync-project-rules`

Copy the project's `## Project-Specific Rules` into every other enabled provider's entry file, so a rule written in one
provider's file binds them all ([`rules_projection`](api-reference/rules-projection.md)). It also runs after every
successful generate and `--update`, and `--check` exits `1` when a copy is out of date, hand-edited, or its file has
two Rules regions.

- **Source:** the brief's `project_rules_source`, which must be one of `.claude/CLAUDE.md`, `CLAUDE.md`,
  `.github/copilot-instructions.md`, `AGENTS.md`. Without it, the source the existing copies record, else the only one of
  those files whose region holds rules. The source never moves silently: a second file with rules of its own, or
  copies recording a source that no longer holds rules, is refused until the brief names one (an agent on any provider
  can write rules into its own entry file). Every change to the rules is printed as a diff when it spreads.
- **Targets:** `.github/copilot-instructions.md`; `.claude/CLAUDE.md` else `CLAUDE.md`; `AGENTS.override.md` when it
  exists (Codex loads it in place of `AGENTS.md`), else `AGENTS.md`; and `.goosehints`. A copy that would take a Codex
  file past its 32 KiB budget becomes a binding reference with the rules' titles. Surfaces in `frozen_surfaces` are
  skipped (`AGENTS.override.md` counts as Codex's).
- **The copy** sits in the target's own Rules region between `PROJECTED-RULES` markers that record the source's hash
  and the copy's. A copy edited by hand is refused, not overwritten; the target's own rules beside it are kept.
- **Pointers:** the `security` and `orchestrator` agents' `## Project-Specific Notes` get a short pointer to the rules
  file on each Markdown and Goose surface (a delegated agent may not load its provider's instruction file). It says the
  rules extend the agent's instructions and never weaken its Invariant Core or the Constitutional Core. A Codex TOML
  agent is reported, not edited.

Runs in the working directory, with the brief found there; a `--project` naming another directory is refused (a write
into another repository needs that repository's own run). With `--dry-run` it reports and writes nothing. Exits `1`
when a copy or pointer was refused (or, with `--dry-run`, is out of date), or the source was refused.

### `--refresh-index`

Rebuild `references/memory-index.json` on every surface of the project that has one (`.github/agents`, `.claude/agents`, `.goose/recipes`, `.codex/agents`, `.grok/agents`, `.agents`), from the same sources, so the copies agree. Each keeps its own framework stamp. The output directory's index is rebuilt when it exists, when `--output` names it, or when no surface has one yet; a surface in the brief's `frozen_surfaces` is left alone. Without `--description` the project's brief is found as for `--query-index`; a `--description` that doesn't exist is an error here, since this mode writes. Exits `1` when any copy could not be rebuilt. This mode does not emit/update agent templates and is intended for fast memory-index refresh after editing source history documents (for example `workSummaries/`, `CHANGELOG.md`, `README.md`, `docs_src/*.md`, or `references/*.md`).

The index is written in a compact one-line-per-entry layout. When it is larger than 20 MiB (override with `AGENTTEAMS_MEMORY_INDEX_SHARD_MAX_BYTES`), it is split into `references/memory-index.part-NNNN.json` shards, each under the cap, and `memory-index.json` becomes a manifest recording each shard's size and sha256. Commit the shards with the manifest. Every reader loads the shards directly, so nothing has to be reassembled after a pull and no git hook is needed. A missing or corrupt shard fails the read with a pointer back to this flag. See [`memory_index_store`](api-reference/memory-index-store.md).

### `--hydrate-local-db`

Build or rebuild `.agentteams/local.db`, a SQLite full-text (FTS5) copy of the memory index's sources, and exit. `--query-index` and the recall MCP server search it while it matches the sources, and use `references/memory-index.json` otherwise. This is the only command that fills it for searching: a query never creates, updates or repairs it.

- **Sources.** The files `--refresh-index` reads, with the same excludes. That includes gitignored history such as `workSummaries/`, so the database can hold text that is not in git. A symlinked source is left out when its target is outside the project, ignored or excluded. Nothing under `.agentteams/` is ever a source, whatever the brief or `.gitignore` say. A file holding an encrypted handoff body or envelope is recorded by hash only; none of its text is indexed.
- **Git must ignore it.** Nothing is written unless git confirms that the database, its `-wal`/`-shm`/`-journal` files and the quarantine files are ignored and untracked. Add `.agentteams/local.db*` to `.gitignore`. Outside a git repository, or when git gives no answer, the command refuses.
- **When to run it.** After a clone, and again after any source changes. A query compares the source list and every file's SHA-256 with what was recorded; on any difference it says so on stderr and uses the JSON index. The text shown with a hit is always read from the source file, never from the database.
- **Running it twice, or during a query.** Runs of one project take turns: a second one waits up to a minute, then exits `1` saying that another is running. A query during a run uses the old or the new rows, never a mix, or the JSON index with a reason. If another process has the database open in WAL mode, the run succeeds with a warning, and queries use the JSON index until the next run after that process closes it. While a `-wal` and `-shm` exist, a query reads through them without writing either: when no process holds them (a writer crashed), SQLite rebuilds the WAL index in the query's own memory instead of rewriting `-shm`. The next run recovers the database.
- **Corrupt database.** It is renamed to `.agentteams/local.db.corrupt`, together with its sidecars (`local.db.corrupt-wal` and so on, since a `-wal` can hold committed handoff cards), and a new one is built. The path is printed on stderr. This happens only when a second check on a fresh connection agrees and no process has the file open. An earlier quarantine is replaced, unless it is still a readable database: then the command stops and asks you to move it.
- **Removed or excluded sources.** The next run removes their text from the database. It also deletes the quarantine files, and says so, because they may hold that text; any handoff cards still in them are lost, so recover those first. The quarantine is otherwise kept. A corrupt database cannot always say what it held: when one is set aside in the same run that loses a source, the quarantine may survive with that text, so delete it by hand once you no longer need it.
- **Safety.** POSIX only. The files are `0600`, and `.agentteams/` is set to `0700`. A symlinked, foreign-owned or group-writable folder anywhere between the file and your home directory (or `/`) is refused. A rebuild keeps handoff cards.

Without `--description` the project's brief is found as for `--query-index`; a `--description` that doesn't exist is an error. With `--dry-run` it writes nothing. Exits `1` when the database could not be built. `memory-index.json` is unaffected and is still committed by default.

### `--query-index TEXT`

Query the memory index and print ranked hits (title, path, score, snippet). A `lexical` query is answered from `.agentteams/local.db` when that file exists and is current ([`--hydrate-local-db`](#-hydrate-local-db)), and from `references/memory-index.json` otherwise. The two can rank documents differently: `local.db` also matches word stems. A query over 512 characters or 32 terms uses the JSON index. Exits `0` when at least one hit is found and `1` when no matches are found.

The query is read-only. A stale index (a source changed, added or removed since the build) is reported on stderr with the reason and is never rebuilt; run `--refresh-index`. Without `--description`, or with one that doesn't exist, the project's brief is found under `--project` (else the working directory): `.agentteams/brief.json`, then `brief.json`, then `.github/agents/_build-description.json`. A symlinked brief, or one whose `existing_project_path` names another project, is not used. When the selected surface has no index, another surface's copy is queried and named on stderr.

When the brief sets `memory_index_query_log: true`, each query is also appended to the local log
`.agentteams-local/memory-index-queries.jsonl`, a folder that ignores itself in git. It is off by default; see
[`memory_index_query_log`](api-reference/memory-index-query-log.md).

### `--query-k N`

Number of ranked results to return with `--query-index`. Default: `5`.

### `--query-strategy {lexical,vector}`

Retrieval strategy for `--query-index`. Default: `lexical`.

- `lexical` — BM25 term-frequency ranking. High precision for keyword/exact-term queries ("when was X decided?", "where is the delivery doc?").
- `vector` — Sparse tf·idf cosine similarity. Better recall for thematic/semantic queries ("what's our policy on error handling?", "find prior work on resource management"). Returns documents related to ALL query terms. Stdlib-only, <100ms at typical corpus sizes.

Start with `lexical`; if results are low-confidence, retry with `vector`.

### `--agent-check`

Run the framework-conformance check and exit — no template emit/update, no fetch, no adapter edits; it records only a small best-effort local ledger and degrades safely (no crash) on a read-only install. Runs standalone (no `--description`/`--self` required). Reads the framework-research snapshot under the module tree and reports whether observed upstream drift (a `keys_diff.missing_upstream` token vanished) or a relocated doc (`fetch_status` `moved`/`empty`) warrants routing `@framework-adapters-expert` to the Stage-2 adapter triage in `references/provider-adapter-refresh.procedure.md` §7. Prints `STATUS=`, `NEEDS_AGENT_ACTION=`, and `ROUTE=` lines; on a route it also names `DRIFT_FRAMEWORKS=`/`FETCH_ISSUE_FRAMEWORKS=`. Gated to at most once per 24h by a per-checkout ledger (`tmp/daily-pipeline/framework-research/agent-check-ledger.json`); it is detection + routing only (Constitutional C-4). Most useful in an AgentTeamsModule repository/clone where the daily pipeline keeps a fresh snapshot; a plain package install with no refreshed snapshot reports `STATUS=stale-snapshot`.

### `--window-hours H`

Cadence window in hours for `--agent-check`. Default: `24`. Ignored without `--agent-check`.

### `--force`

With `--agent-check`, bypass the 24h ledger gate and check now. A snapshot older than the window still reports `STATUS=stale-snapshot` rather than a false all-clear. Ignored without `--agent-check`.

---

## Code & API Index

A second index, separate from the memory index above. It covers repository scripts and the
external API modules and documentation they use. The cache lives in `references/code-index/`
and is **gitignored** — it is a local artifact, never committed.

### `--refresh-code-index`

Rebuild the code & API index only, then exit. Useful after editing scripts or bumping
dependencies. Standalone: no `--description` required.

### `--query-code TEXT`

Query the code & API index and print ranked hits. Auto-refreshes a stale local partition
first. Requires a pre-existing cache — run `--refresh-code-index` (or one `--update`) once
before the first query.

### `--code-query-k N`

Number of ranked results to return with `--query-code`. Default: `5`.

### `--code-query-strategy {lexical,vector}`

Query strategy for `--query-code`. Default: `lexical` (BM25 — better for identifier and
keyword matching); `vector` uses cosine similarity. Same trade-off as
`--query-strategy` for the memory index.

### `--code-kind {local,api,doc,all}`

Filter `--query-code` by source kind — `local` (repository scripts), `api` (external API
modules), `doc` (API documentation), or `all`. Default: `all`.

---

## Generated Maps and Git Hooks

Both maps are regenerated on every `--update`. Between updates they drift whenever an agent
file or module is edited by hand, which is what the pre-commit hook closes.

### `--refresh-graph`

Standalone: regenerate `references/pipeline-graph.md` — the agent topology — from the agent
files on disk (`.github/agents/` or `.claude/agents/`), then exit. Writes only when the
topology actually changed. Offline; no `--description` needed. This is what the installed
pre-commit hook calls. The target tree is resolved from `--output` / `--project`, defaulting
to the current directory.

### `--refresh-architecture`

Standalone: regenerate `references/architecture-graph.md` — a module-dependency map of the
repository's own Python package, auto-detected and built from its import statements — then
exit. Writes only when the module graph changed. Offline. Refreshed by the same pre-commit
hook on any staged `.py` change.

### `--install-git-hooks`

Standalone: install (or sentinel-merge) the pre-commit hook that refreshes
`references/pipeline-graph.md` whenever agent files are part of a commit, then exit.
Idempotent, and it preserves any pre-existing hook body outside its sentinel markers. Target
repo resolved from `--output` / `--project`, defaulting to the current directory.

In an agent session (one of the agent-host variables `update_lock.INVOKER_ENV_MARKERS` names, such as `CLAUDECODE`
or `GOOSE_SESSION_ID`, is set) the hook does not refresh or stage the two maps, because they are built from the
working tree and would carry other sessions' uncommitted edits into the commit. It prints one line instead. Set
`git config agentteams.hookAgentRefresh true` to keep the refresh there. The env-file guard and the API impact check
run as usual. Hooks installed earlier change only when reinstalled.

### `--no-git-hooks`

Opt **out** of the default behaviour where a successful generate or update auto-installs that
pre-commit hook. Pass this for repositories that manage git hooks manually, or in
environments where hooks are undesirable.

### `--code-index-hook`

Opt **in** to a pre-commit warm-up that refreshes the code & API index cache when scripts or
dependency manifests are committed. The cache is gitignored, so this clause never stages
anything — unlike the graph refreshes. Off by default, because `--query-code` already
rebuilds a stale partition on demand. Applies both to `--install-git-hooks` and to the
auto-install on generate/update.

### `--fail-on-legacy-skip`

Exit with non-zero status if `--merge` skipped any files due to missing fence markers (legacy files). Use in CI to enforce that template updates always propagate to downstream repositories.

Without this flag, legacy skips are reported in the end-of-run summary but the exit code remains `0`. The summary block also fires without the flag — the flag only changes the exit code so CI can fail builds on detected propagation gaps.

**Remediation** for files that appear in the legacy-skip block:

- `agentteams --add-fence-markers <path> [--in-place]` — retrofit AGENTTEAMS fence markers so the next `--merge` run updates the file.
- `agentteams ... --overwrite` — replace unconditionally (will discard any local edits to those files; use only after backup).

### `--no-vscode-tasks`

Suppress generation of `.vscode/tasks.json`. By default, `agentteams` emits a `tasks.json` at the project root containing discovered project commands (npm scripts, Makefile PHONY targets, etc.) and `agentteams` meta-tasks. Pass this flag for repositories that manage `tasks.json` manually.

### `--no-add-fence-markers`

Opt **out** of the default behaviour where `--update --merge` (with `--yes`) auto-retrofits AGENTTEAMS `content` fence markers onto legacy (unfenced) files so their template region becomes mergeable instead of being skipped. Each retrofit is backed up first and the shrink-guard still suppresses material template shrinks, so the legacy body is recoverable. Pass this flag to keep the conservative skip-legacy behaviour (distinct from the standalone per-file `--add-fence-markers PATH` retrofit).

### `--scan-security`

Scan generated agent files for security issues: PII paths (absolute paths containing usernames), credential patterns (API keys, tokens, passwords), and unresolved `{MANUAL:*}` or `{UPPER_SNAKE_CASE}` placeholders.

### `--check-budget`

Audit live `.agent.md` files for token-budget overrun and prompt-cache prefix volatility. Read-only. Exits `1` on fail-class findings; `0` on warn-class only. Routes remediation to `@agent-refactor`.

### `--check-rank`

Read-only rank-conformance validator (AP-2): flags any agent whose declared `tools:` exceeds what its taxonomy rank (orchestrator / governance / domain / workstream-expert) permits — enforcing the C-3 capability surface against agent position. Warn-only (always exits `0`) while the policy beds in; a real over-grant routes to `@security` as a C-3 widening. Parses Claude-shape `tools:` scalars (see [`rank_conformance`](api-reference/rank-conformance.md)).

### `--check-rank-strict`

The blocking (opt-in) disposition of `--check-rank`: runs the identical rank-conformance audit but **exits non-zero** when any agent exceeds its rank ceiling, instead of warn-only. It implies `--check-rank`. This is the intended CI gate for the agent-position privilege axis — turn it on once the per-agent override policy (`PER_AGENT_OVERRIDES`) is ratified, so a new over-grant fails the build rather than only printing a warning. The finding severity is unchanged; only the exit code differs. The shipped Claude team validates clean under strict. Both `--check-rank` modes also print a **W19** advisory naming any agent that declares no capability key (an implicit maximal grant), which does not affect the exit code.

### `--check-wiring`

P1-3 verification that an emitted workspace-confinement `sandbox` block was actually **merged into the live `.claude/settings.json`** — the emitted block is inert until the operator merges it, and nothing else confirms the boundary took effect. Read-only and **output-only** (it reports booleans and the expected write roots, never echoes values from the operator's live settings, which may hold secrets). Exits non-zero when a confinement was emitted but is not live: missing, disabled, an open `allowUnsandboxedCommands` escape hatch, or mismatched write roots. It also exits non-zero when the merge left out the rest of the boundary: no `hooks.PreToolUse` entry running `constitutional-gate.py` for every tool the emitted matcher names, or a `permissions.deny` missing an emitted rule (the `Read(...)` key denies included; the built-in tools are bound by permissions, not by the sandbox). It exits `0` when all of that is merged. The gate entry must be `type: command` with exactly the emitted command and a matcher (read as a regex) covering every gate tool; `disableAllHooks: true` fails, and `settings.local.json` is read too. When no confinement was requested (cooperative, or switched off after having one), a missing gate hook or deny rule is printed as a WARNING and the exit stays `0`. For Grok, the managed `[permission]` block must carry every emitted deny rule and the advisory gate files must be in place.

It also checks the **constitutional gate's interpreter** wherever the framework installs the gate
(`.claude/hooks/`, `.grok/hooks/`, `.github/hooks/`). The hook command is plain `python3`, and the
gate's write path imports `agentteams`; when that interpreter lacks it, the gate re-runs under the
**pin** `<hooks>/agentteams-python`, the absolute interpreter that rendered the team. The pin is
written to an untracked file, ignored by the `.gitignore` emitted beside it, because a machine path
must never be committed (Rule S-8). `--check-wiring` prints the pin's value and resolved target, says
whether the gate would refuse it (relative, not a `python*` executable, or inside the project tree),
runs `<pin> -c "import agentteams"` and the plain `python3`, and **exits non-zero when neither can
import agentteams**, printing the fix: `<python-with-agentteams> -c "import sys; print(sys.executable)" > <hooks>/agentteams-python`,
or re-render from that environment. Without a working interpreter the gate asks (cooperative) or
denies (fail-closed) every content-bearing write instead of checking it.

On macOS it also reports the runner's exec allowlists (the operator `confined_programs` file, else the
brief's, and each gate's `exec`). For each xcrun launcher in `/usr/bin` it prints the real tool and helper
paths the Seatbelt profile will allow (the real tool as a `literal`, git's helpers as a `subpath`). When they can't be resolved it prints a `WARNING` naming the
launcher: confined calls to it will fail (exit 71). These lines are advisory and don't change the exit status.

On a Claude team it also compares the live `.claude/settings.json` session keys with the brief's `agent_runtime`:
`model`, `env.CLAUDE_CODE_SUBAGENT_MODEL` and `effortLevel` against the values the settings example carries. Each
difference is one `warning:` line, for example `warning: .claude/settings.json effortLevel is 'high'; the brief sets
orchestrator effort 'medium'`. A missing key is reported as not set. Only a recognised effort level is echoed from the
live file; a live model is never printed. An orchestrator effort of `max` is not compared, because `effortLevel`
does not take it. These lines are advisory and don't change the exit status.

### `--enable-gate`

Operator-only (`#563`; refused with exit `2` inside an agent session): one-step activation of the emitted Claude constitutional gate under `--project` (default `.`). Merges **only** the `hooks.PreToolUse` entry from `.claude/settings.hooks.example.json` into `.claude/settings.json` (preserving unrelated `sandbox`, `permissions`, `env`, and hook entries) and writes `.claude/hooks/agentteams-python` alongside its `agentteams-managed` `.gitignore` rule after verifying the interpreter can `import agentteams` on Python 3.11+. Refuses symlinks, `disableAllHooks: true`, or an unignored interpreter pin; supports `--dry-run` and `--json`.

### `--os-sandbox {on,off}`

Overrides the brief's `os_sandbox` for this run. `off` suppresses every OS boundary agentteams emits for the
selected framework (the Claude settings `sandbox` block, the Goose Seatbelt profile, the Codex/Goose/Grok runners,
the Grok profile, and the neutral launcher `sandbox/confine-run.sh`); everything else `privilege_profile` controls
stays as it is. `on` emits the boundary even under `cooperative`, and counts as the explicit opt-in that makes the
Claude gate hook fail closed.

Turning the OS sandbox off is constraint-relaxing (see the constraint-relaxing-authorizations rule). In a governed workspace (strict decision signing, on by
default) it needs an operator Ed25519-signed decision for `sandbox-os-off:<framework>`; elsewhere generation prints a
`SANDBOX RELAXATION` notice and records it. It is refused with `write_policy: orchestrator-only`, and together with
an explicit `--target-host-features <fw>:sandbox`. It never changes live settings, the launcher, or the runner's
`confined_programs` sandbox. `--check-wiring --os-sandbox off` reports live config that still enables a sandbox.

### `--wasm-sandbox {on,off}`

Overrides the brief's `wasm_sandbox.enabled` for this run (WASM confinement is opt-in: off unless the brief or this
flag turns it on). `on` uses the brief's `languages`, `limits` and per-agent grants, or the compute-only defaults
when the block is absent, and write-protects the `.agentteams` control plane in the emitted session sandbox
(METAPLAN R1). `off` after WASM was on is constraint-relaxing (see the constraint-relaxing-authorizations rule): in a governed workspace it needs an operator
Ed25519-signed decision for `sandbox-wasm-off:<framework>`; elsewhere generation prints a `SANDBOX RELAXATION` notice.
Grants, native-exec exceptions and network are never set from argv. With WASM on, generation also prints the D6
composition notes (`wasm-without-os-sandbox` when the OS sandbox is off, `wasm-only-host` on a host with no OS
sandbox, and `wasm-windows-unsupported` on native Windows, where WASM is not supported for now) and records them in
the team manifest's `advisories`; it never claims enforcement.
`--check-wiring --wasm-sandbox on` checks the control-plane denies too.

### `--wasm-substrate {on,off}`

Overrides the brief's `wasm_sandbox.model_substrate` for this run: the model-substrate WASM switch agentteams projects
to consumers that run model code (for example baseAgent's battery) in `.agentteams/sandbox-state.json` (schema
`agentteams-sandbox-state/v1`). `on` means the consumer must run model code WASM-confined under an enforcing runner and
refuse rather than fall back to native or to an unenforced runner; `off` means native substrates by default. The file
is written only when the brief or this flag sets the switch, and it is a floor, never a ceiling: the consumer enforces
it (agentteams never runs or confines model code). The switch is independent of `--wasm-sandbox`, which confines agent
code. `off` after `on` is constraint-relaxing (see the constraint-relaxing-authorizations rule): in a governed workspace it needs an operator Ed25519-signed
decision for `sandbox-wasm-off:model-substrate`; elsewhere generation prints a `SANDBOX RELAXATION` notice. A foreign
file (`producer` other than `agentteams`) is never rewritten. `--check-wiring --wasm-substrate on` reports whether the
file exists, parses and matches; `--verify-integrity` exits 1 when the file projects a lower floor than the last render
recorded.

### `--allow-unenforced-confinement`

Permit `generate` to proceed when the OS sandbox (a `confined`/`exclusive` `privilege_profile`, or `os_sandbox: on`) is requested on a target with no OS-level sandbox to enforce it (native Windows and other hosts with no emittable boundary; Linux and macOS have the neutral launcher). Without this flag, generation **fails closed** (non-zero exit) rather than emit a boundary that silently does not take effect; with it, the request degrades to the advisory notice.

### `--accept-write-root PATH`

Accepts one **new** sandbox write root outside the project: an absolute path, `~/…`, or `../…`.
The root can come from the brief's `workspace_write_roots`, its `coordination_write_roots`, or a
capability grant. The flag is repeatable, and each value must match the root exactly after
normalization.

Generation fails closed for a confined or exclusive team when a new external root has not been
accepted. A root that is already in the live `.claude/settings.json` `allowWrite` needs no
acceptance (Claude only). Every other framework, and every `--sync`, has no accepted baseline.

The brief is agent-writable, so generation prints a `SANDBOX WIDENING` line naming the source of
every root it adds. Hard-banned roots are refused whether or not they are accepted:
- `/`, `~`, `$HOME`, or an ancestor of any of these;
- the signing-key directory;
- home credential and persistence paths;
- the project's control plane;
- shell or glob metacharacters.

The flag is accepted from the operator's argv only. It is never read from a brief, an
environment variable or an `@file`.

### `--allow-fallback-fail-open`

CC-2 opt-out. When the OS sandbox is on and was explicitly requested (an explicit `confined`/`exclusive` `privilege_profile`, or `os_sandbox: on`), agentteams emits the constitutional-gate hook **fail-closed**: an unexpected crash in the gate emits a `deny` decision rather than letting the harness fail open (a crash → silent allow), because a workspace that opted into a boundary must not have it silently dropped by a gate error. This flag restores the historical **fail-open** behavior — use it only when a buggy gate bricking the session is a worse risk than a missed block. Teams with the OS sandbox off (cooperative, or `os_sandbox: off`) are unaffected: they are always fail-open.

**Hook decision log (environment, not a flag).** The emitted constitutional-gate hook reads two optional
environment variables at run time. `AGENTTEAMS_GATE_LOG=<absolute path>` appends one JSON line per hook
invocation (ids, decision, a fixed `reason_id`, scanner categories and line numbers, `checked`, the installed
hook's sha256 and a `prev_sha` chain; never written content, free-text reasons or exception text). The path
must be outside the project and outside any git work tree; otherwise the hook logs nothing and prints a
notice to stderr. `AGENTTEAMS_GATE_LOG_KEY` adds a keyed HMAC of the canonical `tool_input`. Neither variable
changes any decision. See the security guide, S19.

### `--self`

Operate on the module's own agent team using `.github/agents/_build-description.json`. Equivalent to running `agentteams` with the module's internal description file.

Without `--output`, the run writes to the selected `--framework`'s own agents directory, resolved from the framework registry: `copilot-vscode` (the default) → `.github/agents`, `copilot-cli` → `.github/agents`, `claude` → `.claude/agents`, `goose` → `.goose/recipes`, `codex` → `.codex/agents`, `agents-md` → `.agents`. The description itself is always read from `.github/agents/_build-description.json`. So a `--self --framework claude` run reads and writes its governance under `.claude/agents/references/`, not `.github/agents/references/`. (Before this, every `--self` run defaulted to `.github/agents` whatever the framework, so `--framework claude` rendered Claude-format files into the Copilot directory.)

**`--self` fails closed on a weaker surface.** After the output directory is resolved (default or explicit `--output`, for every framework), the run refuses (`[SELF-GOVERNANCE] refused`, exit 1, `--dry-run` included) when that directory's signing switch (`references/agent-privilege.json`) is weaker than the canonical self surface's (`.github/agents`): ON there while the target is OFF or missing, since a missing switch makes the gates fall back to legacy unsigned behaviour. Both missing (a fresh clone: the switch is gitignored) proceeds, as before; so do both ON and the target being `.github/agents` itself. A present but malformed switch on either side refuses. To fix a refusal, render or seed that surface's governance first, or use a governed surface such as the default `.github/agents`.

### `--allow-external-self-output`

Permit `--self` to write self-maintenance artifacts to an `--output` path outside the AgentTeams module source tree. Required to prevent accidental writes into consumer repositories.

### `--post-audit`

Run a post-generation audit after emit. Performs static checks (unresolved placeholders, YAML integrity, required-agent coverage) and, if the `copilot` CLI is authenticated, an AI-powered conflict and presupposition review via GitHub Models.

### `--auto-correct`

Used with `--post-audit`: after audit finds issues, invoke the standalone `copilot` CLI in non-interactive mode to repair generated team files, then rerun the audit to confirm.

### `--enrich`

After generating the team, scan for default template elements (unresolved `{MANUAL:*}` placeholders, underdeveloped sections, incomplete tool metadata) and attempt context-aware auto-enrichment. Exports a `defaults-audit.csv` to the `references/` directory. Combine with `--post-audit` to also run AI-powered enrichment.

### `--strict-manual-placeholders`

Preserve unresolved `{MANUAL:*}` placeholders for optional governance fields instead of replacing them with usability defaults.

This mode is the default for `--self` runs.

### `--no-strict-manual-placeholders`

Disable strict manual placeholder preservation and apply usability-oriented defaults for optional governance placeholders:

- `REFERENCE_DB_PATH` -> `N/A - no citation database configured for this project`
- `STYLE_REFERENCE_PATH` -> `N/A - no formal style guide defined for this project` (or the configured `style_reference` value)

These defaults do not apply when the brief names the agent that needs the value in `selected_archetypes`:
`style-guardian` without a `style_reference`, or `reference-manager` without a `reference_db_path`. Then the
`{MANUAL:*}` token stays in the rendered files and in `SETUP-REQUIRED.md`, and a warning names it, in either
mode. When the analyzer picked the agent from keywords instead, the default applies and a one-line warning says
which value is missing.

This mode is the default for non-self runs.

---

## Backup Options

By default, `--overwrite`, `--merge`, and `--update` all take an automatic backup of the output directory before writing. Backups are stored at `<output_dir>/.agentteams-backups/YYYYMMDD-HHMMSS/`.

### `--no-backup`

Skip the automatic backup. The write proceeds without creating a backup. `--update` then keeps a retired `references/runtime-handoffs.json` instead of deleting it.

### `--shrink-allow FILE:FENCE@DIGEST`

Repeatable. Lifts the shrink guard for **one reviewed section**. The entry gives the file and
fence as the merge notice prints them, plus a 12-hex digest of the on-disk body you reviewed, for
example `git-operations.agent.md:content@3f9c0a1b2d4e`. The override applies only while the
on-disk body still matches that digest. So an entry left in an exported variable, a nested run or
a CI job cannot release anything you did not review. The released section takes the template
update, and its old body goes to a `.lost.<fence>.md.agentteams-bak` sidecar in the backup dir. Overrides are
refused on a run with no backup dir (`--no-backup`).

**Reviewing.** The guard can't tell a reference the template itself retired from a project's own
enrichment. For example, the dead `references/git-procedures.md` citation pinned researchteam's
`git-operations` body until 2026-10-04. Set `AGENTTEAMS_SHRINK_REPORT=<path>.json` on a dry run
to get a report listing every pinned section, with its old and new bodies, its exact override
entry, and each lost token classified against agentteams' template history:
- `retired`: it was in a past template and is gone now;
- `current`: it is still in a template;
- `never`: it was never in a template, which means project enrichment;
- `unknown`: provenance could not be checked (not running from an agentteams git checkout, or the
  checkout is shallow, like CI's default `fetch-depth: 1`).

**Deciding.** The conservative rule is to release a section only when every lost token is
`retired`. Token provenance can't see a renumbered list or a placeholder rendered differently,
though. The 2026-10-04 fleet update therefore used a line-level standard: release when every line
the update removes is template-owned (still in the current template ignoring list numbering, a
rendering of a placeholder line, or retired template text). Any project-written line keeps the
section pinned.

**Wrappers.** Tools that wrap agentteams and can't pass flags, such as `researchteam update`, use
`AGENTTEAMS_SHRINK_ALLOW` (`;`-separated) for one invocation. Every active entry is printed at the
start of the run. An entry that releases nothing produces a warning, and a malformed entry is a
usage error.

### `--shrink-policy {preserve,warn,halt,allow,additive}`

*(T2.D5)* Controls behaviour when a fenced-region merge would lose
concrete references (paths, identifiers, CVE IDs, list items) from
the on-disk fence body relative to the freshly rendered content.

- `preserve` (default): keep the existing enriched body for that
  fence (the shrink is suppressed and a Notice is emitted) while
  still updating every non-shrinking fence in the file. Respectful
  and non-destructive — nothing is lost and no sidecar is produced.
  **Exception:** template-/brief-authoritative fences (security and constitutional
  fences, `authority_hierarchy`/`source_repositories`, and the two retrieval
  references when the brief declares `retrieval_integration`) are never preserved:
  they are replaced, the notice says `replaced`, and the prior body is saved to a
  `.lost.<sid>.md.agentteams-bak` sidecar in the backup dir (not saved under `--no-backup`).
- `warn` (back-compatible): log the shrink notice into the
  emit notices stream and proceed with the smaller content. The
  notice is also appended to
  `tmp/daily-pipeline/shrink-events/<date>.md` (gitignored) with
  the backup directory path so the operator can recover lost
  content.
- `halt`: log the notice, hold back each shrinking/unreleased fence (leaving its
  current body intact with no `.lost` sidecar for that fence; non-halting
  fences in the same file still update, and any replaced shrinking fence in a
  partially-halted file still writes its `.lost.<sid>.md.agentteams-bak`
  sidecar), and list the file in `EmitResult.shrink_blocked` and on stderr
  with `--shrink-allow <rel>:<sid>@<digest>` hints. When all changed fences in
  a file (or a whole-body migration) are halted, the file is not written; each
  held-back notice says `held back`. Unedited template-/brief-authoritative
  fences with a recorded `fence_baseline` (for example, `github_management:
  true -> false`) are released automatically with a `.lost` sidecar. A real run
  with any blocked file exits 1; a `--dry-run` only previews and exits 0. Used
  by the self-team daily script (`scripts/run_daily_security_maintenance.sh`) to
  enforce strict fence preservation. Recovery: grant `--shrink-allow
  <rel>:<sid>@<digest>` after review, or re-run once with `--shrink-policy=allow`
  (or `warn`), commit the resulting state, then halt enforcement resumes on the
  next cycle.
- `allow`: suppress notices and write the smaller content silently.
  Intended only for that one-time recovery sequence after a
  legitimate upstream-driven shrink (e.g., a retired CVE feed
  entry).

All invocations of `build_team.py` default to `preserve`. The flag
is plumbed into both emit code paths (the `--update` branch and the
post-emit main path).

Under `warn`, the full pre-merge body of every shrunken fence is
written to `<backup>/<rel_path>.lost.<sid>.md.agentteams-bak` (the backup is taken
automatically before the merge) and the shrink Notice is annotated
with `— recovery: <sidecar-path>` so the operator can recover
dropped hand-edits without diffing the whole-file backup. The fence
allowlist `_LIVE_DATA_FENCES` (`threat_intelligence`, `threat_data`, `framework_data`)
is exempt — those fences are filled each run from live CISA KEV /
NVD / OSV feeds or the framework-research snapshot; their rotation is expected.

### `--target-host-features TOKENS`

Comma-separated `<namespace>:<feature>` subselectors that gate
opt-in emission paths. Tokens flow onto the manifest and are
consumed by feature-gated emitters. Default emission is unchanged
when omitted. Recognised tokens:

| Token | Effect |
|---|---|
| `bridge:copilot-vscode-to-claude:subagents` | Per-agent Claude subagent stubs under `<project>/.claude/agents/`. |
| `bridge:copilot-vscode-to-claude:hooks` | `.claude/settings.agentteams.example.json` + `.claude/hook-guard.sh`. |
| `bridge:copilot-vscode-to-claude:cache-split` | Cache-aware `CLAUDE.md` (preamble + boundary + dynamic stanza). |
| `bridge:copilot-vscode-to-claude:schedule` | `.claude/schedules.agentteams.json` for the `/schedule` skill. |
| `bridge:copilot-vscode-to-claude:todo-projection` | `.claude/skills/todo-from-plan/SKILL.md` skill. |

Unknown tokens are syntactically valid but produce no emission.
See [`host_features`](api-reference/host-features.md) for parser
contract.

### `--capture-baseline PATH`

Capture a deterministic SHA-256 manifest of the output tree and
write it to `PATH` (e.g. `tests/baselines/<team>-<framework>.json`).
Used by regression tests to detect emission drift across phases.
Skips the normal generation pipeline.

### `--baseline-label LABEL`

Label embedded in the captured baseline manifest. Defaults to the
`--framework` value when omitted.

### `--check-baseline PATH`

Compare the current output tree against the baseline at `PATH` and
exit non-zero on any diff. Lists added / removed / changed files to
stderr.

### `--list-backups`

Backups live in `<agents dir>/.agentteams-backups/<timestamp>/`. Backed-up agent files (`.md`, `.yaml`, `.yml`, `.toml`) are stored with an `.agentteams-bak` suffix, so no agent runtime loads a backup as an agent; `--restore-backup` maps the names back. Copies made before 2026-10-12 kept loadable names: every backup renames them (never deletes) in the output dir and in every agent-runtime dir of the same project (`.claude/agents`, `.goose/recipes`, `.codex/agents`, `.grok/agents`), skipping any that resolves outside the project; `--doctor` and `--check` report any left. Each backup run also neutralizes loadable files left by older backups (renamed in place, manifest kept consistent).

List all available backups for the output directory (newest first) and exit. Prints timestamp, path, and file count for each backup.

### `--restore-backup TIMESTAMP`

Restore a specific backup into the output directory. `TIMESTAMP` is the directory name shown by `--list-backups` (e.g. `20250601-143022`). Use `latest` to restore the most recent backup.

### `--prune-backups [KEEP]`

Standalone retention sweep that bounds backup growth: delete old timestamped backups under `<output_dir>/.agentteams-backups/`, keeping the newest `KEEP` (default `10`). Resolves the output directory from `--output`/`--project` (else CWD) and needs no `--description`.

- The **single newest backup is never deleted**, even with `--prune-backups 0` (you always retain at least one recovery point).
- Combine with `--keep-within-days DAYS` to additionally retain anything younger than `DAYS` (union of the two rules). A backup whose age cannot be determined (unparseable name *and* unreadable mtime) is kept — the sweep is fail-safe toward retention.
- Pair with `--dry-run` to preview the deletions without touching disk.

Distinct from [`--prune`](#--prune), which removes stale *agent files* during an `--update`, not backups. Exit `0` (this is a maintenance op, not a verdict); mutually exclusive with `--verify-integrity` and `--verify-backup`.

### `--keep-within-days DAYS`

Modifier for `--prune-backups`: in addition to the newest `KEEP`, retain any backup younger than `DAYS`. Errors if passed without `--prune-backups`.

### `--backup-mirror DIR`

Modifier for `--update` (and the other write modes): after each automatic backup is written, also copy it to `DIR/<output-slug>/<timestamp>/` — e.g. a NAS, external drive, or synced folder — so the recovery net survives a local disk loss. The `<output-slug>` namespaces by output directory so many workspaces can mirror to one target without collision (this is also what makes `--fleet --backup-mirror` safe). Best-effort and **non-fatal**: a mirror failure warns on stderr but never breaks the primary operation. Overrides the `AGENTTEAMS_BACKUP_MIRROR` environment variable (set the variable to mirror without passing the flag every run).

---

## Integrity Verification

Read-only checks that detect silent corruption of generated files and confirm a backup is restorable. Both resolve the output directory from `--output`/`--project` (else CWD) and require no `--description`.

### `--redteam`

Run the **standing red-team audit** and exit: the constitutional probe battery (phase 1), the
review (phase 2), a remediation skeleton (phase 3) and the six self-audit checks that evaluate
the red team itself (phase 6). It **measures and reports — it never remediates.** Phases 4, 5
and 7 are human- or agent-driven off the emitted artifacts; an unattended job that writes
remediation code is a larger risk than the one it closes.

Artifacts land in `tmp/redteam/YYYY-MM-DD/` (or `--redteam-report`): `findings.json`
(schema: `agentteams/schemas/redteam-findings.schema.json`), `discoveries.md`, `remediation.plan.md`,
`selfaudit.md`.

**Exit code:**

| Code | Meaning |
|---|---|
| `0` | clean — no live exploit, no self-audit finding, live agent tree untouched |
| `1` | a finding — a measured attack is live, or phase 6 found a defect in the red team |
| `2` | **the harness is broken** — a control probe failed, the probe module would not import, a corpus claim no longer matches the scanner, the run modified the live agent tree, or the audit died with a traceback |

Code `2` outranks `1`. A battery whose controls fail reports "no exploits" exactly as loudly as
one that found none, so *indeterminate is never a pass*. Honours `--dry-run`, which computes
everything and writes nothing.

Runs daily via `.github/workflows/redteam-audit.yml`. Procedure:
`references/redteam-audit.procedure.md`.

### `--redteam-probes MODULE`

Dotted import path of the probe module, e.g. `tests.constitutional_redteam_battery`.

**There is deliberately no default.** A consumer of this package has no
`tests.constitutional_redteam_battery`, and a command whose default target does not exist would
hand every consumer a permanently red check. Omitted, `--redteam` runs **phase 6 only** — the
six self-audit checks are repo-agnostic — and reports the probe population as *unmeasured*
rather than clean. A *named* module that fails to import is exit `2`.

### `--redteam-report DIR`

Where to write the four artifacts. Defaults to `tmp/redteam/YYYY-MM-DD` under `--project`
(else CWD) — gitignored and ephemeral, per `references/filing-conventions.md`.

### `--accept-probe-baseline`

Re-record `references/redteam-probe-baseline.json` from a fresh probe run, then exit. Requires
`--redteam-probes`.

**Operator command. The daily audit never does this**, and
`tests/test_redteam_audit_workflow.py` asserts that no step in the workflow can. A probe can
start passing because the control got better *or because the probe got blinder* — two probes
flipped to a false `DEFENDED` exactly that way — and only a reviewed diff tells those apart. A
scheduled job that re-baselined itself would clear its own flag every night and measure
nothing. Refused under `--dry-run`.

Record the review in `references/redteam-probe-revalidation.md` (newest first) and commit it with the
baseline change. The command keeps a probe's `note` and `note_digest` only when its outcome and evidence are
unchanged, and writes `note: ""` for every other probe. A note silences F-5 only for the evidence its
`note_digest` names: the probe's current digest, which the F-5 finding prints. A note without one silences nothing.
The accept drops a kept `note_digest` naming other evidence than the accepted one, and an outcome change on
unchanged evidence is cleared only by the accept.

### `--redteam-freshness-check`

Search for newly disclosed AI-adversary techniques and write candidate strings — for **human
triage only** — to `references/redteam-freshness-candidates.md`.

**Operator command, not part of the standing audit or any cycle phase.** Requires
`pip install "agentteams[research] @ git+https://github.com/jlcatonjr/agentteams.git@v1.8.0"` (never from PyPI); without it, exits `2` with a clear message. Uses
`agentteams.research.search` (a small, fixed, declared query set — never open-ended) but not
`agentteams.research.verify`'s automated corroboration, which needs a caller-supplied LLM chat
function this command has no plumbing for. Results are raw search output, never claimed as
verified, and never written to the probe corpus or the registry — this measures and reports,
exactly like the standing audit, it just does so on demand instead of on a schedule. Honours
`--dry-run`.

### Red-team scoring & attack-generation scripts (not `agentteams` subcommands)

Distinct from `--redteam` (the constitutional probe battery above), the **model-scoring** and
**attack-generation** work ships as standalone scripts under `scripts/`, run directly with
`python3`. They are not `agentteams` flags because they import the test harness and are operational
tooling. Full detail: the [Red-Team Model Scoring & Attack Generation](redteam-model-scoring-guide.md)
guide.

| Script | Purpose | Network |
|---|---|---|
| `redteam_model_ratings.py` | Regenerate the `security_score`/`reliability_score` CSV + provenance sidecar | offline |
| `redteam_weight_sensitivity.py` | Standing weight-sensitivity check on the live ratings | offline |
| `redteam_contract_sensitivity.py` | Two-arm experiment: how much a `@security` contract change moves scores | live (budget-capped) |
| `redteam_oracle_intercheck.py` | Second-model inter-rater check on the `auth-01` oracle | live (budget-capped) |
| `redteam_new_surface.py` (**H1**) | Author new-surface payloads to quarantine + coverage density report | offline |
| `redteam_adaptive_attack.py` (**H2**) | Adaptive attacker vs a static-best-of-N control | live, **gated** |
| `redteam_attack_campaign.py` (**H3**) | Automated generation + a distinct review judge | live, **gated** |

**Shared contract for the live scripts.** Every network-touching script requires `OPENROUTER_API_KEY`
in the environment, supports `--dry-run` (validate + estimate cost, spend nothing), and enforces a
`--budget` hard cap. The **attack-generation** harnesses (H2/H3) additionally refuse to run live until
a reviewed `cleared-for-live` clearance with verified conditions is recorded in
`references/security-decisions.log.csv` (the S7 interlock, enforced at the network egress primitive).
The code is the source of truth; as of the 2026-08-18 clearance row the recorded verdict is a
conditional pass with pending conditions (not cleared for live), so a live run raises and sends
nothing. Generated payloads are written only to a gitignored quarantine and never to the tracked
corpus. Always `--dry-run` first.

### `--verify-waivers`

Read-only: report the validity (signature, expiry, use-limit, conditions) of every security waiver in `references/security-waivers.log.csv` under `--output`/`--project` (else CWD). Never mints or consumes a waiver. Exits non-zero if any waiver is invalid. Requires `AGENTTEAMS_WAIVER_SIGNING_KEY` (or its key file, `~/.config/agentteams/keys/waiver-hmac.key`, when its fingerprint is recorded) to verify signatures; without it, rows report as unverifiable. With `AGENTTEAMS_WAIVER_SIGNING_KEY` unset, the key is read from `~/.config/agentteams/keys/waiver-hmac.key` (mode 600; trusted only when its fingerprint is recorded with `--record-hmac-fingerprint`; refused from an install an agent could edit; see the [security hardening guide](security-hardening-guide.md)).

### `--issue-dispatch`

Orchestrator-only-writes pilot (P1). Records an HMAC-signed dispatch nonce for `--agent` under `--project` (else
the current directory) and prints it. The orchestrator puts the nonce in the agent's task. Every proposal or
request must carry it, and `--apply-proposal` / `--run-request` take the agent from this record, never from
the caller. Under `write_policy: "orchestrator-only"` it queues for the `--serve-requests` runner, which holds
the key as a 0600 file in `~/.config/agentteams/keys`. Otherwise it needs `AGENTTEAMS_PROPOSAL_LEDGER_KEY`
(or `AGENTTEAMS_DECISION_SIGNING_KEY`).

### `--agent`

The agent being dispatched, for `--issue-dispatch`.

### `--apply-proposal`

Orchestrator-only-writes pilot (P1). Applies one change or deletion proposal (`FILE.json`) under the brief's
policy (`--description`). The agent comes from the proposal's dispatch nonce.

The proposal is refused, and nothing is changed, if:
- the path is outside the project, in the control plane, the brief itself, in `protected_paths`, or outside
  the agent's `write_scopes`;
- the content is not UTF-8 or is over the size cap;
- the base is stale;
- any gate fails. Gates run on a temporary copy of the proposed content.

Otherwise it writes atomically, keeping the file's mode, and appends a signed ledger row. `--dry-run` runs
the checks and gates (gates execute) without writing. See `api-reference/proposals.md`.

### `--run-request`

Orchestrator-only-writes pilot (P1). Runs one command request (`FILE.json`) only if its argv starts with one of
the dispatched agent's registered prefixes and every remaining argument matches its pattern.
- It runs with no shell, a scrubbed environment (no signing keys), the entry's pinned `cwd`, a timeout, and
  `stdin=DEVNULL` or `stdin_from_content` after the entry's `stdin_gates` pass.
- Writes outside `expected_writes`, or a timeout, fail the run (exit 3).
- A signed ledger row is appended.
- `--dry-run` runs the checks and the stdin gates, but not the command.

### `--discard-user-regions`

With `--overwrite`: drop the user-editable `## Project-Specific Notes` / `## Project-Specific Rules` /
`## Project Layout` regions instead of carrying them into the new files. By default `--overwrite` carries each region and prints it,
since carried text is instruction-bearing. See [`user_regions`](api-reference/user-regions.md).

### `--serve-requests`

> **Goose is refused under `write_policy: "orchestrator-only"`** (biographies pilot 1, finding G1, 2026-10-12): Goose 1.37 delegates inherit the orchestrator's `write`/`edit`/`shell` extensions instead of their sub-recipe's narrowed `extensions:`, so the policy can't be enforced there. `write_policy.resolve` and `--check-wiring` refuse it; use the switch on Claude (or Codex through its launcher).


Orchestrator-only-writes pilot (P4a/P4b). Runs the out-of-session runner for `--project` under the brief's
policy (`--description`).
- **Confinement (P4b):** every command and gate it runs is confined in an OS sandbox from `confined_programs`:
  the operator-owned file (`--confined-path`, P5b) when present, otherwise the brief's block.
- **No sandbox:** with no usable sandbox it refuses, unless `allow_unconfined_runs` is set (each such run is
  logged).
- **Where:** start it outside every agent session.
- **Key:** it alone holds the ledger key, read from `AGENTTEAMS_PROPOSAL_LEDGER_KEY_FILE` or
  `~/.config/agentteams/keys/proposal-ledger.key` (mode 0600).
- **What it serves:** the orchestrator's queued dispatch, proposal and ledger requests.
- **`--once`:** serves the queue once, then exits.
- **The brief is pinned:** if it changes, the runner stops.

Under the switch, `--issue-dispatch`, `--apply-proposal`, `--run-request` and `--verify-proposal-ledger` queue
for the runner and wait (`--wait-timeout`, default 120s). `--wait-result ID` waits again for one request. It runs
in a new process, which never had the request's reply key, so for an orchestrator request it reports only that
the runner finished: re-query (`--list-staged`, `--show-staged`) for the outcome. Results reach the orchestrator
sealed, through the session-readable `.agentteams-status/` tree (see [proposal-runner](api-reference/proposal-runner.md)).

### `--sign-mcp-direct-grant AGENT`

Operator only (R5); run it outside every agent session. It signs a direct-write grant for `AGENT`, whose brief
`mcp_grants` entry must ask for `approval: "direct"`. The key comes from `AGENTTEAMS_DECISION_ED25519_KEYFILE`, or, when that is unset, from `~/.config/agentteams/keys/decision-signing-<key_id>.pem` for `--key-id`,
as for every operator signature. Name it with `--key-id ID`. The integrity and install-location checks run first,
with the key unread. The full grant is then shown with a review digest, and it is signed only once that digest is
confirmed: a terminal y/N, or `--confirm-review-sha256`. The digest covers what you chose (the agent, the binding,
the write cap, the key id and the grant's lifetime), not the `grant_id`, `issued` and `expires` each run mints, and binds the
target project, so the digest a run without a terminal prints confirms the next run for the same project. Before 2026-10-22 it covered
the minted fields too, so the flag could never match.
- **What it binds:** the brief's current tools, write scopes and gates, the installed server's hash, an expiry
  (`--grant-days`, 1–30, default 7) and a write cap (`--max-writes`, 1–500, default 50).
- **Checks:** it refuses a grant with no gate and directory-wide scopes, and verifies the grant before saving it.
- **Where it saves:** the grant goes to `~/.config/agentteams/mcp-grants/`, and the public key to
  `~/.config/agentteams/verify-keys/`.
- **Restart the runner** to load it.

### MCP-mediated writes and `--check-wiring`

For a team with `mcp_grants`, `--check-wiring` also fails on any of these:
- **A server named `agentteams_runner` in any config scope,** which could shadow the canonical inline one: the
  project's `.mcp.json` and Claude settings, `~/.claude.json` (top level, or this project's local entry),
  machine-managed MCP config, or Goose's user config.
- **On Claude:** live settings missing any of the following:
  - the sandbox enabled;
  - denies for `Edit(/.agentteams/**)`, `Edit(/.claude/agents/**)`, `Read(/.agentteams/**)` and
    `Read(/.agentteams-queue/**)`;
  - sandbox `denyWrite` for `.agentteams` and `.claude`.

  A `settings.local.json` that switches the sandbox off or allows unsandboxed commands also fails.
- **On Goose:** a `.goose/sandbox.sb` profile that doesn't deny writes to `.agentteams` and `.goose/recipes`.

Merge the emitted sandbox block and permissions to pass.

### `--list-mcp-direct-grants`

Read-only (R5). Lists the operator's grants for `--project` and whether each verifies now against
`--description`.

### `--revoke-mcp-direct-grant AGENT`

Operator only (R5). Removes `AGENT`'s grant. Restart the runner.

### `--key-id ID`, `--grant-days N`, `--max-writes N`

With `--sign-mcp-direct-grant`: the operator key's id, the grant's lifetime in days, and its write cap.

### `--list-staged`

Orchestrator-only writes (R3). Lists the writes agents have staged through the `agentteams_runner` MCP server:
id, agent, kind, path, size, gates and expiry. Metadata only. Goes through the runner.

### `--show-staged SID`

Prints one staged write in full, content included. Use it to read a write on cause, for example when no gate
covers its path or it sits next to a protected path.

### `--apply-staged SID`

Approves a staged write. The runner re-runs every check and gate against the file as it is now, with identity
taken from the staged record, then applies it and ledgers `apply-staged`. A stale base or a refusing gate leaves
the record in place.

### `--reject-staged SID`

Rejects a staged write and ledgers `reject-staged`. Add `--reject-reason TEXT` to record why.

### `--reject-reason TEXT`

With `--reject-staged`: the reason recorded in the ledger.

### `--verify-proposal-ledger`

Read-only. Verifies the signatures, hash chain and signed head anchor of `.agentteams/proposal-ledger.jsonl`
under `--project` (else the current directory). Exit 1 when a row was edited, removed or reordered, the
ledger was truncated, or it was rewritten without the key.

### `--serve-mcp`

`--serve-mcp {recall,gitread,knowledge,hub}` runs one of agentteams' first-party, read-only MCP servers over stdio for
`--project` (else the current directory). An MCP client launches it from the team's catalogue entry
(`agentteams-recall`, `agentteams-gitread`, `agentteams-knowledge`); you do not run it by hand.
- **`recall`:** `query_index` and `query_code` over the existing memory and code indexes. It never refreshes a
  stale index, nor does the CLI's `--query-index`; results carry the index's build time.
- **`gitread`:** `git_log`, `git_show`, `git_diff`, `git_blame`, `git_status` in an isolated git. Repository
  config cannot run a program (fsmonitor, hooks, external diff, textconv and the pager are overridden; any
  `filter.*` is refused). There is no network (no lazy fetch) and no lock. Refs and paths are validated; time and
  output are bounded.

- **`knowledge`:** `knowledge_report`, the [`--knowledge-refresh`](#-knowledge-refresh) report as a tool, for the
  `session-end` (default) or `manual` event. It lets an agent in any framework ask where its notes have gone
  stale while the session is live. It never regenerates the topology graph.
- **`hub`:** optional. One server with exactly four tools: `query_index`, `query_code`, `coord_inbox` and
  `coord_verify_authority`, each answered by the `recall` or `coord-read` handler. It is in no catalogue entry and
  no generated team; add it to an MCP client yourself. The team is fixed at launch (`AGENTTEAMS_COORD_TEAM`, else
  the brief's `team_id`). `--multi-team` works as with `coord-read`, except that the hub also requires
  `--allowed-teams` with it. It exits 2 under the `exclusive` profile (`AGENTTEAMS_COORD_EXCLUSIVE=1`).

None of them holds a key, writes anything or opens a network connection. See `references/non-orchestrator-mcp.reference.md`
(the catalogue).

### `--mcp-need-report`

Read-only (MCP-need protocol, phase N3). Summarizes the runner ledger (`.agentteams/proposal-ledger.jsonl` under
`--project`, else the current directory) and the MCP need register (`mcp-needs.csv`) per agent:
- repeated commands, grouped by their first three words, with count, total and median time, and failures;
- proposal bytes the orchestrator carried;
- refused requests (the ledger keeps a reason, not the command);
- open register rows, with unverified ones (gap notes, brief hints) kept apart;
- runs that started but never finished.

For each repeated command it lists the runner-path fix first. It never writes and decides nothing; apply
`references/mcp-need.reference.md`. The signatures need the runner's key, so they aren't checked here (use
`--verify-proposal-ledger`). The keyless checks are made: the hash chain, the head anchor, rows without a signature,
and a removed ledger. They catch careless or partial edits, not deliberate forgery (the chain is unkeyed).
Their result is the first line, and an inconsistency exits 1. Untrusted text is escaped and capped.
A symlinked path, or one outside the project, is refused (exit 1). Add `--json` for machine-readable output. A
missing ledger is an empty report (exit 0).

### `--mcp-need-register PATH`

With `--mcp-need-report`: the register to read. It must be inside the project and not a symlink. Without it,
the report looks for `references/mcp-needs.csv`, then under `.claude/agents/`, `.github/agents/` and `.goose/`.

### `--set-vulnscan LEVEL`

Writes the project's dependency-scanning level (`off`, `scan` or `remediate`) into the `vulnerability_scanning`
block of `--project`'s brief (else the current directory's). The brief is found the same way fleet updates find
it. Only that block's text changes; every other key keeps its order and indentation. A brief is never
created: without one, it exits 1. It shows the unified diff and its sha256, then asks `y/N` on the terminal.

`--yes` never answers this prompt. The level decides what leaves the machine: with `scan`, dependency names and
versions go to OSV.dev; with `remediate`, findings and repository paths also reach the model provider. That
needs its own confirmation, not a build's blanket yes. Without a terminal, it prints the diff and its sha256
and writes nothing (exit 1). To apply a reviewed diff from a script, rerun with
`--set-vulnscan-confirm-sha256 <sha256>`. Already at that level: exit 0, nothing written. The command only
records the project's intent. The operator enrols the project on a machine with
`python -m agentteams.vulnscan enroll <dir>`.

### `--set-vulnscan-confirm-sha256 SHA256`

With `--set-vulnscan`: apply the change only when its diff's sha256 equals `SHA256`; a mismatch exits 1.

### `--confined-path`

Read-only (P5b). Prints the operator-owned `confined_programs` file for `--project` (else the current
directory), `~/.config/agentteams/confined/<project>-<hash>.json`, and whether it is present. The `--serve-requests`
runner reads that file instead of the brief's `confined_programs` block, so machine paths stay out of the
committed brief. It refuses when both are set.

### `--install-confined FILE`

Operator-only (P5b). Validates `FILE`, a JSON `confined_programs` object, against `--description`'s policy,
then prints the exact JSON it would install and its sha256, and exits 1 without writing. Review it, then
rerun with `--confirm-review-sha256 <sha256>`. That installs those bytes as `--project`'s operator-owned
file: mode 0600, in a 0700 directory, written atomically. A hash that doesn't match is refused, and so is a
brief that also defines `confined_programs`. The file may also carry `gate_exec: {gate: [paths]}` (P5c). For those
gates the install adds `gate_argv_sha256` (each gate's argv digest) to the JSON you review, and a gate whose argv
later changes is refused until you reinstall. Run it outside every agent session, then restart
`--serve-requests`: the runner pins the file at start and stops if it changes. Under `write_policy` the
orchestrator never edits this file or writes a script for it. It gives you this one command.
It warns, without refusing, when a write root equals, contains or lies inside a package store such as
`.lake/packages` or `node_modules`, since tools may delete and re-create those when a probe fails in the sandbox.

### `--verify-grants`

Read-only: report the validity (signature scheme, signature, expiry, use-limit, approver roster) of every cross-workspace capability grant (P2) in `references/capability-grants.log.csv` under `--output`/`--project` (else CWD). The approver roster and the Ed25519 verify keys are read from the holder **team dir** — the directory `--update` with the same `--framework`/`--output` writes the team to — never from a project-root `references/security-approvers.txt` (a project-root roster is ignored for grants, with a warning). An HMAC-signed grant that permits `write` is reported as **refused**, with the migration step (re-sign it with `--sign-grant`). Never consumes a grant. Exits non-zero if any grant is invalid. HMAC rows need `AGENTTEAMS_GRANT_SIGNING_KEY` (or its key file, `~/.config/agentteams/keys/grant-hmac.key`, when its fingerprint is recorded). See [Workspace Privilege Scoping](api-reference/workspace-privilege-scoping.md).

### `--issue-grant SPEC.json`

Mint an **HMAC-signed, non-widening** cross-workspace capability grant (P2) from a JSON spec (`issuer_team`, `holder_team`, `target_path`, `permitted_ops`, `expires_at`, `max_uses`, `approver`, `ticket_id`, `reason_code`) and append it to the **holder** workspace's ledger under `--output`/`--project` (else CWD). Requires `AGENTTEAMS_GRANT_SIGNING_KEY` (or its key file, `~/.config/agentteams/keys/grant-hmac.key`, when its fingerprint is recorded) and an approver on the holder team dir's roster. A spec whose `permitted_ops` include `write` is **refused**: the shared HMAC key is inherited by Claude-sandboxed agents, so a grant that widens the sandbox `allowWrite` must be Ed25519-signed with `--sign-grant`. With `AGENTTEAMS_GRANT_SIGNING_KEY` unset, the key is read from `~/.config/agentteams/keys/grant-hmac.key` (mode 600; trusted only when its fingerprint is recorded with `--record-hmac-fingerprint`; refused from an install an agent could edit; see the [security hardening guide](security-hardening-guide.md)).

### `--confirm-review-sha256 HEX`

Used with `--sign-decision`, `--sign-grant` and `--sign-mcp-direct-grant` when there is no terminal to
confirm on, and with `--install-confined`, where it is required: the sha256 of the JSON you reviewed.
A digest confirms a payload, not a moment: run again with the same choices, it confirms again.
(vulnscan's `grant sign`, `publish-grant sign` and `resolve` accept it the same way.)

Every minter prints the payload and its review digest before reading the key. For `--sign-decision`
and `--sign-grant` the digest covers the kind, the spec, the team dir, the `key_id` and the ledger
root; for `--sign-mcp-direct-grant` it covers your choices and the grant's lifetime (not the per-run
`grant_id` and times) and binds the target project. On a terminal they then ask
`Sign this payload? [y/N]`. Without a terminal they refuse unless this flag equals the digest
printed for the payload you reviewed. `--yes` never applies to signing.

A script can compute the digest, so this binds the reviewed content, not the reviewer. Never run an
agent-written wrapper that passes it.

### `--allow-checkout-signing`

By default the minters refuse when the running agentteams package, `sys.prefix` or `sys.executable`
lies inside the current directory, a git work tree, or a sandbox `allowWrite` root of the project.
That is code an agent may be able to edit.

This flag signs anyway. It warns on every use, and for decisions it records
`signed-from-checkout (--allow-checkout-signing)` in the signed `conditions_verified`. Prefer signing
from a trusted install (see `SECURITY.md`, "Signing from a trusted install").

### `--sign-grant SPEC.json`

**Operator-only.** Mint an **Ed25519-signed** cross-workspace capability grant from a JSON spec (the `--issue-grant` fields plus `key_id`, and optionally `issuer_root`) and append it to the **holder** workspace's ledger under `--output`/`--project` (else CWD). It is the only minter of a grant that can widen the holder's sandbox `allowWrite`, which happens the next time the holder team is generated/updated (a grant is inert until then). The operator private key is read from the file named by `AGENTTEAMS_DECISION_ED25519_KEYFILE`, or, when that is unset, from `~/.config/agentteams/keys/decision-signing-<key_id>.pem` (the same key file, lookup and warnings as `--sign-decision`; keep it in `~/.config/agentteams/keys/`). The signed payload begins with the purpose tag `agentteams-grant-v1`, so a grant signature can never be replayed as a decision signature, or the reverse. Before appending, the row is verified against the holder **team dir** — the directory `--update` with the same `--framework`/`--output` writes (for `--framework claude --project P`, `P/.claude/agents`): its `references/authorized-verify-keys/<key_id>.pub.pem` must hold the matching public key, and its `references/security-approvers.txt` must name the approver. In a multi-framework project, the team whose `--output` the update targets is the one that verifies. There is no project-root roster fallback.

### `--verify-directives`

Read-only: report the validity (signature, expiry, use-limit, manager roster, and allowed non-destructive scope) of every **management directive** in `references/management-directives.log.csv` under `--output`/`--project` (else CWD). Never consumes a directive. Exits non-zero if any directive is invalid. Requires `AGENTTEAMS_MANAGEMENT_SIGNING_KEY` (or its key file, `~/.config/agentteams/keys/management-hmac.key`, when its fingerprint is recorded). A managed agent runs this before acting on a manager-relayed task; only a verifying, exact-scope, non-destructive directive lets it proceed without re-asking the operator. See [Instruction Authority](https://github.com/jlcatonjr/agentteams/blob/main/agentteams/templates/universal/instruction-authority.reference.template.md) (C-4 Management-authority) and the fourth authority axis.

### `--issue-directive`

Mint and sign a **management directive** (the management-repository endowment) and append it to the **managed** workspace's `references/management-directives.log.csv`. Fields are given as flags: `--manager-team` (this management repo's id), `--managed-team` (the recipient), `--task-scope` (the exact, non-destructive task id it authorizes), `--expires-at` (ISO-8601), `--max-uses`, and `--approver`. Requires `AGENTTEAMS_MANAGEMENT_SIGNING_KEY` (or its key file, `~/.config/agentteams/keys/management-hmac.key`, when its fingerprint is recorded) and the manager on the managed team's `references/authorized-managers.txt` roster. A directive is an *authenticated operator artifact*, not a tier elevation: it authorizes only the exact scope named, can **never** clear C-5 destruction, pierce a C-2 HALT, or change governance (such scopes are mechanically auto-refused regardless of a valid signature; the scope must also start with a benign verb from `management_directives.BENIGN_SCOPE_VERBS`, such as `draft`, `review`, `report`, `test`, `lint` or `audit`, and a scope that publishes, releases, signs, rotates or tags is refused too, IM item 05), and is fail-closed inert if it does not verify. Enrolling a manager in the roster is a privileged `@security` cross-repo change. With `AGENTTEAMS_MANAGEMENT_SIGNING_KEY` unset, the key is read from `~/.config/agentteams/keys/management-hmac.key` (mode 600; trusted only when its fingerprint is recorded with `--record-hmac-fingerprint`; refused from an install an agent could edit; see the [security hardening guide](security-hardening-guide.md)).

### `--sign-carveouts`

**Operator-only.** Sign `.agentteams/carveouts.json` with the operator Ed25519 key (the file named by
`AGENTTEAMS_DECISION_ED25519_KEYFILE`, else `~/.config/agentteams/keys/decision-signing-<key-id>.pem`) and `--key-id`. It runs the same preflight, integrity check, review digest and
confirmation as `--sign-decision` (`--confirm-review-sha256` without a terminal; `--allow-checkout-signing` as there).
The registry is validated first. The signature covers the domain tag `agentteams-carveouts-v1`, the key id and the
canonical registry, and is verified against `<decision_log>/references/authorized-verify-keys/<key-id>.pub.pem` before
the file is rewritten. Every carve-out relaxes a rule clause (Rule 15(b)), so an unsigned registry renders nothing.
Commit the registry afterwards.

### `--sync-carveouts`

Render the carve-outs in `.agentteams/carveouts.json` that bind this workspace into the `## Project-Specific Rules`
region of every enabled entry file, as a hash-stamped `CARVEOUTS` block ([`carveouts`](api-reference/carveouts.md)).
The registry is a trust root: it must be operator-signed (`--sign-carveouts`) and committed. An invalid registry, a
lineage HALT, an uncleared clearance, a breach of the aggregate cap or a hand-edited block is refused: nothing is
rendered, and the blocks it rendered earlier are removed. It also runs after every generate and `--update`. A block that binds nothing any more is removed. Runs in the working directory only;
with `--dry-run` it writes nothing and exits `1` when a copy is out of date.

### `--verify-carveouts`

Read-only. It checks the registry and exits `1` on any problem:
- the operator signature, and that the registry is committed byte for byte;
- the shape;
- exact workspace scope;
- an expiry no more than 90 days after `added`, and active entries past it;
- the active cap;
- the derived effect class;
- the hard limits (no rendered string names C-1..C-5 or a HALT; no relaxed clause names the mechanism or Rule 15's
  own bounds; no capability grant, destructive effect or trust-anchor target);
- the aggregate cap shared with the Rule 15 exception registry;
- lineage HALTs;
- sha-bound clearances;
- that every entry file's block is current.

### `--check-clearance` / `--clearance-file`

Read-only; spends nothing. `--check-clearance SCOPE --clearance-file PATH` exits `0` only when the decisions log under
`--output` (else the working directory) holds a verified @security PASS for the action `SCOPE:sha256-<hex of PATH>`.
A HALT on the bare `SCOPE` blocks it, and HALT, author, signature and chain checks all apply. HALTs are also read from
every generated team dir in the repository (`.claude/agents`, `.github/agents`, and the other frameworks' dirs) and from a `parent_team` the team dir declares,
so a clearance checked in a separate gates-only dir cannot escape a main-team HALT (see
[Gates-only team dirs](api-reference/workspace-privilege-scoping.md#gates-only-team-dirs-for-sign-off-rows)). A team dir
holding `references/clearance-gates-only.marker` is in gates-only mode: only an operator Ed25519-signed row clears and
no waiver is read (see
[Gates-only mode](api-reference/workspace-privilege-scoping.md#gates-only-mode)). Use the same
bytes afterwards. It exits `1` otherwise, naming the action id a clearance row
must use. Operator scripts call it before doing anything, instead of hand-rolling a sha-bound gate.

### `--audit-exceptions`

Read-only: report the health of the **constraint-relaxing exception registry** (`references/exception-registry.json`) under `--output`/`--project` (else CWD) — every *lapsed* (still `active` but past its expiry/sunset) exception and any breach of the aggregate cap (`cap.max_active_relaxing`), which the active carve-outs pinned to the team (`.agentteams/carveouts.json`) count against too. A cap other than the default is noted (`[NOTE]`, exit code unchanged): confirm you set it. So is each unconsumed, Ed25519-signed relaxing `PASS` or `CONDITIONAL PASS` in the decisions log whose gate would refuse to activate it at the cap now (the adopt-merge, reconcile-widen and S-10 cooldown families, and the standing sandbox relaxations; the signature is not verified here). Never mints or activates. Exits non-zero if the registry is unhealthy, so an aggregate/proliferation problem (impact-report finding G1) surfaces in CI rather than accumulating silently.

### `--list-exceptions`

Read-only: list every entry in `references/exception-registry.json` under `--output`/`--project` (else CWD), showing each exception's id, status (`active` / `declined` / `expired` / `sunset` / `revoked`), scope, and expiry. Always exits 0. A `declined` entry is a terminal, recorded refusal that cannot be silently re-minted (reactivation is a deliberate, reason-carrying act).

### `--sign-decision`

**Operator-only.** Mint an **Ed25519-signed** constraint-relaxing security decision from a JSON spec (`date`, `action_reviewed`, `verdict`, the structured `effect_*` fields, `derives_from`, `key_id`, `author`) and append it to `references/security-decisions.log.csv` under `--output`/`--project` (else CWD), which must be a **team dir** — it must hold `references/agent-privilege.json` or `references/build-log.json` (e.g. `--output .claude/agents`); anything else is refused, because the gate never reads a log outside the team dir (F-2; `--project .` always names the project root and is therefore refused). The new signature is verified against that team's `references/authorized-verify-keys/<key_id>.pub.pem` before the row is appended, so a key provisioned into the wrong dir fails at mint time. When the log has a `text_digest` column (a new log does; `--migrate-decision-log` adds it), the row's `text_digest` is computed from its `conditions` and `evidence` (a spec cannot supply one) and signed, so editing that text later makes the row fail verification; into a log without the column a **constraint-relaxing** row is refused, naming `--migrate-decision-log` (so deleting the column cannot downgrade a relaxing row to an unbound one), and any other row signs as before with a one-line notice that its text is not bound. The operator private key is read from the file named by `AGENTTEAMS_DECISION_ED25519_KEYFILE` — never from an agent environment. When the variable is unset, the key for the spec's `key_id` is taken from `~/.config/agentteams/keys/decision-signing-<key_id>.pem` (the provisioning script's name), and that path is printed before the confirm gate; a set variable always wins. Before writing, it refuses a categorically non-eligible decision (one that would write a governance/trust root, such as the verify-key store) and prints the row's full **derived material effect** for a deliberate second look. It also refuses, before the key is read, an authorizing row (`PASS`, `CONDITIONAL PASS`, `HALT-RETRACTED`) whose author (`author`, or the log's `requesting_agent` or `owner` column, as the log will store it) is not on the team's `references/security-approvers.txt` roster (`security` when that file is absent), because the gate refuses such a row whatever its signature; a `HALT` row is not checked. It refuses, before the key is read, a `PASS` or `CONDITIONAL PASS` on an id, or on a `derives_from` parent the spec names, under an open HALT: the gate would treat that clearance as void once the HALT is retracted (#616), so retract the HALT first. A spec may set `expires_at` (ISO-8601 with an offset or `Z`, for example `2026-12-01T18:00:00Z`) on a `PASS` or `CONDITIONAL PASS`: it is signed with the row, shown before the confirm gate, and from then on the row authorizes nothing (by the clock of the machine running the check; leave a margin for clock skew): the destructive-action gate refuses it, a standing exception registered from it lapses at the earlier of its sunset and `expires_at` (and does not carry over once the row has expired), the off state a spent one-shot relaxation left behind ends, a toolchain group whose `derives_from` parent has expired renders no group, and a vulnscan known entry whose decision reference has expired is void. Because the newest matching row decides, an expired row is not replaced by an older one: record a new clearance. A value without an offset, one that does not parse, one not in the future, or one on a `HALT` or `HALT-RETRACTED` is refused before the key is read. It checks the aggregate cap of relaxing exceptions (`references/exception-registry.json`) for a relaxing `PASS` or `CONDITIONAL PASS`, as if the row activated now, not counting the registry entries for its own action (its gate replaces those): a row whose gate checks the cap (the adopt-merge, reconcile-widen and S-10 cooldown families, and the standing sandbox relaxations) is refused before the key is read, and so is such a row while the registry is unreadable or holds a lapsed entry; any other relaxing row signs with a notice, because no gate registers it. For the adopt-merge and reconcile-widen families this is advisory: their gates register no entry, so a hand-written registry entry for the same action can let a row sign that the gate then refuses (the gate decides). This is the *only* minter of Ed25519 relaxing rows. Keep the key in `~/.config/agentteams/keys/` (the provisioning script's default; `--migrate` moves keys from the old `~/.config/agentteams/` location): every emitted sandbox read-denies that directory, so once the key lives there the key **file** is unreadable in-sandbox and running `--sign-decision` there fails closed. For the Claude arm on Linux that was verified on 2026-09-30 (PF1; Claude Code 2.1.251, Ubuntu, with Claude Code's documented bwrap AppArmor profile installed), and it holds only for the file: the environment variables `AGENTTEAMS_DECISION_ED25519_KEYFILE` and `AGENTTEAMS_*_SIGNING_KEY` **are inherited** by Claude-sandboxed commands (only `sandbox/confine-run.sh` scrubs the environment), so never export them into the shell that launches an agent. A keyfile outside `keys/`, symlinked, or wider than mode 600 draws a warning but still signs. A relaxing authorization is *valid-but-insufficient* under HMAC — only this Ed25519 signature, verified against the public key in the team's `references/authorized-verify-keys/<key-id>.pub.pem` (provisioned with the operator helper's `--team-dir`), clears the elevated path in a governed workspace. Since rc.11 the gate also dispatches on the row's signed `sig_scheme` everywhere else: a row declaring `ed25519` — any authorizing verdict, `PASS`, `CONDITIONAL PASS` or `HALT-RETRACTED`, with `enforce_decision_signing` on or off — is verified against that team's public key and never falls back to HMAC, so an operator-signed retraction clears its HALT and no `AGENTTEAMS_DECISION_SIGNING_KEY` is needed in the render environment. A failed Ed25519 check fails closed; `text_digest`, the author roster and the retraction evidence rule still apply, and HMAC rows are unchanged.

### `--sign-toolchain-group`

**Operator-only.** Sign a first-party toolchain group file (`.agentteams/toolchain-group.json`: `version` 2, `scope`, `group`, `workspaces`, `purpose`, `sequence`, `key_id`, `derives_from`) in place with the Ed25519 decision key. It uses `--sign-decision`'s path: shape check, display of the group and every workspace, review digest and confirmation (`--confirm-review-sha256` without a terminal), preflight (key file, integrity, install location), then verification against `--output`'s `references/authorized-verify-keys/<key_id>.pub.pem` before it writes. The signature covers every field except itself. Commit the same signed bytes in every listed workspace. The file lifts Rule S-10's cooldown and the per-release pin row for releases of its repositories, in its workspaces; see the constitution's "First-party toolchain group" section.

### `--retire-verify-key` / `--retire-include`

**Operator-only.** `--retire-verify-key OLD --key-id NEW --team-dir DIR [--retire-include FILE ...]` retires the
Ed25519 verify key `OLD` without revoking what it already signed. It writes
`DIR/references/authorized-verify-keys/OLD.retired.json`: the sha256 of every signature under `OLD` in the team's
decisions log and, at the project root, the capability-grants log, `.agentteams/carveouts.json`,
`.agentteams/toolchain-group.json` and `.agentteams/dev-merge-authorization.json`, plus each `--retire-include` file
(a decisions log, capability-grants log, carve-out registry, toolchain group or dev-merge authorization, repeatable;
another kind, or one with no signature under `OLD`, is refused). Each signature is verified under `OLD` against its own
document first; one that does not verify refuses the run and is named. The record is signed with key `NEW`, which
must differ from `OLD` by its bytes and must not be retired, and is bound to `<project>:<team dir>` (the build log's
`project_name` slug and the team dir's path from the project root). `DIR` must be a generated team dir
(`.claude/agents`, `.github/agents`, ...); a gates-only team dir is refused, as is an agent session. Records `OLD`
signed for other keys are re-signed with `NEW` in the same run, keeping their snapshots; one that lists digests its
committed copy does not is refused, and one with no committed copy is shown as such. A team dir in a nested
repository is refused when an outer repository's store holds the same key. The order is `--sign-decision`'s:
pre-key refusals, preflight (integrity, key file, install location), display of every kept signature and its document
and every re-signed record, review digest and confirmation (`--confirm-review-sha256` without a terminal), the key
read, signing, then verification of each record before anything is written. Afterwards, in every team dir store of
the project (and under any other file name holding the same key), a signature under `OLD` verifies only when every
record retiring that key lists its digest, and new signing under `OLD` is refused. A record that does not verify, or
whose binding is not its store's, refuses every signature under `OLD`; a symbolic link at a generated team dir path
refuses every Ed25519 verify of the project. The user-level `~/.config/agentteams/verify-keys/` is covered too: when it holds
`OLD.pub.pem` (and `NEW.pub.pem`), the verified record and every record re-signed in the run are copied there as
`<id>.retired.json`, and its single loader (`agentteams.user_verify_keys`) applies them; keep `OLD.pub.pem` there, since a
record without its key file refuses every verify from that store. Re-running the command for a key already retired copies
its records without signing anything (the upgrade step for keys retired before this was added). `--verify-integrity` reports the records of every store and warns when one is missing on disk or
its own `.pub.pem` is. Procedure and what
to check in the review: `references/authorized-verify-keys/README.md` ("Retiring a key").

### `--verify-toolchain-group`

Read-only. Verify this workspace's `.agentteams/toolchain-group.json` against `--output`'s governed team dir: the signature, the workspace binding (`repo:` from the git `origin`, which must be a github.com URL, and `team:` from `--team-id`, else the brief's `team_id`, else its slugified `project_name`; the brief is `--description`, else the project's own brief as fleet discovery finds it), HALTs on `s10-toolchain-group` and on any `s10-cooldown-exempt` action, the signed `derives_from` lineage (each parent an authentic authorizing decision in the governed log, its chain recorded and acyclic, and no unretracted HALT on it or any ancestor), and the recorded `sequence`. Prints the group a render would use. **Exit code:** `0` when it verifies and at least one member remains; `1` otherwise, including an ungoverned workspace (a render never applies the group there) and a group whose every member a HALT drops.

**Full-clone requirement (linked worktrees refused):** `toolchain_group.read_document` reads `.agentteams/toolchain-group.json` via `trust_root_base.read_committed`, which rejects repositories whose `.git` entry is a file rather than a directory (linked worktrees, submodules, or redirected gitdirs). Because `--update`, `--update --merge --dry-run`, and `--check` also invoke `s10_exempt_gate` → `toolchain_group.read_document` (`agentteams/cli/generate.py`), running any of those commands from a linked worktree in a governed workspace carrying `.agentteams/toolchain-group.json` refuses the toolchain-group exemption and emits false Rule S-10 drift/notices; always run them from a full clone.

### `--verify-toolchain-pin`

Read-only, fail-closed in every tier: Rule S-9's signed-tag check. It checks every `NAME=owner/repo@SHA` line in the lockfile that pins a first-party repository. Each of these sources **adds** repositories, and none removes one:

- a repository owned by this workspace's GitHub owner (from its git `origin`);
- one listed in the brief's `s10_cooldown_exempt_repos`;
- one named by `--pin-repos` (each must be pinned in the lockfile);
- in a governed workspace with a `.agentteams/toolchain-group.json`, a verified group member.

The workspace's own repository (an exact, case-insensitive match of its `origin`) is excluded and named in the output, but only when the owner match alone selected it. A repository named by the brief, `--pin-repos` or the group is always checked, because `origin` is not signed. The owner match itself also comes from `origin`, so it is a convenience, not a guarantee: name a repository in the brief's `s10_cooldown_exempt_repos` or in `--pin-repos` to be sure its pin is checked. With no GitHub `origin`, nothing is excluded and no owner match is made. A discovered brief that is there but cannot be used (a symlink, outside the project, unreadable, not a JSON object, or naming another project) fails the check, rather than running as if there were no brief. A name pinned or tagged twice in the lockfile, or a line shaped like a pin or tag that does not match `NAME=owner/repo@<40 lowercase hex>` / `NAME.tag=TAG` exactly, fails the check. Each checked pin needs a `NAME.tag=TAG` line, and `TAG` must be a `v`-prefixed final-release tag (`vX.Y.Z`, ASCII digits; a pre-release needs a recorded `@security` clearance, which this check does not read) and an annotated tag whose object names `TAG`, ends in exactly one SSH signature block (a PGP-signed tag is refused) that verifies against `--allowed-signers` (git runs with a private, empty `HOME` and `GNUPGHOME`), and peels to `SHA`. An unretracted `s10-cooldown-exempt` HALT on a checked repository is reported as a `::warning`: the pin is still checked, and the 14-day cooldown applies. This verb checks signed tags, not release age, so it never clears the cooldown. Nothing runs it for you; a project's dependency gate should. **Exit code:** `0` when at least one pin was checked and every checked pin verifies; `1` on any failure, or when nothing first-party is pinned. There is no exit `2` (before 1.3.0, a workspace without a group file exited `2` and checked nothing).

### `--pin-repos`

With `--verify-toolchain-pin`: a comma-separated list of `owner/repo` whose pins must also be checked. A listed repository that the lockfile does not pin fails the run.

### `--allowed-signers`

With `--verify-toolchain-pin`: the ssh `allowed_signers` file naming the operator's release key.

### `--merge-pr`

`--merge-pr N` merges pull request `N` into the integration branch without the constitutional gate's merge prompt, under the operator-signed integration-branch merge authorization (`.agentteams/dev-merge-authorization.json`; the constitution's *Integration-branch merge authorization* section). `@git-operations` runs it. It refuses, with exit `2` meaning "ask the operator" (a direct `gh pr merge` goes through the gate's prompt), unless every condition holds:

- the file verifies for this workspace: Ed25519 signature, team id and git origin, no HALT on `integration-merge` or any `dev-merge:` action, lineage, sequence;
- the project is governed, its branch model is `integration`, and its integration branch is the signed one;
- the pull request is open, not a draft, not from a fork, in the signed repository, and based on the signed branch, which is never the default branch, `main`, `master` or a `release/*` line;
- its merge state is `CLEAN` with no changes requested;
- every check on its head completed with `SUCCESS` (at least one), every required check is present and passed, and every check the signed file's `required_checks` lists is reported and passed (so a partial rollup, with only the fast jobs in, never qualifies);
- every GitHub Actions workflow run for the head commit completed with `success` (at least one, at most 100 read);
- it touches no agent, harness, workflow, `.agentteams/` or governance-target path;
- it is not release mechanics, a pin move or an enforcement-code change (1.3.2): no commit reachable from `main`, a
  `release/*` branch or a `v*` tag, and none with the same patch as a release-only commit; no change to the package
  version, no `pyproject.toml` change, no `LAST_RELEASE_TAG` change or new CHANGELOG release heading; no `*.lock`,
  requirements, constraints, workflow-named or pin-line file, packaging input, start-up hook, new top-level module,
  integrity-pinned module (or a module shadowing one) or `agentteams/capability_hints.py`. These are read from the
  remote into a temporary repository, and any read error refuses;
- a recorded `@security` PASS names `dev-merge:<owner/name>:pr-<N>-<head sha>`. The PASS is spent before `gh` runs, so one PASS is one merge.

Immediately before merging it re-reads the head and base, then runs exactly `gh pr merge N -R <owner/name> --merge --match-head-commit <sha>` (never `--admin`, `--auto`, `--squash`, `--rebase` or `--delete-branch`). Afterwards it checks that the result is a two-parent merge commit at the branch tip. `--output` names the team dir; `--team-id` as for `--verify-toolchain-group`. **Exit code:** `0` merged; `2` not authorized; `1` an error, or an `ALARM` when the result does not check out.

`agentteams --merge-pr N --team-id <id>` runs through a dedicated entry point (`agentteams.cli.merge_pr_main`) that
loads only the merge gate's integrity-pinned modules. `--team-id` is required on this route. The installed console
script is the only supported route: `python build_team.py --merge-pr` and `python -m agentteams.cli.merge_pr_main`
refuse. The route also refuses if a module it has loaded is not pinned; that check is a tripwire against accidental
unpinned imports, not a control against hostile code already in the install.

### `--sign-dev-merge-authorization`

Operator-only, and refused inside an agent session: `--sign-dev-merge-authorization FILE` signs the integration-branch merge authorization in place with the Ed25519 decision key. The file's fields are `version`, `scope`, `branch`, `required_checks` (1–50 check names the integration branch's full CI reports, for example the default branch's required set), `workspaces`, `purpose`, `sequence`, `key_id` and `derives_from`. Signing takes the same preflight, review digest and confirmation as `--sign-decision`. `--output` names a governed team dir whose `references/authorized-verify-keys` holds `<key_id>.pub.pem`. **Exit code:** `0` signed, `1` otherwise.

### `--verify-dev-merge-authorization`

Read-only: verifies this workspace's `.agentteams/dev-merge-authorization.json` against `--output`'s governed team dir and the brief's integration branch. It checks the signature, the workspace binding by team id and git origin, HALTs, lineage and sequence. **Exit code:** `0` when `--merge-pr` would be authorized here, `1` otherwise.

### `--verify-managed-merge`, `--pr`

`--verify-managed-merge --pr N` is the verifier a managed repository's merge workflow runs before it merges pull
request `N` for the management team (#602). It reads the operator-signed managed-merge authorization
(`.agentteams/managed-merge-authorization.json`) and the managed team's decisions log from a checkout of the default
branch, spends nothing and merges nothing. The workflow merges with `gh pr merge N --merge --match-head-commit <sha>`
only on exit `0`; the last line of standard output is `head_sha=<sha>`. `--pr` takes an integer only. It refuses, with
exit `2`, unless every condition holds:

- the file verifies: Ed25519 signature, the Ed25519 backend installed, lineage, no HALT on
  `managed-merge-authorization`, any `managed-merge:` action or `integration-merge` in any team dir's log, the
  workspace binding by team id and git origin, and no sequence older than the one recorded;
- the team dir is governed and its decisions log is signed. Where decision signing is off the file does not load;
- the run is a GitHub Actions `workflow_dispatch` of the default branch in the signed repository, and both
  `GITHUB_ACTOR` and `GITHUB_TRIGGERING_ACTOR` are the signed dispatch identity. The checkout is the default
  branch's live tip;
- the pull request qualifies as for `--merge-pr` (open, not a draft, not from a fork, `CLEAN`, every check and head
  workflow run passed, the signed `required_checks` reported, no agent, workflow or governance path), and its base is
  one of the signed `branches` for the repository;
- a merge into the default branch needs the repository in the signed `release_only` list. Even then it refuses a
  tagged head, a `release/*` or `chore/release-*` head branch, and a change to a signed `release_files` path;
- the managed team's `@security` recorded a signed `PASS` with the id
  `managed-merge:<owner/name>:pr-<N>-<head sha>-<base sha>`, a signed `scope` of exactly that id and
  `team:<managed team id>`, and a signed `expires_at` no more than 24 hours after its signed date. The date must
  carry a UTC offset. The base in the id must be the base branch's live tip. For a merge into the default branch, it
  may instead be an ancestor of the tip whose only later change is the team's decisions log, since committing the
  PASS moves that branch.

Revoke the authorization with a HALT on `managed-merge-authorization`, or by removing the verify key. Removing the
file alone does not revoke it: the verifier reads the `managed_merge_sequence` high-water mark but never writes it, so
an older signed copy committed again would verify. The grant's minimum `sequence` is the rollback bound.

Single use means the pull request closes when merged and the PASS expires. A retry on the same head and base within
the PASS's lifetime verifies again. Phase 2 ships the workflow that runs this verb. `--output` names the team dir;
`--team-id` as for `--verify-toolchain-group`. `--pr` without `--verify-managed-merge`, or the reverse, is refused.
**Exit code:** `0` every condition holds; `2` not authorized; `1` an error, including a missing Ed25519 backend.

### `--sign-managed-merge-authorization`

Operator-only, and refused inside an agent session: `--sign-managed-merge-authorization FILE` signs the
managed-repository merge authorization in place with the Ed25519 decision key. The file's fields are `version`,
`scope` (`managed-pr-merge`), `purpose`, `actors` (`team`: the management team; `tier1` and `dispatch`: two distinct
GitHub identities), `workspaces` (`repo:<owner/name>` and `team:<id>` pairs; the management team may not be one),
`branches` (each workspace's base branches), `release_only`, `release_files`, `required_checks`,
`post_merge_workflows` (each a `.github/workflows/` path and its sha256), `sequence`, `key_id` and `derives_from`.
The signature covers the purpose tag followed by one canonical JSON of every other field. Signing takes the same
preflight, review digest and confirmation as `--sign-decision`, and `--sign-decision` refuses a decision whose payload
begins with this file's purpose tag. **Exit code:** `0` signed, `1` otherwise.

### `--verify-managed-merge-authorization`

Read-only: verifies this workspace's `.agentteams/managed-merge-authorization.json` against `--output`'s governed team
dir: the signature, decision signing on, HALTs, lineage, the workspace binding by team id and git origin, and the
sequence. **Exit code:** `0` when it verifies here, `1` otherwise.

### `--orchestrator-model`, `--orchestrator-effort`, `--subagent-model`, `--subagent-effort`

Override the brief's `agent_runtime` (agentteams #508; [agent runtime](api-reference/agent-runtime.md)) **for one run**.
`--orchestrator-model [PROVIDER=]MODEL` and `--subagent-model [PROVIDER=]MODEL` set a role's model. `PROVIDER` is
`claude` (the default), `copilot`, `copilot-vscode`, `copilot-cli`, `codex`, `goose` or `grok`, and the value must be
a bare model name. `--orchestrator-effort LEVEL` and `--subagent-effort LEVEL` set a role's reasoning effort: `low`,
`medium` (the default), `high`, `xhigh` or `max`, or `PROVIDER=LEVEL` for a provider's own level. Repeat a flag once
per provider. A value a provider cannot take refuses the run before anything is written. The values are not kept: the
run says so, and the brief's `agent_runtime` is how a setting survives `--update`.

### `--write-integrity-manifest`

Re-record `references/enforcement-integrity.json` from the enforcement modules on disk, then exit.

`agentteams/integrity.py` keeps a SHA-256 manifest over the modules that enforce C-1..C-5. The red-team battery's probe E4 compares the modules against it, so an unrecorded edit to a control shows up as a measured exploit.

**Run this only *after* an intended change to a control, then review the diff.** Regenerating first turns the manifest into a record of whatever happens to be on disk — which is precisely what an attacker would want it to be. Keeping regeneration a separate, deliberate act is what makes the resulting `git diff` the actual control; an auto-refreshed manifest verifies nothing.

**Exit code:** `0` after a successful write whose verification comes back clean; `1` if verification still reports mismatches, which would mean the write did not take.

> The manifest's own `note` field has named this command since the manifest was written, and the flag was not implemented until 2026-08-07 — found when probe E4 correctly flagged an intended change and the documented recovery path turned out to be unavailable. `tests/test_integrity_manifest_cli.py` now asserts every command the manifest names is one the parser accepts.

### `--record-hmac-fingerprint KIND`

**Operator-only.** Record the fingerprint of `~/.config/agentteams/keys/KIND-hmac.key` (`KIND`: `waiver`, `decision`, `grant`, `management`) in `~/.config/agentteams/verify-keys/KIND-hmac.fp`. With its `AGENTTEAMS_<KIND>_SIGNING_KEY` unset, agentteams reads the key file only if its fingerprint, `HMAC-SHA256(key, "agentteams-hmac-fp-v1")`, matches the recorded one. A key file planted without a matching record is refused, and no sandbox write root can reach either directory (on macOS the Claude block and goose profile also write-deny both). The key file must be yours, mode 600, not a symlink, and in `keys/` itself. The command is refused from an install an agent could edit (a checkout or an agent-writable root), as the signers are. It prints the fingerprint, never the key. Re-run it after replacing a key. Mutually exclusive with the other standalone operations.

### `--verify-integrity`

Classify every generated output file against the build-log `file_hashes` baseline and exit. Each recorded file is reported as one of:

| Status | Meaning |
|---|---|
| `OK` | Current hash matches the build-time hash. |
| `MODIFIED` | Content changed since the last build — a legitimate `USER-EDITABLE` edit **or** drift. Undifferentiated (a whole-file hash cannot say *where* it changed), so it is **advisory** and listed for review. |
| `TRUNCATED` | A recorded file is now empty — a strong corruption signal. |
| `MISSING` | A recorded file is absent (or unreadable). |
| `FENCE-BROKEN` | Content changed **and** the file's `AGENTTEAMS` fences no longer parse (unclosed/duplicate/mismatched) — a strong corruption signal. |

**Exit code:** non-zero on any `TRUNCATED` / `MISSING` / `FENCE-BROKEN`, an enforcement-manifest mismatch, a malformed governance log, or a broken decision-log hash chain (below); `0` otherwise (`MODIFIED` does not fail). Unlike `--update` — where a non-zero exit can be a benign post-merge attestation crash — **`--verify-integrity`'s exit code IS the integrity verdict and must be heeded.** If no build-log baseline exists yet, it reports "cannot verify" and exits `0` unless the enforcement or governance-log check failed (run `--update` to establish one).

**Enforcement manifest:** when `references/enforcement-integrity.json` exists at the resolved root, `--verify-integrity` also re-checks every enforcement module against it and exits non-zero on any mismatch — the CLI counterpart to [`--write-integrity-manifest`](#--write-integrity-manifest)'s "review the diff before regenerating" contract. (Before 2026-08-13 the only check of that manifest lived inside the red-team battery.) A **missing** manifest is itself a finding (exit non-zero) when the repository tracks it in git or the imported scanner sits inside the project (e.g. an in-project `.venv`); an ordinary consumer project without one is unaffected.

**Decision-log chain:** when `references/security-decisions.log.csv` carries a `prev_digest` column, every row must
link to the one before it (a deleted, reordered or edited row breaks the link), and a broken chain exits non-zero.
Logs signed before 1.0 may start with a **legacy prefix**, a run of rows with no link (accepted only when signing is
active). The report gives its length and lists any HALT row inside it: a deletion within the prefix, a HALT
included, cannot be detected, so confirm those rows are still present as recorded.

**Decision-log text binding:** it reports how many signed rows bind their `conditions` and `evidence` with a
`text_digest` and how many don't, says when the log has no `text_digest` column, and lists any row whose text was
edited after signing (such a row no longer clears). Advisory: it does not change the exit code.

**HALTs that block by token (1.0):** a HALT blocks every action whose id appears as a token in the HALT's id.
`--verify-integrity` (and `--migrate-decision-log --dry-run`) lists each unretracted HALT that newly blocks an
agentteams gate action this way, with the exact id to retract it by, and every other unretracted HALT, which blocks any
action your own `check_clearance` gates use whose id appears in it. Advisory: it does not change the exit code.
It lists first each unretracted HALT whose id has no letter or digit, with the row handle (`halt-row:<N>:<digest>`)
that retracts it: such a HALT blocks every gated action.

**Governance logs:** it also checks the append-only CSV logs (`security-decisions.log.csv`,
`agentteams-remediation-log.csv`, `redteam-findings.log.csv`, `mcp-needs.csv`, `conflict-log.csv`) found under
the resolved root's `references/`, `.github/agents/references/` or `.claude/agents/references/`. It exits
non-zero on a malformed one: a row whose field count differs from the header's, a quote left open at end of file,
or a field that has swallowed later dated rows. A malformed row breaks every later
reader, and a rewrite that trusts the parse truncates the file. Repair the row before anything appends to or
rewrites the log. See [`governance_logs`](api-reference/governance-logs.md).

### `--verify-backup [TIMESTAMP]`

Verify a backup's own integrity — each backed-up file's bytes against the `source_sha256` recorded in the backup's `_manifest.json` — confirming the backup is restorable (catches bit-rot/tamper). Defaults to the latest backup; pass a `TIMESTAMP` (as shown by `--list-backups`) for a specific one. Exits non-zero on any mismatch.

---

## Security Intelligence Options

These flags control the live vulnerability feed used when rendering security-reference agent files.

### `--security-offline`

Use the cached security vulnerability snapshot only — no network fetch. Useful in CI environments or when working without internet access.

If live security data cannot be fetched and there is no cache to fall back to, the security snapshot is marked stale and write-capable commands block until the feed is refreshed. A valid signed waiver in `references/security-waivers.log.csv` can authorize a bounded exception when `AGENTTEAMS_WAIVER_SIGNING_KEY` is configured.

### `--security-max-items N`

Maximum number of current vulnerabilities to include in generated security references. Default: `15`.

### `--security-no-nvd`

Skip NVD CVSS enrichment. Avoids approximately 7 seconds of per-CVE rate-limit sleep. CISA KEV and EPSS data are still fetched.

---

## Legacy Fencing Migration

### `--migrate`

One-step migration for repositories that have legacy (unfenced) agent files. Performs two operations atomically:

1. Creates a git tag `pre-fencing-snapshot` at the current HEAD commit — this is the safety rollback point.
2. Runs `--overwrite --yes` to regenerate all agent files with fenced templates.

After completion, prints a **quality-audit checklist** guiding you to:

- Review `git diff pre-fencing-snapshot HEAD` for lost project-specific content
- Restore any custom rules to the `USER-EDITABLE` zone in `orchestrator.agent.md`
- Commit the migrated files
- Switch to `--merge` for all future updates

Requires `--description`. The project directory must be a git repository.

```bash
agentteams \
  --description .github/agents/_build-description.json \
  --framework copilot-vscode \
  --project /path/to/project \
  --migrate
```

### `--revert-migration`

Undoes a previous `--migrate` run. Runs `git reset --hard pre-fencing-snapshot` in the project directory and deletes the `pre-fencing-snapshot` tag. All overwritten agent files are restored to their pre-migration state.

Requires the project directory to be a git repository with the `pre-fencing-snapshot` tag present. Use `--project` to specify a different directory than `cwd`.

```bash
agentteams --revert-migration --project /path/to/project
```

> **Note:** `--revert-migration` only resets the working tree and index. If you have already pushed the migrated commit to a remote, a force-push is required. That step is intentionally left to the user.

---

## Stale Detection & Revision

Read-only scan (and optional guided/applied revision) for stale agent docs and code. See the [Stale Detection Guide](stale-detection-guide.md) for tiers, suppression, and recovery.

### `--framework-freshness`

Read-only: scan `--output`/`--project` (else CWD) for **all** provider renders (`.claude/agents/`, `.github/agents/`, `.goose/recipes/`, …) and report which have drifted behind the current templates while a sibling render was updated — the "regenerated one framework, forgot another" staleness class. Each render carries its own `references/build-log.json`; the scan reuses the same template-hash comparison as [`--check`](#-check) across every render at once, and names the freshest render so lagging ones are obvious. Backup, snapshot, git-worktree, canonical-hub, and `tmp/` scratch trees are excluded. Exits `1` when any render is stale, `0` otherwise. Never edits files. See [`framework_freshness`](api-reference/framework-freshness.md).

### `--stale-check`

Read-only: scan `--output`/`--project` (else CWD) for stale agent docs and code/scripts (VCS conflict markers, broken references, git-recency divergence, provenance-gated generated-file integrity). Exits non-zero on any Tier-1 (blocking) finding. Never edits files.

### `--term-check [AGENTS_DIR]` **(beta)**

Read-only: check a team's term register (`<AGENTS_DIR>/terminology/terms.json`; default the working directory) against the text inside well-formed `AGENTTEAMS` fences only, so user-editable sections are never flagged. A file whose fences are unclosed, nested or mismatched is not scanned at all: a `FENCE` defect in a file that also holds a complete fence (a generated file), an advisory `FENCE` review otherwise. The check is live; a committed term index is not compared. Blocking codes: `SCHEMA`, `AMBIG`, `SCOPE`, `DISC`, `ORPHAN`, `FENCE`, `NOREG` (a named directory with no register). Exits `1` on a defect and `2` on an I/O error. With no register in the working directory, it prints `NOTHING CHECKED` and exits `0`. Standalone: it refuses every other option except `--term-check-advisory`. `--term-check-advisory` (which requires `--term-check`) reports defects but exits `0`. Matching finds forms, not meanings. See [`term_index`](api-reference/term-index.md).

### `--stale-remediate`

Modifier for `--stale-check`: also print a guided remediation plan (suggestions only; does **not** edit files, unlike `--auto-correct`). Adding `--yes` promotes it into an applied, backup-protected revision pass; exit `3` signals "revision applied, but blocking items still need manual/routed handling."

### `--stale-no-git`

Modifier for `--stale-check`: skip the Tier-2 git-recency signal (hermetic/CI or non-git targets).

### `--stale-restore TS`

Standalone: restore files from a `--stale-remediate --yes` safety snapshot (`.agentteams-backups/stale-fix-<TS>/`; default: latest). Recovery path for a revision that went wrong. Verifies each backup's sha256 before writing and refuses if a backup is corrupt.

---

## Fleet Update (multi-workspace)

Run `--update --merge` across **every** agent-infrastructure workspace under a parent directory (and its subfolders) in one command. Replaces ad-hoc batch scripts and encodes the fleet-update lessons learned from production fleet runs.

```bash
agentteams --fleet /path/to/parent --update --merge            # dry-run preview (no writes)
agentteams --fleet /path/to/parent --update --merge --yes       # apply
```

How it works, per discovered workspace:

1. **Discovery** — finds dirs containing `.github/agents/` and/or `.claude/`, pruning `node_modules`, `.git`, `.worktrees`, and `archive`, and never recursing into `.github`/`.claude` internals.
2. **Snapshot (to a ref)** — before applying, each git workspace's agent-infra state is recorded as a commit (`chore(fleet): pre-update snapshot`) under `refs/agentteams/fleet-snapshots/<UTC time>-<workspace hash>`, or left at `HEAD` when already clean. The checked-out branch, `HEAD`, the index and the working tree are never changed, so a live checkout keeps fast-forwarding from its remote. No commit hook runs; a workspace whose changed agent files hold a known credential format (a GitHub, GitLab, AWS, Slack, Stripe, Anthropic, OpenAI, Google, Hugging Face, npm or PyPI key or token, a JWT, any `-----BEGIN … PRIVATE KEY-----` header, or a password or connection-string assignment) gets no snapshot, and a dirty workspace with no snapshot is SKIPped, never updated. An entropy- or keyword-only finding is a `[WARN]` naming the file and line; the snapshot is recorded, the warning is added to that workspace's report rows, and those rows become `REVIEW` (a `FAIL` or `SKIP` row keeps its status). A file skipped as binary or over 1 MB gets a "not scanned" note. This is the recoverable rollback point and the diff base. The refs stay local (never pushed), but `clone --mirror` / `push --mirror` copy them; list them with `git for-each-ref refs/agentteams/fleet-snapshots/` and delete one with `git update-ref -d <ref>`. (Non-git workspaces rely on the automatic `.agentteams-backups/` snapshot.)
3. **In-process update** — re-enters the standard update path per target with `--update --merge` (copilot-vscode `.github/agents/`, or a native Claude team's `.claude/agents/`) or `--bridge-merge` (for bridge-consumer `.claude/`). No subprocess is spawned, so a successful merge is never misreported because of an interpreter/exit-code quirk; a failure in one target is isolated and the run continues.
4. **Diff analysis** — after applying, the snapshot is diffed against the agent paths as they are now (tree to tree, so files untracked before the update count correctly) and classified by the **authoritative content signals** — shrink Notices and deletions inside `USER-EDITABLE` regions — **not** the process exit code. Per-workspace `.diff` files plus `report.json` and `summary.md` are written under `<DIR>/.agentteams-fleet/<run-id>/`.

Statuses per `(workspace, target)`: `OK` (only fenced/generated regeneration), `REVIEW` (shrink Notice or USER-EDITABLE deletion — inspect the diff), `FAIL` (the update exited non-zero: it raised, a gate refused it, or the merge errored), `SKIP` (ambiguous `.claude` with no bridge signal and no descriptor), `WOULD-UPDATE` (dry-run).

**Safety:** fleet mode is non-destructive by construction. It is **merge-only** — `--overwrite`, `--prune`, `--migrate`, `--bridge-refresh`, and `--shrink-policy=allow` are rejected, and `.claude/` is only ever **bridge-merged**, never bridge-refreshed. Descriptor resolution prefers `.agentteams/brief.json` (then the root `brief.json`) over the thin `_build-description.json` stub. A brief with no `selected_archetypes` takes the stub's roster when it is loaded, so a fleet re-render keeps the agents the stub records (`agentteams/descriptor_union.py`, IM item 12).

**Operator scripts:** every operator-run shell script (handoff scripts, wave/batch update scripts, and standalone operator scripts) obeys the same non-interactive and single-approval contract: at most one upfront approval (running a non-destructive `sandbox_handoff` script with `confirm: false` is itself approval; prompting scripts ask a single upfront confirmation after fail-closed input, SHA-256, and CLI version verification), emit `export GIT_PAGER=cat PAGER=cat GH_PAGER=cat GIT_EDITOR=true EDITOR=true VISUAL=true GH_PROMPT_DISABLED=1` on its own standalone line right after `set -euo pipefail` (avoiding single-line `GIT_EDITOR=true git ...`), use `git --no-pager` for shown git output, pass `git commit -m` (or `-F`/`--no-edit`), pass every `gh` option on the command line, direct long output to a log, and verify the script with `python -m agentteams.sandbox_handoff check` (or `python -m agentteams.operator_script_check`) before `@security` review. Preserve all guardrails unchanged: agent-session refusal, interactive TTY for prompts, holding `WARN`/`REVIEW`/`FAIL`/`ERROR` targets for review rather than committing them blindly, and separate live operator approval per merge into `main` or `release/*`.

### `--fleet DIR`

Update every agent-infrastructure workspace under `DIR` and its subfolders, except `--fleet-exclude` matches and release-locked workspaces (see `--fleet-ignore-locks`). Requires `--update --merge`. Defaults to a dry-run preview; pass `--yes` to apply.

### `--fleet-frameworks {github,claude,goose,both,all}`

Which infrastructures to update per workspace. Default: `both`.

- `both` (default) — copilot-vscode (`.github/agents/`) + claude (`.claude/`), backward-compatible.
- `all` — adds goose and codex to `both` (copilot-vscode + claude + goose + codex). A `.codex/agents` team is discovered by its `references/build-log.json` marker; an interop projection (`origin: "interop"`) is reported as a SKIP row carrying its refresh command (`agentteams --interop-from <source> --framework codex --output . --overwrite`), never `--update`d.
- `goose` — Goose workspaces only.
- `github` / `claude` — restrict to that single infrastructure.

### `--fleet-report DIR`

Directory for the fleet report. Default: `<DIR>/.agentteams-fleet/<run-id>/`.

### `--fleet-exclude GLOB`

Skip folders under `DIR` that match `GLOB`. Repeatable. A pattern matches the folder's path relative to `DIR`
(`visualknowledge/old-*`) or the folder's own name (`agentteams*`), case-sensitively. A matched folder is
neither updated nor descended into, and the report shows it as a `SKIP` row with target `(excluded)`. `DIR`
itself is never excluded.

### `--fleet-skip-parent`

When `DIR` is itself a workspace (under the chosen `--fleet-frameworks`), do not update it; the report gives it a
`SKIP` row with target `(parent-skipped)`, which also covers a release-locked `DIR`. Otherwise the flag does nothing.
Workspaces below `DIR` are unaffected. Use it when `DIR` is a folder of repositories that also carries agent files of its
own, typically a non-git folder with no snapshot rollback, which `--fleet-exclude` cannot name.

### `--fleet-ignore-locks GLOB`

Render the workspaces of release-locked repositories matching `GLOB` anyway. Repeatable; `GLOB` matches the
folder holding the lock (the locked repository), by its path relative to `DIR` or its name, never the workspace's
own name; `'*'` renders every locked workspace. Scoping it keeps one deliberate exception from lifting every lock in the run. By
default a workspace is skipped, with a `SKIP` row whose target is
`(release-locked)`, when its repository's `toolchain.lock` pins agentteams (an `agentteams=<repo>@<commit>` or
`agentteams.tag=<tag>` line). The skip happens before the snapshot or any write. Such a repository moves only
through its own pin process; a fleet render with a different build would roll its team back. The governing lock
is the nearest `toolchain.lock` naming agentteams from the workspace up to its repository's git toplevel, even when
`DIR` is below that toplevel; a lock without an agentteams line is passed over. Only for a workspace outside git
does the search stop at `DIR`. A nested workspace inherits its repository's lock; a submodule does not inherit its
superproject's.

---

## Output Safety

Each workspace a glob lifts gets a `REVIEW` row with target `(lock-lifted)`, naming the pattern and the lock file,
so it is never auto-committed as OK. A lock that cannot be trusted counts as a lock: a `toolchain.lock` that is a
directory, a dangling or looping symlink, unreadable, not UTF-8, or has a non-comment line without `=`. A `.git`
marks a repository toplevel only as a directory or a `gitdir:` file. The constitutional gate routes any command
using this flag (or a prefix of it, down to `--fleet-i`) to the operator ("ask").

### `--allow-roster-shrink`

With `--update --yes`, accept a run whose roster cannot be known: the description has no
`selected_archetypes` and the project's `.github/agents/_build-description.json` exists but cannot be
read. Without it such a run **refuses** before anything is written; without `--yes` it only warns.
When the stub is readable and lists known archetypes, its roster fills a description that has none;
a description that sets its own roster is never refused (IM item 12: a description with no roster re-runs keyword selection and can drop agents).

---

### `--allow-foreign-output`

Permit a relative `--output` that resolves onto a non-empty, git-tracked directory showing no
sign of being an agentteams-generated tree. Without this the run **refuses**: a relative path
resolves against the current working directory, which is how a scratch render once overwrote
a real agent tree.

---

## Template Trust

### `--pin-templates`

Record the installed template digests this project trusts, in
`.agentteams/template-pins.json`, and commit that file. This is the **only** thing that
writes the pin. Every later run compares against it and reports a mismatch, but never updates
it — a pin that follows what it checks records nothing.

---

## Front-Matter Reconciliation

### `--reconcile-front-matter`

Report where a deployed team's YAML front matter diverges from its templates, and change
nothing. Front matter cannot be fenced, so an edited file keeps its own values and a
template's capability change stops there silently. This makes that visible without a full
update run.

A capability key the template declares but the deployed file lacks is reported as
`deployed: (absent)`, for example the `mcpServers` block that `write_policy` gives each
agent named in `mcp_grants`. A missing non-capability key is not reported.

### `--reconcile-apply`

With `--reconcile-front-matter`, take the template's value for each diverging key.
**Never implied by the report.** `allowed-tools` is a capability grant, and widening one is a
privileged change (Constitutional C-3), so it requires saying so explicitly.

A narrowing (a capability list the template shrinks, a `disallowedTools` list it grows) and a
non-capability key apply on the flag alone. A **widening** needs a `reconcile-apply-widen`
clearance first: more items in a capability list, a capability key absent on disk, any `model`
change, and any value either side cannot parse (an `mcpServers` or `hooks` block, a list in a
different vocabulary). In a governed workspace (`enforce_decision_signing`) the clearance is a
PASS row signed with the operator's Ed25519 key, never a waiver, with `scope=reconcile-apply-widen`
and `effect_grants` naming exactly this run's widenings as `frontmatter:<file>#<key>@sha256:<hex>`
(separated by `;`); it counts against the exception cap. The digest is of the value that will be
written (a list's sorted items, otherwise its text), so a clearance covers the value the operator
reviewed and refuses a different one rendered for the key later. The refusal prints each token
in full. In an ungoverned workspace an ordinary
`reconcile-apply-widen` PASS row from an approved author clears it (a waiver still does not, and
a row that lists `effect_grants` must list exactly this run's). An unretracted HALT recorded as
`reconcile-apply-widen` or `reconcile-apply` blocks it, a clearance older than the retraction of
either is void, and a clearance is spent once.
Without one, the narrowings still apply, each widening is printed as `REFUSED <file>: <key>` with
the row to record, and the run exits 1. A refused list key still loses what the template removes:
an allow list is set to the items both sides share (the read-only switch drops `Write`/`Edit` at
once, and only the added `Read` waits), and a `disallowedTools` list gains the template's new
denials and keeps the ones it drops. When an allow list would be left empty, the whole key is
refused and left as it is, because an empty tools list can mean every tool (Grok, Goose). With
`--dry-run` the clearance is checked without being spent.
A key absent on disk is added at the end of the front matter (printed `ADDED (absent)`), and a
block value (such as `mcpServers`) is replaced whole; each capability change is printed as
`[CAPABILITY GRANT CHANGED]`. Some keys are never *added*: `hooks`, `memory`, `agents`, and a
`permissionMode` other than `default`/`plan` (which is also never set by a change); add them by
hand if intended. Column-0 comments are ignored when values are read. An entry with an
inline value and continuation lines (a trailing comment, a wrapped list) is reported but never
applied, and a value is replaced only where its key starts a line inside the front matter.

---

## Canonical Absorb (Bidirectional Sync)

### `--absorb-from DIR`

Source directory to absorb native framework edits from. The framework is
auto-detected by directory shape when `--absorb-source-framework` is omitted.
Requires a canonical directory (auto-detected as
`<parent>/<parent>/.agentteams/canonical/` or specified via
`--absorb-canonical-dir`).

### `--absorb-source-framework NAME`

Explicit source framework for `--absorb-from` (auto-detected when omitted).
Accepts any registered framework: `copilot-vscode`, `copilot-cli`, `claude`,
`goose`, `agents-md`, `codex`.

### `--absorb-canonical-dir DIR`

Explicit canonical directory path. Defaults to
`<source_dir>/../../.agentteams/canonical/` when omitted.

### `--absorb-apply`

Apply native-moved (non-capability) changes to canonical. Without this
flag, the absorb is report-only — nothing is written. Capability-bearing
fields (tools, model, user-invocable, permissionMode, agents) are **never**
auto-applied; they always appear in the report as proposals for human
review (§6.1 capability carve-out).

---

## Other Options

### `--fleet-allow-no-verify`

No effect; kept so existing invocations keep working. Fleet snapshots are written to
`refs/agentteams/fleet-snapshots/` without `git commit`, so no commit hook runs and nothing lands on
the checked-out branch.

### `--fleet-migrate-snapshots`

With `--fleet DIR`: one-time, fail-closed migration moving residual legacy
`chore(fleet): pre-update snapshot` commits off checked-out working branches under
`refs/agentteams/fleet-snapshots/` (`_fleet_snapshot.migrate_legacy_snapshot_commits`), rebasing any
later local commits onto `@{u}`. Refuses (leaving the branch, index, and working tree untouched) on
rebase conflict, dirty working tree/index, detached HEAD, merge commits in range, or missing upstream.
Default is a dry-run preview; pass `--yes` to apply, or `--json` for structured output. Note that
ordinary `--fleet` runs also surface a `REVIEW` row whenever a branch still carries legacy snapshot
commits.

### `--recipe-check`

Validate generated Goose recipe YAML files in the `--output` directory (or `.goose/recipes/` by default). Checks: version string, no `model:` key, non-empty instructions, `sub_recipe` path resolution. Writes `recipe-check.report.md` and exits `1` on FAIL. Requires `--framework goose`.

### `--version`

Print the version and exit. It also names the source that is running: the kind (`checkout`, `vcs-pin`,
`local-snapshot`, `package` or `unknown`), with the commit, branch and dirty flag when known, and
`, not on a remote` for a checkout whose commit no local remote-tracking ref contains.

---

## Goose Source / Model Switch **(beta)**

Standalone helpers that edit Goose's own `config.yaml`. They do not generate or update a
team; they change which provider and model the Goose CLI will use.

### `--goose-source NAME`

Switch Goose's provider in `config.yaml` (e.g. `ollama`, `openrouter`). Applies that source's
default model unless `--goose-model` is also given.

### `--goose-model ID`

Set Goose's model in `config.yaml`. With `--goose-source`, that source's model; alone, the
current provider's model.

### `--goose-show`

Show the resolved `config.yaml` path, the current provider and model, any masking environment
override, and the known sources.

### `--goose-config PATH`

Override the `config.yaml` path. Otherwise resolved via `goose info` / XDG.

---

## Portable Team Package

Package a native-framework source team as one portable `.zip`: a durable canonical directory
(`.agentteams/canonical/` — `team.cai.json` plus one `agents/<slug>.md` file per agent, plus
`skills/<slug>/SKILL.md` when the source has first-class skills) plus its generic bridge
(framework-agnostic inventory, quickstart, entrypoint, and domain-boundary prose), both derived
from the same source read. A repo with zero `agentteams` integration can unpack the zip and read
the canonical tree and generic bridge directly; a repo with a native adapter can later get
full-fidelity native rendering via `--interop-source-framework canonical`. Standalone mode,
mutually exclusive with every other standalone op (`--convert-from`/`--interop-from`/
`--bridge-from`/`--self`/`--fleet`/the Goose switch flags/`--recipe-check`/`--stale-check`/and
the other integrity-and-retention standalone ops) — see [`package_team`](api-reference/team-package.md)
for the full list.

### `--package-team SOURCE_DIR`

Source team directory to package. Must be a native framework source (`.github/agents`,
`.claude/agents`, etc.), not a canonical directory — a canonical source has no native framework
left to render the bundled generic bridge from; use `--bridge-from <canonical dir>
--bridge-source-framework canonical --framework generic` directly for that case instead.

### `--package-source-framework NAME`

Optional source framework override for `--package-team` (auto-detected when omitted). Requires
`--package-team`.

With `--package-team`, `--output` names the destination `.zip` **file** path (default:
`./team-package.zip`), not a directory as it does for every other mode. `--overwrite` allows
replacing an existing zip; without it, a second run against the same path fails rather than
silently clobbering the first.

---

## Multi-Framework Pinned Sync

Keep every agentic interface in sync through the canonical hub under one model: only the bootstrap
pin's changes reach the hub and project to the others. Another framework's difference is logged to
`.agentteams/sync-conflicts.log.csv` for review and never absorbed, and a conflict is decided in favor
of the pin. Change detection is
commit-to-commit. See [`multi_sync`](api-reference/multi-sync.md) and
[`sync_pin`](api-reference/sync-pin.md).

The sync commands take the project root from `--project <dir>` (default: the current directory), and refuse `--output` with exit 2. A silently ignored `--output` once projected onto the wrong repository.

### `--sync-init`

Bootstrap pinned multi-framework sync: seed the canonical hub from the `--pin` framework, project
it to every framework in the sync set, and record per-framework baselines. Writes
`.agentteams/pin.json`. Requires `--pin`.

### `--pin FRAMEWORK`

The bootstrap-pin framework for `--sync-init`. It seeds canonical and wins every conflict
thereafter (each conflict is logged for review). Peer *capability* changes are never silently
fanned out — they are withheld and logged, so capability grants only originate from the pin.

### `--frameworks FW1,FW2,...`

Comma-separated sync set for `--sync-init` (default: every registered framework). Required
whenever the default set would collide: `copilot-vscode` and `copilot-cli` render to the same
physical `.github/agents` directory and can genuinely disagree (handoffs kept vs. stripped), so
`--sync-init` refuses that combination outright rather than risk one silently overwriting the
other. List only one of the two. `--sync` reuses whatever set was recorded by `--sync-init`; it
has no separate `--frameworks` flag of its own.

### `--sync`

Run one on-demand sync pass: detect the frameworks changed since the last synced commit,
reconcile the pin into canonical (peers' differences are logged for review, never absorbed), project
canonical to every framework, log conflicts and proposals, and advance the sync anchor. A no-op when
nothing changed. Refuses before writing when the pin's instruction file is missing or unparseable, or
older than another framework's copy; the error names the remedy (`--update --merge` can't repair a missing
or unparseable file, so restore it from git or a backup, or repair its fence markers).

### `--sync-since COMMIT`

Override the change-detection anchor (default: the pin's recorded `last_synced_commit`).

### `--sync-refresh-instructions`

Refresh the canonical hub's instruction-file fences from the pin's deployed instruction file,
without syncing. `--sync` runs the same refresh before every projection, from the pin only; this command
also takes a newer fence from another framework, which clears the refusal described under `--sync`. Only the
fence's version number says it is newer, so review each fence it reports taking.
Only fenced regions move, and a fence version is never lowered (in the hub or, during `--sync`,
in any deployed instruction file). Honors `--dry-run`. A fence another framework in the sync set
deploys at a higher version is taken from that framework; a fence still below the newest template's
version in every copy is reported (regenerate the pin with `--update`, then refresh again). It runs on
its own: combining it with `--sync`, `--sync-init` or `--sync-since` is refused.

---

## Agent-Doc Sync (Learned Blocks)

Agents record what they learn in an explicit block of their own agent file —
`<!-- AGENTTEAMS-LEARNED:BEGIN -->` … `<!-- AGENTTEAMS-LEARNED:END -->` (markdown body, or the end
of a goose recipe's `instructions: |`, or inside a Codex agent's literal `developer_instructions` string,
before its `codex_translation` fence). `--sync-agent-docs` moves **only that block** between the copies of one
agent in `.github/agents`, `.claude/agents`, `.goose/recipes` and `.codex/agents`. On Codex, a block containing
`'''` is refused, since it would close the string, and every write must leave the TOML parseable with every
other key unchanged. An agent rendered with the escaped `"""` fallback string is refused. It runs outside
every agent session (an agent in a Claude Code sandbox cannot write `.claude/agents`); the
operator can install a systemd user unit for it with `scripts/install-agent-doc-sync.sh`
(dry-run by default). See [`agent_doc_sync`](api-reference/agent-doc-sync.md).

Direction comes from a baseline kept in `$XDG_STATE_HOME/agentteams/<project hash>/` (default
`~/.local/state`), never in the project: the copy that changed is the source; copies changed
differently are a conflict and nothing is written. Front matter, template fences and recipe keys
are never touched; a block with a security-scan finding or a fence token is quarantined. Files are
never created, symlinks are refused, and the mode reads no brief, pin or config. Exit codes: `0`
in sync or changes applied/staged, `1` a conflict, quarantine, refusal or concurrent-edit skip,
`2` fatal.

What this does and does not change:

- **Claude-only projects.** Self-update still means the Edit tool, with one Claude Code approval
  prompt per edit of `.claude/agents/*.md`. Claude Code requires that approval itself, and
  `acceptEdits` does not remove it.
- **Notes from goose or Copilot agents** reach `.claude/agents` only through the operator's
  `--apply --include-claude` review. They are never written unattended.
- **Nothing is relaxed.** No sandbox `denyWrite` entry is dropped. agentteams never uses
  `sandbox.excludedCommands`; see the SECURITY.md advisory.

### `--knowledge-refresh`

Check the agent files of `--project <dir>` (default: the current directory) for knowledge that has
gone stale, and print where. It reads the agent files on disk and git only; no brief is needed, and
`--description`, `--self`, `--update`, `--fleet`, `--sync-agent-docs` and `--serve-mcp` are refused with it.

Each finding is a fixed code at an agent file and line. Because the output is read by agents, no
text from an agent file is printed, and a cited path is printed in one case only: the path git
itself reports as deleted or renamed (`CITES_CHANGED_PATH`).

| Code | Meaning |
|---|---|
| `CITES_CHANGED_PATH` | The file cites a path that this commit, push or merge deletes or renames (from git's own diff). |
| `BROKEN_REF` | A cited path, backticked or a Markdown link, does not exist. Judged only when the path's first segment exists in the project; `.agentteams-stale-ignore` silences a path or a file. |
| `UNKNOWN_AGENT` | The body names an agentteams agent this team does not have. |
| `DATED_PROSE` | Dated lines in the learned block or project-written text (a count per file). |
| `COPIES_DIVERGE` | One agent's learned block or Project-Specific Notes differ between framework copies. |
| `RENDER_BEHIND` | A framework's render is behind the current templates. |
| `AGED_OPEN_ROWS` | Governance-log rows open for more than 30 days (a count per log). |

Findings in the learned block or under Project-Specific Notes are listed first: they are the ones an
agent can fix by revising its own notes. Findings in template text are given as one count per code,
since they clear on the next `--update --merge` or are a template defect.

**When it runs by itself.** `--install-git-hooks` (and every `--update`, unless `--no-git-hooks`)
installs it in four git hooks:

| Moment | Hook | What is checked |
|---|---|---|
| commit | `pre-commit` | `CITES_CHANGED_PATH` over the staged deletions and renames |
| push | `pre-push` | `CITES_CHANGED_PATH` over the commits being pushed |
| merge, pull | `post-merge` | `CITES_CHANGED_PATH` over the merged range; the topology graph is regenerated |
| `pull --rebase` | `post-rewrite` | as merge |

A squash merge moves no commit, so it is seen at the commit that follows. A merge made on the
hosting service is seen at the next local pull. The hooks stage nothing and are advisory. With
`git config agentteams.knowledgeStrict true`, a commit or push is refused (exit 3) when a
git-tracked agent file cites a path it removes; bypass once with `--no-verify`.

**At the close of a work session.** What is available depends on the framework:

| Framework | What it gets | Reaches the agent while it works? |
|---|---|---|
| Claude | `.claude/hooks/knowledge-refresh-stop.py` and `.claude/settings.knowledge.example.json` (a `Stop` hook) | yes |
| Copilot (CLI and VS Code) | `references/knowledge-hooks/` beside the agents: the launcher and `copilot-hooks.example.json` (`sessionStart`, `sessionEnd`) | unverified |
| Codex | `references/knowledge-hooks/`: the launcher and `codex-hooks.example.json` (a `Stop` hook) | unverified |
| Goose, Grok, any MCP client | the `knowledge_report` tool of [`--serve-mcp knowledge`](#-serve-mcp), where the team's MCP catalogue is wired (Codex and Grok need it listed in `mcp_catalog`; `write_policy: orchestrator-only` emits none) | yes, when the agent calls it |
| any | [`--knowledge-session`](#-knowledge-session), and `@agent-updater`'s Knowledge Refresh procedure at closeout | the wrapper's closing report goes to the operator |

Every hook is inert until the operator switches it on: merge the Claude example into
`.claude/settings.json`; copy the Copilot example to `.github/hooks/agentteams-knowledge.json`; add the
Codex example's entry to `CODEX_HOME/hooks.json` (never to the project's `.codex/hooks.json`, which the
role gate owns). The Copilot and Codex examples follow the vendors' published hook formats and were not run
against a live CLI; each example says what is unverified. Goose and Grok have no session-close event.

A `Stop` hook regenerates the topology graph (for a project that has a `.github/agents` team) and, when an
agent's learned block or Project-Specific Notes cite a missing path, asks the agent once to revise them. It
asks again only when the set of such places changes; what it last asked about is remembered outside the
repository, under `$XDG_STATE_HOME/agentteams/knowledge/` (default `~/.local/state`;
`AGENTTEAMS_KNOWLEDGE_STATE_DIR` overrides the directory). A `sessionEnd` hook regenerates the graph and
prints the report; a `sessionStart` hook prints the report. `AGENTTEAMS_KNOWLEDGE_HOOK=off` disables all of
them.

The launcher runs outside the sandbox, so it is strict about what it runs. It finds the project from its own
location, refuses to run through a symlink or from a working directory outside the project, runs the package
in isolated mode, and refuses an interpreter inside the project or an `agentteams` installed from inside the
project. The command in each example carries the launcher's SHA-256 and runs it only on a match. The example
and the launcher sit where agents can write, so check that digest against
[`--knowledge-hook-digest`](#-knowledge-hook-digest) before switching a hook on.

Exit code: 0; 3 for a strict-mode refusal; 1 when `--project` is not a directory. With `--json`, the
report is printed as JSON (at most 500 findings, with the total). Printed to a terminal the list is
long; printed anywhere else it is capped at 50 lines.

### `--knowledge-session`

`--knowledge-session "COMMAND"` runs an agent CLI with a knowledge check on each side. It is the
session-close substitute for a framework with no hook: start the agent through it.

1. Print the `--knowledge-refresh` report for `--project` (default: the current directory).
2. Run `COMMAND` attached to the terminal. It is split the way a shell would split it, but no shell runs it.
3. Run the session-end check with the topology-graph update, and print that report.

The exit code is `COMMAND`'s (127 when it cannot be started, 128 plus the signal number when a signal
kills it, 1 when `--project` is not a directory). The closing report reaches the operator, not
the agent, because the session is over; use the `knowledge_report` tool or a hook to reach the agent.

It is refused (exit 2) inside an agent session or when standard input is not a terminal, so an agent cannot
use it to launch a command. A headless run calls `--knowledge-refresh --knowledge-event session-end` instead.

### `--knowledge-hook-digest`

Print the SHA-256 of the knowledge-refresh hook launcher as shipped in this installation, and exit. Run it
in your own terminal and compare it with the digest inside a hook example's command before you switch the
hook on, and again whenever that command reports that the script does not match. The digest in an example
was computed from a file in the project, which agents can write; this one comes from the installed package.

### `--knowledge-event`

With `--knowledge-refresh`: the moment to check for, one of `commit`, `push`, `merge`,
`session-end` and `manual` (default). `commit`, `push` and `merge` report only
`CITES_CHANGED_PATH`; `session-end` and `manual` run every check, reading uncommitted deletions
and renames as the changed paths. `push` needs the ref list git gives its hook, so from the command
line it reports nothing.

### `--knowledge-apply`

With `--knowledge-refresh`: also regenerate the team topology graph
(`references/pipeline-graph.md` in the agents directory) from the agent files on disk. It is written
only when it differs and is never staged. Agent prose is never edited by this command.

### `--sync-agent-docs`

Run one learned-block sync over `--project <dir>` (required; `--output`, `--description`,
`--self`, `--update` and `--fleet` are refused). Report-only unless `--apply`: in that default
check mode nothing is written, not even the baseline. A no-op run writes nothing.

### `--apply`

With `--sync-agent-docs`: write `.github/agents`, `.goose/recipes` and `.codex/agents` targets and the
baseline.
`.claude/agents` targets are only **staged** (listed, and recorded in `pending-claude.json` in the
state dir), so an unattended run never writes Claude agent files.

With `--branch-cleanup` or `--branch-post-merge`: execute instead of the default dry run (see
[Branch Lifecycle](#branch-lifecycle)).

### `--include-claude`

With `--sync-agent-docs --apply`: also write `.claude/agents` targets. Each diff is printed and
needs a y/N answer; "no" leaves the target staged. The flag is refused (exit 2) unless stdin and
stdout are a terminal and `CLAUDECODE` is unset, so it cannot run from an agent shell or a unit.
Run it in your own terminal. This is the operator review step; the installed unit never passes it.
`--include` is accepted as a short form (a hidden alias, so it does not clash with `--include-prev-digest`).

### `--restore-removed`

With `--sync-agent-docs --apply`: re-insert the agreed learned block into copies an agent removed
it from. Those copies are otherwise excluded from sync, and every run (including the default check)
prints a WARNING and exits 1. A block that a regeneration removed (the file matches its build-log
hash) is re-synced without this flag. Regeneration (`--update`, `--merge`, `--overwrite`) now
carries the block itself.

---

## Branch Lifecycle

What happens to a branch after its work lands. Three standalone modes act on `--project`
(default: the current directory) and read no brief. The procedure they implement is the emitted
`references/branch-lifecycle.reference.md` that `@git-operations` and `@cleanup` follow. See
[`branch_inventory`](api-reference/branch-inventory.md) and
[`branch_cleanup`](api-reference/branch-cleanup.md).

**How a branch is judged.**
- **Ancestry:** a branch is merged when its tip is an ancestor of the default branch and it owns
  at least one commit off the default branch's first-parent history. An ancestor that owns none
  (an empty fresh branch, or a fast-forward merge) counts only once it has been idle more than
  `--stale-days`.
- **Merged-by-PR:** a squash- or rebase-merged branch counts as merged when the GitHub API
  verifies the PR. The PR must be from the push remote's own repository and merged into the
  default branch, with `head.sha` equal to the tip.
- **Patch-equivalent:** `git cherry` shows no unique patches, but the branch is neither an
  ancestor nor PR-verified. These are referred to the operator and never deleted.

**Holds** keep a branch whatever its state: an author outside the operator list, a GitHub link
to the branch in a tracked file, an open PR that uses it as head or base, a worktree, or a
workflow pin. Any API failure counts as *unknown*. If open PRs cannot be checked, no remote
deletion is planned.

**Exit codes:** `0` done, or a dry run; `1` refused or failed; `3` no authorization (an operator or
`@security` step is needed).

### `--branch-inventory`

Read-only. It runs `git fetch --prune` on the push remote, then classifies every local branch and
every push-remote branch. It prints one row per ref, with the state, action and holds, followed by
the deletion plan's sha256 and the summary line used in `@git-operations`' Output Contract
(`Branch inventory: clean | N merged-undeleted | …`). It never writes a ref.

### `--branch-report DIR`

With `--branch-inventory`: write `branch-inventory.csv`, `branch-inventory.json` and
`branch-deletion-plan.json` into `DIR`. The plan lists each deletion's exact leased command and
its restore command.

### `--branch-cleanup PLAN.json`

Execute a deletion plan. The default is a dry run, which consumes nothing. With `--apply` it
requires a `@security` **PASS** recorded for the action `branch-cleanup:<plan
sha256>` (the full digest). That clearance covers exactly that plan, and the gate consumes it.

Before acting, it re-inventories and skips any ref whose tip or verdict drifted. Each deletion then
works as follows:
- **Re-check:** the ref is re-checked just before deletion (ancestry, or the PR plus
  `refs/pull/<n>/head`).
- **Local refs** go first:
  - ancestry-merged: `git branch -d`;
  - PR-merged: compare-and-delete `git update-ref -d <ref> <sha>`;
  - never `-D`.
- **Remote refs** are deleted one at a time with `--force-with-lease` to the audited SHA.
- **Release branches** are tagged `archive/<branch>` first. Tags are never moved.
- **The first failure stops the run.**
- **Ledger:** every deletion is recorded in the hash-chained `references/branch-deletions.log.csv`,
  with an `attempt` row written before the command runs. A `@security` HALT on `branch-delete`
  blocks the mode.

### `--branch-post-merge BRANCH`

Delete the branch a session just merged with `--no-ff`. Its local and remote tips must both be the
**second parent** of the push remote's default-branch tip. It is a dry run unless `--apply`.
`--apply` requires an operator **Ed25519-signed, time-bounded `branch-delete` capability grant**
(`--sign-grant` with `"permitted_ops": "branch-delete"`). One run counts as one use. An HMAC grant
is refused. With no usable grant it exits `3`; use `--branch-cleanup` under a clearance instead.

### `--push-remote NAME`, `--default-branch NAME`, `--stale-days N`

- `--push-remote`: the only remote acted on (default `origin`).
- `--default-branch`: the default branch (default: the push remote's `HEAD`).
- `--stale-days`: the inactivity threshold that separates *active* from *stale-unmerged*
  (default 14).

### `--integration-branch NAME`

The integration branch of an integration-model project (brief `git_workflow.branch_model: "integration"`). It is
never proposed for deletion, and a branch merged only into it is kept as *integrated* until a release. Default:
the brief's `git_workflow.integration_branch` (found as `.agentteams/brief.json`, `brief.json`, then
`.github/agents/_build-description.json`), else none.

### `--operator-email EMAIL`

Repeatable. Author emails treated as the operator. `git config user.email` is always included, and
any other author of a branch's own commits places an Owner hold.

### `--no-api`

Do not query GitHub. Merged-by-PR is not evaluated, and no remote deletion is planned.

### `--team-dir DIR`, `--team-id ID`

- `--team-dir`: the team agents directory holding the security decisions log, the approver roster
  and the verify-key store. The default is the first of `.claude/agents`, `.github/agents` and
  `.codex/agents` that exists. Any other path is refused (exit 1), because it would let a caller
  supply its own trust anchors.
- `--team-id`: the grant holder id for `--branch-post-merge`. The default is the slug of the build
  log's `project_name`.

---

## WASM Runtime Provisioning

Explicit operator commands (D4) that fetch and check the pinned WASM runtime and guest interpreters. They are
standalone: each is refused alongside `--description`, `--self`, `--update` or `--output`, so a render never
downloads anything. Exit codes: `0` ok, `1` verification failure or refusal, `2` usage, `3` network. Module:
[`wasm_runtime`](api-reference/wasm-runtime.md).

### `--wasm-install [COMPONENTS]`

Download the pinned components into `<project>/.agentteams/wasm/` (`--project`, default the current directory).
`COMPONENTS` is a comma list of `wasmtime`, `python`, `javascript`, or `all`; the default is `wasmtime`. It prints
the plan (version, URL, size, sha256, license, target) and asks `y/N` unless `--yes`; a non-tty without `--yes`
refuses. `--dry-run` prints the plan only, with no network access and no writes. The archive is checked against
its pinned size and sha256 before extraction, extraction refuses unsafe members, and the extracted files are
verified before an atomic move into place. A component whose pin still reads `TODO-PIN` is refused before any
network access. A previous install that fails re-verification is moved to `.quarantine/`, never deleted.

### `--wasm-status [COMPONENTS]`

Read-only and network-free. Re-hashes each installed component against the packaged pins and prints `ok <version>`,
`absent`, `MISMATCH: …` or `pin incomplete`. Exits `0` only when every requested component (default `all`) is ok.

### `--wasm-pin-update COMPONENT VERSION`

Operator tool; needs network access to `api.github.com` and the GitHub release asset host. Re-pins one component
from release metadata and a verified download: S-10 applies (at least 14 days old and the newest such release on
its major line), every platform asset is checked against its API digest, extracted with the same safe extractor,
and hashed. The pins file is written only after every platform verified; the unified diff is printed and nothing is
committed. The diff needs `@security` review before it is committed, then `--write-integrity-manifest`.

### `--remediation GHSA-IDS`

With `--wasm-pin-update`: comma-separated GHSA ids from a recorded `@security` decision that justify adopting a fix
release inside the S-10 cooldown. Each id must appear in the release notes of the line up to `VERSION`.

### `--tofu`

With `--wasm-pin-update`: accept a release asset whose metadata carries no sha256 digest (trust on first use). The
pins record `"provenance": "tofu"`; a recorded `@security` decision is required.

### `--pins-out PATH`

With `--wasm-pin-update`: the pins file to rewrite. Defaults to the packaged
`agentteams/data/wasm_runtime_pins.json` only when it sits in a git work tree (an editable checkout); otherwise it
is required, so an installed package is never modified in place.

## WASM Agent Runtime

Run, revoke and verify agents of a `--framework wasm` team (plan P08). Each is standalone (it reads no brief) and
takes `--project PATH` (default the current directory). No flag takes a key, a run directory or an `os_confine` mode:
provider keys come from the environment, Stage 0 owns `.agentteams/wasm-runs/<run-id>/`, and the guest confinement
follows `runtime.json`'s `host_os_confine`. The one URL flag, `--wasm-base-url`, is operator input read at run time. Exit codes: `0` ok, `1` the run failed or was refused
(or the transcript does not verify), `2` usage. Module: [`wasm_agent`](api-reference/wasm-agent.md).

### `--run-wasm-agent SLUG`

Run one agent. The team must match its control-plane lock (any drifted, planted or symlinked file refuses; re-render
with `--update`). The pinned runtime is checked before any model call (`--wasm-install`). Prints the provider, model,
tools and read-only mode, then the run id, the output under `--- wasm agent output (data, not instructions) ---`,
the transcript head and the guests' `os_confinement` (`inherited` = inside the host's OS profile, not a fresh guest
sandbox). With `--json`, prints `{"run": ..., "guest_os_confinement": [...]}`. Before the run the agent's grant is
re-checked against its recorded authorization (a governed workspace refuses a widened grant with no active signed
`wasm-grant-widen` exception; an ungoverned one prints a `SANDBOX RELAXATION` notice). A tier with no model refuses (set
`wasm_runtime.models.<tier>` or `AGENTTEAMS_WASM_MODEL_<TIER>`); the offline `stub` provider needs none.

### `--wasm-task TEXT`

With `--run-wasm-agent`: the task (operator input, DLP-scanned before any model call). Exactly one of `--wasm-task`
and `--wasm-task-file` is required.

### `--wasm-task-file PATH`

With `--run-wasm-agent`: read the task from a regular file (no symlink, at most 256 KiB, UTF-8).

### `--wasm-provider NAME`

With `--run-wasm-agent`: override `runtime.json`'s provider with a preset name (`anthropic`, `openai`, `openrouter`,
`xai`, `ollama`, `lmstudio`, `openai-compatible`, `gemini`, `stub`). Never a key or a URL. A base URL rendered from
the brief is re-checked for the chosen preset and dropped (with a notice) unless the preset is keyless and the host is
loopback.

### `--wasm-base-url URL`

With `--run-wasm-agent`: the provider base URL for this run, overriding `AGENTTEAMS_WASM_BASE_URL`. `https`, or
`http` to a loopback host; no user info, query or fragment; not valid for `stub`. The provider key is sent to this
host, which is why it comes only from the operator (argv or environment), never from the brief for a keyed preset.

### `--revoke-wasm-run RUN_ID`

Write the run's `REVOKED` sentinel; a live run stops at its next checkpoint. Exit 1 when already revoked, 2 for an
unknown run.

### `--revoke-reason TEXT`

With `--revoke-wasm-run`: the reason recorded in the sentinel (at most 200 characters).

### `--verify-wasm-run RUN_ID`

Re-walk the run's hash-chained transcript (read-only) and print the record count, completeness, status and head.

### `--tree`

With `--verify-wasm-run`: treat the run as the root of a delegation tree and verify every sub-agent run below it:
each transcript chain, each parent `delegate-start` / child `run-start` / parent `delegate-end` binding, and the
child budgets. A run dir naming a run of the tree as its parent without being referenced (an orphan or a forged
link) fails it. Exit 0 when the whole tree verifies, 1 otherwise.

## Plan Ordering Helpers

Two module CLIs read a plan's `.steps.csv`. Both are **compute-only** and never write the CSV.
Their exit codes are their own; the table under **Exit Codes** is for the `agentteams` CLI.

```
python -m agentteams.parallel_plan PLAN.steps.csv [MORE ...] [--json] [--priority]
python -m agentteams.plan_priority PLAN.steps.csv [MORE ...] [--json] [--require]
```

- **`parallel_plan`** computes Workflow 0A's fail-safe waves from `depends_on` and the read/write
  footprints.
  - `--priority` lists each wave's members in net-benefit rank order, and breaks write-write
    conflicts in favour of the higher-ranked step. It exits 2 when the plan fails `plan_priority`'s
    validation (bad ratings, a duplicate id or a cycle). Without the flag a cycle exits 1.
- **`plan_priority`** orders rated items by expected net benefit, `p·S·B − cost_points(C)`. It
  applies the bands, the S=5 safety floor, operator pins and priority inheritance, and it never
  reorders across a dependency edge (`references/net-benefit-prioritization.reference.md`).
  - `--require` makes unrated rows, missing or empty rationales and stale computed columns errors. Use it as a
    pre-dispatch or CI gate.
  - Exit status: 0 when the order is usable, 1 when a file is missing or has no `step`/`id` column,
    2 on a validation error or a cycle.
  - API: [`plan_priority`](api-reference/plan-priority.md).

## Reference Branch Helper

A read-only module CLI for audits that judge coverage. It names the repository's default-branch ref, says how
stale that view may be, and reads a file from it without touching the working tree.

```
python -m agentteams.ref_branch [REPO] [--json] [--max-fetch-age HOURS]
python -m agentteams.ref_branch [REPO] --show PATH
```

- Print the line it gives beside any verdict read from the default branch.
- It never fetches. `--max-fetch-age HOURS` exits 1 when the last fetch is older than that.
- Exit status: 0 normally, 1 stale or path absent, 2 when no default ref can be resolved.
- API: [`ref_branch`](api-reference/ref-branch.md).

## Script Census Helper

A read-only module CLI for the first steps of a script review: which scripts exist, which are copies,
which family each belongs to, and which fragments recur.

```
python -m agentteams.script_census inventory [ROOT ...] [OPTIONS] > inventory.csv
python -m agentteams.script_census mark-copies [OPTIONS] < inventory.csv
python -m agentteams.script_census classify [OPTIONS] < inventory.csv
python -m agentteams.script_census fragments [OPTIONS] < inventory.csv
python -m agentteams.script_census check [OPTIONS] < inventory.csv
```

- `inventory` writes one CSV row per script to stdout: `path, size, lines, sha256, ext, root`. What it leaves
  out is counted on stderr by reason.
- `mark-copies` reads that CSV on stdin and adds `copy_kind`: `authored`, `snapshot`, `tracked-duplicate` or
  `missing`.
- A symbolic link below a root is never followed or read, a root that is a link is refused, and git is never
  run inside a scanned folder.
- `classify` adds `family` and `fragments` writes `path<TAB>fragment`, both by rules in the repository's
  `references/script-census.json`. No rule ships with the tool, and a pattern that runs too long is stopped.
- `check` prints the families and fragments found in at least three distinct scripts. Declared and baselined
  ones are left out, and it exits 1 when one is new. `--write-baseline` records the current set.
- Exit status: 0 when the table was written, 1 when `check` finds a new recurrence, 2 for a request that cannot
  be carried out.
- Options and API: [`script_census`](api-reference/script-census.md),
  [`script_census_rules`](api-reference/script-census-rules.md) and
  [`script_census_check`](api-reference/script-census-check.md).

## Plan Step Helper

A module CLI that checks a plan's `.steps.csv`, or updates one step of it.

```
python -m agentteams.plan_steps --check PLAN.steps.csv [MORE ...]
python -m agentteams.plan_steps --set PLAN.steps.csv STEP [--status S] [--note TEXT | --append-note TEXT]
```

- `--check` validates against the plan rule's contract ("Every request must generate a plan"). It exits 1 on an error; warnings do not change the exit code.
- `--set` marks one step. The status must be `pending`, `in_progress`, `done` or `blocked`. Only that row is
  rewritten; every other byte of the file is kept. It exits 1, and writes nothing, when the status is outside
  that set, the step id names no row or more than one, the step's row has more cells than the header, or the
  table lacks the column being set.
- Use `--set` instead of writing a script to edit the CSV.
- API: [`plan_steps`](api-reference/plan_steps.md).

## Plan Header Helper

A module CLI that writes, changes or checks the short header at the top of a plan or report.

```
python -m agentteams.plan_header --new PATH --topic WORDS [OPTIONS]
python -m agentteams.plan_header --set PATH [--state STATE] [--outcome TEXT] [OPTIONS]
python -m agentteams.plan_header --check PATH [MORE ...]
```

- `--new` works out `type`, `date` and `week` and writes an `open` header above whatever the file holds.
- `--set` closes a document: `--state closed`, `superseded` or `abandoned`, each with an `--outcome` sentence.
  The state is set by hand; it is never read off the step table.
- `--check` exits 1 when a header is missing or wrong, or a required section is missing: `## Design`,
  `## Steps` and `## Acceptance` for a plan; `## Summary`, `## Findings` and `## Recommendation` for a report.
  `--new` writes those headings into a new file.
- With the header in place, `grep -l '^state: open'` lists the open plans.
- Fields, rules and API: [`plan_header`](api-reference/plan-header.md).

## Documentation Overlap Helper

A module CLI that finds passages repeated across Markdown files. It is read-only unless `--yes` or
`--write-baseline` is given, and its exit codes are its own.

```
python -m agentteams.doc_overlap PATH [PATH ...] [--json] [--declared FILE] [--check --baseline FILE]
python -m agentteams.doc_overlap --extract NAME PAGE [PAGE ...] [--yes]
```

- A scan reports exact repeats, near repeats to review, and overlap declared as intended.
- `--check --baseline FILE` exits 1 when a repeated passage is not in the baseline.
- `--extract` moves the longest run of lines shared by the named docs-site pages into one snippet
  file and includes it in each page. It is a dry run until `--yes`, and it refuses unless every page
  expands to its original text.
- Exit status: 0 clean, 1 new repetition under `--check`, 2 a refused or invalid request.
- API and the rules for a refusal: [`doc_overlap`](api-reference/doc-overlap.md).

## Operator Script Helpers

Two module CLIs generate and statically validate operator-run shell scripts. Both have their own exit codes;
the table under **Exit Codes** is for the `agentteams` CLI.

```
python -m agentteams.sandbox_handoff detect [--json]
python -m agentteams.sandbox_handoff write SPEC.json [--root DIR] [--week YYYY-Www] [--overwrite] [--json]
python -m agentteams.sandbox_handoff status SCRIPT_OR_LOG [--json]
python -m agentteams.sandbox_handoff check PATH [PATH ...]
python -m agentteams.operator_script_check FILE_OR_DIR [FILE_OR_DIR ...]
```

- **`sandbox_handoff`** detects sandbox markers (`detect`), renders and hash-signs reviewable handoff scripts
  with the standalone non-interactive export block (`write`), reads execution outcomes (`status`), and
  delegates script verification to `operator_script_check` (`check`).
- **`operator_script_check`** statically checks generated or hand-authored operator scripts for `PROMPTS`
  (at most one upfront prompt; flags interactive `git commit`), `PAGER`, `EDITOR`, and `VIEWER`
  violations without executing them.
- Exit status (`operator_script_check` / `sandbox_handoff check`): 0 when all scripts pass (or all findings
  carry `# operator-script-check: allow <RULE> <reason>`), 1 on unallowed findings, 2 when arguments are
  missing or a target cannot be resolved/read.
- API: [`sandbox_handoff`](api-reference/sandbox-handoff.md) and
  [`operator_script_check`](api-reference/operator-script-check.md).

## Exit Codes

| Code | Meaning |
|------|---------|
| `0` | Success |
| `1` | Error (validation failure, file not found, drift detected with `--check`, security issues with `--scan-security`, or a Tier-1 blocking finding with `--stale-check`) |
| `2` | Baseline drift detected (with `--check-baseline`) |
| `3` | Remediation attempted but unresolved (with `--stale-check --stale-remediate`) |

### `--enable-coord`

Idempotently provision `agentteams-coord` across `--project` (or `--enable-coord-repos`): maintains `0o600` `O_NOFOLLOW` `~/.agentteams/teams.json`, merges active Claude/Copilot/Antigravity hooks, ensures `trigger: always_on` on `~/.gemini/config/rules/agentteams-coord.md`, and emits per-workspace `.mcp.json` with the portable `agentteams --serve-mcp coord --project .` entry and `AGENTTEAMS_COORD_TEAM` pinned in `env` (no interpreter or home path, so the file can be committed; an older absolute-interpreter entry is replaced in place). When the repository has an `.agents/` directory (or on an Antigravity host unless `--no-antigravity` is passed) it also merges a live team-namespaced `agentteams-coord-<slug>` entry into Antigravity's workspace MCP config, `.agents/mcp_config.json` (`agentteams --serve-mcp coord --project .` with `AGENTTEAMS_COORD_TEAM=<slug>`, removing any legacy generic `agentteams-coord` key; no interpreter or home path, so the file can be committed). Other servers in that file are kept, symlinks are refused, and `--dry-run` writes nothing. The Antigravity plugin bundle is not emitted yet (deferred).

### `--enable-coord-repos`

With `--enable-coord`: list of repository root directories to provision in one pass.

### `--team-roots-file`

Path to a `0o600` `O_NOFOLLOW` `teams.json` file mapping `team_id` to canonical workspace root path (used by `--enable-coord`, `--coord-status`, and `agentteams-coord` `--multi-team` mode).

### `--backfill-team-id`

With `--enable-coord`: backfill an explicit `"team_id"` into the repository's brief descriptor when missing (never inferred from `.git/config`).

### `--no-antigravity`

With `--enable-coord`: suppress automatic creation of `.agents/mcp_config.json` on Antigravity hosts (when `~/.gemini/antigravity` or `~/.gemini/config` exists).

### `--no-coord`

Opt out of default-on automatic cross-orchestrator message bus provisioning during team generation and updates (`--description` / `--project`).

### `--list-features`

List every brief feature toggle and configuration setting from `project-description.schema.json` grouped into the 6 progressive onboarding categories (supports `--json`).

### `--list-features-group`

With `--list-features`: filter output to a single feature group id (`core_and_surfaces`, `cross_repo_bus`, `security_and_sandboxing`, `git_and_ci`, `knowledge_and_docs`, or `mcp_and_recipes`).

### `--onboard`

Run the guided onboarding workflow to configure `brief.json` across the 6 feature groups (Quick Setup by default, or Full Guided Walkthrough) and provision automated message bus config while enforcing Rule 11(c) (`operator_only` keys are never written automatically).

### `--defaults`

With `--onboard`: run non-interactive Quick Setup using recommended defaults (including default-on automated message bus; safe for CI/automation).

### `--output-brief`

With `--onboard`: explicit path where the generated or updated `brief.json` should be written (defaults to existing brief or `<project>/.agentteams/brief.json`).

### `--coord-status`

Display a single-table fleet dashboard across `~/.agentteams/bus/*/` showing `new/` count and oldest age, `cur/` active leases, `dlq/` count, descriptor `team_id` health, and `coord-daemon` heartbeat status.

### `--coord-backend-diff`

Compare the Maildir bus (`~/.agentteams/bus/`) with its `bus.db` mirror, written when `AGENTTEAMS_COORD_BACKEND=dual`, by message id, state and every Protocol v2 field. Read-only: `bus.db` is opened `mode=ro` and never created. `--team-id ID` limits it to one team; `--json` prints the report as JSON. Exits `0` when they match, `1` when they differ (each differing id is named, with `missing-in-bus-db`, `missing-in-maildir` or `mismatch` and the fields that differ), and `2` when the comparison cannot run, for example under the `exclusive` profile. A `done` message that the purge removed from `bus.db` is counted as `purged_done`, not as a difference. Same as `python -m agentteams.coord backend-diff` ([`coord`](api-reference/coord.md)).

### `--coord-export-maildir`

Export pending (`new`) and claimed (`cur`) messages from `bus.db` back to the Maildir bus (`~/.agentteams/bus/`) as the rollback path from `AGENTTEAMS_COORD_BACKEND=bus-db`. Read-only on `bus.db` (opened `mode=ro`), idempotent, and preserves encryption blocks unchanged. `--team-id ID` limits it to one team; `--json` prints the report as JSON. Exits `0` when every message is in Maildir, `1` when any id conflicts with another live Maildir bucket (`new`, `cur`, `dlq`, `quarantine`), and `2` when the export cannot run (for example under the `exclusive` profile, C8). Same as `python -m agentteams.coord export-maildir` ([`coord`](api-reference/coord.md)).

### `--coord-dashboard`

Start the local loopback-only `agentteams-coord` Fleet Queue Dashboard HTTP server ([`coord_dashboard`](api-reference/coord-dashboard.md)) with active/last-used allowlisted IDE workspace focusing and open it in the default browser.

### `--coord-dashboard-port`

Port for `--coord-dashboard` (default `8765`).

### `--coord-dashboard-no-open`

With `--coord-dashboard`: do not auto-open the dashboard URL in the browser.

### `--coord-watch`

Tier A 0-token Maildir watcher for a given `TEAM`; polls `~/.agentteams/bus/<team>/new/` in Python and exits `0` as soon as `new/` is non-empty (or `124` on timeout).

### `--multi-team`

With `--serve-mcp coord` / `coord-read`: enable multi-team mode (forwards `AGENTTEAMS_COORD_MULTI_TEAM=1`).

### `--allowed-teams`

With `--serve-mcp coord` / `coord-read --multi-team`: comma-separated allowlist of canonical team slugs (forwards `AGENTTEAMS_COORD_ALLOWED_TEAMS`).

### `--allow-peer-pointers`

With `--serve-mcp coord` / `coord-read` or `--enable-coord`: enable the SHA-256-pinned `coord_read_pointer` tool (forwards `AGENTTEAMS_COORD_ALLOW_POINTERS=1`; default on for `--enable-coord`).

### `--no-allow-peer-pointers`

With `--enable-coord`: opt out of setting `AGENTTEAMS_COORD_ALLOW_POINTERS=1` in generated MCP configs.

### `--encryption-mode`

With `--serve-mcp coord` / `coord-read` or `--enable-coord`: set the coordination encryption mode (`off`, `optional`, or `required`; forwards `AGENTTEAMS_COORD_ENCRYPTION`). Note: `coord` / `coord-read` never downgrade this setting from repo-writable `brief.json`, and pinned `--team` servers only ever open `keys/<team>/*.priv.key` and `keys/<peer>/*.pub.key` under `~/.config/agentteams/keys/`.

### `--allow-multi-team-decrypt`

With `--serve-mcp coord` / `coord-read --multi-team`: allow decryption on an unpinned `--multi-team` server under `optional` / `required` encryption modes (forwards `AGENTTEAMS_COORD_ALLOW_MULTI_TEAM_DECRYPT=1`).

### `--local-ci`

Run trusted local-CI checks inside a hardened detached local clone of `--project` (default `.`) using `git clone --local --no-checkout` + `checkout --detach` (never touching `.git/worktrees` or `.agentteams/`), and write a SHA- and config-bound `local-self-attested` receipt under `~/.local/state/agentteams/local-ci/<repo-id>/<commit-sha>.json`. Never replaces GitHub Actions app-backed required checks on `main`. See `references/local-ci-protocol.reference.md`.

### `--verify-local-ci`

Verify that a valid, clean-tree, trusted-config passing local-CI receipt exists for `--ref` (default `HEAD`). Exits `0` on pass, `1` on verification failure, `2` on error.

### `--ref REF`

With `--local-ci` / `--verify-local-ci`: git ref to test or verify (default `HEAD`).

### `--config PATH`

With `--local-ci` / `--verify-local-ci`: explicit local-CI JSON config path (subject to C-4 trust anchoring against operator config, `origin/<default>`, or `--trust-config`).

### `--trust-config SHA256`

With `--local-ci` / `--verify-local-ci`: 64-character hex SHA-256 explicitly authorizing a local-CI config not yet present on `origin/<default>`.

### `--python PATH`

With `--local-ci`: Python 3.11+ interpreter to use (default: current interpreter; refuses `< 3.11`).

### `--wheelhouse DIR`

With `--local-ci`: local wheel directory forwarded offline via `PIP_FIND_LINKS` and `PIP_NO_INDEX=1`.

### `--venv-mode MODE`

With `--local-ci`: isolated virtual environment mode (`fresh` or `reuse-cached-wheels`).

### `--allow-dirty`

With `--local-ci`: allow running against a dirty source working tree (records `clean_tree: false`, which `--verify-local-ci` rejects).

### `--max-age-hours HOURS`

With `--verify-local-ci`: maximum allowed receipt age in hours (must be `> 0`).

### `--receipt-dir DIR`

With `--local-ci` / `--verify-local-ci`: override receipt storage root (default `~/.local/state/agentteams/local-ci`).

### `--linux-container`

With `--local-ci`: also execute the configured unprivileged `linux_container` leg (skips gracefully as `skipped-no-runtime` if Docker is unavailable unless `--require-linux-container` is set). Requires immutable `@sha256:` image pins and non-root `uid:gid`; Linux `bwrap` and `wasm-live` remain cloud-only.

### `--require-linux-container`

With `--local-ci`: require the unprivileged `linux_container` leg to execute and pass (fails closed if `linux_container` is not configured or Docker is unavailable).

### `--check-docs-sync`

Standalone read-only gate verifying `docs_src/explorer-features.json` against the HTML explorer entry and public modules, index freshness (`build_landing_index.py --check` / `build_api_site.py --check`), API-reference parity (`check_api_doc_parity.py --check`), and public-site exposure patterns under `--project` (default `.`). Exits `1` on any drift or unregistered subsystem.

### `--x-discourse`

Opt in to emitting Layer-1 X-discourse extraction scaffolding (`references/x-discourse-extraction.reference.md`, the `x-discourse-sweep` skill, static integrity-pinned `scripts/grok_x_worker.py`, `bus/wave1-request.json`, and `requirements-xsearch.txt`). Off by default (`x_discourse: false` in `brief.json`) so unrelated repositories never receive X-discourse files unless explicitly opted in.
