"""Tests for agentteams v1.7.5-rc.3 full-automation fixes (G1–G4).

Covers:
- G1: Gate 6 per-(sender, recipient) rate-limit scoping (6/hr per pair, higher global ceiling
  24/hr or 36/hr for rostered managers) and no double-charging for expired/retried msg_id.
- G2: Per-(team, thread_key) coalescing in coord_daemon receiver sweep + CLI
  ``python -m agentteams.coord inbox --team <team>`` defaulting to Maildir ``~/.agentteams/bus``.
- G3: Zero-touch Gate 3 (``upsert_verified_team_project`` into ``team-projects.json``) and
  Gate 4 (``--enable-coord`` auto-creating ``.agents/mcp_config.json`` on Antigravity hosts
  unless ``--no-antigravity`` is passed).
- G4: Rostered-manager ``ML-DSA-87`` feature-branch execution mode in Antigravity GUI handoffs
  while keeping non-rostered peers and ``orchestrator-only`` repos strictly ``plan-only``.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest

from agentteams import (
    _coord_crypto,
    _coord_keyring,
    _coord_receiver,
    _coord_runtime,
    coord,
    coord_daemon,
)
from agentteams.cli import enable_coord


def _pq_available() -> bool:
    res = _coord_keyring.pq_crypto_available()
    return res[0] if isinstance(res, tuple) else bool(res)


def _setup_repo(
    tmp_path: Path,
    name: str,
    *,
    write_policy: str | None = None,
    authorized_managers: list[str] | None = None,
    agents_dir: bool = True,
    brief_extra: dict[str, Any] | None = None,
) -> tuple[Path, Path]:
    repo = tmp_path / "repos" / name
    repo.mkdir(parents=True, exist_ok=True)
    if agents_dir:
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
    if authorized_managers is not None:
        refs = repo / "references"
        refs.mkdir(parents=True, exist_ok=True)
        (refs / "authorized-managers.txt").write_text("\n".join(authorized_managers) + "\n", encoding="utf-8")
    global_cfg = tmp_path / "gemini_mcp_config.json"
    global_cfg.write_text(json.dumps({"mcpServers": {}}), encoding="utf-8")
    return repo, global_cfg


# ---------------------------------------------------------------------------
# G1: Per-(sender, recipient) Gate 6 rate limit & no double-charging
# ---------------------------------------------------------------------------

def test_g1_gate6_per_pair_scoping_and_no_double_charging(tmp_path: Path) -> None:
    bus = tmp_path / "bus"
    now = 1_800_000_000.0

    # Fill 6 spawns from infrastructure-management -> team-a (hits per-pair cap of 6).
    for i in range(6):
        ok, reason = _coord_receiver._check_and_record_gate6(
            bus, team="team-a", sender="infrastructure-management",
            correlation_id=f"thread-a-{i}", lineage_depth=0, msg_id=f"msg-a-{i}",
            rostered_manager=True, record=True, now=now + i,
        )
        assert ok is True, reason

    # 7th spawn to same recipient team-a is refused.
    ok_a7, reason_a7 = _coord_receiver._check_and_record_gate6(
        bus, team="team-a", sender="infrastructure-management",
        correlation_id="thread-a-6", lineage_depth=0, msg_id="msg-a-6",
        rostered_manager=True, record=False, now=now + 10,
    )
    assert ok_a7 is False and "per-pair" in reason_a7

    # Distinct recipient team-b is NOT locked out by team-a's 6 spawns!
    ok_b1, reason_b1 = _coord_receiver._check_and_record_gate6(
        bus, team="team-b", sender="infrastructure-management",
        correlation_id="thread-b-1", lineage_depth=0, msg_id="msg-b-1",
        rostered_manager=True, record=True, now=now + 11,
    )
    assert ok_b1 is True, reason_b1

    # Retrying an already-charged msg_id after handoff_pending expires is NEVER double-charged.
    _coord_receiver.stage_handoff_pending(
        bus, team="team-a", msg_id="msg-a-0", spawned_conversation_id="conv-expired",
        thread_key="thread-a-0", ttl_seconds=10.0, now=now,
    )
    assert _coord_receiver.reap_expired_handoffs(bus, team="team-a", now=now + 20) == ["msg-a-0"]
    ok_retry, reason_retry = _coord_receiver._check_and_record_gate6(
        bus, team="team-a", sender="infrastructure-management",
        correlation_id="thread-a-0", lineage_depth=0, msg_id="msg-a-0",
        rostered_manager=True, record=True, now=now + 20,
    )
    assert ok_retry is True, reason_retry


# ---------------------------------------------------------------------------
# G2: Per-(team, thread) coalescing & CLI coord inbox Maildir parity
# ---------------------------------------------------------------------------

def test_g2_cli_coord_inbox_defaults_to_maildir_bus(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    fake_home = tmp_path / "home"
    bus = fake_home / ".agentteams" / "bus"
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: fake_home))

    rc_enq = coord.main([
        "enqueue", "--bus-dir", str(bus),
        "--from", "infrastructure-management", "--to", "agentteams",
        "--subject", "G2 inbox parity", "--body", "Check CLI inbox default bus-dir.",
        "--encryption-mode", "off",
    ])
    assert rc_enq == 0
    capsys.readouterr()

    # Call `coord inbox --team agentteams` WITHOUT --bus-dir -> must list Maildir new/ message!
    rc_in = coord.main(["inbox", "--team", "agentteams"])
    assert rc_in == 0
    items = json.loads(capsys.readouterr().out)
    assert len(items) == 1
    assert items[0]["source"] == "bus"
    assert items[0]["subject"] == "G2 inbox parity"


@pytest.mark.skipif(not _pq_available(), reason="requires cryptography>=50.0.2 PQ-HPKE/ML-DSA-87")
def test_g2_coalesces_multiple_pending_messages_on_same_thread(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ANTIGRAVITY_LS_ADDRESS", raising=False)
    monkeypatch.delenv("ANTIGRAVITY_CSRF_TOKEN", raising=False)
    bus_dir = tmp_path / "bus"
    kdir = tmp_path / "keys"
    _coord_keyring.generate_team_keys(kdir, "infrastructure-management")
    _coord_keyring.generate_team_keys(kdir, "baseagent")
    monkeypatch.setenv(_coord_crypto.KEYRING_DIR_ENV, str(kdir))

    im_ws, _ = _setup_repo(tmp_path, "infrastructure-management")
    ba_ws, global_cfg = _setup_repo(
        tmp_path,
        "baseagent",
        write_policy="orchestrator-only",
        brief_extra={"coord_receiver": {"default_handoff_mode": "operator_gated_gui_handoff"}},
    )
    team_roots = {"infrastructure-management": im_ws, "baseagent": ba_ws}
    tp_file = bus_dir.parent / _coord_receiver.TEAM_PROJECTS_FILENAME
    tp_file.write_text(json.dumps({"baseagent": {"project_id": "proj-ba-g2", "workspace_root": str(ba_ws)}}), encoding="utf-8")

    now_ts = 1_800_000_000.0
    monkeypatch.setattr(_coord_runtime, "probe_antigravity_ls_health", lambda addr, csrf_token="", timeout=0.2: True)
    _coord_runtime.publish_agy_runtime(bus_dir, ls_address="127.0.0.1:49678", csrf_token="tok", source="test", now=now_ts - 5.0)

    # Enqueue TWO signed messages on the exact same thread.
    for idx in (1, 2):
        assert coord.main([
            "enqueue", "--bus-dir", str(bus_dir),
            "--from", "infrastructure-management", "--to", "baseagent",
            "--subject", f"Broadcast {idx}", "--body", f"Message {idx}",
            "--handoff-id", "2026-W52-coalesce-thread",
            "--encryption-mode", "optional",
        ]) == 0

    spawn_count = 0

    def fake_post(url: str, headers: dict[str, str], payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        nonlocal spawn_count
        if url.endswith("/ListConversations"):
            return 200, {"conversations": []}
        if url.endswith("/CreateConversation"):
            spawn_count += 1
            return 200, {"conversation": {"id": f"conv-g2-{spawn_count}"}}
        return 404, {}

    # Tick 1 spawns ONCE and notes both coalesced_msg_ids.
    res1 = coord_daemon.poll_once(
        bus_dir, team_roots, dry_run=False, receiver_mode="operator-gated-handoff",
        receiver_grace_seconds=0.0, keyring_dir=kdir, team_projects_file=tp_file,
        global_agy_mcp_path=global_cfg, wakeup_http_post=fake_post, now=now_ts,
    )
    ba1 = [r for r in res1 if r.get("team") == "baseagent"][0]
    assert ba1["decision"] == "handoff_spawned"
    assert len(ba1["coalesced_msg_ids"]) == 2
    assert spawn_count == 1

    # Tick 2 sees the active handoff_pending on the same thread and does NOT spawn a duplicate tab.
    res2 = coord_daemon.poll_once(
        bus_dir, team_roots, dry_run=False, receiver_mode="operator-gated-handoff",
        receiver_grace_seconds=0.0, keyring_dir=kdir, team_projects_file=tp_file,
        global_agy_mcp_path=global_cfg, wakeup_http_post=fake_post, now=now_ts + 5.0,
    )
    ba2 = [r for r in res2 if r.get("team") == "baseagent"][0]
    assert ba2["decision"] == "skipped_policy"
    assert spawn_count == 1


# ---------------------------------------------------------------------------
# G3: Zero-touch Gate 3 (team-projects.json) & Gate 4 (.agents/mcp_config.json)
# ---------------------------------------------------------------------------

def test_g3_upsert_verified_team_project_and_enable_coord_antigravity_host(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_home = tmp_path / "home"
    (fake_home / ".gemini" / "antigravity").mkdir(parents=True)
    bus_dir = fake_home / ".agentteams" / "bus"
    bus_dir.mkdir(parents=True)

    repo, _ = _setup_repo(tmp_path, "mathagents", agents_dir=False)
    (repo / "brief.json").write_text(json.dumps({"team_id": "mathagents"}), encoding="utf-8")

    # --enable-coord on Antigravity host auto-creates .agents/mcp_config.json!
    rep = enable_coord.enable_coord_fleet(
        [repo], home_dir=fake_home, configure_global_agy=False,
    )
    assert rep["repos"][0]["antigravity_mcp"]["action"] == "merged"
    assert (repo / ".agents" / "mcp_config.json").is_file()

    # --no-antigravity suppresses .agents/ creation.
    repo2, _ = _setup_repo(tmp_path, "collector-management", agents_dir=False)
    (repo2 / "brief.json").write_text(json.dumps({"team_id": "collector-management"}), encoding="utf-8")
    rep2 = enable_coord.enable_coord_fleet(
        [repo2], home_dir=fake_home, configure_global_agy=False, no_antigravity=True,
    )
    assert rep2["repos"][0]["antigravity_mcp"]["action"] == "skipped-no-antigravity"
    assert not (repo2 / ".agents").exists()

    # upsert_verified_team_project ignores outside-of-project, mismatched workspace_root,
    # and calls from outside the registered workspace CWD; writes 0o600 when inside repo.
    tf = fake_home / ".agentteams" / "teams.json"
    monkeypatch.chdir(repo)
    assert _coord_runtime.upsert_verified_team_project(
        bus_dir, team="mathagents", workspace_root=repo, project_id="outside-of-project", teams_file=tf,
    ) is None
    assert _coord_runtime.upsert_verified_team_project(
        bus_dir, team="mathagents", workspace_root=tmp_path / "other", project_id="proj-math-1", teams_file=tf,
    ) is None
    out_path = _coord_runtime.upsert_verified_team_project(
        bus_dir, team="mathagents", workspace_root=repo, project_id="proj-math-1", teams_file=tf,
    )
    assert out_path == fake_home / ".agentteams" / "team-projects.json"
    assert (os.stat(out_path).st_mode & 0o777) == 0o600
    assert _coord_receiver._lookup_verified_project_id(bus_dir, "mathagents", repo) == "proj-math-1"


def test_g3b_upsert_cwd_containment_and_unique_project_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_home = tmp_path / "home"
    bus_dir = fake_home / ".agentteams" / "bus"
    bus_dir.mkdir(parents=True)

    repo_at, _ = _setup_repo(tmp_path, "agentteams", agents_dir=False)
    repo_im, _ = _setup_repo(tmp_path, "infrastructure-management", agents_dir=False)
    repo_other, _ = _setup_repo(tmp_path, "mathagents", agents_dir=False)
    (repo_at / "brief.json").write_text(json.dumps({"team_id": "agentteams"}), encoding="utf-8")
    (repo_im / "brief.json").write_text(json.dumps({"team_id": "infrastructure-management"}), encoding="utf-8")
    (repo_other / "brief.json").write_text(json.dumps({"team_id": "mathagents"}), encoding="utf-8")

    enable_coord.enable_coord_fleet(
        [repo_at, repo_im, repo_other], home_dir=fake_home, configure_global_agy=False,
    )
    tf = fake_home / ".agentteams" / "teams.json"
    tp = fake_home / ".agentteams" / "team-projects.json"

    # (a) Refuse upsert when CWD is outside teams.json[team] (e.g. another repo or parent dir),
    #     even if workspace_root=repo_at is passed explicitly.
    monkeypatch.chdir(repo_im)
    assert _coord_runtime.upsert_verified_team_project(
        bus_dir, team="agentteams", workspace_root=repo_at, project_id="proj-im-leak", teams_file=tf,
    ) is None
    assert not tp.exists()

    monkeypatch.chdir(tmp_path)
    assert _coord_runtime.upsert_verified_team_project(
        bus_dir, team="agentteams", workspace_root=repo_at, project_id="proj-parent-leak", teams_file=tf,
    ) is None
    assert not tp.exists()

    # Missing teams.json also refuses (fail closed).
    monkeypatch.chdir(repo_at)
    assert _coord_runtime.upsert_verified_team_project(
        bus_dir, team="agentteams", workspace_root=repo_at, project_id="proj-at", teams_file=tmp_path / "missing-teams.json",
    ) is None

    # Inside a subdirectory of teams.json[team] succeeds.
    subdir = repo_at / "agentteams"
    subdir.mkdir()
    monkeypatch.chdir(subdir)
    out = _coord_runtime.upsert_verified_team_project(
        bus_dir, team="agentteams", workspace_root=repo_at, project_id="proj-at", teams_file=tf,
    )
    assert out == tp

    # (b) Refuse assigning a project_id already owned by another team.
    monkeypatch.chdir(repo_im)
    assert _coord_runtime.upsert_verified_team_project(
        bus_dir, team="infrastructure-management", workspace_root=repo_im, project_id="proj-at", teams_file=tf,
    ) is None
    assert _coord_runtime.upsert_verified_team_project(
        bus_dir, team="infrastructure-management", workspace_root=repo_im, project_id="proj-im", teams_file=tf,
    ) == tp

    # (c) _lookup_verified_project_id fails closed if two teams share the same project_id.
    assert _coord_receiver._lookup_verified_project_id(bus_dir, "agentteams", repo_at) == "proj-at"
    assert _coord_receiver._lookup_verified_project_id(bus_dir, "infrastructure-management", repo_im) == "proj-im"

    monkeypatch.chdir(repo_other)
    assert _coord_runtime.upsert_verified_team_project(
        bus_dir, team="mathagents", workspace_root=repo_other, project_id="proj-other", teams_file=tf,
    ) == tp

    corrupted = json.loads(tp.read_text(encoding="utf-8"))
    corrupted["infrastructure-management"]["project_id"] = "proj-at"
    tp.write_text(json.dumps(corrupted, indent=2), encoding="utf-8")

    assert _coord_receiver._lookup_verified_project_id(bus_dir, "agentteams", repo_at) == ""
    assert _coord_receiver._lookup_verified_project_id(bus_dir, "infrastructure-management", repo_im) == ""
    # Unrelated team with a unique project_id still resolves cleanly.
    assert _coord_receiver._lookup_verified_project_id(bus_dir, "mathagents", repo_other) == "proj-other"


# ---------------------------------------------------------------------------
# G4: Rostered-manager ML-DSA-87 feature-branch execution mode vs plan-only
# ---------------------------------------------------------------------------

@pytest.mark.skipif(not _pq_available(), reason="requires cryptography>=50.0.2 PQ-HPKE/ML-DSA-87")
def test_g4_rostered_manager_feature_branch_vs_non_rostered_and_orchestrator_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bus_dir = tmp_path / "bus"
    kdir = tmp_path / "keys"
    _coord_keyring.generate_team_keys(kdir, "infrastructure-management")
    _coord_keyring.generate_team_keys(kdir, "agentteams")
    _coord_keyring.generate_team_keys(kdir, "baseagent")
    monkeypatch.setenv(_coord_crypto.KEYRING_DIR_ENV, str(kdir))

    im_ws, _ = _setup_repo(tmp_path, "infrastructure-management")
    # agentteams has infrastructure-management on authorized-managers.txt and normal write_policy.
    at_ws, global_cfg = _setup_repo(tmp_path, "agentteams", authorized_managers=["infrastructure-management"])
    # baseagent also rosters infrastructure-management, but has write_policy == "orchestrator-only" -> stays plan-only!
    ba_ws, _ = _setup_repo(tmp_path, "baseagent", write_policy="orchestrator-only", authorized_managers=["infrastructure-management"])
    team_roots = {"infrastructure-management": im_ws, "agentteams": at_ws, "baseagent": ba_ws}

    tp_file = bus_dir.parent / _coord_receiver.TEAM_PROJECTS_FILENAME
    tp_file.write_text(
        json.dumps({
            "agentteams": {"project_id": "proj-at", "workspace_root": str(at_ws)},
            "baseagent": {"project_id": "proj-ba", "workspace_root": str(ba_ws)},
        }),
        encoding="utf-8",
    )

    def _mk_signed(sender: str, recipient: str, msg_id: str) -> dict[str, Any]:
        header = {"id": msg_id, "ts": "2026-12-21T16:00:00Z", "from": sender, "to": recipient, "handoff_id": f"h-{msg_id}", "status": "open"}
        enc = _coord_crypto.encrypt_payload(
            json.dumps({"subject": "S", "body": "B"}).encode("utf-8"),
            keyring_dir=kdir, recipient=recipient, sender=sender, header=header, sign=True, enc_version=3,
        )
        return {**header, "enc_version": 3, "encryption": enc}

    rec_out = {"action": "handoff_new_conversation", "target_agent": "orchestrator", "task_category": "review_request", "c4_injection_detected": False}

    # 1. Rostered manager -> agentteams (non-orchestrator-only): feature-branch mode!
    g_at = _coord_receiver.evaluate_d3_gates(
        bus_dir, team="agentteams", workspace_root=at_ws,
        envelope=_mk_signed("infrastructure-management", "agentteams", "m-at-1"),
        receiver_output=rec_out, team_roots=team_roots, receiver_mode="operator-gated-handoff",
        keyring_dir=kdir, team_projects_file=tp_file, global_agy_mcp_path=global_cfg,
    )
    assert g_at["allowed"] is True
    assert g_at["rostered_manager"] is True
    assert g_at["execution_mode"] == "feature-branch"
    assert "new feature branch" in g_at["prompt"]
    assert "STRICTLY FORBIDDEN" in g_at["prompt"]

    # 2. Rostered manager -> baseagent (write_policy == "orchestrator-only"): stays plan-only!
    g_ba = _coord_receiver.evaluate_d3_gates(
        bus_dir, team="baseagent", workspace_root=ba_ws,
        envelope=_mk_signed("infrastructure-management", "baseagent", "m-ba-1"),
        receiver_output=rec_out, team_roots=team_roots, receiver_mode="operator-gated-handoff",
        keyring_dir=kdir, team_projects_file=tp_file, global_agy_mcp_path=global_cfg,
    )
    assert g_ba["allowed"] is True
    assert g_ba["execution_mode"] == "plan-only"
    assert "NEVER ask the user directly" in g_ba["prompt"]
    assert "reply strictly over the message bus" in g_ba["prompt"]

    # 3. Non-rostered peer (baseagent -> agentteams): stays plan-only!
    g_peer = _coord_receiver.evaluate_d3_gates(
        bus_dir, team="agentteams", workspace_root=at_ws,
        envelope=_mk_signed("baseagent", "agentteams", "m-peer-1"),
        receiver_output=rec_out, team_roots=team_roots, receiver_mode="operator-gated-handoff",
        keyring_dir=kdir, team_projects_file=tp_file, global_agy_mcp_path=global_cfg,
    )
    assert g_peer["allowed"] is True
    assert g_peer["rostered_manager"] is False
    assert g_peer["execution_mode"] == "plan-only"


# ---------------------------------------------------------------------------
# G5: Multi-Turn Idle-Thread runState Wakeup (v1.7.5-rc.4)
# ---------------------------------------------------------------------------

@pytest.mark.skipif(not _pq_available(), reason="requires cryptography>=50.0.2 PQ-HPKE/ML-DSA-87")
def test_g5_idle_thread_runstate_continuation_vs_running_and_same_msg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """G5 E2E:
    (a) RUN_STATE_RUNNING skips cleanly without spawning.
    (b) RUN_STATE_IDLE + same initial_msg_id skips without re-spawning.
    (c) RUN_STATE_IDLE + newer Gate-1-verified msg_id (arrival_ts > last_heartbeat) spawns continuation
        handoff (bypassing Gate 6 same-thread guard) and updates active-threads.json.
    """
    from agentteams import _coord_threads

    monkeypatch.delenv("ANTIGRAVITY_LS_ADDRESS", raising=False)
    monkeypatch.delenv("ANTIGRAVITY_CSRF_TOKEN", raising=False)
    monkeypatch.setattr(_coord_runtime, "probe_antigravity_ls_health", lambda addr, csrf_token="", timeout=0.2: True)

    bus_dir = tmp_path / "bus"
    kdir = tmp_path / "keys"
    _coord_keyring.generate_team_keys(kdir, "infrastructure-management")
    _coord_keyring.generate_team_keys(kdir, "agentteams")
    monkeypatch.setenv(_coord_crypto.KEYRING_DIR_ENV, str(kdir))

    im_ws, _ = _setup_repo(tmp_path, "infrastructure-management")
    at_ws, global_cfg = _setup_repo(
        tmp_path,
        "agentteams",
        authorized_managers=["infrastructure-management"],
        brief_extra={"coord_receiver": {"default_handoff_mode": "operator_gated_gui_handoff"}},
    )
    team_roots = {"infrastructure-management": im_ws, "agentteams": at_ws}
    tp_file = bus_dir.parent / _coord_receiver.TEAM_PROJECTS_FILENAME
    tp_file.write_text(json.dumps({"agentteams": {"project_id": "proj-at-g5", "workspace_root": str(at_ws)}}), encoding="utf-8")

    t0 = 1_800_000_000.0
    _coord_runtime.publish_agy_runtime(bus_dir, ls_address="127.0.0.1:49680", csrf_token="tok-g5", source="test", now=t0)

    # Simulate Turn 1 already spawned & registered in active-threads.json + Gate 6 thread_spawns.
    _coord_threads.register_thread_session(
        bus_dir, team="agentteams", thread_key="thread-g5",
        conversation_id="conv-turn1", initial_msg_id="20261221T160000Z-turn1", now=t0,
    )
    _coord_receiver._check_and_record_gate6(
        bus_dir, team="agentteams", sender="infrastructure-management",
        correlation_id="thread-g5", lineage_depth=0, msg_id="20261221T160000Z-turn1",
        rostered_manager=True, record=True, now=t0,
    )

    def _plant_signed(msg_id: str, ts_iso: str, mtime: float) -> Path:
        header = {
            "id": msg_id, "ts": ts_iso, "from": "infrastructure-management", "to": "agentteams",
            "handoff_id": "thread-g5", "correlation_id": "thread-g5", "status": "open",
        }
        enc = _coord_crypto.encrypt_payload(
            json.dumps({"subject": "Turn", "body": "Body"}).encode("utf-8"),
            keyring_dir=kdir, recipient="agentteams", sender="infrastructure-management",
            header=header, sign=True, enc_version=3,
        )
        p = bus_dir / "agentteams" / "new" / f"{msg_id}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({**header, "enc_version": 3, "encryption": enc}), encoding="utf-8")
        os.utime(p, (mtime, mtime))
        return p

    # (c-pre) Same initial_msg_id in new/ while conv-turn1 is IDLE -> MUST skip (never re-spawn same msg).
    p_same = _plant_signed("20261221T160000Z-turn1", "2026-12-21T16:00:00Z", t0 + 10.0)
    spawns: list[dict[str, Any]] = []

    def make_post(run_state: str):
        def _post(url: str, headers: dict[str, str], payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
            if url.endswith("/GetConversation"):
                return 200, {"conversation": {"id": payload["conversationId"], "state": {"runState": run_state}}}
            if url.endswith("/CreateConversation"):
                spawns.append(payload)
                return 200, {"conversation": {"id": f"conv-turn2-{len(spawns)}"}}
            return 200, {"conversations": []}
        return _post

    res_same = coord_daemon.poll_once(
        bus_dir, team_roots, dry_run=False, receiver_mode="operator-gated-handoff",
        receiver_grace_seconds=0.0, keyring_dir=kdir, team_projects_file=tp_file,
        global_agy_mcp_path=global_cfg, wakeup_http_post=make_post("RUN_STATE_IDLE"), now=t0 + 20.0,
    )
    assert res_same[0]["decision"] == "skipped_policy"
    assert len(spawns) == 0
    p_same.unlink()

    # Now plant a NEWER Turn 2 signed message (arrival_ts = t0 + 30 > last_heartbeat = t0).
    # Use a timestamp corresponding to t0 + 30 so _arrival_ts() > t0.
    import datetime as _dt
    turn2_iso = _dt.datetime.fromtimestamp(t0 + 30.0, tz=_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    _plant_signed("20261221T160500Z-turn2", turn2_iso, t0 + 30.0)

    # (a) RUN_STATE_RUNNING -> skips cleanly without spawning.
    res_running = coord_daemon.poll_once(
        bus_dir, team_roots, dry_run=False, receiver_mode="operator-gated-handoff",
        receiver_grace_seconds=0.0, keyring_dir=kdir, team_projects_file=tp_file,
        global_agy_mcp_path=global_cfg, wakeup_http_post=make_post("RUN_STATE_RUNNING"), now=t0 + 40.0,
    )
    assert res_running[0]["decision"] == "skipped_policy"
    assert "RUN_STATE_RUNNING" in res_running[0]["reason"]
    assert len(spawns) == 0

    # (b) RUN_STATE_IDLE + newer msg_id -> spawns continuation handoff and updates active-threads.json!
    res_idle = coord_daemon.poll_once(
        bus_dir, team_roots, dry_run=False, receiver_mode="operator-gated-handoff",
        receiver_grace_seconds=0.0, keyring_dir=kdir, team_projects_file=tp_file,
        global_agy_mcp_path=global_cfg, wakeup_http_post=make_post("RUN_STATE_IDLE"), now=t0 + 50.0,
    )
    assert res_idle[0]["decision"] == "handoff_spawned"
    assert res_idle[0]["spawned"] is True
    assert res_idle[0]["conversation_id"] == "conv-turn2-1"
    assert len(spawns) == 1

    updated_thread = _coord_threads.get_active_thread(bus_dir, team="agentteams", thread_key="thread-g5", now=t0 + 55.0)
    assert updated_thread is not None
    assert updated_thread["conversation_id"] == "conv-turn2-1"
    assert updated_thread["initial_msg_id"] == "20261221T160500Z-turn2"
    assert updated_thread["last_heartbeat"] == t0 + 50.0

