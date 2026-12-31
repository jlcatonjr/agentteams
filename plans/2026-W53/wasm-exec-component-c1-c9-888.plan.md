---
type: plan
date: 2026-12-30
week: 2026-W53
topic: Implement @security C1-C9 conditions for component-model guests in wasm_exec (#888)
state: closed
outcome: "Implemented all 9 @security C1-C9 conditions in agentteams/wasm_exec.py (stdlib-only, 972 lines), updated agentteams_wasm bundle SHA-256 constants, re-pinned enforcement-integrity.json via operator handoff, and merged PR #900 into dev (84eb2b68)."
supersedes:
---

# Implement `@security` C1–C9 Conditions for Component-Model Guests in `wasm_exec` (#888)

**Date:** 2026-12-30
**Plan slug:** `wasm-exec-component-c1-c9-888`
**Issue:** `#888` (split from `#569` recorded `@security` `ALLOW-WITH-CONDITIONS` ruling, 2026-11-19)
**Branch:** `feat/wasm-component-888` (target: `dev`)
**State:** `open`

## Design

Implement all nine `@security` conditions (C1–C9) recorded in `#569` (`de3ccf98`) in `agentteams/wasm_exec.py` while preserving R2 (stdlib-only, zero intra-package or dynamic imports), STABILITY §7, baseAgent parity mode (`grant=None`), and the CH-07 `< 975`-line ceiling:

1. **C1 (Profile & Table Cap):** Keep `GRANT_SPEC["W_fixed"]["component"]` equal to baseAgent's `"trap-on-grow-failure=y,max-instances=19,max-memories=2,max-tables=4"` for parity mode; add `"component-max-table-elements": 10000` (integer cap `N`) to `GRANT_SPEC["extensions"]` and append `,max-table-elements=<N>` in component grant mode; re-pin `GRANT_SPEC_SHA256` and `tests/fixtures/wasm/grant_corpus.json`.
2. **C2 (Memory Halving):** For component grants, set `max-memory-size = ((max_memory_bytes // 2) // 65536) * 65536` (rounded down to 64 KiB page) and refuse `max_memory_bytes < 131072`.
3. **C3 (No Mounts):** Component grants must carry zero mounts (`grant.mounts == ()`, `runtime_mounts == ()`, `src_files == ()`) — strictly a subset of `COMPUTE_ONLY`.
4. **C4 (Closed `--invoke` WAVE Grammar):** Host-built `encode_component_invoke(args)` producing `run(["..."])` (fixed function name `run`, ASCII `0x20..0x7E` only, no `"`, `\`, escapes, or control chars, `MAX_ARGS` and `MAX_ARGS_BYTES` caps). `assert_grant_shape` re-parses the WAVE string and requires byte-for-byte round-trip equality.
5. **C5 (Component Tail):** Exact argv `[wasmtime, "run", <6 flags>, "--invoke", <wave>, "--", <abs component>]` with nothing after the component path and no `--argv0` or `--dir`.
6. **C6 (Stdlib Component Import Allowlist Parser):** Parse binary component sections (`0x0A` import section and `0x04` nested component sections) on the sha256-pinned verified copy, failing closed on any unrecognized section ID, malformed LEB128/UTF-8, or truncation. Top-level imports must be a subset of `wasi:cli/{environment,exit,stdin,stdout,stderr,terminal-*}`, `wasi:io/*`, `wasi:clocks/*`, `wasi:random/*` at pinned `@0.2.<digits>`. Refuse `wasi:sockets`, `wasi:http`, `wasi:filesystem`, top-level `decide`, and any non-empty import section inside a nested component (`0x04`).
7. **C7 (OS Nesting Required):** Component runs in `materialize()` require `os_confinement == "nested"`.
8. **C8 (Probe):** Extend `probe()` with optional/integrated component checks covering import refusal, two-memory cap/halving, and fuel trap behavior without regressing core-module probe checks when no component fixture is passed.
9. **C9 (Docs & Parity Tests):** Update `docs_src/api-reference/wasm-exec.md`, `tests/test_wasm_grant_spec.py` (`INTENTIONAL_DIFFERENCES`), `agentteams/wasm_mcp.py` & `agentteams/data/agentteams-wasm-mcp.py` bundle SHA-256 constants, and emit an operator handoff script for `agentteams --write-integrity-manifest` + `local-ci` + push + PR.

### Net-Benefit Prioritization (Rule 9)

| Item | Severity | Breadth | Cost | Confidence | Rationale |
|------|----------|---------|------|------------|-----------|
| C1–C5 grant/tail/WAVE in `wasm_exec.py` | 4 | 3 | 2 | 5 | High-value enforcement contract with zero ambiguity; blocks C7/C8/tests. |
| C6 stdlib component binary import parser | 5 | 3 | 3 | 4 | Primary security boundary against unpinned host imports; fail-closed on malformed binary. |
| C7–C9 nesting, probe, bundle hashes, tests & docs | 4 | 3 | 2 | 5 | Completes end-to-end verification, parity docs, and operator integrity handoff. |

## Steps

1. Implement C1–C7 in `agentteams/wasm_exec.py` (keeping stdlib-only R2 and `< 975` lines).
2. Implement C8 component checks in `probe()` and C9 updates in `docs_src/api-reference/wasm-exec.md`, `tests/test_wasm_grant_spec.py`, `tests/fixtures/wasm/grant_corpus.json`, and `CHANGELOG.md`.
3. Update `BUNDLE_SHA256` / `SHA256` in `agentteams/wasm_mcp.py` and `agentteams/data/agentteams-wasm-mcp.py` to match the updated `wasm_exec.py`.
4. Add comprehensive unit and negative/fuzz tests in `tests/test_wasm_component_888.py` covering C1–C8 (including malformed binary sections, nested-component imports, WAVE injection/escapes, memory halving `< 131072`, mount refusal, and nesting refusal).
5. Run pytest across all WASM, parity, hygiene, and MCP bundle suites; record `api_impact` review; emit operator handoff script for `--write-integrity-manifest`, `local-ci`, push, and PR creation into `dev`.

## Acceptance

- All 9 conditions (C1–C9) from `#569` / `#888` are implemented and covered by passing tests.
- `agentteams/wasm_exec.py` remains stdlib-only (R2), passes `test_no_intra_package_imports` and `test_supported_wasm_core_imports_only_the_standard_library`, and stays under the CH-07 975-line warning margin.
- `tests/test_wasm_exec.py`, `tests/test_wasm_grant_spec.py`, `tests/test_wasm_mcp.py`, `tests/test_wasm_component_888.py`, and `tests/test_code_hygiene.py` all pass.
- `python -m agentteams.plan_header --check`, `python -m agentteams.plan_priority --require`, and `python -m agentteams.scan` pass on the plan and steps CSV.
- Operator handoff script cleanly runs `agentteams --write-integrity-manifest`, `agentteams --local-ci`, pushes `feat/wasm-component-888`, and opens the PR against `dev`.
