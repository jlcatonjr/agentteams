# `coord` — AgentTeamsModule

Structured file-backed cross-agent and cross-repository coordination CLI, append-only event log, atomic Maildir bus, and zero-token reactive watcher.

> *Source: `agentteams/coord.py`*

---

**Why it exists.** Heterogeneous agent harnesses (Antigravity, Claude Code, Codex, Copilot, Goose, Grok, WASM) running in separate sessions or repositories lack shared native IPC. Editing Markdown prose in place causes merge conflicts and requires repeated LLM polling turns. `coord` pairs YAML front matter with append-only `.events.jsonl` event logs, separates `active/` from `archive/<week>/`, provides a neutral `Maildir` bus under `~/.agentteams/bus/`, enforces fail-closed OPSEC `~/` path rules, and offers a zero-token Python watcher (`wait`).

## Command line

```bash
python -m agentteams.coord open --dir DIR --slug SLUG --from SENDER --to TARGET --title TITLE [--branch BRANCH] [--log-csv CSV]
python -m agentteams.coord reply PATH --from SENDER --summary TEXT [--status STATUS] [--commit SHA] [--auto-archive] [--log-csv CSV]
python -m agentteams.coord inbox [--dir DIR] [--team TEAM] [--bus-dir BUS] [--include-terminal] [--active-only]
python -m agentteams.coord status PATH
python -m agentteams.coord archive PATH [--dir DIR]
python -m agentteams.coord wait [--path PATH | --dir DIR --team TEAM] [--since-seq N] [--ignore-existing] [--after-ts ISO8601] [--timeout SEC]
python -m agentteams.coord enqueue --bus-dir BUS --from SENDER --to TARGET --subject SUBJ --body TEXT [--encryption-mode off|optional|required] [--allow-unsigned-insecure]
python -m agentteams.coord claim --bus-dir BUS --team TEAM [--encryption-mode off|optional|required]
python -m agentteams.coord ack --bus-dir BUS --team TEAM --id MSG_ID [--receipt-dir DIR] [--outcome STATUS] [--notify-sender | --no-notify-sender] [--reply-body TEXT] [--encryption-mode off|optional|required] [--allow-unsigned-insecure]
python -m agentteams.coord verify-authority PATH --workspace ROOT [--team TEAM] [--encryption-mode off|optional|required]
python -m agentteams.coord hook-check --team TEAM [--dir DIR] [--bus-dir BUS] [--workspace ROOT] [--agent AGENT] [--provider PROVIDER] [--json] [--format text|json|antigravity]
python -m agentteams.coord dispatch --team TEAM --workspace ROOT [--bus-dir BUS] [--runner-cmd auto|claude] [--execute] [--encryption-mode off|optional|required]
python -m agentteams.coord reclaim --bus-dir BUS --team TEAM [--max-attempts 3] [--encryption-mode off|optional|required] [--allow-unsigned-insecure]
python -m agentteams.coord keygen [--team TEAM | --teams-file PATH] [--keyring-dir DIR] [--kem x25519-mlkem768|ml-kem-1024] [--overwrite] [--status]
python -m agentteams.coord repair --dir DIR [--log-csv CSV]
python -m agentteams.coord backend-diff [--bus-dir BUS] [--team TEAM] [--json]
python -m agentteams.coord export-maildir [--bus-dir BUS] [--team TEAM] [--json]
```

`backend-diff` (also `agentteams --coord-backend-diff [--team-id TEAM] [--json]`) compares the Maildir bus with
its `bus.db` mirror by message id, state and every Protocol v2 field, read-only on both sides. It exits 0 when they
match, 1 when they differ (each differing id is named, as `missing-in-bus-db`, `missing-in-maildir` or `mismatch`
with the differing fields), and 2 when the comparison cannot run (for example under the `exclusive` profile). A
`done` message that `bus.db` no longer holds is counted as `purged_done`, not as a difference.

`export-maildir` (also `agentteams --coord-export-maildir [--team-id TEAM] [--json]`) is the rollback path from
`AGENTTEAMS_COORD_BACKEND=bus-db` (opt-in primary SQLite store; default remains `maildir`): stop `bus-db` processes,
run `export-maildir` to write all `new` and `cur` `bus.db` rows back to Maildir with encryption blocks unchanged, and
set `AGENTTEAMS_COORD_BACKEND=maildir`. Exits 0 on clean export, 1 on a live-bucket conflict, and 2 when refused (e.g.
under `exclusive` profile, C8). In mixed-peer setups where a `maildir` peer enqueues into `<bus_dir>/<team>/new/`
while a `bus-db` peer already holds rows in `bus.db`, the `maildir` peer writes a Maildir-only `pending` count with an
incremented `seq`; turn-boundary hooks still see the union of both stores via `seq` advancement, and the next `bus-db`
daemon `drain_tick` drains the peer file into `bus.db` and restores the combined watermark count.

## Public API

### `coordination_placeholders(description)`

Return auto-resolved `COORDINATION_*` template placeholders (`COORDINATION_DIR`, `COORDINATION_QUEUE_MODE`, `COORDINATION_POLL_SECONDS`, `COORDINATION_MAX_POLLS`, `COORDINATION_BUS_DIR`, `COORDINATION_EVENT_FORMAT`) from a normalized project description.

### `validate_opsec_text(*texts)`

Return OPSEC violation descriptions if any text embeds an absolute local home-directory prefix (`/Users/...`, `/home/...`, `C:\Users\...`). Write commands reject any non-empty violation list fail-closed.

### `parse_handoff(path)`

Parse YAML front matter from a structured handoff file, falling back cleanly to legacy bilateral Markdown metadata headers (`- **From:**`, `- **To:**`, `- **Status:**`).

### `open_handoff(coord_dir, *, slug, sender, recipient, title, target_branch="", context="", plan="", acceptance="", date=None, log_csv=None, directive_id="", encryption=None)`

Create `<coord_dir>/active/<week>-<slug>.md` with YAML front matter, C-4 Notice, and an initial `seq=1` entry in `<week>-<slug>.events.jsonl`, optionally appending to `adjacent-repos-coordination-log.csv` and encrypting the body/event when `encryption` enables `encrypt_handoff_body` / `encrypt_events`.

### `reply_handoff(handoff_path, *, sender, summary, status=None, branch="", commit="", artifacts=None, auto_archive=False, log_csv=None, encryption=None)`

Append an immutable event row to `.events.jsonl` (encrypting its summary when `encryption` enables `encrypt_events`), atomically update `status` and `updated_at` in YAML front matter via `replace_no_follow`, optionally sync `adjacent-repos-coordination-log.csv`, and archive on terminal status when `auto_archive=True`.

### `read_events(handoff_path, *, parsed=None, keyring_dir=None, team=None, mode="off")`

Return all parsed JSONL event dicts for `handoff_path` in sequence order, decrypting encrypted records (and attaching the Constitutional C-4 notice) when `keyring_dir` and `team` are supplied.

### `decrypt_handoff_body(handoff_path, *, keyring_dir, team, mode="optional")`

Decrypt an encrypted bilateral handoff Markdown body using RFC 9180 PQ-HPKE (and verify its detached `ML-DSA-87` signature when present or under `mode="required"`), returning plaintext alongside the Constitutional C-4 inert-data notice.

### `handoff_status(handoff_path)`

Return current metadata, `terminal` boolean, `last_seq`, `latest_event`, and `sha256` digest for `handoff_path`.

### `list_inbox(coord_dir=None, *, team=None, include_terminal=False, bus_dir=None, active_only=False, agent=None)`

Return active handoffs from `<coord_dir>/active/` and (unless `active_only=True`) flat `<coord_dir>/` plus Maildir `new/` messages from `bus_dir`, filtered by `team` and excluding terminal statuses by default.

### `archive_handoff(handoff_path, coord_dir=None)`

Move a terminal handoff (`blocked`, `resolved-pending-merge`, or `closed`) and its sibling `.events.jsonl` into `<coord_dir>/archive/<week>/` with directory fsync.

### `archive_legacy_terminal_handoffs(coord_dir)`

Move terminal flat legacy `*.md` handoffs (and any sibling `.events.jsonl` or `-reply.md` files) from `<coord_dir>/` into `<coord_dir>/archive/legacy/` with directory fsync, returning the list of archived handoff IDs.

### `repair_handoff(coord_dir, *, log_csv=None)`

Reconcile stale `.md` front-matter projections against the latest `.events.jsonl` WAL entry and reunite split archive pairs after a partial crash.

### `sync_coordination_log(log_csv, *, adjacent_repo, direction, outcome, handoff_id, date=None, dedupe=False)`

Append a normalized coordination row to `adjacent-repos-coordination-log.csv` after OPSEC validation (skipping consecutive duplicate outcomes when `dedupe=True`).

### `enqueue_message(bus_dir, *, recipient, sender, subject, body, handoff_id="", status="open", directive_id="", idempotency_key="", encryption=None, artifacts=None, to_agent="", from_agent="", in_reply_to="", is_ack_reply=False)`

Write and fsync a `0o600` JSON envelope in `<bus_dir>/<recipient>/tmp/`, deduplicating in $O(1)$ via `.idem/<sha256(key)>` markers on `idempotency_key`, optionally attaching validated `artifacts` (`[{"path": "~/...", "sha256": "<64-hex>"}]`), optionally encrypting `subject`/`body` with RFC 9180 PQ-HPKE + `ML-DSA-87` when `encryption` enables `encrypt_bus`, and atomically publish it to `new/` via `os.replace()` + directory fsync. `to_agent` / `from_agent` address one agent within a team. `in_reply_to` names the message this one answers, and `is_ack_reply` marks the automatic completion reply that `ack_message` writes; `_coord_bus.is_ack_reply_envelope(envelope)` recognises such a reply by that flag or by its `ack-reply:` idempotency key.

### `decrypt_envelope(envelope, *, keyring_dir, team, mode="optional", pinned_team=None)`

Decrypt an encrypted Maildir or `bus.db` bus envelope (`enc_version` 1, 2, or 3 — supporting dual-party sender/receiver decryption on `v3`), verify canonical header binding and optional/required `ML-DSA-87` sender signatures, and return decrypted `subject`/`body` with the Constitutional C-4 inert-data notice.

### `claim_message(bus_dir, *, team, lease_seconds=300, agent=None)`

Atomically claim the highest-priority eligible envelope from `<bus_dir>/<team>/new/` into `cur/` via `os.replace()` and record `claimed_at`, `lease_seconds`, and `attempt` (with `_coord_bus.claim_message` also accepting `claimed_by_agent`, `instance_id`, and `now` for two-level `claimed_by` ownership metadata).

A message that can never be rewritten is moved to `quarantine/` and the claim goes on to the next one: a file that is not a JSON object, is nested too deeply, holds text UTF-8 cannot encode, or has a name too long for the temporary file a rewrite needs (over 241 characters on most file systems). If its sender can be read, that team gets one `dlq-bounce` naming `quarantine/`; otherwise the log line is the only record. A `dlq-bounce`, an ack reply, a self-sent message and a non-routable sender are never answered. Any other failure, such as a full disk, returns the message to `new/` and raises. The TTL sweep in `reclaim_expired` treats an expired message it cannot rewrite the same way.

### `reclaim_expired(bus_dir, *, team, max_attempts=3, now=None, encryption=None)`

Return expired `cur/` leases to `new/` for retry, or stamp `dlq_reason` and move them to `dlq/` once `attempt >= max_attempts` (emitting a loop-proof, optionally encrypted `dlq-bounce` except for non-routable system senders such as `coord-watchdog`).

### `ack_message(bus_dir, *, team, msg_id, receipt_dir=None, outcome="closed", notify_sender=None, reply_body="", encryption=None)`

Move a claimed message from `cur/` to `done/` (with `_coord_bus.ack_message` also accepting `encryption`, `agent`, `instance_id`, and `force` to verify `claimed_by` lease ownership) and optionally emit a durable Markdown receipt under `<receipt_dir>/archive/<week>/`. CLI flags: `--notify-sender` / `--no-notify-sender`, `--reply-body`. The completion reply is described under **Completion reply** below. It swaps `from_agent`/`to_agent` and `from_instance`/`to_instance`, so it reaches the agent that sent the task, and `dlq-bounce` messages and non-routable system senders such as `coord-watchdog` are never answered. A reply that cannot be sent does not fail the ack: `reply.notified` is false and `reply.reason` says why, and the sender has to be told another way. A failed receipt write raises after the message is already in `done/`.

**Completion reply.** With `notify_sender=None` (the default), an ack whose `outcome` is `resolved-pending-merge`, `closed` or `blocked` also enqueues a `0600` reply to the sending team's `new/`. `notify_sender=True` replies for any outcome and `notify_sender=False` never replies. The reply carries the original `handoff_id`, `in_reply_to` (the acked message id), `is_ack_reply: true`, `status` set to the outcome, the subject `Re: [<outcome>] <original subject>` (300 characters at most) and `reply_body`, or a structured default when that is empty. It is written before the envelope leaves `cur/`, under the idempotency key `ack-reply:<msg_id>:<outcome>`, so an ack that fails after sending it can be retried without a duplicate. No reply is sent for an envelope that is itself an ack reply (which is what stops two teams answering each other for ever), for a message the team sent to itself, or for one with no valid sender. The returned dict gains `reply` (`notified`, `to`, `id`, `reason`). The MCP `coord_ack` tool takes the same `notify_sender` and `reply_body` arguments and will not reply to a sender outside `--allowed-teams`. A reply is Tier-6 inert data to its recipient, like every envelope.

### Two-Level Agent Identity (`agentteams._coord_identity` & `agentteams.mcp_servers.coord`)

`agentteams.mcp_servers.coord` accepts `--agent <slug>` (or `AGENTTEAMS_AGENT_ID`) and resolves a per-session `instance_id` (from `ANTIGRAVITY_CONVERSATION_ID`, `CLAUDE_SESSION_ID`, `CODEX_SESSION_ID`, `COPILOT_SESSION_ID`, `GOOSE_SESSION_ID`, `AGENTTEAMS_INSTANCE_ID`, or a process-scoped `inst-<uuid8>`). Every MCP `coord_enqueue` defaults `from_agent` to `pinned_agent` or `DEFAULT_AGENT_ROLE` (`"orchestrator"`) alongside `from_instance`; `coord_claim` stamps `claimed_by` (`agent` + `instance_id`); `coord_inbox` and `coord_claim` return the resolved `agent` and `instance_id`; `coord_renew_lease`, `coord_nack`, and `coord_ack` verify claim ownership unless `force=True`: the same `instance_id` owns the claim whatever agent it was claimed for, another instance is refused, and agents are compared only when an instance id is missing.

### `wait_for_change(*, handoff_path=None, coord_dir=None, bus_dir=None, team=None, since_seq=None, since_sha256=None, timeout_seconds=120.0, poll_interval=0.25, ignore_existing=False, after_ts=None)`

Block locally in Python (0 LLM tokens while idle) until `handoff_path` advances past `since_seq` / `since_sha256` / enters a terminal status, or an inbox/bus item arrives. Pass `ignore_existing=True` (CLI `--ignore-existing`) to skip items already in `new/` when `wait` starts, and `after_ts` (CLI `--after-ts <ISO8601>`) to filter out bus messages with `ts <= after_ts`. Returns `{"changed": False, "timeout": True}` on timeout.

**Kernel wake (macOS).** Where `select.kqueue` exists, a bus wait registers `EVFILT_VNODE` on the team's `new/`
folder, the notify folder and the team's watermark before each check, so an enqueue wakes it at once instead of at
the next poll. When every one of those paths registered and the wait watches the bus only, it re-checks every 5 s
as a safety net; otherwise it still re-checks every `poll_interval`. Every descriptor and the kqueue are closed after
each round. Linux and every other platform keep the `poll_interval` poll (operator decision, no inotify).

### `verify_handoff_authority(source, workspace_root, *, key=None, keyring_dir=None, encryption_mode="off", reading_team=None)`

Verify whether a handoff file or Maildir envelope carries a valid signed management directive (`directive_id`) against `references/management-directives.log.csv` and `references/authorized-managers.txt` (fail-closed to `tier-6-inert`). The whole ledger's header and hash chain must be intact, and the id must occur exactly once. A verified result also carries `manager_team`, `managed_team`, `task_scope` and `uses_left`.

A directive id is not secret, so any sender can attach one. With `reading_team`, the directive must also name that team as its managed team, and the message's `from` must be its manager team; otherwise the result is `authorized: False` with the reason. `hook_check`, `dispatch_next`, the daemon, the receiver gates and the `agentteams-coord` MCP tools always pass it. Without it the result is team-agnostic: the directive is valid in this workspace, which does not mean it directs the team reading it. The `verify-authority` command uses `--team`, else the `team_id` found in `--workspace`, and prints the team it checked as `reading_team` (`null` when it found none, so the result is team-agnostic). On an envelope without a verified signature, `from` itself is not authenticated.

### `hook_check(coord_dir, *, team, bus_dir=None, workspace_root=None, agent=None, provider="", record_seen=False, encryption_mode=None)`

Fail-open turn-boundary inbox check for `SessionStart` / `UserPromptSubmit` hooks; emits an empty notice (`""`) when the inbox is empty, optionally filters by `agent` (or `AGENTTEAMS_AGENT_ID`), and records a cross-provider session heartbeat in `active-sessions.json` when `provider` (or a host session env var) is present. It only reads the inbox. Called with `record_seen=True` (the `hook-check` command does this), an empty result also writes the `<team>.hook-seen` stamp described below; a stamp failure is logged and changes nothing.

#### Notify watermark and the hook guard

Each bus has one notify folder, `<bus_dir>/.notify/` (by default `~/.agentteams/bus/.notify/`, `0700`; the leading
dot keeps it out of every team listing). It holds, per team:

- `<team>.json`, the watermark: one line, `{"pending":N,"seq":N}`, in that key order. It carries
  counts only, never a message id or subject (C2). Every backend rewrites it after every enqueue, claim, ack (for
  the acking team and the reply's recipient), nack, expire, reclaim and quarantine, always after the Maildir rename
  or the `bus.db` commit; in `dual` mode, after the `bus.db` mirror has committed too. Each store counts its own
  `new/`; in `maildir` and `dual` modes the Maildir writer never opens `bus.db`. Only when `bus.db` is the primary
  store (`bus-db`, not selectable yet) is `pending` one combined count, the distinct ids waiting in Maildir `new/` or
  in `bus.db`, so a peer's delivery that is not drained yet keeps it above 0. `seq` grows on every write. If a rewrite fails, the operation still succeeds and the old watermark is deleted, so hooks fall
  back to the full check.
- `<team>.hook-seen`: the `seq` the last `hook-check` that found nothing pending had read before it started.

Both files are written by one hardened writer, `agentteams._bus_db.write_notify_file` (C3 ancestor walk, `O_EXCL |
O_NOFOLLOW` temp file at `0600`). `agentteams/_coord_notify.py` holds the helpers (`notify_dir_for`,
`read_watermark`, `refresh_maildir_watermark`, `mark_hook_seen`, `VnodeWatch`).

Every generated coordination hook (the Claude, Copilot, Codex and Antigravity examples, and the hooks
`agentteams --enable-coord` installs) starts with a POSIX-sh guard. It exits with no output, without starting
Python, only when the watermark says `pending` is 0, its `seq` matches the stamp, and nothing in the coordination
folder or the team's `new/` folder is newer than the stamp. A missing or invalid watermark, a missing stamp, a
changed `seq` or any newer file runs the full `hook-check`, as before. The guard watches the coordination folder
resolved when the hook was generated; re-run `--enable-coord` after changing `coordination_dir`. The Antigravity
`coord_agy_hook` module is unchanged: it registers the active session on every turn, so it always runs.

### `dispatch_next(bus_dir, *, team, workspace_root, runner_cmd=None, dry_run=True, require_directive=True, quarantine_unsigned=True, key=None, msg_path=None, encryption_mode=None, keyring_dir=None, max_concurrent=None)`

Peek (when `dry_run=True`) at or process the oldest Maildir `new/` message; refuses unverified messages fail-closed when `require_directive=True`. `runner_cmd` takes one preset name, `["auto"]` or `["claude"]`, never a command line (`ValueError`).

With a runner, the message goes to the same supervised worker as the daemon's
[`--fallback-runner`](coord-daemon.md): read-only, time-limited, one per team and `max_concurrent` in all (default 2).
Each start spends one of the directive's `max_uses`. `dispatched` is then true once the worker has started (`pid`), not
when it has finished: its supervisor later sends the answer to the manager, or gives the message back. A runner needs a
verified directive even with `require_directive=False` (`--allow-unverified`). When no worker starts, `reason` is
`runner-unavailable`, `runner-refused`, `runner-error`, `worker-busy` or `concurrency-cap`, and `detail` says more.

### `main(argv=None)`

CLI entrypoint returning exit code `0` on success, `1` on validation/OPSEC/file error, `2` on `wait` timeout, or `3` when `dispatch` refuses an unverified message.

---

## First-Party MCP Server (`agentteams/mcp_servers/coord.py`)

> *Source: `agentteams/mcp_servers/coord.py` — served via `agentteams --serve-mcp coord` (bus-write opt-in) or `agentteams --serve-mcp coord-read` (strictly read-only).*

### `CoordServerConfig(*, bus_dir=None, pinned_team=None, pinned_agent=None, instance_id=None, multi_team=False, allowed_teams=None, team_roots=None, read_only=False, exclusive_profile=False, allow_peer_pointers=False, peer_base_dir=None, home_dir=None, encryption_mode=None, allow_multi_team_decrypt=False, allow_unsigned_insecure=False)`

Immutable launch-time policy object binding Maildir `bus_dir`, pinned or allowlisted team identity, read-only mode, and optional SHA-256-pinned peer pointer confinement.

### `dispatch_tool(name, arguments, root, cfg)`

Validate arguments against the tool allowlist, enforce `--read-only` and team pinning, and execute one `coord_*` MCP tool (`coord_inbox`, `coord_wait`, `coord_verify_authority`, `coord_read_pointer`, `coord_thread_status`, `coord_list_sessions`, `coord_enqueue`, `coord_claim`, `coord_renew_lease`, `coord_nack`, `coord_ack`, `coord_reclaim`). `coord_list_sessions` is read-only and returns live session metadata (`team`, `agent`, `instance_id`, `conversation_id`, `provider`, `role`, `run_state`, `routable_gui`, `last_activity_ts`) from hardened `0o600` `active-sessions.json` files for canonical `teams.json` slugs (`content_authority: "tier-6-inert"`), omitting all host paths, ports, and CSRF tokens.

### `call(name, arguments, root)`

Module-level tool handler for `agentteams --serve-mcp coord`, reading `AGENTTEAMS_COORD_*` environment variables into a `CoordServerConfig`.

#### Storage backend (`AGENTTEAMS_COORD_BACKEND`)

Every tool reaches the bus through the storage seam in `agentteams/_coord_backend.py`. The backend is chosen by
`AGENTTEAMS_COORD_BACKEND=maildir|dual|bus-db`; the default is `maildir`.

- `dual` (`agentteams/_coord_dual.py`) keeps Maildir the source of truth. Every write (enqueue, claim, ack and its
  reply, nack, renew, expire, reclaim, dead-letter bounces, quarantine) goes to Maildir first; the resulting state of
  each envelope is then mirrored to `bus.db` beside the bus (`~/.agentteams/bus.db`). All reads come from Maildir. A
  mirror failure is logged and counted and never fails the Maildir operation, and the next mirror of the same id
  repairs it. On the mirror path an envelope the bound team wrote must carry it as `from` and one it received must
  carry it as `to` (C1), and the `bus.db` folder's ancestors are checked up to `$HOME` (C3). The daemon's reclaim
  tick also purges old `done` rows from `bus.db`. Rollback: set `AGENTTEAMS_COORD_BACKEND=maildir` and delete `bus.db`.
- `bus-db` is **built but not selectable yet**: selecting it is refused with a `BackendNotEnabledError` that says
  why. Several daemon and fleet readers still list Maildir directly and would not see `bus.db` messages, and a
  later release (PR-5c) routes them through the seam before turning it on: the daemon's `--runner` dispatch, its
  idle-session wake-ups, its turn-count dead-letter, the fleet status, the dashboard and the stale-session
  watchdog. No variable or flag bypasses the refusal. What follows describes the built backend, as it will behave
  once it can be selected.

  `bus-db` (`agentteams/_coord_busdb_backend.py`) makes `bus.db` beside the bus the primary store. Every
  tool works as with Maildir: the same arguments, the same envelopes and the same owner checks (ack, renew and nack
  refuse another instance's claim; ack checks before any reply is sent). With an encryption configuration whose
  `encrypt_bus` is on, `enqueue` and the ack reply encrypt the subject and body before anything is stored, so
  `bus.db` holds only ciphertext for them (C6). Path-shaped results (`coord_wait`'s `oldest_id`, the inbox) use the
  path the message would have in Maildir; only its name (the id) is meaningful. `quarantine` writes the envelope to
  Maildir `quarantine/` and then deletes the row. Messages that peers still running `maildir` deliver to the team's
  Maildir `new/` are moved into `bus.db` by the coordination daemon (`coord_daemon --execute`) on its first tick and
  every tick after, with every field (`attempt` included); a crash between the commit and the file move, or two
  daemons draining at once, stores each message once. The drained file goes to `done/`. The inbox and `hook-check`
  list both the `bus.db` rows and any delivery not yet drained. The daemon also reclaims, expires and purges
  `bus.db`, and its headless worker (`--fallback-runner`) claims and answers signed directive messages from `bus.db`
  (a row's arrival time is its `ts`). With the `maildir` or `dual` backend the daemon does none of this: it drains
  nothing and creates no `bus.db`.

The sender of every envelope is the server's bound team, never a tool argument (C1). Under the `exclusive` profile
(`AGENTTEAMS_COORD_EXCLUSIVE=1`) there is no `bus.db` (C8): `dual` and `bus-db` are refused, and `open_bus_db`
itself refuses. `bus-db` is POSIX only (C9).

`bus.db` is shared by every team on the host, but the backend is chosen per process: once `bus-db` can be
selected, every process of the teams that use it (MCP servers, hooks, CLI and the daemon) must set it, because a
team still on `maildir` does not see what a `bus-db` sender stores for it until it switches too.

The rollback from `bus-db` is built too (`agentteams._bus_db_transfer.export_maildir`: every pending and claimed
`bus.db` message is written back to Maildir `new/` or `cur/`, ciphertext unchanged, and a second run changes
nothing), but it has no command yet; its command arrives with PR-5c. Until then no `bus.db` can be the primary store,
so there is nothing to roll back, and a `dual` mirror is not something to export: there Maildir is authoritative, and
the export would overwrite a Maildir file that differs from the mirror with the mirror's copy. The rollback from
`dual` is unchanged (above).

### `call_read_only(name, arguments, root)`

Module-level tool handler for `agentteams --serve-mcp coord-read`, forcing `read_only=True` so all write tools are refused.

### `serve_stdio(cfg, *, root=None, stdin=None, stdout=None)`

Serve `agentteams-coord` or `agentteams-coord-read` over newline-delimited JSON-RPC 2.0 stdio using `agentteams.mcp_servers._stdio.serve`.

### `run_mcp_server(root, *, read_only=False)`

Entrypoint invoked by `agentteams.mcp_servers.run_server()` for `coord` and `coord-read`, constructing `CoordServerConfig` from environment variables and launching `serve_stdio()`.

## Antigravity live MCP config (`agentteams --enable-coord`)

`agentteams/cli/enable_coord.py` merges a live team-namespaced `agentteams-coord-<team_id>` server into Antigravity's workspace MCP config,
`.agents/mcp_config.json` (and removes any legacy generic `agentteams-coord` key to prevent multi-workspace key collisions), for each repository that already has an `.agents/` directory (or on an Antigravity host unless `--no-antigravity` is passed).
The location is the workspace path the Antigravity adapter lists (`FORMAT_SPECS["antigravity"]`) and names in its
runtime notes; the global `~/.gemini/config/mcp_config.json` is not written.

### `antigravity_coord_mcp_entry(team_id, *, allow_peer_pointers=False, encryption_mode=None)`

Returns the entry: the launch command of `agentteams/templates/mcp/agentteams-coord.json`
(`agentteams --serve-mcp coord`) plus `--project .` and `env.AGENTTEAMS_COORD_TEAM` (plus optional
`AGENTTEAMS_COORD_ALLOW_POINTERS=1` and `AGENTTEAMS_COORD_ENCRYPTION`), the same shape as the inert
`.agents/mcp_config.agentteams.json` example. It holds no interpreter path, home path or secret. Raises
`ValueError` for an invalid team slug or encryption mode.

The merge keeps other servers and keys, writes only when the entry differs, refuses a symlinked `.agents/` or
config file, and writes nothing under `--dry-run`. The per-repo report carries it as `antigravity_mcp`. A
standalone Antigravity plugin bundle is deferred.
