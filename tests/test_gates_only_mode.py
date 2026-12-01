"""Gates-only mode: a team dir marked with ``references/clearance-gates-only.marker`` clears only on the operator's
Ed25519-signed rows and reads no waiver.

Before: a gates dir accepted HMAC-signed clearances, unsigned PASS rows (signing inactive) and waivers, so any
holder of the shared secret could mint a sign-off. Each refusal below has a negative control: the same input in
an unmarked dir is decided as before (unless git fails where a ``.git`` encloses it: then the mode is on). Turning
the mode off counts only once the deletion reaches the upstream default branch (the signing-governed marker's
ratchet, under the stricter gates-only policy).
"""

from __future__ import annotations

import csv
import hashlib
import hmac
import json
import os
import shutil
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from agentteams.cli import decision_log as dl
from agentteams.cli import security_gate as sg
from agentteams.cli.gates_only import GATES_ONLY_MARKER, assert_operator_signed, gates_only_mode, waivers_disabled
from agentteams.cli.governance_targets import target_is_governance_root

_HMAC_KEY = "gates-only-hmac-key-0123456789abcdef"
_WAIVER_KEY = "gates-only-waiver-key-0123456789abcdef"
_KEY_ID = "op-gates"
_COLUMNS = ["timestamp", "requesting_agent", "action_reviewed", "verdict", "conditions", "conditions_verified",
            "evidence", "author", "derives_from", "effect_grants", "sig_scheme", "key_id", "signature"]
_WAIVER_FIELDS = ["waiver_id", "action_reviewed", "expires_at", "max_uses", "uses", "approver", "ticket_id",
                  "reason_code", "conditions_verified"]
_GIT = shutil.which("git")
needs_git = pytest.mark.skipif(_GIT is None, reason="git not installed")


@pytest.fixture(autouse=True)
def _keys(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AGENTTEAMS_DECISION_SIGNING_KEY", _HMAC_KEY)
    monkeypatch.setenv("AGENTTEAMS_WAIVER_SIGNING_KEY", _WAIVER_KEY)


def _team(root: Path, *, marked: bool) -> Path:
    (root / "references").mkdir(parents=True, exist_ok=True)
    (root / "references" / "agent-privilege.json").write_text(json.dumps({"enforce_decision_signing": False}),
                                                              encoding="utf-8")
    if marked:
        (root / GATES_ONLY_MARKER).write_text("on\n", encoding="utf-8")
    return root


def _row(action: str, verdict: str, **over: str) -> dict[str, str]:
    row = dict.fromkeys(_COLUMNS, "")
    row.update(timestamp="2026-11-25T00:00:00Z", requesting_agent="security", action_reviewed=action,
               verdict=verdict, conditions_verified="verified")
    row.update(over)
    return row


def _hmac(row: dict[str, str]) -> dict[str, str]:
    return {**row, "signature": dl._hmac_decision_row(row, key=_HMAC_KEY)}


def _write(root: Path, rows: list[dict[str, str]]) -> None:
    with (root / "references" / "security-decisions.log.csv").open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


def _write_waiver(root: Path, action: str = "prune") -> None:
    now = datetime.now(UTC)
    w = {"timestamp": (now - timedelta(hours=1)).isoformat().replace("+00:00", "Z"), "waiver_id": "w-1",
         "action_reviewed": action, "expires_at": (now + timedelta(hours=2)).isoformat().replace("+00:00", "Z"),
         "max_uses": "1", "uses": "0", "approver": "security", "ticket_id": "SEC-1", "reason_code": "maintenance",
         "conditions_verified": "verified"}
    w["signature"] = hmac.new(_WAIVER_KEY.encode(), "|".join(w[f] for f in _WAIVER_FIELDS).encode(),
                              hashlib.sha256).hexdigest()
    cols = ["timestamp", *_WAIVER_FIELDS, "signature"]
    (root / "references" / "security-waivers.log.csv").write_text(
        ",".join(cols) + "\n" + ",".join(w[c] for c in cols) + "\n", encoding="utf-8")


def _waiver_uses(root: Path) -> str:
    with (root / "references" / "security-waivers.log.csv").open(encoding="utf-8", newline="") as fh:
        return next(csv.DictReader(fh))["uses"]


def _ed25519_team(root: Path, *, marked: bool) -> str:
    """A team with one rostered verify key; returns its private PEM (generated here, never real key material)."""
    pytest.importorskip("cryptography", reason="the 'signing' extra is not installed")
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    _team(root, marked=marked)
    (root / "references" / "authorized-verify-keys").mkdir()
    priv = Ed25519PrivateKey.generate()
    (root / "references" / "authorized-verify-keys" / f"{_KEY_ID}.pub.pem").write_bytes(
        priv.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    return priv.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                              serialization.NoEncryption()).decode("utf-8")


def _ed25519(row: dict[str, str], private_pem: str, key_id: str = _KEY_ID) -> dict[str, str]:
    from agentteams.cli import signed_ledger as sl

    row = {**row, "sig_scheme": "ed25519", "key_id": key_id}
    return {**row, "signature": sl.ed25519_sign(private_pem, dl._decision_signature_values(row))}


# --------------------------------------------------------------------------- what is newly refused


@pytest.mark.parametrize("marked", [True, False])
def test_gates_only_refuses_hmac_pass(tmp_path: Path, marked: bool) -> None:
    """SENSITIVITY (marked) / NEGATIVE CONTROL (unmarked): the same HMAC-signed PASS."""
    _write(_team(tmp_path, marked=marked), [_hmac(_row("prune", "PASS"))])
    allowed, reason = sg.check_clearance(tmp_path, action="prune")
    assert allowed is not marked
    if marked:
        assert "gates-only team dir" in reason and "Ed25519" in reason


@pytest.mark.parametrize("marked", [True, False])
def test_gates_only_refuses_an_unsigned_pass(tmp_path: Path, marked: bool, monkeypatch) -> None:
    """Signing inactive: an unsigned PASS clears on its author alone unless the dir is gates-only."""
    monkeypatch.delenv("AGENTTEAMS_DECISION_SIGNING_KEY")
    cols = [c for c in _COLUMNS if c != "signature"]
    _team(tmp_path, marked=marked)
    with (tmp_path / "references" / "security-decisions.log.csv").open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        writer.writeheader()
        writer.writerow(_row("prune", "PASS"))
    assert sg.check_clearance(tmp_path, action="prune")[0] is not marked


@pytest.mark.parametrize("marked", [True, False])
def test_gates_only_ignores_waiver(tmp_path: Path, marked: bool) -> None:
    _write_waiver(_team(tmp_path, marked=marked))
    if marked:
        with pytest.raises(RuntimeError, match="no matching PASS decision"):
            sg._assert_destructive_action_allowed(tmp_path, action="prune")
        assert _waiver_uses(tmp_path) == "0"
    else:
        sg._assert_destructive_action_allowed(tmp_path, action="prune")
        assert _waiver_uses(tmp_path) == "1"


@pytest.mark.parametrize("marked", [True, False])
def test_gates_only_ignores_the_freshness_waiver(tmp_path: Path, marked: bool, capsys) -> None:
    """The waiver lookup itself is off, so the stale-intelligence waiver is not read either."""
    _write_waiver(_team(tmp_path, marked=marked), action="security-intel-freshness")
    found = sg._latest_security_waiver(tmp_path, action="security-intel-freshness")
    assert (found is None) is marked
    assert ("waivers are not read" in capsys.readouterr().err) is marked


@pytest.mark.parametrize("marked", [True, False])
def test_the_hint_is_printed_in_a_marked_dir_without_a_waiver_log(tmp_path: Path, marked: bool, capsys) -> None:
    _team(tmp_path, marked=marked)
    assert waivers_disabled(tmp_path) is marked
    assert ("only operator Ed25519-signed rows clear" in capsys.readouterr().err) is marked


@pytest.mark.parametrize("marked", [True, False])
def test_verify_waivers_marks_rows_not_consulted(tmp_path: Path, marked: bool) -> None:
    _write_waiver(_team(tmp_path, marked=marked))
    (report,) = sg.verify_waivers(tmp_path)
    assert report["status"] == "valid" and report["consulted"] == ("no" if marked else "yes")


def test_gates_only_hmac_retraction_does_not_clear_halt(tmp_path: Path) -> None:
    _write(_team(tmp_path, marked=True), [_row("prune", "HALT"),
                                          _hmac(_row("prune", "HALT-RETRACTED", evidence="fixed"))])
    with pytest.raises(RuntimeError, match="gates-only team dir"):
        dl._assert_no_unretracted_halt(tmp_path, action="prune")
    (tmp_path / GATES_ONLY_MARKER).unlink()   # NEGATIVE CONTROL: unmarked, the HMAC retraction clears the HALT
    dl._assert_no_unretracted_halt(tmp_path, action="prune")


def test_gates_only_still_honours_an_unsigned_halt(tmp_path: Path) -> None:
    _write(_team(tmp_path, marked=True), [_row("prune", "HALT")])
    allowed, reason = sg.check_clearance(tmp_path, action="prune")
    assert not allowed and "HALT" in reason


# --------------------------------------------------------------------------- what still clears


def test_gates_only_accepts_ed25519_pass(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("AGENTTEAMS_DECISION_SIGNING_KEY")
    pem = _ed25519_team(tmp_path, marked=True)
    _write(tmp_path, [_ed25519(_row("prune", "PASS"), pem)])
    allowed, reason = sg.check_clearance(tmp_path, action="prune")
    assert allowed, reason


def test_gates_only_ed25519_retraction_clears_halt(tmp_path: Path) -> None:
    pem = _ed25519_team(tmp_path, marked=True)
    _write(tmp_path, [_row("prune", "HALT"), _ed25519(_row("prune", "HALT-RETRACTED", evidence="fixed"), pem)])
    dl._assert_no_unretracted_halt(tmp_path, action="prune")


def test_gates_only_waiver_beside_a_signed_row_is_not_spent(tmp_path: Path) -> None:
    """Unmarked, a waiver wins over a PASS row and is spent; marked, the signed row clears and the waiver is unread."""
    pem = _ed25519_team(tmp_path, marked=True)
    _write(tmp_path, [_ed25519(_row("prune", "PASS"), pem)])
    _write_waiver(tmp_path)
    sg._assert_destructive_action_allowed(tmp_path, action="prune")
    assert _waiver_uses(tmp_path) == "0"
    (tmp_path / GATES_ONLY_MARKER).unlink()
    _write(tmp_path, [_ed25519(_row("prune", "PASS"), pem)])
    sg._assert_destructive_action_allowed(tmp_path, action="prune")
    assert _waiver_uses(tmp_path) == "1"


def test_gates_only_ed25519_row_from_an_unrostered_or_wrong_key_is_refused(tmp_path: Path) -> None:
    pem = _ed25519_team(tmp_path, marked=True)   # importorskip runs here, before cryptography is imported below
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    stranger = Ed25519PrivateKey.generate().private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
    _write(tmp_path, [_ed25519(_row("prune", "PASS"), stranger, key_id="nobody")])
    allowed, reason = sg.check_clearance(tmp_path, action="prune")
    assert not allowed and "no Ed25519 verify key" in reason
    _write(tmp_path, [_ed25519(_row("prune", "PASS"), stranger)])   # the rostered key id, another key's signature
    allowed, reason = sg.check_clearance(tmp_path, action="prune")
    assert not allowed and "Ed25519" in reason
    _write(tmp_path, [_ed25519(_row("prune", "PASS"), pem)])        # NEGATIVE CONTROL: the rostered key clears
    assert sg.check_clearance(tmp_path, action="prune")[0]


def test_gates_only_row_under_a_retired_key_is_refused(tmp_path: Path) -> None:
    """A retirement record for the key (signed by another rostered key, empty snapshot) refuses its new rows.

    Retirement records bind only in a generated team dir, so the marked dir here is ``.claude/agents``.
    """
    tmp_path = tmp_path / "proj" / ".claude" / "agents"
    old = _ed25519_team(tmp_path, marked=True)
    (tmp_path / "references" / "build-log.json").write_text(json.dumps({"project_name": "proj"}), encoding="utf-8")
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    from agentteams.cli import key_retirement as kr
    from agentteams.cli import signed_ledger as sl

    new_key = Ed25519PrivateKey.generate()
    (tmp_path / "references" / "authorized-verify-keys" / "op-new.pub.pem").write_bytes(new_key.public_key(
    ).public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    new = new_key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                serialization.NoEncryption()).decode()
    _write(tmp_path, [_ed25519(_row("prune", "PASS"), old)])
    assert sg.check_clearance(tmp_path, action="prune")[0]         # NEGATIVE CONTROL: not yet retired
    doc = {"key_id": _KEY_ID, "not_after": "2026-11-25", "signed_by": "op-new", "binding": kr.binding(tmp_path),
           "signature_sha256": []}
    doc["signature"] = sl.ed25519_sign(new, kr.signed_values(doc))
    kr.record_path(tmp_path, _KEY_ID).write_text(json.dumps(doc), encoding="utf-8")
    allowed, reason = sg.check_clearance(tmp_path, action="prune")
    assert not allowed and "is retired" in reason
    _write(tmp_path, [_ed25519(_row("prune", "PASS"), new, key_id="op-new")])
    assert sg.check_clearance(tmp_path, action="prune")[0]         # the successor key clears


def test_assert_operator_signed_checks_only_in_a_marked_dir(tmp_path: Path) -> None:
    _team(tmp_path, marked=False)
    assert_operator_signed(_row("prune", "PASS"), output_dir=tmp_path, action="prune")
    (tmp_path / GATES_ONLY_MARKER).write_text("on\n")
    with pytest.raises(RuntimeError, match="hmac-signed, but this is a gates-only team dir"):
        assert_operator_signed(_row("prune", "PASS", sig_scheme="hmac"), output_dir=tmp_path, action="prune")
    assert_operator_signed(_row("prune", "PASS", sig_scheme="ed25519"), output_dir=tmp_path, action="prune")


# --------------------------------------------------------------------------- the marker


@pytest.mark.parametrize("kind", ["file", "dangling-symlink", "directory"])
def test_any_entry_at_the_marker_path_turns_the_mode_on(tmp_path: Path, kind: str) -> None:
    _team(tmp_path, marked=False)
    assert not gates_only_mode(tmp_path) and not waivers_disabled(tmp_path)
    marker = tmp_path / GATES_ONLY_MARKER
    {"file": lambda: marker.write_text(""), "dangling-symlink": lambda: marker.symlink_to(tmp_path / "gone"),
     "directory": marker.mkdir}[kind]()
    assert gates_only_mode(tmp_path)


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads through mode 000")
def test_gates_only_unreadable_marker_fails_closed(tmp_path: Path) -> None:
    refs = _team(tmp_path, marked=False) / "references"
    refs.chmod(0)
    try:
        assert gates_only_mode(tmp_path)
    finally:
        refs.chmod(0o755)
    assert not gates_only_mode(tmp_path)                # NEGATIVE CONTROL: readable and absent, the mode is off


def test_the_marker_is_a_governance_target() -> None:
    assert target_is_governance_root(GATES_ONLY_MARKER)
    assert target_is_governance_root("references/Clearance_Gates_Only.marker")
    assert not target_is_governance_root("tests/test_gates_only_team_dir.py")
    assert not target_is_governance_root("tests/test_gates_only_mode.py")
    assert not target_is_governance_root("agentteams/cli/gates_only.py")


# --------------------------------------------------------------------------- turning it off (the ratchet)


#: The fixtures' own git runs hermetic (no user or system config); the code under test inherits os.environ, so a
#: test that injects a variable reaches it through monkeypatch.
_HERMETIC = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}


def _git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c",
                           "commit.gpgsign=false", "-c", "init.defaultBranch=main", "-c",
                           "advice.graftFileDeprecated=false", "-C", str(root), *args],
                          check=True, capture_output=True, text=True, env={**os.environ, **_HERMETIC}).stdout


def _marked_repo(root: Path) -> Path:
    team = _team(root / "gates", marked=True)
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "gates-only")
    return team


def _clone(tmp_path: Path) -> tuple[Path, Path]:
    origin = tmp_path / "origin"
    origin.mkdir()
    _marked_repo(origin)
    work = tmp_path / "work"
    _git(tmp_path, "clone", "-q", str(origin), str(work))
    return origin, work / "gates"


@needs_git
@pytest.mark.parametrize("ignored", [False, True])
def test_an_untracked_or_ignored_marker_turns_the_mode_on(tmp_path: Path, ignored: bool) -> None:
    _git(tmp_path, "init", "-q")
    team = _team(tmp_path / "gates", marked=True)
    if ignored:
        (tmp_path / ".gitignore").write_text("*.marker\n")
    assert gates_only_mode(team)


@needs_git
def test_gates_only_marker_deleted_but_tracked_still_on(tmp_path: Path) -> None:
    team = _marked_repo(tmp_path)
    (team / GATES_ONLY_MARKER).unlink()
    assert gates_only_mode(team)                        # HEAD and the index still have it
    _git(tmp_path, "rm", "-q", f"gates/{GATES_ONLY_MARKER}")
    assert gates_only_mode(team)                        # staged deletion: HEAD still has it


@needs_git
def test_a_local_deletion_needs_the_default_branch(tmp_path: Path) -> None:
    origin, team = _clone(tmp_path)
    work = team.parent
    _git(work, "rm", "-q", f"gates/{GATES_ONLY_MARKER}")
    _git(work, "commit", "-q", "-m", "off on my branch")
    assert gates_only_mode(team)                        # upstream and origin/HEAD still track it
    _git(origin, "rm", "-q", f"gates/{GATES_ONLY_MARKER}")
    _git(origin, "commit", "-q", "-m", "operator turns it off")
    _git(work, "fetch", "-q")
    assert not gates_only_mode(team)                    # NEGATIVE CONTROL: the deletion reached the default branch


@needs_git
@pytest.mark.parametrize("how", ["no-remote", "detached-no-origin-head", "origin-head-dropped"])
def test_an_unresolvable_default_branch_keeps_the_mode_on(tmp_path: Path, how: str) -> None:
    """Without origin/HEAD a committed deletion is not shown to have reached the default branch (fail-closed)."""
    if how == "no-remote":
        team = _marked_repo(tmp_path)
        work = tmp_path
    else:
        _, team = _clone(tmp_path)
        work = team.parent
    _git(work, "rm", "-q", f"gates/{GATES_ONLY_MARKER}")
    _git(work, "commit", "-q", "-m", "off")
    if how == "detached-no-origin-head":
        _git(work, "checkout", "-q", "--detach")
        _git(work, "remote", "set-head", "origin", "-d")
    elif how == "origin-head-dropped":
        _git(work, "remote", "set-head", "origin", "-d")
    assert gates_only_mode(team)


@needs_git
def test_a_shallow_clone_after_the_deletion_reached_the_default_branch_is_off(tmp_path: Path) -> None:
    origin, _ = _clone(tmp_path)
    _git(origin, "rm", "-q", f"gates/{GATES_ONLY_MARKER}")
    _git(origin, "commit", "-q", "-m", "operator turns it off")
    shallow = tmp_path / "shallow"
    _git(tmp_path, "clone", "-q", "--depth", "1", f"file://{origin}", str(shallow))
    assert not gates_only_mode(shallow / "gates")


@needs_git
def test_a_team_dir_that_is_its_own_repository_is_not_marked(tmp_path: Path) -> None:
    """The signing-governed ratchet reads a nested repository as governed; gates-only asks it instead, so an
    unmarked team dir with its own .git keeps today's behaviour."""
    team = _team(tmp_path / "proj" / "gates", marked=False)
    _git(team, "init", "-q")
    assert not gates_only_mode(team)
    _write(team, [_hmac(_row("prune", "PASS"))])
    assert sg.check_clearance(team, action="prune")[0]


@needs_git
def test_a_planted_repository_cannot_hide_the_tracked_marker(tmp_path: Path) -> None:
    team = _marked_repo(tmp_path)
    (team / GATES_ONLY_MARKER).unlink()
    _git(team, "init", "-q")                            # the innermost repository knows nothing of the marker
    assert gates_only_mode(team)


# --------------------------------------------------------------------------- git failure and history rewriting


def _off_by_the_default_branch(tmp_path: Path) -> Path:
    """A clone whose marker deletion reached the default branch: a working git reads the mode as off."""
    origin, team = _clone(tmp_path)
    _git(origin, "rm", "-q", f"gates/{GATES_ONLY_MARKER}")
    _git(origin, "commit", "-q", "-m", "operator turns it off")
    _git(team.parent, "pull", "-q", "--ff-only")
    assert not gates_only_mode(team)
    return team


@needs_git
def _system_trusts_every_directory() -> bool:
    """True when git's system config already sets ``safe.directory = *`` (some CI images do)."""
    import shutil
    import subprocess

    git = shutil.which("git")
    if git is None:
        return False
    out = subprocess.run([git, "config", "--system", "--get-all", "safe.directory"], capture_output=True, text=True,
                         check=False)
    return "*" in out.stdout.split()


@pytest.mark.parametrize("failure", ["malformed-home-config", "no-git-on-path", "safe-directory"])
@pytest.mark.parametrize("scenario", ["deleted-locally", "deletion-on-default-branch"])
def test_any_git_failure_keeps_the_mode_on(tmp_path: Path, monkeypatch, capsys, failure: str,
                                           scenario: str) -> None:
    """Where a .git encloses the dir, a git that cannot answer reads as on, whatever the governance evidence."""
    if scenario == "deleted-locally":
        team = _marked_repo(tmp_path)
        (team / GATES_ONLY_MARKER).unlink()
    else:
        team = _off_by_the_default_branch(tmp_path)   # NEGATIVE CONTROL inside: a working git says off
    if failure == "malformed-home-config":
        home = tmp_path / "home"
        home.mkdir()
        (home / ".gitconfig").write_text("[core\n bad")
        monkeypatch.setenv("HOME", str(home))
    elif failure == "no-git-on-path":
        (tmp_path / "empty-bin").mkdir()
        monkeypatch.setenv("PATH", str(tmp_path / "empty-bin"))
    else:
        # A CI runner trusts every directory through its global config (`safe.directory = *`), which would make git
        # answer and turn this failure into a pass. Give git an empty HOME; a system-wide `*` can't be undone here
        # (the scrubbed git reads system config), so then the case is skipped, never passed.
        home = tmp_path / "empty-home"
        home.mkdir()
        monkeypatch.setenv("HOME", str(home))
        monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
        if _system_trusts_every_directory():
            pytest.skip("git's system config sets safe.directory=*, so a different owner can't be simulated")
        monkeypatch.setenv("GIT_TEST_ASSUME_DIFFERENT_OWNER", "1")
    capsys.readouterr()
    assert gates_only_mode(team)
    err = capsys.readouterr().err
    assert "gates-only marker: git failed" in err and "signing-governed" not in err


@needs_git
def test_an_injected_git_config_variable_does_not_reach_the_check(tmp_path: Path, monkeypatch) -> None:
    """The gates-only git runs scrubbed: GIT_CONFIG_GLOBAL and numbered config injection are dropped."""
    team = _off_by_the_default_branch(tmp_path)
    bad = tmp_path / "bad.gitconfig"
    bad.write_text("[core\n bad")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(bad))
    monkeypatch.setenv("GIT_CONFIG_COUNT", "1")
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "core.bare")
    monkeypatch.setenv("GIT_CONFIG_VALUE_0", "true")
    assert not gates_only_mode(team)                    # the variables are ignored: the honest answer stands
    (team / GATES_ONLY_MARKER).parent.mkdir(exist_ok=True)
    _git(team.parent, "checkout", "-q", "HEAD~1", "--", f"gates/{GATES_ONLY_MARKER}")
    _git(team.parent, "rm", "-q", "--cached", f"gates/{GATES_ONLY_MARKER}")
    (team / GATES_ONLY_MARKER).unlink()
    _git(team.parent, "update-ref", "refs/remotes/origin/HEAD", "HEAD~1")   # HEAD~1 still has the marker
    assert gates_only_mode(team)


def test_no_enclosing_git_means_no_ratchet(tmp_path: Path, monkeypatch) -> None:
    """Outside any repository the marker file alone decides, even with git missing."""
    (tmp_path / "empty-bin").mkdir()
    monkeypatch.setenv("PATH", str(tmp_path / "empty-bin"))
    team = _team(tmp_path / "gates", marked=False)
    assert not gates_only_mode(team)
    (team / GATES_ONLY_MARKER).write_text("on\n")
    assert gates_only_mode(team)


def _deletion_without_a_remote(tmp_path: Path) -> tuple[Path, str]:
    team = _marked_repo(tmp_path)
    _git(tmp_path, "rm", "-q", f"gates/{GATES_ONLY_MARKER}")
    _git(tmp_path, "commit", "-q", "-m", "off")
    return team, _git(tmp_path, "rev-parse", "HEAD").strip()


def _history(root: Path, **env: str) -> str:
    return subprocess.run(["git", "-C", str(root), "log", "--all", "-1", "--format=%H", "--",
                           f"gates/{GATES_ONLY_MARKER}"], capture_output=True, text=True,
                          env={**os.environ, **_HERMETIC, **env}).stdout.strip()


@needs_git
@pytest.mark.parametrize("how", ["info-grafts", "graft-file-variable"])
def test_a_graft_cannot_cut_the_markers_history(tmp_path: Path, monkeypatch, how: str) -> None:
    team, deletion = _deletion_without_a_remote(tmp_path)
    assert gates_only_mode(team)                        # no origin/HEAD, history touches the marker
    if how == "info-grafts":
        (tmp_path / ".git" / "info" / "grafts").write_text(deletion + "\n")
        assert _history(tmp_path) == ""                 # SENSITIVITY: plain git no longer sees the marker
    else:
        graft = tmp_path / "grafts"
        graft.write_text(deletion + "\n")
        monkeypatch.setenv("GIT_GRAFT_FILE", str(graft))
        assert _history(tmp_path, GIT_GRAFT_FILE=str(graft)) == ""
    assert gates_only_mode(team)


@needs_git
@pytest.mark.parametrize("base", [None, "refs/elsewhere/"])
def test_a_replace_ref_cannot_cut_the_markers_history(tmp_path: Path, monkeypatch, base: str | None) -> None:
    team, deletion = _deletion_without_a_remote(tmp_path)
    empty_tree = _git(tmp_path, "hash-object", "-t", "tree", "-w", os.devnull).strip()
    fake = _git(tmp_path, "commit-tree", empty_tree, "-m", "fake").strip()
    ref = f"{base or 'refs/replace/'}{deletion}"
    _git(tmp_path, "update-ref", ref, fake)
    env = {"GIT_REPLACE_REF_BASE": base} if base else {}
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    assert _history(tmp_path, **env) == ""              # SENSITIVITY: plain git follows the replacement
    assert gates_only_mode(team)


@needs_git
def test_a_failure_of_only_the_upstream_lookup_keeps_the_mode_on(tmp_path: Path, monkeypatch, capsys) -> None:
    """An @{upstream} lookup that errors (not "no upstream", exit 1) must not drop the upstream's evidence."""
    from agentteams import signing_switch as ss

    team = _off_by_the_default_branch(tmp_path)
    real = ss._git

    def upstream_fails(base, *args, **kw):
        result = real(base, *args, **kw)
        if "@{upstream}" in args:
            return subprocess.CompletedProcess(result.args, 128, "", "fatal: upstream lookup failed")
        return result

    monkeypatch.setattr(ss, "_git", upstream_fails)
    assert gates_only_mode(team)
    assert "upstream lookup failed" in capsys.readouterr().err
    assert not ss._marker_tracked(team, GATES_ONLY_MARKER)   # NEGATIVE CONTROL: the default policy ignores it
