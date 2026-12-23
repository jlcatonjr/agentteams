# Cross-Repository Coordination

## When to Use This Guide

Read this guide if you:

- Need to update agent infrastructure in more than one repository after an AgentTeams template change
- Are using `@repo-liaison` and want to understand the three protocols
- Manage `references/adjacent-repos.md` and need to know how to add, update, or audit entries
- Want to run fleet-wide updates across all repositories in your registry

For security clearance requirements when writing to adjacent repositories, see the [Security Hardening Guide](security-hardening-guide.md).

---

## The Adjacent Repository Registry

`references/adjacent-repos.md` is the authoritative registry of all repositories that may be affected by cross-repository operations. It is used by generated orchestrator governance workflows (especially Workflow 9) as the coordination source of truth.

### Registry Entry Format

| Field | Description |
|---|---|
| `repo_path` | Absolute filesystem path to the repository root |
| `agent_infra_path` | Relative path to agent infrastructure directory (e.g. `.github/agents/`) |
| `relationship` | `primary`, `secondary`, `mirror`, `vendor`, `fork`, or `archive` |
| `orchestrator_present` | Boolean — whether the repo has its own `orchestrator.agent.md` |
| `update_scope` | `full_update`, `security_only`, `manual_review`, or `excluded` |
| `approval_gate` | Agent responsible for approving updates (`orchestrator`, `repo-liaison`, `repo_owner`) |
| `last_audit_date` | ISO date of last scope audit |
| `notes` | Governance or special-handling notes |

### Update Scope Values

| Scope | Meaning |
|---|---|
| `full_update` | `--update --merge --yes` may be run without per-repo confirmation |
| `security_only` | Only security-related template sections may be updated |
| `manual_review` | Every proposed change must be reviewed and explicitly approved |
| `excluded` | Repository is out of scope for all automated updates |

---

## The Three `@repo-liaison` Protocols

### Protocol 1 — Impact Assessment

**When:** Before any action that might modify files outside this project's output directory.

The liaison assesses:
1. Which adjacent repos are potentially affected
2. What their current `update_scope` and `approval_gate` values are
3. Whether an orchestrator is present in each repo (affects coordination path)

Output: an Impact Report listing each affected repo with its scope and required approval path.

### Protocol 2 — Direct Cross-Repo Writes (Retired under R1 / Invariant I-2)

> **R1 / Invariant I-2 Notice:** `@repo-liaison` is narrowed across all surfaces to `tools: ['read', 'search']` (zero file-edit, zero shell/exec, zero subagent-spawn). Direct cross-repository Protocol 2 file writes are **retired**. Cross-repository handoffs now follow **Rule S-2** (commit specifications inside the sender's own repository under `references/cross-orchestrator-requests/` and exchange `~/`-relative `artifact_path` + `SHA-256` pointers via `coord_enqueue` / `coord_read_pointer`), while **Invariant I-1** confines OS-sandboxed Mode 2 workers strictly to their own target repository.

For historical single-repo updates that still require an operator-mediated local edit, `@repo-liaison` drafts the impact assessment (Protocol 1) and hands off to `@orchestrator`, which routes any destructive or cross-repository clearance through `@security` and logs entries in `references/adjacent-repos-coordination-log.csv`.

### Protocol 3 — Orchestrator-to-Orchestrator Coordination

**When:** An adjacent repo has its own `orchestrator.agent.md` (i.e. `orchestrator_present = true`).

Direct writes to the adjacent orchestrator's governance files are not permitted without the other orchestrator's review. The liaison:
1. Drafts a Coordination Request — a structured summary of the proposed change, rationale, and affected files
2. Surfaces the Coordination Request to the user for approval before proceeding
3. If the adjacent orchestrator context is available in the session, presents the request for routing review there as well

---

## Fleet Updates

A fleet update runs `--update --merge` against every `full_update`-scoped repository in the registry in a single coordinated session.

### Pre-Flight

1. Read `references/adjacent-repos.md` — identify all `full_update` entries
2. For each repo, confirm `agent_infra_path` exists on disk
3. Run `--check` against each repo to identify which are stale (skip fresh repos to reduce write surface)

### Execution (per stale repo)

```bash
agentteams \
  --description <repo>/brief.json \
  --project <repo> \
  --framework <repo_framework> \
  --update --merge --yes
```

`--yes` suppresses the per-file interactive confirmation prompt for batch runs. Only use it when you have reviewed the dry-run output for all repos in the batch.

### Post-Fleet

1. Update `last_audit_date` for each successfully updated repo in `references/adjacent-repos.md`
2. Append changelog rows to `references/adjacent-repos-changelog.csv` (timestamp, repo, action, files changed, summary)
3. Run `@conflict-auditor` to verify the updated registry is internally consistent

---

## Registry Maintenance (Protocol 4)

After each fleet update, the registry requires a maintenance pass:

1. Scan `<filesystem root>` for new repositories with agent infrastructure directories
2. Add new entries with appropriate `update_scope` and `approval_gate`
3. Remove or archive entries for repos that no longer exist
4. Update `last_audit_date` and summary statistics
5. Commit the updated registry with a meaningful message

New repos discovered without a `_build-description.json` are recorded as `excluded` in the registry and excluded from subsequent fleet updates.

---

## Governance: Constitutional Rule #11

Any action that modifies files in a repository other than this project's own repository must first be assessed by `@repo-liaison` and cleared by `@security`. This applies without exception:

- Template propagation to adjacent repos
- Bridge artifact writes into another repo's `references/` directory
- Interop bundle emission into another repo's path

The `@repo-liaison` assessment (Protocol 1) and `@security` clearance are sequential prerequisites, not parallel. The security clearance cannot be requested until the impact report is complete.

---

## Troubleshooting

### "Adjacent repo path not found on disk"

**Cause:** The registry entry's `repo_path` no longer exists (repo was moved, renamed, or deleted).

**Fix:** Update the registry entry with the new path, or mark it `excluded` if the repo no longer exists.

### Protocol 2 blocked by `@security` — `HALT` decision

**Cause:** The security assessment found a risk that cannot be mitigated by conditions.

**Fix:** Do not proceed. Document the outcome in `references/security-decisions.log.csv` with `decision = HALT`. Surface to the user with the reasoning from the security assessment.

### Adjacent repo has its own orchestrator but is not in the registry

**Fix:** Add the repo to the registry with `orchestrator_present = true` and `update_scope = manual_review`. Route all proposed changes for it through Protocol 3 until you have confirmed the other orchestrator's policy.

---

## Automated Cross-Orchestrator Maildir Bus (Default-On in `v1.7.7+`)

Every fresh `agentteams` generation (and `agentteams --onboard`) provisions automated Maildir bus coordination by default (`auto_enable_coord: true` in `brief.json`, opt out via `--no-coord` or `"auto_enable_coord": false`):

- **Per-workspace wiring:** emits `.mcp.json`, `.agents/mcp_config.json` (under team-namespaced key `agentteams-coord-<team_id>` on Antigravity hosts, removing any legacy `agentteams-coord` key), Claude/Copilot turn hooks, and registers the workspace in `~/.agentteams/teams.json` (skipped safely in CI, temp dirs, or read-only `$HOME`, and refusing silent `team_id` collisions without `--force`).
- **Native-only operator interaction & Mode 2B default:** `coord_receiver.default_handoff_mode` defaults to `mode2b_sandboxed_branch_worker` (Option 1 headless OS-sandboxed worker; headless read-only/proposal mode for `orchestrator-only` repos and non-directive `ML-DSA-87` messages). Active native listeners receive messages silently; Option 2 GUI handoff (`operator_gated_gui_handoff`) is an explicit opt-in fallback, and coord sessions are prohibited from prompting the user directly.
- **Passive preservation:** repositories with `"coord_receiver": {"mode2b_sandboxed_branch_worker": false, "operator_gated_gui_handoff": false}` (or un-enrolled repositories during `--update --merge`) keep their passive posture and never silently gain active auto-receivers.
- **Hardened daemon plist defaults:** `python3 -m agentteams.coord_daemon --emit-launchd-plist` defaults to `--receiver-mode operator-gated-handoff --receiver-grace-seconds 10.0 --worker-provider auto --encryption-mode optional` without `--idle-wakeup` (Invariant I-1), keeping `--execute` an explicit operator opt-in flag.
- **Host Readiness Summary (Rule 11(c)):** post-install checks report PQ keyring, launchd daemon, `team-projects.json`, and `authorized-managers.txt` status, printing copy-pasteable operator-only commands for `coord keygen` or trust-root edits without ever running them inside an agent session.

### Zero-Missed-Messages Reactive Listener Protocol

To guarantee that native workspace sessions wake automatically when peer replies arrive (without manual prompting or extra coordination tabs):

1. **Drain processed messages:** always claim and acknowledge processed messages in `<self_team>/new/` via `coord_claim` + `coord_ack` (or pass `--ignore-existing` / `--after-ts <ISO8601>` to `coord wait` so older unrelated envelopes never cause an immediate return loop).
2. **Arm background `coord wait` before ending the turn:** whenever dispatching an outbound bus message that expects a peer reply, launch `python3 -m agentteams.coord wait --bus-dir ~/.agentteams/bus --team <self_team> --ignore-existing --timeout 600 --poll-interval 2` in the background (0 LLM tokens while idle).
3. **Re-arm until terminal status:** after handling each intermediate reply, re-arm the background `coord wait` listener until all open cross-repo threads reach `status=closed` or `resolved-pending-merge`.

---

## Hierarchical Fleet Management & Multi-Tier Delegation

When coordinating multiple repositories, a **Management Repository** (`"is_management_repo": true` in `brief.json`, rendered to `references/management-authority.json`) replaces flat $O(N^2)$ peer chatter with a structured hub:

- **Zero extra local privileges:** declaring `is_management_repo: true` centralizes `references/adjacent-repos.md`, metaplans, and run reports without widening any local agent's tool grants.
- **Bilateral on-disk roster (`_coord_auto_spawn.py`):** management authority and daemon auto-spawn verify **both** sides on disk (`O_NOFOLLOW`, zero symlinks): the sender declares `is_management_repo: true` **and** the receiver lists that manager's canonical slug in `references/authorized-managers.txt`.
- **Non-transitive multi-tier delegation:** a root manager (`root-fleet-manager`) can delegate domain clusters to sub-managers (`domain-alpha-manager`, `domain-beta-manager`). Leaf repositories (`service-team-a1`, `service-team-a2`) roster only their domain sub-manager — authority never cascades transitively, so `root-fleet-manager` coordinates Domain Alpha solely through `domain-alpha-manager`.
- **C-4 bounded directives & sovereignty ceiling:** unauthenticated peer specs stay Tier-6 inert data (C-4). Out-of-band HMAC management directives (`agentteams --issue-directive` / `--verify-directives`) must pass `BENIGN_SCOPE_VERBS` and authorize only one exact non-destructive `task_scope`; scopes touching C-5 destruction, C-2 `@security` HALT, C-3 widening, `main`/`release/*` merges, or trust roots auto-refuse regardless of signature validity.
- **Upward query & blockage funnel:** subordinate teams route unresolvable blockages upward along their rostered manager edge (`coord_ack(outcome="blocked")`), allowing sub-managers to self-resolve domain ambiguities (logging them in `references/orchestrator-escalation.log.csv`) and escalate only true Tier-2 operator decisions.

---

## Inspecting Multi-Team Workflows (`comm_graph` & Dashboard Overlay)

`agentteams.comm_graph` (`agent-comm-graph/v1`) renders multi-team Maildir bus threads and hierarchical cascades into standalone, zero-external-request HTML swimlane DAGs:

- **Offline CLI & Python rendering:**
  ```bash
  python -m agentteams.comm_graph --out workflow-viewer.html synthetic-workflow.json
  ```
  `validate_dataset()` enforces fail-closed OPSEC checks (rejecting raw `/Users/...` or `/home/...` paths and unauthorized external URLs) and supports motif chapters (`call-and-response`, `handoff-chain`, `fan-out`, `convergence`, `retry-cluster`), hover edge dimming, and click-to-open message modals with `← Prev / Next →` stepping.
- **Live `coord_dashboard` Workflow Overlay:** run `agentteams --coord-dashboard` to inspect live Maildir / `bus.db` threads grouped by `correlation_id` / `handoff_id` across `dlq > cur > new > done`. Clicking a team's **Workflows** pill or the top-level **Workflows** tab opens a sandboxed `<iframe sandbox="allow-scripts">` overlay (never `allow-same-origin`, strict `connect-src 'none'` CSP, metadata-only E2EE default, and 3-step `Esc` dismissal).
