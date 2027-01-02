"""_coord_mode2b.py — D3B framework-agnostic Mode 2B OS-sandboxed feature-branch worker.

Confinement is enforced by the OS kernel (``_sandbox_profiles`` Seatbelt SBPL on macOS / ``bwrap`` on Linux;
fail-closed if unavailable), making Mode 2B work across ALL allowlisted agentic providers
(``auto``, ``claude``, ``codex``, ``goose``, ``grok``, ``copilot``, ``wasm``):

- **Write Boundary:** Writes permitted ONLY inside a freshly created repo-local feature-branch worktree
  (``<team_root>/.agentteams/worktrees/coord-<msg_id>`` on branch ``coord/<msg_id>`` — NEVER ``main`` or
  ``release/*``) plus ephemeral ``$TMPDIR``.
- **Total OS Deny:** Denies reads/writes to ``~/.config/agentteams/keys/**``, ``~/.agentteams/bus/**``,
  ``~/.ssh/**``, ``~/.aws/**``, ``~/.gnupg/**``, sibling repos, and trust roots.
- **Post-Run Trust-Root Diff Verification:** Refuses and discards any trust-root mutation before reporting.
- **D3C Guards:** Respects ``resolve_receiver_policy()`` including independent ``false``/``false`` kill
  switches and the automatic ``write_policy == "orchestrator-only"`` refusal guard.
"""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from agentteams import _coord_router, _coord_worker_sandbox
from agentteams._coord_threads import _SAFE_KEY_RE
from agentteams._sandbox_profiles import ConfinementError, bwrap_argv, seatbelt_profile

_LOG = logging.getLogger(__name__)

#: Allowlisted framework-agnostic providers for Mode 2B workers.
WORKER_PROVIDERS: tuple[str, ...] = ("auto", "claude", "codex", "goose", "grok", "copilot", "wasm")

#: Trust-root paths that Mode 2B workers may NEVER mutate (enforced both by OS sandbox and post-run diff check).
MODE2B_TRUST_ROOT_FILES: tuple[str, ...] = (
    "authorized-managers.txt",
    "management-authority.json",
    "security-decisions.log.csv",
    "enforcement-integrity.json",
    "management-directives.log.csv",
    "AGENTS.md",
    "CLAUDE.md",
    "copilot-instructions.md",
)
MODE2B_TRUST_ROOT_PREFIXES: tuple[str, ...] = (
    ".github/workflows/",
    ".claude/hooks/",
    ".github/hooks/",
    "references/enforcement-integrity.json",
)

__all__ = [
    "MODE2B_TRUST_ROOT_FILES",
    "MODE2B_TRUST_ROOT_PREFIXES",
    "WORKER_PROVIDERS",
    "build_mode2b_sandbox_argv",
    "is_trust_root_path",
    "resolve_mode2b_provider",
    "resolve_mode2b_readonly_provider",
    "verify_mode2b_trust_root_diff",
]


def is_trust_root_path(rel_path: str) -> bool:
    """Return True if *rel_path* (repo-relative POSIX path) touches a protected trust root."""
    norm = rel_path.replace("\\", "/")
    while norm.startswith("./"):
        norm = norm[2:]
    norm = norm.lstrip("/")
    name = Path(norm).name
    if name in MODE2B_TRUST_ROOT_FILES:
        return True
    return any(norm.startswith(prefix) for prefix in MODE2B_TRUST_ROOT_PREFIXES)


def resolve_mode2b_provider(
    provider: str,
    *,
    prompt: str,
    extra_bin_dirs: tuple[str, ...] = _coord_worker_sandbox.EXTRA_BIN_DIRS,
) -> tuple[str, list[str]] | None:
    """Resolve an allowlisted Mode 2B provider CLI command (refuses arbitrary executables)."""
    clean = str(provider or "").strip().lower()
    if clean not in WORKER_PROVIDERS:
        raise ValueError(f"Mode 2B worker provider must be one of {', '.join(WORKER_PROVIDERS)}, got {provider!r}")

    search_path = os.pathsep.join(_coord_worker_sandbox._search_dirs(extra_bin_dirs))

    def _for_name(name: str) -> list[str] | None:
        if name == "claude":
            exe = shutil.which("claude", path=search_path)
            return [exe, "-p", "--setting-sources", "", "--strict-mcp-config", "--permission-mode", "dontAsk", "--no-session-persistence", "--", prompt] if exe else None
        if name == "codex":
            exe = shutil.which("codex", path=search_path)
            return [exe, "exec", "--sandbox", "workspace-write", "-c", "mcp_servers={}", prompt] if exe else None
        if name == "goose":
            exe = shutil.which("goose", path=search_path)
            return [exe, "run", "--text", prompt] if exe else None
        if name == "grok":
            exe = shutil.which("grok", path=search_path)
            return [exe, "-p", prompt] if exe else None
        if name == "copilot":
            exe = shutil.which("copilot", path=search_path)
            return [exe, "-p", prompt] if exe else None
        if name == "wasm":
            exe = shutil.which("agentteams", path=search_path)
            return [exe, "--run-wasm-agent", "primary-producer", "--wasm-task", prompt] if exe else None
        return None

    if clean == "auto":
        for cand in ("claude", "codex", "goose", "grok", "copilot", "wasm"):
            argv = _for_name(cand)
            if argv is not None:
                return (cand, argv)
        return None

    argv = _for_name(clean)
    return (clean, argv) if argv is not None else None


def resolve_mode2b_readonly_provider(
    provider: str,
    *,
    prompt: str,
    extra_bin_dirs: tuple[str, ...] = _coord_worker_sandbox.EXTRA_BIN_DIRS,
) -> tuple[str, list[str]] | None:
    """Resolve a headless read-only/proposal runner for ``orchestrator-only`` or non-directive Mode 2B tasks.

    Delegates ``auto``/``claude``/``codex`` to :func:`_coord_worker_sandbox.resolve_hardened_runner`
    (read-only tool/sandbox flags) and falls back to :func:`resolve_mode2b_provider` for other
    allowlisted providers (always wrapped in read-only OS sandbox ``write_roots=()`` by caller).
    """
    clean = str(provider or "").strip().lower()
    if clean not in WORKER_PROVIDERS:
        raise ValueError(f"Mode 2B worker provider must be one of {', '.join(WORKER_PROVIDERS)}, got {provider!r}")
    if clean in ("auto", "claude", "codex"):
        return _coord_worker_sandbox.resolve_hardened_runner(
            clean, prompt=prompt, extra_bin_dirs=extra_bin_dirs,
        )
    return resolve_mode2b_provider(clean, prompt=prompt, extra_bin_dirs=extra_bin_dirs)


def build_mode2b_sandbox_argv(
    inner_argv: list[str],
    *,
    workspace_root: Path,
    worktree_dir: Path,
    tmp_dir: Path,
    bus_dir: Path | None = None,
    keyring_dir: Path | None = None,
    deny_network: bool = True,
    allow_loopback_port: int | None = None,
    platform_override: str | None = None,
) -> list[str]:
    """Wrap *inner_argv* in OS-kernel confinement allowing writes ONLY inside *worktree_dir* and *tmp_dir*.

    Denies reads/writes to ``~/.config/agentteams/keys/**``, ``~/.agentteams/bus/**``, host credential
    stores, sibling repositories, and protected trust roots. Fails closed if no OS sandbox is available.
    """
    if not inner_argv or not inner_argv[0]:
        raise ValueError("inner_argv must be non-empty")

    real_ws = workspace_root.resolve()
    real_wt = worktree_dir.resolve()
    if not real_wt.is_relative_to(real_ws):
        raise ConfinementError(f"Mode 2B worktree {worktree_dir} must live inside {workspace_root}")
    rel_wt = real_wt.relative_to(real_ws).as_posix()

    plat = (platform_override or sys.platform).lower()
    exe_path = Path(inner_argv[0])
    key_dir, deny_reads = _coord_worker_sandbox.collect_worker_deny_reads(
        real_ws, bus_dir=bus_dir, keyring_dir=keyring_dir, exclude_paths=(tmp_dir, exe_path.parent)
    )
    protected_rel = (
        ".github/workflows",
        ".claude/hooks",
        ".github/hooks",
        "references/enforcement-integrity.json",
        "AGENTS.md",
        "CLAUDE.md",
    )

    if plat == "darwin":
        sandbox_exec = shutil.which("sandbox-exec") or (
            "/usr/bin/sandbox-exec" if os.path.isfile("/usr/bin/sandbox-exec") else None
        )
        if not sandbox_exec:
            raise ConfinementError("macOS sandbox-exec is unavailable; refusing unconfined Mode 2B worker")
        home = Path.home()
        exec_paths = [
            p for p in (
                *_coord_worker_sandbox._DEFAULT_EXEC_ROOTS,
                str(Path(sys.executable).resolve().parent),
                str(home / ".local"), str(home / ".nvm"), str(home / ".volta"),
            )
            if os.path.exists(p)
        ]
        exe_parent = str(exe_path.resolve().parent)
        if exe_parent not in exec_paths and os.path.exists(exe_parent):
            exec_paths.append(exe_parent)
        profile = seatbelt_profile(
            root=real_ws,
            exec_paths=exec_paths,
            write_roots=(rel_wt,),
            tmp_dir=tmp_dir,
            exec_literals=(inner_argv[0],),
            protected_rel=protected_rel,
            key_dir=key_dir,
            dev_writes=_coord_worker_sandbox._DEV_WRITES,
            deny_reads=deny_reads,
            deny_network=deny_network,
            allow_loopback_port=allow_loopback_port,
        )
        return [sandbox_exec, "-p", profile, "--", *inner_argv]

    if plat.startswith("linux"):
        if not shutil.which("bwrap"):
            raise ConfinementError("Linux bwrap is unavailable; refusing unconfined Mode 2B worker")
        prefix = bwrap_argv(
            root=real_ws,
            write_roots=(rel_wt,),
            tmp_dir=tmp_dir,
            cwd=real_wt,
            protected_rel=protected_rel,
            key_dir=key_dir,
            deny_reads=deny_reads,
            deny_network=deny_network,
        )
        return [*prefix, "--", *inner_argv]

    raise ConfinementError(f"unsupported platform {plat!r} for OS-sandboxed Mode 2B worker")


def verify_mode2b_trust_root_diff(worktree_dir: Path) -> tuple[bool, list[str]]:
    """Verify post-run git status in *worktree_dir* contains ZERO trust-root mutations."""
    res = subprocess.run(
        ["git", "-C", str(worktree_dir), "status", "--porcelain"],
        capture_output=True, text=True, check=False, timeout=15,
    )
    if res.returncode != 0:
        return False, ["git status failed in Mode 2B worktree"]
    violations: list[str] = []
    for line in res.stdout.splitlines():
        if len(line) < 4:
            continue
        rel = line[3:].strip().split(" -> ")[-1].strip('"')
        if is_trust_root_path(rel):
            violations.append(rel)
    return (len(violations) == 0), violations


def check_mode2b_eligibility(
    workspace_root: Path,
    envelope: dict[str, Any],
    *,
    team_roots: dict[str, Path],
    host_mode2b: bool = True,
    host_gui_handoff: bool = False,
    proposal_runner_adapter: bool = False,
    keyring_dir: Path | str | None = None,
    key: str | None = None,
    reading_team: str | None = None,
) -> dict[str, Any]:
    """Check D3C policy (incl. ``write_policy == 'orchestrator-only'`` guard) + Gate 1 auth for Mode 2B.

    Pass *reading_team* so that a directive for another team, or relayed by a non-manager, is refused.
    """
    policy = _coord_router.resolve_receiver_policy(
        workspace_root,
        host_mode2b=host_mode2b,
        host_gui_handoff=host_gui_handoff,
        proposal_runner_adapter=proposal_runner_adapter,
    )
    if not policy["mode2b_sandboxed_branch_worker"]:
        reason = (
            "write_policy=='orchestrator-only' refuses direct Mode 2B feature-branch writes"
            if policy["orchestrator_only_guarded"]
            else f"Mode 2B disabled by D3C policy (selected_mode={policy['selected_mode']})"
        )
        return {"eligible": False, "policy": policy, "reason": reason}

    msg_id = str(envelope.get("id") or "").strip()
    if not _SAFE_KEY_RE.fullmatch(msg_id):
        return {"eligible": False, "policy": policy, "reason": f"invalid msg_id {msg_id!r}"}

    g1 = _coord_router.verify_gate1_crypto_auth(
        envelope, team_roots=team_roots, workspace_root=workspace_root, keyring_dir=keyring_dir, key=key,
        reading_team=reading_team,
    )
    if not g1["authorized"] or g1["auth_kind"] != "management-directive":
        return {
            "eligible": False,
            "policy": policy,
            "reason": g1.get("reason") or "Mode 2B requires a verified operator-signed management collaboration directive",
        }
    return {"eligible": True, "policy": policy, "authority": g1, "msg_id": msg_id, "reason": ""}
