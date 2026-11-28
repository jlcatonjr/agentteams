"""Whole-value validators refuse a trailing newline.

``re.match`` with a pattern ending in ``$`` accepts ``value + "\\n"``, because ``$`` also matches just before a
final newline. The validators below check one whole value (an id, a host, a key id, a date), so each uses
``fullmatch``. Every case pairs the newline-suffixed value (refused) with the same value without it (accepted).
"""
from __future__ import annotations

import ast
from datetime import datetime
from pathlib import Path

import pytest

from agentteams import fence_inject, surface_matrix
from agentteams.vulnscan import escalations, grant_v2, handoff, merge_digest, notes, run_records

ROOT = Path(__file__).resolve().parent.parent / "agentteams"

#: Modules whose module-level ``^...$`` patterns all validate one whole value (no line parsers among them).
WHOLE_VALUE_MODULES = (
    "carveouts.py", "fence_inject.py", "surface_matrix.py", "vulnscan/known.py", "vulnscan/escalations.py",
    "vulnscan/grant_v2.py", "vulnscan/handoff.py", "vulnscan/notes.py", "vulnscan/merge_digest.py",
    "vulnscan/run_records.py",
)


def _anchored_match_calls(path: Path) -> list[str]:
    """Return ``name:line`` for each ``NAME.match(`` on a module-level, flagless ``re.compile("...$")``."""
    tree = ast.parse(path.read_text("utf-8"))
    anchored = set()
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) and isinstance(node.value, ast.Call):
            call = node.value
            if getattr(call.func, "attr", "") == "compile" and len(call.args) == 1 and not call.keywords \
                    and isinstance(call.args[0], ast.Constant) and str(call.args[0].value).endswith("$"):
                anchored.add(node.targets[0].id)
        if isinstance(node, ast.ImportFrom):
            anchored.update(a.asname or a.name for a in node.names if a.name.isupper() and "HEX" in a.name)
    return [f"{n.func.value.id}:{n.lineno}" for n in ast.walk(tree)
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "match"
            and isinstance(n.func.value, ast.Name) and n.func.value.id in anchored]


@pytest.mark.parametrize("rel", WHOLE_VALUE_MODULES)
def test_whole_value_validators_use_fullmatch(rel):
    assert not _anchored_match_calls(ROOT / rel), rel


def test_guard_sees_a_match_call(tmp_path):
    """Negative control: the guard flags ``.match(`` on an anchored pattern and passes ``fullmatch``."""
    src = tmp_path / "m.py"
    src.write_text('import re\n_ID_RE = re.compile(r"^a$")\nx = _ID_RE.match("a")\n', "utf-8")
    assert _anchored_match_calls(src) == ["_ID_RE:3"]
    src.write_text('import re\n_ID_RE = re.compile(r"^a$")\nx = _ID_RE.fullmatch("a")\n', "utf-8")
    assert _anchored_match_calls(src) == []


def test_fence_id_base():
    assert fence_inject._unique_fence_id("", "retro_fit") == "retro_fit"
    with pytest.raises(ValueError):
        fence_inject._unique_fence_id("", "retro_fit\n")


def test_surface_matrix_names():
    assert surface_matrix._clean(["Read", "Read\n"]) == ["Read", "(invalid entry)"]


def test_grant_host_pair_and_formula_and_window():
    assert grant_v2.pair("web1:nginx", what="x") == ("web1", "nginx")
    with pytest.raises(ValueError):
        grant_v2.pair("web1\n:nginx", what="x")
    assert grant_v2.refused_formula("jq") == "" and grant_v2.refused_formula("jq\n")
    noon = datetime(2026, 1, 1, 12, 0)
    assert grant_v2.in_window("11:00-13:00", noon) and not grant_v2.in_window("11:00-13:00\n", noon)


def test_escalation_ids():
    with pytest.raises(escalations.EscalationError, match="malformed escalation id"):
        escalations.build_resolution("ve-0123456789abcdef\n", "why", "k1")
    with pytest.raises(escalations.EscalationError, match="malformed key_id"):
        escalations.build_resolution("ve-0123456789abcdef", "why", "k1\n")


def test_note_and_known_entry_ids(tmp_path, monkeypatch):
    monkeypatch.setattr(notes, "notes_dir", lambda: tmp_path)
    assert notes.remove("note-0123456789abcdef") is False
    with pytest.raises(ValueError):
        notes.remove("note-0123456789abcdef\n")
    from agentteams.vulnscan import known

    monkeypatch.setattr(known, "store_dir", lambda: tmp_path)
    (tmp_path / "vk-0123456789abcdef\n.json").write_text("{}", "utf-8")
    assert known.remove("vk-0123456789abcdef\n") is False
    assert (tmp_path / "vk-0123456789abcdef\n.json").exists()


def test_handoff_id(tmp_path):
    with pytest.raises(Exception, match="handoff"):
        handoff.verify_directive(tmp_path, "h1\n")


def test_merge_digest_pr_and_run_name():
    sha = "a" * 40
    assert merge_digest.GreenPr("github.com/o/r", 1, sha)
    with pytest.raises(ValueError):
        merge_digest.GreenPr("github.com/o/r\n", 1, sha)
    with pytest.raises(ValueError):
        merge_digest.GreenPr("github.com/o/r", 1, sha + "\n")
    assert "2026-01-02:" in merge_digest.render_script([], "2026-01-02")
    assert "(unknown)" in merge_digest.render_script([], "2026-01-02\n")


def test_run_record_previous_id(tmp_path):
    status = tmp_path / "status.json"
    status.write_text('{"run_id": "run-1"}', "utf-8")
    assert run_records._previous_id(status) == "run-1"
    status.write_text('{"run_id": "run-1\\n"}', "utf-8")
    assert run_records._previous_id(status).startswith("earlier-")
