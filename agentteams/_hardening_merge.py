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


def _union_str_list(
    old_items: object, new_parent: object, key: str, prefix: str, carried: list[str]
) -> None:
    """Append string entries from *old_items* into ``new_parent[key]`` if missing."""
    if not (isinstance(old_items, list) and isinstance(new_parent, dict)):
        return
    target = new_parent.get(key)
    if target is None:
        target = []
        new_parent[key] = target
    if not isinstance(target, list):
        return
    seen = {x for x in target if isinstance(x, str)}
    for entry in old_items:
        if isinstance(entry, str) and entry not in seen:
            target.append(entry)
            seen.add(entry)
            carried.append(f"{prefix}:{entry}")


def _preserve_claude_settings_hardening(
    rel_path: str, existing_text: str, fresh_text: str
) -> tuple[str, list[str]]:
    """Union-preserve ``permissions.deny`` and ``sandbox.filesystem.denyWrite`` entries."""
    try:
        old = json.loads(existing_text)
    except (ValueError, TypeError) as exc:
        return fresh_text, [
            f"{rel_path}: existing file is invalid JSON ({exc}); replaced with fresh render during --update --merge"
        ]
    if not isinstance(old, dict):
        return fresh_text, [
            f"{rel_path}: existing file is not a JSON object; replaced with fresh render during --update --merge"
        ]
    try:
        new = json.loads(fresh_text)
    except (ValueError, TypeError) as exc:
        return fresh_text, [
            f"{rel_path}: fresh render is invalid JSON ({exc}); could not preserve on-disk hardening entries"
        ]
    if not isinstance(new, dict):
        return fresh_text, [
            f"{rel_path}: fresh render is not a JSON object; could not preserve on-disk hardening entries"
        ]

    carried: list[str] = []

    old_perms = old.get("permissions")
    if isinstance(old_perms, dict):
        _union_str_list(
            old_perms.get("deny"), new.setdefault("permissions", {}), "deny", "permissions.deny", carried
        )

    old_sb = old.get("sandbox")
    old_fs = old_sb.get("filesystem") if isinstance(old_sb, dict) else None
    if isinstance(old_fs, dict):
        new_sb = new.setdefault("sandbox", {})
        if isinstance(new_sb, dict):
            _union_str_list(
                old_fs.get("denyWrite"),
                new_sb.setdefault("filesystem", {}),
                "denyWrite",
                "sandbox.filesystem.denyWrite",
                carried,
            )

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
    if rel_path.endswith(".yaml"):
        from agentteams.frameworks.goose_recipe_merge import preserve_goose_recipe_grants

        merged_text, notices = preserve_goose_recipe_grants(existing_text, fresh_text)
        return merged_text, [f"{rel_path}: {n}" for n in notices]
    return fresh_text, []
