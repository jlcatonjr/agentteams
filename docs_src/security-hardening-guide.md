# Security Hardening & Threat Intelligence

Comprehensive vulnerability management integrated into the agent team generation pipeline.

---

## Overview

AgentTeams incorporates live threat intelligence (CVE, CISA KEV, EPSS) into every generation run. This guide explains:

1. **What threat data is collected**
2. **How fail-closed gates protect against stale intelligence**
3. **Waiver system for offline/air-gapped environments**
4. **24-hour auto-refresh and override controls**
5. **Agent-level vulnerability handling**

---

## Threat Intelligence Sources

### Primary Data Feeds

| Source | Data | Update Cadence | Use Case |
|--------|------|---|---|
| **CISA KEV** | Known Exploited Vulnerabilities | Real-time hourly | High-priority exploit risk |
| **NVD** | National Vulnerability Database (CVSS 3.1) | Daily official, real-time via third-party services | Comprehensive CVE coverage, severity scoring |
| **EPSS** | Exploit Prediction Scoring System (0-1 probability) | Daily | Predictive exploit likelihood |

### Static Advisory References

Alongside the network feeds, the generated Source Registry cites static advisory
references (no network fetch): OWASP LLM Top 10, MITRE ATLAS, MITRE CWE, the
[Snyk Vulnerability Database](https://security.snyk.io/), and the
[npm dependency auditing documentation](https://docs.npmjs.com/auditing-package-dependencies-for-security-vulnerabilities).
The last two back the dependency-vetting defaults below.

### Dependency Vetting Defaults (Rule S-10)

Every generated `@security` agent carries three install-time defaults
(`security.template.md`, Rule S-10):

1. **Pre-install vulnerability review** — before any package/module/program
   install, search reliable sources (OSV.dev, Snyk Vulnerability DB, NVD,
   GitHub Advisories, `npm audit` / `pip-audit` / `cargo audit`) for known
   vulnerabilities in the exact name and version being adopted.
2. **Package-release cooldown** — if a release is less than **14 days** old,
   wait before installing it (a configurable default that governs every
   update and installation in every ecosystem — npm, PyPI, crates.io,
   Homebrew, …; npm is the motivating precedent after the recent registry
   supply-chain wave, not the scope). Enforce mechanically where tooling
   allows: `npm install --before=<date>`, pnpm `minimumReleaseAge`,
   uv `--exclude-newer <date>`, Renovate/Dependabot cooldown; check age with
   `npm view <pkg> time` or the PyPI JSON API's `upload_time_iso_8601`; pin
   exact versions with a lockfile. Distro-curated security updates of
   already-installed packages (apt/dnf/apk, DSA/USN/RHSA-backed) are
   remediation, not adoption — neither the cooldown nor the latest-stable rule applies to them
   (third-party repositories, PPAs, and vendor-added sources are not that
   channel).
3. **Latest stable release only** — adopt the newest stable release that has
   cleared the cooldown: no pre-releases (alpha, beta, rc, dev, nightly),
   no yanked or deprecated releases, and no older release when a newer stable
   one is available. Holding a package below its latest stable release needs a
   recorded `@security` clearance that names the reason.

**Security-vulnerability carve-out.** The 14-day cooldown applies unless an update
is required to handle a security vulnerability (operator ruling, 2026-12-02). That
covers a vulnerability the vulnerability scan (`python -m agentteams.vulnscan`,
Rule S-VM) reports, and a published advisory (CVE/GHSA/OSV) that affects the
installed or pinned release, including software the scan does not cover, such as a
CLI binary. The update is *required* inside the window only when no release that
fixes the advisory has cleared the cooldown: when a fixed release older than
14 days exists, adopt that one. Otherwise neither the cooldown nor the latest-stable rule blocks the fix: it
may be adopted inside the 14-day window and need not be the latest stable release
(the smallest fixed release on the installed line is fine). A vulnerability the
scan reports needs no further exception or review; the scan finding is its record.
For a published advisory the scan does not report, the change's `@security`
clearance or decisions-log row must name the advisory id, its source URL and the
affected version range that covers the installed or pinned version, so the
exemption is auditable. A withdrawn or rejected advisory does not qualify. The release must still pass the vulnerability review (no known
vulnerability, no OSV `MAL-*` entry) and the artifact-identity check (Rule S-9),
and the carve-out covers only the affected packages (and the dependencies their fix
pulls in). Anything else in the same change stays under the cooldown and the
latest-stable rule.

### Generated Security Reference Files

When `@security` agent is included, the pipeline generates:

- **`security-vulnerability-watch.reference.md`** — Live snapshot of current high-EPSS/KEV vulnerabilities at generation time
- **`security-{linux,macos,windows}-hardening.reference.md`** — Curated per-OS platform-hardening baselines, each scope-gated to its deployment target
- **`security-infrastructure-layers.reference.md`** — The **deployed-system** companion to the agentic `@security` surface: an eight-layer defense-in-depth model (L0 governance → L7 resilience) for the program, server, or service a project *builds and operates*, with per-layer developments, a consolidated catalog of verified open-source tools (license + control-verb), and a dated currency stamp. Distinct from agent security: the controls are **built by the producing and workstream agents** and **verified by `@technical-validator`**; `@security` reviews against it read-only. Scope-gated in-doc to projects that deploy software.
- **`security.agent.md`** — Hardened instruction set for the `@security` agent including:
  - KEV prioritization rules
  - EPSS-based triage thresholds
  - Compensating-control guidance
  - Cross-repo validation procedures
  - A pointer to the infrastructure-security layer model for service-deploying projects

---

## Fail-Closed Gating

### Freshness Enforcement

Every write-capable operation (render, emit, convert, interop) enforces a **mandatory freshness check**:

```
Is security intelligence ≤24 hours old?
  └─ YES → Proceed
  └─ NO  → BLOCK write unless:
           - Valid signed waiver exists (HMAC-SHA256 verified) AND
           - Waiver not expired (expires_at > current_time) AND
           - AGENTTEAMS_WAIVER_SIGNING_KEY is configured
```

**Complete waiver validation (ALL checks required).** These rules are enforced by
`agentteams/cli/security_gate.py` (`_validate_security_waiver`), which is the
authoritative source for the schema and signature documented below:
1. A waiver record exists in `references/security-waivers.log.csv` with the full
   11-column header (see [Waiver System](#waiver-system)).
2. `action_reviewed` matches the operation — the intel-freshness gate looks for
   `security-intel-freshness`.
3. `conditions_verified` is exactly `verified`.
4. `approver`, `ticket_id`, and `reason_code` are all non-empty.
5. `expires_at` is a valid ISO-8601 timestamp in the future.
6. `max_uses > 0` and `uses < max_uses` (the gate increments `uses` on each spend).
7. `AGENTTEAMS_WAIVER_SIGNING_KEY` is configured and the HMAC-SHA256 signature is
   valid (payload below); the stored signature is compared case-insensitively.
8. At the destructive-action gate only: once a HALT on the action has been retracted,
   the waiver carries a `decisions_tip` anchor placing it after the retraction
   (see [Waiver System](#waiver-system)).

If **ANY** check fails → block the write and return a detailed error.

The 24-hour window is automated:
- First generation run fetches live data and records timestamp
- All subsequent operations within 24h use cached snapshot
- After 24h: automated refresh triggered before any write

### Why Fail-Closed?

Agent files are executable instructions. If threat intelligence is stale:
- Security misclassifications in instructions become embodied in deployed agents
- Patching delays compound across all generated teams
- Regeneration happens frequently (updates, team creation), so stale data carries high risk

→ **Fail-closed design ensures agents always have current vulnerability context.**

---

## Waiver System

### When Waivers Apply

Valid scenarios for signed waivers:

1. **Air-gapped environments** — No network access; CI runs offline with approved snapshot
2. **Network outages** — Temporary unavailability of threat feed services
3. **Rate limiting** — Transient service unavailability (fallback to cache)
4. **Policy exception** — Explicit business decision to accept stale data for bounded time

### Signing-key custody

**The key is the trust anchor for every waiver, so where it lives decides what a waiver is
worth.** This is the one control in the system that a stronger algorithm cannot improve.

A 2026-08-06 red-team probe (A9) minted a fully valid waiver — `approver=attacker`,
`ticket_id=NONE` — simply by setting `AGENTTEAMS_WAIVER_SIGNING_KEY` to a value of its
choosing. The HMAC verified correctly, because the process that *validates* a waiver reads the
key from the same environment the process that *runs an agent* does. That is not a defect in
the signature scheme; it is a statement about custody.

**Do:**

- Keep the key in its key file, `~/.config/agentteams/keys/<kind>-hmac.key` (mode 600), where kind is
  `waiver`, `decision`, `grant` or `management`, then record its fingerprint with
  `agentteams --record-hmac-fingerprint <kind>`. With the variable unset, agentteams reads the file only if
  its fingerprint matches the one recorded in `~/.config/agentteams/verify-keys/`, so a planted or
  replaced key file is refused. Every emitted sandbox read-denies `keys/`, no sandbox write root can
  reach either directory, and on macOS the Claude block and goose profile also write-deny both, so a
  sandboxed command fails closed instead of inheriting the key. The file is refused when it is a symlink, sits behind a symlinked `keys/`, is
  readable by group or others, or would be read by an install an agent could edit (a checkout or an
  agent-writable root; see "Signing from a trusted install" in `SECURITY.md`). Otherwise hold it in an
  OS keychain and inject it only into the one command that needs it
  (`AGENTTEAMS_WAIVER_SIGNING_KEY=$(security find-generic-password …) agentteams …`). A set variable
  always wins, and agentteams warns when the key file exists too.
- Keep it out of any environment an agent can read. An agent with `Bash` can read `env`.
- Make it strong: at least 32 bytes of random, e.g.
  `python -c 'import secrets; print(secrets.token_hex(32))'`. Since rc.12 signing and verifying
  both refuse a key under 32 bytes, a placeholder (`...`, `changeme`, `secret`, …), or one
  repeated character, so a waiver signed with such a key no longer verifies; re-sign it.
- Rotate it when an operator with access leaves, and re-sign outstanding waivers.
- Maintain `references/security-approvers.txt` — one approver per line, `#` comments allowed.
  Since 2026-08-06 the gate validates a waiver's `approver` against this roster, so the field
  names someone real rather than being decorative.

**Do not:**

- Export it in a shell profile, a `.env` file, or CI configuration visible to the build that
  runs agents.
- Commit it. It is a credential; Rule S-1 applies.

**Threat-model honesty.** None of this defends against an attacker who already owns the
workstation — at that tier the key is theirs whatever the roster says. What custody buys is that
a *prompt-injected agent inside a normal session* cannot mint its own waiver, which is the tier
the constitution actually claims to defend.

### Waiver Lifecycle

**Prerequisites:**
- The waiver HMAC-SHA256 key: `AGENTTEAMS_WAIVER_SIGNING_KEY`, or `~/.config/agentteams/keys/waiver-hmac.key` with its
  fingerprint recorded (`agentteams --record-hmac-fingerprint waiver`) — see custody above.
- A signed record in `references/security-waivers.log.csv`.
- The `approver` value present in `references/security-approvers.txt`, when that roster exists.

**Schema (authoritative source: `agentteams/cli/security_gate.py`).** The log is a CSV
with **11 columns** — do not hand-copy a subset; the gate rejects any other header:

```csv
timestamp,waiver_id,action_reviewed,expires_at,max_uses,uses,approver,ticket_id,reason_code,conditions_verified,signature
2026-05-10T15:30:00Z,waiver-freshness-001,security-intel-freshness,2026-05-11T15:30:00Z,1,0,security-lead@org,SEC-1238,maintenance,verified,<hex-signature>
```

- `action_reviewed` — the gated action; the intel-freshness gate looks for `security-intel-freshness`.
- `max_uses` / `uses` — the gate consumes one use per spend (requires `uses < max_uses`).
- `conditions_verified` — must be exactly `verified`.
- `signature` — lowercase hex HMAC-SHA256 over the payload below.

**HMAC payload.** The signature signs **9 pipe-joined fields**, excluding `timestamp`
and `signature`, in this exact order:

```
waiver_id|action_reviewed|expires_at|max_uses|uses|approver|ticket_id|reason_code|conditions_verified
```

**Optional anchor (`decisions_tip`).** A twelfth column, `decisions_tip`, holds the chain digest of the decisions
log's last row when the waiver is issued. When it is non-empty it is signed too, appended to the payload above as
`|decisions_tip=<digest>`; a waiver that leaves it empty (or a log without the column) keeps the 9-field payload, so
existing waivers still verify.

**After a HALT is retracted, a waiver needs the anchor.** Once the decisions log holds an accepted `HALT-RETRACTED`
row for a HALT that blocked an action (on the action itself, a family it belongs to, or a `derives_from` ancestor),
the gate accepts a waiver for that action only when its `decisions_tip` names exactly one row of a chained decisions
log (one with a `prev_digest` column), that row is not inside a legacy unchained prefix, and no such retraction comes
after it. **An unanchored waiver stops working for an action once a HALT on it has been retracted**: issue a new,
anchored one after the retraction. One case needs a decision row instead: when the HALT was recorded on exactly the action's id and
is the newest row matching it, the gate refuses every waiver, anchored or not, until a new decision row (a PASS)
is recorded for the action after the retraction. Gates that check further ids (`--merge-pr` checks its merge
families) apply the anchor rule to retractions on those ids too. A waiver for an action with no retraction works as before, anchored or not. The
gate checks an open HALT first, as always, and no waiver passes one. `--verify-waivers` checks each waiver's own
fields and signature; whether it needs an anchor is decided by the gate, so check the action with
`check_clearance` (it reads and spends nothing).

### Creating and verifying waivers

> **No `--create-waiver` command exists.** Minting a waiver mints the security gate's
> escape credential, so it is intentionally a manual, key-holder-owned step (a
> maintainer-owned `--create-waiver` may be added later). The snippet below is
> **reproducible by a careful key-holder, but it is a brittle stopgap** — keep the
> signing key offline and prefer refreshing live intel where possible.

**Mint a signed waiver (Python — mirrors `security_gate.py` exactly):**
```python
import hashlib, hmac

from agentteams.cli.signed_ledger import load_hmac_key   # the variable, else the fingerprint-pinned key file

key = load_hmac_key("AGENTTEAMS_WAIVER_SIGNING_KEY").encode("utf-8")
assert key, "no waiver key: set AGENTTEAMS_WAIVER_SIGNING_KEY or record the key file's fingerprint"
row = {
    "timestamp": "2026-05-10T15:30:00Z",
    "waiver_id": "waiver-freshness-001",
    "action_reviewed": "security-intel-freshness",
    "expires_at": "2026-05-11T15:30:00Z",
    "max_uses": "1",
    "uses": "0",                       # newly minted waivers start unspent
    "approver": "security-lead@org",
    "ticket_id": "SEC-1238",
    "reason_code": "maintenance",
    "conditions_verified": "verified",
}
fields = ["waiver_id", "action_reviewed", "expires_at", "max_uses", "uses",
          "approver", "ticket_id", "reason_code", "conditions_verified"]
payload = "|".join(row[f] for f in fields)               # 9 fields, pipe-joined
row["signature"] = hmac.new(key, payload.encode("utf-8"), hashlib.sha256).hexdigest()

header = ["timestamp", *fields, "signature"]             # 11-column order
print(",".join(header))
print(",".join(row[c] for c in header))                  # append this row to the log
```

**Mint an anchored waiver** (needed for an action whose HALT has been retracted; issue it after the retraction is in
the decisions log). Add a `decisions_tip` column to the waiver log's header first if it lacks one (existing rows leave
the cell empty), then:
```python
import csv

from agentteams.cli.decision_chain import chain_tip

team_log = ".claude/agents/references/security-decisions.log.csv"   # the team dir's decisions log
with open(team_log, encoding="utf-8", newline="") as fh:
    reader = csv.DictReader(fh)
    decisions = list(reader)
row["decisions_tip"] = chain_tip(decisions, reader.fieldnames, signing_active=True)   # digest of the last row
payload = "|".join(row[f] for f in fields) + "|decisions_tip=" + row["decisions_tip"]
row["signature"] = hmac.new(key, payload.encode("utf-8"), hashlib.sha256).hexdigest()

header = ["timestamp", *fields, "decisions_tip", "signature"]   # 12-column order
print(",".join(row[c] for c in header))                          # append this row to the log
```
`chain_tip` refuses a decisions log whose chain is broken. The anchor is the log's state at issue time, so a waiver
minted before the retraction cannot be moved after it without re-signing.

**Verify existing waivers (read-only; never consumes a use):**
```bash
# the key the waivers were signed with: at least 32 bytes of random, never a placeholder.
# First-time setup, into the key file agentteams reads when the variable is unset:
#   (umask 077; python3 -c 'import secrets; print(secrets.token_hex(32))' > ~/.config/agentteams/keys/waiver-hmac.key)
#   agentteams --record-hmac-fingerprint waiver      # from a trusted install; prints the fingerprint, not the key
# Moving a Keychain key there (it leaves the Keychain's access control for a mode-600 file):
#   (umask 077; security find-generic-password -s agentteams-waiver -w > ~/.config/agentteams/keys/waiver-hmac.key)
#   agentteams --record-hmac-fingerprint waiver
agentteams --verify-waivers --output /path/to/project
#   [OK ] waiver-freshness-001 (action=security-intel-freshness)
#   1 waiver(s): 1 valid, 0 invalid.
```
`--verify-waivers` reports the signature, expiry, use-limit, and condition status of
every waiver **without minting or consuming one** (exit non-zero if any is invalid).
Without `AGENTTEAMS_WAIVER_SIGNING_KEY` or its key file, rows are reported invalid (unverifiable)
rather than silently skipped.

---

## CLI Flags for Security Control

### Fetch Control

**`--security-offline`**
- Use cached snapshot only; no network fetch
- Useful in CI without internet or for reproducibility
- Blocked if cache is stale and no valid waiver exists

**`--security-no-nvd`**
- Skip NVD CVSS enrichment (saves ~7 seconds per CVE)
- CISA KEV and EPSS data still fetched
- Reduces data volume in air-gapped scenarios

### Data Volume Control

**`--security-max-items N`** (default: 15)
- Include only top N vulnerabilities by EPSS/KEV priority
- Keeps generated files compact
- Example: `--security-max-items 5` for minimal security reference

### Offline Mode

**`--security-offline --security-max-items 10`**
- Combined: minimal data volume + no network
- Useful for reproducible builds in CI with locked threat snapshot

---

## Agent-Level Vulnerability Handling

### `@security` Agent

The security agent receives live vulnerability context in its instructions:

**Input:** `security.agent.md` (generated from live threat feed)
- Current KEV list with exploit indicators
- High-EPSS vulnerabilities needing immediate attention
- Compensating-control guidance for delayed patches

**Responsibilities:**
1. Clear destructive operations (high-risk writes, external repos)
2. Assess credential exposure in generated files
3. Validate freshness of threat intelligence before closure decisions
4. Enforce cross-repo coordination security rules

### `@code-hygiene` Agent

Performs static security checks:
- Unresolved `{MANUAL:*}` placeholders (may contain credentials)
- Absolute filesystem paths containing usernames (PII risk)
- API keys or tokens embedded in templates

---

## 24-Hour Auto-Refresh

### Mechanism

| Event | Behavior |
|-------|----------|
| First generation in 24h window | Fetch live data, cache locally, record timestamp |
| Subsequent operations within 24h | Use cached data |
| Operation after 24h elapsed | Auto-fetch live data before proceeding |
| Fetch fails with valid waiver | Allow operation with `WAIVER` status logged |
| Fetch fails without waiver | **BLOCK** operation, return error |

### Controlling Refresh

**Force refresh (ignore cache):**
```bash
agentteams --description brief.json --update
# Fetches live data even if cache is recent
```

**Force offline (use cache, don't fetch):**
```bash
agentteams --description brief.json --security-offline
# Uses existing cache; blocks if stale without waiver
```

**Check freshness without writing:**
```bash
agentteams --description brief.json --check
# Read-only: validates freshness, reports status, exits without changes
```

---

## Security Scan

**`--scan-security`** flag performs post-generation security checks on all agent files:

1. **PII detection** — Absolute paths containing usernames
2. **Credential patterns** — API keys, tokens, passwords (regex)
3. **Unresolved placeholders** — `{MANUAL:*}` and `{UPPER_SNAKE_CASE}` left unfilled
4. **Artifact validation** — JSON schemas for output files

Exit code 1 if issues found; use `--auto-correct` to attempt repairs (requires `--post-audit`).

---

## Post-Quantum Readiness

> **Status.** This is operator guidance only. agentteams' asymmetric governance signatures (decisions, grants, authorizations) are
> still Ed25519. Only the optional encryption of coordination messages uses post-quantum algorithms today. Moving the
> governance signatures to ML-DSA is a separate design, `references/pqc-crypto-agility-design.md` in the repository (see also *What agentteams signs* below), and a report-only crypto-posture check is
> planned for a later release. Curve and algorithm deny-lists are **pending the primary NSA advisory**: this page
> fixes none, and cites CNSA 2.0 from CNSA 2.0 itself.

A large quantum computer would break the public-key algorithms in use today (RSA, elliptic-curve Diffie-Hellman,
ECDSA, EdDSA). Two risks follow, and they need different fixes:

- **Harvest now, decrypt later.** Traffic recorded today can be decrypted once such a machine exists. Hybrid key
  exchange fixes this, and it can be turned on now for SSH and TLS.
- **Forged signatures.** Asymmetric signatures, including agentteams' signed decisions, grants and release tags, could
  be forged later. Post-quantum signatures (ML-DSA) and a planned key rollover fix this.

### SSH: prefer hybrid key exchange

First check which hybrid algorithms your client knows. **List only names this prints.** An older client can
reject a name it does not know, and then every `ssh` connection fails. `mlkem768x25519-sha256` needs OpenSSH 9.9 or
later.

```bash
ssh -Q kex | grep -E 'mlkem|sntrup'                 # what this client supports
```

Then put them first in the client's `~/.ssh/config`. The `^` prefix places them ahead of the built-in default list
instead of replacing it. With a client that knows all three:

```
Host *
    KexAlgorithms ^mlkem768x25519-sha256,sntrup761x25519-sha512,sntrup761x25519-sha512@openssh.com
```

Check the result:

```bash
ssh -G example-host | grep -i '^kexalgorithms'      # the effective list for one host
ssh -v example-host true 2>&1 | grep 'kex: algorithm'   # what was negotiated
```

A server negotiates a hybrid algorithm only if its own `KexAlgorithms` allows one. A server whose list leaves out
`mlkem…` and `sntrup…` falls back to classical `curve25519-sha256`. On a server you run, add the same algorithms to
`sshd_config`'s `KexAlgorithms`. Some platform SSH clients ship a configuration that prefers classical curves, so
check the effective list (`ssh -G`) rather than the documentation.

### TLS: hybrid key exchange (X25519MLKEM768)

- **Servers you run:** the TLS library must support ML-KEM; an older OpenSSL offers X25519 only. With a library that
  supports it, offer the hybrid group first. For nginx, for example: `ssl_ecdh_curve X25519MLKEM768:X25519;`.
- **Managed load balancers and CDNs:** choose the provider's post-quantum TLS policy where one exists. Report a
  classical-only policy as a finding.
- **Checking an endpoint:**

  ```bash
  openssl s_client -connect example.com:443 -groups X25519MLKEM768 </dev/null 2>&1 | grep -iE 'group|Negotiated|Temp Key'
  ```

  This needs OpenSSL 3.5 or later **on your machine**. An "unknown group" error comes from your client, not the
  endpoint. With a capable client, a refused handshake or a classical group means the endpoint offers no hybrid key
  exchange.

Hybrid key exchange does not fix a weak TLS minimum version or unencrypted connections that are still allowed. Fix
those first: they are classical weaknesses today, not post-quantum ones.

### What agentteams signs, and what is unaffected

| Mechanism | Algorithm | Quantum exposure |
|---|---|---|
| Operator decisions, grants, authorizations and other asymmetric signatures | Ed25519 | **Exposed.** A future attacker could forge them. Planned: ML-DSA-87 (CNSA 2.0), a hybrid Ed25519+ML-DSA-87 phase, and a key rollover that keeps existing signatures valid through the retirement snapshot. |
| Waivers, management directives, HMAC decision rows and non-widening HMAC grants | HMAC-SHA-256, keys of at least 32 bytes (`MIN_HMAC_KEY_BYTES`) | Not affected in practice. Symmetric keys of this size keep an adequate margin. |
| Hash chains and digests | SHA-256 | Not affected in practice. |
| Release tags | SSH-signed `git tag` | Exposed like any signature. Moves when OpenSSH and git support a post-quantum signature key. |
| Coordination messages and handoffs (`agentteams.coord`), when encryption is turned on | ML-KEM-768 with X25519, or ML-KEM-1024; AES-256-GCM or ChaCha20-Poly1305; ML-DSA-87 sender signatures in `required` mode | Post-quantum when used. **Off by default: messages are then plain text.** See *Encrypting coordination messages* below. |

The `[signing]` extra's `cryptography` release already provides ML-DSA, so moving the governance signatures needs no new
dependency.
The planned design makes post-quantum signing the default. A team can keep classical Ed25519 only through an
explicit opt-out: scoped to a repository or one use, recorded with its reason and an expiry, and reported.

"Not affected in practice" means adequate against known quantum attacks. It does not mean CNSA 2.0 conformance: CNSA
2.0 specifies SHA-384 or stronger and ML-KEM-1024, while the hybrid SSH and TLS options above, and the default for
coordination messages, use ML-KEM-768.

Until the design ships, keep the Ed25519 private keys offline and in the operator's custody, never where an agent
session can read them.

#### Encrypting coordination messages

Encryption needs the `agentteams[encryption]` extra, a key set for each team (`generate_team_keys`), and an
`encryption` argument on each Python API call that sets a `mode` and turns on the channel: `encrypt_bus`,
`encrypt_events` or `encrypt_handoff_body`. The `agentteams.coord` command line and the MCP server do not pass one, so
messages sent through them are plain text.

Use `mode: required`. In `optional` mode a missing key or library stores the message as plain text without an error,
and messages are not signed. Routing fields such as the sender and recipient are never encrypted. See
[`coord`](api-reference/coord.md).

### Key rotation (outline)

This applies once the design ships: agentteams does not yet accept an ML-DSA key as a governance verify key. (The
ML-DSA keys that `agentteams.coord` uses for sender signatures are separate and are not affected.) The design review
(`references/pqc-crypto-agility-design.md`) is authoritative. The outline:

1. Generate the new key offline and record its fingerprint.
2. Commit its `.pub.pem` to the team's `references/authorized-verify-keys/` and merge it to the default branch. Since
   1.5.6, merge authorizations and toolchain groups signed with a key are refused until that key is on the default
   branch. This is an operator edit, not a signed authorization. If you use the user-level store,
   `~/.config/agentteams/verify-keys/`, put the new `.pub.pem` there too, before step 5.
3. Accept both keys for a stated window.
4. Make sure every document that must stay valid is covered. `--retire-verify-key` snapshots the signatures in the
   decisions log, the capability-grants log, the carve-out registry, the toolchain group and the dev-merge
   authorization automatically. `--retire-include` adds further files of those five kinds only. The managed-merge
   authorization, MCP direct grants and vulnscan records (grants, known entries, publish grants, escalations) cannot be
   included: re-sign any you still need under the new key, or they stop verifying. HALT rows need nothing: a HALT binds
   whether or not it is signed.
5. Review every signature the snapshot lists. If the old key may be compromised and you do not recognise one, stop and
   revoke the key instead. Otherwise retire it with `--retire-verify-key`, signing the retirement record **with the new
   key**.
6. Commit and merge the retirement record, and **keep the old `.pub.pem` beside it**. A checkout without the record
   still trusts the old key in full, and a record without its key file does not retire the key.
7. Repeat in every other repository whose store holds the old key. A record covers one project only.

Since 1.5.3 the command also copies the record to the user-level store when that store holds the old key. If the new
`.pub.pem` is missing there, the copy fails (exit 1): this project then refuses the old key, but a run outside any
project still trusts it. Keep the old `.pub.pem` there as well, because a record without its key file makes every
verification from that store fail. For a key retired before 1.5.3, put both public keys in the user-level store and run
`--retire-verify-key OLD --key-id NEW --team-dir DIR` again: it copies the record without signing.

The full procedure is in `references/authorized-verify-keys/README.md` ("Retiring a key"), and the options are in the
[CLI reference](cli-reference.md).

### Vendor-owned roots

Keys and roots of trust held by a vendor are tracked, not fixed here. Examples are identity-provider token signing
(for example RS256), cloud key-management key specs and TLS policies, source-host account and signing keys, CI OIDC
tokens, and firmware or secure-boot roots. Record each vendor's stated post-quantum readiness and revisit it.

---

## Governance Integration

### Constitutional Rules

*(These are Constitutional Rules #1 and #11 from the Orchestrator; see the orchestrator template for the complete set of 12 immutable rules.)*

**Rule #1 — Security Before Destructive Operations**
- File deletions, bulk edits (≥3 files), external repo writes all require `@security` clearance before proceeding

**Rule #11 — Cross-Repository Writes**
- Any modification outside `src/` requires `@repo-liaison` assessment + `@security` clearance

### Security Decisions Log

`references/security-decisions.log.csv` records all security gate clearances:

```csv
operation_id,timestamp,operation_type,decision,conditions,conditions_verified,notes
op-2026-05-10-001,2026-05-10T14:30:00Z,cross-repo-write,CONDITIONAL_PASS,"waiver-expires-2026-05-11, approval-from-security-lead",pending,"Cross-repo: example-collector, scope: 5 files, approver: @security"
```

**Workflow:**
1. Dangerous operation requested (cross-repo write, destructive mutation clearance)
2. `@security` routes through threat intelligence, approval chain
3. Decision logged with conditions
4. Conditions verified before execution
5. Decision audit-able via `conflict-auditor`

**Each use is recorded, and each decision row appears once.** When the gate spends a clearance it sets the row's
`consumed` cell and appends a `USED` row naming that clearance. Every gate refuses a log in which a signed PASS or
CONDITIONAL PASS row appears twice (the same signed payload and signature), and the refusal names both rows and their
file lines.

**Upgrade note.** A signed log without a `prev_digest` column whose rows carry date-only stamps can hold the same PASS
recorded twice on one day; those two rows are identical, so after the upgrade every gate refuses the log. To recover,
the **operator** removes one copy by hand, outside any agent session; an agent must not edit the decisions log. If
either copy has a value in its `consumed` cell, keep that copy and remove the other: a clearance spent before the
upgrade has no other record of its use, and removing the spent copy would make it usable again. Otherwise remove the
later copy.
Commit the log first, so the removal shows as a one-row diff; record the reason the way your team records any manual
edit to the log (the gate cannot clear the edit while it refuses the log); then confirm with
`agentteams --verify-integrity`. The two copies carry the same decision, so none is lost, but on a chained log
removing a row can break a link, which `--verify-integrity` reports. To record the same decision twice on purpose,
give the second row a distinct timestamp, such as a full ISO-8601 time.

### Constitutional Rules

**Rule #1 — Security Before Destructive Operations**
- File deletions, bulk edits (≥3 files), external repo writes all require `@security` clearance

**Rule #11 — Cross-Repository Writes**
- Any modification outside `src/` requires `@repo-liaison` assessment + `@security` clearance

---

## Troubleshooting

### "Security gate blocked: stale or unavailable"

**Cause:** Intelligence is >24h old and no valid waiver exists

**Solutions:**
1. **Retry with network:** `agentteams --description brief.json --update` (forces fresh fetch)
2. **Use offline mode:** `agentteams --description brief.json --security-offline` (uses cache; only if cache exists)
3. **Create waiver:** Add signed record to `references/security-waivers.log.csv` (see Waiver System above)

### "Unresolved placeholder: {MANUAL:...}"

**Cause:** Security reference file generated with unfilled manual placeholder

**Solution:** Run `--scan-security` to identify, then fill in `SETUP-REQUIRED.md` or project description

### "EPSS data unavailable"

**Cause:** Transient service issue or rate limiting

**Solution:**
1. Retry in 5 minutes (third-party services may recover)
2. Use `--security-no-nvd` to skip NVD and proceed with CISA KEV + EPSS only
3. Use `--security-offline` if cache is recent enough

---

## Best Practices

1. **Pin threat snapshots in CI** — Use `--check` in read-only CI jobs to verify freshness without writing
2. **Rotate signing keys** — Change `AGENTTEAMS_WAIVER_SIGNING_KEY` quarterly
3. **Audit waivers** — Review `references/security-waivers.log.csv` during security reviews
4. **Monitor EPSS trends** — Generated `security.agent.md` shows exploit likelihood; escalate high values
5. **Document exceptions** — Use `notes` column in `security-decisions.log.csv` to explain policy overrides
6. **Vet before install** — Search OSV.dev / Snyk DB / NVD / `npm audit` for known vulnerabilities in the exact name@version before any install (Rule S-10)
7. **Respect the release cooldown and take the latest stable release** — Adopt package releases only after 14 days, and only the latest stable one; a fix required to handle a security vulnerability (scan-reported, or a published advisory (CVE/GHSA/OSV) affecting the installed release) is exempt from both (Rule S-10)

---

## References

- **CLI Flags:** `docs_src/cli-reference.md` → Security Intelligence Options
- **Security Agent Template:** `agentteams/templates/universal/security.template.md`
- **Threat Intelligence Module:** `agentteams/security_refs.py`
- **Audit & Scan Modules:** `agentteams/audit.py`, `agentteams/scan.py`
- **Snyk Vulnerability Database:** https://security.snyk.io/
- **npm Dependency Auditing:** https://docs.npmjs.com/auditing-package-dependencies-for-security-vulnerabilities
