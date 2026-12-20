"""Dedicated regression tests for R1–R4 cross-repository message-agent sandboxing (Invariants I-1 & I-2)."""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path
from typing import Any

import pytest

from agentteams import (
    _coord_auto_spawn,
    _coord_dispatch,
    _coord_fallback_runner,
    _coord_runtime,
    _coord_stale_watchdog,
    _coord_worker_sandbox,
    coord_daemon,
    doctor,
    rank_conformance,
)
from agentteams.cli import enable_coord


# --- R1: Read-only @repo-liaison across templates and rank_conformance ---


def test_r1_repo_liaison_template_and_rank_conformance_are_read_only() -> None:
    tmpl_path = Path(__file__).resolve().parent.parent / "agentteams" / "templates" / "universal" / "repo-liaison.template.md"
    text = tmpl_path.read_text(encoding="utf-8")
    assert "tools: ['read', 'search']" in text
    assert "'edit'" not in text.split("---", 2)[1]
    assert "'execute'" not in text.split("---", 2)[1]
    assert "'agent'" not in text.split("---", 2)[1]
    assert "RETIRED" in text
    assert "repo-liaison" not in rank_conformance.PER_AGENT_OVERRIDES


# --- R2: Fail-closed daemon & stale watchdog delivery (zero CreateConversation) ---


def test_r2_idle_wakeup_and_stale_watchdog_never_call_create_conversation(tmp_path: Path) -> None:
    bus = tmp_path / "bus"
    team_dir = bus / "alpha"
    team_dir.mkdir(parents=True)
    ws = tmp_path / "alpha-repo"
    ws.mkdir()
    (team_dir / "active-session.json").write_text(
        json.dumps({"ls_address": "127.0.0.1:4242", "project_id": "proj-1", "conversation_id": "c1", "last_activity_ts": 100.0}),
        encoding="utf-8",
    )

    called_urls: list[str] = []

    def fake_post(url: str, headers: dict[str, str], payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        called_urls.append(url)
        if url.endswith("/GetConversation"):
            return 200, {"conversation": {"state": {"runState": "RUN_STATE_IDLE"}}}
        raise AssertionError(f"CreateConversation must NEVER be called: {url}")

    res_idle = coord_daemon.dispatch_idle_session_wakeup(
        bus, team="alpha", msg_id="m-1", dry_run=False, http_post=fake_post, now=10_000.0
    )
    assert res_idle["action"] == "idle-wakeup-refused-unsandboxed"
    assert res_idle["woken"] is False

    res_stale = _coord_stale_watchdog.sweep_stale_sessions(
        bus, {"alpha": ws}, dry_run=False, http_post=fake_post, now=25_000.0
    )
    assert res_stale and all(r["action"] == "stale-ping-refused-unsandboxed" and r["pinged"] is False for r in res_stale)
    assert all(not u.endswith("/CreateConversation") for u in called_urls)


# --- R3: Mandatory OS sandbox, preset-only runners, strict env scrubbing ---


def test_r3_runner_refuses_arbitrary_commands_and_scrubs_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="arbitrary commands are refused"):
        _coord_worker_sandbox.resolve_hardened_runner(["/bin/sh", "-c", "id"])
    with pytest.raises(ValueError, match="arbitrary commands are refused"):
        _coord_auto_spawn.resolve_auto_spawn_runner(["python3", "-c", "pass"])

    monkeypatch.setenv("AGENTTEAMS_MANAGEMENT_SIGNING_KEY", "super-secret-hmac")
    monkeypatch.setenv("AGENTTEAMS_DECISION_KEY", "super-secret-ed25519")
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_secret")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-allowed")
    scrubbed = _coord_worker_sandbox.scrub_worker_env(tmp_dir=tmp_path)
    assert scrubbed.get("ANTHROPIC_API_KEY") == "sk-ant-allowed"
    assert scrubbed.get("TMPDIR") == str(tmp_path)
    assert "AGENTTEAMS_MANAGEMENT_SIGNING_KEY" not in scrubbed
    assert "AGENTTEAMS_DECISION_KEY" not in scrubbed
    assert "GITHUB_TOKEN" not in scrubbed


def test_r3_os_sandbox_denies_keys_bus_and_sibling_repos(tmp_path: Path) -> None:
    repos_parent = tmp_path / "repos"
    ws = repos_parent / "target-repo"
    sibling = repos_parent / "sibling-repo"
    bus = tmp_path / "bus"
    keys = tmp_path / "keys"
    tmp_dir = tmp_path / "worker-tmp"
    for d in (ws, sibling, bus, keys, tmp_dir):
        d.mkdir(parents=True)

    argv = _coord_worker_sandbox.build_worker_sandbox_argv(
        ["/bin/sh", "-c", "echo ok"],
        workspace_root=ws,
        tmp_dir=tmp_dir,
        bus_dir=bus,
        keyring_dir=keys,
    )
    if os.uname().sysname == "Darwin":
        assert argv[0].endswith("sandbox-exec")
        profile = argv[2]
        assert str(keys.resolve()) in profile
        assert str(bus.resolve()) in profile
        assert str(sibling.resolve()) in profile
        assert "(deny file-write*)" in profile
    else:
        assert "bwrap" in argv[0]

    # Unsupported platform fails closed
    with pytest.raises(_coord_worker_sandbox.ConfinementError):
        _coord_worker_sandbox.build_worker_sandbox_argv(
            ["/bin/sh", "-c", "echo ok"],
            workspace_root=ws,
            tmp_dir=tmp_dir,
            platform_override="win32",
        )


def test_r3_fallback_runner_worker_deny_includes_keys_and_bus() -> None:
    assert "**/.config/agentteams/keys/**" in _coord_fallback_runner._WORKER_DENY
    assert "**/.agentteams/bus/**" in _coord_fallback_runner._WORKER_DENY


# --- R4: Module-first launchd plist, enable-coord deny merge, doctor check ---


def test_r4_launchd_plist_defaults_hardened_and_inspect_flags_legacy(tmp_path: Path) -> None:
    xml = _coord_runtime.generate_launchd_plist(teams_file=tmp_path / "teams.json", bus_dir=tmp_path / "bus")
    assert "<string>--fallback-runner</string>" in xml
    assert "<string>claude</string>" in xml
    assert "<string>--execute</string>" in xml
    assert "<string>--idle-wakeup</string>" not in xml
    assert "<string>--stale-watchdog</string>" not in xml

    with pytest.raises(ValueError, match="Invariant I-1"):
        _coord_runtime.generate_launchd_plist(idle_wakeup=True)

    legacy_plist = tmp_path / "legacy.plist"
    legacy_plist.write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.agentteams.coord-daemon</string>
  <key>ProgramArguments</key><array>
    <string>/usr/bin/python3</string><string>-m</string><string>agentteams.coord_daemon</string>
    <string>--idle-wakeup</string><string>--execute</string>
  </array>
</dict></plist>
""",
        encoding="utf-8",
    )

    class _FakeCompleted:
        returncode = 0
        stdout = "--idle-wakeup --execute"
        stderr = ""

    inspected = _coord_runtime.inspect_launchd_plist(legacy_plist, run_fn=lambda *a, **k: _FakeCompleted())
    assert inspected["ok"] is False
    assert any("--idle-wakeup" in w for w in inspected["hardening_warnings"])


def test_r4_enable_coord_merges_claude_keyring_bus_denies_and_doctor_verifies(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / ".claude").mkdir(parents=True)
    res = enable_coord._merge_claude_settings_hooks(repo, "alpha", dry_run=False)
    assert res["changed"] is True
    settings = json.loads((repo / ".claude" / "settings.json").read_text(encoding="utf-8"))
    deny = settings["permissions"]["deny"]
    for rule in enable_coord.CLAUDE_COORD_DENY_RULES:
        assert rule in deny

    # Doctor passes cleanly when all rules are present
    lines_ok, fails_ok = doctor._ide_overlays(repo)
    assert fails_ok == 0
    assert not any("keyring/bus permissions.deny" in ln for ln in lines_ok)

    # Removing deny rules triggers doctor warning
    settings["permissions"]["deny"] = []
    (repo / ".claude" / "settings.json").write_text(json.dumps(settings), encoding="utf-8")
    lines_warn, _ = doctor._ide_overlays(repo)
    assert any("keyring/bus permissions.deny" in ln for ln in lines_warn)
