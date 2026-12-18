"""Tests for optional RFC 9180 PQ-HPKE + FIPS 204 ML-DSA-87 encryption in agentteams.coord."""

from __future__ import annotations

import json
import stat
from pathlib import Path
from unittest import mock

import jsonschema
import pytest

from agentteams import _coord_bus, _coord_crypto, _coord_dispatch, coord

_SCHEMA_PATH = Path(__file__).resolve().parents[1] / "agentteams" / "schemas" / "project-description.schema.json"
_PQ_OK, _PQ_REASON = _coord_crypto.pq_crypto_available()
_REQUIRE_PQ = pytest.mark.skipif(not _PQ_OK, reason=f"cryptography PQ-HPKE extra not installed: {_PQ_REASON}")


def _make_keys(tmp_path: Path, *, kem: str = "x25519-mlkem768") -> Path:
    keyring = tmp_path / "keys"
    _coord_crypto.generate_team_keys(keyring, "sender-team", kem=kem)
    _coord_crypto.generate_team_keys(keyring, "recv-team", kem=kem)
    return keyring


def test_schema_accepts_valid_encryption_block_and_rejects_unknown_keys() -> None:
    schema = json.loads(_SCHEMA_PATH.read_text(encoding="utf-8"))
    base_brief = {
        "project_name": "Demo",
        "project_goal": "Demo project goal for PQ encryption test.",
        "coordination_protocol": {
            "encryption": {
                "mode": "required",
                "encrypt_bus": True,
                "encrypt_events": True,
                "encrypt_handoff_body": False,
                "kem": "ml-kem-1024",
                "aead": "chacha20-poly1305",
                "keyring_dir": "~/.config/agentteams/keys",
            }
        },
    }
    jsonschema.validate(base_brief, schema)

    bad_extra = {
        **base_brief,
        "coordination_protocol": {
            "encryption": {"mode": "off", "unknown_flag": True},
        },
    }
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(bad_extra, schema)

    bad_kem = {
        **base_brief,
        "coordination_protocol": {
            "encryption": {"mode": "optional", "kem": "rsa-2048"},
        },
    }
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(bad_kem, schema)


@_REQUIRE_PQ
def test_keyring_permissions_and_git_repo_refusal(tmp_path: Path) -> None:
    keyring = _make_keys(tmp_path)
    team_dir = keyring / "recv-team"
    assert stat.S_IMODE(team_dir.stat().st_mode) == 0o700
    for priv in ("kem-mlkem768.priv.key", "kem-x25519.priv.key", "sig-mldsa87.priv.key"):
        assert stat.S_IMODE((team_dir / priv).stat().st_mode) == 0o600

    git_repo = tmp_path / "repo"
    (git_repo / ".git").mkdir(parents=True)
    with pytest.raises(ValueError, match="must not live inside a git repository"):
        _coord_crypto.generate_team_keys(git_repo / "keys", "recv-team")


def test_mode_off_preserves_plaintext_backwards_compatibility(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    msg_path = coord.enqueue_message(
        bus_dir,
        recipient="recv-team",
        sender="sender-team",
        subject="Plain subject",
        body="Plain body",
        encryption={"mode": "off", "encrypt_bus": True},
    )
    raw = json.loads(msg_path.read_text(encoding="utf-8"))
    assert "encryption" not in raw
    assert raw["subject"] == "Plain subject"
    assert raw["body"] == "Plain body"


@_REQUIRE_PQ
@pytest.mark.parametrize(
    ("kem", "aead"),
    [
        ("x25519-mlkem768", "aes-256-gcm"),
        ("ml-kem-1024", "chacha20-poly1305"),
    ],
)
def test_bus_pq_hpke_roundtrip_aad_tamper_and_redacted_receipt(
    tmp_path: Path, kem: str, aead: str
) -> None:
    keyring = _make_keys(tmp_path, kem=kem)
    bus_dir = tmp_path / "bus"
    receipt_dir = tmp_path / "coord"

    enc_cfg = {
        "mode": "required",
        "encrypt_bus": True,
        "kem": kem,
        "aead": aead,
        "keyring_dir": str(keyring),
    }
    msg_path = coord.enqueue_message(
        bus_dir,
        recipient="recv-team",
        sender="sender-team",
        subject="TOP-SECRET-SUBJECT",
        body="CONFIDENTIAL-BODY-TEXT",
        handoff_id="2026-W50-secret",
        directive_id="DIR-2026-W50-01",
        encryption=enc_cfg,
    )

    on_disk = json.loads(msg_path.read_text(encoding="utf-8"))
    assert on_disk["enc_version"] == 1
    assert on_disk["subject"] == "[encrypted]"
    assert "body" not in on_disk
    assert "TOP-SECRET-SUBJECT" not in msg_path.read_text(encoding="utf-8")
    assert "CONFIDENTIAL-BODY-TEXT" not in msg_path.read_text(encoding="utf-8")
    assert on_disk["encryption"]["sig_alg"] == "ml-dsa-87"

    # list_inbox & claim_message still read plaintext routing metadata
    inbox = coord.list_inbox(None, team="recv-team", bus_dir=bus_dir)
    assert len(inbox) == 1
    assert inbox[0]["subject"] == "[encrypted]"

    claimed = _coord_bus.claim_message(bus_dir, team="recv-team")
    assert claimed is not None
    decrypted = coord.decrypt_envelope(claimed, keyring_dir=keyring, team="recv-team", mode="required")
    assert decrypted["subject"] == "TOP-SECRET-SUBJECT"
    assert decrypted["body"] == "CONFIDENTIAL-BODY-TEXT"
    assert decrypted["signature_verified"] is True
    assert decrypted["authority_tier"] == "tier-6-inert"
    assert decrypted["c4_notice"] == coord.C4_DECRYPTED_NOTICE

    # Header tampering (RFC 9180 §8.1 info + ML-DSA-87 binding) must fail closed
    tampered = dict(claimed)
    tampered["directive_id"] = "DIR-FORGED-99"
    with pytest.raises(ValueError):
        coord.decrypt_envelope(tampered, keyring_dir=keyring, team="recv-team", mode="required")

    # Even in optional mode (without signature requirement), HPKE info binding rejects header tamper
    tampered_no_sig = dict(claimed)
    tampered_no_sig["encryption"] = {k: v for k, v in claimed["encryption"].items() if not k.startswith("sig_")}
    tampered_no_sig["status"] = "closed"
    with pytest.raises(ValueError, match="tampered"):
        coord.decrypt_envelope(tampered_no_sig, keyring_dir=keyring, team="recv-team", mode="optional")

    # ack_message writes redacted receipt with zero confidential plaintext leakage
    ack = _coord_bus.ack_message(bus_dir, team="recv-team", msg_id=claimed["id"], receipt_dir=receipt_dir)
    receipt_text = Path(ack["receipt_path"]).read_text(encoding="utf-8")
    assert "[encrypted]" in receipt_text
    assert claimed["encryption"]["ciphertext_sha256"] in receipt_text
    assert "TOP-SECRET-SUBJECT" not in receipt_text
    assert "CONFIDENTIAL-BODY-TEXT" not in receipt_text


@_REQUIRE_PQ
def test_directive_id_replay_across_encrypted_envelopes_fails_closed(tmp_path: Path) -> None:
    keyring = _make_keys(tmp_path)
    bus_dir = tmp_path / "bus"
    enc_cfg = {"mode": "required", "encrypt_bus": True, "keyring_dir": str(keyring)}

    p1 = coord.enqueue_message(
        bus_dir,
        recipient="recv-team",
        sender="sender-team",
        subject="First",
        body="Payload one",
        directive_id="DIR-REAL-01",
        encryption=enc_cfg,
    )
    p2 = coord.enqueue_message(
        bus_dir,
        recipient="recv-team",
        sender="sender-team",
        subject="Second",
        body="Payload two",
        encryption=enc_cfg,
    )
    env1 = json.loads(p1.read_text(encoding="utf-8"))
    env2 = json.loads(p2.read_text(encoding="utf-8"))

    # Transplant directive_id from env1 onto env2 (different id & ciphertext_sha256)
    replayed = dict(env2)
    replayed["directive_id"] = env1["directive_id"]
    auth = _coord_dispatch.verify_handoff_authority(
        replayed,
        tmp_path,
        keyring_dir=keyring,
        encryption_mode="required",
    )
    assert auth["authorized"] is False
    assert auth["authority_tier"] == "tier-6-inert"
    assert "binding failed" in auth["reason"]


def test_fail_closed_missing_keys_or_library_under_required_mode(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    empty_keyring = tmp_path / "empty-keys"
    empty_keyring.mkdir()

    # Missing keys under required -> FileNotFoundError (when crypto installed) or RuntimeError (when absent)
    with pytest.raises((FileNotFoundError, RuntimeError)):
        coord.enqueue_message(
            bus_dir,
            recipient="recv-team",
            sender="sender-team",
            subject="Subj",
            body="Body",
            encryption={"mode": "required", "encrypt_bus": True, "keyring_dir": str(empty_keyring)},
        )

    # Missing keys under optional -> graceful plaintext fallback
    fallback_path = coord.enqueue_message(
        bus_dir,
        recipient="recv-team",
        sender="sender-team",
        subject="Subj",
        body="Body",
        encryption={"mode": "optional", "encrypt_bus": True, "keyring_dir": str(empty_keyring)},
    )
    fallback_env = json.loads(fallback_path.read_text(encoding="utf-8"))
    assert "encryption" not in fallback_env

    # Plaintext envelope rejected under mode="required"
    with pytest.raises(ValueError, match="required"):
        coord.decrypt_envelope(fallback_env, keyring_dir=empty_keyring, team="recv-team", mode="required")

    # Missing crypto library under required -> RuntimeError
    with mock.patch.object(_coord_crypto, "pq_crypto_available", return_value=(False, "missing")):
        with pytest.raises(RuntimeError, match="unavailable"):
            coord.enqueue_message(
                bus_dir,
                recipient="recv-team",
                sender="sender-team",
                subject="Subj",
                body="Body",
                encryption={"mode": "required", "encrypt_bus": True, "keyring_dir": str(empty_keyring)},
            )


@_REQUIRE_PQ
def test_per_channel_events_and_handoff_body_encryption_with_c4_notices(tmp_path: Path) -> None:
    keyring = _make_keys(tmp_path)
    coord_dir = tmp_path / "coord"
    enc_cfg = {
        "mode": "required",
        "encrypt_bus": False,
        "encrypt_events": True,
        "encrypt_handoff_body": True,
        "keyring_dir": str(keyring),
    }

    opened = coord.open_handoff(
        coord_dir,
        slug="secret-handoff",
        sender="sender-team",
        recipient="recv-team",
        title="Confidential Title",
        context="SECRET-CONTEXT-LINE",
        plan="SECRET-PLAN-LINE",
        encryption=enc_cfg,
    )
    md_path = Path(opened["path"])
    ev_path = Path(opened["events_path"])

    # On-disk .md and .events.jsonl must not contain plaintext confidential content
    md_text = md_path.read_text(encoding="utf-8")
    assert "SECRET-CONTEXT-LINE" not in md_text
    assert "enc_version: 1" in md_text or 'enc_version: "1"' in md_text
    assert "Confidential Title" not in ev_path.read_text(encoding="utf-8")

    # Reply encrypts the appended event for the counterparty (sender-team)
    coord.reply_handoff(
        md_path,
        sender="recv-team",
        summary="SECRET-REPLY-SUMMARY",
        status="in-progress",
        encryption=enc_cfg,
    )
    assert "SECRET-REPLY-SUMMARY" not in ev_path.read_text(encoding="utf-8")

    # Decrypting handoff body returns plaintext + C-4 notice
    dec_body = coord.decrypt_handoff_body(md_path, keyring_dir=keyring, team="recv-team", mode="required")
    assert "SECRET-CONTEXT-LINE" in dec_body["body"]
    assert "SECRET-PLAN-LINE" in dec_body["body"]
    assert dec_body["signature_verified"] is True
    assert dec_body["c4_notice"] == coord.C4_DECRYPTED_NOTICE
    assert dec_body["authority_tier"] == "tier-6-inert"

    # Decrypting events for recv-team (event 1) returns decrypted summary + C-4 notice
    raw_events = coord.read_events(md_path)
    assert raw_events[0]["summary"] == "[encrypted]"
    dec_ev1 = _coord_crypto.decrypt_event_record(
        raw_events[0],
        handoff_id=opened["id"],
        keyring_dir=keyring,
        team="recv-team",
        mode="required",
    )
    assert "Confidential Title" in dec_ev1["summary"]
    assert dec_ev1["c4_notice"] == coord.C4_DECRYPTED_NOTICE
    assert dec_ev1["signature_verified"] is True

    dec_ev2 = _coord_crypto.decrypt_event_record(
        raw_events[1],
        handoff_id=opened["id"],
        keyring_dir=keyring,
        team="sender-team",
        mode="required",
    )
    assert dec_ev2["summary"] == "SECRET-REPLY-SUMMARY"
    assert dec_ev2["c4_notice"] == coord.C4_DECRYPTED_NOTICE


def test_optional_mode_warns_without_paths_or_secrets_on_missing_key_and_missing_pq(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    bus_dir = tmp_path / "bus"
    empty_keyring = tmp_path / "empty-keys"
    empty_keyring.mkdir()
    secret_subject = "SUPER-SECRET-SUBJECT-999"
    secret_body = "SUPER-SECRET-BODY-999"
    enc_cfg = {
        "mode": "optional",
        "encrypt_bus": True,
        "encrypt_events": True,
        "encrypt_handoff_body": True,
        "keyring_dir": str(empty_keyring),
    }

    # 1. Missing PQ crypto library -> warning on bus, event, and handoff body; plaintext fallback
    with (
        caplog.at_level("WARNING", logger="agentteams._coord_crypto"),
        mock.patch.object(_coord_crypto, "pq_crypto_available", return_value=(False, "no-pq")),
    ):
        msg_path = coord.enqueue_message(
            bus_dir,
            recipient="recv-team",
            sender="sender-team",
            subject=secret_subject,
            body=secret_body,
            encryption=enc_cfg,
        )
        ev = _coord_crypto.maybe_encrypt_event(
            {"seq": 1, "ts": "2026-12-17T00:00:00Z", "sender": "sender-team", "status": "open", "summary": secret_body},
            handoff_id="2026-W51-warn",
            recipient="recv-team",
            encryption=enc_cfg,
        )
        body_out, was_enc = _coord_crypto.maybe_encrypt_handoff_body(
            secret_body,
            meta={"id": "2026-W51-warn", "date": "2026-12-17", "from": "sender-team", "to": "recv-team"},
            encryption=enc_cfg,
        )

    assert "encryption" not in json.loads(msg_path.read_text(encoding="utf-8"))
    assert ev["summary"] == secret_body
    assert was_enc is False and body_out == secret_body
    pq_warnings = [r.getMessage() for r in caplog.records]
    assert len(pq_warnings) == 3
    for w in pq_warnings:
        assert "mode='optional'" in w
        assert "PQ cryptography unavailable" in w
        assert str(tmp_path) not in w
        assert secret_subject not in w
        assert secret_body not in w

    # 2. Missing recipient key (FileNotFoundError) -> warning without keyring path or secrets
    caplog.clear()
    with (
        caplog.at_level("WARNING", logger="agentteams._coord_crypto"),
        mock.patch.object(
            _coord_crypto,
            "encrypt_payload",
            side_effect=FileNotFoundError(f"Key file not found: {empty_keyring}/recv-team/kem.pub.key"),
        ),
    ):
        msg_path2 = coord.enqueue_message(
            bus_dir,
            recipient="recv-team",
            sender="sender-team",
            subject=secret_subject,
            body=secret_body,
            encryption=enc_cfg,
        )

    assert "encryption" not in json.loads(msg_path2.read_text(encoding="utf-8"))
    key_warnings = [r.getMessage() for r in caplog.records]
    assert len(key_warnings) == 1
    assert "recipient key missing" in key_warnings[0]
    assert str(empty_keyring) not in key_warnings[0]
    assert secret_subject not in key_warnings[0]
    assert secret_body not in key_warnings[0]


def test_coord_cli_encryption_mode_wiring_and_validation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    bus_dir = tmp_path / "bus"
    empty_keyring = tmp_path / "empty-keys"
    empty_keyring.mkdir()
    monkeypatch.delenv(_coord_crypto.ENCRYPTION_MODE_ENV, raising=False)
    monkeypatch.setenv(_coord_crypto.KEYRING_DIR_ENV, str(empty_keyring))

    # Default mode is "off": no warning, succeeds in plaintext
    with caplog.at_level("WARNING", logger="agentteams._coord_crypto"):
        rc = coord.main([
            "enqueue", "--bus-dir", str(bus_dir), "--from", "sender-team", "--to", "recv-team",
            "--subject", "Default off", "--body", "Plaintext body",
        ])
    assert rc == 0
    assert caplog.records == []

    # --encryption-mode optional: emits warning and falls back to plaintext
    caplog.clear()
    with caplog.at_level("WARNING", logger="agentteams._coord_crypto"):
        rc = coord.main([
            "enqueue", "--bus-dir", str(bus_dir), "--from", "sender-team", "--to", "recv-team",
            "--subject", "Opt flag", "--body", "Opt body", "--encryption-mode", "optional",
        ])
    assert rc == 0
    assert any("mode='optional'" in r.getMessage() for r in caplog.records)

    # AGENTTEAMS_COORD_ENCRYPTION=optional env var is honored
    caplog.clear()
    monkeypatch.setenv(_coord_crypto.ENCRYPTION_MODE_ENV, "optional")
    with caplog.at_level("WARNING", logger="agentteams._coord_crypto"):
        rc = coord.main([
            "enqueue", "--bus-dir", str(bus_dir), "--from", "sender-team", "--to", "recv-team",
            "--subject", "Opt env", "--body", "Opt env body",
        ])
    assert rc == 0
    assert any("mode='optional'" in r.getMessage() for r in caplog.records)

    # --encryption-mode required fails closed when keys/lib are missing
    rc = coord.main([
        "enqueue", "--bus-dir", str(bus_dir), "--from", "sender-team", "--to", "recv-team",
        "--subject", "Req", "--body", "Req body", "--encryption-mode", "required",
    ])
    assert rc == 1
    assert "error" in json.loads(capsys.readouterr().err)

    # Invalid mode via flag or env var is rejected
    rc = coord.main([
        "enqueue", "--bus-dir", str(bus_dir), "--from", "sender-team", "--to", "recv-team",
        "--subject", "Bad", "--body", "Bad", "--encryption-mode", "bogus",
    ])
    assert rc == 1
    assert "Invalid encryption mode" in capsys.readouterr().err

    monkeypatch.setenv(_coord_crypto.ENCRYPTION_MODE_ENV, "invalid-env")
    rc = coord.main([
        "enqueue", "--bus-dir", str(bus_dir), "--from", "sender-team", "--to", "recv-team",
        "--subject", "Bad env", "--body", "Bad env",
    ])
    assert rc == 1
    assert "Invalid encryption mode" in capsys.readouterr().err


def test_mcp_coord_encryption_mode_wiring_and_fail_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    from agentteams.mcp_servers import coord as coord_mcp
    from agentteams.mcp_servers._stdio import ToolError

    bus_dir = tmp_path / "bus"
    empty_keyring = tmp_path / "empty-keys"
    empty_keyring.mkdir()
    monkeypatch.delenv(_coord_crypto.ENCRYPTION_MODE_ENV, raising=False)
    monkeypatch.setenv(_coord_crypto.KEYRING_DIR_ENV, str(empty_keyring))

    # Default config is "off"
    assert coord_mcp.CoordServerConfig(bus_dir=bus_dir, pinned_team="sender-team").encryption_mode == "off"

    # Invalid explicit or env mode raises ToolError
    with pytest.raises(ToolError, match="Invalid encryption mode"):
        coord_mcp.CoordServerConfig(bus_dir=bus_dir, pinned_team="sender-team", encryption_mode="bogus")

    monkeypatch.setenv(_coord_crypto.ENCRYPTION_MODE_ENV, "nope")
    with pytest.raises(ToolError, match="Invalid encryption mode"):
        coord_mcp._config_from_env()
    assert coord_mcp.main(["--encryption-mode", "nope"]) == 2

    # Env AGENTTEAMS_COORD_ENCRYPTION=optional -> config picks it up, enqueue warns + falls back to plaintext
    monkeypatch.setenv(_coord_crypto.ENCRYPTION_MODE_ENV, "optional")
    env_cfg = coord_mcp._config_from_env()
    assert env_cfg.encryption_mode == "optional"

    opt_cfg = coord_mcp.CoordServerConfig(bus_dir=bus_dir, pinned_team="sender-team", encryption_mode="optional")
    with caplog.at_level("WARNING", logger="agentteams._coord_crypto"):
        enq = coord_mcp.dispatch_tool(
            "coord_enqueue",
            {"recipient": "recv-team", "subject": "Opt MCP", "body": "Plaintext fallback"},
            None,
            opt_cfg,
        )
    assert enq["enqueued"] is True
    assert any("mode='optional'" in r.getMessage() for r in caplog.records)

    # Required mode fails closed on enqueue (missing key/PQ lib) and refuses plaintext on claim
    req_sender_cfg = coord_mcp.CoordServerConfig(bus_dir=bus_dir, pinned_team="sender-team", encryption_mode="required")
    with pytest.raises(ToolError):
        coord_mcp.dispatch_tool(
            "coord_enqueue",
            {"recipient": "recv-team", "subject": "Req MCP", "body": "Must fail"},
            None,
            req_sender_cfg,
        )

    req_recv_cfg = coord_mcp.CoordServerConfig(bus_dir=bus_dir, pinned_team="recv-team", encryption_mode="required")
    with pytest.raises(ToolError, match="required"):
        coord_mcp.dispatch_tool("coord_claim", {}, None, req_recv_cfg)
