"""vulnscan-install-guard.sh: the scheduled jobs refuse to run on an agentteams the deploy did not install.

Regression for vfail-1101 (2026-11-01): a "latest release" ``pipx install --force`` of v1.0.4 replaced the deployed
main in the venv the launchd jobs run; v1.0.4 has no ``agentteams.vulnscan``, and the scheduled runs failed. The
guard is sourced with a fake interpreter (a shell script answering the two probes it makes).
"""

from __future__ import annotations

import datetime
import json
import subprocess
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
_DIR = _ROOT / "scripts" / "vulnscan-remediation"
_GUARD = _DIR / "vulnscan-install-guard.sh"
_STALE = _DIR / "vulnscan-staleness.sh"
_SHA = "dae677eac3072a9fc2dffef9e31259fc87e877a7"
_FAKE_PY = """#!/bin/bash
# answers the guard's two probes: `import agentteams.vulnscan`, and the distribution's direct_url.json url
case "$3" in
  *"import agentteams.vulnscan"*) exit "${FAKE_IMPORT_RC:-0}" ;;
  *direct_url*) printf '%s\\n' "${FAKE_URL:-}" ;;
  *) exit 9 ;;
esac
"""


def _guard(tmp_path: Path, *, import_rc: int = 0, url: str = "", deployed: object = None,
           notify_rc: int = 0) -> tuple[int, str, Path]:
    stub = tmp_path / "bin"   # a stub osascript first on PATH: tests never pop a real notification; it logs each call
    stub.mkdir(exist_ok=True)
    (stub / "osascript").write_text(f'#!/bin/bash\necho notified >> "{tmp_path}/notified.log"\nexit {notify_rc}\n',
                                    encoding="utf-8")
    (stub / "osascript").chmod(0o755)
    py = tmp_path / "venv" / "bin" / "python"   # the isolated venv's interpreter (AGENTTEAMS_VULNSCAN_VENV below)
    py.parent.mkdir(parents=True, exist_ok=True)
    py.write_text(_FAKE_PY, encoding="utf-8")
    py.chmod(0o755)
    state = tmp_path / "state"
    state.mkdir(exist_ok=True)
    if deployed is not None:
        (state / "deployed.json").write_text(deployed if isinstance(deployed, str) else json.dumps(deployed),
                                             encoding="utf-8")
    proc = subprocess.run(
        ["/bin/bash", "-c", f'. "{_GUARD}"; install_guard daily "$GUARD_STATE"'],
        env={"PATH": f"{stub}:/usr/bin:/bin", "PY": str(py), "GUARD_STATE": str(state), "STATE": "/nonexistent-inherited", "FAKE_IMPORT_RC": str(import_rc),
             "FAKE_URL": url, "HOME": str(tmp_path), "AGENTTEAMS_VULNSCAN_VENV": str(tmp_path / "venv")},
        capture_output=True, text=True, timeout=60)
    return proc.returncode, proc.stderr, state


def test_no_vulnscan_module_is_refused(tmp_path: Path) -> None:
    rc, err, state = _guard(tmp_path, import_rc=1)
    assert rc == 1 and "has no agentteams.vulnscan" in err
    rec = json.loads((state / "install-guard.json").read_text())
    assert rec["job"] == "daily" and "vulnscan-deploy.sh" in rec["fix"]


def test_no_deploy_record_checks_the_import_only(tmp_path: Path) -> None:
    rc, err, state = _guard(tmp_path, url="file:///anything")
    assert rc == 0 and not err and not (state / "install-guard.json").exists()


def test_the_deployed_commit_passes_and_clears_an_old_refusal(tmp_path: Path) -> None:
    (tmp_path / "state").mkdir()
    (tmp_path / "state" / "install-guard.json").write_text("{}", encoding="utf-8")
    url = f"file:///private/var/folders/x/T/agentteams-{_SHA[:8]}.Ab12Cd/agentteams-{_SHA[:8]}"
    rc, _err, state = _guard(tmp_path, url=url, deployed={"commit": _SHA})
    assert rc == 0 and not (state / "install-guard.json").exists()


@pytest.mark.parametrize("url", [
    "https://github.com/jlcatonjr/agentteams.git",                     # the v1.0.4 release-tag reinstall
    "file:///private/var/folders/x/T/agentteams-8f73a502.Zz/agentteams-8f73a502",   # an older deploy
    "",                                                               # no direct_url.json (PyPI wheel)
    f"file:///tmp/agentteams-{_SHA[:8]}-evil",                        # the commit only as a substring
])
def test_any_other_install_is_refused(tmp_path: Path, url: str) -> None:
    rc, err, _state = _guard(tmp_path, url=url, deployed={"commit": _SHA})
    assert rc == 1 and f"not the deployed commit {_SHA[:12]}" in err


@pytest.mark.parametrize("deployed", ["not json", {"commit": "dae677ea"}, {"commit": "x" * 40}, {}])
def test_an_unreadable_deploy_record_is_refused(tmp_path: Path, deployed: object) -> None:
    rc, err, _state = _guard(tmp_path, url=f"file:///t/agentteams-{_SHA[:8]}", deployed=deployed)
    assert rc == 1 and "unreadable or names no commit" in err


def test_both_scheduled_jobs_source_the_guard_and_the_installer_copies_it() -> None:
    daily = (_DIR / "vulnscan-daily-wrapped.sh").read_text(encoding="utf-8")
    auto = (_DIR / "vulnscan-remediate-auto.sh").read_text(encoding="utf-8")
    deploy = (_DIR / "vulnscan-deploy.sh").read_text(encoding="utf-8")
    assert 'install_guard "daily${1:+ $1}" "$STATE" || exit 4' in daily
    assert 'install_guard remediation "$STATE_DIR" || exit 4' in auto
    assert "vulnscan-install-guard.sh vulnscan-staleness.sh)" in auto.split("FILES=(", 1)[1].split("\n", 2)[1]
    assert daily.index("staleness_check \"$STATE\"") < daily.index("install_guard \"daily")
    assert auto.index('staleness_check "$STATE_DIR" "$CFG_DIR/vulnscan.json"') < auto.index("install_guard remediation")
    assert '"$SHA" "$STATE/deployed.json"' in deploy


def _notified(tmp_path: Path) -> int:
    log = tmp_path / "notified.log"
    return len(log.read_text().splitlines()) if log.exists() else 0


def test_a_repeated_refusal_notifies_once_then_stays_quiet(tmp_path: Path) -> None:
    for _ in range(3):
        rc, _err, state = _guard(tmp_path, import_rc=1)
        assert rc == 1
    assert _notified(tmp_path) == 1
    rec = json.loads((state / "install-guard.json").read_text())
    rec["notified"] = "2000-01-01T00:00:00+00:00"   # six hours later: a reminder
    (state / "install-guard.json").write_text(json.dumps(rec))
    _guard(tmp_path, import_rc=1)
    assert _notified(tmp_path) == 2
    _guard(tmp_path, url="https://github.com/x/agentteams.git", deployed={"commit": _SHA})   # a new problem
    assert _notified(tmp_path) == 3


def _wrapper(tmp_path: Path, script: Path, *args: str, guard: bool = True) -> subprocess.CompletedProcess:
    """Run an installed-style copy of a job script beside the guard, its interpreter lacking agentteams.vulnscan."""
    inst = tmp_path / "installed"
    inst.mkdir(exist_ok=True)
    for f in (script, _GUARD, _STALE, _DIR / "vulnscan-ensure-docker.sh"):
        (inst / f.name).write_text(f.read_text(encoding="utf-8"), encoding="utf-8")
    if not guard:   # an installed copy from before the guard existed
        (inst / _GUARD.name).unlink()
        (inst / _STALE.name).unlink()
    (inst / "vulnscan-ensure-docker.sh").write_text("#!/bin/bash\necho 'READY stub'\n", encoding="utf-8")
    home = tmp_path / "home"
    venv = home / ".local" / "pipx" / "venvs" / "agentteams-vulnscan" / "bin"
    venv.mkdir(parents=True, exist_ok=True)
    (venv / "python").write_text("#!/bin/bash\nexit 1\n", encoding="utf-8")   # no agentteams.vulnscan
    (venv / "python").chmod(0o755)
    stub = tmp_path / "bin"
    stub.mkdir(exist_ok=True)
    (stub / "osascript").write_text("#!/bin/bash\n", encoding="utf-8")
    (stub / "osascript").chmod(0o755)
    return subprocess.run(["/bin/bash", str(inst / script.name), *args], capture_output=True, text=True, timeout=60,
                          env={"PATH": f"{stub}:/usr/bin:/bin", "HOME": str(home), "VDR_WRAPPER_LOCKED": "1",
                               "AGENTTEAMS_VULNSCAN_STATE_DIR": str(tmp_path / "state")})


def test_the_daily_wrapper_refuses_but_ensure_only_still_runs(tmp_path: Path) -> None:
    daily = _DIR / "vulnscan-daily-wrapped.sh"
    refused = _wrapper(tmp_path, daily)
    assert refused.returncode == 4 and "install-guard: REFUSED daily" in refused.stderr
    drill = _wrapper(tmp_path, daily, "--ensure-only")
    assert drill.returncode == 0 and "READY stub" in drill.stdout


def test_an_installed_copy_without_the_guard_file_runs_as_before(tmp_path: Path) -> None:
    out = _wrapper(tmp_path, _DIR / "vulnscan-daily-wrapped.sh", "--catch-up", guard=False)
    assert "install-guard" not in out.stderr and out.returncode != 4


# ---------------------------------------------------------------- a durable record of refused and missed runs


def _records(state: Path) -> list[dict]:
    log = state / "refusals.jsonl"
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []


def test_two_refusals_then_a_success_keep_both_refusals(tmp_path: Path) -> None:
    for _ in range(2):
        rc, _err, state = _guard(tmp_path, import_rc=1)
        assert rc == 1
    rc, _err, state = _guard(tmp_path, url="file:///anything")
    assert rc == 0 and not (state / "install-guard.json").exists()          # the current-state flag is cleared
    recs = _records(state)
    assert len(recs) == 2 and all(r["job"] == "daily" and "has no agentteams.vulnscan" in r["problem"] for r in recs)
    assert (recs[0]["notified"], recs[0]["notify_rc"]) == (True, 0)
    assert (recs[1]["notified"], recs[1]["notify_rc"]) == ("quiet", None)   # the repeat was not shown again
    assert (state / "refusals.jsonl").stat().st_mode & 0o777 == 0o600


def test_a_success_alone_writes_no_record(tmp_path: Path) -> None:
    rc, _err, state = _guard(tmp_path, url="file:///anything")
    assert rc == 0 and not (state / "refusals.jsonl").exists()


def test_a_notification_that_failed_is_recorded_as_not_shown(tmp_path: Path) -> None:
    rc, _err, state = _guard(tmp_path, import_rc=1, notify_rc=1)
    assert rc == 1 and [(r["notified"], r["notify_rc"]) for r in _records(state)] == [(False, 1)]


def _source(tmp_path: Path, call: str, **env: str) -> subprocess.CompletedProcess:
    return subprocess.run(["/bin/bash", "-c", f'. "{_STALE}"; {call}'], capture_output=True, text=True, timeout=60,
                          env={"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), **env})


def test_refusal_log_rotates_at_one_mebibyte(tmp_path: Path) -> None:
    state = tmp_path / "state"
    state.mkdir()
    (state / "refusals.jsonl").write_text("x" * (1 << 20) + "\n", encoding="utf-8")
    assert _source(tmp_path, f'vulnscan_record "{state}" daily problem p notified json:true').returncode == 0
    assert (state / "refusals.1.jsonl").stat().st_size == (1 << 20) + 1
    assert [(r["job"], r["problem"], r["notified"]) for r in _records(state)] == [("daily", "p", True)]
    _source(tmp_path, f'vulnscan_record "{state}" daily problem q')               # control: small, not rotated
    assert len(_records(state)) == 2 and (state / "refusals.1.jsonl").stat().st_size == (1 << 20) + 1


def test_the_refusal_log_is_never_written_through_a_symlink(tmp_path: Path) -> None:
    state = tmp_path / "state"
    state.mkdir()
    target = tmp_path / "elsewhere.txt"
    target.write_text("", encoding="utf-8")
    (state / "refusals.jsonl").symlink_to(target)
    out = _source(tmp_path, f'vulnscan_record "{state}" daily problem p')
    assert out.returncode == 0 and "could not append" in out.stderr and target.read_text(encoding="utf-8") == ""


def _beat(state: Path, hours_ago: float) -> None:
    state.mkdir(parents=True, exist_ok=True)
    at = datetime.datetime.now(datetime.UTC) - datetime.timedelta(hours=hours_ago)
    (state / "heartbeat.json").write_text(json.dumps({"last_run": at.isoformat(), "exit": 0}), encoding="utf-8")


def test_staleness_is_recorded_while_the_guard_refuses(tmp_path: Path) -> None:
    daily = _DIR / "vulnscan-daily-wrapped.sh"
    cfg = tmp_path / "home" / ".config" / "agentteams" / "vulnscan.json"
    cfg.parent.mkdir(parents=True)
    cfg.write_text(json.dumps({"stale_after_hours": 26}), encoding="utf-8")
    state = tmp_path / "state"
    _beat(state, 30)
    refused = _wrapper(tmp_path, daily)
    assert refused.returncode == 4 and "install-guard: REFUSED daily" in refused.stderr
    stale = json.loads((state / "staleness.json").read_text(encoding="utf-8"))
    assert stale["threshold"] == 26 and 29 < stale["hours"] < 31 and stale["last_run"]
    assert [r["job"] for r in _records(state)] == ["staleness", "daily"]
    _wrapper(tmp_path, daily)                                                     # within 6 hours: not appended again
    assert [r["job"] for r in _records(state)] == ["staleness", "daily", "daily"]
    # negative control: a 2 h old heartbeat writes nothing and removes the stale record
    _beat(state, 2)
    _wrapper(tmp_path, daily)
    assert not (state / "staleness.json").exists()
    assert [r["job"] for r in _records(state)] == ["staleness", "daily", "daily", "daily"]


def test_staleness_is_recorded_for_a_missing_heartbeat_and_again_after_six_hours(tmp_path: Path) -> None:
    state, cfg = tmp_path / "state", tmp_path / "vulnscan.json"
    cfg.write_text("not json", encoding="utf-8")                                 # unreadable: the default 26 h
    call = f'staleness_check "{state}" "{cfg}"'
    assert _source(tmp_path, call).returncode == 0
    stale = json.loads((state / "staleness.json").read_text(encoding="utf-8"))
    assert stale["last_run"] is None and stale["threshold"] == 26
    _source(tmp_path, call)
    assert len(_records(state)) == 1
    stale["recorded"] = "2000-01-01T00:00:00+00:00"
    (state / "staleness.json").write_text(json.dumps(stale), encoding="utf-8")
    _source(tmp_path, call)
    assert len(_records(state)) == 2 and _records(state)[1]["stale_since"] == stale["stale_since"]
    # control: with no config, no daily run is configured and nothing is checked
    state2 = tmp_path / "state2"
    assert _source(tmp_path, f'staleness_check "{state2}" "{tmp_path / "none.json"}"').returncode == 0
    assert not state2.exists()


def test_staleness_check_uses_no_agentteams_import() -> None:
    text = _STALE.read_text(encoding="utf-8")
    calls = [line for line in text.splitlines() if "python" in line and not line.lstrip().startswith("#")]
    assert calls and all("/usr/bin/python3 -I -c" in line for line in calls)
    assert "import agentteams" not in text and "from agentteams" not in text and "$PY" not in text


def test_a_planted_temp_file_is_replaced_never_written_through(tmp_path: Path) -> None:
    state, cfg = tmp_path / "state", tmp_path / "vulnscan.json"
    state.mkdir()
    cfg.write_text("{}", encoding="utf-8")
    victim = tmp_path / "victim.txt"
    victim.write_text("keep me\n", encoding="utf-8")
    (state / "staleness.json.tmp").hardlink_to(victim)   # a hardlink: O_NOFOLLOW alone would truncate the target
    assert _source(tmp_path, f'staleness_check "{state}" "{cfg}"').returncode == 0
    assert victim.read_text(encoding="utf-8") == "keep me\n" and victim.stat().st_nlink == 1
    assert json.loads((state / "staleness.json").read_text(encoding="utf-8"))["threshold"] == 26
    assert not (state / "staleness.json.tmp").exists()
    _source(tmp_path, f'staleness_check "{state}" "{cfg}"')                       # control: no temp file left over
    assert (state / "staleness.json").exists()


def test_a_record_keeps_its_own_time_and_job_and_a_missing_value(tmp_path: Path) -> None:
    state = tmp_path / "state"
    state.mkdir()
    out = _source(tmp_path, f'vulnscan_record "{state}" daily @ \'{{"at": "forged", "job": "other", "x": 1}}\' lone')
    rec = _records(state)[0]
    assert rec["job"] == "daily" and rec["at"] != "forged" and rec["x"] == 1 and rec["lone"] is None
    assert "has no value" in out.stderr
    _source(tmp_path, f'vulnscan_record "{state}" daily k v')                     # control: a complete pair
    assert _records(state)[1]["k"] == "v"
