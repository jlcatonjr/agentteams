"""collab-watch outputs: inbox, notification, tracking issue (SEC-2026-11-30-collab-watch-design 1, 2, 7, 9, 11)."""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pytest

from agentteams.collab_watch import outputs, sanitize
from agentteams.collab_watch import poll as cwp
from agentteams.collab_watch.budget import FetchError, NotSent
from agentteams.collab_watch.fetch import GhBackend
from agentteams.collab_watch.health import find_problems
from agentteams.collab_watch.state import State, check_state_dir
from tests._collab_watch_fakes import (
    T0,
    TEAM,
    UP,
    FakeBackend,
    config,
    ok,
    prime_state,
    watchlist,
    write_exe,
)

MARKER = "UNTRUSTED-MARKER-7f3a"
FILING = {"tracking_issue": {"enabled": True, "repo": TEAM, "max_per_day": 2}}


# ------------------------------------------------------------------------------------------------------ sanitizer
def test_clean_text_strips_controls_and_bidi_and_bounds_length() -> None:
    assert sanitize.clean_text("a\x00b\x1b[31mc\u202ed\te\nf", 100) == "ab[31mcd\te\nf"
    assert sanitize.clean_text("x" * 50, 10) == "x" * 10
    assert sanitize.clean_text(None) == ""


def test_untrusted_fields_are_stored_only_under_untrusted_keys() -> None:
    out = sanitize.untrusted_fields({"title": "t\x07", "body": "b" * 5000})
    assert out == {"title_untrusted": "t", "body_untrusted": "b" * sanitize.MAX_BODY}


# ------------------------------------------------------------------------------------------------------ inbox
@pytest.mark.parametrize("hostile", [
    "[click](https://evil.invalid/x)", "![img](https://evil.invalid/p.png)", "<img src=x onerror=alert(1)>",
    "https://evil.invalid/x", "www.evil.invalid", "a | b | c", "`code` **bold**", "[ref]: https://evil.invalid",
    "user@evil.invalid", "<https://evil.invalid>",
])
def test_inbox_md_escapes_pipes_and_never_renders_links_or_images_from_untrusted_text(hostile: str) -> None:
    """Condition 9."""
    entry = {"id": "x:1", "ts": "t", "repo": UP, "kind": "comment", "action": "needs_human", "urgency": "normal",
             "url": f"https://github.com/{UP}/issues/1", "title_untrusted": hostile, "on_clear": hostile,
             "summary_untrusted": hostile}   # the reviewer's model text (phase 2) is escaped the same way
    md = outputs.render_inbox([entry], "now")
    row = md.splitlines()[-1]
    cells = row.split(" | ")
    assert len(row.replace("\\|", "").split("|")) == 12  # ten cells: no cell break smuggled in
    for cell in cells[7:]:
        assert "](" not in cell.replace("\\]\\(", "") and "<img" not in cell and "<http" not in cell
        assert "://" not in cell and "www." not in cell.lower() and "@" not in cell
    assert f"`https://github.com/{UP}/issues/1`" in row  # the deterministic link, as a code span


def test_md_cell_escapes_pipes_in_deterministic_values() -> None:
    assert sanitize.md_cell("a|b") == "a\\|b"


# ------------------------------------------------------------------------------------------------------ notification
def test_notification_on_macos_is_osascript_by_absolute_path_with_argv() -> None:
    """Condition 11: the text travels as argv to a run handler, never spliced into the script."""
    argv = outputs.notify_argv("collab-watch", '1 new"; do shell script "x', config(), platform="darwin")
    assert argv[0] == "/usr/bin/osascript"
    assert argv[-2:] == ["collab-watch", '1 new"; do shell script "x']
    assert all('do shell' not in a for a in argv[:-1])


def test_notification_on_linux_is_the_configured_absolute_notify_send() -> None:
    cfg = config(notify={"notify_send": "/usr/bin/notify-send"})
    assert outputs.notify_argv("t", "m", cfg, platform="linux") == ["/usr/bin/notify-send", "--app-name=collab-watch",
                                                                     "--", "t", "m"]
    assert outputs.notify_argv("t", "m", config(), platform="linux") is None
    assert outputs.notify_argv("t", "m", config(notify={"desktop": False}), platform="darwin") is None


def test_the_notification_carries_counts_only(tmp_path: Path) -> None:
    cfg = config()
    wl = watchlist(cfg, {"id": "b", "repo": TEAM, "kind": "issue_closed", "target": 1, "on_clear": MARKER})
    notes: list = []
    cwp.run_poll(cfg, wl, prime_state(check_state_dir(tmp_path / "s")), now=T0,
                 notifier=lambda t, m: notes.append((t, m)),
                 backends={"gh": FakeBackend(table={"issues/1": ok({"state": "closed"})}),
                           "anonymous": FakeBackend("anonymous")})
    assert notes == [("collab-watch", "1 new: 1 unblocked, 0 activity")]


def test_desktop_notify_failure_is_reported_not_raised() -> None:
    def boom(*a, **k):
        raise OSError("no display")

    assert outputs.desktop_notify("t", "m", config(), runner=boom, platform="darwin") == "notify: OSError"


# ------------------------------------------------------------------------------------------------------ tracking issue
def _hostile_entry() -> dict:
    return {"id": f"{UP}:issue_opened:7", "repo": UP, "kind": "issue_opened", "source": "activity", "number": 7,
            "actor": "octo-coauthor", "url": "https://evil.invalid/x", "title_untrusted": MARKER + " title",
            "body_untrusted": MARKER + " body", "on_clear": MARKER + " on_clear", "detail": MARKER + " detail",
            "plan": MARKER + " plan"}


def test_issue_body_has_no_untrusted_or_on_clear_text() -> None:
    """Condition 1: ids, counts, a validated slug and number, links built from them; nothing else."""
    body = outputs.issue_body(_hostile_entry(), {"events": 3, "Bad Name": 9})
    title = outputs.issue_title(_hostile_entry())
    assert MARKER not in body and MARKER not in title and "evil.invalid" not in body
    assert f"`{UP}#7`" in body and "- **events:** 3" in body and "Bad Name" not in body
    assert title == f"collab-watch: issue_opened in {UP}"


@pytest.mark.parametrize("bad", [{"id": "x y"}, {"kind": "Issue Opened"}, {"repo": "not a slug"}])
def test_issue_body_refuses_an_entry_with_unvalidated_fields(bad: dict) -> None:
    with pytest.raises(outputs.IssueRefused):
        outputs.issue_body({**_hostile_entry(), **bad}, {})


def test_check_issue_target_refuses_when_off_by_default() -> None:
    with pytest.raises(outputs.IssueRefused, match="off"):
        outputs.check_issue_target(config())


def test_check_issue_target_refuses_a_target_other_than_the_team_repo() -> None:
    """Condition 1: even a config altered after validation can't redirect the issue."""
    cfg = config(**FILING)
    assert outputs.check_issue_target(cfg) == TEAM
    cfg["tracking_issue"]["repo"] = UP
    with pytest.raises(outputs.IssueRefused, match="team_repo"):
        outputs.check_issue_target(cfg)


def _fake_gh(tmp_path: Path, number: int = 41) -> tuple[GhBackend, Path]:
    record = tmp_path / "gh.json"
    gh = tmp_path / "gh"
    write_exe(gh, "import json, sys\n"
                  f"open({str(record)!r}, 'w').write(json.dumps(sys.argv))\n"
                  f"print(json.dumps({{'number': {number}}}))")
    return GhBackend(str(gh)), record


def test_file_tracking_issue_posts_only_to_the_team_repo_issues_endpoint(tmp_path: Path) -> None:
    gh, record = _fake_gh(tmp_path)
    number = outputs.file_tracking_issue(_hostile_entry(), config(**FILING), {"events": 1}, 0, gh=gh,
                                         session=lambda: None)
    argv = json.loads(record.read_text())
    assert number == 41
    assert argv[1:5] == ["api", "--method", "POST", f"repos/{TEAM}/issues"]
    assert MARKER not in " ".join(argv)


def test_file_tracking_issue_refuses_inside_an_agent_session(tmp_path: Path) -> None:
    """Condition 2, at the filing call itself (the CLI refuses earlier)."""
    gh, record = _fake_gh(tmp_path)
    with pytest.raises(outputs.IssueRefused, match="agent session"):
        outputs.file_tracking_issue(_hostile_entry(), config(**FILING), {}, 0, gh=gh, session=lambda: "goose")
    assert not record.exists()


def test_file_tracking_issue_refuses_past_the_daily_cap(tmp_path: Path) -> None:
    gh, record = _fake_gh(tmp_path)
    with pytest.raises(outputs.IssueRefused, match="cap"):
        outputs.file_tracking_issue(_hostile_entry(), config(**FILING), {}, 2, gh=gh, session=lambda: None)
    assert not record.exists()


def test_file_tracking_issue_refuses_off_by_default(tmp_path: Path) -> None:
    gh, record = _fake_gh(tmp_path)
    with pytest.raises(outputs.IssueRefused, match="off"):
        outputs.file_tracking_issue(_hostile_entry(), config(), {}, 0, gh=gh, session=lambda: None)
    assert not record.exists()


def test_file_tracking_issue_only_through_the_gh_backend() -> None:
    with pytest.raises(outputs.IssueRefused, match="gh backend"):
        outputs.file_tracking_issue(_hostile_entry(), config(**FILING), {}, 0, gh=FakeBackend(),  # type: ignore[arg-type]
                                    session=lambda: None)


# ------------------------------------------------------------------------------------------------------ filing in a poll
def _poll(tmp_path: Path, cfg: dict, filer, now=T0, targets=(1,), prime=True):
    wl = watchlist(cfg, *({"id": f"b{n}", "repo": TEAM, "kind": "issue_closed", "target": n} for n in targets))
    table = {f"issues/{n}": ok({"state": "closed"}) for n in targets}
    sd = check_state_dir(tmp_path / "s")
    if prime:
        prime_state(sd)
    return cwp.run_poll(cfg, wl, sd, now=now, issue_filer=filer,
                        backends={"gh": FakeBackend(table=table), "anonymous": FakeBackend("anonymous")})


def test_a_poll_files_no_issue_by_default(tmp_path: Path) -> None:
    calls: list = []
    s = _poll(tmp_path, config(), lambda *a: calls.append(a) or 1)
    assert calls == [] and s["issues_filed"] == []


def test_a_poll_files_each_issue_once_within_the_daily_cap(tmp_path: Path) -> None:
    calls: list = []

    def filer(entry, cfg, counts, today):
        calls.append(entry["id"])
        return 100 + len(calls)

    s = _poll(tmp_path, config(**FILING), filer, targets=(1, 2, 3))
    assert s["issues_filed"] == [101, 102] and any("cap" in e for e in s["errors"])
    data = State(tmp_path / "s").load().data
    assert data["issue_pending"] == ["blocker:b3"] and data["issue_days"] == {"2026-11-30": 2}
    s = _poll(tmp_path, config(**FILING), filer, now=T0 + dt.timedelta(days=1), targets=(1, 2, 3))
    assert s["issues_filed"] == [103] and calls == ["blocker:b1", "blocker:b2", "blocker:b3"]


def test_a_filing_that_failed_before_sending_is_rolled_back_and_retried(tmp_path: Path) -> None:
    attempts: list = []

    def flaky(entry, cfg, counts, today):
        attempts.append(entry["id"])
        if len(attempts) == 1:
            raise NotSent("gh failed its pin check")
        return 7

    s = _poll(tmp_path, config(**FILING), flaky)
    data = State(tmp_path / "s").load().data
    assert s["issues_filed"] == [] and data["issue_days"] == {"2026-11-30": 0} and data["issue_begun"] == {}
    s = _poll(tmp_path, config(**FILING), flaky, now=T0 + dt.timedelta(minutes=10))
    assert s["issues_filed"] == [7]
    s = _poll(tmp_path, config(**FILING), flaky, now=T0 + dt.timedelta(minutes=20))
    assert s["issues_filed"] == [] and attempts == ["blocker:b1", "blocker:b1"]


def test_a_filing_with_an_unknown_outcome_needs_an_operator_check(tmp_path: Path) -> None:
    """M4: gh failed after it started, so the issue may exist: never filed again, still counted."""
    attempts: list = []

    def ambiguous(entry, cfg, counts, today):
        attempts.append(entry["id"])
        raise FetchError("gh issue POST failed (exit 1)")

    s = _poll(tmp_path, config(**FILING), ambiguous)
    data = State(tmp_path / "s").load().data
    assert any("operator check" in e for e in s["errors"])
    assert data["issue_check"] == ["blocker:b1"] and data["issue_pending"] == [] and data["issue_days"] == {
        "2026-11-30": 1}
    _poll(tmp_path, config(**FILING), ambiguous, now=T0 + dt.timedelta(minutes=10))
    assert attempts == ["blocker:b1"]
    problems = find_problems(config(**FILING), State(tmp_path / "s").load().data, T0)
    assert any("operator check" in p for p in problems)


def test_a_crash_after_the_post_cannot_exceed_the_cap_or_refile(tmp_path: Path) -> None:
    """M4: the count and the begun record are saved before the POST; a crash leaves them on disk."""
    calls: list = []

    class Crash(BaseException):
        """Stands in for the process dying right after the POST."""

    def dies(entry, cfg, counts, today):
        calls.append(entry["id"])
        on_disk = json.loads((tmp_path / "s" / "state.json").read_text())
        assert on_disk["issue_begun"] == {entry["id"]: "2026-11-30T12:00:00Z"}
        assert on_disk["issue_days"] == {"2026-11-30": 1}
        raise Crash()

    with pytest.raises(Crash):
        _poll(tmp_path, config(**FILING), dies, targets=(1, 2))
    filed: list = []
    s = _poll(tmp_path, config(**FILING), lambda e, c, n, t: filed.append((e["id"], t)) or 9,
              now=T0 + dt.timedelta(minutes=10), targets=(1, 2))
    data = State(tmp_path / "s").load().data
    assert data["issue_check"] == ["blocker:b1"] and calls == ["blocker:b1"]
    assert filed == [("blocker:b2", 1)] and s["issues_filed"] == [9] and data["issue_days"] == {"2026-11-30": 2}


def test_the_default_filer_refuses_inside_an_agent_session(tmp_path: Path, monkeypatch) -> None:
    """Condition 2: even when run_poll is called directly, the default filer refuses in an agent session."""
    monkeypatch.setenv("CLAUDECODE", "1")
    s = _poll(tmp_path, config(**FILING), None)
    assert s["issues_filed"] == [] and any("agent session" in e for e in s["errors"])
    assert State(tmp_path / "s").load().data["issue_pending"] == ["blocker:b1"]


def test_issue_body_links_no_repository() -> None:
    """M5: no URL at all, and repository references only as code spans (no cross-reference event)."""
    for repo in (UP, TEAM):
        entry = {**_hostile_entry(), "repo": repo, "id": f"{repo}:issue_opened:7"}
        body = outputs.issue_body(entry, {"events": 1})
        assert "http" not in body and "github.com" not in body
        for line in body.splitlines():
            assert repo not in line.replace(f"`{repo}`", "").replace(f"`{repo}#7`", "").replace(
                f"`{repo}:issue_opened:7`", "")


def test_read_inbox_counts_malformed_lines_and_the_poll_reports_them(tmp_path: Path) -> None:
    """code-hygiene 2: malformed lines are counted and reported, never dropped silently."""
    sd = check_state_dir(tmp_path / "s")
    (sd / outputs.INBOX_JSONL).write_text('{"id": "a"}\nnot json\n[1]\n{"no": "id"}\n')
    entries, malformed = outputs.read_inbox(sd)
    assert [e["id"] for e in entries] == ["a"] and malformed == 3
    s = _poll(tmp_path, config(), None)
    assert any("3 malformed" in e for e in s["errors"])
    assert "3 malformed line(s)" in (sd / outputs.INBOX_MD).read_text()


def test_read_inbox_refuses_a_symlink(tmp_path: Path) -> None:
    sd = check_state_dir(tmp_path / "s")
    real = tmp_path / "elsewhere.jsonl"
    real.write_text('{"id": "a"}\n')
    (sd / outputs.INBOX_JSONL).symlink_to(real)
    with pytest.raises(OSError):
        outputs.read_inbox(sd)
