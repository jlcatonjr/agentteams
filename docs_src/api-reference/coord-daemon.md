# `agentteams.coord_daemon`

Tier B unattended Maildir wakeup daemon (`python3 -m agentteams.coord_daemon`).

- Polls teams registered in `0o600` `~/.agentteams/teams.json`.
- Enforces a configurable grace window (`DEFAULT_GRACE_SECONDS = 30.0`s) so open Tier A sessions claim first.
- Applies a `max_auto_turns = 3` loop guard with `dlq/` backoff and automatic loop-proof `dlq-bounce` sender notifications (`_coord_bus._maybe_enqueue_dlq_bounce`), writes a `0o600` heartbeat for `agentteams --coord-status`, and emits a user-level macOS `launchd` plist via `generate_launchd_plist(..., idle_wakeup=False, fallback_runner=None, stale_watchdog=True, execute=False)` (`--emit-launchd-plist`).
- Supports resilient native Antigravity idle-session wakeup (`--idle-wakeup`, `--wakeup-cooldown`) via `build_c4_wakeup_prompt(msg_id, team, *, to_agent="")`, `read_active_session`, and `dispatch_idle_session_wakeup(..., to_agent="", thread_key="", wakeup_retry_seconds=900.0, max_wakeup_attempts=3)` with:
  - Host-wide `0o600` `.agy-runtime.json` endpoint/CSRF resolution and `team-projects.json` `project_id` anchoring (`agentteams._coord_runtime`, auto-published from `coord_agy_hook` and `mcp_servers.coord`).
  - `0o600` `wakeups.json` bounded-retry deduplication, per-team cooldown, and exponential error backoff (`30s`–`900s`) preventing tight `http_status: 0` retry storms.
  - Priority/TTL/`not_before`-aware non-HOL selection across `new/`, and persistent task-owner thread routing via `_coord_threads` (`active-threads.json`).
- Starts a headless worker with `--fallback-runner auto` (or `claude`), `--execute` and no `--runner` (`agentteams._coord_fallback_runner`). It is off by default and, unlike `--idle-wakeup`, ignores unsigned messages:
  - **Authority:** the message's management directive must verify, its sender must be the manager team the directive names, and the directive starts at most its signed `max_uses` workers. Anything else is quarantined.
  - **Restrictions:** the command is fixed. A worker has read-only file tools in its workspace, no shell, and one message server pinned to its team, without sending or waiting. It gets a short list of environment variables, never the directive signing key. It still reads the workspace's and user's Claude settings.
  - **Limits:** 15 minutes (`WORKER_TIMEOUT_SECONDS`, enforced by a supervisor process even if the daemon stops), 40 turns, one worker per team, two in all, and a growing delay before any retry.
  - Codex is not offered: `codex exec` has no equivalent tool allow-list. Amazon Bedrock and Google Vertex credentials are not passed on.
- Includes an automatic cross-provider stale-session watchdog (`--stale-watchdog`, `--stale-hours 3.0`, `--stale-check-interval 300.0`, implemented in `agentteams._coord_stale_watchdog`) that sweeps active threads, provider sessions (`active-session.json` / `active-sessions.json`), and aging `new/`/`cur/` envelopes every 5 minutes, deduplicates unclaimed `coord-watchdog` bus reminders per `(team, target_id)`, prompts targets inactive ≥3 hours with the 4-step closeout checklist, and resets each pinged target's 3-hour clock in `0o600` `.stale-watchdog.json`.
- Logs wakeup/dispatch errors to `stderr` in daemon loop mode so failures (e.g. missing `ANTIGRAVITY_LS_ADDRESS`) are visible in `coord-daemon.err.log`.
