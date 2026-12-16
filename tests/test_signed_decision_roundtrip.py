"""Mint a signed decision row, read it back, and refuse before the key read what the gate or the log would refuse.

``--sign-decision`` is the last step before a row reaches the gate, so each refusal here pins one way the operator
could otherwise sign a row the gate later refuses, or one the log cannot store as signed:

* a relaxing row with no traceable ``derives_from`` in a governed workspace (the gate's own check, run first);
* a spec that names two different authors (the signature binds one, the log's ``author`` column shows the other);
* a populated key the new log would drop (``owner`` binds the author, so dropping it voids the signature), or a key
  an existing log's header lacks (the append refused it after the key had been read).

Each refusal test asserts the key was never read, and has a negative control that signs.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

pytest.importorskip("cryptography", reason="the 'signing' extra is not installed")

from cryptography.hazmat.primitives import serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402

from agentteams.cli import decision_log as dl  # noqa: E402
from agentteams.cli import operator_signing as op  # noqa: E402
from agentteams.cli import security_gate as sg  # noqa: E402
from agentteams.cli import signed_ledger as sl  # noqa: E402

pytestmark = pytest.mark.usefixtures("signing_preapproved")

_KEY_ID = "op-test"


def _team(root: Path, *, governed: bool = True) -> Path:
    """A team dir with a fresh test key pair; governed turns on enforce_decision_signing."""
    refs = root / "references"
    (refs / "authorized-verify-keys").mkdir(parents=True, exist_ok=True)
    if governed:
        (refs / "agent-privilege.json").write_text('{"enforce_decision_signing": true}\n', encoding="utf-8")
    else:
        (refs / "build-log.json").write_text("{}\n", encoding="utf-8")
    priv = Ed25519PrivateKey.generate()
    keyfile = root / "op.key"
    keyfile.write_bytes(priv.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
    (refs / "authorized-verify-keys" / f"{_KEY_ID}.pub.pem").write_bytes(priv.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    return keyfile


@pytest.fixture
def key_reads(monkeypatch):
    """Record every private-key read, delegating to the real reader."""
    reads: list[str] = []
    real = op._read_operator_private_key

    def _recording(*args, **kwargs):
        reads.append("key")
        return real(*args, **kwargs)

    monkeypatch.setattr(op, "_read_operator_private_key", _recording)
    return reads


def _sign(root: Path, monkeypatch, keyfile: Path, **fields: str) -> int:
    monkeypatch.setenv(op.KEYFILE_ENV, str(keyfile))
    body = {"date": "2026-10-07", "action_reviewed": "approved-cleanup", "verdict": "PASS", "author": "security",
            "key_id": _KEY_ID, **fields}
    spec = root / "spec.json"
    spec.write_text(json.dumps({k: v for k, v in body.items() if v is not None}), encoding="utf-8")
    return op.sign_decision(root, str(spec))


def _log(root: Path) -> Path:
    return root / "references" / "security-decisions.log.csv"


def _relaxing(**over: str) -> dict[str, str]:
    return {"action_reviewed": "grant-cross-repo-write", "effect_grants": "write:cross-repo", **over}


# --- round trip --------------------------------------------------------------------------------------------------


def test_a_minted_log_is_readable_and_its_rows_verify_and_chain(tmp_path, monkeypatch):
    """Three signed rows: the created log reads as the legacy schema, each row verifies as stored, the chain holds."""
    keyfile = _team(tmp_path)
    assert _sign(tmp_path, monkeypatch, keyfile) == 0
    assert _sign(tmp_path, monkeypatch, keyfile, **_relaxing(derives_from="approved-cleanup")) == 0
    assert _sign(tmp_path, monkeypatch, keyfile, action_reviewed="third") == 0

    header = _log(tmp_path).read_text(encoding="utf-8").splitlines()[0].split(",")
    assert dl._security_decision_schema_kind(header) == "legacy"
    rows, fieldnames = dl._read_decision_rows(tmp_path)
    assert [r["action_reviewed"] for r in rows] == ["approved-cleanup", "grant-cross-repo-write", "third"]
    assert rows[0]["prev_digest"] == "" and rows[1]["prev_digest"] and rows[2]["prev_digest"]
    dl._assert_decision_chain_intact(rows, fieldnames)
    public = (tmp_path / "references" / "authorized-verify-keys" / f"{_KEY_ID}.pub.pem").read_text()
    for stored in rows:
        assert sl.ed25519_verify(public, dl._decision_signature_values(stored), stored["signature"])


# --- lineage ------------------------------------------------------------------------------------------------------


def test_an_untraceable_relaxing_row_is_refused_before_the_key_read(tmp_path, monkeypatch, capsys, key_reads):
    keyfile = _team(tmp_path)

    assert _sign(tmp_path, monkeypatch, keyfile, **_relaxing()) == 1
    assert _sign(tmp_path, monkeypatch, keyfile, **_relaxing(derives_from="never-recorded")) == 1

    err = capsys.readouterr().err
    assert "declares no 'derives_from' lineage" in err and "names no recorded decision row" in err
    assert key_reads == [] and not _log(tmp_path).exists()


def test_an_untraceable_relaxing_row_still_signs_in_an_ungoverned_workspace(tmp_path, monkeypatch, key_reads):
    """Negative control: the gate checks lineage only where decision signing is enforced, and so does the signer."""
    keyfile = _team(tmp_path, governed=False)

    assert _sign(tmp_path, monkeypatch, keyfile, **_relaxing()) == 0
    assert key_reads == ["key"]


# --- authors ------------------------------------------------------------------------------------------------------


def test_two_different_authors_in_one_spec_are_refused(tmp_path, monkeypatch, capsys, key_reads):
    keyfile = _team(tmp_path)

    assert _sign(tmp_path, monkeypatch, keyfile, requesting_agent="security", author="someone-else") == 1
    assert "names different authors" in capsys.readouterr().err
    assert key_reads == [] and not _log(tmp_path).exists()


def test_one_author_spelled_two_ways_signs_and_the_display_names_it(tmp_path, monkeypatch, capsys, key_reads):
    """Negative control: ``@security`` and ``security`` are one identity."""
    keyfile = _team(tmp_path)

    assert _sign(tmp_path, monkeypatch, keyfile, requesting_agent="@security", author="security") == 0
    assert "  author (bound)  : security\n" in capsys.readouterr().out
    assert key_reads == ["key"]


# --- what the log can hold -----------------------------------------------------------------------------------------


@pytest.mark.parametrize("field", ["owner", "plan_slug"])
def test_a_populated_key_a_new_log_would_drop_is_refused(tmp_path, monkeypatch, capsys, key_reads, field):
    """``owner`` would be dropped (and it binds the author, so the stored row would not verify); so would any key."""
    keyfile = _team(tmp_path)

    assert _sign(tmp_path, monkeypatch, keyfile, **{field: "security"}) == 1
    assert f"lack ['{field}']" in capsys.readouterr().err
    assert key_reads == [] and not _log(tmp_path).exists()


def test_an_empty_extra_key_on_a_new_log_signs(tmp_path, monkeypatch, key_reads):
    """Negative control: an empty cell is lossless to drop."""
    keyfile = _team(tmp_path)

    assert _sign(tmp_path, monkeypatch, keyfile, plan_slug="") == 0
    assert key_reads == ["key"]


def test_an_owner_column_in_an_existing_log_takes_an_owner_bearing_spec(tmp_path, monkeypatch, key_reads):
    """Negative control: where the header holds ``owner`` the row is stored whole and verifies as stored."""
    keyfile = _team(tmp_path)
    columns = ["timestamp", "requesting_agent", "owner", *dl.SIGNED_DECISION_COLUMNS]
    _log(tmp_path).write_text(",".join(columns) + "\n", encoding="utf-8")

    assert _sign(tmp_path, monkeypatch, keyfile, owner="security", author=None) == 0
    rows, _ = dl._read_decision_rows(tmp_path)
    assert rows[0]["owner"] == "security" and dl._decision_author(rows[0]) == "security"
    public = (tmp_path / "references" / "authorized-verify-keys" / f"{_KEY_ID}.pub.pem").read_text()
    assert sl.ed25519_verify(public, dl._decision_signature_values(rows[0]), rows[0]["signature"])


@pytest.mark.parametrize(("header", "fields"), [
    # no signing columns
    ("timestamp,requesting_agent,action_reviewed,verdict,conditions,conditions_verified,text_digest",
     {"requesting_agent": "security", "author": None}),
    # no column for the evidence the spec carries (unsigned, so nothing else would notice it gone)
    (",".join(["timestamp", "requesting_agent", *[c for c in dl.SIGNED_DECISION_COLUMNS if c != "evidence"]]),
     {"evidence": "reviewed the diff"}),
])
def test_an_existing_log_that_cannot_hold_the_row_is_refused_and_unchanged(tmp_path, monkeypatch, capsys,
                                                                            key_reads, header, fields):
    """The append refused these after the key read; the check before it reads nothing and writes nothing."""
    keyfile = _team(tmp_path)
    _log(tmp_path).write_text(header + "\n", encoding="utf-8")
    before = _log(tmp_path).read_bytes()

    assert _sign(tmp_path, monkeypatch, keyfile, **fields) == 1
    assert "the decisions log's header lack" in capsys.readouterr().err
    assert key_reads == [] and _log(tmp_path).read_bytes() == before


# --- a spent clearance (gate behaviour the signer relies on) ---------------------------------------------------------


def test_a_spent_decision_is_not_replaced_by_an_identical_older_row(tmp_path):
    """Two identical clearances: the newest is selected and spent, and the older one never stands in for it."""
    columns = ["timestamp", "requesting_agent", "action_reviewed", "verdict", "conditions", "conditions_verified"]
    _log(tmp_path).parent.mkdir(parents=True)
    with _log(tmp_path).open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=columns)
        writer.writeheader()
        for _ in range(2):
            writer.writerow({"timestamp": "2026-10-07", "requesting_agent": "security",
                             "action_reviewed": "prune-collectors", "verdict": "PASS", "conditions": "",
                             "conditions_verified": "yes"})

    decision = sg._latest_security_decision(tmp_path, action="prune-collectors")
    assert decision is not None
    sg._consume_security_decision_use(tmp_path, decision, action="prune-collectors")

    assert sg._latest_security_decision(tmp_path, action="prune-collectors") is None
    rows = list(csv.DictReader(_log(tmp_path).open(encoding="utf-8")))
    # the newest row is spent, the older one untouched, and the use is recorded as its own USED row
    assert [r.get("consumed", "") for r in rows[:2]] == ["", "yes"]
    assert len(rows) == 3 and rows[2]["verdict"] == "USED" and rows[2]["action_reviewed"] == "prune-collectors"
