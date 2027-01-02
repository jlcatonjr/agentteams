"""N7: a signed directive authorizes only the team it names, in a message from the manager team it names."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from agentteams import _coord_bus, _coord_crypto, _coord_dispatch, _coord_mode2b, _coord_router, coord
from agentteams.cli import management_directives as md
from agentteams.mcp_servers import coord as coord_mcp

#: (sender, managed team, part of the refusal reason or None when authorized), all read by team ``alpha``.
CASES = [
    ("manager-team", "alpha", None),
    ("manager-team", "beta", "another managed team"),
    ("other-team", "alpha", "not the manager team"),
]


@pytest.fixture
def site(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    bus, ws = tmp_path / "bus", tmp_path / "ws"
    (ws / "references").mkdir(parents=True)
    (ws / "references" / "authorized-managers.txt").write_text("manager-team\n", encoding="utf-8")
    monkeypatch.setenv(md.MGMT_KEY_ENV, "k9x2m7p4q8r1s6t3u5v0w2y4z8a1b3c5d7e9f0g2")

    def send(sender: str, managed: str, **over: Any) -> Path:
        md.issue_directive(
            ws, manager_team="manager-team", managed_team=managed, task_scope="draft-weekly-report",
            expires_at="2099-01-01T00:00:00Z", max_uses=2, approver="operator", directive_id="dir-1",
            timestamp="2026-12-05T12:00:00Z")
        return _coord_bus.enqueue_message(
            bus, sender=sender, recipient="alpha", subject="s", body="b", directive_id="dir-1", **over)

    return SimpleNamespace(bus=bus, ws=ws, send=send)


def _check(auth: dict[str, Any], reason: str | None) -> None:
    assert auth["authorized"] is (reason is None), auth
    assert auth["authority_tier"] == ("management-directive" if reason is None else "tier-6-inert")
    assert auth["directive_id"] == "dir-1"
    if reason is not None:
        assert reason in auth["reason"]


@pytest.mark.parametrize(("sender", "managed", "reason"), CASES)
def test_verify_handoff_authority(site: Any, sender: str, managed: str, reason: str | None) -> None:
    env = json.loads(site.send(sender, managed).read_text(encoding="utf-8"))
    _check(_coord_dispatch.verify_handoff_authority(env, site.ws, reading_team="alpha"), reason)
    # Without a reading team the result stays team-agnostic.
    _check(_coord_dispatch.verify_handoff_authority(env, site.ws), None)


def test_verify_normalizes_directive_teams_only_and_refuses_empty_names(site: Any) -> None:
    env = json.loads(site.send("manager-team", "alpha").read_text(encoding="utf-8"))
    verify = _coord_dispatch.verify_handoff_authority
    assert verify(env, site.ws, reading_team="@Alpha")["authorized"] is True
    assert verify(env, site.ws, reading_team="")["authorized"] is False
    for sender in ("", None, "@manager-team", "Manager-Team", " manager-team"):
        assert verify({**env, "from": sender}, site.ws, reading_team="alpha")["authorized"] is False
    row = {"managed_team": "@Alpha", "manager_team": "@Manager-Team"}
    assert _coord_dispatch._party_refusal(row, "manager-team", "alpha") is None
    assert _coord_dispatch._party_refusal({"managed_team": "", "manager_team": ""}, "", "") is not None


@pytest.mark.parametrize(("sender", "managed", "reason"), CASES)
def test_signed_encrypted_envelope(
        site: Any, tmp_path: Path, sender: str, managed: str, reason: str | None) -> None:
    """A valid sender signature proves who relayed the directive; it does not make a relay the manager."""
    if not _coord_crypto.pq_crypto_available()[0]:
        pytest.skip("needs the post-quantum signature extra")
    keyring = tmp_path / "keyring"
    for team in ("alpha", "manager-team", "other-team"):
        _coord_crypto.generate_team_keys(keyring, team)
    env = json.loads(site.send(
        sender, managed, encryption={"keyring_dir": keyring, "mode": "required", "encrypt_bus": True}).read_text(encoding="utf-8"))
    assert env["encryption"]["sig_b64"]
    kw: dict[str, Any] = {"keyring_dir": keyring, "encryption_mode": "required"}
    _check(_coord_dispatch.verify_handoff_authority(env, site.ws, reading_team="alpha", **kw), reason)
    # Rewriting ``from`` to the manager breaks the signature binding.
    if sender != "manager-team":
        forged = _coord_dispatch.verify_handoff_authority(
            {**env, "from": "manager-team"}, site.ws, reading_team="alpha", **kw)
        assert forged["authorized"] is False and "binding failed" in forged["reason"]


@pytest.mark.parametrize(("sender", "managed", "reason"), CASES)
def test_dispatch_next(site: Any, sender: str, managed: str, reason: str | None) -> None:
    path = site.send(sender, managed)
    peek = _coord_dispatch.dispatch_next(site.bus, team="alpha", workspace_root=site.ws)
    _check(peek["authority"], reason)
    assert peek.get("reason") == (None if reason is None else "unverified-directive")
    res = _coord_dispatch.dispatch_next(site.bus, team="alpha", workspace_root=site.ws, dry_run=False)
    assert path.exists() is (reason is None) and ("quarantined_path" in res) is (reason is not None)


@pytest.mark.parametrize(("sender", "managed", "reason"), CASES)
def test_hook_check(site: Any, sender: str, managed: str, reason: str | None) -> None:
    site.send(sender, managed)
    (item,) = _coord_dispatch.hook_check(None, team="alpha", bus_dir=site.bus, workspace_root=site.ws)["items"]
    _check(item["authority"], reason)


@pytest.mark.parametrize(("sender", "managed", "reason"), CASES)
def test_mcp_helper_and_tools(site: Any, sender: str, managed: str, reason: str | None) -> None:
    path = site.send(sender, managed)
    env = json.loads(path.read_text(encoding="utf-8"))
    _check(coord_mcp._verify_authority(env, site.ws, team="alpha"), reason)
    cfg = coord_mcp.CoordServerConfig(bus_dir=site.bus, pinned_team="alpha", home_dir=site.ws.parent)

    def call(tool: str, **args: Any) -> Any:
        return coord_mcp.dispatch_tool(tool, args, site.ws, cfg)

    _check(call("coord_verify_authority", msg_id=path.stem, bucket="new"), reason)
    _check(call("coord_inbox", verify_authority=True)["items"][0]["authority"], reason)
    _check(call("coord_claim")["message"]["authority"], reason)


@pytest.mark.parametrize(("sender", "managed", "reason"), CASES)
def test_gate1_and_mode2b(site: Any, sender: str, managed: str, reason: str | None) -> None:
    env = json.loads(site.send(sender, managed).read_text(encoding="utf-8"))
    roots = {t: site.ws for t in ("alpha", "manager-team", "other-team")}
    g1 = _coord_router.verify_gate1_crypto_auth(
        env, team_roots=roots, workspace_root=site.ws, reading_team="alpha")
    assert g1["authorized"] is (reason is None)
    m2b = _coord_mode2b.check_mode2b_eligibility(site.ws, env, team_roots=roots, reading_team="alpha")
    assert m2b["policy"]["mode2b_sandboxed_branch_worker"] is True
    assert m2b["eligible"] is (reason is None)


@pytest.mark.parametrize(("sender", "managed", "reason"), CASES)
def test_cli_uses_the_option_then_the_workspace_team(
        site: Any, capsys: pytest.CaptureFixture[str], sender: str, managed: str, reason: str | None) -> None:
    path = site.send(sender, managed)

    def run(*extra: str) -> dict[str, Any]:
        coord.main(["verify-authority", str(path), "--workspace", str(site.ws), *extra])
        return json.loads(capsys.readouterr().out)

    agnostic = run()
    assert agnostic["reading_team"] is None and agnostic["authorized"] is True
    _check(run("--team", "alpha"), reason)
    (site.ws / "brief.json").write_text(json.dumps({"team_id": "alpha"}), encoding="utf-8")
    discovered = run()
    assert discovered["reading_team"] == "alpha"
    _check(discovered, reason)
