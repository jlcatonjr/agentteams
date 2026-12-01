"""keystore.py — the reviewer's model key, read from the macOS keychain at run time and stored only by its own prompt.

* :func:`read_key` refuses off macOS and inside an agent session (condition 6, through
  :func:`agentteams.collab_watch.terminal.session_from`), then runs ``/usr/bin/security find-generic-password -w`` by
  absolute path after the custody check every backend run gets (:func:`agentteams.collab_watch.proc.check_executable`).
  The key is returned to the caller, which passes it only in the sandboxed child's environment.
* :func:`default_keychain` names the user's default keychain file (``security default-keychain -d user``), so the
  selftest's keychain probe can name it explicitly: the child's empty ``HOME`` leaves its search list empty, and a
  probe that relies on the search list passes whatever the sandbox allows.
* :func:`item_keychains` finds, without ``-w`` (attributes only), the keychain holding the item, plus the default:
  the keychains the selftest's probe names, so a probe that fails in the child had something to find.
* :func:`store_key_argv` is the installer's ``security add-generic-password ... -w`` with no value after ``-w``, so
  ``security`` prompts for the key on the terminal itself: the key never appears in argv or a file, and the installer
  never sees it.

Integrity-pinned. Stdlib only.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Callable, Mapping

from agentteams.collab_watch.budget import FetchError
from agentteams.collab_watch.pins import Run
from agentteams.collab_watch.proc import build_env, check_executable, run_bounded
from agentteams.collab_watch.providers import MACOS_ONLY

#: The keychain tool, by absolute path only.
SECURITY = "/usr/bin/security"
#: The keychain item's service name; the account is the provider's name.
SERVICE = "agentteams-collab-watch-reviewer"
MAX_KEY_CHARS = 512
KEY_TIMEOUT_S = 20


class KeyUnavailable(RuntimeError):
    """The key can't be read here: the platform, an agent session, a missing item or a refused tool."""


def _default_run(argv: list[str], env: Mapping[str, str]) -> tuple[int, bytes, bytes]:
    return run_bounded(argv, env, timeout=KEY_TIMEOUT_S, stdout_cap=4096)


def check_key_access(platform: str | None = None, session: Callable[[], str | None] | None = None) -> None:
    """Refuse reading the key off macOS or inside an agent session (condition 6).

    Args:
        platform: ``sys.platform`` (default the running one).
        session: The agent-session detector (default :func:`agentteams.collab_watch.terminal.session_from` on
            ``os.environ``).

    Raises:
        KeyUnavailable: Not macOS, or an agent-session marker is set.
    """
    from agentteams.collab_watch.terminal import session_from

    if (sys.platform if platform is None else platform) != "darwin":
        raise KeyUnavailable(MACOS_ONLY)
    host = session() if session is not None else session_from(os.environ)
    if host:
        raise KeyUnavailable(f"the model key is never read inside an agent session ({host})")


def read_key(provider: str, *, platform: str | None = None, session: Callable[[], str | None] | None = None,
             run: Run | None = None, security: str = SECURITY) -> str:
    """Read the provider's key from the login keychain.

    Args:
        provider: The provider's name (the keychain item's account).
        platform: ``sys.platform``.
        session: The agent-session detector.
        run: Runs an argv with an environment (default :func:`agentteams.collab_watch.proc.run_bounded`).
        security: The keychain tool's absolute path (a test double; default :data:`SECURITY`).

    Returns:
        The key.

    Raises:
        KeyUnavailable: :func:`check_key_access` refuses, ``security`` fails its custody check, the item is missing,
            or the stored value is empty, too long or holds a control character.
    """
    check_key_access(platform, session)
    try:
        exe = check_executable(security, None)
        rc, out, _err = (run or _default_run)([exe, "find-generic-password", "-s", SERVICE, "-a", provider, "-w"],
                                              build_env([], {}))
    except FetchError as exc:
        raise KeyUnavailable(f"the keychain could not be read: {exc}") from exc
    if rc != 0:
        raise KeyUnavailable(f"no {SERVICE} item for {provider} in the keychain; run install to store one")
    key = out.decode("utf-8", "replace").rstrip("\n")
    if not key or len(key) > MAX_KEY_CHARS or any(ord(c) < 0x21 or ord(c) == 0x7F for c in key):
        raise KeyUnavailable("the stored key is empty, too long or holds a space or control character")
    return key


def default_keychain(*, run: Run | None = None, security: str = SECURITY) -> str:
    """The user's default keychain file, for the selftest's explicit-path keychain probe.

    Args:
        run: Runs an argv with an environment (default :func:`agentteams.collab_watch.proc.run_bounded`).
        security: The keychain tool's absolute path.

    Returns:
        The keychain file's absolute path.

    Raises:
        KeyUnavailable: ``security`` fails its custody check or exits non-zero, or names no absolute
            ``.keychain``/``.keychain-db`` path free of control characters.
    """
    rc, out = _security([security, "default-keychain", "-d", "user"], run)
    path = _keychain_path(out.decode("utf-8", "replace").strip()) if rc == 0 else None
    if path is None:
        raise KeyUnavailable("security did not name a default keychain file")
    return path


def item_keychains(service: str, account: str | None = None, *, run: Run | None = None,
                   security: str = SECURITY) -> list[str]:
    """The keychains the selftest's barrier probe must name: the one holding the item, then the default if different.

    The item is looked up outside the sandbox **without** ``-w`` (attributes only, never the secret), so a probe that
    later fails inside the child is known to have had something to find (@security, reviewer-impl condition 2a).

    Args:
        service: The item's service.
        account: The item's account, or None for any.
        run: Runs an argv with an environment (default :func:`agentteams.collab_watch.proc.run_bounded`).
        security: The keychain tool's absolute path.

    Returns:
        One or two absolute keychain paths, the item's first.

    Raises:
        KeyUnavailable: The item isn't found, its ``keychain:`` line names no keychain file, or :func:`default_keychain`
            fails.
    """
    argv = [security, "find-generic-password", "-s", service, *(["-a", account] if account else [])]
    rc, out = _security(argv, run)
    first = out.decode("utf-8", "replace").splitlines()[:1] if rc == 0 else []
    path = _keychain_path(first[0].removeprefix("keychain:").strip()) \
        if first and first[0].startswith("keychain:") else None
    if path is None:
        raise KeyUnavailable(f"no {service} item was found outside the sandbox, so the barrier probe has nothing "
                             "to test")
    default = default_keychain(run=run, security=security)
    return [path] if default == path else [path, default]


def _security(argv: list[str], run: Run | None) -> tuple[int, bytes]:
    try:
        exe = check_executable(argv[0], None)
        rc, out, _err = (run or _default_run)([exe, *argv[1:]], build_env([], {}))
    except FetchError as exc:
        raise KeyUnavailable(f"the keychain tool could not be run: {exc}") from exc
    return rc, out


def _keychain_path(text: str) -> str | None:
    path = text.strip().strip('"')
    if not os.path.isabs(path) or not path.endswith((".keychain", ".keychain-db")) \
            or any(ord(c) < 0x20 or ord(c) == 0x7F for c in path):
        return None
    return path


def store_key_argv(provider: str, security: str = SECURITY) -> list[str]:
    """The installer's command that stores the key through the keychain's own prompt.

    ``-w`` is the last option and has no value, so ``security`` asks for the key on the terminal; ``-U`` replaces an
    existing item.

    Args:
        provider: The provider's name (the item's account).
        security: The keychain tool's absolute path.

    Returns:
        The argv.

    Raises:
        Nothing.
    """
    return [security, "add-generic-password", "-U", "-s", SERVICE, "-a", provider, "-w"]
