# `frozen_team_spec` — AgentTeamsModule

Offline frozen team-spec compiler and canonical SHA-256 topology verifier for `agentteams` (`Track M2 A3`).

> Source: `agentteams/frozen_team_spec.py` (integrity-pinned in `references/enforcement-integrity.json`).

---

## Public surface

| Name | Purpose |
|---|---|
| `compile_frozen_team_spec(brief, *, framework="wasm", audit_rounds=2) -> dict` | Validates *brief* via `agentteams.brief_schema.schema_errors`, derives hub-and-spoke `allowed_edges` (`orchestrator <-> non-hub slugs`), and stamps canonical SHA-256 `spec_digest`. |
| `verify_frozen_team_spec(spec) -> dict` | Verifies required keys, hub-and-spoke edge constraints (zero lateral producer-to-auditor edges), and `spec_digest`; raises `ValueError` fail-closed on tampering. |
