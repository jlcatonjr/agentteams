# `agentteams.coord_agy_hook`

First-party Antigravity turn-boundary hook (`python3 -m agentteams.coord_agy_hook`) for `agentteams-coord`.

- Uses unified multi-path `team_id` discovery (`.agentteams/brief.json` → `brief.json` → `.github/agents/_build-description.json`) without reading `.git/config`.
- Emits a visible advisory warning (`additionalContext`) when a descriptor exists without a valid `team_id` instead of silently returning `{}`.
