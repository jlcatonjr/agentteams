"""_local_ci_container.py — Unprivileged Linux container leg for clean-room local CI (Option A, Phase 2).

Scoped strictly to unprivileged Linux checks (non-bwrap pytest, docs-build, man-diff, lint).
Linux ``bwrap`` confinement and ``wasm-live`` require unprivileged user namespaces and remain cloud-only
on ``main``/release PRs — never weaken container isolation with ``--privileged`` or ``seccomp=unconfined``.

Security invariants:
* Image MUST carry an immutable ``@sha256:<64-hex>`` digest (Rule S-10).
* ``user`` MUST be strict non-root numeric ``uid:gid`` (``^[1-9][0-9]*:[1-9][0-9]*$``).
* ``network`` MUST be ``"none"`` (default) or ``"bridge"`` (never ``host`` / ``container:*``).
* Hardcoded flags: ``--rm``, ``--cap-drop=ALL``, ``--security-opt=no-new-privileges``, ``--read-only``,
  ``--tmpfs /tmp:rw,noexec,nosuid,size=256m``, read-only clone mount ``/workspace:ro``, separate scratch mount
  ``/scratch:rw``.
* Host mount paths containing ``:``, ``,``, NUL, or newlines are refused.
* ``DOCKER_HOST`` is passed ONLY to the host ``docker`` CLI subprocess (never ``-e`` into the container)
  and home-redacted in any diagnostics (OPSEC S-8).

Stdlib only.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

_IMAGE_DIGEST_RE = re.compile(r"^[a-z0-9][a-z0-9._/-]{0,199}@sha256:[0-9a-f]{64}$")
_USER_UID_GID_RE = re.compile(r"^[1-9][0-9]*:[1-9][0-9]*$")
_CHECK_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
_VALID_NETWORKS: tuple[str, ...] = ("none", "bridge")
_UNSAFE_MOUNT_CHARS = (":", ",", "\x00", "\n", "\r")
VALID_CONTAINER_LEG_STATES: tuple[str, ...] = ("not_configured", "ran", "skipped-no-runtime", "failed")


@dataclass(frozen=True)
class ContainerCheckSpec:
    """Single check executed inside the unprivileged Linux container."""

    name: str
    argv: tuple[str, ...]
    required: bool = True
    timeout_seconds: int = 600


@dataclass(frozen=True)
class LinuxContainerSpec:
    """Validated ``linux_container`` configuration block."""

    image: str
    user: str
    checks: tuple[ContainerCheckSpec, ...]
    network: str = "none"


def validate_linux_container_block(raw: Any, err_cls: type[Exception]) -> LinuxContainerSpec | None:
    """Validate optional ``linux_container`` config block; raise *err_cls* on any violation."""
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise err_cls("linux_container must be an object")
    allowed = {"image", "user", "network", "checks"}
    extra = set(raw) - allowed
    if extra:
        raise err_cls(f"linux_container has unknown keys: {sorted(extra)}")
    image = raw.get("image")
    if not isinstance(image, str) or not _IMAGE_DIGEST_RE.fullmatch(image):
        raise err_cls("linux_container.image must be pinned with an immutable @sha256:<64-hex> digest (Rule S-10)")
    user = raw.get("user")
    if not isinstance(user, str) or not _USER_UID_GID_RE.fullmatch(user):
        raise err_cls("linux_container.user must be non-root numeric 'uid:gid' (e.g. '1000:1000')")
    network = raw.get("network", "none")
    if network not in _VALID_NETWORKS:
        raise err_cls(f"linux_container.network must be one of {_VALID_NETWORKS}, got {network!r}")
    checks_raw = raw.get("checks")
    if not isinstance(checks_raw, list) or not (1 <= len(checks_raw) <= 25):
        raise err_cls("linux_container.checks must be a non-empty list of 1..25 check objects")
    specs: list[ContainerCheckSpec] = []
    seen: set[str] = set()
    allowed_chk = {"name", "argv", "required", "timeout_seconds"}
    for idx, chk in enumerate(checks_raw):
        if not isinstance(chk, dict):
            raise err_cls(f"linux_container.checks[{idx}] must be an object")
        c_extra = set(chk) - allowed_chk
        if c_extra:
            raise err_cls(f"linux_container.checks[{idx}] has unknown keys: {sorted(c_extra)}")
        name = chk.get("name")
        if not isinstance(name, str) or not _CHECK_NAME_RE.fullmatch(name):
            raise err_cls(f"linux_container.checks[{idx}].name is invalid: {name!r}")
        if name in seen:
            raise err_cls(f"duplicate linux_container check name: {name!r}")
        seen.add(name)
        argv = chk.get("argv")
        if not isinstance(argv, list) or not (1 <= len(argv) <= 64) or not all(
            isinstance(a, str) and 1 <= len(a) <= 512 for a in argv
        ):
            raise err_cls(f"linux_container.checks[{idx}].argv must be a non-empty list of strings")
        req = chk.get("required", True)
        if not isinstance(req, bool):
            raise err_cls(f"linux_container.checks[{idx}].required must be boolean")
        timeout_s = chk.get("timeout_seconds", 600)
        if isinstance(timeout_s, bool) or not isinstance(timeout_s, int) or not (1 <= timeout_s <= 7200):
            raise err_cls(f"linux_container.checks[{idx}].timeout_seconds must be an int in 1..7200")
        specs.append(ContainerCheckSpec(name=name, argv=tuple(argv), required=req, timeout_seconds=timeout_s))
    return LinuxContainerSpec(image=image, user=user, checks=tuple(specs), network=network)


def _validate_mount_path(path: Path, label: str, err_cls: type[Exception]) -> str:
    resolved = str(path.resolve())
    if any(ch in resolved for ch in _UNSAFE_MOUNT_CHARS):
        raise err_cls(f"unsafe character in {label} mount path")
    return resolved


def find_docker_binary() -> str | None:
    """Locate the ``docker`` CLI on PATH or standard Homebrew/local locations."""
    found = shutil.which("docker")
    if found:
        return found
    for candidate in ("/opt/homebrew/bin/docker", "/usr/local/bin/docker", "/usr/bin/docker"):
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return None


def build_docker_argv(
    docker_bin: str,
    spec: LinuxContainerSpec,
    check: ContainerCheckSpec,
    clone_dir: Path,
    scratch_dir: Path,
    err_cls: type[Exception],
) -> list[str]:
    """Construct the hardened, unprivileged ``docker run`` argument vector."""
    src_ro = _validate_mount_path(clone_dir, "workspace", err_cls)
    src_rw = _validate_mount_path(scratch_dir, "scratch", err_cls)
    return [
        docker_bin, "run", "--rm",
        "--user", spec.user,
        "--network", spec.network,
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--read-only",
        "--tmpfs", "/tmp:rw,noexec,nosuid,size=256m",
        "--mount", f"type=bind,src={src_ro},dst=/workspace,readonly",
        "--mount", f"type=bind,src={src_rw},dst=/scratch",
        "-w", "/workspace",
        spec.image,
        *check.argv,
    ]


def _host_docker_env(real_home: Path) -> dict[str, str]:
    """Minimal host env for the ``docker`` CLI process (never passed via ``-e`` into container)."""
    env: dict[str, str] = {
        "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin",
        "HOME": str(real_home),
        "LANG": "C.UTF-8",
        "LC_ALL": "C",
    }
    if os.environ.get("DOCKER_HOST"):
        env["DOCKER_HOST"] = os.environ["DOCKER_HOST"]
    if os.environ.get("DOCKER_CONTEXT"):
        env["DOCKER_CONTEXT"] = os.environ["DOCKER_CONTEXT"]
    return env


def run_linux_container_leg(
    spec: LinuxContainerSpec,
    clone_dir: Path,
    scratch_dir: Path,
    real_home: Path,
    *,
    require_runtime: bool,
    redact_fn: Callable[[str, Path | None], str],
    err_cls: type[Exception],
) -> tuple[str, list[dict[str, Any]], bool]:
    """Execute *spec* checks in unprivileged Docker; return ``(container_leg_status, check_results, all_required_ok)``."""
    docker_bin = find_docker_binary()
    if docker_bin is None:
        if require_runtime:
            raise err_cls("--require-linux-container set, but 'docker' CLI was not found on this host")
        return "skipped-no-runtime", [], True

    host_env = _host_docker_env(real_home)
    probe = subprocess.run(
        [docker_bin, "info", "--format", "{{.ServerVersion}}"],
        capture_output=True, text=True, env=host_env, timeout=15, check=False, stdin=subprocess.DEVNULL,
    )
    if probe.returncode != 0:
        msg = redact_fn(probe.stderr.strip() or "docker daemon unreachable", real_home)
        if require_runtime:
            raise err_cls(f"--require-linux-container set, but docker daemon is unavailable: {msg}")
        return "skipped-no-runtime", [], True

    results: list[dict[str, Any]] = []
    all_required_ok = True
    for chk in spec.checks:
        argv = build_docker_argv(docker_bin, spec, chk, clone_dir, scratch_dir, err_cls)
        t0 = time.monotonic()
        try:
            proc = subprocess.run(
                argv, capture_output=True, text=False, env=host_env,
                timeout=chk.timeout_seconds, check=False, stdin=subprocess.DEVNULL,
            )
            rc = proc.returncode
            combined = proc.stdout + b"\n---STDERR---\n" + proc.stderr
        except subprocess.TimeoutExpired as exc:
            rc = 124
            out_b = exc.stdout if isinstance(exc.stdout, bytes) else b""
            err_b = exc.stderr if isinstance(exc.stderr, bytes) else b""
            combined = out_b + b"\n---TIMEOUT---\n" + err_b
        except OSError as exc:
            rc = 127
            combined = redact_fn(str(exc), real_home).encode("utf-8", errors="replace")
        elapsed = round(max(0.0, time.monotonic() - t0), 3)
        status = "pass" if rc == 0 else "fail"
        if chk.required and status != "pass":
            all_required_ok = False
        results.append({
            "name": f"container.{chk.name}",
            "argv": [redact_fn(a, real_home) for a in chk.argv],
            "required": chk.required,
            "exit_code": rc,
            "status": status,
            "duration_s": elapsed,
            "log_sha256": hashlib.sha256(combined).hexdigest(),
            "skipped_reason": None,
        })
    return ("ran" if all_required_ok else "failed"), results, all_required_ok
