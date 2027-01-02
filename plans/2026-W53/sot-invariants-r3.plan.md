---
type: plan
date: 2027-01-02
week: 2026-W53
topic: R3 Dual-Artifact Consolidation and Open Remediation Closure
state: closed
outcome: "Implemented R3 dual-artifact consolidation on feat/sot-invariants-r3 (8-col remediation log + --migrate-remediation-log, brief.json SoT + layer-1 union + privilege_profile filter, T8 snapshot migration + REVIEW); 462 verification tests passed."
supersedes:
---

# R3 — Internal Dual-Artifact Consolidation & Open Remediation Closure

## Design

- **Trigger:** Cross-orchestrator peer proposal `2026-W53-sot-invariants-r3-agentteams` (`20270102T134036Z-523205f730993`) from `infrastructure-management` (`orchestrator`), independently verified against `agentteams` (`origin/dev` `65b2c227`).
- **Branch & Isolation:** `feat/sot-invariants-r3` in a dedicated linked git worktree branched from `origin/dev` (`65b2c227`), targeting PR into `dev` (never `main`, `master`, or `release/*`).
- **Codebase Audit Findings (already present vs. remaining gaps on `origin/dev`):**
  - `Bus G2` (`agentteams/_coord_team_projects.py`), `v1.7.2` surface-vs-root governance path resolver (`agentteams/cli/_directive_paths.py`), and `#461`/`#462` (`agentteams/multi_sync.py`, `agentteams/interop_helpers.py`, `agentteams/sync_hub_refresh.py`) are already implemented and tested; only a minor `coord_provision.py` canonical fallback check and verification remain.
  - Remaining gaps to implement in `feat/sot-invariants-r3`, ordered by net-benefit prioritization:
    1. **Item 1 (`§3.2` — 8-col remediation log schema, CLI migration, CI parity):** *Severity 4* (agents hit schema refusal on 6-col vs 8-col drift), *Breadth 4* (every generated repo + template), *Cost 2* (`p=1.0`, `net_benefit=14.0`). Align `retrospective-remediation.reference.template.md` `## CSV Schema` to `AGENTTEAMS_REMEDIATION_HEADERS`, add `migrate_remediation_log` + `agentteams --migrate-remediation-log [--project <dir>] [--dry-run]`, add CI template-vs-stub header equality + migration tests in `tests/test_liaison_logs.py`, document flag in `docs_src/cli-reference.md` + `api-cli-index.json`, and regenerate `examples/*/expected/` snapshots.
    2. **Item 2 (`§3.1` — Single `brief.json` SoT, security-key filtering, layer-1 union):** *Severity 4* (spurious dual-descriptor warnings + missing `privilege_profile` guard), *Breadth 4* (all `researchteam`-derived and multi-descriptor repos), *Cost 3* (`p=0.95`, `net_benefit=12.2`). Add `privilege_profile` to `ROSTER_FIELDS` security-key reporting in `agentteams/descriptor_union.py`, add `.rt-descriptor-*.json` layer-1 archetype union + provenance helpers, and suppress false-positive `Dual descriptor detected` warnings in `build_team._check_dual_descriptor` when a stamped derived projection or layer-1 union explains `selected_archetypes`.
    3. **Item 3 (`§3.3.4 / T8` + `Bus G2` provision edge):** *Severity 3* (legacy branch-commit snapshots block fast-forward pulls), *Breadth 3* (fleet-managed git repos), *Cost 3* (`p=0.95`, `net_benefit=5.55`). Add fail-closed `legacy_snapshot_commits` / `migrate_legacy_snapshot_commits` in `agentteams/_fleet_snapshot.py`, surface a `REVIEW` indicator in fleet reports (`agentteams/fleet.py` / `agentteams/_fleet_report.py`), expose `--fleet-migrate-snapshots` (`agentteams/cli/fleet_switch.py`, `agentteams/cli/app.py`, `docs_src/cli-reference.md`), and use `_coord_team_projects.read_team_project` in `agentteams/cli/coord_provision.py`.
- **Agent sequence:** `@primary-producer` (Steps 1–3) -> `@quality-auditor` (Step 4) -> `@conflict-auditor` & `@adversarial` review (Step 5) -> `@git-operations` push/PR + bus reply (Step 6).

## Steps

See `plans/2026-W53/sot-invariants-r3.steps.csv` for the step-by-step execution plan and dependencies.

## Acceptance

1. `retrospective-remediation.reference.template.md` (`## CSV Schema`) and `repo-liaison.template.md` match `AGENTTEAMS_REMEDIATION_HEADERS`; `agentteams --migrate-remediation-log` passes all upgrade, quoted-comma/multiline, idempotency, `--dry-run`, and fail-closed tests; `examples/*/expected/` snapshots are regenerated cleanly.
2. `agentteams/descriptor_union.py` preserves security-key filtering (`write_policy`, `governance_agents`, `retrieval_integration`, `privilege_profile`), supports `.rt-descriptor-*.json` layer-1 archetype union + provenance helpers, and `build_team._check_dual_descriptor` avoids false-positive `Dual descriptor detected` warnings on stamped derived projections / layer-1 union workspaces.
3. `agentteams/_fleet_snapshot.py` implements fail-closed legacy `chore(fleet): pre-update snapshot` branch-commit migration under `SNAPSHOT_REF_PREFIX` (with conflict refusal), fleet reports emit a `REVIEW` indicator for branches carrying legacy snapshot commits, and `--fleet-migrate-snapshots` + `docs_src/cli-reference.md` + `docs_src/api-reference/fleet.md` + `api-cli-index.json` parity pass.
4. Existing `Bus G2`, `v1.7.2` `_directive_paths`, `#461`/`#462`, and full `pytest` + `scripts/build_landing_index.py --check` + `plan_header --check` pass with zero failures; feature branch `feat/sot-invariants-r3` is pushed, PR opened against `dev`, and bus thread `2026-W53-sot-invariants-r3-agentteams` receives `resolved-pending-merge`.
