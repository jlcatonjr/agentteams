# `agentteams.coord_dashboard`

First-party local web dashboard (`agentteams --coord-dashboard` / `python3 -m agentteams.coord_dashboard`) for `agentteams-coord`.

- `collect_snapshot` reads `~/.agentteams/teams.json`, `~/.agentteams/bus/<team>/{new,cur,done,dlq,quarantine}`, and the `coord_daemon` heartbeat.
- `render_html` renders the Fleet Queue Dashboard with clickable `TEAM` column buttons, an optional allowlisted IDE override selector (`Auto (Active / Last Used)` + `IDE_REGISTRY`), and a per-session `X-Coord-CSRF` token.
- `focus_or_open_workspace` (backed by `agentteams._ide_launcher`) resolves the target IDE from the immutable 10-IDE `IDE_REGISTRY` using two-tier resolution:
  1. **Tier (a):** Currently active running allowlisted IDE via OS window/app z-order skipping web browsers.
  2. **Tier (b):** Atomic `0600` `~/.agentteams/bus/.last-ide.json` MRU (`O_NOFOLLOW`, `fstat` UID/mode/4 KiB cap) -> read-only OS last-used metadata fallback -> first installed allowlisted IDE.
- `POST /api/focus` binds loopback only (`127.0.0.1` / `localhost`) and enforces `Host`, `Origin`, `X-Coord-CSRF` (`hmac.compare_digest`), `Content-Type: application/json`, canonical `os.path.realpath` fleet-repo equality, and allowlisted IDE slugs.
- `serve_dashboard` runs the local HTTP server (`http://127.0.0.1:8765/`) and opens it in the default browser unless `--coord-dashboard-no-open` is passed.
