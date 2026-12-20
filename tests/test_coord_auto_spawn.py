"""Tests for fail-closed management-to-subordinate automatic agent spawn."""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path
from typing import Any

import pytest

from agentteams import _coord_auto_spawn, _coord_bus, coord_daemon


class _FakeProc:
    def __init__(self, pid: int = 424242) -> None:
        self.pid = pid


def _make_repo(
    root: Path,
    *,
    team_id: str,
    is_management_repo: bool = False,
    authorized_managers: list[str] | None = None,
    use_authority_json: bool = False,
    authorized_managers_txt: list[str] | None = None,
) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    brief: dict[str, Any] = {"team_id": team_id}
    if is_management_repo and not use_authority_json:
        brief["is_management_repo"] = True
    if authorized_managers is not None and not use_authority_json:
        brief["authorized_managers"] = authorized_managers
    (root / "brief.json").write_text(json.dumps(brief) + "\n", encoding="utf-8")

    if use_authority_json:
        refs = root / "references"
        refs.mkdir(parents=True, exist_ok=True)
        auth_payload = {
            "is_management_repo": is_management_repo,
            "authorized_managers": list(authorized_managers or []),
        }
        (refs / "management-authority.json").write_text(json.dumps(auth_payload) + "\n", encoding="utf-8")

    if authorized_managers_txt is not None:
        refs = root / "references"
        refs.mkdir(parents=True, exist_ok=True)
        (refs / "authorized-managers.txt").write_text(
            "# Authorized managers\n" + "\n".join(authorized_managers_txt) + "\n",
            encoding="utf-8",
        )
    return root


def _make_fake_cli(tmp_path: Path, name: str = "fake-claude") -> Path:
    cli = tmp_path / name
    cli.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    cli.chmod(0o755)
    return cli


def test_verify_management_subordinate_authorized_via_brief(tmp_path: Path) -> None:
    mgmt = _make_repo(tmp_path / "infra", team_id="infrastructure-management", is_management_repo=True)
    sub = _make_repo(tmp_path / "math", team_id="mathagents", authorized_managers=["infrastructure-management"])
    res = _coord_auto_spawn.verify_management_subordinate(
        "infrastructure-management",
        "mathagents",
        {"infrastructure-management": mgmt, "mathagents": sub},
    )
    assert res["authorized"] is True
    assert res["sender_source"] == "brief.json"
    assert res["receiver_source"] == "brief.json"


def test_verify_management_subordinate_authorized_via_authority_json_and_txt(tmp_path: Path) -> None:
    mgmt = _make_repo(
        tmp_path / "infra",
        team_id="infrastructure-management",
        is_management_repo=True,
        use_authority_json=True,
    )
    sub = _make_repo(
        tmp_path / "math",
        team_id="mathagents",
        authorized_managers_txt=["@Infrastructure-Management"],
    )
    res = _coord_auto_spawn.verify_management_subordinate(
        "infrastructure-management",
        "mathagents",
        {"infrastructure-management": mgmt, "mathagents": sub},
    )
    assert res["authorized"] is True
    assert res["sender_source"] == "references/management-authority.json"
    assert res["receiver_source"] == "references/authorized-managers.txt"


def test_verify_authorized_managers_txt_takes_precedence_over_brief(tmp_path: Path) -> None:
    mgmt = _make_repo(tmp_path / "infra", team_id="infrastructure-management", is_management_repo=True)
    sub = _make_repo(
        tmp_path / "math",
        team_id="mathagents",
        authorized_managers=["infrastructure-management"],
        authorized_managers_txt=["collector-management"],
    )
    res = _coord_auto_spawn.verify_management_subordinate(
        "infrastructure-management",
        "mathagents",
        {"infrastructure-management": mgmt, "mathagents": sub},
    )
    assert res["authorized"] is False
    assert res["receiver_source"] == "references/authorized-managers.txt"


def test_verify_rejects_non_management_sender(tmp_path: Path) -> None:
    peer = _make_repo(tmp_path / "peer", team_id="agentteams", is_management_repo=False)
    sub = _make_repo(tmp_path / "math", team_id="mathagents", authorized_managers=["agentteams"])
    res = _coord_auto_spawn.verify_management_subordinate(
        "agentteams",
        "mathagents",
        {"agentteams": peer, "mathagents": sub},
    )
    assert res["authorized"] is False
    assert "not declared as a management repository" in res["reason"]


def test_verify_rejects_non_subordinate_receiver(tmp_path: Path) -> None:
    mgmt = _make_repo(tmp_path / "infra", team_id="infrastructure-management", is_management_repo=True)
    other = _make_repo(tmp_path / "portal", team_id="portal")
    res = _coord_auto_spawn.verify_management_subordinate(
        "infrastructure-management",
        "portal",
        {"infrastructure-management": mgmt, "portal": other},
    )
    assert res["authorized"] is False
    assert "does not list" in res["reason"]


def test_verify_rejects_self_spawn_and_symlinks(tmp_path: Path) -> None:
    mgmt = _make_repo(
        tmp_path / "infra",
        team_id="infrastructure-management",
        is_management_repo=True,
        authorized_managers=["infrastructure-management"],
    )
    res_self = _coord_auto_spawn.verify_management_subordinate(
        "infrastructure-management",
        "infrastructure-management",
        {"infrastructure-management": mgmt},
    )
    assert res_self["authorized"] is False
    assert "self-spawn" in res_self["reason"]

    sub_real = _make_repo(tmp_path / "sub_real", team_id="mathagents", authorized_managers=["infrastructure-management"])
    sub_link = tmp_path / "sub_link"
    sub_link.symlink_to(sub_real)
    res_sym = _coord_auto_spawn.verify_management_subordinate(
        "infrastructure-management",
        "mathagents",
        {"infrastructure-management": mgmt, "mathagents": sub_link},
    )
    assert res_sym["authorized"] is False


def test_resolve_auto_spawn_runner_rejects_forbidden_flags_and_finds_auto(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(ValueError, match="forbidden auto-spawn runner flag"):
        _coord_auto_spawn.resolve_auto_spawn_runner(["claude", "--dangerously-skip-permissions"])

    with pytest.raises(ValueError, match="arbitrary commands are refused"):
        _coord_auto_spawn.resolve_auto_spawn_runner(["/usr/bin/env", "sh"])

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake_claude = _make_fake_cli(bin_dir, "claude")
    monkeypatch.setenv("PATH", str(bin_dir))
    resolved = _coord_auto_spawn.resolve_auto_spawn_runner(["auto"], extra_bin_dirs=())
    assert resolved is not None
    assert resolved[0] == str(fake_claude)
    assert "-p" in resolved
    assert "--restricted" in resolved
    assert "--strict-mcp-config" in resolved
    assert "--disallowedTools" in resolved
    assert resolved[-1] == "--"


def test_spawn_subordinate_agent_env_hardening_locks_and_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bus = tmp_path / "bus"
    ws = tmp_path / "mathAgents"
    ws.mkdir()
    fake_cli = _make_fake_cli(tmp_path)

    monkeypatch.setenv("CLAUDECODE", "1")
    monkeypatch.setenv("ANTIGRAVITY_LS_ADDRESS", "localhost:9999")
    monkeypatch.setenv("ANTIGRAVITY_CSRF_TOKEN", "secret-csrf")

    spawned: list[dict[str, Any]] = []

    def fake_popen(argv: list[str], **kwargs: Any) -> _FakeProc:
        spawned.append({"argv": argv, "cwd": kwargs.get("cwd"), "env": kwargs.get("env")})
        return _FakeProc(pid=os.getpid())  # alive PID for lock/cap tests

    r1 = _coord_auto_spawn.spawn_subordinate_agent(
        bus,
        team="mathagents",
        sender="infrastructure-management",
        workspace_root=ws,
        msg_id="msg-1",
        prompt="Pending unclaimed agentteams-coord message msg-1 for mathagents. Inspect via coord_inbox / coord_claim.",
        runner_cmd=[str(fake_cli), "-p"],
        to_agent="orchestrator",
        max_concurrent=1,
        popen_fn=fake_popen,
        now=1000.0,
    )
    assert r1["woken"] is True
    assert r1["action"] == "auto-spawn-wakeup"
    assert len(spawned) == 1
    child_env = spawned[0]["env"]
    assert "CLAUDECODE" not in child_env
    assert "ANTIGRAVITY_LS_ADDRESS" not in child_env
    assert "ANTIGRAVITY_CSRF_TOKEN" not in child_env
    assert child_env["AGENTTEAMS_COORD_AUTO_SPAWN"] == "1"
    assert child_env["AGENTTEAMS_COORD_TEAM"] == "mathagents"
    assert child_env["AGENTTEAMS_COORD_SENDER"] == "infrastructure-management"
    log_path = Path(r1["log_path"])
    assert log_path.is_file()
    if os.name == "posix":
        assert stat.S_IMODE(log_path.stat().st_mode) == 0o600

    # Same team while PID alive -> worker busy
    r_busy = _coord_auto_spawn.spawn_subordinate_agent(
        bus,
        team="mathagents",
        sender="infrastructure-management",
        workspace_root=ws,
        msg_id="msg-2",
        prompt="Pending unclaimed agentteams-coord message msg-2 for mathagents. Inspect via coord_inbox / coord_claim.",
        runner_cmd=[str(fake_cli), "-p"],
        max_concurrent=1,
        popen_fn=fake_popen,
        now=1005.0,
    )
    assert r_busy["woken"] is False
    assert r_busy["action"] == "auto-spawn-worker-busy"

    # Different team while global cap=1 is full -> concurrency cap
    ws2 = tmp_path / "baseAgent"
    ws2.mkdir()
    r_cap = _coord_auto_spawn.spawn_subordinate_agent(
        bus,
        team="baseagent",
        sender="infrastructure-management",
        workspace_root=ws2,
        msg_id="msg-3",
        prompt="Pending unclaimed agentteams-coord message msg-3 for baseagent. Inspect via coord_inbox / coord_claim.",
        runner_cmd=[str(fake_cli), "-p"],
        max_concurrent=1,
        popen_fn=fake_popen,
        now=1006.0,
    )
    assert r_cap["woken"] is False
    assert r_cap["action"] == "auto-spawn-concurrency-cap"


def test_poll_once_management_to_subordinate_auto_spawns_when_unregistered(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ANTIGRAVITY_LS_ADDRESS", raising=False)
    bus = tmp_path / "bus"
    mgmt = _make_repo(tmp_path / "infra", team_id="infrastructure-management", is_management_repo=True)
    sub = _make_repo(tmp_path / "math", team_id="mathagents", authorized_managers=["infrastructure-management"])
    fake_cli = _make_fake_cli(tmp_path)

    msg_path = _coord_bus.enqueue_message(
        bus,
        sender="infrastructure-management",
        recipient="mathagents",
        subject="SECRET SUBJECT NEVER INLINED",
        body="SECRET BODY NEVER INLINED",
        to_agent="orchestrator",
    )
    mtime = msg_path.stat().st_mtime
    spawned: list[dict[str, Any]] = []

    def fake_popen(argv: list[str], **kwargs: Any) -> _FakeProc:
        spawned.append({"argv": argv, "cwd": kwargs.get("cwd")})
        return _FakeProc(pid=888881)

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    _make_fake_cli(bin_dir, "claude")
    monkeypatch.setenv("PATH", str(bin_dir) + os.pathsep + os.environ.get("PATH", ""))
    results = coord_daemon.poll_once(
        bus,
        {"infrastructure-management": mgmt, "mathagents": sub},
        grace_seconds=0.0,
        dry_run=False,
        idle_wakeup=True,
        auto_spawn_runner=["claude"],
        auto_spawn_popen=fake_popen,
        now=mtime + 60.0,
    )
    (row,) = [r for r in results if r.get("message_id")]
    assert row["action"] == "auto-spawn-wakeup"
    assert row["woken"] is True
    assert row["cwd"] == str(sub)
    assert "SECRET SUBJECT" not in row["prompt"]
    assert "SECRET BODY" not in row["prompt"]
    assert len(spawned) == 1
    assert spawned[0]["cwd"] == str(sub)


def test_poll_once_unanchored_project_id_auto_spawns_instead_of_misrouting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ANTIGRAVITY_LS_ADDRESS", raising=False)
    bus = tmp_path / "bus"
    mgmt = _make_repo(tmp_path / "infra", team_id="infrastructure-management", is_management_repo=True)
    sub = _make_repo(tmp_path / "math", team_id="mathagents", authorized_managers=["infrastructure-management"])
    fake_cli = _make_fake_cli(tmp_path)

    (bus / "mathagents").mkdir(parents=True)
    (bus / "mathagents" / "active-session.json").write_text(
        json.dumps({"conversation_id": "conv-old", "ls_address": "localhost:55555", "project_id": ""}),
        encoding="utf-8",
    )
    msg_path = _coord_bus.enqueue_message(
        bus,
        sender="infrastructure-management",
        recipient="mathagents",
        subject="Check status",
        body="Report status.",
        to_agent="orchestrator",
    )
    mtime = msg_path.stat().st_mtime

    http_calls: list[str] = []

    def fake_post(url: str, headers: dict[str, str], payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        http_calls.append(url)
        if url.endswith("/GetConversation"):
            return 200, {"conversation": {"state": {"runState": "RUN_STATE_IDLE"}}}
        raise AssertionError("CreateConversation must not be called without project_id")

    spawned: list[dict[str, Any]] = []

    def fake_popen(argv: list[str], **kwargs: Any) -> _FakeProc:
        spawned.append({"argv": argv, "cwd": kwargs.get("cwd")})
        return _FakeProc(pid=888882)

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    _make_fake_cli(bin_dir, "claude")
    monkeypatch.setenv("PATH", str(bin_dir) + os.pathsep + os.environ.get("PATH", ""))
    results = coord_daemon.poll_once(
        bus,
        {"infrastructure-management": mgmt, "mathagents": sub},
        grace_seconds=0.0,
        dry_run=False,
        idle_wakeup=True,
        wakeup_http_post=fake_post,
        auto_spawn_runner=["claude"],
        auto_spawn_popen=fake_popen,
        now=mtime + 60.0,
    )
    (row,) = [r for r in results if r.get("message_id")]
    assert row["action"] == "auto-spawn-wakeup"
    assert row["woken"] is True
    assert "Invariant I-1" in row["spawn_trigger"]
    assert len(spawned) == 1
    assert all(not u.endswith("/CreateConversation") for u in http_calls)


def test_poll_once_denies_auto_spawn_for_non_management_or_non_subordinate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ANTIGRAVITY_LS_ADDRESS", raising=False)
    bus = tmp_path / "bus"
    mgmt = _make_repo(tmp_path / "infra", team_id="infrastructure-management", is_management_repo=True)
    peer = _make_repo(tmp_path / "agentteams", team_id="agentteams", is_management_repo=False)
    sub = _make_repo(tmp_path / "math", team_id="mathagents", authorized_managers=["infrastructure-management"])
    unmanaged = _make_repo(tmp_path / "portal", team_id="portal")
    fake_cli = _make_fake_cli(tmp_path)

    m1 = _coord_bus.enqueue_message(bus, sender="agentteams", recipient="mathagents", subject="s", body="b")
    m2 = _coord_bus.enqueue_message(bus, sender="infrastructure-management", recipient="portal", subject="s", body="b")
    mtime = max(m1.stat().st_mtime, m2.stat().st_mtime)

    def must_not_spawn(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("auto-spawn should not be invoked for unauthorized pairs")

    results = coord_daemon.poll_once(
        bus,
        {
            "infrastructure-management": mgmt,
            "agentteams": peer,
            "mathagents": sub,
            "portal": unmanaged,
        },
        grace_seconds=0.0,
        dry_run=False,
        idle_wakeup=True,
        auto_spawn_runner=[str(fake_cli), "-p"],
        auto_spawn_popen=must_not_spawn,
        now=mtime + 60.0,
    )
    by_team = {r["team"]: r for r in results if r.get("message_id")}
    assert by_team["mathagents"]["action"] == "auto-spawn-denied"
    assert by_team["mathagents"]["woken"] is False
    assert by_team["portal"]["action"] == "auto-spawn-denied"
    assert by_team["portal"]["woken"] is False


def test_generate_launchd_plist_includes_auto_spawn_runner(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Invariant I-1"):
        coord_daemon.generate_launchd_plist(
            teams_file=tmp_path / "teams.json",
            bus_dir=tmp_path / "bus",
            idle_wakeup=True,
            auto_spawn_runner=["auto"],
            execute=True,
        )
    xml = coord_daemon.generate_launchd_plist(
        teams_file=tmp_path / "teams.json",
        bus_dir=tmp_path / "bus",
        auto_spawn_runner=["auto"],
        execute=True,
    )
    assert "<string>--auto-spawn-runner</string>" in xml
    assert "<string>auto</string>" in xml
    assert "<string>--idle-wakeup</string>" not in xml


def test_runner_quota_failover_switches_claude_to_codex(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bus = tmp_path / "bus"
    team_dir = bus / "vk-services-local"
    team_dir.mkdir(parents=True)
    log_path = team_dir / _coord_auto_spawn.AUTO_SPAWN_LOG_FILENAME
    log_path.write_text(
        "[1000.000] auto-spawn-wakeup sender=collector-management team=vk-services-local "
        "msg_id=m1 runner=/usr/local/bin/claude\n"
        "You've hit your weekly limit · resets tomorrow\n",
        encoding="utf-8",
    )
    now = log_path.stat().st_mtime + 10.0
    cooled = _coord_auto_spawn.detect_cooled_down_runners(bus, now=now)
    assert "claude" in cooled

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    _make_fake_cli(bin_dir, "claude")
    fake_codex = _make_fake_cli(bin_dir, "codex")
    monkeypatch.setenv("PATH", str(bin_dir))
    resolved = _coord_auto_spawn.resolve_auto_spawn_runner(["auto"], extra_bin_dirs=(), skip_runners=cooled)
    assert resolved is not None
    assert resolved[0] == str(fake_codex)
    assert resolved[1:4] == ["exec", "--sandbox", "read-only"]
    assert not any("coord_claim" in tok for tok in resolved)
