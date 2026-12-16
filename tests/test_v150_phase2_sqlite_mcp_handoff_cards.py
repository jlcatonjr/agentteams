"""Tests for v1.5.0 Phase 2: partitioned SQLite (local.db / bus.db), Maildir drain, POLA exclusive guard, and ReDoS validator."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import stat
from pathlib import Path

import pytest

from agentteams import _bus_db, _coord_bus, _local_db, _schema_redos
from agentteams.mcp_servers import coord as mcp_coord


def test_local_db_fts_handoff_cards_and_json_export(tmp_path: Path) -> None:
    db_path = tmp_path / ".agentteams" / "local.db"
    _local_db.upsert_fts_doc(
        db_path,
        doc_id="doc-1",
        rel_path="docs/architecture.md",
        title="Partitioned SQLite",
        body="Workspace-local FTS5 BM25 search without cross-repo bleed.",
    )
    if os.name == "posix":
        assert stat.S_IMODE(db_path.stat().st_mode) == 0o600

    hits = _local_db.search_fts(db_path, "BM25")
    assert len(hits) == 1
    assert hits[0]["doc_id"] == "doc-1"
    assert hits[0]["provenance"] == "workspace-local"

    # Compact intra-team handoff card
    card = _local_db.put_handoff_card(
        db_path,
        card_id="card-1",
        from_agent="orchestrator",
        to_agent="security",
        summary="Review Phase 2 SQLite umask and PQ-HPKE redaction.",
        artifacts=["agentteams/_bus_db.py"],
    )
    assert card["card_id"] == "card-1"
    listed = _local_db.list_handoff_cards(db_path, to_agent="security")
    assert len(listed) == 1
    assert listed[0]["artifacts"] == ["agentteams/_bus_db.py"]

    # REVISE (a): opt-in JSON export
    export_path = tmp_path / "memory-index.json"
    exported = _local_db.export_memory_json(db_path, export_path)
    assert exported["count"] == 1
    assert export_path.is_file()


def test_bus_db_enqueue_claim_ack_watermark_and_pq_hpke_redaction(tmp_path: Path) -> None:
    db_path = tmp_path / "bus.db"
    notify_dir = tmp_path / "notify"

    # Hardening F5: ciphertext lives only in the encryption block (b64 + matching sha256);
    # an encrypted envelope carries no body.
    ct = b"\xde\xad\xbe\xef"
    r1 = _bus_db.enqueue_bus_db(
        db_path,
        recipient="alpha",
        sender="beta",
        subject="Encrypted handoff",
        body="",
        idempotency_key="idem-1",
        msg_id="m-enc-1",
        ts="2026-12-15T10:00:00Z",
        encryption={
            "alg": "PQ-HPKE",
            "ciphertext_b64": base64.b64encode(ct).decode("ascii"),
            "ciphertext_sha256": hashlib.sha256(ct).hexdigest(),
        },
        notify_dir=notify_dir,
    )
    assert r1["deduplicated"] is False
    # Deduplication via UNIQUE(idempotency_key)
    r2 = _bus_db.enqueue_bus_db(
        db_path,
        recipient="alpha",
        sender="beta",
        subject="Encrypted handoff",
        body="ciphertext-placeholder",
        idempotency_key="idem-1",
        notify_dir=notify_dir,
    )
    assert r2["deduplicated"] is True
    assert r2["id"] == r1["id"]

    # 1-line JSON watermark updated
    wm = json.loads((notify_dir / "alpha.json").read_text(encoding="utf-8"))
    assert wm["pending"] == 1
    assert "latest_id" not in wm and wm["pending"] >= 1

    # Claim + PQ-HPKE redacted receipt + ack
    claimed = _bus_db.claim_next_bus_db(db_path, team="alpha", notify_dir=notify_dir)
    assert claimed is not None
    assert claimed["content_authority"] == "tier-6-inert"
    redacted = _bus_db.redact_encrypted_receipt(claimed)
    assert redacted["subject"] == "[REDACTED-PQ-HPKE]"
    assert redacted["body"] == "[REDACTED-PQ-HPKE]"
    assert len(redacted["ciphertext_sha256"]) == 64

    assert _bus_db.ack_bus_db(db_path, team="alpha", msg_id=claimed["id"]) is True
    wm_after = json.loads((notify_dir / "alpha.json").read_text(encoding="utf-8"))
    assert wm_after["pending"] == 0


def test_bus_db_maildir_compatibility_drain(tmp_path: Path) -> None:
    maildir_bus = tmp_path / "maildir"
    db_path = tmp_path / "bus.db"
    notify_dir = tmp_path / "notify"

    _coord_bus.enqueue_message(maildir_bus, recipient="gamma", sender="alpha", subject="v1.4 msg", body="hello")
    res = _bus_db.drain_maildir_to_bus_db(maildir_bus, db_path, team="gamma", notify_dir=notify_dir)
    assert res["drained"] == 1
    assert len(_bus_db.list_inbox_bus_db(db_path, team="gamma")) == 1
    assert list((maildir_bus / "gamma" / "new").glob("*.json")) == []
    assert len(list((maildir_bus / "gamma" / "done").glob("*.json"))) == 1


def test_mcp_coord_exclusive_profile_fails_closed(tmp_path: Path) -> None:
    cfg = mcp_coord.CoordServerConfig(
        bus_dir=tmp_path / "bus",
        pinned_team="alpha",
        exclusive_profile=True,
    )
    with pytest.raises(mcp_coord.ToolError, match="exclusive"):
        mcp_coord.dispatch_tool("coord_inbox", {}, tmp_path, cfg)


def test_schema_redos_rejects_nested_quantifiers_and_falls_back_on_unsupported() -> None:
    ok_evil, reason = _schema_redos.is_redos_safe_pattern(r"^(a+)+$")
    assert ok_evil is False
    assert "nested quantifier" in reason

    ok_backref, reason2 = _schema_redos.is_redos_safe_pattern(r"([a-z]+)\1")
    assert ok_backref is False
    assert "backreference" in reason2

    valid, errs = _schema_redos.validate_bounded_schema(
        {"slug": "alpha-1"},
        {
            "type": "object",
            "required": ["slug"],
            "additionalProperties": False,
            "properties": {"slug": {"type": "string", "pattern": r"^[a-z0-9-]+$"}},
        },
    )
    assert valid is True
    assert errs == []

    # Unsupported keyword triggers NotImplementedError so caller falls back to multiprocessing V5 guard
    with pytest.raises(NotImplementedError):
        _schema_redos.validate_bounded_schema({}, {"type": "object", "oneOf": [{"type": "object"}]})
