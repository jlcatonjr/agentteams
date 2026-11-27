"""
security_gate.py — destructive-action security decision/waiver gate.

Extracted verbatim from build_team.py with no logic change (CH-07 modular
structure). This gate is fail-CLOSED: every unresolved path raises (== deny),
and it already follows CH-24 (narrow catch -> contextual re-raise). It is
EXEMPT from the CH-24 exception sweep — its pattern is the target state, not a
defect. build_team re-exports these names so callers (main) and tests resolve
them in build_team's namespace unchanged.
"""

from __future__ import annotations

import csv
import hashlib
import hmac
import os
import re
import warnings
from datetime import UTC, datetime
from collections.abc import Callable
from pathlib import Path

from agentteams.atomicio import atomic_rewrite_csv_rows
from agentteams.cli import decision_expiry
from agentteams.cli.decision_chain import row_chain_digest, verify_chain
from agentteams.cli.decision_expiry import assert_unexpired, parse_deadline
from agentteams.cli.decision_uses import USED_VERDICT, append_use_row, is_spent, row_identity, used_identities
from agentteams.cli.gates_only import mark_waivers_not_consulted, waivers_disabled
from agentteams.cli.signed_ledger import load_hmac_key, require_strong_hmac_key

# --- migrate destructive-gate exemption -----------------------------------
#
# REMOVED 2026-08-06 (audit W4 / probe A12). This was a module-level boolean plus a public
# setter, and `generate.py` read it to decide whether to SKIP the destructive-action gate
# entirely. Its docstring said the bypass was "not reachable from the CLI", which was true and
# beside the point: `set_migrate_exemption(True)` was importable by anything running in the
# process, so the gate could be disabled by any code that could `import`. A security control
# whose off-switch is a public module attribute has an off-switch, not a control.
#
# The exemption itself is legitimate — `--migrate` supplies its own rollback (the
# pre-fencing-snapshot git tag) — so it survives as an explicit parameter threaded from
# `_run_migrate` through `main()` to `run_generate()`. Ambient process state became an
# argument, which is the whole fix: an argument cannot be set by an unrelated importer.


_SECURITY_WAIVER_REQUIRED_COLUMNS: frozenset[str] = frozenset(
    {
        "timestamp",
        "waiver_id",
        "action_reviewed",
        "expires_at",
        "max_uses",
        "uses",
        "approver",
        "ticket_id",
        "reason_code",
        "conditions_verified",
        "signature",
    }
)

# Ordered fields the waiver HMAC-SHA256 signs, pipe-joined (excludes `timestamp`
# and `signature`). Single source of truth (CH-05) for both _validate_security_waiver
# and _consume_security_waiver_use; the docs' manual-mint procedure is pinned to
# this tuple by tests/test_security_waiver_docs.py.
_WAIVER_SIGNATURE_FIELDS: tuple[str, ...] = (
    "waiver_id",
    "action_reviewed",
    "expires_at",
    "max_uses",
    "uses",
    "approver",
    "ticket_id",
    "reason_code",
    "conditions_verified",
)

#: Optional waiver column: the chain digest (``decision_chain.row_chain_digest``) of the decisions log's last row when
#: the waiver was issued. It places the waiver in the log's order, so a waiver for an action whose HALT was retracted
#: can be shown to come after the retraction. Signed, as ``|decisions_tip=<digest>`` after the fixed fields, only
#: when non-empty, so a waiver without it keeps its signature.
_WAIVER_ANCHOR_FIELD = "decisions_tip"

_SECURITY_INTEL_TTL_HOURS = 24

# Decision-log authentication lives in decision_log.py (CH-07 carve). Re-exported so every
# existing `from agentteams.cli.security_gate import ...` keeps resolving.
from agentteams.cli.decision_log import (  # noqa: E402,F401
    _SECURITY_DECISION_REQUIRED_COLUMNS,
    _action_matches,
    _scope_permits,
    scope_suffix_warning,
    _security_decision_schema_kind,
    _DECISION_SIGNATURE_FIELDS,
    _DEFAULT_DECISION_AUTHORS,
    _HALT_RETRACTION_VERDICT,
    _approved_decision_authors,
    CLEARING_VERDICTS,
    author_is_approved,
    _assert_authorizing_row_is_authentic,
    _assert_decision_chain_intact,
    _assert_no_unretracted_halt,
    _decision_author,
    _decision_signature_payload,
    _decision_signing_active,
    _open_halt_for,
    _read_decision_rows,
    _DERIVES_FROM_FIELD,
    _build_lineage_map,
    _transitive_ancestors,
    sign_decision_row,
)


def check_clearance(output_dir: Path, *, action: str,
                    row_check: Callable[[dict[str, str]], None] | None = None) -> tuple[bool, str]:
    """Evaluate the gate for *action* WITHOUT consuming anything. Read-only.

    ``_assert_destructive_action_allowed`` marks the decision or waiver it accepts as used —
    correct for enforcement, and a trap for inspection: asking "would this be allowed?" by
    calling it spends the clearance and rewrites the log. During this remediation that trap
    fired on the live repository's own decisions log, adding a ``consumed`` column and burning
    a real PASS row. ``verify_waivers`` already exists for exactly this reason on the waiver
    side; this is its counterpart for decisions.

    Args:
        output_dir: The generated team's output directory.
        action: The destructive action id, e.g. ``"overwrite"``.
        row_check: The caller's own conditions on the selected row (see :func:`_assert_destructive_action_allowed`);
            with it no waiver is accepted.

    Returns:
        ``(allowed, reason)``. ``reason`` is empty when allowed, otherwise the refusal message.
    """
    try:
        _assert_destructive_action_allowed(output_dir, action=action, consume=False, row_check=row_check)
        return True, ""
    except RuntimeError as exc:
        return False, str(exc)


def spend_clearance(output_dir: Path, *, action: str,
                    row_check: Callable[[dict[str, str]], None] | None = None) -> None:
    """Enforce the gate for *action* and spend the clearance it accepts: the public form of the enforcing call.

    Args:
        output_dir: The team dir holding the decisions log.
        action: The action id.
        row_check: As for :func:`check_clearance`; with it only the checked row is spent and no waiver is accepted.

    Raises:
        RuntimeError: Anything the gate refuses (a HALT, no usable clearance, an unauthenticated row).
    """
    _assert_destructive_action_allowed(output_dir, action=action, consume=True, row_check=row_check)


def latest_security_decision(output_dir: Path, *, action: str) -> dict[str, str] | None:
    """The decision row the gate would select for *action*: public and read-only (#638).

    The newest row whose action matches decides; a consumed newest row yields ``None`` (an older one never stands
    in for it). This is selection only: the row is not authenticated, its verdict and expiry are not judged, and
    HALTs elsewhere in the log are not consulted. Ask :func:`check_clearance` whether the action would be allowed.

    Args:
        output_dir: The team dir holding ``references/security-decisions.log.csv``.
        action: The action id.

    Returns:
        A copy of the row (``action_reviewed``, ``verdict`` and ``timestamp`` filled in for either log schema),
        or ``None`` when no row matches or the newest match is consumed.

    Raises:
        RuntimeError: The log cannot be read, is reached through a symbolic link, or is malformed.
    """
    row = _latest_security_decision(output_dir, action=action)
    return None if row is None else dict(row)


def latest_security_waiver(output_dir: Path, *, action: str) -> dict[str, str] | None:
    """The newest waiver for *action*, validated as the gate validates it: public and read-only (#638).

    Nothing is spent or rewritten. A gates-only team dir consults no waiver and yields ``None``. HALTs are not
    consulted: a returned waiver does not mean the action is allowed, and a waiver never overrides a HALT (C-2).
    A caller that needs a verdict uses :func:`check_clearance`.

    Args:
        output_dir: The team dir holding ``references/security-waivers.log.csv``.
        action: The action id.

    Returns:
        A copy of the waiver row, or ``None`` when there is none for *action*.

    Raises:
        RuntimeError: The log cannot be read, or the newest matching waiver fails validation (approver roster,
            expiry, use count, signing key or signature).
    """
    row = _latest_security_waiver(output_dir, action=action)
    return None if row is None else dict(row)


def decision_signing_active(output_dir: Path) -> bool:
    """Whether *output_dir*'s decisions log is signed (its header carries a ``signature`` column).

    Args:
        output_dir: The team dir holding ``references/security-decisions.log.csv``.

    Returns:
        False when there is no log or it is unsigned.

    Raises:
        RuntimeError: The log is unreadable or malformed (fail-closed).
    """
    read = _read_decision_rows(output_dir)
    return read is not None and _decision_signing_active(read[1])


def halt_not_retracted_by_exact_id(output_dir: Path, action: str) -> str | None:
    """Return the id of a HALT that blocks *action* and has not been retracted by its own exact id, or None.

    Stricter than the gate's own scan, which lets an exact retraction of the gate action clear a HALT on a suffixed
    id in its family (#596). Here each HALT naming *action* (its id, a suffixed id, or a colon parent such as a bare
    family) is scanned under its own id, so only a ``HALT-RETRACTED`` carrying exactly that id clears it. A HALT with
    no usable id is the gate's own case and is not repeated here.

    Args:
        output_dir: The team dir holding the decisions log.
        action: The action id.

    Returns:
        The blocking HALT's id as written, or None.

    Raises:
        RuntimeError: The log is unreadable or malformed (fail-closed).
    """
    from agentteams.cli.action_ids import _colon_parent, action_matches, halt_has_no_id

    read = _read_decision_rows(output_dir)
    if read is None:
        return None
    rows, fieldnames = read
    signing = _decision_signing_active(fieldnames)
    for row in rows:
        reviewed = (row.get("action_reviewed") or row.get("decision") or "").strip()
        verdict = (row.get("verdict") or row.get("status") or "").strip().upper()
        if verdict != "HALT" or halt_has_no_id(reviewed):
            continue
        blocks = action_matches(reviewed, action) or _colon_parent(reviewed, action)
        if blocks and _open_halt_for(rows, reviewed, output_dir=output_dir, signing_active=signing) is not None:
            return reviewed
    return None


def _assert_destructive_action_allowed(
    output_dir: Path, *, action: str, consume: bool = True,
    row_check: Callable[[dict[str, str]], None] | None = None, also: tuple[str, ...] = (),
) -> None:
    """Raise RuntimeError if security decisions do not allow destructive action.

    The check follows documented security protocol semantics:
    - An unretracted HALT anywhere in the log blocks execution (C-2), and no waiver passes it
    - A waiver applies after the HALT checks; once a HALT on the action has been retracted, only a waiver whose
      signed ``decisions_tip`` anchors it after the retraction does
    - CONDITIONAL PASS requires conditions_verified=verified
    - PASS allows execution
    - No matching decision blocks execution
    - An authorizing row must be issued by an approved security author, and must carry a
      valid signature when signing is active

    Args:
        output_dir: The generated team's output directory.
        action: The destructive action id.
        consume: When True (the default, and what every enforcement caller uses) the accepted
            decision or waiver is marked used so it cannot be replayed. :func:`check_clearance`
            passes False to inspect without spending. Keeping this as one flag on one function
            rather than a parallel implementation is deliberate — two copies of a security
            decision procedure drift, and the copy that drifts is the one nobody runs.
        row_check: A caller's own conditions on the clearance (an exact scope or grant set), run on the row
            this call selects from its one read; it raises to refuse. With it, no waiver is accepted and only a
            row identical to the checked one is spent, so a row appended after the selection is neither checked
            in its place nor spent.
        also: Further HALT ids the caller's own HALT scan covers; the retraction-void check over this same read
            covers them too (an open HALT on one refuses, and its retraction voids an older clearance).
    """
    # C-2 first, and over the WHOLE log. Everything below chooses among clearances; this
    # decides whether any clearance may apply at all.
    _assert_no_unretracted_halt(output_dir, action=action)

    read = _read_decision_rows(output_dir)   # one read: the clearance and the void check number rows alike
    decision, decision_index = _latest_security_decision_at(read, action=action)
    if row_check is not None:
        if decision is None:
            raise RuntimeError(f"no unconsumed '{action}' decision in references/security-decisions.log.csv")
        row_check(decision)
    verdict = (decision or {}).get("verdict", "").strip().upper()
    cond_verified = (decision or {}).get("conditions_verified", "").strip().lower()
    action_reviewed = (decision or {}).get("action_reviewed", "").strip()

    if verdict == "HALT":
        # Reached when the newest row matching the action is a HALT that has been retracted (an open one already
        # raised above): the retraction lifts the block but clears nothing, so a new decision row is needed. No
        # waiver passes this point either.
        raise RuntimeError(
            f"latest decision for action '{action_reviewed or action}' is HALT"
        )

    # A waiver, after the HALT checks and through its own void check: once a HALT on the action has been retracted,
    # only a waiver anchored after the retraction applies.
    waiver = _latest_security_waiver(output_dir, action=action)
    if waiver is not None:
        if row_check is not None:
            raise RuntimeError(f"a waiver cannot authorize '{action}'; record a decision row")
        _assert_waiver_not_older_than_a_retraction(output_dir, read, waiver, action=action, also=also)
        if consume:
            _consume_security_waiver_use(output_dir, waiver, action=action)
        return

    if decision is None:
        raise RuntimeError(
            "no matching PASS decision found in references/security-decisions.log.csv (none matches this "
            "action, or the newest one is already consumed: record a new clearance, an older one can't be replayed)"
        )

    if verdict in CLEARING_VERDICTS:
        signing_active = _decision_signing_active(read[1] if read else [])
        _assert_authorizing_row_is_authentic(
            decision, output_dir=output_dir, signing_active=signing_active, action=action
        )
        _assert_not_older_than_a_retraction(output_dir, read, action=action, index=decision_index, also=also)
        assert_unexpired(decision, action=action)   # the newest row decides; an older one never stands in
        # W11: a suffix that reads as a restriction and is not one. Advisory — see
        # decision_log.scope_suffix_warning for why this warns rather than refuses.
        warning = scope_suffix_warning(decision, action)
        if warning:
            warnings.warn(warning, stacklevel=2)

    if verdict == "PASS":
        if consume:
            _consume_security_decision_use(output_dir, decision, action=action, exact=row_check is not None,
                                           selected=read[0][decision_index])
        return

    if verdict == "CONDITIONAL PASS" and cond_verified == "verified":
        if consume:
            _consume_security_decision_use(output_dir, decision, action=action, exact=row_check is not None,
                                           selected=read[0][decision_index])
        return

    if verdict == "CONDITIONAL PASS":
        raise RuntimeError(
            "latest CONDITIONAL PASS has unverified conditions "
            f"(conditions_verified={cond_verified or 'pending'})"
        )

    if verdict not in CLEARING_VERDICTS:
        raise RuntimeError(
            f"latest decision has unsupported verdict '{verdict or 'UNKNOWN'}'"
        )

    # Unreachable while every branch above returns or raises; kept so a future branch that falls through refuses
    # (fail-closed) instead of returning as if cleared.
    raise RuntimeError(
        "no matching PASS decision found in references/security-decisions.log.csv"
    )


def _consume_security_decision_use(
    output_dir: Path, decision: dict[str, str], *, action: str, exact: bool = False,
    selected: dict[str, str] | None = None,
) -> None:
    """Mark a validated security decision as consumed, and record the use as its own ``USED`` row.

    Either record makes the clearance spent (``decision_uses.is_spent``). The cell is set first; when the ``USED``
    row cannot be appended this raises, so the action is refused with the clearance already spent.

    Only the row the gate selected is spent: the newest row in the re-read whose identity
    (``decision_uses.row_identity``) equals *selected*'s (the row as the gate read it; *decision* when not given).
    When that row has been spent since the gate's read, this refuses rather than spend another row the gate never
    checked. ``exact`` also requires every cell (``consumed`` aside) to equal the validated one's.
    """
    log_path = output_dir / "references" / "security-decisions.log.csv"
    try:
        with log_path.open("r", encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh)
            fieldnames = list(reader.fieldnames or [])
            rows = list(reader)
    except (OSError, csv.Error) as exc:
        raise RuntimeError(f"unable to update security decision log: {exc}") from exc

    if not rows:
        raise RuntimeError("security decision log is empty")

    identity = row_identity(selected if selected is not None else decision)
    used = used_identities(rows)
    updated = False
    for row in reversed(rows):
        if row_identity(row) != identity:
            continue
        if exact and any((row.get(f) or "") != (decision.get(f) or "") for f in fieldnames if f != "consumed"):
            continue
        if is_spent(row, used):   # never spend it twice, and never fall through to a row the gate did not check
            raise RuntimeError(f"the decision selected for action '{action}' is already spent (it was used after "
                               "it was read); record a new clearance")
        if "consumed" not in fieldnames:
            fieldnames.append("consumed")
        row["consumed"] = "yes"
        updated = True
        break

    if not updated:
        raise RuntimeError(f"validated decision for action '{action}' could not be updated")

    try:
        atomic_rewrite_csv_rows(log_path, rows, fieldnames)
    except (OSError, ValueError) as exc:
        raise RuntimeError(f"unable to persist security decision log: {exc}") from exc
    append_use_row(output_dir, row)


#: Placeholder carrying the SHA-256 of the intelligence payload the timestamp describes.
#: Absent on payloads produced before 2026-08-06, which is why verification is conditional.
_INTEL_DIGEST_PLACEHOLDER = "SECURITY_DATA_PAYLOAD_DIGEST"


def security_intelligence_digest(security_placeholders: dict[str, str]) -> str:
    """Return the SHA-256 of the intel-bearing content a freshness claim covers.

    Computed over the intel-bearing placeholders in a fixed order, so the digest is a function
    of the DATA and not of dict ordering or of the timestamp being asserted about it.
    """
    parts = [
        f"{key}={security_placeholders.get(key, '')}"
        for key in sorted(_INTEL_BEARING_PLACEHOLDERS)
    ]
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()


def _assert_intelligence_digest_matches(security_placeholders: dict[str, str]) -> None:
    """Raise when a declared payload digest does not match the payload being interpolated.

    The freshness gate authenticates a TIMESTAMP STRING, not the data it describes: rewriting
    ``SECURITY_DATA_GENERATED_AT`` to now relabels a months-old snapshot as fresh and the gate
    passes (audit W10 / probe A10). Binding the timestamp to a digest of the payload closes
    that: relabelling now requires also regenerating the digest, which means actually having
    the data.

    Conditional by construction — a payload with no digest cannot be verified, and refusing
    every pre-2026-08-06 cache would break offline runs the gate is meant to permit. The
    residual gap is stated rather than hidden: until producers emit the digest, this is a
    ratchet on new payloads, not a guarantee about old ones.
    """
    declared = (security_placeholders.get(_INTEL_DIGEST_PLACEHOLDER) or "").strip().lower()
    if not declared:
        return
    actual = security_intelligence_digest(security_placeholders)
    if not hmac.compare_digest(declared, actual):
        raise RuntimeError(
            "security intelligence payload digest mismatch: the freshness claim describes a "
            f"different payload than the one being interpolated (declared {declared[:12]}..., "
            f"computed {actual[:12]}...). A timestamp was changed without the data changing."
        )


def _assert_security_intelligence_fresh(
    security_placeholders: dict[str, str],
    *,
    output_dir: Path,
) -> None:
    """Raise RuntimeError when generated security intelligence is stale."""
    _assert_intelligence_digest_matches(security_placeholders)
    freshness = _security_intelligence_freshness(security_placeholders)
    if freshness["status"] == "fresh":
        return

    waiver = _latest_security_waiver(output_dir, action="security-intel-freshness")
    if waiver is not None:
        _consume_security_waiver_use(output_dir, waiver, action="security-intel-freshness")
        return

    raise RuntimeError(
        "security intelligence is stale "
        f"(status={freshness['status']}, age_hours={freshness['age_hours']}, "
        f"ttl_hours={freshness['ttl_hours']}). "
        f"{_stale_intel_blast_radius(security_placeholders)} "
        "No 'security-intel-freshness' waiver was found. For air-gapped/offline runs, "
        "add a signed waiver (see docs/security-hardening-guide; check it with "
        "`agentteams --verify-waivers`). Note: --security-offline does NOT apply to "
        "cross-framework operations (bridge/convert/interop) — they require live intel."
    )


#: Placeholder keys whose rendered value embeds time-sensitive threat intelligence. A file that
#: interpolates none of these carries no stale data even when the snapshot is past its TTL.
#:
#: **These must be keys ``security_refs.build_security_placeholders`` actually returns.** They
#: were not. Until 2026-08-06 this tuple named ``THREAT_INTELLIGENCE``,
#: ``SECURITY_VULNERABILITY_WATCH``, ``KEV_CATALOG``, ``EPSS_SCORES`` and ``CVE_SUMMARY`` — none
#: of which the producer emits, an overlap of exactly zero. Two things followed:
#:
#: * :func:`_stale_intel_blast_radius` took its "no intel-bearing placeholder is populated"
#:   branch on **every** run, so the sentence an operator read when the freshness gate refused
#:   was always the wrong one;
#: * :func:`security_intelligence_digest` hashed the same names and therefore returned a
#:   CONSTANT — the digest of a fully-populated payload equalled the digest of ``{}``.
#:
#: The second is why the divergence is now pinned by a test
#: (``tests/test_security_intel_digest.py``) rather than by this comment: a verification that
#: passes for every input is worse than none, because it reads as coverage.
_INTEL_BEARING_PLACEHOLDERS: tuple[str, ...] = (
    "SECURITY_CURRENT_THREATS_SUMMARY",
    "SECURITY_PREVENTION_PLAYBOOK",
    "SECURITY_LLM_THREATS_SUMMARY",
    "SECURITY_OSV_PACKAGES_SUMMARY",
    "SECURITY_VULNERABILITY_WATCH_JSON",
    "SECURITY_SOURCE_REGISTRY",
)


def _stale_intel_blast_radius(security_placeholders: dict[str, str]) -> str:
    """Describe how much of a run stale intelligence actually affects.

    The gate is all-or-nothing: one stale snapshot fails the whole run, including files with no
    security content at all. Operators hitting this could not tell "the intel is load-bearing
    here" from "an unrelated reference file is being held up by a cache timestamp", and the
    logged workaround was to bypass the CLI entirely and drive ingest/analyze/render/emit by hand
    — which skips *every* gate, not just this one.

    This does **not** narrow the gate. Scoping a security control is an operator decision, not a
    convenience one: a team whose security agent quotes expired advisories is a real hazard even
    when the file being written this minute is innocuous. What it does is make the trade-off
    visible at the moment of refusal, so the operator can judge it.

    Args:
        security_placeholders: The resolved security placeholder map for this run.

    Returns:
        A sentence naming how many intel-bearing placeholders are in play.
    """
    bearing = [k for k in _INTEL_BEARING_PLACEHOLDERS if security_placeholders.get(k)]
    if not bearing:
        return (
            "Blast radius: no intel-bearing placeholder is populated for this run, so the "
            "staleness is unlikely to reach the generated files — the gate still refuses, "
            "because a team carrying expired advisories is a hazard regardless of which file "
            "is written this minute."
        )
    return (
        f"Blast radius: {len(bearing)} intel-bearing placeholder(s) would be interpolated "
        f"({', '.join(bearing)}), so generated content would embed the stale snapshot."
    )


def _security_intelligence_freshness(security_placeholders: dict[str, str]) -> dict[str, str]:
    """Return machine-readable freshness state for generated security intelligence."""
    explicit_status = security_placeholders.get("SECURITY_DATA_FRESHNESS_STATUS", "").strip().lower()
    generated_at = security_placeholders.get("SECURITY_DATA_GENERATED_AT", "")
    summary = security_placeholders.get("SECURITY_CURRENT_THREATS_SUMMARY", "")
    playbook = security_placeholders.get("SECURITY_PREVENTION_PLAYBOOK", "")

    age_hours = ""
    status = "unknown"
    if explicit_status in {"fresh", "stale", "unknown"}:
        status = explicit_status
    try:
        generated_dt = datetime.fromisoformat(generated_at.replace("Z", "+00:00"))
        age_delta = datetime.now(UTC) - generated_dt
        age_hours_raw = age_delta.total_seconds() / 3600.0
        if age_hours_raw < -(5.0 / 60.0):
            age_hours = f"{age_hours_raw:.2f}"
            status = "stale"
        else:
            age_hours_value = max(age_hours_raw, 0.0)
            age_hours = f"{age_hours_value:.2f}"
            if age_hours_value <= _SECURITY_INTEL_TTL_HOURS and "STALE DATA" not in summary and "STALE DATA" not in playbook and explicit_status != "stale":
                status = "fresh"
            else:
                status = "stale"
    except ValueError:
        status = "stale"

    return {
        "status": status,
        "age_hours": age_hours,
        "ttl_hours": str(_SECURITY_INTEL_TTL_HOURS),
    }


def _waiver_signature_payload(waiver: dict[str, str]) -> str:
    """The text a waiver's HMAC signs: the fixed fields pipe-joined, then the anchor when the waiver carries one.

    Raises:
        RuntimeError: The anchor is present but is not a sha256 hex digest.
    """
    payload = "|".join((waiver.get(f) or "").strip() for f in _WAIVER_SIGNATURE_FIELDS)
    anchor = (waiver.get(_WAIVER_ANCHOR_FIELD) or "").strip()
    if not anchor:
        return payload
    if not re.fullmatch(r"[0-9a-f]{64}", anchor):
        raise RuntimeError(f"waiver {_WAIVER_ANCHOR_FIELD} is not a sha256 hex digest")
    return f"{payload}|{_WAIVER_ANCHOR_FIELD}={anchor}"


def _assert_waiver_not_older_than_a_retraction(
    output_dir: Path, read: tuple[list[dict[str, str]], list[str]] | None, waiver: dict[str, str], *, action: str,
    also: tuple[str, ...] = (),
) -> None:
    """Refuse a waiver for *action* that is not anchored after every accepted retraction of a HALT that blocked it.

    The clearance rule (:func:`_assert_not_older_than_a_retraction`), applied to a waiver over the same ids: a HALT
    on the action, on a family it belongs to, on a ``derives_from`` ancestor, or on one of the further ids *also* a
    caller's HALT checks cover. With no such retraction the waiver
    is judged as before. With one, the waiver's ``decisions_tip`` must name exactly one row of this read, outside a
    legacy unchained prefix of a chained log, and no accepted retraction may come after that row.

    Raises:
        OpenHaltError: A HALT on a target is open in this read.
        RuntimeError: The waiver carries no anchor, the log has no ``prev_digest`` column, the anchor names no row
            or more than one, or lies in the legacy prefix, or a retraction comes after it.
    """
    retracted = _accepted_retractions(output_dir, read, action=action, also=also)
    if not retracted or read is None:
        return
    rows, fieldnames = read
    where = (f"waiver '{(waiver.get('waiver_id') or '').strip()}' for '{action}': a HALT on it was retracted "
             f"(row {retracted[-1] + 1}), so a waiver needs a log anchor placing it after the retraction")
    anchor = (waiver.get(_WAIVER_ANCHOR_FIELD) or "").strip()   # lower-case hex: _waiver_signature_payload checks it
    if not anchor:
        raise RuntimeError(f"{where}, and this one carries no {_WAIVER_ANCHOR_FIELD}. Issue a new waiver whose "
                           f"{_WAIVER_ANCHOR_FIELD} is the chain digest of the decisions log's last row")
    report = verify_chain(rows, fieldnames, signing_active=_decision_signing_active(fieldnames))
    if not report.chained:
        raise RuntimeError(f"{where}, and the decisions log has no prev_digest column to place it in")
    found = [i for i, row in enumerate(rows) if row_chain_digest(row) == anchor]
    if len(found) != 1:
        raise RuntimeError(f"{where}; its {_WAIVER_ANCHOR_FIELD} names {len(found)} rows of the decisions log, not one")
    if report.legacy_prefix and found[0] <= report.legacy_prefix:
        raise RuntimeError(f"{where}; its {_WAIVER_ANCHOR_FIELD} names row {found[0] + 1}, inside the log's unchained "
                           "legacy prefix, where row order is not protected")
    later = [r for r in retracted if r > found[0]]
    if later:
        raise RuntimeError(f"{where}; it is anchored at row {found[0] + 1}, before the retraction at row "
                           f"{later[-1] + 1}. Issue a new waiver after the retraction")


def _consume_security_waiver_use(output_dir: Path, waiver: dict[str, str], *, action: str) -> None:
    """Increment the use counter for an already validated security waiver."""
    log_path = output_dir / "references" / "security-waivers.log.csv"
    try:
        with log_path.open("r", encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh)
            fieldnames = list(reader.fieldnames or [])
            rows = list(reader)
    except (OSError, csv.Error) as exc:
        raise RuntimeError(f"unable to update security waiver log: {exc}") from exc

    if not rows:
        raise RuntimeError("security waiver log is empty")

    target_id = waiver.get("waiver_id", "").strip()
    if not target_id:
        raise RuntimeError("validated waiver is missing waiver_id")

    signing_key = load_hmac_key("AGENTTEAMS_WAIVER_SIGNING_KEY", project_dirs=(output_dir,))
    if not signing_key:
        raise RuntimeError("waiver signing key is not configured (set AGENTTEAMS_WAIVER_SIGNING_KEY, or put it in "
                           "~/.config/agentteams/keys/waiver-hmac.key, mode 600)")
    require_strong_hmac_key(signing_key, "waiver signing key")

    updated = False
    for row in reversed(rows):
        if (row.get("waiver_id", "").strip() != target_id) or not _action_matches(row.get("action_reviewed", ""), action):
            continue

        try:
            uses_value = int((row.get("uses", "") or "0").strip() or 0)
        except ValueError as exc:
            raise RuntimeError("waiver use counters are not numeric") from exc
        row["uses"] = str(uses_value + 1)
        payload = _waiver_signature_payload(row)
        row["signature"] = hmac.new(
            signing_key.encode("utf-8"),
            payload.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        updated = True
        break

    if not updated:
        raise RuntimeError(f"validated waiver '{target_id}' could not be updated")

    try:
        atomic_rewrite_csv_rows(log_path, rows, fieldnames)
    except (OSError, ValueError) as exc:
        raise RuntimeError(f"unable to persist security waiver log: {exc}") from exc


def _latest_security_waiver(output_dir: Path, *, action: str) -> dict[str, str] | None:
    """Return the latest valid security waiver for an action keyword, if present (never in a gates-only team dir)."""
    if waivers_disabled(output_dir):
        return None
    log_path = output_dir / "references" / "security-waivers.log.csv"
    if not log_path.exists():
        return None

    try:
        with log_path.open("r", encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh)
            actual_columns = [c.strip() for c in (reader.fieldnames or [])]
            _security_waiver_schema_kind(actual_columns)
            rows = list(reader)
    except (OSError, csv.Error) as exc:
        raise RuntimeError(f"unable to read security waiver log: {exc}") from exc

    if not rows:
        return None

    for row in reversed(rows):
        reviewed_candidates = [
            row.get("action_reviewed") or "",
        ]
        if not any(_action_matches(candidate, action) for candidate in reviewed_candidates):
            continue

        normalized_row = {k: (v or "") for k, v in row.items()}
        _validate_security_waiver(normalized_row, action=action, output_dir=output_dir)
        return normalized_row
    return None


def _security_waiver_schema_kind(actual_columns: list[str]) -> str:
    """Return the supported schema kind for a security-waiver log header."""
    normalized = [c.strip() for c in actual_columns]
    if _SECURITY_WAIVER_REQUIRED_COLUMNS.issubset(normalized):
        return "waiver"
    raise RuntimeError(
        "security waiver log is malformed: expected header "
        "timestamp,waiver_id,action_reviewed,expires_at,max_uses,uses,approver,ticket_id,reason_code,conditions_verified,signature"
    )


def _validate_security_waiver(
    waiver: dict[str, str], *, action: str, output_dir: Path | None = None
) -> None:
    """Raise RuntimeError if a waiver row is missing required properties."""
    if not _action_matches(waiver.get("action_reviewed", ""), action):
        raise RuntimeError(f"waiver scope mismatch for action '{action}'")

    if waiver.get("conditions_verified", "").strip().lower() != "verified":
        raise RuntimeError("waiver conditions are not verified")

    approver = waiver.get("approver", "").strip()
    ticket_id = waiver.get("ticket_id", "").strip()
    reason_code = waiver.get("reason_code", "").strip()
    if not approver or not ticket_id or not reason_code:
        raise RuntimeError("waiver is missing approver, ticket_id, or reason_code")

    # W12: until 2026-08-06 these three were checked for non-emptiness and nothing else, so a
    # waiver could name any approver at all and pass — probe A9 minted one with
    # `approver=attacker, ticket_id=NONE` and the gate cleared it. Validating against the same
    # roster the decision path uses makes the field mean something.
    #
    # This does NOT close A9. A T2 attacker who owns the environment owns the signing key, and
    # a roster is text in the same tree. What it closes is the sub-finding: that the fields were
    # decorative.
    if output_dir is not None:
        approved_ok, approved = author_is_approved(approver, output_dir)
        if not approved_ok:
            raise RuntimeError(
                f"waiver approver {approver!r} is not on the approved roster ({sorted(approved)}); "
                f"see references/security-approvers.txt"
            )

    try:
        expires_at = parse_deadline(waiver.get("expires_at", ""))
    except ValueError as exc:
        raise RuntimeError(f"waiver expires_at is not an ISO-8601 timestamp with a UTC offset ({exc})") from exc
    if expires_at <= decision_expiry._now():
        raise RuntimeError("waiver has expired")

    try:
        max_uses = int(waiver.get("max_uses", "0") or 0)
        uses = int(waiver.get("uses", "0") or 0)
    except ValueError as exc:
        raise RuntimeError("waiver use counters are not numeric") from exc
    if max_uses <= 0 or uses >= max_uses:
        raise RuntimeError("waiver use limit has been reached")

    signing_key = load_hmac_key("AGENTTEAMS_WAIVER_SIGNING_KEY",
                                project_dirs=(output_dir,) if output_dir is not None else ())
    if not signing_key:
        raise RuntimeError("waiver signing key is not configured (set AGENTTEAMS_WAIVER_SIGNING_KEY, or put it in "
                           "~/.config/agentteams/keys/waiver-hmac.key, mode 600)")
    require_strong_hmac_key(signing_key, "waiver signing key")

    payload = _waiver_signature_payload(waiver)
    expected_signature = hmac.new(
        signing_key.encode("utf-8"),
        payload.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(expected_signature, waiver.get("signature", "").strip().lower()):
        raise RuntimeError("waiver signature verification failed")


def verify_waivers(output_dir: Path) -> list[dict[str, str]]:
    """Read-only report of every waiver in the waiver log.

    Validates each row WITHOUT consuming it — never calls _consume_security_waiver_use
    (which increments `uses` and rewrites the CSV). Returns one dict per row with keys
    ``waiver_id``/``action``/``status``/``detail``. A missing log yields ``[]``. A row
    that fails any check (signature, expiry, use-limit, conditions, or an unset signing
    key) is reported ``status="invalid"`` with the reason in ``detail`` — never raised.
    """
    log_path = output_dir / "references" / "security-waivers.log.csv"
    if not log_path.exists():
        return []
    try:
        with log_path.open("r", encoding="utf-8", newline="") as fh:
            rows = list(csv.DictReader(fh))
    except (OSError, csv.Error) as exc:
        raise RuntimeError(f"unable to read security waiver log: {exc}") from exc

    results: list[dict[str, str]] = []
    for row in rows:
        normalized = {k: (v or "") for k, v in row.items()}
        action = normalized.get("action_reviewed", "").strip()
        try:
            _validate_security_waiver(normalized, action=action, output_dir=output_dir)
            status, detail = "valid", ""
        except RuntimeError as exc:
            status, detail = "invalid", str(exc)
        results.append({
            "waiver_id": normalized.get("waiver_id", "").strip(),
            "action": action,
            "status": status,
            "detail": detail,
        })
    return mark_waivers_not_consulted(output_dir, results)


class OpenHaltError(RuntimeError):
    """A HALT on a target is still open in the read the void check made (refuse as a HALT, not as a lapse)."""


def _assert_not_older_than_a_retraction(
    output_dir: Path, read: tuple[list[dict[str, str]], list[str]] | None, *, action: str, index: int,
    also: tuple[str, ...] = (),
) -> None:
    """Refuse a clearance recorded before an accepted retraction of a HALT that blocked *action* (C-2, #616).

    A HALT on the action, on a family it belongs to, or on a transitive ``derives_from`` ancestor (Rule 15(a): the
    child inherits the ancestor's HALT) that is later retracted voids every clearance for the action older than that
    retraction, whether it was recorded under the HALT or before it: the retraction lifts the block, it never revives
    an earlier clearance. The newest matching row still decides; a void row does not fall through to an older one.
    A caller whose HALT checks also cover other ids (a relaxation's family, which a HALT on a sibling instance
    names) passes them in *also*, so the void check covers exactly what the HALT checks cover. A HALT still open in
    this same read refuses too, closing the window after the caller's separate HALT scan.

    Raises:
        OpenHaltError: A HALT on a target is open in this read.
        RuntimeError: The clearance at row *index* (0-based) predates such a retraction, or the lineage cannot be
            walked (fail closed).
    """
    later = [r for r in _accepted_retractions(output_dir, read, action=action, also=also) if r > index]
    if later:
        raise RuntimeError(
            f"the newest clearance for '{action}' (row {index + 1}) is older than the HALT retraction at row "
            f"{later[-1] + 1}: after a HALT is retracted, no earlier clearance survives. Record a new clearance "
            "after the retraction (C-2, #616)")


def _accepted_retractions(
    output_dir: Path, read: tuple[list[dict[str, str]], list[str]] | None, *, action: str, also: tuple[str, ...] = (),
) -> list[int]:
    """The 0-based rows of the accepted retractions of HALTs that blocked *action*, *also* or a lineage ancestor, sorted.

    Raises:
        OpenHaltError: A HALT on a target is open in this read.
        RuntimeError: The lineage cannot be walked (fail closed).
    """
    if read is None:
        return []
    rows, fieldnames = read
    targets: dict[str, None] = {}
    for base in (action, *also):   # the same lineage walk the open-HALT scan makes for each id it checks
        targets[base] = None
        if _DERIVES_FROM_FIELD in fieldnames:
            targets.update(dict.fromkeys(sorted(_transitive_ancestors(base, _build_lineage_map(rows)))))
    retracted: list[int] = []
    for target in targets:
        open_halt = _open_halt_for(rows, target, output_dir=output_dir,
                                   signing_active=_decision_signing_active(fieldnames), retracted=retracted)
        if open_halt is not None:
            raise OpenHaltError(f"'{target}' is under an unretracted HALT (row {open_halt[0] + 1}); C-2: a HALT is "
                               "cleared only by a HALT-RETRACTED row")
    return sorted(set(retracted))


def _assert_newest_clearance_not_void(output_dir: Path, *, action: str, also: tuple[str, ...]) -> None:
    """Run :func:`_assert_not_older_than_a_retraction` on the newest clearance for *action*, from one read, and the
    waiver void check (:func:`_assert_waiver_not_older_than_a_retraction`) on a waiver that applies to it.

    For gates whose HALT checks cover more ids than *action* (the family of a sandbox relaxation or an S-10 entry, the
    merge families of ``--merge-pr``): ``_assert_destructive_action_allowed`` voids against *action*'s own HALTs only.

    Args:
        output_dir: The team dir holding the decisions log.
        action: The action the clearance is for.
        also: The further ids the caller's HALT checks cover.

    Raises:
        RuntimeError: The newest clearance is void, a waiver for *action* is not anchored after a retraction on those
            ids (or is invalid), a HALT on a target is open, or the log is unreadable.
    """
    read = _read_decision_rows(output_dir)
    decision, index = _latest_security_decision_at(read, action=action)
    if decision is not None:
        _assert_not_older_than_a_retraction(output_dir, read, action=action, index=index, also=also)
    waiver = _latest_security_waiver(output_dir, action=action)
    if waiver is not None:
        _assert_waiver_not_older_than_a_retraction(output_dir, read, waiver, action=action, also=also)


def _latest_security_decision(output_dir: Path, *, action: str) -> dict[str, str] | None:
    """Return the newest security decision row matching an action keyword, or None when it is consumed.

    The newest matching row decides. A consumed one yields None: earlier rows for the same action are never
    reached, so a superseded clearance can't be replayed once its successor is used. (Skipping consumed rows
    used to promote an older, unconsumed PASS to "latest"; mathAgents' P5 render, 2026-10-07.)
    """
    return _latest_security_decision_at(_read_decision_rows(output_dir), action=action)[0]


def _latest_security_decision_at(
    read: tuple[list[dict[str, str]], list[str]] | None, *, action: str,
) -> tuple[dict[str, str] | None, int]:
    """:func:`_latest_security_decision` over one :func:`_read_decision_rows` result, plus the row's 0-based index.

    The gate selects the clearance from the same read (one reader, one lock, one numbering) it checks for voiding
    retractions, so the index means the same row in both.

    Returns:
        ``(row, index)``, or ``(None, -1)`` when no row matches or the newest match is spent (its ``consumed`` cell,
        a ``USED`` row recording its identity, or a ``USED`` row itself).
    """
    if not read or not read[0]:
        return None, -1
    rows, fieldnames = read
    schema_kind = _security_decision_schema_kind(fieldnames)
    action_field = "action_reviewed" if schema_kind == "legacy" else "decision"
    verdict_field = "verdict" if schema_kind == "legacy" else "status"
    for index in range(len(rows) - 1, -1, -1):
        row = rows[index]
        # A HALT-RETRACTION is a record that a block was lifted, not a clearance to act. It is
        # consumed by _assert_no_unretracted_halt; selecting it here would surface it as "the
        # latest decision" and refuse with 'unsupported verdict'.
        row_verdict = (row.get(verdict_field) or row.get("verdict") or "").strip().upper()
        if row_verdict == _HALT_RETRACTION_VERDICT:
            continue
        reviewed_candidates = [
            row.get(action_field) or "",
            row.get("action_reviewed") or "",
            row.get("decision") or "",
        ]
        if any(_action_matches(candidate, action) for candidate in reviewed_candidates):
            # The newest clearance is used up (its cell, or a USED row for it, or a USED row is newest): an older
            # one never stands in for it.
            if row_verdict == USED_VERDICT or is_spent(row, used_identities(rows)):
                return None, -1
            normalized_row = {k: (v or "") for k, v in row.items()}
            normalized_row["action_reviewed"] = normalized_row.get(action_field, normalized_row.get("action_reviewed", ""))
            normalized_row["verdict"] = normalized_row.get(verdict_field, normalized_row.get("verdict", ""))
            normalized_row["timestamp"] = normalized_row.get("timestamp", normalized_row.get("date", ""))
            return normalized_row, index
    return None, -1
