"""One collab-watch run end to end, offline (SEC-2026-11-30-collab-watch-design conditions 2, 6, 8, 10).

Blockers, activity, all-or-nothing per source, pagination truncation, the outbox ordering, the minimum interval,
health episodes and the CLI.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pytest

from agentteams.collab_watch import cli, outputs
from agentteams.collab_watch import config as cwc
from agentteams.collab_watch import poll as cwp
from agentteams.collab_watch.budget import FetchError, Response
from agentteams.collab_watch.health import find_problems, health_transition
from agentteams.collab_watch.state import STATE_FILE, Lock, State, check_state_dir
from tests._collab_watch_fakes import (
    COAUTHOR,
    OPERATOR,
    T0,
    TEAM,
    UP,
    FakeBackend,
    config,
    ok,
    prime_state,
    raw_config,
    sha,
    watchlist,
    write_exe,
)

LATER = T0 + dt.timedelta(minutes=10)
MARKER = "UNTRUSTED-MARKER-7f3a"


def _sd(tmp_path: Path) -> Path:
    return check_state_dir(tmp_path / "state")


def _primed(tmp_path: Path) -> Path:
    """A state directory with a state file from an earlier run (not a reset, so a clearing blocker fires)."""
    return prime_state(_sd(tmp_path))


def _run(cfg, wl, sd, gh, now=T0, notes=None, **kw):
    notes = notes if notes is not None else []
    return cwp.run_poll(cfg, wl, sd, backends={"gh": gh, "anonymous": FakeBackend("anonymous")}, now=now,
                        notifier=lambda t, m: notes.append((t, m)), **kw)


def _quiet_cfg(**over):
    """Only the upstream repository, with activity on."""
    return config(repos=[{"slug": UP, "backend": "gh", "activity": True, "branches": ["main"]}], **over)


# ------------------------------------------------------------------------------------------------------ blockers
def test_a_blocker_fires_once_on_change(tmp_path: Path) -> None:
    cfg = config()
    wl = watchlist(cfg, {"id": "b1", "repo": TEAM, "kind": "pr_merged", "target": 19, "on_clear": "rebase"})
    sd = _sd(tmp_path)
    gh = FakeBackend(table={"pulls/19": ok({"merged": False, "state": "open"})})
    notes: list = []
    assert _run(cfg, wl, sd, gh, notes=notes)["blockers_cleared"] == 0 and notes == []
    gh.table["pulls/19"] = ok({"merged": True, "state": "closed", "html_url": "https://evil.invalid/x"})
    s = _run(cfg, wl, sd, gh, now=LATER, notes=notes)
    assert s["blockers_cleared"] == 1 and s["delivered"] == ["blocker:b1"]
    entry = outputs.read_inbox(sd)[0][0]
    assert entry["url"] == f"https://github.com/{TEAM}/pull/19"  # built from validated parts, not html_url
    assert notes == [("collab-watch", "1 new: 1 unblocked, 0 activity")]
    calls = len(gh.calls)
    s = _run(cfg, wl, sd, gh, now=LATER + dt.timedelta(minutes=10), notes=notes)
    assert s["delivered"] == [] and len(gh.calls) == calls  # never asked again


@pytest.mark.parametrize("kind,target,table,cleared", [
    ("issue_closed", 4, {"issues/4": ok({"state": "closed"})}, True),
    ("pr_closed", 5, {"pulls/5": ok({"state": "open"})}, False),
    ("tag_exists", "v1.0.0", {"git/ref/tags/v1.0.0": ok({"ref": "refs/tags/v1.0.0"})}, True),
    ("tag_exists", "v2.0.0", {}, False),
    ("checks_green", "main", {"commits/main/check-runs*": ok({"check_runs": []})}, False),
    ("checks_green", "main", {"commits/main/check-runs*": ok({"total_count": 2, "check_runs": [
        {"status": "completed", "conclusion": "success"}, {"status": "completed", "conclusion": "skipped"}]})}, True),
    # IM-3a #678 finding 1: runs beyond the one page read, or no count at all, are never green.
    ("checks_green", "main", {"commits/main/check-runs*": ok({"total_count": 101, "check_runs": [
        {"status": "completed", "conclusion": "success"}] * 100})}, False),
    ("checks_green", "main", {"commits/main/check-runs*": ok({"check_runs": [
        {"status": "completed", "conclusion": "success"}]})}, False),
    ("checks_green", "main", {"commits/main/check-runs*": ok({"total_count": True, "check_runs": [
        {"status": "completed", "conclusion": "success"}]})}, False),
    ("checks_green", "main", {"commits/main/check-runs*": ok({"check_runs": [
        {"status": "completed", "conclusion": "success"}, {"status": "in_progress", "conclusion": None}]})}, False),
])
def test_blocker_kinds_are_deterministic(tmp_path: Path, kind, target, table, cleared) -> None:
    cfg = config()
    wl = watchlist(cfg, {"id": "b", "repo": TEAM, "kind": kind, "target": target})
    s = _run(cfg, wl, _primed(tmp_path), FakeBackend(table=table))
    assert s["blockers_cleared"] == int(cleared) and not s["errors"]


def test_a_non_200_blocker_read_fails_the_source(tmp_path: Path) -> None:
    cfg = config()
    wl = watchlist(cfg, {"id": "b", "repo": TEAM, "kind": "issue_closed", "target": 4})
    sd = _sd(tmp_path)
    s = _run(cfg, wl, sd, FakeBackend(table={"issues/4": Response(500)}))
    assert s["errors"] and "HTTP 500" in s["errors"][0]
    assert State(sd).load().data["sources"][TEAM]["error_since"] == "2026-11-30T12:00:00Z"


# ------------------------------------------------------------------------------------------------------ activity
def _commit(c: str, login: str, msg: str = "feat: x") -> dict:
    return {"sha": sha(c), "author": {"login": login}, "commit": {"message": msg}}


def _upstream(head: str, cmp_status: str = "ahead", commits=(), issues=(), comments=(), total=None) -> dict:
    return {"branches/main": ok({"commit": {"sha": head}}),
            "compare/*": ok({"status": cmp_status, "commits": list(commits),
                             "total_commits": total if total is not None else len(commits)}),
            "issues?state=all*": ok(list(issues)), "issues/comments*": ok(list(comments)), "pulls/comments*": ok([])}


def test_the_first_run_records_the_present_and_replays_nothing(tmp_path: Path) -> None:
    cfg, sd = _quiet_cfg(), _sd(tmp_path)
    gh = FakeBackend(table=_upstream(sha("a"), issues=[{"number": 1, "user": {"login": COAUTHOR},
                                                        "created_at": "2020-01-01T00:00:00Z"}]))
    s = _run(cfg, [], sd, gh)
    assert s["delivered"] == []
    data = State(sd).load().data
    assert data["cursors"][UP] == "2026-11-30T12:00:00Z" and data["heads"][f"{UP}@main"] == sha("a")
    assert not any(p.startswith("issues?") for _, p in gh.calls)  # no cursor: nothing listed


def test_coauthor_commits_are_recorded_and_operator_and_bots_ignored(tmp_path: Path) -> None:
    cfg, sd = _quiet_cfg(), _sd(tmp_path)
    _run(cfg, [], sd, FakeBackend(table=_upstream(sha("a"))))
    commits = [_commit("b", COAUTHOR, f"fix: thing\n\n{MARKER}"), _commit("c", OPERATOR),
               _commit("d", "dependabot[bot]"), {"sha": sha("e"), "author": {"login": COAUTHOR + "x"}},
               {"sha": sha("f"), "author": {"login": COAUTHOR, "type": "Bot"}}]
    s = _run(cfg, [], sd, FakeBackend(table=_upstream(sha("f"), commits=commits)), now=LATER)
    assert s["delivered"] == [f"{UP}:commit:{sha('b')}"]
    entry = outputs.read_inbox(sd)[0][0]
    assert entry["actor"] == COAUTHOR and entry["title_untrusted"] == "fix: thing"
    assert MARKER in entry["body_untrusted"]
    assert not any(k in entry for k in ("title", "body"))  # untrusted text only under *_untrusted keys


def test_a_force_push_is_its_own_event(tmp_path: Path) -> None:
    cfg, sd = _quiet_cfg(), _sd(tmp_path)
    _run(cfg, [], sd, FakeBackend(table=_upstream(sha("a"))))
    s = _run(cfg, [], sd, FakeBackend(table=_upstream(sha("b"), cmp_status="diverged")), now=LATER)
    assert s["delivered"] == [f"{UP}:branch_rewritten:main:{sha('b')}"]


def test_a_truncated_compare_is_a_many_commits_event(tmp_path: Path) -> None:
    cfg, sd = _quiet_cfg(), _sd(tmp_path)
    _run(cfg, [], sd, FakeBackend(table=_upstream(sha("a"))))
    s = _run(cfg, [], sd, FakeBackend(table=_upstream(sha("b"), commits=[_commit("c", OPERATOR)], total=400)),
             now=LATER)
    assert s["delivered"] == [f"{UP}:many_commits:main:{sha('b')}"]


def test_issues_and_comments_since_the_cursor(tmp_path: Path) -> None:
    cfg, sd = _quiet_cfg(), _sd(tmp_path)
    _run(cfg, [], sd, FakeBackend(table=_upstream(sha("a"))))
    issues = [{"number": 7, "user": {"login": COAUTHOR}, "created_at": "2026-11-30T12:05:00Z", "title": "T",
               "pull_request": {}},
              {"number": 6, "user": {"login": COAUTHOR}, "created_at": "2026-11-29T00:00:00Z", "title": "old"}]
    comments = [{"id": 99, "user": {"login": COAUTHOR}, "created_at": "2026-11-30T12:06:00Z", "body": "hi",
                 "issue_url": f"https://api.github.com/repos/{UP}/issues/7"}]
    s = _run(cfg, [], sd, FakeBackend(table=_upstream(sha("a"), issues=issues, comments=comments)), now=LATER)
    assert s["delivered"] == [f"{UP}:pr_opened:7", f"{UP}:comment:99"]
    assert outputs.read_inbox(sd)[0][1]["url"] == f"https://github.com/{UP}/issues/7"


def test_pagination_truncation_is_recorded_not_dropped(tmp_path: Path) -> None:
    """Past ten full pages a `truncated` event records the gap; the cursor still advances."""
    cfg, sd = _quiet_cfg(), _sd(tmp_path)
    _run(cfg, [], sd, FakeBackend(table=_upstream(sha("a"))))
    full = [{"id": n, "user": {"login": OPERATOR}, "created_at": "2026-11-30T12:01:00Z"} for n in range(100)]
    table = _upstream(sha("a"))
    table["issues/comments*"] = ok(full)
    gh = FakeBackend(table=table)
    s = _run(cfg, [], sd, gh, now=LATER)
    assert s["delivered"] == [f"{UP}:truncated:comment:2026-11-30T12:00:00Z"]
    pages = [p for _, p in gh.calls if p.startswith("issues/comments")]
    assert len(pages) == 10 and pages[-1].endswith("&page=10")
    assert State(sd).load().data["cursors"][UP] == "2026-11-30T12:10:00Z"


def test_a_short_last_page_is_not_truncation(tmp_path: Path) -> None:
    cfg, sd = _quiet_cfg(), _sd(tmp_path)
    _run(cfg, [], sd, FakeBackend(table=_upstream(sha("a"))))
    table = _upstream(sha("a"))
    table["issues/comments*"] = ok([{"id": 1, "user": {"login": OPERATOR}, "created_at": "2026-11-30T12:01:00Z"}])
    assert _run(cfg, [], sd, FakeBackend(table=table), now=LATER)["delivered"] == []


def test_a_missed_page_fails_the_source(tmp_path: Path) -> None:
    cfg, sd = _quiet_cfg(), _sd(tmp_path)
    _run(cfg, [], sd, FakeBackend(table=_upstream(sha("a"))))
    table = _upstream(sha("a"))
    table["issues/comments*"] = Response(502)
    s = _run(cfg, [], sd, FakeBackend(table=table), now=LATER)
    assert s["errors"] and State(sd).load().data["cursors"][UP] == "2026-11-30T12:00:00Z"


# ------------------------------------------------------------------------------------------------------ all or nothing
def test_all_or_nothing_per_source(tmp_path: Path) -> None:
    """A failed read anywhere in a source leaves its heads, cursor and blockers exactly as they were."""
    cfg = _quiet_cfg()
    wl = watchlist(cfg, {"id": "b", "repo": UP, "kind": "issue_closed", "target": 4})
    sd = _sd(tmp_path)
    table = _upstream(sha("a"))
    table["issues/4"] = ok({"state": "open"})
    _run(cfg, wl, sd, FakeBackend(table=table))
    before = State(sd).load().data
    table = _upstream(sha("b"), commits=[_commit("b", COAUTHOR)])
    table["issues/4"] = ok({"state": "closed"})
    s = _run(cfg, wl, sd, FakeBackend(table=table, fail=("pulls/comments*",)), now=LATER)
    after = State(sd).load().data
    assert s["delivered"] == [] and s["errors"]
    assert after["heads"] == before["heads"] and after["cursors"] == before["cursors"]
    assert after["blockers"] == before["blockers"]
    # The next run retries the whole window and loses nothing.
    s = _run(cfg, wl, sd, FakeBackend(table=table), now=LATER + dt.timedelta(minutes=10))
    assert set(s["delivered"]) == {"blocker:b", f"{UP}:commit:{sha('b')}"}


def test_one_failing_source_does_not_block_another(tmp_path: Path) -> None:
    cfg = config()
    wl = watchlist(cfg, {"id": "t", "repo": TEAM, "kind": "issue_closed", "target": 1},
                   {"id": "u", "repo": UP, "kind": "issue_closed", "target": 2})
    gh = FakeBackend(table={"issues/1": ok({"state": "closed"}), "issues/2": Response(502)})
    s = _run(cfg, wl, _primed(tmp_path), gh)
    assert s["delivered"] == ["blocker:t"] and any(UP in e for e in s["errors"])


# ------------------------------------------------------------------------------------------------------ outbox
def test_the_outbox_is_persisted_before_any_side_effect(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg = config()
    wl = watchlist(cfg, {"id": "b", "repo": TEAM, "kind": "issue_closed", "target": 1})
    sd = _primed(tmp_path)
    seen_on_disk: list = []

    def crash(directory, entries):
        seen_on_disk.append(json.loads((sd / STATE_FILE).read_text())["outbox"])
        raise OSError("disk full")

    monkeypatch.setattr(outputs, "append_inbox", crash)
    notes: list = []
    s = _run(cfg, wl, sd, FakeBackend(table={"issues/1": ok({"state": "closed"})}), notes=notes)
    assert any("delivery failed" in e for e in s["errors"])   # reported, not a crash (R4)
    assert [e["id"] for e in seen_on_disk[0]] == ["blocker:b"] and notes == []
    monkeypatch.undo()
    # The next run delivers the persisted entry exactly once, though the blocker is never asked again.
    s = _run(cfg, wl, sd, FakeBackend(), now=LATER, notes=notes)
    assert s["delivered"] == ["blocker:b"] and [e["id"] for e in outputs.read_inbox(sd)[0]] == ["blocker:b"]
    assert State(sd).load().data["outbox"] == []


def test_delivery_is_idempotent_by_entry_id(tmp_path: Path) -> None:
    sd = _sd(tmp_path)
    entry = {"id": "x:1", "source": "activity"}
    assert outputs.append_inbox(sd, [entry, entry]) == [entry]
    assert outputs.append_inbox(sd, [entry]) == []


def test_a_notification_failure_loses_nothing(tmp_path: Path) -> None:
    cfg = config()
    wl = watchlist(cfg, {"id": "b", "repo": TEAM, "kind": "issue_closed", "target": 1})
    sd = _primed(tmp_path)
    s = cwp.run_poll(cfg, wl, sd, backends={"gh": FakeBackend(table={"issues/1": ok({"state": "closed"})})}, now=T0,
                     notifier=lambda t, m: "notify: OSError")
    assert "notify: OSError" in s["errors"] and [e["id"] for e in outputs.read_inbox(sd)[0]] == ["blocker:b"]


# ------------------------------------------------------------------------------------------------------ interval
def test_min_poll_interval_is_enforced_by_state(tmp_path: Path) -> None:
    """Condition 10: a run within five minutes of the last does nothing and reads nothing."""
    cfg, sd = config(), _sd(tmp_path)
    _run(cfg, [], sd, FakeBackend())
    gh = FakeBackend()
    s = _run(cfg, [], sd, gh, now=T0 + dt.timedelta(minutes=4, seconds=59))
    assert "skipped" in s and gh.calls == []
    assert "skipped" not in _run(cfg, [], sd, gh, now=T0 + dt.timedelta(minutes=5))


def test_the_request_budget_spans_every_source_of_a_run(tmp_path: Path) -> None:
    cfg = config(limits={"max_requests_per_run": 1})
    wl = watchlist(cfg, {"id": "a", "repo": TEAM, "kind": "issue_closed", "target": 1},
                   {"id": "b", "repo": UP, "kind": "issue_closed", "target": 2})
    s = _run(cfg, wl, _sd(tmp_path), FakeBackend(table={"issues/*": ok({"state": "open"})}))
    assert s["requests"] == 1 and any("per-run cap" in e for e in s["errors"])


# ------------------------------------------------------------------------------------------------------ health
def test_health_raises_one_notice_per_episode_and_one_on_recovery(tmp_path: Path) -> None:
    cfg = config()
    data = State(_sd(tmp_path)).load().data
    problems = find_problems(cfg, data, T0)
    assert problems == ["no successful run since ever"]
    assert health_transition(data, problems, "t1")[0] == "collab-watch: unhealthy"
    assert health_transition(data, problems, "t2") is None
    data["last_ok_run"] = "2026-11-30T12:00:00Z"
    data["sources"][UP] = {"error_since": "2026-11-30T08:00:00Z"}
    problems = find_problems(cfg, data, T0)
    assert problems == [f"{UP} failing since 2026-11-30T08:00:00Z"]
    assert health_transition(data, problems, "t3") is None
    data["sources"][UP] = {"error_since": None}
    assert health_transition(data, find_problems(cfg, data, T0), "t4") == ("collab-watch: recovered",
                                                                           "all sources healthy")


# ------------------------------------------------------------------------------------------------------ cli
def _files(tmp_path: Path, cfg_over: dict | None = None, entries: list | None = None) -> list[str]:
    c = tmp_path / "config.json"
    c.write_text(json.dumps(raw_config(**(cfg_over or {}))))
    w = tmp_path / "watchlist.json"
    w.write_text(json.dumps({"version": 1, "entries": entries or []}))
    return ["--config", str(c), "--watchlist", str(w), "--state-dir", str(tmp_path / "state")]


def test_cli_validate_refuses_a_watchlist_repo_not_in_the_config(tmp_path: Path, capsys) -> None:
    """Condition 6."""
    args = _files(tmp_path, entries=[{"id": "x", "repo": "other-org/elsewhere", "kind": "pr_merged", "target": 1}])
    assert cli.main([*args, "validate"]) == 2
    assert "not in the config" in capsys.readouterr().err
    assert cli.main([*_files(tmp_path), "validate"]) == 0


def test_cli_poll_with_filing_refuses_inside_an_agent_session(tmp_path: Path, capsys) -> None:
    """Condition 2: poll with tracking issues on refuses in an agent session, before reading anything."""
    args = _files(tmp_path, {"tracking_issue": {"enabled": True, "repo": TEAM}})
    gh = FakeBackend()
    assert cli.main([*args, "poll", "--no-notify"], backends={"gh": gh}, session=lambda: "claude-code") == 2
    assert "agent session" in capsys.readouterr().err and gh.calls == []
    assert not (tmp_path / "state").exists()


def test_cli_poll_without_filing_runs_in_an_agent_session(tmp_path: Path) -> None:
    args = _files(tmp_path, entries=[{"id": "x", "repo": TEAM, "kind": "issue_closed", "target": 1}])
    gh = FakeBackend(table={"issues/1": ok({"state": "closed"})})
    backends = {"gh": gh, "anonymous": FakeBackend("anonymous")}
    prime_state(check_state_dir(tmp_path / "state"))
    assert cli.main([*args, "poll", "--no-notify"], backends=backends, session=lambda: "claude-code") == 0
    assert [e["id"] for e in outputs.read_inbox(tmp_path / "state")[0]] == ["blocker:x"]


def test_cli_poll_with_filing_uses_the_real_detector_by_default(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("GOOSE_SESSION_ID", "1")
    args = _files(tmp_path, {"tracking_issue": {"enabled": True, "repo": TEAM}})
    assert cli.main([*args, "poll", "--no-notify"], backends={"gh": FakeBackend()}) == 2


def test_cli_a_second_run_exits_0_when_locked(tmp_path: Path, capsys) -> None:
    args = _files(tmp_path)
    held = Lock(check_state_dir(tmp_path / "state"))
    assert held.acquire()
    gh = FakeBackend()
    assert cli.main([*args, "poll", "--no-notify"], backends={"gh": gh}) == 0
    assert "lock" in capsys.readouterr().err and gh.calls == []
    held.release()


def test_cli_refuses_a_state_dir_inside_a_git_worktree(tmp_path: Path, capsys) -> None:
    """Condition 8, through the command line."""
    (tmp_path / "repo" / ".git").mkdir(parents=True)
    args = _files(tmp_path)
    args[-1] = str(tmp_path / "repo" / "state")
    assert cli.main([*args, "poll", "--no-notify"], backends={"gh": FakeBackend()}) == 2
    assert "git worktree" in capsys.readouterr().err


def test_cli_health_reports_and_exits_1_when_unhealthy(tmp_path: Path, capsys) -> None:
    notes: list = []
    assert cli.main([*_files(tmp_path), "health"], notifier=lambda t, m: notes.append(t)) == 1
    assert "UNHEALTHY" in capsys.readouterr().out and notes == ["collab-watch: unhealthy"]


def test_fetch_errors_never_escape_a_poll(tmp_path: Path) -> None:
    class Exploding(FakeBackend):
        def get(self, slug, path):
            raise FetchError("network down")

    cfg = config()
    wl = watchlist(cfg, {"id": "a", "repo": TEAM, "kind": "issue_closed", "target": 1},
                   {"id": "b", "repo": UP, "kind": "issue_closed", "target": 2})
    s = _run(cfg, wl, _sd(tmp_path), Exploding())
    assert len(s["errors"]) == 2 and all("network down" in e for e in s["errors"])


def test_cli_with_filing_refuses_a_loose_config_file(tmp_path: Path, capsys) -> None:
    """M6, through the command line: a group-writable config is refused while filing is on, accepted when off."""
    args = _files(tmp_path, {"tracking_issue": {"enabled": True, "repo": TEAM}})
    (tmp_path / "config.json").chmod(0o664)
    assert cli.main([*args, "validate"]) == 2
    assert "writable" in capsys.readouterr().err
    loose_off = _files(tmp_path)
    (tmp_path / "config.json").chmod(0o664)
    assert cli.main([*loose_off, "validate"]) == 0


# ------------------------------------------------------------------------------------------------------ F8: 403s in a run
def test_a_plain_403_on_one_repo_does_not_stop_another_on_the_same_backend(tmp_path: Path) -> None:
    """F8: a repository the token can't read fails alone; the backend sets no backoff, this run or the next."""
    cfg = config()
    wl = watchlist(cfg, {"id": "a", "repo": TEAM, "kind": "issue_closed", "target": 1},
                   {"id": "b", "repo": UP, "kind": "issue_closed", "target": 2})
    sd = _primed(tmp_path)
    gh = FakeBackend(table={"issues/1": Response(403), "issues/2": ok({"state": "closed"})})
    s = _run(cfg, wl, sd, gh)
    assert s["delivered"] == ["blocker:b"]
    assert [e for e in s["errors"] if "HTTP 403" in e] and all(TEAM in e for e in s["errors"])
    assert State(sd).load().data["rate"]["backoff_until"] == {}


@pytest.mark.parametrize("headers", [{"retry-after": "120"}, {"x-ratelimit-remaining": "0"}])
def test_a_rate_limit_403_on_one_repo_backs_off_the_backend(tmp_path: Path, headers: dict) -> None:
    cfg = config()
    wl = watchlist(cfg, {"id": "a", "repo": TEAM, "kind": "issue_closed", "target": 1},
                   {"id": "b", "repo": UP, "kind": "issue_closed", "target": 2})
    sd = _primed(tmp_path)
    gh = FakeBackend(table={"issues/1": Response(403, None, headers), "issues/2": ok({"state": "closed"})})
    s = _run(cfg, wl, sd, gh)
    assert s["delivered"] == [] and any("backing off" in e for e in s["errors"])
    assert "gh" in State(sd).load().data["rate"]["backoff_until"]


# ------------------------------------------------------------------------------------------------------ F7: reset
FILING = {"tracking_issue": {"enabled": True, "repo": TEAM, "max_per_day": 2}}


def _lose_state(sd: Path, how: str) -> None:
    if how == "corrupt":
        (sd / STATE_FILE).write_text("{not json")
    else:
        (sd / STATE_FILE).unlink()
        if how == "deleted-then-health":   # health loads and saves first; the marks must survive it
            State(sd).load().save()


@pytest.mark.parametrize("how", ["deleted", "corrupt", "deleted-then-health"])
def test_a_cleared_blocker_is_not_refired_or_refiled_after_a_reset(tmp_path: Path, how: str) -> None:
    """F7: the lost record of what fired is replaced by a baseline, never a replay."""
    cfg = config(**FILING)
    wl = watchlist(cfg, {"id": "b", "repo": TEAM, "kind": "issue_closed", "target": 1})
    sd = _primed(tmp_path)
    gh = FakeBackend(table={"issues/1": ok({"state": "closed"})})
    filed: list = []

    def filer(entry, c, counts, today):
        filed.append(entry["id"])
        return 50 + len(filed)

    assert _run(cfg, wl, sd, gh, issue_filer=filer)["issues_filed"] == [51]
    _lose_state(sd, how)
    s = _run(cfg, wl, sd, gh, now=LATER, issue_filer=filer)
    assert s["delivered"] == [] and s["blockers_cleared"] == 0
    assert any("baseline" in n for n in s["notices"])
    assert State(sd).load().data["blockers"]["b"]["baseline"] is True
    for day in (0, 1):
        s = _run(cfg, wl, sd, gh, now=LATER + dt.timedelta(days=day, minutes=10), issue_filer=filer)
        assert s["delivered"] == [] and s["issues_filed"] == []
    assert filed == ["blocker:b"] and [e["id"] for e in outputs.read_inbox(sd)[0]] == ["blocker:b"]


@pytest.mark.parametrize("how", ["deleted", "corrupt"])
def test_the_daily_filing_cap_holds_across_a_reset(tmp_path: Path, how: str) -> None:
    """F7: the day's count is lost with the state, so the rest of that day files nothing; the next day files."""
    cfg = config(**FILING)
    wl = watchlist(cfg, *({"id": f"b{n}", "repo": TEAM, "kind": "issue_closed", "target": n} for n in (1, 2, 3)))
    sd = _primed(tmp_path)
    table = {"issues/1": ok({"state": "closed"}), "issues/2": ok({"state": "closed"}), "issues/3": ok({"state": "open"})}
    gh = FakeBackend(table=table)
    filed: list = []

    def filer(entry, c, counts, today):
        filed.append(entry["id"])
        return 60 + len(filed)

    _run(cfg, wl, sd, gh, issue_filer=filer)
    assert filed == ["blocker:b1", "blocker:b2"]            # today's cap of 2 is spent
    _lose_state(sd, how)
    _run(cfg, wl, sd, gh, now=LATER, issue_filer=filer)     # the reset run: baseline (b3 still open)
    gh.table["issues/3"] = ok({"state": "closed"})
    s = _run(cfg, wl, sd, gh, now=LATER + dt.timedelta(minutes=10), issue_filer=filer)
    assert s["delivered"] == ["blocker:b3"] and s["issues_filed"] == []
    assert any("held" in n for n in s["notices"]) and filed == ["blocker:b1", "blocker:b2"]
    s = _run(cfg, wl, sd, gh, now=T0 + dt.timedelta(days=1), issue_filer=filer)
    assert s["issues_filed"] == [63] and filed[-1] == "blocker:b3"
    assert "filing_hold" not in State(sd).load().data


def test_a_blocker_that_clears_after_a_reset_still_fires(tmp_path: Path) -> None:
    """F7 negative control: the baseline records the present; a later change fires as usual."""
    cfg = config()
    wl = watchlist(cfg, {"id": "b", "repo": TEAM, "kind": "issue_closed", "target": 1})
    sd = _sd(tmp_path)                                      # no state at all: a reset
    gh = FakeBackend(table={"issues/1": ok({"state": "open"})})
    s = _run(cfg, wl, sd, gh)
    assert s["delivered"] == [] and State(sd).load().data["rebaseline"] == {}
    gh.table["issues/1"] = ok({"state": "closed"})
    assert _run(cfg, wl, sd, gh, now=LATER)["delivered"] == ["blocker:b"]


def test_a_source_that_fails_on_the_reset_run_baselines_on_its_first_success(tmp_path: Path) -> None:
    """F7: the baseline is per source, so a source down during the reset run can't replay later either."""
    cfg = config()
    wl = watchlist(cfg, {"id": "u", "repo": UP, "kind": "issue_closed", "target": 2})
    sd = _sd(tmp_path)
    assert _run(cfg, wl, sd, FakeBackend(table={"issues/2": Response(502)}))["errors"]
    assert State(sd).load().data["rebaseline"]
    s = _run(cfg, wl, sd, FakeBackend(table={"issues/2": ok({"state": "closed"})}), now=LATER)
    assert s["delivered"] == [] and State(sd).load().data["rebaseline"] == {}


# ------------------------------------------------------------------------------------------------------ F9: size caps
def test_a_full_inbox_is_rotated_and_delivery_goes_on(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """F9: an inbox at its cap is moved aside (pending entries carried), never an uncaught error every poll."""
    monkeypatch.setattr(outputs, "MAX_INBOX_BYTES", 4000)
    cfg = config(**FILING)
    wl = watchlist(cfg, {"id": "b", "repo": TEAM, "kind": "issue_closed", "target": 1})
    sd = _primed(tmp_path)
    st = State(sd).load()
    st.data["issue_pending"] = ["old:pending"]
    st.save()
    filler = "".join(json.dumps({"id": f"old:{n}", "pad": "x" * 80}) + "\n" for n in range(60))
    old = json.dumps({"id": "old:pending", "kind": "issue_closed", "repo": TEAM}) + "\n" + filler
    (sd / outputs.INBOX_JSONL).write_text(old)
    filed: list = []
    s = _run(cfg, wl, sd, FakeBackend(table={"issues/1": ok({"state": "closed"})}),
             issue_filer=lambda e, c, n, t: filed.append(e["id"]) or 70 + len(filed))
    assert s["delivered"] == ["blocker:b"] and any("moved it to inbox.jsonl.full-" in e for e in s["errors"])
    assert (sd / "inbox.jsonl.full-2026-11-30T120000Z").read_text() == old
    assert [e["id"] for e in outputs.read_inbox(sd)[0]] == ["old:pending", "blocker:b"]
    assert filed == ["old:pending", "blocker:b"] and State(sd).load().data["outbox"] == []
    s = _run(cfg, wl, sd, FakeBackend(), now=LATER)        # the next poll is ordinary
    assert not s["errors"]


def test_an_oversized_state_is_refused_not_emptied(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    """F9: a state over its cap is refused with a clear error; it is never moved aside as corrupt (F7's trigger)."""
    from agentteams.collab_watch import state as cws

    monkeypatch.setattr(cws, "MAX_STATE_BYTES", 2000)
    args = _files(tmp_path)
    sd = check_state_dir(tmp_path / "state")
    big = json.dumps({"outbox": [{"id": f"e{n}", "pad": "x" * 50} for n in range(60)]})
    (sd / STATE_FILE).write_text(big)
    with pytest.raises(cws.StateTooLargeError):
        State(sd).load("stamp")
    notes: list = []
    backends = {"gh": FakeBackend(), "anonymous": FakeBackend()}
    assert cli.main([*args, "poll"], backends=backends, notifier=lambda t, m: notes.append(t)) == 2
    assert "larger than" in capsys.readouterr().err
    # health reports it as a problem (no crash) and raises a notification, like poll
    assert cli.main([*args, "health"], backends=backends, notifier=lambda t, m: notes.append(t)) == 1
    out = capsys.readouterr().out
    assert out.startswith("UNHEALTHY") and "larger than" in out
    assert notes == ["collab-watch: state too large"] * 2
    assert (sd / STATE_FILE).read_text() == big and not list(sd.glob("state.json.corrupt-*"))


# ------------------------------------------------------------------------------------------------------ SEC-2026-12-01
def test_a_slash_branch_is_fetched_with_an_encoded_slash(tmp_path: Path) -> None:
    cfg = config(repos=[{"slug": UP, "backend": "gh", "activity": True, "branches": ["dev/main"]}])
    sd = _sd(tmp_path)
    table = _upstream(sha("a"))
    table["branches/dev%2Fmain"] = table.pop("branches/main")
    gh = FakeBackend(table=table)
    s = _run(cfg, [], sd, gh)
    assert not s["errors"] and (UP, "branches/dev%2Fmain") in gh.calls
    assert State(sd).load().data["heads"] == {f"{UP}@dev/main": sha("a")}


def test_a_command_backend_argv_never_reaches_logs_state_or_inbox(tmp_path: Path, capsys,
                                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    """SEC-2026-12-01: argv text (a home path, a flag) appears in no output collab-watch writes or prints.

    The argv check is stubbed here: on a macOS runner ``tmp_path`` sits under ``/var/folders/<random>/``, which the
    content scanner rates a high-entropy credential, so the real check refuses it (fail-closed; covered in
    ``test_collab_watch_config.py``). This test is about where argv text goes once accepted.
    """
    monkeypatch.setattr(cwc, "_argv_refusal", lambda _argv: None)
    marker = "ARGVMARK-5e1c"
    home = tmp_path / f"{marker}-home"
    home.mkdir()
    exe = home / "gh-read"
    pin = write_exe(exe, "import sys; sys.stderr.write('helper down'); sys.exit(3)")
    args = _files(tmp_path, {"backends": {"command": {"argv": [str(exe), f"--profile={marker}"], "sha256": pin}},
                             "repos": [{"slug": UP, "backend": "command"}]},
                  entries=[{"id": "x", "repo": UP, "kind": "issue_closed", "target": 1}])
    assert cli.main([*args, "poll", "--no-notify"]) == 1
    out = capsys.readouterr()
    assert "helper down" in out.out and marker not in out.out + out.err
    for path in (tmp_path / "state").iterdir():
        assert marker not in path.read_text(errors="replace"), path.name


# ---------------------------------------------------------------------------------------------- SEC-2026-12-01 impl
def test_a_rate_limit_names_the_repository_that_started_the_backoff(tmp_path: Path) -> None:
    cfg = config()
    wl = watchlist(cfg, {"id": "a", "repo": TEAM, "kind": "issue_closed", "target": 1},
                   {"id": "b", "repo": UP, "kind": "issue_closed", "target": 2})
    gh = FakeBackend(table={"issues/1": Response(429), "issues/2": ok({"state": "closed"})})
    s = _run(cfg, wl, _primed(tmp_path), gh)
    assert any(f"rate limit on a read of {TEAM}" in e for e in s["errors"])


def test_a_lost_state_beside_an_inbox_is_an_error_and_a_notification(tmp_path: Path) -> None:
    """F7: state.json missing while inbox.jsonl exists means the state was lost: reported, still baselined."""
    cfg = config()
    wl = watchlist(cfg, {"id": "b", "repo": TEAM, "kind": "issue_closed", "target": 1})
    sd = _primed(tmp_path)
    gh = FakeBackend(table={"issues/1": ok({"state": "closed"})})
    notes: list = []
    assert _run(cfg, wl, sd, gh, notes=notes)["delivered"] == ["blocker:b"]
    (sd / STATE_FILE).unlink()
    State(sd).load().save()                     # a health run loads and saves first; the reason must survive it
    notes.clear()
    s = _run(cfg, wl, sd, gh, now=LATER, notes=notes)
    assert any("state was lost" in e for e in s["errors"]) and s["delivered"] == []
    assert notes == [("collab-watch: state reset", "the state was lost; blockers were re-baselined without firing")]
    s = _run(cfg, wl, sd, gh, now=LATER + dt.timedelta(minutes=10), notes=notes)
    assert not s["errors"] and len(notes) == 1  # reported once


def test_a_lost_state_reason_survives_a_failed_notification(tmp_path: Path) -> None:
    """R3: the reset reason leaves the state only once its notification went out; a failed one is retried."""
    cfg = config()
    wl = watchlist(cfg, {"id": "b", "repo": TEAM, "kind": "issue_closed", "target": 1})
    sd = _primed(tmp_path)
    gh = FakeBackend(table={"issues/1": ok({"state": "closed"})})
    _run(cfg, wl, sd, gh)
    (sd / STATE_FILE).unlink()
    State(sd).load().save()
    backends = {"gh": gh, "anonymous": FakeBackend("anonymous")}
    s = cwp.run_poll(cfg, wl, sd, backends=backends, now=LATER, notifier=lambda t, m: "notify: failed")
    assert "notify: failed" in s["errors"] and State(sd).load().data.get("reset_reason")
    notes: list = []
    s = _run(cfg, wl, sd, gh, now=LATER + dt.timedelta(minutes=10), notes=notes)
    assert any("state was lost" in e for e in s["errors"]) and notes[0][0] == "collab-watch: state reset"
    assert "reset_reason" not in State(sd).load().data


def test_a_failed_delivery_keeps_the_outbox_and_is_not_an_ok_run(tmp_path: Path, monkeypatch) -> None:
    """R4: an inbox write that fails is a reported error, keeps the outbox, and stamps no last_ok_run."""
    cfg = config()
    wl = watchlist(cfg, {"id": "b", "repo": TEAM, "kind": "issue_closed", "target": 1})
    sd = _primed(tmp_path)
    before = State(sd).load().data.get("last_ok_run")
    gh = FakeBackend(table={"issues/1": ok({"state": "closed"})})

    def broken(*_a, **_k):
        raise OSError("hard links not supported")
    monkeypatch.setattr(outputs, "append_inbox", broken)
    s = _run(cfg, wl, sd, gh)
    assert any("delivery failed" in e for e in s["errors"]) and s["delivered"] == []
    data = State(sd).load().data
    assert [e["id"] for e in data["outbox"]] == ["blocker:b"] and data.get("last_ok_run") == before
    monkeypatch.undo()
    s = _run(cfg, wl, sd, gh, now=LATER)
    assert "blocker:b" in s["delivered"] and State(sd).load().data["last_ok_run"]


def test_an_inbox_that_is_not_a_regular_file_is_a_reported_error(tmp_path: Path) -> None:
    """A directory at inbox.jsonl: delivery and filing report it; nothing crashes and nothing moves to issue_check."""
    cfg = config(tracking_issue={"enabled": True, "repo": TEAM})
    wl = watchlist(cfg, {"id": "b", "repo": TEAM, "kind": "issue_closed", "target": 1})
    sd = _primed(tmp_path)
    (sd / "inbox.jsonl").mkdir()
    s = _run(cfg, wl, sd, FakeBackend(table={"issues/1": ok({"state": "closed"})}),
             issue_filer=lambda *a: pytest.fail("nothing may be filed"))
    assert any("delivery failed" in e for e in s["errors"]) and s["delivered"] == []
    data = State(sd).load().data
    assert [e["id"] for e in data["outbox"]] == ["blocker:b"] and data["issue_check"] == []


def test_a_rotation_is_reported_even_when_the_append_then_fails(tmp_path: Path, monkeypatch) -> None:
    cfg = config()
    wl = watchlist(cfg, {"id": "b", "repo": TEAM, "kind": "issue_closed", "target": 1})
    sd = _primed(tmp_path)
    monkeypatch.setattr(outputs, "rotate_inbox_if_full", lambda *a: "inbox.jsonl.full-X")

    def broken(*_a, **_k):
        raise OSError("disk full")
    monkeypatch.setattr(outputs, "append_inbox", broken)
    s = _run(cfg, wl, sd, FakeBackend(table={"issues/1": ok({"state": "closed"})}))
    assert any("inbox.jsonl.full-X" in e for e in s["errors"]) and any("delivery failed" in e for e in s["errors"])


def test_a_fresh_state_directory_stays_quiet(tmp_path: Path) -> None:
    cfg = config()
    wl = watchlist(cfg, {"id": "b", "repo": TEAM, "kind": "issue_closed", "target": 1})
    notes: list = []
    s = _run(cfg, wl, _sd(tmp_path), FakeBackend(table={"issues/1": ok({"state": "closed"})}), notes=notes)
    assert not s["errors"] and notes == [] and s["notices"]


@pytest.mark.parametrize("crash_at", ["fsync", "replace"])
def test_a_crash_mid_rotation_loses_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, crash_at: str) -> None:
    """F9 (SEC-2026-12-01-collab-watch-f7-f9-impl 3): inbox.jsonl is never absent or partial at any crash point."""
    import os

    class Crash(BaseException):
        """The process dies here."""

    monkeypatch.setattr(outputs, "MAX_INBOX_BYTES", 4000)
    cfg = config(**FILING)
    wl = watchlist(cfg, {"id": "b", "repo": TEAM, "kind": "issue_closed", "target": 1})
    sd = _primed(tmp_path)
    st = State(sd).load()
    st.data["issue_pending"] = ["old:pending"]
    st.save()
    old = json.dumps({"id": "old:pending", "kind": "issue_closed", "repo": TEAM}) + "\n" + "".join(
        json.dumps({"id": f"old:{n}", "pad": "x" * 80}) + "\n" for n in range(60))
    (sd / outputs.INBOX_JSONL).write_text(old)
    real_fsync, real_replace = os.fsync, os.replace

    def fsync(fd):
        if crash_at == "fsync" and any(p.name.startswith(".inbox.jsonl.") for p in sd.iterdir()):
            raise Crash()
        return real_fsync(fd)

    def replace(src, dst):
        if crash_at == "replace" and Path(dst).name == outputs.INBOX_JSONL:
            raise Crash()
        return real_replace(src, dst)

    monkeypatch.setattr(os, "fsync", fsync)
    monkeypatch.setattr(os, "replace", replace)
    gh = FakeBackend(table={"issues/1": ok({"state": "closed"})})
    with pytest.raises(Crash):
        _run(cfg, wl, sd, gh, issue_filer=lambda *a: 1)
    assert (sd / outputs.INBOX_JSONL).read_text() == old            # never absent, never partial
    monkeypatch.setattr(os, "fsync", real_fsync)
    monkeypatch.setattr(os, "replace", real_replace)
    filed: list = []
    s = _run(cfg, wl, sd, gh, now=LATER, issue_filer=lambda e, c, n, t: filed.append(e["id"]) or 80 + len(filed))
    assert s["delivered"] == ["blocker:b"] and filed == ["old:pending", "blocker:b"]
    assert any(p.read_text() == old for p in sd.glob("inbox.jsonl.full-*"))


def test_a_pending_issue_without_an_inbox_entry_goes_to_issue_check(tmp_path: Path) -> None:
    """Never dropped silently: the operator decides."""
    cfg = config(**FILING)
    sd = _primed(tmp_path)
    st = State(sd).load()
    st.data["issue_pending"] = ["ghost:1"]
    st.save()
    filed: list = []
    s = _run(cfg, [], sd, FakeBackend(), issue_filer=lambda *a: filed.append(a) or 1)
    data = State(sd).load().data
    assert data["issue_check"] == ["ghost:1"] and data["issue_pending"] == [] and filed == []
    assert any("ghost:1" in e and "issue_check" in e for e in s["errors"])
