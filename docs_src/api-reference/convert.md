# `convert` — AgentTeamsModule

Format migration utilities for converting existing agent teams between supported frameworks while preserving body prose. The CAI-based sibling path is [`interop`](interop.md); for a runtime compatibility layer that keeps the source canonical rather than migrating it, use [`bridge`](bridge.md). The [interoperability guide](../interoperability.md) frames when to reach for each, and the [CLI Reference](../cli-reference.md) documents the `--convert-from` surface.

> Source: `agentteams/convert.py`

---

## Public Types

### `ConvertResult`

Summary of a conversion run.

Fields:

1. `converted`: paths written (or that would be written in dry-run)
2. `skipped`: paths skipped due to overwrite policy or classification
3. `errors`: conversion errors
4. `dry_run`: whether writes were simulated

Property:

- `success`: `True` when `errors` is empty

---

## Public Function

### `convert_team(source_dir, target_dir, target_framework, *, project_manifest=None, dry_run=False, overwrite=False, description=None)`

Under `write_policy: "orchestrator-only"`, read from the target's build-log or from `description` (the `--description` brief), it raises `ValueError` before writing (`interop_write_policy.refuse_outside_interop`). For claude, goose and codex, the message names the `--interop-from … --description` command (for codex, into a native Codex team rendered under the switch); for other frameworks, it says to regenerate natively. A build-log that exists but is unreadable counts as switched (it fails closed); a missing one reads as off. Conversion doesn't apply the policy.

Convert an existing team into a target framework format.

Args:

1. `source_dir` (`Path`): source agent directory.
2. `target_dir` (`Path`): destination agent directory.
3. `target_framework` (`str`): one of `copilot-vscode`, `copilot-cli`, `claude`, or `goose` on the CLI (`--convert-from`/`--bridge-from`). (`convert_team()` itself accepts any framework id registered in `agentteams/frameworks/registry.py`, including `agents-md`, `codex`, `grok`, and `antigravity`; the CLI — `agentteams/cli/parser_validate.py` — rejects `agents-md`, `codex`, `grok`, and `antigravity` as `--convert-from`/`--bridge-from` targets and directs users to `--interop-from` instead.)
4. `project_manifest` (`dict | None`): optional context for adapter rendering.
5. `dry_run` (`bool`): simulate write operations.
6. `overwrite` (`bool`): overwrite existing files when true.

Returns:

- `ConvertResult`

Raises:

1. `ValueError` for unknown framework ids.
2. `FileNotFoundError` when source directory does not exist.

---

## Notes

1. Preserves body prose while rewriting framework wrappers/front matter.
2. The instructions file is placed at the adapter's `finalize_output_path` location — `copilot-instructions.md`, `CLAUDE.md`, or, for `goose`, the repo-root `AGENTS.md` (front matter stripped) — and rendered through the target adapter's `render_instructions_file`.
3. Emits any adapter sidecars via `extra_output_files` — e.g. `goose`'s repo-root `.goosehints` integrator, capabilities reference, and resilient-runner script (see [Framework Adapters](frameworks.md#extra_output_filesmanifest)).
4. Copies passthrough assets such as `SETUP-REQUIRED.md` and `references/`.

### Goose target (`--framework goose`) — beta

!!! note "Beta"
    Goose is a **beta** convert target; its emitted-artifact shapes are not yet covered by the [stability policy](https://github.com/jlcatonjr/agentteams/blob/main/STABILITY.md).

Converting an existing team to Goose emits one recipe per agent under `.goose/recipes/*.yaml`, plus the repo-root `AGENTS.md` + `.goosehints`, a capabilities reference, and `scripts/goose-run-resilient.py`. The orchestrator's `sub_recipes` delegation is reconstructed from each agent's handoffs:

- **`copilot-vscode` sources** keep handoffs inline in their agent files, so delegation wires fully (identical to a native `--framework goose` generation).
- **`claude`, `copilot-cli` and `antigravity` sources** carry no handoffs, so they convert to valid but **flat (un-delegated)** recipes, and `ConvertResult.notices` gets a `[HANDOFFS]` line saying so ([`handoff_sidecar.convert_loss_notices`](handoff-sidecar.md)).

`convert_team` synthesizes the team roster into `manifest["output_files"]` so the Goose adapter's `_team_slugs` can resolve delegation targets.

### Google Antigravity target (`--interop-from ... --framework antigravity`)

CLI `--convert-from` and `--bridge-from` refuse `antigravity` (use `--interop-from ... --framework antigravity` for CAI-based migration, or programmatic `convert_team(..., target_framework="antigravity")`). Rendering for Google Antigravity emits custom agents under `.agents/agents/<slug>.md` with fail-closed `tools:` front matter validated against `ANTIGRAVITY_KNOWN_TOOLS`, co-owns repo-root `AGENTS.md` (which Antigravity loads alongside `GEMINI.md` and `.agents/rules/*.md`), and writes `.agents/rules/agentteams-antigravity-runtime.md`, `.agents/rules/agentteams-orchestrator-bridge.md`, and inert hook/MCP examples. Only `orchestrator.md` receives `mainAgent: true` and the opt-in interactive picker tool `ask_question` (`BuiltinTools.ASK_QUESTION`); all other agents are emitted with `subagent: true` and without `ask_question` (preserving C-3 least privilege and Workflow 12 single-funnel governance). See [Privileges (Google Antigravity)](../antigravity-privileges.md).
