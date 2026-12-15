"""Every generated agent body stays within a 28,000-character budget, or under its own falling ceiling.

The 30,000-character limit is GitHub Copilot's (it may truncate an agent body past it; see
``copilot_body_limit.py``), so the 28,000 budget, which leaves a margin for an operator's own notes, is
asserted for the two Copilot renderings. Claude, Goose and agents-md bodies are within a few characters of
the Copilot ones (the same template, a different wrapper), so they are held to the same number. A Codex
body carries about 4,000 more characters of wrapper (its tool-limit and hand-off translation), so a Codex
agent over the budget gets its own measured ceiling in :data:`CODEX_CEILINGS`. The security body keeps its
own ceiling in every framework (:data:`CEILINGS`; operator ruling: its prohibitions, triggers and
carve-out limits stay in the body). Procedures and catalogues belong in ``references/*.reference.md``; the
body keeps the rule statements, triggers and an index.

A ceiling may only fall: a body over it fails, and a ceiling more than :data:`STALE_SLACK` characters
above the measured size, or kept for an agent now within the budget, also fails so the room gained is not
given back. What "body" means for each framework is defined in ``tests/_rendered_bodies.py``.
"""

from __future__ import annotations

import pytest

from tests import _rendered_bodies as R

#: Characters per agent body.
BUDGET = 28_000

#: Per-agent ceilings for bodies over the budget, in every framework. LOWER these; never raise one.
CEILINGS: dict[str, int] = {
    "security": 56_604,
}

#: Extra per-agent ceilings for Codex bodies only (their wrapper adds about 4,000 characters).
CODEX_CEILINGS: dict[str, int] = {
    "orchestrator": 32_106,  # +137: mandatory coord completion-notification line (operator ruling, 2026-12-14)
}


def ceilings_for(framework: str) -> dict[str, int]:
    """The ceilings that apply to *framework*'s bodies."""
    return {**CODEX_CEILINGS, **CEILINGS} if framework == "codex" else dict(CEILINGS)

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


def _largest(frameworks: tuple[str, ...]) -> dict[str, int]:
    """The largest body per agent slug across every example brief and the given frameworks."""
    out: dict[str, int] = {}
    for brief in R.BRIEFS:
        for framework in frameworks:
            for slug, body in R.bodies(brief, framework).items():
                out[slug] = max(out.get(slug, 0), len(body))
    return out


@pytest.mark.parametrize("framework", R.FRAMEWORKS)
@pytest.mark.parametrize("brief", R.BRIEFS)
def test_every_body_is_within_budget_or_its_ceiling(brief: str, framework: str) -> None:
    sizes = {slug: len(body) for slug, body in R.bodies(brief, framework).items()}
    assert sizes, f"{brief}/{framework}: no agent bodies were read"
    failures = over_budget(sizes, ceilings_for(framework))
    assert not failures, (f"{brief}/{framework}: agent bodies over the limit: {failures}. Move procedures, "
                          "catalogues and worked examples to references/*.reference.md and leave a read line.")


def test_no_ceiling_is_stale() -> None:
    stale = stale_ceilings(_largest(R.FRAMEWORKS), CEILINGS)
    stale += stale_ceilings(_largest(("codex",)), CODEX_CEILINGS)
    assert not stale, f"a ceiling is behind the measured sizes: {stale}"


def test_non_codex_bodies_track_the_copilot_size() -> None:
    """The same number holds for Claude, Goose and agents-md because their bodies match Copilot's closely."""
    copilot = _largest(("copilot-vscode",))
    for framework in ("claude", "goose", "agents-md"):
        other = _largest((framework,))
        far = {s: (other[s], copilot[s]) for s in copilot if s in other and abs(other[s] - copilot[s]) > 1_000}
        assert not far, f"{framework} bodies differ from Copilot's by over 1,000 characters: {far}"


def test_a_codex_ceiling_applies_to_codex_only() -> None:
    """Negative control: a Copilot orchestrator at the Codex ceiling fails; at it, a Codex one passes."""
    size = {"orchestrator": CODEX_CEILINGS["orchestrator"]}
    assert over_budget(size, ceilings_for("copilot-vscode")) and not over_budget(size, ceilings_for("codex"))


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
