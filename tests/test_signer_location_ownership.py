"""Install-location criterion (f): the base interpreter's standard library must be root-owned (warning only).

A signer venv imports its standard library from the base interpreter, so a user-owned base (Homebrew's ``Cellar/``,
pyenv) lets a non-root process replace code the signer runs before it reads the key. (f) warns; it never refuses.
"""

from __future__ import annotations

import os
import shutil
import sys
import sysconfig
from pathlib import Path

import pytest

from agentteams.cli import signer_location as sl

pytestmark = pytest.mark.skipif(not hasattr(os, "geteuid"), reason="POSIX ownership")


def _base(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    """A simulated base interpreter under ``tmp_path``; returns (base prefix, stdlib dir).

    ``HOME`` is set to a directory beside the tree, so no message shortens a path to ``~/`` by accident.
    """
    monkeypatch.setenv("HOME", str((tmp_path / "home-elsewhere").resolve()))
    base = tmp_path / "base"
    stdlib = base / "lib" / "python3.12"
    stdlib.mkdir(parents=True)
    exe = base / "bin" / "python3.12"
    exe.parent.mkdir()
    exe.write_text("", encoding="utf-8")
    for d in (tmp_path, base, base / "lib", stdlib, base / "bin"):
        d.chmod(0o755)
    monkeypatch.setattr(sys, "base_prefix", str(base))
    monkeypatch.setattr(sys, "_base_executable", str(exe), raising=False)
    monkeypatch.setattr(sysconfig, "get_paths", lambda *a, **k: {"stdlib": str(stdlib), "platstdlib": str(stdlib)})
    return base, stdlib


def _fake_stat(monkeypatch: pytest.MonkeyPatch, odd: dict[Path, tuple[int, int]]) -> None:
    """Make every path a root-owned 0755 directory except ``odd`` (path -> (uid, mode))."""
    real = {p.resolve(): v for p, v in odd.items()}

    def fake(path, *args, **kwargs):
        uid, mode = real.get(Path(path), (0, 0o755))
        return os.stat_result((0o40000 | mode, 0, 0, 1, uid, 0, 0, 0, 0, 0))

    monkeypatch.setattr(os, "stat", fake)


def test_group_writable_base_stdlib_warns(tmp_path, monkeypatch):
    _, stdlib = _base(tmp_path, monkeypatch)
    _fake_stat(monkeypatch, {stdlib: (0, 0o775)})
    found = sl._base_interpreter_finding()
    assert found is not None and found.criterion == "f" and found.refuse is False
    assert f"{stdlib.resolve()} is group- or world-writable." in found.message
    assert found.message.count("group- or world-writable") == 1 and "owned by" not in found.message  # only that path is named
    assert "Sign from a root-owned interpreter" in found.message


def test_user_owned_base_prefix_warns_not_root(tmp_path, monkeypatch):
    base, _ = _base(tmp_path, monkeypatch)
    _fake_stat(monkeypatch, {base: (1234, 0o755)})
    found = sl._base_interpreter_finding()
    assert found is not None and f"{base.resolve()} is owned by uid 1234, not root." in found.message


def test_no_ownership_finding_for_a_root_owned_base(tmp_path, monkeypatch):
    """Negative control: a tree every part of which is root-owned and 0755 gives no (f) finding."""
    _base(tmp_path, monkeypatch)
    _fake_stat(monkeypatch, {})
    assert sl._base_interpreter_finding() is None


def test_the_warning_shortens_the_home_directory(tmp_path, monkeypatch):
    """The message names a path under the operator's home as ``~/…``, never the home path itself."""
    home = (tmp_path / "home" / "someone").resolve()
    home.mkdir(parents=True)
    base, _ = _base(home / ".pyenv", monkeypatch)
    monkeypatch.setenv("HOME", str(home))
    _fake_stat(monkeypatch, {base: (1234, 0o755)})
    found = sl._base_interpreter_finding()
    assert found is not None and "~/.pyenv/base is owned by uid 1234" in found.message
    assert str(home) not in found.message


@pytest.mark.skipif(os.geteuid() == 0 if hasattr(os, "geteuid") else True, reason="the test user must not be root")
@pytest.mark.skipif(shutil.which("git") is None, reason="needs git")
def test_a_user_owned_base_is_one_warning_from_the_gate(tmp_path, monkeypatch):
    """On the real file system a user-owned base gives exactly one (f) finding, and it does not refuse."""
    _base(tmp_path, monkeypatch)
    found = [f for f in sl.verify_install_location([], cwd=tmp_path) if f.criterion == "f"]
    assert len(found) == 1 and found[0].refuse is False and "not root" in found[0].message
