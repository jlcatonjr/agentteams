"""IM Q7: a signed authorization and its verify key count only as merged on the default branch.

Before the fix, ``signed_authorization.read_document`` and ``decision_log._load_verify_key`` read the working copy, so
a key dropped into the store plus an authorization signed with it verified without ever being merged. See
:mod:`agentteams.cli.trust_root_base` for the rule and its Rule 12 analysis.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from agentteams.cli import dev_merge as dm
from agentteams.cli.trust_root_base import TrustRootBaseError, assert_on_default_branch
from tests._trust_root_helpers import commit_main

pytest.importorskip("cryptography")

from tests import test_dev_merge as tdm  # noqa: E402  (its fixtures: a governed project and a signed file)


@pytest.fixture(autouse=True)
def _decisions_verify(stub_ed25519):
    """As in test_dev_merge: decision rows verify by the stub; the authorization file is really Ed25519-signed."""


def _repo(tmp_path: Path) -> Path:
    root = tmp_path / "r"
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    return root


# --- the guard on its own --------------------------------------------------------------------------------------------

def test_a_file_identical_on_the_default_branch_passes(tmp_path):
    root = _repo(tmp_path)
    (root / "k.pem").write_text("key\n")
    commit_main(root)
    assert_on_default_branch(root / "k.pem", what="k")


def test_an_uncommitted_file_is_refused(tmp_path):
    root = _repo(tmp_path)
    (root / "seed").write_text("x")
    commit_main(root)
    (root / "k.pem").write_text("planted\n")
    with pytest.raises(TrustRootBaseError, match="not on the default branch"):
        assert_on_default_branch(root / "k.pem", what="k")


def test_a_working_copy_edit_is_refused(tmp_path):
    root = _repo(tmp_path)
    (root / "k.pem").write_text("key\n")
    commit_main(root)
    (root / "k.pem").write_text("other key\n")
    with pytest.raises(TrustRootBaseError, match="differs from the default branch"):
        assert_on_default_branch(root / "k.pem", what="k")


def test_a_commit_on_another_branch_does_not_count(tmp_path):
    root = _repo(tmp_path)
    (root / "seed").write_text("x")
    commit_main(root)
    subprocess.run(["git", "-C", str(root), "switch", "-q", "-c", "topic"], check=True)
    (root / "k.pem").write_text("planted\n")
    subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@t.invalid", "add", "k.pem"],
                   check=True)
    subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@t.invalid",
                    "-c", "commit.gpgsign=false", "commit", "-qm", "plant"], check=True)
    with pytest.raises(TrustRootBaseError, match="not on the default branch main"):
        assert_on_default_branch(root / "k.pem", what="k")


def test_a_repository_without_a_default_branch_refuses(tmp_path):
    root = _repo(tmp_path)
    (root / "k.pem").write_text("key\n")
    with pytest.raises(TrustRootBaseError, match="fail closed"):
        assert_on_default_branch(root / "k.pem", what="k")


def test_outside_a_git_work_tree_is_refused(tmp_path):
    """Second review, finding 2: deleting a worktree's .git file must not switch the check off."""
    path = tmp_path / "plain" / "k.pem"
    path.parent.mkdir()
    path.write_text("key\n")
    with pytest.raises(TrustRootBaseError, match="not inside a git repository"):
        assert_on_default_branch(path, what="k")


def test_a_gitdir_file_pointing_at_an_attacker_repository_is_refused(tmp_path):
    """Second review, finding 1: a worktree-style .git *file* redirected to a git dir that vouches for the key."""
    evil = _repo(tmp_path / "evil")
    (evil / "k.pem").write_text("planted\n")
    commit_main(evil)
    work = tmp_path / "work"
    work.mkdir()
    (work / "k.pem").write_text("planted\n")
    (work / ".git").write_text(f"gitdir: {evil / '.git'}\n")
    subprocess.run(["git", "-C", str(evil), "config", "core.worktree", str(work)], check=True)
    with pytest.raises(TrustRootBaseError, match="not a directory"):
        assert_on_default_branch(work / "k.pem", what="k")


# --- the reported attack, end to end through the dev-merge authorization --------------------------------------------

def test_a_planted_key_and_authorization_do_not_verify_until_merged(tmp_path):
    """Q7's scenario: key and signed file written into the checkout, never merged, are refused."""
    root, team, private = tdm._project(tmp_path)
    commit_main(root)  # the project as merged: no authorization yet
    _key, public = tdm._keypair()
    planted_private, planted_public = tdm._keypair()
    (team / "references" / "authorized-verify-keys" / "op-2026.pub.pem").write_text(planted_public)
    path = root / dm.AUTH_FILE_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(tdm._doc(planted_private), indent=2))
    problem = tdm._load(root, team).problem or ""
    assert "not on the default branch" in problem


def test_a_planted_key_alone_is_refused_even_with_a_merged_authorization(tmp_path):
    """The authorization is merged, but the key it names was swapped in the working copy."""
    root, team, private = tdm._project(tmp_path)
    tdm._write(root, tdm._doc(private))  # commits the real key and the file
    assert tdm._load(root, team).problem is None
    _p, other_public = tdm._keypair()
    (team / "references" / "authorized-verify-keys" / "op-2026.pub.pem").write_text(other_public)
    assert "the verify key 'op-2026'" in (tdm._load(root, team).problem or "")


# --- adversarial-review bypasses (each failed against the first version of the guard) -------------------------------

def test_a_symlinked_verify_key_is_refused(tmp_path):
    """Finding 1: a symlink in the key store pointing at a planted file inside the store."""
    root, team, private = tdm._project(tmp_path)
    commit_main(root)
    store = team / "references" / "authorized-verify-keys"
    planted_private, planted_public = tdm._keypair()
    (store / "x").write_text(planted_public)
    (store / "op-2026.pub.pem").unlink()
    (store / "op-2026.pub.pem").symlink_to("x")
    path = root / dm.AUTH_FILE_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(tdm._doc(planted_private), indent=2))
    commit_main(root)  # even committed: a symlinked key is never a trust root
    assert tdm._load(root, team).problem


def test_a_nested_repository_does_not_vouch_for_a_trust_root(tmp_path):
    """Finding 2: git init + commit to a local main inside the store, so the store's own repo 'has' the key."""
    root, team, private = tdm._project(tmp_path)
    commit_main(root)
    store = team / "references" / "authorized-verify-keys"
    planted_private, planted_public = tdm._keypair()
    (store / "op-2026.pub.pem").write_text(planted_public)
    subprocess.run(["git", "init", "-q", str(store)], check=True)
    commit_main(store)
    agentteams_dir = root / ".agentteams"
    agentteams_dir.mkdir(exist_ok=True)
    (agentteams_dir / "dev-merge-authorization.json").write_text(json.dumps(tdm._doc(planted_private), indent=2))
    subprocess.run(["git", "init", "-q", str(agentteams_dir)], check=True)
    commit_main(agentteams_dir)
    assert tdm._load(root, team).problem


def test_a_broken_git_dir_refuses_instead_of_skipping(tmp_path):
    """Finding 3: a .git that git cannot read must fail closed, not read as 'not a work tree'."""
    root = _repo(tmp_path)
    (root / "k.pem").write_text("key\n")
    commit_main(root)
    import shutil
    shutil.rmtree(root / ".git")
    (root / ".git").write_text("gitdir: /nonexistent/nowhere\n")
    with pytest.raises(TrustRootBaseError):
        assert_on_default_branch(root / "k.pem", what="k")


def test_a_gitignored_key_names_the_remedy(tmp_path):
    """Consumers whose agents dir is gitignored are told why the key is missing on the default branch."""
    root = _repo(tmp_path)
    (root / ".gitignore").write_text("keys/\n")
    commit_main(root)
    (root / "keys").mkdir()
    (root / "keys" / "k.pub.pem").write_text("key\n")
    with pytest.raises(TrustRootBaseError, match="gitignored here"):
        assert_on_default_branch(root / "keys" / "k.pub.pem", what="k")


def test_a_replace_ref_cannot_substitute_the_committed_blob(tmp_path):
    """Third review, finding 2: refs/replace/<blob> would make cat-file return the attacker's bytes."""
    root = _repo(tmp_path)
    (root / "k.pem").write_text("real\n")
    commit_main(root)
    git = ["git", "-C", str(root)]
    real = subprocess.run([*git, "rev-parse", "main:k.pem"], check=True, capture_output=True, text=True).stdout.strip()
    planted = subprocess.run([*git, "hash-object", "-w", "--stdin"], input="planted\n", check=True,
                             capture_output=True, text=True).stdout.strip()
    subprocess.run([*git, "replace", real, planted], check=True)
    (root / "k.pem").write_text("planted\n")
    with pytest.raises(TrustRootBaseError, match="differs from the default branch"):
        assert_on_default_branch(root / "k.pem", what="k")
