"""Unit and integration tests for v1.7.7 Addenda H3 (namespaced Antigravity MCP key) and H4 (Mode 2B default & bus-only contract)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from agentteams import (
    _coord_crypto,
    _coord_daemon_receiver,
    _coord_keyring,
    _coord_mode2b,
    _coord_receiver,
    _coord_router,
    _coord_threads,
    feature_catalog,
    onboard,
)
from agentteams.cli import enable_coord


def _pq_available() -> bool:
    res = _coord_keyring.pq_crypto_available()
    return res[0] if isinstance(res, tuple) else bool(res)


# ---------------------------------------------------------------------------
# H3: Namespaced Antigravity MCP key & Gate 4 validation
# ---------------------------------------------------------------------------


def test_h3_enable_coord_namespaces_agy_key_and_cleans_legacy_key(tmp_path: Path) -> None:
    home = tmp_path / "home"
    (home / ".gemini" / "antigravity").mkdir(parents=True)
    repo = tmp_path / "repo-alpha"
    (repo / ".agents").mkdir(parents=True)
    (repo / "brief.json").write_text(json.dumps({"team_id": "alpha-team"}), encoding="utf-8")

    # Seed legacy generic "agentteams-coord" alongside an unrelated custom server.
    agy_cfg = repo / ".agents" / "mcp_config.json"
    agy_cfg.write_text(
        json.dumps({
            "mcpServers": {
                "agentteams-coord": {"command": "agentteams", "args": ["--serve-mcp", "coord"]},
                "custom-mcp": {"command": "custom"},
            }
        }),
        encoding="utf-8",
    )

    rep = enable_coord.enable_coord_fleet([repo], home_dir=home)
    agy_res = rep["repos"][0]["antigravity_mcp"]
    assert agy_res["changed"] is True
    assert agy_res["legacy_removed"] is True
    assert agy_res["server_key"] == "agentteams-coord-alpha-team"

    data = json.loads(agy_cfg.read_text(encoding="utf-8"))
    assert "agentteams-coord" not in data["mcpServers"]
    assert "custom-mcp" in data["mcpServers"]
    assert data["mcpServers"]["agentteams-coord-alpha-team"]["env"]["AGENTTEAMS_COORD_TEAM"] == "alpha-team"

    rule_text = (home / ".gemini" / "config" / "rules" / "agentteams-coord.md").read_text(encoding="utf-8")
    assert "agentteams-coord-<team_id>" in rule_text
    assert "--multi-team" in rule_text


def test_h3_gate4_audit_runtime_confinement_team_pin_and_multi_team_refusal(tmp_path: Path) -> None:
    ws = tmp_path / "ws"
    (ws / ".agents").mkdir(parents=True)
    global_cfg = tmp_path / "global_mcp.json"
    global_cfg.write_text(json.dumps({"mcpServers": {}}), encoding="utf-8")
    mcp_path = ws / ".agents" / "mcp_config.json"

    # 1. Preferred namespaced key with matching AGENTTEAMS_COORD_TEAM passes.
    mcp_path.write_text(
        json.dumps({
            "mcpServers": {
                "agentteams-coord-alpha": {
                    "command": "agentteams",
                    "args": ["--serve-mcp", "coord", "--project", "."],
                    "env": {"AGENTTEAMS_COORD_TEAM": "alpha"},
                }
            }
        }),
        encoding="utf-8",
    )
    ok, reason = _coord_receiver.audit_runtime_confinement(ws, team="alpha", global_agy_mcp_path=global_cfg)
    assert ok is True, reason

    # 2. Legacy key with matching AGENTTEAMS_COORD_TEAM still accepted during rolling migration.
    mcp_path.write_text(
        json.dumps({
            "mcpServers": {
                "agentteams-coord": {
                    "command": "agentteams",
                    "args": ["--serve-mcp", "coord", "--project", "."],
                    "env": {"AGENTTEAMS_COORD_TEAM": "alpha"},
                }
            }
        }),
        encoding="utf-8",
    )
    ok_legacy, reason_legacy = _coord_receiver.audit_runtime_confinement(ws, team="alpha", global_agy_mcp_path=global_cfg)
    assert ok_legacy is True, reason_legacy

    # 3. Mismatched or missing AGENTTEAMS_COORD_TEAM is refused fail-closed.
    ok_mismatch, reason_mismatch = _coord_receiver.audit_runtime_confinement(ws, team="beta", global_agy_mcp_path=global_cfg)
    assert ok_mismatch is False
    assert "AGENTTEAMS_COORD_TEAM" in reason_mismatch

    # 4. Any agentteams-coord* entry with --multi-team (workspace or global) is refused.
    mcp_path.write_text(
        json.dumps({
            "mcpServers": {
                "agentteams-coord-alpha": {
                    "command": "agentteams",
                    "args": ["--serve-mcp", "coord", "--project", "."],
                    "env": {"AGENTTEAMS_COORD_TEAM": "alpha"},
                },
                "agentteams-coord-extra": {
                    "command": "agentteams",
                    "args": ["--serve-mcp", "coord", "--multi-team"],
                },
            }
        }),
        encoding="utf-8",
    )
    ok_ws_mt, reason_ws_mt = _coord_receiver.audit_runtime_confinement(ws, team="alpha", global_agy_mcp_path=global_cfg)
    assert ok_ws_mt is False
    assert "--multi-team" in reason_ws_mt

    # Clean workspace, dirty global with namespaced --multi-team -> refused.
    mcp_path.write_text(
        json.dumps({
            "mcpServers": {
                "agentteams-coord-alpha": {
                    "command": "agentteams",
                    "args": ["--serve-mcp", "coord", "--project", "."],
                    "env": {"AGENTTEAMS_COORD_TEAM": "alpha"},
                }
            }
        }),
        encoding="utf-8",
    )
    global_cfg.write_text(
        json.dumps({"mcpServers": {"agentteams-coord-shared": {"command": "agentteams", "args": ["--multi-team"]}}}),
        encoding="utf-8",
    )
    ok_gl_mt, reason_gl_mt = _coord_receiver.audit_runtime_confinement(ws, team="alpha", global_agy_mcp_path=global_cfg)
    assert ok_gl_mt is False
    assert "--multi-team" in reason_gl_mt


# ---------------------------------------------------------------------------
# H4: Mode 2B default, headless orchestrator-only routing & bus-only prompt
# ---------------------------------------------------------------------------


def test_h4_schema_catalog_and_onboard_default_to_mode2b() -> None:
    schema_path = Path(__file__).resolve().parents[1] / "agentteams" / "schemas" / "project-description.schema.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    dhm = schema["properties"]["coord_receiver"]["properties"]["default_handoff_mode"]
    assert dhm["default"] == "mode2b_sandboxed_branch_worker"

    by_key = feature_catalog.entries_by_key()
    assert by_key["coord_receiver.default_handoff_mode"].default == "mode2b_sandboxed_branch_worker"
    assert by_key["coord_receiver.default_handoff_mode"].recommended == "mode2b_sandboxed_branch_worker"
    assert by_key["coord_receiver"].recommended["default_handoff_mode"] == "mode2b_sandboxed_branch_worker"

    brief = onboard._apply_quick_setup_defaults({}, Path("/tmp/demo-app"))
    assert brief["coord_receiver"]["default_handoff_mode"] == "mode2b_sandboxed_branch_worker"


def test_h4_build_handoff_static_prompt_non_interactive_bus_only_contract() -> None:
    for mode in ("feature-branch", "readonly-proposal", "plan-only"):
        prompt = _coord_receiver.build_handoff_static_prompt(
            msg_id="20261221T193603Z-abc123",
            sender="infrastructure-management",
            team="agentteams",
            correlation_id="thread-h4",
            to_agent="orchestrator",
            task_category="review_request",
            execution_mode=mode,
        )
        assert "NEVER ask the user directly" in prompt
        assert "reply strictly over the message bus" in prompt
        assert "status=blocked or status=resolved-pending-merge" in prompt
        assert "STOP for live operator approval" not in prompt


@pytest.mark.skipif(not _pq_available(), reason="requires cryptography>=50.0.2 PQ-HPKE/ML-DSA-87")
def test_h4_daemon_routing_prefers_native_then_headless_mode2b_for_orchestrator_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bus_dir = tmp_path / "bus"
    kdir = tmp_path / "keys"
    _coord_keyring.generate_team_keys(kdir, "infrastructure-management")
    _coord_keyring.generate_team_keys(kdir, "baseagent")
    _coord_keyring.generate_team_keys(kdir, "agentteams")
    monkeypatch.setenv(_coord_crypto.KEYRING_DIR_ENV, str(kdir))

    im_ws = tmp_path / "repos" / "infrastructure-management"
    ba_ws = tmp_path / "repos" / "baseagent"
    at_ws = tmp_path / "repos" / "agentteams"
    for ws, slug, brief in (
        (im_ws, "infrastructure-management", {"team_id": "infrastructure-management"}),
        (ba_ws, "baseagent", {"team_id": "baseagent", "write_policy": "orchestrator-only"}),
        (at_ws, "agentteams", {"team_id": "agentteams"}),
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

    team_roots = {"infrastructure-management": im_ws, "baseagent": ba_ws, "agentteams": at_ws}
    tp_file = bus_dir.parent / _coord_receiver.TEAM_PROJECTS_FILENAME
    tp_file.write_text(
        json.dumps({
            "baseagent": {"project_id": "proj-ba", "workspace_root": str(ba_ws)},
            "agentteams": {"project_id": "proj-at", "workspace_root": str(at_ws)},
        }),
        encoding="utf-8",
    )
    global_cfg = tmp_path / "global_mcp.json"
    global_cfg.write_text(json.dumps({"mcpServers": {}}), encoding="utf-8")

    def _signed_env(recipient: str, msg_id: str, corr_id: str) -> dict[str, Any]:
        header = {
            "id": msg_id, "ts": "2026-12-21T19:36:03Z",
            "from": "infrastructure-management", "to": recipient,
            "handoff_id": corr_id, "correlation_id": corr_id, "status": "open",
        }
        enc = _coord_crypto.encrypt_payload(
            json.dumps({"subject": "Subj", "body": "Body"}).encode("utf-8"),
            keyring_dir=kdir, recipient=recipient, sender="infrastructure-management",
            header=header, sign=True, enc_version=3,
        )
        return {**header, "enc_version": 3, "encryption": enc}

    gui_calls: list[str] = []

    def fail_if_gui_called(url: str, headers: dict[str, str], payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        gui_calls.append(url)
        if url.endswith("/CreateConversation"):
            return 0, {"error": "Antigravity LS offline"}
        return 0, {}

    monkeypatch.delenv("ANTIGRAVITY_LS_ADDRESS", raising=False)
    monkeypatch.delenv("ANTIGRAVITY_CSRF_TOKEN", raising=False)

    # Pretend a hardened headless runner binary exists without executing a real subprocess.
    monkeypatch.setattr(_coord_mode2b, "resolve_mode2b_readonly_provider", lambda prov, prompt: ("claude", ["/usr/bin/true", prompt]))

    # 1. orchestrator-only repo (baseagent) with receiver_mode="readonly-only":
    #    explicit host readonly-only invokes headless Mode 2B read-only/proposal (never writable).
    spawned_cmds: list[tuple[list[str], dict[str, Any]]] = []

    class _FakeProc:
        pid = 4242

    def fake_popen(argv: list[str], **kwargs: Any) -> _FakeProc:
        spawned_cmds.append((argv, kwargs))
        return _FakeProc()

    env_ba = _signed_env("baseagent", "20261221T200000Z-ba1", "corr-ba-1")
    (bus_dir / "baseagent" / "new").mkdir(parents=True, exist_ok=True)
    (bus_dir / "baseagent" / "new" / "20261221T200000Z-ba1.json").write_text(json.dumps(env_ba), encoding="utf-8")

    # Under operator-gated-handoff when LS is offline, non-directive peer message stays passive in new/ (v1.7.13 B1).
    res_ba_passive = _coord_daemon_receiver.sweep_d2_d3_receiver(
        bus_dir, team="baseagent", workspace_root=ba_ws,
        envelope=env_ba,
        team_roots=team_roots, receiver_mode="operator-gated-handoff",
        receiver_grace_seconds=0.0, worker_provider="auto", age=30.0,
        dry_run=False, now=1_800_000_000.0,
        default_http_post=fail_if_gui_called, keyring_dir=kdir,
        team_projects_file=tp_file, global_agy_mcp_path=global_cfg,
        mode2b_popen=fake_popen,
    )
    assert res_ba_passive is not None
    assert res_ba_passive["decision"] == "skipped_policy"
    assert res_ba_passive["reason"] == "gui-handoff-unavailable-passive"
    assert len(spawned_cmds) == 0

    # Under explicit host --receiver-mode readonly-only on non-orchestrator-only repo (agentteams),
    # read-only Mode 2B worker spawns with the bus-only contract.
    env_at_ro = _signed_env("agentteams", "20261221T200001Z-at1", "corr-at-ro-1")
    (bus_dir / "agentteams" / "new").mkdir(parents=True, exist_ok=True)
    (bus_dir / "agentteams" / "new" / "20261221T200001Z-at1.json").write_text(json.dumps(env_at_ro), encoding="utf-8")
    res_ba = _coord_daemon_receiver.sweep_d2_d3_receiver(
        bus_dir, team="agentteams", workspace_root=at_ws,
        envelope=env_at_ro,
        team_roots=team_roots, receiver_mode="readonly-only",
        receiver_grace_seconds=0.0, worker_provider="auto", age=30.0,
        dry_run=False, now=1_800_000_000.0,
        default_http_post=fail_if_gui_called, keyring_dir=kdir,
        team_projects_file=tp_file, global_agy_mcp_path=global_cfg,
        mode2b_popen=fake_popen,
    )
    assert res_ba is not None
    assert res_ba["decision"] == "mode2b_spawned"
    assert res_ba["action"] == "mode2b-readonly-spawned"
    assert res_ba["readonly"] is True
    assert res_ba["policy"]["default_handoff_mode"] == "mode2b_sandboxed_branch_worker"
    assert res_ba["policy"]["explicit_gui_opt_in"] is False
    assert len(spawned_cmds) == 1
    assert "agentteams._coord_mode2b_supervisor" in spawned_cmds[0][0]
    job_ba = spawned_cmds[0][1]["job"]
    assert "NEVER ask the user directly" in job_ba["inner_argv"][-1]
    assert not (bus_dir / "agentteams" / "new" / "20261221T200001Z-at1.json").exists()
    assert (bus_dir / "agentteams" / "cur" / "20261221T200001Z-at1.json").is_file()

    # 2. Active native listener (active-threads.json) routes silently before Mode 2B.
    _coord_threads.register_thread_session(
        bus_dir, team="agentteams", thread_key="corr-at-native",
        conversation_id="conv-native-1", initial_msg_id="20261221T200000Z-at0",
        now=1_800_000_000.0,
    )
    res_native = _coord_daemon_receiver.sweep_d2_d3_receiver(
        bus_dir, team="agentteams", workspace_root=at_ws,
        envelope=_signed_env("agentteams", "20261221T200000Z-at0", "corr-at-native"),
        team_roots=team_roots, receiver_mode="operator-gated-handoff",
        receiver_grace_seconds=0.0, worker_provider="auto", age=30.0,
        dry_run=False, now=1_800_000_010.0,
        default_http_post=fail_if_gui_called, keyring_dir=kdir,
        team_projects_file=tp_file, global_agy_mcp_path=global_cfg,
        mode2b_popen=fake_popen,
    )
    assert res_native is not None
    assert res_native["decision"] == "skipped_policy"
    assert res_native["conversation_id"] == "conv-native-1"
    assert len(spawned_cmds) == 1  # No Mode 2B or GUI spawn when native listener active.
