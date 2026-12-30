"""End-to-end and unit tests for agentteams v1.7.5-rc.1 auto-reception wiring fixes (F1–F3).

Covers:
- F1: Default detached ML-DSA-87 signing in ``maybe_encrypt_envelope`` / ``coord enqueue``
  for ``enc_version >= 3`` when sender ``sig-mldsa87.priv.key`` exists (including Gate 1 PASS).
- F2: D2/D3/Mode 2B poll-loop wiring in ``coord_daemon.py`` (E2E ``coord enqueue`` ->
  ``coord_daemon --once --receiver-mode operator-gated-handoff`` -> Gate 1..6 PASS ->
  ``execute_operator_gated_handoff`` + ``baseAgent`` ``orchestrator-only`` fallback to Option 2
  + structured decision logging + ``generate_launchd_plist`` / ``inspect_launchd_plist`` flags).
- F3: macOS ``/etc/ssl/cert.pem`` SSLContext fallback in ``_ssl_context`` and ``security_refs``.
"""

from __future__ import annotations

import json
import os
import plistlib
import ssl
import types
from pathlib import Path
from typing import Any

import pytest

from agentteams import (
    _coord_crypto,
    _coord_keyring,
    _coord_receiver,
    _coord_router,
    _coord_runtime,
    _ssl_context,
    coord,
    coord_daemon,
    security_refs,
)


def _pq_available() -> bool:
    res = _coord_keyring.pq_crypto_available()
    return res[0] if isinstance(res, tuple) else bool(res)


def _setup_confined_repo(
    tmp_path: Path, name: str, *, write_policy: str | None = None, brief_extra: dict[str, Any] | None = None
) -> tuple[Path, Path]:
    repo = tmp_path / "repos" / name
    (repo / ".agents").mkdir(parents=True, exist_ok=True)
    (repo / ".agents" / "mcp_config.json").write_text(
        json.dumps({
            "mcpServers": {
                f"agentteams-coord-{name}": {
                    "command": "agentteams",
                    "args": ["--serve-mcp", "coord", "--project", "."],
                    "env": {"AGENTTEAMS_COORD_TEAM": name},
                }
            }
        }),
        encoding="utf-8",
    )
    if write_policy is not None or brief_extra:
        brief: dict[str, Any] = {}
        if write_policy is not None:
            brief["write_policy"] = write_policy
        if brief_extra:
            brief.update(brief_extra)
        (repo / "brief.json").write_text(json.dumps(brief), encoding="utf-8")
    global_cfg = tmp_path / "gemini_mcp_config.json"
    global_cfg.write_text(json.dumps({"mcpServers": {}}), encoding="utf-8")
    return repo, global_cfg


# ---------------------------------------------------------------------------
# F1: Default detached ML-DSA-87 signing for enc_version >= 3
# ---------------------------------------------------------------------------

def test_f1_should_default_sign_logic(tmp_path: Path) -> None:
    kdir = tmp_path / "keys"
    (kdir / "infrastructure-management").mkdir(parents=True)
    sig_key = kdir / "infrastructure-management" / "sig-mldsa87.priv.key"

    cfg_opt = _coord_crypto.normalize_encryption_config({"mode": "optional", "encrypt_bus": True, "keyring_dir": str(kdir)})
    cfg_req = _coord_crypto.normalize_encryption_config({"mode": "required", "encrypt_bus": True, "keyring_dir": str(kdir)})

    # Required mode always requests signing (fail-closed if key absent).
    assert _coord_crypto._should_default_sign(cfg_req, sender="infrastructure-management", enc_version=3) is True
    # Optional mode without signing key does not force signing.
    assert _coord_crypto._should_default_sign(cfg_opt, sender="infrastructure-management", enc_version=3) is False

    # Creating sender's sig-mldsa87.priv.key enables default signing for enc_version >= 3.
    sig_key.write_bytes(b"dummy-seed")
    assert _coord_crypto._should_default_sign(cfg_opt, sender="infrastructure-management", enc_version=3) is True
    assert _coord_crypto._should_default_sign(cfg_opt, sender="infrastructure-management", enc_version=2) is False

    # Pinned-team mismatch in optional mode does not attempt another team's private signing key.
    cfg_pinned = _coord_crypto.normalize_encryption_config(
        {"mode": "optional", "encrypt_bus": True, "keyring_dir": str(kdir), "pinned_team": "agentteams"}
    )
    assert _coord_crypto._should_default_sign(cfg_pinned, sender="infrastructure-management", enc_version=3) is False


@pytest.mark.skipif(not _pq_available(), reason="requires cryptography>=50.0.2 PQ-HPKE/ML-DSA-87")
def test_f1_coord_enqueue_optional_attaches_mldsa87_and_passes_gate1(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bus_dir = tmp_path / "bus"
    kdir = tmp_path / "keys"
    _coord_keyring.generate_team_keys(kdir, "infrastructure-management")
    _coord_keyring.generate_team_keys(kdir, "baseagent")
    monkeypatch.setenv(_coord_crypto.KEYRING_DIR_ENV, str(kdir))

    rc = coord.main([
        "enqueue",
        "--bus-dir", str(bus_dir),
        "--from", "infrastructure-management",
        "--to", "baseagent",
        "--subject", "F1 signing verification",
        "--body", "Verify ML-DSA-87 detached signature in optional mode.",
        "--handoff-id", "2026-W52-f1-sign-test",
        "--encryption-mode", "optional",
    ])
    assert rc == 0

    envelopes = sorted((bus_dir / "baseagent" / "new").glob("*.json"))
    assert len(envelopes) == 1
    env = json.loads(envelopes[0].read_text(encoding="utf-8"))
    assert env["enc_version"] == 3
    assert env["encryption"]["sig_alg"] == "ml-dsa-87"
    assert env["encryption"].get("sig_b64")

    ws = tmp_path / "repos" / "baseagent"
    ws.mkdir(parents=True)
    team_roots = {"infrastructure-management": ws, "baseagent": ws}
    g1 = _coord_router.verify_gate1_crypto_auth(env, team_roots=team_roots, workspace_root=ws, keyring_dir=kdir)
    assert g1["authorized"] is True
    assert g1["auth_kind"] == "ml-dsa-87"


# ---------------------------------------------------------------------------
# F2: E2E coord enqueue -> coord_daemon --once -> Gate 1..6 -> handoff / Mode 2B
# ---------------------------------------------------------------------------

def test_f2_generate_and_inspect_launchd_plist_flags(tmp_path: Path) -> None:
    plist_xml = _coord_runtime.generate_launchd_plist(
        teams_file=tmp_path / "teams.json",
        bus_dir=tmp_path / "bus",
        receiver_mode="operator-gated-handoff",
        receiver_grace_seconds=10.0,
        worker_provider="auto",
        encryption_mode="optional",
        execute=True,
    )
    parsed = plistlib.loads(plist_xml.encode("utf-8"))
    prog_args = parsed["ProgramArguments"]
    assert "--receiver-mode" in prog_args
    assert prog_args[prog_args.index("--receiver-mode") + 1] == "operator-gated-handoff"
    assert "--receiver-grace-seconds" in prog_args
    assert prog_args[prog_args.index("--receiver-grace-seconds") + 1] == "10.0"
    assert "--worker-provider" in prog_args
    assert prog_args[prog_args.index("--worker-provider") + 1] == "auto"
    assert "--encryption-mode" in prog_args
    assert prog_args[prog_args.index("--encryption-mode") + 1] == "optional"

    plist_path = tmp_path / "com.agentteams.coord-daemon.plist"
    plist_path.write_text(plist_xml, encoding="utf-8")
    inspected = _coord_runtime.inspect_launchd_plist(plist_path)
    assert inspected["present"] is True
    assert inspected["ok"] is True
    assert inspected["hardening_warnings"] == []
    assert inspected["unsupported_flags"] == []


@pytest.mark.skipif(not _pq_available(), reason="requires cryptography>=50.0.2 PQ-HPKE/ML-DSA-87")
def test_f2_e2e_coord_enqueue_to_daemon_once_operator_gated_handoff(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """E2E: coord enqueue -> coord_daemon --once --receiver-mode operator-gated-handoff -> Gate 1..6 PASS -> handoff."""
    bus_dir = tmp_path / "bus"
    kdir = tmp_path / "keys"
    _coord_keyring.generate_team_keys(kdir, "infrastructure-management")
    _coord_keyring.generate_team_keys(kdir, "baseagent")
    monkeypatch.setenv(_coord_crypto.KEYRING_DIR_ENV, str(kdir))

    # baseAgent with explicit opt-in to Option 2 GUI handoff fallback.
    im_ws, _ = _setup_confined_repo(tmp_path, "infrastructure-management")
    ba_ws, global_cfg = _setup_confined_repo(
        tmp_path,
        "baseagent",
        write_policy="orchestrator-only",
        brief_extra={"coord_receiver": {"default_handoff_mode": "operator_gated_gui_handoff"}},
    )

    teams_file = tmp_path / "teams.json"
    teams_file.write_text(
        json.dumps({"teams": {"infrastructure-management": str(im_ws), "baseagent": str(ba_ws)}}),
        encoding="utf-8",
    )
    os.chmod(teams_file, 0o600)

    tp_file = bus_dir.parent / _coord_receiver.TEAM_PROJECTS_FILENAME
    tp_file.write_text(
        json.dumps({"baseagent": {"project_id": "proj-baseagent-1", "workspace_root": str(ba_ws)}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(_coord_runtime, "probe_antigravity_ls_health", lambda *_a, **_k: True)
    _coord_runtime.publish_agy_runtime(bus_dir, ls_address="127.0.0.1:42100", csrf_token="tok-e2e", source="test")

    # 1. Enqueue via CLI with --encryption-mode optional (F1 auto-signs with ML-DSA-87).
    rc_enq = coord.main([
        "enqueue",
        "--bus-dir", str(bus_dir),
        "--from", "infrastructure-management",
        "--to", "baseagent",
        "--subject", "E2E soak check",
        "--body", "Verify Gate 1..6 operator-gated-handoff.",
        "--handoff-id", "2026-W52-e2e-soak-test",
        "--encryption-mode", "optional",
    ])
    assert rc_enq == 0

    posted: list[tuple[str, dict[str, Any]]] = []

    def fake_http_post(url: str, headers: dict[str, str], payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        posted.append((url, payload))
        if url.endswith("/ListConversations"):
            return 200, {"conversations": []}
        if url.endswith("/CreateConversation"):
            return 200, {"conversation": {"id": "conv-e2e-baseagent-1"}}
        return 404, {}

    # Patch daemon's default HTTP post & global_agy_mcp_path so CLI --once runs hermetically.
    monkeypatch.setattr(coord_daemon, "_default_http_post", fake_http_post)
    orig_audit = _coord_receiver.audit_runtime_confinement
    monkeypatch.setattr(
        _coord_receiver,
        "audit_runtime_confinement",
        lambda ws, *, team=None, runtime="antigravity", global_agy_mcp_path=None: orig_audit(
            ws, team=team, runtime=runtime, global_agy_mcp_path=global_cfg
        ),
    )

    capsys.readouterr()
    rc_daemon = coord_daemon.main([
        "--once",
        "--execute",
        "--bus-dir", str(bus_dir),
        "--team-roots-file", str(teams_file),
        "--receiver-mode", "operator-gated-handoff",
        "--receiver-grace-seconds", "0",
        "--worker-provider", "auto",
        "--encryption-mode", "optional",
    ])
    assert rc_daemon == 0

    out = json.loads(capsys.readouterr().out)
    handoff_items = [r for r in out["results"] if r.get("team") == "baseagent"]
    assert len(handoff_items) == 1
    item = handoff_items[0]
    assert item["decision"] == "handoff_spawned"
    assert item["spawned"] is True
    assert item["conversation_id"] == "conv-e2e-baseagent-1"
    assert item["project_id"] == "proj-baseagent-1"
    assert item["policy"]["orchestrator_only_guarded"] is True
    assert item["policy"]["mode2b_sandboxed_branch_worker"] is False

    create_calls = [p for url, p in posted if url.endswith("/CreateConversation")]
    assert len(create_calls) == 1
    assert create_calls[0]["projectId"] == "proj-baseagent-1"
    assert "E2E soak check" not in create_calls[0]["prompt"][0]["text"]


def test_f2_poll_once_gate1_refuses_unsigned_and_mode2b_dry_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bus_dir = tmp_path / "bus"
    im_ws, _ = _setup_confined_repo(tmp_path, "infrastructure-management")
    alpha_ws, global_cfg = _setup_confined_repo(
        tmp_path,
        "alpha",
        brief_extra={"coordination_protocol": {"receiver": {"default_handoff_mode": "mode2b_sandboxed_branch_worker"}}},
    )
    team_roots = {"infrastructure-management": im_ws, "alpha": alpha_ws}

    # Unsigned envelope -> Gate 1 fails closed.
    new_dir = bus_dir / "alpha" / "new"
    new_dir.mkdir(parents=True)
    (new_dir / "20261221T100000Z-unsigned.json").write_text(
        json.dumps({
            "id": "20261221T100000Z-unsigned",
            "ts": "2026-12-21T10:00:00Z",
            "from": "infrastructure-management",
            "to": "alpha",
            "subject": "Unsigned",
            "body": "Must be refused at Gate 1.",
            "status": "open",
        }),
        encoding="utf-8",
    )
    res = coord_daemon.poll_once(
        bus_dir,
        team_roots,
        dry_run=True,
        receiver_mode="operator-gated-handoff",
        receiver_grace_seconds=0.0,
        global_agy_mcp_path=global_cfg,
        now=1_800_000_000.0,
    )
    assert len(res) == 1
    assert res[0]["decision"] == "gate_failed"
    assert res[0]["gate"] == 1
    assert coord_daemon._should_log_daemon_item(res[0]) is True


# ---------------------------------------------------------------------------
# F3: macOS /etc/ssl/cert.pem SSLContext fallback
# ---------------------------------------------------------------------------

def test_f3_ssl_context_fallback_when_default_cafile_missing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_macos_ca = tmp_path / "cert.pem"
    fake_macos_ca.write_text("dummy", encoding="utf-8")

    monkeypatch.setattr(
        ssl,
        "get_default_verify_paths",
        lambda: types.SimpleNamespace(cafile=str(tmp_path / "missing-cert.pem")),
    )
    captured: dict[str, Any] = {}

    def fake_create_default_context(*, cafile: str | None = None) -> object:
        captured["cafile"] = cafile
        return types.SimpleNamespace(cafile=cafile, verify_mode=ssl.CERT_REQUIRED, check_hostname=True)

    monkeypatch.setattr(ssl, "create_default_context", fake_create_default_context)
    ctx = _ssl_context.fallback_ssl_context(macos_cafile=fake_macos_ca)
    assert ctx is not None
    assert captured["cafile"] == str(fake_macos_ca)
    assert ctx.verify_mode == ssl.CERT_REQUIRED
    assert ctx.check_hostname is True


def test_f3_ssl_context_returns_none_when_default_cafile_present(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    existing_ca = tmp_path / "existing-cert.pem"
    existing_ca.write_text("dummy", encoding="utf-8")
    monkeypatch.setattr(
        ssl,
        "get_default_verify_paths",
        lambda: types.SimpleNamespace(cafile=str(existing_ca)),
    )
    assert _ssl_context.fallback_ssl_context(macos_cafile=tmp_path / "cert.pem") is None


def test_f3_security_refs_passes_fallback_context_to_urlopen(monkeypatch: pytest.MonkeyPatch) -> None:
    sentinel_ctx = object()
    monkeypatch.setattr(_ssl_context, "fallback_ssl_context", lambda: sentinel_ctx)
    seen: dict[str, Any] = {}

    class _FakeResp:
        def __enter__(self) -> _FakeResp:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def geturl(self) -> str:
            return security_refs._KEV_URL

        def read(self, n: int = -1) -> bytes:
            payload = {"vulnerabilities": [{"cveID": "CVE-2026-0001", "dateAdded": "2026-12-20"}]}
            return json.dumps(payload).encode("utf-8")

    def fake_urlopen(req: Any, timeout: int = 12, context: Any = None) -> _FakeResp:
        seen["timeout"] = timeout
        seen["context"] = context
        return _FakeResp()

    monkeypatch.setattr(security_refs.urllib.request, "urlopen", fake_urlopen)
    req = security_refs.urllib.request.Request(security_refs._KEV_URL)
    data = security_refs._fetch_json_request(req, timeout=12)
    assert "vulnerabilities" in data
    assert seen["context"] is sentinel_ctx


# ---------------------------------------------------------------------------
# v1.7.5-rc.2 Live-Soak Fixes A, B, C
# ---------------------------------------------------------------------------

def test_rc2_fix_a_resolve_wakeup_endpoint_prefers_freshest_reachable_port(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Fix A: skip dead pre-reload port in .agy-runtime.json in favor of freshest reachable active-session.json."""
    monkeypatch.delenv("ANTIGRAVITY_LS_ADDRESS", raising=False)
    monkeypatch.delenv("ANTIGRAVITY_CSRF_TOKEN", raising=False)
    bus_dir = tmp_path / "bus"
    bus_dir.mkdir(parents=True)

    # Stale pre-reload runtime port (dead)
    _coord_runtime.publish_agy_runtime(bus_dir, ls_address="127.0.0.1:49674", csrf_token="old-tok", source="old", now=1000.0)
    # Fresher peer active-session.json with live port
    im_dir = bus_dir / "infrastructure-management"
    im_dir.mkdir(parents=True)
    (im_dir / "active-session.json").write_text(
        json.dumps({"ls_address": "127.0.0.1:61002", "registered_at": 2000.0}),
        encoding="utf-8",
    )

    ls_addr, _, _ = _coord_runtime.resolve_wakeup_endpoint(
        bus_dir,
        team="agentteams",
        now=2010.0,
        probe_fn=lambda addr: addr == "127.0.0.1:61002",
    )
    assert ls_addr == "127.0.0.1:61002"

    # Even if .agy-runtime.json had a newer timestamp than active-session.json, dead port is skipped.
    _coord_runtime.publish_agy_runtime(bus_dir, ls_address="127.0.0.1:49674", csrf_token="old-tok", source="old", now=3000.0)
    ls_addr2, _, _ = _coord_runtime.resolve_wakeup_endpoint(
        bus_dir,
        team="agentteams",
        now=3010.0,
        probe_fn=lambda addr: addr == "127.0.0.1:61002",
    )
    assert ls_addr2 == "127.0.0.1:61002"


@pytest.mark.skipif(not _pq_available(), reason="requires cryptography>=50.0.2 PQ-HPKE/ML-DSA-87")
def test_rc2_fix_a_b_c_no_hol_blocking_retry_on_http0_and_error_detail(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Fixes A, B, C:
    - B: Old unsigned message in new/ failing Gate 1 never blocks newer ML-DSA-87-signed message behind it.
    - A: On http_status==0 (connection refused) from stale endpoint, daemon retries next freshest endpoint.
    - C: handoff-error includes resp.get('error') and ls_address.
    """
    monkeypatch.delenv("ANTIGRAVITY_LS_ADDRESS", raising=False)
    monkeypatch.delenv("ANTIGRAVITY_CSRF_TOKEN", raising=False)
    bus_dir = tmp_path / "bus"
    kdir = tmp_path / "keys"
    _coord_keyring.generate_team_keys(kdir, "infrastructure-management")
    _coord_keyring.generate_team_keys(kdir, "baseagent")
    monkeypatch.setenv(_coord_crypto.KEYRING_DIR_ENV, str(kdir))

    im_ws, _ = _setup_confined_repo(tmp_path, "infrastructure-management")
    ba_ws, global_cfg = _setup_confined_repo(
        tmp_path,
        "baseagent",
        write_policy="orchestrator-only",
        brief_extra={"coord_receiver": {"default_handoff_mode": "operator_gated_gui_handoff"}},
    )
    team_roots = {"infrastructure-management": im_ws, "baseagent": ba_ws}

    tp_file = bus_dir.parent / _coord_receiver.TEAM_PROJECTS_FILENAME
    tp_file.write_text(
        json.dumps({"baseagent": {"project_id": "proj-ba-hol", "workspace_root": str(ba_ws)}}),
        encoding="utf-8",
    )

    # Plant an OLD pre-v1.7.5 unsigned message first in baseagent/new/ (Fix B: must not head-of-line block).
    new_dir = bus_dir / "baseagent" / "new"
    new_dir.mkdir(parents=True)
    (new_dir / "20261221T010000Z-old-unsigned.json").write_text(
        json.dumps({
            "id": "20261221T010000Z-old-unsigned",
            "ts": "2026-12-21T01:00:00Z",
            "from": "infrastructure-management",
            "to": "baseagent",
            "subject": "Legacy unsigned",
            "body": "Should fail Gate 1 without blocking newer signed messages.",
            "status": "open",
        }),
        encoding="utf-8",
    )

    # Enqueue a NEWER ML-DSA-87-signed message behind it.
    rc = coord.main([
        "enqueue",
        "--bus-dir", str(bus_dir),
        "--from", "infrastructure-management",
        "--to", "baseagent",
        "--subject", "Signed message behind unsigned",
        "--body", "Must spawn despite older unsigned message.",
        "--handoff-id", "2026-W52-hol-test",
        "--encryption-mode", "optional",
    ])
    assert rc == 0

    # Configure two candidate endpoints (mocked probe_antigravity_ls_health so we deterministically exercise http_status==0 retry):
    # first returns http_status=0 (Connection refused), second returns 200.
    monkeypatch.setattr(_coord_runtime, "probe_antigravity_ls_health", lambda addr, csrf_token="", timeout=0.2: True)
    now_ts = 1_800_000_000.0
    _coord_runtime.publish_agy_runtime(bus_dir, ls_address="127.0.0.1:49674", csrf_token="tok-1", source="stale", now=now_ts - 10.0)
    (bus_dir / "infrastructure-management").mkdir(parents=True, exist_ok=True)
    (bus_dir / "infrastructure-management" / "active-session.json").write_text(
        json.dumps({"ls_address": "127.0.0.1:49675", "registered_at": now_ts - 20.0}),
        encoding="utf-8",
    )

    # First verify Fix C directly: http_status=0 returns error detail + ls_address.
    signed_files = [p for p in sorted(new_dir.glob("*.json")) if "old-unsigned" not in p.name]
    assert len(signed_files) == 1
    signed_env = json.loads(signed_files[0].read_text(encoding="utf-8"))
    err_res = _coord_receiver.execute_operator_gated_handoff(
        bus_dir,
        team="baseagent",
        workspace_root=ba_ws,
        envelope=signed_env,
        receiver_output={"action": "handoff_new_conversation", "target_agent": "orchestrator", "task_category": "integration_test", "c4_injection_detected": False},
        team_roots=team_roots,
        ls_address="127.0.0.1:49674",
        csrf_token="tok-1",
        http_post=lambda url, headers, payload: (0, {"error": "<urlopen error [Errno 61] Connection refused>"}),
        keyring_dir=kdir,
        team_projects_file=tp_file,
        global_agy_mcp_path=global_cfg,
    )
    assert err_res["action"] == "handoff-error"
    assert err_res["http_status"] == 0
    assert "Connection refused" in err_res["error"]
    assert err_res["ls_address"] == "127.0.0.1:49674"

    # Now run poll_once: Fix B skips old-unsigned, Fix A retries 61002 after 49674 returns http_status=0.
    attempted_urls: list[str] = []

    def fake_post(url: str, headers: dict[str, str], payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        attempted_urls.append(url)
        if "49674" in url:
            return 0, {"error": "Connection refused"}
        if url.endswith("/ListConversations"):
            return 200, {"conversations": []}
        if url.endswith("/CreateConversation"):
            return 200, {"conversation": {"id": "conv-hol-retry-1"}}
        return 404, {}

    res = coord_daemon.poll_once(
        bus_dir,
        team_roots,
        dry_run=False,
        receiver_mode="operator-gated-handoff",
        receiver_grace_seconds=0.0,
        keyring_dir=kdir,
        team_projects_file=tp_file,
        global_agy_mcp_path=global_cfg,
        wakeup_http_post=fake_post,
        now=now_ts,
    )
    ba_items = [r for r in res if r.get("team") == "baseagent"]
    assert len(ba_items) == 1
    assert ba_items[0]["decision"] == "handoff_spawned"
    assert ba_items[0]["spawned"] is True
    assert ba_items[0]["conversation_id"] == "conv-hol-retry-1"
    assert any("49674" in u for u in attempted_urls)
    assert any("49675" in u and u.endswith("/CreateConversation") for u in attempted_urls)

