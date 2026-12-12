# `agentteams.coord_daemon`

Tier B unattended Maildir wakeup daemon (`python3 -m agentteams.coord_daemon`).

- Polls teams registered in `0o600` `~/.agentteams/teams.json`.
- Enforces a configurable grace window (`DEFAULT_GRACE_SECONDS = 30.0`s) so open Tier A sessions claim first.
- Applies a `max_auto_turns = 3` loop guard with `dlq/` backoff, writes a `0o600` heartbeat for `agentteams --coord-status` (it also records whether the daemon runs with `--idle-wakeup` and `--execute`, which collab-watch's `health` reads for `wake.responder: antigravity`), and emits a user-level macOS `launchd` plist via `--emit-launchd-plist`.
- Supports native Antigravity idle-session wakeup (`--idle-wakeup`, `--wakeup-cooldown`) via `build_c4_wakeup_prompt`, `read_active_session`, and `dispatch_idle_session_wakeup` with `0o600` `wakeups.json` deduplication and per-team cooldown.
