"""``agentteams --serve-mcp knowledge``: the knowledge-refresh report as one read-only MCP tool (F3 v2, item 1).

The tool returns exactly what ``render_text`` prints, capped at the hooks' line limit, and never calls the refresh
with ``apply``: the topology graph and every other file stay as they were.
"""

from __future__ import annotations

import io
import json
import subprocess
from pathlib import Path

import pytest

from agentteams import knowledge_refresh as kn
from agentteams import knowledge_report, mcp_catalog
from agentteams.mcp_servers import SERVERS, _stdio, knowledge
from agentteams.mcp_servers._stdio import ToolError

AGENT = """---
name: Navigator
tools: ['search']
---
<!-- AGENTTEAMS:BEGIN content v=1 -->
# Navigator
<!-- AGENTTEAMS:END content -->

## Project-Specific Notes
- The deploy script is `scripts/gone.sh`.
"""


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True)


@pytest.fixture()
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "proj"
    (root / ".github" / "agents").mkdir(parents=True)
    (root / ".github" / "agents" / "navigator.agent.md").write_text(AGENT, encoding="utf-8")
    (root / "scripts").mkdir()
    for name in ("gone.sh", "keep.sh"):  # the directory stays: only the cited file goes
        (root / "scripts" / name).write_text("x\n", encoding="utf-8")
    _git(tmp_path, "init", "-q", str(root))
    for k, v in (("user.email", "t@example.invalid"), ("user.name", "t"), ("commit.gpgsign", "false")):
        _git(root, "config", k, v)
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "init")
    _git(root, "rm", "-q", "scripts/gone.sh")  # committed, so the citation is broken rather than "changed"
    _git(root, "commit", "-q", "-m", "drop")
    monkeypatch.setenv("AGENTTEAMS_KNOWLEDGE_STATE_DIR", str(tmp_path / "state"))
    return root


def _tree(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*"))
            if p.is_file() and ".git" not in p.relative_to(root).parts}


def test_registered_and_catalogued() -> None:
    assert SERVERS["knowledge"] == "agentteams.mcp_servers.knowledge"
    entry = mcp_catalog.load_catalog()["agentteams-knowledge"]
    assert entry["args"] == ["--serve-mcp", "knowledge"]
    assert [t["name"] for t in entry["tools"]] == [t["name"] for t in knowledge.TOOLS] == ["knowledge_report"]
    assert all(t["side_effects"] == "read" for t in entry["tools"])
    assert entry["catalog_default"] is True and entry["security_review"]["required"] is False


def test_report_is_render_text_and_writes_nothing(repo: Path) -> None:
    before = _tree(repo)
    text = knowledge.call("knowledge_report", {}, repo)
    expected = knowledge_report.render_text(kn.refresh(repo, "session-end"), max_lines=knowledge_report.MAX_HOOK_LINES)
    assert text == expected and "BROKEN_REF" in text and ".github/agents/navigator.agent.md" in text
    assert _tree(repo) == before


def test_refresh_is_never_applied(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[tuple[str, bool]] = []

    def fake(root: Path, event: str = "manual", *, apply: bool = False) -> kn.KnowledgeReport:
        seen.append((event, apply))
        return kn.KnowledgeReport(event=event)

    monkeypatch.setattr(kn, "refresh", fake)
    assert knowledge.call("knowledge_report", {}, repo) == knowledge.NOTHING
    assert knowledge.call("knowledge_report", {"event": "manual"}, repo) == knowledge.NOTHING
    assert seen == [("session-end", False), ("manual", False)]


def test_report_is_capped(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    many = kn.KnowledgeReport(event="session-end")
    for i in range(knowledge_report.MAX_HOOK_LINES + 20):
        many.findings.append(kn.Finding("BROKEN_REF", ".github/agents/navigator.agent.md", i + 1, "project",
                                        "", True, f"k{i}"))
    monkeypatch.setattr(kn, "refresh", lambda root, event="manual", *, apply=False: many)
    lines = knowledge.call("knowledge_report", {}, repo).splitlines()
    assert sum(1 for line in lines if "BROKEN_REF" in line) == knowledge_report.MAX_HOOK_LINES
    assert "… 20 more" in lines[-1]


@pytest.mark.parametrize("bad", [{"event": "commit"}, {"event": "push"}, {"event": 1}, {"event": ""}])
def test_bad_event_refused(repo: Path, bad: dict) -> None:
    with pytest.raises(ToolError, match="event must be"):
        knowledge.call("knowledge_report", bad, repo)


def test_unknown_tool_and_missing_root(tmp_path: Path) -> None:
    with pytest.raises(ToolError, match="unknown tool"):
        knowledge.call("other", {}, tmp_path)
    with pytest.raises(ToolError, match="not a directory"):
        knowledge.call("knowledge_report", {}, tmp_path / "missing")


def test_refresh_failure_is_a_tool_error(repo: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(root: Path, event: str = "manual", *, apply: bool = False) -> kn.KnowledgeReport:
        raise OSError("disk")

    monkeypatch.setattr(kn, "refresh", boom)
    with pytest.raises(ToolError, match=r"failed \(OSError\)"):
        knowledge.call("knowledge_report", {}, repo)


def test_served_over_stdio(repo: Path) -> None:
    lines = [{"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
             {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
              "params": {"name": "knowledge_report", "arguments": {"event": "manual"}}}]
    out = io.StringIO()
    _stdio.serve(knowledge.SERVER_NAME, knowledge.TOOLS, knowledge.call, repo,
                 stdin=io.StringIO("".join(json.dumps(line) + "\n" for line in lines)), stdout=out)
    replies = [json.loads(line) for line in out.getvalue().splitlines()]
    assert [t["name"] for t in replies[0]["result"]["tools"]] == ["knowledge_report"]
    assert "BROKEN_REF" in json.loads(replies[1]["result"]["content"][0]["text"])
