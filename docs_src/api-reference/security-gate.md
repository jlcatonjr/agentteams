# `security_gate` — AgentTeamsModule

The destructive-action gate's read-only lookups, for a project that embeds agentteams (#638). Each one reads a
team's logs and returns; none spends a clearance, counts a waiver use or rewrites a log. They are covered by
SemVer from 1.4.0.

> *Source: `agentteams/cli/security_gate.py`*

---

## Public, read-only

### `check_clearance(output_dir, *, action, row_check=None)`

Would the gate allow *action* now? Runs the whole gate (HALTs, the decision chain, authentication, expiry, the
waiver path) with spending turned off.

- **Returns:** `(allowed, reason)`. `reason` is empty when allowed, otherwise the refusal message.
- `row_check`, when given, is the caller's own condition on the selected row (it raises `RuntimeError` to refuse);
  with it no waiver is accepted.

### `latest_security_decision(output_dir, *, action)`

The decision row the gate would select for *action* in `references/security-decisions.log.csv`: the newest row
whose action matches. A consumed newest row gives `None`; an older row never stands in for it.

- **Returns:** a copy of the row, with `action_reviewed`, `verdict` and `timestamp` filled in for either log
  schema, or `None`.
- **Raises:** `RuntimeError` when the log cannot be read, is reached through a symbolic link, or is malformed.
- **Selection only.** The row is not authenticated, and its verdict and expiry are not judged. A HALT elsewhere
  in the log is not consulted. Use `check_clearance` to learn whether the action is allowed.

### `latest_security_waiver(output_dir, *, action)`

The newest waiver for *action* in `references/security-waivers.log.csv`, validated as the gate validates it:
approver roster, expiry, use count, signing key and signature. A gates-only team dir consults no waiver and
gives `None`.

- **Returns:** a copy of the waiver row, or `None`.
- **Raises:** `RuntimeError` when the log cannot be read or the newest matching waiver fails validation.
- **No HALT is consulted.** A returned waiver does not mean the action is allowed: a waiver never overrides a
  HALT (C-2). A caller that needs a verdict uses `check_clearance`.

## Internal (not covered by SemVer)

The signing and classification internals, and the private lookups these wrap, are listed once, in
`STABILITY.md` ("The security gate's lookups"). `spend_clearance` and the other gate functions listed in
[`cli`](cli.md) keep the status that page gives them.

## See also

- [`cli`](cli.md): the gate's other entry points.
- `STABILITY.md`: what SemVer covers.
