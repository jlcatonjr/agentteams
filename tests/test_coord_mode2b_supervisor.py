"""Tests for H5 — Supervisor-Brokered Mode 2B Execution, Lease Deduplication & Loopback Proxy Confinement."""

from __future__ import annotations

import fcntl
import json
import os
import socket
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from agentteams import (
    _coord_bus,
    _coord_crypto,
    _coord_daemon_receiver,
    _coord_keyring,
    _coord_mode2b,
    _coord_mode2b_supervisor,
    _coord_receiver,
    _coord_worker_sandbox,
)


def _pq_available() -> bool:
    try:
        from cryptography.hazmat.primitives.asymmetric import mlkem  # noqa: F401
        return True
    except ImportError:
        return False


def _make_signed_envelope(
    kdir: Path, *, sender: str, recipient: str, msg_id: str, corr_id: str, subject: str, body: str
) -> dict[str, Any]:
    header = {
        "id": msg_id,
        "ts": "2026-12-21T20:14:50Z",
        "from": sender,
        "to": recipient,
        "handoff_id": corr_id,
        "correlation_id": corr_id,
        "status": "open",
    }
    enc = _coord_crypto.encrypt_payload(
        json.dumps({"subject": subject, "body": body}).encode("utf-8"),
        keyring_dir=kdir,
        recipient=recipient,
        sender=sender,
        header=header,
        sign=True,
        enc_version=3,
    )
    return {**header, "enc_version": 3, "encryption": enc}


def _setup_orchestrator_only_fixture(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    monkeypatch.delenv("ANTIGRAVITY_LS_ADDRESS", raising=False)
    monkeypatch.delenv("ANTIGRAVITY_CSRF_TOKEN", raising=False)
    bus_dir = tmp_path / "bus"
    kdir = tmp_path / "keys"
    _coord_keyring.generate_team_keys(kdir, "infrastructure-management")
    _coord_keyring.generate_team_keys(kdir, "baseagent")
    monkeypatch.setenv(_coord_crypto.KEYRING_DIR_ENV, str(kdir))

    im_ws = tmp_path / "repos" / "infrastructure-management"
    ba_ws = tmp_path / "repos" / "baseagent"
    for ws, slug, brief in (
        (im_ws, "infrastructure-management", {"team_id": "infrastructure-management"}),
        (ba_ws, "baseagent", {"team_id": "baseagent", "write_policy": "orchestrator-only"}),
    ):
        (ws / ".agents").mkdir(parents=True)
        (ws / ".agents" / "mcp_config.json").write_text(
            json.dumps({
                "mcpServers": {
                    f"agentteams-coord-{slug}": {
                        "command": "agentteams",
                        "args": ["--serve-mcp", "coord", "--project", "."],
                        "env": {"AGENTTEAMS_COORD_TEAM": slug},
                    }
                }
            }),
            encoding="utf-8",
        )
        (ws / "brief.json").write_text(json.dumps(brief), encoding="utf-8")

    team_roots = {"infrastructure-management": im_ws, "baseagent": ba_ws}
    tp_file = bus_dir.parent / _coord_receiver.TEAM_PROJECTS_FILENAME
    tp_file.write_text(
        json.dumps({"baseagent": {"project_id": "proj-ba", "workspace_root": str(ba_ws)}}),
        encoding="utf-8",
    )
    global_cfg = tmp_path / "global_mcp.json"
    global_cfg.write_text(json.dumps({"mcpServers": {}}), encoding="utf-8")
    return {
        "bus_dir": bus_dir,
        "kdir": kdir,
        "im_ws": im_ws,
        "ba_ws": ba_ws,
        "team_roots": team_roots,
        "tp_file": tp_file,
        "global_cfg": global_cfg,
    }


@pytest.mark.skipif(not _pq_available(), reason="requires cryptography>=50.0.2 PQ-HPKE/ML-DSA-87")
def test_h5_orchestrator_only_e2e_claim_stdin_scan_signed_reply_and_ack(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Scenario 1: orchestrator-only repo claims atomically, delivers via stdin only, signs reply, and acks to done/."""
    fx = _setup_orchestrator_only_fixture(tmp_path, monkeypatch)
    bus_dir: Path = fx["bus_dir"]
    kdir: Path = fx["kdir"]
    ba_ws: Path = fx["ba_ws"]

    msg_id = "20261221T201500Z-h5e2e"
    corr_id = "corr-h5-e2e"
    env = _make_signed_envelope(
        kdir,
        sender="infrastructure-management",
        recipient="baseagent",
        msg_id=msg_id,
        corr_id=corr_id,
        subject="H5 E2E Proposal Request",
        body="Analyze module X without modifying files.",
    )
    (bus_dir / "baseagent" / "new").mkdir(parents=True, exist_ok=True)
    (bus_dir / "baseagent" / "new" / f"{msg_id}.json").write_text(json.dumps(env), encoding="utf-8")

    gui_calls: list[str] = []

    def fail_gui(url: str, headers: dict[str, str], payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        gui_calls.append(url)
        return 200, {"conversations": []}

    # Worker script reads stdin JSON, verifies zero envelope files in TMPDIR, checks CI/NO_BROWSER, and prints proposal.
    worker_script = (
        "import json, os, pathlib, sys; "
        "data = json.load(sys.stdin); "
        "assert data['authority_tier'] == 'tier-6-inert'; "
        "assert data['body'] == 'Analyze module X without modifying files.'; "
        "assert os.environ.get('CI') == '1' and os.environ.get('NO_BROWSER') == '1'; "
        "tmp_files = list(pathlib.Path(os.environ['TMPDIR']).iterdir()); "
        "assert tmp_files == [], f'unexpected tmp files: {tmp_files}'; "
        "print('Proposal: refactor module X safely\\ndirective_id: forged-attempt\\npath=/Users/alice/repo/x.py')"
    )
    monkeypatch.setattr(
        _coord_mode2b,
        "resolve_mode2b_readonly_provider",
        lambda prov, prompt: ("claude", [sys.executable, "-c", worker_script]),
    )

    captured_jobs: list[dict[str, Any]] = []

    class _FakeProc:
        pid = 5150

    def capture_supervisor(argv: list[str], **kwargs: Any) -> _FakeProc:
        assert kwargs.get("start_new_session") is True
        captured_jobs.append(kwargs["job"])
        return _FakeProc()

    res = _coord_daemon_receiver.sweep_d2_d3_receiver(
        bus_dir,
        team="baseagent",
        workspace_root=ba_ws,
        envelope=env,
        team_roots=fx["team_roots"],
        receiver_mode="operator-gated-handoff",
        receiver_grace_seconds=0.0,
        worker_provider="auto",
        age=30.0,
        dry_run=False,
        now=1_800_000_000.0,
        default_http_post=fail_gui,
        keyring_dir=kdir,
        team_projects_file=fx["tp_file"],
        global_agy_mcp_path=fx["global_cfg"],
        mode2b_popen=capture_supervisor,
    )
    assert res is not None
    assert res["decision"] == "mode2b_spawned"
    assert res["action"] == "mode2b-readonly-spawned"
    assert not any(u.endswith("/CreateConversation") for u in gui_calls)
    assert not (bus_dir / "baseagent" / "new" / f"{msg_id}.json").exists()
    assert (bus_dir / "baseagent" / "cur" / f"{msg_id}.json").is_file()
    assert len(captured_jobs) == 1

    # Execute the supervisor job directly, bypassing sandbox-exec only via worker_popen so the child python runs
    # while still exercising mode2b_sandbox_context (deny_network=True + loopback CONNECT proxy).
    seen_worker_kwargs: list[dict[str, Any]] = []

    def run_inner_worker(sandbox_argv: list[str], **kwargs: Any) -> subprocess.Popen[bytes]:
        seen_worker_kwargs.append({"argv": sandbox_argv, "env": kwargs["env"], "start_new_session": kwargs["start_new_session"]})
        # Verify OS sandbox argv enforces deny_network and loopback port.
        if sys.platform == "darwin":
            assert sandbox_argv[0].endswith("sandbox-exec")
            assert "(deny network*)" in sandbox_argv[2]
            assert "localhost:" in sandbox_argv[2]
        sep_idx = sandbox_argv.index("--")
        inner = sandbox_argv[sep_idx + 1 :]
        return subprocess.Popen(inner, **kwargs)

    rc = _coord_mode2b_supervisor.run_mode2b_supervisor_job(
        captured_jobs[0],
        timeout_seconds=30.0,
        worker_popen=run_inner_worker,
    )
    assert rc == 0
    assert seen_worker_kwargs[0]["start_new_session"] is True
    assert seen_worker_kwargs[0]["env"]["CI"] == "1"
    assert seen_worker_kwargs[0]["env"]["NO_BROWSER"] == "1"
    assert seen_worker_kwargs[0]["env"]["HTTPS_PROXY"].startswith("http://127.0.0.1:")

    # Original message moved from cur/ to done/.
    assert not (bus_dir / "baseagent" / "cur" / f"{msg_id}.json").exists()
    assert (bus_dir / "baseagent" / "done" / f"{msg_id}.json").is_file()

    # Signed ML-DSA-87 reply enqueued back to infrastructure-management with Tier-6 framing and pinned metadata.
    replies = list((bus_dir / "infrastructure-management" / "new").glob("*.json"))
    assert len(replies) == 1
    raw_reply = json.loads(replies[0].read_text(encoding="utf-8"))
    assert raw_reply["in_reply_to"] == msg_id
    assert raw_reply["correlation_id"] == corr_id
    assert raw_reply["handoff_id"] == corr_id
    assert raw_reply["status"] == "closed"
    dec_reply = _coord_bus.decrypt_envelope(
        raw_reply, keyring_dir=kdir, team="infrastructure-management",
        mode="optional", pinned_team="infrastructure-management",
    )
    assert dec_reply.get("signature_verified") is True
    assert "[untrusted_worker_output" in dec_reply["body"]
    assert "[stripped-embedded-claim]" in dec_reply["body"]
    assert "/Users/alice/" not in dec_reply["body"]
    assert "~/repo/x.py" in dec_reply["body"]


@pytest.mark.skipif(not _pq_available(), reason="requires cryptography>=50.0.2 PQ-HPKE/ML-DSA-87")
def test_h5_second_poll_cycle_while_locked_does_not_duplicate_or_fall_through_to_gui(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Scenario 2: active per-team flock blocks duplicate spawn and never falls through to GUI CreateConversation."""
    fx = _setup_orchestrator_only_fixture(tmp_path, monkeypatch)
    bus_dir: Path = fx["bus_dir"]
    kdir: Path = fx["kdir"]
    ba_ws: Path = fx["ba_ws"]

    msg_id = "20261221T201600Z-h5lock"
    env = _make_signed_envelope(
        kdir,
        sender="infrastructure-management",
        recipient="baseagent",
        msg_id=msg_id,
        corr_id="corr-h5-lock",
        subject="Lock dedup test",
        body="Body",
    )
    (bus_dir / "baseagent" / "new").mkdir(parents=True, exist_ok=True)
    (bus_dir / "baseagent" / "new" / f"{msg_id}.json").write_text(json.dumps(env), encoding="utf-8")

    monkeypatch.setattr(
        _coord_mode2b,
        "resolve_mode2b_readonly_provider",
        lambda prov, prompt: ("claude", ["/usr/bin/true", prompt]),
    )
    gui_calls: list[str] = []

    def fail_gui(url: str, headers: dict[str, str], payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        gui_calls.append(url)
        return 200, {"conversations": []}

    spawns: list[Any] = []
    lock_path = bus_dir / "baseagent" / _coord_mode2b_supervisor.MODE2B_LOCK_FILENAME
    lock_fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        res = _coord_daemon_receiver.sweep_d2_d3_receiver(
            bus_dir,
            team="baseagent",
            workspace_root=ba_ws,
            envelope=env,
            team_roots=fx["team_roots"],
            receiver_mode="operator-gated-handoff",
            receiver_grace_seconds=0.0,
            worker_provider="auto",
            age=30.0,
            dry_run=False,
            now=1_800_000_000.0,
            default_http_post=fail_gui,
            keyring_dir=kdir,
            team_projects_file=fx["tp_file"],
            global_agy_mcp_path=fx["global_cfg"],
            mode2b_popen=lambda *a, **kw: spawns.append((a, kw)),
        )
    finally:
        os.close(lock_fd)

    assert res is not None
    assert res["decision"] == "skipped_policy"
    assert res["reason"] == "worker-busy"
    assert spawns == []
    assert not any(u.endswith("/CreateConversation") for u in gui_calls)


@pytest.mark.skipif(not _pq_available(), reason="requires cryptography>=50.0.2 PQ-HPKE/ML-DSA-87")
def test_h5_worker_nonzero_exit_and_timeout_log_sanitized_error_and_nack(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Scenario 3: non-zero exit & timeout invoke killpg, log Rule S-1 sanitized mode2b-error, and nack cleanly."""
    fx = _setup_orchestrator_only_fixture(tmp_path, monkeypatch)
    bus_dir: Path = fx["bus_dir"]
    kdir: Path = fx["kdir"]
    ba_ws: Path = fx["ba_ws"]

    # 3a. Non-zero exit with a secret in stderr -> secret redacted in coord-daemon.err.log, message nacked.
    msg_id_err = "20261221T201700Z-h5err"
    env_err = _make_signed_envelope(
        kdir, sender="infrastructure-management", recipient="baseagent",
        msg_id=msg_id_err, corr_id="corr-err", subject="Err", body="SecretBodyMarker",
    )
    (bus_dir / "baseagent" / "cur").mkdir(parents=True, exist_ok=True)
    env_err["claimed_by"] = "mode2b-inst-1"
    env_err["attempt"] = 1
    (bus_dir / "baseagent" / "cur" / f"{msg_id_err}.json").write_text(json.dumps(env_err), encoding="utf-8")

    def run_inner(sandbox_argv: list[str], **kwargs: Any) -> subprocess.Popen[bytes]:
        sep_idx = sandbox_argv.index("--")
        return subprocess.Popen(sandbox_argv[sep_idx + 1 :], **kwargs)

    job_err = {
        "bus_dir": str(bus_dir),
        "team": "baseagent",
        "workspace_root": str(ba_ws),
        "msg_id": msg_id_err,
        "instance": "mode2b-inst-1",
        "attempt": 1,
        "provider": "wasm",
        "inner_argv": [sys.executable, "-c", "import sys; print('failed token=sk-ant-1234567890abcdef', file=sys.stderr); sys.exit(2)"],
        "readonly": True,
        "keyring_dir": str(kdir),
        "encryption_mode": "optional",
    }
    rc_err = _coord_mode2b_supervisor.run_mode2b_supervisor_job(job_err, timeout_seconds=10.0, worker_popen=run_inner)
    assert rc_err == 1
    assert not (bus_dir / "baseagent" / "cur" / f"{msg_id_err}.json").exists()
    assert (bus_dir / "baseagent" / "new" / f"{msg_id_err}.json").is_file()

    err_log = (bus_dir / _coord_mode2b_supervisor.MODE2B_ERR_LOG_FILENAME).read_text(encoding="utf-8")
    assert "mode2b-error" in err_log
    assert "sk-ant-1234567890abcdef" not in err_log
    assert "SecretBodyMarker" not in err_log
    assert "[REDACTED]" in err_log

    # 3b. Timeout -> invokes killpg and nacks to dlq/ when at WORKER_MAX_ATTEMPTS.
    msg_id_to = "20261221T201701Z-h5to"
    env_to = _make_signed_envelope(
        kdir, sender="infrastructure-management", recipient="baseagent",
        msg_id=msg_id_to, corr_id="corr-to", subject="Timeout", body="Body",
    )
    env_to["claimed_by"] = "mode2b-inst-2"
    env_to["attempt"] = _coord_mode2b_supervisor.WORKER_MAX_ATTEMPTS
    (bus_dir / "baseagent" / "cur" / f"{msg_id_to}.json").write_text(json.dumps(env_to), encoding="utf-8")

    killed_groups: list[tuple[int, int]] = []
    orig_signal_group = _coord_mode2b_supervisor._signal_group

    def track_killpg(pid: int, sig: int) -> None:
        killed_groups.append((pid, sig))
        orig_signal_group(pid, sig)

    monkeypatch.setattr(_coord_mode2b_supervisor, "_signal_group", track_killpg)
    job_to = {
        "bus_dir": str(bus_dir),
        "team": "baseagent",
        "workspace_root": str(ba_ws),
        "msg_id": msg_id_to,
        "instance": "mode2b-inst-2",
        "attempt": _coord_mode2b_supervisor.WORKER_MAX_ATTEMPTS,
        "provider": "wasm",
        "inner_argv": [sys.executable, "-c", "import time; time.sleep(30)"],
        "readonly": True,
        "keyring_dir": str(kdir),
        "encryption_mode": "optional",
    }
    rc_to = _coord_mode2b_supervisor.run_mode2b_supervisor_job(job_to, timeout_seconds=0.3, worker_popen=run_inner)
    assert rc_to == 1
    assert killed_groups, "expected os.killpg to be invoked on timeout"
    assert not (bus_dir / "baseagent" / "cur" / f"{msg_id_to}.json").exists()
    assert (bus_dir / "baseagent" / "dlq" / f"{msg_id_to}.json").is_file()


def _send_connect(port: int, request_line: str) -> str:
    with socket.create_connection(("127.0.0.1", port), timeout=5) as s:
        s.sendall(f"{request_line}\r\nHost: test\r\n\r\n".encode("latin-1"))
        return s.recv(4096).decode("latin-1", errors="replace")


def test_h5_loopback_connect_proxy_cwe918_and_unconditional_deny_network(tmp_path: Path) -> None:
    """Scenario 4: CONNECT proxy allows host:443, rejects unlisted hosts/non-443/private+metadata IPs, and enforces deny_network=True."""
    # Fake DNS resolver returning a public IP for api.anthropic.com and blocked IPs for SSRF hosts.
    dns_map: dict[str, str] = {
        "api.anthropic.com": "93.184.216.34",
        "meta.evil.test": "169.254.169.254",
        "loop.evil.test": "127.0.0.1",
        "rfc1918.evil.test": "10.0.0.1",
    }

    def fake_resolver(host: str, port: int) -> list[Any]:
        ip = dns_map.get(host, host)
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port))]

    connected_targets: list[tuple[str, int]] = []

    def fake_connector(addr: tuple[str, int], timeout: float) -> socket.socket:
        connected_targets.append(addr)
        a, b = socket.socketpair()
        b.close()
        return a

    allow = frozenset({
        "api.anthropic.com:443",
        "meta.evil.test:443",
        "loop.evil.test:443",
        "rfc1918.evil.test:443",
        "169.254.169.254:443",
        "127.0.0.1:443",
        "10.0.0.1:443",
    })
    with _coord_worker_sandbox.mode2b_egress_proxy(
        allow=allow, resolver=fake_resolver, connector=fake_connector
    ) as port:
        # Allowed host:443 with public IP -> 200 Connection established.
        resp_ok = _send_connect(port, "CONNECT api.anthropic.com:443 HTTP/1.1")
        assert resp_ok.startswith("HTTP/1.1 200")
        assert connected_targets == [("93.184.216.34", 443)]

        # Unlisted host -> 403.
        assert _send_connect(port, "CONNECT evil.example.com:443 HTTP/1.1").startswith("HTTP/1.1 403")
        # Non-443 port -> 403.
        assert _send_connect(port, "CONNECT api.anthropic.com:80 HTTP/1.1").startswith("HTTP/1.1 403")
        # Direct & DNS-resolved CWE-918 SSRF targets -> 403.
        for blocked_host in (
            "169.254.169.254",
            "127.0.0.1",
            "10.0.0.1",
            "meta.evil.test",
            "loop.evil.test",
            "rfc1918.evil.test",
        ):
            assert _send_connect(port, f"CONNECT {blocked_host}:443 HTTP/1.1").startswith("HTTP/1.1 403")

    # Verify mode2b_sandbox_context enforces deny_network=True with allow_loopback_port=<port> on macOS
    # and allow_loopback_port=None for offline wasm.
    if sys.platform == "darwin":
        ws = tmp_path / "ws"
        ws.mkdir()
        tdir = tmp_path / "tmp"
        tdir.mkdir()
        with _coord_worker_sandbox.mode2b_sandbox_context(
            ["/usr/bin/true"], workspace_root=ws, tmp_dir=tdir, provider="claude", readonly=True,
        ) as (argv_net, env_net, proxy_port):
            assert proxy_port is not None
            assert env_net["HTTPS_PROXY"] == f"http://127.0.0.1:{proxy_port}"
            assert "(deny network*)" in argv_net[2]
            assert f"localhost:{proxy_port}" in argv_net[2]

        with _coord_worker_sandbox.mode2b_sandbox_context(
            ["/usr/bin/true"], workspace_root=ws, tmp_dir=tdir, provider="wasm", readonly=True,
        ) as (argv_wasm, env_wasm, wasm_port):
            assert wasm_port is None
            assert "(deny network*)" in argv_wasm[2]
            assert "localhost:" not in argv_wasm[2]
            assert "HTTPS_PROXY" not in env_wasm
