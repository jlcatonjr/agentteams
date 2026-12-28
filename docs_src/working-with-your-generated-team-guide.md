# Working with Your Generated Team

## When to Use This Guide

Read this guide if you:

- Have just generated an agent team with AgentTeams and want to know how to use it effectively day-to-day
- Want to understand how plan documentation (`plans/`) integrates with your team's orchestrator
- Need to understand when to invoke `@adversarial` vs `@conflict-auditor` vs other governance agents
- Want to use work summary reporting to track session output across days and weeks

---

## The Generated Team Structure

When AgentTeams generates a team, every team includes a four-tier hierarchy:

1. **Orchestrator** — routes all work, enforces constitutional rules, closes sessions
2. **Governance agents** — cross-cutting concerns (security, hygiene, adversarial review, conflict audit, etc.)
3. **Domain agents** — production workflows (producing, auditing, converting, compiling)
4. **Workstream experts** — one per project component

See [How It Works](how-it-works.md) for architecture details. This guide focuses on day-to-day operation.

---

## How Sessions Work

A session begins when you invoke the orchestrator (or a domain agent directly) with a task. For multi-step tasks, the orchestrator:

1. Generates a plan before executing any step
2. Routes each step to the appropriate domain agent
3. After each step, audits remaining steps with governance agents
4. Closes the session with a conflict audit and Final Check

You do not need to manage this flow manually — the orchestrator handles it. What you should know is when and why the plan artifacts end up in `plans/`.

---

## Plan Documentation

### Where Plans Live

For every task involving two or more implementation steps, the orchestrator creates:

- `plans/YYYY-Www/<plan-slug>.plan.md` — summary: goal, agent sequence, success criteria, rollback notes
- `plans/YYYY-Www/<plan-slug>.steps.csv` — step-by-step record

The ISO week folder (`YYYY-Www`) is created automatically if it does not exist. `plans/` is a tracked folder:
both files are committed before the session closes, after secrets (`@security` Rule S-1) and machine paths and
other machine-specific details (Rule S-8) are removed. Do not add `plans/` to `.gitignore`. With agentteams' git
hooks installed, the pre-commit hook scans the staged `plans/` files and refuses a commit with a high-severity
finding. A brief that sets `legacy_plan_folder: true` keeps the earlier `tmp/by-week/` wording instead.

Teams generated before this rule saved plans in `tmp/by-week/YYYY-Www/`, which most repositories ignore. Those
plans are still read. After `agentteams --update --merge`, the team's instruction file carries a
fenced "Plans are committed" section that sends new plans to `plans/`; the team's own numbered plan rule is
not rewritten (the merge prints a notice that it differs from the template), so edit it to name `plans/` when you
are ready. Once `plans/` has a week folder, the Final Check's session scan reports a plan left untracked or written
to `tmp/by-week/` for that week or a later one. Moving older plans is optional; clear the move with `@security`
first, like any bulk move.

### Steps CSV Format

Each row in the steps file has these required columns, plus an optional `depends_on`:

```
step,agent,action,inputs,outputs,status,notes[,depends_on]
```

| Column | Values |
|---|---|
| `status` | `pending`, `in_progress`, `done`, `blocked` |
| `notes` | Additional context, blockers, or deviation notes |
| `depends_on` *(optional)* | Space- or comma-separated `step` ids this row depends on. Empty = no prerequisite. Enables parallelization analysis. |

After each step completes, the orchestrator updates `status` to `done` and runs the remaining `pending` rows through `@adversarial` and `@conflict-auditor` before proceeding to the next step (or wave).

### Parallel Execution of Independent Steps

If you add the optional `depends_on` column and fill `inputs`/`outputs` with concrete repo-relative paths, the orchestrator can identify steps whose domains are **independent** and dispatch them together as a **wave** instead of strictly one at a time (Workflow 0A — Parallelization Analysis). Compute the schedule yourself with:

```
python -m agentteams.parallel_plan plans/YYYY-Www/<plan-slug>.steps.csv
```

Independence is conservative and fail-safe: steps share a wave only when their read/write footprints are disjoint and neither touches shared mutable state (git, databases, locks, the network, migrations). Destructive, cross-repository, and `--bridge-refresh` steps always run alone. Actual concurrency happens only where the host runtime supports concurrent subagents (e.g. Claude's `agent` tool); elsewhere the independent set is surfaced as an "any-order" recommendation. The per-step `@conflict-auditor` cadence is preserved (run per member at wave join). Full contract: `references/parallelization.reference.md`.

### Ordering Items by Net Benefit

When a plan or metaplan holds two or more development or remediation items, each item is rated
1–5 for **severity** (how bad it is to leave the gap open), **breadth** (how much it touches) and
**cost** (what fixing it takes), plus an optional **confidence** p. Each rating gets a one-line
rationale. The items then run in descending expected net benefit, `p·S·B − cost_points(C)`, where
the cost points are 1, 2, 4, 8 and 16. Dependencies still come first.

Add `severity`, `breadth`, `cost` and `confidence` columns, with a rationale column for each
(`rationale_s`, `rationale_b`, `rationale_c`, `rationale_p`), to the steps CSV. Mark integration and
closeout rows `kind=closing`. Then run:

```bash
python -m agentteams.plan_priority plans/YYYY-Www/<plan-slug>.steps.csv
python -m agentteams.parallel_plan plans/YYYY-Www/<plan-slug>.steps.csv --priority
```

- **Safety floor.** An item rated severity 5 is never pushed below the `next` band, however costly
  it is.
- **Pins.** Only you, the operator, can pin an item ahead of the computed order: write
  `operator:<YYYY-MM-DD>:<reason>` in the `pin` column.
- **Ratings freeze.** Ratings and the dependency edges between rated items are frozen when the
  plan's pre-execution audit closes. A later change is recorded in `notes`.

Full rubric: `references/net-benefit-prioritization.reference.md`.

### Complex Requests: Item Plans and a Metaplan

When a request bundles two or more separable items (several features, defects, or audit findings), the orchestrator runs Workflow 0C. It writes one development or remediation plan per item, then a metaplan, `plans/YYYY-Www/<meta-slug>.plan.md` + `.steps.csv`, with one row per item plan, and schedules them with `agentteams.parallel_plan`. `@adversarial` and `@conflict-auditor` audit the metaplan and every item plan, and the plans are revised on their findings before any implementation starts. Implementation then runs in rounds: independent items advance together, and a destructive, cross-repository, shared-state or operator step runs alone.

### Keeping the API Current After Each Change

The `pre-commit` hook that `agentteams --update` installs also checks each commit for API impact: Python modules or public functions, classes and methods added, removed, renamed or re-signed; command-line options or subcommands added or removed; schemas changed; and other files added, removed or renamed (outside docs, tests and work records). It prints a one-line summary, plus a line for each changed module whose API documentation page was not updated, is missing for a new public module, or misses added names or still mentions removed ones. It does not block the commit unless you opt into strict mode with `git config agentteams.apiDocsStrict true`; then a commit that changes a module's API without updating its page (or adds a public module with new public names and no page) fails until you stage the page or bypass it with `git commit --no-verify`. Before the session closes, Workflow 11 runs `python -m agentteams.api_impact status` over the branch's commits. For each commit not yet reviewed, the orchestrator's API Impact Review updates the API documentation, audits every file that mentions what changed (plus the agent docs, references, templates and tests around it), revises them on the findings, and records the review in `references/api-impact-reviews/`. That ledger is committed, so the review shows in the pull request. Full contract: `references/api-impact.reference.md`.

### Decisions You Are Asked to Make

When the orchestrator reaches a decision only you can make (a preference, a trade-off, an approval, a fork that would be costly to undo), it asks through your host's interactive selection interface: `AskUserQuestion` in Claude Code, `ask_question` in Google Antigravity (Gemini), `vscode/askQuestions` in VS Code Copilot, `ask_user` in Copilot CLI, `request_user_input` in Codex Plan mode. You get its 2–4 best options with the recommended one first, each with a line on what it leads to; you can always choose "Other" and type an answer instead. It does not ask about things it can look up, choices with a conventional default, or whether to proceed with a plan it has already audited. Subagents route their decisions to the agent you are talking to, so the questions come from one place. Where no picker is available, the same question arrives as a numbered list. In a non-interactive run the question, its options and the recommendation go to `references/orchestrator-escalation.log.csv` for your review; approvals are never assumed, and other decisions take the recommendation only when it is reversible. Full contract: `references/operator-decision.reference.md`.

### Reviewing Plan Status

You can review plans at any time by asking:

> "Show plan status" or "Review plan progress"

The orchestrator runs Workflow 10, which reads all `.plan.md` and `.steps.csv` files, summarizes status, and surfaces any blocked steps.

### When Plans Complete

When all rows reach `done`, the orchestrator invokes `@work-summarizer` to append the plan's outcomes to `workSummaries/daily/YYYY-MM-DD.md` before closing out the session.

---

## Work Summary Reporting

### Daily Summaries

`workSummaries/daily/YYYY-MM-DD.md` accumulates plan outcomes for each day. You can generate or update a summary at any time:

> "Summarize today's work" or "Daily summary for 2026-05-11"

The orchestrator invokes `@work-summarizer`, which reads:
- `plans/` plan artifacts for the current week, then earlier ones in `tmp/by-week/`
- Legacy undated plans in `tmp/` (fallback)
- Git history and diffs for the day

The summary is then passed through `@technical-validator` (verify commit hashes and paths), `@adversarial` (presupposition audit), and `@conflict-auditor` (consistency check) before being written.

### Weekly and Monthly Summaries

> "Weekly summary for 2026-W20" or "Monthly summary for 2026-05"

Weekly summaries aggregate daily summaries. Monthly summaries aggregate weekly ones. Both pass through the same audit chain.

### Automatic Daily Summaries on Claude Code (optional)

A Claude team that has `@work-summarizer` also receives an optional Stop hook:

- `.claude/hooks/work-summary-stop.py`, the launcher;
- `.claude/settings.worksummary.example.json`, the `Stop` block that wires it.

It does nothing until you merge that block into your `.claude/settings.json`. agentteams never writes that file. The
block is kept apart from `settings.hooks.example.json`, so wiring the constitutional gate does not switch it on.

Once wired, each time a session stops the launcher checks whether today's daily summary is out of date:

- **a day with commits** is current when the summary has a `## Plans Implemented` section and already covers the
  latest commit (it names the commit's short hash, or the hook's last successful run was for that commit);
- **a planning-only day** is current when a summary exists and no plan file under `plans/` or `tmp/by-week/` has changed since
  the last successful run.

Only when the summary is out of date does it run `@work-summarizer`, in the background, as an ordinary Claude Code
run on your account. A failed run is not retried for 30 minutes.

**The run leaves no conversation behind.** It is started with `--no-session-persistence`, so Claude Code saves no
session and no session list shows it. The launcher keeps its own record instead, outside the project, in
`~/.claude/logs/agentteams-work-summary/<project>-<hash>/` (under `CLAUDE_CONFIG_DIR` when that is set, or wherever
`AGENTTEAMS_WS_RUN_DIR` points). The files are readable by you only:

- `hook.log`, one line per decision (skip, run, failure);
- `runs/YYYY-MM-DD/HHMMSS.jsonl`, the full output of each run, deleted after 14 days.

Claude Code saves no transcript for the run. When the run calls an agent, Claude Code still leaves a small folder
of agent metadata stubs under `~/.claude/projects/`. No session list shows them.

**The unattended run has six tools and no others:** Read, Grep, Glob, Agent, Edit and Write. The launcher caps the
tool set with `--tools`, so nothing else exists in the run or in the agents it calls: no shell, no web tools, no
cross-session messaging, no scheduled or remote triggers, no worktree creation. Those last ones need no permission
in Claude Code, so only the cap removes them. The launcher collects the git evidence itself and hands it over as a
file. No MCP server is loaded.

Within those six tools the run is in `dontAsk` permission mode, which cannot be changed, and is granted reads,
searches, the Agent tool and writes under `workSummaries/` only. That grant adds to the allow rules in your own
settings; it cannot cap them. Two things deal with that:

- **deny rules, which win over every allow rule,** block credential files such as `~/.ssh` and `.env` and edits
  under `.claude/` and `.github/`. A broad rule in your settings such as `Bash(python3 *)` does nothing here,
  because the run has no shell;
- **the launcher refuses to launch** if your user, project or local settings allow `Edit` or `Write` outside
  `workSummaries/`, or allow a tool it does not know. It writes the first offending rule to `hook.log`.

**The wiring command checks the script before running it.** The `Stop` block carries the SHA-256 of the launcher as
emitted. On every Stop it reads `.claude/hooks/work-summary-stop.py` once, hashes those bytes and runs those same bytes
only on a match; otherwise it
shows an error and launches nothing. After `--update --merge` changes the launcher, review it and merge the block
again.

Before you wire it, know what it is: each run uses your account, reads commit messages and plan files that other
people may have written, and runs outside the OS sandbox, as every hook does. The list of denied credential files
cannot be complete, so look at the `workSummaries/` diff before you push. Check the first live run. If your summarizer needs more, set `AGENTTEAMS_WS_ALLOWED_TOOLS`; do
not edit the script, because `--update --merge` replaces it.

| Setting | Effect |
|---------|--------|
| `AGENTTEAMS_WS_KEEP_DAYS` | Days to keep run output (default 14; `0` keeps none). |
| `AGENTTEAMS_WS_RETRY_S` | Wait after a failed run (default 1800 seconds). |
| `AGENTTEAMS_WS_TIMEOUT` | Longest a run may take (default 420 seconds). |
| `AGENTTEAMS_WS_ALLOWED_TOOLS` | Replaces the default tool grant. The deny rules still win, so it cannot grant a shell. |
| `AGENTTEAMS_WS_EVIDENCE_DAYS` | Days of git history in the evidence file (default 8). |
| `AGENTTEAMS_WS_RUN_DIR` | Where the log, state and run output are kept. |
| `AGENTTEAMS_WS_CLAUDE_BIN` | The `claude` executable to run (default: the one on `PATH`). |
| `AGENTTEAMS_WS_DISABLE=1` | Switches the hook off without unwiring it. |
| `extra.md` in the run folder | Project-specific instructions appended to the summarizer's prompt. It is read from your configuration directory, never from the repository, so a branch or pull request cannot plant it. |

A scheduler can call it directly: `python3 .claude/hooks/work-summary-stop.py --foreground --project <root>`.

If you already run a user-level Stop hook that launches a summarizer for the same project, take that project out of
it before wiring this one. Otherwise both launch.

---

## Counting How Often Each Gate Runs (optional, Claude Code)

A Claude team that has `@devops-bloat` also receives an optional hook that counts agent calls, so a process
review can say how often each audit or review agent ran. It is off until you merge
`.claude/settings.gatefirings.example.json` into your `.claude/settings.json`. It records the time, the agent's
slug and a short hash of the session id, in a file outside the repository, and nothing else. See
[`gate_catch_ledger`](api-reference/gate-catch-ledger.md#the-gate-firing-counter).

## Reviewing One-Off Scripts

Sessions leave scripts behind: a query written for one question, a driver copied and adjusted each week. Ask
`@code-hygiene` or `@orchestrator` for a script review when the same logic keeps being written again.

The team follows `references/script-consolidation.reference.md`. It lists the phases, the brief each reviewer
works to, and two audits of the result. Two things in it are worth knowing as the operator:

- **Every coverage verdict names the branch it was read from.** A checkout can lag the default branch, so a tool
  reported as missing may already exist. The team runs `python -m agentteams.ref_branch <repository>` and puts
  its line beside each verdict. If the last fetch is old, fetch and ask again.
- **Where a promoted tool should live is yours to decide.** The reference ends with a `Placement Decision Rule`
  section that `--update` never overwrites. Record there which kind of tool goes to which repository and how
  it reaches the places that run it.

The review gathers evidence and proposes a plan. It does not decide whether a script breaks a rule.

## When to Invoke Governance Agents Directly

For most work, you should let the orchestrator route to governance agents automatically. However, you can invoke them directly when needed:

| Situation | Agent to invoke |
|---|---|
| You added a new agent file and want to check for duplicated scope | `@conflict-auditor` |
| You are about to delete files or make bulk edits to 3+ files | `@security` (required by Constitutional Rule #1) |
| A task plan has hidden assumptions you want challenged before execution | `@adversarial` |
| Agent documentation seems out of date after recent code changes | `@agent-updater` |
| There are duplicate or orphaned files that should be cleaned up | `@code-hygiene` |
| You need to commit, push, or merge changes | `@git-operations` |

### When to Use `@adversarial`

The adversarial agent challenges presuppositions in plans and technical claims — not prose quality or style. Invoke it when:

- A plan involves irreversible or cross-cutting changes
- You are about to execute based on a claim that hasn't been verified against source files
- A team member (or another agent) is confident about something that hasn't been checked

Do not invoke `@adversarial` as a substitute for factual verification — use `@technical-validator` for that.

### When to Use `@conflict-auditor`

The conflict auditor detects contradictions across agent files and documentation. Invoke it after:

- Any session modifying two or more files (required by Constitutional Rule #3)
- Adding new agents, routing rows, or workflow extensions
- Updating the authority hierarchy or constitutional rules

---

## The Append-Only Conflict Log

Conflict-audit findings are typically maintained under `references/conflict-log.csv` in generated teams. Keep this log append-only in your operating process so resolved findings remain visible in the audit trail.

### Reading the Conflict Log

Each row contains:

```
id,session_date,file,finding_type,description,resolution,status
```

Rows with `status = open` require action. Rows with `status = resolved` are historical record.

To review open conflicts:

> "What are the open conflict audit findings?"

The orchestrator will read the latest conflict-log CSV entries and surface any `open` rows.

---

## Final Check (Workflow 11)

At the close of every multi-step session, the orchestrator runs a Final Check that:

1. Reads the current plan's steps file and lists any `pending` or `blocked` rows
2. Creates sub-plans for unresolved items
3. Scans `CHANGELOG.md` for `Known Issues` headings
4. Checks `git status` for untracked files in `tmp/` or modified files outside the plan's scope
5. Invokes `@adversarial` and `@conflict-auditor` on the findings
6. Presents audited summaries as a numbered list

You do not need to run Final Check manually — the orchestrator invokes it automatically at the close of every workflow execution. If you want to trigger it explicitly:

> "Run a final check" or "Close out this session"

---

## Best Practices

- **Let the orchestrator route work.** Direct agent invocations bypass the constitutional rules checks and audit chains. Only invoke agents directly when you have a specific reason to.
- **Use "show plan status" frequently.** Reviewing `pending` steps before starting a session saves you from re-doing work that was already planned but not started.
- **Keep `references/adjacent-repos.md` current.** Out-of-date registry entries cause Protocol 1 assessments to miss affected repos. Run a registry maintenance pass after any fleet update.
- **Review AI-enriched values in `references/defaults-audit.csv` before committing.** Values with `ai_filled` status are suggestions — verify them against your actual project before treating them as final.
- **Commit before migration; do not pre-create the migration tag.** If you run `--migrate`, ensure your working tree is clean and let the command create `pre-fencing-snapshot` automatically.
