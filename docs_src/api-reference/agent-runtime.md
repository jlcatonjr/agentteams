# `agent_runtime`: model and reasoning effort per role

*Module:* `agentteams/agent_runtime.py`. *Flags:* `agentteams/cli/agent_runtime_switch.py`. *Since:* 1.4.0 (agentteams #508).

A team has two roles: the **orchestrator** (`orchestrator`, `bridge-orchestrator`) and the **subagents**, which is
every other agent. The brief sets the model and the reasoning effort for each role, and can override them for a
single agent. Effort defaults to `medium` for both roles. Each framework adapter writes the values to its own
provider's settings. Where a provider has no setting for a value, the run says so; the value is never dropped silently.

```json
"agent_runtime": {
  "orchestrator": {"effort": "medium", "model": {"claude": "claude-fable-5-2"}},
  "subagents":    {"effort": "medium", "model": {"claude": "opus", "copilot": "Claude Opus 4.8 (copilot)"}},
  "agents":       {"security": {"effort": "high"}}
}
```

## Effort

The neutral levels are `low`, `medium`, `high`, `xhigh` and `max`. Each one maps to the provider's level of the same
name, so "medium" is each provider's own medium, not the same amount of reasoning everywhere. To use a level only one
provider offers, give an object: `{"default": "high", "codex": "ultra"}`. In an object, `copilot` names both Copilot
surfaces, and a surface's own key beats it. A level a provider cannot take is refused when the team is generated.

| Framework | Where effort is written | Levels |
|---|---|---|
| `claude` | each agent's `effort:` front-matter line, plus `effortLevel` in `.claude/settings.hooks.example.json` (the main session) | `low` `medium` `high` `xhigh` `max` (`effortLevel` takes no `max`) |
| `copilot-vscode` | each agent's `reasoning-effort:` line | depends on the model; any level is passed through |
| `copilot-cli` | not written: Copilot CLI agent files take no effort key. Pass `--effort` when you start a session. | — |
| `codex` | each custom agent's `model_reasoning_effort` in `.codex/agents/<slug>.toml`, **only when the brief names a Codex effort** (a `codex` key) **or the neutral level** (a bare level, or an object's `default`) for that agent or its role. An effort set only for other providers (`{"claude": "high"}`) gives Codex nothing, not even the `medium` default: the key is omitted and the agent inherits the session's level | `low` `medium` `high` `xhigh` `max` `ultra`: the [config reference](https://learn.chatgpt.com/docs/config-file/config-reference)'s documented examples, not a closed list; which a model takes depends on the model and client |
| `goose` | not written: Goose has no effort setting | — |
| `grok` | not written: Grok's agent keys are not in xAI's documentation | — |
| `agents-md`, `wasm` | not applicable | — |

**`max` on Claude.** An orchestrator effort of `max` goes into the orchestrator agent file only. The `effortLevel`
setting cannot take `max`, so a main session that is not started as that agent runs at its own level. Start it with
`--effort max` or `/effort max`.

## Model

`model` is an object keyed by provider: `claude`, `copilot` (both Copilot surfaces), `copilot-vscode`, `copilot-cli`,
`codex`, `goose` or `grok`. A bare string means Claude. The value must be a bare model name, never a provider, a
base URL or a profile. Endpoint routing stays in session configuration, so a brief cannot send a provider's traffic
elsewhere. With no model set, each adapter keeps its default: for Claude, `claude-fable-5-2` for the orchestrator and
`opus` for every other agent.

Claude, both Copilot surfaces and Codex write a configured model per agent. Both Copilot surfaces write it as a one-item
list (`model: ["…"]`), the form the template default already uses. They share `.github/agents`, so the surface rendered
last decides the files; only the VS Code render adds `reasoning-effort:`. Goose and Grok report a configured model
instead of writing it: Grok for the reason in the effort table, and Goose because a recipe model would need a provider
from the brief. Goose's model stays in its session configuration (`--goose-model`).

**Codex** writes `model` and `model_reasoning_effort` into a custom agent only when the brief names them for Codex
(for effort, a `codex` key or the neutral level), so with nothing set every agent keeps inheriting the session's
values. The run summary names every Codex value written and the agents it goes to. No other model key is ever written: `model_provider`,
`profile` and the approval keys stay out, so endpoint routing stays in session configuration. The keys were shown live
to take effect on codex-cli 0.160.1 (a loopback fake provider, 2026-12-02: the spawned agent's request carried the
agent file's model and effort, and without them the session's). Each keyed file names that version in a comment.
A Codex release that changed these keys is not detected at render; `.codex/confined-run.example.sh` refuses a
codex-cli outside `CODEX_TESTED_VERSIONS` only when the role gate is on.

**The team-builder** (`team-builder`) is a meta-agent that builds teams, not a team role. It is left as it is,
with no `effort:` line.

## Precedence

On a render: the agent's `agents.<slug>` entry, then its role, then the default. An `agents.<slug>` effort covers
only the providers it names (`{"codex": "ultra"}` leaves Claude at the role's level). A source file's own `effort:`
line is kept unless the brief sets that agent's effort.

On `--update --merge`:

- **`effort` is an ordinary front-matter key.** A missing line is added when the build log has a baseline. Without
  one, the change is reported. A line nobody has edited follows a changed brief. A line edited by hand is kept and
  reported. To change one agent's effort, set `agents.<slug>`.
- **`model` is a capability key and is never changed automatically.** `--update` reports the proposed line. To
  adopt it, add it by hand or run `--update --overwrite` with an `@security` clearance (operator ruling,
  2026-11-15).
- **Codex keeps a custom agent's `model` and `model_reasoning_effort` as they are on disk.** When the brief now gives a
  different value, or none, `--update --merge` reports it per key and agent; adopt it by hand or with `--overwrite`.
  A top-level key agentteams never writes (a hand-added `model_provider` or `profile`) is reported on every update
  and not removed; delete it by hand if it is not intended. An on-disk agent that is not valid TOML is reported too.

`@security`, `@adversarial`, `@conflict-auditor` and `@code-hygiene` are review-critical. A warning is shown when one
of them runs below the default effort, or at a provider-only level that cannot be ranked (for example VS Code
`minimal`), whether through its own entry or the subagent role. A warning is also shown when one of them runs on a
configured model rather than the adapter default.
The run summary and `doctor` both show it.

## Flags

`--orchestrator-model [PROVIDER=]MODEL`, `--orchestrator-effort LEVEL`, `--subagent-model [PROVIDER=]MODEL` and
`--subagent-effort LEVEL` override the brief **for one run**. Each may be repeated, once per provider, and
`PROVIDER=LEVEL` sets one provider's own level. A flag wins over every brief value it covers: a bare effort replaces
the role's whole effort setting, and `copilot=` replaces both Copilot surfaces' entries. Values are not kept. The build log is generated data and is never read
back as a setting. The run names each flag value and says to put it in the brief to keep it.

## Checking it

`agentteams --doctor` prints the effective model and effort for each role and each framework present, names every
value not written, and counts the Claude agent files that set no `effort:`. For Codex, an unset value shows as
`(the session's)`. Three things cannot be checked from files:

- Claude Code lowers a level the model does not support to the highest level it does support. For example, `xhigh`
  runs as `high` on Opus 4.6.
- `CLAUDE_CODE_EFFORT_LEVEL` in the caller's environment outranks every file agentteams writes. `confine-run.sh`
  drops it unless `--env-allow` names it.
- Codex's levels depend on the model (`codex debug models` lists each model's `supported_reasoning_levels`), so a
  render cannot see whether the model in use takes the level written.

**A separate HOME (#508 requirement 6) is covered for agent files only.** Per-agent `effort:` and `model:` lines (Claude,
VS Code Copilot) live in the repository, so they hold under any HOME. The main Claude session's level comes from
`effortLevel`, which agentteams writes only into the inert `settings.hooks.example.json`. A main session that is not
started as the orchestrator agent runs at its own level until an operator merges that key into `.claude/settings.json`
(IM's live-settings script owns that step). Project settings are read from the session's primary working directory.
Codex's keys are in the repository's `.codex/agents/` too, when the brief sets them. Copilot CLI and Goose get no
effort under any HOME.

## API

| Function | Purpose |
|---|---|
| `parse(description)` | Normalise the brief block (an absent block means every default); raises `AgentRuntimeError` |
| `to_manifest(rt)` / `from_manifest(manifest)` | The manifest record (`manifest["agent_runtime"]`, carried only when the brief has the block); `from_manifest` re-validates every value and refuses a malformed record |
| `effort_for(rt, slug, framework)` | The level to write, or None where the framework writes none (and, for Codex, where the brief names none for it: `names_effort`) |
| `model_for(rt, slug, framework)` | The configured model, or None (the adapter default) |
| `explicit_effort(rt, slug, framework)` | Whether the brief set this agent's effort on this framework itself (used at render, not by `--update`) |
| `session_effort(rt, framework)` | Claude's `effortLevel` (None for `max`) |
| `report_lines(rt, framework, slugs)` | One line per value not written, and per governance warning |
| `print_report(manifest, framework)` | Print `report_lines` to stderr (called by the run summary) |
| `codex_agent_keys(manifest, slug)` | The `model` / `model_reasoning_effort` a Codex custom agent carries (only those the brief sets) |
| `check_codex_agent_keys(keys, where)` / `check_model(key, model)` | Refuse any other key (`model_provider` included) or a value Codex cannot take |
