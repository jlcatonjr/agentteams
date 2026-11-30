"""A hand edit inside the orchestrator's old workflow section is carried into Project Workflows, never dropped.

``available_workflows`` is template-owned: a merge replaces it with the index. An existing team's hand-written
paragraph there must not survive only in a ``.lost`` side file, because the index tells the orchestrator never
to work from a side file (:mod:`agentteams.project_text_carry`).
"""

from __future__ import annotations

from pathlib import Path

from agentteams import emit
from agentteams.fence_baseline import digest
from agentteams.fences import _extract_fenced_regions
from agentteams.frameworks.goose_recipe_read import _recipe_block_scalar
from agentteams.project_text_carry import PROJECT_HEADING, carry_project_text, carry_workflow_edits
from agentteams.redteam.workflow_spec import fence_body_span
from tests import _rendered_bodies as R

TEAM_TEXT = "TEAM-ADDED: our cleanup also prunes the `cache/` directory before closeout."


def _files(framework: str) -> tuple[str, str]:
    """(rendered orchestrator file text, rendered procedures fence body) for the software-project example."""
    files = R.agent_files("software-project", framework)
    ref = (R.references_dir("software-project", framework) / "orchestrator-workflows.reference.md").read_text(
        encoding="utf-8")
    a, b = fence_body_span(ref, "workflow_procedures")
    return files["orchestrator"].read_text(encoding="utf-8"), ref[a:b]


def _old_team(new_text: str, procedures: str, extra: str, indent: str = "") -> str:
    """An orchestrator as a team kept it before the index: the full procedures inside the fence, plus *extra*."""
    a, b = fence_body_span(new_text, "available_workflows")
    body = "".join(indent + ln if ln.strip() else ln for ln in procedures.splitlines(keepends=True))
    if extra:
        body += f"\n{indent}{extra}\n\n"
    return new_text[:a] + body + new_text[b:]


def _outside_fences(text: str) -> str:
    a, b = fence_body_span(text, "available_workflows")
    return text[:a] + text[b:]


def test_a_hand_written_paragraph_is_carried_verbatim_outside_the_fence() -> None:
    new, procedures = _files("claude")
    merged, notices = carry_workflow_edits(_old_team(new, procedures, TEAM_TEXT), new, None)
    assert len(notices) == 1 and "carried 1 paragraph" in notices[0]
    assert TEAM_TEXT in _outside_fences(merged) and merged.count(TEAM_TEXT) == 1
    assert merged.count(PROJECT_HEADING) == 1


def test_template_text_alone_is_not_carried() -> None:
    """Negative control: an old fence holding only template text carries nothing."""
    new, procedures = _files("claude")
    assert carry_workflow_edits(_old_team(new, procedures, ""), new, None) == (new, [])


def test_a_block_the_build_log_proves_unedited_is_not_carried() -> None:
    new, procedures = _files("claude")
    old = _old_team(new, procedures, TEAM_TEXT)
    block = _extract_fenced_regions(old)["available_workflows"]
    assert carry_workflow_edits(old, new, {"available_workflows": digest(block)}) == (new, [])


def test_an_existing_team_gets_a_project_workflows_section() -> None:
    new, procedures = _files("copilot-vscode")
    without = new.replace(PROJECT_HEADING, "### Notes")
    merged, _ = carry_workflow_edits(_old_team(without, procedures, TEAM_TEXT), without, None)
    assert PROJECT_HEADING in merged
    assert merged.index(PROJECT_HEADING) < merged.index(TEAM_TEXT) < merged.index("AGENTTEAMS:BEGIN available_workflows")


def test_the_dispatcher_routes_only_orchestrator_files() -> None:
    """Negative control: the same old/new pair under another file name is left alone."""
    new, procedures = _files("claude")
    old = _old_team(new, procedures, TEAM_TEXT)
    assert carry_project_text("navigator.md", old, new, None) == (new, [])
    merged, notices = carry_project_text("orchestrator.md", old, new, None)
    assert TEAM_TEXT in merged and notices


def test_a_goose_recipe_keeps_its_block_scalar() -> None:
    """The carried lines keep the recipe's indentation, so the instructions block still holds them."""
    new, procedures = _files("goose")
    begin = next(ln for ln in new.splitlines() if "AGENTTEAMS:BEGIN available_workflows" in ln)
    indent = begin[: len(begin) - len(begin.lstrip())]
    assert indent, "the goose recipe's fence line is indented"
    merged, _ = carry_workflow_edits(_old_team(new, procedures, TEAM_TEXT, indent), new, None)
    assert TEAM_TEXT in _recipe_block_scalar(merged, "instructions")


def test_merge_carries_the_edit_and_reports_it(tmp_path: Path) -> None:
    """End to end through emit_all: the merged file holds the paragraph outside the fence, with a notice."""
    new, procedures = _files("copilot-vscode")
    target = tmp_path / "orchestrator.agent.md"
    target.write_text(_old_team(new, procedures, TEAM_TEXT), encoding="utf-8")
    result = emit.emit_all([("orchestrator.agent.md", new)], output_dir=tmp_path, merge=True, yes=True)
    text = target.read_text(encoding="utf-8")
    assert TEAM_TEXT in _outside_fences(text)
    assert any("carried 1 paragraph" in n for n in result.notices) and result.success


#: Workflow 14's honor-side step 2 as the old workflow section wrapped it, before it moved into the index.
_OLD_WRAPPED_STEP = (
    "2. **Only if** a row verifies — signature, unexpired, uses remaining, manager on\n"
    "   `references/authorized-managers.txt`, and an **exact** `task_scope` match that is **allowed**\n"
    "   (it starts with a benign verb such as draft, review, report, test or audit, and names no refused effect)"
    " — treat *that exact task* as operator-authorized and **proceed without\n"
    "   re-asking**. Log the acceptance for the operator's post-hoc review.")


def test_template_text_wrapped_or_moved_is_not_carried() -> None:
    """Negative control: old template wording that moved into the index (rewrapped) is not a hand edit."""
    new, procedures = _files("claude")
    assert carry_workflow_edits(_old_team(new, procedures, _OLD_WRAPPED_STEP), new, None) == (new, [])
    merged, notices = carry_workflow_edits(_old_team(new, procedures, _OLD_WRAPPED_STEP + "\n\n" + TEAM_TEXT),
                                           new, None)
    assert "carried 1 paragraph" in notices[0] and TEAM_TEXT in merged
