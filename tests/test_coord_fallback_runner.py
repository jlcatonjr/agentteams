"""Unit tests for agentteams._coord_fallback_runner."""

from __future__ import annotations

import json
import os
import stat
import subprocess
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import agentteams._coord_fallback_runner as runner_mod
from agentteams._coord_fallback_runner import (
    DEFAULT_FALLBACK_MAX_CONCURRENT,
    FALLBACK_ACTIVE_FILENAME,
    FALLBACK_LOCK_FILENAME,
    FALLBACK_LOG_FILENAME,
    _EXTRA_BIN_DIRS,
    _pid_is_alive,
    resolve_fallback_runner,
    spawn_headless_fallback,
)


def _make_executable(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    path.chmod(0o755)
    return path


class _FakePopen:
    def __init__(self, pid: int = 42424) -> None:
        self.pid = pid
        self.calls: list[tuple[list[str], dict[str, Any]]] = []

    def __call__(self, argv: list[str], **kwargs: Any) -> SimpleNamespace:
        self.calls.append((list(argv), dict(kwargs)))
        return SimpleNamespace(pid=self.pid)


def test_exports_and_constants() -> None:
    assert DEFAULT_FALLBACK_MAX_CONCURRENT == 2
    assert FALLBACK_LOCK_FILENAME == ".fallback-worker.lock"
    assert FALLBACK_ACTIVE_FILENAME == ".fallback-active.json"
    assert FALLBACK_LOG_FILENAME == "fallback-runner.log"
    assert _EXTRA_BIN_DIRS == ("~/.local/bin", "/opt/homebrew/bin", "/usr/local/bin")
    for name in ("resolve_fallback_runner", "_pid_is_alive", "spawn_headless_fallback"):
        assert name in runner_mod.__all__


def test_resolve_fallback_runner_none_and_empty() -> None:
    assert resolve_fallback_runner(None) is None
    assert resolve_fallback_runner([]) is None
    assert resolve_fallback_runner(["   "]) is None


def test_resolve_fallback_runner_auto_prefers_claude_then_codex(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bin_dir = tmp_path / "bin"
    claude = _make_executable(bin_dir / "claude")
    codex = _make_executable(bin_dir / "codex")
    monkeypatch.setenv("PATH", "")

    expected_claude = [str(claude), "-p", "--allowedTools", runner_mod.CLAUDE_COORD_ALLOWED_TOOLS, "--"]
    assert resolve_fallback_runner(["auto"], extra_bin_dirs=(str(bin_dir),)) == expected_claude
    assert resolve_fallback_runner(["AUTO"], extra_bin_dirs=(str(bin_dir),)) == expected_claude
    assert "Bash" not in runner_mod.CLAUDE_COORD_ALLOWED_TOOLS
    assert "Write" not in runner_mod.CLAUDE_COORD_ALLOWED_TOOLS

    claude.unlink()
    assert resolve_fallback_runner(["auto"], extra_bin_dirs=(str(bin_dir),)) == [str(codex), "exec"]

    codex.unlink()
    assert resolve_fallback_runner(["auto"], extra_bin_dirs=(str(bin_dir),)) is None


def test_resolve_fallback_runner_explicit_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bin_dir = tmp_path / "custom-bin"
    tool = _make_executable(bin_dir / "my-runner")
    monkeypatch.setenv("PATH", "")

    assert resolve_fallback_runner(
        ["my-runner", "--quiet"], extra_bin_dirs=(str(bin_dir),)
    ) == [str(tool), "--quiet"]
    assert resolve_fallback_runner(
        [str(tool), "--flag"], extra_bin_dirs=()
    ) == [str(tool), "--flag"]
    assert resolve_fallback_runner(["missing-bin"], extra_bin_dirs=(str(bin_dir),)) is None

    non_exec = tmp_path / "not-exec"
    non_exec.write_text("hi", encoding="utf-8")
    non_exec.chmod(0o644)
    assert resolve_fallback_runner([str(non_exec)], extra_bin_dirs=()) is None


@pytest.mark.parametrize(
    "flag",
    [
        "--dangerously-skip-permissions",
        "--allow-dangerously-skip-permissions",
        "--dangerously-skip-permissions=true",
    ],
)
def test_forbidden_flags_rejected(flag: str, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="forbidden"):
        resolve_fallback_runner(["claude", flag])

    bus_dir = tmp_path / "bus"
    ws = tmp_path / "ws"
    ws.mkdir()
    with pytest.raises(ValueError, match="forbidden"):
        spawn_headless_fallback(
            bus_dir,
            team="alpha",
            workspace_root=ws,
            msg_id="m1",
            prompt="handle message",
            runner_cmd=["/bin/echo", flag],
            dry_run=True,
        )


def test_pid_is_alive_cases(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _pid_is_alive(0) is False
    assert _pid_is_alive(-5) is False
    assert _pid_is_alive(True) is False
    assert _pid_is_alive(os.getpid()) is True

    def raise_lookup(_pid: int, _sig: int) -> None:
        raise ProcessLookupError()

    monkeypatch.setattr(os, "kill", raise_lookup)
    assert _pid_is_alive(99999) is False

    def raise_perm(_pid: int, _sig: int) -> None:
        raise PermissionError()

    monkeypatch.setattr(os, "kill", raise_perm)
    assert _pid_is_alive(1) is True


def test_spawn_validation_errors(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    ws = tmp_path / "ws"
    ws.mkdir()

    with pytest.raises(ValueError, match="workspace_root"):
        spawn_headless_fallback(
            bus_dir,
            team="alpha",
            workspace_root=tmp_path / "missing",
            msg_id="m1",
            prompt="hello",
            runner_cmd=["/bin/echo"],
        )

    with pytest.raises(ValueError, match="runner_cmd"):
        spawn_headless_fallback(
            bus_dir,
            team="alpha",
            workspace_root=ws,
            msg_id="m1",
            prompt="hello",
            runner_cmd=[],
        )

    with pytest.raises(ValueError, match="prompt"):
        spawn_headless_fallback(
            bus_dir,
            team="alpha",
            workspace_root=ws,
            msg_id="m1",
            prompt="   ",
            runner_cmd=["/bin/echo"],
        )

    with pytest.raises(ValueError, match="team"):
        spawn_headless_fallback(
            bus_dir,
            team="../escape",
            workspace_root=ws,
            msg_id="m1",
            prompt="hello",
            runner_cmd=["/bin/echo"],
        )


@pytest.mark.parametrize("target", ["bus_dir", "team_dir", "workspace_root", "lock", "active", "log"])
def test_spawn_rejects_symlinks(tmp_path: Path, target: str) -> None:
    real_dir = tmp_path / "real-dir"
    real_dir.mkdir()
    real_file = tmp_path / "real-file"
    real_file.write_text("{}", encoding="utf-8")

    bus_dir = tmp_path / "bus"
    ws = tmp_path / "ws"

    if target == "bus_dir":
        bus_dir.symlink_to(real_dir)
        ws.mkdir()
    elif target == "workspace_root":
        bus_dir.mkdir()
        ws.symlink_to(real_dir)
    else:
        bus_dir.mkdir()
        ws.mkdir()
        team_dir = bus_dir / "alpha"
        if target == "team_dir":
            team_dir.symlink_to(real_dir)
        else:
            team_dir.mkdir()
            if target == "lock":
                (team_dir / FALLBACK_LOCK_FILENAME).symlink_to(real_file)
            elif target == "active":
                (bus_dir / FALLBACK_ACTIVE_FILENAME).symlink_to(real_file)
            elif target == "log":
                (team_dir / FALLBACK_LOG_FILENAME).symlink_to(real_file)

    with pytest.raises(OSError):
        spawn_headless_fallback(
            bus_dir,
            team="alpha",
            workspace_root=ws,
            msg_id="m1",
            prompt="hello",
            runner_cmd=["/bin/echo"],
            dry_run=False,
            popen_fn=_FakePopen(),
        )


def test_spawn_dry_run_does_not_touch_disk_or_spawn(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    ws = tmp_path / "ws"
    ws.mkdir()
    fake = _FakePopen()

    res = spawn_headless_fallback(
        bus_dir,
        team="alpha",
        workspace_root=ws,
        msg_id="msg-1",
        prompt="check inbox",
        runner_cmd=["/usr/local/bin/claude", "-p"],
        dry_run=True,
        popen_fn=fake,
    )

    assert res == {
        "team": "alpha",
        "action": "fallback-wakeup",
        "message_id": "msg-1",
        "woken": False,
        "dry_run": True,
        "runner": "/usr/local/bin/claude",
        "cwd": str(ws),
        "prompt": "check inbox",
    }
    assert fake.calls == []
    assert not (bus_dir / "alpha" / FALLBACK_LOCK_FILENAME).exists()
    assert not (bus_dir / FALLBACK_ACTIVE_FILENAME).exists()
    assert not (bus_dir / "alpha" / FALLBACK_LOG_FILENAME).exists()


def test_spawn_live_records_state_env_and_log(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bus_dir = tmp_path / "bus"
    ws = tmp_path / "ws"
    ws.mkdir()
    monkeypatch.setenv("PATH", "/usr/bin:/bin")
    fake = _FakePopen(pid=51515)

    res = spawn_headless_fallback(
        bus_dir,
        team="alpha",
        workspace_root=ws,
        msg_id="msg-42",
        prompt="process coord msg-42",
        runner_cmd=["/opt/homebrew/bin/claude", "-p"],
        to_agent="reviewer",
        dry_run=False,
        popen_fn=fake,
        now=1700000000.5,
    )

    log_path = bus_dir / "alpha" / FALLBACK_LOG_FILENAME
    lock_path = bus_dir / "alpha" / FALLBACK_LOCK_FILENAME
    active_path = bus_dir / FALLBACK_ACTIVE_FILENAME

    assert res == {
        "team": "alpha",
        "action": "fallback-wakeup",
        "message_id": "msg-42",
        "woken": True,
        "pid": 51515,
        "runner": "/opt/homebrew/bin/claude",
        "cwd": str(ws),
        "log_path": str(log_path),
        "prompt": "process coord msg-42",
    }

    assert len(fake.calls) == 1
    argv, kwargs = fake.calls[0]
    assert argv == ["/opt/homebrew/bin/claude", "-p", "process coord msg-42"]
    assert "shell" not in kwargs
    assert kwargs["cwd"] == str(ws)
    assert kwargs["stdin"] == subprocess.DEVNULL
    assert kwargs["stderr"] == subprocess.STDOUT
    assert kwargs["start_new_session"] is True

    env = kwargs["env"]
    assert env["AGENTTEAMS_TEAM"] == "alpha"
    assert env["AGENTTEAMS_AGENT_ID"] == "reviewer"
    assert env["AGENTTEAMS_FALLBACK_MSG_ID"] == "msg-42"
    path_parts = env["PATH"].split(os.pathsep)
    assert path_parts[:3] == [
        os.path.expanduser("~/.local/bin"),
        "/opt/homebrew/bin",
        "/usr/local/bin",
    ]
    assert path_parts[3:] == ["/usr/bin", "/bin"]

    for state_file in (log_path, lock_path, active_path):
        assert stat.S_IMODE(state_file.stat().st_mode) == 0o600

    log_text = log_path.read_text(encoding="utf-8")
    assert "[1700000000.500] fallback-wakeup msg_id=msg-42 runner=/opt/homebrew/bin/claude" in log_text

    lock_data = json.loads(lock_path.read_text(encoding="utf-8"))
    assert lock_data == {
        "pid": 51515,
        "team": "alpha",
        "msg_id": "msg-42",
        "started_at": 1700000000.5,
    }
    active_data = json.loads(active_path.read_text(encoding="utf-8"))
    assert active_data == {"alpha": lock_data}


def test_spawn_default_agent_id_is_orchestrator(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    ws = tmp_path / "ws"
    ws.mkdir()
    fake = _FakePopen(pid=60001)

    spawn_headless_fallback(
        bus_dir,
        team="alpha",
        workspace_root=ws,
        msg_id="m1",
        prompt="wake",
        runner_cmd=["/bin/echo"],
        to_agent="   ",
        dry_run=False,
        popen_fn=fake,
    )
    assert fake.calls[0][1]["env"]["AGENTTEAMS_AGENT_ID"] == "orchestrator"


def test_spawn_single_flight_lock_busy_and_stale_recovery(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bus_dir = tmp_path / "bus"
    team_dir = bus_dir / "alpha"
    team_dir.mkdir(parents=True)
    ws = tmp_path / "ws"
    ws.mkdir()

    lock_path = team_dir / FALLBACK_LOCK_FILENAME
    lock_path.write_text(json.dumps({"pid": 1111, "team": "alpha"}), encoding="utf-8")

    monkeypatch.setattr(runner_mod, "_pid_is_alive", lambda pid: pid == 1111)
    fake = _FakePopen(pid=2222)

    busy = spawn_headless_fallback(
        bus_dir,
        team="alpha",
        workspace_root=ws,
        msg_id="m2",
        prompt="wake",
        runner_cmd=["/bin/echo"],
        dry_run=False,
        popen_fn=fake,
    )
    assert busy == {
        "team": "alpha",
        "action": "fallback-worker-busy",
        "message_id": "m2",
        "woken": False,
        "pid": 1111,
    }
    assert fake.calls == []

    # Once PID 1111 dies, spawn succeeds and overwrites the lock.
    monkeypatch.setattr(runner_mod, "_pid_is_alive", lambda _pid: False)
    res = spawn_headless_fallback(
        bus_dir,
        team="alpha",
        workspace_root=ws,
        msg_id="m2",
        prompt="wake",
        runner_cmd=["/bin/echo"],
        dry_run=False,
        popen_fn=fake,
    )
    assert res["woken"] is True
    assert res["pid"] == 2222
    assert json.loads(lock_path.read_text(encoding="utf-8"))["pid"] == 2222


def test_spawn_global_concurrency_cap_and_dead_pid_pruning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bus_dir = tmp_path / "bus"
    bus_dir.mkdir()
    ws = tmp_path / "ws"
    ws.mkdir()

    active_path = bus_dir / FALLBACK_ACTIVE_FILENAME
    active_path.write_text(
        json.dumps(
            {
                "beta": {"pid": 3001, "team": "beta", "msg_id": "b1", "started_at": 1.0},
                "gamma": {"pid": 3002, "team": "gamma", "msg_id": "g1", "started_at": 2.0},
                "stale": {"pid": 3999, "team": "stale", "msg_id": "s1", "started_at": 0.5},
            }
        ),
        encoding="utf-8",
    )

    alive_pids = {3001, 3002}
    monkeypatch.setattr(runner_mod, "_pid_is_alive", lambda pid: pid in alive_pids)
    fake = _FakePopen(pid=4001)

    capped = spawn_headless_fallback(
        bus_dir,
        team="alpha",
        workspace_root=ws,
        msg_id="m3",
        prompt="wake",
        runner_cmd=["/bin/echo"],
        dry_run=False,
        max_concurrent=2,
        popen_fn=fake,
    )
    assert capped == {
        "team": "alpha",
        "action": "fallback-concurrency-cap",
        "message_id": "m3",
        "woken": False,
        "active_count": 2,
        "max_concurrent": 2,
    }
    assert fake.calls == []

    # One worker exits -> alive count drops to 1 (< 2) -> spawn succeeds and prunes dead entries.
    alive_pids.remove(3002)
    res = spawn_headless_fallback(
        bus_dir,
        team="alpha",
        workspace_root=ws,
        msg_id="m3",
        prompt="wake",
        runner_cmd=["/bin/echo"],
        dry_run=False,
        max_concurrent=2,
        popen_fn=fake,
    )
    assert res["woken"] is True
    assert res["pid"] == 4001
    updated_active = json.loads(active_path.read_text(encoding="utf-8"))
    assert set(updated_active.keys()) == {"beta", "alpha"}
