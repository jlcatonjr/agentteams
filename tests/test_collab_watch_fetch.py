"""collab-watch reads: allowlist, backends and the request budget (SEC-2026-11-30-collab-watch-design 3, 4, 10).

No network: the gh and command backends run fake executables written to tmp_path, and the anonymous backend gets a
fake opener.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import sys
import time
import urllib.error
import urllib.request
from email.message import Message
from pathlib import Path

import pytest

from agentteams.collab_watch import budget as cwb
from agentteams.collab_watch import fetch as cwf
from agentteams.collab_watch import proc as cwproc
from agentteams.collab_watch import writes
from agentteams.collab_watch.budget import (
    FetchError,
    NotSent,
    RateLimited,
    RequestBudget,
    Response,
    iso,
)
from tests._collab_watch_fakes import T0, UP, FakeBackend, gh_script, ok, sha, write_exe


# ------------------------------------------------------------------------------------------------------ allowlist
@pytest.mark.parametrize("path", [
    "pulls/19", "issues/7", "git/ref/tags/v1.2.3", "branches/main", f"compare/{sha('a')}...{sha('b')}",
    "commits/main/check-runs?per_page=100", "issues?state=all&since=2026-11-30T12:00:00Z&per_page=100",
    "issues/comments?since=2026-11-30T12:00:00Z&per_page=100&page=10",
    "pulls/comments?since=2026-11-30T12:00:00Z&per_page=100&page=2",
])
def test_check_path_accepts_the_needed_shapes(path: str) -> None:
    cwf.check_path(UP, path)


@pytest.mark.parametrize("slug,path", [
    (UP, "pulls/19/merge"), (UP, "git/refs/tags/a/b"), (UP, "branches/../../user"), (UP, "issues?state=all"),
    (UP, "issues/comments?since=2026-11-30T12:00:00Z&per_page=100&page=11"), (UP, "/pulls/1"),
    (UP, "pulls/1?x=1"), (UP, "branches/{owner}"), ("octo-org/..", "pulls/1"), ("{owner}/{repo}", "pulls/1"),
    (UP, "compare/main...dev"), (UP, "pulls/1\n"),
])
def test_check_path_refuses_everything_else(slug: str, path: str) -> None:
    with pytest.raises(FetchError):
        cwf.check_path(slug, path)


# ------------------------------------------------------------------------------------------------------ executable
def test_check_executable_refuses_a_sha256_mismatch(tmp_path: Path) -> None:
    """Condition 4: the pinned helper is hashed before every run; a changed helper is refused."""
    exe = tmp_path / "helper"
    digest = write_exe(exe, "print('{}')")
    assert cwproc.check_executable(str(exe), digest) == str(exe.resolve())
    exe.write_text(exe.read_text() + "# edited\n")
    with pytest.raises(FetchError, match="sha256"):
        cwproc.check_executable(str(exe), digest)


def test_check_executable_refuses_a_relative_or_missing_path(tmp_path: Path) -> None:
    with pytest.raises(FetchError, match="absolute"):
        cwproc.check_executable("helper", None)
    with pytest.raises(FetchError, match="missing"):
        cwproc.check_executable(str(tmp_path / "nope"), None)


# ------------------------------------------------------------------------------------------------------ gh backend
def test_gh_backend_runs_get_with_a_scrubbed_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Condition 3: absolute gh, GET, GH_PROMPT_DISABLED=1, no GH_DEBUG, no inherited secrets, cwd outside checkouts."""
    monkeypatch.setenv("GH_DEBUG", "api")
    monkeypatch.setenv("SOME_SECRET", "x")
    record = tmp_path / "record.json"
    gh = tmp_path / "gh"
    write_exe(gh, gh_script(record, body={"merged": True}))
    reply = cwf.GhBackend(str(gh)).get(UP, "pulls/19")
    assert reply == Response(200, {"merged": True}, {"x-ratelimit-remaining": "4999"})
    seen = json.loads(record.read_text())
    assert seen["argv"][1:] == ["api", "--method", "GET", "--include", f"repos/{UP}/pulls/19"]
    assert seen["env"]["GH_PROMPT_DISABLED"] == "1"
    assert "GH_DEBUG" not in seen["env"] and "SOME_SECRET" not in seen["env"]
    assert seen["env"]["PATH"] == cwproc.SAFE_PATH
    assert seen["cwd"] == "/"


def test_gh_backend_passes_through_only_allowlisted_names(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GH_CONFIG_DIR", "/opt/example/gh-config")
    record = tmp_path / "record.json"
    gh = tmp_path / "gh"
    write_exe(gh, gh_script(record))
    cwf.GhBackend(str(gh), env=["GH_CONFIG_DIR"]).get(UP, "pulls/1")
    assert json.loads(record.read_text())["env"]["GH_CONFIG_DIR"] == "/opt/example/gh-config"


def test_gh_backend_non_200_carries_no_body(tmp_path: Path) -> None:
    gh = tmp_path / "gh"
    write_exe(gh, gh_script(tmp_path / "r.json", status_line="HTTP/2.0 404 Not Found", headers="X-A: b",
                            body={"message": "Not Found"}, rc=1))
    assert cwf.GhBackend(str(gh)).get(UP, "git/ref/tags/v9") == Response(404, None, {"x-a": "b"})


def test_gh_backend_sha256_pin_is_checked(tmp_path: Path) -> None:
    gh = tmp_path / "gh"
    write_exe(gh, gh_script(tmp_path / "r.json"))
    with pytest.raises(FetchError, match="sha256"):
        cwf.GhBackend(str(gh), sha256="0" * 64).get(UP, "pulls/1")


def test_gh_backend_without_a_status_line_fails(tmp_path: Path) -> None:
    gh = tmp_path / "gh"
    write_exe(gh, "import sys; sys.stderr.write('not logged in'); sys.exit(4)")
    with pytest.raises(FetchError, match="not logged in"):
        cwf.GhBackend(str(gh)).get(UP, "pulls/1")


# ------------------------------------------------------------------------------------------------------ command backend
def _helper(tmp_path: Path, body: str) -> tuple[str, str]:
    exe = tmp_path / "helper"
    return str(exe), write_exe(exe, body)


def test_command_backend_appends_the_path_and_reads_the_envelope(tmp_path: Path) -> None:
    exe, digest = _helper(tmp_path, "import json, sys; print(json.dumps({'status': 200, 'body': {'argv': sys.argv[1:]},"
                                    " 'headers': {'Retry-After': '0'}}))")
    reply = cwf.CommandBackend([exe, "--scope", "read"], digest).get(UP, "pulls/3")
    assert reply.status == 200 and reply.body == {"argv": ["--scope", "read", f"repos/{UP}/pulls/3"]}
    assert reply.headers == {"retry-after": "0"}


def test_command_backend_sha256_mismatch_is_refused_before_running(tmp_path: Path) -> None:
    marker = tmp_path / "ran"
    exe, _ = _helper(tmp_path, f"open({str(marker)!r}, 'w').write('x')")
    with pytest.raises(FetchError, match="sha256"):
        cwf.CommandBackend([exe], "f" * 64).get(UP, "pulls/3")
    assert not marker.exists()


def test_command_backend_timeout(tmp_path: Path) -> None:
    exe, digest = _helper(tmp_path, "import time; time.sleep(30)")
    backend = cwf.CommandBackend([exe], digest, runner=lambda argv, env: cwproc.run_bounded(argv, env, timeout=1))
    with pytest.raises(FetchError, match="timed out"):
        backend.get(UP, "pulls/3")
    assert cwproc.TIMEOUT_S == 30


def test_command_backend_stdout_cap(tmp_path: Path) -> None:
    exe, digest = _helper(tmp_path, "import sys; sys.stdout.write('x' * 300000); sys.stdout.flush()")
    backend = cwf.CommandBackend([exe], digest, runner=lambda argv, env: cwproc.run_bounded(argv, env,
                                                                                         stdout_cap=100000))
    with pytest.raises(FetchError, match="more than 100000 bytes"):
        backend.get(UP, "pulls/3")
    assert cwproc.STDOUT_CAP == 10 * 1024 * 1024


@pytest.mark.parametrize("script,match", [
    ("import sys; print('{\"status\": 200, \"body\": {}}'); sys.exit(1)", "exited 1"),
    ("print('not json')", "not JSON"),
    ("print('{\"body\": {}}')", "status"),
    ("print('{\"status\": true, \"body\": {}}')", "status"),
])
def test_command_backend_succeeds_only_on_exit_0_and_the_envelope(tmp_path: Path, script: str, match: str) -> None:
    exe, digest = _helper(tmp_path, script)
    with pytest.raises(FetchError, match=match):
        cwf.CommandBackend([exe], digest).get(UP, "pulls/3")


def test_command_backend_non_200_carries_no_body(tmp_path: Path) -> None:
    exe, digest = _helper(tmp_path, "print('{\"status\": 500, \"body\": {\"secret\": 1}}')")
    assert cwf.CommandBackend([exe], digest).get(UP, "pulls/3") == Response(500, None, {})


def test_command_backend_stderr_is_scanned_before_logging(tmp_path: Path) -> None:
    """Condition 4: stderr is truncated and passed through scan_content; a flagged stderr is withheld."""
    token = "ghp_" + "Ab1" * 12
    exe, digest = _helper(tmp_path, f"import sys; sys.stderr.write('token ' + {token!r}); sys.exit(2)")
    with pytest.raises(FetchError) as info:
        cwf.CommandBackend([exe], digest).get(UP, "pulls/3")
    assert token not in str(info.value) and "withheld" in str(info.value)
    assert len(cwproc.scrub_stderr(b"plain failure " * 100)) <= cwproc.STDERR_LOGGED


def test_command_backend_env_is_an_allowlist(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GH_TOKEN", "x")
    monkeypatch.setenv("APP_KEY_PATH", "/opt/example/key")
    exe, digest = _helper(tmp_path, "import json, os; print(json.dumps({'status': 200, 'body': dict(os.environ)}))")
    env = cwf.CommandBackend([exe], digest, env=["APP_KEY_PATH"]).get(UP, "pulls/3").body
    assert env["APP_KEY_PATH"] == "/opt/example/key" and "GH_TOKEN" not in env


# ------------------------------------------------------------------------------------------------------ anonymous
class _Reply(io.BytesIO):
    def __init__(self, status: int, body: bytes, headers: dict[str, str]) -> None:
        super().__init__(body)
        self.status = status
        self.headers = Message()
        for k, v in headers.items():
            self.headers[k] = v


class _Opener:
    def __init__(self, reply: object) -> None:
        self.reply, self.requests = reply, []

    def open(self, req: urllib.request.Request, timeout: float) -> object:
        self.requests.append(req)
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


def test_anonymous_backend_gets_api_github_com() -> None:
    opener = _Opener(_Reply(200, b'{"state": "closed"}', {"X-RateLimit-Remaining": "59"}))
    reply = cwf.AnonymousBackend(opener).get(UP, "issues/4")
    assert reply == Response(200, {"state": "closed"}, {"x-ratelimit-remaining": "59"})
    req = opener.requests[0]
    assert req.get_method() == "GET" and req.full_url == f"https://api.github.com/repos/{UP}/issues/4"
    assert "Authorization" not in req.headers


def test_anonymous_backend_http_error_carries_no_body() -> None:
    err = urllib.error.HTTPError("u", 403, "rate", Message(), io.BytesIO(b"{}"))
    err.headers["Retry-After"] = "120"
    assert cwf.AnonymousBackend(_Opener(err)).get(UP, "issues/4") == Response(403, None, {"retry-after": "120"})


def test_anonymous_backend_never_follows_a_redirect() -> None:
    handler = cwf._NoRedirect()
    assert handler.redirect_request(None, None, 302, "Found", {}, "https://example.invalid/") is None


# ------------------------------------------------------------------------------------------------------ budget
def _fetcher(backend: FakeBackend, rate: dict | None = None, **kw) -> tuple[cwf.Fetcher, RequestBudget, dict]:
    rate = {} if rate is None else rate
    budget = RequestBudget(rate, T0, max_per_run=kw.pop("max_per_run", 100), **kw)
    return cwf.Fetcher(backend, budget), budget, rate


def test_per_run_request_cap() -> None:
    fetch, budget, _ = _fetcher(FakeBackend(table={"pulls/*": ok({})}), max_per_run=2)
    fetch.get(UP, "pulls/1")
    fetch.get(UP, "pulls/2")
    with pytest.raises(RateLimited, match="per-run cap"):
        fetch.get(UP, "pulls/3")
    assert budget.used == 2


@pytest.mark.parametrize("reply,seconds", [
    (Response(429, None, {}), cwb.DEFAULT_BACKOFF_S),
    (Response(403, None, {"retry-after": "900"}), 900),
    (Response(403, None, {"x-ratelimit-remaining": "0", "x-ratelimit-reset": str(int(T0.timestamp()) + 1200)}), 1200),
    (Response(200, {}, {"x-ratelimit-remaining": "0"}), cwb.DEFAULT_BACKOFF_S),
    (Response(200, {}, {"retry-after": "99999"}), cwb.MAX_BACKOFF_S),
])
def test_rate_limit_backoff(reply: Response, seconds: int) -> None:
    """Condition 10: Retry-After, X-RateLimit-Remaining 0, 403 and 429 start a persisted backoff."""
    import datetime as dt

    fetch, _, rate = _fetcher(FakeBackend(table={"pulls/1": reply}))
    if reply.status in (403, 429):
        with pytest.raises(RateLimited):
            fetch.get(UP, "pulls/1")
    else:
        fetch.get(UP, "pulls/1")
    assert rate["backoff_until"]["gh"] == iso(T0 + dt.timedelta(seconds=seconds))
    with pytest.raises(RateLimited, match="backing off"):
        fetch.get(UP, "pulls/1")
    # The backoff persists into the next run through the state's rate section.
    later, _, _ = _fetcher(FakeBackend(table={"pulls/1": ok({})}), rate=rate)
    with pytest.raises(RateLimited, match="backing off"):
        later.get(UP, "pulls/1")


def test_no_backoff_on_an_ordinary_reply() -> None:
    fetch, _, rate = _fetcher(FakeBackend(table={"pulls/1": ok({}, **{"x-ratelimit-remaining": "4000"})}))
    fetch.get(UP, "pulls/1")
    fetch.get(UP, "pulls/1")
    assert rate["backoff_until"] == {}


def test_anonymous_budget_is_at_most_60_an_hour() -> None:
    """Condition 10: the anonymous allowance holds across runs and never exceeds 60 an hour."""
    import datetime as dt

    rate: dict = {}
    anon = FakeBackend("anonymous", table={"pulls/*": ok({})})
    budget = RequestBudget(rate, T0, max_per_run=1000, anonymous_per_hour=500)
    assert budget.anonymous_per_hour == 60
    fetch = cwf.Fetcher(anon, budget)
    for n in range(60):
        fetch.get(UP, f"pulls/{n + 1}")
    with pytest.raises(RateLimited, match="anonymous allowance"):
        fetch.get(UP, "pulls/99")
    next_run = cwf.Fetcher(anon, RequestBudget(rate, T0 + dt.timedelta(minutes=30), max_per_run=1000))
    with pytest.raises(RateLimited, match="anonymous allowance"):
        next_run.get(UP, "pulls/99")
    an_hour_on = cwf.Fetcher(anon, RequestBudget(rate, T0 + dt.timedelta(minutes=61), max_per_run=1000))
    an_hour_on.get(UP, "pulls/99")
    # A gh read never spends the anonymous allowance.
    assert len(rate["anonymous"]) == 1


def test_the_fetcher_checks_the_path_before_spending_or_asking() -> None:
    backend = FakeBackend(table={})
    fetch, budget, _ = _fetcher(backend)
    with pytest.raises(FetchError, match="allowlist"):
        fetch.get(UP, "pulls/1/merge")
    assert backend.calls == [] and budget.used == 0


# ------------------------------------------------------------------------------------------------------ review follow-ups
def test_scrub_stderr_scans_the_full_stderr_before_truncating() -> None:
    """M2: a credential that starts just before the truncation point is still caught."""
    token = "ghp_" + "Ab1" * 12
    raw = ("x" * (cwproc.STDERR_LOGGED - 5) + token + " tail").encode()
    out = cwproc.scrub_stderr(raw)
    assert "withheld" in out and "ghp_" not in out
    assert cwproc.scrub_stderr(b"plain failure") == "plain failure"


def test_check_executable_refuses_a_world_writable_parent(tmp_path: Path) -> None:
    """TOCTOU: a hash-then-exec swap must need an owner-level write."""
    d = tmp_path / "open"
    d.mkdir()
    exe = d / "helper"
    digest = write_exe(exe, "print(1)")
    d.chmod(0o777)
    with pytest.raises(FetchError, match="writable"):
        cwproc.check_executable(str(exe), digest)
    d.chmod(0o1777)  # sticky: no one else can replace an entry in it
    assert cwproc.check_executable(str(exe), digest) == str(exe.resolve())


def test_check_executable_refuses_a_group_writable_executable(tmp_path: Path) -> None:
    exe = tmp_path / "helper"
    digest = write_exe(exe, "print(1)")
    exe.chmod(0o775)
    with pytest.raises(FetchError, match="writable"):
        cwproc.check_executable(str(exe), digest)


def test_check_executable_refuses_another_owner(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    exe = tmp_path / "helper"
    digest = write_exe(exe, "print(1)")
    monkeypatch.setattr(cwproc.os, "geteuid", lambda: 54321)
    with pytest.raises(FetchError, match="owned by another user"):
        cwproc.check_executable(str(exe), digest)


def test_check_executable_checks_the_configured_symlinks_own_directory(tmp_path: Path) -> None:
    """S1: a symlink in an open directory is refused even when its target is safely kept."""
    safe = tmp_path / "safe"
    safe.mkdir()
    exe = safe / "helper"
    digest = write_exe(exe, "print(1)")
    open_dir = tmp_path / "open"
    open_dir.mkdir()
    link = open_dir / "helper"
    link.symlink_to(exe)
    open_dir.chmod(0o777)
    with pytest.raises(FetchError, match="writable"):
        cwproc.check_executable(str(link), digest)
    open_dir.chmod(0o755)
    if hasattr(os, "lchmod"):
        os.lchmod(link, 0o777)  # as Linux always reports a symlink: its mode bits must not count
    assert cwproc.check_executable(str(link), digest) == str(exe.resolve())


def test_check_executable_refuses_a_symlink_another_user_owns(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """S1: a symlink planted by another user is refused, without following it."""
    exe = tmp_path / "helper"
    digest = write_exe(exe, "print(1)")
    link = tmp_path / "gh"
    link.symlink_to(exe)
    real_lstat = os.lstat

    def fake_lstat(path: object, *a: object, **k: object) -> os.stat_result:
        st = real_lstat(path, *a, **k)
        if str(path) == str(link):
            fields = list(st)
            fields[4] = 54321  # st_uid
            return os.stat_result(fields)
        return st

    monkeypatch.setattr(cwproc.os, "lstat", fake_lstat)
    with pytest.raises(FetchError, match="owned by another user"):
        cwproc.check_executable(str(link), digest)
    assert cwproc.check_executable(str(exe), digest) == str(exe.resolve())


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def test_a_timeout_kills_the_backends_children_too(tmp_path: Path) -> None:
    """IM-3a #678 nit 3: a wrapper's child (such as gh) is stopped with it at the timeout."""
    pidfile = tmp_path / "grandchild.pid"
    code = ("import subprocess, sys, time; "
            "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); "
            f"open({str(pidfile)!r}, 'w').write(str(p.pid)); time.sleep(60)")
    with pytest.raises(FetchError, match="timed out"):
        cwproc.run_bounded([sys.executable, "-c", code], {"PATH": cwproc.SAFE_PATH}, timeout=1.5)
    pid = int(pidfile.read_text())
    deadline = time.monotonic() + 5
    while _alive(pid) and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not _alive(pid)


@pytest.mark.parametrize("kwargs,exc", [
    ({"path": "gh"}, ValueError), ({"path": "/usr/bin/gh", "sha256": "abc"}, ValueError),
    ({"path": "/usr/bin/gh", "env": "GH_TOKEN"}, ValueError), ({"path": "/usr/bin/gh", "runner": 3}, TypeError),
])
def test_gh_backend_type_checks_its_arguments(kwargs: dict, exc: type) -> None:
    path = kwargs.pop("path")
    with pytest.raises(exc):
        cwf.GhBackend(path, **kwargs)


@pytest.mark.parametrize("args,exc", [
    (([], T0), TypeError), (({}, T0.replace(tzinfo=None)), TypeError), (({}, "now"), TypeError),
])
def test_request_budget_type_checks_its_arguments(args: tuple, exc: type) -> None:
    with pytest.raises(exc):
        RequestBudget(*args, max_per_run=5)
    with pytest.raises(ValueError):
        RequestBudget({}, T0, max_per_run=0)


def test_post_issue_failing_its_pin_is_not_sent(tmp_path: Path) -> None:
    """M4: a pre-send failure is distinguishable from an ambiguous one."""
    from agentteams.collab_watch.budget import NotSent

    gh = tmp_path / "gh"
    write_exe(gh, "print('{}')")
    with pytest.raises(NotSent):
        writes.post_issue(cwf.GhBackend(str(gh), sha256="0" * 64), UP, "t", "b")


# ------------------------------------------------------------------------------------------------- stdin and writes
def test_run_bounded_feeds_stdin_without_deadlocking(tmp_path: Path) -> None:
    """A child that echoes more than a pipe buffer while it reads gets all of stdin, and stdout is all read."""
    exe = tmp_path / "echo"
    write_exe(exe, "import sys\nsys.stdout.buffer.write(sys.stdin.buffer.read())")
    data = bytes(range(256)) * 2000   # 512 KB, past every platform's pipe buffer
    rc, out, _err = cwproc.run_bounded([str(exe)], {"PATH": cwproc.SAFE_PATH}, stdin_data=data)
    assert rc == 0 and out == data


def test_run_bounded_stdin_defaults_to_devnull(tmp_path: Path) -> None:
    exe = tmp_path / "echo"
    write_exe(exe, "import sys\nsys.stdout.write(repr(sys.stdin.read()))")
    assert cwproc.run_bounded([str(exe)], {"PATH": cwproc.SAFE_PATH})[1] == b"''"


def test_post_comment_needs_a_pinned_gh(tmp_path: Path) -> None:
    record = tmp_path / "r.json"
    gh = tmp_path / "gh"
    write_exe(gh, gh_script(record))
    with pytest.raises(NotSent, match="sha256"):
        writes.post_comment(cwf.GhBackend(str(gh)), UP, "pull", 19, b"hello")
    assert not record.exists()


@pytest.mark.parametrize("args", [("bad slug", "pull", 19, b"x"), (UP, "discussion", 19, b"x"), (UP, "pull", 0, b"x"),
                                  (UP, "pull", 19, b""), (UP, "pull", True, b"x")])
def test_post_comment_refuses_a_bad_target_before_running_gh(tmp_path: Path, args: tuple) -> None:
    record = tmp_path / "r.json"
    gh = tmp_path / "gh"
    write_exe(gh, gh_script(record))
    pin = hashlib.sha256(gh.read_bytes()).hexdigest()
    with pytest.raises(NotSent):
        writes.post_comment(cwf.GhBackend(str(gh), sha256=pin), *args)
    assert not record.exists()


# ------------------------------------------------------------------------------------------------------ F8: 403s
SECONDARY = "You have exceeded a secondary rate limit. Please wait a few minutes before you try again."


@pytest.mark.parametrize("reply", [
    Response(403, None, {"retry-after": "120"}),
    Response(403, None, {"retry-after": "Wed, 21 Oct 2026 07:28:00 GMT"}),   # present but not seconds
    Response(403, None, {"x-ratelimit-remaining": "0"}),
    Response(403, None, {}, True),                                            # secondary limit: body only
    Response(429, None, {}),
])
def test_a_rate_limit_403_or_any_429_backs_off_the_backend(reply: Response) -> None:
    """F8: a 403 GitHub marks as a rate limit (each header form, or its body), and every 429, back off."""
    fetch, _, rate = _fetcher(FakeBackend(table={"pulls/1": reply, "pulls/2": ok({})}))
    with pytest.raises(RateLimited):
        fetch.get(UP, "pulls/1")
    assert "gh" in rate["backoff_until"]
    with pytest.raises(RateLimited, match="backing off"):
        fetch.get("octo-org/other", "pulls/2")


def test_a_plain_403_is_not_a_rate_limit() -> None:
    """F8: a 403 with no rate-limit header or message (no read access) sets no backoff; other reads go on."""
    fetch, _, rate = _fetcher(FakeBackend(table={"pulls/1": Response(403, None, {"x-ratelimit-remaining": "4999"}),
                                                 "pulls/2": ok({"merged": True})}))
    assert fetch.get(UP, "pulls/1").status == 403
    assert rate["backoff_until"] == {}
    assert fetch.get("octo-org/other", "pulls/2").body == {"merged": True}


DOCS = "https://docs.github.com/rest/using-the-rest-api/rate-limits-for-the-rest-api#about-secondary-rate-limits"


@pytest.mark.parametrize("body,says", [
    (json.dumps({"message": SECONDARY}).encode(), True), ({"message": "API rate limit exceeded for 1.2.3.4."}, True),
    (json.dumps({"message": SECONDARY}), True),
    # Only `message` counts: a rate-limit phrase in documentation_url or bare text is not a rate limit.
    (json.dumps({"message": "Forbidden", "documentation_url": DOCS}).encode(), False),
    ({"message": "Must have admin rights", "documentation_url": "secondary rate limit"}, False),
    (SECONDARY.encode(), False), (SECONDARY, False),
    ({"message": "Resource not accessible by integration"}, False), (b"\xff\xfe", False), (None, False),
    ({"message": ["rate limit"]}, False), (42, False), (b" " * (cwb.LIMIT_MESSAGE_SCAN + 1), False),
])
def test_mentions_rate_limit_is_fail_safe(body: object, says: bool) -> None:
    assert cwb.mentions_rate_limit(body) is says


@pytest.mark.parametrize("message,says", [(SECONDARY, True), ("Resource not accessible by integration", False)])
def test_gh_backend_reads_the_limit_message_of_a_403(tmp_path: Path, message: str, says: bool) -> None:
    """F8 (SEC-2026-12-01-collab-watch-f7-f9-impl 1): the docs link mentions rate limits on every 403; only the
    message decides."""
    gh = tmp_path / "gh"
    write_exe(gh, gh_script(tmp_path / "r.json", status_line="HTTP/2.0 403 Forbidden", headers="X-A: b",
                            body={"message": message, "documentation_url": DOCS}, rc=1))
    assert cwf.GhBackend(str(gh)).get(UP, "pulls/1") == Response(403, None, {"x-a": "b"}, says)


@pytest.mark.parametrize("message,says", [(SECONDARY, True), ("Must have admin rights to Repository.", False)])
def test_anonymous_backend_reads_the_limit_message_of_a_403(message: str, says: bool) -> None:
    body = json.dumps({"message": message, "documentation_url": DOCS}).encode()
    err = urllib.error.HTTPError("u", 403, "Forbidden", Message(), io.BytesIO(body))
    assert cwf.AnonymousBackend(_Opener(err)).get(UP, "issues/4") == Response(403, None, {}, says)


def _command_403(tmp_path: Path, headers: dict[str, str]) -> cwf.CommandBackend:
    """A command backend whose helper answers 403 (with *headers*) for UP and 200 for every other repository."""
    exe, digest = _helper(tmp_path, (
        "import json, sys\n"
        f"if sys.argv[-1].startswith('repos/{UP}/'):\n"
        f"    print(json.dumps({{'status': 403, 'body': {{'message': 'Forbidden'}}, 'headers': {headers!r}}}))\n"
        "else:\n"
        "    print(json.dumps({'status': 200, 'body': {'merged': True}, 'headers': {'x-ratelimit-remaining': '41'}}))"))
    return cwf.CommandBackend([exe], digest)


def test_a_command_backend_403_with_remaining_0_backs_off_the_backend(tmp_path: Path) -> None:
    """F8 (IM adapter contract): headers forwarded on a non-200 reply drive the decision."""
    budget = RequestBudget({}, T0, max_per_run=10)
    fetch = cwf.Fetcher(_command_403(tmp_path, {"X-RateLimit-Remaining": "0",
                                                "x-ratelimit-reset": str(int(T0.timestamp()) + 600)}), budget)
    with pytest.raises(RateLimited):
        fetch.get(UP, "pulls/1")
    assert budget.rate["backoff_until"] == {"command": iso(T0 + __import__("datetime").timedelta(seconds=600))}
    with pytest.raises(RateLimited, match="backing off"):
        fetch.get("octo-org/other", "pulls/1")


def test_a_command_backend_plain_403_fails_only_that_repository(tmp_path: Path) -> None:
    budget = RequestBudget({}, T0, max_per_run=10)
    fetch = cwf.Fetcher(_command_403(tmp_path, {"x-ratelimit-remaining": "17"}), budget)
    assert fetch.get(UP, "pulls/1").status == 403
    assert budget.rate["backoff_until"] == {}
    assert fetch.get("octo-org/other", "pulls/1").body == {"merged": True}


# ------------------------------------------------------------------------------------------------------ branches with '/'
@pytest.mark.parametrize("path", ["branches/dev%2Fmain", "branches/release%2F1.4%2Frc"])
def test_check_path_accepts_an_encoded_slash_branch(path: str) -> None:
    cwf.check_path(UP, path)


@pytest.mark.parametrize("path", ["branches/a%2E%2E", "branches/a%252Fb", "branches/a/b", "branches/a%2F", "branches/%2Fa",
                                  "branches/a%2F%2Fb", "branches/a%2f", "branches/a%2F..", "git/ref/tags/a%2Fb",
                                  "commits/a%2Fb/check-runs?per_page=100", "commits/a/b/check-runs?per_page=100"])
def test_check_path_refuses_any_other_percent_or_slash(path: str) -> None:
    with pytest.raises(FetchError):
        cwf.check_path(UP, path)
