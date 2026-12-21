"""Unit and integration tests for WS1: H1 loopback/health-probed LS persistence & H2 daemon error surfacing."""

from __future__ import annotations

import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest

from agentteams import _coord_launchd, _coord_runtime, coord, coord_daemon


class _FakeAntigravityLSHandler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        if length:
            self.rfile.read(length)
        if self.path.startswith("/product.v1.ConversationService/"):
            body = json.dumps({"code": "invalid_argument", "message": "missing conversationId"}).encode("utf-8")
            self.send_response(400)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_response(404)
        self.end_headers()

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return


class _PlainHtmlHandler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:  # noqa: N802
        body = b"<html><body>Not Found</body></html>"
        self.send_response(404)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return


def _start_http_server(handler_cls: type[BaseHTTPRequestHandler]) -> tuple[HTTPServer, str]:
    srv = HTTPServer(("127.0.0.1", 0), handler_cls)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, f"127.0.0.1:{port}"


def _unused_port_addr() -> str:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return f"127.0.0.1:{s.getsockname()[1]}"


def test_h1_loopback_validation_rejects_non_loopback(tmp_path: Path) -> None:
    assert _coord_runtime.is_loopback_ls_address("127.0.0.1:61002") is True
    assert _coord_runtime.is_loopback_ls_address("localhost:61002") is True
    assert _coord_runtime.is_loopback_ls_address("[::1]:61002") is True
    assert _coord_runtime.is_loopback_ls_address("169.254.169.254:80") is False
    assert _coord_runtime.is_loopback_ls_address("evil.example.com:443") is False
    assert _coord_runtime.is_loopback_ls_address("0.0.0.0:61002") is False
    assert _coord_runtime.is_loopback_ls_address("https://127.0.0.1:61002") is False

    bus_dir = tmp_path / "bus"
    with pytest.raises(ValueError, match="non-loopback"):
        _coord_runtime.publish_agy_runtime(bus_dir, ls_address="169.254.169.254:80", csrf_token="x")
    with pytest.raises(ValueError, match="non-loopback"):
        _coord_runtime.record_active_session(bus_dir, team="alpha", workspace_root=tmp_path, ls_address="evil.com:443")


def test_h1_health_probe_distinguishes_antigravity_ls_from_generic_or_dead_port() -> None:
    srv_ls, addr_ls = _start_http_server(_FakeAntigravityLSHandler)
    srv_html, addr_html = _start_http_server(_PlainHtmlHandler)
    dead_addr = _unused_port_addr()
    try:
        assert _coord_runtime.probe_antigravity_ls_health(addr_ls, csrf_token="tok") is True
        assert _coord_runtime.probe_antigravity_ls_health(addr_html) is False
        assert _coord_runtime.probe_antigravity_ls_health(dead_addr) is False
        assert _coord_runtime.probe_antigravity_ls_health("evil.com:443") is False
    finally:
        srv_ls.shutdown()
        srv_ls.server_close()
        srv_html.shutdown()
        srv_html.server_close()


def test_h1_dead_port_never_overwrites_reachable_ls_address(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    ws = tmp_path / "repo"
    ws.mkdir()
    srv_ls, live_addr = _start_http_server(_FakeAntigravityLSHandler)
    dead_addr = _unused_port_addr()
    try:
        assert _coord_runtime.record_active_session(
            bus_dir, team="agentteams", workspace_root=ws,
            conversation_id="conv-1", ls_address=live_addr, csrf_token="live-csrf", now=1000.0,
        ) is not None
        # Older MCP process with dead port tries to overwrite both active-session.json and .agy-runtime.json
        assert _coord_runtime.publish_agy_runtime(
            bus_dir, ls_address=dead_addr, csrf_token="stale-csrf", source="old-mcp", now=1010.0,
        ) is None
        _coord_runtime.record_active_session(
            bus_dir, team="agentteams", workspace_root=ws,
            conversation_id="conv-1", ls_address=dead_addr, csrf_token="stale-csrf", now=1020.0,
        )
        rt = _coord_runtime.read_agy_runtime(bus_dir, now=1025.0)
        assert rt is not None
        assert rt["ls_address"] == live_addr
        assert rt["csrf_token"] == "live-csrf"
        sess = json.loads((bus_dir / "agentteams" / "active-session.json").read_text(encoding="utf-8"))
        assert sess["ls_address"] == live_addr
    finally:
        srv_ls.shutdown()
        srv_ls.server_close()


def test_h1_cli_coord_refreshes_live_ls_address_with_g3b_cwd_guard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bus_dir = tmp_path / "bus"
    repo_a = tmp_path / "repo-a"
    repo_b = tmp_path / "repo-b"
    repo_a.mkdir()
    repo_b.mkdir()
    (repo_a / "brief.json").write_text(json.dumps({"project_name": "Alpha", "team_id": "alpha"}), encoding="utf-8")
    (repo_b / "brief.json").write_text(json.dumps({"project_name": "Beta", "team_id": "beta"}), encoding="utf-8")
    at_home = tmp_path / ".agentteams"
    at_home.mkdir()
    teams_file = at_home / "teams.json"
    teams_file.write_text(json.dumps({"teams": {"alpha": str(repo_a), "beta": str(repo_b)}}), encoding="utf-8")
    teams_file.chmod(0o600)

    srv_ls, live_addr = _start_http_server(_FakeAntigravityLSHandler)
    try:
        monkeypatch.setenv("HOME", str(tmp_path))
        monkeypatch.setenv("ANTIGRAVITY_LS_ADDRESS", live_addr)
        monkeypatch.setenv("ANTIGRAVITY_CSRF_TOKEN", "cli-live-csrf")
        monkeypatch.chdir(repo_a)

        # Running `coord inbox --team beta` from repo_a refreshes .agy-runtime.json and alpha only (G3b).
        rc = coord.main(["inbox", "--bus-dir", str(bus_dir), "--team", "beta"])
        assert rc == 0
        rt = _coord_runtime.read_agy_runtime(bus_dir)
        assert rt is not None
        assert rt["ls_address"] == live_addr
        assert rt["csrf_token"] == "cli-live-csrf"
        assert (bus_dir / "alpha" / "active-session.json").is_file()
        assert not (bus_dir / "beta" / "active-session.json").exists()
    finally:
        srv_ls.shutdown()
        srv_ls.server_close()


def test_h1_list_wakeup_candidates_sorts_reachable_first_and_prunes_older_dead(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import os
    import time

    monkeypatch.delenv("ANTIGRAVITY_LS_ADDRESS", raising=False)
    monkeypatch.delenv("ANTIGRAVITY_CSRF_TOKEN", raising=False)
    bus_dir = tmp_path / "bus"
    dead_old = _unused_port_addr()
    dead_newer = _unused_port_addr()
    srv_ls, live_mid = _start_http_server(_FakeAntigravityLSHandler)
    now_ts = time.time()
    try:
        t_dir = bus_dir / "alpha"
        t_dir.mkdir(parents=True)
        old_sess = t_dir / "active-session.json"
        old_sess.write_text(json.dumps({"ls_address": dead_old, "registered_at": now_ts - 200.0}), encoding="utf-8")
        os.utime(old_sess, (now_ts - 200.0, now_ts - 200.0))

        t2_dir = bus_dir / "beta"
        t2_dir.mkdir(parents=True)
        new_sess = t2_dir / "active-session.json"
        new_sess.write_text(json.dumps({"ls_address": dead_newer, "registered_at": now_ts - 10.0}), encoding="utf-8")
        os.utime(new_sess, (now_ts - 10.0, now_ts - 10.0))

        _coord_runtime.publish_agy_runtime(
            bus_dir, ls_address=live_mid, csrf_token="tok-live", source="live", now=now_ts - 50.0
        )
        cands = _coord_runtime.list_wakeup_endpoint_candidates(bus_dir, team="alpha", now=now_ts)
        addrs = [a for a, _ in cands]
        assert addrs[0] == live_mid
        assert dead_old not in addrs  # older dead port pruned once live_mid (now-50) is reachable
        assert dead_newer in addrs  # newer (now-10) kept after live_mid
    finally:
        srv_ls.shutdown()
        srv_ls.server_close()


def test_h2_poll_once_surfaces_handoff_error_over_earlier_gate_failed_and_sanitizes_logs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bus_dir = tmp_path / "bus"
    ws = tmp_path / "ws"
    ws.mkdir()
    new_dir = bus_dir / "alpha" / "new"
    new_dir.mkdir(parents=True)
    (new_dir / "20261221T010000Z-msg1.json").write_text(
        json.dumps({"id": "20261221T010000Z-msg1", "ts": "2026-12-21T01:00:00Z", "from": "im", "to": "alpha", "subject": "S1", "body": "B1", "status": "open"}),
        encoding="utf-8",
    )
    (new_dir / "20261221T020000Z-msg2.json").write_text(
        json.dumps({"id": "20261221T020000Z-msg2", "ts": "2026-12-21T02:00:00Z", "from": "im", "to": "alpha", "subject": "S2", "body": "B2", "status": "open"}),
        encoding="utf-8",
    )

    def fake_sweep(_bus: Path, *, envelope: dict[str, Any], **_kw: Any) -> dict[str, Any]:
        mid = str(envelope["id"])
        if mid.endswith("msg1"):
            return {"team": "alpha", "action": "receiver-gate-failed", "decision": "gate_failed", "gate": 6, "message_id": mid, "reason": "rate limit"}
        return {
            "team": "alpha", "action": "handoff-error", "decision": "gate_failed", "message_id": mid,
            "http_status": 0, "ls_address": "127.0.0.1:61002", "error": "Connection refused",
            "csrf_token": "MUST-NOT-LOG", "body": "SECRET-BODY",
        }

    monkeypatch.setattr(coord_daemon._coord_daemon_receiver, "sweep_d2_d3_receiver", fake_sweep)
    res = coord_daemon.poll_once(
        bus_dir, {"alpha": ws}, dry_run=False, receiver_mode="operator-gated-handoff", receiver_grace_seconds=0.0,
    )
    assert len(res) == 1
    assert res[0]["action"] == "handoff-error"
    assert res[0]["message_id"] == "20261221T020000Z-msg2"
    assert res[0]["http_status"] == 0
    assert len(res[0]["failure_details"]) == 1
    assert res[0]["failure_details"][0]["gate"] == 6

    sanitized = _coord_launchd.sanitize_daemon_log_item({"cycle": 1, **res[0]})
    assert "csrf_token" not in sanitized
    assert "body" not in sanitized
    assert sanitized["http_status"] == 0
    assert sanitized["ls_address"] == "127.0.0.1:61002"
