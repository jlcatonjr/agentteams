"""Regression tests for #602 Phase 2: managed-merge workflow template and Rule 11(d) third exemption."""

from __future__ import annotations

from pathlib import Path

import yaml

from agentteams import agents_md_order, budget, fences

REPO = Path(__file__).resolve().parents[1]
WORKFLOW_REPO = REPO / ".github" / "workflows" / "agentteams-managed-merge.yml"
WORKFLOW_DATA = REPO / "agentteams" / "data" / "agentteams-managed-merge.yml"
TEMPLATE = REPO / "agentteams" / "templates" / "copilot-instructions.template.md"


def test_managed_merge_workflow_matches_packaged_data() -> None:
    assert WORKFLOW_REPO.is_file() and WORKFLOW_DATA.is_file()
    assert WORKFLOW_REPO.read_text(encoding="utf-8") == WORKFLOW_DATA.read_text(encoding="utf-8")


def test_managed_merge_workflow_security_invariants() -> None:
    text = WORKFLOW_DATA.read_text(encoding="utf-8")
    doc = yaml.safe_load(text)
    assert doc["name"] == "agentteams managed merge"
    assert doc["permissions"] == {}
    assert "agentteams-managed-merge-pr-${{ inputs.pr }}" in doc["concurrency"]["group"]
    assert set(doc["jobs"]) == {"merge", "dispatch"}

    merge_job = doc["jobs"]["merge"]
    assert merge_job["permissions"] == {"contents": "write", "pull-requests": "write"}
    assert "workflows" not in merge_job["permissions"]

    dispatch_job = doc["jobs"]["dispatch"]
    assert dispatch_job["needs"] == "merge"
    assert dispatch_job["permissions"] == {"actions": "write", "contents": "read"}
    assert "workflows" not in dispatch_job["permissions"]

    assert "persist-credentials: false" in text
    assert "--require-hashes --no-deps --only-binary :all:" in text
    assert "python -I -m agentteams --verify-managed-merge" in text
    assert "gh pr merge \"$PR_NUMBER\" --merge --match-head-commit \"$HEAD_SHA\"" in text
    assert "--admin" not in text and "--auto" not in text and "--delete-branch" not in text
    assert "PR_NUMBER: ${{ inputs.pr }}" in text
    # inputs.pr must never be interpolated directly into a run: script
    for job in doc["jobs"].values():
        for step in job["steps"]:
            assert "${{ inputs.pr }}" not in (step.get("run") or "")


def test_managed_merge_rule_fence_and_registries() -> None:
    tpl = TEMPLATE.read_text(encoding="utf-8")
    assert "<!-- AGENTTEAMS:BEGIN managed_merge_rule v=1 -->" in tpl
    assert "<!-- AGENTTEAMS:END managed_merge_rule -->" in tpl
    assert "third named constraint-relaxing exemption" in tpl
    assert "These three are the only such authorizations" in tpl
    assert "managed_merge_rule" in fences._TEMPLATE_AUTHORITATIVE_FENCES
    assert "managed_merge_rule" in budget.AUTHORIZATION_FENCE_IDS
    assert "managed_merge_rule" in agents_md_order.GOVERNANCE_FENCE_IDS
