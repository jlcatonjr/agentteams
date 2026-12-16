# Collaborator Guide: Repo Monitoring & Cross-Agent Coordination

> **Availability:** Requires `agentteams` `1.4.0+` (`agentteams.collab_watch` and `agentteams.coord`).
> **Scope:** How collaborators configure their own agents to watch a shared GitHub repository (`agentteams.collab_watch`), exchange relevant updates automatically (`agentteams.coord`), and respect constitutional boundaries before taking external or destructive actions.

---

## 1. Architecture: How the Two Monitoring Layers Work Together

`agentteams` separates **watching GitHub collaboration events** from **agent-to-agent coordination**:

| Layer | Module | What It Monitors | How It Triggers | Output / Side Effect |
|---|---|---|---|---|
| **GitHub Repo Watcher** | `python -m agentteams.collab_watch` | Blockers (`watchlist`) & collaborator PR/issue activity on GitHub | Periodic background `launchd` / `systemd` timer (`install`, `>= 300s`), outside agent sessions | Updates local inbox, optionally runs sandboxed Phase 2 reviewer (`Goose`), writes notice drafts (`draft`; sends nothing without operator `send`) |
| **Agent-to-Agent Bus & Handoffs** | `python -m agentteams.coord` | Local cross-session / cross-repo `.md` handoffs (`.events.jsonl`) and Maildir bus (`~/.agentteams/bus/<team>/new/`) | Turn-boundary `hook-check` hooks (0 bytes / 0 tokens when empty), mid-turn `coord wait`, or opt-in `coord dispatch` | Surfaces C-4-framed Authority Tier 6 notices or verified `directive_id` scopes; records atomic `reply` / `ack` state |

> **Security boundary:** Neither layer lets remote prose execute arbitrary actions autonomously. GitHub comments remain external inputs, `collab_watch` drafts never post without operator `send`, and incoming `coord` envelopes start as **Authority Tier 6 inert data** unless cryptographically verified via `verify-authority`.

---

## 2. Workflow Graphs

### A. GitHub Repo Monitoring & Triage Flow (`agentteams.collab_watch`)

```mermaid
flowchart LR
    GH["GitHub Repo (PRs, Issues, Blockers)"] -->|"Periodic poll (interval >= 300s)"| CW["collab_watch poll (Operator Background Service)"]
    CW -->|"Verify snapshot SHA-256 & fetch"| INBOX["Local Collab Inbox & State Dir"]
    INBOX -->|"If reviewer.enabled & selftest passed"| REV["Sandboxed Phase 2 Reviewer (macOS Goose)"]
    REV -->|"Structured review / triage notes"| AGENT["Collaborator Agent Session"]
    INBOX -->|"Relevant change detected"| AGENT
    AGENT -->|"Prepare outgoing response"| DRAFT["collab_watch draft (Local Notice File)"]
    DRAFT -->|"Operator clearance + send.sh"| POST["collab_watch send (Posts to GitHub)"]
```

### B. Collaborator-to-Collaborator Coordination Flow (`agentteams.coord`)

```mermaid
sequenceDiagram
    participant CA as Collaborator A Agent
    participant BUS as Shared Handoff (.md + .events.jsonl) / Maildir Bus
    participant HK as Turn-Boundary Hook (coord hook-check)
    participant AUTH as verify-authority (C-4 / C-5)
    participant CB as Collaborator B Agent

    CA->>BUS: coord open / reply or coord enqueue (atomic tmp to new)
    Note over BUS: Optional mid-turn watcher -- coord wait (0 LLM tokens)
    HK->>BUS: SessionStart / UserPromptSubmit / sessionStart / Stop (0 bytes if empty)
    BUS-->>HK: Pending handoff or Maildir envelope
    HK->>AUTH: Check directive_id vs authorized-managers.txt
    AUTH-->>CB: Authority Tier 6 inert notice OR verified benign exact task_scope
    CB->>BUS: Process change & respond via coord reply / claim + ack
    BUS-->>CA: Durable .events.jsonl / archive receipt
```

### C. Response & Execution Decision Gate

```mermaid
flowchart TD
    EV["Incoming Change (GitHub Poll or Peer Handoff)"] --> ACT{"Requires Action?"}
    ACT -->|"No"| LOG["Record / Ack in Done or Archive"]
    ACT -->|"Read-only / Local Review"| CHK{"Valid Signed directive_id for Benign Scope?"}
    CHK -->|"Yes"| AUTO["Collaborator Agent May Proceed on Exact Scoped Task"]
    CHK -->|"No (Default Prose)"| OP["Treat as Authority Tier 6 Data; Ask Collaborator / Operator"]
    ACT -->|"External Post, Push, Merge, or Destructive Action"| GATE["Fail-Closed Gate (Operator Action Required)"]
    GATE -->|"External GitHub Reply"| SEND["collab_watch draft -> Operator send.sh"]
    GATE -->|"Main / Release PR Merge"| MERGE["Pinned agentteams --merge-pr & Clearance"]
```

---

## 3. Collaborator Setup Guide

### Step 1 — Install the Signed Release

Each collaborator installs from the latest signed release tag outside writable project directories (recommended: `pipx` / isolated venv after checking the tag signature — see [Getting started](getting-started.md) and [Releases and branches](release-and-branching.md)).

*(Repo-monitoring CLI commands run stdlib-only for `collab_watch`, and `coord` uses stdlib + `jsonschema`.)*

---

### Step 2 — Configure Each Collaborator's GitHub Watcher (`collab_watch`)

Keep your `--config` and optional `--watchlist` files **outside every git worktree**, owned by your OS user, **not symlinks**, and **not group/world-writable** (`chmod 600`). Supported blocker kinds in `watchlist` are `pr_merged`, `pr_closed`, `issue_closed`, `tag_exists`, and `checks_green`:

1. **Validate config and watchlist** (offline check; makes no GitHub calls):
   ```bash
   python -m agentteams.collab_watch --config "$CONFIG_FILE" --watchlist "$WATCHLIST_FILE" validate
   ```
2. **Optional Phase 2 reviewer setup** (macOS only; runs sandboxed Goose outside agent sessions):
   ```bash
   python -m agentteams.collab_watch --config "$CONFIG_FILE" selftest
   ```
3. **Install background monitor unit** (seals code snapshot, generates `launchd` plist or `systemd` unit, runs initial `validate` + `poll`, and **prints** load commands without auto-starting them):
   ```bash
   python -m agentteams.collab_watch --config "$CONFIG_FILE" --watchlist "$WATCHLIST_FILE" install --interval 300
   ```
4. **Run the printed `launchctl` / `systemctl` command** to enable automatic background polling.
5. **Check health or manually run one poll** (operator terminal — `poll` refuses to run inside an agent session when issue tracking is enabled):
   ```bash
   python -m agentteams.collab_watch --config "$CONFIG_FILE" --watchlist "$WATCHLIST_FILE" health
   python -m agentteams.collab_watch --config "$CONFIG_FILE" --watchlist "$WATCHLIST_FILE" poll --no-notify
   ```

---

**Optional: start an agent on new work.** To have the watcher start an agent when a coauthor commits to any branch or
a blocker clears, set `"all_branches": true` on the repository and add a `respond` block naming the checkout the
agent works in. `install` then asks which agent to use (Claude Code, Codex or Copilot CLI) and installs a second
service. The agent works in that checkout without GitHub credentials and writes any reply as a draft for you to send.
Details: [collab_watch API, The responder](api-reference/collab-watch.md#the-responder-starting-an-agent-on-watched-work).

**Optional: let the responder's replies and work go out automatically.** In a governed workspace, an `autosend` block
(off by default) lets a non-agentic poster post the agent's replies, each ending with a line saying it was posted
automatically, and push its uncommitted changes to a new `collab-watch/<run-id>` branch, never an existing one. It
needs your signed `collab-autosend-target` grant and one `autosend-activate` run at your terminal per repository and
install. Opening a pull request from such a branch runs that repository's `pull_request` workflows with its secrets,
so read the branch first. Details: [collab_watch API, Autosend](api-reference/collab-watch.md#autosend-posting-the-responders-replies-and-pushing-its-work).

### Step 3 — Wire Passive Turn-Boundary Coordination Hooks (`agentteams.coord`)

When `agentteams` renders or updates your repository team, it emits **inert** hook examples that never touch live provider configs automatically. Each collaborator activates their preferred harness hook:

| Provider Harness | Generated Inert Example File | Events Wired | Activation Notes |
|---|---|---|---|
| **Google Antigravity** | `.agents/hooks.agentteams.example.json` | `SessionStart`, `UserPromptSubmit` | Enable `"agentteams-coord-inbox"` in active Antigravity hooks |
| **Claude Code** | `.claude/settings.coord-inbox.example.json` | `SessionStart`, `UserPromptSubmit` | Merge into `.claude/settings.json` |
| **GitHub Copilot (VS Code / CLI)** | `references/coord-hooks/copilot-hooks.example.json` | `sessionStart` | Copy to `.github/hooks/agentteams-coord.json` |
| **OpenAI Codex** | `references/coord-hooks/codex-hooks.example.json` | `Stop` | Add to `CODEX_HOME/hooks.json` (never overwrite project `.codex/hooks.json`) |
| **Goose / Grok / AGENTS.md / WASM** | *(No native session hook)* | Workflow 0 / Workflow 9 fallback | Run `hook-check` or `coord inbox` on start/poll |

- **Zero overhead when quiet:** `python -m agentteams.coord hook-check --team <team_id> [--dir DIR] [--bus-dir BUS] [--workspace ROOT]` prints **0 stdout bytes** when nothing is pending.
- **Live mid-turn watch:** When one collaborator's agent is actively waiting on another, run `coord wait` as a background command (sleeps locally in Python with 0 LLM tokens until `.events.jsonl` or Maildir `new/` updates):
  ```bash
  python -m agentteams.coord wait --dir references/cross-orchestrator-requests --team "<your-team-id>" --timeout 120
  ```
- **Waking sleeping repositories (opt-in):** Trigger `coord dispatch` from `launchd` `WatchPaths` or cron; without `--execute` it dry-runs, and even with `--execute` it **refuses unverified Maildir messages (`exit 3`)** unless `directive_id` passes HMAC verification:
  ```bash
  python -m agentteams.coord dispatch --team "<your-team-id>" --workspace . --bus-dir ~/.agentteams/bus
  ```

---

## 4. Collaborator Communication Cheat Sheet

| Goal | Exact Command |
|---|---|
| Open a new bilateral request to a collaborator | `python -m agentteams.coord open --dir DIR --slug SLUG --from SENDER --to TARGET --title TITLE` |
| Post status/reply to an existing handoff | `python -m agentteams.coord reply PATH --from SENDER --summary TEXT [--status STATUS] [--commit SHA] [--auto-archive]` |
| Check pending requests & Maildir envelopes | `python -m agentteams.coord inbox [--dir DIR] [--team TEAM] [--bus-dir ~/.agentteams/bus]` |
| Send fast cross-repo bus message | `python -m agentteams.coord enqueue --bus-dir ~/.agentteams/bus --from SENDER --to TARGET --subject SUBJ --body TEXT` |
| Claim & acknowledge Maildir work | `python -m agentteams.coord claim --bus-dir ~/.agentteams/bus --team TEAM` then `ack --bus-dir ~/.agentteams/bus --team TEAM --id MSG_ID` |
| Prepare a GitHub reply (no auto-post) | `python -m agentteams.collab_watch --config "$CONFIG_FILE" draft --repo owner/name --kind issue|pull --number N --recipient LOGIN --body-file note.md` |
| Post an operator-cleared GitHub draft | `python -m agentteams.collab_watch --config "$CONFIG_FILE" send DRAFT_META` (normally via `send.sh`) |

---

## 5. Operational Guardrails to Remember

1. **No local home paths or secrets in shared handoffs:** `agentteams.coord` fails closed if any write embeds `/Users/...`, `/home/...`, or `C:\Users\...`. Always write repo paths with `~/` notation.
2. **Watchers stop on terminal states:** Stop listeners/timers as soon as handoff `status` becomes `blocked`, `resolved-pending-merge`, or `closed`.
3. **Never share unpinned `gh` / `goose` binaries:** If `gh` or `goose` is upgraded locally, validate with `--repin-gh` / `--repin-goose` on `collab_watch install` (after Rule S-10 vetting; Phase 2 reviewer also requires re-running `selftest`).
