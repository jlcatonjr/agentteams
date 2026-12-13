"""F9: under ``--shrink-policy=halt`` a brief-driven tightening of a template-authoritative fence must land.

Bug (handoff 2026-W50-agentteams-f9-tightening-not-rendered): setting ``github_management: false`` shortens the
``github_management_rule`` fence from the full authorization text to a one-line notice. ``_detect_fence_shrink``
reads that as a shrink, and under ``halt`` the whole file's write was refused, so the instruction file kept the
*permissive* rule while the brief said off. Under ``preserve`` the fence is never pinned (template-authoritative),
so only ``halt`` was affected.

Fix: under halt, a template-authoritative fence whose on-disk block is byte-identical to a render agentteams
recorded authoring (:mod:`agentteams.fence_baseline`) is released (``shrink_unedited``): no hand edit or tampering
exists for the halt to protect. Rule 12, what the exclusion newly permits: an *edited* or *unrecorded*
authoritative fence still halts (tamper signal kept, test below), the shrink notice still fires, and the old body
still goes to the ``.lost`` sidecar.
"""

from __future__ import annotations

from agentteams import emit
from agentteams import fence_baseline as fb
from agentteams import github_management as gm


def _fenced(sid: str, body: str) -> str:
    return f"<!-- AGENTTEAMS:BEGIN {sid} v=1 -->\n{body.rstrip(chr(10))}\n<!-- AGENTTEAMS:END {sid} -->\n"


SID = "github_management_rule"
ON = _fenced(SID, gm.section_body({"github_management": True}))
OFF = _fenced(SID, gm.section_body({"github_management": False}))


def _doc(block: str) -> str:
    return "# Instructions\n\n" + block + "\nTail kept.\n"


def test_on_to_off_is_a_shrink():
    """Precondition of the bug: the tightening reads as a shrink, so halt would refuse it."""
    mr = emit._merge_fenced_content(_doc(OFF), _doc(ON), halt_on_shrink=True)
    assert any(SID in n for n in mr.shrink_notices)


def test_unedited_authoritative_fence_is_released_under_halt():
    baseline = {SID: fb.digest(ON)}
    mr = emit._merge_fenced_content(_doc(OFF), _doc(ON), halt_on_shrink=True, fence_baseline=baseline)
    assert SID in mr.shrink_unedited
    assert SID in mr.sections_replaced
    assert "not authorized by default" in mr.merged_content
    assert "authorized for this team by default" not in mr.merged_content
    assert mr.shrink_notices, "the release must never be silent"
    assert SID in mr.lost_fence_bodies, "the old body must reach the .lost sidecar"


def test_edited_authoritative_fence_still_halts():
    """Tamper signal kept: a hand-edited authoritative fence does not match its digest and is not released."""
    baseline = {SID: fb.digest(ON)}
    tampered = ON.replace("Routine GitHub work", "All GitHub work, merges included,")
    mr = emit._merge_fenced_content(_doc(OFF), _doc(tampered), halt_on_shrink=True, fence_baseline=baseline)
    assert SID not in mr.shrink_unedited


def test_unrecorded_authoritative_fence_still_halts():
    mr = emit._merge_fenced_content(_doc(OFF), _doc(ON), halt_on_shrink=True, fence_baseline=None)
    assert SID not in mr.shrink_unedited


def test_ordinary_fence_is_not_released_under_halt():
    """Scope: halt's behaviour for project-extensible fences is unchanged."""
    sid = "project_notes_like"
    old = _fenced(sid, "- keep `a.py`\n- keep `b.py`\n- keep `c.py`\n")
    new = _fenced(sid, "- keep\n")
    mr = emit._merge_fenced_content(_doc(new), _doc(old), halt_on_shrink=True, fence_baseline={sid: fb.digest(old)})
    assert sid not in mr.shrink_unedited


def test_preserve_path_unchanged_for_authoritative_fence():
    """Under preserve an authoritative fence was always replaced; the baseline release stays off for it there."""
    mr = emit._merge_fenced_content(_doc(OFF), _doc(ON), preserve_on_shrink=True, fence_baseline={SID: fb.digest(ON)})
    assert SID in mr.sections_replaced
    assert SID not in mr.shrink_unedited
