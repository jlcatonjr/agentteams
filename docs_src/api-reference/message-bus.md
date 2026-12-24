# `agentteams.message_bus`

> *Source: `agentteams/message_bus.py`*

The coordination bus as a library. Each optional feature of the bus is one boolean on `BusFeatures`. The defaults are
the agentic-development bus that the `agentteams-coord` tools run. Another program, such as an agent-based model,
imports the module and switches features off to suit itself.

```python
from agentteams.message_bus import SIMULATION, BusFeatures, MessageBus

bus = MessageBus(features=SIMULATION)                      # in memory, reproducible
bus.endpoint("trader-0").enqueue(recipient="critic", subject="quote", body="Check 55.")
critic = bus.endpoint("critic")
message = critic.claim()
critic.ack(msg_id=message["id"])

record = {"bus": bus.features.to_dict(), "sha256": bus.features.digest(), "journal": bus.journal()}
custom = BusFeatures.from_mapping({"priorities": True}, base=SIMULATION)
```

## Public surface

| Name | What it is |
|---|---|
| `BusFeatures` | Frozen dataclass of booleans; `from_mapping`, `to_dict`, `digest` |
| `AGENTIC_DEVELOPMENT` | The default switches: today's bus |
| `SIMULATION` | In-process, reproducible, journalled, with no automatic messages |
| `TopologyPolicy` | Default-deny directed edge policy (`allowed_edges`); `hub_and_spoke`, `all_to_all`, `allows`, `digest` |
| `BusLimits` | Fail-closed `max_body_bytes`, `max_messages_per_turn`, `max_messages_per_run`, `max_pending_per_endpoint`; `to_dict`, `digest` |
| `BusLimitError` | Subclass of `PermissionError` raised fail-closed before mutating the store |
| `TickBarrier` | Turn barrier (`tick`, `advance()`) staging tick-`t` sends for delivery at `t+1` |
| `frame_untrusted` | Prefix `C4_INERT_NOTICE` and delegate C0/UTF-8/XML escaping to `frame_peer_inbox` |
| `C4_INERT_NOTICE` | General constitutional C-4 inert-data notice shared with `_coord_crypto` |
| `MessageBus` | `endpoint(name)`, `advance(seconds)`, `journal()`, `export_messages()`, `drain_inbox(endpoint)` |
| `FeatureDisabledError` | A switched-off feature was used |
| `FeatureConflictError` | The store cannot honour the combination |

`endpoint(name)` returns a `CoordBackend`: `enqueue`, `claim`, `get`, `ack`, `nack`, `renew`, `expire`, `reclaim`,
`inbox`, `eligible`, `wait_for_correlation`.

## The switches

| Switch | Agentic | Simulation | Off means |
|---|---|---|---|
| `persistent_store` | on | off | Messages stay in this process's memory; no files |
| `wall_clock` | on | off | Sequential ids and a logical clock, moved only by `advance()` |
| `priorities` | on | off | `priority` is refused; messages are claimed in send order |
| `agent_addressing` | on | on | `to_agent`, `from_agent` and the `agent` claim filter are refused |
| `conversations` | on | on | `correlation_id`, `in_reply_to` and the correlation wait are refused |
| `idempotency` | on | off | `idempotency_key` is refused |
| `expiry` | on | off | `expires_at` and `expire()` are refused |
| `delayed_retry` | on | off | A non-zero `retry_after_seconds` is refused |
| `lease_recovery` | on | off | `renew()` and `reclaim()` are refused |
| `dead_letter_bounce` | on | off | The sender is not told about a dead-lettered message |
| `ack_replies` | on | off | Completing a message sends nothing back |
| `ack_receipts` | on | off | `receipt_dir` is refused |
| `artifacts` | on | off | File pointers are refused |
| `encryption` | on | off | An `encryption` configuration is refused |
| `opsec_screen` | on | off | Text that holds an absolute home path is accepted |
| `journal` | off | on | No in-memory record of operations |

## Combinations that are refused

- On disk, `wall_clock`, `dead_letter_bounce` and `opsec_screen` must stay on.
- On disk, `lease_recovery` needs `expiry`, because recovery also expires messages.
- `journal` needs `persistent_store=False`. `encryption` needs `persistent_store=True`.

## What has no switch

The sender is always the bound endpoint (C1). Names, ids and sizes are always validated. No environment variable
changes a feature. `AGENTTEAMS_COORD_BACKEND` still chooses the on-disk store when `persistent_store` is on, and the
`exclusive` profile rules still apply there.

An endpoint is a name, not a permission by default: code that holds the `MessageBus` can open any endpoint.
To enforce topology or rate bounds inside the bus itself, pass `topology=TopologyPolicy(...)`, `limits=BusLimits(...)`,
and/or `tick_barrier=TickBarrier()` to `MessageBus(...)`. Setting any governance argument wraps `endpoint(name)` even
when `features == AGENTIC_DEVELOPMENT`, checks C1-bound sender `team` and limits fail-closed before touching the store,
and keeps `tick_barrier` and `max_pending_per_endpoint` in-memory only (`FeatureConflictError` with `persistent_store=True`,
and `max_messages_per_turn` requires `tick_barrier`).

## Reproducibility

With `SIMULATION`, the same calls in the same order give identical ids, times and journal. Calls made from several
threads are safe, but their order is whatever the threads produce. `wait_for_correlation` looks once and returns,
because a logical clock does not move while the caller waits.
