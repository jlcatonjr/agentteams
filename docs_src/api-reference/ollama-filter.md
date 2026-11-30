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
  registry-qualified name (`host/ns/x`).
- **Bodies.** A body is capped at 32 MiB and needs a plain `Content-Length`; a transfer encoding is refused.
  Responses stream through unchanged. The log carries method, path and outcome, never a body or query.

## Public surface

| Name | Purpose |
|---|---|
| `start(*, model, upstream="127.0.0.1:11434", port=0, log=None) -> ThreadingHTTPServer` | Starts the filter in a daemon thread. Raises `FilterConfigError` for a refused model, upstream or port. |
| `main(argv=None) -> int` | The CLI. Returns 2 when the configuration is refused. |
| `check_model(model) -> None` | Raises `FilterConfigError` for an empty, cloud or registry-qualified model. |
| `check_upstream(upstream) -> tuple[str, int]` | Parses a loopback upstream; raises `FilterConfigError` otherwise. |
| `check_body(body, model) -> str \| None` | Why a POST body is refused, or None. |
| `make_handler(upstream, model, log=None)` | The request-handler class `start` serves. |
| `ALLOWED`, `MODEL_KEYS`, `LOOPBACK_HOSTS`, `MAX_BODY` | The route allowlist, model keys, accepted upstream hosts and body cap. |
| `FilterConfigError` | A `ValueError` for a refused configuration. |

*Security:* SEC-2026-11-23-im-sealed-mail-B; SEC-2026-11-24-sealed-mail-1-4-design, condition C7.
