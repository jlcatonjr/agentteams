"""review_child.py — one sandboxed Goose (or barrier-probe) run for the model reviewer.

Everything the child gets is decided here (SEC-2026-11-30-collab-watch-reviewer-design, binding ruling):

* **Sandbox.** The child runs under ``/usr/bin/sandbox-exec`` with the shipped
  :func:`agentteams._sandbox_profiles.seatbelt_profile` (:func:`child_profile`). It may write only inside its fresh run
  directory (``home``, ``tmp``, ``work``); reads are denied for the state dir, the keychains, ``~/.ssh`` and
  ``~/.config/gh``; the keychain's Mach service (``com.apple.SecurityServer``) can't be looked up; execution is
  limited to the pinned Goose (plus a probe's own tool in the selftest); and the
  network is denied except one loopback port.
* **Egress** (:class:`Egress`). That port is the stdlib CONNECT proxy (``data/vulnscan_tools/egress_proxy.py``) allowing
  only the provider's ``host:443``, or ``ollama_filter`` in front of the local Ollama. Both run in this process, on
  ``127.0.0.1`` and a free port, for the one call.
* **Environment** (:func:`child_env`, checked by :func:`check_child_env`). Built from nothing: a fixed ``PATH``,
  ``HOME`` and ``TMPDIR`` inside the run directory, ``GOOSE_MODE=chat``, Goose's keyring and telemetry off, the output
  token cap, the proxy, and the key in the one variable its provider reads. No ``RUST_*``, debug, ``GH_*``,
  ``XDG_*`` or host-override variable can pass.
* **Key hygiene** (condition 7). ``RLIMIT_CORE`` is 0 before the child starts (:func:`limit_core`); the key's literal
  value is removed from stderr before ``scan_content`` reads it (:func:`redact`); and the run directory is removed
  with :func:`agentteams._sandbox_profiles.remove_tree` after every call.

Goose names checked against the pinned 1.61.1 binary: the ``run`` flags from ``goose run --help``; the variables as
strings in the binary (their effect is not otherwise verified here; the network barrier holds either way).
Integrity-pinned. Stdlib only.
"""

from __future__ import annotations

import importlib.util
import os
import resource
import tempfile
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from agentteams import _sandbox_profiles as SP
from agentteams.collab_watch.proc import SAFE_PATH, run_bounded, scrub_stderr
from agentteams.collab_watch.providers import OLLAMA_UPSTREAM, Provider

SANDBOX_EXEC = "/usr/bin/sandbox-exec"
CHILD_TIMEOUT_S = 60
CHILD_STDOUT_CAP = 256 << 10
#: The only environment names a child may carry.
ALLOWED_ENV = frozenset({"PATH", "HOME", "TMPDIR", "LANG", "NO_COLOR", "GOOSE_MODE", "GOOSE_DISABLE_KEYRING",
                         "GOOSE_TELEMETRY_ENABLED", "GOOSE_TELEMETRY_OFF", "OTEL_SDK_DISABLED", "GOOSE_MAX_TOKENS",
                         "HTTPS_PROXY", "https_proxy", "OLLAMA_HOST", "OPENROUTER_API_KEY"})
#: Names refused outright (debug output can print a key; a host override would bypass the fixed provider list).
DENIED_ENV = frozenset({"RUST_LOG", "RUST_BACKTRACE", "RUST_LIB_BACKTRACE", "GOOSE_DEBUG", "GOOSE_CODEX_DEBUG",
                        "GOOSE_CURSOR_AGENT_DEBUG", "OPENROUTER_HOST", "GOOSE_PATH_ROOT", "GOOSE_ADDITIONAL_CONFIG_FILES",
                        "OTEL_EXPORTER_OTLP_ENDPOINT", "GITHUB_TOKEN", "GH_TOKEN", "GOOSE_ALLOWLIST",
                        "OLLAMA_API_KEY", "OLLAMA_CLOUD_API_KEY"})
#: Prefixes refused outright. Beside the debug and host families, Goose 1.61.1's names that inject context
#: (``GOOSE_MOIM_``), load TLS or client certificates, fetch recipes, or export traces
#: (SEC-2026-12-02-goose-1.61.1-repin).
DENIED_PREFIXES = ("GH_", "GITHUB_", "RUST_", "XDG_", "DYLD_", "LD_", "OTEL_EXPORTER", "OTEL_TRACES_", "GOOSE_MOIM_",
                   "GOOSE_TLS_", "GOOSE_CLIENT_", "GOOSE_RECIPE_")
#: Goose's settings that every child gets (names as strings in the pinned binary).
FIXED_GOOSE_ENV = {"GOOSE_MODE": "chat", "GOOSE_DISABLE_KEYRING": "1", "GOOSE_TELEMETRY_ENABLED": "false",
                   "GOOSE_TELEMETRY_OFF": "1", "OTEL_SDK_DISABLED": "true"}
_RUN_SUBDIRS = ("home", "tmp", "work")
#: Mach services the child may not look up: the keychain's server, a second barrier beside the keychain files'
#: read-deny, which ``(allow default)`` would otherwise leave open (SEC-2026-12-01-collab-watch-reviewer-impl, 2).
DENIED_MACH_SERVICES = ("com.apple.SecurityServer",)


class ChildRefused(RuntimeError):
    """A child run refused before it started: a path, a profile or an environment that fails its check."""


@dataclass(frozen=True)
class ChildResult:
    """What one child run left: its exit code, stdout, and a scrubbed stderr line.

    Attributes:
        rc: The exit code.
        stdout: The stdout, with the key's literal value removed (the caller parses it).
        stderr: One scrubbed line (the key removed, then scanned).
        key_in_stdout: True when the key's literal value appeared in stdout.
    """

    rc: int
    stdout: bytes
    stderr: str
    key_in_stdout: bool


def limit_core(setrlimit: Callable[[int, tuple[int, int]], None] = resource.setrlimit) -> None:
    """Set ``RLIMIT_CORE`` to 0 in this process, so neither it nor the child it starts can dump the key in a core.

    Args:
        setrlimit: ``resource.setrlimit`` (a test double).

    Raises:
        OSError: The limit can't be set.
    """
    _soft, hard = resource.getrlimit(resource.RLIMIT_CORE)
    setrlimit(resource.RLIMIT_CORE, (0, hard))


def denied_reads(state_dir: Path, home: Path) -> list[str]:
    """The paths the child may not read: the state dir, the keychains, ``~/.ssh`` and ``~/.config/gh``.

    Args:
        state_dir: The vetted state directory.
        home: The operator's real home directory.

    Returns:
        Absolute paths.

    Raises:
        Nothing.
    """
    return [str(state_dir), str(home / "Library" / "Keychains"), "/Library/Keychains", str(home / ".ssh"),
            str(home / ".config" / "gh")]


def make_run_dir(state_dir: Path, home: Path, base: str | None = None) -> Path:
    """Create a fresh, empty 0700 run directory with ``home``, ``tmp`` and ``work`` inside it.

    Args:
        state_dir: The state directory (the run directory must not be inside it, nor inside a denied path).
        home: The operator's real home directory.
        base: Where to create it (default the system temporary directory).

    Returns:
        Its real path.

    Raises:
        ChildRefused: It would sit inside a path the child may not read.
        OSError: It can't be created.
    """
    run = Path(os.path.realpath(tempfile.mkdtemp(prefix="collab-watch-review-", dir=base)))
    os.chmod(run, 0o700)
    for deny in denied_reads(Path(os.path.realpath(state_dir)), home):
        real = os.path.realpath(deny)
        if str(run) == real or str(run).startswith(real.rstrip("/") + "/"):
            SP.remove_tree(str(run))
            raise ChildRefused(f"the run directory would sit inside {deny}, which the child may not read")
    for sub in _RUN_SUBDIRS:
        (run / sub).mkdir(mode=0o700)
    return run


def child_profile(run_dir: Path, goose: str, state_dir: Path, port: int, home: Path,
                  extra_exec: Sequence[str] = ()) -> str:
    """The Seatbelt profile for one child: writes in the run dir only, reads and the keychain denied, one loopback port.

    Args:
        run_dir: The run directory from :func:`make_run_dir`.
        goose: The pinned Goose's resolved path (the only program it may execute, with *extra_exec*).
        state_dir: The state directory (read- and write-denied, as the builder's key dir).
        port: The one loopback port it may connect to (the proxy or the filter).
        home: The operator's real home directory.
        extra_exec: A selftest probe's own tool, executable by exact path.

    Returns:
        SBPL text.

    Raises:
        ChildRefused: The builder refuses a path or the port.
    """
    try:
        return SP.seatbelt_profile(root=run_dir, exec_paths=(), write_roots=("home", "work"), tmp_dir=run_dir / "tmp",
                                   exec_literals=[goose, *extra_exec], protected_rel=(), key_dir=str(state_dir),
                                   dev_writes=("/dev/null", "/dev/dtracehelper"),
                                   deny_reads=denied_reads(state_dir, home), deny_network=True,
                                   allow_loopback_port=port, deny_mach_lookups=DENIED_MACH_SERVICES)
    except SP.ConfinementError as exc:
        raise ChildRefused(str(exc)) from exc


def child_env(run_dir: Path, provider: Provider, key: str | None, port: int, max_tokens: int) -> dict[str, str]:
    """The child's whole environment, built from nothing.

    Args:
        run_dir: The run directory.
        provider: The provider.
        key: The model key (None for a provider without one, or a barrier probe).
        port: The proxy's or the filter's loopback port.
        max_tokens: The output-token cap passed to the provider.

    Returns:
        The environment.

    Raises:
        Nothing.
    """
    env = {"PATH": SAFE_PATH, "HOME": str(run_dir / "home"), "TMPDIR": str(run_dir / "tmp"), "LANG": "C.UTF-8",
           "NO_COLOR": "1", "GOOSE_MAX_TOKENS": str(int(max_tokens)), **FIXED_GOOSE_ENV}
    if provider.local:
        env["OLLAMA_HOST"] = f"http://127.0.0.1:{port}"
    else:
        env["HTTPS_PROXY"] = env["https_proxy"] = f"http://127.0.0.1:{port}"
    if key and provider.key_env:
        env[provider.key_env] = key
    return env


def check_child_env(env: Mapping[str, str], run_dir: Path, provider: Provider, key: str | None) -> None:
    """Refuse a child environment that breaks the key-hygiene or barrier rules (condition 7).

    Args:
        env: The environment about to be passed.
        run_dir: The run directory.
        provider: The provider.
        key: The model key, or None.

    Raises:
        ChildRefused: A name outside :data:`ALLOWED_ENV` or in :data:`DENIED_ENV` (or a denied prefix, or holding
            ``DEBUG``); ``HOME`` or ``TMPDIR`` outside the run directory; a fixed Goose setting changed; or the key
            anywhere but its provider's one variable.
    """
    for name in env:
        if (name in DENIED_ENV or name.startswith(DENIED_PREFIXES) or "DEBUG" in name.upper()
                or name not in ALLOWED_ENV):
            raise ChildRefused(f"the child environment may not carry {name}")
    root = str(run_dir).rstrip("/") + "/"
    for name in ("HOME", "TMPDIR"):
        if not env.get(name, "").startswith(root):
            raise ChildRefused(f"{name} must be inside the run directory")
    for name, value in FIXED_GOOSE_ENV.items():
        if env.get(name) != value:
            raise ChildRefused(f"{name} must be {value!r}")
    for name, value in env.items():
        if key and key in value and name != provider.key_env:
            raise ChildRefused(f"the key may travel only in {provider.key_env or 'no variable'}, not {name}")


def redact(raw: bytes, key: str | None) -> bytes:
    """Remove the key's literal value from captured output (before it is scanned or recorded).

    Args:
        raw: The captured bytes.
        key: The key, or None.

    Returns:
        The bytes with every occurrence replaced by ``[key removed]``.

    Raises:
        Nothing.
    """
    return raw.replace(key.encode("utf-8"), b"[key removed]") if key else raw


def _load_proxy_module() -> Any:
    """The shipped CONNECT proxy, loaded from its file (it is a script in package data, not a module)."""
    import agentteams

    path = Path(agentteams.__file__).resolve().parent / "data" / "vulnscan_tools" / "egress_proxy.py"
    spec = importlib.util.spec_from_file_location("agentteams_collab_watch_egress_proxy", path)
    if spec is None or spec.loader is None:
        raise ChildRefused(f"the egress proxy can't be loaded from {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def start_proxy(allow: frozenset[str]) -> Any:
    """Start the CONNECT proxy on ``127.0.0.1`` and a free port, allowing exactly *allow*.

    Args:
        allow: ``host:port`` endpoints (lower case).

    Returns:
        The running server (``server_address[1]`` is its port; ``shutdown()`` stops it).

    Raises:
        ChildRefused: *allow* is empty, or the proxy can't be loaded.
        OSError: It can't listen.
    """
    if not allow:
        raise ChildRefused("the egress proxy needs one allowed endpoint")
    mod = _load_proxy_module()
    handler = type("ReviewerAllowHandler", (mod.Handler,), {"allow": frozenset(allow)})
    srv = mod.Server(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    return srv


class Egress:
    """The one loopback way out for one call: the proxy (to the provider's host:443) or the Ollama filter."""

    def __init__(self, provider: Provider, model: str, *, starter: Callable[[Provider, str], Any] | None = None) -> None:
        """Bind to a provider.

        Args:
            provider: The provider from the fixed list.
            model: The model (the Ollama filter pins it).
            starter: Starts the server and returns it (a test double; default the proxy or the filter).
        """
        self.provider, self.model, self.srv = provider, model, None
        self.starter = starter or _default_starter

    def __enter__(self) -> int:
        self.srv = self.starter(self.provider, self.model)
        return int(self.srv.server_address[1])

    def __exit__(self, *_exc: object) -> None:
        if self.srv is not None:
            self.srv.shutdown()
            self.srv.server_close()


def _default_starter(provider: Provider, model: str) -> Any:
    if provider.local:
        from agentteams import ollama_filter

        try:
            return ollama_filter.start(model=model, upstream=OLLAMA_UPSTREAM, port=0)
        except ollama_filter.FilterConfigError as exc:
            raise ChildRefused(f"ollama_filter refused: {exc}") from exc
    return start_proxy(frozenset({f"{provider.host}:{provider.port}"}))


def run_child(command: Callable[[Path], list[str]], *, goose: str, provider: Provider, key: str | None, port: int,
              state_dir: Path, max_tokens: int, stdin_data: bytes | None = None, extra_exec: Sequence[str] = (),
              run: Callable[..., tuple[int, bytes, bytes]] = run_bounded, base: str | None = None,
              home: Path | None = None, inspect: Callable[[Path], None] | None = None,
              timeout: float = CHILD_TIMEOUT_S) -> ChildResult:
    """Run one command under the child sandbox, in a fresh run directory that is removed afterwards.

    Args:
        command: Builds the command's argv from the run directory.
        goose: The pinned Goose's resolved path.
        provider: The provider.
        key: The model key, or None.
        port: The egress port (:class:`Egress`).
        state_dir: The state directory.
        max_tokens: The output-token cap.
        stdin_data: The child's stdin.
        extra_exec: A selftest probe's own tool.
        run: :func:`agentteams.collab_watch.proc.run_bounded` (a test double).
        base: Where the run directory is created.
        home: The operator's real home directory (default ``Path.home()``).
        inspect: Called with the run directory after the child exits, before it is removed (the selftest's
            canaries).
        timeout: Seconds before the child is killed.

    Returns:
        The result.

    Raises:
        ChildRefused: The run directory, profile or environment fails its check.
        FetchError: The child didn't start, timed out, or overran its stdout cap.
        OSError: The run directory can't be created.
    """
    limit_core()
    home = Path(os.path.realpath(home or Path.home()))
    state_dir = Path(os.path.realpath(state_dir))
    run_dir = make_run_dir(state_dir, home, base)
    try:
        profile = child_profile(run_dir, goose, state_dir, port, home, extra_exec)
        env = child_env(run_dir, provider, key, port, max_tokens)
        check_child_env(env, run_dir, provider, key)
        argv = [SANDBOX_EXEC, "-p", profile, *command(run_dir)]
        rc, out, err = run(argv, env, timeout=timeout, stdout_cap=CHILD_STDOUT_CAP, stdin_data=stdin_data,
                           cwd=str(run_dir / "work"))
        leaked = bool(key) and key.encode("utf-8") in out
        result = ChildResult(rc, redact(out, key), scrub_stderr(redact(err, key)), leaked)
        if inspect is not None:
            inspect(run_dir)
        return result
    finally:
        SP.remove_tree(str(run_dir))
