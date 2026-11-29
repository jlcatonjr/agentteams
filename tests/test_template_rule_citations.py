"""Templates cite a rule by what it says, never by a bare number.

A generated team has two numbered rule lists: the instructions file's Constitutional Rules and the
orchestrator's own rules. The same number means a different rule in each ("Rule 11" is the
constraint-relaxing rule in one and cross-repository writes in the other), and this repository's own
instructions file has rules a generated team does not. A citation such as "(Rule 14)" in a template
therefore pointed generated teams at the wrong rule.

What this checks: a capitalised "Rule N" or "Rule-N" in any Markdown template, outside a code span.
What it does not: lower-case "rule N" (used for a list in the same file; a lower-case citation of
another file's list would pass), "Invariant rule N", a citation split across two lines, and shipped
files that are not Markdown.
"""

from __future__ import annotations

import re
from pathlib import Path

_TEMPLATES = Path(__file__).resolve().parents[1] / "agentteams" / "templates"
_CITATION = re.compile(r"(?<!Invariant )\bRules?[ -]\d+")
_CODE_SPAN = re.compile(r"`[^`\n]*`")


def test_no_template_cites_a_rule_by_bare_number() -> None:
    offenders = []
    for path in sorted(_TEMPLATES.rglob("*.md")):
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if _CITATION.search(_CODE_SPAN.sub("", line)):
                offenders.append(f"{path.relative_to(_TEMPLATES)}:{number}: {line.strip()[:100]}")
    assert not offenders, "name the rule instead of numbering it:\n" + "\n".join(offenders)


def test_the_check_sees_what_it_should() -> None:
    assert _CITATION.search("re-check its evidence (Rule 14).")
    assert _CITATION.search("clearance (Rules 1, 11, 14)")
    assert _CITATION.search("the Rule-12 partition")
    assert not _CITATION.search("re-enter Invariant Rule 2 below")
    assert not _CITATION.search("see rule 7 of this table")
    assert not _CITATION.search(_CODE_SPAN.sub("", "listed as `not a Rule 9 status`"))
