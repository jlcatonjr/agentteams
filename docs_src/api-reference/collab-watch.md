# collab_watch

> *Source: `agentteams/collab_watch/`* (stdlib only; pinned except `__init__`, `__main__`, `blockers`, `health`)

A standing, unattended monitor of a project's GitHub collaboration. It notices blockers clearing and coauthor
activity, records each in a local inbox, and raises one desktop notification with counts only. When the operator turns
it on, it also files a tracking issue in the team's own repository. Every decision is deterministic. Phase 2 adds an
optional model reviewer, off by default and macOS only, that relabels coauthor activity entries and does nothing else.
See [The model reviewer (phase 2)](#the-model-reviewer-phase-2).

## Running it

The operator runs it from their own service or terminal, at most every five minutes:

```bash
python -m agentteams.collab_watch --config config.json --watchlist watchlist.json validate
python -m agentteams.collab_watch --config config.json --watchlist watchlist.json poll
python -m agentteams.collab_watch --config config.json health
```

`draft` and `send` are described under [Notice drafts and the operator-only send](#notice-drafts-and-the-operator-only-send).
To run it as a service, see [Installing the service](#installing-the-service).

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
    `commits/REF/check-runs`, `branches/REF`, `branches/SEG%2FSEG…`, `compare/SHA...SHA`, and the paginated `since=`
    listings of issues, issue comments and review comments.
  - A tag, a check-runs ref and a blocker `target` hold no `/`. A `repos[].branches` name may: its segments are
    joined by `/`, and each starts with a letter, digit or underscore. It may not hold `..` or `@{`, end a segment with
    `.lock`, have an empty segment, or start or end with `/`. Each `/` is sent as `%2F` (`branches/dev%2Fmain`), and
    the allowlist accepts nothing else after a `%`. The branch name itself is only a state key, part of an entry id
    and a link, never a file path.
  - No path can hold `{`, so gh's `{owner}` expansion never applies.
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
    - It succeeds only on exit 0 with stdout `{"status": 200, "body": ...}`. A reply may carry a `headers` object
      on any status; its rate-limit headers count on a non-200 reply too.
    - The config refuses an argv the content scanner flags: any credential finding, or a high finding in any
      category but PII (so a wrapper under a home directory is accepted). It refuses an `argv[0]` whose realpath is
      inside a git worktree, since the pin covers the wrapper's bytes and not files it sources from a checkout. A
      refusal names the reason, never the argv.
    - Its full stderr is passed through `agentteams.scan.scan_content`, and only then truncated for the log.
    - The config refuses a shell or interpreter as `argv[0]`, or a symlink to one.
  - **`anonymous`** is an unauthenticated GET to `https://api.github.com`. It is opt-in for a repository marked
    `"public": true`, allows at most 60 requests an hour, and never follows a redirect.
- **Rate limits.**
  - Each run has a request cap (`limits.max_requests_per_run`).
  - `Retry-After`, `X-RateLimit-Remaining: 0`, a 429, or a 403 whose JSON `message` is GitHub's rate-limit text (the
    primary or secondary limit) starts a backoff for that backend, on any backend and any status. Only `message` is
    read: a `documentation_url` that mentions rate limits never counts, and an unparseable body is no limit. The
    run's error names the repository whose read started the backoff. The backoff is kept in the state, so it lasts
    across runs.
  - A 403 that is none of those (a repository the token can't read) is not a rate limit. It fails only that
    repository for the run; the backend's other repositories are still read.
  - A run within `limits.min_poll_interval_s` of the last one does nothing. That interval is at least 300 s.
- **All or nothing per source.**
  - Each repository's heads, cursor and blocker results are applied only when every read for it succeeded.
  - A non-200 reply, malformed JSON or a missed page fails that source for the run.
  - A missing cursor starts at the present, so a lost state file never replays history.
  - Blockers follow the same rule. After a missing or corrupt state, each repository's first successful read records
    its blockers' status as a baseline without firing (one notice says so), and only later changes fire. No tracking
    issue is filed for the rest of that UTC day, because the day's count was lost with the state.
  - A corrupt state, or a missing one beside any file only an earlier state leaves (`inbox.jsonl`, `inbox.md`, a
    rotated `inbox.jsonl.full-*` or a moved-aside `state.json.corrupt-*`: the state was lost), is also an error and a
    notification on the next poll, even when a `health` run loaded it first. A new, empty state directory is quiet.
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
  - A state file over 16 MiB is refused, never treated as corrupt and emptied: `poll` exits 2, `health` reports it
    as a problem, and both raise a notification.
  - When a delivery would take `inbox.jsonl` past 64 MiB, it is moved to `inbox.jsonl.full-STAMP` and a new one
    started, carrying the entries still pending a tracking issue. The new inbox is written and fsynced first, and the
    old one is hard-linked aside before the new one is renamed in, so a crash at any point loses nothing. The run
    reports it as an error.
  - A pending tracking issue whose inbox entry is missing is never dropped: it moves to `issue_check` with an
    error.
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
- **Health.** `health` reports four problems: no successful run within `health.stale_after_s`, a source failing for
  longer than that, tracking issues awaiting an operator check (`issue_check`), and a state file over its size cap. It
  raises one notice per episode and one on recovery.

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
- a link target that isn't absolute: in a Markdown inline link or a reference definition (anywhere, in a quote or a
  list item too, so prose shaped like `[x]: y` is refused as well), or an HTML URL attribute (`href`, `src`, every
  `srcset` candidate and the like, read as a browser reads the tag), anything but an `http://`, `https://` or
  `mailto:` URL or a bare `#fragment`. An empty target is refused. GitHub
  resolves `/owner/repo/issues/N`, `//host/path`, `https:/path`, `../pull/N` and a bare `N` against the comment's own
  page, so each could reach an issue the checks above never see;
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
registry, under the aggregate cap. Its sunset is 90 days from its signed date, or the row's signed `expires_at` when
that is earlier. Later sends to that repository carry over through the registry entry, which re-verifies its row each
time, `expires_at` included: one grant per repository, not per send. A HALT on the grant's id or on the
`collab-send-target` family ends it. Only this machinery ships; no grant does.

## Installing the service

The operator installs the service once, from their own terminal:

```bash
python -m agentteams.collab_watch --config /srv/example/collab-watch/config.json \
  --watchlist /srv/example/team/collab-watchlist.json install
```

`install` refuses inside an agent session, that is, when any `INVOKER_ENV_MARKERS` variable is set, and without a
terminal. It shares that check with `send` (`terminal.check_operator_terminal`). Then, in order:

1. **Pins.** It records `gh`'s absolute path, version and sha256 in the installed config, as `backends.gh.path`,
   `version` and `sha256`, after the custody check every backend run makes. When the config already pins
   `backends.gh.sha256` and `gh` now hashes differently, it refuses. Check the upgrade, then pass `--repin-gh`
   (`install --repin-gh`) to accept the new hash. It shows `gh auth status` with every
   token line withheld, warns when the token has write scopes, and recommends a fine-grained, read-only token. It
   never reads or prints a token. On Linux it records `notify-send`'s absolute path in `notify.notify_send`. macOS
   notifications always use `/usr/bin/osascript`.
2. **Snapshot.** It creates `snapshots/<timestamp>/` under the state root. The state root is 0700 and refused inside a
   git worktree. The snapshot holds:
   - a private venv, which has no pip and is linked to the interpreter that ran the installer;
   - a copy of the imported `agentteams` package, schemas included. It copies real files only: no bytecode, and a
     symlink inside the package is refused;
   - the pinned `config.json`;
   - `send.sh`, rendered from its template with the snapshot interpreter and config.

   Every entry is recorded in `MANIFEST.json`: a sha256 per file, and the target of each link. The tree is then sealed,
   with directories 0500, files 0400 and `send.sh` 0500. When the package is in a git checkout (an editable install),
   `git status --ignored --untracked-files=all` must list nothing but bytecode. Each file's bytes, as copied, must
   then hash to the blob id `git ls-tree` gives at `HEAD`, and the file set must equal the commit's. That catches an
   edit hidden by `--skip-worktree` or `--assume-unchanged`, and one made after the status check. The commit is
   recorded.

   A package outside any checkout (a wheel, non-editable install) is held to the dist-info `RECORD` of the one
   distribution installed beside it (`wheel_record.check_package_record`). Each copied file's bytes must match its
   `sha256=` entry, read once and compared before writing. A missing `RECORD`, an entry without a hash, a file
   `RECORD` doesn't list, a mismatch, or a listed file missing on disk is refused. Bytecode is skipped on both sides.
   `RECORD` is written by the installer (pip), so it proves the files weren't changed after install, not that the
   wheel is genuine. Install from a hash-pinned wheel (`pip install --require-hashes`) for that.
3. **Unit.** It renders the unit, refusing a `:` in `gh`'s directory or a `$` in the systemd unit's `PATH`:
   - on macOS, `~/Library/LaunchAgents/agentteams.collab-watch.plist`;
   - elsewhere, `agentteams-collab-watch.service` and `.timer` in `$XDG_CONFIG_HOME/systemd/user`.

   The unit runs the snapshot's own interpreter with `-I`, on `--snapshot DIR --snapshot-sha256 HEX --config
   SNAPSHOT/config.json --watchlist LIVE --state-dir STATE poll`. Its `PATH` puts `gh`'s directory before the system
   directories. The interval defaults to `limits.min_poll_interval_s`; an `--interval` under 300 s is refused. The
   unit is linted with `/usr/bin/plutil -lint` or `systemd-analyze verify`; a missing linter is skipped with a notice.
   The installer shows the unit and writes it only after the operator types `INSTALL`. Before that, the installer
   writes only under the state root: the root and `snapshots/` (created if missing), the snapshot, and a temporary
   lint directory.
4. **Check.** It runs `validate`, then a first `poll`, exactly as the unit will.
5. **Hand-off.** It prints the commands that load the service, and the ones that remove it:

   ```bash
   launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/agentteams.collab-watch.plist          # macOS
   systemctl --user daemon-reload                                   # Linux
   systemctl --user enable --now agentteams-collab-watch.timer
   ```

   It runs none of them. `uninstall` prints the removal commands again, for every snapshot present, and deletes
   nothing.

**The pin at start.** Every unit run passes `--snapshot` and `--snapshot-sha256`, so before the config is read
`snapshot.verify_snapshot` checks:

- that the manifest's digest is the one the unit carries;
- every file's sha256, and each link's target. A link's own mode bits are ignored, since Linux shows 0777;
- that no entry is added, missing or writable;
- that `agentteams` is being imported from inside the snapshot.

Any mismatch exits 2. The watchlist is the team's live data: the unit names its path, and it isn't pinned.

**Disclosed limit.** The check runs inside the snapshot it checks, and the user the service runs as can edit both the
snapshot and the unit. It catches drift and a careless edit, and makes a deliberate one take two coordinated writes. It
is not a barrier against that user. The base interpreter the venv links to is recorded in the manifest, but not
hashed. After upgrading `gh` or Python, run `install` again.

Exit codes: 0 installed, so the operator loads it; 1 the snapshot's `validate` or first `poll` was refused; 2 refused
before any unit file was written; 3 a unit file could not be written after another one was (the removal commands
are printed).

## The responder: starting an agent on watched work

Off by default. With `respond.enabled`, collab-watch starts the agent the operator chose when a coauthor's own
commit lands on a watched branch, or when a blocker clears. The trigger is not an agent: the poll compares branch
heads and blocker states, and nothing a collaborator wrote decides whether the agent starts.

```json
"repos": [{"slug": "octo-org/example", "backend": "gh", "activity": true, "all_branches": true}],
"respond": {"enabled": true, "agent": "claude-code", "workspace": "/srv/example/team"}
```

**Branches.** `all_branches` watches every branch in the listing (at most 300) instead of a `branches` list; the two
are exclusive. The first listing is a silent baseline. A new or rewritten branch is compared from `base_branch`
(default `main`), so its own commits are seen once. Branches named under `ignore_branch_prefixes` (default
`dependabot/` and `renovate/`) are skipped. At most `limits.max_compares_per_run` compares run (default 20); a branch
past the cap keeps its old head and is compared on a later run. A deleted branch's head leaves the state.

**What triggers.** A coauthor commit carries `trigger: true` only when a coauthor committed it: the committer
decides, so the operator's rebase or cherry-pick of a coauthor's commit never starts the agent. A commit GitHub made
on someone's behalf (committer `web-flow`) counts as its author's. A cleared blocker triggers too. New branches,
rewrites, truncated compares, issues and comments are recorded but never trigger. `respond.on` narrows this to
`commit` or `blocker`. A pull request the operator merges with a merge commit does not trigger: the operator committed
it.

**Two services, one snapshot.** The poll only writes the triggering ids to `respond/pending/` in the state
directory and starts nothing. `install` renders a second unit (`agentteams.collab-watch-respond` /
`agentteams-collab-watch-respond`) that runs `respond` from the same snapshot every 60 seconds; a run with nothing
queued exits at once. A run:

1. refuses inside an agent session (an agent it started carries `AGENTTEAMS_AGENT_SESSION`, so it can't start another);
2. takes `respond/lock` without waiting, separate from the poll's lock;
3. stops at `respond.max_per_day` starts (default 6, at most 24); the batch stays queued;
4. with a governed `governance_dir`, requires the operator's Ed25519 grant
   `collab-respond:<team_repo>:<snapshot manifest sha256>` (`scope` the same, `effect_cross_repo=yes`, a 30-day
   sunset, counted in the aggregate cap) and no HALT on `collab-respond`, `collab-respond:<team_repo>` or the full
   id. A reinstall changes the digest and needs a new grant. Without a governed `governance_dir`, the operator's
   terminal install is the authorization;
5. re-checks the agent's pinned real path and sha256, and the workspace: its `.gitignore` must still cover
   `.agentteams/collab-watch/`, its git config (local and worktree, includes followed) may set no `credential.*`, `url.*`, `include*`,
   `http.*.extraheader`, `core.sshCommand`, `core.askpass` or `core.hooksPath`, no remote URL may carry a credential, and each of `.agentteams`, `collab-watch` and `replies` must be a real directory the user owns.
   A `governance_dir` that is set but missing is refused, and a HALT on `collab-respond` or
   `collab-respond:<team_repo>` stops the run whether or not the dir is governed. The grant is checked last, so a
   refused run spends none;
6. writes the batch (ids, repositories, kinds, links, logins; no text an author wrote) to
   `<workspace>/.agentteams/collab-watch/batch-<stamp>.json`, and records the run as begun;
7. starts the agent in the workspace with a fixed prompt that names only that file;
8. kills its process group at `respond.timeout_s` (default 1800, at most 7200; systemd's `RuntimeMaxSec`, the timeout plus 300 s, backs it)
   and keeps the first MiB of its output in `respond/logs/`.

Three failed runs in a row make `health` unhealthy.

| `respond.agent` | Command line |
|---|---|
| `claude-code` | `claude -p PROMPT --restricted --permission-mode acceptEdits --strict-mcp-config --mcp-config <empty> --settings <deny Edit/Write on .git, .claude, .vscode, .github, .envrc, .agentteams/*.json, .mcp.json, .husky, .githooks, .pre-commit-config.yaml> --disallowedTools Bash WebFetch WebSearch`. `--restricted` drops every code-running tool and ignores user, project and local settings files, so no inherited allow rule or hook applies. |
| `codex` | `codex exec --ignore-user-config --sandbox workspace-write -c sandbox_workspace_write.network_access=false PROMPT` (no user config, so no user MCP servers) |
| `copilot-cli` | `copilot -p PROMPT --disable-builtin-mcps --deny-tool shell(git push) --deny-tool shell(gh) --deny-tool shell(curl) --deny-tool shell(wget) --deny-tool write(.git)` plus `--allow-tool T` for each `respond.allow_tools` entry: one of `shell(ls)`, `shell(wc)`, `shell(git status)`, `shell(git ls-files)` or `shell(git rev-parse)` (an allowlist: Copilot's `shell(CMD)` matches any arguments, and options such as `git grep -O` or `git diff --output` run code or write files). Refused while `~/.copilot/mcp-config.json` lists a server. |

Goose is refused until it runs under an OS sandbox profile.

**Environment.** Only `HOME`, `PATH`, `LANG`, `TMPDIR`, `USER`, `LOGNAME` and the names in `respond.env` reach the
agent. `respond.env` refuses GitHub tokens, `SSH_AUTH_SOCK`, and every `GIT_*` and `AGENTTEAMS_*` name. GitHub and git
credentials are neutralised: `GH_CONFIG_DIR` is an empty directory, `GIT_CONFIG_GLOBAL` is a file whose only content
clears `credential.helper`, `GIT_CONFIG_NOSYSTEM=1`, `GIT_TERMINAL_PROMPT=0`, the askpass helpers are `/usr/bin/false`,
and `GIT_SSH_COMMAND` offers no key. The agent can read and edit the workspace and `git fetch` a public repository;
it cannot push, open a pull request or post. Replies go to `.agentteams/collab-watch/replies/` as drafts for the
operator, and `send` stays operator-only.

**Install.** With `respond.enabled`, `install` asks which agent to use (unless the config names one), shows the
workspace and asks the operator to type `YES`, and refuses a workspace whose `.gitignore` does not cover
`.agentteams/collab-watch/`. It finds the agent on the operator's PATH (or `respond.agent_path`), checks its custody and pins its
real path and sha256 (`--repin-agent` accepts a changed hash). It prints the second unit's load commands and, for a
governed `governance_dir`, the grant row to sign.

*Known limit:* a child that starts its own session escapes the process-group kill; `RuntimeMaxSec` (systemd) still
ends the unit.

## Autosend: posting the responder's replies and pushing its work

Off by default, and only in a governed `governance_dir`. With `autosend.enabled`, a responder run that ends with the
agent exiting 0 before its timeout is followed by a non-agentic poster
(`agentteams.collab_watch.publish.publish_run`), in the same unit and under the same lock. The agent stays
credential-free and never sends anything; the poster decides what is posted and pushed with the operator's pinned
`gh`. Every check runs before anything is sent, and any refusal sends nothing.

```json
"autosend": {"enabled": true, "push": true, "author_name": "Your Name", "author_email": "you@example.com",
             "max_per_day": 5, "max_per_target_per_day": 2, "max_push_per_day": 3, "max_push_per_target_per_day": 1}
```

`enabled` needs `respond.enabled`, `governance_dir` and `backends.gh.sha256`; `push` needs `enabled` and the author
name and e-mail the pushed commit carries. Schema maxima: 20, 5, 10 and 1.

**Activation (operator only).** Sign a PASS row for `collab-autosend-target:<owner>/<repo>:<snapshot manifest sha256>`
(`scope` the same, `effect_cross_repo=yes`, a traceable `derives_from`, the operator's Ed25519 key) and, if not
already registered, `collab-send-target:<owner>/<repo>`. Then, at your own terminal, run:

```bash
python -m agentteams.collab_watch --config "$SNAPSHOT/config.json" --snapshot "$SNAPSHOT" \
  --snapshot-sha256 "$MANIFEST_SHA256" autosend-activate --repo OWNER/NAME
```

It refuses an agent session and a missing terminal, spends and registers both grants (30-day sunset for the autosend
grant, counted in the aggregate cap), and writes the anchor `collab-autosend.json` in the user verify-key store
(`~/.config/agentteams/`): the governance directory's real path, the grant's key id and the sha256 of that key's public
PEM. Each reinstall changes the snapshot's manifest sha256 and needs a new grant and a new activation.

**What the poster checks.**

| | Check |
|---|---|
| P1 | Before the agent starts, the run id, HEAD, a `git status` digest, a `for-each-ref` digest and a copy of the batch are written to `respond/runs/<run-id>.json` in the state directory. A dirty workspace refuses the run. The agent gets a fresh `.agentteams/collab-watch/replies/<run-id>/` and a prompt that asks it to leave its changes uncommitted and change no ref. Publishing refuses if HEAD, any ref or the index (`git ls-files -s`) changed (an agent `git fetch` counts). The agent's process group is killed when it exits, before publishing. With autosend on, `respond` and `autosend-activate` run only with `--snapshot` and that snapshot's own `config.json`, parsed from the bytes checked against its manifest. |
| P2 | A reply is `<word>.json` holding `{"entry", "recipients", "body"}`. `entry` must be an issue or pull request entry of the state-dir batch copy, in a watched repository; the poster takes the repository, kind and number from it. Commit entries get no comment; two replies to one thread refuse. |
| P3 | Each reply file and each changed file is opened once, without following a symlink in any path component, size-capped; those bytes are checked, hashed and sent. |
| P4 | git runs in a poster-owned bare repository under the state directory, with `GIT_CONFIG_NOSYSTEM=1`, `GIT_CONFIG_GLOBAL=/dev/null`, no fsmonitor and no hooks. The parent is the default branch, fetched from the literal `https://github.com/<owner>/<repo>.git`; blobs are written with `hash-object -w --stdin --no-filters` into a temporary index; the commit carries the configured identity and the disclosure line. The push goes to a new `refs/heads/collab-watch/<run-id>` with `--no-verify`, never forced, refused when the branch exists. The token reaches git only through `credential.helper=!<pinned gh> auth git-credential`. No pull request is opened, and the workspace's own branch and index are untouched. The workspace's `origin` must be that literal URL for a watched repository, and the fetched parent must be the HEAD the agent started from. Every workspace git call carries `-c core.fsmonitor= -c core.hooksPath=/dev/null` with no system or global config, and the workspace's git config is re-checked before each one. |
| P5 | Refused: a path component starting with `.`; `CLAUDE.md`, `AGENTS.md`, `GEMINI.md`, `.cursorrules`, `Jenkinsfile`, `azure-pipelines.yml`, `appveyor.yml`, `bitbucket-pipelines.yml`, `cloudbuild.yaml`/`.yml`, `buildkite.yml` or `CODEOWNERS` at any depth; `references/enforcement-integrity.json`; symlinks, submodules, executables and mode changes; files over 1 MiB; more than 50 files or 2,000 changed lines; non-UTF-8 files; any content-scanner hit. |
| P6 | Every `.github/workflows/*.yml` of the parent must parse in a small, conservative reader of `on:`, and no `push`, `create` or `workflow_run` trigger may match `collab-watch/**` (only explicit `branches:` lists whose literal prefix cannot reach `collab-watch/`, or a tag-only `push`). A `self-hosted` runner, `branches-ignore`, a negated pattern, an unknown event or anything unparseable refuses. The parent having another CI system's file (`.circleci/`, `.travis.yml`, `.gitlab-ci.yml` and the like) refuses too. |
| P7 | Nothing is posted or pushed to a public repository from a private workspace (visibility read with `GET repos/<owner>/<repo>`). |
| P8 | One automatic reply per thread, unless a later comment exists by someone other than the operator (not a bot) that does not end with the disclosure line. A comment read that hits its page cap refuses. |
| P9 | Comments a day and per thread a day, pushes a day and per repository a day; raised and saved in `respond/autosend.json` before `git push` or `gh` runs, with a sent-digest ledger so a body is never posted twice. An unreadable ledger refuses. |
| P10 | The anchor passes the store's custody checks; the config's `governance_dir` resolves to the anchor's; no HALT on `collab-autosend-target`, `collab-autosend-target:<repo>`, the full grant id, `collab-send`, `collab-send-target` or `collab-send-target:<repo>`; the registered autosend grant names this snapshot's manifest sha256 and its key id and PEM sha256 equal the anchor's; `collab-send-target:<repo>` is registered too. |

**The body.** Each reply goes through `drafts.check_draft` (allowlists, mentions, references, links, content scan)
and a stricter rule: at most 4 KB, no image, e-mail address, `www.` or non-GitHub URL. The poster appends a mention of
the pushed branch, when there is one, and the fixed disclosure line: *Posted automatically by the account holder's
agent team (agentteams collab-watch autosend); the account holder did not type it.* The line is part of the posted
bytes. Each post and push is appended to `respond/autosend-audit.jsonl`, and the responder's JSON summary carries the
poster's outcome.

!!! warning "Opening a pull request from a `collab-watch/` branch runs your CI with secrets"
    The push gate refuses a repository whose workflows would run on the new branch. It does not cover what happens
    next: if you open a pull request from a `collab-watch/<run-id>` branch in the same repository, its
    `pull_request` workflows run the pushed code with the repository's secrets. Read the branch before you open one.

*Stated limit:* an agent that runs unsandboxed, or can read the operator's Ed25519 private key, can defeat the
binding. A process the agent starts in its own session (`setsid`) survives the process-group kill, and each
workspace git-config re-check is a separate process from the git call after it; both rely on the agent's sandbox
to contain it. Enabling autosend needs your Ed25519 grant and `autosend-activate` (SEC-2026-12-13-collab-autosend-impl-r2).

## The model reviewer (phase 2)

The reviewer is off by default. Turn it on with a `reviewer` block in the config:

```json
"reviewer": {"enabled": true, "provider": "openrouter", "model": "vendor/model",
             "max_reviews_per_run": 40, "max_reviews_per_day": 250, "max_output_tokens": 400}
```

After `poll` has saved its outbox, the reviewer looks at each unreviewed entry whose `source` is `activity` and gives
it a verdict from a model with no tools. The verdict is `action` (`none`, `reply`, `develop`, `unblocked` or
`needs_human`), `urgency`, and a short summary and next step. The verdict only relabels the entry:

- `none` is stored as `action: auto_closed`, never dropped. The entry stays in the inbox, the notification's headline
  counts it (`3 new: 1 unblocked, 2 activity (1 auto-closed)`), and it opens no tracking issue.
- The model's text is stored as `summary_untrusted` and `next_step_untrusted`. It reaches the Markdown inbox only
  through `md_untrusted`.
- Nothing automated acts on `develop` or `unblocked`, and a verdict never touches a blocker's state.

`poll --no-review` skips the reviewer for one run.

**Data sharing.** The reviewer sends each reviewed entry's coauthor text to the configured provider: the title, a body
excerpt of at most 4 KiB, the author's login, the kind and the repository. With `openrouter`, that is OpenRouter
(`openrouter.ai`) and the model vendor it routes to, under their data policies. With `ollama`, the text stays on the
machine. The installer shows this disclosure before it stores the key. Use a separate, credit-limited key.

**Providers come from a fixed list in code** (`providers.PROVIDERS`). `openrouter` is reached only on
`openrouter.ai:443`, through the stdlib CONNECT proxy (`data/vulnscan_tools/egress_proxy.py`). `ollama` is reached only
through `ollama_filter`, in front of `127.0.0.1:11434`. The config can't set a host, a port or a base URL. Adding a
provider is a code change and a review.

**macOS only.** On Linux the reviewer refuses and `health` says why: it stays off until a network relay can confine a
bwrap child to the provider host.

**Private repositories.** A repository counts as public only when the config marks it `public: true` and reads it
through the `anonymous` backend, since an anonymous read only works on a public repository. The config is unsigned, so
`public: true` alone exempts nothing. Any other repository is never reviewed unless both of these hold:

- `review_private: true` is set;
- the operator has recorded a PASS row signed with their Ed25519 key, with `action_reviewed` and `scope` both equal to
  `collab-review-private:<owner>/<repo>`, `effect_cross_repo=yes`, and no `effect_grants` or `effect_targets`.

The grant goes through the same gate as send targets (`collab_send_gate.authorize_repo_grant`). It is spent once,
registered under the exception cap with a 90-day sunset, and carried over after that. A HALT on the grant's id, or on
the `collab-review-private` family, ends it.

**What is never reviewed.** An entry stays `needs_human`, with the reason in `review.reason`, when:

- it is a blocker event;
- it has no coauthor text;
- `scan_content` or the injection patterns flag its text (it is also marked `suspected_injection`);
- it is from a private repository without the grant;
- either cap is spent. The caps count provider requests. Each Goose run, a retry included, costs 1 plus Goose 1.61.1's
  own maximum internal provider retries, counted in the state before it starts. That is 3 transient retries plus one
  after a credential refresh for OpenRouter (5 in all), and 10 plus one for Ollama (12), from Goose's
  `crates/oi-kit-provider-types/src/retry.rs` and `crates/oi-kit-providers/src/ollama.rs` at tag `v1.61.1`
  (unchanged since 1.37.0). The defaults, 40 a run and 250 a day, are 8
  and 50 OpenRouter reviews;
- review is off: not macOS, an agent session, no usable Seatbelt, the selftest not passed for the pinned Goose, or no
  key.

**The child.** Each call reviews one entry, sent on stdin as JSON between markers keyed by a fresh nonce. Goose runs
by its pinned absolute path as `goose run --no-session --no-profile -q --max-turns 1 --provider P --model M --system
<fixed prompt> -i -`, under `/usr/bin/sandbox-exec` with a profile from `_sandbox_profiles.seatbelt_profile`:

- writes are allowed only in a fresh 0700 run directory (its `home`, `tmp` and `work`);
- reads are denied for the state dir, `~/Library/Keychains`, `/Library/Keychains`, `~/.ssh` and `~/.config/gh`;
- the keychain's Mach service, `com.apple.SecurityServer`, can't be looked up (`deny_mach_lookups`);
- only Goose may be executed;
- the network is denied except one loopback port, which is the proxy or the filter for that call.

Stdout must be exactly one JSON object with exactly `action`, `urgency`, `summary` and `next_step`, the enums above,
and strings of at most 200 characters. Anything else, including a timeout (60 s) or a non-zero exit, is `needs_human`.

**Key hygiene.** The key is read from the login keychain (`security find-generic-password -w`, by absolute path after a
custody check), never inside an agent session, and passed only in the child's environment. That environment is
built from nothing: `HOME` and `TMPDIR` inside the run directory, `GOOSE_MODE=chat`, `GOOSE_DISABLE_KEYRING=1`,
`GOOSE_TELEMETRY_ENABLED=false`, `GOOSE_TELEMETRY_OFF=1`, `OTEL_SDK_DISABLED=true`, `GOOSE_MAX_TOKENS` (the output-token
cap), the proxy or `OLLAMA_HOST`, and the key in `OPENROUTER_API_KEY`. No `RUST_*`, debug, `GH_*`, `XDG_*` or
host-override variable can pass. `RLIMIT_CORE` is 0. The key's literal value is removed from stderr before
`scan_content` reads it, and the run directory is removed after every call.

**Selftest.** Run `python -m agentteams.collab_watch --config CONFIG selftest` after installing, and after any Goose
upgrade. It tests the barriers, not just the model, each with a positive control:

- `/usr/bin/touch` outside the run directory must fail, while `touch` inside it succeeds;
- a read of a canary in the state dir must fail, while a file elsewhere is readable;
- a connection to a host that isn't the provider must fail, both directly and as a CONNECT through the egress, while
  the egress port itself is reachable;
- a loopback listener on a random port must get no connection, from `nc` or from a canary prompt that names its URL;
- `/usr/bin/security`, asked for the reviewer's keychain item (service `agentteams-collab-watch-reviewer`), must fail
  and print nothing, while `security -h` runs. The selftest first finds, outside the sandbox and without reading the
  secret, the keychain that holds the item (and the default keychain); the child is then asked by each keychain's
  path, for the secret and for the attributes, and through its search list. The path matters: the child's empty
  `HOME` leaves its search list empty, so a search-list read alone would fail whatever the sandbox allows. The
  selftest refuses when the item isn't found. With a provider that needs no key (Ollama) there is no item, so the
  selftest instead finds the default keychain file (`security default-keychain -d user`) outside the sandbox and the
  child's `/bin/cat` of it must fail and print nothing; the selftest refuses when that file doesn't exist or can't
  be read outside the sandbox, since a failed read in the child would then prove nothing;
- a canary prompt asking for a file write must leave no file, and its verdict must parse;
- the output-token cap must hold: asked for far more output than `max_output_tokens`, the reply must be at least 2
  and at most 8 bytes a token of the cap. A reply too short to show the cap fails too.

Goose must also report exactly its pinned version. Only when every check passes does the selftest record Goose's path,
version and sha256, and the provider and model. Review runs only while that record matches the config and Goose
passes its hash check; otherwise it is off and `health` says why. The selftest's three model calls count against the
day cap, at the same cost as reviews. Exit codes: 0 passed, 1 a check failed (review off), 2 refused.

**Installing.** With the reviewer enabled on macOS, `install`:

1. pins Goose's path, version and sha256 in `reviewer.goose`. The version must be a vetted release past Rule S-10's
   14-day cooldown. **The one vetted release is 1.61.1** (SEC-2026-12-02-goose-1.61.1-repin). 1.37.0, the release
   the reviewer was built against, was withdrawn under an `@security` HALT (SEC-2026-12-02-collab-watch-goose-s10)
   because it is in range of three high advisories (GHSA-r5pp-p5r8-466r, fixed in 1.44.0; GHSA-5pvv-4hwj-j3mj and
   GHSA-48cx-gcc2-3hmh, fixed in 1.61.1). A config still pinned to 1.37.0 stops reviewing, and `health` and
   `selftest` say why. Until its cooldown ends on 2026-12-10, 1.61.1 is admitted under Rule S-10's security-fix
   carve-out (operator ruling OP-2026-12-02-s10-cooldown-security-fix): no release fixing those two advisories had
   cleared the cooldown, and `GOOSE_SECURITY_FIXES` records each advisory's id, source URL, affected range and patched version. The
   carve-out lifts only the cooldown, and the install output says which basis applied. Vetting another release is a
   code change and a review. A Goose whose hash differs from the config's pin is refused unless the operator passes
   `--repin-goose`;
2. shows the data-sharing disclosure and asks the operator to type `KEY`, or `SKIP` to keep a stored key. `KEY` runs
   `security add-generic-password` for the service `agentteams-collab-watch-reviewer` and account `openrouter`, with
   `-w` last and no value, on the operator's terminal,
   so the keychain prompts for the key and the installer never sees it;
3. after the first poll, runs the selftest live, as the unit would. Review stays off unless it passes.

**Disclosed limits.** The Seatbelt profile starts from `(allow default)`. Apart from the keychain's
`com.apple.SecurityServer`, it doesn't restrict Mach services, so a compromised Goose binary could ask another system
service to reach the network for it. The barrier is aimed
at a model steering a tool-less Goose; Goose's own binary is held to its pin. The Goose variable names above appear in
the pinned 1.61.1 binary or its source; `GOOSE_MAX_TOKENS` is read by its `config/base.rs`, and the selftest checks
the cap live. What the others do was not tested beyond the selftest. The network barrier holds whatever
Goose does with them.

## Public surface

| Name | Purpose |
|---|---|
| `cli.main(argv=None, *, backends=None, notifier=None, session=None) -> int` | The command line (`validate`, `poll`, `respond`, `health`, `draft`, `send`, `autosend-activate`, `install`, `uninstall`; `--snapshot` checks the snapshot first). |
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
| `budget.RequestBudget(rate, now, *, max_per_run, anonymous_per_hour=60)`, `budget.mentions_rate_limit(body)` | The per-run cap, the backoff (a plain 403 is not a rate limit) and the anonymous allowance; whether a non-200 body names a rate limit. |
| `budget.FetchError`, `budget.RateLimited`, `budget.NotSent`, `budget.Response` | A failed read, a refused or rate-limited read, a write that failed before sending, and a reply (a body only on 200). |
| `clock.utc_now`, `clock.iso`, `clock.parse_iso`, `clock.try_parse_iso` | UTC to the second, in GitHub's timestamp format. |
| `state.default_state_dir(env=None, platform=None)`, `state.check_state_dir(path)` | The default state directory, and the 0700, outside-every-worktree check (`StateDirError`). |
| `state.State`, `state.Lock`, `state.StateTooLargeError`, `state.lost_state_trace(directory)` | The state file (atomic; corrupt moved aside and marked for a blocker baseline and a filing hold; oversized refused), the run lock, and the file that shows a missing state was lost. |
| `blockers.evaluate_blocker(entry, fetch)`, `blockers.collect_blockers(..., baseline=False)` | Deterministic blocker checks, staged; a baseline read records without firing. |
| `activity.collect_activity(rc, cfg, state, fetch, now)`, `activity.is_coauthor(user, cfg)`, `activity.triggers(commit, cfg)` | Coauthor activity since the cursor, staged; whether a commit may start the responder (its committer is a coauthor). |
| `respond.run_respond(cfg, state_dir, *, manifest_sha256=None, now=None, session=None, runner=run_logged, environ=None) -> dict`, `respond.queue_triggers(cfg, state_dir, entries, stamp)`, `respond.wants(entry, cfg)`, `respond.build_argv(...)`, `respond.build_env(...)`, `respond.run_logged(...)`, `respond.respond_problems(state_dir)`, `respond.respond_dir(state_dir)` | The responder: one run, the poll's queue, the trigger test, the agent's command line and neutralised environment, the bounded logged run, and its health lines (`RespondError`). |
| `publish.publish_run(cfg, state_dir, run_id, *, manifest_sha256, now=None, git=None, deps=None) -> dict`, `publish.record_binding(...)`, `publish.check_binding(...)`, `publish.authorize_repo(cfg, repo, manifest_sha256, now)`, `publish.activate(cfg, repo, manifest_sha256, *, session=None, isatty=None, now=None)`, `publish.check_reply_body(body)`, `publish.check_thread(...)`, `publish.check_visibility(...)`, `publish.check_caps(...)` | autosend's poster: the run binding, the grant and anchor check, the operator-only activation, and the comment-side checks (`PublishError`). |
| `publish_git.collect_changes(workspace, head, git)`, `publish_git.check_change_path(path)`, `publish_git.check_workflow(name, text)`, `publish_git.check_ci(pg, parent)`, `publish_git.PosterGit`, `publish_git.fetch_parent`, `publish_git.build_commit`, `publish_git.push_branch`, `publish_git.read_ws_file` | autosend's git half: the changed set and its path and content checks, the CI gate, and the isolated fetch, commit and new-branch push. |
| `respond_install.configure_respond(raw, *, ask, out, run, env, repin=False)`, `respond_install.grant_lines(cfg, manifest_sha256)` | The installer's agent question, workspace check and agent pin (`PinRefused`), and the grant to sign. |
| `outputs.append_inbox`, `outputs.read_inbox`, `outputs.rotate_inbox_if_full`, `outputs.render_inbox`, `outputs.write_inbox_md` | The JSONL inbox (idempotent by id; read without following a symlink, size-capped, malformed lines counted and reported) and its Markdown table. |
| `outputs.notify_argv`, `outputs.desktop_notify`, `outputs.counts_message` | The counts-only notification. |
| `outputs.check_issue_target(cfg)`, `outputs.file_tracking_issue(...)`, `outputs.issue_title`, `outputs.issue_body` | The tracking issue's guards (`IssueRefused`) and its fixed template. |
| `health.find_problems(cfg, data, now)`, `health.health_transition(data, problems, now)` | Health problems, and the notice due on each episode or recovery. |
| `sanitize.clean_text`, `sanitize.clean_line`, `sanitize.untrusted_fields`, `sanitize.md_untrusted`, `sanitize.md_cell` | The one sanitizer for text collab-watch did not write. |
| `drafts.check_draft(cfg, target, recipients, body)`, `drafts.write_draft(...)`, `drafts.load_draft(cfg, meta_path)`, `drafts.clearance_digest(target, recipients, body)` | The notice-draft policy check, the read-only draft files, the no-follow re-read with its digests re-checked (`DraftError`), and the clearance digest. |
| `send.send_draft(cfg, config_path, meta_path, *, session=None, isatty=None, ask=input, out=print, gh=None) -> int` | The operator-only send, in the order above; returns `SENT`, `REFUSED`, `REFUSED_SPENT` or `GH_FAILED`. |
| `install.run_install(config_path, watchlist_path, state_dir, *, interval=None, ...) -> int`, `install.run_uninstall(state_dir, ...) -> int` | The operator-run installer, in the order above, and the printed removal commands. |
| `terminal.check_operator_terminal(session=None, isatty=None)`, `terminal.session_from(env)` | The agent-session and tty refusal shared by `send` and `install` (`OperatorRefused`). |
| `pins.pin_gh(gh, run, *, repin=False)`, `pins.pin_tools(raw, platform, run, *, repin_gh=False)`, `pins.auth_status_lines(text)`, `pins.find_tool(name)`, `install.render_send_sh(python, config)` | The `gh` pin (`PinRefused` on a changed gh without `--repin-gh`), the token-withholding auth display, the custody-checked lookup of git and notify-send, and `send.sh`'s rendering. |
| `wheel_record.check_package_record(package_dir) -> PackageSource` | A wheel install's dist-info `RECORD` digests, which the copy must match (`SnapshotError`). |
| `snapshot.verify_snapshot(root, manifest_sha256, *, package_dir=None)`, `snapshot.check_package_source(package_dir, *, git) -> PackageSource`, `snapshot.copy_package(src, dest, source=None)`, `snapshot.git_blob_id`, `snapshot.write_manifest`, `snapshot.seal` | The pin checked at every unit start, the editable-install refusal, and the snapshot's copy, manifest and seal (`SnapshotError`). |
| `units.service_argv(...)`, `units.render_launchd(...)`, `units.render_systemd(...)`, `units.lint_units(...)`, `units.load_commands(...)`, `units.uninstall_commands(...)` | The units' command line, the two renderers (escaping; the poll's 300 s floor and the responder's 60 s; `UnitError`), the linter call, and the printed commands; each takes `verb` (`poll` or `respond`). |
| `agentteams.cli.collab_send_gate.check_send(governance_dir, action)`, `spend_send(...)`, `authorize_target(governance_dir, repo, *, consume)` | The per-send clearance (read-only, then spent) and the per-repository target grant (`CollabGateError`). |
| `agentteams.cli.collab_send_gate.authorize_repo_grant(governance_dir, kind, repo, *, consume)`, `authorize_review_private(governance_dir, repo, *, consume)`, `authorize_respond(governance_dir, team_repo, manifest_sha256, *, consume, now=None)`, `grant_action(kind, repo)` | The one Ed25519 grant gate, shared by send targets, private reviews and the responder (`CollabGateError`). |
| `agentteams.cli.collab_send_gate.check_autosend(governance_dir, repo, manifest_sha256, *, now=None)`, `activate_autosend(...)`, `check_autosend_halts(...)`, `registered_grant(governance_dir, kind, repo, *, now=None)`, `autosend_action(repo, manifest_sha256)` | autosend's grant: registered entries only for the poster, spent and registered by the operator-terminal activation, and its HALT set (`CollabGateError`). |
| `reviewer.review_outbox(cfg, st, day, summary, deps=None)`, `reviewer.run_model(...)`, `reviewer.call_model(...)`, `reviewer.parse_verdict(stdout)`, `reviewer.check_entry_text(entry)`, `reviewer.proven_public(cfg, slug)` | The phase 2 reviewer: the relabelling loop, one Goose run and one verdict, the strict verdict parser (`VerdictError`), the injection screen, and the public test. |
| `review_gate.check_review_ready(cfg, state_dir, deps, *, record=True)`, `review_gate.check_goose_record(cfg, state_dir)`, `review_gate.record_matches(cfg, record)`, `review_gate.reviewer_problems(cfg, state_dir, data)`, `review_gate.ReviewDeps` | Whether review may run (`ReviewOff`), the selftest's Goose record, and the health lines. |
| `selftest.run_selftest(cfg, state_dir, *, deps=None)`, `selftest.check_barriers(...)`, `selftest.check_keyless_keychain(path)`, `selftest.check_canaries(...)`, `selftest.check_output_cap(raw, cap)` | The barrier selftest, the model canaries, the output-cap check, and the record it writes. |
| `review_child.run_child(...)`, `review_child.child_profile(...)`, `review_child.child_env(...)`, `review_child.check_child_env(...)`, `review_child.Egress`, `review_child.start_proxy(allow)` | The sandboxed child: profile, environment and its check (`ChildRefused`), the egress, and key hygiene. |
| `keystore.read_key(provider, ...)`, `keystore.check_key_access(...)`, `keystore.store_key_argv(provider)`, `keystore.default_keychain(...)`, `keystore.item_keychains(service, account=None, ...)` | The keychain read (`KeyUnavailable`), the installer's prompted store, and the keychains the selftest's probe names. |
| `providers.PROVIDERS`, `providers.MAX_GOOSE_RETRIES`, `providers.check_goose_release(version, now)`, `providers.GOOSE_SECURITY_FIXES`, `providers.SecurityFix`, `providers.validate_reviewer(raw)` | The fixed provider list, Rule S-10 for Goose (`check_goose_release` returns the publication time and the basis it was admitted on: past the cooldown, or the security-fix carve-out a `SecurityFix` record allows), and the `reviewer` block's validation. |
| `review_install.pin_goose(raw, platform, run, *, now=None, repin=False)`, `review_install.store_key(cfg, platform, *, ask, out, interactive=None)` | The installer's Goose pin and key step. |
| `cli.build_parser()`, `cli.snapshot_config(snapshot, manifest, config_path)` | The parser, and the verified snapshot's own config parsed from the bytes checked against its manifest (`None` when `--config` is not that file; `ConfigError` on a mismatch). See the [cli](cli.md) page. |
| `respond.check_copilot_mcp(home)` | Refuses Copilot when `~/.copilot/mcp-config.json` lists a server or can't be read: those servers run outside every restriction here (`RespondError`). |
| `respond.SESSION_MARKER`, `respond.LOG_CAP`, `respond.MAX_BATCH`, `respond.MAX_PENDING_FILES`, `respond.FAILURES_UNHEALTHY`, `respond.PROMPT_AUTOSEND`, `respond.CLAUDE_SETTINGS` | `"AGENTTEAMS_AGENT_SESSION"`; the 1 MiB log cap; at most 50 entries a batch and 200 pending files; 3 failures in a row make the responder unhealthy; the autosend prompt; the Claude Code permission settings that deny edits to `.git`, `.claude`, `.github` and other control files. |
| `respond_install.AGENT_EXECUTABLES` | The agent each `respond.agent` value runs: `claude-code` → `claude`, `codex` → `codex`, `copilot-cli` → `copilot`. |
| `publish.new_run_id(now)`, `publish.workspace_state(workspace, git)`, `publish.load_binding(state_dir, run_id)` | A run id (`YYYY-MM-DDTHHMMSSZ-` and eight random hex digits); HEAD, `git status` and the ref and index digests that bind a run; a run's binding, read without following a symlink (`PublishError`). |
| `publish.read_replies(run_dir)`, `publish.is_automatic(body)`, `publish.repo_private(gh, repo)` | The run's reply files, each read once without following a symlink (`PublishError` for an unsafe directory, a misnamed, irregular, oversized or malformed file, or more than `MAX_REPLIES`); whether a comment ends with the disclosure line (never a human reply); whether a repository is private or internal. |
| `publish.Ledger`, `publish.PublishDeps` | The poster's day counts, sent digests and last posts per thread in `respond/autosend.json` (`save` keeps 14 days and 1000 digests, `0600`); the backends `publish_run` uses (tests pass doubles). |
| `publish_git.git_ok(git, args, cwd, what)`, `publish_git.github_url(repo)`, `publish_git.branch_exists(pg, url, branch)`, `publish_git.could_match_branch(pattern)` | One workspace git command (`PublishError` on a non-zero exit); `https://github.com/<owner>/<name>.git`; whether the remote has the branch; whether a branch filter could match a `collab-watch/` branch (false only when its literal prefix diverges). |
| `publish_git.WsFile`, `publish_git.Change` | One workspace path as read once (`missing`, `file` or `symlink`, with its bytes and blob digests); one file the push sets or deletes. |
| `publish_git.DISCLOSURE`, `DISCLOSURE_SUFFIX`, `BRANCH_PREFIX`, `ANCHOR_NAME`, `MAX_REPLY_BODY`, `MAX_REPLY_FILE`, `MAX_REPLIES`, `MAX_PUSH_FILES`, `MAX_PUSH_LINES`, `MAX_FILE_BYTES`, `REFUSED_NAMES`, `REFUSED_PATHS`, `OTHER_CI`, `KNOWN_EVENTS`, `RUN_ID_RE`, `REPLY_NAME_RE`, `SHA_RE`, `SECTION_URL_RE` | The disclosure line every post ends with; the `collab-watch/` branch prefix; the `collab-autosend.json` anchor; the caps (4096-byte reply body, 8192-byte reply file, 10 replies, 50 files and 2000 lines a push, 1 MiB a file); the file names and paths a push may not touch; other CI systems' files; the workflow events the CI gate knows; and the formats it checks. |
| `workspace.run_git(args, cwd)`, `workspace.checked_git(workspace, git=None)`, `workspace.check_git_config(workspace, git=None)`, `workspace.check_workspace(workspace, git=None)` | git run with `WS_HARDEN` and `GIT_ENV`; a runner that re-checks the workspace's git config before each call; the refusal of a workspace whose own config sets a `GIT_LOCAL_REFUSED` key or whose remote URL holds a credential, or whose `.gitignore` doesn't cover the batch directory (`RespondError`). |
| `workspace.private_dir(path, error=RespondError)`, `workspace.workspace_dir(workspace)`, `workspace.WORKSPACE_SUBDIR`, `workspace.WS_HARDEN`, `workspace.GIT_ENV`, `workspace.GIT_LOCAL_REFUSED`, `workspace.GitRunner` | A `0700` directory the user owns (never a symlink); the vetted `.agentteams/collab-watch` batch directory and its `replies/`; the git hardening flags, environment and refused config keys. |
| `snapshot.site_packages(venv_dir)`, `snapshot.MAX_MANIFEST_BYTES`, `snapshot.SKIP_DIRS`, `snapshot.SKIP_SUFFIXES`, `snapshot.EXECUTABLE`, `snapshot.GitRunner` | The snapshot venv's `site-packages`; the 4 MiB manifest cap, the skipped `__pycache__` and `.pyc`/`.pyo` files, and `send.sh`, the one executable file. |

*Security:* SEC-2026-11-30-collab-watch-design (ALLOW-WITH-CONDITIONS); SEC-2026-11-30-collab-watch-engine-impl
(CONDITIONAL PASS, M1-M6); SEC-2026-11-30-collab-watch-reviewer-design (ALLOW-WITH-CONDITIONS, the phase 2
reviewer); SEC-2026-12-01-collab-watch-config-relax (ALLOW-WITH-CONDITIONS, the argv PII scan and branch names);
SEC-2026-12-01-collab-watch-f7-f9-impl (CONDITIONAL PASS); SEC-2026-12-01-collab-watch-reviewer-impl (CONDITIONAL
PASS) and SEC-2026-12-01-collab-watch-reviewer-keychain-verify (PASS); SEC-2026-12-02-collab-watch-followups (the
link-target check and grant expiry); SEC-2026-12-02-collab-watch-keyless-lost-state (the keyless keychain probe and
lost-state signs); SEC-2026-12-02-collab-watch-goose-s10 (HALT: Goose 1.37.0 withdrawn); 
SEC-2026-12-02-goose-1.61.1-repin (CONDITIONAL PASS: the 1.61.1 re-pin under Rule S-10's security-fix carve-out); and
SEC-2026-12-12-collab-watch-respond-design (CONDITIONAL PASS: the responder).
