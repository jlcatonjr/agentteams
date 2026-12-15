# `agentteams.coord_dashboard`

First-party local web dashboard (`agentteams --coord-dashboard` / `python3 -m agentteams.coord_dashboard`) for `agentteams-coord`.

- `collect_snapshot(bus_dir=None, teams_file=None, *, now=None)` reads `~/.agentteams/teams.json`, `~/.agentteams/bus/<team>/{new,cur,done,dlq,quarantine}`, and the `coord_daemon` heartbeat, flagging queues with unclaimed `new/` messages older than `STALE_NEW_THRESHOLD_SECONDS` (`15m`) via `stale_new: True`.
- `render_html(snap, *, refresh_sec=15, server_url=None, csrf_token="")` renders the Fleet Queue Dashboard with clickable `TEAM` column buttons, a `STALE` badge for unclaimed `new/` queues older than 15 minutes, an optional allowlisted IDE override selector (`Auto (Active / Last Used)` + `IDE_REGISTRY`), and a per-session `X-Coord-CSRF` token.
- `focus_or_open_workspace(repo_path, *, bus_dir=None, ide_override=None)` (backed by `agentteams._ide_launcher`) resolves the target IDE from the immutable 10-IDE `IDE_REGISTRY` using two-tier resolution:
  1. **Tier (a):** Currently active running allowlisted IDE via OS window/app z-order skipping web browsers.
  2. **Tier (b):** Atomic `0600` `~/.agentteams/bus/.last-ide.json` MRU (`O_NOFOLLOW`, `fstat` UID/mode/4 KiB cap) -> read-only OS last-used metadata fallback -> first installed allowlisted IDE.
- `validate_focus_request(...)` validates `POST /api/focus` headers (`Host`, `Origin`, `X-Coord-CSRF` via `hmac.compare_digest`, `Content-Type: application/json`), canonical `os.path.realpath` fleet-repo equality, and allowlisted IDE overrides.
- `create_dashboard_server(...)` builds a loopback-only (`127.0.0.1` / `localhost`) HTTP server and returns `(httpd, csrf_token)`.
- `serve_dashboard(...)` stops any prior PID-tracked instance, starts the server on `http://127.0.0.1:8765/`, and opens it in the default browser unless `--coord-dashboard-no-open` is passed.
- `main(argv=None)` is the `python3 -m agentteams.coord_dashboard` CLI entry point.
