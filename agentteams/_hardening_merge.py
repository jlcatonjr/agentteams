"""Preserve project-added hardening in unfenced machine-managed files on ``--update --merge``.

Unfenced files such as ``.claude/settings.hooks.example.json`` and ``.goose/sandbox.sb`` are
machine-managed and full-replaced during ``--update --merge`` (see
:func:`agentteams.fences._is_machine_managed_merge_overwrite_path`). When an existing on-disk
file carries stricter write-deny rules than the fresh render (for example project-added
``permissions.deny`` / ``sandbox.filesystem.denyWrite`` entries or Seatbelt ``WORKSPACE_ROOT``
write-deny subpaths), this module carries those denials forward instead of silently dropping them,
and returns an operator notice naming what was preserved.

Stdlib only.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

__all__ = ["preserve_unfenced_hardening"]

_SEATBELT_WS_SUBPATH_RE = re.compile(
    r'^\s*(\(subpath\s+\(string-append\s+\(param\s+"WORKSPACE_ROOT"\)\s+"[^"]+"\)\))\s*$'
)


def _preserve_claude_settings_hardening(
    rel_path: str, existing_text: str, fresh_text: str
) -> tuple[str, list[str]]:
    """Union-preserve ``permissions.deny`` and ``sandbox.filesystem.denyWrite`` entries."""
    try:
        old = json.loads(existing_text)
        new = json.loads(fresh_text)
    except (ValueError, TypeError):
        return fresh_text, []
    if not (isinstance(old, dict) and isinstance(new, dict)):
        return fresh_text, []

    carried: list[str] = []

    old_deny = (old.get("permissions") or {}).get("deny")
    if isinstance(old_deny, list):
        new_perms = new.setdefault("permissions", {})
        if isinstance(new_perms, dict):
            new_deny = new_perms.get("deny")
            if new_deny is None:
                new_deny = []
                new_perms["deny"] = new_deny
            if isinstance(new_deny, list):
                seen = set(x for x in new_deny if isinstance(x, str))
                for entry in old_deny:
                    if isinstance(entry, str) and entry not in seen:
                        new_deny.append(entry)
                        seen.add(entry)
                        carried.append(f"permissions.deny:{entry}")

    old_dw = ((old.get("sandbox") or {}).get("filesystem") or {}).get("denyWrite")
    if isinstance(old_dw, list):
        new_sb = new.setdefault("sandbox", {})
        if isinstance(new_sb, dict):
            new_fs = new_sb.setdefault("filesystem", {})
            if isinstance(new_fs, dict):
                new_dw = new_fs.get("denyWrite")
                if new_dw is None:
                    new_dw = []
                    new_fs["denyWrite"] = new_dw
                if isinstance(new_dw, list):
                    seen = set(x for x in new_dw if isinstance(x, str))
                    for entry in old_dw:
                        if isinstance(entry, str) and entry not in seen:
                            new_dw.append(entry)
                            seen.add(entry)
                            carried.append(f"sandbox.filesystem.denyWrite:{entry}")

    if not carried:
        return fresh_text, []
    merged_text = json.dumps(new, indent=2) + "\n"
    notice = (
        f"{rel_path}: preserved {len(carried)} on-disk hardening entry(ies) during --update --merge "
        f"({', '.join(carried)})"
    )
    return merged_text, [notice]


def _preserve_goose_sandbox_hardening(
    rel_path: str, existing_text: str, fresh_text: str
) -> tuple[str, list[str]]:
    """Carry forward ``WORKSPACE_ROOT`` Seatbelt write-deny subpaths missing from *fresh_text*."""
    old_subpaths: list[str] = []
    seen_old: set[str] = set()
    for line in existing_text.splitlines():
        m = _SEATBELT_WS_SUBPATH_RE.match(line)
        if m:
            expr = m.group(1)
            if expr not in seen_old:
                seen_old.add(expr)
                old_subpaths.append(expr)

    if not old_subpaths:
        return fresh_text, []

    missing = [expr for expr in old_subpaths if expr not in fresh_text]
    if not missing:
        return fresh_text, []

    block_lines = [
        "",
        ";; Preserved project write-deny subpaths from previous sandbox.sb (--update --merge)",
        "(deny file-write*",
        *[f"  {expr}" for expr in missing],
        ")",
        "",
    ]
    merged_text = fresh_text.rstrip("\n") + "\n" + "\n".join(block_lines)
    notice = (
        f"{rel_path}: preserved {len(missing)} on-disk Seatbelt write-deny subpath(s) during "
        f"--update --merge ({', '.join(missing)})"
    )
    return merged_text, [notice]


def preserve_unfenced_hardening(
    rel_path: str, existing_text: str, fresh_text: str
) -> tuple[str, list[str]]:
    """Preserve project-added hardening entries when full-replacing an unfenced file in merge mode.

    Args:
        rel_path: Output path relative to the team's agents directory.
        existing_text: Existing on-disk file content.
        fresh_text: Freshly rendered file content.

    Returns:
        ``(merged_text, notices)``: *fresh_text* with any missing on-disk hardening entries
        carried forward, plus operator notices describing what was preserved.

    Raises:
        Nothing: malformed JSON or unrecognised syntax leaves *fresh_text* unchanged.
    """
    name = Path(rel_path).name
    if name == "settings.hooks.example.json":
        return _preserve_claude_settings_hardening(rel_path, existing_text, fresh_text)
    if name == "sandbox.sb":
        return _preserve_goose_sandbox_hardening(rel_path, existing_text, fresh_text)
    return fresh_text, []
