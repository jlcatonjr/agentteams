# collab_watch

> *Source: `agentteams/collab_watch/`* (integrity-pinned, stdlib only)

A standing, unattended monitor of a project's GitHub collaboration. It notices blockers clearing and coauthor
activity, records each in a local inbox, and raises one desktop notification with counts only. When the operator turns
it on, it also files a tracking issue in the team's own repository. Every decision is deterministic: no model is
involved in phase 1.

## Running it

The operator runs it from their own service or terminal, at most every five minutes:

```bash
python -m agentteams.collab_watch --config config.json --watchlist watchlist.json validate
python -m agentteams.collab_watch --config config.json --watchlist watchlist.json poll
python -m agentteams.collab_watch --config config.json health
```

`draft` and `send` are described under [Notice drafts and the operator-only send](#notice-drafts-and-the-operator-only-send).

`--state-dir` defaults to `$XDG_STATE_HOME/agentteams-collab-watch`. Without that variable, macOS uses
`~/Library/Application Support/agentteams-collab-watch` and other systems use `~/.local/state/agentteams-collab-watch`.

Exit codes: 0 means it ran (or was skipped because it was too soon, or another run held the lock). 1 means a source
failed or the service is unhealthy. 2 means something was refused: the config, the watchlist, the state directory, or
an agent session. `send` has its own exit codes; see below.

## Config and watchlist

The config is the operator's policy. It sets the repositories, the backend each one is read through, the coauthors, the
caps, and the tracking issue. The watchlist is the team's live data: the blockers it waits on. Both are refused on any
unknown key. Their contracts are `agentteams/schemas/collab-watch-config.schema.json` and
`collab-watch-watchlist.schema.json`.

```json
{
  "version": 1,
  "team_repo": "octo-org/example-team",
  "operator": "octo-operator",
  "coauthors": ["octo-coauthor"],
  "backends": {"gh": {"path": "/usr/local/bin/gh"}},
  "repos": [
    {"slug": "octo-org/example-team", "backend": "gh"},
    {"slug": "octo-org/example", "backend": "gh", "activity": true, "branches": ["main"]},
    {"slug": "octo-org/example-public", "backend": "anonymous", "public": true}
  ]
}
```

```json
{"version": 1, "entries": [
  {"id": "upstream-fix", "repo": "octo-org/example", "kind": "pr_merged", "target": 19,
   "on_clear": "Rebase the integration branch onto it."}
]}
```

A watchlist entry naming a repository the config doesn't list is refused.

## What it enforces

- **Reads are GET only, on an exact allowlist.**
  - Every path must fully match one of `PATH_ALLOW`: `pulls/N`, `issues/N`, `git/ref/tags/REF`,
    `commits/REF/check-runs`, `branches/REF`, `compare/SHA...SHA`, and the paginated `since=` listings of issues, issue
    comments and review comments.
  - A ref holds no `/`, and no path can hold `{`, so gh's `{owner}` expansion never applies.
- **Backends.** Each repository uses one:
  - **`gh`** runs by its absolute path, from `/`, with an environment allowlist and `GH_PROMPT_DISABLED=1`, and never
    with `GH_DEBUG`. Its `sha256` pin is checked before every run when set, and is required while the tracking issue
    is on.
  - For both `gh` and `command`, the resolved executable and every directory above it must be owned by root or the
    current user and not be group- or world-writable (a sticky directory such as `/tmp` is allowed). Swapping the file
    between the hash check and the run then needs an owner-level write.
  - **`command`** is a helper whose absolute executable is sha256-pinned and checked before every run.
    - It runs with no shell, and the validated path is its last argv element.
    - It gets an environment allowlist, a 30 s timeout and a 10 MiB stdout cap.
    - It succeeds only on exit 0 with stdout `{"status": 200, "body": ...}`.
    - Its full stderr is passed through `agentteams.scan.scan_content`, and only then truncated for the log.
    - The config refuses a shell or interpreter as `argv[0]`, or a symlink to one, and any argv the content scanner
      rates high.
  - **`anonymous`** is an unauthenticated GET to `https://api.github.com`. It is opt-in for a repository marked
    `"public": true`, allows at most 60 requests an hour, and never follows a redirect.
- **Rate limits.**
  - Each run has a request cap (`limits.max_requests_per_run`).
  - `Retry-After`, `X-RateLimit-Remaining: 0`, a 403 or a 429 starts a backoff for that backend. The backoff is kept
    in the state, so it lasts across runs.
  - A run within `limits.min_poll_interval_s` of the last one does nothing. That interval is at least 300 s.
- **All or nothing per source.**
  - Each repository's heads, cursor and blocker results are applied only when every read for it succeeded.
  - A non-200 reply, malformed JSON or a missed page fails that source for the run.
  - A missing cursor starts at the present, so a lost state file never replays history.
- **Events.**
  - Blockers (`pr_merged`, `pr_closed`, `issue_closed`, `tag_exists`, `checks_green`) fire once, on the change.
  - `checks_green` reads GitHub check runs only, one page of 100. It is green only when every run has completed with
    `success`, `neutral` or `skipped` and `total_count` equals the runs read, so a commit with more than 100 runs never
    clears. Commit statuses (the older status API) are not read: a CI that reports only through it never clears.
  - Branch heads are compared with `compare/OLD...NEW`. A force-push is a `branch_rewritten` event, and a truncated
    compare is a `many_commits` event.
  - `since=` listings stop after ten pages, with a `truncated` event.
  - Operator, bot and `ignore_authors` activity is ignored. Coauthors are matched by exact login.
- **Untrusted text.**
  - Titles and bodies pass through `sanitize.clean_text`: bounded, with control characters and bidirectional overrides
    stripped. They are stored only under `*_untrusted` keys.
  - They never reach a notification or a tracking issue.
  - In `inbox.md`, `|` is escaped everywhere. Untrusted text is rendered by `sanitize.md_untrusted`, so no link, image
    or HTML can form from it.
- **State.**
  - The state directory is created 0700, with files 0600, and is refused inside a git worktree.
  - Writes are atomic, and a corrupt state file is moved aside.
  - An exclusive lock means a second run exits 0.
  - New entries go into the outbox, and the state is saved, before any side effect. Delivery is idempotent by entry id.
- **Notification.** One per run, with counts only. On macOS it is `/usr/bin/osascript`, with the text passed as argv,
  never spliced into the script. On Linux it is the absolute `notify.notify_send` path the config gives.
- **Tracking issue.**
  - It is off by default, and is the service's only GitHub write.
  - Its target comes only from the config and must equal `team_repo`. It is filed only by `POST repos/TEAM/issues`
    through a sha256-pinned `gh` backend, and at most `max_per_day` a day.
  - The title and body hold only ids, counts, and the validated slug and number. They hold no URL, and every
    repository reference is a code span, so GitHub adds no cross-reference to a watched repository. They never hold
    `on_clear` or untrusted text.
  - The day's count is raised, and the entry recorded as begun, and saved, before the POST. A crash after the POST
    can't exceed the cap. A filing that began but was never confirmed moves to `issue_check`: it is never filed again,
    and `health` reports it until the operator checks.
  - `poll` refuses to run inside an agent session while filing is on, and so does the filing call itself.
  - While filing is on, every command refuses a config file that is a symlink, inside a git worktree, not owned by the
    current user, or group- or world-writable.
- **Health.** `health` reports three problems: no successful run within `health.stale_after_s`, a source failing for
  longer than that, and tracking issues awaiting an operator check. It raises one notice per episode and one on
  recovery.

**Disclosed limit.** The allowlist and the backend choice are policy, not a barrier. The user who runs the service can
edit its config, and the operator's `gh` token can usually write. A fine-grained, read-only token for the `gh` login
narrows that. Run the service from a reviewed install, not a working checkout.

## Notice drafts and the operator-only send

An agent may prepare a comment for a collaborator, but it can't post one. `draft` writes the comment to disk. Only
the operator can send it, from their own terminal, after `@security` has cleared that exact text for that exact
target and those recipients.

The config's notice-draft policy (all optional, so an existing config stays valid):

```json
{
  "allowed_targets": [{"repo": "octo-org/example-team", "kind": "issue", "number": 7},
                      {"repo": "octo-org/example", "kind": "pull", "number": 19}],
  "allowed_recipients": ["octo-coauthor"],
  "drafts_dir": "/home/user/.local/state/agentteams-collab-watch/drafts",
  "governance_dir": "/home/user/team/.github/agents"
}
```

```bash
python -m agentteams.collab_watch --config config.json draft --repo octo-org/example-team --kind issue --number 7 \
  --recipient octo-coauthor --body-file note.md
send.sh /home/user/.local/state/agentteams-collab-watch/drafts/<digest>.json   # the operator, in a terminal
```

### `draft`

`draft` writes `<digest>.body` and `<digest>.json` into `drafts_dir`, both read-only (0400). The directory is created
0700 and refused inside a git worktree. The metadata names:

- the target and the recipients;
- the body's sha256;
- the clearance id `collab-send:<digest>`. The digest is the sha256 of a canonical encoding of the body's sha256, the
  target repository (lower-cased), kind and number, and the sorted, lower-cased recipients. An edit to any of them
  changes the id, so a PASS recorded for the original no longer applies.

It sends nothing. It refuses:

- a target not in `allowed_targets`, or a recipient not in `allowed_recipients` (or named twice);
- an `@mention` of anyone who isn't one of the draft's recipients, and any team mention;
- a reference to any issue or pull request that isn't an allowed target:
  - `owner/repo#N` and `owner/repo@SHA`;
  - a bare `#N` or `GH-N`, read against the draft's own repository, unless a word character is glued to its front
    (`x-#12` and `a/#12` are references; `a1#12` is not);
- any `github.com` URL that isn't exactly an allowed target's `/OWNER/REPO/(issues|pull)/N` page, optionally with a
  trailing `/` or a `#fragment`. That covers any subdomain (`api.`, `gist.`), any scheme or none and any case. It also
  covers another page of an allowed target, such as `/pull/19/files` or `?diff=split`;
- a body that `agentteams.scan.scan_content` flags, or one holding control characters or bidirectional overrides.

The mention and reference checks run on the body as written. They run again after HTML character references
(`&#64;`) and percent-encoding (`%2F`) are decoded, repeatedly, until the text stops changing.

### `send DRAFT_META`

`send` is the only sender. The operator runs it through `send.sh`, installed from
`agentteams/data/collab_watch/send.sh.template`. The wrapper:

1. refuses when any agent-session marker is set (the variables `agentteams.update_lock.INVOKER_ENV_MARKERS` lists).
   It checks first, because `env -i` would strip them;
2. refuses without a terminal;
3. execs the verb under `env -i` with `python -I`.

The verb, in order:

1. refuses inside an agent session, and unless stdin and stdout are terminals;
2. refuses a config file others could change. It re-reads the draft from `drafts_dir` without following a symlink,
   and re-checks the body's sha256 and the clearance digest;
3. re-runs every `draft` check, and checks `gh`'s absolute path, custody and sha256 pin (required);
4. checks `governance_dir` (`agentteams.cli.collab_send_gate`):
   - its decisions log must be signed (the config that names it is not);
   - it needs a `PASS` naming exactly `collab-send:<digest>`. A suffixed id or a waiver doesn't count;
   - any open `HALT` on that id, on the bare `collab-send` family or on a derives-from ancestor refuses;
   - a `HALT-RETRACTED` clears only a HALT with its own exact id, never a suffixed one;
   - a HALT on another draft's id doesn't block this one;
5. needs the operator's grant for the target repository, the team's own included (see below);
6. shows the target, the recipients and the body, and requires the operator to type `SEND`;
7. re-checks, then spends the clearance, so a second send of the same draft is refused;
8. only then runs `gh {pr|issue} comment N --repo OWNER/REPO --body-file -` through the pinned `gh`, with
   `GH_PROMPT_DISABLED=1` and without `GH_DEBUG`. The body goes on stdin, from the exact bytes that were hashed, so no
   file is read between the check and the post.

Exit codes:

| Code | Meaning |
|---|---|
| 0 | Sent. |
| 2 | Refused. Nothing was posted, and the per-send clearance is unspent. |
| 3 | Refused after the clearance was spent: `gh` never ran, or refused before sending. Record a new clearance to retry. |
| 1 | `gh` failed after starting, so the comment may exist. Check the thread before recording a new clearance. |

**Target grants.** Every send target needs the operator's grant, the team's own repository included (operator
rulings, 2026-11-30). A comment reaches across repositories, so Rule 15 applies. `team_repo` comes from the unsigned
config, so it can't exempt anything. A grant is a decision row with:

- `action_reviewed` and `scope` both `collab-send-target:<owner>/<name>`;
- `effect_cross_repo=yes`, and no `effect_grants` or `effect_targets`;
- `derives_from` naming a recorded decision.

`governance_dir` must be governed (`enforce_decision_signing`), so the row must carry the operator's **Ed25519**
signature. A valid HMAC signature is not sufficient. The first send spends the row and registers it in the exception
registry, under the aggregate cap, with a 90-day sunset from its signed date. Later sends to that repository carry
over through the registry entry, which re-verifies its row each time: one grant per repository, not per send. A HALT
on the grant's id or on the `collab-send-target` family ends it. Only this machinery ships; no grant does.

## Public surface

| Name | Purpose |
|---|---|
| `cli.main(argv=None, *, backends=None, notifier=None, session=None) -> int` | The command line (`validate`, `poll`, `health`). |
| `poll.run_poll(cfg, watchlist, state_dir, *, backends, now=None, notifier=None, issue_filer=None) -> dict` | One run: read, stage, persist the outbox, deliver. The caller holds the lock. |
| `config.load_config(path)`, `config.validate_config(raw)` | Read and validate a config; raise `ConfigError`. |
| `config.load_watchlist(path, cfg)`, `config.validate_watchlist(raw, cfg)` | Read and validate a watchlist against the config; raise `ConfigError`. |
| `config.check_config_file(path)` | Refuses a config file that is a symlink, in a git worktree, not the user's, or group/world-writable (`ConfigError`). |
| `fetch.check_path(slug, path)` | Raises `FetchError` for a path not on `PATH_ALLOW`. |
| `proc.check_executable(path, sha256)` | Resolves a backend executable, checks its and its directories' ownership and modes, and its hash; raises `FetchError`. |
| `fetch.Fetcher(backend, budget).get(slug, path) -> Response` | The one read path: allowlist, budget, backend, rate-limit feedback. |
| `fetch.GhBackend`, `fetch.CommandBackend`, `fetch.AnonymousBackend`, `fetch.make_backends(cfg)` | The three read backends; `GhBackend.run_env()` is gh's whole environment. |
| `writes.post_issue(gh, repo, title, body)`, `writes.post_comment(gh, repo, kind, number, body)` | The only two GitHub writes; each raises `NotSent` when it fails before sending. |
| `proc.run_bounded(argv, env, *, timeout=30, stdout_cap=10 MiB, stdin_data=None)`, `proc.scrub_stderr(raw)`, `proc.build_env` | The bounded subprocess runner, the full-stderr scan done before logging, and the environment allowlist. |
| `budget.RequestBudget(rate, now, *, max_per_run, anonymous_per_hour=60)` | The per-run cap, the backoff and the anonymous allowance. |
| `budget.FetchError`, `budget.RateLimited`, `budget.NotSent`, `budget.Response` | A failed read, a refused or rate-limited read, a write that failed before sending, and a reply (a body only on 200). |
| `clock.utc_now`, `clock.iso`, `clock.parse_iso`, `clock.try_parse_iso` | UTC to the second, in GitHub's timestamp format. |
| `state.default_state_dir(env=None, platform=None)`, `state.check_state_dir(path)` | The default state directory, and the 0700, outside-every-worktree check (`StateDirError`). |
| `state.State`, `state.Lock` | The state file (atomic, corrupt moved aside) and the run lock. |
| `blockers.evaluate_blocker(entry, fetch)`, `blockers.collect_blockers(...)` | Deterministic blocker checks, staged. |
| `activity.collect_activity(rc, cfg, state, fetch, now)`, `activity.is_coauthor(user, cfg)` | Coauthor activity since the cursor, staged. |
| `outputs.append_inbox`, `outputs.read_inbox`, `outputs.render_inbox`, `outputs.write_inbox_md` | The JSONL inbox (idempotent by id; read without following a symlink, size-capped, malformed lines counted and reported) and its Markdown table. |
| `outputs.notify_argv`, `outputs.desktop_notify`, `outputs.counts_message` | The counts-only notification. |
| `outputs.check_issue_target(cfg)`, `outputs.file_tracking_issue(...)`, `outputs.issue_title`, `outputs.issue_body` | The tracking issue's guards (`IssueRefused`) and its fixed template. |
| `health.find_problems(cfg, data, now)`, `health.health_transition(data, problems, now)` | Health problems, and the notice due on each episode or recovery. |
| `sanitize.clean_text`, `sanitize.clean_line`, `sanitize.untrusted_fields`, `sanitize.md_untrusted`, `sanitize.md_cell` | The one sanitizer for text collab-watch did not write. |
| `drafts.check_draft(cfg, target, recipients, body)`, `drafts.write_draft(...)`, `drafts.load_draft(cfg, meta_path)`, `drafts.clearance_digest(target, recipients, body)` | The notice-draft policy check, the read-only draft files, the no-follow re-read with its digests re-checked (`DraftError`), and the clearance digest. |
| `send.send_draft(cfg, config_path, meta_path, *, session=None, isatty=None, ask=input, out=print, gh=None) -> int` | The operator-only send, in the order above; returns `SENT`, `REFUSED`, `REFUSED_SPENT` or `GH_FAILED`. |
| `agentteams.cli.collab_send_gate.check_send(governance_dir, action)`, `spend_send(...)`, `authorize_target(governance_dir, repo, *, consume)` | The per-send clearance (read-only, then spent) and the per-repository target grant (`CollabGateError`). |

*Security:* SEC-2026-11-30-collab-watch-design (ALLOW-WITH-CONDITIONS); SEC-2026-11-30-collab-watch-engine-impl
(CONDITIONAL PASS, M1-M6). Design:
`references/plans/2026-11-30-collab-watch-design.plan.md`. The installers and the phase 2 model reviewer are separate
changes, each with its own review.
