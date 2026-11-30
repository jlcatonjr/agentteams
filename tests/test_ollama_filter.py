"""Tests for :mod:`agentteams.ollama_filter`, the loopback filter in front of Ollama (SEC-2026-11-24 C7).

The live tests run a fake "Ollama" on 127.0.0.1 and the filter in front of it, in-process. Nothing leaves loopback.
"""

from __future__ import annotations

import http.client
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest

from agentteams import ollama_filter as F

PIN = "qwen3:8b"


# --- configuration checks ----------------------------------------------------------------------------------------

@pytest.mark.parametrize("model", ["qwen3:8b", "llama3.2", "library/llama3.2:3b", "hf-user/model:q4"])
def test_a_local_model_may_be_pinned(model: str) -> None:
    F.check_model(model)


@pytest.mark.parametrize("model", ["", " qwen3:8b", "qwen 3", "gpt-oss:120b-cloud", "deepseek:cloud",
                                   "registry.example.com/ns/x", "host:5000/ns/x", "exfil-probe.invalid/ns/x"])
def test_a_cloud_or_registry_model_is_refused(model: str) -> None:
    with pytest.raises(F.FilterConfigError):
        F.check_model(model)


@pytest.mark.parametrize(("upstream", "expected"), [("127.0.0.1:11434", ("127.0.0.1", 11434)),
                                                    ("[::1]:11434", ("::1", 11434))])
def test_a_loopback_upstream_is_accepted(upstream: str, expected: tuple[str, int]) -> None:
    assert F.check_upstream(upstream) == expected


@pytest.mark.parametrize("upstream", ["localhost:11434", "10.0.0.5:11434", "ollama.example.com:11434",
                                      "127.0.0.1", "127.0.0.1:0", "127.0.0.1:99999", "127.0.0.1:²"])
def test_a_non_loopback_or_portless_upstream_is_refused(upstream: str) -> None:
    with pytest.raises(F.FilterConfigError):
        F.check_upstream(upstream)


# --- body checks ---------------------------------------------------------------------------------------------------

def _b(obj: Any) -> bytes:
    return json.dumps(obj).encode()


def test_the_pinned_model_passes() -> None:
    assert F.check_body(_b({"model": PIN, "messages": []}), PIN) is None


@pytest.mark.parametrize("body", [
    _b({"model": "other"}),
    _b({"model": PIN, "MODEL": "other"}),            # Go matches keys case-insensitively
    _b({"model": PIN, "Name": "other"}),             # /api/show reads "name"
    b'{"model": "other", "model": "' + PIN.encode() + b'"}',   # a duplicate key: every pair is checked
    b'{"model": "' + PIN.encode() + b'", "model": "other"}',
    _b({"model": 1}),
])
def test_another_model_under_any_spelling_is_refused(body: bytes) -> None:
    assert "model" in (F.check_body(body, PIN) or "")


@pytest.mark.parametrize("body", [b"", b"[]", b"not json", b"\xff\xfe{}", _b({"options": {"model": PIN}})])
def test_a_body_without_a_top_level_pinned_model_is_refused(body: bytes) -> None:
    assert F.check_body(body, PIN)


# --- live: a fake Ollama behind the filter ---------------------------------------------------------------------------

class _FakeOllama(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    seen: list[tuple[str, str]] = []

    def log_message(self, *args: Any) -> None:
        pass

    def _reply(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(length)
        _FakeOllama.seen.append((self.command, self.path))
        body = b'{"done":true}\n'
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = _reply


@pytest.fixture()
def chain() -> Any:
    _FakeOllama.seen = []
    upstream = ThreadingHTTPServer(("127.0.0.1", 0), _FakeOllama)
    threading.Thread(target=upstream.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    lines: list[str] = []
    srv = F.start(model=PIN, upstream=f"127.0.0.1:{upstream.server_address[1]}", log=lines.append)
    yield srv.server_address[1], lines
    srv.shutdown()
    upstream.shutdown()


def _call(port: int, method: str, path: str, body: bytes | None = None) -> tuple[int, bytes]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn.request(method, path, body=body, headers={"Content-Type": "application/json"} if body else {})
        resp = conn.getresponse()
        return resp.status, resp.read()
    finally:
        conn.close()


def test_an_inference_call_with_the_pinned_model_is_forwarded(chain: Any) -> None:
    port, _ = chain
    status, body = _call(port, "POST", "/api/chat", _b({"model": PIN, "messages": []}))
    assert status == 200 and body == b'{"done":true}\n' and _FakeOllama.seen == [("POST", "/api/chat")]


@pytest.mark.parametrize(("method", "path"), [("POST", "/api/pull"), ("POST", "/api/push"), ("POST", "/api/create"),
                                              ("DELETE", "/api/delete"), ("POST", "/api/blobs/sha256:00"),
                                              ("POST", "/api/copy")])
def test_pull_push_and_model_management_never_reach_ollama(chain: Any, method: str, path: str) -> None:
    port, _ = chain
    status, _ = _call(port, method, path, _b({"model": PIN, "name": "exfil-probe.invalid/ns/x"}))
    assert status == 403 and _FakeOllama.seen == []


def test_another_model_never_reaches_ollama(chain: Any) -> None:
    port, _ = chain
    assert _call(port, "POST", "/api/generate", _b({"model": "other", "prompt": "x"}))[0] == 403
    assert _FakeOllama.seen == []


def test_bodies_are_never_logged(chain: Any) -> None:
    port, lines = chain
    _call(port, "POST", "/api/chat", _b({"model": PIN, "messages": [{"content": "SECRET-123"}]}))
    assert lines and not any("SECRET-123" in line for line in lines)


def test_the_filter_refuses_ollamas_own_port() -> None:
    with pytest.raises(F.FilterConfigError, match="own port"):
        F.start(model=PIN, upstream="127.0.0.1:11434", port=11434)


def test_the_cli_refuses_a_cloud_model(capsys: pytest.CaptureFixture[str]) -> None:
    assert F.main(["--model", "gpt-oss:120b-cloud"]) == 2
    assert "cloud model" in capsys.readouterr().err
