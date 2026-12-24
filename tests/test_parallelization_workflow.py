"""Tests for the Workflow 0A (Parallelization Analysis) orchestrator wiring.

These assert against the *templates* (the source of truth that propagates to
every generated team), so they do not depend on regenerated example fixtures.
"""

from __future__ import annotations

from tests import _orchestrator_text as _ot

from pathlib import Path

REPO_ROOT = Path(__file__).parent.parent
TEMPLATES = REPO_ROOT / "agentteams" / "templates"
ORCH = TEMPLATES / "universal" / "orchestrator.template.md"
INSTR = TEMPLATES / "copilot-instructions.template.md"
REF = TEMPLATES / "universal" / "parallelization.reference.template.md"


def _orch() -> str:
    return _ot.template()


def test_workflow_0a_exists():
    assert "Workflow 0A: Parallelization Analysis" in _orch()


def test_workflow_0a_is_inside_available_workflows_fence():
    """Must be in the fenced region so --update --merge propagates it to existing teams."""
    orch = _orch()
    begin = orch.index("<!-- AGENTTEAMS:BEGIN available_workflows")
    end = orch.index("<!-- AGENTTEAMS:END available_workflows")
    gate = orch.index("Workflow 0A: Parallelization Analysis")
    assert begin < gate < end


def test_per_member_conflict_audit_cadence_is_preserved():
    """The effect-audit must stay per member at wave join, not batched at wave end."""
    orch = _orch()
    assert "per member at wave join" in orch
    assert "@conflict-auditor" in orch


def test_destructive_steps_are_singleton_carveouts():
    orch = _orch()
    assert "singleton" in orch
    assert "--bridge-refresh" in orch


def test_pre_execution_requirement_mentions_optional_depends_on():
    orch = _orch()
    # inside the fenced Pre-Execution Requirement, the optional column is described
    assert "optional `depends_on`" in orch


def test_routing_row_is_inside_routing_fence():
    # The rows routing into a workflow sit with the procedures (the body's index already names them).
    orch = _ot.procedures_fence()
    begin, end = 0, len(orch)
    row = orch.index("Parallel dispatch of independent plan steps")
    assert begin < row < end


def test_rule_16_is_outside_the_fence_new_teams_only():
    """Rule 16 is a non-load-bearing summary in the unfenced constitutional block."""
    orch = _orch()
    begin = orch.index("<!-- AGENTTEAMS:BEGIN available_workflows")
    rule = orch.index("Independent work may proceed in parallel")
    assert rule < begin  # constitutional block precedes the first fence


def test_workflow_10_has_cross_plan_parallelization_scan():
    assert "Cross-plan parallelization scan" in _orch()


def test_copilot_instructions_mentions_optional_depends_on():
    assert "optional `depends_on`" in INSTR.read_text(encoding="utf-8")


def test_parallelization_reference_template_exists():
    assert REF.exists()
    body = REF.read_text(encoding="utf-8")
    assert "parallel_plan" in body
    assert "fail-safe" in body.lower()


# --- Workflow 0B: Coordinated Concurrency for Overlapping Work ---------------


def test_workflow_0b_exists():
    orch = _orch()
    assert "Workflow 0B" in orch
    assert "Coordinated Concurrency for Overlapping Work" in orch


def test_workflow_0b_is_inside_available_workflows_fence():
    """Must be fenced so --update --merge propagates it to existing teams."""
    orch = _orch()
    begin = orch.index("<!-- AGENTTEAMS:BEGIN available_workflows")
    end = orch.index("<!-- AGENTTEAMS:END available_workflows")
    gate = orch.index("Workflow 0B: Coordinated Concurrency for Overlapping Work")
    assert begin < gate < end


def test_coordinated_concurrency_routing_row_is_inside_routing_fence():
    orch = _ot.procedures_fence()
    begin, end = 0, len(orch)
    row = orch.index("Coordinated concurrent dispatch of overlapping plan steps")
    assert begin < row < end


def test_workflow_0b_fences_are_at_v3():
    """Both fences carrying the 0B feature were bumped v=1 -> v=2 (0B), then v=2 -> v=3 when the
    spawn-authority query funnel added its routing rows + Workflows 12/13 to the same fences."""
    orch = _orch()
    assert "<!-- AGENTTEAMS:BEGIN routing_table_rows v=8" in orch
    assert "<!-- AGENTTEAMS:BEGIN available_workflows v=21" in orch  # v=20: mandatory coord completion-notification line + read line names procedures v=3 (ux-auditor Workflow 1/2 gate); v=19: read line names procedures v=2 (rule citations by name merged in); v=18: read line names the procedures fence version; grants back in the body; v=17: the fence is an index, procedures in references/orchestrator-workflows.reference.md (routing rows that only named a workflow moved there: routing v=8); v=16: rules-list procedure detail moved into the workflows; v=15: directive scope gate is a benign-verb check (IM item 05); v=6: Sandbox Operator Handoff; v=7: vulnscan PR review; v=8: Workflow 0C metaplan; v=9: Operator Decision Query; v=10: API Impact Review; v=11: net-benefit ordering in Workflow 0C/10; v=12: read-only agents return governance-log rows; v=13: Final Check Part A runs plan_steps --check; v=14: gh when authenticated (CI gate)


def test_reference_template_has_coordinated_concurrency_sections():
    body = REF.read_text(encoding="utf-8")
    assert "## Coordinated concurrency for overlapping work" in body
    assert "When NOT to coordinate" in body
    assert "coordination ledger" in body
    assert "coordination_candidates" in body


def test_no_rule_18_added_to_constitutional_rules():
    """R4 guard: the numbered constitutional-rules list stops at 17; Rule 18 was dropped."""
    orch = _orch()
    # Scope to the unfenced constitutional-rules region, the same way the
    # Rule 16 test isolates that block: it runs from the section heading up to
    # the next fenced region (authority_hierarchy).
    region_start = orch.index("### Constitutional Rules")
    region_end = orch.index("<!-- AGENTTEAMS:BEGIN authority_hierarchy")
    region = orch[region_start:region_end]
    assert "17." in region  # sanity: the list really does run to 17 here
    # No numbered rule 18 anywhere in the region (line-anchored and inline).
    assert "18. " not in region
    assert "\n18." not in region


def test_workflow_0c_metaplan_is_fenced_and_routed():
    """Workflow 0C must sit in the fenced workflows region and have a routing row, so
    --update --merge carries it to existing teams."""
    orch = _orch()
    begin = orch.index("<!-- AGENTTEAMS:BEGIN available_workflows")
    end = orch.index("<!-- AGENTTEAMS:END available_workflows")
    assert begin < orch.index("### Workflow 0C: Complex-Task Metaplan") < end
    assert "`@orchestrator` → Workflow 0C" in _ot.procedures_fence()
    assert "steps 5–8 run as **Workflow 0C (Complex-Task Metaplan)** instead" in orch


def test_workflow_0c_audits_every_target_plan_before_implementing():
    orch = _orch()
    wf = orch[orch.index("### Workflow 0C"):orch.index("### Pre-Execution Security Check")]
    assert "**and every\nplan it targets**" in wf
    assert "`<meta-slug>.steps.csv`" in wf
    assert "**runs alone in its own round**" in wf
    assert "python -m agentteams.parallel_plan <every item .steps.csv>" in wf
    # Audit and revision precede implementation, and implementation keeps the per-step cadence.
    assert wf.index("**Audit the metaplan and every target plan.**") < wf.index("**Revise.**") \
        < wf.index("**Implement the metaplan.**")
    assert "per member and one `@adversarial` pass over the remaining steps" in wf


def test_reference_template_documents_metaplans():
    body = REF.read_text(encoding="utf-8")
    assert "## Metaplans: several plans in one session (Workflow 0C)" in body
    assert "genuine cross-plan concurrency needs a separate substrate" not in body


def test_operator_decision_query_is_fenced_routed_and_wired():
    orch = _orch()
    begin = orch.index("<!-- AGENTTEAMS:BEGIN available_workflows")
    end = orch.index("<!-- AGENTTEAMS:END available_workflows")
    assert begin < orch.index("### Operator Decision Query") < end
    assert "`@orchestrator` → Operator Decision Query" in orch
    proto = orch[orch.index("### Operator Decision Query"):orch.index("### Sandbox Operator Handoff")]
    assert "`AskUserQuestion`" in proto and "`(Recommended)`" in proto
    assert "The agent holding the operator's session asks" in proto
    assert "An approval (waiver, trust root" in proto  # never assumed when no operator is present
    # Workflows 0, 0C, 12 and 14 all hand their operator decisions to it.
    assert orch.count("**Operator Decision Query**") >= 5


def test_operator_decision_reference_is_emitted_and_fenced():
    from agentteams import output_plan
    ref = (TEMPLATES / "universal" / "operator-decision.reference.template.md").read_text(encoding="utf-8")
    assert "<!-- AGENTTEAMS:BEGIN operator_decision v=1 -->" in ref
    assert "<!-- AGENTTEAMS:END operator_decision -->" in ref
    for tool in ("`AskUserQuestion`", "`vscode/askQuestions`", "`ask_user`", "`request_user_input`"):
        assert tool in ref
    assert "numbered list" in ref and "needs_user_review=yes" in ref
    assert "references/operator-decision.reference.md" in Path(output_plan.__file__).read_text(encoding="utf-8")


# --------------------------------------------------------------------------- net-benefit ordering

_NB_CLAUSE = (
    "each item is rated for **severity**, **breadth of impact** and **cost of remediation** "
    "(with an optional **confidence**) per `references/net-benefit-prioritization.reference.md`, "
    "and items are executed in descending **expected net benefit**, subject to `depends_on`; "
    "ratings carry a one-line rationale each"
)


def test_plan_rule_carries_the_net_benefit_clause_in_both_constitution_templates():
    """Rule 9 (instructions) and Rule 10 (orchestrator) are the same rule; both carry the clause,
    as an extension of the rule — no new rule number."""
    instr = (TEMPLATES / "copilot-instructions.template.md").read_text(encoding="utf-8")
    orch = _orch()
    rule9 = next(ln for ln in instr.splitlines() if ln.startswith("9. **Every request must generate a plan**"))
    rule10 = next(ln for ln in orch.splitlines() if ln.startswith("10. **Every request must generate a plan**"))
    assert _NB_CLAUSE in rule9
    # A new orchestrator keeps Rule 10's statement; its procedure detail, this clause included, moved to
    # the Pre-Execution Requirement section of the procedures reference.
    assert "before the first step executes" in rule10
    pre = _ot.procedures_fence()
    pre = pre[pre.index("### Pre-Execution Requirement: Plan Documentation"):pre.index("### Workflow 0A")]
    assert " ".join(_NB_CLAUSE.split()) in " ".join(pre.split())
    assert not any(ln.startswith("18. ") for ln in orch.splitlines())


def test_workflow_0c_rates_orders_and_dispatches_by_rank():
    orch = _orch()
    wf = orch[orch.index("### Workflow 0C"):orch.index("### Pre-Execution Security Check")]
    step1 = wf[wf.index("1. **Decompose.**"):wf.index("2. **Write one plan per item.**")]
    step3 = wf[wf.index("3. **Write the metaplan.**"):wf.index("4. **Audit the metaplan")]
    step6 = wf[wf.index("6. **Implement the metaplan.**"):wf.index("7. **Integrate and close.**")]
    assert "net-benefit-prioritization.reference.md" in step1 and "Only the operator pins" in step1
    assert "python -m agentteams.plan_priority" in step3 and "`kind=closing`" in step3
    assert "never in the CSV" in step3 and "--priority" in step3
    assert "rank order (`parallel_plan --priority`)" in step6
    assert "rank\n   never overrides a `depends_on` edge" in step6


def test_workflow_10_step_2a_ranks_open_plans():
    orch = _orch()
    line = next(ln for ln in orch.splitlines() if ln.startswith("2a. **Cross-plan parallelization scan"))
    assert "python -m agentteams.plan_priority" in line and "rank the open work by net benefit" in line


def test_net_benefit_reference_is_emitted_and_fenced():
    from agentteams import output_plan

    src = (TEMPLATES / "universal" / "net-benefit-prioritization.reference.template.md").read_text(encoding="utf-8")
    assert "<!-- AGENTTEAMS:BEGIN net_benefit_rubric v=1 -->" in src
    assert "<!-- AGENTTEAMS:END net_benefit_rubric -->" in src
    for needle in ("net_benefit      = expected_benefit − cost_points(C)", "Safety floor", "Agents never pin",
                   "python -m agentteams.plan_priority", "frozen", "| 5 | Cross-surface redesign"):
        assert needle in src, needle
    assert "references/net-benefit-prioritization.reference.md" in Path(output_plan.__file__).read_text(encoding="utf-8")
