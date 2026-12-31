"""governance_redirect.py — operator-signed governance-dir redirect in ``.github/agents`` (#493).

Per the 2026-11-15 operator / ``@security`` / ``@adversarial`` ruling, a workspace whose ``.github/agents`` holds a
legacy decisions log that must not be migrated may place an operator-signed redirect file at
``.github/agents/governance-dir-redirect.json`` naming another protected default team directory (for example
``.claude/agents``).

Security invariants (all fail-closed):

1. **Operator-signed against ``.github/agents`` keys:** verified with Ed25519 against
   ``.github/agents/references/authorized-verify-keys/<key_id>.pub.pem``. Never driven by a brief field.
2. **Protected target dir only:** ``target_dir`` must be a canonical default team directory other than
   ``.github/agents``, a real directory inside ``project_root`` (no symlinks, no ``..``), and governed
   (``enforce_decision_signing: true``).
3. **Target brings no new keys:** every ``*.pub.pem`` key in ``<target_dir>/references/authorized-verify-keys`` must
   exist in ``.github/agents/references/authorized-verify-keys`` with byte-identical contents.
4. **Cross-surface HALT, rollback mark, aggregate cap, and single consumption:** callers consult
   :func:`cross_surface_high_water`, :func:`assert_cross_surface_cap`, and :func:`assert_not_consumed_elsewhere` so
   redirecting cannot evade HALTs, reset a rollback high-water mark, reset the aggregate exception cap, or replay a
   row consumed on another surface.

Stdlib only (``cryptography`` is lazily imported via :mod:`agentteams.cli.signed_authorization`).
"""

from __future__ import annotations

import re
import stat
from datetime import datetime
from pathlib import Path

from agentteams.cli import signed_authorization as sa
from agentteams.cli.clearance_binding import EXTRA_TEAM_DIRS, canonical_team_dirs, lstat_or_none
from agentteams.cli.decision_log import _VERIFY_KEY_STORE_REL, _enforce_decision_signing
from agentteams.cli.exception_registry import (
    ExceptionRegistryError,
    _DEFAULT_MAX_ACTIVE_RELAXING,
    active_relaxing_exceptions,
    load_registry,
)
from agentteams.frameworks._sandbox_emit import team_agents_dir
from agentteams.prompt_roots import TEAM_AGENT_GLOBS

#: Canonical team dir where the signed redirect file lives.
CANONICAL_TEAM_DIR = team_agents_dir("copilot")
#: Project-relative path of the operator-signed redirect file.
REDIRECT_FILE_REL = f"{CANONICAL_TEAM_DIR}/governance-dir-redirect.json"
#: Signing-domain tag: first signed value of every redirect payload.
PURPOSE = "agentteams-governance-dir-redirect-v1"
#: Format version.
FORMAT_VERSION = 1

_FIELDS = ("version", "purpose", "target_dir", "key_id", "signature")
_KEY_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_SIG_RE = re.compile(r"^[0-9a-f]{128}$")

#: Allowed target team directories (protected default surfaces, excluding ``.github/agents`` itself).
ALLOWED_TARGET_DIRS: frozenset[str] = frozenset(
    d for d in (
        *(g.split("/*", 1)[0] for g in TEAM_AGENT_GLOBS),
        *EXTRA_TEAM_DIRS,
    )
    if d != CANONICAL_TEAM_DIR
)


class GovernanceRedirectError(sa.SignedAuthorizationError):
    """The governance-dir redirect file is malformed, tampered, or violates a #493 security invariant."""


def signed_values(doc: dict) -> list[str]:
    """Canonical list of strings signed by the operator's Ed25519 key for *doc*.

    Args:
        doc: A validated redirect document.

    Returns:
        ``[purpose, str(version), target_dir, key_id]``.
    """
    return [doc["purpose"], str(doc["version"]), doc["target_dir"], doc["key_id"]]


def validate(doc: object, *, signed: bool = True) -> dict:
    """Validate a parsed governance-dir redirect JSON object (fail-closed).

    Args:
        doc: Parsed JSON object.
        signed: When True, require a 128-hex Ed25519 ``signature``.

    Returns:
        The validated dict.

    Raises:
        GovernanceRedirectError: On unknown/missing fields, invalid ``target_dir``, or bad ``key_id``/``signature``.
    """
    if not isinstance(doc, dict):
        raise GovernanceRedirectError(f"{REDIRECT_FILE_REL} must be a JSON object")
    expected = set(_FIELDS) if signed else set(_FIELDS) - {"signature"}
    extra = set(doc) - set(_FIELDS)
    missing = expected - set(doc)
    if extra or missing:
        raise GovernanceRedirectError(f"{REDIRECT_FILE_REL} fields mismatch (missing={sorted(missing)}, extra={sorted(extra)})")
    if doc.get("version") != FORMAT_VERSION or type(doc.get("version")) is not int:
        raise GovernanceRedirectError(f"{REDIRECT_FILE_REL} version must be {FORMAT_VERSION}")
    if doc.get("purpose") != PURPOSE:
        raise GovernanceRedirectError(f"{REDIRECT_FILE_REL} purpose must be {PURPOSE!r}")
    target = doc.get("target_dir")
    if not isinstance(target, str) or target not in ALLOWED_TARGET_DIRS:
        raise GovernanceRedirectError(
            f"{REDIRECT_FILE_REL} target_dir {target!r} must be one of {sorted(ALLOWED_TARGET_DIRS)}"
        )
    key_id = doc.get("key_id")
    if not isinstance(key_id, str) or not _KEY_ID_RE.fullmatch(key_id):
        raise GovernanceRedirectError(f"{REDIRECT_FILE_REL} key_id {key_id!r} is invalid")
    if signed:
        sig = doc.get("signature")
        if not isinstance(sig, str) or not _SIG_RE.fullmatch(sig):
            raise GovernanceRedirectError(f"{REDIRECT_FILE_REL} signature must be 128 lowercase hex chars")
    return doc


def _check_real_team_dir(root: Path, rel: str) -> Path:
    """Verify every path component of ``root / rel`` is a real directory inside *root* (no symlinks)."""
    cur = root
    for part in Path(rel).parts:
        cur = cur / part
        st = lstat_or_none(cur, f"redirect target '{rel}'")
        if st is None or stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
            raise GovernanceRedirectError(f"redirect target '{rel}' must be an existing real directory (no symlinks)")
    resolved = cur.resolve()
    if not resolved.is_relative_to(root.resolve()):
        raise GovernanceRedirectError(f"redirect target '{rel}' escapes project root")
    return cur


def _assert_no_new_keys(canonical_dir: Path, target_dir: Path) -> None:
    """Refuse if *target_dir* holds any verify key not identically present in *canonical_dir* (#493)."""
    canon_store = canonical_dir / _VERIFY_KEY_STORE_REL
    target_store = target_dir / _VERIFY_KEY_STORE_REL
    if not target_store.exists() and not target_store.is_symlink():
        return
    if target_store.is_symlink() or not target_store.is_dir():
        raise GovernanceRedirectError(f"redirect target verify-key store '{target_store}' must be a real directory")
    canon_keys: dict[str, bytes] = {}
    if canon_store.is_dir() and not canon_store.is_symlink():
        for p in canon_store.iterdir():
            if p.is_symlink():
                raise GovernanceRedirectError(f"canonical verify-key store contains symlink '{p.name}'")
            if p.is_file():
                canon_keys[p.name] = p.read_bytes()
    for p in target_store.iterdir():
        if p.is_symlink():
            raise GovernanceRedirectError(f"redirect target verify-key store contains symlink '{p.name}'")
        if p.is_file():
            if p.name not in canon_keys:
                raise GovernanceRedirectError(
                    f"redirect target '{target_dir}' brings unapproved key '{p.name}' absent from {CANONICAL_TEAM_DIR}"
                )
            if p.read_bytes() != canon_keys[p.name]:
                raise GovernanceRedirectError(
                    f"redirect target '{target_dir}' key '{p.name}' differs from {CANONICAL_TEAM_DIR}"
                )


def resolve_governance_redirect(project_root: Path, canonical_dir: Path) -> Path | None:
    """Return the verified redirected governance dir, or None when no redirect file exists.

    Fail-closed: if ``.github/agents/governance-dir-redirect.json`` exists and fails any check (malformed JSON,
    invalid signature against ``.github/agents`` verify-key store, non-protected or ungoverned target, symlink,
    or planted key in target), raises :class:`GovernanceRedirectError`.

    Args:
        project_root: Resolved project root.
        canonical_dir: ``<project_root>/.github/agents``.

    Returns:
        The verified target team dir ``Path``, or None if no redirect file is present.

    Raises:
        GovernanceRedirectError: On any verification or invariant failure.
    """
    try:
        doc = sa.read_document(project_root, REDIRECT_FILE_REL, lambda d: validate(d, signed=True), GovernanceRedirectError)
    except OSError as exc:
        raise GovernanceRedirectError(f"{REDIRECT_FILE_REL} could not be read: {exc}") from exc
    if doc is None:
        return None
    sa.verify_signature(doc, canonical_dir, signed_values, GovernanceRedirectError)
    target = _check_real_team_dir(project_root, doc["target_dir"])
    if not _enforce_decision_signing(target):
        raise GovernanceRedirectError(f"redirect target '{doc['target_dir']}' is not governed (enforce_decision_signing)")
    _assert_no_new_keys(canonical_dir, target)
    return target


def all_surface_dirs(project_root: Path) -> tuple[Path, ...]:
    """Return every existing real team surface dir under *project_root* (canonical first, deduplicated)."""
    seen: dict[Path, Path] = {}
    for rel in (*canonical_team_dirs(), *sorted(ALLOWED_TARGET_DIRS)):
        cand = project_root / rel
        if cand.is_dir() and not cand.is_symlink():
            seen.setdefault(cand.resolve(), cand)
    return tuple(seen.values())


def cross_surface_high_water(project_root: Path, key: str) -> int:
    """Return the maximum rollback high-water mark for *key* across all surface registries (#493)."""
    high = 0
    for d in all_surface_dirs(project_root):
        reg = load_registry(d)
        val = reg.get(key, 0)
        if type(val) is int and val > high:
            high = val
    return high


def assert_cross_surface_cap(project_root: Path, primary_dir: Path, *, now: datetime | None = None,
                             retiring: tuple[str, ...] | list[str] = ()) -> None:
    """Enforce the aggregate active-relaxing-exception cap counted across ALL surfaces (#493).

    Args:
        project_root: The project root.
        primary_dir: The active governance team dir (provides the configured cap ceiling).
        now: Optional UTC timestamp for expiry evaluation.
        retiring: Entry ids on *primary_dir* being retired in the same activation.

    Raises:
        ExceptionRegistryError: If total active relaxing exceptions across all surfaces meet or exceed the cap.
    """
    primary_reg = load_registry(primary_dir)
    cap = primary_reg.get("max_active_relaxing", _DEFAULT_MAX_ACTIVE_RELAXING)
    if type(cap) is not int or cap < 0:
        raise ExceptionRegistryError(f"invalid max_active_relaxing cap {cap!r}")
    retire_set = set(retiring)
    primary_resolved = primary_dir.resolve()
    seen_ids: set[str] = set()
    total = 0
    for d in all_surface_dirs(project_root):
        is_primary = d.resolve() == primary_resolved
        for entry in active_relaxing_exceptions(load_registry(d), now=now):
            eid = str(entry.get("id") or "")
            if is_primary and eid in retire_set:
                continue
            if eid and eid in seen_ids:
                continue
            if eid:
                seen_ids.add(eid)
            total += 1
    if total >= cap:
        raise ExceptionRegistryError(
            f"cross-surface aggregate relaxing exception cap reached ({total}/{cap}); cannot activate another"
        )


def assert_not_consumed_elsewhere(project_root: Path, action: str, row_digest: str) -> None:
    """Refuse if *row_digest* (or *action* with that digest) was already consumed on any surface (#493)."""
    if not row_digest:
        return
    from agentteams.cli import security_gate

    for d in all_surface_dirs(project_root):
        consumed = security_gate._consumed_row_digests(d) if hasattr(security_gate, "_consumed_row_digests") else set()
        if row_digest in consumed:
            raise GovernanceRedirectError(
                f"decision row {row_digest[:12]} for '{action}' was already consumed in {d}; replay refused"
            )
        # Also check exception-registry entries across surfaces for the same decision_digest.
        reg = load_registry(d)
        for entry in reg.get("exceptions") or ():
            if isinstance(entry, dict) and entry.get("decision_digest") == row_digest:
                raise GovernanceRedirectError(
                    f"decision row {row_digest[:12]} for '{action}' was already registered in {d}; replay refused"
                )


def _describe(doc: dict) -> list[str]:
    return [
        "About to sign a governance-dir redirect (.github/agents/governance-dir-redirect.json):",
        f"  target_dir : {doc['target_dir']}",
        f"  key_id     : {doc['key_id']}",
        "  invariants : target brings no new keys; HALTs, rollback mark, aggregate cap, and consumption span all surfaces.",
    ]


def sign_redirect(path: Path, canonical_dir: Path, *, confirm_sha256: str | None = None,
                  allow_checkout: bool = False) -> int:
    """Operator-only: sign ``.github/agents/governance-dir-redirect.json`` with the operator's Ed25519 key.

    Args:
        path: Path to the unsigned redirect file.
        canonical_dir: ``<project>/.github/agents`` holding the verify-key store.
        confirm_sha256: Optional ``--confirm-review-sha256`` digest.
        allow_checkout: ``--allow-checkout-signing``.

    Returns:
        0 on success, 1 on refusal.
    """
    return sa.sign_document(
        path, canonical_dir, kind="governance-dir-redirect",
        check=lambda d: validate(d, signed=False), values=signed_values,
        verify=lambda d, g: sa.verify_signature(d, g, signed_values, GovernanceRedirectError),
        describe=_describe, fields=_FIELDS, rel=REDIRECT_FILE_REL,
        confirm_sha256=confirm_sha256, allow_checkout=allow_checkout,
    )


__all__ = [
    "ALLOWED_TARGET_DIRS", "CANONICAL_TEAM_DIR", "FORMAT_VERSION", "GovernanceRedirectError",
    "PURPOSE", "REDIRECT_FILE_REL", "all_surface_dirs", "assert_cross_surface_cap",
    "assert_not_consumed_elsewhere", "cross_surface_high_water", "resolve_governance_redirect",
    "sign_redirect", "signed_values", "validate",
]
