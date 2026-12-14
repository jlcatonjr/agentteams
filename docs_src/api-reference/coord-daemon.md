# `agentteams.coord_daemon`

Tier B unattended Maildir wakeup daemon (`python3 -m agentteams.coord_daemon`).

- Polls teams registered in `0o600` `~/.agentteams/teams.json`.
- Enforces a configurable grace window (`DEFAULT_GRACE_SECONDS = 30.0`s) so open Tier A sessions claim first.
- Applies a `max_auto_turns = 3` loop guard with `dlq/` backoff, writes a `0o600` heartbeat for `agentteams --coord-status`, and emits a user-level macOS `launchd` plist via `generate_launchd_plist(..., idle_wakeup=False, execute=False)` (`--emit-launchd-plist`).
- Supports native Antigravity idle-session wakeup (`--idle-wakeup`, `--wakeup-cooldown`) via `build_c4_wakeup_prompt(msg_id, team, *, to_agent="")`, `read_active_session`, and `dispatch_idle_session_wakeup(..., to_agent="")` with `0o600` `wakeups.json` deduplication, per-team cooldown, and non-HOL selection across `new/`.
- Logs wakeup/dispatch errors to `stderr` in daemon loop mode so failures (e.g. missing `ANTIGRAVITY_LS_ADDRESS`) are visible in `coord-daemon.err.log`.
