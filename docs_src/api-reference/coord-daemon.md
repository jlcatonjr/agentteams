# `agentteams.coord_daemon`

Tier B unattended Maildir wakeup daemon (`python3 -m agentteams.coord_daemon`).

- Polls teams registered in `0o600` `~/.agentteams/teams.json`.
- Enforces a configurable grace window (`DEFAULT_GRACE_SECONDS = 30.0`s) so open Tier A sessions claim first.
- Applies a `max_auto_turns = 3` loop guard with `dlq/` backoff and automatic loop-proof `dlq-bounce` sender notifications (`_coord_bus._maybe_enqueue_dlq_bounce`), writes a `0o600` heartbeat for `agentteams --coord-status`, and emits a user-level macOS `launchd` plist via `generate_launchd_plist(..., idle_wakeup=False, fallback_runner=None, stale_watchdog=True, execute=False)` (`--emit-launchd-plist`).
- Supports resilient native Antigravity idle-session wakeup (`--idle-wakeup`, `--wakeup-cooldown`) via `build_c4_wakeup_prompt(msg_id, team, *, to_agent="")`, `read_active_session`, and `dispatch_idle_session_wakeup(..., to_agent="", thread_key="", wakeup_retry_seconds=900.0, max_wakeup_attempts=3, workspace_root=None, fallback_runner=None, fallback_max_concurrent=2)` with:
  - Host-wide `0o600` `.agy-runtime.json` endpoint/CSRF resolution and `team-projects.json` `project_id` anchoring (`agentteams._coord_runtime`, auto-published from `coord_agy_hook` and `mcp_servers.coord`).
  - `0o600` `wakeups.json` bounded-retry deduplication, per-team cooldown, and exponential error backoff (`30s`–`900s`) preventing tight `http_status: 0` retry storms.
  - No headless fallback: `--fallback-runner` is accepted but ignored since 1.6.3 (`agentteams._coord_fallback_runner`), because the 1.6.2 version started unattended workers for unsigned messages. Restart a daemon that was started with it under 1.6.2 (see the changelog).
  - Priority/TTL/`not_before`-aware non-HOL selection across `new/`, and persistent task-owner thread routing via `_coord_threads` (`active-threads.json`).
- Includes an automatic cross-provider stale-session watchdog (`--stale-watchdog`, `--stale-triage`, `--stale-hours 3.0`, `--stale-check-interval 300.0`, implemented in `agentteams._coord_stale_watchdog`) supporting both legacy closeout reminders and the **3-Stage Durable-State Stale-Work Triage** pipeline:
  - **Stage 1 (`agentteams._coord_stale_triage`):** Zero-token deterministic inspection of `git` worktrees, optional open/conflicting PRs (`gh pr list`), and Maildir `new/`/`cur/` via `_coord_bus`; auto-retires stale `active-threads.json` entries with no pending bus messages, supports Antigravity `UpdateConversation(archived=true)` archiving, and writes `0o600` `.stale-digest.json`.
  - **Stage 2 (`agentteams._coord_stale_digest`, `agentteams.coord_dashboard`):** Serves ranked stalls via `GET /api/stale-digest`, renders the **Stale-Work Digest** panel in the fleet dashboard, and exports OPSEC-clean (`~/`) Markdown digests (`render_stale_digest_markdown`).
  - **Stage 3 (`agentteams._coord_stale_watchdog`):** Context-anchored targeted wakeups (`find_antigravity_transcript`, `build_context_anchored_stale_prompt`, `run_three_stage_stale_triage`) under a 12-hour per-item cooldown and Layer 1 / Layer 2 concurrency-capped dispatch.
- Logs wakeup/dispatch errors to `stderr` in daemon loop mode so failures (e.g. missing `ANTIGRAVITY_LS_ADDRESS`) are visible in `coord-daemon.err.log`.
