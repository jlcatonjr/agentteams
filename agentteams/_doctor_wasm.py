"""_doctor_wasm.py — ``--doctor`` check for a wasmtime runtime older than the pinned version.

``--wasm-install`` keeps each version in ``<project>/.agentteams/wasm/wasmtime/<version>/`` and never deletes an old
one, so a directory older than the pin is stale only while the pinned version's own directory is absent. The
directories are read, not ``installed.json``, which is informational only. Nothing is hashed or executed here:
``--wasm-status`` verifies an install. Stdlib only.
"""

from __future__ import annotations

from pathlib import Path


def _version_key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def _installed_versions(root: Path, component: str) -> list[str]:
    """The version directories of *component* under the install root, oldest first; symlinks are never followed."""
    from agentteams.wasm_pins import is_pinned_version
    from agentteams.wasm_runtime import INSTALL_REL

    current = root
    for part in (*INSTALL_REL.split("/"), component):
        current = current / part
        if current.is_symlink() or not current.is_dir():
            return []
    found = [d.name for d in current.iterdir() if is_pinned_version(d.name) and not d.is_symlink() and d.is_dir()]
    return sorted(found, key=_version_key)


def wasm_runtime_lines(root: Path) -> tuple[list[str], int]:
    """WARN when the newest wasmtime installed in the project is older than the pinned version.

    Args:
        root: The project root.

    Returns:
        ``(report lines, failure count)``. The count is always 0 (this check never FAILs); there are no lines when
        no wasmtime is installed, or when the pinned version or a newer one is.

    Raises:
        OSError: The install directory can't be listed.
    """
    from agentteams.wasm_runtime import WasmRuntimeError, load_pins

    installed = _installed_versions(root, "wasmtime")
    if not installed:
        return [], 0
    try:
        pinned = str(load_pins()["components"]["wasmtime"]["version"])
    except WasmRuntimeError as exc:
        return [f"  !  WARN wasmtime {installed[-1]} is installed but can't be compared with its pin: {exc}"], 0
    if _version_key(installed[-1]) >= _version_key(pinned):
        return [], 0
    return [f"  !  WARN installed wasmtime {installed[-1]} is older than the pinned {pinned}; rerun "
            f"`agentteams --wasm-install wasmtime --project {root}`"], 0


__all__ = ["wasm_runtime_lines"]
