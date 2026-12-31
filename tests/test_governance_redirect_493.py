"""Regression and security tests for #493: operator-signed governance-dir redirect in .github/agents."""

from __future__ import annotations

import json
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from agentteams.cli import governance_redirect as gr
from agentteams.cli import s10_exempt_gate as gate
from agentteams.cli import signed_ledger as sl
from agentteams.cli.exception_registry import ExceptionRegistryError

try:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives import serialization
    HAS_CRYPTO = True
except ImportError:
    HAS_CRYPTO = False

pytestmark = pytest.mark.skipif(not HAS_CRYPTO, reason="cryptography signing extra not installed")


def _gen_keypair() -> tuple[Ed25519PrivateKey, str]:
    priv = Ed25519PrivateKey.generate()
    pub_pem = priv.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("utf-8")
    return priv, pub_pem


def _sign_redirect(priv: Ed25519PrivateKey, target_dir: str, key_id: str = "opr-2026-11") -> dict:
    doc = {
        "version": gr.FORMAT_VERSION,
        "purpose": gr.PURPOSE,
        "target_dir": target_dir,
        "key_id": key_id,
    }
    payload = sl.canonical_payload(gr.signed_values(doc))
    doc["signature"] = priv.sign(payload.encode("utf-8")).hex()
    return doc


def _mk_team(root: Path, rel: str, *, signing: bool = True, keys: dict[str, str] | None = None) -> Path:
    d = root / rel
    refs = d / "references"
    refs.mkdir(parents=True, exist_ok=True)
    (refs / "agent-privilege.json").write_text(json.dumps({"enforce_decision_signing": signing}), encoding="utf-8")
    if signing:
        (d / "signing-governed.marker").write_text("governed\n", encoding="utf-8")
    if keys:
        kdir = refs / "authorized-verify-keys"
        kdir.mkdir(parents=True, exist_ok=True)
        for kid, pem in keys.items():
            (kdir / f"{kid}.pub.pem").write_text(pem, encoding="utf-8")
    return d


def _commit_repo(root: Path) -> None:
    if not (root / ".git").exists():
        subprocess.run(["git", "init", "-b", "main"], cwd=root, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=root, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=root, check=True, capture_output=True)
    subprocess.run(["git", "add", "-A"], cwd=root, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "snapshot", "--allow-empty"], cwd=root, check=True, capture_output=True)


def test_absent_redirect_keeps_existing_behavior(tmp_path: Path) -> None:
    canon = _mk_team(tmp_path, ".github/agents", signing=True)
    claude = _mk_team(tmp_path, ".claude/agents", signing=True)
    assert gate.governance_team_dir(claude) == canon
    assert gate.governance_team_dir(canon) == canon


def test_valid_signed_redirect_resolves_all_surfaces_to_target(tmp_path: Path) -> None:
    priv, pub = _gen_keypair()
    canon = _mk_team(tmp_path, ".github/agents", signing=True, keys={"opr-2026-11": pub})
    # Legacy log in .github/agents (untouched), signed rows live in .claude/agents
    (canon / "references" / "security-decisions.log.csv").write_text("date,action,verdict\n", encoding="utf-8")
    claude = _mk_team(tmp_path, ".claude/agents", signing=True, keys={"opr-2026-11": pub})
    goose = _mk_team(tmp_path, ".goose/recipes", signing=False)

    doc = _sign_redirect(priv, ".claude/agents")
    (tmp_path / gr.REDIRECT_FILE_REL).write_text(json.dumps(doc), encoding="utf-8")
    _commit_repo(tmp_path)

    assert gate.governance_team_dir(canon) == claude
    assert gate.governance_team_dir(claude) == claude
    assert gate.governance_team_dir(goose) == claude


def test_planted_key_in_target_is_refused_fail_closed(tmp_path: Path) -> None:
    priv, pub = _gen_keypair()
    _, rogue_pub = _gen_keypair()
    _mk_team(tmp_path, ".github/agents", signing=True, keys={"opr-2026-11": pub})
    claude = _mk_team(tmp_path, ".claude/agents", signing=True, keys={"opr-2026-11": pub, "rogue": rogue_pub})
    (tmp_path / gr.REDIRECT_FILE_REL).write_text(json.dumps(_sign_redirect(priv, ".claude/agents")), encoding="utf-8")
    _commit_repo(tmp_path)

    with pytest.raises(gr.GovernanceRedirectError, match="unapproved key 'rogue.pub.pem'"):
        gate.governance_team_dir(claude)


def test_tampered_or_wrong_key_redirect_refuses_fail_closed(tmp_path: Path) -> None:
    priv, pub = _gen_keypair()
    other_priv, _ = _gen_keypair()
    _mk_team(tmp_path, ".github/agents", signing=True, keys={"opr-2026-11": pub})
    claude = _mk_team(tmp_path, ".claude/agents", signing=True)

    # Signed with wrong key
    (tmp_path / gr.REDIRECT_FILE_REL).write_text(json.dumps(_sign_redirect(other_priv, ".claude/agents")), encoding="utf-8")
    _commit_repo(tmp_path)
    with pytest.raises(gr.GovernanceRedirectError):
        gate.governance_team_dir(claude)

    # Tampered target_dir after signing
    doc = _sign_redirect(priv, ".claude/agents")
    doc["target_dir"] = ".goose/recipes"
    (tmp_path / gr.REDIRECT_FILE_REL).write_text(json.dumps(doc), encoding="utf-8")
    _commit_repo(tmp_path)
    with pytest.raises(gr.GovernanceRedirectError):
        gate.governance_team_dir(claude)


def test_non_protected_or_ungoverned_or_symlink_target_refused(tmp_path: Path) -> None:
    priv, pub = _gen_keypair()
    _mk_team(tmp_path, ".github/agents", signing=True, keys={"opr-2026-11": pub})
    claude = _mk_team(tmp_path, ".claude/agents", signing=False)  # ungoverned!

    (tmp_path / gr.REDIRECT_FILE_REL).write_text(json.dumps(_sign_redirect(priv, ".claude/agents")), encoding="utf-8")
    _commit_repo(tmp_path)
    with pytest.raises(gr.GovernanceRedirectError, match="not governed"):
        gate.governance_team_dir(claude)

    # Non-protected target dir rejected at schema validation
    doc = _sign_redirect(priv, "evil/dir")
    (tmp_path / gr.REDIRECT_FILE_REL).write_text(json.dumps(doc), encoding="utf-8")
    _commit_repo(tmp_path)
    with pytest.raises(gr.GovernanceRedirectError, match="target_dir"):
        gate.governance_team_dir(claude)


def test_cross_surface_high_water_cap_and_replay_guards(tmp_path: Path) -> None:
    canon = _mk_team(tmp_path, ".github/agents", signing=True)
    claude = _mk_team(tmp_path, ".claude/agents", signing=True)
    future = (datetime.now(UTC) + timedelta(days=30)).isoformat()

    # High-water mark in .github/agents cannot be reset by redirecting to .claude/agents
    (canon / "references" / "exception-registry.json").write_text(json.dumps({
        "max_active_relaxing": 1,
        "toolchain_group_sequence": 7,
        "exceptions": [{
            "id": "exc-1",
            "status": "active",
            "expires_at": future,
            "decision_digest": "deadbeef" * 8,
        }],
    }), encoding="utf-8")
    (claude / "references" / "exception-registry.json").write_text(json.dumps({
        "max_active_relaxing": 1,
        "toolchain_group_sequence": 2,
        "exceptions": [],
    }), encoding="utf-8")

    assert gr.cross_surface_high_water(tmp_path, "toolchain_group_sequence") == 7

    with pytest.raises(ExceptionRegistryError, match="cross-surface aggregate relaxing exception cap reached"):
        gr.assert_cross_surface_cap(tmp_path, claude)

    with pytest.raises(gr.GovernanceRedirectError, match="already registered"):
        gr.assert_not_consumed_elsewhere(tmp_path, "s10-cooldown-exempt:org/repo", "deadbeef" * 8)
