"""Unit and regression tests for agentteams v1.7.9 R1-R4:
Existing-Agent Discovery, Multi-LS GUI Routing & Supervisor Pointer Verification.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from agentteams import (
    _coord_bus,
    _coord_crypto,
    _coord_daemon_receiver,
    _coord_identity,
    _coord_keyring,
    _coord_mode2b,
    _coord_mode2b_supervisor,
    _coord_receiver,
    _coord_router,
    _coord_runtime,
    _coord_stale_watchdog,
    coord_daemon,
)
from agentteams.mcp_servers import coord as coord_mcp
from agentteams.mcp_servers._stdio import ToolError


def _pq_available() -> bool:
    res = _coord_keyring.pq_crypto_available()
    return res[0] if isinstance(res, tuple) else bool(res)


_REQUIRE_PQ = pytest.mark.skipif(not _pq_available(), reason="requires cryptography>=50.0.2 PQ-HPKE/ML-DSA-87")


def _setup_confined_repo(
    tmp_path: Path,
    name: str,
    *,
    write_policy: str | None = None,
    authorized_managers: list[str] | None = None,
    brief_extra: dict[str, Any] | None = None,
) -> Path:
    repo = tmp_path / "home" / "githubrepositories" / name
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
    brief: dict[str, Any] = {"team_id": name}
    if write_policy is not None:
        brief["write_policy"] = write_policy
    if brief_extra:
        brief.update(brief_extra)
    (repo / "brief.json").write_text(json.dumps(brief), encoding="utf-8")
    if authorized_managers is not None:
        refs = repo / "references"
        refs.mkdir(parents=True, exist_ok=True)
        (refs / "authorized-managers.txt").write_text("\n".join(authorized_managers) + "\n", encoding="utf-8")
    return repo


def _make_signed_env(
    kdir: Path,
    *,
    sender: str,
    recipient: str,
    msg_id: str,
    corr_id: str,
    subject: str = "Spec",
    body: str = "Please review.",
    artifacts: list[dict[str, str]] | None = None,
    message_type: str = "proposal",
) -> dict[str, Any]:
    header: dict[str, Any] = {
        "id": msg_id,
        "ts": "2026-12-22T18:30:00Z",
        "from": sender,
        "to": recipient,
        "handoff_id": corr_id,
        "correlation_id": corr_id,
        "message_type": message_type,
        "status": "open",
    }
    plain: dict[str, Any] = {"subject": subject, "body": body}
    if artifacts is not None:
        header["artifacts"] = artifacts
        plain["artifacts"] = artifacts
    enc = _coord_crypto.encrypt_payload(
        json.dumps(plain).encode("utf-8"),
        keyring_dir=kdir,
        recipient=recipient,
        sender=sender,
        header=header,
        sign=True,
        enc_version=3,
    )
    return {**header, "enc_version": 3, "encryption": enc}


# ---------------------------------------------------------------------------
# R1 Tests: orchestrator-only GUI routing, C-3 non-widening, plan-only lock & narrow fallback
# ---------------------------------------------------------------------------


@_REQUIRE_PQ
def test_r1_orchestrator_only_with_verified_project_id_routes_to_visible_gui_plan_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ANTIGRAVITY_LS_ADDRESS", raising=False)
    monkeypatch.delenv("ANTIGRAVITY_CSRF_TOKEN", raising=False)
    monkeypatch.setattr(_coord_runtime, "_is_tcp_endpoint_reachable", lambda addr, timeout=0.25: False)

    bus_dir = tmp_path / "bus"
    kdir = tmp_path / "keys"
    _coord_keyring.generate_team_keys(kdir, "infrastructure-management")
    _coord_keyring.generate_team_keys(kdir, "baseagent")
    monkeypatch.setenv(_coord_crypto.KEYRING_DIR_ENV, str(kdir))

    im_ws = _setup_confined_repo(tmp_path, "infrastructure-management")
    # baseagent has write_policy == "orchestrator-only" AND rosters infrastructure-management,
    # with NO explicit default_handoff_mode in brief.json.
    ba_ws = _setup_confined_repo(
        tmp_path,
        "baseagent",
        write_policy="orchestrator-only",
        authorized_managers=["infrastructure-management"],
    )
    global_cfg = tmp_path / "global_mcp.json"
    global_cfg.write_text(json.dumps({"mcpServers": {}}), encoding="utf-8")
    tp_file = tmp_path / "team-projects.json"
    tp_file.write_text(
        json.dumps({"baseagent": {"project_id": "93a128c5-3749-4583-849c-e6b166811203", "workspace_root": str(ba_ws)}}),
        encoding="utf-8",
    )
    _coord_runtime.publish_agy_runtime(bus_dir, ls_address="127.0.0.1:50101", csrf_token="tok-1", source="test", now=1000.0)

    create_payloads: list[dict[str, Any]] = []

    def fake_post(url: str, headers: dict[str, str], payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        if url.endswith("/ListConversations"):
            return 200, {"conversations": []}
        if url.endswith("/CreateConversation"):
            create_payloads.append(payload)
            return 200, {"conversation": {"id": "conv-gui-ba-1"}}
        return 404, {}

    env = _make_signed_env(
        kdir, sender="infrastructure-management", recipient="baseagent",
        msg_id="20261222T183500Z-r1ok", corr_id="2026-W51-r1-gui",
    )
    res = _coord_daemon_receiver.sweep_d2_d3_receiver(
        bus_dir,
        team="baseagent",
        workspace_root=ba_ws,
        envelope=env,
        team_roots={"infrastructure-management": im_ws, "baseagent": ba_ws},
        receiver_mode="operator-gated-handoff",
        receiver_grace_seconds=0.0,
        worker_provider="auto",
        age=20.0,
        dry_run=False,
        now=1020.0,
        default_http_post=fake_post,
        keyring_dir=kdir,
        team_projects_file=tp_file,
        global_agy_mcp_path=global_cfg,
    )
    assert res is not None
    assert res["decision"] == "handoff_spawned"
    assert res["spawned"] is True
    assert res["conversation_id"] == "conv-gui-ba-1"
    # Plan-only lock: even with rostered_manager=True, orchestrator-only forces plan-only!
    assert res["rostered_manager"] is True
    assert res["execution_mode"] == "plan-only"
    assert len(create_payloads) == 1
    assert create_payloads[0]["permissionMode"] == "plan-only"
    assert create_payloads[0]["projectId"] == "93a128c5-3749-4583-849c-e6b166811203"
    assert "role:orchestrator" in create_payloads[0]["tags"]
    assert "thread:2026-W51-r1-gui" in create_payloads[0]["tags"]


@_REQUIRE_PQ
def test_r1_fallbacks_and_non_widening_and_gate1_no_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ANTIGRAVITY_LS_ADDRESS", raising=False)
    monkeypatch.delenv("ANTIGRAVITY_CSRF_TOKEN", raising=False)
    monkeypatch.setattr(_coord_runtime, "_is_tcp_endpoint_reachable", lambda addr, timeout=0.25: False)

    bus_dir = tmp_path / "bus"
    kdir = tmp_path / "keys"
    _coord_keyring.generate_team_keys(kdir, "infrastructure-management")
    _coord_keyring.generate_team_keys(kdir, "baseagent")
    monkeypatch.setenv(_coord_crypto.KEYRING_DIR_ENV, str(kdir))

    im_ws = _setup_confined_repo(tmp_path, "infrastructure-management")
    ba_ws = _setup_confined_repo(tmp_path, "baseagent", write_policy="orchestrator-only")
    global_cfg = tmp_path / "global_mcp.json"
    global_cfg.write_text(json.dumps({"mcpServers": {}}), encoding="utf-8")
    team_roots = {"infrastructure-management": im_ws, "baseagent": ba_ws}

    monkeypatch.setattr(
        _coord_mode2b,
        "resolve_mode2b_readonly_provider",
        lambda prov, prompt: ("claude", ["/usr/bin/true", prompt]),
    )
    m2b_spawns: list[dict[str, Any]] = []

    class _FakeProc:
        pid = 7777

    def fake_popen(argv: list[str], **kwargs: Any) -> _FakeProc:
        m2b_spawns.append(kwargs["job"])
        return _FakeProc()

    # 1. Missing project_id -> falls back fail-closed to read-only Mode 2B.
    env1 = _make_signed_env(
        kdir, sender="infrastructure-management", recipient="baseagent",
        msg_id="20261222T183600Z-r1nopid", corr_id="corr-r1-nopid",
    )
    (bus_dir / "baseagent" / "new").mkdir(parents=True, exist_ok=True)
    (bus_dir / "baseagent" / "new" / f"{env1['id']}.json").write_text(json.dumps(env1), encoding="utf-8")
    res_nopid = _coord_daemon_receiver.sweep_d2_d3_receiver(
        bus_dir, team="baseagent", workspace_root=ba_ws, envelope=env1,
        team_roots=team_roots, receiver_mode="operator-gated-handoff",
        receiver_grace_seconds=0.0, worker_provider="auto", age=15.0,
        dry_run=False, now=2000.0,
        default_http_post=lambda u, h, p: (200, {"conversations": []}),
        keyring_dir=kdir, team_projects_file=tmp_path / "missing-tp.json",
        global_agy_mcp_path=global_cfg, mode2b_popen=fake_popen,
    )
    assert res_nopid is not None
    assert res_nopid["decision"] == "mode2b_spawned"
    assert res_nopid["readonly"] is True
    assert len(m2b_spawns) == 1

    # 2. Verified project_id present, but ALL LS endpoints return http_status == 0 -> falls back to read-only Mode 2B.
    tp_file = tmp_path / "team-projects.json"
    tp_file.write_text(
        json.dumps({"baseagent": {"project_id": "proj-ba-1", "workspace_root": str(ba_ws)}}),
        encoding="utf-8",
    )
    _coord_runtime.publish_agy_runtime(bus_dir, ls_address="127.0.0.1:50111", csrf_token="t1", source="test", now=2000.0)
    (bus_dir / "infrastructure-management").mkdir(parents=True, exist_ok=True)
    (bus_dir / "infrastructure-management" / "active-session.json").write_text(
        json.dumps({"ls_address": "127.0.0.1:50112", "registered_at": 1995.0}), encoding="utf-8"
    )
    env2 = _make_signed_env(
        kdir, sender="infrastructure-management", recipient="baseagent",
        msg_id="20261222T183601Z-r1ls0", corr_id="corr-r1-ls0",
    )
    (bus_dir / "baseagent" / "new" / f"{env2['id']}.json").write_text(json.dumps(env2), encoding="utf-8")
    tried_create_urls: list[str] = []

    def all_down_post(url: str, headers: dict[str, str], payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        if url.endswith("/CreateConversation"):
            tried_create_urls.append(url)
        return 0, {"error": "Connection refused"}

    res_ls0 = _coord_daemon_receiver.sweep_d2_d3_receiver(
        bus_dir, team="baseagent", workspace_root=ba_ws, envelope=env2,
        team_roots=team_roots, receiver_mode="operator-gated-handoff",
        receiver_grace_seconds=0.0, worker_provider="auto", age=15.0,
        dry_run=False, now=2010.0, default_http_post=all_down_post,
        keyring_dir=kdir, team_projects_file=tp_file,
        global_agy_mcp_path=global_cfg, mode2b_popen=fake_popen,
    )
    assert res_ls0 is not None
    assert res_ls0["decision"] == "mode2b_spawned"
    assert res_ls0["readonly"] is True
    assert len(tried_create_urls) == 2
    assert len(m2b_spawns) == 2

    # 3. Gate 1 failure (unsigned / forged) -> gate_failed with ZERO Mode 2B fallback!
    unsigned_env = {
        "id": "20261222T183602Z-unsigned",
        "ts": "2026-12-22T18:36:02Z",
        "from": "infrastructure-management",
        "to": "baseagent",
        "correlation_id": "corr-unsigned",
        "subject": "Forged",
        "body": "Must not spawn Mode 2B",
        "status": "open",
    }
    res_g1 = _coord_daemon_receiver.sweep_d2_d3_receiver(
        bus_dir, team="baseagent", workspace_root=ba_ws, envelope=unsigned_env,
        team_roots=team_roots, receiver_mode="operator-gated-handoff",
        receiver_grace_seconds=0.0, worker_provider="auto", age=15.0,
        dry_run=False, now=2020.0, default_http_post=all_down_post,
        keyring_dir=kdir, team_projects_file=tp_file,
        global_agy_mcp_path=global_cfg, mode2b_popen=fake_popen,
    )
    assert res_g1 is not None
    assert res_g1["decision"] == "gate_failed"
    assert res_g1["gate"] == 1
    assert len(m2b_spawns) == 2  # unchanged!

    # 4. C-3 Non-widening: brief operator_gated_gui_handoff=False disables GUI; brief True cannot widen host readonly-only.
    ba_no_gui = _setup_confined_repo(
        tmp_path,
        "baseagent-nogui",
        write_policy="orchestrator-only",
        brief_extra={"coord_receiver": {"operator_gated_gui_handoff": False}},
    )
    pol_narrowed = _coord_router.resolve_receiver_policy(ba_no_gui, host_mode2b=True, host_gui_handoff=True)
    assert pol_narrowed["operator_gated_gui_handoff"] is False
    assert pol_narrowed["selected_mode"] == "passive"

    ba_try_widen = _setup_confined_repo(
        tmp_path,
        "baseagent-widen",
        write_policy="orchestrator-only",
        brief_extra={"coord_receiver": {"operator_gated_gui_handoff": True, "default_handoff_mode": "operator_gated_gui_handoff"}},
    )
    pol_host_ro = _coord_router.resolve_receiver_policy(ba_try_widen, host_mode2b=True, host_gui_handoff=False)
    assert pol_host_ro["operator_gated_gui_handoff"] is False
    assert pol_host_ro["selected_mode"] == "passive"


# ---------------------------------------------------------------------------
# R2 Tests: Multi-LS discovery, score==2 deferral, 3-attempt loop-breaker, serialization & I-1
# ---------------------------------------------------------------------------


@_REQUIRE_PQ
def test_r2_multi_ls_discovery_and_score2_deferral_without_spawn(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ANTIGRAVITY_LS_ADDRESS", raising=False)
    monkeypatch.delenv("ANTIGRAVITY_CSRF_TOKEN", raising=False)
    monkeypatch.setattr(_coord_runtime, "_is_tcp_endpoint_reachable", lambda addr, timeout=0.25: False)

    bus_dir = tmp_path / "bus"
    kdir = tmp_path / "keys"
    _coord_keyring.generate_team_keys(kdir, "infrastructure-management")
    _coord_keyring.generate_team_keys(kdir, "baseagent")
    monkeypatch.setenv(_coord_crypto.KEYRING_DIR_ENV, str(kdir))

    im_ws = _setup_confined_repo(tmp_path, "infrastructure-management")
    ba_ws = _setup_confined_repo(tmp_path, "baseagent", write_policy="orchestrator-only")
    global_cfg = tmp_path / "global_mcp.json"
    global_cfg.write_text(json.dumps({"mcpServers": {}}), encoding="utf-8")
    tp_file = tmp_path / "team-projects.json"
    tp_file.write_text(
        json.dumps({"baseagent": {"project_id": "proj-ba-multi", "workspace_root": str(ba_ws)}}),
        encoding="utf-8",
    )

    # Endpoint 1 (50201) has empty conversations; Endpoint 2 (50202) has a RUNNING conversation for proj-ba-multi!
    _coord_runtime.publish_agy_runtime(bus_dir, ls_address="127.0.0.1:50201", csrf_token="t1", source="w1", now=3000.0)
    (bus_dir / "infrastructure-management").mkdir(parents=True, exist_ok=True)
    (bus_dir / "infrastructure-management" / "active-session.json").write_text(
        json.dumps({"ls_address": "127.0.0.1:50202", "registered_at": 2990.0}), encoding="utf-8"
    )

    create_called = False

    def multi_ls_post(url: str, headers: dict[str, str], payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        nonlocal create_called
        if url.endswith("/CreateConversation"):
            create_called = True
            return 200, {"conversation": {"id": "should-not-spawn"}}
        if "50201" in url and url.endswith("/ListConversations"):
            return 200, {"conversations": []}
        if "50202" in url and url.endswith("/ListConversations"):
            return 200, {
                "conversations": [
                    {
                        "id": "conv-busy-on-ep2",
                        "projectId": "proj-ba-multi",
                        "annotations": {"archived": False},
                        "state": {"runState": "RUN_STATE_RUNNING"},
                        "tags": ["role:orchestrator"],
                    }
                ]
            }
        return 404, {}

    env = _make_signed_env(
        kdir, sender="infrastructure-management", recipient="baseagent",
        msg_id="20261222T183700Z-r2busy", corr_id="corr-r2-new-thread",
    )
    res = _coord_daemon_receiver.sweep_d2_d3_receiver(
        bus_dir, team="baseagent", workspace_root=ba_ws, envelope=env,
        team_roots={"infrastructure-management": im_ws, "baseagent": ba_ws},
        receiver_mode="operator-gated-handoff", receiver_grace_seconds=0.0,
        worker_provider="auto", age=20.0, dry_run=False, now=3010.0,
        default_http_post=multi_ls_post, keyring_dir=kdir,
        team_projects_file=tp_file, global_agy_mcp_path=global_cfg,
    )
    assert res is not None
    assert res["decision"] == "skipped_policy"
    assert res["action"] == "defer-busy-orchestrator"
    assert res["retry_after_seconds"] == 30
    assert res["conversation_id"] == "conv-busy-on-ep2"
    assert create_called is False


@_REQUIRE_PQ
def test_r2_attempt_tracker_backoff_survives_reap_emits_single_notice_and_no_hol_blocking(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ANTIGRAVITY_LS_ADDRESS", raising=False)
    monkeypatch.delenv("ANTIGRAVITY_CSRF_TOKEN", raising=False)
    monkeypatch.setattr(_coord_runtime, "_is_tcp_endpoint_reachable", lambda addr, timeout=0.25: False)

    bus_dir = tmp_path / "bus"
    kdir = tmp_path / "keys"
    _coord_keyring.generate_team_keys(kdir, "infrastructure-management")
    _coord_keyring.generate_team_keys(kdir, "baseagent")
    monkeypatch.setenv(_coord_crypto.KEYRING_DIR_ENV, str(kdir))

    im_ws = _setup_confined_repo(tmp_path, "infrastructure-management")
    ba_ws = _setup_confined_repo(tmp_path, "baseagent", write_policy="orchestrator-only")
    team_roots = {"infrastructure-management": im_ws, "baseagent": ba_ws}
    global_cfg = tmp_path / "global_mcp.json"
    global_cfg.write_text(json.dumps({"mcpServers": {}}), encoding="utf-8")
    tp_file = tmp_path / "team-projects.json"
    tp_file.write_text(
        json.dumps({"baseagent": {"project_id": "proj-ba-loop", "workspace_root": str(ba_ws)}}),
        encoding="utf-8",
    )
    t0 = 1_800_000_000.0
    _coord_runtime.publish_agy_runtime(bus_dir, ls_address="127.0.0.1:50301", csrf_token="t1", source="w1", now=t0)

    env1 = _make_signed_env(
        kdir, sender="infrastructure-management", recipient="baseagent",
        msg_id="20261222T183800Z-msg1", corr_id="corr-loop-1", message_type="proposal",
    )
    new_dir = bus_dir / "baseagent" / "new"
    new_dir.mkdir(parents=True, exist_ok=True)
    p1 = new_dir / f"{env1['id']}.json"
    p1.write_text(json.dumps(env1), encoding="utf-8")
    os.utime(p1, (t0 - 30.0, t0 - 30.0))

    spawns: list[str] = []

    def fake_post(url: str, headers: dict[str, str], payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        if url.endswith("/ListConversations"):
            return 200, {"conversations": []}
        if url.endswith("/CreateConversation"):
            cid = f"conv-attempt-{len(spawns) + 1}"
            spawns.append(cid)
            return 200, {"conversation": {"id": cid}}
        return 404, {}

    # Attempt 1 at t0 -> spawns, backoff 120s (next_eligible = t0 + 120)
    r1 = _coord_daemon_receiver.sweep_d2_d3_receiver(
        bus_dir, team="baseagent", workspace_root=ba_ws, envelope=env1,
        team_roots=team_roots, receiver_mode="operator-gated-handoff",
        receiver_grace_seconds=0.0, worker_provider="auto", age=30.0,
        dry_run=False, now=t0, default_http_post=fake_post,
        keyring_dir=kdir, team_projects_file=tp_file, global_agy_mcp_path=global_cfg,
    )
    assert r1 is not None and r1["decision"] == "handoff_spawned"
    assert len(spawns) == 1

    # Same-project serialization: while msg1's handoff_pending is live (TTL 120s), a DIFFERENT thread msg2
    # targeting the same projectId is serialized (skipped_policy) without double-spawning!
    env2 = _make_signed_env(
        kdir, sender="infrastructure-management", recipient="baseagent",
        msg_id="20261222T183801Z-msg2", corr_id="corr-loop-2", message_type="proposal",
    )
    r_ser = _coord_daemon_receiver.sweep_d2_d3_receiver(
        bus_dir, team="baseagent", workspace_root=ba_ws, envelope=env2,
        team_roots=team_roots, receiver_mode="operator-gated-handoff",
        receiver_grace_seconds=0.0, worker_provider="auto", age=30.0,
        dry_run=False, now=t0 + 10.0, default_http_post=fake_post,
        keyring_dir=kdir, team_projects_file=tp_file, global_agy_mcp_path=global_cfg,
    )
    assert r_ser is not None
    assert r_ser["decision"] == "skipped_policy"
    assert r_ser["reason"] == "serialized-active-project-handoff-pending"
    assert len(spawns) == 1

    # Reap expired handoffs at t0 + 125 -> handoff_pending clears, but handoff-attempts.json SURVIVES!
    reaped = _coord_receiver.reap_expired_handoffs(bus_dir, team="baseagent", now=t0 + 125.0)
    assert reaped == [env1["id"]]
    attempts_path = bus_dir / "baseagent" / _coord_receiver.HANDOFF_ATTEMPTS_FILENAME
    assert attempts_path.is_file()
    assert (os.stat(attempts_path).st_mode & 0o777) == 0o600
    assert json.loads(attempts_path.read_text(encoding="utf-8"))[env1["id"]]["attempts"] == 1

    # Attempt 2 at t0 + 125 (>= t0 + 120) -> spawns, backoff 300s (next_eligible = t0 + 425)
    r2 = _coord_daemon_receiver.sweep_d2_d3_receiver(
        bus_dir, team="baseagent", workspace_root=ba_ws, envelope=env1,
        team_roots=team_roots, receiver_mode="operator-gated-handoff",
        receiver_grace_seconds=0.0, worker_provider="auto", age=155.0,
        dry_run=False, now=t0 + 125.0, default_http_post=fake_post,
        keyring_dir=kdir, team_projects_file=tp_file, global_agy_mcp_path=global_cfg,
    )
    assert r2 is not None and r2["decision"] == "handoff_spawned"
    assert len(spawns) == 2

    # At t0 + 260 (handoff TTL 120s expired, but still < t0 + 425 backoff) -> blocked by backoff!
    r2_backoff = _coord_daemon_receiver.sweep_d2_d3_receiver(
        bus_dir, team="baseagent", workspace_root=ba_ws, envelope=env1,
        team_roots=team_roots, receiver_mode="operator-gated-handoff",
        receiver_grace_seconds=0.0, worker_provider="auto", age=290.0,
        dry_run=False, now=t0 + 260.0, default_http_post=fake_post,
        keyring_dir=kdir, team_projects_file=tp_file, global_agy_mcp_path=global_cfg,
    )
    assert r2_backoff is not None
    assert r2_backoff["decision"] == "skipped_policy"
    assert r2_backoff["action"] == "handoff-attempt-backoff"
    assert len(spawns) == 2

    # Attempt 3 at t0 + 430 (>= t0 + 425) -> spawns 3rd time, backoff 900s (next_eligible = t0 + 1330)
    r3 = _coord_daemon_receiver.sweep_d2_d3_receiver(
        bus_dir, team="baseagent", workspace_root=ba_ws, envelope=env1,
        team_roots=team_roots, receiver_mode="operator-gated-handoff",
        receiver_grace_seconds=0.0, worker_provider="auto", age=460.0,
        dry_run=False, now=t0 + 430.0, default_http_post=fake_post,
        keyring_dir=kdir, team_projects_file=tp_file, global_agy_mcp_path=global_cfg,
    )
    assert r3 is not None and r3["decision"] == "handoff_spawned"
    assert len(spawns) == 3

    # After 3rd attempt's 900s backoff expires (t0 + 1340): NO 4th spawn, emits ONE timeout notice,
    # and poll_once continues sweeping env2 behind env1 (zero head-of-line blocking)!
    p2 = new_dir / f"{env2['id']}.json"
    p2.write_text(json.dumps(env2), encoding="utf-8")
    os.utime(p2, (t0 + 1300.0, t0 + 1300.0))

    poll_res1 = coord_daemon.poll_once(
        bus_dir, team_roots, dry_run=False, receiver_mode="operator-gated-handoff",
        receiver_grace_seconds=0.0, keyring_dir=kdir, team_projects_file=tp_file,
        global_agy_mcp_path=global_cfg, wakeup_http_post=fake_post, now=t0 + 1340.0,
    )
    ba_poll1 = [r for r in poll_res1 if r.get("team") == "baseagent"]
    assert len(ba_poll1) == 1
    assert ba_poll1[0]["decision"] == "handoff_spawned"
    assert ba_poll1[0]["message_id"] == env2["id"]  # msg2 spawned while msg1 was skipped at cap!
    assert len(spawns) == 4  # 3 for msg1 + 1 for msg2

    # Verify exactly 1 timeout notice emitted to infrastructure-management/new/ for msg1, even across repeated ticks.
    im_notices = list((bus_dir / "infrastructure-management" / "new").glob("*.json"))
    assert len(im_notices) == 1
    r_cap_again = _coord_daemon_receiver.sweep_d2_d3_receiver(
        bus_dir, team="baseagent", workspace_root=ba_ws, envelope=env1,
        team_roots=team_roots, receiver_mode="operator-gated-handoff",
        receiver_grace_seconds=0.0, worker_provider="auto", age=1400.0,
        dry_run=False, now=t0 + 1350.0, default_http_post=fake_post,
        keyring_dir=kdir, team_projects_file=tp_file, global_agy_mcp_path=global_cfg,
    )
    assert r_cap_again is not None
    assert r_cap_again["action"] == "handoff-max-attempts-exhausted"
    assert len(list((bus_dir / "infrastructure-management" / "new").glob("*.json"))) == 1


def test_r2_invariant_i1_ignores_coord_watchdog_and_unsigned_ack_replies(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    ws = tmp_path / "ws"
    ws.mkdir()
    for env in (
        {"id": "m-wd", "from": "coord-watchdog", "to": "alpha", "subject": "s", "body": "b"},
        {"id": "m-ack", "from": "peer", "to": "alpha", "is_ack_reply": True, "message_type": "reply", "subject": "s", "body": "b"},
    ):
        res = _coord_daemon_receiver.sweep_d2_d3_receiver(
            bus_dir, team="alpha", workspace_root=ws, envelope=env,
            team_roots={"peer": ws, "alpha": ws}, receiver_mode="operator-gated-handoff",
            receiver_grace_seconds=0.0, worker_provider="auto", age=30.0,
            dry_run=False, now=1000.0, default_http_post=lambda u, h, p: (200, {}),
        )
        assert res is None


# ---------------------------------------------------------------------------
# R3 Tests: Hardened active-sessions.json & read-only coord_list_sessions MCP tool
# ---------------------------------------------------------------------------


def test_r3_active_sessions_schema_cap_pruning_and_coord_list_sessions_opsec(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    repo_a = tmp_path / "repo-alpha"
    repo_b = tmp_path / "repo-beta"
    repo_a.mkdir()
    repo_b.mkdir()
    teams_file = bus_dir.parent / "teams.json"
    teams_file.write_text(
        json.dumps({"teams": {"alpha": str(repo_a), "beta": str(repo_b)}}),
        encoding="utf-8",
    )
    os.chmod(teams_file, 0o600)

    import time as _time
    now = _time.time()

    # 1. Schema rejection of unknown keys and bad IDs.
    with pytest.raises(ValueError, match="unknown field"):
        _coord_identity.upsert_active_session(
            bus_dir, team="alpha", provider="antigravity", instance_id="inst-1",
            extra_fields={"workspace_root": "/Users/alice/secret"}, now=now,
        )
    for bad_id in ("../escape", "/Users/alice/id", "bad space", "a" * 129):
        with pytest.raises(ValueError, match="Invalid"):
            _coord_identity.upsert_active_session(
                bus_dir, team="alpha", provider="antigravity", instance_id=bad_id, now=now,
            )

    # 2. routable_gui forced False when conversation_id is empty.
    _coord_identity.upsert_active_session(
        bus_dir, team="alpha", provider="claude", instance_id="inst-no-conv",
        conversation_id="", routable_gui=True, now=now - (25 * 3600.0),  # stale > 24h -> will be pruned!
    )

    # 3. 35 entries inserted -> >24h entry pruned and capped to MAX_RECORDED_SESSIONS (32).
    for idx in range(35):
        _coord_identity.upsert_active_session(
            bus_dir,
            team="alpha",
            provider="antigravity",
            instance_id=f"inst-{idx:02d}",
            conversation_id=f"conv-{idx:02d}",
            agent="orchestrator",
            role="orchestrator",
            run_state="active",
            routable_gui=True,
            now=now + idx,
        )
    sessions_path = bus_dir / "alpha" / _coord_identity.ACTIVE_SESSIONS_FILENAME
    assert (os.stat(sessions_path).st_mode & 0o777) == 0o600
    raw_text = sessions_path.read_text(encoding="utf-8")
    assert "workspace_root" not in raw_text
    on_disk = json.loads(raw_text)["sessions"]
    assert len(on_disk) == 32
    assert all(s["instance_id"] != "inst-no-conv" for s in on_disk)
    assert on_disk[0]["instance_id"] == "inst-03"
    assert on_disk[-1]["instance_id"] == "inst-34"

    # Also record a session via record_active_session (which writes ls_address + workspace_root to active-session.json)
    # and verify coord_list_sessions leaks ZERO paths, ls_address, or csrf tokens!
    _coord_runtime.record_active_session(
        bus_dir, team="beta", workspace_root=repo_b, conversation_id="conv-beta-live",
        ls_address="127.0.0.1:61234", csrf_token="super-secret-csrf-token", project_id="proj-beta", now=now,
    )

    cfg_ro = coord_mcp.CoordServerConfig(
        bus_dir=bus_dir,
        pinned_team="alpha",
        team_roots={"alpha": repo_a, "beta": repo_b},
        read_only=True,
    )
    out_all = coord_mcp.dispatch_tool("coord_list_sessions", {}, repo_a, cfg_ro)
    assert out_all["content_authority"] == "tier-6-inert"
    assert out_all["count"] == 33
    serialized = json.dumps(out_all)
    assert "/" not in serialized
    assert "ls_address" not in serialized
    assert "61234" not in serialized
    assert "csrf" not in serialized
    assert "super-secret-csrf-token" not in serialized
    assert "workspace_root" not in serialized

    # Filtered by registered canonical team slug
    out_beta = coord_mcp.dispatch_tool("coord_list_sessions", {"team": "beta"}, repo_a, cfg_ro)
    assert out_beta["team"] == "beta"
    assert out_beta["count"] == 1
    assert out_beta["sessions"][0]["conversation_id"] == "conv-beta-live"
    assert out_beta["sessions"][0]["routable_gui"] is True

    # Unknown / unregistered team -> ToolError
    with pytest.raises(ToolError, match="unknown or unregistered team"):
        coord_mcp.dispatch_tool("coord_list_sessions", {"team": "unregistered-team"}, repo_a, cfg_ro)

    # Stale watchdog still works cleanly with migrated active-sessions.json (zero workspace_root needed)
    stale_res = _coord_stale_watchdog.sweep_stale_sessions(
        bus_dir, {"alpha": repo_a}, dry_run=True, now=now + 20_000.0
    )
    assert len(stale_res) >= 1


# ---------------------------------------------------------------------------
# R4 Tests: Fail-closed supervisor-brokered pointer verification for Mode 2B
# ---------------------------------------------------------------------------


@_REQUIRE_PQ
def test_r4_mode2b_supervisor_delivers_verified_pointer_and_blocks_all_violations(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_home = tmp_path / "home"
    bus_dir = fake_home / ".agentteams" / "bus"
    kdir = tmp_path / "keys"
    _coord_keyring.generate_team_keys(kdir, "infrastructure-management")
    _coord_keyring.generate_team_keys(kdir, "baseagent")
    monkeypatch.setenv(_coord_crypto.KEYRING_DIR_ENV, str(kdir))

    im_ws = _setup_confined_repo(tmp_path, "infrastructure-management")
    ba_ws = _setup_confined_repo(tmp_path, "baseagent", write_policy="orchestrator-only")
    teams_file = fake_home / ".agentteams" / "teams.json"
    teams_file.parent.mkdir(parents=True, exist_ok=True)
    teams_file.write_text(
        json.dumps({"teams": {"infrastructure-management": str(im_ws), "baseagent": str(ba_ws)}}),
        encoding="utf-8",
    )
    os.chmod(teams_file, 0o600)

    req_dir = im_ws / "references" / "cross-orchestrator-requests"
    req_dir.mkdir(parents=True, exist_ok=True)
    good_spec = req_dir / "2026-W51-valid-spec.md"
    good_text = "# Verified Cross-Repo Spec\nImplement safe feature.\n"
    good_spec.write_text(good_text, encoding="utf-8")
    good_sha = hashlib.sha256(good_text.encode("utf-8")).hexdigest()
    good_tilde = "~/githubrepositories/infrastructure-management/references/cross-orchestrator-requests/2026-W51-valid-spec.md"

    def _run_job_with_artifacts(msg_id: str, artifacts: list[dict[str, str]], *, extra_plain: dict[str, Any] | None = None) -> tuple[int, bool, dict[str, Any]]:
        header: dict[str, Any] = {
            "id": msg_id,
            "ts": "2026-12-22T18:45:00Z",
            "from": "infrastructure-management",
            "to": "baseagent",
            "handoff_id": f"corr-{msg_id}",
            "correlation_id": f"corr-{msg_id}",
            "status": "open",
            "artifacts": artifacts,
        }
        plain: dict[str, Any] = {"subject": "R4 test", "body": "Read attached spec.", "artifacts": artifacts}
        if extra_plain:
            plain.update(extra_plain)
        enc = _coord_crypto.encrypt_payload(
            json.dumps(plain).encode("utf-8"),
            keyring_dir=kdir, recipient="baseagent", sender="infrastructure-management",
            header=header, sign=True, enc_version=3,
        )
        claimed_env = {**header, "enc_version": 3, "encryption": enc, "claimed_by": {"instance_id": f"inst-{msg_id}"}, "attempt": 1}
        cur_dir = bus_dir / "baseagent" / "cur"
        cur_dir.mkdir(parents=True, exist_ok=True)
        (cur_dir / f"{msg_id}.json").write_text(json.dumps(claimed_env), encoding="utf-8")

        before_replies = set((bus_dir / "infrastructure-management" / "new").glob("*.json")) if (bus_dir / "infrastructure-management" / "new").is_dir() else set()
        worker_called = False

        def run_inner(sandbox_argv: list[str], **kwargs: Any) -> subprocess.Popen[bytes]:
            nonlocal worker_called
            worker_called = True
            sep_idx = sandbox_argv.index("--")
            return subprocess.Popen(sandbox_argv[sep_idx + 1 :], **kwargs)

        worker_code = (
            "import json, sys; "
            "payload = json.load(sys.stdin); "
            "assert '[C-4 INERT POINTER ARTIFACT — Tier 6' in payload['verified_pointer_artifacts_tier6']; "
            "assert 'Verified Cross-Repo Spec' in payload['verified_pointer_artifacts_tier6']; "
            "assert '[C-4 INERT POINTER ARTIFACT — Tier 6' in sys.argv[-1]; "
            "print('Reviewed verified Tier-6 spec cleanly.')"
        )
        job = {
            "bus_dir": str(bus_dir),
            "team": "baseagent",
            "workspace_root": str(ba_ws),
            "msg_id": msg_id,
            "instance": f"inst-{msg_id}",
            "attempt": 1,
            "provider": "wasm",
            "inner_argv": [sys.executable, "-c", worker_code, "base-prompt"],
            "readonly": True,
            "keyring_dir": str(kdir),
            "team_roots": {"infrastructure-management": str(im_ws), "baseagent": str(ba_ws)},
            "encryption_mode": "optional",
        }
        rc = _coord_mode2b_supervisor.run_mode2b_supervisor_job(
            job, timeout_seconds=15.0, worker_popen=run_inner, home_dir=fake_home, teams_file=teams_file,
        )
        after_replies = set((bus_dir / "infrastructure-management" / "new").glob("*.json"))
        new_files = sorted(after_replies - before_replies)
        assert len(new_files) == 1
        raw_reply = json.loads(new_files[0].read_text(encoding="utf-8"))
        dec_reply = _coord_bus.decrypt_envelope(
            raw_reply, keyring_dir=kdir, team="infrastructure-management",
            mode="optional", pinned_team="infrastructure-management",
        )
        return rc, worker_called, dec_reply

    # 0. Valid pointer -> spawns worker, delivers [C-4 INERT POINTER ARTIFACT — Tier 6], status=closed.
    rc_ok, spawned_ok, rep_ok = _run_job_with_artifacts("m-r4-ok", [{"path": good_tilde, "sha256": good_sha}])
    assert rc_ok == 0
    assert spawned_ok is True
    assert rep_ok["status"] == "closed"
    assert "Reviewed verified Tier-6 spec cleanly." in rep_ok["body"]

    # Prepare violation fixtures under req_dir:
    sym_file = req_dir / "sym.md"
    sym_file.symlink_to(good_spec)

    env_file = req_dir / ".env.production"
    env_text = "FOO=bar\n"
    env_file.write_text(env_text, encoding="utf-8")
    env_sha = hashlib.sha256(env_text.encode("utf-8")).hexdigest()

    bin_file = req_dir / "binary.md"
    bin_bytes = b"hello\x00world"
    bin_file.write_bytes(bin_bytes)
    bin_sha = hashlib.sha256(bin_bytes).hexdigest()

    over64_file = req_dir / "over64.md"
    over64_bytes = b"a" * (65 * 1024)
    over64_file.write_bytes(over64_bytes)
    over64_sha = hashlib.sha256(over64_bytes).hexdigest()

    chunk40_a = req_dir / "chunk40a.md"
    chunk40_b = req_dir / "chunk40b.md"
    chunk40_c = req_dir / "chunk40c.md"
    c45_bytes = b"b" * (45 * 1024)
    for cf in (chunk40_a, chunk40_b, chunk40_c):
        cf.write_bytes(c45_bytes)
    c45_sha = hashlib.sha256(c45_bytes).hexdigest()

    sec_file = req_dir / "secret.md"
    sec_text = "Spec with leaked key sk-ant-api03-abcdefghijklmnopqrstuvwx\n"
    sec_file.write_text(sec_text, encoding="utf-8")
    sec_sha = hashlib.sha256(sec_text.encode("utf-8")).hexdigest()

    pfx = "~/githubrepositories/infrastructure-management/references/cross-orchestrator-requests"
    blocked_cases: list[tuple[str, list[dict[str, str]]]] = [
        ("m-r4-sym", [{"path": f"{pfx}/sym.md", "sha256": good_sha}]),
        ("m-r4-trav", [{"path": f"{pfx}/../cross-orchestrator-requests/2026-W51-valid-spec.md", "sha256": good_sha}]),
        ("m-r4-git", [{"path": "~/githubrepositories/infrastructure-management/.git/config", "sha256": good_sha}]),
        ("m-r4-env", [{"path": f"{pfx}/.env.production", "sha256": env_sha}]),
        ("m-r4-bin", [{"path": f"{pfx}/binary.md", "sha256": bin_sha}]),
        ("m-r4-64k", [{"path": f"{pfx}/over64.md", "sha256": over64_sha}]),
        (
            "m-r4-128k",
            [
                {"path": f"{pfx}/chunk40a.md", "sha256": c45_sha},
                {"path": f"{pfx}/chunk40b.md", "sha256": c45_sha},
                {"path": f"{pfx}/chunk40c.md", "sha256": c45_sha},
            ],
        ),
        (
            "m-r4-max5",
            [
                {"path": f"{pfx}/2026-W51-valid-spec.md", "sha256": good_sha},
                {"path": f"{pfx}/chunk40a.md", "sha256": c45_sha},
                {"path": f"{pfx}/chunk40b.md", "sha256": c45_sha},
                {"path": f"{pfx}/chunk40c.md", "sha256": c45_sha},
                {"path": f"{pfx}/extra5.md", "sha256": good_sha},
            ],
        ),
        ("m-r4-badsha", [{"path": good_tilde, "sha256": "0" * 64}]),
        ("m-r4-secret", [{"path": f"{pfx}/secret.md", "sha256": sec_sha}]),
    ]

    for case_id, arts in blocked_cases:
        rc_b, spawned_b, rep_b = _run_job_with_artifacts(case_id, arts)
        assert rc_b == 1, case_id
        assert spawned_b is False, f"{case_id} must NOT spawn Mode 2B worker"
        assert rep_b["status"] == "blocked", case_id
        assert "status=blocked" in rep_b["body"], case_id
        # Reply must contain ZERO host paths!
        assert str(tmp_path) not in rep_b["body"], case_id
        assert "/Users/" not in rep_b["body"], case_id
        assert "/home/" not in rep_b["body"], case_id
        assert "githubrepositories" not in rep_b["body"], case_id
