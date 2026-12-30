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
    assert on_disk["enc_version"] == 3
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
    assert "enc_version: 3" in md_text or 'enc_version: "3"' in md_text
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


@_REQUIRE_PQ
def test_v3_dual_party_sender_receiver_and_third_party_isolation(tmp_path: Path) -> None:
    keyring = _make_keys(tmp_path)
    _coord_crypto.generate_team_keys(keyring, "third-team")
    bus_dir = tmp_path / "bus"
    enc_cfg = {"mode": "required", "encrypt_bus": True, "keyring_dir": str(keyring)}
    artifacts = [{"path": "~/githubrepositories/demo/references/handoffs/spec.md", "sha256": "a" * 64}]

    msg_path = coord.enqueue_message(
        bus_dir,
        recipient="recv-team",
        sender="sender-team",
        subject="V3-SECRET-SUBJECT",
        body="V3-SECRET-BODY",
        handoff_id="2026-W51-v3",
        correlation_id="corr-v3",
        to_agent="orchestrator",
        from_agent="security",
        to_instance="recv-inst-1",
        from_instance="send-inst-1",
        artifacts=artifacts,
        encryption=enc_cfg,
    )
    on_disk = json.loads(msg_path.read_text(encoding="utf-8"))
    assert on_disk["enc_version"] == 3
    assert set(on_disk["encryption"]["recipients"]) == {"recv-team", "sender-team"}

    # Both recipient and sender can decrypt the exact same envelope
    for viewer in ("recv-team", "sender-team"):
        dec = coord.decrypt_envelope(on_disk, keyring_dir=keyring, team=viewer, mode="required")
        assert dec["subject"] == "V3-SECRET-SUBJECT"
        assert dec["body"] == "V3-SECRET-BODY"
        assert dec["signature_verified"] is True

    # Third party cannot decrypt, even if an attacker copies a recipient slot under third-team
    with pytest.raises(ValueError, match="neither sender nor recipient"):
        coord.decrypt_envelope(on_disk, keyring_dir=keyring, team="third-team", mode="required")

    forged = json.loads(json.dumps(on_disk))
    forged["to"] = "third-team"
    forged["encryption"]["recipients"]["third-team"] = dict(on_disk["encryption"]["recipients"]["recv-team"])
    with pytest.raises(ValueError):
        coord.decrypt_envelope(forged, keyring_dir=keyring, team="third-team", mode="required")

    # Self-addressed message deduplicates recipients to one slot
    self_path = coord.enqueue_message(
        bus_dir,
        recipient="recv-team",
        sender="recv-team",
        subject="SELF-SUBJ",
        body="SELF-BODY",
        encryption=enc_cfg,
    )
    self_env = json.loads(self_path.read_text(encoding="utf-8"))
    assert list(self_env["encryption"]["recipients"]) == ["recv-team"]
    assert coord.decrypt_envelope(self_env, keyring_dir=keyring, team="recv-team", mode="required")["body"] == "SELF-BODY"

    # Backward compatibility: v1 and v2 payloads still decrypt cleanly
    for ver in (1, 2):
        hdr = {
            "id": f"legacy-v{ver}",
            "ts": "2026-12-20T00:00:00Z",
            "from": "sender-team",
            "to": "recv-team",
            "status": "open",
            "handoff_id": "h-legacy",
            "directive_id": "",
            "correlation_id": "c-legacy" if ver == 2 else "",
        }
        blk = _coord_crypto.encrypt_payload(
            b"LEGACY-BYTES", keyring_dir=keyring, recipient="recv-team", header=hdr,
            sender="sender-team", sign=True, enc_version=ver,
        )
        pt, meta = _coord_crypto.decrypt_payload(
            blk, keyring_dir=keyring, recipient="recv-team", header=hdr,
            sender="sender-team", require_signature=True,
        )
        assert pt == b"LEGACY-BYTES" and meta["signature_verified"] is True


@_REQUIRE_PQ
def test_v3_aad_binds_agent_instance_and_artifacts(tmp_path: Path) -> None:
    keyring = _make_keys(tmp_path)
    bus_dir = tmp_path / "bus"
    enc_cfg = {"mode": "required", "encrypt_bus": True, "keyring_dir": str(keyring)}
    artifacts = [{"path": "~/githubrepositories/demo/references/handoffs/a.md", "sha256": "b" * 64}]

    msg_path = coord.enqueue_message(
        bus_dir,
        recipient="recv-team",
        sender="sender-team",
        subject="AAD-SUBJ",
        body="AAD-BODY",
        to_agent="orchestrator",
        from_agent="repo-liaison",
        to_instance="inst-to",
        from_instance="inst-from",
        artifacts=artifacts,
        encryption=enc_cfg,
    )
    on_disk = json.loads(msg_path.read_text(encoding="utf-8"))

    # Mutating any v3 AAD field must fail closed (both signature and HPKE/AEAD)
    mutations = [
        {"to_agent": "security"},
        {"from_agent": "attacker"},
        {"to_instance": "inst-evil"},
        {"from_instance": "inst-evil"},
        {"artifacts": [{"path": "~/githubrepositories/demo/references/handoffs/evil.md", "sha256": "c" * 64}]},
        {"artifacts": []},
    ]
    for patch in mutations:
        tampered = {**on_disk, **patch}
        if patch.get("artifacts") == []:
            tampered.pop("artifacts", None)
        with pytest.raises(ValueError):
            coord.decrypt_envelope(tampered, keyring_dir=keyring, team="recv-team", mode="required")
        tampered_nosig = {
            **tampered,
            "encryption": {k: v for k, v in tampered["encryption"].items() if not k.startswith("sig_")},
        }
        with pytest.raises(ValueError, match="tampered"):
            coord.decrypt_envelope(tampered_nosig, keyring_dir=keyring, team="recv-team", mode="optional")


@_REQUIRE_PQ
def test_mcp_coord_ack_and_dlq_bounce_encrypt_replies_in_required_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from agentteams.mcp_servers import coord as coord_mcp

    keyring = _make_keys(tmp_path)
    bus_dir = tmp_path / "bus"
    monkeypatch.setenv(_coord_crypto.KEYRING_DIR_ENV, str(keyring))

    sender_cfg = coord_mcp.CoordServerConfig(
        bus_dir=bus_dir, pinned_team="sender-team", encryption_mode="required",
    )
    recv_cfg = coord_mcp.CoordServerConfig(
        bus_dir=bus_dir, pinned_team="recv-team", encryption_mode="required",
    )

    enq = coord_mcp.dispatch_tool(
        "coord_enqueue",
        {
            "recipient": "recv-team",
            "subject": "REQ-SUBJ",
            "body": "REQ-BODY",
            "correlation_id": "corr-ack-e2ee",
        },
        None,
        sender_cfg,
    )
    assert enq["enqueued"] is True

    claimed = coord_mcp.dispatch_tool("coord_claim", {}, None, recv_cfg)
    assert claimed["claimed"] is True
    assert claimed["message"]["body"] == "REQ-BODY"
    assert claimed["message"]["signature_verified"] is True

    ack_res = coord_mcp.dispatch_tool(
        "coord_ack",
        {
            "msg_id": claimed["message"]["id"],
            "outcome": "closed",
            "reply_body": "CONFIDENTIAL-COMPLETION-REPLY",
        },
        None,
        recv_cfg,
    )
    assert ack_res["reply"]["notified"] is True

    # On-disk ack reply must be enc_version=3 ciphertext with zero plaintext leakage
    reply_files = list((bus_dir / "sender-team" / "new").glob("*.json"))
    assert len(reply_files) == 1
    raw_reply_text = reply_files[0].read_text(encoding="utf-8")
    assert "CONFIDENTIAL-COMPLETION-REPLY" not in raw_reply_text
    raw_reply = json.loads(raw_reply_text)
    assert raw_reply["subject"] == "[encrypted]"
    assert "body" not in raw_reply
    assert raw_reply["enc_version"] == 3
    assert raw_reply["encryption"]["sig_alg"] == "ml-dsa-87"

    # Sender claims its completion reply under mode="required" and decrypts it cleanly
    sender_claim = coord_mcp.dispatch_tool("coord_claim", {}, None, sender_cfg)
    assert sender_claim["claimed"] is True
    assert sender_claim["message"]["body"] == "CONFIDENTIAL-COMPLETION-REPLY"
    assert sender_claim["message"]["signature_verified"] is True

    # Permanent nack emits an encrypted dlq-bounce claimable under mode="required"
    enq2 = coord_mcp.dispatch_tool(
        "coord_enqueue",
        {"recipient": "recv-team", "subject": "BOUNCE-SUBJ", "body": "BOUNCE-BODY"},
        None,
        sender_cfg,
    )
    claimed2 = coord_mcp.dispatch_tool("coord_claim", {}, None, recv_cfg)
    assert claimed2["message"]["id"] == enq2["id"]
    nack_res = coord_mcp.dispatch_tool(
        "coord_nack",
        {"msg_id": enq2["id"], "reason": "SENSITIVE-NACK-REASON", "permanent": True},
        None,
        recv_cfg,
    )
    assert nack_res["bounced_to"] == "sender-team"
    bounce_files = list((bus_dir / "sender-team" / "new").glob("*.json"))
    assert len(bounce_files) == 1
    assert "SENSITIVE-NACK-REASON" not in bounce_files[0].read_text(encoding="utf-8")
    sender_bounce = coord_mcp.dispatch_tool("coord_claim", {}, None, sender_cfg)
    assert sender_bounce["claimed"] is True
    assert "SENSITIVE-NACK-REASON" in sender_bounce["message"]["body"]
    assert sender_bounce["message"]["signature_verified"] is True

    # Missing sender key under mode="required" suppresses dlq-bounce fail-closed without NameError or plaintext
    (keyring / "sender-team" / "kem-mlkem768.pub.key").unlink()
    enq3 = coord.enqueue_message(bus_dir, recipient="recv-team", sender="sender-team", subject="S3", body="B3")
    claimed3 = coord_mcp.dispatch_tool(
        "coord_claim",
        {},
        None,
        coord_mcp.CoordServerConfig(bus_dir=bus_dir, pinned_team="recv-team", instance_id=recv_cfg.instance_id),
    )
    assert claimed3["message"]["id"] == enq3.stem
    nack_fail_closed = coord_mcp.dispatch_tool(
        "coord_nack",
        {"msg_id": enq3.stem, "reason": "NO-PLAINTEXT-BOUNCE", "permanent": True},
        None,
        recv_cfg,
    )
    assert nack_fail_closed["action"] == "dlq"
    assert nack_fail_closed["bounced_to"] is None
    assert list((bus_dir / "sender-team" / "new").glob("*.json")) == []


@_REQUIRE_PQ
def test_cli_keygen_and_encrypted_claim_ack(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    keyring = tmp_path / "keys"
    bus_dir = tmp_path / "bus"
    teams_file = tmp_path / "teams.json"
    teams_file.write_text(json.dumps({"alpha": str(tmp_path), "beta": str(tmp_path)}), encoding="utf-8")
    teams_file.chmod(0o600)
    monkeypatch.setenv(_coord_crypto.KEYRING_DIR_ENV, str(keyring))

    # keygen --teams-file provisions all teams; rerun skips idempotently
    assert coord.main(["keygen", "--teams-file", str(teams_file), "--keyring-dir", str(keyring)]) == 0
    gen_out = json.loads(capsys.readouterr().out)
    assert gen_out["count"] == 2
    assert {r["status"] for r in gen_out["results"]} == {"created"}

    assert coord.main(["keygen", "--teams-file", str(teams_file), "--keyring-dir", str(keyring)]) == 0
    skip_out = json.loads(capsys.readouterr().out)
    assert {r["status"] for r in skip_out["results"]} == {"skipped"}

    assert coord.main(["keygen", "--team", "alpha", "--keyring-dir", str(keyring), "--status"]) == 0
    st_out = json.loads(capsys.readouterr().out)
    assert st_out["results"][0]["status"] == "present"
    assert "priv.key" not in json.dumps(st_out)
    assert set(st_out["results"][0]) == {"team", "kem", "status", "kid", "sig_alg", "sig_kid", "created_at", "key_dir"}

    assert coord.main(["keygen", "--team", "alpha", "--keyring-dir", str(keyring), "--overwrite"]) == 0
    ov_out = json.loads(capsys.readouterr().out)
    assert ov_out["results"][0]["status"] == "overwritten"

    # CLI enqueue -> claim -> ack round-trip in required mode
    assert coord.main([
        "enqueue", "--bus-dir", str(bus_dir), "--from", "alpha", "--to", "beta",
        "--subject", "CLI-REQ-SUBJ", "--body", "CLI-REQ-BODY", "--encryption-mode", "required",
    ]) == 0
    capsys.readouterr()

    assert coord.main([
        "claim", "--bus-dir", str(bus_dir), "--team", "beta", "--encryption-mode", "required",
    ]) == 0
    claimed = json.loads(capsys.readouterr().out)
    assert claimed["subject"] == "CLI-REQ-SUBJ"
    assert claimed["body"] == "CLI-REQ-BODY"
    assert claimed["signature_verified"] is True

    assert coord.main([
        "ack", "--bus-dir", str(bus_dir), "--team", "beta", "--id", claimed["id"],
        "--outcome", "closed", "--reply-body", "CLI-ACK-SECRET", "--encryption-mode", "required",
    ]) == 0
    capsys.readouterr()

    assert coord.main([
        "claim", "--bus-dir", str(bus_dir), "--team", "alpha", "--encryption-mode", "required",
    ]) == 0
    ack_claimed = json.loads(capsys.readouterr().out)
    assert ack_claimed["body"] == "CLI-ACK-SECRET"
    assert ack_claimed["signature_verified"] is True


@_REQUIRE_PQ
def test_dispatch_daemon_and_pinned_read_pointer_encryption_and_multi_team_refusal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import hashlib
    from agentteams import coord_daemon
    from agentteams.mcp_servers import coord as coord_mcp
    from agentteams.mcp_servers._stdio import ToolError

    keyring = _make_keys(tmp_path)
    _coord_crypto.generate_team_keys(keyring, "third-team")
    monkeypatch.setenv(_coord_crypto.KEYRING_DIR_ENV, str(keyring))

    bus_dir = tmp_path / "bus"
    peer_base = tmp_path / "repos"
    sender_repo = peer_base / "sender-repo"
    handoff_dir = sender_repo / "references" / "handoffs"

    # Gap F: --multi-team + encryption_mode="required" refused unless allow_multi_team_decrypt=True
    with pytest.raises(ToolError, match="--multi-team is refused"):
        coord_mcp.CoordServerConfig(bus_dir=bus_dir, multi_team=True, encryption_mode="required")
    assert coord_mcp.main(["--multi-team", "--encryption-mode", "required"]) == 2
    allowed_mt = coord_mcp.CoordServerConfig(
        bus_dir=bus_dir, multi_team=True, encryption_mode="required", allow_multi_team_decrypt=True,
    )
    assert allowed_mt.allow_multi_team_decrypt is True

    # Gap F: pinned_team key-loader assertion rejects loading another team's private key
    with pytest.raises(ValueError, match="pinned"):
        _coord_crypto._load_recipient_private(keyring, "sender-team", kem="x25519-mlkem768", pinned_team="recv-team")
    with pytest.raises(ValueError, match="pinned"):
        _coord_crypto._load_signing_private(keyring, "sender-team", pinned_team="recv-team")

    # Gap F: --multi-team in optional mode without override refuses to decrypt claimed ciphertext
    coord.enqueue_message(
        bus_dir, recipient="recv-team", sender="sender-team",
        subject="MT-SECRET-SUBJ", body="MT-SECRET-BODY",
        encryption={"mode": "required", "encrypt_bus": True, "keyring_dir": str(keyring)},
    )
    mt_opt_cfg = coord_mcp.CoordServerConfig(bus_dir=bus_dir, multi_team=True, encryption_mode="optional")
    mt_claim = coord_mcp.dispatch_tool("coord_claim", {"team": "recv-team"}, None, mt_opt_cfg)
    assert mt_claim["claimed"] is True
    assert mt_claim["message"]["subject"] == "[encrypted]"
    assert mt_claim["message"]["decryption_refused"] is True

    # Gap E: coord_read_pointer decrypts AGENTTEAMS-ENC for pinned to/from, refuses multi-team and 3rd party
    opened = coord.open_handoff(
        handoff_dir, slug="secret-ptr", sender="sender-team", recipient="recv-team",
        title="Pointer Secret", context="PTR-SECRET-CONTEXT", plan="PTR-SECRET-PLAN",
        encryption={"mode": "required", "encrypt_handoff_body": True, "keyring_dir": str(keyring)},
    )
    md_path = Path(opened["path"])
    raw_sha = hashlib.sha256(md_path.read_bytes()).hexdigest()
    ap = "~/repos/sender-repo/references/handoffs/active/" + md_path.name

    for viewer in ("recv-team", "sender-team"):
        cfg_pinned = coord_mcp.CoordServerConfig(
            bus_dir=bus_dir, pinned_team=viewer, allow_peer_pointers=True,
            peer_base_dir=peer_base, home_dir=tmp_path, encryption_mode="required",
        )
        ptr_res = coord_mcp.dispatch_tool(
            "coord_read_pointer", {"artifact_path": ap, "expected_sha256": raw_sha}, None, cfg_pinned,
        )
        assert ptr_res["decrypted"] is True
        assert ptr_res["signature_verified"] is True
        assert "PTR-SECRET-CONTEXT" in ptr_res["content"]

    cfg_third = coord_mcp.CoordServerConfig(
        bus_dir=bus_dir, pinned_team="third-team", allow_peer_pointers=True,
        peer_base_dir=peer_base, home_dir=tmp_path, encryption_mode="required",
    )
    with pytest.raises(ToolError, match="neither sender nor recipient"):
        coord_mcp.dispatch_tool(
            "coord_read_pointer", {"artifact_path": ap, "expected_sha256": raw_sha}, None, cfg_third,
        )

    cfg_mt_ptr = coord_mcp.CoordServerConfig(
        bus_dir=bus_dir, multi_team=True, allow_peer_pointers=True,
        peer_base_dir=peer_base, home_dir=tmp_path, encryption_mode="optional",
    )
    with pytest.raises(ToolError, match="unpinned --multi-team"):
        coord_mcp.dispatch_tool(
            "coord_read_pointer", {"artifact_path": ap, "expected_sha256": raw_sha}, None, cfg_mt_ptr,
        )

    # Gap E: dispatch_next and coord_daemon.poll_once enforce encryption_mode='required'
    ws_root = tmp_path / "ws"
    ws_root.mkdir()
    coord.enqueue_message(
        bus_dir, recipient="recv-team", sender="sender-team",
        subject="Plaintext directive", body="Not encrypted", directive_id="DIR-PLAIN-1",
    )
    disp_res = _coord_dispatch.dispatch_next(
        bus_dir, team="recv-team", workspace_root=ws_root, dry_run=True, encryption_mode="required",
    )
    assert disp_res["reason"] == "unverified-directive"
    assert "encryption_mode='required' rejects unencrypted" in disp_res["authority"]["reason"]

    poll_res = coord_daemon.poll_once(
        bus_dir, {"recv-team": ws_root}, grace_seconds=0.0, dry_run=True,
        require_directive=True, encryption_mode="required",
    )
    assert any(
        r.get("action") == "dispatch"
        and "encryption_mode='required' rejects unencrypted" in r.get("authority", {}).get("reason", "")
        for r in poll_res
    )


@_REQUIRE_PQ
def test_bus_db_v3_e2ee_roundtrip_with_agents_artifacts_and_bounce(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from agentteams import _coord_backend

    keyring = _make_keys(tmp_path)
    store = tmp_path / "store"
    store.mkdir(mode=0o700)
    bus_dir = store / "bus"
    monkeypatch.setenv("AGENTTEAMS_COORD_BACKEND", "bus-db")
    monkeypatch.setenv(_coord_crypto.KEYRING_DIR_ENV, str(keyring))

    enc_cfg = {"mode": "required", "encrypt_bus": True, "keyring_dir": str(keyring)}
    sender = _coord_backend.get_backend(bus_dir, "sender-team")
    recv = _coord_backend.get_backend(bus_dir, "recv-team")

    artifacts = [{"path": "~/githubrepositories/demo/references/handoffs/spec.md", "sha256": "d" * 64}]
    sent = sender.enqueue(
        recipient="recv-team",
        subject="BUSDB-V3-SUBJ",
        body="BUSDB-V3-BODY",
        to_agent="orchestrator",
        from_agent="security",
        to_instance="inst-recv",
        from_instance="inst-send",
        artifacts=artifacts,
        encryption=enc_cfg,
    )
    assert sent["enc_version"] == 3
    assert sent["subject"] == "[encrypted]"

    claimed = recv.claim(lease_seconds=60, agent="orchestrator", instance_id="inst-recv")
    assert claimed is not None
    dec_recv = coord.decrypt_envelope(claimed, keyring_dir=keyring, team="recv-team", mode="required")
    dec_send = coord.decrypt_envelope(claimed, keyring_dir=keyring, team="sender-team", mode="required")
    assert dec_recv["body"] == "BUSDB-V3-BODY" and dec_send["body"] == "BUSDB-V3-BODY"
    assert dec_recv["signature_verified"] is True

    ack_res = recv.ack(msg_id=claimed["id"], outcome="closed", reply_body="BUSDB-ACK-SECRET", encryption=enc_cfg)
    assert ack_res["reply"]["notified"] is True
    reply_claimed = sender.claim(lease_seconds=60, agent="security", instance_id="inst-send")
    assert reply_claimed is not None
    dec_ack = coord.decrypt_envelope(reply_claimed, keyring_dir=keyring, team="sender-team", mode="required")
    assert dec_ack["body"] == "BUSDB-ACK-SECRET" and dec_ack["signature_verified"] is True

    # Permanent nack in bus-db encrypts dlq-bounce in required mode
    sent2 = sender.enqueue(recipient="recv-team", subject="BUSDB-B2", body="B2", encryption=enc_cfg)
    c2 = recv.claim(lease_seconds=60)
    assert c2 is not None and c2["id"] == sent2["id"]
    nack_res = recv.nack(msg_id=c2["id"], reason="BUSDB-NACK-SECRET", permanent=True, encryption=enc_cfg)
    assert nack_res["bounced_to"] == "sender-team"
    bounce_c = sender.claim(lease_seconds=60)
    assert bounce_c is not None
    dec_bounce = coord.decrypt_envelope(bounce_c, keyring_dir=keyring, team="sender-team", mode="required")
    assert "BUSDB-NACK-SECRET" in dec_bounce["body"] and dec_bounce["signature_verified"] is True


@_REQUIRE_PQ
def test_hardening_enc_version_coercion_v2_with_v3_fields_and_daemon_dead_letter(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from agentteams import _bus_db, coord_daemon

    keyring = _make_keys(tmp_path)
    bus_dir = tmp_path / "bus"
    monkeypatch.setenv(_coord_crypto.KEYRING_DIR_ENV, str(keyring))

    # _parse_enc_version rejects 0, bool, str, 4
    for bad_ver in (0, False, True, "3", 4):
        with pytest.raises(ValueError, match="enc_version"):
            _coord_crypto._parse_enc_version({"enc_version": bad_ver})

    # Empty from/to parties in v3 decrypt_payload fails closed
    enc_block = _coord_crypto.encrypt_payload(
        b"hi", keyring_dir=keyring, recipient="recv-team",
        header={"id": "m1", "ts": "2026-12-20T00:00:00Z", "from": "", "to": ""},
        sender="sender-team", enc_version=3,
    )
    with pytest.raises(ValueError, match="neither sender nor recipient"):
        _coord_crypto.decrypt_payload(
            enc_block, keyring_dir=keyring, recipient="recv-team",
            header={"id": "m1", "ts": "2026-12-20T00:00:00Z", "from": "", "to": ""},
        )

    # bus.db refuses enc_version=2 carrying unauthenticated v3 fields
    ct = _coord_crypto.encrypt_payload(
        b"v2", keyring_dir=keyring, recipient="recv-team",
        header={"id": "m2", "ts": "2026-12-20T00:00:00Z", "from": "sender-team", "to": "recv-team"},
        enc_version=2,
    )
    with pytest.raises(_bus_db.InvalidEnvelopeError, match="v3"):
        _bus_db.validate_encrypted_envelope(ct, "", routing={"to_agent": "orchestrator"})

    # coord_daemon max_auto_turns dead_letter encrypts dlq-bounce under mode="required"
    ws = tmp_path / "ws"
    ws.mkdir()
    enc_cfg = {"mode": "required", "encrypt_bus": True, "keyring_dir": str(keyring)}
    coord.enqueue_message(
        bus_dir, recipient="recv-team", sender="sender-team",
        subject="TURN-LIMIT", body="Body", correlation_id="corr-turn",
        directive_id="DIR-1", encryption=enc_cfg,
    )
    res = coord_daemon.poll_once(
        bus_dir, {"recv-team": ws}, grace_seconds=0.0, max_auto_turns=0,
        dry_run=False, require_directive=True, encryption_mode="required",
    )
    assert any(r.get("action") == "dlq-max-auto-turns" and r.get("bounced_to") == "sender-team" for r in res)
    bounce_files = list((bus_dir / "sender-team" / "new").glob("*.json"))
    assert len(bounce_files) == 1
    bounce_env = json.loads(bounce_files[0].read_text(encoding="utf-8"))
    assert bounce_env["enc_version"] == 3 and bounce_env["subject"] == "[encrypted]"
    dec_b = coord.decrypt_envelope(bounce_env, keyring_dir=keyring, team="sender-team", mode="required")
    assert "max-auto-turns-exceeded" in dec_b["body"] and dec_b["signature_verified"] is True
