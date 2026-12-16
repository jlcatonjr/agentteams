# `agentteams.coord_daemon`

Tier B unattended Maildir wakeup daemon (`python3 -m agentteams.coord_daemon`).

- Polls teams registered in `0o600` `~/.agentteams/teams.json`.
- Enforces a configurable grace window (`DEFAULT_GRACE_SECONDS = 30.0`s) so open Tier A sessions claim first.
- Applies a `max_auto_turns = 3` loop guard with `dlq/` backoff and automatic loop-proof `dlq-bounce` sender notifications (`_coord_bus._maybe_enqueue_dlq_bounce`), writes a `0o600` heartbeat for `agentteams --coord-status`, and emits a user-level macOS `launchd` plist via `generate_launchd_plist(..., idle_wakeup=False, stale_watchdog=True, execute=False)` (`--emit-launchd-plist`).
- Supports native Antigravity idle-session wakeup (`--idle-wakeup`, `--wakeup-cooldown`) via `build_c4_wakeup_prompt(msg_id, team, *, to_agent="")`, `read_active_session`, and `dispatch_idle_session_wakeup(..., to_agent="", thread_key="")` with `0o600` `wakeups.json` deduplication, per-team cooldown, priority/TTL/`not_before`-aware non-HOL selection across `new/`, and persistent task-owner thread routing via `_coord_threads` (`active-threads.json` suppressing duplicate `CreateConversation` calls while a thread handler is active).
- Includes an automatic cross-provider stale-session watchdog (`--stale-watchdog`, `--stale-hours 3.0`, `--stale-check-interval 300.0`, implemented in `agentteams._coord_stale_watchdog`) that sweeps active threads, provider sessions (`active-session.json` / `active-sessions.json`), and aging `new/`/`cur/` envelopes every 5 minutes, prompts targets inactive ≥3 hours with the 4-step closeout checklist, and resets each pinged target's 3-hour clock in `0o600` `.stale-watchdog.json`.
- Logs wakeup/dispatch errors to `stderr` in daemon loop mode so failures (e.g. missing `ANTIGRAVITY_LS_ADDRESS`) are visible in `coord-daemon.err.log`.
