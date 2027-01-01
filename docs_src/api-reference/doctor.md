# `doctor` — do the project's providers agree?

> *Source: `agentteams/doctor.py`*

`--check` asks whether one team matches its templates. `--doctor` asks the cross-surface question: do all of the
project's providers see the same rules, the same memory and the same agents? It writes nothing and reports:

| Section | Level | What |
|---|---|---|
| Rules projection | FAIL | A Project-Specific Rules copy or notes pointer that is missing, out of date or refused ([`rules_projection`](rules-projection.md)). |
| Memory index | WARN | Surface copies built from different sources (`source_fingerprint`) ([`memory_index_surfaces`](memory-index-surfaces.md)). |
| Copilot body limit | FAIL | Operator notes past 30,000 characters ([`copilot_body_limit`](copilot-body-limit.md)). |
| Agents | INFO | Agents missing on a surface, notes that differ by surface ([`surface_matrix`](surface-matrix.md)). |
| Shared AGENTS.md | WARN | A root `AGENTS.md` whose `constitutional_core` is older than the other entry files' (frozen with Codex while they moved on); and orphaned co-owner fences (`grok_runtime`, `antigravity_runtime`, `codex_write_policy` whose framework is no longer rendered), with the `--prune-orphan-fences` command, or a remove-by-hand hint for `codex_write_policy` ([`orphan_fences`](orphan-fences.md)). |
| Instruction budgets | FAIL / WARN | `AGENTS.md` over 32,768 bytes (Codex) is a FAIL, over 24,000 bytes (Antigravity) a WARN, as is an oversized `.agents/rules/*.md`. A separate WARN names every governance section of the `AGENTS.md` on disk that ends past 24,000 bytes, with the `--reorder-agents-md` command, or says the position could not be checked ([`agents_md_order`](agents-md-order.md)). |
| Backup stubs | WARN | A backed-up agent file under any runtime dir's `.agentteams-backups/` that a runtime would still load as a live agent ([`backup.runtime_loadable_backups`](emit.md)); warn-first this release. |
| Hygiene rule ids | WARN | A `### CH-…` heading repeated in a team's `references/code-hygiene-rules.reference.md` (the file and both lines), or a project rule using a framework-range id rather than `CH-P01…` ([`hygiene_rules`](hygiene-rules.md)). |
| Signing governance | WARN | A team dir whose `signing-governed.marker` is absent on disk and in HEAD and was deleted in a commit. Names that commit and says whether the team still governs (the deletion is on the current branch only), is governed through a sibling team dir, or is not governed; a removed team dir gets an INFO line instead ([`signing_switch.marker_deletion_commits`](signing-switch.md); IM item 17). |
| Agentteams source | WARN | A surface's `references/build-log.json` records a `checkout` render whose commit no local remote-tracking ref contains, so a CI that pins it may not fetch it. Re-checked live whenever the running checkout knows the commit; else the recorded value, said so; an unreadable log is its own WARN line (IM item 29) ([`source_provenance.unpushed_line`](source-provenance.md)). |
| Control-plane protection | WARN | `write_policy` scoped away from a framework rendered here while `control_plane_protect` is not set; the field set with no OS sandbox requested; and an INFO line per framework where the field emits deny rules or is advisory. A non-boolean field is a FAIL. |
| WASM runtime | WARN | The newest wasmtime under `.agentteams/wasm/wasmtime/` is older than the pinned version; rerun `agentteams --wasm-install wasmtime`. Nothing is shown when none is installed. It compares version directories only; `--wasm-status` verifies hashes ([`wasm_runtime`](wasm-runtime.md)). |
| Constitutional gate | WARN | Shown when a Claude gate was emitted (`.claude/hooks/constitutional-gate.py` or `.claude/settings.hooks.example.json`). `wired in project settings` (an INFO line) means only that `.claude/settings.json` or `settings.local.json` holds a `hooks.PreToolUse` entry running the gate, neither sets `disableAllHooks`, and the hook script exists. It names what is not checked: user-level and managed Claude settings (which can disable hooks), the hook script's content, and the gate's interpreter. `NOT WIRED` / `UNKNOWN` give the reason (no such entry, `disableAllHooks`, a missing hook script, an unreadable settings file). The section reads files only and starts no process; no live settings value is printed. `_claude_wiring_check.gate_status(project_root)` returns the status and reasons, or None when no gate was emitted; `--check-wiring` checks the interpreter and gives the fix. |

`run_doctor(project) -> int` prints the report for `--project` (else the working directory), using the brief found
there for `project_rules_source` and `frozen_surfaces`. It returns 1 when any FAIL is reported.
