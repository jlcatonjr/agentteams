"""sign_decision_refusals.py — why ``--sign-decision`` refuses a spec before the key is read.

Each check returns the refusal sentence, or None. ``operator_signing.sign_decision`` prints it and stops: the team
dir is not one the gate reads, the spec names two authors, its ``expires_at`` is one the gate would not honour as
written (``decision_expiry.spec_expiry_refusal``), the row is relaxing but not traceable the way the gate
requires, the log cannot hold a cell the row populates, the row's author is off the roster the gate checks, or the
row is a clearance the gate would treat as void (an id under an open HALT, #616), or the row's gate would refuse to
activate it under the aggregate cap of relaxing exceptions.

Carved out of ``operator_signing`` (near the module-size ceiling). It runs in the signing process before the key is
read, so it is integrity-pinned and part of the signing closure.
"""

from __future__ import annotations

from pathlib import Path


def sign_decision_team_refusal(output_dir: Path) -> str | None:
    """F-2: return why ``output_dir`` is not a team root ``--sign-decision`` may append to, or None.

    The gate reads the decisions log and the verify-key store relative to the TEAM dir, so a row
    minted anywhere else (``--project .``, a bare CWD) was a silent no-op the gate never read. A
    team is detected by ``references/agent-privilege.json`` OR ``references/build-log.json``.

    Args:
        output_dir: The resolved ``--output`` / ``--project`` / CWD directory.

    Returns:
        The refusal sentence, or None when ``output_dir`` is a team dir.
    """
    from agentteams.cli.clearance_binding import is_team_dir

    if is_team_dir(output_dir):
        return None
    return (f"{output_dir} is not an agentteams team dir (no references/agent-privilege.json or "
            "references/build-log.json). The gate reads the decisions log and the verify-key store "
            "relative to the team dir; pass --output <project>/.claude/agents (or the team's agents "
            "dir). Refusing to sign (fail-closed).")


def stored_view(row: dict[str, str], fieldnames: list[str] | None) -> dict[str, str]:
    """The cells of *row* the decisions log will keep: its own columns, or the columns a new log is created with.

    Args:
        row: The row being signed.
        fieldnames: The existing log's header, or None when the signer creates the log.

    Returns:
        *row* restricted to those columns.
    """
    kept = _kept_columns(fieldnames)
    return {k: v for k, v in row.items() if k in kept}


def _kept_columns(fieldnames: list[str] | None) -> set[str]:
    """The columns a row is written under: the existing header, or the header a new log is created with."""
    from agentteams.cli import decision_log as dl

    return {c.strip() for c in (fieldnames or ["timestamp", "requesting_agent", *dl.SIGNED_DECISION_COLUMNS])}


def identity_refusal(row: dict[str, str]) -> str | None:
    """Why the spec names more than one author, or None.

    The signature binds the first non-empty of ``requesting_agent``, ``owner`` and ``author``, so a spec that fills
    two of them with different names binds one identity while the log's ``author`` column shows another.

    Args:
        row: The row being signed.

    Returns:
        The refusal sentence, or None.
    """
    named = {f: row[f].strip() for f in ("requesting_agent", "owner", "author") if (row.get(f) or "").strip()}
    if len({v.lower().lstrip("@").strip() for v in named.values()}) <= 1:
        return None
    return (f"refusing to sign: the spec names different authors ({', '.join(f'{k}={v!r}' for k, v in named.items())})."
            " The signature binds the first non-empty of requesting_agent, owner and author. Set one. The key was not "
            "read.")


def lineage_refusal(output_dir: Path, row: dict[str, str]) -> str | None:
    """Why the gate would refuse this row as an untraceable relaxing exception, or None.

    Runs the gate's own check (``decision_log._assert_relaxing_row_is_traceable``), so signer and gate cannot drift:
    in a governed workspace a relaxing row must name a ``derives_from`` lineage that resolves through the log.

    Args:
        output_dir: The team dir.
        row: The row being signed.

    Returns:
        The refusal sentence, or None.
    """
    from agentteams.cli import decision_log as dl

    try:
        dl._assert_relaxing_row_is_traceable(row, output_dir=output_dir, action=row.get("action_reviewed", ""))
    except RuntimeError as exc:
        return f"refusing to sign: {exc} The key was not read."
    return None


def append_refusal(row: dict[str, str], fieldnames: list[str] | None) -> str | None:
    """Why the decisions log cannot hold this row as signed, or None. A pure check: nothing is read or written.

    An existing log takes a row only when its header holds the signing columns and every key of the row (the append
    refuses an unknown key). A new log is created with fixed columns, and a populated key outside them would be
    dropped: a signed cell (``owner`` binds the author) voids the signature, and an unsigned one is lost unseen.

    Args:
        row: The row being signed, before its ``signature`` is set.
        fieldnames: The existing log's header, or None when the signer creates the log.

    Returns:
        The refusal sentence, or None.
    """
    kept = _kept_columns(fieldnames)
    if fieldnames is None:
        missing = {k for k, v in row.items() if (v or "").strip()} - kept
    else:
        missing = ({"signature", "sig_scheme", "key_id", "derives_from"} | set(row)) - kept
    if not missing:
        return None
    where = "the columns a new decisions log is created with" if fieldnames is None else "the decisions log's header"
    return (f"refusing to sign: {where} lack {sorted(missing)}, which this row carries, so the row could not be "
            "written as signed (name the author in \"author\"; migrate an older log with --migrate-decision-log). "
            "The key was not read.")


def author_refusal(output_dir: Path, row: dict[str, str], fieldnames: list[str] | None) -> str | None:
    """Why the row's author is not one the gate accepts, or None.

    The gate refuses an authorizing row (PASS, CONDITIONAL PASS, HALT-RETRACTED) whose author is off the roster,
    whatever its signature; a HALT is honoured unauthenticated, so it is not checked. The author is read from the
    cells the log keeps (:func:`stored_view`).

    Args:
        output_dir: The team dir.
        row: The row being signed.
        fieldnames: The existing log's header, or None for a new log.

    Returns:
        The refusal sentence, or None.
    """
    from agentteams.cli import decision_log as dl

    verdict = (row.get("verdict") or row.get("status") or "").strip().upper()
    if verdict not in {*dl.CLEARING_VERDICTS, dl._HALT_RETRACTION_VERDICT}:
        return None
    author = dl._decision_author(stored_view(row, fieldnames))
    try:
        approved_ok, approved = dl.author_is_approved(author, output_dir)
    except RuntimeError as exc:
        return f"refusing to sign: {exc}. The key was not read."
    if approved_ok:
        return None
    return (f"refusing to sign: the row's author is '{author or 'none'}', which is not an approved security author "
            f"in {output_dir / 'references' / dl._DECISION_AUTHORS_FILE} ({sorted(approved)}). The gate refuses such "
            "a row whatever its signature. Set \"author\" (or the log's requesting_agent/owner column) to a rostered "
            "author, or add one to the roster. The key was not read.")


def open_halt_refusal(output_dir: Path, row: dict[str, str], fieldnames: list[str] | None) -> str | None:
    """Why a clearance (PASS, CONDITIONAL PASS) cannot be signed under an open HALT, or None (#616).

    Such a row would be void at the gate once the HALT is retracted. The row is read as the log will store it
    (:func:`stored_view`: ``action_reviewed``/``verdict``, or ``decision``/``status`` in the nine-column schema), and
    every id it names is checked, with each ``derives_from`` parent the spec declares (a child inherits an ancestor's
    HALT). HALT and HALT-RETRACTED rows are not checked.

    Args:
        output_dir: The team dir.
        row: The row being signed.
        fieldnames: The existing log's header, or None for a new log.

    Returns:
        The refusal sentence, or None.
    """
    from agentteams.cli import decision_log as dl

    stored = stored_view(row, fieldnames)
    if (stored.get("verdict") or stored.get("status") or "").strip().upper() not in dl.CLEARING_VERDICTS:
        return None
    named = {(stored.get(k) or "").strip() for k in ("action_reviewed", "decision")} - {""}
    for halt_scan_action in sorted(named | dl._row_lineage(stored)):
        try:
            dl._assert_no_unretracted_halt(output_dir, action=halt_scan_action)
        except RuntimeError as exc:
            return (f"refusing to sign: '{halt_scan_action}' is under an open HALT ({exc}). Retract the HALT first, "
                    "then sign the clearance. The key was not read.")
    return None


def aggregate_cap_check(output_dir: Path, row: dict[str, str], *, relaxing: bool) -> tuple[str | None, str | None]:
    """The refusal or notice for a relaxing clearance its gate would not activate under the aggregate cap.

    Only a PASS / CONDITIONAL PASS that needs the operator's signature is checked
    (``exception_registry.signing_cap_check``). A row in a family whose gate checks the cap is refused; any other
    relaxing row is not registered by a gate, so the cap does not stop it, and gets a notice.

    Args:
        output_dir: The team dir.
        row: The row being signed.
        relaxing: Whether the row needs the operator's signature (``effect_classifier.requires_operator_signature``).

    Returns:
        ``(refusal, notice)``; both None when the row is not checked or is within the cap.
    """
    from agentteams.cli import decision_log as dl
    from agentteams.cli.exception_registry import signing_cap_check

    if not relaxing or (row.get("verdict") or row.get("status") or "").strip().upper() not in dl.CLEARING_VERDICTS:
        return None, None
    found = signing_cap_check(output_dir, (row.get("action_reviewed") or "").strip())
    if found is None:
        return None, None
    activating, message = found
    if activating:
        return f"refusing to sign: its gate would refuse to activate it: {message}. The key was not read.", None
    return None, f"{message}. This row is not registered by a gate, so the aggregate cap does not stop it."


def pre_key_refusal(output_dir: Path, row: dict[str, str], fieldnames: list[str] | None) -> str | None:
    """The first refusal for a fully built row, in the order ``--sign-decision`` reports them, or None.

    One author, an ``expires_at`` the gate can read (a PASS or CONDITIONAL PASS, a UTC offset, in the future), a
    relaxing row traceable as the gate requires, an authorizing author on the roster, no clearance
    under an open HALT, and a log that can hold every cell the row carries.

    Args:
        output_dir: The team dir.
        row: The row being signed, before its ``signature`` is set.
        fieldnames: The existing log's header, or None for a new log.

    Returns:
        The refusal sentence, or None.

    Raises:
        Nothing: each check turns the ``RuntimeError`` it can meet (an unreadable roster or log) into a refusal.
    """
    from agentteams.cli.decision_expiry import spec_expiry_refusal

    return (identity_refusal(row) or spec_expiry_refusal(row) or lineage_refusal(output_dir, row)
            or author_refusal(output_dir, row, fieldnames) or open_halt_refusal(output_dir, row, fieldnames)
            or append_refusal(row, fieldnames))


__all__ = ["aggregate_cap_check", "append_refusal", "author_refusal", "identity_refusal", "lineage_refusal",
           "open_halt_refusal", "pre_key_refusal", "sign_decision_team_refusal", "stored_view"]
