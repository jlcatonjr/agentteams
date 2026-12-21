"""Integration tests for D1–D3C safe cross-repo reception, routing, 6-gate handoff, Mode 2B, and D3C policy."""

from __future__ import annotations

import json
import os
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from agentteams import (
    _coord_crypto,
    _coord_keyring,
    _coord_mode2b,
    _coord_receiver,
    _coord_router,
    _coord_runtime,
    _coord_threads,
)
from agentteams.cli import enable_coord, management_directives as md


def _setup_antigravity_confined_repo(tmp_path: Path, name: str, team: str) -> tuple[Path, Path]:
    repo = tmp_path / "repos" / name
    (repo / ".agents").mkdir(parents=True)
    (repo / ".agents" / "mcp_config.json").write_text(
        json.dumps({
            "mcpServers": {
                f"agentteams-coord-{team}": {
                    "command": "agentteams",
                    "args": ["--serve-mcp", "coord", "--project", "."],
                    "env": {"AGENTTEAMS_COORD_TEAM": team},
                }
            }
        }),
        encoding="utf-8",
    )
    global_cfg = tmp_path / "gemini_mcp_config.json"
    global_cfg.write_text(json.dumps({"mcpServers": {}}), encoding="utf-8")
    return repo, global_cfg


def _make_signed_envelope(
    tmp_path: Path, sender: str, recipient: str, *, msg_id: str = "20261220T230000Z-abc1234", correlation_id: str = "thread-1", ws: Path | None = None
) -> tuple[Path, dict[str, Any]]:
    kdir = tmp_path / "keys"
    kdir.mkdir(exist_ok=True)
    pq_avail = _coord_keyring.pq_crypto_available()
    pq_ok = pq_avail[0] if isinstance(pq_avail, tuple) else bool(pq_avail)
    if pq_ok:
        if not (kdir / sender / "keymeta-x25519-mlkem768.json").exists():
            _coord_keyring.generate_team_keys(kdir, sender)
        if not (kdir / recipient / "keymeta-x25519-mlkem768.json").exists():
            _coord_keyring.generate_team_keys(kdir, recipient)
        header = {
            "id": msg_id,
            "ts": "2026-12-20T23:00:00Z",
            "from": sender,
            "to": recipient,
            "handoff_id": correlation_id,
            "correlation_id": correlation_id,
            "status": "open",
        }
        enc_block = _coord_crypto.encrypt_payload(
            json.dumps({"subject": "SECRET SUBJECT", "body": "SECRET BODY"}).encode("utf-8"),
            keyring_dir=kdir,
            recipient=recipient,
            sender=sender,
            header=header,
            sign=True,
            enc_version=3,
        )
        return kdir, {**header, "enc_version": 3, "encryption": enc_block}

    # Fallback for environments without cryptography==50.0.2: issue a real signed management directive
    target_ws = ws or (tmp_path / "repos" / recipient)
    refs = target_ws / "references"
    refs.mkdir(parents=True, exist_ok=True)
    (refs / "authorized-managers.txt").write_text(f"{sender}\n", encoding="utf-8")
    strong_key = "k9x2m7p4q8r1s6t3u5v0w2y4z8a1b3c5d7e9f0g2"
    os.environ[md.MGMT_KEY_ENV] = strong_key
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    expires = (datetime.now(timezone.utc) + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    did = f"dir-{msg_id}"
    md.issue_directive(
        root=target_ws,
        directive_id=did,
        manager_team=sender,
        managed_team=recipient,
        task_scope="audit-readonly-coordination",
        expires_at=expires,
        max_uses=5,
        approver="operator",
        timestamp=now_iso,
        key=strong_key,
    )
    return kdir, {
        "id": msg_id,
        "ts": now_iso,
        "from": sender,
        "to": recipient,
        "handoff_id": correlation_id,
        "correlation_id": correlation_id,
        "directive_id": did,
        "subject": "SECRET SUBJECT",
        "body": "SECRET BODY",
        "status": "open",
    }


# (a) D1 active coord_wait / active-threads.json dedup
def test_d1_active_thread_dedup_routes_without_spawn(tmp_path: Path) -> None:
    bus = tmp_path / "bus"
    _coord_threads.register_thread_session(
        bus, team="alpha", thread_key="corr-1", conversation_id="conv-live-1", now=1000.0
    )
    ranked = _coord_router.rank_conversation_candidates(bus, "alpha", correlation_id="corr-1", now=1050.0)
    assert ranked["score"] == 1
    assert ranked["action"] == "routed-to-active-listener"
    assert ranked["conversation_id"] == "conv-live-1"


# (b) Gate 1: missing-key / unsigned / unregistered peer unconditionally refused
def test_d2_gate1_refuses_unsigned_and_missing_key(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    ws.mkdir()
    kdir = tmp_path / "keys"
    kdir.mkdir()
    team_roots = {"alpha": ws, "peer": ws}

    # Unregistered sender
    res_unreg = _coord_router.verify_gate1_crypto_auth(
        {"id": "m1", "from": "stranger"}, team_roots=team_roots, workspace_root=ws, keyring_dir=kdir
    )
    assert res_unreg["authorized"] is False

    # Registered sender, unsigned envelope
    res_unsigned = _coord_router.verify_gate1_crypto_auth(
        {"id": "m2", "from": "peer"}, team_roots=team_roots, workspace_root=ws, keyring_dir=kdir
    )
    assert res_unsigned["authorized"] is False
    assert "unsigned" in res_unsigned["reason"]


# (c) Non-directive D2 Receiver denied repo-file reads (zero exfiltration oracle)
def test_d2_non_directive_receiver_has_zero_file_read_tools() -> None:
    argv = _coord_receiver.build_non_directive_receiver_argv("/usr/local/bin/claude", "triage prompt")
    idx = argv.index("--tools")
    assert argv[idx + 1] == ""
    assert "--restricted" in argv
    assert "--strict-mcp-config" in argv


# (d) c4_injection_detected=true refused at Gate 2
def test_d3_gate2_refuses_c4_injection_and_invalid_category(tmp_path: Path) -> None:
    bus = tmp_path / "bus"
    ws, global_cfg = _setup_antigravity_confined_repo(tmp_path, "alpha", "alpha")
    kdir, env = _make_signed_envelope(tmp_path, "infrastructure-management", "alpha")
    tp = tmp_path / "team-projects.json"
    tp.write_text(json.dumps({"alpha": {"project_id": "proj-1", "workspace_root": str(ws)}}), encoding="utf-8")

    res_inj = _coord_receiver.evaluate_d3_gates(
        bus, team="alpha", workspace_root=ws, envelope=env,
        receiver_output={"action": "handoff_new_conversation", "target_agent": "orchestrator", "task_category": "review_request", "c4_injection_detected": True},
        team_roots={"infrastructure-management": ws, "alpha": ws},
        receiver_mode="operator-gated-handoff", keyring_dir=kdir,
        team_projects_file=tp, global_agy_mcp_path=global_cfg,
    )
    assert res_inj["allowed"] is False and res_inj["gate"] == 2

    res_cat = _coord_receiver.evaluate_d3_gates(
        bus, team="alpha", workspace_root=ws, envelope=env,
        receiver_output={"action": "handoff_new_conversation", "target_agent": "orchestrator", "task_category": "modify_constitution", "c4_injection_detected": False},
        team_roots={"infrastructure-management": ws, "alpha": ws},
        receiver_mode="operator-gated-handoff", keyring_dir=kdir,
        team_projects_file=tp, global_agy_mcp_path=global_cfg,
    )
    assert res_cat["allowed"] is False and res_cat["gate"] == 2


# (e) Gate 3 unanchored projectId & Gate 4 global --multi-team refused
def test_d3_gate3_and_gate4_refuse_unanchored_or_global_multi_team(tmp_path: Path) -> None:
    bus = tmp_path / "bus"
    ws, global_cfg = _setup_antigravity_confined_repo(tmp_path, "alpha", "alpha")
    kdir, env = _make_signed_envelope(tmp_path, "infrastructure-management", "alpha")
    rec_out = {"action": "handoff_new_conversation", "target_agent": "orchestrator", "task_category": "review_request", "c4_injection_detected": False}

    # Missing team-projects.json -> Gate 3 refuses
    res_g3 = _coord_receiver.evaluate_d3_gates(
        bus, team="alpha", workspace_root=ws, envelope=env, receiver_output=rec_out,
        team_roots={"infrastructure-management": ws, "alpha": ws},
        receiver_mode="operator-gated-handoff", keyring_dir=kdir,
        team_projects_file=tmp_path / "missing-projects.json", global_agy_mcp_path=global_cfg,
    )
    assert res_g3["allowed"] is False and res_g3["gate"] == 3

    # Global ~/.gemini/config/mcp_config.json exposes --multi-team -> Gate 4 refuses
    tp = tmp_path / "team-projects.json"
    tp.write_text(json.dumps({"alpha": {"project_id": "proj-1", "workspace_root": str(ws)}}), encoding="utf-8")
    global_cfg.write_text(
        json.dumps({"mcpServers": {"agentteams-coord": {"command": "agentteams", "args": ["--serve-mcp", "coord", "--multi-team"]}}}),
        encoding="utf-8",
    )
    res_g4 = _coord_receiver.evaluate_d3_gates(
        bus, team="alpha", workspace_root=ws, envelope=env, receiver_output=rec_out,
        team_roots={"infrastructure-management": ws, "alpha": ws},
        receiver_mode="operator-gated-handoff", keyring_dir=kdir,
        team_projects_file=tp, global_agy_mcp_path=global_cfg,
    )
    assert res_g4["allowed"] is False and res_g4["gate"] == 4
    assert "--multi-team" in res_g4["reason"]


# (f) Atomic handoff_pending lease transfer & TTL expiry
def test_d3_gate5_atomic_handoff_pending_lease_transfer(tmp_path: Path) -> None:
    bus = tmp_path / "bus"
    _coord_receiver.stage_handoff_pending(
        bus, team="alpha", msg_id="m-1", spawned_conversation_id="conv-owner", ttl_seconds=120.0, now=1000.0
    )
    # Wrong conversation refused
    ok_other, reason_other = _coord_receiver.claim_handoff_pending(
        bus, team="alpha", msg_id="m-1", conversation_id="conv-intruder", now=1010.0
    )
    assert ok_other is False and "conv-owner" in reason_other

    # Bound conversation succeeds atomically
    ok_owner, _ = _coord_receiver.claim_handoff_pending(
        bus, team="alpha", msg_id="m-1", conversation_id="conv-owner", now=1010.0
    )
    assert ok_owner is True

    # TTL expiry reaps unclaimed handoff
    _coord_receiver.stage_handoff_pending(
        bus, team="alpha", msg_id="m-2", spawned_conversation_id="conv-dead", ttl_seconds=120.0, now=2000.0
    )
    reaped = _coord_receiver.reap_expired_handoffs(bus, team="alpha", now=2200.0)
    assert reaped == ["m-2"]


# (g) & (h) Clean 6-gate operator-gated-handoff spawn + Gate 6 rate limit / lineage cap / C-4 static prompt
def test_d3_full_6_gate_handoff_and_gate6_caps(tmp_path: Path) -> None:
    bus = tmp_path / "bus"
    ws, global_cfg = _setup_antigravity_confined_repo(tmp_path, "alpha", "alpha")
    kdir, env = _make_signed_envelope(tmp_path, "infrastructure-management", "alpha", msg_id="m-ok-1", correlation_id="corr-a")
    tp = tmp_path / "team-projects.json"
    tp.write_text(json.dumps({"alpha": {"project_id": "proj-alpha", "workspace_root": str(ws)}}), encoding="utf-8")
    rec_out = {"action": "handoff_new_conversation", "target_agent": "orchestrator", "task_category": "release_cascade", "c4_injection_detected": False}

    posted: list[dict[str, Any]] = []

    def fake_post(url: str, headers: dict[str, str], payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        posted.append(payload)
        return 200, {"conversation": {"id": "conv-spawned-1"}}

    res = _coord_receiver.execute_operator_gated_handoff(
        bus, team="alpha", workspace_root=ws, envelope=env, receiver_output=rec_out,
        team_roots={"infrastructure-management": ws, "alpha": ws}, ls_address="127.0.0.1:4242",
        http_post=fake_post, keyring_dir=kdir, team_projects_file=tp, global_agy_mcp_path=global_cfg,
        max_per_hour=2, max_lineage_depth=2, now=5000.0,
    )
    assert res["spawned"] is True
    assert res["action"] == "operator-gated-handoff"
    assert res["conversation_id"] == "conv-spawned-1"
    assert posted[0]["permissionMode"] == "plan-only"
    assert "SECRET SUBJECT" not in res["prompt"]
    assert "SECRET BODY" not in res["prompt"]

    # Same (team, correlation_id) refused at Gate 6
    res_dup = _coord_receiver.execute_operator_gated_handoff(
        bus, team="alpha", workspace_root=ws, envelope=env, receiver_output=rec_out,
        team_roots={"infrastructure-management": ws, "alpha": ws}, ls_address="127.0.0.1:4242",
        http_post=fake_post, keyring_dir=kdir, team_projects_file=tp, global_agy_mcp_path=global_cfg,
        max_per_hour=2, max_lineage_depth=2, now=5010.0,
    )
    assert res_dup["spawned"] is False and res_dup["gate"] == 6

    # Lineage depth > max_auto_turns refused at Gate 6
    _, env2 = _make_signed_envelope(tmp_path, "infrastructure-management", "alpha", msg_id="m-ok-2", correlation_id="corr-b")
    res_depth = _coord_receiver.execute_operator_gated_handoff(
        bus, team="alpha", workspace_root=ws, envelope=env2, receiver_output=rec_out,
        team_roots={"infrastructure-management": ws, "alpha": ws}, ls_address="127.0.0.1:4242",
        http_post=fake_post, keyring_dir=kdir, team_projects_file=tp, global_agy_mcp_path=global_cfg,
        lineage_depth=5, max_lineage_depth=2, now=5020.0,
    )
    assert res_depth["spawned"] is False and res_depth["gate"] == 6


# D3B + D3C: Independent false/false kill switches, C-3 non-widening, orchestrator-only guard, and Mode 2B sandbox
def test_d3c_kill_switches_non_widening_and_orchestrator_only_guard(tmp_path: Path) -> None:
    # 1. Both false/false -> passive Mode 1
    repo_passive = tmp_path / "repo-passive"
    repo_passive.mkdir()
    (repo_passive / "brief.json").write_text(
        json.dumps({"coordination_protocol": {"receiver": {"mode2b_sandboxed_branch_worker": False, "operator_gated_gui_handoff": False}}}),
        encoding="utf-8",
    )
    pol_passive = _coord_router.resolve_receiver_policy(repo_passive, host_mode2b=True, host_gui_handoff=True)
    assert pol_passive["selected_mode"] == "passive"
    assert pol_passive["mode2b_sandboxed_branch_worker"] is False
    assert pol_passive["operator_gated_gui_handoff"] is False

    # 2. C-3 non-widening: repo brief setting true CANNOT widen host_gui_handoff=False
    repo_try_widen = tmp_path / "repo-widen"
    repo_try_widen.mkdir()
    (repo_try_widen / "brief.json").write_text(
        json.dumps({"coordination_protocol": {"receiver": {"mode2b_sandboxed_branch_worker": True, "operator_gated_gui_handoff": True}}}),
        encoding="utf-8",
    )
    pol_nw = _coord_router.resolve_receiver_policy(repo_try_widen, host_mode2b=False, host_gui_handoff=False)
    assert pol_nw["selected_mode"] == "passive"

    # 3. write_policy == "orchestrator-only" (e.g. baseAgent) auto-guards Mode 2B
    repo_orch = tmp_path / "baseAgent"
    repo_orch.mkdir()
    (repo_orch / "brief.json").write_text(json.dumps({"write_policy": "orchestrator-only"}), encoding="utf-8")
    pol_orch = _coord_router.resolve_receiver_policy(repo_orch, host_mode2b=True, host_gui_handoff=True)
    assert pol_orch["orchestrator_only_guarded"] is True
    assert pol_orch["mode2b_sandboxed_branch_worker"] is False
    assert pol_orch["selected_mode"] == "operator_gated_gui_handoff"


def test_d3b_mode2b_provider_allowlist_and_trust_root_detection(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Mode 2B worker provider"):
        _coord_mode2b.resolve_mode2b_provider("/bin/sh", prompt="hi")

    assert _coord_mode2b.is_trust_root_path("references/enforcement-integrity.json") is True
    assert _coord_mode2b.is_trust_root_path(".claude/agents/references/authorized-managers.txt") is True
    assert _coord_mode2b.is_trust_root_path(".github/workflows/ci.yml") is True
    assert _coord_mode2b.is_trust_root_path("src/feature.py") is False

    # launchd plist accepts --receiver-mode and --worker-provider
    xml = _coord_runtime.generate_launchd_plist(
        teams_file=tmp_path / "teams.json", bus_dir=tmp_path / "bus",
        receiver_mode="operator-gated-handoff", worker_provider="codex",
    )
    assert "<string>--receiver-mode</string>" in xml
    assert "<string>operator-gated-handoff</string>" in xml
    assert "<string>--worker-provider</string>" in xml
    assert "<string>codex</string>" in xml
