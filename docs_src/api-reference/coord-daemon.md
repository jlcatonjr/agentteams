# `agentteams.coord_daemon`

Tier B unattended Maildir wakeup daemon (`python3 -m agentteams.coord_daemon`).

- Polls teams registered in `0o600` `~/.agentteams/teams.json`.
- Enforces a configurable grace window (`DEFAULT_GRACE_SECONDS = 30.0`s) so open Tier A sessions claim first.
- Applies a `max_auto_turns = 3` loop guard with `dlq/` backoff and automatic loop-proof `dlq-bounce` sender notifications (`_coord_bus._maybe_enqueue_dlq_bounce`), writes a `0o600` heartbeat for `agentteams --coord-status`, and emits a user-level macOS `launchd` plist via `generate_launchd_plist(..., idle_wakeup=False, fallback_runner=None, stale_watchdog=True, execute=False)` (`--emit-launchd-plist`).
- Supports resilient native Antigravity idle-session wakeup (`--idle-wakeup`, `--wakeup-cooldown`, `--fallback-runner`) via `build_c4_wakeup_prompt(msg_id, team, *, to_agent="")`, `read_active_session`, and `dispatch_idle_session_wakeup(..., to_agent="", thread_key="", wakeup_retry_seconds=900.0, max_wakeup_attempts=3, workspace_root=None, fallback_runner=None, fallback_max_concurrent=2)` with:
  - Host-wide `0o600` `.agy-runtime.json` endpoint/CSRF resolution and `team-projects.json` `project_id` anchoring (`agentteams._coord_runtime`, auto-published from `coord_agy_hook` and `mcp_servers.coord`).
  - `0o600` `wakeups.json` bounded-retry deduplication, per-team cooldown, and exponential error backoff (`30s`–`900s`) preventing tight `http_status: 0` retry storms.
  - Provider-agnostic headless fallback (`agentteams._coord_fallback_runner`) when Antigravity wakeup is unavailable or lacks a workspace `project_id`, enforcing per-team single-flight PID locks (`.fallback-worker.lock`), a global concurrency cap (`DEFAULT_FALLBACK_MAX_CONCURRENT = 2` in `.fallback-active.json`), C-4 static prompts, and least-privilege `--allowedTools` (`CLAUDE_COORD_ALLOWED_TOOLS`) without `--dangerously-skip-permissions`.
  - Priority/TTL/`not_before`-aware non-HOL selection across `new/`, and persistent task-owner thread routing via `_coord_threads` (`active-threads.json`).
- Includes an automatic cross-provider stale-session watchdog (`--stale-watchdog`, `--stale-hours 3.0`, `--stale-check-interval 300.0`, implemented in `agentteams._coord_stale_watchdog`) that sweeps active threads, provider sessions (`active-session.json` / `active-sessions.json`), and aging `new/`/`cur/` envelopes every 5 minutes, deduplicates unclaimed `coord-watchdog` bus reminders per `(team, target_id)`, prompts targets inactive ≥3 hours with the 4-step closeout checklist, and resets each pinged target's 3-hour clock in `0o600` `.stale-watchdog.json`.
- Logs wakeup/dispatch errors to `stderr` in daemon loop mode so failures (e.g. missing `ANTIGRAVITY_LS_ADDRESS`) are visible in `coord-daemon.err.log`.
