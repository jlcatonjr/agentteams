"""Comprehensive regression tests for agentteams v1.7.14 (G1-G5, G6a, G7)."""

from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import stat
import subprocess
import sys
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any

import pytest

from agentteams import (
    _coord_auto_spawn,
    _coord_backend,
    _coord_bus,
    _coord_crypto,
    _coord_dispatch,
    _coord_keyring,
    _coord_lifecycle,
    _coord_mode2b_supervisor,
    _coord_notify,
    _coord_receiver,
    _coord_runtime,
    _coord_team_projects,
    _coord_threads,
    _doctor_coord,
    coord,
    feature_catalog,
    local_ci,
    source_provenance,
)
from agentteams.cli import app as cli_app, coord_provision, enable_coord, management_directives as md
from agentteams.mcp_servers import _coord_pointer, coord as coord_mcp
from agentteams.mcp_servers._stdio import ToolError


def _git(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "Test",
        "GIT_AUTHOR_EMAIL": "test@example.com",
        "GIT_COMMITTER_NAME": "Test",
        "GIT_COMMITTER_EMAIL": "test@example.com",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": "/dev/null",
    }
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, env=env, check=False)


# ---------------------------------------------------------------------------
# G1: Non-lossy is_ack_reply lifecycle, .hook-seen & coord_ack_replies
# ---------------------------------------------------------------------------


def _pq_available() -> bool:
    try:
        from cryptography.hazmat.primitives.asymmetric import mlkem  # noqa: F401
        return True
    except ImportError:
        return False


def test_g1_ack_reply_ttl_batch_drain_and_hook_seen_no_pq(tmp_path: Path) -> None:
    assert _coord_dispatch.is_unsigned_ack_reply_envelope is _coord_dispatch.is_non_directive_ack_reply_envelope
    bus = tmp_path / "bus"
    ws = tmp_path / "assigner-ws"
    ws.mkdir()

    subst = _coord_bus.enqueue_message(
        bus,
        recipient="assigner",
        sender="worker",
        subject="Re: [closed] T-sub",
        body="Completed audit with findings.",
        status="closed",
        correlation_id="corr-g1-sub",
        is_ack_reply=True,
        artifacts=[{"path": "~/repos/worker/reports/out.md", "sha256": "a" * 64}],
    )
    blocked = _coord_bus.enqueue_message(
        bus,
        recipient="assigner",
        sender="worker",
        subject="Re: [blocked] T-blk",
        body="Blocked pending operator decision.",
        status="blocked",
        correlation_id="corr-g1-blk",
        is_ack_reply=True,
    )
    hc1 = _coord_dispatch.hook_check(None, team="assigner", bus_dir=bus, record_seen=True)
    ids1 = {it["id"] for it in hc1["items"]}
    assert subst.stem in ids1 and blocked.stem in ids1
    hc2 = _coord_dispatch.hook_check(None, team="assigner", bus_dir=bus, record_seen=True)
    ids2 = {it["id"] for it in hc2["items"]}
    assert subst.stem not in ids2 and blocked.stem in ids2
    res = _coord_lifecycle.archive_ack_replies(bus, team="assigner", include_substantive=True)
    assert subst.stem in res["archived_ids"] and blocked.stem not in res["archived_ids"]


@pytest.mark.skipif(not _pq_available(), reason="requires cryptography>=50.0.2 PQ-HPKE/ML-DSA-87")
def test_g1_ack_reply_lifecycle_batch_drain_ttl_and_hook_seen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert _coord_dispatch.is_unsigned_ack_reply_envelope is _coord_dispatch.is_non_directive_ack_reply_envelope
    bus = tmp_path / "bus"
    kdir = tmp_path / "keys"
    _coord_keyring.generate_team_keys(kdir, "worker")
    _coord_keyring.generate_team_keys(kdir, "assigner")
    ws = tmp_path / "assigner-ws"
    ws.mkdir()
    team_roots = {"worker": tmp_path / "worker-ws", "assigner": ws}

    # 1. Substantive closed reply (custom body + artifact) stays visible and is NOT auto-archived by daemon sweep
    subst = _coord_bus.enqueue_message(
        bus,
        recipient="assigner",
        sender="worker",
        subject="Re: [closed] T-1",
        body="Completed audit with findings.",
        status="closed",
        correlation_id="corr-g1",
        is_ack_reply=True,
        artifacts=[{"path": "~/repos/worker/reports/out.md", "sha256": "a" * 64}],
        encryption={"mode": "required", "encrypt_bus": True, "keyring_dir": str(kdir)},
    )
    # 2. Signed boilerplate closed receipt IS auto-archived after Gate-1 ML-DSA-87 verification (I1)
    boiler = _coord_bus.enqueue_message(
        bus,
        recipient="assigner",
        sender="worker",
        subject="Re: [closed] T-2",
        body="Task 20261229T000000Z-abc123 acknowledged with outcome=closed by worker.",
        status="closed",
        correlation_id="corr-g1-boiler",
        is_ack_reply=True,
        encryption={"mode": "required", "encrypt_bus": True, "keyring_dir": str(kdir)},
    )
    # 3. Unsigned local forged closed boilerplate receipt MUST NOT be auto-archived (Invariant I1)
    forged = _coord_bus.enqueue_message(
        bus,
        recipient="assigner",
        sender="worker",
        subject="Re: [closed] forged",
        body="Task 20261229T000001Z-forged acknowledged with outcome=closed by worker.",
        status="closed",
        correlation_id="corr-forged",
        is_ack_reply=True,
    )
    # 4. Blocked ack reply stays surfaced across hook-check turns
    blocked = _coord_bus.enqueue_message(
        bus,
        recipient="assigner",
        sender="worker",
        subject="Re: [blocked] T-3",
        body="Blocked pending operator decision.",
        status="blocked",
        correlation_id="corr-blocked",
        is_ack_reply=True,
    )

    sweep = _coord_lifecycle.sweep_closed_ack_replies(
        bus, team="assigner", workspace_root=ws, team_roots=team_roots, keyring_dir=kdir
    )
    assert sweep["archived_boilerplate"] == [boiler.stem]
    assert (bus / "assigner" / "done" / boiler.name).is_file()
    assert (bus / "assigner" / "new" / subst.name).is_file()
    assert (bus / "assigner" / "new" / forged.name).is_file()

    # hook-check surfaces substantive + blocked once (boilerplate forged closed receipt is skipped by include_terminal=False),
    # then suppresses seen closed acks on turn 2 while keeping blocked surfaced.
    hc1 = _coord_dispatch.hook_check(None, team="assigner", bus_dir=bus, record_seen=True)
    ids1 = {it["id"] for it in hc1["items"]}
    assert subst.stem in ids1 and blocked.stem in ids1 and forged.stem not in ids1

    hc2 = _coord_dispatch.hook_check(None, team="assigner", bus_dir=bus, record_seen=True)
    ids2 = {it["id"] for it in hc2["items"]}
    assert subst.stem not in ids2 and forged.stem not in ids2
    assert blocked.stem in ids2

    # include_terminal=True in list_inbox still returns both substantive and forged closed ack replies
    term_ids = {it["id"] for it in coord.list_inbox(None, team="assigner", bus_dir=bus, include_terminal=True)}
    assert subst.stem in term_ids and forged.stem in term_ids

    # coord_ack_replies MCP tool drains matching closed ack replies without touching blocked or sending replies
    cfg = coord_mcp.CoordServerConfig(bus_dir=bus, pinned_team="assigner", allowed_teams=frozenset({"assigner", "worker"}))
    res = coord_mcp.dispatch_tool(
        "coord_ack_replies",
        {"correlation_id": "corr-g1", "notify_sender": True},
        ws,
        cfg,
    )
    assert res["archived_count"] == 1
    assert res["archived_ids"] == [subst.stem]
    assert res["notified"] is False
    assert (bus / "assigner" / "done" / subst.name).is_file()
    assert (bus / "assigner" / "new" / blocked.name).is_file()
    assert not (bus / "worker" / "new").exists() or list((bus / "worker" / "new").glob("*.json")) == []

    # TTL >= 24h clamp and aging sweep
    monkeypatch.setenv(_coord_lifecycle.ACK_REPLY_TTL_ENV, "2")
    assert _coord_lifecycle.resolve_ack_reply_ttl_hours() == 24.0
    future_now = _dt.datetime.now(_dt.timezone.utc) + _dt.timedelta(hours=25)
    sweep_ttl = _coord_lifecycle.sweep_closed_ack_replies(
        bus, team="assigner", workspace_root=ws, team_roots=team_roots, keyring_dir=kdir, now=future_now
    )
    assert forged.stem in sweep_ttl["archived_ttl"]
    assert (bus / "assigner" / "new" / blocked.name).is_file()


# ---------------------------------------------------------------------------
# G2: Canonical team-projects.json, I2 provisional discovery & provision alignment
# ---------------------------------------------------------------------------


def test_g2_canonical_migration_and_i2_provisional_discovery(tmp_path: Path) -> None:
    home = tmp_path / "home"
    bus = home / ".agentteams" / "bus"
    bus.mkdir(parents=True)
    repos = home / "repos"
    repo_a = repos / "alpha"
    repo_b = repos / "beta"
    repo_wt = repos / "alpha-wt"
    for d in (repo_a, repo_b, repo_wt):
        d.mkdir(parents=True)
    (repo_a / ".git").mkdir()
    (repo_b / ".git").mkdir()
    (repo_wt / ".git").write_text("gitdir: ../alpha/.git/worktrees/wt1\n", encoding="utf-8")

    tf = home / ".agentteams" / "teams.json"
    tf.write_text(json.dumps({"teams": {"alpha": str(repo_a), "beta": str(repo_b)}}), encoding="utf-8")
    tf.chmod(0o600)

    # Legacy <bus_dir>/team-projects.json migrates once to ~/.agentteams/team-projects.json
    (bus / "team-projects.json").write_text(
        json.dumps({"projects": {"legacy-team": {"project_id": "proj-legacy-1"}}}),
        encoding="utf-8",
    )

    ws_storage = home / "Library" / "Application Support" / "Antigravity" / "User" / "workspaceStorage"
    # Valid 1:1 entry for alpha
    d1 = ws_storage / "proj-alpha-uuid"
    d1.mkdir(parents=True)
    (d1 / "workspace.json").write_text(json.dumps({"folder": f"file://{repo_a}"}), encoding="utf-8")
    # Multi-root .code-workspace refused
    d2 = ws_storage / "proj-multi"
    d2.mkdir(parents=True)
    (d2 / "workspace.json").write_text(json.dumps({"configuration": f"file://{repo_b}/x.code-workspace"}), encoding="utf-8")
    # Linked worktree refused
    d3 = ws_storage / "proj-wt-uuid"
    d3.mkdir(parents=True)
    (d3 / "workspace.json").write_text(json.dumps({"folder": f"file://{repo_wt}"}), encoding="utf-8")
    # Invalid project_id chars refused
    d4 = ws_storage / "bad pid!"
    d4.mkdir(parents=True)
    (d4 / "workspace.json").write_text(json.dumps({"folder": f"file://{repo_b}"}), encoding="utf-8")

    res = _coord_team_projects.discover_provisional_team_projects(
        bus, home_dir=home, teams_file=tf, workspace_storage_dirs=[ws_storage]
    )
    assert res["discovered"] == {"alpha": "proj-alpha-uuid"}
    tp_path = home / ".agentteams" / "team-projects.json"
    tp_data = json.loads(tp_path.read_text(encoding="utf-8"))
    assert tp_data["alpha"]["source"] == _coord_team_projects.PROVISIONAL_SOURCE
    assert tp_data["legacy-team"]["project_id"] == "proj-legacy-1"
    assert "beta" not in tp_data  # never opened cleanly -> unbound

    # Live hook verification upgrades provisional -> hook-verified
    orig_cwd = Path.cwd()
    try:
        os.chdir(repo_a)
        _coord_team_projects.upsert_verified_team_project(
            bus, team="alpha", workspace_root=repo_a, project_id="proj-alpha-uuid", teams_file=tf
        )
    finally:
        os.chdir(orig_cwd)
    tp_data2 = json.loads(tp_path.read_text(encoding="utf-8"))
    assert tp_data2["alpha"]["source"] == _coord_team_projects.VERIFIED_SOURCE


def test_g2_update_merge_enrolls_coord_unless_opted_out(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    (tmp_path / "home" / ".gemini" / "antigravity").mkdir(parents=True)
    repo = tmp_path / "unenrolled"
    repo.mkdir()
    (repo / "brief.json").write_text(json.dumps({"team_id": "unenrolled-team"}), encoding="utf-8")
    manifest: dict[str, Any] = {}

    class _Args:
        no_vscode_tasks = False
        no_coord = False
        update = True
        merge = True
        agent_check_force = False
        coord_force = False
        team_id = "unenrolled-team"

    coord_provision.apply_cli_opts(manifest, _Args(), {"team_id": "unenrolled-team"})
    rep = coord_provision.auto_provision_coord(manifest, repo)
    assert rep is not None
    assert rep["repos"][0]["status"] == "enabled"
    assert (repo / ".mcp.json").is_file()

    # auto_enable_coord=False still opts out
    manifest2: dict[str, Any] = {}
    coord_provision.apply_cli_opts(manifest2, _Args(), {"team_id": "unenrolled-team", "auto_enable_coord": False})
    rep2 = coord_provision.auto_provision_coord(manifest2, repo)
    assert rep2 == {"status": "opted-out"}
    assert feature_catalog.entries_by_key()["coordination_protocol.queue_mode"].default == "maildir"


# ---------------------------------------------------------------------------
# G3: Authenticated vs unauthenticated LS health probe & cold-write guard
# ---------------------------------------------------------------------------


def test_g3_probe_401_distinction_and_cold_write_guard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ANTIGRAVITY_CONVERSATION_ID", raising=False)
    monkeypatch.delenv("ANTIGRAVITY_LS_ADDRESS", raising=False)
    monkeypatch.delenv("ANTIGRAVITY_CSRF_TOKEN", raising=False)
    monkeypatch.delenv("ANTIGRAVITY_PROJECT_ID", raising=False)
    class _AuthHandler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            ln = int(self.headers.get("Content-Length") or 0)
            if ln:
                self.rfile.read(ln)
            body = b'{"code":"unauthenticated"}'
            self.send_response(401)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

    srv = HTTPServer(("127.0.0.1", 0), _AuthHandler)
    addr_401 = f"127.0.0.1:{srv.server_address[1]}"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    bus = tmp_path / "bus"
    ws = tmp_path / "ws"
    ws.mkdir()
    try:
        # Unauthenticated port detection succeeds on 401; authenticated wakeup probe rejects 401 fail-closed
        assert _coord_runtime.probe_antigravity_ls_health(addr_401, csrf_token="") is True
        assert _coord_runtime.probe_antigravity_ls_health(addr_401, csrf_token="bad-tok") is False
        assert _coord_runtime.probe_antigravity_ls_health(addr_401, require_auth=True) is False

        # Cold-write guard rejects dead / 401-with-token endpoint when .agy-runtime.json is absent
        assert _coord_runtime.publish_agy_runtime(bus, ls_address=addr_401, csrf_token="bad-tok") is None
        assert not (bus / _coord_runtime.AGY_RUNTIME_FILENAME).exists()
        assert _coord_runtime.record_active_session(
            bus, team="alpha", workspace_root=ws, ls_address=addr_401, csrf_token="bad-tok"
        ) is None
    finally:
        srv.shutdown()
        srv.server_close()


# ---------------------------------------------------------------------------
# G4: Confined governed deliverables, linked worktrees & spin-free Mode 2B
# ---------------------------------------------------------------------------


def test_g4_governed_deliverables_linked_worktree_and_mode2b_deferral(tmp_path: Path) -> None:
    home = tmp_path / "home"
    repos = home / "githubrepositories" / "org" / "group"
    main_repo = repos / "alpha"
    wt_repo = home / "worktrees" / "alpha-wt"
    nested_repo = main_repo / "subrepo"
    for d in (main_repo, nested_repo):
        (d / "reports").mkdir(parents=True)
    wt_repo.parent.mkdir(parents=True, exist_ok=True)
    _git(main_repo, "init", "-b", "main")
    (main_repo / ".gitignore").write_text("reports/ignored.md\n", encoding="utf-8")
    _git(main_repo, "add", ".gitignore")
    _git(main_repo, "commit", "-qm", "init")
    # Create linked git worktree cleanly via git
    res_wt = _git(main_repo, "worktree", "add", "-b", "feat/wt", str(wt_repo))
    assert res_wt.returncode == 0, res_wt.stderr
    (wt_repo / "reports").mkdir(exist_ok=True)
    wt_doc = wt_repo / "reports" / "eval.md"
    wt_doc.write_text("# Clean Eval\nNo secrets.\n", encoding="utf-8")
    wt_sha = hashlib.sha256(wt_doc.read_bytes()).hexdigest()

    # Nested independent git repo must be rejected
    _git(nested_repo, "init", "-b", "main")
    nest_doc = nested_repo / "reports" / "leak.md"
    nest_doc.write_text("nested\n", encoding="utf-8")
    nest_sha = hashlib.sha256(nest_doc.read_bytes()).hexdigest()

    # Gitignored report must be rejected
    ign_doc = main_repo / "reports" / "ignored.md"
    ign_doc.write_text("ignored\n", encoding="utf-8")
    ign_sha = hashlib.sha256(ign_doc.read_bytes()).hexdigest()

    # Report containing /Users/alice OPSEC or secret token must be rejected
    opsec_doc = main_repo / "reports" / "opsec.md"
    opsec_doc.write_text("path /Users/alice/secret\n", encoding="utf-8")
    opsec_sha = hashlib.sha256(opsec_doc.read_bytes()).hexdigest()

    team_roots = {"alpha": main_repo}
    ok_wt, res_wt_read = _coord_pointer.verify_and_read_pointer_bytes(
        "~/worktrees/alpha-wt/reports/eval.md", wt_sha,
        home_dir=home, team_roots=team_roots, expected_sender_team="alpha",
    )
    assert ok_wt is True and "Clean Eval" in res_wt_read["text"]

    ok_nest, res_nest = _coord_pointer.verify_and_read_pointer_bytes(
        "~/githubrepositories/org/group/alpha/subrepo/reports/leak.md", nest_sha,
        home_dir=home, team_roots=team_roots, expected_sender_team="alpha",
    )
    assert ok_nest is False and res_nest["reason_code"] == "pointer-inside-nested-git-repo"

    ok_ign, res_ign = _coord_pointer.verify_and_read_pointer_bytes(
        "~/githubrepositories/org/group/alpha/reports/ignored.md", ign_sha,
        home_dir=home, team_roots=team_roots, expected_sender_team="alpha",
    )
    assert ok_ign is False and res_ign["reason_code"] == "pointer-gitignored"

    ok_opsec, res_opsec = _coord_pointer.verify_and_read_pointer_bytes(
        "~/githubrepositories/org/group/alpha/reports/opsec.md", opsec_sha,
        home_dir=home, team_roots=team_roots, expected_sender_team="alpha",
    )
    assert ok_opsec is False and res_opsec["reason_code"] == "pointer-opsec-home-path-refused"

    # Mode 2B non-directive missing/unpushed pointer defers without outcome=blocked spin
    bus = home / ".agentteams" / "bus"
    env_nd = _coord_bus.enqueue_message(
        bus,
        recipient="beta",
        sender="alpha",
        subject="Peer report",
        body="See attached",
        artifacts=[{"path": "~/githubrepositories/org/group/alpha/reports/not-yet-pushed.md", "sha256": "a" * 64}],
    )
    msg_id = env_nd.stem
    claimed_nd = _coord_bus.claim_specific_message(bus, team="beta", msg_path=env_nd, lease_seconds=120, claimed_by_instance="inst-m2b")
    assert claimed_nd is not None
    job = {
        "bus_dir": str(bus),
        "team": "beta",
        "workspace_root": str(tmp_path / "beta-ws"),
        "msg_id": msg_id,
        "claimed_path": str(claimed_nd["claimed_path"]),
        "instance": "inst-m2b",
        "provider": "claude",
        "inner_argv": ["claude", "-p", "prompt"],
        "readonly": True,
        "encryption_mode": "off",
        "team_roots": {"alpha": str(main_repo)},
    }
    (tmp_path / "beta-ws").mkdir()
    rc = _coord_mode2b_supervisor.run_mode2b_supervisor_job(job, home_dir=home)
    assert rc == 0
    assert (bus / "beta" / "new" / env_nd.name).is_file()
    budget = _coord_receiver.check_handoff_attempt_budget(bus, team="beta", msg_id=msg_id, dry_run=True)
    assert budget is not None and budget["action"] == "mode2b-pointer-deferred"


# ---------------------------------------------------------------------------
# G5: coord_claim active-thread affinity, exclude_directives & single-waiter lock
# ---------------------------------------------------------------------------


def test_g5_coord_claim_thread_affinity_filters_and_wait_lock(tmp_path: Path) -> None:
    bus = tmp_path / "bus"
    ws = tmp_path / "ws"
    ws.mkdir()
    _coord_bus.enqueue_message(
        bus, recipient="alpha", sender="peer", subject="Owned", body="b1", correlation_id="thread-owned"
    )
    _coord_bus.enqueue_message(
        bus, recipient="alpha", sender="peer", subject="Directive", body="b2",
        correlation_id="thread-dir", directive_id="DIR-1",
    )
    _coord_bus.enqueue_message(
        bus, recipient="alpha", sender="peer", subject="Ack", body="b3",
        correlation_id="thread-ack", is_ack_reply=True, status="closed",
    )
    _coord_threads.register_thread_session(
        bus, team="alpha", thread_key="thread-owned", conversation_id="conv-owner-1"
    )

    cfg_other = coord_mcp.CoordServerConfig(
        bus_dir=bus, pinned_team="alpha", instance_id="conv-other-2", exclude_directives=True
    )
    # Server-enforced exclude_directives=True cannot be overridden by exclude_directives=False;
    # owned thread is skipped, ack reply is excluded -> nothing claimed.
    r_none = coord_mcp.dispatch_tool(
        "coord_claim", {"exclude_ack_replies": True, "exclude_directives": False}, ws, cfg_other
    )
    assert r_none["claimed"] is False

    # Explicit correlation_id claims the owned thread
    r_corr = coord_mcp.dispatch_tool("coord_claim", {"correlation_id": "thread-owned"}, ws, cfg_other)
    assert r_corr["claimed"] is True and r_corr["message"]["correlation_id"] == "thread-owned"

    # Single-waiter flock inside 0700 bus_dir/.wait-locks/
    with _coord_lifecycle.acquire_single_waiter_lock(bus, team="alpha", agent="orchestrator", correlation_id="t1") as (acq1, _):
        assert acq1 is True
        with _coord_lifecycle.acquire_single_waiter_lock(bus, team="alpha", agent="orchestrator", correlation_id="t1") as (acq2, pid2):
            assert acq2 is False
            assert pid2 == os.getpid()
        assert stat.S_IMODE((bus / _coord_lifecycle.WAIT_LOCK_DIRNAME).stat().st_mode) == 0o700


# ---------------------------------------------------------------------------
# G6a: Surface directive path resolution & fail-closed monotonic ledger union
# ---------------------------------------------------------------------------


def test_g6a_surface_roster_and_monotonic_ledger_union(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = tmp_path / "managed"
    agents_refs = repo / ".agents" / "agents" / "references"
    agents_refs.mkdir(parents=True)
    (agents_refs / "authorized-managers.txt").write_text("mgr-team\n", encoding="utf-8")

    # _coord_auto_spawn and coord_provision resolve .agents/agents/references/ cleanly
    managers, rel = _coord_auto_spawn._read_receiver_authorized_managers(repo)
    assert managers == {"mgr-team"} and ".agents/agents/references/authorized-managers.txt" in rel
    summary = coord_provision.build_host_readiness_summary("managed", repo, home_dir=tmp_path)
    assert summary["authorized_managers_count"] == 1

    claude_refs = repo / ".claude" / "agents" / "references"
    claude_refs.mkdir(parents=True)
    (claude_refs / "authorized-managers.txt").write_text("mgr-team\n", encoding="utf-8")

    # Monotonic union: surface 2 records uses=1 (exhausted for max_uses=1) while surface 1 has uses=0 -> refused!
    key = "k9x2m7p4q8r1s6t3u5v0w2y4z8a1b3c5d7e9f0g2"
    monkeypatch.setenv(md.MGMT_KEY_ENV, key)
    now_iso = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    expires = (_dt.datetime.now(_dt.timezone.utc) + _dt.timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    rec = md.issue_directive(
        root=repo, directive_id="dir-u-1", manager_team="mgr-team", managed_team="managed",
        task_scope="audit-status", expires_at=expires, max_uses=1, approver="op", timestamp=now_iso, key=key,
    )
    # Mirror into .agents/agents/references/ with signed uses=1
    row_exhausted = dict(rec, uses="1")
    row_exhausted["signature"] = md.sign_directive(row_exhausted, key=key)
    md.atomic_rewrite_csv_rows(agents_refs / "management-directives.log.csv", [row_exhausted], list(md.MGMT_DIRECTIVE_COLUMNS))
    auth = _coord_dispatch.verify_handoff_authority(
        {"directive_id": "dir-u-1", "from": "mgr-team"}, repo, key=key
    )
    assert auth["authorized"] is False
    assert "exhausted" in auth["reason"]


# ---------------------------------------------------------------------------
# G7: Portable hooks, --allow-peer-pointers default, wheel provenance, doctor, local-ci
# ---------------------------------------------------------------------------


def test_g7_portable_hooks_allow_pointers_default_and_doctor(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "home"
    (home / ".gemini" / "antigravity").mkdir(parents=True)
    repo = tmp_path / "proj"
    repo.mkdir()
    (repo / "brief.json").write_text(json.dumps({"team_id": "proj-team"}), encoding="utf-8")

    # CLI --enable-coord defaults allow_peer_pointers=True; --no-allow-peer-pointers opts out
    monkeypatch.setenv("HOME", str(home))
    assert cli_app.main(["--enable-coord", "--project", str(repo), "--no-antigravity"]) == 0
    claude_cfg = json.loads((repo / ".claude" / "settings.json").read_text(encoding="utf-8"))
    copilot_cfg = json.loads((repo / ".github" / "hooks" / "agentteams-coord.json").read_text(encoding="utf-8"))
    assert "agentteams coord hook-check" in claude_cfg["hooks"]["SessionStart"][0]["hooks"][0]["command"]
    assert "/Users/" not in json.dumps(claude_cfg) and sys.executable not in json.dumps(claude_cfg)
    assert "agentteams coord hook-check" in copilot_cfg["hooks"]["sessionStart"][0]["bash"]
    assert "/Users/" not in json.dumps(copilot_cfg) and sys.executable not in json.dumps(copilot_cfg)
    assert not any(r.startswith("Write(") for r in claude_cfg["permissions"]["deny"])
    assert json.loads((repo / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]["agentteams-coord"]["env"]["AGENTTEAMS_COORD_ALLOW_POINTERS"] == "1"

    assert cli_app.main(["--enable-coord", "--project", str(repo), "--no-antigravity", "--no-allow-peer-pointers"]) == 0
    assert "AGENTTEAMS_COORD_ALLOW_POINTERS" not in json.loads((repo / ".mcp.json").read_text(encoding="utf-8"))["mcpServers"]["agentteams-coord"]["env"]

    # Doctor warns on expanded user-home hook paths, missing MCP env vars, and toolchain.lock drift
    (repo / "toolchain.lock").write_text("agentteams==9.9.9\n", encoding="utf-8")
    (repo / ".claude" / "agents" / "references").mkdir(parents=True)
    (repo / ".claude" / "agents" / "references" / "build-log.json").write_text(
        json.dumps({"agentteams_version": "1.0.0"}), encoding="utf-8"
    )
    (repo / ".github" / "hooks" / "agentteams-coord.json").write_text(
        json.dumps({"hooks": {"sessionStart": [{"bash": '"/Users/bob/venv/bin/python" -m agentteams.coord hook-check'}]}}),
        encoding="utf-8",
    )
    lines, fails = _doctor_coord.coord_and_toolchain_lines(repo)
    assert fails == 0
    joined = "\n".join(lines)
    assert "toolchain.lock" in joined
    assert "AGENTTEAMS_COORD_ALLOW_POINTERS" in joined
    assert "expanded user-home executable path" in joined


def test_g7_wheel_bundles_build_provenance_and_source_provenance_describe(tmp_path: Path) -> None:
    pytest.importorskip("build.__main__", reason="`build` backend not installed")
    repo_root = Path(__file__).resolve().parents[1]
    out = tmp_path / "dist"
    proc = subprocess.run(
        [sys.executable, "-m", "build", "--wheel", "--no-isolation", "--outdir", str(out), str(repo_root)],
        capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 0, proc.stderr
    whl = next(out.glob("agentteams-*.whl"))
    with zipfile.ZipFile(whl) as zf:
        prov = json.loads(zf.read("agentteams/data/_build_provenance.json").decode("utf-8"))
        rec = [ln for ln in zf.read(next(n for n in zf.namelist() if n.endswith(".dist-info/RECORD"))).decode().splitlines()
               if ln.startswith("agentteams/data/_build_provenance.json,")]
    assert prov["kind"] == "release-wheel" and len(prov["commit"]) >= 7
    assert len(rec) == 1
    assert source_provenance.describe({"kind": "release-wheel", "tag": "v1.7.14", "commit": "d529e60296d8abcd", "dirty": False}) == "(release-wheel v1.7.14 d529e60296d8)"


def test_g7_local_ci_runs_explorer_sync_when_manifest_present(tmp_path: Path) -> None:
    origin = tmp_path / "origin.git"
    origin.mkdir()
    _git(origin, "init", "--bare", "-b", "main")
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-b", "main")
    _git(repo, "remote", "add", "origin", str(origin))
    (repo / "pkg").mkdir()
    (repo / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    (repo / "pkg" / "mod.py").write_text("x = 1\n", encoding="utf-8")
    (repo / "docs_src" / "landing").mkdir(parents=True)
    (repo / "docs_src" / "landing" / "index.html").write_text('<button data-view="start"></button><section id="view-start"></section>', encoding="utf-8")
    (repo / "docs_src" / "explorer-features.json").write_text(
        json.dumps({"schema_version": 1, "explorer_entry": "docs_src/landing/index.html", "tabs": [{"id": "start", "label": "Start", "modules": ["pkg.mod"]}], "integrated_features": []}),
        encoding="utf-8",
    )
    cfg = {"schema_version": 1, "checks": [{"name": "smoke", "argv": ["{python}", "-c", "pass"], "required": True, "timeout_seconds": 30}]}
    (repo / ".agentteams").mkdir()
    (repo / ".agentteams" / "local-ci.json").write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "init")
    _git(repo, "push", "-u", "origin", "main")
    _git(repo, "remote", "set-head", "origin", "main")

    receipt, _ = local_ci.run_local_ci(
        repo, explicit_python=sys.executable, receipt_dir=tmp_path / "receipts", real_home=tmp_path / "home"
    )
    names = {c["name"]: c for c in receipt["checks"]}
    assert "explorer-feature-sync" in names
    assert names["explorer-feature-sync"]["status"] == "pass"
