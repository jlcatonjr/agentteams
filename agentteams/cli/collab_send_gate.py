"""collab_send_gate.py — the @security gate for collab-watch's operator-only send (SEC-2026-11-30-collab-watch-design 5).

Two clearances, both in the governance dir's decisions log:

* **Per send:** ``collab-send:<sha256>``, where the digest covers the body, the target and the recipients
  (:func:`agentteams.collab_watch.drafts.clearance_digest`). :func:`check_send` refuses unless the log is signed
  (an unsigned log in a dir the unsigned config names could be anyone's), the newest row for the action names it
  exactly (never a suffixed id, never a waiver), the shared gate clears it (no open HALT on it, on the bare
  ``collab-send`` family or on a derives-from ancestor), and every HALT that names it is retracted by its own exact
  id (:func:`agentteams.cli.security_gate.halt_not_retracted_by_exact_id`, IM open item 1). :func:`spend_send` runs
  the same checks and spends it, once.
* **Per target repository outside the config's ``team_repo``** (operator ruling 2026-11-30): ``collab-send-target:
  <owner>/<name>``, a cross-repository effect, so Rule 15 applies. Modelled on
  :mod:`agentteams.cli.s10_exempt_gate`. The governance dir must be governed (``enforce_decision_signing``), so the
  decision log's elevated chokepoint applies: the row must be the operator's **Ed25519** signature (a valid HMAC is
  valid-but-insufficient), with traceable lineage. The newest row must carry ``scope`` equal to the action and
  ``effect_cross_repo=yes``, with no ``effect_grants`` or ``effect_targets``, and must classify as an operator-signed
  exception (``effect_classifier.requires_operator_signature``). It is spent once and registered in the exception
  registry under the aggregate cap, with a :data:`TARGET_TTL_DAYS` sunset from its signed date. Later sends to that
  repository carry over through the registry entry, which re-verifies its bound row each time: signed once per
  repository, not per send. A HALT on the action or on the ``collab-send-target`` family ends it.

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
#: The sunset of a registered target grant, counted from its signed date (Rule 15(d)).
TARGET_TTL_DAYS = 90
_SEND_ACTION_RE = re.compile(r"^collab-send:[0-9a-f]{64}\Z")


class CollabGateError(RuntimeError):
    """A send or a target the gate refuses; the message names what to record or fix."""


def _exact_row(action: str) -> Callable[[dict[str, str]], None]:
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


def target_action(repo: str) -> str:
    """The grant action id for a target repository.

    Args:
        repo: ``owner/name``.

    Returns:
        ``collab-send-target:<owner>/<name>``, lower-cased.

    Raises:
        Nothing.
    """
    return f"{TARGET_KIND}:{repo.lower()}"


def target_hint(repo: str) -> str:
    """The decision row the operator records to allow sends to *repo*.

    Args:
        repo: ``owner/name``.

    Returns:
        One line naming the row's required fields.

    Raises:
        Nothing.
    """
    grant = target_action(repo)
    return (f"record a PASS row signed with the operator's Ed25519 key (--sign-decision): action_reviewed={grant}, "
            f"scope={grant}, effect_cross_repo=yes, derives_from=<a recorded decision id>")


def _check_new(governance_dir: Path, action: str) -> dict[str, str]:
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
    security_gate._assert_newest_clearance_not_void(governance_dir, action=action, also=(TARGET_KIND,))
    return row


def _authorize(governance_dir: Path, action: str, *, consume: bool, now: datetime) -> None:
    for halt_id in (TARGET_KIND, action):   # C-2 first, before any carry-over
        security_gate._assert_no_unretracted_halt(governance_dir, action=halt_id)
    entries = entries_for(governance_dir, action)
    reasons: list[str] = []
    for entry in active_relaxing_exceptions({"exceptions": entries}, now=now):
        reason = _unbound_reason(governance_dir, entry, now=now, ttl_days=TARGET_TTL_DAYS, halt_ids=(TARGET_KIND,))
        if reason is None:
            return
        reasons.append(f"registered grant {entry.get('id')} did not carry over: it {reason}")
    lapsed = [str(e.get("id")) for e in entries if (e.get("status") or "active").strip().lower() == "active"]
    try:
        row = _check_new(governance_dir, action)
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
        "id": entry_id, "action": action, "kind": TARGET_KIND, "scope": action, "relaxing": True,
        "effect": {"cross_repo": True},
        "lineage": sorted(_split(row.get("derives_from") or "")),
        "issued": now.isoformat(),
        "expires": _signed_sunset(row, TARGET_TTL_DAYS).isoformat(),
        "decision_key_id": (row.get("key_id") or "").strip(),
        "decision_sha256": _decision_binding(row),
    }, now=now)


def authorize_target(governance_dir: Path, repo: str, *, team_repo: str, consume: bool,
                     now: datetime | None = None) -> None:
    """Allow a send to *repo*, or refuse. The team's own repository needs no grant.

    Args:
        governance_dir: The team dir holding the decisions log and the exception registry.
        repo: The target ``owner/name``.
        team_repo: The config's ``team_repo``.
        consume: True to spend a new grant row and register it; False only checks (a registered grant is never
            spent again).
        now: Reference time (default now, UTC).

    Raises:
        CollabGateError: The governance dir isn't governed, or no registered or new Ed25519 grant covers *repo*.
    """
    if repo.casefold() == team_repo.casefold():
        return
    action = target_action(repo)
    try:
        if not _enforce_decision_signing(governance_dir):
            raise RuntimeError(f"{governance_dir} is not governed (enforce_decision_signing), so the operator's "
                               "Ed25519 signature can't be required")
        _authorize(governance_dir, action, consume=consume, now=now or datetime.now(UTC))
    except (RuntimeError, ExceptionRegistryError, OSError, ValueError) as exc:
        raise CollabGateError(f"a send to {repo} (outside team_repo) is not granted ({exc}); {target_hint(repo)}") \
            from exc
