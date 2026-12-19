"""Integration tests for resilient Layer 1 + Layer 2 coord_daemon wakeups."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from agentteams import _coord_bus, _coord_runtime, coord_daemon


def test_host_wide_agy_runtime_overrides_stale_team_port_and_sends_csrf(tmp_path: Path) -> None:
    bus = tmp_path / "bus"
    team_dir = bus / "baseagent"
    team_dir.mkdir(parents=True)
    # Stale pre-reboot per-team port, no project_id in active-session.json
    (team_dir / "active-session.json").write_text(
        json.dumps(
            {
                "conversation_id": "conv-old",
                "ls_address": "localhost:53664",
                "project_id": "",
                "workspace_root": str(tmp_path / "baseAgent"),
            }
        ),
        encoding="utf-8",
    )
    # Fresh host-wide runtime + persisted team project_id
    _coord_runtime.publish_agy_runtime(bus, ls_address="localhost:55364", csrf_token="tok-live-123", source="test", now=1000.0)
    _coord_runtime.record_team_project(bus, team="baseagent", project_id="proj-baseagent-uuid", now=1000.0)

    calls: list[tuple[str, dict[str, str], dict[str, Any]]] = []

    def fake_post(url: str, headers: dict[str, str], payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        calls.append((url, headers, payload))
        if url.endswith("/GetConversation"):
            return 200, {"conversation": {"state": {"runState": "RUN_STATE_IDLE"}}}
        return 200, {"conversation": {"id": "conv-new-1"}}

    res = coord_daemon.dispatch_idle_session_wakeup(
        bus,
        team="baseagent",
        msg_id="msg-1",
        to_agent="orchestrator",
        dry_run=False,
        http_post=fake_post,
        now=1005.0,
    )
    assert res["woken"] is True
    assert res["action"] == "idle-wakeup"
    assert res["conversation_id"] == "conv-new-1"
    create_url, create_headers, create_payload = calls[-1]
    assert create_url == "http://localhost:55364/product.v1.ConversationService/CreateConversation"
    assert create_headers["x-antigravity-csrf-token"] == "tok-live-123"
    assert create_payload["projectId"] == "proj-baseagent-uuid"


def test_error_backoff_suppresses_repeated_http_zero_storms(tmp_path: Path) -> None:
    bus = tmp_path / "bus"
    team_dir = bus / "baseagent"
    team_dir.mkdir(parents=True)
    (team_dir / "active-session.json").write_text(
        json.dumps({"conversation_id": "conv-1", "ls_address": "localhost:53664", "project_id": "proj-1"}),
        encoding="utf-8",
    )

    post_count = 0

    def dead_post(url: str, headers: dict[str, str], payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        nonlocal post_count
        post_count += 1
        return 0, {"error": "connection refused"}

    r1 = coord_daemon.dispatch_idle_session_wakeup(
        bus, team="baseagent", msg_id="msg-err", dry_run=False, http_post=dead_post, now=1000.0
    )
    assert r1["action"] == "idle-wakeup-error"
    assert r1["woken"] is False
    first_count = post_count

    # 5 seconds later: must be in backoff without issuing any HTTP call
    r2 = coord_daemon.dispatch_idle_session_wakeup(
        bus, team="baseagent", msg_id="msg-err", dry_run=False, http_post=dead_post, now=1005.0
    )
    assert r2["action"] == "wakeup-error-backoff"
    assert r2["woken"] is False
    assert r2["retry_in_seconds"] > 0
    assert post_count == first_count


def test_generate_launchd_plist_emits_fallback_runner_tokens(tmp_path: Path) -> None:
    xml = coord_daemon.generate_launchd_plist(
        teams_file=tmp_path / "teams.json",
        bus_dir=tmp_path / "bus",
        idle_wakeup=True,
        fallback_runner="auto",
        execute=True,
    )
    assert "<string>--idle-wakeup</string>" in xml
    assert "<string>--fallback-runner</string>" in xml
    assert "<string>auto</string>" in xml
    assert "<string>--execute</string>" in xml


def test_poll_once_triage_state_throttles_unchanged_inbox_and_reclaim(
    tmp_path: Path, monkeypatch: Any
) -> None:
    bus = tmp_path / "bus"
    ws = tmp_path / "ws"
    ws.mkdir()
    (bus / "alpha" / "new").mkdir(parents=True)
    (bus / "alpha" / "cur").mkdir(parents=True)

    from agentteams import _coord_backend

    reclaim_calls = 0
    eligible_calls = 0
    real_get_backend = _coord_backend.get_backend

    def counting_backend(bus_dir: Path, team: str) -> Any:
        backend = real_get_backend(bus_dir, team)
        orig_reclaim = backend.reclaim
        orig_eligible = backend.eligible_paths

        def wrapped_reclaim(*a: Any, **k: Any) -> dict[str, Any]:
            nonlocal reclaim_calls
            reclaim_calls += 1
            return orig_reclaim(*a, **k)

        def wrapped_eligible(*a: Any, **k: Any) -> Any:
            nonlocal eligible_calls
            eligible_calls += 1
            return orig_eligible(*a, **k)

        monkeypatch.setattr(backend, "reclaim", wrapped_reclaim)
        monkeypatch.setattr(backend, "eligible_paths", wrapped_eligible)
        return backend

    monkeypatch.setattr(_coord_backend, "get_backend", counting_backend)

    state: dict[str, dict[str, Any]] = {}
    t0 = 10_000.0
    # Poll 1: initial sweep runs both reclaim and eligible_paths
    coord_daemon.poll_once(
        bus, {"alpha": ws}, dry_run=False, triage_state=state,
        triage_interval_seconds=30.0, reclaim_interval_seconds=60.0, now=t0,
    )
    assert reclaim_calls == 1 and eligible_calls == 1

    # Poll 2 (+5s, unchanged): skipped completely
    coord_daemon.poll_once(
        bus, {"alpha": ws}, dry_run=False, triage_state=state,
        triage_interval_seconds=30.0, reclaim_interval_seconds=60.0, now=t0 + 5.0,
    )
    assert reclaim_calls == 1 and eligible_calls == 1

    # Poll 3 (+31s, triage interval elapsed, reclaim interval not elapsed): sweeps eligible_paths only
    coord_daemon.poll_once(
        bus, {"alpha": ws}, dry_run=False, triage_state=state,
        triage_interval_seconds=30.0, reclaim_interval_seconds=60.0, now=t0 + 31.0,
    )
    assert reclaim_calls == 1 and eligible_calls == 2

    # New message arrives at +35s -> immediate sweep on next poll (+36s), even within 30s triage window
    msg = _coord_bus.enqueue_message(bus, recipient="alpha", sender="beta", subject="hi", body="hello")
    mtime = msg.stat().st_mtime
    res_grace = coord_daemon.poll_once(
        bus, {"alpha": ws}, dry_run=False, grace_seconds=30.0, triage_state=state,
        triage_interval_seconds=30.0, reclaim_interval_seconds=60.0, now=mtime + 5.0,
    )
    assert eligible_calls == 3 and res_grace[0]["action"] == "grace-wait"
    # Before grace expires (+10s): skipped
    assert coord_daemon.poll_once(
        bus, {"alpha": ws}, dry_run=False, grace_seconds=30.0, triage_state=state,
        triage_interval_seconds=30.0, reclaim_interval_seconds=60.0, now=mtime + 10.0,
    ) == []
    assert eligible_calls == 3
    # Once grace expires (+31s): sweeps promptly
    coord_daemon.poll_once(
        bus, {"alpha": ws}, dry_run=False, grace_seconds=30.0, triage_state=state,
        triage_interval_seconds=30.0, reclaim_interval_seconds=60.0, now=mtime + 31.0,
    )
    assert eligible_calls == 4
