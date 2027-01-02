"""Generated teams save plans in the tracked ``plans/YYYY-Www/`` folder, and existing teams receive the rule on merge.

The plan rule used to send every plan and steps CSV to ``tmp/by-week/``, a folder most repositories ignore, so a
team's plans were never committed. The rule now names ``plans/``, and a fenced, template-owned section of the
instruction file states it, so ``--update --merge`` brings it to a team whose own unfenced rule still names the old
folder. The orchestrator carries no copy (operator ruling: its body budget); it names ``{PLAN_DIR}`` in its rule.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from agentteams.fences import _TEMPLATE_AUTHORITATIVE_FENCES, _merge_fenced_content

ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = ROOT / "agentteams" / "templates"
INSTRUCTIONS = "copilot-instructions.template.md"
ORCHESTRATOR = "universal/orchestrator.template.md"
RULE_HEAD = {INSTRUCTIONS: "9. **Every request must generate a plan**",
             ORCHESTRATOR: "10. **Every request must generate a plan**"}
_FENCE_RE = re.compile(r"<!-- AGENTTEAMS:BEGIN session_work_rule v=1 -->\n(.*?)<!-- AGENTTEAMS:END session_work_rule -->\n",
                       re.DOTALL)


def _rule(text: str, head: str) -> str:
    return next(line for line in text.splitlines() if line.startswith(head))


def test_session_work_rule_fence_renders_plan_dir() -> None:
    text = (TEMPLATES / INSTRUCTIONS).read_text(encoding="utf-8")
    body = _FENCE_RE.search(text).group(1)
    assert "`plans/YYYY-Www/" in body and "committed before the session closes" in body
    assert "Rule S-1" in body and "Rule S-8" in body and "pre-commit hook" in body
    assert "notes, drafts" not in body  # the rule covers plans and steps CSVs only
    assert re.search(r"^\| session_work_rule\s*\| FENCED", text, re.MULTILINE)
    rule = _rule(text, RULE_HEAD[INSTRUCTIONS])
    assert "saved to `{PLAN_DIR}/YYYY-Www/<plan-slug>.plan.md`" in rule and "{PLAN_COMMIT_CLAUSE}" in rule


def test_the_orchestrator_names_the_folder_and_carries_no_copy() -> None:
    text = (TEMPLATES / ORCHESTRATOR).read_text(encoding="utf-8")
    assert "session_work_rule" not in text  # negative control: the section lives in the instruction file only
    assert "saved to `{PLAN_DIR}/YYYY-Www/<plan-slug>.plan.md`" in _rule(text, RULE_HEAD[ORCHESTRATOR])
    procedures = (TEMPLATES / "universal" / "orchestrator-workflows.reference.template.md").read_text(encoding="utf-8")
    assert "Create the week folder if it does not exist{PLAN_COMMIT_CLAUSE}; read {PLAN_EARLIER_READ}." in procedures


def _render(**extra: object) -> dict[str, str]:
    import json
    import warnings

    from agentteams import analyze
    from agentteams.cli.render_pipeline import _build_final_rendered
    from agentteams.frameworks.registry import FRAMEWORKS

    brief = json.loads((ROOT / "examples" / "software-project" / "brief.json").read_text(encoding="utf-8")) | extra
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        manifest = analyze.build_manifest(brief, framework="claude")
        return dict(_build_final_rendered(manifest, FRAMEWORKS["claude"](), "x"))


def _plan_files(out: dict[str, str]) -> list[str]:
    files = [v for k, v in out.items() if k.endswith("CLAUDE.md")]
    assert files, sorted(out)
    return files


def test_a_default_render_carries_the_section_and_the_tracked_folder() -> None:
    for text in _plan_files(_render()):
        assert _FENCE_RE.search(text) and "| session_work_rule" in text
        assert "saved to `plans/YYYY-Www/<plan-slug>.plan.md`" in text and "commit both files" in text
        assert "{PLAN_" not in text


def test_legacy_plan_folder_omits_the_section_and_keeps_the_earlier_wording() -> None:
    for text in _plan_files(_render(legacy_plan_folder=True)):
        assert "session_work_rule" not in text and "Plans are committed" not in text
        assert "saved to `tmp/by-week/YYYY-Www/<plan-slug>.plan.md`" in text and "commit both files" not in text
        assert "read legacy undated plans from `tmp/` when canonical week-organized storage is absent" in text
        assert "`plans/YYYY-Www/" not in text and "{PLAN_" not in text


def test_only_the_boolean_true_opts_out() -> None:
    for text in _plan_files(_render(legacy_plan_folder="true")):  # a string is not an opt-out
        assert _FENCE_RE.search(text)


def test_the_key_is_declared_in_the_schema_and_set_in_this_repository_brief() -> None:
    import json

    schema = json.loads((ROOT / "agentteams" / "schemas" / "project-description.schema.json").read_text("utf-8"))
    assert schema["properties"]["legacy_plan_folder"]["type"] == "boolean"
    assert schema["properties"]["legacy_plan_folder"]["default"] is False
    brief = ROOT / ".github" / "agents" / "_build-description.json"
    if brief.exists():  # the --self render keeps tmp/by-week until the operator rules on adoption
        assert json.loads(brief.read_text("utf-8"))["legacy_plan_folder"] is True


def test_the_fence_is_template_authoritative() -> None:
    """A project cannot pin an edited copy with ``--shrink-policy=preserve``; extensions go in its own rules."""
    assert "session_work_rule" in _TEMPLATE_AUTHORITATIVE_FENCES


def test_rendered_orchestrators_name_the_tracked_folder() -> None:
    goldens = sorted(ROOT.glob("examples/*/expected/orchestrator.agent.md"))
    assert len(goldens) >= 4
    for golden in goldens:
        text = golden.read_text(encoding="utf-8")
        assert "saved to `plans/YYYY-Www/<plan-slug>.plan.md`" in text and "{PLAN_" not in text, golden
        procedures = (golden.parent / "references" / "orchestrator-workflows.reference.md").read_text("utf-8")
        assert "commit both files before the session closes" in procedures and "{PLAN_" not in procedures, golden
        assert "`plans/YYYY-Www/<plan-slug>.plan.md`" in procedures, golden
        assert "`plans/YYYY-Www/<plan-slug>.steps.csv`" in procedures, golden


def test_an_existing_team_gets_the_fence_on_merge_and_keeps_its_own_rule() -> None:
    new = next(v for k, v in _render().items() if k.endswith("CLAUDE.md"))
    rule = _rule(new, RULE_HEAD[INSTRUCTIONS])
    old_rule = rule.replace("`plans/YYYY-Www/", "`tmp/by-week/YYYY-Www/")
    old = _FENCE_RE.sub("", new).replace(rule, old_rule)
    assert "BEGIN session_work_rule" not in old
    result = _merge_fenced_content(new, old)
    assert result.parse_errors == [] and "session_work_rule" in result.sections_added
    assert _FENCE_RE.search(result.merged_content)
    assert old_rule in result.merged_content  # the unfenced rule is the team's own and is kept as it was
