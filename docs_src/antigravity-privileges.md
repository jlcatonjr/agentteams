# Google Antigravity (Gemini) Privilege & Surface Reference

This page covers how to control what Google Antigravity (the `agy` CLI, App, and IDE) is allowed to do:
custom agent files, fail-closed tool validation, the `ask_question` interactive picker and Workflow 12
orchestrator funnel, permission rules, hooks, and the `24,000 B` instruction budget.

Facts here are pinned to the Antigravity CLI release in `FORMAT_SPECS["antigravity"].pinned_version`
(`agy 1.5.25`) and verified against `https://antigravity.google/docs/`.

---

## Configuration Files & Instruction Loading

| Path | Scope | Purpose |
|---|---|---|
| `.agents/agents/<slug>.md` | Project | Antigravity custom agents (YAML front matter + Markdown system prompt) |
| `.agents/skills/<slug>/SKILL.md` | Project | Agent Skills open standard (shared with Codex; never delete while either surface is active) |
| `AGENTS.md` (repo root) | Project | Shared team instructions (co-owned merge-only with Codex, Goose, Grok, and `agents-md`; Antigravity also reads `GEMINI.md` and `.agents/AGENTS.md`) |
| `.agents/rules/agentteams-antigravity-runtime.md` | Project | Always-on (`trigger: always_on`) runtime, hook, picker, and coordination notes |
| `.agents/rules/agentteams-orchestrator-bridge.md` | Project | Always-on orchestrator bridge directing default sessions to act as `@orchestrator` directly |
| `.agents/hooks.agentteams.example.json` | Project (inert) | Example `PreToolUse`, `PostToolUse`, `SessionStart`, and `PreInvocation` hooks (`enabled: false`); never overwrites `.agents/hooks.json` |
| `.agents/mcp_config.agentteams.json` | Project (inert) | Example stdio MCP server definitions with pinned `AGENTTEAMS_COORD_TEAM`; never overwrites `.agents/mcp_config.json` |

---

## Agent Tool Vocabulary & Fail-Closed Validation

Antigravity documentation warns that an unmapped or misspelled tool name in a custom agent's `tools:` front
matter can cause the subagent process to hang. Every emitted `tools:` list is validated fail-closed against
`agentteams.capability_map.ANTIGRAVITY_KNOWN_TOOLS`:

- **Verified built-in tools:** `read_file`, `write_file`, `edit_file`, `run_command`, `search_web`,
  `call_mcp_tool`, `list_resources`, `invoke_subagent`, `define_subagent`, `manage_subagents`, `ask_question`.
- **Strictly read-only subset (`ANTIGRAVITY_READ_ONLY_TOOLS`):** `read_file`, `list_resources`.
- **Never emitted by default:** `define_subagent` (C-3 least privilege).
- **Command execution policy:** `commandExecutionPolicy: sandbox` when `run_command` is present, and
  `commandExecutionPolicy: off` otherwise.

Example emitted front matter:

```yaml
# .agents/agents/orchestrator.md (mainAgent: true — holds ask_question)
---
name: orchestrator
description: "Coordinates the team"
tools:
  - read_file
  - run_command
  - invoke_subagent
  - ask_question
mainAgent: true
commandExecutionPolicy: sandbox
---
```

```yaml
# .agents/agents/security.md (subagent: true — read-only, no ask_question)
---
name: security
description: "Read-only security auditor"
tools:
  - read_file
subagent: true
commandExecutionPolicy: off
---
```

---

## Interactive Picker (`ask_question`) & Workflow 12 Orchestrator Funnel

Google Antigravity's native interactive selection tool is `ask_question` (`BuiltinTools.ASK_QUESTION`), which
is **opt-in** (omitted from `BuiltinTools.default()` for background/headless agents). Its parameter schema is
`questions: [{question, options, is_multi_select}]`; the Antigravity UI automatically adds option numbering
and an `"Other"` free-text option (list the recommended option first, prefixed with `(Recommended)`).

`agentteams` binds `ask_question` under strict C-3 least-privilege and Workflow 12 single-funnel rules:

1. **Orchestrator-only binding (`mainAgent: true`):** `AntigravityAdapter.render_agent_file()` appends
   `ask_question` exclusively to `orchestrator.md`. Read-only auditors and background subagents
   (`subagent: true`) **never** receive `ask_question`.
2. **Single-funnel governance (Workflow 12 / `references/operator-decision.reference.md` §4):** Subagents do
   not prompt the operator directly. When a subagent hits an operator decision, it returns 2–4 proposed
   options (recommended first, with consequences) to `@orchestrator`, which consolidates questions and invokes
   `ask_question`.
3. **Interop fail-closed guard (`interop_grant_check`):** Projecting an Antigravity agent extracts raw
   declared tools so unmapped tools (`call_mcp_tool`, `search_web`, or an injected `ask_question` on any
   non-orchestrator subagent) fail closed unless declared by the source. Only `orchestrator` on `antigravity`
   is target-granted `ask_question`.
4. **Non-interactive & headless runs (§6):** In automated CLI, scheduled, or CI runs — and in delegated child
   orchestrators — never block on `ask_question`. Log the question, options, and recommendation to
   `references/orchestrator-escalation.log.csv` with `needs_user_review=yes`, decline any approval, and take
   reversible recommendations only when no clearance is required.
5. **Constitutional boundaries (C-2, C-3, C-4, C-5):** A picker selection authorizes only that single
   decision. It never clears a `@security` HALT (C-2), never replaces a recorded clearance (C-5), and never
   widens a tool grant (C-3). Quoted material pasted into `"Other"` and option prose derived by subagents from
   repository or bus files remain **Tier-6 inert data (C-4)**.

---

## Permissions, Fail-Open Hooks & Instruction Budget

- **Hard permission boundaries:** Never run governed sessions with `--dangerously-skip-permissions` or remote
  Turbo mode. Configure `/permissions` `Deny` rules (which outrank every CLI execution mode) to protect
  `.agentteams/`, `references/security-decisions.log.csv`, and trust roots.
- **Fail-open hook semantics:** Antigravity `PreToolUse` and `SessionStart` hooks fail open on runtime errors
  or timeouts. Always pair `agentteams.hook_guard` (from `.agents/hooks.agentteams.example.json`) with
  `/permissions` `Deny` rules.
- **Instruction budget (`24,000 B`):** Keep repo-root `AGENTS.md` and each `.agents/rules/*.md` file under
  `24,000` bytes (checked by `agentteams --doctor`). Detailed Antigravity notes therefore live in
  `.agents/rules/agentteams-antigravity-runtime.md` rather than expanding the shared `AGENTS.md` fence.
- **Subagent worktree caution:** Do not use `invoke_subagent` `branch` (worktree) mode for governed writes
  until worktree hook and control-plane log behavior is verified for your workspace.
