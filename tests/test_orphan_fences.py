"""Orphaned co-owner fences in the shared AGENTS.md: the diagnostic, --doctor line and --prune-orphan-fences."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from agentteams.backup import BACKUP_DIR_NAME
from agentteams.doctor import run_doctor
from agentteams.frameworks._agents_md_ownership import (
    orphaned_co_owner_fences,
    remove_co_owner_fence,
    rendered_from_evidence,
)
from agentteams.orphan_fences import doctor_lines, rendered_frameworks, run_prune_orphan_fences


def _fence(fid: str, body: str = "notes") -> str:
    return f"<!-- AGENTTEAMS:BEGIN {fid} v=1 -->\n{body}\n<!-- AGENTTEAMS:END {fid} -->"


HEAD = "# Team\n\nOperator text above.\n"
TAIL = "\n## Operator section\n\nKept   exactly.  \n"


def _doc(*fids: str) -> str:
    return HEAD + "".join("\n" + _fence(f) + "\n" for f in fids) + TAIL


def _project(tmp_path: Path, text: str | bytes, frameworks: tuple[str, ...] = ()) -> Path:
    data = text.encode("utf-8") if isinstance(text, str) else text
    (tmp_path / "AGENTS.md").write_bytes(data)
    for fw in frameworks:
        (tmp_path / {"grok": ".grok/agents", "antigravity": ".agents/agents", "codex": ".codex/agents"}[fw]).mkdir(
            parents=True)
    return tmp_path


# -- diagnostic -------------------------------------------------------------------------------------------------

def test_none_orphaned():
    assert orphaned_co_owner_fences(HEAD, set()) == []
    assert orphaned_co_owner_fences(_doc("grok_runtime"), {"grok"}) == []


def test_one_orphaned_rendered_surface_not_reported():
    text = _doc("grok_runtime", "codex_write_policy")
    assert orphaned_co_owner_fences(text, {"codex", "goose"}) == ["grok_runtime"]


def test_several_orphaned_sorted_deduplicated():
    text = _doc("grok_runtime", "codex_write_policy", "antigravity_runtime", "grok_runtime")
    assert orphaned_co_owner_fences(text, frozenset()) == ["antigravity_runtime", "codex_write_policy", "grok_runtime"]


def test_rendered_frameworks_from_dirs_and_pin(tmp_path):
    _project(tmp_path, HEAD, ("grok",))
    (tmp_path / ".agentteams").mkdir()
    (tmp_path / ".agentteams" / "pin.json").write_text(
        json.dumps({"pinned_framework": "goose", "frameworks": ["goose", "codex"]}), encoding="utf-8")
    assert {"grok", "goose", "codex"} <= rendered_frameworks(tmp_path)
    assert "antigravity" not in rendered_frameworks(tmp_path)


# -- doctor -----------------------------------------------------------------------------------------------------

def test_doctor_line_warn_names_flag(tmp_path, capsys):
    _project(tmp_path, _doc("grok_runtime", "codex_write_policy"), ("codex",))
    lines = doctor_lines(tmp_path)
    assert len(lines) == 1 and "WARN" in lines[0] and "grok_runtime" in lines[0]
    assert "codex_write_policy" not in lines[0] and "--prune-orphan-fences grok_runtime" in lines[0]
    run_doctor(str(tmp_path))
    out = capsys.readouterr().out
    assert "--prune-orphan-fences" in out and "FAIL --prune" not in out


def test_doctor_silent_when_nothing_orphaned(tmp_path):
    _project(tmp_path, _doc("grok_runtime"), ("grok",))
    assert doctor_lines(tmp_path) == []


# -- prune refusals ---------------------------------------------------------------------------------------------

def _assert_refused(tmp_path, ids, capsys):
    target = tmp_path / "AGENTS.md"
    before = target.read_bytes() if target.is_file() and not target.is_symlink() else None
    assert run_prune_orphan_fences(str(tmp_path), ids) == 1
    assert "refused" in capsys.readouterr().err
    assert not (tmp_path / BACKUP_DIR_NAME).exists()
    if before is not None:
        assert (tmp_path / "AGENTS.md").read_bytes() == before


def test_refuses_still_rendered(tmp_path, capsys):
    _project(tmp_path, _doc("grok_runtime"), ("grok",))
    _assert_refused(tmp_path, ["grok_runtime"], capsys)


def test_refuses_unknown_id(tmp_path, capsys):
    _project(tmp_path, _doc("grok_runtime"))
    _assert_refused(tmp_path, ["goose_bridge_entry"], capsys)
    _assert_refused(tmp_path, ["nope"], capsys)


def test_refuses_duplicate(tmp_path, capsys):
    _project(tmp_path, _doc("grok_runtime", "grok_runtime"))
    _assert_refused(tmp_path, ["grok_runtime"], capsys)


@pytest.mark.parametrize("half", ["<!-- AGENTTEAMS:BEGIN grok_runtime v=1 -->\nx\n",
                                  "x\n<!-- AGENTTEAMS:END grok_runtime -->\n"])
def test_refuses_unbalanced(tmp_path, capsys, half):
    _project(tmp_path, HEAD + "\n" + half + TAIL)
    _assert_refused(tmp_path, ["grok_runtime"], capsys)


def test_refuses_symlink(tmp_path, capsys):
    real = tmp_path / "real.md"
    real.write_text(_doc("grok_runtime"), encoding="utf-8")
    os.symlink(real, tmp_path / "AGENTS.md")
    _assert_refused(tmp_path, ["grok_runtime"], capsys)
    assert real.read_text(encoding="utf-8") == _doc("grok_runtime")


def test_refuses_non_regular(tmp_path, capsys):
    (tmp_path / "AGENTS.md").mkdir()
    _assert_refused(tmp_path, ["grok_runtime"], capsys)


def test_refuses_non_utf8(tmp_path, capsys):
    _project(tmp_path, _doc("grok_runtime").encode("utf-8") + b"\xff\xfe")
    _assert_refused(tmp_path, ["grok_runtime"], capsys)


def test_refuses_missing(tmp_path, capsys):
    assert run_prune_orphan_fences(str(tmp_path), ["grok_runtime"]) == 1
    assert "does not exist" in capsys.readouterr().err


def test_refuses_whole_request_when_one_id_is_bad(tmp_path, capsys):
    _project(tmp_path, _doc("grok_runtime", "codex_write_policy"), ("codex",))
    _assert_refused(tmp_path, ["grok_runtime", "codex_write_policy"], capsys)


# -- prune success ----------------------------------------------------------------------------------------------

def test_dry_run_prints_diff_writes_nothing(tmp_path, capsys):
    _project(tmp_path, _doc("grok_runtime"))
    before = (tmp_path / "AGENTS.md").read_bytes()
    assert run_prune_orphan_fences(str(tmp_path), ["grok_runtime"], dry_run=True) == 0
    out = capsys.readouterr().out
    assert "-<!-- AGENTTEAMS:BEGIN grok_runtime v=1 -->" in out and "dry run" in out
    assert (tmp_path / "AGENTS.md").read_bytes() == before
    assert not (tmp_path / BACKUP_DIR_NAME).exists()


def test_prune_backs_up_and_keeps_surrounding_bytes(tmp_path, capsys):
    original = _doc("grok_runtime", "antigravity_runtime")
    _project(tmp_path, original)
    assert run_prune_orphan_fences(str(tmp_path), ["grok_runtime", "antigravity_runtime"]) == 0
    assert "-notes" in capsys.readouterr().out
    assert (tmp_path / "AGENTS.md").read_text(encoding="utf-8") == HEAD + TAIL
    backups = [p for p in (tmp_path / BACKUP_DIR_NAME).rglob("AGENTS.md*") if p.is_file()]
    assert backups and backups[0].read_text(encoding="utf-8") == original


def test_only_named_fence_removed(tmp_path, capsys):
    _project(tmp_path, _doc("grok_runtime", "antigravity_runtime"))
    assert run_prune_orphan_fences(str(tmp_path), ["antigravity_runtime"]) == 0
    assert (tmp_path / "AGENTS.md").read_text(encoding="utf-8") == _doc("grok_runtime")


def test_prune_keeps_file_permissions(tmp_path, capsys):
    _project(tmp_path, _doc("grok_runtime"))
    (tmp_path / "AGENTS.md").chmod(0o640)
    assert run_prune_orphan_fences(str(tmp_path), ["grok_runtime"]) == 0
    assert ((tmp_path / "AGENTS.md").stat().st_mode & 0o777) == 0o640


def test_idempotent(tmp_path, capsys):
    _project(tmp_path, _doc("grok_runtime"))
    assert run_prune_orphan_fences(str(tmp_path), ["grok_runtime"]) == 0
    after = (tmp_path / "AGENTS.md").read_bytes()
    capsys.readouterr()
    assert run_prune_orphan_fences(str(tmp_path), ["grok_runtime"]) == 0
    assert "nothing to do" in capsys.readouterr().out
    assert (tmp_path / "AGENTS.md").read_bytes() == after
    assert doctor_lines(tmp_path) == []


# -- text removal edge cases ------------------------------------------------------------------------------------

def test_remove_adjacent_operator_text_unchanged():
    text = "A line\n" + _fence("grok_runtime") + "\nNext line\n"
    assert remove_co_owner_fence(text, "grok_runtime", set()) == "A line\nNext line\n"
    assert remove_co_owner_fence("X\n\n" + _fence("grok_runtime") + "\n", "grok_runtime", set()) == "X\n"
    assert remove_co_owner_fence(_fence("grok_runtime") + "\n\nB\n", "grok_runtime", set()) == "B\n"
    crlf = "A\r\n\r\n" + _fence("grok_runtime") + "\nB\r\n"
    assert remove_co_owner_fence(crlf, "grok_runtime", set()) == "A\r\n\r\nB\r\n"


def test_remove_refuses_inline_fence():
    with pytest.raises(ValueError):
        remove_co_owner_fence("text " + _fence("grok_runtime") + "\n", "grok_runtime", set())


def test_cli_main_dispatch(tmp_path, capsys):
    from agentteams.cli.app import main

    _project(tmp_path, _doc("grok_runtime"))
    before = (tmp_path / "AGENTS.md").read_bytes()
    assert main(["--prune-orphan-fences", "grok_runtime", "--dry-run", "--project", str(tmp_path)]) == 0
    assert "dry run" in capsys.readouterr().out
    assert (tmp_path / "AGENTS.md").read_bytes() == before
    assert main(["--prune-orphan-fences", "grok_runtime", "--project", str(tmp_path)]) == 0
    assert (tmp_path / "AGENTS.md").read_text(encoding="utf-8") == HEAD + TAIL


# -- security review follow-ups (F1, F2, F5) ---------------------------------------------------------------------

def test_pinned_remove_refuses_rendered_framework():
    with pytest.raises(ValueError, match="still rendered"):
        remove_co_owner_fence(_doc("grok_runtime"), "grok_runtime", {"grok"})


def test_evidence_rule_is_fail_closed():
    none = rendered_from_evidence(pin_frameworks=None, present_paths=frozenset(), manifest_frameworks=frozenset())
    assert none == frozenset()
    assert "codex" in rendered_from_evidence(pin_frameworks=None, present_paths=frozenset({".codex"}),
                                             manifest_frameworks=frozenset())
    assert "grok" in rendered_from_evidence(pin_frameworks=frozenset({"goose"}), present_paths=frozenset(),
                                            manifest_frameworks=frozenset({"grok"}))
    # a pin cannot hide a trace
    assert "antigravity" in rendered_from_evidence(pin_frameworks=frozenset({"goose"}),
                                                   present_paths=frozenset({".agents"}),
                                                   manifest_frameworks=frozenset())


@pytest.mark.parametrize("trace", [".codex", ".grok", ".agents"])
def test_top_level_dir_counts_as_rendered(tmp_path, capsys, trace):
    fid = {".codex": "codex_write_policy", ".grok": "grok_runtime", ".agents": "antigravity_runtime"}[trace]
    _project(tmp_path, _doc(fid))
    (tmp_path / trace).mkdir()
    assert doctor_lines(tmp_path) == []
    assert run_prune_orphan_fences(str(tmp_path), [fid]) == 1
    err = capsys.readouterr().err
    assert "still rendered" in err or "by hand" in err


def test_build_log_counts_as_rendered(tmp_path):
    _project(tmp_path, _doc("grok_runtime"))
    refs = tmp_path / ".claude" / "agents" / "references"
    refs.mkdir(parents=True)
    (refs / "build-log.json").write_text(json.dumps({"framework": "grok"}), encoding="utf-8")
    assert "grok" in rendered_frameworks(tmp_path)


def test_unreadable_or_non_regular_pin_falls_back_to_traces(tmp_path):
    _project(tmp_path, _doc("grok_runtime"))
    (tmp_path / ".agentteams" / "pin.json").mkdir(parents=True)
    assert "grok" not in rendered_frameworks(tmp_path)
    (tmp_path / ".grok").mkdir()
    assert "grok" in rendered_frameworks(tmp_path)


def test_codex_write_policy_never_removed(tmp_path, capsys):
    from agentteams.cli.app import main

    _project(tmp_path, _doc("codex_write_policy"))
    _assert_refused(tmp_path, ["codex_write_policy"], capsys)
    assert main(["--prune-orphan-fences", "codex_write_policy", "--yes", "--project", str(tmp_path)]) == 1
    assert "by hand" in capsys.readouterr().err
    with pytest.raises(ValueError, match="by hand"):
        remove_co_owner_fence(_doc("codex_write_policy"), "codex_write_policy", set())


def test_doctor_codex_hint_is_by_hand(tmp_path):
    _project(tmp_path, _doc("codex_write_policy", "grok_runtime"))
    lines = doctor_lines(tmp_path)
    codex = [ln for ln in lines if "codex_write_policy" in ln]
    assert len(codex) == 1 and "by hand" in codex[0] and "--prune-orphan-fences" not in codex[0]
    assert any("--prune-orphan-fences grok_runtime" in ln for ln in lines)


def test_refuses_other_marker_inside_span(tmp_path, capsys):
    nested = ("<!-- AGENTTEAMS:BEGIN grok_runtime v=1 -->\n<!-- AGENTTEAMS:BEGIN operator_notes v=1 -->\nmine\n"
              "<!-- AGENTTEAMS:END operator_notes -->\n<!-- AGENTTEAMS:END grok_runtime -->")
    _project(tmp_path, HEAD + "\n" + nested + "\n" + TAIL)
    _assert_refused(tmp_path, ["grok_runtime"], capsys)


def test_refuses_fence_inside_code_block(tmp_path, capsys):
    _project(tmp_path, HEAD + "\n```markdown\n" + _fence("grok_runtime") + "\n```\n" + TAIL)
    _assert_refused(tmp_path, ["grok_runtime"], capsys)
    with pytest.raises(ValueError, match="code block"):
        remove_co_owner_fence("~~~\n" + _fence("grok_runtime") + "\n~~~\n", "grok_runtime", set())


def test_tilde_line_does_not_close_backtick_block(tmp_path, capsys):
    inside = "```text\n~~~\n" + _fence("grok_runtime") + "\n```\n"
    _project(tmp_path, HEAD + "\n" + inside + TAIL)
    _assert_refused(tmp_path, ["grok_runtime"], capsys)
    # a shorter closing run does not close a longer opener either
    with pytest.raises(ValueError, match="code block"):
        remove_co_owner_fence("````\n```\n" + _fence("grok_runtime") + "\n````\n", "grok_runtime", set())
    # a properly closed block before the fence does not block removal
    closed = "~~~\ncode\n~~~\n\n" + _fence("grok_runtime") + "\n"
    assert remove_co_owner_fence(closed, "grok_runtime", set()) == "~~~\ncode\n~~~\n"
