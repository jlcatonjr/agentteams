# `auto_governance` — AgentTeamsModule

Zero-token deterministic `@security` gate, 1-pass revision state machine, C-4 peer-inbox framing,
and atomic tick-inbox draining for sandboxed `secure-auto` teams.

> Source: `agentteams/auto_governance.py` (integrity-pinned in `references/enforcement-integrity.json`).

---

## Public surface

| Name | Purpose |
|---|---|
| `PROTECTED_CONTROL_PLANE_PREFIXES` | Case-folded control-plane and trust-root relative paths refused by path normalization (`.agentteams`, `.claude`, `.codex`, `.goose`, `.git`, enforcement manifest, rosters, constitution). |
| `Verdict` | Fail-closed governance/reviewer verdict `str` `Enum` (`PASS`, `REVISE`, `CHALLENGE`, `SECURITY_HALT`, `FORMAT_ERROR`, `INFRA_TRUNCATED`) with `blocks_execution`, `is_halt`, and `Verdict.parse()`. |
| `GateDecision` | Frozen verdict dataclass (`verdict: "PASS" \| "HALT"`, `reasons`, `checked_steps`, `ok`). |
| `RevisionOutcome` | Frozen outcome from `evaluate_subplan_with_single_revision` (`approved`, `verdict`, `steps_to_execute`, `revision_used`, `reasons`). |
| `normalize_and_check_path(raw_path, *, scratch_root=None, workspace_root=None, extra_protected=())` | Rejects NUL bytes, `~`, host-absolute paths outside `scratch_root`, `..` segments, symlink escapes, and case-folded control-plane collisions. |
| `DeterministicSecurityGate` | Zero-token sub-plan verifier enforcing `1..sub_plan_max_steps`, `normalize_and_check_path`, caller POLA predicate, reversal-cycle detection, and C-2 LLM `@security` `HALT` finality. |
| `should_trigger_revision(*, security_verdict, llm_security_verdict=None, auditor_verdicts=(), mode="halt-or-consensus")` | Triggers revision on any C-2 `HALT` or when auditor objections satisfy `halt-or-consensus` (`>= 2`) or `any-objection` (`>= 1`). |
| `evaluate_subplan_with_single_revision(...)` | Runs at most one revision pass, mandates re-running `DeterministicSecurityGate` on revised steps, and aborts with `0` actions on any second `HALT` or consensus objection. |
| `frame_peer_inbox(messages, *, tag="peer_inbox", max_bytes=4096)` | Strips NUL/C0 controls, UTF-8 truncates raw fields *before* XML escaping (`&`, `<`, `>`, `"`, `'`), and stamps Tier-6 inert framing. |
| `drain_tick_inbox(inbox)` | Drains current-tick peer messages atomically so tick-`t` traffic never leaks into tick `t+1`. |
