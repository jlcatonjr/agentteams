"""``--doctor`` warns when the installed wasmtime is older than the pinned version (never a FAIL)."""

from __future__ import annotations

from pathlib import Path

import pytest

from agentteams import doctor, wasm_runtime
from agentteams._doctor_wasm import wasm_runtime_lines


@pytest.fixture(autouse=True)
def _pin(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(wasm_runtime, "load_pins",
                        lambda path=None: {"components": {"wasmtime": {"version": "36.0.25"}}})


def _install(root: Path, *versions: str) -> Path:
    base = root / wasm_runtime.INSTALL_REL / "wasmtime"
    for version in versions:
        (base / version).mkdir(parents=True)
    return base


def test_older_install_warns_and_names_the_command(tmp_path):
    _install(tmp_path, "36.0.20", "36.0.24")
    lines, fails = wasm_runtime_lines(tmp_path)
    assert fails == 0 and len(lines) == 1
    assert "WARN installed wasmtime 36.0.24 is older than the pinned 36.0.25" in lines[0]
    assert f"agentteams --wasm-install wasmtime --project {tmp_path}" in lines[0]


def test_versions_compare_numerically(tmp_path):
    _install(tmp_path, "36.0.9")
    assert "36.0.9 is older" in wasm_runtime_lines(tmp_path)[0][0]


@pytest.mark.parametrize("versions", [(), ("36.0.25",), ("36.0.24", "36.0.25"), ("36.0.100",), ("not-a-version",)])
def test_silent_when_absent_current_or_newer(tmp_path, versions):
    """An old directory left beside the pinned one is not stale: install never deletes it."""
    _install(tmp_path, *versions)
    assert wasm_runtime_lines(tmp_path) == ([], 0)


def test_symlinks_are_not_followed(tmp_path):
    outside = tmp_path / "outside"
    _install(outside, "36.0.1")
    project = tmp_path / "project"
    project.mkdir()
    (project / ".agentteams").symlink_to(outside / ".agentteams")
    assert wasm_runtime_lines(project) == ([], 0)


def test_unreadable_pins_are_a_warning(tmp_path, monkeypatch):
    def broken(path=None):
        raise wasm_runtime.WasmRuntimeError("malformed")

    _install(tmp_path, "36.0.24")
    monkeypatch.setattr(wasm_runtime, "load_pins", broken)
    lines, fails = wasm_runtime_lines(tmp_path)
    assert fails == 0 and "WARN" in lines[0] and "malformed" in lines[0]


def test_run_doctor_prints_the_section_without_failing(tmp_path, capsys):
    _install(tmp_path, "36.0.24")
    assert doctor.run_doctor(str(tmp_path)) == 0
    out = capsys.readouterr().out
    assert "\nWASM runtime\n" in out and "older than the pinned 36.0.25" in out
