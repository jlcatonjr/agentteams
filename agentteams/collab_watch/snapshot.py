"""snapshot.py — the installed service's read-only snapshot and its sha256 manifest.

The installer (:mod:`agentteams.collab_watch.install`) copies the installed ``agentteams`` package (its schemas
included) into a private virtual environment under the state root, writes the operator's pinned config and the
rendered ``send.sh`` beside it, records every entry in ``MANIFEST.json`` (a sha256 per regular file, the target of each
symlink), and seals the tree read-only: directories 0500, files 0400, ``send.sh`` 0500. The unit runs the snapshot's
own interpreter with ``--snapshot DIR --snapshot-sha256 HEX``, and :func:`verify_snapshot` checks the tree against the
manifest before anything else runs: a changed, missing, added or writable entry, or a manifest whose digest isn't the
one the unit carries, is refused (@security SEC-2026-11-30-collab-watch-design, 7).

**Disclosed limit.** The check runs inside the snapshot it checks, and a user who can edit the snapshot can edit the
unit too. It catches drift and a careless edit, and makes a deliberate one take two coordinated writes; it is not a
barrier against the user the service runs as. The base interpreter the venv links to is recorded, not hashed.

:func:`check_package_source` refuses to snapshot a package that sits in a git checkout with uncommitted, untracked
or ignored files (an editable install), and :func:`copy_package` holds every byte it copies to that commit's blob ids,
so the snapshot is always exactly a recorded commit. Integrity-pinned. Stdlib only.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import stat
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, NamedTuple

from agentteams.atomicio import read_regular_nofollow, write_new_atomic
from agentteams.collab_watch.proc import file_sha256
from agentteams.gitdirs import GitDirError, git_dirs

MANIFEST = "MANIFEST.json"
MAX_MANIFEST_BYTES = 4 << 20
#: Directory and file names never copied out of the package (bytecode the interpreter rebuilds).
SKIP_DIRS = frozenset({"__pycache__"})
SKIP_SUFFIXES = (".pyc", ".pyo")
#: Files sealed executable (0500) rather than 0400.
EXECUTABLE = frozenset({"send.sh"})
_WRITE_BITS = stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH

GitRunner = Callable[[list[str], Path], tuple[int, bytes]]


class SnapshotError(RuntimeError):
    """A snapshot that can't be built, or one that fails its manifest."""


def _entries(root: Path) -> Iterator[tuple[str, Path, os.stat_result]]:
    """Every entry under *root* (not following links), as ``(posix relative path, path, lstat)``, parents first."""
    stack = [root]
    while stack:
        here = stack.pop()
        with os.scandir(here) as it:
            names = sorted(e.name for e in it)
        for name in names:
            path = here / name
            st = os.lstat(path)
            yield path.relative_to(root).as_posix(), path, st
            if stat.S_ISDIR(st.st_mode):
                stack.append(path)


class PackageSource(NamedTuple):
    """The state a package copy must match: each file's expected digest, and where those digests came from.

    ``kind`` is ``"git"`` (``commit`` is ``HEAD``; digests are git blob ids at it) or ``"record"`` (a wheel install;
    digests are the dist-info ``RECORD``'s urlsafe-base64 sha256, see :mod:`agentteams.collab_watch.wheel_record`).
    """

    commit: str | None
    blobs: dict[str, str]
    kind: str = "git"
    label: str = ""

    def digest(self, data: bytes) -> str:
        """The digest of *data* in this source's form.

        Args:
            data: A file's bytes.

        Returns:
            A git blob id, or RECORD's urlsafe-base64 sha256 without padding.

        Raises:
            Nothing.
        """
        if self.kind == "record":
            return base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode("ascii")
        return git_blob_id(data, self.commit or "")

    def where(self) -> str:
        """Name the source in a refusal.

        Returns:
            ``the commit X`` or ``the dist-info RECORD of NAME``.

        Raises:
            Nothing.
        """
        return self.label or f"the commit {(self.commit or '')[:12]}"


def git_blob_id(data: bytes, commit: str) -> str:
    """The git object id of a blob holding *data*, in the repository's object format (read from the commit's length).

    Args:
        data: The file's bytes.
        commit: A commit id from the same repository (40 hex characters for sha1, 64 for sha256).

    Returns:
        The blob id.

    Raises:
        Nothing.
    """
    h = hashlib.sha1(usedforsecurity=False) if len(commit) == 40 else hashlib.sha256()
    h.update(b"blob %d\0" % len(data))
    h.update(data)
    return h.hexdigest()


def copy_package(src: Path, dest: Path, source: PackageSource | None = None) -> int:
    """Copy a package's regular files (no bytecode) into *dest*; a symlink or special file in it is refused.

    The copy holds the real bytes: a link inside the package could point anywhere, so it is refused, not followed.
    With *source*, the bytes actually read and written must be exactly the source's: each file's digest (a git blob
    id at ``HEAD``, or a dist-info ``RECORD`` sha256) must equal the recorded one, and the file set must equal the
    recorded set (bytecode aside). That catches an edit ``git status`` doesn't show
    (``--assume-unchanged``, ``--skip-worktree``) and one made between the status check and the copy.

    Args:
        src: The package directory.
        dest: The new directory to create.
        source: The committed state to match, or None for a package outside any checkout.

    Returns:
        The number of files copied.

    Raises:
        SnapshotError: The package holds a symlink or a special file, or (with *source*) a file that isn't the
            commit's, or misses one of the commit's files.
        OSError: A read or write fails.
    """
    dest.mkdir(mode=0o700)
    count = 0
    skipped: set[str] = set()
    for rel, path, st in _entries(src):
        if any(rel == s or rel.startswith(s + "/") for s in skipped):
            continue
        if stat.S_ISDIR(st.st_mode):
            if path.name in SKIP_DIRS:
                skipped.add(rel)
                continue
            (dest / rel).mkdir(mode=0o700)
        elif stat.S_ISREG(st.st_mode):
            if path.name.endswith(SKIP_SUFFIXES):
                continue
            data = read_regular_nofollow(path, 64 << 20)
            if source is not None and source.blobs.get(rel) != source.digest(data):
                why = "listed with a different hash" if rel in source.blobs else "not listed"
                raise SnapshotError(f"{rel} is not the file recorded in {source.where()} ({why}); the copy must match "
                                    "it (for a checkout, check for --skip-worktree or --assume-unchanged)")
            write_new_atomic((dest / rel).parent, path.name, data, mode=0o600)
            count += 1
        else:
            raise SnapshotError(f"{path} is a symlink or special file; the snapshot copies only real files")
    if source is not None and count != len(source.blobs):
        raise SnapshotError(f"the package on disk is missing files recorded in {source.where()}")
    return count


def check_package_source(package_dir: Path, *, git: GitRunner) -> PackageSource | None:
    """Refuse a package directory in a git checkout unless every file in it is committed.

    An editable install runs straight from a working tree, so the snapshot would hold whatever is on disk. Inside a
    checkout, ``git status --porcelain --ignored --untracked-files=all`` on the package must list nothing but bytecode,
    every tracked file must be a regular file, and the commit and its blob ids are returned so :func:`copy_package` can
    hold the copy to them. A package outside any checkout (a wheel install) is copied as it is.

    Args:
        package_dir: The directory ``agentteams`` is imported from.
        git: Runs ``git ARGS`` in a directory and returns ``(returncode, stdout)``.

    Returns:
        The committed state, or None when the package is not in a checkout.

    Raises:
        SnapshotError: The package has uncommitted, untracked or ignored files or a tracked link or submodule, git
            fails, or a ``.git`` pointer on the way can't be vetted.
    """
    try:
        inside = git_dirs(package_dir)
    except (GitDirError, OSError) as exc:
        raise SnapshotError(f"can't tell whether {package_dir} is in a git checkout ({exc})") from exc
    if inside is None:
        return None
    rc, out = git(["status", "--porcelain=v1", "-z", "--ignored=matching", "--untracked-files=all", "--", "."],
                  package_dir)
    if rc != 0:
        raise SnapshotError(f"git status failed in {package_dir}; can't tell whether the package is committed")
    dirty = [p for p in (r.decode("utf-8", "replace")[3:] for r in out.split(b"\0") if r)
             if not (p.endswith(SKIP_SUFFIXES) or any(f"{d}/" in p or p.endswith(d) for d in SKIP_DIRS))]
    if dirty:
        raise SnapshotError(f"{package_dir} is a git checkout with {len(dirty)} uncommitted, untracked or ignored "
                            f"file(s) (first: {dirty[0]}); commit them, or install from a clean checkout or a wheel")
    rc, out = git(["rev-parse", "HEAD"], package_dir)
    commit = out.decode("ascii", "replace").strip()
    if rc != 0 or len(commit) not in (40, 64):
        raise SnapshotError(f"git rev-parse HEAD failed in {package_dir}")
    rc, out = git(["ls-tree", "-r", "-z", commit, "--", "."], package_dir)
    if rc != 0:
        raise SnapshotError(f"git ls-tree failed in {package_dir}")
    blobs: dict[str, str] = {}
    for rec in (r.decode("utf-8", "surrogateescape") for r in out.split(b"\0") if r):
        info, _, rel = rec.partition("\t")
        mode, kind, oid = info.split(" ")
        if kind != "blob" or mode not in ("100644", "100755"):
            raise SnapshotError(f"{rel} is committed as a link or submodule; the snapshot copies only real files")
        blobs[rel] = oid
    return PackageSource(commit, blobs)


def _record(root: Path) -> dict[str, str]:
    files: dict[str, str] = {}
    for rel, path, st in _entries(root):
        if rel == MANIFEST:
            continue
        if stat.S_ISLNK(st.st_mode):
            files[rel] = "link:" + os.readlink(path)
        elif stat.S_ISREG(st.st_mode):
            files[rel] = file_sha256(path)
        elif stat.S_ISDIR(st.st_mode):
            files[rel] = "dir"
        else:
            raise SnapshotError(f"{path} is a special file")
    return files


def write_manifest(root: Path, meta: dict[str, Any]) -> str:
    """Record every entry under *root* in ``MANIFEST.json`` (0400).

    Args:
        root: The snapshot, fully written and not yet sealed.
        meta: Provenance kept beside the entries (the source commit, the interpreter, the creation time).

    Returns:
        The manifest's own sha256, which the unit carries as ``--snapshot-sha256``.

    Raises:
        SnapshotError: A special file is in the tree.
        OSError: A read or the write fails.
    """
    doc = {"version": 1, **meta, "files": _record(root)}
    data = (json.dumps(doc, indent=1, sort_keys=True) + "\n").encode("utf-8")
    write_new_atomic(root, MANIFEST, data, mode=0o400)
    return hashlib.sha256(data).hexdigest()


def seal(root: Path) -> None:
    """Make the snapshot read-only: files 0400 (``send.sh`` 0500), directories 0500, the root last.

    Symlinks are skipped: ``chmod`` would follow them to the base interpreter.

    Args:
        root: The snapshot.

    Raises:
        OSError: A chmod fails.
    """
    dirs = [root]
    for _rel, path, st in _entries(root):
        if stat.S_ISLNK(st.st_mode):
            continue
        if stat.S_ISDIR(st.st_mode):
            dirs.append(path)
        else:
            os.chmod(path, 0o500 if path.name in EXECUTABLE and path.parent == root else 0o400)
    for d in reversed(dirs):
        os.chmod(d, 0o500)


def verify_snapshot(root: Path, manifest_sha256: str, *, package_dir: Path | None = None) -> dict[str, Any]:
    """Check a sealed snapshot against its manifest before the service runs from it.

    Args:
        root: The snapshot directory (absolute).
        manifest_sha256: The manifest digest the unit carries.
        package_dir: When given, the directory ``agentteams`` was actually imported from, which must be inside
            *root* (so a service started with ``--snapshot`` really runs the snapshot's code).

    Returns:
        The manifest.

    Raises:
        SnapshotError: The root is relative, a symlink, not owned by the user or writable; the manifest's digest
            differs; an entry is changed, missing, added, writable, or a link retargeted; or the running package is
            outside the snapshot.
    """
    root = Path(root)
    if not root.is_absolute():
        raise SnapshotError("the snapshot path must be absolute")
    try:
        st = os.lstat(root)
        if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.geteuid() or st.st_mode & _WRITE_BITS:
            raise SnapshotError(f"{root} is not a sealed directory owned by the current user")
        data = read_regular_nofollow(root / MANIFEST, MAX_MANIFEST_BYTES)
    except (OSError, ValueError) as exc:
        raise SnapshotError(f"the snapshot's manifest can't be read ({exc})") from exc
    if hashlib.sha256(data).hexdigest() != manifest_sha256:
        raise SnapshotError("the snapshot's manifest does not match the digest the unit carries; reinstall")
    manifest = json.loads(data.decode("utf-8"))
    want: dict[str, str] = manifest["files"]
    seen: set[str] = set()
    try:
        for rel, path, est in _entries(root):
            if rel == MANIFEST:
                continue
            expected = want.get(rel)
            if expected is None:
                raise SnapshotError(f"{rel} is not in the snapshot's manifest")
            seen.add(rel)
            # A symlink's own mode bits mean nothing (Linux always shows 0777): compare its target only.
            if stat.S_ISLNK(est.st_mode):
                if expected != "link:" + os.readlink(path):
                    raise SnapshotError(f"{rel}: the link was retargeted")
                continue
            if est.st_mode & _WRITE_BITS:
                raise SnapshotError(f"{rel} is writable; the snapshot was unsealed")
            if stat.S_ISDIR(est.st_mode):
                if expected != "dir":
                    raise SnapshotError(f"{rel}: a directory where the manifest records a file")
            elif not stat.S_ISREG(est.st_mode) or file_sha256(path) != expected:
                raise SnapshotError(f"{rel} does not match the snapshot's manifest")
    except OSError as exc:
        raise SnapshotError(f"the snapshot can't be read ({exc})") from exc
    missing = sorted(set(want) - seen)
    if missing:
        raise SnapshotError(f"{missing[0]} is missing from the snapshot")
    if package_dir is not None and not Path(package_dir).resolve().is_relative_to(root.resolve()):
        raise SnapshotError("--snapshot was given, but agentteams is not running from that snapshot")
    return manifest


def site_packages(venv_dir: Path) -> Path:
    """The snapshot venv's ``site-packages`` for the running interpreter's version.

    Args:
        venv_dir: The venv directory.

    Returns:
        ``venv/lib/pythonX.Y/site-packages``.

    Raises:
        Nothing.
    """
    return venv_dir / "lib" / f"python{sys.version_info[0]}.{sys.version_info[1]}" / "site-packages"
