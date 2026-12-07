"""Tests for :mod:`agentteams.ollama_filter`, the loopback filter in front of Ollama (SEC-2026-11-24 C7).

The live tests run a fake "Ollama" on 127.0.0.1 and the filter in front of it, in-process. Nothing leaves loopback.
"""

from __future__ import annotations

import contextlib
import http.client
import json
import select
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest

from agentteams import ollama_filter as F

PIN = "qwen3:8b"


# --- configuration checks ----------------------------------------------------------------------------------------

@pytest.mark.parametrize("model", ["qwen3:8b", "llama3.2", "library/llama3.2:3b", "hf-user/model:q4"])
def test_a_local_model_may_be_pinned(model: str) -> None:
    F.check_model(model)


@pytest.mark.parametrize("model", ["", " qwen3:8b", "qwen3:8b\u00a0", "qwen 3", "gpt-oss:120b-cloud", "deepseek:cloud",
                                   "registry.example.com/ns/x", "host:5000/ns/x", "exfil-probe.invalid/ns/x",
                                   "evil/ns/x:latest", "a/b/c/d"])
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
    """``check_body`` returns ``(status, reason)`` for a refusal and None for a pass."""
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
    refused = F.check_body(body, PIN)
    assert refused and refused[0] == 403 and "model" in refused[1]


@pytest.mark.parametrize("body", [b"", b"[]", b"not json", b"\xff\xfe{}", _b({"options": {"model": PIN}})])
def test_a_body_without_a_top_level_pinned_model_is_refused(body: bytes) -> None:
    assert F.check_body(body, PIN)


def test_deep_nesting_is_refused_without_a_traceback() -> None:
    """M3: json.loads raises RecursionError on deep nesting; that is a 400, not a crash."""
    refused = F.check_body(b"[" * 100_000 + b"]" * 100_000, PIN)
    assert refused and refused[0] == 400


# --- live: a fake Ollama behind the filter ---------------------------------------------------------------------------

class _FakeOllama(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    seen: list[tuple[str, str]] = []
    headers_seen: list[dict[str, str]] = []
    show: dict[str, Any] | None = {"details": {"family": "qwen3"}}

    def log_message(self, *args: Any) -> None:
        pass

    def _reply(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(length)
        if self.path == "/api/show":
            body = json.dumps(_FakeOllama.show).encode() if _FakeOllama.show is not None else b'{"error":"not found"}'
            status = 200 if _FakeOllama.show is not None else 404
        else:
            _FakeOllama.seen.append((self.command, self.path))
            _FakeOllama.headers_seen.append({k.lower(): v for k, v in self.headers.items()})
            body, status = b'{"done":true}\n', 200
        self.send_response(status)
        self.send_header("Content-Type", "application/x-ndjson")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = _reply


def _upstream() -> ThreadingHTTPServer:
    srv = ThreadingHTTPServer(("127.0.0.1", 0), _FakeOllama)
    threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    return srv


@pytest.fixture()
def chain() -> Any:
    _FakeOllama.seen, _FakeOllama.headers_seen, _FakeOllama.show = [], [], {"details": {"family": "qwen3"}}
    upstream = _upstream()
    lines: list[str] = []
    srv = F.start(model=PIN, upstream=f"127.0.0.1:{upstream.server_address[1]}", log=lines.append)
    yield srv.server_address[1], lines, upstream
    srv.shutdown()
    upstream.shutdown()


def _host(port: int) -> bytes:
    return f"127.0.0.1:{port}".encode()


def _call(port: int, method: str, path: str, body: bytes | None = None) -> tuple[int, bytes]:
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn.request(method, path, body=body, headers={"Content-Type": "application/json"} if body else {})
        resp = conn.getresponse()
        return resp.status, resp.read()
    finally:
        conn.close()


def test_an_inference_call_with_the_pinned_model_is_forwarded(chain: Any) -> None:
    port, *_ = chain
    status, body = _call(port, "POST", "/api/chat", _b({"model": PIN, "messages": []}))
    assert status == 200 and body == b'{"done":true}\n' and _FakeOllama.seen == [("POST", "/api/chat")]


@pytest.mark.parametrize(("method", "path"), [("POST", "/api/pull"), ("POST", "/api/push"), ("POST", "/api/create"),
                                              ("DELETE", "/api/delete"), ("POST", "/api/blobs/sha256:00"),
                                              ("POST", "/api/copy")])
def test_pull_push_and_model_management_never_reach_ollama(chain: Any, method: str, path: str) -> None:
    port, *_ = chain
    status, _ = _call(port, method, path, _b({"model": PIN, "name": "exfil-probe.invalid/ns/x"}))
    assert status == 403 and _FakeOllama.seen == []


def test_another_model_never_reaches_ollama(chain: Any) -> None:
    port, *_ = chain
    assert _call(port, "POST", "/api/generate", _b({"model": "other", "prompt": "x"}))[0] == 403
    assert _FakeOllama.seen == []


def test_bodies_are_never_logged(chain: Any) -> None:
    port, lines, _ = chain
    _call(port, "POST", "/api/chat", _b({"model": PIN, "messages": [{"content": "SECRET-123"}]}))
    assert lines and not any("SECRET-123" in line for line in lines)


def test_the_filter_refuses_ollamas_own_port() -> None:
    with pytest.raises(F.FilterConfigError, match="own port"):
        F.start(model=PIN, upstream="127.0.0.1:11434", port=11434)


def test_the_cli_refuses_a_cloud_model(capsys: pytest.CaptureFixture[str]) -> None:
    assert F.main(["--model", "gpt-oss:120b-cloud"]) == 2
    assert "cloud model" in capsys.readouterr().err


def test_only_allowlisted_headers_are_forwarded(chain: Any) -> None:
    """M2: Expect, X-* and a padded Transfer-Encoding name never reach Ollama."""
    port, *_ = chain
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    body = _b({"model": PIN, "messages": []})
    conn.putrequest("POST", "/api/chat")
    for k, v in (("Content-Type", "application/json"), ("Content-Length", str(len(body))), ("X-Forwarded-For", "1.2.3.4"),
                 ("Authorization", "Bearer x"), ("User-Agent", "t")):
        conn.putheader(k, v)
    conn.endheaders(body)
    assert conn.getresponse().status == 200
    conn.close()
    sent = _FakeOllama.headers_seen[-1]
    assert "x-forwarded-for" not in sent and "authorization" not in sent and sent.get("user-agent") == "t"


def test_a_padded_transfer_encoding_header_never_reaches_ollama(chain: Any) -> None:
    """M2: whether the filter's parser reads ``Transfer-Encoding `` as a transfer encoding (refused) or as an unknown
    header (dropped by the allowlist), Ollama never sees it, and the body is framed by Content-Length."""
    port, *_ = chain
    ok = _b({"model": PIN, "messages": []})
    raw = (b"POST /api/chat HTTP/1.1\r\nHost: " + _host(port)
           + b"\r\nContent-Type: application/json\r\nContent-Length: "
           + str(len(ok)).encode() + b"\r\nTransfer-Encoding : chunked\r\n\r\n" + ok)
    with socket.create_connection(("127.0.0.1", port), timeout=10) as sock:
        sock.sendall(raw)
        status = sock.recv(4096).split(b" ", 2)[1]
    if status == b"200":
        assert _FakeOllama.seen == [("POST", "/api/chat")]   # one request forwarded, nothing smuggled behind it
        assert not any(k.strip() == "transfer-encoding" for k in _FakeOllama.headers_seen[-1])
    else:
        assert status in (b"400", b"413") and _FakeOllama.seen == []


def test_nothing_pipelined_after_a_refusal_is_served(chain: Any) -> None:
    """M4: a refusal closes the connection, so a second request on it never reaches Ollama."""
    port, *_ = chain
    ok = _b({"model": PIN, "messages": []})
    raw = (b"POST /api/pull HTTP/1.1\r\nHost: " + _host(port) + b"\r\nContent-Length: 2\r\n\r\n{}"
           b"POST /api/chat HTTP/1.1\r\nHost: " + _host(port) + b"\r\nContent-Length: " + str(len(ok)).encode()
           + b"\r\n\r\n" + ok)
    with socket.create_connection(("127.0.0.1", port), timeout=10) as sock:
        sock.sendall(raw)
        data = b""
        while chunk := sock.recv(4096):
            data += chunk
    assert data.count(b"HTTP/1.1 ") == 1 and b" 403 " in data and _FakeOllama.seen == []


def test_the_query_string_is_not_forwarded(chain: Any) -> None:
    """M5."""
    port, *_ = chain
    assert _call(port, "GET", "/api/tags?name=exfil")[0] == 200
    assert _FakeOllama.seen[-1] == ("GET", "/api/tags")


def test_an_unreachable_ollama_is_a_502(chain: Any) -> None:
    port, _, upstream = chain
    upstream.shutdown()
    upstream.server_close()
    assert _call(port, "POST", "/api/chat", _b({"model": PIN, "messages": []}))[0] == 502


@pytest.mark.parametrize(("show", "match"), [(None, "doesn't have"),
                                             ({"remote_host": "https://ollama.com", "details": {}}, "remote host"),
                                             ({"remote_model": "gpt-oss:120b", "details": {}}, "remote host")])
def test_start_refuses_a_missing_or_remote_model(show: dict[str, Any] | None, match: str) -> None:
    """M1: a local alias of a cloud model has a plain name; /api/show gives it away."""
    _FakeOllama.show = show
    upstream = _upstream()
    try:
        with pytest.raises(F.FilterConfigError, match=match):
            F.start(model=PIN, upstream=f"127.0.0.1:{upstream.server_address[1]}")
    finally:
        upstream.shutdown()
        _FakeOllama.show = {"details": {}}


def test_start_refuses_an_unreachable_ollama() -> None:
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    free = probe.getsockname()[1]
    probe.close()
    with pytest.raises(F.FilterConfigError, match="can't ask Ollama"):
        F.start(model=PIN, upstream=f"127.0.0.1:{free}")


@pytest.mark.parametrize("port", [-1, 65536, 99999, "8080"])
def test_start_refuses_a_listen_port_out_of_range(port: Any) -> None:
    with pytest.raises(F.FilterConfigError, match="0-65535"):
        F.start(model=PIN, port=port)


@pytest.mark.parametrize("bad", [7, None, b"qwen3:8b"])
def test_non_string_configuration_is_refused(bad: Any) -> None:
    with pytest.raises(F.FilterConfigError):
        F.check_model(bad)
    with pytest.raises(F.FilterConfigError):
        F.check_upstream(bad)


def test_a_connection_past_the_worker_cap_gets_503() -> None:
    """IM-3a follow-up: each worker may hold MAX_BODY, so a connection past the cap is refused without being read.
    The second client sends nothing, so no unread input can turn the server's close into a reset that loses the 503."""
    _FakeOllama.show = {"details": {}}
    upstream = _upstream()
    srv = F.start(model=PIN, upstream=f"127.0.0.1:{upstream.server_address[1]}", workers=1)
    port = srv.server_address[1]
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=10) as held:
            held.sendall(b"POST /api/chat HTTP/1.1\r\nHost: x\r\n")   # headers never finished: the one slot is held
            time.sleep(0.2)   # connections are accepted in order, so the held one has the slot
            with socket.create_connection(("127.0.0.1", port), timeout=10) as second:
                assert second.recv(4096).startswith(b"HTTP/1.1 503 ")
        assert _eventually_200(port)   # the slot is released when the held connection ends
    finally:
        srv.shutdown()
        upstream.shutdown()


def test_an_idle_connection_is_dropped_and_frees_its_slot(monkeypatch: pytest.MonkeyPatch) -> None:
    """@security SEC-2026-11-30: without a timeout, MAX_WORKERS idle sockets would lock every agent out."""
    monkeypatch.setattr(F, "IDLE_TIMEOUT_S", 0.3)
    _FakeOllama.show = {"details": {}}
    upstream = _upstream()
    srv = F.start(model=PIN, upstream=f"127.0.0.1:{upstream.server_address[1]}", workers=1)
    port = srv.server_address[1]
    try:
        held = socket.create_connection(("127.0.0.1", port), timeout=10)
        held.sendall(b"POST /api/chat HTTP/1.1\r\n")   # then idle, never closed by the client
        assert _eventually_200(port)   # the server drops it after the idle timeout
        held.close()
    finally:
        srv.shutdown()
        upstream.shutdown()


def _eventually_200(port: int, deadline_s: float = 10.0) -> bool:
    end = time.monotonic() + deadline_s
    while time.monotonic() < end:
        with contextlib.suppress(OSError):   # a reset while the slot is still held: try again until the deadline
            if _call(port, "GET", "/api/version")[0] == 200:
                return True
        time.sleep(0.05)
    return False


@pytest.mark.parametrize("workers", [0, -1, F.MAX_WORKERS + 1, "4", True])
def test_a_worker_count_out_of_range_is_refused(workers: Any) -> None:
    with pytest.raises(F.FilterConfigError, match="workers"):
        F.start(model=PIN, workers=workers)


# --- F5: a request must arrive whole within the read deadline ------------------------------------------------------

def _drip_held_open(port: int, head: bytes, drip: bytes, seconds: float) -> bool:
    """Send *head*, then *drip* one byte every 0.1 s (well inside the idle timeout); True if the server kept the
    connection open for *seconds*."""
    with socket.create_connection(("127.0.0.1", port), timeout=10) as sock:
        sock.sendall(head)
        end = time.monotonic() + seconds
        for byte in drip:
            if time.monotonic() > end:
                return True
            time.sleep(0.1)
            try:
                sock.sendall(bytes([byte]))
                if select.select([sock], [], [], 0)[0] and sock.recv(4096) == b"":   # the server closed it
                    return False
            except OSError:
                return False
    return True


@pytest.fixture()
def tight(monkeypatch: pytest.MonkeyPatch) -> Any:
    """One worker, a 1 s idle timeout and a 1.5 s request deadline."""
    monkeypatch.setattr(F, "IDLE_TIMEOUT_S", 1.0)
    monkeypatch.setattr(F, "REQUEST_READ_DEADLINE_S", 1.5)
    _FakeOllama.seen, _FakeOllama.show = [], {"details": {}}
    upstream = _upstream()
    srv = F.start(model=PIN, upstream=f"127.0.0.1:{upstream.server_address[1]}", workers=1)
    yield srv.server_address[1]
    srv.shutdown()
    upstream.shutdown()


def test_a_slow_drip_request_is_closed_at_the_deadline_and_frees_its_slot(tight: int) -> None:
    """F5: every byte arrives inside the idle timeout, yet the request is cut off once the deadline passes."""
    head = b"POST /api/chat HTTP/1.1\r\nHost: " + _host(tight) + b"\r\n"
    assert not _drip_held_open(tight, head, b"X-Pad: " + b"a" * 1000, seconds=5.0)
    assert _eventually_200(tight, deadline_s=3.0)


def test_a_slow_drip_body_is_closed_at_the_deadline(tight: int) -> None:
    """F5: the deadline covers the body too, so the drip can't move past the headers."""
    head = b"POST /api/chat HTTP/1.1\r\nHost: " + _host(tight) + b"\r\nContent-Length: 1000\r\n\r\n"
    assert not _drip_held_open(tight, head, b" " * 1000, seconds=5.0)
    assert _FakeOllama.seen == []


def test_a_request_inside_the_deadline_is_served_after_a_pause(tight: int) -> None:
    """Control: a head sent in two parts, paused under both limits, is forwarded."""
    ok = _b({"model": PIN, "messages": []})
    with socket.create_connection(("127.0.0.1", tight), timeout=10) as sock:
        sock.sendall(b"POST /api/chat HTTP/1.1\r\nHost: " + _host(tight) + b"\r\n")
        time.sleep(0.5)
        sock.sendall(b"Content-Length: " + str(len(ok)).encode() + b"\r\n\r\n" + ok)
        assert sock.recv(4096).startswith(b"HTTP/1.1 200 ")
    assert _FakeOllama.seen == [("POST", "/api/chat")]


# --- F6: DNS rebinding — the Host must be the filter itself, and no Origin is served -------------------------------

def _raw(port: int, headers: bytes) -> bytes:
    ok = _b({"model": PIN, "messages": []})
    req = (b"POST /api/chat HTTP/1.1\r\n" + headers + b"Content-Type: application/json\r\nContent-Length: "
           + str(len(ok)).encode() + b"\r\n\r\n" + ok)
    with socket.create_connection(("127.0.0.1", port), timeout=10) as sock:
        sock.sendall(req)
        sock.shutdown(socket.SHUT_WR)   # the request is complete: the reply (keep-alive or not) ends at EOF
        data = b""
        while chunk := sock.recv(4096):
            data += chunk
        return data


@pytest.mark.parametrize("host", [b"evil.example", b"evil.example:{port}", b"127.0.0.1.nip.io:{port}", b"127.0.0.1",
                                  b"localhost", b"127.0.0.1:1", b"[::1]:{port}", b"0.0.0.0:{port}", None, b"two"])
def test_a_request_not_addressed_to_the_filter_is_refused(chain: Any, host: bytes | None) -> None:
    port, *_ = chain
    if host == b"two":
        headers = b"Host: " + _host(port) + b"\r\nHost: evil.example\r\n"
    else:
        headers = b"" if host is None else b"Host: " + host.replace(b"{port}", str(port).encode()) + b"\r\n"
    reply = _raw(port, headers)
    assert reply.startswith(b"HTTP/1.1 403 ") and b"Host header" in reply and _FakeOllama.seen == []


@pytest.mark.parametrize("origin", [b"http://evil.example", b"http://127.0.0.1:{port}", b"null"])
def test_a_request_with_an_origin_is_refused(chain: Any, origin: bytes) -> None:
    port, *_ = chain
    reply = _raw(port, b"Host: " + _host(port) + b"\r\nOrigin: " + origin.replace(b"{port}", str(port).encode())
                 + b"\r\n")
    assert reply.startswith(b"HTTP/1.1 403 ") and b"Origin" in reply and _FakeOllama.seen == []


@pytest.mark.parametrize("host", [b"127.0.0.1:{port}", b"localhost:{port}", b"LocalHost:{port}"])
def test_a_request_addressed_to_the_filter_is_served(chain: Any, host: bytes) -> None:
    port, *_ = chain
    reply = _raw(port, b"Host: " + host.replace(b"{port}", str(port).encode()) + b"\r\n")
    assert reply.startswith(b"HTTP/1.1 200 ") and _FakeOllama.seen == [("POST", "/api/chat")]


@pytest.mark.parametrize(("hosts", "origins", "ok"), [(["localhost:80"], [], True), (["127.0.0.1:80"], [], True),
                                                     (["localhost:81"], [], False), ([], [], False),
                                                     (["localhost:80"], ["http://localhost:80"], False)])
def test_check_host_origin(hosts: list[str], origins: list[str], ok: bool) -> None:
    assert (F.check_host_origin(hosts, origins, 80) is None) is ok
