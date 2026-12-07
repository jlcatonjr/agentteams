"""A security decision row's optional, signed ``expires_at`` (``agentteams/cli/decision_expiry.py``).

The gate refuses a PASS / CONDITIONAL PASS whose ``expires_at`` is past or unreadable; the newest matching row
decides, so an older unexpired row never stands in. ``expires_at`` is the last optional signed axis: a row without it
keeps a byte-identical payload, so a signature made before the column existed still verifies.
"""

from __future__ import annotations

import csv
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from agentteams.cli import decision_log as dl
from agentteams.cli import security_gate
from agentteams.cli.decision_expiry import expiry_problem, spec_expiry_refusal

pytest.importorskip("cryptography", reason="the 'signing' extra is not installed")

from cryptography.hazmat.primitives import serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402

from agentteams.cli import signed_ledger as sl  # noqa: E402

_KEY_ID = "op-exp"
_COLUMNS = ["timestamp", "requesting_agent", *dl.SIGNED_DECISION_COLUMNS]
_LOG = "references/security-decisions.log.csv"
_NOW = datetime(2026, 11, 28, tzinfo=UTC)
_FUTURE = "2026-11-28T00:00:01Z"   # one second after the injected clock
_PAST = "2026-11-28T00:00:00Z"     # exactly the injected clock: at the deadline it has expired


@pytest.fixture(autouse=True)
def _no_hmac_key(monkeypatch: pytest.MonkeyPatch) -> None:
    from agentteams.cli import decision_expiry

    monkeypatch.delenv("AGENTTEAMS_DECISION_SIGNING_KEY", raising=False)
    monkeypatch.setattr(decision_expiry, "_now", lambda: _NOW)


def _team(root: Path, private: Ed25519PrivateKey | None = None, key_id: str = _KEY_ID) -> str:
    refs = root / "references"
    (refs / "authorized-verify-keys").mkdir(parents=True, exist_ok=True)
    (refs / "agent-privilege.json").write_text(json.dumps({"enforce_decision_signing": False}), encoding="utf-8")
    priv = private or Ed25519PrivateKey.generate()
    (refs / "authorized-verify-keys" / f"{key_id}.pub.pem").write_bytes(priv.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    return priv.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                              serialization.NoEncryption()).decode("utf-8")


def _row(action: str = "overwrite", verdict: str = "PASS", **over: str) -> dict[str, str]:
    row = {c: "" for c in _COLUMNS}
    row.update({"timestamp": "2026-11-20T00:00:00Z", "date": "2026-11-20", "requesting_agent": "security",
                "action_reviewed": action, "verdict": verdict, "conditions_verified": "verified",
                "author": "security"})
    row.update(over)
    return row


def _signed(row: dict[str, str], private_pem: str) -> dict[str, str]:
    row = {**row, "sig_scheme": "ed25519", "key_id": _KEY_ID}
    row["signature"] = sl.ed25519_sign(private_pem, dl._decision_signature_values(row))
    return row


def _write(root: Path, rows: list[dict[str, str]], columns: list[str] = _COLUMNS) -> None:
    with (root / _LOG).open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _clear(root: Path, action: str = "overwrite") -> tuple[bool, str]:
    return security_gate.check_clearance(root, action=action)


# --- the gate ------------------------------------------------------------------------------------------------------

def test_expired_pass_refuses(tmp_path: Path) -> None:
    """SENSITIVITY: before the column existed this row cleared."""
    pem = _team(tmp_path)
    _write(tmp_path, [_signed(_row(expires_at=_PAST), pem)])
    allowed, reason = _clear(tmp_path)
    assert not allowed and f"expired at {_PAST}" in reason and "record a new one" in reason


def test_unexpired_pass_clears(tmp_path: Path) -> None:
    pem = _team(tmp_path)
    _write(tmp_path, [_signed(_row(expires_at=_FUTURE), pem)])
    assert _clear(tmp_path) == (True, "")


def test_expired_conditional_pass_refuses(tmp_path: Path) -> None:
    pem = _team(tmp_path)
    _write(tmp_path, [_signed(_row(verdict="CONDITIONAL PASS", expires_at=_PAST), pem)])
    assert not _clear(tmp_path)[0]


def test_expired_newest_row_does_not_promote_older_pass(tmp_path: Path) -> None:
    pem = _team(tmp_path)
    _write(tmp_path, [_signed(_row(), pem), _signed(_row(date="2026-11-21", expires_at=_PAST), pem)])
    allowed, reason = _clear(tmp_path)
    assert not allowed and "does not stand in" in reason
    _write(tmp_path, [_signed(_row(), pem)])   # negative control: the older row alone clears
    assert _clear(tmp_path)[0]


@pytest.mark.parametrize("value", ["2000-01-01T00:00:00", "2099-01-01", "tomorrow", "2099-13-01T00:00:00Z"])
def test_unparseable_expires_at_refuses(value: str, tmp_path: Path) -> None:
    """A naive timestamp (no offset) is unreadable too: whose midnight it means is not recorded."""
    pem = _team(tmp_path)
    _write(tmp_path, [_signed(_row(expires_at=value), pem)])
    allowed, reason = _clear(tmp_path)
    assert not allowed and "unreadable expires_at" in reason and "fail-closed" in reason


def test_consuming_an_unexpired_row_spends_it(tmp_path: Path) -> None:
    pem = _team(tmp_path)
    _write(tmp_path, [_signed(_row(expires_at=_FUTURE), pem)])
    security_gate._assert_destructive_action_allowed(tmp_path, action="overwrite", consume=True)
    assert not _clear(tmp_path)[0]


def test_expired_row_is_not_consumed(tmp_path: Path) -> None:
    pem = _team(tmp_path)
    _write(tmp_path, [_signed(_row(expires_at=_PAST), pem)])
    before = (tmp_path / _LOG).read_bytes()
    with pytest.raises(RuntimeError, match="expired"):
        security_gate._assert_destructive_action_allowed(tmp_path, action="overwrite", consume=True)
    assert (tmp_path / _LOG).read_bytes() == before


def test_halt_retraction_does_not_expire(tmp_path: Path) -> None:
    pem = _team(tmp_path)
    _write(tmp_path, [_row(verdict="HALT"),
                      _signed(_row(verdict="HALT-RETRACTED", evidence="settled", expires_at=_PAST), pem)])
    dl._assert_no_unretracted_halt(tmp_path, action="overwrite")


def test_unsigned_log_honours_an_expiry(tmp_path: Path) -> None:
    """An expiry only restricts, so an unsigned log honours it unauthenticated."""
    columns = [c for c in _COLUMNS if c not in {"signature", "prev_digest"}]
    (tmp_path / "references").mkdir()
    _write(tmp_path, [_row(expires_at=_PAST)], columns)
    assert not _clear(tmp_path)[0]
    _write(tmp_path, [_row()], columns)
    assert _clear(tmp_path)[0]


# --- signing ---------------------------------------------------------------------------------------------------------

def test_expires_at_is_signed(tmp_path: Path) -> None:
    """Editing, adding or deleting the cell after signing fails verification."""
    assert dl._OPTIONAL_SIGNED_AXES[-1] == "expires_at"
    pem = _team(tmp_path)
    row = _signed(_row(expires_at="2026-12-01T00:00:00Z"), pem)
    authentic = dict(output_dir=tmp_path, signing_active=True, action="overwrite")
    dl._assert_authorizing_row_is_authentic(row, **authentic)
    for forged in ({**row, "expires_at": _FUTURE}, {**row, "expires_at": ""}):
        with pytest.raises(RuntimeError, match="Ed25519"):
            dl._assert_authorizing_row_is_authentic(forged, **authentic)
    plain = _signed(_row(), pem)
    with pytest.raises(RuntimeError, match="Ed25519"):
        dl._assert_authorizing_row_is_authentic({**plain, "expires_at": _FUTURE}, **authentic)


# Made with the code before the column existed (a fixed test seed; Ed25519 and HMAC are deterministic). A row without
# expires_at must keep this exact payload, so both signatures verify byte-for-byte.
_PRE_SEED = bytes(range(32))
_PRE_ROW = {"date": "2026-11-20", "action_reviewed": "overwrite", "verdict": "PASS", "conditions": "one file",
            "conditions_verified": "verified", "evidence": "reviewed", "author": "security", "sig_scheme": "ed25519",
            "key_id": "op-pre", "prev_digest": "",
            "text_digest": "sha256:65b13095c377f69e5da1ebe70b6a8b52e97efaf8e2d762af21e664ea55b8e3de"}
_PRE_ED25519 = ("67a523050e077b6a708a3313520394957cc38ebea90cdd41e157a4a88ebfc93f1292677957b0423e804986e52b753307"
                "474e61ce8f6f49e841f5191072d0220b")
_PRE_HMAC_KEY = "pre-change-hmac-key-0123456789abcdef"
_PRE_HMAC = "662928f77c0121838d4283a5e0ff10e189a5efe69473ae7a58cef942cdc27f94"


def test_a_signature_made_before_the_column_still_verifies(tmp_path: Path) -> None:
    _team(tmp_path, Ed25519PrivateKey.from_private_bytes(_PRE_SEED), key_id="op-pre")
    for columns in (_COLUMNS, [c for c in _COLUMNS if c != "expires_at"]):   # with and without the column
        row = {**{c: "" for c in columns}, **_PRE_ROW, "signature": _PRE_ED25519}
        assert dl._decision_signature_values(row)[-1].startswith("text_digest=")
        dl._assert_authorizing_row_is_authentic(row, output_dir=tmp_path, signing_active=True, action="overwrite")
        assert dl._hmac_decision_row(row, key=_PRE_HMAC_KEY) == _PRE_HMAC
        _write(tmp_path, [row], columns)
        assert _clear(tmp_path) == (True, "")


def test_a_log_without_the_column_loads(tmp_path: Path) -> None:
    pem = _team(tmp_path)
    columns = [c for c in _COLUMNS if c != "expires_at"]
    _write(tmp_path, [_signed(_row(), pem)], columns)
    rows, fieldnames = dl._read_decision_rows(tmp_path)
    assert "expires_at" not in fieldnames and len(rows) == 1 and _clear(tmp_path)[0]


@pytest.mark.parametrize("value, why", [
    ("2026-11-01T00:00:00Z", "is not in the future"),
    ("2026-12-01T00:00:00", "no UTC offset"),
    ("2026-12-01", "no UTC offset"),
    ("next week", "is not an ISO-8601 timestamp"),
])
def test_sign_decision_rejects_past_or_naive_expiry(value: str, why: str) -> None:
    refusal = spec_expiry_refusal(_row(expires_at=value), now=_NOW)
    assert refusal is not None and why in refusal and "The key was not read." in refusal


@pytest.mark.parametrize("verdict", ["HALT", "HALT-RETRACTED"])
def test_sign_decision_rejects_expiry_on_a_halt(verdict: str) -> None:
    refusal = spec_expiry_refusal(_row(verdict=verdict, expires_at=_FUTURE), now=_NOW)
    assert refusal is not None and "applies only to a PASS or CONDITIONAL PASS" in refusal


@pytest.mark.parametrize("value", ["2026-12-01T00:00:00Z", "2026-12-01T09:00:00+09:00", ""])
def test_sign_decision_accepts_a_future_offset_expiry(value: str) -> None:
    assert spec_expiry_refusal(_row(expires_at=value), now=_NOW) is None


def test_an_offset_is_compared_as_an_instant() -> None:
    """+09:00 at 08:00 is 23:00 UTC the day before: already past at midnight UTC."""
    assert expiry_problem({"expires_at": "2026-11-28T08:00:00+09:00"}, now=_NOW) is not None
    assert expiry_problem({"expires_at": "2026-11-28T10:00:00+09:00"}, now=_NOW) is None
