"""One fence grammar: the term-index gate and the merge engine judge a file's fences alike.

``unfenced.validate_fences`` is the one parser. The merge engine (``fences._extract_fenced_regions``) calls it with
``orphan_end="ignore"``, which keeps its long-standing tolerance of an END outside any fence; the term-index gate
(``cli.term_check.fence_scan``) calls it strictly. Every other rule is the same on both paths.
"""
from __future__ import annotations

import pytest

from agentteams.cli.term_check import fence_scan
from agentteams.fences import _extract_fenced_regions
from agentteams.unfenced import FENCE_BEGIN_RE, FENCE_END_RE, FenceSpan, validate_fences


def _b(sid: str) -> str:
    return f"<!-- AGENTTEAMS:BEGIN {sid} v=1 -->\n"


def _e(sid: str) -> str:
    return f"<!-- AGENTTEAMS:END {sid} -->\n"


@pytest.mark.parametrize("text, problem", [
    (_b("x") + _b("y") + _e("y") + _e("x"), "Nested fence not allowed: 'y' inside 'x'"),
    ("a\n" + _e("x"), "Orphan END: 'x' closes no open fence"),
    (_b("x") + "a\n" + _e("y"), "Mismatched END: expected 'x', got 'y'"),
    (_b("x") + "a\n", "Unclosed fence: 'x' has no END marker"),
    (_b("s") + _e("s") + _b("s") + _e("s"), "Duplicate section_id 's'"),
])
def test_validate_fences_cases(text: str, problem: str) -> None:
    assert validate_fences(text) == problem


def test_two_well_formed_fences_give_two_spans() -> None:
    """Negative control: a well-formed file is not refused, and the spans slice out each whole block."""
    text = "intro\n" + _b("a") + "one\n" + _e("a") + "between\n" + _b("b") + _e("b")
    spans = validate_fences(text)
    assert [s.sid for s in spans] == ["a", "b"] and all(isinstance(s, FenceSpan) for s in spans)
    assert text[spans[0].start:spans[0].end] == _b("a") + "one\n" + _e("a")
    assert text[spans[0].body_start:spans[0].body_end] == "one\n"


def test_orphan_end_policy_differs_only_by_flag() -> None:
    text = "a\n" + _e("x") + _b("y") + "b\n" + _e("y")
    assert isinstance(validate_fences(text), str)
    assert [s.sid for s in validate_fences(text, orphan_end="ignore")] == ["y"]
    with pytest.raises(ValueError):
        validate_fences(text, orphan_end="warn")
    for broken in (_b("x") + _b("y"), _b("x") + _e("y"), _b("x"), _b("s") + _e("s") + _b("s") + _e("s")):
        assert validate_fences(broken) == validate_fences(broken, orphan_end="ignore")


def test_fence_scan_and_merge_agree_on_duplicates() -> None:
    """A repeated, well-closed section id: the merge engine refused it; the gate now refuses it too."""
    text = _b("s") + "alpha\n" + _e("s") + _b("s") + "beta\n" + _e("s")
    assert _extract_fenced_regions(text) == "Duplicate section_id 's'"
    kept, problem = fence_scan(text)
    assert problem == "Duplicate section_id 's'" and kept.strip() == "" and len(kept) == len(text)


def test_merge_still_ignores_an_orphan_end_and_the_gate_still_refuses_it() -> None:
    text = "a\n" + _e("x") + _b("y") + "b\n" + _e("y")
    assert _extract_fenced_regions(text) == {"y": _b("y") + "b\n" + _e("y")}
    assert fence_scan(text)[1] == "Orphan END: 'x' closes no open fence"


def test_fence_scan_keeps_bodies_and_offsets_across_line_endings() -> None:
    text = "out\r\n" + _b("x").replace("\n", "\r\n") + "in\r\n" + _e("x") + "after"
    kept, problem = fence_scan(text)
    assert problem is None and len(kept) == len(text) and kept.count("\n") == text.count("\n")
    assert kept.strip() == "in"


def test_public_names_are_the_private_ones() -> None:
    from agentteams import unfenced

    assert unfenced._FENCE_BEGIN_RE is FENCE_BEGIN_RE and unfenced._FENCE_END_RE is FENCE_END_RE


def test_the_gate_refuses_both_markers_on_one_line_where_the_engine_reads_one() -> None:
    """The gate never clears a file it refused before: two markers on one ``\\n`` line stay a FENCE defect."""
    text = _b("a") + "text\n" + "x " + _e("a").rstrip("\n") + " " + _b("b") + "more\n"
    assert [s.sid for s in validate_fences(text)] == ["a"]                       # the engine: one fence, closed
    kept, problem = fence_scan(text)
    assert problem == "line 3: a BEGIN and an END marker on one line" and kept.strip() == ""
    split_by_cr = _b("b").rstrip("\n") + "\r" + _e("b").rstrip("\n") + "\rtext\n"
    assert validate_fences(split_by_cr) != [] and fence_scan(split_by_cr)[1] is not None
