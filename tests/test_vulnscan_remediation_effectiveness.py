"""Remediation effectiveness: the futile-retry hold, the batch preflight, the summary section and the alerts.

Covers :mod:`agentteams.vulnscan.retry_guard`, :func:`agentteams.vulnscan.executor_serve.batch_block` inside
``serve_requests``, and :mod:`agentteams.vulnscan.effectiveness`. Nothing here touches the network: PR state
comes from an injected lookup, and the tools container is reported unavailable by a patched check.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("cryptography")
from agentteams.vulnscan import (  # noqa: E402
    effectiveness,
    executor,
    executor_serve,
    ledger,
    notify,
    paths,
    retry_guard,
    subproc_confine,
)
from agentteams.vulnscan.daily import plan_slug  # noqa: E402
from agentteams.vulnscan.report import Finding, Report  # noqa: E402
from tests._vulnscan_helpers import operator_home, sign_grant  # noqa: E402

REPO = "/repos/app"


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict:
    world = operator_home(tmp_path, monkeypatch)
    sent: list[tuple[str, dict]] = []
    monkeypatch.setattr(notify, "send", lambda cfg, key, **f: sent.append((key, f)) or True)
    return {**world, "cfg": {"governance_dir": str(world["gov"])}, "sent": sent}


def _plan(day: str, text: str, repo: str = REPO) -> None:
    d = paths.state_dir() / day
    d.mkdir(parents=True, exist_ok=True)
    (d / f"fixplan-{plan_slug(Path(repo))}.md").write_text(text)


def _row(kind: str, detail: str, ts: str, target: str = REPO) -> dict[str, Any]:
    return {"op": "stage-fix", "kind": kind, "target": target, "detail": detail, "ts": ts}


# ---------------------------------------------------------------- retry_guard

def test_unchanged_plan_after_nothing_fixable_is_held(env: dict) -> None:
    _plan("2026-10-25", "plan A")
    _plan("2026-10-26", "plan A")
    rows = [_row("failed", "nothing fixable without a major jump", "2026-10-25T12:00:00+00:00")]
    why = retry_guard.futile_reason("stage-fix", REPO, rows)
    assert why.startswith(retry_guard.HELD_PREFIX) and "2026-10-25" in why
    assert retry_guard.futile_reason("open-pr", REPO, rows) == ""          # only stage-fix is held


def test_a_changed_plan_or_a_later_success_lifts_the_hold(env: dict) -> None:
    _plan("2026-10-25", "plan A")
    _plan("2026-10-26", "plan B")                                          # a new fixable release
    rows = [_row("failed", "nothing fixable without a major jump", "2026-10-25T12:00:00+00:00")]
    assert retry_guard.futile_reason("stage-fix", REPO, rows) == ""
    _plan("2026-10-26", "plan A")
    rows.append(_row("done", "{}", "2026-10-26T12:00:00+00:00"))
    assert retry_guard.futile_reason("stage-fix", REPO, rows) == ""
    other = [_row("failed", "npm failed: x", "2026-10-25T12:00:00+00:00")]   # not the futile result
    assert retry_guard.futile_reason("stage-fix", REPO, other) == ""


def test_a_missing_plan_never_holds(env: dict) -> None:
    rows = [_row("failed", "nothing fixable without a major jump", "2026-10-25T12:00:00+00:00")]
    assert retry_guard.futile_reason("stage-fix", REPO, rows) == ""


def test_mark_held_reports_once_per_plan_and_counts(env: dict) -> None:
    _plan("2026-10-26", "plan A")
    assert retry_guard.mark_held(REPO) is True
    assert retry_guard.mark_held(REPO) is False
    assert retry_guard.held_count() == 1
    _plan("2026-10-27", "plan B")
    assert retry_guard.held_count() == 0                                   # the plan moved on
    assert retry_guard.mark_held(REPO) is True


# ---------------------------------------------------------------- batch preflight

def _install(env: dict, ops: list[str]) -> None:
    from agentteams.vulnscan import grant

    (env["tmp"] / "repos").mkdir(exist_ok=True)
    rec = grant.build(ops=ops, repo_roots=[str(env["tmp"] / "repos")], hosts=["web1"], days=7, max_uses=5,
                      key_id="op", governance_dir=str(env["gov"]))
    grant.install(sign_grant(env["pem"], rec))


def _req(rid: str, **body: object) -> None:
    d = executor.spool_dir() / "requests"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{rid}.json").write_text(json.dumps({"id": rid, **body}))


def test_an_unavailable_tools_container_stops_the_batch_before_the_first_request(
        env: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    _install(env, ["server-audit"])
    monkeypatch.setattr(subproc_confine, "enabled", lambda cfg: True)
    monkeypatch.setattr(subproc_confine, "unavailable_reason", lambda tag: "no passing tools-selftest")
    called: list[str] = []
    monkeypatch.setattr(executor, "act", lambda *a, **k: called.append(a[0]) or {"status": "done"})
    for i in range(3):
        _req(f"{i:032x}", op="server-audit", target="web1")
    _req("f" * 32, op="report", target="run", payload={"markdown": "m"})
    out = executor.serve_requests(env["cfg"])
    assert called == ["report"]                                            # internal ops still run
    blocked = [r for r in out if r["op"] == "server-audit"]
    assert len(blocked) == 3 and all(r["detail"].startswith(executor_serve.NOT_ATTEMPTED) for r in blocked)
    rows = [r for r in ledger.read() if r.get("op") == "server-audit"]
    assert len(rows) == 1 and rows[0]["target"] == "3 requests" and "tools container" in rows[0]["detail"]


def test_no_grant_for_the_op_stops_the_batch(env: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    _install(env, ["server-audit"])
    called: list[str] = []
    monkeypatch.setattr(executor, "act", lambda *a, **k: called.append(a[0]) or {"status": "done"})
    _req("a" * 32, op="stage-fix", target=str(env["tmp"] / "repos" / "x"))
    _req("b" * 32, op="server-audit", target="web1")
    out = executor.serve_requests(env["cfg"])
    assert called == ["server-audit"]
    assert next(r for r in out if r["op"] == "stage-fix")["detail"].startswith(
        executor_serve.NOT_ATTEMPTED + "no valid grant")


def test_a_systemic_refusal_mid_pass_stops_the_rest_of_that_op(env: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    _install(env, ["server-audit"])
    calls: list[str] = []
    state = {"down": False}

    def act(op: str, target: str, cfg: dict, **kw: Any) -> dict:
        calls.append(op)
        state["down"] = True                                               # e.g. the self-test record was removed
        return {"status": "refused", "detail": "tools container unavailable: gone"}

    monkeypatch.setattr(executor, "act", act)
    monkeypatch.setattr(subproc_confine, "enabled", lambda cfg: True)
    monkeypatch.setattr(subproc_confine, "unavailable_reason", lambda tag: "gone" if state["down"] else "")
    for i in range(4):
        _req(f"{i:032x}", op="server-audit", target="web1")
    out = executor.serve_requests(env["cfg"])
    assert calls == ["server-audit"] and sum(r["detail"].startswith(executor_serve.NOT_ATTEMPTED) for r in out) == 3


def test_a_held_stage_fix_notifies_once(env: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = str((env["tmp"] / "repos" / "app").resolve())
    _install(env, ["stage-fix"])
    _plan("2026-10-26", "plan A", repo)
    monkeypatch.setattr(executor, "act", lambda *a, **k: {"status": "refused",
                                                          "detail": retry_guard.HELD_PREFIX + "x"})
    _req("a" * 32, op="stage-fix", target=repo)
    executor.serve_requests(env["cfg"])
    _req("b" * 32, op="stage-fix", target=repo)
    executor.serve_requests(env["cfg"])
    assert [k for k, _ in env["sent"]].count("repo-held") == 1


# ---------------------------------------------------------------- effectiveness

NOW = datetime(2026, 10, 27, 12, tzinfo=UTC)


def _iso(days_ago: float) -> str:
    return (NOW - timedelta(days=days_ago)).isoformat().replace("+00:00", "Z")


def test_pr_urls_come_from_open_pr_successes_only() -> None:
    url = "https://github.com/o/r/pull/7"
    rows = [{"op": "open-pr", "kind": "done", "detail": json.dumps({"pr": url})},
            {"op": "open-pr", "kind": "done", "detail": json.dumps({"pr": url, "existing": True})},
            {"op": "open-pr", "kind": "failed", "detail": json.dumps({"pr": "https://github.com/o/r/pull/8"})},
            {"op": "open-pr", "kind": "done", "detail": json.dumps({"pr": "javascript:alert(1)"})},
            {"op": "open-pr", "kind": "done", "detail": "not json"}]
    assert effectiveness.pr_urls(rows) == [url]


def test_pr_stats_counts_open_stale_failing_unchecked_merged_and_unknown() -> None:
    views = {
        "u1": {"state": "OPEN", "createdAt": _iso(5), "statusCheckRollup": [{"conclusion": "FAILURE"}]},
        "u2": {"state": "OPEN", "createdAt": _iso(1), "statusCheckRollup": []},
        "u3": {"state": "OPEN", "createdAt": _iso(4), "statusCheckRollup": [{"conclusion": "SUCCESS"}]},
        "u4": {"state": "MERGED", "mergedAt": _iso(2)},
        "u5": {"state": "MERGED", "mergedAt": _iso(30)},
        "u6": {"state": "CLOSED"},
    }
    st = effectiveness.pr_stats([*views, "u7"], now=NOW, view=views.get)
    assert (st.open, st.stale, st.failing, st.no_checks, st.merged_recent, st.unknown, st.oldest_days) == \
        (3, 2, 1, 1, 1, 1, 5)


def _report(*keys: str) -> Report:
    rep = Report(target="daily")
    for k in keys:
        rep.findings.append(Finding(kind="package", target="app", name=k, version="1.0.0", ecosystem="npm",
                                    severity=3, ids=[f"GHSA-{k}"]))
    return rep


def test_section_counts_only_and_names_nothing(env: dict) -> None:
    st = effectiveness.PrStats(open=2, stale=1, failing=1, no_checks=0, merged_recent=3, oldest_days=4)
    md, _ = effectiveness.section(_report("b", "c"), _report("a", "b"), stats=st)
    assert "## Remediation effectiveness" in md
    assert "| Findings fixed since the previous run | 1 |" in md and "| Findings new since the previous run | 1 |" in md
    assert "| Net change in findings | +0 |" in md and "| Remediation PRs open | 2 (oldest 4 day(s)) |" in md
    assert "| Remediation PRs merged in the last 7 days | 3 |" in md
    assert "github.com" not in md and "/repos/" not in md


def test_alerts_fire_only_for_stale_or_failing_prs(env: dict) -> None:
    assert effectiveness.alerts(env["cfg"], effectiveness.PrStats(open=2)) is False
    assert effectiveness.alerts(env["cfg"], effectiveness.PrStats(open=2, stale=1)) is True
    assert env["sent"][-1] == ("stale-prs", {"count": 2, "old": 1, "failing": 0, "days": 3})
    assert notify.render("stale-prs", count=2, old=1, failing=0, days=3).startswith("2 remediation PR(s)")


def _summary(day: str, agent_state: str | None) -> None:
    d = paths.state_dir() / day
    d.mkdir(parents=True, exist_ok=True)
    (d / "summary.json").write_text("{}")
    (d / "summary.md").write_text("# s\n" + (f"\n## Agent run\n\n- state: **{agent_state}**\n" if agent_state else ""))


def test_agent_streak_and_alert(env: dict) -> None:
    state = paths.state_dir()
    _summary("2026-10-23", "completed")
    _summary("2026-10-24", None)                                           # agent off: the streak stops here
    _summary("2026-10-25", "agent-error")
    _summary("2026-10-26", "gateway-refused")
    assert effectiveness.agent_streak(state, "2026-10-27", "completed") == 0
    assert effectiveness.agent_streak(state, "2026-10-27", "agent-error") == 3
    assert effectiveness.agent_alert(env["cfg"], state, "2026-10-27", "agent-error") is True
    assert env["sent"][-1] == ("agent-down", {"count": 3})
    _summary("2026-10-26", "completed")
    assert effectiveness.agent_alert(env["cfg"], state, "2026-10-27", "agent-error") is False   # 1 run only


def test_new_messages_render_fixed_text() -> None:
    assert "vulnscan review" in notify.render("repo-held")
    assert notify.render("agent-down", count=2).startswith("The remediation agent has not completed for 2")
    with pytest.raises(ValueError):
        notify.render("agent-down", count="two; rm -rf ~")


def test_the_staged_index_lists_staged_repositories(env: dict, tmp_path: Path) -> None:
    staged = executor.spool_dir() / "staged"
    staged.mkdir(parents=True)
    (staged / "app-1.json").write_text(json.dumps({"repo": "/repos/app", "branch": "vulnscan/x"}))
    (staged / "bad-2.json").write_text("{")
    (staged / "rel-3.json").write_text(json.dumps({"repo": "relative"}))
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    assert executor_serve.write_staged_index(run_dir) == ["/repos/app"]
    assert json.loads((run_dir / executor_serve.STAGED_INDEX).read_text()) == {"repos": ["/repos/app"]}


def _on(target: str, *keys: str) -> list[Finding]:
    return [Finding(kind="package", target=target, name=k, version="1.0.0", ecosystem="npm", severity=3,
                    ids=[f"GHSA-{k}"]) for k in keys]


def test_findings_on_a_target_this_run_did_not_scan_are_carried_not_fixed(env: dict) -> None:
    """Unknown is not clean: a host whose audit did not complete keeps its findings out of fixed, new and net."""
    prev, now = Report(target="daily"), Report(target="daily")
    prev.findings += _on("host-up", "a", "b") + _on("host-down", "c", "d", "e")
    now.findings += _on("host-up", "b", "f")          # host-down: audit failed, no findings and no scan record
    st = effectiveness.PrStats()
    md, _ = effectiveness.section(now, prev, stats=st, scanned={"host-up"})
    assert "| Findings fixed since the previous run | 1 |" in md          # only "a"; c, d, e are not fixed
    assert "| Findings new since the previous run | 1 |" in md and "| Net change in findings | +0 |" in md
    assert "| Previous findings on targets this run did not scan (carried, not counted above) | 3 |" in md
    # Rule 12: the same host, scanned this time, counts again (the exclusion is per run, not sticky)
    md2, _ = effectiveness.section(now, prev, stats=st, scanned={"host-up", "host-down"})
    assert "| Findings fixed since the previous run | 4 |" in md2 and "carried, not counted" not in md2


def _run_dir(state: Path, day: str, findings: list[Finding], hosts_done: tuple[str, ...]) -> Path:
    d = state / day
    d.mkdir(parents=True, exist_ok=True)
    (d / "summary.json").write_text(json.dumps(Report(target="daily", findings=findings).to_dict()), encoding="utf-8")
    for h in hosts_done:
        (d / f"server-{h}.log").write_text("RESULT action-needed\n", encoding="utf-8")
    return d


def test_a_host_back_after_an_unscanned_run_is_compared_with_its_last_scan(tmp_path: Path) -> None:
    """The mirror case: a host the previous run could not reach must not read as all-new when it comes back."""
    from agentteams.vulnscan.report import new_finding_keys

    _run_dir(tmp_path, "2026-01-01", _on("host-a", "a1", "a2") + _on("host-b", "b1"), ("host-a", "host-b"))
    prev_dir = _run_dir(tmp_path, "2026-01-02", _on("host-b", "b1"), ("host-b",))   # host-a: audit did not complete
    prev = effectiveness.load_run(prev_dir)
    now = Report(target="daily")
    now.findings += _on("host-a", "a1", "a3") + _on("host-b", "b1") + _on("host-c", "c1")   # host-c: never scanned
    assert len(new_finding_keys(now, prev)) == 3                                           # a1, a3, c1: a1 reads new
    base, notes = effectiveness.fill_baseline(prev, prev_dir, {f.target for f in now.findings})
    assert {k.split("|")[3] for k in new_finding_keys(now, base)} == {"a3", "c1"}          # a1 was there on 01-01
    assert any("host-a" in n and "2026-01-01" in n for n in notes)
    assert not any("host-c" in n for n in notes)                                          # nothing to compare: no note
    md, _ = effectiveness.section(now, base, stats=effectiveness.PrStats(), scanned={"host-a", "host-b", "host-c"})
    assert "| Findings fixed since the previous run | 1 |" in md                           # a2, gone since 01-01
    assert prev.findings == _on("host-b", "b1")                                            # previous left unchanged


def test_fill_baseline_is_a_no_op_when_the_previous_run_scanned_every_target(tmp_path: Path) -> None:
    prev_dir = _run_dir(tmp_path, "2026-01-02", _on("host-a", "a1"), ("host-a",))
    prev = effectiveness.load_run(prev_dir)
    base, notes = effectiveness.fill_baseline(prev, prev_dir, {"host-a"})
    assert base is prev and notes == []


def test_fill_baseline_keeps_partial_findings_and_trusts_the_runs_own_feed_errors(tmp_path: Path) -> None:
    """Review A1/A2: no earlier scan keeps the previous run's partial findings; a leftover RESULT log is not a scan
    when the run's summary names the host as failed."""
    from agentteams.vulnscan.report import new_finding_keys

    prev_dir = _run_dir(tmp_path, "2026-01-02", _on("host-a", "a1"), ("host-a",))   # leftover RESULT log ...
    rep = effectiveness.load_run(prev_dir)
    rep.feed_errors.append("host-a: audit did not complete (ssh exit 255)")        # ... but the run says it failed
    (prev_dir / "summary.json").write_text(json.dumps(rep.to_dict()), encoding="utf-8")
    prev = effectiveness.load_run(prev_dir)
    now = Report(target="daily")
    now.findings += _on("host-a", "a1", "a2")
    base, notes = effectiveness.fill_baseline(prev, prev_dir, {"host-a"})
    assert {k.split("|")[3] for k in new_finding_keys(now, base)} == {"a2"}         # a1 kept from the partial run
    assert any("partial findings" in n for n in notes)


# ---- a failed feed is not a scan (IM request VS3, 2026-11-27) ----


def _runtime(target: str, name: str) -> Finding:
    return Finding(kind="runtime", target=target, name=name, version="3.9", severity=3, detail=f"{name} 3.9 eol")


def test_a_finding_lost_to_a_failed_osv_query_is_not_assessed_never_remediated() -> None:
    """The target has a scan record, but its OSV query failed (no CA bundle): absence proves nothing."""
    prev, now = Report(target="daily"), Report(target="daily")
    prev.findings += _on("this-machine", "a", "b") + _on("host-up", "c")
    now.feed_errors.append("OSV query for this-machine: https://api.osv.dev/v1/querybatch: failed after 5 attempts: "
                           "<urlopen error [SSL: CERTIFICATE_VERIFY_FAILED]>")
    counts = effectiveness.compare(prev, now, scanned={"this-machine", "host-up"}).counts()
    assert counts[effectiveness.NOT_ASSESSED] == 2 and counts[effectiveness.REMEDIATED] == 1   # only host-up's "c"
    md, _ = effectiveness.section(now, prev, stats=effectiveness.PrStats(), scanned={"this-machine", "host-up"})
    assert "| Findings fixed since the previous run | 1 |" in md
    assert "| Previous findings whose feed failed in this run (carried, not counted above) | 2 |" in md
    assert "| Previous run's findings, per finding: not assessed | 2 |" in md
    # Rule 12: the exclusion lasts one run. With the feed back, the same findings count again.
    md2, _ = effectiveness.section(Report(target="daily"), prev, stats=effectiveness.PrStats(),
                                   scanned={"this-machine", "host-up"})
    assert "| Findings fixed since the previous run | 3 |" in md2 and "whose feed failed" not in md2


def test_a_failed_osv_query_for_a_root_covers_the_repositories_under_it_and_its_home_spelling() -> None:
    home = str(Path.home())
    prev, now = Report(target="daily"), Report(target="daily")
    prev.findings += _on("~/code/repo-a", "a") + _on(f"{home}/code/repo-b", "b") + _on("~/other/repo-c", "c")
    now.feed_errors.append(f"OSV query for {home}/code (allowlisted non-npm sources): boom")
    failed = effectiveness.feed_failures(now)
    assert failed.packages == {f"{home}/code", "~/code"} and not failed.releases
    scanned = {"~/code/repo-a", f"{home}/code/repo-b", "~/other/repo-c"}
    by_name = {o.finding.name: o.status for o in effectiveness.compare(prev, now, scanned=scanned).outcomes}
    assert by_name == {"a": effectiveness.NOT_ASSESSED, "b": effectiveness.NOT_ASSESSED, "c": effectiveness.REMEDIATED}
    # a scan mirror's worktree is filed under its checkout, as scanned_targets() files it
    now.feed_errors[:] = [f"OSV query for {home}/code/repo-a.worktrees/vulnscan-mirror: boom"]
    assert f"{home}/code/repo-a" in effectiveness.feed_failures(now).packages


def test_a_failed_feed_only_hides_the_finding_it_would_have_produced() -> None:
    """Rule 12: an OSV failure leaves runtime findings assessed, a failed lookup hides that product only, and a
    lasting unknown verdict hides nothing."""
    from agentteams.vulnscan.report import OS_RELEASE

    os_eol = Finding(kind="host", target="host-b", name=OS_RELEASE, version="20.04", severity=3)
    audit = Finding(kind="host", target="host-b", name="host", severity=3, detail="sshd permits root login")
    prev, now = Report(target="daily"), Report(target="daily")
    prev.findings += _on("host-a", "a") + [_runtime("host-a", "python"), _runtime("host-b", "node"),
                                           _runtime("host-b", "python"), os_eol, audit]
    now.feed_errors += ["OSV query for host-a: boom",
                        "host-b: java 21 at /usr/bin/java: release line 21 unknown to endoflife.date",
                        "OSV range query for host-b: boom", "OSV details unavailable for 2 advisory(ies): X, Y"]
    scanned = {"host-a", "host-b"}

    def statuses() -> dict[tuple[str, str], str]:
        return {(o.finding.target, o.finding.name): o.status
                for o in effectiveness.compare(prev, now, scanned=scanned).outcomes}

    fixed, unknown = effectiveness.REMEDIATED, effectiveness.NOT_ASSESSED
    assert statuses() == {("host-a", "a"): unknown, ("host-a", "python"): fixed, ("host-b", "node"): fixed,
                          ("host-b", "python"): fixed, ("host-b", OS_RELEASE): fixed, ("host-b", "host"): fixed}
    now.feed_errors.append("host-b: node 18.1.0 at /usr/bin/node: release data unavailable: <urlopen error>")
    got = statuses()
    assert got[("host-b", "node")] == unknown                               # that product on that host, nothing else
    assert got[("host-b", "python")] == got[("host-b", OS_RELEASE)] == got[("host-a", "python")] == fixed
    now.feed_errors += ["host-b: OS ubuntu 20.04: release data unavailable: <urlopen error>",
                        "host-b: requires_python of the fix release unread for 1 package(s) at /usr/lib/python3: x"]
    got = statuses()
    assert got[("host-b", OS_RELEASE)] == got[("host-b", "python")] == unknown
    assert got[("host-b", "host")] == fixed                                 # an audit check is not a feed's answer


def test_an_image_finding_lost_to_a_failed_lookup_is_not_assessed() -> None:
    def image(line: int) -> Finding:
        return Finding(kind="image", target="~/code/repo-a", name="golang", version="1.19", severity=3,
                       locations=[f"docker/Dockerfile:{line}"])

    prev, now = Report(target="daily"), Report(target="daily")
    prev.findings += [image(1), image(7)]
    now.feed_errors.append("docker/Dockerfile:7: go 1.19: release data unavailable: <urlopen error>")
    by_line = {o.finding.locations[0]: o.status
               for o in effectiveness.compare(prev, now, scanned={"~/code/repo-a"}).outcomes}
    assert by_line == {"docker/Dockerfile:1": effectiveness.REMEDIATED,
                       "docker/Dockerfile:7": effectiveness.NOT_ASSESSED}


def test_the_engines_own_feed_error_wording_is_what_feed_failures_reads(monkeypatch: pytest.MonkeyPatch,
                                                                         tmp_path: Path) -> None:
    """Holds the parser to the engine: if an error is reworded there, this fails instead of the miscount returning."""
    from agentteams.vulnscan import _http, engine, images, osv, runtimes
    from agentteams.vulnscan.report import OS_RELEASE

    def down(*_a: object, **_k: object) -> None:
        raise _http.FeedError("https://api.osv.dev/v1/querybatch: failed after 5 attempts: CERTIFICATE_VERIFY_FAILED")

    def unchecked(kind: str, version: str, path: str = "", manager: str = "") -> runtimes.RuntimeFinding:
        return runtimes.RuntimeFinding(kind, version, path, manager, 0, "unchecked", "release data unavailable: down")

    monkeypatch.setattr(osv, "vulnerable_ids", down)
    monkeypatch.setattr(osv, "package_ids", down)
    monkeypatch.setattr(runtimes, "evaluate", unchecked)
    monkeypatch.setattr(runtimes, "evaluate_os", lambda key, version: unchecked(key, version))
    rep = Report(target="host-a")
    engine.analyze([("host-a", engine.Dep(ecosystem="npm", name="left-pad", version="1.0.0"))], rep)
    engine._runtime_findings("host-a", [("node", "18.1.0", "/usr/bin/node", "tarball")], rep)
    engine._os_findings("host-a", ("ubuntu", "20.04", "Ubuntu 20.04"), None, [], rep)
    judgement = images.Judgement()
    ref = type("Ref", (), {"line": 7})()
    images._unchecked(unchecked("go", "1.19"), ref, "docker/Dockerfile", judgement)
    rep.feed_errors += judgement.feed_errors
    rep.feed_errors.append("host-a: requires_python of the fix release unread for 1 package(s) at /x: y")
    failed = effectiveness.feed_failures(rep)
    assert failed.packages == {"host-a"}
    assert failed.releases == {("host-a", "node"), ("host-a", OS_RELEASE), ("host-a", "python")}
    assert failed.images == {"docker/Dockerfile:7"}


def test_a_failed_feed_for_a_root_reached_through_a_symlink_is_not_assessed(monkeypatch: pytest.MonkeyPatch,
                                                                            tmp_path: Path) -> None:
    """The engine names a failed OSV query after the resolved root; the daily run files findings under the root's
    label. Reported by infrastructureManagement, 2026-11-30 (macOS /tmp is a symlink)."""
    from agentteams.vulnscan import _http, daily, engine, osv

    def down(*_a: object, **_k: object) -> None:
        raise _http.FeedError("https://api.osv.dev/v1/querybatch: HTTP 503")

    monkeypatch.setattr(osv, "vulnerable_ids", down)
    monkeypatch.setattr(osv, "package_ids", down)
    (tmp_path / "real" / "repos").mkdir(parents=True)
    (tmp_path / "link").symlink_to(tmp_path / "real")
    label = str(tmp_path / "link" / "repos")
    rep = engine.scan_path(Path(label))                                  # its own OSV query fails
    assert rep.target == str((tmp_path / "real" / "repos").resolve())  # what the engine names in its errors
    engine.analyze_sources([], rep)
    rep.feed_errors.append(f"OSV query for {rep.target}-other: HTTP 503")   # another root's error: left alone
    daily._name_under_root(rep, label)
    assert rep.feed_errors == [f"OSV query for {label}: https://api.osv.dev/v1/querybatch: HTTP 503",
                               f"OSV query for {label} (allowlisted non-npm sources): "
                               "https://api.osv.dev/v1/querybatch: HTTP 503",
                               f"OSV query for {rep.target}-other: HTTP 503"]
    prev, now = Report(target="daily"), Report(target="daily")
    prev.findings += _on(f"{label}/app", "a")
    now.feed_errors += rep.feed_errors
    cmp = effectiveness.compare(prev, now, scanned={f"{label}/app"})
    assert [o.status for o in cmp.outcomes] == [effectiveness.NOT_ASSESSED]
    md, _ = effectiveness.section(now, prev, stats=effectiveness.PrStats(), scanned={f"{label}/app"})
    assert "| Findings fixed since the previous run | 0 |" in md
    assert "| Previous findings whose feed failed in this run (carried, not counted above) | 1 |" in md


def test_the_later_runs_target_alias_is_applied_to_its_feed_errors() -> None:
    prev, now = Report(target="daily"), Report(target="daily")
    prev.findings += _on("old-name", "a")
    now.feed_errors.append("OSV query for new-name: boom")
    cmp = effectiveness.compare(prev, now, scanned={"old-name"}, aliases={"new-name": "old-name"})
    assert cmp.counts()[effectiveness.NOT_ASSESSED] == 1


def test_a_run_whose_osv_query_failed_is_not_used_as_a_baseline_for_that_target(tmp_path: Path) -> None:
    """fill_baseline: the previous run has a scan record for the host, but its own feed errors say the query failed."""
    from agentteams.vulnscan.report import new_finding_keys

    _run_dir(tmp_path, "2026-01-01", _on("host-a", "a1", "a2"), ("host-a",))
    prev_dir = _run_dir(tmp_path, "2026-01-02", [], ("host-a",))
    rep = effectiveness.load_run(prev_dir)
    rep.feed_errors.append("OSV query for host-a: boom")
    (prev_dir / "summary.json").write_text(json.dumps(rep.to_dict()), encoding="utf-8")
    prev = effectiveness.load_run(prev_dir)
    now = Report(target="daily")
    now.findings += _on("host-a", "a1", "a2")
    assert len(new_finding_keys(now, prev)) == 2                      # without a baseline both read as new
    base, notes = effectiveness.fill_baseline(prev, prev_dir, {"host-a"})
    assert not new_finding_keys(now, base) and any("2026-01-01" in n for n in notes)
