"""Tests for v1.7.8 Zero-Missed-Messages Standard Protocol (Items 1-5).

Covers:
1. ``coord wait --ignore-existing`` and ``--after-ts <ISO8601>`` filtering.
2. Mandatory Zero-Missed-Messages reactive listener protocol in ``orchestrator.template.md``,
   ``cross-agent-coordination.reference.template.md``, ``_DEFAULT_AGY_RULE_CONTENT``, and
   ``docs_src/cross-repository-coordination-guide.md``.
3. Default ``ML-DSA-87`` signing across all outbound send paths (``coord.py`` enqueue/ack,
   ``mcp_servers/coord.py``, ``drain_workspace_outbox`` / ``coord_daemon``, and
   ``_coord_busdb_backend.py``) plus ``--allow-unsigned-insecure`` opt-out.
4. ``WorkingDirectory=/tmp`` in ``_coord_launchd.generate_launchd_plist`` and ``inspect_launchd_plist``.
"""

from __future__ import annotations

import json
import plistlib
import threading
import time
import types
from pathlib import Path
from typing import Any

import pytest

from agentteams import (
    _coord_busdb_backend,
    _coord_crypto,
    _coord_dispatch,
    _coord_launchd,
    _coord_runtime,
    coord,
    coord_daemon,
)
from agentteams.cli import enable_coord
from agentteams.mcp_servers import coord as coord_mcp
from agentteams.mcp_servers._stdio import ToolError
from tests import _rendered_bodies as R

_PQ_OK, _PQ_REASON = _coord_crypto.pq_crypto_available()
_REQUIRE_PQ = pytest.mark.skipif(not _PQ_OK, reason=f"requires vetted PQ crypto: {_PQ_REASON}")


def _provision_keys(tmp_path: Path, *teams: str) -> Path:
    kdir = tmp_path / "keys"
    for team in teams:
        _coord_crypto.generate_team_keys(kdir, team)
    return kdir


# ---------------------------------------------------------------------------
# Item 1: coord wait --ignore-existing / --after-ts
# ---------------------------------------------------------------------------


def test_wait_ignore_existing_skips_preexisting_and_wakes_on_new_arrival(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    p1 = coord.enqueue_message(
        bus_dir, recipient="agentteams", sender="infrastructure-management",
        subject="Old item", body="Already in new/ before wait.",
    )
    old_id = p1.stem

    result_box: dict[str, Any] = {}

    def _run_wait() -> None:
        result_box["res"] = _coord_dispatch.wait_for_change(
            bus_dir=bus_dir, team="agentteams",
            timeout_seconds=3.0, poll_interval=0.05, ignore_existing=True,
        )

    t = threading.Thread(target=_run_wait, daemon=True)
    t.start()
    time.sleep(0.2)
    # Claiming/acking the ignored old item must NOT trigger premature wakeup.
    claimed = coord.claim_message(bus_dir, team="agentteams")
    assert claimed is not None and claimed["id"] == old_id
    coord.ack_message(bus_dir, team="agentteams", msg_id=old_id, outcome="closed", notify_sender=False)
    time.sleep(0.2)
    assert "res" not in result_box

    # Enqueuing a new item wakes immediately and returns ONLY the newly arrived item.
    p2 = coord.enqueue_message(
        bus_dir, recipient="agentteams", sender="infrastructure-management",
        subject="New arrival", body="Wake up now.",
    )
    t.join(timeout=2.5)
    assert "res" in result_box
    res = result_box["res"]
    assert res["changed"] is True
    assert [it["id"] for it in res["items"]] == [p2.stem]


def test_wait_ignore_existing_keeps_old_item_and_returns_only_new_item(tmp_path: Path) -> None:
    bus_dir = tmp_path / "bus"
    p1 = coord.enqueue_message(
        bus_dir, recipient="agentteams", sender="infrastructure-management",
        subject="Unacked existing", body="Still sitting in new/.",
    )
    result_box: dict[str, Any] = {}

    def _run_wait() -> None:
        result_box["res"] = _coord_dispatch.wait_for_change(
            bus_dir=bus_dir, team="agentteams",
            timeout_seconds=3.0, poll_interval=0.05, ignore_existing=True,
        )

    t = threading.Thread(target=_run_wait, daemon=True)
    t.start()
    time.sleep(0.2)
    assert "res" not in result_box

    p2 = coord.enqueue_message(
        bus_dir, recipient="agentteams", sender="infrastructure-management",
        subject="Fresh reply", body="Should wake alone.",
    )
    t.join(timeout=2.5)
    res = result_box["res"]
    assert res["changed"] is True
    assert [it["id"] for it in res["items"]] == [p2.stem]
    assert p1.stem not in {it["id"] for it in res["items"]}


def test_wait_after_ts_filters_older_messages_and_rejects_invalid_iso(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    bus_dir = tmp_path / "bus"
    p_old = coord.enqueue_message(
        bus_dir, recipient="agentteams", sender="infrastructure-management",
        subject="Old ts", body="Before cutoff.",
    )
    old_env = json.loads(p_old.read_text(encoding="utf-8"))
    old_env["ts"] = "2026-12-21T00:00:00Z"
    p_old.write_text(json.dumps(old_env, indent=2) + "\n", encoding="utf-8")

    # Timeout when only <= cutoff items exist.
    rc_to = coord.main([
        "wait", "--bus-dir", str(bus_dir), "--team", "agentteams",
        "--after-ts", "2026-12-21T12:00:00Z", "--timeout", "0.2", "--poll-interval", "0.05",
    ])
    assert rc_to == 2
    assert json.loads(capsys.readouterr().out)["timeout"] is True

    # Newer item wakes immediately and excludes the older one.
    p_new = coord.enqueue_message(
        bus_dir, recipient="agentteams", sender="infrastructure-management",
        subject="New ts", body="After cutoff.",
    )
    new_env = json.loads(p_new.read_text(encoding="utf-8"))
    new_env["ts"] = "2026-12-22T01:00:00Z"
    p_new.write_text(json.dumps(new_env, indent=2) + "\n", encoding="utf-8")

    rc_ok = coord.main([
        "wait", "--bus-dir", str(bus_dir), "--team", "agentteams",
        "--after-ts", "2026-12-21T12:00:00Z", "--timeout", "0.5", "--poll-interval", "0.05",
    ])
    assert rc_ok == 0
    out = json.loads(capsys.readouterr().out)
    assert out["changed"] is True
    assert [it["id"] for it in out["items"]] == [p_new.stem]

    # Invalid or naive ISO-8601 fails closed.
    for bad in ("not-a-timestamp", "2026-12-21T12:00:00"):
        rc_bad = coord.main(["wait", "--bus-dir", str(bus_dir), "--team", "agentteams", "--after-ts", bad])
        assert rc_bad == 1
        assert "error" in json.loads(capsys.readouterr().err)


# ---------------------------------------------------------------------------
# Item 3: Default ML-DSA-87 signing across all outbound send paths
# ---------------------------------------------------------------------------


@_REQUIRE_PQ
def test_default_mldsa87_signing_across_all_outbound_send_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    kdir = _provision_keys(tmp_path, "sender-team", "recv-team")
    bus_dir = tmp_path / "bus"
    monkeypatch.delenv(_coord_crypto.ENCRYPTION_MODE_ENV, raising=False)
    monkeypatch.setenv(_coord_crypto.KEYRING_DIR_ENV, str(kdir))

    # 1. coord.py CLI enqueue (no --encryption-mode flag -> signed automatically in optional mode)
    rc = coord.main([
        "enqueue", "--bus-dir", str(bus_dir),
        "--from", "sender-team", "--to", "recv-team",
        "--subject", "CLI default signed", "--body", "Verify ML-DSA-87.",
    ])
    assert rc == 0
    cli_path = Path(json.loads(capsys.readouterr().out)["enqueued_path"])
    cli_env = json.loads(cli_path.read_text(encoding="utf-8"))
    assert cli_env["encryption"]["sig_alg"] == "ml-dsa-87"
    assert _coord_crypto.verify_detached_signature(
        cli_env["encryption"], keyring_dir=kdir, sender="sender-team", header=cli_env,
    ) is True

    # Explicit --encryption-mode off without --allow-unsigned-insecure is refused when key exists
    rc_refused = coord.main([
        "enqueue", "--bus-dir", str(bus_dir),
        "--from", "sender-team", "--to", "recv-team",
        "--subject", "Unsigned refused", "--body", "Should fail.",
        "--encryption-mode", "off",
    ])
    assert rc_refused == 1
    assert "--allow-unsigned-insecure" in capsys.readouterr().err

    # Explicit --allow-unsigned-insecure permits plaintext debug send
    rc_debug = coord.main([
        "enqueue", "--bus-dir", str(bus_dir),
        "--from", "sender-team", "--to", "recv-team",
        "--subject", "Debug unsigned", "--body", "Allowed explicitly.",
        "--allow-unsigned-insecure",
    ])
    assert rc_debug == 0
    debug_path = Path(json.loads(capsys.readouterr().out)["enqueued_path"])
    debug_env = json.loads(debug_path.read_text(encoding="utf-8"))
    assert "encryption" not in debug_env

    # 2. mcp_servers/coord.py CoordServerConfig + coord_enqueue + coord_ack (no encryption_mode passed)
    sender_cfg = coord_mcp.CoordServerConfig(bus_dir=bus_dir, pinned_team="sender-team")
    assert sender_cfg.encryption_mode == "optional"
    enq = coord_mcp.dispatch_tool(
        "coord_enqueue",
        {"recipient": "recv-team", "subject": "MCP default signed", "body": "MCP body"},
        None, sender_cfg,
    )
    mcp_env = json.loads((bus_dir / "recv-team" / "new" / f"{enq['id']}.json").read_text(encoding="utf-8"))
    assert mcp_env["encryption"]["sig_alg"] == "ml-dsa-87"
    assert _coord_crypto.verify_detached_signature(
        mcp_env["encryption"], keyring_dir=kdir, sender="sender-team", header=mcp_env,
    ) is True

    # Claim & ack on recv-team -> ack reply back to sender-team must also be signed by default
    recv_cfg = coord_mcp.CoordServerConfig(bus_dir=bus_dir, pinned_team="recv-team")
    assert recv_cfg.encryption_mode == "optional"
    # Claim all in recv-team/new/ until we get enq["id"]
    while True:
        cl = coord_mcp.dispatch_tool("coord_claim", {}, None, recv_cfg)
        assert cl["claimed"] is True
        if cl["message"]["id"] == enq["id"]:
            break
    acked = coord_mcp.dispatch_tool(
        "coord_ack",
        {"msg_id": enq["id"], "outcome": "closed", "reply_body": "Signed ack reply."},
        None, recv_cfg,
    )
    reply_env = json.loads((bus_dir / "sender-team" / "new" / f"{acked['reply_msg_id']}.json").read_text(encoding="utf-8"))
    assert reply_env["encryption"]["sig_alg"] == "ml-dsa-87"
    assert _coord_crypto.verify_detached_signature(
        reply_env["encryption"], keyring_dir=kdir, sender="recv-team", header=reply_env,
    ) is True

    # 3. drain_workspace_outbox & coord_daemon.poll_once (no encryption_mode passed)
    ws = tmp_path / "ws"
    outbox = ws / ".agentteams" / "outbox"
    outbox.mkdir(parents=True)
    (outbox / "out1.json").write_text(
        json.dumps({"to": "recv-team", "subject": "Outbox signed", "body": "Outbox body"}),
        encoding="utf-8",
    )
    drained = _coord_runtime.drain_workspace_outbox(bus_dir, team="sender-team", workspace_root=ws)
    assert len(drained) == 1
    outbox_env = json.loads(Path(drained[0]["enqueued"]).read_text(encoding="utf-8"))
    assert outbox_env["encryption"]["sig_alg"] == "ml-dsa-87"
    assert _coord_crypto.verify_detached_signature(
        outbox_env["encryption"], keyring_dir=kdir, sender="sender-team", header=outbox_env,
    ) is True

    # 4. _coord_busdb_backend.py (_encrypt_fields / BusDbBackend.enqueue) in optional mode signs with ML-DSA-87
    db_backend = _coord_busdb_backend.BusDbBackend(tmp_path / "bus.db", "sender-team", bus_dir=bus_dir)
    enc_cfg = _coord_crypto.encryption_config_for_mode("optional", encrypt_bus=True, keyring_dir=kdir)
    stored = db_backend.enqueue(
        recipient="recv-team", subject="BusDb signed", body="BusDb body", encryption=enc_cfg,
    )
    assert stored["encryption"]["sig_alg"] == "ml-dsa-87"
    assert _coord_crypto.verify_detached_signature(
        stored["encryption"], keyring_dir=kdir, sender="sender-team", header=stored,
    ) is True

    # Also test coord_daemon.poll_once outbox drain with encryption_mode=None
    (outbox / "out2.json").write_text(
        json.dumps({"to": "recv-team", "subject": "Daemon outbox signed", "body": "Daemon outbox body"}),
        encoding="utf-8",
    )
    daemon_res = coord_daemon.poll_once(
        bus_dir, {"sender-team": ws}, dry_run=False, keyring_dir=kdir, encryption_mode=None,
    )
    drain_items = [r for r in daemon_res if r.get("action") == "outbox-drain"]
    assert len(drain_items) == 1
    d_env = json.loads(Path(drain_items[0]["items"][0]["enqueued"]).read_text(encoding="utf-8"))
    assert d_env["encryption"]["sig_alg"] == "ml-dsa-87"


# ---------------------------------------------------------------------------
# Item 4: WorkingDirectory=/tmp in coord_daemon --emit-launchd-plist
# ---------------------------------------------------------------------------


def test_emit_launchd_plist_includes_working_directory_tmp_and_passes_inspect(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    xml_text = _coord_launchd.generate_launchd_plist(
        python_executable="/usr/bin/python3",
        teams_file=tmp_path / "teams.json",
        bus_dir=tmp_path / "bus",
    )
    parsed = plistlib.loads(xml_text.encode("utf-8"))
    assert parsed["WorkingDirectory"] == "/tmp"

    plist_file = tmp_path / "com.agentteams.coord-daemon.plist"
    plist_file.write_text(xml_text, encoding="utf-8")

    # Probe via coord_daemon CLI too
    rc = coord_daemon.main([
        "--emit-launchd-plist",
        "--team-roots-file", str(tmp_path / "teams.json"),
        "--bus-dir", str(tmp_path / "bus"),
    ])
    assert rc == 0
    cli_xml = capsys.readouterr().out
    assert plistlib.loads(cli_xml.encode("utf-8"))["WorkingDirectory"] == "/tmp"

    # inspect_launchd_plist accepts WorkingDirectory=/tmp cleanly
    help_text = " ".join(tok for tok in parsed["ProgramArguments"] if str(tok).startswith("--"))
    res = _coord_launchd.inspect_launchd_plist(
        plist_file,
        run_fn=lambda cmd, **_kw: types.SimpleNamespace(returncode=0, stdout=help_text, stderr=""),
    )
    assert res["present"] is True
    assert res["ok"] is True


# ---------------------------------------------------------------------------
# Item 2: Template, global rule & guide parity for Zero-Missed-Messages
# ---------------------------------------------------------------------------


def test_zero_missed_messages_protocol_template_rule_and_guide_parity(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "brief.json").write_text(json.dumps({"team_id": "parity-team"}), encoding="utf-8")
    (repo / ".agents").mkdir()
    home = tmp_path / "home"

    enable_coord.enable_coord_fleet([repo], home_dir=home)
    rule_text = (home / ".gemini" / "config" / "rules" / "agentteams-coord.md").read_text(encoding="utf-8")
    assert "Zero-Missed-Messages" in rule_text
    assert "coord wait --bus-dir ~/.agentteams/bus --team <self_team> --ignore-existing --timeout 600 --poll-interval 2" in rule_text
    assert "coord_claim" in rule_text and "coord_ack" in rule_text
    assert "resolved-pending-merge" in rule_text

    # Template rendering preserves the protocol in orchestrator and coordination reference
    orch_body = R.bodies("software-project", "copilot-vscode")["orchestrator"]
    assert "Zero-Missed-Messages" in orch_body
    assert "--ignore-existing" in orch_body

    repo_root = Path(__file__).resolve().parents[1]
    coord_ref = (
        repo_root / "agentteams" / "templates" / "universal" / "cross-agent-coordination.reference.template.md"
    ).read_text(encoding="utf-8")
    assert "Zero-Missed-Messages Reactive Listener" in coord_ref
    assert "--ignore-existing" in coord_ref
    assert "--after-ts" in coord_ref

    guide_text = (repo_root / "docs_src" / "cross-repository-coordination-guide.md").read_text(encoding="utf-8")
    assert "Zero-Missed-Messages Reactive Listener Protocol" in guide_text
    assert "--ignore-existing" in guide_text
