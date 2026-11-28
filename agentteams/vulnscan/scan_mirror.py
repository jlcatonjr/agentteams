"""Scan mirrors: read a repository's default branch from a detached worktree, and report it under the checkout.

The daily scan reads each root's working tree and never fetches, so a checkout kept on an old feature branch is
scanned as it was weeks ago: its findings are stale, and the fix plans built from it (which ``retry_guard`` keys holds
on) do not change until someone pulls. With the config key ``scan_mirror`` set to a worktree name (for example
``"vulnscan-mirror"``), the scan reads ``<repo>.worktrees/<name>`` instead, a detached worktree that an operator job
moves to ``origin/HEAD`` before the scan, and every result (findings, fix plans, the freshness row) stays named
after the checkout, so handoffs, holds and the executor see the repository they always saw.

The refresh job records each day in ``<state>/scan-mirrors/<YYYY-MM-DD>.json``: a checkout path maps to
``"ok <sha>"`` (or ``"failed <reason>"``). The daily scan reads the mirror when today's record says ``ok``. When it
does not (a failed fetch, no record), the daily scan reads the **last good** mirror instead: the most recent ``ok``
record of the previous :data:`LAST_GOOD_DAYS` days, used only while the worktree still sits, clean, at that commit
(:func:`last_good`), and labelled stale. Anything else (no key, a missing or symlinked directory, a worktree moved or
edited since its last ``ok``) scans the checkout as before, and the freshness row says which was read. ``verify``
re-scans fresh mirrors only (:func:`mirror_for`).
"""

from __future__ import annotations

import datetime as _dt
import json
import subprocess
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any, NamedTuple

from agentteams.vulnscan import engine, paths
from agentteams.vulnscan.report import Report

STAMP_DIR = "scan-mirrors"
#: Days back the daily scan looks for a mirror's last ``ok`` record when today's refresh did not succeed.
LAST_GOOD_DAYS = 7
_GIT_TIMEOUT = 60   # seconds for each read-only git query of a last-good mirror


class MirrorChoice(NamedTuple):
    """The mirror the daily scan reads for one checkout: fresh today, or the last good one (stale)."""

    path: Path
    fresh: bool
    sha: str
    as_of: str


def stamp_path(day: str) -> Path:
    """Return the refresh job's record for ``day``.

    Args:
        day: ``YYYY-MM-DD`` (the run's local date).

    Returns:
        ``<state>/scan-mirrors/<day>.json``.
    """
    return paths.state_dir() / STAMP_DIR / f"{day}.json"


def valid_name(name: object) -> bool:
    """Return whether ``name`` is a usable worktree name for ``scan_mirror`` ("" = off is valid too).

    Args:
        name: The config value.

    Returns:
        True for "" or a single path component (no ``/`` or ``\\``, not ``.`` or ``..``).
    """
    return isinstance(name, str) and name not in {".", ".."} and "/" not in name and "\\" not in name


def _mirror_dir(cfg: dict[str, Any], root: Path) -> Path | None:
    """Return ``<root>.worktrees/<scan_mirror>`` when the key names a worktree and the directory is real, else None."""
    name = str(cfg.get("scan_mirror") or "").strip()
    if not name or not valid_name(name):
        return None
    mirror = root.parent / f"{root.name}.worktrees" / name
    if mirror.parent.is_symlink() or mirror.is_symlink() or not mirror.is_dir():
        return None
    return mirror


def _state(record: dict[str, str], root: Path) -> str:
    """Return the record's entry for the checkout ``root`` (as given or resolved), or ""."""
    return record.get(str(root), record.get(str(root.resolve()), ""))


def mirror_for(cfg: dict[str, Any], root: Path, day: str) -> Path | None:
    """Return the mirror to scan for ``root`` today, or None to scan the checkout itself.

    Fresh mirrors only: ``verify`` re-scans with this, so a mirror whose refresh failed is never re-scanned as new.

    Args:
        cfg: Daily config (``scan_mirror``: a worktree name, "" = off).
        root: The checkout (a ``repo_roots`` entry or a registry ``fix_checkout``).
        day: The run's date, ``YYYY-MM-DD``.

    Returns:
        ``<root>.worktrees/<scan_mirror>`` when the key is set, the directory is real, and today's record says
        ``ok`` for this checkout; else None.
    """
    mirror = _mirror_dir(cfg, root)
    return mirror if mirror is not None and _state(read_stamp(day), root).startswith("ok ") else None


def last_good(cfg: dict[str, Any], root: Path, day: str) -> MirrorChoice | None:
    """Return the mirror as of its most recent ``ok`` record before ``day``, if it still sits at that commit.

    Only the most recent ``ok`` record of the previous :data:`LAST_GOOD_DAYS` days counts. The mirror must be a real
    directory (as in :func:`mirror_for`), the top of its own git worktree, at exactly that commit, and with no
    tracked file changed: a worktree moved or edited since then is not "last good".

    Args:
        cfg: Daily config (``scan_mirror``).
        root: The checkout.
        day: The run's date, ``YYYY-MM-DD``.

    Returns:
        The stale choice, or None (scan the checkout).
    """
    mirror = _mirror_dir(cfg, root)
    try:
        start = _dt.date.fromisoformat(day)
    except ValueError:
        return None
    for back in range(1, LAST_GOOD_DAYS + 1) if mirror is not None else ():
        as_of = (start - _dt.timedelta(days=back)).isoformat()
        state = _state(read_stamp(as_of), root)
        if state.startswith("ok "):
            sha = state[3:].strip()
            return MirrorChoice(mirror, False, sha, as_of) if _at_commit(mirror, sha) else None
    return None


def _at_commit(mirror: Path, sha: str) -> bool:
    """Return whether ``mirror`` is its own worktree's top, checked out clean at exactly ``sha``."""
    from agentteams.vulnscan import executor   # lazy: hardened, read-only git (no hooks, no fsmonitor)

    if len(sha) not in (40, 64) or any(c not in "0123456789abcdef" for c in sha):
        return False
    try:
        top = executor.query_git(mirror, "rev-parse", "--show-toplevel", "HEAD", timeout=_GIT_TIMEOUT)
        dirty = executor.query_git(mirror, "status", "--porcelain", "--untracked-files=no", timeout=_GIT_TIMEOUT)
    except (OSError, ValueError, subprocess.SubprocessError):   # a hung, missing or unconfinable git
        return False
    lines = top.stdout.split("\n") if top.returncode == 0 else []
    return (len(lines) >= 2 and Path(lines[0]).resolve() == mirror.resolve() and lines[1] == sha
            and dirty.returncode == 0 and not dirty.stdout.strip())


def choose_all(cfg: dict[str, Any], roots: Iterable[Path], day: str,
               rows: list[dict[str, Any]] | None = None) -> dict[Path, MirrorChoice | None]:
    """Return the daily scan's mirror for each checkout: fresh today, else the last good one, else None.

    Args:
        cfg: Daily config (``scan_mirror``).
        roots: The checkouts to scan.
        day: The run's date, ``YYYY-MM-DD``.
        rows: The run's freshness rows (``daily._FRESH``); when ``scan_mirror`` is set, one ``{"mirrors": line}``
            row is added there for the summary (:func:`tally`).

    Returns:
        Checkout -> its choice (None: scan the checkout).
    """
    record, out = read_stamp(day), {}
    for root in roots:
        fresh = mirror_for(cfg, root, day)
        out[root] = (MirrorChoice(fresh, True, _state(record, root)[3:].strip(), day) if fresh is not None
                     else last_good(cfg, root, day))
    if rows is not None and cfg.get("scan_mirror"):
        rows.append({"mirrors": tally(out, record)})
    return out


def tally(choices: dict[Path, MirrorChoice | None], record: dict[str, str]) -> str:
    """Return the summary's line counting today's refreshes and what each checkout was scanned from.

    Args:
        choices: :func:`choose_all`'s result.
        record: Today's refresh record (:func:`read_stamp`).

    Returns:
        ``Scan mirrors: N refreshed today, M failed (scanned from last good: K; from checkout: J)``.
    """
    states = [_state(record, root) for root in choices]
    ok = sum(s.startswith("ok ") for s in states)
    failed = sum(s.startswith("failed") for s in states)
    stale = sum(c is not None and not c.fresh for c in choices.values())
    checkout = sum(c is None for c in choices.values())
    return (f"Scan mirrors: {ok} refreshed today, {failed} failed "
            f"(scanned from last good: {stale}; from checkout: {checkout})")


def label(cfg: dict[str, Any], choice: MirrorChoice | None) -> str:
    """Return the freshness row's *Scanned* cell for a checkout scanned from ``choice``.

    Args:
        cfg: Daily config (``scan_mirror``).
        choice: The checkout's :func:`choose_all` entry.

    Returns:
        ``mirror `<name>```, ``mirror `<name>` (stale: last refreshed <date>, <sha8>)``, ``checkout (no mirror
        refreshed in 7 days)`` (``scan_mirror`` set) or ``checkout``.
    """
    if choice is not None:
        stale = "" if choice.fresh else f" (stale: last refreshed {choice.as_of}, {choice.sha[:8]})"
        return f"mirror `{choice.path.name}`{stale}"
    return f"checkout (no mirror refreshed in {LAST_GOOD_DAYS} days)" if cfg.get("scan_mirror") else "checkout"


def record_fields(choice: MirrorChoice | None) -> dict[str, str]:
    """Return what ``repos-<name>.json`` adds for a checkout scanned from ``choice``.

    Args:
        choice: The checkout's :func:`choose_all` entry.

    Returns:
        ``{"scanned_from": <mirror>, "scanned_from_as_of": <YYYY-MM-DD of its ok record>}``, or {} (the checkout).
    """
    return {"scanned_from": str(choice.path), "scanned_from_as_of": choice.as_of} if choice is not None else {}


def read_stamp(day: str, path: Path | None = None) -> dict[str, str]:
    """Return the refresh job's record for ``day``: checkout path -> ``"ok <sha>"`` or ``"failed <reason>"``.

    Args:
        day: ``YYYY-MM-DD``.
        path: Read this copy of a record instead of :func:`stamp_path` (``verify`` keeps the morning's).

    Returns:
        The record; {} when it is missing, unreadable or not a JSON object (no mirror is then used).
    """
    try:
        record = json.loads((path or stamp_path(day)).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(k): str(v) for k, v in record.items()} if isinstance(record, dict) else {}


def also_under(skips: Iterable[Path], root: Path, mirror: Path) -> list[Path]:
    """Return ``skips`` plus, for each one inside ``root``, the same path inside ``mirror``.

    An exclusion or an opted-out checkout must hold in the mirror exactly as in the checkout.

    Args:
        skips: The operator's resolved exclude paths (or opted-out checkouts).
        root: The checkout.
        mirror: Its mirror.

    Returns:
        The paths, each one inside ``root`` also named under ``mirror``.
    """
    out: list[Path] = []
    base = root.resolve()
    for p in skips:
        out.append(p)
        if p.is_relative_to(base):
            out.append(mirror.resolve() / p.relative_to(base))
    return out


def scan_root(cfg: dict[str, Any], root: Path, mirror: Path | None, exclude: Sequence[Path],
              opted_out: set[Path]) -> Report:
    """Scan one effective root as the daily run does: its fresh mirror when there is one, else the checkout.

    The operator's exclusions and opted-out checkouts hold in the mirror too (:func:`also_under`);
    excluded paths are never read. Findings keep the targets :func:`engine.scan_path` gives them (relative to
    what was scanned); the caller files them under the checkout.

    Args:
        cfg: Daily config (``include_worktrees``, ``unpinned_ranges``).
        root: The checkout (an effective root's path).
        mirror: Its scan mirror for today (:func:`mirror_for`), or None.
        exclude: The operator's resolved exclude paths (:func:`coverage.operator_skips`).
        opted_out: The opted-out checkouts.

    Returns:
        The root's report.

    Raises:
        OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError: The scan stopped.
    """
    return engine.scan_path(mirror or root, include_worktrees=bool(cfg["include_worktrees"]),
                            exclude=also_under(exclude, root, mirror) if mirror else exclude,
                            opted_out=set(also_under(opted_out, root, mirror)) if mirror else opted_out,
                            unpinned_ranges=bool(cfg.get("unpinned_ranges", False)))
