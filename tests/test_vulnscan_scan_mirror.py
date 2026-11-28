"""Scan mirrors (``scan_mirror``): the daily scan reads a fresh default-branch worktree, reports the checkout."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from agentteams.vulnscan import daily, scan_mirror
from tests.test_vulnscan_core import Feed
from tests.test_vulnscan_daily import _cfg, feed, xdg  # noqa: F401  (pytest fixtures)

DAY = "2026-10-31"


def _repo(tmp_path: Path, pin: str, mirror_pin: str | None) -> tuple[Path, Path]:
    root = tmp_path / "code" / "app"
    (root / ".git").mkdir(parents=True)
    (root / "requirements.txt").write_text(f"PyJWT=={pin}\n", encoding="utf-8")
    mirror = tmp_path / "code" / "app.worktrees" / "vulnscan-mirror"
    if mirror_pin is not None:
        mirror.mkdir(parents=True)
        (mirror / ".git").write_text("gitdir: elsewhere\n", encoding="utf-8")
        (mirror / "requirements.txt").write_text(f"PyJWT=={mirror_pin}\n", encoding="utf-8")
    return root, mirror


def _stamp(root: Path, state: str) -> None:
    p = scan_mirror.stamp_path(DAY)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({str(root): state}), encoding="utf-8")


def test_mirror_is_used_only_when_named_real_and_recorded_fresh_today(xdg: Path, tmp_path: Path) -> None:
    root, mirror = _repo(tmp_path, "2.3.0", "2.15.0")
    assert scan_mirror.mirror_for({"scan_mirror": ""}, root, DAY) is None            # off by default
    on = {"scan_mirror": "vulnscan-mirror"}
    assert scan_mirror.mirror_for(on, root, DAY) is None                             # no record today
    _stamp(root, "failed fetch")
    assert scan_mirror.mirror_for(on, root, DAY) is None                             # refresh failed
    _stamp(root, "ok " + "a" * 40)
    assert scan_mirror.mirror_for(on, root, DAY) == mirror
    assert scan_mirror.mirror_for(on, root, "2026-10-30") is None                    # yesterday's record is not today's
    for bad in ("..", "a/b", "."):
        assert scan_mirror.mirror_for({"scan_mirror": bad}, root, DAY) is None


def test_a_symlinked_mirror_is_never_scanned(xdg: Path, tmp_path: Path) -> None:
    root, _ = _repo(tmp_path, "2.3.0", None)
    (tmp_path / "elsewhere").mkdir()
    (root.parent / "app.worktrees").mkdir()
    (root.parent / "app.worktrees" / "vulnscan-mirror").symlink_to(tmp_path / "elsewhere")
    _stamp(root, "ok " + "a" * 40)
    assert scan_mirror.mirror_for({"scan_mirror": "vulnscan-mirror"}, root, DAY) is None


def test_exclusions_hold_in_the_mirror_too(tmp_path: Path) -> None:
    root, mirror = tmp_path / "app", tmp_path / "app.worktrees" / "m"
    root.mkdir(); mirror.mkdir(parents=True)
    out = scan_mirror.also_under([root / "vendor", tmp_path / "other"], root, mirror)
    assert out == [root / "vendor", mirror.resolve() / "vendor", tmp_path / "other"]


def test_config_rejects_a_path_as_the_mirror_name(xdg: Path) -> None:
    daily.paths.config_file().parent.mkdir(parents=True, exist_ok=True)
    daily.paths.config_file().write_text(json.dumps({"scan_mirror": "../x"}), encoding="utf-8")
    with pytest.raises(ValueError, match="scan_mirror"):
        daily.load_config()
    assert daily.DEFAULT_CONFIG["scan_mirror"] == ""


def test_the_daily_scan_reads_the_fresh_mirror_and_reports_the_checkout(xdg: Path, feed: Feed,  # noqa: F811
                                                                         tmp_path: Path) -> None:
    root, _mirror = _repo(tmp_path, "2.15.0", "2.3.0")   # the checkout is fixed, the default branch is not
    _stamp(root, "ok " + "a" * 40)
    rep, _, run_dir = daily.run_daily(_cfg(repo_roots=[str(root)], scan_mirror="vulnscan-mirror"), today=DAY)
    found = [f for f in rep.findings if f.name == "PyJWT"]
    assert [(f.target, f.version) for f in found] == [(str(root), "2.3.0")]       # named after the checkout
    plans = list(run_dir.glob("fixplan-*.md"))
    assert len(plans) == 1 and str(root) in plans[0].read_text(encoding="utf-8")   # plan targets the checkout
    assert "vulnscan-mirror" not in plans[0].name
    assert "mirror `vulnscan-mirror`" in (run_dir / "summary.md").read_text(encoding="utf-8")
    record = json.loads((run_dir / "repos-app.json").read_text(encoding="utf-8"))
    assert record["target"] == str(root) and record["scanned_from"] == str(_mirror)


def test_without_a_fresh_mirror_the_checkout_is_scanned_as_before(xdg: Path, feed: Feed,  # noqa: F811
                                                                   tmp_path: Path) -> None:
    root, _mirror = _repo(tmp_path, "2.3.0", "2.15.0")
    _stamp(root, "failed fetch")
    rep, _, run_dir = daily.run_daily(_cfg(repo_roots=[str(root)], scan_mirror="vulnscan-mirror"), today=DAY)
    assert [(f.target, f.version) for f in rep.findings if f.name == "PyJWT"] == [(str(root), "2.3.0")]
    assert "| checkout (no mirror refreshed in 7 days) |" in (run_dir / "summary.md").read_text(encoding="utf-8")
    assert "scanned_from" not in json.loads((run_dir / "repos-app.json").read_text(encoding="utf-8"))


def test_an_excluded_path_stays_excluded_inside_the_mirror(xdg: Path, feed: Feed, tmp_path: Path) -> None:  # noqa: F811
    root, mirror = _repo(tmp_path, "2.15.0", "2.15.0")
    (mirror / "sub").mkdir()
    (mirror / "sub" / "requirements.txt").write_text("PyJWT==2.3.0\n", encoding="utf-8")   # excluded by the operator
    _stamp(root, "ok " + "a" * 40)
    cfg = _cfg(repo_roots=[str(root)], scan_mirror="vulnscan-mirror", exclude=[str(root / "sub")])
    rep, _, run_dir = daily.run_daily(cfg, today=DAY)
    assert not [f for f in rep.findings if f.name == "PyJWT"] and not list(run_dir.glob("fixplan-*.md"))
    rep, _, _ = daily.run_daily({**cfg, "exclude": []}, today=DAY)               # control: not excluded, found
    assert [f.version for f in rep.findings if f.name == "PyJWT"] == ["2.3.0"]


def test_a_symlinked_worktrees_folder_or_a_bad_record_scans_the_checkout(xdg: Path, tmp_path: Path) -> None:
    root, mirror = _repo(tmp_path, "2.3.0", "2.15.0")
    on = {"scan_mirror": "vulnscan-mirror"}
    scan_mirror.stamp_path(DAY).parent.mkdir(parents=True, exist_ok=True)
    scan_mirror.stamp_path(DAY).write_text("[not a record]", encoding="utf-8")
    assert scan_mirror.mirror_for(on, root, DAY) is None
    _stamp(root, "ok " + "a" * 40)
    moved = tmp_path / "real-worktrees"
    mirror.parent.rename(moved)
    mirror.parent.symlink_to(moved)
    assert scan_mirror.mirror_for(on, root, DAY) is None


def _git_mirror(mirror: Path) -> str:
    """Make ``mirror`` a real one-commit git worktree (local, no network) and return its HEAD."""
    if (mirror / ".git").is_file():
        (mirror / ".git").unlink()
    env = {"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1", "HOME": str(mirror)}
    for args in (["init", "-q"], ["add", "-A"],
                 ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "m"]):
        subprocess.run(["git", "-C", str(mirror), *args], check=True, env=env, capture_output=True)
    return subprocess.run(["git", "-C", str(mirror), "rev-parse", "HEAD"], check=True, env=env,
                          capture_output=True, text=True).stdout.strip()


def _stamp_on(day: str, root: Path, state: str) -> None:
    p = scan_mirror.stamp_path(day)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({str(root): state}), encoding="utf-8")


def test_a_failed_refresh_scans_the_last_good_mirror_with_a_staleness_label(xdg: Path, feed: Feed,  # noqa: F811
                                                                             tmp_path: Path) -> None:
    root, mirror = _repo(tmp_path, "2.15.0", "2.3.0")   # the checkout (a feature branch) is fixed, default is not
    sha = _git_mirror(mirror)
    _stamp_on("2026-10-29", root, "ok " + sha)
    _stamp_on("2026-10-30", root, "failed fetch")
    _stamp_on(DAY, root, "failed fetch")
    cfg = _cfg(repo_roots=[str(root)], scan_mirror="vulnscan-mirror")
    rep, _, run_dir = daily.run_daily(cfg, today=DAY)
    assert [(f.target, f.version) for f in rep.findings if f.name == "PyJWT"] == [(str(root), "2.3.0")]
    summary = (run_dir / "summary.md").read_text(encoding="utf-8")
    assert f"| mirror `vulnscan-mirror` (stale: last refreshed 2026-10-29, {sha[:8]}) |" in summary
    assert "Scan mirrors: 0 refreshed today, 1 failed (scanned from last good: 1; from checkout: 0)." in summary
    record = json.loads((run_dir / "repos-app.json").read_text(encoding="utf-8"))
    assert record["scanned_from"] == str(mirror) and record["scanned_from_as_of"] == "2026-10-29"
    assert scan_mirror.mirror_for({"scan_mirror": "vulnscan-mirror"}, root, DAY) is None   # verify never sees it
    # negative control: the mirror moved since its last ok record, so the checkout is scanned and labelled
    (mirror / "requirements.txt").write_text("PyJWT==2.15.0\n", encoding="utf-8")
    _git_mirror(mirror)
    rep, _, run_dir = daily.run_daily(cfg, today=DAY)
    assert [f.version for f in rep.findings if f.name == "PyJWT"] == []   # the checkout is fixed
    summary = (run_dir / "summary.md").read_text(encoding="utf-8")
    assert "(scanned from last good: 0; from checkout: 1)" in summary
    assert "scanned_from" not in json.loads((run_dir / "repos-app.json").read_text(encoding="utf-8"))


def test_last_good_needs_a_clean_worktree_at_exactly_that_commit(xdg: Path, tmp_path: Path) -> None:
    root, mirror = _repo(tmp_path, "2.3.0", "2.3.0")
    sha = _git_mirror(mirror)
    on = {"scan_mirror": "vulnscan-mirror"}
    _stamp_on("2026-10-30", root, "ok " + sha)
    assert scan_mirror.last_good(on, root, DAY) == scan_mirror.MirrorChoice(mirror, False, sha, "2026-10-30")
    (mirror / "requirements.txt").write_text("PyJWT==9.9.9\n", encoding="utf-8")   # edited since: not last good
    assert scan_mirror.last_good(on, root, DAY) is None
    subprocess.run(["git", "-C", str(mirror), "checkout", "-q", "--", "."], check=True)
    assert scan_mirror.last_good(on, root, DAY) is not None
    _stamp_on("2026-10-30", root, "ok " + "a" * 40)                                   # the record names another commit
    assert scan_mirror.last_good(on, root, DAY) is None
    _stamp_on("2026-10-30", root, "ok HEAD")                                          # not a commit id
    assert scan_mirror.last_good(on, root, DAY) is None
    assert scan_mirror.last_good({"scan_mirror": ""}, root, DAY) is None              # off


def test_last_good_ignores_records_older_than_seven_days(xdg: Path, tmp_path: Path) -> None:
    root, mirror = _repo(tmp_path, "2.3.0", "2.3.0")
    sha = _git_mirror(mirror)
    on = {"scan_mirror": "vulnscan-mirror"}
    _stamp_on("2026-10-23", root, "ok " + sha)                                        # 8 days before DAY
    assert scan_mirror.last_good(on, root, DAY) is None
    _stamp_on("2026-10-24", root, "ok " + sha)                                        # control: 7 days before
    assert scan_mirror.last_good(on, root, DAY) is not None
    _stamp_on("2026-10-26", root, "ok " + "b" * 40)   # only the most recent ok record counts, never an older one
    assert scan_mirror.last_good(on, root, DAY) is None


def test_last_good_refuses_a_symlinked_mirror(xdg: Path, tmp_path: Path) -> None:
    root, _ = _repo(tmp_path, "2.3.0", None)
    real = tmp_path / "elsewhere"
    real.mkdir()
    (real / "requirements.txt").write_text("PyJWT==2.3.0\n", encoding="utf-8")
    sha = _git_mirror(real)
    (root.parent / "app.worktrees").mkdir()
    link = root.parent / "app.worktrees" / "vulnscan-mirror"
    link.symlink_to(real)
    _stamp_on("2026-10-30", root, "ok " + sha)
    on = {"scan_mirror": "vulnscan-mirror"}
    assert scan_mirror.last_good(on, root, DAY) is None
    link.unlink()
    real.rename(link)                                                                 # control: a real directory
    assert scan_mirror.last_good(on, root, DAY) is not None


def test_a_mirror_dir_inside_another_repository_is_not_last_good(xdg: Path, tmp_path: Path) -> None:
    root, mirror = _repo(tmp_path, "2.3.0", "2.3.0")
    (mirror / ".git").unlink()
    sha = _git_mirror(tmp_path / "code")              # git would find this repository upwards from the mirror
    _stamp_on("2026-10-30", root, "ok " + sha)
    assert scan_mirror.last_good({"scan_mirror": "vulnscan-mirror"}, root, DAY) is None
