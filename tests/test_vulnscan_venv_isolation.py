"""Regression tests for 2026-W50-agentteams-vulnscan-venv-isolation."""

from __future__ import annotations

import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts" / "vulnscan-remediation"


def test_no_vulnscan_script_targets_shared_agentteams_pipx_venv() -> None:
    """Every vulnscan script must target the isolated agentteams-vulnscan venv, never the shared one."""
    for script in sorted(SCRIPTS_DIR.glob("*.sh")):
        text = script.read_text(encoding="utf-8")
        assert ".local/pipx/venvs/agentteams/" not in text, (
            f"{script.name} still references the shared ~/.local/pipx/venvs/agentteams/ venv"
        )


def test_vulnscan_deploy_uses_pipx_suffix_vulnscan() -> None:
    deploy = (SCRIPTS_DIR / "vulnscan-deploy.sh").read_text(encoding="utf-8")
    assert 'pipx install --force --suffix=-vulnscan "${SRC}[signing]"' in deploy
    assert "AGENTTEAMS_VULNSCAN_VENV" in deploy


def test_vulnscan_deploy_verifies_signing_and_grants_in_readiness(tmp_path: Path) -> None:
    """Deploy must verify cryptography and Ed25519 grant verification in step 4/4 readiness."""
    import importlib.util
    import os
    import re
    import sys

    deploy = (SCRIPTS_DIR / "vulnscan-deploy.sh").read_text(encoding="utf-8")
    assert "import cryptography" in deploy
    assert "Ed25519PublicKey" in deploy
    assert "grant.load_active()" in deploy
    assert 'cannot verify:' in deploy
    assert 'exit "$signing_rc"' in deploy

    match = re.search(r"(signing_rc=0\n.*?^fi)", deploy, flags=re.MULTILINE | re.DOTALL)
    assert match is not None, "could not locate step 4/4 signing readiness block"
    block = match.group(1)

    cfg_dir = tmp_path / "cfg"
    cfg_dir.mkdir()
    py_paths = [str(REPO_ROOT)]
    if importlib.util.find_spec("cryptography") is None:
        # CI's `.[test,research]` env omits the optional `[signing]` extra; provide a minimal
        # stub so the bash readiness block is still executed end-to-end.
        stub = tmp_path / "stub_pkgs"
        ed_dir = stub / "cryptography" / "hazmat" / "primitives" / "asymmetric"
        ed_dir.mkdir(parents=True)
        (stub / "cryptography" / "__init__.py").write_text('__version__ = "0.0-stub"\n', encoding="utf-8")
        for sub in (stub / "cryptography" / "hazmat", stub / "cryptography" / "hazmat" / "primitives", ed_dir):
            (sub / "__init__.py").write_text("", encoding="utf-8")
        (ed_dir / "ed25519.py").write_text("class Ed25519PublicKey:\n    pass\n", encoding="utf-8")
        py_paths.append(str(stub))

    base_env = {
        "PATH": "/usr/bin:/bin",
        "HOME": str(tmp_path / "home"),
        "AGENTTEAMS_VULNSCAN_CONFIG_DIR": str(cfg_dir),
        "VULNSCAN_VENV": str(tmp_path / "venv"),
        "PYTHONPATH": os.pathsep.join(py_paths),
    }

    # 1. With cryptography available and empty grants dir -> readiness passes (signing_rc=0).
    ok_res = subprocess.run(
        ["bash", "-c", f'PY="{sys.executable}"\n{block}\necho "signing_rc=$signing_rc"'],
        env=base_env, capture_output=True, text=True, check=False,
    )
    assert ok_res.returncode == 0, ok_res.stderr
    assert "signing extra: cryptography" in ok_res.stdout
    assert "grants: 0 valid, 0 invalid" in ok_res.stdout
    assert "signing_rc=0" in ok_res.stdout

    # 2. Without cryptography -> readiness fails closed (signing_rc=1).
    bad_py = _fake_python(tmp_path / "bad_py", "exit 1")
    fail_res = subprocess.run(
        ["bash", "-c", f'PY="{bad_py}"\n{block}\necho "signing_rc=$signing_rc"'],
        env=base_env, capture_output=True, text=True, check=False,
    )
    assert "signing extra (cryptography) or grant verification check failed" in fail_res.stderr
    assert "signing_rc=1" in fail_res.stdout


def test_vulnscan_scripts_pass_bash_syntax_check() -> None:
    for script in sorted(SCRIPTS_DIR.glob("*.sh")):
        res = subprocess.run(["bash", "-n", str(script)], capture_output=True, text=True, check=False)
        assert res.returncode == 0, f"bash -n failed for {script.name}: {res.stderr}"


GUARD = SCRIPTS_DIR / "vulnscan-install-guard.sh"


def _fake_python(path: Path, body: str) -> Path:
    """Write an executable stand-in for ``<venv>/bin/python``."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!/bin/bash\n{body}\n", encoding="utf-8")
    path.chmod(0o755)
    return path


def _run_guard(tmp_path: Path, py: Path, isolated_venv: Path) -> subprocess.CompletedProcess:
    state = tmp_path / "state"
    state.mkdir(exist_ok=True)
    env = {
        "HOME": str(tmp_path / "home"), "PATH": "/usr/bin:/bin",
        "AGENTTEAMS_VULNSCAN_VENV": str(isolated_venv), "PY": str(py),
        "PYTHONPATH": str(REPO_ROOT),
    }
    script = f'. "{GUARD}"; install_guard test "{state}"; echo "rc=$?"'
    return subprocess.run(["bash", "-c", script], capture_output=True, text=True, env=env, check=False)


def test_install_guard_passes_on_isolated_venv_despite_broken_shared_venv(tmp_path: Path) -> None:
    """A broken or replaced shared ``agentteams`` venv must not affect the guard on the isolated venv."""
    import sys
    isolated = tmp_path / "venvs" / "agentteams-vulnscan"
    py = _fake_python(isolated / "bin" / "python", f'exec "{sys.executable}" "$@"')
    _fake_python(tmp_path / "venvs" / "agentteams" / "bin" / "python", "exit 1")   # the shared venv, broken
    res = _run_guard(tmp_path, py, isolated)
    assert "rc=0" in res.stdout, res.stderr


def test_install_guard_refuses_shared_venv_interpreter(tmp_path: Path) -> None:
    """A job still pointed at the shared venv is refused, even when that venv imports agentteams.vulnscan."""
    import sys
    isolated = tmp_path / "venvs" / "agentteams-vulnscan"
    shared = _fake_python(tmp_path / "venvs" / "agentteams" / "bin" / "python", f'exec "{sys.executable}" "$@"')
    res = _run_guard(tmp_path, shared, isolated)
    assert "rc=1" in res.stdout
    assert "not the isolated vulnscan venv" in res.stderr


def test_vulnscan_deploy_migrates_or_warns_about_stale_launchd_jobs() -> None:
    """--with-scripts re-installs a daily plist on another interpreter; otherwise the deploy warns."""
    deploy = (SCRIPTS_DIR / "vulnscan-deploy.sh").read_text(encoding="utf-8")
    assert "stale_jobs()" in deploy
    assert '"$PY" -P -m agentteams.vulnscan schedule install --apply' in deploy
    assert "do not run the isolated venv" in deploy
