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
the gate is given. No setting changes that path. The header must contain every column of one of the two accepted
schemas; further columns (the signing columns, `consumed`) are allowed. A log whose header matches neither refuses
every decision. What varies is `<dir>`. Most gates read one directory for both the HALTs and the clearance row. Some
scan several directories for HALTs, and a HALT in any of them blocks unless the table says otherwise.

| Gate (verb or caller) | HALTs are read from | The clearance row is read from |
|---|---|---|
| A render with `--overwrite` (a merging `--update` needs no overwrite clearance), `--update --prune`, `--restore-backup`, `--adopt-orphans` merge, `--adopt-only` where it extends an `agents:` list, `--reconcile-apply` where it widens a grant | the team directory being written (`--output`, else the framework's agents directory under the brief's project path, or under the current directory when the brief names none) | the same directory |
| `--branch-cleanup --apply` | the team directory (`--team-dir`, else the first of `.claude/agents`, `.github/agents` and `.codex/agents` in the project that holds `references/`) | the same directory |
| `--branch-post-merge` | the same team directory | none: it needs a signed `branch-delete` grant from the project's grants log |
| A render's sandbox relaxation (with decision signing enforced; otherwise it prints a notice and reads no log) | the team directory; with no team directory, the project root | the same directory |
| `--install-confined` moving an agent from `wasm` back to `os` (with decision signing enforced) | `--output`, else every framework agents directory in the project that holds `references/build-log.json` | the same directories, each checked on its own |
| `--run-wasm-agent` (with decision signing enforced) | the project's `.agentteams-wasm/agents` | the same directory |
| A render's S-10 cooldown exemption, deprecation and toolchain group | the **surface set**: the governance directory, the team directory, and the project's `.claude/agents`, `.goose/recipes`, `.github/agents`, `.codex/agents`, `.grok/agents`, `.agents/agents`, `.agents` and `.agentteams-wasm/agents`. Without enforced signing, only deprecation reads HALTs | the governance directory (for the group, lineage rows only: its authority is the signed `.agentteams/toolchain-group.json`) |
| `--merge-pr`, `--verify-managed-merge` | the surface set | the governance directory: the merge's PASS row and the lineage rows. Only `--merge-pr` spends the PASS |
| `--verify-dev-merge-authorization`, `--verify-managed-merge-authorization` | the surface set | the governance directory (lineage rows) |
| `--verify-toolchain-group` | the surface set | the governance directory (lineage rows) |
| `--verify-toolchain-pin` | the surface set. A HALT on an exemption only warns; a HALT on the group refuses | the governance directory (lineage rows, only with enforced signing and a group file) |
| `--check-clearance` | `--output` (else the current directory), each generated team directory (`clearance_binding.canonical_team_dirs`) under every git root at or above it, and the `parent_team` named in its `references/agent-privilege.json`. Outside a git repository, `--output` alone, and a declared `parent_team` refuses | `--output`, else the current directory |
| `--sync-carveouts`, `--verify-carveouts`, and the carve-out check after a render | the decision directory the carve-out registry names (one of `carveouts.TEAM_DIRS`). For an entry with a `clearance`, also every directory `--check-clearance` scans | the decision directory |
| `--sign-decision` (its pre-signing HALT check) | `--output`, else `--project`, else the current directory | — |
| `--wasm-pin-update … --remediation` | `--project`, else the current directory: **the project root, not a team directory** | the same directory |
| collab-watch `send`, review (private repositories) and `autosend-activate` | the absolute `governance_dir` in the collab-watch config | the same directory |
| collab-watch `respond` | the config's `governance_dir`; with none set, no log is read | the same directory, only with enforced signing |
| collab-watch autosend publishing | the config's `governance_dir`, which must be the directory in the operator's autosend anchor | the same directory: only the row bound to the registered grant |
| vulnscan remediation, publish and server-apply | the `governance_dir` signed into the grant | the same directory, for server-apply's `remove-path` only |
| `vulnscan halts` (report only) | the `governance_dir` of every active remediation and publish grant, and the config's | — |
| vulnscan known-finding entries | the `governance_dir` signed into the entry | the same directory (the row its `decision_ref` names) |

**The governance directory** is what `s10_exempt_gate.governance_team_dir` returns for a team directory. It is
the project's `.github/agents` when that directory exists, is not reached through a symbolic link, stays inside
the project and has decision signing enforced. It is the team directory itself when the project root cannot be
found from the team directory's path, when the team directory is `.github/agents`, or when any of those
conditions fails. When `.github/agents` or its signing switch cannot be read, neither falls back: a verb refuses, and
a render leaves the relaxation out.

**One log per directory.** A decision recorded anywhere else, such as a project's own top-level
`references/security-decisions.log.csv` kept by other tooling, binds only the gates above whose `<dir>` can be
the project root: `--wasm-pin-update … --remediation`, a sandbox relaxation with no team directory,
`--check-clearance` run there, and collab-watch or vulnscan when their `governance_dir` names it. A HALT a gate must
honour has to be in a log that gate reads. A log in neither accepted schema makes the gates that read it refuse.

**Not a gate.** `--retire-verify-key` also reads the decisions log of its `--team-dir`, but only to collect the
signatures it keeps: it checks no HALT and needs no clearance row.

## Internal (not covered by SemVer)

The signing and classification internals, and the private lookups these wrap, are listed once, in
`STABILITY.md` ("The security gate's lookups"). `spend_clearance` and the other gate functions listed in
[`cli`](cli.md) keep the status that page gives them.

## See also

- [`cli`](cli.md): the gate's other entry points.
- `STABILITY.md`: what SemVer covers.
