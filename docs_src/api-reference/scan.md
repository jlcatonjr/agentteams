# `scan` — AgentTeamsModule

Proactive security scanner for generated agent files.

Scans `.agent.md` and related files for: absolute paths containing usernames (PII exposure), credential patterns (API keys, tokens, passwords), unresolved auto-placeholders (`{UPPER_SNAKE_CASE}`), and unresolved manual placeholders (`{MANUAL:*}`).

`scan_content()` is content-only (no filesystem coupling), so it doubles as a review-time check: `security.template.md` Rules S-1 and S-8 cite it directly as the preferred way to verify a piece of reviewed content, with the existing manual-pattern bullets retained as a fallback for runtimes that can't execute Python.

## Layout

- **Module:** `agentteams.scan` (importable)
- **CLI:** `python -m agentteams.scan <path>` (a file, a directory tree, or `-` for stdin) — for a runtime with shell/`execute` access but no way to natively `import` and call `scan_content` directly.

> *Source: `agentteams/scan.py`*

---

## Classes

### `ScanFinding`

> *Source: `agentteams/scan.py`*

A single security finding.

**Attributes:**

- `file` (`str`) — Relative path of the file containing the finding.
- `line` (`int`) — Line number (1-based).
- `category` (`str`) — Finding category (e.g., `'PII'`, `'credential'`, `'unresolved-placeholder'`).
- `severity` (`str`) — `'high'`, `'medium'`, or `'low'`.
- `message` (`str`) — Human-readable description of the finding.
- `snippet` (`str`) — The offending line content (truncated).

---

### `ScanReport`

> *Source: `agentteams/scan.py`*

Results of a security scan.

**Attributes:**

- `scanned_files` (`int`) — Total number of files scanned.
- `findings` (`list[ScanFinding]`) — All findings across all files.

**Properties:**

- `has_issues` (`bool`) — `True` if any findings exist.
- `high_count` (`int`) — Count of high-severity findings.
- `medium_count` (`int`) — Count of medium-severity findings.
- `low_count` (`int`) — Count of low-severity findings.
- `verdict` (`str`) — `HALT` / `CONDITIONAL_PASS` / `PASS`, computed from `self.findings` via `verdict_for_findings()`.

---

## Constants

### `HALT`, `CONDITIONAL_PASS`, `PASS`

> *Source: `agentteams/scan.py`*

The three verdict strings `verdict_for_findings()` returns (each defined in the [Security Workflow Glossary](../security-workflow-glossary.md)). Mirror the `HALT` / `CONDITIONAL PASS` / `PASS` verdicts in `security.template.md`'s escalation table — specifically the Credential, PII-path, and Machine-specific-information rows, plus (since 2026-07-31) Rule S-5's literal instruction-override/identity-override patterns and C-1's tier-claim patterns, the scan-derivable subset of that table. `_check_injection()` runs on every scanned line against `_INJECTION_PATTERNS`, `_IDENTITY_OVERRIDE_PATTERNS`, and `_TIER_CLAIM_PATTERNS`, emitting `category="injection"`, `severity="high"` findings — which means a matched injection attempt is mechanized and HALT-triggering, not a judgment call left to the agent. What remains genuinely out of scan-derivable scope: destructive-op confirmation, external-repo writes, scope violations, and S-5's third bullet (a heading that redefines agent identity), which needs judgment rather than pattern matching.

---

## Functions

### `scan_directory(agents_dir, *, expected_agent_names=None)`

> *Source: `agentteams/scan.py`*

Scan all `.agent.md`, `.md`, and `.json` files in `agents_dir` for
security issues.

**Args:**

- `agents_dir` (`Path`) — Path to the `.github/agents/` directory.
- `expected_agent_names` (`set[str] | None`, keyword-only) — *(T3a.2 v4)*
  When provided, `.agent.md` files whose basename is NOT in this
  set are **not** skipped: they are scanned normally, like every
  other file, and additionally flagged as an `"orphan-agent"`
  finding at `medium` severity (non-blocking under
  `verdict_for_findings`, but no longer silent). Orphans were
  skipped entirely until 2026-08-06, which made an injected agent
  file the one class of agent file the scanner never read. Default:
  `None` — no orphan-flagging occurs, but scanning coverage is
  unaffected either way; every `.agent.md` found is always scanned
  regardless of this parameter.

**Walk semantics:**

- The `.agentteams-backups/` subtree is always skipped.
  Point-in-time snapshots faithfully preserve historical
  (already-surfaced) content and should not gate the live scan.
- `_OPERATIONAL_JSON_NAMES` (`build-log.json`,
  `delivery-receipt.json`, `memory-index.json`, `eval-suite.json`,
  `doc-hashes.json`, `security-vulnerability-watch.json`) suppresses the absolute-path PII detector,
  the entropy-based detectors, and unresolved-placeholder
  detection in those files. These are pipeline-controlled
  artefacts that legitimately carry paths, content hashes, and
  indexed copies of documentation. Pattern-based credential
  detection (`sk_live_*`, `xoxb-*`, etc.) still applies. The
  exemption additionally requires the file to reside directly in
  the agents dir's `references/` subdirectory (`_is_operational_json`, carved to the
  integrity-pinned `agentteams/scan_operational.py`). Memory-index shards
  (`memory-index.part-NNNN.json`) take the same exemption only when the sibling shard
  manifest lists them with their current sha256 (see [`memory_index_store`](memory-index-store.md))
  — a basename match alone is not enough. This is a deliberate
  anti-spoofing design point: keying the exemption on basename
  alone would let an agent with write access pre-blind the scanner
  to its own payload just by choosing a matching filename anywhere
  else in the tree.
- Placeholder matches that fall entirely inside an inline-code
  span (`` `…` ``) on the same line are skipped — those are
  documentation prose mentioning placeholder names, not real
  unresolved placeholders.
- `_SECRET_CONTEXT_RE` is word-bounded so prose like "tokenized"
  or "authorize" does not elevate the line into secret-context
  scanning.
- Two public hash forms are not reported by the context-free entropy detector (#460).
  Each exemption covers the exact token only (`check_public_hash_exemption`, in the
  integrity-pinned `agentteams/_scan_public_hashes.py`):
    - the base64 body of a Subresource Integrity item inside an `integrity` value in
      `package-lock.json`, `npm-shrinkwrap.json` or `yarn.lock`. The algorithm must be
      `sha1`, `sha256`, `sha384` or `sha512`, the body length must match its digest, and
      every item in the value must be well formed;
    - the lowercase 40- or 64-hex SHA that ends a `https://github.com/<owner>/<repo>/commit/<sha>` URL.
      The owner and repo segments are still tested on their own.

    Other tokens on the same line are still scanned. Keyword-context lines and pattern
    credentials are unchanged. A secret shaped exactly like one of these hashes, in exactly
    that position, is not reported. Nor is a secret of 23 characters or fewer in a commit
    URL's owner or repo segment, the same length floor the path guard uses.
- The body of a PEM public key is not reported by the context-free entropy detector
  (`public_key_body_spans`, in the integrity-pinned `agentteams/_scan_public_hashes.py`), so a
  verify key committed as `<key-id>.pub.pem` no longer halts a scan. The exemption needs a
  complete `-----BEGIN PUBLIC KEY-----` … `-----END PUBLIC KEY-----` block of one to four body
  lines, each line alone on its line and all with the same prefix (nothing, or one diff `+`,
  `-` or space, then optional indentation). The joined body must be exactly the base64 of an
  Ed25519, X25519, Ed448 or X448 public key, whose encoding is fixed apart from the key bytes.
  It does not depend on the file's path.

    Still reported: RSA and EC public keys (their variable-length fields could carry arbitrary
    text), `RSA PUBLIC KEY` blocks, certificates, OpenSSH `ssh-ed25519 …` lines, a `PRIVATE KEY`
    block, a private key or any other base64 between `PUBLIC KEY` headers, an unterminated block,
    a body line that carries anything else, a file that starts with a byte-order mark, and the
    same body on a keyword-context line. Text placed where the key bytes go in a well-formed
    block is not reported: 43 base64 characters (Ed25519, X25519) or up to 76 (Ed448, X448).

**Returns:** `ScanReport`

---

### `scan_content(content, filename='<string>')`

> *Source: `agentteams/scan.py`*

Scan a string of content for security issues.

**Args:**

- `content` (`str`) — File content to scan.
- `filename` (`str`) — Filename label for findings. Default: `'<string>'`.

**Returns:** `list[ScanFinding]`

---

### `match_injection(line, previous_line='')`

> *Source: `agentteams/scan.py`*

Check one raw line of non-agent text (a fetched page, a retrieved passage) against the S-5
instruction- and identity-override patterns and the C-1 tier claims. It uses the same Unicode
normalisation and two-line window as `scan_content`, but applies no exemptions: neither the YAML
front-matter exemption for identity phrasing nor the code-span exemption for module-owned files.
Used by `agentteams.research.screen.scan_read_content`.

**Args:**

- `line` (`str`) — The raw line to check.
- `previous_line` (`str`) — The raw preceding line, so a phrase split across a line break is still
  caught. Default: `''`.

**Returns:** `str | None` — The message of the first finding, or `None` when no pattern matched.

**Raises:**

- `TypeError` — `line` or `previous_line` is not a `str` (raised by Unicode normalisation).

---

### `print_scan_report(report)`

> *Source: `agentteams/scan.py`*

Print a human-readable scan report to stdout.

**Args:**

- `report` (`ScanReport`) — Result from `scan_directory()`.

---

### `verdict_for_findings(findings)`

> *Source: `agentteams/scan.py`*

Map scan findings to a `HALT` / `CONDITIONAL_PASS` / `PASS` verdict: any `high`-severity finding is `HALT`; any finding at all (with no `high`) is `CONDITIONAL_PASS`; no findings is `PASS`.

**Args:**

- `findings` (`Iterable[ScanFinding]`) — Findings to evaluate — typically `scan_content()`'s return value or a `ScanReport.findings` list.

**Returns:** `str` — One of `HALT`, `CONDITIONAL_PASS`, `PASS`.

## CLI

```bash
# Scan a file, print JSON findings + verdict, exit 1 iff verdict is HALT
python -m agentteams.scan path/to/file.md

# Scan piped content (e.g. a diff) via stdin
git diff | python -m agentteams.scan -
```

A directory argument walks the tree. Symlinks are not followed, and only the root `.git`
object store is pruned; its `config` and `hooks/` are still scanned. Every regular file goes
through `scan_content`, with non-UTF-8 bytes decoded lossily, and the findings are combined
into one verdict. The JSON adds `files_scanned` and `skipped`. Each skipped entry also raises
a medium `scanner-evasion` finding, so a skip can never read as PASS. A path that is neither
a file nor a directory (missing, FIFO, device) is a usage error (exit 2). A single file is also
decoded lossily, so non-UTF-8 content is scanned instead of crashing.

```bash
python -m agentteams.scan .codex/agents/
```

## See Also

- [`session_scan`](session_scan.md) — a sibling review-time utility (repo at-large issue scan) with its own `python -m` entrypoint.
- [`integrity`](integrity.md) — the hash manifest that lists `scan.py` among the enforcement modules it protects.
- [`audit`](audit.md) — the post-generation audit that runs alongside this proactive scan.
- [`redteam`](redteam.md) — the standing constitutional red-team battery this scanner feeds as an enforcement input.
