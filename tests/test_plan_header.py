"""plan_header: a small header for plans and reports, written and checked by the tool."""

from __future__ import annotations

import datetime
from pathlib import Path

import pytest

from agentteams import plan_header as ph

DAY = datetime.date(2026, 11, 28)


@pytest.fixture()
def plan(tmp_path: Path) -> Path:
    path = tmp_path / "tmp" / "by-week" / "2026-W48" / "census.plan.md"
    path.parent.mkdir(parents=True)
    path.write_text("# Census\n\nBody with --- a rule\n\n---\n\nmore\n", encoding="utf-8")
    return path


def test_new_writes_the_fields_in_order_and_keeps_the_body(plan: Path) -> None:
    before = plan.read_text(encoding="utf-8")
    fields = ph.new_header(plan, topic="  script   census slice 2 ", date=DAY)
    text = plan.read_text(encoding="utf-8")
    assert text == (
        "---\ntype: plan\ndate: 2026-11-28\nweek: 2026-W48\ntopic: script census slice 2\nstate: open\n"
        "outcome:\nsupersedes:\n---\n\n" + before
    )
    assert list(fields) == list(ph.FIELDS) and ph.check(plan) == []


def test_type_comes_from_the_file_name_and_week_from_the_date_outside_by_week(tmp_path: Path) -> None:
    report = tmp_path / "references" / "plans" / "x.report.md"
    fields = ph.new_header(report, topic="x", date=datetime.date(2026, 1, 1))  # creates the file and its folder
    assert (fields["type"], fields["week"]) == ("report", "2026-W01")
    assert report.read_text(encoding="utf-8").endswith("supersedes:\n---\n")
    with pytest.raises(ph.HeaderError, match="does not end in"):
        ph.new_header(tmp_path / "notes.md", topic="x")
    assert ph.new_header(tmp_path / "notes.md", topic="x", kind="plan")["type"] == "plan"


def test_the_folder_week_wins_over_the_date(plan: Path) -> None:
    assert ph.new_header(plan, topic="x", date=datetime.date(2026, 12, 25))["week"] == "2026-W48"


def test_a_second_header_is_refused(plan: Path) -> None:
    ph.new_header(plan, topic="x", date=DAY)
    with pytest.raises(ph.HeaderError, match="already has a header"):
        ph.new_header(plan, topic="y", date=DAY)


def test_closing_needs_an_outcome_and_touches_nothing_below_the_header(plan: Path) -> None:
    ph.new_header(plan, topic="x", date=DAY)
    body = plan.read_text(encoding="utf-8").split("---\n", 2)[2]
    with pytest.raises(ph.HeaderError, match="outcome is empty"):
        ph.set_fields(plan, state="closed")
    assert ph.parse(plan.read_text(encoding="utf-8"))["state"] == "open"  # the refusal wrote nothing
    fields = ph.set_fields(plan, state="closed", outcome='Merged as #653: "done".')
    text = plan.read_text(encoding="utf-8")
    assert fields["state"] == "closed" and text.split("---\n", 2)[2] == body
    assert 'outcome: "Merged as #653: \\"done\\"."' in text
    assert ph.parse(text)["outcome"] == 'Merged as #653: "done".'  # a quoted value reads back as written
    assert ph.check(plan) == []


@pytest.mark.parametrize("state", ["superseded", "abandoned"])
def test_every_end_state_needs_an_outcome(plan: Path, state: str) -> None:
    ph.new_header(plan, topic="x", date=DAY)
    with pytest.raises(ph.HeaderError, match="outcome is empty"):
        ph.set_fields(plan, state=state)
    ph.set_fields(plan, state=state, outcome="Replaced.")


def test_set_refuses_the_derived_fields_and_a_headerless_file(plan: Path) -> None:
    with pytest.raises(ph.HeaderError, match="has no header"):
        ph.set_fields(plan, state="open")
    ph.new_header(plan, topic="x", date=DAY)
    for key in ("type", "date", "week", "owner"):
        with pytest.raises(ph.HeaderError, match="not a field the author sets"):
            ph.set_fields(plan, **{key: "x"})
    with pytest.raises(ph.HeaderError, match="state 'done' is not one of"):
        ph.set_fields(plan, state="done")


def test_check_names_each_problem(plan: Path) -> None:
    assert ph.check(plan) == ["no header"]
    plan.write_text("---\ntype: report\ndate: 28/11/2026\nweek: 2026-W47\nstate: finished\nowner: me\n---\n", encoding="utf-8")
    found = ph.check(plan)
    for expected in ("unknown field 'owner'", "field 'topic' is missing", "field 'outcome' is missing",
                     "type is 'report' but the file name ends in .plan.md", "date '28/11/2026' is not YYYY-MM-DD",
                     "week is 2026-W47 but the file is under by-week/2026-W48", "state 'finished' is not one of"):
        assert any(expected in line for line in found), (expected, found)


@pytest.mark.parametrize(("text", "message"), [
    ("---\ntype: plan\n", "never closes"),
    ("---\nnot a field\n---\n", "is not 'key: value'"),
    ("---\ntype: plan\ntype: plan\n---\n", "appears twice"),
    ('---\ntopic: "unclosed\n---\n', "does not parse"),
])
def test_a_malformed_header_is_a_finding_not_a_crash(plan: Path, text: str, message: str) -> None:
    plan.write_text(text, encoding="utf-8")
    assert message in ph.check(plan)[0]
    with pytest.raises(ph.HeaderError, match=message):
        ph.set_fields(plan, state="open")


def test_long_values_and_control_characters_are_refused(plan: Path) -> None:
    with pytest.raises(ph.HeaderError, match="longer than 300"):
        ph.new_header(plan, topic="x" * 301, date=DAY)
    ph.new_header(plan, topic="a\nstate: closed", date=DAY)  # white space is folded: no second line can be injected
    assert ph.parse(plan.read_text(encoding="utf-8"))["topic"] == "a state: closed"
    with pytest.raises(ph.HeaderError, match="control character"):
        ph.set_fields(plan, outcome="a\x07b")


def test_a_link_is_not_written_through(plan: Path, tmp_path: Path) -> None:
    link = tmp_path / "linked.plan.md"
    link.symlink_to(plan)
    with pytest.raises((ph.HeaderError, OSError)):
        ph.new_header(link, topic="x", date=DAY)
    assert ph.check(plan) == ["no header"]  # the target is untouched


def test_cli(plan: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert ph.main(["--new", str(plan), "--topic", "census slice 2", "--date", "2026-11-28"]) == 0
    assert "plan, 2026-W48, state=open" in capsys.readouterr().out
    assert ph.main(["--check", str(plan)]) == 0
    assert ph.main(["--set", str(plan), "--state", "closed"]) == 2 and "outcome is empty" in capsys.readouterr().err
    assert ph.main(["--set", str(plan), "--state", "closed", "--outcome", "Done."]) == 0
    missing = str(plan.with_name("gone.plan.md"))
    assert ph.main(["--check", str(plan), missing]) == 1
    out = capsys.readouterr().out
    assert f"OK {plan}" in out and f"FAIL {missing}\n  the file does not exist" in out
    for argv in (["--new", str(plan.with_name("b.plan.md"))],                       # no topic
                 ["--new", str(plan.with_name("b.plan.md")), "--topic", "x", "--state", "closed"],
                 ["--new", str(plan.with_name("b.plan.md")), "--topic", "x", "--date", "tomorrow"],
                 ["--set", str(plan)], ["--set", str(plan), "--date", "2026-01-01"],
                 ["--set", missing, "--state", "open"], ["--check", str(plan), "--topic", "x"]):
        assert ph.main(argv) == 2, argv
    assert not plan.with_name("b.plan.md").exists()


def test_the_orchestrator_template_names_the_command() -> None:
    template = (Path(ph.__file__).parent / "templates" / "universal" / "orchestrator.template.md").read_text(encoding="utf-8")
    assert "python -m agentteams.plan_header --new" in template and "--state closed --outcome" in template
