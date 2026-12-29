"""Regression tests for agentteams v1.7.13 (A1-A4, B1-B2, C1)."""

from __future__ import annotations

import http.client
import json
import os
import socket
import stat
import subprocess
import sys
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest

from agentteams import (
    _coord_daemon_receiver,
    _coord_launchd,
    _coord_receiver,
    _coord_router,
    _coord_runtime,
    coord_daemon,
    feature_catalog,
)
from agentteams.cli import coord_provision, enable_coord


class _ConnectRpcHandler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        if length:
            self.rfile.read(length)
        body = json.dumps({"code": "invalid_argument", "message": "missing conversationId"}).encode("utf-8")
        self.send_response(400)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return


def _start_connect_rpc_server() -> tuple[HTTPServer, str]:
    srv = HTTPServer(("127.0.0.1", 0), _ConnectRpcHandler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, f"127.0.0.1:{port}"


def _start_non_http_tcp_server() -> tuple[socket.socket, threading.Event, str]:
    """Start a raw TCP server that accepts connections and sends non-HTTP garbage (simulates agy --hub)."""
    stop_ev = threading.Event()
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", 0))
    srv.listen(5)
    srv.settimeout(0.1)
    port = srv.getsockname()[1]

    def _serve() -> None:
        while not stop_ev.is_set():
            try:
                conn, _ = srv.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                conn.settimeout(0.2)
                try:
                    conn.recv(1024)
                except OSError:
                    pass
                conn.sendall(b"\x00\x00\x18\x04\x00\x00\x00\x00\x00NOT-HTTP-1.1\r\n")
            except OSError:
                pass
            finally:
                try:
                    conn.close()
                except OSError:
                    pass

    threading.Thread(target=_serve, daemon=True).start()
    return srv, stop_ev, f"127.0.0.1:{port}"


# ---------------------------------------------------------------------------
# A1: Daemon & router HTTPException resilience
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "exc_obj",
    [
        http.client.BadStatusLine("BAD_LINE"),
        http.client.IncompleteRead(b"partial"),
        http.client.RemoteDisconnected("closed"),
    ],
)
def test_a1_default_http_post_catches_http_exceptions(
    monkeypatch: pytest.MonkeyPatch, exc_obj: Exception
) -> None:
    def _boom(*_args: Any, **_kwargs: Any) -> Any:
        raise exc_obj

    monkeypatch.setattr(urllib.request, "urlopen", _boom)
    status, payload = coord_daemon._default_http_post("http://127.0.0.1:1/rpc", {}, {})
    assert status == 0
    assert "error" in payload


@pytest.mark.parametrize(
    "exc_obj",
    [
        http.client.BadStatusLine("BAD_LINE"),
        http.client.IncompleteRead(b"partial"),
    ],
)
def test_a1_router_catches_http_exceptions(
    tmp_path: Path, exc_obj: Exception
) -> None:
    def _boom(_url: str, _headers: dict[str, str], _payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        raise exc_obj

    code, run_state = _coord_router.query_conversation_run_state(
        "conv-1", ls_address="127.0.0.1:50001", csrf_token="tok", http_post=_boom
    )
    assert (code, run_state) == (0, "")

    ranked = _coord_router.rank_conversation_candidates(
        tmp_path / "bus",
        "alpha",
        project_id="proj-1",
        ls_address="127.0.0.1:50001",
        csrf_token="tok",
        http_post=_boom,
        now=1000.0,
    )
    assert ranked["score"] == 3
    assert ranked["action"] == "proceed-to-receiver"


def test_a1_daemon_main_survives_poll_tick_exception(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    bus_dir = tmp_path / "bus"
    tf = tmp_path / "teams.json"
    tf.write_text("{}\n", encoding="utf-8")
    if os.name == "posix":
        os.chmod(tf, 0o600)

    calls = {"n": 0}

    def _flaky_poll(*_args: Any, **_kwargs: Any) -> list[dict[str, Any]]:
        calls["n"] += 1
        if calls["n"] == 1:
            raise http.client.BadStatusLine("x-antigravity-csrf-token: secret-leak-xyz")
        raise KeyboardInterrupt()

    monkeypatch.setattr(coord_daemon, "poll_once", _flaky_poll)
    monkeypatch.setattr(coord_daemon.time, "sleep", lambda _s: None)

    with pytest.raises(KeyboardInterrupt):
        coord_daemon.main(["--bus-dir", str(bus_dir), "--team-roots-file", str(tf), "--poll-interval", "0.5"])

    assert calls["n"] == 2  # Survived first tick exception and entered second tick
    err_out = capsys.readouterr().err
    assert "poll-tick-error" in err_out
    assert "secret-leak-xyz" not in err_out
    assert "[REDACTED]" in err_out


# ---------------------------------------------------------------------------
# A2: Connect-RPC health probe filters non-HTTP TCP ports
# ---------------------------------------------------------------------------


def test_a2_non_http_tcp_port_filtered_in_favor_of_connect_rpc(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ANTIGRAVITY_LS_ADDRESS", raising=False)
    monkeypatch.delenv("ANTIGRAVITY_CSRF_TOKEN", raising=False)
    bus_dir = tmp_path / "bus"

    raw_srv, stop_ev, raw_addr = _start_non_http_tcp_server()
    rpc_srv, rpc_addr = _start_connect_rpc_server()
    try:
        assert _coord_runtime._is_tcp_endpoint_reachable(raw_addr) is True
        assert _coord_runtime.probe_antigravity_ls_health(raw_addr) is False
        assert _coord_runtime.probe_antigravity_ls_health(rpc_addr, csrf_token="tok-rpc") is True

        # Non-HTTP TCP port has an older timestamp; Connect-RPC port is live
        (bus_dir / "alpha").mkdir(parents=True)
        (bus_dir / "alpha" / "active-session.json").write_text(
            json.dumps({"ls_address": raw_addr, "registered_at": 1000.0}),
            encoding="utf-8",
        )
        os.utime(bus_dir / "alpha" / "active-session.json", (1000.0, 1000.0))

        _coord_runtime.publish_agy_runtime(
            bus_dir, ls_address=rpc_addr, csrf_token="tok-rpc", source="agy-hook", now=1100.0
        )

        cands = _coord_runtime.list_wakeup_endpoint_candidates(bus_dir, team="alpha", now=1150.0)
        addrs = [a for a, _ in cands]
        assert addrs[0] == rpc_addr
        assert raw_addr not in addrs

        resolved_ls, resolved_csrf, _ = _coord_runtime.resolve_wakeup_endpoint(
            bus_dir, team="alpha", now=1150.0
        )
        assert resolved_ls == rpc_addr
        assert resolved_csrf == "tok-rpc"
    finally:
        stop_ev.set()
        raw_srv.close()
        rpc_srv.shutdown()
        rpc_srv.server_close()


# ---------------------------------------------------------------------------
# A3: Per-port 0600 CSRF pairing & no global env_csrf leak + log redaction
# ---------------------------------------------------------------------------


def test_a3_per_port_csrf_pairing_and_secondary_unpaired_port_gets_empty_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bus_dir = tmp_path / "bus"
    monkeypatch.setenv("ANTIGRAVITY_LS_ADDRESS", "127.0.0.1:51001")
    monkeypatch.setenv("ANTIGRAVITY_CSRF_TOKEN", "global-env-secret")

    # Window 1 publishes paired token
    out = _coord_runtime.publish_agy_runtime(
        bus_dir, ls_address="127.0.0.1:51001", csrf_token="tok-win-1", source="agy-hook:a", now=1000.0,
        probe_fn=lambda _addr: True,
    )
    assert out is not None
    if os.name == "posix":
        assert stat.S_IMODE(out.stat().st_mode) == 0o600

    # Window 2 publishes its own paired token (even when Window 1 is kept as primary)
    _coord_runtime.publish_agy_runtime(
        bus_dir, ls_address="127.0.0.1:51002", csrf_token="tok-win-2", source="agy-hook:b",
        now=1005.0, process_started_at=500.0, probe_fn=lambda _addr: True,
    )

    # Window 3 is an unpaired secondary port present only in active-session.json (no token in .agy-runtime.json)
    (bus_dir / "team-c").mkdir(parents=True)
    (bus_dir / "team-c" / "active-session.json").write_text(
        json.dumps({"ls_address": "127.0.0.1:51003", "registered_at": 1010.0}),
        encoding="utf-8",
    )
    (bus_dir / "team-b").mkdir(parents=True)
    (bus_dir / "team-b" / "active-session.json").write_text(
        json.dumps({"ls_address": "127.0.0.1:51002", "registered_at": 1005.0}),
        encoding="utf-8",
    )

    cands = dict(
        _coord_runtime.list_wakeup_endpoint_candidates(
            bus_dir, team="team-c", now=1020.0, probe_fn=lambda _addr: True
        )
    )
    assert cands["127.0.0.1:51001"] == "tok-win-1"
    assert cands["127.0.0.1:51002"] == "tok-win-2"
    # Secondary unpaired port MUST receive "" (never global ANTIGRAVITY_CSRF_TOKEN or another window's token)
    assert cands["127.0.0.1:51003"] == ""


def test_a3_secret_redact_re_strips_csrf_header_and_value() -> None:
    item = {
        "action": "handoff-error",
        "error": 'HTTP 401 {"x-antigravity-csrf-token": "super-secret-csrf-999"} failed',
        "reason": "csrf_token='another-secret-888' rejected",
    }
    safe = _coord_launchd.sanitize_daemon_log_item(item)
    assert "super-secret-csrf-999" not in safe["error"]
    assert "x-antigravity-csrf-token" not in safe["error"].lower()
    assert "another-secret-888" not in safe["reason"]
    assert "[REDACTED]" in safe["error"]
    assert "[REDACTED]" in safe["reason"]


# ---------------------------------------------------------------------------
# A4: 100x Gate-1/Gate-2 failure logs once per hour
# ---------------------------------------------------------------------------


def test_a4_gate1_and_gate2_100x_failures_log_once_per_hour(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    g1_item = {
        "team": "alpha",
        "action": "receiver-gate-failed",
        "decision": "gate_failed",
        "gate": 1,
        "message_id": "20261229T120000Z-unsigned1",
        "reason": "unsigned envelope",
    }
    g2_item = {
        "team": "alpha",
        "action": "receiver-gate-failed",
        "decision": "gate_failed",
        "gate": 2,
        "message_id": "20261229T120000Z-badmeta",
        "reason": "Gate 2 refused",
    }

    emitted_g1 = 0
    emitted_g2 = 0
    base_ts = 1_800_000_000.0
    for i in range(100):
        out = coord_daemon.filter_loggable_daemon_items(
            bus_dir, [g1_item, g2_item], now=base_ts + (i * 5.0)
        )
        for row in out:
            if row.get("gate") == 1:
                emitted_g1 += 1
            elif row.get("gate") == 2:
                emitted_g2 += 1

    assert emitted_g1 == 1
    assert emitted_g2 == 1

    # After 1 hour (3601s), logs once again
    out_after = coord_daemon.filter_loggable_daemon_items(
        bus_dir, [g1_item, g2_item], now=base_ts + 3601.0
    )
    assert len(out_after) == 2


# ---------------------------------------------------------------------------
# B1: Reachability-gated GUI handoff vs Mode 2B fallback & orchestrator-only
# ---------------------------------------------------------------------------


def _setup_team_repo(
    root: Path, team_id: str, *, brief_extra: dict[str, Any] | None = None
) -> Path:
    ws = root / team_id
    (ws / ".agents").mkdir(parents=True)
    (ws / ".agents" / "mcp_config.json").write_text(
        json.dumps({
            "mcpServers": {
                f"agentteams-coord-{team_id}": {
                    "command": "agentteams",
                    "args": ["--serve-mcp", "coord", "--project", "."],
                    "env": {"AGENTTEAMS_COORD_TEAM": team_id},
                }
            }
        }),
        encoding="utf-8",
    )
    brief = {"team_id": team_id, **(brief_extra or {})}
    (ws / "brief.json").write_text(json.dumps(brief), encoding="utf-8")
    return ws


def test_b1_reachability_gated_gui_vs_passive_and_orchestrator_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ANTIGRAVITY_LS_ADDRESS", raising=False)
    monkeypatch.delenv("ANTIGRAVITY_CSRF_TOKEN", raising=False)

    bus_dir = tmp_path / "bus"
    im_ws = _setup_team_repo(tmp_path, "infrastructure-management")
    dev_ws = _setup_team_repo(tmp_path, "dev-team")
    optout_ws = _setup_team_repo(
        tmp_path, "optout-team",
        brief_extra={"coord_receiver": {"operator_gated_gui_handoff": False}},
    )
    orch_ws = _setup_team_repo(
        tmp_path, "orch-only-team",
        brief_extra={"write_policy": "orchestrator-only"},
    )
    team_roots = {
        "infrastructure-management": im_ws,
        "dev-team": dev_ws,
        "optout-team": optout_ws,
        "orch-only-team": orch_ws,
    }
    global_cfg = tmp_path / "global_mcp.json"
    global_cfg.write_text(json.dumps({"mcpServers": {}}), encoding="utf-8")
    tp_file = tmp_path / "team-projects.json"
    tp_file.write_text(
        json.dumps({
            "dev-team": {"project_id": "proj-dev", "workspace_root": str(dev_ws)},
            "optout-team": {"project_id": "proj-optout", "workspace_root": str(optout_ws)},
            "orch-only-team": {"project_id": "proj-orch", "workspace_root": str(orch_ws)},
        }),
        encoding="utf-8",
    )

    # Stub Gate 1 auth so test runs regardless of PQ crypto extra installation
    monkeypatch.setattr(
        _coord_router,
        "verify_gate1_crypto_auth",
        lambda env, **_kw: {"authorized": True, "auth_kind": "ml-dsa-87", "sender": str(env.get("from") or ""), "directive_id": "", "reason": ""},
    )

    rpc_srv, rpc_addr = _start_connect_rpc_server()
    try:
        _coord_runtime.publish_agy_runtime(
            bus_dir, ls_address=rpc_addr, csrf_token="tok-live", source="agy-hook", now=1000.0
        )

        env_dev = {
            "id": "20261229T120000Z-dev1",
            "ts": "2026-12-29T12:00:00Z",
            "from": "infrastructure-management",
            "to": "dev-team",
            "correlation_id": "corr-b1-1",
            "status": "open",
        }

        def fake_post(url: str, _h: dict[str, str], _p: dict[str, Any]) -> tuple[int, dict[str, Any]]:
            if url.endswith("/ListConversations"):
                return 200, {"conversations": []}
            return 200, {"conversation": {"id": "conv-gui-1"}}

        # 1. Healthy LS with paired token + bound project_id -> selects GUI handoff for default repo
        res_gui = _coord_daemon_receiver.sweep_d2_d3_receiver(
            bus_dir, team="dev-team", workspace_root=dev_ws, envelope=env_dev,
            team_roots=team_roots, receiver_mode="operator-gated-handoff",
            receiver_grace_seconds=0.0, worker_provider="auto", age=30.0,
            dry_run=True, now=1030.0, default_http_post=fake_post,
            team_projects_file=tp_file, global_agy_mcp_path=global_cfg,
        )
        assert res_gui is not None
        assert res_gui["decision"] == "handoff_spawned"
        assert res_gui["policy"]["selected_mode"] == "operator_gated_gui_handoff"

        # 2. Host-flag dominance: --receiver-mode readonly-only NEVER overridden by healthy LS
        res_ro = _coord_daemon_receiver.sweep_d2_d3_receiver(
            bus_dir, team="dev-team", workspace_root=dev_ws, envelope=env_dev,
            team_roots=team_roots, receiver_mode="readonly-only",
            receiver_grace_seconds=0.0, worker_provider="auto", age=30.0,
            dry_run=True, now=1030.0, default_http_post=fake_post,
            team_projects_file=tp_file, global_agy_mcp_path=global_cfg,
        )
        assert res_ro is not None
        assert res_ro["decision"] != "handoff_spawned"
        assert res_ro["policy"]["operator_gated_gui_handoff"] is False

        # 3. Repo opt-out (operator_gated_gui_handoff: false) honored even when LS is healthy
        res_optout = _coord_daemon_receiver.sweep_d2_d3_receiver(
            bus_dir, team="optout-team", workspace_root=optout_ws,
            envelope={**env_dev, "to": "optout-team"},
            team_roots=team_roots, receiver_mode="operator-gated-handoff",
            receiver_grace_seconds=0.0, worker_provider="auto", age=30.0,
            dry_run=True, now=1030.0, default_http_post=fake_post,
            team_projects_file=tp_file, global_agy_mcp_path=global_cfg,
        )
        assert res_optout is not None
        assert res_optout["decision"] != "handoff_spawned"
        assert res_optout["policy"]["operator_gated_gui_handoff"] is False
    finally:
        rpc_srv.shutdown()
        rpc_srv.server_close()

    # 4. When LS is offline/unreachable: non-directive peer message stays passive in new/ (no claude -p spam)
    #    AND orchestrator-only guard at _coord_router.py:102 is preserved.
    res_passive = _coord_daemon_receiver.sweep_d2_d3_receiver(
        bus_dir, team="orch-only-team", workspace_root=orch_ws,
        envelope={
            "id": "20261229T120001Z-orch1",
            "ts": "2026-12-29T12:00:01Z",
            "from": "infrastructure-management",
            "to": "orch-only-team",
            "correlation_id": "corr-b1-orch",
            "status": "open",
        },
        team_roots=team_roots, receiver_mode="operator-gated-handoff",
        receiver_grace_seconds=0.0, worker_provider="auto", age=30.0,
        dry_run=True, now=1040.0, default_http_post=lambda *_a: (0, {}),
        team_projects_file=tp_file, global_agy_mcp_path=global_cfg,
    )
    assert res_passive is not None
    assert res_passive["decision"] == "skipped_policy"
    assert res_passive["reason"] == "gui-handoff-unavailable-passive"
    assert res_passive["policy"]["orchestrator_only_guarded"] is True
    assert res_passive["policy"]["mode2b_sandboxed_branch_worker"] is False


# ---------------------------------------------------------------------------
# B2: Encryption default precedence & catalog default
# ---------------------------------------------------------------------------


def test_b2_encryption_default_precedence_and_catalog_default() -> None:
    by_key = feature_catalog.entries_by_key()
    assert by_key["coordination_protocol.encryption.mode"].default == "optional"
    # Out-of-scope check: queue_mode default stays bilateral (recommended maildir)
    assert by_key["coordination_protocol.queue_mode"].default == "bilateral"
    assert by_key["coordination_protocol.queue_mode"].recommended == "maildir"

    class _Args:
        no_vscode_tasks = False
        no_coord = False
        update = False
        merge = False
        agent_check_force = False
        coord_force = False
        team_id = "alpha"

    # Precedence 1: coord_receiver.encryption_mode wins over coordination_protocol.encryption.mode
    m1: dict[str, Any] = {}
    coord_provision.apply_cli_opts(
        m1, _Args(),
        {"coord_receiver": {"encryption_mode": "required"}, "coordination_protocol": {"encryption": {"mode": "off"}}},
    )
    assert coord_provision._resolve_encryption_mode(m1[coord_provision._COORD_READINESS_KEY]) == "required"

    # Precedence 2: falls back to coordination_protocol.encryption.mode
    m2: dict[str, Any] = {}
    coord_provision.apply_cli_opts(
        m2, _Args(),
        {"coordination_protocol": {"encryption": {"mode": "required"}}},
    )
    assert coord_provision._resolve_encryption_mode(m2[coord_provision._COORD_READINESS_KEY]) == "required"

    # Precedence 3: defaults to "optional"
    m3: dict[str, Any] = {}
    coord_provision.apply_cli_opts(m3, _Args(), {})
    assert coord_provision._resolve_encryption_mode(m3[coord_provision._COORD_READINESS_KEY]) == "optional"


# ---------------------------------------------------------------------------
# C1: .vscode/mcp.json provisioning, merge, scan, and Gate-4 confinement
# ---------------------------------------------------------------------------


def test_c1_vscode_mcp_merge_schema_scan_and_gate4(tmp_path: Path) -> None:
    home = tmp_path / "home"
    (home / ".gemini" / "antigravity").mkdir(parents=True)
    repo = tmp_path / "repo-vs"
    (repo / ".vscode").mkdir(parents=True)
    (repo / "brief.json").write_text(json.dumps({"team_id": "vs-team"}), encoding="utf-8")

    # Seed existing .vscode/mcp.json with unrelated server, inputs, and legacy generic key
    vscode_mcp = repo / ".vscode" / "mcp.json"
    vscode_mcp.write_text(
        json.dumps({
            "inputs": [{"id": "custom_key", "type": "promptString"}],
            "servers": {
                "unrelated-server": {"type": "stdio", "command": "npx", "args": ["foo"]},
                "agentteams-coord": {"type": "stdio", "command": "agentteams", "args": ["--multi-team"]},
            },
        }),
        encoding="utf-8",
    )

    rep = enable_coord.enable_coord_fleet([repo], home_dir=home, encryption_mode="optional")
    vs_res = rep["repos"][0]["vscode_mcp"]
    assert vs_res["changed"] is True
    assert vs_res["legacy_removed"] is True
    assert vs_res["server_key"] == "agentteams-coord-vs-team"

    data = json.loads(vscode_mcp.read_text(encoding="utf-8"))
    assert data["inputs"] == [{"id": "custom_key", "type": "promptString"}]
    assert "unrelated-server" in data["servers"]
    assert "agentteams-coord" not in data["servers"]
    entry = data["servers"]["agentteams-coord-vs-team"]
    assert entry["type"] == "stdio"
    assert entry["command"] == "agentteams"
    assert entry["args"] == ["--serve-mcp", "coord", "--project", "${workspaceFolder}"]
    assert "--multi-team" not in entry["args"]
    assert entry["env"]["AGENTTEAMS_COORD_TEAM"] == "vs-team"
    assert entry["env"]["AGENTTEAMS_COORD_ALLOW_POINTERS"] == "1"
    assert entry["env"]["AGENTTEAMS_COORD_ENCRYPTION"] == "optional"

    # Gate-4 confinement passes for vscode and antigravity
    global_cfg = tmp_path / "global_mcp.json"
    global_cfg.write_text(json.dumps({"mcpServers": {}}), encoding="utf-8")
    ok_vs, reason_vs = _coord_receiver.audit_runtime_confinement(repo, team="vs-team", runtime="vscode")
    assert ok_vs is True, reason_vs
    ok_agy, reason_agy = _coord_receiver.audit_runtime_confinement(
        repo, team="vs-team", runtime="antigravity", global_agy_mcp_path=global_cfg
    )
    assert ok_agy is True, reason_agy

    # Gate-4 refuses --multi-team in .vscode/mcp.json for BOTH runtime="vscode" AND runtime="antigravity"
    data["servers"]["agentteams-coord-vs-team"]["args"].append("--multi-team")
    vscode_mcp.write_text(json.dumps(data), encoding="utf-8")
    ok_mt_vs, reason_mt_vs = _coord_receiver.audit_runtime_confinement(repo, team="vs-team", runtime="vscode")
    assert ok_mt_vs is False
    assert "--multi-team" in reason_mt_vs
    ok_mt_agy, reason_mt_agy = _coord_receiver.audit_runtime_confinement(
        repo, team="vs-team", runtime="antigravity", global_agy_mcp_path=global_cfg
    )
    assert ok_mt_agy is False
    assert "--multi-team" in reason_mt_agy

    # Gate-4 refuses non-list args fail-closed
    data["servers"]["agentteams-coord-vs-team"]["args"] = "--multi-team"
    vscode_mcp.write_text(json.dumps(data), encoding="utf-8")
    ok_bad_args, reason_bad_args = _coord_receiver.audit_runtime_confinement(repo, team="vs-team", runtime="vscode")
    assert ok_bad_args is False
    assert "non-list args" in reason_bad_args

    # Restore clean .vscode/mcp.json and verify python -m agentteams.scan passes cleanly
    data["servers"]["agentteams-coord-vs-team"]["args"] = ["--serve-mcp", "coord", "--project", "${workspaceFolder}"]
    vscode_mcp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    scan_proc = subprocess.run(
        [sys.executable, "-m", "agentteams.scan", str(vscode_mcp)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert scan_proc.returncode == 0, f"scan failed: {scan_proc.stdout}\n{scan_proc.stderr}"
