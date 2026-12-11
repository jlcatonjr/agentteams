# `agentteams.coord_dashboard`

First-party local web dashboard (`agentteams --coord-dashboard` / `python3 -m agentteams.coord_dashboard`) for `agentteams-coord`.

- `collect_snapshot` reads `~/.agentteams/teams.json`, `~/.agentteams/bus/<team>/{new,cur,done,dlq,quarantine}`, and the `coord_daemon` heartbeat.
- `render_html` renders the Fleet Queue Dashboard with clickable `TEAM` column buttons (invoking `POST /api/focus`) and no extra workspace column.
- `focus_or_open_workspace` focuses an open Antigravity or VS Code window by exact workspace-segment title matching, falling back to `code <repo_path>`.
- `serve_dashboard` runs the local HTTP server (`http://127.0.0.1:8765/`) and opens it in the default browser unless `--coord-dashboard-no-open` is passed.
