"""test_constraint_line_definition.py — one definition of "this line states a rule".

`CONSTRAINT_BEARING_RE`'s docstring says why it lives in production rather than in a test:

    A notice claiming "a rule was deleted" and a ratchet counting "rules outside a fence"
    have to mean the same thing by the same definition, or neither number means anything.

They did not. `_detect_deleted_constraints` counted markdown table rows; the ratchet excluded
them, inline, in a test file. So a section-manifest row like

    | invariant_core | FENCED | ⛔ contract: responsibilities + codes |

matched `⛔`, cleared the 30-character floor, and was reported as a *deleted rule* in 5 of 54
files — while the ratchet, measuring the same library, did not count it at all.

A table row is a manifest of where rules live, not a rule. Its absence from a deployed file
says nothing about whether an obligation survived.

**A divergence that remains, deliberately.** The two consumers still differ on
`NUMBERED_RULE_RE`: the detector counts numbered bolded rules, the ratchet does not. Unifying
that would add **130 constraint lines across 24 templates** (ratchet 159 → 289) — measured
2026-08-03, not estimated. That is a re-baselining exercise with its own judgement calls
(§4.1's unfenced Constitutional Rules are an extension point by design), so it is recorded as
an open item rather than folded in here. This file pins the shared part and names the rest.
"""

from __future__ import annotations

import ast
import inspect
import textwrap

from agentteams import fences
from agentteams.fences import _detect_deleted_constraints, is_trackable_constraint_line

RULE = "⛔ You are read-only and MUST NOT edit any file under any circumstances whatsoever."
TABLE_ROW = "| invariant_core | FENCED | ⛔ contract: responsibilities + codes |"


def _rendered(body: str) -> str:
    return f"# Agent\n\n{body}\n"


# --------------------------------------------------------------------------------------
# The false positive
# --------------------------------------------------------------------------------------


def test_a_table_row_is_not_a_deleted_rule() -> None:
    """The defect: a section-manifest row absent from disk was reported as a deleted rule."""
    notices = _detect_deleted_constraints(_rendered(TABLE_ROW), "# Agent\n\nnothing here\n")
    assert notices == [], f"a markdown table row was reported as a deleted rule: {notices}"


def test_a_real_rule_absent_from_disk_still_reports() -> None:
    """Negative control. Silencing table rows must not silence the notice itself."""
    notices = _detect_deleted_constraints(_rendered(RULE), "# Agent\n\nnothing here\n")
    assert len(notices) == 1, f"a genuinely deleted rule stopped reporting: {notices}"
    assert "deleted rule" in notices[0]


def test_a_table_row_does_not_mask_a_real_rule_beside_it() -> None:
    """Both on the same page: the row is ignored, the rule is still caught."""
    notices = _detect_deleted_constraints(
        _rendered(f"{TABLE_ROW}\n\n{RULE}"), "# Agent\n\nnothing here\n"
    )
    assert len(notices) == 1, notices
    assert "read-only" in notices[0], notices


# --------------------------------------------------------------------------------------
# The shared predicate
# --------------------------------------------------------------------------------------


def test_the_predicate_excludes_table_rows_and_fragments() -> None:
    assert is_trackable_constraint_line(RULE) is True
    assert is_trackable_constraint_line(TABLE_ROW) is False
    assert is_trackable_constraint_line("  " + TABLE_ROW) is False, "leading whitespace evaded it"
    assert is_trackable_constraint_line("⛔ too short") is False, "the length floor is gone"


def test_whitespace_normalisation_matches_the_haystack() -> None:
    """The floor is measured on collapsed whitespace, as the on-disk haystack is.

    Verified equivalent to the ratchet's `strip()` form across the whole library on
    2026-08-03 — 43 files, 159 lines, identical under both. Pinned so a future change to one
    cannot silently move the other.
    """
    padded = "⛔    You  are   read-only   and    MUST NOT edit    any file whatsoever here."
    assert is_trackable_constraint_line(padded) is True


def _code_without_docstring(func) -> str:
    """Source of *func* with the docstring removed.

    Reading raw source would match the word `startswith("|")` where a docstring merely
    *describes* the exclusion it replaced — the same false positive this file exists to fix,
    committed in the test that checks for it.
    """
    tree = ast.parse(textwrap.dedent(inspect.getsource(func)))
    fn = tree.body[0]
    body = fn.body[1:] if isinstance(fn.body[0], ast.Expr) and isinstance(
        fn.body[0].value, ast.Constant
    ) else fn.body
    return "\n".join(ast.unparse(node) for node in body)


def test_both_consumers_call_the_shared_predicate() -> None:
    """Structural: neither consumer may re-implement the exclusion.

    The ratchet's inline table-row test is exactly how the two definitions drifted apart while
    both claimed to measure "constraint-bearing lines".
    """
    from tests import test_unfenced_constraint_ratchet as ratchet

    ratchet_code = _code_without_docstring(ratchet._stray_count)
    assert "is_trackable_constraint_line" in ratchet_code, (
        "the ratchet re-implements the constraint-line filter instead of sharing it"
    )
    assert "startswith" not in ratchet_code, (
        f"the ratchet still carries its own table-row exclusion:\n{ratchet_code}"
    )

    detector_code = _code_without_docstring(fences._detect_deleted_constraints)
    assert "is_trackable_constraint_line" in detector_code, (
        "the deleted-constraint detector does not use the shared predicate"
    )
    assert "_CONSTRAINT_MIN_CHARS" not in detector_code, (
        f"the detector still applies its own length floor:\n{detector_code}"
    )


def test_the_real_library_still_measures_what_it_measured() -> None:
    """Anti-vacuity: the change must not move the ratchet in either direction.

    `test_no_template_gains_an_unfenced_constraint` and `test_baseline_has_no_stale_entries`
    pin all 43 entries from both sides, so a moved count fails there. This asserts the total
    so a wholesale predicate regression cannot pass by moving every file at once.
    """
    from tests.test_unfenced_constraint_ratchet import _current

    current = _current()
    # 159 -> 162 (2026-W36, management-repository endowment): +3 constraint lines added to the
    # fenceless, whole-file-restored `instruction-authority.reference.template.md` (its C-4
    # Management-authority bounded exception). 162 -> 166 (2026-W36, interactive-query protocol):
    # +4 constraint lines in the same file (the interactive operator-query escalation clause on the
    # C-4 Management-authority section, incl. the "operator's answer is not a waiver" and
    # no-operator/fail-closed guards added after the @adversarial review). Constraints in that file
    # are SAFE despite being "outside a fence" — a fenceless reference is wrapped whole in a single
    # content fence at emit and thus module-owned/restored on every --update --merge (see the
    # template's header note), so the per-file baseline was raised 7 -> 10 -> 14 in
    # test_unfenced_constraint_ratchet.py and this total tracks it. The predicate did not move.
    # 166 -> 167 (2026-W36, CH-31 dispatch-table rule): +1 constraint line — the CH-31 "Never flag
    # these ..." exclusion clause added to the fenceless `code-hygiene-rules-reference.template.md`,
    # whose per-file baseline was raised 15 -> 16. That template is also wrapped whole in a single
    # content fence at emit (module-owned/restored on every --update --merge), so the constraint is
    # SAFE despite being outside a fence in the template source. The predicate did not move.
    # 167 -> 168 (2026-W38, exception-governance Constitutional Rule 11): +1 constraint line — the
    # guardrail rule added to copilot-instructions.template.md (per-file baseline raised 2 -> 3 in
    # test_unfenced_constraint_ratchet.py and test_fence_coverage_policy.py). Unlike the two cases
    # above this template is NOT wrapped whole in a content fence, so the rule prose is genuinely
    # user-editable; that is acceptable because the DURABLE enforcement is the pinned code
    # (effect_classifier/decision_log/signed_ledger/exception_registry), not the constitution text.
    # The predicate did not move.
    # 168 -> 174 (2026-10-04, branch lifecycle): +6 constraint lines — +5 in cleanup.template.md
    # (Branch, Stash and Worktree Sweep) and +1 in git-operations.template.md (Invariant rule 8),
    # per-file baselines raised in test_unfenced_constraint_ratchet.py. Both templates are wrapped
    # whole in the retrofitted `content` fence at emit, and the deletion guards are enforced by the
    # integrity-pinned branch_cleanup.py. The new branch-lifecycle.reference.template.md carries its
    # own explicit fence, so it adds no file to the count. The predicate did not move.
    # 174 -> 175 (2026-10-08, env-file hygiene): +1 constraint line, git-operations.template.md
    # Invariant rule 9 (never commit a `.env` file); per-file baseline raised 3 -> 4 in
    # test_unfenced_constraint_ratchet.py. Same reasoning as rule 8: the template is wrapped whole
    # in the `content` fence at emit, and the rule is enforced by the blocking env-file-guard hook
    # (git_hooks) and `python -m agentteams.env_hygiene`. A named fence was tried and rejected: it
    # unwraps the rest of the body. The predicate did not move.
    # 175 -> 176 (2026-10-21, sandbox operator handoff): +1 constraint line, git-operations.template.md
    # Invariant rule 10 (sandbox refusals become operator handoffs; never retry with the sandbox
    # disabled); per-file baseline raised 4 -> 5. Same reasoning as rules 8/9: the template is wrapped
    # whole in the `content` fence at emit. The new sandbox-handoff.reference.template.md carries its
    # own explicit fence, so it adds no file to the count. The predicate did not move.
    # 176 -> 177 (2026-11-06, B81 shared checkout): +1 constraint line, git-operations.template.md
    # Invariant rule 11 (keep a shared checkout on the default branch; branch work in a worktree; no
    # discarding commands there; no `git worktree prune` from any checkout); per-file baseline raised
    # 5 -> 6. Same reasoning as rules 8-10: the template is wrapped whole in the `content` fence at
    # emit. The predicate did not move.
    # 177 -> 161, 43 -> 42 files (2026-11-12, IM item 26, CH-P namespace): -16 constraint lines, -1 file.
    # code-hygiene-rules-reference.template.md now carries its own explicit `content` fence around the
    # whole framework catalogue (so the user-owned Project Extension Rules section can sit after it),
    # so its 16 rule lines are fenced in the source, not only by emit's whole-file wrap. They are
    # exactly as module-owned as before; its baseline entry is removed. The new user-editable section
    # carries no constraint line. The predicate did not move.
    # 161 -> 160 (2026-11-30, orchestrator rules-list trim): -1 constraint line, orchestrator.template.md.
    # Rule 12's "a session with commits is never exempt" sentence moved, with the rest of the procedure
    # detail the rules list repeated, into its workflow section inside the `available_workflows` fence
    # (Workflow 11). Per-file baseline lowered 11 -> 10. The predicate did not move.
    # 160 -> 161 (2027-01-02, R1 CH-32 declarative separation): +1 constraint line, domain/primary-producer.template.md
    # Step 3 (scripts built under CH-29 must be stateless transformations and never embed authored prose or
    # empirical tables). Per-file baseline raised 2 -> 3 in test_unfenced_constraint_ratchet.py; template is
    # fenceless and wrapped whole in the `content` fence at emit. The predicate did not move.
    assert (len(current), sum(current.values())) == (42, 161), (
        f"library measurement moved to {len(current)} files / {sum(current.values())} lines; "
        "it was 42 / 161 after R1 CH-32 declarative separation. Explain the move, do not re-baseline."
    )
