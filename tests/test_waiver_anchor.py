"""A waiver for an action whose HALT was retracted needs a log anchor placing it after the retraction.

Sensitivity tests with negative controls for ``security_gate._assert_waiver_not_older_than_a_retraction`` through the
destructive-action gate (``check_clearance`` reads; ``_assert_destructive_action_allowed`` spends). A waiver for an
action with no retraction behaves as before. Most cases use a HALT on a family id and a waiver for an instance under
it: the newest row matching the instance is then not the HALT itself (which the gate refuses on before any waiver).
"""

from __future__ import annotations

import csv
import hashlib
import hmac
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from agentteams.cli import decision_log as dl
from agentteams.cli import security_gate
from agentteams.cli.decision_chain import row_chain_digest

WAIVER_KEY = "5e4d3c2b1a0918273645f5e4d3c2b1a0"
DECISION_KEY = "0f1e2d3c4b5a69788796a5b4c3d2e1f00f1e2d3c4b5a69788796a5b4c3d2e1f0"
CHAINED = ["timestamp", "requesting_agent", "action_reviewed", "verdict", "conditions", "conditions_verified",
           "prev_digest"]
FAMILY = "server-apply"
ACTION = "server-apply:remove-path:host:/srv/x"
WAIVER_COLUMNS = ["timestamp", "waiver_id", "action_reviewed", "expires_at", "max_uses", "uses", "approver",
                  "ticket_id", "reason_code", "conditions_verified", "decisions_tip", "signature"]


def _row(action: str, verdict: str, **over: str) -> dict[str, str]:
    row = {"timestamp": "2026-11-01T00:00:00Z", "requesting_agent": "security", "action_reviewed": action,
           "verdict": verdict, "conditions_verified": "verified"}
    if verdict == "HALT-RETRACTED":
        row["conditions"] = "the HALT no longer applies"
    return row | over


def _chain(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    previous = ""
    for row in rows:
        row["prev_digest"] = previous
        previous = row_chain_digest(row)
    return rows


def _decisions(team: Path, rows: list[dict[str, str]], columns: list[str] = CHAINED) -> list[dict[str, str]]:
    path = team / "references" / "security-decisions.log.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    return rows


def _waiver(team: Path, action: str, tip: str = "", *, max_uses: int = 1) -> dict[str, str]:
    row = {"timestamp": datetime.now(UTC).isoformat(), "waiver_id": "waiver-001", "action_reviewed": action,
           "expires_at": (datetime.now(UTC) + timedelta(hours=2)).isoformat(), "max_uses": str(max_uses), "uses": "0",
           "approver": "security", "ticket_id": "SEC-1", "reason_code": "maintenance", "conditions_verified": "verified",
           "decisions_tip": tip}
    payload = "|".join(row[f] for f in security_gate._WAIVER_SIGNATURE_FIELDS)
    payload += f"|decisions_tip={tip}" if tip else ""
    row["signature"] = hmac.new(WAIVER_KEY.encode(), payload.encode(), hashlib.sha256).hexdigest()
    path = team / "references" / "security-waivers.log.csv"
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=WAIVER_COLUMNS)
        writer.writeheader()
        writer.writerow(row)
    return row


def _retracted(team: Path, action: str = FAMILY) -> list[dict[str, str]]:
    return _decisions(team, _chain([_row(action, "HALT"), _row(action, "HALT-RETRACTED")]))


def test_an_unanchored_waiver_is_refused_once_the_halt_is_retracted(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTTEAMS_WAIVER_SIGNING_KEY", WAIVER_KEY)
    _retracted(tmp_path)
    _waiver(tmp_path, ACTION)
    ok, why = security_gate.check_clearance(tmp_path, action=ACTION)
    assert not ok and "needs a log anchor" in why and "carries no decisions_tip" in why
    # Negative control: with no retraction for the action, the same waiver clears as before.
    _decisions(tmp_path, _chain([_row("prune", "HALT"), _row("prune", "HALT-RETRACTED")]))
    assert security_gate.check_clearance(tmp_path, action=ACTION) == (True, "")


def test_a_waiver_anchored_after_the_retraction_clears_and_keeps_its_anchor_when_spent(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTTEAMS_WAIVER_SIGNING_KEY", WAIVER_KEY)
    rows = _retracted(tmp_path)
    _waiver(tmp_path, ACTION, row_chain_digest(rows[-1]), max_uses=2)
    assert security_gate.check_clearance(tmp_path, action=ACTION) == (True, "")
    security_gate._assert_destructive_action_allowed(tmp_path, action=ACTION, consume=True)
    with (tmp_path / "references" / "security-waivers.log.csv").open(newline="") as fh:
        spent = list(csv.DictReader(fh))[0]
    assert spent["uses"] == "1" and spent["decisions_tip"] == row_chain_digest(rows[-1])
    assert security_gate.check_clearance(tmp_path, action=ACTION) == (True, "")   # re-signed with the anchor


def test_a_waiver_anchored_before_the_retraction_is_refused(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTTEAMS_WAIVER_SIGNING_KEY", WAIVER_KEY)
    rows = _retracted(tmp_path)
    _waiver(tmp_path, ACTION, row_chain_digest(rows[0]))
    ok, why = security_gate.check_clearance(tmp_path, action=ACTION)
    assert not ok and "anchored at row 1, before the retraction at row 2" in why


def test_an_anchor_that_names_no_row_is_refused(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTTEAMS_WAIVER_SIGNING_KEY", WAIVER_KEY)
    _retracted(tmp_path)
    _waiver(tmp_path, ACTION, "ab" * 32)
    ok, why = security_gate.check_clearance(tmp_path, action=ACTION)
    assert not ok and "names 0 rows" in why


def test_an_edited_anchor_fails_the_signature(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTTEAMS_WAIVER_SIGNING_KEY", WAIVER_KEY)
    rows = _retracted(tmp_path)
    waiver = _waiver(tmp_path, ACTION, row_chain_digest(rows[0]))
    waiver["decisions_tip"] = row_chain_digest(rows[-1])   # moved after the retraction without re-signing
    with (tmp_path / "references" / "security-waivers.log.csv").open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=WAIVER_COLUMNS)
        writer.writeheader()
        writer.writerow(waiver)
    ok, why = security_gate.check_clearance(tmp_path, action=ACTION)
    assert not ok and "signature verification failed" in why


def test_a_log_without_a_chain_column_cannot_place_an_anchor(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTTEAMS_WAIVER_SIGNING_KEY", WAIVER_KEY)
    rows = _decisions(tmp_path, [_row(FAMILY, "HALT"), _row(FAMILY, "HALT-RETRACTED")], CHAINED[:-1])
    _waiver(tmp_path, ACTION, row_chain_digest(rows[-1]))
    ok, why = security_gate.check_clearance(tmp_path, action=ACTION)
    assert not ok and "no prev_digest column" in why


def test_an_anchor_inside_the_legacy_prefix_is_refused(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTTEAMS_WAIVER_SIGNING_KEY", WAIVER_KEY)
    monkeypatch.setenv("AGENTTEAMS_DECISION_SIGNING_KEY", DECISION_KEY)
    columns = [*CHAINED[:-1], "author", "prev_digest", "signature"]
    retraction = _row(FAMILY, "HALT-RETRACTED") | {"prev_digest": ""}
    retraction["signature"] = dl.sign_decision_row(retraction, key=DECISION_KEY)
    rows = [_row(FAMILY, "HALT") | {"prev_digest": ""}, retraction]   # a signed log's unchained legacy prefix
    _decisions(tmp_path, rows, columns)
    _waiver(tmp_path, ACTION, row_chain_digest(rows[-1]))
    ok, why = security_gate.check_clearance(tmp_path, action=ACTION)
    assert not ok and "legacy prefix" in why
    # Negative control: a chained row after the prefix is a trusted anchor.
    after = _row("prune", "HALT") | {"prev_digest": row_chain_digest(rows[-1])}
    _decisions(tmp_path, [*rows, after], columns)
    _waiver(tmp_path, ACTION, row_chain_digest(after))
    assert security_gate.check_clearance(tmp_path, action=ACTION) == (True, "")


def test_a_waiver_no_longer_stands_in_for_a_clearance_the_retraction_voided(tmp_path, monkeypatch):
    # HALT, a PASS recorded under it, then the retraction: the PASS is void, and an unanchored waiver is too.
    monkeypatch.setenv("AGENTTEAMS_WAIVER_SIGNING_KEY", WAIVER_KEY)
    rows = _decisions(tmp_path, _chain([_row("overwrite", "HALT"), _row("overwrite", "PASS"),
                                        _row("overwrite", "HALT-RETRACTED")]))
    _waiver(tmp_path, "overwrite")
    ok, why = security_gate.check_clearance(tmp_path, action="overwrite")
    assert not ok and "needs a log anchor" in why
    # Negative control: a waiver anchored at the retraction clears.
    _waiver(tmp_path, "overwrite", row_chain_digest(rows[-1]))
    assert security_gate.check_clearance(tmp_path, action="overwrite") == (True, "")


def test_an_open_halt_is_still_checked_before_any_waiver(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTTEAMS_WAIVER_SIGNING_KEY", WAIVER_KEY)
    rows = _decisions(tmp_path, _chain([_row(FAMILY, "HALT")]))
    _waiver(tmp_path, ACTION, row_chain_digest(rows[-1]))
    ok, why = security_gate.check_clearance(tmp_path, action=ACTION)
    assert not ok and "has never been retracted" in why


def test_the_extra_ids_a_gate_checks_also_void_an_unanchored_waiver(tmp_path, monkeypatch):
    # A gate whose HALT checks cover more ids than the action (--merge-pr checks its families) voids a waiver over
    # those ids too, the way it voids an older clearance.
    monkeypatch.setenv("AGENTTEAMS_WAIVER_SIGNING_KEY", WAIVER_KEY)
    action, sibling = "deploy-merge:o/r#7", "deploy-family"
    rows = _decisions(tmp_path, _chain([_row(sibling, "HALT"), _row(sibling, "HALT-RETRACTED")]))
    _waiver(tmp_path, action)
    assert security_gate.check_clearance(tmp_path, action=action) == (True, "")   # the action's own ids: no retraction
    try:
        security_gate._assert_newest_clearance_not_void(tmp_path, action=action, also=(sibling,))
    except RuntimeError as exc:
        assert "needs a log anchor" in str(exc)
    else:
        raise AssertionError("an unanchored waiver survived a retraction on an id the gate checks")
    # Negative control: anchored after the retraction, it passes the same check.
    _waiver(tmp_path, action, row_chain_digest(rows[-1]))
    security_gate._assert_newest_clearance_not_void(tmp_path, action=action, also=(sibling,))


def test_an_exact_id_halt_that_is_still_the_newest_row_refuses_even_an_anchored_waiver(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTTEAMS_WAIVER_SIGNING_KEY", WAIVER_KEY)
    rows = _retracted(tmp_path, "overwrite")
    _waiver(tmp_path, "overwrite", row_chain_digest(rows[-1]))
    ok, why = security_gate.check_clearance(tmp_path, action="overwrite")
    assert not ok and "is HALT" in why
    # Negative control: a decision row recorded after the retraction clears the action.
    _decisions(tmp_path, _chain([*rows, _row("overwrite", "PASS")]))
    assert security_gate.check_clearance(tmp_path, action="overwrite") == (True, "")


def test_the_gates_own_extra_ids_also_void_an_unanchored_waiver(tmp_path, monkeypatch):
    # The destructive-action gate's `also` ids (a caller's further HALT ids) reach the waiver check too.
    monkeypatch.setenv("AGENTTEAMS_WAIVER_SIGNING_KEY", WAIVER_KEY)
    action, sibling = "deploy-merge:o/r#7", "deploy-family"
    rows = _decisions(tmp_path, _chain([_row(sibling, "HALT"), _row(sibling, "HALT-RETRACTED")]))
    _waiver(tmp_path, action)
    with pytest.raises(RuntimeError, match="needs a log anchor"):
        security_gate._assert_destructive_action_allowed(tmp_path, action=action, consume=False, also=(sibling,))
    # Negative controls: without the extra id it clears as before, and anchored after the retraction it clears.
    security_gate._assert_destructive_action_allowed(tmp_path, action=action, consume=False)
    _waiver(tmp_path, action, row_chain_digest(rows[-1]))
    security_gate._assert_destructive_action_allowed(tmp_path, action=action, consume=False, also=(sibling,))
