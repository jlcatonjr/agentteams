"""publish.py — collab-watch's unattended poster: the responder's replies and its new-branch push (``autosend``).

Design revision 8 (built on revisions 3 and 7). Off by default and governed-only. The agent the responder starts never
sends anything: it stays credential-free and writes reply files and uncommitted changes in its workspace. After it has
exited 0 before its timeout, :func:`publish_run` (plain code, the same ``respond`` unit and lock) decides what is posted
and pushed with the operator's pinned ``gh``. Every condition is checked before anything is sent; any refusal sends
nothing.

* **P1 run binding** (:func:`record_binding`, :func:`check_binding`): before the agent starts, the run id, HEAD, a
  ``git status`` digest, a ``for-each-ref`` digest and a copy of the batch are written to the state directory, a dirty
  workspace is refused, and a fresh ``replies/<run-id>/`` is made. Publishing refuses if HEAD or any ref moved.
* **P2 targets** (:func:`_reply_target`): a reply names a batch entry id; the poster takes the repository, kind and
  number from the state-dir copy of the batch. A commit entry gets no comment.
* **P3 reading** (:func:`read_ws_file`): each reply file and each changed file is opened once, without following a
  symlink in any path component, size-capped; those exact bytes are checked, hashed and sent.
* **P4 git isolation** (:class:`PosterGit`): a poster-owned bare repository under the state directory, git with no
  system or global config, no fsmonitor and no hooks; the parent is fetched from the literal
  ``https://github.com/<owner>/<repo>.git``; blobs are written with ``hash-object -w --stdin --no-filters``; the push
  goes to ``refs/heads/collab-watch/<run-id>`` with ``--no-verify``, never forced, refused when the ref exists; the
  token reaches git only through ``credential.helper=!<pinned gh> auth git-credential``.
* **P5 paths and content** (:func:`check_change_path`, :func:`collect_changes`): dot-paths, agent-instruction files,
  CI files, ``CODEOWNERS``, the integrity manifest, symlinks, gitlinks, executables, mode changes, files over 1 MiB,
  more than 50 files or 2,000 changed lines, non-UTF-8 text and content-scan hits are refused.
* **P6 CI gate** (:func:`check_workflow`, :func:`check_ci`): every workflow in the parent's ``.github/workflows`` must
  parse, no ``push``, ``create`` or ``workflow_run`` trigger may match ``collab-watch/**``, no ``self-hosted`` runner;
  other CI systems' files in the parent refuse.
* **P7 visibility** (:func:`check_visibility`): nothing goes to a public repository from a private workspace.
* **P8 threads** (:func:`check_thread`): one automatic reply per thread unless a later comment by someone other than
  the operator, not ending with the disclosure line, exists; a truncated comment read refuses.
* **P9 caps** (:class:`Ledger`): comments a day and per target, pushes a day and per repository, and a sent-digest
  ledger, raised and saved before ``gh`` or ``git push`` runs; an unreadable ledger refuses.
* **P10 grant and anchor** (:func:`authorize_repo`, :func:`activate`): the operator's registered Ed25519 grant
  ``collab-autosend-target:<owner>/<repo>:<manifest sha256>`` (and ``collab-send-target``), the HALT set, and the
  anchor the operator-terminal ``autosend-activate`` writes into the user verify-key store.

Stated limit (revision 3 F): an agent that runs unsandboxed, or can read the operator's Ed25519 private key, can defeat
the binding. Integrity-pinned. Stdlib only.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import stat
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from agentteams.collab_watch.budget import FetchError, NotSent
from agentteams.collab_watch.clock import iso, utc_now
from agentteams.collab_watch.sanitize import clean_line
from agentteams.collab_watch.publish_git import (
    ANCHOR_NAME,
    BRANCH_PREFIX,
    DISCLOSURE,
    DISCLOSURE_SUFFIX,
    MAX_REPLIES,
    MAX_REPLY_BODY,
    MAX_REPLY_FILE,
    REPLY_NAME_RE,
    RUN_ID_RE,
    SECTION_URL_RE,
    SHA_RE,
    PosterGit,
    PublishError,
    branch_exists,
    build_commit,
    check_ci,
    collect_changes,
    fetch_parent,
    git_ok,
    github_url,
    push_branch,
    read_ws_file,
)
from agentteams.collab_watch.state import append_private, write_private
from agentteams.collab_watch.workspace import (
    WORKSPACE_SUBDIR,
    GitRunner,
    RespondError,
    check_workspace,
    checked_git,
    private_dir,
    run_git,
)


# ------------------------------------------------------------------------------------------------- P1 run binding
def new_run_id(now: datetime) -> str:
    """A fresh run id: the run's compact timestamp and eight random hex digits.

    Args:
        now: The run's time.

    Returns:
        ``YYYY-MM-DDTHHMMSSZ-xxxxxxxx``.

    Raises:
        Nothing.
    """
    return f"{iso(now).replace(':', '')}-{secrets.token_hex(4)}"


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()


def workspace_state(workspace: Path, git: GitRunner) -> dict[str, str]:
    """HEAD, ``git status``, and the digests of ``git for-each-ref`` and the index (``git ls-files -s``).

    Args:
        workspace: The workspace.
        git: The workspace git runner (``(args, cwd) -> (rc, stdout)``).

    Returns:
        ``{"head", "refs_sha256", "index_sha256", "status"}``.

    Raises:
        PublishError: A git command fails.
    """
    status = git_ok(git, ["status", "--porcelain=v1", "-z", "--untracked-files=all", "--no-renames",
                          "--ignore-submodules=all"], workspace, "status")
    head = git_ok(git, ["rev-parse", "--verify", "HEAD"], workspace, "rev-parse").strip()
    refs = git_ok(git, ["for-each-ref", "--format=%(objectname) %(refname)"], workspace, "for-each-ref")
    sym = git(["symbolic-ref", "-q", "HEAD"], workspace)[1].strip()
    index = git_ok(git, ["ls-files", "-s", "-z"], workspace, "ls-files")
    return {"head": head, "refs_sha256": _digest(refs + "\n" + sym), "index_sha256": _digest(index),
            "status": status}


def record_binding(state_dir: Path, workspace: Path, run_id: str, batch: list[dict[str, Any]],
                   git: GitRunner) -> Path:
    """Record the run before the agent starts (P1) and make its fresh replies directory.

    Args:
        state_dir: The vetted state directory.
        workspace: The workspace (already checked).
        run_id: :func:`new_run_id`.
        batch: The batch entries the agent is given.
        git: The workspace git runner.

    Returns:
        The run's replies directory in the workspace.

    Raises:
        PublishError: The run id is malformed, the workspace is dirty, git fails, or the replies directory exists or
            is unsafe.
        OSError: A file can't be written.
    """
    if not RUN_ID_RE.match(run_id):
        raise PublishError(f"malformed run id {run_id!r}")
    ws = workspace_state(workspace, git)
    if ws["status"]:
        raise PublishError("the workspace has uncommitted changes; autosend runs the agent only in a clean "
                           "workspace, so everything it pushes is its own")
    if not SHA_RE.match(ws["head"]):
        raise PublishError("the workspace's HEAD is not a commit")
    replies = private_dir(workspace / WORKSPACE_SUBDIR / "replies", PublishError)
    run_dir = replies / run_id
    os.mkdir(run_dir, 0o700)   # FileExistsError: never reuse a directory the agent could have prepared
    runs = private_dir(Path(state_dir) / "respond" / "runs", PublishError)
    binding = {"version": 1, "run_id": run_id, "head": ws["head"], "index_sha256": ws["index_sha256"],
               "refs_sha256": ws["refs_sha256"], "workspace": str(workspace), "batch": batch}
    write_private(runs, f"{run_id}.json", json.dumps(binding, sort_keys=True))
    return run_dir


def load_binding(state_dir: Path, run_id: str) -> dict[str, Any]:
    """Read a run's binding from the state directory, without following a symlink.

    Args:
        state_dir: The vetted state directory.
        run_id: The run id.

    Returns:
        The binding.

    Raises:
        PublishError: It is missing, unreadable or malformed.
    """
    from agentteams.atomicio import read_regular_nofollow

    if not RUN_ID_RE.match(run_id):
        raise PublishError(f"malformed run id {run_id!r}")
    try:
        data = json.loads(read_regular_nofollow(Path(state_dir) / "respond" / "runs" / f"{run_id}.json", 1 << 20))
    except (OSError, ValueError) as exc:
        raise PublishError(f"the run's binding can't be read ({type(exc).__name__})") from exc
    if (not isinstance(data, dict) or data.get("run_id") != run_id or not isinstance(data.get("batch"), list)
            or not all(isinstance(data.get(k), str) for k in ("head", "refs_sha256", "index_sha256", "workspace"))):
        raise PublishError("the run's binding is malformed")
    return data


def check_binding(binding: dict[str, Any], workspace: Path, git: GitRunner) -> None:
    """Refuse when HEAD, any ref or the index changed while the agent ran (P1).

    Args:
        binding: :func:`load_binding`.
        workspace: The workspace.
        git: The workspace git runner.

    Raises:
        PublishError: The workspace differs from the binding's, or HEAD or a ref changed.
    """
    if str(workspace) != binding["workspace"]:
        raise PublishError("the run's binding names another workspace")
    now = workspace_state(workspace, git)
    if now["head"] != binding["head"]:
        raise PublishError("HEAD moved while the agent ran")
    if now["refs_sha256"] != binding["refs_sha256"]:
        raise PublishError("a ref changed while the agent ran (commit, branch, fetch or tag); nothing is published")
    if now["index_sha256"] != binding["index_sha256"]:
        raise PublishError("the index changed while the agent ran (add, rm or update-index); nothing is published")


# ----------------------------------------------------------------------------------- P7 visibility, P8 threads
def repo_private(gh: Any, repo: str) -> bool:
    """Whether *repo* is private, read with ``GET repos/<owner>/<repo>`` (P7).

    Args:
        gh: The gh backend.
        repo: ``owner/name``.

    Returns:
        True for a private or internal repository.

    Raises:
        PublishError: The read fails or the reply holds no visibility.
    """
    try:
        r = gh.get(repo, "")
    except FetchError as exc:
        raise PublishError(f"{repo}'s visibility can't be read ({exc})") from exc
    body = r.body if r.status == 200 else None
    if not isinstance(body, dict) or not isinstance(body.get("private"), bool):
        raise PublishError(f"{repo}'s visibility can't be read (HTTP {r.status})")
    return body["private"] or body.get("visibility") in ("private", "internal")


def check_visibility(workspace_private: bool, target_private: bool, target: str) -> None:
    """Refuse sending to a public repository from a private workspace (P7).

    Args:
        workspace_private: The workspace's repository is private.
        target_private: The target repository is private.
        target: The target, for the message.

    Raises:
        PublishError: The workspace is private and the target public.
    """
    if not isinstance(workspace_private, bool) or not isinstance(target_private, bool):
        raise PublishError("a repository's visibility is unknown; refused")
    if workspace_private and not target_private:
        raise PublishError(f"{target} is public and the workspace's repository is private; refused")


def is_automatic(body: Any) -> bool:
    """Whether a comment body ends with the disclosure line (such a comment is never a human reply, P8).

    Args:
        body: The comment's body.

    Returns:
        True when it ends with :data:`DISCLOSURE`.

    Raises:
        Nothing.
    """
    return isinstance(body, str) and body.rstrip().endswith(DISCLOSURE)


def check_thread(gh: Any, cfg: dict[str, Any], target: dict[str, Any], last_post: str | None) -> None:
    """One automatic reply per thread unless a later human comment exists (P8).

    Args:
        gh: The gh backend.
        cfg: The validated config (``operator``).
        target: ``{"repo", "kind", "number"}``.
        last_post: When the poster last replied in this thread (``YYYY-MM-DDTHH:MM:SSZ``), or None.

    Raises:
        PublishError: The poster replied before and no later comment by someone other than the operator, not
            ending with the disclosure line, exists; or the comment read failed or hit its page cap.
    """
    if last_post is None:
        return
    from agentteams.collab_watch.activity import list_since

    listings = [("issues/comments", "issue_url", f"/issues/{target['number']}")]
    if target["kind"] == "pull":
        listings.append(("pulls/comments", "pull_request_url", f"/pulls/{target['number']}"))
    for path, key, suffix in listings:
        try:
            items, truncated = list_since(gh, target["repo"], f"{path}?since={last_post}&per_page=100")
        except FetchError as exc:
            raise PublishError(f"the thread's comments can't be read ({exc})") from exc
        if truncated:
            raise PublishError("the thread's comment read hit its page cap; refused")
        for it in items:
            login = (it.get("user") or {}).get("login") if isinstance(it.get("user"), dict) else None
            created = it.get("created_at")
            if (isinstance(it.get(key), str) and it[key].endswith(suffix) and isinstance(login, str)
                    and login.casefold() != cfg["operator"].casefold() and not login.endswith("[bot]")
                    and isinstance(created, str) and created > last_post and not is_automatic(it.get("body"))):
                return
    raise PublishError(f"already replied automatically in {target['repo']} #{target['number']}, and no one has "
                       "replied since; refused")


# ------------------------------------------------------------------------------------------------------- P9 caps
class Ledger:
    """The poster's day counts, sent digests and per-thread last posts, in ``respond/autosend.json`` (P9)."""

    def __init__(self, rdir: Path) -> None:
        """Load the ledger.

        Args:
            rdir: The responder's directory.

        Raises:
            PublishError: The file exists but can't be read or is malformed (fail closed).
        """
        from agentteams.atomicio import read_regular_nofollow

        self.rdir = rdir
        path = rdir / "autosend.json"
        if not os.path.lexists(path):
            self.data: dict[str, Any] = {"days": {}, "sent": [], "threads": {}}
            return
        try:
            data = json.loads(read_regular_nofollow(path, 1 << 20))
        except (OSError, ValueError) as exc:
            raise PublishError(f"the autosend ledger can't be read ({type(exc).__name__}); refused") from exc
        if (not isinstance(data, dict) or not isinstance(data.get("days"), dict)
                or not isinstance(data.get("sent"), list) or not isinstance(data.get("threads"), dict)):
            raise PublishError("the autosend ledger is malformed; refused")
        self.data = data

    def day(self, day: str) -> dict[str, Any]:
        """The counts for *day*, created empty.

        Args:
            day: ``YYYY-MM-DD``.

        Returns:
            ``{"comments", "pushes", "targets", "push_targets"}``.

        Raises:
            PublishError: The stored counts are malformed.
        """
        d = self.data["days"].setdefault(day, {"comments": 0, "pushes": 0, "targets": {}, "push_targets": {}})
        if (not isinstance(d, dict) or not isinstance(d.get("comments"), int) or not isinstance(d.get("pushes"), int)
                or not isinstance(d.get("targets"), dict) or not isinstance(d.get("push_targets"), dict)):
            raise PublishError("the autosend ledger is malformed; refused")
        return d

    def save(self) -> None:
        """Write the ledger (0600), keeping 14 days and the last 1000 digests.

        Raises:
            OSError: The write fails.
        """
        self.data["days"] = dict(sorted(self.data["days"].items())[-14:])
        self.data["sent"] = self.data["sent"][-1000:]
        write_private(self.rdir, "autosend.json", json.dumps(self.data, sort_keys=True))


def check_caps(cfg: dict[str, Any], d: dict[str, Any], comments: list[str], push_repo: str | None) -> None:
    """Refuse when this run's comments or push would pass a daily cap (P9).

    Args:
        cfg: The validated config.
        d: The day's counts (:meth:`Ledger.day`).
        comments: The target keys of this run's comments.
        push_repo: The repository pushed to, or None.

    Raises:
        PublishError: A cap would be passed.
    """
    a = cfg["autosend"]
    if d["comments"] + len(comments) > a["max_per_day"]:
        raise PublishError(f"the daily cap of {a['max_per_day']} automatic comments would be passed")
    for key in set(comments):
        if d["targets"].get(key, 0) + comments.count(key) > a["max_per_target_per_day"]:
            raise PublishError(f"the daily cap of {a['max_per_target_per_day']} automatic comments on {key} would "
                               "be passed")
    if push_repo is not None:
        if d["pushes"] + 1 > a["max_push_per_day"]:
            raise PublishError(f"the daily cap of {a['max_push_per_day']} automatic pushes would be passed")
        if d["push_targets"].get(push_repo.lower(), 0) + 1 > a["max_push_per_target_per_day"]:
            raise PublishError(f"the daily cap of {a['max_push_per_target_per_day']} automatic pushes to "
                               f"{push_repo} would be passed")


# ------------------------------------------------------------------------------------------- P10 grant and anchor
def _pem_sha256(governance_dir: Path, key_id: str) -> str:
    from agentteams.atomicio import read_regular_nofollow

    if not re.match(r"^[A-Za-z0-9._-]{1,64}\Z", key_id or ""):
        raise PublishError("the grant names no usable key id")
    path = governance_dir / "references" / "authorized-verify-keys" / f"{key_id}.pub.pem"
    try:
        return hashlib.sha256(read_regular_nofollow(path, 65536)).hexdigest()
    except OSError as exc:
        raise PublishError(f"the grant's verify key can't be read ({type(exc).__name__})") from exc


def authorize_repo(cfg: dict[str, Any], repo: str, manifest_sha256: str | None, now: datetime) -> None:
    """The P10 check for one repository: anchor, governance dir, registered grant, key id and key bytes.

    Order (revision 3 C): read the anchor; the config's ``governance_dir`` must resolve to the anchor's; the HALT set
    and the registered grants (:func:`agentteams.cli.collab_send_gate.check_autosend`) for exactly this snapshot's
    manifest sha256; the grant's key id and its PEM's sha256 must equal the anchor's.

    Args:
        cfg: The validated config (from the verified snapshot).
        repo: ``owner/name``.
        manifest_sha256: The verified snapshot's manifest sha256.
        now: The run's time.

    Raises:
        PublishError: Any of those checks refuses.
    """
    from agentteams import user_verify_keys
    from agentteams.cli.collab_send_gate import CollabGateError, check_autosend

    if not manifest_sha256:
        raise PublishError("autosend runs only from the installed snapshot (--snapshot-sha256)")
    gov = cfg.get("governance_dir")
    if not gov:
        raise PublishError("autosend needs governance_dir")
    try:
        anchor = user_verify_keys.read_anchor(ANCHOR_NAME)
    except RuntimeError as exc:
        raise PublishError(f"the autosend anchor fails its custody check ({exc})") from exc
    if anchor is None:
        raise PublishError("no autosend anchor; the operator runs autosend-activate at their terminal")
    real = Path(os.path.realpath(gov))
    if anchor.get("governance_dir") != str(real):
        raise PublishError("the config's governance_dir is not the one the operator activated autosend for")
    try:
        entry = check_autosend(real, repo, manifest_sha256, now=now)
    except CollabGateError as exc:
        raise PublishError(str(exc)) from exc
    key_id = str(entry.get("decision_key_id") or "")
    if key_id != anchor.get("key_id"):
        raise PublishError("the autosend grant was signed with a key other than the anchor's")
    if _pem_sha256(real, key_id) != anchor.get("pem_sha256"):
        raise PublishError("the anchor's verify key changed since autosend-activate")


def activate(cfg: dict[str, Any], repo: str, manifest_sha256: str | None, *,
             session: Callable[[], str | None] | None = None, isatty: Callable[[], bool] | None = None,
             now: datetime | None = None) -> str:
    """``autosend-activate``: spend and register the operator's grants for *repo* and write the anchor (operator only).

    Args:
        cfg: The validated config (the snapshot's).
        repo: ``owner/name``; it must be a watched repository.
        manifest_sha256: The verified snapshot's manifest sha256.
        session: The agent-session detector (tests).
        isatty: The terminal check (tests).
        now: Reference time (default now).

    Returns:
        A line naming what was activated.

    Raises:
        PublishError: Not the operator at a terminal, no snapshot, an unwatched repository, no governance dir, a
            refused grant, or an anchor for another governance dir or key.
    """
    from agentteams import user_verify_keys
    from agentteams.cli.collab_send_gate import CollabGateError, activate_autosend
    from agentteams.collab_watch.terminal import OperatorRefused, check_operator_terminal

    try:
        check_operator_terminal(session, isatty)
    except OperatorRefused as exc:
        raise PublishError(str(exc)) from exc
    if not manifest_sha256:
        raise PublishError("run autosend-activate with the installed snapshot (--snapshot, --snapshot-sha256)")
    if not any(r["slug"].casefold() == repo.casefold() for r in cfg["repos"]):
        raise PublishError(f"{repo} is not a watched repository")
    if not cfg.get("governance_dir"):
        raise PublishError("the config sets no governance_dir")
    real = Path(os.path.realpath(cfg["governance_dir"]))
    try:
        entry = activate_autosend(real, repo, manifest_sha256, now=now or utc_now())
        old = user_verify_keys.read_anchor(ANCHOR_NAME)
    except (CollabGateError, RuntimeError) as exc:
        raise PublishError(str(exc)) from exc
    key_id = str(entry.get("decision_key_id") or "")
    doc = {"version": 1, "governance_dir": str(real), "key_id": key_id, "pem_sha256": _pem_sha256(real, key_id)}
    if old is not None and {k: old.get(k) for k in doc} != doc:
        raise PublishError("an autosend anchor for another governance dir or key exists; remove it yourself first "
                           "if the change is intended")
    try:
        user_verify_keys.write_anchor(ANCHOR_NAME, doc)
    except (RuntimeError, OSError) as exc:
        raise PublishError(f"the anchor can't be written ({exc})") from exc
    return f"autosend activated for {repo} (snapshot {manifest_sha256[:12]}, key {key_id})"


# ---------------------------------------------------------------------------------------------- P2, comments
def _reply_target(binding: dict[str, Any], cfg: dict[str, Any], entry_id: Any) -> dict[str, Any]:
    """The comment target a reply may use: an issue or pull request entry of this run's batch (P2)."""
    entry = next((e for e in binding["batch"] if isinstance(e, dict) and e.get("id") == entry_id), None)
    if entry is None:
        raise PublishError(f"a reply names {clean_line(entry_id, 80)!r}, which is not in this run's batch")
    number, repo, url = entry.get("number"), entry.get("repo"), entry.get("url")
    m = SECTION_URL_RE.match(url) if isinstance(url, str) else None
    if (entry.get("kind") == "commit" or not isinstance(number, int) or isinstance(number, bool) or m is None
            or m.group(1).casefold() != str(repo).casefold() or int(m.group(3)) != number):
        raise PublishError(f"batch entry {clean_line(entry_id, 80)!r} is not an issue or pull request; a commit "
                           "gets no comment")
    if not any(r["slug"].casefold() == str(repo).casefold() for r in cfg["repos"]):
        raise PublishError(f"{repo} is not a watched repository")
    return {"repo": repo, "kind": "pull" if m.group(2) == "pull" else "issue", "number": number}


_LINKISH = (re.compile(r"(?i)!\["), re.compile(r"(?i)<\s*img\b"),
            re.compile(r"(?i)\b(?:mailto|data|javascript|file|ftp|ssh|git|vbscript)\s*:"),
            re.compile(r"(?i)\b[a-z][a-z0-9+.-]{0,20}://(?!(?:www\.)?github\.com[/\s]|(?:www\.)?github\.com\Z)"),
            re.compile(r"(?i)(?<![a-z0-9.-])www\.(?!github\.com\b)"),
            re.compile(r"[A-Za-z0-9._%+-]@[A-Za-z0-9-]+\.[A-Za-z]"))


def check_reply_body(body: str) -> None:
    """The poster's body rule on top of :func:`agentteams.collab_watch.drafts.check_draft` (revision 2, 5).

    Args:
        body: The agent's body, before the poster's suffix.

    Raises:
        PublishError: It is empty or over :data:`MAX_REPLY_BODY` bytes, carries the disclosure line itself, or holds
            an image, an e-mail address, a ``www.`` or non-GitHub URL, or a non-web scheme.
    """
    if not isinstance(body, str) or not body.strip():
        raise PublishError("a reply's body is empty")
    if len(body.encode("utf-8")) > MAX_REPLY_BODY:
        raise PublishError(f"a reply's body is larger than {MAX_REPLY_BODY} bytes")
    if DISCLOSURE.casefold()[:40] in body.casefold():
        raise PublishError("a reply carries the disclosure line itself; the poster adds it")
    for rx in _LINKISH:
        m = rx.search(body)
        if m:
            raise PublishError(f"a reply holds {clean_line(m.group(0), 40)!r}: no image, e-mail, or link other than "
                               "an allowed target's GitHub page")


def read_replies(run_dir: Path) -> list[dict[str, Any]]:
    """Every reply file of the run, each read once without following a symlink (P3).

    Args:
        run_dir: ``replies/<run-id>`` in the workspace.

    Returns:
        The parsed replies, each ``{"entry", "recipients", "body", "name"}``.

    Raises:
        PublishError: The directory is unsafe, a file is misnamed, not regular, too large, malformed, or there are
            more than :data:`MAX_REPLIES`.
    """
    try:
        st = os.lstat(run_dir)
    except FileNotFoundError:
        return []
    except OSError as exc:
        raise PublishError(f"the run's replies directory can't be read ({type(exc).__name__})") from exc
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.geteuid():
        raise PublishError("the run's replies directory is a symlink, not a directory, or not the user's own")
    try:
        names = sorted(os.listdir(run_dir))
    except OSError as exc:
        raise PublishError(f"the run's replies directory can't be listed ({type(exc).__name__})") from exc
    if len(names) > MAX_REPLIES:
        raise PublishError(f"more than {MAX_REPLIES} reply files")
    out = []
    for name in names:
        if not REPLY_NAME_RE.match(name):
            raise PublishError(f"reply file {clean_line(name, 80)!r}: names are <word>.json")
        f = read_ws_file(run_dir, name, MAX_REPLY_FILE)
        if f.kind != "file" or f.size > MAX_REPLY_FILE:
            raise PublishError(f"reply file {name} is not a regular file of at most {MAX_REPLY_FILE} bytes")
        try:
            doc = json.loads(f.data.decode("utf-8"))
        except ValueError as exc:
            raise PublishError(f"reply file {name} is not UTF-8 JSON") from exc
        if (not isinstance(doc, dict) or set(doc) != {"entry", "recipients", "body"}
                or not isinstance(doc["recipients"], list) or not isinstance(doc["body"], str)):
            raise PublishError(f'reply file {name} must be {{"entry", "recipients", "body"}}')
        out.append({**doc, "name": name})
    return out


# ------------------------------------------------------------------------------------------------- the publish
@dataclass
class PublishDeps:
    """What :func:`publish_run` reaches out through (tests pass doubles)."""

    gh: Any = None
    url_for: Callable[[str], str] = github_url
    authorize: Callable[[dict[str, Any], str, str | None, datetime], None] = authorize_repo
    git_exe: str | None = None
    git_runner: Callable[..., tuple[int, bytes, bytes]] | None = None


def _origin_repo(cfg: dict[str, Any], workspace: Path, git: GitRunner) -> str:
    rc, out = git(["config", "--local", "--get", "remote.origin.url"], workspace)
    m = re.match(r"^https://github\.com/([^/\s]+/[^/\s]+?)(?:\.git)?/?\Z", out.strip()) if rc == 0 else None
    repo = next((r["slug"] for r in cfg["repos"] if m and r["slug"].casefold() == m.group(1).casefold()), None)
    if repo is None:
        raise PublishError("the workspace's origin is not https://github.com/<owner>/<repo> for a watched repository")
    return repo


def _gh(cfg: dict[str, Any], deps: PublishDeps) -> Any:
    if deps.gh is not None:
        return deps.gh
    from agentteams.collab_watch.fetch import GhBackend

    g = cfg["backends"].get("gh")
    if not g or not g["sha256"]:
        raise PublishError("autosend needs backends.gh with its sha256 pin")
    return GhBackend(g["path"], sha256=g["sha256"], env=g["env"])


def _audit(rdir: Path, record: dict[str, Any]) -> None:
    """Append one audit line; a failure is reported on stderr and never stops the posts that follow."""
    try:
        append_private(rdir / "autosend-audit.jsonl", json.dumps(record, sort_keys=True))
    except OSError as exc:
        print(f"collab-watch autosend: the audit line was not written ({type(exc).__name__}): "
              f"{clean_line(json.dumps(record, sort_keys=True), 300)}", file=sys.stderr)


def publish_run(cfg: dict[str, Any], state_dir: Path, run_id: str, *, manifest_sha256: str | None,
                now: datetime | None = None, git: GitRunner | None = None,
                deps: PublishDeps | None = None) -> dict[str, Any]:
    """Publish one finished responder run, or refuse (the module docstring gives every condition).

    Called by :func:`agentteams.collab_watch.respond.run_respond` only after the agent exited 0 before its timeout,
    under the responder's lock.

    Args:
        cfg: The validated config (from the verified snapshot).
        state_dir: The vetted state directory.
        run_id: The run id recorded by :func:`record_binding`.
        manifest_sha256: The verified snapshot's manifest sha256.
        now: The time (default now).
        git: The workspace git runner (default :func:`agentteams.collab_watch.workspace.run_git`); every call after
            the first check is wrapped by :func:`agentteams.collab_watch.workspace.checked_git`.
        deps: Doubles for gh, the URL builder, the grant check and git.

    Returns:
        ``{"outcome": "ok"|"nothing"|"refused"|"failed", "comments": n, "branch": name or None, "reason"?}``.

    Raises:
        TypeError: The config, run id or time has the wrong type.
        OSError: The ledger can't be written.
    """
    from agentteams.collab_watch import writes
    from agentteams.collab_watch.drafts import DraftError, check_draft
    from agentteams.collab_watch.proc import check_executable

    if not isinstance(cfg, dict) or not isinstance(cfg.get("autosend"), dict) or not isinstance(run_id, str):
        raise TypeError("publish_run needs a validated config and a run id")
    if now is not None and not isinstance(now, datetime):
        raise TypeError("now must be a datetime")
    deps, now = deps or PublishDeps(), now or utc_now()
    rdir = Path(state_dir) / "respond"
    result: dict[str, Any] = {"outcome": "refused", "comments": 0, "branch": None}
    try:
        if not cfg["autosend"]["enabled"]:
            raise PublishError("autosend is off")
        binding = load_binding(state_dir, run_id)
        workspace = Path(binding["workspace"])
        check_workspace(workspace, git or run_git)   # the agent may have edited .git/config
        git = checked_git(workspace, git or run_git)   # and the config is re-checked before every later call
        check_binding(binding, workspace, git)
        replies = read_replies(workspace / WORKSPACE_SUBDIR / "replies" / run_id)
        changes = collect_changes(workspace, binding["head"], git)
        if changes and not cfg["autosend"]["push"]:
            raise PublishError("the agent changed files but autosend.push is off; nothing is published (the operator "
                               "reviews the workspace)")
        if not replies and not changes:
            result["outcome"] = "nothing"
            return result
        gh = _gh(cfg, deps)
        origin = _origin_repo(cfg, workspace, git)
        ws_private = repo_private(gh, origin)
        branch = f"{BRANCH_PREFIX}{run_id}" if changes else None
        targets, seen = [], set()
        for rep in replies:
            t = _reply_target(binding, cfg, rep["entry"])
            key = f"{t['repo'].lower()}#{t['number']}"
            if key in seen:
                raise PublishError(f"two replies to {key} in one run")
            seen.add(key)
            check_reply_body(rep["body"])
            note = f"\n\nProposed changes are on the new branch `{branch}`." if branch else ""
            body = rep["body"].rstrip() + note + DISCLOSURE_SUFFIX
            check_draft(cfg, t, rep["recipients"], body)
            targets.append((t, key, body.encode("utf-8"), rep["recipients"]))
        repos = {t["repo"] for t, *_ in targets} | ({origin} if changes else set())
        for repo in sorted(repos):
            deps.authorize(cfg, repo, manifest_sha256, now)
        for t, *_ in targets:
            check_visibility(ws_private, repo_private(gh, t["repo"]) if t["repo"] != origin else ws_private, t["repo"])
        ledger = Ledger(rdir)
        from agentteams.collab_watch.drafts import clearance_digest

        digests = []
        for t, key, data, recipients in targets:
            check_thread(gh, cfg, t, ledger.data["threads"].get(key))
            digest = clearance_digest(t, recipients, data)
            if digest in ledger.data["sent"]:
                raise PublishError(f"this reply to {key} was sent before")
            digests.append(digest)
        day = ledger.day(now.strftime("%Y-%m-%d"))
        check_caps(cfg, day, [k for _, k, *_ in targets], origin if changes else None)
        sha = ""
        pg = None
        if changes:
            gh_exe = check_executable(gh.path, gh.sha256)
            pg = PosterGit(rdir / "publish.git", gh_exe, gh.run_env(), git_exe=deps.git_exe, runner=deps.git_runner)
            url = deps.url_for(origin)
            parent = fetch_parent(pg, url)
            if parent != binding["head"]:
                raise PublishError("the remote's default branch is not the commit the agent started from; the push "
                                   "is refused (update the workspace)")
            check_ci(pg, parent)
            sha = build_commit(pg, parent, changes, run_id, (cfg["autosend"]["author_name"],
                                                             cfg["autosend"]["author_email"]))
            if not sha:
                raise PublishError("the changes leave the default branch's tree unchanged; nothing to push")
            if branch_exists(pg, url, branch or ""):
                raise PublishError(f"{branch} already exists on the remote; refused")
    except (PublishError, DraftError, RespondError, FetchError) as exc:
        result["reason"] = clean_line(str(exc), 400)
        return result
    # Counts, digests and threads are raised and saved before git push or gh runs: a crash can't exceed a cap.
    stamp = iso(now)
    day["comments"] += len(targets)
    for _, key, *_ in targets:
        day["targets"][key] = day["targets"].get(key, 0) + 1
        ledger.data["threads"][key] = stamp
    ledger.data["sent"] += digests
    if changes:
        day["pushes"] += 1
        day["push_targets"][origin.lower()] = day["push_targets"].get(origin.lower(), 0) + 1
    ledger.save()
    try:
        if changes and pg is not None and branch:
            deps.authorize(cfg, origin, manifest_sha256, now)   # a HALT may have landed since the checks
            push_branch(pg, deps.url_for(origin), sha, branch)
            result["branch"] = branch
            _audit(rdir, {"ts": stamp, "run": run_id, "push": f"{origin}:{branch}", "commit": sha,
                          "files": len(changes)})
        for t, key, data, _r in targets:
            deps.authorize(cfg, t["repo"], manifest_sha256, now)
            writes.post_comment(gh, t["repo"], t["kind"], t["number"], data)
            result["comments"] += 1
            _audit(rdir, {"ts": stamp, "run": run_id, "comment": key,
                          "body_sha256": hashlib.sha256(data).hexdigest()})
    except (PublishError, NotSent, FetchError) as exc:
        result.update(outcome="failed", reason=clean_line(str(exc), 400))
        return result
    result["outcome"] = "ok"
    return result
