"""fetch.py — collab-watch's GitHub reads: GET-only, on an exact allowlist, through three backends.

Every read goes through :class:`Fetcher`, which checks the path against :data:`PATH_ALLOW` (:func:`check_path`),
takes one request from the run's :class:`RequestBudget`, asks the repository's backend, and feeds the reply's
rate-limit signals back to the budget. A backend builds its own GET; there is no generic request.

Backends (@security SEC-2026-11-30-collab-watch-design, 3, 4, 10):

* :class:`GhBackend` runs ``gh api --method GET --include repos/SLUG/PATH`` by its absolute path, with an environment
  allowlist, ``GH_PROMPT_DISABLED=1`` and never ``GH_DEBUG``. No path can hold ``{``, so gh's ``{owner}``
  placeholder expansion never applies, and it runs from ``/`` so no checkout's remote is read either.
* GitHub writes (the tracking issue and a notice comment) are not here: they run through a :class:`GhBackend` in
  :mod:`agentteams.collab_watch.writes`.
* :class:`CommandBackend` runs a configured argv whose absolute executable is sha256-checked before every run
  (:func:`agentteams.collab_watch.proc.check_executable`), with no shell, the validated path as the last argv element, an environment
  allowlist, a 30 s timeout and a 10 MiB stdout cap. It succeeds only on exit 0 with stdout
  ``{"status": 200, "body": ...}``. Its stderr is truncated and passed through ``agentteams.scan.scan_content``
  before it is logged (:func:`agentteams.collab_watch.proc.scrub_stderr`).
* :class:`AnonymousBackend` is an unauthenticated ``urllib`` GET to ``https://api.github.com``, opt-in per public
  repository, at most 60 requests an hour, and never follows a redirect.

The allowlist and the backend choice are policy, not a barrier: the same user can edit the config, and the ``gh``
token can write. Integrity-pinned. Stdlib only.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any, Protocol

from agentteams.collab_watch.budget import (
    LIMIT_MESSAGE_SCAN,
    FetchError,
    RequestBudget,
    Response,
    mentions_rate_limit,
)
from agentteams.collab_watch.config import BRANCH_SEG_TEXT, REF_TEXT, SHA256_RE, SLUG_RE
from agentteams.collab_watch.proc import (
    STDOUT_CAP,
    TIMEOUT_S,
    build_env,
    check_executable,
    run_bounded,
    scrub_stderr,
)
from agentteams.collab_watch.sanitize import clean_line

TS_TEXT = r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z"
_PAGE = r"(&page=([2-9]|10))?"
#: Every GET path, relative to ``repos/OWNER/NAME/``, must fully match one of these.
PATH_ALLOW: tuple[re.Pattern[str], ...] = tuple(re.compile(rf"^{p}\Z") for p in (
    # The repository itself (``repos/OWNER/NAME``): autosend reads its visibility (design revision 8, P7).
    r"",
    r"pulls/\d{1,7}", r"issues/\d{1,7}", rf"git/ref/tags/{REF_TEXT}",
    rf"commits/{REF_TEXT}/check-runs\?per_page=100", rf"branches/{REF_TEXT}",
    # A branch with '/': each '/' sent as %2F, and nothing else after a '%' (SEC-2026-12-01-collab-watch-config-relax).
    rf"branches/{BRANCH_SEG_TEXT}(?:%2F{BRANCH_SEG_TEXT})+",
    # all_branches: the branch listing, at most three pages (SEC-2026-12-12-collab-watch-respond-design, 7).
    r"branches\?per_page=100(?:&page=[23])?",
    r"compare/[0-9a-f]{40}\.\.\.[0-9a-f]{40}",
    rf"issues\?state=all&since={TS_TEXT}&per_page=100{_PAGE}",
    rf"issues/comments\?since={TS_TEXT}&per_page=100{_PAGE}",
    rf"pulls/comments\?since={TS_TEXT}&per_page=100{_PAGE}",
))
API_ROOT = "https://api.github.com"


def api_path(slug: str, path: str) -> str:
    """The API path of an allowlisted read: ``repos/SLUG/PATH``, or ``repos/SLUG`` for the repository itself.

    Args:
        slug: ``owner/name`` (allowlisted by the caller).
        path: The path below it (allowlisted by the caller), or ``""``.

    Returns:
        The path.

    Raises:
        Nothing.
    """
    return f"repos/{slug}/{path}" if path else f"repos/{slug}"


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


def parse_json(data: bytes, what: str) -> Any:
    """Parse a backend's reply as UTF-8 JSON.

    Args:
        data: The reply's bytes.
        what: Who replied, for the message.

    Returns:
        The parsed value.

    Raises:
        FetchError: The reply is not UTF-8 JSON.
    """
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

        Raises:
            TypeError: An argument has the wrong type.
            ValueError: *path* isn't absolute, *sha256* isn't a hex digest, or an *env* name isn't a string.
        """
        if not isinstance(path, str) or not os.path.isabs(path):
            raise ValueError("gh's path must be an absolute path")
        if sha256 is not None and (not isinstance(sha256, str) or not SHA256_RE.match(sha256)):
            raise ValueError("gh's sha256 must be None or a 64-character hex digest")
        if env is not None and (not isinstance(env, list) or not all(isinstance(n, str) for n in env)):
            raise ValueError("env must be a list of environment variable names")
        if not callable(runner):
            raise TypeError("runner must be callable")
        self.path, self.sha256, self.env, self.runner = path, sha256, list(env or []), runner

    def run_env(self) -> dict[str, str]:
        """The whole environment gh runs with: the allowlist, ``GH_PROMPT_DISABLED=1``, never ``GH_DEBUG``.

        Returns:
            The environment.

        Raises:
            Nothing.
        """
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
        rc, out, err = self.runner([exe, "api", "--method", "GET", "--include", api_path(slug, path)], self.run_env())
        status, headers, body = _split_included(out)
        if status is None:
            raise FetchError(f"gh failed (exit {rc}): {scrub_stderr(err)}")
        if status != 200:
            return Response(status, None, headers, mentions_rate_limit(body))
        if rc != 0:
            raise FetchError(f"gh exited {rc} on a 200 reply")
        return Response(200, parse_json(body, "gh"), headers)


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
        rc, out, err = self.runner([exe, *self.argv[1:], api_path(slug, path)], build_env(self.env, {}))
        if rc != 0:
            raise FetchError(f"the command backend exited {rc}: {scrub_stderr(err)}")
        reply = parse_json(out, "command backend")
        status = reply.get("status") if isinstance(reply, dict) else None
        if not isinstance(reply, dict) or isinstance(status, bool) or not isinstance(status, int) or "body" not in reply:
            raise FetchError('the command backend must print {"status": int, "body": ...}')
        raw_headers = reply.get("headers", {})
        headers = ({str(k).lower(): clean_line(v, 100) for k, v in raw_headers.items()}
                   if isinstance(raw_headers, dict) else {})
        if status != 200:
            return Response(status, None, headers, mentions_rate_limit(reply["body"]))
        return Response(200, reply["body"], headers)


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
        req = urllib.request.Request(f"{API_ROOT}/{api_path(slug, path)}", method="GET", headers={
            "Accept": "application/vnd.github+json", "User-Agent": "agentteams-collab-watch",
            "X-GitHub-Api-Version": "2022-11-28"})
        try:
            with self.opener.open(req, timeout=TIMEOUT_S) as reply:
                headers = {k.lower(): v for k, v in reply.headers.items()}
                data = reply.read(STDOUT_CAP + 1)
                status = reply.status
        except urllib.error.HTTPError as exc:
            headers = {k.lower(): v for k, v in (exc.headers or {}).items()}
            return Response(exc.code, None, headers, _error_says_rate_limit(exc))
        except (urllib.error.URLError, OSError) as exc:
            raise FetchError(f"network: {type(exc).__name__}") from exc
        if len(data) > STDOUT_CAP:
            raise FetchError(f"the reply is larger than {STDOUT_CAP} bytes")
        if status != 200:
            return Response(status, None, headers, mentions_rate_limit(data))
        return Response(200, parse_json(data, "api.github.com"), headers)


def _error_says_rate_limit(exc: urllib.error.HTTPError) -> bool:
    """Whether an HTTP error's body mentions a rate limit; an unreadable body does not."""
    if exc.fp is None:
        return False
    try:
        return mentions_rate_limit(exc.read(LIMIT_MESSAGE_SCAN))
    except (OSError, ValueError):
        return False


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
        self.budget.observe(self.backend.name, response, slug)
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
