"""writes.py — collab-watch's only two GitHub writes, both through the operator's sha256-checked ``gh``.

* :func:`post_issue` opens the tracking issue (``gh api --method POST repos/TEAM/issues``). Its only caller is
  :func:`agentteams.collab_watch.outputs.file_tracking_issue`, which first checks the target, the daily cap and
  the agent session.
* :func:`post_comment` posts a notice draft (``gh {pr|issue} comment N --repo OWNER/REPO --body-file -``), with the
  body on stdin from the exact bytes the sender checked: no file is read between the check and the post. Its callers
  are :func:`agentteams.collab_watch.send.send_draft`, after the operator's clearance is spent, and the unattended
  poster :func:`agentteams.collab_watch.publish.publish_run`, after its checks pass and its caps are raised.

Both run gh by its resolved absolute path after :func:`agentteams.collab_watch.proc.check_executable`, with
:meth:`~agentteams.collab_watch.fetch.GhBackend.run_env` (``GH_PROMPT_DISABLED=1``, never ``GH_DEBUG``). Every read
stays in :mod:`agentteams.collab_watch.fetch`. Integrity-pinned. Stdlib only.
"""

from __future__ import annotations

from agentteams.collab_watch.budget import FetchError, NotSent
from agentteams.collab_watch.config import SLUG_RE, TARGET_KINDS
from agentteams.collab_watch.fetch import GhBackend, parse_json
from agentteams.collab_watch.proc import check_executable, scrub_stderr


def _exe(gh: GhBackend, *, pinned: bool) -> str:
    if not isinstance(gh, GhBackend):
        raise NotSent("writes go only through the gh backend")
    if pinned and gh.sha256 is None:
        raise NotSent("this write needs backends.gh.sha256 set")
    try:
        return check_executable(gh.path, gh.sha256)
    except FetchError as exc:
        raise NotSent(str(exc)) from exc


def post_issue(gh: GhBackend, repo: str, title: str, body: str) -> int:
    """Open one issue: ``gh api --method POST repos/REPO/issues``.

    Args:
        gh: The gh backend.
        repo: The team's own repository (checked by the caller).
        title: The issue title.
        body: The issue body.

    Returns:
        The new issue's number.

    Raises:
        NotSent: The slug is invalid or gh fails its checks: nothing was sent.
        FetchError: gh fails after starting, or the reply holds no issue number (the issue may exist).
    """
    if not isinstance(repo, str) or not SLUG_RE.match(repo):
        raise NotSent("issue target refused")
    exe = _exe(gh, pinned=False)
    rc, out, err = gh.runner([exe, "api", "--method", "POST", f"repos/{repo}/issues",
                              "-f", f"title={title}", "-f", f"body={body}"], gh.run_env())
    if rc != 0:
        raise FetchError(f"gh issue POST failed (exit {rc}): {scrub_stderr(err)}")
    reply = parse_json(out, "gh issue POST")
    number = reply.get("number") if isinstance(reply, dict) else None
    if isinstance(number, bool) or not isinstance(number, int) or number <= 0:
        raise FetchError("gh issue POST: the reply holds no issue number")
    return number


def post_comment(gh: GhBackend, repo: str, kind: str, number: int, body: bytes) -> None:
    """Post one comment, ``gh {pr|issue} comment N --repo REPO --body-file -``, with *body* on stdin.

    Args:
        gh: The gh backend; it must be sha256-pinned.
        repo: ``owner/name``.
        kind: ``issue`` or ``pull``.
        number: The issue or pull-request number.
        body: The checked body's bytes.

    Raises:
        NotSent: The arguments are invalid, or gh is unpinned or fails its checks: nothing was sent.
        FetchError: gh fails after starting (the comment may or may not exist).
    """
    if (not isinstance(repo, str) or not SLUG_RE.match(repo) or kind not in TARGET_KINDS
            or isinstance(number, bool) or not isinstance(number, int) or number < 1
            or not isinstance(body, bytes) or not body):
        raise NotSent("comment target or body refused")
    exe = _exe(gh, pinned=True)
    verb = "pr" if kind == "pull" else "issue"
    rc, _out, err = gh.runner([exe, verb, "comment", str(number), "--repo", repo, "--body-file", "-"],
                              gh.run_env(), stdin_data=body)
    if rc != 0:
        raise FetchError(f"gh {verb} comment failed (exit {rc}): {scrub_stderr(err)}")
