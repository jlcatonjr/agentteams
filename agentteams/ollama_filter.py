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

Ported from the operator's management-team prototype (2026-11-23) and extended for C7. Stdlib only.
Integrity-pinned.
"""

from __future__ import annotations

import argparse
import http.client
import json
import re
import sys
import threading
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
_HOP = frozenset({"connection", "keep-alive", "transfer-encoding", "te", "trailer", "upgrade", "proxy-connection",
                  "host", "content-length"})


class FilterConfigError(ValueError):
    """A model or upstream the filter refuses to serve."""


def check_model(model: str) -> None:
    """Refuse a model the filter must not pin: empty, a cloud model, or a registry-qualified name.

    Args:
        model: The model name the operator asked to pin, such as ``qwen3:8b``.

    Raises:
        FilterConfigError: The name is empty, ends in a ``cloud`` tag (Ollama runs those on its own servers), or has
            a first path segment that names a registry host (it contains ``.`` or ``:``, as in ``host/ns/x``).
    """
    if not model or model != model.strip() or any(ord(c) < 0x21 for c in model):
        raise FilterConfigError("the pinned model must be a non-empty name without spaces or control characters")
    tag = model.rpartition(":")[2] if ":" in model.rpartition("/")[2] else ""
    if tag == "cloud" or tag.endswith("-cloud"):
        raise FilterConfigError(f"{model!r} is a cloud model: Ollama runs it off this machine")
    if "/" in model and re.search(r"[.:]", model.split("/", 1)[0]):
        raise FilterConfigError(f"{model!r} names a registry host; pin a local model name")


def check_upstream(upstream: str) -> tuple[str, int]:
    """Parse and refuse a non-loopback Ollama upstream.

    Args:
        upstream: ``127.0.0.1:PORT`` or ``[::1]:PORT``.

    Returns:
        The host and port.

    Raises:
        FilterConfigError: The host isn't a loopback address literal (a name such as ``localhost`` is refused too:
            the filter never resolves a name), or the port isn't 1-65535.
    """
    host, _, port = upstream.rpartition(":")
    host = host[1:-1] if host.startswith("[") and host.endswith("]") else host
    if host not in LOOPBACK_HOSTS:
        raise FilterConfigError(f"upstream {upstream!r} is not a loopback address (use 127.0.0.1:PORT or [::1]:PORT)")
    if not (port.isascii() and port.isdigit() and 0 < int(port) < 65536):
        raise FilterConfigError(f"upstream {upstream!r} has no valid port")
    return host, int(port)


def check_body(body: bytes, model: str) -> str | None:
    """Why a POST body is refused, or None when it may pass.

    Every key/value pair is inspected as parsed (``object_pairs_hook``), so a duplicated key can't hide behind the
    last value a dict would keep.

    Args:
        body: The raw request body.
        model: The pinned model.

    Returns:
        A short reason, or None.
    """
    last: list[list[tuple[str, Any]]] = []

    def hook(items: list[tuple[str, Any]]) -> dict[str, Any]:
        last[:] = [items]   # objects are built innermost first, so the final call is the outermost object
        return dict(items)

    try:
        data = json.loads(body.decode("utf-8"), object_pairs_hook=hook) if body else None
    except (UnicodeDecodeError, ValueError):
        return "request body is not UTF-8 JSON"
    if not isinstance(data, dict):
        return "request body is not a JSON object"
    named = [v for k, v in last[0] if k.casefold() in MODEL_KEYS]
    if not named:
        return f"the request must name model {model!r}"
    if any(v != model for v in named):
        return f"only model {model!r} is allowed"
    return None


def make_handler(upstream: tuple[str, int], model: str,
                 log: Callable[[str], None] | None = None) -> type[BaseHTTPRequestHandler]:
    """A request-handler class bound to one upstream and one pinned model.

    Args:
        upstream: The checked loopback ``(host, port)``.
        model: The checked model name.
        log: Optional sink for one short line per request (method, path, outcome; never a body).

    Returns:
        The handler class.
    """
    host, port = upstream

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt: str, *args: Any) -> None:  # paths only, never bodies or queries
            if log is not None:
                log(f"{self.command} {self.path.split('?')[0]} {fmt % args if args else fmt}")

        def _refuse(self, code: int, why: str) -> None:
            body = json.dumps({"error": why}).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _handle(self) -> None:
            path = self.path.split("?", 1)[0]
            if (self.command, path) not in ALLOWED:
                return self._refuse(403, f"endpoint {self.command} {path} is not allowed for agents")
            raw_len = self.headers.get("Content-Length") or "0"
            if not re.fullmatch(r"[0-9]{1,10}", raw_len):   # isdigit() also accepts superscripts
                return self._refuse(400, "bad Content-Length")
            length = int(raw_len)
            if length > MAX_BODY or self.headers.get("Transfer-Encoding"):
                return self._refuse(413, "request body too large, or sent with a transfer encoding")
            body = self.rfile.read(length) if length else b""
            if self.command == "POST":
                why = check_body(body, model)
                if why:
                    return self._refuse(403 if "model" in why else 400, why)
            elif body:
                return self._refuse(400, "a GET carries no body")
            conn = http.client.HTTPConnection(host, port, timeout=600)
            try:
                headers = {k: v for k, v in self.headers.items() if k.lower() not in _HOP}
                conn.request(self.command, self.path, body=body or None, headers=headers)
                resp = conn.getresponse()
                self.send_response(resp.status, resp.reason)
                for k, v in resp.getheaders():
                    if k.lower() not in _HOP:
                        self.send_header(k, v)
                self.send_header("Transfer-Encoding", "chunked")
                self.end_headers()
                while chunk := resp.read1(65536):
                    self.wfile.write(f"{len(chunk):x}\r\n".encode() + chunk + b"\r\n")
                    self.wfile.flush()
                self.wfile.write(b"0\r\n\r\n")
            except OSError as exc:
                self.close_connection = True
                self.log_message("upstream error %s", type(exc).__name__)
            finally:
                conn.close()

        do_GET = do_POST = do_PUT = do_DELETE = do_PATCH = _handle

    return Handler


def start(*, model: str, upstream: str = "127.0.0.1:11434", port: int = 0,
          log: Callable[[str], None] | None = None) -> ThreadingHTTPServer:
    """Start the filter on 127.0.0.1 in a daemon thread.

    Args:
        model: The only model agents may name.
        upstream: Ollama's loopback ``host:port``.
        port: The port to listen on (0 picks a free one). It must not be Ollama's own port.
        log: Optional sink for one line per request.

    Returns:
        The running server; ``server.server_address[1]`` is its port. Call ``shutdown()`` to stop it.

    Raises:
        FilterConfigError: The model or upstream is refused, or *port* equals the upstream's port.
    """
    check_model(model)
    up = check_upstream(upstream)
    if port and port == up[1]:
        raise FilterConfigError("the filter can't listen on Ollama's own port")
    srv = ThreadingHTTPServer(("127.0.0.1", port), make_handler(up, model, log))
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    return srv


def main(argv: list[str] | None = None) -> int:
    """Serve the filter until interrupted: ``python -m agentteams.ollama_filter --model M [--port P] [--upstream U]``.

    Args:
        argv: Command-line arguments (default: ``sys.argv[1:]``).

    Returns:
        0 on a clean stop, 2 when the configuration is refused.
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
