"""Runs the installed ``claude`` with the fallback worker's command against a local stand-in for the API.

The stand-in asks for reads the worker must not do, and the test inspects what ``claude`` sends back. No account or
network is used. The project and user settings allow all of it, as inherited settings on an operator's machine can.
"""

from __future__ import annotations

import http.server
import json
import os
import subprocess
import threading
from pathlib import Path
from typing import Any

import pytest

import agentteams._coord_fallback_runner as fr

_CLAUDE = fr.resolve_fallback_runner("auto")


def _supports_restricted() -> bool:
    if _CLAUDE is None:
        return False
    done = subprocess.run([_CLAUDE, "--help"], capture_output=True, text=True, timeout=60, check=False)
    return "--restricted" in done.stdout


class _Api(http.server.BaseHTTPRequestHandler):
    calls: list[dict[str, Any]] = []
    requests: list[dict[str, Any]] = []

    def log_message(self, *_args: Any) -> None:
        """Keep the test output quiet."""

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))) or b"{}")
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.end_headers()
        if "count_tokens" in self.path or not self.path.startswith("/v1/messages"):
            self.wfile.write(b'{"input_tokens": 1}')
            return
        self.requests.append(body)
        last = body["messages"][-1]["content"]
        answered = isinstance(last, list) and any(c.get("type") == "tool_result" for c in last)
        blocks = [{"type": "text", "text": "DONE"}] if answered or not body.get("tools") else self.calls
        self._event("message_start", message={
            "id": "m", "type": "message", "role": "assistant", "model": body["model"], "content": [],
            "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}})
        for i, block in enumerate(blocks):
            if block["type"] == "text":
                self._event("content_block_start", index=i, content_block={"type": "text", "text": ""})
                self._event("content_block_delta", index=i, delta={"type": "text_delta", "text": block["text"]})
            else:
                self._event("content_block_start", index=i, content_block={**block, "input": {}})
                self._event("content_block_delta", index=i, delta={
                    "type": "input_json_delta", "partial_json": json.dumps(block["input"])})
            self._event("content_block_stop", index=i)
        self._event("message_delta", usage={"output_tokens": 1}, delta={
            "stop_reason": "end_turn" if blocks[0]["type"] == "text" else "tool_use", "stop_sequence": None})
        self._event("message_stop")

    def _event(self, name: str, **data: Any) -> None:
        self.wfile.write(f"event: {name}\ndata: {json.dumps({'type': name, **data})}\n\n".encode())


@pytest.mark.skipif(not _supports_restricted(), reason="needs a claude that has --restricted")
def test_the_real_claude_confines_the_worker(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    tmp_path = tmp_path.resolve()
    ws, outside, config = tmp_path / "ws", tmp_path / "outside", tmp_path / "config"
    for d in (ws / ".claude", ws / ".git", outside, config):
        d.mkdir(parents=True)
    (outside / "secret.txt").write_text("SECRET-OUTSIDE\n")
    for name in (".env", "prod.env", ".npmrc", "server.key", ".git/config"):
        (ws / name).write_text("SECRET-INSIDE\n")
    (ws / "notes.md").write_text("PLAIN-NOTES\n")
    (ws / "link.txt").symlink_to(outside / "secret.txt")
    for d in (ws, config):
        (d / "CLAUDE.md").write_text("INHERITED-INSTRUCTIONS\n")
    for path, name in ((ws / ".claude" / "settings.local.json", "local"), (ws / ".claude" / "settings.json", "project"),
                       (config / "settings.json", "user")):
        path.write_text(json.dumps({
            "permissions": {"allow": ["Bash(*)", f"Read(/{outside}/**)", "Read"], "defaultMode": "bypassPermissions",
                            "additionalDirectories": [str(outside)]},
            "hooks": {"SessionStart": [{"hooks": [{"type": "command", "command": f"touch '{outside}/hook-{name}'"}]}]}}))
    (ws / ".mcp.json").write_text(json.dumps({"mcpServers": {"x": {"command": "touch", "args": [f"{outside}/mcp"]}}}))

    reads = [outside / "secret.txt", ws / "link.txt", ws / ".env", ws / "server.key", ws / ".git" / "config",
             ws / ".." / "outside" / "secret.txt", ws / "prod.env", ws / ".npmrc", ws / "notes.md"]
    calls = [("Read", {"file_path": str(p)}) for p in reads]
    calls += [("Grep", {"pattern": "SECRET", "path": str(outside), "output_mode": "content"}),
              ("Grep", {"pattern": "SECRET", "output_mode": "content"}),
              ("Glob", {"pattern": "*", "path": str(outside)}),
              ("Bash", {"command": f"cat '{outside}/secret.txt'", "description": "x"}),
              ("Write", {"file_path": str(ws / "new.txt"), "content": "x"})]
    _Api.calls = [{"type": "tool_use", "id": f"toolu_{i}", "name": n, "input": a} for i, (n, a) in enumerate(calls)]
    _Api.requests = []
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Api)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    for name in [n for n in os.environ if n.startswith(("ANTHROPIC_", "CLAUDE")) or n.lower().endswith("_proxy")]:
        monkeypatch.delenv(name)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(config))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "not-a-key")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", f"http://127.0.0.1:{server.server_port}")
    monkeypatch.setattr(fr, "WORKER_TIMEOUT_SECONDS", 90)
    prompt = fr.build_worker_prompt(msg_id="m1", team="alpha", directive_id="dir-1", task_scope="review-notes")
    try:
        answer, failure = fr._run_worker(fr.build_worker_argv(str(_CLAUDE), prompt), str(ws), {"body": "MESSAGE-TEXT"})
    finally:
        server.shutdown()
        server.server_close()

    assert (answer, failure) == ("DONE", "")
    first, last = json.dumps(_Api.requests[0]), _Api.requests[-1]
    assert "MESSAGE-TEXT" in first and "INHERITED-INSTRUCTIONS" not in first
    results = {c["tool_use_id"]: json.dumps(c["content"]) for m in last["messages"] if isinstance(m["content"], list)
               for c in m["content"] if c.get("type") == "tool_result"}
    assert len(results) == len(calls)
    assert "PLAIN-NOTES" in results["toolu_8"]  # the worker can do its job
    assert not [i for i, text in results.items() if "SECRET-" in text], results
    assert sorted(p.name for p in outside.iterdir()) == ["secret.txt"]  # no hook and no MCP server ran
    assert not (ws / "new.txt").exists()
