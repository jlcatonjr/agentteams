# `agentteams.coord_agy_hook`

First-party Antigravity turn-boundary hook (`python3 -m agentteams.coord_agy_hook`) for `agentteams-coord`.

- Uses unified multi-path `team_id` discovery (`.agentteams/brief.json` → `brief.json` → `.github/agents/_build-description.json`), falling back to a `0o600` `O_NOFOLLOW` reverse-lookup in `~/.agentteams/teams.json` without reading `.git/config`.
- Emits a visible advisory warning (`additionalContext`) when a descriptor exists without a valid `team_id` and no `teams.json` entry matches.
- `register_active_session(bus_dir, *, team, workspace_root, ...)` writes `0o600` `O_NOFOLLOW` `~/.agentteams/bus/<team>/active-session.json` (no secrets) so `coord_daemon --idle-wakeup` can detect active/idle Antigravity sessions.
