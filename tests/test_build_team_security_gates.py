"""Tests for runtime security gates in build_team.py."""

import hashlib
import hmac
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from build_team import (
    _action_matches,
    _assert_destructive_action_allowed,
    _assert_security_intelligence_fresh,
)
from agentteams.cli.security_gate import verify_waivers


def _write_security_log(output_dir: Path, rows: list[list[str]]) -> None:
    refs = output_dir / "references"
    refs.mkdir(parents=True, exist_ok=True)
    log_path = refs / "security-decisions.log.csv"
    header = (
        "timestamp,requesting_agent,action_reviewed,verdict,"
        "conditions,conditions_verified\n"
    )
    body = "\n".join([",".join(r) for r in rows])
    if body:
        body += "\n"
    log_path.write_text(header + body, encoding="utf-8")


def _waiver_signature(row: dict[str, str], key: str) -> str:
    payload = "|".join(
        [
            row["waiver_id"],
            row["action_reviewed"],
            row["expires_at"],
            row["max_uses"],
            row["uses"],
            row["approver"],
            row["ticket_id"],
            row["reason_code"],
            row["conditions_verified"],
        ]
    )
    return hmac.new(key.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()


def _write_security_waiver_log(output_dir: Path, rows: list[dict[str, str]]) -> None:
    refs = output_dir / "references"
    refs.mkdir(parents=True, exist_ok=True)
    log_path = refs / "security-waivers.log.csv"
    header = (
        "timestamp,waiver_id,action_reviewed,expires_at,max_uses,uses,approver,"
        "ticket_id,reason_code,conditions_verified,signature\n"
    )
    body = "\n".join(
        ",".join(
            [
                row["timestamp"],
                row["waiver_id"],
                row["action_reviewed"],
                row["expires_at"],
                row["max_uses"],
                row["uses"],
                row["approver"],
                row["ticket_id"],
                row["reason_code"],
                row["conditions_verified"],
                row["signature"],
            ]
        )
        for row in rows
    )
    if body:
        body += "\n"
    log_path.write_text(header + body, encoding="utf-8")


def _future_iso(hours: int = 24) -> str:
    return (datetime.now(UTC) + timedelta(hours=hours)).isoformat().replace("+00:00", "Z")


def _past_iso(hours: int = 24) -> str:
    return (datetime.now(UTC) - timedelta(hours=hours)).isoformat().replace("+00:00", "Z")


def test_gate_blocks_when_log_missing(tmp_path):
    with pytest.raises(RuntimeError, match="no matching PASS"):
        _assert_destructive_action_allowed(tmp_path, action="prune")


def test_gate_blocks_halt_verdict(tmp_path):
    _write_security_log(
        tmp_path,
        [["2026-04-22T10:00:00Z", "security", "prune-001", "HALT", "", "pending"]],
    )
    with pytest.raises(RuntimeError, match="HALT"):
        _assert_destructive_action_allowed(tmp_path, action="prune")


def test_gate_prefers_halt_over_waiver(tmp_path, monkeypatch):
    waiver_key = "test-waiver-key-0123456789abcdef"
    monkeypatch.setenv("AGENTTEAMS_WAIVER_SIGNING_KEY", waiver_key)
    _write_security_log(
        tmp_path,
        [["2026-04-22T10:00:00Z", "security", "prune-001", "HALT", "", "pending"]],
    )

    waiver = {
        "timestamp": _past_iso(2),
        "waiver_id": "waiver-prune-004",
        "action_reviewed": "prune",
        "expires_at": _future_iso(2),
        "max_uses": "1",
        "uses": "0",
        "approver": "security",
        "ticket_id": "SEC-1239",
        "reason_code": "maintenance",
        "conditions_verified": "verified",
        "signature": "",
    }
    waiver["signature"] = _waiver_signature(waiver, waiver_key)
    _write_security_waiver_log(tmp_path, [waiver])

    with pytest.raises(RuntimeError, match="HALT"):
        _assert_destructive_action_allowed(tmp_path, action="prune")


def test_gate_blocks_unverified_conditional_pass(tmp_path):
    _write_security_log(
        tmp_path,
        [["2026-04-22T10:00:00Z", "security", "prune-001", "CONDITIONAL PASS", "backup", "pending"]],
    )
    with pytest.raises(RuntimeError, match="unverified conditions"):
        _assert_destructive_action_allowed(tmp_path, action="prune")


def test_gate_allows_verified_conditional_pass(tmp_path):
    _write_security_log(
        tmp_path,
        [["2026-04-22T10:00:00Z", "security", "prune-001", "CONDITIONAL PASS", "backup", "verified"]],
    )
    _assert_destructive_action_allowed(tmp_path, action="prune")


def _write_privilege_switch(output_dir: Path, *, on: bool) -> None:
    import json

    refs = output_dir / "references"
    refs.mkdir(parents=True, exist_ok=True)
    (refs / "agent-privilege.json").write_text(
        json.dumps({"enforce_decision_signing": on}) + "\n", encoding="utf-8"
    )


def test_gate_enforce_signing_blocks_unsigned_pass(tmp_path):
    # Same unsigned CONDITIONAL PASS the gate allows by default (author on the roster,
    # signing inactive) — but with the strict switch ON it is refused fail-closed, because
    # an unsigned authorization can be author-spoofed via a writable roster.
    _write_security_log(
        tmp_path,
        [["2026-04-22T10:00:00Z", "security", "prune-001", "CONDITIONAL PASS", "backup", "verified"]],
    )
    _write_privilege_switch(tmp_path, on=True)
    with pytest.raises(RuntimeError, match="enforce_decision_signing"):
        _assert_destructive_action_allowed(tmp_path, action="prune")


def test_gate_enforce_signing_off_allows_unsigned_pass(tmp_path):
    # Switch explicitly OFF → legacy behavior: the unsigned PASS is honoured.
    _write_security_log(
        tmp_path,
        [["2026-04-22T10:00:00Z", "security", "prune-001", "CONDITIONAL PASS", "backup", "verified"]],
    )
    _write_privilege_switch(tmp_path, on=False)
    _assert_destructive_action_allowed(tmp_path, action="prune")  # must not raise


def test_gate_enforce_signing_absent_allows_unsigned_pass(tmp_path):
    # No switch file (a workspace that predates the feature) → OFF, legacy behavior, no
    # surprise fail-closed until the team is updated.
    _write_security_log(
        tmp_path,
        [["2026-04-22T10:00:00Z", "security", "prune-001", "CONDITIONAL PASS", "backup", "verified"]],
    )
    _assert_destructive_action_allowed(tmp_path, action="prune")  # must not raise


def test_gate_enforce_signing_malformed_switch_fails_closed(tmp_path):
    # A present-but-corrupt switch must not silently disable enforcement.
    _write_security_log(
        tmp_path,
        [["2026-04-22T10:00:00Z", "security", "prune-001", "CONDITIONAL PASS", "backup", "verified"]],
    )
    refs = tmp_path / "references"
    refs.mkdir(parents=True, exist_ok=True)
    (refs / "agent-privilege.json").write_text("{not valid json", encoding="utf-8")
    with pytest.raises(RuntimeError, match="unreadable"):
        _assert_destructive_action_allowed(tmp_path, action="prune")


def test_gate_uses_latest_matching_decision(tmp_path):
    _write_security_log(
        tmp_path,
        [
            ["2026-04-22T09:00:00Z", "security", "prune-001", "PASS", "", "verified"],
            ["2026-04-22T11:00:00Z", "security", "prune-002", "HALT", "", "pending"],
        ],
    )
    with pytest.raises(RuntimeError, match="HALT"):
        _assert_destructive_action_allowed(tmp_path, action="prune")


def test_gate_rejects_substring_confusion(tmp_path):
    _write_security_log(
        tmp_path,
        [["2026-04-22T09:00:00Z", "security", "unprune-001", "PASS", "", "verified"]],
    )
    with pytest.raises(RuntimeError, match="no matching PASS"):
        _assert_destructive_action_allowed(tmp_path, action="prune")


def test_gate_blocks_malformed_log_header(tmp_path):
    refs = tmp_path / "references"
    refs.mkdir(parents=True, exist_ok=True)
    (refs / "security-decisions.log.csv").write_text(
        "timestamp,requesting_agent,action_reviewed\n"
        "2026-04-22T10:00:00Z,security,prune-001\n",
        encoding="utf-8",
    )

    with pytest.raises(RuntimeError, match="malformed"):
        _assert_destructive_action_allowed(tmp_path, action="prune")


def test_gate_allows_valid_signed_waiver(tmp_path, monkeypatch):
    waiver_key = "test-waiver-key-0123456789abcdef"
    monkeypatch.setenv("AGENTTEAMS_WAIVER_SIGNING_KEY", waiver_key)
    waiver = {
        "timestamp": _past_iso(2),
        "waiver_id": "waiver-prune-001",
        "action_reviewed": "prune",
        "expires_at": _future_iso(2),
        "max_uses": "1",
        "uses": "0",
        "approver": "security",
        "ticket_id": "SEC-1234",
        "reason_code": "maintenance",
        "conditions_verified": "verified",
        "signature": "",
    }
    waiver["signature"] = _waiver_signature(waiver, waiver_key)
    _write_security_waiver_log(tmp_path, [waiver])

    _assert_destructive_action_allowed(tmp_path, action="prune")

    updated = (tmp_path / "references" / "security-waivers.log.csv").read_text(encoding="utf-8")
    assert ",1," in updated
    assert ",0," not in updated


def test_gate_rejects_replayed_signed_waiver(tmp_path, monkeypatch):
    waiver_key = "test-waiver-key-0123456789abcdef"
    monkeypatch.setenv("AGENTTEAMS_WAIVER_SIGNING_KEY", waiver_key)
    waiver = {
        "timestamp": _past_iso(2),
        "waiver_id": "waiver-prune-001",
        "action_reviewed": "prune",
        "expires_at": _future_iso(2),
        "max_uses": "1",
        "uses": "0",
        "approver": "security",
        "ticket_id": "SEC-1234",
        "reason_code": "maintenance",
        "conditions_verified": "verified",
        "signature": "",
    }
    waiver["signature"] = _waiver_signature(waiver, waiver_key)
    _write_security_waiver_log(tmp_path, [waiver])

    _assert_destructive_action_allowed(tmp_path, action="prune")

    with pytest.raises(RuntimeError, match="use limit"):
        _assert_destructive_action_allowed(tmp_path, action="prune")


def test_gate_blocks_expired_signed_waiver(tmp_path, monkeypatch):
    waiver_key = "test-waiver-key-0123456789abcdef"
    monkeypatch.setenv("AGENTTEAMS_WAIVER_SIGNING_KEY", waiver_key)
    waiver = {
        "timestamp": _past_iso(2),
        "waiver_id": "waiver-prune-002",
        "action_reviewed": "prune",
        "expires_at": _past_iso(2),
        "max_uses": "1",
        "uses": "0",
        "approver": "security",
        "ticket_id": "SEC-1235",
        "reason_code": "maintenance",
        "conditions_verified": "verified",
        "signature": "",
    }
    waiver["signature"] = _waiver_signature(waiver, waiver_key)
    _write_security_waiver_log(tmp_path, [waiver])

    with pytest.raises(RuntimeError, match="expired"):
        _assert_destructive_action_allowed(tmp_path, action="prune")


def test_gate_blocks_unsigned_waiver(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTTEAMS_WAIVER_SIGNING_KEY", "test-waiver-key-0123456789abcdef")
    waiver = {
        "timestamp": _past_iso(2),
        "waiver_id": "waiver-prune-003",
        "action_reviewed": "prune",
        "expires_at": _future_iso(2),
        "max_uses": "1",
        "uses": "0",
        "approver": "security",
        "ticket_id": "SEC-1236",
        "reason_code": "maintenance",
        "conditions_verified": "verified",
        "signature": "deadbeef",
    }
    _write_security_waiver_log(tmp_path, [waiver])

    with pytest.raises(RuntimeError, match="signature"):
        _assert_destructive_action_allowed(tmp_path, action="prune")


def test_gate_rejects_waiver_scope_mismatch(tmp_path, monkeypatch):
    waiver_key = "test-waiver-key-0123456789abcdef"
    monkeypatch.setenv("AGENTTEAMS_WAIVER_SIGNING_KEY", waiver_key)
    waiver = {
        "timestamp": _past_iso(2),
        "waiver_id": "waiver-overwrite-001",
        "action_reviewed": "overwrite",
        "expires_at": _future_iso(2),
        "max_uses": "1",
        "uses": "0",
        "approver": "security",
        "ticket_id": "SEC-prune-1237",
        "reason_code": "maintenance",
        "conditions_verified": "verified",
        "signature": "",
    }
    waiver["signature"] = _waiver_signature(waiver, waiver_key)
    _write_security_waiver_log(tmp_path, [waiver])

    with pytest.raises(RuntimeError, match="no matching PASS"):
        _assert_destructive_action_allowed(tmp_path, action="prune")


def test_security_intelligence_freshness_blocks_stale_payload(tmp_path):
    placeholders = {
        "SECURITY_DATA_GENERATED_AT": "2026-05-08T10:00:00Z",
        "SECURITY_CURRENT_THREATS_SUMMARY": "summary",
        "SECURITY_PREVENTION_PLAYBOOK": "playbook",
    }

    with pytest.raises(RuntimeError, match="stale"):
        _assert_security_intelligence_fresh(placeholders, output_dir=tmp_path)


def test_stale_security_error_guides_to_waiver_and_offline_caveat(tmp_path):
    """W1: the stale gate still fires (positive deny) AND the error guides the user to
    the security-intel-freshness waiver / --verify-waivers, and notes --security-offline
    does not apply to cross-framework operations."""
    placeholders = {
        "SECURITY_DATA_GENERATED_AT": "2026-05-08T10:00:00Z",
        "SECURITY_CURRENT_THREATS_SUMMARY": "summary",
        "SECURITY_PREVENTION_PLAYBOOK": "playbook",
    }
    with pytest.raises(RuntimeError) as exc_info:
        _assert_security_intelligence_fresh(placeholders, output_dir=tmp_path)
    msg = str(exc_info.value)
    assert "stale" in msg  # positive deny: gate still fires on stale-with-no-waiver
    assert "security-intel-freshness" in msg
    assert "--verify-waivers" in msg
    assert "--security-offline" in msg


def test_security_intelligence_freshness_consumes_signed_waiver(tmp_path, monkeypatch):
    waiver_key = "test-waiver-key-0123456789abcdef"
    monkeypatch.setenv("AGENTTEAMS_WAIVER_SIGNING_KEY", waiver_key)
    waiver = {
        "timestamp": _past_iso(2),
        "waiver_id": "waiver-freshness-001",
        "action_reviewed": "security-intel-freshness",
        "expires_at": _future_iso(2),
        "max_uses": "1",
        "uses": "0",
        "approver": "security",
        "ticket_id": "SEC-1238",
        "reason_code": "maintenance",
        "conditions_verified": "verified",
        "signature": "",
    }
    waiver["signature"] = _waiver_signature(waiver, waiver_key)
    _write_security_waiver_log(tmp_path, [waiver])

    placeholders = {
        "SECURITY_DATA_GENERATED_AT": "2026-05-08T10:00:00Z",
        "SECURITY_CURRENT_THREATS_SUMMARY": "summary",
        "SECURITY_PREVENTION_PLAYBOOK": "playbook",
    }

    _assert_security_intelligence_fresh(placeholders, output_dir=tmp_path)

    with pytest.raises(RuntimeError, match="use limit"):
        _assert_security_intelligence_fresh(placeholders, output_dir=tmp_path)


def _valid_freshness_waiver(key: str) -> dict[str, str]:
    waiver = {
        "timestamp": _past_iso(2),
        "waiver_id": "waiver-freshness-001",
        "action_reviewed": "security-intel-freshness",
        "expires_at": _future_iso(2),
        "max_uses": "1",
        "uses": "0",
        "approver": "security",
        "ticket_id": "SEC-1238",
        "reason_code": "maintenance",
        "conditions_verified": "verified",
        "signature": "",
    }
    waiver["signature"] = _waiver_signature(waiver, key)
    return waiver


def test_verify_waivers_missing_log_is_empty(tmp_path):
    """P3: no waiver log -> empty report (not an error)."""
    assert verify_waivers(tmp_path) == []


def test_verify_waivers_reports_valid_and_never_consumes(tmp_path, monkeypatch):
    """P3: a valid signed waiver reports status=valid AND verify_waivers does not
    consume it — the on-disk `uses` stays 0 and the gate can still spend it."""
    waiver_key = "test-waiver-key-0123456789abcdef"
    monkeypatch.setenv("AGENTTEAMS_WAIVER_SIGNING_KEY", waiver_key)
    _write_security_waiver_log(tmp_path, [_valid_freshness_waiver(waiver_key)])
    log_path = tmp_path / "references" / "security-waivers.log.csv"
    before = log_path.read_text(encoding="utf-8")

    # Run the read-only audit twice — neither call may mutate the log.
    results = verify_waivers(tmp_path)
    verify_waivers(tmp_path)

    assert len(results) == 1
    assert results[0]["status"] == "valid"
    assert results[0]["waiver_id"] == "waiver-freshness-001"
    assert results[0]["detail"] == ""
    assert log_path.read_text(encoding="utf-8") == before  # never consumed/rewritten

    # The (still-unspent) waiver is genuinely usable by the real gate afterwards.
    placeholders = {
        "SECURITY_DATA_GENERATED_AT": "2026-05-08T10:00:00Z",
        "SECURITY_CURRENT_THREATS_SUMMARY": "summary",
        "SECURITY_PREVENTION_PLAYBOOK": "playbook",
    }
    _assert_security_intelligence_fresh(placeholders, output_dir=tmp_path)


def test_verify_waivers_flags_bad_signature(tmp_path, monkeypatch):
    """P3: a tampered signature is reported invalid with a reason (never raised)."""
    waiver_key = "test-waiver-key-0123456789abcdef"
    monkeypatch.setenv("AGENTTEAMS_WAIVER_SIGNING_KEY", waiver_key)
    waiver = _valid_freshness_waiver(waiver_key)
    waiver["signature"] = "deadbeef"  # tamper
    _write_security_waiver_log(tmp_path, [waiver])

    results = verify_waivers(tmp_path)

    assert len(results) == 1
    assert results[0]["status"] == "invalid"
    assert "signature" in results[0]["detail"]


def test_verify_waivers_without_signing_key_is_graceful(tmp_path, monkeypatch):
    """P3: an unset signing key downgrades each row to invalid (no crash)."""
    monkeypatch.delenv("AGENTTEAMS_WAIVER_SIGNING_KEY", raising=False)
    # Sign with a key, then audit with no key configured.
    _write_security_waiver_log(tmp_path, [_valid_freshness_waiver("some-key")])

    results = verify_waivers(tmp_path)  # must not raise

    assert len(results) == 1
    assert results[0]["status"] == "invalid"
    assert results[0]["detail"]  # carries the unset-key reason


def test_action_matches_tokenized_action_names():
    assert _action_matches("prune-001", "prune")
    assert _action_matches("restore-backup-001", "restore-backup")
    assert _action_matches("revert-migration-001", "revert-migration")
    assert not _action_matches("unprune-001", "prune")
    assert not _action_matches("do-not-prune", "prune")


def test_gate_blocks_missing_required_header_columns(tmp_path):
    refs = tmp_path / "references"
    refs.mkdir(parents=True, exist_ok=True)
    (refs / "security-decisions.log.csv").write_text(
        "action_reviewed,verdict,conditions_verified\n"
        "prune-001,PASS,verified\n",
        encoding="utf-8",
    )

    with pytest.raises(RuntimeError, match="must contain at least the legacy columns"):
        _assert_destructive_action_allowed(tmp_path, action="prune")


def test_gate_accepts_current_repository_schema(tmp_path):
    refs = tmp_path / "references"
    refs.mkdir(parents=True, exist_ok=True)
    (refs / "security-decisions.log.csv").write_text(
        "date,plan_slug,step,decision,status,conditions,conditions_verified,evidence,owner\n"
        "2026-05-04,groupa-formal-exclusion-2026-05-04,2a,documentation-only-exclusion-path,PASS,No writes,verified,plan.md,security\n",
        encoding="utf-8",
    )

    _assert_destructive_action_allowed(tmp_path, action="documentation-only-exclusion-path")


def test_gate_rejects_replayed_pass_decision(tmp_path):
    _write_security_log(
        tmp_path,
        [["2026-04-22T10:00:00Z", "security", "prune-001", "PASS", "", "verified"]],
    )

    _assert_destructive_action_allowed(tmp_path, action="prune")

    with pytest.raises(RuntimeError, match="no matching PASS"):
        _assert_destructive_action_allowed(tmp_path, action="prune")


def test_security_intelligence_freshness_honors_explicit_stale_status(tmp_path):
    placeholders = {
        "SECURITY_DATA_GENERATED_AT": "2026-05-10T10:00:00Z",
        "SECURITY_DATA_FRESHNESS_STATUS": "stale",
        "SECURITY_CURRENT_THREATS_SUMMARY": "summary",
        "SECURITY_PREVENTION_PLAYBOOK": "playbook",
    }

    with pytest.raises(RuntimeError, match="stale"):
        _assert_security_intelligence_fresh(placeholders, output_dir=tmp_path)


def test_security_intelligence_freshness_rejects_malformed_timestamp(tmp_path):
    placeholders = {
        "SECURITY_DATA_GENERATED_AT": "not-a-timestamp",
        "SECURITY_DATA_FRESHNESS_STATUS": "fresh",
        "SECURITY_CURRENT_THREATS_SUMMARY": "summary",
        "SECURITY_PREVENTION_PLAYBOOK": "playbook",
    }

    freshness = _assert_security_intelligence_fresh
    with pytest.raises(RuntimeError, match="stale"):
        freshness(placeholders, output_dir=tmp_path)


def test_security_intelligence_freshness_rejects_future_timestamp(tmp_path):
    placeholders = {
        "SECURITY_DATA_GENERATED_AT": "2099-01-01T00:00:00Z",
        "SECURITY_DATA_FRESHNESS_STATUS": "fresh",
        "SECURITY_CURRENT_THREATS_SUMMARY": "summary",
        "SECURITY_PREVENTION_PLAYBOOK": "playbook",
    }

    with pytest.raises(RuntimeError, match="stale"):
        _assert_security_intelligence_fresh(placeholders, output_dir=tmp_path)


def test_a_waiver_behind_a_symlinked_references_dir_does_not_clear(tmp_path, monkeypatch):
    # A references/ linked to a dir with no decisions log must not let the gate read the waivers log through the link.
    waiver_key = "test-waiver-key-0123456789abcdef"
    monkeypatch.setenv("AGENTTEAMS_WAIVER_SIGNING_KEY", waiver_key)
    waiver = {
        "timestamp": _past_iso(2), "waiver_id": "waiver-prune-link", "action_reviewed": "prune",
        "expires_at": _future_iso(2), "max_uses": "1", "uses": "0", "approver": "security",
        "ticket_id": "SEC-1", "reason_code": "maintenance", "conditions_verified": "verified", "signature": "",
    }
    waiver["signature"] = _waiver_signature(waiver, waiver_key)
    real = tmp_path / "real"
    _write_security_waiver_log(real, [waiver])
    _assert_destructive_action_allowed(real, action="prune", consume=False)   # negative control: it clears here
    team = tmp_path / "team"
    team.mkdir()
    (team / "references").symlink_to(real / "references", target_is_directory=True)
    with pytest.raises(RuntimeError, match="symlink"):
        _assert_destructive_action_allowed(team, action="prune", consume=False)
