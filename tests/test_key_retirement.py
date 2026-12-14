"""Retiring an Ed25519 verify key without revoking what it already signed (``cli/key_retirement.py``).

A retirement record ``<key_id>.retired.json`` lists the sha256 of every signature the old key made, signed by a
different key that is not retired. Afterwards a signature under the old key verifies only when it is listed. Every
key here is a throwaway generated under ``tmp_path``; no operator key is read.
"""

from __future__ import annotations

import csv
import itertools
import json
import os
import shutil
import subprocess
import types
from pathlib import Path

import pytest

from tests._trust_root_helpers import commit_main

pytest.importorskip("cryptography", reason="the 'signing' extra is not installed")

from cryptography.hazmat.primitives import serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402

from agentteams import carveouts  # noqa: E402
from agentteams.cli import decision_log as dl  # noqa: E402
from agentteams.cli import dev_merge  # noqa: E402
from agentteams.cli import grants  # noqa: E402
from agentteams.cli import key_retirement as kr  # noqa: E402
from agentteams.cli import operator_signing as ops  # noqa: E402
from agentteams.cli import signed_ledger as sl  # noqa: E402
from agentteams.cli import toolchain_group as tg  # noqa: E402
from agentteams.cli.app import main  # noqa: E402

OLD, NEW, THIRD = "op-old", "op-new", "op-third"
_KEY_ENV = "AGENTTEAMS_DECISION_ED25519_KEYFILE"
_RETIRED = "is retired"
ALIAS = "op-alias"
_UNTRUSTED = "cannot be trusted"
_SEQ = itertools.count(1)  # Ed25519 is deterministic: each document differs, so each signature does


def _pair() -> tuple[str, str]:
    key = Ed25519PrivateKey.generate()
    private = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption()).decode()
    public = key.public_key().public_bytes(serialization.Encoding.PEM,
                                           serialization.PublicFormat.SubjectPublicKeyInfo).decode()
    return private, public


@pytest.fixture
def keys(tmp_path) -> dict[str, str]:
    """Private PEMs by key id; each public half is installed in the team store of ``tmp_path/proj/.claude/agents``."""
    store = _team(tmp_path) / kr.STORE_REL
    store.mkdir(parents=True, exist_ok=True)
    privates = {}
    for key_id in (OLD, NEW, THIRD):
        privates[key_id], public = _pair()
        (store / f"{key_id}.pub.pem").write_text(public, encoding="utf-8")
    return privates


@pytest.fixture(autouse=True)
def _no_user_store(tmp_path, monkeypatch):
    """Point the user verify-key store (which the verb also writes) into ``tmp_path``: never the operator's."""
    from agentteams import mcp_direct_grants

    monkeypatch.setattr(mcp_direct_grants, "VERIFY_KEYS_DIR", str(tmp_path / "user-verify-keys"))


@pytest.fixture(autouse=True)
def _signing_env(monkeypatch):
    """Let the signers run here: no agent-session marker, integrity and install location pre-approved."""
    monkeypatch.setattr(dev_merge, "agent_session", lambda: None)
    monkeypatch.setattr(ops, "presign_integrity_check", lambda: True)
    monkeypatch.setattr(ops, "_location_gate", lambda roots, allow: False)


def _team(tmp_path: Path) -> Path:
    team = tmp_path / "proj" / ".claude" / "agents"
    (team / "references").mkdir(parents=True, exist_ok=True)
    (team / "references" / "agent-privilege.json").write_text("{}\n", encoding="utf-8")
    (team / "references" / "security-approvers.txt").write_text("security\n", encoding="utf-8")
    (team / "references" / "build-log.json").write_text(json.dumps({"project_name": "proj"}), encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(team.parents[1])], check=True)
    return team


def _after_commit(team: Path, verify):
    """Signed authorizations and their keys count only as merged on the default branch: commit, then verify."""
    def run() -> None:
        commit_main(team.parents[1])
        verify()
    return run


def _record(team: Path, keys: dict[str, str], signatures: list[str], *, signer: str = NEW,
            sign_with: str | None = None, key_id: str = OLD) -> dict:
    """Write a retirement record for ``key_id`` listing ``signatures``, signed by ``sign_with`` (default: signer)."""
    doc = {"key_id": key_id, "not_after": "2026-12-05", "signed_by": signer, "binding": kr.binding(team),
           "signature_sha256": sorted({kr.signature_digest(s) for s in signatures})}
    doc["signature"] = sl.ed25519_sign(keys[sign_with or signer], kr.signed_values(doc))
    kr.record_path(team, key_id).write_text(json.dumps(doc), encoding="utf-8")
    return doc


# ------------------------------------------------------------------------------------------- the seven verify sites

_ROW_FIELDS = ("date", "action_reviewed", "verdict", "conditions_verified", "author", "prev_digest", "sig_scheme",
               "key_id", "signature")


def _decision_row(keys: dict[str, str], key_id: str = OLD, *, sign_as: str | None = None) -> dict[str, str]:
    """A signed decision row under ``key_id`` (signed with ``sign_as``'s private key, default ``key_id``'s)."""
    row = {"date": "2026-11-01", "action_reviewed": "cleanup-x", "verdict": "PASS", "conditions_verified": f"c{next(_SEQ)}",
           "author": "security", "prev_digest": "", "sig_scheme": "ed25519", "key_id": key_id}
    row["signature"] = sl.ed25519_sign(keys[sign_as or key_id], dl._decision_signature_values(row))
    return row


def _decision_site(team: Path, keys: dict[str, str], key_id: str = OLD):
    row = _decision_row(keys, key_id)

    def verify() -> None:
        dl._assert_ed25519_sufficient(row, output_dir=team, action="cleanup-x")
    return row["signature"], verify


def _carveout_site(team: Path, keys: dict[str, str], key_id: str = OLD):
    root = team.parent.parent
    registry = {"decision_log": ".claude/agents", "sequence": next(_SEQ), "carveouts": []}
    value = sl.ed25519_sign(keys[key_id], carveouts.signed_fields(registry, key_id))
    signed = {**registry, "signature": {"scheme": "ed25519", "key_id": key_id, "value": value}}

    def verify() -> None:
        problem = carveouts.signature_problem(root, signed)
        if problem:
            raise RuntimeError(problem.detail)
    return value, verify


def _group_doc(keys: dict[str, str], key_id: str = OLD) -> dict:
    doc = {"version": tg.FORMAT_VERSION, "scope": tg.SCOPE, "group": ["acme/tool"], "purpose": tg.PURPOSE,
           "workspaces": [{"repo": "repo:acme/app", "team": "team:app"}], "sequence": next(_SEQ), "key_id": key_id,
           "derives_from": "approved-policy"}
    doc["signature"] = sl.ed25519_sign(keys[key_id], tg.signed_values(doc))
    return doc


def _group_site(team: Path, keys: dict[str, str], key_id: str = OLD):
    doc = _group_doc(keys, key_id)
    return doc["signature"], _after_commit(team, lambda: tg.verify_signature(doc, team))


def _dev_merge_site(team: Path, keys: dict[str, str], key_id: str = OLD):
    doc = {"version": dev_merge.FORMAT_VERSION, "scope": dev_merge.SCOPE, "branch": "dev", "required_checks": ["ci"],
           "workspaces": [{"repo": "acme/app", "team": "app"}], "purpose": dev_merge.PURPOSE, "sequence": next(_SEQ),
           "key_id": key_id, "derives_from": ""}
    doc["signature"] = sl.ed25519_sign(keys[key_id], dev_merge.signed_values(doc))
    return doc["signature"], _after_commit(team, lambda: dev_merge.verify_signature(doc, team))


def _grant_site(team: Path, keys: dict[str, str], key_id: str = OLD):
    record = {c: "" for c in grants.GRANT_COLUMNS}
    record.update({"grant_id": f"g-{next(_SEQ)}", "issuer_team": "b", "holder_team": "a", "target_path": "/x",
                   "permitted_ops": "read", "expires_at": "2099-01-01T00:00:00Z", "max_uses": "1",
                   "sig_scheme": "ed25519", "key_id": key_id})
    record["signature"] = sl.ed25519_sign(keys[key_id], grants._ed25519_signed_values(record))

    def verify() -> None:
        if not grants.verify_grant_signature(record, team_dir=team):
            raise RuntimeError("grant signature does not verify")
    return record["signature"], verify


def _direct_load_site(team: Path, keys: dict[str, str], key_id: str = OLD):
    """The chokepoint itself, as every caller (including the signers' verify-before-write) reaches it."""
    signature = sl.ed25519_sign(keys[key_id], [f"anything-{next(_SEQ)}"])
    return signature, lambda: dl._load_verify_key(team, key_id, signature=signature)


_SITES = {"decision-row": _decision_site, "carve-out-registry": _carveout_site, "toolchain-group": _group_site,
          "dev-merge": _dev_merge_site, "grant": _grant_site, "load-verify-key": _direct_load_site}


@pytest.mark.parametrize("site", sorted(_SITES))
def test_retired_key_accepts_snapshotted_signature_and_refuses_others(site, tmp_path, keys):
    team = _team(tmp_path)
    kept, verify_kept = _SITES[site](team, keys)
    fresh, verify_fresh = _SITES[site](team, keys)
    verify_kept()  # negative control: no record, today's behaviour, both verify
    verify_fresh()
    _record(team, keys, [kept])
    verify_kept()
    with pytest.raises(RuntimeError, match=_RETIRED):
        verify_fresh()


@pytest.mark.parametrize("site", sorted(_SITES))
def test_tampered_snapshot_refuses_every_signature_at_every_site(site, tmp_path, keys):
    team = _team(tmp_path)
    kept, verify_kept = _SITES[site](team, keys)
    doc = _record(team, keys, [kept])
    verify_kept()  # negative control: the untampered record keeps it
    doc["signature_sha256"] = sorted([*doc["signature_sha256"], "0" * 64])  # one digest added after signing
    kr.record_path(team, OLD).write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(RuntimeError, match="does not verify"):
        verify_kept()


def test_other_keys_are_unaffected(tmp_path, keys):
    team = _team(tmp_path)
    _record(team, keys, [])
    signature, verify = _decision_site(team, keys, key_id=NEW)
    verify()  # the signer key is not retired
    with pytest.raises(RuntimeError, match=_RETIRED):
        _decision_site(team, keys, key_id=OLD)[1]()


# ------------------------------------------------------------------------------------------- who may sign the record

def test_record_signed_by_the_retired_key_is_refused(tmp_path, keys):
    team = _team(tmp_path)
    kept, verify = _direct_load_site(team, keys)
    _record(team, keys, [kept], signer=OLD)  # self-signed: the holder of OLD could widen its own snapshot
    with pytest.raises(RuntimeError, match="cannot sign its own retirement"):
        verify()
    _record(team, keys, [kept], signer=NEW, sign_with=OLD)  # claims NEW, signed by OLD
    with pytest.raises(RuntimeError, match="does not verify"):
        verify()
    _record(team, keys, [kept])  # negative control: really signed by NEW
    verify()


def test_record_whose_signer_is_retired_or_absent_is_refused(tmp_path, keys):
    team = _team(tmp_path)
    kept, verify = _direct_load_site(team, keys)
    _record(team, keys, [kept])
    verify()  # negative control
    _record(team, keys, [], key_id=NEW, signer=THIRD)  # the signer NEW is retired in turn
    with pytest.raises(RuntimeError, match="itself retired"):
        verify()
    kr.record_path(team, NEW).unlink()
    (team / kr.STORE_REL / f"{NEW}.pub.pem").unlink()  # the signer key is absent
    with pytest.raises(RuntimeError, match=_UNTRUSTED):
        verify()


@pytest.mark.parametrize("damage", ["symlink", "malformed", "unsorted", "wrong-key-id", "bad-date"])
def test_untrustworthy_record_refuses_everything(damage, tmp_path, keys):
    team = _team(tmp_path)
    kept, verify = _direct_load_site(team, keys)
    doc = _record(team, keys, [kept])
    verify()  # negative control
    path = kr.record_path(team, OLD)
    if damage == "symlink":
        real = tmp_path / "elsewhere.json"
        real.write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
        path.unlink()
        path.symlink_to(real)
    elif damage == "malformed":
        path.write_text("{not json", encoding="utf-8")
    else:
        bad = dict(doc)
        if damage == "unsorted":
            bad["signature_sha256"] = ["f" * 64, "0" * 64]
        elif damage == "wrong-key-id":
            bad["key_id"] = THIRD
        else:
            bad["not_after"] = "2026-13-40"
        path.write_text(json.dumps(bad), encoding="utf-8")
    with pytest.raises(RuntimeError, match=_UNTRUSTED):
        verify()


# ------------------------------------------------------------------------- key material, not ids (aliases)

def _alias(team: Path, of: str = OLD, name: str = ALIAS) -> None:
    store = team / kr.STORE_REL
    (store / f"{name}.pub.pem").write_bytes((store / f"{of}.pub.pem").read_bytes())


def test_an_alias_of_the_retired_key_cannot_sign_its_record(tmp_path, keys):
    team = _team(tmp_path)
    kept, verify = _direct_load_site(team, keys)
    _alias(team)
    keys[ALIAS] = keys[OLD]
    _record(team, keys, [kept], signer=ALIAS)  # the old key, under a second file name, signs its own retirement
    with pytest.raises(RuntimeError, match="same key"):
        verify()
    _record(team, keys, [kept])  # negative control: a genuinely different key signs
    verify()


def test_a_new_signature_under_an_alias_id_is_refused(tmp_path, keys):
    team = _team(tmp_path)
    _alias(team)
    keys[ALIAS] = keys[OLD]
    _record(team, keys, [])
    with pytest.raises(RuntimeError, match=_RETIRED):
        _decision_site(team, keys, key_id=ALIAS)[1]()
    with pytest.raises(RuntimeError, match=_RETIRED):
        _direct_load_site(team, keys, key_id=ALIAS)[1]()
    _decision_site(team, keys, key_id=THIRD)[1]()  # negative control: a genuinely different key verifies


# ------------------------------------------------------------------------------- every store in the project

def _sibling(tmp_path: Path, keys: dict[str, str]) -> Path:
    """A second canonical team dir in the same project holding the old key (only)."""
    sib = tmp_path / "proj" / ".github" / "agents"
    (sib / kr.STORE_REL).mkdir(parents=True)
    (sib / "references" / "agent-privilege.json").write_text("{}\n", encoding="utf-8")
    src = _team(tmp_path) / kr.STORE_REL / f"{OLD}.pub.pem"
    (sib / kr.STORE_REL / f"{OLD}.pub.pem").write_bytes(src.read_bytes())
    return sib


@pytest.mark.parametrize("git", [True, False])
def test_a_record_binds_the_key_in_every_store_of_the_project(git, tmp_path, keys):
    team = _team(tmp_path)
    sib = _sibling(tmp_path, keys)
    if git:
        _git(tmp_path / "proj", "init", "-q")
    root = tmp_path / "proj"
    registry = {"decision_log": ".github/agents", "sequence": next(_SEQ), "carveouts": []}
    value = sl.ed25519_sign(keys[OLD], carveouts.signed_fields(registry, OLD))
    signed = {**registry, "signature": {"scheme": "ed25519", "key_id": OLD, "value": value}}
    assert carveouts.decision_dir(root, signed) == sib.resolve()
    assert carveouts.signature_problem(root, signed) is None  # negative control: before the retirement
    _record(team, keys, [])  # retired in .claude/agents only
    problem = carveouts.signature_problem(root, signed)
    assert problem is not None and _RETIRED in problem.detail


def test_the_verb_refuses_a_gates_only_team_dir(tmp_path, keys, monkeypatch, capsys):
    team = _team(tmp_path)
    _git(tmp_path / "proj", "init", "-q")
    gates = tmp_path / "proj" / "gates"
    (gates / kr.STORE_REL).mkdir(parents=True)
    (gates / "references" / "agent-privilege.json").write_text("{}\n", encoding="utf-8")
    for key_id in (OLD, NEW):
        (gates / kr.STORE_REL / f"{key_id}.pub.pem").write_bytes((team / kr.STORE_REL / f"{key_id}.pub.pem").read_bytes())
    monkeypatch.setattr(ops, "_confirm", lambda digest, confirm: True)
    monkeypatch.setenv(_KEY_ENV, str(_keyfile(tmp_path, keys, NEW)))
    assert _retire(gates) == 1
    err = capsys.readouterr().err
    assert "not a generated team dir" in err and "The key was not read." in err
    assert _retire(team) == 0  # negative control: retiring from the canonical dir works and binds the gates dir
    with pytest.raises(RuntimeError, match=_RETIRED):
        _direct_load_site(gates, keys)[1]()


# --------------------------------------------------------------------------------------------- domain separation

def test_retirement_payload_does_not_verify_as_a_decision_row(tmp_path, keys):
    team = _team(tmp_path)
    row = {"date": kr.PURPOSE, "action_reviewed": OLD, "verdict": "2026-12-05", "conditions_verified": NEW,
           "author": "security", "prev_digest": "", "sig_scheme": "ed25519", "key_id": NEW}
    row["signature"] = sl.ed25519_sign(keys[NEW], dl._decision_signature_values(row))
    with pytest.raises(RuntimeError, match="key-retirement signing domain"):
        dl._assert_ed25519_sufficient(row, output_dir=team, action=OLD)
    row["date"] = "2026-12-05"  # negative control: the same row outside the domain verifies
    row["signature"] = sl.ed25519_sign(keys[NEW], dl._decision_signature_values(row))
    dl._assert_ed25519_sufficient(row, output_dir=team, action=OLD)


def test_decision_signature_does_not_verify_as_a_retirement_record(tmp_path, keys):
    team = _team(tmp_path)
    decision_sig, _ = _decision_site(team, keys, key_id=NEW)
    doc = _record(team, keys, [])
    _direct_load_site(team, keys)  # the genuine record loads
    doc["signature"] = decision_sig
    kr.record_path(team, OLD).write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(RuntimeError, match="does not verify"):
        kr.verified_record(team, OLD)
    assert kr.payload_claims_retirement_purpose(kr.signed_values(doc))
    assert not kr.payload_claims_retirement_purpose(["2026-11-01", "cleanup-x"])


def test_decision_minter_refuses_a_payload_in_the_retirement_domain(tmp_path, keys, monkeypatch, capsys):
    team = _team(tmp_path)
    spec = tmp_path / "spec.json"
    spec.write_text(json.dumps({"date": kr.PURPOSE, "action_reviewed": "cleanup-x", "verdict": "PASS",
                                "key_id": NEW, "author": "security"}), encoding="utf-8")
    monkeypatch.setenv(_KEY_ENV, str(tmp_path / "absent.key"))
    assert main(["--sign-decision", str(spec), "--output", str(team)]) == 1
    assert "key-retirement purpose tag" in capsys.readouterr().err


# ------------------------------------------------------------------------------------------- sign-time refusal

def _keyfile(tmp_path: Path, keys: dict[str, str], key_id: str) -> Path:
    path = tmp_path / f"{key_id}.key"
    path.write_text(keys[key_id], encoding="utf-8")
    path.chmod(0o600)
    return path


def test_retired_key_refuses_new_decision_signing(tmp_path, keys, monkeypatch, capsys):
    team = _team(tmp_path)
    monkeypatch.setattr(ops, "_confirm", lambda digest, confirm: True)
    spec = tmp_path / "spec.json"
    log = team / "references" / "security-decisions.log.csv"
    spec.write_text(json.dumps({"date": "2026-11-26", "action_reviewed": "cleanup-x", "verdict": "PASS",
                                "key_id": OLD, "author": "security"}), encoding="utf-8")
    monkeypatch.setenv(_KEY_ENV, str(_keyfile(tmp_path, keys, OLD)))
    _record(team, keys, [])
    assert main(["--sign-decision", str(spec), "--output", str(team)]) == 1
    assert _RETIRED in capsys.readouterr().err and not log.exists()
    kr.record_path(team, OLD).unlink()  # negative control: without the record the same spec signs
    assert main(["--sign-decision", str(spec), "--output", str(team)]) == 0
    assert log.exists()


def test_retired_key_refuses_new_group_signing(tmp_path, keys, monkeypatch, capsys):
    team = _team(tmp_path)
    monkeypatch.setattr(ops, "_confirm", lambda digest, confirm: True)
    doc = {"version": tg.FORMAT_VERSION, "scope": tg.SCOPE, "group": ["acme/tool"], "purpose": tg.PURPOSE,
           "workspaces": [{"repo": "repo:acme/app", "team": "team:app"}], "sequence": 1, "key_id": OLD,
           "derives_from": "approved-policy"}
    path = tmp_path / "group.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    monkeypatch.setenv(_KEY_ENV, str(_keyfile(tmp_path, keys, OLD)))
    _record(team, keys, [])
    assert tg.sign_group_file(path, team) == 1
    assert _RETIRED in capsys.readouterr().err and "signature" not in json.loads(path.read_text(encoding="utf-8"))
    kr.record_path(team, OLD).unlink()  # negative control
    commit_main(team.parents[1])  # the key counts only as merged on the default branch
    assert tg.sign_group_file(path, team) == 0


# -------------------------------------------------------------------------------------- the operator verb

def _log_with(team: Path, rows: list[dict[str, str]]) -> None:
    with (team / "references" / "security-decisions.log.csv").open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=_ROW_FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def _retire(team: Path, *extra: str) -> int:
    return main(["--retire-verify-key", OLD, "--key-id", NEW, "--team-dir", str(team), *extra])


def test_retire_verb_snapshots_the_logs_and_includes(tmp_path, keys, monkeypatch, capsys):
    team = _team(tmp_path)
    monkeypatch.setattr(ops, "_confirm", lambda digest, confirm: True)
    kept_row, other_key_row = _decision_row(keys), _decision_row(keys, NEW)
    _log_with(team, [kept_row, other_key_row])  # the NEW row is not kept
    group = _group_doc(keys)
    include = tmp_path / "toolchain-group.json"
    include.write_text(json.dumps(group), encoding="utf-8")
    unlisted, verify_unlisted = _direct_load_site(team, keys)
    monkeypatch.setenv(_KEY_ENV, str(_keyfile(tmp_path, keys, NEW)))
    commit_main(team.parents[1])  # the keys count only as merged on the default branch
    rc = _retire(team, "--retire-include", str(include))
    out = capsys.readouterr().out
    assert rc == 0, out
    assert "decision cleanup-x PASS (security-decisions.log.csv line 2)" in out
    assert f"toolchain group sequence {group['sequence']} (toolchain-group.json)" in out
    record = json.loads(kr.record_path(team, OLD).read_text(encoding="utf-8"))
    assert record["signed_by"] == NEW and len(record["signature_sha256"]) == 2
    dl._assert_ed25519_sufficient(kept_row, output_dir=team, action="cleanup-x")
    tg.verify_signature(group, team)
    with pytest.raises(RuntimeError, match=_RETIRED):
        verify_unlisted()


@pytest.mark.parametrize("plant", ["log-row", "include-row"])
def test_a_planted_signature_that_does_not_verify_blocks_the_retirement(plant, tmp_path, keys, monkeypatch, capsys):
    team = _team(tmp_path)
    monkeypatch.setattr(ops, "_confirm", lambda digest, confirm: True)
    monkeypatch.setenv(_KEY_ENV, str(_keyfile(tmp_path, keys, NEW)))
    future, _ = _direct_load_site(team, keys)  # a real OLD signature over some other document
    planted = {**_decision_row(keys), "signature": future}  # hidden in a copied row
    good = _decision_row(keys)
    if plant == "log-row":
        _log_with(team, [good, planted])
        extra: tuple[str, ...] = ()
    else:
        _log_with(team, [good])
        other = tmp_path / "other-log.csv"
        with other.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=_ROW_FIELDS)
            writer.writeheader()
            writer.writerow(planted)
        extra = ("--retire-include", str(other))
    assert _retire(team, *extra) == 1
    err = capsys.readouterr().err
    assert "does not verify" in err and f"line {3 if plant == 'log-row' else 2}" in err
    assert not kr.record_path(team, OLD).exists()
    _log_with(team, [good])  # negative control: the genuine row alone retires
    assert _retire(team) == 0


def test_an_include_of_an_unknown_document_type_is_refused(tmp_path, keys, monkeypatch, capsys):
    team = _team(tmp_path)
    odd = tmp_path / "odd.json"
    odd.write_text(json.dumps({"key_id": OLD, "signature": "ab" * 64}), encoding="utf-8")
    monkeypatch.setenv(_KEY_ENV, str(tmp_path / "absent.key"))
    assert _retire(team, "--retire-include", str(odd)) == 1
    assert "not a document type" in capsys.readouterr().err


@pytest.mark.parametrize("case", ["same-key", "signer-retired", "include-without-signature", "agent-session"])
def test_retire_verb_refuses_before_the_key_is_read(case, tmp_path, keys, monkeypatch, capsys):
    team = _team(tmp_path)
    monkeypatch.setenv(_KEY_ENV, str(tmp_path / "absent.key"))
    argv = ["--retire-verify-key", OLD, "--key-id", NEW, "--team-dir", str(team)]
    if case == "same-key":
        argv[3] = OLD
    elif case == "signer-retired":
        _record(team, keys, [], key_id=NEW, signer=THIRD)
    elif case == "include-without-signature":
        empty = tmp_path / "empty.json"
        empty.write_text("{}", encoding="utf-8")
        argv += ["--retire-include", str(empty)]
    else:
        monkeypatch.setattr(dev_merge, "agent_session", lambda: "claude-code")
    assert main(argv) == 1
    err = capsys.readouterr().err
    assert "The key was not read." in err and not kr.record_path(team, OLD).exists()


# ---------------------------------------------------------------------------------------- --verify-integrity

def _git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false",
                    "-c", "core.hooksPath=/dev/null", "-C", str(cwd), *args], check=True, capture_output=True)


def test_verify_integrity_prints_one_line_per_retired_key(tmp_path, keys, capsys):
    team = _team(tmp_path)
    kept, _ = _direct_load_site(team, keys)
    main(["--verify-integrity", "--output", str(team)])
    assert "Retired verify key" not in capsys.readouterr().out  # negative control: no record, no line
    _record(team, keys, [kept])
    main(["--verify-integrity", "--output", str(team)])
    out = capsys.readouterr().out
    assert (f"Retired verify key {OLD}: not after 2026-12-05, 1 signature(s) kept, signed by {NEW}, verifies"
            in out)
    _record(team, keys, [kept], signer=NEW, sign_with=OLD)
    main(["--verify-integrity", "--output", str(team)])
    assert f"Retired verify key {OLD}: DOES NOT VERIFY" in capsys.readouterr().out


def test_verify_integrity_warns_when_the_snapshot_grew(tmp_path, keys, capsys):
    team = _team(tmp_path)
    kept, _ = _direct_load_site(team, keys)
    later, _ = _direct_load_site(team, keys)
    root = team.parent.parent
    _git(root, "init", "-q")
    _record(team, keys, [kept, later])
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "retire")
    _record(team, keys, [kept])  # shrinking is the expected direction
    main(["--verify-integrity", "--output", str(team)])
    assert "WARNING" not in capsys.readouterr().out
    _git(root, "commit", "-q", "-am", "shrink")
    _record(team, keys, [kept, later])  # re-signed wider than the committed copy
    main(["--verify-integrity", "--output", str(team)])
    assert "1 digest(s) added since the committed copy" in capsys.readouterr().out


def test_verify_integrity_warns_when_a_committed_record_is_missing(tmp_path, keys, capsys):
    team = _team(tmp_path)
    root = team.parent.parent
    _git(root, "init", "-q")
    _record(team, keys, [])
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "retire")
    main(["--verify-integrity", "--output", str(team)])
    assert "missing" not in capsys.readouterr().out  # negative control: the record is on disk
    kr.record_path(team, OLD).unlink()
    main(["--verify-integrity", "--output", str(team)])
    out = capsys.readouterr().out
    assert f"{OLD}.retired.json is committed but missing on disk" in out


def test_include_still_abbreviates_include_claude():
    from agentteams.cli.parser import _build_parser

    args = _build_parser().parse_args(["--sync-agent-docs", "--apply", "--include"])
    assert args.sync_include_claude is True
    assert _build_parser().parse_args(["--retire-include", "f.json"]).retire_include == ["f.json"]


def test_signature_digest_is_over_the_decoded_bytes():
    sig = "ab" * 64
    assert kr.signature_digest(sig) == kr.signature_digest(sig.upper()) == kr.signature_digest(f" {sig} ")
    assert kr.signature_digest("not hex") is None and kr.signature_digest("") is None
    assert os.sep not in kr.record_path(Path("t"), OLD).name


# ------------------------------------------------------------------------------------- second review round

def _standard(tmp_path: Path, rel: str, *key_ids: str, project: str = "proj") -> Path:
    """Another generated team dir of the project, holding copies of ``key_ids``' public keys."""
    src = _team(tmp_path) / kr.STORE_REL
    d = tmp_path / project / rel
    (d / kr.STORE_REL).mkdir(parents=True, exist_ok=True)
    (d / "references" / "agent-privilege.json").write_text("{}\n", encoding="utf-8")
    (d / "references" / "build-log.json").write_text(json.dumps({"project_name": project}), encoding="utf-8")
    for key_id in key_ids:
        (d / kr.STORE_REL / f"{key_id}.pub.pem").write_bytes((src / f"{key_id}.pub.pem").read_bytes())
    return d


def test_snapshots_of_several_records_intersect(tmp_path, keys):
    team = _team(tmp_path)
    kept, verify_kept = _direct_load_site(team, keys)
    left_out, verify_left_out = _direct_load_site(team, keys)
    _record(team, keys, [kept])  # the operator's current snapshot leaves one signature out
    planted = _standard(tmp_path, ".codex/agents", OLD, NEW)
    _record(planted, keys, [kept, left_out])  # an older, wider, operator-signed record in an unused team dir
    verify_kept()  # negative control: listed in both
    with pytest.raises(RuntimeError, match=_RETIRED):
        verify_left_out()


def test_a_record_from_another_project_is_refused(tmp_path, keys):
    team = _team(tmp_path)
    kept, verify = _direct_load_site(team, keys)
    other = _standard(tmp_path, ".claude/agents", OLD, NEW, project="other")
    foreign = _record(other, keys, [kept])
    verify()  # negative control: no record in this project
    kr.record_path(team, OLD).write_text(json.dumps(foreign), encoding="utf-8")  # replayed here
    with pytest.raises(RuntimeError, match="bound to"):
        verify()


def test_verify_integrity_reports_records_in_every_store(tmp_path, keys, capsys):
    team = _team(tmp_path)
    sibling = _standard(tmp_path, ".github/agents", OLD, NEW)
    main(["--verify-integrity", "--output", str(team)])
    assert "Retired verify key" not in capsys.readouterr().out  # negative control
    _record(sibling, keys, [])
    main(["--verify-integrity", "--output", str(team)])
    assert f"Retired verify key {OLD} (.github/agents)" in capsys.readouterr().out


def test_retiring_a_record_signer_re_signs_its_records(tmp_path, keys, monkeypatch, capsys):
    team = _team(tmp_path)
    monkeypatch.setattr(ops, "_confirm", lambda digest, confirm: True)
    kept, verify_kept = _direct_load_site(team, keys)
    first = _record(team, keys, [kept])  # OLD retired, record signed by NEW
    monkeypatch.setenv(_KEY_ENV, str(_keyfile(tmp_path, keys, THIRD)))
    rc = main(["--retire-verify-key", NEW, "--key-id", THIRD, "--team-dir", str(team)])
    out = capsys.readouterr().out
    assert rc == 0, out
    assert f"re-signs    : the retirement record of {OLD!r}" in out and "no committed copy to compare" in out
    again = json.loads(kr.record_path(team, OLD).read_text(encoding="utf-8"))
    assert again["signed_by"] == THIRD and again["signature_sha256"] == first["signature_sha256"]
    verify_kept()  # what OLD's record kept still verifies
    with pytest.raises(RuntimeError, match=_RETIRED):
        _direct_load_site(team, keys, key_id=NEW)[1]()


def test_retiring_a_record_signer_refuses_when_the_new_key_cannot_re_sign(tmp_path, keys, monkeypatch, capsys):
    team = _team(tmp_path)
    kept, verify_kept = _direct_load_site(team, keys)
    sibling = _standard(tmp_path, ".github/agents", OLD, NEW)  # holds no THIRD key
    _record(sibling, keys, [kept])
    monkeypatch.setenv(_KEY_ENV, str(tmp_path / "absent.key"))
    assert main(["--retire-verify-key", NEW, "--key-id", THIRD, "--team-dir", str(team)]) == 1
    err = capsys.readouterr().err
    assert ".github/agents" in err and "The key was not read." in err
    verify_kept()  # negative control: nothing changed


@pytest.mark.parametrize("git", [True, False])
def test_a_symlinked_standard_team_dir_refuses_every_verify(git, tmp_path, keys):
    team = _team(tmp_path)
    _, verify = _direct_load_site(team, keys)
    root = tmp_path / "proj"
    if git:
        _git(root, "init", "-q")
    verify()  # negative control: no symlink
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (root / ".github").mkdir()
    (root / ".github" / "agents").symlink_to(elsewhere)
    with pytest.raises(RuntimeError, match=r"\.github"):
        verify()


def test_verify_integrity_warns_when_a_records_own_key_file_is_missing(tmp_path, keys, capsys):
    team = _team(tmp_path)
    _record(team, keys, [])
    main(["--verify-integrity", "--output", str(team)])
    assert "retires nothing" not in capsys.readouterr().out  # negative control
    (team / kr.STORE_REL / f"{OLD}.pub.pem").unlink()
    main(["--verify-integrity", "--output", str(team)])
    assert "retires nothing" in capsys.readouterr().out


# -------------------------------------------------------------------------------------- third review round

def test_the_verb_refuses_when_an_outer_repository_store_would_not_see_the_record(tmp_path, keys, monkeypatch,
                                                                                    capsys):
    outer = _standard(tmp_path, ".claude/agents", OLD, NEW, project="outer")
    _git(tmp_path / "outer", "init", "-q")
    inner = _standard(tmp_path, "sub/.claude/agents", OLD, NEW, project="outer")  # a nested repository's team dir
    (inner / "references" / "build-log.json").write_text(json.dumps({"project_name": "sub"}), encoding="utf-8")
    _git(tmp_path / "outer" / "sub", "init", "-q")
    monkeypatch.setattr(ops, "_confirm", lambda digest, confirm: True)
    monkeypatch.setenv(_KEY_ENV, str(_keyfile(tmp_path, keys, NEW)))
    assert _retire(inner) == 1
    err = capsys.readouterr().err
    assert str(outer) in err and "would not see" in err and "The key was not read." in err
    assert _retire(outer) == 0  # negative control: the outer store's record is seen from the inner one
    with pytest.raises(RuntimeError, match=_RETIRED):
        _direct_load_site(inner, keys)[1]()


def test_a_non_generated_parent_team_sees_the_record(tmp_path, keys, monkeypatch, capsys):
    team = _team(tmp_path)
    root = tmp_path / "proj"
    _git(root, "init", "-q")
    gates = root / "gates"
    (gates / kr.STORE_REL).mkdir(parents=True)
    (gates / "references" / "agent-privilege.json").write_text("{}\n", encoding="utf-8")
    (gates / kr.STORE_REL / f"{OLD}.pub.pem").write_bytes((team / kr.STORE_REL / f"{OLD}.pub.pem").read_bytes())
    (team / "references" / "agent-privilege.json").write_text(json.dumps({"parent_team": "gates"}), encoding="utf-8")
    monkeypatch.setattr(ops, "_confirm", lambda digest, confirm: True)
    monkeypatch.setenv(_KEY_ENV, str(_keyfile(tmp_path, keys, NEW)))
    _, verify_in_gates = _direct_load_site(gates, keys)
    verify_in_gates()  # negative control: before the retirement
    assert _retire(team) == 0, capsys.readouterr().err
    with pytest.raises(RuntimeError, match=_RETIRED):
        verify_in_gates()


def _committed(root: Path) -> None:
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "records")


def test_re_signing_refuses_a_record_widened_since_its_committed_copy(tmp_path, keys, monkeypatch, capsys):
    team = _team(tmp_path)
    monkeypatch.setattr(ops, "_confirm", lambda digest, confirm: True)
    kept, _ = _direct_load_site(team, keys)
    extra, _ = _direct_load_site(team, keys)
    _record(team, keys, [kept])
    _committed(tmp_path / "proj")
    _record(team, keys, [kept, extra])  # widened on disk, re-signed by NEW, not committed
    monkeypatch.setenv(_KEY_ENV, str(_keyfile(tmp_path, keys, THIRD)))
    assert main(["--retire-verify-key", NEW, "--key-id", THIRD, "--team-dir", str(team)]) == 1
    err = capsys.readouterr().err
    assert "committed copy" in err and "The key was not read." in err
    _record(team, keys, [kept])  # negative control: back to the committed snapshot
    assert main(["--retire-verify-key", NEW, "--key-id", THIRD, "--team-dir", str(team)]) == 0
    assert "snapshot unchanged from the committed copy" in capsys.readouterr().out


def test_re_signing_without_a_committed_copy_says_so(tmp_path, keys, monkeypatch, capsys):
    team = _team(tmp_path)
    monkeypatch.setattr(ops, "_confirm", lambda digest, confirm: True)
    kept, _ = _direct_load_site(team, keys)
    _record(team, keys, [kept])
    monkeypatch.setenv(_KEY_ENV, str(_keyfile(tmp_path, keys, THIRD)))
    assert main(["--retire-verify-key", NEW, "--key-id", THIRD, "--team-dir", str(team)]) == 0
    out = capsys.readouterr().out
    assert "no committed copy to compare" in out and "unchanged" not in out


def test_a_failed_write_reports_what_was_written(tmp_path, keys, monkeypatch, capsys):
    from agentteams import atomicio

    team = _team(tmp_path)
    monkeypatch.setattr(ops, "_confirm", lambda digest, confirm: True)
    kept, _ = _direct_load_site(team, keys)
    _record(team, keys, [kept])
    real, calls = atomicio.replace_no_follow, []

    def flaky(path, text):
        calls.append(path)
        if len(calls) == 2:
            raise OSError("disk full")
        real(path, text)

    monkeypatch.setattr(atomicio, "replace_no_follow", flaky)
    monkeypatch.setenv(_KEY_ENV, str(_keyfile(tmp_path, keys, THIRD)))
    assert main(["--retire-verify-key", NEW, "--key-id", THIRD, "--team-dir", str(team)]) == 1
    err = capsys.readouterr().err
    assert "Nothing written" not in err
    assert f"written: {kr.record_path(team, OLD)}" in err and f"not written: {kr.record_path(team, NEW)}" in err


def test_a_record_without_a_binding_is_refused(tmp_path, keys):
    team = _team(tmp_path)
    kept, verify = _direct_load_site(team, keys)
    doc = _record(team, keys, [kept])
    verify()  # negative control: the bound record
    unbound = {k: v for k, v in doc.items() if k != "binding"}
    unbound["signature"] = sl.ed25519_sign(keys[NEW], [kr.PURPOSE, OLD, doc["not_after"], NEW,
                                                       ",".join(doc["signature_sha256"])])
    kr.record_path(team, OLD).write_text(json.dumps(unbound), encoding="utf-8")
    with pytest.raises(RuntimeError, match=_UNTRUSTED):
        verify()


# ------------------------------------------------------------------------------ release gaps (integrated tree)

def _nested_team(tmp_path: Path, keys: dict[str, str], parent: str | None) -> tuple[Path, Path]:
    """``proj/sub/.claude/agents`` (no inner ``.git``) declaring ``parent``; returns (team dir, gates dir)."""
    root = tmp_path / "proj"
    _git(root, "init", "-q")
    team = _standard(tmp_path, "sub/.claude/agents", OLD, NEW)
    src = team / kr.STORE_REL
    shutil.rmtree(root / ".claude")  # the fixture's key source: no generated team dir directly under the root
    if parent is not None:
        (team / "references" / "agent-privilege.json").write_text(json.dumps({"parent_team": parent}),
                                                                  encoding="utf-8")
    gates = root / "gates"
    (gates / kr.STORE_REL).mkdir(parents=True)
    (gates / "references" / "agent-privilege.json").write_text("{}\n", encoding="utf-8")
    (gates / kr.STORE_REL / f"{NEW}.pub.pem").write_bytes((src / f"{NEW}.pub.pem").read_bytes())
    return team, gates


def test_a_non_generated_parent_team_holding_the_key_that_would_not_see_the_record_refuses(tmp_path, keys, monkeypatch,
                                                                                         capsys):
    team, gates = _nested_team(tmp_path, keys, "gates")
    monkeypatch.setattr(ops, "_confirm", lambda digest, confirm: True)
    monkeypatch.setenv(_KEY_ENV, str(_keyfile(tmp_path, keys, NEW)))
    assert _retire(team) == 0, capsys.readouterr().err  # negative control: the parent does not hold the key
    kr.record_path(team, OLD).unlink()
    (gates / kr.STORE_REL / f"{OLD}.pub.pem").write_bytes((team / kr.STORE_REL / f"{OLD}.pub.pem").read_bytes())
    assert _retire(team) == 1
    err = capsys.readouterr().err
    assert str(gates) in err and "would not see" in err and "The key was not read." in err
    assert not kr.record_path(team, OLD).exists()


@pytest.mark.parametrize("case", ["outside-root", "symlink"])
def test_a_parent_team_outside_the_root_or_linked_refuses_cleanly(case, tmp_path, keys, monkeypatch, capsys):
    team, gates = _nested_team(tmp_path, keys, "../outside" if case == "outside-root" else "linked")
    if case == "symlink":
        (tmp_path / "proj" / "linked").symlink_to(gates)
    monkeypatch.setenv(_KEY_ENV, str(tmp_path / "absent.key"))
    assert _retire(team) == 1
    err = capsys.readouterr().err
    assert err.startswith("Error:") and "parent_team" in err and "The key was not read." in err


def _unlistable(directory):
    """Context manager: ``directory`` cannot be listed for the duration (skips when the user can list it anyway)."""
    import contextlib
    import os

    @contextlib.contextmanager
    def cm():
        mode = directory.stat().st_mode & 0o777
        os.chmod(directory, 0)
        try:
            try:
                os.listdir(directory)
            except OSError:
                yield
            else:
                pytest.skip("this user can list a mode-0 directory")
        finally:
            os.chmod(directory, mode)

    return cm()


def test_an_unlistable_sibling_store_refuses_cleanly(tmp_path, keys, monkeypatch, capsys):
    team = _team(tmp_path)
    sibling = _standard(tmp_path, ".github/agents", OLD)
    monkeypatch.setenv(_KEY_ENV, str(tmp_path / "absent.key"))
    with _unlistable(sibling / kr.STORE_REL):
        assert _retire(team) == 1
    err = capsys.readouterr().err
    assert "cannot be listed" in err and "The key was not read." in err


def test_an_unlistable_store_is_an_error_not_an_empty_record_list(tmp_path, keys):
    """``Path.glob`` returns [] for a directory it may not list (3.13+), which read as "no retirement records"."""
    team = _team(tmp_path)
    store = team / kr.STORE_REL
    (store / f"{OLD}{kr.RECORD_SUFFIX}").write_text("{}", encoding="utf-8")
    assert [p.name for p in kr._record_paths(team)] == [f"{OLD}{kr.RECORD_SUFFIX}"]
    with _unlistable(store):
        with pytest.raises(RuntimeError, match="cannot be listed"):
            kr.list_store(store, kr.RECORD_SUFFIX, "verify-key store")


def test_the_user_store_reader_refuses_an_unlistable_directory(tmp_path):
    from agentteams import user_verify_keys as uvk

    directory = tmp_path / "verify-keys"
    directory.mkdir()
    (directory / f"{OLD}{kr.RECORD_SUFFIX}").write_text("{}", encoding="utf-8")
    assert uvk._user_records(directory) == [OLD]
    with _unlistable(directory):
        with pytest.raises(RuntimeError, match="cannot be listed"):
            uvk._user_records(directory)


# -------------------------------------------------------------------------- the reconcile-apply widening gate

def test_reconcile_apply_refuses_a_widening_pass_signed_by_a_retired_key(tmp_path, keys):
    from agentteams import front_matter_reconcile as fmr
    from agentteams import front_matter_widening as fmw
    from agentteams.cli import reconcile_apply_gate as rgate
    from tests._sandbox_gate_helpers import _KEY_ID, _log, _row
    from tests._sandbox_gate_helpers import _team as _gate_team

    disk = "---\nname: o\ndescription: old\ntools: Read\nagents:\n  - a\n---\nbody\n"
    tmpl = "---\nname: o\ndescription: old\ntools: Read\nagents:\n  - a\n  - b\n---\nbody\n"
    token = rgate.grant_token("orchestrator.md", "agents", fmw.value_digest("agents", "\n  - a\n  - b"))
    src = _team(tmp_path) / kr.STORE_REL

    def attempt(where: Path, *, signer: str, listed: bool) -> tuple[int, str]:
        team = _gate_team(where)
        store = team / kr.STORE_REL
        (store / f"{_KEY_ID}.pub.pem").write_bytes((src / f"{OLD}.pub.pem").read_bytes())  # _KEY_ID is the old key
        (store / f"{NEW}.pub.pem").write_bytes((src / f"{NEW}.pub.pem").read_bytes())
        (team / "references" / "build-log.json").write_text(json.dumps({"project_name": "proj"}), encoding="utf-8")
        orch = team / "orchestrator.md"
        orch.write_text(disk, encoding="utf-8")
        key_id, private = (_KEY_ID, keys[OLD]) if signer == OLD else (NEW, keys[NEW])
        row = _row(rgate.ACTION, grants=token, relaxes="") | {"key_id": key_id}
        row["signature"] = sl.ed25519_sign(private, dl._decision_signature_values(row))
        _log(team, row)
        keys[_KEY_ID] = keys[OLD]
        _record(team, keys, [row["signature"]] if listed else [], key_id=_KEY_ID)
        rc = fmr.run_reconcile(types.SimpleNamespace(reconcile_apply=True, dry_run=False),
                               [("orchestrator.md", tmpl)], team)
        return rc, orch.read_text(encoding="utf-8")

    assert attempt(tmp_path / "retired", signer=OLD, listed=False) == (1, disk)
    assert attempt(tmp_path / "listed", signer=OLD, listed=True) == (0, tmpl)  # negative control: in the snapshot
    assert attempt(tmp_path / "new-key", signer=NEW, listed=False) == (0, tmpl)  # negative control: the new key
