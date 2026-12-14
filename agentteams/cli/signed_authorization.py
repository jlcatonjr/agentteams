"""signed_authorization.py — what the operator-signed merge authorizations share (dev-merge, managed-merge).

The integration-branch merge authorization (:mod:`agentteams.cli.dev_merge`) and the managed-repository merge
authorization (:mod:`agentteams.cli.managed_merge`) are each one JSON file the operator signs with the Ed25519
decision key. This module holds the parts they have in common: reading the file, the lineage, sequence, key and
signature field checks, signature verification against a team's verify-key store, the rollback guard's high-water
read, the agent-session check and the one signing path. Each caller passes its own error class, so a refusal names
the file it is about.

The first-party toolchain group (:mod:`agentteams.cli.toolchain_group`) keeps its own copy of these pieces; it is the
third and last such copy.

Stdlib only (``cryptography`` is the lazily imported ``signing`` extra). Integrity-pinned, on the ``--merge-pr``
route and loaded by ``--sign-decision`` before the key read.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path
from typing import Callable


class SignedAuthorizationError(RuntimeError):
    """A signed authorization file is malformed or does not verify (``env`` is True when the environment is at fault).

    Each authorization subclasses it, so callers can catch either the family or one file's errors.
    """

    def __init__(self, message: str, *, env: bool = False) -> None:
        super().__init__(message)
        self.env = env


#: A file's own error class (a :class:`SignedAuthorizationError` subclass).
ErrorClass = type[SignedAuthorizationError]


def validate_common(doc: dict, *, signed: bool, error: ErrorClass) -> None:
    """Check the fields every merge authorization shares: ``derives_from``, ``sequence``, ``key_id``, ``signature``.

    Args:
        doc: The parsed document (a dict).
        signed: Require a 128-hex ``signature`` (False while signing).
        error: The file's error class.

    Raises:
        SignedAuthorizationError: (as *error*) a lineage that names no recorded action id or names a trust root, a
            sequence that is not a positive integer, a key id that is not a bare file stem, or no signature.
    """
    from agentteams.cli import toolchain_group as tg
    from agentteams.cli.governance_targets import target_is_governance_root

    parents = tg._lineage(doc) if isinstance(doc.get("derives_from"), str) else []
    if not parents or not all(tg._ACTION_ID_RE.fullmatch(p) for p in parents):
        raise error("derives_from must name one or more recorded decision action ids (';'-separated)")
    if any(target_is_governance_root(p) for p in parents):
        raise error("derives_from names a trust-root id; the authorization cannot derive from a decision about a "
                    "trust root")
    seq = doc.get("sequence")
    if not isinstance(seq, int) or isinstance(seq, bool) or seq < 1:
        raise error("sequence must be a positive integer")
    if not isinstance(doc.get("key_id"), str) or not tg._KEY_ID_RE.fullmatch(doc["key_id"]):
        raise error("key_id must be a bare key-file stem")
    if signed and not (isinstance(doc.get("signature"), str) and re.fullmatch(r"[0-9a-f]{128}", doc["signature"])):
        raise error("the file is not signed (no 128-hex Ed25519 signature)")


def read_trust_root(path: Path, what: str, error: ErrorClass) -> str:
    """A trust-root file's text, refused unless byte-identical on the default branch (IM Q7; :mod:`trust_root_base`).

    Args:
        path: The file to read.
        what: Its name in the refusal.
        error: The caller's error class.

    Returns:
        The text of the one read that was compared; parse this, never the file again.

    Raises:
        SignedAuthorizationError: (as *error*) a symlink, a nested repository, an unreadable git directory, the file
            absent on or different from the default branch, or not UTF-8.
    """
    from agentteams.cli.trust_root_base import TrustRootBaseError, read_committed

    try:
        return read_committed(path, what=what).decode("utf-8")
    except TrustRootBaseError as exc:
        raise error(str(exc)) from exc
    except UnicodeDecodeError as exc:
        raise error(f"{what} is not UTF-8: {exc}") from exc


def load_committed_verify_key(governance_dir: Path, key_id: str, signature: str, error: ErrorClass) -> str:
    """The PEM of verify key *key_id*, only as committed on the default branch (IM Q7).

    Runs the ordinary loader (:func:`decision_log._load_verify_key`: key-id shape, store containment, retirement
    snapshot) and then requires the PEM it returned to equal the guarded, committed bytes of the same path; a
    symlinked key or any swap between the two reads is refused.

    Args:
        governance_dir: The team dir holding the verify-key store.
        key_id: The signed ``key_id``.
        signature: The signature about to be verified (for the retirement snapshot).
        error: The caller's error class.

    Returns:
        The PEM text.

    Raises:
        SignedAuthorizationError: (as *error*) any refusal of the loader or of :func:`read_trust_root`.
    """
    from agentteams.cli import decision_log as dl

    try:
        public_pem = dl._load_verify_key(governance_dir, key_id, signature=signature)
    except (RuntimeError, UnicodeDecodeError) as exc:
        raise error(str(exc)) from exc
    committed = read_trust_root(governance_dir / dl._VERIFY_KEY_STORE_REL / f"{key_id}.pub.pem",
                                f"the verify key {key_id!r}", error)
    if committed != public_pem:
        raise error(f"the verify key {key_id!r} changed while it was being read; refused")
    return committed


def read_document(project_root: Path, rel: str, check: Callable[[object], dict], error: ErrorClass) -> dict | None:
    """Read ``<project_root>/<rel>`` and validate it with *check*; None when the file is absent.

    Args:
        project_root: The project root.
        rel: The file's path relative to it.
        check: The file's validator (raises *error*).
        error: The file's error class.

    Returns:
        The validated document, or None when the file does not exist.

    Raises:
        SignedAuthorizationError: (as *error*) unreadable, a symlink, not a regular file, not JSON, or malformed.
    """
    path = project_root / rel
    if not path.exists() and not path.is_symlink():
        return None
    if path.is_symlink() or not path.is_file():
        raise error(f"{rel} is not a regular file")
    text = read_trust_root(path, f"the signed authorization {rel}", error)
    try:
        doc = json.loads(text)
    except json.JSONDecodeError as exc:
        raise error(f"{rel} cannot be read: {exc}") from exc
    return check(doc)


def verify_signature(doc: dict, governance_dir: Path, values: Callable[[dict], list[str]], error: ErrorClass) -> None:
    """Verify a document's Ed25519 signature over *values(doc)* against the team dir's verify-key store.

    Args:
        doc: A validated, signed document.
        governance_dir: The team dir holding ``references/authorized-verify-keys``.
        values: The file's signed values.
        error: The file's error class.

    Raises:
        SignedAuthorizationError: (as *error*) no Ed25519 backend (``env=True``), no such key (revoked or never
            provisioned), or a signature that does not verify.
    """
    from agentteams.cli import signed_ledger as sl
    from agentteams.cli import toolchain_group as tg

    if not tg.backend_available():
        raise error("the Ed25519 backend (the 'signing' extra, cryptography) is not installed here, so the signed "
                    "authorization cannot be verified", env=True)
    public_pem = load_committed_verify_key(governance_dir, doc["key_id"], doc["signature"], error)
    try:
        ok = sl.ed25519_verify(public_pem, values(doc), doc["signature"])
    except RuntimeError as exc:
        raise error(str(exc)) from exc
    if not ok:
        raise error(f"the signature does not verify against key {doc['key_id']!r}")


def high_water(governance_dir: Path, key: str) -> int:
    """The highest sequence recorded under *key* in the team dir's exception registry (0 when none).

    Args:
        governance_dir: The team dir holding the exception registry.
        key: The registry key (one per authorization file).

    Returns:
        The recorded sequence, or 0.

    Raises:
        OSError, ValueError, RuntimeError: The registry cannot be read.
    """
    from agentteams.cli.exception_registry import load_registry

    value = load_registry(governance_dir).get(key, 0)
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def agent_session() -> str | None:
    """Name the agent host this shell belongs to, from ``update_lock.INVOKER_ENV_MARKERS``.

    Advisory: an environment can be forged (``env -u CLAUDECODE``); the real control on signing is the operator key
    and the signing preflight.

    Returns:
        The host (``claude-code``, ``goose``, ``codex``), or None for a terminal.
    """
    from agentteams.update_lock import INVOKER_ENV_MARKERS

    return next((who for var, who in INVOKER_ENV_MARKERS if os.environ.get(var)), None)


def sign_document(path: Path, team_dir: Path, *, kind: str, check: Callable[[object], dict],
                  values: Callable[[dict], list[str]], verify: Callable[[dict, Path], None],
                  describe: Callable[[dict], list[str]], fields: tuple[str, ...], rel: str,
                  confirm_sha256: str | None = None, allow_checkout: bool = False) -> int:
    """Operator-only: sign an unsigned merge-authorization file in place with the Ed25519 decision key.

    Refuses inside an agent session, then shares ``--sign-toolchain-group``'s path: shape check, display, review
    digest and confirmation, preflight (key file, integrity, install location), sign, verify, write.

    Args:
        path: The authorization file (``signature`` absent or replaced).
        team_dir: A governed team dir whose ``references/authorized-verify-keys`` holds the key.
        kind: The label the review digest binds the payload to (``dev-merge-authorization`` or
            ``managed-merge-authorization``), so one file's digest never confirms the other's.
        check: Validates the unsigned document (``validate(doc, signed=False)``); raises a
            :class:`SignedAuthorizationError`.
        values: The document's signed values.
        verify: Verifies the signed document against *team_dir*; raises a :class:`SignedAuthorizationError`.
        describe: The document to the lines shown before the digest (what signing authorizes, then each field).
        fields: The file's fields, in the order they are written.
        rel: Where the file is committed, relative to each workspace's root.
        confirm_sha256: ``--confirm-review-sha256`` (no terminal); None prompts on a terminal.
        allow_checkout: ``--allow-checkout-signing``.

    Returns:
        0 when signed and written, 1 otherwise (fail-closed).
    """
    from agentteams.cli import operator_signing as ops
    from agentteams.cli import signed_ledger as sl

    host = agent_session()
    if host:
        print(f"Error: refusing to sign inside an agent session ({host}); run this from your own terminal.",
              file=sys.stderr)
        return 1
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(doc, dict):
            doc.pop("signature", None)
        check(doc)
    except (OSError, json.JSONDecodeError, SignedAuthorizationError) as exc:
        print(f"Error: cannot sign {path}: {exc}", file=sys.stderr)
        return 1
    spoof = ops._spoofing_problem(doc)
    if spoof:
        print(f"Error: refusing to sign: {spoof}. The key was not read.", file=sys.stderr)
        return 1
    preflight = ops._signing_preflight(ops._project_roots(team_dir), allow_checkout, doc["key_id"])
    if preflight is None:
        return 1
    keyfile, _overridden = preflight
    print("\n".join(describe(doc)))
    print(f"  values      : {json.dumps(values(doc), ensure_ascii=True)}")
    if not ops._confirm(ops.review_digest(kind, doc, team_dir, doc["key_id"]), confirm_sha256):
        return 1
    private_pem = ops._read_operator_private_key(keyfile)
    if private_pem is None:
        return 1
    try:
        doc["signature"] = sl.ed25519_sign(private_pem, values(doc))
        verify(doc, team_dir)
    except (RuntimeError, SignedAuthorizationError) as exc:
        print(f"Error: {exc}. Nothing written.", file=sys.stderr)
        return 1
    path.write_text(json.dumps({k: doc[k] for k in fields}, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")
    print(f"\nSigned {path}. Commit it at {rel} in each listed workspace.")
    return 0


__all__ = [
    "ErrorClass", "SignedAuthorizationError", "agent_session", "high_water", "read_document", "sign_document",
    "validate_common", "verify_signature",
]
