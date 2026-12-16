"""The log anchor a waiver needs once a HALT on its action has been retracted.

Split from :mod:`agentteams.cli.security_gate` to keep that module under the size ceiling. The gate imports this
module; the check reads the gate's own lineage walk and retraction scan at call time.
"""

from __future__ import annotations

from pathlib import Path

from agentteams.cli.decision_chain import row_chain_digest, verify_chain

__all__ = ["WAIVER_ANCHOR_FIELD", "assert_waiver_not_older_than_a_retraction"]

#: Optional waiver column: the chain digest (``decision_chain.row_chain_digest``) of the decisions log's last row when
#: the waiver was issued. It places the waiver in the log's order, so a waiver for an action whose HALT was retracted
#: can be shown to come after the retraction. Signed, as ``|decisions_tip=<digest>`` after the fixed fields, only
#: when non-empty, so a waiver without it keeps its signature.
WAIVER_ANCHOR_FIELD = "decisions_tip"


def assert_waiver_not_older_than_a_retraction(
    output_dir: Path, read: tuple[list[dict[str, str]], list[str]] | None, waiver: dict[str, str], *, action: str,
    also: tuple[str, ...] = (),
) -> None:
    """Refuse a waiver for *action* that is not anchored after every accepted retraction of a HALT that blocked it.

    The clearance rule (``security_gate._assert_not_older_than_a_retraction``), applied to a waiver over the same ids: a HALT
    on the action, on a family it belongs to, on a ``derives_from`` ancestor, or on one of the further ids *also* a
    caller's HALT checks cover. With no such retraction the waiver
    is judged as before. With one, the waiver's ``decisions_tip`` must name exactly one row of this read, outside a
    legacy unchained prefix of a chained log, and no accepted retraction may come after that row.

    Args:
        output_dir: The team dir whose decisions log was read.
        read: The log as ``(rows, fieldnames)``, or ``None`` when there is no log.
        waiver: The waiver row that applies to *action*.
        action: The action id being gated.
        also: Further ids the caller's HALT checks cover.

    Raises:
        OpenHaltError: A HALT on a target is open in this read.
        RuntimeError: The waiver carries no anchor, the log has no ``prev_digest`` column, the anchor names no row
            or more than one, or lies in the legacy prefix, or a retraction comes after it.
    """
    from agentteams.cli import security_gate as sg   # local: the gate imports this module

    retracted = sg._accepted_retractions(output_dir, read, action=action, also=also)
    if not retracted or read is None:
        return
    rows, fieldnames = read
    where = (f"waiver '{(waiver.get('waiver_id') or '').strip()}' for '{action}': a HALT on it was retracted "
             f"(row {retracted[-1] + 1}), so a waiver needs a log anchor placing it after the retraction")
    anchor = (waiver.get(WAIVER_ANCHOR_FIELD) or "").strip()   # lower-case hex: security_gate._waiver_signature_payload checks it
    if not anchor:
        raise RuntimeError(f"{where}, and this one carries no {WAIVER_ANCHOR_FIELD}. Issue a new waiver whose "
                           f"{WAIVER_ANCHOR_FIELD} is the chain digest of the decisions log's last row")
    report = verify_chain(rows, fieldnames, signing_active=sg._decision_signing_active(fieldnames))
    if not report.chained:
        raise RuntimeError(f"{where}, and the decisions log has no prev_digest column to place it in")
    found = [i for i, row in enumerate(rows) if row_chain_digest(row) == anchor]
    if len(found) != 1:
        raise RuntimeError(f"{where}; its {WAIVER_ANCHOR_FIELD} names {len(found)} rows of the decisions log, not one")
    if report.legacy_prefix and found[0] <= report.legacy_prefix:
        raise RuntimeError(f"{where}; its {WAIVER_ANCHOR_FIELD} names row {found[0] + 1}, inside the log's unchained "
                           "legacy prefix, where row order is not protected")
    later = [r for r in retracted if r > found[0]]
    if later:
        raise RuntimeError(f"{where}; it is anchored at row {found[0] + 1}, before the retraction at row "
                           f"{later[-1] + 1}. Issue a new waiver after the retraction")
