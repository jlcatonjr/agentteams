"""collab_send_gate.py — the @security gate for collab-watch's operator-only send (SEC-2026-11-30-collab-watch-design 5).

Two clearances, both in the governance dir's decisions log:

* **Per send:** ``collab-send:<sha256>``, where the digest covers the body, the target and the recipients
  (:func:`agentteams.collab_watch.drafts.clearance_digest`). :func:`check_send` refuses unless the log is signed
  (an unsigned log in a dir the unsigned config names could be anyone's), the newest row for the action names it
  exactly (never a suffixed id, never a waiver), the shared gate clears it (no open HALT on it, on the bare
  ``collab-send`` family or on a derives-from ancestor), and every HALT that names it is retracted by its own exact
  id (:func:`agentteams.cli.security_gate.halt_not_retracted_by_exact_id`, IM open item 1). :func:`spend_send` runs
  the same checks and spends it, once.
* **Per target repository** (operator rulings 2026-11-30): ``collab-send-target:<owner>/<name>``, a
  cross-repository effect, so Rule 15 applies. Every target needs one, the team's own repository included: the
  config that names ``team_repo`` is unsigned, so it can't exempt anything. Modelled on
  :mod:`agentteams.cli.s10_exempt_gate`. The governance dir must be governed (``enforce_decision_signing``), so the
  decision log's elevated chokepoint applies: the row must carry the operator's **Ed25519** signature (a valid HMAC
  is valid-but-insufficient), with traceable lineage. The newest row must carry ``scope`` equal to the action and
  ``effect_cross_repo=yes``, with no ``effect_grants`` or ``effect_targets``, and must classify as an operator-signed
  exception (``effect_classifier.requires_operator_signature``). It is spent once and registered in the exception
  registry under the aggregate cap, with a :data:`TARGET_TTL_DAYS` sunset from its signed date. Later sends to that
  repository carry over through the registry entry, which re-verifies its bound row each time: signed once per
  repository, not per send. A HALT on the action or on the ``collab-send-target`` family ends it.

* **Per private repository reviewed by a model** (SEC-2026-11-30-collab-watch-reviewer-design, operator ruling):
  ``collab-review-private:<owner>/<name>``, the same Ed25519 grant shape, checks, registry entry and sunset as a send
  target, through :func:`authorize_repo_grant`, which the two collab kinds share. That avoids a second collab copy
  only: ``s10_exempt_gate``, ``s10_deprecation_gate`` and ``sandbox_relaxation_gate`` keep their own grant gates (the
  CH-08 duplication follow-up stays open). A HALT on the action or on the ``collab-review-private`` family ends it.

Only the machinery ships; no grant does. Stdlib only.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

from agentteams.cli import security_gate
from agentteams.cli.decision_log import _enforce_decision_signing
from agentteams.cli.effect_classifier import (
    EffectClassifierError,
    requires_operator_signature,
)
from agentteams.cli.exception_registry import (
    ExceptionRegistryError,
    active_relaxing_exceptions,
    assert_within_aggregate_cap,
    entries_for,
    register_exception,
    retire_exception,
)
from agentteams.cli.sandbox_relaxation_gate import (
    _decision_binding,
    _signed_lapse_reason,
    _signed_sunset,
    _split,
    _unbound_reason,
)

#: The per-send action family: ``collab-send:<64 hex>``.
SEND_FAMILY = "collab-send"
#: The per-repository grant family: ``collab-send-target:<owner>/<name>`` (lower-cased).
TARGET_KIND = "collab-send-target"
#: The per-repository grant family for sending a private repository's text to the reviewer's model provider.
REVIEW_PRIVATE_KIND = "collab-review-private"
#: The grant families :func:`authorize_repo_grant` serves; each is a cross-repository effect under Rule 15.
GRANT_KINDS = (TARGET_KIND, REVIEW_PRIVATE_KIND)
#: The sunset of a registered grant, counted from its signed date (Rule 15(d)).
TARGET_TTL_DAYS = 90
_SEND_ACTION_RE = re.compile(r"^collab-send:[0-9a-f]{64}\Z")


class CollabGateError(RuntimeError):
    """A send or a target the gate refuses; the message names what to record or fix."""


def _exact_row(action: str) -> Callable[[dict[str, str]], None]:
    """A row check for the shared gate: the newest clearance must name exactly *action*.

    Args:
        action: The clearance id.

    Returns:
        A callable that raises ``RuntimeError`` (the shared gate's refusal) when the row names anything else.

    Raises:
        Nothing itself; the returned check raises RuntimeError.
    """
    def check(row: dict[str, str]) -> None:
        if (row.get("action_reviewed") or row.get("decision") or "").strip().lower() != action:
            raise RuntimeError(f"the newest clearance does not name exactly {action}")
    return check


def check_send(governance_dir: Path, action: str) -> None:
    """Refuse a send whose clearance doesn't hold. Read-only: nothing is spent.

    Args:
        governance_dir: The team dir holding ``references/security-decisions.log.csv``.
        action: ``collab-send:<sha256>``.

    Raises:
        CollabGateError: The action is malformed, the log is unsigned or unreadable, there is no usable PASS naming
            exactly the action, or a HALT that names it is open or retracted only by another id.
    """
    if not isinstance(action, str) or not _SEND_ACTION_RE.match(action):
        raise CollabGateError(f"not a collab-send clearance id: {action!r}")
    try:   # the gate's own contract: RuntimeError on any refusal or unreadable log
        signed = security_gate.decision_signing_active(governance_dir)
        allowed, why = (security_gate.check_clearance(governance_dir, action=action, row_check=_exact_row(action))
                        if signed else (False, ""))
        halt = security_gate.halt_not_retracted_by_exact_id(governance_dir, action) if allowed else None
    except (RuntimeError, OSError, ValueError) as exc:
        raise CollabGateError(f"the decisions log in {governance_dir} can't be read ({exc})") from exc
    if not signed:
        raise CollabGateError(f"the decisions log in {governance_dir} is not signed (or absent); sending needs a "
                              "governance dir whose decisions log is signed")
    if not allowed:
        raise CollabGateError(f"no usable @security PASS for {action} ({why})")
    if halt is not None:
        raise CollabGateError(f"a HALT on {halt!r} blocks {action}; only a HALT-RETRACTED of exactly {halt!r} "
                              "clears it")


def spend_send(governance_dir: Path, action: str) -> None:
    """Re-run :func:`check_send`, then spend the clearance (only the checked row is spent).

    Args:
        governance_dir: The team dir holding the decisions log.
        action: ``collab-send:<sha256>``.

    Raises:
        CollabGateError: :func:`check_send` refuses, or the spend does.
    """
    check_send(governance_dir, action)
    try:
        security_gate.spend_clearance(governance_dir, action=action, row_check=_exact_row(action))
    except (RuntimeError, OSError, ValueError) as exc:
        raise CollabGateError(f"the @security PASS for {action} could not be spent ({exc})") from exc


def grant_action(kind: str, repo: str) -> str:
    """The grant action id for a repository.

    Args:
        kind: One of :data:`GRANT_KINDS`.
        repo: ``owner/name``.

    Returns:
        ``<kind>:<owner>/<name>``, lower-cased.

    Raises:
        CollabGateError: *kind* is not a grant family.
    """
    if kind not in GRANT_KINDS:
        raise CollabGateError(f"not a collab-watch grant family: {kind!r}")
    return f"{kind}:{repo.lower()}"


def target_action(repo: str) -> str:
    """The grant action id for a send target repository.

    Args:
        repo: ``owner/name``.

    Returns:
        ``collab-send-target:<owner>/<name>``, lower-cased.

    Raises:
        Nothing.
    """
    return grant_action(TARGET_KIND, repo)


def grant_hint(kind: str, repo: str) -> str:
    """The decision row the operator records to grant *kind* for *repo*.

    Args:
        kind: One of :data:`GRANT_KINDS`.
        repo: ``owner/name``.

    Returns:
        One line naming the row's required fields.

    Raises:
        CollabGateError: *kind* is not a grant family.
    """
    grant = grant_action(kind, repo)
    return (f"record a PASS row signed with the operator's Ed25519 key (--sign-decision): action_reviewed={grant}, "
            f"scope={grant}, effect_cross_repo=yes, derives_from=<a recorded decision id>")


def target_hint(repo: str) -> str:
    """The decision row the operator records to allow sends to *repo*.

    Args:
        repo: ``owner/name``.

    Returns:
        One line naming the row's required fields.

    Raises:
        Nothing.
    """
    return grant_hint(TARGET_KIND, repo)


def _check_new(governance_dir: Path, action: str, kind: str) -> dict[str, str]:
    if security_gate._latest_security_waiver(governance_dir, action=action) is not None:
        raise RuntimeError(f"a waiver cannot authorize '{action}'")
    row = security_gate._latest_security_decision(governance_dir, action=action)
    if row is None:
        raise RuntimeError(f"the decisions log has no unconsumed decision for {action}")
    if (row.get("scope") or "").strip().lower() != action:
        raise RuntimeError(f"the decision must carry scope={action} exactly")
    if (row.get("effect_cross_repo") or "").strip().lower() not in {"1", "true", "yes", "y", "on"}:
        raise RuntimeError("the decision must carry effect_cross_repo=yes")
    if _split(row.get("effect_grants") or "") or _split(row.get("effect_targets") or ""):
        raise RuntimeError("the decision must carry no effect_grants and no effect_targets")
    try:
        exception = requires_operator_signature(row, kind="decision")
    except EffectClassifierError as exc:
        raise RuntimeError(f"the decision is inconsistent: {exc}") from exc
    if not exception:   # unreachable while effect_cross_repo classifies as an exception; fail closed if it drifts
        raise RuntimeError("the decision does not classify as an operator-signed exception")
    # Authenticity through the shared gate: in a governed dir this row takes the Ed25519 + lineage path.
    security_gate._assert_destructive_action_allowed(governance_dir, action=action, consume=False)
    security_gate._assert_newest_clearance_not_void(governance_dir, action=action, also=(kind,))
    return row


def _authorize(governance_dir: Path, action: str, kind: str, *, consume: bool, now: datetime) -> None:
    for halt_id in (kind, action):   # C-2 first, before any carry-over
        security_gate._assert_no_unretracted_halt(governance_dir, action=halt_id)
    entries = entries_for(governance_dir, action)
    reasons: list[str] = []
    for entry in active_relaxing_exceptions({"exceptions": entries}, now=now):
        reason = _unbound_reason(governance_dir, entry, now=now, ttl_days=TARGET_TTL_DAYS, halt_ids=(kind,))
        if reason is None:
            return
        reasons.append(f"registered grant {entry.get('id')} did not carry over: it {reason}")
    lapsed = [str(e.get("id")) for e in entries if (e.get("status") or "active").strip().lower() == "active"]
    try:
        row = _check_new(governance_dir, action, kind)
    except RuntimeError as exc:
        raise RuntimeError("; ".join([*reasons, str(exc)])) from exc
    stale = _signed_lapse_reason(row, now, TARGET_TTL_DAYS)
    if stale is not None:
        raise RuntimeError(f"the newest decision {stale}; the operator re-signs it")
    assert_within_aggregate_cap(governance_dir, adding=1, now=now, retiring=lapsed)
    if not consume:
        return
    security_gate._assert_destructive_action_allowed(governance_dir, action=action, consume=True)
    entry_id = f"{action}@{(row.get('signature') or '').strip()[:16]}"
    for old_id in lapsed:
        retire_exception(governance_dir, old_id, reason=f"replaced by {entry_id}")
    register_exception(governance_dir, {
        "id": entry_id, "action": action, "kind": kind, "scope": action, "relaxing": True,
        "effect": {"cross_repo": True},
        "lineage": sorted(_split(row.get("derives_from") or "")),
        "issued": now.isoformat(),
        "expires": _signed_sunset(row, TARGET_TTL_DAYS).isoformat(),
        "decision_key_id": (row.get("key_id") or "").strip(),
        "decision_sha256": _decision_binding(row),
    }, now=now)


def authorize_repo_grant(governance_dir: Path, kind: str, repo: str, *, consume: bool,
                         now: datetime | None = None) -> None:
    """Allow *kind* for *repo*, or refuse: the one grant gate send targets and private reviews share.

    Args:
        governance_dir: The team dir holding the decisions log and the exception registry.
        kind: One of :data:`GRANT_KINDS`.
        repo: The repository, ``owner/name``.
        consume: True to spend a new grant row and register it; False only checks (a registered grant is never
            spent again).
        now: Reference time (default now, UTC).

    Raises:
        CollabGateError: *kind* is not a grant family, the governance dir isn't governed, or no registered or new
            Ed25519 grant covers *repo*.
    """
    action = grant_action(kind, repo)
    try:
        if not _enforce_decision_signing(governance_dir):
            raise RuntimeError(f"{governance_dir} is not governed (enforce_decision_signing), so the operator's "
                               "Ed25519 signature can't be required")
        _authorize(governance_dir, action, kind, consume=consume, now=now or datetime.now(UTC))
    except (RuntimeError, ExceptionRegistryError, OSError, ValueError) as exc:
        raise CollabGateError(f"{action} is not granted ({exc}); {grant_hint(kind, repo)}") from exc


def authorize_target(governance_dir: Path, repo: str, *, consume: bool, now: datetime | None = None) -> None:
    """Allow a send to *repo*, or refuse. Every repository needs its own grant; nothing in the config exempts one.

    Args:
        governance_dir: The team dir holding the decisions log and the exception registry.
        repo: The target ``owner/name``.
        consume: True to spend a new grant row and register it; False only checks (a registered grant is never
            spent again).
        now: Reference time (default now, UTC).

    Raises:
        CollabGateError: The governance dir isn't governed, or no registered or new Ed25519 grant covers *repo*.
    """
    try:
        authorize_repo_grant(governance_dir, TARGET_KIND, repo, consume=consume, now=now)
    except CollabGateError as exc:
        raise CollabGateError(f"a send to {repo} is not granted: {exc}") from exc


def authorize_review_private(governance_dir: Path, repo: str, *, consume: bool, now: datetime | None = None) -> None:
    """Allow the model reviewer to send *repo*'s text to its provider, or refuse (``collab-review-private``).

    Args:
        governance_dir: The team dir holding the decisions log and the exception registry.
        repo: The private repository, ``owner/name``.
        consume: True to spend a new grant row and register it; False only checks.
        now: Reference time (default now, UTC).

    Raises:
        CollabGateError: The governance dir isn't governed, or no registered or new Ed25519 grant covers *repo*.
    """
    try:
        authorize_repo_grant(governance_dir, REVIEW_PRIVATE_KIND, repo, consume=consume, now=now)
    except CollabGateError as exc:
        raise CollabGateError(f"reviewing {repo}'s text with a model is not granted: {exc}") from exc
