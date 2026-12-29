"""_build_meta.py — PEP 517 build backend wrapper embedding wheel/sdist git provenance (v1.7.14 G7)."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import re
import subprocess
import tarfile
import zipfile
from pathlib import Path
from typing import Any

from setuptools import build_meta as _orig

from agentteams.git_exec import run_git

_COMMIT_RE = re.compile(r"^[0-9a-f]{7,64}$")
PROVENANCE_ARCNAME = "agentteams/data/_build_provenance.json"

get_requires_for_build_wheel = _orig.get_requires_for_build_wheel
get_requires_for_build_sdist = _orig.get_requires_for_build_sdist
get_requires_for_build_editable = getattr(_orig, "get_requires_for_build_editable", None)
prepare_metadata_for_build_wheel = _orig.prepare_metadata_for_build_wheel
prepare_metadata_for_build_editable = getattr(_orig, "prepare_metadata_for_build_editable", None)
build_editable = getattr(_orig, "build_editable", None)


def _git_out(repo: Path, *args: str) -> str | None:
    try:
        proc = run_git(repo, *args, hardened=True, timeout=10)
    except (OSError, subprocess.SubprocessError, ValueError):
        return None
    return proc.stdout.strip() if proc.returncode == 0 else None


def _collect_provenance(repo: Path) -> dict[str, Any] | None:
    existing = repo / PROVENANCE_ARCNAME
    if (repo / ".git").exists():
        commit = _git_out(repo, "rev-parse", "HEAD")
        if commit and _COMMIT_RE.fullmatch(commit):
            tag = _git_out(repo, "describe", "--tags", "--exact-match", "HEAD") or ""
            status = _git_out(repo, "status", "--porcelain")
            return {
                "kind": "release-wheel",
                "tag": tag,
                "commit": commit,
                "dirty": None if status is None else bool(status),
            }
    if existing.is_file() and not existing.is_symlink():
        try:
            data = json.loads(existing.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if isinstance(data, dict) and _COMMIT_RE.fullmatch(str(data.get("commit") or "")):
            return data
    return None


def _record_hash(raw: bytes) -> str:
    digest = hashlib.sha256(raw).digest()
    return "sha256=" + base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def _inject_wheel_provenance(wheel_path: Path, prov_bytes: bytes) -> None:
    tmp_path = wheel_path.with_suffix(".whl.tmp")
    with zipfile.ZipFile(wheel_path, "r") as zin:
        record_name = next((n for n in zin.namelist() if n.endswith(".dist-info/RECORD")), None)
        with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                if item.filename == PROVENANCE_ARCNAME:
                    continue
                data = zin.read(item.filename)
                if item.filename == record_name:
                    lines = [ln for ln in data.decode("utf-8").splitlines() if not ln.startswith(PROVENANCE_ARCNAME + ",")]
                    lines.append(f"{PROVENANCE_ARCNAME},{_record_hash(prov_bytes)},{len(prov_bytes)}")
                    data = ("\n".join(lines) + "\n").encode("utf-8")
                zout.writestr(item, data)
            zout.writestr(PROVENANCE_ARCNAME, prov_bytes)
    os.replace(tmp_path, wheel_path)


def _inject_sdist_provenance(sdist_path: Path, prov_bytes: bytes) -> None:
    tmp_path = sdist_path.with_suffix(".tar.gz.tmp")
    with tarfile.open(sdist_path, "r:gz") as tin:
        members = tin.getmembers()
        top_dir = members[0].name.split("/", 1)[0] if members else ""
        if not top_dir:
            return
        arc = f"{top_dir}/{PROVENANCE_ARCNAME}"
        with tarfile.open(tmp_path, "w:gz") as tout:
            for member in members:
                if member.name == arc:
                    continue
                fh = tin.extractfile(member) if member.isfile() else None
                tout.addfile(member, fh)
            info = tarfile.TarInfo(name=arc)
            info.size = len(prov_bytes)
            info.mode = 0o644
            tout.addfile(info, io.BytesIO(prov_bytes))
    os.replace(tmp_path, sdist_path)


def build_wheel(
    wheel_directory: str,
    config_settings: dict[str, Any] | None = None,
    metadata_directory: str | None = None,
) -> str:
    """Build wheel via setuptools and embed ``agentteams/data/_build_provenance.json``."""
    wheel_name = _orig.build_wheel(wheel_directory, config_settings, metadata_directory)
    prov = _collect_provenance(Path.cwd())
    if prov is not None:
        prov_bytes = (json.dumps(prov, indent=2, sort_keys=True) + "\n").encode("utf-8")
        _inject_wheel_provenance(Path(wheel_directory) / wheel_name, prov_bytes)
    return wheel_name


def build_sdist(
    sdist_directory: str,
    config_settings: dict[str, Any] | None = None,
) -> str:
    """Build sdist via setuptools and embed ``agentteams/data/_build_provenance.json``."""
    sdist_name = _orig.build_sdist(sdist_directory, config_settings)
    prov = _collect_provenance(Path.cwd())
    if prov is not None:
        prov_bytes = (json.dumps(prov, indent=2, sort_keys=True) + "\n").encode("utf-8")
        _inject_sdist_provenance(Path(sdist_directory) / sdist_name, prov_bytes)
    return sdist_name
