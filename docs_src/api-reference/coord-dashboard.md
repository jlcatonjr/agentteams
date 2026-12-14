# `agentteams.coord_dashboard`

First-party local web dashboard (`agentteams --coord-dashboard` / `python3 -m agentteams.coord_dashboard`) for `agentteams-coord`.

- `collect_snapshot(bus_dir=None, teams_file=None, *, stale_after_seconds=900.0)` reads `~/.agentteams/teams.json`, `~/.agentteams/bus/<team>/{new,cur,done,dlq,quarantine}`, and the `coord_daemon` heartbeat. A team whose oldest unclaimed `new/` envelope is older than `stale_after_seconds` (`DEFAULT_STALE_SECONDS`, 15 minutes; `0` disables) gets `stale: true`, and `totals["stale"]` counts such teams. The age comes from the enqueue time in the message id, so a lease that expired and was reclaimed does not make an old message look fresh; the file mtime is the fallback. The page shows a red `STALE` badge beside the age and a `STALE: n` count in the header. `python3 -m agentteams.coord_dashboard --stale-minutes N` sets the threshold.
- `render_html(snap, *, refresh_sec=15, server_url=None, csrf_token="")` renders the Fleet Queue Dashboard with clickable `TEAM` column buttons, an optional allowlisted IDE override selector (`Auto (Active / Last Used)` + `IDE_REGISTRY`), and a per-session `X-Coord-CSRF` token.
- `focus_or_open_workspace(repo_path, *, bus_dir=None, ide_override=None)` (backed by `agentteams._ide_launcher`) resolves the target IDE from the immutable 10-IDE `IDE_REGISTRY` using two-tier resolution:
  1. **Tier (a):** Currently active running allowlisted IDE via OS window/app z-order skipping web browsers. On macOS the probe is `lsappinfo visibleProcessList` (front-to-back order); `lsappinfo list`, which is in launch order, is used only when that returns nothing.
  2. **Tier (b):** Atomic `0600` `~/.agentteams/bus/.last-ide.json` MRU (`O_NOFOLLOW`, `fstat` UID/mode/4 KiB cap) -> read-only OS last-used metadata fallback -> first installed allowlisted IDE.
- `validate_focus_request(...)` validates `POST /api/focus` headers (`Host`, `Origin`, `X-Coord-CSRF` via `hmac.compare_digest`, `Content-Type: application/json`), canonical `os.path.realpath` fleet-repo equality, and allowlisted IDE overrides.
- `create_dashboard_server(...)` builds a loopback-only (`127.0.0.1` / `localhost`) HTTP server and returns `(httpd, csrf_token)`.
- `serve_dashboard(...)` stops any prior PID-tracked instance, starts the server on `http://127.0.0.1:8765/`, and opens it in the default browser unless `--coord-dashboard-no-open` is passed.
- `main(argv=None)` is the `python3 -m agentteams.coord_dashboard` CLI entry point.
