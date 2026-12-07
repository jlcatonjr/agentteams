"""ollama_filter.py — a loopback filter in front of Ollama for sandboxed agents (@security SEC-2026-11-24, C7).

Ollama runs unconfined, and its ``/api/pull`` of a model named ``host/ns/x`` tries to fetch from ``host`` (measured
2026-11-23, Ollama 0.40.16). A sandboxed agent that can reach Ollama's API therefore has a channel off the machine.
This filter is the only route an ``exclusive`` Goose profile may give an agent to Ollama
(:func:`agentteams.frameworks._goose_egress.ollama_egress_refusal`). The operator runs it outside every agent
session::

    python -m agentteams.ollama_filter --model qwen3:8b --port 11500

It listens on ``127.0.0.1`` only, forwards only the inference and read-only metadata routes in :data:`ALLOWED`, and
requires every POST body to name the one pinned model, under every key Ollama could read as a model name
(:func:`check_body`). It refuses a cloud model, a registry-qualified model name, and an upstream that isn't a
loopback address. Everything else gets 403. Responses stream through unchanged; bodies are never logged.

A request must name the filter itself in ``Host`` (``127.0.0.1:PORT`` or ``localhost:PORT``) and carry no ``Origin``
(:func:`check_host_origin`), so a web page can't reach the model by DNS rebinding (finding F6). Each request must
arrive whole, head and body, within :data:`REQUEST_READ_DEADLINE_S`, so a client dripping bytes can't hold a worker
slot (finding F5).

Ported from the operator's management-team prototype (2026-11-23) and extended for C7. Stdlib only.
Integrity-pinned.
"""

from __future__ import annotations

import argparse
import http.client
import io
import json
import re
import sys
import threading
import time
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

#: (method, path) pairs that are forwarded: inference and read-only metadata. ``/api/pull``, ``/api/push``,
#: ``/api/create``, ``/api/copy``, ``/api/delete`` and ``/api/blobs/*`` are never among them.
ALLOWED = frozenset({
    ("POST", "/api/chat"), ("POST", "/api/generate"), ("POST", "/api/embed"), ("POST", "/api/show"),
    ("POST", "/v1/chat/completions"), ("POST", "/v1/completions"), ("POST", "/v1/embeddings"),
    ("GET", "/api/tags"), ("GET", "/api/version"), ("GET", "/api/ps"), ("GET", "/v1/models"), ("GET", "/"),
})
#: Body keys Ollama reads as a model name. Go's JSON decoder matches object keys case-insensitively, so keys are
#: compared with ``casefold()``: ``{"model": pin, "MODEL": other}`` must not slip ``other`` past the pin.
MODEL_KEYS = frozenset({"model", "name"})
#: The only upstream hosts accepted: Ollama must be on this machine.
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1"})
MAX_BODY = 32 << 20
#: The most connections served at once. Each may hold up to MAX_BODY in memory, so the cap bounds the filter's memory;
#: a connection past it gets 503 without anything being read.
MAX_WORKERS = 16
#: Seconds a connection may sit idle (headers unfinished, or between keep-alive requests) before it is closed and its
#: slot freed, so idle sockets can't hold every slot. A long pause in Ollama's own output doesn't count: that waits on
#: the upstream read (600 s). Only a client that stops reading a stream for this long is cut off mid-reply.
IDLE_TIMEOUT_S = 60.0
#: Seconds a request may take to arrive whole: the wait for its first byte, the request line, the headers and the body
#: (finding F5). IDLE_TIMEOUT_S bounds each read, not their sum, so without this a client sending one byte every 59 s
#: held its slot for ever and MAX_WORKERS such clients locked every agent out. Past it the connection is closed.
REQUEST_READ_DEADLINE_S = 60.0
#: Host names a request may carry with the filter's own port (finding F6). It listens on 127.0.0.1 only, so ``[::1]``
#: is not among them. Any other name, a DNS-rebinding page's included, is refused.
SELF_HOSTS = frozenset({"127.0.0.1", "localhost"})
#: The only request headers forwarded to Ollama (M2). Everything else, ``Expect`` and any ``X-*`` included, is dropped.
FORWARD_HEADERS = frozenset({"content-type", "accept", "user-agent"})
#: Response headers that describe the filter-to-Ollama hop, not the reply: never copied back.
_HOP = frozenset({"connection", "keep-alive", "transfer-encoding", "te", "trailer", "upgrade", "proxy-connection",
                  "content-length"})


class FilterConfigError(ValueError):
    """A model or upstream the filter refuses to serve."""


def check_model(model: str) -> None:
    """Refuse a model the filter must not pin: empty, a cloud model, or a registry-qualified name.

    Args:
        model: The model name the operator asked to pin, such as ``qwen3:8b``.

    Raises:
        FilterConfigError: The name isn't a non-empty string, ends in a ``cloud`` tag (Ollama runs those on its own
            servers), or names a registry host: two or more ``/`` (Ollama reads ``a/b/c`` as host, namespace and
            model), or a first segment containing ``.`` or ``:``.
    """
    if not isinstance(model, str) or not model or model != model.strip() or any(ord(c) < 0x21 for c in model):
        raise FilterConfigError("the pinned model must be a non-empty name without spaces or control characters")
    tag = model.rpartition(":")[2] if ":" in model.rpartition("/")[2] else ""
    if tag == "cloud" or tag.endswith("-cloud"):
        raise FilterConfigError(f"{model!r} is a cloud model: Ollama runs it off this machine")
    if model.count("/") >= 2 or ("/" in model and re.search(r"[.:]", model.split("/", 1)[0])):
        # Ollama reads a three-segment name as host/namespace/model, whatever the host looks like.
        raise FilterConfigError(f"{model!r} names a registry host; pin a local model name")


def check_upstream(upstream: str) -> tuple[str, int]:
    """Parse and refuse a non-loopback Ollama upstream.

    Args:
        upstream: ``127.0.0.1:PORT`` or ``[::1]:PORT``.

    Returns:
        The host and port.

    Raises:
        FilterConfigError: The value isn't a string, the host isn't a loopback address literal (a name such as
            ``localhost`` is refused too:
            the filter never resolves a name), or the port isn't 1-65535.
    """
    if not isinstance(upstream, str):
        raise FilterConfigError("the upstream must be a string such as 127.0.0.1:11434")
    host, _, port = upstream.rpartition(":")
    host = host[1:-1] if host.startswith("[") and host.endswith("]") else host
    if host not in LOOPBACK_HOSTS:
        raise FilterConfigError(f"upstream {upstream!r} is not a loopback address (use 127.0.0.1:PORT or [::1]:PORT)")
    if not (port.isascii() and port.isdigit() and 0 < int(port) < 65536):
        raise FilterConfigError(f"upstream {upstream!r} has no valid port")
    return host, int(port)


def check_body(body: bytes, model: str) -> tuple[int, str] | None:
    """Why a POST body is refused, as ``(status, reason)``, or None when it may pass.

    Every key/value pair is inspected as parsed (``object_pairs_hook``), so a duplicated key can't hide behind the
    last value a dict would keep. A body that can't be parsed, nested too deeply included, is refused.

    Args:
        body: The raw request body.
        model: The pinned model.

    Returns:
        ``(400, reason)`` for a malformed body, ``(403, reason)`` for one that doesn't name the pinned model, or None.

    Raises:
        Nothing.
    """
    last: list[list[tuple[str, Any]]] = []

    def hook(items: list[tuple[str, Any]]) -> dict[str, Any]:
        last[:] = [items]   # objects are built innermost first, so the final call is the outermost object
        return dict(items)

    try:
        data = json.loads(body.decode("utf-8"), object_pairs_hook=hook) if body else None
    except (UnicodeDecodeError, ValueError, RecursionError):
        return 400, "request body is not UTF-8 JSON (or is nested too deeply)"
    if not isinstance(data, dict):
        return 400, "request body is not a JSON object"
    named = [v for k, v in last[0] if k.casefold() in MODEL_KEYS]
    if not named:
        return 403, f"the request must name model {model!r}"
    if any(v != model for v in named):
        return 403, f"only model {model!r} is allowed"
    return None


def check_remote(upstream: tuple[str, int], model: str) -> None:
    """Refuse a pinned model that Ollama doesn't have, or that it would run remotely (M1).

    A local alias of a cloud model has a plain name, so :func:`check_model` can't see it; ``/api/show`` names the
    remote host.

    Args:
        upstream: The checked loopback ``(host, port)``.
        model: The checked model name.

    Raises:
        FilterConfigError: Ollama can't be reached, doesn't answer 200 with a JSON object, or reports ``remote_host``
            or ``remote_model`` for the model.
    """
    conn = http.client.HTTPConnection(*upstream, timeout=30)
    try:
        conn.request("POST", "/api/show", body=json.dumps({"model": model}),
                     headers={"Content-Type": "application/json"})
        resp = conn.getresponse()
        raw = resp.read(MAX_BODY)
        info = json.loads(raw) if resp.status == 200 else None
    except (OSError, http.client.HTTPException, ValueError, RecursionError) as exc:
        raise FilterConfigError(f"can't ask Ollama about {model!r}: {type(exc).__name__}") from None
    finally:
        conn.close()
    if not isinstance(info, dict):
        raise FilterConfigError(f"Ollama doesn't have {model!r} (pull it first, outside any agent session)")
    if any(k in info for k in ("remote_host", "remote_model")):
        raise FilterConfigError(f"{model!r} runs on a remote host: Ollama would send prompts off this machine")


def check_host_origin(hosts: list[str], origins: list[str], port: int) -> str | None:
    """Why a request's ``Host``/``Origin`` headers are refused, or None (finding F6, DNS rebinding).

    A page on ``evil.example`` that rebinds its name to 127.0.0.1 makes the browser send ``Host: evil.example:PORT``,
    so a request is served only when it carries exactly one ``Host`` naming the filter itself. Any ``Origin`` is
    refused too: the filter's clients (Goose, SDKs, curl) never send one, and a browser does on every cross-origin
    POST. An allowlist of loopback origins would still let any page served from this machine drive the model, so
    the check fails closed instead.

    Args:
        hosts: Every ``Host`` header value the request carried.
        origins: Every ``Origin`` header value the request carried.
        port: The port the filter listens on.

    Returns:
        A refusal reason, or None when the request may be served.

    Raises:
        Nothing.
    """
    if origins:
        return "a request with an Origin header (a browser page) is not served"
    allowed = {f"{h}:{port}" for h in SELF_HOSTS}
    if len(hosts) != 1 or hosts[0].strip().casefold() not in allowed:
        return f"the Host header must be 127.0.0.1:{port} or localhost:{port}"
    return None


class _DeadlineReader(io.RawIOBase):
    """The connection's read side, with the per-read idle timeout capped by a request deadline (finding F5)."""

    def __init__(self, sock: Any, idle_s: float) -> None:
        super().__init__()
        self._sock, self._idle_s = sock, idle_s
        self.deadline: float | None = None   # time.monotonic() by which the request must have arrived

    def readable(self) -> bool:
        return True

    def readinto(self, buf: Any) -> int:
        timeout = self._idle_s
        if self.deadline is not None:
            left = self.deadline - time.monotonic()
            if left <= 0:
                raise TimeoutError("the request did not arrive within the read deadline")
            timeout = min(timeout, left)
        self._sock.settimeout(timeout)
        return self._sock.recv_into(buf)


def make_handler(upstream: tuple[str, int], model: str,
                 log: Callable[[str], None] | None = None) -> type[BaseHTTPRequestHandler]:
    """A request-handler class bound to one upstream and one pinned model.

    Args:
        upstream: The checked loopback ``(host, port)``.
        model: The checked model name.
        log: Optional sink for one short line per request (method, path, outcome; never a body).

    Returns:
        The handler class.

    Raises:
        Nothing.
    """
    host, port = upstream
    read_deadline_s = REQUEST_READ_DEADLINE_S

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        timeout = IDLE_TIMEOUT_S   # socketserver applies it to the connection: an idle client is dropped

        def setup(self) -> None:
            super().setup()
            self._reader = _DeadlineReader(self.connection, self.timeout)
            self.rfile = io.BufferedReader(self._reader)

        def handle_one_request(self) -> None:
            # F5: the wait for the request, its head and its body share one deadline; the reply is not under it.
            self._reader.deadline = time.monotonic() + read_deadline_s
            try:
                super().handle_one_request()
            finally:
                self._reader.deadline = None

        def _request_read(self) -> None:
            self._reader.deadline = None
            self.connection.settimeout(self.timeout)   # the reply's writes get the idle timeout back

        def log_message(self, fmt: str, *args: Any) -> None:  # paths only, never bodies or queries
            if log is not None:   # a timeout before the request line is parsed has no command or path yet
                path = (getattr(self, "path", None) or "").split("?")[0]
                log(f"{getattr(self, 'command', None)} {path} {fmt % args if args else fmt}")

        def _refuse(self, code: int, why: str) -> None:
            self.close_connection = True   # M4: nothing pipelined after a refusal is served
            body = json.dumps({"error": why}).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)
            self.log_message("refused %s", code)

        def _handle(self) -> None:
            path = self.path.split("?", 1)[0]
            refused = check_host_origin(self.headers.get_all("Host") or [], self.headers.get_all("Origin") or [],
                                        self.server.server_address[1])
            if refused:
                return self._refuse(403, refused)
            if (self.command, path) not in ALLOWED:
                return self._refuse(403, f"endpoint {self.command} {path} is not allowed for agents")
            raw_len = self.headers.get("Content-Length") or "0"
            if not re.fullmatch(r"[0-9]{1,10}", raw_len):   # isdigit() also accepts superscripts
                return self._refuse(400, "bad Content-Length")
            length = int(raw_len)
            if length > MAX_BODY or any(k.strip().lower() == "transfer-encoding" for k in self.headers.keys()):
                return self._refuse(413, "request body too large, or sent with a transfer encoding")
            body = self.rfile.read(length) if length else b""
            if len(body) != length:
                return self._refuse(400, "request body shorter than its Content-Length")
            self._request_read()
            if self.command == "POST":
                refused = check_body(body, model)
                if refused:
                    return self._refuse(*refused)
            elif body:
                return self._refuse(400, "a GET carries no body")
            headers = {k: v for k, v in self.headers.items() if k.strip().lower() in FORWARD_HEADERS}
            conn = http.client.HTTPConnection(host, port, timeout=600)
            started = False
            try:
                conn.request(self.command, path, body=body or None, headers=headers)   # M5: no query string
                resp = conn.getresponse()
                self.send_response(resp.status, resp.reason)
                started = True
                for k, v in resp.getheaders():
                    if k.lower() not in _HOP:
                        self.send_header(k, v)
                self.send_header("Transfer-Encoding", "chunked")
                self.end_headers()
                while chunk := resp.read1(65536):
                    self.wfile.write(f"{len(chunk):x}\r\n".encode() + chunk + b"\r\n")
                    self.wfile.flush()
                self.wfile.write(b"0\r\n\r\n")
                self.log_message("ok")
            except (OSError, http.client.HTTPException) as exc:
                if started:   # mid-stream: the client sees a truncated reply; close so it can't be reused
                    self.close_connection = True
                    self.log_message("upstream error %s", type(exc).__name__)
                else:
                    self._refuse(502, "Ollama is not reachable")
            finally:
                conn.close()

        do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = do_HEAD = _handle

    return Handler


class _BoundedServer(ThreadingHTTPServer):
    """A ThreadingHTTPServer that serves at most :data:`MAX_WORKERS` connections at once and answers 503 past that."""

    daemon_threads = True

    def __init__(self, *args: Any, workers: int = MAX_WORKERS, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._slots = threading.BoundedSemaphore(workers)

    def process_request(self, request: Any, client_address: Any) -> None:
        if not self._slots.acquire(blocking=False):
            try:
                request.sendall(b"HTTP/1.1 503 Service Unavailable\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            except OSError:
                self.handle_error(request, client_address)   # the client went away; logged by socketserver
            self.shutdown_request(request)
            return
        started = False
        try:
            super().process_request(request, client_address)
            started = True
        finally:
            if not started:   # the worker thread never started, so its own finally never runs: free the slot here
                self._slots.release()

    def process_request_thread(self, request: Any, client_address: Any) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._slots.release()


def start(*, model: str, upstream: str = "127.0.0.1:11434", port: int = 0,
          log: Callable[[str], None] | None = None, workers: int = MAX_WORKERS) -> ThreadingHTTPServer:
    """Start the filter on 127.0.0.1 in a daemon thread.

    Args:
        model: The only model agents may name.
        upstream: Ollama's loopback ``host:port``.
        port: The port to listen on (0 picks a free one). It must not be Ollama's own port.
        log: Optional sink for one line per request.
        workers: The most connections served at once (1 to :data:`MAX_WORKERS`); one past it gets 503.

    Returns:
        The running server; ``server.server_address[1]`` is its port. Call ``shutdown()`` to stop it.

    Raises:
        FilterConfigError: The model or upstream is refused, *port* is out of range or equals the upstream's port, or
            Ollama doesn't have the model or would run it remotely (:func:`check_remote`).
    """
    check_model(model)
    up = check_upstream(upstream)
    if isinstance(workers, bool) or not isinstance(workers, int) or not 1 <= workers <= MAX_WORKERS:
        raise FilterConfigError(f"workers {workers!r} is not 1-{MAX_WORKERS}")
    if not isinstance(port, int) or not 0 <= port < 65536:
        raise FilterConfigError(f"listen port {port!r} is not 0-65535")
    if port and port == up[1]:
        raise FilterConfigError("the filter can't listen on Ollama's own port")
    check_remote(up, model)
    srv = _BoundedServer(("127.0.0.1", port), make_handler(up, model, log), workers=workers)
    threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    return srv


def main(argv: list[str] | None = None) -> int:
    """Serve the filter until interrupted: ``python -m agentteams.ollama_filter --model M [--port P] [--upstream U]``.

    Args:
        argv: Command-line arguments (default: ``sys.argv[1:]``).

    Returns:
        0 on a clean stop, 2 when the configuration is refused.

    Raises:
        SystemExit: From ``argparse`` on a usage error (exit 2).
    """
    ap = argparse.ArgumentParser(prog="python -m agentteams.ollama_filter", description=__doc__.split("\n\n")[0])
    ap.add_argument("--model", required=True, help="the only model agents may name, e.g. qwen3:8b")
    ap.add_argument("--port", type=int, default=0, help="loopback port to listen on (default: a free one)")
    ap.add_argument("--upstream", default="127.0.0.1:11434", help="Ollama's loopback address (default 127.0.0.1:11434)")
    args = ap.parse_args(argv)
    try:
        srv = start(model=args.model, upstream=args.upstream, port=args.port,
                    log=lambda s: print(s, file=sys.stderr))
    except FilterConfigError as exc:
        print(f"ollama_filter: refused: {exc}", file=sys.stderr)
        return 2
    print(f"ollama_filter: 127.0.0.1:{srv.server_address[1]} -> {args.upstream}, model {args.model!r}. "
          f"Set goose_egress_proxy to localhost:{srv.server_address[1]}.", file=sys.stderr)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        srv.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
