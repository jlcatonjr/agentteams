---
type: plan
date: 2026-12-30
week: 2026-W53
topic: Implement #493 operator-signed governance-dir redirect in .github/agents with cross-surface HALT cap rollback and replay guards
state: closed
outcome: "Implemented agentteams/cli/governance_redirect.py (365th ENFORCEMENT_MODULES entry), wired into s10_exempt_gate.py, re-pinned enforcement-integrity.json via operator handoff, and merged PR #903 into dev (3611b672)."
supersedes:
---

# Implement `#493` — Operator-Signed Governance-Dir Redirect in `.github/agents`

- **Issue:** `jlcatonjr/agentteams#493`
- **Ruling:** Operator + `@security` / `@adversarial` ruling (2026-11-15)
- **Branch:** `feat/governance-dir-redirect-493` (target: `dev`)

## Design

Redesign canonical governance-dir selection as an **operator-signed redirect file** in `.github/agents/governance-dir-redirect.json` (never a brief field) with all five 2026-11-15 security invariants:

1. **Operator-signed redirect (`agentteams/cli/governance_redirect.py`, integrity-pinned):**
   - File: `<project>/.github/agents/governance-dir-redirect.json` (`PURPOSE = "agentteams-governance-dir-redirect-v1"`, `version = 1`, `target_dir`, `key_id`, `signature`).
   - Signature verified strictly against `.github/agents/references/authorized-verify-keys/<key_id>.pub` (Ed25519).
   - `target_dir` must be one of the protected default team dirs (not `.github/agents`, no symlinks, no `..`, real dir inside `project_root`, governed with `enforce_decision_signing: true`).
   - Fail-closed: if the file exists (even as a symlink or malformed JSON) and fails any check, raise `GovernanceRedirectError` (subclass of `SignedAuthorizationError` / `RuntimeError`) — never silently fall back.
2. **Target brings no new keys:**
   - Every `.pub` key in `<target_dir>/references/authorized-verify-keys/` must exist in `.github/agents/references/authorized-verify-keys/` with byte-identical content; any extra or differing key causes fail-closed refusal.
3. **Cross-surface HALT union (C-2), rollback mark, aggregate cap, and single consumption:**
   - `cross_surface_high_water(root, key)` takes the maximum rollback high-water across all surface dirs.
   - `cross_surface_active_exceptions(root)` counts active relaxing exceptions across all surface dirs so redirecting cannot reset the aggregate cap.
   - `cross_surface_consumed_actions(root)` checks consumed decision rows across all surface dirs so redirecting cannot replay a previously consumed row.
   - Every surface's HALTs continue to bind via `surface_dirs(root)`.
4. **Integration (`agentteams/cli/s10_exempt_gate.py`, `agentteams/integrity.py`, `docs_src/explorer-features.json`):**
   - `governance_team_dir(team_dir)` honors a verified redirect for every surface (including `.github/agents`, `.claude/agents`, `.goose/recipes`, etc.); when absent, behavior is unchanged.
   - `_check_new()` in `s10_exempt_gate.py` enforces cross-surface aggregate cap and cross-surface consumption replay guard when a redirect is active.
   - Register `agentteams/cli/governance_redirect.py` in `ENFORCEMENT_MODULES` and `docs_src/explorer-features.json`.

## Steps

1. Implement `agentteams/cli/governance_redirect.py` (schema validation, Ed25519 verification against `.github/agents` keys, no-new-keys check, cross-surface high-water/cap/consumption helpers, and `sign_redirect`).
2. Wire `governance_redirect` into `agentteams/cli/s10_exempt_gate.py`, `agentteams/integrity.py`, `docs_src/explorer-features.json`, `docs_src/api-reference/`, and `CHANGELOG.md`.
3. Add comprehensive tests in `tests/test_governance_redirect_493.py` covering valid redirect (legacy `.github/agents` log + signed `.claude/agents` rows), planted-key refusal, unsigned/tampered refusal, symlink/non-team-dir refusal, cross-surface HALT binding, cross-surface cap enforcement, and cross-surface replay refusal.
4. Run pytest across S-10, toolchain-group, redirect, and hygiene suites; record `api_impact`; emit operator handoff for `--write-integrity-manifest`, `local-ci`, push, and PR into `dev`.

## Acceptance

- A workspace with a legacy `.github/agents` log and signed rows in `.claude/agents` resolves governance to `.claude/agents` across all surfaces once `.github/agents/governance-dir-redirect.json` is operator-signed.
- Planted keys in the target dir, tampered/unsigned redirects, symlinks, non-protected targets, cross-surface HALTs, cross-surface cap exhaustion, and cross-surface row replays are all refused fail-closed.
- Without the redirect file, existing `governance_team_dir` behavior is 100% unchanged.
- All S-10, toolchain-group, redirect, hygiene, plan, and explorer checks pass.
