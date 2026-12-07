"""Tests for the aggregate/proliferation guard (exception_registry.py, Workstream C — G1)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from agentteams.cli import exception_registry as er

_NOW = "2026-09-14T00:00:00Z"
_FUTURE = "2099-01-01T00:00:00Z"
_PAST = "2000-01-01T00:00:00Z"


def _write(root: Path, registry: dict) -> None:
    (root / "references").mkdir(parents=True, exist_ok=True)
    (root / er.EXCEPTION_REGISTRY_REL).write_text(json.dumps(registry), encoding="utf-8")


def _entry(id_: str, **over) -> dict:
    base = {"id": id_, "scope": "x", "status": "active", "expires": _FUTURE,
            "max_activations": 5, "activations": 0, "relaxing": True}
    base.update(over)
    return base


# --- load / shape -----------------------------------------------------------------------------


def test_absent_registry_is_empty_skeleton(tmp_path):
    reg = er.load_registry(tmp_path)
    assert reg["exceptions"] == []


def test_malformed_json_fails_closed(tmp_path):
    (tmp_path / "references").mkdir()
    (tmp_path / er.EXCEPTION_REGISTRY_REL).write_text("{not json", encoding="utf-8")
    with pytest.raises(er.ExceptionRegistryError):
        er.load_registry(tmp_path)


def test_wrong_shape_fails_closed(tmp_path):
    _write(tmp_path, {"version": 1, "exceptions": "nope"})
    with pytest.raises(er.ExceptionRegistryError):
        er.load_registry(tmp_path)


# --- active-set accounting --------------------------------------------------------------------


def test_active_excludes_terminal_expired_exhausted(tmp_path):
    reg = {"cap": {"max_active_relaxing": 10}, "exceptions": [
        _entry("a"),
        _entry("b", status="declined"),
        _entry("c", expires=_PAST),
        _entry("d", max_activations=2, activations=2),
    ]}
    active = er.active_relaxing_exceptions(reg, now=None)
    assert [e["id"] for e in active] == ["a"]


def test_non_relaxing_entry_not_counted(tmp_path):
    reg = {"cap": {"max_active_relaxing": 10}, "exceptions": [_entry("a", relaxing=False)]}
    assert er.active_relaxing_exceptions(reg) == []


def test_missing_relaxing_field_counts_as_relaxing(tmp_path):
    e = _entry("a")
    del e["relaxing"]
    reg = {"cap": {"max_active_relaxing": 10}, "exceptions": [e]}
    assert len(er.active_relaxing_exceptions(reg)) == 1


# --- aggregate cap (G1) -----------------------------------------------------------------------


def test_cap_blocks_activation_over_limit(tmp_path):
    _write(tmp_path, {"cap": {"max_active_relaxing": 1}, "exceptions": [_entry("a")]})
    with pytest.raises(er.ExceptionRegistryError, match="over the cap"):
        er.assert_within_aggregate_cap(tmp_path, adding=1)


def test_cap_allows_activation_within_limit(tmp_path):
    _write(tmp_path, {"cap": {"max_active_relaxing": 2}, "exceptions": [_entry("a")]})
    er.assert_within_aggregate_cap(tmp_path, adding=1)  # 1 active + 1 = 2 == cap, allowed


def test_default_cap_is_one(tmp_path):
    _write(tmp_path, {"exceptions": [_entry("a")]})
    with pytest.raises(er.ExceptionRegistryError, match="cap of 1"):
        er.assert_within_aggregate_cap(tmp_path, adding=1)


def test_lapsed_active_exception_blocks_cap_check(tmp_path):
    # An active-but-expired entry makes the whole guard refuse (stale registry, untrustworthy).
    _write(tmp_path, {"cap": {"max_active_relaxing": 5},
                      "exceptions": [_entry("stale", expires=_PAST)]})
    with pytest.raises(er.ExceptionRegistryError, match="active-but-expired"):
        er.assert_within_aggregate_cap(tmp_path, adding=1)


def test_bad_cap_value_fails_closed(tmp_path):
    _write(tmp_path, {"cap": {"max_active_relaxing": "lots"}, "exceptions": []})
    with pytest.raises(er.ExceptionRegistryError):
        er.assert_within_aggregate_cap(tmp_path, adding=1)


# --- audit / list -----------------------------------------------------------------------------


def test_audit_reports_lapsed_and_is_clean_otherwise(tmp_path):
    _write(tmp_path, {"cap": {"max_active_relaxing": 5}, "exceptions": [_entry("a")]})
    assert er.audit_exceptions(tmp_path) == []
    _write(tmp_path, {"cap": {"max_active_relaxing": 5},
                      "exceptions": [_entry("stale", expires=_PAST)]})
    problems = er.audit_exceptions(tmp_path)
    assert any("expired" in p for p in problems)


def test_malformed_expires_fails_closed(tmp_path):
    _write(tmp_path, {"cap": {"max_active_relaxing": 5},
                      "exceptions": [_entry("a", expires="not-a-date")]})
    problems = er.audit_exceptions(tmp_path)
    assert any("malformed expires" in p for p in problems)


def test_write_then_read_roundtrip(tmp_path):
    reg = {"version": 1, "cap": {"max_active_relaxing": 3}, "exceptions": [_entry("a")]}
    er.write_registry(tmp_path, reg)
    assert er.list_exceptions(tmp_path)[0]["id"] == "a"


def test_write_refuses_malformed(tmp_path):
    with pytest.raises(er.ExceptionRegistryError):
        er.write_registry(tmp_path, {"exceptions": "nope"})


# --- Workstream F: declined terminal state + re-mint block + chain-id --------------------------


def test_register_exception_activates_within_cap(tmp_path):
    _write(tmp_path, {"cap": {"max_active_relaxing": 2}, "exceptions": []})
    er.register_exception(tmp_path, {"id": "e1", "scope": "grant-x", "expires": _FUTURE})
    assert er.list_exceptions(tmp_path)[0]["status"] == "active"


def test_register_exception_blocked_by_cap(tmp_path):
    _write(tmp_path, {"cap": {"max_active_relaxing": 1}, "exceptions": [_entry("a")]})
    with pytest.raises(er.ExceptionRegistryError, match="over the cap"):
        er.register_exception(tmp_path, {"id": "e2", "scope": "grant-x", "expires": _FUTURE})


def test_declined_is_terminal_and_not_active(tmp_path):
    _write(tmp_path, {"cap": {"max_active_relaxing": 5}, "exceptions": [_entry("a")]})
    er.mark_declined(tmp_path, "a", reason="unsafe", chain_id="chain-1")
    assert er.active_relaxing_exceptions(er.load_registry(tmp_path)) == []
    entry = er.list_exceptions(tmp_path)[0]
    assert entry["status"] == "declined" and entry["declined_reason"] == "unsafe"


def test_declined_cannot_be_silently_reminted(tmp_path):
    _write(tmp_path, {"cap": {"max_active_relaxing": 5}, "exceptions": [_entry("a")]})
    er.mark_declined(tmp_path, "a", reason="unsafe")
    with pytest.raises(er.ExceptionRegistryError, match="silently re-mint"):
        er.register_exception(tmp_path, {"id": "a", "scope": "grant-x", "expires": _FUTURE})


def test_declined_reactivation_requires_reason(tmp_path):
    _write(tmp_path, {"cap": {"max_active_relaxing": 5}, "exceptions": [_entry("a")]})
    er.mark_declined(tmp_path, "a", reason="unsafe")
    with pytest.raises(er.ExceptionRegistryError, match="reactivation_reason"):
        er.register_exception(
            tmp_path, {"id": "a", "scope": "grant-x", "expires": _FUTURE}, reactivate=True
        )
    # with a reason, reactivation succeeds
    er.register_exception(
        tmp_path,
        {"id": "a", "scope": "grant-x", "expires": _FUTURE, "reactivation_reason": "root cause fixed"},
        reactivate=True,
    )
    assert er.list_exceptions(tmp_path)[0]["status"] == "active"


def test_mark_declined_requires_reason_and_known_id(tmp_path):
    _write(tmp_path, {"cap": {"max_active_relaxing": 5}, "exceptions": [_entry("a")]})
    with pytest.raises(er.ExceptionRegistryError, match="requires a reason"):
        er.mark_declined(tmp_path, "a", reason="")
    with pytest.raises(er.ExceptionRegistryError, match="unknown exception id"):
        er.mark_declined(tmp_path, "ghost", reason="x")


def test_same_chain():
    assert er.same_chain("c1", "c1") is True
    assert er.same_chain("c1", "c2") is False
    assert er.same_chain("", "") is False  # unknown chain never auto-matches


# --- P15: lookup by action, retirement, and the gate's retiring exclusion ---------------------------


def test_active_entry_for_and_entries_for(tmp_path):
    _write(tmp_path, {"version": 1, "cap": {}, "exceptions": [
        _entry("a@1", action="sandbox-os-off:claude", status="sunset"),
        _entry("a@2", action="sandbox-os-off:claude"),
        _entry("b@1", action="sandbox-os-off:goose", expires=_PAST),
    ]})
    assert [e["id"] for e in er.entries_for(tmp_path, "SANDBOX-OS-OFF:claude")] == ["a@1", "a@2"]
    assert er.active_entry_for(tmp_path, "sandbox-os-off:claude")["id"] == "a@2"
    assert er.active_entry_for(tmp_path, "sandbox-os-off:goose") is None  # expired
    assert er.active_entry_for(tmp_path, "sandbox-os-off:codex") is None


def test_retire_exception_is_terminal_and_not_counted(tmp_path):
    _write(tmp_path, {"version": 1, "cap": {}, "exceptions": [_entry("x", action="wasm-grant-widen:claude")]})
    with pytest.raises(er.ExceptionRegistryError):
        er.assert_within_aggregate_cap(tmp_path, adding=1)
    er.retire_exception(tmp_path, "x", reason="grant removed")
    entry = er.list_exceptions(tmp_path)[0]
    assert entry["status"] == "sunset" and entry["retired_reason"] == "grant removed"
    er.assert_within_aggregate_cap(tmp_path, adding=1)  # a terminal id no longer counts
    with pytest.raises(er.ExceptionRegistryError, match="terminal"):
        er.register_exception(tmp_path, {"id": "x"})


def test_retire_exception_never_relabels_a_terminal_entry(tmp_path):
    _write(tmp_path, {"version": 1, "cap": {}, "exceptions": [_entry("d", status="declined")]})
    er.retire_exception(tmp_path, "d", reason="r")
    assert er.list_exceptions(tmp_path)[0]["status"] == "declined"
    with pytest.raises(er.ExceptionRegistryError):
        er.retire_exception(tmp_path, "missing", reason="r")
    with pytest.raises(er.ExceptionRegistryError):
        er.retire_exception(tmp_path, "d", reason=" ")


def test_retiring_excludes_only_the_named_lapsed_entry(tmp_path):
    _write(tmp_path, {"version": 1, "cap": {}, "exceptions": [_entry("stale", expires=_PAST)]})
    with pytest.raises(er.ExceptionRegistryError, match="active-but-expired"):
        er.assert_within_aggregate_cap(tmp_path, adding=1)
    er.assert_within_aggregate_cap(tmp_path, adding=1, retiring=["stale"])
    with pytest.raises(er.ExceptionRegistryError):
        er.assert_within_aggregate_cap(tmp_path, adding=1, retiring=["other"])


# --- signed relaxing clearances whose gate would refuse them at the cap (--audit-exceptions) -----------------

def _signed_rows(root: Path, *rows: dict) -> None:
    import csv

    from agentteams.cli.decision_log import SIGNED_DECISION_COLUMNS

    (root / "references").mkdir(parents=True, exist_ok=True)
    with (root / "references" / "security-decisions.log.csv").open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=["timestamp", "requesting_agent", *SIGNED_DECISION_COLUMNS, "consumed"])
        writer.writeheader()
        for row in rows:
            writer.writerow({"verdict": "PASS", "author": "security", "sig_scheme": "ed25519", "key_id": "op-1",
                             "signature": "ab12", **row})


def _relax(date: str, action: str, **over: str) -> dict:
    return {"date": date, "action_reviewed": action, "scope": action, "effect_relaxes": action, **over}


def _over_cap_team(tmp_path: Path, cap: int) -> Path:
    _write(tmp_path, {"version": 1, "cap": {"max_active_relaxing": cap},
                      "exceptions": [_entry("held@1", action="s10-cooldown-exempt:o/r")]})
    _signed_rows(tmp_path,
                 _relax("2026-11-01", "sandbox-os-off:claude"),
                 _relax("2026-11-02", "sandbox-os-off:goose", consumed="yes"),
                 _relax("2026-11-03", "native-exec-keep:claude", sig_scheme="hmac"),
                 _relax("2026-11-04", "wasm-grant-widen:claude", verdict="HALT"),
                 {"date": "2026-11-05", "action_reviewed": "grant-cross-repo-write", "effect_grants": "write:cross-repo"},
                 _relax("2026-11-06", "sandbox-wasm-off:claude"),   # one-shot: its gate does not check the cap
                 _relax("2026-11-07", "native-exec-keep:goose", expires_at="2026-11-08T00:00:00Z"))   # expired
    return tmp_path


def test_over_cap_signed_rows_reported(tmp_path):
    notes = er.over_cap_signed_rows(_over_cap_team(tmp_path, cap=1))
    assert len(notes) == 1, notes
    assert notes[0].startswith("'sandbox-os-off:claude' (2026-11-01) is signed, but its gate would refuse")
    assert "over the cap of 1" in notes[0]


def test_over_cap_signed_rows_silent_within_cap(tmp_path):
    assert er.over_cap_signed_rows(_over_cap_team(tmp_path, cap=2)) == []   # negative control


def test_audit_exceptions_notes_over_cap_rows_without_failing(tmp_path, capsys):
    import build_team

    assert build_team.main(["--audit-exceptions", "--output", str(_over_cap_team(tmp_path, cap=1))]) == 0
    assert "[NOTE] 'sandbox-os-off:claude' (2026-11-01) is signed" in capsys.readouterr().err


def test_activating_families_follow_the_gates_cap_calls():
    """Every gate that calls assert_within_aggregate_cap contributes its family, and no other family is listed."""
    import re

    from agentteams.cli import (adopt_merge_gate, collab_send_gate, reconcile_apply_gate, s10_deprecation_gate,
                                s10_exempt_gate)
    from agentteams.cli.sandbox_effects import SANDBOX_RELAXATION_KINDS

    cli = Path(er.__file__).parent
    callers = sorted(f.name for f in cli.glob("*.py")
                     if f.name != "exception_registry.py" and "assert_within_aggregate_cap(" in f.read_text("utf-8"))
    sandbox_src = (cli / "sandbox_relaxation_gate.py").read_text("utf-8")
    one_shot = {m.group(1) for m in re.finditer(r"Relaxation\((\w+), [^)]*standing=False\)", sandbox_src)}
    from agentteams.cli import sandbox_effects

    one_shot_kinds = {getattr(sandbox_effects, name) for name in one_shot}
    expected = {
        "adopt_merge_gate.py": {adopt_merge_gate.ACTION},
        "collab_send_gate.py": set(collab_send_gate.GRANT_KINDS),
        "reconcile_apply_gate.py": {reconcile_apply_gate.ACTION},
        "s10_deprecation_gate.py": {s10_deprecation_gate.DEPRECATION_ACTION},
        "s10_exempt_gate.py": {s10_exempt_gate.S10_EXEMPT_KIND},
        "sandbox_relaxation_gate.py": set(SANDBOX_RELAXATION_KINDS) - one_shot_kinds,
    }
    assert callers == sorted(expected), "a gate started or stopped checking the cap: update ACTIVATING_FAMILIES"
    assert one_shot_kinds == {"sandbox-wasm-off", "gate-policy-weaken"}
    assert set(er.ACTIVATING_FAMILIES) == set().union(*expected.values())
    assert {"reconcile-apply-widen", "s10-cooldown-deprecated"} <= set(er.ACTIVATING_FAMILIES)


@pytest.mark.parametrize("exceptions", [["not-an-object"], [{"id": "x", "status": 7}],
                                        [{"id": "x", "status": "active", "expires": 20990101}]])
def test_signing_cap_check_refuses_a_malformed_entry_cleanly(exceptions, tmp_path):
    _write(tmp_path, {"version": 1, "exceptions": exceptions})
    activating, message = er.signing_cap_check(tmp_path, "sandbox-os-off:claude")
    assert activating and "exception registry is malformed" in message and "--audit-exceptions" in message
    assert er.signing_cap_check(tmp_path, "grant-cross-repo-write")[0] is False   # notice family: still reported


def test_a_registry_that_is_not_utf8_refuses_cleanly(tmp_path):
    (tmp_path / "references").mkdir()
    (tmp_path / er.EXCEPTION_REGISTRY_REL).write_bytes(b'{"exceptions": ["\xff\xfe"]}')
    with pytest.raises(er.ExceptionRegistryError, match="exception registry is unreadable"):
        er.load_registry(tmp_path)
    activating, message = er.signing_cap_check(tmp_path, "sandbox-os-off:claude")
    assert activating and "unreadable" in message
