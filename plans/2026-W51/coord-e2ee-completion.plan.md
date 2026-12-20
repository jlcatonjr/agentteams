---
type: plan
date: 2026-12-20
week: 2026-W51
topic: complete sender-receiver E2EE on coord bus and MCP (Gaps A-F)
state: closed
outcome: "Implemented Gaps A-F (v3 dual-party PQ-HPKE, v3 AAD, coord_ack/bounce E2EE, keygen CLI, daemon/pointer E2EE, multi-team confinement, CH-07 carves, enable_coord wiring); merged into dev."
supersedes:
---

# Complete Sender/Receiver-Only E2EE on `agentteams.message_bus` & `agentteams-coord`

## Design
Address all six audit gaps (A–F) requested on correlation thread `2026-W51-baseagent-message-bus-e2ee-completion` in an isolated worktree off `dev` (`feat/coord-e2ee-completion`, targeting `1.7.2.dev0` / `v1.7.2`):

1. **Gap F (Confinement & pinned-team key assertion):** Refuse `multi_team=True` when `encryption_mode == "required"` unless `--allow-multi-team-decrypt` (`AGENTTEAMS_COORD_ALLOW_MULTI_TEAM_DECRYPT=1`) is explicitly set; refuse decrypting encrypted envelopes/pointers on unpinned `--multi-team` servers without that override; assert `team == pinned_team` inside `_load_recipient_private` and `_load_signing_private` whenever `pinned_team` is supplied.
2. **Gap C (`enc_version = 3` AAD binding):** Extend `canonical_header_bytes` for `enc_version >= 3` (`_HEADER_FIELDS_V3`) to bind `to_agent`, `from_agent`, `to_instance`, `from_instance`, and canonical JSON of `artifacts` alongside all v2 fields; include those fields in `_coord_busdb_backend._encrypt_fields` before encryption and validate verbatim storage in `_bus_db.py`.
3. **Gap B (`enc_version = 3` dual-party PQ-HPKE envelope):** Generate a per-message 32-byte CEK + 12-byte nonce, encrypt `plaintext` once with AEAD (`AES-256-GCM` or `ChaCha20-Poly1305`) binding `canonical_header_bytes` as AAD, and wrap CEK via RFC 9180 PQ-HPKE for both `to` (`recipient`) and `from` (`sender`) under `recipients` (deduplicated when `from == to`). Keep `enc_version` `1` and `2` decryptable for backward compatibility. Update `maybe_encrypt_envelope`, `maybe_encrypt_event`, and `maybe_encrypt_handoff_body` to emit `enc_version = 3`.
4. **Gap A (`coord_ack` & DLQ bounce reply encryption):** Pass `encryption=_coord_crypto.encryption_config_for_mode(cfg.encryption_mode, encrypt_bus=True)` in `mcp_servers/coord.py` (`coord_ack`, `coord_nack`, `coord_reclaim`), add `encryption` parameter to `coord.ack_message` and `coord.reclaim_expired` + `_coord_bus` / `BusDbBackend` / `_bus_db` DLQ-bounce paths (skipping plaintext bounces when `mode="required"` encryption cannot run), and preserve `MessageBus` `_GatedEndpoint` gating.
5. **Gap D (`coord keygen` CLI + `--encryption-mode` on `claim`/`ack`/`reclaim`/`dispatch`):** Add `python -m agentteams.coord keygen` (`--team`, `--teams-file`, `--keyring-dir`, `--kem`, `--overwrite`, `--status`) and wire `--encryption-mode` onto `p_claim`, `p_ack`, `p_rec`, and `p_disp` in `agentteams/coord.py`.
6. **Gap E (`dispatch_next`/`coord_daemon` & `coord_read_pointer`):** Thread `encryption_mode` through `coord_daemon` (`--encryption-mode` / `AGENTTEAMS_COORD_ENCRYPTION`), `poll_once`, `hook_check`, and `dispatch_next` -> `verify_handoff_authority` (honoring `AGENTTEAMS_COORD_KEYRING_DIR` and verifying detached signatures whenever present). In `coord_read_pointer`, verify `expected_sha256` on raw on-disk bytes first, then decrypt `AGENTTEAMS-ENC` blocks only when running in pinned-team mode with `encryption_mode != "off"` and the pinned team is `to` or `from` (refusing decryption in `--multi-team` mode).

## Steps
1. **(Gap F)** Add `--multi-team` + `encryption_mode="required"` startup refusal, `--allow-multi-team-decrypt` flag/env, and `pinned_team` enforcement in `_coord_crypto` private-key loaders.
2. **(Gap C)** Add `_HEADER_FIELDS_V3` (`to_agent`, `from_agent`, `to_instance`, `from_instance`, `artifacts`) to `canonical_header_bytes`, align `_coord_busdb_backend` and `_bus_db` `ENC_VERSIONS = (1, 2, 3)`.
3. **(Gap B)** Implement `enc_version = 3` dual-party CEK wrapping + `viewer_team` decryption across `_coord_crypto.py`, `_coord_bus.py`, `_coord_busdb_backend.py`, and `coord.py`, preserving v1/v2 compatibility.
4. **(Gap A)** Wire `encryption` into `coord_ack`, `coord_nack`, `coord_reclaim`, `coord.ack_message`, `coord.reclaim_expired`, `_maybe_enqueue_dlq_bounce`, and `_bus_db._dlq_bounce`.
5. **(Gap D)** Implement `python -m agentteams.coord keygen` and `--encryption-mode` on `claim`, `ack`, `reclaim`, and `dispatch` CLI subcommands.
6. **(Gap E)** Thread `encryption_mode` through `coord_daemon` / `_coord_dispatch` and add pinned-team `AGENTTEAMS-ENC` decryption in `coord_read_pointer`.
7. **(Closing)** Refresh `agentteams.1` and `docs_src/landing/api-cli-index.json` if CLI/API surface changed, run targeted and full test suite + local gate checks, run `@code-hygiene` / `@security` / `@conflict-auditor` reviews, merge `--no-ff` into `dev`, record daily work summary, and reply on `2026-W51-baseagent-message-bus-e2ee-completion`.

## Acceptance
- All 6 gaps (A–F) implemented cleanly with stdlib + pinned `cryptography==50.0.2` PQ-HPKE / ML-DSA-87 APIs only and full v1/v2 backward compatibility.
- Targeted tests (`tests/test_coord_crypto.py`, `tests/test_mcp_coord.py`, `tests/test_coord.py`, `tests/test_bus_db_v2.py`, `tests/test_coord_bus_db_primary.py`, `tests/test_coord_protocol_v2.py`, `tests/test_landing_index.py`) and full `pytest tests/` pass with 0 failures.
- `agentteams.1` and `docs_src/landing/api-cli-index.json` parity checks pass; `scripts/check-durable-tmp-refs.sh` and OPSEC S-1/S-8 scans pass with 0 high findings.
- `@adversarial`, `@code-hygiene`, `@security`, and `@conflict-auditor` audits complete; completion reply delivered to `baseagent` (and status shared with `infrastructure-management`) on thread `2026-W51-baseagent-message-bus-e2ee-completion`.
