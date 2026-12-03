"""review_gate.py — whether the phase 2 reviewer may run: its gates, the selftest's Goose record, and its health lines.

Carved out of :mod:`agentteams.collab_watch.reviewer` so that the reviewer and :mod:`agentteams.collab_watch.selftest`
share one copy (SEC-2026-11-30-collab-watch-reviewer-design, conditions 6 and 9; operator rulings):

* :func:`check_review_ready` checks, in order: macOS, no agent session, a usable Seatbelt, a custody-checked
  ``sandbox-exec``, the pinned Goose (its custody, its sha256, and the selftest's record of it), and the key.
* :func:`record_matches` / :func:`check_goose_record` hold review off unless the selftest's record names exactly the
  configured Goose path, version and sha256, provider and model.
* :func:`reviewer_problems` gives ``health`` the reason review is off.

Integrity-pinned. Stdlib only.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from agentteams.atomicio import read_regular_nofollow
from agentteams.collab_watch.budget import FetchError
from agentteams.collab_watch.proc import check_executable
from agentteams.collab_watch.providers import MACOS_ONLY, PROVIDERS, goose_refusal
from agentteams.collab_watch.review_child import SANDBOX_EXEC
from agentteams.collab_watch.sanitize import clean_line

#: Where the selftest records the Goose that passed (in the state directory).
RECORD = "reviewer-selftest.json"


class ReviewOff(RuntimeError):
    """Review is off for this run; the message says why."""


def read_record(state_dir: Path) -> dict[str, Any] | None:
    """The selftest's record of the Goose that passed, or None.

    Args:
        state_dir: The state directory.

    Returns:
        The record, or None when it is missing or unreadable.

    Raises:
        Nothing.
    """
    try:
        obj = json.loads(read_regular_nofollow(Path(state_dir) / RECORD, 1 << 16).decode("utf-8"))
    except (OSError, ValueError):
        return None
    return obj if isinstance(obj, dict) else None


def record_matches(cfg: dict[str, Any], record: dict[str, Any] | None) -> bool:
    """Whether the selftest's record names exactly the config's pinned Goose, provider and model.

    Args:
        cfg: The validated config.
        record: :func:`read_record`'s result.

    Returns:
        True on an exact match of path, version, sha256, provider and model.

    Raises:
        Nothing.
    """
    rv = cfg["reviewer"]
    pin = rv["goose"]
    if pin is None or record is None:
        return False
    want = {"goose_path": pin["path"], "goose_version": pin["version"], "goose_sha256": pin["sha256"],
            "provider": rv["provider"], "model": rv["model"]}
    return all(record.get(k) == v for k, v in want.items())


def check_pinned_goose(cfg: dict[str, Any]) -> str:
    """Refuse an unpinned Goose, a pinned release that is withdrawn or not vetted, or one failing its custody and
    sha256 check.

    Args:
        cfg: The validated config.

    Returns:
        Goose's resolved path.

    Raises:
        ReviewOff: No pin, a pinned release withdrawn or not vetted, or the custody or hash check fails.
    """
    pin = cfg["reviewer"]["goose"]
    if pin is None:
        raise ReviewOff("Goose is not pinned (run install)")
    if (why := goose_refusal(pin["version"])) is not None:
        raise ReviewOff(f"Goose {pin['version']} may not review: {why}")
    try:
        return check_executable(pin["path"], pin["sha256"])
    except FetchError as exc:
        raise ReviewOff(f"Goose: {exc}") from exc


def check_goose_record(cfg: dict[str, Any], state_dir: Path) -> str:
    """Refuse a Goose that isn't the pinned one the selftest passed (condition 9).

    Args:
        cfg: The validated config.
        state_dir: The state directory.

    Returns:
        Goose's resolved path, after its custody and sha256 check.

    Raises:
        ReviewOff: No pin, no selftest record, a record whose path, version, sha256, provider or model differs from
            the config, or a Goose that fails its custody or hash check.
    """
    if cfg["reviewer"]["goose"] is None:
        raise ReviewOff("Goose is not pinned (run install)")
    if not record_matches(cfg, read_record(state_dir)):
        raise ReviewOff("the selftest has not passed for this Goose, provider and model (run selftest)")
    return check_pinned_goose(cfg)


@dataclass
class ReviewDeps:
    """What the reviewer reaches outside itself; tests replace these."""

    platform: str = field(default_factory=lambda: sys.platform)
    session: Callable[[], str | None] | None = None
    sandbox: Callable[[], str | None] | None = None
    read_key: Callable[[str], str] | None = None
    run: Callable[..., tuple[int, bytes, bytes]] | None = None
    starter: Callable[..., Any] | None = None
    authorize_private: Callable[[Path, str], None] | None = None
    base: str | None = None
    keychains: Callable[[str, str], list[str]] | None = None
    default_keychain: Callable[[], str] | None = None


def check_review_ready(cfg: dict[str, Any], state_dir: Path, deps: ReviewDeps, *,
                       record: bool = True) -> tuple[str, str | None]:
    """Every gate review needs, in order (conditions 6, 9; operator rulings).

    Args:
        cfg: The validated config.
        state_dir: The state directory.
        deps: The reviewer's dependencies.
        record: Require the selftest's record (False only for the selftest itself, which checks the pin alone).

    Returns:
        ``(goose, key)``: Goose's checked path and the key (None for a provider without one).

    Raises:
        ReviewOff: Not macOS, an agent session, no usable Seatbelt, ``sandbox-exec`` failing its custody check, the
            Goose record check, or an unreadable key.
    """
    from agentteams.collab_watch.keystore import KeyUnavailable, check_key_access, read_key

    if deps.platform != "darwin":
        raise ReviewOff(MACOS_ONLY)
    try:
        check_key_access(deps.platform, deps.session)
    except KeyUnavailable as exc:
        raise ReviewOff(str(exc)) from exc
    if deps.sandbox is None:
        from agentteams._sandbox_profiles import available as sandbox
    else:
        sandbox = deps.sandbox
    if sandbox() != "seatbelt":
        raise ReviewOff("no usable Seatbelt here (sandbox-exec can't apply a profile; it can't nest)")
    try:
        check_executable(SANDBOX_EXEC, None)
    except FetchError as exc:
        raise ReviewOff(f"sandbox-exec: {exc}") from exc
    goose = check_goose_record(cfg, state_dir) if record else check_pinned_goose(cfg)
    provider = PROVIDERS[cfg["reviewer"]["provider"]]
    if not provider.key_env:
        return goose, None
    try:
        key = (deps.read_key or (lambda p: read_key(p, platform=deps.platform, session=deps.session)))(provider.name)
    except KeyUnavailable as exc:
        raise ReviewOff(str(exc)) from exc
    return goose, key


def reviewer_problems(cfg: dict[str, Any], state_dir: Path, data: dict[str, Any],
                      platform: str | None = None) -> list[str]:
    """The reviewer's health problems, for ``health`` (nothing when it is off in the config).

    Args:
        cfg: The validated config.
        state_dir: The state directory.
        data: The loaded state.
        platform: ``sys.platform`` (default the running one).

    Returns:
        Lines naming why review is off: the platform (macOS only, and why), no Goose pin, a withdrawn or unvetted Goose,
        no selftest record for the pinned Goose, provider and model, or the reason the last poll recorded.

    Raises:
        Nothing.
    """
    if not cfg["reviewer"]["enabled"]:
        return []
    if (sys.platform if platform is None else platform) != "darwin":
        return [f"the reviewer is off: {MACOS_ONLY}"]
    if cfg["reviewer"]["goose"] is None:
        return ["the reviewer is off: Goose is not pinned (run install)"]
    if (why := goose_refusal(cfg["reviewer"]["goose"]["version"])) is not None:
        return [f"the reviewer is off: Goose {cfg['reviewer']['goose']['version']} may not review: {why}"]
    if not record_matches(cfg, read_record(state_dir)):
        return [("the reviewer is off: the selftest has not passed for the pinned Goose, provider and model "
                 "(run selftest)")]
    off = (data.get("reviewer") or {}).get("off")
    return [f"the reviewer is off: {clean_line(off, 300)}"] if off else []
