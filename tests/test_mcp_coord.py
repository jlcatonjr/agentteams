"""Tests for ``agentteams/mcp_servers/coord.py`` (``agentteams-coord`` / ``agentteams-coord-read``)
and ``agentteams/mcp_servers/recall.py`` Antigravity + in-process cache fixes.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from agentteams.mcp_servers import SERVERS
from agentteams.mcp_servers import coord as coord_mcp
from agentteams.mcp_servers import recall as recall_mcp
from agentteams.mcp_servers._stdio import ToolError

REPO_ROOT = Path(__file__).resolve().parent.parent


def _rpc_call(proc: subprocess.Popen[str], req_id: int, method: str, params: dict | None = None) -> dict:
    assert proc.stdin is not None and proc.stdout is not None
    payload = {"jsonrpc": "2.0", "id": req_id, "method": method, "params": params or {}}
    proc.stdin.write(json.dumps(payload) + "\n")
    proc.stdin.flush()
    line = proc.stdout.readline()
    assert line, "EOF from MCP server"
    return json.loads(line)


def _tool_result(resp: dict) -> tuple[bool, object]:
    res = resp["result"]
    is_err = bool(res.get("isError"))
    text = res["content"][0]["text"]
    if is_err:
        return True, text
    return False, json.loads(text)


def test_servers_registry_includes_coord_and_coord_read() -> None:
    assert "coord" in SERVERS
    assert "coord-read" in SERVERS


def test_live_two_process_stdio_roundtrip_with_pointer_and_zero_peer_writes(tmp_path: Path) -> None:
    home = tmp_path / "home"
    repos = home / "githubrepositories"
    repo_a = repos / "team-a-repo"
    repo_b = repos / "team-b-repo"
    bus_dir = home / ".agentteams" / "bus"

    handoff_dir_a = repo_a / "references" / "cross-orchestrator-requests"
    handoff_dir_a.mkdir(parents=True)
    (repo_b / "references" / "cross-orchestrator-requests").mkdir(parents=True)
    (repo_a / "brief.json").write_text(json.dumps({"team_id": "team-a"}), encoding="utf-8")
    (repo_b / "brief.json").write_text(json.dumps({"team_id": "team-b"}), encoding="utf-8")

    artifact = handoff_dir_a / "2026-W50-test-handoff.md"
    artifact_body = "# Test Handoff\nPointer-only cross-repo delivery.\n"
    artifact.write_text(artifact_body, encoding="utf-8")
    artifact_sha = hashlib.sha256(artifact_body.encode("utf-8")).hexdigest()
    artifact_tilde = "~/githubrepositories/team-a-repo/references/cross-orchestrator-requests/2026-W50-test-handoff.md"

    env = dict(os.environ)
    env["PYTHONPATH"] = str(REPO_ROOT)

    def _spawn(root: Path, team: str) -> subprocess.Popen[str]:
        return subprocess.Popen(
            [
                sys.executable,
                "-m",
                "agentteams.mcp_servers.coord",
                "--bus-dir",
                str(bus_dir),
                "--root",
                str(root),
                "--team",
                team,
                "--allow-peer-pointers",
                "--peer-base-dir",
                str(repos),
                "--home-dir",
                str(home),
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=env,
        )

    proc_a = _spawn(repo_a, "team-a")
    proc_b = _spawn(repo_b, "team-b")
    try:
        # 1. Initialize both servers
        assert _rpc_call(proc_a, 1, "initialize")["result"]["serverInfo"]["name"] == "agentteams-coord"
        assert _rpc_call(proc_b, 1, "initialize")["result"]["serverInfo"]["name"] == "agentteams-coord"

        # 2. team-a enqueues a pointer-only message to team-b
        is_err, enq = _tool_result(
            _rpc_call(
                proc_a,
                2,
                "tools/call",
                {
                    "name": "coord_enqueue",
                    "arguments": {
                        "recipient": "team-b",
                        "subject": "W50 test handoff",
                        "body": "Please review pointer artifact.",
                        "handoff_id": "2026-W50-test-handoff",
                        "idempotency_key": "w50-test-001",
                        "artifact_path": artifact_tilde,
                        "artifact_sha256": artifact_sha,
                    },
                },
            )
        )
        assert not is_err
        assert isinstance(enq, dict)
        assert enq["enqueued"] is True
        assert enq["artifacts"] == [{"path": artifact_tilde, "sha256": artifact_sha}]
        msg_id = enq["id"]

        # 3. team-b sees it in inbox with tier-6-inert authority
        is_err, inbox = _tool_result(
            _rpc_call(proc_b, 2, "tools/call", {"name": "coord_inbox", "arguments": {}})
        )
        assert not is_err
        assert isinstance(inbox, dict)
        assert inbox["count"] == 1
        assert inbox["items"][0]["id"] == msg_id
        assert inbox["items"][0]["content_authority"] == "tier-6-inert"

        # 4. team-b claims it; claimed_path is stripped
        is_err, claimed = _tool_result(
            _rpc_call(proc_b, 3, "tools/call", {"name": "coord_claim", "arguments": {"lease_seconds": 120}})
        )
        assert not is_err
        assert isinstance(claimed, dict)
        assert claimed["claimed"] is True
        assert "claimed_path" not in claimed["message"]
        assert claimed["message"]["content_authority"] == "tier-6-inert"
        assert claimed["message"]["artifacts"] == [{"path": artifact_tilde, "sha256": artifact_sha}]

        # 5. team-b reads the SHA-256-pinned peer pointer artifact
        is_err, ptr = _tool_result(
            _rpc_call(
                proc_b,
                4,
                "tools/call",
                {
                    "name": "coord_read_pointer",
                    "arguments": {"artifact_path": artifact_tilde, "expected_sha256": artifact_sha},
                },
            )
        )
        assert not is_err
        assert isinstance(ptr, dict)
        assert ptr["content"] == artifact_body
        assert ptr["content_authority"] == "tier-6-inert"

        # 6. team-b acks with write_receipt=True (writes ONLY inside repo_b's archive)
        is_err, acked = _tool_result(
            _rpc_call(
                proc_b,
                5,
                "tools/call",
                {"name": "coord_ack", "arguments": {"msg_id": msg_id, "outcome": "closed", "write_receipt": True}},
            )
        )
        assert not is_err
        assert isinstance(acked, dict)
        assert acked["receipt_written"] is True

        # Verify repo_a was never modified and repo_b received a receipt
        assert list(handoff_dir_a.glob("*")) == [artifact]
        receipts = list((repo_b / "references" / "cross-orchestrator-requests" / "archive").rglob(f"{msg_id}-receipt.md"))
        assert len(receipts) == 1
    finally:
        for p in (proc_a, proc_b):
            if p.stdin:
                p.stdin.close()
            p.wait(timeout=5)


def test_pinned_anti_spoofing_and_read_only_mode(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    cfg_pinned = coord_mcp.CoordServerConfig(bus_dir=bus_dir, pinned_team="team-a")

    with pytest.raises(ToolError, match="pinned to 'team-a'"):
        coord_mcp.dispatch_tool(
            "coord_enqueue",
            {"sender": "team-b", "recipient": "team-c", "subject": "spoof", "body": "attempt"},
            tmp_path,
            cfg_pinned,
        )

    # Read-only mode omits all write tools and refuses write calls
    ro_tools = {t["name"] for t in coord_mcp._tool_defs(read_only=True, allow_peer_pointers=True)}
    assert ro_tools == {
        "coord_inbox",
        "coord_wait",
        "coord_verify_authority",
        "coord_read_pointer",
        "coord_thread_status",
        "coord_list_sessions",
    }

    cfg_ro = coord_mcp.CoordServerConfig(bus_dir=bus_dir, pinned_team="team-a", read_only=True)
    with pytest.raises(ToolError, match="--read-only"):
        coord_mcp.dispatch_tool(
            "coord_enqueue",
            {"recipient": "team-b", "subject": "nope", "body": "blocked"},
            tmp_path,
            cfg_ro,
        )


def test_pointer_confinement_opsec_and_sha_mismatch(tmp_path: Path) -> None:
    home = tmp_path / "home"
    repos = home / "githubrepositories"
    handoff_dir = repos / "peer-repo" / "references" / "handoffs"
    handoff_dir.mkdir(parents=True)
    doc = handoff_dir / "note.md"
    doc.write_text("hello pointer", encoding="utf-8")
    good_sha = hashlib.sha256(b"hello pointer").hexdigest()
    bad_sha = "0" * 64

    cfg = coord_mcp.CoordServerConfig(
        bus_dir=home / ".agentteams" / "bus",
        pinned_team="team-b",
        allow_peer_pointers=True,
        peer_base_dir=repos,
        home_dir=home,
    )

    # SHA-256 mismatch fails closed without leaking content
    with pytest.raises(ToolError, match="SHA-256 mismatch"):
        coord_mcp.dispatch_tool(
            "coord_read_pointer",
            {"artifact_path": "~/githubrepositories/peer-repo/references/handoffs/note.md", "expected_sha256": bad_sha},
            tmp_path,
            cfg,
        )

    # Non-allowlisted subdir fails lexically
    with pytest.raises(ToolError, match="allowlisted"):
        coord_mcp.dispatch_tool(
            "coord_read_pointer",
            {"artifact_path": "~/githubrepositories/peer-repo/secrets/sub/key.txt", "expected_sha256": good_sha},
            tmp_path,
            cfg,
        )

    # OPSEC absolute home path rejected on enqueue
    with pytest.raises(ToolError, match="OPSEC"):
        coord_mcp.dispatch_tool(
            "coord_enqueue",
            {"recipient": "team-a", "subject": "leak", "body": "see /Users/alice/secret.txt"},
            tmp_path,
            cfg,
        )


def test_recall_resolves_antigravity_team_dir_and_caches_memory_index(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert ".agents/agents" in recall_mcp.TEAM_DIRS

    refs_dir = tmp_path / ".agents" / "agents" / "references"
    refs_dir.mkdir(parents=True)
    idx_path = refs_dir / "memory-index.json"
    idx_path.write_text(
        json.dumps({"artifact_type": "memory-index", "built_at": "2026-12-07T00:00:00Z", "documents": [], "postings": {}}),
        encoding="utf-8",
    )

    # Verify _team_dir discovers .agents/agents
    assert recall_mcp._team_dir(tmp_path, recall_mcp.MEMORY_INDEX) == (tmp_path / ".agents" / "agents").resolve()

    # Verify in-process cache hits when mtime_ns/size are unchanged
    recall_mcp._MEMORY_INDEX_CACHE.clear()
    load_calls = 0

    import agentteams.cli.schema_cache as sc
    import agentteams.memory_index_store as mis

    real_read = mis.read_memory_index_payload

    def _counting_read(path: Path, **kw):
        nonlocal load_calls
        load_calls += 1
        return real_read(path, **kw)

    monkeypatch.setattr(mis, "read_memory_index_payload", _counting_read)
    monkeypatch.setattr(sc, "_validate_against_schema", lambda *a, **kw: None)

    first = recall_mcp._load_memory_index(tmp_path, idx_path)
    second = recall_mcp._load_memory_index(tmp_path, idx_path)
    assert first is second
    assert load_calls == 1

    # Mutating the file invalidates the cache
    idx_path.write_text(
        json.dumps({"artifact_type": "memory-index", "built_at": "2026-12-07T01:00:00Z", "documents": [{"id": "d1"}], "postings": {}}),
        encoding="utf-8",
    )
    third = recall_mcp._load_memory_index(tmp_path, idx_path)
    assert third["built_at"] == "2026-12-07T01:00:00Z"
    assert load_calls == 2
