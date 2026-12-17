"""Tests for ``agentteams/mcp_servers/hub.py``: the optional read-only ``hub`` MCP server.

Every call runs against a world under ``tmp_path`` (home folder, bus folder and project), and the parity tests
compare it with the same call on the recall and coord-read servers.
"""

from __future__ import annotations

import contextlib
import json
import os
import stat
import subprocess
import sys
from pathlib import Path
from typing import Any, NamedTuple

import pytest

from agentteams import _coord_bus, analyze, mcp_catalog
from agentteams.cli import management_directives as md
from agentteams.mcp_servers import SERVERS, _coord_tools, coord, hub, recall, run_server
from agentteams.mcp_servers._stdio import ToolError

REPO = Path(__file__).resolve().parent.parent
HUB_TOOLS = ["query_index", "query_code", "coord_inbox", "coord_verify_authority"]
ALL_COORD_TOOLS = sorted(_coord_tools._TOOL_ALLOWED_KEYS)
#: The label each owner puts on inert content: recall words it differently from coord.
TIER_6 = {"query_index": recall.CONTENT_AUTHORITY, "query_code": recall.CONTENT_AUTHORITY,
          "coord_inbox": "tier-6-inert", "coord_verify_authority": "tier-6-inert"}
REFUSED = [t for t in ALL_COORD_TOOLS if t not in HUB_TOOLS] + [
    "git_log", "knowledge_report", "handoff_card_get", "handoff_card_put", "", "query_index ", "COORD_INBOX"]


class World(NamedTuple):
    base: Path
    home: Path
    bus: Path
    project: Path
    ids: dict[str, str]


def _snapshot(base: Path) -> dict[str, tuple[int, int, int]]:
    """Every path under *base* -> (mode, size, mtime): folders too, so a file made and removed still shows."""
    out = {}
    for path in [base, *base.rglob("*")]:
        st = path.lstat()
        out[str(path.relative_to(base))] = (st.st_mode, 0 if stat.S_ISDIR(st.st_mode) else st.st_size, st.st_mtime_ns)
    return out


def _index(project: Path) -> None:
    from agentteams.cli.artifacts import _write_memory_index
    from agentteams.cli.code_index_artifacts import _run_refresh_code_index

    (project / "pkg").mkdir()
    (project / "pkg" / "__init__.py").write_text('"""Widget tools."""\n\ndef frobnicate(x):\n    """Frobnicate x."""\n')
    (project / "README.md").write_text("# Widgets\n\nThe frobnicate pipeline handles widgets.\n")
    manifest = analyze.build_manifest(
        {"project_goal": "g", "project_name": "p", "existing_project_path": str(project)}, framework="claude")
    _write_memory_index(manifest, project)
    _run_refresh_code_index(manifest, project)


@pytest.fixture
def world(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> World:
    pytest.importorskip("jsonschema")
    for key in [k for k in os.environ if k.startswith("AGENTTEAMS_")]:
        monkeypatch.delenv(key)
    base = tmp_path.resolve() / "world"
    home, project = base / "home", base / "project"
    bus = home / ".agentteams" / "bus"
    project.mkdir(parents=True)
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("AGENTTEAMS_INSTANCE_ID", "test-instance")  # otherwise each config mints its own
    monkeypatch.setenv("AGENTTEAMS_MANAGEMENT_SIGNING_KEY", "test-management-key-0123456789ab")
    (project / "brief.json").write_text(json.dumps({"team_id": "team-a"}))
    _index(project)
    (project / "references" / "authorized-managers.txt").write_text("team-b\n")
    md.issue_directive(project, manager_team="team-b", managed_team="team-a", task_scope="draft-weekly-report",
                       expires_at="2099-01-01T00:00:00Z", max_uses=5, approver="alice", directive_id="d-1",
                       timestamp="2026-09-01T00:00:00Z")
    coord_dir = project / "references" / "cross-orchestrator-requests"
    coord_dir.mkdir()
    ids = {}
    for label, recipient, directive in (("plain", "team-a", ""), ("signed", "team-a", "d-1"),
                                        ("forged", "team-a", "d-unknown"), ("other", "team-b", "")):
        ids[label] = _coord_bus.enqueue_message(
            bus, recipient=recipient, sender="team-b" if recipient == "team-a" else "team-a",
            subject=f"{label} subject", body="data", directive_id=directive).stem
    return World(base, home, bus, project, ids)


def _outcome(fn: Any, *args: Any) -> tuple[str, Any]:
    try:
        return "ok", fn(*args)
    except ToolError as exc:
        return "refused", str(exc)


# --- the allowlist ---------------------------------------------------------------------------------


def test_serves_exactly_the_four_tools_with_their_owners_definitions() -> None:
    assert [t["name"] for t in hub.TOOLS] == HUB_TOOLS == list(hub.ALLOWED_TOOLS)
    owners = {t["name"]: t for t in [*recall.TOOLS, *coord.READ_ONLY_TOOLS_DEF]}
    assert hub.TOOLS == [owners[n] for n in HUB_TOOLS]
    assert SERVERS["hub"] == "agentteams.mcp_servers.hub"


def test_a_tool_added_to_either_server_does_not_appear(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    for name, module, attr in (("query_new", recall, "TOOLS"), ("coord_new", coord, "READ_ONLY_TOOLS_DEF")):
        monkeypatch.setattr(module, attr, [*getattr(module, attr), {
            "name": name, "description": "Read-only.", "annotations": {"readOnlyHint": True}, "inputSchema": {}}])
    monkeypatch.setattr(recall, "call", lambda *a: pytest.fail("reached recall"))
    monkeypatch.setattr(coord, "dispatch_tool", lambda *a: pytest.fail("reached coord"))
    assert [t["name"] for t in hub._tool_defs()] == HUB_TOOLS
    for name in ("query_new", "coord_new"):
        with pytest.raises(ToolError, match="unknown tool"):
            hub.call(name, {}, world.project)


@pytest.mark.parametrize("name", REFUSED)
def test_refuses_every_other_tool_whatever_the_environment(
        world: World, monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    before = _snapshot(world.base)
    for env in ({}, {"AGENTTEAMS_COORD_READ_ONLY": "0", "AGENTTEAMS_COORD_ALLOW_POINTERS": "1"},
                {"AGENTTEAMS_COORD_MULTI_TEAM": "1", "AGENTTEAMS_COORD_BACKEND": "dual"}):
        for key, value in env.items():
            monkeypatch.setenv(key, value)
        with pytest.raises(ToolError, match="unknown tool"):
            hub.call(name, {}, world.project)
    assert _snapshot(world.base) == before


# --- same results and refusals; no writes ------------------------------------------------------------


def _calls(ids: dict[str, str]) -> list[tuple[str, dict[str, Any]]]:
    verify = "coord_verify_authority"
    return [
        ("query_index", {"query": "widgets"}), ("query_code", {"query": "frobnicate", "kind": "local"}),
        ("query_index", {"query": ""}), ("query_index", {"query": "x", "k": 99}),
        ("query_code", {"query": "x", "kind": "nope"}),
        ("coord_inbox", {}), ("coord_inbox", {"verify_authority": True, "include_local": True}),
        ("coord_inbox", {"team": "team-a", "agent": "navigator"}), ("coord_inbox", {"team": "team-b"}),
        ("coord_inbox", {"team": "../team-b"}), ("coord_inbox", {"bus_dir": "/"}),
        ("coord_inbox", {"include_local": "yes"}),
        *[(verify, {"msg_id": ids[k], "bucket": "new"}) for k in ids],
        (verify, {"msg_id": ids["plain"]}), (verify, {"msg_id": ids["other"], "team": "team-b", "bucket": "new"}),
        (verify, {"msg_id": "../x"}), (verify, {"msg_id": "x", "bucket": "dlq"}), (verify, {}),
    ]


ENVS: dict[str, dict[str, str]] = {
    "inferred": {},
    "pinned": {"AGENTTEAMS_COORD_TEAM": "team-b"},
    "agent": {"AGENTTEAMS_AGENT_ID": "orchestrator"},
    "dual": {"AGENTTEAMS_COORD_BACKEND": "dual"},
    "bad-backend": {"AGENTTEAMS_COORD_BACKEND": "bus-db"},
    "multi-allowed": {"AGENTTEAMS_COORD_MULTI_TEAM": "1", "AGENTTEAMS_COORD_ALLOWED_TEAMS": "team-a"},
    "multi-both": {"AGENTTEAMS_COORD_MULTI_TEAM": "1", "AGENTTEAMS_COORD_ALLOWED_TEAMS": "team-a,team-b"},
}


@pytest.mark.parametrize("bus_exists", [True, False])
@pytest.mark.parametrize("env", ENVS)
def test_same_outcome_as_the_single_servers_and_no_write(
        world: World, monkeypatch: pytest.MonkeyPatch, env: str, bus_exists: bool) -> None:
    for key, value in ENVS[env].items():
        monkeypatch.setenv(key, value)
    if not bus_exists:
        (world.home / ".agentteams").rename(world.base.parent / "moved-away")
    cfg = coord._config_from_env(force_read_only=True)
    coord_root = None if cfg.multi_team else world.project  # as coord.run_mcp_server launches it
    kinds = set()
    for name, args in _calls(world.ids):
        if name.startswith("query_"):
            expected = _outcome(recall.call, name, args, world.project)
        else:
            expected = _outcome(coord.dispatch_tool, name, args, coord_root, cfg)
        before = _snapshot(world.base)
        actual = _outcome(hub.call, name, args, world.project)
        assert _snapshot(world.base) == before, (name, args)
        assert actual == expected, (name, args)
        kinds.add((name, actual[0]))
        if actual[0] == "ok" and not actual[1].get("authorized"):
            assert TIER_6[name] in (actual[1].get("content_authority"), actual[1].get("authority_tier"))
    assert {("query_index", "ok"), ("query_code", "ok"), ("coord_inbox", "refused")} <= kinds
    assert world.bus.exists() is bus_exists
    if env == "inferred" and bus_exists:
        assert ("coord_inbox", "ok") in kinds and ("coord_verify_authority", "ok") in kinds


def test_only_a_directive_that_verifies_is_raised_above_tier_6(world: World) -> None:
    def tier(label: str) -> str:
        args = {"msg_id": world.ids[label], "bucket": "new"}
        return hub.call("coord_verify_authority", args, world.project)["authority_tier"]

    assert (tier("plain"), tier("forged"), tier("signed")) == (
        "tier-6-inert", "tier-6-inert", "management-directive")
    inbox = hub.call("coord_inbox", {}, world.project)
    assert {i["content_authority"] for i in inbox["items"]} == {inbox["content_authority"]} == {"tier-6-inert"}


def test_the_write_check_notices_a_write(world: World) -> None:
    """Negative control: the writable coord server's inbox call creates the bus folders the hub must not."""
    (world.home / ".agentteams").rename(world.base.parent / "moved-away")
    before = _snapshot(world.base)
    coord.call("coord_inbox", {}, world.project)
    assert _snapshot(world.base) != before


# --- team binding --------------------------------------------------------------------------------------


def test_another_teams_inbox_is_refused(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    for _ in range(2):  # team inferred from the brief, then pinned by the environment
        with pytest.raises(ToolError, match="pinned to 'team-a'"):
            hub.call("coord_inbox", {"team": "team-b"}, world.project)
        monkeypatch.setenv("AGENTTEAMS_COORD_TEAM", "team-a")


def test_multi_team_needs_an_explicit_allowlist(world: World, monkeypatch: pytest.MonkeyPatch,
                                                 capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setenv("AGENTTEAMS_COORD_MULTI_TEAM", "1")
    roots = world.base / "teams.json"
    roots.write_text(json.dumps({"team-a": str(world.project)}))
    roots.chmod(0o600)
    monkeypatch.setenv("AGENTTEAMS_COORD_TEAM_ROOTS_FILE", str(roots))  # coord-read takes its teams as the allowlist
    monkeypatch.setattr(hub, "serve", lambda *a, **k: pytest.fail("the hub started"))
    before = _snapshot(world.base)
    assert coord.call_read_only("coord_inbox", {"team": "team-a"}, None)["team"] == "team-a"  # coord-read serves
    assert run_server("hub", world.project) == 2 and "--allowed-teams" in capsys.readouterr().err
    for name in HUB_TOOLS:
        with pytest.raises(ToolError, match="needs --allowed-teams"):
            hub.call(name, {"query": "x"}, world.project)
    assert _snapshot(world.base) == before
    monkeypatch.delenv("AGENTTEAMS_COORD_TEAM_ROOTS_FILE")
    monkeypatch.setenv("AGENTTEAMS_COORD_ALLOWED_TEAMS", "team-a,team-b")
    assert hub.call("coord_inbox", {"team": "team-b"}, world.project)["count"] == 1
    monkeypatch.setenv("AGENTTEAMS_COORD_ALLOWED_TEAMS", "team-a")
    with pytest.raises(ToolError, match="outside --allowed-teams"):
        hub.call("coord_inbox", {"team": "team-b"}, world.project)


def test_the_team_stays_bound_when_the_brief_changes(world: World) -> None:
    binding = hub._bind(world.project)
    (world.project / "brief.json").write_text(json.dumps({"team_id": "team-b"}))
    assert hub._dispatch("coord_inbox", {}, world.project, binding)["team"] == "team-a"


def test_without_a_team_recall_works_and_coord_refuses_even_after_the_brief_gains_one(world: World) -> None:
    (world.project / "brief.json").write_text("{}")
    binding = hub._bind(world.project)
    (world.project / "brief.json").write_text(json.dumps({"team_id": "team-b"}))
    with pytest.raises(ToolError, match="no pinned team_id"):
        hub._dispatch("coord_inbox", {}, world.project, binding)
    assert hub._dispatch("query_index", {"query": "widgets"}, world.project, binding)["hits"]


# --- launch -------------------------------------------------------------------------------------------


def test_refuses_to_start_under_exclusive_and_on_bad_settings(
        world: World, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(hub, "serve", lambda *a, **k: pytest.fail("the hub started"))
    before = _snapshot(world.base)
    for key, value, text in (("AGENTTEAMS_AGENT_ID", "Not A Slug", "Invalid agent"),
                             ("AGENTTEAMS_COORD_TEAM", "../x", "invalid team"),
                             ("AGENTTEAMS_COORD_EXCLUSIVE", "1", "exclusive")):
        monkeypatch.setenv(key, value)
        assert run_server("hub", world.project) == 2
        out = capsys.readouterr()
        assert text in out.err and not out.out
        for name in HUB_TOOLS:
            with pytest.raises(ToolError, match=text):
                hub.call(name, {"query": "x"}, world.project)
        monkeypatch.delenv(key)
    assert _snapshot(world.base) == before


def test_exclusive_uses_the_shared_check(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("agentteams._coord_backend.is_exclusive_profile", lambda environ=None: True)
    assert hub.run_mcp_server(world.project) == 2


def _launch(world: World, requests: list[dict[str, Any]], *flags: str, **env: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-c", "import sys; from agentteams.cli.app import main; sys.exit(main(sys.argv[1:]))",
         "--serve-mcp", "hub", "--project", str(world.project), *flags],
        input="".join(json.dumps({"jsonrpc": "2.0", "id": i, **r}) + "\n" for i, r in enumerate(requests)),
        text=True, capture_output=True, timeout=120, cwd=REPO,
        env={**os.environ, "PYTHONPATH": str(REPO), **env})


def _tool(name: str, **arguments: Any) -> dict[str, Any]:
    return {"method": "tools/call", "params": {"name": name, "arguments": arguments}}


def test_stdio_session_through_the_cli_writes_nothing(world: World) -> None:
    requests = [{"method": "initialize"}, {"method": "tools/list"}, _tool("query_index", query="widgets"),
                _tool("query_code", query="frobnicate"), _tool("coord_inbox"),
                _tool("coord_verify_authority", msg_id=world.ids["signed"], bucket="new"),
                _tool("coord_inbox", team="team-b"), *[_tool(n) for n in REFUSED]]
    before = _snapshot(world.base)
    # ANTIGRAVITY_*: what makes the coord servers publish a runtime file at launch.
    proc = _launch(world, requests, "--allow-peer-pointers", ANTIGRAVITY_LS_ADDRESS="127.0.0.1:1",
                   ANTIGRAVITY_CSRF_TOKEN="t")
    assert _snapshot(world.base) == before
    assert proc.returncode == 0, proc.stderr
    replies = [json.loads(line)["result"] for line in proc.stdout.splitlines()]
    assert len(replies) == len(requests)
    assert replies[0]["serverInfo"]["name"] == "agentteams-hub"
    assert [t["name"] for t in replies[1]["tools"]] == HUB_TOOLS
    index, code, inbox, auth = (json.loads(r["content"][0]["text"]) for r in replies[2:6])
    assert index["hits"] and code["hits"] and inbox["count"] == 3 and auth["authorized"] is True
    assert index["content_authority"] == code["content_authority"] == TIER_6["query_index"]
    assert TIER_6["query_index"].startswith("Tier-6") and inbox["content_authority"] == "tier-6-inert"
    assert replies[6]["isError"] and "pinned to 'team-a'" in replies[6]["content"][0]["text"]
    for reply in replies[7:]:
        assert reply["isError"] and "unknown tool" in reply["content"][0]["text"]


def test_cli_refuses_to_start_under_exclusive_or_unbounded_multi_team(world: World) -> None:
    before = _snapshot(world.base)
    proc = _launch(world, [{"method": "initialize"}], AGENTTEAMS_COORD_EXCLUSIVE="1")
    assert (proc.returncode, proc.stdout) == (2, "") and "exclusive" in proc.stderr
    proc = _launch(world, [{"method": "initialize"}], "--multi-team")
    assert (proc.returncode, proc.stdout) == (2, "") and "--allowed-teams" in proc.stderr
    proc = _launch(world, [{"method": "initialize"}], "--multi-team", "--allowed-teams", "team-a")
    assert proc.returncode == 0 and json.loads(proc.stdout)["result"]["serverInfo"]["name"] == "agentteams-hub"
    assert _snapshot(world.base) == before


# --- opt-in only ----------------------------------------------------------------------------------------


def test_no_catalogue_entry_or_template_names_the_hub() -> None:
    assert not [sid for sid, e in mcp_catalog.load_catalog().items() if "hub" in (e.get("args") or [])]
    assert "agentteams-hub" not in mcp_catalog.load_catalog()
    for folder in ("templates", "frameworks"):
        for path in (REPO / "agentteams" / folder).rglob("*"):
            if path.is_file() and path.suffix in (".md", ".json", ".py", ".yaml", ".toml"):
                text = path.read_text(encoding="utf-8")
                assert "agentteams-hub" not in text and "mcp_servers.hub" not in text, path


# --- query_index through .agentteams/local.db (Phase 2 PR-6) ------------------------------------------


def _run(root: Path, code: str) -> None:
    subprocess.run([sys.executable, "-c", code], check=True, cwd=REPO, env={**os.environ, "PYTHONPATH": str(REPO)})


def _local_db_state(world: World, state: str) -> None:
    """Put ``.agentteams/local.db`` in *state*; any process that set it up has exited (or holds it, ``wal-held``)."""
    from agentteams import _local_db
    from agentteams import _local_db_index as ldi

    git = ["git", "-C", str(world.project), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    (world.project / ".gitignore").write_text(f"{ldi.GITIGNORE_PATTERN}\n")
    for args in (["init", "-q"], ["add", "."], ["commit", "-q", "-m", "seed"]):
        subprocess.run(git + args, check=True, capture_output=True)
    if state == "absent":
        return
    ldi.hydrate(world.project, ldi.project_sources(world.project))
    db = ldi.local_db_path(world.project)
    if state.startswith("wal"):
        _local_db.put_handoff_card(db, card_id="c", from_agent="a", to_agent="b", summary="s")  # leaves WAL mode
        assert _local_db.is_wal_mode(db)
    if state == "wal-crash-left":  # a writer committed in WAL mode and died: -wal and -shm stay, nobody holds them
        _run(world.project, f"import sqlite3, os; c = sqlite3.connect({str(db)!r}); c.execute('PRAGMA wal_autocheckpoint=0'); "
             "c.execute(\"INSERT INTO handoff_cards VALUES ('x','a','b','open','s','[]','',1,1)\"); c.commit(); os._exit(0)")
    if state == "hot-journal":  # a rollback-journal writer died mid-transaction, after spilling to the file
        _run(world.project, f"import sqlite3, os; c = sqlite3.connect({str(db)!r}, isolation_level=None); "
             "c.execute('PRAGMA cache_size=1'); c.execute('BEGIN'); c.execute('CREATE TABLE junk(x)'); "
             "[c.execute('INSERT INTO junk VALUES (?)', ('x' * 500,)) for _ in range(3000)]; os._exit(0)")
        assert (db.parent / "local.db-journal").exists()
    if state == "corrupt":
        raw = bytearray(db.read_bytes())
        raw[100:4096] = b"\xff" * (4096 - 100)
        db.write_bytes(bytes(raw))
    if state == "stale":
        (world.project / "README.md").write_text("# Widgets\n\nChanged after hydration.\n")


LOCAL_DB_STATES = ["absent", "hydrated", "stale", "corrupt", "hot-journal", "wal", "wal-held", "wal-crash-left"]


@pytest.mark.skipif(os.name != "posix", reason="local.db is POSIX only")
@pytest.mark.parametrize("state", LOCAL_DB_STATES)
def test_query_index_through_local_db_creates_nothing(world: World, state: str) -> None:
    from agentteams import _local_db
    from agentteams import _local_db_index as ldi

    _local_db_state(world, state)
    db = ldi.local_db_path(world.project)
    held = _local_db.open_local_db(db) if state == "wal-held" else contextlib.nullcontext()
    with held as conn:
        if conn is not None:
            conn.execute("SELECT count(*) FROM handoff_cards").fetchone()  # the holder creates -wal and -shm
        results = []
        for fn in (recall.call, hub.call):
            before = _snapshot(world.base)
            results.append(_outcome(fn, "query_index", {"query": "widgets"}, world.project))
            after = _snapshot(world.base)
            assert set(after) == set(before), (fn.__module__, set(after) ^ set(before))  # no file or folder made
            changed = {p for p in after if after[p] != before[p]}
            # The one exception, through recall alone too: SQLite rebuilds the shared-memory index of a WAL left
            # behind by a crashed writer, rewriting -shm in place (same size, new mtime).
            assert changed == ({"project/.agentteams/local.db-shm"} if state == "wal-crash-left" else set()), changed
    assert results[0] == results[1]
    kind, answer = results[1]
    assert kind == "ok" and answer["hits"]
    from_db = state in ("hydrated", "wal-held", "wal-crash-left")
    assert answer["may_be_stale"] is not from_db  # False only for an answer from local.db
