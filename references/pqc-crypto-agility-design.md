# Design review: signature crypto-agility (Ed25519 → ML-DSA-87)

**Status:** design review, not implemented. Implementation is planned for a later release, after
`@security`, `@adversarial` and `@code-hygiene` have reviewed this document.
**Raised by:** a consumer management repository's post-quantum readiness request (2026-12-03).
**Evidence:** `origin/dev` 464309c7 (2026-12-03); file:line references are to that tree. Check them against current
code before implementing.

**Changes since that tree (checked 2026-12-16):**
- The user-level key store now has one loader, `agentteams/user_verify_keys.py`, which applies key retirement
  (1.5.3). That settles the retirement half of Q4. Binding the algorithm to the key (D1) is still open in both
  stores.
- `agentteams/_coord_crypto.py` ships ML-KEM encryption and ML-DSA-87 sender signatures for coordination messages. It
  has its own keyring and does not go through `signed_ledger`, so this design does not cover it.
- The dev-merge and managed-merge authorizations and the toolchain group, with the verify keys they name, count only
  when identical on the default branch (`agentteams/cli/trust_root_base.py`, 1.5.6). Decision rows, grants, carve-outs
  and retirement records still use the working copy's keys. An added ML-DSA verify key (D6) has to meet the same rule.

**Corrections to the text below (checked 2026-12-16):**
- The integrity manifest does not pin verify keys, so "re-pins integrity" (§2, D6) does not anchor an added key, and Q9
  starts from a wrong premise. The anchor is the operator's merged commit, plus the default-branch check above for the
  files it covers. An implementation has to decide whether that is enough.
- `--retire-include` accepts only the five kinds of document that are collected automatically (D7). The managed-merge
  authorization therefore also needs re-signing.
- In §2 and Q4, the separate user-store loaders no longer exist. Only Q4's algorithm rule remains open.

## 1. Goal and non-goals

**Goal.** Every asymmetric signature agentteams makes or verifies can use ML-DSA-87 (CNSA 2.0), alone or in a hybrid
with Ed25519. The operator can move from Ed25519 to ML-DSA-87 without a flag day and without losing the authority of
records already signed.

**Non-goals.**
- HMAC (waivers, management directives, HMAC decision rows). HMAC-SHA-256 with keys of at least 32 bytes is not
  materially weakened (`signed_ledger.MIN_HMAC_KEY_BYTES`, :49).
- Git tag signatures (`toolchain_group.verify_tag_pin`, :549-578). They use `git tag -v` with SSH keys, outside
  `signed_ledger`, so they move only when git and OpenSSH support a post-quantum signature key. Tracked separately.
- A crypto-posture check. That is a separate, later item.
- Any curve deny-list. Pending the primary NSA advisory.

## 2. What exists today

- **One primitive module.** `cli/signed_ledger.py` holds `ed25519_sign` (:406), `ed25519_verify` (:435) and
  `verify_by_scheme` (:471). Its schemes are `hmac` and `ed25519` (:348-349), and any other scheme raises (:510).
  The signed payload, `canonical_payload(fields)` (:31), does not depend on the scheme.
- **Callers bypass the dispatch.** Only `decision_log.py:624`, `grants.py:270` and `mcp_direct_grants.py:199` call
  `verify_by_scheme`. About 15 sites call `ed25519_sign`/`ed25519_verify` directly (`signed_authorization`,
  `toolchain_group`, `carveouts`, `carveout_commands`, `key_retirement`, `key_retirement_verb`, `operator_signing`,
  `grants`, and `vulnscan/{grant,known,publish,escalations}`).
- **"Sufficient" is spelled `ed25519`.** `decision_log._assert_ed25519_sufficient` (:588-640), plus literal
  comparisons in `gates_only.py:118`, `exception_registry.py:569`, `sandbox_relaxation_gate.py:627`,
  `toolchain_group.py:327`, `grants.py:342,633` and `key_retirement_verb.py:63`.
- **Fixed-width checks.** Four regexes require a 128-hex (64-byte) signature: `key_retirement.py:67`,
  `signed_authorization.py:68`, `toolchain_group.py:177` and `vulnscan/known.py:583`. An ML-DSA-87 signature is 4,627
  bytes (9,254 hex characters).
- **Where the algorithm is recorded.** The decision log (`sig_scheme`), grants (`GRANT_SCHEME_COLUMNS`) and the
  carve-out registry (`signature.scheme`) record it. JSON authorizations, toolchain groups, retirement records, MCP
  direct grants and vulnscan records do not.
- **Key stores.** The team store is `references/authorized-verify-keys/<key_id>.pub.pem`
  (`decision_log._load_verify_key`, :549-581). The user store is `~/.config/agentteams/verify-keys/`
  (`frameworks/_signing_key_paths.py:22`); MCP grants and vulnscan use it. Every key present verifies, so several
  keys already work at once.
- **Adding a key.** There is no verb: the operator commits a `.pub.pem` and re-pins integrity. Rule 15(c) refuses any
  signed authorization that targets the verify-key store (`effect_classifier.non_eligibility_reason`, :429-470;
  `governance_targets.py:34,39,100`).
- **Retiring a key.** `--retire-verify-key OLD` (`key_retirement_verb.py:264`) writes `<key_id>.retired.json`, signed
  by a *different* key (`key_retirement.py:147`). After that, OLD verifies only the signatures enumerated in that
  snapshot (`key_retirement.py:401-432`).
- **Library.** The `[signing]` extra pins `cryptography==50.0.2`, which provides `MLDSA87PrivateKey`/`PublicKey`.
  Sign and verify were tested in the pinned signer install (OpenSSL 4.0.3). No new dependency is needed.

## 3. Design

### D1. The algorithm is bound to the key, not trusted from the record
A verifier takes the algorithm from the verify key's own PEM type (Ed25519 or ML-DSA-87), never only from a
`sig_scheme` cell or field. Where a record does declare a scheme, it must equal the key's. A mismatch refuses.
- This closes algorithm confusion and downgrade: a record cannot claim a weaker scheme than its key.
- **A hybrid pair's halves are not keys on their own.** If the Ed25519 half of a hybrid pair also sits in a store as a
  standalone `.pub.pem`, it would verify alone. The loader refuses that reuse by comparing key bytes, as
  `key_retirement.material` already does.
- Records that carry no scheme field need no format change.

### D2. One registry in `signed_ledger`
- Replace the two-way branch with a scheme registry: `hmac`, `ed25519`, `ml-dsa-87` and `ed25519+ml-dsa-87`.
- Each entry gives the sign and verify functions, the signature length and the key type.
- Route every direct `ed25519_*` caller through `sign_by_scheme` and `verify_by_scheme`.
- Keep `ed25519_sign` and `ed25519_verify` as thin wrappers for one release, for importers.

### D3. Hybrid means both signatures, and both must verify
- `ed25519+ml-dsa-87` is the Ed25519 signature and the ML-DSA-87 signature over the same `canonical_payload`.
- The verify key is a pair, one key id naming two PEM files (`<key_id>.pub.pem` and `<key_id>.mldsa.pub.pem`), or a
  single bundle file. Open question Q2.
- Verification succeeds only if **both** verify. An OR would let a quantum forger use the Ed25519 half alone.
- The ML-DSA signature uses the context string `ed25519+ml-dsa-87`, so it covers the scheme id. Each part must be
  exactly its expected length.
- Encoding is the two hex strings joined by `.`: 9,383 characters for the hybrid. Q3 covers base64 to roughly halve
  the size.

### D4. Post-quantum by default, classical only by recorded opt-out
`_assert_ed25519_sufficient` and the seven literal checks become `asymmetric_sufficient(scheme, policy, scope)`.

**Default ON.** Every post-quantum or hybrid feature is optional but on by default:
- signing produces `ed25519+ml-dsa-87` once the team has an enrolled ML-DSA key;
- once the dual-signature window (D6) closes, a new authorizing signature must be hybrid or ML-DSA.

**Opt-out to classical is explicit, scoped and recorded.** A team may keep Ed25519 for a stated scope (a repository,
or one use such as a kind of record) when the protected data's useful life makes classical signing acceptable. For
example, an authorization that expires before a quantum forgery is plausible.
- **Shape.** Each opt-out is an entry naming its scope, its reason (required, at least a sentence) and an expiry.
  There is no global "classical" switch and no silent default.
- **Limits.** The expiry is required and capped (for example 12 months ahead). The scope must be a concrete
  repository or record kind: no wildcard, no "all", no empty value. An unknown scope refuses.
- **Classification.** Opting out relaxes a constraint, so it is handled as constraint-relaxing under Rule 15:
  - it is derived from its effect;
  - it is bounded by the aggregate cap, with an expiry;
  - it can never apply to a trust root, such as the signing keys themselves, the integrity manifest or the policy
    file.
- **Visibility.** The posture check reports every active opt-out with its scope, reason and expiry, and the
  integrity report lists it.

**Where it lives.** The policy and its opt-outs live in one integrity-pinned governance file, added to the Rule 15(c)
trust-root list.
- It is never read from a CLI flag, an environment variable, the brief, a prompt or any signed record.
- An opt-out is a committed operator edit with an integrity re-pin, so no authorization, signed or not, can create
  one.
- Removing an opt-out, or tightening further (`mldsa-required`), needs no signature. An unauthorized tightening
  costs availability, not privilege.

**Dual-signature window.** During the window, verification accepts Ed25519, ML-DSA and hybrid signatures, whatever
the policy says for new signing. That keeps a team that has not yet enrolled an ML-DSA key working after an upgrade.
- The window has an end date that the operator sets in the policy file. The end date is **mandatory** and capped (for
  example 12 months ahead). If it is missing or does not parse, the window is treated as **closed**, and the report
  says so.
- After it closes, an Ed25519-only signature outside an opt-out's scope verifies only if a retirement snapshot lists
  it.
- "New" is never judged by a row's date, which an attacker can backdate.

**Extending is relaxing.** Each of these relaxes a constraint, the same as a new opt-out:
- moving the window's end later;
- extending an opt-out's expiry;
- widening an opt-out's scope.

Each one is re-derived under Rule 15, counts against the aggregate cap, and is reported by the posture check.

**The retirement snapshot is a trust root too.** After the window closes, the snapshot decides which Ed25519
signatures still verify. The design therefore requires retirement records to be integrity-pinned and on the Rule 15(c)
trust-root list, so they cannot become a side door.

### D5. Width checks follow the scheme
Each of the four `{128}` regexes is replaced by `signed_ledger.signature_shape(scheme)`. Check where else size limits
could reject a 9 KB value:
- `mcp_direct_grants.MAX_FILE_BYTES` (:163);
- CSV field-size limits in `governance_logs.check_log`;
- any `csv.field_size_limit`.
Q5 covers the CSV case.

### D6. Rollover uses the existing mechanisms
1. **Add.** The operator generates an ML-DSA-87 (or hybrid) key offline and commits its verify key with an integrity
   re-pin. This is the existing governance edit.
   - It is not a signed authorization, so Rule 15(c) is untouched. Recommendation: **no new add-key verb**, because
     one would create exactly the trust-root authorization path that Rule 15(c) exists to refuse.
2. **Overlap.** Both keys verify, which already works. The operator raises the policy to `hybrid-required` when
   ready.
3. **Re-attest only what the retirement snapshot cannot cover.** See D7.
4. **Retire.** Run `--retire-verify-key <ed25519-id>` with the retirement record **signed by the ML-DSA key**.

### D7. Re-attestation: a narrower ask than "re-sign everything"
- **HALT rows need no re-signing.** A HALT is restrictive, and the gate honours it whether or not it authenticates
  (`decision_log.py:190` comment). Re-signing HALTs adds nothing.
- **The retirement snapshot already pins history.** After retirement, the Ed25519 key verifies only the signatures
  enumerated in its `.retired.json`. If that record is signed by an ML-DSA key, a quantum forger can make a new
  Ed25519 signature but cannot add it to the snapshot.
  - So existing authorizing rows signed before retirement stay valid, without re-signing, **provided** the snapshot
    binds each signature by a hash computed with a hash that is not weakened. It uses `signature_sha256`, which is
    adequate.
  - Checked: `key_retirement.py:401-435` matches on the enumerated set and nothing broader (Q1).
- **HALT-RETRACTED is an authorizing row** (`decision_log.py:188`). Before retirement, a forged retraction could lift
  a HALT. The runbook therefore has the operator review every digest a new snapshot adds (the `added` set that
  `key_retirement.report_lines` reports, :524) before signing it, so an existing forgery is not pinned into it.
- **What the snapshot binds.** It pins `signature_sha256` (`key_retirement.py:427`), not the signed content. The
  content is bound indirectly: reusing an Ed25519 signature for a different message needs a SHA-512 collision. P4
  either states that assumption or adds a payload hash to the snapshot (Q8).
- **What still needs re-signing: little.** `--retire-verify-key` already snapshots the signatures in the decisions
  log, the capability-grants log, the carve-out registry, the toolchain group and the dev-merge authorization, and
  takes others through `--retire-include` (CLI reference). Those keep verifying after retirement. What needs
  re-signing under the new key is only what the snapshot cannot cover: documents re-issued after retirement, and
  user-store records (Q4).
- **The weak point is the window before retirement.** Until the retirement record exists, an Ed25519 forgery is
  accepted. Retiring promptly is the mitigation; `hybrid-required` narrows the window for new rows.

### D8. Both key stores
The user store (`~/.config/agentteams/verify-keys/`) follows the same rules: algorithm bound to the key, the same
registry, and retirement (Q4).

### D9. ML-DSA private keys
- Generated offline, outside any agent sandbox, by the operator.
- Stored encrypted at rest, as the seed, with a backup and a destruction policy.
- The design states whether signing is hedged (randomized) or deterministic, and the side-channel assumptions for the
  OpenSSL backend.
- A forged Ed25519 retirement record that targets the ML-DSA key can only deny service. The runbook says so.

## 4. Phases (each a separate PR)
| Phase | Change | Behaviour change |
|---|---|---|
| P1 | Scheme registry, key-bound algorithm, route the ~15 direct callers, scheme-aware width checks; **one enforcement point for retirement and D1 across both stores (Q4)** | None: Ed25519 only, every test unchanged |
| P2 | Add `ml-dsa-87` and hybrid sign and verify, and keygen documentation; tests with real ML-DSA-87 keys | New keys accepted; Ed25519 still sufficient |
| P3 | `asymmetric_sufficient` policy file: default ON, the dual-signature window, scoped and recorded opt-outs under Rule 15 | Default ON after the window; classical only by recorded opt-out |
| P4 | Operator runbook: add, overlap, cover every live document in the snapshot (or re-sign it), retire with an ML-DSA-signed record | Operator steps; agentteams unchanged |
| P5 | Posture check reports every classical opt-out (scope, reason, expiry), the window's end date and any recent change to it or to an opt-out, and any team past its window without an ML-DSA key (with the later posture-check release) | Report only |

## 5. Tests required
- Each scheme: sign and verify, a tampered payload, a wrong key, and **a scheme/key mismatch refused** (D1).
- Hybrid: an Ed25519-valid signature with an invalid ML-DSA half refuses, and the reverse.
- The four width sites accept 9,254-hex signatures and reject a truncated one.
- A decision-log row and a grant row with an ML-DSA signature pass `governance_logs.check_log` and the hash chain.
- Retirement: with OLD retired by an ML-DSA-signed record, an OLD signature in the snapshot verifies, and a fresh one
  not in it refuses.
- Policy: with no opt-out, an Ed25519-only signature is accepted inside the window and refused after it. An opt-out
  applies only to its own scope, and refuses after its expiry. No signed record or flag can create an opt-out.
- Window: a missing, unparsable or over-cap end date is treated as closed. An over-cap opt-out expiry, or a wildcard,
  empty or unknown scope, refuses.

## 6. Open questions for review
- **Q1 (@security):** Checked on dev (`key_retirement.assert_signature_permitted`, :401-435). A retired key
  verifies only a signature whose digest is in **every** applicable verified snapshot. A record that cannot be
  trusted refuses every signature under that key. @security confirms that this is sufficient for D7.
- **Q2:** Hybrid key layout: two files under one key id, or one bundle file?
- **Q3:** Signature encoding: keep hex (9,254 characters for ML-DSA-87) or move to base64 for new schemes?
- **Q4:** The user-store verifiers (MCP direct grants, and vulnscan grant, known, publish and escalations) load keys
  through their own loaders. They must share one enforcement point with the team store's retirement and algorithm
  rules. That consolidation is tracked separately and is a **precondition of P2**.
- **Q5:** Do any CSV readers or size limits reject a 9 KB cell? Measure before P1 merges.
- **Q6:** Release tags: track OpenSSH and git support for post-quantum signature keys, and say what the release
  process signs with until then.
- **Q8:** Add a payload hash to the retirement snapshot, or document the SHA-512 assumption (D7)?
- **Q9:** D7 rests on trusting the ML-DSA key, which is anchored by the integrity re-pin. If that pin is itself
  Ed25519-signed or verified, the chain stays classical. How is the integrity pin moved?
- **Q7 (@adversarial):** Does anything else read a signature without going through `signed_ledger` (copies, caches,
  or digests of the signature used as identifiers)?
