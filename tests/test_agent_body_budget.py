"""Every generated agent body stays within a 28,000-character budget, or under its own falling ceiling.

GitHub Copilot may truncate an agent body past 30,000 characters (``copilot_body_limit.py``); the budget
leaves a margin for an operator's own notes. The rule applies to every framework, because a body that
holds a procedure or catalogue is too long for any of them: procedures and catalogues belong in
``references/*.reference.md``, and the body keeps the rule statements, triggers and an index.

Two bodies were already over the budget when this test was written. They carry a ceiling in
:data:`CEILINGS`, seeded at the largest size measured across the example briefs and the six frameworks.
A ceiling may only fall: a body over it fails, and a ceiling more than :data:`STALE_SLACK` characters
above the measured size, or kept for an agent now within the budget, also fails so the room gained is
not given back. What "body" means for each framework is defined in ``tests/_rendered_bodies.py``.
"""

from __future__ import annotations

import pytest

from tests import _rendered_bodies as R

#: Characters per agent body.
BUDGET = 28_000

#: Per-agent ceilings for bodies over the budget. LOWER these as content moves out; never raise one.
CEILINGS: dict[str, int] = {
    "orchestrator": 96_638,
    "security": 67_365,
}

#: How far a ceiling may sit above the measured size before it must be lowered.
STALE_SLACK = 1_000


def over_budget(sizes: dict[str, int], ceilings: dict[str, int]) -> list[str]:
    """Return one message per agent whose size exceeds its ceiling, or the budget when it has none."""
    return [f"{slug}: {size:,} characters (limit {ceilings.get(slug, BUDGET):,})"
            for slug, size in sorted(sizes.items()) if size > ceilings.get(slug, BUDGET)]


def stale_ceilings(sizes: dict[str, int], ceilings: dict[str, int]) -> list[str]:
    """Return one message per ceiling that is no longer needed or sits too far above the measured size."""
    out = []
    for slug, ceiling in sorted(ceilings.items()):
        size = sizes.get(slug, 0)
        if size <= BUDGET:
            out.append(f"{slug}: {size:,} characters is within the budget; remove its ceiling")
        elif ceiling - size > STALE_SLACK:
            out.append(f"{slug}: ceiling {ceiling:,} is {ceiling - size:,} above the measured {size:,}; lower it")
    return out


@pytest.fixture(scope="module")
def largest() -> dict[str, int]:
    """The largest body per agent slug across every example brief and framework."""
    out: dict[str, int] = {}
    for brief in R.BRIEFS:
        for framework in R.FRAMEWORKS:
            for slug, body in R.bodies(brief, framework).items():
                out[slug] = max(out.get(slug, 0), len(body))
    return out


@pytest.mark.parametrize("framework", R.FRAMEWORKS)
@pytest.mark.parametrize("brief", R.BRIEFS)
def test_every_body_is_within_budget_or_its_ceiling(brief: str, framework: str) -> None:
    sizes = {slug: len(body) for slug, body in R.bodies(brief, framework).items()}
    assert sizes, f"{brief}/{framework}: no agent bodies were read"
    failures = over_budget(sizes, CEILINGS)
    assert not failures, (f"{brief}/{framework}: agent bodies over the limit: {failures}. Move procedures, "
                          "catalogues and worked examples to references/*.reference.md and leave a read line.")


def test_no_ceiling_is_stale(largest: dict[str, int]) -> None:
    stale = stale_ceilings(largest, CEILINGS)
    assert not stale, f"CEILINGS is behind the measured sizes: {stale}"


def test_a_padded_body_fails_the_budget() -> None:
    """Negative control: a real body padded past the budget fails, and one past its ceiling fails too."""
    bodies = R.bodies("software-project", "copilot-vscode")
    padded = {"navigator": len(bodies["navigator"] + "x" * BUDGET)}
    assert over_budget(padded, CEILINGS) and over_budget({"security": CEILINGS["security"] + 1}, CEILINGS)
    assert not over_budget({"navigator": BUDGET, "security": CEILINGS["security"]}, CEILINGS)


def test_a_stale_ceiling_is_reported() -> None:
    """Negative control: a ceiling far above the size, or for a body within budget, is reported."""
    assert stale_ceilings({"security": CEILINGS["security"] - STALE_SLACK - 1}, {"security": CEILINGS["security"]})
    assert stale_ceilings({"security": BUDGET}, {"security": CEILINGS["security"]})
    assert not stale_ceilings({"security": CEILINGS["security"]}, {"security": CEILINGS["security"]})


def test_each_framework_body_excludes_its_wrapper() -> None:
    """Negative control for the body definition: front matter and file wrappers are not counted."""
    for framework in R.FRAMEWORKS:
        path = R.agent_files("software-project", framework)["navigator"]
        text = path.read_text(encoding="utf-8")
        body = R.body_of(framework, text)
        assert body.strip() and "Navigator" in body, framework
        if framework != "agents-md":
            assert len(body) < len(text), f"{framework}: the body should exclude the file's wrapper"
