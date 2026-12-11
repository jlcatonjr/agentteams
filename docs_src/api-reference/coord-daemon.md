# `agentteams.coord_daemon`

Tier B unattended Maildir wakeup daemon (`python3 -m agentteams.coord_daemon`).

- Polls teams registered in `0o600` `~/.agentteams/teams.json`.
- Enforces a configurable grace window (default `15.0`s) so open Tier A sessions claim first.
- Applies a `max_auto_turns = 3` loop guard with `dlq/` backoff, writes a `0o600` heartbeat for `agentteams --coord-status`, and emits a user-level macOS `launchd` plist via `--emit-launchd-plist`.
- By default (`quarantine_unsigned=False`), leaves unsigned Tier-6 peer envelopes (no `directive_id`) untouched in `new/` for attended Tier-A sessions while still quarantining invalid/forged `directive_id` envelopes; pass `--quarantine-unsigned` to quarantine all unsigned envelopes.
