"""A decision row may appear only once, and each use of a clearance is recorded as its own ``USED`` row.

Sensitivity tests with negative controls for ``agentteams.cli.decision_uses``, through the gate that uses it
(``security_gate``), the integrity report (``decision_chain.describe_log_chain``), the spent-row check of the
sandbox gate and the migration's revocation list.
"""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from agentteams.cli import decision_log as dl
from agentteams.cli import security_gate
from agentteams.cli.decision_chain import describe_log_chain, row_chain_digest, verify_chain
from agentteams.cli.decision_uses import (
    USED_VERDICT,
    assert_no_duplicate_clearing_rows,
    duplicate_clearing_rows,
    is_spent,
    row_identity,
    used_identities,
)

KEY = "0f1e2d3c4b5a69788796a5b4c3d2e1f00f1e2d3c4b5a69788796a5b4c3d2e1f0"
SIGNED = ["timestamp", "requesting_agent", "action_reviewed", "verdict", "conditions", "conditions_verified",
          "author", "signature"]
CHAINED = ["timestamp", "requesting_agent", "action_reviewed", "verdict", "conditions", "conditions_verified",
           "prev_digest"]


def _path(team: Path) -> Path:
    return team / "references" / "security-decisions.log.csv"


def _write(team: Path, columns: list[str], rows: list[dict[str, str]]) -> Path:
    path = _path(team)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows({c: r.get(c, "") for c in columns} for r in rows)
    return path


def _read(team: Path) -> list[dict[str, str]]:
    with _path(team).open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def _signed(action: str, stamp: str = "2026-11-01T00:00:00Z") -> dict[str, str]:
    row = {"timestamp": stamp, "requesting_agent": "security", "action_reviewed": action, "verdict": "PASS",
           "conditions_verified": "verified", "author": "security"}
    row["signature"] = dl.sign_decision_row(row, key=KEY)
    return row


def _chain(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    previous = ""
    for row in rows:
        row["prev_digest"] = previous
        previous = row_chain_digest(row)
    return rows


def _plain(action: str, verdict: str = "PASS", stamp: str = "2026-11-01T00:00:00Z") -> dict[str, str]:
    return {"timestamp": stamp, "requesting_agent": "security", "action_reviewed": action, "verdict": verdict,
            "conditions_verified": "verified"}


# --- a decision row may appear only once ------------------------------------------------------------------------

def test_a_signed_clearing_row_that_appears_twice_refuses_the_log(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTTEAMS_DECISION_SIGNING_KEY", KEY)
    row = _signed("overwrite")
    _write(tmp_path, SIGNED, [row, dict(row)])
    ok, why = security_gate.check_clearance(tmp_path, action="overwrite")
    assert not ok and "appear only once" in why and "row 2 (line 3) repeats row 1 (line 2)" in why
    # Negative control: two distinct signed rows for the same action are an ordinary log.
    _write(tmp_path, SIGNED, [row, _signed("overwrite", stamp="2026-11-02T00:00:00Z")])
    assert security_gate.check_clearance(tmp_path, action="overwrite") == (True, "")


def test_a_copy_whose_signature_differs_only_in_case_is_the_same_row(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTTEAMS_DECISION_SIGNING_KEY", KEY)
    row = _signed("overwrite")
    copy = row | {"signature": row["signature"].upper()}
    _write(tmp_path, SIGNED, [copy])
    assert security_gate.check_clearance(tmp_path, action="overwrite") == (True, "")   # the verifier ignores case
    _write(tmp_path, SIGNED, [row, copy])
    ok, why = security_gate.check_clearance(tmp_path, action="overwrite")
    assert not ok and "row 2 (line 3) repeats row 1 (line 2)" in why
    used = _plain("overwrite", verdict=USED_VERDICT) | {"conditions_verified": row_identity(row)}
    assert is_spent(copy, used_identities([used]))
    # Negative control: a different signature is a different row.
    other = row | {"signature": "ab" * 32}
    assert row_identity(other) != row_identity(row) and not is_spent(other, used_identities([used]))


def test_the_identity_reads_a_hex_signature_as_its_bytes():
    row = _plain("overwrite")
    hexsig = "ab12" * 16
    spaced = " ".join(hexsig[i:i + 2] for i in range(0, len(hexsig), 2)).upper()
    assert row_identity(row | {"signature": hexsig}) == row_identity(row | {"signature": spaced})
    assert row_identity(row | {"signature": "stubABC"}) == row_identity(row | {"signature": "stubabc"})   # not hex


def test_the_refusal_says_how_to_restore_the_log(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTTEAMS_DECISION_SIGNING_KEY", KEY)
    row = _signed("overwrite", stamp="2026-11-01")   # a date-only stamp: the same PASS twice in a day is one row
    _write(tmp_path, SIGNED, [row, dict(row)])
    ok, why = security_gate.check_clearance(tmp_path, action="overwrite")
    assert not ok and "operator removes one copy" in why and "keep the copy marked spent" in why and "--verify-integrity" in why
    assert "distinct timestamp" in why and "restores" not in why
    lines, broken = describe_log_chain(tmp_path)
    assert broken and any("distinct timestamp" in line for line in lines)


def test_unsigned_identical_rows_are_not_compared(tmp_path):
    # An unsigned log authenticates no row; identical unsigned rows occur in ordinary logs and stay accepted.
    _write(tmp_path, CHAINED[:-1], [_plain("overwrite"), _plain("overwrite")])
    assert security_gate.check_clearance(tmp_path, action="overwrite") == (True, "")
    assert duplicate_clearing_rows([_plain("overwrite"), _plain("overwrite")]) == []


def test_a_repeated_halt_or_other_verdict_is_not_a_repeated_clearance():
    halt = _plain("overwrite", verdict="HALT") | {"signature": "ab" * 32}
    assert duplicate_clearing_rows([halt, dict(halt)]) == []
    assert_no_duplicate_clearing_rows([halt, dict(halt)])


def test_the_integrity_report_names_the_repeat(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTTEAMS_DECISION_SIGNING_KEY", KEY)
    row = _signed("overwrite")
    _write(tmp_path, SIGNED, [row, _signed("prune"), dict(row)])
    lines, broken = describe_log_chain(tmp_path)
    assert broken and any("row 3 (line 4) repeats row 1 (line 2)" in line for line in lines), lines
    # Negative control: the same log without the repeat reports no failure.
    _write(tmp_path, SIGNED, [row, _signed("prune")])
    lines, broken = describe_log_chain(tmp_path)
    assert not broken and not any("repeat" in line for line in lines), lines


# --- a use is recorded as its own row ---------------------------------------------------------------------------

def test_a_use_appends_a_used_row_that_carries_the_chain_link(tmp_path):
    _write(tmp_path, CHAINED, _chain([_plain("prune", stamp="2026-11-01T00:00:00Z"), _plain("overwrite")]))
    before = _read(tmp_path)
    security_gate._assert_destructive_action_allowed(tmp_path, action="overwrite", consume=True)
    rows = _read(tmp_path)
    assert len(rows) == len(before) + 1 and rows[1]["consumed"] == "yes"
    used = rows[-1]
    assert used["verdict"] == USED_VERDICT and used["action_reviewed"] == "overwrite"
    assert used["conditions_verified"] == row_identity(rows[1])
    assert used["prev_digest"] == row_chain_digest(rows[1])
    fieldnames = list(rows[0].keys())
    verify_chain(rows, fieldnames, signing_active=False)   # the appended row extends the chain
    # Negative control: a read-only check appends nothing.
    _write(tmp_path, CHAINED, _chain([_plain("overwrite")]))
    security_gate.check_clearance(tmp_path, action="overwrite")
    assert len(_read(tmp_path)) == 1


def test_a_blanked_consumed_cell_leaves_the_clearance_spent(tmp_path):
    _write(tmp_path, CHAINED, _chain([_plain("overwrite")]))
    security_gate._assert_destructive_action_allowed(tmp_path, action="overwrite", consume=True)
    rows = _read(tmp_path)
    rows[0]["consumed"] = ""
    _write(tmp_path, list(rows[0].keys()), rows)
    ok, why = security_gate.check_clearance(tmp_path, action="overwrite")
    assert not ok and "already consumed" in why
    # Negative control: a new clearance recorded after the use clears.
    rows.append(_plain("overwrite", stamp="2026-11-03T00:00:00Z") | {"prev_digest": row_chain_digest(rows[-1])})
    _write(tmp_path, list(rows[0].keys()), rows)
    assert security_gate.check_clearance(tmp_path, action="overwrite") == (True, "")


def test_a_used_row_for_the_rows_identity_spends_it_even_when_it_is_not_the_newest_row(tmp_path):
    cleared = _plain("overwrite-7")
    marker = _plain("unrelated", verdict=USED_VERDICT) | {"conditions_verified": row_identity(cleared)}
    _write(tmp_path, CHAINED[:-1], [marker, cleared])
    assert security_gate._latest_security_decision(tmp_path, action="overwrite") is None
    assert is_spent(cleared, used_identities([marker, cleared]))
    # Negative control: a USED row for another identity spends nothing.
    other = marker | {"conditions_verified": row_identity(_plain("overwrite-8"))}
    _write(tmp_path, CHAINED[:-1], [other, cleared])
    assert security_gate._latest_security_decision(tmp_path, action="overwrite")["action_reviewed"] == "overwrite-7"


def test_the_used_row_is_written_in_the_current_schemas_columns(tmp_path):
    columns = ["date", "plan_slug", "step", "decision", "status", "conditions", "conditions_verified", "evidence",
               "owner"]
    _write(tmp_path, columns, [{"date": "2026-11-01", "decision": "prune", "status": "PASS",
                                "conditions_verified": "verified", "owner": "security"}])
    security_gate._assert_destructive_action_allowed(tmp_path, action="prune", consume=True)
    used = _read(tmp_path)[-1]
    assert used["decision"] == "prune" and used["status"] == USED_VERDICT
    with pytest.raises(RuntimeError, match="already consumed"):
        security_gate._assert_destructive_action_allowed(tmp_path, action="prune", consume=False)


def test_a_failed_use_record_refuses_the_action(tmp_path, monkeypatch):
    _write(tmp_path, CHAINED, _chain([_plain("overwrite")]))

    def refuse(*_a, **_k):
        raise ValueError("refused")

    monkeypatch.setattr("agentteams.governance_logs.append_row", refuse)
    with pytest.raises(RuntimeError, match="unable to record the use"):
        security_gate._assert_destructive_action_allowed(tmp_path, action="overwrite", consume=True)
    assert _read(tmp_path)[0]["consumed"] == "yes"   # the clearance is spent all the same


def test_the_migration_does_not_list_a_clearance_a_used_row_spent():
    from agentteams.cli.decision_log_migrate import _revoked_rows

    cleared = _plain("overwrite")
    used = _plain("overwrite", verdict=USED_VERDICT) | {"conditions_verified": row_identity(cleared)}
    columns = list(cleared.keys())
    records = [(2, 2, [cleared[c] for c in columns]), (3, 3, [used[c] for c in columns])]
    assert _revoked_rows(columns, records) == []
    # Negative control: without the USED row the clearance is live and listed.
    assert [r.line for r in _revoked_rows(columns, records[:1])] == [2]


def test_the_sandbox_spent_row_check_reads_a_used_row(tmp_path, stub_ed25519):
    from agentteams.cli import sandbox_relaxation_gate as G
    from tests._sandbox_gate_helpers import _COLUMNS, _baseline_row, _row, _team

    team = _team(tmp_path)
    action = "sandbox-wasm-off:claude"
    row = _row(action)
    used = {c: "" for c in _COLUMNS} | {"timestamp": "2026-11-01", "action_reviewed": action,
                                        "verdict": USED_VERDICT, "conditions_verified": row_identity(row)}
    _write(team, [*_COLUMNS, "consumed"], [{c: "" for c in _COLUMNS} | _baseline_row(), row, used])
    assert G._spent_off_decision(team, action) is True   # the cell is blank; the USED row records the use
    # Negative control: without the USED row (and with the cell blank) the row is not spent.
    _write(team, [*_COLUMNS, "consumed"], [{c: "" for c in _COLUMNS} | _baseline_row(), row])
    assert G._spent_off_decision(team, action) is False


# --- the exact spending path (a caller's row_check) follows the same rules ------------------------------------

def _normalized(row: dict[str, str]) -> dict[str, str]:
    return {k: (v or "") for k, v in row.items()}


def test_the_exact_path_never_falls_through_past_a_spent_copy_of_the_selection(tmp_path):
    columns = [*CHAINED[:-1], "consumed"]
    _write(tmp_path, columns, [_plain("overwrite"), _plain("overwrite") | {"consumed": "yes"}])
    selected = _normalized(_read(tmp_path)[0])
    with pytest.raises(RuntimeError, match="already spent"):
        security_gate._consume_security_decision_use(tmp_path, selected, action="overwrite", exact=True)
    assert _read(tmp_path)[0]["consumed"] == "" and len(_read(tmp_path)) == 2
    # Negative control: with no spent copy, the exact path spends the row and records the use.
    _write(tmp_path, columns, [_plain("overwrite")])
    security_gate._consume_security_decision_use(tmp_path, _normalized(_read(tmp_path)[0]), action="overwrite",
                                                 exact=True)
    rows = _read(tmp_path)
    assert rows[0]["consumed"] == "yes" and rows[-1]["verdict"] == USED_VERDICT


def test_the_exact_path_refuses_a_row_a_used_row_already_spent(tmp_path):
    cleared = _plain("overwrite")
    used = _plain("overwrite", verdict=USED_VERDICT) | {"conditions_verified": row_identity(cleared)}
    _write(tmp_path, CHAINED[:-1], [cleared, used])
    with pytest.raises(RuntimeError, match="already spent"):
        security_gate._consume_security_decision_use(tmp_path, _normalized(cleared), action="overwrite", exact=True)
    assert len(_read(tmp_path)) == 2   # no second use row


def test_a_row_check_spends_once_and_records_the_use(tmp_path):
    _write(tmp_path, CHAINED, _chain([_plain("overwrite")]))
    seen = []
    security_gate._assert_destructive_action_allowed(tmp_path, action="overwrite", consume=True,
                                                     row_check=seen.append)
    rows = _read(tmp_path)
    assert seen and rows[0]["consumed"] == "yes" and rows[-1]["verdict"] == USED_VERDICT
    rows[0]["consumed"] = ""   # a blanked cell: the use row still spends it
    _write(tmp_path, list(rows[0].keys()), rows)
    with pytest.raises(RuntimeError, match="no unconsumed 'overwrite' decision"):
        security_gate._assert_destructive_action_allowed(tmp_path, action="overwrite", consume=True,
                                                         row_check=seen.append)


def _race_spends_the_selection(monkeypatch, team: Path) -> None:
    """Make the selected row spent between the gate's read and the consume step's re-read."""
    original = security_gate._latest_security_decision_at

    def select_then_spend(read, *, action):
        found = original(read, action=action)
        if found[0] is not None:
            rows = _read(team)
            rows[found[1]]["consumed"] = "yes"
            _write(team, list(rows[0].keys()), rows)
        return found

    monkeypatch.setattr(security_gate, "_latest_security_decision_at", select_then_spend)


def test_a_selection_spent_before_the_consume_step_is_not_replaced_by_an_older_row(tmp_path, monkeypatch):
    columns = [*CHAINED[:-1], "consumed"]
    older = _plain("overwrite")                                  # same action, verdict and timestamp
    selected = _plain("overwrite") | {"requesting_agent": "@security"}   # a different row (identity)
    _write(tmp_path, columns, [older, selected])
    _race_spends_the_selection(monkeypatch, tmp_path)
    with pytest.raises(RuntimeError, match="already spent"):
        security_gate._assert_destructive_action_allowed(tmp_path, action="overwrite", consume=True)
    rows = _read(tmp_path)
    assert rows[0]["consumed"] == "" and len(rows) == 2   # the older row was not spent in its place


def test_without_the_race_the_selected_row_is_the_one_spent(tmp_path):
    columns = [*CHAINED[:-1], "consumed"]
    older = _plain("overwrite")
    selected = _plain("overwrite") | {"requesting_agent": "@security"}
    _write(tmp_path, columns, [older, selected])
    security_gate._assert_destructive_action_allowed(tmp_path, action="overwrite", consume=True)
    rows = _read(tmp_path)
    assert rows[0]["consumed"] == "" and rows[1]["consumed"] == "yes"
    assert rows[-1]["verdict"] == USED_VERDICT and rows[-1]["conditions_verified"] == row_identity(rows[1])
