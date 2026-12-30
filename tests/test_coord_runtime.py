"""Comprehensive unit tests for agentteams._coord_runtime and coord_agy_hook integration."""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path

import pytest

from agentteams import _coord_runtime, coord_agy_hook


def test_publish_and_read_agy_runtime_from_args_and_mode_0600(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ANTIGRAVITY_LS_ADDRESS", raising=False)
    monkeypatch.delenv("ANTIGRAVITY_CSRF_TOKEN", raising=False)
    monkeypatch.setattr(_coord_runtime, "probe_antigravity_ls_health", lambda *_a, **_k: True)
    bus_dir = tmp_path / "bus"

    out = _coord_runtime.publish_agy_runtime(
        bus_dir,
        ls_address="127.0.0.1:41234",
        csrf_token="tok-secret-1",
        source="agy-hook:agentteams",
        now=1000.0,
    )
    assert out == bus_dir / _coord_runtime.AGY_RUNTIME_FILENAME
    assert out.is_file()
    if os.name == "posix":
        assert stat.S_IMODE(out.stat().st_mode) == 0o600

    loaded = _coord_runtime.read_agy_runtime(bus_dir, now=1050.0)
    assert loaded == {
        "ls_address": "127.0.0.1:41234",
        "csrf_token": "tok-secret-1",
        "tokens": {"127.0.0.1:41234": "tok-secret-1"},
        "source": "agy-hook:agentteams",
        "updated_at": 1000.0,
    }


def test_publish_agy_runtime_env_fallback_and_empty_noop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bus_dir = tmp_path / "bus"
    monkeypatch.delenv("ANTIGRAVITY_LS_ADDRESS", raising=False)
    monkeypatch.delenv("ANTIGRAVITY_CSRF_TOKEN", raising=False)
    monkeypatch.setattr(_coord_runtime, "probe_antigravity_ls_health", lambda *_a, **_k: True)

    assert _coord_runtime.publish_agy_runtime(bus_dir, source="test") is None
    assert not (bus_dir / _coord_runtime.AGY_RUNTIME_FILENAME).exists()

    monkeypatch.setenv("ANTIGRAVITY_LS_ADDRESS", "127.0.0.1:42000")
    monkeypatch.setenv("ANTIGRAVITY_CSRF_TOKEN", "env-csrf-1")
    out = _coord_runtime.publish_agy_runtime(bus_dir, source="env-source", now=2000.0)
    assert out is not None
    loaded = _coord_runtime.read_agy_runtime(bus_dir, now=2001.0)
    assert loaded is not None
    assert loaded["ls_address"] == "127.0.0.1:42000"
    assert loaded["csrf_token"] == "env-csrf-1"


def test_publish_agy_runtime_csrf_preservation_only_on_same_ls_address(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ANTIGRAVITY_LS_ADDRESS", raising=False)
    monkeypatch.delenv("ANTIGRAVITY_CSRF_TOKEN", raising=False)
    monkeypatch.setattr(_coord_runtime, "probe_antigravity_ls_health", lambda *_a, **_k: True)
    bus_dir = tmp_path / "bus"

    _coord_runtime.publish_agy_runtime(
        bus_dir,
        ls_address="127.0.0.1:41001",
        csrf_token="csrf-original",
        source="first",
        now=100.0,
    )
    # Same ls_address with empty csrf -> preserves previous csrf_token
    _coord_runtime.publish_agy_runtime(
        bus_dir,
        ls_address="127.0.0.1:41001",
        csrf_token="",
        source="refresh",
        now=110.0,
    )
    same = _coord_runtime.read_agy_runtime(bus_dir, now=120.0)
    assert same is not None
    assert same["ls_address"] == "127.0.0.1:41001"
    assert same["csrf_token"] == "csrf-original"

    # Different ls_address with empty csrf -> NEVER carries over old csrf_token
    _coord_runtime.publish_agy_runtime(
        bus_dir,
        ls_address="127.0.0.1:41002",
        csrf_token="",
        source="restarted",
        now=130.0,
    )
    changed = _coord_runtime.read_agy_runtime(bus_dir, now=140.0)
    assert changed is not None
    assert changed["ls_address"] == "127.0.0.1:41002"
    assert changed["csrf_token"] == ""


def test_read_agy_runtime_staleness_and_validation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_coord_runtime, "probe_antigravity_ls_health", lambda *_a, **_k: True)
    bus_dir = tmp_path / "bus"
    assert _coord_runtime.read_agy_runtime(bus_dir) is None

    _coord_runtime.publish_agy_runtime(
        bus_dir,
        ls_address="127.0.0.1:43000",
        csrf_token="tok",
        source="test",
        now=1000.0,
    )
    assert _coord_runtime.read_agy_runtime(bus_dir, max_age_seconds=60.0, now=1060.0) is not None
    assert _coord_runtime.read_agy_runtime(bus_dir, max_age_seconds=60.0, now=1060.1) is None
    # max_age_seconds <= 0 disables age check
    assert _coord_runtime.read_agy_runtime(bus_dir, max_age_seconds=0.0, now=999999.0) is not None

    # Missing ls_address -> None
    rt_path = bus_dir / _coord_runtime.AGY_RUNTIME_FILENAME
    rt_path.write_text(json.dumps({"csrf_token": "tok", "updated_at": 1000.0}), encoding="utf-8")
    assert _coord_runtime.read_agy_runtime(bus_dir, now=1001.0) is None

    # Oversized (> 64 KiB) -> None
    rt_path.write_text(
        json.dumps({"ls_address": "127.0.0.1:1", "pad": "x" * (70 * 1024), "updated_at": 1000.0}),
        encoding="utf-8",
    )
    assert _coord_runtime.read_agy_runtime(bus_dir, now=1001.0) is None


def test_symlink_rejection_for_runtime_and_team_projects(tmp_path: Path) -> None:
    real_dir = tmp_path / "real_bus"
    real_dir.mkdir()
    symlink_bus = tmp_path / "bus_link"
    symlink_bus.symlink_to(real_dir)

    with pytest.raises(ValueError, match="refusing symlink"):
        _coord_runtime.publish_agy_runtime(symlink_bus, ls_address="127.0.0.1:41111")
    with pytest.raises(ValueError, match="refusing symlink"):
        _coord_runtime.record_team_project(symlink_bus, team="agentteams", project_id="proj-1")
    assert _coord_runtime.read_agy_runtime(symlink_bus) is None
    assert _coord_runtime.read_team_project(symlink_bus, team="agentteams") == ""

    # Target file symlinked
    outside = tmp_path / "outside.json"
    outside.write_text(
        json.dumps({"ls_address": "127.0.0.1:41111", "updated_at": 1000.0}),
        encoding="utf-8",
    )
    (real_dir / _coord_runtime.AGY_RUNTIME_FILENAME).symlink_to(outside)
    (real_dir.parent / _coord_runtime.TEAM_PROJECTS_FILENAME).symlink_to(outside)

    assert _coord_runtime.read_agy_runtime(real_dir, now=1001.0) is None
    assert _coord_runtime.read_team_project(real_dir, team="agentteams") == ""
    with pytest.raises(ValueError, match="refusing symlink"):
        _coord_runtime.publish_agy_runtime(real_dir, ls_address="127.0.0.1:41112", probe_fn=lambda *_a: True)
    with pytest.raises(ValueError, match="refusing symlink"):
        _coord_runtime.record_team_project(real_dir, team="agentteams", project_id="proj-2")


def test_record_and_read_team_project_multi_team_and_0600(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"

    assert _coord_runtime.record_team_project(bus_dir, team="", project_id="p1") is None
    assert _coord_runtime.record_team_project(bus_dir, team="agentteams", project_id="   ") is None
    assert _coord_runtime.read_team_project(bus_dir, team="agentteams") == ""

    out1 = _coord_runtime.record_team_project(bus_dir, team="agentteams", project_id="proj-a", now=10.0)
    assert out1 == bus_dir.parent / _coord_runtime.TEAM_PROJECTS_FILENAME
    if os.name == "posix":
        assert stat.S_IMODE(out1.stat().st_mode) == 0o600

    _coord_runtime.record_team_project(bus_dir, team="portal", project_id="proj-b", now=20.0)
    assert _coord_runtime.read_team_project(bus_dir, team="agentteams") == "proj-a"
    assert _coord_runtime.read_team_project(bus_dir, team="portal") == "proj-b"
    assert _coord_runtime.read_team_project(bus_dir, team="unknown") == ""

    # Update existing team preserves others
    _coord_runtime.record_team_project(bus_dir, team="agentteams", project_id="proj-a2", now=30.0)
    assert _coord_runtime.read_team_project(bus_dir, team="agentteams") == "proj-a2"
    assert _coord_runtime.read_team_project(bus_dir, team="portal") == "proj-b"


def test_resolve_wakeup_endpoint_precedence_and_csrf_binding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_coord_runtime, "probe_antigravity_ls_health", lambda *_a, **_k: True)
    bus_dir = tmp_path / "bus"
    _coord_runtime.publish_agy_runtime(
        bus_dir,
        ls_address="127.0.0.1:50001",
        csrf_token="csrf-runtime",
        source="hook",
        now=1000.0,
    )
    _coord_runtime.record_team_project(bus_dir, team="agentteams", project_id="proj-anchored", now=1000.0)

    monkeypatch.setenv("ANTIGRAVITY_LS_ADDRESS", "127.0.0.1:50002")
    monkeypatch.setenv("ANTIGRAVITY_CSRF_TOKEN", "csrf-env")

    # 1. Explicit ls_address overrides runtime; unpaired ls_address must fail closed with "" (never global env_csrf)
    ls, csrf, proj = _coord_runtime.resolve_wakeup_endpoint(
        bus_dir,
        team="agentteams",
        session={"ls_address": "127.0.0.1:50003", "project_id": "proj-session"},
        ls_address="127.0.0.1:59999",
        now=1010.0,
    )
    assert (ls, csrf, proj) == ("127.0.0.1:59999", "", "proj-session")

    # 2. Explicit ls_address matching runtime DOES use runtime csrf when explicit csrf omitted
    ls, csrf, proj = _coord_runtime.resolve_wakeup_endpoint(
        bus_dir,
        team="agentteams",
        ls_address="127.0.0.1:50001",
        now=1010.0,
    )
    assert (ls, csrf, proj) == ("127.0.0.1:50001", "csrf-runtime", "proj-anchored")

    # 3. Explicit csrf_token overrides runtime csrf_token
    ls, csrf, proj = _coord_runtime.resolve_wakeup_endpoint(
        bus_dir,
        team="agentteams",
        csrf_token="csrf-explicit",
        now=1010.0,
    )
    assert (ls, csrf, proj) == ("127.0.0.1:50001", "csrf-explicit", "proj-anchored")

    # 4. Stale runtime falls back to env ls_address & env csrf_token
    ls, csrf, proj = _coord_runtime.resolve_wakeup_endpoint(
        bus_dir,
        team="agentteams",
        session={"ls_address": "127.0.0.1:50003"},
        max_age_seconds=60.0,
        now=2000.0,
    )
    assert (ls, csrf, proj) == ("127.0.0.1:50002", "csrf-env", "proj-anchored")

    # 5. Without runtime or env, falls back to session ls_address
    monkeypatch.delenv("ANTIGRAVITY_LS_ADDRESS", raising=False)
    monkeypatch.delenv("ANTIGRAVITY_CSRF_TOKEN", raising=False)
    ls, csrf, proj = _coord_runtime.resolve_wakeup_endpoint(
        bus_dir,
        team="agentteams",
        session={"ls_address": "127.0.0.1:50003"},
        max_age_seconds=60.0,
        now=2000.0,
    )
    assert (ls, csrf, proj) == ("127.0.0.1:50003", "", "proj-anchored")


def test_register_active_session_publishes_runtime_and_anchors_project(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_coord_runtime, "probe_antigravity_ls_health", lambda *_a, **_k: True)
    bus_dir = tmp_path / "bus"
    ws = tmp_path / "repo"
    ws.mkdir()

    monkeypatch.setenv("ANTIGRAVITY_CONVERSATION_ID", "conv-1")
    monkeypatch.setenv("ANTIGRAVITY_LS_ADDRESS", "127.0.0.1:44444")
    monkeypatch.setenv("ANTIGRAVITY_PROJECT_ID", "proj-team-1")
    monkeypatch.setenv("ANTIGRAVITY_CSRF_TOKEN", "secret-csrf-1")

    sess_path = coord_agy_hook.register_active_session(bus_dir, team="agentteams", workspace_root=ws)
    assert sess_path is not None
    assert "secret-csrf-1" not in sess_path.read_text(encoding="utf-8")

    # Runtime file published with ls_address and csrf_token
    rt = _coord_runtime.read_agy_runtime(bus_dir)
    assert rt is not None
    assert rt["ls_address"] == "127.0.0.1:44444"
    assert rt["csrf_token"] == "secret-csrf-1"
    assert rt["source"] == "agy-hook:agentteams"

    # Team project persisted
    assert _coord_runtime.read_team_project(bus_dir, team="agentteams") == "proj-team-1"

    # Subsequent hook call without ls_address or project_id (different workspace so prev not reused):
    # hydrates project_id from team-projects.json and does NOT overwrite runtime with stale ls_address
    _coord_runtime.publish_agy_runtime(
        bus_dir,
        ls_address="127.0.0.1:55555",
        csrf_token="secret-csrf-2",
        source="newer-hook",
    )
    monkeypatch.delenv("ANTIGRAVITY_LS_ADDRESS", raising=False)
    monkeypatch.delenv("ANTIGRAVITY_PROJECT_ID", raising=False)
    monkeypatch.delenv("ANTIGRAVITY_CSRF_TOKEN", raising=False)

    # Same workspace: active-session preserves old ls_address 44444, but MUST NOT republish stale 44444
    sess_path2 = coord_agy_hook.register_active_session(
        bus_dir,
        team="agentteams",
        workspace_root=ws,
        conversation_id="conv-2",
    )
    assert sess_path2 is not None
    rt_after = _coord_runtime.read_agy_runtime(bus_dir)
    assert rt_after is not None
    assert rt_after["ls_address"] == "127.0.0.1:55555"
    assert rt_after["csrf_token"] == "secret-csrf-2"

    # New workspace without active-session prev: hydrates project_id from team-projects.json
    ws2 = tmp_path / "repo2"
    ws2.mkdir()
    sess_path3 = coord_agy_hook.register_active_session(
        bus_dir,
        team="agentteams",
        workspace_root=ws2,
        conversation_id="conv-3",
    )
    assert sess_path3 is not None
    data3 = json.loads(sess_path3.read_text(encoding="utf-8"))
    assert data3["project_id"] == "proj-team-1"
    assert data3["ls_address"] == "127.0.0.1:55555"


def test_maybe_refresh_agy_runtime_throttles_and_refreshes_on_expiry_or_port_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_coord_runtime, "probe_antigravity_ls_health", lambda *_a, **_k: True)
    bus_dir = tmp_path / "bus"
    monkeypatch.setenv("ANTIGRAVITY_LS_ADDRESS", "127.0.0.1:61001")
    monkeypatch.setenv("ANTIGRAVITY_CSRF_TOKEN", "csrf-1")

    # Initial publish when absent
    p1 = _coord_runtime.maybe_refresh_agy_runtime(bus_dir, source="mcp-coord", min_interval_seconds=300.0, now=1000.0)
    assert p1 is not None
    rt1 = _coord_runtime.read_agy_runtime(bus_dir, now=1000.0)
    assert rt1 is not None and rt1["ls_address"] == "127.0.0.1:61001"

    # Within min_interval_seconds and same port -> skipped (returns None)
    assert _coord_runtime.maybe_refresh_agy_runtime(
        bus_dir, source="mcp-coord", min_interval_seconds=300.0, now=1200.0
    ) is None

    # Past min_interval_seconds -> refreshes updated_at so 24h TTL never expires
    p2 = _coord_runtime.maybe_refresh_agy_runtime(bus_dir, source="mcp-coord", min_interval_seconds=300.0, now=1301.0)
    assert p2 is not None
    rt2 = _coord_runtime.read_agy_runtime(bus_dir, now=1301.0)
    assert rt2 is not None and rt2["updated_at"] == 1301.0

    # Port change -> refreshes immediately even within min_interval_seconds
    monkeypatch.setenv("ANTIGRAVITY_LS_ADDRESS", "127.0.0.1:61002")
    monkeypatch.setenv("ANTIGRAVITY_CSRF_TOKEN", "csrf-2")
    p3 = _coord_runtime.maybe_refresh_agy_runtime(bus_dir, source="mcp-coord", min_interval_seconds=300.0, now=1310.0)
    assert p3 is not None
    rt3 = _coord_runtime.read_agy_runtime(bus_dir, now=1310.0)
    assert rt3 is not None and rt3["ls_address"] == "127.0.0.1:61002" and rt3["csrf_token"] == "csrf-2"


def test_mcp_serve_stdio_refreshes_expired_runtime_on_tool_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import io
    from agentteams.mcp_servers import coord as coord_mcp

    monkeypatch.setattr(_coord_runtime, "probe_antigravity_ls_health", lambda *_a, **_k: True)
    bus_dir = tmp_path / "bus"
    monkeypatch.setenv("ANTIGRAVITY_LS_ADDRESS", "127.0.0.1:62001")
    monkeypatch.setenv("ANTIGRAVITY_CSRF_TOKEN", "csrf-live")

    # Pre-seed an expired runtime file (48h old)
    old_ts = 1_000.0
    _coord_runtime.publish_agy_runtime(bus_dir, ls_address="127.0.0.1:59999", csrf_token="old", source="old", now=old_ts)

    cfg = coord_mcp.CoordServerConfig(bus_dir=bus_dir, pinned_team="agentteams")
    req = json.dumps({
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": "coord_inbox", "arguments": {"team": "agentteams"}},
    }) + "\n"
    out = io.StringIO()
    coord_mcp.serve_stdio(cfg, root=tmp_path, stdin=io.StringIO(req), stdout=out)

    rt = _coord_runtime.read_agy_runtime(bus_dir)
    assert rt is not None
    assert rt["ls_address"] == "127.0.0.1:62001"
    assert rt["csrf_token"] == "csrf-live"
