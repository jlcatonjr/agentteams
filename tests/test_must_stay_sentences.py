"""Every prohibition in the security and orchestrator bodies stays in the rendered body.

When procedures and rule detail move from these two agents into reference files, a prohibition, a HALT
condition or a limit on a carve-out must not move with them: an agent that skips a reference would then act
without it. ``tests/fixtures/must_stay_sentences.json`` records every sentence of
``security.template.md`` and ``orchestrator.template.md`` that contains *never*, *must not*, *only*, a
form of *refuse*, or *HALT*, taken from the templates before any content moved. Each one must appear in the
rendered body of that agent, for every example brief and all six frameworks. A ``{PLACEHOLDER}`` in a
recorded sentence matches up to :data:`PLACEHOLDER_SPAN` characters of rendered text; whitespace is
compared collapsed.
"""

from __future__ import annotations

import functools
import json
import re
from pathlib import Path

import pytest

from tests import _rendered_bodies as R

BASELINE = Path(__file__).parent / "fixtures" / "must_stay_sentences.json"
TEMPLATES = R.ROOT / "agentteams" / "templates" / "universal"
PLACEHOLDER_SPAN = 400

KEYWORD_RE = re.compile(r"\bnever\b|\bmust not\b|\bonly\b|\brefus\w*|\bHALT", re.IGNORECASE)
_UNIT_START_RE = re.compile(r"^\s*(?:[-*+] |\d+[.)] |#{1,6} |<!--|```|>|\|)")
_SENTENCE_END_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9*_`\"(❌✅⛔])")
_MARKER_RE = re.compile(r"^(?:[-*+]|\d+[.)]|>)\s+")
_PLACEHOLDER_RE = re.compile(r"\{(?:MANUAL:)?[A-Z][A-Z0-9_]*\}")


def _units(text: str) -> list[str]:
    """Paragraphs, list items, table rows and headings, each joined onto one line."""
    out: list[str] = []
    cur: list[str] = []
    for line in text.splitlines():
        if not line.strip() or _UNIT_START_RE.match(line):
            if cur:
                out.append(" ".join(cur))
            cur = [line.strip()] if line.strip() else []
            continue
        cur.append(line.strip())
    if cur:
        out.append(" ".join(cur))
    return out


def must_stay_sentences(text: str) -> list[str]:
    """Return each distinct sentence of a template *text* that contains a prohibition keyword.

    A leading list or quote marker is dropped, so a sentence still matches when its list is renumbered or
    turned into another list. A table row is kept whole.

    Args:
        text: A template's text, front matter included or not.

    Returns:
        Sentences with whitespace collapsed, in file order.
    """
    if text.startswith("---\n"):
        text = text.split("\n---\n", 1)[1]
    out: list[str] = []
    for unit in _units(text):
        unit = _MARKER_RE.sub("", unit, count=1)
        for sentence in _SENTENCE_END_RE.split(unit):
            sentence = " ".join(sentence.split())
            if KEYWORD_RE.search(sentence) and sentence not in out:
                out.append(sentence)
    return out


@functools.cache
def _pattern(sentence: str) -> re.Pattern[str]:
    parts = _PLACEHOLDER_RE.split(sentence)
    return re.compile(f".{{0,{PLACEHOLDER_SPAN}}}?".join(re.escape(p) for p in parts), re.DOTALL)


def missing_from(body: str, sentences: list[str]) -> list[str]:
    """Return the recorded *sentences* not present in a rendered *body* (whitespace collapsed)."""
    flat = " ".join(body.split())
    return [s for s in sentences if not _pattern(s).search(flat)]


def _baseline() -> dict[str, list[str]]:
    return json.loads(BASELINE.read_text(encoding="utf-8"))


def test_the_baseline_covers_both_agents() -> None:
    data = _baseline()
    assert set(data) == {"security", "orchestrator"}
    assert all(len(v) > 50 for v in data.values()), {k: len(v) for k, v in data.items()}
    assert any("HALT" in s for s in data["security"]) and any("never" in s for s in data["orchestrator"])


@pytest.mark.parametrize("framework", R.FRAMEWORKS)
@pytest.mark.parametrize("brief", R.BRIEFS)
def test_every_must_stay_sentence_is_in_the_rendered_body(brief: str, framework: str) -> None:
    bodies = R.bodies(brief, framework)
    for slug, sentences in _baseline().items():
        lost = missing_from(bodies[slug], sentences)
        assert not lost, (f"{brief}/{framework}: {slug} lost {len(lost)} prohibition sentence(s), e.g. "
                          f"{lost[:3]}. A prohibition, HALT condition or carve-out limit stays in the body.")


def test_a_removed_or_reworded_sentence_is_caught() -> None:
    """Negative control: deleting one recorded sentence, or weakening one word, is reported."""
    body = R.bodies("software-project", "copilot-vscode")["security"]
    sentences = _baseline()["security"]
    assert missing_from(body, sentences) == []
    target = next(s for s in sentences if "never" in s and not _PLACEHOLDER_RE.search(s))
    flat = " ".join(body.split())
    assert target in flat
    assert missing_from(flat.replace(target, ""), sentences) == [target]
    assert target in missing_from(flat.replace(target, target.replace("never", "rarely", 1)), sentences)


def test_the_extractor_finds_each_keyword() -> None:
    """Negative control for the extractor: one sentence per keyword is found, an ordinary one is not."""
    text = ("Run the check. It must not skip a row. Never relax a gate.\n\n"
            "- Only the operator signs.\n- A refused row stays refused.\n\n| x | HALT |\n")
    found = must_stay_sentences(text)
    assert found == ["It must not skip a row.", "Never relax a gate.", "Only the operator signs.",
                     "A refused row stays refused.", "| x | HALT |"]


def test_the_baseline_was_taken_from_these_templates() -> None:
    """Every recorded sentence came from its template's extraction, not from hand-written text.

    A sentence is found by the same whitespace-collapsed search the rendered check uses, so one moved
    within the template (a rule's procedure detail into its workflow section) still counts. Once content
    moves to a reference, a later change extends this check to the template plus that reference.
    """
    for slug, sentences in _baseline().items():
        extra = missing_from((TEMPLATES / f"{slug}.template.md").read_text(encoding="utf-8"), sentences)
        assert not extra, f"{slug}: recorded sentences not found in the template: {extra[:3]}"
