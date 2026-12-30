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
record of the previous :data:`LAST_GOOD_DAYS` days, used only while nothing about the worktree has changed since
(:func:`mirror_problem`: nothing inside the mirror is trusted), and labelled stale. Anything else (no key, a missing
or symlinked directory, a refused last good mirror) scans the checkout as before, and the freshness row says which
was read and why. ``verify`` re-scans fresh mirrors only (:func:`mirror_for`).
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import os
import subprocess
import sys
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import Any, NamedTuple

from agentteams.vulnscan import engine, paths
from agentteams.vulnscan.report import Report

COMMANDS = ("mirror",)
STAMP_DIR = "scan-mirrors"
#: Days back the daily scan looks for a mirror's last ``ok`` record when today's refresh did not succeed.
LAST_GOOD_DAYS = 7
_GIT_TIMEOUT = 60   # seconds for each read-only git query of a last-good mirror
_MAX_STAMP_BYTES = 4 << 20   # a day's refresh record (one line per checkout)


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


class Choices(NamedTuple):
    """The daily scan's mirror choices for a run (:func:`choose_all`)."""

    mirrors: dict[Path, MirrorChoice | None]   # checkout -> what it is scanned from (None: the checkout)
    refused: dict[Path, str]                   # checkout -> why its last good mirror was refused
    moved: dict[Path, str]                     # checkout -> its last good mirror moved / unreadable (:func:`recheck`)
    tally: str                                 # the summary's line (:func:`tally`); "" with scan_mirror off


def last_good(cfg: dict[str, Any], root: Path, day: str) -> tuple[MirrorChoice | None, str]:
    """Return the mirror as of its most recent ``ok`` record before ``day``, if nothing about it has changed since.

    Only the most recent ``ok`` record of the previous :data:`LAST_GOOD_DAYS` days counts, and the mirror must pass
    every check of :func:`mirror_problem`: nothing inside the mirror is trusted.

    Args:
        cfg: Daily config (``scan_mirror``).
        root: The checkout.
        day: The run's date, ``YYYY-MM-DD``.

    Returns:
        ``(choice, "")``; ``(None, "")`` when ``scan_mirror`` is off, the directory is not real or there is no ``ok``
        record; ``(None, reason)`` when the record exists but the mirror is refused, or ``day`` is not a date.
    """
    mirror = _mirror_dir(cfg, root)
    try:
        start = _dt.date.fromisoformat(day)
    except ValueError:
        return None, f"the run date {day[:20]!r} is not YYYY-MM-DD"
    for back in range(1, LAST_GOOD_DAYS + 1) if mirror is not None else ():
        as_of = (start - _dt.timedelta(days=back)).isoformat()
        state = _state(read_stamp(as_of), root)
        if state.startswith("ok "):
            sha = state[3:].strip()
            why = mirror_problem(root, mirror, sha)
            return (None, why) if why else (MirrorChoice(mirror, False, sha, as_of), "")
    return None, ""


def _worktree_shape(root: Path, mirror: Path) -> str:
    """Return why ``mirror`` is not a plain linked worktree of the checkout ``root``, or "" (no git is run).

    The refresh job makes the mirror with ``git worktree add`` from the checkout, so ``mirror/.git`` must be a
    regular file, and :func:`agentteams.gitdirs.git_dirs` (pointer files read without following a link, size-capped,
    regular files only; the worktree's own ``gitdir`` back-pointer must name this ``.git``) must find its git
    directory at ``<root>/.git/worktrees/<id>`` and its common directory at ``<root>/.git``. The checkout's object
    store may not borrow objects (``objects/info/alternates``).
    """
    from agentteams import gitdirs   # lazy: only the last-good path reads pointers

    common = root / ".git"
    if common.is_symlink() or not common.is_dir():
        return "the checkout's .git is not a directory"
    link = mirror / ".git"
    if link.is_symlink() or not link.is_file():
        return "its .git is not a worktree link file"
    try:
        found = gitdirs.git_dirs(mirror)
    except (gitdirs.GitDirError, OSError) as exc:
        return f"its worktree link is refused ({type(exc).__name__})"
    if found is None or found[0].parent != (common / "worktrees").resolve():
        return "its .git does not point into the checkout's .git/worktrees"
    if found[1] != common.resolve():
        return "its worktree's commondir is not the checkout's .git"
    if os.path.lexists(common / "objects" / "info" / "alternates"):
        return "the checkout's object store has alternates"
    return ""


def _gitlink_problem(mirror: Path, entries: list[str]) -> str:
    """Return why a submodule (gitlink, mode 160000) path of ``ls-files -v -s -z`` is not an empty real folder, or "".

    ``status --ignore-submodules=all`` and ``ls-files --others`` never look inside a gitlink path, but the scanner
    reads the manifests there.
    """
    for entry in entries:
        meta, _, rel = entry.partition("\t")
        if meta.split(" ")[1:2] != ["160000"]:
            continue
        where = mirror / rel
        if where.is_symlink() or (where.exists() and not (where.is_dir() and not any(where.iterdir()))):
            return "a submodule folder in it is not empty"
    return ""


def mirror_problem(root: Path, mirror: Path, sha: str) -> str:
    """Return why ``mirror`` may not be scanned as the checkout's last good mirror at ``sha``, or "".

    In order: ``sha`` is a full commit id; the mirror is a plain linked worktree of ``root`` (no git run,
    :func:`_worktree_shape`); its git config passes :func:`.fix.git_config_problem` before any other git runs there
    (a ``filter`` driver would run under ``git status``); it is the top of its worktree at exactly ``sha``; no index
    entry is skip-worktree or assume-unchanged (either hides an edit from ``status``); every submodule (gitlink)
    folder is empty; no tracked file differs (submodules ignored, so no git runs inside them); and no untracked file
    exists, ignored files included, since the scanner reads every manifest on disk.

    Args:
        root: The checkout.
        mirror: Its mirror directory (:func:`_mirror_dir`).
        sha: The commit the last ``ok`` record names.

    Returns:
        A short reason, or "" (the mirror may be scanned).
    """
    from agentteams.vulnscan import executor, fix   # lazy: hardened, read-only git; fix imports the executor

    if len(sha) not in (40, 64) or any(c not in "0123456789abcdef" for c in sha):
        return "its record names no commit id"
    if why := _worktree_shape(root, mirror):
        return why
    if why := fix.git_config_problem(mirror):
        return f"its git config: {why[:120]}"

    def q(*args: str) -> subprocess.CompletedProcess:
        return executor.query_git(mirror, *args, timeout=_GIT_TIMEOUT)

    try:
        top = q("rev-parse", "--show-toplevel", "HEAD")
        lines = top.stdout.split("\n") if top.returncode == 0 else []
        if len(lines) < 2 or Path(lines[0]).resolve() != mirror.resolve():
            return "git does not read it as its own worktree"
        if lines[1] != sha:
            return f"it moved from {sha[:8]} to {lines[1][:8]}"
        flags = q("ls-files", "-v", "-s", "-z")
        entries = [e for e in flags.stdout.split("\0") if e] if flags.returncode == 0 else []
        if flags.returncode or any(e[:1] == "S" or e[:1].islower() for e in entries):
            return "an index entry is skip-worktree or assume-unchanged"
        if why := _gitlink_problem(mirror, entries):
            return why
        dirty = q("status", "--porcelain", "--untracked-files=no", "--ignore-submodules=all")
        if dirty.returncode or dirty.stdout.strip():
            return "a tracked file was changed"
        extra = q("ls-files", "--others", "--directory", "-z")
        if extra.returncode or extra.stdout.strip("\0"):
            return "it has untracked files"
    except (OSError, ValueError, subprocess.SubprocessError):   # a hung, missing or unconfinable git
        return "git could not be run in it"
    return ""


def choose_all(cfg: dict[str, Any], roots: Iterable[Path], day: str) -> Choices:
    """Return the daily scan's mirror for each checkout: fresh today, else the last good one, else the checkout.

    Args:
        cfg: Daily config (``scan_mirror``).
        roots: The checkouts to scan.
        day: The run's date, ``YYYY-MM-DD``.

    Returns:
        The choices, the reasons a last good mirror was refused, and the summary's tally line.
    """
    record = read_stamp(day)
    out = Choices({}, {}, {}, "")
    for root in roots:
        fresh = mirror_for(cfg, root, day)
        if fresh is not None:
            out.mirrors[root] = MirrorChoice(fresh, True, _state(record, root)[3:].strip(), day)
            continue
        out.mirrors[root], why = last_good(cfg, root, day)
        if why:
            out.refused[root] = why
    return out._replace(tally=tally(out.mirrors, record) if cfg.get("scan_mirror") else "")


def recheck(choices: Choices, root: Path) -> None:
    """At the end of the run, note when the checkout's last good mirror no longer sits at its chosen commit.

    The checks of :func:`mirror_problem` ran before the scans; this reads HEAD once more after them.

    Args:
        choices: :func:`choose_all`'s result (``moved`` is updated: ``root`` -> what was seen).
        root: The checkout.

    Returns:
        None.
    """
    from agentteams.vulnscan import executor   # lazy

    c = choices.mirrors.get(root)
    if c is None or c.fresh:
        return
    try:
        head = executor.query_git(c.path, "rev-parse", "HEAD", timeout=_GIT_TIMEOUT)
        seen = head.stdout.strip() if head.returncode == 0 else ""
    except (OSError, ValueError, subprocess.SubprocessError):
        seen = ""
    if not seen:
        choices.moved[root] = "HEAD unreadable by the end of the run"
    elif seen != c.sha:
        choices.moved[root] = "moved by the end of the run"


def tally(choices: dict[Path, MirrorChoice | None], record: dict[str, str]) -> str:
    """Return the summary's line counting today's refreshes and what each checkout was scanned from.

    Args:
        choices: :attr:`Choices.mirrors`.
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


def label(cfg: dict[str, Any], choices: Choices, root: Path) -> str:
    """Return the freshness row's *Scanned* cell for the checkout ``root``.

    Args:
        cfg: Daily config (``scan_mirror``).
        choices: :func:`choose_all`'s result.
        root: The checkout.

    Returns:
        ``mirror `<name>```; ``mirror `<name>` (stale: last refreshed <date>, <sha8>)``, with ``; moved by the end of
        the run`` (or ``; HEAD unreadable by the end of the run``) from :func:`recheck`; with ``scan_mirror`` set, ``checkout (last good mirror refused:
        <reason>)`` or ``checkout (no mirror refreshed in 7 days)``; else ``checkout``.
    """
    choice = choices.mirrors.get(root)
    if choice is not None:
        moved = f"; {choices.moved[root]}" if root in choices.moved else ""
        stale = "" if choice.fresh else f" (stale: last refreshed {choice.as_of}, {choice.sha[:8]}{moved})"
        return f"mirror `{choice.path.name}`{stale}"
    if not cfg.get("scan_mirror"):
        return "checkout"
    if why := choices.refused.get(root):
        return f"checkout (last good mirror refused: {why})"
    if _mirror_dir(cfg, root) is None:
        return "checkout (mirror directory missing; run `vulnscan mirror sync --enroll-missing`)"
    return f"checkout (no mirror refreshed in {LAST_GOOD_DAYS} days)"


def record_fields(choice: MirrorChoice | None) -> dict[str, str]:
    """Return what ``repos-<name>.json`` adds for a checkout scanned from ``choice``.

    Args:
        choice: The checkout's :attr:`Choices.mirrors` entry.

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
    from agentteams.atomicio import read_regular_nofollow   # a FIFO or a link there must never hang or redirect a run

    try:
        record = json.loads(read_regular_nofollow(path or stamp_path(day), _MAX_STAMP_BYTES))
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


# ---------------------------------------------------------------- diagnostics & idempotent mirror sync

def write_stamp(day: str, updates: dict[str, str]) -> Path:
    """Merge ``updates`` into ``<state>/scan-mirrors/<day>.json`` atomically (preserving other entries).

    Args:
        day: ``YYYY-MM-DD``.
        updates: Mapping of checkout path -> ``"ok <sha>"`` or ``"failed <reason>"``.

    Returns:
        The stamp path written.
    """
    path = stamp_path(day)
    path.parent.mkdir(parents=True, exist_ok=True)
    record = read_stamp(day)
    record.update(updates)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(path)
    return path


def resolve_default_ref(root: Path) -> tuple[str, str]:
    """Return ``(ref_name, commit_sha)`` for ``root``'s remote default branch (``origin/HEAD``, ``origin/main``,
    ``origin/master``), or ``("", "")`` when none resolves.

    Handles both ``main`` and ``master`` repositories even when ``refs/remotes/origin/HEAD`` was never set locally.
    """
    from agentteams.vulnscan import executor

    sym = executor.query_git(root, "symbolic-ref", "--quiet", "refs/remotes/origin/HEAD", timeout=_GIT_TIMEOUT)
    candidates: list[str] = []
    if sym.returncode == 0 and sym.stdout.strip():
        candidates.append(sym.stdout.strip())
    candidates.extend(("refs/remotes/origin/main", "refs/remotes/origin/master"))
    for ref in dict.fromkeys(candidates):
        rev = executor.query_git(root, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}", timeout=_GIT_TIMEOUT)
        sha = rev.stdout.strip() if rev.returncode == 0 else ""
        if len(sha) in (40, 64) and all(c in "0123456789abcdef" for c in sha):
            return ref, sha
    return "", ""


def diagnose(cfg: dict[str, Any], roots: Iterable[Path], day: str) -> list[dict[str, str]]:
    """Return a per-root mirror diagnostic for every checkout in ``roots``.

    Each item contains ``root``, ``state`` (``fresh`` | ``stale`` | ``missing_dir`` | ``failed_today`` |
    ``refused`` | ``unregistered`` | ``not_a_git_repo`` | ``disabled``), and ``detail``.
    """
    name = str(cfg.get("scan_mirror") or "").strip()
    if not name or not valid_name(name):
        return [{"root": str(r), "state": "disabled", "detail": "scan_mirror is not configured"} for r in roots]
    record = read_stamp(day)
    choices = choose_all(cfg, roots, day)
    out: list[dict[str, str]] = []
    for root in roots:
        if not (root / ".git").is_dir() or (root / ".git").is_symlink():
            out.append({"root": str(root), "state": "not_a_git_repo", "detail": "no .git directory"})
            continue
        choice = choices.mirrors.get(root)
        if choice is not None and choice.fresh:
            out.append({"root": str(root), "state": "fresh", "detail": f"ok {choice.sha[:8]} ({day})"})
            continue
        if choice is not None:
            out.append({"root": str(root), "state": "stale",
                        "detail": f"last good {choice.as_of} ({choice.sha[:8]})"})
            continue
        if why := choices.refused.get(root):
            out.append({"root": str(root), "state": "refused", "detail": why})
            continue
        if _mirror_dir(cfg, root) is None:
            out.append({"root": str(root), "state": "missing_dir",
                        "detail": f"missing {root.parent / f'{root.name}.worktrees' / name}"})
            continue
        st = _state(record, root)
        if st.startswith("failed"):
            out.append({"root": str(root), "state": "failed_today", "detail": st})
        else:
            out.append({"root": str(root), "state": "unregistered",
                        "detail": f"mirror directory exists but no ok record in the last {LAST_GOOD_DAYS} days"})
    return out


def sync_one(root: Path, name: str, *, enroll_missing: bool = False, fetch: bool = True) -> dict[str, Any]:
    """Idempotently refresh (or create with ``enroll_missing``) the detached scan mirror for ``root``.

    Args:
        root: Checkout directory.
        name: ``scan_mirror`` worktree name (must satisfy :func:`valid_name` and be non-empty).
        enroll_missing: Create ``<root>.worktrees/<name>`` when absent.
        fetch: Run ``git fetch --quiet --prune origin`` before resolving the default branch.

    Returns:
        ``{"root", "status", "detail"[, "mirror", "ref", "sha"]}`` where ``status`` is one of
        ``"created"``, ``"refreshed"``, ``"missing"``, or ``"failed"``.
    """
    from agentteams.vulnscan import executor, fix

    root = root.expanduser().resolve()
    if not name or not valid_name(name):
        return {"root": str(root), "status": "failed", "detail": f"invalid scan_mirror name: {name!r}"}
    if (root / ".git").is_symlink() or not (root / ".git").is_dir():
        return {"root": str(root), "status": "failed", "detail": "not a git checkout (.git directory missing)"}
    if why := fix.git_config_problem(root):
        return {"root": str(root), "status": "failed", "detail": f"git config refused: {why[:120]}"}
    worktrees = root.parent / f"{root.name}.worktrees"
    mirror = worktrees / name
    if worktrees.is_symlink() or mirror.is_symlink():
        return {"root": str(root), "status": "failed", "detail": "mirror or .worktrees parent is a symlink"}
    existed = mirror.exists()
    if not existed and not enroll_missing:
        return {"root": str(root), "status": "missing",
                "detail": "mirror directory missing (re-run with --enroll-missing)"}
    if existed:
        if not mirror.is_dir():
            return {"root": str(root), "status": "failed", "detail": "mirror path exists and is not a directory"}
        if why := _worktree_shape(root, mirror):
            return {"root": str(root), "status": "failed", "detail": f"existing mirror refused: {why}"}
        dirty = executor.query_git(mirror, "status", "--porcelain", "--untracked-files=all",
                                   "--ignore-submodules=all", timeout=_GIT_TIMEOUT)
        if dirty.returncode or dirty.stdout.strip():
            return {"root": str(root), "status": "failed", "detail": "existing mirror is dirty or unreadable"}
    if fetch:
        remote = executor.query_git(root, "config", "--get", "remote.origin.url", timeout=_GIT_TIMEOUT)
        origin_url = remote.stdout.strip() if remote.returncode == 0 else ""
        if not origin_url:
            return {"root": str(root), "status": "skipped", "detail": "no origin remote configured"}
        use_creds = origin_url.startswith("https://")
        proc = executor.git_proc(root, "fetch", "--quiet", "--prune", "origin", push=use_creds, timeout=120)
        if proc.returncode:
            err = (proc.stderr or proc.stdout or "git fetch failed").strip().splitlines()[-1][:160]
            return {"root": str(root), "status": "failed", "detail": f"fetch failed: {err}"}
    ref, sha = resolve_default_ref(root)
    if not sha:
        return {"root": str(root), "status": "failed",
                "detail": "cannot resolve origin/HEAD, origin/main, or origin/master"}
    if not existed:
        worktrees.mkdir(parents=True, exist_ok=True)
        add = executor.git_proc(root, "worktree", "add", "--quiet", "--detach", str(mirror), sha, timeout=120)
        if add.returncode:
            err = (add.stderr or add.stdout or "git worktree add failed").strip().splitlines()[-1][:160]
            return {"root": str(root), "status": "failed", "detail": f"worktree add failed: {err}"}
        return {"root": str(root), "status": "created", "mirror": str(mirror), "ref": ref, "sha": sha,
                "detail": f"created mirror at {ref} ({sha[:8]})"}
    co = executor.git_proc(mirror, "checkout", "--quiet", "--detach", sha, timeout=120)
    if co.returncode:
        err = (co.stderr or co.stdout or "git checkout failed").strip().splitlines()[-1][:160]
        return {"root": str(root), "status": "failed", "detail": f"checkout failed: {err}"}
    return {"root": str(root), "status": "refreshed", "mirror": str(mirror), "ref": ref, "sha": sha,
            "detail": f"refreshed mirror at {ref} ({sha[:8]})"}


def sync_all(cfg: dict[str, Any], *, day: str = "", enroll_missing: bool = False,
             fetch: bool = True) -> dict[str, Any]:
    """Sync scan mirrors for every scanned effective root and update today's stamp file.

    Args:
        cfg: Daily config (``scan_mirror`` must be set).
        day: ``YYYY-MM-DD`` (defaults to today's local date).
        enroll_missing: Create missing detached worktrees for enrolled roots that lack a mirror.
        fetch: Fetch ``origin`` before updating each mirror.

    Returns:
        Summary dict with ``day``, ``scan_mirror``, ``created``, ``refreshed``, ``missing``, ``failed``, ``results``.
    """
    from agentteams.vulnscan import coverage, registry

    day = day or _dt.date.today().isoformat()
    name = str(cfg.get("scan_mirror") or "").strip()
    if not name or not valid_name(name):
        raise ValueError("scan_mirror is not set (or invalid) in vulnscan.json")
    entries = registry.load()
    specs = [s for s in coverage.effective_roots(cfg, entries) if s.scanned and s.path.is_dir()]
    results: list[dict[str, Any]] = []
    updates: dict[str, str] = {}
    for spec in specs:
        res = sync_one(spec.path, name, enroll_missing=enroll_missing, fetch=fetch)
        results.append(res)
        if res["status"] in ("created", "refreshed"):
            updates[res["root"]] = f"ok {res['sha']}"
        elif res["status"] == "failed":
            updates[res["root"]] = f"failed {res['detail']}"
    if updates:
        write_stamp(day, updates)
    return {
        "day": day,
        "scan_mirror": name,
        "created": sum(1 for r in results if r["status"] == "created"),
        "refreshed": sum(1 for r in results if r["status"] == "refreshed"),
        "missing": sum(1 for r in results if r["status"] == "missing"),
        "skipped": sum(1 for r in results if r["status"] == "skipped"),
        "failed": sum(1 for r in results if r["status"] == "failed"),
        "results": results,
    }


def register(sub: Any) -> None:
    """Register the ``mirror`` CLI subcommand (``mirror status`` and ``mirror sync``)."""
    sp = sub.add_parser("mirror", help="inspect or sync scan mirrors for enrolled repositories")
    sp.add_argument("action", choices=("status", "sync"))
    sp.add_argument("--enroll-missing", action="store_true",
                    help="sync: create detached scan mirrors for enrolled repos that lack one")
    sp.add_argument("--no-fetch", action="store_true",
                    help="sync: resolve local refs without fetching origin")
    sp.add_argument("--day", default="", help="YYYY-MM-DD stamp date (default: today)")
    sp.add_argument("--json", action="store_true", help="emit JSON output")


def dispatch(args: argparse.Namespace, load_cfg: Callable[[], dict[str, Any]]) -> int:
    """Run ``python -m agentteams.vulnscan mirror status|sync``."""
    from agentteams.vulnscan import coverage, registry

    try:
        cfg = load_cfg()
    except (OSError, ValueError) as exc:
        print(f"config unusable: {exc}", file=sys.stderr)
        return 2
    day = args.day or _dt.date.today().isoformat()
    if args.action == "status":
        try:
            entries = registry.load()
        except (OSError, ValueError) as exc:
            print(f"registry unreadable: {exc}", file=sys.stderr)
            return 2
        roots = [s.path for s in coverage.effective_roots(cfg, entries) if s.scanned and s.path.is_dir()]
        rows = diagnose(cfg, roots, day)
        if args.json:
            print(json.dumps({"day": day, "scan_mirror": cfg.get("scan_mirror", ""), "mirrors": rows}, indent=2))
        else:
            for r in rows:
                print(f"{r['state']:14s}  {r['root']}  {r['detail']}")
        return 0
    try:
        summary = sync_all(cfg, day=day, enroll_missing=bool(args.enroll_missing), fetch=not bool(args.no_fetch))
    except (OSError, ValueError) as exc:
        print(f"mirror sync failed: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        for r in summary["results"]:
            print(f"{r['status']:10s}  {r['root']}  {r['detail']}")
        print(f"Scan mirrors ({summary['day']}): {summary['created']} created, {summary['refreshed']} refreshed, "
              f"{summary['missing']} missing, {summary['skipped']} skipped, {summary['failed']} failed")
    return 1 if summary["failed"] else 0
