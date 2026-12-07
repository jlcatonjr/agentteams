"""plan_header: a small header for plans and reports, written and checked by the tool."""

from __future__ import annotations

from tests import _orchestrator_text as _ot

import datetime
from pathlib import Path

import pytest

from agentteams import plan_header as ph

DAY = datetime.date(2026, 11, 28)


@pytest.fixture()
def plan(tmp_path: Path) -> Path:
    path = tmp_path / "tmp" / "by-week" / "2026-W48" / "census.plan.md"
    path.parent.mkdir(parents=True)
    path.write_text("# Census\n\n## Design\n\nBody with --- a rule\n\n---\n\n## Steps\n\nmore\n\n## Acceptance\n\nok\n",
                    encoding="utf-8")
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
    assert report.read_text(encoding="utf-8").endswith(
        "supersedes:\n---\n\n## Summary\n\n\n## Findings\n\n\n## Recommendation\n")  # a new file gets the sections
    assert ph.check(report) == []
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
                     "week is 2026-W47 but the file is in the week folder 2026-W48", "state 'finished' is not one of"):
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
    for bad in ("a\x07b", "a\u202eb", "a\u200bb"):
        with pytest.raises(ph.HeaderError, match="control, format or line-separator"):
            ph.set_fields(plan, outcome=bad)
    ph.set_fields(plan, topic="a\u2028b\u0085c")  # line separators are white space: folded, not kept
    assert ph.parse(plan.read_text(encoding="utf-8"))["topic"] == "a b c"


def test_new_refuses_a_non_markdown_file_and_a_type_against_the_name(tmp_path: Path) -> None:
    with pytest.raises(ph.HeaderError, match="is not a .md file"):
        ph.new_header(tmp_path / "config.json", topic="x", kind="plan")
    with pytest.raises(ph.HeaderError, match="file name ends in .plan.md"):
        ph.new_header(tmp_path / "x.plan.md", topic="x", kind="report")
    assert not list(tmp_path.iterdir())


def test_a_leading_byte_order_mark_is_dropped_not_moved(tmp_path: Path) -> None:
    path = tmp_path / "x.plan.md"
    body = b"# T\n## Design\n## Steps\n## Acceptance\n"
    path.write_bytes(b"\xef\xbb\xbf" + body)
    ph.new_header(path, topic="x", date=DAY)
    data = path.read_bytes()
    assert data.startswith(b"---\n") and b"\xef\xbb\xbf" not in data and data.endswith(b"---\n\n" + body)
    path.write_bytes(b"\xef\xbb\xbf" + data)  # a header behind a mark still reads, and --set drops the mark
    assert ph.check(path) == []
    ph.set_fields(path, state="abandoned", outcome="Dropped.")
    assert path.read_bytes().startswith(b"---\n")


def test_new_keeps_a_body_that_is_only_blank_lines(tmp_path: Path) -> None:
    path = tmp_path / "x.plan.md"
    path.write_text("\n\n# T\n", encoding="utf-8")
    ph.new_header(path, topic="x", date=DAY)
    assert path.read_text(encoding="utf-8").endswith("supersedes:\n---\n\n\n# T\n")  # a body is kept, not given sections


def test_a_link_is_not_written_through(plan: Path, tmp_path: Path) -> None:
    link = tmp_path / "linked.plan.md"
    link.symlink_to(plan)
    with pytest.raises(ph.HeaderError, match="cannot be read as a regular"):
        ph.new_header(link, topic="x", date=DAY)
    with pytest.raises(ph.HeaderError, match="cannot be read as a regular"):
        ph.set_fields(link, state="open")
    assert ph.check(plan) == ["no header"]  # the target is untouched


def test_unreadable_input_is_a_refusal(tmp_path: Path) -> None:
    binary = tmp_path / "b.plan.md"
    binary.write_bytes(b"\xff\xfe\x00")
    big = tmp_path / "big.plan.md"
    big.write_bytes(b"x" * (ph.MAX_BYTES + 1))
    folder = tmp_path / "d.plan.md"
    folder.mkdir()
    for path in (binary, big, folder):
        with pytest.raises(ph.HeaderError, match="cannot be read as a regular"):
            ph.new_header(path, topic="x", date=DAY)
        assert "cannot be read as a regular" in ph.check(path)[0]


def test_values_that_are_not_text_are_a_type_error(plan: Path) -> None:
    with pytest.raises(TypeError, match="topic must be text"):
        ph.new_header(plan, topic=3, date=DAY)  # type: ignore[arg-type]
    with pytest.raises(TypeError, match="date must be"):
        ph.new_header(plan, topic="x", date="2026-11-28")  # type: ignore[arg-type]
    ph.new_header(plan, topic="x", date=DAY, supersedes="tmp/by-week/2026-W47/old.plan.md")
    assert ph.parse(plan.read_text(encoding="utf-8"))["supersedes"] == "tmp/by-week/2026-W47/old.plan.md"
    with pytest.raises(TypeError, match="outcome must be text"):
        ph.set_fields(plan, outcome=None)  # type: ignore[arg-type]


def test_check_is_strict_about_date_week_type_and_topic(plan: Path) -> None:
    def header(**over: str) -> list[str]:
        fields = {"type": "plan", "date": "2026-11-28", "week": "2026-W48", "topic": "x", "state": "open",
                  "outcome": "", "supersedes": "", **over}
        plan.write_text("---\r\n" + "".join(f"{k}: {v}\r\n" for k, v in fields.items()) + "---\r\n## Design\r\n## Steps\r\n## Acceptance\r\n", encoding="utf-8")
        return ph.check(plan)

    assert header() == []  # a CRLF header reads
    assert header(date="20261128") == ["date '20261128' is not YYYY-MM-DD"]
    assert header(date="2026-W48-6") == ["date '2026-W48-6' is not YYYY-MM-DD"]
    assert header(date="2026-02-30") == ["date '2026-02-30' is not YYYY-MM-DD"]
    assert header(week="2026-W54") == ["week '2026-W54' is not YYYY-Www"]
    assert header(type="note") == ["type 'note' is not one of plan, report"]
    assert header(topic="") == ["topic is empty"]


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
    # The orchestrator's procedures live in its workflows reference; read the template with them spliced in.
    template = _ot.template()
    assert "python -m agentteams.plan_header --new <that file> --topic '<subject words>'" in template
    assert "--outcome '<one sentence>'" in template
    line = next(ln for ln in template.splitlines() if "agentteams.plan_header" in ln)
    assert '"' not in line.split("plan_header", 1)[1]  # double quotes would let the shell expand $ and backticks
    assert "--state <closed|superseded|abandoned>" in line
    assert sum("agentteams.plan_header --set" in ln for ln in template.splitlines()) == 2  # the close-out step names it too


def test_check_names_each_missing_section(tmp_path: Path) -> None:
    path = tmp_path / "x.plan.md"
    path.write_text("# T\n\n## design:\n\n```\n## Steps\n```\n\n### Acceptance\n", encoding="utf-8")
    ph.new_header(path, topic="x", date=DAY)
    # case and a trailing colon are fine; a heading in a code fence or at level 3 does not count
    assert ph.check(path) == ["missing section '## Steps'", "missing section '## Acceptance'"]


def test_report_sections_accept_their_alternative_names(tmp_path: Path) -> None:
    path = tmp_path / "x.report.md"
    path.write_text("## Bottom line\n\n## Findings\n\n## Recommendations\n\n## Appendix\n", encoding="utf-8")
    ph.new_header(path, topic="x", date=DAY)
    assert ph.check(path) == []
    assert ph.missing_sections("report", "## Summary\n") == ["Findings", "Recommendation"]
    assert all(len(names) <= 3 for names in ph.SECTIONS.values())  # R6: at most three per type


def test_the_instruction_templates_state_the_sections() -> None:
    root = Path(ph.__file__).parent / "templates"
    for rel in ("copilot-instructions.template.md", "universal/orchestrator.template.md"):
        text = _ot.template() if rel.startswith("universal/orchestrator") else (root / rel).read_text(encoding="utf-8")
        assert "`## Design`, `## Steps` and `## Acceptance`" in text, rel


@pytest.mark.parametrize(("body", "missing"), [
    ("````\n```\n## Design\n```\n````\n## Steps\n## Acceptance\n", ["Design"]),     # a 3-tick block inside a 4-tick fence
    ("```\n```python\n## Design\n```\n## Steps\n## Acceptance\n", ["Design"]),  # an info string does not close
    ("~~~\n```\n## Design\n~~~\n## Steps\n## Acceptance\n", ["Design"]),          # backticks inside tildes do not close it
    ("    ```\n## Design\n## Steps\n## Acceptance\n", []),                           # 4-space indent is not a fence
    ("```x``` text\n## Design\n## Steps\n## Acceptance\n", []),                      # not an opener
    ("```\n## Design\n", ["Design", "Steps", "Acceptance"]),                          # an unclosed fence hides the rest
    ("  ## Design ##\n## Steps.\n##\tAcceptance\n", []),                             # indent, closing hashes, full stop, tab
    ("##Design\n## Steps\n## Acceptance\n", ["Design"]),                             # no space: not a heading
])
def test_missing_sections_follows_commonmark_fences_and_headings(body: str, missing: list[str]) -> None:
    assert ph.missing_sections("plan", body) == missing


def test_missing_sections_refuses_an_unknown_type_or_non_text() -> None:
    with pytest.raises(ph.HeaderError, match="type 'note'"):
        ph.missing_sections("note", "")
    with pytest.raises(TypeError, match="body must be text"):
        ph.missing_sections("plan", None)  # type: ignore[arg-type]


def test_a_whitespace_only_file_gets_the_skeleton_and_a_headerless_file_only_fails_for_its_header(tmp_path: Path) -> None:
    path = tmp_path / "x.plan.md"
    path.write_text("  \n\n", encoding="utf-8")
    ph.new_header(path, topic="x", date=DAY)
    assert path.read_text(encoding="utf-8").endswith("---\n\n## Design\n\n\n## Steps\n\n\n## Acceptance\n")
    other = tmp_path / "y.plan.md"
    other.write_text("# No sections\n", encoding="utf-8")
    assert ph.check(other) == ["no header"]


def test_the_tracked_plan_folder_gives_the_week_too(tmp_path: Path) -> None:
    plan = tmp_path / "plans" / "2026-W48" / "census.plan.md"
    plan.parent.mkdir(parents=True)
    assert ph.new_header(plan, topic="x", date=datetime.date(2026, 12, 25))["week"] == "2026-W48"
    plan.write_text(plan.read_text(encoding="utf-8").replace("week: 2026-W48", "week: 2026-W47"), encoding="utf-8")
    assert "week is 2026-W47 but the file is in the week folder 2026-W48" in ph.check(plan)
    other = tmp_path / "plans" / "notes" / "census.plan.md"  # negative control: not a week folder
    other.parent.mkdir(parents=True)
    assert ph.new_header(other, topic="x", date=datetime.date(2026, 12, 25))["week"] == "2026-W52"
