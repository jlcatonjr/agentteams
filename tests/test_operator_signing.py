"""Operator signing path (``--sign-decision`` / ``--sign-grant`` / ``--issue-grant``).

**T1 — characterization (pin-signing-cli-modules).** Every case below drives the real CLI
(``agentteams.cli.app.main``) and compares the exit code plus the *complete* stdout and stderr,
normalised only for the temp dir, the random grant id and the HOME path. The expectations were
recorded against the pre-extraction runners (main @ 4efabf3) and are the byte-identity proof
that moving the key handling, payload construction, display, refusals, signing and append into
the integrity-pinned ``agentteams/cli/operator_signing.py`` changed no operator-visible output.
Any later change to an expectation is a deliberate, reviewed output change — never a fixup.

The four error-ORDER cases (@adversarial, binding revisions) pin precedence, not just messages:
a bad framework with the env var unset (the env error wins), a bad framework with a non-integer
``max_uses`` (the framework error wins), ``max_uses: null``, and the ``--issue-grant`` write
refusal.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("cryptography", reason="the 'signing' extra is not installed")

from cryptography.hazmat.primitives import serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402

from agentteams.cli import grants  # noqa: E402
from agentteams.cli.app import main  # noqa: E402

pytestmark = [*globals().get("pytestmark", []), pytest.mark.usefixtures("signing_preapproved")] if isinstance(globals().get("pytestmark", []), list) else [globals()["pytestmark"], pytest.mark.usefixtures("signing_preapproved")]

_KEY_ENV = "AGENTTEAMS_DECISION_ED25519_KEYFILE"
_KEY_ID = "op-1"
_FAR = "2099-01-01T00:00:00Z"


def _pem_pair() -> tuple[bytes, bytes]:
    priv = Ed25519PrivateKey.generate()
    return (
        priv.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                           serialization.NoEncryption()),
        priv.public_key().public_bytes(serialization.Encoding.PEM,
                                       serialization.PublicFormat.SubjectPublicKeyInfo),
    )


_PRIV, _PUB = _pem_pair()
_OTHER_PRIV, _OTHER_PUB = _pem_pair()


def _keyfile(tmp: Path) -> Path:
    path = tmp / "op.key"
    path.write_bytes(_PRIV)
    path.chmod(0o600)
    return path


def _team(tmp: Path, *, pub: bytes = _PUB, roster: bool = True) -> Path:
    team = tmp / "team"
    store = team / "references" / "authorized-verify-keys"
    store.mkdir(parents=True, exist_ok=True)
    (team / "references" / "agent-privilege.json").write_text("{}\n", encoding="utf-8")
    (store / f"{_KEY_ID}.pub.pem").write_bytes(pub)
    if roster:
        # alice approves grants; security authors the decision specs (--sign-decision checks the roster, bl48-32)
        (team / "references" / "security-approvers.txt").write_text("alice\nsecurity\n", encoding="utf-8")
    return team


def _write(tmp: Path, name: str, payload: object) -> Path:
    path = tmp / name
    path.write_text(payload if isinstance(payload, str) else json.dumps(payload), encoding="utf-8")
    return path


def _decision(**over: object) -> dict:
    spec = {
        "date": "2026-09-30", "action_reviewed": "grant-cross-repo-write", "verdict": "PASS",
        "effect_grants": "write:cross-repo", "derives_from": "approved-cleanup",
        "key_id": _KEY_ID, "author": "security",
    }
    spec.update(over)
    return {k: v for k, v in spec.items() if v is not None}


def _grant(**over: object) -> dict:
    spec = {
        "issuer_team": "team-b", "holder_team": "team-a", "target_path": "/abs/b/shared",
        "permitted_ops": "write", "expires_at": _FAR, "max_uses": 1, "approver": "alice",
        "ticket_id": "T-1", "reason_code": "collab", "key_id": _KEY_ID,
    }
    spec.update(over)
    return spec


# --------------------------------------------------------------------------------------------
# Case builders: each prepares tmp state + env and returns the argv.
# --------------------------------------------------------------------------------------------

def _sd(tmp: Path, mp: pytest.MonkeyPatch, *, spec: object = None, team: Path | None = None,
        key: bool = True) -> list[str]:
    if key:
        mp.setenv(_KEY_ENV, str(_keyfile(tmp)))
    else:
        mp.delenv(_KEY_ENV, raising=False)
    out = team if team is not None else _team(tmp)
    return ["--sign-decision", str(_write(tmp, "spec.json", _decision() if spec is None else spec)),
            "--output", str(out)]


def _sg(tmp: Path, mp: pytest.MonkeyPatch, *, spec: object = None, key: bool = True,
        framework: str = "claude", roster: bool = True) -> list[str]:
    if key:
        mp.setenv(_KEY_ENV, str(_keyfile(tmp)))
    else:
        mp.delenv(_KEY_ENV, raising=False)
    team = _team(tmp, roster=roster)
    return ["--sign-grant", str(_write(tmp, "grant.json", _grant() if spec is None else spec)),
            "--framework", framework, "--output", str(team)]


def _ig(tmp: Path, mp: pytest.MonkeyPatch, *, spec: object) -> list[str]:
    mp.setenv(grants.GRANT_KEY_ENV, "hmac-test-key-0123456789abcdef01")
    team = _team(tmp)
    return ["--issue-grant", str(_write(tmp, "grant.json", spec)),
            "--framework", "claude", "--output", str(team)]


def _missing_key(tmp: Path, mp: pytest.MonkeyPatch, flag: str) -> list[str]:
    argv = _sd(tmp, mp) if flag == "decision" else _sg(tmp, mp)
    mp.setenv(_KEY_ENV, str(tmp / "absent.key"))
    return argv


def _not_a_team(tmp: Path, mp: pytest.MonkeyPatch) -> list[str]:
    proj = tmp / "proj"
    proj.mkdir()
    return _sd(tmp, mp, team=proj)


def _mismatch(tmp: Path, mp: pytest.MonkeyPatch) -> list[str]:
    return _sd(tmp, mp, team=_team(tmp, pub=_OTHER_PUB))


CASES = {
    # --sign-decision
    "decision-success": lambda t, m: _sd(t, m),
    "decision-env-unset": lambda t, m: _sd(t, m, key=False),
    "decision-unreadable-key": lambda t, m: _missing_key(t, m, "decision"),
    "decision-not-a-team-dir": _not_a_team,
    "decision-malformed-spec": lambda t, m: _sd(t, m, spec="{not json"),
    "decision-no-action-reviewed": lambda t, m: _sd(t, m, spec={"verdict": "PASS"}),
    "decision-non-eligible": lambda t, m: _sd(t, m, spec=_decision(
        action_reviewed="grant-verify-key", effect_grants=None, derives_from=None,
        effect_targets="references/authorized-verify-keys/x.pub.pem")),
    "decision-classifier-error": lambda t, m: _sd(t, m, spec=_decision(
        effect_class="non-relaxing")),
    "decision-grant-purpose": lambda t, m: _sd(t, m, spec=_decision(
        date="agentteams-grant-v1")),
    "decision-verify-mismatch": _mismatch,
    # --sign-grant
    "grant-success": lambda t, m: _sg(t, m),
    "grant-env-unset": lambda t, m: _sg(t, m, key=False),
    "grant-missing-key-id": lambda t, m: _sg(t, m, spec={
        k: v for k, v in _grant().items() if k != "key_id"}),
    "grant-unreadable-key": lambda t, m: _missing_key(t, m, "grant"),
    "grant-bad-framework": lambda t, m: _sg(t, m, framework="canonical"),
    "grant-missing-roster": lambda t, m: _sg(t, m, roster=False),
    "grant-malformed-spec": lambda t, m: _sg(t, m, spec={"issuer_team": "x"}),
    # error ORDER (binding revisions, @adversarial)
    "grant-bad-framework-env-unset": lambda t, m: _sg(t, m, framework="canonical", key=False),
    "grant-bad-framework-bad-max-uses": lambda t, m: _sg(
        t, m, framework="canonical", spec=_grant(max_uses="lots")),
    # --issue-grant
    "issue-success": lambda t, m: _ig(t, m, spec=_grant(permitted_ops="read")),
    "issue-write-refusal": lambda t, m: _ig(t, m, spec=_grant()),
}

# --------------------------------------------------------------------------------------------
# The pre-sign self-check reads the running package's source root (manifest, git HEAD, latest
# tag). To keep the characterization deterministic regardless of the developer's checkout state,
# every test here points it at a HERMETIC source root: a temp git repo holding a copy of the
# pinned modules, a manifest written from those copies, one commit and one release tag.
# --------------------------------------------------------------------------------------------

REPO = Path(__file__).resolve().parents[1]
_GIT_ID = ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false",
           "-c", "tag.gpgsign=false", "-c", "core.hooksPath=/dev/null"]


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", *_GIT_ID, "-C", str(root), *args], check=True, capture_output=True)


def _hermetic_src(tmp: Path, *, git: bool = True, manifest: bool = True) -> Path:
    from agentteams import integrity

    root = tmp / "src"
    for rel in integrity.ENFORCEMENT_MODULES:
        if rel in integrity.INSTALLED_COPIES or not (REPO / rel).is_file():
            continue
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(REPO / rel, root / rel)
    if manifest:
        integrity.write_manifest(root)
    if git:
        _git(root, "init", "-q")
        _git(root, "add", "-A")
        _git(root, "commit", "-q", "-m", "release")
        _git(root, "tag", "v0.0.1")
    return root


@pytest.fixture(autouse=True)
def _pin_source_root(tmp_path, monkeypatch):
    from agentteams.cli import operator_signing

    src = _hermetic_src(tmp_path)
    monkeypatch.setattr(operator_signing, "_source_root", lambda: src)
    return src


_HOME_RE = re.escape(os.path.expanduser("~"))


def _norm(text: str, tmp: Path) -> str:
    text = text.replace(str(tmp.resolve()), "<TMP>").replace(str(tmp), "<TMP>")
    text = re.sub(r"grant-[0-9a-f]{16}", "grant-<ID>", text)
    text = re.sub(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?\+00:00", "<TS>", text)
    text = re.sub(r"\b[0-9a-f]{64}\b", "<DIGEST>", text)
    return re.sub(_HOME_RE, "<HOME>", text)


def _invoke(argv: list[str]) -> int:
    """Run ``argv`` through the CLI; ``canonical`` is driven at the runner (see below)."""
    if "canonical" not in argv:
        return main(argv)
    # The parser refuses --framework canonical/generic for every non-interop/bridge verb, so the
    # runner's own ValueError branch is only reachable below the parser (an edited parser, a
    # programmatic caller). It is still part of the precedence contract, so pin it there.
    from agentteams.cli.commands import _run_sign_grant

    flags = dict(zip(argv[::2], argv[1::2]))
    return _run_sign_grant(argparse.Namespace(
        sign_grant=flags["--sign-grant"], framework=flags["--framework"],
        output=flags["--output"], project=None))


def _run(name: str, tmp: Path, mp: pytest.MonkeyPatch, capsys) -> tuple[int, str, str]:
    mp.setattr(operator_signing, "_key_dir", lambda: tmp / "operator-home" / ".config" / "agentteams" / "keys")
    argv = CASES[name](tmp, mp)
    capsys.readouterr()
    rc = _invoke(argv)
    cap = capsys.readouterr()
    return rc, _norm(cap.out, tmp), _norm(cap.err, tmp)


_KEY_WARN = ("Warning: <TMP>/op.key is outside ~/.config/agentteams/keys: no emitted sandbox "
             "read-denies it, so a sandboxed agent may be able to read it.\n")
_DISPLAY = (
    "About to sign a constraint-relaxing security decision:\n"
    "  action_reviewed : grant-cross-repo-write\n"
    "  verdict         : PASS\n"
    "  author (bound)  : security\n"
    "  derived class   : relaxing\n"
    "  needs operator  : True\n"
    "  grants          : ['write:cross-repo']\n"
    "  write targets   : []\n"
    "  relaxes         : []\n"
    "  destructive/xrepo/bulk: False/False/False\n"
    "  derives_from    : approved-cleanup\n"
    "  key_id          : op-1\n"
)
_NOT_SET = ("Error: AGENTTEAMS_DECISION_ED25519_KEYFILE is not set — it must name the operator "
            "private key file (never an agent env). Refusing to sign (fail-closed).\n")
_ISSUED = ("Issued capability grant grant-<ID> ({scheme}): team-b → team-a may {ops} "
           "/abs/b/shared (expires 2099-01-01T00:00:00Z, max_uses 1)\n"
           "  appended to <TMP>/team/references/capability-grants.log.csv\n"
           "  verified against team dir <TMP>/team\n")

# Commit 2 (pre-sign self-check) — the ONLY output change: every case that gets past the env
# check now prints the C5 checkout warning plus the trusted-install line (the hermetic source root
# is a clean git repo matching its manifest, HEAD and its tag, so no refusal or drift warning).
def operator_signing_hint() -> str:
    from agentteams.cli.operator_signing import _TRUSTED_INSTALL_HINT

    return _TRUSTED_INSTALL_HINT


_PRESIGN = (
    "Warning: signing with the agentteams package at <TMP>/src/agentteams, which is inside a git "
    "work tree or under the current directory: code an agent may be able to edit.\n"
    "Warning: the integrity check catches in-place edits to the signing code, not unpinned code "
    "running in this same process (the CLI dispatch chain, .pth files); the confirm gate binds "
    "the payload, not the code showing it. To rule that out, "
    + operator_signing_hint() + ".\n"
)

EXPECTED: dict[str, tuple[int, str, str]] = {  # regenerated for #9/#10 (2026-09-30)
    'decision-classifier-error': (1, '',
        "Error: inconsistent effect declaration: row declares effect_class='non-relaxing' but its derived effect is 'relaxing': the relaxing class is derived from effect, never self-declared, and a disagreement is refused (fail-closed). Correct the declaration or the effect fields.\n"),
    'decision-env-unset': (1, '',
        'Warning: signing with the agentteams package at <TMP>/src/agentteams, which is inside a git work tree or under the current directory: code an agent may be able to edit.\nWarning: the integrity check catches in-place edits to the signing code, not unpinned code running in this same process (the CLI dispatch chain, .pth files); the confirm gate binds the payload, not the code showing it. To rule that out, sign from a verified install outside every agent write root (clone a signed release tag, verify it, pipx install from the clone: SECURITY.md "Signing from a trusted install") and run --verify-integrity first.\nError: AGENTTEAMS_DECISION_ED25519_KEYFILE is not set, and there is no key for key_id \'op-1\' at <TMP>/operator-home/.config/agentteams/keys/decision-signing-op-1.pem — it must name the operator private key file (never an agent env). Refusing to sign (fail-closed).\n'),
    'decision-grant-purpose': (1, '',
        "Error: refusing to sign — this decision's payload begins with the capability-grant purpose tag (use --sign-grant for grants).\n"),
    'decision-malformed-spec': (1, '',
        'Error: cannot read --sign-decision spec: Expecting property name enclosed in double quotes: line 1 column 2 (char 1)\n'),
    'decision-no-action-reviewed': (1, '',
        'Error: spec must be a JSON object with a non-empty action_reviewed\n'),
    'decision-non-eligible': (1, '',
        "Error: this decision is categorically NON-ELIGIBLE: it authorizes a write to governance/trust root 'references/authorized-verify-keys/x.pub.pem'.\n"),
    'decision-not-a-team-dir': (1, '',
        "Error: <TMP>/proj is not an agentteams team dir (no references/agent-privilege.json or references/build-log.json). The gate reads the decisions log and the verify-key store relative to the team dir; pass --output <project>/.claude/agents (or the team's agents dir). Refusing to sign (fail-closed).\n"),
    'decision-success': (0, 'About to sign a constraint-relaxing security decision:\n  action_reviewed : grant-cross-repo-write\n  verdict         : PASS\n  author (bound)  : security\n  derived class   : relaxing\n  needs operator  : True\n  grants          : [\'write:cross-repo\']\n  write targets   : []\n  relaxes         : []\n  destructive/xrepo/bulk: False/False/False\n  derives_from    : approved-cleanup\n  key_id          : op-1\n  team dir        : <TMP>/team\n  signature values: ["2026-09-30", "grant-cross-repo-write", "PASS", "", "security", "", "derives_from=approved-cleanup", "sig_scheme=ed25519", "key_id=op-1", "effect_grants=write:cross-repo", "text_digest=sha256:<DIGEST>"]\n\nSigned decision appended to <TMP>/team/references/security-decisions.log.csv\n',
        'Warning: signing with the agentteams package at <TMP>/src/agentteams, which is inside a git work tree or under the current directory: code an agent may be able to edit.\nWarning: the integrity check catches in-place edits to the signing code, not unpinned code running in this same process (the CLI dispatch chain, .pth files); the confirm gate binds the payload, not the code showing it. To rule that out, sign from a verified install outside every agent write root (clone a signed release tag, verify it, pipx install from the clone: SECURITY.md "Signing from a trusted install") and run --verify-integrity first.\nWarning: <TMP>/op.key is outside ~/.config/agentteams/keys: no emitted sandbox read-denies it, so a sandboxed agent may be able to read it.\n'),
    'decision-unreadable-key': (1, '',
        'Warning: signing with the agentteams package at <TMP>/src/agentteams, which is inside a git work tree or under the current directory: code an agent may be able to edit.\nWarning: the integrity check catches in-place edits to the signing code, not unpinned code running in this same process (the CLI dispatch chain, .pth files); the confirm gate binds the payload, not the code showing it. To rule that out, sign from a verified install outside every agent write root (clone a signed release tag, verify it, pipx install from the clone: SECURITY.md "Signing from a trusted install") and run --verify-integrity first.\nError: cannot read operator private key file: \'<TMP>/absent.key\' does not exist or is not a file. Refusing to sign (fail-closed).\n'),
    'decision-verify-mismatch': (1, 'About to sign a constraint-relaxing security decision:\n  action_reviewed : grant-cross-repo-write\n  verdict         : PASS\n  author (bound)  : security\n  derived class   : relaxing\n  needs operator  : True\n  grants          : [\'write:cross-repo\']\n  write targets   : []\n  relaxes         : []\n  destructive/xrepo/bulk: False/False/False\n  derives_from    : approved-cleanup\n  key_id          : op-1\n  team dir        : <TMP>/team\n  signature values: ["2026-09-30", "grant-cross-repo-write", "PASS", "", "security", "", "derives_from=approved-cleanup", "sig_scheme=ed25519", "key_id=op-1", "effect_grants=write:cross-repo", "text_digest=sha256:<DIGEST>"]\n',
        'Warning: signing with the agentteams package at <TMP>/src/agentteams, which is inside a git work tree or under the current directory: code an agent may be able to edit.\nWarning: the integrity check catches in-place edits to the signing code, not unpinned code running in this same process (the CLI dispatch chain, .pth files); the confirm gate binds the payload, not the code showing it. To rule that out, sign from a verified install outside every agent write root (clone a signed release tag, verify it, pipx install from the clone: SECURITY.md "Signing from a trusted install") and run --verify-integrity first.\nWarning: <TMP>/op.key is outside ~/.config/agentteams/keys: no emitted sandbox read-denies it, so a sandboxed agent may be able to read it.\nError: the signature does not verify against references/authorized-verify-keys/op-1.pub.pem in <TMP>/team (a private/public key mismatch, or the public key was provisioned into another team dir). Nothing appended.\n'),
    'grant-bad-framework': (1, '',
        'Warning: signing with the agentteams package at <TMP>/src/agentteams, which is inside a git work tree or under the current directory: code an agent may be able to edit.\nWarning: the integrity check catches in-place edits to the signing code, not unpinned code running in this same process (the CLI dispatch chain, .pth files); the confirm gate binds the payload, not the code showing it. To rule that out, sign from a verified install outside every agent write root (clone a signed release tag, verify it, pipx install from the clone: SECURITY.md "Signing from a trusted install") and run --verify-integrity first.\nWarning: <TMP>/op.key is outside ~/.config/agentteams/keys: no emitted sandbox read-denies it, so a sandboxed agent may be able to read it.\nError: --framework \'canonical\' has no team directory for grants\n'),
    'grant-bad-framework-bad-max-uses': (1, '',
        'Warning: signing with the agentteams package at <TMP>/src/agentteams, which is inside a git work tree or under the current directory: code an agent may be able to edit.\nWarning: the integrity check catches in-place edits to the signing code, not unpinned code running in this same process (the CLI dispatch chain, .pth files); the confirm gate binds the payload, not the code showing it. To rule that out, sign from a verified install outside every agent write root (clone a signed release tag, verify it, pipx install from the clone: SECURITY.md "Signing from a trusted install") and run --verify-integrity first.\nWarning: <TMP>/op.key is outside ~/.config/agentteams/keys: no emitted sandbox read-denies it, so a sandboxed agent may be able to read it.\nError: --framework \'canonical\' has no team directory for grants\n'),
    'grant-bad-framework-env-unset': (1, '',
        'Warning: signing with the agentteams package at <TMP>/src/agentteams, which is inside a git work tree or under the current directory: code an agent may be able to edit.\nWarning: the integrity check catches in-place edits to the signing code, not unpinned code running in this same process (the CLI dispatch chain, .pth files); the confirm gate binds the payload, not the code showing it. To rule that out, sign from a verified install outside every agent write root (clone a signed release tag, verify it, pipx install from the clone: SECURITY.md "Signing from a trusted install") and run --verify-integrity first.\nError: AGENTTEAMS_DECISION_ED25519_KEYFILE is not set, and there is no key for key_id \'op-1\' at <TMP>/operator-home/.config/agentteams/keys/decision-signing-op-1.pem — it must name the operator private key file (never an agent env). Refusing to sign (fail-closed).\n'),
    'grant-env-unset': (1, '',
        'Warning: signing with the agentteams package at <TMP>/src/agentteams, which is inside a git work tree or under the current directory: code an agent may be able to edit.\nWarning: the integrity check catches in-place edits to the signing code, not unpinned code running in this same process (the CLI dispatch chain, .pth files); the confirm gate binds the payload, not the code showing it. To rule that out, sign from a verified install outside every agent write root (clone a signed release tag, verify it, pipx install from the clone: SECURITY.md "Signing from a trusted install") and run --verify-integrity first.\nError: AGENTTEAMS_DECISION_ED25519_KEYFILE is not set, and there is no key for key_id \'op-1\' at <TMP>/operator-home/.config/agentteams/keys/decision-signing-op-1.pem — it must name the operator private key file (never an agent env). Refusing to sign (fail-closed).\n'),
    'grant-malformed-spec': (1, '',
        'Error: grant spec missing required field(s): holder_team, target_path, permitted_ops, expires_at, max_uses, approver, ticket_id, reason_code\n'),
    'grant-missing-key-id': (1, '',
        "Error: --sign-grant spec must name a key_id (the verify key's file stem)\n"),
    'grant-missing-roster': (1, "About to sign a capability grant (widens the holder's sandbox allowWrite):\n  issuer_team     : 'team-b'\n  holder_team     : 'team-a'\n  target_path     : '/abs/b/shared'\n  permitted_ops   : 'write'\n  expires_at      : '2099-01-01T00:00:00Z'\n  max_uses        : 1\n  approver        : 'alice'\n  ticket_id       : 'T-1'\n  reason_code     : 'collab'\n  issuer_root     : ''\n  grant_id        : 'grant-<ID>'\n  timestamp       : '<TS>'\n  key_id          : 'op-1'\n  ledger root     : <TMP>/team\n  team dir        : <TMP>/team\n",
        'Warning: signing with the agentteams package at <TMP>/src/agentteams, which is inside a git work tree or under the current directory: code an agent may be able to edit.\nWarning: the integrity check catches in-place edits to the signing code, not unpinned code running in this same process (the CLI dispatch chain, .pth files); the confirm gate binds the payload, not the code showing it. To rule that out, sign from a verified install outside every agent write root (clone a signed release tag, verify it, pipx install from the clone: SECURITY.md "Signing from a trusted install") and run --verify-integrity first.\nWarning: <TMP>/op.key is outside ~/.config/agentteams/keys: no emitted sandbox read-denies it, so a sandboxed agent may be able to read it.\nError: cross-workspace grant authorization requires an explicit approver roster; references/security-approvers.txt is absent or names no approver (refusing the built-in security/@security self-clear fallback — add at least one approver to the roster before issuing or honouring a grant)\n'),
    'grant-success': (0, "About to sign a capability grant (widens the holder's sandbox allowWrite):\n  issuer_team     : 'team-b'\n  holder_team     : 'team-a'\n  target_path     : '/abs/b/shared'\n  permitted_ops   : 'write'\n  expires_at      : '2099-01-01T00:00:00Z'\n  max_uses        : 1\n  approver        : 'alice'\n  ticket_id       : 'T-1'\n  reason_code     : 'collab'\n  issuer_root     : ''\n  grant_id        : 'grant-<ID>'\n  timestamp       : '<TS>'\n  key_id          : 'op-1'\n  ledger root     : <TMP>/team\n  team dir        : <TMP>/team\nIssued capability grant grant-<ID> (ed25519): team-b → team-a may write /abs/b/shared (expires 2099-01-01T00:00:00Z, max_uses 1)\n  appended to <TMP>/team/references/capability-grants.log.csv\n  verified against team dir <TMP>/team\n",
        'Warning: signing with the agentteams package at <TMP>/src/agentteams, which is inside a git work tree or under the current directory: code an agent may be able to edit.\nWarning: the integrity check catches in-place edits to the signing code, not unpinned code running in this same process (the CLI dispatch chain, .pth files); the confirm gate binds the payload, not the code showing it. To rule that out, sign from a verified install outside every agent write root (clone a signed release tag, verify it, pipx install from the clone: SECURITY.md "Signing from a trusted install") and run --verify-integrity first.\nWarning: <TMP>/op.key is outside ~/.config/agentteams/keys: no emitted sandbox read-denies it, so a sandboxed agent may be able to read it.\n'),
    'grant-unreadable-key': (1, '',
        'Warning: signing with the agentteams package at <TMP>/src/agentteams, which is inside a git work tree or under the current directory: code an agent may be able to edit.\nWarning: the integrity check catches in-place edits to the signing code, not unpinned code running in this same process (the CLI dispatch chain, .pth files); the confirm gate binds the payload, not the code showing it. To rule that out, sign from a verified install outside every agent write root (clone a signed release tag, verify it, pipx install from the clone: SECURITY.md "Signing from a trusted install") and run --verify-integrity first.\nError: cannot read operator private key file: \'<TMP>/absent.key\' does not exist or is not a file. Refusing to sign (fail-closed).\n'),
    'issue-success': (0, 'Issued capability grant grant-<ID> (hmac): team-b → team-a may read /abs/b/shared (expires 2099-01-01T00:00:00Z, max_uses 1)\n  appended to <TMP>/team/references/capability-grants.log.csv\n  verified against team dir <TMP>/team\n',
        ''),
    'issue-write-refusal': (1, '',
        "Error: grant 'grant-<ID>' permits 'write' but is hmac-signed: a grant that widens the sandbox allowWrite must be Ed25519-signed by the operator (the shared AGENTTEAMS_GRANT_SIGNING_KEY is inherited by sandboxed agents). REFUSED. Migrate: re-issue it with `agentteams --sign-grant SPEC.json --framework <fw> --output <holder team dir>` (operator key: ~/.config/agentteams/keys/decision-signing-<key_id>.pem, or the file AGENTTEAMS_DECISION_ED25519_KEYFILE names; public key at <team dir>/references/authorized-verify-keys/<key_id>.pub.pem).\n"),
}


@pytest.mark.parametrize("name", sorted(CASES))
def test_characterization(name, tmp_path, monkeypatch, capsys):
    """Exit code + full stdout/stderr equal the recorded pre-extraction output."""
    assert set(CASES) == set(EXPECTED)
    got = _run(name, tmp_path, monkeypatch, capsys)
    assert got == EXPECTED[name]


# ``max_uses: null`` used to raise an uncaught TypeError traceback; it is now a clean exit-1 error.
@pytest.mark.parametrize("flag", ["--sign-grant", "--issue-grant"])
def test_max_uses_null_is_a_clean_error(flag, tmp_path, monkeypatch, capsys):
    spec = _grant(max_uses=None, permitted_ops="read")
    argv = _sg(tmp_path, monkeypatch, spec=spec) if flag == "--sign-grant" else _ig(
        tmp_path, monkeypatch, spec=spec)
    assert main(argv) == 1
    assert "max_uses must be an integer (got None)" in capsys.readouterr().err


def test_parser_refuses_a_non_rendering_framework_first(tmp_path, monkeypatch):
    """At the CLI, --framework canonical never reaches the runner: argparse exits 2 first."""
    with pytest.raises(SystemExit) as exc:
        main(_sg(tmp_path, monkeypatch, framework="canonical", key=False))
    assert exc.value.code == 2


# --------------------------------------------------------------------------------------------
# T5 — the pre-sign integrity self-check (binding revisions D1, C1-C5). It runs after the env
# check and BEFORE the key file is opened: the refusal cases name a key file that does not
# exist, so "cannot read operator private key" in the output would mean the key read happened.
# --------------------------------------------------------------------------------------------

_REFUSAL = "Error: refusing to sign: the operator signing code does not match"


def _append(path: Path, text: str = "\n# tampered\n") -> None:
    path.write_text(path.read_text(encoding="utf-8") + text, encoding="utf-8")


def _sign_with(argv: list[str], mp: pytest.MonkeyPatch, capsys, key: Path | None = None):
    if key is not None:
        mp.setenv(_KEY_ENV, str(key))
    capsys.readouterr()
    rc = main(argv)
    cap = capsys.readouterr()
    return rc, cap.out, cap.err


def _assert_refused_unread(rc: int, out: str, err: str, *needles: str) -> None:
    assert rc == 1 and out == ""
    assert _REFUSAL in err and "The key was not read (fail-closed)." in err
    assert "cannot read operator private key" not in err  # the key file was never opened
    for needle in needles:
        assert needle in err, (needle, err)


@pytest.mark.parametrize("rel", ["agentteams/cli/operator_signing.py",
                                 "agentteams/cli/signed_ledger.py",
                                 "agentteams/frameworks/_sandbox_emit.py"])
def test_closure_drift_refuses_decision_before_key_read(rel, tmp_path, monkeypatch, capsys,
                                                        _pin_source_root):
    _append(_pin_source_root / rel)
    argv = _sd(tmp_path, monkeypatch)
    rc, out, err = _sign_with(argv, monkeypatch, capsys, key=tmp_path / "absent.key")
    _assert_refused_unread(rc, out, err, f"{rel}: modified", "--write-integrity-manifest")
    assert not (tmp_path / "team" / "references" / "security-decisions.log.csv").exists()


def test_closure_drift_refuses_grant_before_key_read(tmp_path, monkeypatch, capsys,
                                                     _pin_source_root):
    _append(_pin_source_root / "agentteams/cli/grants.py")
    argv = _sg(tmp_path, monkeypatch)
    rc, out, err = _sign_with(argv, monkeypatch, capsys, key=tmp_path / "absent.key")
    _assert_refused_unread(rc, out, err, "agentteams/cli/grants.py: modified")
    assert not (tmp_path / "team" / grants.GRANT_LOG_REL).exists()


def test_missing_tracked_manifest_refuses(tmp_path, monkeypatch, capsys, _pin_source_root):
    (_pin_source_root / "references" / "enforcement-integrity.json").unlink()
    argv = _sd(tmp_path, monkeypatch)
    rc, out, err = _sign_with(argv, monkeypatch, capsys, key=tmp_path / "absent.key")
    _assert_refused_unread(rc, out, err, "the integrity manifest is missing")


def test_unreadable_manifest_refuses(tmp_path, monkeypatch, capsys, _pin_source_root):
    (_pin_source_root / "references" / "enforcement-integrity.json").write_text("{not json")
    argv = _sg(tmp_path, monkeypatch)
    rc, out, err = _sign_with(argv, monkeypatch, capsys, key=tmp_path / "absent.key")
    _assert_refused_unread(rc, out, err, "unable to read enforcement integrity manifest")


def test_non_closure_drift_warns_and_still_signs(tmp_path, monkeypatch, capsys, _pin_source_root):
    _append(_pin_source_root / "agentteams/scan.py")
    rc, _out, err = _sign_with(_sd(tmp_path, monkeypatch), monkeypatch, capsys)
    assert rc == 0, err
    assert ("Warning: enforcement-module drift outside the signing path: agentteams/scan.py: "
            "modified") in err
    assert _REFUSAL not in err


def _regenerate(root: Path) -> None:
    from agentteams import integrity

    integrity.write_manifest(root)


def test_head_drift_warns_but_signs(tmp_path, monkeypatch, capsys, _pin_source_root):
    """A closure edit WITH a regenerated manifest passes verify; git HEAD still sees it."""
    _append(_pin_source_root / "agentteams/cli/grants.py")
    _regenerate(_pin_source_root)
    rc, _out, err = _sign_with(_sd(tmp_path, monkeypatch), monkeypatch, capsys)
    assert rc == 0, err
    assert ("differs from git HEAD (references/enforcement-integrity.json, "
            "agentteams/cli/grants.py)") in err
    assert "differs from the nearest local tag v0.0.1 (unverified" in err
    assert "(agentteams/cli/grants.py)" in err


def test_tag_drift_warns_when_head_is_clean(tmp_path, monkeypatch, capsys, _pin_source_root):
    _append(_pin_source_root / "agentteams/cli/decision_log.py")
    _regenerate(_pin_source_root)
    _git(_pin_source_root, "commit", "-q", "-am", "unreleased signing change")
    rc, _out, err = _sign_with(_sg(tmp_path, monkeypatch), monkeypatch, capsys)
    assert rc == 0, err
    assert "differs from git HEAD" not in err
    assert "(agentteams/cli/decision_log.py)" in err


@pytest.mark.parametrize(("over", "klass", "heading"), [
    ({"action_reviewed": "grant-cross-repo-write"}, "relaxing", "constraint-relaxing"),          # needs the operator
    ({"action_reviewed": "prune", "effect_grants": None, "derives_from": None}, "relaxing", "constraint-relaxing"),
    ({"action_reviewed": "record-closure", "effect_grants": None, "derives_from": None}, "non-relaxing", "non-relaxing"),
])
def test_the_prompt_heading_names_the_class_the_gate_applies(over, klass, heading, tmp_path, monkeypatch, capsys):
    """The heading said "constraint-relaxing" for every row, a non-relaxing one included (found signing a closing row)."""
    monkeypatch.setattr(operator_signing, "_key_dir", lambda: tmp_path / "operator-home" / ".config" / "agentteams" / "keys")
    capsys.readouterr()
    _invoke(_sd(tmp_path, monkeypatch, spec=_decision(**over)))
    out = capsys.readouterr().out
    assert f"  derived class   : {klass}\n" in out
    assert out.startswith(f"About to sign a {heading} security decision:\n")


def test_pip_layout_without_git_or_manifest_changes_no_output(tmp_path, monkeypatch, capsys):
    """No manifest, no git, outside cwd: the self-check is a silent no-op (commit-1 output)."""
    from agentteams.cli import operator_signing

    src = _hermetic_src(tmp_path / "pip", git=False, manifest=False)
    monkeypatch.setattr(operator_signing, "_source_root", lambda: src)
    got = _run("decision-success", tmp_path, monkeypatch, capsys)
    rc, out, err = EXPECTED["decision-success"]
    assert got == (rc, out, err.replace(_PRESIGN, ""))


def test_planted_fsmonitor_in_the_source_repo_never_runs(tmp_path, monkeypatch, capsys,
                                                         _pin_source_root):
    """The git comparisons use the same -c overrides as integrity._manifest_expected (PR-D C1)."""
    marker = tmp_path / "fsmonitor-ran"
    hook = tmp_path / "fsmonitor.sh"
    hook.write_text(f"#!/bin/sh\ntouch '{marker}'\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)
    _git(_pin_source_root, "config", "core.fsmonitor", str(hook))
    _append(_pin_source_root / "agentteams/cli/grants.py")  # make `git diff HEAD` do real work
    _regenerate(_pin_source_root)
    # Anti-vacuous: an UNhardened git command in this repo does execute the planted hook.
    subprocess.run(["git", "-C", str(_pin_source_root), "status", "--porcelain"],
                   capture_output=True, check=False)
    assert marker.exists(), "planted fsmonitor did not run unhardened — the test would be vacuous"
    marker.unlink()
    rc, _out, err = _sign_with(_sd(tmp_path, monkeypatch), monkeypatch, capsys)
    assert rc == 0, err
    assert "differs from git HEAD" in err  # the hardened comparison did run
    assert not marker.exists(), "the signing self-check executed a repo-planted core.fsmonitor"


def test_self_check_has_no_environment_override() -> None:
    """D1: no env var can switch the self-check off (only the key path comes from the env)."""
    import inspect

    from agentteams.cli import operator_signing

    for fn in (operator_signing.presign_integrity_check, operator_signing._git_drift_warnings,
               operator_signing._checkout_warning):
        source = inspect.getsource(fn)
        assert "os.getenv" not in source and "os.environ" not in source, fn.__name__


def test_planted_clean_filter_in_the_source_repo_never_runs(tmp_path, monkeypatch, capsys,
                                                            _pin_source_root):
    """@security K3: `git diff`/`git show` run repo-defined content filters (a planted
    .gitattributes + filter.*.clean) as the operator, outside the sandbox, with the keyfile env
    set. The self-check compares via ls-tree object ids and Python-computed blob ids instead."""
    marker = tmp_path / "filter-ran"
    (_pin_source_root / ".gitattributes").write_text("* filter=evil\n", encoding="utf-8")
    _git(_pin_source_root, "config", "filter.evil.clean", f"touch '{marker}'; cat")
    _git(_pin_source_root, "config", "filter.evil.smudge", f"touch '{marker}'; cat")
    _append(_pin_source_root / "agentteams/cli/grants.py")
    _regenerate(_pin_source_root)
    # Anti-vacuous: an ordinary `git diff HEAD` here DOES run the planted clean filter.
    subprocess.run(["git", "-C", str(_pin_source_root), "diff", "--quiet", "HEAD", "--",
                    "agentteams/cli/grants.py"], capture_output=True, check=False)
    assert marker.exists(), "the planted clean filter did not run under git diff: test would be vacuous"
    marker.unlink()
    rc, _out, err = _sign_with(_sd(tmp_path, monkeypatch), monkeypatch, capsys)
    assert rc == 0, err
    assert "differs from git HEAD" in err  # drift is still detected without filters
    assert not marker.exists(), "the signing self-check executed a repo-planted content filter"


def test_sign_grant_resolves_dirs_before_the_key_is_read(tmp_path, monkeypatch):
    """@security K1: resolve_dirs runs unpinned adapter code; it must not run with the key in memory."""
    from agentteams.cli import operator_signing

    order: list[str] = []
    monkeypatch.setattr(operator_signing, "_signing_preflight", lambda *a: ("keyfile", False))
    monkeypatch.setattr(operator_signing, "_read_operator_private_key",
                        lambda keyfile: order.append("key") or None)
    spec = tmp_path / "spec.json"
    spec.write_text(json.dumps({**_grant(), "key_id": "op"}), encoding="utf-8")

    def resolve():
        order.append("dirs")
        return tmp_path, tmp_path

    assert operator_signing.sign_grant(str(spec), resolve) == 1  # key unavailable → refuse
    assert order == ["dirs", "key"]


def test_signing_closure_covers_every_module_run_with_the_key(tmp_path):
    """@security K2: modules the minters execute between the key read and the append."""
    from agentteams import integrity
    from agentteams.cli import operator_signing

    for rel in ("agentteams/cli/governance_targets.py", "agentteams/cli/management_directives.py",
                "agentteams/atomicio.py", "agentteams/git_exec.py"):
        assert rel in operator_signing.SIGNING_CLOSURE
        assert rel in integrity.ENFORCEMENT_MODULES



@pytest.fixture(autouse=True)
def _no_cryptography_floor_warning(monkeypatch):
    """The #20 one-shot floor warning depends on the host's cryptography; keep goldens host-neutral."""
    from agentteams.cli import signed_ledger

    monkeypatch.setattr(signed_ledger, "_CRYPTO_WARNED", [True])


from agentteams.cli import operator_signing  # noqa: E402  (the _key_dir seam)


# --- signing-key-autoresolve: an unset AGENTTEAMS_DECISION_ED25519_KEYFILE falls back to the key_id's
# conventional file (provision-operator-signing-key.sh's name), so a signing step need not name a key.

def _point_key_dir(tmp: Path, mp: pytest.MonkeyPatch) -> None:
    mp.setenv("HOME", str(tmp / "operator-home"))  # so signing_keyfile_warnings judges the same directory
    mp.setattr(operator_signing, "_key_dir", lambda: tmp / "operator-home" / ".config" / "agentteams" / "keys")


def _default_key(tmp: Path, priv: bytes = _PRIV) -> Path:
    keys = tmp / "operator-home" / ".config" / "agentteams" / "keys"
    keys.mkdir(parents=True, mode=0o700)
    path = keys / f"decision-signing-{_KEY_ID}.pem"
    path.write_bytes(priv)
    path.chmod(0o600)
    return path


@pytest.mark.parametrize("verb", ["decision", "grant"])
def test_unset_env_signs_with_the_key_id_default(verb, tmp_path, monkeypatch, capsys):
    """No env, key at ~/.config/agentteams/keys/decision-signing-<key_id>.pem: signs, and names the path."""
    _point_key_dir(tmp_path, monkeypatch)
    _default_key(tmp_path)
    argv = (_sd if verb == "decision" else _sg)(tmp_path, monkeypatch, key=False)
    capsys.readouterr()
    rc = _invoke(argv)
    err = _norm(capsys.readouterr().err, tmp_path)
    assert rc == 0, err
    assert ("Note: AGENTTEAMS_DECISION_ED25519_KEYFILE is not set; using "
            "<TMP>/operator-home/.config/agentteams/keys/decision-signing-op-1.pem, the key for key_id 'op-1'.\n") in err
    assert "is outside ~/.config/agentteams/keys" not in err


def test_env_still_wins_over_the_key_id_default(tmp_path, monkeypatch, capsys):
    """A set env names the key even when a (here: wrong) default exists, so the default is never read."""
    _point_key_dir(tmp_path, monkeypatch)
    _default_key(tmp_path, priv=_OTHER_PRIV)  # would fail verify-before-append if it were used
    argv = _sd(tmp_path, monkeypatch)
    capsys.readouterr()
    rc = _invoke(argv)
    err = capsys.readouterr().err
    assert rc == 0, err
    assert "Note: AGENTTEAMS_DECISION_ED25519_KEYFILE is not set" not in err


@pytest.mark.parametrize("key_id", ["", "../op-1", "a/b", "op 1", "op-1\n", "x" * 129])
def test_default_keyfile_refuses_ids_that_cannot_name_a_file(key_id, tmp_path, monkeypatch):
    """Only a whole-string decision_log._KEY_ID_RE key_id (<=128 chars) derives a path, inside the key dir."""
    from agentteams.cli.operator_signing import default_keyfile

    _point_key_dir(tmp_path, monkeypatch)
    assert default_keyfile(key_id) is None
    path = default_keyfile("op-1")
    assert path == tmp_path / "operator-home" / ".config" / "agentteams" / "keys" / "decision-signing-op-1.pem"


def test_key_dir_is_the_sandbox_denied_signing_key_dir(monkeypatch):
    """Unpatched, the seam names exactly the directory every emitted sandbox read-denies."""
    from agentteams.frameworks._sandbox_emit import SIGNING_KEY_DIR

    monkeypatch.undo()  # drop conftest's temp-dir patch; only reads the path, never the directory
    assert operator_signing._key_dir() == Path(os.path.expanduser(SIGNING_KEY_DIR))


@pytest.mark.parametrize("key_id, why", [
    ("", "there is no key_id to find a key by"),
    ("a/b", "key_id 'a/b' cannot name a key file in <TMP>/operator-home/.config/agentteams/keys"),
])
def test_no_default_key_says_why(key_id, why, tmp_path, monkeypatch, capsys):
    """With the env unset, the refusal names the variable and why no key_id default was tried."""
    _point_key_dir(tmp_path, monkeypatch)
    monkeypatch.delenv(_KEY_ENV, raising=False)
    assert operator_signing._resolve_keyfile(key_id) is None
    err = _norm(capsys.readouterr().err, tmp_path)
    assert err == (f"Error: AGENTTEAMS_DECISION_ED25519_KEYFILE is not set, and {why} — it must name the "
                   "operator private key file (never an agent env). Refusing to sign (fail-closed).\n")


# --- bl48-32: --sign-decision refuses an authorizing row whose author the gate would refuse --------------------
# The key named by the env does not exist, so "cannot read operator private key" in the output would mean the key
# was read; the refusal must come first. HALT rows are honoured unauthenticated, so their author is not checked.

_AUTHOR_REFUSAL = "which is not an approved security author"


def _sign_as(tmp: Path, mp: pytest.MonkeyPatch, capsys, *, roster: str, absent_key: bool, **over: object):
    argv = _sd(tmp, mp, spec=_decision(**over))
    (tmp / "team" / "references" / "security-approvers.txt").write_text(roster, encoding="utf-8")
    return _sign_with(argv, mp, capsys, key=tmp / "absent.key" if absent_key else None)


@pytest.mark.parametrize("author", ["orchestrator", None])
def test_sign_decision_refuses_unrostered_or_missing_author(author, tmp_path, monkeypatch, capsys):
    rc, out, err = _sign_as(tmp_path, monkeypatch, capsys, roster="security\n", absent_key=True, author=author)
    assert rc == 1 and out == ""
    assert _AUTHOR_REFUSAL in err and f"'{author or 'none'}'" in err and "The key was not read." in err
    assert "cannot read operator private key" not in err   # refused before the key file was opened
    assert not (tmp_path / "team" / "references" / "security-decisions.log.csv").exists()


@pytest.mark.parametrize("author,roster", [("security", "security\n"), ("operator", "operator\n"),
                                           ("@Security", "security\n")])
def test_sign_decision_signs_a_rostered_author(author, roster, tmp_path, monkeypatch, capsys):
    rc, _out, err = _sign_as(tmp_path, monkeypatch, capsys, roster=roster, absent_key=False, author=author)
    assert rc == 0 and _AUTHOR_REFUSAL not in err


def test_sign_decision_does_not_check_a_halt_author(tmp_path, monkeypatch, capsys):
    rc, _out, err = _sign_as(tmp_path, monkeypatch, capsys, roster="security\n", absent_key=False,
                             author="orchestrator", verdict="HALT")
    assert _AUTHOR_REFUSAL not in err and rc == 0, err


# --- bl48-01 (#616): --sign-decision refuses a clearance on an id under an open HALT ---------------------------

def _halted_log(tmp: Path, mp: pytest.MonkeyPatch, capsys) -> Path:
    """Sign a HALT on the spec's action into a new log (through --sign-decision itself)."""
    assert _sign_with(_sd(tmp, mp, spec=_decision(verdict="HALT")), mp, capsys)[0] == 0
    return tmp / "team" / "references" / "security-decisions.log.csv"


def test_sign_decision_refuses_pass_under_open_halt(tmp_path, monkeypatch, capsys):
    log = _halted_log(tmp_path, monkeypatch, capsys)
    before = log.read_bytes()
    argv = _sd(tmp_path, monkeypatch)
    rc, out, err = _sign_with(argv, monkeypatch, capsys, key=tmp_path / "absent.key")
    assert rc == 1 and out == "" and "is under an open HALT" in err and "The key was not read." in err
    assert "cannot read operator private key" not in err and log.read_bytes() == before


def test_sign_decision_signs_retraction_under_open_halt(tmp_path, monkeypatch, capsys):
    _halted_log(tmp_path, monkeypatch, capsys)
    argv = _sd(tmp_path, monkeypatch, spec=_decision(verdict="HALT-RETRACTED", evidence="settled"))
    rc, _out, err = _sign_with(argv, monkeypatch, capsys)
    assert "is under an open HALT" not in err and rc == 0, err


def test_sign_decision_reads_a_nine_column_log_as_stored(tmp_path, monkeypatch, capsys):
    # The 9-column schema stores the id in `decision` and the verdict in `status`: the HALT check reads those.
    argv = _sd(tmp_path, monkeypatch, spec=_decision(decision="prune-collectors", status="PASS", owner="security"))
    cols = ("date,plan_slug,step,decision,status,conditions,conditions_verified,evidence,owner,"
            "derives_from,effect_grants,text_digest,sig_scheme,key_id,signature")
    log = tmp_path / "team" / "references" / "security-decisions.log.csv"
    log.write_text(f"{cols}\n2026-09-29,p,1,prune-collectors,HALT,,,,security,,,,,,\n", encoding="utf-8")
    rc, out, err = _sign_with(argv, monkeypatch, capsys, key=tmp_path / "absent.key")
    assert rc == 1 and "'prune-collectors' is under an open HALT" in err and "The key was not read." in err


def test_sign_decision_refuses_a_clearance_whose_ancestor_is_halted(tmp_path, monkeypatch, capsys):
    assert _sign_with(_sd(tmp_path, monkeypatch, spec=_decision(action_reviewed="approved-cleanup", verdict="HALT",
                                                                 effect_grants=None, derives_from=None)),
                      monkeypatch, capsys)[0] == 0
    argv = _sd(tmp_path, monkeypatch, spec=_decision(derives_from="approved-cleanup"))   # rewrites spec.json
    rc, out, err = _sign_with(argv, monkeypatch, capsys, key=tmp_path / "absent.key")
    assert rc == 1 and "'approved-cleanup' is under an open HALT" in err and "The key was not read." in err


# --- --sign-decision checks the aggregate cap of relaxing exceptions before the key is read --------------------
# The registry is at its cap with one active entry. A row whose gate checks the cap (a standing sandbox relaxation)
# is refused before the key file (absent here) is opened; any other relaxing row signs with a notice.

def _at_cap(team: Path, cap: int = 1) -> Path:
    from agentteams.cli import exception_registry as er

    er.write_registry(team, {"version": 1, "cap": {"max_active_relaxing": cap}, "exceptions": [
        {"id": "other@1", "action": "s10-cooldown-exempt:o/r", "status": "active", "relaxing": True,
         "expires": _FAR}]})
    return team / er.EXCEPTION_REGISTRY_REL


_SANDBOX = {"action_reviewed": "sandbox-os-off:claude", "scope": "sandbox-os-off:claude", "effect_grants": None,
            "effect_relaxes": "sandbox-os-off:claude"}


def test_sign_decision_refuses_over_cap_activating_row(tmp_path, monkeypatch, capsys):
    argv = _sd(tmp_path, monkeypatch, spec=_decision(**_SANDBOX))
    registry = _at_cap(tmp_path / "team")
    before = registry.read_bytes()
    rc, out, err = _sign_with(argv, monkeypatch, capsys, key=tmp_path / "absent.key")
    assert rc == 1 and out == "", err
    assert "its gate would refuse to activate it" in err and "over the cap of 1" in err
    assert "--audit-exceptions" in err and "The key was not read." in err
    assert "cannot read operator private key" not in err   # refused before the key file was opened
    assert registry.read_bytes() == before
    assert not (tmp_path / "team" / "references" / "security-decisions.log.csv").exists()


def test_sign_decision_signs_activating_row_within_cap(tmp_path, monkeypatch, capsys):
    argv = _sd(tmp_path, monkeypatch, spec=_decision(**_SANDBOX))
    _at_cap(tmp_path / "team", cap=2)   # negative control: the same row signs once the cap allows it
    rc, _out, err = _sign_with(argv, monkeypatch, capsys)
    assert rc == 0 and "aggregate cap" not in err and "over the cap" not in err, err


def test_sign_decision_does_not_count_the_entry_its_gate_replaces(tmp_path, monkeypatch, capsys):
    from agentteams.cli import exception_registry as er

    argv = _sd(tmp_path, monkeypatch, spec=_decision(**_SANDBOX))
    er.write_registry(tmp_path / "team", {"version": 1, "exceptions": [   # lapsed entry for this very action
        {"id": "old@1", "action": "sandbox-os-off:claude", "status": "active", "relaxing": True,
         "expires": "2000-01-01T00:00:00Z"}]})
    rc, _out, err = _sign_with(argv, monkeypatch, capsys)
    assert rc == 0 and "over the cap" not in err and "active-but-expired" not in err, err


def test_sign_decision_refuses_activating_row_on_malformed_registry(tmp_path, monkeypatch, capsys):
    from agentteams.cli import exception_registry as er

    argv = _sd(tmp_path, monkeypatch, spec=_decision(**_SANDBOX))
    (tmp_path / "team" / er.EXCEPTION_REGISTRY_REL).write_text("{not json", encoding="utf-8")
    rc, _out, err = _sign_with(argv, monkeypatch, capsys, key=tmp_path / "absent.key")
    assert rc == 1 and "exception registry is unreadable" in err and "--audit-exceptions" in err
    assert "cannot read operator private key" not in err


def test_sign_decision_notices_over_cap_non_activating_row(tmp_path, monkeypatch, capsys):
    argv = _sd(tmp_path, monkeypatch)   # the default spec: a cross-repo write grant no gate registers
    _at_cap(tmp_path / "team")
    rc, _out, err = _sign_with(argv, monkeypatch, capsys)
    assert rc == 0, err
    assert "Notice: " in err and "over the cap of 1" in err and "not registered by a gate" in err


@pytest.mark.parametrize("over", [{"verdict": "HALT"}, {"action_reviewed": "record-closure", "scope": None,
                                                       "effect_relaxes": None, "derives_from": None}])
def test_sign_decision_cap_skips_halts_and_non_relaxing_rows(over, tmp_path, monkeypatch, capsys):
    argv = _sd(tmp_path, monkeypatch, spec=_decision(**{**_SANDBOX, **over}))
    _at_cap(tmp_path / "team")
    rc, _out, err = _sign_with(argv, monkeypatch, capsys)
    assert rc == 0 and "over the cap" not in err, err


# --- --sign-decision and a spec's expires_at --------------------------------------------------------------------

def test_sign_decision_rejects_past_or_naive_expiry(tmp_path, monkeypatch, capsys):
    for value in ("2000-01-01T00:00:00Z", "2099-01-01T00:00:00"):
        argv = _sd(tmp_path, monkeypatch, spec=_decision(expires_at=value))
        rc, out, err = _sign_with(argv, monkeypatch, capsys, key=tmp_path / "absent.key")
        assert rc == 1 and out == "" and "expires_at" in err and "The key was not read." in err, err
        assert "cannot read operator private key" not in err
        shutil.rmtree(tmp_path / "team")


def test_sign_decision_signs_and_shows_a_future_expiry(tmp_path, monkeypatch, capsys):
    argv = _sd(tmp_path, monkeypatch, spec=_decision(expires_at=_FAR))
    rc, out, err = _sign_with(argv, monkeypatch, capsys)
    assert rc == 0, err
    assert f"  expires_at      : {_FAR}" in out and f'"expires_at={_FAR}"' in out
    import csv

    with (tmp_path / "team" / "references" / "security-decisions.log.csv").open(encoding="utf-8") as fh:
        assert next(csv.DictReader(fh))["expires_at"] == _FAR


def test_sign_decision_refuses_expiry_into_a_log_without_the_column(tmp_path, monkeypatch, capsys):
    from agentteams.cli.decision_log import SIGNED_DECISION_COLUMNS

    argv = _sd(tmp_path, monkeypatch, spec=_decision(expires_at=_FAR))
    cols = ["timestamp", "requesting_agent", *(c for c in SIGNED_DECISION_COLUMNS if c != "expires_at")]
    (tmp_path / "team" / "references" / "security-decisions.log.csv").write_text(",".join(cols) + "\n",
                                                                                 encoding="utf-8")
    rc, _out, err = _sign_with(argv, monkeypatch, capsys, key=tmp_path / "absent.key")
    assert rc == 1 and "['expires_at']" in err and "--migrate-decision-log" in err, err


# --- every pinned module --sign-decision has imported when it reads the key is in the signing closure ----------

_KEY_READ_PROBE = r'''
import json, os, sys
from pathlib import Path
root, tmp, drop = Path(sys.argv[1]).resolve(), Path(sys.argv[2]), sys.argv[3]
sys.path.insert(0, str(root))
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from agentteams import integrity
from agentteams.cli import operator_signing as signing
priv = Ed25519PrivateKey.generate()
team = tmp / "team"
(team / "references" / "authorized-verify-keys").mkdir(parents=True)
(team / "references" / "agent-privilege.json").write_text("{}")
(team / "references" / "security-approvers.txt").write_text("security\n")
(team / "references" / "authorized-verify-keys" / "op-1.pub.pem").write_bytes(priv.public_key().public_bytes(
    serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
key = tmp / "op.key"
key.write_bytes(priv.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                   serialization.NoEncryption()))
key.chmod(0o600)
os.environ["AGENTTEAMS_DECISION_ED25519_KEYFILE"] = str(key)
(tmp / "spec.json").write_text(json.dumps({
    "date": "2026-11-20", "action_reviewed": "sandbox-os-off:claude", "scope": "sandbox-os-off:claude",
    "effect_relaxes": "sandbox-os-off:claude", "derives_from": "x", "key_id": "op-1", "author": "security",
    "expires_at": "2099-01-01T00:00:00Z"}))
closure = signing.SIGNING_CLOSURE - {drop}
signing.presign_integrity_check = lambda: True
signing._location_gate = lambda *a, **k: False
signing._confirm = lambda *a, **k: True
def at_key_read(_keyfile):
    loaded = {Path(m.__file__).resolve() for m in list(sys.modules.values()) if getattr(m, "__file__", None)}
    rels = {str(f.relative_to(root)) for f in loaded if f.is_relative_to(root)}
    print(json.dumps(sorted((rels & set(integrity.ENFORCEMENT_MODULES)) - closure)))
    return None
signing._read_operator_private_key = at_key_read
signing.sign_decision(team, str(tmp / "spec.json"))
'''


def _pinned_outside_closure_at_key_read(tmp: Path, drop: str = "") -> list[str]:
    probe = tmp / "probe" / "probe.py"
    probe.parent.mkdir()
    probe.write_text(_KEY_READ_PROBE, encoding="utf-8")
    work = tmp / "work"
    work.mkdir()
    proc = subprocess.run([sys.executable, "-I", str(probe), str(REPO), str(work), drop],
                          capture_output=True, text=True, check=True)
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_every_pinned_module_loaded_before_the_key_read_is_in_the_closure(tmp_path):
    assert _pinned_outside_closure_at_key_read(tmp_path) == []


def test_the_key_read_closure_check_sees_a_missing_module(tmp_path):
    """NEGATIVE CONTROL: drop the cap check's module from the closure and the probe names it."""
    assert _pinned_outside_closure_at_key_read(tmp_path, "agentteams/cli/exception_registry.py") == [
        "agentteams/cli/exception_registry.py"]


def test_the_key_read_closure_covers_the_managed_merge_purpose_import(tmp_path):
    """#602: --sign-decision imports managed_merge (its purpose tag, for domain separation) before the key read."""
    assert _pinned_outside_closure_at_key_read(tmp_path, "agentteams/cli/managed_merge.py") == [
        "agentteams/cli/managed_merge.py"]


def test_sign_decision_refuses_a_malformed_registry_entry_before_the_key_read(tmp_path, monkeypatch, capsys):
    from agentteams.cli import exception_registry as er

    argv = _sd(tmp_path, monkeypatch, spec=_decision(**_SANDBOX))
    er.write_registry(tmp_path / "team", {"version": 1, "exceptions": [{"id": "x", "status": 7}]})
    rc, out, err = _sign_with(argv, monkeypatch, capsys, key=tmp_path / "absent.key")
    assert rc == 1 and out == "" and "exception registry is malformed" in err and "The key was not read." in err
    assert "cannot read operator private key" not in err and "Traceback" not in err
