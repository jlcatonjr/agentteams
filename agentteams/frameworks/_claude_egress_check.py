"""_claude_egress_check.py — report, for ``--check-wiring``, whether a Claude team's network egress is confined.

agentteams emits no ``sandbox.network`` block, on purpose. Claude Code ignores ``sandbox.network.strictAllowlist``
in project settings (it is honoured only in user or managed settings), and under a user-level strict allowlist a
project's own ``allowedDomains`` are inert, so a repository can neither confine nor grant itself egress. What this
module adds is a report of where the team stands:

* a ``strictAllowlist`` key in ``.claude/settings.json`` or ``.claude/settings.local.json`` is named IGNORED;
* the user settings file (``~/.claude/settings.json``) either sets ``sandbox.network.strictAllowlist: true``, does
  not (UNCONFINED, with how to confine), or could not be read (UNKNOWN, never confined). A strict allowlist counts
  only while ``sandbox.enabled`` is literally true and ``allowUnsandboxedCommands`` false in the effective settings
  (``settings.local.json``, then ``settings.json``, then the user file); otherwise it is NOT IN EFFECT;
* a ``WebFetch`` rule in ``permissions.allow`` and a ``bypassPermissions`` default mode, which may skip ask prompts;
* when the emitted example asks before every ``WebFetch``, whether a bare ``WebFetch`` ask (or deny) rule is merged.

It reads only those three files and the emitted example, starts no process, writes nothing, and prints fixed
phrases: no settings value (host, token, path) is echoed. A file that is a symlink, larger than
:data:`MAX_SETTINGS_BYTES`, not valid UTF-8 JSON, nested past the parser's limit, or not a JSON object counts as
unreadable. Managed settings and an outer ``confine-run.sh`` wrapper are not checked, and the report never changes
the exit status.
"""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path
from typing import Any

#: The largest settings file read; a larger one counts as unreadable.
MAX_SETTINGS_BYTES = 1 << 20
#: The egress statuses.
EGRESS_USER_ALLOWLIST, EGRESS_UNCONFINED, EGRESS_UNKNOWN = "user strict allowlist set", "UNCONFINED", "UNKNOWN"
#: A user strict allowlist the effective settings leave without force (sandbox off, or the escape hatch open).
EGRESS_NOT_IN_EFFECT = "user strict allowlist NOT IN EFFECT"
_UNREADABLE = "unreadable"
_HOW = ("To confine it, set sandbox.network.strictAllowlist: true and its allowedDomains in user or managed "
        "settings, or run the session under sandbox/confine-run.sh --egress deny.")
_NOT_CHECKED = "Managed settings and an outer confine-run.sh wrapper are not checked."


def _user_settings_path() -> Path:
    """The user-level Claude settings file (tests replace this; see ``tests/conftest.py``)."""
    return Path.home() / ".claude" / "settings.json"


def _read(path: Path) -> dict[str, Any] | str | None:
    """The file as a JSON object; None when absent; :data:`_UNREADABLE` for anything else (symlinks not followed)."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0))  # a FIFO never blocks
    except FileNotFoundError:
        return None
    except OSError:
        return _UNREADABLE
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return _UNREADABLE
        with os.fdopen(fd, "rb") as fh:
            fd = -1
            raw = fh.read(MAX_SETTINGS_BYTES + 1)
        data = json.loads(raw.decode("utf-8")) if len(raw) <= MAX_SETTINGS_BYTES else None
    except (OSError, ValueError, RecursionError):
        return _UNREADABLE
    finally:
        if fd >= 0:
            os.close(fd)
    return data if isinstance(data, dict) else _UNREADABLE


def _dig(settings: Any, *keys: str) -> Any:
    """``settings[k1][k2]...``, or None where any level is missing or not an object."""
    for key in keys:
        settings = settings.get(key) if isinstance(settings, dict) else None
    return settings


def _has_bare_rule(settings: Any, kinds: tuple[str, ...], tool: str) -> bool:
    """Whether any ``permissions.<kind>`` list holds exactly ``tool`` (a domain-scoped rule does not count)."""
    return any(isinstance(rules, list) and tool in rules for rules in (_dig(settings, "permissions", k) for k in kinds))


def _effective(files: list[Any], *keys: str) -> Any:
    """The value Claude Code would use: the first file (highest precedence first) that sets ``keys``.

    A file that could not be read before a value is found makes the result :data:`_UNREADABLE`; no file setting it
    gives None.
    """
    for data in files:
        if data == _UNREADABLE:
            return _UNREADABLE
        value = _dig(data, *keys)
        if value is not None:
            return value
    return None


def _strict_line(precedence: list[Any]) -> str:
    """The status line when the user settings set a strict allowlist: in effect only with the sandbox on and sealed."""
    reasons = []
    if _effective(precedence, "sandbox", "enabled") is not True:
        reasons.append("sandbox.enabled is not true in the settings that take precedence (settings.local.json, then "
                       "settings.json, then the user settings), or one of them could not be read")
    if _effective(precedence, "sandbox", "allowUnsandboxedCommands") is not False:
        reasons.append("sandbox.allowUnsandboxedCommands is not false there, so a command can run outside the "
                       "sandbox and its allowlist")
    if reasons:
        return (f"NOTE: network egress: {EGRESS_NOT_IN_EFFECT}. ~/.claude/settings.json sets "
                f"sandbox.network.strictAllowlist: true, but {'; and '.join(reasons)}. {_HOW} {_NOT_CHECKED}")
    return (f"NOTE: network egress: {EGRESS_USER_ALLOWLIST} (~/.claude/settings.json sets "
            "sandbox.network.strictAllowlist: true, with the sandbox enabled and allowUnsandboxedCommands false), so "
            "sandboxed Bash commands reach only the hosts user or managed settings allow. It does not cover WebFetch, "
            f"MCP servers, hooks or URLs rendered into chat output. {_NOT_CHECKED}")


def egress_wiring_notes(project_root: Path) -> list[str]:
    """Advisory NOTE lines on network egress for a Claude team (booleans only; never changes the exit status).

    Args:
        project_root: The project root (holds ``.claude/``).

    Returns:
        The lines: one per ignored project-scoped ``strictAllowlist`` or unreadable project file; one egress status
        line (:data:`EGRESS_USER_ALLOWLIST`, :data:`EGRESS_NOT_IN_EFFECT`, :data:`EGRESS_UNCONFINED` or
        :data:`EGRESS_UNKNOWN`); one if the emitted ``WebFetch`` ask rule is not merged; one if a ``permissions.allow``
        holds a ``WebFetch`` rule; one if ``permissions.defaultMode`` is ``bypassPermissions``.

    Raises:
        None.
    """
    claude_dir = project_root / ".claude"
    notes: list[str] = []
    found: dict[str, Any] = {}
    for name in ("settings.json", "settings.local.json"):
        data = found[name] = _read(claude_dir / name)
        if data == _UNREADABLE:
            notes.append(f"NOTE: .claude/{name} could not be read as a JSON object (or is a symlink or over 1 MiB); "
                         "its network and WebFetch settings were not checked.")
        elif _dig(data, "sandbox", "network", "strictAllowlist") is not None:
            notes.append(f"NOTE: sandbox.network.strictAllowlist in .claude/{name} is IGNORED by Claude Code in "
                         "project settings (it is honoured only in user or managed settings); it confines nothing.")
    try:
        user = _read(_user_settings_path())
    except (RuntimeError, KeyError):  # no resolvable home directory
        user = _UNREADABLE
    precedence = [found["settings.local.json"], found["settings.json"], user]
    if not isinstance(user, dict):
        notes.append(f"NOTE: network egress: {EGRESS_UNKNOWN}. The user settings file (~/.claude/settings.json) is "
                     "missing, unreadable, a symlink, over 1 MiB or not a JSON object, so no strict allowlist was "
                     f"found there. {_HOW} {_NOT_CHECKED}")
    elif _dig(user, "sandbox", "network", "strictAllowlist") is True:
        notes.append(_strict_line(precedence))
    else:
        notes.append(f"NOTE: network egress: {EGRESS_UNCONFINED} as far as the project and user settings show (the "
                     f"user settings do not set sandbox.network.strictAllowlist: true). {_HOW} {_NOT_CHECKED}")
    live = [s for s in precedence if isinstance(s, dict)]
    if _has_bare_rule(_read(claude_dir / "settings.hooks.example.json"), ("ask",), "WebFetch") and not any(
            _has_bare_rule(s, ("ask", "deny"), "WebFetch") for s in live):
        notes.append("NOTE: the emitted WebFetch ask rule is not merged: no permissions.ask (or deny) rule in the "
                     "project or user settings is exactly \"WebFetch\", so a fetch an allow rule or the permission "
                     "mode permits runs without a prompt. Merge the permissions block from "
                     ".claude/settings.hooks.example.json.")
    if any(isinstance(r, str) and (r == "WebFetch" or r.startswith("WebFetch("))
           for s in live for r in (_dig(s, "permissions", "allow") if isinstance(_dig(s, "permissions", "allow"), list)
                                   else [])):
        notes.append("NOTE: permissions.allow holds a WebFetch rule. This check did not verify how Claude Code orders "
                     "ask against allow for this version; remove the allow entry if every fetch must prompt.")
    if any(_dig(s, "permissions", "defaultMode") == "bypassPermissions" for s in live):
        notes.append("NOTE: permissions.defaultMode is bypassPermissions in the project or user settings. This check "
                     "did not verify whether Claude Code shows ask prompts in that mode for this version; ask rules, "
                     "the WebFetch one included, may not prompt.")
    return notes


__all__ = ["EGRESS_NOT_IN_EFFECT", "EGRESS_UNCONFINED", "EGRESS_UNKNOWN", "EGRESS_USER_ALLOWLIST", "MAX_SETTINGS_BYTES",
           "egress_wiring_notes"]
