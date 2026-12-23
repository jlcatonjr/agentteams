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
import os
import re
import stat
from pathlib import Path
from typing import Any

from agentteams._coord_team_discovery import default_teams_file, load_team_roots_file
from agentteams.mcp_servers._stdio import ToolError

MAX_POINTER_PATH_CHARS = 400
MAX_POINTER_BYTES = 64 * 1024
MAX_POINTER_TOTAL_BYTES = 128 * 1024
MAX_POINTER_ARTIFACTS = 4

ALLOWED_POINTER_SUBDIRS: tuple[str, ...] = (
    "references/cross-orchestrator-requests/",
    "references/handoffs/",
)

_POINTER_DENY_SEGMENTS: frozenset[str] = frozenset({
    ".git",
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
    """Return True if any path segment touches ``.git/``, ``.env*``, or signing/private key material."""
    for seg in rel_parts:
        low = seg.lower()
        if low in _POINTER_DENY_SEGMENTS or low.startswith(".env"):
            return True
    if rel_parts:
        leaf = rel_parts[-1].lower()
        if leaf.endswith(_POINTER_DENY_EXTENSIONS) or "priv.key" in leaf or ("signing" in leaf and leaf.endswith(".key")):
            return True
    return False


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

    home_abs = os.path.abspath(str(home_dir))
    candidate_abs = os.path.normpath(os.path.join(home_abs, *rel_parts))
    if not (candidate_abs == home_abs or candidate_abs.startswith(home_abs + os.sep)):
        return False, {"reason_code": "pointer-outside-home"}

    if peer_base_dir is not None:
        base_abs = os.path.abspath(str(peer_base_dir))
        try:
            rel_to_base_str = os.path.relpath(candidate_abs, base_abs)
        except ValueError:
            return False, {"reason_code": "pointer-outside-peer-base"}
        if rel_to_base_str in (".", "..") or rel_to_base_str.startswith(".." + os.sep) or os.path.isabs(rel_to_base_str):
            return False, {"reason_code": "pointer-outside-peer-base"}
        base_rel_parts = tuple(rel_to_base_str.split(os.sep))
        if len(base_rel_parts) < 4:
            return False, {"reason_code": "pointer-outside-allowlisted-subdir"}
        candidates_posix = ["/".join(base_rel_parts[1:])]
        if len(base_rel_parts) >= 5:
            candidates_posix.append("/".join(base_rel_parts[2:]))
        if not any(
            rel_posix.startswith(prefix) for rel_posix in candidates_posix for prefix in ALLOWED_POINTER_SUBDIRS
        ):
            return False, {"reason_code": "pointer-outside-allowlisted-subdir"}
        open_root_abs = base_abs
        walk_parts = base_rel_parts
    else:
        open_root_abs = home_abs
        walk_parts = rel_parts

    if team_roots:
        matched_root: Path | None = None
        if expected_sender_team:
            reg = team_roots.get(expected_sender_team)
            if reg is None:
                return False, {"reason_code": "unregistered-sender-team"}
            real_reg = Path(os.path.realpath(reg))
            real_cand = Path(os.path.realpath(candidate_abs))
            if not real_cand.is_relative_to(real_reg):
                return False, {"reason_code": "pointer-outside-registered-team-root"}
            matched_root = real_reg
        else:
            real_cand = Path(os.path.realpath(candidate_abs))
            for r in team_roots.values():
                real_r = Path(os.path.realpath(r))
                if real_cand.is_relative_to(real_r):
                    matched_root = real_r
                    break
            if matched_root is None:
                return False, {"reason_code": "pointer-outside-registered-team-roots"}

        if peer_base_dir is None and matched_root is not None:
            try:
                rel_in_repo = Path(os.path.realpath(candidate_abs)).relative_to(matched_root).as_posix()
            except ValueError:
                return False, {"reason_code": "pointer-outside-registered-team-root"}
            if not any(rel_in_repo.startswith(prefix) for prefix in ALLOWED_POINTER_SUBDIRS):
                return False, {"reason_code": "pointer-outside-allowlisted-subdir"}
    elif peer_base_dir is None:
        return False, {"reason_code": "missing-team-roots-allowlist"}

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
            except OSError:
                return False, {"reason_code": "pointer-unavailable-or-symlink"}
            os.close(cur_fd)
            cur_fd = next_fd
        try:
            leaf_fd = os.open(walk_parts[-1], leaf_flags, dir_fd=cur_fd)
        except OSError:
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

    if scan_secrets:
        for _lbl, pat in _POINTER_SECRET_PATTERNS:
            if pat.search(text):
                return False, {"reason_code": "pointer-secret-scan-refused"}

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
    "ALLOWED_POINTER_SUBDIRS",
    "MAX_POINTER_ARTIFACTS",
    "MAX_POINTER_BYTES",
    "MAX_POINTER_PATH_CHARS",
    "MAX_POINTER_TOTAL_BYTES",
    "_is_denied_pointer_segment",
    "list_sessions_impl",
    "verify_and_read_pointer_bytes",
]
