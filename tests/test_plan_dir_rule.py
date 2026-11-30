"""Generated teams save plans in the tracked ``plans/YYYY-Www/`` folder, and existing teams receive the rule on merge.

The plan rule used to send every plan and steps CSV to ``tmp/by-week/``, a folder most repositories ignore, so a
team's plans were never committed. The rule now names ``plans/``, and a fenced, template-owned section states it, so
``--update --merge`` brings it to a team whose own unfenced rule still names the old folder.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from agentteams.fences import _TEMPLATE_AUTHORITATIVE_FENCES, _merge_fenced_content

ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = ROOT / "agentteams" / "templates"
FENCED = {
    "copilot-instructions.template.md": "9. **Every request must generate a plan**",
    "universal/orchestrator.template.md": "10. **Every request must generate a plan**",
}
_FENCE_RE = re.compile(r"<!-- AGENTTEAMS:BEGIN session_work_rule v=1 -->\n(.*?)<!-- AGENTTEAMS:END session_work_rule -->\n",
                       re.DOTALL)


def _rule(text: str, head: str) -> str:
    return next(line for line in text.splitlines() if line.startswith(head))


@pytest.mark.parametrize("rel", sorted(FENCED))
def test_session_work_rule_fence_renders_plan_dir(rel: str) -> None:
    text = (TEMPLATES / rel).read_text(encoding="utf-8")
    body = _FENCE_RE.search(text).group(1)
    assert "`plans/YYYY-Www/<plan-slug>.plan.md`" in body and "`plans/YYYY-Www/<plan-slug>.steps.csv`" in body
    assert "Rule S-8" in body and "committed to a tracked path before the session closes" in body
    assert re.search(r"^\| session_work_rule\s*\| FENCED", text, re.MULTILINE)
    rule = _rule(text, FENCED[rel])
    assert "saved to `plans/YYYY-Www/<plan-slug>.plan.md`" in rule and "commit both files" in rule
    assert "tmp/by-week/YYYY-Www/<plan-slug>" not in rule  # negative control: the old folder is no longer the home


def test_the_fence_is_template_authoritative() -> None:
    """A project cannot pin an edited copy with ``--shrink-policy=preserve``; extensions go in its own rules."""
    assert "session_work_rule" in _TEMPLATE_AUTHORITATIVE_FENCES


def test_rendered_teams_carry_the_rule() -> None:
    goldens = sorted(ROOT.glob("examples/*/expected/orchestrator.agent.md"))
    assert len(goldens) >= 4
    for golden in goldens:
        text = golden.read_text(encoding="utf-8")
        assert _FENCE_RE.search(text), golden
        assert "{" not in _FENCE_RE.search(text).group(1), golden  # no unresolved placeholder


def test_an_existing_team_gets_the_fence_on_merge_and_keeps_its_own_rule() -> None:
    new = (ROOT / "examples" / "software-project" / "expected" / "orchestrator.agent.md").read_text(encoding="utf-8")
    old_rule = _rule(new, FENCED["universal/orchestrator.template.md"]).replace("`plans/YYYY-Www/", "`tmp/by-week/YYYY-Www/")
    old = _FENCE_RE.sub("", new).replace(_rule(new, FENCED["universal/orchestrator.template.md"]), old_rule)
    assert "BEGIN session_work_rule" not in old
    result = _merge_fenced_content(new, old)
    assert result.parse_errors == [] and "session_work_rule" in result.sections_added
    assert _FENCE_RE.search(result.merged_content)
    assert old_rule in result.merged_content  # the unfenced rule is the team's own and is kept as it was
    merged = result.merged_content  # inserted after the nearest preceding fence the team has, within the core
    assert merged.index("END constitutional_core") < merged.index("BEGIN session_work_rule") \
        < merged.index("BEGIN authority_hierarchy")
