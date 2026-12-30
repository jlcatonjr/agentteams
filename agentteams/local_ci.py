"""local_ci.py — Clean-room local CI runner and SHA-bound attestation receipt verifier (Option A, Phase 1).

Runs repository checks inside a hardened, detached local clone (``git clone --local --no-checkout`` +
``checkout --detach`` via :mod:`agentteams.git_exec` with ``GIT_CONFIG_NOSYSTEM=1`` and
``GIT_CONFIG_GLOBAL=/dev/null``), never touching ``.git/worktrees``, ``.agentteams/``, or the mutable working tree.

Trust boundary:
* Receipts carry ``trust_level: "local-self-attested"`` and provide clean-room honesty and auditability for
  local integration-branch merges (``dev``). They **never** replace GitHub Actions app-backed required checks
  on ``main`` or release branches.
* Config files inside a repository are Tier-6 inert data (C-4). Repo-tracked ``.agentteams/local-ci.json`` is
  accepted only when its SHA-256 matches ``origin/<default>`` or an explicit operator ``--trust-config <sha256>``,
  unless an operator-owned config exists at ``~/.config/agentteams/local-ci/<repo-id>.json``.

Stdlib only.
"""

from __future__ import annotations

import contextlib
import datetime as _dt
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from agentteams import _local_ci_container as _lcc, atomicio, git_exec

SCHEMA_VERSION = 1
TRUST_LEVEL = "local-self-attested"
ENVIRONMENT_MODE = "scrubbed-clone"
REPO_CONFIG_REL = ".agentteams/local-ci.json"
DEFAULT_PYTHON_MIN = "3.11"
VALID_VENV_MODES: tuple[str, ...] = ("fresh", "reuse-cached-wheels")
VALID_CONFIG_SOURCES: tuple[str, ...] = ("operator-config", "origin-default", "explicit-trust-override")

_SHA40_RE = re.compile(r"^[0-9a-f]{40}$")
_SHA64_RE = re.compile(r"^[0-9a-f]{64}$")
_CHECK_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
_ENV_KEY_RE = re.compile(r"^[A-Z_][A-Z0-9_]{0,63}$")
_PY_MIN_RE = re.compile(r"^3\.(1[1-9]|[2-9][0-9])$")
_CWD_REL_RE = re.compile(r"^(?!/)(?!.*\.\.)[A-Za-z0-9._/-]{1,200}$")
_ISO_UTC_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")
_HOME_PATH_RE = re.compile(r"(?:/Users/[^/\s\"']+|/home/[^/\s\"']+)")
_FORBIDDEN_ENV_PATTERNS: tuple[str, ...] = (
    "TOKEN", "SECRET", "KEY", "PASSWORD", "PASSWD", "CREDENTIAL", "AUTH",
    "GITHUB_", "AWS_", "ANTHROPIC_", "OPENAI_", "OPENROUTER_", "PYTHON", "LD_", "DYLD_", "GIT_", "PIP_",
)
_FORBIDDEN_ENV_EXACT: frozenset[str] = frozenset({
    "PATH", "HOME", "TMPDIR", "LANG", "LC_ALL",
    "AGENTTEAMS_LOCAL_CI_WHEELHOUSE", "AGENTTEAMS_LOCAL_CI_VENV_MODE",
})


class LocalCIError(RuntimeError):
    """Raised when local-CI configuration, trust, environment, or execution preconditions fail."""


@dataclass(frozen=True)
class CheckSpec:
    """Single validated check specification from a trusted local-CI config."""

    name: str
    argv: tuple[str, ...]
    required: bool = True
    timeout_seconds: int = 600
    cwd_rel: str | None = None
    use_venv: bool = False


@dataclass(frozen=True)
class TrustedConfig:
    """Loaded, validated, and trust-anchored local-CI configuration."""

    checks: tuple[CheckSpec, ...]
    sha256: str
    source: str  # "operator-config" | "origin-default" | "explicit-trust-override"
    python_min_version: str = DEFAULT_PYTHON_MIN
    venv_mode: str = "fresh"
    env_allowlist: tuple[str, ...] = ()
    linux_container: _lcc.LinuxContainerSpec | None = None


@dataclass(frozen=True)
class VerificationResult:
    """Outcome of :func:`verify_local_ci`."""

    ok: bool
    reasons: tuple[str, ...] = field(default_factory=tuple)
    receipt_path: Path | None = None
    receipt: dict[str, Any] | None = None


# ---------------------------------------------------------------------------
# Helpers: hardened git, OPSEC redaction, repo-id, Python resolution
# ---------------------------------------------------------------------------

def _clean_git_env() -> dict[str, str]:
    """Hardened git environment blocking system/global config filters and hooks."""
    return git_exec.scrubbed_env() | {"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null"}


def _git(cwd: Path | None, *args: str, text: bool = True, timeout: float = 120.0) -> subprocess.CompletedProcess:
    return git_exec.run_git(cwd, *args, hardened=True, env=_clean_git_env(),
                            timeout=timeout, text=text, devnull_stdin=True)


def redact_home_paths(text: str, real_home: Path | None = None) -> str:
    """Replace absolute user-home prefixes with ``~`` (OPSEC)."""
    out = text
    if real_home is not None:
        home_str = str(real_home)
        if home_str and home_str != "/":
            out = out.replace(home_str, "~")
    return _HOME_PATH_RE.sub("~", out)


def _utc_now_str() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_utc(ts: str) -> _dt.datetime:
    if not isinstance(ts, str) or not _ISO_UTC_RE.fullmatch(ts):
        raise ValueError(f"invalid UTC timestamp: {ts!r}")
    return _dt.datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=_dt.timezone.utc)


def _slugify(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", name).strip("-.")
    return (cleaned or "repo")[:48]


def _canonical_remote_url(url: str) -> str:
    u = url.strip()
    if u.endswith("/"):
        u = u.rstrip("/")
    if u.endswith(".git"):
        u = u[:-4]
    if "://" in u:
        scheme, rest = u.split("://", 1)
        host, _, path = rest.partition("/")
        return f"{scheme.lower()}://{host.lower()}/{path}"
    if ":" in u and not u.startswith("/"):
        host, _, path = u.partition(":")
        return f"{host.lower()}:{path}"
    return u


def resolve_git_common_dir(project_dir: Path) -> Path:
    """Return the resolved ``--git-common-dir`` for *project_dir* (worktree-safe)."""
    cp = _git(project_dir, "rev-parse", "--path-format=absolute", "--git-common-dir")
    if cp.returncode != 0 or not cp.stdout.strip():
        raise LocalCIError(f"not a git repository: {project_dir}")
    return Path(cp.stdout.strip()).resolve()


def derive_repo_id(project_dir: Path) -> str:
    """Derive a deterministic, worktree-invariant ``<repo-id>`` shared across all worktrees."""
    common_dir = resolve_git_common_dir(project_dir)
    remote = _git(project_dir, "remote", "get-url", "origin")
    if remote.returncode == 0 and remote.stdout.strip():
        canon = _canonical_remote_url(remote.stdout.strip())
        tail = canon.rsplit("/", 1)[-1].rsplit(":", 1)[-1]
        digest = hashlib.sha256(canon.encode("utf-8")).hexdigest()[:12]
        return f"{_slugify(tail)}-{digest}"
    base_name = common_dir.parent.name if common_dir.name == ".git" else common_dir.name
    digest = hashlib.sha256(str(common_dir).encode("utf-8")).hexdigest()[:12]
    return f"{_slugify(base_name)}-{digest}"


def resolve_commit_and_tree(project_dir: Path, ref: str = "HEAD") -> tuple[str, str]:
    """Resolve *ref* to ``(commit_sha, tree_sha)``."""
    cp = _git(project_dir, "rev-parse", "--verify", f"{ref}^{{commit}}")
    if cp.returncode != 0:
        raise LocalCIError(f"cannot resolve git ref {ref!r}: {cp.stderr.strip()}")
    commit_sha = cp.stdout.strip()
    tp = _git(project_dir, "rev-parse", "--verify", f"{commit_sha}^{{tree}}")
    if tp.returncode != 0:
        raise LocalCIError(f"cannot resolve tree for {commit_sha}: {tp.stderr.strip()}")
    tree_sha = tp.stdout.strip()
    if not _SHA40_RE.fullmatch(commit_sha) or not _SHA40_RE.fullmatch(tree_sha):
        raise LocalCIError(f"unexpected git SHA output for {ref!r}")
    return commit_sha, tree_sha


def is_working_tree_clean(project_dir: Path) -> bool:
    """Return True iff *project_dir* has no staged, unstaged, or untracked changes."""
    cp = _git(project_dir, "status", "--porcelain=v1", "--untracked-files=normal")
    if cp.returncode != 0:
        raise LocalCIError(f"git status failed: {cp.stderr.strip()}")
    return cp.stdout.strip() == ""


def _parse_py_min(spec: str) -> tuple[int, int]:
    if not _PY_MIN_RE.fullmatch(spec):
        raise LocalCIError(f"invalid python_min_version {spec!r} (expected 3.11+)")
    major, minor = spec.split(".")
    return int(major), int(minor)


def resolve_python_interpreter(explicit: str | None, min_version: str = DEFAULT_PYTHON_MIN) -> tuple[str, str]:
    """Resolve a Python interpreter meeting *min_version* (default 3.11); return ``(path, version_str)``."""
    min_tuple = _parse_py_min(min_version)
    candidate = explicit or sys.executable
    if not candidate:
        raise LocalCIError("no Python interpreter available; pass --python <path-to-python3.11+>")
    try:
        cp = subprocess.run(
            [candidate, "-c", "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}')"],
            capture_output=True, text=True, timeout=15, check=False, stdin=subprocess.DEVNULL,
        )
    except OSError as exc:
        raise LocalCIError(f"cannot execute Python interpreter {candidate!r}: {exc}") from exc
    if cp.returncode != 0:
        raise LocalCIError(f"Python version probe failed for {candidate!r}: {cp.stderr.strip()}")
    ver_str = cp.stdout.strip()
    parts = ver_str.split(".")
    if len(parts) < 2 or not parts[0].isdigit() or not parts[1].isdigit():
        raise LocalCIError(f"unparseable Python version {ver_str!r} from {candidate!r}")
    ver_tuple = (int(parts[0]), int(parts[1]))
    if ver_tuple < min_tuple:
        raise LocalCIError(
            f"Python {ver_str} at {candidate!r} is below required >= {min_version}; pass --python <path>"
        )
    return str(Path(candidate).resolve()), ver_str


# ---------------------------------------------------------------------------
# Config validation & C-4 trust anchoring
# ---------------------------------------------------------------------------

def _validate_config_dict(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise LocalCIError("local-CI config must be a JSON object")
    allowed_top = {"schema_version", "python_min_version", "venv_mode", "env_allowlist", "checks", "linux_container"}
    extra = set(raw) - allowed_top
    if extra:
        raise LocalCIError(f"local-CI config has unknown keys: {sorted(extra)}")
    if raw.get("schema_version") != SCHEMA_VERSION:
        raise LocalCIError(f"local-CI config schema_version must be {SCHEMA_VERSION}")
    py_min = raw.get("python_min_version", DEFAULT_PYTHON_MIN)
    if not isinstance(py_min, str) or not _PY_MIN_RE.fullmatch(py_min):
        raise LocalCIError(f"invalid python_min_version: {py_min!r}")
    venv_mode = raw.get("venv_mode", "fresh")
    if venv_mode not in VALID_VENV_MODES:
        raise LocalCIError(f"venv_mode must be one of {VALID_VENV_MODES}, got {venv_mode!r}")
    env_allow = raw.get("env_allowlist", [])
    if not isinstance(env_allow, list) or len(env_allow) > 32:
        raise LocalCIError("env_allowlist must be a list of at most 32 variable names")
    for var in env_allow:
        if not isinstance(var, str) or not _ENV_KEY_RE.fullmatch(var):
            raise LocalCIError(f"invalid env_allowlist variable name: {var!r}")
        if var in _FORBIDDEN_ENV_EXACT or any(pat in var for pat in _FORBIDDEN_ENV_PATTERNS):
            raise LocalCIError(f"env_allowlist forbids secret/isolation variable: {var!r}")
    checks = raw.get("checks")
    if not isinstance(checks, list) or not (1 <= len(checks) <= 50):
        raise LocalCIError("checks must be a non-empty list of 1..50 check objects")
    seen_names: set[str] = set()
    allowed_chk = {"name", "argv", "required", "timeout_seconds", "cwd_rel", "use_venv"}
    for idx, chk in enumerate(checks):
        if not isinstance(chk, dict):
            raise LocalCIError(f"checks[{idx}] must be an object")
        c_extra = set(chk) - allowed_chk
        if c_extra:
            raise LocalCIError(f"checks[{idx}] has unknown keys: {sorted(c_extra)}")
        name = chk.get("name")
        if not isinstance(name, str) or not _CHECK_NAME_RE.fullmatch(name):
            raise LocalCIError(f"checks[{idx}].name is invalid: {name!r}")
        if name in seen_names:
            raise LocalCIError(f"duplicate check name: {name!r}")
        seen_names.add(name)
        argv = chk.get("argv")
        if not isinstance(argv, list) or not (1 <= len(argv) <= 64) or not all(
            isinstance(a, str) and 1 <= len(a) <= 512 for a in argv
        ):
            raise LocalCIError(f"checks[{idx}].argv must be a non-empty list of non-empty strings (no shell string)")
        req = chk.get("required", True)
        if not isinstance(req, bool):
            raise LocalCIError(f"checks[{idx}].required must be boolean")
        timeout_s = chk.get("timeout_seconds", 600)
        if isinstance(timeout_s, bool) or not isinstance(timeout_s, int) or not (1 <= timeout_s <= 7200):
            raise LocalCIError(f"checks[{idx}].timeout_seconds must be an int in 1..7200")
        cwd_rel = chk.get("cwd_rel")
        if cwd_rel is not None and (not isinstance(cwd_rel, str) or not _CWD_REL_RE.fullmatch(cwd_rel)):
            raise LocalCIError(f"checks[{idx}].cwd_rel must be a safe repo-relative path: {cwd_rel!r}")
        use_venv = chk.get("use_venv", False)
        if not isinstance(use_venv, bool):
            raise LocalCIError(f"checks[{idx}].use_venv must be boolean")
    _lcc.validate_linux_container_block(raw.get("linux_container"), LocalCIError)
    return raw


def _build_trusted_config(raw_bytes: bytes, source: str) -> TrustedConfig:
    try:
        parsed = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise LocalCIError(f"invalid JSON in local-CI config: {exc}") from exc
    data = _validate_config_dict(parsed)
    specs = tuple(
        CheckSpec(
            name=c["name"],
            argv=tuple(c["argv"]),
            required=c.get("required", True),
            timeout_seconds=c.get("timeout_seconds", 600),
            cwd_rel=c.get("cwd_rel"),
            use_venv=c.get("use_venv", False),
        )
        for c in data["checks"]
    )
    return TrustedConfig(
        checks=specs,
        sha256=hashlib.sha256(raw_bytes).hexdigest(),
        source=source,
        python_min_version=data.get("python_min_version", DEFAULT_PYTHON_MIN),
        venv_mode=data.get("venv_mode", "fresh"),
        env_allowlist=tuple(data.get("env_allowlist", ())),
        linux_container=_lcc.validate_linux_container_block(data.get("linux_container"), LocalCIError),
    )


def _resolve_origin_default_ref(project_dir: Path) -> str | None:
    sym = _git(project_dir, "symbolic-ref", "--quiet", "refs/remotes/origin/HEAD")
    if sym.returncode == 0 and sym.stdout.strip():
        return sym.stdout.strip()
    for fallback in ("refs/remotes/origin/main", "refs/remotes/origin/master"):
        chk = _git(project_dir, "rev-parse", "--verify", "--quiet", fallback)
        if chk.returncode == 0 and chk.stdout.strip():
            return fallback
    return None


def _read_git_blob(project_dir: Path, ref: str, rel_path: str) -> bytes | None:
    cp = _git(project_dir, "show", f"{ref}:{rel_path}", text=False)
    if cp.returncode != 0:
        return None
    return cp.stdout


def operator_config_path(repo_id: str, real_home: Path | None = None) -> Path:
    home = real_home if real_home is not None else Path.home()
    return home / ".config" / "agentteams" / "local-ci" / f"{repo_id}.json"


def receipt_file_path(repo_id: str, commit_sha: str, receipt_dir: Path | None = None,
                      real_home: Path | None = None) -> Path:
    if receipt_dir is not None:
        return receipt_dir / repo_id / f"{commit_sha}.json"
    home = real_home if real_home is not None else Path.home()
    return home / ".local" / "state" / "agentteams" / "local-ci" / repo_id / f"{commit_sha}.json"


def active_run_file_path(repo_id: str, pid: int, receipt_dir: Path | None = None,
                         real_home: Path | None = None) -> Path:
    base = receipt_dir if receipt_dir is not None else (
        (real_home if real_home is not None else Path.home()) / ".local" / "state" / "agentteams" / "local-ci"
    )
    return base / repo_id / "active" / f"{pid}.json"


def _write_active_state(
    active_path: Path,
    *,
    repo_id: str,
    commit_sha: str,
    started_at_utc: str,
    current_check: str,
    checks_total: int,
    completed: list[dict[str, Any]],
    pending_names: list[str],
) -> None:
    checks_view = [
        {"name": c["name"], "status": c["status"], "duration_s": c["duration_s"], "exit_code": c["exit_code"]}
        for c in completed
    ]
    if current_check:
        checks_view.append({"name": current_check, "status": "running", "duration_s": None, "exit_code": None})
    for name in pending_names:
        checks_view.append({"name": name, "status": "pending", "duration_s": None, "exit_code": None})
    _atomic_write_json(active_path, {
        "schema_version": SCHEMA_VERSION,
        "pid": os.getpid(),
        "repo_id": repo_id,
        "commit_sha": commit_sha,
        "started_at_utc": started_at_utc,
        "updated_at_utc": _utc_now_str(),
        "current_check": current_check,
        "checks_total": checks_total,
        "checks_completed": len(completed),
        "checks": checks_view,
    })


def load_trusted_config(
    project_dir: Path,
    repo_id: str,
    commit_sha: str,
    *,
    explicit_config: Path | None = None,
    trust_config_sha256: str | None = None,
    real_home: Path | None = None,
) -> TrustedConfig:
    """Resolve and verify local-CI config under C-4 trust anchoring.

    Trust order:
    1. Operator-owned ``~/.config/agentteams/local-ci/<repo-id>.json`` (or ``--config`` pointing inside
       ``~/.config/agentteams/local-ci/``).
    2. Repo-tracked ``.agentteams/local-ci.json`` matching ``origin/<default>`` bytes exactly.
    3. Explicit ``--trust-config <64-hex-sha256>`` matching the candidate config bytes exactly.
    """
    if trust_config_sha256 is not None:
        trust_config_sha256 = trust_config_sha256.strip().lower()
        if not _SHA64_RE.fullmatch(trust_config_sha256):
            raise LocalCIError("--trust-config must be a 64-character lowercase hex SHA-256 digest")

    home = real_home if real_home is not None else Path.home()
    op_dir = (home / ".config" / "agentteams" / "local-ci").resolve()

    if explicit_config is not None:
        cfg_path = explicit_config.resolve()
        if not cfg_path.is_file():
            raise LocalCIError(f"config file not found: {explicit_config}")
        raw_bytes = cfg_path.read_bytes()
        digest = hashlib.sha256(raw_bytes).hexdigest()
        if cfg_path.is_relative_to(op_dir):
            return _build_trusted_config(raw_bytes, "operator-config")
        if trust_config_sha256 is not None:
            if digest != trust_config_sha256:
                raise LocalCIError(f"--trust-config digest mismatch: got {digest}, expected {trust_config_sha256}")
            return _build_trusted_config(raw_bytes, "explicit-trust-override")
        origin_ref = _resolve_origin_default_ref(project_dir)
        baseline = _read_git_blob(project_dir, origin_ref, REPO_CONFIG_REL) if origin_ref else None
        if baseline is not None and hashlib.sha256(baseline).hexdigest() == digest:
            return _build_trusted_config(raw_bytes, "origin-default")
        raise LocalCIError(
            f"refusing untrusted config {explicit_config} (sha256={digest}): not under operator config dir and does "
            f"not match origin/<default>. Pass --trust-config {digest} or place it at {operator_config_path(repo_id, home)}"
        )

    op_cfg = operator_config_path(repo_id, home)
    if op_cfg.is_file():
        return _build_trusted_config(op_cfg.read_bytes(), "operator-config")

    candidate = _read_git_blob(project_dir, commit_sha, REPO_CONFIG_REL)
    if candidate is None:
        raise LocalCIError(
            f"no local-CI config found at {op_cfg} or {REPO_CONFIG_REL} in commit {commit_sha[:12]}"
        )
    digest = hashlib.sha256(candidate).hexdigest()
    if trust_config_sha256 is not None:
        if digest != trust_config_sha256:
            raise LocalCIError(f"--trust-config digest mismatch: got {digest}, expected {trust_config_sha256}")
        return _build_trusted_config(candidate, "explicit-trust-override")

    origin_ref = _resolve_origin_default_ref(project_dir)
    if origin_ref is None:
        raise LocalCIError(
            f"cannot verify repo-tracked {REPO_CONFIG_REL} (sha256={digest}): no origin/<default> ref exists. "
            f"Use an operator config at {op_cfg} or pass --trust-config {digest}"
        )
    baseline = _read_git_blob(project_dir, origin_ref, REPO_CONFIG_REL)
    if baseline is None or hashlib.sha256(baseline).hexdigest() != digest:
        raise LocalCIError(
            f"refusing repo-tracked {REPO_CONFIG_REL} (sha256={digest}): differs from {origin_ref}. "
            f"Review the diff and pass --trust-config {digest} to authorize"
        )
    return _build_trusted_config(candidate, "origin-default")


# ---------------------------------------------------------------------------
# Clean-room runner
# ---------------------------------------------------------------------------

def _build_child_env(
    python_path: str,
    run_home: Path,
    run_tmp: Path,
    env_allowlist: tuple[str, ...],
    wheelhouse: Path | None,
    venv_mode: str = "fresh",
) -> dict[str, str]:
    py_dir = str(Path(python_path).parent)
    path_parts = [py_dir, "/usr/bin", "/bin"]
    if py_dir not in ("/usr/bin", "/bin") and "/opt/homebrew/bin" in py_dir:
        path_parts.insert(1, "/opt/homebrew/bin")
    env: dict[str, str] = {
        "PATH": os.pathsep.join(dict.fromkeys(path_parts)),
        "HOME": str(run_home),
        "TMPDIR": str(run_tmp),
        "LANG": "C.UTF-8",
        "LC_ALL": "C",
        "PYTHONNOUSERSITE": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "AGENTTEAMS_LOCAL_CI_VENV_MODE": venv_mode,
    }
    if venv_mode == "fresh":
        env["PIP_CACHE_DIR"] = str(run_tmp / "pip-cache")
    if wheelhouse is not None:
        env["PIP_FIND_LINKS"] = str(wheelhouse.resolve())
        env["PIP_NO_INDEX"] = "1"
        env["AGENTTEAMS_LOCAL_CI_WHEELHOUSE"] = str(wheelhouse.resolve())
    for key in env_allowlist:
        if key in env or key in _FORBIDDEN_ENV_EXACT or any(pat in key for pat in _FORBIDDEN_ENV_PATTERNS):
            continue
        val = os.environ.get(key)
        if val is not None:
            env[key] = val
    return env


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    atomicio.replace_no_follow(path, json.dumps(payload, indent=2, sort_keys=False) + "\n")


def _create_clean_venv(base_python: str, venv_dir: Path, env: dict[str, str]) -> str:
    cp = subprocess.run(
        [base_python, "-m", "venv", str(venv_dir)],
        capture_output=True, text=True, env=env, timeout=120, check=False, stdin=subprocess.DEVNULL,
    )
    if cp.returncode != 0:
        raise LocalCIError(f"failed to create clean-room venv: {cp.stderr.strip()}")
    vpy = venv_dir / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not vpy.is_file():
        raise LocalCIError(f"clean-room venv missing python binary at {vpy}")
    return str(vpy)


def run_local_ci(
    project_dir: Path,
    *,
    ref: str = "HEAD",
    explicit_config: Path | None = None,
    trust_config_sha256: str | None = None,
    explicit_python: str | None = None,
    wheelhouse: Path | None = None,
    venv_mode: str | None = None,
    allow_dirty: bool = False,
    linux_container: bool = False,
    require_linux_container: bool = False,
    receipt_dir: Path | None = None,
    real_home: Path | None = None,
) -> tuple[dict[str, Any], Path]:
    """Execute trusted local-CI checks inside a hardened detached clone and write a receipt."""
    project_dir = project_dir.resolve()
    home = real_home if real_home is not None else Path.home()
    common_dir = resolve_git_common_dir(project_dir)
    repo_id = derive_repo_id(project_dir)
    commit_sha, tree_sha = resolve_commit_and_tree(project_dir, ref)
    clean_tree = is_working_tree_clean(project_dir)
    if not clean_tree and not allow_dirty:
        raise LocalCIError(
            "working tree is dirty; commit or stash changes before running --local-ci "
            "(or pass --allow-dirty for an uncertifiable dry run)"
        )

    cfg = load_trusted_config(
        project_dir, repo_id, commit_sha,
        explicit_config=explicit_config,
        trust_config_sha256=trust_config_sha256,
        real_home=home,
    )
    effective_venv_mode = venv_mode or cfg.venv_mode
    if effective_venv_mode not in VALID_VENV_MODES:
        raise LocalCIError(f"invalid --venv-mode {effective_venv_mode!r}; expected one of {VALID_VENV_MODES}")
    if wheelhouse is not None and not wheelhouse.is_dir():
        raise LocalCIError(f"--wheelhouse directory does not exist: {wheelhouse}")
    run_container = linux_container or require_linux_container
    if require_linux_container and cfg.linux_container is None:
        raise LocalCIError("--require-linux-container set, but config has no 'linux_container' block")

    python_path, python_ver = resolve_python_interpreter(explicit_python, cfg.python_min_version)
    started_at = _utc_now_str()
    check_results: list[dict[str, Any]] = []
    overall_pass = True
    container_leg = "not_configured"
    active_path = active_run_file_path(repo_id, os.getpid(), receipt_dir=receipt_dir, real_home=home)
    container_pending = [f"container.{c.name}" for c in cfg.linux_container.checks] if (run_container and cfg.linux_container) else []
    total_checks = len(cfg.checks) + len(container_pending)

    sandbox_root = Path(tempfile.mkdtemp(prefix="agentteams-local-ci-"))
    try:
        _write_active_state(
            active_path, repo_id=repo_id, commit_sha=commit_sha, started_at_utc=started_at,
            current_check="setup-clean-clone", checks_total=total_checks, completed=[],
            pending_names=[c.name for c in cfg.checks] + container_pending,
        )
        clone_dir = sandbox_root / "repo"
        run_home = sandbox_root / "home"
        run_tmp = sandbox_root / "tmp"
        run_home.mkdir()
        run_tmp.mkdir()

        cl = _git(None, "clone", "--local", "--no-checkout", str(common_dir), str(clone_dir))
        if cl.returncode != 0:
            raise LocalCIError(f"clean-room git clone failed: {cl.stderr.strip()}")
        co = _git(clone_dir, "checkout", "--detach", commit_sha)
        if co.returncode != 0:
            raise LocalCIError(f"clean-room git checkout --detach {commit_sha} failed: {co.stderr.strip()}")

        child_env = _build_child_env(python_path, run_home, run_tmp, cfg.env_allowlist, wheelhouse, effective_venv_mode)
        venv_python: str | None = None
        if any(c.use_venv for c in cfg.checks):
            venv_python = _create_clean_venv(python_path, sandbox_root / "venv", child_env)

        clone_root_resolved = clone_dir.resolve()
        for idx, spec in enumerate(cfg.checks):
            _write_active_state(
                active_path, repo_id=repo_id, commit_sha=commit_sha, started_at_utc=started_at,
                current_check=spec.name, checks_total=total_checks, completed=check_results,
                pending_names=[c.name for c in cfg.checks[idx + 1:]] + container_pending,
            )
            chosen_py = venv_python if (spec.use_venv and venv_python) else python_path
            expanded_argv = [chosen_py if tok == "{python}" else tok for tok in spec.argv]
            cwd = (clone_dir / spec.cwd_rel) if spec.cwd_rel else clone_dir
            cwd_resolved = cwd.resolve()
            if not cwd_resolved.is_relative_to(clone_root_resolved) or not cwd_resolved.is_dir():
                raise LocalCIError(
                    f"check {spec.name!r} cwd_rel {spec.cwd_rel!r} escapes clean-room clone or is not a directory"
                )
            t0 = time.monotonic()
            try:
                proc = subprocess.run(
                    expanded_argv, cwd=str(cwd), env=child_env,
                    capture_output=True, text=False, timeout=spec.timeout_seconds,
                    check=False, stdin=subprocess.DEVNULL,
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
                combined = redact_home_paths(str(exc), home).encode("utf-8", errors="replace")
            elapsed = round(max(0.0, time.monotonic() - t0), 3)
            log_sha = hashlib.sha256(combined).hexdigest()
            status = "pass" if rc == 0 else "fail"
            if spec.required and status != "pass":
                overall_pass = False
            recorded_argv = [redact_home_paths(a, home) for a in expanded_argv]
            check_results.append({
                "name": spec.name,
                "argv": recorded_argv,
                "required": spec.required,
                "exit_code": rc,
                "status": status,
                "duration_s": elapsed,
                "log_sha256": log_sha,
                "skipped_reason": None,
            })

        # G7: Run explorer_sync --check automatically when docs_src/explorer-features.json is present.
        manifest_file = clone_dir / "docs_src" / "explorer-features.json"
        if manifest_file.is_file() and not any(c["name"] == "explorer-feature-sync" for c in check_results):
            exp_argv = [python_path, "-m", "agentteams.explorer_sync", "--check", "--project", "."]
            t0 = time.monotonic()
            if (clone_dir / "agentteams" / "__init__.py").is_file():
                try:
                    proc = subprocess.run(
                        exp_argv, cwd=str(clone_dir), env=child_env,
                        capture_output=True, text=False, timeout=120,
                        check=False, stdin=subprocess.DEVNULL,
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
                    combined = redact_home_paths(str(exc), home).encode("utf-8", errors="replace")
            else:
                from agentteams import explorer_sync

                rep = explorer_sync.check_explorer_feature_sync(clone_dir)
                rc = 0 if rep.ok else 1
                combined = explorer_sync.format_explorer_report(rep).encode("utf-8", errors="replace")
            if rc != 0:
                overall_pass = False
            check_results.append({
                "name": "explorer-feature-sync",
                "argv": [redact_home_paths(a, home) for a in exp_argv],
                "required": True,
                "exit_code": rc,
                "status": "pass" if rc == 0 else "fail",
                "duration_s": round(max(0.0, time.monotonic() - t0), 3),
                "log_sha256": hashlib.sha256(combined).hexdigest(),
                "skipped_reason": None,
            })

        if run_container and cfg.linux_container is not None:
            _write_active_state(
                active_path, repo_id=repo_id, commit_sha=commit_sha, started_at_utc=started_at,
                current_check=f"container.{cfg.linux_container.checks[0].name}",
                checks_total=total_checks, completed=check_results,
                pending_names=[f"container.{c.name}" for c in cfg.linux_container.checks[1:]],
            )
            scratch_dir = sandbox_root / "container-scratch"
            scratch_dir.mkdir()
            container_leg, c_results, c_ok = _lcc.run_linux_container_leg(
                cfg.linux_container, clone_dir, scratch_dir, home,
                require_runtime=require_linux_container,
                redact_fn=redact_home_paths,
                err_cls=LocalCIError,
            )
            check_results.extend(c_results)
            if not c_ok:
                overall_pass = False
    finally:
        with contextlib.suppress(OSError):
            active_path.unlink()
        shutil.rmtree(sandbox_root, ignore_errors=True)

    finished_at = _utc_now_str()
    receipt: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "trust_level": TRUST_LEVEL,
        "repo_id": repo_id,
        "commit_sha": commit_sha,
        "tree_sha": tree_sha,
        "config_sha256": cfg.sha256,
        "config_source": cfg.source,
        "clean_tree": clean_tree,
        "environment_mode": ENVIRONMENT_MODE,
        "host_os": platform.system().lower(),
        "host_arch": platform.machine().lower(),
        "python_version": python_ver,
        "started_at_utc": started_at,
        "finished_at_utc": finished_at,
        "overall_status": "pass" if overall_pass else "fail",
        "container_leg": container_leg,
        "checks": check_results,
    }
    rpath = receipt_file_path(repo_id, commit_sha, receipt_dir=receipt_dir, real_home=home)
    _atomic_write_json(rpath, receipt)
    return receipt, rpath


# ---------------------------------------------------------------------------
# Receipt verifier
# ---------------------------------------------------------------------------

def verify_local_ci(
    project_dir: Path,
    *,
    ref: str = "HEAD",
    explicit_config: Path | None = None,
    trust_config_sha256: str | None = None,
    max_age_hours: float | None = None,
    receipt_dir: Path | None = None,
    real_home: Path | None = None,
) -> VerificationResult:
    """Verify that a fresh, clean-tree, trusted-config passing receipt exists for *ref*."""
    project_dir = project_dir.resolve()
    home = real_home if real_home is not None else Path.home()
    reasons: list[str] = []

    try:
        repo_id = derive_repo_id(project_dir)
        commit_sha, tree_sha = resolve_commit_and_tree(project_dir, ref)
        cfg = load_trusted_config(
            project_dir, repo_id, commit_sha,
            explicit_config=explicit_config,
            trust_config_sha256=trust_config_sha256,
            real_home=home,
        )
    except LocalCIError as exc:
        return VerificationResult(ok=False, reasons=(str(exc),))

    rpath = receipt_file_path(repo_id, commit_sha, receipt_dir=receipt_dir, real_home=home)
    if not rpath.is_file():
        return VerificationResult(
            ok=False,
            reasons=(f"no local-CI receipt found for commit {commit_sha[:12]}",),
            receipt_path=rpath,
        )
    try:
        receipt = json.loads(rpath.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return VerificationResult(ok=False, reasons=(f"unreadable receipt: {exc}",), receipt_path=rpath)
    if not isinstance(receipt, dict):
        return VerificationResult(ok=False, reasons=("receipt root is not a JSON object",), receipt_path=rpath)

    if receipt.get("schema_version") != SCHEMA_VERSION:
        reasons.append(f"unexpected schema_version: {receipt.get('schema_version')!r}")
    if receipt.get("trust_level") != TRUST_LEVEL:
        reasons.append(f"unexpected trust_level: {receipt.get('trust_level')!r}")
    if receipt.get("repo_id") != repo_id:
        reasons.append(f"repo_id mismatch: {receipt.get('repo_id')!r} != {repo_id!r}")
    if receipt.get("commit_sha") != commit_sha:
        reasons.append("commit_sha mismatch")
    if receipt.get("tree_sha") != tree_sha:
        reasons.append("tree_sha mismatch")
    if receipt.get("config_sha256") != cfg.sha256:
        reasons.append("config_sha256 does not match trusted config baseline")
    if receipt.get("config_source") not in VALID_CONFIG_SOURCES:
        reasons.append(f"invalid config_source: {receipt.get('config_source')!r}")
    if receipt.get("clean_tree") is not True:
        reasons.append("receipt was not recorded from a clean working tree (clean_tree != true)")
    if receipt.get("environment_mode") != ENVIRONMENT_MODE:
        reasons.append(f"unexpected environment_mode: {receipt.get('environment_mode')!r}")
    if receipt.get("overall_status") != "pass":
        reasons.append(f"overall_status is {receipt.get('overall_status')!r}, expected 'pass'")
    c_leg = receipt.get("container_leg")
    if c_leg is not None:
        if c_leg not in _lcc.VALID_CONTAINER_LEG_STATES:
            reasons.append(f"unexpected container_leg: {c_leg!r}")
        elif c_leg == "failed":
            reasons.append("container_leg is 'failed'")

    checks = receipt.get("checks")
    if not isinstance(checks, list):
        reasons.append("receipt checks field is missing or not a list")
    else:
        by_name = {c.get("name"): c for c in checks if isinstance(c, dict) and isinstance(c.get("name"), str)}
        for spec in cfg.checks:
            if not spec.required:
                continue
            rec = by_name.get(spec.name)
            if rec is None:
                reasons.append(f"required check missing from receipt: {spec.name}")
            elif rec.get("status") != "pass" or rec.get("exit_code") != 0:
                reasons.append(f"required check did not pass: {spec.name} (status={rec.get('status')!r}, rc={rec.get('exit_code')!r})")

    if max_age_hours is not None:
        if max_age_hours <= 0:
            reasons.append("--max-age-hours must be positive")
        else:
            try:
                finished = _parse_utc(receipt.get("finished_at_utc", ""))
                age_s = (_dt.datetime.now(_dt.timezone.utc) - finished).total_seconds()
                if age_s < -300:
                    reasons.append("receipt finished_at_utc is in the future")
                elif age_s > max_age_hours * 3600.0:
                    reasons.append(f"receipt expired ({age_s / 3600.0:.2f}h old > {max_age_hours}h)")
            except ValueError as exc:
                reasons.append(str(exc))

    return VerificationResult(ok=len(reasons) == 0, reasons=tuple(reasons), receipt_path=rpath, receipt=receipt)
