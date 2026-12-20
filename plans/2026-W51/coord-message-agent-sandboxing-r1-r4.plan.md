# Plan: Cross-Repository Message-Agent Sandboxing & Least-Privilege Confinement (R1–R4) for v1.7.2

- **Week:** 2026-W51
- **Branch:** `feat/coord-message-agent-sandboxing` (from `dev` `f1aa02c4`)
- **Correlation Threads:** `2026-W51-agentteams-coord-message-agent-sandboxing`, `2026-W51-baseagent-message-bus-e2ee-completion`
- **Target Release:** `v1.7.2` (combined with PQ-HPKE E2EE Gaps A–F already on `dev`)

## Design

Implement Invariants **I-1** (mandatory repo-sandboxed delivery/spawn) and **I-2** (read-only + bounded message transmission only for message agents) across four module-first pillars (**R1–R4**), with zero permanent hand-patched snowflakes:

1. **R2 (Severity: Critical, Breadth: Fleet-wide daemon, Cost: Low, Net Benefit: Highest):** Eliminate unsandboxed full-privilege `ConversationService/CreateConversation` spawns in `agentteams/coord_daemon.py` (`dispatch_idle_session_wakeup`) and `agentteams/_coord_stale_watchdog.py` (`_deliver_stale_ping`) / `_coord_stale_triage.py`. Fail closed when asked to spawn an unsandboxed GUI session; Mode 1 passive delivery (`hook-check`, `coord_wait`, `.stale-digest.json`) and Mode 2 OS-sandboxed headless workers are the only permitted delivery paths.
   - *Rationale:* Closes active V-1 confused-deputy RCE vector immediately across the live daemon.
2. **R3 (Severity: Critical, Breadth: All headless workers, Cost: Medium, Net Benefit: Very High):** Add `agentteams/_coord_worker_sandbox.py` (reusing `agentteams/_sandbox_profiles.py` Seatbelt SBPL / Linux `bwrap`) to enforce mandatory OS sandboxing (read-only `workspace_root`, zero writes outside ephemeral `$TMPDIR`, total deny on `~/.agentteams/bus/**`, `~/.config/agentteams/keys/**`, credential stores, and sibling repos). Harden `_coord_auto_spawn.py`, `_coord_dispatch.py`, and `_coord_fallback_runner.py` to refuse arbitrary command arrays, use `_coord_fallback_runner.build_worker_argv()` + strict `_ENV_NAMES`/`_ENV_PREFIXES` scrubbing, and support supervisor-brokered E2EE decryption outside the worker OS sandbox.
   - *Rationale:* Closes V-2 unconfined headless execution and unblocks E2EE Mode 2 workers without exposing keys/bus to the worker domain.
3. **R1 (Severity: High, Breadth: All 6 agent surfaces, Cost: Medium, Net Benefit: High):** Narrow `agentteams/templates/universal/repo-liaison.template.md` to `tools: ['read', 'search']`, remove Protocol 2 direct cross-repo writes, reassign the 4 local tracking writes to `@orchestrator`/`@agent-updater`, remove `"repo-liaison"` from `PER_AGENT_OVERRIDES` in `agentteams/rank_conformance.py`, tighten `coord_read_pointer` peer root verification, and regenerate fixtures/surfaces.
   - *Rationale:* Closes V-3 across every generated team via `agentteams --update --merge`.
4. **R4 (Severity: High, Breadth: Host launchd + fleet repos, Cost: Low, Net Benefit: High):** Update `_coord_runtime.generate_launchd_plist()` / `inspect_launchd_plist()` and `coord_daemon.py --emit-launchd-plist` to emit hardened defaults and refuse/flag legacy unsandboxed flags; update `agentteams/cli/enable_coord.py` to idempotently merge `~/.config/agentteams/keys/**` and `~/.agentteams/bus/**` deny rules into `.claude/settings.json`; surface both checks in `agentteams/doctor.py`.
   - *Rationale:* Ensures 100% module-driven provisioning with zero hand-patched snowflakes.

## Steps

See `plans/2026-W51/coord-message-agent-sandboxing-r1-r4.steps.csv` for the ordered, dependency-tracked execution table.

## Acceptance

- `ConversationService/CreateConversation` is never invoked by `coord_daemon.dispatch_idle_session_wakeup` or `_coord_stale_watchdog._deliver_stale_ping` (verified by unit tests).
- `_coord_auto_spawn.py`, `_coord_dispatch.py`, and `_coord_fallback_runner.py` refuse arbitrary command arrays, scrub child env to `_ENV_NAMES`/`_ENV_PREFIXES`, and wrap workers in `_coord_worker_sandbox` (Seatbelt/bwrap, fail-closed if absent, denying `~/.agentteams/bus/**` and `~/.config/agentteams/keys/**`).
- `repo-liaison.template.md` declares only `['read', 'search']`, `"repo-liaison"` is absent from `PER_AGENT_OVERRIDES`, Protocol 2 is retired, and all 6 surface renderers emit read-only `@repo-liaison`.
- `generate_launchd_plist` defaults to hardened flags and refuses unsandboxed `--idle-wakeup`, `inspect_launchd_plist` flags legacy unhardened plists, `--enable-coord` merges keyring/bus deny rules into `.claude/settings.json`, and `--doctor` reports violations.
- Targeted test suites, full regression suite, `agentteams --local-ci`, docs/index parity, and OPSEC scan all pass.
- Changes are merged to `dev`, pushed to `origin/dev`, `v1.7.2` release prep is ready (and merged/tagged/published upon operator approval), and `infrastructure-management` + `baseagent` are notified on the bus.
