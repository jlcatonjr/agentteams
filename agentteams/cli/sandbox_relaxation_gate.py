"""sandbox_relaxation_gate.py — the render-time gate for turning a sandbox off, widening a WASM grant, turning off
the per-call MCP approval prompt, or re-pinning a weaker gate verdict policy (Rule 15, D7).

Seven transitions are constraint-relaxing effects (:mod:`agentteams.cli.sandbox_effects`): ``sandbox-os-off``,
``sandbox-wasm-off`` (incl. the projected model-substrate switch), ``wasm-grant-widen``, ``native-exec-keep``,
``wasm-to-os-switch`` and ``mcp-approval-auto`` (the shared ``agentteams_wasm`` table of a Codex render stops
prompting: the opt-in ``codex:wasm-auto-approve`` host feature, WP-C2) and ``gate-policy-weaken`` (the render
re-pins a weaker project gate verdict policy than the one recorded, #456; one-shot, never standing).
:func:`plan_relaxations` derives them from the previous and the new :class:`~agentteams.sandbox_state.SandboxState` and gate inputs; :func:`authorize` clears them;
:func:`retire_on_tighten` ends the standing exceptions a tightening makes unnecessary. Modelled on :mod:`agentteams.cli.adopt_merge_gate`.

**Governed workspace** (``enforce_decision_signing``, read from disk before the render, so a render that flips it
cannot escape): every new relaxation needs a decision row that is not a waiver, whose ``scope`` is exactly the action
id, whose effect is exactly this run's (``effect_relaxes`` = the action, or ``effect_grants`` = exactly the added
tokens), and that clears the destructive-action gate, whose elevated path demands the operator's Ed25519 signature
(an HMAC signature is valid but insufficient) and a traceable ``derives_from`` lineage. An unretracted HALT on the
instance, on any lineage ancestor or on the whole family blocks it (C-2). A standing relaxation (os-off, widening,
native-exec keep, runner switch, MCP auto-approval) is registered in the exception registry under the aggregate cap
with a :data:`SANDBOX_EXCEPTION_TTL_DAYS` sunset and a ``decision_sha256`` binding it to the decision row that cleared it.
Every later render that keeps it carries it over only on an entry that is active, has a present, unexpired
``expires``, and whose bound decision row is still in the log and re-verifies through the decision log's own
authenticity path (approved author, Ed25519 signature, lineage, hash chain); anything else is treated as lapsed
(fail-closed sunset; a freshly signed decision replaces it). All checks run before anything is consumed: a refusal
consumes nothing.

**Ungoverned workspace:** never refuses; the caller prints the ``SANDBOX RELAXATION`` notice
(``write_root_policy.warn_sandbox_relaxation``) and the records say ``notice-only``.

Rule 12 carve-outs (each is an audit target; see ``P15-governance.plan.md``): a ``sandbox-os-off`` that predates
governance (no registry entry was ever recorded) continues with a notice; ``sandbox-wasm-off`` is not standing;
ungoverned workspaces never refuse; ``gate-policy-weaken`` is not standing (the next render records the weaker
policy as the baseline, so the signed decision is spent once and nothing sunsets); the fixed native-exec exemption
never reaches the keep set; raising limits within ``LIMIT_BOUNDS`` mints no token; and a HALT on one instance of a family (``sandbox-os-off:goose``) also blocks its
siblings, because the family check matches every instance id (over-blocking only).
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

from agentteams.cli import security_gate
from agentteams.cli.decision_log import (
    CLEARING_VERDICTS,
    _assert_authorizing_row_is_authentic,
    _assert_decision_chain_intact,
    _decision_signing_active,
    _enforce_decision_signing,
    _read_decision_rows,
)
from agentteams.cli.decision_expiry import assert_unexpired, capped_by_expiry, expiry_problem
# _decision_binding binds a registry entry to the row that cleared it: the row's identity (signed payload plus
# signature; the unsigned `consumed` cell is excluded, so spending the row does not break the binding).
from agentteams.cli.decision_uses import USED_VERDICT, is_spent, row_identity as _decision_binding, used_identities
from agentteams.cli.effect_classifier import EffectClassifierError, requires_operator_signature
from agentteams.cli.exception_registry import (
    ExceptionRegistryError,
    active_relaxing_exceptions,
    assert_within_aggregate_cap,
    entries_for,
    list_exceptions,
    register_exception,
    retire_exception,
)
from agentteams.cli.sandbox_effects import (
    GATE_POLICY_WEAKEN,
    MCP_APPROVAL_AUTO,
    MODEL_SUBSTRATE_QUALIFIER,
    NATIVE_EXEC_KEEP,
    SANDBOX_OS_OFF,
    SANDBOX_RELAXATION_KINDS,
    SANDBOX_WASM_OFF,
    WASM_GRANT_WIDEN,
    WASM_TO_OS_SWITCH,
    action_id,
    relaxation_kind_of,
)
from agentteams.gate_policy import RecordedPolicy, weakens
from agentteams.sandbox_state import (
    MALFORMED_GATE_DIGEST,
    SandboxExceptions,
    SandboxState,
    keep_tokens,
    state_tokens,
)

#: The sunset of a standing sandbox exception (Rule 15(d)); a later render re-checks it and refuses once it lapses.
SANDBOX_EXCEPTION_TTL_DAYS = 90

#: The OS-off reasons that mean the operator's brief or argv turned the boundary off (not a profile default).
_OPERATOR_OFF_REASONS = frozenset({"brief", "cli"})
_ACTIVE = "active"
_HEX64 = re.compile(r"[0-9a-f]{64}")

#: How far ahead of now a signed row's date may lie (clock skew): a later date would stretch the Rule 15(d) sunset.
_FUTURE_SKEW = timedelta(days=1)


def _signed_at(row: dict[str, str]) -> datetime:
    """The signed date of a decision row (UTC), from which a sunset is counted; ValueError if unparseable.

    The same field the row's signature covers (``decision_log._decision_signature_values``: ``date``, else
    ``timestamp``), so an unsigned column can't stretch the sunset. A date alone is midnight UTC; a datetime without
    an offset is UTC.
    """
    raw = (row.get("date") or row.get("timestamp") or "").strip()
    stamp = datetime.fromisoformat(raw)
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=UTC)


def _signed_sunset(row: dict[str, str], ttl_days: int) -> datetime:
    """When *row*'s standing exception lapses: its signed date plus *ttl_days* (agentteams#595), or the row's
    ``expires_at`` when that is earlier; ValueError if undated."""
    return capped_by_expiry(_signed_at(row) + timedelta(days=ttl_days), row)


def _signed_lapse_reason(row: dict[str, str], now: datetime, ttl_days: int) -> str | None:
    """Why *row* is past its signed sunset (signed date + *ttl_days*) at *now*, or undated / future-dated; else None.

    The registry's own ``expires`` is unsigned (agentteams#595), so a standing exception is bounded by this too: it
    lapses at the earlier of the two, and at the row's signed ``expires_at`` (or refuses an unreadable one).
    """
    if (expired := expiry_problem(row, now=now)) is not None:
        return f"is bound to a decision row that {expired}"
    try:
        signed = _signed_at(row)
    except ValueError:
        return f"is bound to a row with an unreadable date {(row.get('date') or row.get('timestamp'))!r}"
    if signed > now + _FUTURE_SKEW:
        return f"is dated {signed.date().isoformat()}, in the future, which would stretch its sunset"
    sunset = _signed_sunset(row, ttl_days)
    if now >= sunset:
        return f"lapsed at {sunset.date().isoformat()} ({ttl_days} days after its signed decision)"
    return None


class SandboxRelaxationError(RuntimeError):
    """A sandbox relaxation is refused (fail-closed); the message names what to record or change."""


@dataclass(frozen=True)
class Relaxation:
    """One sandbox relaxation a render makes.

    Attributes:
        kind: One of :data:`~agentteams.cli.sandbox_effects.SANDBOX_RELAXATION_KINDS`.
        qualifier: A framework id, ``model-substrate``, or an agent slug (``wasm-to-os-switch``).
        grants: ``wasm-grant-widen`` / ``native-exec-keep``: exactly the tokens concerned (added ones when new).
        standing: Whether it persists across renders (and so needs a registry entry and a sunset).
        continuing: True when an earlier render already made it: it is checked against the registry, not a new row.
    """

    kind: str
    qualifier: str
    grants: tuple[str, ...] = ()
    standing: bool = True
    continuing: bool = False

    @property
    def action(self) -> str:
        """The gate action id, ``<kind>:<qualifier>``."""
        return action_id(self.kind, self.qualifier)


def _pair(exceptions: tuple[SandboxExceptions | None, SandboxExceptions] | None
          ) -> tuple[SandboxExceptions | None, SandboxExceptions | None]:
    return exceptions if exceptions is not None else (None, None)


def plan_relaxations(old: SandboxState | None, new: SandboxState, *, framework_id: str, profile_would_emit: bool,
                     exceptions: tuple[SandboxExceptions | None, SandboxExceptions] | None = None
                     ) -> list[Relaxation]:
    """Return the relaxations ``new`` makes over ``old``, new ones and continuing standing ones.

    Args:
        old: The previous state (:func:`~agentteams.sandbox_state.previous_sandbox_state`), or None.
        new: The state this render emits.
        framework_id: The framework being rendered (the qualifier of the framework-wide kinds).
        profile_would_emit: Whether the privilege profile would emit an OS boundary were it not switched off.
        exceptions: ``(previous, new)`` gate inputs (native-exec keep set, runner program modes, MCP auto-approval),
            or None.

    Returns:
        The relaxations in a stable order. Continuing ``wasm-to-os-switch`` entries are candidates (every agent on
        ``sandbox: os``); :func:`authorize` keeps only those the registry shows were switched. ``mcp-approval-auto``
        is new when ``new`` turns auto-approval on and the previous record did not (an absent record reads as off),
        and continuing while both have it on. ``gate-policy-weaken`` (never standing, never continuing) is planned
        when the new gate policy is weaker than the recorded one (:func:`~agentteams.gate_policy.weakens`: a class
        no longer denied, ``fail_closed_tools`` turned off, or the recorded policy removed), or when the previous
        or another team dir's record is weakened likewise, or any installed gate (any framework) pins a digest no
        reachable record explains and this render does not reproduce (or a malformed one): unprovable, so gated
        (fail closed; :func:`gate_policy_weakenings`). A tightening, an equal policy or a first policy plans nothing.

    Raises:
        ValueError: A malformed slug, framework id or grant mount.
    """
    old_exc, new_exc = _pair(exceptions)
    out: list[Relaxation] = []
    if not new.os:
        if old is not None and old.os:
            out.append(Relaxation(SANDBOX_OS_OFF, framework_id))
        elif old is None and profile_would_emit and new.os_reason in _OPERATOR_OFF_REASONS:
            out.append(Relaxation(SANDBOX_OS_OFF, framework_id))
        elif old is not None and profile_would_emit:
            out.append(Relaxation(SANDBOX_OS_OFF, framework_id, continuing=True))
    if not new.wasm and old is not None and old.wasm:
        out.append(Relaxation(SANDBOX_WASM_OFF, framework_id, standing=False))
    if new.model_substrate != "on" and old is not None and old.model_substrate == "on":
        out.append(Relaxation(SANDBOX_WASM_OFF, MODEL_SUBSTRATE_QUALIFIER, standing=False))
    for kind, before, after in ((WASM_GRANT_WIDEN, state_tokens(old), state_tokens(new)),
                                (NATIVE_EXEC_KEEP, keep_tokens(old, old_exc), keep_tokens(new, new_exc))):
        if after - before:
            out.append(Relaxation(kind, framework_id, grants=tuple(sorted(after - before))))
        if after & before:
            out.append(Relaxation(kind, framework_id, grants=tuple(sorted(after & before)), continuing=True))
    if new_exc is not None:
        switched = old_exc.wasm_programs - new_exc.wasm_programs if old_exc is not None else frozenset()
        out += [Relaxation(WASM_TO_OS_SWITCH, a) for a in sorted(switched)]
        out += [Relaxation(WASM_TO_OS_SWITCH, a, continuing=True) for a in sorted(new_exc.os_programs - switched)]
        if new_exc.mcp_approval_auto:
            was_on = old_exc is not None and old_exc.mcp_approval_auto
            out.append(Relaxation(MCP_APPROVAL_AUTO, framework_id, continuing=was_on))
    if gate_policy_weakenings(old_exc, new_exc):
        out.append(Relaxation(GATE_POLICY_WEAKEN, framework_id, standing=False))
    return out


def _weakening_detail(before: RecordedPolicy, after: RecordedPolicy | None) -> str:
    """What re-pinning ``after`` drops relative to the recorded ``before`` (a weakening, per ``weakens``)."""
    if after is None:
        return (f"gate verdict policy removed: the recorded .agentteams/gate-policy.json (sha256 {before.sha256[:12]}) "
                "is gone, so its deny classes return to the default verdicts.")
    dropped = sorted(before.deny - after.deny)
    parts = [f"no longer denies {dropped}"] if dropped else []
    if before.fail_closed_tools and not after.fail_closed_tools:
        parts.append("fail_closed_tools turned off")
    return f"gate verdict policy weakened (sha256 {before.sha256[:12]} -> {after.sha256[:12]}): {'; '.join(parts)}."


def gate_policy_weakenings(old_exc: SandboxExceptions | None, new_exc: SandboxExceptions | None) -> list[str]:
    """Return why this render's gate policy is, or cannot be proved not to be, weaker than a previous one (#456).

    Every reachable previous policy is judged: the own record and other team dirs' records semantically
    (:func:`~agentteams.gate_policy.weakens`), and each digest an installed gate pins that no record explains by
    sha256 alone (it must equal this render's; a malformed one never does). Fail closed (@security F2).

    Args:
        old_exc: The previous gate inputs (with the transient ``pinned_digests`` / ``other_policies``), or None.
        new_exc: This render's gate inputs, or None.

    Returns:
        One notice line per weakening; empty for a tightening, an equal policy or a first policy.
    """
    new = new_exc.gate_policy if new_exc is not None else None
    if old_exc is None:
        return []
    known = ([old_exc.gate_policy] if old_exc.gate_policy is not None else []) + sorted(
        (p for p in old_exc.other_policies if p != old_exc.gate_policy), key=lambda p: p.sha256)
    out = [_weakening_detail(p, new) for p in known if weakens(p, new)]
    explained = {p.sha256 for p in known}
    now = f"this render pins sha256 {new.sha256[:12]}" if new is not None else "this render pins no policy"
    for digest in sorted(old_exc.pinned_digests - explained):
        if digest == MALFORMED_GATE_DIGEST:
            out.append("gate verdict policy changed: the previous policy is unknown (no build-log record); an "
                       f"installed gate's _GATE_POLICY_SHA256 line is malformed; {now}.")
        elif new is None or new.sha256 != digest:
            out.append("gate verdict policy changed: the previous policy is unknown (no build-log record); the "
                       f"installed gate records sha256 {digest[:12]}; {now}.")
    return out


def _split(cell: str) -> set[str]:
    return {p.strip().lower() for p in re.split(r"[;,]", cell or "") if p.strip()}


def _entry_tokens(entry: dict) -> set[str]:
    effect = entry.get("effect") if isinstance(entry.get("effect"), dict) else {}
    grants = effect.get("grants")
    return {str(g).lower() for g in grants} if isinstance(grants, list) else set()


def _shape(r: Relaxation) -> str:
    """The decision-row shape the refusal tells the operator to record."""
    effect = (f"effect_grants={';'.join(r.grants)}" if r.kind in (WASM_GRANT_WIDEN, NATIVE_EXEC_KEEP)
              else f"effect_relaxes={r.action}")
    alternative = {MCP_APPROVAL_AUTO: " (or drop the codex:wasm-auto-approve host feature, which keeps the prompt)",
                   GATE_POLICY_WEAKEN: f" (or {_way_back(r)})"}.get(r.kind, "")
    return (f"record a PASS row signed with the operator's Ed25519 key (--sign-decision): action_reviewed={r.action}, "
            f"scope={r.action}, {effect}, derives_from=<a recorded decision id>{alternative}")


def _check_new(team_dir: Path, r: Relaxation) -> dict[str, str]:
    """Run every check for a new relaxation without consuming anything; return the matched row."""
    relaxation_action, relaxation_family = r.action, r.kind
    if security_gate._latest_security_waiver(team_dir, action=relaxation_action) is not None:
        raise SandboxRelaxationError(f"a waiver cannot authorize '{relaxation_action}'; {_shape(r)}")
    row = security_gate._latest_security_decision(team_dir, action=relaxation_action)
    if row is None:
        raise SandboxRelaxationError(
            f"'{relaxation_action}' relaxes a sandbox and this workspace is governed (enforce_decision_signing), "
            f"but references/security-decisions.log.csv has no unconsumed decision for it; {_shape(r)}")
    if (row.get("scope") or "").strip().lower() != relaxation_action:
        raise SandboxRelaxationError(f"the '{relaxation_action}' decision must carry scope={relaxation_action} exactly")
    granted, relaxed = _split(row.get("effect_grants") or ""), _split(row.get("effect_relaxes") or "")
    if r.kind in (WASM_GRANT_WIDEN, NATIVE_EXEC_KEEP):
        wanted, also = set(r.grants), sorted(relaxed - {relaxation_action})
        if granted != wanted or also:
            raise SandboxRelaxationError(
                f"the '{relaxation_action}' decision must grant exactly this run's tokens (extra in decision: "
                f"{sorted(granted - wanted) or 'none'}; missing from decision: {sorted(wanted - granted) or 'none'}"
                f"{f'; it also relaxes {also}' if also else ''})")
    elif relaxed != {relaxation_action} or granted:
        raise SandboxRelaxationError(
            f"the '{relaxation_action}' decision must carry effect_relaxes={relaxation_action} exactly and no "
            f"effect_grants (effect_relaxes: {sorted(relaxed) or 'none'}; effect_grants: {sorted(granted) or 'none'})")
    try:
        exception = requires_operator_signature(row, kind="decision")
    except EffectClassifierError as exc:
        raise SandboxRelaxationError(f"the '{relaxation_action}' decision is inconsistent: {exc}") from exc
    if not exception:  # unreachable while the classifier's sandbox axis holds; fail closed if it ever drifts
        raise SandboxRelaxationError(f"the '{relaxation_action}' decision does not classify as an exception")
    # C-2 over the family too: a HALT on any instance (`sandbox-os-off:goose`) also blocks `sandbox-os-off:claude`.
    security_gate._assert_no_unretracted_halt(team_dir, action=relaxation_family)
    security_gate._assert_destructive_action_allowed(team_dir, action=relaxation_action, consume=False)
    # #616 over the family too: a retracted HALT on a sibling instance voids this older row as well.
    security_gate._assert_newest_clearance_not_void(team_dir, action=relaxation_action, also=(relaxation_family,))
    return row


def _unbound_reason(team_dir: Path, entry: dict, *, now: datetime, ttl_days: int,
                   halt_ids: tuple[str, ...] | None = None) -> str | None:
    """Why an active registry entry may NOT carry its relaxation over (S1), or None when it may.

    It may only when its ``expires`` is present (an expiry-less entry never lapses, so it is refused) and its
    ``decision_sha256`` names a row still in the decisions log that re-verifies now through
    :func:`~agentteams.cli.decision_log._assert_authorizing_row_is_authentic` (approved author, the operator's
    Ed25519 signature, traceable lineage) with the log's hash chain intact. That row's signed date also bounds it
    (agentteams#595): it lapses *ttl_days* after it, whatever the unsigned ``expires`` says, and an entry ``issued``
    before the row was signed is refused. Raises when the log is unreadable or its chain is broken (fail-closed).

    Args:
        team_dir: The governed team directory.
        entry: The registry entry.
        now: Reference time (UTC).
        ttl_days: The calling gate's sunset, counted from the bound row's signed date.
        halt_ids: The further ids the calling gate's HALT checks cover, which a retraction on voids the entry too
            (default: the family, the entry action's part before its first colon).

    Returns:
        The reason, or None when the entry carries over.

    Raises:
        RuntimeError: The decisions log is unreadable or its chain is broken, or a HALT the gate checks is open.
    """
    if not str(entry.get("expires") or "").strip():
        return "records no expiry"
    binding = str(entry.get("decision_sha256") or "").strip().lower()
    if not _HEX64.fullmatch(binding):
        return "is not bound to a decision row"
    read = _read_decision_rows(team_dir)
    if read is None:
        return "is bound to a decision row, but the decisions log is gone"
    rows, fieldnames = read
    _assert_decision_chain_intact(rows, fieldnames)
    # A row with a '|' in a signed field raises here: a malformed log refuses the carry-over (fail-closed).
    matches = [i for i, row in enumerate(rows) if _decision_binding(row) == binding]
    if not matches:
        return "is bound to a decision row that is no longer in the decisions log"
    row = rows[matches[-1]]
    verdict = (row.get("verdict") or row.get("status") or "").strip().upper()
    if verdict not in CLEARING_VERDICTS or (verdict == "CONDITIONAL PASS" and
                                       (row.get("conditions_verified") or "").strip().lower() != "verified"):
        return f"is bound to a decision row whose verdict is {verdict or 'empty'}"
    try:
        _assert_authorizing_row_is_authentic(row, output_dir=team_dir, signing_active=_decision_signing_active(
            fieldnames), action=str(entry.get("action") or ""))
    except RuntimeError as exc:
        return f"is bound to a decision row that no longer verifies ({exc})"
    entry_action = str(entry.get("action") or "")
    also = (entry_action.split(":", 1)[0],) if halt_ids is None else halt_ids
    try:   # #616: a HALT retraction after the bound row voids it; the operator re-issues the decision
        security_gate._assert_not_older_than_a_retraction(team_dir, read, action=entry_action, index=matches[-1],
                                                          also=also)
    except security_gate.OpenHaltError:
        raise   # an open HALT refuses as a HALT, never reads as a lapse
    except RuntimeError as exc:
        return f"is bound to a decision row a later HALT retraction voids ({exc})"
    lapse = _signed_lapse_reason(row, now, ttl_days)
    if lapse is not None:
        return lapse
    issued = str(entry.get("issued") or "").strip()
    if issued:
        try:
            stamp = datetime.fromisoformat(issued)
        except ValueError:
            return f"records an unreadable issued time {issued!r}"
        stamp = stamp if stamp.tzinfo else stamp.replace(tzinfo=UTC)
        if stamp < _signed_at(row) - _FUTURE_SKEW:
            return f"records being issued at {issued}, before its decision row was signed"
    return None


def _assert_not_halted(team_dir: Path, r: Relaxation) -> None:
    """C-2 on a carry-over: an unretracted HALT on the family or the exact action ends a standing relaxation.

    The carry-over skips :func:`_check_new`, so it repeats its HALT checks (as :func:`_spent_off_row` does). The
    registry entry is left as it is: a ``HALT-RETRACTED`` row restores the carry-over.
    """
    relaxation_action, relaxation_family = r.action, r.kind
    try:
        security_gate._assert_no_unretracted_halt(team_dir, action=relaxation_family)
        security_gate._assert_no_unretracted_halt(team_dir, action=relaxation_action)
    except RuntimeError as exc:
        raise SandboxRelaxationError(f"{r.action}: an unretracted HALT ends this standing relaxation (C-2); retract "
                                     f"it or turn the relaxation off. {exc}") from exc


def _standing(team_dir: Path, r: Relaxation, now: datetime) -> tuple[str, object]:
    """Classify a continuing relaxation against the registry.

    Returns ``("active", entries)``, ``("pre-governance", None)``, ``("skip", None)`` or
    ``("refuse", (message, lapsed_ids))``. Raises :class:`SandboxRelaxationError` instead of returning
    ``"active"`` or ``"pre-governance"`` while an unretracted HALT names the relaxation (C-2).
    """
    entries = entries_for(team_dir, r.action)
    active = active_relaxing_exceptions({"exceptions": entries}, now=now)
    unbound = {}
    for e in active:
        why = _unbound_reason(team_dir, e, now=now, ttl_days=SANDBOX_EXCEPTION_TTL_DAYS)
        if why is not None:
            unbound[e.get("id")] = why
            print(f"  !  sandbox exception {e.get('id')} for {r.action} {why}; it cannot carry the relaxation over",
                  file=sys.stderr)
    active = [e for e in active if e.get("id") not in unbound]   # unbound counts as lapsed (S1)
    open_ids = [e.get("id") for e in entries if (e.get("status") or _ACTIVE).strip().lower() == _ACTIVE]
    lapsed = [i for i in open_ids if i not in {e.get("id") for e in active}]
    if r.grants:
        covered = set().union(*(_entry_tokens(e) for e in active))
        missing = sorted(set(r.grants) - covered)
        if not missing:
            _assert_not_halted(team_dir, r)
            return "active", [e for e in active if _entry_tokens(e) & set(r.grants)]
        ever = set().union(*(_entry_tokens(e) for e in entries))
        if set(missing) & ever:
            return "refuse", (f"the exception for {r.action} covering {missing} has lapsed; re-sign a decision or "
                              "remove the grant", lapsed)
        return "refuse", (f"{r.action} continues for {missing}, which no exception records (only sandbox-os-off "
                          "can predate governance); re-sign a decision or remove the grant", lapsed)
    if active:
        _assert_not_halted(team_dir, r)
        return "active", [active[-1]]
    if r.kind == WASM_TO_OS_SWITCH and not open_ids:
        return "skip", None  # never switched under governance, or switched back (the entry retired)
    if entries:
        named = ", ".join(str(i) for i in (lapsed or [e.get("id") for e in entries]))
        return "refuse", (f"exception {named} for {r.action} has lapsed; re-sign a decision or {_way_back(r)}", lapsed)
    if r.kind == SANDBOX_OS_OFF:
        _assert_not_halted(team_dir, r)
        return "pre-governance", None
    return "refuse", (f"{r.action} continues but no exception was ever recorded for it (only sandbox-os-off can "
                      f"predate governance); re-sign a decision or {_way_back(r)}", lapsed)


def _way_back(r: Relaxation) -> str:
    """The undo step a refusal names (drop the token for auto-approval, keep the policy for a weakening)."""
    if r.kind == MCP_APPROVAL_AUTO:
        return "drop the codex:wasm-auto-approve host feature"
    if r.kind == GATE_POLICY_WEAKEN:
        return "keep or restore the recorded .agentteams/gate-policy.json, which needs no decision"
    return "turn the sandbox back on"


def excuse_stale_evidence(team_dir: Path, old: SandboxState | None, stale: frozenset[str], *,
                          framework_id: str) -> SandboxState | None:
    """Return the previous state the gate plans against, turning back on each stale key the operator never excused.

    ``sandbox_state.recorded_sandbox_state`` makes the build-log record the previous state and reports the keys
    whose leftover boundary files still say "on" (P17: an off render leaves ``sandbox/confine-run.sh`` and the
    installed ``agentteams_wasm`` server). Ungoverned, the record stands (nothing is gated; no repeated notice). In
    a governed workspace a stale key is excused only by the operator's authorization of that very off state, so a
    rewritten record alone steps around nothing (Rule 12): ``os`` by an active, bound ``sandbox-os-off:<fw>``
    exception (:func:`standing_authorization`), ``wasm`` by the newest ``sandbox-wasm-off:<fw>`` decision row being
    spent and still re-verifying (approved author, the operator's Ed25519 signature, lineage, intact chain).
    Anything else, or any read failure, keeps the evidence: "was on" (fail closed).

    Args:
        team_dir: The team directory (decisions log, exception registry).
        old: The record-authoritative previous state, or None.
        stale: The keys whose evidence disagrees with the record (a subset of ``{"os", "wasm"}``).
        framework_id: The framework being rendered.

    Returns:
        ``old`` with every unexcused stale key on (``old`` itself when nothing is stale or ungoverned).

    Raises:
        Nothing: an unreadable log or registry leaves the key on.
    """
    if old is None or not stale or not _enforce_decision_signing(team_dir):
        return old
    os_on = "os" in stale and not _covered_by_exception(team_dir, framework_id)
    wasm_on = "wasm" in stale and not _spent_off_decision(team_dir, action_id(SANDBOX_WASM_OFF, framework_id))
    return replace(old, os=old.os or os_on, wasm=old.wasm or wasm_on)


def _covered_by_exception(team_dir: Path, framework_id: str) -> bool:
    """Whether an active, bound ``sandbox-os-off:<fw>`` exception covers the off state (never raises)."""
    try:
        standing_authorization(team_dir, SANDBOX_OS_OFF, framework_id)
    except SandboxRelaxationError:
        return False
    return True


def _spent_off_row(team_dir: Path, action: str) -> dict[str, str]:
    """The newest decision row scoped exactly to ``action``, when it is consumed and still re-verifies.

    The one implementation behind :func:`_spent_off_decision` (the stale-evidence excuse) and the public
    :func:`spent_off_decision`.

    Raises:
        RuntimeError, OSError, ValueError: Naming the first check that failed.
    """
    read = _read_decision_rows(team_dir)
    if read is None:
        raise RuntimeError("no decisions log")
    rows, fieldnames = read
    _assert_decision_chain_intact(rows, fieldnames)
    mine = [i for i, row in enumerate(rows) if (row.get("scope") or "").strip().lower() == action
            and (row.get("verdict") or row.get("status") or "").strip().upper() != USED_VERDICT]
    if not mine:
        raise RuntimeError(f"no decision row is scoped to {action}")
    row = rows[mine[-1]]
    verdict = (row.get("verdict") or row.get("status") or "").strip().upper()
    if not is_spent(row, used_identities(rows)):   # its `consumed` cell, or a USED row recording its identity
        raise RuntimeError(f"the newest {action} decision is not marked consumed")
    if verdict not in CLEARING_VERDICTS:
        raise RuntimeError(f"the newest {action} decision does not authorize ({verdict or 'no verdict'})")
    if verdict == "CONDITIONAL PASS" and (row.get("conditions_verified") or "").strip().lower() != "verified":
        # the same bar as _unbound_reason: `consumed` is unsigned, so it cannot vouch for one
        raise RuntimeError(f"the newest {action} decision is a CONDITIONAL PASS whose conditions are not verified")
    _assert_authorizing_row_is_authentic(row, output_dir=team_dir, signing_active=_decision_signing_active(
        fieldnames), action=action)
    assert_unexpired(row, action=action)   # the off state a clearance left behind ends when the clearance expires
    # C-2: this excuse skips authorize(), so it repeats authorize()'s HALT checks (family and exact action).
    relaxation_action, relaxation_family = action, action.split(":", 1)[0]
    security_gate._assert_no_unretracted_halt(team_dir, action=relaxation_family)
    security_gate._assert_no_unretracted_halt(team_dir, action=relaxation_action)
    # #616: a spent row older than an accepted HALT retraction no longer excuses anything; it is re-issued after it.
    security_gate._assert_not_older_than_a_retraction(team_dir, read, action=action, index=mine[-1],
                                                      also=(relaxation_family,))
    return row


def _spent_off_decision(team_dir: Path, action: str) -> bool:
    """Whether the newest decision row scoped exactly to ``action`` is consumed and still re-verifies (never raises)."""
    try:
        _spent_off_row(team_dir, action)
    except (RuntimeError, OSError, ValueError):
        return False
    return True


#: A multi-segment filesystem path in a message: POSIX or Windows, doubled separators (an ``OSError`` repr), segments
#: with spaces (a user name like ``Jane Doe``). It stops at quotes, colons and punctuation, so prose is kept.
_PATH_RE = re.compile(r"""(?:[A-Za-z]:)?(?:[\\/]+[^\\/'"\n:;,()]+){2,}[\\/]*""")
#: The longest public refusal reason (a message leaves the process).
_PUBLIC_REASON_MAX = 400


def _public_reason(exc: BaseException) -> str:
    """An exception's message with filesystem paths removed (a refusal reason leaves the process; Rule S-8)."""
    return _PATH_RE.sub("<path>", str(exc))[:_PUBLIC_REASON_MAX] or type(exc).__name__


def spent_off_decision(team_dir: Path, framework_id: str) -> str:
    """The id of the operator's spent ``sandbox-wasm-off:<framework_id>`` decision, read-only (#574).

    A public equivalent of the check this module uses to excuse stale WASM evidence. It succeeds only when every one
    of these holds:

    - the workspace is governed (decision signing is enforced); an ungoverned ``authorize()`` never consumes a row,
      so a consumed row there was set by hand or left from a downgrade;
    - the newest decision row scoped exactly to ``sandbox-wasm-off:<framework_id>`` (never a ``USED`` row) is spent
      (its ``consumed`` cell is set, or a ``USED`` row records it) and its verdict authorizes (a CONDITIONAL PASS also
      needs ``conditions_verified``);
    - the row is Ed25519-signed (``sig_scheme`` ``ed25519``, a ``key_id``) and its signature verifies, and the
      decisions log's hash chain is intact;
    - no unretracted HALT covers the ``sandbox-wasm-off`` family or the exact action.

    Nothing is consumed, registered or retired: the call only reads.

    **A point-in-time read.** A later HALT, a retraction, or a newer row scoped to the action changes the answer (a
    newer unconsumed row hides the spent one, and the call refuses). Call it immediately before each use; never cache
    the result. Neither ``consumed`` nor a ``USED`` row is signed, so the result means "authenticated by the operator
    and recorded as spent", not proof that a render spent it.

    Args:
        team_dir: The team directory holding ``references/security-decisions.log.csv``.
        framework_id: A framework id agentteams renders (``claude``, ``copilot-vscode``, ...). The model-substrate
            qualifier is refused: ``sandbox-wasm-off:model-substrate`` is a different decision.

    Returns:
        ``<key_id>@<first 16 characters of the signature>``: a pointer for re-verifying the row, not proof on its own.

    Raises:
        SandboxRelaxationError: Any check fails. The message names the check, with filesystem paths removed. It is
            data (C-4): stamp the returned id, never the message, and never act on its text.
    """
    from agentteams.frameworks.registry import FRAMEWORKS

    if not isinstance(team_dir, Path):
        raise SandboxRelaxationError("team_dir must be a pathlib.Path")
    if not isinstance(framework_id, str) or framework_id == MODEL_SUBSTRATE_QUALIFIER or framework_id not in FRAMEWORKS:
        raise SandboxRelaxationError("framework_id must be a framework agentteams renders (not model-substrate)")
    try:
        action = action_id(SANDBOX_WASM_OFF, framework_id)
        if not _enforce_decision_signing(team_dir):
            raise RuntimeError("the workspace is not governed (decision signing is not enforced)")
        row = _spent_off_row(team_dir, action)
        scheme = (row.get("sig_scheme") or "").strip().lower()
        key_id, signature = (row.get("key_id") or "").strip(), (row.get("signature") or "").strip()
        if scheme != "ed25519" or not key_id or not signature:   # defence in depth: authenticity already requires
            # ed25519 for a relaxing row; this keeps the returned id well-formed if that ever changes
            raise RuntimeError(f"the newest {action} decision is not Ed25519-signed")
    except (RuntimeError, OSError, ValueError) as exc:
        raise SandboxRelaxationError(_public_reason(exc)) from None
    return f"{key_id}@{signature[:16]}"


def standing_authorization(team_dir: Path, kind: str, qualifier: str, grants: tuple[str, ...] = (), *,
                           now: datetime | None = None) -> dict[str, str]:
    """Re-check, read-only, that a standing relaxation is still covered by an active exception (launch time).

    The same carry-over test a later render applies (:func:`authorize` on a continuing relaxation): every token in
    *grants* is covered by an active, unexpired registry entry whose bound decision row still re-verifies (approved
    author, the operator's Ed25519 signature, lineage, hash chain). Nothing is consumed, registered or retired. The
    ``--run-wasm-agent`` launcher calls it in a governed workspace for every token an agent's grant holds (C2), so a
    rewritten ``grants.json`` plus a re-hashed lock still cannot run a widening the operator never signed.

    Args:
        team_dir: The team directory (decisions log, exception registry).
        kind: A standing kind (``wasm-grant-widen``, ``native-exec-keep``, ``sandbox-os-off``, ...).
        qualifier: The action qualifier (a framework id or agent slug).
        grants: The tokens that must be covered (grant kinds).
        now: Reference time (defaults to now, UTC).

    Returns:
        The ``active-exception`` record (``kind``, ``action``, ``authorization``, ``exception_id``).

    Raises:
        SandboxRelaxationError: Not covered (never recorded, lapsed, unbound), or the registry or decisions log is
            unreadable or broken (fail-closed).
    """
    r = Relaxation(kind, qualifier, grants=tuple(sorted(grants)), continuing=True)
    try:
        status, detail = _standing(team_dir, r, now or datetime.now(UTC))
    except (ExceptionRegistryError, RuntimeError, OSError, ValueError) as exc:
        raise SandboxRelaxationError(str(exc)) from exc
    if status != "active":
        message = detail[0] if status == "refuse" else f"{r.action} has no active exception"  # type: ignore[index]
        raise SandboxRelaxationError(f"{message}. {_shape(r)}")
    entries = list(detail)  # type: ignore[call-overload]
    return _record(r, "active-exception", exception_id=";".join(str(e.get("id")) for e in entries))


def _record(r: Relaxation, authorization: str, **extra: str) -> dict[str, str]:
    return {"kind": r.kind, "action": r.action, "authorization": authorization,
            **{k: v for k, v in extra.items() if v}}


def authorize(team_dir: Path, relaxations: list[Relaxation], *, consume: bool,
              now: datetime | None = None) -> list[dict[str, str]]:
    """Clear this render's sandbox relaxations, or refuse.

    Args:
        team_dir: The team directory (decisions log, exception registry, signing switch).
        relaxations: From :func:`plan_relaxations`.
        consume: True to consume the matched decision rows and register standing exceptions; False (dry run) checks
            only and writes nothing.
        now: Reference time (defaults to now, UTC).

    Returns:
        One record per relaxation for ``manifest["sandbox_relaxations"]``: ``kind``, ``action``, ``authorization``
        (``ed25519-decision`` | ``notice-only`` | ``pre-governance`` | ``active-exception``) and, when known,
        ``exception_id``, ``decision_date``, ``key_id``, ``signature_prefix``. Identifiers only.

    Raises:
        SandboxRelaxationError: Any condition fails; nothing was consumed.
    """
    try:
        return _authorize(team_dir, relaxations, consume=consume, now=now or datetime.now(UTC))
    except SandboxRelaxationError:
        raise
    except (ExceptionRegistryError, RuntimeError, OSError, ValueError) as exc:
        raise SandboxRelaxationError(str(exc)) from exc


def _authorize(team_dir: Path, relaxations: list[Relaxation], *, consume: bool,
               now: datetime) -> list[dict[str, str]]:
    if not _enforce_decision_signing(team_dir):
        return [_record(r, "notice-only") for r in relaxations
                if not (r.continuing and r.kind == WASM_TO_OS_SWITCH)]
    records: dict[int, dict[str, str]] = {}
    fresh: list[tuple[int, Relaxation, list[str]]] = []  # (index, relaxation, lapsed ids it replaces)
    for i, r in enumerate(relaxations):
        if not r.continuing:
            fresh.append((i, r, []))
            continue
        status, detail = _standing(team_dir, r, now)
        if status == "active":
            entries = list(detail)  # type: ignore[call-overload]
            for entry in entries:
                print(f"  ·  sandbox relaxation {r.action} continues under exception {entry.get('id')} "
                      f"(expires {entry.get('expires') or 'never'})", file=sys.stderr)
            records[i] = _record(r, "active-exception", exception_id=";".join(str(e.get("id")) for e in entries))
        elif status == "pre-governance":
            print(f"  !  SANDBOX RELAXATION: {r.action} predates sandbox governance (no exception was ever "
                  "recorded for it) and continues without a signature; turning the sandbox back on ends it (a signed "
                  "decision is not read on this path).", file=sys.stderr)
            records[i] = _record(r, "pre-governance")
        elif status == "refuse":
            message, lapsed = detail  # type: ignore[misc]
            if security_gate._latest_security_decision(team_dir, action=r.action) is None:
                raise SandboxRelaxationError(f"{message}. {_shape(r)}")
            fresh.append((i, r, list(lapsed)))  # a freshly signed decision replaces the lapsed exception
    rows = {i: _check_new(team_dir, r) for i, r, _ in fresh}
    for i, r, _ in fresh:   # a stale new row would otherwise get a fresh sunset (agentteams#595)
        stale = _signed_lapse_reason(rows[i], now, SANDBOX_EXCEPTION_TTL_DAYS) if r.standing else None
        if stale is not None:
            raise SandboxRelaxationError(f"the newest decision for {r.action} {stale}; the operator re-signs it")
    standing = [(i, r, lapsed) for i, r, lapsed in fresh if r.standing]
    retiring = [x for _, _, lapsed in standing for x in lapsed]
    if standing:
        assert_within_aggregate_cap(team_dir, adding=len(standing), now=now, retiring=retiring)
    for i, r, lapsed in fresh:
        row = rows[i]
        entry_id = f"{r.action}@{(row.get('signature') or '').strip()[:16]}" if r.standing else ""
        if consume:
            relaxation_action = r.action
            security_gate._assert_destructive_action_allowed(team_dir, action=relaxation_action, consume=True)
            for old_id in lapsed:
                retire_exception(team_dir, old_id, reason=f"replaced by {entry_id or 'a new decision'}")
            if r.standing:
                register_exception(team_dir, {
                    "id": entry_id, "action": r.action, "kind": r.kind, "scope": r.action, "relaxing": True,
                    "effect": {"grants": list(r.grants)} if r.grants else {"relaxes": [r.action]},
                    "lineage": sorted(_split(row.get("derives_from") or "")),
                    "issued": now.isoformat(),
                    "expires": _signed_sunset(row, SANDBOX_EXCEPTION_TTL_DAYS).isoformat(),
                    "decision_key_id": (row.get("key_id") or "").strip(),
                    "decision_sha256": _decision_binding(row),
                }, now=now)
        records[i] = _record(r, "ed25519-decision", exception_id=entry_id,
                             decision_date=(row.get("timestamp") or row.get("date") or "").strip(),
                             key_id=(row.get("key_id") or "").strip(),
                             signature_prefix=(row.get("signature") or "").strip()[:16])
    return [records[i] for i in sorted(records)]


def _ended(entry: dict, new: SandboxState, framework_id: str, new_exc: SandboxExceptions | None) -> str | None:
    """Return why an active sandbox exception no longer applies under ``new``, or None while it still does."""
    action = str(entry.get("action") or "").strip().lower()
    kind = relaxation_kind_of(action)
    qualifier = action.split(":", 1)[1] if ":" in action else ""
    if kind == SANDBOX_OS_OFF and qualifier == framework_id and new.os:
        return "the OS sandbox is back on"
    if kind == WASM_GRANT_WIDEN and qualifier == framework_id and not _entry_tokens(entry) & state_tokens(new):
        return "the WASM grant it widened was removed"
    if kind == NATIVE_EXEC_KEEP and qualifier == framework_id and not _entry_tokens(entry) & keep_tokens(new, new_exc):
        return "no agent it covered keeps native exec"
    if kind == WASM_TO_OS_SWITCH and new_exc is not None:
        if qualifier in new_exc.wasm_programs:
            return "the runner program is back on sandbox: wasm"
        if qualifier not in new_exc.os_programs:
            return "the agent no longer has a runner program"
    if (kind == MCP_APPROVAL_AUTO and qualifier == framework_id and new_exc is not None
            and not new_exc.mcp_approval_auto):
        return "the agentteams_wasm table is back on prompt approval"
    return None


def retire_on_tighten(team_dir: Path, old: SandboxState | None, new: SandboxState, *, framework_id: str,
                      exceptions: tuple[SandboxExceptions | None, SandboxExceptions] | None = None,
                      dry_run: bool) -> list[str]:
    """Flip each active sandbox exception that ``new`` no longer needs to ``sunset`` (strictly tightening).

    What ended is read from the registry and ``new`` (OS back on, a widened grant or keep entry removed, an agent back
    on ``sandbox: wasm`` or off the runner, the ``agentteams_wasm`` table back on ``prompt``); ``old`` is accepted for
    symmetry with :func:`plan_relaxations`.

    Args:
        team_dir: The team directory (exception registry).
        old: The previous state (unused; see above).
        new: The state this render emits.
        framework_id: The framework being rendered (only its own framework-wide entries are retired).
        exceptions: ``(previous, new)`` gate inputs, or None.
        dry_run: True to report without writing.

    Returns:
        The retired (or, under ``dry_run``, retirable) exception ids.

    Raises:
        SandboxRelaxationError: The registry is unreadable or malformed.
    """
    del old  # tightening is decided from the registry and the new state alone
    _, new_exc = _pair(exceptions)
    retired: list[str] = []
    try:
        for entry in list_exceptions(team_dir):
            if not isinstance(entry, dict) or (entry.get("status") or _ACTIVE).strip().lower() != _ACTIVE:
                continue
            if relaxation_kind_of(str(entry.get("action") or "")) not in SANDBOX_RELAXATION_KINDS:
                continue
            reason = _ended(entry, new, framework_id, new_exc)
            if reason is None:
                continue
            if not dry_run:
                retire_exception(team_dir, str(entry.get("id")), reason=reason)
            retired.append(str(entry.get("id")))
    except (ExceptionRegistryError, ValueError) as exc:
        raise SandboxRelaxationError(str(exc)) from exc
    return retired


__all__ = [
    "SANDBOX_EXCEPTION_TTL_DAYS",
    "Relaxation",
    "SandboxRelaxationError",
    "authorize",
    "excuse_stale_evidence",
    "gate_policy_weakenings",
    "plan_relaxations",
    "retire_on_tighten",
    "spent_off_decision",
    "standing_authorization",
]
