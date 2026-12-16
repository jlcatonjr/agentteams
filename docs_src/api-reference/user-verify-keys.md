# `user_verify_keys` — AgentTeamsModule

The one loader of the operator's user-level Ed25519 verify keys, `~/.config/agentteams/verify-keys/<key_id>.pub.pem`.
MCP-direct grants (`mcp_direct_grants`), vulnscan grants, known-finding entries, publish grants and escalation
resolutions (`vulnscan.grant.verify_key`) all load their key through `load_verify_key(key_id, signature)`; a test
fails if another module reads that store.

> Source: `agentteams/user_verify_keys.py` (integrity-pinned). Record format and the team-store rule:
> `agentteams/cli/key_retirement.py`. The verb: `--retire-verify-key` (`agentteams/cli/key_retirement_verb.py`).

## Custody

The store directory's own final component must be a real directory you own that is not group- or world-writable.
Each key or record file is opened `O_NOFOLLOW`, must be a regular file you own that is not group- or world-writable,
and at most 64 KiB.

## Key retirement

- **By key bytes.** A record `<key_id>.retired.json` in the user store retires every user-store key whose bytes equal
  those of `<key_id>.pub.pem` beside it, under any file name. A signature under a retired key verifies only when its
  sha256 is listed in every applicable record.
- **Verified under a user-store key.** The record is the team-store record, copied unchanged. Its `signed_by` must
  name a user-store key whose bytes differ from the retired key's and that no record retires. A record signed by the
  retired key itself is refused. The `binding` is signed but not compared (the user store has no team dir).
- **The project's team stores count too.** They come from fixed context: the caller's project root, else the git
  root enclosing the current directory, never a path inside the signed document (a vulnscan grant's
  `governance_dir`). A key they retire with no user-store record refuses. Without project context only user-store
  records apply.
- **Stricter wins.** User and team snapshots intersect; a disagreement is named in the refusal.
- **Enrolled roots.** vulnscan verifiers also pass the operator's enrolled roots (`grant.operator_project_roots`:
  the registry and the daily config's `repo_roots`, `governance_dir` and `agent.team_dir`), so a launchd or cron
  run outside any repository still applies their team-store records.
- **Fail-closed.** A malformed, unreadable or non-verifying record, or failed custody, refuses. An orphaned record
  (its `<key_id>.pub.pem` deleted) refuses every user-store verify: keep `OLD.pub.pem` in the user store.
- **Trust boundary.** Whoever can write the user store can delete a record or replace a key; its custody is the
  boundary.

## Writing records

`--retire-verify-key OLD --key-id NEW` copies the record it signed into the user store when that store holds
`OLD.pub.pem` with the same bytes (NEW must be there too). **Migration:** re-running it for a key already retired
in the team store copies the existing verified record without signing or reading a key.

## Functions

| Function | Purpose |
|---|---|
| `load_verify_key(key_id, signature, *, project_root=None, extra_roots=()) -> str` | The PEM of user-store key `key_id` for verifying `signature`, after custody and retirement. Every user-store verifier calls this. |
| `store_dir() -> Path` | The user verify-key store, expanded (`mcp_direct_grants.VERIFY_KEYS_DIR`, read at call time). |
| `dir_problem(directory) -> str \| None` | Why the store directory may not be trusted (its own final component, via `lstat`), or `None`. |
| `project_context(project_root) -> Path \| None` | The project whose team stores' retirement records apply: `project_root`, else the git root above the current directory. |
| `context_team_dirs(project_root, extra_roots=()) -> list[Path]` | Every team dir whose retirement records bind keys for this project (`key_retirement.scan_dirs` of each root). |
| `verify_user_record(directory, doc, retired, team_dirs) -> None` | Verify a validated user-store record under a user-store key that is neither the retired key nor itself retired. Raises `RuntimeError`. |
| `verified_user_record(directory, rid, retired, team_dirs) -> dict` | Read `<rid>.retired.json` under custody, validate it and verify it. |
| `user_store_copy(record, retired_key) -> tuple[Path, str] \| None` | Where and what `--retire-verify-key` writes to carry a verified team-store record into the user store, or `None` when the store does not hold the key. |
| `read_anchor(name) -> dict \| None` | Read an operator anchor (a name in `ANCHOR_NAMES`, currently only `collab-autosend.json`) from the store under its custody rules. `None` when the store or the file is absent. Raises `RuntimeError` for a name that is not an anchor, a store or file that fails custody, or a file that is not a JSON object. |
| `write_anchor(name, doc) -> Path` | Write an anchor into the store atomically (`0600`), creating the store (`0700`) when absent. Raises `RuntimeError` for a name that is not an anchor or a store that fails custody, `OSError` when the write fails. |
| `install_public_key(key_id, public) -> Path` | Install an operator public key in the user store, or confirm that the same bytes are already there (used by `--sign-mcp-direct-grant`). |

