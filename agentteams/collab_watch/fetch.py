"""fetch.py — collab-watch's GitHub reads: GET only, an exact path allowlist, three backends and a request budget.

Every read goes through :class:`Fetcher`, which checks the path against :data:`PATH_ALLOW` (:func:`check_path`),
takes one request from the run's :class:`RequestBudget`, asks the repository's backend, and feeds the reply's
rate-limit signals back to the budget. A backend builds its own GET; there is no generic request.

Backends (@security SEC-2026-11-30-collab-watch-design, 3, 4, 10):

* :class:`GhBackend` runs ``gh api --method GET --include repos/SLUG/PATH`` by its absolute path, with an environment
  allowlist, ``GH_PROMPT_DISABLED=1`` and never ``GH_DEBUG``. No path can hold ``{``, so gh's ``{owner}``
  placeholder expansion never applies, and it runs from ``/`` so no checkout's remote is read either. Its
  :meth:`GhBackend.post_issue` is the service's only write (see :mod:`agentteams.collab_watch.outputs`).
* :class:`CommandBackend` runs a configured argv whose absolute executable is sha256-checked before every run
  (:func:`check_executable`), with no shell, the validated path as the last argv element, an environment
  allowlist, a 30 s timeout and a 10 MiB stdout cap. It succeeds only on exit 0 with stdout
  ``{"status": 200, "body": ...}``. Its stderr is truncated and passed through ``agentteams.scan.scan_content``
  before it is logged (:func:`scrub_stderr`).
* :class:`AnonymousBackend` is an unauthenticated ``urllib`` GET to ``https://api.github.com``, opt-in per public
  repository, at most 60 requests an hour, and never follows a redirect.

The allowlist and the backend choice are policy, not a barrier: the same user can edit the config, and the ``gh``
token can write. Integrity-pinned. Stdlib only.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import selectors
import subprocess
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from typing import Any, Protocol

from agentteams.collab_watch.budget import FetchError, RequestBudget, Response
from agentteams.collab_watch.config import REF_TEXT, SLUG_RE
from agentteams.collab_watch.sanitize import clean_line

TS_TEXT = r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z"
_PAGE = r"(&page=([2-9]|10))?"
#: Every GET path, relative to ``repos/OWNER/NAME/``, must fully match one of these.
PATH_ALLOW: tuple[re.Pattern[str], ...] = tuple(re.compile(rf"^{p}\Z") for p in (
    r"pulls/\d{1,7}", r"issues/\d{1,7}", rf"git/ref/tags/{REF_TEXT}",
    rf"commits/{REF_TEXT}/check-runs\?per_page=100", rf"branches/{REF_TEXT}",
    r"compare/[0-9a-f]{40}\.\.\.[0-9a-f]{40}",
    rf"issues\?state=all&since={TS_TEXT}&per_page=100{_PAGE}",
    rf"issues/comments\?since={TS_TEXT}&per_page=100{_PAGE}",
    rf"pulls/comments\?since={TS_TEXT}&per_page=100{_PAGE}",
))
API_ROOT = "https://api.github.com"
TIMEOUT_S = 30
STDOUT_CAP = 10 << 20
STDERR_CAP = 64 << 10
STDERR_LOGGED = 300
#: The fixed PATH every backend subprocess gets.
SAFE_PATH = "/usr/bin:/bin:/usr/sbin:/sbin"
_BASE_ENV = ("HOME", "LANG", "LC_ALL", "TMPDIR", "USER", "LOGNAME")


class Backend(Protocol):
    """What :class:`Fetcher` needs from a backend."""

    name: str

    def get(self, slug: str, path: str) -> Response:
        """Send one GET of ``repos/SLUG/PATH`` (already allowlisted)."""
        ...


def check_path(slug: str, path: str) -> None:
    """Refuse a read that isn't on the allowlist.

    Args:
        slug: ``owner/name``.
        path: The path below ``repos/owner/name/``.

    Raises:
        FetchError: The slug is invalid, or the path doesn't fully match one of :data:`PATH_ALLOW`.
    """
    if not isinstance(slug, str) or not SLUG_RE.match(slug):
        raise FetchError(f"slug refused: {clean_line(slug, 120)!r}")
    if not isinstance(path, str) or not any(p.match(path) for p in PATH_ALLOW):
        raise FetchError(f"path not on the allowlist: {clean_line(path, 200)!r}")


def check_executable(path: str, sha256: str | None) -> str:
    """Check a backend executable before a run: absolute, a regular executable file, and (when pinned) its hash.

    A symlink is resolved and the file it names is hashed and run, so the bytes checked are the bytes executed.

    Args:
        path: The configured absolute path.
        sha256: The pinned hex digest, or None for an unpinned ``gh``.

    Returns:
        The resolved path to execute.

    Raises:
        FetchError: The path is relative, not an executable regular file, or its sha256 differs from the pin.
    """
    if not os.path.isabs(path):
        raise FetchError("the backend executable must be an absolute path")
    real = os.path.realpath(path)
    if not os.path.isfile(real) or not os.access(real, os.X_OK):
        raise FetchError("the backend executable is missing or not executable")
    if sha256 is not None:
        digest = hashlib.sha256()
        try:
            with open(real, "rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b""):
                    digest.update(chunk)
        except OSError as exc:
            raise FetchError(f"the backend executable can't be read: {type(exc).__name__}") from exc
        if digest.hexdigest() != sha256:
            raise FetchError("the backend executable's sha256 does not match the pin in the config; refusing to run it")
    return real


def scrub_stderr(raw: bytes) -> str:
    """Make a backend's stderr safe to log: truncated, cleaned, and withheld when the content scanner objects.

    Args:
        raw: The captured stderr.

    Returns:
        A short single line, or a note that it was withheld.

    Raises:
        Nothing.
    """
    from agentteams.scan import scan_content

    text = clean_line(raw.decode("utf-8", "replace"), STDERR_LOGGED)
    findings = scan_content(text, "<collab-watch-stderr>")
    if findings:
        return f"[stderr withheld: {len(findings)} content-scanner finding(s)]"
    return text


def build_env(passthrough: list[str], extra: Mapping[str, str]) -> dict[str, str]:
    """Build a backend's environment from an allowlist; nothing else of the caller's reaches it.

    Args:
        passthrough: Names the config allows through (already validated by the config).
        extra: Values collab-watch sets itself.

    Returns:
        The environment.

    Raises:
        Nothing.
    """
    env = {"PATH": SAFE_PATH}
    for name in (*_BASE_ENV, *passthrough):
        if name in os.environ:
            env[name] = os.environ[name]
    env.update(extra)
    return env


def run_bounded(argv: list[str], env: Mapping[str, str], *, timeout: float = TIMEOUT_S,
                stdout_cap: int = STDOUT_CAP) -> tuple[int, bytes, bytes]:
    """Run argv (never a shell) with a timeout and capped output; the child is killed when either is exceeded.

    Args:
        argv: The command.
        env: Its whole environment.
        timeout: Seconds before it is killed.
        stdout_cap: The most stdout bytes accepted.

    Returns:
        ``(returncode, stdout, stderr)``; stderr is capped at :data:`STDERR_CAP` silently.

    Raises:
        FetchError: It can't start, exceeds the timeout, or writes more than *stdout_cap* bytes.
    """
    try:
        proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                env=dict(env), cwd="/", shell=False, close_fds=True, start_new_session=True)
    except OSError as exc:
        raise FetchError(f"the backend did not start: {type(exc).__name__}") from exc
    out, err = bytearray(), bytearray()
    deadline = time.monotonic() + timeout
    sel = selectors.DefaultSelector()
    assert proc.stdout is not None and proc.stderr is not None
    sel.register(proc.stdout, selectors.EVENT_READ, out)
    sel.register(proc.stderr, selectors.EVENT_READ, err)
    problem = None
    try:
        while sel.get_map() and problem is None:
            left = deadline - time.monotonic()
            if left <= 0:
                problem = f"the backend timed out after {timeout:g} s"
                break
            for key, _ in sel.select(left):
                chunk = os.read(key.fd, 65536)
                if not chunk:
                    sel.unregister(key.fileobj)
                    continue
                buf = key.data
                if buf is out and len(out) + len(chunk) > stdout_cap:
                    problem = f"the backend wrote more than {stdout_cap} bytes to stdout"
                    break
                if buf is out or len(err) < STDERR_CAP:
                    buf.extend(chunk)
        if problem is None:
            try:
                rc = proc.wait(max(0.1, deadline - time.monotonic()))
            except subprocess.TimeoutExpired:
                problem = f"the backend timed out after {timeout:g} s"
    finally:
        sel.close()
        if problem is not None:
            proc.kill()
            proc.wait()
        proc.stdout.close()
        proc.stderr.close()
    if problem is not None:
        raise FetchError(problem)
    return rc, bytes(out), bytes(err[:STDERR_CAP])


def _json(data: bytes, what: str) -> Any:
    try:
        return json.loads(data.decode("utf-8"))
    except ValueError as exc:
        raise FetchError(f"{what}: the reply is not JSON") from exc


class GhBackend:
    """Reads through the operator's own ``gh`` login."""

    name = "gh"

    def __init__(self, path: str, *, sha256: str | None = None, env: list[str] | None = None,
                 runner: Callable[..., tuple[int, bytes, bytes]] = run_bounded) -> None:
        """Configure the backend.

        Args:
            path: The absolute path to ``gh``.
            sha256: Its pinned digest, checked before every run when set.
            env: Extra environment names allowed through.
            runner: :func:`run_bounded`, or a test double.
        """
        self.path, self.sha256, self.env, self.runner = path, sha256, list(env or []), runner

    def _env(self) -> dict[str, str]:
        return build_env(self.env, {"GH_PROMPT_DISABLED": "1", "GH_NO_UPDATE_NOTIFIER": "1", "NO_COLOR": "1",
                                    "GH_PAGER": "", "GH_SPINNER_DISABLED": "1"})

    def get(self, slug: str, path: str) -> Response:
        """One ``gh api --method GET --include`` read.

        Args:
            slug: ``owner/name`` (allowlisted by the caller).
            path: The path (allowlisted by the caller).

        Returns:
            The reply; a non-200 status carries no body.

        Raises:
            FetchError: gh is missing or fails its pin, times out, overflows, or prints no HTTP status line.
        """
        check_path(slug, path)
        exe = check_executable(self.path, self.sha256)
        rc, out, err = self.runner([exe, "api", "--method", "GET", "--include", f"repos/{slug}/{path}"], self._env())
        status, headers, body = _split_included(out)
        if status is None:
            raise FetchError(f"gh failed (exit {rc}): {scrub_stderr(err)}")
        if status != 200:
            return Response(status, None, headers)
        if rc != 0:
            raise FetchError(f"gh exited {rc} on a 200 reply")
        return Response(200, _json(body, "gh"), headers)

    def post_issue(self, repo: str, title: str, body: str) -> int:
        """Open one issue: ``gh api --method POST repos/REPO/issues``, the service's only write.

        The caller (:func:`agentteams.collab_watch.outputs.file_tracking_issue`) has checked the target and built the
        title and body from validated fields.

        Args:
            repo: The team's own repository.
            title: The issue title.
            body: The issue body.

        Returns:
            The new issue's number.

        Raises:
            FetchError: The slug is invalid, gh fails, or the reply holds no issue number.
        """
        if not SLUG_RE.match(repo):
            raise FetchError("issue target refused")
        exe = check_executable(self.path, self.sha256)
        rc, out, err = self.runner([exe, "api", "--method", "POST", f"repos/{repo}/issues",
                                    "-f", f"title={title}", "-f", f"body={body}"], self._env())
        if rc != 0:
            raise FetchError(f"gh issue POST failed (exit {rc}): {scrub_stderr(err)}")
        reply = _json(out, "gh")
        number = reply.get("number") if isinstance(reply, dict) else None
        if isinstance(number, bool) or not isinstance(number, int) or number <= 0:
            raise FetchError("gh issue POST: the reply holds no issue number")
        return number


def _split_included(out: bytes) -> tuple[int | None, dict[str, str], bytes]:
    """Split ``gh api --include`` output into status, headers and body."""
    text = out.replace(b"\r\n", b"\n")
    head, sep, body = text.partition(b"\n\n")
    lines = head.decode("latin-1").split("\n")
    m = re.match(r"^HTTP/\S+ (\d{3})\b", lines[0]) if sep else None
    if not m:
        return None, {}, b""
    headers = {}
    for line in lines[1:]:
        name, colon, value = line.partition(":")
        if colon:
            headers[name.strip().lower()] = value.strip()
    return int(m.group(1)), headers, body


class CommandBackend:
    """Reads through a configured, sha256-pinned helper (a project's own wrapper or App-token tool)."""

    name = "command"

    def __init__(self, argv: list[str], sha256: str, *, env: list[str] | None = None,
                 runner: Callable[..., tuple[int, bytes, bytes]] = run_bounded) -> None:
        """Configure the backend.

        Args:
            argv: The command; ``argv[0]`` is the absolute executable.
            sha256: Its pinned digest, checked before every run.
            env: Extra environment names allowed through.
            runner: :func:`run_bounded`, or a test double.
        """
        self.argv, self.sha256, self.env, self.runner = list(argv), sha256, list(env or []), runner

    def get(self, slug: str, path: str) -> Response:
        """Run the helper once with ``repos/SLUG/PATH`` as its last argument.

        Args:
            slug: ``owner/name`` (allowlisted by the caller).
            path: The path (allowlisted by the caller).

        Returns:
            The reply from the helper's ``{"status": int, "body": ..., "headers"?: {...}}``; a non-200 status
            carries no body.

        Raises:
            FetchError: The pin doesn't match, the helper times out, overflows, exits non-zero, or prints anything
                but that object.
        """
        check_path(slug, path)
        exe = check_executable(self.argv[0], self.sha256)
        rc, out, err = self.runner([exe, *self.argv[1:], f"repos/{slug}/{path}"], build_env(self.env, {}))
        if rc != 0:
            raise FetchError(f"the command backend exited {rc}: {scrub_stderr(err)}")
        reply = _json(out, "command backend")
        status = reply.get("status") if isinstance(reply, dict) else None
        if not isinstance(reply, dict) or isinstance(status, bool) or not isinstance(status, int) or "body" not in reply:
            raise FetchError('the command backend must print {"status": int, "body": ...}')
        raw_headers = reply.get("headers", {})
        headers = ({str(k).lower(): clean_line(v, 100) for k, v in raw_headers.items()}
                   if isinstance(raw_headers, dict) else {})
        return Response(status, reply["body"] if status == 200 else None, headers)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse every redirect: the anonymous backend talks to api.github.com only."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        """Return None so urllib raises the 3xx as an HTTPError."""
        return


class AnonymousBackend:
    """Unauthenticated reads of public repositories (opt-in per repository)."""

    name = "anonymous"

    def __init__(self, opener: Any = None) -> None:
        """Configure the backend.

        Args:
            opener: A ``urllib`` opener, or a test double with ``.open(request, timeout=)``.
        """
        self.opener = opener or urllib.request.build_opener(_NoRedirect())

    def get(self, slug: str, path: str) -> Response:
        """One GET of ``https://api.github.com/repos/SLUG/PATH``.

        Args:
            slug: ``owner/name`` (allowlisted by the caller).
            path: The path (allowlisted by the caller).

        Returns:
            The reply; a non-200 status carries no body.

        Raises:
            FetchError: A network failure, an oversized or non-JSON body.
        """
        check_path(slug, path)
        req = urllib.request.Request(f"{API_ROOT}/repos/{slug}/{path}", method="GET", headers={
            "Accept": "application/vnd.github+json", "User-Agent": "agentteams-collab-watch",
            "X-GitHub-Api-Version": "2022-11-28"})
        try:
            with self.opener.open(req, timeout=TIMEOUT_S) as reply:
                headers = {k.lower(): v for k, v in reply.headers.items()}
                data = reply.read(STDOUT_CAP + 1)
                status = reply.status
        except urllib.error.HTTPError as exc:
            headers = {k.lower(): v for k, v in (exc.headers or {}).items()}
            return Response(exc.code, None, headers)
        except (urllib.error.URLError, OSError) as exc:
            raise FetchError(f"network: {type(exc).__name__}") from exc
        if len(data) > STDOUT_CAP:
            raise FetchError(f"the reply is larger than {STDOUT_CAP} bytes")
        if status != 200:
            return Response(status, None, headers)
        return Response(200, _json(data, "api.github.com"), headers)


class Fetcher:
    """The one read path: allowlist, budget, backend, rate-limit feedback."""

    def __init__(self, backend: Backend, budget: RequestBudget) -> None:
        """Bind a backend to the run's budget.

        Args:
            backend: The repository's backend.
            budget: The run's budget.
        """
        self.backend, self.budget = backend, budget

    def get(self, slug: str, path: str) -> Response:
        """One allowlisted, budgeted GET.

        Args:
            slug: ``owner/name``.
            path: The path below ``repos/owner/name/``.

        Returns:
            The reply.

        Raises:
            FetchError: The path is refused, the backend fails, or (as :class:`RateLimited`) the budget refuses or the
                reply is rate-limited.
        """
        check_path(slug, path)
        self.budget.take(self.backend.name)
        response = self.backend.get(slug, path)
        self.budget.observe(self.backend.name, response)
        return response


def make_backends(cfg: dict[str, Any]) -> dict[str, Backend]:
    """Build the backends a validated config configures.

    Args:
        cfg: A validated config.

    Returns:
        Backend name to backend; ``anonymous`` is always available, but a repository may use it only when the
        config marks it public.

    Raises:
        Nothing.
    """
    out: dict[str, Backend] = {"anonymous": AnonymousBackend()}
    gh = cfg["backends"].get("gh")
    if gh:
        out["gh"] = GhBackend(gh["path"], sha256=gh["sha256"], env=gh["env"])
    cmd = cfg["backends"].get("command")
    if cmd:
        out["command"] = CommandBackend(cmd["argv"], cmd["sha256"], env=cmd["env"])
    return out
