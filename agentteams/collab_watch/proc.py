"""proc.py — how collab-watch runs a backend executable: custody and hash checks, environment, bounds, stderr.

* :func:`check_executable` resolves the executable, refuses one (or a directory above it) that someone other than
  root or the current user owns or that is group- or world-writable, and checks its sha256 pin before every run.
* :func:`build_env` builds the whole environment from an allowlist.
* :func:`run_bounded` runs argv with no shell, from ``/`` (or a given directory), with a 30 s timeout and a 10 MiB
  stdout cap.
* :func:`scrub_stderr` scans the full stderr with ``agentteams.scan.scan_content`` before truncating it for a log.

@security SEC-2026-11-30-collab-watch-design (3, 4) and SEC-2026-11-30-collab-watch-engine-impl (M2, TOCTOU note).
Carved out of :mod:`agentteams.collab_watch.fetch`. Integrity-pinned. Stdlib only.
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import selectors
import signal
import stat
import subprocess
import time
from collections.abc import Mapping
from pathlib import Path

from agentteams.collab_watch.budget import FetchError
from agentteams.collab_watch.sanitize import clean_line, clean_text

TIMEOUT_S = 30
STDOUT_CAP = 10 << 20
STDERR_CAP = 64 << 10
STDERR_LOGGED = 300
#: The fixed PATH every backend subprocess gets.
SAFE_PATH = "/usr/bin:/bin:/usr/sbin:/sbin"
_BASE_ENV = ("HOME", "LANG", "LC_ALL", "TMPDIR", "USER", "LOGNAME")


def _custody_refusal(path: str) -> str | None:
    """Why *path* (an executable or one of its directories) could be swapped by someone else, or None."""
    try:
        st = os.lstat(path)
    except OSError as exc:
        return f"{path} can't be inspected ({type(exc).__name__})"
    if st.st_uid not in (0, os.geteuid()):
        return f"{path} is owned by another user"
    sticky_dir = stat.S_ISDIR(st.st_mode) and st.st_mode & stat.S_ISVTX
    # A symlink's own mode bits mean nothing (Linux always shows 0777); only its owner and its directory matter.
    if st.st_mode & (stat.S_IWGRP | stat.S_IWOTH) and not sticky_dir and not stat.S_ISLNK(st.st_mode):
        return f"{path} is group- or world-writable"
    return None


def file_sha256(path: str | os.PathLike[str]) -> str:
    """The sha256 of a regular file, read without following a symlink (the one file hasher in collab-watch).

    Args:
        path: The file.

    Returns:
        The hex digest.

    Raises:
        OSError: The file can't be opened (missing, a symlink, unreadable).
    """
    digest = hashlib.sha256()
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check_executable(path: str, sha256: str | None) -> str:
    """Check a backend executable before a run: absolute, safely owned, a regular executable, and its hash.

    A symlink is resolved and the file it names is hashed and run, so the bytes checked are the bytes executed. That
    file and every directory above it up to ``/`` must be owned by root or the current user and not be group- or
    world-writable (a sticky directory such as ``/tmp`` is allowed: no one else can replace an entry in it), so a swap
    between the hash and the exec needs an owner-level write. The configured path's own entries, symlinks included,
    are checked the same way without being followed, so a symlink or directory another user placed in a sticky
    directory is refused, pinned or not (@security S1).

    Args:
        path: The configured absolute path.
        sha256: The pinned hex digest, or None for an unpinned ``gh``.

    Returns:
        The resolved path to execute.

    Raises:
        FetchError: The path is relative, not an executable regular file, writable or owned by someone else (or a
            directory above it is), or its sha256 differs from the pin.
    """
    if not isinstance(path, str) or not os.path.isabs(path):
        raise FetchError("the backend executable must be an absolute path")
    real = os.path.realpath(path)
    if not os.path.isfile(real) or not os.access(real, os.X_OK):
        raise FetchError("the backend executable is missing or not executable")
    configured = Path(path)
    chain = [real, *(str(p) for p in Path(real).parents)]
    # The configured path's own entries, symlinks included, are checked without following them (@security S1):
    # a symlink another user planted in a sticky directory is owned by them and refused here.
    chain += [str(p) for p in (configured, *configured.parents) if str(p) not in chain]
    for part in chain:
        why = _custody_refusal(part)
        if why:
            raise FetchError(f"the backend executable is not safely owned: {why}")
    if sha256 is not None:
        try:
            digest = file_sha256(real)
        except OSError as exc:
            raise FetchError(f"the backend executable can't be read: {type(exc).__name__}") from exc
        if digest != sha256:
            raise FetchError("the backend executable's sha256 does not match the pin in the config; refusing to run it")
    return real


def scrub_stderr(raw: bytes) -> str:
    """Make a backend's stderr safe to log: scanned whole, then truncated and cleaned.

    The content scanner reads the full captured stderr (at most :data:`STDERR_CAP` bytes) before anything is cut, so a
    credential that straddles the truncation point is still caught (@security
    SEC-2026-11-30-collab-watch-engine-impl, M2).

    Args:
        raw: The captured stderr.

    Returns:
        A short single line, or a note that it was withheld.

    Raises:
        Nothing.
    """
    from agentteams.scan import scan_content

    full = clean_text(raw[:STDERR_CAP].decode("utf-8", "replace"), STDERR_CAP)
    findings = scan_content(full, "<collab-watch-stderr>")
    if findings:
        return f"[stderr withheld: {len(findings)} content-scanner finding(s)]"
    return clean_line(full, STDERR_LOGGED)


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


def _kill_group(proc: subprocess.Popen) -> None:
    """Kill the backend and everything it started: it leads its own session, so its group holds a wrapper's children."""
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(proc.pid, signal.SIGKILL)
    with contextlib.suppress(ProcessLookupError):
        proc.kill()


def run_bounded(argv: list[str], env: Mapping[str, str], *, timeout: float = TIMEOUT_S,
                stdout_cap: int = STDOUT_CAP, stdin_data: bytes | None = None,
                cwd: str = "/") -> tuple[int, bytes, bytes]:
    """Run argv (never a shell) with a timeout and capped output; the child is killed when either is exceeded.

    Args:
        argv: The command.
        env: Its whole environment.
        timeout: Seconds before it is killed.
        stdout_cap: The most stdout bytes accepted.
        stdin_data: Bytes fed to the child's stdin, which is then closed (default: stdin is ``/dev/null``). Written
            through the same select loop as the output is read, so a child that writes before it reads can't
            deadlock it.
        cwd: The working directory (default ``/``; the reviewer passes its fresh, empty run directory).

    Returns:
        ``(returncode, stdout, stderr)``; stderr is capped at :data:`STDERR_CAP` silently.

    Raises:
        FetchError: It can't start, exceeds the timeout, or writes more than *stdout_cap* bytes.
    """
    try:
        proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL if stdin_data is None else subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                env=dict(env), cwd=cwd, shell=False, close_fds=True, start_new_session=True)
    except OSError as exc:
        raise FetchError(f"the backend did not start: {type(exc).__name__}") from exc
    out, err = bytearray(), bytearray()
    deadline = time.monotonic() + timeout
    sel = selectors.DefaultSelector()
    if proc.stdout is None or proc.stderr is None:
        _kill_group(proc)
        proc.wait()
        raise FetchError("the backend's output pipes did not open")
    sel.register(proc.stdout, selectors.EVENT_READ, out)
    sel.register(proc.stderr, selectors.EVENT_READ, err)
    pending = memoryview(stdin_data or b"")
    if proc.stdin is not None:
        os.set_blocking(proc.stdin.fileno(), False)
        sel.register(proc.stdin, selectors.EVENT_WRITE, None)
    problem = None
    try:
        while sel.get_map() and problem is None:
            left = deadline - time.monotonic()
            if left <= 0:
                problem = f"the backend timed out after {timeout:g} s"
                break
            for key, _ in sel.select(left):
                if key.data is None:   # the child's stdin
                    try:
                        pending = pending[os.write(key.fd, pending[:65536]):]
                    except BrokenPipeError:   # the child stopped reading: the rest is not delivered
                        pending = pending[:0]
                    if not pending:
                        sel.unregister(key.fileobj)
                        key.fileobj.close()
                    continue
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
            _kill_group(proc)
            proc.wait()
        proc.stdout.close()
        proc.stderr.close()
        if proc.stdin is not None and not proc.stdin.closed:
            with contextlib.suppress(BrokenPipeError):
                proc.stdin.close()
    if problem is not None:
        raise FetchError(problem)
    return rc, bytes(out), bytes(err[:STDERR_CAP])
