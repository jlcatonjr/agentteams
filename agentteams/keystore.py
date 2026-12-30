"""keystore.py — generalized OS keystore for API keys (macOS Keychain & Linux secret-tool).

Generalizes :mod:`agentteams.collab_watch.keystore` (which keeps its own
``SERVICE = "agentteams-collab-watch-reviewer"`` for full backward compatibility) into a
reusable, stdlib-only keystore under ``DEFAULT_SERVICE = "agentteams-api-keys"`` with:

* Condition-6 agent-session refusal on every read, status, write, and ``run_with_key`` call
  (via :func:`agentteams.collab_watch.terminal.session_from`).
* Operator-terminal (TTY-only) enforcement on all mutating operations (``store``, ``rotate``,
  ``delete``) via :func:`agentteams.collab_watch.terminal.check_operator_terminal`.
* Executable custody checks (:func:`agentteams.collab_watch.proc.check_executable`) on
  ``/usr/bin/security`` (macOS) and ``secret-tool`` (Linux).
* :func:`run_with_key`: injects **only** the allowlisted environment variable for *provider*
  into a scrubbed child environment (:func:`agentteams.collab_watch.proc.build_env`), disables
  core dumps (``RLIMIT_CORE = 0``), and optionally verifies an exact SHA-256 pin on the target
  executable or script before execution.

Stdlib only.
"""

from __future__ import annotations

import contextlib
import os
import re
import subprocess
import sys
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from agentteams.collab_watch.budget import FetchError
from agentteams.collab_watch.pins import Run
from agentteams.collab_watch.proc import (
    SAFE_PATH,
    build_env,
    check_executable,
    file_sha256,
    run_bounded,
)
from agentteams.collab_watch.terminal import OperatorRefused, check_operator_terminal, session_from

#: Default OS keychain / secret-service namespace for generalized API keys.
DEFAULT_SERVICE = "agentteams-api-keys"
#: macOS keychain CLI, by absolute path only.
SECURITY = "/usr/bin/security"
#: Candidate absolute paths for Linux libsecret ``secret-tool``.
LINUX_SECRET_TOOL_PATHS: tuple[str, ...] = ("/usr/bin/secret-tool", "/bin/secret-tool")
MAX_KEY_CHARS = 512
KEY_TIMEOUT_S = 20

#: Strict allowlist mapping provider slugs to their single injected environment variable.
PROVIDER_ENV_VARS: dict[str, str] = {
    "xai": "XAI_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "semanticscholar": "SEMANTIC_SCHOLAR_API_KEY",
}

_SAFE_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_INTERPRETER_BASENAMES = frozenset({"python", "python3", "sh", "bash", "zsh"})
_PYTHON_VERSIONED_RE = re.compile(r"^python3\.\d+$")
_SAFE_INTERP_FLAGS = frozenset({"-I", "-S", "-B", "-E", "-s", "-u", "-O", "-OO", "-e", "-x", "--"})

InteractiveRun = Callable[[list[str], Mapping[str, str]], int]


class KeyUnavailable(RuntimeError):
    """The key operation cannot proceed (platform, agent session, custody, missing item, or bad input)."""


def _default_run(argv: list[str], env: Mapping[str, str]) -> tuple[int, bytes, bytes]:
    return run_bounded(argv, env, timeout=KEY_TIMEOUT_S, stdout_cap=4096)


def _default_interactive_run(argv: list[str], env: Mapping[str, str]) -> int:
    try:
        proc = subprocess.run(argv, env=dict(env), shell=False, close_fds=True)
    except OSError as exc:
        raise KeyUnavailable(f"the keychain tool did not start: {type(exc).__name__}") from exc
    return int(proc.returncode)


def _disable_core_dumps() -> None:
    with contextlib.suppress(ImportError, OSError, ValueError):
        import resource

        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def _default_exec_run(argv: list[str], env: Mapping[str, str]) -> int:
    kwargs: dict[str, object] = {"env": dict(env), "shell": False, "close_fds": True}
    if os.name == "posix":
        kwargs["preexec_fn"] = _disable_core_dumps
    try:
        proc = subprocess.run(argv, **kwargs)  # type: ignore[arg-type]
    except OSError as exc:
        raise KeyUnavailable(f"the target command did not start: {type(exc).__name__}") from exc
    return int(proc.returncode)


def _validate_slug(value: str, label: str) -> str:
    clean = value.strip() if isinstance(value, str) else ""
    if not _SAFE_NAME_RE.fullmatch(clean):
        raise KeyUnavailable(f"invalid {label} {value!r}; expected lowercase slug matching ^[a-z0-9][a-z0-9._-]{{0,63}}$")
    return clean


def _resolve_platform(platform: str | None) -> str:
    plat = sys.platform if platform is None else platform
    if plat == "darwin":
        return "darwin"
    if plat.startswith("linux"):
        return "linux"
    raise KeyUnavailable(f"OS keystore is supported only on macOS and Linux (not {plat})")


def _resolve_backend_exe(
    plat: str,
    *,
    security: str = SECURITY,
    secret_tool: str | None = None,
) -> str:
    if plat == "darwin":
        candidate = security
    else:
        if secret_tool is not None:
            candidate = secret_tool
        else:
            candidate = next((p for p in LINUX_SECRET_TOOL_PATHS if os.path.isfile(p)), LINUX_SECRET_TOOL_PATHS[0])
    try:
        return check_executable(candidate, None)
    except FetchError as exc:
        raise KeyUnavailable(f"the keychain tool failed its custody check: {exc}") from exc


def check_key_access(
    platform: str | None = None,
    session: Callable[[], str | None] | None = None,
) -> str:
    """Refuse keystore access on unsupported platforms or inside an agent session (Condition 6).

    Returns:
        Normalized platform string (``"darwin"`` or ``"linux"``).

    Raises:
        KeyUnavailable: Unsupported platform or active agent-session marker.
    """
    plat = _resolve_platform(platform)
    host = session() if session is not None else session_from(os.environ)
    if host:
        raise KeyUnavailable(f"API keys are never accessed inside an agent session ({host})")
    return plat


def _check_write_access(
    platform: str | None = None,
    session: Callable[[], str | None] | None = None,
    isatty: Callable[[], bool] | None = None,
) -> str:
    plat = check_key_access(platform=platform, session=session)
    try:
        check_operator_terminal(session=session, isatty=isatty)
    except OperatorRefused as exc:
        raise KeyUnavailable(str(exc)) from exc
    return plat


def store_key_argv(
    provider: str,
    *,
    service: str = DEFAULT_SERVICE,
    platform: str | None = None,
    security: str = SECURITY,
    secret_tool: str | None = None,
) -> list[str]:
    """Return the interactive command that stores *provider* without putting the secret in argv.

    On macOS, ``-w`` has no argument so ``/usr/bin/security`` prompts on the terminal directly.
    On Linux, ``secret-tool store`` reads the password from the terminal/stdin.
    """
    prov = _validate_slug(provider, "provider")
    svc = _validate_slug(service, "service")
    plat = _resolve_platform(platform)
    if plat == "darwin":
        return [security, "add-generic-password", "-U", "-s", svc, "-a", prov, "-w"]
    tool = secret_tool or next((p for p in LINUX_SECRET_TOOL_PATHS if os.path.isfile(p)), LINUX_SECRET_TOOL_PATHS[0])
    return [tool, "store", f"--label={svc} ({prov})", "service", svc, "account", prov]


def read_key(
    provider: str,
    *,
    service: str = DEFAULT_SERVICE,
    platform: str | None = None,
    session: Callable[[], str | None] | None = None,
    run: Run | None = None,
    security: str = SECURITY,
    secret_tool: str | None = None,
) -> str:
    """Read *provider*'s key from the OS keystore. Never logs or prints the secret."""
    prov = _validate_slug(provider, "provider")
    svc = _validate_slug(service, "service")
    plat = check_key_access(platform=platform, session=session)
    exe = _resolve_backend_exe(plat, security=security, secret_tool=secret_tool)
    if plat == "darwin":
        argv = [exe, "find-generic-password", "-s", svc, "-a", prov, "-w"]
    else:
        argv = [exe, "lookup", "service", svc, "account", prov]
    try:
        rc, out, _err = (run or _default_run)(argv, build_env([], {}))
    except FetchError as exc:
        raise KeyUnavailable(f"the keychain could not be read: {exc}") from exc
    if rc != 0:
        raise KeyUnavailable(
            f"no {svc} item for {prov} in the keystore; run `agentteams --key store {prov}` to store one"
        )
    key = out.decode("utf-8", "replace").rstrip("\r\n")
    if not key or len(key) > MAX_KEY_CHARS or any(ord(c) < 0x21 or ord(c) == 0x7F for c in key):
        raise KeyUnavailable("the stored key is empty, too long or holds a space or control character")
    return key


def key_status(
    provider: str,
    *,
    service: str = DEFAULT_SERVICE,
    platform: str | None = None,
    session: Callable[[], str | None] | None = None,
    run: Run | None = None,
    security: str = SECURITY,
    secret_tool: str | None = None,
) -> bool:
    """Check whether *provider* has an item in the OS keystore without reading its secret value."""
    prov = _validate_slug(provider, "provider")
    svc = _validate_slug(service, "service")
    plat = check_key_access(platform=platform, session=session)
    exe = _resolve_backend_exe(plat, security=security, secret_tool=secret_tool)
    if plat == "darwin":
        # Omit -w so /usr/bin/security returns attributes only, never the secret.
        argv = [exe, "find-generic-password", "-s", svc, "-a", prov]
    else:
        argv = [exe, "search", "--all", "service", svc, "account", prov]
    try:
        rc, out, _err = (run or _default_run)(argv, build_env([], {}))
    except FetchError as exc:
        raise KeyUnavailable(f"the keychain could not be queried: {exc}") from exc
    if plat == "darwin":
        return rc == 0
    return rc == 0 and bool(out.strip())


def store_key(
    provider: str,
    *,
    service: str = DEFAULT_SERVICE,
    platform: str | None = None,
    session: Callable[[], str | None] | None = None,
    isatty: Callable[[], bool] | None = None,
    interactive_run: InteractiveRun | None = None,
    security: str = SECURITY,
    secret_tool: str | None = None,
) -> int:
    """Store (or update) *provider*'s key interactively from the operator's terminal."""
    prov = _validate_slug(provider, "provider")
    svc = _validate_slug(service, "service")
    plat = _check_write_access(platform=platform, session=session, isatty=isatty)
    exe = _resolve_backend_exe(plat, security=security, secret_tool=secret_tool)
    argv = store_key_argv(prov, service=svc, platform=plat, security=exe, secret_tool=exe)
    return (interactive_run or _default_interactive_run)(argv, build_env([], {}))


def rotate_key(
    provider: str,
    *,
    service: str = DEFAULT_SERVICE,
    platform: str | None = None,
    session: Callable[[], str | None] | None = None,
    isatty: Callable[[], bool] | None = None,
    interactive_run: InteractiveRun | None = None,
    security: str = SECURITY,
    secret_tool: str | None = None,
) -> int:
    """Rotate *provider*'s key interactively (overwrites the existing keystore item)."""
    return store_key(
        provider,
        service=service,
        platform=platform,
        session=session,
        isatty=isatty,
        interactive_run=interactive_run,
        security=security,
        secret_tool=secret_tool,
    )


def delete_key(
    provider: str,
    *,
    service: str = DEFAULT_SERVICE,
    platform: str | None = None,
    session: Callable[[], str | None] | None = None,
    isatty: Callable[[], bool] | None = None,
    run: Run | None = None,
    security: str = SECURITY,
    secret_tool: str | None = None,
) -> None:
    """Delete *provider*'s key from the OS keystore (operator terminal only)."""
    prov = _validate_slug(provider, "provider")
    svc = _validate_slug(service, "service")
    plat = _check_write_access(platform=platform, session=session, isatty=isatty)
    exe = _resolve_backend_exe(plat, security=security, secret_tool=secret_tool)
    if plat == "darwin":
        argv = [exe, "delete-generic-password", "-s", svc, "-a", prov]
    else:
        argv = [exe, "clear", "service", svc, "account", prov]
    try:
        rc, _out, _err = (run or _default_run)(argv, build_env([], {}))
    except FetchError as exc:
        raise KeyUnavailable(f"the keychain item could not be deleted: {exc}") from exc
    if rc != 0:
        raise KeyUnavailable(f"no {svc} item for {prov} could be deleted")


def _resolve_command_executable(cmd0: str) -> str:
    if not cmd0 or not isinstance(cmd0, str):
        raise KeyUnavailable("command executable must be a non-empty string")
    if os.path.isabs(cmd0):
        return cmd0
    if os.sep in cmd0 or (os.altsep and os.altsep in cmd0):
        return os.path.abspath(cmd0)
    if cmd0 in ("python", "python3") and sys.executable:
        return sys.executable
    for directory in SAFE_PATH.split(os.pathsep):
        cand = os.path.join(directory, cmd0)
        if os.path.isfile(cand) and os.access(cand, os.X_OK):
            return cand
    raise KeyUnavailable(f"command {cmd0!r} not found in SAFE_PATH ({SAFE_PATH})")


def _is_interpreter(exe_path: str) -> bool:
    base = Path(exe_path).name
    return base in _INTERPRETER_BASENAMES or bool(_PYTHON_VERSIONED_RE.fullmatch(base))


def _verify_script_sha256(script_arg: str, expected_hex: str) -> None:
    from agentteams.collab_watch.proc import _custody_refusal

    candidate = Path(os.path.abspath(script_arg))
    real = Path(os.path.realpath(candidate))
    if not real.is_file():
        raise KeyUnavailable(f"target script does not exist or is not a regular file: {script_arg}")
    chain = [str(real), *(str(p) for p in real.parents)]
    chain += [str(p) for p in (candidate, *candidate.parents) if str(p) not in chain]
    for part in chain:
        why = _custody_refusal(part)
        if why:
            raise KeyUnavailable(f"target script failed custody check: {why}")
    try:
        actual = file_sha256(real)
    except OSError as exc:
        raise KeyUnavailable(f"target script could not be hashed: {type(exc).__name__}") from exc
    if actual != expected_hex:
        raise KeyUnavailable(
            f"target script SHA-256 mismatch (expected {expected_hex}, got {actual}); refusing to run"
        )


def _select_interpreter_script(args: Sequence[str]) -> str:
    for arg in args:
        if arg in ("-m", "-c") or arg.startswith(("-m", "-c")):
            raise KeyUnavailable("--verify-sha256 requires a script file path, not -m or -c")
        if arg in _SAFE_INTERP_FLAGS:
            continue
        if arg.startswith("-"):
            raise KeyUnavailable(f"--verify-sha256 cannot locate target script past interpreter flag {arg!r}")
        return arg
    raise KeyUnavailable("--verify-sha256 requires a script file argument when invoking an interpreter")


def run_with_key(
    provider: str,
    cmd: Sequence[str],
    *,
    verify_sha256: str | None = None,
    service: str = DEFAULT_SERVICE,
    platform: str | None = None,
    session: Callable[[], str | None] | None = None,
    run: Run | None = None,
    exec_run: InteractiveRun | None = None,
    security: str = SECURITY,
    secret_tool: str | None = None,
) -> int:
    """Run *cmd* with **only** the allowlisted env var for *provider* injected into a scrubbed env.

    Enforces Condition-6 agent-session refusal, executable custody, optional target SHA-256
    verification (on the script file when ``cmd[0]`` is a Python/shell interpreter, otherwise on
    ``cmd[0]``), scrubbed environment (:func:`build_env`), and ``RLIMIT_CORE = 0``.
    """
    prov = _validate_slug(provider, "provider")
    env_var = PROVIDER_ENV_VARS.get(prov)
    if env_var is None:
        allowed = ", ".join(sorted(PROVIDER_ENV_VARS))
        raise KeyUnavailable(f"provider {prov!r} is not in the allowlisted env-var map ({allowed})")
    cmd_list = list(cmd)
    if not cmd_list:
        raise KeyUnavailable("a command after `--` is required for --run-with-key")

    expected_sha: str | None = None
    if verify_sha256 is not None:
        expected_sha = verify_sha256.strip().lower()
        if not _SHA256_RE.fullmatch(expected_sha):
            raise KeyUnavailable("--verify-sha256 must be a 64-character hex SHA-256 digest")

    # Enforce Condition-6 before touching the filesystem or keystore.
    check_key_access(platform=platform, session=session)

    exe_candidate = _resolve_command_executable(cmd_list[0])
    try:
        if expected_sha is not None and not _is_interpreter(exe_candidate):
            resolved_exe = check_executable(exe_candidate, expected_sha)
        else:
            resolved_exe = check_executable(exe_candidate, None)
    except FetchError as exc:
        raise KeyUnavailable(str(exc)) from exc

    if expected_sha is not None and _is_interpreter(resolved_exe):
        script_arg = _select_interpreter_script(cmd_list[1:])
        _verify_script_sha256(script_arg, expected_sha)

    key = read_key(
        prov,
        service=service,
        platform=platform,
        session=session,
        run=run,
        security=security,
        secret_tool=secret_tool,
    )
    child_env = build_env([], {env_var: key})
    return (exec_run or _default_exec_run)([resolved_exe, *cmd_list[1:]], child_env)


__all__ = [
    "DEFAULT_SERVICE",
    "KEY_TIMEOUT_S",
    "LINUX_SECRET_TOOL_PATHS",
    "MAX_KEY_CHARS",
    "PROVIDER_ENV_VARS",
    "SECURITY",
    "KeyUnavailable",
    "check_key_access",
    "delete_key",
    "key_status",
    "read_key",
    "rotate_key",
    "run_with_key",
    "store_key",
    "store_key_argv",
]
