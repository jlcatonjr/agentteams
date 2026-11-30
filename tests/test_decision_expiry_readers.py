"""``expires_at`` is honoured wherever a decision row is treated as a live authorization, not only at the gate.

For each reader: an expired row stops authorizing (sensitivity), the same row with a future ``expires_at`` still
does, and a row WITHOUT ``expires_at`` behaves exactly as before the column existed (the stricter-only check). The
clock is injected (``decision_expiry._now``) instead of relying on far dates.
"""

from __future__ import annotations

import csv
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from agentteams.cli import decision_expiry
from agentteams.cli import decision_log as dl
from agentteams.cli import exception_registry as er
from agentteams.cli import sandbox_relaxation_gate as gate
from agentteams.cli import security_gate
from agentteams.sandbox_state import SandboxState
from tests._sandbox_gate_helpers import _COLUMNS, _baseline_row, _row, _stub_sig, _team

_T0 = datetime(2026, 11, 1, tzinfo=UTC)
_X_COLUMNS = [*_COLUMNS, "expires_at", "consumed"]


@pytest.fixture(autouse=True)
def _clock(monkeypatch):
    monkeypatch.setattr(decision_expiry, "_now", lambda: _T0)


def _expiring(action: str, expires_at: str | None, **kw) -> dict[str, str]:
    """A stub-signed PASS row for *action*, with *expires_at* signed into it (None: no such cell)."""
    row = _row(action, **kw)
    if expires_at is not None:
        row["expires_at"] = expires_at
        row["signature"] = _stub_sig(dl._decision_signature_values(row))
    return row


def _xlog(team: Path, *rows: dict[str, str], columns: list[str] = _X_COLUMNS) -> Path:
    path = team / "references" / "security-decisions.log.csv"
    with path.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows([{c: "" for c in _COLUMNS} | _baseline_row(), *rows])
    return path


def _st(*, os: bool = True) -> SandboxState:
    return SandboxState(os=os, os_reason="brief", wasm=False, wasm_reason="default-off", wasm_languages=(),
                        wasm_grants={}, model_substrate=None)


def _os_off() -> list[gate.Relaxation]:
    return gate.plan_relaxations(_st(), _st(os=False), framework_id="claude", profile_would_emit=True)


def _carry() -> list[gate.Relaxation]:
    return gate.plan_relaxations(_st(os=False), _st(os=False), framework_id="claude", profile_would_emit=True)


# --- standing carry-over and the registered sunset (sandbox, S-10 exempt and deprecation share these helpers) -----

def test_a_one_day_clearance_does_not_stand_for_the_ttl(tmp_path, stub_ed25519):
    team = _team(tmp_path)
    one_day = (_T0 + timedelta(days=1)).isoformat()
    _xlog(team, _expiring("sandbox-os-off:claude", one_day))
    gate.authorize(team, _os_off(), consume=True, now=_T0)
    [entry] = er.list_exceptions(team)
    assert datetime.fromisoformat(entry["expires"]) == _T0 + timedelta(days=1)   # min(sunset, expires_at)
    with pytest.raises(gate.SandboxRelaxationError, match="has lapsed"):   # the capped registry expiry lapsed
        gate.authorize(team, _carry(), consume=True, now=_T0 + timedelta(days=2))


def test_an_expired_bound_row_does_not_carry_over_even_with_a_later_registry_expiry(tmp_path, stub_ed25519, capsys):
    team = _team(tmp_path)
    _xlog(team, _expiring("sandbox-os-off:claude", (_T0 + timedelta(days=1)).isoformat()))
    gate.authorize(team, _os_off(), consume=True, now=_T0)
    registry = er.load_registry(team)
    registry["exceptions"][0]["expires"] = (_T0 + timedelta(days=80)).isoformat()   # the unsigned cell, rewritten
    er.write_registry(team, registry)
    with pytest.raises(gate.SandboxRelaxationError, match="has lapsed") as refused:
        gate.authorize(team, _carry(), consume=True, now=_T0 + timedelta(days=2))
    assert "is bound to a decision row that expired at" in str(refused.value) + capsys.readouterr().err


@pytest.mark.parametrize("expires_at", [None, "2027-06-01T00:00:00Z"])
def test_carry_over_without_or_with_a_later_expiry_is_unchanged(expires_at, tmp_path, stub_ed25519):
    """NEGATIVE CONTROL / stricter-only: no cell (or one after the TTL) registers signed date + TTL, as before."""
    team = _team(tmp_path)
    _xlog(team, _expiring("sandbox-os-off:claude", expires_at))
    gate.authorize(team, _os_off(), consume=True, now=_T0)
    [entry] = er.list_exceptions(team)
    assert datetime.fromisoformat(entry["expires"]) == datetime(2026, 10, 31, tzinfo=UTC) + timedelta(days=90)
    [cont] = gate.authorize(team, _carry(), consume=True, now=_T0 + timedelta(days=30))
    assert cont["authorization"] == "active-exception"


def test_the_sunset_helpers_are_unchanged_without_the_cell():
    row = _row("s10-cooldown-exempt:o/r", stamp="2026-10-31")
    assert gate._signed_sunset(row, 30) == datetime(2026, 11, 30, tzinfo=UTC)
    assert gate._signed_lapse_reason(row, _T0, 30) is None
    assert "lapsed at 2026-11-30" in gate._signed_lapse_reason(row, datetime(2026, 12, 1, tzinfo=UTC), 30)
    row["expires_at"] = "2026-11-05T00:00:00Z"
    assert gate._signed_sunset(row, 30) == datetime(2026, 11, 5, tzinfo=UTC)
    assert "expired at" in gate._signed_lapse_reason(row, datetime(2026, 11, 6, tzinfo=UTC), 30)
    row["expires_at"] = "2026-11-05"
    assert "unreadable expires_at" in gate._signed_lapse_reason(row, _T0, 30)


# --- the off state a spent one-shot clearance left behind -----------------------------------------------------------

def _spent_wasm_off(team: Path, expires_at: str | None) -> None:
    _xlog(team, _expiring("sandbox-wasm-off:claude", expires_at) | {"consumed": "yes"})


@pytest.mark.parametrize("expires_at, excused", [(None, True), ("2026-12-01T00:00:00Z", True),
                                                 ("2026-10-31T12:00:00Z", False), ("2026-12-01", False)])
def test_a_spent_off_state_ends_when_its_clearance_expires(expires_at, excused, tmp_path, stub_ed25519):
    team = _team(tmp_path)
    _spent_wasm_off(team, expires_at)
    assert gate._spent_off_decision(team, "sandbox-wasm-off:claude") is excused
    if excused:
        assert gate.spent_off_decision(team, "claude").startswith("op-2026@")
    else:
        with pytest.raises(gate.SandboxRelaxationError, match="expires_at|expired at"):
            gate.spent_off_decision(team, "claude")


# --- a toolchain group's derives_from parent ------------------------------------------------------------------------

@pytest.mark.parametrize("expires_at, holds", [(None, True), ("2026-12-01T00:00:00Z", True),
                                               ("2026-10-31T12:00:00Z", False)])
def test_an_expired_lineage_parent_no_longer_authorizes(expires_at, holds, tmp_path, stub_ed25519):
    from agentteams.cli import toolchain_group as tg

    team = _team(tmp_path)
    _xlog(team, _expiring("first-party-release-policy", expires_at))
    problem = tg.lineage_problem({"derives_from": "first-party-release-policy"}, team, (team,))
    assert (problem is None) is holds, problem
    if not holds:
        assert "expired at" in problem


# --- a vulnscan known entry's decision reference --------------------------------------------------------------------

_KNOWN_COLUMNS = ["date", "plan_slug", "step", "decision", "status", "conditions", "conditions_verified", "evidence",
                  "owner", "expires_at"]


@pytest.mark.parametrize("expires_at, void", [(None, False), ("2026-12-01T00:00:00Z", False),
                                              ("2026-10-31T12:00:00Z", True), ("2026-12-01", True)])
def test_a_known_entry_lapses_with_its_clearance(expires_at, void, tmp_path):
    from agentteams.vulnscan import known_report

    gov = tmp_path / "gov"
    (gov / "references").mkdir(parents=True)
    columns = _KNOWN_COLUMNS if expires_at is not None else _KNOWN_COLUMNS[:-1]
    with (gov / "references" / "security-decisions.log.csv").open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerow({"date": "2026-10-30", "plan_slug": "vk-plan", "step": "1", "decision": "PASS",
                         "status": "", "conditions_verified": "verified", "owner": "security",
                         "expires_at": expires_at or ""})
    record = {"decision_ref": {"plan_slug": "vk-plan", "step": "1"}, "entry_id": "vk-0123456789abcdef", "lineage": []}
    why = known_report._decision_problems(gov, record, _T0)
    assert bool(why) is void, why
    if void:
        assert "decision ref vk-plan/1" in why and ("expires_at" in why or "expired at" in why)


# --- waivers go through the same strict parser ------------------------------------------------------------------------

@pytest.mark.parametrize("value, ok", [("2099-01-01T00:00:00Z", True), ("2099-01-01T00:00:00+02:00", True),
                                       ("2099-01-01T00:00:00", False), ("2099-01-01", False), ("soon", False)])
def test_a_waiver_expiry_without_an_offset_refuses_cleanly(value, ok):
    waiver = {"action_reviewed": "overwrite", "conditions_verified": "verified", "approver": "a", "ticket_id": "T-1",
              "reason_code": "r", "expires_at": value, "max_uses": "1", "uses": "0"}
    if ok:   # the expiry passes; the waiver then fails on its (absent) signing key, a later check
        with pytest.raises(RuntimeError) as later:
            security_gate._validate_security_waiver(waiver, action="overwrite")
        assert "expires_at" not in str(later.value) and "expired" not in str(later.value)
        return
    with pytest.raises(RuntimeError, match="waiver expires_at is not an ISO-8601 timestamp with a UTC offset"):
        security_gate._validate_security_waiver(waiver, action="overwrite")


# --- a governance-log repair never moves or drops the cell ------------------------------------------------------------

def test_a_repair_never_moves_expires_at(tmp_path):
    from agentteams import governance_log_repair as repair

    assert "expires_at" in repair.DECISION_COLUMNS
    header = ["timestamp", "requesting_agent", "action_reviewed", "verdict", "conditions", "expires_at"]
    split = ["2026-11-01", "security", "overwrite", "PASS", "one file", " not two", "2026-12-01T00:00:00Z"]
    fixed, why = repair._propose(split, header)
    assert fixed is None and "expires_at" in why          # it sits after the re-join: refused, never shifted
    header_before = ["timestamp", "requesting_agent", "action_reviewed", "verdict", "expires_at", "conditions"]
    split_before = ["2026-11-01", "security", "overwrite", "PASS", "2026-12-01T00:00:00Z", "one file", " not two"]
    fixed, _why = repair._propose(split_before, header_before)
    assert fixed is not None and fixed[4] == "2026-12-01T00:00:00Z" and len(fixed) == len(header_before)


def test_the_waiver_check_follows_the_injected_clock(monkeypatch):
    """_clock sets 2026-11-01: a waiver expiring the day before has expired, one expiring the day after has not."""
    waiver = {"action_reviewed": "overwrite", "conditions_verified": "verified", "approver": "a", "ticket_id": "T-1",
              "reason_code": "r", "max_uses": "1", "uses": "0"}
    with pytest.raises(RuntimeError, match="waiver has expired"):
        security_gate._validate_security_waiver({**waiver, "expires_at": "2026-10-31T00:00:00Z"}, action="overwrite")
    with pytest.raises(RuntimeError) as later:   # passes the expiry, then fails on the absent signing key
        security_gate._validate_security_waiver({**waiver, "expires_at": "2026-11-02T00:00:00Z"}, action="overwrite")
    assert "expired" not in str(later.value)
