"""Key retirement in the user verify-key store (``agentteams/user_verify_keys.py``).

The MCP-direct grant, vulnscan grant, known-finding, publish-grant and escalation-resolution verifiers load their
Ed25519 key from ``~/.config/agentteams/verify-keys/`` through one loader that applies the retirement snapshot rule
by key bytes. Every key here is a throwaway generated under ``tmp_path``; HOME and the store point into it.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("cryptography", reason="the 'signing' extra is not installed")

from cryptography.hazmat.primitives import serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402

from agentteams import mcp_direct_grants as G  # noqa: E402
from agentteams import user_verify_keys as uvk  # noqa: E402
from agentteams.cli import key_retirement as kr  # noqa: E402
from agentteams.cli import signed_ledger as sl  # noqa: E402
from agentteams.proposal_policy import ProposalError  # noqa: E402
from agentteams.vulnscan import escalations, grant  # noqa: E402
from tests._vulnscan_helpers import operator_env  # noqa: E402

OLD, NEW, THIRD, ALIAS = "op-old", "op-new", "op-third", "op-alias"
REPO = Path(__file__).resolve().parents[1]


def _pair() -> tuple[str, bytes]:
    key = Ed25519PrivateKey.generate()
    private = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption()).decode()
    return private, key.public_key().public_bytes(serialization.Encoding.PEM,
                                                  serialization.PublicFormat.SubjectPublicKeyInfo)


def _put(path: Path, data: bytes) -> None:
    path.write_bytes(data)
    os.chmod(path, 0o600)


@pytest.fixture
def world(tmp_path, monkeypatch) -> dict[str, Any]:
    """A user store and a git project (cwd) whose ``.claude/agents`` store holds the same three keys."""
    env = operator_env(tmp_path, monkeypatch)
    vk = tmp_path / "home" / "verify-keys"
    vk.mkdir(mode=0o700)
    os.chmod(vk, 0o700)
    monkeypatch.setattr(G, "VERIFY_KEYS_DIR", str(vk))
    proj = tmp_path / "proj"
    team = proj / ".claude" / "agents"
    (team / kr.STORE_REL).mkdir(parents=True)
    (team / "references" / "build-log.json").write_text(json.dumps({"project_name": "proj"}), encoding="utf-8")
    (team / "references" / "agent-privilege.json").write_text("{}\n", encoding="utf-8")
    (team / "references" / "security-approvers.txt").write_text("security\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=proj, check=True)
    privates, publics = {}, {}
    for key_id in (OLD, NEW, THIRD):
        privates[key_id], publics[key_id] = _pair()
        _put(vk / f"{key_id}.pub.pem", publics[key_id])
        (team / kr.STORE_REL / f"{key_id}.pub.pem").write_bytes(publics[key_id])
    code = tmp_path / "code"
    code.mkdir()
    clean = tmp_path / "clean-gov"   # a governance dir with no retirement records at all
    (clean / "references").mkdir(parents=True)
    (clean / "references" / "security-decisions.log.csv").write_text("date\n")
    monkeypatch.chdir(proj)
    return {**env, "vk": vk, "proj": proj, "team": team, "priv": privates, "pub": publics, "code": code,
            "clean": clean}


def _doc(world, signatures: list[str], *, signer: str = NEW, sign_with: str | None = None, key_id: str = OLD) -> dict:
    doc = {"key_id": key_id, "not_after": "2026-12-01", "signed_by": signer, "binding": kr.binding(world["team"]),
           "signature_sha256": sorted({kr.signature_digest(s) for s in signatures})}
    doc["signature"] = sl.ed25519_sign(world["priv"][sign_with or signer], kr.signed_values(doc))
    return doc


def _user_record(world, signatures: list[str], **kw) -> Path:
    path = world["vk"] / f"{OLD}{kr.RECORD_SUFFIX}"
    _put(path, json.dumps(_doc(world, signatures, **kw)).encode())
    return path


def _team_record(world, signatures: list[str]) -> None:
    kr.record_path(world["team"], OLD).write_text(json.dumps(_doc(world, signatures)), encoding="utf-8")


# ------------------------------------------------------------------------------- the verification paths (sites)


def _mcp_site(world, key_id: str):
    """An MCP direct grant: a signature that passes stops at the (deliberately empty) brief binding instead."""
    rec = {name: "x" for name in G._FIELDS} | {"grant_id": secrets.token_hex(8), "key_id": key_id}
    rec = G.sign_record(rec, world["priv"][key_id] if key_id in world["priv"] else world["priv"][OLD])

    def verify() -> None:
        try:
            G.verify(rec, None, {}, root=world["proj"])
        except ProposalError as exc:
            if "approval 'direct'" in str(exc):
                return   # the signature verified; the binding check came next
            raise
    return rec["signature"], verify


def _grant_site(world, key_id: str, gov: Path | None = None):
    rec = grant.build(ops=["stage-fix"], repo_roots=[str(world["code"])], hosts=[], days=1, max_uses=5,
                      key_id=key_id, governance_dir=str(gov or world["clean"]))
    priv = world["priv"].get(key_id, world["priv"][OLD])
    rec["signature"] = sl.ed25519_sign(priv, grant.signed_values(rec))
    return rec["signature"], lambda: grant.verify(rec)


def _escalation_site(world, key_id: str):
    rec = {"esc_id": "ve-" + secrets.token_hex(8), "evidence": "patched", "key_id": key_id,
           "issued": datetime.now(UTC).isoformat(timespec="seconds")}
    priv = world["priv"].get(key_id, world["priv"][OLD])
    rec["signature"] = sl.ed25519_sign(priv, escalations.resolution_signed_values(rec))
    return rec["signature"], lambda: escalations.verify_resolution(rec)


def _verify_key_site(world, key_id: str):
    """``grant.verify_key`` as ``known.verify`` and ``publish.verify`` call it."""
    values = ["agentteams-test-v1", secrets.token_hex(8)]
    sig = sl.ed25519_sign(world["priv"].get(key_id, world["priv"][OLD]), values)

    def verify() -> None:
        if not sl.ed25519_verify(grant.verify_key(key_id, sig), values, sig):
            raise RuntimeError("signature does not verify")
    return sig, verify


SITES = {"mcp-direct-grant": _mcp_site, "vulnscan-grant": _grant_site, "escalation": _escalation_site,
         "known-publish-verify_key": _verify_key_site}
REFUSED = (ProposalError, grant.GrantError, escalations.EscalationError, RuntimeError, ValueError)

# ------------------------------------------------------------------- a store that can be searched but not listed

def _search_only(directory):
    """Context manager: ``directory``'s files open by name but it cannot be listed (mode 0o300)."""
    import contextlib

    @contextlib.contextmanager
    def cm():
        mode = directory.stat().st_mode & 0o777
        os.chmod(directory, 0o300)
        try:
            try:
                os.listdir(directory)
            except OSError:
                yield
            else:
                pytest.skip("this user can list a search-only directory")
        finally:
            os.chmod(directory, mode)

    return cm()


def test_a_search_only_team_store_refuses_a_retired_key(world):
    """The key file still opens, so before the listing fix the retired key verified as if no record existed."""
    kept, _ = _verify_key_site(world, OLD)
    later, _ = _verify_key_site(world, OLD)
    _team_record(world, [kept])
    with pytest.raises(RuntimeError, match="is retired"):
        kr.assert_signature_permitted(world["team"], OLD, later)
    with _search_only(world["team"] / kr.STORE_REL):
        with pytest.raises(RuntimeError, match="cannot be listed"):
            kr.assert_signature_permitted(world["team"], OLD, later)


@pytest.mark.parametrize("site", ["mcp-direct-grant", "vulnscan-grant", "escalation", "known-publish-verify_key"])
def test_a_search_only_user_store_refuses_a_retired_key(site, world):
    kept, _ = SITES[site](world, OLD)
    _later, verify_later = SITES[site](world, OLD)
    _user_record(world, [kept])
    _team_record(world, [kept])
    with _search_only(world["vk"]):
        with pytest.raises(REFUSED):
            verify_later()




@pytest.mark.parametrize("site", SITES)
def test_a_retired_key_verifies_only_its_snapshot(site, world):
    kept, verify_kept = SITES[site](world, OLD)
    _later, verify_later = SITES[site](world, OLD)
    _user_record(world, [kept])
    _team_record(world, [kept])
    verify_kept()                                          # listed: still verifies
    with pytest.raises(REFUSED, match="is retired"):
        verify_later()                                     # a signature the snapshot does not list
    _sig, verify_new = SITES[site](world, NEW)
    verify_new()                                           # a key no record retires is unaffected


@pytest.mark.parametrize("site", SITES)
def test_without_project_context_the_user_record_alone_retires(site, world, tmp_path, monkeypatch):
    kept, verify_kept = SITES[site](world, OLD)
    _later, verify_later = SITES[site](world, OLD)
    _user_record(world, [kept])
    nowhere = tmp_path / "nowhere"
    nowhere.mkdir()
    monkeypatch.chdir(nowhere)
    if site == "mcp-direct-grant":
        monkeypatch.setitem(world, "proj", None)
    assert uvk.context_team_dirs(None) == []
    verify_kept()
    with pytest.raises(REFUSED, match="is retired"):
        verify_later()


@pytest.mark.parametrize("site", SITES)
def test_a_team_retirement_without_a_user_record_refuses_everything(site, world):
    kept, verify_kept = SITES[site](world, OLD)
    _team_record(world, [kept])
    with pytest.raises(REFUSED, match="user store has no retirement record"):
        verify_kept()


def test_a_forged_grant_naming_a_clean_governance_dir_is_still_refused(world):
    """The governance_dir is signed content: it never decides which retirement records apply."""
    kept, _ = _grant_site(world, OLD)
    _sig, forged = _grant_site(world, OLD, gov=world["clean"])
    _team_record(world, [kept])                            # retired by the cwd project only
    with pytest.raises(grant.GrantError, match="retired"):
        forged()
    _user_record(world, [kept])
    with pytest.raises(grant.GrantError, match="is retired"):
        forged()


@pytest.mark.parametrize("how", ["signed-by-retired-under-new-name", "signed-by-alias-of-retired", "self-named"])
def test_a_user_record_signed_by_the_retired_key_itself_is_rejected(how, world):
    kept, verify_kept = _verify_key_site(world, OLD)
    if how == "signed-by-retired-under-new-name":
        _user_record(world, [kept], signer=NEW, sign_with=OLD)          # claims NEW, signed with OLD
        match = "does not verify"
    elif how == "signed-by-alias-of-retired":
        _put(world["vk"] / f"{ALIAS}.pub.pem", world["pub"][OLD])
        world["priv"][ALIAS] = world["priv"][OLD]
        _user_record(world, [kept], signer=ALIAS)
        match = "same key"
    else:
        path = _user_record(world, [kept])
        doc = json.loads(path.read_text()) | {"signed_by": OLD}
        _put(path, json.dumps(doc).encode())
        match = "different key"
    with pytest.raises(grant.GrantError, match=match):
        verify_kept()                                      # fail-closed: even a listed signature is refused


def test_a_renamed_copy_of_a_retired_key_is_still_retired(world):
    kept_sig_values = ["agentteams-test-v1", "kept"]
    kept = sl.ed25519_sign(world["priv"][OLD], kept_sig_values)
    _user_record(world, [kept])
    _put(world["vk"] / f"{ALIAS}.pub.pem", world["pub"][OLD])
    world["priv"][ALIAS] = world["priv"][OLD]
    assert sl.ed25519_verify(grant.verify_key(ALIAS, kept), kept_sig_values, kept)
    _sig, verify_later = _verify_key_site(world, ALIAS)
    with pytest.raises(grant.GrantError, match="is retired"):
        verify_later()


def test_user_and_team_snapshots_intersect_and_a_disagreement_is_named(world):
    a, verify_a = _verify_key_site(world, OLD)
    b, verify_b = _verify_key_site(world, OLD)
    _user_record(world, [a, b])
    _team_record(world, [a])
    verify_a()
    with pytest.raises(grant.GrantError, match="disagree"):
        verify_b()


@pytest.mark.parametrize("case", ["malformed", "writable", "symlink", "tampered"])
def test_a_bad_user_record_refuses_every_signature(case, world, tmp_path):
    kept, verify_kept = _verify_key_site(world, OLD)
    path = _user_record(world, [kept])
    if case == "malformed":
        _put(path, b'{"key_id": "op-old"}')
    elif case == "writable":
        os.chmod(path, 0o666)
    elif case == "symlink":
        moved = tmp_path / "moved.json"
        path.rename(moved)
        path.symlink_to(moved)
    else:
        doc = json.loads(path.read_text())
        doc["signature_sha256"] = sorted(doc["signature_sha256"] + ["0" * 64])
        _put(path, json.dumps(doc).encode())
    with pytest.raises(grant.GrantError, match="cannot be trusted"):
        verify_kept()
    _sig, verify_new = _verify_key_site(world, NEW)
    verify_new()


def test_store_custody_is_kept(world):
    _sig, verify = _verify_key_site(world, NEW)
    os.chmod(world["vk"], 0o770)
    try:
        with pytest.raises(grant.GrantError, match="group/world-writable"):
            verify()
    finally:
        os.chmod(world["vk"], 0o700)
    os.chmod(world["vk"] / f"{NEW}.pub.pem", 0o666)
    with pytest.raises(grant.GrantError, match="writable"):
        verify()


# ---------------------------------------------------------------------------------------------------- the verb


def test_the_verb_writes_the_user_record_and_a_rerun_migrates_without_signing(world, monkeypatch, capsys):
    from agentteams.cli.app import main

    argv = _verb_env(world, monkeypatch)
    keyfile = world["tmp"] / "new.key"
    assert main(argv) == 0, capsys.readouterr().err
    user = world["vk"] / f"{OLD}{kr.RECORD_SUFFIX}"
    team_doc = json.loads(kr.record_path(world["team"], OLD).read_text())
    assert json.loads(user.read_text()) == team_doc and user.stat().st_mode & 0o777 == 0o600
    _sig, verify_later = _verify_key_site(world, OLD)
    with pytest.raises(grant.GrantError, match="is retired"):
        verify_later()
    user.unlink()
    monkeypatch.delenv("AGENTTEAMS_DECISION_ED25519_KEYFILE")      # migration reads no key
    keyfile.unlink()
    assert main(argv) == 0, capsys.readouterr().err
    assert "nothing was signed" in capsys.readouterr().out
    assert json.loads(user.read_text()) == team_doc


def _verb_env(world, monkeypatch) -> list[str]:
    from agentteams.cli import dev_merge
    from agentteams.cli import operator_signing as ops

    monkeypatch.setattr(dev_merge, "agent_session", lambda: None)
    monkeypatch.setattr(ops, "presign_integrity_check", lambda: True)
    monkeypatch.setattr(ops, "_location_gate", lambda roots, allow: False)
    monkeypatch.setattr(ops, "_confirm", lambda digest, confirm: True)
    keyfile = world["tmp"] / "new.key"
    _put(keyfile, world["priv"][NEW].encode())
    monkeypatch.setenv("AGENTTEAMS_DECISION_ED25519_KEYFILE", str(keyfile))
    return ["--retire-verify-key", OLD, "--key-id", NEW, "--team-dir", str(world["team"])]


def test_records_the_verb_re_signs_reach_the_user_store(world, monkeypatch, capsys):
    from agentteams.cli.app import main
    from agentteams.cli.key_retirement_verb import copy_to_user_store

    kept, verify_kept = _verify_key_site(world, THIRD)
    _later, verify_later = _verify_key_site(world, THIRD)
    third = _doc(world, [kept], signer=OLD, key_id=THIRD)             # OLD retired THIRD earlier
    kr.record_path(world["team"], THIRD).write_text(json.dumps(third), encoding="utf-8")
    copy_to_user_store(third, kr.material(world["team"] / kr.STORE_REL / f"{THIRD}.pub.pem"))
    verify_kept()
    assert main(_verb_env(world, monkeypatch)) == 0, capsys.readouterr().err
    team_third = json.loads(kr.record_path(world["team"], THIRD).read_text())
    assert team_third["signed_by"] == NEW
    assert json.loads((world["vk"] / f"{THIRD}{kr.RECORD_SUFFIX}").read_text()) == team_third
    verify_kept()                                          # still verifies: the user copy is NEW-signed, OLD retired
    with pytest.raises(grant.GrantError, match="is retired"):
        verify_later()


def test_an_orphaned_user_record_fails_closed(world):
    kept, _ = _verify_key_site(world, OLD)
    _user_record(world, [kept])
    _put(world["vk"] / f"{ALIAS}.pub.pem", world["pub"][OLD])
    world["priv"][ALIAS] = world["priv"][OLD]
    _sig, verify_alias = _verify_key_site(world, ALIAS)
    with pytest.raises(grant.GrantError, match="is retired"):
        verify_alias()
    (world["vk"] / f"{OLD}.pub.pem").unlink()              # the operator deletes OLD.pub.pem, keeps the alias
    with pytest.raises(grant.GrantError, match="orphaned"):
        verify_alias()
    _sig, verify_new = _verify_key_site(world, NEW)
    with pytest.raises(grant.GrantError, match="orphaned"):
        verify_new()


@pytest.mark.parametrize("source", ["config-repo_roots", "registry"])
def test_outside_any_repository_the_enrolled_roots_still_apply(source, world, tmp_path, monkeypatch):
    """R1: launchd/cron runs vulnscan outside every repository; the operator's enrolled roots give the context."""
    kept, verify_kept = _verify_key_site(world, OLD)
    _team_record(world, [kept])                            # retired only in a team store of the enrolled project
    nowhere = tmp_path / "nowhere"
    nowhere.mkdir()
    monkeypatch.chdir(nowhere)
    verify_kept()                                          # control: no context at all, so only user records apply
    cfg_dir = Path(os.environ["AGENTTEAMS_VULNSCAN_CONFIG_DIR"])
    cfg_dir.mkdir(parents=True, exist_ok=True)
    if source == "config-repo_roots":
        (cfg_dir / "vulnscan.json").write_text(json.dumps({"repo_roots": [str(world["proj"])]}), encoding="utf-8")
    else:
        from agentteams.vulnscan import registry
        path = registry.registry_path()
        path.write_text(json.dumps({"projects": [{
            "identity": "local:proj", "fix_checkout": str(world["proj"]), "checkouts": [str(world["proj"])],
            "level": registry.LEVELS[0], "owner": "me", "enrolled": "2026-12-01T00:00:00+00:00", "brief": None}]}),
            encoding="utf-8")
        os.chmod(path, 0o600)
    assert world["proj"].absolute() in grant.operator_project_roots()
    for site in (_grant_site, _escalation_site, _verify_key_site):
        _sig, verify = site(world, OLD)
        with pytest.raises(REFUSED, match="user store has no retirement record"):
            verify()


# -------------------------------------------------------------------------------------- the one-loader grep test

#: Modules that may name the user verify-key store, and why none of them loads a key from it to verify.
_ALLOWED = {
    "agentteams/user_verify_keys.py": "the one loader",
    "agentteams/mcp_direct_grants.py": "defines VERIFY_KEYS_DIR; loads through user_verify_keys",
    "agentteams/cli/key_retirement.py": "docstring",
    "agentteams/cli/key_retirement_verb.py": "help text; writes records through user_verify_keys",
    "agentteams/cli/parser.py": "help text",
    "agentteams/cli/signed_ledger.py": "HMAC fingerprint files (*.fp), not Ed25519 keys",
    "agentteams/frameworks/_sandbox_emit.py": "sandbox rules",
    "agentteams/frameworks/_signing_key_paths.py": "defines the path",
    "agentteams/frameworks/_write_roots.py": "comment",
}
#: The modules that define or re-export the store constant (and nothing else may import it).
_DEFINERS = {"agentteams/frameworks/_signing_key_paths.py", "agentteams/frameworks/_sandbox_emit.py",
             "agentteams/mcp_direct_grants.py", "agentteams/user_verify_keys.py"}
_STORE_RE = re.compile(r"VERIFY_KEYS_DIR|(?<!authorized-)verify-keys")
_CONST_RE = re.compile(r"\b(?:OPERATOR_)?VERIFY_KEYS_DIR\b")
_VERIFY_CALL_RE = re.compile(r"\b(?:ed25519_verify|verify_by_scheme)\(")
_TEAM_KEY_RE = re.compile(r"_load_verify_key|_public_key\(|public_pem\b|verify_key\(")


def _modules():
    for path in sorted((REPO / "agentteams").rglob("*.py")):
        yield path.relative_to(REPO).as_posix(), path.read_text(encoding="utf-8")


def test_only_the_loader_reads_the_user_verify_key_store():
    offenders = [rel for rel, text in _modules() if _STORE_RE.search(text) and rel not in _ALLOWED]
    assert offenders == [], f"modules naming the user verify-key store outside user_verify_keys: {offenders}"


def test_no_module_reaches_the_store_except_through_the_loader():
    for rel, text in _modules():
        if rel == "agentteams/user_verify_keys.py":
            continue
        assert not re.search(r"\b(?:user_verify_keys|uvk)\.store_dir\(|"
                             r"from agentteams\.user_verify_keys import[^\n]*\bstore_dir\b", text), \
            f"{rel} calls user_verify_keys.store_dir()"
        if rel not in _DEFINERS:   # in code, not in comments or docstring prose (``backquoted``)
            code = [ln.split("#")[0] for ln in text.splitlines()]
            hits = [ln for ln in code if _CONST_RE.search(ln) and "``" not in ln]
            assert not hits, f"{rel} imports or names the store constant: {hits}"
        if _STORE_RE.search(text):   # names the store: may not build a key path on the same line
            bad = [ln for ln in text.splitlines() if _STORE_RE.search(ln) and ".pub.pem" in ln
                   and "authorized-verify-keys" not in ln and not ln.lstrip().startswith(("#", '"', "'", "<"))]
            assert not [b for b in bad if "/" in b and "{" in b], f"{rel} builds a user-store key path: {bad}"


def test_allowlisted_modules_verify_only_with_team_store_or_loader_keys():
    for rel in sorted(set(_ALLOWED) - {"agentteams/user_verify_keys.py", "agentteams/cli/signed_ledger.py"}):
        lines = (REPO / rel).read_text(encoding="utf-8").splitlines()
        for n, line in enumerate(lines):
            if _VERIFY_CALL_RE.search(line) and not line.lstrip().startswith(("def ", "#", "from ", "import ")):
                window = " ".join(lines[max(0, n - 3): n + 2])
                assert _TEAM_KEY_RE.search(window), f"{rel}:{n + 1} verifies with a key of unknown origin"
        text = "\n".join(lines)
        for m in re.finditer(r"public_pem\s*=\s*(.+)", text):
            assert "_load_verify_key" in m.group(1) or "_public_key(" in m.group(1), f"{rel}: public_pem = {m.group(1)}"
    for rel in ("agentteams/vulnscan/grant.py", "agentteams/vulnscan/known.py", "agentteams/vulnscan/publish.py",
                "agentteams/vulnscan/escalations.py", "agentteams/mcp_direct_grants.py",
                "agentteams/cli/mcp_grant_commands.py"):
        assert '.pub.pem"' not in (REPO / rel).read_text(encoding="utf-8"), f"{rel} builds a key path itself"
