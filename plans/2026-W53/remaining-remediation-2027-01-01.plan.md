# Remaining remediation after the 2026-12-17 handoff

Date: 2027-01-01. Source: the 2027-01-01 review section of the W51 session-handoff plan (a local note, not committed).
Every item was re-checked against origin/dev 01bdfd0b before this plan was written.

## Lanes (run in parallel; each is its own branch from origin/dev and its own PR into dev)

| Lane | Branch (clone) | Scope |
|---|---|---|
| A | `fix/wasmtime-36.0.25-pin` (agentteams-wt/w50-paths) | Move the wasmtime pin from 36.0.24 to 36.0.25, which fixes GHSA-gcf4-4grr-pjg8 (medium) and GHSA-2fwf-9c8x-wc25 (low), both `< 36.0.25`. Released 2026-12-17T20:32Z; the S-10 cooldown ended 2026-12-31T20:32Z. Add a `--doctor` warning when an installed wasmtime predates the pinned version. Integrity manifest if an enforcement module changes. |
| B | `fix/bus-long-names-and-quarantine-bounce` (agentteams-wt/w50-runner) | L2: a bus file name long enough to overflow the temporary name must not block the queue (refuse it at enqueue, and quarantine it at claim). L3: notify the sender when its message is quarantined as unusable. Keep `_coord_bus.py` ≤ 974 lines (CH-07). |
| C | `fix/directive-authority-team-and-sender` (agentteams-wt/w50-fence) | N7: `dispatch_next`, `coord.py` (the handoff verify), the MCP server and `_coord_router` report a directive as authorized only if `managed_team` is the reading team and the sender is the directive's manager, matching the daemon's worker path. |
| D | read-only | @security re-audit of `--runner` (the daemon's `runner_cmd` path) against the standard `--fallback-runner` now meets. Its findings become a follow-up lane. |
| E | operator | The missing #798 security-log row. The consumer checkouts that hold wasmtime 36.0.20 (agentteams-at-work, shopperElf). Fast-forward the shared checkout's `main`. |

## Gates

- Each PR gets a @security review of its exact head, green CI, and then the operator's picker approval naming the PR
  number and head SHA before `gh pr merge N --merge --match-head-commit SHA`.
- `tests/test_code_hygiene.py` must pass before every push.
- After each lane, the remaining steps get @adversarial and @conflict-auditor; at close-out, @conflict-auditor and the daily summary.
- The plan files are committed with the last lane's PR, or in a small plans PR.

## Progress

- **Lane D done (2027-01-01):** @security returned a CONDITIONAL PASS on `--runner` with 9 gaps. I re-checked the main
  claims against origin/dev (Rule 14), and they hold. `dispatch_next` (`_coord_dispatch.py`:431-500) calls
  `verify_handoff_authority` but does not check the team or the sender, reserves no use, and runs `subprocess.run` with
  no timeout. Not live: the installed launchd daemon runs `--fallback-runner --execute`, not `--runner`.
  Gaps:
  - H1: team and sender are not matched.
  - H2: no use reservation.
  - H3: no timeout.
  - M4: no flock concurrency limit.
  - M5: no network deny on Linux.
  - M6: the codex preset is unrestricted.
  - M7: no prompt and no ack/nack.
  - L8: env values from the envelope are not validated.
  - L9: stale help text at `coord_daemon.py`:857 and `coord.md`:175.
  → **Lane F** (new): harden `--runner`. It starts from Lane C's branch, because it touches the same `_coord_dispatch.py`
  path and H1 reuses C's team and sender check.
- **Operator rulings (picker, 2027-01-01):**
  - #798: an after-the-fact @security review, then its row goes to security-rows-pending for the operator. Done: CONDITIONAL PASS, conditions verified, row recorded.
  - Consumers holding wasmtime 36.0.20: a bus notice to agentteams-at-work and shopperElf once Lane A merges. No edits
    to those repos.
- The shared checkout's `main` was fast-forwarded to `origin/main` 89fcbb52.
- **PRs (2027-01-01):** all three have a security PASS and are waiting on the local gate (§G; feature PRs into dev get no
  cloud CI). Rows are in `tmp/by-week/2026-W51/security-rows-pending.csv`.
  - #907 (Lane B) at 1df20cef
  - #908 (Lane A) at 61d33595. The operator ran script 20; the five archive digests match the release API.
  - #909 (Lane C) at ac084364. Re-read from a pinned worktree.
- **Follow-ups raised by the reviews (not blocking):**
  - #907: a race between the TTL sweep and `FileNotFoundError`. Before release: mirror quarantine and bounce to `bus.db`,
    and refuse a plaintext bounce in required encryption mode.
  - #908: record why wasmtime is held on 36.x. An install dir that cannot be listed turns into a doctor FAIL.
  - #909: add a test that every production caller passes `reading_team`.
- **Lane F, PR #910 (2027-01-01), head a0743040.** It is stacked on #909 and must merge after it.
  - `dispatch_next` now uses the fallback's supervised worker, which closes H1, H2, H3, M4, M6, M7, L8 and L9.
  - It also fixes the Mode 2B scope bug.
  - M5 (network deny on Linux) is deferred: `--unshare-net` would also cut off the model API.
  - Still open: codex is reachable through `--auto-spawn-runner` and the Mode 2B preset list, and Mode 2B on Linux
    may have no network path to its API (untested).
  - Security review and local gate are running.
- **Merged (2027-01-01), each with the operator's picker approval at the exact head:**
  - Local gate (§G): each PR was run against dev 01bdfd0b. The only failures a PR had that dev lacked were in the
    timing test `test_every_pattern_is_bounded_at_the_length_caps` (under 15 s), which passed all 12 cases when rerun
    alone on every PR and on dev.
  - #908 merged at 61d33595 as 4f58af5b. Afterwards #907 and #909 conflicted on `CHANGELOG.md` only.
  - #907, #909 and #910 were re-headed by merges only: dev was merged in, #909 carries #907, #910 carries #909, the
    changelog kept every entry and the architecture graph was regenerated so it lists `_doctor_wasm`. New heads:
    4f671f5f, faa0f10e and afb14900. @security PASSed each new head: every other file's diff lines hash the same
    as the reviewed #908 and #907 diffs, the graph and SVG are identical to a fresh regeneration, and the scan is
    clean.
  - Full gate on afb14900 (the combined tree) against dev 4f58af5b: the only failure dev lacked was
    `test_inventory_version_baseline_matches_the_installed_version`, which is order-dependent and passed on rerun.
    It fixed 2 of dev's failures. Docs, man page and tmp-refs all pass; tmp-refs ran from a copy whose `mktemp` uses
    the scratch folder, because the sandbox blocks the system temp folder.
  - Merged: #907 as bcd927a0, #909 as ee77624b and #910 as 35710421. Dev's tree equals the gated tree af6d16b4.
- **Still open:**
  - Step 10: the bus notice to agentteams-at-work and shopperElf. Handoff script 21 is ready for the operator.
  - The operator copies the rows in `tmp/by-week/2026-W51/security-rows-pending.csv` into the write-protected log.
  - The review follow-ups above, before the next release.
  - Deleting the merged remote branches needs the operator.
  - Step 8: close-out.
