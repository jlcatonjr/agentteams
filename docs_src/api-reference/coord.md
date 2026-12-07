# `coord` — AgentTeamsModule

Structured file-backed cross-agent and cross-repository coordination CLI, append-only event log, atomic Maildir bus, and zero-token reactive watcher.

> *Source: `agentteams/coord.py`*

---

**Why it exists.** Heterogeneous agent harnesses (Antigravity, Claude Code, Codex, Copilot, Goose, Grok, WASM) running in separate sessions or repositories lack shared native IPC. Editing Markdown prose in place causes merge conflicts and requires repeated LLM polling turns. `coord` pairs YAML front matter with append-only `.events.jsonl` event logs, separates `active/` from `archive/<week>/`, provides a neutral `Maildir` bus under `~/.agentteams/bus/`, enforces fail-closed OPSEC `~/` path rules, and offers a zero-token Python watcher (`wait`).

## Command line

```bash
python -m agentteams.coord open --dir DIR --slug SLUG --from SENDER --to TARGET --title TITLE [--branch BRANCH] [--log-csv CSV]
python -m agentteams.coord reply PATH --from SENDER --summary TEXT [--status STATUS] [--commit SHA] [--auto-archive] [--log-csv CSV]
python -m agentteams.coord inbox [--dir DIR] [--team TEAM] [--bus-dir BUS] [--include-terminal]
python -m agentteams.coord status PATH
python -m agentteams.coord archive PATH [--dir DIR]
python -m agentteams.coord wait [--path PATH | --dir DIR --team TEAM] [--since-seq N] [--timeout SEC]
python -m agentteams.coord enqueue --bus-dir BUS --from SENDER --to TARGET --subject SUBJ --body TEXT
python -m agentteams.coord claim --bus-dir BUS --team TEAM
python -m agentteams.coord ack --bus-dir BUS --team TEAM --id MSG_ID [--receipt-dir DIR] [--outcome STATUS]
python -m agentteams.coord verify-authority PATH --workspace ROOT
python -m agentteams.coord hook-check --team TEAM [--dir DIR] [--bus-dir BUS] [--workspace ROOT] [--json]
python -m agentteams.coord dispatch --team TEAM --workspace ROOT [--bus-dir BUS] [--runner-cmd CMD ...] [--execute]
python -m agentteams.coord reclaim --bus-dir BUS --team TEAM [--max-attempts 3]
python -m agentteams.coord repair --dir DIR [--log-csv CSV]
```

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

### `read_events(handoff_path, *, keyring_dir=None, team=None, mode="off")`

Return all parsed JSONL event dicts for `handoff_path` in sequence order, decrypting encrypted records (and attaching the Constitutional C-4 notice) when `keyring_dir` and `team` are supplied.

### `decrypt_handoff_body(handoff_path, *, keyring_dir, team, mode="optional")`

Decrypt an encrypted bilateral handoff Markdown body using RFC 9180 PQ-HPKE (and verify its detached `ML-DSA-87` signature when present or under `mode="required"`), returning plaintext alongside the Constitutional C-4 inert-data notice.

### `handoff_status(handoff_path)`

Return current metadata, `terminal` boolean, `last_seq`, `latest_event`, and `sha256` digest for `handoff_path`.

### `list_inbox(coord_dir=None, *, team=None, include_terminal=False, bus_dir=None)`

Return active handoffs from `<coord_dir>/active/` and flat `<coord_dir>/` (plus Maildir `new/` messages from `bus_dir`), filtered by `team` and excluding terminal statuses by default.

### `archive_handoff(handoff_path, coord_dir=None)`

Move a terminal handoff (`blocked`, `resolved-pending-merge`, or `closed`) and its sibling `.events.jsonl` into `<coord_dir>/archive/<week>/` with directory fsync.

### `repair_handoff(coord_dir, *, log_csv=None)`

Reconcile stale `.md` front-matter projections against the latest `.events.jsonl` WAL entry and reunite split archive pairs after a partial crash.

### `sync_coordination_log(log_csv, *, adjacent_repo, direction, outcome, handoff_id, date=None, dedupe=False)`

Append a normalized coordination row to `adjacent-repos-coordination-log.csv` after OPSEC validation (skipping consecutive duplicate outcomes when `dedupe=True`).

### `enqueue_message(bus_dir, *, recipient, sender, subject, body, handoff_id="", status="open", directive_id="", idempotency_key="", encryption=None)`

Write and fsync a `0o600` JSON envelope in `<bus_dir>/<recipient>/tmp/`, deduplicating on `idempotency_key`, optionally encrypting `subject`/`body` with RFC 9180 PQ-HPKE + `ML-DSA-87` when `encryption` enables `encrypt_bus`, and atomically publish it to `new/` via `os.replace()` + directory fsync.

### `decrypt_envelope(envelope, *, keyring_dir, team, mode="optional")`

Decrypt an encrypted Maildir bus envelope, verify canonical header binding and optional/required `ML-DSA-87` sender signatures, and return decrypted `subject`/`body` with the Constitutional C-4 inert-data notice.

### `claim_message(bus_dir, *, team, lease_seconds=300)`

Atomically claim the oldest envelope from `<bus_dir>/<team>/new/` into `cur/` via `os.replace()` and record `claimed_at`, `lease_seconds`, and `attempt` lease metadata.

### `reclaim_expired(bus_dir, *, team, max_attempts=3, now=None)`

Return expired `cur/` leases to `new/` for retry, or move them to `dlq/` once `attempt >= max_attempts`.

### `ack_message(bus_dir, *, team, msg_id, receipt_dir=None, outcome="closed")`

Move a claimed message from `cur/` to `done/` and optionally emit a durable Markdown receipt under `<receipt_dir>/archive/<week>/`.

### `wait_for_change(*, handoff_path=None, coord_dir=None, bus_dir=None, team=None, since_seq=None, since_sha256=None, timeout_seconds=120.0, poll_interval=0.25)`

Block locally in Python (0 LLM tokens while idle) until `handoff_path` advances past `since_seq` / `since_sha256` / enters a terminal status, or an inbox/bus item arrives. Returns `{"changed": False, "timeout": True}` on timeout.

### `verify_handoff_authority(source, workspace_root, *, key=None)`

Verify whether a handoff file or Maildir envelope carries a valid signed management directive (`directive_id`) against `references/management-directives.log.csv` and `references/authorized-managers.txt` (fail-closed to `tier-6-inert`).

### `hook_check(coord_dir, *, team, bus_dir=None, workspace_root=None)`

Read-only, fail-open turn-boundary inbox check for `SessionStart` / `UserPromptSubmit` hooks; emits an empty notice (`""`) when the inbox is empty.

### `dispatch_next(bus_dir, *, team, workspace_root, runner_cmd=None, dry_run=True, require_directive=True, key=None)`

Peek (when `dry_run=True`) or claim the oldest Maildir `new/` message and optionally invoke `runner_cmd` without `shell=True`; refuses unverified messages fail-closed when `require_directive=True`.

### `main(argv=None)`

CLI entrypoint returning exit code `0` on success, `1` on validation/OPSEC/file error, `2` on `wait` timeout, or `3` when `dispatch` refuses an unverified message.
