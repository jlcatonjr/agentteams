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
