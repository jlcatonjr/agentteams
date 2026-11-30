"""plan_paths: the plan folders every reader shares, the week-folder pattern, and copies that shadow each other."""

from __future__ import annotations

from pathlib import Path

import pytest

from agentteams import plan_paths as pp


@pytest.mark.parametrize(("name", "ok"), [("2026-W01", True), ("2026-W53", True), ("2026-W00", False),
                                          ("2026-W54", False), ("2026-W99", False), ("2026-W5", False),
                                          ("2026-W48\n", False), ("x2026-W48", False)])
def test_is_week(name: str, ok: bool) -> None:
    assert pp.is_week(name) is ok


def test_week_folder_under_either_plan_folder() -> None:
    assert pp.week_folder("plans/2026-W48/x.plan.md") == "2026-W48"
    assert pp.week_folder("tmp/by-week/2026-W53/x.plan.md") == "2026-W53"
    assert pp.week_folder("plans/2026-W54/x.plan.md") is None
    assert pp.week_folder("docs/2026-W48/x.plan.md") is None


def _write(root: Path, rel: str, text: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_plan_files_prefers_the_tracked_copy(tmp_path: Path) -> None:
    tracked = _write(tmp_path, "plans/2026-W48/a.steps.csv", "x")
    _write(tmp_path, "tmp/by-week/2026-W48/a.steps.csv", "x")
    other = _write(tmp_path, "tmp/by-week/2026-W48/b.steps.csv", "y")
    assert pp.plan_files(tmp_path, "*/*.steps.csv") == [tracked, other]


def test_differing_copies_are_named_and_identical_ones_are_not(tmp_path: Path) -> None:
    _write(tmp_path, "plans/2026-W48/same.plan.md", "same")
    _write(tmp_path, "tmp/by-week/2026-W48/same.plan.md", "same")  # negative control
    tracked = _write(tmp_path, "plans/2026-W48/edit.plan.md", "tracked")
    earlier = _write(tmp_path, "tmp/by-week/2026-W48/edit.plan.md", "edited later")
    _write(tmp_path, "tmp/by-week/2026-W48/alone.plan.md", "no tracked copy")
    _write(tmp_path, "tmp/by-week/2026-W48/edit.handoff.log", "not a plan")
    _write(tmp_path, "plans/2026-W48/edit.handoff.log", "other")
    assert pp.differing_copies(tmp_path) == [(tracked, earlier)]


def test_placeholders_default_and_opt_out() -> None:
    assert pp.placeholders({})["PLAN_DIR"] == "plans"
    assert pp.placeholders({"legacy_plan_folder": False})["PLAN_DIR"] == "plans"
    legacy = pp.placeholders({"legacy_plan_folder": True})
    assert legacy["PLAN_DIR"] == "tmp/by-week" and legacy["PLAN_COMMIT_CLAUSE"] == ""


def test_apply_plan_folder_removes_only_the_section_and_its_row() -> None:
    text = ("| a | FENCED |\n| session_work_rule | FENCED | x |\nbefore\n\n"
            "<!-- AGENTTEAMS:BEGIN session_work_rule v=1 -->\nbody\n<!-- AGENTTEAMS:END session_work_rule -->\n\nafter\n")
    assert pp.apply_plan_folder(text, "tmp/by-week") == "| a | FENCED |\nbefore\n\nafter\n"
    assert pp.apply_plan_folder(text, "plans") == text
    assert pp.apply_plan_folder(text, None) == text  # a render without the placeholder keeps the section


def test_misnamed_week_folders(tmp_path: Path) -> None:
    for rel in ("plans/2026-W53", "plans/2026-W00", "plans/drafts", "tmp/by-week/2026-w48", "tmp/by-week/2026-W54"):
        (tmp_path / rel).mkdir(parents=True)
    assert pp.misnamed_week_folders(tmp_path) == ["plans/2026-W00", "tmp/by-week/2026-W54", "tmp/by-week/2026-w48"]


def test_the_standalone_work_summary_hook_names_the_same_folders() -> None:
    """The Stop hook cannot import agentteams, so it spells both folders out; they must match this module's."""
    hook = (Path(__file__).resolve().parent.parent / "agentteams" / "templates" / "universal" / "hooks"
            / "work-summary-stop.py").read_text(encoding="utf-8")
    legacy = " / ".join(f'"{part}"' for part in pp.LEGACY_PLAN_DIR.split("/"))  # "tmp" / "by-week"
    assert f'for base in (root / "{pp.PLAN_DIR}", root / {legacy}):' in hook
