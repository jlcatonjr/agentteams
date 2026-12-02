# ollama_filter

> *Source: `agentteams/ollama_filter.py`* (integrity-pinned, stdlib only)

A loopback filter in front of Ollama, for sandboxed agents. It is the only route a Goose `exclusive` profile may give
an agent to Ollama.

## Why it exists

Ollama runs unconfined. Its `/api/pull` of a model named `host/ns/x` tries to fetch from `host` (measured 2026-11-23,
Ollama 0.40.16), so an agent that can reach Ollama's API has a channel off the machine. The chat endpoints don't
auto-pull an unknown model. So `analyze.build_manifest` refuses an `exclusive` Goose brief whose `goose_egress_proxy`
reaches Ollama's port, or has no port (every port, Ollama's included). The egress must point at this filter instead
([Goose privileges](../goose-privileges.md)).

## Running it

The operator runs it outside every agent session:

```bash
python -m agentteams.ollama_filter --model qwen3:8b --port 11500
```

Then set `"goose_egress_proxy": "localhost:11500"` in the brief. `--upstream` defaults to `127.0.0.1:11434`.

## What it enforces

- **Loopback only.** It listens on `127.0.0.1`. The upstream must be a loopback address literal (`127.0.0.1` or
  `[::1]`); a host name, `localhost` included, is refused. It can't listen on Ollama's own port.
- **Routes.** Only inference and read-only metadata routes pass (`ALLOWED`): `/api/chat`, `/api/generate`,
  `/api/embed`, `/api/show`, `/v1/chat/completions`, `/v1/completions`, `/v1/embeddings`, and `GET` `/api/tags`,
  `/api/version`, `/api/ps`, `/v1/models`, `/`. `/api/pull`, `/api/push`, `/api/create`, `/api/copy`, `/api/delete`
  and `/api/blobs/*` get 403.
- **One model.**
  - Every POST body must be a UTF-8 JSON object whose top-level `model` or `name` equals the pinned model.
  - Keys are compared case-insensitively, because Go's JSON decoder matches them that way.
  - Every key/value pair is checked as parsed, so a duplicate key can't hide another model.
- **Refused models.** A cloud model (a `cloud` or `-cloud` tag, which Ollama runs off the machine), and a
  registry-qualified name (`host/ns/x`). At start, the filter asks Ollama's `/api/show` about the pinned model. It
  refuses to start if Ollama doesn't have the model, or reports `remote_host` or `remote_model`, as a local alias
  of a cloud model does.
- **Host and Origin (DNS rebinding).** A request is served only when it carries exactly one `Host` header equal to
  `127.0.0.1:PORT` or `localhost:PORT` (PORT is the filter's own; `localhost` in any case). `[::1]` isn't accepted:
  the filter doesn't listen there. A page that rebinds its own name to 127.0.0.1 sends its own name as `Host`, so
  it gets 403. Any `Origin` header is refused too: the filter's clients don't send one and a browser does, and an
  allowlist of loopback origins would still let any page served from this machine drive the model.
- **Requests.**
  - Each request must arrive whole, the wait for it, its request line, headers and body, within
    `REQUEST_READ_DEADLINE_S` (60 s); otherwise the connection is closed and its worker slot freed. Each read is
    also bounded by `IDLE_TIMEOUT_S` (60 s), so a client can't hold a slot by sending a byte at a time. At most
    `MAX_WORKERS` (16) connections are served at once; one more gets 503.
  - A body is capped at 32 MiB and needs a plain `Content-Length`; a transfer encoding is refused, and so is a body
    that is nested too deeply to parse.
  - Only `Content-Type`, `Accept` and `User-Agent` are forwarded (`FORWARD_HEADERS`), and the path is forwarded
    without its query string.
  - Every refusal closes the connection, so nothing pipelined after it is served.
  - An unreachable Ollama is a 502.
- **Responses** stream through unchanged. The log carries method, path and outcome, never a body or query.

## Public surface

| Name | Purpose |
|---|---|
| `start(*, model, upstream="127.0.0.1:11434", port=0, log=None) -> ThreadingHTTPServer` | Starts the filter in a daemon thread. Raises `FilterConfigError` for a refused model, upstream or port, or when `check_remote` refuses. |
| `check_remote(upstream, model) -> None` | Asks Ollama's `/api/show`; raises `FilterConfigError` for a missing or remote model. |
| `main(argv=None) -> int` | The CLI. Returns 2 when the configuration is refused. |
| `check_model(model) -> None` | Raises `FilterConfigError` for an empty, cloud or registry-qualified model. |
| `check_upstream(upstream) -> tuple[str, int]` | Parses a loopback upstream; raises `FilterConfigError` otherwise. |
| `check_body(body, model) -> tuple[int, str] \| None` | `(400, reason)` for a malformed body, `(403, reason)` for another model, or None. |
| `check_host_origin(hosts, origins, port) -> str \| None` | Why a request's `Host`/`Origin` headers are refused, or None. |
| `make_handler(upstream, model, log=None)` | The request-handler class `start` serves. |
| `ALLOWED`, `MODEL_KEYS`, `LOOPBACK_HOSTS`, `FORWARD_HEADERS`, `MAX_BODY` | The route allowlist, model keys, accepted upstream hosts, forwarded headers and body cap. |
| `SELF_HOSTS`, `REQUEST_READ_DEADLINE_S`, `IDLE_TIMEOUT_S`, `MAX_WORKERS` | The `Host` names served, the whole-request read deadline, the per-read idle timeout and the connection cap. |
| `FilterConfigError` | A `ValueError` for a refused configuration. |

*Security:* SEC-2026-11-23-im-sealed-mail-B; SEC-2026-11-24-sealed-mail-1-4-design, condition C7;
SEC-2026-11-29-ollama-filter-impl. The filter is a security boundary: run it from a reviewed install, not a working
checkout.
