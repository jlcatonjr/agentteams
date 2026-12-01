"""The newest matching clearance decides; a consumed one is never replaced by an older one (C-5, 2026-10-07).

Reported from mathAgents' P5 render: skipping consumed rows promoted an older, unconsumed PASS that a later
clearance had superseded, so that older clearance could be replayed.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from agentteams.cli.security_gate import (_assert_destructive_action_allowed, _latest_security_decision, check_clearance,
                                          _latest_security_waiver, latest_security_decision,
                                          latest_security_waiver)
from tests.test_build_team_security_gates import (_future_iso, _past_iso, _waiver_signature,
                                                  _write_security_waiver_log)


def _log(output_dir: Path, rows: list[tuple[str, str, str, str]]) -> None:
    refs = output_dir / "references"
    refs.mkdir(parents=True, exist_ok=True)
    header = "timestamp,requesting_agent,action_reviewed,verdict,conditions,conditions_verified,consumed\n"
    body = "".join(f"{ts},security,{action},{verdict},,verified,{consumed}\n" for ts, action, verdict, consumed in rows)
    (refs / "security-decisions.log.csv").write_text(header + body, encoding="utf-8")


def test_a_superseded_pass_is_not_replayed_once_its_successor_is_consumed(tmp_path):
    _log(tmp_path, [("2026-10-07T10:00:00Z", "prune-001", "PASS", ""),       # older, never used
                    ("2026-10-07T11:00:00Z", "prune-002", "PASS", "yes")])   # newer, already used
    assert _latest_security_decision(tmp_path, action="prune") is None
    with pytest.raises(RuntimeError, match="newest one is already consumed"):
        _assert_destructive_action_allowed(tmp_path, action="prune")


def test_the_newest_unconsumed_pass_still_clears(tmp_path):
    _log(tmp_path, [("2026-10-07T10:00:00Z", "prune-001", "PASS", "yes"),
                    ("2026-10-07T11:00:00Z", "prune-002", "PASS", "")])
    assert _latest_security_decision(tmp_path, action="prune")["action_reviewed"] == "prune-002"
    _assert_destructive_action_allowed(tmp_path, action="prune")


def test_a_consumed_row_for_another_action_does_not_block(tmp_path):
    _log(tmp_path, [("2026-10-07T10:00:00Z", "prune-001", "PASS", ""),
                    ("2026-10-07T11:00:00Z", "overwrite-001", "PASS", "yes")])
    assert _latest_security_decision(tmp_path, action="prune")["action_reviewed"] == "prune-001"


def test_consuming_the_newest_blocks_a_second_use(tmp_path):
    _log(tmp_path, [("2026-10-07T10:00:00Z", "prune-001", "PASS", ""),
                    ("2026-10-07T11:00:00Z", "prune-002", "PASS", "")])
    _assert_destructive_action_allowed(tmp_path, action="prune", consume=True)   # uses prune-002
    with pytest.raises(RuntimeError, match="already consumed"):
        _assert_destructive_action_allowed(tmp_path, action="prune")             # prune-001 can't stand in


# --- #638: the public, read-only wrappers select exactly what the private lookups select -------------------------
@pytest.mark.parametrize("rows, action", [
    ([("2026-10-07T10:00:00Z", "prune-001", "PASS", ""), ("2026-10-07T11:00:00Z", "prune-002", "PASS", "yes")], "prune"),
    ([("2026-10-07T10:00:00Z", "prune-001", "PASS", "yes"), ("2026-10-07T11:00:00Z", "prune-002", "PASS", "")], "prune"),
    ([("2026-10-07T10:00:00Z", "prune-001", "HALT", "")], "prune"),
    ([("2026-10-07T10:00:00Z", "overwrite-001", "PASS", "")], "prune"),
])
def test_latest_security_decision_public_matches_private(tmp_path, rows, action):
    _log(tmp_path, rows)
    log = tmp_path / "references" / "security-decisions.log.csv"
    before = log.read_bytes()
    public = latest_security_decision(tmp_path, action=action)
    assert public == _latest_security_decision(tmp_path, action=action)
    assert log.read_bytes() == before  # read-only: nothing consumed or rewritten
    if public is not None:  # a copy: editing it cannot reach the gate's own row
        public["verdict"] = "EDITED"
        assert _latest_security_decision(tmp_path, action=action)["verdict"] != "EDITED"


def test_latest_security_decision_with_no_log_is_none(tmp_path):
    assert latest_security_decision(tmp_path, action="prune") is None


def test_latest_security_waiver_public_matches_private(tmp_path, monkeypatch):
    key = "test-waiver-key-0123456789abcdef"
    monkeypatch.setenv("AGENTTEAMS_WAIVER_SIGNING_KEY", key)
    assert latest_security_waiver(tmp_path, action="prune") is None  # no log
    waiver = {"timestamp": _past_iso(2), "waiver_id": "waiver-prune-001", "action_reviewed": "prune",
              "expires_at": _future_iso(2), "max_uses": "1", "uses": "0", "approver": "security",
              "ticket_id": "SEC-1234", "reason_code": "maintenance", "conditions_verified": "verified", "signature": ""}
    waiver["signature"] = _waiver_signature(waiver, key)
    _write_security_waiver_log(tmp_path, [waiver])
    log = tmp_path / "references" / "security-waivers.log.csv"
    before = log.read_bytes()
    public = latest_security_waiver(tmp_path, action="prune")
    assert public == _latest_security_waiver(tmp_path, action="prune") and public["waiver_id"] == "waiver-prune-001"
    assert log.read_bytes() == before  # no use counted
    # Sensitivity: a waiver whose signature no longer verifies is refused by both, with the same message.
    _write_security_waiver_log(tmp_path, [dict(waiver, signature="0" * 64)])
    with pytest.raises(RuntimeError, match="signature verification failed"):
        latest_security_waiver(tmp_path, action="prune")
    with pytest.raises(RuntimeError, match="signature verification failed"):
        _latest_security_waiver(tmp_path, action="prune")


def test_the_security_gate_api_page_matches_the_signatures():
    """docs_src/api-reference/security-gate.md has no module of its own name, so its headings are checked here."""
    import inspect
    import re

    from agentteams.cli import security_gate
    page = (Path(__file__).resolve().parents[1] / "docs_src" / "api-reference" / "security-gate.md").read_text("utf-8")
    headings = dict(re.findall(r"^### `(\w+)\(([^`]*)\)`", page, re.M))
    assert set(headings) == {"check_clearance", "latest_security_decision", "latest_security_waiver"}
    for name, params in headings.items():
        documented = [p.strip().split("=")[0] for p in params.split(",")]
        real = inspect.signature(getattr(security_gate, name)).parameters.values()
        expected = []
        for p in real:
            if p.kind is p.KEYWORD_ONLY and "*" not in expected:
                expected.append("*")
            expected.append(p.name)
        assert documented == expected, name


def test_a_waiver_the_lookup_returns_never_overrides_a_halt(tmp_path, monkeypatch):
    """latest_security_waiver consults no HALT; check_clearance does, and the HALT wins (C-2; #638 review S1)."""
    key = "test-waiver-key-0123456789abcdef"
    monkeypatch.setenv("AGENTTEAMS_WAIVER_SIGNING_KEY", key)
    waiver = {"timestamp": _past_iso(2), "waiver_id": "waiver-prune-009", "action_reviewed": "prune",
              "expires_at": _future_iso(2), "max_uses": "1", "uses": "0", "approver": "security",
              "ticket_id": "SEC-1239", "reason_code": "maintenance", "conditions_verified": "verified", "signature": ""}
    waiver["signature"] = _waiver_signature(waiver, key)
    _write_security_waiver_log(tmp_path, [waiver])
    _log(tmp_path, [("2026-10-07T10:00:00Z", "prune-001", "HALT", "")])
    assert latest_security_waiver(tmp_path, action="prune") is not None  # the lookup finds a valid waiver
    allowed, reason = check_clearance(tmp_path, action="prune")
    assert allowed is False and "HALT" in reason
    # Control: without the HALT the same waiver clears, so the refusal above is the HALT's.
    _log(tmp_path, [])
    assert check_clearance(tmp_path, action="prune") == (True, "")
