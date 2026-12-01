"""pins.py — the installer's tool pins: gh (path, version, sha256) and, on Linux, notify-send's absolute path.

* :func:`pin_gh` runs gh's custody check (:func:`agentteams.collab_watch.proc.check_executable`), hashes it once, reads
  ``gh --version``, and shows ``gh auth status`` through :func:`auth_status_lines`, which withholds every line naming a
  token. collab-watch never reads or prints a token; it recommends a fine-grained, read-only one
  (@security SEC-2026-11-30-collab-watch-design, 3).
* :func:`find_tool` looks a helper up in fixed system directories only (never the caller's ``PATH``) and puts it through
  the same custody check, unpinned, so a group- or world-writable or foreign-owned binary is refused (condition 11 for
  notify-send; also git).

Integrity-pinned. Stdlib only.
"""

from __future__ import annotations

import json
import os
import re
import shutil
from collections.abc import Callable, Mapping
from typing import Any

from agentteams.collab_watch.config import GH_VERSION_TEXT
from agentteams.collab_watch.proc import build_env, check_executable, file_sha256
from agentteams.collab_watch.sanitize import clean_line, clean_text

#: Where git and notify-send are looked for: fixed system directories, never the caller's PATH.
TOOL_PATH = "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin"
_GH_VERSION_RE = re.compile(rf"gh version ({GH_VERSION_TEXT})")
TOKEN_ADVICE = ("Recommended: give the gh login collab-watch uses a fine-grained personal access token with read-only "
                "access (Contents, Issues, Pull requests: read) to the watched repositories, plus Issues: write on "
                "team_repo only if tracking issues or sends are on. collab-watch never reads or prints the token.")

Run = Callable[[list[str], Mapping[str, str]], tuple[int, bytes, bytes]]


class PinRefused(RuntimeError):
    """A pin the installer won't change without the operator's explicit ``--repin-gh``."""


def find_tool(name: str) -> str | None:
    """Find a helper in :data:`TOOL_PATH` and check its custody (no pin).

    Args:
        name: The executable's name.

    Returns:
        Its resolved absolute path, or None when it isn't installed.

    Raises:
        FetchError: It is installed but it (or a directory above it) is group- or world-writable or owned by another
            user.
    """
    found = shutil.which(name, path=TOOL_PATH)
    return None if found is None else check_executable(os.path.normpath(found), None)


def auth_status_lines(text: str) -> list[str]:
    """``gh auth status`` output safe to show: every line naming a token (but not its scopes) withheld, then scanned.

    Args:
        text: gh's combined output.

    Returns:
        The lines to show.

    Raises:
        Nothing.
    """
    from agentteams.scan import scan_content

    lines = []
    for raw in clean_text(text, 8000).splitlines():
        line = clean_line(raw, 200)
        if re.search(r"(?i)token", line) and not re.search(r"(?i)token scopes", line):
            lines.append("  [a token line withheld]")
        elif line:
            lines.append("  " + line)
    if scan_content("\n".join(lines), "<gh-auth-status>"):
        return ["  [gh auth status withheld: the content scanner flagged it]"]
    return lines


def pin_gh(gh: dict[str, Any], run: Run, *, repin: bool = False) -> tuple[dict[str, Any], list[str]]:
    """Pin gh: its custody-checked path, its version and its sha256; and show its auth scopes.

    A config that already pins ``backends.gh.sha256`` to something else is refused unless *repin* is set: gh changed
    since the operator vetted it, and the installer won't adopt the new binary silently.

    Args:
        gh: The config's raw ``backends.gh``.
        run: Runs an argv with an environment.
        repin: ``--repin-gh``: the operator has checked the upgrade and accepts the new hash.

    Returns:
        The new ``backends.gh``, and the lines to show the operator.

    Raises:
        FetchError: gh is missing, not executable, or not safely owned.
        OSError: gh can't be read to hash it.
        PinRefused: The config pins another sha256 and *repin* is false.
    """
    real = check_executable(gh["path"], None)
    sha = file_sha256(real)
    if gh.get("sha256") and gh["sha256"] != sha and not repin:
        raise PinRefused(f"the config pins gh at sha256 {gh['sha256']}, but {real} now hashes to {sha}; check the "
                         "upgrade, then run install again with --repin-gh")
    env = build_env(gh.get("env", []), {"GH_PROMPT_DISABLED": "1", "NO_COLOR": "1"})
    rc, out, _err = run([real, "--version"], env)
    m = _GH_VERSION_RE.search(out.decode("utf-8", "replace")) if rc == 0 else None
    pinned = {**gh, "sha256": sha}
    lines = [f"gh: {gh['path']} -> {real}", f"  sha256 {sha}"]
    if m:
        pinned["version"] = m.group(1)
        lines.append(f"  version {m.group(1)}")
    else:
        pinned.pop("version", None)
        lines.append("  version: gh --version gave none; only the sha256 is recorded")
    if gh.get("sha256") and gh["sha256"] != sha:
        lines.append(f"  RE-PINNED (--repin-gh): the config pinned {gh['sha256']}.")
    rc, out, err = run([real, "auth", "status"], env)
    lines.append(f"gh auth status (exit {rc}):")
    shown = auth_status_lines((out + err).decode("utf-8", "replace"))
    lines += shown
    if any(re.search(r"'(repo|write:[a-z_]+|admin:[a-z_]+)'", s) for s in shown):
        lines.append("  WARNING: this token has write scopes; the service needs read access only.")
    lines.append(TOKEN_ADVICE)
    return pinned, lines


def pin_tools(raw: dict[str, Any], platform: str, run: Run, *,
              repin_gh: bool = False) -> tuple[dict[str, Any], list[str]]:
    """Pin gh (when configured) and, on Linux, notify-send's absolute path, in a copy of the raw config.

    Args:
        raw: The operator's raw config.
        platform: ``sys.platform``.
        run: Runs an argv with an environment.
        repin_gh: Passed to :func:`pin_gh` as *repin*.

    Returns:
        The pinned raw config, and the lines to show.

    Raises:
        FetchError: gh is configured but fails its custody check, or notify-send is found but fails it.
        OSError: gh can't be read.
        PinRefused: gh changed since the config's pin and *repin_gh* is false.
    """
    raw = json.loads(json.dumps(raw))
    lines: list[str] = []
    gh = raw.get("backends", {}).get("gh")
    if isinstance(gh, dict) and isinstance(gh.get("path"), str):
        raw["backends"]["gh"], lines = pin_gh(gh, run, repin=repin_gh)
    else:
        lines.append("gh: not configured; nothing to pin")
    notify = raw.setdefault("notify", {})
    if platform != "darwin" and notify.get("desktop", True) and "notify_send" not in notify:
        found = find_tool("notify-send")
        if found:
            notify["notify_send"] = found
            lines.append(f"notify-send: {found}")
        else:
            lines.append("notify-send: not found; there will be no desktop notifications")
    return raw, lines
