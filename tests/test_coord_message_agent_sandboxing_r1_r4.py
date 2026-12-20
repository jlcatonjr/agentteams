"""Dedicated regression tests for R1–R4 cross-repository message-agent sandboxing (Invariants I-1 & I-2)."""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path
from typing import Any

import pytest

from agentteams import (
    _coord_auto_spawn,
    _coord_dispatch,
    _coord_fallback_runner,
    _coord_runtime,
    _coord_stale_watchdog,
    _coord_worker_sandbox,
    coord_daemon,
    doctor,
    rank_conformance,
)
from agentteams.cli import enable_coord


# --- R1: Read-only @repo-liaison across templates and rank_conformance ---


def test_r1_repo_liaison_template_and_rank_conformance_are_read_only() -> None:
    tmpl_path = Path(__file__).resolve().parent.parent / "agentteams" / "templates" / "universal" / "repo-liaison.template.md"
    text = tmpl_path.read_text(encoding="utf-8")
    assert "tools: ['read', 'search']" in text
    assert "'edit'" not in text.split("---", 2)[1]
    assert "'execute'" not in text.split("---", 2)[1]
    assert "'agent'" not in text.split("---", 2)[1]
    assert "RETIRED" in text
    assert "repo-liaison" not in rank_conformance.PER_AGENT_OVERRIDES


# --- R2: Fail-closed daemon & stale watchdog delivery (zero CreateConversation) ---


def test_r2_idle_wakeup_and_stale_watchdog_never_call_create_conversation(tmp_path: Path) -> None:
    bus = tmp_path / "bus"
    team_dir = bus / "alpha"
    team_dir.mkdir(parents=True)
    ws = tmp_path / "alpha-repo"
    ws.mkdir()
    (team_dir / "active-session.json").write_text(
        json.dumps({"ls_address": "127.0.0.1:4242", "project_id": "proj-1", "conversation_id": "c1", "last_activity_ts": 100.0}),
        encoding="utf-8",
    )

    called_urls: list[str] = []

    def fake_post(url: str, headers: dict[str, str], payload: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        called_urls.append(url)
        if url.endswith("/GetConversation"):
            return 200, {"conversation": {"state": {"runState": "RUN_STATE_IDLE"}}}
        raise AssertionError(f"CreateConversation must NEVER be called: {url}")

    res_idle = coord_daemon.dispatch_idle_session_wakeup(
        bus, team="alpha", msg_id="m-1", dry_run=False, http_post=fake_post, now=10_000.0
    )
    assert res_idle["action"] == "idle-wakeup-refused-unsandboxed"
    assert res_idle["woken"] is False

    res_stale = _coord_stale_watchdog.sweep_stale_sessions(
        bus, {"alpha": ws}, dry_run=False, http_post=fake_post, now=25_000.0
    )
    assert res_stale and all(r["action"] == "stale-ping-refused-unsandboxed" and r["pinged"] is False for r in res_stale)
    assert all(not u.endswith("/CreateConversation") for u in called_urls)


# --- R3: Mandatory OS sandbox, preset-only runners, strict env scrubbing ---


def test_r3_runner_refuses_arbitrary_commands_and_scrubs_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="arbitrary commands are refused"):
        _coord_worker_sandbox.resolve_hardened_runner(["/bin/sh", "-c", "id"])
    with pytest.raises(ValueError, match="arbitrary commands are refused"):
        _coord_auto_spawn.resolve_auto_spawn_runner(["python3", "-c", "pass"])

    monkeypatch.setenv("AGENTTEAMS_MANAGEMENT_SIGNING_KEY", "super-secret-hmac")
    monkeypatch.setenv("AGENTTEAMS_DECISION_KEY", "super-secret-ed25519")
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_secret")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-allowed")
    scrubbed = _coord_worker_sandbox.scrub_worker_env(tmp_dir=tmp_path)
    assert scrubbed.get("ANTHROPIC_API_KEY") == "sk-ant-allowed"
    assert scrubbed.get("TMPDIR") == str(tmp_path)
    assert "AGENTTEAMS_MANAGEMENT_SIGNING_KEY" not in scrubbed
    assert "AGENTTEAMS_DECISION_KEY" not in scrubbed
    assert "GITHUB_TOKEN" not in scrubbed


def test_r3_os_sandbox_denies_keys_bus_and_sibling_repos(tmp_path: Path) -> None:
    repos_parent = tmp_path / "repos"
    ws = repos_parent / "target-repo"
    sibling = repos_parent / "sibling-repo"
    bus = tmp_path / "bus"
    keys = tmp_path / "keys"
    tmp_dir = tmp_path / "worker-tmp"
    for d in (ws, sibling, bus, keys, tmp_dir):
        d.mkdir(parents=True)

    argv = _coord_worker_sandbox.build_worker_sandbox_argv(
        ["/bin/sh", "-c", "echo ok"],
        workspace_root=ws,
        tmp_dir=tmp_dir,
        bus_dir=bus,
        keyring_dir=keys,
    )
    if os.uname().sysname == "Darwin":
        assert argv[0].endswith("sandbox-exec")
        profile = argv[2]
        assert str(keys.resolve()) in profile
        assert str(bus.resolve()) in profile
        assert str(sibling.resolve()) in profile
        assert "(deny file-write*)" in profile
    else:
        assert "bwrap" in argv[0]

    # Unsupported platform fails closed
    with pytest.raises(_coord_worker_sandbox.ConfinementError):
        _coord_worker_sandbox.build_worker_sandbox_argv(
            ["/bin/sh", "-c", "echo ok"],
            workspace_root=ws,
            tmp_dir=tmp_dir,
            platform_override="win32",
        )


def test_r3_fallback_runner_worker_deny_includes_keys_and_bus() -> None:
    assert "**/.config/agentteams/keys/**" in _coord_fallback_runner._WORKER_DENY
    assert "**/.agentteams/bus/**" in _coord_fallback_runner._WORKER_DENY


# --- R4: Module-first launchd plist, enable-coord deny merge, doctor check ---


def test_r4_launchd_plist_defaults_hardened_and_inspect_flags_legacy(tmp_path: Path) -> None:
    xml = _coord_runtime.generate_launchd_plist(teams_file=tmp_path / "teams.json", bus_dir=tmp_path / "bus")
    assert "<string>--fallback-runner</string>" in xml
    assert "<string>claude</string>" in xml
    assert "<string>--execute</string>" in xml
    assert "<string>--idle-wakeup</string>" not in xml
    assert "<string>--stale-watchdog</string>" not in xml

    with pytest.raises(ValueError, match="Invariant I-1"):
        _coord_runtime.generate_launchd_plist(idle_wakeup=True)

    legacy_plist = tmp_path / "legacy.plist"
    legacy_plist.write_text(
        """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.agentteams.coord-daemon</string>
  <key>ProgramArguments</key><array>
    <string>/usr/bin/python3</string><string>-m</string><string>agentteams.coord_daemon</string>
    <string>--idle-wakeup</string><string>--execute</string>
  </array>
</dict></plist>
""",
        encoding="utf-8",
    )

    class _FakeCompleted:
        returncode = 0
        stdout = "--idle-wakeup --execute"
        stderr = ""

    inspected = _coord_runtime.inspect_launchd_plist(legacy_plist, run_fn=lambda *a, **k: _FakeCompleted())
    assert inspected["ok"] is False
    assert any("--idle-wakeup" in w for w in inspected["hardening_warnings"])


def test_r4_enable_coord_merges_claude_keyring_bus_denies_and_doctor_verifies(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / ".claude").mkdir(parents=True)
    res = enable_coord._merge_claude_settings_hooks(repo, "alpha", dry_run=False)
    assert res["changed"] is True
    settings = json.loads((repo / ".claude" / "settings.json").read_text(encoding="utf-8"))
    deny = settings["permissions"]["deny"]
    for rule in enable_coord.CLAUDE_COORD_DENY_RULES:
        assert rule in deny

    # Doctor passes cleanly when all rules are present
    lines_ok, fails_ok = doctor._ide_overlays(repo)
    assert fails_ok == 0
    assert not any("keyring/bus permissions.deny" in ln for ln in lines_ok)

    # Removing deny rules triggers doctor warning
    settings["permissions"]["deny"] = []
    (repo / ".claude" / "settings.json").write_text(json.dumps(settings), encoding="utf-8")
    lines_warn, _ = doctor._ide_overlays(repo)
    assert any("keyring/bus permissions.deny" in ln for ln in lines_warn)


def test_r1_orchestrator_workflows_retires_protocol_2_and_reassigns_log() -> None:
    wf_path = (
        Path(__file__).resolve().parent.parent
        / "agentteams"
        / "templates"
        / "universal"
        / "orchestrator-workflows.reference.template.md"
    )
    text = wf_path.read_text(encoding="utf-8")
    assert "Protocol 2 retired under Invariant I-2" in text
    assert "invoke `@repo-liaison` → Protocol 2 (Update Adjacent Repo Docs)" not in text
    assert "invoke `@repo-liaison` (Protocol 5, read-only) to audit/deduplicate" in text


@pytest.mark.parametrize("mode", [None, "grant"])
def test_r1_goose_repo_liaison_strips_developer_and_sub_recipe_inheritance(mode: str | None) -> None:
    from agentteams import analyze
    from agentteams.frameworks.goose import GooseAdapter

    desc: dict[str, Any] = {
        "project_goal": "Test project goal long enough for manifest validation",
        "project_name": "GooseR1",
        "components": [{"slug": "core", "name": "Core"}],
    }
    if mode is not None:
        desc["goose_tool_scoping"] = mode
    manifest = analyze.build_manifest(desc, framework="goose")
    adapter = GooseAdapter()

    liaison_md = "---\nname: Repo Liaison\ndescription: Read-only liaison\ntools: ['read', 'search']\n---\nBody.\n"
    liaison_yaml = adapter.render_agent_file(liaison_md, "repo-liaison", manifest)
    assert "name: developer" not in liaison_yaml
    assert "name: summon" not in liaison_yaml
    if mode is None:
        assert "extensions: []" in liaison_yaml
    else:
        assert "agentteams_readfs" in liaison_yaml

    orch_md = "---\nname: Orchestrator\ndescription: Orch\ntools: ['read', 'edit', 'search', 'execute', 'agent']\n---\nBody.\n"
    orch_yaml = adapter.render_agent_file(orch_md, "orchestrator", manifest)
    assert "repo-liaison.yaml" not in orch_yaml


def test_r3_codex_preset_disables_mcp_servers(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake_codex = tmp_path / "codex"
    fake_codex.write_text("#!/bin/sh\necho ok\n", encoding="utf-8")
    fake_codex.chmod(0o755)
    monkeypatch.setattr(_coord_worker_sandbox.shutil, "which", lambda name, path=None: str(fake_codex) if name == "codex" else None)

    preset, argv = _coord_worker_sandbox.resolve_hardened_runner(["codex"], prompt="check")
    assert preset == "codex"
    assert "--sandbox" in argv and "read-only" in argv
    assert "mcp_servers={}" in argv
    assert "mcp_servers.agentteams-coord.enabled=false" in argv


def test_r3_worker_egress_proxy_blocks_unlisted_hosts_and_wires_seatbelt(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    import socket

    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://custom.llm.internal:8443/v1")
    hosts = _coord_worker_sandbox.resolve_allowed_egress_hosts()
    assert "api.anthropic.com:443" in hosts
    assert "api.openai.com:443" in hosts
    assert "custom.llm.internal:8443" in hosts

    with _coord_worker_sandbox.worker_egress_proxy(frozenset({"api.anthropic.com:443"})) as port:
        with socket.create_connection(("127.0.0.1", port), timeout=5) as sock:
            sock.sendall(b"CONNECT evil.example:443 HTTP/1.1\r\nHost: evil.example:443\r\n\r\n")
            resp = sock.recv(1024)
        assert b"403 Forbidden" in resp

    ws = tmp_path / "ws"
    wt = tmp_path / "tmp"
    ws.mkdir()
    wt.mkdir()
    if os.uname().sysname == "Darwin":
        with _coord_worker_sandbox.sandboxed_worker_context(
            ["/bin/echo", "ok"], workspace_root=ws, tmp_dir=wt
        ) as (sandboxed_argv, env):
            assert sandboxed_argv[0].endswith("sandbox-exec")
            profile = sandboxed_argv[2]
            assert "(deny network*)" in profile
            assert '(allow network* (remote ip "localhost:' in profile
            assert env.get("HTTPS_PROXY", "").startswith("http://127.0.0.1:")
            assert env.get("https_proxy") == env.get("HTTPS_PROXY")


def test_r1_coord_read_pointer_verifies_registered_team_root_and_origin(tmp_path: Path) -> None:
    import hashlib
    from agentteams.mcp_servers import coord as coord_mcp
    from agentteams.mcp_servers._stdio import ToolError

    home = tmp_path / "home"
    repos = home / "githubrepositories"
    alpha_repo = repos / "alpha"
    beta_repo = repos / "beta"
    unregistered_repo = repos / "unregistered"
    for r in (alpha_repo, beta_repo, unregistered_repo):
        (r / "references" / "cross-orchestrator-requests").mkdir(parents=True)

    alpha_doc = alpha_repo / "references" / "cross-orchestrator-requests" / "a.md"
    alpha_doc.write_text("from alpha", encoding="utf-8")
    alpha_sha = hashlib.sha256(b"from alpha").hexdigest()

    unreg_doc = unregistered_repo / "references" / "cross-orchestrator-requests" / "u.md"
    unreg_doc.write_text("from unregistered", encoding="utf-8")
    unreg_sha = hashlib.sha256(b"from unregistered").hexdigest()

    bus_dir = home / ".agentteams" / "bus"
    cfg_alpha = coord_mcp.CoordServerConfig(
        bus_dir=bus_dir, pinned_team="alpha", team_roots={"alpha": alpha_repo, "beta": beta_repo}, home_dir=home,
    )
    coord_mcp.dispatch_tool(
        "coord_enqueue",
        {"recipient": "beta", "subject": "hi", "body": "see pointer"},
        alpha_repo,
        cfg_alpha,
    )
    cfg = coord_mcp.CoordServerConfig(
        bus_dir=bus_dir,
        pinned_team="beta",
        team_roots={"alpha": alpha_repo, "beta": beta_repo},
        allow_peer_pointers=True,
        peer_base_dir=repos,
        home_dir=home,
    )
    claimed_res = coord_mcp.dispatch_tool("coord_claim", {"lease_seconds": 120}, beta_repo, cfg)
    assert claimed_res["claimed"] is True
    claimed = claimed_res["message"]

    # Unregistered team root is refused when team_roots is configured
    with pytest.raises(ToolError, match="outside all registered team_roots"):
        coord_mcp.dispatch_tool(
            "coord_read_pointer",
            {"artifact_path": "~/githubrepositories/unregistered/references/cross-orchestrator-requests/u.md", "expected_sha256": unreg_sha},
            beta_repo,
            cfg,
        )

    # Wrong from_team is refused
    with pytest.raises(ToolError, match="does not match registered root"):
        coord_mcp.dispatch_tool(
            "coord_read_pointer",
            {"artifact_path": "~/githubrepositories/alpha/references/cross-orchestrator-requests/a.md", "expected_sha256": alpha_sha, "from_team": "beta"},
            beta_repo,
            cfg,
        )

    # Matching claimed msg_id origin succeeds
    res = coord_mcp.dispatch_tool(
        "coord_read_pointer",
        {"artifact_path": "~/githubrepositories/alpha/references/cross-orchestrator-requests/a.md", "expected_sha256": alpha_sha, "msg_id": claimed["id"]},
        beta_repo,
        cfg,
    )
    assert res["content"] == "from alpha"


def test_r4_launchd_plist_xml_escapes_and_flags_legacy_runner(tmp_path: Path) -> None:
    xml = _coord_runtime.generate_launchd_plist(
        label="com.test&<demo>", teams_file=tmp_path / "teams.json", bus_dir=tmp_path / "bus"
    )
    assert "<string>com.test&amp;&lt;demo&gt;</string>" in xml
    warnings = _coord_runtime._check_launchd_hardening(["python3", "-m", "agentteams.coord_daemon", "--runner", "claude"])
    assert any("--runner" in w for w in warnings)


def test_r3_nested_sibling_repo_group_denies_grandparent_siblings(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    fake_home = tmp_path / "home"
    repos_root = fake_home / "githubrepositories"
    group_dir = repos_root / "vk"
    target = group_dir / "portal"
    sibling_in_group = group_dir / "collector"
    sibling_top = repos_root / "infrastructureManagement"
    for d in (target, sibling_in_group, sibling_top):
        d.mkdir(parents=True)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: fake_home))
    _key_dir, denies = _coord_worker_sandbox.collect_worker_deny_reads(target)
    assert str(sibling_in_group) in denies
    assert str(sibling_top) in denies
    assert str(target) not in denies
    assert str(group_dir) not in denies


def test_r1_repo_liaison_handoff_labels_retired() -> None:
    tmpl_path = Path(__file__).resolve().parent.parent / "agentteams" / "templates" / "universal" / "repo-liaison.template.md"
    text = tmpl_path.read_text(encoding="utf-8")
    assert "Security Review for Cross-Repo Write" not in text
    assert "Conflict Audit After Cross-Repo Change" not in text


# --- Surface roster & directive ledger resolution (Part 2 post-production fix) ---


def test_surface_roster_and_directive_ledger_resolution(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from datetime import datetime, timedelta, timezone
    from agentteams.cli import management_directives as md

    repo = tmp_path / "managed-repo"
    claude_refs = repo / ".claude" / "agents" / "references"
    claude_refs.mkdir(parents=True)
    (claude_refs / "authorized-managers.txt").write_text("infrastructure-management\n", encoding="utf-8")

    # 1. Surface roster resolves cleanly when top-level references/authorized-managers.txt is absent
    assert md.resolve_directive_team_root(repo) == repo / ".claude" / "agents"
    assert "infrastructure-management" in md._read_manager_roster(repo)

    # 2. Issuing a directive against repo root writes ledger into the resolved surface dir and verifies via _coord_dispatch
    strong_key = "k9x2m7p4q8r1s6t3u5v0w2y4z8a1b3c5d7e9f0g2"
    monkeypatch.setenv(md.MGMT_KEY_ENV, strong_key)
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    expires = (datetime.now(timezone.utc) + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    rec = md.issue_directive(
        root=repo,
        directive_id="dir-surface-001",
        manager_team="infrastructure-management",
        managed_team="mathagents",
        task_scope="audit-readonly-status",
        expires_at=expires,
        max_uses=1,
        approver="operator",
        timestamp=now_iso,
        key=strong_key,
    )
    assert (claude_refs / "management-directives.log.csv").is_file()
    auth = _coord_dispatch.verify_handoff_authority(
        {"directive_id": rec["directive_id"], "from": "infrastructure-management"},
        repo,
        key=strong_key,
    )
    assert auth["authorized"] is True
    assert auth["directive_id"] == "dir-surface-001"

    # 3. Conflicting rosters across surfaces fail closed
    gh_refs = repo / ".github" / "agents" / "references"
    gh_refs.mkdir(parents=True)
    (gh_refs / "authorized-managers.txt").write_text("other-manager\n", encoding="utf-8")
    with pytest.raises(md.MgmtDirectiveError, match="disagrees across surfaces"):
        md.resolve_directive_team_root(repo)
