"""decision_uses.py — a decision row may appear only once, and each use of a clearance is recorded as its own row.

Two rules about the security-decisions log, both of which only ever refuse more:

* **A decision row may appear only once.** A row's identity is the sha256 of its signed payload plus its signature
  (:func:`row_identity`; the unsigned ``consumed`` cell is not part of it). Two signed clearing rows (PASS /
  CONDITIONAL PASS) with the same identity make the log ambiguous, so every gate refuses the log until one of them is
  removed (:func:`assert_no_duplicate_clearing_rows`, run with the hash-chain check), and ``--verify-integrity`` and
  ``--migrate-decision-log --dry-run`` name both rows (:func:`describe_duplicate_rows`). Unsigned rows are not
  compared: an unsigned log authenticates no row, and identical unsigned rows occur in ordinary logs.
* **A use is recorded as its own row.** When the gate spends a clearance it sets the row's ``consumed`` cell, as
  before, and also appends a ``USED`` row (:func:`append_use_row`, through the append-only
  :func:`agentteams.governance_logs.append_row`). The ``USED`` row repeats the clearance's action id, carries the
  clearance's identity in ``conditions_verified`` (a field the hash chain covers) and, where the log has the column,
  the chain link in ``prev_digest``. A clearance is spent when either record holds (:func:`is_spent`); the newest row
  for an action being a ``USED`` row also reads as spent.

Known limits (also in the known-limitations page): on a log with no ``prev_digest`` column, or when the final row of
the log is removed, the ``USED`` row can be lost, and the ``consumed`` cell is then the only record of the use.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from pathlib import Path

from agentteams.cli.decision_authors import CLEARING_VERDICTS

#: The verdict of a row that records one use of a clearance.
USED_VERDICT = "USED"

#: ``consumed`` values the gate reads as spent.
CONSUMED_VALUES: frozenset[str] = frozenset({"yes", "true", "1"})

_DECISIONS_LOG_REL = ("references", "security-decisions.log.csv")


def _verdict(row: dict[str, str]) -> str:
    return (row.get("verdict") or row.get("status") or "").strip().upper()


def row_identity(row: dict[str, str]) -> str:
    """Return a decision row's identity: the sha256 of its signed payload plus its signature.

    The unsigned ``consumed`` cell is excluded, so spending the row does not change it.

    Args:
        row: A decisions-log row.

    Returns:
        The hex digest.

    Raises:
        RuntimeError: A signed field holds the payload delimiter (``decision_log._decision_signature_values``).
    """
    # Local import: decision_log imports this module, so a top-level import would be a cycle.
    from agentteams.cli.decision_log import _decision_signature_values

    payload = "|".join(_decision_signature_values(row)) + "|signature=" + (row.get("signature") or "").strip()
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def used_identities(rows: list[dict[str, str]]) -> set[str]:
    """Return the clearance identities the log's ``USED`` rows record.

    Args:
        rows: The decisions-log rows.

    Returns:
        Each ``USED`` row's ``conditions_verified``, lower-cased.
    """
    return {(row.get("conditions_verified") or "").strip().lower() for row in rows if _verdict(row) == USED_VERDICT}


def is_spent(row: dict[str, str], rows: list[dict[str, str]]) -> bool:
    """Return whether a decision row is spent: its ``consumed`` cell is set, or a ``USED`` row records its identity.

    Args:
        row: The decision row.
        rows: Every row of the same log.

    Returns:
        Whether the row has been used.

    Raises:
        RuntimeError: As :func:`row_identity` (only when the log holds a ``USED`` row).
    """
    if (row.get("consumed") or "").strip().lower() in CONSUMED_VALUES:
        return True
    used = used_identities(rows)
    return bool(used) and row_identity(row) in used


def duplicate_clearing_rows(rows: list[dict[str, str]]) -> list[tuple[int, int]]:
    """List signed clearing rows that repeat an earlier one exactly (same signed payload and signature).

    Args:
        rows: The decisions-log rows, in file order.

    Returns:
        ``(1-based row number of the first, 1-based row number of the repeat)`` per repeat, in row order.

    Raises:
        RuntimeError: As :func:`row_identity`.
    """
    first: dict[str, int] = {}
    found: list[tuple[int, int]] = []
    for index, row in enumerate(rows):
        if _verdict(row) not in CLEARING_VERDICTS or not (row.get("signature") or "").strip():
            continue
        identity = row_identity(row)
        if identity in first:
            found.append((first[identity], index + 1))
        else:
            first[identity] = index + 1
    return found


def assert_no_duplicate_clearing_rows(rows: list[dict[str, str]]) -> None:
    """Refuse a decisions log in which a signed clearing row appears more than once.

    Args:
        rows: The decisions-log rows, in file order.

    Raises:
        RuntimeError: A repeat exists (fail-closed), or a signed field holds the payload delimiter.
    """
    found = duplicate_clearing_rows(rows)
    if found:
        pairs = ", ".join(f"row {b} repeats row {a}" for a, b in found)
        raise RuntimeError(f"security decisions log holds a decision row more than once ({pairs}): a decision row may "
                           "appear only once, so no decision is read from the log until the repeat is removed")


def describe_duplicate_rows(rows: list[dict[str, str]]) -> list[str]:
    """Report lines naming each repeated signed clearing row (empty when none).

    Args:
        rows: The decisions-log rows, in file order.

    Returns:
        Human-readable lines.
    """
    try:
        found = duplicate_clearing_rows(rows)
    except RuntimeError as exc:
        return [f"Decision rows: unreadable signed payload ({exc})"]
    if not found:
        return []
    return [f"Decision rows: {len(found)} repeated decision row(s); every gate refuses the log until each repeat is "
            "removed (a decision row may appear only once):"] + [
        f"  row {b} repeats row {a} (same signed payload and signature)" for a, b in found]


def append_use_row(output_dir: Path, cleared: dict[str, str]) -> None:
    """Append the ``USED`` row recording one use of *cleared* to the team's decisions log.

    Written in the log's own columns: the action id in ``action_reviewed`` / ``decision`` exactly as *cleared* has
    it, ``USED`` in ``verdict`` / ``status``, the current UTC time in ``timestamp`` / ``date``, *cleared*'s
    :func:`row_identity` in ``conditions_verified`` and, on a chained log, the chain link in ``prev_digest``.

    Args:
        output_dir: The team root.
        cleared: The clearance row being spent, as read from the log.

    Raises:
        RuntimeError: The log is gone or unreadable, its chain is broken, or the append was refused (nothing is
            appended then); the caller refuses the action.
    """
    from agentteams.cli.decision_chain import chain_tip, is_chained
    from agentteams.cli.decision_log import _decision_signing_active, _read_decision_rows
    from agentteams.governance_logs import append_row

    log_path = output_dir.joinpath(*_DECISIONS_LOG_REL)
    cleared = {(k or "").strip(): (v or "") for k, v in cleared.items() if k}
    try:
        before = log_path.read_bytes()
    except OSError as exc:
        raise RuntimeError(f"unable to record the use in the security decision log: {exc}") from exc
    read = _read_decision_rows(output_dir)
    if not read:
        raise RuntimeError("the security decision log is gone; the use could not be recorded")
    rows, fieldnames = read
    now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    cells = {c: now for c in ("timestamp", "date") if c in fieldnames}
    cells |= {c: cleared.get(c, "").strip() for c in ("action_reviewed", "decision") if c in fieldnames}
    cells |= {c: USED_VERDICT for c in ("verdict", "status") if c in fieldnames}
    cells["conditions_verified"] = row_identity(cleared)
    cells["conditions"] = "records one use of the clearance whose identity is in conditions_verified"
    if is_chained(fieldnames):
        cells["prev_digest"] = chain_tip(rows, fieldnames, signing_active=_decision_signing_active(fieldnames))
    try:
        append_row(log_path, cells, expect_prefix=before)
    except (OSError, ValueError) as exc:
        raise RuntimeError(f"unable to record the use in the security decision log: {exc}") from exc


__all__ = ["CONSUMED_VALUES", "USED_VERDICT", "append_use_row", "assert_no_duplicate_clearing_rows",
           "describe_duplicate_rows", "duplicate_clearing_rows", "is_spent", "row_identity", "used_identities"]
