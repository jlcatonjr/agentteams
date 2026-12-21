---
type: plan
date: 2026-12-21
week: 2026-W52
topic: agentteams v1.7.5-rc.1 auto-reception wiring F1 F2 F3
state: closed
outcome: Implemented F1-F3 with PQ-crypto E2E test on dev and prepped v1.7.5-rc.1.
supersedes:
---

# Plan: AgentTeams v1.7.5-rc.1 Auto-Reception Wiring Fixes (F1–F3)

- **Date:** 2026-12-21 (`2026-W52`)
- **Branch:** `dev` (target prerelease: `v1.7.5-rc.1`)
- **Source Request:** `infrastructure-management` message `20261221T150838Z-c25e83398960e` (`handoff_id: 2026-W51-agentteams-v175-auto-reception-wiring-fix`)

## Design

Live host deployment of `agentteams v1.7.4` uncovered three concrete integration bugs blocking unattended cross-repo auto-reception and macOS security-intel fetches. Items are prioritized by expected net benefit:

1. **F1 — Default Detached `ML-DSA-87` Signing (`enc_version >= 3`)**
   - *Severity:* High (Gate 1 fails closed on every real `optional`-mode bus envelope).
   - *Breadth:* High (every CLI `coord enqueue` and MCP `coord_enqueue` call across all teams).
   - *Cost:* Low (localized to `agentteams/_coord_crypto.py`).
   - *Change:* Add `_should_default_sign()` so `maybe_encrypt_envelope()`, `maybe_encrypt_event()`, and `maybe_encrypt_handoff_body()` pass `sign=True` by default whenever `enc_version >= 3` and `<keyring_dir>/<sender>/sig-mldsa87.priv.key` exists as a regular file (respecting `pinned_team` and preserving fail-closed behavior under `mode="required"`).
2. **F2 — Wire D2/D3/Mode 2B Into `coord_daemon.py` Poll Loop & Plist Flags**
   - *Severity:* High (unattended daemon never routes or spawns handoffs/workers).
   - *Breadth:* High (all host teams managed by `com.agentteams.coord-daemon`).
   - *Cost:* Medium (`agentteams/coord_daemon.py`, `agentteams/_coord_runtime.py`, plus E2E test).
   - *Change:*
     - Wire D1 active-listener check (`rank_conversation_candidates`), Gate 1 (`verify_gate1_crypto_auth`), deterministic D2 closed-enum classification (`validate_receiver_output`), D3C policy resolution (`resolve_receiver_policy`), Option 1 Mode 2B eligibility/spawn (`check_mode2b_eligibility`), and Option 2 6-gate `operator-gated-handoff` (`evaluate_d3_gates` / `execute_operator_gated_handoff`) into `poll_once()` with structured JSON decision logging (`gate_failed`, `mode2b_spawned`, `handoff_spawned`, `skipped_policy`).
     - Emit `--receiver-grace-seconds`, `--worker-provider`, and `--encryption-mode` in `generate_launchd_plist()` and verify `inspect_launchd_plist()` accepts them without false warnings.
3. **F3 — macOS `/etc/ssl/cert.pem` Fallback for Security-Intel Fetches**
   - *Severity:* Medium (blocks `[SEC-GATE/INTEL-FRESHNESS]` on macOS `Python.framework` venvs when `SSL_CERT_FILE` is unset).
   - *Breadth:* Medium (all macOS operator-terminal security-intel / vulnscan runs).
   - *Cost:* Low (`agentteams/_ssl_context.py`, `agentteams/security_refs.py`, `agentteams/vulnscan/_http.py`).
   - *Change:* Add `build_ssl_context()` / `fallback_ssl_context()` falling back to `/etc/ssl/cert.pem` only when `ssl.get_default_verify_paths().cafile` is absent or missing on disk and `/etc/ssl/cert.pem` exists (never disabling TLS verification).

## Steps

1. Claim `20261221T150838Z-c25e83398960e` and `20261221T134752Z-51f22fe6e28e5` from `infrastructure-management`, dedupe duplicate `20261221T132228Z-270b644421e32`, and read pinned specs.
2. Implement F1 in `agentteams/_coord_crypto.py`.
3. Implement F2 in `agentteams/coord_daemon.py` and `agentteams/_coord_runtime.py`.
4. Implement F3 in `agentteams/_ssl_context.py`, `agentteams/security_refs.py`, and `agentteams/vulnscan/_http.py`.
5. Add comprehensive unit + E2E integration tests (`coord enqueue` → `coord_daemon --once --receiver-mode operator-gated-handoff` → Gate 1..6 PASS → `execute_operator_gated_handoff` + Mode 2B `orchestrator-only` fallback + plist flags + macOS SSL fallback) and run pytest (including PQ-crypto verification with `cryptography==50.0.2`).
6. Commit on `dev`, prep/cut `v1.7.5-rc.1` (respecting tag-signing governance), and reply on the bus to `infrastructure-management`.

## Acceptance

- `coord enqueue --encryption-mode optional` attaches a detached `ML-DSA-87` signature when `sig-mldsa87.priv.key` exists, and passes `verify_gate1_crypto_auth()` with `authorized=True, auth_kind="ml-dsa-87"`.
- `coord_daemon --once --receiver-mode operator-gated-handoff` runs Gate 1 → D2 → D3C policy → Option 1 / Option 2 (`evaluate_d3_gates` → `execute_operator_gated_handoff`) with structured JSON decision logging and passes the new E2E test.
- `generate_launchd_plist()` emits `--receiver-grace-seconds`, `--worker-provider`, and `--encryption-mode`, and `inspect_launchd_plist()` passes with zero false warnings.
- Security-intel HTTP fetches fall back to `/etc/ssl/cert.pem` when the default `cafile` is missing, without ever disabling TLS verification.
- Full targeted and regression pytest suites pass.
- `plans/2026-W52/v175-auto-reception-wiring-f1-f3.{plan.md,steps.csv}` pass `python -m agentteams.plan_header --check`.
