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

## Which decision log each gate reads

Every gate reads one file name, `<dir>/references/security-decisions.log.csv`, where `<dir>` is the directory
the gate is given. No setting changes that path or the log's columns: the header must match one of the two
accepted schemas, and a log whose header matches neither refuses every decision. What varies is `<dir>`. Most
gates read the team directory alone; some read a resolved governance directory for the clearance row and scan
several directories for HALTs, so a HALT in any of them blocks.

| Gate (verb or caller) | HALTs are read from | The clearance row is read from |
|---|---|---|
| A render with `--overwrite` or `--update`, `--restore-backup`, `--adopt-orphans` merge, `--reconcile-apply` | the team directory being written (`--output`, else the brief's project path plus the framework's agents directory) | the same directory |
| `--branch-cleanup`, `--branch-post-merge` | the team directory (`--team-dir`, one of `.claude/agents`, `.github/agents` or `.codex/agents` in the project) | the same directory |
| A render's sandbox relaxation | the team directory; with no team directory, the project root | the same directory |
| A render's S-10 cooldown exemption, deprecation and toolchain group | the governance directory, the team directory, and every other agents directory in the project (for an exemption, also each carve-out team directory) | the governance directory |
| `--merge-pr`, `--verify-dev-merge-authorization`, `--verify-managed-merge` | the governance directory, the team directory and every other agents directory in the project | the governance directory |
| `--verify-toolchain-group`, `--verify-toolchain-pin` | the governance directory, the team directory and every other agents directory in the project | the governance directory (lineage rows) |
| `--check-clearance` | `--output` (else the current directory), every generated team directory under each git root above it, and the `parent_team` named in its `references/agent-privilege.json` | `--output`, else the current directory |
| `--sync-carveouts`, `--verify-carveouts` | the decision directory the carve-out registry names (one of the carve-out team directories, `carveouts.TEAM_DIRS`) | the same directory |
| `--sign-decision` (its pre-signing HALT check) | `--output`, else `--project`, else the current directory | — |
| `--wasm-pin-update … --remediation` | `--project`, else the current directory: **the project root, not a team directory** | the same directory |
| collab-watch send and review | the absolute `governance_dir` in the collab-watch config | the same directory |
| vulnscan remediation, publish and server-apply | the `governance_dir` signed into the grant (`vulnscan halts` only: else the config's `governance_dir`) | the same directory (server-apply); HALT only otherwise |

**The governance directory** is what `s10_exempt_gate.governance_team_dir` returns for a team directory. It is
the project's `.github/agents` when that directory exists, is not reached through a symbolic link, stays inside
the project and has decision signing enforced. It is the team directory itself when the project root cannot be
found from the team directory's path, when the team directory is `.github/agents`, or when any of those
conditions fails. When `.github/agents` or its signing switch cannot be read, the gate refuses rather than fall
back.

**One log per directory.** A decision recorded anywhere else, such as a project's own top-level
`references/security-decisions.log.csv` kept by other tooling, binds only the gates above whose `<dir>` can be
the project root. A HALT a gate must honour has to be in a log the gate reads,
in one of the accepted schemas.

## Internal (not covered by SemVer)

The signing and classification internals, and the private lookups these wrap, are listed once, in
`STABILITY.md` ("The security gate's lookups"). `spend_clearance` and the other gate functions listed in
[`cli`](cli.md) keep the status that page gives them.

## See also

- [`cli`](cli.md): the gate's other entry points.
- `STABILITY.md`: what SemVer covers.
