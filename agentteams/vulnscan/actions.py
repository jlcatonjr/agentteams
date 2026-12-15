"""GitHub Actions workflow scanning: OSV ``GitHub Actions`` advisories and mutable-ref checks.

Reads ``.github/workflows/*.yml`` and ``.yaml`` files with a bounded stdlib line reader (no YAML
dependency):

- extracts ``uses: owner/repo[@ref]`` and ``uses: owner/repo/path[@ref]`` references;
- skips local actions (``./...``) and container actions (``docker://...``);
- flags expressions (``${{ ... }}``) or missing ``@ref`` as notes, never silently clean;
- emits ``("GitHub Actions", "owner/repo", version)`` dependencies for OSV querying (catching
  ``GHSA-*`` and ``MAL-*`` supply-chain advisories);
- flags non-SHA mutable refs (e.g. ``@v4``, ``@main``) as LOW ``action`` findings ("unpinned
  GitHub Action ref: mutable tag or branch; pin to a 40-char commit SHA").
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from agentteams.vulnscan.manifests import Dep
from agentteams.vulnscan.report import Finding, Report

#: Largest workflow file read; a bigger one is reported unscannable.
MAX_BYTES = 1 << 20
#: Action references read per workflow file; the rest are noted.
MAX_REFS = 256

_USES = re.compile(r"^\s*(?:-\s+)?uses\s*:\s*(.+?)\s*$")
_REPO = re.compile(r"^[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}$")
_REF = re.compile(r"^[A-Za-z0-9._/+-]{1,128}$")
_SHA40 = re.compile(r"^[0-9a-fA-F]{40}$")
_SEMVER_TAG = re.compile(r"^v?(\d+(?:\.\d+){0,2}(?:-[0-9A-Za-z.-]+)?)$")


@dataclass(frozen=True)
class ActionRef:
    """One external ``uses:`` reference in a GitHub Actions workflow."""

    repo: str          # "owner/repo"
    ref: str           # raw ref after "@"
    line: int          # 1-based line number
    pinned_sha: bool   # True when ref is a 40-hex commit SHA


@dataclass
class _Scan:
    refs: list[ActionRef] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def is_workflow(path: Path) -> bool:
    """Return True when ``path`` is a GitHub Actions workflow file (``.github/workflows/*.y(a)ml``)."""
    return (
        path.suffix.lower() in (".yml", ".yaml")
        and path.parent.name == "workflows"
        and path.parent.parent.name == ".github"
    )


def _read(path: Path, scan: _Scan) -> list[str] | None:
    try:
        with path.open("rb") as fh:
            data = fh.read(MAX_BYTES + 1)
    except OSError as exc:
        scan.notes.append(f"could not read: {type(exc).__name__}")
        return None
    if len(data) > MAX_BYTES:
        scan.notes.append(f"larger than {MAX_BYTES} bytes: workflow actions not scanned")
        return None
    if b"\0" in data:
        scan.notes.append("binary content: workflow actions not scanned")
        return None
    try:
        return [ln.removesuffix("\r") for ln in data.decode("utf-8").split("\n")]
    except UnicodeDecodeError:
        scan.notes.append("not UTF-8 text: workflow actions not scanned")
        return None


def _strip_comment(value: str) -> str:
    value = value.strip()
    if value and value[0] in ("'", '"'):
        q = value[0]
        end = value.find(q, 1)
        return value[1:end].strip() if end > 0 else value.strip(q).strip()
    return re.split(r"\s+#", value, maxsplit=1)[0].strip()


def refs(path: Path) -> tuple[list[ActionRef], list[str]]:
    """Extract external ``uses:`` references from one GitHub Actions workflow file.

    Args:
        path: Path to a ``.github/workflows/*.y(a)ml`` file.

    Returns:
        ``(action_refs, notes)``. Never raises.
    """
    scan = _Scan()
    lines = _read(path, scan)
    if lines is None:
        return scan.refs, scan.notes
    for i, raw in enumerate(lines, 1):
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        m = _USES.fullmatch(raw)
        if not m:
            continue
        spec = _strip_comment(m.group(1))
        if not spec or spec.startswith(("./", "../", "docker://")):
            continue
        if "${{" in spec:
            scan.notes.append(f"line {i}: action uses an expression: not scanned")
            continue
        if len(scan.refs) >= MAX_REFS:
            if not any(n.startswith("more than") for n in scan.notes):
                scan.notes.append(f"more than {MAX_REFS} action references: the rest not scanned")
            continue
        if "@" not in spec:
            scan.notes.append(f"line {i}: action ref without @version: not scanned")
            continue
        path_part, _, ref = spec.partition("@")
        parts = path_part.split("/")
        if len(parts) < 2:
            scan.notes.append(f"line {i}: unusual action reference: not scanned")
            continue
        repo = f"{parts[0]}/{parts[1]}"
        if not _REPO.fullmatch(repo) or not _REF.fullmatch(ref):
            scan.notes.append(f"line {i}: unusual action reference: not scanned")
            continue
        scan.refs.append(ActionRef(repo=repo, ref=ref, line=i, pinned_sha=bool(_SHA40.fullmatch(ref))))
    return scan.refs, scan.notes


def scan_workflow(path: Path, rel: str, target: str, report: Report) -> list[Dep]:
    """Scan one GitHub Actions workflow file: return OSV dependencies and record unpinned-ref findings.

    Args:
        path: Workflow file on disk.
        rel: Path relative to the scan root.
        target: Repository label for findings.
        report: Report to extend with unpinned-ref ``action`` findings and any coverage notes.

    Returns:
        List of ``Dep("GitHub Actions", repo, version, "runtime", f"{rel}:{line}")`` for OSV querying.
    """
    action_refs, notes = refs(path)
    deps: list[Dep] = []
    for ref in action_refs:
        loc = f"{rel}:{ref.line}"
        if not ref.pinned_sha:
            report.findings.append(Finding(
                kind="action",
                target=target,
                name=ref.repo,
                version=ref.ref,
                ecosystem="GitHub Actions",
                scope="runtime",
                severity=1,
                locations=[loc],
                detail="unpinned GitHub Action ref: mutable tag or branch; pin to a 40-char commit SHA",
            ))
            m = _SEMVER_TAG.fullmatch(ref.ref)
            ver = m.group(1) if m else ref.ref
            deps.append(Dep("GitHub Actions", ref.repo, ver, "runtime", loc))
        else:
            deps.append(Dep("GitHub Actions", ref.repo, ref.ref, "runtime", loc))
    if notes:
        report.unscannable.append((rel, "; ".join(notes)))
    return deps
