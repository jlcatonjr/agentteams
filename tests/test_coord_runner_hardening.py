"""``--runner`` starts the fallback runner's supervised worker, and Mode 2B names the directive's signed scope."""

from __future__ import annotations

import contextlib
import json
import os
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Iterator

import pytest

import agentteams._coord_fallback_runner as fr
from agentteams import _coord_bus, _coord_daemon_receiver, _coord_dispatch, _coord_worker_sandbox, coord, coord_daemon
from agentteams.cli import management_directives as md


@pytest.fixture
def site(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[SimpleNamespace]:
    bus, ws = tmp_path / "bus", tmp_path / "ws"
    (ws / "references").mkdir(parents=True)
    (ws / "references" / "authorized-managers.txt").write_text("manager-team\n", encoding="utf-8")
    monkeypatch.setenv(md.MGMT_KEY_ENV, "k9x2m7p4q8r1s6t3u5v0w2y4z8a1b3c5d7e9f0g2")
    claude = tmp_path / "bin" / "claude"
    claude.parent.mkdir()
    claude.write_text("#!/bin/sh\necho answer\n", encoding="utf-8")
    claude.chmod(0o755)
    monkeypatch.setenv("PATH", f"{claude.parent}{os.pathsep}{os.environ['PATH']}")
    jobs: list[dict[str, Any]] = []
    held: list[int] = []
    clock = [time.time() + 60.0]

    def start(job: dict[str, Any], _log: Path, locks: tuple[int, ...], _popen: Any) -> int:
        jobs.append(job)
        held.extend(os.dup(fd) for fd in locks)  # as the real supervisor does, until it ends
        return 4242

    def finish() -> None:
        while held:
            os.close(held.pop())

    def directive(directive_id: str = "dir-1", **over: Any) -> None:
        md.issue_directive(ws, **{**dict(
            manager_team="manager-team", managed_team="alpha", task_scope="draft-weekly-report",
            expires_at="2099-01-01T00:00:00Z", max_uses=2, approver="operator", directive_id=directive_id,
            timestamp="2026-12-05T12:00:00Z"), **over})

    def send(sender: str = "manager-team", **over: Any) -> str:
        kw = {"subject": "s", "body": "write it", "directive_id": "dir-1", **over}
        return _coord_bus.enqueue_message(bus, sender=sender, recipient="alpha", **kw).stem

    def run(**over: Any) -> dict[str, Any]:
        return _coord_dispatch.dispatch_next(
            bus, **{**dict(team="alpha", workspace_root=ws, runner_cmd=["claude"], dry_run=False), **over})

    def poll(**over: Any) -> dict[str, Any] | None:
        clock[0] += 5.0
        rows = coord_daemon.poll_once(bus, {"alpha": ws}, **{**dict(
            grace_seconds=0.0, dry_run=False, runner_cmd=["claude"], now=clock[0]), **over})
        return next((r for r in rows if r.get("action") == "dispatch"), None)

    def ids(bucket: str, team: str = "alpha") -> list[str]:
        return sorted(p.stem for p in (bus / team / bucket).glob("*.json"))

    monkeypatch.setattr(fr, "_start_supervisor", start)
    yield SimpleNamespace(bus=bus, ws=ws, claude=claude, jobs=jobs, finish=finish, directive=directive, send=send,
                          run=run, poll=poll, ids=ids)
    finish()


@pytest.mark.parametrize("require_directive", [True, False])
@pytest.mark.parametrize(("sender", "managed"), [("manager-team", "beta"), ("other-team", "alpha")])
def test_a_foreign_or_relayed_directive_never_runs(
        site: SimpleNamespace, sender: str, managed: str, require_directive: bool) -> None:
    site.directive(managed_team=managed)
    site.send(sender)
    res = site.run(require_directive=require_directive)
    assert res["dispatched"] is False and site.jobs == []
    assert res["reason"] == ("unverified-directive" if require_directive else "runner-refused")


def test_an_unsigned_message_never_runs_even_when_directives_are_not_required(site: SimpleNamespace) -> None:
    msg = site.send(directive_id="")
    res = site.run(require_directive=False)
    assert res["reason"] == "runner-refused" and site.jobs == [] and site.ids("new") == [msg]


def test_the_worker_gets_the_message_and_no_copied_environment(site: SimpleNamespace) -> None:
    site.directive()
    msg = site.send(handoff_id="h1")
    res = site.run()
    assert res["dispatched"] is True and res["pid"] == 4242 and res["message_id"] == msg
    (job,) = site.jobs
    assert job["message"] == {"id": msg, "from": "manager-team", "subject": "s", "body": "write it"}
    assert job["argv"][0] == str(site.claude) and "--max-turns" in job["argv"] and "--restricted" in job["argv"]
    assert "draft-weekly-report" in job["argv"][-1] and "write it" not in " ".join(job["argv"])
    assert "AGENTTEAMS_COORD_" not in json.dumps(job)
    claimed = json.loads((site.bus / "alpha" / "cur" / f"{msg}.json").read_text(encoding="utf-8"))
    assert claimed["lease_seconds"] > fr.WORKER_TIMEOUT_SECONDS


def test_uses_are_reserved_and_shared_with_the_fallback_runner(site: SimpleNamespace) -> None:
    site.directive()
    for _ in range(3):
        site.send()
    assert site.run()["dispatched"] is True
    site.finish()
    assert json.loads((site.bus.parent / fr.WORKER_USES_FILENAME).read_text(encoding="utf-8")) == {"alpha:dir-1": 1}
    assert site.run()["dispatched"] is True
    site.finish()
    res = site.run()
    assert res["reason"] == "runner-refused" and "no uses left" in res["detail"]
    assert len(site.jobs) == 2 and len(site.ids("new")) == 1


def test_one_worker_per_team_and_a_global_cap(site: SimpleNamespace) -> None:
    site.directive()
    site.send()
    site.send()
    with fr._try_lock([site.bus / f"{fr.WORKER_SLOT_PREFIX}0.lock"]):
        assert site.run(max_concurrent=1)["reason"] == "concurrency-cap"
        assert site.run()["dispatched"] is True
    assert site.run()["reason"] == "worker-busy" and len(site.jobs) == 1


def test_the_time_limit_stops_the_runners_worker(
        site: SimpleNamespace, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pid_file = tmp_path / "pid"
    site.claude.write_text(f"#!/bin/sh\nsleep 60 &\necho $! > '{pid_file}'\nwait\n", encoding="utf-8")
    site.directive()
    site.send()
    site.run()
    (job,) = site.jobs

    @contextlib.contextmanager
    def unsandboxed(argv: list[str], **_kw: Any) -> Iterator[tuple[list[str], dict[str, str]]]:
        yield argv, dict(os.environ)  # the OS sandbox has its own tests and cannot nest

    monkeypatch.setattr(_coord_worker_sandbox, "sandboxed_worker_context", unsandboxed)
    monkeypatch.setattr(fr, "WORKER_TIMEOUT_SECONDS", 1.5)
    assert fr._run_worker(job["argv"], job["root"], job["message"]) == ("", "the worker ran longer than 1.5 seconds")
    child, end = int(pid_file.read_text()), time.monotonic() + 10
    while time.monotonic() < end:
        try:
            os.kill(child, 0)
        except ProcessLookupError:
            return
        time.sleep(0.05)
    pytest.fail("the worker's child outlived the time limit")


@pytest.mark.parametrize("cmd", [["codex"], ["claude", "-p"], ["python3", "-c", "pass"], ["/bin/sh"]])
def test_only_the_fallback_presets_are_accepted(
        site: SimpleNamespace, capsys: pytest.CaptureFixture[str], cmd: list[str]) -> None:
    site.directive()
    msg = site.send()
    with pytest.raises(ValueError, match="arbitrary commands are refused"):
        site.run(runner_cmd=cmd)
    assert site.ids("new") == [msg] and site.jobs == []
    for main, argv in ((coord_daemon.main, ["--once", "--runner"]),
                       (coord.main, ["dispatch", "--team", "alpha", "--workspace", str(site.ws), "--runner-cmd"])):
        with pytest.raises(SystemExit):
            main([*argv, *cmd])
        capsys.readouterr()


def test_a_start_that_fails_gives_the_message_back(site: SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*_a: Any) -> int:
        raise OSError("no processes left")

    monkeypatch.setattr(fr, "_start_supervisor", fail)
    site.directive()
    msg = site.send()
    res = site.run()
    assert res["reason"] == "runner-error" and "no processes left" in res["detail"]
    assert site.ids("new") == [msg] and site.ids("cur") == []


def test_a_refused_message_backs_off_and_does_not_block_the_next(site: SimpleNamespace) -> None:
    site.directive(max_uses=1)
    site.directive("dir-2")
    first = site.send(priority="high")
    assert site.poll()["message_id"] == first
    site.finish()
    spent = site.send(priority="high")
    good = site.send(directive_id="dir-2")
    row = site.poll()
    assert row["message_id"] == spent and row["reason"] == "runner-refused"
    row = site.poll()
    assert row["message_id"] == good and row["dispatched"] is True
    assert site.ids("new") == [spent]


def test_the_daemon_passes_its_worker_limit(site: SimpleNamespace) -> None:
    site.directive()
    site.send()
    with fr._try_lock([site.bus / f"{fr.WORKER_SLOT_PREFIX}0.lock"]):
        assert site.poll(fallback_max_concurrent=1)["reason"] == "concurrency-cap"


def test_mode2b_prompt_names_the_signed_scope(site: SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    """Gate 1 nests the directive's fields under ``authority``; the prompt read them one level too high."""
    site.directive()
    msg = site.send()
    env = json.loads((site.bus / "alpha" / "new" / f"{msg}.json").read_text(encoding="utf-8"))
    prompts: list[str] = []

    def provider(_name: str, *, prompt: str, **_kw: Any) -> None:
        prompts.append(prompt)

    monkeypatch.setattr(_coord_daemon_receiver._coord_mode2b, "resolve_mode2b_provider", provider)
    _coord_daemon_receiver.sweep_d2_d3_receiver(
        site.bus, team="alpha", workspace_root=site.ws, envelope=env,
        team_roots={"alpha": site.ws, "manager-team": site.ws}, receiver_mode="operator-gated-handoff",
        receiver_grace_seconds=0.0, worker_provider="auto", age=30.0, dry_run=True, now=time.time(),
        default_http_post=lambda *_a: (0, {}))
    (prompt,) = prompts
    assert "Authorized directive scope: 'draft-weekly-report'." in prompt
