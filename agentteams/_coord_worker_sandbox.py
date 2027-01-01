"""_coord_worker_sandbox.py — Mandatory OS sandbox, hardened runner presets, and env scrubbing for Mode 2 message workers.

Implements Invariant I-1 (Mode 2 OS-sandboxed spawn strictly confined to the target repository) and Invariant I-2
(read-only + supervisor-brokered message transmission only, zero direct bus/key access inside the worker OS sandbox,
and strict environment allowlisting).

Reuses :mod:`agentteams._sandbox_profiles` for Seatbelt SBPL (macOS) and ``bwrap`` (Linux) confinement. Fails closed
with :class:`agentteams._sandbox_profiles.ConfinementError` when no OS sandbox is available on the host.
"""

from __future__ import annotations

import contextlib
import importlib.util
import ipaddress
import logging
import os
import re
import select
import shutil
import socket
import socketserver
import sys
import threading
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from agentteams._sandbox_profiles import ConfinementError, bwrap_argv, seatbelt_profile

_LOG = logging.getLogger(__name__)

#: The only runner presets accepted by Mode 2 headless message agents. Arbitrary command arrays are refused.
ALLOWED_RUNNER_PRESETS: tuple[str, ...] = ("auto", "claude", "codex")

#: Extra bin directories searched after PATH (launchd starts with a minimal PATH).
EXTRA_BIN_DIRS: tuple[str, ...] = ("~/.local/bin", "/opt/homebrew/bin", "/usr/local/bin")

#: Strict environment allowlist for headless message workers. Never inherits signing keys or host tokens.
WORKER_ENV_NAMES: frozenset[str] = frozenset({
    "HOME", "USER", "LOGNAME", "SHELL", "LANG", "TERM", "TMPDIR", "TZ", "PATH",
    "SSL_CERT_FILE", "SSL_CERT_DIR", "NODE_EXTRA_CA_CERTS",
    "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "http_proxy", "https_proxy", "no_proxy",
    "CLAUDE_CONFIG_DIR", "CLAUDE_CODE_OAUTH_TOKEN", "OPENAI_API_KEY",
})
WORKER_ENV_PREFIXES: tuple[str, ...] = ("LC_", "ANTHROPIC_")

#: Default /dev nodes writable inside macOS Seatbelt.
_DEV_WRITES: tuple[str, ...] = ("/dev/null", "/dev/tty", "/dev/dtracehelper")

#: Home-relative credential stores always read-denied inside the worker OS sandbox.
_HOME_DENY_READS: tuple[str, ...] = (
    ".ssh", ".aws", ".gnupg", ".kube", ".docker",
    ".netrc", ".npmrc", ".pypirc", ".git-credentials",
)

#: Default executable search roots allowed by Seatbelt process-exec*.
_DEFAULT_EXEC_ROOTS: tuple[str, ...] = (
    "/usr/bin", "/bin", "/usr/sbin", "/sbin",
    "/usr/local", "/opt/homebrew", "/System/Library",
)

__all__ = [
    "ALLOWED_RUNNER_PRESETS",
    "ConfinementError",
    "EXTRA_BIN_DIRS",
    "WORKER_ENV_NAMES",
    "WORKER_ENV_PREFIXES",
    "build_worker_sandbox_argv",
    "is_blocked_egress_ip",
    "mode2b_egress_proxy",
    "mode2b_sandbox_context",
    "resolve_allowed_egress_hosts",
    "resolve_hardened_runner",
    "resolve_mode2b_egress_hosts",
    "sandboxed_worker_context",
    "scrub_worker_env",
    "worker_egress_proxy",
]


def _search_dirs(extra: tuple[str, ...] = EXTRA_BIN_DIRS) -> list[str]:
    """Return absolute directories from PATH followed by *extra* (never relative entries)."""
    dirs = [*os.environ.get("PATH", "").split(os.pathsep), *map(os.path.expanduser, extra)]
    seen: set[str] = set()
    out: list[str] = []
    for d in dirs:
        if d and os.path.isabs(d) and d not in seen:
            seen.add(d)
            out.append(d)
    return out


def scrub_worker_env(
    extra: dict[str, str] | None = None,
    *,
    tmp_dir: Path | None = None,
    extra_bin_dirs: tuple[str, ...] = EXTRA_BIN_DIRS,
) -> dict[str, str]:
    """Return a strictly allowlisted environment for a headless message worker.

    Drops all daemon/host secrets (``AGENTTEAMS_MANAGEMENT_SIGNING_KEY``, ``AGENTTEAMS_DECISION_*``,
    ``GITHUB_TOKEN``, etc.) and merges only explicit non-secret *extra* variables.
    """
    env = {
        k: v
        for k, v in os.environ.items()
        if k in WORKER_ENV_NAMES or k.startswith(WORKER_ENV_PREFIXES)
    }
    env["PATH"] = os.pathsep.join(_search_dirs(extra_bin_dirs))
    if tmp_dir is not None:
        env["TMPDIR"] = str(tmp_dir)
    if extra:
        for k, v in extra.items():
            env[str(k)] = str(v)
    return env


def resolve_hardened_runner(
    configured: list[str] | str | None,
    *,
    prompt: str = "",
    extra_bin_dirs: tuple[str, ...] = EXTRA_BIN_DIRS,
    skip_runners: set[str] | None = None,
) -> tuple[str, list[str]] | None:
    """Resolve a fixed, least-privilege headless runner preset (``auto``, ``claude``, or ``codex``).

    Arbitrary command arrays or executables are refused (Invariant I-2 / R3).

    Returns:
        ``(preset_name, argv)`` or ``None`` if no matching executable is installed.

    Raises:
        ValueError: If *configured* is not one of :data:`ALLOWED_RUNNER_PRESETS`.
    """
    from agentteams._coord_fallback_runner import build_worker_argv

    if not configured:
        return None
    if isinstance(configured, str):
        tokens = [configured.strip().lower()]
    else:
        tokens = [str(tok).strip().lower() for tok in configured if str(tok).strip()]

    if len(tokens) != 1 or tokens[0] not in ALLOWED_RUNNER_PRESETS:
        raise ValueError(
            f"headless runner must be one of {', '.join(ALLOWED_RUNNER_PRESETS)} "
            f"(arbitrary commands are refused under Invariant I-2), got {configured!r}"
        )

    preset = tokens[0]
    search_path = os.pathsep.join(_search_dirs(extra_bin_dirs))
    skipped = {s.strip().lower() for s in (skip_runners or set()) if s.strip()}

    def _claude_cmd() -> list[str] | None:
        claude_bin = shutil.which("claude", path=search_path)
        if not claude_bin:
            return None
        if prompt:
            return build_worker_argv(claude_bin, prompt)
        # Return prefix ending with "--" when prompt will be appended by caller.
        return build_worker_argv(claude_bin, "")[:-1]

    def _codex_cmd() -> list[str] | None:
        codex_bin = shutil.which("codex", path=search_path)
        if not codex_bin:
            return None
        base = [
            codex_bin,
            "exec",
            "--sandbox",
            "read-only",
            "-c",
            "mcp_servers={}",
            "-c",
            "mcp_servers.agentteams-coord.enabled=false",
        ]
        return [*base, prompt] if prompt else base

    if preset == "claude":
        cmd = _claude_cmd()
        return ("claude", cmd) if cmd else None
    if preset == "codex":
        cmd = _codex_cmd()
        return ("codex", cmd) if cmd else None

    # preset == "auto"
    candidates: list[tuple[str, list[str]]] = []
    c_cmd = _claude_cmd()
    if c_cmd:
        candidates.append(("claude", c_cmd))
    x_cmd = _codex_cmd()
    if x_cmd:
        candidates.append(("codex", x_cmd))
    for name, cmd in candidates:
        if name not in skipped:
            return (name, cmd)
    return candidates[0] if candidates else None


def _sibling_repo_paths(
    workspace_root: Path,
    *,
    exclude_paths: tuple[Path, ...] = (),
) -> list[str]:
    """Return sibling directory paths beside *workspace_root* (including nested repo groups) to read-deny."""
    real_ws = workspace_root.resolve()
    parent = real_ws.parent
    if not parent.is_dir() or parent == real_ws:
        return []
    if str(parent) in ("/", "/tmp", "/private/tmp", "/var", "/private/var"):
        return []
    excluded = [p.resolve() for p in exclude_paths]
    scan_dirs: list[tuple[Path, Path]] = [(parent, real_ws)]
    home_real = Path.home().resolve()
    grandparent = parent.parent
    if (
        grandparent.is_dir()
        and grandparent != parent
        and grandparent != home_real
        and grandparent.is_relative_to(home_real)
        and str(grandparent) not in ("/", "/tmp", "/private/tmp", "/var", "/private/var")
    ):
        scan_dirs.append((grandparent, parent))

    siblings: list[str] = []
    seen: set[str] = set()
    for scan_dir, skip_entry in scan_dirs:
        try:
            for entry in sorted(scan_dir.iterdir()):
                if entry.is_symlink():
                    continue
                try:
                    real_entry = entry.resolve()
                except OSError as exc:
                    _LOG.debug("skipping unresolvable sibling path %s: %s", entry, exc)
                    continue
                if real_entry == skip_entry or real_entry == real_ws:
                    continue
                if any(ex == real_entry or real_entry in ex.parents for ex in excluded):
                    continue
                if entry.is_dir():
                    s_path = str(entry)
                    if s_path not in seen:
                        seen.add(s_path)
                        siblings.append(s_path)
        except OSError as exc:
            _LOG.debug("skipping unreadable sibling directory %s: %s", scan_dir, exc)
    return siblings


def collect_worker_deny_reads(
    workspace_root: Path,
    *,
    bus_dir: Path | None = None,
    keyring_dir: Path | None = None,
    exclude_paths: tuple[Path, ...] = (),
) -> tuple[str, list[str]]:
    """Return ``(key_dir, deny_reads)`` for the worker OS sandbox.

    Always denies ``~/.config/agentteams/keys``, ``~/.agentteams/bus`` (and explicit *bus_dir*),
    credential stores (``~/.ssh``, ``~/.aws``, ``~/.gnupg``, etc.), and sibling repositories.
    """
    home = Path.home()
    key_dir = str((keyring_dir or (home / ".config" / "agentteams" / "keys")).expanduser())
    deny: list[str] = [
        str((home / ".agentteams" / "bus").expanduser()),
    ]
    if bus_dir is not None:
        bus_str = str(bus_dir.expanduser())
        if bus_str not in deny:
            deny.append(bus_str)
    for rel in _HOME_DENY_READS:
        deny.append(str(home / rel))
    deny.extend(_sibling_repo_paths(workspace_root, exclude_paths=exclude_paths))
    return key_dir, deny


def build_worker_sandbox_argv(
    inner_argv: list[str],
    *,
    workspace_root: Path,
    tmp_dir: Path,
    bus_dir: Path | None = None,
    keyring_dir: Path | None = None,
    deny_network: bool = False,
    allow_loopback_port: int | None = None,
    platform_override: str | None = None,
) -> list[str]:
    """Wrap *inner_argv* in a mandatory OS sandbox (Seatbelt on macOS, ``bwrap`` on Linux).

    Enforces:
    - Zero filesystem writes outside *tmp_dir* (``workspace_root`` is strictly read-only).
    - Total read+write denial of ``~/.config/agentteams/keys/**`` and ``~/.agentteams/bus/**``.
    - Read denial of host credential stores (``~/.ssh``, ``~/.aws``, ``~/.gnupg``, etc.) and sibling repos.
    - Fail-closed :class:`ConfinementError` if no OS sandbox is available.
    """
    if not inner_argv or not inner_argv[0]:
        raise ValueError("inner_argv must be a non-empty command list")

    plat = (platform_override or sys.platform).lower()
    exe_path = Path(inner_argv[0])
    key_dir, deny_reads = collect_worker_deny_reads(
        workspace_root, bus_dir=bus_dir, keyring_dir=keyring_dir,
        exclude_paths=(tmp_dir, exe_path.parent),
    )

    if plat == "darwin":
        sandbox_exec = shutil.which("sandbox-exec") or (
            "/usr/bin/sandbox-exec" if os.path.isfile("/usr/bin/sandbox-exec") else None
        )
        if not sandbox_exec:
            raise ConfinementError("macOS sandbox-exec is unavailable; refusing unconfined worker")
        home = Path.home()
        exec_paths = [
            p for p in (
                *_DEFAULT_EXEC_ROOTS,
                str(Path(sys.executable).resolve().parent),
                str(home / ".local"),
                str(home / ".nvm"),
                str(home / ".volta"),
            )
            if os.path.exists(p)
        ]
        # Allow the directory containing the resolved worker executable (e.g. node/claude/codex).
        exe_parent = str(Path(inner_argv[0]).resolve().parent)
        if exe_parent not in exec_paths and os.path.exists(exe_parent):
            exec_paths.append(exe_parent)
        profile = seatbelt_profile(
            root=workspace_root,
            exec_paths=exec_paths,
            write_roots=(),
            tmp_dir=tmp_dir,
            exec_literals=(inner_argv[0],),
            protected_rel=(),
            key_dir=key_dir,
            dev_writes=_DEV_WRITES,
            deny_reads=deny_reads,
            deny_network=deny_network,
            allow_loopback_port=allow_loopback_port,
        )
        return [sandbox_exec, "-p", profile, "--", *inner_argv]

    if plat.startswith("linux"):
        bwrap_bin = shutil.which("bwrap")
        if not bwrap_bin:
            raise ConfinementError("Linux bwrap is unavailable; refusing unconfined worker")
        prefix = bwrap_argv(
            root=workspace_root,
            write_roots=(),
            tmp_dir=tmp_dir,
            cwd=workspace_root,
            protected_rel=(),
            key_dir=key_dir,
            deny_reads=deny_reads,
            deny_network=deny_network,
        )
        return [*prefix, "--", *inner_argv]

    raise ConfinementError(f"unsupported platform {plat!r} for OS-sandboxed message worker; refusing unconfined execution")


_DEFAULT_EGRESS_HOSTS: frozenset[str] = frozenset({"api.anthropic.com:443", "api.openai.com:443"})
_SAFE_HOST_RE = re.compile(r"^[A-Za-z0-9.-]{1,253}$")


def resolve_allowed_egress_hosts() -> frozenset[str]:
    """Return allowed ``host:port`` endpoints for the supervisor-owned Mode 2 egress CONNECT proxy."""
    hosts = set(_DEFAULT_EGRESS_HOSTS)
    for var in ("ANTHROPIC_BASE_URL", "OPENAI_BASE_URL"):
        raw = os.environ.get(var, "").strip()
        if not raw:
            continue
        parsed = urlparse(raw)
        host = (parsed.hostname or "").strip().lower()
        if not host or not _SAFE_HOST_RE.fullmatch(host):
            continue
        try:
            port = parsed.port or (80 if parsed.scheme == "http" else 443)
        except ValueError as exc:
            _LOG.debug("ignoring unparseable %s URL port: %s", var, exc)
            continue
        if 1 <= port <= 65535:
            hosts.add(f"{host}:{port}")
    return frozenset(hosts)


def _load_egress_proxy_module() -> Any:
    """Load the shipped allowlisting CONNECT proxy from ``data/vulnscan_tools/egress_proxy.py``."""
    import agentteams

    path = Path(agentteams.__file__).resolve().parent / "data" / "vulnscan_tools" / "egress_proxy.py"
    spec = importlib.util.spec_from_file_location("agentteams_coord_worker_egress_proxy", path)
    if spec is None or spec.loader is None:
        raise ConfinementError(f"egress proxy unavailable at {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@contextlib.contextmanager
def worker_egress_proxy(allow: frozenset[str] | None = None) -> Iterator[int]:
    """Run a supervisor-owned loopback CONNECT proxy allowing only *allow* ``host:port`` targets."""
    endpoints = allow if allow is not None else resolve_allowed_egress_hosts()
    if not endpoints:
        raise ConfinementError("worker egress proxy requires at least one allowed endpoint")
    mod = _load_egress_proxy_module()
    handler = type("CoordWorkerAllowHandler", (mod.Handler,), {"allow": endpoints})
    srv = mod.Server(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
    try:
        yield int(srv.server_address[1])
    finally:
        srv.shutdown()
        srv.server_close()


def _loopback_base_url_port() -> int | None:
    """Return the port when ``ANTHROPIC_BASE_URL`` or ``OPENAI_BASE_URL`` targets a local loopback server."""
    for var in ("ANTHROPIC_BASE_URL", "OPENAI_BASE_URL"):
        raw = os.environ.get(var, "").strip()
        if not raw:
            continue
        parsed = urlparse(raw)
        host = (parsed.hostname or "").strip().lower()
        if host in ("127.0.0.1", "localhost", "::1"):
            try:
                port = parsed.port
            except ValueError as exc:
                _LOG.debug("ignoring unparseable %s loopback port: %s", var, exc)
                continue
            if port is not None and 1 <= port <= 65535:
                return int(port)
    return None


@contextlib.contextmanager
def sandboxed_worker_context(
    inner_argv: list[str],
    *,
    workspace_root: Path,
    tmp_dir: Path,
    bus_dir: Path | None = None,
    keyring_dir: Path | None = None,
    extra_env: dict[str, str] | None = None,
    extra_bin_dirs: tuple[str, ...] = EXTRA_BIN_DIRS,
    platform_override: str | None = None,
) -> Iterator[tuple[list[str], dict[str, str]]]:
    """Build OS-sandboxed argv and scrubbed env, pairing Seatbelt ``deny_network`` with a loopback egress proxy.

    On Linux the worker keeps the host's network. ``bwrap`` can only remove it whole (``--unshare-net``), and the new
    namespace has its own loopback, so the worker could reach neither the supervisor's proxy nor the model API. The
    file, process and environment limits apply on both systems.
    """
    plat = (platform_override or sys.platform).lower()
    merged_extra = dict(extra_env or {})
    if plat == "darwin":
        local_port = _loopback_base_url_port()
        if local_port is not None:
            env = scrub_worker_env(merged_extra, tmp_dir=tmp_dir, extra_bin_dirs=extra_bin_dirs)
            sandboxed_argv = build_worker_sandbox_argv(
                inner_argv,
                workspace_root=workspace_root,
                tmp_dir=tmp_dir,
                bus_dir=bus_dir,
                keyring_dir=keyring_dir,
                deny_network=True,
                allow_loopback_port=local_port,
                platform_override=platform_override,
            )
            yield sandboxed_argv, env
            return
        with worker_egress_proxy() as egress_port:
            proxy_url = f"http://127.0.0.1:{egress_port}"
            merged_extra["HTTPS_PROXY"] = proxy_url
            merged_extra["https_proxy"] = proxy_url
            env = scrub_worker_env(merged_extra, tmp_dir=tmp_dir, extra_bin_dirs=extra_bin_dirs)
            sandboxed_argv = build_worker_sandbox_argv(
                inner_argv,
                workspace_root=workspace_root,
                tmp_dir=tmp_dir,
                bus_dir=bus_dir,
                keyring_dir=keyring_dir,
                deny_network=True,
                allow_loopback_port=egress_port,
                platform_override=platform_override,
            )
            yield sandboxed_argv, env
        return

    env = scrub_worker_env(merged_extra, tmp_dir=tmp_dir, extra_bin_dirs=extra_bin_dirs)
    sandboxed_argv = build_worker_sandbox_argv(
        inner_argv,
        workspace_root=workspace_root,
        tmp_dir=tmp_dir,
        bus_dir=bus_dir,
        keyring_dir=keyring_dir,
        deny_network=False,
        platform_override=platform_override,
    )
    yield sandboxed_argv, env


_CGNAT_NET = ipaddress.IPv4Network("100.64.0.0/10")
_CONNECT_443_RE = re.compile(r"CONNECT ([A-Za-z0-9.-]{1,253}):(\d{1,5}) HTTP/1\.[01]\r?\n")
_PROXY_IDLE_SECONDS = 300


def is_blocked_egress_ip(ip_str: str) -> bool:
    """Return True if *ip_str* is private (RFC-1918), loopback, link-local/metadata, or otherwise non-public (CWE-918)."""
    try:
        addr = ipaddress.ip_address(ip_str.strip())
    except ValueError:
        return True
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped is not None:
        addr = addr.ipv4_mapped
    if (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
    ):
        return True
    if isinstance(addr, ipaddress.IPv4Address) and addr in _CGNAT_NET:
        return True
    return False


def resolve_mode2b_egress_hosts(provider: str | None = None) -> frozenset[str]:
    """Return strictly port-443 LLM API ``host:443`` endpoints allowed for a Mode 2B worker.

    Offline providers (``wasm``) return an empty frozenset (no proxy, ``allow_loopback_port=None``).
    Non-443 ports and IP literals are always refused fail-closed.
    """
    clean = str(provider or "").strip().lower()
    if clean == "wasm":
        return frozenset()
    if clean == "claude":
        hosts = {"api.anthropic.com:443"}
    elif clean == "codex":
        hosts = {"api.openai.com:443"}
    else:
        hosts = {"api.anthropic.com:443", "api.openai.com:443"}

    for var in ("ANTHROPIC_BASE_URL", "OPENAI_BASE_URL"):
        raw = os.environ.get(var, "").strip()
        if not raw:
            continue
        parsed = urlparse(raw)
        if parsed.scheme.lower() != "https":
            continue
        host = (parsed.hostname or "").strip().lower()
        if not host or not _SAFE_HOST_RE.fullmatch(host):
            continue
        try:
            ipaddress.ip_address(host)
            continue  # Refuse raw IP literals in env overrides.
        except ValueError as exc:
            _LOG.debug("base URL host %s is not an IP literal: %s", host, exc)
        try:
            port = parsed.port or 443
        except ValueError as exc:
            _LOG.debug("ignoring unparseable port in %s: %s", var, exc)
            continue
        if port == 443:
            hosts.add(f"{host}:443")
    return frozenset(hosts)


def _pipe_sockets(a: socket.socket, b: socket.socket) -> None:
    peers = {a: b, b: a}
    while True:
        ready, _, _ = select.select(list(peers), [], [], _PROXY_IDLE_SECONDS)
        if not ready:
            return
        for s in ready:
            data = s.recv(65536)
            if not data:
                return
            peers[s].sendall(data)


class _Mode2BProxyServer(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True


@contextlib.contextmanager
def mode2b_egress_proxy(
    allow: frozenset[str] | None = None,
    *,
    provider: str | None = None,
    resolver: Callable[[str, int], list[Any]] | None = None,
    connector: Callable[[tuple[str, int], float], socket.socket] | None = None,
) -> Iterator[int]:
    """Run a supervisor-owned loopback CONNECT proxy with port-443 allowlisting and CWE-918 SSRF defense.

    Rejects:
    - Any non-CONNECT request or non-443 port (403).
    - Any host not in *allow* (403).
    - Any target whose DNS resolution yields an RFC-1918, loopback, link-local, cloud-metadata
      (``169.254.169.254``), or non-public IP address (403).
    Connects directly to the validated resolved IP to eliminate DNS-rebinding TOCTOU.
    """
    raw_allow = allow if allow is not None else resolve_mode2b_egress_hosts(provider)
    endpoints = frozenset(
        ep.strip().lower() for ep in raw_allow if ep.strip().lower().endswith(":443")
    )
    if not endpoints:
        raise ConfinementError("Mode 2B egress proxy requires at least one allowlisted :443 endpoint")

    resolve_fn = resolver or (lambda h, p: socket.getaddrinfo(h, p, type=socket.SOCK_STREAM))
    connect_fn = connector or (lambda addr, timeout: socket.create_connection(addr, timeout=timeout))

    class _Mode2BConnectHandler(socketserver.StreamRequestHandler):
        rbufsize = 0

        def _forbid(self) -> None:
            self.wfile.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")

        def handle(self) -> None:
            line = self.rfile.readline(1024).decode("latin-1", errors="replace")
            for _ in range(100):
                header = self.rfile.readline(8192)
                if header in (b"\r\n", b"\n", b""):
                    break
            m = _CONNECT_443_RE.fullmatch(line)
            if not m:
                self._forbid()
                return
            host, port = m.group(1).lower(), int(m.group(2))
            if port != 443 or f"{host}:{port}" not in endpoints:
                self._forbid()
                return
            # Refuse direct blocked IP literals even if somehow listed.
            try:
                ipaddress.ip_address(host)
                if is_blocked_egress_ip(host):
                    self._forbid()
                    return
            except ValueError as exc:
                _LOG.debug("CONNECT host %s is a DNS hostname: %s", host, exc)
            try:
                infos = resolve_fn(host, port)
            except OSError:
                self._forbid()
                return
            if not infos:
                self._forbid()
                return
            validated_ips: list[str] = []
            for info in infos:
                sockaddr = info[4]
                ip_str = str(sockaddr[0])
                if is_blocked_egress_ip(ip_str):
                    self._forbid()
                    return
                if ip_str not in validated_ips:
                    validated_ips.append(ip_str)
            if not validated_ips:
                self._forbid()
                return
            try:
                upstream = connect_fn((validated_ips[0], port), 20.0)
            except OSError:
                self.wfile.write(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
                return
            with upstream:
                upstream.settimeout(None)
                self.wfile.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
                _pipe_sockets(self.connection, upstream)

    try:
        srv = _Mode2BProxyServer(("127.0.0.1", 0), _Mode2BConnectHandler)
    except OSError as exc:
        raise ConfinementError(f"Mode 2B loopback CONNECT proxy failed to bind: {exc}") from exc
    thread = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    try:
        yield int(srv.server_address[1])
    finally:
        srv.shutdown()
        srv.server_close()


@contextlib.contextmanager
def mode2b_sandbox_context(
    inner_argv: list[str],
    *,
    workspace_root: Path,
    tmp_dir: Path,
    provider: str,
    readonly: bool = True,
    worktree_dir: Path | None = None,
    bus_dir: Path | None = None,
    keyring_dir: Path | None = None,
    extra_env: dict[str, str] | None = None,
    extra_bin_dirs: tuple[str, ...] = EXTRA_BIN_DIRS,
    platform_override: str | None = None,
    egress_allow: frozenset[str] | None = None,
) -> Iterator[tuple[list[str], dict[str, str], int | None]]:
    """Build Mode 2B OS-sandboxed argv and scrubbed env with unconditional ``deny_network=True``.

    - Never falls back to ``deny_network=False`` (H5c).
    - Offline providers (``wasm``) run with ``allow_loopback_port=None`` and no proxy.
    - Networked providers bind :func:`mode2b_egress_proxy` on ``127.0.0.1:<port>`` and pass
      ``allow_loopback_port=<port>`` + ``HTTPS_PROXY=http://127.0.0.1:<port>``.
    - Always injects ``CI=1`` and ``NO_BROWSER=1`` for headless non-interactive execution.
    """
    from agentteams import _coord_mode2b

    merged_extra = dict(extra_env or {})
    merged_extra["CI"] = "1"
    merged_extra["NO_BROWSER"] = "1"

    def _build_argv(port: int | None) -> list[str]:
        if readonly:
            return build_worker_sandbox_argv(
                inner_argv,
                workspace_root=workspace_root,
                tmp_dir=tmp_dir,
                bus_dir=bus_dir,
                keyring_dir=keyring_dir,
                deny_network=True,
                allow_loopback_port=port,
                platform_override=platform_override,
            )
        if worktree_dir is None:
            raise ConfinementError("writable Mode 2B sandbox requires worktree_dir")
        return _coord_mode2b.build_mode2b_sandbox_argv(
            inner_argv,
            workspace_root=workspace_root,
            worktree_dir=worktree_dir,
            tmp_dir=tmp_dir,
            bus_dir=bus_dir,
            keyring_dir=keyring_dir,
            deny_network=True,
            allow_loopback_port=port,
            platform_override=platform_override,
        )

    if str(provider or "").strip().lower() == "wasm":
        env = scrub_worker_env(merged_extra, tmp_dir=tmp_dir, extra_bin_dirs=extra_bin_dirs)
        yield _build_argv(None), env, None
        return

    with mode2b_egress_proxy(allow=egress_allow, provider=provider) as proxy_port:
        proxy_url = f"http://127.0.0.1:{proxy_port}"
        merged_extra["HTTPS_PROXY"] = proxy_url
        merged_extra["https_proxy"] = proxy_url
        env = scrub_worker_env(merged_extra, tmp_dir=tmp_dir, extra_bin_dirs=extra_bin_dirs)
        yield _build_argv(proxy_port), env, proxy_port
