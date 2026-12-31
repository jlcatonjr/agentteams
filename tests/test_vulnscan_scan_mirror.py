"""Scan mirrors (``scan_mirror``): the daily scan reads a fresh default-branch worktree, reports the checkout."""

from __future__ import annotations

import json
import os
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


_GIT_ENV = {"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1", "PATH": "/usr/bin:/bin"}


def _g(where: Path, *args: str) -> str:
    """Run git in ``where`` isolated from the user's and the system's config (local only, no network)."""
    return subprocess.run(["git", "-C", str(where), "-c", "user.name=t", "-c", "user.email=t@t", *args], check=True,
                          env={**_GIT_ENV, "HOME": str(where)}, capture_output=True, text=True).stdout.strip()


def _worktree(tmp_path: Path, pin: str, mirror_pin: str) -> tuple[Path, Path, str]:
    """A checkout at ``pin`` (uncommitted) whose committed ``mirror_pin`` the mirror, a linked worktree, holds."""
    root = tmp_path / "code" / "app"
    root.mkdir(parents=True)
    _g(root, "init", "-q")
    (root / "requirements.txt").write_text(f"PyJWT=={mirror_pin}\n", encoding="utf-8")
    _g(root, "add", "-A")
    _g(root, "commit", "-q", "-m", "m")
    mirror = tmp_path / "code" / "app.worktrees" / "vulnscan-mirror"
    _g(root, "worktree", "add", "-q", "--detach", str(mirror), "HEAD")
    (root / "requirements.txt").write_text(f"PyJWT=={pin}\n", encoding="utf-8")   # the feature-branch edit
    return root, mirror, _g(root, "rev-parse", "HEAD")


def _stamp_on(day: str, root: Path, state: str) -> None:
    p = scan_mirror.stamp_path(day)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({str(root): state}), encoding="utf-8")


ON = {"scan_mirror": "vulnscan-mirror"}


def _last_good(root: Path) -> tuple[scan_mirror.MirrorChoice | None, str]:
    return scan_mirror.last_good(ON, root, DAY)


def test_a_failed_refresh_scans_the_last_good_mirror_with_a_staleness_label(xdg: Path, feed: Feed,  # noqa: F811
                                                                             tmp_path: Path) -> None:
    root, mirror, sha = _worktree(tmp_path, "2.15.0", "2.3.0")   # the checkout is fixed, the default branch is not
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
    assert scan_mirror.mirror_for(ON, root, DAY) is None   # verify never sees it
    # negative control: the mirror moved since its last ok record, so the checkout is scanned and the label says why
    (mirror / "requirements.txt").write_text("PyJWT==2.15.0\n", encoding="utf-8")
    _g(mirror, "commit", "-q", "-am", "moved")
    (root / "requirements.txt").write_text("PyJWT==2.3.0\n", encoding="utf-8")   # so the checkout gets a row
    rep, _, run_dir = daily.run_daily(cfg, today=DAY)
    assert [f.version for f in rep.findings if f.name == "PyJWT"] == ["2.3.0"]   # read from the checkout
    summary = (run_dir / "summary.md").read_text(encoding="utf-8")
    assert "(scanned from last good: 0; from checkout: 1)" in summary
    assert f"checkout (last good mirror refused: it moved from {sha[:8]} to" in summary
    assert "scanned_from" not in json.loads((run_dir / "repos-app.json").read_text(encoding="utf-8"))


def test_without_any_ok_record_the_label_says_no_mirror_was_refreshed(xdg: Path, tmp_path: Path) -> None:
    root, _mirror, _sha = _worktree(tmp_path, "2.3.0", "2.3.0")
    choices = scan_mirror.choose_all(ON, [root], DAY)
    assert scan_mirror.label(ON, choices, root) == "checkout (no mirror refreshed in 7 days)"
    assert scan_mirror.label({"scan_mirror": ""}, choices, root) == "checkout"
    assert scan_mirror.choose_all({"scan_mirror": ""}, [root], DAY).tally == ""          # off: no tally line


def test_last_good_needs_a_clean_worktree_at_exactly_that_commit(xdg: Path, tmp_path: Path) -> None:
    root, mirror, sha = _worktree(tmp_path, "2.3.0", "2.3.0")
    _stamp_on("2026-10-30", root, "ok " + sha)
    assert _last_good(root) == (scan_mirror.MirrorChoice(mirror, False, sha, "2026-10-30"), "")
    (mirror / "requirements.txt").write_text("PyJWT==9.9.9\n", encoding="utf-8")   # edited since: not last good
    assert _last_good(root) == (None, "a tracked file was changed")
    _g(mirror, "checkout", "-q", "--", ".")
    assert _last_good(root)[0] is not None
    _stamp_on("2026-10-30", root, "ok " + "a" * 40)                                   # the record names another commit
    assert _last_good(root)[1].startswith("it moved from aaaaaaaa")
    _stamp_on("2026-10-30", root, "ok HEAD")                                          # not a commit id
    assert _last_good(root) == (None, "its record names no commit id")
    assert scan_mirror.last_good({"scan_mirror": ""}, root, DAY) == (None, "")         # off
    assert scan_mirror.last_good(ON, root, "31/10/2026")[1].startswith("the run date")   # a malformed date says so


def test_last_good_ignores_records_older_than_seven_days(xdg: Path, tmp_path: Path) -> None:
    root, _mirror, sha = _worktree(tmp_path, "2.3.0", "2.3.0")
    _stamp_on("2026-10-23", root, "ok " + sha)                                        # 8 days before DAY
    assert _last_good(root) == (None, "")
    _stamp_on("2026-10-24", root, "ok " + sha)                                        # control: 7 days before
    assert _last_good(root)[0] is not None
    _stamp_on("2026-10-26", root, "ok " + "b" * 40)   # only the most recent ok record counts, never an older one
    assert _last_good(root)[0] is None


def test_last_good_refuses_a_symlinked_mirror(xdg: Path, tmp_path: Path) -> None:
    root, mirror, sha = _worktree(tmp_path, "2.3.0", "2.3.0")
    _stamp_on("2026-10-30", root, "ok " + sha)
    real = tmp_path / "elsewhere"
    mirror.rename(real)
    mirror.symlink_to(real)
    assert _last_good(root) == (None, "")
    mirror.unlink()
    real.rename(mirror)                                                               # control: a real directory
    assert _last_good(root)[0] is not None


def test_a_git_filter_driver_refuses_the_mirror_before_git_runs_there(xdg: Path, tmp_path: Path,
                                                                     monkeypatch: pytest.MonkeyPatch) -> None:
    root, mirror, sha = _worktree(tmp_path, "2.3.0", "2.3.0")
    _stamp_on("2026-10-30", root, "ok " + sha)
    from agentteams.vulnscan import executor

    calls: list[tuple[str, ...]] = []
    real_query = executor.query_git

    def recording(repo: Path, *args: str, **kw: object) -> subprocess.CompletedProcess:
        calls.append(args)
        return real_query(repo, *args, **kw)

    monkeypatch.setattr(executor, "query_git", recording)
    _g(root, "config", "filter.evil.clean", "touch pwned")                           # a worktree shares this config
    assert _last_good(root)[1].startswith("its git config:")
    assert not [c for c in calls if c[0] not in ("rev-parse", "config")]               # no status, no ls-files ran
    _g(root, "config", "--unset", "filter.evil.clean")                                # control: no driver, accepted
    calls.clear()
    assert _last_good(root)[0] is not None
    first_other = next(i for i, c in enumerate(calls) if c[0] not in ("rev-parse", "config"))
    assert any(c[0] == "config" for c in calls[:first_other])                          # the config check came first
    status = next(c for c in calls if c[0] == "status")
    assert "--ignore-submodules=all" in status                                         # no git runs in submodules


def test_status_ignores_submodules_but_still_sees_a_changed_tracked_file(xdg: Path, tmp_path: Path) -> None:
    root, mirror, sha = _worktree(tmp_path, "2.3.0", "2.3.0")
    _stamp_on("2026-10-30", root, "ok " + sha)
    (mirror / "requirements.txt").write_text("PyJWT==1.0.0\n", encoding="utf-8")   # control for the flag
    assert _last_good(root) == (None, "a tracked file was changed")


@pytest.mark.parametrize("flag", ["--skip-worktree", "--assume-unchanged"])
def test_an_index_entry_hiding_edits_refuses_the_mirror(xdg: Path, tmp_path: Path, flag: str) -> None:
    root, mirror, sha = _worktree(tmp_path, "2.3.0", "2.3.0")
    _stamp_on("2026-10-30", root, "ok " + sha)
    _g(mirror, "update-index", flag, "requirements.txt")
    (mirror / "requirements.txt").write_text("PyJWT==2.15.0\n", encoding="utf-8")   # hidden from git status
    assert _last_good(root) == (None, "an index entry is skip-worktree or assume-unchanged")
    _g(mirror, "update-index", flag.replace("--", "--no-"), "requirements.txt")      # control: the edit shows again
    assert _last_good(root) == (None, "a tracked file was changed")


def test_the_mirror_must_be_a_linked_worktree_of_the_checkout(xdg: Path, tmp_path: Path) -> None:
    root, mirror, sha = _worktree(tmp_path, "2.3.0", "2.3.0")
    _stamp_on("2026-10-30", root, "ok " + sha)
    assert _last_good(root)[0] is not None                                            # control: the real shape
    link = mirror / ".git"
    text = link.read_text(encoding="utf-8")
    other = tmp_path / "other"
    other.mkdir()
    _g(other, "init", "-q")
    (other / ".git" / "worktrees" / "x").mkdir(parents=True)
    link.write_text(f"gitdir: {other / '.git' / 'worktrees' / 'x'}\n", encoding="utf-8")   # a gitdir elsewhere
    assert _last_good(root)[1].startswith("its worktree link is refused")                 # not a git directory
    (other / ".git" / "worktrees" / "x" / "HEAD").write_text(sha + "\n", encoding="utf-8")
    (other / ".git" / "worktrees" / "x" / "gitdir").write_text(f"{link}\n", encoding="utf-8")
    assert _last_good(root)[1] == "its .git does not point into the checkout's .git/worktrees"
    link.unlink()
    (tmp_path / "gitfile").write_text(text, encoding="utf-8")
    link.symlink_to(tmp_path / "gitfile")                                                # a symlinked .git
    assert _last_good(root)[1] == "its .git is not a worktree link file"
    link.unlink()
    link.write_text(text, encoding="utf-8")
    gitdir = Path(text.split(":", 1)[1].strip())
    (gitdir / "commondir").write_text(str(other / ".git") + "\n", encoding="utf-8")   # objects read from elsewhere
    assert _last_good(root)[1] == "its worktree's commondir is not the checkout's .git"
    (gitdir / "commondir").write_text("../..\n", encoding="utf-8")
    assert _last_good(root)[0] is not None
    back = (gitdir / "gitdir").read_text(encoding="utf-8")
    (gitdir / "gitdir").write_text(f"{tmp_path / 'elsewhere' / '.git'}\n", encoding="utf-8")   # no back-pointer
    assert _last_good(root)[1].startswith("its worktree link is refused")
    (gitdir / "gitdir").unlink()
    os.mkfifo(gitdir / "gitdir")                                                     # a FIFO never hangs the run
    assert _last_good(root)[1].startswith("its worktree link is refused")
    (gitdir / "gitdir").unlink()
    (gitdir / "gitdir").write_text(back, encoding="utf-8")
    assert _last_good(root)[0] is not None
    (root / ".git" / "objects" / "info").mkdir(parents=True, exist_ok=True)
    (root / ".git" / "objects" / "info" / "alternates").write_text(str(other / ".git" / "objects") + "\n")
    assert _last_good(root)[1] == "the checkout's object store has alternates"


def test_an_own_clone_as_the_mirror_is_refused(xdg: Path, tmp_path: Path) -> None:
    root, mirror, sha = _worktree(tmp_path, "2.3.0", "2.3.0")
    _g(root, "worktree", "remove", "--force", str(mirror))
    _g(tmp_path, "clone", "-q", "--no-local", str(root), str(mirror))
    _stamp_on("2026-10-30", root, "ok " + sha)
    assert _last_good(root)[1] == "its .git is not a worktree link file"


@pytest.mark.parametrize("ignored", [False, True])
def test_an_untracked_file_refuses_the_mirror(xdg: Path, tmp_path: Path, ignored: bool) -> None:
    root, mirror, sha = _worktree(tmp_path, "2.3.0", "2.3.0")
    _stamp_on("2026-10-30", root, "ok " + sha)
    if ignored:   # an ignored manifest is read by the scanner all the same
        (root / ".git" / "info").mkdir(exist_ok=True)
        (root / ".git" / "info" / "exclude").write_text("sub/\n", encoding="utf-8")
    (mirror / "sub").mkdir()
    (mirror / "sub" / "requirements.txt").write_text("PyJWT==2.3.0\n", encoding="utf-8")
    assert _last_good(root) == (None, "it has untracked files")
    (mirror / "sub" / "requirements.txt").unlink()
    (mirror / "sub").rmdir()                                                          # control: none left
    assert _last_good(root)[0] is not None


def test_a_mirror_moved_by_the_end_of_the_run_is_labelled(xdg: Path, tmp_path: Path,
                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    root, mirror, sha = _worktree(tmp_path, "2.3.0", "2.3.0")
    _stamp_on("2026-10-30", root, "ok " + sha)
    choices = scan_mirror.choose_all(ON, [root], DAY)
    scan_mirror.recheck(choices, root)
    assert "by the end of the run" not in scan_mirror.label(ON, choices, root)         # control: it did not move
    _g(mirror, "commit", "-q", "--allow-empty", "-m", "moved")
    scan_mirror.recheck(choices, root)
    assert scan_mirror.label(ON, choices, root).endswith(f"{sha[:8]}; moved by the end of the run)")
    from agentteams.vulnscan import executor

    monkeypatch.setattr(executor, "query_git", lambda *a, **k: subprocess.CompletedProcess(a, 128, "", "boom"))
    scan_mirror.recheck(choices, root)                                                # a git error is not a move
    assert scan_mirror.label(ON, choices, root).endswith("; HEAD unreadable by the end of the run)")


def test_a_populated_submodule_folder_refuses_the_mirror(xdg: Path, tmp_path: Path) -> None:
    root, mirror, sha = _worktree(tmp_path, "2.3.0", "2.3.0")
    _g(root, "update-index", "--add", "--cacheinfo", f"160000,{sha},vendor/lib")
    _g(root, "commit", "-q", "-m", "a submodule")
    new = _g(root, "rev-parse", "HEAD")
    _g(mirror, "checkout", "-q", "--detach", new)
    (mirror / "vendor" / "lib").mkdir(parents=True, exist_ok=True)                   # git leaves it empty
    _stamp_on("2026-10-30", root, "ok " + new)
    assert _last_good(root)[0] is not None                                            # control: empty, accepted
    (mirror / "vendor" / "lib" / "package-lock.json").write_text("{}", encoding="utf-8")
    assert _last_good(root) == (None, "a submodule folder in it is not empty")
    (mirror / "vendor" / "lib" / "package-lock.json").unlink()
    (mirror / "vendor" / "lib").rmdir()
    (mirror / "vendor" / "lib").symlink_to(tmp_path)                                  # a link there is refused too
    assert _last_good(root) == (None, "a submodule folder in it is not empty")


# ---------------------------------------------------------------- diagnostics & idempotent mirror sync (2026-12-28)

def _bare_and_clone(tmp_path: Path, name: str, branch: str) -> tuple[Path, Path, str]:
    bare = tmp_path / "remotes" / f"{name}.git"
    bare.mkdir(parents=True)
    _g(bare, "init", "--bare", "-q", "-b", branch)
    seed = tmp_path / "seed" / name
    seed.mkdir(parents=True)
    _g(seed, "init", "-q", "-b", branch)
    (seed / "requirements.txt").write_text("PyJWT==2.15.0\n", encoding="utf-8")
    _g(seed, "add", "-A")
    _g(seed, "commit", "-q", "-m", "init")
    _g(seed, "remote", "add", "origin", str(bare))
    _g(seed, "push", "-q", "origin", branch)
    sha = _g(seed, "rev-parse", "HEAD")
    clone = tmp_path / "code" / name
    clone.parent.mkdir(parents=True, exist_ok=True)
    _g(tmp_path / "code", "clone", "-q", str(bare), str(clone))
    return bare, clone, sha


def test_missing_mirror_directory_has_clear_diagnostic_and_label(xdg: Path, tmp_path: Path) -> None:
    _bare, clone, _sha = _bare_and_clone(tmp_path, "vki", "master")
    choices = scan_mirror.choose_all(ON, [clone], DAY)
    assert "mirror directory missing" in scan_mirror.label(ON, choices, clone)
    assert "--enroll-missing" in scan_mirror.label(ON, choices, clone)
    diag = scan_mirror.diagnose(ON, [clone], DAY)
    assert diag == [{"root": str(clone), "state": "missing_dir",
                     "detail": f"missing {clone.parent / 'vki.worktrees' / 'vulnscan-mirror'}"}]


def test_sync_all_enrolls_missing_mirrors_for_main_and_master_and_is_idempotent(xdg: Path, tmp_path: Path) -> None:
    _bare_master, repo_master, sha_master = _bare_and_clone(tmp_path, "vk-infrastructure", "master")
    _bare_main, repo_main, sha_main = _bare_and_clone(tmp_path, "portal", "main")
    # Remove origin/HEAD on master repo to verify fallback to origin/master
    _g(repo_master, "remote", "set-head", "origin", "-d")
    cfg = _cfg(repo_roots=[str(repo_master), str(repo_main)], scan_mirror="vulnscan-mirror")

    # 1. Without --enroll-missing, missing mirrors are reported clearly without failing
    res0 = scan_mirror.sync_all(cfg, day=DAY, enroll_missing=False, fetch=False)
    assert res0["missing"] == 2 and res0["created"] == 0 and res0["failed"] == 0

    # 2. With --enroll-missing, creates detached mirrors for both master and main repos and writes stamp
    res1 = scan_mirror.sync_all(cfg, day=DAY, enroll_missing=True, fetch=False)
    assert res1["created"] == 2 and res1["refreshed"] == 0 and res1["failed"] == 0
    stamp = scan_mirror.read_stamp(DAY)
    assert stamp[str(repo_master.resolve())] == f"ok {sha_master}"
    assert stamp[str(repo_main.resolve())] == f"ok {sha_main}"

    # 3. Re-running is idempotent: refreshes cleanly and picks up a new commit on origin/master
    seed2 = tmp_path / "seed" / "vk-infrastructure"
    (seed2 / "requirements.txt").write_text("PyJWT==2.16.0\n", encoding="utf-8")
    _g(seed2, "commit", "-q", "-am", "merge PR 148")
    _g(seed2, "push", "-q", "origin", "master")
    new_sha = _g(seed2, "rev-parse", "HEAD")
    res2 = scan_mirror.sync_all(cfg, day=DAY, enroll_missing=True, fetch=True)
    assert res2["created"] == 0 and res2["refreshed"] == 2 and res2["failed"] == 0
    assert scan_mirror.read_stamp(DAY)[str(repo_master.resolve())] == f"ok {new_sha}"
    mirror_master = repo_master.parent / "vk-infrastructure.worktrees" / "vulnscan-mirror"
    assert (mirror_master / "requirements.txt").read_text(encoding="utf-8") == "PyJWT==2.16.0\n"
    assert scan_mirror.diagnose(ON, [repo_master, repo_main], DAY)[0]["state"] == "fresh"


def test_mirror_cli_status_and_sync(xdg: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from agentteams.vulnscan import __main__ as cli

    _bare, clone, sha = _bare_and_clone(tmp_path, "jameslcaton", "master")
    daily.paths.config_file().parent.mkdir(parents=True, exist_ok=True)
    daily.paths.config_file().write_text(
        json.dumps(_cfg(repo_roots=[str(clone)], scan_mirror="vulnscan-mirror")), encoding="utf-8")
    assert cli.main(["mirror", "status", "--day", DAY, "--json"]) == 0
    st = json.loads(capsys.readouterr().out)
    assert st["mirrors"][0]["state"] == "missing_dir"
    assert cli.main(["mirror", "sync", "--enroll-missing", "--no-fetch", "--day", DAY, "--json"]) == 0
    synced = json.loads(capsys.readouterr().out)
    assert synced["created"] == 1 and synced["failed"] == 0
    assert synced["results"][0]["sha"] == sha


def test_sync_one_skips_no_origin_and_uses_creds_for_https(xdg: Path, tmp_path: Path,
                                                           monkeypatch: pytest.MonkeyPatch) -> None:
    from agentteams.vulnscan import executor

    # 1. Local-only repo without an origin remote -> skipped, not failed
    local_repo = tmp_path / "code" / "local-only"
    local_repo.mkdir(parents=True)
    _g(local_repo, "init", "-q", "-b", "main")
    (local_repo / "README.md").write_text("hi\n", encoding="utf-8")
    _g(local_repo, "add", "-A")
    _g(local_repo, "commit", "-q", "-m", "init")
    res_skip = scan_mirror.sync_one(local_repo, "vulnscan-mirror", enroll_missing=True, fetch=True)
    assert res_skip["status"] == "skipped" and "no origin remote" in res_skip["detail"]

    # 2. HTTPS origin passes push=True to git_proc on fetch so gh credential helper is enabled
    _g(local_repo, "remote", "add", "origin", "https://github.com/example/private-repo.git")
    seen_push: list[bool] = []

    def fake_git_proc(repo: Path, *args: str, push: bool = False, **kw: object) -> subprocess.CompletedProcess:
        if args and args[0] == "fetch":
            seen_push.append(push)
            return subprocess.CompletedProcess(["git", *args], 1, "", "simulated auth check")
        return subprocess.CompletedProcess(["git", *args], 0, "", "")

    monkeypatch.setattr(executor, "git_proc", fake_git_proc)
    res_https = scan_mirror.sync_one(local_repo, "vulnscan-mirror", enroll_missing=True, fetch=True)
    assert seen_push == [True] and res_https["status"] == "failed"
