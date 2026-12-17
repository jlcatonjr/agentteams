"""The 1.6 line never starts a headless worker, whatever --fallback-runner says."""

from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path

import pytest

from agentteams import _coord_bus, _coord_fallback_runner, coord_daemon


def test_nothing_resolves_and_a_direct_start_is_refused() -> None:
    for configured in (None, ["auto"], ["claude", "-p"], ["/bin/sh"]):
        assert _coord_fallback_runner.resolve_fallback_runner(configured) is None
    with pytest.raises(RuntimeError, match="disabled"):
        _coord_fallback_runner.spawn_headless_fallback()


def test_the_daemon_ignores_the_flag_and_says_so(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    bus, ws, teams = tmp_path / "bus", tmp_path / "ws", tmp_path / "teams.json"
    ws.mkdir()
    _coord_bus.enqueue_message(bus, sender="beta", recipient="alpha", subject="s", body="b")
    monkeypatch.delenv("ANTIGRAVITY_LS_ADDRESS", raising=False)
    monkeypatch.setattr(coord_daemon, "load_team_roots_file", lambda *_a, **_k: {"alpha": ws})
    teams.write_text("{}")
    now = time.time()
    monkeypatch.setattr(coord_daemon.time, "time", lambda: now + 600)

    def started(*_a: object, **_k: object) -> None:
        raise AssertionError("a process was started")

    monkeypatch.setattr(subprocess, "Popen", started)
    assert coord_daemon.main(["--bus-dir", str(bus), "--team-roots-file", str(teams), "--once", "--execute",
                              "--idle-wakeup", "--stale-watchdog", "--fallback-runner", "auto"]) == 0
    out = capsys.readouterr()
    assert "--fallback-runner is ignored" in out.err
    assert not [r for r in json.loads(out.out)["results"] if str(r.get("action", "")).startswith("fallback")]
    assert len(list((bus / "alpha" / "new").glob("*.json"))) >= 1


def test_writing_a_launchd_job_reports_the_ignored_flag(capsys: pytest.CaptureFixture[str]) -> None:
    assert coord_daemon.main(["--emit-launchd-plist", "--fallback-runner", "auto"]) == 0
    out = capsys.readouterr()
    assert "--fallback-runner is ignored" in out.err and "--fallback-runner" not in out.out
