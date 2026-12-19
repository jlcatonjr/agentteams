"""Tests for agentteams._coord_stale_watchdog (3-hour staleness, 5-minute sweep, all providers, clock reset)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from agentteams import _coord_bus, _coord_stale_watchdog, _coord_threads, coord_daemon


def test_stale_watchdog_3h_threshold_and_clock_reset_antigravity(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    team_root = tmp_path / "repo-a"
    team_root.mkdir()
    team_dir = bus_dir / "team-a"
    team_dir.mkdir(parents=True)
    (team_dir / "active-session.json").write_text(
        json.dumps({"ls_address": "127.0.0.1:4242", "project_id": "p1", "conversation_id": "conv-1", "last_activity_ts": 10_000.0}),
        encoding="utf-8",
    )
    _coord_threads.register_thread_session(
        bus_dir,
        team="team-a",
        thread_key="t-stale",
        conversation_id="conv-1",
        to_agent="orchestrator",
        initial_msg_id="m1",
        now=10_000.0,
    )

    calls: list[tuple[str, dict[str, Any]]] = []

    def fake_post(url: str, headers: dict[str, str], payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        calls.append((url, payload))
        if url.endswith("/GetConversation"):
            return 200, {"conversation": {"state": {"runState": "RUN_STATE_IDLE"}}}
        return 200, {"conversation": {"id": "conv-ping-1"}}

    # 2h 59m later -> NOT stale
    res_early = _coord_stale_watchdog.sweep_stale_sessions(
        bus_dir, {"team-a": team_root}, dry_run=False, http_post=fake_post, now=10_000.0 + 10_740.0
    )
    assert res_early == []
    assert calls == []

    # Exactly 3h later -> STALE and pinged with 4-step prompt
    t_ping = 10_000.0 + 10_800.0
    res_stale = _coord_stale_watchdog.sweep_stale_sessions(
        bus_dir, {"team-a": team_root}, dry_run=False, http_post=fake_post, now=t_ping
    )
    assert len(res_stale) >= 1
    assert all(r["pinged"] is True for r in res_stale)
    create_calls = [p for url, p in calls if url.endswith("/CreateConversation")]
    assert len(create_calls) >= 1
    prompt_text = create_calls[0]["prompt"][0]["text"]
    assert "1)" in prompt_text and "2)" in prompt_text and "3)" in prompt_text and "4)" in prompt_text

    # 5 minutes after ping -> clock was reset, so NOT stale
    calls.clear()
    res_after = _coord_stale_watchdog.sweep_stale_sessions(
        bus_dir, {"team-a": team_root}, dry_run=False, http_post=fake_post, now=t_ping + 300.0
    )
    assert res_after == []
    assert calls == []

    # Another full 3h after ping -> stale again
    res_again = _coord_stale_watchdog.sweep_stale_sessions(
        bus_dir, {"team-a": team_root}, dry_run=False, http_post=fake_post, now=t_ping + 10_800.0
    )
    assert len(res_again) >= 1
    assert all(r["pinged"] is True for r in res_again)


def test_stale_watchdog_all_providers_bus_reminder_and_5min_cadence(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    team_root = tmp_path / "repo-b"
    team_root.mkdir()
    team_dir = bus_dir / "team-b"
    team_dir.mkdir(parents=True)

    # Register multi-provider sessions (claude + goose) inactive for 3h+
    (team_dir / "active-sessions.json").write_text(
        json.dumps(
            {
                "sessions": [
                    {"provider": "claude", "session_id": "claude-s1", "last_activity_ts": 1_000.0},
                    {"provider": "goose", "session_id": "goose-s2", "last_activity_ts": 1_000.0},
                ]
            }
        ),
        encoding="utf-8",
    )
    # Also add an aging message in new/
    msg_path = _coord_bus.enqueue_message(
        bus_dir, recipient="team-b", sender="team-a", subject="Old work", body="Check this"
    )
    env = json.loads(msg_path.read_text(encoding="utf-8"))
    env["ts"] = "2026-01-01T00:00:00Z"
    msg_path.write_text(json.dumps(env), encoding="utf-8")

    t_sweep = 1_000.0 + 10_800.0
    res1 = _coord_stale_watchdog.maybe_run_stale_sweep(
        bus_dir, {"team-b": team_root}, dry_run=False, now=t_sweep
    )
    providers_pinged = {r["provider"] for r in res1 if r.get("pinged")}
    assert {"claude", "goose"}.issubset(providers_pinged)
    assert all(r["delivery"] == "bus-reminder" for r in res1 if r.get("pinged"))

    # Within 5 minutes (299s) -> maybe_run_stale_sweep returns [] without sweeping
    res_skip = _coord_stale_watchdog.maybe_run_stale_sweep(
        bus_dir, {"team-b": team_root}, dry_run=False, now=t_sweep + 299.0
    )
    assert res_skip == []

    # At 300s (5 minutes) -> sweep runs, finds nothing stale because clocks were reset
    res_5m = _coord_stale_watchdog.maybe_run_stale_sweep(
        bus_dir, {"team-b": team_root}, dry_run=False, now=t_sweep + 300.0
    )
    assert res_5m == []


def test_stale_watchdog_skips_running_antigravity_session_and_plist_flag(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    team_root = tmp_path / "repo-c"
    team_root.mkdir()
    team_dir = bus_dir / "team-c"
    team_dir.mkdir(parents=True)
    (team_dir / "active-session.json").write_text(
        json.dumps({"ls_address": "127.0.0.1:4242", "conversation_id": "conv-busy", "last_activity_ts": 100.0}),
        encoding="utf-8",
    )

    def running_post(url: str, headers: dict[str, str], payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        assert url.endswith("/GetConversation")
        return 200, {"conversation": {"state": {"runState": "RUN_STATE_RUNNING"}}}

    res = coord_daemon.poll_once(
        bus_dir,
        {"team-c": team_root},
        dry_run=False,
        stale_watchdog=True,
        wakeup_http_post=running_post,
        now=100.0 + 10_800.0,
    )
    assert any(r.get("action") == "stale-skip-running" for r in res)

    plist = coord_daemon.generate_launchd_plist(idle_wakeup=True, stale_watchdog=True, execute=True)
    assert "<string>--stale-watchdog</string>" in plist


def test_stale_watchdog_skips_antigravity_bus_reminder_when_runtime_offline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ANTIGRAVITY_LS_ADDRESS", raising=False)
    monkeypatch.delenv("ANTIGRAVITY_CSRF_TOKEN", raising=False)
    bus_dir = tmp_path / "bus"
    team_root = tmp_path / "repo-offline"
    team_root.mkdir()
    team_dir = bus_dir / "team-offline"
    team_dir.mkdir(parents=True)
    (team_dir / "active-session.json").write_text(
        json.dumps({"ls_address": "", "conversation_id": "conv-offline", "last_activity_ts": 100.0}),
        encoding="utf-8",
    )

    res = _coord_stale_watchdog.maybe_run_stale_sweep(
        bus_dir, {"team-offline": team_root}, dry_run=False, now=100.0 + 10_800.0
    )
    assert any(r.get("action") == "stale-skip-runtime-offline" for r in res)
    # Must NOT flood team-offline/new/ with coord-watchdog bus reminders while Antigravity LS is offline
    new_dir = bus_dir / "team-offline" / "new"
    assert not list(new_dir.glob("*.json")) if new_dir.is_dir() else True
