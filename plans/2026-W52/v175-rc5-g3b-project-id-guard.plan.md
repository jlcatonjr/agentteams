---
type: plan
date: 2026-12-21
week: 2026-W52
topic: agentteams v1.7.5-rc.5 G3b upsert_verified_team_project CWD and unique project_id guard
state: closed
outcome: "Implemented G3b CWD containment and unique project_id guards with unit tests on fix/g3b-project-id-guard (528/528 coord tests PASS); ready for operator merge to dev and signed v1.7.5-rc.5 tag."
supersedes:
---

# Plan: AgentTeams v1.7.5-rc.5 G3b CWD Containment & Unique `project_id` Guard

- **Date:** 2026-12-21 (`2026-W52`)
- **Branch:** `fix/g3b-project-id-guard` (from `dev` / `v1.7.5-rc.4`, target prerelease: `v1.7.5-rc.5`)
- **Source Request:** `infrastructure-management` messages `20261221T163011Z-2818f7f4d6031` & `20261221T163250Z-1f0b663e4d59e` (`handoff_id: 2026-W51-agentteams-v175-auto-reception-wiring-fix`)

## Design

During live soak of `v1.7.5-rc.4`, running `coord` from `cwd=infrastructureManagement` while targeting `agentteams` caused `upsert_verified_team_project()` to read `ANTIGRAVITY_PROJECT_ID` from the caller's environment and overwrite `~/.agentteams/team-projects.json["agentteams"]["project_id"]` with `infrastructureManagement`'s `project_id`.

1. **G3b-1 — `upsert_verified_team_project()` CWD Containment & Uniqueness Guards**
   - *Severity:* Critical (prevents cross-repository `project_id` contamination in `team-projects.json` causing handoff spawns in the wrong IDE workspace).
   - *Breadth:* High (all Antigravity-hosted teams sharing `~/.agentteams/team-projects.json`).
   - *Cost:* Low (`agentteams/_coord_runtime.py`).
   - *Expected Net Benefit:* High.
   - *Change:*
     - Fail closed if `teams.json` is missing/symlinked or does not contain `team`.
     - Require `Path.cwd().resolve().is_relative_to(teams.json[team].resolve())` (equal to or inside the team's registered workspace root) as well as `workspace_root.resolve() == teams.json[team].resolve()`.
     - Refuse to write if `proj_id` is already owned by any other team entry (`other_team != team_key`) in `team-projects.json`.

2. **G3b-2 — `_lookup_verified_project_id()` Duplicate `project_id` Fail-Closed Guard**
   - *Severity:* High (defense-in-depth at Gate 3 lookup time so an already-contaminated `team-projects.json` cannot route a handoff to a shared `project_id`).
   - *Breadth:* High (all Gate 3 handoff evaluations).
   - *Cost:* Low (`agentteams/_coord_receiver.py`).
   - *Expected Net Benefit:* High.
   - *Change:*
     - Scan all dict entries in `team-projects.json`; if any `other_team != team` carries the same stripped `project_id`, fail closed and return `""`.

3. **G3b-3 — Unit Tests & Verification**
   - *Severity:* High (regression protection for all three G3b invariants).
   - *Breadth:* Medium (`tests/test_coord_v175_g1_g4.py`).
   - *Cost:* Low.
   - *Expected Net Benefit:* High.
   - *Change:*
     - Update `test_g3_upsert_verified_team_project_and_enable_coord_antigravity_host` to set `cwd` inside `repo` for the positive upsert and add dedicated unit tests covering: (a) CWD outside `teams.json[team]` refused (including sibling repo and parent dir), CWD inside subdir accepted; (b) `upsert_verified_team_project()` refusing a `project_id` already owned by another team; (c) `_lookup_verified_project_id()` returning `""` when two teams share the same `project_id`.

## Steps

1. Claim thread messages (`20261221T163250Z-1f0b663e4d59e`, `20261221T163011Z-2818f7f4d6031`, `20261221T162841Z-3e223fba9ee68`), register thread in `active-threads.json`, and create feature branch `fix/g3b-project-id-guard` from `dev`.
2. Implement G3b CWD containment and unique `project_id` invariants in `agentteams/_coord_runtime.py`.
3. Implement `_lookup_verified_project_id()` duplicate `project_id` fail-closed guard in `agentteams/_coord_receiver.py`.
4. Add unit tests for all 3 invariants in `tests/test_coord_v175_g1_g4.py` and run targeted tests plus `--local-ci`.
5. Commit changes on `fix/g3b-project-id-guard`, ack claimed messages with completion summary, reply on the bus with operator handoff instructions for merging to `dev` and cutting SSH-signed `v1.7.5-rc.5`.

## Acceptance

- `upsert_verified_team_project()` refuses to write unless `Path.cwd().resolve()` is equal to or inside `teams.json[team].resolve()` (and refuses when `teams.json` is missing or `team` is absent).
- `upsert_verified_team_project()` refuses to assign a `project_id` already owned by any other team in `team-projects.json`.
- `_lookup_verified_project_id()` fails closed (`""`) if two teams share the same `project_id`.
- All unit tests for the 3 invariants, existing coord tests, and `--local-ci` pass.
- No pushes/merges to `main`/`master`/`release/*` and no tag signing performed without live operator approval.
