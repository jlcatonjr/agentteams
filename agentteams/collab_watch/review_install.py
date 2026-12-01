"""review_install.py — the installer's reviewer steps: pin Goose, then store the model key (macOS only).

SEC-2026-11-30-collab-watch-reviewer-design. Run by ``install`` only when ``reviewer.enabled`` is set:

* :func:`pin_goose` runs Goose's custody check, hashes it, reads ``goose --version`` (with an empty ``HOME``, so no
  config or extension loads) and applies Rule S-10 (:func:`agentteams.collab_watch.providers.check_goose_release`): a
  vetted release past its cooldown. Path, version and sha256 go into the snapshot's ``reviewer.goose``. A Goose whose
  hash differs from the config's pin is refused unless the operator passes ``--repin-goose``.
* :func:`store_key` shows the provider data-sharing disclosure, asks the operator to confirm the key is a separate,
  credit-limited one, and runs ``security add-generic-password ... -w`` on the operator's own terminal, so the
  keychain prompts for the key: the installer never sees it, and it is never in argv or a file.

Off macOS the reviewer stays off, and both steps only say why. Integrity-pinned. Stdlib only.
"""

from __future__ import annotations

import datetime as _dt
import json
import re
import subprocess
import tempfile
from collections.abc import Callable
from typing import Any

from agentteams.collab_watch.keystore import SECURITY, store_key_argv
from agentteams.collab_watch.pins import PinRefused, Run, find_tool
from agentteams.collab_watch.proc import build_env, check_executable, file_sha256
from agentteams.collab_watch.providers import (
    PROVIDERS,
    ReviewerConfigError,
    check_goose_release,
)

KEY_CONFIRM, KEY_SKIP = "KEY", "SKIP"
KEY_TIMEOUT_S = 300
_VERSION_RE = re.compile(r"\b([0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4})\b")
OFF_PLATFORM = ("reviewer: macOS only; it stays off on this platform until a network relay can confine a bwrap child "
                "to the provider host (operator ruling 2026-11-30)")
DISCLOSURE = (
    "Data sharing: the reviewer sends each reviewed coauthor entry's text (title, body excerpt, author login, kind "
    "and repository) to the configured provider. With openrouter that is OpenRouter (openrouter.ai) and the model "
    "vendor it routes to, under their data policies; with ollama it stays on this machine. A repository not proven "
    "public is never reviewed unless review_private is set and the operator has signed "
    "collab-review-private:<owner>/<repo> with their Ed25519 key.")


def _enabled(raw: dict[str, Any]) -> bool:
    rv = raw.get("reviewer")
    return isinstance(rv, dict) and rv.get("enabled") is True


def pin_goose(raw: dict[str, Any], platform: str, run: Run, *, now: _dt.datetime | None = None,
              repin: bool = False) -> tuple[dict[str, Any], list[str]]:
    """Pin Goose's path, version and sha256 in a copy of the raw config (when the reviewer is enabled).

    Args:
        raw: The raw config.
        platform: ``sys.platform``.
        run: Runs an argv with an environment.
        now: The current time (Rule S-10's clock).
        repin: ``--repin-goose``: accept a Goose whose sha256 differs from the config's pin.

    Returns:
        The pinned raw config, and the lines to show.

    Raises:
        PinRefused: Goose isn't found, its version can't be read, it isn't a vetted release past Rule S-10's cooldown,
            or it changed since the config's pin and *repin* is false.
        FetchError: Goose fails its custody check.
        OSError: Goose can't be read to hash it.
    """
    if not _enabled(raw):
        return raw, []
    if platform != "darwin":
        return raw, [OFF_PLATFORM]
    raw = json.loads(json.dumps(raw))
    current = raw["reviewer"].get("goose") or {}
    path = current.get("path") or find_tool("goose")
    if not path:
        raise PinRefused("goose was not found in the system directories; set reviewer.goose.path")
    real = check_executable(path, None)
    sha = file_sha256(real)
    if current.get("sha256") and current["sha256"] != sha and not repin:
        raise PinRefused(f"the config pins Goose at sha256 {current['sha256']}, but {real} now hashes to {sha}; check "
                         "the upgrade (Rule S-10), then run install again with --repin-goose")
    with tempfile.TemporaryDirectory() as home:
        rc, out, _err = run([real, "--version"], build_env([], {"HOME": home, "NO_COLOR": "1"}))
    m = _VERSION_RE.search(out.decode("utf-8", "replace")) if rc == 0 else None
    if not m:
        raise PinRefused("goose --version reported no version")
    try:
        published = check_goose_release(m.group(1), now or _dt.datetime.now(_dt.UTC))
    except ReviewerConfigError as exc:
        raise PinRefused(str(exc)) from exc
    raw["reviewer"]["goose"] = {"path": path, "version": m.group(1), "sha256": sha}
    return raw, [f"goose: {path} -> {real}", f"  version {m.group(1)} (published {published}; Rule S-10 clear)",
                 f"  sha256 {sha}", "  review stays off until `selftest` passes for this Goose"]


def _interactive_default(argv: list[str]) -> int:
    exe = check_executable(argv[0], None)
    try:
        return subprocess.run([exe, *argv[1:]], env=build_env([], {}), timeout=KEY_TIMEOUT_S, check=False).returncode
    except subprocess.SubprocessError:   # the operator left the prompt open past the timeout
        return 1


def store_key(cfg: dict[str, Any], platform: str, *, ask: Callable[[str], str], out: Callable[[str], None],
              interactive: Callable[[list[str]], int] | None = None) -> None:
    """Show the disclosure and store the key through the keychain's own prompt (when the reviewer is enabled).

    Args:
        cfg: The validated, pinned config.
        platform: ``sys.platform``.
        ask: Reads the operator's answer.
        out: Shows a line.
        interactive: Runs an argv on the operator's terminal and returns its exit code (default: ``security`` after
            its custody check, with the terminal inherited).

    Raises:
        PinRefused: The operator typed neither ``KEY`` nor ``SKIP``, or ``security`` failed.
        FetchError: ``security`` fails its custody check.
    """
    rv = cfg["reviewer"]
    if not rv["enabled"] or platform != "darwin":
        return
    out(DISCLOSURE)
    provider = PROVIDERS[rv["provider"]]
    if not provider.key_env:
        out(f"reviewer: {provider.name} needs no key")
        return
    out("Use a separate, credit-limited key for the reviewer, never your main account key.")
    answer = ask(f"Type {KEY_CONFIRM} to store the {provider.name} key through the keychain's own prompt (the "
                 f"installer never sees it), or {KEY_SKIP} to keep the stored one: ").strip()
    if answer == KEY_SKIP:
        out("reviewer: the stored key is kept")
        return
    if answer != KEY_CONFIRM:
        raise PinRefused("the key step was not confirmed")
    if (interactive or _interactive_default)(store_key_argv(provider.name, SECURITY)) != 0:
        raise PinRefused("security add-generic-password failed; nothing was stored")
    out("reviewer: the key is stored in the login keychain")
