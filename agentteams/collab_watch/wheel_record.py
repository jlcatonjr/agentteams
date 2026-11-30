"""wheel_record.py — hold a non-editable (wheel) install's package copy to its dist-info ``RECORD``.

Outside a git checkout, the installer snapshots ``agentteams`` from site-packages. :func:`check_package_record` finds
the distribution whose ``*.dist-info`` sits beside that very package directory (``importlib.metadata.distributions``
searched in the package's parent only, then confirmed by locating ``agentteams/__init__.py``), reads its ``RECORD``
itself (never the ``SOURCES.txt`` fallback ``Distribution.files`` would use), and returns each package file's
``sha256=`` value as a :class:`agentteams.collab_watch.snapshot.PackageSource` of kind ``record``.
:func:`agentteams.collab_watch.snapshot.copy_package` then compares the bytes it reads once, before writing them.

Refused: no distribution or more than one, no ``RECORD``, and a package entry (bytecode aside) with no sha256 hash.
``copy_package`` refuses a copied file ``RECORD`` doesn't list, a hash mismatch, and a listed file missing on disk.

``agentteams.cli.signer_location._record_mismatches`` reads the same data for the signer's install-location check,
but it skips hashless and missing entries and reads after the fact, so it isn't reused here.

**Disclosed limit.** ``RECORD`` is written by the installer (pip) into the same site directory. It proves the files
weren't changed after install, not that the wheel is genuine: install from a hash-pinned wheel
(``pip install --require-hashes``) for that. Integrity-pinned. Stdlib only.
"""

from __future__ import annotations

import csv
import io
from importlib import metadata
from pathlib import Path

from agentteams.collab_watch.snapshot import SKIP_DIRS, SKIP_SUFFIXES, PackageSource, SnapshotError

PACKAGE = "agentteams"


def _is_bytecode(rel: str) -> bool:
    return rel.endswith(SKIP_SUFFIXES) or any(part in SKIP_DIRS for part in rel.split("/"))


def check_package_record(package_dir: Path) -> PackageSource:
    """The dist-info ``RECORD`` digests a wheel install's package copy must match.

    Args:
        package_dir: The ``agentteams`` package directory being copied (not in a git checkout).

    Returns:
        A ``record`` source mapping each package file (relative to *package_dir*, bytecode excluded) to its
        ``RECORD`` sha256.

    Raises:
        SnapshotError: No distribution beside *package_dir* owns it (or more than one does), its ``RECORD`` is missing
            or unreadable, or a package entry has no sha256 hash.
    """
    package_dir = Path(package_dir).resolve()
    owners = []
    if package_dir.name != PACKAGE:
        raise SnapshotError(f"{package_dir} is not an installed {PACKAGE} package directory")
    # locate_file only joins paths, so every distribution in a shared site-packages would "own" the package. A
    # distribution owns it only when its RECORD lists the package's __init__.py (@security, cbd52af9 condition 1).
    for dist in metadata.distributions(path=[str(package_dir.parent)]):
        record = dist.read_text("RECORD")
        if record is None:
            continue
        listed = {row[0] for row in csv.reader(io.StringIO(record)) if row}
        if f"{PACKAGE}/__init__.py" in listed:
            owners.append(dist)
    if len(owners) != 1:
        raise SnapshotError(f"{package_dir} is not in a git checkout, and {len(owners)} installed distributions with "
                            "a RECORD own it (need exactly one); install from a wheel or a clean checkout")
    dist = owners[0]
    label = f"the dist-info RECORD of {dist.metadata['Name']} {dist.version}"
    blobs: dict[str, str] = {}
    for row in csv.reader(io.StringIO(dist.read_text("RECORD") or "")):
        if not row or not row[0].startswith(PACKAGE + "/"):
            continue
        rel = row[0][len(PACKAGE) + 1:]
        if _is_bytecode(rel):
            continue
        algo, _, value = (row[1] if len(row) > 1 else "").partition("=")
        if algo != "sha256" or not value:
            raise SnapshotError(f"{PACKAGE}/{rel} has no sha256 hash in {label}; it can't be checked")
        blobs[rel] = value
    if not blobs:
        raise SnapshotError(f"{label} lists no {PACKAGE}/ files")
    return PackageSource(None, blobs, "record", label)
