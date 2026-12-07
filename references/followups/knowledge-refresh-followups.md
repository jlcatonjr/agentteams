# Follow-up: what the knowledge-refresh change left open

**Status:** open (written 2026-12-02) · **Source:** the knowledge-refresh change (`agentteams --knowledge-refresh`, its git hooks and session hooks) and the investigation that led to it · **Suggested owner:** one agent per item; items are independent unless noted

The knowledge-refresh change checks agent files for stale knowledge at commit, push, merge and session close.
Eight things were deliberately left out of it. Each entry below says what is known, what is needed, and how to
tell it is done. Re-check each fact against the current `origin/dev` before starting.

## Report

**Background (measured before the change).** On five repositories holding generated teams, no agent file had a
learned-notes block; agents wrote what they learned into `## Project-Specific Notes`, which nothing copies
between frameworks. Agent files held no Markdown links and 112–213 backticked paths per team. Nothing ran
`--update`, `--check` or `--sync-agent-docs` without a person.

## Items

### 1. Project-Specific Notes are not synchronized between frameworks

- **Known.** `--sync-agent-docs` (`agentteams/agent_doc_sync.py`) moves only the `AGENTTEAMS-LEARNED` block. The
  knowledge refresh reports the gap as `COPIES_DIVERGE` and does nothing about it.
- **Needed.** A decision first: steer agents to write in the learned block (template text), or widen the sync
  to the notes region. `agent_doc_sync` writes agent files from outside every agent session, so widening it
  needs a `@security` design: which region, the three-way baseline, the content screen, the Claude staging rule.
- **Done when.** `COPIES_DIVERGE` clears on a team after one sync run, with tests for conflict and removal.
- **Touches.** `agentteams/agent_doc_sync.py`, `agentteams/learned_blocks.py` (pinned), `agentteams/user_regions.py`.

### 2. `--sync-agent-docs` cannot run by itself on macOS

- **Known.** `scripts/install-agent-doc-sync.sh` writes systemd user units only.
- **Needed.** A launchd equivalent with the same bounds (fixed command, isolated interpreter, debounce,
  timeout, refuses writable paths). It installs a persistence mechanism, so it is operator-run and needs the
  review the systemd installer had.
- **Done when.** The installer has a macOS branch with the same refusals and a test for each.
- **Touches.** `scripts/install-agent-doc-sync.sh`, `tests/test_install_agent_doc_sync_script.py`.

### 3. The memory index is not refreshed at commit, push, merge or session close

- **Known.** Its refresh and its staleness test both need the team manifest
  (`agentteams/cli/artifacts.py`, `agentteams/memory_index.py`), which a hook does not have. `--query-index`
  warns when the index is stale and does not rebuild it.
- **Needed.** A staleness test that works from the index file alone (it already records each source's path
  and hash), then an `INDEX_STALE` finding, then a refresh under `--knowledge-apply`.
- **Done when.** A stale index is reported by `--knowledge-refresh` and rebuilt with `--knowledge-apply`.
- **Touches.** `agentteams/memory_index.py`, `agentteams/knowledge_refresh.py`.

### 4. Templates cite files and agents a team may not have

- **Known.** `--knowledge-refresh` reports 88–144 `BROKEN_REF` and 38–62 `UNKNOWN_AGENT` findings in template
  text per team. Clear cases: `references/bridge-refresh-safety.md` is cited by six universal templates and
  exists only in the agentteams repository; `@navigator` is told to keep
  `.github/agents/references/project-map.md`, which most teams do not have; `agent-updater` names
  `@style-guardian`, `@reference-manager` and `@output-compiler`, which are conditional.
- **Needed.** Per citation, a `@template-library-expert` decision: ship the file, make the text conditional,
  or reword it. Then regenerate the example snapshots.
- **Done when.** The template-text counts for a freshly rendered default team are zero, pinned by a test.
- **Touches.** `agentteams/templates/universal/*.template.md`, `examples/*/expected/`.

### 5. Orphaned fenced sections are recorded but cannot be removed

- **Known.** A section the template drops stays in the file. `update.report.md` now lists it.
- **Needed.** A reviewed removal path (deletion needs clearance under C-5): list, confirm, back up, remove.
- **Done when.** An operator can remove a listed orphan with one command and restore it from the backup.
- **Touches.** `agentteams/fences.py`, `agentteams/emit.py`, a new CLI switch.

### 6. The topology graph is refreshed only for teams with `.github/agents`

- **Known.** `git_hooks._resolve_agents_dir` and `graph.load_from_disk` read `*.agent.md` only. For a
  Claude-only, Goose-only or Codex-only team the "update" half of the knowledge refresh does nothing.
- **Needed.** A graph source for each framework's agent format, or a graph built from the canonical format.
- **Done when.** `--knowledge-refresh --knowledge-apply` regenerates the graph for a Claude-only team.
- **Touches.** `agentteams/graph.py`, `agentteams/git_hooks.py`.

### 7. The new hook launcher and its emitter are not in the integrity manifest

- **Known.** `agentteams/templates/universal/hooks/knowledge-refresh-stop.py` and
  `agentteams/frameworks/_knowledge_hook_emit.py` run or build something that executes outside the sandbox.
  The comparable work-summary launcher and emitter are pinned in `agentteams/integrity.py`.
- **Needed.** An operator adds both to the pinned lists and re-records the manifest
  (`agentteams --write-integrity-manifest`). An agent must not: the manifest is a trust root.
- **Done when.** `tests/test_integrity_manifest_is_current.py` passes with both files listed.

### 8. The Copilot and Codex hook examples were never run against a live CLI

- **Known.** The examples follow the vendors' published formats: `.github/hooks/*.json` with `sessionStart`
  and `sessionEnd` for Copilot, and a `Stop` entry for Codex. Neither was exercised here. Unknown: whether
  Copilot shows hook output to the agent, and whether Codex honours a block decision from `Stop`.
- **Needed.** One run of each on a machine with the CLI: wire the example, start a session with a stale
  citation in an agent's notes, and record what the agent sees. Goose and Grok were found to have no
  session-close event; re-check that too.
- **Done when.** The examples' "unverified" notes are replaced by the tested CLI versions, or corrected.
- **Touches.** `agentteams/templates/universal/hooks/*-knowledge-hooks.example.json`, the CLI reference.

## Order

Items 1 and 2 belong together (2 is only useful once 1 is decided). Item 4 is the largest and is independent.
Items 3, 5 and 6 are independent of each other. Items 7 and 8 need an operator.

| step | agent | action | inputs | outputs | status | notes |
|---|---|---|---|---|---|---|
| 1 | operator, `@security` | Decide item 1's direction (learned block or notes region) | item 1 | a recorded decision | pending | |
| 2 | `@pipeline-core-expert` | Implement item 1 | step 1 | code, tests | pending | depends on 1 |
| 3 | `@cli-and-examples-expert`, `@security` | Item 2: launchd branch of the installer | step 1 | script, tests | pending | depends on 1 |
| 4 | `@template-library-expert` | Item 4: decide and fix each template citation | the `--knowledge-refresh` counts | templates, snapshots, a pinning test | pending | |
| 5 | `@pipeline-core-expert` | Item 3: manifest-free staleness test, finding, refresh | `memory_index.py` | code, tests | pending | |
| 6 | `@pipeline-core-expert` | Item 6: graph source for other frameworks | `graph.py` | code, tests | pending | |
| 7 | `@pipeline-core-expert`, `@security` | Item 5: reviewed orphan removal | `fences.py` | CLI switch, tests | pending | needs C-5 clearance design |
| 8 | operator | Items 7 and 8: pin the launcher; run the two examples live | a machine with the CLIs | manifest, tested versions | pending | |

## Verification

Each item's "Done when" line is its acceptance test. For any item that changes code, also run the suites the
knowledge refresh added (`tests/test_knowledge_refresh.py`, `tests/test_knowledge_hooks.py`,
`tests/test_knowledge_mcp.py`, `tests/test_knowledge_session.py`) and the full suite before merging.

## Rollback

Every item is additive and independent, so rollback is a revert of that item's commit. Three need more care:

- **Item 1.** A sync that has written notes into other frameworks' files is undone from the sync's own
  backups, not by a revert alone.
- **Item 5.** Removal must write a backup first; rollback is restoring from it.
- **Item 7.** Re-recording the integrity manifest is undone by re-recording it from the previous commit.
