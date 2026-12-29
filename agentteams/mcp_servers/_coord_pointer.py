"""_coord_pointer.py — Shared fail-closed pointer verification & read-only session listing helpers (v1.7.9 R3/R4).

Provides:
- :func:`verify_and_read_pointer_bytes`: ``O_NOFOLLOW`` single-read pointer verifier with ``hmac.compare_digest``,
  canonical ``teams.json`` root containment, allowlisted handoff subdirectories, ``.git``/``.env*``/key-file
  denylist, NUL/UTF-8 check, ``64 KiB`` per-file / ``128 KiB`` total / ``4``-artifact caps, and Rule S-1 secret scan.
- :func:`_list_sessions_impl`: Read-only ``coord_list_sessions`` projection over canonical ``teams.json`` slugs
  emitting ``content_authority: "tier-6-inert"`` with zero host paths, ports, or CSRF tokens.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
import re
import stat
from pathlib import Path
from typing import Any

_LOG = logging.getLogger(__name__)

from agentteams import git_exec
from agentteams._coord_team_discovery import default_teams_file, load_team_roots_file
from agentteams.mcp_servers._stdio import ToolError

MAX_POINTER_PATH_CHARS = 400
MAX_POINTER_BYTES = 64 * 1024
MAX_POINTER_TOTAL_BYTES = 128 * 1024
MAX_POINTER_ARTIFACTS = 4

HANDOFF_POINTER_SUBDIRS: tuple[str, ...] = (
    "references/cross-orchestrator-requests/",
    "references/handoffs/",
)
ALLOWED_POINTER_SUBDIRS: tuple[str, ...] = (
    "references/cross-orchestrator-requests/",
    "references/handoffs/",
    "reports/",
    "plans/",
    "docs/",
    "fleet/runs/",
)
ALLOWED_POINTER_EXTENSIONS: tuple[str, ...] = (".md", ".csv", ".json", ".txt", ".bib")

_POINTER_DENY_SEGMENTS: frozenset[str] = frozenset({
    ".git",
    ".agentteams",
    "tmp",
    ".ssh",
    ".aws",
    ".gnupg",
    "keys",
})
_POINTER_DENY_EXTENSIONS: tuple[str, ...] = (
    ".pem",
    ".key",
    ".p12",
    ".pfx",
    ".jks",
)
_POINTER_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("private-key-pem", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")),
    ("aws-access-key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("github-token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9_]{20,}|github_pat_[A-Za-z0-9_]{20,})\b")),
    ("anthropic-key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{16,}\b")),
    ("openai-key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{24,}\b")),
    ("bearer-token", re.compile(r"\bBearer\s+[A-Za-z0-9._-]{24,}\b")),
)
_OPSEC_ABS_HOME_RE = re.compile(
    r"(?:(?<![A-Za-z0-9_])/(?:Users|home)/[A-Za-z0-9._-]+(?:/|\b)|[A-Za-z]:\\\\?Users\\\\?[A-Za-z0-9._-]+(?:\\\\?|\b))",
    re.IGNORECASE,
)
_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,120}$")
_HEX64_RE = re.compile(r"^[0-9a-f]{64}\Z")


def _is_denied_pointer_segment(rel_parts: tuple[str, ...]) -> bool:
    """Return True if any path segment touches ``.git``, ``.agentteams``, scratch temp dirs, ``.env*``, or secret/key material."""
    for seg in rel_parts:
        low = seg.lower()
        if low in _POINTER_DENY_SEGMENTS or low.startswith(".env"):
            return True
    if rel_parts:
        leaf = rel_parts[-1].lower()
        if (
            leaf.endswith(_POINTER_DENY_EXTENSIONS)
            or "priv.key" in leaf
            or ("signing" in leaf and leaf.endswith(".key"))
            or leaf.startswith((
                "secret.",
                "secrets.",
                ".secret",
                "credentials",
                ".credentials",
                "id_rsa",
                "id_dsa",
                "id_ecdsa",
                "id_ed25519",
                ".netrc",
                ".htpasswd",
            ))
        ):
            return True
    return False


def _match_allowed_subdir_suffix(rel_parts: tuple[str, ...]) -> tuple[Path | None, str]:
    """Find the repo-relative suffix matching ``ALLOWED_POINTER_SUBDIRS`` at any nesting depth."""
    for idx in range(len(rel_parts)):
        suffix = "/".join(rel_parts[idx:])
        for prefix in ALLOWED_POINTER_SUBDIRS:
            if suffix.startswith(prefix):
                return (Path(*rel_parts[:idx]) if idx > 0 else Path(".")), suffix
    return None, ""


def _read_regular_text_nofollow(path: Path, max_bytes: int = 4096) -> str | None:
    if path.is_symlink() or not path.is_file():
        return None
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(str(path), flags)
    except OSError:
        return None
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_size > max_bytes:
            return None
        raw = os.read(fd, max_bytes)
    finally:
        os.close(fd)
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _verify_linked_worktree_of_root(worktree_root: Path, registered_root_real: Path) -> bool:
    """Pure-filesystem ``O_NOFOLLOW`` proof that *worktree_root* is a linked worktree of *registered_root_real*."""
    git_file = worktree_root / ".git"
    if git_file.is_symlink() or not git_file.is_file():
        return False
    content = _read_regular_text_nofollow(git_file)
    if content is None:
        return False
    first_line = content.splitlines()[0].strip() if content.splitlines() else ""
    if not first_line.lower().startswith("gitdir:"):
        return False
    raw_gitdir = first_line.split(":", 1)[1].strip()
    if not raw_gitdir:
        return False
    wt_gitdir = Path(raw_gitdir)
    if not wt_gitdir.is_absolute():
        wt_gitdir = worktree_root / wt_gitdir
    try:
        wt_gitdir_real = Path(os.path.realpath(wt_gitdir))
    except OSError:
        return False
    worktrees_parent = registered_root_real / ".git" / "worktrees"
    if worktrees_parent.is_symlink() or not worktrees_parent.is_dir():
        return False
    if wt_gitdir_real.parent != worktrees_parent:
        return False
    if (worktrees_parent / wt_gitdir_real.name).is_symlink():
        return False
    back_ptr = _read_regular_text_nofollow(wt_gitdir_real / "gitdir")
    if back_ptr is None:
        return False
    back_target = Path(back_ptr.strip())
    if not back_target.is_absolute():
        back_target = wt_gitdir_real / back_target
    try:
        return os.path.realpath(back_target) == os.path.realpath(git_file)
    except OSError:
        return False


def _find_worktree_or_nested_git_root(
    candidate_abs: Path,
    *,
    registered_root_real: Path | None = None,
    stop_dir: Path,
) -> tuple[Path | None, str]:
    """Resolve effective repo/worktree root for *candidate_abs*, rejecting nested independent ``.git`` dirs."""
    stop_real = Path(os.path.realpath(stop_dir))
    cur = candidate_abs.parent
    while True:
        cur_real = Path(os.path.realpath(cur))
        dot_git = cur / ".git"
        if dot_git.is_symlink():
            return None, "pointer-inside-nested-git-repo"
        if dot_git.exists():
            if registered_root_real is not None:
                if cur_real == registered_root_real:
                    return cur_real, ""
                if dot_git.is_file() and _verify_linked_worktree_of_root(cur, registered_root_real):
                    return cur_real, ""
                return None, "pointer-inside-nested-git-repo"
            return cur_real, ""
        if cur_real == stop_real or cur_real == cur_real.parent or not cur_real.is_relative_to(stop_real):
            break
        cur = cur.parent
    return None, ""


def resolve_registered_root_or_worktree(
    candidate_abs: Path,
    team_roots: dict[str, Path],
    *,
    expected_sender_team: str | None = None,
    stop_dir: Path | None = None,
) -> tuple[Path | None, str, str]:
    """Resolve ``(effective_repo_or_worktree_root, rel_in_repo, error_code)`` for *candidate_abs*."""
    real_cand = Path(os.path.realpath(candidate_abs))
    if expected_sender_team:
        reg = team_roots.get(expected_sender_team)
        if reg is None:
            return None, "", "unregistered-sender-team"
        candidates = [Path(os.path.realpath(reg))]
    else:
        candidates = [Path(os.path.realpath(r)) for r in team_roots.values()]

    for real_reg in candidates:
        if real_cand.is_relative_to(real_reg):
            nested_root, err = _find_worktree_or_nested_git_root(
                candidate_abs, registered_root_real=real_reg, stop_dir=real_reg
            )
            if err:
                return None, "", err
            eff_root = nested_root or real_reg
            try:
                rel_in_repo = real_cand.relative_to(eff_root).as_posix()
                return eff_root, rel_in_repo, ""
            except ValueError as exc:
                _LOG.debug("pointer candidate not relative to %s: %s", eff_root, exc)
                continue
        # Check linked git worktrees of real_reg
        wt_stop = stop_dir if stop_dir is not None else Path(os.path.abspath(str(candidate_abs))).parents[-1]
        wt_root, err = _find_worktree_or_nested_git_root(
            candidate_abs, registered_root_real=real_reg, stop_dir=wt_stop
        )
        if err == "" and wt_root is not None:
            try:
                rel_in_repo = real_cand.relative_to(wt_root).as_posix()
                return wt_root, rel_in_repo, ""
            except ValueError as exc:
                _LOG.debug("pointer candidate not relative to worktree %s: %s", wt_root, exc)
                continue
    return None, "", (
        "pointer-outside-registered-team-root" if expected_sender_team else "pointer-outside-registered-team-roots"
    )


def _is_gitignored(repo_root: Path, rel_in_repo: str) -> bool:
    if not (repo_root / ".git").exists():
        return False
    cp = git_exec.run_git(
        repo_root, "check-ignore", "-q", rel_in_repo,
        hardened=True, timeout=10.0, devnull_stdin=True,
    )
    return cp.returncode == 0


def verify_and_read_pointer_bytes(
    artifact_path: str,
    expected_sha256: str,
    *,
    home_dir: Path,
    peer_base_dir: Path | None = None,
    team_roots: dict[str, Path] | None = None,
    expected_sender_team: str | None = None,
    max_bytes: int = MAX_POINTER_BYTES,
    scan_secrets: bool = False,
) -> tuple[bool, dict[str, Any]]:
    """Shared fail-closed ``O_NOFOLLOW`` single-read pointer verifier for MCP & Mode 2B supervisor (R4).

    Never includes absolute host paths in refusal reason codes.
    """
    if not isinstance(artifact_path, str) or not isinstance(expected_sha256, str):
        return False, {"reason_code": "invalid-pointer-types"}
    ap = artifact_path.strip()
    ah = expected_sha256.strip()
    if not ap or len(ap) > MAX_POINTER_PATH_CHARS or _OPSEC_ABS_HOME_RE.search(ap):
        return False, {"reason_code": "invalid-pointer-path"}
    if not ap.startswith("~/") or "\\" in ap:
        return False, {"reason_code": "non-tilde-pointer-path"}
    tail = ap[2:]
    if not tail or tail.startswith("/") or Path(tail).is_absolute():
        return False, {"reason_code": "absolute-pointer-path"}
    rel_parts = tuple(tail.split("/"))
    if any(p in ("", ".", "..") for p in rel_parts):
        return False, {"reason_code": "pointer-path-traversal"}
    if not ah or not _HEX64_RE.fullmatch(ah):
        return False, {"reason_code": "invalid-pointer-sha256"}
    if _is_denied_pointer_segment(rel_parts):
        return False, {"reason_code": "denied-sensitive-pointer-path"}
    if Path(rel_parts[-1]).suffix.lower() not in ALLOWED_POINTER_EXTENSIONS:
        return False, {"reason_code": "pointer-disallowed-extension"}

    home_abs = os.path.abspath(str(home_dir))
    candidate_abs = os.path.normpath(os.path.join(home_abs, *rel_parts))
    if not (candidate_abs == home_abs or candidate_abs.startswith(home_abs + os.sep)):
        return False, {"reason_code": "pointer-outside-home"}

    matched_root: Path | None = None
    rel_in_repo = ""
    if peer_base_dir is not None:
        base_abs = os.path.abspath(str(peer_base_dir))
        try:
            rel_to_base_str = os.path.relpath(candidate_abs, base_abs)
        except ValueError:
            return False, {"reason_code": "pointer-outside-peer-base"}
        if rel_to_base_str in (".", "..") or rel_to_base_str.startswith(".." + os.sep) or os.path.isabs(rel_to_base_str):
            return False, {"reason_code": "pointer-outside-peer-base"}
        base_rel_parts = tuple(rel_to_base_str.split(os.sep))
        rel_repo_prefix, rel_in_repo = _match_allowed_subdir_suffix(base_rel_parts)
        if not rel_in_repo:
            return False, {"reason_code": "pointer-outside-allowlisted-subdir"}
        if not team_roots:
            guessed_repo = Path(base_abs) / rel_repo_prefix if rel_repo_prefix is not None else Path(base_abs)
            nested_root, err = _find_worktree_or_nested_git_root(
                Path(candidate_abs), registered_root_real=None, stop_dir=guessed_repo
            )
            if err:
                return False, {"reason_code": err}
            if nested_root is not None and nested_root != Path(os.path.realpath(guessed_repo)):
                return False, {"reason_code": "pointer-inside-nested-git-repo"}
            matched_root = Path(os.path.realpath(guessed_repo))
        open_root_abs = base_abs
        walk_parts = base_rel_parts
    else:
        open_root_abs = home_abs
        walk_parts = rel_parts

    if team_roots:
        matched_root, rel_in_repo, err_code = resolve_registered_root_or_worktree(
            Path(candidate_abs), team_roots, expected_sender_team=expected_sender_team, stop_dir=Path(home_abs)
        )
        if err_code or matched_root is None:
            return False, {"reason_code": err_code or "pointer-outside-registered-team-roots"}
        if not any(rel_in_repo.startswith(prefix) for prefix in ALLOWED_POINTER_SUBDIRS):
            return False, {"reason_code": "pointer-outside-allowlisted-subdir"}
    elif peer_base_dir is None:
        return False, {"reason_code": "missing-team-roots-allowlist"}

    if matched_root is not None and rel_in_repo and _is_gitignored(matched_root, rel_in_repo):
        return False, {"reason_code": "pointer-gitignored"}

    dir_flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0) | getattr(os, "O_NOFOLLOW", 0)
    leaf_flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        cur_fd = os.open(open_root_abs, dir_flags)
    except OSError:
        return False, {"reason_code": "pointer-root-unavailable"}
    try:
        for seg in walk_parts[:-1]:
            try:
                next_fd = os.open(seg, dir_flags, dir_fd=cur_fd)
            except FileNotFoundError:
                return False, {"reason_code": "pointer-not-found"}
            except OSError as exc:
                import errno as _errno

                if exc.errno == _errno.ELOOP:
                    return False, {"reason_code": "pointer-symlink"}
                return False, {"reason_code": "pointer-unavailable-or-symlink"}
            os.close(cur_fd)
            cur_fd = next_fd
        try:
            leaf_fd = os.open(walk_parts[-1], leaf_flags, dir_fd=cur_fd)
        except FileNotFoundError:
            return False, {"reason_code": "pointer-not-found"}
        except OSError as exc:
            import errno as _errno

            if exc.errno == _errno.ELOOP:
                return False, {"reason_code": "pointer-symlink"}
            return False, {"reason_code": "pointer-unavailable-or-symlink"}
        try:
            st = os.fstat(leaf_fd)
            if not stat.S_ISREG(st.st_mode):
                return False, {"reason_code": "pointer-not-regular-file"}
            if st.st_size > max_bytes:
                return False, {"reason_code": "pointer-exceeds-file-size-cap"}
            chunks: list[bytes] = []
            total = 0
            while True:
                chunk = os.read(leaf_fd, 16384)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    return False, {"reason_code": "pointer-exceeds-file-size-cap"}
                chunks.append(chunk)
            raw = b"".join(chunks)
        finally:
            os.close(leaf_fd)
    finally:
        os.close(cur_fd)

    if b"\x00" in raw:
        return False, {"reason_code": "pointer-binary-nul-byte"}
    actual_sha = hashlib.sha256(raw).hexdigest()
    if not hmac.compare_digest(actual_sha, ah):
        return False, {"reason_code": "pointer-sha256-mismatch"}
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return False, {"reason_code": "pointer-invalid-utf8"}

    is_handoff = any(rel_in_repo.startswith(p) for p in HANDOFF_POINTER_SUBDIRS) if rel_in_repo else True
    if scan_secrets or not is_handoff:
        for _lbl, pat in _POINTER_SECRET_PATTERNS:
            if pat.search(text):
                return False, {"reason_code": "pointer-secret-scan-refused"}
    if not is_handoff and _OPSEC_ABS_HOME_RE.search(text):
        return False, {"reason_code": "pointer-opsec-home-path-refused"}

    return True, {
        "artifact_path": ap,
        "sha256": actual_sha,
        "bytes": len(raw),
        "text": text,
    }


def list_sessions_impl(
    bus_dir: Path,
    *,
    requested_team: str,
    team_roots: dict[str, Path] | None = None,
    teams_file: Path | None = None,
) -> dict[str, Any]:
    """Read-only ``coord_list_sessions`` projection over registered canonical ``teams.json`` slugs (R3)."""
    from agentteams import _coord_identity

    roots: dict[str, Path] = dict(team_roots) if team_roots else {}
    if not roots:
        tf = (teams_file or (bus_dir.parent / "teams.json")).expanduser()
        if not tf.is_file() or tf.is_symlink():
            tf = default_teams_file().expanduser()
        if tf.is_file() and not tf.is_symlink():
            try:
                roots = load_team_roots_file(tf, require_mode_0600=False)
            except (OSError, ValueError) as exc:
                raise ToolError(f"cannot read teams.json: {exc}") from None

    registered = sorted(roots.keys())
    if requested_team:
        cleaned = requested_team.strip()
        if not cleaned or ".." in cleaned or not _SLUG_RE.fullmatch(cleaned):
            raise ToolError(f"invalid team {requested_team!r}: must match ^[a-z0-9][a-z0-9._-]{{0,120}}$ without '..'")
        if cleaned not in roots:
            raise ToolError(f"unknown or unregistered team {cleaned!r}: not in canonical teams.json")
        target_teams = [cleaned]
    else:
        target_teams = registered

    projected_keys = (
        "team",
        "agent",
        "instance_id",
        "conversation_id",
        "provider",
        "role",
        "run_state",
        "routable_gui",
        "last_activity_ts",
    )
    sessions_out: list[dict[str, Any]] = []
    for t_slug in target_teams:
        entries = _coord_identity.read_active_sessions(bus_dir, team=t_slug)
        for entry in entries:
            item: dict[str, Any] = {}
            for k in projected_keys:
                if k == "role" and "role" not in entry:
                    continue
                if k in entry:
                    val = entry[k]
                    if isinstance(val, str) and ("/" in val or "\\" in val or _OPSEC_ABS_HOME_RE.search(val)):
                        continue
                    item[k] = val
            sessions_out.append(item)

    return {
        **({"team": target_teams[0]} if requested_team else {}),
        "count": len(sessions_out),
        "content_authority": "tier-6-inert",
        "sessions": sessions_out,
    }


__all__ = [
    "ALLOWED_POINTER_EXTENSIONS",
    "ALLOWED_POINTER_SUBDIRS",
    "HANDOFF_POINTER_SUBDIRS",
    "MAX_POINTER_ARTIFACTS",
    "MAX_POINTER_BYTES",
    "MAX_POINTER_PATH_CHARS",
    "MAX_POINTER_TOTAL_BYTES",
    "_is_denied_pointer_segment",
    "list_sessions_impl",
    "resolve_registered_root_or_worktree",
    "verify_and_read_pointer_bytes",
]
